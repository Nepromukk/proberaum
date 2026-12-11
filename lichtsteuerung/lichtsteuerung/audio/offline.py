"""Ganze Datei vorab analysieren: Zeitleiste mit Wellenform, Abschnitten, Drops und Taktstrichen.

Läuft mit demselben Analyzer wie live, nur schneller als Echtzeit. Das Ergebnis wird neben
der Datei zwischengespeichert (<datei>.analyse.json) und wiederverwendet, solange Datei und
Analyse-Einstellungen (Pegelmodus, Schwellen …) gleich sind.
"""

from __future__ import annotations

import hashlib
import json
import math
import statistics
from pathlib import Path
from typing import Callable

import numpy as np
import soundfile as sf

from ..models import AudioSettings
from .analysis import HOP, Analyzer, mono

VERSION = 3
# Einstellungen, die das Ergebnis der Analyse verändern. Ändert sich eine, wird neu analysiert.
ANALYSIS_KEYS = ("gain_db", "beat_hp_hz", "beat_min_confidence", "tempo_min_confidence", "bpm_min", "bpm_max", "default_bpm", "level_attack_ms", "level_release_ms",
                 "breakdown_ratio", "min_breakdown_s", "min_breakdown_unit", "drop_ratio", "drop_hold_s", "drop_hold_unit", "noise_floor_db",
                 "level_mode", "bands", "volume_range", "section_bands", "buildup_bands",
                 "quiet_db", "buildup_db", "drop_db")
STATE_EVERY_S = 1.0
BUCKET_S = 0.1


def cache_path(path: Path) -> Path:
    return path.with_name(path.name + ".analyse.json")


def settings_key(settings: AudioSettings) -> str:
    relevant = settings.model_dump(mode="json", include=set(ANALYSIS_KEYS))
    return hashlib.sha1(json.dumps(relevant, sort_keys=True).encode()).hexdigest()[:12]


def _fingerprint(path: Path, settings: AudioSettings) -> dict:
    st = path.stat()
    return {"size": st.st_size, "mtime": int(st.st_mtime), "version": VERSION, "settings": settings_key(settings)}


def load_cached(path: Path, settings: AudioSettings) -> dict | None:
    c = cache_path(path)
    try:
        data = json.loads(c.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if data.get("fingerprint") == _fingerprint(path, settings) else None


def analyze_file(path: Path, settings: AudioSettings, progress: Callable[[float], None] | None = None,
                 cancel: Callable[[], bool] | None = None) -> dict:
    path = Path(path)
    with sf.SoundFile(str(path)) as f:
        sr, total = f.samplerate, f.frames
        a = Analyzer(sr, settings)
        per_bucket = max(1, round(BUCKET_S * sr / HOP))
        vol, bass = [], []
        acc = np.zeros(2)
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
                # „Bass“ der Zeitleiste = lautestes der Bänder, die für ruhige Stelle/Drop zählen
                acc += (L.get("volume", 0.0), max(L.get(k, 0.0) for k in settings.section_bands))
                count += 1
                if count == per_bucket:
                    v = acc / count
                    vol.append(round(float(v[0]), 3)); bass.append(round(float(v[1]), 3))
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
        "fingerprint": _fingerprint(path, settings),
        "file": path.name,
        "duration": round(total / sr, 3),
        "samplerate": sr,
        "bucket_s": per_bucket * HOP / sr,
        "bpm": round(statistics.median(bpm_series), 2) if bpm_series else None,
        "beat_detection": a.has_beat_detection,
        "overview": {"volume": vol, "bass": bass},
        "events": [{"t": round(e.t, 3), "kind": e.kind} for e in a.events],
        "bars": bars,
        "states": states,
    }
    cache_path(path).write_text(json.dumps(result, separators=(",", ":")), encoding="utf-8")
    return result
