"""Canonical remote key names. The rules are the ones in ``normalize_key``."""

from __future__ import annotations

import pytest

from vidaa.errors import VidaaError
from vidaa.keys import KNOWN_KEYS, normalize_key


def test_lowercase_and_stray_whitespace_are_normalized() -> None:
    assert normalize_key("key_home") == "KEY_HOME"
    assert normalize_key("  KEY_DOWN  ") == "KEY_DOWN"
    assert normalize_key("\tkey_left\n") == "KEY_LEFT"
    assert normalize_key(" \n key_right \t ") == "KEY_RIGHT"


def test_unknown_but_valid_names_are_accepted() -> None:
    assert "KEY_INPUT" not in KNOWN_KEYS
    assert normalize_key("KEY_INPUT") == "KEY_INPUT"
    assert "KEY_10" not in KNOWN_KEYS
    assert normalize_key("key_10") == "KEY_10"
    # The suffix after KEY_ is one to forty characters from [A-Z0-9_].
    assert "KEY_A" not in KNOWN_KEYS
    assert normalize_key("KEY_A") == "KEY_A"
    maximum = "KEY_" + "A" * 40
    assert normalize_key(maximum) == maximum


@pytest.mark.parametrize(
    "name",
    ["HOME", "POWER", "keyhome", "XKEY_HOME", "", "   "],
    ids=["bare", "power", "no-underscore", "prefix-not-at-start", "empty", "whitespace"],
)
def test_names_without_the_key_prefix_are_rejected(name: str) -> None:
    with pytest.raises(VidaaError, match=r"^Key must look like KEY_HOME$"):
        normalize_key(name)


@pytest.mark.parametrize(
    "name",
    ["KEY_" + "A" * 41, "key_" + "a" * 41],
    ids=["41-suffix", "lowercase-41-suffix"],
)
def test_names_that_are_too_long_are_rejected(name: str) -> None:
    with pytest.raises(VidaaError, match=r"^Key must look like KEY_HOME$"):
        normalize_key(name)


def test_empty_suffix_is_rejected() -> None:
    with pytest.raises(VidaaError, match=r"^Key must look like KEY_HOME$"):
        normalize_key("KEY_")
    with pytest.raises(VidaaError, match=r"^Key must look like KEY_HOME$"):
        normalize_key("  key_  ")


@pytest.mark.parametrize(
    "name",
    ["KEY_HOME-1", "KEY_HO ME", "KEY_OK!", "KEY_BLUE.1", "KEY_MENU/2"],
    ids=["hyphen", "internal-space", "punctuation", "dot", "slash"],
)
def test_names_with_bad_characters_are_rejected(name: str) -> None:
    with pytest.raises(VidaaError, match=r"^Key must look like KEY_HOME$"):
        normalize_key(name)


@pytest.mark.parametrize("name", sorted(KNOWN_KEYS))
def test_every_known_key_passes(name: str) -> None:
    assert normalize_key(name) == name
    assert normalize_key(f"  {name.lower()}  ") == name
