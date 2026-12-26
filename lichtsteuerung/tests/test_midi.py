"""MIDI: Lernen, Pads, Fader, Rückmeldung, Ausgang und Clock mit nachgebauten Anschlüssen."""

import time

import pytest

from lichtsteuerung import midi as M
from lichtsteuerung.datastore import DataStore


class FakeOut:
    def __init__(self, name):
        self.name, self.sent, self.closed = name, [], False

    def send(self, data):
        self.sent.append(list(data))

    def close(self):
        self.closed = True


class FakeBackend:
    can_virtual = True

    def __init__(self):
        self.callbacks = {}
        self.outs = {}

    def inputs(self):
        return ["APC MINI 0"]

    def outputs(self):
        return ["APC MINI 1", "Lichtsteuerung Loop"]

    def open_input(self, name, callback):
        self.callbacks[name] = callback
        return FakeOut(name)

    def open_output(self, name, virtual=False):
        self.outs[name] = FakeOut(name)
        return self.outs[name]


def wait_for(cond, timeout=2.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.01)
    return cond()


@pytest.fixture
def rig(tmp_path):
    state = {"room": False, "blackout": False, "flash": False, "strobe": False, "frozen": False,
             "groups_off": [], "section": "normal"}
    ran = []
    be = FakeBackend()
    m = M.Midi(DataStore(tmp_path / "daten", use_git=False), lambda a, p: ran.append((a, p)), lambda: dict(state),
               backend=be)
    m.start()
    yield m, be, ran, state
    m.stop()


def press(be, note, ch=1, vel=100):
    be.callbacks["APC MINI 0"]([0x90 | (ch - 1), note, vel])


def release(be, note, ch=1):
    be.callbacks["APC MINI 0"]([0x80 | (ch - 1), note, 0])


def cc(be, num, val, ch=1):
    be.callbacks["APC MINI 0"]([0xB0 | (ch - 1), num, val])


def test_learn_pads_hold_and_fader(rig):
    m, be, ran, _ = rig
    m.connect("APC MINI 0", None)
    assert m.status()["feedback_port"] == "APC MINI 1"          # Rückmeldung an den passenden Ausgang
    m.set_config({"bindings": [
        {"id": "s1", "action": "playlist.start", "params": {"playlist": "abend"}},
        {"id": "fl", "action": "live.flash"},
        {"id": "ms", "action": "master.set"},
        {"id": "bo", "action": "blackout.toggle"},
    ]})
    for bid, send in (("s1", lambda: press(be, 36)), ("fl", lambda: press(be, 37, ch=2)), ("ms", lambda: cc(be, 7, 10)),
                      ("bo", lambda: cc(be, 20, 127))):
        m.learn(bid)
        send()
        assert m.status()["learned"]["id"] == bid
    cc(be, 20, 0)
    b = {x["id"]: x["msg"] for x in m.config_dict()["bindings"]}
    assert b["s1"] == {"type": "note", "channel": 1, "number": 36} and b["fl"]["channel"] == 2 and b["ms"]["type"] == "cc"
    assert ran == []                                              # Lernen löst nichts aus

    press(be, 36); release(be, 36)
    press(be, 37, ch=2); release(be, 37, ch=2)
    cc(be, 7, 127)
    cc(be, 20, 127); cc(be, 20, 127); cc(be, 20, 0)               # CC-Taste: nur einmal beim Drücken
    assert ran == [("playlist.start", {"playlist": "abend"}), ("live.flash", {"on": True}), ("live.flash", {"on": False}),
                   ("master.set", {"value": 1.0}), ("blackout.toggle", {})]
    assert wait_for(lambda: (DataStore(m.store.path, use_git=False).read_json(M.FILE)["bindings"][3]["msg"] or {}).get("number") == 20)


def test_learning_same_pad_frees_the_old_binding(rig):
    m, be, _, _ = rig
    m.connect("APC MINI 0", None)
    m.set_config({"bindings": [{"id": "a", "action": "tempo.tap"}, {"id": "b", "action": "blackout.toggle"}]})
    m.learn("a"); press(be, 40)
    m.learn("b"); press(be, 40)
    b = {x["id"]: x["msg"] for x in m.config_dict()["bindings"]}
    assert b["a"] is None and b["b"]["number"] == 40
    assert m.status()["learned"]["freed"] == ["a"]


def test_feedback_lights_room_light_and_blackout(rig):
    m, be, _, state = rig
    m.set_config({"bindings": [
        {"id": "rl", "action": "room.toggle", "msg": {"type": "note", "channel": 1, "number": 36}},
        {"id": "gr", "action": "group.toggle", "params": {"group": "decke"}, "msg": {"type": "note", "channel": 1, "number": 37}},
        {"id": "bo", "action": "blackout.toggle", "msg": {"type": "note", "channel": 1, "number": 38}},
    ]})
    m.connect("APC MINI 0", None)
    fb = be.outs["APC MINI 1"]
    assert wait_for(lambda: len(fb.sent) >= 3)
    state["room"] = True; state["blackout"] = True
    assert wait_for(lambda: [0x90, 36, 127] in fb.sent and [0x90, 37, 127] in fb.sent and [0x90, 38, 127] in fb.sent)
    state["room"] = False; state["groups_off"] = ["decke"]
    assert wait_for(lambda: [0x80, 36, 0] in fb.sent[-3:] and [0x80, 37, 0] in fb.sent[-3:])


def test_effect_pad_toggles_and_lights_while_running(tmp_path):
    """Taste mit Effekt: einmal drücken startet, nochmal beendet. Das Pad leuchtet, solange er läuft, egal wer ihn startet."""
    from lichtsteuerung.core import Core
    core = Core(tmp_path / "d", use_git=False)
    be = FakeBackend()
    core.midi.backend, core.midi.backend_error = be, None
    core.add_device({"id": "t1", "host": "127.0.0.1", "pixel_count": 20})
    nebel = core.effects.get("nebel").model_dump(mode="json")
    core.save_preset("nebel", {"name": "Sanft", "effect": {**nebel, "brightness": 0.3}})
    fns = {f["label"]: f for f in core.midi_info()["functions"] if f["action"] == "live.effect_toggle"}
    assert fns["Effekt „Nebel“"]["params"] == {"effect": "nebel"} and fns["Effekt „Nebel“"]["name"] == "Nebel"
    assert fns["Effekt „Nebel · Sanft“"]["params"]["preset"]
    core.start()
    try:
        core.midi.connect("APC MINI 0", None)
        msg = {"type": "note", "channel": 1}
        core.set_midi_config({"bindings": [
            {"id": "a", **{k: fns["Effekt „Nebel“"][k] for k in ("action", "params")}, "msg": {**msg, "number": 36}},
            {"id": "b", **{k: fns["Effekt „Nebel · Sanft“"][k] for k in ("action", "params")}, "msg": {**msg, "number": 37}},
            {"id": "c", "action": "live.effect_toggle", "params": {"effect": "geloescht"}, "msg": {**msg, "number": 38}}]})
        fb = be.outs["APC MINI 1"]

        def running():
            core.engine.sync()
            return core.engine.runtime_state()["assignments"].get("t1")

        press(be, 36); release(be, 36)
        assert running() == {"effect": "nebel"}                  # Loslassen beendet nichts
        assert wait_for(lambda: [0x90, 36, 127] in fb.sent) and [0x90, 37, 127] not in fb.sent
        press(be, 38)                                             # gelöschter Effekt: nichts passiert
        assert running() == {"effect": "nebel"}
        press(be, 36)
        assert running() is None and wait_for(lambda: fb.sent[-1] == [0x80, 36, 0])
        core.press_effect("nebel", fns["Effekt „Nebel · Sanft“"]["params"]["preset"])   # vom Handy gestartet
        assert wait_for(lambda: [0x90, 37, 127] in fb.sent)
    finally:
        core.stop()


def test_output_events_and_held_buttons(rig):
    m, be, _, state = rig
    m.connect(None, "Lichtsteuerung Loop")
    out = be.outs["Lichtsteuerung Loop"]
    time.sleep(0.05)
    m.triggers(frozenset({"beat", "bar"}))
    assert wait_for(lambda: [0x90, 36, 127] in out.sent and [0x90, 37, 127] in out.sent)
    assert wait_for(lambda: [0x80, 36, 0] in out.sent)            # kurze Note, dann Note aus
    state["section"] = "buildup"
    assert wait_for(lambda: [0x90, 39, 127] in out.sent)
    state["blackout"] = True
    assert wait_for(lambda: [0x90, 43, 127] in out.sent)
    time.sleep(0.15)
    assert [0x80, 43, 0] not in out.sent                         # gehalten, solange Blackout an
    state["blackout"] = False
    assert wait_for(lambda: [0x80, 43, 0] in out.sent)
    # Abschaltbar und auf anderem Kanal
    cfg = m.config_dict()
    cfg["out"]["channel"] = 3
    cfg["out"]["events"]["beat"]["on"] = False
    m.set_config(cfg)
    out.sent.clear()
    m.triggers(frozenset({"beat", "drop"}))
    assert wait_for(lambda: [0x92, 38, 127] in out.sent)
    assert not any(x[:2] == [0x92, 36] for x in out.sent)
    m.send_test("silence")
    assert wait_for(lambda: [0x92, 50, 127] in out.sent)


def test_old_file_with_scenes_keeps_the_rest(tmp_path):
    """midi.json von vor v0.54: Szenen-Noten und Zuordnungen auf Szenen und Effekt-Pads fallen weg, alles andere bleibt."""
    store = DataStore(tmp_path / "d", use_git=False)
    msg = {"type": "note", "channel": 1, "number": 36}
    store.write_json(M.FILE, {"feedback_on": 5, "bindings": [
        {"id": "s1", "action": "scene.activate", "params": {"scene": "party"}, "msg": msg},
        {"id": "p1", "action": "pad.press", "params": {"slot": 1}, "velocity": True},
        {"id": "bo", "action": "blackout.toggle", "msg": {**msg, "number": 38}}],
        "out": {"channel": 3, "scenes_on": False, "scenes": {"party": 63}, "clock": True}}, "alt")
    m = M.Midi(store, lambda a, p: None, lambda: {}, backend=FakeBackend())
    cfg = m.config_dict()
    assert [b["id"] for b in cfg["bindings"]] == ["bo"] and cfg["bindings"][0]["msg"]["number"] == 38
    assert cfg["feedback_on"] == 5 and cfg["out"]["channel"] == 3 and cfg["out"]["clock"]
    assert "scenes" not in cfg["out"] and "scenes_on" not in cfg["out"]
    m.set_config(cfg)
    assert "scenes" not in store.read_json(M.FILE)["out"]
    assert not {"scene.activate", "pad.press"} & {f["action"] for f in M.functions([], [])}


def test_midi_clock_follows_tempo(tmp_path):
    t0 = time.monotonic()
    be = FakeBackend()
    m = M.Midi(DataStore(tmp_path / "d", use_git=False), lambda a, p: None, lambda: {},
               tempo_fn=lambda: (120.0, (time.monotonic() - t0) * 2.0), backend=be)
    cfg = m.config_dict()
    cfg["out"]["clock"] = True
    m.set_config(cfg)
    m.start()
    m.connect(None, "Lichtsteuerung Loop")
    out = be.outs["Lichtsteuerung Loop"]
    assert out.sent[0] == [0xFA]                                   # Start
    time.sleep(0.5)
    m.stop()
    ticks = sum(1 for x in out.sent if x == [0xF8])
    assert 18 <= ticks <= 26                                      # 120 BPM = 48 Impulse pro Sekunde
    assert out.sent[-1] == [0xFC]                                  # Stop


def test_parse_and_port_names():
    assert M.parse([0x91, 36, 0]) == ("note_off", 2, 36, 0)
    assert M.parse([0xB0, 7, 64]) == ("cc", 1, 7, 64)
    assert M.parse([0xF8]) is None
    assert M._base_name("APC MINI 0") == M._base_name("APC MINI 1") == "apc mini"
    assert M._base_name("APC MINI:APC MINI MIDI 1 20:0") == "apc mini"
    assert M.describe({"type": "cc", "channel": 2, "number": 7}) == "Regler (CC) 7, Kanal 2"


def test_midi_api_without_packages(tmp_path):
    """Ohne python-rtmidi: Oberfläche zeigt den Hinweis, Rest läuft."""
    from lichtsteuerung.app import create_app
    from lichtsteuerung.core import Core
    core = Core(tmp_path / "daten", use_git=False)
    core.midi.backend, core.midi.backend_error = None, "MIDI-Pakete fehlen (rtmidi)"
    app, _hub = create_app(core)
    client = app.test_client()
    info = client.get("/api/midi").json
    assert not info["status"]["available"] and "fehlen" in info["status"]["error"]
    assert any(f["action"] == "live.flash" and f["kind"] == "hold" for f in info["functions"])
    assert [e["key"] for e in info["events"]][:3] == ["beat", "bar", "drop"]
    keys = [c["key"] for c in info["cc_sources"]]
    assert "bass" in keys and keys[-1] == "buildup" and info["velocity_actions"] == ["live.flash", "live.strobe"]
    assert client.put("/api/midi", json={"bindings": [{"id": "x", "action": "a", "msg": {"type": "note", "channel": 17, "number": 1}}]}).status_code == 400
    ok = client.put("/api/midi", json={"bindings": [{"id": "x", "action": "tempo.tap"}]})
    assert ok.status_code == 200 and (core.store.path / "midi.json").exists()
    assert client.post("/api/midi/send", json={"what": "beat"}).status_code == 400   # kein Ausgang offen
    r = client.post("/api/midi/connect", json={"input": "Irgendwas", "output": None})
    assert r.status_code == 200 and core.settings.midi.input == "Irgendwas"


def test_velocity_controls_intensity(rig):
    m, be, ran, _ = rig
    m.connect("APC MINI 0", None)
    m.set_config({"bindings": [
        {"id": "fv", "action": "live.flash", "velocity": True, "msg": {"type": "note", "channel": 1, "number": 36}},
        {"id": "fl", "action": "live.flash", "msg": {"type": "note", "channel": 1, "number": 37}},   # ohne Anschlag
        {"id": "st", "action": "live.strobe", "velocity": True, "msg": {"type": "cc", "channel": 1, "number": 20}},
        {"id": "bo", "action": "blackout.toggle", "velocity": True, "msg": {"type": "note", "channel": 1, "number": 38}},
    ]})
    press(be, 36, vel=64); release(be, 36)
    press(be, 37, vel=20)
    cc(be, 20, 127)                                              # Regler-Taste: kein Anschlag, volle Stärke
    press(be, 38, vel=10)                                        # Blackout kennt keine Intensität
    press(be, 36, vel=1)
    assert ran[0] == ("live.flash", {"level": 0.504, "on": True})
    assert ran[1] == ("live.flash", {"on": False})
    assert ran[2] == ("live.flash", {"on": True})
    assert ran[3] == ("live.strobe", {"on": True})
    assert ran[4] == ("blackout.toggle", {})
    assert ran[5][1]["level"] == 0.1                             # ganz leicht bleibt sichtbar


def test_feedback_values_per_binding(rig):
    m, be, _, state = rig
    m.set_config({"feedback_on": 5, "feedback_off": 1, "bindings": [
        {"id": "rl", "action": "room.toggle", "msg": {"type": "note", "channel": 1, "number": 36}},
        {"id": "bo", "action": "blackout.toggle", "led": 3, "msg": {"type": "note", "channel": 1, "number": 38}},
    ]})
    m.connect("APC MINI 0", None)
    fb = be.outs["APC MINI 1"]
    assert wait_for(lambda: [0x90, 36, 1] in fb.sent and [0x90, 38, 1] in fb.sent)   # gedimmt = Note an mit „aus“-Wert
    state["room"] = True; state["blackout"] = True
    assert wait_for(lambda: [0x90, 36, 5] in fb.sent and [0x90, 38, 3] in fb.sent)
    cfg = m.config_dict()
    cfg["feedback_off"] = 0
    m.set_config(cfg)
    state["room"] = False
    assert wait_for(lambda: [0x80, 36, 0] in fb.sent)


def test_levels_as_cc_and_hit_notes(tmp_path):
    levels = {"bass": 0.0, "volume": 0.5, "buildup": 0.0}
    be = FakeBackend()
    m = M.Midi(DataStore(tmp_path / "d", use_git=False), lambda a, p: None, lambda: {}, backend=be,
               levels_fn=lambda: dict(levels))
    cfg = m.config_dict()
    cfg["out"]["cc"] = {"bass": {"number": 20}, "buildup": {"number": 21}, "volume": {"on": False, "number": 22}}
    m.set_config(cfg)
    m.start()
    try:
        m.connect(None, "Lichtsteuerung Loop")
        out = be.outs["Lichtsteuerung Loop"]
        assert wait_for(lambda: [0xB0, 20, 0] in out.sent and [0xB0, 21, 0] in out.sent)
        levels["bass"] = 1.0; levels["buildup"] = 0.5
        assert wait_for(lambda: [0xB0, 20, 127] in out.sent and [0xB0, 21, 64] in out.sent)
        time.sleep(0.1)
        assert sum(1 for x in out.sent if x == [0xB0, 20, 127]) == 1    # nur Änderungen
        assert not any(x[:2] == [0xB0, 22] for x in out.sent)          # abgeschaltet
        m.send_test("cc:buildup")
        assert wait_for(lambda: out.sent.count([0xB0, 21, 64]) == 2)   # nach dem Ausschlag wieder der echte Wert
        assert [0xB0, 21, 127] in out.sent
        m.triggers(frozenset({"kick_hit", "vocal_on"}))
        assert wait_for(lambda: [0x90, 45, 127] in out.sent and [0x90, 48, 127] in out.sent)
        assert not any(x[:2] == [0x90, 46] for x in out.sent)
    finally:
        m.stop()


def test_old_midi_json_gets_new_events(tmp_path):
    store = DataStore(tmp_path / "d", use_git=False)
    old = M.MidiConfig().model_dump(mode="json")
    for k in ("kick_hit", "snare_hit", "hihat_on", "vocal_on"):
        del old["out"]["events"][k]
    del old["out"]["cc"], old["feedback_on"], old["feedback_off"]
    store.write_json(M.FILE, old, "alt")
    m = M.Midi(store, lambda a, p: None, lambda: {}, backend=FakeBackend())
    assert m.config.out.events["snare_hit"].note == 46 and m.config.feedback_on == 127 and m.config.out.cc == {}


def test_out_events_only_in_section(rig):
    """Jans Wunsch: Beat-Note auf jeden Beat, aber nur solange Drop ist."""
    m, be, _, state = rig
    m.connect(None, "Lichtsteuerung Loop")
    out = be.outs["Lichtsteuerung Loop"]
    cfg = m.config_dict()
    assert cfg["out"]["events"]["beat"]["when"] == "always"
    cfg["out"]["events"]["beat"]["when"] = "drop"
    m.set_config(cfg)
    time.sleep(0.05)
    m.triggers(frozenset({"beat", "bar"}))
    assert wait_for(lambda: [0x90, 37, 127] in out.sent)          # Takt-Eins: immer
    assert [0x90, 36, 127] not in out.sent                         # Beat: gerade kein Drop
    state["section"] = "drop"
    time.sleep(0.05)
    m.triggers(frozenset({"beat"}))
    assert wait_for(lambda: [0x90, 36, 127] in out.sent)
    cfg["out"]["events"]["beat"]["when"] = "sonstwann"
    with pytest.raises(Exception):
        m.set_config(cfg)


def test_quiet_phase_note_and_condition(rig):
    """DnB-Abschnitte: eigene Note 49 beim Beginn der ruhigen Phase, Bedingung „ruhige Phase“ wählbar."""
    m, be, _, state = rig
    m.connect(None, "Lichtsteuerung Loop")
    out = be.outs["Lichtsteuerung Loop"]
    cfg = m.config_dict()
    assert cfg["out"]["events"]["quiet"]["note"] == 49
    cfg["out"]["events"]["beat"]["when"] = "quiet"
    m.set_config(cfg)
    state["section"] = "quiet"
    time.sleep(0.05)
    m.triggers(frozenset({"beat"}))
    assert wait_for(lambda: [0x90, 36, 127] in out.sent)


def test_silence_note_from_beat_detection(rig):
    """Jan: MIDI-Signal bei Stille, aus dem Zustand „Stille“ der Erkennung. Dazu eins, wenn die Musik wieder einsetzt."""
    m, be, _, state = rig
    m.connect(None, "Lichtsteuerung Loop")
    out = be.outs["Lichtsteuerung Loop"]
    cfg = m.config_dict()
    assert cfg["out"]["events"]["silence"]["note"] == 50 and cfg["out"]["events"]["music_on"]["note"] == 51
    state["section"] = "drop"
    time.sleep(0.05)
    state["section"] = "silence"
    assert wait_for(lambda: [0x90, 50, 127] in out.sent)
    assert [0x90, 51, 127] not in out.sent
    state["section"] = "drop"
    assert wait_for(lambda: [0x90, 51, 127] in out.sent)
    # Bedingung „nur in Stille“: Beat-Note läuft nur, solange Stille ist
    cfg = m.config_dict()
    cfg["out"]["events"]["bar"]["when"] = "silence"
    m.set_config(cfg)
    out.sent.clear()
    m.triggers(frozenset({"bar"}))
    time.sleep(0.1)
    assert [0x90, 37, 127] not in out.sent
    state["section"] = "silence"
    time.sleep(0.05)
    m.triggers(frozenset({"bar"}))
    assert wait_for(lambda: [0x90, 37, 127] in out.sent)


def _beat_ons(out, note=36):
    return sum(1 for s in out.sent if s == [0x90, note, 127])


def test_beat_rate_half_and_quarter(rig):
    """Tempo-Option: ½ sendet nur jeden 2. Beat (auf 1 und 3 des Takts), ¼ nur jeden 4."""
    m, be, _, _ = rig
    m.connect(None, "Lichtsteuerung Loop")
    out = be.outs["Lichtsteuerung Loop"]
    cfg = m.config_dict()
    assert cfg["out"]["events"]["beat"]["rate"] == 1.0
    cfg["out"]["events"]["beat"]["rate"] = 0.5
    m.set_config(cfg)
    time.sleep(0.05)
    for i in range(8):
        m.triggers(frozenset({"beat", "bar"}) if i % 4 == 0 else frozenset({"beat"}))
        time.sleep(0.03)
    assert wait_for(lambda: _beat_ons(out) == 4)
    cfg["out"]["events"]["beat"]["rate"] = 0.25
    m.set_config(cfg)
    out.sent.clear()
    for i in range(8):
        m.triggers(frozenset({"beat", "bar"}) if i % 4 == 0 else frozenset({"beat"}))
        time.sleep(0.03)
    time.sleep(0.1)
    assert _beat_ons(out) == 2
    cfg["out"]["events"]["beat"]["rate"] = 3
    with pytest.raises(Exception):
        m.set_config(cfg)


def test_beat_rate_double_uses_tempo(tmp_path):
    """2× und 4×: zusätzliche Signale gleichmäßig zwischen zwei Beats, Abstand aus dem erkannten Tempo."""
    be = FakeBackend()
    m = M.Midi(DataStore(tmp_path / "daten", use_git=False), lambda a, p: None,
               lambda: {"section": "normal"}, tempo_fn=lambda: (120.0, 0.0), backend=be)
    m.start()
    try:
        m.connect(None, "Lichtsteuerung Loop")
        out = be.outs["Lichtsteuerung Loop"]
        cfg = m.config_dict()
        cfg["out"]["events"]["beat"]["rate"] = 4
        m.set_config(cfg)
        time.sleep(0.05)
        m.triggers(frozenset({"beat"}))      # 120 BPM → 0,5 s pro Beat → alle 0,125 s ein Signal
        assert wait_for(lambda: _beat_ons(out) == 1, 0.1)
        time.sleep(0.2)
        assert _beat_ons(out) == 2
        assert wait_for(lambda: _beat_ons(out) == 4, 0.5)
        time.sleep(0.2)
        assert _beat_ons(out) == 4           # nicht über den nächsten Beat hinaus
    finally:
        m.stop()
