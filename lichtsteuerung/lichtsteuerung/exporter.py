"""Effekte als Datei herunterladen, auch vom Handy oder einem anderen Rechner aus (über den Browser).

Ein Effekt wird eine JSON-Datei <ID>.json: der Effekt so, wie er im Datenordner steht, dazu seine Presets
unter "presets". Mehrere Effekte (ein Ordner, die ganze Bibliothek oder eine Auswahl) kommen als ZIP, die
Ordner der Bibliothek darin als Unterordner. Beides liest der Import (importer.py) wieder ein, mit Presets.
"""

from __future__ import annotations

import io
import json
import re
import zipfile
from datetime import date
from typing import Any

from .effects import folders as fx_folders
from .effects.model import compact
from .naming import slugify

BAD_CHARS = re.compile(r'[\\/:*?"<>|\x00-\x1f]+')


class ExportError(ValueError):
    pass


def effect_data(core: Any, key: str) -> dict[str, Any]:
    """Ein Effekt zum Weitergeben. NotInLibrary, wenn es ihn nicht gibt."""
    data = compact(core.effects.get(key))
    presets = core.presets.of(key)
    if presets:
        data["presets"] = {pid: p.model_dump(mode="json") for pid, p in sorted(presets.items())}
    return data


def effect_json(core: Any, key: str) -> str:
    return json.dumps(effect_data(core, key), ensure_ascii=False, indent=2) + "\n"


def _dir_name(name: str) -> str:
    return BAD_CHARS.sub("-", name).strip(" .") or "Ordner"


def _find(items: list, folder_id: str) -> fx_folders.Folder | None:
    for it in items:
        if isinstance(it, fx_folders.Folder):
            if it.id == folder_id:
                return it
            found = _find(it.items, folder_id)
            if found is not None:
                return found
    return None


def collect(core: Any, folder: str | None = None, ids: list[str] | None = None) -> tuple[list[tuple[str, str]], str]:
    """Welche Effekte ins ZIP kommen: Liste (Unterordner im ZIP, Effekt-ID) in der Reihenfolge der Bibliothek,
    dazu ein kurzer Name für die Datei. folder: nur dieser Ordner (mit Unterordnern). ids: nur diese Effekte."""
    layout = core.effect_folders()
    out: list[tuple[str, str]] = []

    def walk(items: list, prefix: str) -> None:
        for it in items:
            if isinstance(it, fx_folders.Folder):
                walk(it.items, f"{prefix}{_dir_name(it.name)}/")
            else:
                out.append((prefix, it))

    if folder:
        node = _find(layout.items, folder)
        if node is None:
            raise ExportError("Diesen Ordner gibt es nicht mehr")
        walk(node.items, f"{_dir_name(node.name)}/")
        label = node.name
    else:
        walk(layout.items, "")
        label = "alle"
    if ids is not None:
        want = set(ids)
        missing = sorted(want - {key for _, key in out})
        if missing:
            raise ExportError(f"Effekt {', '.join(f'„{m}“' for m in missing[:5])} gibt es nicht"
                              + (" (oder er liegt nicht in diesem Ordner)" if folder else ""))
        out = [x for x in out if x[1] in want]
        if not folder:
            label = "auswahl" if len(out) != 1 else out[0][1]
    if not out:
        raise ExportError("Hier sind keine Effekte zum Exportieren")
    return out, label


def effects_zip(core: Any, folder: str | None = None, ids: list[str] | None = None) -> tuple[str, bytes]:
    """ZIP mit den Effekten, dazu der Dateiname (nur ASCII, passt in jeden Download-Kopf)."""
    entries, label = collect(core, folder, ids)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for prefix, key in entries:
            zf.writestr(f"{prefix}{key}.json", effect_json(core, key))
    name = f"effekte-{slugify(label) or 'export'}-{date.today():%Y-%m-%d}.zip"
    return name, buf.getvalue()
