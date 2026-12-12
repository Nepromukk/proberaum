"""Ganze Datei vorab analysieren: Zeitleiste mit Wellenform, Abschnitten, Drops und Taktstrichen.

Läuft mit demselben Analyzer wie live, nur schneller als Echtzeit. Das Ergebnis wird neben
der Datei zwischengespeichert (<datei>.analyse.json) und wiederverwendet, solange Datei und
Analyse-Einstellungen (Pegelmodus, Schwellen …) gleich sind.
"""

from __future__ import annotations

import bisect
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

VERSION = 6
# Einstellungen, die das Ergebnis der Analyse verändern. Ändert sich eine, wird neu analysiert.
ANALYSIS_KEYS = ("gain_db", "beat_hp_hz", "beat_min_confidence", "tempo_min_confidence", "bpm_min", "bpm_max", "default_bpm", "level_attack_ms", "level_release_ms",
                 "breakdown_ratio", "min_breakdown_s", "min_breakdown_unit", "drop_ratio", "drop_hold_s", "drop_hold_unit", "noise_floor_db",
                 "level_mode", "bands", "volume_range", "section_bands", "buildup_bands",
                 "quiet_db", "buildup_db", "drop_db", "breakdown_measure", "section_model", "quiet_phase_s", "quiet_phase_unit",
                 "kick_sensitivity", "snare_sensitivity")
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
        # Song-Log: pro Takt Mittel und Spitze jedes Bands, häufigster Abschnitt
        keys = [b.id for b in settings.bands] + ["volume"]
        bar_sum = np.zeros(len(keys))
        bar_max = np.zeros(len(keys))
        bar_n = 0
        bar_secs: dict[str, int] = {}
        bar_start = 0.0
        per_bar: list[dict] = []
        changes: list[tuple[float, str]] = []   # Abschnittswechsel, Breakdown rückdatiert auf seinen Beginn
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
                if not changes or changes[-1][1] != snap.section:
                    ev = a.events[-1] if a.events else None
                    at = ev.t if ev is not None and ev.kind == snap.section else a.t
                    changes.append((at, snap.section))
                lv = np.array([L.get(k, 0.0) for k in keys])
                bar_sum += lv
                np.maximum(bar_max, lv, out=bar_max)
                bar_n += 1
                bar_secs[snap.section] = bar_secs.get(snap.section, 0) + 1
                bar = math.floor(a.tracker.bar_position(a.t))
                if last_bar is not None and bar != last_bar:
                    sec = max(bar_secs, key=bar_secs.get)
                    if sec != "silence":
                        bars.append(round(a.t, 3))
                        bpm_series.append(a.tracker.bpm)
                        per_bar.append({"t": round(bar_start, 2), "bpm": round(a.tracker.bpm, 1), "sec": sec,
                                        "avg": [round(float(x) * 100) for x in bar_sum / max(bar_n, 1)],
                                        "max": [round(float(x) * 100) for x in bar_max]})
                    bar_sum[:] = 0
                    bar_max[:] = 0
                    bar_n = 0
                    bar_secs = {}
                    bar_start = a.t
                last_bar = bar
                if a.t >= next_state:
                    states.append(a.export_state())
                    next_state += STATE_EVERY_S
            done += len(chunk)
            if progress:
                progress(done / max(total, 1))
            if cancel and cancel():
                raise InterruptedError("Analyse abgebrochen")
    # Abschnitt pro Takt aus der Mitte des Takts, mit den rückdatierten Wechseln
    times = [c[0] for c in changes]
    for i, r in enumerate(per_bar):
        end = per_bar[i + 1]["t"] if i + 1 < len(per_bar) else r["t"] + 240.0 / max(r["bpm"], 1)
        j = bisect.bisect_right(times, (r["t"] + end) / 2) - 1
        if j >= 0 and changes[j][1] != "silence":
            r["sec"] = changes[j][1]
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
        "song": {"keys": keys, "names": {b.id: b.name for b in settings.bands} | {"volume": "Gesamt"},
                 "level_mode": settings.level_mode,
                 "section_bands": list(settings.section_bands), "per_bar": per_bar},
    }
    cache_path(path).write_text(json.dumps(result, separators=(",", ":")), encoding="utf-8")
    return result


# ---------- Song-Log: Aufbau und Text für die KI ----------

SEC_KIND = {"drop": "drop", "breakdown": "breakdown", "buildup": "buildup", "quiet": "breakdown"}


def _snap4(n: int) -> int:
    """Auf ganze 4er-Phrasen runden, wenn es nur um einen Takt danebenliegt."""
    r = round(n / 4) * 4
    return r if r and abs(r - n) <= 1 else n


def song_structure(result: dict) -> list[dict]:
    """Song-Aufbau aus der Analyse: Teile mit Takten (Intro, Build-up, Drop, Breakdown, Strophe, Outro).

    Nach einem Drop hält die Erkennung den Drop nur eine Weile (drop_hold). Bleibt der Bass danach
    ähnlich laut, zählt das noch zum Drop. Ruhige Teile am Anfang = Intro, am Ende = Outro."""
    song = result.get("song") or {}
    rows = song.get("per_bar") or []
    if not rows:
        return []
    keys = song["keys"]
    sb = [keys.index(k) for k in song.get("section_bands", []) if k in keys] or [keys.index("volume")]
    bass = [max(r["avg"][i] for i in sb) for r in rows]
    drop_bass = [b for b, r in zip(bass, rows) if r["sec"] == "drop"]
    drop_level = (sum(drop_bass) / len(drop_bass)) if drop_bass else None
    labels: list[str] = []
    for b, r in zip(bass, rows):
        sec = r["sec"]
        if sec == "normal" and labels and labels[-1] == "drop" and drop_level and b >= 0.8 * drop_level:
            sec = "drop"
        labels.append(sec)
    # Zusammenfassen
    runs: list[list] = []
    for lab in labels:
        if runs and runs[-1][0] == lab:
            runs[-1][1] += 1
        else:
            runs.append([lab, 1])
    # Mini-Teile (1 Takt) dem vorigen zuschlagen
    merged: list[list] = []
    for lab, n in runs:
        if merged and (n <= 1 or merged[-1][0] == lab):
            merged[-1][1] += n
        else:
            merged.append([lab, n])
    out = []
    for i, (lab, n) in enumerate(merged):
        if lab in SEC_KIND and not (lab == "quiet" and i in (0, len(merged) - 1)):   # ruhig am Rand = Intro/Outro
            kind = SEC_KIND[lab]
        elif i == 0:
            kind = "intro"
        elif i == len(merged) - 1:
            kind = "outro"
        else:
            kind = "strophe"
        out.append({"kind": kind, "bars": max(1, min(256, _snap4(n))), "on": True})
    return out[:16]


SEC_LABELS = {"normal": "Normal", "breakdown": "Breakdown (ruhig)", "quiet": "Ruhige Phase", "buildup": "Build-up", "drop": "Drop"}


def song_log_text(result: dict, max_rows: int = 400) -> str:
    """Kompaktes Log pro Takt für einen KI-Chat: Takt, Zeit, Abschnitt, Pegel je Band (Mittel/Spitze 0–100).

    Oben steht eine Zusammenfassung je Abschnitt, damit die KI Schwellen (z. B. für „Warten auf“) ablesen kann,
    ohne alle Zeilen auszuwerten. Die Spalten nennen Name und ID der Bänder (IDs für `drive`/`wait_band`)."""
    song = result.get("song") or {}
    rows = song.get("per_bar") or []
    keys = song.get("keys", [])
    names = song.get("names", {})
    mode = song.get("level_mode")
    col = lambda k: f"{names.get(k, k)} ({k})"
    head = [f"Datei: {result.get('file')} · Dauer {result.get('duration', 0):.0f} s · BPM {result.get('bpm')}",
            "Pegel 0–100 = genau der Wert, den Effekte, „Tempo treibt“ und „Warten auf“ live bekommen"
            + (" (Pegelmodus fest/eingemessen)" if mode == "fixed" else " (Pegelmodus automatisch)" if mode else "") + "."]
    # Zusammenfassung je Abschnitt: Ø der Takt-Mittel / Ø der Takt-Spitzen
    summary = []
    for sec, label in SEC_LABELS.items():
        sel = [r for r in rows if r["sec"] == sec]
        if not sel:
            continue
        avg = [round(sum(r["avg"][i] for r in sel) / len(sel)) for i in range(len(keys))]
        mx = [round(sum(r["max"][i] for r in sel) / len(sel)) for i in range(len(keys))]
        summary.append(f"{label} | {len(sel)} | " + " | ".join(f"{a}/{m}" for a, m in zip(avg, mx)))
    if summary:
        head += ["", "Typische Pegel je Abschnitt (Ø/Spitze), Spalten: Abschnitt | Takte | "
                 + " | ".join(col(k) for k in keys)] + summary + [""]
    head.append("Pro Takt, Spalten: Takt | Zeit (s) | Abschnitt (Audio-Erkennung) | "
                + " | ".join(f"{col(k)} Ø/max" for k in keys))
    lines = []
    step = max(1, math.ceil(len(rows) / max_rows))
    for i in range(0, len(rows), step):
        r = rows[i]
        lv = " | ".join(f"{a}/{m}" for a, m in zip(r["avg"], r["max"]))
        lines.append(f"{i + 1} | {r['t']:.1f} | {r['sec']} | {lv}")
    struct = song_structure(result)
    tail = ["", "Erkannter Aufbau (Takte): " + ", ".join(f"{s['kind']} {s['bars']}" for s in struct)]
    return "\n".join(head + lines + tail)
