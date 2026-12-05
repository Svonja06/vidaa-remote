"""Parse JSON payloads the TV publishes.

The same fact shows up under different key names depending on the firmware,
so the parsers accept the shapes seen in public captures and ignore the rest.
"""

from __future__ import annotations

import json
from typing import Any

from vidaa.errors import VidaaError
from vidaa.models import App, Source, TokenGrant, TvState, VolumeStatus

_APP_STATE_TYPES = {"app", "applaunch", "remote_app"}
_SOURCE_KEYS = ("sourcelist", "sourceList", "sources")
_APP_KEYS = ("applist", "appList", "apps")


def validate_volume(level: int) -> int:
    """Return ``level`` when it is an integer from 0 to 100."""
    if isinstance(level, bool) or not isinstance(level, int) or not 0 <= level <= 100:
        raise VidaaError("Volume must be an integer from 0 to 100")
    return level


def parse_state(payload: str) -> TvState | None:
    data = _object(payload)
    if data is None or "statetype" not in data:
        return None
    state_type = str(data["statetype"])
    app_name = None
    if state_type in _APP_STATE_TYPES:
        app_name = _text(data, "name") or _text(data, "appname")
    return TvState(
        state_type=state_type,
        source_id=_text(data, "sourceid"),
        source_name=_text(data, "sourcename"),
        display_name=_text(data, "displayname"),
        channel_name=_text(data, "channel_name"),
        app_name=app_name,
        raw=dict(data),
    )


def parse_volume(payload: str) -> VolumeStatus | None:
    text = payload.strip()
    if not text:
        return None
    if text.isdigit():
        level = int(text)
        if 0 <= level <= 100:
            return VolumeStatus(level=level)
        return None
    data = _object(text)
    if data is None:
        return None
    level = _first_int(data, ("volume_value", "volume", "volumevalue"))
    if level is not None and not 0 <= level <= 100:
        level = None
    muted = _first_bool(data, ("mute", "ismute", "muted", "volume_mute"))
    if level is None and muted is None:
        return None
    return VolumeStatus(level=level, muted=muted)


def parse_sources(payload: str) -> list[Source]:
    items = _items(payload, _SOURCE_KEYS)
    sources: list[Source] = []
    for item in items:
        source_id = item.get("sourceid", item.get("source_id", item.get("id")))
        if source_id is None:
            continue
        name = _text(item, "sourcename") or _text(item, "name") or str(source_id)
        sources.append(
            Source(
                source_id=str(source_id),
                name=name,
                display_name=_text(item, "displayname"),
                has_signal=_signal(item),
            )
        )
    return sources


def parse_apps(payload: str) -> list[App]:
    items = _items(payload, _APP_KEYS)
    apps: list[App] = []
    for item in items:
        name = _text(item, "name") or _text(item, "appName") or _text(item, "appname")
        if not name:
            continue
        apps.append(
            App(
                name=name,
                url=_text(item, "url"),
                app_id=_text(item, "appId") or _text(item, "appid") or _text(item, "id"),
                url_type=_optional_int(item.get("urlType")),
                store_type=_optional_int(item.get("storeType")),
            )
        )
    return apps


def parse_token_grant(payload: str, *, now: int) -> TokenGrant | None:
    data = _object(payload)
    if data is None:
        return None
    access = data.get("accesstoken")
    refresh = data.get("refreshtoken")
    if not isinstance(access, str) or not isinstance(refresh, str):
        return None
    if not access or not refresh:
        return None
    return TokenGrant(
        access_token=access,
        refresh_token=refresh,
        access_issued_at=_optional_int(data.get("accesstoken_time")) or now,
        access_days=_optional_int(data.get("accesstoken_duration_day")) or 2,
        refresh_issued_at=_optional_int(data.get("refreshtoken_time")) or now,
        refresh_days=_optional_int(data.get("refreshtoken_duration_day")) or 30,
    )


def parse_result_code(payload: str) -> int | None:
    data = _object(payload)
    if data is None or "result" not in data:
        return None
    return _optional_int(data.get("result"))


def parse_connect_result(payload: str) -> int | None:
    data = _object(payload)
    if data is None or "connect_result" not in data:
        return None
    return _optional_int(data.get("connect_result"))


def parse_object(payload: str) -> dict[str, Any] | None:
    return _object(payload)


def resolve_source(sources: list[Source], query: str) -> str | None:
    """Match a source id, name, or display name. Ids win over names."""
    wanted = query.casefold()
    for source in sources:
        if source.source_id.casefold() == wanted:
            return source.source_id
    for source in sources:
        names = (source.name, source.display_name)
        if any(name is not None and name.casefold() == wanted for name in names):
            return source.source_id
    return None


def match_app(apps: list[App], query: str) -> App | None:
    """Match an installed app by name, url, or app id."""
    wanted = query.casefold()
    for app in apps:
        if app.name.casefold() == wanted:
            return app
    for app in apps:
        for value in (app.url, app.app_id):
            if value is not None and value.casefold() == wanted:
                return app
    return None


def launch_body(app: App) -> dict[str, object]:
    """Payload for ``launchapp``. Missing fields fall back to the usual store app shape."""
    body: dict[str, object] = {
        "name": app.name,
        "urlType": 37 if app.url_type is None else app.url_type,
        "storeType": 0 if app.store_type is None else app.store_type,
        "url": app.url or app.name,
    }
    if app.app_id is not None:
        body["appId"] = app.app_id
    return body


def _object(payload: str) -> dict[str, Any] | None:
    try:
        data = json.loads(payload)
    except json.JSONDecodeError:
        return None
    if isinstance(data, dict):
        return data
    return None


def _items(payload: str, wrappers: tuple[str, ...]) -> list[dict[str, Any]]:
    try:
        data = json.loads(payload)
    except json.JSONDecodeError as exc:
        raise ValueError("TV payload was not JSON") from exc
    rows: list[Any]
    if isinstance(data, list):
        rows = data
    elif isinstance(data, dict):
        rows = []
        for key in wrappers:
            wrapped = data.get(key)
            if isinstance(wrapped, list):
                rows = wrapped
                break
        else:
            if data and all(isinstance(value, dict) for value in data.values()):
                rows = list(data.values())
            else:
                raise ValueError("TV payload was not a list")
    else:
        raise ValueError("TV payload was not a list")
    return [row for row in rows if isinstance(row, dict)]


def _text(data: dict[str, Any], key: str) -> str | None:
    value = data.get(key)
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _optional_int(value: object) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, str):
        try:
            return int(value.strip())
        except ValueError:
            return None
    return None


def _first_int(data: dict[str, Any], keys: tuple[str, ...]) -> int | None:
    for key in keys:
        if key in data:
            parsed = _optional_int(data[key])
            if parsed is not None:
                return parsed
    return None


def _first_bool(data: dict[str, Any], keys: tuple[str, ...]) -> bool | None:
    for key in keys:
        if key not in data:
            continue
        value = data[key]
        if isinstance(value, bool):
            return value
        if isinstance(value, int) and value in {0, 1}:
            return bool(value)
        if isinstance(value, str):
            text = value.strip().casefold()
            if text in {"1", "true", "on", "yes"}:
                return True
            if text in {"0", "false", "off", "no"}:
                return False
    return None


def _signal(item: dict[str, Any]) -> bool | None:
    return _first_bool(item, ("has_signal", "is_signal", "signal"))
