"""CLI parsing and dispatch. The TV client is replaced."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tests.support import write_config
from vidaa.cli import build_parser, main
from vidaa.errors import VidaaError
from vidaa.models import App, DeviceInfo, Source, TvState


class StubTV:
    def __init__(self, config: object) -> None:
        self.config = config
        self.calls: list[tuple[object, ...]] = []

    def __enter__(self) -> StubTV:
        return self

    def __exit__(self, *_exc: object) -> bool:
        return False

    def close(self) -> None:
        return None

    def get_state(self) -> TvState:
        self.calls.append(("get_state",))
        return TvState(
            state_type="livetv",
            source_id="0",
            source_name="TV",
            volume=10,
            muted=False,
        )

    def power(self) -> None:
        self.calls.append(("power",))

    def wake(self) -> list[str]:
        self.calls.append(("wake",))
        return ["02:00:00:00:00:0a"]

    def volume_up(self) -> None:
        self.calls.append(("volume_up",))

    def volume_down(self) -> None:
        self.calls.append(("volume_down",))

    def mute(self) -> None:
        self.calls.append(("mute",))

    def set_volume(self, level: int) -> int:
        self.calls.append(("set_volume", level))
        return level

    def send_key(self, key: str) -> str:
        self.calls.append(("send_key", key))
        return key

    def list_sources(self) -> list[Source]:
        self.calls.append(("list_sources",))
        return [Source("4", "HDMI1", "HDMI 1", True)]

    def set_source(self, source: str) -> str:
        self.calls.append(("set_source", source))
        return source

    def list_apps(self) -> list[App]:
        self.calls.append(("list_apps",))
        return [App("Netflix", "netflix", "16", 37, 0)]

    def launch_app(self, name: str) -> App:
        self.calls.append(("launch_app", name))
        return App(name, "netflix", None, 37, 0)

    def refresh(self) -> None:
        self.calls.append(("refresh",))

    def info(self) -> DeviceInfo:
        self.calls.append(("info",))
        return DeviceInfo(
            host="tv.example",
            port=36669,
            auth="modern",
            uuid="02:00:00:00:00:01",
            client_id="client",
            paired=True,
            access_expires_at=None,
            refresh_expires_at=None,
            online=True,
        )

    def start_pairing(self) -> object:
        self.calls.append(("start_pairing",))

        class Challenge:
            pin_required = True
            paired = False

        return Challenge()

    def submit_pin(self, pin: str) -> None:
        self.calls.append(("submit_pin", pin))


@pytest.mark.parametrize(
    ("argv", "call"),
    [
        (["state"], ("get_state",)),
        (["power"], ("power",)),
        (["wake"], ("wake",)),
        (["volup"], ("volume_up",)),
        (["voldown"], ("volume_down",)),
        (["mute"], ("mute",)),
        (["volume", "40"], ("set_volume", 40)),
        (["key", "key_home"], ("send_key", "KEY_HOME")),
        (["sources"], ("list_sources",)),
        (["source", "4"], ("set_source", "4")),
        (["apps"], ("list_apps",)),
        (["launch", "Netflix"], ("launch_app", "Netflix")),
        (["refresh"], ("refresh",)),
        (["info"], ("info",)),
    ],
)
def test_commands_dispatch(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    argv: list[str],
    call: tuple[object, ...],
) -> None:
    config = write_config(tmp_path)
    created: list[StubTV] = []

    def factory(loaded: object) -> StubTV:
        stub = StubTV(loaded)
        created.append(stub)
        return stub

    monkeypatch.setattr("vidaa.cli.VidaaTV", factory)
    assert main(["-c", str(config.source_path), *argv]) == 0
    assert created[0].calls[0] == call
    output = capsys.readouterr().out
    assert output.strip()


def test_parser_accepts_the_command_set() -> None:
    args = build_parser().parse_args(["-c", "config.yaml", "--json", "volume", "12"])
    assert args.command == "volume"
    assert args.level == 12
    assert args.json is True
    assert args.config == "config.yaml"


def test_parser_accepts_json_after_the_subcommand() -> None:
    args = build_parser().parse_args(["volume", "12", "--json"])
    assert args.command == "volume"
    assert args.level == 12
    assert args.json is True


def test_invalid_arguments_fail_before_connecting(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["volume", "101"]) == 1
    assert "0 to 100" in capsys.readouterr().err
    assert main(["key", "drop"]) == 1
    assert "KEY_" in capsys.readouterr().err
    assert main(["pair", "--pin", "12"]) == 1
    assert "4 digits" in capsys.readouterr().err


def test_missing_config(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    missing = tmp_path / "missing.yaml"
    assert main(["-c", str(missing), "state"]) == 1
    assert "Config file not found" in capsys.readouterr().err


@pytest.mark.parametrize("argv", [["--json", "state"], ["state", "--json"]])
def test_json_state(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    argv: list[str],
) -> None:
    config = write_config(tmp_path)
    monkeypatch.setattr("vidaa.cli.VidaaTV", lambda _config: StubTV(_config))
    assert main(["-c", str(config.source_path), *argv]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["state"] == "livetv"
    assert payload["volume"] == 10
    assert payload["on"] is True


def test_json_precheck_error_goes_to_stderr(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["volume", "101", "--json"]) == 1
    captured = capsys.readouterr()
    payload = json.loads(captured.err)
    assert payload["ok"] is False
    assert "0 to 100" in payload["error"]
    assert captured.out == ""


def test_json_vidaa_error_goes_to_stderr(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    config = write_config(tmp_path)

    class Broken(StubTV):
        def get_state(self) -> TvState:
            raise VidaaError("TV did not report state")

    monkeypatch.setattr("vidaa.cli.VidaaTV", lambda _config: Broken(_config))
    assert main(["-c", str(config.source_path), "--json", "state"]) == 1
    captured = capsys.readouterr()
    payload = json.loads(captured.err)
    assert payload == {"ok": False, "error": "TV did not report state"}
    assert captured.out == ""


def test_json_oserror_goes_to_stderr(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    config = write_config(tmp_path)

    def boom(_config: object) -> StubTV:
        raise OSError("connection refused")

    monkeypatch.setattr("vidaa.cli.VidaaTV", boom)
    assert main(["-c", str(config.source_path), "state", "--json"]) == 1
    captured = capsys.readouterr()
    payload = json.loads(captured.err)
    assert payload["ok"] is False
    assert payload["error"].startswith("Network error:")
    assert "connection refused" in payload["error"]
    assert captured.out == ""


def test_pair_command(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    config = write_config(tmp_path)
    monkeypatch.setattr("vidaa.cli.VidaaTV", lambda _config: StubTV(_config))
    assert main(["-c", str(config.source_path), "pair", "--pin", "1234"]) == 0
    assert "Tokens saved" in capsys.readouterr().out


def test_command_errors_stay_on_stderr(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    config = write_config(tmp_path)

    class Broken(StubTV):
        def get_state(self) -> TvState:
            raise VidaaError("TV did not report state")

    monkeypatch.setattr("vidaa.cli.VidaaTV", lambda _config: Broken(_config))
    assert main(["-c", str(config.source_path), "state"]) == 1
    captured = capsys.readouterr()
    assert "TV did not report state" in captured.err
    assert "Traceback" not in captured.err


def test_help_lists_commands() -> None:
    with pytest.raises(SystemExit) as caught:
        main(["--help"])
    assert caught.value.code == 0
