"""Formeln für den Party-Player übersetzen: aus dem Ausdruck wird eine flache Liste einfacher Rechenschritte.

Der Player (player/, in Rust) braucht damit weder einen Parser noch die Regeln, nach denen numpy zwischen 32 und
64 Bit wählt. Beides passiert hier: Jeder Schritt wird einmal mit echten numpy-Werten vorgerechnet, daraus folgt,
wie genau er rechnen muss. So kommt im Player dasselbe heraus wie in formula.py.

Ein Schritt ist [Name, 32 Bit?, Eingänge]. Ein Eingang ist "x" (Variable), [0.5] (feste Zahl) oder 3 (Ergebnis von
Schritt 3).
"""

from __future__ import annotations

import ast
import math
import operator
from typing import Any

import numpy as np

from .effects import formula as fm

F = np.float32
PER_PIXEL = ("x", "i", "rnd")   # diese Variablen haben für jedes Pixel einen eigenen Wert

_ARITH = {ast.Add: ("add", operator.add), ast.Sub: ("sub", operator.sub), ast.Mult: ("mul", operator.mul),
          ast.Div: ("div", operator.truediv), ast.Mod: ("mod", operator.mod), ast.Pow: ("pow", operator.pow)}
_COMPARE = {ast.Lt: ("lt", operator.lt), ast.LtE: ("le", operator.le), ast.Gt: ("gt", operator.gt),
            ast.GtE: ("ge", operator.ge), ast.Eq: ("eq", operator.eq), ast.NotEq: ("ne", operator.ne)}
_UNARY = {"sin": np.sin, "cos": np.cos, "tan": np.tan, "exp": np.exp, "abs": np.abs, "floor": np.floor,
          "ceil": np.ceil, "round": np.round, "sqrt": np.sqrt, "log": np.log, "neg": operator.neg}


class _Term:
    """Zwischenergebnis: ein Probewert (für die Rechengenauigkeit) und woher es im Player kommt."""

    def __init__(self, value: Any, ref: str | int | None = None):
        self.value, self.ref = value, ref   # ref None = feste Zahl

    @property
    def const(self) -> bool:
        return self.ref is None


def _single(value: Any) -> bool:
    return np.asarray(value).dtype in (np.float32, np.float16)


class _Compiler:
    def __init__(self) -> None:
        self.steps: list[list] = []
        self.known: dict[str, int] = {}

    def _emit(self, name: str, single: bool, args: list[_Term], value: Any) -> _Term:
        refs = [a.ref if not a.const else [float(F(a.value)) if single else float(a.value)] for a in args]
        key = repr((name, single, refs))
        if key not in self.known:   # gleiche Teilrechnung nur einmal
            self.known[key] = len(self.steps)
            self.steps.append([name, single, refs])
        return _Term(value, self.known[key])

    def unary(self, name: str, a: _Term) -> _Term:
        v = _UNARY[name](a.value)
        return _Term(v) if a.const else self._emit(name, _single(v), [a], v)

    def arith(self, op: type, a: _Term, b: _Term) -> _Term:
        name, fn = _ARITH[op]
        v = fn(a.value, b.value)
        if a.const and b.const:
            return _Term(v)
        if np.asarray(v).dtype == bool:   # numpy: wahr + wahr = oder, wahr × wahr = und
            name = {"add": "or", "mul": "and"}[name]
        return self._emit(name, _single(v), [a, b], v)

    def two(self, name: str, fn, a: _Term, b: _Term) -> _Term:
        v = fn(a.value, b.value)
        return _Term(v) if a.const and b.const else self._emit(name, _single(v), [a, b], v)

    def compare(self, op: type, a: _Term, b: _Term) -> _Term:
        name, fn = _COMPARE[op]
        v = fn(a.value, b.value)
        if a.const and b.const:
            return _Term(v)
        return self._emit(name, _single(np.add(a.value, b.value)), [a, b], v)

    def where(self, c: _Term, a: _Term, b: _Term) -> _Term:
        v = np.where(c.value, a.value, b.value)
        if c.const and a.const and b.const:
            return _Term(v[()])
        return self._emit("where", _single(v), [c, a, b], v)

    def f32(self, a: _Term) -> _Term:
        """np.asarray(…, float32)"""
        if a.const:
            return _Term(F(a.value))
        v = np.asarray(a.value, F)
        return _Term(v, a.ref) if _single(a.value) else self._emit("f32", True, [a], v)

    # ---------- Funktionen, dieselben Rechenwege wie formula.FUNCTIONS ----------

    def call(self, name: str, a: list[_Term]) -> _Term:
        k = _Term
        add = lambda x, y: self.arith(ast.Add, x, y)
        sub = lambda x, y: self.arith(ast.Sub, x, y)
        mul = lambda x, y: self.arith(ast.Mult, x, y)
        fract = lambda x: sub(x, self.unary("floor", x))
        if name == "sqrt":
            return self.unary("sqrt", self.two("max", np.maximum, a[0], k(0)))
        if name == "log":
            return self.unary("log", self.two("max", np.maximum, a[0], k(1e-9)))
        if name in _UNARY:
            return self.unary(name, a[0])
        if name == "fract":
            return fract(a[0])
        if name == "tri":
            return sub(k(1.0), self.unary("abs", sub(mul(k(2.0), fract(a[0])), k(1.0))))
        if name == "wave":
            return sub(k(0.5), mul(k(0.5), self.unary("cos", mul(k(2 * np.pi), a[0]))))
        if name == "min":
            return self.two("min", np.minimum, *a)
        if name == "max":
            return self.two("max", np.maximum, *a)
        if name == "pow":
            return self.two("pow", np.power, self.unary("abs", a[0]), a[1])
        if name == "step":
            edge, v = a[0], _Term(np.asarray(a[1].value), a[1].ref)
            hit = self.compare(ast.GtE, v, edge)
            return _Term(np.asarray(hit.value).astype(F), hit.ref)
        if name == "clamp":
            lo, hi = a[1] if len(a) > 1 else k(0.0), a[2] if len(a) > 2 else k(1.0)
            v = np.clip(a[0].value, lo.value, hi.value)
            if a[0].const and lo.const and hi.const:
                return _Term(v)
            one = _single(v)
            return self._emit("min", one, [self._emit("max", one, [a[0], lo], v), hi], v)
        if name == "mix":
            return add(a[0], mul(sub(a[1], a[0]), a[2]))
        if name == "smooth":
            e0, e1, x = a
            span = sub(e1, e0)
            zero = self.compare(ast.Eq, _Term(np.asarray(span.value), span.ref), k(0))
            t = self.arith(ast.Div, sub(self.f32(x), e0), self.where(zero, k(1e-6), span))
            t = self.call("clamp", [t])
            return mul(mul(t, t), sub(k(3), mul(k(2), t)))
        if name == "noise":
            x, y = self.f32(a[0]), self.f32(a[1] if len(a) > 1 else k(0.0))
            v = fm._noise(x.value, y.value) if np.ndim(x.value) >= np.ndim(y.value) else np.zeros(2, F)
            return _Term(v) if x.const and y.const else self._emit("noise", True, [x, y], v)
        raise fm.FormulaError(f"Unbekannte Funktion „{name}“")

    def node(self, n: ast.AST) -> _Term:
        if isinstance(n, ast.Constant):
            return _Term(n.value)
        if isinstance(n, ast.Name):
            if n.id in fm.CONSTANTS and n.id not in fm.VARIABLES:
                return _Term(fm.CONSTANTS[n.id])
            return _Term(np.array([0.3, 0.7], F) if n.id in PER_PIXEL else F(0.5), n.id)
        if isinstance(n, ast.UnaryOp):
            a = self.node(n.operand)
            return a if isinstance(n.op, ast.UAdd) else self.unary("neg", a)
        if isinstance(n, ast.BinOp):
            return self.arith(type(n.op), self.node(n.left), self.node(n.right))
        if isinstance(n, ast.Compare):
            return self.compare(type(n.ops[0]), self.node(n.left), self.node(n.comparators[0]))
        if isinstance(n, ast.IfExp):
            return self.where(self.node(n.test), self.node(n.body), self.node(n.orelse))
        if isinstance(n, ast.Call):
            return self.call(n.func.id, [self.node(a) for a in n.args])
        raise fm.FormulaError(f"„{type(n).__name__}“ ist in Formeln nicht erlaubt")


def translate(expr: str) -> dict[str, Any]:
    """Formel → {"steps": Schritte, "out": Ergebnis}. Wirft FormulaError, wenn sie sich nicht ausrechnen lässt."""
    tree = fm.check(expr, fm.band_names(expr))
    c = _Compiler()
    try:
        with np.errstate(all="ignore"):
            out = c.node(tree.body)
        const = float(out.value) if out.const else 0.0
    except fm.FormulaError:
        raise
    except Exception as e:
        raise fm.FormulaError(f"Formel lässt sich nicht ausrechnen: {e}") from None
    if not math.isfinite(const) or any(not math.isfinite(r[0]) for s in c.steps for r in s[2] if isinstance(r, list)):
        raise fm.FormulaError("Formel enthält eine unendliche Zahl")
    return {"steps": c.steps, "out": [const] if out.const else out.ref}
