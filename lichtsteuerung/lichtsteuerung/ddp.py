"""DDP (Distributed Display Protocol): Pixeldaten per UDP an WLED.

Paket = 10 Byte Header + RGB-Daten:
  Byte 0    Flags   0x40 = Version 1, +0x01 = Push (Bild jetzt anzeigen)
  Byte 1    Sequenznummer 1–15 (0 = nicht genutzt)
  Byte 2    Datentyp 0x0B = RGB, 8 Bit pro Kanal
  Byte 3    Ziel-ID 1 = Standardausgabe
  Byte 4–7  Offset der Daten in Byte (Big Endian)
  Byte 8–9  Länge der Daten in Byte (Big Endian)
Mehr als 480 Pixel werden auf mehrere Pakete verteilt, Push nur im letzten.
"""

from __future__ import annotations

import errno
import socket
import struct

DDP_PORT = 4048
FLAG_VER1 = 0x40
FLAG_PUSH = 0x01
TYPE_RGB8 = 0x0B
ID_DISPLAY = 0x01
MAX_PAYLOAD = 1440  # 480 RGB-Pixel, passt sicher in ein WLAN-Paket

# DSCP CS6 im IP-Header: Router mit WMM (praktisch alle) schicken die Pakete dann über die
# Sprach-Warteschlange, also mit Vorrang und ohne auf weitere Pakete zum Bündeln zu warten.
# Linux und macOS setzen das direkt, Windows ignoriert es ohne QoS-Richtlinie (siehe README).
TOS_CS6 = 48 << 2

_HEADER = struct.Struct("!BBBBIH")


def build_packets(rgb: bytes, seq: int = 1) -> list[bytes]:
    if len(rgb) % 3:
        raise ValueError("RGB-Daten müssen ein Vielfaches von 3 Byte lang sein")
    packets: list[bytes] = []
    total = len(rgb)
    offset = 0
    while True:
        chunk = rgb[offset:offset + MAX_PAYLOAD]
        last = offset + len(chunk) >= total
        flags = FLAG_VER1 | (FLAG_PUSH if last else 0)
        packets.append(_HEADER.pack(flags, seq & 0x0F, TYPE_RGB8, ID_DISPLAY, offset, len(chunk)) + chunk)
        offset += len(chunk)
        if last:
            return packets


def parse_header(packet: bytes) -> dict:
    """Für Simulator und Tests."""
    flags, seq, dtype, dest, offset, length = _HEADER.unpack_from(packet)
    return {"flags": flags, "push": bool(flags & FLAG_PUSH), "seq": seq, "type": dtype,
            "id": dest, "offset": offset, "length": length, "data": packet[10:10 + length]}


class DdpSender:
    """Ein UDP-Socket für alle Geräte, nicht blockierend."""

    def __init__(self) -> None:
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.setblocking(False)
        try:
            self.sock.setsockopt(socket.IPPROTO_IP, socket.IP_TOS, TOS_CS6)
        except (OSError, AttributeError):
            pass  # ohne Vorrang geht es auch
        self._seq: dict[tuple[str, int], int] = {}
        self.errors = 0

    def send(self, addr: tuple[str, int], rgb: bytes) -> bool:
        seq = self._seq.get(addr, 0) % 15 + 1
        self._seq[addr] = seq
        ok = True
        for pkt in build_packets(rgb, seq):
            try:
                self.sock.sendto(pkt, addr)
            except BlockingIOError:
                ok = False  # Sendepuffer voll: Bild verwerfen, das nächste kommt gleich
            except OSError as e:
                # Netz weg, Host unerreichbar … zählen, nicht abstürzen
                if e.errno not in (errno.EAGAIN, errno.EWOULDBLOCK):
                    self.errors += 1
                ok = False
                break
        return ok

    def close(self) -> None:
        self.sock.close()
