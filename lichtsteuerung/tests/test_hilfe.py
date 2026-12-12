"""Hilfe-Seiten (lichtsteuerung/hilfe/*.md): Aufbau, Abdeckung aller Tabs, Links, Knöpfe."""

import re
from pathlib import Path

from lichtsteuerung import hilfe

STATIC = Path(hilfe.__file__).parent / "static"


def test_parse_sample():
    p = hilfe.parse("""---
titel: Probe
reihenfolge: 5
tabs: audio, midi
suche: a, b
---
# Kurz
## Das Wichtigste
Ein
Satz.
## So geht's
1. eins
2. **zwei**
## Gut zu wissen
- KEY: Wert: mit Doppelpunkt
- ohne Schlüssel
# Ausführlich
## Abschnitt
Text.
""", "probe")
    assert p["title"] == "Probe" and p["order"] == 5 and p["tabs"] == ["audio", "midi"]
    assert p["short"]["key"] == "Ein Satz."
    assert p["short"]["steps"] == ["eins", "**zwei**"]
    assert p["short"]["facts"] == [{"key": "KEY", "text": "Wert: mit Doppelpunkt"}, {"key": "", "text": "ohne Schlüssel"}]
    assert p["long"].startswith("## Abschnitt")


def test_pages_follow_the_short_layout():
    """Kurz (ADHS): ein Satz zuerst, genau 5 Schritte, 3–5 Fakten mit Schlüssel. Ausführlich: mehrere Abschnitte."""
    pages = hilfe.load()
    assert len(pages) >= 9
    for p in pages:
        s = p["short"]
        assert s["key"], p["id"]
        assert len(s["steps"]) == 5, p["id"]
        assert 3 <= len(s["facts"]) <= 5 and all(f["key"] for f in s["facts"]), p["id"]
        assert p["long"].count("\n## ") + p["long"].startswith("## ") >= 3, p["id"]


def test_every_tab_has_a_page_and_links_resolve():
    pages = hilfe.load()
    ids = {p["id"] for p in pages}
    tabs = {t for p in pages for t in p["tabs"]}
    editor_tabs = set(re.findall(r'data-tab="([a-z]+)"', (STATIC / "editor.html").read_text(encoding="utf-8")))
    assert editor_tabs and editor_tabs <= tabs, editor_tabs - tabs
    assert "live" in tabs
    for p in pages:
        text = p["long"] + " ".join(p["short"]["steps"]) + p["short"]["key"]
        for link in re.findall(r"\[\[([a-z0-9-]+)", text):
            assert link in ids, (p["id"], link)


def test_help_button_on_both_pages():
    for page in ("editor.html", "live.html"):
        html = (STATIC / page).read_text(encoding="utf-8")
        assert 'id="helpBtn" data-help-open' in html, page
    assert 'id="circle-help"' in (STATIC / "icons.svg").read_text(encoding="utf-8")
    js = (STATIC / "js" / "help.js").read_text(encoding="utf-8")
    assert "Kurz (ADHS)" in js and "Ausführlich" in js
