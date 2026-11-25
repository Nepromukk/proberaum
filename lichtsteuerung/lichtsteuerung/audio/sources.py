"""Audioquellen: Live-Eingang (Soundkarte), Datei-Wiedergabe, Aufnahme.

sounddevice (PortAudio) wird erst bei Bedarf geladen. Fehlt es oder gibt es kein
Ausgabegerät, läuft die Datei-Wiedergabe stumm im Echtzeit-Takt weiter, die Analyse
und damit das Licht funktionieren trotzdem.
"""

from __future__ import annotations

import collections
import logging
import queue
import threading
import time
from pathlib import Path
from typing import Callable

import numpy as np
import soundfile as sf

from .analysis import HOP

log = logging.getLogger(__name__)

# on_block(block (frames, kanäle), monotone Zeit am Blockende, Audio-Zeit am Blockende oder None)
BlockHandler = Callable[[np.ndarray, float, "float | None"], None]


def sounddevice():
    """sounddevice-Modul oder Exception mit verständlicher Meldung."""
    try:
        import sounddevice as sd
        return sd
    except (ImportError, OSError) as e:
        raise RuntimeError(f"Audio-Geräte nicht verfügbar (sounddevice/PortAudio): {e}") from e


# Unter Windows gibt es jedes Gerät mehrfach (MME, DirectSound, WASAPI, WDM-KS, evtl. ASIO).
# MME (Standard von PortAudio) hat 50–100 ms Latenz, WASAPI ca. 10 ms, exklusiv bzw. ASIO noch weniger.
LOW_LATENCY_APIS = ("ASIO", "Windows WASAPI")


def _preferred_apis(sd) -> list[int]:
    names = [h["name"] for h in sd.query_hostapis()]
    return [names.index(n) for n in LOW_LATENCY_APIS if n in names]


def list_devices() -> dict:
    try:
        sd = sounddevice()
        devs = sd.query_devices()
        apis = sd.query_hostapis()
        preferred = _preferred_apis(sd)
    except RuntimeError as e:
        return {"inputs": [], "outputs": [], "error": str(e)}
    out = {"inputs": [], "outputs": [], "error": None,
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
    return out


def resolve_device(spec: str | None, kind: str):
    """Gerät nach Nummer oder Name. Bevorzugt Treiber mit geringer Latenz (Windows: ASIO, WASAPI)."""
    if spec not in (None, "") and str(spec).isdigit():
        return int(spec)
    sd = sounddevice()
    preferred = _preferred_apis(sd)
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
        self._worker = _Worker(handler, "audio-live")
        kwargs = dict(device=dev, channels=self.channels, samplerate=self.sr, blocksize=HOP,
                      dtype="float32", latency="low", callback=self._cb)
        self.exclusive = False
        if exclusive and _is_wasapi(sd, dev):
            try:
                self.stream = sd.InputStream(**kwargs, extra_settings=sd.WasapiSettings(exclusive=True))
                self.exclusive = True
            except Exception as e:
                self.note = f"Exklusiv-Modus nicht möglich, nutze geteilten Modus: {e}"
        if not self.exclusive:
            self.stream = sd.InputStream(**kwargs)
        self.latency = float(self.stream.latency)
        self.stream.start()

    def _cb(self, indata, frames, time_info, status):
        self._worker.put((indata.copy(), time.monotonic() - self.latency, None))

    def stop(self) -> None:
        try:
            self.stream.stop()
            self.stream.close()
        finally:
            self._worker.stop()

    def status(self) -> dict:
        return {"kind": "live", "device": self.device_name, "hostapi": self.hostapi, "exclusive": self.exclusive,
                "samplerate": self.sr, "channels": self.channels, "note": self.note,
                "latency_ms": round(self.latency * 1000, 1), "dropped": self._worker.dropped}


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
        self.out_error = None
        self.latency = 0.0
        if play_output:
            try:
                sd = sounddevice()
                self.out = sd.OutputStream(device=resolve_device(output_device, "output"), samplerate=self.sr,
                                           channels=min(2, self.channels), blocksize=HOP, dtype="float32",
                                           latency=max(self.MIN_OUTPUT_LATENCY, lookahead + 0.02),
                                           callback=self._out_cb)
                self.latency = float(self.out.latency)
                self.out.start()
            except Exception as e:  # kein Ausgabegerät: stumm weiter
                self.out, self.out_error = None, str(e)
                log.info("Datei-Wiedergabe stumm: %s", e)
        threading.Thread(target=self._reader, name="audio-reader", daemon=True).start()
        if self.out is None:
            threading.Thread(target=self._pacer, name="audio-pacer", daemon=True).start()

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
                self.out.stop()
                self.out.close()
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
        while not self._stop.is_set():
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
