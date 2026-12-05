"""Payload parsers for the shapes the TV actually publishes."""

from __future__ import annotations

import json

import pytest

from vidaa.errors import VidaaError
from vidaa.parsing import (
    launch_body,
    match_app,
    parse_apps,
    parse_sources,
    parse_state,
    parse_token_grant,
    parse_volume,
    resolve_source,
    validate_volume,
)


def test_state_distinguishes_standby_from_waking() -> None:
    asleep = parse_state('{"statetype":"fake_sleep_0"}')
    waking = parse_state('{"statetype":"fake_sleep_1"}')
    assert asleep is not None and asleep.standby and not asleep.on
    assert waking is not None and not waking.standby and waking.on
    watching = parse_state(
        json.dumps(
            {
                "statetype": "livetv",
                "sourceid": "0",
                "sourcename": "TV",
                "channel_name": "Example",
            }
        )
    )
    assert watching is not None
    assert watching.source_id == "0"
    assert watching.channel_name == "Example"
    assert watching.app_name is None
    app = parse_state('{"statetype":"app","name":"Netflix"}')
    assert app is not None and app.app_name == "Netflix"
    assert parse_state("not-json") is None
    assert parse_state("{}") is None


def test_volume_accepts_a_bare_number_or_an_object() -> None:
    bare = parse_volume("15")
    assert bare is not None and bare.level == 15 and bare.muted is None
    wrapped = parse_volume('{"volume_type":0,"volume_value":20,"mute":1}')
    assert wrapped is not None and wrapped.level == 20 and wrapped.muted is True
    named = parse_volume('{"volume":"7","ismute":"off"}')
    assert named is not None and named.level == 7 and named.muted is False
    assert parse_volume("nope") is None
    assert parse_volume("150") is None
    assert parse_volume("") is None


def test_source_and_app_lists_accept_wrapped_payloads() -> None:
    sources = parse_sources(
        json.dumps(
            {
                "sourcelist": [
                    {
                        "sourceid": "0",
                        "sourcename": "TV",
                        "displayname": "TV Channels",
                        "is_signal": "1",
                    },
                    {"sourceid": "4", "sourcename": "HDMI1", "has_signal": 0},
                ]
            }
        )
    )
    assert [item.source_id for item in sources] == ["0", "4"]
    assert sources[0].display_name == "TV Channels"
    assert sources[0].has_signal is True
    assert sources[1].has_signal is False
    assert resolve_source(sources, "hdmi1") == "4"
    assert resolve_source(sources, "0") == "0"
    assert resolve_source(sources, "missing") is None

    apps = parse_apps(
        json.dumps(
            [
                {
                    "name": "Netflix",
                    "url": "netflix",
                    "urlType": 37,
                    "storeType": 0,
                    "appId": "16",
                }
            ]
        )
    )
    assert match_app(apps, "netflix") == apps[0]
    assert match_app(apps, "16") == apps[0]
    assert match_app(apps, "missing") is None
    body = launch_body(apps[0])
    assert body == {
        "name": "Netflix",
        "urlType": 37,
        "storeType": 0,
        "url": "netflix",
        "appId": "16",
    }


def test_token_grant_requires_both_tokens() -> None:
    grant = parse_token_grant(
        json.dumps(
            {
                "accesstoken": "access-example",
                "refreshtoken": "refresh-example",
                "accesstoken_duration_day": "2",
                "accesstoken_time": "100",
            }
        ),
        now=500,
    )
    assert grant is not None
    assert grant.access_days == 2
    assert grant.access_issued_at == 100
    assert grant.refresh_issued_at == 500
    assert grant.refresh_days == 30
    assert parse_token_grant('{"accesstoken":"only-one"}', now=1) is None
    assert parse_token_grant("[]", now=1) is None


def test_volume_bounds() -> None:
    assert validate_volume(0) == 0
    assert validate_volume(100) == 100
    with pytest.raises(VidaaError):
        validate_volume(101)
    with pytest.raises(VidaaError):
        validate_volume(-1)
    with pytest.raises(VidaaError):
        validate_volume(True)  # type: ignore[arg-type]


def test_unparseable_lists_raise() -> None:
    with pytest.raises(ValueError):
        parse_sources("nope")
    with pytest.raises(ValueError):
        parse_apps('{"name":"not-a-list"}')
