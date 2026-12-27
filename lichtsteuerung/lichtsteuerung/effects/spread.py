"""Ein Effekt auf mehreren Geräten: wer zeigt was (Feld `spread` des Effekts).

  normal   jedes Gerät für sich: Bewegung im Gleichschritt, Zufall (Feuer, Rauschen, Funkeln) überall anders
  same     alle zeigen exakt dasselbe Bild, auch den Zufall
  mirror   wie same, jedes zweite Gerät andersherum
  offset   jedes Gerät ist an einer anderen Stelle im Ablauf (siehe Lag)
  long     alle hintereinander wie ein langes Gerät

Ein Slot ist der Platz eines Geräts, eine Group alle Geräte, auf denen derselbe Effekt läuft, in der
Reihenfolge aus dem Raum (geometry.room_chain). Gerechnet wird in CompiledEffect.render_on: eine Stelle für
alle Geräte zusammen, damit sich das später auch für `normal` und `offset` in einem Durchgang rechnen lässt.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

SHARED_SEED = 1_000_003   # gemeinsamer Zufall für same, mirror und long (Geräte selbst haben Werte bis 65535)
SEC_CYCLE = 10.0          # „ein Durchlauf“ für Formeln, die nur `sec` nutzen
MIN_GRID = 0.25           # feinstes Raster für den Versatz im Takt, in Beats


@dataclass(frozen=True)
class Slot:
    u: np.ndarray            # Stelle jedes Pixels entlang des Geräts, 0..1
    seed: int                # Zufall des Geräts
    kind: str = ""           # Gerätetyp: gespiegelt und versetzt wird innerhalb eines Typs gezählt
    length: float = 1.0      # Länge in Metern (Anteil am langen Gerät)
    reverse: bool = False    # im langen Gerät mit dem letzten Pixel zuerst


@dataclass(frozen=True)
class Lag:
    """Wie weit ein Gerät hinter dem ersten herläuft.

    turns: Durchläufe, für frei laufende Ebenen. Jede Ebene ist um denselben Anteil ihres eigenen Durchlaufs
           versetzt (gleich schnelle Ebenen um gleich viel, damit sie zueinander passen).
    sec:   dasselbe als Zeit, für `sec` in Formeln.
    beats: für Ebenen im Takt, auf ganze Rasterschritte gerundet. Alle Takt-Ebenen verschieben sich um gleich
           viele Beats, was auf dem Beat liegt, bleibt auf dem Beat.
    Was direkt auf die Musik reagiert (Pegel, Kick, Drop, Blitze im Takt), wird nie verschoben."""

    turns: float
    sec: float
    beats: float


def beat_grid(cycle_beats: float) -> float:
    """Raster für den Versatz: ein Viertel des längsten Durchlaufs, als Zweierpotenz (1 Takt → 1 Beat)."""
    if cycle_beats <= 0:
        return MIN_GRID
    return max(MIN_GRID, 2.0 ** math.floor(math.log2(cycle_beats / 4.0) + 1e-9))


def make_lag(place: int, offset: float, sec_cycle: float, cycle_beats: float) -> Lag:
    turns = place * offset
    grid = beat_grid(cycle_beats)
    beats = math.floor(turns * cycle_beats / grid + 0.5) * grid if cycle_beats > 0 else 0.0
    return Lag(turns, turns * sec_cycle, beats)


class Group:
    """Geräte mit demselben Effekt, in Raum-Reihenfolge. Rechnet einmal aus, was in jedem Bild gebraucht wird."""

    def __init__(self, slots: list[Slot]):
        self.slots = slots
        seen: dict[str, int] = {}
        self.rank: list[int] = []          # das wievielte Gerät seines Typs
        for s in slots:
            self.rank.append(seen.get(s.kind, 0))
            seen[s.kind] = self.rank[-1] + 1
        self.places = max(self.rank, default=0) + 1
        # Baugleiche Geräte zeigen bei same/mirror dasselbe Bild: nur einmal rechnen
        self.twin = [next(j for j in range(i + 1) if np.array_equal(slots[j].u, s.u)) for i, s in enumerate(slots)]
        # Bild umdrehen statt neu rechnen geht, wenn die Pixel gleichmäßig liegen (bei manchen Flächen nicht)
        self.even = [bool(np.allclose(s.u[::-1], 1.0 - s.u, atol=1e-4)) for s in slots]
        self.chain, self.cuts = self._chain()

    def _chain(self) -> tuple[np.ndarray, list[tuple[int, int]]]:
        parts, cuts, start, at = [], [], 0.0, 0
        for s in self.slots:
            n = len(s.u)
            v = 1.0 - s.u[::-1].astype(np.float64) if s.reverse else s.u.astype(np.float64)
            parts.append(start + s.length * (v * (n - 1) + 0.5) / n)   # Mitte jedes Pixels: gleichmäßig über die Naht
            cuts.append((at, at + n))
            start += s.length
            at += n
        if not parts:
            return np.zeros(0, np.float32), []
        x = np.concatenate(parts)
        lo, hi = float(x.min()), float(x.max())
        return ((x - lo) / max(hi - lo, 1e-9)).astype(np.float32), cuts

    def cut(self, values: np.ndarray, i: int) -> np.ndarray:
        """Stück von Gerät i aus einer Rechnung über das lange Gerät, in seiner eigenen Pixel-Reihenfolge."""
        a, b = self.cuts[i]
        part = values[a:b]
        return part[::-1] if self.slots[i].reverse else part
