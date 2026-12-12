"""Pegel einmessen: aus einer Song-Datei feste Pegelbereiche und Schwellen vorrechnen.

Ablauf:
1. `collect()` spielt die Datei durch die Analyse (Pegel automatisch, so wie live) und sammelt pro Block
   die Hüllkurve jedes Bands in dBFS, die Messwerte der Abschnitts-Erkennung und den erkannten Abschnitt.
2. `suggest()` rechnet daraus Bereiche: 0 % knapp über den leisen Stellen, 100 % bei den lauten Spitzen
   (Perzentile, je nach „Charakter“). Die Schwellen für ruhige Stelle, Build-up und Drop liegen zwischen
   den Pegeln, die die automatische Erkennung in diesen Abschnitten gemessen hat.
3. `preview()` zeigt vorher/nachher: wie oft jedes Band bei 0 % bzw. 100 % klebt und welche Abschnitte
   die festen Werte im Song erkennen würden (zweiter Durchlauf im festen Modus).

Die KI ist optional: `prompt_text()` beschreibt die Messung und den Vorschlag, `read_answer()` liest
die Antwort (nur Pegelwerte, nichts anderes) und prüft sie wie eine Eingabe von Hand.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable

import numpy as np
import soundfile as sf

from ..models import AudioSettings
from .analysis import HOP, Analyzer, mono

EVERY = 4                       # jeden 4. Block sammeln (256 Samples → ca. 21 ms bei 48 kHz)
PUNCH = {                       # Charakter: (0 %-Perzentil, 100 %-Perzentil, Mindest-Pegel beim Median)
    "soft": (10.0, 99.5, 0.5),  # weich: selten ganz aus, selten voll
    "normal": (20.0, 97.0, 0.4),
    "hard": (35.0, 92.0, 0.25),  # knackig: oft aus, Spitzen oft voll
}
PUNCH_LABELS = {"soft": "Weich", "normal": "Normal", "hard": "Knackig"}
MIN_SPAN_DB = 6.0
SECTION_KEYS = ("quiet_db", "buildup_db", "drop_db")
MIN_SECTION_S = 2.0            # so viel Abschnitt muss es geben, damit er für die Schwelle zählt


def _r(x: float) -> float:
    return round(float(x) * 2) / 2   # auf 0,5 dB


def _clamp(x: float) -> float:
    return max(-120.0, min(0.0, x))


def _run(path: Path, settings: AudioSettings, collect: bool,
         cancel: Callable[[], bool] | None = None) -> dict[str, Any]:
    """Datei einmal durch die Analyse. collect: Pegel sammeln, sonst nur Abschnitte zählen."""
    keys = [b.id for b in settings.bands] + ["volume"]
    db: dict[str, list[float]] = {k: [] for k in keys}
    meas: dict[str, list[float]] = {"bass_slow_db": [], "bass_fast_db": [], "hm_db": []}
    secs: list[str] = []
    events: list[dict] = []
    n = 0
    with sf.SoundFile(str(path)) as f:
        sr = f.samplerate
        a = Analyzer(sr, settings)
        for chunk in f.blocks(blocksize=HOP * 64, dtype="float32", always_2d=True):
            m = mono(chunk)
            for i in range(0, len(m), HOP):
                a.process(m[i:i + HOP])
                n += 1
                if n % EVERY:
                    continue
                snap = a.snapshot()
                if snap.section == "silence" or snap.level_db < settings.noise_floor_db:
                    continue
                secs.append(snap.section)
                if collect:
                    for k in keys:
                        db[k].append(snap.db.get(k, -120.0))
                    for k in meas:
                        meas[k].append(getattr(snap, k))
            if cancel and cancel():
                raise InterruptedError("Einmessen abgebrochen")
        duration = n * HOP / sr
    events = [{"t": round(e.t, 2), "kind": e.kind} for e in a.events]
    out: dict[str, Any] = {"duration": round(duration, 2), "block_s": EVERY * HOP / sr,
                           "sections": secs, "events": events}
    if collect:
        out["db"] = db
        out["meas"] = meas
    return out


def collect(path: Path, settings: AudioSettings, cancel: Callable[[], bool] | None = None) -> dict[str, Any]:
    """Messung mit automatischem Pegel (so erkennt das Programm die Abschnitte ohne feste Werte)."""
    ref = settings.model_copy(update={"level_mode": "auto"})
    res = _run(Path(path), ref, collect=True, cancel=cancel)
    res["file"] = Path(path).name
    res["keys"] = [b.id for b in settings.bands] + ["volume"]
    res["names"] = {b.id: b.name for b in settings.bands} | {"volume": "Gesamt"}
    res["gain_db"] = settings.gain_db
    return res


def _pct(values: list[float], q: float) -> float | None:
    return float(np.percentile(values, q)) if values else None


def _by_section(m: dict[str, Any], key: str, wanted: tuple[str, ...]) -> list[float]:
    return [v for v, s in zip(m["meas"][key], m["sections"]) if s in wanted]


def stats(m: dict[str, Any]) -> dict[str, Any]:
    """Kennzahlen der Messung (für Anzeige und KI-Prompt)."""
    bands = {}
    for k in m["keys"]:
        v = m["db"][k]
        bands[k] = {f"p{q}": (round(_pct(v, q), 1) if v else None) for q in (5, 15, 50, 85, 95, 99)}
    secs = {}
    min_n = MIN_SECTION_S / m["block_s"]
    for name, wanted in (("normal", ("normal",)), ("breakdown", ("breakdown", "quiet")),
                         ("buildup", ("buildup",)), ("drop", ("drop",))):
        cnt = sum(1 for s in m["sections"] if s in wanted)
        row: dict[str, Any] = {"s": round(cnt * m["block_s"], 1)}
        if cnt >= min_n:
            for key in m["meas"]:
                vals = _by_section(m, key, wanted)
                row[key] = round(float(np.median(vals)), 1)
        secs[name] = row
    return {"bands": bands, "sections": secs}


def suggest(m: dict[str, Any], settings: AudioSettings, punch: str = "normal") -> dict[str, Any]:
    """Vorschlag für den festen Pegelmodus: Bereiche aller Bänder und Schwellen der Abschnitte."""
    lo_q, hi_q, mid = PUNCH.get(punch, PUNCH["normal"])
    ranges = {}
    for k in m["keys"]:
        v = m["db"][k]
        if not v:
            continue
        hi = _clamp(_r(_pct(v, hi_q)))
        # 0 % beim leisen Perzentil, aber so tief, dass der typische Pegel (Median) mindestens „mid“ ergibt.
        # Sonst sitzt Musik mit gleichmäßigem Pegel fast immer bei 0 %.
        med = _pct(v, 50)
        lo = _clamp(_r(min(_pct(v, lo_q), hi - (hi - med) / (1 - mid))))
        if hi - lo < MIN_SPAN_DB:
            lo = _clamp(hi - MIN_SPAN_DB)
            if hi - lo < MIN_SPAN_DB:      # ganz oben angestoßen
                hi, lo = 0.0, -MIN_SPAN_DB
        ranges[k] = {"lo_db": lo, "hi_db": hi}
    bands = [b.model_dump(mode="json") | ranges.get(b.id, {}) for b in settings.bands]
    out: dict[str, Any] = {"level_mode": "fixed", "bands": bands,
                           "volume_range": ranges.get("volume", settings.volume_range.model_dump(mode="json"))}
    out.update(_thresholds(m))
    return out


def _thresholds(m: dict[str, Any]) -> dict[str, float]:
    """Schwellen zwischen den Pegeln, die die automatische Erkennung je Abschnitt gemessen hat."""
    min_n = MIN_SECTION_S / m["block_s"]
    quiet_secs, loud_secs = ("breakdown", "quiet", "buildup"), ("normal", "drop")
    slow_loud = _by_section(m, "bass_slow_db", loud_secs) or m["meas"]["bass_slow_db"]
    slow_quiet = _by_section(m, "bass_slow_db", quiet_secs)
    n_slow = float(np.median(slow_loud)) if slow_loud else -30.0
    if len(slow_quiet) >= min_n and n_slow - float(np.median(slow_quiet)) >= 4:
        quiet = (n_slow + float(np.median(slow_quiet))) / 2
    else:
        quiet = n_slow - 8.0
    fast_drop = _by_section(m, "bass_fast_db", ("drop",))
    fast_quiet = _by_section(m, "bass_fast_db", quiet_secs)
    fast_loud = _by_section(m, "bass_fast_db", loud_secs) or m["meas"]["bass_fast_db"]
    if len(fast_drop) >= min_n and len(fast_quiet) >= min_n:
        drop = (float(np.percentile(fast_drop, 30)) + float(np.percentile(fast_quiet, 90))) / 2
    else:
        drop = (float(np.median(fast_loud)) if fast_loud else -20.0) - 3.0
    hm_up = _by_section(m, "hm_db", ("buildup",))
    hm_bd = _by_section(m, "hm_db", ("breakdown", "quiet"))
    if len(hm_up) >= min_n and len(hm_bd) >= min_n:
        buildup = (float(np.median(hm_up)) + float(np.median(hm_bd))) / 2
    elif len(hm_bd) >= min_n:
        buildup = float(np.median(hm_bd)) + 4.0
    else:
        hm = m["meas"]["hm_db"]
        buildup = float(np.percentile(hm, 60)) if hm else -35.0
    drop = max(drop, quiet + 2.0)   # Drop muss über der ruhigen Stelle liegen
    return {"quiet_db": _clamp(_r(quiet)), "buildup_db": _clamp(_r(buildup)), "drop_db": _clamp(_r(drop))}


def merged(settings: AudioSettings, values: dict[str, Any]) -> AudioSettings:
    """Pegelwerte (Vorschlag oder KI-Antwort) in die Einstellungen übernehmen und prüfen."""
    data = settings.model_dump(mode="json")
    for k in ("level_mode", "volume_range", *SECTION_KEYS):
        if k in values:
            data[k] = values[k]
    if "bands" in values:
        given = {b.get("id"): b for b in values["bands"] if isinstance(b, dict)}
        for b in data["bands"]:
            g = given.get(b["id"])
            if g:
                for k in ("lo_db", "hi_db"):
                    if k in g:
                        b[k] = g[k]
    return AudioSettings.model_validate(data)


def _usage(m: dict[str, Any], s: AudioSettings) -> dict[str, dict[str, int]]:
    """Pro Band: Anteil der Zeit bei 0 % und 100 % und der mittlere Pegel, in Prozent."""
    ranges = {b.id: (b.lo_db, b.hi_db) for b in s.bands} | {"volume": (s.volume_range.lo_db, s.volume_range.hi_db)}
    out = {}
    for k in m["keys"]:
        v = np.asarray(m["db"][k])
        if not len(v) or k not in ranges:
            continue
        lo, hi = ranges[k]
        lvl = np.clip((v - lo) / (hi - lo), 0, 1)
        out[k] = {"off": round(float(np.mean(lvl <= 0.001)) * 100), "full": round(float(np.mean(lvl >= 0.999)) * 100),
                  "avg": round(float(np.mean(lvl)) * 100)}
    return out


def _count(events: list[dict]) -> dict[str, int]:
    c = {k: sum(1 for e in events if e["kind"] == k) for k in ("breakdown", "buildup", "drop")}
    c["breakdown"] += sum(1 for e in events if e["kind"] == "quiet")   # ruhige Phase (DnB) zählt als ruhige Stelle
    return c


def _agree(ref: list[str], other: list[str]) -> int:
    """Wie viel der Zeit beide Erkennungen denselben Abschnitt sehen (ruhig/Build-up/Drop/normal)."""
    n = min(len(ref), len(other))
    if not n:
        return 0
    return round(sum(1 for a, b in zip(ref[:n], other[:n]) if a == b) / n * 100)


def preview(path: Path, m: dict[str, Any], current: AudioSettings, proposed: AudioSettings,
            cancel: Callable[[], bool] | None = None) -> dict[str, Any]:
    """Vorher/nachher. Abschnitte: Automatik (Bezug), aktuelle Einstellung, Vorschlag im festen Modus."""
    check = _run(Path(path), proposed, collect=False, cancel=cancel)
    out = {"usage": {"before": _usage(m, current), "after": _usage(m, proposed)},
           "sections": {"auto": _count(m["events"]), "after": _count(check["events"]),
                        "agree_after": _agree(m["sections"], check["sections"])},
           "events_after": check["events"]}
    if current.level_mode == "fixed":
        cur = _run(Path(path), current, collect=False, cancel=cancel)
        out["sections"]["before"] = _count(cur["events"])
        out["sections"]["agree_before"] = _agree(m["sections"], cur["sections"])
    return out


# ---------- KI (optional) ----------

ANSWER_EXAMPLE = {
    "audio": {"bands": [{"id": "bass", "lo_db": -40, "hi_db": -14}], "volume_range": {"lo_db": -42, "hi_db": -12},
              "quiet_db": -28, "buildup_db": -36, "drop_db": -19},
    "why": "Bass später voll, damit Drops mehr Unterschied haben",
}


def prompt_text(m: dict[str, Any], settings: AudioSettings, proposal: dict[str, Any], wish: str) -> str:
    st = stats(m)
    lines = [
        "Du hilfst beim Einmessen einer Lichtsteuerung, die auf Musik reagiert. Jedes Frequenzband liefert den "
        "Effekten einen Pegel von 0 bis 100 %. Im festen Pegelmodus gilt: Hüllkurve des Bands in dBFS, "
        "bei lo_db = 0 %, bei hi_db = 100 %, dazwischen linear. hi_db muss mindestens 1 dB über lo_db liegen, "
        "alle Werte zwischen -120 und 0.",
        "Abschnitte: Ruhige Stelle (Breakdown), wenn „Bass Ø 1,5 s“ eine Weile unter quiet_db liegt. Build-up in "
        "einer ruhigen Stelle, wenn „Build-up Ø 1 s“ über buildup_db steigt. Drop nach einer ruhigen Stelle, wenn "
        "„Bass kurz“ über drop_db springt.",
        "",
        f"Song-Datei: {m['file']} ({m['duration']:.0f} s), Eingangsverstärkung {m['gain_db']:+.1f} dB.",
        "",
        "Gemessene Hüllkurven pro Band (dBFS, Perzentile über die Zeit ohne Stille):",
        "| Band (id) | P5 | P15 | P50 | P85 | P95 | P99 | aktuell lo/hi | Vorschlag lo/hi |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    cur = {b.id: b for b in settings.bands}
    prop = {b["id"]: b for b in proposal["bands"]}
    for k in m["keys"]:
        b = st["bands"][k]
        if k == "volume":
            c, p = settings.volume_range, proposal["volume_range"]
            c_txt, p_txt = f"{c.lo_db:g}/{c.hi_db:g}", f"{p['lo_db']:g}/{p['hi_db']:g}"
        else:
            c_txt = f"{cur[k].lo_db:g}/{cur[k].hi_db:g}"
            p_txt = f"{prop[k]['lo_db']:g}/{prop[k]['hi_db']:g}"
        vals = " | ".join("–" if b[f"p{q}"] is None else f"{b[f'p{q}']:g}" for q in (5, 15, 50, 85, 95, 99))
        lines.append(f"| {m['names'].get(k, k)} ({k}) | {vals} | {c_txt} | {p_txt} |")
    lines += ["", "Messwerte der Abschnitts-Erkennung je Abschnitt (Median dBFS, erkannt mit automatischem Pegel):",
              "| Abschnitt | Dauer s | Bass Ø 1,5 s | Bass kurz | Build-up Ø 1 s |", "|---|---|---|---|---|"]
    for name, label in (("normal", "Normal"), ("breakdown", "Ruhige Stelle"), ("buildup", "Build-up"), ("drop", "Drop")):
        r = st["sections"][name]
        cells = " | ".join(f"{r[k]:g}" if k in r else "–" for k in ("bass_slow_db", "bass_fast_db", "hm_db"))
        lines.append(f"| {label} | {r['s']:g} | {cells} |")
    lines += ["",
              f"Aktuelle Schwellen: quiet_db {settings.quiet_db:g}, buildup_db {settings.buildup_db:g}, "
              f"drop_db {settings.drop_db:g}.",
              f"Vorschlag des Programms: quiet_db {proposal['quiet_db']:g}, buildup_db {proposal['buildup_db']:g}, "
              f"drop_db {proposal['drop_db']:g}.",
              "",
              "Wunsch: " + (wish.strip() or "Gut ausgewogen: Effekte sollen den Unterschied zwischen ruhigen "
                                             "Stellen und Drops deutlich zeigen, ohne dauernd voll zu sein."),
              "",
              "Antworte nur mit einem JSON-Objekt in diesem Format (Bänder, die du nicht ändern willst, darfst du "
              "weglassen; ids genau wie in der Tabelle):",
              "```json", json.dumps(ANSWER_EXAMPLE, ensure_ascii=False, indent=2), "```"]
    return "\n".join(lines)


def read_answer(text: str, settings: AudioSettings) -> tuple[dict[str, Any], str, list[str]]:
    """KI-Antwort lesen: nur Pegelwerte. Liefert (Werte, Begründung, Hinweise). Wirft ValueError."""
    from ..effects.validate import EffectError, extract_json
    try:
        data = extract_json(text)
    except EffectError as e:
        raise ValueError(str(e)) from None
    if not isinstance(data, dict):
        raise ValueError("Die Antwort ist kein JSON-Objekt")
    audio = data.get("audio", data)
    if not isinstance(audio, dict):
        raise ValueError("„audio“ fehlt in der Antwort")
    notes = []
    known = {b.id for b in settings.bands}
    values: dict[str, Any] = {"level_mode": "fixed"}
    for k in SECTION_KEYS:
        if isinstance(audio.get(k), (int, float)):
            values[k] = float(audio[k])
    vr = audio.get("volume_range")
    if isinstance(vr, dict):
        values["volume_range"] = {k: float(vr[k]) for k in ("lo_db", "hi_db") if isinstance(vr.get(k), (int, float))}
        values["volume_range"] = settings.volume_range.model_dump(mode="json") | values["volume_range"]
    bands = []
    for b in audio.get("bands") or []:
        if not isinstance(b, dict):
            continue
        if b.get("id") not in known:
            notes.append(f"Band „{b.get('id')}“ gibt es nicht, übersprungen")
            continue
        bands.append({"id": b["id"], **{k: float(b[k]) for k in ("lo_db", "hi_db") if isinstance(b.get(k), (int, float))}})
    if bands:
        values["bands"] = bands
    ignored = sorted(set(audio) - {"bands", "volume_range", *SECTION_KEYS, "level_mode"})
    if ignored:
        notes.append("Ignoriert (gehört nicht zum Einmessen): " + ", ".join(ignored))
    try:
        s = merged(settings, values)
    except Exception as e:  # pydantic: Werte außerhalb des Bereichs
        raise ValueError(f"Werte ungültig: {e}") from None
    full = {"level_mode": "fixed", "bands": [b.model_dump(mode="json") for b in s.bands],
            "volume_range": s.volume_range.model_dump(mode="json"),
            **{k: getattr(s, k) for k in SECTION_KEYS}}
    why = data.get("why") if isinstance(data.get("why"), str) else ""
    return full, why[:300], notes
