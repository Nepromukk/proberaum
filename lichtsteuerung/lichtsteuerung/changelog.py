"""Neuigkeiten: CHANGELOG.md (neben dem README) für das Fenster im Editor aufbereiten.

Aufbau der Datei: „## <Datum> – <Überschrift> · v<Version>“ (Version optional), darunter „### <Bereich>“ und Punkte „- …“.
Text direkt unter „##“ wird zur Einleitung, HTML-Kommentare werden übersprungen.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

FILE = Path(__file__).resolve().parent.parent / "CHANGELOG.md"


def parse(text: str) -> list[dict[str, Any]]:
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    entries: list[dict[str, Any]] = []
    entry: dict[str, Any] | None = None
    group: dict[str, Any] | None = None
    for raw in text.splitlines():
        line = raw.rstrip()
        if line.startswith("## "):
            head = line[3:].strip()
            m = re.search(r"\s+·\s+v(\S+)$", head)
            version = m.group(1) if m else None
            if m:
                head = head[:m.start()]
            date, _, title = head.partition(" – ")
            entry = {"date": date.strip(), "title": title.strip(), "version": version, "intro": "", "groups": []}
            entries.append(entry)
            group = None
        elif entry is None:
            continue   # Titel und Vorwort der Datei
        elif line.startswith("### "):
            group = {"name": line[4:].strip(), "items": []}
            entry["groups"].append(group)
        elif line.lstrip().startswith("- "):
            if group is None:
                group = {"name": "", "items": []}
                entry["groups"].append(group)
            group["items"].append(line.lstrip()[2:].strip())
        elif line.strip():
            if group is not None and group["items"] and raw.startswith((" ", "\t")):
                group["items"][-1] += " " + line.strip()   # Fortsetzungszeile eines Punkts
            elif group is None:
                entry["intro"] = (entry["intro"] + " " + line.strip()).strip()
    return entries


def load(path: Path = FILE) -> list[dict[str, Any]]:
    try:
        return parse(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []
