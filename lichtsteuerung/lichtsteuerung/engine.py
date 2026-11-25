"""Render-Schleife: eigener Thread, fester Takt, sendet ununterbrochen an alle Geräte.

Das Backend schickt nur Befehle (Warteschlange). Die Schleife übernimmt sie zu Beginn
jedes Bildes. Klicks im Browser oder viele Clients bremsen das Licht dadurch nicht aus.

Pipeline pro Bild:
  Effekt rendern → Master/Blackout → Identifizieren → [Farbkorrektur ab Phase 2]
  → Strombegrenzung → 8 Bit → DDP
"""

from __future__ import annotations

import logging
import queue
import threading
import time
from typing import Any, Callable

import numpy as np

from . import power, testeffects
from .ddp import DdpSender
from .models import Device, Psu, Settings, device_max_brightness

log = logging.getLogger(__name__)

Resolver = Callable[[Device], "tuple[str, int] | None"]

# Ab dieser Absenkung zählt ein Bild für die Warnung "oft begrenzt" (1–2 % sieht man nicht)
NOTICEABLE = 0.97

DEFAULT_ASSIGNMENT = {"effect": "solid", "values": {"color": "#ff7a30", "brightness": 0.2}}


class Engine:
    def __init__(self, settings: Settings, devices: list[Device], psus: list[Psu],
                 resolve: Resolver, runtime: dict[str, Any] | None = None,
                 sender: DdpSender | None = None):
        self._settings = settings
        self._devices = list(devices)
        self._psus = list(psus)
        self._resolve = resolve
        self._sender = sender or DdpSender()
        self._cmds: queue.SimpleQueue = queue.SimpleQueue()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._snap_lock = threading.Lock()
        self._snapshot: dict[str, Any] = {}
        self._preview: dict[str, bytes] = {}
        self._render_errors: set[str] = set()

        rt = runtime or {}
        self._master = float(np.clip(rt.get("master", 1.0), 0.0, 1.0))
        self._blackout = bool(rt.get("blackout", False))
        self._output = bool(rt.get("output", True))
        # Ziel → (Beschreibung, Effekt). Ziel: "*" | Geräte-ID | "group:<name>"
        self._assign: dict[str, tuple[dict[str, Any], testeffects.TestEffect]] = {}
        for target, spec in (rt.get("assignments") or {"*": DEFAULT_ASSIGNMENT}).items():
            try:
                self._assign[target] = (spec, testeffects.create(spec["effect"], spec.get("values")))
            except (KeyError, ValueError, TypeError) as e:
                log.warning("Gespeicherte Zuweisung für %s ignoriert: %s", target, e)
        self._identify: dict[str, float] = {}  # Geräte-ID → Ende (monotone Zeit)

        # Statistik
        self._fps = 0.0
        self._fps_window = 0.0
        self._fps_count = 0
        self._tick_ms = 0.0
        self._tick_ms_max = 0.0
        self._frames = 0
        self._limited_ratio: dict[str, float] = {}
        self._psu_limited_ratio: dict[str, float] = {}
        self._last_report = power.PowerReport()

    # ---------- öffentliche Befehle (thread-sicher) ----------

    def set_config(self, settings: Settings, devices: list[Device], psus: list[Psu]) -> None:
        self._cmds.put(("config", (settings, list(devices), list(psus))))

    def set_master(self, value: float) -> None:
        self._cmds.put(("master", float(np.clip(value, 0.0, 1.0))))

    def set_blackout(self, on: bool) -> None:
        self._cmds.put(("blackout", bool(on)))

    def toggle_blackout(self) -> None:
        self._cmds.put(("blackout_toggle", None))

    def set_output(self, on: bool) -> None:
        self._cmds.put(("output", bool(on)))

    def set_effect(self, target: str, effect_id: str, values: dict[str, Any] | None = None) -> None:
        """Prüft sofort (Fehler landen beim Aufrufer), übernimmt im nächsten Bild."""
        effect = testeffects.create(effect_id, values)
        spec = {"effect": effect_id, "values": effect.values}
        self._cmds.put(("effect", (target, spec, effect)))

    def identify(self, device_id: str, seconds: float = 5.0) -> None:
        self._cmds.put(("identify", (device_id, float(seconds))))

    def runtime_state(self) -> dict[str, Any]:
        with self._snap_lock:
            return dict(self._snapshot.get("runtime", {}))

    def snapshot(self) -> dict[str, Any]:
        with self._snap_lock:
            return dict(self._snapshot)

    def preview(self) -> dict[str, bytes]:
        with self._snap_lock:
            return dict(self._preview)

    def start(self) -> None:
        self._update_snapshot()
        self._thread = threading.Thread(target=self._run, name="render", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2)
        self._sender.close()

    # ---------- Render-Thread ----------

    def _run(self) -> None:
        start = time.perf_counter()
        next_t = start
        self._fps_window = start
        while not self._stop.is_set():
            try:
                self._process_commands()
                t0 = time.perf_counter()
                self._tick(t0 - start)
                t1 = time.perf_counter()
                self._stats(t0, t1)
            except Exception:  # Die Schleife darf nie sterben
                log.exception("Fehler in der Render-Schleife")
            period = 1.0 / self._settings.fps
            next_t += period
            now = time.perf_counter()
            if next_t < now - period:
                next_t = now  # weit hinterher (z. B. Rechner hing): nicht nachholen, neu takten
            else:
                time.sleep(max(0.0, next_t - now))

    def _process_commands(self) -> None:
        while True:
            try:
                cmd, arg = self._cmds.get_nowait()
            except queue.Empty:
                return
            if cmd == "config":
                self._settings, self._devices, self._psus = arg
                ids = {d.id for d in self._devices}
                self._limited_ratio = {k: v for k, v in self._limited_ratio.items() if k in ids}
            elif cmd == "master":
                self._master = arg
            elif cmd == "blackout":
                self._blackout = arg
            elif cmd == "blackout_toggle":
                self._blackout = not self._blackout
            elif cmd == "output":
                self._output = arg
            elif cmd == "effect":
                target, spec, effect = arg
                if target == "*":
                    self._assign.clear()
                elif target.startswith("group:"):
                    group = target[len("group:"):]
                    for d in self._devices:
                        if group in d.groups:
                            self._assign.pop(d.id, None)
                self._assign[target] = (spec, effect)
            elif cmd == "identify":
                dev_id, seconds = arg
                self._identify[dev_id] = time.monotonic() + seconds

    def _effect_for(self, d: Device) -> testeffects.TestEffect | None:
        if d.id in self._assign:
            return self._assign[d.id][1]
        for g in d.groups:
            if (a := self._assign.get(f"group:{g}")) is not None:
                return a[1]
        a = self._assign.get("*")
        return a[1] if a else None

    def _tick(self, t: float) -> None:
        devices = self._devices
        frames: dict[str, np.ndarray] = {}
        for d in devices:
            n = d.pixel_count
            eff = self._effect_for(d)
            f = None
            if eff is not None:
                try:
                    f = np.asarray(eff.render(t, n), dtype=np.float32)
                    if f.shape != (n, 3):
                        raise ValueError(f"Effekt lieferte Form {f.shape}, erwartet {(n, 3)}")
                    self._render_errors.discard(d.id)
                except Exception:
                    if d.id not in self._render_errors:
                        log.exception("Effekt für %s fehlerhaft, sende Schwarz", d.id)
                        self._render_errors.add(d.id)
                    f = None
            # clip erzeugt außerdem eine beschreibbare Kopie
            frames[d.id] = np.zeros((n, 3), np.float32) if f is None else np.clip(f, 0.0, 1.0)

        # Master × Helligkeitsgrenze des Geräts (z. B. Röhren gedeckelt, damit der Floor nicht überstrahlt)
        for d in devices:
            scale = self._master * device_max_brightness(d, self._settings)
            if scale < 1.0:
                frames[d.id] *= scale

        # Identifizieren: Gerät blinkt weiß (2 Hz), sichtbar auch bei Master 0
        if self._identify:
            now = time.monotonic()
            blink_on = (now * 2.0) % 1.0 < 0.5
            for dev_id, until in list(self._identify.items()):
                if now > until:
                    del self._identify[dev_id]
                elif dev_id in frames:
                    frames[dev_id][:] = 0.35 if blink_on else 0.0

        if self._blackout:
            for f in frames.values():
                f[:] = 0.0

        # Farbkorrektur (Gamma, Abgleich pro Gerät) folgt in Phase 2 bzw. 4

        report = power.apply_limits(frames, devices, self._psus, self._settings)

        preview: dict[str, bytes] = {}
        send = self._output
        for d in devices:
            # Abrunden statt runden: der tatsächliche Strom liegt nie über der Schätzung
            data = (frames[d.id] * 255.0).astype(np.uint8).tobytes()
            preview[d.id] = data
            if send and d.enabled:
                addr = self._resolve(d)
                if addr is not None:
                    self._sender.send(addr, data)

        self._last_report = report
        with self._snap_lock:
            self._preview = preview

    def _stats(self, t0: float, t1: float) -> None:
        self._frames += 1
        # Bildrate: gezählte Bilder pro Messfenster (ca. 1 s)
        self._fps_count += 1
        if t0 - self._fps_window >= 1.0:
            self._fps = self._fps_count / (t0 - self._fps_window)
            self._fps_window = t0
            self._fps_count = 0
        ms = (t1 - t0) * 1000.0
        self._tick_ms = self._tick_ms * 0.95 + ms * 0.05
        self._tick_ms_max = max(self._tick_ms_max * 0.999, ms)
        # Anteil begrenzter Bilder, gleitend über ca. 10 s
        alpha = 1.0 / (self._settings.fps * 10)
        rep = self._last_report
        for dev_id, factor in rep.device_factor.items():
            r = self._limited_ratio.get(dev_id, 0.0)
            self._limited_ratio[dev_id] = r + alpha * ((1.0 if factor < NOTICEABLE else 0.0) - r)
        for psu_id, factor in rep.psu_factor.items():
            r = self._psu_limited_ratio.get(psu_id, 0.0)
            self._psu_limited_ratio[psu_id] = r + alpha * ((1.0 if factor < NOTICEABLE else 0.0) - r)
        if self._frames % max(1, self._settings.fps // 5) == 0:
            self._update_snapshot()

    def _update_snapshot(self) -> None:
        rep = self._last_report
        warn = self._settings.power.warn_ratio
        snap = {
            "fps": round(self._fps, 1),
            "fps_target": self._settings.fps,
            "tick_ms": round(self._tick_ms, 2),
            "tick_ms_max": round(self._tick_ms_max, 2),
            "frames": self._frames,
            "send_errors": self._sender.errors,
            "runtime": {
                "master": self._master,
                "blackout": self._blackout,
                "output": self._output,
                "assignments": {k: v[0] for k, v in self._assign.items()},
            },
            "power": {
                "devices": {
                    i: {"ma": round(rep.device_ma.get(i, 0.0)),
                        "raw_ma": round(rep.device_raw_ma.get(i, 0.0)),
                        "factor": round(rep.device_factor.get(i, 1.0), 3),
                        "limited_ratio": round(self._limited_ratio.get(i, 0.0), 3),
                        "warn": self._limited_ratio.get(i, 0.0) > warn}
                    for i in rep.device_raw_ma
                },
                "psus": {
                    i: {"ma": round(rep.psu_ma.get(i, 0.0)),
                        "factor": round(rep.psu_factor.get(i, 1.0), 3),
                        "limited_ratio": round(self._psu_limited_ratio.get(i, 0.0), 3),
                        "warn": self._psu_limited_ratio.get(i, 0.0) > warn}
                    for i in rep.psu_ma
                },
            },
        }
        with self._snap_lock:
            self._snapshot = snap
