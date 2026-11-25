"""Bibliothek: eine JSON-Datei pro Eintrag in einem Unterordner des Datenordners (effects/, scenes/ …).

Beim ersten Start werden mitgelieferte Beispiele hineinkopiert. Danach gehören sie dir:
ändern, löschen, umbenennen, alles normal versioniert. Gelöschte Beispiele kommen nicht wieder.
"""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Any, Callable, Generic, TypeVar

from pydantic import BaseModel

from .datastore import DataError, DataStore
from .naming import slugify

log = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)
KEY_RE = re.compile(r"[a-z0-9][a-z0-9._-]{0,62}")


class NotInLibrary(KeyError):
    def __str__(self) -> str:
        return str(self.args[0]) if self.args else "nicht gefunden"


class Library(Generic[T]):
    folder: str = ""
    label: str = "Eintrag"           # für Meldungen, z. B. "Effekt"
    builtin_dir: Path | None = None

    def __init__(self, store: DataStore, parse: Callable[[Any], T], dump: Callable[[T], dict]):
        self.store = store
        self._parse = parse
        self._dump = dump
        self._cache: dict[str, T] = {}
        self.errors: dict[str, str] = {}
        target = store.path / self.folder
        if not target.exists() and self.builtin_dir is not None:
            target.mkdir(parents=True, exist_ok=True)
            for p in sorted(self.builtin_dir.glob("*.json")):
                item = parse(json.loads(p.read_text(encoding="utf-8")))
                (target / p.name).write_text(json.dumps(dump(item), ensure_ascii=False, indent=2) + "\n",
                                             encoding="utf-8")
            store.commit(f"Beispiele angelegt ({self.folder})")
        self.reload()

    def reload(self) -> None:
        self._cache.clear()
        self.errors.clear()
        for key in self.store.list_json(self.folder):
            try:
                self._cache[key] = self._parse(self.store.read_json(f"{self.folder}/{key}.json"))
            except (DataError, ValueError) as e:
                self.errors[key] = str(e)
                log.warning("%s %s ungültig: %s", self.label, key, e)

    def items(self) -> dict[str, T]:
        return dict(self._cache)

    def get(self, key: str) -> T:
        try:
            return self._cache[key]
        except KeyError:
            raise NotInLibrary(f"{self.label} '{key}' gibt es nicht") from None

    def exists(self, key: str) -> bool:
        return key in self._cache

    def new_id(self, name: str) -> str:
        base = slugify(name) or self.folder.rstrip("s")
        if not re.match(r"^[a-z0-9]", base):
            base = "x-" + base
        key, i = base, 2
        while key in self._cache or (self.store.path / self.folder / f"{key}.json").exists():
            key, i = f"{base}-{i}", i + 1
        return key

    def save(self, item: T, key: str | None = None) -> str:
        key = key or self.new_id(getattr(item, "name", self.label))
        if not KEY_RE.fullmatch(key):
            raise ValueError(f"Ungültige ID: {key}")
        new = key not in self._cache
        name = getattr(item, "name", key)
        self.store.write_json(f"{self.folder}/{key}.json", self._dump(item),
                              f"{self.label} {name} {'angelegt' if new else 'geändert'}")
        self._cache[key] = item
        self.errors.pop(key, None)
        return key

    def delete(self, key: str) -> None:
        item = self.get(key)
        self.store.delete(f"{self.folder}/{key}.json", f"{self.label} {getattr(item, 'name', key)} gelöscht")
        del self._cache[key]
