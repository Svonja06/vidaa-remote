"""Client flows against the in-process broker."""

from __future__ import annotations

import json
import logging
from pathlib import Path

import pytest

from tests.fake_mqtt import FakeMqtt
from tests.support import NOW, UUID, grant_json, paired_session, seed_session, write_config
from vidaa.client import VidaaTV
from vidaa.credentials import generate_credentials
from vidaa.errors import AuthError, ConfigError, NotPairedError, TvTimeout, VidaaError
from vidaa.protocol import BROADCAST_STATE
from vidaa.tokens import StoredSession, load_session


def _tv(tmp_path: Path, fake: FakeMqtt, **overrides: object) -> VidaaTV:
    config = write_config(tmp_path, **overrides)
    return VidaaTV(config, transport=fake, clock=lambda: NOW)


def _pin_then_tokens(fake: FakeMqtt, access: str = "access-example") -> None:
    def show_pin(service: str, client_id: str, _payload: str) -> tuple[str, str]:
        topic = f"/remoteapp/mobile/{client_id}/ui_service/data/authentication"
        return topic, ""

    def issue(service: str, client_id: str, _payload: str) -> tuple[str, str]:
        topic = f"/remoteapp/mobile/{client_id}/platform_service/data/tokenissuance"
        return topic, grant_json(access)

    fake.on("vidaa_app_connect", show_pin)
    fake.on("authenticationcode", issue)


def test_pair_stores_tokens_and_reconnects_with_the_access_token(tmp_path: Path) -> None:
    fake = FakeMqtt()
    _pin_then_tokens(fake)
    tv = _tv(tmp_path, fake)
    challenge = tv.start_pairing()
    assert challenge.pin_required and not challenge.paired
    tv.submit_pin("1234")

    creds = generate_credentials(UUID, "modern", timestamp=NOW)
    assert fake.connects[0]["password"] == creds.password
    assert fake.connects[0]["username"] == creds.username
    assert fake.connects[0]["client_id"] == creds.client_id
    assert fake.connects[1]["password"] == "access-example"
    assert len(fake.connects) == 2

    auth = [payload for topic, payload in fake.published if topic.endswith("/authenticationcode")]
    assert json.loads(auth[0]) == {"authNum": 1234}
    connects = [topic for topic, _payload in fake.published if topic.endswith("/vidaa_app_connect")]
    assert len(connects) == 1

    stored = load_session(tv.config.token_path)
    assert stored is not None
    assert stored.access_token == "access-example"
    assert stored.refresh_token == "refresh-example"
    assert (tv.config.token_path.stat().st_mode & 0o777) == 0o600
    assert any(topic.endswith("/data/authentication") for topic in fake.subscriptions)
    assert all("+" not in topic and "#" not in topic for topic in fake.subscriptions)


def test_rejected_pin_does_not_store_tokens(tmp_path: Path) -> None:
    fake = FakeMqtt()

    def show_pin(service: str, client_id: str, _payload: str) -> tuple[str, str]:
        return f"/remoteapp/mobile/{client_id}/ui_service/data/authentication", ""

    def reject(service: str, client_id: str, _payload: str) -> tuple[str, str]:
        topic = f"/remoteapp/mobile/{client_id}/ui_service/data/authenticationcode"
        return topic, json.dumps({"result": 100, "info": "illegal authNum!!"})

    fake.on("vidaa_app_connect", show_pin)
    fake.on("authenticationcode", reject)
    tv = _tv(tmp_path, fake)
    tv.start_pairing()
    with pytest.raises(AuthError, match="PIN"):
        tv.submit_pin("0000")
    stored = load_session(tv.config.token_path)
    assert stored is not None
    assert stored.access_token is None


def test_commands_require_pairing(tmp_path: Path) -> None:
    fake = FakeMqtt()
    tv = _tv(tmp_path, fake)
    with pytest.raises(NotPairedError):
        tv.get_state()
    assert fake.connects == []
    with pytest.raises(VidaaError):
        tv.set_volume(101)
    with pytest.raises(VidaaError):
        tv.send_key("drop table")
    assert fake.connects == []


def test_volume_keys_sources_apps_and_state(tmp_path: Path) -> None:
    fake = FakeMqtt()
    config = write_config(tmp_path)
    seed_session(config, paired_session())

    def sources(_service: str, _client_id: str, _payload: str) -> tuple[None, str]:
        body = json.dumps(
            [
                {"sourceid": "0", "sourcename": "TV", "displayname": "TV"},
                {"sourceid": "4", "sourcename": "HDMI1", "displayname": "HDMI 1"},
            ]
        )
        return None, body

    def apps(_service: str, _client_id: str, _payload: str) -> tuple[None, str]:
        body = json.dumps(
            [{"name": "Netflix", "url": "netflix", "urlType": 37, "storeType": 0, "appId": "16"}]
        )
        return None, body

    def state(_service: str, _client_id: str, _payload: str) -> tuple[None, str]:
        return None, json.dumps({"statetype": "livetv", "sourceid": "0", "sourcename": "TV"})

    def volume(_service: str, _client_id: str, _payload: str) -> tuple[None, str]:
        return None, json.dumps({"volume_value": 15, "mute": 0})

    fake.on("sourcelist", sources)
    fake.on("applist", apps)
    fake.on("gettvstate", state)
    fake.on("getvolume", volume)

    tv = VidaaTV(config, transport=fake, clock=lambda: NOW)
    assert tv.get_state().state_type == "livetv"
    assert tv.get_state().volume == 15
    assert tv.get_state().muted is False
    assert fake.connects[0]["password"] == "access-example"

    assert tv.set_volume(15) == 15
    assert tv.send_key("key_home") == "KEY_HOME"
    tv.mute()
    tv.volume_up()
    tv.volume_down()
    tv.power()
    assert tv.set_source("HDMI1") == "4"
    launched = tv.launch_app("Netflix")
    assert launched.url == "netflix"

    payloads = {topic.rsplit("/", 1)[-1]: payload for topic, payload in fake.published}
    assert payloads["changevolume"] == "15"
    assert payloads["sendkey"] == "KEY_POWER"
    assert json.loads(payloads["changesource"]) == {"sourceid": "4"}
    launch = json.loads(payloads["launchapp"])
    assert launch["url"] == "netflix"
    assert launch["urlType"] == 37
    assert "KEY_MUTE" in {payload for _topic, payload in fake.published}
    assert "KEY_VOLUMEUP" in {payload for _topic, payload in fake.published}
    assert "KEY_VOLUMEDOWN" in {payload for _topic, payload in fake.published}

    with pytest.raises(VidaaError, match="No installed app"):
        tv.launch_app("missing")


def test_refresh_uses_the_refresh_token_and_does_not_log_it(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    fake = FakeMqtt()
    config = write_config(tmp_path)
    seed_session(config, paired_session(access="access-old", refresh="refresh-old"))

    def renew(_service: str, client_id: str, payload: str) -> tuple[str, str]:
        assert json.loads(payload) == {"refreshtoken": "refresh-old"}
        topic = f"/remoteapp/mobile/{client_id}/platform_service/data/tokenissuance"
        return topic, grant_json("access-new", "refresh-new")

    fake.on("gettoken", renew)
    tv = VidaaTV(config, transport=fake, clock=lambda: NOW)
    with caplog.at_level(logging.DEBUG, logger="vidaa"):
        tv.refresh()
    assert "refresh-old" not in caplog.text
    assert "access-old" not in caplog.text
    assert "access-new" not in caplog.text
    stored = load_session(config.token_path)
    assert stored is not None
    assert stored.access_token == "access-new"
    assert fake.connects[0]["password"] == "access-old"
    assert fake.connects[-1]["password"] == "access-new"
    assert any(topic.endswith("/data/gettoken") for topic, _payload in fake.published)


def test_expired_access_token_refreshes_with_the_pairing_login(tmp_path: Path) -> None:
    fake = FakeMqtt()
    config = write_config(tmp_path)
    expired = StoredSession(
        uuid=UUID,
        auth="modern",
        access_token="access-old",
        access_issued_at=NOW - 3 * 86400,
        access_days=2,
        refresh_token="refresh-old",
        refresh_issued_at=NOW,
        refresh_days=30,
    )
    seed_session(config, expired)

    def renew(_service: str, client_id: str, _payload: str) -> tuple[str, str]:
        topic = f"/remoteapp/mobile/{client_id}/platform_service/data/tokenissuance"
        return topic, grant_json("access-new", "refresh-new")

    def state(_service: str, _client_id: str, _payload: str) -> tuple[None, str]:
        return None, '{"statetype":"remote_launcher"}'

    fake.on("gettoken", renew)
    fake.on("gettvstate", state)
    tv = VidaaTV(config, transport=fake, clock=lambda: NOW)
    assert tv.get_state().state_type == "remote_launcher"
    pairing = generate_credentials(UUID, "modern", timestamp=NOW)
    assert fake.connects[0]["password"] == pairing.password
    assert fake.connects[-1]["password"] == "access-new"


def test_retained_state_is_kept_when_the_set_stays_quiet(tmp_path: Path) -> None:
    fake = FakeMqtt()
    config = write_config(tmp_path, timeout=0.3)
    seed_session(config, paired_session())
    fake.retained[BROADCAST_STATE] = '{"statetype":"fake_sleep_0"}'
    tv = VidaaTV(config, transport=fake, clock=lambda: NOW)
    state = tv.get_state()
    assert state.standby
    assert not state.on


def test_static_profile_sends_keys_without_tokens(tmp_path: Path) -> None:
    fake = FakeMqtt()
    tv = _tv(tmp_path, fake, auth="static")
    tv.power()
    assert fake.connects[0]["username"] == "hisenseservice"
    assert fake.connects[0]["password"] == "multimqttservice"
    assert str(fake.connects[0]["client_id"]).endswith("$normal")
    assert fake.published[-1][1] == "KEY_POWER"


def test_wake_does_not_open_mqtt(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    sent: list[tuple[list[str], str, int]] = []

    def capture(macs: list[str], broadcast: str, port: int) -> None:
        sent.append((macs, broadcast, port))

    monkeypatch.setattr("vidaa.client.send_magic_packets", capture)
    fake = FakeMqtt()
    tv = _tv(tmp_path, fake)
    assert tv.wake() == ["02:00:00:00:00:0a", "02:00:00:00:00:0b"]
    assert sent == [(["02:00:00:00:00:0a", "02:00:00:00:00:0b"], "255.255.255.255", 9)]
    assert fake.connects == []


def test_wake_requires_a_mac(tmp_path: Path) -> None:
    fake = FakeMqtt()
    tv = _tv(tmp_path, fake, ethernet_mac=None, wifi_mac=None)
    with pytest.raises(ConfigError, match="Wake-on-LAN"):
        tv.wake()


def test_info_reports_local_status_before_pairing(tmp_path: Path) -> None:
    fake = FakeMqtt()
    tv = _tv(tmp_path, fake)
    info = tv.info()
    assert info.paired is False
    assert info.online is False
    assert info.error
    assert fake.connects == []
    assert "access-example" not in str(info)


def test_token_file_uuid_must_match_config(tmp_path: Path) -> None:
    config = write_config(tmp_path)
    seed_session(
        config,
        StoredSession(uuid="02:00:00:00:00:02", auth="modern", static_paired=False),
    )
    with pytest.raises(ConfigError, match="uuid"):
        VidaaTV(config, transport=FakeMqtt(), clock=lambda: NOW)


def test_state_timeout(tmp_path: Path) -> None:
    fake = FakeMqtt()
    config = write_config(tmp_path, timeout=0.2)
    seed_session(config, paired_session())
    tv = VidaaTV(config, transport=fake, clock=lambda: NOW)
    with pytest.raises(TvTimeout):
        tv.get_state()
