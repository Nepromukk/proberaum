"""Wunschliste: Ideen und Wünsche aus dem Editor, als Markdown-Checkliste im Datenordner (wuensche.md).

Die Datei ist versioniert und von Hand lesbar und bearbeitbar:
    - [ ] 2026-12-06 – Text des Wunschs
    - [x] 2026-12-01 – erledigter Wunsch
Andere Zeilen (Überschrift, Kommentare) werden beim Lesen übersprungen und beim Schreiben neu erzeugt.
"""

from __future__ import annotations

import re
from datetime import date
from typing import Any

FILE = "wuensche.md"
MAX_TEXT = 500
HEADER = """# Wunschliste

Ideen und Wünsche für die Lichtsteuerung, eingetragen im Editor (Glühbirnen-Knopf oben rechts).
Von Hand bearbeiten geht auch: eine Zeile pro Wunsch, `- [ ]` offen, `- [x]` erledigt.

"""
_LINE = re.compile(r"^\s*[-*]\s+\[([ xX])\]\s+(?:(\d{4}-\d{2}-\d{2})\s*[–-]\s*)?(.*\S)\s*$")


def clean_text(text: Any) -> str:
    t = " ".join(str(text or "").split())
    if not t:
        raise ValueError("Der Wunsch ist leer")
    if len(t) > MAX_TEXT:
        raise ValueError(f"Höchstens {MAX_TEXT} Zeichen")
    return t


def parse(text: str) -> list[dict[str, Any]]:
    out = []
    for line in text.splitlines():
        m = _LINE.match(line)
        if m:
            out.append({"done": m.group(1) != " ", "date": m.group(2) or "", "text": m.group(3)})
    return out


def dump(items: list[dict[str, Any]]) -> str:
    lines = [f"- [{'x' if it['done'] else ' '}] {it['date'] + ' – ' if it.get('date') else ''}{it['text']}" for it in items]
    return HEADER + "\n".join(lines) + ("\n" if lines else "")


def validate(items: Any) -> list[dict[str, Any]]:
    if not isinstance(items, list):
        raise ValueError("Liste erwartet")
    out = []
    for i, it in enumerate(items, 1):
        if not isinstance(it, dict):
            raise ValueError(f"Eintrag {i}: Objekt erwartet")
        d = str(it.get("date") or "")
        if d and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", d):
            raise ValueError(f"Eintrag {i}: Datum im Format JJJJ-MM-TT")
        try:
            text = clean_text(it.get("text"))
        except ValueError as e:
            raise ValueError(f"Eintrag {i}: {e}") from None
        out.append({"done": bool(it.get("done")), "date": d, "text": text})
    return out


class Wishes:
    def __init__(self, store) -> None:
        self.store = store

    def list(self) -> list[dict[str, Any]]:
        p = self.store.path / FILE
        try:
            return parse(p.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return []

    def _write(self, items: list[dict[str, Any]], message: str) -> None:
        self.store.write_text(FILE, dump(items), message)

    def add(self, text: Any) -> list[dict[str, Any]]:
        t = clean_text(text)
        items = self.list()
        items.append({"done": False, "date": date.today().isoformat(), "text": t})
        self._write(items, f"Wunsch eingetragen: {t[:60]}{'…' if len(t) > 60 else ''}")
        return items

    def replace(self, items: Any) -> list[dict[str, Any]]:
        items = validate(items)
        self._write(items, "Wunschliste geändert")
        return items
