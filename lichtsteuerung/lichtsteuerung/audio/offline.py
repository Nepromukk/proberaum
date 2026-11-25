"""Ganze Datei vorab analysieren: Zeitleiste mit Wellenform, Abschnitten, Drops und Taktstrichen.

Läuft mit demselben Analyzer wie live, nur schneller als Echtzeit. Das Ergebnis wird neben
der Datei zwischengespeichert (<datei>.analyse.json) und bei unveränderter Datei wiederverwendet.
"""

from __future__ import annotations

import json
import math
import statistics
from pathlib import Path
from typing import Callable

import numpy as np
import soundfile as sf

from ..models import AudioSettings
from .analysis import HOP, Analyzer, mono

VERSION = 2
STATE_EVERY_S = 1.0
BUCKET_S = 0.1


def cache_path(path: Path) -> Path:
    return path.with_name(path.name + ".analyse.json")


def _fingerprint(path: Path) -> dict:
    st = path.stat()
    return {"size": st.st_size, "mtime": int(st.st_mtime), "version": VERSION}


def load_cached(path: Path) -> dict | None:
    c = cache_path(path)
    try:
        data = json.loads(c.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if data.get("fingerprint") == _fingerprint(path) else None


def analyze_file(path: Path, settings: AudioSettings, progress: Callable[[float], None] | None = None,
                 cancel: Callable[[], bool] | None = None) -> dict:
    path = Path(path)
    with sf.SoundFile(str(path)) as f:
        sr, total = f.samplerate, f.frames
        a = Analyzer(sr, settings)
        per_bucket = max(1, round(BUCKET_S * sr / HOP))
        vol, bass, mid, high = [], [], [], []
        acc = np.zeros(4)
        count = 0
        bars: list[float] = []
        bpm_series: list[float] = []
        last_bar = None
        states: list[dict] = []
        next_state = 0.0
        done = 0
        for chunk in f.blocks(blocksize=HOP * 64, dtype="float32", always_2d=True):
            m = mono(chunk)
            for i in range(0, len(m), HOP):
                a.process(m[i:i + HOP])
                snap = a.snapshot()
                L = snap.levels
                acc += (L["volume"], L["bass"], L["mid"], L["high"])
                count += 1
                if count == per_bucket:
                    v = acc / count
                    vol.append(round(float(v[0]), 3)); bass.append(round(float(v[1]), 3))
                    mid.append(round(float(v[2]), 3)); high.append(round(float(v[3]), 3))
                    acc[:] = 0
                    count = 0
                bar = math.floor(a.tracker.bar_position(a.t))
                if last_bar is not None and bar != last_bar and snap.section != "silence":
                    bars.append(round(a.t, 3))
                    bpm_series.append(a.tracker.bpm)
                last_bar = bar
                if a.t >= next_state:
                    states.append(a.export_state())
                    next_state += STATE_EVERY_S
            done += len(chunk)
            if progress:
                progress(done / max(total, 1))
            if cancel and cancel():
                raise InterruptedError("Analyse abgebrochen")
    result = {
        "fingerprint": _fingerprint(path),
        "file": path.name,
        "duration": round(total / sr, 3),
        "samplerate": sr,
        "bucket_s": per_bucket * HOP / sr,
        "bpm": round(statistics.median(bpm_series), 2) if bpm_series else None,
        "beat_detection": a.has_beat_detection,
        "overview": {"volume": vol, "bass": bass, "mid": mid, "high": high},
        "events": [{"t": round(e.t, 3), "kind": e.kind} for e in a.events],
        "bars": bars,
        "states": states,
    }
    cache_path(path).write_text(json.dumps(result, separators=(",", ":")), encoding="utf-8")
    return result
