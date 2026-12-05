"""Topic paths stay specific. Older firmware refused wildcards."""

from __future__ import annotations

from vidaa.protocol import is_pin_prompt, session_topics, token_refresh_topics, tv_action


def test_topics_name_every_subscription() -> None:
    topics = session_topics("02:00:00:00:00:01$his$ABCDEF_vidaacommon_001")
    assert all("+" not in topic and "#" not in topic for topic in topics)
    assert any(topic.endswith("/ui_service/state") for topic in topics)
    assert any(topic.endswith("/tokenissuance") for topic in topics)
    refresh = token_refresh_topics("client")
    assert refresh[0].endswith("/data/gettoken")
    assert refresh[1].endswith("/actions/gettoken")
    assert tv_action("remote_service", "client", "sendkey").endswith("/actions/sendkey")


def test_pin_prompt_is_not_the_result_topic() -> None:
    base = "/remoteapp/mobile/client/ui_service/data"
    assert is_pin_prompt(f"{base}/authentication")
    assert not is_pin_prompt(f"{base}/authenticationcode")
    assert not is_pin_prompt(f"{base}/authenticationcodeclose")
