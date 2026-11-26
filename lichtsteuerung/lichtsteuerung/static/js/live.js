// Live-Ansicht: Szenen, Master, Blackout, Einfrieren, Flash/Strobo zum Halten, Tap und Fader der Szene.
// Läuft ohne PIN, nutzt nur die Live-Aktionen.

import { $, $$, action, api, connect, esc, icon, keepAwake, on, toast } from "./core.js";

let panel = { scenes: [] };
let live = null;          // letzter Live-Status
let liveAt = 0;           // Empfangszeit (performance.now)
let activeScene = null;
let faderKey = "";        // welche Fader gerade aufgebaut sind

// ---------- Daten ----------

async function loadPanel() {
  try {
    panel = await api("GET", "/api/live/panel");
    renderScenes();
    renderFaders(true);
  } catch (e) { toast("Szenen nicht geladen: " + e.message, true); }
  try {
    const pin = await api("GET", "/api/pin");
    const locked = pin.set && !pin.ok;
    $("#editorLink").innerHTML = icon(locked ? "lock" : "settings");
    $("#editorLink").title = locked ? "Editor (mit PIN)" : "Editor";
  } catch { /* egal */ }
}

// ---------- Szenen ----------

function renderScenes() {
  const box = $("#scenes");
  if (!panel.scenes.length) {
    box.innerHTML = `<p class="live-empty">Noch keine Szenen. Im Editor unter „Szenen“ anlegen.</p>`;
    return;
  }
  const modified = live && live.scene && live.scene.modified;
  box.innerHTML = panel.scenes.map((s, i) => {
    const on = s.id === activeScene;
    return `<button class="live-scene ${on ? "active" : ""}" data-scene="${esc(s.id)}" style="--c:${esc(s.color)}"
      aria-pressed="${on}" title="${esc(s.description)}">
      ${i < 9 ? `<span class="key" aria-hidden="true">${i + 1}</span>` : ""}
      ${on ? icon("check", "check-mark") : ""}
      <span class="name">${esc(s.name)}</span>
      ${on && modified ? '<span class="changed">im Editor geändert</span>' : ""}
    </button>`;
  }).join("");
  const cur = panel.scenes.find((s) => s.id === activeScene);
  $("#sceneState").textContent = cur ? `· ${cur.name}` : "";
}

function activate(id) {
  action("scene.activate", { scene: id });
  activeScene = id;          // sofort zeigen, der Status bestätigt
  renderScenes();
  renderFaders(true);
}

// ---------- Fader der aktiven Szene ----------

const faderTimers = {};
function renderFaders(force = false) {
  const scene = panel.scenes.find((s) => s.id === activeScene);
  const faders = scene ? scene.faders : [];
  const key = (scene ? scene.id : "") + faders.map((f) => f.index + f.name).join();
  if (key === faderKey && !force) return;
  faderKey = key;
  $("#faderBox").hidden = !faders.length;
  $("#faders").innerHTML = faders.map((f) => `
    <label class="live-fader">
      <span>${esc(f.name)}</span><span class="readout" data-val="${f.index}">–</span>
      <input type="range" class="big-range" min="0" max="1" step="0.01" data-fader="${f.index}" aria-label="${esc(f.name)}">
    </label>`).join("");
  for (const el of $$("[data-fader]")) {
    const i = +el.dataset.fader;
    el.addEventListener("input", () => {
      showRange(el);
      $(`[data-val="${i}"]`).textContent = Math.round(el.value * 100) + " %";
      if (faderTimers[i]) return;
      faderTimers[i] = setTimeout(() => { faderTimers[i] = null; action("fader.set", { index: i, value: parseFloat(el.value) }); }, 40);
    });
  }
  updateFaders();
}

function updateFaders() {
  if (!live || !live.audio) return;
  for (const el of $$("[data-fader]")) {
    const i = +el.dataset.fader;
    if (!busy(el)) {
      el.value = live.audio.faders[i - 1];
      showRange(el);
      $(`[data-val="${i}"]`).textContent = Math.round(el.value * 100) + " %";
    }
  }
}

// ---------- Regler ----------

const dragging = new Set();
const busy = (el) => dragging.has(el) || document.activeElement === el && el.matches(":focus-visible");
function trackDrag(el) {
  el.addEventListener("pointerdown", () => dragging.add(el));
  const end = () => setTimeout(() => dragging.delete(el), 400);   // Status kurz nicht drüberschreiben
  el.addEventListener("pointerup", end);
  el.addEventListener("pointercancel", end);
}
// Füllstand für Chrome/Safari (Firefox hat ::-moz-range-progress)
const showRange = (el) => el.style.setProperty("--p", `${el.value * 100}%`);

function initMaster() {
  const m = $("#liveMaster");
  trackDrag(m);
  let timer = null;
  m.addEventListener("input", () => {
    showRange(m);
    $("#liveMasterVal").textContent = Math.round(m.value * 100) + " %";
    if (timer) return;
    timer = setTimeout(() => { timer = null; action("master.set", { value: parseFloat(m.value) }); }, 40);
  });
  document.addEventListener("pointerdown", (e) => { if (e.target.matches("[data-fader]")) dragging.add(e.target); });
  document.addEventListener("pointerup", (e) => { if (e.target.matches("[data-fader]")) setTimeout(() => dragging.delete(e.target), 400); });
}

// ---------- Knöpfe ----------

/** Halten-Knopf: "an" beim Drücken und alle 0,4 s erneut, "aus" beim Loslassen.
 *  Bricht das WLAN ab, schaltet der Server nach 1,2 s ohne Nachricht selbst aus. */
function holdButton(el, name) {
  let timer = null;
  const start = () => {
    if (timer) return;
    el.classList.add("on");
    el.setAttribute("aria-pressed", "true");
    action(name, { on: true });
    timer = setInterval(() => action(name, { on: true }), 400);
  };
  const stop = () => {
    if (!timer) return;
    clearInterval(timer);
    timer = null;
    el.classList.remove("on");
    el.setAttribute("aria-pressed", "false");
    action(name, { on: false });
  };
  el.addEventListener("pointerdown", (e) => {
    e.preventDefault();
    try { el.setPointerCapture(e.pointerId); } catch { /* synthetische Zeiger */ }
    start();
  });
  for (const ev of ["pointerup", "pointercancel", "lostpointercapture"]) el.addEventListener(ev, stop);
  el.addEventListener("contextmenu", (e) => e.preventDefault());   // langes Drücken: kein Menü
  el.addEventListener("keydown", (e) => { if ((e.key === " " || e.key === "Enter") && !e.repeat) { e.preventDefault(); start(); } });
  el.addEventListener("keyup", (e) => { if (e.key === " " || e.key === "Enter") stop(); });
  window.addEventListener("blur", stop);
  document.addEventListener("visibilitychange", () => { if (document.hidden) stop(); });
  return { start, stop };
}

const holds = {};
function initButtons() {
  holds.f = holdButton($("#liveFlash"), "live.flash");
  holds.s = holdButton($("#liveStrobe"), "live.strobe");
  $("#liveBlackout").addEventListener("click", () => action("blackout.toggle"));
  $("#liveFreeze").addEventListener("click", () => action("live.freeze_toggle"));
  $("#liveTap").addEventListener("click", () => action("tempo.tap"));
  $("#scenes").addEventListener("click", (e) => {
    const b = e.target.closest("[data-scene]");
    if (b) activate(b.dataset.scene);
  });
  if (document.fullscreenEnabled) {
    $("#fullscreen").hidden = false;
    $("#fullscreen").addEventListener("click", () => {
      if (document.fullscreenElement) document.exitFullscreen();
      else document.documentElement.requestFullscreen().catch(() => {});
    });
    document.addEventListener("fullscreenchange", () => {
      $("#fullscreen").innerHTML = icon(document.fullscreenElement ? "minimize" : "maximize");
    });
  }
}

function initKeys() {
  const typing = () => ["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement.tagName)
    && document.activeElement.type !== "range";
  document.addEventListener("keydown", (e) => {
    if (e.ctrlKey || e.metaKey || e.altKey || typing()) return;
    const k = e.key.toLowerCase();
    if (k === "f" && !e.repeat) holds.f.start();
    else if (k === "s" && !e.repeat) holds.s.start();
    else if (e.repeat) return;
    else if (k === "t") action("tempo.tap");
    else if (k === "b") action("blackout.toggle");
    else if (k === "e") action("live.freeze_toggle");
    else if (/^[1-9]$/.test(k) && panel.scenes[+k - 1]) activate(panel.scenes[+k - 1].id);
  });
  document.addEventListener("keyup", (e) => {
    const k = e.key.toLowerCase();
    if (k === "f") holds.f.stop();
    if (k === "s") holds.s.stop();
  });
}

// ---------- Status ----------

function onLive(l) {
  live = l;
  liveAt = performance.now();
  const eng = l.engine || {};
  const rt = eng.runtime || {};
  const st = eng.live || {};
  const m = $("#liveMaster");
  if (!dragging.has(m) && rt.master !== undefined) {
    m.value = rt.master;
    showRange(m);
    $("#liveMasterVal").textContent = Math.round(rt.master * 100) + " %";
  }
  setToggle($("#liveBlackout"), !!rt.blackout, "Blackout an", "Blackout");
  setToggle($("#liveFreeze"), !!st.frozen, "Eingefroren", "Einfrieren");
  const a = l.audio || {};
  $("#bpm").textContent = a.bpm ? Math.round(a.bpm) : "–";
  const scene = l.scene ? l.scene.active : null;
  if (scene !== activeScene || (l.scene && l.scene.modified) !== lastModified) {
    activeScene = scene;
    lastModified = l.scene && l.scene.modified;
    renderScenes();
  }
  renderFaders();
  updateFaders();
}
let lastModified = false;

function setToggle(el, on, onText, offText) {
  el.classList.toggle("on", on);
  el.setAttribute("aria-pressed", String(on));
  const span = $("span", el);
  if (span.textContent !== (on ? onText : offText)) span.textContent = on ? onText : offText;
}

// Beat zwischen den Status-Updates (4 pro Sekunde) selbst weiterrechnen
const reduced = window.matchMedia("(prefers-reduced-motion: reduce)");
function animate() {
  requestAnimationFrame(animate);
  const a = live && live.audio;
  if (!a || !a.bpm) return;
  const pos = a.beat_pos + ((performance.now() - liveAt) / 1000) * a.bpm / 60;
  const beat = ((Math.floor(pos) % 4) + 4) % 4;
  const flash = reduced.matches ? 1 : 1 - (pos - Math.floor(pos));
  $$(".beat-cell").forEach((el, i) => {
    el.classList.toggle("on", i === beat);
    el.style.opacity = i === beat ? 0.4 + 0.6 * flash : 1;
  });
}

// ---------- Start ----------

// Ohne WebSocket (z. B. Proxy, WLAN wackelt) per HTTP weiter: Status jede Sekunde abfragen, Knöpfe gehen
// ohnehin über HTTP, wenn der WebSocket fehlt. "Keine Verbindung" nur, wenn auch das scheitert.
let wsOpen = false;
let httpOk = true;
const showOffline = () => { $("#offline").hidden = wsOpen || httpOk; };
on("connection", (ok) => { wsOpen = ok; showOffline(); });
setInterval(async () => {
  if (wsOpen) return;
  try { onLive(await api("GET", "/api/live")); httpOk = true; } catch { httpOk = false; }
  showOffline();
}, 1000);
on("live", onLive);
on("ws:scenes", loadPanel);
on("effects-changed", loadPanel);
initMaster();
initButtons();
initKeys();
loadPanel();
connect({ onOpen: loadPanel, frames: false });
requestAnimationFrame(animate);
keepAwake();
document.addEventListener("pointerdown", keepAwake, { once: true });   // manche Browser wollen erst eine Berührung
