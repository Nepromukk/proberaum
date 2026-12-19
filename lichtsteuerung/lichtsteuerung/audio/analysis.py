"""Audio-Analyse in kleinen Blöcken (256 Samples ≈ 6 ms): Pegel je Band, Beat (aubio), Taktuhr,
Downbeat, Breakdown/Build-up/Drop. Live und Datei-Wiedergabe laufen durch exakt denselben Code.

Auf geringe Latenz ausgelegt: Die Pegel kommen aus Bandfiltern im Zeitbereich (kein FFT-Fenster,
das 20–50 ms verschmiert), jeder Block wird sofort ausgewertet. Steigt ein Pegel sprunghaft oder
kommt ein Drop, meldet der Analyzer das (on_event), damit die Render-Schleife sofort ein Bild rechnet.

Zeitbasis ist die Audio-Zeit: Sekunden seit Beginn des Stroms bzw. Position in der Datei.

Zwei Pegelmodi (AudioSettings.level_mode):
- "auto": Jedes Band misst sich an seinem eigenen Spitzenwert, der über ca. 20 s absinkt. Ruhige
  Stellen, Build-up und Drop werden relativ zum gelernten „normalen“ Basspegel erkannt.
- "fixed": Feste Eingangspegel in dBFS. Pro Band ein Bereich (0 % bis 100 %), dazu feste Schwellen
  für ruhige Stelle, Build-up und Drop. Nichts passt sich an, gut für abgemischten Sound.

Die Frequenzbänder kommen aus den Einstellungen (AudioSettings.bands, 1–8 Stück). Ihre IDs sind
zugleich die Pegel-Quellen der Effekte. Welche Bänder als „Bass“ (ruhige Stelle, Drop, Taktanfang)
und welche für den Build-up zählen, legen section_bands und buildup_bands fest.
"""

from __future__ import annotations

import math
import threading
from collections import deque
from dataclasses import dataclass, field

from typing import Callable

import numpy as np
from scipy.signal import butter, sosfilt_zi

from .filt import sosfilt_block

from ..models import ROLE_SOURCES, AudioSettings
from ..timing import to_seconds
from .hits import HitDetector
from .tempo import TempoEstimator, TempoTracker

try:  # aubio ist optional: ohne läuft alles außer der automatischen Beat-Erkennung
    import aubio
except ImportError:  # pragma: no cover - abhängig von der Installation
    aubio = None

HOP = 256
SILENCE_S = 2.0    # so lange unter der Rauschgrenze = Stille (Song zu Ende), auch wenn der Eingang leise rauscht
TEMPO_HOP = 512    # aubio intern: Beat-Erkennung ist nicht latenzkritisch (die Taktuhr rechnet voraus),
                   # und aubios Konfidenzwerte sind auf diese Blockgröße abgestimmt
TRANSIENT = 0.12   # Pegelsprung pro Block, ab dem die Render-Schleife sofort geweckt wird
SECTIONS = ("silence", "normal", "breakdown", "buildup", "drop")
FLOOR_DB = -120.0
SPECTRUM_N = 4096        # Samples für die Spektrum-Anzeige
SPECTRUM_BINS = 48


@dataclass
class Event:
    t: float
    kind: str          # "breakdown", "buildup", "drop"


@dataclass
class Snapshot:
    levels: dict[str, float] = field(default_factory=lambda: {"bass": 0.0, "mid": 0.0, "high": 0.0, "volume": 0.0})
    # Pegel je Band in dBFS (Hüllkurve mit Anstieg/Abklingen), Grundlage für den festen Modus
    db: dict[str, float] = field(default_factory=lambda: {"bass": FLOOR_DB, "mid": FLOOR_DB, "high": FLOOR_DB, "volume": FLOOR_DB})
    # Messwerte der Abschnitts-Erkennung in dBFS: Bass Ø 1,5 s (ruhige Stelle), Bass kurz (Drop),
    # Mitten+Höhen Ø 1 s (Build-up)
    bass_slow_db: float = -120.0
    bass_fast_db: float = -120.0
    hm_db: float = -120.0
    # Nur Pegel „Automatisch“: Bass im Verhältnis zum gelernten üblichen Bass-Pegel (kurz und träge).
    # Dagegen stehen breakdown_ratio und drop_ratio. 0 = noch nichts gelernt oder Modus „Fest“
    ratio_fast: float = 0.0
    ratio_slow: float = 0.0
    level_db: float = -120.0
    clipping: bool = False
    section: str = "silence"
    buildup: float = 0.0
    drops: int = 0
    hits: dict[str, int] = field(default_factory=dict)   # Zähler je Treffer-Quelle (kick_hit …)
    audio_t: float = 0.0


def _ema_coef(dt: float, tau: float) -> float:
    return 1.0 if tau <= 0 else 1.0 - math.exp(-dt / tau)


class _Window:
    """Gleitender Mittelwert über die letzten window_s Sekunden (Rechteckfenster).

    Anders als ein exponentieller Mittelwert ist eine laute Stelle nach window_s Sekunden komplett
    draußen. „Ø der letzten 1,5 s unter -30 dB“ heißt damit genau das.
    """

    def __init__(self, window_s: float, block_s: float):
        self._buf: deque[float] = deque(maxlen=max(1, round(window_s / block_s)))
        self._sum = 0.0

    def add(self, x: float) -> None:
        if len(self._buf) == self._buf.maxlen:
            self._sum -= self._buf[0]
        self._buf.append(x)
        self._sum += x

    @property
    def mean(self) -> float:
        return max(0.0, self._sum / len(self._buf)) if self._buf else 0.0

    def fill(self, x: float) -> None:
        self._buf.clear()
        self._buf.extend([x] * self._buf.maxlen)
        self._sum = x * self._buf.maxlen


def _db(energy: float) -> float:
    """Mittlere Signalleistung → dBFS (wie der Eingangspegel: Sinus mit Vollaussteuerung ≈ -3 dB)."""
    return max(FLOOR_DB, 10.0 * math.log10(max(energy, 1e-12)))


class Analyzer:
    def __init__(self, samplerate: int, settings: AudioSettings, tracker: TempoTracker | None = None,
                 on_event: Callable[[str], None] | None = None):
        self.sr = samplerate
        self.on_event = on_event
        self.dt = HOP / samplerate
        self.t = 0.0                      # Audio-Zeit am Ende des letzten Blocks
        self.tracker = tracker or TempoTracker(settings.default_bpm, settings.bpm_min, settings.bpm_max)
        self._lock = threading.Lock()
        self._band_specs: tuple = ()
        self._sos: dict[str, np.ndarray] = {}
        self._zi: dict[str, np.ndarray] = {}
        self._peak: dict[str, float] = {}
        self._lvl: dict[str, float] = {}
        self._env_db: dict[str, float] = {}
        self._beat_hp: float | None = None
        self._beat_sos: np.ndarray | None = None
        self._beat_zi: np.ndarray | None = None
        self.s = settings
        self._tempo = aubio.tempo("default", 1024, TEMPO_HOP, samplerate) if aubio else None
        # Eigene Tempo-Erkennung: Einsatz-Kurve aus vier festen Frequenzbereichen
        self._est = TempoEstimator(samplerate / HOP)
        self._silent_since: float | None = None
        self.tempo_outside: float | None = None   # Tempo liegt wohl außerhalb von BPM min/max
        self._outside_hits = self._outside_miss = 0
        self._outside_last = 0.0
        nyq = samplerate / 2
        self._onset_sos = [butter(2, [lo, min(hi, nyq * 0.9)], "bandpass", fs=samplerate, output="sos")
                           for lo, hi in ((30, 150), (150, 1000), (1000, 4000), (4000, 12000)) if lo < nyq * 0.8]
        self._onset_zi = [sosfilt_zi(s) * 0.0 for s in self._onset_sos]
        # Letzte Blöcke für die Spektrum-Anzeige (nur Anzeige, rechnet erst beim Abholen)
        self._recent: deque = deque(maxlen=SPECTRUM_N // HOP)
        self._onset_prev: np.ndarray | None = None
        self._tempo_t0 = 0.0
        self._tempo_buf = np.zeros(0, np.float32)
        self._samples = 0
        # Abschnitts-Erkennung
        self._bass_fast = 0.0
        self._bass_slow = 0.0
        self._bass_ref = 0.0
        self._hm_slow = 0.0
        self._hm_start = 0.0
        self._bass_win = _Window(1.5, self.dt)   # fester Modus: ruhige Stelle
        self._hm_win = _Window(1.0, self.dt)     # fester Modus: Build-up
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
        self.hits = HitDetector(samplerate)
        self._snap = Snapshot()

    @property
    def s(self) -> AudioSettings:
        return self._s

    @s.setter
    def s(self, settings: AudioSettings) -> None:
        """Neue Einstellungen übernehmen. Haben sich die Bänder geändert, werden die Filter neu gebaut."""
        with self._lock:
            self._s = settings
            self._build_bands()
            self._build_beat_filter()
            self.tracker.MIN_CONFIDENCE = settings.beat_min_confidence
            self.tracker.MIN_TEMPO_CONFIDENCE = settings.tempo_min_confidence

    def _build_beat_filter(self) -> None:
        hp = self._s.beat_hp_hz
        if hp == self._beat_hp:
            return
        self._beat_hp = hp
        if hp <= 0:
            self._beat_sos = self._beat_zi = None
            return
        self._beat_sos = butter(2, min(hp, self.sr / 2 * 0.8), "highpass", fs=self.sr, output="sos")
        self._beat_zi = sosfilt_zi(self._beat_sos) * 0.0

    def _build_bands(self) -> None:
        specs = tuple((b.id, b.lo_hz, b.hi_hz) for b in self._s.bands)
        if specs == self._band_specs:
            return
        old = dict(zip((x[0] for x in self._band_specs), self._band_specs))
        top = self.sr / 2 * 0.9
        sos, zi = {}, {}
        for bid, lo, hi in specs:
            if old.get(bid) == (bid, lo, hi):   # unverändert: Filter samt Zustand behalten
                sos[bid], zi[bid] = self._sos[bid], self._zi[bid]
                continue
            if hi >= top:                       # reicht bis ans Ende: Hochpass
                sos[bid] = butter(2, min(lo, top * 0.9), "highpass", fs=self.sr, output="sos")
            else:
                sos[bid] = butter(2, [lo, hi], "bandpass", fs=self.sr, output="sos")
            zi[bid] = sosfilt_zi(sos[bid]) * 0.0
        self._sos, self._zi, self._band_specs = sos, zi, specs
        keys = (*sos, "volume")
        self._peak = {k: self._peak.get(k, 1e-9) for k in keys}
        self._lvl = {k: self._lvl.get(k, 0.0) for k in keys}
        self._env_db = {k: self._env_db.get(k, FLOOR_DB) for k in keys}

    @property
    def has_beat_detection(self) -> bool:
        return True    # eigene Tempo-Erkennung, aubio ist nur noch Zusatz für die Phase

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
            if self._beat_zi is not None:
                self._beat_zi = self._beat_zi * 0.0
            self.tracker.reset_phase(t)
            self._est.reset()
            self._onset_zi = [z * 0.0 for z in self._onset_zi]
            self._onset_prev = None
            self._low_since = None
            self._last_beat = None
            self.hits.reset()

    # ---------- Zustand sichern/wiederherstellen (Springen in Dateien) ----------

    def export_state(self) -> dict:
        """Alles, was die Analyse an Vorgeschichte braucht. Die Vorab-Analyse speichert das jede Sekunde."""
        with self._lock:
            return {
                "t": round(self.t, 3), "peak": {k: float(v) for k, v in self._peak.items()},
                "bass_fast": self._bass_fast, "bass_slow": self._bass_slow, "bass_ref": self._bass_ref,
                "hm_slow": self._hm_slow, "hm_start": self._hm_start, "section": self._section,
                "bass_win": self._bass_win.mean, "hm_win": self._hm_win.mean,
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
            self._bass_win.fill(st.get("bass_win", self._bass_slow))
            self._hm_win.fill(st.get("hm_win", self._hm_slow))
            self._section = st["section"]
            self._section_t = t - st["section_age"]
            self._low_since = None if st["low_age"] is None else t - st["low_age"]
            self._buildup = st["buildup"]
            self._beat_bins = np.array(st["bins"])
            self._snap = Snapshot(levels=dict(self._snap.levels), section=self._section,
                                  buildup=self._buildup, drops=self._drops, hits=dict(self.hits.counts), audio_t=t)

    def spectrum(self, bins: int = SPECTRUM_BINS) -> list[float]:
        """Spektrum der letzten ca. 85 ms in dBFS, log-verteilt von 20 Hz bis 20 kHz (für die Band-Anzeige)."""
        with self._lock:
            blocks = list(self._recent)
        if not blocks:
            return []
        x = np.concatenate(blocks)[-SPECTRUM_N:]
        if len(x) < 256:
            return []
        w = np.hanning(len(x))
        mag = np.abs(np.fft.rfft(x * w)) * 2 / np.sum(w)
        freqs = np.fft.rfftfreq(len(x), 1 / self.sr)
        edges = np.geomspace(20, min(20000, self.sr / 2), bins + 1)
        out = []
        for lo, hi in zip(edges[:-1], edges[1:]):
            sel = mag[(freqs >= lo) & (freqs < hi)]
            if not len(sel):   # unten schmaler als ein FFT-Schritt: nächster Wert
                sel = mag[[min(len(mag) - 1, int(round((lo + hi) / 2 / (freqs[1] or 1))))]]
            out.append(round(max(-100.0, 20 * math.log10(float(sel.max()) + 1e-9)), 1))
        return out

    def hit_status(self) -> dict:
        """Treffer für die Anzeige (Zähler, wie lange her, letzte Sekunden, Ausschlag)."""
        with self._lock:
            return self.hits.status(self.t, self._s.kick_sensitivity, self._s.snare_sensitivity)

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
            self._recent.append(x)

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
            y, self._zi[k] = sosfilt_block(sos, x, self._zi[k])
            energy[k] = float(np.dot(y, y)) / len(y)
        energy["volume"] = rms * rms
        before = dict(self._lvl)

        decay = math.exp(-dt / 20.0)
        a_up = _ema_coef(dt, s.level_attack_ms / 1000.0)
        a_dn = _ema_coef(dt, s.level_release_ms / 1000.0)
        fixed = s.level_mode == "fixed"
        ranges = {b.id: b for b in s.bands}
        ranges["volume"] = s.volume_range
        for k, e in energy.items():
            # Hüllkurve in dBFS (Anzeige und fester Modus), mit denselben Anstiegs-/Abklingzeiten
            e_db = _db(e)
            env = self._env_db[k]
            env += (e_db - env) * (a_up if e_db > env else a_dn)
            self._env_db[k] = env
            # Spitzenwert läuft immer mit, damit ein Wechsel zurück auf "auto" sofort passt
            self._peak[k] = max(e, self._peak[k] * decay, 1e-9)
            if fixed:
                # Fest: Bereich in dBFS linear auf 0–1, die Hüllkurve ist schon geglättet
                r = ranges[k]
                self._lvl[k] = 0.0 if silent else min(1.0, max(0.0, (env - r.lo_db) / (r.hi_db - r.lo_db)))
            else:
                # Automatisch: Spitzenwert je Band fällt langsam (ca. 20 s)
                target = 0.0 if silent else min(1.0, math.sqrt(e / self._peak[k]))
                cur = self._lvl[k]
                self._lvl[k] = cur + (target - cur) * (a_up if target > cur else a_dn)
        # Rollen (Synth, Vocal, Hi-Hats): lautestes der angehakten Bänder
        for role in ROLE_SOURCES:
            self._lvl[role] = max((self._lvl[k] for k in getattr(s, f"{role}_bands") if k in self._sos), default=0.0)
        jump = max(self._lvl[k] - before.get(k, 0.0) for k in self._sos)

        # Treffer (Kick, Snare) und Einsätze (Hi-Hats, Vocal)
        hits_before = sum(self.hits.counts.values())
        self.hits.process(x, self.t, dt, self._lvl, silent, s.kick_sensitivity, s.snare_sensitivity,
                          {r: bool(getattr(s, f"{r}_bands")) for r in ("hihat", "vocal")})

        # Tempo-Erkennung (eigene) → Taktuhr nachführen
        self._onset(x, silent)

        # Beat-Erkennung (aubio, falls installiert) → Phase nachführen
        if self._tempo is not None:
            xb = x
            if self._beat_sos is not None:
                xb, self._beat_zi = sosfilt_block(self._beat_sos, x, self._beat_zi)
                xb = xb.astype(np.float32)
            self._tempo_buf = np.concatenate([self._tempo_buf, xb])
            is_beat = 0
            while len(self._tempo_buf) >= TEMPO_HOP:
                is_beat = max(is_beat, self._tempo(self._tempo_buf[:TEMPO_HOP])[0])
                self._tempo_buf = self._tempo_buf[TEMPO_HOP:]
            if is_beat and not silent:
                # get_last() zählt Samples seit dem Anlegen des aubio-Objekts
                beat_t = self._tempo_t0 + self._tempo.get_last() / self.sr
                self.tracker.on_beat(beat_t, float(self._tempo.get_confidence()),
                                     tempo_locked=self._section in ("breakdown", "buildup", "quiet"))

        drops_before = self._drops
        bass = sum(energy.get(k, 0.0) for k in s.section_bands)
        hm = sum(energy.get(k, 0.0) for k in s.buildup_bands)
        self._sections(bass, hm, dt, silent)
        self._downbeat(bass)
        if self.on_event is not None:
            if self._drops > drops_before:
                self.on_event("drop")
            elif jump > TRANSIENT or sum(self.hits.counts.values()) > hits_before:
                self.on_event("transient")

        self._snap = Snapshot(
            levels={k: round(v, 4) for k, v in self._lvl.items()},
            db={k: round(v, 1) for k, v in self._env_db.items()},
            bass_slow_db=round(_db(self._bass_win.mean), 1), bass_fast_db=round(_db(self._bass_fast), 1),
            hm_db=round(_db(self._hm_win.mean), 1),
            ratio_fast=round(self._bass_fast / self._bass_ref, 3) if self._bass_ref > 0 and s.level_mode == "auto" else 0.0,
            ratio_slow=round(self._bass_slow / self._bass_ref, 3) if self._bass_ref > 0 and s.level_mode == "auto" else 0.0,
            level_db=level_db, clipping=peak_abs > 0.99,
            section=self._section, buildup=self._buildup, drops=self._drops, hits=dict(self.hits.counts),
            audio_t=self.t,
        )

    def _onset(self, x: np.ndarray, silent: bool) -> None:
        """Einsatz-Wert dieses Blocks: positive Pegel-Sprünge (dB) je Bereich, summiert."""
        e = np.empty(len(self._onset_sos))
        for k, sos in enumerate(self._onset_sos):
            y, self._onset_zi[k] = sosfilt_block(sos, x, self._onset_zi[k])
            e[k] = 10.0 * math.log10(float(np.dot(y, y)) / len(y) + 1e-10)
        prev, self._onset_prev = self._onset_prev, e
        onset = 0.0 if prev is None or silent else float(np.maximum(0.0, e - prev).sum())
        if self._est.feed(onset):
            s, tr = self.s, self.tracker
            r = self._est.estimate(s.bpm_min, s.bpm_max, tr.bpm, s.default_bpm)
            out = self._est.outside_bpm if r is not None else None
            # Hinweis erst nach 3 Schätzungen hintereinander (1,5 s), weg nach 10 ohne (5 s)
            if out:
                self._outside_hits, self._outside_miss, self._outside_last = self._outside_hits + 1, 0, out
            else:
                self._outside_miss += 1
                if self._outside_miss >= 10 or self._outside_hits < 3:
                    self._outside_hits = 0
            self.tempo_outside = self._outside_last if self._outside_hits >= 3 else None
            if r is not None:
                bpm, conf, age = r
                tr.on_tempo(bpm, conf, self.t - age, self.t, tempo_locked=self._section in ("breakdown", "buildup", "quiet"))

    def _sections(self, bass: float, hm: float, dt: float, silent: bool) -> None:
        """bass: Energie der Bänder für ruhige Stelle/Drop, hm: der Build-up-Bänder."""
        s = self.s
        self._bass_fast += (bass - self._bass_fast) * _ema_coef(dt, 0.03)
        self._bass_slow += (bass - self._bass_slow) * _ema_coef(dt, 1.5)
        self._hm_slow += (hm - self._hm_slow) * _ema_coef(dt, 1.0)
        self._bass_win.add(bass)
        self._hm_win.add(hm)

        # Stille: Bass praktisch weg, oder der Eingang liegt seit SILENCE_S unter der Rauschgrenze.
        # Früher galt nur die erste Bedingung (-90 dB), die Rauschen am Eingang (z. B. Mithören) nie
        # unterschritt: Nach dem Song-Ende blieb dann der letzte Abschnitt (etwa Build-up) stehen.
        self._silent_since = (self._silent_since if self._silent_since is not None else self.t) if silent else None
        if silent and (self._bass_slow < 1e-9 or self.t - self._silent_since >= SILENCE_S):
            self._set_section("silence")
            return
        if s.section_model == "dnb":
            self._sections_dnb(dt)
            return
        if s.level_mode == "fixed":
            self._sections_fixed(dt)
            return
        self._learn_bass_ref(dt)
        ref = max(self._bass_ref, 1e-9)
        r_slow, r_fast = self._bass_slow / ref, self._bass_fast / ref

        if self._section == "silence":
            self._set_section("normal")
        if self._section in ("normal", "drop"):
            if self._section == "drop" and self.t - self._section_t > self._len(s.drop_hold_s, s.drop_hold_unit):
                self._set_section("normal")
            if (r_fast if s.breakdown_measure == "short" else r_slow) < s.breakdown_ratio:
                self._low_since = self._low_since if self._low_since is not None else self.t
                if self.t - self._low_since >= self._len(s.min_breakdown_s, s.min_breakdown_unit):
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

    def _learn_bass_ref(self, dt: float) -> None:
        """Automatischer Modus: Bezugspegel, wie viel Bass üblich ist. Nur außerhalb ruhiger Abschnitte lernen."""
        if self._section in ("silence", "normal", "drop"):
            if self._bass_ref == 0.0:
                self._bass_ref = self._bass_slow
            else:
                self._bass_ref += (self._bass_slow - self._bass_ref) * _ema_coef(dt, 20.0)
                self._bass_ref = max(self._bass_ref, self._bass_slow * 0.8)

    def _sections_dnb(self, dt: float) -> None:
        """DnB: immer einer von vier Abschnitten, kein „Normal“ (Jan, 12.12.2026).

        Drop = Bass (Sub) da. Breakdown = Bass fehlt die Mindestdauer lang, Drums laufen noch.
        Ruhige Phase = zusätzlich keine Kick und keine Snare mehr (quiet_phase_s lang).
        Build-up = aus Breakdown oder ruhiger Phase heraus steigen die Build-up-Bänder.
        Der Bass zurück über der Drop-Schwelle = wieder Drop."""
        s = self.s
        if s.level_mode == "fixed":
            fast_db = _db(self._bass_fast)
            low = (fast_db if s.breakdown_measure == "short" else _db(self._bass_win.mean)) < s.quiet_db
            back = fast_db > s.drop_db
        else:
            self._learn_bass_ref(dt)
            ref = max(self._bass_ref, 1e-9)
            r_fast = self._bass_fast / ref
            low = (r_fast if s.breakdown_measure == "short" else self._bass_slow / ref) < s.breakdown_ratio
            back = r_fast > s.drop_ratio
        drums = [t for t in (self.hits.last_t.get("kick_hit"), self.hits.last_t.get("snare_hit")) if t is not None]
        no_drums = self.t - max(drums) if drums else math.inf
        quiet_len = self._len(s.quiet_phase_s, s.quiet_phase_unit)

        if self._section == "silence":
            # Nach Stille gleich einordnen, nicht erst über einen Drop
            self._low_since = None
            if not low:
                self._section, self._section_t = "drop", self.t
            else:
                self._enter_calm("quiet" if no_drums >= quiet_len else "breakdown")
            return
        if self._section == "drop":
            if low:
                self._low_since = self._low_since if self._low_since is not None else self.t
                if self.t - self._low_since >= self._len(s.min_breakdown_s, s.min_breakdown_unit):
                    self._enter_calm("breakdown", at=self._low_since)
            else:
                self._low_since = None
            return
        # breakdown, quiet, buildup
        if back:
            self._drops += 1
            self._buildup = 0.0
            self._low_since = None
            self._set_section("drop")
            return
        self._buildup_step(dt)
        # Jan: Build-up nur, solange mindestens 1 Kick pro Takt kommt. Sonst zurück auf Breakdown,
        # ohne Drums danach ruhige Phase. Der Drop (oben) hat immer Vorrang.
        last_kick = self.hits.last_t.get("kick_hit")
        kick_in_bar = last_kick is not None and self.t - last_kick < self._len(1, "bars")
        if self._section == "buildup" and not kick_in_bar:
            self._set_section("breakdown")
        elif self._section != "buildup" and self._buildup > 0.25 and kick_in_bar:
            self._set_section("buildup")
        elif self._section == "breakdown" and no_drums >= quiet_len:
            self._set_section("quiet")
        elif self._section == "quiet":
            # Zurück zum Breakdown erst, wenn die Drums wirklich wieder laufen (2 Schläge in der Zeitspanne),
            # nicht bei einem einzelnen Fill: sonst springt es zwischen ruhiger Phase und Breakdown hin und her
            recent = sum(1 for t, k in self.hits.recent if k in ("kick_hit", "snare_hit") and self.t - t < quiet_len)
            if recent >= 2:
                self._set_section("breakdown")

    def _enter_calm(self, name: str, at: float | None = None) -> None:
        self._set_section(name, at=at)
        self._hm_start = max(self._hm_slow, 1e-9)
        self._buildup = 0.0

    def _buildup_step(self, dt: float) -> None:
        """Build-up-Wert nachführen: fest = Build-up-Bänder über der Schwelle, automatisch = Anstieg seit Beginn."""
        s = self.s
        rise = self._hm_slow / max(self._hm_start, 1e-9)
        target = min(1.0, max(0.0, (rise - 1.2) / 2.0))
        if s.level_mode == "fixed":
            # Fest: Build-up-Bänder über der Schwelle UND gestiegen seit Beginn des Breakdowns. Nur die Schwelle
            # reicht bei Neurofunk nicht, dort sind die Mitten im Breakdown oft schon lauter als jede feste Grenze.
            target = min(target, max(0.0, (_db(self._hm_win.mean) - s.buildup_db + 2.0) / 8.0))
        self._buildup += (target - self._buildup) * _ema_coef(dt, 0.5)

    def _len(self, value: float, unit: str) -> float:
        """Dauer in Sekunden; in Beats/Takten mit dem aktuellen Tempo der Taktuhr."""
        return to_seconds(value, unit, self.tracker.bpm)

    def _sections_fixed(self, dt: float) -> None:
        """Abschnitte mit festen Schwellen in dBFS, ohne gelernten Bezugspegel."""
        s = self.s
        slow_db, fast_db, hm_db = _db(self._bass_win.mean), _db(self._bass_fast), _db(self._hm_win.mean)
        if self._section == "silence":
            self._set_section("normal")
        if self._section in ("normal", "drop"):
            if self._section == "drop" and self.t - self._section_t > self._len(s.drop_hold_s, s.drop_hold_unit):
                self._set_section("normal")
            if (fast_db if s.breakdown_measure == "short" else slow_db) < s.quiet_db:
                self._low_since = self._low_since if self._low_since is not None else self.t
                if self.t - self._low_since >= self._len(s.min_breakdown_s, s.min_breakdown_unit):
                    self._set_section("breakdown", at=self._low_since)
                    self._buildup = 0.0
            else:
                self._low_since = None
        elif self._section in ("breakdown", "buildup"):
            # Build-up: Mitten+Höhen über der Schwelle (Snare-Rolls, Riser). 25 % genau an der Schwelle,
            # voll bei 6 dB darüber
            target = min(1.0, max(0.0, (hm_db - s.buildup_db + 2.0) / 8.0))
            self._buildup += (target - self._buildup) * _ema_coef(dt, 0.5)
            if self._section == "breakdown" and self._buildup > 0.25:
                self._set_section("buildup")
            if fast_db > s.drop_db:
                self._drops += 1
                self._buildup = 0.0
                self._low_since = None
                self._set_section("drop")

    def _set_section(self, name: str, at: float | None = None) -> None:
        if name != self._section:
            self._section = name
            self._section_t = self.t
            if name in ("breakdown", "buildup", "drop", "quiet"):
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

