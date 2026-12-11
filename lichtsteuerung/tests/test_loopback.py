"""Ausgänge mithören: Windows über ein nachgebautes PyAudioWPatch, Linux über nachgebaute pactl/parec."""

import sys
import textwrap
import threading
import time
import types

import numpy as np
import pytest

from lichtsteuerung.audio import loopback
from lichtsteuerung.audio.analysis import HOP
from lichtsteuerung.audio.engine import AudioEngine
from lichtsteuerung.audio.sources import list_devices
from lichtsteuerung.models import AudioSettings


class FakeStream:
    def __init__(self, channels, frames, cb, chunks):
        self.channels, self.frames, self.cb, self.chunks = channels, frames, cb, chunks
        self.running = False

    def get_input_latency(self):
        return 0.012

    def start_stream(self):
        self.running = True

        def run():
            # ungerade Blockgröße, Kanal 1 = 0.5, Kanal 2 = -0.5, weitere Kanäle 0.9 (sollen wegfallen)
            for _ in range(self.chunks):
                if not self.running:
                    return
                a = np.zeros((self.frames, self.channels), np.float32)
                a[:, 0], a[:, 1] = 0.5, -0.5
                a[:, 2:] = 0.9
                self.cb(a.tobytes(), self.frames, {}, 0)
                time.sleep(0.003)
        threading.Thread(target=run, daemon=True).start()

    def stop_stream(self):
        self.running = False

    def close(self):
        pass


def fake_pyaudio(chunks=12):
    devs = [
        {"index": 7, "name": "Lautsprecher (Realtek(R) Audio) [Loopback]", "maxInputChannels": 6,
         "defaultSampleRate": 48000.0, "defaultLowInputLatency": 0.003, "isLoopbackDevice": True},
        {"index": 8, "name": "Kopfhörer (USB) [Loopback]", "maxInputChannels": 2,
         "defaultSampleRate": 44100.0, "defaultLowInputLatency": 0.003, "isLoopbackDevice": True},
    ]
    mod = types.SimpleNamespace(paFloat32=1, paContinue=0, opened=[])

    class PyAudio:
        def get_loopback_device_info_generator(self):
            yield from devs

        def get_default_wasapi_loopback(self):
            return devs[0]

        def open(self, format, channels, rate, input, input_device_index, frames_per_buffer, stream_callback):
            assert input and format == 1
            mod.opened.append((input_device_index, channels, rate))
            return FakeStream(channels, 300, stream_callback, chunks)

        def terminate(self):
            pass
    mod.PyAudio = PyAudio
    return mod


@pytest.fixture
def windows(monkeypatch):
    mod = fake_pyaudio()
    monkeypatch.setattr(loopback, "_platform", lambda: "win32")
    monkeypatch.setattr(loopback, "_pyaudio", lambda: mod)
    return mod


def collect():
    got = []
    return got, lambda block, mono_end, audio_end: got.append(block)


def test_windows_lists_outputs_as_inputs(windows):
    entries, note = loopback.list_loopback()
    assert note is None
    assert [e["value"] for e in entries] == ["loopback:Lautsprecher (Realtek(R) Audio)", "loopback:Kopfhörer (USB)"]
    assert entries[0]["default"] and not entries[1]["default"]
    assert entries[0]["name"].endswith("mithören") and entries[0]["kind"] == "loopback"
    # Auch ohne sounddevice/PortAudio stehen die Ausgänge in der Liste
    assert any(x.get("kind") == "loopback" for x in list_devices()["inputs"])


def test_windows_missing_package_gives_hint(monkeypatch):
    monkeypatch.setattr(loopback, "_platform", lambda: "win32")
    monkeypatch.setattr(loopback, "_pyaudio", lambda: None)
    entries, note = loopback.list_loopback()
    assert entries == [] and "pip install" in note
    with pytest.raises(RuntimeError):
        loopback.LoopbackInput("loopback:", lambda *a: None)


def test_windows_capture_blocks_and_silence(windows):
    got, handler = collect()
    src = loopback.LoopbackInput("loopback:", handler, exclusive=True)
    try:
        assert windows.opened == [(7, 6, 48000)]          # Standard-Ausgang, alle Kanäle öffnen
        assert src.sr == 48000 and src.channels == 2 and src.note   # exklusiv geht nicht: Hinweis
        time.sleep(0.4)
        assert got, "keine Blöcke"
        assert all(b.shape == (HOP, 2) for b in got)          # immer HOP Samples, höchstens 2 Kanäle
        real = [b for b in got if b.any()]
        assert len(real) == (12 * 300) // HOP and np.allclose(real[0][:, 0], 0.5) and np.allclose(real[0][:, 1], -0.5)
        n = len(got)
        time.sleep(0.3)                                       # Musik aus: WASAPI liefert nichts mehr
        silent = got[n:]
        assert len(silent) >= 10 and not any(b.any() for b in silent)
        st = src.status()
        assert st["kind"] == "live" and st["loopback"] and st["device"] == "Lautsprecher (Realtek(R) Audio)"
    finally:
        src.stop()


def test_windows_jittery_packets_get_no_zero_blocks(windows, monkeypatch):
    """WASAPI liefert in unregelmäßigen Paketen (hier 960 Samples alle 20–40 ms). Dazwischen dürfen keine
    Nullblöcke landen, sonst ist die Musik zerhackt (Ursache der festen 174 BPM beim Mithören)."""
    import random
    random.seed(1)

    def start_stream(self):
        self.running = True

        def run():
            for _ in range(25):
                if not self.running:
                    return
                a = np.full((960, self.channels), 0.5, np.float32)
                self.cb(a.tobytes(), 960, {}, 0)
                time.sleep(random.choice([0.02, 0.03, 0.04]))
        threading.Thread(target=run, daemon=True).start()
    monkeypatch.setattr(FakeStream, "start_stream", start_stream)
    got, handler = collect()
    src = loopback.LoopbackInput("loopback:", handler)
    try:
        time.sleep(0.9)
        real = [i for i, b in enumerate(got) if b.any()]
        assert real and not any(not got[i].any() for i in range(real[0], real[-1]))   # keine Nullen mitten drin
        assert len(real) == (25 * 960) // HOP
    finally:
        src.stop()


def test_windows_pick_by_name(windows):
    src = loopback.LoopbackInput("loopback:Kopfhörer (USB)", lambda *a: None)
    src.stop()
    assert windows.opened[-1] == (8, 2, 44100)
    with pytest.raises(RuntimeError, match="nicht gefunden"):
        loopback.LoopbackInput("loopback:Gibts nicht", lambda *a: None)


def test_engine_uses_loopback_and_can_record(windows, tmp_path):
    eng = AudioEngine(AudioSettings(input_device="loopback:Lautsprecher (Realtek(R) Audio)"), tmp_path)
    try:
        eng.start_live()
        time.sleep(0.2)
        st = eng.status()["source"]
        assert st["kind"] == "live" and st["loopback"]
        name = eng.start_recording()
        time.sleep(0.2)
        eng.stop_recording()
        assert (tmp_path / name).stat().st_size > 0
    finally:
        eng.shutdown()


@pytest.mark.skipif(sys.platform == "win32", reason="nachgebaute pactl/parec sind Shell-Skripte")
def test_linux_monitor_sources(monkeypatch, tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "pactl").write_text(textwrap.dedent(f"""\
        #!{sys.executable}
        import json, sys
        a = sys.argv[1:]
        if a == ["--format=json", "list", "sources"]:
            print(json.dumps([
                {{"name": "alsa_input.mic", "description": "Mikrofon"}},
                {{"name": "alsa_output.speaker.monitor", "description": "Monitor of Lautsprecher"}},
            ]))
        elif a == ["get-default-sink"]:
            print("alsa_output.speaker")
        else:
            sys.exit(1)
        """))
    (bin_dir / "parec").write_text(textwrap.dedent(f"""\
        #!{sys.executable}
        import sys, time
        import numpy as np
        assert "--device=alsa_output.speaker.monitor" in sys.argv, sys.argv
        out = sys.stdout.buffer
        for _ in range(8):
            out.write(np.full((300, 2), 0.25, np.float32).tobytes()); out.flush()
            time.sleep(0.005)
        time.sleep(5)
        """))
    for f in bin_dir.iterdir():
        f.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}:{__import__('os').environ['PATH']}")
    monkeypatch.setattr(loopback, "_platform", lambda: "linux")
    entries, note = loopback.list_loopback()
    assert note is None
    assert [e["value"] for e in entries] == ["loopback:alsa_output.speaker.monitor"]
    assert entries[0]["default"] and entries[0]["hostapi"] == "PulseAudio-Monitor"
    got, handler = collect()
    src = loopback.LoopbackInput("loopback:", handler)
    try:
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline and sum(1 for b in got if b.any()) < (8 * 300) // HOP:
            time.sleep(0.02)
        real = [b for b in got if b.any()]
        assert len(real) == (8 * 300) // HOP and np.allclose(real[0], 0.25)
        assert src.status()["device"] == "Monitor of Lautsprecher"
    finally:
        src.stop()


def test_macos_explains_blackhole(monkeypatch):
    monkeypatch.setattr(loopback, "_platform", lambda: "darwin")
    entries, note = loopback.list_loopback()
    assert entries == [] and "BlackHole" in note
