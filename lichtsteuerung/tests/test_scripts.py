"""Aufbau der Windows-Skripte prüfen (cmd selbst gibt es unter Linux nicht).

Fängt die Fehler ab, an denen ein .bat still scheitert: Sprungziele, die es nicht gibt, doppelte
Marken und ein „exit /b“ im Hauptteil, das das Skript vorzeitig beendet.
"""
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = sorted(ROOT.glob("*.bat"))
BUILTIN = {"eof"}


def _lines(p: Path) -> list[str]:
    return p.read_bytes().decode("utf-8").splitlines()


@pytest.mark.parametrize("script", SCRIPTS, ids=lambda p: p.name)
def test_bat_uses_crlf(script):
    raw = script.read_bytes()
    assert raw.count(b"\n") == raw.count(b"\r\n"), "cmd braucht CRLF-Zeilenenden"


@pytest.mark.parametrize("script", SCRIPTS, ids=lambda p: p.name)
def test_bat_labels(script):
    lines = _lines(script)
    labels = [ln[1:].split()[0].lower() for ln in lines if re.match(r"^:[A-Za-z_]", ln)]
    dupes = {lbl for lbl in labels if labels.count(lbl) > 1}
    assert not dupes, f"doppelte Marken: {dupes}"
    targets = set()
    for ln in lines:
        if ln.lstrip().lower().startswith("rem"):
            continue
        targets |= {m.lower() for m in re.findall(r"\bcall\s+:([A-Za-z_]\w*)", ln, re.I)}
        targets |= {m.lower() for m in re.findall(r"\bgoto\s+:?([A-Za-z_]\w*)", ln, re.I)}
    missing = targets - set(labels) - BUILTIN
    assert not missing, f"Sprungziele fehlen: {missing}"


@pytest.mark.parametrize("script", SCRIPTS, ids=lambda p: p.name)
def test_bat_main_part_does_not_exit_early(script):
    """Vor der ersten Marke läuft der Hauptteil: ein „exit /b“ dort beendet das Skript still."""
    for ln in _lines(script):
        if re.match(r"^:[A-Za-z_]", ln):
            break
        code = ln.lower()   # eingerückt = in einem if-Block, das ist gewollt
        if code.startswith("rem"):
            continue
        assert not re.match(r"^exit\s+/b\b", code), f"exit /b im Hauptteil: {ln!r}"
