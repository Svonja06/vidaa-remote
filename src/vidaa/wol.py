"""Wake-on-LAN magic packets. No address is built in."""

from __future__ import annotations

import socket
from collections.abc import Sequence

from vidaa.credentials import normalize_mac


def magic_packet(mac: str) -> bytes:
    """Six ``0xff`` bytes followed by the hardware address repeated sixteen times."""
    hardware = bytes(int(part, 16) for part in normalize_mac(mac).split(":"))
    return b"\xff" * 6 + hardware * 16


def send_magic_packets(macs: Sequence[str], broadcast: str, port: int) -> None:
    """Send one magic packet per MAC to ``broadcast:port``."""
    packets = [magic_packet(mac) for mac in macs]
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        for packet in packets:
            sock.sendto(packet, (broadcast, port))
    finally:
        sock.close()
