"""High-level VIDAA remote.

The client is synchronous and is not safe for overlapping calls on one instance.
MQTT passwords and token strings are never logged.
"""

from __future__ import annotations

import json
import logging
import re
import time
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

from vidaa.config import VidaaConfig
from vidaa.credentials import Credentials, generate_client_uuid, generate_credentials
from vidaa.errors import AuthError, ConfigError, NotPairedError, TvTimeout, VidaaError
from vidaa.keys import normalize_key
from vidaa.models import App, DeviceInfo, PairingChallenge, Source, TokenGrant, TvState
from vidaa.parsing import (
    launch_body,
    match_app,
    parse_apps,
    parse_connect_result,
    parse_object,
    parse_result_code,
    parse_sources,
    parse_state,
    parse_token_grant,
    parse_volume,
    resolve_source,
    validate_volume,
)
from vidaa.protocol import (
    CONNECT_PAYLOAD,
    is_info_topic,
    is_pin_prompt,
    is_state_topic,
    is_token_topic,
    is_volume_topic,
    session_topics,
    token_refresh_topics,
    tv_action,
)
from vidaa.tokens import StoredSession, load_session, save_session
from vidaa.transport import MqttMessage, MqttRefused, MqttTransport, PahoTransport
from vidaa.wol import send_magic_packets

logger = logging.getLogger("vidaa")

_GRACE_SECONDS = 0.25
_PIN = re.compile(r"\d{4}\Z")
_SOURCE_QUERY = re.compile(r"[A-Za-z0-9 ._-]{1,32}\Z")
_NUMERIC_SOURCE = re.compile(r"\d{1,4}\Z")
_REFUSED = {4, 5, 134, 135}


class VidaaTV:
    """A paired (or ready-to-pair) session with one TV."""

    def __init__(
        self,
        config: VidaaConfig,
        *,
        transport: MqttTransport | None = None,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self.config = config
        self.transport = transport if transport is not None else PahoTransport()
        self._clock = clock if clock is not None else time.time
        self._session = self._load_session()
        self._client_id = ""
        self._state: TvState | None = None
        self._state_seq = -1
        self._volume_level: int | None = None
        self._muted: bool | None = None
        self._volume_seq = -1
        self._session_ready = False

    def __enter__(self) -> VidaaTV:
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    def close(self) -> None:
        self._session_ready = False
        self.transport.disconnect()

    def start_pairing(self) -> PairingChallenge:
        """Ask the TV to show a PIN. Publish the connect message only once."""
        self._connect(use_access_token=False)
        mark = self.transport.mark()
        self._publish_action("ui_service", "vidaa_app_connect", _dumps(CONNECT_PAYLOAD))
        deadline = time.monotonic() + self.config.timeout
        saw_authorized = False
        while time.monotonic() < deadline:
            remaining = deadline - time.monotonic()
            try:
                message = self.transport.wait_for(lambda item: item.seq > mark, remaining)
            except TimeoutError:
                break
            if is_token_topic(message.topic):
                grant = parse_token_grant(message.payload, now=self._now())
                if grant is not None:
                    self._apply_grant(grant)
                    self._reconnect_with_token()
                    return PairingChallenge(pin_required=False, paired=True)
            if is_pin_prompt(message.topic):
                return PairingChallenge(pin_required=True, paired=False)
            if message.topic.endswith("vidaa_app_connect") and (
                parse_connect_result(message.payload) == 1
            ):
                saw_authorized = True
        if saw_authorized:
            return PairingChallenge(pin_required=False, paired=False)
        raise TvTimeout("TV did not show a pairing PIN")

    def submit_pin(self, pin: str) -> None:
        """Send the 4-digit PIN currently on the TV and store the issued tokens."""
        if not _PIN.fullmatch(pin):
            raise AuthError("PIN must be 4 digits")
        if not self.transport.connected or not self._client_id:
            raise VidaaError("Start pairing before submitting a PIN")
        topic = tv_action("ui_service", self._client_id, "authenticationcode")
        mark = self.transport.mark()
        self.transport.publish(topic, _dumps({"authNum": int(pin)}))
        deadline = time.monotonic() + self.config.timeout
        while time.monotonic() < deadline:
            remaining = deadline - time.monotonic()
            try:
                message = self.transport.wait_for(lambda item: item.seq > mark, remaining)
            except TimeoutError:
                break
            if is_token_topic(message.topic):
                grant = parse_token_grant(message.payload, now=self._now())
                if grant is not None:
                    self._apply_grant(grant)
                    self._reconnect_with_token()
                    return
            if message.topic.endswith("/data/authenticationcode"):
                code = parse_result_code(message.payload)
                if code is None:
                    continue
                if code != 1:
                    raise AuthError("The TV rejected that PIN")
                if self.config.auth == "static":
                    self._session = replace(
                        self._session,
                        static_paired=True,
                        client_id=self._client_id,
                    )
                    save_session(self.config.token_path, self._session)
                    self._session_ready = True
                    return
        raise TvTimeout("TV did not issue tokens")

    def refresh(self) -> None:
        """Exchange the refresh token for a new access token and reconnect with it."""
        if not self._session.refresh_valid(self._now()):
            raise NotPairedError("No usable refresh token. Run `vidaa pair`.")
        use_access = self._session.access_valid(self._now())
        self._connect(use_access_token=use_access)
        try:
            self._refresh_connected()
        except TvTimeout:
            if not use_access:
                raise
            self._connect(use_access_token=False)
            self._refresh_connected()
        self._reconnect_with_token()

    def ensure_session(self) -> None:
        """Connect, refreshing the access token first when it is due."""
        if self._session_ready and self.transport.connected:
            return
        now = self._now()
        session = self._session
        margin = self.config.refresh_margin
        if session.auth == "static":
            self._connect(use_access_token=session.access_valid(now))
            self._session_ready = True
            return
        if session.access_valid(now) and not session.access_needs_refresh(now, margin):
            self._connect(use_access_token=True)
            self._session_ready = True
            return
        if session.refresh_valid(now) and session.access_valid(now):
            self._connect(use_access_token=True)
            self._refresh_connected()
            self._reconnect_with_token()
            return
        if session.refresh_valid(now):
            self._connect(use_access_token=False)
            self._refresh_connected()
            self._reconnect_with_token()
            return
        raise NotPairedError("No usable pairing. Run `vidaa pair`.")

    def get_state(self) -> TvState:
        self.ensure_session()
        mark = self.transport.mark()
        self._publish_action("ui_service", "gettvstate", "")
        self._publish_action("platform_service", "getvolume", "")
        deadline = time.monotonic() + self.config.timeout
        while time.monotonic() < deadline:
            if self._state_seq > mark and self._volume_seq > mark:
                break
            remaining = deadline - time.monotonic()
            slice_for = min(remaining, _GRACE_SECONDS) if self._state is not None else remaining
            try:
                self.transport.wait_for(lambda item: item.seq > mark, slice_for)
            except TimeoutError:
                if self._state is not None:
                    break
                raise TvTimeout("TV did not report state") from None
        if self._state is None:
            raise TvTimeout("TV did not report state")
        return self._snapshot()

    def power(self) -> None:
        """Send ``KEY_POWER``. Use :meth:`wake` when the set is fully off."""
        self.send_key("KEY_POWER")

    def wake(self) -> list[str]:
        """Broadcast a Wake-on-LAN packet to each configured hardware address."""
        macs: list[str] = []
        seen: set[str] = set()
        for mac in (self.config.ethernet_mac, self.config.wifi_mac):
            if mac and mac not in seen:
                seen.add(mac)
                macs.append(mac)
        if not macs:
            raise ConfigError("Set ethernet_mac or wifi_mac in the config file to use Wake-on-LAN")
        send_magic_packets(macs, self.config.wol_broadcast, self.config.wol_port)
        return macs

    def volume_up(self) -> None:
        self.send_key("KEY_VOLUMEUP")

    def volume_down(self) -> None:
        self.send_key("KEY_VOLUMEDOWN")

    def mute(self) -> None:
        self.send_key("KEY_MUTE")

    def set_volume(self, level: int) -> int:
        volume = validate_volume(level)
        self.ensure_session()
        self._publish_action("platform_service", "changevolume", str(volume))
        return volume

    def send_key(self, key: str) -> str:
        name = normalize_key(key)
        self.ensure_session()
        self._publish_action("remote_service", "sendkey", name)
        return name

    def list_sources(self) -> list[Source]:
        self.ensure_session()
        message = self._request(
            tv_action("ui_service", self._client_id, "sourcelist"),
            "",
            lambda topic: topic.endswith("/data/sourcelist"),
        )
        try:
            return parse_sources(message.payload)
        except ValueError as exc:
            raise VidaaError("TV returned a source list that could not be parsed") from exc

    def set_source(self, source: str) -> str:
        query = source.strip()
        if not _SOURCE_QUERY.fullmatch(query):
            raise VidaaError("Source id is not valid")
        try:
            sources = self.list_sources()
        except TvTimeout:
            sources = []
        resolved = resolve_source(sources, query) if sources else None
        if resolved is None:
            if _NUMERIC_SOURCE.fullmatch(query):
                resolved = query
            else:
                raise VidaaError(f"No source matches {query!r}. Run `vidaa sources` to list them.")
        self._publish_action("ui_service", "changesource", _dumps({"sourceid": resolved}))
        return resolved

    def list_apps(self) -> list[App]:
        self.ensure_session()
        message = self._request(
            tv_action("ui_service", self._client_id, "applist"),
            "",
            lambda topic: topic.endswith("/data/applist"),
        )
        try:
            return parse_apps(message.payload)
        except ValueError as exc:
            raise VidaaError("TV returned an app list that could not be parsed") from exc

    def launch_app(self, name: str) -> App:
        query = name.strip()
        if not query or len(query) > 80:
            raise VidaaError("App name is not valid")
        match = match_app(self.list_apps(), query)
        if match is None:
            raise VidaaError(f"No installed app matches {query!r}. Run `vidaa apps` to list them.")
        self._publish_action("ui_service", "launchapp", _dumps(launch_body(match)))
        return match

    def info(self) -> DeviceInfo:
        """Pairing status, and device info when the TV answers."""
        base = self._local_info()
        try:
            self.ensure_session()
            tv_info = self._read_tv_info()
        except VidaaError as exc:
            return replace(base, online=False, error=str(exc))
        return replace(base, online=True, tv=tv_info, error=None)

    def _load_session(self) -> StoredSession:
        stored = load_session(self.config.token_path)
        configured = self.config.uuid
        if stored is not None:
            if configured and stored.uuid != configured:
                raise ConfigError(
                    "config uuid does not match the uuid already stored in the token file"
                )
            has_pairing = bool(stored.access_token or stored.refresh_token or stored.static_paired)
            if has_pairing and stored.auth != self.config.auth:
                raise ConfigError(
                    f"Token file was paired with auth {stored.auth!r}, "
                    f"but the config says {self.config.auth!r}"
                )
            return stored
        identity = configured or generate_client_uuid()
        creds = generate_credentials(identity, self.config.auth, timestamp=self._now())
        session = StoredSession(uuid=identity, auth=self.config.auth, client_id=creds.client_id)
        save_session(self.config.token_path, session)
        return session

    def _credentials(self, *, use_access_token: bool) -> Credentials:
        creds = generate_credentials(
            self._session.uuid,
            self.config.auth,
            timestamp=self._now(),
        )
        if not use_access_token:
            return creds
        token = self._session.access_token
        if not token:
            raise NotPairedError("No access token. Run `vidaa pair`.")
        return Credentials(
            client_id=creds.client_id,
            username=creds.username,
            password=token,
            profile=creds.profile,
        )

    def _connect(self, *, use_access_token: bool) -> None:
        if self.transport.connected:
            self.transport.disconnect()
        self._session_ready = False
        creds = self._credentials(use_access_token=use_access_token)
        self._client_id = creds.client_id
        cert = self.config.cert_file
        key = self.config.key_file
        if not cert.is_file() or not key.is_file():
            raise ConfigError(
                "Client certificate or key was not found. Check cert and key in the config file."
            )
        self.transport.set_observer(self._on_message)
        logger.info(
            "Connecting to %s:%s (%s, %s)",
            self.config.host,
            self.config.port,
            self.config.auth,
            "access token" if use_access_token else "pairing login",
        )
        try:
            self.transport.connect(
                host=self.config.host,
                port=self.config.port,
                client_id=creds.client_id,
                username=creds.username,
                password=creds.password,
                certfile=str(cert),
                keyfile=str(key),
                cafile=None if self.config.ca_file is None else str(self.config.ca_file),
                timeout=self.config.timeout,
            )
        except MqttRefused as exc:
            raise AuthError(_auth_message(exc.rc)) from exc
        except TimeoutError as exc:
            raise TvTimeout(
                f"Timed out connecting to the TV at {self.config.host}:{self.config.port}"
            ) from exc
        except OSError as exc:
            raise VidaaError(f"Could not connect to the TV: {exc.strerror or exc}") from exc
        for topic in session_topics(creds.client_id):
            self.transport.subscribe(topic)

    def _reconnect_with_token(self) -> None:
        self._connect(use_access_token=True)
        self._session_ready = True

    def _refresh_connected(self) -> None:
        refresh = self._session.refresh_token
        if not refresh:
            raise NotPairedError("No usable refresh token. Run `vidaa pair`.")
        payload = _dumps({"refreshtoken": refresh})
        last_timeout: TvTimeout | None = None
        for topic in token_refresh_topics(self._client_id):
            try:
                message = self._request(topic, payload, is_token_topic)
            except TvTimeout as exc:
                last_timeout = exc
                continue
            grant = parse_token_grant(message.payload, now=self._now())
            if grant is None:
                continue
            self._apply_grant(grant)
            return
        if last_timeout is not None:
            raise last_timeout
        raise TvTimeout("TV did not refresh the access token")

    def _request(
        self,
        topic: str,
        payload: str,
        topic_ok: Callable[[str], bool],
    ) -> MqttMessage:
        mark = self.transport.mark()
        self.transport.publish(topic, payload)
        try:
            return self.transport.wait_for(
                lambda message: message.seq > mark and topic_ok(message.topic),
                self.config.timeout,
            )
        except TimeoutError as exc:
            raise TvTimeout("Timed out waiting for the TV") from exc

    def _publish_action(self, service: str, action: str, payload: str) -> None:
        if not self._client_id:
            raise VidaaError("Not connected")
        self.transport.publish(tv_action(service, self._client_id, action), payload)

    def _apply_grant(self, grant: TokenGrant) -> None:
        self._session = replace(
            self._session,
            client_id=self._client_id or self._session.client_id,
            access_token=grant.access_token,
            access_issued_at=grant.access_issued_at,
            access_days=grant.access_days,
            refresh_token=grant.refresh_token,
            refresh_issued_at=grant.refresh_issued_at,
            refresh_days=grant.refresh_days,
            static_paired=self.config.auth == "static" or self._session.static_paired,
        )
        save_session(self.config.token_path, self._session)

    def _on_message(self, message: MqttMessage) -> None:
        if is_state_topic(message.topic):
            state = parse_state(message.payload)
            if state is not None:
                self._state = state
                self._state_seq = message.seq
        if is_volume_topic(message.topic):
            volume = parse_volume(message.payload)
            if volume is not None:
                if volume.level is not None:
                    self._volume_level = volume.level
                if volume.muted is not None:
                    self._muted = volume.muted
                self._volume_seq = message.seq

    def _snapshot(self) -> TvState:
        state = self._state
        if state is None:
            raise TvTimeout("TV did not report state")
        return replace(state, volume=self._volume_level, muted=self._muted)

    def _read_tv_info(self) -> dict[str, Any] | None:
        mark = self.transport.mark()
        self._publish_action("platform_service", "gettvinfo", "")
        self._publish_action("platform_service", "getdeviceinfo", "")
        collected: dict[str, Any] = {}
        deadline = time.monotonic() + self.config.timeout
        while time.monotonic() < deadline:
            remaining = deadline - time.monotonic()
            slice_for = min(remaining, _GRACE_SECONDS) if collected else remaining
            try:
                message = self.transport.wait_for(
                    lambda item: item.seq > mark and is_info_topic(item.topic),
                    slice_for,
                )
            except TimeoutError:
                break
            data = parse_object(message.payload)
            if data:
                collected.update(data)
        return collected or None

    def _local_info(self) -> DeviceInfo:
        now = self._now()
        session = self._session
        return DeviceInfo(
            host=self.config.host,
            port=self.config.port,
            auth=self.config.auth,
            uuid=session.uuid,
            client_id=self._shown_client_id(),
            paired=session.paired(now),
            access_expires_at=_iso(session.access_expiry()),
            refresh_expires_at=_iso(session.refresh_expiry()),
            online=False,
        )

    def _shown_client_id(self) -> str:
        if self._client_id:
            return self._client_id
        if self._session.client_id:
            return self._session.client_id
        return generate_credentials(
            self._session.uuid,
            self.config.auth,
            timestamp=self._now(),
        ).client_id

    def _now(self) -> int:
        return int(self._clock())


def _dumps(body: object) -> str:
    return json.dumps(body, separators=(",", ":"))


def _iso(timestamp: int | None) -> str | None:
    if timestamp is None:
        return None
    return datetime.fromtimestamp(timestamp, tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _auth_message(rc: int) -> str:
    if rc in _REFUSED:
        return (
            "The TV refused the MQTT login. Check that the TV clock is roughly right, "
            "that auth matches the set, and that cert and key point at the client "
            "certificate the TV expects. If this used to work, run `vidaa refresh` or "
            "`vidaa pair`."
        )
    return f"The TV rejected the MQTT connection (code {rc})"
