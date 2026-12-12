"""Farbauswahl (static/js/colorpick.js): Farbrechnung und Verläufe, per node."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

SRC = Path(__file__).parents[1] / "lichtsteuerung" / "static" / "js" / "colorpick.js"


@pytest.mark.skipif(not shutil.which("node"), reason="node nicht installiert")
def test_color_math(tmp_path):
    shutil.copy(SRC, tmp_path / "colorpick.mjs")
    script = tmp_path / "run.mjs"
    script.write_text(
        "import { hexToRgb, rgbToHex, rgbToHsv, hsvToRgb, mix, colorAt, gradientCss, GRADIENTS } from './colorpick.mjs';\n"
        "const round = (hex) => rgbToHex(...hsvToRgb(...rgbToHsv(...hexToRgb(hex))));\n"
        "console.log(JSON.stringify({\n"
        "  rgb: hexToRgb('#ff7a30'), bad: hexToRgb('rot'), hex: rgbToHex(255, 122.4, -3),\n"
        "  hsvRed: rgbToHsv(255, 0, 0), blue: rgbToHex(...hsvToRgb(240, 1, 1)),\n"
        "  rounds: ['#ff7a30', '#123456', '#ffffff', '#000000', '#9933ff'].map(round),\n"
        "  mid: mix('#000000', '#ffffff', 0.5), at: [colorAt(['#ff0000', '#0000ff'], 0), colorAt(['#ff0000', '#0000ff'], 1),"
        " colorAt(['#ff0000', '#00ff00', '#0000ff'], 0.5)],\n"
        "  css: gradientCss(['#000000', '#ffffff']), one: gradientCss(['#123456']),\n"
        "  presets: GRADIENTS.every(([n, g]) => n && g.length >= 2 && g.every((c) => hexToRgb(c))),\n"
        "}));\n")
    out = json.loads(subprocess.run(["node", str(script)], capture_output=True, text=True, check=True).stdout)
    assert out["rgb"] == [255, 122, 48] and out["bad"] is None and out["hex"] == "#ff7a00"
    assert out["hsvRed"] == [0, 1, 1] and out["blue"] == "#0000ff"
    assert out["rounds"] == ["#ff7a30", "#123456", "#ffffff", "#000000", "#9933ff"]   # hin und zurück ohne Verlust
    assert out["mid"] == "#808080" and out["at"] == ["#ff0000", "#0000ff", "#00ff00"]
    assert out["css"] == "linear-gradient(90deg, #000000, #ffffff)" and out["one"] == "#123456"
    assert out["presets"]
