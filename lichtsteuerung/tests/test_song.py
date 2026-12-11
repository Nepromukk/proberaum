"""Song analysieren: Pegel pro Takt, Aufbau in Takten, Log-Text für die KI."""

import soundfile as sf

from test_integration import setup  # noqa: F401  (Fixture)

from lichtsteuerung.audio import offline
from lichtsteuerung.models import AudioSettings
from lichtsteuerung.playlists import parse

from audiogen import SR, track


def test_song_structure_from_analysis(tmp_path):
    sig, _, _ = track(bpm=174, intro_bars=32, breakdown_bars=16, drop_bars=32)
    p = tmp_path / "song.wav"
    sf.write(p, sig, SR)
    r = offline.analyze_file(p, AudioSettings())
    rows = r["song"]["per_bar"]
    assert 78 <= len(rows) <= 82 and len(rows[0]["avg"]) == len(r["song"]["keys"])
    st = offline.song_structure(r)
    kinds = [s["kind"] for s in st]
    assert kinds[0] == "intro" and kinds[-1] == "drop" and "breakdown" in kinds
    assert abs(st[0]["bars"] - 32) <= 1 and abs(st[-1]["bars"] - 32) <= 2      # Drop über drop_hold hinaus
    assert abs(sum(s["bars"] for s in st if s["kind"] in ("breakdown", "buildup")) - 16) <= 2
    parse({"name": "S", "detection": "bars", "structure": st, "entries": [{"effect": "a"}]})   # passt ins Modell
    text = offline.song_log_text(r)
    assert "Takt | Zeit" in text and "Erkannter Aufbau" in text and len(text.splitlines()) > 80
    # IDs der Bänder für drive/wait_band, Zusammenfassung je Abschnitt, Skala wie live
    assert "Bass (bass)" in text and "Typische Pegel je Abschnitt" in text and "\nDrop | " in text
    assert "Pegelmodus automatisch" in text


def test_song_api(setup, tmp_path):
    core, c, _ = setup
    sig, _, _ = track(bpm=174, intro_bars=8, breakdown_bars=4, drop_bars=8)
    p = tmp_path / "s.wav"
    sf.write(p, sig, SR)
    with open(p, "rb") as f:
        name = c.post("/api/audio/files", data={"file": (f, "mein song.wav")}, content_type="multipart/form-data").json["name"]
    r = c.post(f"/api/audio/files/{name}/song")
    assert r.status_code == 200, r.json
    d = r.json
    assert d["bpm"] and d["per_bar"] and d["structure"] and d["text"].startswith("Datei:")
    assert c.post("/api/audio/files/gibtsnicht.wav/song").status_code == 400   # AudioError: Datei fehlt


def test_ai_prompt_with_song_log(setup):
    _, c, _ = setup
    text = c.post("/api/playlists/prompt", json={"wish": "düster", "song": "Datei: x.wav\n1 | 0.0 | normal | 40/80"}).json["text"]
    assert "# Song-Log" in text and "1 | 0.0 | normal | 40/80" in text and "`detection` auf `bars`" in text
    assert "nur sie gilt in `drive`/`wait_band`" in text and "geteilt durch 100" in text
    assert "# Song-Log" not in c.post("/api/playlists/prompt", json={"wish": "x"}).json["text"]
