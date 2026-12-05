"""In-process stand-in for the TV's MQTT broker. It never opens a socket."""

from __future__ import annotations

import queue
import re
import threading
import time
from collections.abc import Callable

from vidaa.transport import MqttMessage

Handler = Callable[[str, str, str], tuple[str | None, str] | None]

_TOPIC = re.compile(
    r"^/remoteapp/tv/(?P<service>[^/]+)/(?P<client_id>.+)/(?P<kind>actions|data)/(?P<action>[^/]+)$"
)


class FakeMqtt:
    """Records connects and publishes, and injects scripted replies."""

    def __init__(self) -> None:
        self.published: list[tuple[str, str]] = []
        self.subscriptions: list[str] = []
        self.connects: list[dict[str, object]] = []
        self.connected = False
        self.retained: dict[str, str] = {}
        self.handlers: dict[str, Handler] = {}
        self._observer: Callable[[MqttMessage], None] | None = None
        self._queue: queue.Queue[MqttMessage] = queue.Queue()
        self._seq = 0
        self._lock = threading.Lock()

    def on(self, action: str, handler: Handler) -> None:
        self.handlers[action] = handler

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
        if self.connected:
            self.disconnect()
        self.connected = True
        self.connects.append(
            {
                "host": host,
                "port": port,
                "client_id": client_id,
                "username": username,
                "password": password,
                "certfile": certfile,
                "keyfile": keyfile,
                "cafile": cafile,
                "timeout": timeout,
            }
        )

    def disconnect(self) -> None:
        self.connected = False
        while True:
            try:
                self._queue.get_nowait()
            except queue.Empty:
                return

    def subscribe(self, topic: str) -> None:
        self.subscriptions.append(topic)
        retained = self.retained.get(topic)
        if retained is not None:
            self.inject(topic, retained, retain=True)

    def publish(self, topic: str, payload: str) -> None:
        if not self.connected:
            raise RuntimeError("MQTT transport is not connected")
        self.published.append((topic, payload))
        match = _TOPIC.match(topic)
        if match is None:
            return
        handler = self.handlers.get(match.group("action"))
        if handler is None:
            return
        result = handler(match.group("service"), match.group("client_id"), payload)
        if result is None:
            return
        response_topic, body = result
        if response_topic is None:
            response_topic = (
                f"/remoteapp/mobile/{match.group('client_id')}/"
                f"{match.group('service')}/data/{match.group('action')}"
            )
        self.inject(response_topic, body)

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

    def inject(self, topic: str, payload: str, *, retain: bool = False) -> None:
        with self._lock:
            self._seq += 1
            seq = self._seq
        message = MqttMessage(topic=topic, payload=payload, retain=retain, seq=seq)
        if self._observer is not None:
            self._observer(message)
        self._queue.put(message)
