"""Configuration loading."""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.support import write_config
from vidaa.config import VidaaConfig, default_config_path
from vidaa.errors import ConfigError


def test_relative_paths_follow_the_config_file(tmp_path: Path) -> None:
    config = write_config(tmp_path)
    assert config.host == "tv.example"
    assert config.port == 36669
    assert config.uuid == "02:00:00:00:00:01"
    assert config.ethernet_mac == "02:00:00:00:00:0a"
    assert config.token_path == tmp_path / "tokens.json"
    assert config.cert_file == tmp_path / "client.pem"
    assert config.auth == "modern"
    assert config.refresh_margin == 6 * 3600
    assert config.ca_file is None


def test_rejects_bad_values(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="host"):
        write_config(tmp_path, host="<LAN_IP>")
    with pytest.raises(ConfigError, match="ethernet_mac"):
        write_config(tmp_path, ethernet_mac="<MAC>")
    with pytest.raises(ConfigError, match="auth"):
        write_config(tmp_path, auth="middle")
    with pytest.raises(ConfigError, match="port"):
        write_config(tmp_path, port=0)


def test_example_config_is_a_placeholder() -> None:
    example = Path("config.example.yaml")
    text = example.read_text(encoding="utf-8")
    assert "<LAN_IP>" in text
    assert "<MAC>" in text
    with pytest.raises(ConfigError):
        VidaaConfig.load(example)


def test_default_config_path_prefers_explicit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("VIDAA_CONFIG", raising=False)
    chosen = tmp_path / "custom.yaml"
    assert default_config_path(str(chosen)) == chosen
