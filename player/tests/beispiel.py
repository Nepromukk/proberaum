"""Schreibt eine Party-Datei zum Ausprobieren: alle Effekte aus dem Repo auf fünf Röhren an 127.0.0.1.

python beispiel.py party-beispiel.json"""

import json
import sys
from pathlib import Path

APP = Path(__file__).resolve().parents[2] / "lichtsteuerung"
sys.path.insert(0, str(APP))

from lichtsteuerung import party  # noqa: E402
from lichtsteuerung.effects.library import _parse  # noqa: E402
from lichtsteuerung.models import Device, Settings  # noqa: E402

effects = [(f.stem, _parse(json.loads(f.read_text(encoding="utf-8"))))
           for f in sorted((APP / "daten" / "effects").glob("*.json"))]
tubes = [Device(id=f"roehre-{i}", host="127.0.0.1", ddp_port=4048 + i, pixel_count=144) for i in range(1, 6)]
data, problems = party.pack(Settings(), tubes, [], [("", key, [(None, e.name, e)]) for key, e in effects])
Path(sys.argv[1]).write_text(json.dumps(data), encoding="utf-8")
print(f"{len(data['effects'])} Effekte gepackt")
if problems:
    sys.exit("\n".join(problems))
