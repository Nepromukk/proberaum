"""Taktuhr: fortlaufende Beat-Position, nachgeführt von der Beat-Erkennung oder per Tap-Tempo.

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


class TempoTracker:
    PHASE_GAIN = 0.25      # Anteil des Phasenfehlers, der pro erkanntem Beat korrigiert wird
    BPM_GAIN = 0.2         # Glättung der BPM
    TAP_TIMEOUT = 2.0      # Sekunden ohne Tap = neue Tap-Folge
    MIN_CONFIDENCE = 1.0   # aubio-Konfidenz: sichere Beats liegen bei 2–3, Fehlerkennungen unter 0,5
    GAP = 3.0              # Lücke zwischen sicheren Beats, nach der die Intervall-Liste neu beginnt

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
        if len(self._beats) >= 5 and not tempo_locked:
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
