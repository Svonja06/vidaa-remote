"""MQTT session transport.

``PahoTransport`` talks to the TV. Tests pass a fake with the same methods so
no socket is opened. Payloads are not logged.
"""

from __future__ import annotations

import queue
import ssl
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

import paho.mqtt.client as mqtt


@dataclass(frozen=True)
class MqttMessage:
    topic: str
    payload: str
    retain: bool
    seq: int


class MqttRefused(Exception):
    """The broker answered CONNECT with a non-zero code."""

    def __init__(self, rc: int) -> None:
        super().__init__(rc)
        self.rc = rc


class MqttTransport(Protocol):
    connected: bool

    def connect(
        self,
        *,
        host: str,
        port: int,
        client_id: str,
        username: str,
        password: str,
        certfile: str,
        keyfile: str,
        cafile: str | None,
        timeout: float,
    ) -> None: ...

    def disconnect(self) -> None: ...

    def subscribe(self, topic: str) -> None: ...

    def publish(self, topic: str, payload: str) -> None: ...

    def set_observer(self, observer: Callable[[MqttMessage], None] | None) -> None: ...

    def mark(self) -> int: ...

    def wait_for(
        self,
        predicate: Callable[[MqttMessage], bool],
        timeout: float,
    ) -> MqttMessage: ...


def build_ssl_context(*, certfile: str, keyfile: str, cafile: str | None) -> ssl.SSLContext:
    """TLS context for the TV broker.

    Hostname checks stay off: the set is addressed by a LAN IP, and its
    certificate was not issued for that name. Without ``cafile`` the server
    certificate is not verified either. ``SECLEVEL=1`` lets the handshake
    complete when the private CA uses older signature parameters.
    """
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    try:
        context.set_ciphers("DEFAULT:@SECLEVEL=1")
    except ssl.SSLError:
        pass
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(certfile, keyfile)
    if cafile is not None:
        context.load_verify_locations(cafile)
        context.verify_mode = ssl.CERT_REQUIRED
        context.check_hostname = False
    return context


class PahoTransport:
    """paho-mqtt 2.x session. One client object per ``connect``."""

    def __init__(self) -> None:
        self.connected = False
        self._client: mqtt.Client | None = None
        self._observer: Callable[[MqttMessage], None] | None = None
        self._queue: queue.Queue[MqttMessage] = queue.Queue()
        self._seq = 0
        self._lock = threading.Lock()
        self._connack = threading.Event()
        self._reason = 0

    def connect(
        self,
        *,
        host: str,
        port: int,
        client_id: str,
        username: str,
        password: str,
        certfile: str,
        keyfile: str,
        cafile: str | None,
        timeout: float,
    ) -> None:
        self.disconnect()
        client = mqtt.Client(
            callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
            client_id=client_id,
            protocol=mqtt.MQTTv311,
            reconnect_on_failure=False,
        )
        context = build_ssl_context(certfile=certfile, keyfile=keyfile, cafile=cafile)
        client.tls_set_context(context)
        client.tls_insecure_set(True)
        client.username_pw_set(username, password)
        client.on_connect = self._on_connect
        client.on_message = self._on_message
        self._connack.clear()
        self._client = client
        try:
            client.connect(host, port, keepalive=60)
        except OSError:
            self._client = None
            raise
        client.loop_start()
        if not self._connack.wait(timeout):
            self.disconnect()
            raise TimeoutError
        if self._reason != 0:
            reason = self._reason
            self.disconnect()
            raise MqttRefused(reason)
        self.connected = True

    def disconnect(self) -> None:
        client = self._client
        self._client = None
        self.connected = False
        self._drain()
        if client is None:
            return
        try:
            client.disconnect()
            client.loop_stop()
        except (OSError, RuntimeError, ValueError):
            return

    def subscribe(self, topic: str) -> None:
        client = self._require()
        client.subscribe(topic, qos=0)

    def publish(self, topic: str, payload: str) -> None:
        client = self._require()
        client.publish(topic, payload, qos=0)

    def set_observer(self, observer: Callable[[MqttMessage], None] | None) -> None:
        self._observer = observer

    def mark(self) -> int:
        with self._lock:
            return self._seq

    def wait_for(
        self,
        predicate: Callable[[MqttMessage], bool],
        timeout: float,
    ) -> MqttMessage:
        deadline = time.monotonic() + timeout
        skipped: list[MqttMessage] = []
        try:
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError
                try:
                    message = self._queue.get(timeout=remaining)
                except queue.Empty as exc:
                    raise TimeoutError from exc
                if predicate(message):
                    return message
                skipped.append(message)
        finally:
            for message in skipped:
                self._queue.put(message)

    def _require(self) -> mqtt.Client:
        if self._client is None or not self.connected:
            raise RuntimeError("MQTT transport is not connected")
        return self._client

    def _on_connect(
        self,
        _client: mqtt.Client,
        _userdata: object,
        _flags: object,
        reason_code: object,
        _properties: object,
    ) -> None:
        self._reason = _reason_value(reason_code)
        self._connack.set()

    def _on_message(
        self,
        _client: mqtt.Client,
        _userdata: object,
        message: mqtt.MQTTMessage,
    ) -> None:
        raw = message.payload
        if isinstance(raw, bytes):
            payload = raw.decode("utf-8", errors="replace")
        else:
            payload = str(raw)
        self._deliver(message.topic, payload, bool(message.retain))

    def _deliver(self, topic: str, payload: str, retain: bool) -> None:
        with self._lock:
            self._seq += 1
            seq = self._seq
        incoming = MqttMessage(topic=topic, payload=payload, retain=retain, seq=seq)
        observer = self._observer
        if observer is not None:
            observer(incoming)
        self._queue.put(incoming)

    def _drain(self) -> None:
        while True:
            try:
                self._queue.get_nowait()
            except queue.Empty:
                return


def _reason_value(reason_code: object) -> int:
    value = getattr(reason_code, "value", reason_code)
    try:
        return int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return 1
