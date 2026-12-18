"""Audioquellen: Live-Eingang (Soundkarte), Datei-Wiedergabe, Aufnahme.

sounddevice (PortAudio) wird erst bei Bedarf geladen. Fehlt es oder gibt es kein
Ausgabegerät, läuft die Datei-Wiedergabe stumm im Echtzeit-Takt weiter, die Analyse
und damit das Licht funktionieren trotzdem.
"""

from __future__ import annotations

import collections
import contextlib
import json
import logging
import os
import queue
import re
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Callable

import numpy as np
import soundfile as sf

from . import loopback
from .analysis import HOP

log = logging.getLogger(__name__)

# on_block(block (frames, kanäle), monotone Zeit am Blockende, Audio-Zeit am Blockende oder None)
BlockHandler = Callable[[np.ndarray, float, "float | None"], None]


# ---------- ASIO (Windows) ----------
# sounddevice lädt unter Windows standardmäßig PortAudio ohne ASIO. Die Variante mit ASIO kommt nur,
# wenn SD_ENABLE_ASIO vor dem ersten Import gesetzt ist, und nur bei Installation per pip (nicht conda).
# Beim Laden fragt PortAudio alle installierten ASIO-Treiber ab. Ein fehlerhafter Treiber kann dabei
# hängen oder den ganzen Prozess abstürzen lassen. Deshalb wird das vorher in einem eigenen Prozess
# getestet. Schlägt der Test fehl, läuft das Programm ohne ASIO weiter (WASAPI).

_asio: dict = {"wanted": False, "probe": None, "active": False}
_load_lock = threading.Lock()
# PortAudio ist nicht threadsicher: Neu-Einlesen der Geräte (rescan) darf nicht mitten in eine Abfrage fallen
_pa_lock = threading.RLock()

_PROBE = """
import json, os
os.environ["SD_ENABLE_ASIO"] = "1"
import sounddevice as sd
names = [a["name"] for a in sd.query_hostapis()]
devs = []
if "ASIO" in names:
    i = names.index("ASIO")
    devs = [d["name"] for d in sd.query_devices() if d["hostapi"] == i]
print(json.dumps({"asio": "ASIO" in names, "devices": devs}))
"""


def _python_exe() -> str:
    exe = sys.executable
    if exe.lower().endswith("pythonw.exe"):   # Dienst: pythonw hat keine Ausgabe, python.exe daneben nehmen
        alt = exe[: -len("pythonw.exe")] + "python.exe"
        if os.path.exists(alt):
            return alt
    return exe


def probe_asio(timeout: float = 20.0) -> dict:
    """ASIO in einem eigenen Prozess laden. Ergebnis: ok, devices (Namen der ASIO-Geräte), error."""
    fail = lambda msg: {"ok": False, "devices": [], "error": msg}
    if sys.platform != "win32":
        return fail("ASIO gibt es nur unter Windows")
    try:
        r = subprocess.run([_python_exe(), "-c", _PROBE], capture_output=True, encoding="utf-8", errors="replace",
                           timeout=timeout, env={**os.environ, "PYTHONIOENCODING": "utf-8"},
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired:
        return fail(f"Die ASIO-Treiber antworten nicht (über {timeout:.0f} s). Ein installierter ASIO-Treiber "
                    "hängt, z. B. ein Treiber eines anderen Programms.")
    except OSError as e:
        return fail(f"Test von ASIO nicht möglich: {e}")
    if r.returncode != 0:
        lines = (r.stderr or "").strip().splitlines()
        return fail("Laden mit ASIO ist abgestürzt" + (f": {lines[-1]}" if lines else f" (Code {r.returncode})"))
    try:
        data = json.loads((r.stdout or "").strip().splitlines()[-1])
    except (ValueError, IndexError):
        return fail("Test von ASIO lieferte keine Antwort")
    if not data.get("asio"):
        return fail("Diese Installation enthält kein ASIO. sounddevice muss per pip installiert sein, nicht über "
                    "conda: pip install --force-reinstall sounddevice")
    if not data.get("devices"):
        return fail("Kein ASIO-Treiber gefunden. Den Treiber vom Hersteller der Soundkarte installieren.")
    return {"ok": True, "devices": list(data["devices"]), "error": None}


def configure_asio(wanted: bool, probe: dict | None = None) -> None:
    """Wunsch merken. Wirkt beim ersten Laden von sounddevice, danach erst nach einem Neustart."""
    if probe is not None:
        _asio["probe"] = probe
    elif wanted != _asio["wanted"]:
        _asio["probe"] = None
    _asio["wanted"] = wanted


def asio_status() -> dict:
    sd = sys.modules.get("sounddevice")
    active = _asio.get("active", False)
    # Wird oft abgefragt (Live-Status): Liest gerade jemand die Geräte neu ein, den letzten Wert nehmen
    if sd is not None and _pa_lock.acquire(blocking=False):
        try:
            active = _asio["active"] = any(h["name"] == "ASIO" for h in sd.query_hostapis())
        except Exception:
            pass
        finally:
            _pa_lock.release()
    probe = _asio["probe"] or {}
    wanted = _asio["wanted"]
    return {"available": sys.platform == "win32", "wanted": wanted, "active": active,
            "restart_needed": sd is not None and ((wanted and probe.get("ok") and not active)
                                                  or (not wanted and active)),
            "error": probe.get("error") if wanted else None, "devices": probe.get("devices", [])}


def _prepare_load() -> None:
    use = False
    if _asio["wanted"] and sys.platform == "win32":
        if _asio["probe"] is None:
            _asio["probe"] = probe_asio()
        use = bool(_asio["probe"]["ok"])
        if not use:
            log.warning("ASIO nicht verwendet: %s", _asio["probe"]["error"])
    if use:
        os.environ["SD_ENABLE_ASIO"] = "1"
    else:
        os.environ.pop("SD_ENABLE_ASIO", None)


# ---------- Ein fester Thread für PortAudio ----------
# Unter Windows richtet PortAudio beim Einlesen der Geräte (Pa_Initialize, passiert beim Laden von sounddevice
# und bei rescan) COM für den Thread ein, der gerade einliest. Streams müssen in einem Thread mit COM geöffnet
# und gestartet werden, sonst kommen Fehler, die nach etwas ganz anderem klingen: WASAPI „Invalid device“ beim
# Öffnen oder „Unanticipated host error“ beim Starten, ASIO „Failed to load ASIO driver“.
# Der Webserver bearbeitet aber jede Anfrage in einem neuen Thread. Deshalb laufen Laden, Neu-Einlesen,
# Öffnen, Starten und Schließen laufender Streams alle in einem einzigen Thread, der so lange lebt wie das
# Programm (wie in einem einfachen Programm, das alles im Hauptthread macht).
# Abfragen der Geräteliste brauchen das nicht, sie lesen nur, was PortAudio beim Einlesen gespeichert hat.

_COINIT_APARTMENTTHREADED = 0x2   # wie PortAudio selbst; ASIO-Treiber brauchen das


@contextlib.contextmanager
def com_apartment():
    """Windows: COM für den aktuellen Thread einrichten und am Ende wieder abmelden. Sonst nichts."""
    done = None
    if sys.platform == "win32":
        try:
            import ctypes
            ole32 = ctypes.windll.ole32
            if ole32.CoInitializeEx(None, _COINIT_APARTMENTTHREADED) in (0, 1):   # S_OK, S_FALSE
                done = ole32.CoUninitialize
        except Exception:
            pass
    try:
        yield
    finally:
        if done is not None:
            done()


class _PaThread:
    """Führt Aufrufe an PortAudio nacheinander im selben, dauerhaften Thread aus."""

    def __init__(self):
        self._q: queue.Queue = queue.Queue()
        self._thread: threading.Thread | None = None
        self._start_lock = threading.Lock()

    def call(self, fn, *args, **kwargs):
        if threading.current_thread() is self._thread:
            return fn(*args, **kwargs)
        with self._start_lock:
            if self._thread is None or not self._thread.is_alive():
                self._thread = threading.Thread(target=self._run, name="portaudio", daemon=True)
                self._thread.start()
        job = {"fn": fn, "args": args, "kwargs": kwargs, "done": threading.Event()}
        self._q.put(job)
        job["done"].wait()
        if "error" in job:
            raise job["error"]
        return job.get("result")

    def _run(self) -> None:
        with com_apartment():   # bleibt auch über das Neu-Einlesen hinweg eingerichtet
            while True:
                job = self._q.get()
                try:
                    job["result"] = job["fn"](*job["args"], **job["kwargs"])
                except BaseException as e:
                    job["error"] = e
                finally:
                    job["done"].set()


_pa = _PaThread()
_sd_loaded = None   # sounddevice, sobald es fertig geladen ist


def _import_sd():
    global _sd_loaded
    import sounddevice as sd
    _sd_loaded = sd
    return sd


def sounddevice():
    """sounddevice-Modul oder Exception mit verständlicher Meldung. Geladen wird im PortAudio-Thread."""
    sd = _sd_loaded
    if sd is not None and sys.modules.get("sounddevice") is sd:
        return sd
    with _load_lock:
        if "sounddevice" not in sys.modules:
            _prepare_load()
        try:
            return _pa.call(_import_sd)
        except (ImportError, OSError) as e:
            raise RuntimeError(f"Audio-Geräte nicht verfügbar (sounddevice/PortAudio): {e}") from e


def rescan() -> None:
    """Geräte neu einlesen. PortAudio kennt nur die Geräte, die beim Start da waren: Eine Soundkarte, die
    ausgesteckt und wieder eingesteckt wurde, sieht es erst danach wieder (mit neuer Nummer).
    Vorher müssen alle Streams von sounddevice geschlossen sein, PortAudio würde sie sonst hart abräumen.
    Das Mithören (Loopback) ist nicht betroffen, es liest bei jedem Öffnen frisch ein."""
    sd = sounddevice()

    def run():
        with _pa_lock:
            term, init = getattr(sd, "_terminate", None), getattr(sd, "_initialize", None)
            if term is None or init is None:
                return
            if getattr(sd, "_initialized", 0) > 0:
                term()
            init()
    _pa.call(run)


# ---------- Verständliche Fehlermeldungen beim Öffnen ----------
# Die eigentliche Ursache steht oft nur in der letzten Meldung des Treibers an PortAudio (z. B. „Zugriff
# verweigert“ hinter WASAPI „Invalid device“). Diese Meldung bleibt aber stehen, bis die nächste kommt:
# sounddevice hängt deshalb manchmal eine alte an (z. B. von WDM-KS beim Einlesen). Hier zählt sie nur,
# wenn sie beim Öffnen neu dazugekommen ist.

_PA_ASIO, _PA_WASAPI = 3, 13   # PaHostApiTypeId
_WASAPI_HINTS = {
    0x80070005: "Windows sperrt den Zugriff: Einstellungen › Datenschutz und Sicherheit › Mikrofon › "
                "„Desktop-Apps den Zugriff auf das Mikrofon erlauben“ einschalten.",
    0x8889000A: "Ein anderes Programm belegt die Karte für sich allein (z. B. DAW, Voicemeeter, ASIO4ALL). "
                "Das Programm schließen oder dort den Exklusiv-Modus ausschalten.",
    0x88890004: "Die Karte wurde ausgesteckt oder in Windows umgestellt. ↻ neben der Auswahl drücken.",
    0x88890008: "Die Karte kann das Format nicht. In Windows unter Geräteeigenschaften › Erweitert das "
                "Standardformat prüfen (z. B. 48000 Hz).",
    0x88890010: "Der Windows-Audiodienst läuft nicht. Windows neu starten.",
    0x800401F0: "Interner Fehler (COM im falschen Thread). Bitte das Programm neu starten und den Fehler melden.",
}
_ASIO_LOAD_HINT = ("Der ASIO-Treiber ließ sich nicht laden. Oft hat ein anderes Programm (z. B. eine DAW) ihn "
                   "gerade in Benutzung. Sonst denselben Eingang mit „Windows WASAPI“ wählen.")


def _host_error(sd) -> tuple | None:
    """Letzte Meldung eines Treibers an PortAudio: (Host-API-Typ, Code, Text) oder None."""
    lib, ffi = getattr(sd, "_lib", None), getattr(sd, "_ffi", None)
    if lib is None or ffi is None:
        return None
    try:
        info = lib.Pa_GetLastHostErrorInfo()
        text = ffi.string(info.errorText).decode("utf-8", "replace") if info.errorText else ""
        return int(info.hostApiType), int(info.errorCode), text
    except Exception:
        return None


def describe_error(sd, e: Exception, before: tuple | None, what: str) -> str:
    """Fehler beim Öffnen oder Starten als Satz. before: _host_error() vor dem Versuch."""
    args = getattr(e, "args", ())
    if len(args) >= 2 and isinstance(args[1], int):   # PortAudioError: Text, PaErrorCode, evtl. Treiber-Info
        msg = f"{args[0]} [PaErrorCode {args[1]}]"     # Treiber-Info von sounddevice weglassen, sie kann alt sein
    else:
        msg = str(e)
    hint = None
    after = _host_error(sd)
    if after is not None and after != before and (after[1] or after[2]):
        api, code, text = after
        if api == _PA_WASAPI:
            code &= 0xFFFFFFFF
            msg += f" · Windows meldet {text or 'einen Fehler'} (0x{code:08X})"
            hint = _WASAPI_HINTS.get(code)
        else:
            msg += f" · Treiber meldet: {text or 'Fehler'}" + (f" ({code})" if code else "")
            if api == _PA_ASIO and "load" in text.lower():
                hint = _ASIO_LOAD_HINT
    return f"{what} lässt sich nicht öffnen: {msg}" + (f". {hint}" if hint else "")


def _start_stream(sd, factory, kwargs: dict, what: str, ready=None):
    """Im PortAudio-Thread: Stream anlegen, ready(stream) aufrufen, starten. Fehler als RuntimeError mit Satz."""
    before = _host_error(sd)
    stream = None
    try:
        stream = factory(**kwargs)
        if ready is not None:
            ready(stream)
        stream.start()
        return stream
    except Exception as e:
        if stream is not None:
            try:
                stream.close()
            except Exception:
                pass
        raise RuntimeError(describe_error(sd, e, before, what)) from e


def _label(sd, dev, kind: str) -> str:
    """„Name“ (Host-API) eines Geräts für Meldungen."""
    try:
        d = sd.query_devices(dev, kind)
        return f"„{d['name']}“ ({sd.query_hostapis(d['hostapi'])['name']})"
    except Exception:
        return "„Standard“" if dev is None else f"Nr. {dev}"


# Unter Windows gibt es jedes Gerät mehrfach (MME, DirectSound, WASAPI, WDM-KS, evtl. ASIO).
# MME (Standard von PortAudio) hat 50–100 ms Latenz, WASAPI ca. 10 ms, exklusiv bzw. ASIO noch weniger.
LOW_LATENCY_APIS = ("ASIO", "Windows WASAPI")
# Ausgabe nur für Dateien: Dort gleicht der Licht-Vorlauf alles aus, und ASIO würde die Soundkarte
# für andere Programme sperren. Deshalb hier WASAPI zuerst.
OUTPUT_APIS = ("Windows WASAPI", "ASIO")


def _preferred_apis(sd, kind: str = "input") -> list[int]:
    names = [h["name"] for h in sd.query_hostapis()]
    order = LOW_LATENCY_APIS if kind == "input" else OUTPUT_APIS
    return [names.index(n) for n in order if n in names]


def list_devices() -> dict:
    """Eingänge (inkl. Ausgänge zum Mithören, kind "loopback") und Ausgänge."""
    lb, lb_note = loopback.list_loopback()
    try:
        sd = sounddevice()
        with _pa_lock:
            devs = sd.query_devices()
            apis = sd.query_hostapis()
            preferred = _preferred_apis(sd)
    except Exception as e:   # RuntimeError: kein PortAudio; PortAudioError: gerade nicht eingelesen
        return {"inputs": lb, "outputs": [], "error": str(e), "loopback_note": lb_note}
    out = {"inputs": [], "outputs": [], "error": None, "loopback_note": lb_note,
           "note": "Nur Treiber mit geringer Latenz (WASAPI/ASIO) angezeigt" if preferred else None}
    defaults = {(apis[a]["default_input_device"], apis[a]["default_output_device"]) for a in preferred} \
        or {tuple(sd.default.device)}
    din = {x[0] for x in defaults}
    dout = {x[1] for x in defaults}
    for i, d in enumerate(devs):
        if preferred and d["hostapi"] not in preferred:
            continue
        entry = {"index": i, "name": d["name"], "samplerate": d["default_samplerate"],
                 "hostapi": apis[d["hostapi"]]["name"]}
        if d["max_input_channels"] > 0:
            out["inputs"].append({**entry, "channels": d["max_input_channels"], "default": i in din,
                                  "latency_ms": round(d["default_low_input_latency"] * 1000, 1)})
        if d["max_output_channels"] > 0:
            out["outputs"].append({**entry, "channels": d["max_output_channels"], "default": i in dout,
                                   "latency_ms": round(d["default_low_output_latency"] * 1000, 1)})
    out["inputs"] += lb
    return out


def _base_name(name: str) -> str:
    """Name ohne die Nummer, die Windows einer Soundkarte an einem anderen USB-Anschluss gibt
    („Line (2- UMC204HD)“ statt „Line (UMC204HD)“)."""
    return re.sub(r"(^|\()\d+- ", r"\1", str(name)).lower()


def resolve_device(spec: str | None, kind: str):
    """Gerät nach Nummer oder Name. Bevorzugt Treiber mit geringer Latenz (Windows: ASIO, WASAPI)."""
    if spec not in (None, "") and str(spec).isdigit():
        return int(spec)
    sd = sounddevice()
    preferred = _preferred_apis(sd, kind)
    key = "max_input_channels" if kind == "input" else "max_output_channels"
    if spec in (None, ""):
        for a in preferred:
            api = sd.query_hostapis(a)
            idx = api["default_input_device" if kind == "input" else "default_output_device"]
            if idx >= 0:
                return idx
        return None
    devs = list(enumerate(sd.query_devices()))
    rank = lambda d: preferred.index(d["hostapi"]) if d["hostapi"] in preferred else len(preferred)
    matches = sorted((x for x in devs if x[1][key] > 0 and str(spec).lower() in x[1]["name"].lower()),
                     key=lambda x: rank(x[1]))
    if not matches:   # andere USB-Buchse: Windows hat die Karte neu nummeriert
        base = _base_name(spec)
        matches = sorted((x for x in devs if x[1][key] > 0 and base in _base_name(x[1]["name"])),
                         key=lambda x: rank(x[1]))
    if matches:
        return matches[0][0]
    raise RuntimeError(f"Audiogerät '{spec}' nicht gefunden")


def _is_wasapi(sd, dev) -> bool:
    if dev is None:
        return False
    return sd.query_hostapis(sd.query_devices(dev)["hostapi"])["name"] == "Windows WASAPI"


class _Worker:
    """Blöcke aus dem Audio-Callback in einem eigenen Thread verarbeiten (Callback bleibt kurz)."""

    def __init__(self, handler: BlockHandler, name: str):
        self.q: queue.Queue = queue.Queue(maxsize=400)
        self.handler = handler
        self.stop_ev = threading.Event()
        self.thread = threading.Thread(target=self._run, name=name, daemon=True)
        self.thread.start()
        self.dropped = 0

    def put(self, item) -> None:
        try:
            self.q.put_nowait(item)
        except queue.Full:
            self.dropped += 1

    def _run(self) -> None:
        while not self.stop_ev.is_set():
            try:
                item = self.q.get(timeout=0.2)
            except queue.Empty:
                continue
            try:
                self.handler(*item)
            except Exception:
                log.exception("Fehler in der Audio-Verarbeitung")

    def stop(self) -> None:
        self.stop_ev.set()
        self.thread.join(timeout=1)


def _stream_active(stream) -> bool:
    try:
        return bool(getattr(stream, "active", True))
    except Exception:   # Gerät weg: PortAudio meldet einen Fehler statt des Zustands
        return False


def _close_stream(stream, alive: bool) -> None:
    """Stream beenden. Ein laufender wird im PortAudio-Thread gestoppt und geschlossen. Ist das Gerät weg, wird
    abgebrochen statt auf das Leeren des Puffers zu warten, und zwar dort, wo der Aufrufer ist: Manche Treiber
    hängen dabei, das darf den PortAudio-Thread nicht blockieren (die Audio-Zentrale macht das im Hintergrund)."""
    def close():
        try:
            (stream.stop if alive else getattr(stream, "abort", stream.stop))()
        finally:
            stream.close()
    if alive:
        _pa.call(close)
    else:
        close()


# So lange ohne Block vom Treiber gilt ein Gerät als weg (normal kommt alle ~10 ms einer)
STALL_S = 1.5


class LiveInput:
    kind = "live"

    def __init__(self, device: str | None, handler: BlockHandler, exclusive: bool = False):
        sd = sounddevice()
        dev = resolve_device(device, "input")
        info = sd.query_devices(dev, "input")
        self.device_name = info["name"]
        self.hostapi = sd.query_hostapis(info["hostapi"])["name"]
        self.sr = int(info["default_samplerate"])
        self.channels = max(1, min(2, int(info["max_input_channels"])))
        self.note = None
        self.exclusive = False
        self.stream = None
        self.latency = 0.0
        self._last_cb = time.monotonic()
        self._worker = _Worker(handler, "audio-live")
        kwargs = dict(device=dev, channels=self.channels, samplerate=self.sr, blocksize=HOP,
                      dtype="float32", latency="low", callback=self._cb)
        try:
            _pa.call(self._open, sd, dev, kwargs, exclusive)
        except Exception:
            self._worker.stop()
            raise

    def _open(self, sd, dev, kwargs: dict, exclusive: bool) -> None:
        """Im PortAudio-Thread: öffnen und starten, exklusiv nur, wenn gewünscht und möglich."""
        what = f"Eingang „{self.device_name}“ ({self.hostapi})"

        def ready(stream):
            self.stream = stream
            self.latency = float(stream.latency)
            self._last_cb = time.monotonic()
        if exclusive and _is_wasapi(sd, dev):
            try:
                _start_stream(sd, sd.InputStream, {**kwargs, "extra_settings": sd.WasapiSettings(exclusive=True)},
                              what, ready)
                self.exclusive = True
                return
            except Exception as e:
                self.note = f"Exklusiv-Modus nicht möglich, nutze geteilten Modus: {e}"
        _start_stream(sd, sd.InputStream, kwargs, what, ready)

    def _cb(self, indata, frames, time_info, status):
        self._last_cb = time.monotonic()
        self._worker.put((indata.copy(), time.monotonic() - self.latency, None))

    def alive(self) -> bool:
        """Kommt noch etwas an? Nach dem Ausstecken ruft der Treiber nicht mehr zurück."""
        return _stream_active(self.stream) and time.monotonic() - self._last_cb < STALL_S

    def stop(self) -> None:
        try:
            _close_stream(self.stream, self.alive())
        finally:
            self._worker.stop()

    def status(self) -> dict:
        return {"kind": "live", "device": self.device_name, "hostapi": self.hostapi, "exclusive": self.exclusive,
                "samplerate": self.sr, "channels": self.channels, "note": self.note,
                "latency_ms": round(self.latency * 1000, 1), "dropped": self._worker.dropped}


def open_input(spec: str | None, handler: BlockHandler, exclusive: bool = False):
    """Live-Eingang öffnen: Soundkarten-Eingang oder Ausgang zum Mithören ("loopback:…")."""
    if loopback.is_loopback(spec):
        return loopback.LoopbackInput(spec, handler, exclusive=exclusive)
    return LiveInput(spec, handler, exclusive=exclusive)


class FilePlayer:
    """Datei abspielen: Leser-Thread puffert voraus, Ausgabe-Callback (oder Taktgeber) spielt ab."""

    kind = "file"
    AHEAD = 40  # Blöcke Vorlauf (ca. 0,5 s)
    # Ausgabepuffer mindestens so groß: Jeder Block ist dann so lange vor dem Hören bekannt, und die
    # Analyse kann um den Licht-Vorlauf früher laufen (Licht und Ton kommen gleichzeitig an).
    # Bei einer Datei merkt niemand, ob der Ton 0,1 s nach dem Klick auf Play beginnt.
    MIN_OUTPUT_LATENCY = 0.1

    def __init__(self, path: Path, handler: BlockHandler, output_device: str | None = None,
                 play_output: bool = True, on_jump: Callable[[float], None] | None = None,
                 lookahead: float = 0.0):
        self.path = Path(path)
        self.file = sf.SoundFile(str(self.path))
        self.sr = self.file.samplerate
        self.channels = self.file.channels
        self.frames = self.file.frames
        self.duration = self.frames / self.sr
        self.playing = False
        self.pos = 0                       # Abspielposition in Samples
        self.loop: tuple[float, float] | None = None
        self.on_jump = on_jump
        self._read_pos = 0
        self._buf: collections.deque = collections.deque()
        self._lock = threading.Lock()
        self._seek_to: int | None = None
        self._stop = threading.Event()
        self._worker = _Worker(handler, "audio-file")
        self.out = None
        self.out_name = None
        self.out_error = None
        self.latency = 0.0
        self.play_output = play_output
        self._lookahead = lookahead
        self._last_out = time.monotonic()
        self._pacer_thread: threading.Thread | None = None
        if play_output:
            try:
                self.attach_output(output_device)
            except Exception as e:  # kein Ausgabegerät: stumm weiter
                self.out, self.out_error = None, str(e)
                log.info("Datei-Wiedergabe stumm: %s", e)
        threading.Thread(target=self._reader, name="audio-reader", daemon=True).start()
        if self.out is None:
            self._start_pacer()

    # ---------- Ausgabe ----------

    def attach_output(self, output_device: str | None) -> None:
        """Ausgabegerät öffnen (auch später, z. B. nach dem Wiedereinstecken). Fehler: Exception, bleibt stumm."""
        if self.out is not None:
            return
        sd = sounddevice()
        dev = resolve_device(output_device, "output")
        kwargs = dict(device=dev, samplerate=self.sr, channels=min(2, self.channels), blocksize=HOP,
                      dtype="float32", latency=max(self.MIN_OUTPUT_LATENCY, self._lookahead + 0.02),
                      callback=self._out_cb)

        def ready(out):   # im PortAudio-Thread, vor dem Start
            try:
                name = sd.query_devices(out.device if dev is None else dev)["name"]
            except Exception:
                name = str(output_device or "Standard")
            self.out = out   # Taktgeber für stumm hört damit auf
            if self._pacer_thread is not None:
                self._pacer_thread.join(timeout=0.5)
                self._pacer_thread = None
            self.latency = float(out.latency)
            self._last_out = time.monotonic()
            self.out_name, self.out_error = name, None
        try:
            _pa.call(_start_stream, sd, sd.OutputStream, kwargs, f"Ausgabe {_label(sd, dev, 'output')}", ready)
        except Exception:
            if self.out is not None:   # angelegt, aber Start ging schief: wieder stumm im Takt
                self.out = None
                self.latency = 0.0
                self._start_pacer()
            raise

    def output_alive(self) -> bool:
        """Ausgabe läuft noch (oder gibt es gar nicht). Nach dem Ausstecken ruft der Treiber nicht mehr zurück."""
        out = self.out
        return out is None or (_stream_active(out) and time.monotonic() - self._last_out < STALL_S)

    def drop_output(self, reason: str | None) -> object | None:
        """Ausgabe abhängen und stumm im Takt weiterspielen. Gibt den alten Stream zum Schließen zurück."""
        out = self.out
        if out is None:
            return None
        self.out = None
        self.out_error = reason
        self.latency = 0.0
        self._start_pacer()
        return out

    def _start_pacer(self) -> None:
        if self._pacer_thread is None or not self._pacer_thread.is_alive():
            self._pacer_thread = threading.Thread(target=self._pacer, name="audio-pacer", daemon=True)
            self._pacer_thread.start()

    # ---------- Steuerung ----------

    def play(self, on: bool = True) -> None:
        if on and self.pos >= self.frames:
            self.seek(0)
        self.playing = on

    def seek(self, t: float) -> None:
        target = int(max(0.0, min(t, self.duration)) * self.sr)
        with self._lock:
            self._seek_to = target
        self.pos = target
        if self.on_jump:  # sofort melden, auch wenn pausiert (Analyse-Zustand, Taktuhr)
            self.on_jump(target / self.sr)

    def set_loop(self, start: float | None, end: float | None) -> None:
        if start is None or end is None or end - start < 0.2:
            self.loop = None
        else:
            self.loop = (max(0.0, start), min(self.duration, end))
            if not (self.loop[0] <= self.position <= self.loop[1]):
                self.seek(self.loop[0])

    @property
    def position(self) -> float:
        return self.pos / self.sr

    def stop(self) -> None:
        self._stop.set()
        self.playing = False
        if self.out is not None:
            try:
                _close_stream(self.out, self.output_alive())
            except Exception:
                pass
        self._worker.stop()
        self.file.close()

    def status(self) -> dict:
        return {"kind": "file", "file": self.path.name, "duration": round(self.duration, 3),
                "position": round(self.position, 3), "playing": self.playing,
                "loop": list(self.loop) if self.loop else None, "samplerate": self.sr,
                "audible": self.out is not None, "output_error": self.out_error,
                "latency_ms": round(self.latency * 1000, 1)}

    # ---------- intern ----------

    def _reader(self) -> None:
        while not self._stop.is_set():
            with self._lock:
                if self._seek_to is not None:
                    self._read_pos = self._seek_to
                    self._seek_to = None
                    self._buf.clear()
                    self._buf.append(("jump", self._read_pos, False))  # schon gemeldet
            if len(self._buf) >= self.AHEAD or self._read_pos >= self.frames:
                time.sleep(0.005)
                continue
            start = self._read_pos
            if self.loop and start >= int(self.loop[1] * self.sr):
                with self._lock:
                    self._read_pos = int(self.loop[0] * self.sr)
                    self._buf.append(("jump", self._read_pos, True))
                continue
            self.file.seek(start)
            data = self.file.read(HOP, dtype="float32", always_2d=True)
            if len(data) == 0:
                self._read_pos = self.frames
                continue
            self._read_pos = start + len(data)
            self._buf.append(("data", start, data))

    def _next(self):
        """Nächster Block (start, daten) oder None. Sprünge werden gemeldet."""
        while self._buf:
            item = self._buf.popleft()
            if item[0] == "jump":
                self.pos = item[1]
                if item[2] and self.on_jump:
                    self.on_jump(item[1] / self.sr)
                continue
            return item[1], item[2]
        return None

    def _deliver(self, start: int, data: np.ndarray, mono_end: float) -> None:
        self.pos = start + len(data)
        self._worker.put((data, mono_end, self.pos / self.sr))
        if self.pos >= self.frames and not self.loop:
            self.playing = False

    def _out_cb(self, outdata, frames, time_info, status):
        self._last_out = time.monotonic()
        if not self.playing:
            outdata.fill(0)
            return
        item = self._next()
        if item is None:
            outdata.fill(0)
            return
        start, data = item
        n = min(len(data), frames)
        ch = outdata.shape[1]
        outdata.fill(0)
        outdata[:n] = data[:n, :ch] if data.shape[1] >= ch else np.repeat(data[:n, :1], ch, axis=1)
        # Hörbar erst nach der Ausgabelatenz
        self._deliver(start, data[:n], time.monotonic() + self.latency + n / self.sr)

    def _pacer(self) -> None:
        """Ohne Ausgabegerät: Blöcke im Echtzeit-Takt weitergeben."""
        period = HOP / self.sr
        next_t = time.monotonic()
        while not self._stop.is_set() and self.out is None:   # Ausgabe wieder da: die übernimmt den Takt
            if self.playing and (item := self._next()) is not None:
                start, data = item
                self._deliver(start, data, time.monotonic())
            next_t += period
            delay = next_t - time.monotonic()
            if delay > 0:
                time.sleep(delay)
            else:
                next_t = time.monotonic()


class Recorder:
    """Live-Eingang als FLAC aufnehmen (Schreiben in eigenem Thread)."""

    def __init__(self, path: Path, samplerate: int, channels: int):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.file = sf.SoundFile(str(self.path), "w", samplerate, channels, format="FLAC")
        self.sr = samplerate
        self.frames = 0
        self.q: queue.Queue = queue.Queue()
        self.thread = threading.Thread(target=self._run, name="audio-recorder", daemon=True)
        self.thread.start()

    def write(self, block: np.ndarray) -> None:
        self.q.put(block)

    def _run(self) -> None:
        while True:
            block = self.q.get()
            if block is None:
                break
            self.file.write(block)
            self.frames += len(block)

    def close(self) -> None:
        self.q.put(None)
        self.thread.join(timeout=5)
        self.file.close()

    @property
    def seconds(self) -> float:
        return self.frames / self.sr
