"""Formel-Animation: sichere Auswertung, Rendern, Erkennung „musikreaktiv“, Hinweise."""
import numpy as np
import pytest

from lichtsteuerung.effects import formula as fm
from test_integration import setup  # noqa: F401  (Fixture)
from lichtsteuerung.effects.library import faders_used
from lichtsteuerung.effects.model import Effect
from lichtsteuerung.effects.modulation import ModContext
from lichtsteuerung.effects.render import CompiledEffect


@pytest.mark.parametrize("bad", [
    "__import__('os').system('x')", "().__class__.__bases__", "open('f')", "x[0]", "lambda: 1",
    "[1, 2]", "{'a': 1}", "x.real", "a := 1", "1/0", "sin", "sin(x, 1)", "clamp(x, lo=0)",
    "0 < x < 1", "not x", "x and 1", "'text'", "True", "f'{x}'", "x" * 401, "",
])
def test_rejects_everything_but_math(bad):
    with pytest.raises(fm.FormulaError):
        fm.try_eval(bad)


@pytest.mark.parametrize("ok", [
    "x + t", "wave(x * 3 - t) * bass", "step(x, bass)", "1 if x < 0.5 else 0.2", "noise(x * 6, t) ** 2",
    "clamp(sin(tau * x) * 2)", "mix(0.2, 1, kick)", "max(fract(t), tri(x + dev))", "-x % 1", "sub * 2",
])
def test_accepts_math(ok):
    fm.try_eval(ok)


def test_eval_vectorised_and_safe_numbers():
    f = fm.Formula("x / bass", {"bass"})   # bass = 0 → unendlich, wird abgefangen
    out = f.eval({"x": np.linspace(0, 1, 5, dtype=np.float32), "bass": np.float32(0)}, 5)
    assert out.shape == (5,) and np.isfinite(out).all()
    g = fm.Formula("1 if x < 0.5 else 0")
    assert g.eval({"x": np.array([0.1, 0.9], np.float32)}, 2).tolist() == [1.0, 0.0]


def _render(effect, ctx, n=20, frames=1):
    c = CompiledEffect(Effect.model_validate(effect))
    for _ in range(frames):
        c.advance(1 / 60, ctx)
    return c.render(np.linspace(0, 1, n, dtype=np.float32), 5)


def test_formula_layer_reacts_to_bands_and_kick():
    eff = {"name": "T", "layers": [{"generator": "formula", "colors": ["#ffffff"], "color": "0", "bright": "step(x, bass)"}]}
    half = _render(eff, ModContext(levels={"bass": 0.5, "mid": 0, "high": 0, "volume": 0}))
    assert half[:8].max() > 0.9 and half[12:].max() == 0
    eff["layers"][0]["bright"] = "kick"
    on = _render(eff, ModContext(triggers=frozenset({"beat"})))
    assert on.min() > 0.9
    # Eigenes Band unter seiner ID
    eff["layers"][0]["bright"] = "sub"
    assert _render(eff, ModContext(levels={"sub": 1.0})).min() > 0.9
    assert _render(eff, ModContext()).max() == 0


def test_formula_devices_differ_with_dev():
    c = CompiledEffect(Effect.model_validate({"name": "T", "layers": [
        {"generator": "formula", "colors": ["#ffffff"], "color": "0", "bright": "dev"}]}))
    c.advance(1 / 60, ModContext())
    u = np.linspace(0, 1, 4, dtype=np.float32)
    assert c.render(u, 1)[0, 0] != c.render(u, 2)[0, 0]


def test_music_and_faders_detection(tmp_path):
    from lichtsteuerung.datastore import DataStore
    from lichtsteuerung.effects.library import EffectLibrary
    lib = EffectLibrary(DataStore(tmp_path / "d", use_git=False))
    calm = {"name": "Ruhig", "layers": [{"generator": "formula", "color": "x + t", "bright": "wave(x - t) * f2"}]}
    loud = {"name": "Laut", "layers": [{"generator": "formula", "color": "x", "bright": "step(x, bass)"}]}
    lib.save(Effect.model_validate(calm), "ruhig")
    lib.save(Effect.model_validate(loud), "laut")
    info = {e["id"]: e for e in lib.list()}
    assert info["ruhig"]["audio"] is False and info["laut"]["audio"] is True
    assert faders_used(Effect.model_validate(calm)) == [2]
    assert info["pegelbalken"]["audio"] is True   # mitgelieferter Formel-Effekt


def test_unknown_formula_name_warns(setup):
    core, c, _ = setup
    r = c.post("/api/draft", json={"target": "*", "effect": {"name": "T", "layers": [
        {"generator": "formula", "color": "x", "bright": "bas * 2"}]}})
    assert r.status_code == 200
    assert any("„bas“" in w for w in r.json["warnings"])
    bad = c.post("/api/draft", json={"target": "*", "effect": {"name": "T", "layers": [
        {"generator": "formula", "color": "x", "bright": "x.real"}]}})
    assert bad.status_code == 400 and "nicht erlaubt" in bad.json["error"]


def test_reference_in_prompt():
    from lichtsteuerung.effects.docs import reference_markdown
    doc = reference_markdown()
    assert "Generator `formula`" in doc and "`kick`" in doc and "`noise()`" in doc
