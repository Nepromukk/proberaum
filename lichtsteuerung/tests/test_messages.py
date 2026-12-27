"""Protokoll für den Tab „Meldungen“: Eintragen, Wiederholungen, Datei, Mitschreiben der Programm-Meldungen, API."""

import json
import logging
import sys
import threading

import pytest

from lichtsteuerung import messages as mod
from lichtsteuerung.app import create_app
from lichtsteuerung.core import Core
from lichtsteuerung.messages import MessageLog, messages_path


@pytest.fixture
def core(tmp_path):
    return Core(tmp_path / "daten", use_git=False)


@pytest.fixture
def client(core):
    return create_app(core)[0].test_client()


def items(client):
    return client.get("/api/messages").json["items"]


# ---------- Protokoll ----------

def test_newest_first_and_only_after():
    m = MessageLog()
    m.add("error", "eins", "Editor")
    m.add("warn", "zwei", "Import", ["a", "b"])
    r = m.list()
    assert [x["text"] for x in r["items"]] == ["zwei", "eins"]
    assert r["items"][0]["details"] == ["a", "b"] and r["seq"] == m.seq == 2
    assert [x["text"] for x in m.list(after=1)["items"]] == ["zwei"]


def test_repeats_are_counted_and_move_up(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(mod.time, "time", lambda: now[0])
    m = MessageLog()
    m.add("error", "kaputt")
    m.add("error", "anders")
    now[0] += 60
    m.add("error", "kaputt")
    first, second = m.list()["items"]
    assert (first["text"], first["count"], first["first"], first["last"]) == ("kaputt", 2, 1000.0, 1060.0)
    assert second["text"] == "anders" and first["seq"] == 3
    m.add("error", "kaputt", details=["mit Zusatz"])      # andere Einzelheiten: eigener Eintrag
    now[0] += mod.REPEAT_S + 1
    m.add("error", "kaputt")                              # viel später: wieder ein eigener
    assert [x["count"] for x in m.list()["items"] if x["text"] == "kaputt"] == [1, 1, 2]


def test_limits():
    m = MessageLog()
    for i in range(mod.MAX_ITEMS + 20):
        m.add("error", f"Nr. {i}")
    assert len(m.list()["items"]) == mod.MAX_ITEMS and m.list()["items"][-1]["text"] == "Nr. 20"
    m.add("quatsch", "x" * 5000, "y" * 500, ["z" * 5000] * 200, trace="t" * 50000)
    x = m.list()["items"][0]
    assert x["level"] == "error" and len(x["text"]) == mod.MAX_TEXT and len(x["source"]) == 80
    assert len(x["details"]) == mod.MAX_DETAILS and len(x["details"][0]) == mod.MAX_DETAIL and len(x["trace"]) == mod.MAX_TRACE


def test_survives_restart_and_broken_file(tmp_path):
    p = messages_path(tmp_path)
    m = MessageLog(p)
    m.add("warn", "bleibt", details=["Punkt"])
    m.flush()
    again = MessageLog(p)
    assert again.list() == m.list()
    again.clear()
    again.flush()
    empty = MessageLog(p)
    assert empty.list()["items"] == [] and empty.seq == 2      # zählt weiter, sonst hält der Browser Neues für gesehen
    for broken in ("", "{", '{"seq": 1, "items": [{"id": 1}]}', "[]"):
        p.write_text(broken, encoding="utf-8")
        assert MessageLog(p).list() == {"seq": 0, "items": []}


def test_writes_by_itself_shortly_after(tmp_path, monkeypatch):
    monkeypatch.setattr(mod, "WRITE_DELAY_S", 0.01)
    p = messages_path(tmp_path)
    m = MessageLog(p)
    m.add("error", "eins")
    m._timer.join(3)
    m.add("error", "zwei")
    m._timer.join(3)
    assert [x["text"] for x in json.loads(p.read_text(encoding="utf-8"))["items"]] == ["eins", "zwei"]


def test_program_messages_are_recorded(monkeypatch):
    root = logging.getLogger()
    before = list(root.handlers)
    monkeypatch.setattr(threading, "excepthook", threading.excepthook)
    monkeypatch.setattr(sys, "excepthook", sys.excepthook)
    m = MessageLog()
    m.install()
    try:
        logging.getLogger("lichtsteuerung.audio.engine").warning("Eingang %s ist weg", "USB")
        logging.getLogger("lichtsteuerung.core").info("nur Info")
        try:
            raise ValueError("Zahl fehlt")
        except ValueError:
            logging.getLogger("lichtsteuerung.engine").exception("Effekt fehlerhaft")

        def die():
            raise RuntimeError("weg")
        t = threading.Thread(target=die, name="probe")
        t.start()
        t.join()
    finally:
        root.handlers[:] = before
    thread, effect, audio = m.list()["items"]
    assert (audio["level"], audio["source"], audio["text"]) == ("warn", "Programm › Audio", "Eingang USB ist weg")
    assert (effect["level"], effect["source"], effect["text"]) == ("error", "Programm › Effekte", "Effekt fehlerhaft: Zahl fehlt")
    assert "ValueError: Zahl fehlt" in effect["trace"] and not audio["trace"]
    assert thread["text"] == "Thread probe abgebrochen: weg"


# ---------- API ----------

FX = {"name": "Probe", "layers": [{"generator": "gradient", "colors": ["#ff0000"], "opacity": 3}]}


def test_effect_import_keeps_every_correction(client):
    r = client.post("/api/effects/import", json={"text": json.dumps({**FX, "blub": 1})})
    m, = items(client)
    assert m["level"] == "warn" and m["source"] == "Import" and m["text"] == "Effekt „Probe“ eingelesen: 2 Hinweise"
    assert m["details"] == r.json["warnings"] and len(m["details"]) == 2
    client.delete("/api/messages")
    client.post("/api/effects/import", json={"text": json.dumps({**FX, "layers": [{"generator": "gradient"}]})})
    assert items(client) == []     # nichts korrigiert, nichts zu melden


def test_pasted_effect_with_presets_says_what_is_missing(client):
    r = client.post("/api/effects/import", json={"text": json.dumps(
        {"name": "Probe", "layers": [{"generator": "gradient"}], "presets": {"couch": {"name": "Couch", "changes": {}}}})})
    assert r.status_code == 200 and len(r.json["warnings"]) == 1
    assert "Presets sind nicht dabei" in r.json["warnings"][0] and "Datei" in r.json["warnings"][0]


def test_file_import_logs_failures_and_corrections(client):
    r = client.post("/api/import", json={"files": [{"name": "a.json", "text": json.dumps(FX)},
                                                   {"name": "kaputt.json", "text": "{"}]})
    assert sorted(x["status"] for x in r.json["results"]) == ["failed", "new"]
    got = {m["level"]: m for m in items(client)}
    assert got["warn"]["text"] == "Effekt „Probe“ importiert: 1 Hinweis" and "opacity" in got["warn"]["details"][0]
    assert got["error"]["text"].startswith("kaputt.json nicht importiert: ")


def test_report_from_browser(core, client):
    assert client.post("/api/messages/report", json={"level": "error", "text": "Speichern ging nicht",
                                                     "source": "Editor › Audio", "age": 30}).status_code == 204
    m, = items(client)
    assert m["text"] == "Speichern ging nicht" and m["source"] == "Editor › Audio"
    assert 25 < mod.time.time() - m["last"] < 40
    assert core.live()["messages"] == core.messages.seq == 1
    assert client.get("/api/messages?after=1").json["items"] == []


def test_without_pin_only_reporting(client):
    away = {"REMOTE_ADDR": "192.168.1.50"}
    client.put("/api/pin", json={"pin": "1234"})
    guest = client.application.test_client()
    assert guest.post("/api/messages/report", json={"text": "weg", "source": "Live-Ansicht"}, environ_base=away).status_code == 204
    assert guest.get("/api/messages", environ_base=away).status_code == 401
    assert guest.delete("/api/messages", environ_base=away).status_code == 401
    assert items(client)[0]["source"] == "Live-Ansicht (192.168.1.50)"
