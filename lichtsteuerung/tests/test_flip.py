"""Lauflichter wechseln auf Schläge die Richtung (flip_on): stetig, im Takt, mit Zufall und Rückweg."""

import numpy as np
import pytest

from lichtsteuerung.effects.library import faders_used, profile_sources
from lichtsteuerung.effects.model import Effect
from lichtsteuerung.effects.modulation import ModContext
from lichtsteuerung.effects.render import CompiledEffect, comet

KICK = ModContext(triggers=frozenset({"kick_hit"}))
QUIET = ModContext()
U = np.linspace(0, 1, 144, dtype=np.float32)


def comp(**layer):
    return CompiledEffect(Effect(name="t", layers=[{"generator": "chase", "speed": 0.5, **layer}]))


def steps(c, n, ctx=QUIET, dt=0.02):
    for _ in range(n):
        c.advance(dt, ctx)
    return c.gens[0].phase


def test_kick_reverses_and_next_kick_turns_back():
    c = comp(flip_on="kick_hit", flip_min=0)
    p0 = steps(c, 10)
    assert p0 > 0
    c.advance(0.02, KICK)
    p1 = steps(c, 10)
    assert p1 < p0            # läuft jetzt zurück
    c.advance(0.02, KICK)
    assert steps(c, 10) > p1  # und wieder vorwärts


def test_position_continuous_on_flip():
    c = comp(flip_on="kick_hit", flip_min=0, speed=2.0)
    steps(c, 20)
    before = c.render(U, 1).max(axis=1)
    c.advance(0.001, KICK)
    after = c.render(U, 1).max(axis=1)
    assert np.argmax(after) == pytest.approx(np.argmax(before), abs=1)   # Kopf bleibt, wo er war


def test_tail_follows_after_reversal():
    c = comp(flip_on="kick_hit", flip_min=0, length=0.3, tail=1.0, speed=0.5)
    steps(c, 40)   # Kopf bei 0.4
    c.advance(0.02, KICK)
    steps(c, 30)   # 0.3 zurück: ganzer Schweif liegt jetzt auf der anderen Seite
    a = c.render(U, 1).max(axis=1)
    head = c.gens[0].phase % 1.0
    assert a[U > head + 0.05].sum() > 3 * a[U < head - 0.05].sum()


def test_comet_mirror_keeps_old_trail():
    # Direkt nach dem Wechsel sieht das Licht aus wie vorher (Schweif liegt noch hinter dem alten Weg)
    before = comet(U, 0.5, 0.3, 1.0, 1.0, True)
    turned = comet(U, 0.5, 0.3, 1.0, -1.0, True, since=0.0)
    away = np.abs(U - 0.5) > 0.01   # bis auf die weiche Vorderkante
    assert np.allclose(before[away], turned[away], atol=0.02)


def test_min_gap_ignores_fast_kicks():
    c = comp(flip_on="kick_hit", flip_min=2)   # 2 Beats bei 120 BPM = 1 s
    c.advance(0.02, KICK)   # erster Schlag: flip_beats startet unendlich, zählt also
    assert c.gens[0].flipdir == -1
    steps(c, 10)
    c.advance(0.02, KICK)   # zu früh
    assert c.gens[0].flipdir == -1
    steps(c, 50)
    c.advance(0.02, KICK)
    assert c.gens[0].flipdir == 1


def test_chance_zero_never_flips():
    c = comp(flip_on="kick_hit", flip_min=0, flip_chance=0)
    for _ in range(20):
        c.advance(0.1, KICK)
    assert c.gens[0].flipdir == 1


def test_level_source_counts_once_per_hit():
    c = comp(flip_on="bass", flip_level=0.6, flip_min=0)
    loud = ModContext(levels={"bass": 0.9, "volume": 0.5})
    soft = ModContext(levels={"bass": 0.3, "volume": 0.5})
    steps(c, 5, loud)   # bleibt laut: nur ein Wechsel
    assert c.gens[0].flipdir == -1
    steps(c, 2, soft)
    steps(c, 2, loud)
    assert c.gens[0].flipdir == 1


def test_flip_max_returns_on_its_own():
    c = comp(flip_on="kick_hit", flip_min=1, flip_max=2)
    c.advance(0.02, KICK)
    assert c.gens[0].flipdir == -1
    steps(c, 60)   # 1,2 s = 2,4 Beats ohne Schlag
    assert c.gens[0].flipdir == 1


def test_sync_stays_on_beat_tempo_without_jump():
    c = comp(flip_on="kick_hit", flip_min=0, sync="1")   # ein Durchlauf pro Takt
    c.advance(0.02, ModContext(beat_pos=1.0))
    p0 = c.gens[0].phase
    c.advance(0.02, ModContext(beat_pos=1.0, triggers=frozenset({"kick_hit"})))
    assert c.gens[0].phase == pytest.approx(p0)   # kein Sprung
    c.advance(0.02, ModContext(beat_pos=2.0))
    assert c.gens[0].phase == pytest.approx(p0 - 0.25)   # ein Beat = ¼ Durchlauf, jetzt rückwärts


def test_turning_option_off_restores_direction_smoothly():
    c = comp(flip_on="kick_hit", flip_min=0)
    c.advance(0.02, KICK)
    p = steps(c, 5)
    off = CompiledEffect(Effect(name="t", layers=[{"generator": "chase", "speed": 0.5}]), c)
    off.advance(0.02, QUIET)
    assert off.gens[0].flipdir == 1 and off.gens[0].phase > p


@pytest.mark.parametrize("gen", ["scanner", "meteor", "juggle", "theater", "formula"])
def test_other_runners_flip(gen):
    c = CompiledEffect(Effect(name="t", layers=[{"generator": gen, "flip_on": "kick_hit", "flip_min": 0}]))
    p0 = steps(c, 10)
    c.advance(0.02, KICK)
    assert steps(c, 10) < p0
    assert c.render(U, 3).max() > 0


def test_meteor_trail_keeps_fading_backwards():
    c = CompiledEffect(Effect(name="t", layers=[{"generator": "meteor", "flip_on": "kick_hit", "flip_min": 0}]))
    steps(c, 30)
    c.render(U, 3)
    c.advance(0.02, KICK)
    for _ in range(30):
        c.advance(0.02, QUIET)
        a = c.render(U, 3).max(axis=1)
    assert (a > 0.5).sum() < 40   # Schweif verglimmt auch rückwärts


def test_sources_listed_for_profile_and_faders():
    e = Effect(name="t", layers=[{"generator": "chase", "flip_on": "sub"},
                                 {"generator": "scanner", "flip_on": "fader2"}])
    assert profile_sources(e)["bands"] == ["sub"]
    assert faders_used(e) == [2]


def test_invalid_source_rejected():
    with pytest.raises(ValueError):
        Effect(name="t", layers=[{"generator": "chase", "flip_on": "lfo"}])
