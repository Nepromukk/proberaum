"""Soundkarte während des Betriebs aus- und wieder einstecken, Geräte neu einlesen (Knopf ↻)."""

import sys
import threading
import time

import numpy as np
import pytest
import soundfile as sf

from lichtsteuerung.audio import sources
from lichtsteuerung.audio.engine import AudioEngine, AudioError
from lichtsteuerung.models import AudioSettings

from audiogen import SR, track


class PlugSD:
    """Ersetzt sounddevice wie PortAudio: Die Geräteliste wird nur beim Initialisieren eingelesen.
    Ausstecken lässt offene Streams verstummen (kein Rückruf mehr, nicht mehr aktiv)."""

    def __init__(self, signal):
        self.signal = np.stack([signal, signal], axis=1).astype(np.float32)
        self.plugged = [self._dev("Lautsprecher", out=True), self._dev("USB Audio CODEC"), self._dev("USB Audio CODEC", out=True)]
        self.devs = list(self.plugged)      # was PortAudio gerade kennt
        self.streams = []
        self.opened = []
        self.rescans = 0
        self._initialized = 1
        self.calls = []                     # (was, Thread) für alles, was unter Windows COM braucht

    def _note(self, what):
        self.calls.append((what, threading.current_thread()))

    @staticmethod
    def _dev(name, out=False):
        return {"name": name, "hostapi": 0, "max_input_channels": 0 if out else 2, "max_output_channels": 2 if out else 0,
                "default_samplerate": SR, "default_low_input_latency": 0.003, "default_low_output_latency": 0.003}

    # --- wie sounddevice ---
    def _terminate(self):
        assert not [s for s in self.streams if s.open], "Streams müssen vor dem Neu-Einlesen zu sein"
        self._note("terminate")
        self._initialized -= 1
        self.devs = []

    def _initialize(self):
        self._note("initialize")
        self._initialized += 1
        self.devs = list(self.plugged)
        self.rescans += 1

    def query_hostapis(self, i=None):
        apis = [{"name": "Windows WASAPI", "default_input_device": self._first("max_input_channels"),
                 "default_output_device": self._first("max_output_channels")}]
        return apis if i is None else apis[i]

    def _first(self, key):
        return next((i for i, d in enumerate(self.devs) if d[key] > 0), -1)

    def query_devices(self, dev=None, kind=None):
        if dev is None and kind is None:
            return list(self.devs)
        if dev is None:
            dev = self._first("max_input_channels" if kind == "input" else "max_output_channels")
        return self.devs[dev]

    def WasapiSettings(self, exclusive=False):
        return {"exclusive": exclusive}

    def InputStream(self, **kw):
        return self._stream(kw, "in")

    def OutputStream(self, **kw):
        return self._stream(kw, "out")

    def _stream(self, kw, kind):
        self._note("open")
        dev = self.devs[kw["device"]]
        if dev not in self.plugged:
            raise RuntimeError("Invalid device")   # wie PortAudio bei einem verschwundenen Gerät
        s = FakeStream(self, kw, kind, dev["name"])
        self.streams.append(s)
        self.opened.append(kw)
        return s

    # --- Hände am Kabel ---
    def unplug(self, name):
        self.plugged = [d for d in self.plugged if d["name"] != name]
        for s in self.streams:
            if s.name == name:
                s.dead = True

    def plug(self, name, out=False):
        self.plugged.insert(0, self._dev(name, out))   # andere Nummer als vorher


class FakeStream:
    def __init__(self, fake, kw, kind, name):
        self.fake, self.kw, self.kind, self.name = fake, kw, kind, name
        self.latency = 0.003 if kind == "in" else max(kw["latency"], 0.003)
        self.running = self.dead = False
        self.open = True

    @property
    def active(self):
        return self.running and not self.dead

    def start(self):
        self.fake._note("start")
        self.running = True
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        hop, i = self.kw["blocksize"], 0
        sig = self.fake.signal
        out = np.zeros((hop, self.kw["channels"]), np.float32)
        while self.running and not self.dead:
            if self.kind == "in":
                self.kw["callback"](sig[i % (len(sig) - hop):][:hop], hop, None, None)
                i += hop
            else:
                self.kw["callback"](out, hop, None, None)
            time.sleep(hop / SR)

    def stop(self):
        self.running = False

    abort = stop

    def close(self):
        self.fake._note("close-dead" if self.dead else "close")   # tot: im Hintergrund, darf woanders sein
        self.open = False


@pytest.fixture
def fake(monkeypatch):
    sig, _, _ = track(bpm=174, intro_bars=4, breakdown_bars=0, drop_bars=0)
    f = PlugSD(sig)
    monkeypatch.setattr(sources, "sounddevice", lambda: f)
    return f


def fast(eng):
    eng.WATCH_S, eng.RETRY_S = 0.05, 0.2
    return eng


def wait(cond, timeout=4.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.02)
    return False


def test_unplugged_input_goes_quiet_and_reconnects(tmp_path, fake):
    eng = fast(AudioEngine(AudioSettings(input_device="USB Audio CODEC"), tmp_path))
    try:
        eng.start_live()
        assert wait(lambda: eng.status()["levels"].get("volume", 0) > 0)
        eng.start_recording()
        fake.unplug("USB Audio CODEC")
        assert wait(lambda: eng.status()["reconnecting"] is not None)
        st = eng.status()
        assert st["source"]["kind"] == "off" and st["recording"] is None   # Aufnahme sauber beendet
        assert "ist weg" in st["error"] and st["reconnecting"]["device"] == "USB Audio CODEC"
        assert all(v == 0 for v in eng.context(0.02).levels.values())     # Licht hängt nicht auf alten Pegeln
        time.sleep(0.5)
        assert eng.source is None                                         # nicht da: wartet weiter
        fake.plug("USB Audio CODEC")
        assert wait(lambda: eng.source is not None)
        st = eng.status()
        assert st["source"]["kind"] == "live" and st["error"] is None and st["reconnecting"] is None
        assert fake.opened[-1]["device"] == 0          # neue Nummer nach dem Neu-Einlesen
        assert fake.rescans >= 1
        assert wait(lambda: eng.status()["levels"].get("volume", 0) > 0)
    finally:
        eng.shutdown()


def test_stop_while_unplugged_stops_searching(tmp_path, fake):
    eng = fast(AudioEngine(AudioSettings(input_device="USB Audio CODEC"), tmp_path))
    try:
        eng.start_live()
        fake.unplug("USB Audio CODEC")
        assert wait(lambda: eng.status()["reconnecting"] is not None)
        eng.stop_source()
        fake.plug("USB Audio CODEC")
        time.sleep(0.5)
        assert eng.source is None and eng.status()["reconnecting"] is None
    finally:
        eng.shutdown()


def test_autostart_waits_for_card_plugged_in_later(tmp_path, fake):
    fake.unplug("USB Audio CODEC")
    fake.devs = list(fake.plugged)
    eng = fast(AudioEngine(AudioSettings(input_device="USB Audio CODEC"), tmp_path))
    try:
        with pytest.raises(AudioError):
            eng.start_live(retry=True)
        assert eng.status()["reconnecting"]["kind"] == "live"
        fake.plug("USB Audio CODEC")
        assert wait(lambda: eng.source is not None)
        assert eng.status()["error"] is None
    finally:
        eng.shutdown()


def test_windows_renumbered_card_is_found(fake):
    fake.devs = [fake._dev("Line (2- UMC204HD)")]
    assert sources.resolve_device("Line (UMC204HD)", "input") == 0
    fake.devs = [fake._dev("2- UMC204HD")]
    assert sources.resolve_device("UMC204HD", "input") == 0
    with pytest.raises(RuntimeError):
        sources.resolve_device("Anderes Gerät", "input")


def test_refresh_button_finds_new_card_and_reopens_input(tmp_path, fake):
    eng = fast(AudioEngine(AudioSettings(input_device="USB Audio CODEC"), tmp_path))
    try:
        eng.start_live()
        fake.plug("Studio-Interface")
        assert "Studio-Interface" not in [d["name"] for d in eng.devices()["inputs"]]   # PortAudio kennt es noch nicht
        old = fake.streams[-1]
        res = eng.refresh_devices()
        assert "Studio-Interface" in [d["name"] for d in res["inputs"]]
        assert res["result"] == "Eingang neu geöffnet"
        assert not old.open and fake.streams[-1] is not old and eng.source is not None
        assert eng.status()["source"]["kind"] == "live"
    finally:
        eng.shutdown()


def test_refresh_without_source_just_rescans(tmp_path, fake):
    eng = AudioEngine(AudioSettings(), tmp_path)
    try:
        fake.plug("Neue Karte")
        res = eng.refresh_devices()
        assert "Neue Karte" in [d["name"] for d in res["inputs"]] and res["result"] is None
    finally:
        eng.shutdown()


def test_unplugged_file_output_plays_on_silently_and_comes_back(tmp_path, fake):
    sig, _, _ = track(bpm=174, intro_bars=8, breakdown_bars=0, drop_bars=0)
    sf.write(tmp_path / "t.wav", sig, SR)
    eng = fast(AudioEngine(AudioSettings(output_device="USB Audio CODEC"), tmp_path))
    try:
        eng.open_file("t.wav")
        eng.play(True)
        assert wait(lambda: eng.status()["source"]["position"] > 0.2)
        assert eng.status()["source"]["audible"]
        fake.unplug("USB Audio CODEC")
        assert wait(lambda: not eng.status()["source"]["audible"])
        st = eng.status()["source"]
        assert "ist weg" in st["output_error"]
        p0 = st["position"]
        assert wait(lambda: eng.status()["source"]["position"] > p0 + 0.3)   # läuft stumm im Takt weiter
        fake.plug("USB Audio CODEC", out=True)

        def back():   # Stream offen, dann Fehlertext und „verbindet neu“ gelöscht: drei Schritte im Überwachungs-Thread
            st = eng.status()
            return st["source"]["audible"] and st["source"]["output_error"] is None and st["reconnecting"] is None
        assert wait(back)
        st = eng.status()
        p1 = st["source"]["position"]
        assert wait(lambda: eng.status()["source"]["position"] > p1 + 0.2)   # Ausgabe übernimmt den Takt
    finally:
        eng.shutdown()


def test_refresh_api(tmp_path, fake):
    from lichtsteuerung.app import create_app
    from lichtsteuerung.core import Core

    core = Core(tmp_path / "d", use_git=False)
    try:
        app, _ = create_app(core)
        fake.plug("Neue Karte")
        r = app.test_client().post("/api/audio/devices/refresh")
        assert r.status_code == 200
        assert "Neue Karte" in [d["name"] for d in r.json["inputs"]]
    finally:
        core.audio.shutdown()


# ---------- Windows: alles an PortAudio im selben Thread ----------

def in_new_thread(fn):
    """Wie eine Anfrage an den Webserver: jede kommt aus einem neuen Thread."""
    box = {}

    def run():
        try:
            box["result"] = fn()
        except Exception as e:
            box["error"] = e
    t = threading.Thread(target=run)
    t.start()
    t.join(5)
    if "error" in box:
        raise box["error"]
    return box.get("result")


def test_portaudio_calls_stay_in_one_thread(tmp_path, fake):
    """Einlesen, Öffnen, Starten und Schließen müssen unter Windows im selben Thread passieren (COM), sonst
    kommen „Invalid device“, „Unanticipated host error“ oder „Failed to load ASIO driver“."""
    eng = fast(AudioEngine(AudioSettings(input_device="USB Audio CODEC"), tmp_path))
    try:
        in_new_thread(eng.start_live)
        in_new_thread(eng.refresh_devices)                 # Knopf ↻: liest neu ein und öffnet wieder
        fake.unplug("USB Audio CODEC")
        assert wait(lambda: eng.status()["reconnecting"] is not None)
        fake.plug("USB Audio CODEC")
        assert wait(lambda: eng.source is not None)       # Überwachung verbindet neu
        in_new_thread(lambda: eng.start_live("USB Audio CODEC"))
        in_new_thread(eng.stop_source)
    finally:
        eng.shutdown()
    kinds = [w for w, _ in fake.calls]
    for k in ("terminate", "initialize", "open", "start", "close"):
        assert k in kinds
    threads = {t for w, t in fake.calls if w != "close-dead"}
    assert len(threads) == 1 and threads.pop().name == "portaudio"


def test_sounddevice_is_loaded_in_portaudio_thread(monkeypatch, fake):
    loaded = []
    monkeypatch.undo()   # echtes sources.sounddevice, nur das Laden selbst ersetzt
    monkeypatch.setattr(sources, "_sd_loaded", None)
    monkeypatch.delitem(sys.modules, "sounddevice", raising=False)

    def load():
        loaded.append(threading.current_thread().name)
        sources._sd_loaded = fake
        sys.modules["sounddevice"] = fake
        return fake
    monkeypatch.setattr(sources, "_import_sd", load)
    try:
        assert in_new_thread(sources.sounddevice) is fake
        assert in_new_thread(sources.sounddevice) is fake    # danach ohne Umweg
        assert loaded == ["portaudio"]
    finally:
        sys.modules.pop("sounddevice", None)


class HostErr:
    """Letzte Treiber-Meldung wie Pa_GetLastHostErrorInfo."""

    def __init__(self, api, code, text):
        self.hostApiType, self.errorCode, self.errorText = api, code, text.encode()


def with_host_errors(sd, now):
    sd._lib = type("Lib", (), {"Pa_GetLastHostErrorInfo": staticmethod(lambda: now[0])})()
    sd._ffi = type("Ffi", (), {"string": staticmethod(lambda b: b)})()
    return sd


class PortAudioError(Exception):
    pass


def test_stale_driver_message_is_dropped(fake):
    now = [HostErr(11, 0, "WdmSyncIoctl: DeviceIoControl GLE = 0x00000492")]   # vom Einlesen (WDM-KS)
    sd = with_host_errors(fake, now)
    e = PortAudioError("Error starting stream: Unanticipated host error", -9999, (3, 0, "WdmSyncIoctl: ..."))
    msg = sources.describe_error(sd, e, sources._host_error(sd), "Eingang „X“ (Windows WASAPI)")
    assert msg == ("Eingang „X“ (Windows WASAPI) lässt sich nicht öffnen: "
                   "Error starting stream: Unanticipated host error [PaErrorCode -9999]")


@pytest.mark.parametrize("api, code, text, expect", [
    (13, -2147024891, "UNKNOWN ERROR", "Datenschutz und Sicherheit › Mikrofon"),      # E_ACCESSDENIED
    (13, -2004287478, "AUDCLNT_E_DEVICE_IN_USE", "für sich allein"),
    (3, 0, "Failed to load ASIO driver", "ASIO-Treiber ließ sich nicht laden"),
])
def test_fresh_driver_message_explains(fake, api, code, text, expect):
    now = [HostErr(11, 0, "alt")]
    sd = with_host_errors(fake, now)
    before = sources._host_error(sd)
    now[0] = HostErr(api, code, text)
    msg = sources.describe_error(sd, PortAudioError("Error opening InputStream: Invalid device", -9996), before, "Eingang „X“")
    assert "[PaErrorCode -9996]" in msg and text in msg and expect in msg
    if api == 13:
        assert f"0x{code & 0xFFFFFFFF:08X}" in msg


def test_open_error_names_device_and_cleans_up(tmp_path, fake, monkeypatch):
    now = [HostErr(11, 0, "alt")]
    with_host_errors(fake, now)

    def refuse(**kw):
        now[0] = HostErr(13, -2147024891, "UNKNOWN ERROR")
        raise PortAudioError("Error opening InputStream: Invalid device", -9996)
    monkeypatch.setattr(fake, "InputStream", refuse)
    eng = AudioEngine(AudioSettings(input_device="USB Audio CODEC"), tmp_path)
    try:
        with pytest.raises(AudioError) as err:
            in_new_thread(eng.start_live)
        msg = str(err.value)
        assert msg.startswith("Eingang „USB Audio CODEC“ (Windows WASAPI) lässt sich nicht öffnen: Error opening")
        assert "Desktop-Apps" in msg and eng.status()["error"] == msg
    finally:
        eng.shutdown()
    time.sleep(0.3)
    assert not [t for t in threading.enumerate() if t.name == "audio-live"]   # Verarbeitung nicht liegen gelassen
