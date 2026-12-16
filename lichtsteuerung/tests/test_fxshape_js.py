"""Formbilder im Effekt-Editor: static/js/shapemath.js muss für Welle, Lauflicht, Scanner, Farbverlauf, Strobo und
Pulsringe dasselbe auf die Röhre legen wie die Ebenen-Arten in effects/render.py (per node)."""

import json
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest

from lichtsteuerung.effects.model import Effect
from lichtsteuerung.effects.modulation import ModContext
from lichtsteuerung.effects.render import CompiledEffect, hash01, transform_u

JS = Path(__file__).parents[1] / "lichtsteuerung" / "static" / "js"

LAYERS = [
    {"generator": "wave", "color": "#00ff80", "waves": 2.5, "width": 0.3, "softness": 0.4, "min": 0.1, "speed": 0.7},
    {"generator": "wave", "color": "#00ff80", "waves": 1, "width": 0.7, "softness": 0, "direction": "center_out"},
    {"generator": "chase", "color": "#ff8000", "count": 3, "length": 0.2, "tail": 0.6, "speed": 0.45},
    {"generator": "chase", "color": "#ff8000", "count": 2, "length": 0.3, "tail": 0.3, "speed": 0.8, "bounce": True,
     "direction": "backward"},
    {"generator": "scanner", "color": "#ff1040", "width": 0.1, "tail": 0.7, "speed": 0.35, "count": 2},
    {"generator": "scanner", "color": "#ff1040", "width": 0.05, "tail": 0.4, "speed": -0.5, "direction": "center_in"},
    {"generator": "gradient", "colors": ["#ff0000", "#00ff00", "#0000ff"], "repeat": 1.7, "offset": 0.2, "speed": 0.3,
     "wrap": True},
    {"generator": "gradient", "colors": ["#ff0000", "#0000ff"], "repeat": 2.3, "offset": 0.1, "speed": -0.2},
    {"generator": "ripple", "colors": ["#ffffff"], "trigger": "time", "rate": 3, "speed": 0.9, "width": 0.08, "life": 1.5},
    {"generator": "ripple", "colors": ["#ffffff"], "trigger": "time", "rate": 2, "origin": "center", "speed": 0.6},
]
N = 61
SEED = 4321


def _python():
    gens = []
    for part in (LAYERS[:5], LAYERS[5:]):   # höchstens 8 Ebenen je Effekt
        c = CompiledEffect(Effect.model_validate({"name": "Form", "layers": part}))
        for _ in range(9):
            c.advance(0.137, ModContext())
        gens += c.gens
    u = np.linspace(0, 1, N, dtype=np.float32)
    out = []
    for g in gens:
        _, a = g.render(transform_u(u, g.p.direction), SEED)
        p = {k: getattr(g.p, k) for k in vars(g.p) if k != "mods"}
        info = g.info()
        out.append({"p": p, "ph": g.phase, "a": np.asarray(a, float).tolist(), "rings": (info or {}).get("r")})
    return gens, out


@pytest.mark.skipif(not shutil.which("node"), reason="node nicht installiert")
def test_shape_math_matches_render(tmp_path):
    gens, cases = _python()
    assert cases[8]["rings"], "Pulsringe: Ringe gerade jetzt fehlen in info()"
    for name in ("shapemath.js", "formula.js"):
        shutil.copy(JS / name, tmp_path / name)
    (tmp_path / "package.json").write_text('{"type": "module"}')
    script = tmp_path / "run.js"
    script.write_text(
        "import * as S from './shapemath.js';\n"
        f"const cases = {json.dumps(cases)};\n"
        f"const n = {N}, seed = {SEED};\n"
        "const res = cases.map(({p, ph, rings}) => {\n"
        "  const U = S.tubeU(n, p.direction), cols = (p.colors || []).map((h) => [1, 2, 3].map((k) => parseInt(h.slice(2*k-1, 2*k+1), 16) / 255));\n"
        "  return [...U].map((u) => {\n"
        "    if (p.generator === 'wave') return S.waveAlpha(u, p, ph);\n"
        "    if (p.generator === 'chase') return S.chaseAlpha(u, p, ph, n);\n"
        "    if (p.generator === 'scanner') return S.scannerAlpha(u, p, ph, p.speed >= 0 ? 1 : -1);\n"
        "    if (p.generator === 'gradient') return S.gradientRgb(u, p, ph, cols);\n"
        "    if (p.generator === 'ripple') return S.rippleAt(u, p, rings, seed).a;\n"
        "  });\n"
        "});\n"
        "const hash = [[0, 5, 0], [7, 5, 4321], [123, 5, 65535], [40000, 9, 17]].map(([i, j, s]) => S.hash3(i, j, s));\n"
        "const strobe = [...S.tubeU(n, 'forward')].map((u) => S.strobeAlpha(u, {count: 3, width: 0.2, blur: 0.4}));\n"
        "console.log(JSON.stringify({res, hash, strobe}));\n")
    out = json.loads(subprocess.run(["node", str(script)], cwd=tmp_path, capture_output=True, text=True, check=True,
                                    timeout=30).stdout)
    u = np.linspace(0, 1, N, dtype=np.float32)
    for k, (case, got) in enumerate(zip(cases, out["res"])):
        if case["p"]["generator"] == "gradient":
            rgb, _ = gens[k].render(transform_u(u, case["p"]["direction"]), SEED)
            np.testing.assert_allclose(np.array(got), rgb, atol=1e-4, err_msg=f"Ebene {k}")
        else:
            np.testing.assert_allclose(np.array(got), case["a"], atol=1e-4, err_msg=f"Ebene {k} ({case['p']['generator']})")
    want = [float(hash01(np.array([i]), np.array([j]), s)[0]) for i, j, s in ((0, 5, 0), (7, 5, 4321), (123, 5, 65535), (40000, 9, 17))]
    np.testing.assert_allclose(out["hash"], want, atol=1e-6)
    # Strobo: Streifenbild eines Blitzes (gleichmäßig verteilt) wie Strobe.render
    st = CompiledEffect(Effect.model_validate({"name": "S", "layers": [
        {"generator": "strobe", "count": 3, "width": 0.2, "blur": 0.4, "random": False, "speed": 2}]}))
    st.advance(0.01, ModContext())
    _, a = st.gens[0].render(u, SEED)
    np.testing.assert_allclose(out["strobe"], a, atol=1e-4)


def test_ripple_info_lists_rings_with_age():
    c = CompiledEffect(Effect.model_validate({"name": "R", "layers": [
        {"generator": "ripple", "trigger": "time", "rate": 4, "life": 2}]}))
    for _ in range(10):
        c.advance(0.1, ModContext())
    rings = c.info()["layers"][0]["v"]["r"]
    assert len(rings) == 4
    ages = [a for a, _ in rings]
    assert ages == sorted(ages, reverse=True) and 0 <= ages[-1] < 0.3
    assert [k for _, k in rings] == [0, 1, 2, 3]
