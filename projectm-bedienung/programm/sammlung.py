"""Findet die Visuals auf der Platte und merkt sich Einstellungen."""
import json
import os
import re
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

HIER = Path(__file__).resolve().parent
ENDUNGEN = {".milk", ".prjm"}
ORDNERNAMEN = {"bltc201": "BLTC", "eyetune": "Eye-Tune", "milkdrop": "MilkDrop", "milkdrop_104": "MilkDrop 1.04",
               "milkdrop_200": "MilkDrop 2", "mischa_collection": "Mischa", "projectM": "projectM",
               "stock": "Stock", "tryptonaut": "Tryptonaut", "yin": "Yin"}
UMLAUTE = {"Roehrentunnel": "Röhrentunnel", "Skarabaeus": "Skarabäus"}


def _xdg(name, sonst):
    return Path(os.environ.get(name) or Path.home() / sonst) / "projectm-bedienung"


def config_ordner():
    return _xdg("XDG_CONFIG_HOME", ".config")


def daten_ordner():
    return _xdg("XDG_DATA_HOME", ".local/share")


def cache_ordner():
    return _xdg("XDG_CACHE_HOME", ".cache")


def eigener_ordner():
    return daten_ordner() / "visuals"


def mitgeliefert_ordner():
    orte = [os.environ.get("PROJECTM_PRESETS"), "/usr/share/projectM/presets", "/usr/local/share/projectM/presets"]
    return next((Path(o) for o in orte if o and Path(o).is_dir()), None)


@dataclass(frozen=True)
class Visual:
    id: str
    name: str
    pfad: str
    ordner: str          # "meine" oder "projectm/<unterordner>"
    suche: str = field(repr=False, default="")


def _natuerlich(text):
    return [int(t) if t.isdigit() else t.casefold() for t in re.split(r"(\d+)", text)]


def _dateien(ordner):
    for wurzel, unter, dateien in os.walk(ordner):
        unter.sort()
        for d in dateien:
            if os.path.splitext(d)[1].lower() in ENDUNGEN:
                yield Path(wurzel) / d


def _eintrag(id_, name, pfad, ordner):
    return Visual(id_, name, str(pfad), ordner, name.casefold())


def eigene(ordner=None):
    """Die beigelegten Visuals und die aus dem eigenen Ordner. Gleicher Dateiname: die eigene Datei gewinnt."""
    gefunden = {}
    for o in ordner or (HIER.parent / "visuals", eigener_ordner()):
        for p in _dateien(o):
            gefunden[p.name] = p
    liste = []
    for datei in sorted(gefunden, key=_natuerlich):
        stamm = Path(datei).stem
        name = re.sub(r"^\d+\s+(?=\D)", "", stamm)
        liste.append(_eintrag("meine/" + datei, UMLAUTE.get(name, name), gefunden[datei], "meine"))
    return liste


def mitgelieferte(wurzel=None):
    wurzel = wurzel or mitgeliefert_ordner()
    if not wurzel:
        return []
    liste = []
    for p in _dateien(wurzel):
        teile = p.relative_to(wurzel).parts
        unter = teile[0] if len(teile) > 1 else ""
        liste.append(_eintrag("projectm/" + "/".join(teile), p.stem, p, "projectm/" + unter))
    liste.sort(key=lambda v: _natuerlich(v.name))
    return liste


def ordnername(ordner):
    kurz = ordner.removeprefix("projectm/").removeprefix("presets_")
    return ORDNERNAMEN.get(kurz, kurz or "Ohne Ordner")


def json_lesen(pfad, sonst):
    try:
        d = json.loads(Path(pfad).read_text("utf-8"))
        return d if isinstance(d, type(sonst)) else sonst
    except (OSError, ValueError):
        return sonst


def json_schreiben(pfad, daten):
    """Schreibt erst eine neue Datei und tauscht sie dann aus, damit nie eine halbe zurückbleibt."""
    pfad = Path(pfad)
    pfad.parent.mkdir(parents=True, exist_ok=True)
    fd, neu = tempfile.mkstemp(dir=pfad.parent, prefix=pfad.name)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(daten, f, ensure_ascii=False, indent=1)
    os.replace(neu, pfad)
