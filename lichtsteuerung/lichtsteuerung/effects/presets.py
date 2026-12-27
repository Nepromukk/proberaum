"""Effekt-Presets: gespeicherte Varianten eines Effekts, z. B. „Feuer – ruhig“ und „Feuer – wild“.

Ein Preset speichert nur, was es anders macht als der Effekt. Ändert sich der Effekt, ändern sich alle
seine Presets mit, außer bei den Werten, die sie selbst festlegen.

Eine Datei pro Effekt unter <Datenordner>/presets/<Effekt-ID>.json:
  {"version": 1, "presets": {"wild": {"name": "Wild", "changes": {...}}}}

changes:
  "brightness", "speed", "spread", "offset", "mods"   Werte des ganzen Effekts (mods als ganze Liste)
  "layers": {"<Index>": {...}}       je Ebene "generator" (zur Kontrolle) und die geänderten Felder
Listen (Farben, Modulationen) werden immer ganz ersetzt. Ebenen hinzufügen, entfernen oder ihre Art
ändern geht nur im Effekt selbst. Passt ein Preset danach nicht mehr, meldet apply() den Konflikt.
"""

from __future__ import annotations

import logging
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from ..datastore import DataError, DataStore
from ..naming import slugify
from .model import Effect
from .validate import EffectError, validate_effect

log = logging.getLogger(__name__)

FOLDER = "presets"
TOP_FIELDS = ("brightness", "speed", "spread", "offset", "mods")
SKIP = ("name", "description", "version")


class PresetError(ValueError):
    pass


class PresetNotFound(KeyError):
    def __str__(self) -> str:
        return str(self.args[0]) if self.args else "Preset nicht gefunden"


class Preset(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=40)
    changes: dict[str, Any] = Field(default_factory=dict)


class PresetFile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: int = 1
    presets: dict[str, Preset] = Field(default_factory=dict)


def diff(base: Effect, variant: Effect) -> dict[str, Any]:
    """Was variant anders macht als base. PresetError bei Änderungen am Aufbau."""
    b, v = base.model_dump(mode="json"), variant.model_dump(mode="json")
    out: dict[str, Any] = {k: v[k] for k in TOP_FIELDS if v[k] != b[k]}
    if len(v["layers"]) != len(b["layers"]):
        raise PresetError("Ein Preset kann keine Ebenen hinzufügen oder entfernen. Das geht nur im Effekt selbst")
    layers: dict[str, Any] = {}
    for i, (lb, lv) in enumerate(zip(b["layers"], v["layers"])):
        if lb["generator"] != lv["generator"]:
            raise PresetError(f"Ebene {i + 1}: Die Art einer Ebene ändern geht nur im Effekt selbst")
        changed = {k: x for k, x in lv.items() if k != "generator" and x != lb.get(k)}
        if changed:
            layers[str(i)] = {"generator": lv["generator"], **changed}
    if layers:
        out["layers"] = layers
    return out


def apply(base: Effect, changes: dict[str, Any], name: str | None = None) -> Effect:
    """Effekt mit den Abweichungen des Presets. PresetError, wenn das Preset nicht mehr passt."""
    data = base.model_dump(mode="json")
    for k in TOP_FIELDS:
        if k in changes:
            data[k] = changes[k]
    for idx, layer in (changes.get("layers") or {}).items():
        try:
            i = int(idx)
        except (TypeError, ValueError):
            raise PresetError(f"Ebene '{idx}' ungültig") from None
        if not 0 <= i < len(data["layers"]):
            raise PresetError(f"Ebene {i + 1} gibt es im Effekt nicht mehr")
        if not isinstance(layer, dict):
            raise PresetError(f"Ebene {i + 1}: Objekt erwartet")
        gen = layer.get("generator", data["layers"][i]["generator"])
        if gen != data["layers"][i]["generator"]:
            raise PresetError(f"Ebene {i + 1} ist im Effekt jetzt eine andere Art")
        data["layers"][i].update({k: x for k, x in layer.items() if k != "generator"})
    if name:
        data["name"] = f"{base.name} – {name}"[:60]
    try:
        return validate_effect(data)[0]
    except EffectError as e:
        raise PresetError("; ".join(e.errors)) from e


class PresetStore:
    """Presets aller Effekte, im Speicher gehalten, gespeichert wie die Bibliotheken (mit Git-Commit)."""

    def __init__(self, store: DataStore):
        self.store = store
        self._cache: dict[str, dict[str, Preset]] = {}
        self.errors: dict[str, str] = {}
        for key in store.list_json(FOLDER):
            try:
                self._cache[key] = dict(PresetFile.model_validate(store.read_json(f"{FOLDER}/{key}.json")).presets)
            except (DataError, ValidationError, ValueError) as e:
                self.errors[key] = str(e)
                log.warning("Presets für %s ungültig: %s", key, e)

    def of(self, effect_id: str) -> dict[str, Preset]:
        return dict(self._cache.get(effect_id, {}))

    def get(self, effect_id: str, preset_id: str) -> Preset:
        try:
            return self._cache[effect_id][preset_id]
        except KeyError:
            raise PresetNotFound(f"Preset '{preset_id}' für Effekt '{effect_id}' gibt es nicht") from None

    def exists(self, effect_id: str, preset_id: str) -> bool:
        return preset_id in self._cache.get(effect_id, {})

    def new_id(self, effect_id: str, name: str) -> str:
        base = slugify(name) or "preset"
        have = self._cache.get(effect_id, {})
        key, i = base, 2
        while key in have:
            key, i = f"{base}-{i}", i + 1
        return key

    def _write(self, effect_id: str, message: str) -> None:
        presets = self._cache.get(effect_id) or {}
        if presets:
            data = PresetFile(presets=presets).model_dump(mode="json")
            self.store.write_json(f"{FOLDER}/{effect_id}.json", data, message)
        elif (self.store.path / FOLDER / f"{effect_id}.json").exists():
            self.store.delete(f"{FOLDER}/{effect_id}.json", message)

    def save(self, effect_id: str, preset: Preset, preset_id: str | None = None) -> str:
        key = preset_id or self.new_id(effect_id, preset.name)
        new = not self.exists(effect_id, key)
        self._cache.setdefault(effect_id, {})[key] = preset
        self._write(effect_id, f"Preset {preset.name} für {effect_id} {'angelegt' if new else 'geändert'}")
        return key

    def put_many(self, effect_id: str, presets: dict[str, Preset], message: str) -> None:
        """Mehrere Presets auf einmal (Import): gleiche IDs werden ersetzt, ein Commit für alle."""
        if presets:
            self._cache.setdefault(effect_id, {}).update(presets)
            self._write(effect_id, message)

    def delete(self, effect_id: str, preset_id: str) -> None:
        p = self.get(effect_id, preset_id)
        del self._cache[effect_id][preset_id]
        self._write(effect_id, f"Preset {p.name} für {effect_id} gelöscht")

    def delete_effect(self, effect_id: str) -> None:
        if self._cache.pop(effect_id, None):
            self._write(effect_id, f"Presets für {effect_id} gelöscht")
