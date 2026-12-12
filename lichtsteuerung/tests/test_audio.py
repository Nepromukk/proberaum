"""Phase 3: Taktuhr, Analyse, Offline-Zeitleiste, Datei-Wiedergabe, Kontext für die Effekte."""

import io
import time

import numpy as np
import pytest
import soundfile as sf

from lichtsteuerung.audio import offline
from lichtsteuerung.audio.analysis import HOP, Analyzer, aubio
from lichtsteuerung.audio.engine import AudioEngine, AudioError
from lichtsteuerung.audio.tempo import TempoTracker, fold_bpm
from lichtsteuerung.models import AudioSettings

from audiogen import SR, neuro, track

needs_aubio = pytest.mark.skipif(aubio is None, reason="aubio nicht installiert")


# ---------- Taktuhr ----------

def test_fold_bpm():
    assert fold_bpm(87.0, 100, 200) == 174.0
    assert fold_bpm(350.0, 100, 200) == 175.0
    assert fold_bpm(128.0, 100, 200) == 128.0


def test_tap_tempo_sets_bpm_and_bar_start():
    tt = TempoTracker(120)
    beat = 60 / 174
    for i in range(4):
        tt.tap(10 + i * beat)
    assert tt.bpm == pytest.approx(174, abs=0.1) and tt.manual
    assert tt.bar_position(10) == pytest.approx(round(tt.bar_position(10)))  # erster Tap = Taktanfang
    tt.auto()
    assert not tt.manual


def test_tracker_ignores_unsure_beats_and_locks_tempo():
    tt = TempoTracker(174)
    for i in range(10):
        tt.on_beat(i * 0.5, confidence=0.2)
    assert tt.bpm == 174
    for i in range(20):
        tt.on_beat(i * 60 / 87, confidence=2.5, tempo_locked=True)
    assert tt.bpm == 174


def test_tracker_follows_half_tempo_beats():
    tt = TempoTracker(150)
    for i in range(40):
        tt.on_beat(i * 60 / 87, confidence=2.5)
    assert tt.bpm == pytest.approx(174, abs=0.5)
    assert abs((tt.position(40 * 60 / 87) + 0.5) % 1 - 0.5) < 0.05


# ---------- Analyse ----------

def analyze(sig, settings=None):
    a = Analyzer(SR, settings or AudioSettings())
    for i in range(0, len(sig) - HOP, HOP):
        a.process(sig[i:i + HOP])
    return a


@needs_aubio
@pytest.mark.parametrize("bpm", [174, 128])
def test_analyzer_tempo_and_drop(bpm):
    sig, drop_t, bd_t = track(bpm=bpm, intro_bars=24)
    a = analyze(sig)
    assert a.tracker.bpm == pytest.approx(bpm, rel=0.01)
    drops = [e.t for e in a.events if e.kind == "drop"]
    assert len(drops) == 1 and drops[0] == pytest.approx(drop_t, abs=0.2)
    bds = [e.t for e in a.events if e.kind == "breakdown"]
    assert bds and bds[0] == pytest.approx(bd_t, abs=2.0)
    assert "buildup" in [e.kind for e in a.events]


@pytest.mark.parametrize("with_aubio", [False, True])
def test_tempo_follows_under_loud_reese_bass(with_aubio, monkeypatch):
    """Lauter Dauer-Bass: früher war aubio dabei so unsicher, dass die Anzeige bei 174 stehen blieb.
    Die eigene Tempo-Erkennung braucht aubio nicht und rastet nach wenigen Sekunden ein."""
    if with_aubio and aubio is None:
        pytest.skip("aubio nicht installiert")
    if not with_aubio:
        monkeypatch.setattr("lichtsteuerung.audio.analysis.aubio", None)
    sig = neuro(bpm=185, seconds=20)
    for hp in (0, 1000):
        a = analyze(sig, AudioSettings(beat_hp_hz=hp))
        assert a.tracker.bpm == pytest.approx(185, abs=0.5) and a.tracker.source == "auto"
        assert a.tracker.tempo_confidence > 0.4
    # Nach 8 Sekunden ist das Tempo schon da
    a = analyze(sig[: SR * 8])
    assert a.tracker.bpm == pytest.approx(185, abs=1.0)


@pytest.mark.parametrize("bpm,lo,hi", [(140, 100, 200), (172, 160, 185), (90, 70, 110), (128, 100, 200)])
def test_tempo_estimator_genres(bpm, lo, hi, monkeypatch):
    """Gerade Beats in verschiedenen Tempi, ohne aubio: Tempo auf 0,5 BPM, auch ohne Start bei 174."""
    monkeypatch.setattr("lichtsteuerung.audio.analysis.aubio", None)
    sig, _, _ = track(bpm=bpm, intro_bars=12, breakdown_bars=0, drop_bars=0)
    a = analyze(sig, AudioSettings(bpm_min=lo, bpm_max=hi, default_bpm=(lo + hi) / 2))
    assert a.tracker.bpm == pytest.approx(bpm, abs=0.5)


def test_tempo_holds_in_silence_and_phase_locks(monkeypatch):
    """Stille nach Musik: Tempo bleibt. Taktuhr liegt auf den Schlägen (Phase < 0,1 Beat)."""
    monkeypatch.setattr("lichtsteuerung.audio.analysis.aubio", None)
    sig = neuro(bpm=174, seconds=16)
    a = analyze(np.concatenate([sig, np.zeros(SR * 4, np.float32)]))
    assert a.tracker.bpm == pytest.approx(174, abs=0.5)
    b = analyze(sig)
    pos = b.tracker.position(b.t)
    beat = 60.0 / 174
    # Wo liegt der nächste Kick laut Signal? neuro() setzt Kicks auf ganze Beats ab t=0
    expect = b.t / beat
    assert abs((pos - expect) - round(pos - expect)) < 0.1


def test_analyzer_levels_and_silence():
    a = analyze(np.zeros(SR * 2, np.float32))
    snap = a.snapshot()
    assert snap.section == "silence" and max(snap.levels.values()) == 0
    sig, _, _ = track(bpm=174, intro_bars=4, breakdown_bars=0, drop_bars=0)
    snap = analyze(sig[: SR * 3]).snapshot()
    assert all(0 <= v <= 1 for v in snap.levels.values()) and snap.levels["volume"] > 0


def test_spectrum_shows_tone_in_right_bin():
    from lichtsteuerung.audio.analysis import SPECTRUM_BINS
    a = Analyzer(SR, AudioSettings())
    assert a.spectrum() == []
    t = np.arange(SR // 2) / SR
    sig = (0.5 * np.sin(2 * np.pi * 100 * t) + 0.1 * np.sin(2 * np.pi * 5000 * t)).astype(np.float32)
    for i in range(0, len(sig) - HOP, HOP):
        a.process(sig[i:i + HOP])
    spec = a.spectrum()
    assert len(spec) == SPECTRUM_BINS
    edges = np.geomspace(20, 20000, SPECTRUM_BINS + 1)
    b100 = int(np.searchsorted(edges, 100)) - 1
    b5k = int(np.searchsorted(edges, 5000)) - 1
    assert max(spec[b100 - 1:b100 + 2]) == pytest.approx(-6, abs=2)    # 0,5 Amplitude ≈ -6 dBFS
    assert max(spec[b5k - 1:b5k + 2]) == pytest.approx(-20, abs=2)    # 0,1 Amplitude ≈ -20 dBFS
    assert max(spec[b100 + 3:b5k - 3]) < -40           # dazwischen leise


def test_gain_and_clipping_flag():
    s = AudioSettings(gain_db=12)
    a = Analyzer(SR, s)
    a.process(np.full(HOP, 0.5, np.float32))
    assert a.snapshot().clipping


# ---------- Fester Pegelmodus ----------

def bands(extra=(), **changes):
    """Standardbänder als Liste, einzelne geändert (bands(bass={"lo_db": -60})), weitere angehängt."""
    from lichtsteuerung.models import default_bands
    out = [{**b.model_dump(), **changes.get(b.id, {})} for b in default_bands()]
    return out + list(extra)


FIXED = dict(level_mode="fixed", quiet_db=-30.0, buildup_db=-29.5, drop_db=-22.0)


def test_fixed_mode_detects_sections_with_absolute_thresholds():
    sig, drop_t, bd_t = track(bpm=174, intro_bars=16)
    a = analyze(sig, AudioSettings(**FIXED))
    kinds = [(e.kind, e.t) for e in a.events]
    assert [k for k, _ in kinds] == ["breakdown", "buildup", "drop"]
    assert kinds[0][1] == pytest.approx(bd_t, abs=2.0)
    assert kinds[2][1] == pytest.approx(drop_t, abs=0.2)
    snap = a.snapshot()
    assert snap.section == "normal" and -25 < snap.db["bass"] < -5 and snap.bass_slow_db > -30  # Drop-Phase (8 s) vorbei


def test_fixed_mode_levels_do_not_creep_up_after_quiet_parts():
    """Auto: Musik, die 10 dB leiser weiterläuft, wird nach und nach wieder voll angezeigt.
    Fest: Sie bleibt 10 dB tiefer, bei einem Bereich von 50 dB also 20 % weniger."""
    sig, _, _ = track(bpm=174, intro_bars=8, breakdown_bars=0, drop_bars=0)
    loud = sig[: SR * 8]
    both = np.concatenate([loud] + [loud * 10 ** (-10 / 20)] * 6)
    bps = SR / HOP

    def levels(settings):
        """Bass-Pegel gemittelt (zwischen den Kicks schwankt er stark): laute Stelle, Ende der leisen."""
        a, out = Analyzer(SR, settings), []
        for i in range(0, len(both) - HOP, HOP):
            a.process(both[i:i + HOP])
            out.append(a.snapshot().levels["bass"])
        out = np.array(out)
        return out[int(5 * bps):int(8 * bps)].mean(), out[-int(3 * bps):].mean()

    auto_loud, auto_quiet = levels(AudioSettings())
    assert auto_quiet == pytest.approx(auto_loud, abs=0.05)
    fixed_loud, fixed_quiet = levels(AudioSettings(**FIXED, bands=bands(bass={"lo_db": -60, "hi_db": -10})))
    assert fixed_loud - fixed_quiet == pytest.approx(10 / 50, abs=0.03)


def test_fixed_mode_no_drop_when_bass_returns_below_threshold():
    """Nach einer ruhigen Stelle kommt der Bass 14 dB leiser zurück: kein Drop, weil unter der Schwelle."""
    sig, drop_t, bd_t = track(bpm=174, intro_bars=16)
    i = int(drop_t * SR)
    sig = sig.copy()
    sig[i:] *= 10 ** (-14 / 20)
    a = analyze(sig, AudioSettings(**FIXED))
    assert "drop" not in [e.kind for e in a.events]
    # Gleiches Signal mit niedrigerer Schwelle: Drop wird erkannt
    a = analyze(sig, AudioSettings(**{**FIXED, "drop_db": -28.0, "quiet_db": -40.0}))
    assert [e.kind for e in a.events].count("drop") == 1


def test_section_lengths_in_bars():
    """Ruhige Stelle mindestens 8 Takte: der 8-Takt-Breakdown (174 BPM ≈ 11 s) reicht knapp nicht,
    mit 4 Takten wird er erkannt. Die Drop-Phase in Takten endet nach genau so vielen Takten."""
    sig, drop_t, _ = track(bpm=174, intro_bars=16, breakdown_bars=8, drop_bars=8)
    s = dict(FIXED, min_breakdown_unit="bars", drop_hold_unit="bars", drop_hold_s=2)
    a = analyze(sig, AudioSettings(**s, min_breakdown_s=8))
    assert "drop" not in [e.kind for e in a.events]
    a = Analyzer(SR, AudioSettings(**s, min_breakdown_s=4))
    a.tracker.set_bpm(174, 0, manual=True)
    end_of_drop = None
    for i in range(0, len(sig) - HOP, HOP):
        a.process(sig[i:i + HOP])
        if end_of_drop is None and a.events and a.events[-1].kind == "drop" and a.snapshot().section == "normal":
            end_of_drop = a.t
    assert [e.kind for e in a.events].count("drop") == 1
    assert end_of_drop - drop_t == pytest.approx(2 * 4 * 60 / 174, abs=0.1)


def test_fixed_mode_settings_are_checked():
    with pytest.raises(ValueError, match="Drop-Schwelle"):
        AudioSettings(level_mode="fixed", quiet_db=-20, drop_db=-25)
    with pytest.raises(ValueError, match="100 %"):
        AudioSettings(bands=bands(bass={"lo_db": -10, "hi_db": -20}))
    with pytest.raises(ValueError, match="volume"):
        AudioSettings(bands=bands(bass={"id": "volume"}))
    with pytest.raises(ValueError, match="doppelt"):
        AudioSettings(bands=bands(mid={"id": "bass"}))
    with pytest.raises(ValueError, match="gibt es nicht"):
        AudioSettings(section_bands=["sub"])
    with pytest.raises(ValueError, match="Mindestens ein Band"):
        AudioSettings(buildup_bands=[])
    with pytest.raises(ValueError):
        AudioSettings(bands=[])


# ---------- Frei einstellbare Bänder ----------

def test_custom_bands_drive_levels_and_sections():
    """Vier Bänder mit eigenem Sub; ruhige Stelle/Drop schauen auf Sub+Bass zusammen."""
    custom = [
        {"id": "sub", "name": "Sub", "lo_hz": 25, "hi_hz": 60},
        {"id": "bass", "name": "Bass", "lo_hz": 60, "hi_hz": 250},
        {"id": "mid", "name": "Mitten", "lo_hz": 250, "hi_hz": 4000},
        {"id": "high", "name": "Höhen", "lo_hz": 4000, "hi_hz": 20000},
    ]
    s = AudioSettings(bands=custom, section_bands=["sub", "bass"], buildup_bands=["mid", "high"])
    sig, drop_t, _ = track(bpm=174, intro_bars=16)
    a = analyze(sig, s)
    snap = a.snapshot()
    assert set(snap.db) == {"sub", "bass", "mid", "high", "volume"}
    assert set(snap.levels) == set(snap.db) | {"synth", "vocal", "hihat"}   # dazu die Rollen
    drops = [e.t for e in a.events if e.kind == "drop"]
    assert len(drops) == 1 and drops[0] == pytest.approx(drop_t, abs=0.3)
    # Sub-Bass (45 Hz) landet im Sub-Band, nicht in den Höhen
    sub = Analyzer(SR, s)
    tone = (np.sin(2 * np.pi * 45 * np.arange(SR) / SR) * 0.5).astype(np.float32)
    for i in range(0, len(tone) - HOP, HOP):
        sub.process(tone[i:i + HOP])
    db = sub.snapshot().db
    assert db["sub"] > db["mid"] + 20 and db["sub"] > db["high"] + 40


def test_roles_are_loudest_of_their_bands():
    """Synth/Vocal/Hi-Hats: Pegel des lautesten zugeordneten Bands, ohne Band 0."""
    s = AudioSettings(synth_bands=["bass", "high"], vocal_bands=[], hihat_bands=["high"])
    sig, _, _ = track(bpm=174, intro_bars=4, breakdown_bars=0, drop_bars=0)
    a = Analyzer(SR, s)
    for i in range(0, SR * 3, HOP):
        a.process(sig[i:i + HOP])
        L = a.snapshot().levels
        assert L["synth"] == pytest.approx(max(L["bass"], L["high"]), abs=1e-3)
        assert L["hihat"] == pytest.approx(L["high"], abs=1e-3) and L["vocal"] == 0


def test_role_settings_and_old_band_ids():
    # Band mit einer ID, die jetzt eine Rolle ist: wird umbenannt, Zuordnungen ziehen mit
    s = AudioSettings(bands=bands(extra=[{"id": "vocal", "name": "Vocal", "lo_hz": 300, "hi_hz": 3000}]),
                      vocal_bands=["vocal"], buildup_bands=["mid", "vocal"])
    assert "vocal_band" in [b.id for b in s.bands]
    assert s.vocal_bands == ["vocal_band"] and s.buildup_bands == ["mid", "vocal_band"]
    # Gelöschtes Band fällt aus den Rollen heraus, ohne Fehler
    assert AudioSettings(hihat_bands=["gibts_nicht", "high"]).hihat_bands == ["high"]


def test_band_change_while_running_keeps_going():
    """Bänder ändern, während die Analyse läuft: Filter werden neu gebaut, Pegel-Schlüssel passen sich an."""
    sig, _, _ = track(bpm=174, intro_bars=4, breakdown_bars=0, drop_bars=0)
    a = Analyzer(SR, AudioSettings())
    half = len(sig) // 2
    for i in range(0, half - HOP, HOP):
        a.process(sig[i:i + HOP])
    a.s = AudioSettings(bands=bands(extra=[{"id": "sub", "name": "Sub", "lo_hz": 20, "hi_hz": 60}]))
    for i in range(half, len(sig) - HOP, HOP):
        a.process(sig[i:i + HOP])
    assert "sub" in a.snapshot().levels and a.snapshot().levels["sub"] > 0


# ---------- Offline-Zeitleiste ----------

@needs_aubio
def test_offline_analysis_and_cache(tmp_path):
    sig, drop_t, _ = track(bpm=174, intro_bars=16)
    path = tmp_path / "set.flac"
    sf.write(path, sig, SR)
    progress = []
    tl = offline.analyze_file(path, AudioSettings(), progress.append)
    assert tl["bpm"] == pytest.approx(174, abs=1.5)
    assert [e["kind"] for e in tl["events"]].count("drop") == 1
    assert len(tl["overview"]["bass"]) == pytest.approx(tl["duration"] / tl["bucket_s"], abs=2)
    assert progress[-1] == pytest.approx(1.0)
    assert offline.load_cached(path, AudioSettings()) == tl
    # Andere Schwellen → Ergebnis passt nicht mehr, neu analysieren
    assert offline.load_cached(path, AudioSettings(drop_ratio=0.9)) is None
    assert offline.load_cached(path, AudioSettings(section_model="dnb")) is None   # anderes Abschnitts-Modell
    # Nur das Ausgabegerät geändert → Analyse bleibt gültig
    assert offline.load_cached(path, AudioSettings(output_device="x")) == tl
    path.write_bytes(path.read_bytes() + b"x")  # Datei geändert → Cache ungültig
    assert offline.load_cached(path, AudioSettings()) is None


# ---------- AudioEngine ----------

def test_free_clock_triggers_beats_and_bars(tmp_path):
    eng = AudioEngine(AudioSettings(latency_comp_ms=0), tmp_path)
    eng.set_bpm(240)  # 4 Beats pro Sekunde
    beats = bars = 0
    end = time.monotonic() + 1.05
    while time.monotonic() < end:
        ctx = eng.context(0.02)
        beats += "beat" in ctx.triggers
        bars += "bar" in ctx.triggers
        time.sleep(0.02)
    assert 3 <= beats <= 5 and bars <= 2
    assert ctx.bpm == 240 and ctx.levels["bass"] == 0


def test_fader_and_errors(tmp_path):
    eng = AudioEngine(AudioSettings(), tmp_path)
    eng.set_fader(2, 1.5)
    assert eng.context(0.02).faders == (0.0, 1.0, 0.0, 0.0)
    with pytest.raises(AudioError):
        eng.set_fader(5, 0.5)
    with pytest.raises(AudioError):
        eng.play(True)  # keine Datei offen
    with pytest.raises(AudioError):
        eng.start_recording()


@needs_aubio
def test_file_playback_silent_mode(tmp_path):
    sig, drop_t, _ = track(bpm=174, intro_bars=8, breakdown_bars=4, drop_bars=4)
    sf.write(tmp_path / "probe.wav", sig, SR)
    eng = AudioEngine(AudioSettings(play_output=False), tmp_path)
    st = eng.open_file("probe.wav")
    assert st["duration"] == pytest.approx(len(sig) / SR, abs=0.01) and not st["playing"]
    eng.play(True)
    time.sleep(0.6)
    pos = eng.status()["source"]["position"]
    assert 0.25 < pos < 0.9   # Start der Wiedergabe braucht unter Last etwas
    assert eng.status()["levels"]["volume"] > 0
    assert len(eng.status()["spectrum"]) == 48   # Live-Spektrum für die Band-Anzeige
    eng.seek(10.0)
    time.sleep(0.3)
    assert eng.status()["source"]["position"] == pytest.approx(10.25, abs=0.2)
    # Zeitleiste fertig → zum nächsten Drop springen
    end = time.monotonic() + 10
    while eng.status()["analysis"]["state"] != "done" and time.monotonic() < end:
        time.sleep(0.05)
    assert eng.status()["analysis"]["state"] == "done"
    target = eng.jump_to_next_drop()
    assert target == pytest.approx(drop_t - 4 * 4 * 60 / eng.tracker.bpm, abs=0.3)
    eng.set_loop(1.0, 2.0)
    time.sleep(1.6)
    assert 1.0 <= eng.status()["source"]["position"] <= 2.1
    files = eng.list_files()
    assert files[0]["name"] == "probe.wav" and files[0]["open"] and files[0]["drops"] == 1
    eng.delete_file("probe.wav")
    assert eng.list_files() == [] and eng.status()["source"]["kind"] == "off"
    eng.shutdown()


def test_file_names_are_checked(tmp_path):
    eng = AudioEngine(AudioSettings(), tmp_path)
    for bad in ("../x.wav", ".versteckt.wav", "gibtsnicht.wav"):
        with pytest.raises(AudioError):
            eng.open_file(bad)


def test_upload_and_open_via_api(tmp_path):
    from lichtsteuerung.app import create_app
    from lichtsteuerung.core import Core

    core = Core(tmp_path / "d", use_git=False)
    core.settings = core.settings.model_copy(update={"audio": AudioSettings(play_output=False)})
    core.audio.update_settings(core.settings.audio)
    app, _ = create_app(core)
    client = app.test_client()
    buf = io.BytesIO()
    sf.write(buf, np.zeros(SR, np.float32), SR, format="WAV")
    buf.seek(0)
    r = client.post("/api/audio/files", data={"file": (buf, "leer.wav")}, content_type="multipart/form-data")
    assert r.status_code == 201
    r = client.post("/api/audio/files", data={"file": (io.BytesIO(b"x"), "boese.exe")}, content_type="multipart/form-data")
    assert r.status_code == 400
    assert client.post("/api/audio/open", json={"name": "leer.wav"}).status_code == 200
    assert client.post("/api/action/audio.play", json={"on": True}).status_code == 200
    assert client.post("/api/action/tempo.set", json={"bpm": 150}).status_code == 200
    assert client.get("/api/audio").json["bpm"] == 150
    assert client.post("/api/action/fader.set", json={"index": 9, "value": 1}).status_code == 400
    core.audio.shutdown()


def test_render_loop_frames_land_on_beats(tmp_path):
    """Bilder werden genau zum vorhergesagten Beat gerechnet, nicht erst beim nächsten Takt."""
    from lichtsteuerung.engine import Engine
    from lichtsteuerung.models import Settings

    eng_audio = AudioEngine(AudioSettings(latency_comp_ms=0), tmp_path)
    eng_audio.set_bpm(150)
    late = []
    orig = eng_audio.context

    def spy(dt):
        ctx = orig(dt)
        if "beat" in ctx.triggers:
            pos = eng_audio.tracker.position(eng_audio.audio_now())
            late.append((pos - int(pos)) * 60 / 150 * 1000)  # ms nach dem Beat
        return ctx

    settings = Settings(fps=20)  # absichtlich grober Takt: 50 ms
    engine = Engine(settings, [], [], resolve=lambda d: None, context=spy)
    engine.set_event_clock(eng_audio.next_event_in)
    engine.start()
    time.sleep(1.5)
    engine.stop()
    assert len(late) >= 3
    assert max(late) < 5, late  # trotz 50-ms-Takt höchstens wenige ms nach dem Beat


def test_wake_renders_immediately(tmp_path):
    from lichtsteuerung.engine import Engine
    from lichtsteuerung.models import Settings

    calls = []
    engine = Engine(Settings(fps=10), [], [], resolve=lambda d: None,
                    context=lambda dt: calls.append(time.perf_counter()) or __import__(
                        "lichtsteuerung.effects.modulation", fromlist=["ModContext"]).ModContext())
    engine.start()
    time.sleep(0.25)
    t = time.perf_counter()
    engine.wake()
    time.sleep(0.05)
    engine.stop()
    after = [c for c in calls if c >= t]
    assert after and after[0] - t < 0.01  # statt bis zu 100 ms auf den nächsten Takt zu warten


@needs_aubio
def test_seek_into_breakdown_still_detects_drop(tmp_path):
    """Springen mitten in die Datei: Vorgeschichte kommt aus der Vorab-Analyse, der Drop wird erkannt."""
    sig, drop_t, _ = track(bpm=174, intro_bars=16, breakdown_bars=8, drop_bars=8)
    sf.write(tmp_path / "set.wav", sig, SR)
    eng = AudioEngine(AudioSettings(play_output=False), tmp_path)
    eng.open_file("set.wav")
    end = time.monotonic() + 15
    while eng.status()["analysis"]["state"] != "done" and time.monotonic() < end:
        time.sleep(0.05)
    target = eng.jump_to_next_drop(lead_bars=2)  # mitten im Breakdown
    time.sleep(0.2)
    assert eng.status()["section"] in ("breakdown", "buildup")
    pos = eng.tracker.position(drop_t)  # der Drop liegt auf einem Taktanfang
    assert abs((pos + 0.5) % 1 - 0.5) < 0.1  # Taktuhr sofort im Takt, ohne erst einrasten zu müssen
    eng.play(True)
    end = time.monotonic() + 6
    while eng.status()["drops"] == 0 and time.monotonic() < end:
        time.sleep(0.02)
    assert eng.status()["drops"] == 1
    eng.shutdown()


def test_new_thresholds_reanalyze_open_file(tmp_path):
    """Schwellen ändern, während eine Datei offen ist: Zeitleiste wird mit den neuen Werten neu gerechnet."""
    sig, drop_t, _ = track(bpm=174, intro_bars=16)
    sf.write(tmp_path / "set.wav", sig, SR)
    eng = AudioEngine(AudioSettings(play_output=False, **FIXED), tmp_path)

    def wait_done():
        end = time.monotonic() + 15
        while eng.status()["analysis"]["state"] != "done" and time.monotonic() < end:
            time.sleep(0.05)
        return [e["kind"] for e in eng.timeline()["events"]]

    eng.open_file("set.wav")
    assert wait_done().count("drop") == 1
    st = eng.status()
    assert st["level_mode"] == "fixed" and set(st["db"]) == {"bass", "mid", "high", "volume"}
    eng.update_settings(AudioSettings(play_output=False, **{**FIXED, "drop_db": -5.0}))
    assert eng.status()["analysis"]["state"] == "running"
    assert wait_done().count("drop") == 0
    # Zurück auf die alten Werte: wieder neu gerechnet, der Drop ist wieder da
    eng.update_settings(AudioSettings(play_output=False, **FIXED))
    assert wait_done().count("drop") == 1
    eng.shutdown()


# ---------- Live-Eingang mit simulierter Soundkarte ----------

class FakeSD:
    """Ersetzt sounddevice: zwei Host-APIs wie unter Windows, Eingang liefert ein Testsignal in Echtzeit."""

    def __init__(self, signal):
        self.signal = signal
        self.default = type("D", (), {"device": (0, 1)})()
        self.opened = []

    def query_hostapis(self, i=None):
        apis = [{"name": "MME", "default_input_device": 0, "default_output_device": 1},
                {"name": "Windows WASAPI", "default_input_device": 2, "default_output_device": 3}]
        return apis if i is None else apis[i]

    def query_devices(self, dev=None, kind=None):
        devs = [
            {"name": "USB Audio CODEC (MME)", "hostapi": 0, "max_input_channels": 2, "max_output_channels": 0,
             "default_samplerate": SR, "default_low_input_latency": 0.09, "default_low_output_latency": 0.09},
            {"name": "Lautsprecher (MME)", "hostapi": 0, "max_input_channels": 0, "max_output_channels": 2,
             "default_samplerate": SR, "default_low_input_latency": 0.09, "default_low_output_latency": 0.09},
            {"name": "USB Audio CODEC", "hostapi": 1, "max_input_channels": 2, "max_output_channels": 0,
             "default_samplerate": SR, "default_low_input_latency": 0.003, "default_low_output_latency": 0.003},
            {"name": "Lautsprecher", "hostapi": 1, "max_input_channels": 0, "max_output_channels": 2,
             "default_samplerate": SR, "default_low_input_latency": 0.003, "default_low_output_latency": 0.003},
        ]
        return devs if dev is None else devs[dev]

    def WasapiSettings(self, exclusive=False):
        return {"exclusive": exclusive}

    def OutputStream(self, **kw):
        fake = self

        class Stream:
            def __init__(self):
                self.kw = kw
                self.latency = kw["latency"] if isinstance(kw["latency"], float) else 0.003
                self.running = False
                fake.opened.append(kw)

            def start(self):
                import threading
                self.running = True
                threading.Thread(target=self._run, daemon=True).start()

            def _run(self):
                hop, ch = kw["blocksize"], kw["channels"]
                out = np.zeros((hop, ch), dtype="float32")
                while self.running:
                    kw["callback"](out, hop, None, None)
                    time.sleep(hop / kw["samplerate"])

            def stop(self):
                self.running = False

            def close(self):
                pass
        return Stream()

    def InputStream(self, **kw):
        fake = self

        class Stream:
            latency = 0.003

            def __init__(self):
                self.kw = kw
                self.running = False
                fake.opened.append(kw)

            def start(self):
                import threading
                self.running = True
                threading.Thread(target=self._run, daemon=True).start()

            def _run(self):
                hop, i = kw["blocksize"], 0
                stereo = np.stack([fake.signal, fake.signal], axis=1)
                while self.running and i + hop <= len(stereo):
                    kw["callback"](stereo[i:i + hop], hop, None, None)
                    i += hop
                    time.sleep(hop / SR)

            def stop(self):
                self.running = False

            def close(self):
                pass
        return Stream()


def test_live_input_prefers_wasapi_records_and_measures(tmp_path, monkeypatch):
    from lichtsteuerung.audio import sources
    sig, _, _ = track(bpm=174, intro_bars=8, breakdown_bars=0, drop_bars=0)
    fake = FakeSD(sig)
    monkeypatch.setattr(sources, "sounddevice", lambda: fake)
    devs = sources.list_devices()
    assert [d["name"] for d in devs["inputs"]] == ["USB Audio CODEC"]  # nur WASAPI, MME ausgeblendet
    eng = AudioEngine(AudioSettings(input_device="USB Audio", wasapi_exclusive=True), tmp_path)
    eng.start_live()
    assert fake.opened[-1]["device"] == 2 and fake.opened[-1]["extra_settings"] == {"exclusive": True}
    assert fake.opened[-1]["blocksize"] == HOP
    name = eng.start_recording()
    for _ in range(10):  # Render-Schleife simulieren
        time.sleep(0.1)
        eng.context(0.1)
    st = eng.status()
    assert st["source"]["kind"] == "live" and st["source"]["exclusive"]
    assert st["levels"]["volume"] > 0
    assert 0 < st["latency"]["to_frame_avg_ms"] < 50
    assert eng.stop_recording() == name
    data, sr = sf.read(tmp_path / name)
    assert sr == SR and data.shape[1] == 2 and len(data) > SR * 0.5
    # Tempo-Protokoll daneben, als ZIP zusammen mit der Aufnahme
    import json
    import zipfile
    info = json.loads((tmp_path / (name + ".tempo.json")).read_text(encoding="utf-8"))
    assert info["log"] and {"t", "bpm", "conf", "src"} <= set(info["log"][0]) and info["settings"]["bpm_min"] == 100
    z = zipfile.ZipFile(io.BytesIO(eng.diagnose_zip(name)))
    assert sorted(z.namelist()) == sorted([name, name + ".tempo.json"])
    eng.delete_file(name)
    assert not (tmp_path / (name + ".tempo.json")).exists()
    eng.shutdown()


def test_file_analysis_runs_ahead_by_light_lead(tmp_path, monkeypatch):
    """Datei: Die Analyse läuft um den Licht-Vorlauf vor dem Hören, damit Licht und Ton gleichzeitig ankommen."""
    from lichtsteuerung.audio import sources
    sig, _, _ = track(bpm=174, intro_bars=4, breakdown_bars=0, drop_bars=0)
    sf.write(tmp_path / "t.wav", sig, SR)
    fake = FakeSD(sig)
    monkeypatch.setattr(sources, "sounddevice", lambda: fake)
    eng = AudioEngine(AudioSettings(latency_comp_ms=40), tmp_path)
    leads = []
    orig = eng._on_block

    def spy(block, mono_end, audio_end):
        orig(block, mono_end, audio_end)
        leads.append(mono_end - time.monotonic())   # so lange vor dem Hören ausgewertet

    eng._on_block = spy
    eng.open_file("t.wav")
    assert fake.opened[-1]["latency"] >= 0.06       # Ausgabepuffer reicht für den Vorlauf
    eng.play(True)
    end = time.monotonic() + 3.0   # Start der Wiedergabe dauert unter Last unterschiedlich lange
    while len(leads) <= 60 and time.monotonic() < end:
        time.sleep(0.05)
    st = eng.status()
    eng.shutdown()
    assert len(leads) > 50
    lead = sorted(leads)[len(leads) // 2]
    assert 0.02 < lead < 0.0405, lead   # ohne Vorlauf wären es ~0 ms; untere Grenze großzügig für volle Rechner
    assert st["latency"]["lookahead_ms"] == 40 and st["latency"]["lookahead_ok"]


def test_frames_respect_wled_gap_and_land_on_beats(tmp_path):
    """WLED nimmt höchstens alle 15 ms ein Bild an: nie enger senden und trotzdem genau auf dem Beat."""
    from lichtsteuerung.engine import MIN_GAP, Engine
    from lichtsteuerung.models import Settings

    eng_audio = AudioEngine(AudioSettings(latency_comp_ms=0), tmp_path)
    eng_audio.set_bpm(174)
    times, late = [], []
    orig = eng_audio.context

    def spy(dt):
        times.append(time.perf_counter())
        ctx = orig(dt)
        if "beat" in ctx.triggers:
            pos = eng_audio.tracker.position(eng_audio.audio_now())
            late.append((pos - int(pos)) * 60 / 174 * 1000)
        return ctx

    engine = Engine(Settings(fps=60), [], [], resolve=lambda d: None, context=spy)
    engine.set_event_clock(eng_audio.next_event_in)
    engine.start()
    time.sleep(2.0)
    engine.stop()
    gaps = np.diff(times)
    assert gaps.min() >= MIN_GAP - 0.0003, gaps.min()
    assert len(late) >= 4 and max(late) < 4, late
    assert 50 <= len(times) / 2.0 <= 61


def test_tempo_outside_range_hint(monkeypatch):
    """190 BPM bei BPM max 185: Die Uhr bleibt im Bereich, aber der Hinweis nennt das echte Tempo.
    Mit erweitertem Bereich zählt sie 190 und der Hinweis verschwindet (Jans Aufnahme vom 12.12.)."""
    monkeypatch.setattr("lichtsteuerung.audio.analysis.aubio", None)
    sig = neuro(bpm=190, seconds=16)
    a = analyze(sig, AudioSettings(bpm_min=160, bpm_max=185, default_bpm=174))
    assert a.tempo_outside == pytest.approx(190, abs=1.0)
    b = analyze(sig, AudioSettings(bpm_min=160, bpm_max=200, default_bpm=174))
    assert b.tracker.bpm == pytest.approx(190, abs=0.5) and b.tempo_outside is None
    c = analyze(neuro(bpm=174, seconds=16), AudioSettings(bpm_min=160, bpm_max=185, default_bpm=174))
    assert c.tempo_outside is None


def test_silence_after_song_despite_input_noise():
    """Nach dem Song-Ende rauscht der Eingang leise weiter (Mithören, -85 dBFS): trotzdem „Stille“,
    statt dass der letzte Abschnitt stehen bleibt."""
    sig, _, _ = track(bpm=174, intro_bars=4, breakdown_bars=0, drop_bars=0)
    rng = np.random.default_rng(5)
    noise = (rng.standard_normal(SR * 8) * 10 ** (-85 / 20)).astype(np.float32)
    a = analyze(np.concatenate([sig, noise]), AudioSettings(gain_db=20.0))
    assert a.snapshot().section == "silence"


def test_neurofunk_profile_reaches_200_bpm():
    from lichtsteuerung.bandprofiles import BUILTIN
    assert BUILTIN["neurofunk"]["audio"]["bpm_max"] >= 195


@pytest.mark.parametrize("measure,expect", [("short", True), ("avg", False)])
def test_breakdown_as_soon_as_sub_missing_one_beat(measure, expect):
    """Jan: Breakdown, sobald der Sub 1 Beat lang fehlt. Mit dem kurzen Pegel zählt schon eine Lücke von
    2 Beats, mit dem Durchschnitt über 1,5 s (bisher) nicht. Mindestdauer in 0,1-Schritten."""
    t = np.arange(int(SR * 6)) / SR
    sub = (0.5 * np.sin(2 * np.pi * 60 * t)).astype(np.float32)
    gap = int(SR * 0.63)                        # 2 Beats bei 190 BPM
    sig = np.concatenate([sub, np.zeros(gap, np.float32), sub[: SR * 2]])
    s = AudioSettings(level_mode="fixed", breakdown_measure=measure, min_breakdown_s=1.0,
                      min_breakdown_unit="beats", default_bpm=190, bpm_min=160, bpm_max=200)
    assert AudioSettings(min_breakdown_s=0.3).min_breakdown_s == 0.3
    a = analyze(sig, s)
    assert any(e.kind == "breakdown" for e in a.events) is expect


def _dnb_song(bpm=174.0, seed=4):
    """Drop (8 Takte) → Breakdown mit Drums ohne Sub (4) → ruhige Phase ohne Drums (4) → Drop (4)."""
    from audiogen import kick, snare
    rng = np.random.default_rng(seed)
    beat = 60.0 / bpm
    parts = [("drop", 8), ("breakdown", 4), ("quiet", 4), ("drop", 4)]
    total = sum(b for _, b in parts) * 4 * beat
    sig = np.zeros(int((total + 1) * SR), np.float32)
    tt = np.arange(len(sig)) / SR
    k, sn = kick(), snare(rng)
    starts, t0 = {}, 0.0
    for name, bars in parts:
        starts.setdefault(name, []).append(t0)
        for b in range(bars * 4):
            t = t0 + b * beat
            if name != "quiet":
                # Im Breakdown nur Snares (eine Kick hat selbst Sub-Anteile und hielte den Bass oben)
                x = k if b % 4 in (0, 2) and name == "drop" else sn
                i = int(t * SR)
                sig[i:i + len(x)] += x[: len(sig) - i]
        t1 = t0 + bars * 4 * beat
        m = (tt >= t0) & (tt < t1)
        if name == "drop":
            sig += (np.sin(2 * np.pi * 45 * tt) * 0.25 * m).astype(np.float32)
        else:
            sig += (np.sin(2 * np.pi * 440 * tt) * 0.05 * m).astype(np.float32)
        t0 = t1
    return np.clip(sig * 0.7, -1, 1).astype(np.float32), starts


@pytest.mark.parametrize("mode", ["auto", "fixed"])
def test_dnb_model_four_sections(mode):
    """Jan: bei DnB gibt es kein „Normal“. Nach dem Drop kommt der Breakdown (Sub fehlt 1 Beat), ohne Drums
    wird daraus nach 1 Takt die ruhige Phase, mit Sub zurück wieder Drop."""
    sig, starts = _dnb_song()
    s = AudioSettings(section_model="dnb", level_mode=mode, min_breakdown_s=1, min_breakdown_unit="beats",
                      quiet_phase_s=1, quiet_phase_unit="bars", default_bpm=174, bpm_min=160, bpm_max=200,
                      quiet_db=-30, drop_db=-24, buildup_db=-20)
    a = analyze(sig, s)
    kinds = [e.kind for e in a.events]
    assert "normal" not in kinds
    bd = [e.t for e in a.events if e.kind == "breakdown"]
    quiet = [e.t for e in a.events if e.kind == "quiet"]
    drops = [e.t for e in a.events if e.kind == "drop"]
    assert bd and bd[0] == pytest.approx(starts["breakdown"][0], abs=0.6)
    assert quiet and quiet[0] == pytest.approx(starts["quiet"][0] + 4 * 60 / 174, abs=0.8)
    assert drops and drops[-1] == pytest.approx(starts["drop"][1], abs=0.3)
    # Zwischen ruhiger Phase und Drop kein Rücksprung in den Breakdown
    assert not [t for t in bd if quiet[0] < t < drops[-1]]


def test_classic_model_unchanged_and_quiet_settings():
    s = AudioSettings()
    assert s.section_model == "classic" and s.quiet_phase_unit == "bars"
    from lichtsteuerung.bandprofiles import BUILTIN
    assert BUILTIN["neurofunk"]["audio"]["section_model"] == "dnb"
    sig, _ = _dnb_song()
    kinds = {e.kind for e in analyze(sig, s).events}
    assert "quiet" not in kinds


def test_beat_grid_twostep():
    """Jan: im DnB kommt der 3. Schlag einen halben Beat später (Kick 1, Snare 2, Kick „3 und“, Snare 4)."""
    from lichtsteuerung.audio.engine import grid_crossed, next_grid_in

    def hits(grid):
        out, last = [], 0.0
        for i in range(1, 401):                    # 1 Takt in Hundertstel-Beats
            b = i * 0.01
            if grid_crossed(last + 1e-9, b + 1e-9, grid):
                out.append(round(b, 2))
            last = b
        return out
    assert hits("straight") == [1.0, 2.0, 3.0, 4.0]
    assert hits("twostep") == [1.0, 2.5, 3.0, 4.0]
    assert next_grid_in(2.0, "straight") == pytest.approx(1.0)
    assert next_grid_in(2.0, "twostep") == pytest.approx(0.5)
    assert next_grid_in(2.5, "twostep") == pytest.approx(0.5)
    assert next_grid_in(3.5, "twostep") == pytest.approx(0.5)


def test_engine_twostep_beat_triggers(tmp_path, monkeypatch):
    """Beat-Auslöser der Engine folgen dem Raster: pro Takt vier, der dritte auf „3 und“."""
    eng = AudioEngine(AudioSettings(latency_comp_ms=0, beat_grid="twostep"), tmp_path)
    eng.set_bpm(120)                               # 0,5 s pro Beat
    t0 = eng.tracker.anchor_t + (eng.tracker.bar_offset - eng.tracker.anchor_beat) * 0.5
    clock = [t0 + 0.001]
    monkeypatch.setattr(eng, "audio_now", lambda mono_t=None: clock[0])
    beats = []
    for i in range(400):                           # 2 Takte in 10-ms-Schritten
        clock[0] = t0 + 0.001 + i * 0.01
        if "beat" in eng.context(0.01).triggers:
            beats.append(round((clock[0] - t0) / 0.5, 1))
    assert beats[:4] == [1.0, 2.5, 3.0, 4.0]
    assert len(beats) == 7


def test_dnb_buildup_needs_kick_every_bar():
    """Jan: Build-up nur mit mindestens 1 Kick pro Takt, sonst Breakdown bzw. ruhige Phase. Drop hat Vorrang."""
    sig, drop_t, bd_t = track(bpm=174, intro_bars=16, breakdown_bars=8)   # Riser im Breakdown, aber keine Drums
    s = AudioSettings(section_model="dnb", min_breakdown_s=1, min_breakdown_unit="beats", default_bpm=174,
                      bpm_min=160, bpm_max=200)
    a = analyze(sig, s)
    kinds = [e.kind for e in a.events]
    assert "buildup" not in kinds and "quiet" in kinds
    drops = [e.t for e in a.events if e.kind == "drop"]
    assert drops and drops[-1] == pytest.approx(drop_t, abs=0.3)
