"""Credential formulas locked to published protocol vectors."""

from __future__ import annotations

from vidaa.credentials import (
    STATIC_PASSWORD,
    STATIC_USERNAME,
    generate_client_uuid,
    generate_credentials,
    normalize_mac,
)


def test_modern_credentials_match_published_vectors() -> None:
    # App-generated client ids from the public pyvidaa protocol notes.
    # They are test vectors for the formula, not hardware addresses.
    first = generate_credentials("56:b8:88:4e:f7:19", "modern", timestamp=1766974704)
    assert first.client_id == "56:b8:88:4e:f7:19$his$256DBF_vidaacommon_001"
    assert first.username == "his$6239759786168176024"
    assert first.password == "C3BA44782E18ABF4892AC44D79A622D2"

    second = generate_credentials("88:b8:0a:41:bb:48", "modern", timestamp=1785895169)
    assert second.client_id == "88:b8:0a:41:bb:48$his$C23ED5_vidaacommon_001"
    assert second.username == "his$6239759786153422953"
    assert second.password == "7D5A1D30D1EC5944FE46851B2C3C3AB0"


def test_legacy_profile_skips_the_username_mask() -> None:
    issued = 1_700_000_000
    legacy = generate_credentials("02:00:00:00:00:01", "legacy", timestamp=issued)
    modern = generate_credentials("02:00:00:00:00:01", "modern", timestamp=issued)
    assert legacy.username == "his$1700000000"
    assert legacy.client_id == modern.client_id
    assert legacy.client_id == "02:00:00:00:00:01$his$3A8DE7_vidaacommon_001"
    assert legacy.password == "30CC23251954D2B965504DC81E944805"
    assert legacy.password != modern.password


def test_static_profile_uses_the_fixed_login() -> None:
    creds = generate_credentials("02:00:00:00:00:01", "static", timestamp=1)
    assert creds.client_id == "020000000001$normal"
    assert creds.username == STATIC_USERNAME == "hisenseservice"
    assert creds.password == STATIC_PASSWORD == "multimqttservice"


def test_mac_normalization_and_generated_uuid() -> None:
    assert normalize_mac("02-00-00-00-00-01") == "02:00:00:00:00:01"
    try:
        normalize_mac("not-a-mac")
    except ValueError as exc:
        assert "not a MAC" in str(exc)
    else:
        raise AssertionError("expected ValueError")

    generated = generate_client_uuid()
    normalize_mac(generated)
    first = int(generated.split(":", maxsplit=1)[0], 16)
    assert first & 0x02
    assert not first & 0x01
