"""ASIO unter Windows: erst nach erfolgreichem Test in einem eigenen Prozess, Ausgabe bleibt bei WASAPI."""

import json
import os
import subprocess
import sys

import pytest

from lichtsteuerung.audio import sources


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    monkeypatch.setattr(sources, "_asio", {"wanted": False, "probe": None})
    monkeypatch.delitem(sys.modules, "sounddevice", raising=False)
    os.environ.pop("SD_ENABLE_ASIO", None)
    yield
    os.environ.pop("SD_ENABLE_ASIO", None)


def fake_run(stdout="", stderr="", code=0, exc=None):
    def run(cmd, **kw):
        assert cmd[1] == "-c" and "SD_ENABLE_ASIO" in cmd[2]
        if exc:
            raise exc
        return subprocess.CompletedProcess(cmd, code, stdout, stderr)
    return run


def test_probe_results(monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(subprocess, "run", fake_run(json.dumps({"asio": True, "devices": ["MOTU M Series"]}) + "\n"))
    assert sources.probe_asio() == {"ok": True, "devices": ["MOTU M Series"], "error": None}
    monkeypatch.setattr(subprocess, "run", fake_run(json.dumps({"asio": False, "devices": []})))
    assert "pip install" in sources.probe_asio()["error"]
    monkeypatch.setattr(subprocess, "run", fake_run(json.dumps({"asio": True, "devices": []})))
    assert "Kein ASIO-Treiber" in sources.probe_asio()["error"]
    monkeypatch.setattr(subprocess, "run", fake_run(stderr="Traceback\nOSError: access violation", code=1))
    assert sources.probe_asio()["error"].endswith("abgestürzt: OSError: access violation")
    monkeypatch.setattr(subprocess, "run", fake_run(exc=subprocess.TimeoutExpired("python", 20)))
    assert "antworten nicht" in sources.probe_asio()["error"]


def test_probe_only_on_windows(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    r = sources.probe_asio()
    assert not r["ok"] and "nur unter Windows" in r["error"]


def test_asio_loaded_only_after_successful_probe(monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    calls = []
    monkeypatch.setattr(sources, "probe_asio",
                        lambda: calls.append(1) or {"ok": True, "devices": ["X"], "error": None})
    sources.configure_asio(True)
    sources._prepare_load()
    assert os.environ.get("SD_ENABLE_ASIO") == "1"
    sources._prepare_load()
    assert len(calls) == 1                      # Ergebnis wird gemerkt
    # Treiber hängt: ohne ASIO weiter, Fehler sichtbar
    monkeypatch.setattr(sources, "probe_asio", lambda: {"ok": False, "devices": [], "error": "hängt"})
    sources.configure_asio(False)
    sources.configure_asio(True)                # Wunsch geändert: neu testen
    sources._prepare_load()
    assert "SD_ENABLE_ASIO" not in os.environ
    st = sources.asio_status()
    assert st["wanted"] and not st["active"] and st["error"] == "hängt" and not st["restart_needed"]
    sources.configure_asio(False)
    sources._prepare_load()
    assert "SD_ENABLE_ASIO" not in os.environ


def test_restart_needed_when_already_loaded_without_asio(monkeypatch):
    class LoadedWithoutAsio:
        @staticmethod
        def query_hostapis():
            return [{"name": "MME"}, {"name": "Windows WASAPI"}]
    monkeypatch.setitem(sys.modules, "sounddevice", LoadedWithoutAsio)
    sources.configure_asio(True, {"ok": True, "devices": ["MOTU M Series"], "error": None})
    st = sources.asio_status()
    assert st["restart_needed"] and not st["active"] and st["devices"] == ["MOTU M Series"]


class AsioSD:
    def query_hostapis(self, i=None):
        apis = [{"name": "MME", "default_input_device": 0, "default_output_device": 1},
                {"name": "Windows WASAPI", "default_input_device": 2, "default_output_device": 3},
                {"name": "ASIO", "default_input_device": 4, "default_output_device": 4}]
        return apis if i is None else apis[i]

    def query_devices(self, dev=None, kind=None):
        d = lambda name, api, i, o: {"name": name, "hostapi": api, "max_input_channels": i, "max_output_channels": o,
                                     "default_samplerate": 48000, "default_low_input_latency": 0.003,
                                     "default_low_output_latency": 0.003}
        devs = [d("Line In (MOTU M Series)", 0, 2, 0), d("Lautsprecher (MOTU M Series)", 0, 0, 2),
                d("Line In (MOTU M Series)", 1, 2, 0), d("Lautsprecher (MOTU M Series)", 1, 0, 2),
                d("MOTU M Series", 2, 6, 4)]
        return devs if dev is None else devs[dev]


def test_input_prefers_asio_output_prefers_wasapi(monkeypatch):
    monkeypatch.setattr(sources, "sounddevice", lambda: AsioSD())
    assert sources.resolve_device(None, "input") == 4
    assert sources.resolve_device("MOTU M Series", "input") == 4
    assert sources.resolve_device(None, "output") == 3       # Datei-Ausgabe sperrt die Karte nicht
    assert sources.resolve_device("MOTU", "output") == 3
    listed = sources.list_devices()
    assert {x["hostapi"] for x in listed["inputs"]} == {"ASIO", "Windows WASAPI"}
