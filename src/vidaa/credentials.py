"""MQTT username, password, and client id for a VIDAA TV.

The formulas are community-known parameters of the TV broker. They are not a
personal secret, and they are not a client certificate. See the README for
the public research this follows.
"""

from __future__ import annotations

import hashlib
import re
import secrets
from dataclasses import dataclass
from typing import Literal

AuthProfile = Literal["modern", "legacy", "static"]
PROFILES: tuple[AuthProfile, ...] = ("modern", "legacy", "static")

# Community-known inputs of the dynamic login. Kept here, not in the README.
_PATTERN = "38D65DC30F45109A369A86FCE866A85B"
_SUFFIX_MODERN = "h!i@s#$v%i^d&a*a"
_SUFFIX_LEGACY = "h*i&s%e!r^v0i1c9"
_XOR_CONST = 0x569814772B03A968
_BRAND = "his"
_OPERATION = "vidaacommon"

STATIC_USERNAME = "hisenseservice"
STATIC_PASSWORD = "multimqttservice"

_MAC = re.compile(r"^[0-9a-f]{2}(?::[0-9a-f]{2}){5}$")


@dataclass(frozen=True)
class Credentials:
    """One MQTT CONNECT identity. ``password`` is either a generated login or an access token."""

    client_id: str
    username: str
    password: str
    profile: AuthProfile


def normalize_mac(value: str) -> str:
    """Return ``value`` as lowercase colon-separated hex, or raise ``ValueError``."""
    text = value.strip().lower().replace("-", ":")
    if not _MAC.fullmatch(text):
        shown = text if len(text) <= 32 else text[:32] + "…"
        raise ValueError(f"not a MAC address: {shown}")
    return text


def generate_client_uuid() -> str:
    """A locally administered unicast id shaped like a MAC.

    The TV's dynamic login checks that the id and a short hash of it agree.
    It does not have to be a hardware address. Hardware addresses are only
    used for Wake-on-LAN.
    """
    raw = bytearray(secrets.token_bytes(6))
    raw[0] = (raw[0] | 0x02) & 0xFE
    return ":".join(f"{byte:02x}" for byte in raw)


def generate_credentials(
    uuid: str,
    profile: AuthProfile,
    *,
    timestamp: int | None = None,
) -> Credentials:
    """Build the MQTT client id, username, and password for ``profile``."""
    identity = normalize_mac(uuid)
    if profile == "static":
        compact = identity.replace(":", "")
        return Credentials(
            client_id=f"{compact}$normal",
            username=STATIC_USERNAME,
            password=STATIC_PASSWORD,
            profile=profile,
        )
    if profile not in ("modern", "legacy"):
        raise ValueError(f"unknown auth profile: {profile}")
    if timestamp is None:
        raise ValueError("dynamic credentials need a unix timestamp")

    race = _md5(f"{_PATTERN}${identity}")[:6]
    client_id = f"{identity}${_BRAND}${race}_{_OPERATION}_001"
    if profile == "modern":
        username = f"{_BRAND}${timestamp ^ _XOR_CONST}"
        suffix = _SUFFIX_MODERN
    else:
        username = f"{_BRAND}${timestamp}"
        suffix = _SUFFIX_LEGACY
    remainder = sum(int(digit) for digit in str(timestamp)) % 10
    value_hash = _md5(f"{_BRAND}{remainder}{suffix}")[:6]
    password = _md5(f"{timestamp}${value_hash}")
    return Credentials(
        client_id=client_id,
        username=username,
        password=password,
        profile=profile,
    )


def _md5(text: str) -> str:
    digest = hashlib.md5(text.encode("utf-8"), usedforsecurity=False)
    return digest.hexdigest().upper()
