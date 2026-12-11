"""Effekte prüfen, auch tolerant für KI-Antworten.

Strikt: jede Abweichung ist ein Fehler (für Dateien im Datenordner).
Tolerant: Kleinigkeiten werden korrigiert und als Warnung gemeldet, z. B. Werte
außerhalb des Bereichs (auf die Grenze gesetzt), unbekannte Felder (entfernt),
Farben ohne '#'. Nur was sich nicht sinnvoll reparieren lässt, ist ein Fehler.
"""

from __future__ import annotations

import copy
import json
import re
from typing import Any

from pydantic import ValidationError

from .model import LAYER_TYPES, Effect

MAX_FIX_ROUNDS = 20


class EffectError(ValueError):
    def __init__(self, errors: list[str]):
        super().__init__("; ".join(errors))
        self.errors = errors


def extract_json(text: str) -> Any:
    """JSON aus einer KI-Antwort holen: ```json-Block oder erstes {...} im Text."""
    text = text.strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    m = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if m:
        try:
            return json.loads(m.group(1))
        except json.JSONDecodeError as e:
            raise EffectError([f"JSON im Codeblock ungültig (Zeile {e.lineno}): {e.msg}"]) from e
    start = text.find("{")
    if start >= 0:
        depth, in_str, esc = 0, False, False
        for i in range(start, len(text)):
            c = text[i]
            if in_str:
                esc = (c == "\\") and not esc
                if c == '"' and not esc:
                    in_str = False
                continue
            if c == '"':
                in_str = True
            elif c == "{":
                depth += 1
            elif c == "}":
                depth -= 1
                if depth == 0:
                    try:
                        return json.loads(text[start:i + 1])
                    except json.JSONDecodeError as e:
                        raise EffectError([f"JSON ungültig (Zeile {e.lineno}): {e.msg}"]) from e
    raise EffectError(["Kein JSON-Objekt im Text gefunden"])


def _path(loc: tuple) -> str:
    out = ""
    for p in loc:
        if isinstance(p, int):
            out += f"[{p}]"
        elif p in LAYER_TYPES:
            continue  # Tag der Ebenen-Union, steht nicht im JSON
        else:
            out += f".{p}" if out else str(p)
    return out or "(Effekt)"


def _walk(data: Any, loc: tuple) -> tuple[Any, Any] | None:
    """Liefert (Elternobjekt, Schlüssel) für eine Fehlerposition, Union-Tags werden übersprungen."""
    parts = [p for p in loc]
    cur = data
    parent, key = None, None
    for p in parts:
        if isinstance(cur, dict) and p not in cur and p in LAYER_TYPES and cur.get("generator") == p:
            continue
        if isinstance(cur, dict) and p in cur:
            parent, key, cur = cur, p, cur[p]
        elif isinstance(cur, list) and isinstance(p, int) and 0 <= p < len(cur):
            parent, key, cur = cur, p, cur[p]
        else:
            return (cur, p) if isinstance(cur, dict) else None
    return parent, key


def _fix_color(v: Any) -> str | None:
    if not isinstance(v, str):
        return None
    s = v.strip().lstrip("#")
    if re.fullmatch(r"[0-9a-fA-F]{3}", s):
        s = "".join(c * 2 for c in s)
    return "#" + s.lower() if re.fullmatch(r"[0-9a-fA-F]{6}", s) else None


def validate_effect(data: Any, lenient: bool = False) -> tuple[Effect, list[str]]:
    if not isinstance(data, dict):
        raise EffectError(["Ein Effekt muss ein JSON-Objekt sein"])
    if not lenient:
        try:
            return Effect.model_validate(data), []
        except ValidationError as e:
            raise EffectError([f"{_path(err['loc'])}: {err['msg'].removeprefix('Value error, ')}" for err in e.errors()]) from e

    data = copy.deepcopy(data)
    warnings: list[str] = []
    for _ in range(MAX_FIX_ROUNDS):
        try:
            return Effect.model_validate(data), warnings
        except ValidationError as e:
            hard: list[str] = []
            fixed = False
            for err in e.errors():
                loc, typ, ctx = err["loc"], err["type"], err.get("ctx") or {}
                path = _path(loc)
                target = _walk(data, loc)
                if target is None:
                    hard.append(f"{path}: {err['msg'].removeprefix('Value error, ')}")
                    continue
                parent, key = target
                if typ in ("greater_than_equal", "greater_than", "less_than_equal", "less_than"):
                    bound = next(ctx[k] for k in ("ge", "gt", "le", "lt") if k in ctx)
                    warnings.append(f"{path}: {parent[key]} außerhalb des Bereichs, auf {bound} gesetzt")
                    parent[key] = bound
                    fixed = True
                elif typ == "extra_forbidden":
                    warnings.append(f"{path}: unbekanntes Feld entfernt")
                    del parent[key]
                    fixed = True
                elif typ == "string_pattern_mismatch" and (c := _fix_color(parent[key])):
                    warnings.append(f"{path}: Farbe {parent[key]!r} → {c}")
                    parent[key] = c
                    fixed = True
                elif typ == "too_long" and isinstance(parent[key], list):
                    limit = ctx.get("max_length", len(parent[key]))
                    warnings.append(f"{path}: auf {limit} Einträge gekürzt")
                    parent[key] = parent[key][:limit]
                    fixed = True
                elif typ == "string_too_long" and isinstance(parent[key], str):
                    parent[key] = parent[key][: ctx.get("max_length", 60)]
                    warnings.append(f"{path}: Text gekürzt")
                    fixed = True
                elif typ == "missing" and loc == ("name",):
                    data["name"] = "Neuer Effekt"
                    warnings.append("name fehlte, „Neuer Effekt“ gesetzt")
                    fixed = True
                elif typ == "union_tag_invalid":
                    hard.append(f"{path}: unbekannter Generator {ctx.get('tag')!r}, "
                                f"erlaubt: {', '.join(LAYER_TYPES)}")
                elif typ == "union_tag_not_found":
                    hard.append(f"{path}: Feld 'generator' fehlt ({', '.join(LAYER_TYPES)})")
                else:
                    hard.append(f"{path}: {err['msg'].removeprefix('Value error, ')}")
            if hard:
                raise EffectError(hard) from e
            if not fixed:
                raise EffectError([f"{_path(x['loc'])}: {x['msg'].removeprefix('Value error, ')}" for x in e.errors()]) from e
    raise EffectError(["Effekt ließ sich nicht reparieren"])
