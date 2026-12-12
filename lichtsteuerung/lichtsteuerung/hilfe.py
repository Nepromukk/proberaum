"""Hilfe-Seiten: Markdown-Dateien in `hilfe/` für das Fenster „Hilfe“ im Editor und in der Live-Ansicht.

Aufbau einer Datei:

    ---
    titel: Live steuern
    reihenfolge: 20
    tabs: live              (Tabs, auf denen „?“ diese Seite öffnet, mit Komma getrennt)
    suche: Blackout, Flash  (Suchwörter)
    ---
    # Kurz
    ## Das Wichtigste
    Ein Satz.
    ## So geht's
    1. Schritt …            (genau 5)
    ## Gut zu wissen
    - SCHLÜSSEL: Text       (Fakten)
    # Ausführlich
    ## Abschnitt
    Freier Text (Absätze, Listen, **fett**, `code`, [[seite|Link]]).
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

DIR = Path(__file__).resolve().parent / "hilfe"


def _split_sections(text: str, level: str) -> list[tuple[str, str]]:
    """Teilt an Überschriften genau dieser Ebene („# “ oder „## “)."""
    out: list[tuple[str, list[str]]] = []
    for line in text.splitlines():
        if line.startswith(level) and not line.startswith(level + "#"):
            out.append((line[len(level):].strip(), []))
        elif out:
            out[-1][1].append(line)
    return [(head, "\n".join(body).strip()) for head, body in out]


def _norm(s: str) -> str:
    return re.sub(r"[^a-zäöüß]", "", s.lower().replace("’", "'"))


def parse(text: str, page_id: str) -> dict[str, Any]:
    text = text.replace("\r\n", "\n")
    meta: dict[str, str] = {}
    m = re.match(r"---\n(.*?)\n---\n", text, re.S)
    if m:
        for line in m.group(1).splitlines():
            key, sep, val = line.partition(":")
            if sep:
                meta[key.strip()] = val.strip()
        text = text[m.end():]
    parts = {_norm(h): body for h, body in _split_sections(text, "# ")}
    kurz = {_norm(h): body for h, body in _split_sections(parts.get("kurz", ""), "## ")}
    steps = [re.sub(r"^\d+\.\s*", "", ln).strip() for ln in kurz.get("sogehts", "").splitlines() if re.match(r"\d+\.\s", ln)]
    facts = []
    for ln in kurz.get("gutzuwissen", "").splitlines():
        if ln.startswith("- "):
            key, sep, val = ln[2:].partition(":")
            facts.append({"key": key.strip(), "text": val.strip()} if sep else {"key": "", "text": ln[2:].strip()})
    return {
        "id": page_id,
        "title": meta.get("titel", page_id),
        "order": int(meta.get("reihenfolge", "999") or 999),
        "tabs": [t.strip() for t in meta.get("tabs", "").split(",") if t.strip()],
        "search": meta.get("suche", ""),
        "short": {"key": " ".join(kurz.get("daswichtigste", "").split()), "steps": steps, "facts": facts},
        "long": parts.get("ausfuhrlich", parts.get("ausführlich", "")),
    }


def load(directory: Path = DIR) -> list[dict[str, Any]]:
    pages = []
    for f in sorted(directory.glob("*.md")):
        try:
            pages.append(parse(f.read_text(encoding="utf-8"), f.stem))
        except (OSError, ValueError):
            continue   # eine kaputte Seite soll die Hilfe nicht lahmlegen
    pages.sort(key=lambda p: (p["order"], p["title"]))
    return pages
