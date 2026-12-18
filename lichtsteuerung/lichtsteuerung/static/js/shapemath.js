// Rechnungen für die Formbilder (fxshape.js): dieselben Formeln wie die Ebenen-Arten in effects/render.py,
// damit das Bild „auf der Röhre“ genau das zeigt, was die Lampen bekommen. Ohne DOM, per node getestet
// (tests/test_fxshape_js.py).

import { directionU, paletteAt } from "./formula.js";

export const mod = (v, m) => ((v % m) + m) % m;
/** 0 → 1 → 0 mit Periode 2, wie triangle() in render.py. */
export const tri = (x) => 1 - Math.abs(mod(x, 2) - 1);
const clamp01 = (v) => Math.min(1, Math.max(0, v));

/** Pseudozufall wie hash01(ix, iy, seed) in render.py (nicht der aus formula.js). */
export function hash3(ix, iy, seed) {
  let h = (Math.imul(ix, 374761393) + Math.imul(iy, 668265263) + Math.imul(seed, 1442695041)) >>> 0;
  h = Math.imul(h ^ (h >>> 13), 1274126177) >>> 0;
  h = (h ^ (h >>> 16)) >>> 0;
  return h / 4294967296;
}

/** Positionen 0..1 entlang der Röhre (n Pixel) und was die Ebene je nach Richtung daraus macht. */
export function tubeU(n, direction) {
  const out = new Float64Array(n);
  for (let i = 0; i < n; i++) out[i] = directionU(n > 1 ? i / (n - 1) : 0, direction);
  return out;
}

// ---------- Welle ----------

/** Helligkeit einer Welle an Stelle x (in Wellen, 0 = Spitze). */
export function waveLevel(x, width, softness, min) {
  const s = 0.5 + 0.5 * Math.cos(2 * Math.PI * x);
  const thr = 1 - width, half = softness * 0.5;
  let lvl;
  if (half < 1e-3) lvl = s >= thr ? 1 : 0;
  else {
    const lo = thr - half, hi = Math.min(1, thr + half);
    lvl = clamp01((s - lo) / (hi - lo));
  }
  return min + (1 - min) * lvl;
}

export const waveAlpha = (u, p, ph) => waveLevel(u * p.waves - ph, p.width, p.softness, p.min);

/** Abstand von der Spitze (in Wellen), an dem die Welle auf Höhe s der Kosinus-Kurve liegt. */
export const waveAt = (s) => Math.acos(Math.min(1, Math.max(-1, 2 * s - 1))) / (2 * Math.PI);

// ---------- Lauflicht ----------

/** Helligkeit eines Lichts mit Kopf bei head und Schweif dahinter, wie comet() in render.py. */
export function comet(u, head, length, tail, sign, wrap, px) {
  const d = wrap ? mod((head - u) * sign, 1) : (head - u) * sign;
  const solid = length * (1 - tail);
  const behind = d <= solid ? 1 : 1 - (d - solid) / Math.max(length - solid, 1e-6);
  const lvl = d >= 0 && d < length ? behind : 0;
  const ahead = wrap ? mod(1 - d, 1) : -d;
  return Math.max(lvl, ahead >= 0 && ahead < px ? 1 - ahead / px : 0);
}

/** dir: Seite des Schweifs (1 wie bisher, -1 nach „Richtung wechseln bei“ umgedreht). */
export function chaseAlpha(u, p, ph, n, dir = 1) {
  const px = 1 / Math.max(n - 1, 1);
  const count = Math.max(1, Math.trunc(p.count));
  let a = 0;
  for (let j = 0; j < count; j++) {
    const base = ph + j / count;
    if (p.bounce) {
      const sign = mod(base, 2) < 1 ? 1 : -1;
      a = Math.max(a, comet(u, tri(base), p.length, p.tail, sign * dir, false, px));
    } else {
      a = Math.max(a, comet(u, mod(base, 1), p.length, p.tail, dir, true, px));
    }
  }
  return clamp01(a);
}

// ---------- Scanner ----------

export const TRAIL_SAMPLES = 10;
/** Position des Lichts bei Phase ph: bremst an den Enden. */
export const scannerHead = (ph) => 0.5 - 0.5 * Math.cos(Math.PI * tri(2 * ph));

export function scannerAlpha(u, p, ph, sign = 1) {
  const count = Math.max(1, Math.trunc(p.count));
  const back = 0.12 * p.tail;
  const size = Math.max(p.width * 0.6, 1e-4);
  let a = 0;
  for (let j = 0; j < count; j++) {
    for (let k = 0; k < (p.tail > 0 ? TRAIL_SAMPLES : 1); k++) {
      const head = scannerHead(ph + j / count - back * k / TRAIL_SAMPLES * sign);
      const w = (1 - k / TRAIL_SAMPLES) ** 2;
      a = Math.max(a, Math.exp(-(((u - head) / size) ** 2)) * w);
    }
  }
  return clamp01(a);
}

// ---------- Farbverlauf ----------

/** Farbe im Verlauf, wie palette() in render.py. cols: [[r,g,b] 0..1]. */
export function paletteRgb(cols, x, wrap) {
  const k = cols.length;
  if (k === 1) return cols[0];
  if (wrap) return paletteAt(cols, x);
  const v = clamp01(x) * (k - 1);
  const i0 = Math.min(Math.floor(v), k - 2), f = v - i0;
  const a = cols[i0], b = cols[i0 + 1];
  return [a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f, a[2] + (b[2] - a[2]) * f];
}

export function gradientRgb(u, p, ph, cols) {
  const x = u * p.repeat + p.offset - ph;
  return paletteRgb(cols, p.wrap ? mod(x, 1) : tri(x), p.wrap);
}

// ---------- Strobo ----------

/** Streifen eines Blitzes (gleichmäßig verteilt), wie Strobe.render mit random = aus. */
export function strobeAlpha(u, p) {
  const count = Math.min(20, Math.max(1, Math.round(p.count)));
  const width = Math.min(1, Math.max(0.01, p.width)), half = width / 2;
  const core = half * (1 - Math.min(1, Math.max(0, p.blur)));
  let a = 0;
  for (let j = 0; j < count; j++) {
    const d = Math.abs(u - (j + 0.5) / count);
    let v;
    if (half - core < 1e-6) v = d <= half ? 1 : 0;
    else { const x = clamp01((half - d) / (half - core)); v = x * x * (3 - 2 * x); }
    a = Math.max(a, v);
  }
  return a;
}

// ---------- Pulsringe ----------

/** Ursprung von Ring k auf einem Gerät (seed), wie Ripple.render. */
export function rippleOrigin(origin, k, seed) {
  if (origin === "center") return 0.5;
  if (origin === "start") return 0;
  if (origin === "end") return 1;
  return hash3(k, 5, seed);
}

/** Helligkeit und Ring-Nummer an Stelle u. rings: [[Alter in s, Nummer]]. */
export function rippleAt(u, p, rings, seed) {
  let a = 0, ring = -1;
  for (const [age, k] of rings) {
    const fade = Math.max(0, 1 - age / p.life);
    const o = rippleOrigin(p.origin, k, seed);
    const v = Math.exp(-(((Math.abs(u - o) - age * p.speed) / Math.max(p.width, 1e-4)) ** 2)) * fade;
    if (v > a) { a = v; ring = k; }
  }
  return { a: clamp01(a), ring };
}
