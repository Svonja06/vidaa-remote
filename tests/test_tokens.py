"""Token file permissions, expiry, and redaction."""

from __future__ import annotations

import json
import os
from pathlib import Path

from vidaa.errors import ConfigError
from vidaa.tokens import StoredSession, load_session, save_session

NOW = 1_700_000_000


def _session() -> StoredSession:
    return StoredSession(
        uuid="02:00:00:00:00:01",
        auth="modern",
        client_id="client",
        access_token="access-example",
        access_issued_at=NOW,
        access_days=2,
        refresh_token="refresh-example",
        refresh_issued_at=NOW,
        refresh_days=30,
    )


def test_save_is_mode_600_and_round_trips(tmp_path: Path) -> None:
    path = tmp_path / "nested" / "tokens.json"
    save_session(path, _session())
    assert (path.stat().st_mode & 0o777) == 0o600
    loaded = load_session(path)
    assert loaded == _session()
    assert "access-example" not in repr(loaded)
    assert "refresh-example" not in repr(loaded)


def test_load_tightens_a_world_readable_file(tmp_path: Path) -> None:
    path = tmp_path / "tokens.json"
    path.write_text(json.dumps({"uuid": "02:00:00:00:00:01", "auth": "modern"}), encoding="utf-8")
    os.chmod(path, 0o644)
    loaded = load_session(path)
    assert loaded is not None
    assert (path.stat().st_mode & 0o777) == 0o600
    assert not loaded.paired(NOW)


def test_expiry(tmp_path: Path) -> None:
    session = _session()
    assert session.access_valid(NOW + 3600)
    assert not session.access_valid(NOW + 3 * 86400)
    assert session.access_needs_refresh(NOW + 2 * 86400 - 1800, 6 * 3600)
    assert not session.access_needs_refresh(NOW + 3600, 6 * 3600)
    assert session.refresh_valid(NOW + 10 * 86400)
    assert not session.refresh_valid(NOW + 31 * 86400)
    assert session.paired(NOW)
    path = tmp_path / "tokens.json"
    path.write_text("{", encoding="utf-8")
    try:
        load_session(path)
    except ConfigError as exc:
        assert "JSON" in str(exc)
    else:
        raise AssertionError("expected ConfigError")
