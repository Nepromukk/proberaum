"""Geräte im Netz finden: per mDNS (Multicast DNS) oder Subnetz-Scan.

mDNS ist bequem, auf ESP8266 und hinter manchen Windows-Firewalls aber unzuverlässig.
Der Scan fragt jede Adresse im Subnetz direkt nach /json/info und klappt immer,
wenn die Geräte feste IPs im Licht-WLAN haben.
"""

from __future__ import annotations

import ipaddress
import logging
import socket
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Any

from . import wled
from .models import Device, Settings
from .naming import suggest_device

log = logging.getLogger(__name__)

WLED_SERVICE = "_wled._tcp.local."
MAX_SCAN_HOSTS = 1024


@dataclass
class Found:
    host: str
    http_port: int = 80
    names: list[str] = field(default_factory=list)  # mDNS-Namen, WLED-Name, …
    info: dict[str, Any] | None = None

    def to_device(self, settings: Settings) -> Device:
        info = self.info or {}
        # Nur der Simulator meldet einen abweichenden DDP-Port, echte WLED-Geräte nutzen 4048
        ddp_port = info.get("x_ddp_port", 4048)
        return suggest_device(
            names=self.names, host=self.host, settings=settings, info=info,
            http_port=self.http_port, ddp_port=ddp_port if isinstance(ddp_port, int) else 4048,
        )


def probe(host: str, http_port: int = 80, names: list[str] | None = None,
          timeout: float = 1.5, settings: Settings | None = None) -> Found | None:
    """Fragt ein einzelnes Gerät ab. None, wenn dort kein WLED antwortet."""
    try:
        info = wled.get_info(host, http_port, timeout)
    except wled.WledError:
        return None
    all_names = list(names or [])
    # Ohne mDNS (Subnetz-Scan) den mDNS-Namen aus der Gerätekonfiguration holen
    if not all_names:
        if mdns := wled.get_mdns_name(host, http_port):
            all_names.append(mdns)
    if isinstance(info.get("name"), str):
        all_names.append(info["name"])
    return Found(host=host, http_port=http_port, names=all_names, info=info)


def discover_mdns(timeout: float = 3.0, settings: Settings | None = None) -> list[Found]:
    from zeroconf import IPVersion, ServiceBrowser, ServiceListener, Zeroconf

    class Listener(ServiceListener):
        def __init__(self) -> None:
            self.names: set[str] = set()

        def add_service(self, zc, type_, name):
            self.names.add(name)

        def update_service(self, zc, type_, name):
            self.names.add(name)

        def remove_service(self, zc, type_, name):
            pass

    zc = Zeroconf(ip_version=IPVersion.V4Only)
    listener = Listener()
    try:
        ServiceBrowser(zc, WLED_SERVICE, listener)
        time.sleep(timeout)
        candidates: list[tuple[str, int, list[str]]] = []
        for name in sorted(listener.names):
            info = zc.get_service_info(WLED_SERVICE, name, timeout=1500)
            if not info:
                continue
            addrs = info.parsed_addresses(IPVersion.V4Only)
            if not addrs:
                continue
            candidates.append((addrs[0], info.port or 80, [name, info.server or ""]))
    finally:
        zc.close()

    with ThreadPoolExecutor(max_workers=16) as pool:
        results = pool.map(lambda c: probe(c[0], c[1], c[2], settings=settings), candidates)
    return _dedupe([r for r in results if r])


def scan_subnet(cidr: str, timeout: float = 0.8, settings: Settings | None = None) -> list[Found]:
    net = ipaddress.ip_network(cidr, strict=False)
    if net.version != 4:
        raise ValueError("Nur IPv4-Netze werden gescannt")
    hosts = list(net.hosts())
    if len(hosts) > MAX_SCAN_HOSTS:
        raise ValueError(f"Netz zu groß ({len(hosts)} Adressen, maximal {MAX_SCAN_HOSTS})")

    def check(ip: ipaddress.IPv4Address) -> Found | None:
        # Erst kurz prüfen, ob Port 80 offen ist, das spart HTTP-Timeouts
        try:
            with socket.create_connection((str(ip), 80), timeout=timeout):
                pass
        except OSError:
            return None
        return probe(str(ip), 80, timeout=1.5, settings=settings)

    with ThreadPoolExecutor(max_workers=64) as pool:
        results = pool.map(check, hosts)
    return _dedupe([r for r in results if r])


def local_ip() -> str | None:
    """IP der Schnittstelle mit Standardroute."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 9))  # TEST-NET, es wird nichts gesendet
            return s.getsockname()[0]
    except OSError:
        return None


def local_subnet_guess() -> str | None:
    """Vorschlag fürs Scan-Feld: /24-Netz der Schnittstelle mit Standardroute."""
    ip = local_ip()
    return str(ipaddress.ip_network(f"{ip}/24", strict=False)) if ip else None


def _dedupe(found: list[Found]) -> list[Found]:
    seen: dict[tuple[str, int], Found] = {}
    for f in found:
        seen.setdefault((f.host, f.http_port), f)
    return list(seen.values())
