"""Framing between the bridge and the Windows helper (windows/ldn_tunnel.py). Pure Python, unit-tested.

The bridge runs in WSL on the same PC, or on another Linux computer on the home network. Each message is a 1-byte type, a 2-byte big-endian length, then the payload. The Windows helper keeps its own copy of
this, since it runs from Windows without the package installed: keep the two the same.
"""
from __future__ import annotations

import socket
import struct

# bridge -> helper: 4-byte IPv4 address, 1-byte prefix length, then optionally the 2-byte MTU of the bridge's LDN
# interface. Set the adapter to this address and MTU.
CONFIG = 1
PACKET = 2  # either way: one IPv4 packet
# When the emulator hosts, the bridge reaches its ldn_mitm control plane through the helper, which runs next to it.
SCAN = 3  # bridge -> helper: 1-byte sequence number. Send Scan to the emulator.
SCAN_RESULT = 4  # helper -> bridge: the same number, then the emulator's ScanResp packet, or nothing if no answer
STATION_OPEN = 5  # bridge -> helper: 1-byte station id, then a Connect packet. Connect a station to the emulator.
STATION_CLOSED = 6  # either way: 1-byte station id. The station left, or the emulator hung up on it.
HEADER = struct.Struct("!BH")
DEFAULT_PORT = 11453


def encode(kind: int, payload: bytes) -> bytes:
    return HEADER.pack(kind, len(payload)) + payload


def config(ip: str, prefix: int, mtu: int = 0) -> bytes:
    return encode(CONFIG, socket.inet_aton(ip) + bytes([prefix]) + (struct.pack("!H", mtu) if mtu else b""))


def parse_config(payload: bytes) -> tuple[str, int]:
    return socket.inet_ntoa(payload[:4]), payload[4]


def parse_config_mtu(payload: bytes) -> int | None:
    return struct.unpack("!H", payload[5:7])[0] if len(payload) >= 7 else None


def station_open(station: int, connect_packet: bytes) -> bytes:
    return encode(STATION_OPEN, bytes([station]) + connect_packet)


def station_closed(station: int) -> bytes:
    return encode(STATION_CLOSED, bytes([station]))


class Decoder:
    def __init__(self) -> None:
        self._buf = bytearray()

    def feed(self, data: bytes) -> list[tuple[int, bytes]]:
        self._buf += data
        out = []
        while len(self._buf) >= HEADER.size:
            kind, length = HEADER.unpack_from(self._buf)
            if len(self._buf) < HEADER.size + length:
                break
            out.append((kind, bytes(self._buf[HEADER.size:HEADER.size + length])))
            del self._buf[:HEADER.size + length]
        return out
