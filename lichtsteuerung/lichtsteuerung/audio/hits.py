"""Treffer-Erkennung: Kick und Snare als Impulse, dazu „Einsätze“ (Hi-Hats oder Vocal setzen ein).

Läuft im selben 256-Sample-Block wie die übrige Analyse (≈ 6 ms), Latenz ca. 10–20 ms.

Kick und Snare: je ein fester Frequenzbereich, unabhängig von den eingestellten Bändern. Ein Treffer
ist ein Pegelsprung in dB gegenüber einem kurzen Moment davor, der nahe an den lautesten Treffern der
letzten Sekunden liegt. Abgestimmt auf DnB/Neurofunk:
- Kick 60–200 Hz, geglättet über ca. 23 ms, weil tiefe Töne innerhalb eines Blocks stark schwanken.
  Der Bereich fängt den Anschlag der Kick (Tonhöhe fällt von oben) auch über einem lauten Reese-Bass.
- Snare 1–5 kHz ohne Glättung: Rauschanteil der Snare. Hi-Hats sind dort deutlich leiser und
  fallen durch die Nähe-zum-Spitzenwert-Prüfung raus.
Nach einem Treffer ist der Detektor 100 ms taub (schnellste DnB-Figuren liegen darüber).

Einsätze: Die Rollen-Pegel (Hi-Hats, Vocal) waren mindestens QUIET_S Sekunden leise und sind jetzt da.
"""

from __future__ import annotations

import math
from collections import deque

import numpy as np
from scipy.signal import butter, sosfilt_zi

from .filt import sosfilt_block

from ..models import HIT_SOURCES

HIT_LABELS = {"kick_hit": "Kick (Impuls)", "snare_hit": "Snare (Impuls)",
              "hihat_on": "Hi-Hats setzen ein (Impuls)", "vocal_on": "Vocal setzt ein (Impuls)"}

REFRACTORY_S = 0.1
PEAK_DECAY_DB_S = 1.0     # Spitzenwert sinkt so schnell: nach einem lauten Drop werden leisere Treffer
                          # erst nach ein paar Sekunden wieder gezählt (8 dB in 8 s)
GATE_DB = 8.0             # Treffer zählt nur, wenn er höchstens so weit unter dem Spitzenwert liegt
QUIET_LEVEL = 0.15        # Einsätze: Rolle gilt als leise darunter …
ON_LEVEL = 0.45           # … und als eingesetzt darüber
QUIET_S = 2.0             # so lange muss es vorher leise gewesen sein
RECENT_S = 4.0            # so weit zurück merken wir uns Treffer für die Anzeige

# (Bereich in Hz, Glättung in Blöcken, Vergleich mit dem Pegel so viele Blöcke davor, Sprung in dB bei Empfindlichkeit 0,5)
SPECS = {"kick_hit": ((60.0, 200.0), 4, 4, 2.5), "snare_hit": ((1000.0, 5000.0), 1, 3, 8.0)}


def jump_db(base: float, sensitivity: float) -> float:
    """Empfindlichkeit 0 … 1 → nötiger Sprung: 0,5 = Grundwert, 1 = halb so viel, 0 = 1,5-fach."""
    return base * (1.5 - min(1.0, max(0.0, sensitivity)))


class _Band:
    def __init__(self, sr: int, lo: float, hi: float, smooth: int, lag: int, base_jump: float):
        top = sr / 2 * 0.9
        self.sos = butter(2, [lo, min(hi, top)], "bandpass", fs=sr, output="sos")
        self.zi = sosfilt_zi(self.sos) * 0.0
        self.win: deque[float] = deque([1e-12] * smooth, maxlen=smooth)
        self.hist: deque[float] = deque([-120.0] * lag, maxlen=lag)
        self.base_jump = base_jump
        self.peak = -120.0
        self.last = -1e9
        self.flux = 0.0      # letzter Sprung in dB (Anzeige)
        self.db = -120.0

    def reset(self) -> None:
        self.zi = self.zi * 0.0
        self.win.extend([1e-12] * self.win.maxlen)
        self.hist.extend([-120.0] * self.hist.maxlen)
        self.peak = -120.0
        self.last = -1e9

    def feed(self, x: np.ndarray, t: float, dt: float, sensitivity: float, silent: bool) -> bool:
        y, self.zi = sosfilt_block(self.sos, x, self.zi)
        self.win.append(float(np.dot(y, y)) / len(y))
        e = 10.0 * math.log10(sum(self.win) / len(self.win) + 1e-12)
        self.flux = e - self.hist[0]
        self.hist.append(e)
        self.db = e
        self.peak = max(e, self.peak - PEAK_DECAY_DB_S * dt)
        if silent or t - self.last < REFRACTORY_S:
            return False
        if self.flux > jump_db(self.base_jump, sensitivity) and e > self.peak - GATE_DB:
            self.last = t
            return True
        return False


class HitDetector:
    """Zählt Treffer je Quelle. Die Render-Schleife vergleicht die Zähler und löst Impulse aus."""

    def __init__(self, sr: int):
        self.bands = {k: _Band(sr, lo, hi, smooth, lag, j) for k, ((lo, hi), smooth, lag, j) in SPECS.items()}
        self.counts = {k: 0 for k in HIT_SOURCES}
        self.last_t = {k: None for k in HIT_SOURCES}
        self.recent: deque[tuple[float, str]] = deque(maxlen=256)
        self._quiet_since: dict[str, float | None] = {"hihat": None, "vocal": None}
        self._armed = {"hihat": False, "vocal": False}

    def reset(self) -> None:
        for b in self.bands.values():
            b.reset()
        self._quiet_since = {k: None for k in self._quiet_since}
        self._armed = {k: False for k in self._armed}

    def _hit(self, name: str, t: float) -> None:
        self.counts[name] += 1
        self.last_t[name] = t
        self.recent.append((t, name))

    def process(self, x: np.ndarray, t: float, dt: float, levels: dict[str, float], silent: bool,
                kick_sens: float, snare_sens: float, roles_on: dict[str, bool]) -> None:
        sens = {"kick_hit": kick_sens, "snare_hit": snare_sens}
        for name, band in self.bands.items():
            if band.feed(x, t, dt, sens[name], silent):
                self._hit(name, t)
        for role in ("hihat", "vocal"):
            if not roles_on.get(role):
                self._quiet_since[role], self._armed[role] = None, False
                continue
            lvl = 0.0 if silent else levels.get(role, 0.0)
            if lvl < QUIET_LEVEL:
                if self._quiet_since[role] is None:
                    self._quiet_since[role] = t
                if t - self._quiet_since[role] >= QUIET_S:
                    self._armed[role] = True
            else:
                self._quiet_since[role] = None
                if lvl > ON_LEVEL and self._armed[role]:
                    self._armed[role] = False
                    self._hit(f"{role}_on", t)

    def status(self, now: float, kick_sens: float, snare_sens: float) -> dict:
        """Für die Anzeige: Zähler, Sekunden seit dem letzten Treffer, Treffer der letzten Sekunden,
        Ausschlag (Sprung im Verhältnis zur Schwelle, 1 = Treffer)."""
        sens = {"kick_hit": kick_sens, "snare_hit": snare_sens}
        return {
            "counts": dict(self.counts),
            "ago": {k: (None if v is None else round(max(0.0, now - v), 3)) for k, v in self.last_t.items()},
            "recent": [[round(now - t, 3), k] for t, k in self.recent if now - t <= RECENT_S],
            "meter": {k: round(max(0.0, b.flux) / jump_db(b.base_jump, sens[k]), 2) for k, b in self.bands.items()},
        }
