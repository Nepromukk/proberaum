"""Strobo: Tempo, Blitzdauer, Streifenbreite, Anzahl, Unschärfe, Takt."""

import json

import numpy as np
import pytest

from lichtsteuerung.datastore import DataStore
from lichtsteuerung.effects.library import BUILTIN, EffectLibrary
from lichtsteuerung.effects.model import StrobeLayer
from lichtsteuerung.effects.modulation import ModContext
from lichtsteuerung.effects.render import GENERATORS

U = np.linspace(0, 1, 200, dtype=np.float32)
DT = 1 / 60


def run(seconds=0.99, bpm=120.0, seed=1, **kw):
    """Liste (Blitznummer, Alpha) pro Bild bei 60 Bildern/s. Knapp unter der vollen Sekunde,
    damit der Blitz genau am Ende nicht mitzählt."""
    g = GENERATORS["strobe"](StrobeLayer(**kw))
    out = []
    for i in range(int(seconds / DT)):
        t = (i + 1) * DT
        g.update(DT, ModContext(beat_pos=t * bpm / 60, bpm=bpm))
        out.append((g.flash, g.render(U, seed)[1].copy()))
    return out


def flashes(frames):
    lit = [k for k, a in frames if a.max() > 0]
    return len(set(lit)), len(lit)


def test_rate_and_duration():
    n, frames = flashes(run(speed=10, duration=0.03))
    assert n == 10 and frames == 20           # 30 ms = 2 Bilder je Blitz
    n, frames = flashes(run(speed=10, duration=0.005))
    assert n == 10 and frames == 10           # kürzer als ein Bild: trotzdem genau eins


def test_duration_never_longer_than_half_the_pause():
    n, frames = flashes(run(speed=20, duration=0.5))
    assert n == 20 and frames <= 2 * 20       # bei 20 Hz höchstens 25 ms an, sonst Dauerlicht
    assert any(a.max() == 0 for _, a in run(speed=20, duration=0.5))


def test_even_stripes_width_and_count():
    a = next(a for _, a in run(speed=5, count=3, width=0.1, random=False) if a.max() > 0)
    assert (a > 0).mean() == pytest.approx(0.3, abs=0.02)
    for c in (1 / 6, 0.5, 5 / 6):              # gleichmäßig verteilt
        assert a[int(c * 199)] == 1.0


def test_blur_softens_edges():
    hard = next(a for _, a in run(speed=5, width=0.4, random=False) if a.max() > 0)
    soft = next(a for _, a in run(speed=5, width=0.4, blur=1.0, random=False) if a.max() > 0)
    assert set(np.unique(hard)) <= {0.0, 1.0}
    mid = soft[(soft > 0) & (soft < 1)]
    assert len(mid) > 20 and soft.max() == pytest.approx(1.0, abs=0.01)


def test_random_positions_change_per_flash_and_device():
    frames = [a for _, a in run(speed=10, count=1, width=0.1) if a.max() > 0]
    centers = {int(np.argmax(a)) for a in frames}
    assert len(centers) > 5                    # springt herum
    for a in frames:                           # bleibt ganz auf dem Gerät
        assert (a > 0).mean() == pytest.approx(0.1, abs=0.02)
    other = [a for _, a in run(speed=10, count=1, width=0.1, seed=2) if a.max() > 0]
    assert any(int(np.argmax(x)) != int(np.argmax(y)) for x, y in zip(frames, other))


def test_full_width_lights_whole_device():
    a = next(a for _, a in run(speed=5) if a.max() > 0)
    assert a.min() == 1.0


def test_synced_flashes_per_beat():
    n, _ = flashes(run(seconds=1.99, bpm=120, sync="1/4", speed=2, duration=0.02))
    assert n == 8                              # 4 Beats × 2 = Achtel


def test_colors_cycle_per_flash():
    g = GENERATORS["strobe"](StrobeLayer(colors=["#ff0000", "#0000ff"], speed=10))
    seen = set()
    for i in range(30):
        g.update(DT, ModContext())
        rgb, a = g.render(U, 1)
        if a.max() > 0:
            seen.add(tuple(np.round(rgb[0], 2)))
    assert len(seen) == 2


def test_new_builtins_reach_existing_data_once(tmp_path):
    store = DataStore(tmp_path / "d", use_git=False)
    lib = EffectLibrary(store)
    assert lib.exists("strobo")
    # Alter Datenordner ohne beispiele.json und ohne die neuen Strobo-Beispiele
    (store.path / "beispiele.json").unlink()
    for k in ("strobo", "strobo-streifen", "drop-strobo"):
        (store.path / "effects" / f"{k}.json").unlink()
    lib.delete("glut")
    lib = EffectLibrary(store)
    assert lib.exists("strobo") and lib.exists("drop-strobo")   # neu: nachgeliefert
    assert not lib.exists("glut")                                # altes, gelöschtes Beispiel bleibt weg
    lib.delete("strobo")
    assert not EffectLibrary(store).exists("strobo")             # und neue kommen auch nur einmal
    offered = json.loads((store.path / "beispiele.json").read_text(encoding="utf-8"))
    assert set(offered["effects"]) == {p.stem for p in BUILTIN.glob("*.json")}
    assert "scenes" not in offered or "party" in offered["scenes"]
