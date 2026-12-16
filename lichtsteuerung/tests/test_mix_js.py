"""Ebenen-Streifen, Mischmodus-Vorschau und Pixel-Lupe im Editor: static/js/mix.js muss aus den Ebenen-Daten der
Engine (device_layers) dasselbe Ergebnis mischen wie CompiledEffect.render (per node)."""

import json
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest

from lichtsteuerung.effects.model import Effect
from lichtsteuerung.effects.modulation import ModContext
from lichtsteuerung.effects.render import CompiledEffect
from lichtsteuerung.engine import device_layers

SRC = Path(__file__).parents[1] / "lichtsteuerung" / "static" / "js" / "mix.js"

EFFECT = {"name": "Mix", "brightness": 0.9, "layers": [
    {"generator": "gradient", "colors": ["#ff0000", "#0000ff"], "opacity": 0.8},
    {"generator": "wave", "color": "#00ff80", "blend": "add", "opacity": 0.5, "waves": 3, "softness": 0.6},
    {"generator": "gradient", "colors": ["#ffffff", "#ffaa00"], "blend": "multiply", "opacity": 0.7},
    {"generator": "formula", "colors": ["#ffffff"], "color": "0", "bright": "x", "blend": "mask", "opacity": 0.9},
    {"generator": "wave", "color": "#ffffff", "blend": "add", "enabled": False},
    {"generator": "formula", "colors": ["#3060ff"], "color": "x", "bright": "step(0.5, x)", "blend": "normal", "opacity": 0.6},
]}


def _layers():
    c = CompiledEffect(Effect.model_validate(EFFECT))
    c.advance(0.37, ModContext())
    u = np.linspace(0, 1, 30, dtype=np.float32)
    cap: list = []
    out = c.render(u, 1234, cap)
    return c, out, cap


def test_capture_lists_every_layer_and_leaves_result_alone():
    c, out, cap = _layers()
    assert len(cap) == len(c.gens) == 6
    assert [x[3] for x in cap] == ["normal", "add", "multiply", "mask", "add", "normal"]
    assert cap[4][4] is False and cap[4][1].max() > 0      # stumme Ebene: gerechnet, aber nicht gemischt
    u = np.linspace(0, 1, 30, dtype=np.float32)
    np.testing.assert_allclose(out, c.render(u, 1234), atol=1e-6)
    dl = device_layers("r1", cap, c.brightness)
    assert dl["dev"] == "r1" and dl["n"] == 30 and dl["br"] == 0.9 and len(dl["L"]) == 6
    assert dl["L"][1]["o"] == 0.5 and dl["L"][1]["b"] == "add" and dl["L"][4]["e"] is False


@pytest.mark.skipif(not shutil.which("node"), reason="node nicht installiert")
def test_mix_js_matches_render(tmp_path):
    c, out, cap = _layers()
    dl = device_layers("r1", cap, c.brightness)
    # „allein“ wie layer_strips: Farbe · Deckung · Deckkraft (Maske weiß), mal Helligkeit
    alone = []
    for rgb, a, op, blend, _ in cap:
        a = np.asarray(a) * op
        col = np.repeat((rgb.max(axis=1) * a)[:, None], 3, axis=1) if blend == "mask" else rgb * a[:, None]
        alone.append(np.clip(col * c.brightness, 0, 1))
    shutil.copy(SRC, tmp_path / "mix.mjs")
    script = tmp_path / "run.mjs"
    script.write_text(
        "import { decodeLayers, alone, mixUpTo } from './mix.mjs';\n"
        f"const D = decodeLayers({json.dumps(dl)});\n"
        "const out = { top: [...mixUpTo(D, D.L.length - 1)], alone: D.L.map((_, k) => [...alone(D, k)]),\n"
        "  upto: D.L.map((_, k) => [...mixUpTo(D, k)]), asAdd: [...mixUpTo(D, 2, { b: 'add', e: true })],\n"
        "  muted: [...mixUpTo(D, 4, { e: true })] };\n"
        "console.log(JSON.stringify(out));\n")
    res = json.loads(subprocess.run(["node", str(script)], capture_output=True, text=True, check=True, timeout=30).stdout)
    tol = 0.03   # Farben kommen mit 8 Bit (Gamma 2.2) an
    np.testing.assert_allclose(np.array(res["top"]).reshape(-1, 3), out, atol=tol)
    for k, a in enumerate(alone):
        np.testing.assert_allclose(np.array(res["alone"][k]).reshape(-1, 3), a, atol=tol)
    # „bis hier“ = Effekt nur aus den Ebenen 0..k
    u = np.linspace(0, 1, 30, dtype=np.float32)
    for k in range(len(cap)):
        part = CompiledEffect(Effect.model_validate({**EFFECT, "layers": EFFECT["layers"][:k + 1]}))
        part.advance(0.37, ModContext())
        np.testing.assert_allclose(np.array(res["upto"][k]).reshape(-1, 3), part.render(u, 1234), atol=tol)
    # Mischmodus-Vorschau: Ebene 3 (multiply) als „Addieren“, stumme Ebene 5 als „aktiv“
    for key, k, patch in (("asAdd", 2, {"blend": "add"}), ("muted", 4, {"enabled": True})):
        lay = [dict(x) for x in EFFECT["layers"][:k + 1]]
        lay[k].update(patch)
        alt = CompiledEffect(Effect.model_validate({**EFFECT, "layers": lay}))
        alt.advance(0.37, ModContext())
        np.testing.assert_allclose(np.array(res[key]).reshape(-1, 3), alt.render(u, 1234), atol=tol)
