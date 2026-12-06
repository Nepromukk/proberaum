"""Ordner und eigene Reihenfolge der Effekt-Bibliothek (<Datenordner>/effect-folders.json).

Ein Baum: Strings sind Effekt-IDs, Objekte sind Ordner mit eigenen Einträgen (beliebig tief).
Effekte, die im Baum fehlen (neu, von Hand angelegt, vom anderen Rechner), hängen hinten an.
Gelöschte Effekte fallen beim Lesen raus. Die Effekt-Dateien selbst bleiben flach in effects/.
"""

from __future__ import annotations

import secrets
from typing import Any, Union

from pydantic import BaseModel, ConfigDict, Field

FILE = "effect-folders.json"
MAX_DEPTH = 8


class Folder(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=r"^[a-z0-9]{1,16}$")
    name: str = Field(min_length=1, max_length=40)
    items: list[Union[str, "Folder"]] = Field(default_factory=list)


Folder.model_rebuild()


class Layout(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[Union[str, Folder]] = Field(default_factory=list)


def new_folder_id() -> str:
    return secrets.token_hex(4)


def normalize(layout: Layout, names: dict[str, str]) -> Layout:
    """Unbekannte und doppelte Effekte raus, fehlende hinten dran (nach Name), Ordner-IDs eindeutig.

    names: Effekt-ID → Name aller Effekte, die es gibt.
    """
    seen_fx: set[str] = set()
    seen_dirs: set[str] = set()

    def walk(items: list, depth: int) -> list:
        out: list = []
        for it in items:
            if isinstance(it, str):
                if it in names and it not in seen_fx:
                    seen_fx.add(it)
                    out.append(it)
            else:
                fid = it.id if it.id not in seen_dirs else new_folder_id()
                seen_dirs.add(fid)
                # zu tief verschachtelt: Inhalt eine Ebene höher statt verlieren
                children = walk(it.items, depth + 1)
                if depth >= MAX_DEPTH:
                    out.extend(children)
                else:
                    out.append(Folder(id=fid, name=it.name.strip() or "Ordner", items=children))
        return out

    items = walk(layout.items, 1)
    missing = sorted((k for k in names if k not in seen_fx), key=lambda k: names[k].lower())
    return Layout(items=items + missing)


def find_parent(layout: Layout, effect_id: str) -> Folder | None:
    """Ordner, in dem der Effekt liegt (None = oberste Ebene oder nicht gefunden)."""
    def walk(items: list, parent: Folder | None) -> tuple[bool, Folder | None]:
        for it in items:
            if it == effect_id:
                return True, parent
            if isinstance(it, Folder):
                found, p = walk(it.items, it)
                if found:
                    return True, p
        return False, None
    return walk(layout.items, None)[1]


def _items_of(layout: Layout, folder_id: str | None) -> list | None:
    if not folder_id:
        return layout.items

    def walk(items: list) -> list | None:
        for it in items:
            if isinstance(it, Folder):
                if it.id == folder_id:
                    return it.items
                found = walk(it.items)
                if found is not None:
                    return found
        return None
    return walk(layout.items)


def _remove(items: list, effect_id: str) -> None:
    items[:] = [it for it in items if it != effect_id]
    for it in items:
        if isinstance(it, Folder):
            _remove(it.items, effect_id)


def place(layout: Layout, effect_id: str, folder_id: str | None, after: str | None = None) -> Layout:
    """Effekt in einen Ordner legen (hinten, oder direkt hinter `after`). Unbekannter Ordner = oberste Ebene."""
    out = layout.model_copy(deep=True)
    _remove(out.items, effect_id)
    target = _items_of(out, folder_id)
    if target is None:
        target = out.items
    if after is not None and after in target:
        target.insert(target.index(after) + 1, effect_id)
    else:
        target.append(effect_id)
    return out


def folder_paths(layout: Layout) -> dict[str, str]:
    """Ordner-ID → „Oben / Unten“ (für Auswahlfelder und Meldungen)."""
    out: dict[str, str] = {}

    def walk(items: list, prefix: str) -> None:
        for it in items:
            if isinstance(it, Folder):
                path = f"{prefix} / {it.name}" if prefix else it.name
                out[it.id] = path
                walk(it.items, path)
    walk(layout.items, "")
    return out


def dump(layout: Layout) -> dict[str, Any]:
    return layout.model_dump(mode="json")
