// Gemeinsame Bausteine: DOM-Helfer, API, WebSocket, Zustand, Dialog, Regler.
import { colorAt, gradientCss, GRADIENTS, openPicker } from "./colorpick.js";

export const $ = (sel, el = document) => el.querySelector(sel);
export const $$ = (sel, el = document) => [...el.querySelectorAll(sel)];
export const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) =>
  ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
export const fmtA = (ma) => (ma / 1000).toFixed(2);
/** SVG-Symbol aus static/icons.svg (Lucide). Neben Text dekorativ, sonst aria-label am Knopf setzen. */
export const icon = (name, cls = "") =>
  `<svg class="ic${cls ? " " + cls : ""}" aria-hidden="true"><use href="/static/icons.svg#${name}"></use></svg>`;
export const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));

// ---------- Ereignisse ----------

const handlers = new Map();
export function on(name, fn) {
  if (!handlers.has(name)) handlers.set(name, []);
  handlers.get(name).push(fn);
}
export function emit(name, data) {
  for (const fn of handlers.get(name) || []) {
    try { fn(data); } catch (e) { console.error(name, e); report(`Fehler in der Oberfläche: ${e.message}`, e.stack); }
  }
}

// ---------- Zustand ----------

export const store = { state: null, live: null, frames: {}, dframes: null };

/** Versionsnummer in die Kopfleiste (#appVersion), Stand im Tooltip. Dazu die Adresse im Netz. */
export async function showVersion() {
  const el = document.getElementById("appVersion");
  if (!el) return;
  try {
    const v = await api("GET", "/api/version");
    el.textContent = v.label;
    el.title = `Version ${v.version}${v.commit ? ` · Stand ${v.commit} vom ${v.date}` : ""}`;
    showAddress(v.address);
    // WLAN kommt manchmal erst nach dem Programmstart oder wechselt: Adresse aktuell halten
    setInterval(async () => {
      if (!document.hidden) try { showAddress((await api("GET", "/api/version")).address); } catch { /* alte Anzeige lassen */ }
    }, 30000);
  } catch { showAddress(null); }
}

/** Adresse im Netz in alle [data-net-addr] schreiben, der Attributwert steht davor */
function showAddress(address) {
  // Ohne Antwort (z. B. Live-Ansicht vor der PIN): Auf einem anderen Gerät ist die Adresse der Seite schon die richtige
  const local = ["localhost", "127.0.0.1", "[::1]"].includes(location.hostname);
  const addr = address || (local ? "" : location.host);
  for (const el of document.querySelectorAll("[data-net-addr]")) {
    el.textContent = addr ? el.dataset.netAddr + addr : "kein Netz";
    el.title = addr ? `Adresse im Netz: http://${addr} auf dem Handy oder einem anderen Rechner im selben WLAN öffnen`
      : "Dieser Rechner hat gerade keine Netzwerk-Adresse";
  }
}

export async function api(method, url, body) {
  const r = await fetch(url, {
    method,
    headers: body !== undefined ? { "Content-Type": "application/json" } : {},
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  if (r.status === 204) return null;
  const data = await r.json().catch(() => ({}));
  if (r.status === 401 && data.pin) emit("pin-required");
  if (!r.ok) {
    const msg = data.error || `HTTP ${r.status}`;
    if (!(r.status === 401 && data.pin) && !QUIET.has(url)) reportSoon(msg);
    throw new Error(msg);
  }
  return data;
}

/** Datei vom Server herunterladen, geht auch vom Handy oder einem anderen Rechner aus.
 *  Fehler (z. B. PIN nötig) kommen als Exception statt als kaputte Datei. Liefert den Dateinamen. */
export async function download(url, fallbackName) {
  const r = await fetch(url);
  if (!r.ok) {
    const data = await r.json().catch(() => ({}));
    if (r.status === 401 && data.pin) emit("pin-required");
    throw new Error(data.error || `HTTP ${r.status}`);
  }
  const m = /filename="([^"]+)"/.exec(r.headers.get("Content-Disposition") || "");
  const name = m ? m[1] : fallbackName;
  const href = URL.createObjectURL(await r.blob());
  const a = document.createElement("a");
  a.href = href;
  a.download = name;
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(href), 10000);
  return name;
}

export async function loadState() {
  try {
    store.state = await api("GET", "/api/state");
    store.live = store.state.live;
    emit("state", store.state);
    emit("live", store.live);
  } catch (e) {
    toast("Zustand nicht geladen: " + e.message, true);
  }
}

let toastTimer = null;
/** Kurze Meldung unten. Fehler landen zusätzlich im Tab „Meldungen“. Mit link (bei Fehlern immer) bleibt sie
 *  länger stehen und hat einen Knopf dorthin. */
export function toast(msg, isError = false, link = isError) {
  const t = $("#toast");
  t.textContent = msg;
  t.className = "toast" + (isError ? " err" : "");
  if (isError) report(msg);
  if (link && $('button[data-tab="meldungen"]')) {   // die Live-Ansicht hat den Tab nicht
    const b = document.createElement("button");
    b.className = "toast-link";
    b.textContent = "Meldungen";
    b.addEventListener("click", () => { t.classList.add("hidden"); emit("show-tab", "meldungen"); });
    t.append(" ", b);
  }
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => t.classList.add("hidden"), link ? 6000 : 2500);
}

// ---------- Fehler ins Protokoll (Tab „Meldungen“) ----------

// Hier ist ein Fehler normal, z. B. bei jeder halb getippten Formel, und steht schon dauerhaft daneben
const QUIET = new Set(["/api/draft", "/api/pin/login"]);
const WAIT_MS = 200;
let soon = [];      // vom Server abgelehnt: kurz warten, ob die Oberfläche es mit mehr Zusammenhang meldet
let unsent = [];    // ohne Verbindung gesammelt
const lastReport = new Map();   // Text → Zeit: derselbe Fehler höchstens alle 5 s (z. B. einer pro Vorschaubild)

/** Wo im Programm: „Editor › Effekte“ oder „Live-Ansicht“ */
function place() {
  if (location.pathname === "/live") return "Live-Ansicht";
  const tab = $("button[data-tab].active");
  const name = tab && [...tab.childNodes].filter((n) => n.nodeType === Node.TEXT_NODE).map((n) => n.textContent).join("").trim();
  return name ? `Editor › ${name}` : "Editor";
}

function reportSoon(text) {
  const p = { text };
  p.timer = setTimeout(() => { soon = soon.filter((x) => x !== p); report(text); }, WAIT_MS);
  soon.push(p);
}

/** Fehler ins Protokoll schreiben. trace: technischer Hergang (bei Programmfehlern). */
export function report(text, trace = "") {
  text = String(text);
  for (const p of soon) if (text.includes(p.text)) clearTimeout(p.timer);
  soon = soon.filter((p) => !text.includes(p.text));
  if (Date.now() - (lastReport.get(text) || 0) < 5000) return;
  if (lastReport.size > 200) lastReport.clear();
  lastReport.set(text, Date.now());
  unsent.push({ level: "error", text, trace, source: place(), at: Date.now() });
  unsent = unsent.slice(-50);
  sendReports();
}

async function sendReports() {
  const list = unsent;
  unsent = [];
  for (const [i, { at, ...m }] of list.entries()) {
    try {
      await fetch("/api/messages/report", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ...m, age: (Date.now() - at) / 1000 }) });
    } catch { unsent = [...list.slice(i), ...unsent].slice(-50); return; }   // keine Verbindung: nach dem Verbinden nochmal
  }
}
on("connection", (ok) => { if (ok) sendReports(); });

// Fehler im Programmcode der Oberfläche: sonst sieht man davon nichts, es geht nur etwas nicht
window.addEventListener("error", (e) => {
  if (!e.message || e.message.startsWith("ResizeObserver")) return;   // harmlos, meldet der Browser beim Ändern der Größe
  report(`Fehler in der Oberfläche: ${e.message}`, (e.error && e.error.stack) || `${e.filename}:${e.lineno}`);
});
window.addEventListener("unhandledrejection", (e) => {
  const r = e.reason;
  report(`Fehler in der Oberfläche: ${(r && r.message) || r}`, (r && r.stack) || "");
});

// ---------- WebSocket ----------

let ws = null;
let wsSeq = 0;
let wsFrames = true;   // will dieser Client Vorschaubilder?

// ---------- 3D-Vorschau an/aus (pro Browser gespeichert) ----------
// Aus: Der Server schickt keine Vorschaubilder, die Raumansichten zeichnen keine Live-Farben,
// der Effekt-Editor rechnet keinen Entwurf. Spart Rechenzeit im Browser, im Programm und Funk.

let preview = true;
try { preview = localStorage.getItem("licht.preview") !== "off"; } catch { /* privater Modus o. Ä. */ }

export const previewOn = () => preview;

// Bilder nur, wenn die Vorschau an ist und der Tab zu sehen ist (versteckter Tab: Programm kodiert nichts,
// Browser entschlüsselt nichts). Die Klasse no-preview blendet die Vorschau-Fenster ganz aus (style.css).
const wantFrames = () => wsFrames && preview && !document.hidden;
let sentFrames = null;

function sendHello() {
  const want = wantFrames();
  if (!ws || ws.readyState !== WebSocket.OPEN || want === sentFrames) return;
  sentFrames = want;
  ws.send(JSON.stringify({ t: "hello", frames: want }));
}

document.addEventListener("visibilitychange", sendHello);
document.documentElement.classList.toggle("no-preview", !preview);

export function setPreview(on) {
  preview = !!on;
  try { localStorage.setItem("licht.preview", preview ? "on" : "off"); } catch { /* egal */ }
  if (!preview) { store.frames = {}; store.dframes = null; }
  document.documentElement.classList.toggle("no-preview", !preview);
  sendHello();
  emit("preview", preview);
}

/** WebSocket öffnen. onOpen: was nach dem (Wieder-)Verbinden geladen wird (Standard: ganzer Zustand).
 *  frames: false = keine Vorschaubilder schicken lassen (spart Funk, z. B. in der Live-Ansicht). */
export function connect({ onOpen = loadState, frames = true } = {}) {
  const proto = location.protocol === "https:" ? "wss" : "ws";
  wsFrames = frames;
  ws = new WebSocket(`${proto}://${location.host}/ws`);
  ws.onopen = () => {
    sentFrames = true;   // Programm schickt neuen Verbindungen Bilder, bis sie abwinken
    sendHello();
    emit("connection", true);
    onOpen();
  };
  ws.onclose = () => { emit("connection", false); setTimeout(() => connect({ onOpen, frames }), 1500); };
  ws.onmessage = (ev) => {
    const m = JSON.parse(ev.data);
    if (m.t === "frames") { store.frames = decodeFrames(m.d); emit("frames", store.frames); }
    else if (m.t === "dframes") { store.dframes = decodeFrames(m.d); emit("dframes", store.dframes); }
    else if (m.t === "lframes") { store.lframes = Object.values(decodeFrames(m.d)); emit("lframes", store.lframes); }
    else if (m.t === "live") { store.live = m.d; emit("live", m.d); }
    else if (m.t === "config") onOpen();
    else if (m.t === "effects") emit("effects-changed");
    else if (m.t === "result" && !m.ok) toast(m.error, true);
    else emit("ws:" + m.t, m);
  };
}

function decodeFrames(d) {
  const out = {};
  for (const [id, b64] of Object.entries(d)) {
    const bin = atob(b64);
    const a = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) a[i] = bin.charCodeAt(i);
    out[id] = a;
  }
  return out;
}

// Alle Bedienungen laufen über benannte Aktionen (später auch MIDI)
export function action(name, params = {}) {
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({ t: "action", id: ++wsSeq, name, params }));
  } else {
    api("POST", `/api/action/${name}`, params).catch((e) => toast(e.message, true));
  }
}

// ---------- Sofort speichern ----------
// Felder, die beim Verlassen speichern (Geräte, System, Raum): Nach jedem Speichern lädt der Zustand neu.
// Steht der Fokus dann schon im nächsten Feld, wird erst neu gebaut, wenn er den Bereich verlässt.

const TYPING = new Set(["INPUT", "SELECT", "TEXTAREA"]);
/** Tippt jemand gerade in einem Feld innerhalb von el? (Haken und Schieber zählen nicht.) */
export function editing(el) {
  const a = document.activeElement;
  return !!(a && el && el.contains(a) && TYPING.has(a.tagName) && !["checkbox", "radio", "range", "button", "submit"].includes(a.type));
}

/** fn sofort ausführen oder, solange in el getippt wird, erst wenn der Fokus el verlässt. */
export function renderWhenIdle(el, fn) {
  if (!el) return;
  if (!editing(el)) { el._pending = null; fn(); return; }
  el._pending = fn;
  if (el._idleBound) return;
  el._idleBound = true;
  el.addEventListener("focusout", () => setTimeout(() => {
    if (el._pending && !editing(el)) { const f = el._pending; el._pending = null; f(); }
  }, 0));
}

/** Teil der Einstellungen speichern (wird auf dem Server zusammengeführt). Fehler: Meldung und alten Stand zurückholen. */
export async function saveSettings(patch, msg = "Gespeichert") {
  try {
    await api("PUT", "/api/settings", patch);
    if (msg) toast(msg);
    return true;
  } catch (e) {
    toast(e.message, true);
    loadState();
    return false;
  }
}

// ---------- Bildschirm wach halten ----------
// Tablet am Pult soll nicht ausgehen. Browser erlauben das nur über HTTPS oder auf localhost,
// über die normale Adresse im WLAN also meist nicht. Dann einfach still weiter.
let wakeLock = null;
export async function keepAwake() {
  if (!("wakeLock" in navigator) || document.visibilityState !== "visible" || wakeLock) return;
  try {
    wakeLock = await navigator.wakeLock.request("screen");
    wakeLock.addEventListener("release", () => { wakeLock = null; });
  } catch { wakeLock = null; }
}
document.addEventListener("visibilitychange", keepAwake);

// ---------- Hilfen für Anzeige ----------

export function typeName(t) {
  if (t === null || t === undefined || t === "") return "ohne Typ";
  const dt = store.state.settings.device_types[t];
  return dt ? dt.name : t;
}

// ---------- Segmente ----------

/** Aufgeteilt in Segmente? Dann rendert das Gerät nicht selbst, sondern seine Segmente. */
export const isSplit = (d) => (d.segments || []).length > 0;
export const ledRange = (d) => `LED ${d.start + 1}–${d.start + d.pixel_count}`;

/** Geräte in Anzeige-Reihenfolge: jedes Gerät, direkt danach seine Segmente (nach LED sortiert). */
export function orderedDevices() {
  const devs = store.state.devices;
  const ids = new Set(devs.map((d) => d.id));
  const segs = new Map();
  for (const d of devs) {
    if (d.controller && ids.has(d.controller)) {
      if (!segs.has(d.controller)) segs.set(d.controller, []);
      segs.get(d.controller).push(d);
    }
  }
  const out = [];
  for (const d of devs) {
    if (d.controller && ids.has(d.controller)) continue;
    out.push(d, ...(segs.get(d.id) || []).sort((a, b) => a.start - b.start));
  }
  return out;
}

/** Was im Raum zu sehen ist: alles außer aufgeteilten Geräten (an ihrer Stelle stehen die Segmente). */
export function roomDevices() {
  return store.state.devices.filter((d) => !isSplit(d));
}

export function targetLabel(target) {
  if (target === "*") return "Alle Geräte";
  if (target.startsWith("group:")) return "Gruppe " + target.slice(6);
  const d = store.state.devices.find((x) => x.id === target);
  return d && d.name ? `${target} (${d.name})` : target;
}

export function targetOptions(selected, { all = true } = {}) {
  const st = store.state;
  const groups = [...new Set(st.devices.flatMap((d) => d.groups))].sort();
  const opts = [];
  if (all) opts.push(["*", "Alle Geräte"]);
  for (const g of groups) opts.push([`group:${g}`, `Gruppe: ${g}`]);
  for (const d of orderedDevices()) {
    opts.push([d.id, (d.controller ? "↳ " : "") + d.id + (d.name ? ` · ${d.name}` : "") + (isSplit(d) ? " (alle Segmente)" : "")]);
  }
  return opts.map(([v, l]) => `<option value="${esc(v)}" ${v === selected ? "selected" : ""}>${esc(l)}</option>`).join("");
}

export function debounce(fn, ms) {
  let t = null;
  return (...args) => { clearTimeout(t); t = setTimeout(() => fn(...args), ms); };
}

// ---------- Regler aus Schema-Beschreibung ----------

export function stepOf(spec) {
  if (spec.step) return spec.step;
  if (spec.type === "integer") return 1;
  const range = (spec.maximum ?? 1) - (spec.minimum ?? 0);
  return range > 10 ? 0.1 : 0.01;
}

// Längen wahlweise in Sekunden, Beats oder Takten
export const TIME_UNITS = { s: "Sekunden", beats: "Beats", bars: "Takte" };
export const unitShort = (u) => ({ s: "s", beats: "Beats", bars: "Takte" }[u || "s"] || "s");
/** Auswahl Sekunden/Beats/Takte als HTML (attrs z. B. 'data-f="fade_unit"'). */
export function unitSelect(attrs, value) {
  return `<select ${attrs} class="unit-select" aria-label="Einheit">${Object.entries(TIME_UNITS).map(([k, l]) =>
    `<option value="${k}" ${k === (value || "s") ? "selected" : ""}>${l}</option>`).join("")}</select>`;
}

/**
 * <option>s für Effekt-Auswahlfelder in der eigenen Reihenfolge der Bibliothek.
 * Effekte ohne Ordner zuerst, dann je Ordner eine Gruppe „Ordner / Unterordner“.
 */
/** Name mit ♫, wenn der Effekt auf Musik oder Takt reagiert (für Auswahllisten, wo kein Symbol geht). */
export const fxLabel = (e) => e.name + (e.audio ? " ♫" : "");

export function effectOptions(effects, folders, selected, label = fxLabel) {
  const byId = new Map(effects.map((e) => [e.id, e]));
  const used = new Set();
  const opt = (e) => { used.add(e.id); return `<option value="${esc(e.id)}" ${e.id === selected ? "selected" : ""}>${esc(label(e))}</option>`; };
  const root = [];
  const groups = [];
  const walk = (items, path) => {
    const here = items.filter((it) => typeof it === "string" && byId.has(it)).map((it) => opt(byId.get(it)));
    if (!path) root.push(...here);
    else if (here.length) groups.push(`<optgroup label="${esc(path)}">${here.join("")}</optgroup>`);
    for (const it of items) if (it && typeof it === "object") walk(it.items || [], path ? `${path} / ${it.name}` : it.name);
  };
  walk((folders && folders.items) || [], "");
  const rest = effects.filter((e) => !used.has(e.id)).map(opt);   // nicht im Baum (sollte nicht vorkommen)
  return root.join("") + rest.join("") + groups.join("");
}

/** Ein Regler für ein Feld (Zahl, Farbe, Palette, Auswahl, Schalter). onChange(wert). */
export function fieldControl(name, spec, value, onChange) {
  const wrap = document.createElement("label");
  wrap.className = "field";
  wrap.title = spec.description || "";
  const title = `<span class="field-title">${esc(spec.title || name)}</span>`;
  if (spec.format === "color") {
    wrap.innerHTML = `${title}<input type="color" value="${esc(value)}">`;
    $("input", wrap).addEventListener("input", (e) => onChange(e.target.value));
  } else if (spec.format === "palette") {
    // Wie in LedFx: Verlauf als Leiste mit Farbpunkten. Punkt antippen = Farbe wählen, ziehen = Reihenfolge ändern,
    // freie Stelle in der Leiste antippen = dort eine Farbe einfügen. Darunter die einzelnen Felder und Vorlagen.
    wrap.classList.add("palette-field");
    const minN = spec.minItems || 1, maxN = spec.maxItems || 8;
    const render = (cols) => {
      const n = cols.length;
      wrap.innerHTML = `${title}
        <div class="pal-bar" style="--g:${gradientCss(cols)}" title="Freie Stelle antippen = Farbe einfügen, Punkt ziehen = verschieben">
          ${cols.map((c, i) => `<span class="pal-stop" data-stop="${i}" style="left:${n > 1 ? (i / (n - 1)) * 100 : 50}%;--c:${esc(c)}"></span>`).join("")}
        </div>
        <div class="palette">${cols.map((c, i) =>
        `<span class="swatch"><input type="color" value="${esc(c)}" data-i="${i}" aria-label="Farbe ${i + 1}">${n > minN
          ? `<button type="button" class="x" data-del="${i}" title="Farbe entfernen" aria-label="Farbe entfernen">${icon("x")}</button>` : ""}</span>`).join("")}
        ${n < maxN ? `<button type="button" class="btn small icon" data-add title="Farbe hinzufügen" aria-label="Farbe hinzufügen">${icon("plus")}</button>` : ""}
        <select class="pal-presets" data-preset aria-label="Verlauf-Vorlage" title="Fertigen Verlauf übernehmen"><option value="">Vorlage …</option>
          ${GRADIENTS.filter(([, g]) => g.length >= minN).map(([name, g], k) => `<option value="${k}">${esc(name)}</option>`).join("")}</select>
        <button type="button" class="btn small" data-flip title="Reihenfolge umdrehen">⇄</button></div>`;
    };
    let cols = [...value];
    render(cols);
    const commit = () => { render(cols); onChange([...cols]); };
    wrap.addEventListener("input", (e) => {
      if (e.target.dataset.i !== undefined) {
        cols[+e.target.dataset.i] = e.target.value;
        const bar = $(".pal-bar", wrap);
        bar.style.setProperty("--g", gradientCss(cols));
        const stop = $(`[data-stop="${e.target.dataset.i}"]`, wrap);
        if (stop) stop.style.setProperty("--c", e.target.value);
        onChange([...cols]);
      }
    });
    wrap.addEventListener("change", (e) => {
      if (e.target.matches("[data-preset]") && e.target.value !== "") {
        const g = GRADIENTS[+e.target.value][1];
        cols = g.slice(0, maxN);
        commit();
      }
    });
    wrap.addEventListener("click", (e) => {
      const del = e.target.closest("[data-del]");
      const add = e.target.closest("[data-add]");
      if (del) { cols.splice(+del.dataset.del, 1); commit(); }
      if (add) { cols.push(cols[cols.length - 1] || "#ffffff"); commit(); }
      if (e.target.closest("[data-flip]")) { cols.reverse(); commit(); }
      if (e.target.closest(".pal-bar, .pal-presets")) e.preventDefault();
      else if (e.target.type !== "color") e.preventDefault();
    });
    // Leiste: Punkt ziehen = verschieben, kurz antippen = Farbe wählen; freie Stelle = Farbe einfügen
    wrap.addEventListener("pointerdown", (e) => {
      const bar = e.target.closest(".pal-bar");
      if (!bar || e.button > 0) return;
      e.preventDefault();
      const r = bar.getBoundingClientRect();
      const tAt = (x) => Math.min(1, Math.max(0, (x - r.left) / r.width));
      const stop = e.target.closest("[data-stop]");
      if (!stop) {
        if (cols.length >= maxN) return;
        const t = tAt(e.clientX);
        const at = Math.min(cols.length, Math.max(1, Math.round(t * (cols.length - 1) + 0.5)));
        cols.splice(at, 0, colorAt(cols, t));
        commit();
        return;
      }
      let from = +stop.dataset.stop, moved = false;
      const x0 = e.clientX;
      bar.setPointerCapture(e.pointerId);
      const move = (ev) => {
        if (Math.abs(ev.clientX - x0) > 4) moved = true;
        if (!moved || cols.length < 2) return;
        const to = Math.round(tAt(ev.clientX) * (cols.length - 1));
        if (to !== from) {
          const [c] = cols.splice(from, 1);
          cols.splice(to, 0, c);
          from = to;
          render(cols);
          $(".pal-bar", wrap).setPointerCapture(ev.pointerId);
          $(".pal-bar", wrap).addEventListener("pointermove", move);
          $(".pal-bar", wrap).addEventListener("pointerup", up);
        }
      };
      const up = () => {
        if (moved) onChange([...cols]);
        else { const inp = $(`input[data-i="${from}"]`, wrap); if (inp) openPicker(inp); }
      };
      bar.addEventListener("pointermove", move);
      bar.addEventListener("pointerup", up, { once: true });
    });
  } else if (spec.enum) {
    const labels = spec.labels || {};
    wrap.innerHTML = `${title}<select>${spec.enum.map((v) =>
      `<option value="${esc(v)}" ${v === value ? "selected" : ""}>${esc(labels[v] || v)}</option>`).join("")}</select>`;
    $("select", wrap).addEventListener("change", (e) => onChange(e.target.value));
  } else if (spec.type === "boolean") {
    wrap.classList.add("check");
    wrap.innerHTML = `<input type="checkbox" ${value ? "checked" : ""}>${title}`;
    $("input", wrap).addEventListener("change", (e) => onChange(e.target.checked));
  } else if (spec.type === "number" || spec.type === "integer") {
    const step = stepOf(spec);
    const lo = spec.minimum ?? spec.exclusiveMinimum ?? 0;
    const hi = spec.maximum ?? spec.exclusiveMaximum ?? 1;
    wrap.innerHTML = `${title}<span class="range"><input type="range" min="${lo}" max="${hi}" step="${step}" value="${value}">
      <input type="number" min="${lo}" max="${hi}" step="${step}" value="${value}" aria-label="${esc(spec.title || name)} als Zahl"></span>`;
    const [r, n] = $$("input", wrap);
    const parse = (v) => (spec.type === "integer" ? parseInt(v, 10) : parseFloat(v));
    r.addEventListener("input", () => { n.value = r.value; onChange(parse(r.value)); });
    n.addEventListener("change", () => {
      const v = clamp(parse(n.value) || 0, lo, hi);
      n.value = v; r.value = v; onChange(v);
    });
  } else if (spec.format === "formula") {
    // Formel: breites Feld in Schreibmaschinenschrift, Vorschau schon beim Tippen
    wrap.classList.add("formula-field", "full");
    wrap.innerHTML = `${title}<textarea class="mono" rows="2" spellcheck="false" autocapitalize="off" autocomplete="off">${esc(value)}</textarea>`;
    let timer = null;
    $("textarea", wrap).addEventListener("input", (e) => {
      clearTimeout(timer);
      timer = setTimeout(() => onChange(e.target.value), 250);
    });
  } else {
    wrap.innerHTML = `${title}<input value="${esc(value)}">`;
    $("input", wrap).addEventListener("change", (e) => onChange(e.target.value));
  }
  return wrap;
}

// ---------- Formular-Dialog ----------

let dialogSubmit = null;

export function openForm(title, fields, onSubmit, { okLabel = "Speichern" } = {}) {
  $("#dialogTitle").textContent = title;
  $("#dialogError").textContent = "";
  $("#dialogOk").textContent = okLabel;
  $("#dialogBody").innerHTML = fields.map((f) => {
    const req = f.required ? "required" : "";
    const hint = f.hint ? `<span class="hint">${esc(f.hint)}</span>` : "";
    if (f.type === "checkbox") {
      return `<label class="check full"><input type="checkbox" name="${f.name}" ${f.value ? "checked" : ""}> ${esc(f.label)}</label>`;
    }
    if (f.type === "select") {
      const opts = f.options.map(([v, l]) =>
        `<option value="${esc(v)}" ${String(v) === String(f.value) ? "selected" : ""}>${esc(l)}</option>`).join("");
      return `<label>${esc(f.label)}<select name="${f.name}">${opts}</select>${hint}</label>`;
    }
    if (f.type === "textarea") {
      return `<label class="full">${esc(f.label)}<textarea name="${f.name}" rows="${f.rows || 6}">${esc(f.value)}</textarea>${hint}</label>`;
    }
    if (f.type === "info") {
      const tone = { ok: "ok", warn: "warnings", bad: "error" }[f.tone] || "muted";
      const ic = f.tone ? icon({ ok: "check", warn: "triangle-alert", bad: "x" }[f.tone]) : "";
      return `<p class="full small note ${tone}">${ic}<span>${esc(f.value)}</span></p>`;
    }
    const attrs = [f.min !== undefined ? `min="${f.min}"` : "", f.max !== undefined ? `max="${f.max}"` : "",
      f.step !== undefined ? `step="${f.step}"` : ""].join(" ");
    return `<label>${esc(f.label)}<input type="${f.type || "text"}" name="${f.name}" value="${esc(f.value)}" ${attrs} ${req}>${hint}</label>`;
  }).join("");
  dialogSubmit = onSubmit;
  // Auf Touch-Geräten nicht gleich ins erste Feld springen, sonst klappt sofort die Tastatur auf
  $("#dialogTitle").toggleAttribute("autofocus", window.matchMedia("(pointer: coarse)").matches);
  $("#dialog").showModal();
}

export function initDialog() {
  $("#dialogForm").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    if (ev.submitter && ev.submitter.value === "cancel") { $("#dialog").close(); return; }
    const values = {};
    for (const el of $$("[name]", $("#dialogBody"))) {
      values[el.name] = el.type === "checkbox" ? el.checked : el.value;
    }
    $("#dialogOk").disabled = true;
    try {
      await dialogSubmit(values);
      $("#dialog").close();
    } catch (e) {
      $("#dialogError").textContent = e.message;
      report(e.message);
    } finally {
      $("#dialogOk").disabled = false;
    }
  });
}
