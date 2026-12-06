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
    state = {"scene": None, "blackout": False, "flash": False, "strobe": False, "frozen": False,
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
        {"id": "s1", "action": "scene.activate", "params": {"scene": "glut"}},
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
    assert ran == [("scene.activate", {"scene": "glut"}), ("live.flash", {"on": True}), ("live.flash", {"on": False}),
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


def test_feedback_lights_active_scene_and_blackout(rig):
    m, be, _, state = rig
    m.set_config({"bindings": [
        {"id": "s1", "action": "scene.activate", "params": {"scene": "glut"}, "msg": {"type": "note", "channel": 1, "number": 36}},
        {"id": "s2", "action": "scene.activate", "params": {"scene": "feuer"}, "msg": {"type": "note", "channel": 1, "number": 37}},
        {"id": "bo", "action": "blackout.toggle", "msg": {"type": "note", "channel": 1, "number": 38}},
    ]})
    m.connect("APC MINI 0", None)
    fb = be.outs["APC MINI 1"]
    assert wait_for(lambda: len(fb.sent) >= 3)
    state["scene"] = "glut"; state["blackout"] = True
    assert wait_for(lambda: [0x90, 36, 127] in fb.sent and [0x90, 38, 127] in fb.sent)
    state["scene"] = "feuer"
    assert wait_for(lambda: [0x80, 36, 0] in fb.sent[-3:] and [0x90, 37, 127] in fb.sent[-3:])


def test_output_events_scenes_and_held_buttons(rig):
    m, be, _, state = rig
    m.ensure_scene_notes(["glut", "feuer"])
    assert m.config.out.scenes == {"glut": 60, "feuer": 61}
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
    state["scene"] = "feuer"
    assert wait_for(lambda: [0x90, 61, 127] in out.sent)
    # Abschaltbar und auf anderem Kanal
    cfg = m.config_dict()
    cfg["out"]["channel"] = 3
    cfg["out"]["events"]["beat"]["on"] = False
    m.set_config(cfg)
    out.sent.clear()
    m.triggers(frozenset({"beat", "drop"}))
    assert wait_for(lambda: [0x92, 38, 127] in out.sent)
    assert not any(x[:2] == [0x92, 36] for x in out.sent)
    m.send_test("scene:glut")
    assert wait_for(lambda: [0x92, 60, 127] in out.sent)


def test_scene_notes_skip_used_and_follow_deletes(rig):
    m, _, _, _ = rig
    cfg = m.config_dict()
    cfg["out"]["events"]["beat"]["note"] = 60
    cfg["out"]["scenes"] = {"alt": 61}
    m.set_config(cfg)
    m.ensure_scene_notes(["neu", "noch"])
    assert m.config.out.scenes == {"neu": 61, "noch": 62}       # 60 hat der Beat, „alt“ gibt es nicht mehr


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
    assert client.put("/api/midi", json={"bindings": [{"id": "x", "action": "a", "msg": {"type": "note", "channel": 17, "number": 1}}]}).status_code == 400
    ok = client.put("/api/midi", json={"bindings": [{"id": "x", "action": "tempo.tap"}]})
    assert ok.status_code == 200 and (core.store.path / "midi.json").exists()
    assert client.post("/api/midi/send", json={"what": "beat"}).status_code == 400   # kein Ausgang offen
    r = client.post("/api/midi/connect", json={"input": "Irgendwas", "output": None})
    assert r.status_code == 200 and core.settings.midi.input == "Irgendwas"
