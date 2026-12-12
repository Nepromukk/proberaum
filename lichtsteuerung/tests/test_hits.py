"""Treffer-Erkennung: Kick und Snare an synthetischem DnB, Einsätze, Impulse für die Effekte."""

import numpy as np
import pytest

from audiogen import SR, neuro, track
from lichtsteuerung.audio.analysis import HOP, Analyzer
from lichtsteuerung.audio.hits import HitDetector, jump_db
from lichtsteuerung.effects.model import Modulation
from lichtsteuerung.effects.modulation import ModContext, ModState
from lichtsteuerung.models import AudioBand, AudioSettings


def run(sig, **settings):
    a = Analyzer(SR, AudioSettings(**settings))
    a.hits.recent = __import__("collections").deque(maxlen=10_000)
    for i in range(0, len(sig) - HOP, HOP):
        a.process(sig[i:i + HOP])
    return a


def score(a, name, truth, tol=0.04):
    hits = np.array([t for t, k in a.hits.recent if k == name])
    truth = np.array(truth)
    found = sum(1 for g in truth if len(hits) and np.min(np.abs(hits - g)) < tol)
    correct = sum(1 for h in hits if np.min(np.abs(truth - h)) < tol)
    return found / len(truth), (correct / len(hits) if len(hits) else 0.0)


def neuro_truth(bpm, seconds):
    beat = 60 / bpm
    kicks, snares, b = [], [], 0
    while b * beat < seconds:
        if b % 4 == 0:
            kicks.append(b * beat)
        if b % 4 == 2:
            kicks.append((b + 0.5) * beat)
        if b % 4 in (1, 3):
            snares.append(b * beat)
        b += 1
    return kicks, snares


def test_kick_and_snare_on_dnb_track():
    sig, drop_t, bd_start = track(bpm=174)
    beat = 60 / 174
    kicks = [b * beat for b in range(32 * 4) if b % 4 in (0, 2) and not bd_start <= b * beat < drop_t]
    snares = [b * beat for b in range(32 * 4) if b % 4 in (1, 3) and not bd_start <= b * beat < drop_t]
    a = run(sig)
    rk, pk = score(a, "kick_hit", kicks)
    rs, ps = score(a, "snare_hit", snares)
    assert rk >= 0.95 and pk >= 0.9, (rk, pk)
    assert rs >= 0.95 and ps >= 0.9, (rs, ps)
    assert a.snapshot().hits["kick_hit"] == len([1 for _, k in a.hits.recent if k == "kick_hit"])


def test_kick_under_reese_bass_and_snare_not_fooled_by_hats():
    """Neurofunk: lauter Reese-Bass über den Kicks, Achtel-Hi-Hats zwischen den Snares."""
    sig = neuro(bpm=185, seconds=30, reese=0.6)
    kicks, snares = neuro_truth(185, 30)
    a = run(sig)
    rk, pk = score(a, "kick_hit", kicks)
    rs, ps = score(a, "snare_hit", snares)
    assert rk >= 0.75 and pk >= 0.85, (rk, pk)
    assert rs >= 0.95 and ps >= 0.85, (rs, ps)


def test_sensitivity_changes_how_many_hits():
    sig = neuro(bpm=185, seconds=20, reese=1.0)
    low = run(sig, kick_sensitivity=0.0).snapshot().hits["kick_hit"]
    high = run(sig, kick_sensitivity=1.0).snapshot().hits["kick_hit"]
    assert high > low
    assert jump_db(2.5, 1.0) < jump_db(2.5, 0.5) < jump_db(2.5, 0.0)


def test_silence_gives_no_hits():
    a = run(np.zeros(SR * 3, np.float32))
    assert a.snapshot().hits == {"kick_hit": 0, "snare_hit": 0, "hihat_on": 0, "vocal_on": 0}


def test_role_entry_after_quiet_part():
    h = HitDetector(SR)
    x = np.zeros(HOP, np.float32)
    dt = HOP / SR
    t = 0.0
    on = {"hihat": True, "vocal": False}

    def feed(level, seconds):
        nonlocal t
        for _ in range(int(seconds / dt)):
            t += dt
            h.process(x, t, dt, {"hihat": level, "vocal": 1.0}, False, 0.5, 0.5, on)

    feed(0.8, 3)       # läuft schon: kein Einsatz
    assert h.counts["hihat_on"] == 0
    feed(0.05, 1)      # nur kurz leise: zählt nicht
    feed(0.8, 1)
    assert h.counts["hihat_on"] == 0
    feed(0.05, 2.5)    # lange genug leise …
    feed(0.8, 0.5)     # … und setzt wieder ein
    assert h.counts["hihat_on"] == 1
    assert h.counts["vocal_on"] == 0     # Rolle ohne Bänder: nie


def test_hits_drive_modulation_and_are_reserved():
    st = ModState(Modulation(param="opacity", source="kick_hit", amount=1.0, release=0.2))
    assert st.step(0.016, ModContext()) == 0.0
    assert st.step(0.016, ModContext(triggers=frozenset({"kick_hit"}))) == pytest.approx(1.0)
    assert 0 < st.step(0.1, ModContext()) < 1
    with pytest.raises(ValueError):
        AudioBand(id="snare_hit", name="x", lo_hz=100, hi_hz=200)
    AudioBand(id="snare", name="Snare", lo_hz=2000, hi_hz=5000)   # Band „snare“ der Profile bleibt erlaubt


def test_engine_turns_counts_into_triggers(tmp_path):
    from lichtsteuerung.audio.analysis import Snapshot
    from lichtsteuerung.audio.engine import AudioEngine

    eng = AudioEngine(AudioSettings(), tmp_path)
    eng._new_analyzer(SR)
    a = eng.analyzer
    a._snap = Snapshot(hits={"kick_hit": 0, "snare_hit": 0, "hihat_on": 0, "vocal_on": 0})
    assert not eng.context(0.016).triggers & {"kick_hit", "snare_hit"}
    a._snap = Snapshot(hits={"kick_hit": 1, "snare_hit": 0, "hihat_on": 0, "vocal_on": 1})
    trig = eng.context(0.016).triggers
    assert "kick_hit" in trig and "vocal_on" in trig and "snare_hit" not in trig
    assert not eng.context(0.016).triggers & {"kick_hit", "vocal_on"}
    st = eng.status()["hits"]
    assert set(st) == {"counts", "ago", "recent", "meter"}
