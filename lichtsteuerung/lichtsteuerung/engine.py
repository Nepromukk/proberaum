"""Render-Schleife: eigener Thread, fester Takt, sendet ununterbrochen an alle Geräte.

Das Backend schickt nur Befehle (Warteschlange). Die Schleife übernimmt sie zu Beginn
jedes Bildes. Klicks im Browser oder viele Clients bremsen das Licht dadurch nicht aus.

Pipeline pro Bild (Werte 0..1):
  Audio/Takt-Kontext → Effekte weiterzählen → pro Gerät rendern (empfundene Helligkeit)
  → Überblendung (oder eingefrorenes Bild) → Master × Helligkeitsgrenze → Gruppen aus → Identifizieren
  → Blackout → Strobo/Flash (Live-Halten-Knöpfe, optional nur auf bestimmte Gruppen) → Gamma (→ linear) → Farbabgleich → Strombegrenzung → 8 Bit → DDP
Die Vorschau im Browser bekommt die gesendeten Werte zurückgerechnet in empfundene Helligkeit.

Gerendert wird pro Einheit: Segment oder ungeteiltes Gerät (segments.py). Ein aufgeteilter Controller
bekommt ein zusammengesetztes Bild aus seinen Segmenten, also weiter ein DDP-Bild pro WLED-Gerät.
Wie sich ein Effekt auf mehrere Geräte verteilt (gleich, gespiegelt, versetzt, ein langes), regelt
effects/spread.py; die Reihenfolge der Geräte kommt aus der Lage im Raum oder den Einstellungen (geometry.room_chain).

Zusätzlich gibt es einen Entwurf (Effekt-Editor): wird mitgerechnet, aber nie gesendet.
"""

from __future__ import annotations

import base64
import logging
import queue
import sys
import threading
import time
import zlib
from dataclasses import dataclass, replace
from typing import Any, Callable

import numpy as np

from . import power, segments
from .ddp import DdpSender
from .effects.model import Effect
from .effects.modulation import ModContext
from .effects.render import CompiledEffect
from .effects.spread import Group, Slot
from .geometry import local_layout, room_chain, run_length
from .models import Device, Psu, Settings, device_color_gain, device_max_brightness
from .sysload import SysLoad
from .wintime import precise_timing


STRIP_PIXELS = 48   # Breite der Mini-Vorschau pro Ebene
STRIP_U = np.linspace(0.0, 1.0, STRIP_PIXELS, dtype=np.float32)
STRIP_SEED = 2_147_483_000   # eigener Zustand (Feuer, Blitze), stört die Geräte nicht

log = logging.getLogger(__name__)

Resolver = Callable[[Device], "tuple[str, int] | None"]
ContextProvider = Callable[[float], ModContext]
EventClock = Callable[[], "float | None"]   # Sekunden bis zum nächsten vorhergesagten Ereignis (Beat)

# WLED zeigt ein Realtime-Bild frühestens 15 ms nach dem vorigen an (udp.cpp: millis() - lastShow > 15).
# Ein Bild, das früher kommt, wartet im Gerät. Deshalb nie enger senden als das.
MIN_GAP = 0.016
# Vorhergesagte Beats: so viele Bilder vorher den Takt leicht strecken, damit eins genau auf den Beat fällt
ALIGN_FRAMES = 4
# Letztes Stück vor einem Bild genau schlafen statt auf das Ereignis zu warten
FINE_WAIT = 0.002
# Python lässt immer nur einen Thread rechnen und wechselt standardmäßig erst nach 5 ms. Die Render-Schleife gibt
# den Interpreter pro Bild viele Male kurz ab (Senden, größere numpy-Rechnungen) und wartet dann jedes Mal, bis
# z. B. die Audio-Analyse ihre 5 ms verbraucht hat. Auf schwachen Rechnern wurden so aus 30 Bildern 6.
# Mit 0,5 ms kommt sie schnell wieder dran; das Umschalten selbst kostet kaum etwas.
THREAD_SWITCH_S = 0.0005

# Halten-Knöpfe (Flash, Strobo): so lange wirkt ein "an", wenn der Browser nichts mehr schickt.
# Der Browser wiederholt "an" alle 0,4 s. Reißt das WLAN ab, geht der Knopf von selbst aus.
HOLD_TIMEOUT = 1.2

# Ab dieser Absenkung zählt ein Bild für die Warnung "oft begrenzt" (1–2 % sieht man nicht)
NOTICEABLE = 0.97


@dataclass
class Assignment:
    spec: dict[str, Any]          # {"effect": id, "preset"?: id} oder {"inline": {...}}, so wird es gespeichert
    compiled: CompiledEffect
    effect_id: str | None

    @property
    def name(self) -> str:
        return self.compiled.effect.name


def device_layers(dev_id: str, capture: list, brightness: float) -> dict[str, Any]:
    """Ebenen eines Geräts für den Editor: je Ebene RGBA (Farbe mit Gamma 2.2, Deckung linear, 8 Bit, base64),
    Deckkraft, Mischen und aktiv. Der Browser mischt daraus „allein“, „bis hier“ und die Mischmodus-Vorschau."""
    out = []
    n = 0
    for rgb, a, opacity, blend, enabled in capture:
        rgb = np.clip(np.asarray(rgb, np.float32), 0.0, 1.0)
        n = len(rgb)
        px = np.empty((n, 4), np.uint8)
        px[:, :3] = (rgb ** (1 / 2.2) * 255 + 0.5).astype(np.uint8)
        px[:, 3] = (np.clip(a, 0.0, 1.0) * 255 + 0.5).astype(np.uint8)
        out.append({"c": base64.b64encode(px.tobytes()).decode("ascii"), "o": round(opacity, 4), "b": blend,
                    "e": enabled})
    return {"dev": dev_id, "n": n, "br": round(float(brightness), 4), "L": out}


def _fallback_context() -> ContextProvider:
    beat = [0.0]

    def provider(dt: float) -> ModContext:
        beat[0] += dt * 120.0 / 60.0
        return ModContext(beat_pos=beat[0], bpm=120.0)
    return provider


def fade_rate(level: float) -> float:
    """Tempo einer Überblendung, die ein Pegel treibt: still = 0,15-fach (nie ganz stehen),
    halber Pegel = etwa normal, voller Pegel = doppelt so schnell."""
    return 0.15 + 1.85 * max(0.0, min(1.0, level))


class Engine:
    def __init__(self, settings: Settings, devices: list[Device], psus: list[Psu],
                 resolve: Resolver, runtime: dict[str, Any] | None = None,
                 assignments: dict[str, tuple[dict, Effect]] | None = None,
                 sender: DdpSender | None = None, context: ContextProvider | None = None):
        self._settings = settings
        self._devices = list(devices)
        self._psus = list(psus)
        self._resolve = resolve
        self._sender = sender or DdpSender()
        self._context = context or _fallback_context()
        self._next_event: EventClock | None = None
        self._wake = threading.Event()
        self._cmds: queue.SimpleQueue = queue.SimpleQueue()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._snap_lock = threading.Lock()
        self._snapshot: dict[str, Any] = {}
        self._preview: dict[str, bytes] = {}
        self._draft_preview: dict[str, bytes] | None = None
        self._draft_layers: list[bytes] | None = None   # Mini-Vorschau: Beitrag jeder Ebene des Entwurfs
        # Werte des Entwurfs für die Grafiken im Editor (Formel-Graph, Hüllkurven, Live-Punkte am Regler).
        # Impulse (Beat, Kick …) dauern nur ein Bild: sie werden gesammelt, bis jemand die Werte abholt.
        self._draft_info: dict[str, Any] | None = None
        self._draft_trig: set[str] = set()
        # Den Entwurf nur neu rechnen, wenn das letzte Ergebnis abgeholt wurde (Browser zeigt die Vorschau mit
        # preview_fps, meist 20/s). Sonst lief er in jedem Bild (30–60/s) mit und verdoppelte die Rechenzeit.
        # Holt niemand ab (Vorschau aus, Tab versteckt), wird er gar nicht gerechnet.
        self._draft_pulled = True
        self._draft_at = -1e9
        # Gerät, dessen Ebenen einzeln mitgeschickt werden (Ebenen-Streifen, Mischmodus-Vorschau, Pixel-Lupe).
        # None oder nicht im Ziel: das erste Gerät im Ziel.
        self._inspect: str | None = None
        self._render_errors: set[str] = set()
        self._layout: dict[str, tuple[np.ndarray, int]] = {}
        self._groups: dict[tuple[str, ...], tuple[Group, list[str]]] = {}   # Geräte zusammen → Plätze, Reihenfolge
        self._rig = segments.Rig()
        self._units: list[Device] = []
        self._unit_by_id: dict[str, Device] = {}
        self._rebuild_layout()

        rt = runtime or {}
        self._master = float(np.clip(rt.get("master", 1.0), 0.0, 1.0))
        self._blackout = bool(rt.get("blackout", False))
        self._output = bool(rt.get("output", True))
        self._assign: dict[str, Assignment] = self._expanded(assignments or {}, {})
        self._fade_from: dict[str, Assignment] | None = None  # Überblendung (Phase 4)
        self._fade_t = 0.0
        self._fade_len = 0.0
        self._fade_drive: str | None = None   # Pegel-Quelle, die das Tempo der Überblendung treibt
        self._draft: tuple[str, CompiledEffect] | None = None
        self._identify: dict[str, float] = {}
        # Live-Knöpfe: Flash/Strobo bis zu dieser Zeit (monotonic), Freeze hält das letzte Effektbild
        self._flash_until = 0.0
        self._flash_level = 1.0     # Anschlagstärke des Pads (0..1)
        self._strobe_until = 0.0
        self._strobe_level = 1.0
        self._strobe: Assignment | None = None
        self._frozen = False
        self._freeze_frames: dict[str, np.ndarray] | None = None
        # Gruppen aus (Live): Geräte darin bleiben dunkel. Ziel für Flash/Strobo: leer = alle Geräte
        self._groups_off: set[str] = {str(g) for g in rt.get("groups_off", []) if isinstance(g, str)}
        self._hold_groups: set[str] = set()
        self._last_ctx = ModContext()
        # Test-Auslöser an der Effekt-Vorschau: wirken nur auf den Entwurf, nie auf die Lampen
        self._test_pulses: set[str] = set()
        self._test_section: str | None = None
        self._test_section_t = 0.0
        self._snapshot_due = False

        # Statistik
        self._fps = 0.0
        self._fps_window = 0.0
        self._fps_count = 0
        self._tick_ms = 0.0
        self._sysload = SysLoad()
        self._tick_ms_max = 0.0
        # Woran es hakt, wenn die Bildrate fällt: selbst gerechnet (CPU-Zeit dieses Threads) oder gewartet
        # (andere Threads/Programme), und wie spät die Schleife nach dem Schlafen dran war
        self._tick_cpu_ms = 0.0
        self._late_ms = 0.0
        self._frames = 0
        self._limited_ratio: dict[str, float] = {}
        self._psu_limited_ratio: dict[str, float] = {}
        self._last_report = power.PowerReport()

    # ---------- öffentliche Befehle (thread-sicher) ----------

    def set_config(self, settings: Settings, devices: list[Device], psus: list[Psu]) -> None:
        self._cmds.put(("config", (settings, list(devices), list(psus))))

    def set_context(self, provider: ContextProvider) -> None:
        self._cmds.put(("context", provider))

    def set_event_clock(self, fn: EventClock | None) -> None:
        """Bilder so legen, dass eins genau auf jeden vorhergesagten Beat fällt."""
        self._next_event = fn

    def wake(self) -> None:
        """Sofort ein Bild rechnen (z. B. Drop oder Bass-Einsatz erkannt). Aus jedem Thread aufrufbar."""
        self._wake.set()

    def set_master(self, value: float) -> None:
        self._cmds.put(("master", float(np.clip(value, 0.0, 1.0))))

    def set_blackout(self, on: bool) -> None:
        self._cmds.put(("blackout", bool(on)))

    def toggle_blackout(self) -> None:
        self._cmds.put(("blackout_toggle", None))

    def set_output(self, on: bool) -> None:
        self._cmds.put(("output", bool(on)))

    def assign(self, target: str, spec: dict[str, Any], effect: Effect) -> None:
        """Effekt live auf Ziel legen. Ziel: "*" | Geräte-ID | "group:<name>"."""
        self._cmds.put(("assign", (target, spec, effect)))

    def unassign(self, target: str) -> None:
        self._cmds.put(("unassign", target))

    def set_assignments(self, assignments: dict[str, tuple[dict, Effect]], fade_s: float = 0.0,
                        drive: str | None = None) -> None:
        """Alle Zuweisungen auf einmal ersetzen (z. B. Playlist, Raumlicht), optional mit Überblendung.
        drive: Pegel-Quelle (Band, Rolle oder volume), die das Tempo der Überblendung treibt."""
        self._cmds.put(("assign_all", (assignments, fade_s, drive)))

    def update_effect(self, effect_id: str, variants: "Effect | dict[str | None, Effect]") -> None:
        """Bibliotheks-Effekt oder eins seiner Presets wurde gespeichert: laufende Zuweisungen übernehmen
        ihn ohne Sprung. variants: {None: Effekt, Preset-ID: Effekt mit Preset}; fehlt ein Preset, gilt der Effekt."""
        if isinstance(variants, Effect):
            variants = {None: variants}
        self._cmds.put(("update_effect", (effect_id, variants)))

    def set_draft(self, target: str | None, effect: Effect | None) -> None:
        self._cmds.put(("draft", (target, effect)))

    def set_inspect(self, device_id: str | None) -> None:
        """Welches Gerät des Entwurfs seine Ebenen einzeln liefert (draft_info()["dl"])."""
        self._cmds.put(("inspect", device_id or None))

    def test_signal(self, pulse: str | None = None, section: str | None = None, set_section: bool = False) -> None:
        """Vorschau ohne Musik: einen Impuls (beat, bar, drop, kick_hit, snare_hit) auslösen und/oder
        einen Abschnitt festhalten (set_section=True, section=None hebt ihn auf). Nur für Entwürfe."""
        self._cmds.put(("test", (pulse, section, set_section)))

    def identify(self, device_id: str, seconds: float = 5.0) -> None:
        self._cmds.put(("identify", (device_id, float(seconds))))

    def set_flash(self, on: bool, level: float = 1.0) -> None:
        """Halten-Knopf: alles weiß (bis zur Helligkeitsgrenze, auch über Blackout und Master).
        level 0..1 dämpft (Anschlagstärke am Pad)."""
        self._cmds.put(("flash", (bool(on), float(level))))
        self._wake.set()

    def set_strobe(self, on: bool, effect_id: str | None = None, effect: Effect | None = None,
                   level: float = 1.0) -> None:
        """Halten-Knopf: Strobo-Effekt über allem. Beim ersten "an" mit Effekt. level 0..1 dämpft."""
        self._cmds.put(("strobe", (bool(on), effect_id, effect, float(level))))
        self._wake.set()

    def set_freeze(self, on: bool) -> None:
        """Aktuelles Effektbild einfrieren. Master, Blackout und Halten-Knöpfe wirken weiter."""
        self._cmds.put(("freeze", bool(on)))

    def toggle_freeze(self) -> None:
        self._cmds.put(("freeze_toggle", None))

    def set_group(self, group: str, on: bool) -> None:
        """Gruppe an/aus. Aus = alle Geräte der Gruppe dunkel (Gerät in mehreren Gruppen: aus gewinnt)."""
        self._cmds.put(("group", (group, bool(on))))

    def toggle_group(self, group: str) -> None:
        self._cmds.put(("group_toggle", group))

    def set_hold_groups(self, groups: list[str]) -> None:
        """Worauf Flash und Strobo wirken. Leere Liste = alle Geräte."""
        self._cmds.put(("hold_groups", {str(g) for g in groups}))

    def rename_group(self, old: str, new: str | None) -> None:
        """Gruppe umbenannt (new) oder gelöscht (None): Zuweisungen und Live-Zustand mitziehen."""
        self._cmds.put(("rename_group", (old, new)))

    def sync(self, timeout: float = 0.5) -> bool:
        """Warten, bis die Render-Schleife alle bisher geschickten Befehle übernommen hat."""
        if self._thread is None or not self._thread.is_alive():
            return False
        ev = threading.Event()
        self._cmds.put(("sync", ev))
        self._wake.set()
        return ev.wait(timeout)

    def runtime_state(self) -> dict[str, Any]:
        with self._snap_lock:
            return dict(self._snapshot.get("runtime", {}))

    def snapshot(self) -> dict[str, Any]:
        with self._snap_lock:
            return dict(self._snapshot)

    def preview(self) -> dict[str, bytes]:
        with self._snap_lock:
            return dict(self._preview)

    def draft_preview(self) -> dict[str, bytes] | None:
        with self._snap_lock:
            self._draft_pulled = True
            return None if self._draft_preview is None else dict(self._draft_preview)

    def draft_info(self) -> dict[str, Any] | None:
        """Werte des Entwurfs gerade jetzt (siehe CompiledEffect.info) plus Musik-Zustand „ctx“.
        ctx.trig: alle Impulse seit dem letzten Abholen."""
        with self._snap_lock:
            self._draft_pulled = True
            if self._draft_info is None:
                return None
            trig, self._draft_trig = self._draft_trig, set()
            info = dict(self._draft_info)
            info["ctx"] = {**info["ctx"], "trig": sorted(trig)}
            return info

    def draft_layers(self) -> list[bytes] | None:
        """Pro Ebene des Entwurfs ein Streifen mit STRIP_PIXELS Pixeln (RGB, 8 Bit), sonst None."""
        with self._snap_lock:
            self._draft_pulled = True
            return None if self._draft_layers is None else list(self._draft_layers)

    def start(self) -> None:
        precise_timing()
        sys.setswitchinterval(min(sys.getswitchinterval(), THREAD_SWITCH_S))
        self._update_snapshot()
        self._thread = threading.Thread(target=self._run, name="render", daemon=True)
        self._thread.start()
        self._sysload.start()

    def stop(self) -> None:
        self._stop.set()
        self._sysload.stop()
        if self._thread:
            self._thread.join(timeout=2)
        self._sender.close()

    # ---------- Render-Thread ----------

    def _run(self) -> None:
        """Fester Takt, aber mit zwei Ausnahmen, damit nichts auf den nächsten Takt warten muss:
        - Vorhergesagter Beat: Die Bilder davor werden leicht gestreckt, sodass eins genau auf dem
          Beat liegt (kein Extra-Bild, das WLED wegen der 15-ms-Sperre ohnehin zurückhalten würde).
        - Ereignis aus der Audio-Analyse (wake, z. B. Drop): sofort, sobald WLED wieder annimmt."""
        planned = time.perf_counter()     # Sollzeit des zuletzt gerechneten Bildes
        last = planned
        self._fps_window = planned
        while not self._stop.is_set():
            t0 = time.perf_counter()
            self._wake.clear()  # dieses Bild deckt alles ab, was bis jetzt angestoßen wurde
            try:
                self._process_commands()
                dt = min(t0 - last, 0.25)  # nach Hängern keine Riesensprünge
                last = t0
                c0 = time.thread_time()
                self._tick(dt)
                self._stats(t0, time.perf_counter(), (time.thread_time() - c0) * 1000.0, max(0.0, t0 - planned) * 1000.0)
            except Exception:  # Die Schleife darf nie sterben
                log.exception("Fehler in der Render-Schleife")
            period = max(1.0 / self._settings.fps, MIN_GAP)
            if planned + period - t0 < MIN_GAP / 2:
                planned = t0  # hinterher (Rechner hing): nicht nachholen, ab jetzt neu takten
            nxt = planned + period
            beat = self._beat_at()
            if beat is not None and t0 < beat <= planned + ALIGN_FRAMES * period:
                span = beat - planned
                n = max(1, min(round(span / period), int(span / MIN_GAP)))
                nxt = planned + span / n
            nxt = max(nxt, t0 + MIN_GAP)  # auch wenn dieses Bild etwas zu spät dran war
            planned = nxt
            # Grob warten (reagiert sofort auf wake), die letzten 2 ms genau schlafen: Event.wait ist
            # unter Windows nur auf ca. 1 ms genau und wacht manchmal sogar knapp zu früh auf.
            timeout = nxt - time.perf_counter() - FINE_WAIT
            if timeout > 0 and self._wake.wait(timeout):
                gap = t0 + MIN_GAP - time.perf_counter()
                if gap > 0:
                    time.sleep(gap)
                planned = time.perf_counter()
                continue
            rest = nxt - time.perf_counter()
            if rest > 0:
                time.sleep(rest)

    def _beat_at(self) -> float | None:
        """Zeitpunkt (perf_counter) des nächsten vorhergesagten Beats, Licht-Vorlauf schon eingerechnet."""
        if self._next_event is None:
            return None
        try:
            ev = self._next_event()
        except Exception:
            return None
        if ev is None or ev < 0:
            return None
        return time.perf_counter() + ev + 0.0005  # knapp danach, damit der Beat im Bild schon zählt

    def _rebuild_layout(self) -> None:
        self._rig = segments.build(self._devices, self._settings)
        self._units = self._rig.units
        self._unit_by_id = {d.id: d for d in self._units}
        self._layout = {}
        for d in self._units:
            _, u = local_layout(d, self._settings)
            self._layout[d.id] = (u, zlib.crc32(d.id.encode()) & 0xFFFF)
        self._groups = {}

    def _group(self, devs: list[Device]) -> tuple[Group, list[str]]:
        """Plätze für einen Effekt über diese Geräte und ihre IDs in derselben Reihenfolge."""
        key = tuple(d.id for d in devs)
        if key not in self._groups:
            chain = room_chain(devs, self._settings)
            self._groups[key] = (Group([
                Slot(*self._layout[d.id], kind=d.type or "", length=run_length(d, self._settings), reverse=rev)
                for d, rev in chain]), [d.id for d, _ in chain])
        return self._groups[key]

    def _expand(self, target: str) -> list[str]:
        """Zuweisungs-Schlüssel für ein Ziel: aufgeteilter Controller → seine Segmente."""
        if target == "*" or target.startswith("group:"):
            return [target]
        return self._rig.covers(target)

    def _expanded(self, assignments: dict[str, tuple[dict, Effect]],
                  previous: dict[str, Assignment]) -> dict[str, Assignment]:
        """Zuweisungen kompilieren. Ein Effekt auf einem aufgeteilten Controller gilt für jedes Segment,
        das in derselben Zuweisung keinen eigenen hat (geteiltes Objekt: wird einmal pro Bild weitergezählt)."""
        new: dict[str, Assignment] = {}
        for t, (spec, effect) in assignments.items():
            keys = self._expand(t)
            a = self._compile(spec, effect, previous.get(keys[0]))
            for k in keys:
                if k == t or k not in assignments:
                    new[k] = a
        return new

    def _regroup(self, old_owner: dict[str, str]) -> None:
        """Nach Geräteänderung: Effekte frisch aufgeteilter Controller auf die Segmente, Effekte
        entfernter Segmente zurück auf ihren (wieder ungeteilten) Controller."""
        for key in [k for k in self._assign if k in self._rig.parts]:
            a = self._assign.pop(key)
            for seg in self._rig.covers(key):
                self._assign.setdefault(seg, a)
        ids = {d.id for d in self._devices}
        for key in [k for k in self._assign if k in old_owner and k not in ids]:
            a = self._assign.pop(key)
            ctrl = old_owner[key]
            if ctrl in ids and ctrl not in self._rig.parts:
                self._assign.setdefault(ctrl, a)

    def _compile(self, spec: dict, effect: Effect, previous: Assignment | None) -> Assignment:
        prev = previous.compiled if previous and previous.effect_id == spec.get("effect") else None
        return Assignment(spec, CompiledEffect(effect, prev), spec.get("effect"))

    def _process_commands(self) -> None:
        while True:
            try:
                cmd, arg = self._cmds.get_nowait()
            except queue.Empty:
                return
            self._snapshot_due = True  # Zustand sofort sichtbar machen, nicht erst im nächsten Intervall
            if cmd == "config":
                old_owner = self._rig.owner
                self._settings, self._devices, self._psus = arg
                ids = {d.id for d in self._devices}
                self._limited_ratio = {k: v for k, v in self._limited_ratio.items() if k in ids}
                self._rebuild_layout()
                self._regroup(old_owner)
            elif cmd == "context":
                self._context = arg
            elif cmd == "master":
                self._master = arg
            elif cmd == "blackout":
                self._blackout = arg
            elif cmd == "blackout_toggle":
                self._blackout = not self._blackout
            elif cmd == "output":
                self._output = arg
            elif cmd == "assign":
                target, spec, effect = arg
                if target == "*":
                    self._assign.clear()
                elif target.startswith("group:"):
                    group = target[len("group:"):]
                    for d in self._units:
                        if group in d.groups:
                            self._assign.pop(d.id, None)
                keys = self._expand(target)
                a = self._compile(spec, effect, self._assign.get(keys[0]))
                for k in keys:
                    self._assign[k] = a
            elif cmd == "unassign":
                for k in self._expand(arg):
                    self._assign.pop(k, None)
            elif cmd == "assign_all":
                assignments, fade_s, drive = arg
                new = self._expanded(assignments, self._assign)
                if fade_s > 0:
                    self._fade_from, self._fade_t, self._fade_len = self._assign, 0.0, fade_s
                    self._fade_drive = drive
                self._assign = new
            elif cmd == "update_effect":
                effect_id, variants = arg
                rebuilt: dict[int, Assignment] = {}   # geteilte Zuweisungen (Segmente) bleiben geteilt
                for target, a in list(self._assign.items()):
                    if a.effect_id == effect_id:
                        if id(a) not in rebuilt:
                            effect = variants.get(a.spec.get("preset")) or variants[None]
                            rebuilt[id(a)] = Assignment(a.spec, CompiledEffect(effect, a.compiled), effect_id)
                        self._assign[target] = rebuilt[id(a)]
                if self._strobe is not None and self._strobe.effect_id == effect_id:
                    self._strobe = Assignment(self._strobe.spec, CompiledEffect(variants[None], self._strobe.compiled),
                                              effect_id)
            elif cmd == "draft":
                target, effect = arg
                if effect is None:
                    self._draft = None
                    self._test_section = None
                else:
                    prev = self._draft[1] if self._draft else None
                    self._draft = (target or "*", CompiledEffect(effect, prev))
                self._draft_pulled, self._draft_at = True, -1e9
            elif cmd == "inspect":
                self._inspect = arg
                self._draft_pulled, self._draft_at = True, -1e9
            elif cmd == "test":
                pulse, section, set_section = arg
                if pulse:
                    self._test_pulses.add(pulse)
                if set_section:
                    self._test_section, self._test_section_t = section, 0.0
            elif cmd == "identify":
                dev_id, seconds = arg
                self._identify[dev_id] = time.monotonic() + seconds
            elif cmd == "flash":
                on, level = arg
                if on and self._flash_until <= time.monotonic():
                    self._flash_level = min(1.0, max(0.0, level))   # Wiederholung beim Halten ändert die Stärke nicht
                self._flash_until = time.monotonic() + HOLD_TIMEOUT if on else 0.0
            elif cmd == "strobe":
                on, effect_id, effect, level = arg
                if effect is not None and (self._strobe is None or self._strobe.effect_id != effect_id):
                    self._strobe = Assignment({"effect": effect_id}, CompiledEffect(effect), effect_id)
                if on and self._strobe is not None:
                    if self._strobe_until <= time.monotonic():
                        self._strobe_level = min(1.0, max(0.0, level))
                        # Frisch gedrückt: Blitzfolge von vorn, damit der erste Blitz sofort kommt
                        self._strobe = Assignment(self._strobe.spec, CompiledEffect(self._strobe.compiled.effect),
                                                  self._strobe.effect_id)
                    self._strobe_until = time.monotonic() + HOLD_TIMEOUT
                else:
                    self._strobe_until = 0.0
            elif cmd == "freeze":
                self._frozen = arg
                self._freeze_frames = None
            elif cmd == "freeze_toggle":
                self._frozen = not self._frozen
                self._freeze_frames = None
            elif cmd == "group":
                group, on = arg
                (self._groups_off.discard if on else self._groups_off.add)(group)
            elif cmd == "group_toggle":
                (self._groups_off.discard if arg in self._groups_off else self._groups_off.add)(arg)
            elif cmd == "hold_groups":
                self._hold_groups = arg
            elif cmd == "rename_group":
                old, new = arg
                for sets in (self._groups_off, self._hold_groups):
                    if old in sets:
                        sets.discard(old)
                        if new:
                            sets.add(new)
                if new:
                    for assign in (self._assign, self._fade_from or {}):
                        if f"group:{old}" in assign:
                            a = assign.pop(f"group:{old}")
                            assign[f"group:{new}"] = a
            elif cmd == "sync":
                self._update_snapshot()
                arg.set()

    def _lookup(self, assign: dict[str, Assignment], d: Device) -> Assignment | None:
        if d.id in assign:
            return assign[d.id]
        ctrl = self._rig.owner.get(d.id)   # z. B. während einer Überblendung von vor dem Aufteilen
        if ctrl is not None and ctrl in assign:
            return assign[ctrl]
        for g in d.groups:
            if (a := assign.get(f"group:{g}")) is not None:
                return a
        return assign.get("*")

    def _render_device(self, a: Assignment | CompiledEffect | None, d: Device,
                       capture: list | None = None) -> np.ndarray:
        n = d.pixel_count
        compiled = a.compiled if isinstance(a, Assignment) else a
        if compiled is None:
            return np.zeros((n, 3), np.float32)
        u, seed = self._layout[d.id]
        try:
            f = np.asarray(compiled.render(u, seed) if capture is None else compiled.render(u, seed, capture),
                           dtype=np.float32)
            if f.shape != (n, 3):
                raise ValueError(f"Effekt lieferte Form {f.shape}, erwartet {(n, 3)}")
            self._render_errors.discard(d.id)
            return np.clip(f, 0.0, 1.0)
        except Exception:
            if d.id not in self._render_errors:
                log.exception("Effekt für %s fehlerhaft, sende Schwarz", d.id)
                self._render_errors.add(d.id)
            return np.zeros((n, 3), np.float32)

    def _render_effect(self, compiled: CompiledEffect, devs: list[Device],
                       inspect: str | None = None) -> tuple[dict[str, np.ndarray], list | None, dict | None]:
        """Ein Effekt auf allen seinen Geräten → (Bilder, Ebenen von Gerät inspect, dessen Stelle im Effekt)."""
        capture: list | None = None if inspect is None else []
        if compiled.effect.spread == "normal":
            return {d.id: self._render_device(compiled, d, capture if d.id == inspect else None)
                    for d in devs}, capture, None
        frames: dict[str, np.ndarray] = {}
        where = None
        # Ausgeschaltete Geräte zählen in der Reihenfolge nicht mit, zeigen in der Vorschau aber weiter etwas
        for part in ([d for d in devs if d.enabled], *([d] for d in devs if not d.enabled)):
            if not part:
                continue
            try:
                group, ids = self._group(part)
                at = ids.index(inspect) if inspect in ids else None
                fs, cap = compiled.render_on(group, at)
                for i, f in zip(ids, fs, strict=True):
                    n = self._unit_by_id[i].pixel_count
                    if f.shape != (n, 3):
                        raise ValueError(f"Effekt lieferte Form {f.shape}, erwartet {(n, 3)}")
                    frames[i] = np.clip(f, 0.0, 1.0)   # eigene Kopie, baugleiche Geräte teilen sich ein Bild
                    self._render_errors.discard(i)
                if at is not None:
                    capture, where = cap, {"dev": inspect, **compiled.where(group, at)}
            except Exception:
                for d in part:
                    if d.id not in self._render_errors:
                        log.exception("Effekt für %s fehlerhaft, sende Schwarz", d.id)
                        self._render_errors.add(d.id)
                    frames[d.id] = np.zeros((d.pixel_count, 3), np.float32)
        return frames, capture, where

    def _render_assigned(self, assign: dict[str, Assignment], devs: list[Device]) -> dict[str, np.ndarray]:
        """Bilder nach Zuweisung. Geräte mit derselben laufenden Zuweisung werden zusammen gerechnet."""
        parts: dict[int, tuple[Assignment | None, list[Device]]] = {}
        for d in devs:
            a = self._lookup(assign, d)
            parts.setdefault(id(a.compiled) if a else 0, (a, []))[1].append(d)
        frames: dict[str, np.ndarray] = {}
        for a, ds in parts.values():
            if a is None:
                frames.update({d.id: np.zeros((d.pixel_count, 3), np.float32) for d in ds})
            else:
                frames.update(self._render_effect(a.compiled, ds)[0])
        return frames

    def _finish(self, frames: dict[str, np.ndarray]) -> tuple[dict[str, bytes], dict[str, bytes], power.PowerReport]:
        """Gamma, Farbabgleich, Strombegrenzung. Liefert (zu senden, Vorschau, Bericht)."""
        devices = self._units
        gamma = self._settings.color.gamma
        for d in devices:
            f = frames[d.id]
            if gamma != 1.0:
                np.power(f, gamma, out=f)
            gain = device_color_gain(d, self._settings)
            if gain != (1.0, 1.0, 1.0):
                f *= np.array(gain, np.float32)
        report = power.apply_limits(frames, self._devices, self._psus, self._settings, self._rig.owner)
        out, preview = {}, {}
        for d in devices:
            lin = frames[d.id]
            # Abrunden statt runden: der tatsächliche Strom liegt nie über der Schätzung
            out[d.id] = (lin * 255.0).astype(np.uint8).tobytes()
            perc = lin if gamma == 1.0 else np.power(lin, 1.0 / gamma)
            preview[d.id] = (perc * 255.0 + 0.5).astype(np.uint8).tobytes()
        return out, preview, report

    def _test_context(self, ctx: ModContext, dt: float) -> ModContext:
        """Zustand für Entwürfe: echte Musik plus Test-Auslöser. Ein festgehaltener Abschnitt ersetzt den echten;
        im Build-up steigt der Build-up-Wert über 8 s an, wie bei echter Musik."""
        if not self._test_pulses and self._test_section is None:
            return ctx
        out = replace(ctx, triggers=ctx.triggers | frozenset(self._test_pulses))
        if self._test_section is not None:
            self._test_section_t += dt
            buildup = min(1.0, self._test_section_t / 8.0) if self._test_section == "buildup" else 0.0
            out = replace(out, section=self._test_section, buildup=buildup)
        return out

    def _tick(self, dt: float) -> None:
        devices = self._units
        ctx = self._context(dt)
        self._last_ctx = ctx

        now = time.monotonic()
        frozen = self._freeze_frames if self._frozen else None
        strobe = self._strobe if self._strobe is not None and now < self._strobe_until else None

        compiled: dict[int, CompiledEffect] = {}
        if frozen is None:
            compiled = {id(a.compiled): a.compiled for a in self._assign.values()}
            if self._fade_from:
                compiled.update({id(a.compiled): a.compiled for a in self._fade_from.values()})
        drafts: dict[int, CompiledEffect] = {}
        if self._draft:
            drafts[id(self._draft[1])] = self._draft[1]
        if strobe is not None:
            compiled[id(strobe.compiled)] = strobe.compiled
        for c in compiled.values():
            c.advance(dt, ctx)
        dctx = ctx
        if drafts:
            dctx = self._test_context(ctx, dt)
            for c in drafts.values():
                c.advance(dt, dctx)
        self._test_pulses.clear()

        held = {d.id: frozen[d.id].copy() for d in devices
                if d.id in frozen and len(frozen[d.id]) == d.pixel_count} if frozen is not None else {}
        todo = [d for d in devices if d.id not in held]
        frames = {**held, **self._render_assigned(self._assign, todo)}
        if self._fade_from is not None:
            old = self._render_assigned(self._fade_from, todo)
            k = min(1.0, self._fade_t / self._fade_len)
            for i, f in old.items():
                frames[i] = f * (1.0 - k) + frames[i] * k
        if self._fade_from is not None and frozen is None:
            self._fade_t += dt * fade_rate(ctx.levels.get(self._fade_drive, 0.0)) if self._fade_drive else dt
            if self._fade_t >= self._fade_len:
                self._fade_from = None
        if self._frozen and frozen is None:
            self._freeze_frames = {k: v.copy() for k, v in frames.items()}

        # Entwurf (Editor): wie live, aber ohne Master/Blackout und ohne Senden
        has_draft = self._draft is not None
        draft_due = not has_draft or (
            self._draft_pulled and now - self._draft_at >= 0.9 / max(1, self._settings.preview_fps))
        if has_draft and draft_due:
            self._draft_pulled, self._draft_at = False, now
        draft_frames = None
        draft_layers = None
        draft_info = None
        if self._draft:
            target, c = self._draft
            try:
                draft_info = c.info()
                draft_info["ctx"] = {
                    "lv": {k: round(float(v), 4) for k, v in dctx.levels.items()}, "sec": dctx.section,
                    "bu": round(float(dctx.buildup), 4), "beat": round(float(dctx.beat_pos), 4),
                    "bpm": round(float(dctx.bpm), 2), "fad": [round(float(f), 4) for f in dctx.faders],
                    "tm": round(time.monotonic(), 4)}
            except Exception:
                draft_info = None
        if self._draft and not draft_due:
            # Werte für die Grafiken sind billig und laufen jedes Bild mit, Ebenen-Anteile bleiben vom letzten Mal
            old = self._draft_info
            if draft_info is not None and old is not None:
                draft_info.update({k: old[k] for k in ("dl", "place") if k in old})
        elif self._draft:
            try:
                draft_layers = [(np.clip(x, 0.0, 1.0) ** (1 / 2.2) * 255).astype(np.uint8).tobytes()
                                for x in c.layer_strips(STRIP_U, STRIP_SEED)]
            except Exception:
                draft_layers = None
            hit = [d for d in devices if target == "*" or target == d.id or self._rig.owner.get(d.id) == target
                   or (target.startswith("group:") and target[6:] in d.groups)]
            ids = [d.id for d in hit]
            insp = self._inspect if self._inspect in ids else (ids[0] if ids else None)
            shown, capture, where = self._render_effect(c, hit, insp)
            draft_frames = {d.id: (shown[d.id] if d.id in shown else frames[d.id]) * device_max_brightness(d, self._settings)
                            for d in devices}
            if draft_info is not None and where is not None:
                draft_info["place"] = where
            if draft_info is not None and capture is not None and len(capture) == len(c.gens):
                draft_info["dl"] = device_layers(insp, capture, c.brightness)

        for d in devices:
            scale = self._master * device_max_brightness(d, self._settings)
            if scale < 1.0:
                frames[d.id] *= scale

        # Gruppen aus (Live-Ansicht)
        if self._groups_off:
            for d in devices:
                if self._groups_off.intersection(d.groups):
                    frames[d.id][:] = 0.0

        # Identifizieren: Gerät blinkt weiß (2 Hz), sichtbar auch bei Master 0
        if self._identify:
            now = time.monotonic()
            blink_on = (now * 2.0) % 1.0 < 0.5
            for dev_id, until in list(self._identify.items()):
                if now > until:
                    del self._identify[dev_id]
                    continue
                for uid in self._rig.covers(dev_id):   # aufgeteilter Controller: alle Segmente
                    if uid in frames:
                        frames[uid][:] = 0.6 if blink_on else 0.0

        if self._blackout:
            for f in frames.values():
                f[:] = 0.0

        # Live-Halten-Knöpfe: über allem, auch über Master und Blackout, aber nie über die Helligkeitsgrenze
        flash = now < self._flash_until
        if strobe is not None or flash:
            # nicht im Ziel: bleibt wie es ist
            held_devs = [d for d in devices if not self._hold_groups or self._hold_groups.intersection(d.groups)]
            shown = {} if flash else self._render_effect(strobe.compiled, held_devs)[0]
            for d in held_devs:
                cap = device_max_brightness(d, self._settings)
                if flash:
                    frames[d.id][:] = cap * self._flash_level
                else:
                    frames[d.id] = shown[d.id] * (cap * self._strobe_level)

        out, preview, report = self._finish(frames)
        if self._output:
            for c in self._rig.controllers:
                if not c.enabled or (addr := self._resolve(c)) is None:
                    continue
                parts = self._rig.parts.get(c.id)
                if parts is None:
                    self._sender.send(addr, out[c.id])
                    continue
                buf = bytearray(c.pixel_count * 3)   # LEDs ohne Segment bleiben dunkel
                for uid, start in parts:
                    if self._unit_by_id[uid].enabled:
                        b = out[uid]
                        buf[start * 3:start * 3 + len(b)] = b
                self._sender.send(addr, bytes(buf))

        draft_preview = self._finish(draft_frames)[1] if draft_frames is not None else None
        self._last_report = report
        with self._snap_lock:
            self._preview = preview
            if draft_due:
                self._draft_preview = draft_preview
                self._draft_layers = draft_layers
            self._draft_info = draft_info
            if self._draft is None:
                self._draft_trig.clear()
            else:   # Impulse dauern ein Bild: auch in Bildern ohne neuen Entwurf sammeln
                self._draft_trig.update(dctx.triggers)

    def _stats(self, t0: float, t1: float, cpu_ms: float = 0.0, late_ms: float = 0.0) -> None:
        self._tick_cpu_ms = self._tick_cpu_ms * 0.95 + cpu_ms * 0.05
        self._late_ms = self._late_ms * 0.95 + late_ms * 0.05
        self._frames += 1
        self._fps_count += 1
        if t0 - self._fps_window >= 1.0:
            self._fps = self._fps_count / (t0 - self._fps_window)
            self._fps_window = t0
            self._fps_count = 0
        ms = (t1 - t0) * 1000.0
        self._tick_ms = self._tick_ms * 0.95 + ms * 0.05
        self._tick_ms_max = max(self._tick_ms_max * 0.999, ms)
        # Anteil spürbar begrenzter Bilder, gleitend über ca. 10 s
        alpha = 1.0 / (self._settings.fps * 10)
        rep = self._last_report
        for dev_id, factor in rep.device_factor.items():
            r = self._limited_ratio.get(dev_id, 0.0)
            self._limited_ratio[dev_id] = r + alpha * ((1.0 if factor < NOTICEABLE else 0.0) - r)
        for psu_id, factor in rep.psu_factor.items():
            r = self._psu_limited_ratio.get(psu_id, 0.0)
            self._psu_limited_ratio[psu_id] = r + alpha * ((1.0 if factor < NOTICEABLE else 0.0) - r)
        if self._snapshot_due or self._frames % max(1, self._settings.fps // 5) == 0:
            self._snapshot_due = False
            self._update_snapshot()

    def _update_snapshot(self) -> None:
        rep = self._last_report
        warn = self._settings.power.warn_ratio
        ctx = self._last_ctx
        snap = {
            "fps": round(self._fps, 1),
            "fps_target": self._settings.fps,
            "tick_ms": round(self._tick_ms, 2),
            "tick_ms_max": round(self._tick_ms_max, 2),
            "tick_cpu_ms": round(self._tick_cpu_ms, 2),
            "late_ms": round(self._late_ms, 2),
            "sys": self._sysload.values(),
            "frames": self._frames,
            "send_errors": self._sender.errors,
            "fading": self._fade_from is not None,
            "live": {"flash": time.monotonic() < self._flash_until,
                     "strobe": self._strobe is not None and time.monotonic() < self._strobe_until,
                     "frozen": self._frozen, "groups_off": sorted(self._groups_off),
                     "hold_groups": sorted(self._hold_groups)},
            "draft": self._draft[0] if self._draft else None,
            "runtime": {
                "master": self._master,
                "blackout": self._blackout,
                "output": self._output,
                "groups_off": sorted(self._groups_off),
                "assignments": {k: a.spec for k, a in self._assign.items()},
            },
            "assignment_names": {k: a.name for k, a in self._assign.items()},
            "context": {"bpm": round(ctx.bpm, 1), "beat_pos": round(ctx.beat_pos, 3),
                        "levels": {k: round(v, 3) for k, v in ctx.levels.items()},
                        "buildup": round(ctx.buildup, 3), "faders": list(ctx.faders)},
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
