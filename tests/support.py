"""Shared fixtures for unit tests. Addresses here are documentation values."""

from __future__ import annotations

import json
from pathlib import Path

import yaml

from vidaa.config import VidaaConfig
from vidaa.tokens import StoredSession, save_session

NOW = 1_700_000_000
UUID = "02:00:00:00:00:01"
ETHERNET = "02:00:00:00:00:0a"
WIFI = "02:00:00:00:00:0b"


def write_config(tmp_path: Path, **overrides: object) -> VidaaConfig:
    cert = tmp_path / "client.pem"
    key = tmp_path / "client.key"
    cert.write_text("not-a-certificate\n", encoding="utf-8")
    key.write_text("not-a-key\n", encoding="utf-8")
    data: dict[str, object] = {
        "host": "tv.example",
        "port": 36669,
        "uuid": UUID,
        "ethernet_mac": ETHERNET,
        "wifi_mac": WIFI,
        "wol_broadcast": "255.255.255.255",
        "wol_port": 9,
        "cert": cert.name,
        "key": key.name,
        "token_path": "tokens.json",
        "auth": "modern",
        "timeout": 0.4,
        "refresh_margin_hours": 6,
    }
    data.update(overrides)
    path = tmp_path / "config.yaml"
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    return VidaaConfig.load(path)


def grant_json(
    access: str = "access-example",
    refresh: str = "refresh-example",
    *,
    issued: int = NOW,
) -> str:
    return json.dumps(
        {
            "accesstoken": access,
            "refreshtoken": refresh,
            "accesstoken_time": issued,
            "accesstoken_duration_day": 2,
            "refreshtoken_time": issued,
            "refreshtoken_duration_day": 30,
        }
    )


def seed_session(config: VidaaConfig, session: StoredSession) -> None:
    save_session(config.token_path, session)


def paired_session(
    *,
    access: str = "access-example",
    refresh: str = "refresh-example",
    issued: int = NOW,
    days: int = 2,
) -> StoredSession:
    return StoredSession(
        uuid=UUID,
        auth="modern",
        client_id="stored-client",
        access_token=access,
        access_issued_at=issued,
        access_days=days,
        refresh_token=refresh,
        refresh_issued_at=issued,
        refresh_days=30,
    )
