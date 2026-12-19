"""Formeln für die Animation „Formel“: Farbe und Helligkeit pro Pixel als Rechenausdruck.

Erlaubt ist nur Mathe: Zahlen, Variablen, + - * / % **, Vergleiche, „a if Bedingung else b“
und die Funktionen unten. Keine Attribute, kein Indexieren, keine Zuweisungen, keine anderen
Namen. Der Ausdruck wird einmal geprüft und übersetzt, dann pro Bild mit numpy für alle
Pixel auf einmal ausgerechnet.
"""

from __future__ import annotations

import ast
import math
from typing import Any, Callable

import numpy as np

F = np.float32
MAX_LEN = 400
MAX_NODES = 160


def _hash01(i: np.ndarray, seed: int) -> np.ndarray:
    h = (i.astype(np.int64) * 374761393 + seed * 668265263 + 1442695041) & 0xFFFFFFFF
    h = ((h ^ (h >> 13)) * 1274126177) & 0xFFFFFFFF
    h = h ^ (h >> 16)
    return (h.astype(np.float64) / 4294967296.0).astype(F)


def _noise(x, y=0.0):
    """Weiches Rauschen 0..1 (Value Noise) über x und optional y."""
    x = np.asarray(x, dtype=F)
    y = np.broadcast_to(np.asarray(y, dtype=F), x.shape) if np.ndim(x) else np.asarray(y, dtype=F)
    x0, y0 = np.floor(x), np.floor(y)
    fx, fy = x - x0, y - y0
    sx, sy = fx * fx * (3 - 2 * fx), fy * fy * (3 - 2 * fy)
    ix, iy = x0.astype(np.int64), y0.astype(np.int64)

    def h(a, b):
        return _hash01(a * 7919 + b * 104729, 17)
    a, b, c, d = h(ix, iy), h(ix + 1, iy), h(ix, iy + 1), h(ix + 1, iy + 1)
    top = a + (b - a) * sx
    return (top + (c + (d - c) * sx - top) * sy).astype(F)


def _smooth(e0, e1, x):
    t = np.clip((np.asarray(x, F) - e0) / np.where(np.asarray(e1 - e0) == 0, 1e-6, e1 - e0), 0.0, 1.0)
    return t * t * (3 - 2 * t)


FUNCTIONS: dict[str, tuple[Callable, int, int, str]] = {
    # Name: (Funktion, min. Argumente, max. Argumente, Erklärung)
    "sin": (np.sin, 1, 1, "Sinus (Bogenmaß)"),
    "cos": (np.cos, 1, 1, "Kosinus (Bogenmaß)"),
    "tan": (np.tan, 1, 1, "Tangens"),
    "abs": (np.abs, 1, 1, "Betrag"),
    "sqrt": (lambda v: np.sqrt(np.maximum(v, 0)), 1, 1, "Wurzel (negativ = 0)"),
    "exp": (np.exp, 1, 1, "e hoch x"),
    "log": (lambda v: np.log(np.maximum(v, 1e-9)), 1, 1, "natürlicher Logarithmus"),
    "floor": (np.floor, 1, 1, "abrunden"),
    "ceil": (np.ceil, 1, 1, "aufrunden"),
    "round": (np.round, 1, 1, "runden"),
    "fract": (lambda v: v - np.floor(v), 1, 1, "Nachkommaanteil 0..1, z. B. fract(t) = Sägezahn"),
    "tri": (lambda v: 1.0 - np.abs(2.0 * (v - np.floor(v)) - 1.0), 1, 1, "Dreieck 0→1→0, Periode 1"),
    "wave": (lambda v: 0.5 - 0.5 * np.cos(2 * np.pi * v), 1, 1, "weiche Welle 0→1→0, Periode 1"),
    "min": (np.minimum, 2, 2, "kleinerer Wert"),
    "max": (np.maximum, 2, 2, "größerer Wert"),
    "pow": (lambda a, b: np.power(np.abs(a), b), 2, 2, "Potenz |a| hoch b"),
    "step": (lambda e, v: (np.asarray(v) >= e).astype(F), 2, 2, "0 unter der Kante, 1 ab der Kante"),
    "clamp": (lambda v, lo=0.0, hi=1.0: np.clip(v, lo, hi), 1, 3, "begrenzen, Standard 0..1"),
    "mix": (lambda a, b, k: a + (b - a) * k, 3, 3, "überblenden von a nach b mit Anteil k"),
    "smooth": (_smooth, 3, 3, "weicher Übergang 0..1 zwischen zwei Kanten"),
    "noise": (_noise, 1, 2, "weiches Rauschen 0..1, z. B. noise(x*8, t)"),
}

CONSTANTS = {"pi": math.pi, "tau": 2 * math.pi}

# Variablen: Name → Erklärung. Frequenzbänder kommen dazu (ihre IDs aus den Audio-Einstellungen).
VARIABLES: dict[str, str] = {
    "x": "Position entlang des Geräts, 0 = Anfang, 1 = Ende (nach „Richtung“)",
    "i": "Nummer des Pixels, 0, 1, 2 …",
    "n": "Anzahl Pixel des Geräts",
    "t": "Zeit, läuft mit „Tempo“ (pro Sekunde) bzw. im Takt, wenn Takt-Sync an ist. "
         "Mit „Richtung wechseln“ läuft t ab dem Schlag rückwärts, ohne Sprung",
    "sec": "Sekunden seit dem Start, ohne Tempo",
    "beat": "Position im Schlag 0..1 (0 = genau auf dem Schlag)",
    "bar": "Position im Takt 0..1 (0 = Taktanfang)",
    "kick": "1 bei jedem Schlag, klingt in 0,25 s auf 0 ab",
    "drop": "1 beim Drop, klingt in 2 s auf 0 ab",
    "buildup": "Build-up-Fortschritt 0..1",
    "bpm": "Tempo der Musik in BPM",
    "a": "Regler A (0..1), modulierbar",
    "b": "Regler B (0..1), modulierbar",
    "f1": "Fader 1 (0..1)", "f2": "Fader 2 (0..1)", "f3": "Fader 3 (0..1)", "f4": "Fader 4 (0..1)",
    "rnd": "Zufallszahl 0..1 pro Pixel, bleibt fest",
    "dev": "Zufallszahl 0..1 pro Gerät, bleibt fest (Geräte unterscheiden sich)",
}
LEVELS_DOC = "Frequenzbänder und Pegel 0..1 unter ihrer ID, z. B. bass, mid, high, volume"

_BINOPS = (ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Mod, ast.Pow)
_CMPS = (ast.Lt, ast.LtE, ast.Gt, ast.GtE, ast.Eq, ast.NotEq)


class FormulaError(ValueError):
    pass


class _Rewrite(ast.NodeTransformer):
    """a if c else b → _where(c, a, b), damit es für ganze Pixel-Reihen geht."""

    def visit_IfExp(self, node):
        self.generic_visit(node)
        return ast.copy_location(ast.Call(func=ast.Name("_where", ast.Load()),
                                          args=[node.test, node.body, node.orelse], keywords=[]), node)


def check(expr: str, extra_names: set[str] | frozenset[str] = frozenset()) -> ast.Expression:
    """Ausdruck prüfen. Wirft FormulaError mit Klartext. extra_names: weitere erlaubte Variablen (Bänder)."""
    if not isinstance(expr, str) or not expr.strip():
        raise FormulaError("Formel ist leer")
    if len(expr) > MAX_LEN:
        raise FormulaError(f"Formel ist zu lang (höchstens {MAX_LEN} Zeichen)")
    try:
        tree = ast.parse(expr.strip(), mode="eval")
    except SyntaxError as e:
        raise FormulaError(f"Formel nicht lesbar bei Zeichen {e.offset or '?'}: {e.msg}") from None
    count = 0
    for node in ast.walk(tree):
        count += 1
        if isinstance(node, (ast.Expression, ast.Load)) or isinstance(node, _BINOPS + _CMPS):
            continue
        if isinstance(node, ast.BinOp):
            if not isinstance(node.op, _BINOPS):
                raise FormulaError("Erlaubt sind nur + - * / % **")
        elif isinstance(node, ast.UnaryOp):
            if not isinstance(node.op, (ast.USub, ast.UAdd)):
                raise FormulaError("Nur Vorzeichen + und - sind erlaubt (statt „not“: 1 - Bedingung)")
        elif isinstance(node, (ast.USub, ast.UAdd)):
            pass
        elif isinstance(node, ast.Constant):
            if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
                raise FormulaError("Nur Zahlen sind als Werte erlaubt")
        elif isinstance(node, ast.Name):
            if node.id not in VARIABLES and node.id not in CONSTANTS and node.id not in FUNCTIONS \
                    and node.id not in extra_names:
                raise FormulaError(f"Unbekannter Name „{node.id}“")
        elif isinstance(node, ast.Call):
            if not isinstance(node.func, ast.Name) or node.func.id not in FUNCTIONS:
                name = node.func.id if isinstance(node.func, ast.Name) else "?"
                raise FormulaError(f"Unbekannte Funktion „{name}“")
            if node.keywords:
                raise FormulaError("Funktionen nehmen nur Werte, keine Namen=Werte")
            _, lo, hi, _ = FUNCTIONS[node.func.id]
            if not lo <= len(node.args) <= hi:
                want = str(lo) if lo == hi else f"{lo}–{hi}"
                raise FormulaError(f"{node.func.id}() braucht {want} Werte")
        elif isinstance(node, ast.Compare):
            if len(node.ops) != 1:
                raise FormulaError("Bitte nur einen Vergleich auf einmal (statt 0 < x < 1: step(0, x) * step(x, 1))")
        elif isinstance(node, ast.IfExp):
            pass
        else:
            raise FormulaError(f"„{type(node).__name__}“ ist in Formeln nicht erlaubt")
        if count > MAX_NODES:
            raise FormulaError("Formel ist zu verschachtelt")
    for node in ast.walk(tree):   # Funktionsnamen nur als Aufruf, nicht als Wert
        if isinstance(node, ast.Name) and node.id in FUNCTIONS:
            parent_ok = any(isinstance(p, ast.Call) and p.func is node for p in ast.walk(tree))
            if not parent_ok:
                raise FormulaError(f"„{node.id}“ ist eine Funktion: {node.id}(…)")
    return tree


class Formula:
    """Geprüfte, übersetzte Formel. eval(vars) liefert ein float32-Array der Länge n."""

    def __init__(self, expr: str, extra_names: set[str] | frozenset[str] = frozenset()):
        tree = _Rewrite().visit(check(expr, extra_names))
        ast.fix_missing_locations(tree)
        self.expr = expr
        self.code = compile(tree, "<formel>", "eval")
        self.env: dict[str, Any] = {"__builtins__": {}, "_where": lambda c, a, b: np.where(c, a, b),
                                    **{k: f[0] for k, f in FUNCTIONS.items()}, **CONSTANTS}

    def eval(self, variables: dict[str, Any], n: int) -> np.ndarray:
        with np.errstate(all="ignore"):
            v = eval(self.code, self.env, variables)   # noqa: S307 – Ausdruck ist oben auf reine Mathe geprüft
            out = np.broadcast_to(np.asarray(v, dtype=np.float64), (n,)).astype(F)
        return np.nan_to_num(out, nan=0.0, posinf=1.0, neginf=0.0)


def sample_variables(n: int = 8, bands: tuple[str, ...] = ()) -> dict[str, Any]:
    """Werte zum Probe-Rechnen beim Speichern."""
    x = np.linspace(0, 1, n, dtype=F)
    v: dict[str, Any] = {k: F(0.5) for k in VARIABLES}
    v.update(x=x, i=np.arange(n, dtype=F), n=F(n), rnd=_hash01(np.arange(n), 1), bpm=F(174))
    for b in bands:
        v[b] = F(0.5)
    for b in ("bass", "mid", "high", "volume"):
        v.setdefault(b, F(0.5))
    return v


def try_eval(expr: str) -> None:
    """Prüfen und einmal probeweise rechnen (fängt z. B. 1/0 mit festen Zahlen ab). Wirft FormulaError."""
    names = _band_names_any(expr)
    f = Formula(expr, extra_names=names)
    try:
        f.eval(sample_variables(bands=tuple(names)), 8)
    except FormulaError:
        raise
    except Exception as e:   # z. B. ZeroDivisionError bei 1/0 oder Überlauf mit festen Zahlen
        raise FormulaError(f"Formel lässt sich nicht ausrechnen: {e}") from None


def _band_names_any(expr: str) -> set[str]:
    """Beim Speichern sind die Bänder des Rechners nicht bekannt: jeder sonst unbekannte Name in
    Kleinbuchstaben gilt als Band-ID (fehlt das Band später, ist es 0, wie bei der Modulation)."""
    try:
        tree = ast.parse(expr.strip(), mode="eval")
    except SyntaxError:
        return set()
    called = {n.func.id for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
    return {n.id for n in ast.walk(tree) if isinstance(n, ast.Name) and n.id not in called
            and n.id not in VARIABLES and n.id not in CONSTANTS
            and n.id.replace("_", "").replace("-", "").isalnum() and n.id.islower() and len(n.id) <= 24}


def band_names(expr: str) -> set[str]:
    return _band_names_any(expr)


MUSIC_NAMES = frozenset({"beat", "bar", "kick", "drop", "buildup"})


def used_names(expr: str) -> set[str]:
    """Alle Variablen-Namen der Formel (ohne Funktionen und Konstanten)."""
    try:
        tree = ast.parse(expr.strip(), mode="eval")
    except SyntaxError:
        return set()
    called = {n.func.id for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
    return {n.id for n in ast.walk(tree) if isinstance(n, ast.Name) and n.id not in called and n.id not in CONSTANTS}


def reacts_to_music(expr: str) -> bool:
    """Nutzt die Formel Takt, Drop, Build-up oder ein Band/Pegel?"""
    names = used_names(expr)
    return bool(names & MUSIC_NAMES) or bool(band_names(expr))


def reference() -> str:
    """Kurzreferenz (für Editor-Hilfe und KI-Prompt)."""
    lines = ["Variablen: " + "; ".join(f"`{k}` = {v}" for k, v in VARIABLES.items()) + f"; {LEVELS_DOC}.",
             "Funktionen: " + "; ".join(f"`{k}()` {f[3]}" for k, f in FUNCTIONS.items()) + ".",
             "Konstanten: `pi`, `tau`. Rechenzeichen: + - * / % ** und Vergleiche (< > <= >= == !=, ergeben 0 oder 1). "
             "Bedingung: `a if x < 0.5 else b`. Ergebnis wird auf 0..1 begrenzt."]
    return "\n".join(lines)
