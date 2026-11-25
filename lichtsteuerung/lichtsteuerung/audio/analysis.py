"""Audio-Analyse in kleinen Blöcken (256 Samples ≈ 6 ms): Pegel je Band, Beat (aubio), Taktuhr,
Downbeat, Breakdown/Build-up/Drop. Live und Datei-Wiedergabe laufen durch exakt denselben Code.

Auf geringe Latenz ausgelegt: Die Pegel kommen aus Bandfiltern im Zeitbereich (kein FFT-Fenster,
das 20–50 ms verschmiert), jeder Block wird sofort ausgewertet. Steigt ein Pegel sprunghaft oder
kommt ein Drop, meldet der Analyzer das (on_event), damit die Render-Schleife sofort ein Bild rechnet.

Zeitbasis ist die Audio-Zeit: Sekunden seit Beginn des Stroms bzw. Position in der Datei.
"""

from __future__ import annotations

import math
import threading
from dataclasses import dataclass, field

from typing import Callable

import numpy as np
from scipy.signal import butter, sosfilt, sosfilt_zi

from ..models import AudioSettings
from .tempo import TempoTracker

try:  # aubio ist optional: ohne läuft alles außer der automatischen Beat-Erkennung
    import aubio
except ImportError:  # pragma: no cover - abhängig von der Installation
    aubio = None

HOP = 256
TEMPO_HOP = 512    # aubio intern: Beat-Erkennung ist nicht latenzkritisch (die Taktuhr rechnet voraus),
                   # und aubios Konfidenzwerte sind auf diese Blockgröße abgestimmt
BANDS = {"bass": (30.0, 150.0), "mid": (150.0, 2000.0), "high": (2000.0, 10000.0)}
TRANSIENT = 0.12   # Pegelsprung pro Block, ab dem die Render-Schleife sofort geweckt wird
SECTIONS = ("silence", "normal", "breakdown", "buildup", "drop")


@dataclass
class Event:
    t: float
    kind: str          # "breakdown", "buildup", "drop"


@dataclass
class Snapshot:
    levels: dict[str, float] = field(default_factory=lambda: {"bass": 0.0, "mid": 0.0, "high": 0.0, "volume": 0.0})
    level_db: float = -120.0
    clipping: bool = False
    section: str = "silence"
    buildup: float = 0.0
    drops: int = 0
    audio_t: float = 0.0


def _ema_coef(dt: float, tau: float) -> float:
    return 1.0 if tau <= 0 else 1.0 - math.exp(-dt / tau)


class Analyzer:
    def __init__(self, samplerate: int, settings: AudioSettings, tracker: TempoTracker | None = None,
                 on_event: Callable[[str], None] | None = None):
        self.sr = samplerate
        self.on_event = on_event
        self.s = settings
        self.dt = HOP / samplerate
        self.t = 0.0                      # Audio-Zeit am Ende des letzten Blocks
        self.tracker = tracker or TempoTracker(settings.default_bpm, settings.bpm_min, settings.bpm_max)
        self._lock = threading.Lock()
        nyq = samplerate / 2
        self._sos = {k: butter(2, [lo, min(hi, nyq * 0.9)], "bandpass", fs=samplerate, output="sos")
                     for k, (lo, hi) in BANDS.items()}
        self._zi = {k: sosfilt_zi(sos) * 0.0 for k, sos in self._sos.items()}
        self._peak = {k: 1e-9 for k in (*BANDS, "volume")}
        self._lvl = {k: 0.0 for k in (*BANDS, "volume")}
        self._tempo = aubio.tempo("default", 1024, TEMPO_HOP, samplerate) if aubio else None
        self._tempo_t0 = 0.0
        self._tempo_buf = np.zeros(0, np.float32)
        self._samples = 0
        # Abschnitts-Erkennung
        self._bass_fast = 0.0
        self._bass_slow = 0.0
        self._bass_ref = 0.0
        self._hm_slow = 0.0
        self._hm_start = 0.0
        self._section = "silence"
        self._section_t = 0.0
        self._low_since: float | None = None
        self._buildup = 0.0
        self._drops = 0
        self.events: list[Event] = []
        # Downbeat: Bass-Energie je Beat im Takt (0..3)
        self._beat_bins = np.zeros(4)
        self._beat_max = 0.0
        self._last_beat = None
        self._snap = Snapshot()

    @property
    def has_beat_detection(self) -> bool:
        return self._tempo is not None

    def reset_time(self, t: float) -> None:
        """Sprung in der Audio-Zeit (Spulen in einer Datei)."""
        with self._lock:
            self.t = t
            self._samples = int(t * self.sr)
            if aubio:
                self._tempo = aubio.tempo("default", 1024, TEMPO_HOP, self.sr)
                self._tempo_t0 = t
                self._tempo_buf = np.zeros(0, np.float32)
            self._zi = {k: z * 0.0 for k, z in self._zi.items()}
            self.tracker.reset_phase(t)
            self._low_since = None
            self._last_beat = None

    # ---------- Zustand sichern/wiederherstellen (Springen in Dateien) ----------

    def export_state(self) -> dict:
        """Alles, was die Analyse an Vorgeschichte braucht. Die Vorab-Analyse speichert das jede Sekunde."""
        with self._lock:
            return {
                "t": round(self.t, 3), "peak": {k: float(v) for k, v in self._peak.items()},
                "bass_fast": self._bass_fast, "bass_slow": self._bass_slow, "bass_ref": self._bass_ref,
                "hm_slow": self._hm_slow, "hm_start": self._hm_start, "section": self._section,
                "section_age": self.t - self._section_t,
                "low_age": None if self._low_since is None else self.t - self._low_since,
                "buildup": self._buildup, "bins": [float(x) for x in self._beat_bins],
                "bpm": self.tracker.bpm, "bar_offset": self.tracker.bar_offset,
            }

    def import_state(self, st: dict, t: float) -> None:
        """Zustand von Zeitpunkt st["t"] übernehmen und bei Audio-Zeit t weitermachen."""
        with self._lock:
            self._peak = dict(st["peak"])
            self._bass_fast, self._bass_slow = st["bass_fast"], st["bass_slow"]
            self._bass_ref, self._hm_slow, self._hm_start = st["bass_ref"], st["hm_slow"], st["hm_start"]
            self._section = st["section"]
            self._section_t = t - st["section_age"]
            self._low_since = None if st["low_age"] is None else t - st["low_age"]
            self._buildup = st["buildup"]
            self._beat_bins = np.array(st["bins"])
            self._snap = Snapshot(levels=dict(self._snap.levels), section=self._section,
                                  buildup=self._buildup, drops=self._drops, audio_t=t)

    def snapshot(self) -> Snapshot:
        with self._lock:
            return self._snap

    def process(self, block: np.ndarray, gain_db: float | None = None) -> None:
        """Ein Block Mono-Samples (float32, -1..1), normalerweise HOP lang."""
        n = len(block)
        if n == 0:
            return
        gain = 10 ** ((self.s.gain_db if gain_db is None else gain_db) / 20.0)
        x = (block * gain).astype(np.float32)
        with self._lock:
            self._process(x, n)

    def _process(self, x: np.ndarray, n: int) -> None:
        s = self.s
        dt = n / self.sr
        self.t += dt
        self._samples += n

        peak_abs = float(np.max(np.abs(x)))
        rms = float(np.sqrt(np.mean(x * x)))
        level_db = 20 * math.log10(max(rms, 1e-6))
        silent = level_db < s.noise_floor_db

        # Bandfilter im Zeitbereich: Energie genau dieses Blocks, ohne Analysefenster
        energy = {}
        for k, sos in self._sos.items():
            y, self._zi[k] = sosfilt(sos, x, zi=self._zi[k])
            energy[k] = float(np.mean(y * y))
        energy["volume"] = rms * rms
        before = dict(self._lvl)

        # Automatische Pegelanpassung: Spitzenwert je Band fällt langsam (ca. 20 s)
        decay = math.exp(-dt / 20.0)
        a_up = _ema_coef(dt, s.level_attack_ms / 1000.0)
        a_dn = _ema_coef(dt, s.level_release_ms / 1000.0)
        for k, e in energy.items():
            self._peak[k] = max(e, self._peak[k] * decay, 1e-9)
            target = 0.0 if silent else min(1.0, math.sqrt(e / self._peak[k]))
            cur = self._lvl[k]
            self._lvl[k] = cur + (target - cur) * (a_up if target > cur else a_dn)
        jump = max(self._lvl[k] - before[k] for k in ("bass", "mid", "high"))

        # Beat-Erkennung (aubio) → Taktuhr nachführen
        if self._tempo is not None:
            self._tempo_buf = np.concatenate([self._tempo_buf, x])
            is_beat = 0
            while len(self._tempo_buf) >= TEMPO_HOP:
                is_beat = max(is_beat, self._tempo(self._tempo_buf[:TEMPO_HOP])[0])
                self._tempo_buf = self._tempo_buf[TEMPO_HOP:]
            if is_beat and not silent:
                # get_last() zählt Samples seit dem Anlegen des aubio-Objekts
                beat_t = self._tempo_t0 + self._tempo.get_last() / self.sr
                self.tracker.on_beat(beat_t, float(self._tempo.get_confidence()),
                                     tempo_locked=self._section in ("breakdown", "buildup"))

        drops_before = self._drops
        self._sections(energy, dt, silent)
        self._downbeat(energy["bass"])
        if self.on_event is not None:
            if self._drops > drops_before:
                self.on_event("drop")
            elif jump > TRANSIENT:
                self.on_event("transient")

        self._snap = Snapshot(
            levels={k: round(v, 4) for k, v in self._lvl.items()},
            level_db=level_db, clipping=peak_abs > 0.99,
            section=self._section, buildup=self._buildup, drops=self._drops, audio_t=self.t,
        )

    def _sections(self, energy: dict[str, float], dt: float, silent: bool) -> None:
        s = self.s
        bass = energy["bass"]
        hm = energy["mid"] + energy["high"]
        self._bass_fast += (bass - self._bass_fast) * _ema_coef(dt, 0.03)
        self._bass_slow += (bass - self._bass_slow) * _ema_coef(dt, 1.5)
        self._hm_slow += (hm - self._hm_slow) * _ema_coef(dt, 1.0)

        if silent and self._bass_slow < 1e-9:
            self._set_section("silence")
            return
        # Bezugspegel: wie viel Bass "normal" ist. Nur außerhalb von Breakdowns lernen.
        if self._section in ("silence", "normal", "drop"):
            if self._bass_ref == 0.0:
                self._bass_ref = self._bass_slow
            else:
                self._bass_ref += (self._bass_slow - self._bass_ref) * _ema_coef(dt, 20.0)
                self._bass_ref = max(self._bass_ref, self._bass_slow * 0.8)
        ref = max(self._bass_ref, 1e-9)
        r_slow, r_fast = self._bass_slow / ref, self._bass_fast / ref

        if self._section == "silence":
            self._set_section("normal")
        if self._section in ("normal", "drop"):
            if self._section == "drop" and self.t - self._section_t > s.drop_hold_s:
                self._set_section("normal")
            if r_slow < s.breakdown_ratio:
                self._low_since = self._low_since if self._low_since is not None else self.t
                if self.t - self._low_since >= s.min_breakdown_s:
                    self._set_section("breakdown", at=self._low_since)
                    self._hm_start = max(self._hm_slow, 1e-9)
                    self._buildup = 0.0
            else:
                self._low_since = None
        elif self._section in ("breakdown", "buildup"):
            # Build-up: Mitten/Höhen steigen gegenüber dem Breakdown-Anfang (Snare-Rolls, Riser)
            rise = self._hm_slow / self._hm_start
            target = min(1.0, max(0.0, (rise - 1.2) / 2.0))
            self._buildup += (target - self._buildup) * _ema_coef(dt, 0.5)
            if self._section == "breakdown" and self._buildup > 0.25:
                self._set_section("buildup")
            if r_fast > s.drop_ratio:
                self._drops += 1
                self._buildup = 0.0
                self._low_since = None
                self._set_section("drop")

    def _set_section(self, name: str, at: float | None = None) -> None:
        if name != self._section:
            self._section = name
            self._section_t = self.t
            if name in ("breakdown", "buildup", "drop"):
                # Breakdown wird erst nach der Mindestdauer erkannt, das Ereignis zählt ab Beginn
                self.events.append(Event(self.t if at is None else at, name))
                del self.events[:-500]

    def _downbeat(self, bass: float) -> None:
        """Bass-Spitze rund um jeden Beat sammeln, je Position im Takt gemittelt.

        Der Beat mit dem stärksten Bass (Kick auf der Eins) gilt als Taktanfang.
        Im Breakdown und bei manuellem Tempo (Tap legt die Eins fest) wird nicht gelernt.
        """
        if self.tracker.manual or self._section in ("breakdown", "buildup", "silence"):
            self._last_beat = None
            return
        pos = self.tracker.position(self.t)
        nearest = round(pos)
        if self._last_beat is not None and nearest != self._last_beat:
            i = self._last_beat % 4
            self._beat_bins[i] += (self._beat_max - self._beat_bins[i]) * 0.15
            best = int(np.argmax(self._beat_bins))
            if self._beat_bins[best] > 1.15 * np.partition(self._beat_bins, -2)[-2]:
                self.tracker.bar_offset = best
            self._beat_max = 0.0
        if self._last_beat != nearest:
            self._beat_max = 0.0
        if abs(pos - nearest) < 0.3:
            self._beat_max = max(self._beat_max, bass)
        self._last_beat = nearest


def mono(block: np.ndarray) -> np.ndarray:
    return block.mean(axis=1).astype(np.float32) if block.ndim == 2 else block.astype(np.float32)

