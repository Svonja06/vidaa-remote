"""Completion scripts generated from the live CLI parser."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from vidaa.cli import build_parser, main
from vidaa.completion import SHELLS, parser_spec, render_completion
from vidaa.keys import KNOWN_KEYS

SUBCOMMANDS = (
    "pair",
    "refresh",
    "state",
    "power",
    "wake",
    "volup",
    "voldown",
    "mute",
    "volume",
    "key",
    "sources",
    "source",
    "apps",
    "launch",
    "info",
    "completion",
)
FLAGS = ("-c", "--config", "--json", "-v", "--verbose", "-h", "--help", "--pin")


def _forbid_runtime(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("completion must not load config or open MQTT")

    monkeypatch.setattr("vidaa.cli.VidaaConfig.load", boom)
    monkeypatch.setattr("vidaa.cli.VidaaTV", boom)


@pytest.mark.parametrize("shell", SHELLS)
def test_completion_runs_without_config(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    shell: str,
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    monkeypatch.delenv("VIDAA_CONFIG", raising=False)
    _forbid_runtime(monkeypatch)

    assert main(["completion", shell]) == 0
    script = capsys.readouterr().out
    assert script.strip()
    assert "vidaa" in script


@pytest.mark.parametrize(
    "argv",
    [
        ["--json", "completion", "bash"],
        ["completion", "bash", "--json"],
        ["--json", "completion", "zsh"],
        ["completion", "zsh", "--json"],
    ],
)
def test_completion_json_without_config(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    argv: list[str],
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    _forbid_runtime(monkeypatch)

    assert main(argv) == 0
    payload = json.loads(capsys.readouterr().out)
    expected_shell = "zsh" if "zsh" in argv else "bash"
    assert payload["shell"] == expected_shell
    assert "vidaa" in payload["script"]
    for command in SUBCOMMANDS:
        assert command in payload["script"]


@pytest.mark.parametrize("shell", SHELLS)
def test_generated_scripts_include_commands_keys_and_flags(shell: str) -> None:
    script = render_completion(shell, build_parser())
    for command in SUBCOMMANDS:
        assert command in script
    for key in sorted(KNOWN_KEYS):
        assert key in script
    for flag in FLAGS:
        assert flag in script
    assert "bash" in script
    assert "zsh" in script
    assert "compgen -f" in script or "_files" in script


def test_parser_spec_reads_live_definitions() -> None:
    spec = parser_spec(build_parser())
    assert {command.name for command in spec.commands} == set(SUBCOMMANDS)
    assert "-c" in spec.value_flags
    assert "--config" in spec.value_flags
    pair = next(command for command in spec.commands if command.name == "pair")
    assert "--pin" in pair.flags
    key = next(command for command in spec.commands if command.name == "key")
    assert key.complete_keys is True
    completion = next(command for command in spec.commands if command.name == "completion")
    assert completion.choices == SHELLS


def test_bash_script_passes_syntax_check(tmp_path: Path) -> None:
    bash = shutil.which("bash")
    if bash is None:
        pytest.skip("bash is not available")
    script_path = tmp_path / "vidaa.bash"
    script_path.write_text(render_completion("bash", build_parser()), encoding="utf-8")
    subprocess.run([bash, "-n", str(script_path)], check=True)


def test_unsupported_shell_is_rejected() -> None:
    with pytest.raises(ValueError, match="unsupported shell"):
        render_completion("fish", build_parser())


def test_parser_without_subcommands_has_no_commands() -> None:
    spec = parser_spec(argparse.ArgumentParser())
    assert spec.commands == ()
