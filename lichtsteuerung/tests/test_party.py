"""„Für Party packen“: Datei für den Party-Player. Ob der Player daraus dasselbe Bild macht, prüft player/tests."""

import json
import operator
import re

import numpy as np
import pytest

from lichtsteuerung import party, party_formula
from lichtsteuerung.app import create_app
from lichtsteuerung.core import Core
from lichtsteuerung.effects import formula as fm
from lichtsteuerung.effects.validate import validate_effect
from lichtsteuerung.models import Device, Psu, Settings

F = np.float32
OPS = {"add": operator.add, "sub": operator.sub, "mul": operator.mul, "div": np.true_divide, "mod": np.mod,
       "pow": np.power, "or": np.logical_or, "and": np.logical_and, "lt": np.less, "le": np.less_equal,
       "gt": np.greater, "ge": np.greater_equal, "eq": np.equal, "ne": np.not_equal, "where": np.where,
       "min": np.minimum, "max": np.maximum, "noise": fm._noise, "neg": np.negative, "f32": lambda v: v,
       "abs": np.abs, "floor": np.floor, "ceil": np.ceil, "round": np.round, "sqrt": np.sqrt, "log": np.log,
       "sin": np.sin, "cos": np.cos, "tan": np.tan, "exp": np.exp}


def run(code, variables, n):
    """Der Player im Kleinen: Schritt für Schritt, jeder in der angegebenen Genauigkeit."""
    done = []

    def get(ref, t=np.float64):
        v = np.float64(ref[0]) if isinstance(ref, list) else done[ref] if isinstance(ref, int) else variables[ref]
        return np.asarray(v).astype(t)
    with np.errstate(all="ignore"):
        for name, single, refs in code["steps"]:
            t = F if single else np.float64
            args = [get(r, t) for r in refs]
            done.append(np.asarray(OPS[name](*args)).astype(t))
        out = np.broadcast_to(get(code["out"]), (n,)).astype(F)
    return np.nan_to_num(out, nan=0.0, posinf=1.0, neginf=0.0)


@pytest.mark.parametrize("expr", [
    "x + t", "wave(x * 3 - t) * bass", "sin(2) * x", "fract(-x * 7.3) ** 1.7", "tri(x * 5 + sec)", "3 ** 2 / 7",
    "smooth(0.2, 0.8, x)", "smooth(a, b, x) + smooth(0.5, 0.5, x)", "clamp(x * 2 - 0.5) + clamp(x, a, 0.6)",
    "1 if x < 0.5 else 0", "(1 if x < 0.5 else 0) * x", "(x if x > bass else 0.3) % 0.21", "(x < 0.3) + (x > 0.7)",
    "(x < 0.6) * (x > 0.2) * 0.9", "step(0.4, x) * step(x, 0.7)", "step(x, 0.7) + step(0.2, 0.7)",
    "noise(x * 8, t) * noise(i) + noise(3, 2)", "mix(0.1, x, b) - mix(x, 1, 0.25)", "pow(x - 0.5, 3)",
    "exp(-(x - 0.5) ** 2 * 40)", "log(x) + sqrt(x - 0.5)", "round(x * 4) / 4 + ceil(x * 3) % 2",
    "abs(sin(x * tau * 2 + sec)) ** 0.5", "max(x, rnd) - min(dev, 0.3)", "-x + +t", "x / 0", "tan(pi * x)",
    "0.4", "bar * 4 == floor(bar * 4)", "gibtesnicht * 3 + n * 0 + i / n", "sin(1 if x < 0.5 else 0)",
])
def test_translated_formula_gives_the_same_numbers(expr):
    n = 200
    names = fm.band_names(expr)
    v = {**{k: F(0.37 + 0.013 * i) for i, k in enumerate(fm.VARIABLES)}, **{k: F(0.61) for k in names},
         "x": np.linspace(0, 1, n, dtype=F), "i": np.arange(n, dtype=F), "n": F(n), "rnd": fm._hash01(np.arange(n), 9)}
    want = fm.Formula(expr, names).eval(v, n)
    code = party_formula.translate(expr)
    json.dumps(code, allow_nan=False)
    np.testing.assert_array_equal(run(code, v, n), want)


def test_formula_that_cannot_be_calculated_is_reported():
    for expr in ("1 / 0", "2 ** 5000", "1e999 * x", "1e999"):
        with pytest.raises(fm.FormulaError):
            party_formula.translate(expr)


def test_same_part_is_only_calculated_once():
    steps = party_formula.translate("sin(x * 3) + sin(x * 3) * bass")["steps"]
    assert [s[0] for s in steps] == ["mul", "sin", "mul", "add"]


def fx(**layer):
    return validate_effect({"name": "Probe", "layers": [layer]})[0]


def test_file_is_complete():
    """Geerbtes ist aufgelöst, Presets sind angewendet, alle Werte stehen drin (der Player kennt keine Standards)."""
    s = Settings()
    s.device_types["roehre"].max_brightness = 0.5
    devices = [
        Device(id="a", host="10.0.0.1", pixel_count=10, type="roehre", psu="netz", groups=["links"]),
        Device(id="b", host=" 10.0.0.2 ", pixel_count=8, psu="weg", current_limit_a=1.5),
        Device(id="b.1", controller="b", pixel_count=3, start=5, groups=["rechts"]),
    ]
    data, problems = party.pack(s, devices, [Psu(id="netz", rated_current_a=10)], [
        ("Ordner › Unter", "probe", [(None, "Probe", fx(generator="chase", mods=[
            {"param": "count", "source": "bass"}, {"param": "speed", "source": "lfo", "sync": "2"}])),
            ("p1", "Langsam", fx(generator="wave", speed=0.1))])])
    assert problems == []
    assert json.loads(json.dumps(data)) == data
    assert [u["id"] for u in data["units"]] == ["a", "b.1"]
    a, seg = data["units"]
    assert (a["cap"], a["kind"], len(a["u"]), a["u"][-1]) == (0.5, "roehre", 10, 1.0)
    assert seg["groups"] == ["rechts"]
    assert [(c["host"], c["psu"], c["limit_ma"], c["parts"]) for c in data["controllers"]] == [
        ("10.0.0.1", "netz", 4000.0, [{"unit": "a", "start": 0}]),
        ("10.0.0.2", None, 1500.0, [{"unit": "b.1", "start": 5}])]
    assert data["psus"] == [{"id": "netz", "budget_ma": 8000.0}]
    e = data["effects"][0]
    assert (e["folder"], [v["preset"] for v in e["variants"]]) == ("Ordner › Unter", [None, "p1"])
    chase = e["variants"][0]["layers"][0]
    count, speed = chase["mods"]
    assert (count["min"], count["max"], count["whole"], count["sync"]) == (1, 20, True, None)
    assert (speed["min"], speed["max"], speed["whole"], speed["sync"]) == (-10, 10, False, 2.0)
    assert chase["tail"] == 0.7 and chase["sync"] is None and chase["cycles"] and chase["moving"]


def test_broken_effect_stays_out(monkeypatch):
    """Rechnet ein Effekt nicht, kommt er nicht mit, der Rest schon."""
    good, bad = fx(generator="wave"), fx(generator="fire")
    real = party.CompiledEffect.render
    monkeypatch.setattr(party.CompiledEffect, "render",
                        lambda self, u, *a, **k: real(self, u, *a, **k) * (np.nan if self.effect is bad else 1))
    dev = [Device(id="a", host="10.0.0.1", pixel_count=10)]
    data, problems = party.pack(Settings(), dev, [], [("", "gut", [(None, "Gut", good), ("p", "Böse", bad)]),
                                                     ("", "bad", [(None, "Kaputt", bad)])])
    assert [(e["id"], len(e["variants"])) for e in data["effects"]] == [("gut", 1)]
    assert len(problems) == 2 and "Böse" in problems[0] and "Kaputt" in problems[1]
    with pytest.raises(party.PartyError):
        party.pack(Settings(), dev, [], [("", "bad", [(None, "Kaputt", bad)])])


def test_no_light_to_play_on_is_reported():
    dev = [Device(id="a", host="10.0.0.1", pixel_count=10, enabled=False)]
    _, problems = party.pack(Settings(), dev, [], [("", "gut", [(None, "Gut", fx(generator="wave"))])])
    assert problems == ["Kein Gerät ist eingeschaltet, der Player hätte nichts zu beleuchten"]


def test_button_in_the_editor(tmp_path):
    """Was der Knopf im Tab System holt. Ohne PIN kommt die Datei nicht heraus."""
    core = Core(tmp_path / "daten", use_git=False)
    core.save_effect({"name": "Mein Effekt", "layers": [{"generator": "wave"}]})
    app, _ = create_app(core)
    c = app.test_client()
    r = c.get("/api/party").get_json()
    assert re.fullmatch(r"party-\d{4}-\d\d-\d\d\.json", r["name"])
    assert r["effects"] == len(r["party"]["effects"]) == len(core.effects.items())
    assert "Mein Effekt" in [e["variants"][0]["name"] for e in r["party"]["effects"]]
    for key in list(core.effects.items()):
        core.delete_effect(key)
    empty = c.get("/api/party")
    assert empty.status_code == 400 and "keinen Effekt" in empty.get_json()["error"]
    core.access.set_pin("1234")
    assert c.get("/api/party", environ_base={"REMOTE_ADDR": "192.168.1.50"}).status_code == 401
