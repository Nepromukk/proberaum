// Tab „System“: was das ganze Programm betrifft, mit Abschnitten links und einer Suche über alle Einstellungen.
// - Abschnitte: Raum (Maße, Wandnamen), Live-Knöpfe (Strobo), Anzeige, Daten & GitHub, Party-Player, Zugang (PIN),
//   Programm, dazu Wegweiser zu dem, was in Audio, MIDI und Geräte steht.
// - Suche: liest Beschriftungen und Überschriften aus System, Audio, MIDI und den Geräte-Werkzeugen
//   und springt hin (Tab öffnen, Audio-Schritt bzw. Geräte-Werkzeug wählen, Stelle kurz aufleuchten lassen).
// Geräte-Einstellungen (Typen, Strom, Ausgabe, Ausfall-Licht) baut devtools.js/setup.js im Tab Geräte.
// Alles speichert sofort beim Verlassen eines Felds. Aufbau: design-system/pages/system.md

import { $, $$, api, effectOptions, emit, esc, on, previewOn, renderWhenIdle, saveSettings, setPreview, store, toast } from "./core.js";
import { openHelp } from "./help.js";

let active = false;   // Tab System offen

export function initSettings() {
  on("state", () => {
    renderWhenIdle($("#sysData"), renderSystem);
    renderWhenIdle($("#sysView"), renderView);
    renderWhenIdle($("#sysRoom"), renderRoom);
    renderStrobe();
  });
  on("effects-changed", renderStrobe);
  on("tab", (name) => {
    active = name === "system";
    if (!active) return;
    pinStatus();
    $("#sysPreview").checked = previewOn();
    $("#sysVersion").textContent = $("#appVersion").textContent;
    requestAnimationFrame(markSection);
  });
  initFields();
  initPin();
  $("#partyPack").addEventListener("click", packParty);
  initNav();
  initSearch();
  pinStatus();
}

// ---------- Felder ----------

function initFields() {
  $("#gitAutoCommit").addEventListener("change", (e) => saveSettings({ git: { auto_commit: e.target.checked } }));
  $("#gitPush").addEventListener("change", (e) => saveSettings({ git: { push: e.target.checked } }));
  $("#previewFps").addEventListener("change", (e) => {
    const v = parseInt(e.target.value, 10);
    if (v >= 1 && v <= 60) saveSettings({ preview_fps: v });
    else e.target.value = store.state.settings.preview_fps;
  });
  $("#sysPreview").addEventListener("change", (e) => setPreview(e.target.checked));
  $("#sysRoom").addEventListener("change", saveRoom);
  $("#strobeEffect").addEventListener("change", (e) => saveSettings({ live: { strobe_effect: e.target.value } }));
  $("#roomEffect").addEventListener("change", (e) => saveSettings({ live: { room_effect: e.target.value } }));
  $("#sysHelp").addEventListener("click", () => openHelp("update"));
  $("#tab-system").addEventListener("click", (e) => {
    const c = e.target.closest("[data-sys-click]");
    if (c) { document.getElementById(c.dataset.sysClick).click(); return; }
    const j = e.target.closest("[data-sys-jump]");
    if (j) jumpTo(document.getElementById(j.dataset.sysJump));
  });
}

function renderSystem() {
  const st = store.state;
  const s = st.settings;
  $("#dataInfo").textContent = `Datenordner: ${st.data_dir}`;
  $("#gitState").textContent = st.git ? "Git aktiv" : "Git nicht verfügbar";
  $("#gitState").className = `badge ${st.git ? "ok" : "warn"}`;
  $("#gitAutoCommit").checked = s.git.auto_commit;
  $("#gitPush").checked = s.git.push;
  $("#gitAutoCommit").disabled = $("#gitPush").disabled = !st.git;
  $("#sysVersion").textContent = $("#appVersion").textContent;
}

function renderView() {
  $("#previewFps").value = store.state.settings.preview_fps;
}

function renderRoom() {
  const r = store.state.settings.room;
  $("#roomW").value = r.width_m;
  $("#roomD").value = r.depth_m;
  $("#roomH").value = r.height_m;
  r.wall_names.forEach((n, i) => { $(`#wall${i}`).value = n; });
}

function saveRoom(ev) {
  const r = store.state.settings.room;
  const id = ev.target.id;
  if (id.startsWith("wall")) {
    const names = [0, 1, 2, 3].map((i) => $(`#wall${i}`).value.trim());
    if (names.some((n) => !n)) { toast("Wandnamen dürfen nicht leer sein", true); renderRoom(); return; }
    saveSettings({ room: { wall_names: names } });
    return;
  }
  const key = { roomW: "width_m", roomD: "depth_m", roomH: "height_m" }[id];
  const v = parseFloat(ev.target.value);
  if (!key) return;
  if (!(v > 0)) { renderRoom(); return; }
  if (v !== r[key]) saveSettings({ room: { [key]: v } });
}

// Auswahl für die Live-Knöpfe: Strobo und Raumlicht spielen je einen Effekt aus der Bibliothek
function renderStrobe() {
  const st = store.state;
  if (!st) return;
  for (const [id, key] of [["#strobeEffect", "strobe_effect"], ["#roomEffect", "room_effect"]]) {
    const sel = $(id);
    if (document.activeElement === sel) continue;
    const html = effectOptions(st.effects, st.effect_folders, st.settings.live[key]);
    if (sel.dataset.h !== html) { sel.dataset.h = html; sel.innerHTML = html; }
    sel.value = st.settings.live[key];
  }
}

// ---------- Zugang (PIN) ----------

async function pinStatus() {
  try {
    const r = await api("GET", "/api/pin");
    $("#pinState").textContent = r.set ? "PIN aktiv" : "ohne PIN";
    $("#pinState").className = "badge " + (r.set ? "ok" : "");
    $("#pinClear").disabled = !r.set;
    $("#pinLogout").hidden = !r.set || r.local;
  } catch (e) { $("#pinError").textContent = e.message; }
}

function initPin() {
  $("#pinForm").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    $("#pinError").textContent = "";
    try {
      await api("PUT", "/api/pin", { pin: $("#pinNew").value });
      $("#pinNew").value = "";
      toast("PIN gesetzt. Andere Geräte fragen beim nächsten Öffnen des Editors danach.");
      pinStatus();
    } catch (e) { $("#pinError").textContent = e.message; }
  });
  $("#pinClear").addEventListener("click", async () => {
    if (!confirm("PIN entfernen? Dann kann jeder im WLAN den Editor öffnen.")) return;
    try { await api("PUT", "/api/pin", { pin: null }); toast("PIN entfernt"); pinStatus(); }
    catch (e) { $("#pinError").textContent = e.message; }
  });
  $("#pinLogout").addEventListener("click", async () => {
    await api("POST", "/api/pin/logout", {}).catch(() => {});
    location.reload();
  });
}

// ---------- Party-Player ----------

async function packParty() {
  const btn = $("#partyPack");
  const out = $("#partyResult");
  btn.disabled = true;
  out.innerHTML = "";
  try {
    const r = await api("GET", "/api/party");
    const url = URL.createObjectURL(new Blob([JSON.stringify(r.party)], { type: "application/json" }));
    const a = document.createElement("a");
    a.href = url;
    a.download = r.name;
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 10000);
    const n = (k, one, many) => `${k} ${k === 1 ? one : many}`;
    out.innerHTML = `<p class="small"><b>${esc(r.name)}</b> mit ${n(r.effects, "Effekt", "Effekten")}, ${n(r.presets, "Preset", "Presets")} und ${n(r.devices, "Gerät", "Geräten")}.</p>`
      + (r.problems.length ? `<p class="error">Nicht dabei oder auffällig:</p><ul class="small">${r.problems.map((p) => `<li>${esc(p)}</li>`).join("")}</ul>` : "");
  } catch (e) {
    out.innerHTML = `<p class="error">${esc(e.message)}</p>`;
  } finally {
    btn.disabled = false;
  }
}

// ---------- Abschnitte links ----------

function initNav() {
  $(".sys-nav").addEventListener("click", (e) => {
    const b = e.target.closest("[data-sys-sec]");
    if (!b) return;
    const sec = document.getElementById(b.dataset.sysSec);
    sec.scrollIntoView({ block: "start", behavior: "smooth" });
    setCurrent(b.dataset.sysSec);
  });
  let queued = false;
  window.addEventListener("scroll", () => {
    if (!active || queued) return;
    queued = true;
    requestAnimationFrame(() => { queued = false; markSection(); });
  }, { passive: true });
}

function setCurrent(id) {
  for (const b of $$(".sys-nav [data-sys-sec]")) b.setAttribute("aria-current", String(b.dataset.sysSec === id));
}

// Der Abschnitt, dessen Anfang zuletzt unter der Kopfzeile durchgelaufen ist
function markSection() {
  const secs = $$("#tab-system .sys-sec");
  if (!secs.length) return;
  const top = (parseFloat(getComputedStyle(document.documentElement).getPropertyValue("--topbar-h")) || 64) + 40;
  let cur = secs[0].id;
  for (const s of secs) if (s.getBoundingClientRect().top <= top) cur = s.id;
  // Ganz unten angekommen: der letzte Abschnitt, auch wenn er kurz ist
  if (window.innerHeight + window.scrollY >= document.documentElement.scrollHeight - 2) cur = secs[secs.length - 1].id;
  setCurrent(cur);
}

// ---------- Springen ----------

/** Zu einem Element in einem beliebigen Tab springen: Tab öffnen, Audio-Schritt oder Geräte-Werkzeug wählen, aufleuchten. */
export function jumpTo(el) {
  if (!el) return;
  const tab = el.closest(".tab");
  if (!tab) return;
  emit("show-tab", tab.id.slice(4));
  const panel = el.closest(".audio-panel");
  if (panel) document.getElementById(`as-${panel.id.slice(3)}`)?.click();
  const pane = el.closest(".gx-tool-pane");
  if (pane) emit("gx-select", { sel: `tool:${pane.id.slice(4)}` });
  if (el === tab || el === panel || el === pane) return;
  requestAnimationFrame(() => requestAnimationFrame(() => flash(el)));
}

function flash(el) {
  const target = el.matches("h2, h3, h4") ? el.closest(".card, .gx-thead") || el : el;
  target.scrollIntoView({ block: "center", behavior: "smooth" });
  target.classList.remove("gx-flash");
  void target.offsetWidth;
  target.classList.add("gx-flash");
  const field = el.matches("input, select, textarea") ? el : el.querySelector?.("input, select, textarea");
  if (field && !field.disabled && matchMedia("(pointer: fine)").matches) field.focus({ preventScroll: true });
}

// ---------- Suche über alle Einstellungen ----------

// Wo gesucht wird: Tab, Bereich darin und wie der Bereich heißt
const SCOPES = [
  { root: "#tab-system .sys-sec:not(.sys-links)", name: () => "System" },
  { root: "#tab-audio .audio-panel", name: (p) => `Audio › ${document.getElementById(`as-${p.id.slice(3)}`)?.getAttribute("aria-label") || ""}` },
  { root: "#tab-midi", name: () => "MIDI" },
  { root: "#tab-geraete .gx-tool-pane", name: (p) => `Geräte › ${text(p.querySelector(".gx-thead h2"))}` },
];
const SKIP = "input, select, textarea, option, button, svg, script, .pc-tag, .tag-pc, .readout, .hint, .badge";
const MAX = 12;

const text = (el) => (el ? el.textContent.replace(/\s+/g, " ").trim() : "");

// Eigener Text einer Beschriftung, ohne Auswahllisten, Werte und Zusätze
function ownText(el) {
  let out = "";
  for (const n of el.childNodes) {
    if (n.nodeType === 3) out += n.textContent;
    else if (n.nodeType === 1 && !n.matches(SKIP)) out += " " + ownText(n);
  }
  return out.replace(/\s+/g, " ").trim();
}

// Klein, ohne Akzente, gleiche Länge wie das Original (für die Markierung)
const fold = (s) => Array.from(s, (c) => {
  const f = c.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
  return f.length === 1 ? f : c.toLowerCase();
}).join("");

// Ausgeblendet, weil es hier nicht gilt (z. B. ASIO nur unter Windows); Tabs, Schritte und Werkzeuge zählen nicht
function switchedOff(el, root) {
  for (let n = el; n && n !== root; n = n.parentElement) if (n.hidden) return true;
  return false;
}

function buildIndex() {
  const list = [];
  for (const scope of SCOPES) {
    for (const root of $$(scope.root)) {
      const area = scope.name(root);
      for (const el of root.querySelectorAll("h2, h3, label")) {
        if (switchedOff(el, root) || el.closest(".gx-thead")) continue;
        const title = el.matches("label") ? ownText(el) : text(el);
        if (!title || title.length > 80) continue;
        const card = el.closest(".card");
        const head = card && card !== el ? text(card.querySelector(".card-head h2, .card-head h3, :scope > h3")) : "";
        const path = [area, head && head !== title ? head : ""].filter(Boolean).join(" › ");
        // Suchwörter eines Abschnitts (data-sys-keys) hängen nur an seiner Überschrift
        const sec = el.matches("h2") ? el.closest("[data-sys-keys]") : null;
        const keys = [el.title, text(el.querySelector(".hint")), sec ? sec.dataset.sysKeys : ""].join(" ");
        list.push({ el, title, path, keys });
      }
      // Werkzeug selbst (z. B. „Strom & Netzteile“)
      const tool = root.querySelector(":scope > .gx-thead");
      if (tool) list.push({ el: root, title: text(tool.querySelector("h2")), path: "Geräte", keys: text(tool.querySelector("p")) });
    }
  }
  return list;
}

function search(q) {
  const words = fold(q).split(/\s+/).filter(Boolean);
  if (!words.length) return { hits: [], more: 0, words };
  const seen = new Set();
  const hits = [];
  buildIndex().forEach((e, i) => {
    const t = fold(e.title);
    const all = `${t} ${fold(e.path)} ${fold(e.keys)}`;
    if (!words.every((w) => all.includes(w))) return;
    const key = `${e.title}|${e.path}`;
    if (seen.has(key)) return;
    seen.add(key);
    const score = words.every((w) => t.startsWith(w) || t.includes(" " + w)) ? 3 : words.every((w) => t.includes(w)) ? 2 : 1;
    hits.push({ ...e, score, i });
  });
  hits.sort((a, b) => b.score - a.score || a.i - b.i);
  return { hits: hits.slice(0, MAX), more: Math.max(0, hits.length - MAX), words };
}

function mark(s, words) {
  const f = fold(s);
  const on = new Array(s.length).fill(false);
  for (const w of words) {
    for (let at = f.indexOf(w); at >= 0; at = f.indexOf(w, at + 1)) on.fill(true, at, at + w.length);
  }
  let out = "";
  for (let i = 0; i < s.length;) {
    let j = i;
    while (j < s.length && on[j] === on[i]) j++;
    out += on[i] ? `<mark>${esc(s.slice(i, j))}</mark>` : esc(s.slice(i, j));
    i = j;
  }
  return out;
}

function initSearch() {
  const input = $("#sysSearch"), list = $("#sysResults"), info = $("#sysSearchInfo");
  const infoText = info.textContent;
  let hits = [];
  const show = () => {
    const q = input.value.trim();
    const r = search(q);
    hits = r.hits;
    list.hidden = !hits.length;
    list.innerHTML = hits.map((h, i) => `<li><button type="button" class="sys-hit" data-hit="${i}"><b>${mark(h.title, r.words)}</b><small>${esc(h.path)}</small></button></li>`).join("");
    info.textContent = !q ? infoText
      : !hits.length ? `Nichts gefunden für „${q}“. Anders schreiben oder kürzer suchen.`
        : `${hits.length + r.more} Treffer${r.more ? `, die ersten ${hits.length} hier. Genauer suchen für weniger` : ""}. Antippen springt hin.`;
  };
  input.addEventListener("input", show);
  input.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && hits.length) { e.preventDefault(); jumpTo(hits[0].el); }
    else if (e.key === "ArrowDown" && hits.length) { e.preventDefault(); list.querySelector("button").focus(); }
    else if (e.key === "Escape" && input.value) { e.preventDefault(); input.value = ""; show(); }
  });
  list.addEventListener("click", (e) => {
    const b = e.target.closest("[data-hit]");
    if (b) jumpTo(hits[+b.dataset.hit].el);
  });
  list.addEventListener("keydown", (e) => {
    const btns = $$("#sysResults button");
    const i = btns.indexOf(document.activeElement);
    const to = { ArrowDown: i + 1, ArrowUp: i - 1 }[e.key];
    if (to == null) return;
    e.preventDefault();
    (to < 0 ? input : btns[Math.min(to, btns.length - 1)]).focus();
  });
}
