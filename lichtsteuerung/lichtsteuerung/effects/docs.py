"""Beschreibung des Effekt-Formats für Oberfläche, Doku und KI-Prompt, erzeugt aus dem Datenmodell."""

from __future__ import annotations

import json
from typing import Any

from ..models import ROLE_SOURCES, AudioSettings
from . import formula
from .model import (FLIP_FIELDS, GENERATOR_LABELS, LAYER_TYPES, MOD_SOURCE_LABELS, SPREAD_HINTS, SPREAD_LABELS, SYNC_BARS,
                    Effect, FlipFields, LayerBase, Modulation)

BASE_FIELDS = list(LayerBase.model_fields)


def _props(model) -> dict[str, Any]:
    return model.model_json_schema()["properties"]


def _required(model) -> set[str]:
    return set(model.model_json_schema().get("required", []))


def catalog() -> dict[str, Any]:
    """Für den Editor: Felder mit Titel, Bereich, Standard, Darstellung."""
    effect_props = {k: v for k, v in _props(Effect).items() if k not in ("layers", "version")}
    base = {k: v for k, v in _props(LayerBase).items()}
    generators = {}
    for gid, model in LAYER_TYPES.items():
        props = _props(model)
        generators[gid] = {
            "label": GENERATOR_LABELS[gid],
            "description": (model.__doc__ or "").strip(),
            "fields": {k: v for k, v in props.items() if k not in BASE_FIELDS and k != "generator"},
            "defaults": model().model_dump(mode="json"),
        }
    mod = _props(Modulation)
    return {"effect": effect_props, "layer": base, "generators": generators, "mod": mod,
            "formula": {"variables": formula.VARIABLES, "levels": formula.LEVELS_DOC,
                        "functions": {k: f"{k}() – {v[3]}" for k, v in formula.FUNCTIONS.items()}},
            "mod_default": Modulation(param="opacity", source="beat").model_dump(mode="json"),
            "sync_bars": SYNC_BARS}


def _type_text(p: dict[str, Any]) -> str:
    if p.get("pulses"):
        return "Quelle: `off`, Impuls oder Pegel (siehe Modulation)"
    if p.get("bands"):
        return "Quelle, siehe unten"
    if p.get("format") == "formula":
        return "Formel (Text)"
    if p.get("format") == "color":
        return "Farbe `#rrggbb`"
    if p.get("format") == "palette":
        return f"Liste von {p.get('minItems', 1)}–{p.get('maxItems', 8)} Farben `#rrggbb`"
    if "enum" in p:
        return " \\| ".join(f"`{x}`" for x in p["enum"])
    if p.get("type") == "array" and "Modulation" in json.dumps(p.get("items", {})):
        return f"Liste von Modulationen (max. {p.get('maxItems', 8)})"
    return {"number": "Zahl", "integer": "Ganzzahl", "boolean": "`true`/`false`",
            "string": "Text"}.get(p.get("type", ""), p.get("type", ""))


def _range_text(p: dict[str, Any]) -> str:
    lo, hi = p.get("minimum", p.get("exclusiveMinimum")), p.get("maximum", p.get("exclusiveMaximum"))
    if lo is None and hi is None:
        return ""
    return f"{lo if lo is not None else ''} … {hi if hi is not None else ''}"


def _table(model, skip: tuple[str, ...] = ()) -> str:
    props, required = _props(model), _required(model)
    rows = ["| Feld | Typ | Bereich | Standard | Bedeutung |", "|---|---|---|---|---|"]
    for name, p in props.items():
        if name in skip:
            continue
        if "default" in p:
            default = json.dumps(p["default"], ensure_ascii=False)
        else:
            default = "*Pflicht*" if name in required else "[]"
        meaning = p.get("title", "")
        if p.get("description"):
            meaning += f": {p['description']}"
        rows.append(f"| `{name}` | {_type_text(p)} | {_range_text(p)} | `{default}` | {meaning} |"
                    .replace("`*Pflicht*`", "*Pflicht*"))
    return "\n".join(rows)


def _fmt_hz(hz: float) -> str:
    return f"{hz / 1000:g} kHz" if hz >= 1000 else f"{hz:g} Hz"


ROLE_NAMES = {"synth": "Synth", "vocal": "Vocal", "hihat": "Hi-Hats"}


def reference_markdown(audio: AudioSettings | None = None) -> str:
    """audio: Audio-Einstellungen dieser Installation (Bänder, Rollen). Ohne: Standardwerte."""
    audio = audio or AudioSettings()
    bands = audio.bands
    names = {b.id: b.name for b in bands}
    parts = [
        "## Effekt (oberste Ebene)",
        _table(Effect, skip=("layers",)),
        "",
        "`layers`: Liste von 0–8 Ebenen, unterste zuerst. Jede Ebene hat ein Feld `generator` "
        "und dessen Parameter. Leere Liste = schwarz.",
        "",
        "Alle Positionen und Längen sind relativ zum Gerät (0 = Anfang, 1 = Ende), "
        "damit derselbe Effekt auf jedem Gerät gleich aussieht, egal wie viele Pixel es hat.",
        "",
        "## Mehrere Geräte",
        "`spread` gilt für den ganzen Effekt und jede Ebenen-Art:",
        *[f"- `{k}` ({SPREAD_LABELS[k]}): {SPREAD_HINTS[k]}" for k in SPREAD_LABELS],
        "",
        "`offset` wirkt nur bei `spread: \"offset\"` und ist der Abstand von Gerät zu Gerät als Anteil eines Durchlaufs. "
        "Klein (0.05–0.15) wandert der Effekt von Gerät zu Gerät, 0.38 macht alle deutlich verschieden, 0.5 lässt immer "
        "zwei Geräte abwechseln. Ebenen mit Takt-Sync verschieben sich um ganze Schritte im Takt, Blitze im Takt und "
        "Modulationen durch Musik gar nicht. Für einen Versatz braucht eine Formel also kein `dev`.",
        "",
        "## Felder jeder Ebene",
        _table(LayerBase),
        "",
        "Mischmodi im Detail:",
        "- `normal`: überdeckt die Ebenen darunter. Transparente Stellen (z. B. zwischen Lauflichtern, "
        "dunkle Wellentäler) lassen durch",
        "- `add`: addiert Licht, gut für Funkeln oder Blitze über einem Grundlicht",
        "- `multiply`: färbt bzw. dunkelt die Ebenen darunter ab",
        "- `mask`: die Ebenen darunter bleiben nur dort sichtbar, wo diese Ebene hell ist",
        "",
        "## Modulation",
        "Jede Ebene (und der Effekt selbst für `brightness`/`speed`) kann Zahlen-Parameter an Quellen koppeln. "
        "Wert = Grundwert + `amount` × Quelle (0..1) × Wertebereich des Parameters, begrenzt auf den Bereich. "
        "Ein Parameter, der angehoben werden soll, braucht also einen niedrigen Grundwert "
        "(z. B. `opacity: 0` und `amount: 1` für einen Blitz).",
        "",
        _table(Modulation),
        "",
        "Quellen (`source`): die Frequenzbänder der Audio-Analyse über ihre ID, dazu feste Quellen.",
        "",
        "Frequenzbänder (in dieser Installation eingestellt):",
        *[f"- `{b.id}`: Pegel {b.name} ({_fmt_hz(b.lo_hz)}–{_fmt_hz(b.hi_hz)})" for b in bands],
        "",
        "Rollen (Pegel des lautesten zugeordneten Bands, ohne Band 0). Für Effekte, die auf eine Art Klang "
        "reagieren sollen, besser als ein einzelnes Band:",
        *[f"- `{r}`: {ROLE_NAMES[r]} ({', '.join(names[x] for x in getattr(audio, f'{r}_bands')) or 'kein Band'})"
          for r in ROLE_SOURCES],
        "",
        "Feste Quellen:",
        *[f"- `{k}`: {v}" for k, v in MOD_SOURCE_LABELS.items() if k not in ROLE_SOURCES],
        "",
        "Impulse (`beat`, `bar`, `drop`) springen auf 1 und klingen mit `release` ab. "
        "Pegel (Bänder und `volume`) liegen zwischen 0 und 1. "
        "`buildup` steigt während eines Build-ups von 0 auf 1. "
        "Pegel, LFO, Zufall und Fader werden mit `attack`/`release` geglättet.",
        "",
        "## Richtung wechseln (Lauflichter und Formeln)",
        f"Die Generatoren {', '.join(f'`{g}`' for g, m in LAYER_TYPES.items() if issubclass(m, FlipFields))} "
        "können auf Schläge die Laufrichtung umdrehen und beim nächsten Schlag wieder zurück. "
        "Die Position springt dabei nicht, der Schweif läuft mit um. Mit Takt-Sync bleibt das Tempo im Takt. "
        "Beispiel: `\"flip_on\": \"kick_hit\", \"flip_chance\": 0.5, \"flip_min\": 2` dreht bei etwa jeder zweiten Kick, "
        "frühestens 2 Beats nach dem letzten Wechsel. Mit einem Band (z. B. `bass`) zählt jedes Überschreiten von `flip_level`.",
        "",
        _table(FlipFields),
    ]
    for gid, model in LAYER_TYPES.items():
        parts += [
            "",
            f"## Generator `{gid}`: {GENERATOR_LABELS[gid]}",
            (model.__doc__ or "").strip(),
            "",
            _table(model, skip=tuple(BASE_FIELDS) + FLIP_FIELDS + ("generator",)),
        ]
        if issubclass(model, FlipFields):
            parts += ["", "Dazu die Felder unter „Richtung wechseln“ (`flip_on` …)."]
        if gid == "formula":
            parts += ["", "Formeln (Python-Schreibweise, nur Mathe):", formula.reference(), "",
                      "Ideen: `x + t` (Verlauf wandert), `wave(x * 4 - t)` (Wellen), `step(x, bass)` (Pegelbalken vom Anfang), "
                      "`kick * (1 - x)` (Schlag läuft aus), `noise(x * 6, t) ** 2` (Glimmen), "
                      "`step(1 - a * 0.2, rnd) * kick` (zufällige Pixel blitzen auf dem Schlag), "
                      "`tri(x * 2 + dev)` (jedes Gerät etwas anders)."]
    return "\n".join(parts) + "\n"


def schema_document(examples: list[tuple[str, dict]]) -> str:
    """Inhalt von docs/effekt-schema.md."""
    ex = "\n\n".join(f"### {name}\n\n```json\n{json.dumps(e, ensure_ascii=False, indent=2)}\n```"
                     for name, e in examples)
    return (
        "# Effekt-Format\n\n"
        "*Automatisch erzeugt aus dem Datenmodell: `python -m lichtsteuerung schema-doc > docs/effekt-schema.md`. "
        "Nicht von Hand bearbeiten.*\n\n"
        "Effekte liegen als JSON im Datenordner unter `effects/<id>.json`. Das maschinenlesbare "
        "JSON-Schema liefert der Server unter `/api/effects/schema`.\n\n"
        + reference_markdown()
        + "\n## Beispiele\n\n" + ex + "\n"
    )
