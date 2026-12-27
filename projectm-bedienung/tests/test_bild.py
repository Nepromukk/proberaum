"""Startet Bildfenster und Vorschau wirklich. Braucht libprojectM 4 und eine Anzeige (Xvfb reicht)."""
import json
import os
import select
import subprocess
import sys
import time
from pathlib import Path

import pytest

WURZEL = Path(__file__).resolve().parents[1]
try:
    import pm
    pm.projectm_bibliothek()
except (RuntimeError, OSError):
    pytest.skip("libprojectM 4 fehlt", allow_module_level=True)


class Prozess:
    def __init__(self, skript, umgebung=None):
        self.p = subprocess.Popen([sys.executable, WURZEL / "programm" / skript, WURZEL / "visuals"],
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, env={**os.environ, **(umgebung or {})})
        self.rest = b""

    def senden(self, **d):
        self.p.stdin.write(json.dumps(d).encode() + b"\n")
        self.p.stdin.flush()

    def warte(self, passt, sekunden=20):
        ende = time.monotonic() + sekunden
        while time.monotonic() < ende:
            *zeilen, self.rest = self.rest.split(b"\n")
            for i, z in enumerate(zeilen):
                d = json.loads(z)
                if passt(d):
                    self.rest = b"\n".join([*zeilen[i + 1:], self.rest])
                    return d
            if select.select([self.p.stdout], [], [], 0.2)[0]:
                neu = os.read(self.p.stdout.fileno(), 65536)
                assert neu, f"Prozess beendet: {self.p.wait()}"
                self.rest += neu
        raise AssertionError("keine passende Antwort")

    def zu(self):
        self.p.stdin.close()
        return self.p.wait(5)


def test_vorschaubilder(tmp_path):
    from PySide6.QtGui import QImage
    visuals = sorted((WURZEL / "visuals").glob("*.milk"))
    v = Prozess("vorschau.py")
    v.senden(auftrag=[[p.name, str(p), str(tmp_path / f"{i}.jpg")] for i, p in enumerate(visuals)]
             + [["weg", "/gibt/es/nicht.milk", str(tmp_path / "weg.jpg")]], zugleich=3)
    fertig = {}
    while len(fertig) <= len(visuals):
        d = v.warte(lambda d: "beginnt" not in d)
        fertig[d["id"]] = d
    assert "fehler" in fertig.pop("weg")
    for i, p in enumerate(visuals):
        bild = QImage(str(tmp_path / f"{i}.jpg"))
        assert (bild.width(), bild.height()) == (320, 180), p.name
        hell = [bild.pixelColor(x, y).value() for x in range(0, 320, 8) for y in range(0, 180, 8)]
        assert max(hell) > 60, f"{p.name} ist schwarz"
        assert fertig[p.name]["farbe"].startswith("#")
    assert v.zu() == 0


@pytest.mark.skipif(not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")), reason="keine Anzeige")
def test_bildfenster_nimmt_befehle_an():
    b = Prozess("bild.py")
    b.warte(lambda d: d["ev"] == "bereit")
    b.senden(cmd="laden", pfad=str(WURZEL / "visuals" / "1 Schwarze Sonne.milk"), dauer=0)
    b.warte(lambda d: d["ev"] == "geladen")
    b.senden(cmd="laden", pfad="/gibt/es/nicht.milk", dauer=0)
    b.warte(lambda d: d["ev"] == "fehler")
    b.p.stdin.write(b"kein json\n")
    b.senden(cmd="schwarz", an=True)
    b.senden(cmd="reaktion", stufe=4)
    b.senden(cmd="groesse", b=960, h=540)
    b.warte(lambda d: d["ev"] == "fps")
    assert b.zu() == 0
