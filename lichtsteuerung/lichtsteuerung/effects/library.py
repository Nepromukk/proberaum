"""Effekt-Bibliothek: eine JSON-Datei pro Effekt unter <Datenordner>/effects/.

Beim ersten Start werden die Beispiel-Effekte hineinkopiert. Danach gehören sie dir:
ändern, löschen, umbenennen, alles normal versioniert.
"""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Any

from ..datastore import DataError, DataStore
from ..naming import slugify
from .model import Effect, compact
from .validate import EffectError, validate_effect

log = logging.getLogger(__name__)

FOLDER = "effects"
BUILTIN = Path(__file__).parent / "builtin"


class EffectNotFound(KeyError):
    def __str__(self) -> str:
        return str(self.args[0]) if self.args else "Effekt nicht gefunden"


def builtin_effects() -> dict[str, Effect]:
    return {p.stem: Effect.model_validate_json(p.read_text(encoding="utf-8"))
            for p in sorted(BUILTIN.glob("*.json"))}


class EffectLibrary:
    def __init__(self, store: DataStore):
        self.store = store
        self._cache: dict[str, Effect] = {}
        self.errors: dict[str, str] = {}
        if not (store.path / FOLDER).exists():
            for key, effect in builtin_effects().items():
                (store.path / FOLDER).mkdir(parents=True, exist_ok=True)
                (store.path / FOLDER / f"{key}.json").write_text(
                    json.dumps(compact(effect), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            store.commit("Beispiel-Effekte angelegt")
        self.reload()

    def reload(self) -> None:
        self._cache.clear()
        self.errors.clear()
        for key in self.store.list_json(FOLDER):
            try:
                self._cache[key], _ = validate_effect(self.store.read_json(f"{FOLDER}/{key}.json"))
            except (DataError, EffectError) as e:
                self.errors[key] = str(e)
                log.warning("Effekt %s ungültig: %s", key, e)

    def list(self) -> list[dict[str, Any]]:
        out = []
        for key, e in sorted(self._cache.items(), key=lambda kv: kv[1].name.lower()):
            audio = any(m.source not in ("lfo", "random") and not m.source.startswith("fader")
                        for holder in (e, *e.layers) for m in holder.mods) or \
                any(layer.sync != "free" for layer in e.layers)
            out.append({"id": key, "name": e.name, "description": e.description,
                        "layers": len(e.layers), "audio": audio})
        return out

    def get(self, key: str) -> Effect:
        try:
            return self._cache[key]
        except KeyError:
            raise EffectNotFound(f"Effekt '{key}' gibt es nicht") from None

    def exists(self, key: str) -> bool:
        return key in self._cache

    def new_id(self, name: str) -> str:
        base = slugify(name) or "effekt"
        if not re.match(r"^[a-z0-9]", base):
            base = "effekt-" + base
        key, i = base, 2
        while key in self._cache or (self.store.path / FOLDER / f"{key}.json").exists():
            key, i = f"{base}-{i}", i + 1
        return key

    def save(self, effect: Effect, key: str | None = None) -> str:
        key = key or self.new_id(effect.name)
        if not re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,62}", key):
            raise EffectError([f"Ungültige Effekt-ID: {key}"])
        new = key not in self._cache
        self.store.write_json(f"{FOLDER}/{key}.json", compact(effect),
                              f"Effekt {effect.name} {'angelegt' if new else 'geändert'}")
        self._cache[key] = effect
        self.errors.pop(key, None)
        return key

    def delete(self, key: str) -> None:
        effect = self.get(key)
        self.store.delete(f"{FOLDER}/{key}.json", f"Effekt {effect.name} gelöscht")
        del self._cache[key]
