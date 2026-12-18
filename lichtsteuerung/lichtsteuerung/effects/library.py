"""Effekt-Bibliothek: eine JSON-Datei pro Effekt unter <Datenordner>/effects/."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ..datastore import DataStore
from ..library import Library, NotInLibrary
from . import formula
from .model import MOD_SOURCE_LABELS, Effect, compact
from .validate import EffectError, validate_effect

BUILTIN = Path(__file__).parent / "builtin"


class EffectNotFound(NotInLibrary):
    pass


def builtin_effects() -> dict[str, Effect]:
    return {p.stem: Effect.model_validate_json(p.read_text(encoding="utf-8"))
            for p in sorted(BUILTIN.glob("*.json"))}


def _parse(data: Any) -> Effect:
    try:
        return validate_effect(data)[0]
    except EffectError as e:
        raise ValueError(str(e)) from e


class EffectLibrary(Library[Effect]):
    folder = "effects"
    label = "Effekt"
    builtin_dir = BUILTIN
    legacy_builtins = frozenset({
        "aus", "bass-puls", "beat-lauflicht", "dungeon-atmen", "fackelfeuer", "feuer", "gewitter",
        "glut", "glut-drop-blitz", "kerzen", "kristallfunkeln", "lauflicht-rot", "nebel", "regenbogen",
        "test-verlauf", "test-weiss"})

    def __init__(self, store: DataStore):
        super().__init__(store, _parse, compact)

    def get(self, key: str) -> Effect:
        try:
            return super().get(key)
        except NotInLibrary as e:
            raise EffectNotFound(str(e)) from None

    def list(self) -> list[dict[str, Any]]:
        out = []
        for key, e in sorted(self._cache.items(), key=lambda kv: kv[1].name.lower()):
            audio = any(m.source not in ("lfo", "random") and not m.source.startswith("fader")
                        for holder in (e, *e.layers) for m in holder.mods) or \
                any(layer.sync != "free" for layer in e.layers) or \
                any(formula.reacts_to_music(f) for f in _formulas(e))
            path = self.store.path / self.folder / f"{key}.json"
            out.append({"id": key, "name": e.name, "description": e.description, "tags": e.tags,
                        "layers": len(e.layers), "audio": audio, "faders": faders_used(e),
                        **profile_sources(e),
                        "changed": path.stat().st_mtime if path.exists() else 0})
        return out

    def save(self, effect: Effect, key: str | None = None) -> str:
        try:
            return super().save(effect, key)
        except ValueError as e:
            raise EffectError([str(e)]) from e


def _formulas(effect: Effect) -> list[str]:
    return [f for layer in effect.layers if layer.generator == "formula" for f in (layer.color, layer.bright)]


def _flip_sources(effect: Effect) -> set[str]:
    """Quellen von „Richtung wechseln bei“ (Lauflichter), ohne „aus“."""
    return {x for layer in effect.layers if (x := getattr(layer, "flip_on", "off")) != "off"}


ROLE_SOURCES = ("synth", "vocal", "hihat")   # Rollen: welche Bänder dahinterstehen, legt das Soundprofil fest


def profile_sources(effect: Effect) -> dict[str, list[str]]:
    """Welche Frequenzbänder (IDs) und Rollen der Effekt nutzt, als Modulationsquelle oder in einer Formel.

    Damit filtert die Effekt-Liste „Nur passend zum Soundprofil“: Ein Effekt passt, wenn er Bänder oder
    Rollen nutzt und jedes seiner Bänder im eingestellten Profil vorkommt."""
    names = {m.source for holder in (effect, *effect.layers) for m in holder.mods} | _flip_sources(effect)
    for f in _formulas(effect):
        names |= formula.band_names(f)
    roles = sorted(n for n in names if n in ROLE_SOURCES)
    bands = sorted(n for n in names if n not in MOD_SOURCE_LABELS)
    return {"bands": bands, "roles": roles}


def faders_used(effect: Effect) -> list[int]:
    """Welche Fader (1–4) der Effekt als Modulationsquelle oder in einer Formel (f1–f4) nutzt."""
    used = {int(m.source[-1]) for holder in (effect, *effect.layers) for m in holder.mods
            if m.source.startswith("fader")}
    used |= {int(x[-1]) for x in _flip_sources(effect) if x.startswith("fader")}
    for f in _formulas(effect):
        used |= {int(n[1]) for n in formula.used_names(f) if n in ("f1", "f2", "f3", "f4")}
    return sorted(used)


__all__ = ["EffectLibrary", "EffectNotFound", "builtin_effects", "faders_used", "profile_sources"]
