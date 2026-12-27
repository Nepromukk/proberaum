// Grafiken im Effekt-Editor: Formel-Graph (Kurve und Zeitspur), Hüllkurve mit Griffen, Live-Verlauf einer
// Modulation und der Live-Punkt am Regler. Die Werte kommen vom Entwurf auf dem Server („dinfo“, ca. 20 pro
// Sekunde, nur mit 3D-Vorschau). Ohne Vorschau läuft eine einfache Uhr ohne Musik, damit Formeln sich trotzdem bewegen.

import { $, $$, clamp, esc, icon, store } from "./core.js";
import { compile, deviceSeed, directionU, finite, hash01, paletteAt, slots } from "./formula.js";

const fract = (v) => v - Math.floor(v);

// ---------- Quellen ----------

export const TRIGGERS = new Set(["beat", "bar", "drop", "kick_hit", "snare_hit", "hihat_on", "vocal_on"]);

/** Art einer Modulations-Quelle: Pegel, Impuls, Abschnitt, Schwingung oder Fader (für Farbe und Hüllkurve). */
export function sourceKind(src) {
  if (TRIGGERS.has(src)) return "imp";
  if (src.startsWith("sec_") || src === "buildup") return "sec";
  if (src === "lfo" || src === "random") return "lfo";
  if (/^fader\d$/.test(src)) return "fader";
  return "band";
}

// ---------- Farben aus dem Designsystem (style.css) ----------

let tokens = null;
export function tok(name) {
  if (!tokens) tokens = new Map();
  if (!tokens.has(name)) tokens.set(name, getComputedStyle(document.documentElement).getPropertyValue(name).trim() || "gray");
  return tokens.get(name);
}
const srcColor = (src) => tok(`--src-${sourceKind(src)}`);

/** Farbe als rgba() mit Deckung a (Token sind #rrggbb). */
function rgba(color, a) {
  const m = /^#([0-9a-f]{2})([0-9a-f]{2})([0-9a-f]{2})$/i.exec(color);
  if (!m) return color;
  return `rgba(${parseInt(m[1], 16)},${parseInt(m[2], 16)},${parseInt(m[3], 16)},${a})`;
}
const rgbCss = (c, k = 1) => `rgb(${Math.round(255 * clamp(c[0] * k, 0, 1))},${Math.round(255 * clamp(c[1] * k, 0, 1))},${Math.round(255 * clamp(c[2] * k, 0, 1))})`;
const hexRgb = (h) => [parseInt(h.slice(1, 3), 16) / 255, parseInt(h.slice(3, 5), 16) / 255, parseInt(h.slice(5, 7), 16) / 255];

const SECTION_TOKEN = { drop: "--accent", buildup: "--warn", breakdown: "--info", quiet: "--muted", normal: "--line-strong", silence: "--line" };
const SECTION_NAME = { drop: "Drop", buildup: "Build-up", breakdown: "Breakdown", quiet: "ruhig", normal: "normal", silence: "Stille" };

// ---------- Canvas-Hilfen ----------

export function fit(cv) {
  const r = cv.getBoundingClientRect();
  const d = window.devicePixelRatio || 1;
  const w = Math.max(1, Math.round(r.width * d)), h = Math.max(1, Math.round(r.height * d));
  if (cv.width !== w || cv.height !== h) { cv.width = w; cv.height = h; }
  const c = cv.getContext("2d");
  c.setTransform(d, 0, 0, d, 0, 0);
  return { c, w: r.width, h: r.height };
}

export function label(c, txt, x, y, align = "left", color = tok("--muted")) {
  c.font = `12px ${tok("--mono")}`;
  c.fillStyle = color;
  c.textAlign = align;
  c.textBaseline = "middle";
  c.fillText(txt, x, y);
}

export function square(c, x, y, color, active) {
  c.fillStyle = active ? color : tok("--bg");
  c.strokeStyle = color;
  c.lineWidth = 2;
  c.fillRect(x - 6, y - 6, 12, 12);
  c.strokeRect(x - 6, y - 6, 12, 12);
  c.lineWidth = 1;
}

/** Griffe auf einer Zeichenfläche: cv._h = [{id, x, y}], onDrag(id, x, y) beim Ziehen, onDone() danach. */
export function grabbable(cv, onDrag, onDone) {
  cv.addEventListener("pointerdown", (e) => {
    const r = cv.getBoundingClientRect(), x = e.clientX - r.left, y = e.clientY - r.top;
    const rad = e.pointerType === "touch" ? 24 : 14;
    let best = null, bd = 1e9;
    for (const hd of cv._h || []) {
      const d = Math.hypot(hd.x - x, hd.y - y);
      if (d < rad && d < bd) { bd = d; best = hd; }
    }
    if (!best) return;
    e.preventDefault();
    e.stopPropagation();
    cv.setPointerCapture(e.pointerId);
    cv._act = best.id;
    const mv = (ev) => { const rr = cv.getBoundingClientRect(); onDrag(best.id, ev.clientX - rr.left, ev.clientY - rr.top); };
    const up = () => {
      cv._act = null;
      cv.removeEventListener("pointermove", mv);
      cv.removeEventListener("pointerup", up);
      cv.removeEventListener("pointercancel", up);
      if (onDone) onDone();
    };
    cv.addEventListener("pointermove", mv);
    cv.addEventListener("pointerup", up);
    cv.addEventListener("pointercancel", up);
  });
  cv.addEventListener("pointermove", (e) => {
    if (cv._act) return;
    const r = cv.getBoundingClientRect(), x = e.clientX - r.left, y = e.clientY - r.top;
    cv._hov = null;
    for (const hd of cv._h || []) if (Math.hypot(hd.x - x, hd.y - y) < 14) cv._hov = hd.id;
    cv.style.cursor = cv._hov ? "grab" : "";
  });
  cv.addEventListener("pointerleave", () => { cv._hov = null; });
}

// ---------- Live-Werte ----------

const HIST_MS = 20000;
const HIST_MAX = 2400;   // Obergrenze an Einträgen (Zeitlupe hält ältere Werte länger)
/** Verlauf der letzten 20 s: {at (ms), live, ctx: {lv, sec, bu, beat, bpm, fad, trig}, fx: {brightness, speed, m},
 *  layers: [{p, m, ph, v}], dl: Ebenen eines Geräts (engine.device_layers), frames: Vorschau-Bilder {Gerät: RGB}} */
export const feed = { hist: [], lastLive: -1e9, frames: null };
let getEffect = () => null;
let getDevices = () => [];
let onDevice = () => {};
let syncBars = { "1/8": 0.125, "1/4": 0.25, "1/2": 0.5, 1: 1, 2: 2, 4: 4, 8: 8, 16: 16 };

/** Takte je Sync-Wahl (z. B. „1/4“ → 0.25). */
export const syncBarsOf = (sync) => syncBars[sync] || 1;

export function configure({ effect, devices, catalog, device }) {
  if (effect) getEffect = effect;
  if (devices) getDevices = devices;
  if (device) onDevice = device;
  if (catalog && catalog.sync_bars) syncBars = catalog.sync_bars;
}

// ---------- Wiedergabe: live, eingefroren oder Zeitlupe (nur Anzeige, nie die Lampen) ----------

/** mode: "live" | "frozen" | "slow". head = gezeigte Zeit (ms) beim Einfrieren, rec0/real0 = Start der Zeitlupe. */
export const clock = { mode: "live", head: 0, rec0: 0, real0: 0, rate: 0.25, at: 0 };

/** Zeit (ms, wie performance.now), die gerade angezeigt wird. */
export function viewNow() {
  const now = performance.now();
  if (clock.mode === "frozen") return clock.head;
  if (clock.mode === "slow") return Math.min(now, clock.rec0 + (now - clock.real0) * clock.rate);
  return now;
}

export function setPlayback(mode) {
  const t = viewNow();
  if (mode === "frozen") { clock.head = clock.mode === "frozen" ? clock.head : (feed.hist.length ? sampleAt(t).at : t); clock.at = clock.head; }
  else if (mode === "slow") { clock.rec0 = t; clock.real0 = performance.now(); }
  clock.mode = mode;
}

/** Eingefroren: ein Bild vor (+1) oder zurück (-1) im Verlauf. */
export function stepFrame(dir) {
  const h = feed.hist;
  if (clock.mode !== "frozen" || !h.length) return;
  let k = h.findIndex((s) => s.at >= clock.head);
  if (k < 0) k = h.length - 1;
  if (h[k].at > clock.head && dir > 0) k -= 1;
  clock.head = h[clamp(k + dir, 0, h.length - 1)].at;
}

function trim(now) {
  const h = feed.hist;
  const cut = Math.min(now, viewNow()) - HIST_MS;
  let k = 0;
  while (k < h.length && (h[k].at < cut || h.length - k > HIST_MAX)) k++;
  if (k) h.splice(0, k);
}

/** Vorschau-Bilder des Entwurfs (WebSocket „dframes“): kommen kurz vor „dinfo“ und landen mit ihm im Verlauf. */
export function pushFrames(frames) { feed.frames = frames; }

/** Neue Werte vom Server (WebSocket „dinfo“). Eingefroren wird nichts aufgenommen. */
export function pushInfo(d) {
  const now = performance.now();
  // Lücke zur einfachen Uhr: die alten Werte passen nicht mehr zusammen
  if (!isLive() && clock.mode === "live") feed.hist = [];
  feed.lastLive = now;
  if (clock.mode === "frozen") return;
  feed.hist.push({ at: now, live: true, frames: feed.frames, ...d });
  trim(now);
}

export const isLive = () => performance.now() - feed.lastLive < 800;
export const latest = () => (clock.mode === "live" ? feed.hist[feed.hist.length - 1] || null : sampleAt(viewNow()));

/** Vorschau-Bilder, die gerade zu zeigen sind (live: die neuesten). */
export function framesNow() {
  if (clock.mode === "live") return store.dframes;
  const s = sampleAt(viewNow());
  return (s && s.frames) || store.dframes;
}

/** Wert zur Zeit ms (der letzte davor). */
export function sampleAt(ms) {
  const h = feed.hist;
  if (!h.length) return null;
  let lo = 0, hi = h.length - 1;
  if (ms >= h[hi].at) return h[hi];
  if (ms <= h[0].at) return h[0];
  while (hi - lo > 1) {
    const mid = (lo + hi) >> 1;
    if (h[mid].at <= ms) lo = mid; else hi = mid;
  }
  return h[lo];
}

// Ohne Vorschau: Uhr mit 120 BPM, ohne Pegel. Phasen laufen mit dem Tempo der Ebenen wie im Programm.
function simTick(now) {
  const e = getEffect();
  if (!e || clock.mode === "frozen") return;
  const prev = latest();
  if (prev && now - prev.at < 50) return;
  if (prev && prev.live) feed.hist = [];
  const p = feed.hist.length ? latest() : null;
  const dt = p ? Math.min(0.25, (now - p.at) / 1000) : 0;
  const bpm = 120;
  const beat = (p ? p.ctx.beat : 0) + dt * bpm / 60;
  const trig = [];
  if (p && Math.floor(beat) > Math.floor(p.ctx.beat)) {
    trig.push("beat");
    if (Math.floor(beat) % 4 === 0) trig.push("bar");
  }
  const tempo = e.speed ?? 1;
  const layers = e.layers.map((l, i) => {
    const pl = (p && p.layers[i]) || {};
    const sp = l.speed ?? 0;
    const ph = l.sync && l.sync !== "free" ? Math.sign(sp) * beat / (4 * (syncBars[l.sync] || 1)) : (pl.ph ?? 0) + dt * tempo * sp;
    const v = l.generator === "formula" ? {
      sec: ((pl.v && pl.v.sec) || 0) + dt,
      kick: trig.includes("beat") ? 1 : Math.max(0, ((pl.v && pl.v.kick) || 0) - dt / 0.25), drop: 0,
    } : undefined;
    return { p: {}, m: (l.mods || []).map(() => [0, 0]), ph, v };
  });
  feed.hist.push({ at: now, live: false, ctx: { lv: {}, sec: "", bu: 0, beat, bpm, fad: [0, 0, 0, 0], trig },
    fx: { brightness: e.brightness ?? 1, speed: tempo, m: (e.mods || []).map(() => [0, 0]) }, layers });
  trim(now);
}

// ---------- Zeichen-Schleife ----------

const drawers = new Set();
let running = false;
let activeFn = () => true;

/** Zeichnet fn(now) in jedem Bild, solange el im Dokument und sichtbar ist. */
export function addDrawer(el, fn) {
  drawers.add({ el, fn });
}

export function startLoop(isActive) {
  activeFn = isActive;
  if (running) return;
  running = true;
  let last = 0;
  const tick = (now) => {
    requestAnimationFrame(tick);
    if (!activeFn() || document.hidden) return;
    if (now - last < 30) return;   // etwa 30 Bilder pro Sekunde reichen
    last = now;
    if (!isLive()) simTick(now);
    for (const d of drawers) {
      if (!d.el.isConnected) { drawers.delete(d); continue; }
      if (!d.el.offsetParent) continue;
      try { d.fn(now); } catch (err) { console.error("Grafik", err); drawers.delete(d); }
    }
  };
  requestAnimationFrame(tick);
}

// ---------- Formel-Graph ----------

const view = { mode: "kurve", x0: -0.02, x1: 1.02, span: 4, back: 0, colorLine: false, dev: "" };
const pinsOf = new WeakMap();   // Ebene → {Name: {v, lo, hi}}
const compiled = new WeakMap(); // Ebene → übersetzte Formeln

const PIN_RANGE = { bpm: [60, 200] };
const ROW_VARS = new Set(["x", "i", "n", "rnd", "dev"]);   // ändern sich pro Pixel oder Gerät, nicht festhaltbar

function formulasOf(layer) {
  let c = compiled.get(layer);
  if (!c || c.color !== layer.color || c.bright !== layer.bright) {
    const fc = compile(layer.color), fb = compile(layer.bright);
    const idx = (f, n) => (f.ok ? f.names.indexOf(n) : -1);
    c = { color: layer.color, bright: layer.bright, fc, fb,
      ix: { cx: idx(fc, "x"), ci: idx(fc, "i"), cr: idx(fc, "rnd"), bx: idx(fb, "x"), bi: idx(fb, "i"), br: idx(fb, "rnd") } };
    compiled.set(layer, c);
  }
  return c;
}

function usedVars(c) {
  const s = new Set();
  for (const f of [c.fc, c.fb]) if (f.ok) for (const n of f.names) if (!ROW_VARS.has(n)) s.add(n);
  return [...s];
}

/** Stelle des Geräts im Effekt bei „Mehrere Geräte“ (where in render.py): Stelle = a + b · u, Pixelzahl n, Zufall seed,
 *  Versatz je Ebene (ph Phase, clk Uhr), in Sekunden und Beats. null bei „Normal“ und ohne Vorschau. */
export function placeOf(sample, dev = pickDevice()) {
  const at = sample && sample.place;   // nicht „at“: so heißt die Zeit des Werts im Verlauf
  return at && at.dev === dev.id ? at : null;
}

/** Variablen einer Formel-Ebene aus einem Wert des Verlaufs (wie Formula.update und lagged in render.py). */
function baseVars(sample, li, layer, dev) {
  const at = placeOf(sample, dev) || {};
  const c = (sample && sample.ctx) || { lv: {}, beat: 0, bu: 0, bpm: 120, fad: [0, 0, 0, 0] };
  const L = (sample && sample.layers && sample.layers[li]) || {};
  const v = L.v || {};
  const p = L.p || {};
  const fad = c.fad || [0, 0, 0, 0];
  const beat = c.beat - (at.beats || 0);
  const out = { ...c.lv, t: (L.ph ?? 0) - ((at.ph && at.ph[li]) || 0), sec: (v.sec ?? 0) - (at.sec || 0),
    beat: fract(beat), bar: fract(beat / 4), kick: v.kick ?? 0,
    drop: v.drop ?? 0, buildup: c.bu ?? 0, bpm: c.bpm ?? 120, a: p.a ?? layer.a ?? 0, b: p.b ?? layer.b ?? 0,
    f1: fad[0], f2: fad[1], f3: fad[2], f4: fad[3], n: at.n ?? dev.n, dev: hash01(0, (at.seed ?? dev.seed) + 7) };
  for (const [k, pin] of Object.entries(pinsOf.get(layer) || {})) out[k] = pin.v;
  return out;
}

/** Rechnet die Ebene für eine Zeile: liefert f(u) = [Helligkeit roh, Farbwert roh]. at: siehe placeOf. */
function rowFn(c, base, layer, dev, at) {
  const Vc = slots(c.fc, base), Vb = slots(c.fb, base);
  const { cx, ci, cr, bx, bi, br } = c.ix;
  const { a, b, n, seed } = at || { a: 0, b: 1, n: dev.n, seed: dev.seed };
  const s1 = seed + 1;
  return (q) => {
    const u = a + b * q;
    const x = directionU(u, layer.direction);
    const i = Math.round(clamp(u, 0, 1) * (n - 1));
    const r = (cr >= 0 || br >= 0) ? hash01(i, s1) : 0;
    if (cx >= 0) Vc[cx] = x;
    if (ci >= 0) Vc[ci] = i;
    if (cr >= 0) Vc[cr] = r;
    if (bx >= 0) Vb[bx] = x;
    if (bi >= 0) Vb[bi] = i;
    if (br >= 0) Vb[br] = r;
    return [finite(c.fb.fn(Vb)), finite(c.fc.fn(Vc))];
  };
}

/** Gerät für die Grafiken (Formel-Graph, Ebenen-Streifen, Lupe): gewählt oder das erste im Ziel. */
export function pickDevice() {
  const list = getDevices();
  const d = list.find((x) => x.id === view.dev) || list[0];
  return d ? { id: d.id, name: d.name || d.id, n: Math.max(2, d.pixel_count || 60), seed: deviceSeed(d.id) }
    : { id: "", name: "Röhre", n: 60, seed: 0 };
}

export function setDevice(id) {
  if (!id || id === pickDevice().id) return;
  view.dev = id;
  onDevice(id);
}

const fmt = (v, d = 2) => (Number.isFinite(v) ? v.toFixed(d) : "–");

/**
 * Formel-Graph für eine Ebene der Art „Formel“. li() = aktuelle Nummer der Ebene im Effekt.
 * Kurve: Helligkeit über die Röhre, eingefärbt mit der Farbe aus der Formel, darunter die echten Pixel.
 * Zeitspur: jede Zeile ein Moment (oben = jetzt), Takte als Linien.
 */
export function formulaGraph(layer, li) {
  const box = document.createElement("div");
  box.className = "fgraph";
  box.innerHTML = `
    <div class="fgraph-bar">
      <div class="seg" role="group" aria-label="Darstellung">
        <button type="button" class="btn small" data-gmode="kurve" aria-pressed="false" title="Helligkeit über die Röhre">Kurve</button>
        <button type="button" class="btn small" data-gmode="zeit" aria-pressed="false" title="Jede Zeile ein Moment, oben = jetzt">Zeitspur</button>
      </div>
      <button type="button" class="btn small icon" data-gz="out" title="Herauszoomen" aria-label="Herauszoomen">${icon("zoom-out")}</button>
      <button type="button" class="btn small icon" data-gz="in" title="Hineinzoomen" aria-label="Hineinzoomen">${icon("zoom-in")}</button>
      <button type="button" class="btn small" data-gz="all" title="Ganze Röhre zeigen (auch Doppelklick)">Ganze Röhre</button>
      <button type="button" class="btn small" data-gz="now" hidden>Zurück zu jetzt</button>
      <label class="check small"><input type="checkbox" data-gcol> Farbwert als Linie</label>
      <label class="fgraph-dev small" hidden><span>Gerät</span><select data-gdev aria-label="Gerät für den Graphen"></select></label>
      <span class="spacer"></span>
      <span class="fgraph-state small" data-gstate></span>
    </div>
    <canvas class="fgraph-canvas" role="img" aria-label="Formel-Graph: Helligkeit und Farbe der Ebene über die Röhre"></canvas>
    <div class="fgraph-read small mono" data-gread></div>
    <div class="fgraph-vars" data-gvars></div>
    <div class="fgraph-pins" data-gpins></div>`;
  const cv = $("canvas", box);

  const syncBar = () => {
    for (const b of $$("[data-gmode]", box)) {
      const on = b.dataset.gmode === view.mode;
      b.classList.toggle("active", on);
      b.setAttribute("aria-pressed", String(on));
    }
    $("[data-gcol]", box).checked = view.colorLine;
    $("[data-gcol]", box).closest("label").hidden = view.mode !== "kurve";
    const devs = getDevices();
    const sel = $("[data-gdev]", box);
    sel.closest("label").hidden = devs.length < 2;
    const cur = pickDevice();
    sel.innerHTML = devs.map((d) => `<option value="${esc(d.id)}" ${d.id === cur.id ? "selected" : ""}>${esc(d.name || d.id)}</option>`).join("");
  };

  const clampView = () => {
    const s = view.x1 - view.x0;
    if (view.x0 < -1) { view.x0 = -1; view.x1 = -1 + s; }
    if (view.x1 > 2) { view.x1 = 2; view.x0 = 2 - s; }
  };
  const zoomTo = (anchor, span, x0 = view.x0, x1 = view.x1) => {
    span = clamp(span, 0.03, 3);
    const f = (anchor - x0) / (x1 - x0);
    view.x0 = anchor - f * span;
    view.x1 = view.x0 + span;
    clampView();
  };
  const geom = () => {
    const r = cv.getBoundingClientRect();
    const pad = { l: 44, r: 10, t: 10, b: 32 };
    return { pad, pw: r.width - pad.l - pad.r, ph: r.height - pad.t - pad.b, r };
  };

  box.addEventListener("click", (e) => {
    const m = e.target.closest("[data-gmode]");
    if (m) { view.mode = m.dataset.gmode; syncBar(); return; }
    const z = e.target.closest("[data-gz]");
    if (z) {
      const k = z.dataset.gz;
      if (k === "all") { view.x0 = -0.02; view.x1 = 1.02; view.back = 0; }
      else if (k === "now") view.back = 0;
      else zoomTo((view.x0 + view.x1) / 2, (view.x1 - view.x0) * (k === "in" ? 0.7 : 1 / 0.7));
      return;
    }
    const chip = e.target.closest("[data-gpin]");
    if (chip) {
      const name = chip.dataset.gpin;
      const pins = pinsOf.get(layer) || {};
      if (pins[name]) delete pins[name];
      else {
        const v = Number(chip.dataset.v) || 0;
        const [lo, hi] = PIN_RANGE[name] || (["t", "sec"].includes(name) ? [Math.floor(v) - 4, Math.floor(v) + 4] : [0, 1]);
        pins[name] = { v: clamp(v, lo, hi), lo, hi };
      }
      pinsOf.set(layer, pins);
      renderPins();
      return;
    }
    const un = e.target.closest("[data-gunpin]");
    if (un) {
      const pins = pinsOf.get(layer) || {};
      delete pins[un.dataset.gunpin];
      renderPins();
    }
  });
  box.addEventListener("change", (e) => {
    if (e.target.matches("[data-gcol]")) view.colorLine = e.target.checked;
    if (e.target.matches("[data-gdev]")) setDevice(e.target.value);
  });
  box.addEventListener("input", (e) => {
    const s = e.target.closest("[data-gpinv]");
    if (!s) return;
    const pins = pinsOf.get(layer) || {};
    const pin = pins[s.dataset.gpinv];
    if (pin) {
      pin.v = parseFloat(s.value);
      const out = $(`[data-gpinout="${s.dataset.gpinv}"]`, box);
      if (out) out.textContent = fmt(pin.v);
    }
  });

  // Ziehen = verschieben, Mausrad oder zwei Finger = zoomen (Umschalt + Rad in der Zeitspur = Zeitraum)
  const ptr = new Map();
  let lastPt = null, pinch = null, hover = null;
  cv.addEventListener("pointerdown", (e) => {
    cv.setPointerCapture(e.pointerId);
    ptr.set(e.pointerId, [e.clientX, e.clientY]);
    lastPt = [e.clientX, e.clientY];
    if (ptr.size === 2) {
      const [a, b] = [...ptr.values()];
      pinch = { d: Math.abs(a[0] - b[0]) || 1, x0: view.x0, x1: view.x1, mid: (a[0] + b[0]) / 2 };
    }
  });
  cv.addEventListener("pointermove", (e) => {
    const g = geom();
    hover = [e.clientX - g.r.left, e.clientY - g.r.top];
    if (!ptr.has(e.pointerId)) return;
    ptr.set(e.pointerId, [e.clientX, e.clientY]);
    if (ptr.size === 2 && pinch) {
      const [a, b] = [...ptr.values()];
      const d = Math.abs(a[0] - b[0]) || 1;
      const mx = pinch.x0 + (pinch.mid - g.r.left - g.pad.l) / g.pw * (pinch.x1 - pinch.x0);
      zoomTo(mx, (pinch.x1 - pinch.x0) * pinch.d / d, pinch.x0, pinch.x1);
      return;
    }
    const dx = e.clientX - lastPt[0], dy = e.clientY - lastPt[1];
    lastPt = [e.clientX, e.clientY];
    const span = view.x1 - view.x0;
    view.x0 -= dx / g.pw * span;
    view.x1 -= dx / g.pw * span;
    clampView();
    if (view.mode === "zeit") view.back = clamp(view.back + dy / g.ph * view.span, 0, HIST_MS / 1000 - view.span);
  });
  const end = (e) => { ptr.delete(e.pointerId); if (ptr.size < 2) pinch = null; };
  cv.addEventListener("pointerup", end);
  cv.addEventListener("pointercancel", end);
  cv.addEventListener("pointerleave", () => { hover = null; });
  cv.addEventListener("wheel", (e) => {
    e.preventDefault();
    const g = geom();
    const f = Math.exp(e.deltaY * 0.0015);
    if (e.shiftKey && view.mode === "zeit") { view.span = clamp(view.span * f, 0.5, 16); return; }
    zoomTo(view.x0 + (e.clientX - g.r.left - g.pad.l) / g.pw * (view.x1 - view.x0), (view.x1 - view.x0) * f);
  }, { passive: false });
  cv.addEventListener("dblclick", () => { view.x0 = -0.02; view.x1 = 1.02; view.back = 0; });

  let varsKey = "";
  function renderVars(c, sample, dev) {
    const names = usedVars(c);
    const key = names.join(",") + "|" + Object.keys(pinsOf.get(layer) || {}).join(",");
    const vbox = $("[data-gvars]", box);
    if (key !== varsKey) {
      varsKey = key;
      const pins = pinsOf.get(layer) || {};
      vbox.innerHTML = names.length ? `<span class="small muted">In der Formel:</span>` + names.map((n) =>
        `<button type="button" class="fgraph-chip ${pins[n] ? "pinned" : ""}" data-gpin="${esc(n)}" aria-pressed="${!!pins[n]}"
          title="${pins[n] ? "Festgehalten. Antippen = loslassen" : "Antippen = auf dem jetzigen Wert festhalten (nur im Graphen)"}">
          <code>${esc(n)}</code><span class="v" data-gv="${esc(n)}"></span><span class="mb" aria-hidden="true"><i data-gb="${esc(n)}"></i></span></button>`).join("") : "";
    }
    const base = baseVars(sample, li(), layer, dev);
    for (const el of $$("[data-gv]", vbox)) {
      const n = el.dataset.gv, v = base[n] ?? 0;
      el.textContent = fmt(v);
      el.parentElement.dataset.v = String(v);
      const [lo, hi] = PIN_RANGE[n] || (["t", "sec"].includes(n) ? [Math.floor(v), Math.floor(v) + 1] : [0, 1]);
      const bar = $(`[data-gb="${n}"]`, vbox);
      if (bar) bar.style.width = `${clamp((v - lo) / ((hi - lo) || 1), 0, 1) * 100}%`;
    }
  }
  function renderPins() {
    varsKey = "";
    const pins = pinsOf.get(layer) || {};
    $("[data-gpins]", box).innerHTML = Object.entries(pins).map(([n, p]) => `<div class="fgraph-pin">
        <span class="small">festgehalten <code>${esc(n)}</code></span>
        <input type="range" min="${p.lo}" max="${p.hi}" step="${(p.hi - p.lo) / 200}" value="${p.v}" data-gpinv="${esc(n)}" aria-label="Wert für ${esc(n)}">
        <output class="mono small" data-gpinout="${esc(n)}">${fmt(p.v)}</output>
        <button type="button" class="btn small" data-gunpin="${esc(n)}">Loslassen</button></div>`).join("");
  }

  const off = document.createElement("canvas");
  let zKey = "";

  function draw(now) {
    const { c, w, h } = fit(cv);
    const { pad, pw, ph } = geom();
    const dev = pickDevice();
    const F = formulasOf(layer);
    const sample = latest();
    const live = isLive();
    $("[data-gstate]", box).textContent = live ? "live" : "ohne Musik (3D-Vorschau aus)";
    $("[data-gstate]", box).classList.toggle("on", live);
    $("[data-gz=now]", box).hidden = !(view.mode === "zeit" && view.back > 0);
    c.fillStyle = tok("--bg");
    c.fillRect(0, 0, w, h);
    const span = view.x1 - view.x0;
    const X = (u) => pad.l + (u - view.x0) / span * pw;
    // außerhalb der Röhre leicht aufgehellt
    c.fillStyle = "rgba(255,255,255,.035)";
    if (view.x0 < 0) c.fillRect(pad.l, pad.t, X(0) - pad.l, ph);
    if (view.x1 > 1) c.fillRect(X(1), pad.t, pad.l + pw - X(1), ph);
    // Raster entlang der Röhre, ab genug Platz mit Pixelnummern
    const stp = span > 1.5 ? 0.5 : span > 0.6 ? 0.25 : span > 0.25 ? 0.1 : 0.05;
    c.strokeStyle = tok("--line");
    for (let v = Math.ceil(view.x0 / stp) * stp; v <= view.x1 + 1e-9; v += stp) {
      const xx = Math.round(X(v)) + 0.5;
      c.beginPath(); c.moveTo(xx, pad.t); c.lineTo(xx, pad.t + ph); c.stroke();
      label(c, fmt(v), xx, h - 8, "center");
    }
    const pxw = pw / (span * (dev.n - 1));
    if (pxw > 16) {
      for (let i = Math.max(0, Math.ceil(view.x0 * (dev.n - 1))); i <= Math.min(dev.n - 1, Math.floor(view.x1 * (dev.n - 1))); i++) {
        if (pxw > 34 || i % 5 === 0) label(c, String(i), X(i / (dev.n - 1)), h - 22, "center", tok("--line-strong"));
      }
      label(c, "Pixel", pad.l - 6, h - 22, "right", tok("--line-strong"));
    }
    c.setLineDash([4, 3]);
    c.strokeStyle = tok("--line-strong");
    for (const v of [0, 1]) if (v >= view.x0 && v <= view.x1) { c.beginPath(); c.moveTo(X(v), pad.t); c.lineTo(X(v), pad.t + ph); c.stroke(); }
    c.setLineDash([]);
    if (!F.fc.ok || !F.fb.ok) {
      label(c, `Formel-Fehler: ${(!F.fb.ok ? F.fb.error : F.fc.error)}`, pad.l + pw / 2, pad.t + ph / 2, "center", tok("--danger"));
      $("[data-gread]", box).textContent = "";
      return;
    }
    renderVars(F, sample, dev);
    const cols = (layer.colors && layer.colors.length ? layer.colors : ["#ffffff"]).map(hexRgb);
    if (view.mode === "kurve") {
      const y0 = -0.05, y1 = 1.3;
      const Y = (v) => pad.t + (y1 - v) / (y1 - y0) * (ph - 14);
      const base0 = Y(0);
      // über 1 = abgeschnitten (schraffiert)
      c.save();
      c.beginPath(); c.rect(pad.l, pad.t, pw, Y(1) - pad.t); c.clip();
      c.strokeStyle = rgba(tok("--danger"), 0.22);
      for (let k = -h; k < w; k += 7) { c.beginPath(); c.moveTo(k, pad.t); c.lineTo(k + 40, pad.t + 40); c.stroke(); }
      c.restore();
      label(c, "über 1 = abgeschnitten", pad.l + pw / 2, pad.t + 9, "center", tok("--danger"));
      for (const v of [0, 0.5, 1]) {
        c.strokeStyle = v === 1 ? tok("--line-strong") : tok("--line");
        c.beginPath(); c.moveTo(pad.l, Math.round(Y(v)) + 0.5); c.lineTo(pad.l + pw, Math.round(Y(v)) + 0.5); c.stroke();
        label(c, v.toFixed(1), pad.l - 6, Y(v), "right");
      }
      const f = rowFn(F, baseVars(sample, li(), layer, dev), layer, dev, placeOf(sample, dev));
      const S = Math.max(2, Math.min(700, Math.floor(pw)));
      const pts = [];
      for (let k = 0; k <= S; k++) {
        const u = view.x0 + k / S * span;
        const [b, cv2] = f(u);
        pts.push([X(u), b, cv2, paletteAt(cols, cv2)]);
      }
      for (let k = 0; k < S; k++) {
        const p = pts[k], yy = Y(clamp(p[1], y0, y1));
        c.fillStyle = rgbCss(p[3], 0.32);
        c.fillRect(p[0], Math.min(yy, base0), pts[k + 1][0] - p[0] + 0.6, Math.abs(base0 - yy));
      }
      c.lineWidth = 2.5;
      for (let k = 0; k < S; k++) {
        const p = pts[k], q = pts[k + 1];
        c.strokeStyle = rgbCss(p[3].map((v) => Math.max(v, 0.25)), 1.1);
        c.beginPath(); c.moveTo(p[0], Y(clamp(p[1], y0, y1))); c.lineTo(q[0], Y(clamp(q[1], y0, y1))); c.stroke();
      }
      c.lineWidth = 1;
      if (view.colorLine) {
        c.strokeStyle = rgba(tok("--accent-2"), 0.75);
        c.setLineDash([3, 3]);
        c.beginPath();
        pts.forEach((p, k) => { const yy = Y(fract(p[2])); if (k) c.lineTo(p[0], yy); else c.moveTo(p[0], yy); });
        c.stroke();
        c.setLineDash([]);
      }
      // die echten Pixel des Geräts
      const sy = pad.t + ph - 10;
      const half = 0.5 / (dev.n - 1);
      for (let i = 0; i < dev.n; i++) {
        const u = i / (dev.n - 1);
        if (u < view.x0 - half || u > view.x1 + half) continue;
        const [b, cv2] = f(u);
        const a = Math.max(pad.l, X(u - half)), z = Math.min(pad.l + pw, X(u + half));
        c.fillStyle = rgbCss(paletteAt(cols, cv2), clamp(b, 0, 1));
        c.fillRect(a + 0.5, sy, Math.max(0.5, z - a - 1), 10);
      }
      const read = $("[data-gread]", box);
      if (hover && hover[0] >= pad.l && hover[0] <= pad.l + pw) {
        const u = view.x0 + (hover[0] - pad.l) / pw * span;
        const [b, cv2] = f(u);
        c.strokeStyle = rgba(tok("--text"), 0.5);
        c.beginPath(); c.moveTo(hover[0] + 0.5, pad.t); c.lineTo(hover[0] + 0.5, pad.t + ph); c.stroke();
        square(c, hover[0], Y(clamp(b, y0, y1)), tok("--text"), true);
        read.textContent = `Stelle ${fmt(u)} · Pixel ${clamp(Math.round(u * (dev.n - 1)), 0, dev.n - 1)} · Helligkeit ${fmt(b)}${b > 1 ? " (gekappt)" : ""} · Farbwert ${fmt(fract(cv2))}`;
      } else {
        read.textContent = `t = ${fmt(baseVars(sample, li(), layer, dev).t)} · Maus auf den Graphen = Werte ablesen`;
      }
    } else {
      // Zeitspur: Zeilen aus dem Verlauf neu rechnen, wenn neue Werte da sind oder die Ansicht sich ändert
      const rows = Math.max(2, Math.min(120, Math.floor(ph / 2))), colsN = Math.max(2, Math.min(260, Math.floor(pw / 2)));
      const nowMs = viewNow() - view.back * 1000;
      const key = [feed.hist.length && latest().at, view.back, view.span, view.x0, view.x1, layer.color, layer.bright, layer.direction,
        JSON.stringify(pinsOf.get(layer) || {}), layer.colors.join(), dev.id, rows, colsN, li()].join("|");
      if (key !== zKey) {
        zKey = key;
        off.width = colsN; off.height = rows;
        const oc = off.getContext("2d"), img = oc.createImageData(colsN, rows);
        for (let r = 0; r < rows; r++) {
          const at = nowMs - r / (rows - 1) * view.span * 1000;
          const s = sampleAt(at);
          const f = rowFn(F, baseVars(s, li(), layer, dev), layer, dev, placeOf(s, dev));
          const old = !s || at < feed.hist[0].at;
          for (let k = 0; k < colsN; k++) {
            const u = view.x0 + (k + 0.5) / colsN * span;
            const [b, cv2] = f(u);
            const col = paletteAt(cols, cv2), bb = clamp(b, 0, 1) * (u < 0 || u > 1 ? 0.35 : 1) * (old ? 0.25 : 1);
            const o = (r * colsN + k) * 4;
            img.data[o] = 255 * col[0] * bb; img.data[o + 1] = 255 * col[1] * bb; img.data[o + 2] = 255 * col[2] * bb; img.data[o + 3] = 255;
          }
        }
        oc.putImageData(img, 0, 0);
      }
      c.imageSmoothingEnabled = false;
      c.drawImage(off, pad.l, pad.t, pw, ph);
      // Schläge und Takte als Linien (aus der Beat-Zählung im Verlauf)
      const Yt = (ms) => pad.t + (nowMs - ms) / (view.span * 1000) * ph;
      const h0 = feed.hist;
      for (let k = 1; k < h0.length; k++) {
        const a = h0[k - 1], b = h0[k];
        if (b.at > nowMs || b.at < nowMs - view.span * 1000) continue;
        const fa = Math.floor(a.ctx.beat), fb = Math.floor(b.ctx.beat);
        if (fb === fa) continue;
        const ms = a.at + (fb - a.ctx.beat) / ((b.ctx.beat - a.ctx.beat) || 1) * (b.at - a.at);
        const yy = Math.round(Yt(ms)) + 0.5;
        const bar = fb % 4 === 0;
        c.strokeStyle = bar ? "rgba(255,255,255,.45)" : "rgba(255,255,255,.12)";
        c.beginPath(); c.moveTo(pad.l - (bar ? 6 : 0), yy); c.lineTo(pad.l + pw, yy); c.stroke();
        if (bar) label(c, "Takt", pad.l - 8, yy, "right");
      }
      label(c, view.back > 0 ? `−${fmt(view.back, 1)} s` : "jetzt", pad.l - 8, pad.t + 6, "right", view.back > 0 ? tok("--warn") : tok("--accent-2"));
      $("[data-gread]", box).textContent = `oben = ${view.back > 0 ? `vor ${fmt(view.back, 1)} s` : "jetzt"} · Höhe = ${fmt(view.span, 1)} s · senkrecht ziehen = zurückblättern, Umschalt + Mausrad = Zeitraum`;
    }
  }

  syncBar();
  renderPins();
  addDrawer(cv, draw);
  return box;
}

// ---------- Hüllkurve mit Griffen und Live-Verlauf ----------

const UNIT_LABEL = { s: "s", beats: "Beats", bars: "Takte" };
const ATTACK_MAX = 16, RELEASE_MAX = 11;

function unitSeconds(unit, bpm) {
  if (unit === "beats") return 60 / bpm;
  if (unit === "bars") return 240 / bpm;
  return 1;
}

function lfoShape(shape, x) {
  x = fract(x);
  if (shape === "triangle") return 1 - Math.abs(1 - 2 * x);
  if (shape === "saw") return x;
  if (shape === "square") return x < 0.5 ? 1 : 0;
  return 0.5 - 0.5 * Math.cos(2 * Math.PI * x);
}

/** Beispiel-Verlauf wie ModState.step: Impuls bei p0 bzw. Signal an von p0 bis p1. [[s, Quelle, Hülle]] */
function envSim(m, T, steps, bpm) {
  const kind = sourceKind(m.source);
  const aS = m.attack * unitSeconds(m.attack_unit, bpm), rS = m.release * unitSeconds(m.release_unit, bpm);
  const p0 = 0.12 * T, p1 = p0 + 0.4 * T;
  const dt = T / steps;
  const out = [];
  let env = 0, trigT = null, from = 0;
  for (let k = 0; k <= steps; k++) {
    const s = k * dt;
    if (kind === "imp") {
      const hit = s >= p0 && s - dt < p0;
      if (hit) { trigT = 0; from = env; } else if (trigT !== null) trigT += dt;
      const att = aS > dt ? aS : 0;
      if (trigT === null) env = 0;
      else if (att > 0 && trigT < att) env = from + (1 - from) * (trigT + dt) / att;
      else {
        const rest = Math.max(0, trigT - att);
        env = rS <= 0 && rest > 0 ? 0 : Math.exp(-3 * rest / Math.max(rS, 1e-6));
        if (env < 1e-3) { env = 0; trigT = null; }
      }
      out.push([s, hit ? 1 : 0, m.invert ? 1 - env : env]);
      continue;
    }
    let target;
    if (kind === "lfo") {
      const per = m.sync && m.sync !== "free" ? 4 * (syncBars[m.sync] || 1) * 60 / bpm : 1 / (m.rate || 0.5);
      target = m.source === "lfo" ? lfoShape(m.shape, s / per) : 0.5 + 0.45 * Math.sin(s / per * 2.1) * Math.cos(s / per * 0.7);
    } else target = s >= p0 && s < p1 ? 1 : 0;
    if (m.invert) target = 1 - target;
    if (k === 0) env = target;
    const tau = (target > env ? aS : rS) / 3;
    env += (target - env) * (tau <= 0 ? 1 : 1 - Math.exp(-dt / tau));
    out.push([s, target, env]);
  }
  return { out, p0, p1, aS, rS };
}

/**
 * Hüllkurve einer Modulation mit Griffen (A = Anstieg, R = Abklingen, Quadrat = Stärke) und daneben der
 * echte Verlauf der letzten 4 Sekunden. specOf() = Bereich des Ziel-Parameters, base() = Grundwert,
 * where() = {li} für Ebenen bzw. {fx: true}, index() = Nummer der Modulation, onChange(feld) beim Ziehen.
 */
export function modGraphs(m, specOf, base, where, index, onChange) {
  const range = () => {
    const spec = specOf() || {};
    const lo = spec.minimum ?? spec.exclusiveMinimum ?? 0;
    const hi = spec.maximum ?? spec.exclusiveMaximum ?? 1;
    return [lo, hi, hi - lo || 1];
  };
  const box = document.createElement("div");
  box.className = "mod-graphs";
  const kind = sourceKind(m.source);
  const isLfo = kind === "lfo";
  const hint = isLfo ? "Griff S senkrecht ziehen = Stärke" : "Griffe ziehen: A = Anstieg, R = Abklingen, S = Stärke";
  box.innerHTML = `
    <div class="mod-graph"><div class="mod-graph-head small"><b>${isLfo ? "Schwingung" : "Hüllkurve"}</b><span class="mod-env-vals mono"></span></div>
      <canvas class="mod-env" role="img" aria-label="Hüllkurve der Modulation"></canvas>
      <span class="small muted">${hint}</span></div>
    <div class="mod-graph"><div class="mod-graph-head small"><b>Live, letzte 4 s</b>
      <span class="mod-key"><i class="k-src" aria-hidden="true"></i>Quelle <i class="k-val" aria-hidden="true"></i>Wert</span></div>
      <canvas class="mod-scope" role="img" aria-label="Verlauf der Modulation in den letzten 4 Sekunden"></canvas></div>`;
  box.style.setProperty("--src", srcColor(m.source));
  const env = $(".mod-env", box), scope = $(".mod-scope", box), vals = $(".mod-env-vals", box);
  const bpmNow = () => { const s = latest(); return (s && s.ctx.bpm) || 120; };

  grabbable(env, (id, x, y) => {
    const g = env._g;
    if (!g) return;
    const bpm = bpmNow();
    if (id === "A") {
      const u = unitSeconds(m.attack_unit, bpm);
      m.attack = Math.round(clamp((g.it(x) - g.p0) / u, 0, ATTACK_MAX) * 100) / 100;
    } else if (id === "R") {
      const u = unitSeconds(m.release_unit, bpm);
      const from = kind === "imp" ? g.p0 + g.aS : g.p1;
      m.release = Math.round(clamp((g.it(x) - from) / u, 0, RELEASE_MAX) * 100) / 100;
    } else if (id === "S") {
      m.amount = Math.round(clamp((g.iv(y) - base()) / range()[2], -1, 1) * 100) / 100;
    }
    onChange(id === "S" ? "amount" : id === "A" ? "attack" : "release");
  }, () => { env._T = null; });

  function drawEnv() {
    const [lo, hi, span] = range();
    const { c, w, h } = fit(env);
    c.fillStyle = tok("--bg");
    c.fillRect(0, 0, w, h);
    const bpm = bpmNow(), beat = 60 / bpm;
    const col = srcColor(m.source);
    const aS = m.attack * unitSeconds(m.attack_unit, bpm), rS = m.release * unitSeconds(m.release_unit, bpm);
    let T = env._act && env._T ? env._T : isLfo
      ? Math.max(m.sync && m.sync !== "free" ? 4 * (syncBars[m.sync] || 1) * beat : 1 / (m.rate || 0.5), 4 * beat) * 1.5
      : Math.max(4 * beat, Math.ceil((aS * 1.6 + rS * 1.6) / 0.48 / beat) * beat);
    T = Math.min(T, 64 * beat);
    env._T = T;
    const pad = { l: 44, r: 8, t: 10, b: 20 }, pw = w - pad.l - pad.r, ph = h - pad.t - pad.b;
    const X = (s) => pad.l + s / T * pw, Y = (v) => pad.t + (1 - (v - lo) / span) * ph;
    const nb = Math.round(T / beat);
    const every = nb > 32 ? 16 : nb > 8 ? 4 : 1;
    for (let k = 0; k <= nb; k++) {
      const xx = Math.round(X(k * beat)) + 0.5;
      c.strokeStyle = k % 4 === 0 ? tok("--line-strong") : tok("--line");
      c.globalAlpha = k % 4 === 0 ? 0.6 : 1;
      c.beginPath(); c.moveTo(xx, pad.t); c.lineTo(xx, pad.t + ph); c.stroke();
      c.globalAlpha = 1;
      if (k % every === 0 && k < nb - 1) label(c, String(k), xx + 2, h - 8, "left", tok("--line-strong"));
    }
    label(c, "Schläge", w - pad.r, h - 8, "right", tok("--line-strong"));
    label(c, fmt(hi, 1), pad.l - 6, Y(hi), "right");
    label(c, fmt(lo, 1), pad.l - 6, Y(lo), "right");
    const b0 = base();
    c.strokeStyle = tok("--line-strong");
    c.setLineDash([4, 3]);
    c.beginPath(); c.moveTo(pad.l, Y(b0)); c.lineTo(pad.l + pw, Y(b0)); c.stroke();
    c.setLineDash([]);
    const sim = envSim(m, T, 260, bpm);
    // Quelle dünn gestrichelt (0..1 auf die volle Höhe), Ergebnis dick
    c.strokeStyle = col;
    c.globalAlpha = 0.6;
    c.setLineDash([3, 3]);
    c.beginPath();
    sim.out.forEach(([s, v], k) => { const yy = pad.t + (1 - v) * ph; if (k) c.lineTo(X(s), yy); else c.moveTo(X(s), yy); });
    c.stroke();
    c.setLineDash([]);
    c.globalAlpha = 1;
    const val = (e) => clamp(b0 + m.amount * span * e, lo, hi);
    c.strokeStyle = tok("--accent");
    c.lineWidth = 2.5;
    c.beginPath();
    sim.out.forEach(([s, , e], k) => { if (k) c.lineTo(X(s), Y(val(e))); else c.moveTo(X(s), Y(val(e))); });
    c.stroke();
    c.lineWidth = 1;
    const target = clamp(b0 + m.amount * span, lo, hi);
    const at = (s) => { let b = sim.out[0]; for (const o of sim.out) { if (o[0] > s) break; b = o; } return b[2]; };
    const H = [];
    if (!isLfo) {
      const aX = sim.p0 + aS;
      const rX = kind === "imp" ? sim.p0 + aS + rS : sim.p1 + rS;
      H.push({ id: "A", x: X(Math.min(T, aX)), y: Y(val(at(aX))) });
      H.push({ id: "R", x: X(Math.min(T, rX)), y: Y(val(at(Math.min(T, rX)))) });
    }
    // Stärke-Griff auf der Höhe, die die Quelle bei voller Stärke erreicht, waagrecht frei von A und R
    const sX = isLfo ? T * 0.25 : kind === "imp" ? Math.min(T * 0.9, sim.p0 + aS + Math.max(rS, T * 0.1) * 0.5) : (sim.p0 + sim.p1) / 2;
    H.push({ id: "S", x: X(sX), y: Y(target) });
    env._h = H;
    env._g = { it: (x) => (x - pad.l) / pw * T, iv: (y) => lo + (1 - (y - pad.t) / ph) * span, p0: sim.p0, p1: sim.p1, aS };
    for (const hd of H) {
      square(c, hd.x, hd.y, tok("--accent"), env._act === hd.id || env._hov === hd.id);
      label(c, hd.id, hd.x + 9, hd.y + (hd.y < pad.t + 14 ? 10 : -10), "left", tok("--accent-2"));
    }
    // Werte als Text über dem Bild
    const parts = [`S ${m.amount > 0 ? "+" : ""}${fmt(m.amount)}`];
    if (!isLfo) parts.unshift(`A ${fmt(m.attack)} ${UNIT_LABEL[m.attack_unit] || "s"}`, `R ${fmt(m.release)} ${UNIT_LABEL[m.release_unit] || "s"}`);
    const txt = parts.join(" · ");
    if (vals.textContent !== txt) vals.textContent = txt;
  }

  function drawScope() {
    const [lo, , span] = range();
    const { c, w, h } = fit(scope);
    c.fillStyle = tok("--bg");
    c.fillRect(0, 0, w, h);
    const pad = { l: 8, r: 8, t: 8, b: 16 }, pw = w - pad.l - pad.r, ph = h - pad.t - pad.b;
    const now = viewNow(), T = 4000;
    const X = (ms) => pad.l + (1 - (now - ms) / T) * pw;
    const hs = feed.hist.filter((s) => now - s.at <= T + 200 && s.at <= now);
    if (!isLive()) {
      label(c, "Live-Verlauf braucht die 3D-Vorschau", w / 2, h / 2, "center");
      return;
    }
    if (hs.length < 2) return;
    // Schläge
    for (let k = 1; k < hs.length; k++) {
      const a = hs[k - 1], b = hs[k];
      const fa = Math.floor(a.ctx.beat), fb = Math.floor(b.ctx.beat);
      if (fa === fb) continue;
      const ms = a.at + (fb - a.ctx.beat) / ((b.ctx.beat - a.ctx.beat) || 1) * (b.at - a.at);
      const xx = Math.round(X(ms)) + 0.5;
      c.strokeStyle = fb % 4 === 0 ? tok("--line-strong") : tok("--line");
      c.beginPath(); c.moveTo(xx, pad.t); c.lineTo(xx, pad.t + ph); c.stroke();
    }
    // Abschnitt als Streifen unten
    for (let k = 1; k < hs.length; k++) {
      const sec = hs[k].ctx.sec;
      if (!sec) continue;
      c.fillStyle = tok(SECTION_TOKEN[sec] || "--line");
      c.fillRect(X(hs[k - 1].at), h - 10, X(hs[k].at) - X(hs[k - 1].at) + 0.5, 6);
    }
    const lastSec = hs[hs.length - 1].ctx.sec;
    if (lastSec) label(c, SECTION_NAME[lastSec] || lastSec, w - pad.r, h - 18, "right", tok(SECTION_TOKEN[lastSec] || "--muted"));
    const pick = (s) => {
      const k = index();
      if (where().fx) return { mv: s.fx && s.fx.m[k], val: s.fx && s.fx[m.param] };
      const L = s.layers && s.layers[where().li];
      return { mv: L && L.m[k], val: L && L.p[m.param] };
    };
    // Quelle (dünn), Impulse als Striche
    const col = srcColor(m.source);
    c.strokeStyle = col;
    c.globalAlpha = 0.7;
    if (kind === "imp") {
      for (const s of hs) if ((s.ctx.trig || []).includes(m.source)) {
        const xx = Math.round(X(s.at)) + 0.5;
        c.beginPath(); c.moveTo(xx, pad.t); c.lineTo(xx, pad.t + ph); c.stroke();
      }
    } else {
      c.beginPath();
      let started = false;
      for (const s of hs) {
        const { mv } = pick(s);
        if (!mv) continue;
        const yy = pad.t + (1 - mv[0]) * ph;
        if (started) c.lineTo(X(s.at), yy); else { c.moveTo(X(s.at), yy); started = true; }
      }
      c.stroke();
    }
    c.globalAlpha = 1;
    // Wert beim Regler (dick)
    c.strokeStyle = tok("--accent");
    c.lineWidth = 2.5;
    c.beginPath();
    let started = false, lastV = null, lastAt = 0;
    for (const s of hs) {
      const { val } = pick(s);
      if (val === undefined || val === null) continue;
      const yy = pad.t + (1 - (val - lo) / span) * ph;
      if (started) c.lineTo(X(s.at), yy); else { c.moveTo(X(s.at), yy); started = true; }
      lastV = val; lastAt = s.at;
    }
    c.stroke();
    c.lineWidth = 1;
    if (lastV !== null) {
      square(c, X(lastAt), pad.t + (1 - (lastV - lo) / span) * ph, tok("--accent-2"), true);
      label(c, fmt(lastV), X(lastAt) - 12, pad.t + 6, "right", tok("--accent-2"));
    }
  }

  addDrawer(env, drawEnv);
  addDrawer(scope, drawScope);
  return box;
}

// ---------- Live-Punkt am Regler ----------

/** Punkt auf dem Regler an der Stelle, die der Wert gerade hat (mit Modulation). value() = Wert oder null. */
export function liveDot(wrap, spec, value, out) {
  const lo = spec.minimum ?? spec.exclusiveMinimum ?? 0;
  const hi = spec.maximum ?? spec.exclusiveMaximum ?? 1;
  const dot = document.createElement("span");
  dot.className = "mod-live";
  dot.setAttribute("aria-hidden", "true");
  wrap.append(dot);
  addDrawer(dot.parentElement, () => {
    const v = isLive() ? value() : null;
    dot.hidden = v === null || v === undefined;
    if (out) out.textContent = dot.hidden ? "" : fmt(v, spec.type === "integer" ? 0 : 2);
    if (!dot.hidden) dot.style.left = `calc(8px + (100% - 16px) * ${clamp((v - lo) / ((hi - lo) || 1), 0, 1)})`;
  });
}
