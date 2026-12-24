"""``vidaa`` command line."""

from __future__ import annotations

import argparse
import json
import logging
import re
import sys
from dataclasses import asdict

from vidaa.client import VidaaTV
from vidaa.completion import SHELLS, render_completion
from vidaa.config import VidaaConfig, default_config_path
from vidaa.errors import VidaaError
from vidaa.keys import normalize_key
from vidaa.models import App, DeviceInfo, Source, TvState
from vidaa.parsing import validate_volume

_PIN = re.compile(r"\d{4}\Z")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="vidaa",
        description=(
            "Control a Hisense VIDAA TV on the local network. This is a remote, not a jailbreak."
        ),
    )
    parser.add_argument(
        "-c",
        "--config",
        help=(
            "Path to config.yaml (default: ./config.yaml, then $XDG_CONFIG_HOME/vidaa/config.yaml)"
        ),
    )
    parser.add_argument("--json", action="store_true", help="Print JSON")
    parser.add_argument("-v", "--verbose", action="store_true", help="Log connection steps")
    commands = parser.add_subparsers(dest="command", required=True)

    pair = commands.add_parser("pair", help="Show the on-screen PIN prompt and store tokens")
    pair.add_argument("--pin", help="4-digit PIN shown on the TV")

    commands.add_parser("refresh", help="Refresh the access token")
    commands.add_parser("state", help="Read standby, source, and volume")
    commands.add_parser("power", help="Send KEY_POWER (toggle while MQTT is up)")
    commands.add_parser("wake", help="Wake-on-LAN")
    commands.add_parser("volup", help="Send KEY_VOLUMEUP")
    commands.add_parser("voldown", help="Send KEY_VOLUMEDOWN")
    commands.add_parser("mute", help="Send KEY_MUTE")

    volume = commands.add_parser("volume", help="Set absolute volume from 0 to 100")
    volume.add_argument("level", type=int)

    key = commands.add_parser("key", help="Send a KEY_… remote code")
    key.add_argument("name")

    commands.add_parser("sources", help="List inputs")
    source = commands.add_parser("source", help="Switch input by id or name")
    source.add_argument("source")

    commands.add_parser("apps", help="List installed apps")
    launch = commands.add_parser("launch", help="Launch an installed app by name, url, or id")
    launch.add_argument("name")

    commands.add_parser("info", help="Show pairing status and any device info the TV returns")

    completion = commands.add_parser("completion", help="Print a bash or zsh completion script")
    completion.add_argument("shell", choices=SHELLS)

    for subparser in commands.choices.values():
        subparser.add_argument(
            "--json",
            action="store_true",
            default=argparse.SUPPRESS,
            help="Print JSON",
        )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.INFO if args.verbose else logging.WARNING,
        format="%(levelname)s %(message)s",
    )
    if args.command == "completion":
        return _cmd_completion(args, parser)
    problem = _precheck(args)
    if problem is not None:
        return _fail(args, problem)
    try:
        config = VidaaConfig.load(default_config_path(args.config))
        with VidaaTV(config) as tv:
            return _dispatch(args, tv)
    except VidaaError as exc:
        return _fail(args, str(exc))
    except OSError as exc:
        return _fail(args, f"Network error: {exc.strerror or exc}")
    except KeyboardInterrupt:
        return 130


def _cmd_completion(args: argparse.Namespace, parser: argparse.ArgumentParser) -> int:
    script = render_completion(args.shell, parser)
    if args.json:
        print(json.dumps({"shell": args.shell, "script": script}, indent=2))
    else:
        sys.stdout.write(script if script.endswith("\n") else script + "\n")
    return 0


def _fail(args: argparse.Namespace, message: str) -> int:
    if args.json:
        print(json.dumps({"ok": False, "error": message}), file=sys.stderr)
    else:
        print(message, file=sys.stderr)
    return 1


def _precheck(args: argparse.Namespace) -> str | None:
    if args.command == "volume":
        try:
            validate_volume(args.level)
        except VidaaError as exc:
            return str(exc)
    elif args.command == "key":
        try:
            args.name = normalize_key(args.name)
        except VidaaError as exc:
            return str(exc)
    elif args.command == "pair" and args.pin is not None and not _PIN.fullmatch(args.pin):
        return "PIN must be 4 digits"
    return None


def _dispatch(args: argparse.Namespace, tv: VidaaTV) -> int:
    command = args.command
    if command == "pair":
        return _cmd_pair(args, tv)
    if command == "refresh":
        tv.refresh()
        _emit(args, {"ok": True}, "Refreshed the access token.")
    elif command == "state":
        state = tv.get_state()
        _emit(args, _state_dict(state), _format_state(state))
    elif command == "power":
        tv.power()
        _emit(args, {"ok": True, "key": "KEY_POWER"}, "Sent KEY_POWER.")
    elif command == "wake":
        macs = tv.wake()
        _emit(args, {"ok": True, "sent": macs}, f"Sent Wake-on-LAN to {len(macs)} address(es).")
    elif command == "volup":
        tv.volume_up()
        _emit(args, {"ok": True, "key": "KEY_VOLUMEUP"}, "Sent KEY_VOLUMEUP.")
    elif command == "voldown":
        tv.volume_down()
        _emit(args, {"ok": True, "key": "KEY_VOLUMEDOWN"}, "Sent KEY_VOLUMEDOWN.")
    elif command == "mute":
        tv.mute()
        _emit(args, {"ok": True, "key": "KEY_MUTE"}, "Sent KEY_MUTE.")
    elif command == "volume":
        level = tv.set_volume(args.level)
        _emit(args, {"volume": level}, f"Volume set to {level}.")
    elif command == "key":
        sent = tv.send_key(args.name)
        _emit(args, {"ok": True, "key": sent}, f"Sent {sent}.")
    elif command == "sources":
        sources = tv.list_sources()
        _emit(args, [_source_dict(item) for item in sources], _format_sources(sources))
    elif command == "source":
        chosen = tv.set_source(args.source)
        _emit(args, {"source_id": chosen}, f"Switched to source {chosen}.")
    elif command == "apps":
        apps = tv.list_apps()
        _emit(args, [_app_dict(item) for item in apps], _format_apps(apps))
    elif command == "launch":
        app = tv.launch_app(args.name)
        _emit(args, _app_dict(app), f"Launched {app.name}.")
    elif command == "info":
        info = tv.info()
        _emit(args, _info_dict(info), _format_info(info))
    else:
        raise VidaaError(f"Unknown command {command}")
    return 0


def _cmd_pair(args: argparse.Namespace, tv: VidaaTV) -> int:
    challenge = tv.start_pairing()
    if challenge.paired:
        _emit(args, {"ok": True, "paired": True}, "Paired. Tokens saved.")
        return 0
    pin = args.pin
    if not pin:
        if not challenge.pin_required:
            raise VidaaError("TV did not ask for a PIN and did not issue tokens.")
        if not sys.stdin.isatty():
            raise VidaaError("Pass --pin with the 4 digits shown on the TV")
        pin = input("PIN shown on the TV: ").strip()
    tv.submit_pin(pin)
    _emit(args, {"ok": True, "paired": True}, "Paired. Tokens saved.")
    return 0


def _emit(args: argparse.Namespace, payload: object, text: str) -> None:
    if args.json:
        print(json.dumps(payload, indent=2))
    else:
        print(text)


def _state_dict(state: TvState) -> dict[str, object]:
    return {
        "state": state.state_type,
        "on": state.on,
        "standby": state.standby,
        "source_id": state.source_id,
        "source_name": state.source_name,
        "display_name": state.display_name,
        "channel_name": state.channel_name,
        "app_name": state.app_name,
        "volume": state.volume,
        "muted": state.muted,
    }


def _format_state(state: TvState) -> str:
    lines = [f"state: {state.state_type}", f"on: {'yes' if state.on else 'no'}"]
    if state.standby:
        lines.append("standby: yes")
    if state.source_name or state.source_id:
        label = state.source_name or state.display_name or ""
        ident = state.source_id or ""
        lines.append(f"source: {label} ({ident})".rstrip())
    if state.channel_name:
        lines.append(f"channel: {state.channel_name}")
    if state.app_name:
        lines.append(f"app: {state.app_name}")
    if state.volume is not None:
        lines.append(f"volume: {state.volume}")
    if state.muted is not None:
        lines.append(f"mute: {'on' if state.muted else 'off'}")
    return "\n".join(lines)


def _source_dict(source: Source) -> dict[str, object]:
    return {
        "source_id": source.source_id,
        "name": source.name,
        "display_name": source.display_name,
        "has_signal": source.has_signal,
    }


def _format_sources(sources: list[Source]) -> str:
    if not sources:
        return "No sources reported."
    lines = []
    for source in sources:
        display = ""
        if source.display_name and source.display_name != source.name:
            display = f"  {source.display_name}"
        signal = ""
        if source.has_signal is not None:
            signal = "  signal" if source.has_signal else "  no signal"
        lines.append(f"{source.source_id:<4} {source.name}{display}{signal}")
    return "\n".join(lines)


def _app_dict(app: App) -> dict[str, object]:
    return {
        "name": app.name,
        "url": app.url,
        "app_id": app.app_id,
        "url_type": app.url_type,
        "store_type": app.store_type,
    }


def _format_apps(apps: list[App]) -> str:
    if not apps:
        return "No apps reported."
    lines = []
    for app in apps:
        extra = app.url or app.app_id or ""
        lines.append(f"{app.name}  {extra}".rstrip())
    return "\n".join(lines)


def _info_dict(info: DeviceInfo) -> dict[str, object]:
    return asdict(info)


def _format_info(info: DeviceInfo) -> str:
    lines = [
        f"host: {info.host}",
        f"port: {info.port}",
        f"auth: {info.auth}",
        f"uuid: {info.uuid}",
        f"client_id: {info.client_id}",
        f"paired: {'yes' if info.paired else 'no'}",
        f"access expires: {info.access_expires_at or 'none'}",
        f"refresh expires: {info.refresh_expires_at or 'none'}",
        f"online: {'yes' if info.online else 'no'}",
    ]
    if info.error:
        lines.append(f"error: {info.error}")
    if info.tv:
        lines.append("tv: " + json.dumps(info.tv, sort_keys=True))
    return "\n".join(lines)
