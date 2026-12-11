"""Update the release version and immutable source together using the existing PR workflow."""
import json
import os
from pathlib import Path
import re
import subprocess


def require(value, message):
    if not value:
        raise ValueError(message)


def version(value):
    require(isinstance(value, str) and re.fullmatch(r'v(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)', value),
            'Expected a numeric upstream release tag')
    return tuple(map(int, value[1:].split('.')))


def update_recipe(text, tag, commit):
    new_version = version(tag)
    require(isinstance(commit, str) and re.fullmatch('[0-9a-f]{40}', commit), 'Expected a full source commit')
    versions = re.findall(r'^version: [\'\"]?(v[0-9.]+)[\'\"]?$', text, re.M)
    commits = re.findall(r'^    source-commit: ([0-9a-f]{40})$', text, re.M)
    require(len(versions) == len(commits) == 1, 'Ambiguous recipe identity')
    current = versions[0]
    old_version = version(current)
    require(new_version >= old_version, 'Refusing an upstream version downgrade')
    if tag == current:
        require(commit == commits[0], 'Existing release tag changed its source commit')
        return text, current, False
    text = re.sub(r'^version: .*$', 'version: "' + tag + '"', text, flags=re.M)
    text = re.sub(r'^    source-commit: .*$', '    source-commit: ' + commit, text, flags=re.M)
    return text, current, True


def api(path):
    return json.loads(subprocess.check_output(['gh', 'api', 'repos/42wim/matterbridge/' + path],
                                             text=True, timeout=60))


def main():
    release = api('releases/latest')
    require(release.get('draft') is False and release.get('prerelease') is False, 'Expected a stable release')
    tag = release['tag_name']
    version(tag)  # Validate before constructing the API path or workflow outputs.
    commit = api('commits/' + tag)['sha']
    path = Path(__file__).resolve().parents[1] / 'snap/snapcraft.yaml'
    updated, current, changed = update_recipe(path.read_text(), tag, commit)
    if changed:
        path.write_text(updated)
    with open(os.environ['GITHUB_OUTPUT'], 'a') as output:
        output.write(f'current={current}\nversion={tag}\ncommit={commit}\nneeds_update={str(changed).lower()}\n')


if __name__ == '__main__':
    main()
