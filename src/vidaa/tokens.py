"""Persistent pairing file.

The file is created mode ``0o600`` and tightened back to that mode if a copy
was made world-readable. Token values are never included in ``repr``.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from vidaa.credentials import PROFILES, AuthProfile
from vidaa.errors import ConfigError

_DAY = 24 * 60 * 60


@dataclass(frozen=True)
class StoredSession:
    """Identity plus any tokens the TV has issued."""

    uuid: str
    auth: AuthProfile
    client_id: str | None = None
    access_token: str | None = None
    access_issued_at: int | None = None
    access_days: int | None = None
    refresh_token: str | None = None
    refresh_issued_at: int | None = None
    refresh_days: int | None = None
    static_paired: bool = False

    def __repr__(self) -> str:
        paired = self.access_token is not None or self.static_paired
        return f"StoredSession(uuid={self.uuid!r}, auth={self.auth!r}, paired={paired})"

    def access_expiry(self) -> int | None:
        if self.access_issued_at is None or self.access_days is None or not self.access_token:
            return None
        return self.access_issued_at + self.access_days * _DAY

    def refresh_expiry(self) -> int | None:
        if self.refresh_issued_at is None or self.refresh_days is None or not self.refresh_token:
            return None
        return self.refresh_issued_at + self.refresh_days * _DAY

    def access_valid(self, now: int) -> bool:
        expiry = self.access_expiry()
        return expiry is not None and now < expiry

    def refresh_valid(self, now: int) -> bool:
        expiry = self.refresh_expiry()
        return expiry is not None and now < expiry

    def access_needs_refresh(self, now: int, margin_seconds: int) -> bool:
        expiry = self.access_expiry()
        if expiry is None:
            return bool(self.refresh_token)
        return expiry - now <= margin_seconds

    def paired(self, now: int) -> bool:
        if self.auth == "static" and self.static_paired:
            return True
        return self.access_valid(now) or self.refresh_valid(now)


def load_session(path: Path) -> StoredSession | None:
    """Load a token file, or return ``None`` when it does not exist yet."""
    if not path.exists():
        return None
    if not path.is_file():
        raise ConfigError(f"Token path is not a file: {path}")
    _tighten(path)
    try:
        raw = path.read_text(encoding="utf-8")
        data = json.loads(raw)
    except OSError as exc:
        raise ConfigError(f"Could not read the token file: {exc.strerror or exc}") from exc
    except json.JSONDecodeError as exc:
        raise ConfigError("Token file is not valid JSON") from exc
    if not isinstance(data, dict):
        raise ConfigError("Token file is not a JSON object")
    return _from_json(data)


def save_session(path: Path, session: StoredSession) -> None:
    """Atomically replace the token file and force mode ``0o600``."""
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(_to_json(session), indent=2) + "\n"
    temporary = path.with_name(path.name + ".tmp")
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temporary, 0o600)
        os.replace(temporary, path)
    except OSError:
        if temporary.exists():
            temporary.unlink()
        raise
    os.chmod(path, 0o600)


def _tighten(path: Path) -> None:
    mode = path.stat().st_mode & 0o777
    if mode & 0o077:
        os.chmod(path, 0o600)


def _from_json(data: dict[str, object]) -> StoredSession:
    uuid = data.get("uuid")
    if not isinstance(uuid, str) or not uuid.strip():
        raise ConfigError("Token file is missing uuid")
    auth = data.get("auth", "modern")
    if not isinstance(auth, str) or auth not in PROFILES:
        raise ConfigError("Token file has an unknown auth profile")
    return StoredSession(
        uuid=uuid,
        auth=cast(AuthProfile, auth),
        client_id=_text(data.get("client_id")),
        access_token=_text(data.get("accesstoken")),
        access_issued_at=_int(data.get("accesstoken_time")),
        access_days=_int(data.get("accesstoken_duration_day")),
        refresh_token=_text(data.get("refreshtoken")),
        refresh_issued_at=_int(data.get("refreshtoken_time")),
        refresh_days=_int(data.get("refreshtoken_duration_day")),
        static_paired=bool(data.get("static_paired", False)),
    )


def _to_json(session: StoredSession) -> dict[str, object]:
    return {
        "version": 1,
        "uuid": session.uuid,
        "auth": session.auth,
        "client_id": session.client_id,
        "static_paired": session.static_paired,
        "accesstoken": session.access_token,
        "accesstoken_time": session.access_issued_at,
        "accesstoken_duration_day": session.access_days,
        "refreshtoken": session.refresh_token,
        "refreshtoken_time": session.refresh_issued_at,
        "refreshtoken_duration_day": session.refresh_days,
    }


def _text(value: object) -> str | None:
    if isinstance(value, str) and value.strip():
        return value
    return None


def _int(value: object) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        try:
            return int(value.strip())
        except ValueError:
            return None
    return None
