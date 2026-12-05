"""TLS setup and the paho wrapper, with the network client replaced."""

from __future__ import annotations

import ssl
import subprocess
from pathlib import Path

import pytest

from vidaa.transport import MqttRefused, PahoTransport, build_ssl_context


def _openssl_cert(tmp_path: Path, name: str) -> tuple[Path, Path]:
    cert = tmp_path / f"{name}.pem"
    key = tmp_path / f"{name}.key"
    subprocess.run(
        [
            "openssl",
            "req",
            "-x509",
            "-newkey",
            "rsa:2048",
            "-keyout",
            str(key),
            "-out",
            str(cert),
            "-days",
            "1",
            "-nodes",
            "-subj",
            f"/CN={name}",
        ],
        check=True,
        capture_output=True,
    )
    return cert, key


def test_ssl_context_skips_hostname_checks(tmp_path: Path) -> None:
    cert, key = _openssl_cert(tmp_path, "vidaa-test")
    without_ca = build_ssl_context(certfile=str(cert), keyfile=str(key), cafile=None)
    assert without_ca.verify_mode == ssl.CERT_NONE
    assert without_ca.check_hostname is False

    pinned = build_ssl_context(certfile=str(cert), keyfile=str(key), cafile=str(cert))
    assert pinned.verify_mode == ssl.CERT_REQUIRED
    assert pinned.check_hostname is False


def test_paho_transport_uses_tls_and_queues_messages(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cert, key = _openssl_cert(tmp_path, "vidaa-test")
    created: list[FakePaho] = []

    class FakePaho:
        def __init__(self, *_args: object, **kwargs: object) -> None:
            created.append(self)
            self.kwargs = kwargs
            self.on_connect = None
            self.on_message = None
            self.context = None
            self.insecure = None
            self.username = None
            self.password = None
            self.subs: list[str] = []
            self.pubs: list[tuple[str, str]] = []
            self.reason = 0

        def tls_set_context(self, context: ssl.SSLContext) -> None:
            self.context = context

        def tls_insecure_set(self, value: bool) -> None:
            self.insecure = value

        def username_pw_set(self, username: str, password: str) -> None:
            self.username = username
            self.password = password

        def connect(self, host: str, port: int, keepalive: int = 60) -> None:
            self.address = (host, port, keepalive)

        def loop_start(self) -> None:
            assert self.on_connect is not None
            self.on_connect(self, None, {}, self.reason, None)

        def loop_stop(self) -> None:
            return None

        def disconnect(self) -> None:
            return None

        def subscribe(self, topic: str, qos: int = 0) -> None:
            self.subs.append(topic)

        def publish(self, topic: str, payload: str, qos: int = 0) -> None:
            self.pubs.append((topic, payload))

    monkeypatch.setattr("vidaa.transport.mqtt.Client", FakePaho)
    transport = PahoTransport()
    transport.connect(
        host="tv.example",
        port=36669,
        client_id="client",
        username="user-example",
        password="password-example",
        certfile=str(cert),
        keyfile=str(key),
        cafile=None,
        timeout=1,
    )
    client = created[0]
    assert client.context is not None
    assert client.context.verify_mode == ssl.CERT_NONE
    assert client.insecure is True
    assert client.username == "user-example"
    assert client.password == "password-example"
    assert transport.connected
    transport.subscribe("/remoteapp/mobile/broadcast/ui_service/state")
    transport.publish("/remoteapp/tv/remote_service/client/actions/sendkey", "KEY_HOME")
    assert client.subs == ["/remoteapp/mobile/broadcast/ui_service/state"]
    assert client.pubs == [("/remoteapp/tv/remote_service/client/actions/sendkey", "KEY_HOME")]

    class Incoming:
        topic = "/remoteapp/mobile/broadcast/ui_service/state"
        payload = b'{"statetype":"livetv"}'
        retain = True

    assert client.on_message is not None
    client.on_message(client, None, Incoming())
    message = transport.wait_for(lambda item: item.topic.endswith("/state"), 1)
    assert message.payload == '{"statetype":"livetv"}'
    assert message.retain is True
    transport.disconnect()
    assert transport.connected is False


def test_paho_transport_reports_a_refused_login(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cert, key = _openssl_cert(tmp_path, "vidaa-test")

    class FakeClient:
        def __init__(self, *_args: object, **_kwargs: object) -> None:
            self.on_connect = None
            self.on_message = None
            self.reason = 5

        def tls_set_context(self, _context: object) -> None:
            return None

        def tls_insecure_set(self, _value: bool) -> None:
            return None

        def username_pw_set(self, _username: str, _password: str) -> None:
            return None

        def connect(self, _host: str, _port: int, keepalive: int = 60) -> None:
            return None

        def loop_start(self) -> None:
            assert self.on_connect is not None
            self.on_connect(self, None, {}, self.reason, None)

        def loop_stop(self) -> None:
            return None

        def disconnect(self) -> None:
            return None

    monkeypatch.setattr("vidaa.transport.mqtt.Client", FakeClient)
    transport = PahoTransport()
    with pytest.raises(MqttRefused) as caught:
        transport.connect(
            host="tv.example",
            port=36669,
            client_id="client",
            username="user-example",
            password="password-example",
            certfile=str(cert),
            keyfile=str(key),
            cafile=None,
            timeout=1,
        )
    assert caught.value.rc == 5
    assert transport.connected is False
