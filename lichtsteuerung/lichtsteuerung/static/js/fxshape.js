// Formbilder im Effekt-Editor: pro Ebenen-Art ein Bild der Form mit Griffen zum Ziehen (Welle, Lauflicht, Strobo,
// Farbverlauf, Scanner, Pulsringe). Ziehen ändert die Felder der Ebene. Daneben liegt die Ebene live auf der Röhre:
// Phase und modulierte Werte kommen vom Entwurf („dinfo“), ohne 3D-Vorschau von der einfachen Uhr in fxgraph.js.

import { clamp, stepOf } from "./core.js";
import { addDrawer, feed, fit, grabbable, label, latest, pickDevice, placeOf, square, syncBarsOf, tok } from "./fxgraph.js";
import { directionU } from "./formula.js";
import {
  chaseAlpha, gradientRgb, mod, rippleAt, scannerAlpha, scannerHead, strobeAlpha, tubeU, waveAlpha, waveAt, waveLevel,
} from "./shapemath.js";

/** Ebenen-Arten mit Formbild. */
export const SHAPES = new Set(["wave", "chase", "strobe", "gradient", "scanner", "ripple"]);

const HINT = {
  wave: "Links eine Welle: Breite, Weichheit und Grundhelligkeit ziehen. Rechts liegt sie gerade so auf der Röhre, der Griff dort stellt die Wellen pro Gerät ein.",
  chase: "Links ein Licht (läuft nach rechts): Länge und Schweif ziehen. Rechts laufen die Lichter gerade so über die Röhre.",
  strobe: "Oben die Blitze über die Zeit: Griff am ersten Blitz = Blitzdauer, am zweiten = Abstand. Unten ein Blitz auf der Röhre, Griff = Streifenbreite.",
  gradient: "So liegt der Verlauf gerade auf der Röhre. Griff unten = Ende der ersten Wiederholung, im Balken waagrecht ziehen = Position.",
  scanner: "Oben die Röhre live. Darunter der Weg des Lichts über einen Durchgang (Zeit nach rechts): Breite und Schweif ziehen.",
  ripple: "Links ein Ring von der Geburt (oben) bis er verlischt: Tempo, Lebensdauer und Ringbreite ziehen. Rechts die Ringe gerade auf der Röhre.",
};
const NAME = { wave: "Welle", chase: "Lauflicht", strobe: "Strobo", gradient: "Farbverlauf", scanner: "Scanner", ripple: "Pulsringe" };

const fmt = (v, d = 2) => (Number.isFinite(v) ? v.toFixed(d) : "–");
function hexRgb(h) {
  const m = /^#?([0-9a-f]{6})$/i.exec(h || "");
  if (!m) return [1, 1, 1];
  const n = parseInt(m[1], 16);
  return [((n >> 16) & 255) / 255, ((n >> 8) & 255) / 255, (n & 255) / 255];
}
const css = (c, a = 1) => `rgba(${Math.round(255 * c[0])},${Math.round(255 * c[1])},${Math.round(255 * c[2])},${a})`;
const lift = (c) => c.map((v) => Math.max(v, 0.35));   // dunkle Farben als Linie sichtbar halten
const moving = (v) => (v > 0 ? "läuft vorwärts" : v < 0 ? "läuft rückwärts" : "steht");

// ---------- Zeichen-Hilfen ----------

/** Zeichenfläche vorbereiten. two: Form links, Röhre rechts (schmal: untereinander, dann höher). */
function prepare(cv, two) {
  const narrow = two && cv.clientWidth < 460;
  const want = narrow ? "300px" : "";
  if (cv.style.height !== want) cv.style.height = want;
  const { c, w, h } = fit(cv);
  c.fillStyle = tok("--bg");
  c.fillRect(0, 0, w, h);
  if (!two) return { c, w, h };
  if (!narrow) {
    const lw = Math.min(300, w * 0.4);
    return { c, w, h, A: { l: 40, t: 14, w: lw - 50, h: h - 44 }, B: { l: lw + 10, t: 14, w: w - lw - 22, h: h - 44 } };
  }
  const hh = (h - 8) / 2;
  return { c, w, h, A: { l: 40, t: 14, w: w - 54, h: hh - 40 }, B: { l: 12, t: hh + 18, w: w - 24, h: hh - 40 } };
}

function frame(c, B) {
  c.strokeStyle = tok("--line");
  c.lineWidth = 1;
  c.strokeRect(Math.round(B.l) + 0.5, Math.round(B.t) + 0.5, Math.round(B.w), Math.round(B.h));
}

/** Kurve v(x, i) über x = 0..1 als gefüllte Fläche in Farbe col. */
function area(c, B, n, v, col, fill = 0.35) {
  const pts = [];
  for (let i = 0; i <= n; i++) pts.push([B.l + (i / n) * B.w, B.t + (1 - clamp(v(i / n, i), 0, 1)) * B.h]);
  c.beginPath();
  pts.forEach(([x, y], i) => (i ? c.lineTo(x, y) : c.moveTo(x, y)));
  c.lineTo(B.l + B.w, B.t + B.h);
  c.lineTo(B.l, B.t + B.h);
  c.closePath();
  c.fillStyle = css(col, fill);
  c.fill();
  c.beginPath();
  pts.forEach(([x, y], i) => (i ? c.lineTo(x, y) : c.moveTo(x, y)));
  c.strokeStyle = css(lift(col));
  c.lineWidth = 2;
  c.stroke();
  c.lineWidth = 1;
}

function dashed(c, x0, y0, x1, y1, color) {
  c.strokeStyle = color;
  c.setLineDash([4, 3]);
  c.beginPath();
  c.moveTo(x0, y0);
  c.lineTo(x1, y1);
  c.stroke();
  c.setLineDash([]);
}

/** Röhre als Farbstreifen: rgb(x, i) je Spalte. */
function strip(c, B, n, rgb) {
  const bw = B.w / n;
  for (let i = 0; i < n; i++) {
    const col = rgb((i + 0.5) / n, i);
    c.fillStyle = css(col);
    c.fillRect(B.l + i * bw, B.t, bw + 0.6, B.h);
  }
  frame(c, B);
}

/** Griffe zeichnen und für grabbable merken. */
function handles(c, cv, H, w) {
  cv._h = H;
  for (const hd of H) {
    const on = cv._act === hd.id || cv._hov === hd.id;
    square(c, hd.x, hd.y, tok("--accent"), on);
    if (!hd.lbl) continue;
    const left = hd.left ?? hd.x > w - 110;
    const ly = hd.ly !== undefined ? hd.y + hd.ly : hd.y - 12 < 8 ? hd.y + 16 : hd.y - 12;   // oben am Rand: darunter
    label(c, hd.lbl, hd.x + (left ? -10 : 10), ly, left ? "right" : "left", tok("--accent-2"));
  }
}

/** Werte der Ebene gerade jetzt: Grundwerte, darüber die modulierten Werte vom Entwurf. */
function live(layer, li) {
  const s = latest();
  const L = (s && s.layers && s.layers[li]) || null;
  const p = { ...layer };
  if (L && L.p) for (const [k, v] of Object.entries(L.p)) p[k] = v;
  // fd: Laufrichtung bei „Richtung wechseln bei“ (fehlt = Option aus). Dann liegt der Schweif immer hinter dem Licht.
  const fd = L && L.fd ? L.fd * ((p.speed ?? 0) < 0 ? -1 : 1) : 0;
  const at = placeOf(s);   // versetztes Gerät: die Ebene liegt dort um at.ph zurück
  return { s, L, p, ph: ((L && L.ph) || 0) - ((at && at.ph && at.ph[li]) || 0), fd, at };
}

// ---------- Welle ----------

function drawWave(cv, layer, li) {
  const { c, w, A, B } = prepare(cv, true);
  const col = hexRgb(layer.color);
  const X = (q) => A.l + q * A.w, Y = (v) => A.t + (1 - v) * A.h;
  frame(c, A);
  area(c, A, 120, (q) => waveLevel(q - 0.5, layer.width, layer.softness, layer.min), col);
  dashed(c, A.l, Y(layer.min), A.l + A.w, Y(layer.min), tok("--warn"));
  label(c, "1", A.l - 6, Y(1), "right");
  label(c, "0", A.l - 6, Y(0), "right");
  label(c, "eine Welle", A.l, A.t + A.h + 14);
  const thr = 1 - layer.width, half = layer.softness / 2;
  const xe = waveAt(thr);
  dashed(c, X(0.5 + xe), A.t, X(0.5 + xe), A.t + A.h, tok("--line-strong"));
  const H = [
    { id: "W", x: X(0.5 + xe), y: Y(layer.min + (1 - layer.min) * 0.5), lbl: "Breite" },
    { id: "M", x: X(0.97), y: Y(layer.min), lbl: "Grund", left: true },
  ];
  // Weichheit: an der Rampe, wo sie sich gerade sichtbar bewegt (schmale Wellen unten, breite oben)
  if (layer.width <= 0.5) H.push({ id: "S", x: X(0.5 - waveAt(Math.max(0, thr - half))), y: Y(layer.min), lbl: "Weich", left: false });
  else H.push({ id: "S", x: X(0.5 - waveAt(Math.min(1, thr + half))), y: Y(1), lbl: "Weich", left: false });

  const { p, ph } = live(layer, li);
  const n = 160, U = tubeU(n + 1, p.direction);
  frame(c, B);
  area(c, B, n, (x, i) => waveAlpha(U[i], p, ph), col, 0.3);
  const q1 = layer.waves > 0 ? Math.min(1, 1 / layer.waves) : 1;
  if (layer.waves >= 1) dashed(c, B.l + q1 * B.w, B.t, B.l + q1 * B.w, B.t + B.h, tok("--line-strong"));
  H.push({ id: "N", x: B.l + q1 * B.w, y: B.t + 24, lbl: layer.waves > 0 ? `${fmt(layer.waves, 1)} Wellen` : "0 Wellen = Atmen" });
  label(c, `auf der Röhre, live · ${moving(p.speed)}`, B.l, B.t + B.h + 14);
  cv._g = { A, B };
  handles(c, cv, H, w);
}

function dragWave(id, x, y, g, layer, set) {
  const { A, B } = g;
  const q = (x - A.l) / A.w;
  if (id === "W") {
    const d = clamp(Math.abs(q - 0.5), 0.001, 0.499);
    set("width", 1 - (0.5 + 0.5 * Math.cos(2 * Math.PI * d)));
  } else if (id === "M") {
    set("min", clamp(1 - (y - A.t) / A.h, 0, 0.95));
  } else if (id === "S") {
    const thr = 1 - layer.width;
    const s = 0.5 + 0.5 * Math.cos(2 * Math.PI * clamp(0.5 - q, 0, 0.5));
    set("softness", clamp(layer.width <= 0.5 ? 2 * (thr - s) : 2 * (s - thr), 0, 1));
  } else if (id === "N") {
    set("waves", clamp(1 / Math.max((x - B.l) / B.w, 0.05), 1, 20));
  }
}

// ---------- Lauflicht ----------

const HEAD_Q = 0.88;   // Kopf des Lichts im linken Bild

function drawChase(cv, layer, li) {
  const { c, w, A, B } = prepare(cv, true);
  const col = hexRgb(layer.color);
  const span = cv._act && cv._span ? cv._span : clamp(layer.length * 1.5, 0.12, 1);
  cv._span = span;
  const Xd = (d) => A.l + (HEAD_Q - (d / span) * HEAD_Q) * A.w;   // d = Abstand hinter dem Kopf (Röhrenlängen)
  const Y = (v) => A.t + (1 - v) * A.h;
  const solid = layer.length * (1 - layer.tail);
  const lvl = (d) => (d < 0 || d >= layer.length ? 0 : d <= solid ? 1 : 1 - (d - solid) / Math.max(layer.length - solid, 1e-6));
  frame(c, A);
  area(c, A, 140, (q) => lvl(((HEAD_Q - q) / HEAD_Q) * span), col);
  label(c, "1", A.l - 6, Y(1), "right");
  label(c, "0", A.l - 6, Y(0), "right");
  label(c, `ein Licht · ${fmt(layer.length)} Röhrenlängen`, A.l, A.t + A.h + 14);
  const H = [
    { id: "L", x: Xd(layer.length), y: Y(0), lbl: "Länge" },
    { id: "T", x: Xd(solid), y: Y(1), lbl: "Schweif", left: true },
  ];

  const { p, ph, fd } = live(layer, li);
  const n = 160, U = tubeU(n + 1, p.direction), dev = pickDevice();
  frame(c, B);
  area(c, B, n, (x, i) => chaseAlpha(U[i], p, ph, dev.n, fd || 1), col, 0.3);
  const k = Math.max(1, Math.trunc(layer.count));
  label(c, `auf der Röhre, live · ${k} ${k === 1 ? "Licht" : "Lichter"} · ${layer.bounce ? "pendelt" : "im Kreis"}`,
    B.l, B.t + B.h + 14);
  cv._g = { A, B, span };
  handles(c, cv, H, w);
}

function dragChase(id, x, y, g, layer, set) {
  const d = ((HEAD_Q - (x - g.A.l) / g.A.w) / HEAD_Q) * g.span;
  if (id === "L") set("length", clamp(d, 0.01, 1));
  else if (id === "T") set("tail", 1 - clamp(d, 0, layer.length) / layer.length);
}

// ---------- Strobo ----------

function strobeTiming(layer, s) {
  const bpm = (s && s.ctx && s.ctx.bpm) || 120, beat = 60 / bpm;
  const tempo = (s && s.fx && s.fx.speed) || 1;
  const sync = layer.sync && layer.sync !== "free";
  const bars = syncBarsOf(layer.sync);
  const n = Math.max(1, Math.round(layer.speed));
  const per = sync ? (beat * 4 * bars) / n : 1 / Math.max(layer.speed * tempo, 1e-6);
  return { beat, tempo, sync, bars, n, per };
}

function drawStrobe(cv, layer, li) {
  const { c, w, h } = prepare(cv, false);
  const A = { l: 14, t: 26, w: w - 28, h: Math.max(40, h - 104) };
  const B = { l: 14, t: A.t + A.h + 30, w: w - 28, h: 26 };
  const { s, ph } = live(layer, li);
  const tm = strobeTiming(layer, s);
  let T = cv._act && cv._T ? cv._T : 0;
  if (!T) {
    T = 4 * tm.beat;
    if (T / tm.per > 16) T = tm.beat;
    if (T / tm.per > 16) T = tm.per * 12;
    T = tm.per * Math.max(2, Math.ceil(T / tm.per - 1e-6));   // ganze Blitz-Abstände, damit der Strich passt
  }
  cv._T = T;
  const X = (t) => A.l + (t / T) * A.w;
  frame(c, A);
  const nb = T / tm.beat;
  for (let k = 0; k * tm.beat <= T + 1e-9; k++) {
    const xx = Math.round(X(k * tm.beat)) + 0.5;
    c.strokeStyle = k % 4 === 0 ? tok("--line-strong") : tok("--line");
    c.beginPath(); c.moveTo(xx, A.t); c.lineTo(xx, A.t + A.h); c.stroke();
    if (nb <= 12 && k < nb - 0.5 && (nb <= 6 || k % 2 === 0)) label(c, `Schlag ${(k % 4) + 1}`, xx + 4, A.t - 12);
  }
  const cols = (layer.colors && layer.colors.length ? layer.colors : ["#ffffff"]).map(hexRgb);
  const dur = Math.max(Math.min(layer.duration, tm.per / 2), 1 / 60);   // mindestens ein Bild
  let k = 0;
  for (let t = 0; t < T - 1e-9; t += tm.per, k++) {
    c.fillStyle = css(cols[k % cols.length], k ? 0.6 : 1);
    c.fillRect(X(t), A.t + 4, Math.max(2, X(t + dur) - X(t)), A.h - 8);
  }
  // Strich = jetzt (im Takt am Beat ausgerichtet, frei an der Phase der Ebene)
  const beatPos = (s && s.ctx && s.ctx.beat) || 0;
  const tNow = tm.sync ? mod(beatPos * tm.beat, T) : mod(ph * tm.per, T);
  c.strokeStyle = tok("--accent-2");
  c.lineWidth = 2;
  c.beginPath(); c.moveTo(X(tNow), A.t); c.lineTo(X(tNow), A.t + A.h); c.stroke();
  c.lineWidth = 1;
  const capped = layer.duration > tm.per / 2;
  label(c, tm.sync
    ? `im Takt: ${tm.n} ${tm.n === 1 ? "Blitz" : "Blitze"} je ${fmt(tm.bars * 4, tm.bars < 1 ? 1 : 0)} Schläge`
    : `${fmt(1 / (tm.per * tm.tempo), 1)} Blitze pro Sekunde`, A.l, A.t + A.h + 14);
  const H = [
    { id: "D", x: X(dur), y: A.t + A.h / 2, lbl: `${Math.round(layer.duration * 1000)} ms${capped ? " (gekappt: halbe Pause)" : ""}` },
    { id: "P", x: X(tm.per), y: A.t + A.h - 10, lbl: tm.sync ? "Abstand" : `Abstand ${Math.round(tm.per * 1000)} ms` },
  ];

  strip(c, B, 160, (x) => cols[0].map((v) => v * strobeAlpha(x, layer)));
  const count = Math.min(20, Math.max(1, Math.round(layer.count)));
  const c0 = 0.5 / count;
  H.push({ id: "B", x: B.l + Math.min(1, c0 + layer.width / 2) * B.w, y: B.t + B.h / 2, lbl: "Breite" });
  label(c, `ein Blitz auf der Röhre${layer.random ? " · springt bei jedem Blitz woandershin" : ""}`, B.l, B.t + B.h + 14);
  cv._g = { A, B, T, tm, c0 };
  handles(c, cv, H, w);
}

function dragStrobe(id, x, y, g, layer, set) {
  const t = clamp(((x - g.A.l) / g.A.w) * g.T, 1e-3, g.T);
  const tm = g.tm;
  if (id === "D") set("duration", clamp(t, 0.005, 0.5));
  else if (id === "P") set("speed", tm.sync ? clamp(Math.round((4 * tm.bars * tm.beat) / t), 1, 30) : clamp(1 / (t * tm.tempo), 0.1, 30));
  else if (id === "B") set("width", clamp(2 * Math.abs((x - g.B.l) / g.B.w - g.c0), 0.01, 1));
}

// ---------- Farbverlauf ----------

function drawGradient(cv, layer, li) {
  const { c, w, h } = prepare(cv, false);
  const A = { l: 14, t: 14, w: w - 28, h: h - 80 };
  const { p, ph } = live(layer, li);
  const cols = (layer.colors && layer.colors.length ? layer.colors : ["#000000"]).map(hexRgb);
  strip(c, A, Math.max(40, Math.round(A.w / 2)), (x) => gradientRgb(directionU(x, p.direction), p, ph, cols));
  const H = [];
  if (p.direction === "forward" || p.direction === "backward") {
    for (let r = 1; r < layer.repeat; r++) {
      const xx = A.l + (r / layer.repeat) * A.w;
      dashed(c, xx, A.t, xx, A.t + A.h, "rgba(255,255,255,.45)");
    }
  }
  H.push({ id: "R", x: A.l + Math.min(1, 1 / layer.repeat) * A.w, y: A.t + A.h + 12, lbl: `${fmt(layer.repeat, 1)}× wiederholt`, ly: 0 });
  const y0 = h - 24;
  layer.colors.forEach((hex, k) => {
    c.fillStyle = hex;
    c.fillRect(A.l + k * 28, y0, 22, 14);
    c.strokeStyle = tok("--line-strong");
    c.strokeRect(A.l + k * 28 + 0.5, y0 + 0.5, 22, 14);
  });
  const move = Math.abs(p.speed) < 1e-4 ? "steht still" : `wandert ${fmt(p.speed)} Röhrenlängen/s`;
  label(c, `${move} · ${layer.wrap ? "nahtlos" : "hin und zurück"}`, A.l + layer.colors.length * 28 + 6, y0 + 7);
  cv._g = { A };
  handles(c, cv, H, w);
}

function dragGradient(id, x, y, g, layer, set) {
  if (id === "R") set("repeat", clamp(1 / Math.max((x - g.A.l) / g.A.w, 0.1), 0.1, 10));
}

/** Im Balken waagrecht ziehen = Position (offset). */
function offsetDrag(cv, layer, set) {
  let x0 = null, o0 = 0;
  const inBar = (e) => {
    const g = cv._g, r = cv.getBoundingClientRect();
    const y = e.clientY - r.top;
    return g && y >= g.A.t && y <= g.A.t + g.A.h;
  };
  cv.addEventListener("pointerdown", (e) => {
    if (cv._act || !inBar(e)) return;
    x0 = e.clientX;
    o0 = layer.offset;
    cv._act = "O";
    cv.setPointerCapture(e.pointerId);
    e.preventDefault();
  });
  cv.addEventListener("pointermove", (e) => {
    if (x0 == null) {
      if (!cv._act && !cv._hov && inBar(e)) cv.style.cursor = "ew-resize";
      return;
    }
    set("offset", mod(o0 - ((e.clientX - x0) / cv._g.A.w) * layer.repeat, 1));
  });
  const end = () => { if (x0 != null) { x0 = null; cv._act = null; } };
  cv.addEventListener("pointerup", end);
  cv.addEventListener("pointercancel", end);
}

// ---------- Scanner ----------

/** Wo auf der Röhre (0..1) die Ebene die Stelle u sieht (Umkehrung von directionU, bei Mitte die hintere Hälfte). */
function posOf(u, direction) {
  if (direction === "backward") return 1 - u;
  if (direction === "center_out") return (1 + u) / 2;
  if (direction === "center_in") return u / 2;
  return u;
}

function heat(cv, key, cw, rh, fn, col) {
  if (cv._heat && cv._heatKey === key) return cv._heat;
  const off = document.createElement("canvas");
  off.width = cw;
  off.height = rh;
  const o = off.getContext("2d");
  const img = o.createImageData(cw, rh);
  for (let y = 0; y < rh; y++) {
    for (let x = 0; x < cw; x++) {
      const a = fn(x / (cw - 1), y / (rh - 1));
      const j = (y * cw + x) * 4;
      img.data[j] = 255 * col[0] * a;
      img.data[j + 1] = 255 * col[1] * a;
      img.data[j + 2] = 255 * col[2] * a;
      img.data[j + 3] = 255;
    }
  }
  o.putImageData(img, 0, 0);
  cv._heat = off;
  cv._heatKey = key;
  return off;
}

function drawScanner(cv, layer, li) {
  const { c, w, h } = prepare(cv, false);
  const B = { l: 14, t: 14, w: w - 28, h: 22 };
  const A = { l: 14, t: 66, w: w - 28, h: h - 100 };
  const col = hexRgb(layer.color);
  const { p, ph, fd } = live(layer, li);
  const sign = (layer.speed ?? 0) >= 0 ? 1 : -1;
  const n = 160, U = tubeU(n, p.direction);
  strip(c, B, n, (x, i) => col.map((v) => v * scannerAlpha(U[i], p, ph, fd || ((p.speed ?? 0) >= 0 ? 1 : -1))));
  label(c, "auf der Röhre, live", B.l, B.t + B.h + 14);

  // Weg über einen Durchgang: Zeit nach rechts, Röhre von oben (Anfang) nach unten (Ende)
  const key = [layer.width, layer.tail, layer.count, sign, layer.color, layer.direction].join("|");
  const img = heat(cv, key, 160, 48, (t, pos) => scannerAlpha(directionU(pos, layer.direction), layer, t, sign), col);
  c.imageSmoothingEnabled = true;
  c.drawImage(img, A.l, A.t, A.w, A.h);
  frame(c, A);
  const X = (t) => A.l + t * A.w, Y = (pos) => A.t + pos * A.h;
  const tNow = mod(ph, 1);
  c.strokeStyle = tok("--accent-2");
  c.lineWidth = 2;
  c.beginPath(); c.moveTo(X(tNow), A.t); c.lineTo(X(tNow), A.t + A.h); c.stroke();
  c.lineWidth = 1;
  label(c, `ein Durchgang (hin und zurück) · ${fmt(Math.abs(layer.speed ?? 0))} pro Sekunde`, A.l, A.t + A.h + 14);
  // Griffe an der Stelle, wo das Licht am schnellsten ist (Mitte des ersten Wegs)
  const t0 = 0.25;
  const half = layer.direction === "center_out" || layer.direction === "center_in" ? 0.5 : 1;   // Mitte gespiegelt
  const hd = (t) => posOf(scannerHead(t), layer.direction);
  const t1 = t0 - 0.12 * layer.tail * sign;
  const H = [
    { id: "W", x: X(t0), y: Y(clamp(hd(t0) + (layer.width / 2) * half, 0, 1)), lbl: "Breite" },
    { id: "T", x: X(mod(t1, 1)), y: Y(hd(t1)), lbl: "Schweif", left: sign > 0 },
  ];
  cv._g = { A, sign, mid: hd(t0), half };
  handles(c, cv, H, w);
}

function dragScanner(id, x, y, g, layer, set) {
  if (id === "W") set("width", clamp((2 * Math.abs((y - g.A.t) / g.A.h - g.mid)) / g.half, 0.01, 0.5));
  else if (id === "T") set("tail", clamp(((0.25 - (x - g.A.l) / g.A.w) * g.sign) / 0.12, 0, 1));
}

// ---------- Pulsringe ----------

/** Ringe gerade jetzt als [Alter in s, Nummer]: vom Entwurf, ohne Vorschau aus den Impulsen der einfachen Uhr. */
function ringsNow(layer, L, s) {
  if (L && L.v && Array.isArray(L.v.r)) return L.v.r;
  if (!s || s.live) return [];
  const out = [];
  if (layer.trigger === "time") {
    const t = s.at / 1000, r = layer.rate;
    for (let j = 0; j < 16; j++) {
      const age = mod(t * r, 1) / r + j / r;
      if (age > layer.life) break;
      out.push([age, Math.floor(t * r) - j]);
    }
    return out;
  }
  for (const hs of feed.hist) {
    const age = (s.at - hs.at) / 1000;
    if (age < 0 || age > layer.life || !hs.ctx || !(hs.ctx.trig || []).includes(layer.trigger)) continue;
    out.push([age, Math.round(hs.at / 7) & 0xffff]);
  }
  return out.slice(-16);
}

function drawRipple(cv, layer, li, specOf) {
  const { c, w, A, B } = prepare(cv, true);
  const cols = (layer.colors && layer.colors.length ? layer.colors : ["#ffffff"]).map(hexRgb);
  const Tm = cv._act && cv._T ? cv._T : Math.max(layer.life * 1.25, 0.5);
  cv._T = Tm;
  const X = (r) => A.l + r * A.w, Y = (age) => A.t + (age / Tm) * A.h;
  const key = [layer.speed, layer.width, layer.life, Tm, layer.colors[0]].join("|");
  const img = heat(cv, key, 120, 60, (r, a) => {
    const age = a * Tm;
    return Math.exp(-(((r - age * layer.speed) / Math.max(layer.width, 1e-4)) ** 2)) * Math.max(0, 1 - age / layer.life);
  }, cols[0]);
  c.imageSmoothingEnabled = true;
  c.drawImage(img, A.l, A.t, A.w, A.h);
  frame(c, A);
  label(c, "0 s", A.l - 6, A.t + 6, "right");
  label(c, `${fmt(Tm, 1)} s`, A.l - 6, A.t + A.h - 6, "right");
  label(c, "ein Ring · Abstand vom Ursprung", A.l, A.t + A.h + 14);
  const tm = layer.life * 0.5;
  const H = [
    { id: "S", x: X(Math.min(1, tm * layer.speed)), y: Y(tm), lbl: "Tempo" },
    { id: "L", x: X(Math.min(1, layer.life * layer.speed)), y: Y(layer.life), lbl: `${fmt(layer.life)} s` },
    { id: "W", x: X(layer.width), y: A.t + 10, lbl: "Breite" },
  ];
  dashed(c, A.l, Y(layer.life), A.l + A.w, Y(layer.life), tok("--warn"));

  const { s, L, p, at } = live(layer, li);
  const late = (at && at.clk && at.clk[li]) || 0;
  const rings = ringsNow(layer, L, s).map(([age, k]) => [age - late, k]).filter(([age]) => age >= 0 && age <= p.life).slice(-16);
  const seed = at ? at.seed : pickDevice().seed;
  const n = 160, U = tubeU(n, p.direction);
  frame(c, B);
  const bw = B.w / n;
  for (let i = 0; i < n; i++) {
    const { a, ring } = rippleAt(U[i], p, rings, seed);
    if (a < 0.01) continue;
    c.fillStyle = css(cols[mod(ring, cols.length)], 0.85);
    c.fillRect(B.l + i * bw, B.t + (1 - a) * B.h, bw + 0.6, a * B.h);
  }
  const trig = ((specOf("trigger") || {}).labels || {})[layer.trigger] || layer.trigger;
  label(c, `live · ${rings.length} ${rings.length === 1 ? "Ring" : "Ringe"} · Auslöser ${trig}`, B.l, B.t + B.h + 14);
  cv._g = { A, Tm };
  handles(c, cv, H, w);
}

function dragRipple(id, x, y, g, layer, set) {
  const r = clamp((x - g.A.l) / g.A.w, 0, 1), age = clamp(((y - g.A.t) / g.A.h) * g.Tm, 0, g.Tm);
  if (id === "S") set("speed", clamp(r / (layer.life * 0.5), 0.05, 8));
  else if (id === "L") set("life", clamp(age, 0.1, 5));
  else if (id === "W") set("width", clamp(r, 0.01, 0.5));
}

// ---------- Baustein für die Ebenen-Karte ----------

const DRAW = { wave: drawWave, chase: drawChase, strobe: drawStrobe, gradient: drawGradient, scanner: drawScanner, ripple: drawRipple };
const DRAG = { wave: dragWave, chase: dragChase, strobe: dragStrobe, gradient: dragGradient, scanner: dragScanner, ripple: dragRipple };

/**
 * Formbild für eine Ebene. li() = aktuelle Nummer der Ebene im Effekt, specOf(k) = Feldbeschreibung (Grenzen, Schritt),
 * onChange(k) nach jedem Ziehen (Felder nachziehen, Entwurf schicken).
 */
export function shapeView(layer, li, specOf, onChange) {
  const gen = layer.generator;
  const box = document.createElement("div");
  box.className = "fshape";
  box.innerHTML = `
    <div class="fshape-head small"><b>Formbild · ${NAME[gen]}</b><span class="muted">${HINT[gen]}</span></div>
    <canvas class="fshape-canvas" data-shape="${gen}" role="img" aria-label="Formbild ${NAME[gen]}: Form der Ebene mit Griffen, daneben live auf der Röhre. Die Werte lassen sich auch in den Feldern oben einstellen."></canvas>`;
  const cv = box.querySelector("canvas");

  const set = (k, v) => {
    const spec = specOf(k) || {};
    const step = stepOf(spec);
    const dec = Math.max(0, Math.ceil(-Math.log10(step) - 1e-9));
    v = +clamp(Math.round(v / step) * step, spec.minimum ?? -Infinity, spec.maximum ?? Infinity).toFixed(dec);
    if (layer[k] === v) return;
    layer[k] = v;
    onChange(k);
  };
  grabbable(cv, (id, x, y) => {
    if (cv._g) DRAG[gen](id, x, y, cv._g, layer, set);
  }, () => { cv._T = 0; cv._span = 0; });
  if (gen === "gradient") offsetDrag(cv, layer, set);
  addDrawer(cv, () => DRAW[gen](cv, layer, li(), specOf));
  return box;
}
