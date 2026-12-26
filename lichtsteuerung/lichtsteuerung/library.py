"""Bibliothek: eine JSON-Datei pro Eintrag in einem Unterordner des Datenordners (effects/, playlists/ …).

Beim ersten Start werden mitgelieferte Beispiele hineinkopiert. Danach gehören sie dir:
ändern, löschen, umbenennen, alles normal versioniert. Gelöschte Beispiele kommen nicht wieder.
Kommen mit einer neuen Programmversion Beispiele dazu, werden nur diese nachgeliefert. Welche
schon angeboten wurden, steht in beispiele.json im Datenordner.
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
OFFERED_FILE = "beispiele.json"
KEY_RE = re.compile(r"[a-z0-9][a-z0-9._-]{0,62}")


class NotInLibrary(KeyError):
    def __str__(self) -> str:
        return str(self.args[0]) if self.args else "nicht gefunden"


class Library(Generic[T]):
    folder: str = ""
    label: str = "Eintrag"           # für Meldungen, z. B. "Effekt"
    builtin_dir: Path | None = None
    # Beispiele, die es schon gab, bevor beispiele.json mitgeführt wurde: gelten als angeboten
    legacy_builtins: frozenset[str] = frozenset()

    def __init__(self, store: DataStore, parse: Callable[[Any], T], dump: Callable[[T], dict]):
        self.store = store
        self._parse = parse
        self._dump = dump
        self._cache: dict[str, T] = {}
        self.errors: dict[str, str] = {}
        if self.builtin_dir is not None:
            self._offer_builtins()
        self.reload()

    def _offer_builtins(self) -> None:
        """Beispiele kopieren, die diesem Datenordner noch nie angeboten wurden."""
        target = self.store.path / self.folder
        first = not target.exists()
        try:
            offered_all = self.store.read_json(OFFERED_FILE)
            if not isinstance(offered_all, dict):
                offered_all = {}
        except (FileNotFoundError, DataError):
            offered_all = {}
        before = offered_all.get(self.folder)
        offered = set(before if isinstance(before, list) else ([] if first else self.legacy_builtins))
        target.mkdir(parents=True, exist_ok=True)
        new = []
        for p in sorted(self.builtin_dir.glob("*.json")):
            if p.stem in offered:
                continue
            offered.add(p.stem)
            if (target / p.name).exists():
                continue   # gleichnamiger eigener Eintrag bleibt, wie er ist
            item = self._parse(json.loads(p.read_text(encoding="utf-8")))
            (target / p.name).write_text(json.dumps(self._dump(item), ensure_ascii=False, indent=2) + "\n",
                                         encoding="utf-8")
            new.append(p.stem)
        if before != sorted(offered):
            offered_all[self.folder] = sorted(offered)
            (self.store.path / OFFERED_FILE).write_text(json.dumps(offered_all, ensure_ascii=False, indent=2) + "\n",
                                                        encoding="utf-8")
            self.store.commit(f"Beispiele angelegt ({self.folder})" if first
                              else f"Neue Beispiele ({self.folder}): {', '.join(new)}" if new
                              else f"Liste der Beispiele angelegt ({self.folder})")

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
