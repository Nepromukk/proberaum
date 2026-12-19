"""Auslastung des Rechners für die Anzeige oben im Editor (neben der Bildrate).

Ein eigener Thread schläft und fragt einmal pro Sekunde ab: Prozessor gesamt, Anteil dieses
Programms, Arbeitsspeicher gesamt und dieses Programms. Eine Abfrage dauert deutlich unter einer
Millisekunde, die Render-Schleife merkt davon nichts. Der Anteil des Programms kommt aus der
Standardbibliothek (time.process_time), alles andere aus dem Paket psutil. Fehlt psutil, gibt es
nur den Anteil des Programms.
"""

from __future__ import annotations

import os
import threading
import time
from typing import Any

try:
    import psutil
except ImportError:   # pragma: no cover - je nach Installation
    psutil = None

INTERVAL_S = 1.0
MB = 1024 * 1024


class SysLoad:
    def __init__(self, interval: float = INTERVAL_S) -> None:
        self._interval = interval
        self._cores = os.cpu_count() or 1
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._proc = None
        self._last = (time.monotonic(), time.process_time())
        # Wird bei jeder Abfrage durch ein neues dict ersetzt, nie verändert: Lesen ohne Sperre
        self._values: dict[str, Any] = {"cores": self._cores, "psutil": psutil is not None}

    def start(self) -> None:
        if self._thread is not None:
            return
        self._stop.clear()
        self._prime()
        self._thread = threading.Thread(target=self._run, name="sysload", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2)
            self._thread = None

    def values(self) -> dict[str, Any]:
        return self._values

    def _prime(self) -> None:
        """Erste Messung als Startpunkt: Prozent-Werte entstehen aus dem Abstand zweier Abfragen."""
        self._last = (time.monotonic(), time.process_time())
        if psutil is not None:
            try:
                self._proc = psutil.Process()
                psutil.cpu_percent(None)
            except Exception:   # noqa: BLE001 - dann eben ohne Gesamtwerte
                self._proc = None

    def _run(self) -> None:
        while not self._stop.wait(self._interval):
            self._values = self.sample()

    def sample(self) -> dict[str, Any]:
        now, cpu = time.monotonic(), time.process_time()
        wall0, cpu0 = self._last
        self._last = (now, cpu)
        out: dict[str, Any] = {"cores": self._cores, "psutil": psutil is not None}
        if now > wall0:
            share = (cpu - cpu0) / (now - wall0) * 100.0 / self._cores
            out["proc_cpu"] = round(min(100.0, max(0.0, share)), 1)
        if psutil is not None:
            try:
                out["cpu"] = round(psutil.cpu_percent(None), 1)
                vm = psutil.virtual_memory()
                out["mem"] = round(vm.percent, 1)
                out["mem_total_mb"] = round(vm.total / MB)
                out["mem_used_mb"] = round((vm.total - vm.available) / MB)
                if self._proc is not None:
                    out["proc_mem_mb"] = round(self._proc.memory_info().rss / MB)
            except Exception:   # noqa: BLE001 - lieber Lücke in der Anzeige als Absturz
                pass
        return out
