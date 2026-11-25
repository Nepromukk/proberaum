"""Hintergrund-Überwachung der Geräte: Adressauflösung und WLED-Status.

Läuft in einem eigenen Thread, damit DNS-Abfragen oder langsame ESPs nie die
Render-Schleife ausbremsen. Die Render-Schleife liest nur die fertigen Adressen.
"""

from __future__ import annotations

import ipaddress
import logging
import socket
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from . import wled
from .models import Device

log = logging.getLogger(__name__)


def _is_ip(host: str) -> bool:
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        return False


class DeviceMonitor:
    def __init__(self, interval_s: float = 10.0):
        self.interval_s = interval_s
        self._devices: list[Device] = []
        self._addrs: dict[str, tuple[str, int]] = {}
        self._status: dict[str, dict[str, Any]] = {}
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._pool = ThreadPoolExecutor(max_workers=8, thread_name_prefix="monitor")

    # ---------- öffentlich ----------

    def set_devices(self, devices: list[Device]) -> None:
        with self._lock:
            self._devices = list(devices)
            ids = {d.id for d in devices}
            self._status = {k: v for k, v in self._status.items() if k in ids}
            # IP-Adressen sofort eintragen, Hostnamen löst der Thread auf
            self._addrs = {k: v for k, v in self._addrs.items() if k in ids}
            for d in devices:
                if _is_ip(d.host):
                    self._addrs[d.id] = (d.host, d.ddp_port)
        self._wake.set()

    def addr(self, device: Device) -> tuple[str, int] | None:
        a = self._addrs.get(device.id)
        if a is None:
            return None
        return (a[0], device.ddp_port)

    def status(self) -> dict[str, dict[str, Any]]:
        with self._lock:
            return {k: dict(v) for k, v in self._status.items()}

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="monitor", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        if self._thread:
            self._thread.join(timeout=3)
        self._pool.shutdown(wait=False, cancel_futures=True)

    # ---------- intern ----------

    def _run(self) -> None:
        while not self._stop.is_set():
            with self._lock:
                devices = list(self._devices)
            if devices:
                list(self._pool.map(self._check, devices))
            self._wake.wait(self.interval_s)
            self._wake.clear()

    def _check(self, d: Device) -> None:
        st: dict[str, Any] = {"checked": time.time()}
        ip = d.host if _is_ip(d.host) else None
        if ip is None:
            try:
                ip = socket.getaddrinfo(d.host, d.ddp_port, socket.AF_INET, socket.SOCK_DGRAM)[0][4][0]
            except (OSError, IndexError) as e:
                st.update(online=False, error=f"Name nicht auflösbar: {e}")
        if ip:
            with self._lock:
                self._addrs[d.id] = (ip, d.ddp_port)
            st["ip"] = ip
            try:
                info = wled.get_info(ip, d.http_port, timeout=2.0)
                n = wled.leds_count(info)
                wifi = info.get("wifi", {}) if isinstance(info.get("wifi"), dict) else {}
                st.update(
                    online=True,
                    version=info.get("ver"),
                    wled_name=info.get("name"),
                    leds=n,
                    live=bool(info.get("live")),
                    live_source=info.get("lm") or None,
                    live_ip=info.get("lip") or None,
                    wifi_signal=wifi.get("signal"),
                    wifi_rssi=wifi.get("rssi"),
                    pixel_mismatch=(n is not None and n != d.pixel_count),
                )
            except wled.WledError as e:
                st.update(online=False, error=str(e))
        with self._lock:
            if any(x.id == d.id for x in self._devices):
                self._status[d.id] = st
