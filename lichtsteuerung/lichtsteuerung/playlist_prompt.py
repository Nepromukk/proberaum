"""KI-Playlist-Generator per Copy & Paste, wie beim Effekt-Prompt.

Der Prompt enthält alles, was eine beliebige KI braucht: das Playlist-Format, die Abschnitte der
Musik, die Effekte der Bibliothek, die Bänder (für Übergänge und neue Effekte), Geräte und Gruppen
und den Wunsch. Die Antwort ist ein JSON-Objekt:

    {"playlist": {...}, "effects": [{"key": "neu-1", "effect": {...}}, ...]}

Einträge und Regeln verweisen auf Effekte der Bibliothek (ID) oder auf neue Effekte aus "effects"
(über "key"). Die Antwort wird tolerant geprüft und erst als Vorschau gezeigt. Gespeichert wird
nichts, bevor der Mensch auf „Übernehmen“ tippt.
"""

from __future__ import annotations

import json
import re
from typing import Any

from .effects.docs import reference_markdown
from .effects.model import Effect, compact
from .effects.validate import EffectError, extract_json, validate_effect
from .models import Device, Settings
from .playlists import (ADVANCE_LABELS, GENRES, MAX_ENTRIES, MAX_SEGMENTS, MAX_VARIANTS, SECTION_LABELS, SEGMENT_KINDS, Playlist,
                        Segment, parse)

MAX_NEW_EFFECTS = 12
KEY_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,30}$")

EXAMPLE = {
    "playlist": {
        "name": "Dungeon-Abend",
        "description": "Düster anfangen, zum Drop hart werden",
        "entries": [
            {"name": "Warm-up", "effect": "glut", "transition": {"fade": 8, "unit": "beats"},
             "cues": {"breakdown": {"action": "layer", "effect": "nebel", "blend": "add",
                                    "transition": {"fade": 1, "unit": "bars"}},
                      "drop": {"action": "switch", "effect": "neu-blitzfeuer", "transition": {"fade": 0, "unit": "beats"}}},
             "advance": "bars", "advance_bars": 64},
            {"name": "Peak", "effect": "fackelfeuer",
             "transition": {"fade": 4, "unit": "bars", "drive": "bass", "wait_band": "high", "wait_level": 0.6, "wait_max_bars": 4},
             "cues": {"drop": {"action": "layer", "effect": "drop-strobo", "blend": "add",
                               "variants": [{"effect": "neu-blitzfeuer"}], "pick": "random"}},
             "advance": "drop"},
        ],
    },
    "effects": [
        {"key": "neu-blitzfeuer", "effect": {"name": "Blitzfeuer", "tags": ["Drop"],
                                             "layers": [{"generator": "fire", "colors": ["#000000", "#ff2a00", "#ffd060"], "sparking": 0.8}]}},
    ],
}


def _format_doc() -> str:
    sec = ", ".join(f"`{k}` ({v})" for k, v in SECTION_LABELS.items())
    adv = ", ".join(f"`{k}` ({v})" for k, v in ADVANCE_LABELS.items())
    genres = ", ".join(f"`{k}` ({v[0]})" for k, v in GENRES.items() if k)
    kinds = ", ".join(f"`{k}` = {label}" + ("" if sec == "normal" else f", Regel {SECTION_LABELS[sec]}")
                      for k, (label, sec) in SEGMENT_KINDS.items())
    return f"""Antwort: genau ein JSON-Objekt in einem ```json-Codeblock mit zwei Feldern:

- `playlist`: die Playlist
  - `name` (Pflicht, höchstens 60 Zeichen), `description` (optional), `color` (#rrggbb, optional), `loop` (true = nach dem letzten Eintrag von vorn)
  - `genre`: {genres} oder `""` (ohne Genre). Die Liste im Programm ist nach Genre, Ersteller (selbst/KI, setzt das Programm), Art (für einen Song, nach Takten, automatische Erkennung) und Tags sortierbar
  - `tags`: bis 12 kurze Schlagwörter zum Sortieren und Filtern (je höchstens 24 Zeichen), z. B. Stimmung, Anlass, Raum
  - `detection`: `auto` = Breakdown, Build-up und Drop erkennt die Audio-Analyse (Standard), `bars` = nach Takten laut `structure`
  - `structure`: Song-Aufbau, gilt für jeden Eintrag ab dessen Start (höchstens {MAX_SEGMENTS} Teile). Jeder Teil: `kind` ({kinds}), `bars` (1–256), `on` (false = überspringen). Weglassen = typischer Aufbau des Genres
  - `entries`: 1 bis {MAX_ENTRIES} Einträge, die nacheinander laufen. Jeder Eintrag:
    - `name`: Track oder Notiz (optional, höchstens 60 Zeichen)
    - `effect`: Grund-Effekt. ID eines Effekts aus der Bibliothek unten ODER `key` eines neuen Effekts aus `effects`
    - `preset`: optional, nur IDs, die unten beim Effekt stehen
    - `target`: `"*"` = alle Geräte (Standard), `"group:<name>"` oder eine Geräte-ID
    - `transition`: Übergang beim Start des Eintrags (siehe unten)
    - `cues`: Regeln pro Abschnitt der Musik, Schlüssel {sec}. Jede Regel:
      - `action`: `switch` = auf einen anderen Effekt wechseln, `layer` = dessen Ebenen über den Grund-Effekt legen (zusammen höchstens 8 Ebenen)
      - `effect`, `preset` wie oben, `blend` (nur bei layer): `add` (Licht addieren, Standard), `normal`, `multiply`, `mask`
      - `transition`: Übergang hinein und wieder heraus. Bei Drops meist `{{"fade": 0}}` (harter Schnitt)
      Endet der Abschnitt, läuft automatisch wieder der Grund-Effekt.
    - `variants` (optional, bei Eintrag und Regel): bis {MAX_VARIANTS - 1} weitere `{{"effect", "preset"}}` für dieselbe Stelle. Bei jedem Durchlauf (Eintrag beginnt neu, z. B. mit `loop`, oder der Abschnitt kommt wieder, z. B. jeder Drop) läuft ein anderer. `pick`: `order` = der Reihe nach (Standard), `random` = Zufall, nie zweimal hintereinander derselbe. Gut für Abwechslung bei vielen Drops oder langen Sets
    - `advance`: wann es automatisch weitergeht: {adv}. Per Knopf geht es immer.
    - `advance_bars`: nur bei `bars`, 1–512 Takte (ein Takt = 4 Beats). `song` = nach der Länge von `structure`
- `effects`: neue Effekte, die es noch nicht gibt (höchstens {MAX_NEW_EFFECTS}, leer lassen, wenn die Bibliothek reicht).
  Jeder: `key` (klein, z. B. `neu-1`, nur a–z, 0–9, - und _) und `effect` (Effekt-JSON im Format unten).

Übergang (`transition`):
- `fade`: Länge 0–64, `unit`: `s`, `beats` oder `bars`
- `drive` (optional): Band, Rolle oder `volume`, dessen Pegel das Tempo der Überblendung treibt (still sehr langsam, voll doppelt so schnell)
- `wait_band` (optional): der Übergang startet erst, wenn dieses Band den Pegel `wait_level` (0–1) erreicht, spätestens nach `wait_max_bars` Takten

Abschnitte erkennt die Audio-Analyse live: Breakdown (Bass fällt weg), Build-up (Spannung steigt in einer ruhigen Stelle), Drop (Bass kommt nach einer ruhigen Stelle zurück, gilt einige Takte). Die KI arbeitet nur jetzt beim Erstellen. Live schaltet das Programm selbst nach diesen Regeln.
"""


SONG_MAX = 40000


def build_prompt(wish: str, library: list[dict[str, Any]], presets: dict[str, list[dict[str, str]]],
                 devices: list[Device], groups: list[str], settings: Settings, examples: list[Effect],
                 left_out: int = 0, song: str = "") -> str:
    """left_out: so viele Effekte der Bibliothek hat der Nutzer bewusst nicht mitgeschickt.
    song: Song-Log (Pegel pro Takt) eines analysierten Songs: dann eine Playlist genau für diesen Song."""
    lib = []
    for e in library:
        extra = []
        if e.get("tags"):
            extra.append("Schlagwörter: " + ", ".join(e["tags"]))
        if e.get("audio"):
            extra.append("reagiert auf Musik")
        if presets.get(e["id"]):
            extra.append("Presets: " + ", ".join(f"`{p['id']}` ({p['name']})" for p in presets[e["id"]]))
        desc = f" – {e['description']}" if e.get("description") else ""
        lib.append(f"- `{e['id']}`: {e['name']}{desc}{' (' + '; '.join(extra) + ')' if extra else ''}")
    dev = [f"- `{d.id}`: {d.pixel_count} Pixel, Gruppen: {', '.join(d.groups) or '–'}" for d in devices]
    ex = "\n\n".join(json.dumps(compact(e), ensure_ascii=False, indent=2) for e in examples)
    parts = [
        "Du stellst eine Licht-Playlist für eine LED-Lichtsteuerung zusammen (WLED-Geräte: LED-Röhren, Fackeln, "
        "Pflanzen mit Lichterketten). Die Stimmung im Raum ist eher düster (Dungeon). Gespielt wird elektronische "
        "Musik mit Breakdowns, Build-ups und Drops. Lieber gezielte Akzente als Dauergeflacker.",
        "",
        "# Playlist-Format",
        "",
        _format_doc(),
        "# Beispiel-Antwort",
        "",
        "```json",
        json.dumps(EXAMPLE, ensure_ascii=False, indent=2),
        "```",
        "",
        "# Effekte in der Bibliothek",
        "",
        *([f"Ausgewählt: {len(lib)} von {len(lib) + left_out} Effekten. Nimm für die Einträge nur diese oder schlage "
           "neue vor (`effects`), keine anderen aus der Bibliothek.", ""] if left_out else []),
        *(lib or ["(keine ausgewählt: bitte nur neue Effekte vorschlagen)" if left_out else "(noch keine)"]),
        "",
        "# Geräte und Gruppen",
        "",
        *(dev or ["(keine Geräte)"]),
        f"Gruppen: {', '.join(groups) or '–'}",
        "",
        "# Format für neue Effekte (nur für `effects`)",
        "",
        reference_markdown(settings.audio),
        "# Beispiel-Effekte",
        "",
        ex,
        "",
        "# Wunsch",
        "",
        wish.strip() or "(bitte hier beschreiben: Musikrichtung, Stimmung, Anzahl Einträge, was bei Drops passieren soll)",
    ]
    if song.strip():
        parts += [
            "",
            "# Song-Log (Playlist für genau diesen Song)",
            "",
            "Baue die Playlist für diesen Song. Setze `detection` auf `bars` und `structure` passend zum Log "
            "(Teile mit Takten in der Reihenfolge des Songs, Takt 1 = erste Zeile). Nutze die Pegel: laute Bänder "
            "im Drop für Akzente und Übergänge (`drive`, `wait_band`), ruhige Stellen für sanfte Effekte. "
            "Die Band-ID steht in Klammern hinter dem Namen, nur sie gilt in `drive`/`wait_band`. Die Pegel sind "
            "dieselben Werte wie live: Schwellen für `wait_level` liest du aus „Typische Pegel je Abschnitt“ ab "
            "(Log-Wert geteilt durch 100, z. B. knapp unter dem Ø des Bands im Drop, aber über dem im Breakdown). "
            "Meist reicht ein Eintrag mit Regeln für Breakdown, Build-up und Drop; mehrere Einträge nur, wenn sich "
            "der Song deutlich ändert (dann `advance: bars` mit passender Taktzahl).",
            "",
            "```",
            song.strip()[:SONG_MAX],
            "```",
        ]
    return "\n".join(parts) + "\n"


def read_answer(text: str, known_effects: set[str], known_presets: dict[str, set[str]],
                known_sources: set[str]) -> dict[str, Any]:
    """KI-Antwort prüfen. Liefert {"playlist": dict, "effects": [{key, effect}], "warnings": [...]}.
    Wirft ValueError mit Klartext, wenn nichts Brauchbares drin ist. Speichert nichts."""
    try:
        data = extract_json(text)
    except EffectError as e:
        raise ValueError("; ".join(e.errors)) from None
    if isinstance(data, dict) and "playlist" not in data and "entries" in data:
        data = {"playlist": data, "effects": []}     # nur die Playlist geschickt
    if not isinstance(data, dict) or not isinstance(data.get("playlist"), dict):
        raise ValueError("In der Antwort fehlt „playlist“")
    warnings: list[str] = []

    # Neue Effekte
    new: list[dict[str, Any]] = []
    keys: set[str] = set()
    raw_fx = data.get("effects") or []
    if not isinstance(raw_fx, list):
        raise ValueError("„effects“ muss eine Liste sein")
    if len(raw_fx) > MAX_NEW_EFFECTS:
        warnings.append(f"Nur die ersten {MAX_NEW_EFFECTS} neuen Effekte übernommen")
    for i, item in enumerate(raw_fx[:MAX_NEW_EFFECTS]):
        if not isinstance(item, dict) or not isinstance(item.get("effect"), dict):
            warnings.append(f"Neuer Effekt {i + 1}: kein Effekt-Objekt, ausgelassen")
            continue
        key = str(item.get("key") or f"neu-{i + 1}").strip().lower()
        if not KEY_RE.match(key) or key in keys:
            key = f"neu-{i + 1}"
        try:
            eff, w = validate_effect(item["effect"], lenient=True)
        except EffectError as e:
            warnings.append(f"Neuer Effekt „{key}“ ausgelassen: {'; '.join(e.errors)}")
            continue
        warnings.extend(f"{eff.name}: {x}" for x in w)
        keys.add(key)
        new.append({"key": key, "effect": eff.model_dump(mode="json")})

    # Playlist: Verweise prüfen, Unbekanntes reparieren statt alles abzulehnen
    pl = dict(data["playlist"])
    pl["origin"] = "ai"
    pl.pop("song", None)    # setzt das Programm, wenn der Prompt ein Song-Log hatte
    if not isinstance(pl.get("tags", []), list):
        warnings.append("Tags sind keine Liste, weggelassen")
        pl.pop("tags")
    elif pl.get("tags"):
        pl["tags"] = [str(x).strip()[:24] for x in pl["tags"] if str(x).strip()][:12]
    if "genre" in pl and pl["genre"] not in GENRES:
        warnings.append(f"Genre „{pl.pop('genre')}“ gibt es nicht, ohne Genre")
    if "structure" in pl:
        try:
            segs = [Segment.model_validate(s) for s in pl["structure"]][:MAX_SEGMENTS]
            if not segs:
                raise ValueError("leer")
            pl["structure"] = [s.model_dump() for s in segs]
        except (TypeError, ValueError):
            warnings.append("Song-Aufbau passt nicht, Vorlage des Genres genommen")
            pl.pop("structure")
    if pl.get("detection") not in (None, "auto", "bars"):
        warnings.append(f"Erkennung „{pl.pop('detection')}“ gibt es nicht, automatisch")
    entries = pl.get("entries")
    if not isinstance(entries, list) or not entries:
        raise ValueError("Die Playlist hat keine Einträge")
    if len(entries) > MAX_ENTRIES:
        warnings.append(f"Nur die ersten {MAX_ENTRIES} Einträge übernommen")
    fixed = []
    usable = known_effects | keys

    def check_ref(obj: dict, where: str) -> bool:
        eff = obj.get("effect")
        if eff not in usable:
            warnings.append(f"{where}: Effekt „{eff}“ gibt es nicht, ausgelassen")
            return False
        if obj.get("preset") and obj["preset"] not in known_presets.get(eff, set()):
            warnings.append(f"{where}: Preset „{obj['preset']}“ gibt es nicht, ohne Preset")
            obj.pop("preset", None)
        return True

    def check_transition(obj: dict, where: str) -> None:
        t = obj.get("transition")
        if not isinstance(t, dict):
            return
        for k in ("drive", "wait_band"):
            if t.get(k) and t[k] not in known_sources:
                warnings.append(f"{where}: Band „{t[k]}“ gibt es nicht, weggelassen")
                t.pop(k)

    def check_variants(obj: dict, where: str) -> None:
        raw = obj.get("variants")
        if raw is None:
            return
        if not isinstance(raw, list):
            warnings.append(f"{where}: „variants“ ist keine Liste, weggelassen")
            obj.pop("variants")
            return
        good = []
        for j, v in enumerate(raw):
            if isinstance(v, dict) and len(good) < MAX_VARIANTS - 1 and check_ref(v := dict(v), f"{where}, Variante {j + 1}"):
                good.append({k: v[k] for k in ("effect", "preset") if v.get(k)})
        obj["variants"] = good
        if obj.get("pick") not in (None, "order", "random"):
            warnings.append(f"{where}: „pick“ muss order oder random sein, der Reihe nach")
            obj["pick"] = "order"

    for i, raw in enumerate(entries[:MAX_ENTRIES]):
        if not isinstance(raw, dict):
            warnings.append(f"Eintrag {i + 1}: kein Objekt, ausgelassen")
            continue
        e = dict(raw)
        where = f"Eintrag {i + 1}"
        if not check_ref(e, where):
            continue
        check_transition(e, where)
        check_variants(e, where)
        cues = e.get("cues") or {}
        if isinstance(cues, dict):
            good = {}
            for sec, cue in cues.items():
                if sec not in SECTION_LABELS or not isinstance(cue, dict):
                    warnings.append(f"{where}: Abschnitt „{sec}“ gibt es nicht, ausgelassen")
                    continue
                cue = dict(cue)
                if check_ref(cue, f"{where}, {SECTION_LABELS[sec]}"):
                    check_transition(cue, f"{where}, {SECTION_LABELS[sec]}")
                    check_variants(cue, f"{where}, {SECTION_LABELS[sec]}")
                    good[sec] = cue
            e["cues"] = good
        fixed.append(e)
    if not fixed:
        raise ValueError("Kein Eintrag verweist auf einen vorhandenen oder neuen Effekt")
    pl["entries"] = fixed
    pl.setdefault("name", "KI-Playlist")
    try:
        playlist: Playlist = parse(pl)
    except ValueError as e:
        raise ValueError(f"Playlist passt nicht: {e}") from None
    used = {r for r, _ in playlist.effect_refs()}
    unused = [n["key"] for n in new if n["key"] not in used]
    if unused:
        warnings.append(f"Neue Effekte ohne Verwendung, werden trotzdem angelegt: {', '.join(unused)}")
    return {"playlist": playlist.model_dump(mode="json", exclude_none=True), "effects": new, "warnings": warnings}
