## Matterbridge snap
bridge between mattermost, IRC, gitter, xmpp, slack, discord, telegram, rocketchat, steam, twitch, ssh-chat, zulip, whatsapp, keybase, matrix, microsoft teams and more with REST API (mattermost not required!)

This is an unofficial snap package of Matterbridge. 
Upstream documentation can be found at https://github.com/42wim/matterbridge/wiki

This snap is strictly confined and has only `network` and `network-bind` interfaces connected, and is ideal for running on a Raspberry Pi or other small device.

Note: The `matterbridge.toml` configuration file should be located in `/var/snap/matterbridge/common`.

On a fresh installation, the service retries every ten seconds until a valid
configuration is present. This avoids exhausting systemd's start limit before
the configuration is supplied. After editing a running service's configuration,
use `sudo snap restart matterbridge` to apply it.

## Source and service validation

The recipe pins the release's full upstream commit and retains it inside the snap
at `usr/share/matterbridge/upstream-revision`. The existing daily release workflow
updates the version and commit together in one PR. It rejects a changed tag for
the current version and refuses version downgrades.

CI builds and reviews the strict snap, installs the exact artifact, and runs
`scripts/installed-test.py` as root in a disposable Ubuntu 24.04 runner. The test
requires Python YAML and refuses to replace an existing service configuration.
It compares installed metadata, the embedded recipe, source revision, CLI version
and artifact hash, and records the binary hash. It checks malformed configuration
rejection, the enforced AppArmor profile, authenticated message delivery in both
directions between two owned loopback APIs, restart with configuration preserved,
and shutdown. It removes its configuration and leaves the test service stopped.
No real chat accounts are used. This establishes amd64 coverage only.

The snap and JSON runtime evidence are retained together. Tokens are random test
values and are excluded from the retained evidence. Local updater and identity
regressions run with `python3 -O -m unittest discover -s scripts`.
