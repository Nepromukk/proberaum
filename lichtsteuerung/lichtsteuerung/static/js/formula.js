// Formeln im Browser: dieselbe Rechnung wie effects/formula.py (Animation „Formel“), für den Formel-Graphen
// im Editor. Erlaubt ist dasselbe wie dort: Zahlen, Variablen, + - * / % **, Vergleiche, „a if c else b“ und
// die Funktionen unten. Der Ausdruck wird geprüft, in einen Baum übersetzt und daraus eine schnelle
// JS-Funktion gebaut (nur Zahlen, Rechenzeichen und Plätze in einer Werte-Liste, nichts aus dem Text selbst).
// Ein Test (tests/test_formula_js.py) vergleicht die Ergebnisse mit der Python-Rechnung.
// Ohne Abhängigkeiten, damit node die Datei direkt laden kann.

export const MAX_LEN = 400;

export const VARIABLES = ["x", "i", "n", "t", "sec", "beat", "bar", "kick", "drop", "buildup", "bpm",
  "a", "b", "f1", "f2", "f3", "f4", "rnd", "dev"];
const VARSET = new Set(VARIABLES);
const CONSTANTS = { pi: Math.PI, tau: 2 * Math.PI };

const fract = (v) => v - Math.floor(v);

/** Pseudozufall 0..1 aus einer ganzen Zahl, wie _hash01 in formula.py (32-Bit-Rechnung). */
export function hash01(i, seed) {
  let h = (Math.imul(i, 374761393) + Math.imul(seed, 668265263) + 1442695041) >>> 0;
  h = Math.imul(h ^ (h >>> 13), 1274126177) >>> 0;
  h = (h ^ (h >>> 16)) >>> 0;
  return h / 4294967296;
}

/** Weiches Rauschen 0..1 (Value Noise) über x und y, wie _noise in formula.py. */
export function noise(x, y = 0) {
  const x0 = Math.floor(x), y0 = Math.floor(y);
  const fx = x - x0, fy = y - y0;
  const sx = fx * fx * (3 - 2 * fx), sy = fy * fy * (3 - 2 * fy);
  const h = (a, b) => hash01(a * 7919 + b * 104729, 17);
  const a = h(x0, y0), b = h(x0 + 1, y0), c = h(x0, y0 + 1), d = h(x0 + 1, y0 + 1);
  const top = a + (b - a) * sx;
  return top + (c + (d - c) * sx - top) * sy;
}

// Runden wie numpy: genau x,5 geht zur geraden Zahl
function roundEven(v) {
  if (!Number.isFinite(v)) return v;
  const r = Math.round(v);
  return Math.abs(v - Math.trunc(v)) === 0.5 ? 2 * Math.round(v / 2) : r;
}

// Name: [Funktion, min. Werte, max. Werte]
const FUNCTIONS = {
  sin: [Math.sin, 1, 1], cos: [Math.cos, 1, 1], tan: [Math.tan, 1, 1], abs: [Math.abs, 1, 1],
  sqrt: [(v) => Math.sqrt(Math.max(v, 0)), 1, 1], exp: [Math.exp, 1, 1],
  log: [(v) => Math.log(Math.max(v, 1e-9)), 1, 1],
  floor: [Math.floor, 1, 1], ceil: [Math.ceil, 1, 1], round: [roundEven, 1, 1], fract: [fract, 1, 1],
  tri: [(v) => 1 - Math.abs(2 * fract(v) - 1), 1, 1],
  wave: [(v) => 0.5 - 0.5 * Math.cos(2 * Math.PI * v), 1, 1],
  min: [Math.min, 2, 2], max: [Math.max, 2, 2],
  pow: [(a, b) => Math.pow(Math.abs(a), b), 2, 2],
  step: [(e, v) => (v >= e ? 1 : 0), 2, 2],
  clamp: [(v, lo = 0, hi = 1) => Math.min(Math.max(v, lo), hi), 1, 3],
  mix: [(a, b, k) => a + (b - a) * k, 3, 3],
  smooth: [(e0, e1, v) => {
    const d = e1 - e0;
    const t = Math.min(Math.max((v - e0) / (d === 0 ? 1e-6 : d), 0), 1);
    return t * t * (3 - 2 * t);
  }, 3, 3],
  noise: [noise, 1, 2],
};
export const FUNCTION_NAMES = Object.keys(FUNCTIONS);

const RUNTIME = {
  F: Object.fromEntries(Object.entries(FUNCTIONS).map(([k, f]) => [k, f[0]])),
  mod: (a, b) => a - b * Math.floor(a / b),   // wie Python: Ergebnis hat das Vorzeichen des Teilers
  pow: Math.pow,
};

class FormulaError extends Error {}

// ---------- Zerlegen ----------

const OPS3 = ["**", "<=", ">=", "==", "!=", "//", "<<", ">>"];

function tokenize(src) {
  const out = [];
  let k = 0;
  while (k < src.length) {
    const ch = src[k];
    if (/\s/.test(ch)) { k++; continue; }
    const at = k + 1;
    const num = /^(?:\d[\d_]*\.?[\d_]*|\.\d[\d_]*)(?:[eE][+-]?\d[\d_]*)?/.exec(src.slice(k));
    if (num) {
      const raw = num[0];
      if (/[jJ]/.test(src[k + raw.length] || "")) throw new FormulaError("Nur Zahlen sind als Werte erlaubt");
      if (/[A-Za-z_]/.test(src[k + raw.length] || "")) throw new FormulaError(`Formel nicht lesbar bei Zeichen ${at}: Zahl und Name ohne Rechenzeichen`);
      const value = Number(raw.replace(/_/g, ""));
      if (!Number.isFinite(value)) throw new FormulaError(`Formel nicht lesbar bei Zeichen ${at}: Zahl`);
      out.push({ k: "num", v: value, at });
      k += raw.length;
      continue;
    }
    const name = /^[A-Za-z_][A-Za-z0-9_]*/.exec(src.slice(k));
    if (name) {
      out.push({ k: "name", v: name[0], at });
      k += name[0].length;
      continue;
    }
    const two = src.slice(k, k + 2);
    if (OPS3.includes(two)) { out.push({ k: "op", v: two, at }); k += 2; continue; }
    if ("+-*/%<>(),=".includes(ch)) { out.push({ k: "op", v: ch, at }); k++; continue; }
    if ("&|^~@".includes(ch)) throw new FormulaError("Erlaubt sind nur + - * / % **");
    if (ch === "[" || ch === "]" || ch === "." || ch === "{" || ch === "}") throw new FormulaError(`„${ch}“ ist in Formeln nicht erlaubt`);
    throw new FormulaError(`Formel nicht lesbar bei Zeichen ${at}: Zeichen „${ch}“`);
  }
  out.push({ k: "end", v: "", at: src.length + 1 });
  return out;
}

// ---------- Baum bauen (Rangfolge wie in Python) ----------
// expr    := cmp ["if" cmp "else" expr]
// cmp     := sum [(< <= > >= == !=) sum]          (nur ein Vergleich)
// sum     := term (("+" | "-") term)*
// term    := unary (("*" | "/" | "%") unary)*
// unary   := ("+" | "-") unary | power
// power   := call ["**" unary]
// call    := atom ["(" args ")"]
// atom    := Zahl | Name | "(" expr ")"

const KEYWORDS = new Set(["if", "else", "and", "or", "not", "in", "is", "lambda", "for", "None", "True", "False"]);
const CMPS = new Set(["<", "<=", ">", ">=", "==", "!="]);

function parse(tokens) {
  let p = 0;
  const peek = () => tokens[p];
  const next = () => tokens[p++];
  const isOp = (v) => peek().k === "op" && peek().v === v;
  const isKw = (v) => peek().k === "name" && peek().v === v;
  const fail = (msg) => { throw new FormulaError(`Formel nicht lesbar bei Zeichen ${peek().at}: ${msg}`); };

  function expr() {
    const body = cmp();
    if (isKw("if")) {
      next();
      const test = cmp();
      if (!isKw("else")) fail("„else“ fehlt");
      next();
      return { k: "if", test, body, orelse: expr() };
    }
    return body;
  }
  function cmp() {
    let left = sum();
    if (peek().k === "op" && CMPS.has(peek().v)) {
      const op = next().v;
      const right = sum();
      if (peek().k === "op" && CMPS.has(peek().v)) {
        throw new FormulaError("Bitte nur einen Vergleich auf einmal (statt 0 < x < 1: step(0, x) * step(x, 1))");
      }
      left = { k: "cmp", op, left, right };
    }
    if (isKw("and") || isKw("or")) throw new FormulaError("„and“ und „or“ gibt es in Formeln nicht (statt a and b: a * b)");
    if (isKw("in") || isKw("is") || isKw("not")) throw new FormulaError("Nur Vorzeichen + und - sind erlaubt (statt „not“: 1 - Bedingung)");
    return left;
  }
  function sum() {
    let left = term();
    while (isOp("+") || isOp("-")) {
      const op = next().v;
      left = { k: "bin", op, left, right: term() };
    }
    return left;
  }
  function term() {
    let left = unary();
    for (;;) {
      if (isOp("//") || isOp("<<") || isOp(">>")) throw new FormulaError("Erlaubt sind nur + - * / % **");
      if (!(isOp("*") || isOp("/") || isOp("%"))) return left;
      const op = next().v;
      left = { k: "bin", op, left, right: unary() };
    }
  }
  function unary() {
    if (isOp("+") || isOp("-")) {
      const op = next().v;
      return { k: "neg", op, arg: unary() };
    }
    if (isKw("not")) throw new FormulaError("Nur Vorzeichen + und - sind erlaubt (statt „not“: 1 - Bedingung)");
    return power();
  }
  function power() {
    const base = call();
    if (isOp("**")) {
      next();
      return { k: "bin", op: "**", left: base, right: unary() };
    }
    return base;
  }
  function call() {
    const node = atom();
    if (!isOp("(")) return node;
    const at = next().at;
    const args = [];
    while (!isOp(")")) {
      if (peek().k === "name" && tokens[p + 1].k === "op" && tokens[p + 1].v === "=") {
        throw new FormulaError("Funktionen nehmen nur Werte, keine Namen=Werte");
      }
      args.push(expr());
      if (isOp(",")) { next(); continue; }
      if (!isOp(")")) fail("„)“ oder „,“ fehlt");
    }
    next();
    if (isOp("(")) fail("Aufruf hinter Aufruf");
    const fname = node.k === "name" ? node.v : "?";
    return { k: "call", name: fname, args, at, plain: node.k === "name" };
  }
  function atom() {
    const t = peek();
    if (t.k === "num") { next(); return { k: "num", v: t.v }; }
    if (t.k === "name") {
      if (["None", "True", "False"].includes(t.v)) throw new FormulaError("Nur Zahlen sind als Werte erlaubt");
      if (t.v === "lambda" || t.v === "for") throw new FormulaError(`„${t.v}“ ist in Formeln nicht erlaubt`);
      if (KEYWORDS.has(t.v)) fail(`„${t.v}“ an dieser Stelle`);
      next();
      return { k: "name", v: t.v };
    }
    if (t.k === "op" && t.v === "(") {
      next();
      const inner = expr();
      if (isOp(",")) throw new FormulaError("„Tuple“ ist in Formeln nicht erlaubt");
      if (!isOp(")")) fail("„)“ fehlt");
      next();
      return inner;
    }
    if (t.k === "end") fail("Formel endet zu früh");
    fail(`„${t.v}“ an dieser Stelle`);
  }

  const tree = expr();
  if (peek().k === "op" && peek().v === "=") throw new FormulaError("„=“ ist kein Vergleich: für gleich bitte ==");
  if (peek().k !== "end") fail(`„${peek().v}“ zu viel`);
  return tree;
}

// ---------- Prüfen wie formula.check ----------

/** Wie _band_names_any in formula.py: sonst unbekannter Name in Kleinbuchstaben = ID eines Frequenzbands. */
function isBandName(id) {
  return /^[a-z0-9_]+$/.test(id) && /[a-z]/.test(id) && id.length <= 24;
}

function check(node, names) {
  switch (node.k) {
    case "num": return;
    case "name":
      if (node.v in FUNCTIONS) throw new FormulaError(`„${node.v}“ ist eine Funktion: ${node.v}(…)`);
      if (node.v in CONSTANTS) return;
      if (!VARSET.has(node.v) && !isBandName(node.v)) throw new FormulaError(`Unbekannter Name „${node.v}“`);
      names.add(node.v);
      return;
    case "call": {
      if (!node.plain || !(node.name in FUNCTIONS)) throw new FormulaError(`Unbekannte Funktion „${node.name}“`);
      const [, lo, hi] = FUNCTIONS[node.name];
      if (node.args.length < lo || node.args.length > hi) {
        throw new FormulaError(`${node.name}() braucht ${lo === hi ? lo : `${lo}–${hi}`} Werte`);
      }
      node.args.forEach((a) => check(a, names));
      return;
    }
    case "bin": check(node.left, names); check(node.right, names); return;
    case "cmp": check(node.left, names); check(node.right, names); return;
    case "neg": check(node.arg, names); return;
    case "if": check(node.test, names); check(node.body, names); check(node.orelse, names); return;
    default: throw new FormulaError("Formel nicht lesbar");
  }
}

// ---------- Übersetzen in eine JS-Funktion ----------

function emit(node, slot) {
  switch (node.k) {
    case "num": return `(${String(node.v)})`;
    case "name": return node.v in CONSTANTS ? `(${String(CONSTANTS[node.v])})` : `V[${slot.get(node.v)}]`;
    case "neg": return `(${node.op}${emit(node.arg, slot)})`;
    case "bin": {
      const a = emit(node.left, slot), b = emit(node.right, slot);
      if (node.op === "%") return `R.mod(${a},${b})`;
      if (node.op === "**") return `R.pow(${a},${b})`;
      return `(${a}${node.op}${b})`;
    }
    case "cmp": {
      const op = node.op === "==" ? "===" : node.op === "!=" ? "!==" : node.op;
      return `((${emit(node.left, slot)}${op}${emit(node.right, slot)})?1:0)`;
    }
    // numpy.where: alles außer genau 0 zählt als wahr (auch NaN)
    case "if": return `((${emit(node.test, slot)})!==0?${emit(node.body, slot)}:${emit(node.orelse, slot)})`;
    case "call": return `R.F.${node.name}(${node.args.map((a) => emit(a, slot)).join(",")})`;
    default: throw new FormulaError("Formel nicht lesbar");
  }
}

/**
 * Formel prüfen und übersetzen.
 * Ergebnis: { ok: true, names, fn } mit names = benutzte Variablen (inkl. Bänder) und fn(V) = Wert,
 * wobei V[k] der Wert von names[k] ist. Bei Fehlern { ok: false, error } mit Klartext.
 */
export function compile(expr) {
  try {
    if (typeof expr !== "string" || !expr.trim()) throw new FormulaError("Formel ist leer");
    if (expr.length > MAX_LEN) throw new FormulaError(`Formel ist zu lang (höchstens ${MAX_LEN} Zeichen)`);
    const tree = parse(tokenize(expr.trim()));
    const used = new Set();
    check(tree, used);
    const names = [...used];
    const slot = new Map(names.map((n, k) => [n, k]));
    const body = emit(tree, slot);
    const fn = new Function("R", `return function (V) { return ${body}; };`)(RUNTIME);   // eslint-disable-line no-new-func
    return { ok: true, names, fn, bands: names.filter((n) => !VARSET.has(n)) };
  } catch (e) {
    if (e instanceof FormulaError) return { ok: false, error: e.message };
    return { ok: false, error: "Formel nicht lesbar" };
  }
}

/** Wie numpy.nan_to_num(nan=0, posinf=1, neginf=0) in formula.py. */
export function finite(v) {
  if (Number.isNaN(v)) return 0;
  if (v === Infinity) return 1;
  if (v === -Infinity) return 0;
  return v;
}

/** Werte-Liste für eine übersetzte Formel aus einem Objekt Name → Wert (fehlende = 0). */
export function slots(compiled, vars) {
  const V = new Float64Array(compiled.names.length);
  compiled.names.forEach((n, k) => { V[k] = Number(vars[n]) || 0; });
  return V;
}

/** Einmal rechnen: Formel-Text und Variablen als Objekt. Für Tests und einfache Fälle. */
export function evaluate(expr, vars) {
  const c = compile(expr);
  if (!c.ok) throw new Error(c.error);
  return finite(c.fn(slots(c, vars)));
}

// ---------- Gerät ----------

let CRC = null;
/** Zufalls-Startwert eines Geräts wie in engine.py: crc32(ID) & 0xFFFF. */
export function deviceSeed(id) {
  if (!CRC) {
    CRC = new Uint32Array(256);
    for (let n = 0; n < 256; n++) {
      let c = n;
      for (let k = 0; k < 8; k++) c = c & 1 ? 0xEDB88320 ^ (c >>> 1) : c >>> 1;
      CRC[n] = c >>> 0;
    }
  }
  const bytes = new TextEncoder().encode(String(id));
  let c = 0xFFFFFFFF;
  for (const b of bytes) c = CRC[(c ^ b) & 0xFF] ^ (c >>> 8);
  return ((c ^ 0xFFFFFFFF) >>> 0) & 0xFFFF;
}

/** Stelle entlang des Geräts nach der Einstellung „Richtung“ (transform_u in render.py). */
export function directionU(u, direction) {
  if (direction === "backward") return 1 - u;
  if (direction === "center_out") return Math.abs(2 * u - 1);
  if (direction === "center_in") return 1 - Math.abs(2 * u - 1);
  return u;
}

/** Farbe an Stelle p im Verlauf (rundherum), wie palette(..., wrap=True) in render.py. cols: [[r,g,b] 0..1]. */
export function paletteAt(cols, p) {
  const k = cols.length;
  if (k === 1) return cols[0];
  const x = fract(p) * k;
  const i0 = Math.floor(x) % k, i1 = (i0 + 1) % k, f = x - Math.floor(x);
  const a = cols[i0], b = cols[i1];
  return [a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f, a[2] + (b[2] - a[2]) * f];
}
