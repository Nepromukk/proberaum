"""Taktuhr: fortlaufende Beat-Position, nachgeführt von der Tempo-Erkennung oder per Tap-Tempo.

Das Tempo schätzt TempoEstimator selbst (ohne aubio): aus dem Anstieg der Lautstärke in vier
Frequenzbereichen entsteht eine Einsatz-Kurve, deren Autokorrelation über die letzten 8 Sekunden
die Beat-Länge zeigt. Das ist nach 4–6 Sekunden Musik eingerastet, auch unter Dauer-Bass.
aubio (falls installiert) zieht nur noch die Phase nach.

Die Uhr läuft in Audio-Zeit (Sekunden des Audiostroms bzw. der Datei). Takt-Effekte lesen
die Position und lösen bei jedem ganzen Beat aus. Weil die Uhr Beats vorhersagt, statt nur
auf erkannte Schläge zu reagieren, laufen Effekte gleichmäßig weiter, auch in Breakdowns
ohne Kick, und die Verzögerung bis zum Licht lässt sich ausgleichen.
"""

from __future__ import annotations

import functools
import math
import statistics
import threading

import numpy as np


def fold_bpm(bpm: float, lo: float, hi: float) -> float:
    """Halbes/doppeltes Tempo in den erlaubten Bereich falten (aubio erkennt DnB gern als ~87 BPM)."""
    if bpm <= 0:
        return bpm
    while bpm < lo:
        bpm *= 2
    while bpm > hi:
        bpm /= 2
    return bpm


def _locked(fn):
    @functools.wraps(fn)
    def wrapper(self, *a, **kw):
        with self._lock:
            return fn(self, *a, **kw)
    return wrapper


class TempoEstimator:
    """Tempo und Beat-Phase aus der Einsatz-Kurve (Onsets) der letzten WINDOW Sekunden.

    feed() bekommt pro Analyse-Block einen Einsatz-Wert (Summe der positiven Pegel-Sprünge in dB über
    mehrere Bänder). Alle STEP Sekunden liefert estimate() (bpm, Sicherheit, Zeit des letzten Beats).
    """

    WINDOW = 8.0
    MIN_FILL = 4.0
    STEP = 0.5
    SWITCH = 0.8          # Neues Tempo nur, wenn das bisherige unter 80 % der Wertung des besten fällt
    OUTSIDE = 1.15        # Tempo knapp außerhalb von BPM min/max passt so viel besser = Hinweis „Bereich zu eng“

    def __init__(self, fps: float):
        self.fps = fps
        self.n = int(self.WINDOW * fps)
        self._buf = np.zeros(self.n)
        self._filled = 0
        self._since = 0
        k = np.exp(-0.5 * (np.arange(-6, 7) / 2.0) ** 2)
        self._kernel = k / k.sum()
        self._grid = np.arange(50.0, 250.01, 0.1)   # breites Raster: Bezug für die Sicherheit
        self.outside_bpm: float | None = None       # letzte Schätzung lag klar außerhalb des Bereichs

    def reset(self) -> None:
        self._buf[:] = 0
        self._filled = self._since = 0

    def feed(self, onset: float) -> bool:
        """Einen Wert anhängen. True = Zeit für eine neue Schätzung."""
        self._buf = np.roll(self._buf, -1)
        self._buf[-1] = onset
        self._filled = min(self.n, self._filled + 1)
        self._since += 1
        if self._filled >= self.MIN_FILL * self.fps and self._since >= self.STEP * self.fps:
            self._since = 0
            return True
        return False

    def estimate(self, lo: float, hi: float, current: float, prior: float) -> tuple[float, float, float] | None:
        """(bpm, Sicherheit, Alter des letzten Beats in s). None bei Stille."""
        env = np.convolve(self._buf[-self._filled:], self._kernel, mode="same")
        if env.max() <= 1e-6:
            return None
        e = env - env.mean()
        n = len(e)
        f = np.fft.rfft(e, 2 * n)
        ac = np.fft.irfft(f * np.conj(f))[:n]
        if ac[0] <= 1e-12:
            return None
        ac /= ac[0]
        idx = np.arange(n)

        def score(bpms: np.ndarray) -> np.ndarray:
            lag = 60.0 * self.fps / bpms
            at = lambda x: np.interp(x, idx, ac, right=0.0)   # noqa: E731
            s = at(lag) + 0.5 * at(2 * lag) + 0.5 * at(4 * lag) + 0.25 * at(8 * lag)
            return s * np.exp(-0.5 * (np.log2(bpms / prior) / 1.5) ** 2)

        broad = score(self._grid)
        conf = 0.0
        lo, hi = min(lo, hi), max(lo, hi)
        cand = np.arange(lo, hi + 0.01, 0.1)
        sc = score(cand)
        i = int(np.argmax(sc))
        best, s_best = float(cand[i]), float(sc[i])
        # Beim bisherigen Tempo bleiben, solange es fast so gut passt (kein Springen zwischen Verwandten)
        if lo <= current <= hi:
            near = np.abs(cand - current) <= current * 0.02
            if near.any():
                j = int(np.argmax(np.where(near, sc, -np.inf)))
                if sc[j] >= self.SWITCH * s_best:
                    best, s_best = float(cand[j]), float(sc[j])
        conf = s_best - float(np.median(broad))
        # Liegt das Tempo knapp außerhalb (z. B. 190 BPM bei BPM max 185), landet die Schätzung am Rand.
        # Dann bis 15 % über den Bereich hinaus nachsehen und melden, statt still falsch zu zählen.
        ext = np.concatenate([np.arange(lo / self.OUTSIDE, lo, 0.1), np.arange(hi + 0.1, hi * self.OUTSIDE, 0.1)])
        self.outside_bpm = None
        if len(ext):
            se = score(ext)
            k = int(np.argmax(se))
            if se[k] >= self.OUTSIDE * s_best and se[k] - float(np.median(broad)) >= 0.4:
                self.outside_bpm = round(float(ext[k]), 1)
        # Phase: Kammfilter mit der Beat-Länge über die Kurve, jüngste Beats zählen mehr
        period = 60.0 * self.fps / best
        k = np.arange(int(n / period))
        w = 0.85 ** k
        phases = np.arange(0.0, period, 0.5)
        pos = (n - 1) - phases[:, None] - k[None, :] * period
        comb = (np.interp(pos, idx, env, left=0.0) * w).sum(axis=1)
        age = float(phases[int(np.argmax(comb))]) / self.fps
        return best, conf, age


class TempoTracker:
    PHASE_GAIN = 0.25      # Anteil des Phasenfehlers, der pro erkanntem Beat korrigiert wird
    BPM_GAIN = 0.2         # Glättung der BPM
    TAP_TIMEOUT = 2.0      # Sekunden ohne Tap = neue Tap-Folge
    MIN_CONFIDENCE = 1.0   # aubio-Konfidenz: sichere Beats liegen bei 2–3, Fehlerkennungen unter 0,5
    GAP = 3.0              # Lücke zwischen sicheren Beats, nach der die Intervall-Liste neu beginnt
    TEMPO_GAIN = 0.3       # Glättung der Tempo-Schätzung
    MIN_TEMPO_CONFIDENCE = 0.4   # Sicherheit der eigenen Tempo-Schätzung, ab der sie zählt

    def __init__(self, bpm: float = 174.0, lo: float = 100.0, hi: float = 200.0):
        self._lock = threading.RLock()
        self.bpm = bpm
        self.lo, self.hi = lo, hi
        self.anchor_t = 0.0
        self.anchor_beat = 0.0
        self.manual = False
        self.confidence = 0.0
        self.bar_offset = 0          # welcher Beat (mod 4) ein Taktanfang ist
        self._beats: list[float] = []
        self._taps: list[float] = []
        self._pending_bpm: float | None = None
        self._pending_n = 0
        self.tempo_confidence = 0.0
        self.source = "start"        # start, auto (eigene Schätzung), aubio, tap, manual

    @_locked
    def position(self, t: float) -> float:
        return self.anchor_beat + (t - self.anchor_t) * self.bpm / 60.0

    @_locked
    def bar_position(self, t: float) -> float:
        """Position in Takten, ganzzahlig = Taktanfang."""
        return (self.position(t) - self.bar_offset) / 4.0

    @_locked
    def set_bpm(self, bpm: float, t: float, manual: bool = True) -> None:
        pos = self.position(t)
        self.bpm = max(20.0, min(400.0, bpm))
        self.anchor_t, self.anchor_beat = t, pos
        self.manual = manual
        if manual:
            self.source = "manual"

    @_locked
    def align_bar(self, bar_t: float, bpm: float, bar_offset: int) -> None:
        """Bekannter Taktstrich (aus der Vorab-Analyse): Tempo und Phase direkt übernehmen."""
        self.bpm = bpm
        self.bar_offset = bar_offset
        self.anchor_t = bar_t
        self.anchor_beat = math.floor(self.anchor_beat / 4) * 4 + bar_offset

    @_locked
    def auto(self) -> None:
        self.manual = False
        self._taps.clear()

    @_locked
    def reset_phase(self, t: float) -> None:
        """Nach Sprüngen in der Audio-Zeit (Spulen): BPM behalten, Phase neu einrasten lassen."""
        self.anchor_t, self.anchor_beat = t, math.floor(self.position(t))
        self._beats.clear()

    @_locked
    def tap(self, t: float) -> None:
        if self._taps and t - self._taps[-1] > self.TAP_TIMEOUT:
            self._taps.clear()
        self._taps.append(t)
        self._taps = self._taps[-8:]
        if len(self._taps) == 1:
            # Erster Tap einer Folge = Taktanfang
            pos = self.position(t)
            self.anchor_t = t
            self.anchor_beat = math.ceil(pos - 0.5)
            self.bar_offset = int(self.anchor_beat) % 4
            self.manual = True
            return
        intervals = [b - a for a, b in zip(self._taps, self._taps[1:])]
        bpm = 60.0 / statistics.median(intervals)
        self.bpm = max(20.0, min(400.0, bpm))
        self.anchor_beat, self.anchor_t = round(self.position(t)), t
        self.manual = True

    @_locked
    def on_tempo(self, bpm: float, confidence: float, beat_t: float, t: float, tempo_locked: bool = False) -> None:
        """Eigene Tempo-Schätzung (TempoEstimator): Tempo glätten, große Sprünge erst nach Bestätigung,
        Phase auf den zuletzt geschätzten Beat ziehen. tempo_locked (Breakdown, Build-up): nur Phase."""
        self.tempo_confidence = confidence
        if self.manual or confidence < self.MIN_TEMPO_CONFIDENCE:
            return
        if not tempo_locked:
            if abs(bpm - self.bpm) / self.bpm > 0.04:
                # Großer Sprung: erst übernehmen, wenn er sich dreimal (1,5 s) bestätigt
                if self._pending_bpm and abs(bpm - self._pending_bpm) / bpm < 0.02:
                    self._pending_n += 1
                else:
                    self._pending_bpm, self._pending_n = bpm, 1
                if self._pending_n >= 3 or self.source == "start":
                    self.set_bpm(bpm, t, manual=False)
                    self._pending_bpm, self._pending_n = None, 0
            else:
                self._pending_bpm, self._pending_n = None, 0
                self.set_bpm(self.bpm + self.TEMPO_GAIN * (bpm - self.bpm), t, manual=False)
            self.source = "auto"
        p = self.position(beat_t)
        err = p - round(p)
        self.anchor_beat -= 0.5 * err

    @_locked
    def on_beat(self, t: float, confidence: float = 1.0, tempo_locked: bool = False) -> None:
        """Erkannter Beat zur Audio-Zeit t: Tempo und Phase nachführen (nicht im manuellen Modus).

        Unsichere Beats werden ignoriert. tempo_locked (z. B. im Breakdown): nur die Phase nachführen.
        """
        self.confidence = confidence
        if confidence < self.MIN_CONFIDENCE:
            return
        if self._beats and t - self._beats[-1] > self.GAP:
            self._beats.clear()
        self._beats.append(t)
        self._beats = self._beats[-17:]
        if self.manual:
            return
        if len(self._beats) >= 5 and not tempo_locked and self.source != "auto":
            intervals = [b - a for a, b in zip(self._beats, self._beats[1:]) if b - a > 0.15]
            if intervals:
                est = fold_bpm(60.0 / statistics.median(intervals), self.lo, self.hi)
                est = self._refine(est)
                if abs(est - self.bpm) / self.bpm > 0.06:
                    # Großer Sprung: erst übernehmen, wenn er sich zweimal bestätigt
                    if self._pending_bpm and abs(est - self._pending_bpm) / est < 0.03:
                        self.set_bpm(est, t, manual=False)
                        self._pending_bpm = None
                    else:
                        self._pending_bpm = est
                else:
                    self._pending_bpm = None
                    self.set_bpm(self.bpm + self.BPM_GAIN * (est - self.bpm), t, manual=False)
        # Phase: erkannten Beat auf den nächsten ganzen Beat ziehen
        p = self.position(t)
        err = p - round(p)
        self.anchor_beat -= self.PHASE_GAIN * err

    def _refine(self, est: float) -> float:
        """Genaueres Tempo per Ausgleichsgerade über alle gemerkten Beats.

        aubio meldet Beats auf Blockgrenzen (11,6 ms), einzelne Intervalle schwanken deshalb.
        Über 16 Beats gemittelt ist das Tempo auf etwa 0,1 BPM genau.
        """
        period = 60.0 / est
        b = np.array(self._beats)
        k = np.round((b - b[0]) / period)
        if len(np.unique(k)) != len(k) or k[-1] < 8:
            return est
        slope = np.polyfit(k, b, 1)[0]
        refined = 60.0 / slope
        return refined if abs(refined - est) / est < 0.03 else est
