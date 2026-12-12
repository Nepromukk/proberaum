"""Playlists: Effekte nacheinander abspielen, mit Regeln pro Song-Abschnitt.

Eine Playlist ist eine Liste von Einträgen. Jeder Eintrag hat einen Grund-Effekt (mit Ziel und Preset)
und optional Regeln für Breakdown, Build-up und Drop: dort entweder auf einen anderen Effekt wechseln
oder eine Ebene über den Grund-Effekt legen. Endet der Abschnitt, läuft wieder der Grund-Effekt.

Weiter zum nächsten Eintrag geht es per Knopf (Live-Ansicht, Pad, MIDI) und je Eintrag optional
automatisch: nach einer Zahl Takten oder beim nächsten Drop, Breakdown oder Build-up.

Woher der Abschnitt kommt, stellt jede Playlist ein (detection): "auto" nimmt die Audio-Analyse,
"bars" zählt Takte ab dem Start des Eintrags und folgt dem Song-Aufbau der Playlist (structure: Intro,
Build-up, Drop … mit Taktzahl, einzeln abschaltbar). Der Aufbau gilt für alle Einträge, die Vorlage
dafür kommt aus dem Genre der Playlist.

Live entscheidet nur das Programm selbst nach diesen Regeln, ohne KI und ohne Internet. Der Spieler
(PlaylistPlayer) bekommt die Position in Takten und den Abschnitt der Audio-Analyse von außen und
meldet Zuweisungen über eine Funktion zurück. So ist er ohne Audio und ohne Engine testbar.
"""

from __future__ import annotations

import random
import threading
from typing import Annotated, Any, Callable, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError, field_validator, model_validator

from .datastore import DataStore
from .effects.model import Blend, Effect
from .library import Library
from .timing import TimeUnit, to_seconds

SECTIONS: tuple[str, ...] = ("breakdown", "quiet", "buildup", "drop")
# "quiet" (ruhige Phase) gibt es nur mit den DnB-Abschnitten (Tab Audio)
SECTION_LABELS = {"breakdown": "Breakdown", "quiet": "Ruhige Phase", "buildup": "Build-up", "drop": "Drop"}
ADVANCE_LABELS = {"manual": "nur per Knopf", "bars": "nach Takten", "song": "am Song-Ende (Aufbau)",
                  "drop": "beim nächsten Drop", "breakdown": "beim nächsten Breakdown",
                  "buildup": "beim nächsten Build-up", "quiet": "bei der nächsten ruhigen Phase"}
KIND_LABELS = {"song": "Für einen Song", "bars": "Nach Takten", "auto": "Automatische Erkennung"}
ORIGIN_LABELS = {"user": "Eigene", "ai": "Von der KI"}
DETECTION_LABELS = {"auto": "automatisch (Audio-Erkennung)", "bars": "manuell nach Takten (Song-Aufbau)"}

# Song-Teile: Name und welcher Abschnitt (welche Regel) dabei gilt. "normal" = Grund-Effekt.
SEGMENT_KINDS: dict[str, tuple[str, str]] = {
    "intro": ("Intro", "normal"),
    "strophe": ("Strophe", "normal"),
    "refrain": ("Refrain", "drop"),
    "buildup": ("Build-up", "buildup"),
    "drop": ("Drop", "drop"),
    "breakdown": ("Breakdown", "breakdown"),
    "bridge": ("Bridge", "breakdown"),
    "solo": ("Solo", "drop"),
    "outro": ("Outro", "normal"),
}
SegmentKind = Literal["intro", "strophe", "refrain", "buildup", "drop", "breakdown", "bridge", "solo", "outro"]
MAX_SEGMENTS = 16

# Genres in der Reihenfolge der Liste, mit typischem Song-Aufbau (Taktzahlen als Vorlage).
GENRES: dict[str, tuple[str, list[tuple[str, int]]]] = {
    "neurofunk": ("Neurofunk / DnB", [("intro", 32), ("buildup", 16), ("drop", 32), ("breakdown", 32),
                                       ("buildup", 16), ("drop", 32), ("outro", 32)]),
    "dubstep": ("Dubstep", [("intro", 16), ("buildup", 8), ("drop", 16), ("breakdown", 16),
                            ("buildup", 8), ("drop", 16), ("outro", 16)]),
    "hiphop": ("Hip-Hop", [("intro", 8), ("strophe", 16), ("refrain", 8), ("strophe", 16), ("refrain", 8),
                           ("bridge", 8), ("refrain", 8), ("outro", 8)]),
    "rock": ("Rock", [("intro", 8), ("strophe", 16), ("refrain", 8), ("strophe", 16), ("refrain", 8),
                      ("solo", 8), ("refrain", 8), ("outro", 8)]),
    "disco": ("80s/90s Disco", [("intro", 16), ("strophe", 16), ("refrain", 16), ("breakdown", 16),
                                ("refrain", 16), ("outro", 16)]),
    "": ("Ohne Genre", [("intro", 16), ("buildup", 8), ("drop", 16), ("breakdown", 16), ("outro", 16)]),
}
Genre = Literal["neurofunk", "dubstep", "hiphop", "rock", "disco", ""]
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


MAX_VARIANTS = 8
PICK_MODES = {"order": "der Reihe nach", "random": "Zufall"}


class Variant(_Strict):
    """Weiterer Effekt für eine Stelle: pro Durchlauf wird zwischen Haupt-Effekt und Varianten gewechselt."""

    effect: str = Field(min_length=1, description="Effekt-ID aus der Bibliothek")
    preset: str | None = Field(None, min_length=1, max_length=63)


class _Varied(_Strict):
    variants: list[Variant] = Field(default_factory=list, max_length=MAX_VARIANTS - 1,
                                    description="Weitere Effekte für diese Stelle, pro Durchlauf wird gewechselt")
    pick: Literal["order", "random"] = Field(
        "order", description="order = der Reihe nach, random = Zufall (nie zweimal hintereinander derselbe)")

    def choices(self) -> list[tuple[str, str | None]]:
        return [(self.effect, self.preset), *((v.effect, v.preset) for v in self.variants)]


class Cue(_Varied):
    """Was in einem Abschnitt passiert."""

    action: Literal["switch", "layer"] = Field(
        "switch", description="switch = auf diesen Effekt wechseln, layer = als Ebene über den Grund-Effekt legen")
    effect: str = Field(min_length=1, description="Effekt-ID aus der Bibliothek")
    preset: str | None = Field(None, min_length=1, max_length=63)
    blend: Blend = Field("add", description="Nur bei layer: wie die Ebene mit dem Grund-Effekt verrechnet wird")
    transition: Transition = Field(default_factory=lambda: Transition(fade=0, unit="beats"),
                                   description="Übergang hinein und wieder heraus")


class PlaylistEntry(_Varied):
    name: str = Field("", max_length=60, description="Track oder Notiz, leer = Name des Effekts")
    effect: str = Field(min_length=1, description="Grund-Effekt, Effekt-ID aus der Bibliothek")
    preset: str | None = Field(None, min_length=1, max_length=63)
    target: str = Field("*", min_length=1, description='"*" = alle, "group:<name>" oder Geräte-ID')
    transition: Transition = Field(default_factory=Transition, description="Übergang beim Start des Eintrags")
    cues: dict[Literal["breakdown", "quiet", "buildup", "drop"], Cue] = Field(
        default_factory=dict, description="Regeln pro Abschnitt der Musik")
    advance: Literal["manual", "bars", "song", "drop", "breakdown", "buildup", "quiet"] = Field(
        "manual", description="Wann es automatisch weitergeht (per Knopf geht es immer)")
    advance_bars: int = Field(32, ge=1, le=512, description="Nur bei advance = bars: nach so vielen Takten weiter")


class Segment(_Strict):
    """Ein Teil im Song-Aufbau: Art, Länge in Takten, an/aus (aus = dieser Song hat den Teil nicht)."""

    kind: SegmentKind = Field(description="intro, strophe, refrain, buildup, drop, breakdown, bridge, solo, outro")
    bars: int = Field(16, ge=1, le=256, description="Länge in Takten")
    on: bool = Field(True, description="false = Teil überspringen")


def default_structure(genre: str = "") -> list[Segment]:
    return [Segment(kind=k, bars=b) for k, b in GENRES.get(genre, GENRES[""])[1]]


def segment_at(structure: list[Segment], offset: float) -> tuple[int, Segment, float] | None:
    """Teil an der Position offset (Takte seit Song-Start): (Index, Teil, Takte bis zum Ende des Teils).
    None = nach dem letzten Teil."""
    pos = 0.0
    for i, s in enumerate(structure):
        if not s.on:
            continue
        if offset < pos + s.bars - 1e-6:
            return i, s, pos + s.bars - offset
        pos += s.bars
    return None


class Playlist(_Strict):
    version: int = 1
    name: str = Field(min_length=1, max_length=60)
    description: str = Field("", max_length=300)
    color: str = Field("#5b9cff", pattern=r"^#[0-9a-fA-F]{6}$")
    loop: bool = Field(False, description="Nach dem letzten Eintrag wieder von vorn")
    genre: Genre = Field("", description="Musikrichtung: sortiert die Liste und gibt die Vorlage für den Song-Aufbau")
    detection: Literal["auto", "bars"] = Field(
        "auto", description="auto = Abschnitte aus der Audio-Analyse, bars = nach Takten laut Song-Aufbau")
    structure: list[Segment] = Field(default_factory=default_structure, max_length=MAX_SEGMENTS,
                                     description="Song-Aufbau, gilt für alle Einträge (Takte ab Start des Eintrags)")
    origin: Literal["user", "ai"] = Field("user", description="Wer sie erstellt hat: user = selbst, ai = KI-Generator")
    song: str = Field("", max_length=120, description="Für diesen Song gebaut (Dateiname aus „Song analysieren“), leer = allgemein")
    tags: list[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=24)]] = Field(
        default_factory=list, max_length=12, description="Eigene Schlagwörter zum Sortieren und Filtern")

    @property
    def kind(self) -> str:
        """Art für die Sortierung: song (für einen Song), bars (nach Takten) oder auto (Audio-Erkennung)."""
        return "song" if self.song else self.detection
    entries: list[PlaylistEntry] = Field(min_length=1, max_length=MAX_ENTRIES)

    @field_validator("tags")
    @classmethod
    def _unique_tags(cls, v: list[str]) -> list[str]:
        seen: dict[str, str] = {}
        for x in v:
            seen.setdefault(x.lower(), x)
        return list(seen.values())

    @model_validator(mode="before")
    @classmethod
    def _structure_from_genre(cls, data: Any) -> Any:
        """Ohne Song-Aufbau gilt die Vorlage des Genres."""
        if isinstance(data, dict) and "structure" not in data and data.get("genre") in GENRES:
            data = {**data, "structure": [{"kind": k, "bars": b} for k, b in GENRES[data["genre"]][1]]}
        return data

    def song_bars(self) -> int:
        """Länge eines Songs laut Aufbau (nur eingeschaltete Teile)."""
        return sum(s.bars for s in self.structure if s.on)

    def effect_refs(self) -> list[tuple[str, str | None]]:
        out = []
        for e in self.entries:
            out.extend(e.choices())
            for c in e.cues.values():
                out.extend(c.choices())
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
        """Nach Genre (Reihenfolge wie GENRES, ohne Genre zuletzt), darin nach Name."""
        order = {g: i for i, g in enumerate(GENRES)}
        return [{"id": k, **p.model_dump(mode="json", exclude_none=True)}
                for k, p in sorted(self._cache.items(), key=lambda kv: (order[kv[1].genre], kv[1].name.lower()))]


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
        self._passes: dict[str, int] = {}   # Durchläufe pro Stelle ("3" = Eintrag 3, "3:drop" = Drop-Regel)
        self._last: dict[str, int] = {}     # zuletzt gewählte Variante pro Stelle
        self._rng = random.Random()

    # ---------- Steuerung ----------

    @property
    def active(self) -> bool:
        return self.playlist is not None

    def start(self, playlist_id: str, playlist: Playlist, index: int, bar: float, section: str) -> None:
        with self._lock:
            self.playlist_id, self.playlist = playlist_id, playlist
            self._section = section
            self._passes, self._last = {}, {}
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
            if self.playlist.detection == "bars":
                section = self._bar_section(bar)
            prev, self._section = self._section, section
            entered = section != prev
            # Automatisch weiter?
            if not self.ended and self._start_bar is not None:
                done = bar - self._start_bar
                if entry.advance == "bars" and done >= entry.advance_bars - 1e-6:
                    self.next(bar)
                    return True
                if entry.advance == "song" and done >= max(1, self.playlist.song_bars()) - 1e-6:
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
                if want:
                    self._choose(f"{self.index}:{want}")
                cue = entry.cues.get(want or old or "")
                self._transition(cue.transition if cue else Transition(fade=0))
                return True
            return False

    def restart_song(self, bar: float) -> None:
        """Song-Aufbau ab jetzt neu zählen (Takt 1 = jetzt), ohne den Effekt neu zu starten."""
        with self._lock:
            if self.playlist is not None:
                self._start_bar = bar

    def skip_segment(self, bar: float) -> None:
        """Den laufenden Teil des Song-Aufbaus jetzt beenden: es geht mit dem nächsten Teil weiter."""
        with self._lock:
            if self.playlist is None or self._start_bar is None:
                return
            seg = segment_at(self.playlist.structure, bar - self._start_bar)
            if seg is not None:
                self._start_bar -= seg[2]

    # ---------- intern ----------

    def _bar_section(self, bar: float) -> str:
        if self._start_bar is None:
            return "normal"
        seg = segment_at(self.playlist.structure, bar - self._start_bar)
        return SEGMENT_KINDS[seg[1].kind][1] if seg else "normal"

    def _seconds(self, t: Transition) -> float:
        return to_seconds(t.fade, t.unit, self._bpm())

    def _enter(self, index: int, bar: float) -> None:
        self.index = index
        self._start_bar = bar
        self._bar = bar
        self.ended = False
        entry = self.playlist.entries[index]
        if self.playlist.detection == "bars":
            self._section = self._bar_section(bar)
        self._applied = self._section if self._section in entry.cues else None
        self._choose(str(index))
        if self._applied:
            self._choose(f"{index}:{self._applied}")
        self._transition(entry.transition)

    def _spot(self, key: str) -> "_Varied | None":
        """Stelle zu einem Schlüssel: Eintrag ("3") oder Regel ("3:drop")."""
        i, _, sec = key.partition(":")
        if self.playlist is None or int(i) >= len(self.playlist.entries):
            return None
        e = self.playlist.entries[int(i)]
        return e.cues.get(sec) if sec else e

    def _choose(self, key: str) -> None:
        """Neuer Durchlauf an dieser Stelle: nächste Variante (Reihe) oder eine zufällige andere."""
        spot = self._spot(key)
        n = len(spot.choices()) if spot else 1
        k = self._passes.get(key, 0)
        self._passes[key] = k + 1
        if n <= 1:
            self._last[key] = 0
        elif spot.pick == "random":
            last = self._last.get(key)
            self._last[key] = self._rng.choice([j for j in range(n) if j != last])
        else:
            self._last[key] = k % n

    def _chosen(self, key: str, spot: "_Varied") -> tuple[str, str | None]:
        ch = spot.choices()
        return ch[min(self._last.get(key, 0), len(ch) - 1)]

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
        eff_id, preset = self._chosen(str(self.index), entry)
        spec: dict[str, Any] = {"effect": eff_id, **({"preset": preset} if preset else {})}
        effect = self._resolve(eff_id, preset)
        cue = entry.cues.get(self._applied) if self._applied else None
        if cue is not None:
            cue_id, cue_preset = self._chosen(f"{self.index}:{self._applied}", cue)
            extra = self._resolve(cue_id, cue_preset)
            if cue.action == "switch":
                spec = {"effect": cue_id, **({"preset": cue_preset} if cue_preset else {})}
                effect = extra
            else:
                effect, cut = overlay(effect, extra, cue.blend)
                spec = {**spec, "layer": cue_id}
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
            key = str(self.index)
            now_effect = self._chosen(key, e)[0]
            variant = {"n": self._last.get(key, 0) + 1, "of": len(e.choices())} if e.variants else None
            return {"id": self.playlist_id, "name": self.playlist.name, "index": self.index, "count": len(entries),
                    "entry": e.name or self._label(now_effect),
                    "effect": self._label(now_effect), "variant": variant,
                    "next": None if nxt is None else (entries[nxt].name or self._label(entries[nxt].effect)),
                    "cue": self._applied, "advance": e.advance, "advance_bars": e.advance_bars,
                    "start_bar": self._start_bar, "ended": self.ended, "warnings": list(self.warnings),
                    "waiting": self._pending[0].wait_band if self._pending else None,
                    "detection": self.playlist.detection, "song_bars": self.playlist.song_bars(),
                    "segment": self._segment_status()}

    def _segment_status(self) -> dict[str, Any] | None:
        """Teil des Song-Aufbaus an der aktuellen Position (für die Anzeige)."""
        if self._start_bar is None:
            return None
        structure = self.playlist.structure
        seg = segment_at(structure, self._bar - self._start_bar)
        if seg is None:
            return {"index": None, "label": "Song-Ende", "left": 0}
        i, s, left = seg
        n = sum(1 for x in structure[:i + 1] if x.kind == s.kind and x.on)
        many = sum(1 for x in structure if x.kind == s.kind and x.on) > 1
        label = SEGMENT_KINDS[s.kind][0] + (f" {n}" if many else "")
        return {"index": i, "label": label, "kind": s.kind, "left": int(left + 0.999)}
