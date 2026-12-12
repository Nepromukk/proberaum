"""Abschnitts-Quellen (Drop läuft …) und Umkehren an Modulationen."""

import pytest

from lichtsteuerung.effects.model import MOD_SOURCE_LABELS, Effect, Modulation, compact
from lichtsteuerung.effects.modulation import SECTION_SOURCES, ModContext, ModState
from lichtsteuerung.models import AudioBand


def run(mod, sections, dt=0.05):
    st = ModState(mod)
    return [st.step(dt, ModContext(section=s)) for s in sections]


def test_section_source_is_one_only_in_that_section():
    m = Modulation(param="opacity", source="sec_drop", attack=0, release=0)
    assert run(m, ["normal", "drop", "drop", "breakdown"]) == [0.0, 1.0, 1.0, 0.0]


def test_invert_means_not_drop():
    m = Modulation(param="opacity", source="sec_drop", attack=0, release=0, invert=True)
    assert run(m, ["breakdown", "drop", "quiet", ""]) == [1.0, 0.0, 1.0, 1.0]


def test_invert_keeps_attack_and_release():
    m = Modulation(param="opacity", source="sec_drop", attack=0, release=1, invert=True)
    out = run(m, ["normal"] * 40 + ["drop"] * 4)
    assert out[39] > 0.95          # nach 2 s ohne Drop fast voll
    assert 0.5 < out[-1] < out[39]  # im Drop klingt es weich ab, nicht schlagartig


def test_invert_on_impulse():
    m = Modulation(param="opacity", source="beat", attack=0, release=0.2, invert=True)
    st = ModState(m)
    assert st.step(0.05, ModContext()) == 1.0
    assert st.step(0.05, ModContext(triggers=frozenset({"beat"}))) == pytest.approx(0.0)


def test_all_section_sources_have_labels_and_are_reserved():
    for s in SECTION_SOURCES:
        assert s in MOD_SOURCE_LABELS
        with pytest.raises(ValueError):
            AudioBand(id=s, name="x", lo_hz=20, hi_hz=200)


def test_invert_default_stays_out_of_compact_json():
    e = Effect(name="t", layers=[{"generator": "gradient", "mods": [{"param": "opacity", "source": "sec_drop"}]}])
    assert "invert" not in compact(e)["layers"][0]["mods"][0]
    e2 = Effect(name="t", layers=[{"generator": "gradient",
                                   "mods": [{"param": "opacity", "source": "sec_drop", "invert": True}]}])
    assert compact(e2)["layers"][0]["mods"][0]["invert"] is True
