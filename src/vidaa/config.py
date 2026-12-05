"""YAML configuration. Nothing in here is hardcoded to one household."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from vidaa.credentials import PROFILES, AuthProfile, normalize_mac
from vidaa.errors import ConfigError
from vidaa.protocol import MQTT_PORT, WOL_BROADCAST, WOL_PORT


@dataclass(frozen=True)
class VidaaConfig:
    host: str
    port: int
    uuid: str | None
    ethernet_mac: str | None
    wifi_mac: str | None
    wol_broadcast: str
    wol_port: int
    cert_file: Path
    key_file: Path
    ca_file: Path | None
    token_path: Path
    auth: AuthProfile
    timeout: float
    refresh_margin: int
    source_path: Path

    @classmethod
    def load(cls, path: str | Path) -> VidaaConfig:
        source = Path(path).expanduser()
        if not source.is_file():
            raise ConfigError(
                f"Config file not found: {source}. Copy config.example.yaml to config.yaml "
                "and fill in the placeholders."
            )
        try:
            loaded = yaml.safe_load(source.read_text(encoding="utf-8"))
        except OSError as exc:
            raise ConfigError(f"Could not read {source}: {exc.strerror or exc}") from exc
        except yaml.YAMLError as exc:
            raise ConfigError(f"Could not parse {source.name}") from exc
        if not isinstance(loaded, dict):
            raise ConfigError(f"{source.name} must be a YAML mapping")
        return cls.from_mapping(loaded, source_path=source)

    @classmethod
    def from_mapping(cls, data: dict[str, Any], *, source_path: Path) -> VidaaConfig:
        base = source_path.expanduser().resolve().parent
        host = _host(data.get("host"))
        port = _port(data.get("port", MQTT_PORT))
        uuid = _optional_mac(data.get("uuid"), "uuid")
        ethernet = _optional_mac(data.get("ethernet_mac"), "ethernet_mac")
        wifi = _optional_mac(data.get("wifi_mac"), "wifi_mac")
        auth = _auth(data.get("auth", "modern"))
        timeout = _positive_number(data.get("timeout", 10), "timeout")
        margin_hours = _non_negative_number(
            data.get("refresh_margin_hours", 6),
            "refresh_margin_hours",
        )
        cert = _required_path(data.get("cert"), "cert", base)
        key = _required_path(data.get("key"), "key", base)
        ca = _optional_path(data.get("ca"), "ca", base)
        token_raw = data.get("token_path", "tokens.json")
        token_path = _required_path(token_raw, "token_path", base)
        return cls(
            host=host,
            port=port,
            uuid=uuid,
            ethernet_mac=ethernet,
            wifi_mac=wifi,
            wol_broadcast=_ipv4(data.get("wol_broadcast", WOL_BROADCAST), "wol_broadcast"),
            wol_port=_port(data.get("wol_port", WOL_PORT), field="wol_port"),
            cert_file=cert,
            key_file=key,
            ca_file=ca,
            token_path=token_path,
            auth=auth,
            timeout=timeout,
            refresh_margin=int(margin_hours * 3600),
            source_path=source_path,
        )


def default_config_path(explicit: str | None = None) -> Path:
    """Resolve ``--config``, ``VIDAA_CONFIG``, ``./config.yaml``, then the XDG path."""
    if explicit:
        return Path(explicit).expanduser()
    env = os.environ.get("VIDAA_CONFIG")
    if env:
        return Path(env).expanduser()
    local = Path("config.yaml")
    if local.is_file():
        return local
    xdg = os.environ.get("XDG_CONFIG_HOME")
    root = Path(xdg).expanduser() if xdg else Path.home() / ".config"
    return root / "vidaa" / "config.yaml"


def _host(value: object) -> str:
    if not isinstance(value, str):
        raise ConfigError("host must be the TV's LAN IP or a hostname")
    text = value.strip()
    if not text or any(char in text for char in " \t/\\@<>"):
        raise ConfigError(
            "host must be the TV's LAN IP or a hostname, "
            "with no scheme, credentials, or placeholders"
        )
    if len(text) > 253:
        raise ConfigError("host is too long")
    return text


def _optional_mac(value: object, field: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ConfigError(f"{field} must be a MAC address")
    text = value.strip()
    if not text:
        return None
    try:
        return normalize_mac(text)
    except ValueError as exc:
        raise ConfigError(f"{field} must be a MAC address, for example 02:00:00:00:00:01") from exc


def _auth(value: object) -> AuthProfile:
    if not isinstance(value, str) or value.strip().lower() not in PROFILES:
        joined = ", ".join(PROFILES)
        raise ConfigError(f"auth must be one of: {joined}")
    return value.strip().lower()  # type: ignore[return-value]


def _port(value: object, field: str = "port") -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 65535:
        raise ConfigError(f"{field} must be a TCP or UDP port")
    return value


def _positive_number(value: object, field: str) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float) or value <= 0:
        raise ConfigError(f"{field} must be a positive number of seconds")
    return float(value)


def _non_negative_number(value: object, field: str) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float) or value < 0:
        raise ConfigError(f"{field} must be zero or a positive number of hours")
    return float(value)


def _ipv4(value: object, field: str) -> str:
    if not isinstance(value, str):
        raise ConfigError(f"{field} must be an IPv4 address")
    parts = value.strip().split(".")
    if len(parts) != 4:
        raise ConfigError(f"{field} must be an IPv4 address")
    numbers: list[int] = []
    for part in parts:
        try:
            number = int(part)
        except ValueError as exc:
            raise ConfigError(f"{field} must be an IPv4 address") from exc
        if number < 0 or number > 255:
            raise ConfigError(f"{field} must be an IPv4 address")
        numbers.append(number)
    return ".".join(str(number) for number in numbers)


def _required_path(value: object, field: str, base: Path) -> Path:
    if not isinstance(value, str) or not value.strip():
        raise ConfigError(f"{field} must be a file path")
    return _resolve(base, value.strip())


def _optional_path(value: object, field: str, base: Path) -> Path | None:
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise ConfigError(f"{field} must be a file path or null")
    return _resolve(base, value.strip())


def _resolve(base: Path, value: str) -> Path:
    path = Path(value).expanduser()
    if not path.is_absolute():
        path = base / path
    return path
