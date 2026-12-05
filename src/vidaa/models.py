"""Typed values returned by the client."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class TvState:
    """One snapshot of what the TV says it is doing."""

    state_type: str
    source_id: str | None = None
    source_name: str | None = None
    display_name: str | None = None
    channel_name: str | None = None
    app_name: str | None = None
    volume: int | None = None
    muted: bool | None = None
    raw: dict[str, Any] = field(default_factory=dict)

    @property
    def standby(self) -> bool:
        """True only for ``fake_sleep_0``.

        ``fake_sleep_1`` means the set is waking, not that it is asleep.
        """
        return self.state_type == "fake_sleep_0"

    @property
    def on(self) -> bool:
        return self.state_type not in {"fake_sleep_0", "off", "standby", "unknown"}


@dataclass(frozen=True)
class VolumeStatus:
    level: int | None = None
    muted: bool | None = None


@dataclass(frozen=True)
class Source:
    source_id: str
    name: str
    display_name: str | None = None
    has_signal: bool | None = None


@dataclass(frozen=True)
class App:
    name: str
    url: str | None = None
    app_id: str | None = None
    url_type: int | None = None
    store_type: int | None = None


@dataclass(frozen=True)
class TokenGrant:
    """Access and refresh tokens from a ``tokenissuance`` message."""

    access_token: str
    refresh_token: str
    access_issued_at: int
    access_days: int
    refresh_issued_at: int
    refresh_days: int


@dataclass(frozen=True)
class PairingChallenge:
    """Result of asking the TV to show a PIN.

    ``pin_required`` means a code is on the screen. ``paired`` means tokens
    were stored and the session is ready.
    """

    pin_required: bool
    paired: bool


@dataclass(frozen=True)
class DeviceInfo:
    """Local pairing status plus whatever device info the TV volunteered."""

    host: str
    port: int
    auth: str
    uuid: str
    client_id: str
    paired: bool
    access_expires_at: str | None
    refresh_expires_at: str | None
    online: bool
    tv: dict[str, Any] | None = None
    error: str | None = None
