"""Formel-Graph im Editor: static/js/formula.js muss genauso rechnen und prüfen wie effects/formula.py (per node)."""

import json
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest

from lichtsteuerung.effects import formula as fm

SRC = Path(__file__).parents[1] / "lichtsteuerung" / "static" / "js" / "formula.js"

# Formeln, die die Werte quer durch alle Funktionen und Rechenzeichen prüfen
FORMULAS = [
    "x + t * 0.2", "wave(x * 3 - t)", "step(x, bass)", "kick * (1 - x)", "noise(x * 4, t)", "noise(x * 6, t) ** 2",
    "step(1 - a * 0.3, rnd) * kick", "dev + t * 0.1", "tri(x * 2 + dev + t)", "-2 ** 2 + x", "2 ** -1 * x",
    "(x - 0.37) % 0.25", "-x % 0.27", "x if x < 0.5 else 1 - x", "1 if bass > 0.5 else 0.2",
    "sin(x * tau) * cos(t) + tan(0.3)", "abs(x - 0.5) + sqrt(x - 0.2) + exp(-x) + log(x + 0.1)",
    "floor(x * 7.3) / 7 + ceil(x * 2.6) / 9 + round(x * 4.2) / 5 + round(2.5) + round(-3.5)",
    "fract(x * 3.3 + t)", "min(x, b) + max(x, a)", "pow(x - 0.5, 1.5)", "clamp(x * 3 - 1) + clamp(x, 0.2) + clamp(x, 0.2, 0.6)",
    "mix(a, b, x)", "smooth(0.2, 0.8, x) + smooth(0.5, 0.5, x)", "noise(x * 9)", "x == 0", "x != 0", "x >= 0.5",
    "(beat + bar + buildup + drop + sec) * 0.1 + bpm / 1000", "f1 + f2 * 2 + f3 * 3 + f4 * 4 + i / n", "mid * high + volume",
    "1_0.5e-1 * x + .5 + 5.", "pi * x / tau", "x ** 0.5 ** 2",
]

# Fehlerhafte Formeln: die Prüfung im Browser muss sie genauso ablehnen
BAD = ["", "x +", "sin", "foo(x)", "Bass * 2", "x and t", "not x", "0 < x < 1", "x // 2", "x[0]", "clamp(x, lo=0)",
       "min(x)", "(x, t)", "True", "x.real", "x = 1", "x & 1", "lambda: 1", "1j", "x " * 300]


def _py(expr: str, var: dict, n: int) -> list[float]:
    names = fm.band_names(expr)
    f = fm.Formula(expr, names)
    v = {k: np.float32(val) for k, val in var.items()}
    idx = np.arange(n)
    v.update(x=np.linspace(0, 1, n, dtype=np.float32), i=idx.astype(np.float32), n=np.float32(n),
             rnd=fm._hash01(idx, 1001), dev=fm._hash01(np.zeros(1, np.int64), 1007)[0])
    for k in fm.VARIABLES:
        v.setdefault(k, np.float32(0))
    for b in names:
        v.setdefault(b, np.float32(0))
    return [float(a) for a in f.eval(v, n)]


@pytest.mark.skipif(not shutil.which("node"), reason="node nicht installiert")
def test_formula_js_matches_python(tmp_path):
    shutil.copy(SRC, tmp_path / "formula.mjs")
    n = 41
    var_sets = [
        {"t": 0.31, "sec": 3.2, "beat": 0.25, "bar": 0.56, "kick": 0.7, "drop": 0.0, "buildup": 0.4, "bpm": 174,
         "a": 0.3, "b": 0.8, "f1": 0.1, "f2": 0.2, "f3": 0.3, "f4": 0.4, "bass": 0.66, "mid": 0.2, "high": 0.9, "volume": 0.5},
        {"t": 7.77, "sec": 99.1, "beat": 0.9, "bar": 0.1, "kick": 0.0, "drop": 1.0, "buildup": 0.0, "bpm": 92,
         "a": 0.9, "b": 0.1, "f1": 1, "f2": 0, "f3": 0.5, "f4": 0.25, "bass": 0.3, "mid": 0.7, "high": 0.0, "volume": 1.0},
    ]
    script = tmp_path / "run.mjs"
    script.write_text(
        "import { compile, finite, slots, hash01, deviceSeed } from './formula.mjs';\n"
        f"const F = {json.dumps(FORMULAS)}, BAD = {json.dumps(BAD)}, SETS = {json.dumps(var_sets)}, N = {n};\n"
        "const out = { vals: [], bad: BAD.map((e) => { const c = compile(e); return c.ok ? null : c.error; }),\n"
        "  seeds: ['adegan-101', 'röhre-2', ''].map(deviceSeed) };\n"
        "for (const vars of SETS) for (const e of F) {\n"
        "  const c = compile(e); if (!c.ok) { out.vals.push(c.error); continue; }\n"
        "  const row = [];\n"
        "  for (let i = 0; i < N; i++) {\n"
        "    const v = { ...vars, x: Math.fround(i / (N - 1)), i, n: N, rnd: hash01(i, 1001), dev: hash01(0, 1007) };\n"
        "    row.push(finite(c.fn(slots(c, v))));\n"
        "  }\n"
        "  out.vals.push(row);\n"
        "}\n"
        "console.log(JSON.stringify(out));\n")
    res = json.loads(subprocess.run(["node", str(script)], capture_output=True, text=True, check=True).stdout)
    k = 0
    for var in var_sets:
        for expr in FORMULAS:
            js = res["vals"][k]
            k += 1
            assert not isinstance(js, str), f"{expr}: {js}"
            py = _py(expr, var, n)
            diff = np.abs(np.array(js) - np.array(py))
            # float32 (Python) gegen float64 (Browser): an Sprungstellen darf ein Pixel kippen
            assert (diff > 2e-3).sum() <= 1, f"{expr}: {js} != {py}"
    for expr, err in zip(BAD, res["bad"]):
        assert err, f"„{expr[:30]}“ müsste abgelehnt werden"
        with pytest.raises(fm.FormulaError):
            fm.Formula(expr, fm.band_names(expr))
    import zlib
    assert res["seeds"] == [zlib.crc32(s.encode()) & 0xFFFF for s in ["adegan-101", "röhre-2", ""]]
