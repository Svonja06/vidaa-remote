"""Wake-on-LAN packet layout. The socket is replaced so nothing is sent."""

from __future__ import annotations

from vidaa.wol import magic_packet, send_magic_packets

MAC = "02:00:00:00:00:0a"


class _Socket:
    def __init__(self, *_args: object, **_kwargs: object) -> None:
        self.sets = []
        self.sent = []

    def setsockopt(self, level: int, option: int, value: int) -> None:
        self.sets.append((level, option, value))

    def sendto(self, payload: bytes, address: tuple[str, int]) -> None:
        self.sent.append((payload, address))

    def close(self) -> None:
        return None


def test_magic_packet_layout() -> None:
    packet = magic_packet("02-00-00-00-00-0A")
    hardware = bytes.fromhex("02000000000a")
    assert packet == b"\xff" * 6 + hardware * 16
    assert len(packet) == 102


def test_send_uses_the_configured_broadcast(monkeypatch) -> None:
    created: list[_Socket] = []

    def factory(*args: object, **kwargs: object) -> _Socket:
        sock = _Socket(*args, **kwargs)
        created.append(sock)
        return sock

    monkeypatch.setattr("vidaa.wol.socket.socket", factory)
    send_magic_packets([MAC, "02:00:00:00:00:0b"], "255.255.255.255", 9)
    assert len(created) == 1
    assert len(created[0].sent) == 2
    assert created[0].sent[0][1] == ("255.255.255.255", 9)
    assert created[0].sent[0][0] == magic_packet(MAC)
    assert created[0].sets
