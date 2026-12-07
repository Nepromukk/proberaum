"""Szenen: welcher Effekt auf welchem Gerät bzw. welcher Gruppe läuft, plus Überblendzeit.

Eine Szene verweist auf Effekte aus der Bibliothek (per ID). Beim Aktivieren wird von der
laufenden Zuweisung in die neue übergeblendet. Spätere Bausteine (Live-Oberfläche, MIDI,
Setlisten) schalten nur noch Szenen.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from .datastore import DataStore
from .library import Library
from .timing import TimeUnit


class SceneEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target: str = Field(min_length=1, description='"*" = alle, "group:<name>" oder Geräte-ID')
    effect: str = Field(min_length=1, description="Effekt-ID aus der Bibliothek")
    preset: str | None = Field(None, min_length=1, max_length=63, description="Preset des Effekts, leer = Effekt wie gespeichert")


MAX_PADS = 8
PAD_MODES = {"hold": "Halten", "toggle": "Umschalten", "set": "Setzen"}


class ScenePad(BaseModel):
    """Effekt-Pad der Szene: löst einen Effekt direkt aus, auf den Gruppen, die in der Live-Ansicht gewählt sind."""

    model_config = ConfigDict(extra="forbid")
    effect: str = Field(min_length=1, description="Effekt-ID aus der Bibliothek")
    preset: str | None = Field(None, min_length=1, max_length=63)
    mode: Literal["hold", "toggle", "set"] = Field("hold", description="hold = solange gedrückt, toggle = an/aus, "
                                                   "set = bleibt bis zum nächsten Pad oder Szenenwechsel")
    name: str = Field("", max_length=24, description="Beschriftung, leer = Name des Effekts")


class Scene(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: int = 1
    name: str = Field(min_length=1, max_length=60)
    description: str = Field("", max_length=300)
    fade_s: float = Field(2.0, ge=0, le=64, description="Überblendzeit beim Aktivieren, in der Einheit fade_unit")
    fade_unit: TimeUnit = Field("s", description="Sekunden, Beats oder Takte")
    color: str = Field("#ff7a30", pattern=r"^#[0-9a-fA-F]{6}$", description="Farbe des Knopfs in der Live-Ansicht")
    entries: list[SceneEntry] = Field(default_factory=list, max_length=128)
    # Namen der Fader 1–4 in der Live-Ansicht, z. B. "Intensität". Leer = "Fader N"
    faders: list[str] = Field(default_factory=list, max_length=4)
    # Effekt-Pads 1–8 (leere Plätze = null), live und per MIDI auf Platz 1–8 auslösbar
    pads: list[ScenePad | None] = Field(default_factory=list, max_length=MAX_PADS)

    @field_validator("pads")
    @classmethod
    def _trim_pads(cls, v: list[ScenePad | None]) -> list[ScenePad | None]:
        v = list(v)
        while v and v[-1] is None:
            v.pop()
        return v

    @field_validator("faders")
    @classmethod
    def _fader_names(cls, v: list[str]) -> list[str]:
        v = [x.strip() for x in v]
        if any(len(x) > 24 for x in v):
            raise ValueError("Fadername höchstens 24 Zeichen")
        while v and not v[-1]:
            v.pop()
        return v

    @field_validator("entries")
    @classmethod
    def _unique_targets(cls, v: list[SceneEntry]) -> list[SceneEntry]:
        seen: set[str] = set()
        for e in v:
            if e.target in seen:
                raise ValueError(f"Ziel '{e.target}' doppelt")
            seen.add(e.target)
        return v


def _parse(data: Any) -> Scene:
    try:
        return Scene.model_validate(data)
    except ValidationError as e:
        raise ValueError("; ".join(f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors())) from e


class SceneLibrary(Library[Scene]):
    folder = "scenes"
    label = "Szene"
    builtin_dir = Path(__file__).parent / "scenes_builtin"
    legacy_builtins = frozenset({"aus", "dungeon", "grundlicht", "party"})

    def __init__(self, store: DataStore):
        super().__init__(store, _parse, lambda s: s.model_dump(mode="json", exclude_none=True))

    def list(self) -> list[dict[str, Any]]:
        return [{"id": k, "name": s.name, "description": s.description, "fade_s": s.fade_s, "fade_unit": s.fade_unit,
                 "color": s.color, "entries": [e.model_dump(exclude_none=True) for e in s.entries], "faders": list(s.faders),
                 "pads": [p.model_dump(exclude_none=True) if p else None for p in s.pads]}
                for k, s in sorted(self._cache.items(), key=lambda kv: kv[1].name.lower())]
