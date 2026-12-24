# vidaa-remote

[![CI](https://github.com/Svonja06/vidaa-remote/actions/workflows/ci.yml/badge.svg)](https://github.com/Svonja06/vidaa-remote/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/Svonja06/vidaa-remote)](https://github.com/Svonja06/vidaa-remote/releases)

A Python library and `vidaa` command for a Hisense VIDAA TV on the local network: pairing, access-token refresh, power, Wake-on-LAN, volume, remote keys, inputs, apps, and state.

This is a **local-network remote, not a jailbreak**. It talks to the TV's own MQTT broker. It does not root the set, bypass DRM, or ship exploit tooling, certificates, or tokens.

The command set is the one used day to day with a real set: `state`, `power`, volume, keys, sources, apps, `wake`, and token refresh. The code here was written for publication with [Grok Build](https://grok.com/builders). It is a fresh implementation of that workflow against the public MQTT protocol, not a copy of another project.

```mermaid
flowchart LR
  cli["vidaa CLI or library"]
  mqtt["MQTT over TLS, port 36669"]
  wol["Wake-on-LAN UDP"]
  tv["Hisense VIDAA TV"]
  cli --> mqtt --> tv
  cli --> wol --> tv
```

## Install

Python 3.11 or newer.

```bash
pipx install git+https://github.com/Svonja06/vidaa-remote.git
```

From a checkout:

```bash
python -m pip install -e ".[dev]"
vidaa --help
```

## Configure

```bash
cp config.example.yaml config.yaml
```

Replace every `<PLACEHOLDER>`. `config.yaml` is gitignored.

| Field | Meaning |
| --- | --- |
| `host`, `port` | TV address. The broker listens on **36669**. |
| `uuid` | Stable client identity. Leave it out to generate one on first run. It is not a hardware address. |
| `ethernet_mac`, `wifi_mac` | Hardware addresses used **only** for Wake-on-LAN. |
| `cert`, `key` | PEM client certificate and private key. Not shipped here. |
| `ca` | Optional trust anchor. When omitted, the TV certificate is not verified. |
| `token_path` | Where pairing tokens are stored. Default `tokens.json`, mode `0600`. |
| `auth` | `modern` (default), `legacy`, or `static`. |
| `timeout` | Seconds to wait for the TV. |
| `refresh_margin_hours` | Refresh the access token when it is this close to expiry. |

Paths are relative to the config file. `VIDAA_CONFIG` or `vidaa -c path` selects a file. The default search is `./config.yaml`, then `$XDG_CONFIG_HOME/vidaa/config.yaml`.

The TV expects a client certificate. Community research into the official VIDAA mobile app documents the certificate recent sets accept. Extract it yourself from an app you installed, and point `cert` and `key` at the PEM files. Keep them private. `certs/`, `*.pem`, and `*.key` are gitignored. This repository does not include the certificate or the keystore password.

`modern` matches current sets, which issue an access token after the PIN. `legacy` is the earlier dynamic login. `static` is the fixed login used by older firmware. Pick the profile **before** pairing. The token file remembers it.

## Pairing

1. Put the TV and the computer on the same LAN. Enable Wake-on-LAN on the set if you want `vidaa wake` to work from a full power-off.
2. Fill in `config.yaml` and the certificate paths.
3. Pair. The TV shows a 4-digit PIN. Enter it before the dialog times out. Republishing the connect message rotates the PIN, so the tool sends that message once.

```bash
vidaa pair
# PIN shown on the TV: 1234
vidaa state
```

Non-interactive:

```bash
vidaa pair --pin 1234
```

`tokens.json` is written mode `0600` next to the config file (or at `token_path`). It holds the client identity plus the access and refresh tokens. Do not commit it. A later run reuses it. `vidaa refresh` asks the TV for a new access token. When the refresh token itself expires, pair again.

`vidaa info` prints expiry times and whether the set answered. It does not print the tokens.

## CLI

```bash
vidaa state
vidaa power                 # KEY_POWER, while the broker is up
vidaa wake                  # Wake-on-LAN to the configured MAC addresses
vidaa volup
vidaa voldown
vidaa mute
vidaa volume 15
vidaa key KEY_HOME
vidaa sources
vidaa source 4              # id or source name from `vidaa sources`
vidaa apps
vidaa launch Netflix        # matched against the installed list
vidaa refresh
vidaa info
vidaa --json state
vidaa state --json
vidaa completion bash
```

`power` toggles standby when the TV's MQTT broker is still running. A full power-off does not answer MQTT; use `wake`. On many sets, fast standby still reports `fake_sleep_0` and still accepts `KEY_POWER`.

`launch` only starts an app the TV listed. Names, urls, and app ids all match. Source ids are model-specific; `vidaa sources` is the list that matters, not a fixed HDMI table.

`--json` works before or after the subcommand (`vidaa --json state` and `vidaa state --json`). Successful commands keep their existing JSON payloads on stdout. When `--json` is set and a command fails, the CLI writes `{"ok": false, "error": "<message>"}` to stderr and still exits with code `1`.

Add `-v` to log connection steps. Those logs do not include tokens or the MQTT password.

## Shell completion

`vidaa completion bash` and `vidaa completion zsh` print a script generated from the current command set, flags, and known remote keys. They do not read `config.yaml` or open a TV connection.

One-off, in the current shell:

```bash
eval "$(vidaa completion bash)"
```

```zsh
eval "$(vidaa completion zsh)"
```

Persistent install:

```bash
mkdir -p ~/.local/share/bash-completion/completions
vidaa completion bash > ~/.local/share/bash-completion/completions/vidaa
```

```zsh
mkdir -p ~/.zfunc
vidaa completion zsh > ~/.zfunc/_vidaa
# then add ~/.zfunc to $fpath and run compinit
```

`vidaa completion bash --json` prints `{"shell": "bash", "script": "..."}`. The default text output is what `eval` expects.

## Library

```python
from vidaa import VidaaConfig, VidaaTV

config = VidaaConfig.load("config.yaml")
with VidaaTV(config) as tv:
    print(tv.get_state())
    tv.set_volume(15)
    tv.send_key("KEY_HOME")
    for source in tv.list_sources():
        print(source.source_id, source.name)
    tv.launch_app("Netflix")
```

`VidaaTV.wake()` sends the magic packets and does not open MQTT. `start_pairing()` / `submit_pin("1234")` is the pairing flow the CLI uses. The client is synchronous; don't call one instance from two threads.

`get_state()` returns a `TvState`. `standby` is true only for `fake_sleep_0`. `fake_sleep_1` means the set is waking.

## Protocol notes

Public captures of the official remote app describe the broker. This is the part the library implements. The login constants themselves live in `vidaa.credentials` and are not repeated here.

**Transport.** MQTT 3.1.1 over TLS on port 36669. The server certificate is from a private CA and is not issued for the TV's LAN address, so hostname checks are off. Pass `ca` to pin that trust anchor. The client certificate is presented during the handshake. Payloads are plain text or JSON; there is no second encryption layer.

**Identity.** Dynamic profiles derive an MQTT client id from a stable id you choose (MAC-shaped, stored in the token file) and a short hash of it. The username is time-based, so the TV clock has to be roughly right. The hardware MAC is not an input to that login. It is only used for the Wake-on-LAN packet.

**Pairing.**

1. CONNECT with the profile's pairing login.
2. Subscribe to specific reply topics. Wildcards are not used, because older firmware refused them.
3. Publish `vidaa_app_connect` once, with `app_version`, `connect_result`, and `device_type`.
4. The set either asks for a PIN (`.../data/authentication`, often an empty payload) or reports that this client is already authorized.
5. Publish `authenticationcode` with `{"authNum": 1234}` — a JSON number, not a string. Some firmware rejects a string.
6. Read `accesstoken` and `refreshtoken` from `tokenissuance`.

**Later sessions.** CONNECT again with the same client id and the dynamic username, and use the access token as the MQTT password. Refresh by publishing `{"refreshtoken": "..."}` to `platform_service/.../data/gettoken` (the `actions/gettoken` form is tried only if that answer does not arrive). The new tokens show up on `tokenissuance`. The library refreshes on its own when the access token is inside `refresh_margin_hours` of expiry, and `vidaa refresh` forces it.

**Commands.** Publish to `/remoteapp/tv/{service}/{client_id}/actions/{action}`.

| Action | Service | Payload |
| --- | --- | --- |
| `sendkey` | `remote_service` | `KEY_HOME` (plain text) |
| `changevolume` | `platform_service` | `15` (plain integer, 0–100) |
| `getvolume` | `platform_service` | empty |
| `changesource` | `ui_service` | `{"sourceid":"4"}` |
| `sourcelist`, `applist`, `gettvstate` | `ui_service` | empty |
| `launchapp` | `ui_service` | the app object (`name`, `url`, `urlType`, `storeType`, and `appId` when the list had one) |

Replies arrive on `/remoteapp/mobile/{client_id}/{service}/data/...`. Unsolicited state arrives on `/remoteapp/mobile/broadcast/ui_service/state` (often retained). Volume changes arrive on `/remoteapp/mobile/broadcast/platform_service/actions/volumechange`. Some firmware never answers `gettvstate` and only pushes the broadcast; a retained state is still reported.

`fake_sleep_0` is standby. `fake_sleep_1` is the wake transition that follows it, not standby. `livetv`, `sourceswitch`, `remote_launcher`, and `app` are the other `statetype` values seen in public captures.

**Wake-on-LAN.** A normal magic packet (six `0xff` bytes, then the hardware address sixteen times) to `wol_broadcast` (default `255.255.255.255`) on `wol_port` (default 9), once per configured MAC.

**Scope.** A LAN remote for a TV you can already reach. Do not publish port 36669 to the internet. Do not commit `config.yaml`, `tokens.json`, or the certificate files.

## Development

```bash
python -m pip install -e ".[dev]"
python -m ruff check .
python -m ruff format --check .
python -m pytest --cov=vidaa --cov-report=term-missing --cov-fail-under=82
```

The tests use an in-process fake of the broker and a stand-in for the paho client. They do not contact a TV. `pytest-cov` is installed with the `dev` extra. GitHub Actions runs ruff and that pytest command on Python 3.11, 3.12, and 3.13, and fails the job when coverage of `vidaa` is below 82%.

## Credits

The protocol behavior is reimplemented from public research, principally Warren Rees's [VIDAA protocol analysis](https://github.com/warrenrees/pyvidaa/blob/master/VIDAA_PROTOCOL_ANALYSIS.md) in [pyvidaa](https://github.com/warrenrees/pyvidaa). The token-refresh topic and the "access token becomes the MQTT password" step are also described in public Home Assistant and [OpenHAB](https://community.openhab.org/t/hisense-tv-with-mqtt/153626) discussions. This repository does not vendor those projects, their certificates, or any capture files.

## Changelog

Notable changes are listed in [CHANGELOG.md](CHANGELOG.md). Pushing a `v*` tag that matches the version in `pyproject.toml` builds the sdist and wheel and creates a [GitHub Release](https://github.com/Svonja06/vidaa-remote/releases) with that changelog section and the built files attached. This project is not published to PyPI.

## License

MIT. See [LICENSE](LICENSE).
