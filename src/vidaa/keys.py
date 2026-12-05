"""Remote key names the TV understands.

The set is the one documented by public protocol notes. Unknown ``KEY_`` names
are still sent, because firmware builds disagree on the less common keys.
Anything that is not a key name is rejected.
"""

from __future__ import annotations

import re

from vidaa.errors import VidaaError

_KEY = re.compile(r"^KEY_[A-Z0-9_]{1,40}$")

KNOWN_KEYS: frozenset[str] = frozenset(
    {
        "KEY_POWER",
        "KEY_UP",
        "KEY_DOWN",
        "KEY_LEFT",
        "KEY_RIGHT",
        "KEY_OK",
        "KEY_OK_LONG_PRESS",
        "KEY_RETURNS",
        "KEY_MENU",
        "KEY_HOME",
        "KEY_EXIT",
        "KEY_VOLUMEUP",
        "KEY_VOLUMEDOWN",
        "KEY_MUTE",
        "KEY_MUTE_LONG_PRESS",
        "KEY_PLAY",
        "KEY_PAUSE",
        "KEY_STOP",
        "KEY_FORWARDS",
        "KEY_BACK",
        "KEY_0",
        "KEY_1",
        "KEY_2",
        "KEY_3",
        "KEY_4",
        "KEY_5",
        "KEY_6",
        "KEY_7",
        "KEY_8",
        "KEY_9",
        "KEY_CHANNELUP",
        "KEY_CHANNELDOWN",
        "KEY_RED",
        "KEY_GREEN",
        "KEY_YELLOW",
        "KEY_BLUE",
        "KEY_SUBTITLE",
    }
)


def normalize_key(name: str) -> str:
    """Return a canonical ``KEY_…`` name, or raise :class:`VidaaError`."""
    key = name.strip().upper()
    if not _KEY.fullmatch(key):
        raise VidaaError("Key must look like KEY_HOME")
    return key
