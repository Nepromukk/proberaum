// Farbauswahl wie in WLED/LedFx: Farbrad, Helligkeit, Hex/RGB, Schnellfarben, zuletzt benutzt.
// Ersetzt das Browser-Menü aller <input type="color"> auf der Seite: Klick öffnet dieses Menü,
// Änderungen setzen input.value und lösen "input" aus (beim Schließen "change"), wie das Original.

const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

const QUICK = [
  ["#ff0000", "Rot"], ["#ff4000", "Orange-Rot"], ["#ffa000", "Orange"], ["#ffc864", "Warmweiß"], ["#ffffff", "Weiß"],
  ["#000000", "Aus"], ["#ff00ff", "Magenta"], ["#8000ff", "Lila"], ["#0040ff", "Blau"], ["#00c8ff", "Cyan"],
  ["#00ff20", "Grün"], ["#c8ff00", "Gelbgrün"],
];
const RECENT_KEY = "color.recent";
const RECENT_MAX = 10;

// ---------- Farbrechnung ----------

export const clampByte = (v) => Math.max(0, Math.min(255, Math.round(v)));
export function hexToRgb(hex) {
  const m = /^#?([0-9a-f]{6})$/i.exec(String(hex).trim());
  if (!m) return null;
  const n = parseInt(m[1], 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}
export const rgbToHex = (r, g, b) => "#" + [r, g, b].map((x) => clampByte(x).toString(16).padStart(2, "0")).join("");
export function rgbToHsv(r, g, b) {
  r /= 255; g /= 255; b /= 255;
  const mx = Math.max(r, g, b), mn = Math.min(r, g, b), d = mx - mn;
  let h = 0;
  if (d) h = mx === r ? ((g - b) / d) % 6 : mx === g ? (b - r) / d + 2 : (r - g) / d + 4;
  return [(h * 60 + 360) % 360, mx ? d / mx : 0, mx];
}
export function hsvToRgb(h, s, v) {
  const f = (n) => { const k = (n + h / 60) % 6; return v - v * s * Math.max(0, Math.min(k, 4 - k, 1)); };
  return [f(5) * 255, f(3) * 255, f(1) * 255];
}
/** Mischfarbe zwischen zwei Hex-Farben (t = 0..1), für Verläufe */
export function mix(a, b, t) {
  const x = hexToRgb(a) || [0, 0, 0], y = hexToRgb(b) || [0, 0, 0];
  return rgbToHex(...x.map((v, i) => v + (y[i] - v) * t));
}

function recent() {
  try { return JSON.parse(localStorage.getItem(RECENT_KEY) || "[]").filter((c) => hexToRgb(c)); } catch { return []; }
}
function remember(hex) {
  const list = [hex, ...recent().filter((c) => c.toLowerCase() !== hex.toLowerCase())].slice(0, RECENT_MAX);
  try { localStorage.setItem(RECENT_KEY, JSON.stringify(list)); } catch { /* privat-Modus */ }
}

// ---------- Menü ----------

let pop = null;      // das eine Menü-Element
let target = null;   // Eingabefeld, das gerade bearbeitet wird
let hsv = [0, 0, 1];
let startValue = "";
let openedAt = 0;   // der Klick, der das Menü geöffnet hat, soll es nicht gleich wieder schließen

function build() {
  pop = document.createElement("div");
  pop.className = "cp-pop";
  pop.setAttribute("role", "dialog");
  pop.setAttribute("aria-label", "Farbe wählen");
  pop.hidden = true;
  pop.innerHTML = `
    <div class="cp-main">
      <canvas class="cp-wheel" width="200" height="200" aria-label="Farbrad: Farbton rundherum, Sättigung zur Mitte"></canvas>
      <div class="cp-val" aria-label="Helligkeit"><i></i></div>
    </div>
    <div class="cp-row">
      <span class="cp-now"></span>
      <label>Hex<input class="cp-hex mono" maxlength="7" spellcheck="false" autocomplete="off"></label>
      <label>R<input class="cp-r" type="number" min="0" max="255"></label>
      <label>G<input class="cp-g" type="number" min="0" max="255"></label>
      <label>B<input class="cp-b" type="number" min="0" max="255"></label>
    </div>
    <div class="cp-quick">${QUICK.map(([c, n]) => `<button type="button" style="--c:${c}" data-c="${c}" title="${esc(n)}" aria-label="${esc(n)}"></button>`).join("")}
      <button type="button" class="cp-rand" data-rand title="Zufallsfarbe" aria-label="Zufallsfarbe">?</button></div>
    <div class="cp-recent-wrap"><span class="muted small">Zuletzt</span><div class="cp-recent"></div></div>
    <div class="cp-foot">
      <button type="button" class="btn small" data-cancel>Zurück</button>
      <button type="button" class="btn small primary" data-ok>Fertig</button>
    </div>`;
  document.body.appendChild(pop);
  drawWheel();
  bindPop();
}

function drawWheel() {
  const c = pop.querySelector(".cp-wheel");
  const g = c.getContext("2d");
  const r = c.width / 2;
  const img = g.createImageData(c.width, c.height);
  for (let y = 0; y < c.height; y++) {
    for (let x = 0; x < c.width; x++) {
      const dx = x - r + 0.5, dy = y - r + 0.5, d = Math.hypot(dx, dy) / r;
      const i = (y * c.width + x) * 4;
      if (d > 1) { img.data[i + 3] = 0; continue; }
      const [R, G, B] = hsvToRgb((Math.atan2(dy, dx) * 180 / Math.PI + 360) % 360, d, 1);
      img.data[i] = R; img.data[i + 1] = G; img.data[i + 2] = B;
      img.data[i + 3] = d > 0.985 ? Math.round((1 - d) / 0.015 * 255) : 255;   // weicher Rand
    }
  }
  g.putImageData(img, 0, 0);
}

let typing = null;   // Feld, in das gerade getippt wird: wird nicht überschrieben

function show() {
  const [h, s, v] = hsv;
  const hex = rgbToHex(...hsvToRgb(h, s, v));
  const rgb = hexToRgb(hex);
  pop.querySelector(".cp-main").style.setProperty("--mx", `${50 + Math.cos(h * Math.PI / 180) * s * 50}%`);
  pop.querySelector(".cp-main").style.setProperty("--my", `${50 + Math.sin(h * Math.PI / 180) * s * 50}%`);
  pop.querySelector(".cp-main").style.setProperty("--dim", String(1 - v));
  const val = pop.querySelector(".cp-val");
  val.style.setProperty("--full", rgbToHex(...hsvToRgb(h, s, 1)));
  val.style.setProperty("--v", `${(1 - v) * 100}%`);
  pop.querySelector(".cp-now").style.background = hex;
  const hexIn = pop.querySelector(".cp-hex");
  if (typing !== hexIn) hexIn.value = hex;
  ["r", "g", "b"].forEach((k, i) => {
    const el = pop.querySelector(`.cp-${k}`);
    if (typing !== el) el.value = rgb[i];
  });
  return hex;
}

/** Farbe setzen und an das Eingabefeld melden */
function apply(fire = true) {
  const hex = show();
  if (target && fire && target.value.toLowerCase() !== hex) {
    target.value = hex;
    target.dispatchEvent(new Event("input", { bubbles: true }));
  }
}

function setHex(hex, fire = true) {
  const rgb = hexToRgb(hex);
  if (!rgb) return;
  const [h, s, v] = rgbToHsv(...rgb);
  hsv = [s ? h : hsv[0], s, v];   // Grau: Farbton behalten, damit das Rad nicht springt
  apply(fire);
}

function bindPop() {
  const wheel = pop.querySelector(".cp-wheel");
  const val = pop.querySelector(".cp-val");
  const drag = (el, fn) => {
    el.addEventListener("pointerdown", (e) => {
      e.preventDefault();
      el.setPointerCapture(e.pointerId);
      fn(e);
      const move = (ev) => fn(ev);
      const up = () => { el.removeEventListener("pointermove", move); el.removeEventListener("pointerup", up); el.removeEventListener("pointercancel", up); };
      el.addEventListener("pointermove", move);
      el.addEventListener("pointerup", up);
      el.addEventListener("pointercancel", up);
    });
  };
  drag(wheel, (e) => {
    const r = wheel.getBoundingClientRect();
    const dx = e.clientX - r.left - r.width / 2, dy = e.clientY - r.top - r.height / 2;
    hsv[0] = (Math.atan2(dy, dx) * 180 / Math.PI + 360) % 360;
    hsv[1] = Math.min(1, Math.hypot(dx, dy) / (r.width / 2));
    if (hsv[2] < 0.05) hsv[2] = 1;   // aus Schwarz heraus: sonst sieht man keine Änderung
    apply();
  });
  drag(val, (e) => {
    const r = val.getBoundingClientRect();
    hsv[2] = 1 - Math.min(1, Math.max(0, (e.clientY - r.top) / r.height));
    apply();
  });
  pop.querySelector(".cp-hex").addEventListener("input", (e) => {
    typing = e.target;
    let v = e.target.value.trim();
    if (!v.startsWith("#")) v = "#" + v;
    if (/^#[0-9a-f]{3}$/i.test(v)) v = "#" + [...v.slice(1)].map((x) => x + x).join("");
    setHex(v);
    typing = null;
  });
  pop.querySelectorAll(".cp-r, .cp-g, .cp-b").forEach((el) => el.addEventListener("input", () => {
    typing = el;
    const rgb = ["r", "g", "b"].map((k) => clampByte(parseFloat(pop.querySelector(`.cp-${k}`).value) || 0));
    setHex(rgbToHex(...rgb));
    typing = null;
  }));
  pop.addEventListener("click", (e) => {
    const q = e.target.closest("[data-c]");
    if (q) { setHex(q.dataset.c); return; }
    if (e.target.closest("[data-rand]")) { hsv = [Math.random() * 360, 1, 1]; apply(); return; }
    if (e.target.closest("[data-ok]")) close(true);
    else if (e.target.closest("[data-cancel]")) close(false);
  });
  pop.addEventListener("keydown", (e) => {
    if (e.key === "Escape") { e.stopPropagation(); close(false); }
    if (e.key === "Enter" && !e.target.closest("button")) { e.preventDefault(); close(true); }
  });
}

function place(anchor) {
  const r = anchor.getBoundingClientRect();
  pop.hidden = false;
  const w = pop.offsetWidth, h = pop.offsetHeight;
  const vw = window.innerWidth, vh = window.innerHeight;
  let x = Math.min(vw - w - 8, Math.max(8, r.left));
  let y = r.bottom + 6;
  if (y + h > vh - 8) y = Math.max(8, r.top - h - 6);
  pop.style.left = `${x}px`;
  pop.style.top = `${y}px`;
}

export function openPicker(input) {
  if (!pop) build();
  if (target && target !== input) close(true);
  target = input;
  startValue = input.value;
  openedAt = performance.now();
  setHex(input.value || "#ffffff", false);
  pop.querySelector(".cp-recent").innerHTML = recent().map((c) =>
    `<button type="button" style="--c:${c}" data-c="${c}" title="${c}" aria-label="${c}"></button>`).join("") || `<span class="muted small cp-none">noch keine</span>`;
  place(input);
  input.classList.add("cp-open");
  if (!window.matchMedia("(pointer: coarse)").matches) pop.querySelector(".cp-hex").focus({ preventScroll: true });   // am Handy keine Tastatur aufklappen
}

export function close(keep = true) {
  if (!pop || pop.hidden) return;
  pop.hidden = true;
  const t = target;
  target = null;
  if (!t) return;
  t.classList.remove("cp-open");
  if (!keep && t.value !== startValue) {
    t.value = startValue;
    t.dispatchEvent(new Event("input", { bubbles: true }));
  }
  if (t.value !== startValue) {
    remember(t.value);
    t.dispatchEvent(new Event("change", { bubbles: true }));
  }
  t.focus({ preventScroll: true });
}

// ---------- Verläufe (Paletten) wie in LedFx ----------

export const GRADIENTS = [
  ["Regenbogen", ["#ff0000", "#ffa000", "#ffff00", "#00ff00", "#00c8ff", "#0040ff", "#8000ff"]],
  ["Feuer", ["#000000", "#ff2a00", "#ff8c00", "#ffd060"]],
  ["Glut", ["#200000", "#a01000", "#ff4000"]],
  ["Ozean", ["#001040", "#0060ff", "#00e0ff"]],
  ["Dungeon", ["#100018", "#6000a0", "#ff3000"]],
  ["Gift", ["#002000", "#40ff00", "#c8ff00"]],
  ["Sonnenuntergang", ["#400060", "#ff0060", "#ffa000"]],
  ["Eis", ["#ffffff", "#80e0ff", "#0040ff"]],
];

/** CSS-Verlauf für eine Liste gleichmäßig verteilter Farben */
export const gradientCss = (cols) => cols.length > 1 ? `linear-gradient(90deg, ${cols.join(", ")})` : (cols[0] || "#000");

/** Farbe an Position t (0..1) in einer gleichmäßig verteilten Palette */
export function colorAt(cols, t) {
  if (cols.length < 2) return cols[0] || "#ffffff";
  const x = Math.min(0.9999, Math.max(0, t)) * (cols.length - 1);
  const i = Math.floor(x);
  return mix(cols[i], cols[i + 1], x - i);
}

/** Einmal beim Start: alle Farbfelder (auch später erzeugte) öffnen dieses Menü statt des Browser-Menüs. */
export function initColorPicker() {
  const isColor = (el) => el instanceof HTMLInputElement && el.type === "color" && !el.disabled;
  document.addEventListener("click", (e) => {
    if (isColor(e.target)) { e.preventDefault(); openPicker(e.target); return; }
    if (pop && !pop.hidden && !pop.contains(e.target) && performance.now() - openedAt > 400) close(true);
  }, true);
  document.addEventListener("keydown", (e) => {
    if (isColor(e.target) && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); openPicker(e.target); }
  }, true);
  window.addEventListener("resize", () => { if (pop && !pop.hidden && target) place(target); });
  document.addEventListener("scroll", (e) => {
    if (pop && !pop.hidden && target && !pop.contains(e.target)) place(target);
  }, true);
}
