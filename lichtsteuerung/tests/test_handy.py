"""Handy verbinden: Adresse, zuletzt verbundene Geräte, Auswertung der Windows-Firewall."""

import json

from lichtsteuerung import handy

from test_integration import setup  # noqa: F401  (Fixture)

PRIVATE = [{"Name": "Proberaum", "NetworkCategory": "Private"}]
PUBLIC = [{"Name": "Proberaum", "NetworkCategory": 0}]          # ältere PowerShell: Zahl statt Text


def test_private_network_with_allow_rule_is_ok():
    r = handy.evaluate(PRIVATE, [{"DisplayName": "Python", "Action": "Allow", "Profile": "Private"}])
    assert r["ok"] and r["categories"] == ["Private"] and not r["problems"]


def test_jans_case_no_rule_for_private():
    """Jan, 12.12.: Handy kam nicht durch, Windows hatte Python nur für öffentliche Netze freigegeben."""
    r = handy.evaluate(PRIVATE, [{"DisplayName": "Python", "Action": "Allow", "Profile": "Public"}])
    assert not r["ok"] and "Privat" in r["problems"][0]


def test_block_rule_wins_and_public_network_is_named():
    rules = [{"DisplayName": "Python", "Action": 2, "Profile": 7}, {"DisplayName": "Python", "Action": 4, "Profile": 4}]
    r = handy.evaluate(PUBLIC, rules)
    assert not r["ok"]
    assert any("blockiert" in p for p in r["problems"])
    assert any("Öffentliches Netzwerk" in p for p in r["problems"])
    assert {x["action"] for x in r["rules"]} == {"Allow", "Block"}


def test_any_profile_and_no_network():
    assert handy.evaluate(PRIVATE, [{"DisplayName": "P", "Action": "Allow", "Profile": "Any"}])["ok"]
    assert not handy.evaluate([], [])["ok"]


def test_firewall_uses_powershell_only_on_windows():
    assert handy.firewall(platform="linux")["supported"] is False
    calls = []

    def run(cmd):
        calls.append(cmd)
        if "NetConnectionProfile" in cmd:
            return json.dumps(PRIVATE[0])                              # ein Netz: Objekt statt Liste
        return json.dumps([{"DisplayName": "Python", "Action": "Allow", "Profile": "Private, Public"}])
    r = handy.firewall(run=run, exe=r"C:\Licht\venv\Scripts\pythonw.exe", platform="win32")
    assert r["ok"] and len(calls) == 2
    assert r"C:\Licht\venv\Scripts\python.exe" in calls[1] and r"C:\Licht\venv\Scripts\pythonw.exe" in calls[1]
    broken = handy.firewall(run=lambda cmd: "kein json", platform="win32")
    assert broken["ok"] is None and "von Hand" in broken["note"]


def test_seen_and_url():
    handy._seen.clear()
    handy.note_remote("127.0.0.1")
    handy.note_remote("192.168.1.50")
    assert [d["ip"] for d in handy.seen()] == ["192.168.1.50"]
    assert handy.live_url(8080, "192.168.1.103") == "http://192.168.1.103:8080/live"
    assert handy.live_url(8080, "") is None


def test_api_handy_remembers_phone(setup):
    core, client, _ = setup
    handy._seen.clear()
    client.get("/api/live", environ_base={"REMOTE_ADDR": "192.168.50.23"})
    h = client.get("/api/handy").json
    assert h["url"] is None or h["url"].endswith("/live")
    assert [d["ip"] for d in h["seen"]] == ["192.168.50.23"]
    assert "firewall" not in h
    assert "firewall" in client.get("/api/handy?firewall=1").json
