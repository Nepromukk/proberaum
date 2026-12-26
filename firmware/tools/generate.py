"""Erzeugt die C++-Dateien des WLED-Moduls aus der Effektbibliothek und der Handy-Seite.

Aufruf: python firmware/tools/generate.py   (schreibt usermod/effects_gen.h und usermod/page_gen.h)

Die Effekte kommen unverändert aus lichtsteuerung/daten/effects. Nutzt ein Effekt etwas, das die kleine
Engine nicht kann (Musik, Formeln, andere Ebenen), bricht das Skript mit einer klaren Meldung ab.
"""

from __future__ import annotations

import gzip
import json
import re
import sys
from pathlib import Path

FIRMWARE = Path(__file__).resolve().parents[1]
APP = FIRMWARE.parent / "lichtsteuerung"
sys.path.insert(0, str(APP))

from lichtsteuerung.effects.model import SYNC_BARS, Effect  # noqa: E402

VERSION = "0.1.0"

# (Datei, Gruppe auf der Handy-Seite, Durchlauf alle n Takte sobald ein Takt getippt ist)
EFFECTS = [
    ("raumlicht", "ruhig", 0),
    ("nebel", "ruhig", 0),
    ("fackelfeuer", "ruhig", 0),
    ("dungeon-atmen", "ruhig", 0),
    ("waechterauge", "schnell", 0),   # läuft schon im Original im Takt
    ("lauflicht-rot", "schnell", 2),
]

MAX_LAYERS, MAX_COLORS = 2, 6
BLENDS = {"normal": "NORMAL", "add": "ADD", "mask": "MASK"}


class Unsupported(ValueError):
    pass


def _params(layer) -> tuple[str, list[str], list[float]]:
    g = layer.generator
    if g == "gradient":
        return "GRADIENT", layer.colors, [layer.repeat, layer.offset, float(layer.wrap), 0]
    if g == "noise":
        return "NOISE", layer.colors, [layer.scale, layer.flow, layer.contrast, 0]
    if g == "wave":
        return "WAVE", [layer.color], [layer.waves, layer.width, layer.softness, layer.min]
    if g == "chase" and not layer.bounce:
        return "CHASE", [layer.color], [layer.count, layer.length, layer.tail, 0]
    if g == "scanner" and layer.count == 1:
        return "SCANNER", [layer.color], [layer.count, layer.width, layer.tail, 0]
    raise Unsupported(f"Ebene „{g}“ kann das Modul so nicht")


def _f(x: float) -> str:
    s = f"{float(x):.6g}"
    return (s if "." in s or "e" in s else s + ".0") + "f"


def effect_struct(effect: Effect, tap_bars: float) -> str:
    layers = [x for x in effect.layers if x.enabled and x.opacity > 0]
    if not layers or len(layers) > MAX_LAYERS:
        raise Unsupported(f"{len(layers)} Ebenen, möglich sind 1 bis {MAX_LAYERS}")
    if effect.mods or any(x.mods for x in layers):
        raise Unsupported("Modulationen (Musik) gibt es im Modul nicht")
    out = []
    for x in layers:
        if x.direction != "forward" or getattr(x, "flip_on", "off") != "off":
            raise Unsupported("Richtung ändern gibt es im Modul noch nicht")
        if x.blend not in BLENDS:
            raise Unsupported(f"Mischmodus „{x.blend}“ gibt es im Modul noch nicht")
        gen, colors, values = _params(x)
        if len(colors) > MAX_COLORS:
            raise Unsupported(f"höchstens {MAX_COLORS} Farben pro Ebene")
        cols = ", ".join("{%d, %d, %d}" % tuple(int(c[i:i + 2], 16) for i in (1, 3, 5)) for c in colors)
        bars = SYNC_BARS[x.sync] if x.sync != "free" else 0
        tap = tap_bars if x.generator in ("chase", "scanner") else 0
        out.append(f"{{{gen}, {BLENDS[x.blend]}, {_f(x.opacity)}, {_f(x.speed)}, {_f(bars)}, {_f(tap)}, "
                   f"{len(colors)}, {{{cols}}}, {', '.join(_f(v) for v in values)}}}")
    return f"{{{len(layers)}, {_f(effect.brightness)}, {_f(effect.speed)}, {{\n    {(','+chr(10)+'    ').join(out)}}}}}"


def load(key: str) -> Effect:
    return Effect.model_validate_json((APP / "daten" / "effects" / f"{key}.json").read_text(encoding="utf-8"))


def effects_header() -> str:
    structs, metas, infos = [], [], []
    for key, group, tap in EFFECTS:
        fx = load(key)
        try:
            structs.append(f"  // {fx.name}\n  {effect_struct(fx, tap)}")
        except Unsupported as e:
            raise SystemExit(f"Effekt „{fx.name}“: {e}") from e
        metas.append(f"LS {fx.name}@Tempo,,Takt (BPM),,,Eigene Farbe;Farbe;;1;sx=128,c1=0,o1=0")
        colors = [c for x in fx.layers if x.blend != "mask" for c in (getattr(x, "colors", None) or [x.color])]
        infos.append({"key": key, "name": fx.name, "group": group, "colors": colors,
                      "tap": bool(tap) or any(x.sync != "free" for x in fx.layers)})
    lines = ["// Erzeugt von tools/generate.py, nicht von Hand ändern", "#pragma once", '#include "engine.h"', "",
             f'#define LICHT_VERSION "{VERSION}"', "",
             "#ifndef PROGMEM", "#define PROGMEM", "#endif", "", "namespace licht {", "",
             f"constexpr int EFFECT_COUNT = {len(EFFECTS)};", "",
             "const EffectDef EFFECTS[EFFECT_COUNT] PROGMEM = {", ",\n".join(structs), "};", ""]
    lines += [f"const char META_{i}[] PROGMEM = {json.dumps(m, ensure_ascii=False)};" for i, m in enumerate(metas)]
    lines += ["const char* const EFFECT_META[EFFECT_COUNT] = {"
              + ", ".join(f"META_{i}" for i in range(len(metas))) + "};", "",
              'const char EFFECT_JSON[] PROGMEM = R"json('
              + json.dumps(infos, ensure_ascii=False, separators=(",", ":")) + ')json";', "",
              "}  // namespace licht", ""]
    return "\n".join(lines)


def page_html() -> str:
    html = (FIRMWARE / "web" / "licht.html").read_text(encoding="utf-8")
    return "\n".join(line.strip() for line in html.splitlines() if line.strip())


def unpack_page(header: str) -> str:
    """Die Handy-Seite aus dem Text von page_gen.h zurückholen."""
    data = re.search(r"PAGE_GZ\[\] PROGMEM = \{(.*?)\}", header, re.S).group(1)
    return gzip.decompress(bytes(int(x) for x in data.split(","))).decode("utf-8")


def page_header() -> str:
    data = gzip.compress(page_html().encode("utf-8"), 9, mtime=0)
    rows = [", ".join(str(b) for b in data[i:i + 24]) for i in range(0, len(data), 24)]
    return ("// Erzeugt von tools/generate.py aus web/licht.html, nicht von Hand ändern\n#pragma once\n"
            "#include <stddef.h>\n#include <stdint.h>\n\nnamespace licht {\n\n"
            f"constexpr size_t PAGE_GZ_LEN = {len(data)};\n"
            "const uint8_t PAGE_GZ[] PROGMEM = {\n  " + ",\n  ".join(rows) + "};\n\n}  // namespace licht\n")


def main() -> None:
    out = FIRMWARE / "usermod"
    (out / "effects_gen.h").write_text(effects_header(), encoding="utf-8")
    (out / "page_gen.h").write_text(page_header(), encoding="utf-8")
    print(f"{len(EFFECTS)} Effekte, Seite {(out / 'page_gen.h').stat().st_size // 1024} KB Quelltext")


if __name__ == "__main__":
    main()
