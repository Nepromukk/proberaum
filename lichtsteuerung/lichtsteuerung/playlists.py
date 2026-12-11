"""Playlists: Effekte nacheinander abspielen, mit Regeln pro Song-Abschnitt.

Eine Playlist ist eine Liste von Einträgen. Jeder Eintrag hat einen Grund-Effekt (mit Ziel und Preset)
und optional Regeln für Breakdown, Build-up und Drop: dort entweder auf einen anderen Effekt wechseln
oder eine Ebene über den Grund-Effekt legen. Endet der Abschnitt, läuft wieder der Grund-Effekt.

Weiter zum nächsten Eintrag geht es per Knopf (Live-Ansicht, Pad, MIDI) und je Eintrag optional
automatisch: nach einer Zahl Takten oder beim nächsten Drop, Breakdown oder Build-up.

Live entscheidet nur das Programm selbst nach diesen Regeln, ohne KI und ohne Internet. Der Spieler
(PlaylistPlayer) bekommt die Position in Takten und den Abschnitt der Audio-Analyse von außen und
meldet Zuweisungen über eine Funktion zurück. So ist er ohne Audio und ohne Engine testbar.
"""

from __future__ import annotations

import threading
from typing import Any, Callable, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .datastore import DataStore
from .effects.model import Blend, Effect
from .library import Library
from .timing import TimeUnit, to_seconds

SECTIONS: tuple[str, ...] = ("breakdown", "buildup", "drop")
SECTION_LABELS = {"breakdown": "Breakdown", "buildup": "Build-up", "drop": "Drop"}
ADVANCE_LABELS = {"manual": "nur per Knopf", "bars": "nach Takten", "drop": "beim nächsten Drop",
                  "breakdown": "beim nächsten Breakdown", "buildup": "beim nächsten Build-up"}
MAX_ENTRIES = 64
MAX_LAYERS = 8


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


SOURCE_PATTERN = r"^[a-z][a-z0-9_]{0,15}$"


class Transition(_Strict):
    """Übergang: Überblendzeit in Sekunden, Beats oder Takten, optional von einem Frequenzband gesteuert."""

    fade: float = Field(2.0, ge=0, le=64, description="Länge der Überblendung, 0 = harter Schnitt")
    unit: TimeUnit = Field("beats", description="s, beats oder bars")
    drive: str | None = Field(None, pattern=SOURCE_PATTERN,
                              description="Band (oder Rolle, volume), das das Tempo der Überblendung treibt: "
                                          "still = sehr langsam, halber Pegel = normal, voll = doppelt so schnell")
    wait_band: str | None = Field(None, pattern=SOURCE_PATTERN,
                                  description="Übergang startet erst, wenn dieses Band den Pegel wait_level erreicht")
    wait_level: float = Field(0.6, ge=0.05, le=1.0, description="Schwelle für wait_band, 0–1")
    wait_max_bars: float = Field(4.0, ge=0.25, le=64, description="Spätestens nach so vielen Takten trotzdem starten")

    def sources(self) -> list[str]:
        return [x for x in (self.drive, self.wait_band) if x]


class Cue(_Strict):
    """Was in einem Abschnitt passiert."""

    action: Literal["switch", "layer"] = Field(
        "switch", description="switch = auf diesen Effekt wechseln, layer = als Ebene über den Grund-Effekt legen")
    effect: str = Field(min_length=1, description="Effekt-ID aus der Bibliothek")
    preset: str | None = Field(None, min_length=1, max_length=63)
    blend: Blend = Field("add", description="Nur bei layer: wie die Ebene mit dem Grund-Effekt verrechnet wird")
    transition: Transition = Field(default_factory=lambda: Transition(fade=0, unit="beats"),
                                   description="Übergang hinein und wieder heraus")


class PlaylistEntry(_Strict):
    name: str = Field("", max_length=60, description="Track oder Notiz, leer = Name des Effekts")
    effect: str = Field(min_length=1, description="Grund-Effekt, Effekt-ID aus der Bibliothek")
    preset: str | None = Field(None, min_length=1, max_length=63)
    target: str = Field("*", min_length=1, description='"*" = alle, "group:<name>" oder Geräte-ID')
    transition: Transition = Field(default_factory=Transition, description="Übergang beim Start des Eintrags")
    cues: dict[Literal["breakdown", "buildup", "drop"], Cue] = Field(
        default_factory=dict, description="Regeln pro Abschnitt der Musik")
    advance: Literal["manual", "bars", "drop", "breakdown", "buildup"] = Field(
        "manual", description="Wann es automatisch weitergeht (per Knopf geht es immer)")
    advance_bars: int = Field(32, ge=1, le=512, description="Nur bei advance = bars: nach so vielen Takten weiter")


class Playlist(_Strict):
    version: int = 1
    name: str = Field(min_length=1, max_length=60)
    description: str = Field("", max_length=300)
    color: str = Field("#5b9cff", pattern=r"^#[0-9a-fA-F]{6}$")
    loop: bool = Field(False, description="Nach dem letzten Eintrag wieder von vorn")
    entries: list[PlaylistEntry] = Field(min_length=1, max_length=MAX_ENTRIES)

    def effect_refs(self) -> list[tuple[str, str | None]]:
        out = []
        for e in self.entries:
            out.append((e.effect, e.preset))
            out.extend((c.effect, c.preset) for c in e.cues.values())
        return out

    def sources(self) -> set[str]:
        """Pegel-Quellen, die Übergänge nutzen (zum Prüfen gegen die vorhandenen Bänder)."""
        out: set[str] = set()
        for e in self.entries:
            out.update(e.transition.sources())
            for c in e.cues.values():
                out.update(c.transition.sources())
        return out


def parse(data: Any) -> Playlist:
    try:
        return Playlist.model_validate(data)
    except ValidationError as e:
        raise ValueError("; ".join(f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors())) from e


class PlaylistLibrary(Library[Playlist]):
    folder = "playlists"
    label = "Playlist"

    def __init__(self, store: DataStore):
        super().__init__(store, parse, lambda p: p.model_dump(mode="json", exclude_none=True))

    def list(self) -> list[dict[str, Any]]:
        return [{"id": k, **p.model_dump(mode="json", exclude_none=True)}
                for k, p in sorted(self._cache.items(), key=lambda kv: kv[1].name.lower())]


# ---------- Abspielen ----------

def overlay(base: Effect, extra: Effect, blend: str) -> tuple[Effect, bool]:
    """Ebenen von extra über base legen (erste davon mit blend). Liefert Effekt und ob gekürzt wurde."""
    add = [layer.model_copy(update={"blend": blend}) if i == 0 else layer for i, layer in enumerate(extra.layers)]
    layers = [*base.layers, *add]
    cut = len(layers) > MAX_LAYERS
    return base.model_copy(update={"layers": layers[:MAX_LAYERS], "name": f"{base.name} + {extra.name}"}), cut


Assignments = dict[str, tuple[dict, Effect]]
Apply = Callable[[Assignments, float, "str | None"], None]   # Zuweisungen, Überblendung (s), treibende Quelle
Resolve = Callable[[str, "str | None"], Effect]


class PlaylistPlayer:
    """Spielt eine Playlist ab. tick() regelmäßig mit Taktposition und Abschnitt aufrufen."""

    def __init__(self, apply: Apply, resolve: Resolve, bpm: Callable[[], float],
                 label: Callable[[str], str] = lambda effect_id: effect_id):
        self._label = label
        self._apply = apply
        self._resolve = resolve
        self._bpm = bpm
        self._lock = threading.RLock()
        self.playlist_id: str | None = None
        self.playlist: Playlist | None = None
        self.index = 0
        self._start_bar: float | None = None
        self._section = "normal"      # zuletzt gesehener Abschnitt der Analyse
        self._applied: str | None = None   # Abschnitt, dessen Regel gerade läuft (None = Grund-Effekt)
        self.warnings: list[str] = []
        self.ended = False
        self._pending: tuple[Transition, float] | None = None   # Übergang wartet auf ein Band: (Übergang, seit Takt)
        self._bar = 0.0

    # ---------- Steuerung ----------

    @property
    def active(self) -> bool:
        return self.playlist is not None

    def start(self, playlist_id: str, playlist: Playlist, index: int, bar: float, section: str) -> None:
        with self._lock:
            self.playlist_id, self.playlist = playlist_id, playlist
            self._section = section
            self._enter(max(0, min(index, len(playlist.entries) - 1)), bar)

    def stop(self) -> None:
        with self._lock:
            self.playlist_id = self.playlist = None
            self._applied = None
            self._pending = None
            self.ended = False

    def replace(self, playlist: Playlist) -> None:
        """Playlist wurde im Editor geändert: weiterspielen, Eintrag neu anwenden."""
        with self._lock:
            if self.playlist is None:
                return
            self.playlist = playlist
            self.index = min(self.index, len(playlist.entries) - 1)
            self._pending = None
            self._apply_current(Transition(fade=0))

    def next(self, bar: float) -> None:
        with self._lock:
            if self.playlist is None:
                return
            if self.index + 1 < len(self.playlist.entries):
                self._enter(self.index + 1, bar)
            elif self.playlist.loop:
                self._enter(0, bar)
            else:
                self.ended = True

    def prev(self, bar: float) -> None:
        with self._lock:
            if self.playlist is not None:
                self._enter(max(0, self.index - 1), bar)

    def goto(self, index: int, bar: float) -> None:
        with self._lock:
            if self.playlist is None:
                return
            if not 0 <= index < len(self.playlist.entries):
                raise ValueError(f"Eintrag {index + 1} gibt es nicht")
            self._enter(index, bar)

    # ---------- Zeit ----------

    def tick(self, bar: float, section: str, levels: dict[str, float] | None = None) -> bool:
        """Liefert True, wenn sich etwas geändert hat (Eintrag, Abschnitts-Regel, wartender Übergang).
        levels: Pegel der Bänder 0–1, für Übergänge, die auf ein Band warten."""
        with self._lock:
            if self.playlist is None:
                return False
            self._bar = bar
            if self._pending is not None:
                t, since = self._pending
                if (levels or {}).get(t.wait_band or "", 0.0) >= t.wait_level or bar - since >= t.wait_max_bars:
                    self._pending = None
                    self._apply_current(t)
                    return True
            entry = self.playlist.entries[self.index]
            prev, self._section = self._section, section
            entered = section != prev
            # Automatisch weiter?
            if not self.ended:
                if entry.advance == "bars" and self._start_bar is not None and bar - self._start_bar >= entry.advance_bars - 1e-6:
                    self.next(bar)
                    return True
                if entry.advance == section and entered:
                    self.next(bar)
                    return True
            # Regel des Abschnitts an/aus
            want = section if section in entry.cues else None
            if want != self._applied:
                old = self._applied
                self._applied = want
                cue = entry.cues.get(want or old or "")
                self._transition(cue.transition if cue else Transition(fade=0))
                return True
            return False

    # ---------- intern ----------

    def _seconds(self, t: Transition) -> float:
        return to_seconds(t.fade, t.unit, self._bpm())

    def _enter(self, index: int, bar: float) -> None:
        self.index = index
        self._start_bar = bar
        self._bar = bar
        self.ended = False
        entry = self.playlist.entries[index]
        self._applied = self._section if self._section in entry.cues else None
        self._transition(entry.transition)

    def _transition(self, t: Transition) -> None:
        """Übergang jetzt ausführen oder, wenn er auf ein Band wartet, vormerken (der neueste gewinnt)."""
        if t.wait_band:
            self._pending = (t, self._bar)
        else:
            self._pending = None
            self._apply_current(t)

    def _apply_current(self, t: Transition) -> None:
        entry = self.playlist.entries[self.index]
        self.warnings = []
        spec: dict[str, Any] = {"effect": entry.effect, **({"preset": entry.preset} if entry.preset else {})}
        effect = self._resolve(entry.effect, entry.preset)
        cue = entry.cues.get(self._applied) if self._applied else None
        if cue is not None:
            extra = self._resolve(cue.effect, cue.preset)
            if cue.action == "switch":
                spec = {"effect": cue.effect, **({"preset": cue.preset} if cue.preset else {})}
                effect = extra
            else:
                effect, cut = overlay(effect, extra, cue.blend)
                spec = {**spec, "layer": cue.effect}
                if cut:
                    self.warnings.append(f"Ebene {extra.name}: höchstens {MAX_LAYERS} Ebenen, Rest weggelassen")
        self._apply({entry.target: (spec, effect)}, self._seconds(t), t.drive)

    def status(self) -> dict[str, Any] | None:
        with self._lock:
            if self.playlist is None:
                return None
            entries = self.playlist.entries
            e = entries[self.index]
            nxt = self.index + 1 if self.index + 1 < len(entries) else (0 if self.playlist.loop else None)
            return {"id": self.playlist_id, "name": self.playlist.name, "index": self.index, "count": len(entries),
                    "entry": e.name or self._label(e.effect),
                    "next": None if nxt is None else (entries[nxt].name or self._label(entries[nxt].effect)),
                    "cue": self._applied, "advance": e.advance, "advance_bars": e.advance_bars,
                    "start_bar": self._start_bar, "ended": self.ended, "warnings": list(self.warnings),
                    "waiting": self._pending[0].wait_band if self._pending else None}
