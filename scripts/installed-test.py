"""Exercise only a disposable strict snap installation and two owned loopback APIs."""
import hashlib
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import time
import urllib.error
import urllib.request

import yaml

UNIT = 'snap.matterbridge.matterbridge.service'
CONFIG = Path('/var/snap/matterbridge/common/matterbridge.toml')
ROOT = Path(__file__).resolve().parents[1]


def require(value, message):
    if not value:
        raise RuntimeError(message)


def run(args, **kwargs):
    result = subprocess.run(args, capture_output=True, text=True, timeout=60, **kwargs)
    if result.returncode:
        raise RuntimeError(args[0] + ' failed: ' + result.stderr[-4000:])
    return result.stdout.strip()


def sha(path):
    with open(path, 'rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def identity(recipe, metadata, source):
    for field in ('name', 'version', 'base', 'grade', 'confinement'):
        require(metadata.get(field) == recipe[field], 'Installed metadata mismatch: ' + field)
    require(metadata['confinement'] == 'strict', 'Strict confinement required')
    require(source == recipe['parts']['matterbridge']['source-commit'], 'Installed source mismatch')


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def main():
    require(os.geteuid() == 0, 'Run in a disposable guest as root for service lifecycle checks')
    require(not CONFIG.exists() and not CONFIG.is_symlink(), 'Refusing an existing service configuration')
    require(CONFIG.parent.is_dir() and not CONFIG.parent.is_symlink(), 'Expected snap common directory')
    artifact = Path(os.environ['SNAP_FILE']).resolve(strict=True)
    evidence = ROOT / 'test-results'
    evidence.mkdir(exist_ok=True)
    report = {'passed': False, 'checks': [], 'scope': 'amd64 strict service with two owned loopback APIs'}
    token = secrets.token_hex(32)
    owner = None
    service_owned = False
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())

    def request(port, path, payload=None, authenticated=True):
        headers = {'Content-Type': 'application/json'}
        if authenticated:
            headers['Authorization'] = 'Bearer ' + token
        data = None if payload is None else json.dumps(payload).encode()
        req = urllib.request.Request(f'http://127.0.0.1:{port}' + path, data=data, headers=headers)
        try:
            with opener.open(req, timeout=2) as response:
                return response.status, response.read(1024 * 1024)
        except urllib.error.HTTPError as error:
            return error.code, error.read(1024 * 1024)

    def wait(predicate, message):
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            try:
                if predicate():
                    return
            except (urllib.error.URLError, TimeoutError, ConnectionError):
                pass
            time.sleep(0.25)
        raise RuntimeError(message)

    def pid():
        return int(run(['systemctl', 'show', UNIT, '-p', 'MainPID', '--value']))

    def confined():
        process = pid()
        require(process > 0, 'Missing service process')
        require(Path(f'/proc/{process}/attr/current').read_text().strip() ==
                'snap.matterbridge.matterbridge (enforce)', 'Service confinement mismatch')
        require(Path(f'/proc/{process}/exe').resolve() == binary.resolve(), 'Service executable mismatch')
        return process

    def relay(source, destination, label):
        text = 'snapstead-' + label + '-' + secrets.token_hex(8)
        status, _ = request(source, '/api/message', {'text': text, 'username': 'Fixture', 'gateway': 'fixture'})
        require(status == 200, 'API send failed')
        received = []

        def delivered():
            status, data = request(destination, '/api/messages')
            require(status == 200, 'API receive failed')
            received.extend(json.loads(data) or [])
            return any(m.get('text') == text and m.get('username') == 'Fixture' for m in received)

        wait(delivered, 'Owned loopback message was not relayed')
        report.setdefault('messages', []).append({'phase': label, 'text': text, 'delivered': True})

    try:
        recipe = yaml.safe_load((ROOT / 'snap/snapcraft.yaml').read_text())
        root = Path('/snap/matterbridge/current').resolve(strict=True)
        meta = yaml.safe_load((root / 'meta/snap.yaml').read_text())
        source = (root / 'usr/share/matterbridge/upstream-revision').read_text().strip()
        identity(recipe, meta, source)
        require(yaml.safe_load((root / 'snap/snapcraft.yaml').read_text()) == recipe, 'Embedded recipe mismatch')
        digest = sha(artifact)
        require(sha('/var/lib/snapd/snaps/matterbridge_' + root.name + '.snap') == digest,
                'Installed artifact differs from candidate')
        binary = root / 'bin/matterbridge'
        output = run(['snap', 'run', 'matterbridge', '-version'])
        require(output == 'version: ' + recipe['version'].removeprefix('v'), 'CLI version mismatch')
        report.update(artifact_sha256=digest, binary_sha256=sha(binary), source_commit=source,
                      version=meta['version'])
        report['checks'].append('installed-identity')
        run(['snap', 'stop', 'matterbridge'])
        service_owned = True
        with CONFIG.open('x') as stream:
            os.fchmod(stream.fileno(), 0o600)
            owner = os.fstat(stream.fileno()).st_ino
            stream.write('[invalid\n')
        invalid = subprocess.run(['snap', 'run', 'matterbridge'], capture_output=True, text=True, timeout=15)
        require(invalid.returncode != 0 and 'Failed to parse the configuration' in invalid.stdout + invalid.stderr,
                'Malformed configuration was not rejected')
        (evidence / 'invalid-config.txt').write_text(invalid.stdout + invalid.stderr)
        report['checks'].append('invalid-configuration-rejected')
        sockets = [socket.socket(), socket.socket()]
        try:
            for sock in sockets:
                sock.bind(('127.0.0.1', 0))
            ports = [sock.getsockname()[1] for sock in sockets]
        finally:
            for sock in sockets:
                sock.close()
        config = ''.join(f'[api.{name}]\nBindAddress="127.0.0.1:{port}"\nToken="{token}"\n'
                         'Buffer=20\nRemoteNickFormat="{NICK}"\n'
                         for name, port in zip(('left', 'right'), ports))
        config += '\n[[gateway]]\nname="fixture"\nenable=true\n'
        config += ''.join('[[gateway.inout]]\naccount="api.' + name + '"\nchannel="api"\n'
                          for name in ('left', 'right'))
        CONFIG.write_text(config)
        config_hash = sha(CONFIG)
        run(['snap', 'start', 'matterbridge'])
        wait(lambda: all(request(p, '/api/health') == (200, b'OK') for p in ports), 'Service did not become ready')
        first_pid = confined()
        report['checks'].append('service-start-and-confinement')
        for port in ports:
            require(request(port, '/api/health', authenticated=False)[0] in (400, 401), 'Missing token accepted')
            require(request(port, '/api/message', {'text': 'unauthenticated'}, authenticated=False)[0] in (400, 401),
                    'Unauthenticated message accepted')
        report['checks'].append('authentication-required')
        relay(*ports, 'forward')
        relay(*reversed(ports), 'reverse')
        report['checks'].append('bidirectional-loopback-relay')
        run(['snap', 'restart', 'matterbridge'])
        wait(lambda: all(request(p, '/api/health') == (200, b'OK') for p in ports), 'Restart did not become ready')
        require(confined() != first_pid and sha(CONFIG) == config_hash, 'Restart did not preserve configuration')
        relay(*ports, 'after-restart')
        report['checks'].append('restart-configuration-and-relay')
        run(['snap', 'stop', 'matterbridge'])
        require(pid() == 0, 'Service process remains after stop')
        for port in ports:
            with socket.socket() as sock:
                require(sock.connect_ex(('127.0.0.1', port)) != 0, 'Listener remains after stop')
        report['checks'].append('service-stop')
    except Exception as error:
        report['error'] = (type(error).__name__ + ': ' + str(error)).replace(token, '[redacted]')
        raise RuntimeError(report['error']) from None
    finally:
        try:
            try:
                logs = subprocess.run(['journalctl', '-u', UNIT, '--no-pager', '-n', '200'],
                                      capture_output=True, text=True, timeout=15)
                (evidence / 'service.log').write_text((logs.stdout + logs.stderr).replace(token, '[redacted]'))
            except Exception:
                report['service_log_unavailable'] = True
            if service_owned:
                run(['snap', 'stop', 'matterbridge'])
            if owner is not None:
                require(not CONFIG.is_symlink() and CONFIG.stat().st_ino == owner, 'Fixture ownership changed')
                CONFIG.unlink()
                report['checks'].append('owned-fixture-cleanup')
            report['passed'] = not report.get('error') and len(report['checks']) == 8
        finally:
            (evidence / 'result.json').write_text(json.dumps(report, indent=2) + '\n')
    require(report['passed'], 'Incomplete service checks')
    print('Strict installed identity, configuration and owned loopback service checks passed')


if __name__ == '__main__':
    main()
