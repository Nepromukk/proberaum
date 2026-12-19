"""Mehrere Dateien auf einmal einlesen: Effekte, Playlists, Szenen und Band-Profile.

Angenommen werden JSON-Dateien (ein Eintrag, eine Liste von Einträgen oder eine Sammlung wie
{"effects": [...], "playlists": [...]}), Text mit JSON darin (z. B. eine KI-Antwort) und ZIP-Archive
mit solchen Dateien. Die Art erkennt das Programm am Inhalt, nicht am Dateinamen.

Zwei Schritte mit denselben Dateien: check() liest alles und meldet je Eintrag Art, Name, Hinweise und
ob es den Namen schon gibt. apply() speichert. Bei gleichem Namen gilt die Wahl je Eintrag:
"copy" (Standard, Name bekommt eine Nummer), "replace" (vorhandenen Eintrag ersetzen) oder "skip".
Playlists und Szenen, die Effekte aus demselben Import nennen, zeigen danach auf deren neue IDs.
Effekte aus dem Export (exporter.py) bringen ihre Presets unter "presets" mit, die kommen mit.
"""

from __future__ import annotations

import io
import json
import re
import zipfile
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import PurePosixPath
from typing import Any

from pydantic import ValidationError

from .bandprofiles import FORMAT as PROFILE_FORMAT
from .effects.presets import Preset, PresetError
from .effects.presets import apply as apply_preset
from .effects.validate import EffectError, extract_json
from .library import KEY_RE
from .naming import slugify
from .playlists import parse as parse_playlist
from .scenes import Scene

KINDS = {"effect": "Effekt", "scene": "Szene", "playlist": "Playlist", "profile": "Band-Profil"}
SUFFIXES = (".json", ".txt", ".md")
PLAYLIST_KEYS = ("loop", "genre", "detection", "structure", "origin", "song")
BUNDLE_KEYS = ("effects", "scenes", "playlists", "playlist", "profiles", "band_profiles")
MAX_FILES = 300
MAX_ITEMS = 300
MAX_BYTES = 20 * 1024 * 1024   # alle Dateien zusammen, entpackt
NAME_MAX = {"effect": 60, "scene": 60, "playlist": 60, "profile": 40}


@dataclass
class Item:
    n: int
    kind: str | None          # None = nicht erkannt oder unlesbar (dann steht error)
    data: Any
    file: str
    key: str | None = None    # ID, unter der Playlists/Szenen aus demselben Import diesen Effekt nennen
    name: str = ""
    warnings: list[str] = field(default_factory=list)
    error: str | None = None
    conflict: str | None = None   # ID des vorhandenen Eintrags mit gleichem Namen
    presets: dict[str, Preset] = field(default_factory=dict)   # nur Effekte: Presets aus dem Export


def _norm(name: str) -> str:
    return " ".join(str(name).split()).casefold()


def _key(value: Any) -> str | None:
    if not isinstance(value, str) or not value.strip():
        return None
    k = value.strip().lower()
    return k if KEY_RE.fullmatch(k) else (slugify(k) or None)


# ---------- Dateien lesen und Einträge erkennen ----------

def _kind(data: dict) -> str | None:
    if isinstance(data.get("layers"), list):
        return "effect"
    if data.get("format") == PROFILE_FORMAT or isinstance(data.get("audio"), dict):
        return "profile"
    if isinstance(data.get("entries"), list):
        if any(k in data for k in PLAYLIST_KEYS) or any(
                isinstance(e, dict) and any(k in e for k in ("transition", "cues", "variants")) for e in data["entries"]):
            return "playlist"
        if any(k in data for k in ("fade_s", "faders", "pads")):
            return "scene"
        try:   # nicht eindeutig: was sich als Szene lesen lässt, ist eine
            Scene.model_validate(data)
            return "scene"
        except ValueError:
            return "playlist"
    if isinstance(data.get("bands"), list):   # nacktes audio-Objekt aus settings.json
        return "profile"
    return None


def _classify(data: Any, file: str, stem: str | None, out: list[Item], depth: int = 0) -> None:
    def fail(msg: str) -> None:
        out.append(Item(len(out), None, None, file, error=msg))

    if len(out) >= MAX_ITEMS:
        return
    if depth > 4:
        return fail("Zu tief verschachtelt")
    if isinstance(data, list):
        for x in data:
            _classify(x, file, None, out, depth + 1)
        return
    if not isinstance(data, dict):
        return fail("Weder Effekt noch Playlist, Szene oder Band-Profil")
    if isinstance(data.get("effect"), dict) and "layers" not in data:   # {"key": …, "effect": {…}} aus KI-Antworten
        return _classify(data["effect"], file, _key(data.get("key")) or stem, out, depth + 1)
    kind = _kind(data)
    if kind is None:
        found = [k for k in BUNDLE_KEYS if isinstance(data.get(k), (list, dict))]
        if not found:
            return fail("Weder Effekt noch Playlist, Szene oder Band-Profil")
        for k in found:
            v = data[k]
            _classify(v if isinstance(v, list) else [v], file, None, out, depth + 1)
        return
    key = _key(data.get("id")) or stem
    if kind == "effect" and not key:
        key = _key(data.get("name"))
    out.append(Item(len(out), kind, data, file, key=key, name=" ".join(str(data.get("name") or "").split())))


def _parse_text(raw: bytes) -> Any:
    text = raw.decode("utf-8-sig", errors="replace")
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return extract_json(text)   # Text mit JSON darin, z. B. eine KI-Antwort


def read_files(files: list[tuple[str, bytes]]) -> list[Item]:
    """Dateien (Name, Inhalt) auspacken und erkennen. Unlesbares kommt als Eintrag mit error zurück."""
    items: list[Item] = []
    total = 0

    def one(name: str, raw: bytes) -> None:
        nonlocal total
        total += len(raw)
        if total > MAX_BYTES:
            items.append(Item(len(items), None, None, name, error="Zu groß, Import abgebrochen"))
            return
        try:
            data = _parse_text(raw)
        except EffectError:
            items.append(Item(len(items), None, None, name, error="Kein lesbares JSON gefunden"))
            return
        stem = _key(PurePosixPath(name).stem) if isinstance(data, dict) else None
        _classify(data, name, stem, items)

    for name, raw in files[:MAX_FILES]:
        name = PurePosixPath(name.replace("\\", "/")).name or "Datei"
        if name.lower().endswith(".zip") or raw[:4] == b"PK\x03\x04":
            try:
                zf = zipfile.ZipFile(io.BytesIO(raw))
                members = [i for i in zf.infolist()[:MAX_FILES]
                           if not i.is_dir() and "__MACOSX" not in PurePosixPath(i.filename).parts
                           and not PurePosixPath(i.filename).name.startswith(".")
                           and i.filename.lower().endswith(SUFFIXES)]
                if not members:
                    items.append(Item(len(items), None, None, name, error="Im ZIP sind keine JSON-Dateien"))
                for info in members:
                    if total + info.file_size > MAX_BYTES:
                        items.append(Item(len(items), None, None, name, error="Zu groß, Import abgebrochen"))
                        break
                    one(f"{name}/{info.filename}", zf.read(info))
            except (zipfile.BadZipFile, OSError, RuntimeError):
                items.append(Item(len(items), None, None, name, error="ZIP lässt sich nicht öffnen"))
        else:
            one(name, raw)
    for i, it in enumerate(items):
        it.n = i
    return items


# ---------- Prüfen gegen das, was schon da ist ----------

def _existing(core: Any) -> dict[str, dict[str, str]]:
    """Je Art: normierter Name → ID der vorhandenen Einträge."""
    out = {kind: {_norm(getattr(m, "name", k)): k for k, m in lib.items().items()}
           for kind, lib in (("effect", core.effects), ("scene", core.scenes), ("playlist", core.playlists))}
    out["profile"] = {_norm(p["name"]): p["id"] for p in core.band_profiles.list() if not p.get("builtin")}
    return out


def _effect_refs(kind: str, data: dict) -> set[str]:
    if kind == "scene":
        used = [*(data.get("entries") or []), *[p for p in (data.get("pads") or []) if p]]
        return {e["effect"] for e in used if isinstance(e, dict) and isinstance(e.get("effect"), str)}
    out: set[str] = set()

    def walk(obj: Any) -> None:
        if isinstance(obj, dict):
            if isinstance(obj.get("effect"), str):
                out.add(obj["effect"])
            for v in obj.get("variants") or []:
                walk(v)
            for c in (obj.get("cues") or {}).values():
                walk(c)
    for e in data.get("entries") or []:
        walk(e)
    return out


def _read_presets(raw: Any, effect: Any) -> tuple[dict[str, Preset], list[str]]:
    """Presets aus einer exportierten Effekt-Datei: {"<ID>": {"name", "changes"}}. Was nicht (mehr) zum
    Effekt passt, fällt mit Hinweis weg, der Effekt kommt trotzdem."""
    if raw is None:
        return {}, []
    if isinstance(raw, list):   # auch als Liste [{"id"?, "name", "changes"}]
        raw = {str(p.get("id") or p.get("name") or ""): p for p in raw if isinstance(p, dict)}
    if not isinstance(raw, dict):
        return {}, ["presets: unlesbar, ohne Presets übernommen"]
    out: dict[str, Preset] = {}
    notes: list[str] = []
    for pid, data in raw.items():
        label = data.get("name") if isinstance(data, dict) and data.get("name") else pid
        try:
            preset = Preset.model_validate(data)
        except ValidationError:
            notes.append(f"Preset „{label}“ ist unlesbar und fehlt")
            continue
        try:
            apply_preset(effect, preset.changes)
        except PresetError as e:
            notes.append(f"Preset „{label}“ passt nicht zum Effekt und fehlt ({e})")
            continue
        key = _key(pid) or slugify(preset.name) or "preset"
        base, i = key, 2
        while key in out:
            key, i = f"{base}-{i}", i + 1
        out[key] = preset
    return out, notes


def _remap(kind: str, data: dict, mapping: dict[str, str]) -> dict:
    """Effekt-Verweise einer Playlist oder Szene auf die IDs umschreiben, unter denen der Import sie gespeichert hat."""
    def fx(obj: Any) -> Any:
        if not isinstance(obj, dict):
            return obj
        out = {**obj}
        if isinstance(obj.get("effect"), str):
            out["effect"] = mapping.get(obj["effect"], obj["effect"])
        if isinstance(obj.get("variants"), list):
            out["variants"] = [fx(v) for v in obj["variants"]]
        if isinstance(obj.get("cues"), dict):
            out["cues"] = {s: fx(c) for s, c in obj["cues"].items()}
        return out
    data = {**data, "entries": [fx(e) for e in data.get("entries") or []]}
    if kind == "scene" and isinstance(data.get("pads"), list):
        data["pads"] = [fx(p) for p in data["pads"]]
    return data


def _validate(core: Any, items: list[Item]) -> None:
    """Jeden Eintrag prüfen (ohne zu speichern), Namen und Namensgleichheit ermitteln."""
    existing = _existing(core)
    batch_keys = set()
    seen: dict[str, set[str]] = {k: set() for k in KINDS}
    for it in sorted(items, key=lambda x: list(KINDS).index(x.kind) if x.kind else 9):
        if it.kind is None:
            continue
        try:
            if it.kind == "effect":
                data = dict(it.data)
                raw_presets = data.pop("presets", None)
                effect, warnings = core.parse_effect(data, lenient=True)
                it.data = effect.model_dump(mode="json")
                it.name = effect.name
                it.presets, notes = _read_presets(raw_presets, effect)
                it.warnings += warnings + core.unknown_sources(effect) + notes
                if it.key:
                    batch_keys.add(it.key)
            elif it.kind == "profile":
                it.name, _, _, notes = core.band_profiles.read_import(it.data, core.settings.audio)
                it.warnings += notes
            else:
                if it.kind == "scene":
                    it.name = core._parse_scene(it.data).name
                else:
                    it.name = parse_playlist(it.data).name
                missing = sorted(r for r in _effect_refs(it.kind, it.data)
                                 if r not in batch_keys and not core.effects.exists(r))
                if missing:
                    raise ValueError(f"Effekt {', '.join(f'„{m}“' for m in missing)} fehlt "
                                     "(weder im Import noch in der Bibliothek)")
        except Exception as e:   # ConfigError, ValueError: Klartext für die Übersicht
            it.error = str(e) or "Ungültig"
            continue
        n = _norm(it.name)
        it.conflict = existing[it.kind].get(n)
        if n in seen[it.kind]:
            it.warnings.append("Gleicher Name wie ein anderer Eintrag im Import, bekommt eine Nummer")
        seen[it.kind].add(n)


def _public(it: Item) -> dict[str, Any]:
    return {"n": it.n, "kind": it.kind, "kind_label": KINDS.get(it.kind or "", "Datei"), "name": it.name,
            "file": it.file, "warnings": it.warnings, "error": it.error, "conflict": it.conflict,
            "presets": len(it.presets)}


def check(core: Any, files: list[tuple[str, bytes]]) -> dict[str, Any]:
    items = read_files(files)
    _validate(core, items)
    return {"items": [_public(it) for it in items]}


# ---------- Speichern ----------

def _unique(name: str, taken: set[str], limit: int) -> str:
    if _norm(name) not in taken:
        return name
    base = re.sub(r"\s+\d+$", "", name) or name
    i = 2
    while True:
        cand = f"{base[:limit - len(str(i)) - 1]} {i}"
        if _norm(cand) not in taken:
            return cand
        i += 1


def apply(core: Any, files: list[tuple[str, bytes]], choices: dict[str, str]) -> dict[str, Any]:
    """Speichern. choices: Nummer des Eintrags → "copy" | "replace" | "skip" (nur bei gleichem Namen)."""
    items = read_files(files)
    _validate(core, items)
    taken = {kind: set(names) for kind, names in _existing(core).items()}
    mapping: dict[str, str] = {}
    new_effects: list[str] = []
    results: list[dict[str, Any]] = []
    for kind in KINDS:
        for it in (x for x in items if x.kind == kind):
            res = {**_public(it), "status": "failed", "id": None, "saved_name": it.name}
            results.append(res)
            if it.error:
                continue
            choice = str(choices.get(str(it.n), "copy")) if it.conflict else "copy"
            if choice == "skip":
                if kind == "effect" and it.key:
                    mapping[it.key] = it.conflict
                res.update(status="skipped", id=it.conflict)
                continue
            target = it.conflict if choice == "replace" else None
            name = it.name if target else _unique(it.name, taken[kind], NAME_MAX[kind])
            try:
                if kind == "effect":
                    key, _ = core.save_effect({**it.data, "name": name}, target)
                    if it.presets:
                        core.import_presets(key, it.presets)
                    if it.key:
                        mapping[it.key] = key
                    if not target:
                        new_effects.append(key)
                elif kind == "profile":
                    key, notes = core.band_profiles.import_data({**it.data, "name": name}, core.settings.audio,
                                                                replace=target)
                elif kind == "scene":
                    key, _ = core.save_scene({**_remap(kind, it.data, mapping), "name": name}, target)
                else:
                    key, _ = core.save_playlist({**_remap(kind, it.data, mapping), "name": name}, target)
            except Exception as e:   # z. B. Preset oder Band fehlt: dieser Eintrag fehlt, der Rest geht weiter
                res["error"] = str(e) or "Speichern ging nicht"
                continue
            taken[kind].add(_norm(name))
            res.update(status="replaced" if target else "new", id=key, saved_name=name)
    folder = None
    if len(new_effects) >= 2:   # mehrere neue Effekte zusammen in einen Ordner, damit man sie wiederfindet
        folder = f"Import {datetime.now():%d.%m. %H:%M}"
        core._file_new_effects(folder, new_effects)
        core._notify("effects")
    results += [{**_public(it), "status": "failed", "id": None, "saved_name": ""} for it in items if it.kind is None]
    return {"results": results, "folder": folder}
