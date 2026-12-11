"""Pegel einmessen: feste Pegelbereiche und Schwellen aus einer Song-Datei vorrechnen."""

import json

import soundfile as sf

from test_integration import setup  # noqa: F401  (Fixture)

from lichtsteuerung.audio import calibrate
from lichtsteuerung.models import AudioSettings

from audiogen import SR, track


def _song(tmp_path, gain=0.5):
    sig, _, _ = track(bpm=174, intro_bars=24, breakdown_bars=16, drop_bars=24)
    p = tmp_path / "song.wav"
    sf.write(p, sig * gain, SR)
    return p


def test_suggest_and_preview(tmp_path):
    p = _song(tmp_path)
    s = AudioSettings()
    m = calibrate.collect(p, s)
    st = calibrate.stats(m)
    assert st["sections"]["breakdown"]["s"] > 2 and st["sections"]["normal"]["s"] > 20
    prop = calibrate.suggest(m, s)
    assert prop["level_mode"] == "fixed"
    for b in prop["bands"]:
        assert b["hi_db"] - b["lo_db"] >= calibrate.MIN_SPAN_DB
    # Schwellen liegen zwischen ruhiger Stelle und Normal
    sec = st["sections"]
    assert sec["breakdown"]["bass_slow_db"] < prop["quiet_db"] < sec["normal"]["bass_slow_db"]
    assert prop["drop_db"] > prop["quiet_db"]
    proposed = calibrate.merged(s, prop)
    pv = calibrate.preview(p, m, s, proposed)
    after = pv["usage"]["after"]
    for k in m["keys"]:
        assert after[k]["full"] <= 10 and after[k]["avg"] >= 25      # nicht dauernd voll, nicht dauernd aus
    assert pv["sections"]["after"] == pv["sections"]["auto"] == {"breakdown": 1, "buildup": 1, "drop": 1}
    assert pv["sections"]["agree_after"] >= 90


def test_punch_changes_range(tmp_path):
    p = _song(tmp_path)
    s = AudioSettings()
    m = calibrate.collect(p, s)
    soft = {b["id"]: b for b in calibrate.suggest(m, s, "soft")["bands"]}
    hard = {b["id"]: b for b in calibrate.suggest(m, s, "hard")["bands"]}
    assert all(hard[k]["hi_db"] <= soft[k]["hi_db"] for k in soft)
    assert any(hard[k]["hi_db"] < soft[k]["hi_db"] for k in soft)


def test_louder_input_shifts_ranges(tmp_path):
    s = AudioSettings()
    quiet = calibrate.suggest(calibrate.collect(_song(tmp_path, 0.25), s), s)
    loud_dir = tmp_path / "laut"
    loud_dir.mkdir()
    loud = calibrate.suggest(calibrate.collect(_song(loud_dir, 0.5), s), s)
    # doppelte Amplitude = ca. 6 dB mehr
    assert 4 <= loud["bands"][0]["hi_db"] - quiet["bands"][0]["hi_db"] <= 8
    assert 4 <= loud["quiet_db"] - quiet["quiet_db"] <= 8


def test_read_answer():
    s = AudioSettings()
    text = "Hier mein Vorschlag:\n```json\n" + json.dumps({
        "audio": {"bands": [{"id": "bass", "lo_db": -40, "hi_db": -12}, {"id": "gibtsnicht", "lo_db": -1, "hi_db": 0}],
                  "drop_db": -18, "gain_db": 10},
        "why": "Bass später voll"}) + "\n```"
    values, why, notes = calibrate.read_answer(text, s)
    bass = next(b for b in values["bands"] if b["id"] == "bass")
    assert (bass["lo_db"], bass["hi_db"]) == (-40, -12) and values["drop_db"] == -18
    assert values["quiet_db"] == s.quiet_db and why == "Bass später voll"
    assert any("gibtsnicht" in n for n in notes) and any("gain_db" in n for n in notes)
    for bad in ('{"audio": {"bands": [{"id": "bass", "lo_db": -10, "hi_db": -20}]}}', "kein json"):
        try:
            calibrate.read_answer(bad, s)
        except ValueError:
            pass
        else:
            raise AssertionError(bad)


def test_calibrate_api(setup, tmp_path):
    core, c, _ = setup
    p = _song(tmp_path)
    with open(p, "rb") as f:
        name = c.post("/api/audio/files", data={"file": (f, "song.wav")}, content_type="multipart/form-data").json["name"]
    r = c.post(f"/api/audio/files/{name}/calibrate", json={"punch": "hard"})
    assert r.status_code == 200, r.json
    d = r.json
    assert d["punch"] == "hard" and d["proposal"]["level_mode"] == "fixed" and d["preview"]["usage"]["after"]
    assert d["current"]["level_mode"] == "auto"
    text = c.post(f"/api/audio/files/{name}/calibrate/prompt", json={"wish": "Höhen dezent"}).json["text"]
    assert "Höhen dezent" in text and "| Bass (bass) |" in text and "```json" in text
    ans = '{"audio": {"bands": [{"id": "high", "lo_db": -60, "hi_db": -20}]}, "why": "dezent"}'
    r = c.post(f"/api/audio/files/{name}/calibrate/answer", json={"text": ans, "punch": "hard"})
    assert r.status_code == 200, r.json
    high = next(b for b in r.json["proposal"]["bands"] if b["id"] == "high")
    assert (high["lo_db"], high["hi_db"]) == (-60, -20) and r.json["why"] == "dezent"
    # was die KI weglässt, kommt aus dem Programm-Vorschlag, nicht aus den alten Werten
    bass = next(b for b in r.json["proposal"]["bands"] if b["id"] == "bass")
    prop_bass = next(b for b in d["proposal"]["bands"] if b["id"] == "bass")
    assert bass["hi_db"] == prop_bass["hi_db"] and r.json["proposal"]["quiet_db"] == d["proposal"]["quiet_db"]
    assert c.post(f"/api/audio/files/{name}/calibrate/answer", json={"text": "quatsch"}).status_code == 400
    # Übernehmen = normale Einstellungen
    assert c.put("/api/settings", json={"audio": d["proposal"]}).status_code == 200
    assert core.settings.audio.level_mode == "fixed"
    assert core.settings.audio.quiet_db == d["proposal"]["quiet_db"]
    # jetzt fest: Vorschau vergleicht auch die aktuelle feste Einstellung
    d2 = c.post(f"/api/audio/files/{name}/calibrate", json={}).json
    assert "before" in d2["preview"]["sections"] and d2["punch"] == "normal"
