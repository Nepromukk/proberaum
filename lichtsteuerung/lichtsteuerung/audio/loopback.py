"""Ausgänge mithören (Loopback): das Signal, das auf die Lautsprecher geht, als Eingang nutzen.

- Windows: WASAPI-Loopback über das Paket PyAudioWPatch (PortAudio mit Loopback). sounddevice kann
  das nicht, seine PortAudio-Version kennt kein Loopback.
- Linux (PulseAudio oder PipeWire): jeder Ausgang hat eine „Monitor“-Quelle. Aufgenommen wird mit
  parec, aufgelistet mit pactl (Paket pulseaudio-utils, bei PipeWire meist schon da).
- macOS: kein Loopback im System. Mit einem Zusatztreiber wie BlackHole erscheint der Ausgang als
  normaler Eingang, dann braucht es diesen Weg nicht.

Geräte heißen in den Einstellungen "loopback:<Name>", "loopback:" allein = Standard-Ausgang.

WASAPI liefert beim Mithören nichts, solange nichts abgespielt wird. Dann kommen Null-Blöcke im
Takt nach, damit Pegel abklingen und die Analyse weiterläuft.
"""

from __future__ import annotations

import json
import logging
import shutil
import subprocess
import sys
import threading
import time

import numpy as np

from .analysis import HOP

log = logging.getLogger(__name__)

PREFIX = "loopback:"
WIN_SUFFIX = " [Loopback]"
PULSE_RATE = 48000
PULSE_LATENCY_MS = 10


def is_loopback(spec: str | None) -> bool:
    return isinstance(spec, str) and spec.startswith(PREFIX)


def _platform() -> str:   # eigene Funktion, damit Tests das System vortäuschen können
    return sys.platform


# ---------- Windows (PyAudioWPatch) ----------

def _pyaudio():
    try:
        import pyaudiowpatch
        return pyaudiowpatch
    except ImportError:
        return None


def _win_devices(pa) -> tuple[list[dict], str | None]:
    """Loopback-Geräte und Name des Standard-Ausgangs."""
    devs = list(pa.get_loopback_device_info_generator())
    default = None
    try:
        default = pa.get_default_wasapi_loopback()["name"]
    except (OSError, LookupError):
        pass
    return devs, default


def _strip(name: str) -> str:
    return name[: -len(WIN_SUFFIX)] if name.endswith(WIN_SUFFIX) else name


# ---------- Linux (PulseAudio/PipeWire) ----------

def _pactl(*args: str, timeout: float = 3.0) -> str:
    r = subprocess.run(["pactl", *args], capture_output=True, text=True, timeout=timeout)
    if r.returncode != 0:
        raise RuntimeError((r.stderr or "").strip() or f"pactl {' '.join(args)} fehlgeschlagen")
    return r.stdout


def _pulse_monitors() -> tuple[list[dict], str | None]:
    """Monitor-Quellen [{name, description}] und Name der Standard-Monitorquelle."""
    monitors: list[dict] = []
    try:
        for s in json.loads(_pactl("--format=json", "list", "sources")):
            if str(s.get("name", "")).endswith(".monitor"):
                monitors.append({"name": s["name"], "description": s.get("description") or s["name"]})
    except (RuntimeError, ValueError, TypeError):   # altes pactl ohne JSON
        for line in _pactl("list", "short", "sources").splitlines():
            parts = line.split("\t")
            if len(parts) > 1 and parts[1].endswith(".monitor"):
                monitors.append({"name": parts[1], "description": parts[1][: -len(".monitor")]})
    default = None
    try:
        sink = _pactl("get-default-sink").strip()
        default = sink + ".monitor" if sink else None
    except (RuntimeError, OSError):
        pass
    return monitors, default


# ---------- Auflisten ----------

def available() -> tuple[bool, str | None]:
    """(geht, Hinweis). Der Hinweis erklärt, was fehlt."""
    plat = _platform()
    if plat == "win32":
        if _pyaudio() is None:
            return False, "Ausgänge mithören: Paket fehlt, einmal ausführen: pip install -r requirements.txt"
        return True, None
    if plat.startswith("linux"):
        if not (shutil.which("pactl") and shutil.which("parec")):
            return False, "Ausgänge mithören: pactl/parec fehlen (Paket pulseaudio-utils installieren)"
        return True, None
    if plat == "darwin":
        return False, "macOS kann Ausgänge nicht selbst mithören. Mit dem Treiber BlackHole erscheint der Ausgang als Eingang"
    return False, None


def list_loopback() -> tuple[list[dict], str | None]:
    """Einträge für die Eingangsliste und ein Hinweis (oder None)."""
    ok, note = available()
    if not ok:
        return [], note
    out = []
    try:
        if _platform() == "win32":
            pa = _pyaudio().PyAudio()
            try:
                devs, default = _win_devices(pa)
            finally:
                pa.terminate()
            for d in devs:
                name = _strip(d["name"])
                out.append({"name": f"{name} · mithören", "value": PREFIX + name, "hostapi": "WASAPI-Loopback",
                            "kind": "loopback", "channels": int(d["maxInputChannels"]),
                            "samplerate": d["defaultSampleRate"], "default": d["name"] == default,
                            "latency_ms": round(float(d["defaultLowInputLatency"]) * 1000, 1)})
        else:
            monitors, default = _pulse_monitors()
            for m in monitors:
                out.append({"name": f"{m['description']} · mithören", "value": PREFIX + m["name"],
                            "hostapi": "PulseAudio-Monitor", "kind": "loopback", "channels": 2,
                            "samplerate": PULSE_RATE, "default": m["name"] == default,
                            "latency_ms": float(PULSE_LATENCY_MS)})
    except Exception as e:   # Mithören ist ein Zusatz: nie die ganze Geräteliste kaputt machen
        log.warning("Ausgänge zum Mithören nicht auflistbar: %s", e)
        return [], f"Ausgänge mithören: {e}"
    return out, None


# ---------- Eingang ----------

class LoopbackInput:
    """Wie LiveInput, nur mit einem Ausgang als Quelle. Liefert Blöcke zu HOP Samples, höchstens 2 Kanäle."""

    kind = "live"

    def __init__(self, spec: str, handler, exclusive: bool = False):
        from .sources import _Worker   # erst hier: sources importiert dieses Modul
        ok, note = available()
        if not ok:
            raise RuntimeError(note or "Ausgänge mithören geht auf diesem System nicht")
        self.want = spec[len(PREFIX):]
        self.note = "Exklusiv-Modus geht beim Mithören nicht, läuft geteilt" if exclusive else None
        self.exclusive = False
        self._worker = _Worker(handler, "audio-loopback")
        self._buf: np.ndarray | None = None
        self._last = time.monotonic()
        self.filled = 0          # nachgelieferte Stille-Blöcke (Diagnose)
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._pa = self._stream = self._proc = None
        try:
            if _platform() == "win32":
                self._open_wasapi()
            else:
                self._open_pulse()
        except Exception:
            self._worker.stop()
            raise
        self.period = HOP / self.sr
        threading.Thread(target=self._filler, name="audio-loopback-fill", daemon=True).start()

    # ----- Windows -----

    def _open_wasapi(self) -> None:
        pyaudio = _pyaudio()
        self._pa = pa = pyaudio.PyAudio()
        try:
            devs, default = _win_devices(pa)
            if not devs:
                raise RuntimeError("Keine Ausgänge zum Mithören gefunden (WASAPI)")
            if self.want:
                info = next((d for d in devs if _strip(d["name"]) == self.want), None) \
                    or next((d for d in devs if self.want.lower() in d["name"].lower()), None)
                if info is None:
                    raise RuntimeError(f"Ausgang '{self.want}' zum Mithören nicht gefunden")
            else:
                info = next((d for d in devs if d["name"] == default), devs[0])
            self.device_name = _strip(info["name"])
            self.hostapi = "WASAPI-Loopback"
            self.sr = int(info["defaultSampleRate"])
            self._ch_in = max(1, int(info["maxInputChannels"]))
            self.channels = min(2, self._ch_in)
            self._stream = pa.open(format=pyaudio.paFloat32, channels=self._ch_in, rate=self.sr, input=True,
                                   input_device_index=info["index"], frames_per_buffer=HOP,
                                   stream_callback=self._wasapi_cb)
            self.latency = float(self._stream.get_input_latency())
            self._continue = pyaudio.paContinue
            self._stream.start_stream()
        except Exception:
            pa.terminate()
            self._pa = None
            raise

    def _wasapi_cb(self, in_data, frame_count, time_info, status):
        data = np.frombuffer(in_data, dtype=np.float32).reshape(-1, self._ch_in)[:, : self.channels]
        self._feed(data, time.monotonic() - self.latency)
        return None, self._continue

    # ----- Linux -----

    def _open_pulse(self) -> None:
        monitors, default = _pulse_monitors()
        names = [m["name"] for m in monitors]
        if self.want:
            name = self.want if self.want in names else next((n for n in names if self.want.lower() in n.lower()), None)
            if name is None:
                raise RuntimeError(f"Monitor-Quelle '{self.want}' nicht gefunden")
        else:
            name = default or (names[0] if names else None)
            if name is None:
                raise RuntimeError("Keine Monitor-Quelle gefunden (PulseAudio/PipeWire)")
        desc = next((m["description"] for m in monitors if m["name"] == name), name)
        self.device_name = desc
        self.hostapi = "PulseAudio-Monitor"
        self.sr = PULSE_RATE
        self.channels = 2
        self.latency = PULSE_LATENCY_MS / 1000
        self._proc = subprocess.Popen(
            ["parec", f"--device={name}", "--format=float32le", f"--rate={PULSE_RATE}", "--channels=2",
             f"--latency-msec={PULSE_LATENCY_MS}", "--raw"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0)
        threading.Thread(target=self._pulse_reader, name="audio-parec", daemon=True).start()

    def _pulse_reader(self) -> None:
        chunk = HOP * 2 * 4
        pending = b""
        stream = self._proc.stdout
        while not self._stop.is_set():
            data = stream.read(chunk)
            if not data:
                break
            pending += data
            usable = len(pending) // 8 * 8
            if usable:
                block = np.frombuffer(pending[:usable], dtype=np.float32).reshape(-1, 2)
                pending = pending[usable:]
                self._feed(block, time.monotonic() - self.latency)
        if not self._stop.is_set():
            log.warning("Mithören beendet: parec läuft nicht mehr")

    # ----- gemeinsam -----

    def _feed(self, data: np.ndarray, t_end: float) -> None:
        """In Blöcke zu HOP Samples zerlegen (die Analyse rechnet mit dieser Größe)."""
        with self._lock:
            self._last = time.monotonic()
            buf = data if self._buf is None or not len(self._buf) else np.concatenate([self._buf, data])
            n = len(buf) // HOP
            for i in range(n):
                rest = len(buf) - (i + 1) * HOP
                self._worker.put((np.array(buf[i * HOP:(i + 1) * HOP], np.float32), t_end - rest / self.sr, None))
            self._buf = np.array(buf[n * HOP:], np.float32)

    # Erst nach so langer Pause ohne Daten gilt der Ausgang als still. WASAPI liefert im geteilten Modus
    # in Paketen von 10–30 ms und mit Schwankungen; früher kamen schon nach 13 ms Nullblöcke dazwischen.
    # Das zerhackte die Musik (bis zu 20 % Nullen) und machte die Tempo-Erkennung unmöglich.
    SILENCE_AFTER = 0.25

    def _filler(self) -> None:
        """Stille nachliefern, solange nichts kommt (WASAPI schweigt, wenn nichts spielt).
        Beim Übergang in die Stille wird die ganze Pause auf einmal nachgeliefert, damit die Audio-Zeit
        weiter zur echten Zeit passt."""
        while not self._stop.wait(self.period):
            with self._lock:
                now = time.monotonic()
                gap = now - self._last
                if gap < self.SILENCE_AFTER:
                    continue
                n = int(gap / self.period)
                self._last += n * self.period
                self._buf = None
                self.filled += n
            for i in range(n):
                self._worker.put((np.zeros((HOP, self.channels), np.float32),
                                  now - self.latency - (n - 1 - i) * self.period, None))

    def stop(self) -> None:
        self._stop.set()
        try:
            if self._stream is not None:
                self._stream.stop_stream()
                self._stream.close()
            if self._pa is not None:
                self._pa.terminate()
            if self._proc is not None:
                self._proc.terminate()
                try:
                    self._proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    self._proc.kill()
        finally:
            self._worker.stop()

    def alive(self) -> bool:
        """Läuft der Mitschnitt noch? Stille ist kein Ausfall (WASAPI schweigt, wenn nichts spielt),
        ein ausgesteckter Ausgang beendet aber den Stream bzw. parec."""
        try:
            if self._stream is not None and hasattr(self._stream, "is_active"):
                return bool(self._stream.is_active())
            if self._proc is not None and hasattr(self._proc, "poll"):
                return self._proc.poll() is None
        except Exception:
            return False
        return True

    @property
    def dropped(self) -> int:
        return self._worker.dropped

    def status(self) -> dict:
        return {"kind": "live", "loopback": True, "device": self.device_name, "hostapi": self.hostapi,
                "exclusive": False, "samplerate": self.sr, "channels": self.channels, "note": self.note,
                "latency_ms": round(self.latency * 1000, 1), "dropped": self._worker.dropped,
                "silence_blocks": self.filled}


__all__ = ["PREFIX", "LoopbackInput", "available", "is_loopback", "list_loopback"]
