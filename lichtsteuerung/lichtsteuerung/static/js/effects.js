// Tab „Effekte": Bibliothek, Editor mit Ebenen und Modulation, Entwurfs-Vorschau, KI per Copy & Paste.
// Jede Änderung geht sofort als Entwurf an den Server (nur Vorschau, nie an die Geräte),
// erst „Live schalten" oder „Live bearbeiten" bringt den Effekt auf die Lampen.

import { $, $$, action, api, debounce, download, esc, fieldControl, icon, on, openForm, previewOn, roomDevices, store, targetLabel, targetOptions, toast, unitSelect } from "./core.js";
import { RoomView } from "./room.js";
import { hexToRgb, hsvToRgb, rgbToHex, rgbToHsv } from "./colorpick.js";
import { folderList, folderOf, initDrag, isFolder, itemsOf, newFolderId } from "./fxtree.js";
import { configure as configureGraphs, formulaGraph, framesNow, latest, liveDot, modGraphs, pickDevice, pushFrames, pushInfo, setDevice, sourceKind, startLoop } from "./fxgraph.js";
import { blendControl, layersNow, pixelView, playerBar, signalBar, stackStrips } from "./fxview.js";
import { SHAPES, shapeView } from "./fxshape.js";
import { bigView } from "./fxbig.js";
import { initOrder, openOrder } from "./order.js";

let catalog = null;
let list = [];
let folders = { items: [] };   // Ordnerbaum (effect-folders.json)
let cur = null;          // {id, effect, preset, folder, after}: preset = ID des bearbeiteten Presets, null = der Effekt selbst
let savedJson = "";
let savedFolder = null;
let importNotes = [];    // was beim Übernehmen einer KI-Antwort korrigiert wurde (showWarnings)
const tagFilter = new Set();
let sortMode = loadPref("fx.sort", "custom");
let audioFilter = loadPref("fx.audio", "all");   // all | audio (reagiert auf Musik) | calm (reagiert nicht)
let profileOnly = !!loadPref("fx.profile", false);   // nur Effekte, die Bänder/Rollen des eingestellten Soundprofils nutzen
let bandSig = "";
// Beim Öffnen der Seite sind alle Ordner zu. Was man aufklappt, bleibt offen, bis die Seite neu geladen wird
const openFolders = new Set();
// Bei Suche und Schlagwörtern stehen Ordner mit Treffern offen. Einklappen geht trotzdem, gilt aber nur für diese Suche
const searchClosed = new Set();
let searchSig = "";
let searchingNow = false;
let filteringNow = false;
let shownMatch = () => true;   // Filter der Liste (Suche, Schlagwörter, Musik, Soundprofil), für „Exportieren“

function loadPref(key, fallback) {
  try { const v = localStorage.getItem(key); return v === null ? fallback : JSON.parse(v); } catch { return fallback; }
}
function savePref(key, value) {
  try { localStorage.setItem(key, JSON.stringify(value)); } catch { /* egal: dann merkt es sich der Browser nicht */ }
}
let target = "*";
// Was gerade auf den Lampen läuft: Effekt-ID → [{target, preset}]; dazu ungespeicherte Stände aus dem Editor
let liveFx = new Map();
let liveInline = [];
let liveKey = "";
let liveEdit = false;
let big = null;          // Großansicht (fxbig.js)
// Ebenen: gewählte Ebene im Inspektor und Solo (nur Vorschau, wird nicht gespeichert). Beide hängen am Objekt,
// damit sie beim Umsortieren mitwandern.
let selLayer = null;
// Rückgängig/Wiederholen: Schnappschüsse von Effekt und Ordner. Schnelle Änderungen hintereinander
// (z. B. ein Regler wird gezogen) zählen als ein Schritt.
const UNDO_MAX = 100;
const UNDO_GROUP_MS = 700;
let undoStack = [];
let redoStack = [];
let lastSnap = "";
let lastChangeAt = 0;
let restoring = false;
const solo = new Set();
let active = false;
let room = null;

const isDirty = () => cur && (JSON.stringify(cur.effect) !== savedJson || (cur.folder ?? "") !== (savedFolder ?? ""));

export async function initEffects() {
  // Vorschau: Raum (3D/Draufsicht) oder Pixel je Gerät; darunter Einfrieren und Zeitlupe (zeigen framesNow())
  room = new RoomView($("#fxRoom"), { mode: "3d", source: "draft", frames: framesNow });
  const pixels = pixelView(targetDevices, layerName, (b) => catalog.layer.blend.labels?.[b] || b);
  pixels.hidden = true;
  const player = playerBar(() => room.request());
  $("#fxRoom").after(pixels, player);
  // Großansicht: Vorschau bildschirmfüllend, Regler der Ebene und X/Y-Pad darüber
  big = bigView({ effect: () => cur && cur.effect, layerName, numericParams, specOf: paramSpecOf, liveValue, frames: framesNow,
    selected: () => (cur ? cur.effect.layers.indexOf(selLayer) : -1), onChange: () => changed(), onClose: () => { if (cur) renderLayers(); } });
  $("[data-fxbig]").addEventListener("click", () => big.open());
  $$("[data-fxview]").forEach((b) => b.addEventListener("click", () => {
    const v = b.dataset.fxview;
    $("#fxRoom").hidden = v === "pixel";
    pixels.hidden = v !== "pixel";
    if (v !== "pixel") { room.setMode(v); room.resize(); }
    $$("[data-fxview]").forEach((x) => {
      x.classList.toggle("active", x === b);
      x.setAttribute("aria-pressed", String(x === b));
    });
  }));
  on("state", () => {
    $("#fxTarget").innerHTML = targetOptions(target);
    // Anderes Soundprofil geladen oder Bänder geändert: Liste neu filtern
    const sig = currentBands().join(",");
    if (sig !== bandSig) { bandSig = sig; renderList(); }
  });
  on("effects-changed", refreshList);
  on("live", onLive);
  $("#fxLiveNow").addEventListener("click", (e) => {
    const stop = e.target.closest("[data-fx-stop], [data-target-stop], [data-stop-all]");
    if (stop) {
      if (stop.dataset.fxStop) action("live.stop", { effect: stop.dataset.fxStop });
      else if (stop.dataset.targetStop) action("live.stop", { target: stop.dataset.targetStop });
      else action("live.stop", {});
      return;
    }
    const b = e.target.closest("[data-fx-open]");
    if (b) openEffect(b.dataset.fxOpen);
  });
  on("preview", () => pushDraft());
  on("tab", (name) => {
    active = name === "effekte";
    if (active) { room.resize(); pushDraft(); markBarAway(); } else api("POST", "/api/draft", { effect: null }).catch(() => {});
    if (!active) showTestSection("");   // ohne Entwurf vergisst das Programm den Test-Abschnitt
  });
  initTestButtons();
  $("#fxTarget").addEventListener("change", (e) => { target = e.target.value; pushDraft(); });
  $("#fxSearch").addEventListener("input", renderList);
  $("#fxSort").value = sortMode;
  $("#fxSort").addEventListener("change", (e) => { sortMode = e.target.value; savePref("fx.sort", sortMode); renderList(); });
  $("#fxNewFolder").addEventListener("click", newFolder);
  $("#fxAudioFilter").addEventListener("click", (e) => {
    const b = e.target.closest("[data-audio]");
    if (!b) return;
    audioFilter = b.dataset.audio;
    savePref("fx.audio", audioFilter);
    renderList();
  });
  $("#fxProfileOnly").checked = profileOnly;
  $("#fxProfileOnly").addEventListener("change", (e) => {
    profileOnly = e.target.checked;
    savePref("fx.profile", profileOnly);
    renderList();
  });
  $("#fxTags").addEventListener("click", (e) => {
    const chip = e.target.closest("[data-tag]");
    if (!chip) return;
    const t = chip.dataset.tag;
    if (tagFilter.has(t)) tagFilter.delete(t); else tagFilter.add(t);
    renderList();
  });
  initDrag($("#fxList"), () => folders, (tree) => {
    folders = tree;
    renderList();
    saveFolders(tree);
  });
  $("#fxToggle").addEventListener("click", () => setListCollapsed(!$(".fx-list").classList.contains("collapsed")));
  setListCollapsed(NARROW.matches);
  NARROW.addEventListener("change", (m) => setListCollapsed(m.matches));
  $("#fxList").addEventListener("click", (e) => {
    const edit = e.target.closest("[data-folder-edit]");
    if (edit) return editFolder(edit.dataset.folderEdit);
    const head = e.target.closest("[data-toggle]");
    if (head) return toggleFolder(head.dataset.toggle);
    const item = e.target.closest("[data-fx]");
    if (item) {
      openEffect(item.dataset.fx);
      if (NARROW.matches) setListCollapsed(true);
    }
  });
  $("#fxNew").addEventListener("click", () => {
    if (!confirmDiscard()) return;
    setCurrent(null, { name: "Neuer Effekt", description: "", brightness: 1, speed: 1, mods: [],
      layers: [layerFromDefaults("gradient")] }, true, null, { folder: cur ? cur.folder : "" });
  });
  $("#fxExport").addEventListener("click", exportCurrent);
  $("#fxExportMany").addEventListener("click", exportMany);
  $("#fxDuplicate").addEventListener("click", () => {
    if (!cur) return;
    setCurrent(null, { ...structuredClone(cur.effect), name: cur.effect.name + " (Kopie)" }, true, null,
      { folder: cur.folder, after: cur.id });
  });
  $("#fxPreset").addEventListener("change", (e) => {
    const pid = e.target.value;
    if (pid) openPreset(cur.id, pid); else openEffect(cur.id);
  });
  $("#fxPresetSave").addEventListener("click", savePreset);
  $("#fxPresetDelete").addEventListener("click", deletePreset);
  $("#fxSave").addEventListener("click", () => save(false));
  $("#fxSaveNew").addEventListener("click", () => save(true));
  $("#fxDelete").addEventListener("click", remove);
  $("#fxRevert").addEventListener("click", () => {
    if (cur && cur.id) cur.preset ? openPreset(cur.id, cur.preset, true) : openEffect(cur.id, true);
  });
  $("#fxLive").addEventListener("click", goLive);
  $("#fxStop").addEventListener("click", () => {
    if (liveEdit) { liveEdit = false; $("#fxLiveEdit").checked = false; }
    action("live.stop", { target });
  });
  initPanes();
  initMenu();
  window.addEventListener("scroll", markBarAway, { passive: true });
  window.addEventListener("resize", markBarAway);
  document.addEventListener("keydown", (e) => {
    if (!active || !(e.ctrlKey || e.metaKey) || e.key.toLowerCase() !== "s") return;
    e.preventDefault();
    if (cur && isDirty()) save(false);
  });
  $("#fxUndo").addEventListener("click", undo);
  $("#fxRedo").addEventListener("click", redo);
  document.addEventListener("keydown", (e) => {
    if (!active || !cur || !(e.ctrlKey || e.metaKey) || e.altKey) return;
    const k = e.key.toLowerCase();
    const isUndo = k === "z" && !e.shiftKey;
    const isRedo = k === "y" || (k === "z" && e.shiftKey);
    if (!isUndo && !isRedo) return;
    if (typingIn(e.target) || document.querySelector("dialog[open]")) return;   // dort gilt das Rückgängig des Browsers
    e.preventDefault();
    if (isUndo) undo(); else redo();
  });
  $("#fxLiveEdit").addEventListener("change", (e) => {
    liveEdit = e.target.checked;
    if (liveEdit) { pushLive(); toast("Änderungen gehen jetzt direkt auf die Lampen"); }
  });
  $("#fxAddLayer").addEventListener("click", () => {
    if (cur.effect.layers.length >= 8) return toast("Höchstens 8 Ebenen", true);
    const fresh = layerFromDefaults("twinkle", { blend: "add" });
    cur.effect.layers.push(fresh);
    selLayer = fresh;
    lastChangeAt = 0;
    renderEditor(); changed();
  });
  $("#fxSoloOff").addEventListener("click", () => { solo.clear(); renderStack(); pushDraft(); });
  initSimple();
  $("#fxPasteLayer").addEventListener("click", pasteLayer);
  window.addEventListener("storage", (ev) => { if (ev.key === CLIP_KEY) renderPasteButton(); });
  document.addEventListener("keydown", (e) => {
    if (!active || !cur || !(e.ctrlKey || e.metaKey) || e.altKey || e.shiftKey) return;
    const k = e.key.toLowerCase();
    if (k !== "c" && k !== "v") return;
    if (typingIn(e.target) || document.querySelector("dialog[open]")) return;
    if (k === "c") {
      const sel = window.getSelection();
      if ((sel && !sel.isCollapsed) || !selLayer || !e.target.closest?.(".layer-split")) return;   // Text markiert: normales Kopieren
      e.preventDefault();
      copyLayer(selLayer);
    } else if (readClip() && e.target.closest?.(".layer-split, body")) {
      e.preventDefault();
      pasteLayer();
    }
  });
  on("lframes", drawLayerStrips);
  stackStrips($("#fxStack"), () => (cur ? cur.effect.layers.length : 0));
  on("dframes", () => pushFrames(store.dframes));
  initSignals();
  initStackDrag();
  initSpread();
  initOrder();
  $("#fxStackDev").addEventListener("change", (e) => setDevice(e.target.value));
  $("#fxPromptCopy").addEventListener("click", copyPrompt);
  $("#fxImport").addEventListener("click", () => importText($("#fxAnswer").value));
  $("#fxJsonApply").addEventListener("click", () => importText($("#fxJson").value));
  $("#fxJsonDetails").addEventListener("toggle", () => { $("#fxJson").value = JSON.stringify(cur.effect, null, 2); });
  window.addEventListener("beforeunload", (e) => { if (isDirty()) e.preventDefault(); });

  catalog = (await api("GET", "/api/effects/schema")).catalog;
  // Grafiken (Formel-Graph, Hüllkurven, Live-Punkte): Werte des Entwurfs vom Server, gezeichnet nur im Tab Effekte
  configureGraphs({ catalog, effect: () => cur && cur.effect, devices: targetDevices,
    // anderes Gerät für Streifen und Lupe: der Server schickt ab jetzt dessen Ebenen
    device: (id) => { if (active) api("POST", "/api/draft/inspect", { device: id }).catch(() => {}); renderStackHead(); } });
  on("ws:dinfo", (m) => { if (active && cur) pushInfo(m.d); });
  startLoop(() => active && !!cur);
  await refreshList();
  // Der Zustand vom Server kann noch unterwegs sein: kurz darauf warten, damit das Richtige aufgeht
  if (!store.live) {
    await new Promise((resolve) => {
      on("live", resolve);
      setTimeout(resolve, 3000);
    });
  }
  onLive(store.live);
  // Nach dem Laden zuerst das öffnen, was gerade live läuft (alle Geräte vor einzelnen Zielen)
  const running = liveOrder().map(([id]) => list.find((x) => x.id === id)).find(Boolean);
  const first = running || list.find((x) => x.id === "glut") || list[0];
  if (first) {
    const pre = running ? (liveFx.get(running.id)[0] || {}).preset : null;
    if (pre && presetsOf(running.id).some((p) => p.id === pre)) await openPreset(running.id, pre, true);
    else await openEffect(first.id, true);
  }
}

// ---------- Was läuft gerade ----------

const byTarget = (a, b) => (a === "*" ? -1 : b === "*" ? 1 : a.localeCompare(b));

function onLive(l) {
  const eng = (l && l.engine) || {};
  const assign = (eng.runtime || {}).assignments || {};
  const names = eng.assignment_names || {};
  const fx = new Map();
  const inline = [];
  for (const t of Object.keys(assign).sort(byTarget)) {
    const a = assign[t] || {};
    if (a.effect) {
      if (!fx.has(a.effect)) fx.set(a.effect, []);
      fx.get(a.effect).push({ target: t, preset: a.preset || null });
    } else inline.push({ target: t, name: names[t] || "ungespeichert" });
  }
  const key = JSON.stringify([[...fx], inline]);
  if (key === liveKey) return;
  liveKey = key;
  liveFx = fx;
  liveInline = inline;
  renderLiveNow();
  applyLiveMarks();
  if (cur) renderLiveBadge();
}

/** Laufende Effekte, „Alle Geräte“ zuerst. */
function liveOrder() {
  return [...liveFx].sort((a, b) => byTarget(a[1][0].target, b[1][0].target));
}

function liveTitle(id) {
  const ps = presetsOf(id);
  return (liveFx.get(id) || []).map((u) => {
    const p = u.preset && ps.find((x) => x.id === u.preset);
    return targetLabel(u.target) + (p ? ` (Preset ${p.name})` : "");
  }).join(", ");
}

// Leiste über der Bibliothek: was gerade auf den Lampen ist, antippen öffnet den Effekt, ■ beendet ihn
function renderLiveNow() {
  const box = $("#fxLiveNow");
  const stopBtn = (attr, label) => `<button type="button" class="btn small icon fx-live-stop" ${attr}
      title="${esc(label)}" aria-label="${esc(label)}">${icon("square")}</button>`;
  const rows = liveOrder().map(([id]) => {
    const x = list.find((e) => e.id === id);
    const name = x ? x.name : id;
    return `<div class="fx-live-item"><button type="button" class="fx-live-row" data-fx-open="${esc(id)}" title="Öffnen">
      <span class="led ok" aria-hidden="true"></span><span class="fx-live-name">${esc(name)}</span>
      <span class="fx-live-target">${esc(liveTitle(id))}</span></button>
      ${stopBtn(`data-fx-stop="${esc(id)}"`, `${name} beenden`)}</div>`;
  }).concat(liveInline.map((u) => `<div class="fx-live-item"><div class="fx-live-row" title="Nicht gespeicherter Stand aus dem Editor">
      <span class="led warn" aria-hidden="true"></span><span class="fx-live-name">${esc(u.name)}</span>
      <span class="fx-live-target">${esc(targetLabel(u.target))} · ungespeichert</span></div>
      ${stopBtn(`data-target-stop="${esc(u.target)}"`, `${u.name} beenden`)}</div>`));
  box.innerHTML = `<div class="fx-live-head">Läuft gerade</div>` + (rows.length ? rows.join("")
    + `<button type="button" class="btn small fx-live-all" data-stop-all title="Alle Effekte beenden: auch Playlist und Raumlicht aus, die Lampen blenden aus">${icon("square")}Alle stoppen</button>`
    : `<p class="muted small fx-live-none">Nichts: alles schwarz.</p>`);
}

function setMark(holder, on, before, title) {
  let mark = holder.querySelector(".fx-live-mark");
  if (on && !mark) {
    mark = document.createElement("span");
    mark.className = "led ok fx-live-mark";
    mark.setAttribute("role", "img");
    before.before(mark);
  } else if (!on && mark) {
    mark.replaceWith();
    mark = null;
  }
  if (mark) { mark.title = title; mark.setAttribute("aria-label", title); }
}

// Markierung in der Liste, ohne sie neu aufzubauen (sonst stört es beim Ziehen)
function applyLiveMarks() {
  for (const el of $$("#fxList [data-fx]")) {
    const id = el.dataset.fx;
    const on = liveFx.has(id);
    el.classList.toggle("is-live", on);
    setMark(el, on, el.querySelector(".fx-name"), "Läuft live: " + liveTitle(id));
  }
  // Zugeklappte Ordner zeigen, dass darin etwas läuft
  for (const head of $$("#fxList .fx-folder:not(.open) > .fx-folder-head")) {
    const ids = [];
    const walk = (items) => items.forEach((it) => (isFolder(it) ? walk(it.items) : ids.push(it)));
    walk(itemsOf(folders, head.dataset.toggle) || []);
    setMark(head, ids.some((id) => liveFx.has(id)), head.querySelector(".fx-count"), "Darin läuft gerade ein Effekt");
  }
}

// Kennzeichen im Editor-Kopf: der offene Effekt läuft gerade
function renderLiveBadge() {
  const b = $("#fxLiveBadge");
  const uses = cur && cur.id ? liveFx.get(cur.id) : null;
  b.hidden = !uses;
  if (uses) b.title = "Läuft live: " + liveTitle(cur.id);
}

// ---------- Bibliothek ----------

async function refreshList() {
  const r = await api("GET", "/api/effects");
  list = r.effects;
  folders = r.folders || { items: list.map((x) => x.id) };
  followFolder();
  renderList();
  renderPresetBar();
  renderLiveNow();   // Namen statt IDs, falls „Läuft gerade“ vor der Bibliothek kam
  const errs = Object.entries(r.errors || {});
  $("#fxErrors").innerHTML = errs.length
    ? `<p class="error">Fehlerhafte Effekt-Dateien: ${errs.map(([k, v]) => `<b>${esc(k)}</b>: ${esc(v)}`).join("<br>")}</p>` : "";
}

// Tablet hochkant und Handy: Liste nach der Auswahl einklappen, damit der Editor sofort sichtbar ist
const NARROW = window.matchMedia("(max-width: 1000px)");

function setListCollapsed(on) {
  $(".fx-list").classList.toggle("collapsed", on);
  $("#fxToggle").textContent = on ? "Liste zeigen" : "Liste ausblenden";
}

const norm = (t) => t.toLowerCase();

function allTags() {
  const seen = new Map();
  for (const x of list) for (const t of x.tags || []) if (!seen.has(norm(t))) seen.set(norm(t), t);
  return [...seen.values()].sort((a, b) => a.localeCompare(b, "de"));
}

function renderTags() {
  const tags = allTags();
  for (const t of [...tagFilter]) if (!tags.some((x) => norm(x) === norm(t))) tagFilter.delete(t);
  const box = $("#fxTags");
  box.hidden = !tags.length;
  box.innerHTML = tags.map((t) => `<button class="chip ${[...tagFilter].some((x) => norm(x) === norm(t)) ? "on" : ""}" data-tag="${esc(t)}">${esc(t)}</button>`).join("");
}

// Bänder des eingestellten Soundprofils (IDs)
function currentBands() {
  return ((store.state && store.state.settings.audio.bands) || []).map((b) => b.id);
}

// Passt der Effekt zum Soundprofil? Er nutzt Bänder oder Rollen, und jedes seiner Bänder gibt es im Profil
function fitsProfile(x, have) {
  const bands = x.bands || [];
  const roles = x.roles || [];
  return (bands.length > 0 || roles.length > 0) && bands.every((b) => have.has(b));
}

function renderProfileInfo(have) {
  const names = ((store.state && store.state.settings.audio.bands) || []).map((b) => b.name || b.id);
  const info = $("#fxProfileInfo");
  if (!info) return;
  info.textContent = names.length ? `(${names.join(", ")})` : "(keine Bänder eingestellt)";
  $("#fxProfileBox").title = "Zeigt nur Effekte, die Frequenzbänder oder Rollen (Synth, Vocal, Hi-Hats) nutzen "
    + "und deren Bänder es im eingestellten Soundprofil gibt. Bänder jetzt: " + ([...have].join(", ") || "keine");
}

function renderList() {
  renderTags();
  const have = new Set(currentBands());
  renderProfileInfo(have);
  const q = $("#fxSearch").value.trim().toLowerCase();
  const want = [...tagFilter].map(norm);
  const byId = new Map(list.map((x) => [x.id, x]));
  const match = (x) => (!q || x.name.toLowerCase().includes(q) || x.description.toLowerCase().includes(q)
      || (x.tags || []).some((t) => norm(t).includes(q)))
    && want.every((t) => (x.tags || []).some((y) => norm(y) === t))
    && (audioFilter === "all" || !!x.audio === (audioFilter === "audio"))
    && (!profileOnly || fitsProfile(x, have));
  const filtering = !!q || want.length > 0 || audioFilter !== "all" || profileOnly;
  // „Musik“ und „passend zum Soundprofil“ merkt sich der Browser: Sie klappen nichts auf, sonst wäre beim Öffnen alles offen
  const searching = !!q || want.length > 0;
  const sig = searching ? JSON.stringify([q, want]) : "";
  if (sig !== searchSig) { searchSig = sig; searchClosed.clear(); }
  searchingNow = searching;
  filteringNow = filtering;
  shownMatch = match;
  for (const b of $$("#fxAudioFilter [data-audio]")) {
    const on = b.dataset.audio === audioFilter;
    b.classList.toggle("active", on);
    b.setAttribute("aria-pressed", String(on));
  }
  const custom = sortMode === "custom";
  const canDrag = custom && !filtering;
  const grip = () => canDrag ? `<span class="fx-grip" data-grip title="Ziehen zum Verschieben" aria-hidden="true">${icon("grip-vertical")}</span>` : "";
  const byName = (a, b) => a.localeCompare(b, "de", { sensitivity: "base" });
  const sorted = (items) => {
    if (custom) return items;
    const dirs = items.filter(isFolder).sort((a, b) => byName(a.name, b.name));
    const fx = items.filter((it) => !isFolder(it) && byId.has(it)).map((it) => byId.get(it));
    fx.sort(sortMode === "changed" ? (a, b) => (b.changed || 0) - (a.changed || 0)
      : sortMode === "audio" ? (a, b) => (!!b.audio - !!a.audio) || byName(a.name, b.name)
        : (a, b) => byName(a.name, b.name));
    return [...dirs, ...fx.map((x) => x.id)];
  };
  const count = (items) => items.reduce((n, it) => n + (isFolder(it) ? count(it.items) : (byId.has(it) && match(byId.get(it)) ? 1 : 0)), 0);
  const item = (x) => `<button class="fx-item ${cur && cur.id === x.id ? "active" : ""}" data-fx="${esc(x.id)}" data-key="e:${esc(x.id)}" data-label="${esc(x.name)}"
      title="${esc([x.description, (x.tags || []).length ? "Schlagwörter: " + x.tags.join(", ") : ""].filter(Boolean).join("\n"))}">
      ${grip()}<span class="fx-name">${esc(x.name)}</span>${x.presets && x.presets.length ? `<span class="fx-presets" title="${esc(x.presets.map((p) => p.name).join(", "))}">${x.presets.length} Preset${x.presets.length === 1 ? "" : "s"}</span>` : ""}${x.audio ? `<span class="badge" title="reagiert auf Musik oder Takt" aria-label="reagiert auf Musik">${icon("music")}</span>` : ""}</button>`;
  const render = (items) => sorted(items).map((it) => {
    if (!isFolder(it)) {
      const x = byId.get(it);
      return x && match(x) ? item(x) : "";
    }
    const n = count(it.items);
    if (filtering && !n) return "";
    const open = searching ? !searchClosed.has(it.id) : openFolders.has(it.id);
    const inner = open ? render(it.items) : "";
    return `<div class="fx-folder ${open ? "open" : ""}">
      <div class="fx-folder-head" data-key="f:${esc(it.id)}" data-toggle="${esc(it.id)}" data-label="${esc(it.name)}" role="button" tabindex="0" aria-expanded="${open}">
        ${grip()}<span class="fx-caret">${icon("chevron-right")}</span>${icon("folder")}<span class="fx-name">${esc(it.name)}</span>
        <span class="fx-count">${n}</span>
        <button class="btn small icon ghost" data-folder-edit="${esc(it.id)}" title="Ordner umbenennen, verschieben oder löschen" aria-label="Ordner bearbeiten">${icon("ellipsis")}</button>
      </div>
      ${open ? `<div class="fx-folder-body">${inner || `<p class="fx-empty muted small" data-into="${esc(it.id)}">Leer${canDrag ? ", Effekte hierher ziehen" : ""}</p>`}</div>` : ""}
    </div>`;
  }).join("");
  $("#fxList").classList.toggle("can-drag", canDrag);
  $("#fxList").innerHTML = render(folders.items) || `<p class="muted small">Keine Treffer</p>`;
  applyLiveMarks();
}

function toggleFolder(id) {
  const set = searchingNow ? searchClosed : openFolders;
  if (set.has(id)) set.delete(id); else set.add(id);
  renderList();
}

/** Ordner samt allen darüber aufklappen, damit etwas gerade Angelegtes oder Verschobenes zu sehen ist */
function revealFolder(id) {
  for (const f of folderList(folders.items)) if (f.id === id || folderList(f.node.items).some((x) => x.id === id)) openFolders.add(f.id);
}

async function saveFolders(tree) {
  try { folders = await api("PUT", "/api/effect-folders", tree); }
  catch (e) { toast(e.message, true); await refreshList(); return; }
  followFolder();
  renderList();
}

/** Nach Verschieben in der Liste: Ordner-Feld des offenen Effekts mitziehen (wenn dort nichts Ungespeichertes steht). */
function followFolder() {
  if (!cur || !cur.id || (cur.folder ?? "") !== (savedFolder ?? "")) return;
  cur.folder = savedFolder = folderOf(folders.items, cur.id);
  renderFolderField();
}

const folderChoices = (skip = null) => [["", "Oberste Ebene"], ...folderList(folders.items, skip).map((f) => [f.id, f.path])];

function newFolder() {
  openForm("Neuer Ordner", [
    { name: "name", label: "Name", required: true, value: "" },
    { type: "select", name: "parent", label: "Liegt in", options: folderChoices(), value: cur ? cur.folder || "" : "" },
  ], async (v) => {
    const name = v.name.trim();
    if (!name) throw new Error("Name fehlt");
    if (name.length > 40) throw new Error("Name: höchstens 40 Zeichen");
    const tree = structuredClone(folders);
    const target = itemsOf(tree, v.parent) || tree.items;
    target.push({ id: newFolderId(), name, items: [] });
    revealFolder(v.parent);
    await saveFolders(tree);
  }, { okLabel: "Anlegen" });
}

function editFolder(id) {
  const f = folderList(folders.items).find((x) => x.id === id);
  if (!f) return;
  const parentOf = (items, pid = "") => {
    for (const it of items) {
      if (!isFolder(it)) continue;
      if (it.id === id) return pid;
      const r = parentOf(it.items, it.id);
      if (r !== null) return r;
    }
    return null;
  };
  openForm("Ordner bearbeiten", [
    { name: "name", label: "Name", required: true, value: f.node.name },
    { type: "select", name: "parent", label: "Liegt in", options: folderChoices(id), value: parentOf(folders.items) ?? "" },
    { type: "checkbox", name: "remove", label: "Ordner löschen (der Inhalt wandert eine Ebene höher, Effekte bleiben erhalten)", value: false },
  ], async (v) => {
    const tree = structuredClone(folders);
    const from = folderList(tree.items).find((x) => x.id === id);
    const holder = itemsOf(tree, parentOf(tree.items) || "") || tree.items;
    const idx = holder.indexOf(from.node);
    if (v.remove) {
      holder.splice(idx, 1, ...from.node.items);
    } else {
      const name = v.name.trim();
      if (!name) throw new Error("Name fehlt");
      if (name.length > 40) throw new Error("Name: höchstens 40 Zeichen");
      from.node.name = name;
      if ((v.parent || "") !== (parentOf(tree.items) || "")) {
        holder.splice(idx, 1);
        (itemsOf(tree, v.parent) || tree.items).push(from.node);
      }
    }
    await saveFolders(tree);
  });
}

// ---------- Exportieren: Datei herunterladen, auch vom Handy oder einem anderen Rechner aus ----------

async function exportCurrent() {
  if (!cur || !cur.id) return toast("Erst speichern, dann exportieren", true);
  try {
    const name = await download(`/api/effects/${encodeURIComponent(cur.id)}/export`, `${cur.id}.json`);
    toast(isDirty() ? `${name} enthält den gespeicherten Stand, ungespeicherte Änderungen fehlen` : `${name} heruntergeladen`);
  } catch (e) { toast(e.message, true); }
}

function exportMany() {
  const byId = new Map(list.map((x) => [x.id, x]));
  const countIn = (items) => items.reduce((n, it) => n + (isFolder(it) ? countIn(it.items) : byId.has(it) ? 1 : 0), 0);
  const shown = filteringNow ? list.filter(shownMatch).map((x) => x.id) : [];
  const n = (k) => `${k} ${k === 1 ? "Effekt" : "Effekte"}`;
  const options = [
    ...(filteringNow ? [["@shown", `Treffer der Suche / des Filters (${n(shown.length)})`]] : []),
    ["", `Ganze Bibliothek (${n(list.length)})`],
    ...folderList(folders.items).map((f) => [f.id, `Ordner: ${f.path} (${n(countIn(f.node.items))})`]),
  ];
  const preset = filteringNow ? "@shown" : "";
  openForm("Effekte exportieren", [
    { type: "select", name: "what", label: "Was", options, value: preset },
    { type: "info", value: "Lädt eine ZIP-Datei herunter, Ordner als Unterordner, Presets kommen mit. Einlesen geht hier oder auf einem anderen Rechner über „Import“. Einen einzelnen Effekt gibt es im Editor über ⋯ › „Als Datei exportieren“." },
  ], async (v) => {
    let url = "/api/effect-export";
    if (v.what === "@shown") {
      if (!shown.length) throw new Error("Keine Treffer zum Exportieren");
      url += `?ids=${shown.map(encodeURIComponent).join(",")}`;
    } else if (v.what) {
      url += `?folder=${encodeURIComponent(v.what)}`;
    }
    const name = await download(url, "effekte.zip");
    toast(`${name} heruntergeladen`);
  }, { okLabel: "Herunterladen" });
}

function confirmDiscard() {
  return !isDirty() || confirm("Ungespeicherte Änderungen verwerfen?");
}

async function openEffect(id, force = false) {
  if (!force && !confirmDiscard()) return renderPresetBar();
  try {
    const r = await api("GET", `/api/effects/${encodeURIComponent(id)}`);
    setCurrent(r.id, r.effect, false);
  } catch (e) { toast(e.message, true); }
}

async function openPreset(id, pid, force = false) {
  if (!force && !confirmDiscard()) return renderPresetBar();
  try {
    const r = await api("GET", `/api/effects/${encodeURIComponent(id)}/presets/${encodeURIComponent(pid)}`);
    setCurrent(id, r.effect, false, r.id);
  } catch (e) { toast(e.message, true); renderPresetBar(); }
}

function setCurrent(id, effect, dirty, preset = null, place = null) {
  const folder = id ? folderOf(folders.items, id) : (place && place.folder) || "";
  cur = { id, effect, preset, folder, after: (place && place.after) || null };
  importNotes = [];
  undoStack = []; redoStack = []; lastSnap = snap(); lastChangeAt = 0;
  resetSimple();
  savedJson = dirty ? "" : JSON.stringify(effect);
  savedFolder = id ? folder : null;
  renderList();
  renderEditor();
  renderPresetBar();
  changed(false);
}

// ---------- Presets ----------

function presetsOf(id) {
  return ((list.find((x) => x.id === id) || {}).presets) || [];
}

function renderPresetBar() {
  if (!cur) return;
  const ps = cur.id ? presetsOf(cur.id) : [];
  const sel = $("#fxPreset");
  sel.disabled = !cur.id || !ps.length;
  sel.innerHTML = !cur.id ? `<option>erst den Effekt speichern</option>`
    : `<option value="">${ps.length ? "Effekt selbst (ohne Preset)" : "noch keine Presets"}</option>` + ps.map((p) =>
      `<option value="${esc(p.id)}" ${p.id === cur.preset ? "selected" : ""}>${esc(p.name)}${p.error ? " (passt nicht mehr)" : ""}</option>`).join("");
  $("#fxPresetSave").disabled = !cur.id;
  $("#fxPresetDelete").hidden = !cur.preset;
  $("#fxAddLayer").disabled = !!cur.preset;
  const p = ps.find((x) => x.id === cur.preset);
  const hint = $("#fxPresetHint");
  hint.classList.toggle("editing", !!p);
  hint.textContent = p
    ? `Du bearbeitest das Preset „${p.name}“. „Speichern“ merkt sich nur, was hier anders ist als im Effekt. Ebenen hinzufügen, entfernen oder ihre Art ändern geht nur im Effekt selbst.`
    : cur.id ? "Presets sind Varianten dieses Effekts, z. B. ruhig und wild. In Playlists und in der Live-Ansicht wählst du sie direkt aus." : "";
}

function savePreset() {
  if (!cur || !cur.id) return;
  const base = (list.find((x) => x.id === cur.id) || {}).name || cur.id;
  openForm("Als Preset speichern", [
    { name: "name", label: "Name des Presets", value: "", required: true, hint: "z. B. ruhig, wild, nur Glut" },
    { type: "info", value: `Gespeichert wird nur, was jetzt anders ist als im gespeicherten Effekt „${base}“. Änderst du den Effekt später, ändert sich das Preset mit, außer bei diesen Werten.` },
  ], async (v) => {
    const r = await api("POST", `/api/effects/${encodeURIComponent(cur.id)}/presets`, { name: v.name.trim(), effect: cur.effect });
    await refreshList();
    setCurrent(cur.id, r.effect, false, r.id);
    toast(`Preset „${r.name}“ gespeichert`);
  });
}

async function deletePreset() {
  if (!cur || !cur.preset) return;
  const p = presetsOf(cur.id).find((x) => x.id === cur.preset);
  if (!confirm(`Preset „${p ? p.name : cur.preset}“ löschen?`)) return;
  try {
    await api("DELETE", `/api/effects/${encodeURIComponent(cur.id)}/presets/${encodeURIComponent(cur.preset)}`);
    savedJson = JSON.stringify(cur.effect);
    await refreshList();
    await openEffect(cur.id, true);
    toast("Preset gelöscht");
  } catch (e) { toast(e.message, true); }
}

// ---------- Ändern ----------

const pushDraft = debounce(async () => {
  if (!cur || !active) return;
  try {
    // Ohne 3D-Vorschau nur prüfen lassen (Hinweise), nicht rechnen
    const r = await api("POST", "/api/draft", { target, effect: previewEffect(), render: previewOn(), inspect: pickDevice().id || null });
    showWarnings(r.warnings);
  } catch (e) { showWarnings([e.message]); }
}, 80);

const pushLive = debounce(async () => {
  if (!cur) return;
  try { await api("POST", "/api/live", { target, effect: cur.effect }); }
  catch (e) { toast(e.message, true); }
}, 120);

// ---------- Rückgängig ----------

function snap() {
  return JSON.stringify({ effect: cur.effect, folder: cur.folder ?? "" });
}

function typingIn(el) {
  if (!el) return false;
  if (el.isContentEditable || el.tagName === "TEXTAREA") return true;
  return el.tagName === "INPUT" && ["text", "search", "url", "email", "password"].includes(el.type);
}

function record() {
  if (restoring) return;
  const now = snap();
  if (now === lastSnap) return;
  const t = Date.now();
  if (t - lastChangeAt > UNDO_GROUP_MS || !undoStack.length) {
    undoStack.push(lastSnap);
    if (undoStack.length > UNDO_MAX) undoStack.shift();
  }
  redoStack = [];
  lastSnap = now;
  lastChangeAt = t;
}

function restore(json) {
  const s = JSON.parse(json);
  const e = cur.effect;
  const sel = e.layers.indexOf(selLayer);
  const soloIdx = [...solo].map((l) => e.layers.indexOf(l)).filter((i) => i >= 0);
  cur.effect = s.effect;
  cur.folder = s.folder;
  selLayer = cur.effect.layers[Math.min(Math.max(sel, 0), cur.effect.layers.length - 1)] || null;
  solo.clear();
  for (const i of soloIdx) if (cur.effect.layers[i]) solo.add(cur.effect.layers[i]);
  lastSnap = json;
  lastChangeAt = 0;
  restoring = true;
  try { renderEditor(); changed(); } finally { restoring = false; }
}

function undo() {
  if (!cur || !undoStack.length) return;
  redoStack.push(snap());
  restore(undoStack.pop());
}

function redo() {
  if (!cur || !redoStack.length) return;
  undoStack.push(snap());
  restore(redoStack.pop());
}

/** Knöpfe der Leiste unter die Kopfzeile gescrollt: „Speichern“ schwebt dann unten (style.css, .is-away) */
function markBarAway() {
  $("#fxBar").classList.toggle("is-away", $(".fx-bar-top").getBoundingClientRect().bottom <= $(".topbar").getBoundingClientRect().bottom);
}

function renderUndo() {
  $("#fxUndo").disabled = !undoStack.length;
  $("#fxRedo").disabled = !redoStack.length;
}

function changed(send = true) {
  if (send) record();
  renderUndo();
  renderPasteButton();
  const dirty = isDirty();
  $("#fxTitle").textContent = cur.effect.name || "Effekt";
  $("#fxDirty").hidden = !dirty;
  $("#fxBar").classList.toggle("is-dirty", dirty);
  const n = cur.effect.layers.length;
  $("#fxLayerCount").textContent = n ? String(n) : "";
  if (send && cur.effect.layers.includes(selLayer)) renderStack();   // Farben, Deckkraft, Modulationen im Stapel
  renderLiveBadge();
  $("#fxSave").disabled = !isDirty();
  $("#fxRevert").disabled = !cur.id || !isDirty();
  $("#fxDelete").disabled = !cur.id;
  $("#fxExport").disabled = !cur.id;
  if (send) {
    pushDraft();
    if (liveEdit) pushLive();
  } else {
    pushDraft();
  }
}

/** Hinweise unter der Vorschau: erst, was beim Einlesen korrigiert wurde (bleibt, bis ein anderer Stand geladen
 *  oder gespeichert wird), dann, was am aktuellen Stand auffällt (kommt mit jeder Änderung neu). */
function showWarnings(w = []) {
  const row = (x) => `<div>${icon("triangle-alert")}<span>${esc(x)}</span></div>`;
  const now = w.filter((x) => !importNotes.includes(x));
  $("#fxWarnings").innerHTML = (importNotes.length ? `<p class="fx-notes-head">Beim Einlesen korrigiert</p>${importNotes.map(row).join("")}` : "")
    + now.map(row).join("");
}

async function save(asNew) {
  try {
    if (cur.id && cur.preset && !asNew) {
      const r = await api("PUT", `/api/effects/${encodeURIComponent(cur.id)}/presets/${encodeURIComponent(cur.preset)}`, { effect: cur.effect });
      await refreshList();
      setCurrent(cur.id, r.effect, false, r.id);
      toast(`Preset „${r.name}“ gespeichert`);
      return;
    }
    const moved = (cur.folder ?? "") !== (savedFolder ?? "");
    const r = cur.id && !asNew
      ? await api("PUT", `/api/effects/${encodeURIComponent(cur.id)}`, { effect: cur.effect, ...(moved ? { folder: cur.folder || "" } : {}) })
      : await api("POST", "/api/effects", { effect: cur.effect, folder: cur.folder || "", after: cur.after || (asNew && cur.id) || null });
    if (moved || !cur.id || asNew) revealFolder(cur.folder);
    await refreshList();
    setCurrent(r.id, r.effect, false);
    if (r.warnings && r.warnings.length) toast(r.warnings.join(" · "), true);
    else toast(`„${r.effect.name}" gespeichert`);
  } catch (e) { toast(e.message, true); }
}

async function remove() {
  const n = presetsOf(cur.id).length;
  if (!cur.id || !confirm(`Effekt „${cur.effect.name}" löschen?${n ? ` Seine ${n} Preset${n === 1 ? "" : "s"} gehen mit.` : ""}`)) return;
  try {
    await api("DELETE", `/api/effects/${encodeURIComponent(cur.id)}`);
    savedJson = JSON.stringify(cur.effect);
    await refreshList();
    if (list[0]) await openEffect(list[0].id, true);
    toast("Gelöscht");
  } catch (e) { toast(e.message, true); }
}

async function goLive() {
  try {
    if (cur.id && !isDirty()) action("effect.assign", { target, effect: cur.id, preset: cur.preset || null });
    else { await api("POST", "/api/live", { target, effect: cur.effect }); toast("Ungespeicherter Stand ist live"); }
  } catch (e) { toast(e.message, true); }
}

// ---------- Editor ----------

function renderFolderField() {
  const box = $("#fxFolderField");
  if (!box || !cur) return;
  box.title = cur.preset ? "Der Ordner gilt für den ganzen Effekt. Zum Ändern den Effekt ohne Preset öffnen"
    : "Wird beim Speichern übernommen. Verschieben geht auch per Ziehen in der Liste";
  box.innerHTML = `<span class="field-title">Ordner</span><select ${cur.preset ? "disabled" : ""}>${folderChoices().map(([v, l]) =>
    `<option value="${esc(v)}" ${v === (cur.folder || "") ? "selected" : ""}>${esc(l)}</option>`).join("")}</select>`;
  $("select", box).addEventListener("change", (ev) => { cur.folder = ev.target.value; changed(); });
}

function genFields(gen) { return catalog.generators[gen].fields; }

function layerFromDefaults(gen, extra = {}) {
  const d = structuredClone(catalog.generators[gen].defaults);
  return { ...d, ...extra };
}

function numericParams(layer) {
  const out = [["opacity", catalog.layer.opacity.title]];
  for (const [k, spec] of Object.entries(genFields(layer.generator))) {
    if (spec.type === "number" || spec.type === "integer") out.push([k, spec.title]);
  }
  return out;
}

function renderEditor() {
  const e = cur.effect;
  const head = $("#fxEffectFields");
  head.innerHTML = "";
  const F = catalog.effect;
  head.append(fieldControl("name", F.name, e.name, (v) => { e.name = v; changed(); }));
  const quick = (k) => modulatable(fieldControl(k, F[k], e[k], (v) => { e[k] = v; changed(); }), e, k, F[k],
    () => { renderEditor(); }, "info");
  $("#fxQuickFields").replaceChildren(quick("brightness"), quick("speed"));
  renderSpread();
  const desc = fieldControl("description", F.description, e.description, (v) => { e.description = v; changed(); });
  desc.classList.add("full");
  const where = document.createElement("label");
  where.className = "field";
  where.id = "fxFolderField";
  const tags = document.createElement("label");
  tags.className = "field";
  tags.title = "Kategorien zum Filtern in der Bibliothek, mit Komma trennen";
  tags.innerHTML = `<span class="field-title">Schlagwörter</span><input placeholder="z. B. Drop, ruhig, rot" value="${esc((e.tags || []).join(", "))}">`;
  const tagInput = $("input", tags);
  tagInput.addEventListener("change", () => {
    e.tags = tagInput.value.split(",").map((t) => t.trim()).filter(Boolean);
    changed();
  });
  if (cur.preset) {
    tagInput.disabled = true;
    tags.title = "Schlagwörter gelten für den ganzen Effekt. Zum Ändern den Effekt ohne Preset öffnen";
  }
  head.append(where, tags, desc);
  renderFolderField();
  $("#fxEffectMods").replaceChildren(modsBlock(e, [["brightness", "Helligkeit"], ["speed", "Tempo-Faktor"]], "Modulation des ganzen Effekts"));

  renderLayers();
}

/** „Mehrere Geräte“: normal, gleich, gespiegelt, versetzt oder ein langes. Gilt für den ganzen Effekt. */
function renderSpread() {
  const e = cur.effect, S = catalog.effect.spread, O = catalog.effect.offset;
  const now = S.hints[e.spread] ? e.spread : S.default;
  const box = $("#fxSpread");
  box.innerHTML = `
    <span class="field-title" id="fxSpreadTitle">${esc(S.title)}</span>
    <div class="fx-spread-row">
      <div class="seg" role="group" aria-labelledby="fxSpreadTitle" aria-describedby="fxSpreadHint">${S.order.map((k) =>
        `<button type="button" class="btn small ${k === now ? "active" : ""}" data-spread="${k}" aria-pressed="${k === now}" title="${esc(S.hints[k])}">${esc(S.labels[k])}</button>`).join("")}</div>
      ${["mirror", "offset", "long"].includes(now) ? `<button type="button" class="btn small" data-order title="In welcher Reihenfolge die Geräte drankommen">${icon("list")}Reihenfolge …</button>` : ""}
    </div>
    <p class="muted small" id="fxSpreadHint">${esc(S.hints[now])}</p>`;
  if (now === "offset") {
    const ctl = fieldControl("offset", O, e.offset ?? O.default, (v) => { e.offset = v; changed(); });
    ctl.classList.add("fx-offset");
    ctl.title = "Abstand von Gerät zu Gerät als Anteil eines Durchlaufs. Klein = der Effekt wandert von Gerät zu Gerät, 0.38 = alle deutlich verschieden, 0.5 = immer zwei im Wechsel";
    $(".fx-spread-row", box).append(ctl);
  }
}

function initSpread() {
  $("#fxSpread").addEventListener("click", (ev) => {
    const b = ev.target.closest("[data-spread]");
    if (b && cur) {
      cur.effect.spread = b.dataset.spread;
      renderSpread();
      changed();
      $(`#fxSpread [data-spread="${b.dataset.spread}"]`).focus();
    }
    if (ev.target.closest("[data-order]")) openOrder();
  });
}

/** Stapel links (oberste Ebene zuerst) und Inspektor rechts mit der gewählten Ebene. */
function renderLayers() {
  const e = cur.effect;
  for (const l of [...solo]) if (!e.layers.includes(l)) solo.delete(l);
  if (!e.layers.includes(selLayer)) selLayer = e.layers[e.layers.length - 1] || null;
  renderStack();
  const box = $("#fxLayers");
  box.innerHTML = "";
  if (selLayer) box.append(layerCard(selLayer, e.layers.indexOf(selLayer)));
  else box.innerHTML = `<p class="muted">Keine Ebenen: der Effekt ist schwarz. Mit „+ Ebene“ anfangen.</p>`;
  if (big) big.refresh();   // Rückgängig oder neue Ebene: die offene Großansicht zieht mit
}

/** Geräte im gewählten Ziel (für den Formel-Graphen: Pixelzahl und Zufallswerte des Geräts). */
function targetDevices() {
  if (!store.state) return [];
  const all = roomDevices();
  const hit = target === "*" ? all
    : target.startsWith("group:") ? all.filter((d) => (d.groups || []).includes(target.slice(6)))
      : all.filter((d) => d.id === target || d.controller === target);
  return hit.length ? hit : all;
}

/** Vorschau-Effekt: bei Solo nur die Solo-Ebenen (der gespeicherte Effekt bleibt, wie er ist). */
function previewEffect() {
  if (!cur || !solo.size) return cur.effect;
  return { ...cur.effect, layers: cur.effect.layers.map((l) => (solo.has(l) ? l : { ...l, enabled: false })) };
}

/** Farbstreifen einer Ebene: ihre Farben, sonst ihre eine Farbe. */
function layerStrip(layer) {
  const cols = Array.isArray(layer.colors) && layer.colors.length ? layer.colors : layer.color ? [layer.color] : ["#555a63"];
  return cols.length === 1 ? cols[0] : `linear-gradient(90deg, ${cols.join(", ")})`;
}

/** Name einer Ebene wie im Stapel („E3 Formel“). */
function layerName(k) {
  const l = cur && cur.effect.layers[k];
  return l ? `E${k + 1} ${catalog.generators[l.generator]?.label || l.generator}` : `E${k + 1}`;
}

// Mini-Vorschau ohne Gerätedaten (kein Gerät im Ziel): was jede Ebene beiträgt, auf einem gedachten Gerät.
// Mit Gerät zeichnet fxview.stackStrips „allein“ und „bis hier“ genau für das gewählte Gerät.
function drawLayerStrips(strips) {
  if (!active || !cur || !strips) return;
  const D = layersNow();
  if (D && D.L.length === cur.effect.layers.length) return;
  for (const cv of $$("#fxStack canvas[data-lstrip]")) {
    const data = strips[Number(cv.dataset.lstrip)];
    if (!data) continue;
    const n = Math.floor(data.length / 3);
    if (cv.width !== n) cv.width = n;
    const ctx = cv.getContext("2d");
    const img = ctx.createImageData(n, 1);
    for (let k = 0; k < n; k++) {
      img.data[k * 4] = data[k * 3];
      img.data[k * 4 + 1] = data[k * 3 + 1];
      img.data[k * 4 + 2] = data[k * 3 + 2];
      img.data[k * 4 + 3] = 255;
    }
    ctx.putImageData(img, 0, 0);
    cv.parentElement.classList.add("live");
  }
}

function renderStack() {
  const e = cur.effect;
  const n = e.layers.length;
  const anySolo = solo.size > 0;
  const rows = e.layers.map((layer, i) => ({ layer, i })).reverse();
  $("#fxStack").innerHTML = rows.map(({ layer, i }) => {
    const g = catalog.generators[layer.generator];
    const heard = layer.enabled && (!anySolo || solo.has(layer));
    const mods = (layer.mods || []).length;
    const pos = i === n - 1 ? " · vorne" : i === 0 && n > 1 ? " · hinten" : "";
    return `<div class="layer-row ${layer === selLayer ? "active" : ""} ${heard ? "" : "silent"}" data-li="${i}" role="option" tabindex="0"
        aria-selected="${layer === selLayer}" aria-label="Ebene ${i + 1}: ${esc(g.label)}">
      <span class="layer-grip" data-lgrip title="Ziehen zum Umsortieren" aria-hidden="true">${icon("grip-vertical")}</span>
      <span class="layer-row-main">
        <span class="layer-row-title"><span class="layer-row-num">E${i + 1}</span><b>${esc(g.label)}</b></span>
        <span class="layer-strips" aria-hidden="true">
          <span class="ls-lbl">allein</span><span class="layer-strip" style="background:${esc(layerStrip(layer))}"><canvas class="layer-live" data-lstrip="${i}" width="48" height="1"></canvas></span>
          <span class="ls-lbl ls-mix">bis hier</span><span class="layer-strip ls-mix live"><canvas class="layer-live" data-lmix="${i}" width="48" height="1"></canvas></span>
        </span>
        <span class="layer-row-meta">${esc(catalog.layer.blend.labels?.[layer.blend] || layer.blend)} · ${Number(layer.opacity).toFixed(2)}${mods ? ` · ♫ ${mods}` : ""}${pos}</span>
      </span>
      <button class="btn small icon ms ${layer.enabled ? "" : "on-mute"}" data-lmute aria-pressed="${!layer.enabled}" title="Stumm: Ebene aus (wird gespeichert)" aria-label="Ebene ${i + 1} stumm">M</button>
      <button class="btn small icon ms ${solo.has(layer) ? "on-solo" : ""}" data-lsolo aria-pressed="${solo.has(layer)}" title="Solo: nur diese Ebene(n) in der Vorschau zeigen (wird nicht gespeichert)" aria-label="Ebene ${i + 1} solo">S</button>
    </div>`;
  }).join("") || `<p class="muted small layer-stack-empty">Noch keine Ebene</p>`;
  $("#fxSoloOff").hidden = !anySolo;
  renderStackHead();
}

/** Kopf des Stapels: für welches Gerät die Streifen „allein / bis hier“ gelten (Auswahl ab zwei Geräten). */
function renderStackHead() {
  const sel = $("#fxStackDev");
  if (!sel || !store.state) return;
  const devs = targetDevices(), now = pickDevice();
  const sig = devs.map((d) => d.id).join(",") + "|" + now.id;
  if (sel.dataset.sig === sig) return;
  sel.dataset.sig = sig;
  sel.innerHTML = devs.map((d) => `<option value="${esc(d.id)}" ${d.id === now.id ? "selected" : ""}>${esc(d.name || d.id)}</option>`).join("");
  sel.closest("label").hidden = devs.length < 2;
}

function initStackDrag() {
  const box = $("#fxStack");
  box.addEventListener("click", (ev) => {
    const row = ev.target.closest("[data-li]");
    if (!row || !cur) return;
    const layer = cur.effect.layers[Number(row.dataset.li)];
    if (ev.target.closest("[data-lmute]")) { layer.enabled = !layer.enabled; renderLayers(); changed(); return; }
    if (ev.target.closest("[data-lsolo]")) {
      if (solo.has(layer)) solo.delete(layer); else solo.add(layer);
      renderStack(); pushDraft(); return;
    }
    if (layer !== selLayer) { selLayer = layer; renderLayers(); }
  });
  box.addEventListener("keydown", (ev) => {
    const row = ev.target.closest("[data-li]");
    if (!row || ev.target !== row) return;
    if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); row.click(); }
    if (ev.key === "ArrowUp" || ev.key === "ArrowDown") {
      ev.preventDefault();
      const next = ev.key === "ArrowUp" ? row.previousElementSibling : row.nextElementSibling;
      if (next && next.dataset.li !== undefined) { next.click(); $(`[data-li="${next.dataset.li}"]`, box)?.focus(); }
    }
  });
  // Umsortieren per Ziehen am Griff (Maus und Finger)
  let drag = null;
  const rowsNow = () => $$("[data-li]", box);
  function move(ev) {
    if (!drag) return;
    ev.preventDefault();
    const y = ev.clientY;
    rowsNow().forEach((r) => r.classList.remove("drop-before", "drop-after"));
    let target = null, after = false;
    for (const r of rowsNow()) {
      const b = r.getBoundingClientRect();
      if (y < b.top + b.height / 2) { target = r; break; }
    }
    if (!target) { target = rowsNow().at(-1); after = true; }
    if (target) target.classList.add(after ? "drop-after" : "drop-before");
    drag.target = target ? Number(target.dataset.li) : null;
    drag.after = after;
  }
  function end() {
    if (!drag) return;
    document.removeEventListener("pointermove", move);
    document.removeEventListener("pointerup", end);
    document.removeEventListener("pointercancel", end);
    const d = drag;
    drag = null;
    rowsNow().forEach((r) => r.classList.remove("drop-before", "drop-after", "dragging"));
    if (d.target === null || d.target === undefined) return;
    // Anzeige ist umgekehrt (oben = letzte Ebene): „vor“ einer Zeile heißt im Stapel darüber, also Index + 1
    const layers = cur.effect.layers;
    const layer = layers[d.from];
    let to = d.after ? d.target : d.target + 1;
    layers.splice(d.from, 1);
    if (d.from < to) to -= 1;
    to = Math.max(0, Math.min(layers.length, to));
    layers.splice(to, 0, layer);
    if (to === d.from) return;
    renderLayers(); changed();
  }
  box.addEventListener("pointerdown", (ev) => {
    const grip = ev.target.closest("[data-lgrip]");
    if (!grip || ev.button > 0 || !cur || cur.preset) return;
    const row = grip.closest("[data-li]");
    ev.preventDefault();
    drag = { from: Number(row.dataset.li), target: null, after: false };
    row.classList.add("dragging");
    document.addEventListener("pointermove", move, { passive: false });
    document.addEventListener("pointerup", end);
    document.addEventListener("pointercancel", end);
  });
}

function layerCard(layer, i) {
  const e = cur.effect;
  const card = document.createElement("div");
  card.className = "layer";
  const gens = Object.entries(catalog.generators)
    .map(([k, g]) => `<option value="${k}" ${k === layer.generator ? "selected" : ""}>${esc(g.label)}</option>`).join("");
  card.innerHTML = `
    <div class="layer-head">
      <span class="layer-num">E${i + 1}${i === e.layers.length - 1 ? " · vorne" : i === 0 && e.layers.length > 1 ? " · hinten" : ""}</span>
      <select data-gen title="${esc(catalog.generators[layer.generator].description)}">${gens}</select>
      <label class="check" title="Aus = stumm (M im Stapel)"><input type="checkbox" data-en ${layer.enabled ? "checked" : ""}> aktiv</label>
      <span class="spacer"></span>
      <button class="btn small icon" data-down ${i === e.layers.length - 1 ? "disabled" : ""} title="im Stapel nach vorne (oben)" aria-label="Ebene nach vorne">${icon("chevron-up")}</button>
      <button class="btn small icon" data-up ${i === 0 ? "disabled" : ""} title="im Stapel nach hinten (unten)" aria-label="Ebene nach hinten">${icon("chevron-down")}</button>
      <button class="btn small icon" data-dup title="Ebene duplizieren" aria-label="Ebene duplizieren">${icon("copy")}</button>
      <button class="btn small icon" data-clip title="Ebene kopieren (Strg+C), um sie in einen anderen Effekt einzufügen" aria-label="Ebene kopieren">${icon("clipboard-copy")}</button>
      <button class="btn small icon danger" data-del title="Ebene entfernen" aria-label="Ebene entfernen">${icon("trash-2")}</button>
    </div>
    <p class="muted small">${esc(catalog.generators[layer.generator].description)}</p>
    <div class="fields" data-common></div>
    <div class="fields" data-params></div>`;
  const common = $("[data-common]", card);
  const modOk = new Set(numericParams(layer).map(([k]) => k));
  const addCtl = (box, k, spec) => {
    const ctl = fieldControl(k, spec, layer[k], (v) => { layer[k] = v; changed(); });
    ctl.dataset.pk = k;   // Formbild zieht die Zahl beim Ziehen eines Griffs nach
    box.append(modOk.has(k) ? modulatable(ctl, layer, k, spec, () => { renderLayers(); }) : ctl);
  };
  common.append(blendControl(layer, () => cur.effect.layers.indexOf(layer), catalog.layer.blend, (b) => {
    layer.blend = b; renderStack(); changed();
  }));
  for (const k of ["opacity", "direction", "sync"]) addCtl(common, k, catalog.layer[k]);
  const params = $("[data-params]", card);
  for (const [k, spec] of Object.entries(genFields(layer.generator))) if (!FLIP.includes(k)) addCtl(params, k, spec);
  if (genFields(layer.generator).flip_on) params.after(flipBlock(layer, addCtl));
  if (layer.generator === "formula") card.append(formulaGraph(layer, () => cur.effect.layers.indexOf(layer)), formulaHelp(layer));
  if (SHAPES.has(layer.generator)) {
    const specOf = (k) => genFields(layer.generator)[k] || catalog.layer[k];
    card.append(shapeView(layer, () => cur.effect.layers.indexOf(layer), specOf, (k) => {
      for (const inp of $$(`[data-pk="${k}"] input`, card)) inp.value = layer[k];
      changed();
    }));
  }
  card.append(modsBlock(layer, numericParams(layer), "Modulation dieser Ebene"));

  $("[data-gen]", card).addEventListener("change", (ev) => {
    const keep = { enabled: layer.enabled, blend: layer.blend, opacity: layer.opacity,
      direction: layer.direction, sync: layer.sync };
    const fresh = layerFromDefaults(ev.target.value, keep);
    const allowed = new Set(numericParams(fresh).map(([k]) => k));
    fresh.mods = (layer.mods || []).filter((m) => allowed.has(m.param));
    e.layers[i] = fresh;
    if (solo.has(layer)) { solo.delete(layer); solo.add(fresh); }
    selLayer = fresh;
    renderLayers(); changed();
  });
  $("[data-en]", card).addEventListener("change", (ev) => { layer.enabled = ev.target.checked; renderStack(); changed(); });
  const move = (d) => { const j = i + d; [e.layers[i], e.layers[j]] = [e.layers[j], e.layers[i]]; renderLayers(); changed(); };
  $("[data-up]", card).addEventListener("click", () => move(-1));
  $("[data-down]", card).addEventListener("click", () => move(1));
  $("[data-dup]", card).addEventListener("click", () => {
    if (e.layers.length >= 8) return toast("Höchstens 8 Ebenen", true);
    const copy = structuredClone(layer);
    e.layers.splice(i + 1, 0, copy); selLayer = copy; lastChangeAt = 0; renderLayers(); changed();
  });
  $("[data-clip]", card).addEventListener("click", () => copyLayer(layer));
  $("[data-del]", card).addEventListener("click", () => {
    e.layers.splice(i, 1);
    solo.delete(layer);
    selLayer = e.layers[Math.min(i, e.layers.length - 1)] || null;
    lastChangeAt = 0;
    renderLayers(); changed();
  });
  return card;
}

const FLIP = ["flip_on", "flip_level", "flip_chance", "flip_min", "flip_max"];

/** Lauflichter: Richtung wechseln auf Schläge. Die übrigen Felder erst, wenn eine Quelle gewählt ist. */
function flipBlock(layer, addCtl) {
  const F = genFields(layer.generator);
  const box = document.createElement("div");
  box.className = "fields flip-fields";
  const render = () => {
    box.innerHTML = "";
    box.append(fieldControl("flip_on", flipSourceSpec(F.flip_on, layer.flip_on), layer.flip_on || "off",
      (v) => { layer.flip_on = v; render(); changed(); }));
    if ((layer.flip_on || "off") === "off") return;
    if (!(F.flip_on.pulses || []).includes(layer.flip_on)) addCtl(box, "flip_level", F.flip_level);
    for (const k of ["flip_chance", "flip_min", "flip_max"]) addCtl(box, k, F[k]);
  };
  render();
  return box;
}

/** Auswahl für „Richtung wechseln bei“: aus, Impulse, dann Bänder, Gesamtpegel, Rollen, Fader. */
function flipSourceSpec(spec, current) {
  const bands = (store.state && store.state.settings.audio.bands) || [];
  const labels = { ...Object.fromEntries(bands.map((b) => [b.id, `Pegel ${b.name}`])), ...(spec.labels || {}) };
  const fixed = spec.order || Object.keys(spec.labels || {});   // Reihenfolge vom Server (Labels kommen sortiert)
  const at = fixed.indexOf("volume");
  const options = [...fixed.slice(0, at), ...bands.map((b) => b.id), ...fixed.slice(at)];
  if (current && !options.includes(current)) {
    options.push(current);
    labels[current] = `${current} (Band fehlt, liefert 0)`;
  }
  return { ...spec, enum: options, labels };
}

/** Quellen-Auswahl: Frequenzbänder aus den Audio-Einstellungen, dann die festen Quellen. */
function sourceSpec(spec, current) {
  const bands = store.state.settings.audio.bands || [];
  const labels = { ...Object.fromEntries(bands.map((b) => [b.id, `Pegel ${b.name}`])), ...(spec.labels || {}) };
  // Feste Quellen in sinnvoller Reihenfolge (der Server liefert sie alphabetisch)
  const order = ["volume", "synth", "vocal", "hihat", "beat", "bar", "drop", "kick_hit", "snare_hit", "hihat_on", "vocal_on",
    "buildup", "sec_drop", "sec_buildup", "sec_breakdown", "sec_quiet", "sec_normal", "sec_silence",
    "lfo", "random", "fader1", "fader2", "fader3", "fader4"];
  // Bei Abschnitten „DnB“ gibt es kein Normal: Quelle ausblenden (außer sie ist schon gewählt)
  const dnb = store.state.settings.audio.section_model === "dnb";
  const fixed = Object.keys(spec.labels || {}).filter((k) => !(dnb && k === "sec_normal" && current !== k)).sort((x, y) => (order.indexOf(x) + 1 || 99) - (order.indexOf(y) + 1 || 99));
  const options = [...bands.map((b) => b.id), ...fixed];
  if (current && !options.includes(current)) {
    options.unshift(current);
    labels[current] = `${current} (Band fehlt, liefert 0)`;
  }
  return { ...spec, enum: options, labels };
}

/** Einheit (Sekunden/Beats/Takte) direkt neben dem Zahlenfeld. */
function withUnit(ctl, obj, key) {
  const box = ctl.querySelector(".range") || ctl;
  box.insertAdjacentHTML("beforeend", unitSelect("", obj[key]));
  box.querySelector(".unit-select").addEventListener("change", (ev) => {
    obj[key] = ev.target.value;
    changed();
  });
  return ctl;
}

// ---------- Einfacher Modus: Vorlage + vier große Regler + Variieren ----------
// Alle Regler rechnen von der Vorlage (dem Stand beim Öffnen) aus, damit nichts davonläuft.

const AUDIO_FIXED = new Set(["lfo", "random", "fader1", "fader2", "fader3", "fader4"]);
let simpleMode = loadPref("fx.mode", "pro") === "simple";
let simple = null;   // { base, hue, speed, bright, music, jitter }

function resetSimple() {
  if (!cur) return;
  simple = { base: structuredClone(cur.effect), hue: 0, speed: cur.effect.speed ?? 1, bright: cur.effect.brightness ?? 1,
    music: 1, jitter: null };
  renderSimple();
}

function isAudioSource(src) {
  return !AUDIO_FIXED.has(src);
}

function audioMods(e) {
  return [e, ...e.layers].flatMap((h) => (h.mods || []).filter((m) => isAudioSource(m.source)));
}

function shiftHex(hex, deg) {
  const rgb = hexToRgb(hex);
  if (!rgb || !deg) return hex;
  const [h, sat, v] = rgbToHsv(...rgb);
  return rgbToHex(...hsvToRgb((h + deg + 360) % 360, sat, v));
}

function numericSpec(gen, key) {
  const spec = genFields(gen)[key];
  return spec && (spec.type === "number" || spec.type === "integer") ? spec : null;
}

function applySimple() {
  if (!cur || !simple) return;
  const e = structuredClone(simple.base);
  e.name = cur.effect.name;
  e.speed = simple.speed;
  e.brightness = simple.bright;
  for (const layer of e.layers) {
    if (Array.isArray(layer.colors)) layer.colors = layer.colors.map((c) => shiftHex(c, simple.hue));
    if (typeof layer.color === "string" && layer.color.startsWith("#")) layer.color = shiftHex(layer.color, simple.hue);
    // Variieren: Zahlen der Ebene leicht verstellt, in den Grenzen des Feldes
    if (simple.jitter) {
      for (const k of Object.keys(layer)) {
        const spec = numericSpec(layer.generator, k);
        if (!spec || typeof layer[k] !== "number") continue;
        const lo = spec.minimum ?? spec.exclusiveMinimum ?? 0;
        const hi = spec.maximum ?? spec.exclusiveMaximum ?? 1;
        const f = simple.jitter[`${e.layers.indexOf(layer)}:${k}`] ?? 0;
        let v = layer[k] * (1 + f) + f * 0.05 * (hi - lo);
        v = Math.min(hi, Math.max(lo, v));
        layer[k] = spec.type === "integer" ? Math.round(v) : Math.round(v * 1000) / 1000;
      }
    }
  }
  const am = audioMods(e);
  if (am.length) {
    for (const m of am) m.amount = Math.max(-1, Math.min(1, m.amount * simple.music));
  } else if (simple.music > 1.001) {
    // Vorlage reagiert nicht auf Musik: mit dem Bass pulsieren lassen
    e.mods = [...(e.mods || []), { param: "brightness", source: "bass", amount: Math.min(1, (simple.music - 1) * 0.8),
      attack: 0.01, attack_unit: "s", release: 0.25, release_unit: "s" }];
  }
  cur.effect = e;
  if (!simpleMode) renderEditor();
  changed();
}

function renderSimple() {
  const box = $("#fxSimple");
  if (!box) return;
  $("#tab-effekte").classList.toggle("fx-simple-on", simpleMode);
  box.hidden = !simpleMode;
  for (const b of $$("#fxMode [data-mode]")) {
    const on = (b.dataset.mode === "simple") === simpleMode;
    b.classList.toggle("active", on);
    b.setAttribute("aria-pressed", String(on));
  }
  if (!simple) return;
  $("#fxSimpleHue").value = simple.hue;
  $("#fxSimpleSpeed").value = simple.speed;
  $("#fxSimpleBright").value = simple.bright;
  $("#fxSimpleMusic").value = simple.music;
  $("#fxSimpleHueOut").textContent = `${simple.hue > 0 ? "+" : ""}${simple.hue}°`;
  $("#fxSimpleSpeedOut").textContent = `${Number(simple.speed).toFixed(2)}×`;
  $("#fxSimpleBrightOut").textContent = `${Math.round(simple.bright * 100)} %`;
  $("#fxSimpleMusicOut").textContent = `${Math.round(simple.music * 100)} %`;
  const reacts = audioMods(simple.base).length > 0;
  $("#fxSimpleMusicHint").textContent = reacts ? "reagiert weniger ◂ ▸ mehr"
    : "Die Vorlage reagiert noch nicht auf Musik: nach rechts pulsiert sie mit dem Bass";
}

function initSimple() {
  $("#fxMode").addEventListener("click", (ev) => {
    const b = ev.target.closest("[data-mode]");
    if (!b) return;
    simpleMode = b.dataset.mode === "simple";
    savePref("fx.mode", simpleMode ? "simple" : "pro");
    if (simpleMode && cur) resetSimple();   // Vorlage = der Stand, der gerade offen ist
    if (!simpleMode && cur) renderEditor();
    renderSimple();
  });
  const bind = (id, key, parse = parseFloat) => {
    $(id).addEventListener("input", (ev) => {
      if (!simple) return;
      simple[key] = parse(ev.target.value);
      renderSimple();
      applySimple();
    });
  };
  bind("#fxSimpleHue", "hue", (v) => parseInt(v, 10));
  bind("#fxSimpleSpeed", "speed");
  bind("#fxSimpleBright", "bright");
  bind("#fxSimpleMusic", "music");
  $("#fxSimpleVary").addEventListener("click", () => {
    if (!simple) return;
    const r = (a, b) => a + Math.random() * (b - a);
    simple.hue = Math.round(r(-180, 180));
    simple.speed = Math.round(r(0.5, 1.8) * 20) / 20;
    simple.bright = Math.round(r(0.6, 1) * 100) / 100;
    simple.music = Math.round(r(0.6, 1.6) * 20) / 20;
    simple.jitter = {};
    simple.base.layers.forEach((layer, i) => {
      for (const k of Object.keys(layer)) if (numericSpec(layer.generator, k) && k !== "opacity") simple.jitter[`${i}:${k}`] = r(-0.3, 0.3);
    });
    lastChangeAt = 0;
    renderSimple();
    applySimple();
  });
  $("#fxSimpleReset").addEventListener("click", () => {
    if (!simple) return;
    const base = simple.base;
    cur.effect = structuredClone(base);
    simple = { base, hue: 0, speed: base.speed ?? 1, bright: base.brightness ?? 1, music: 1, jitter: null };
    lastChangeAt = 0;
    renderEditor(); changed(); renderSimple();
  });
  $("#fxSimpleSave").addEventListener("click", () => {
    if (!cur) return;
    const base = simple ? simple.base.name : cur.effect.name;
    openForm("Als neuen Effekt speichern", [
      { name: "name", label: "Name", value: `${base} (Variante)`, required: true },
    ], async (v) => {
      cur.effect.name = v.name.trim();
      await save(true);
    });
  });
  renderSimple();
}

// ---------- Ebene kopieren und einfügen (auch in einen anderen Effekt, auch in einem anderen Tab) ----------

const CLIP_KEY = "fx.layerClip";

function readClip() {
  try {
    const c = JSON.parse(localStorage.getItem(CLIP_KEY) || "null");
    return c && c.layer && catalog.generators[c.layer.generator] ? c : null;
  } catch { return null; }
}

function copyLayer(layer) {
  const e = cur.effect;
  const clip = { layer: structuredClone(layer), from: e.name || "Effekt", num: e.layers.indexOf(layer) + 1 };
  try { localStorage.setItem(CLIP_KEY, JSON.stringify(clip)); }
  catch { return toast("Kopieren ging nicht (Browser-Speicher voll oder gesperrt)", true); }
  renderPasteButton();
  const mods = (layer.mods || []).length;
  toast(`Ebene ${clip.num} kopiert${mods ? ` mit ${mods} Modulation${mods === 1 ? "" : "en"}` : ""}. In einem Effekt unter dem Stapel „Einfügen“ (Strg+V)`);
}

function pasteLayer() {
  const clip = readClip();
  if (!clip || !cur) return;
  if (cur.preset) return toast("Ebenen einfügen geht nur im Effekt selbst, nicht im Preset", true);
  const e = cur.effect;
  if (e.layers.length >= 8) return toast("Höchstens 8 Ebenen", true);
  const fresh = structuredClone(clip.layer);
  const at = selLayer ? e.layers.indexOf(selLayer) + 1 : e.layers.length;   // über der gewählten Ebene
  e.layers.splice(at, 0, fresh);
  selLayer = fresh;
  lastChangeAt = 0;   // eigener Rückgängig-Schritt
  renderLayers(); changed();
  const bands = new Set((store.state.settings.audio.bands || []).map((b) => b.id));
  const fixed = new Set(Object.keys(catalog.mod.source.labels || {}));
  const missing = [...new Set((fresh.mods || []).map((m) => m.source).filter((x) => !bands.has(x) && !fixed.has(x)))];
  toast(missing.length ? `Ebene eingefügt. Band fehlt im Soundprofil: ${missing.join(", ")} (liefert 0)` : "Ebene eingefügt", missing.length > 0);
}

function renderPasteButton() {
  const b = $("#fxPasteLayer");
  if (!b) return;
  const clip = readClip();
  b.hidden = !clip;
  if (!clip) return;
  const g = catalog.generators[clip.layer.generator];
  b.title = `Kopierte Ebene einfügen (Strg+V): E${clip.num} ${g ? g.label : clip.layer.generator} aus „${clip.from}“`;
  b.disabled = !cur || !!cur.preset || cur.effect.layers.length >= 8;
}

// ---------- Modulation am Regler ----------

const LONG_PRESS_MS = 550;

function sourceLabel(src) {
  return sourceSpec(catalog.mod.source, src).labels[src] || src;
}

/** Regler zeigt seine Modulation: blauer Bereich, den die Quellen überstreichen, und die Quellen als Schild.
 *  Lange drücken (oder Rechtsklick) legt eine Modulation für diesen Wert an bzw. springt zu ihr. */
function modulatable(ctl, holder, key, spec, rerender, pane = "layers") {
  const range = ctl.querySelector('input[type="range"]');
  if (!range) return ctl;
  ctl.classList.add("modable");
  const lo = spec.minimum ?? spec.exclusiveMinimum ?? 0;
  const hi = spec.maximum ?? spec.exclusiveMaximum ?? 1;
  const mods = (holder.mods || []).filter((m) => m.param === key);
  const hint = "Lange drücken oder Rechtsklick: Modulation anlegen";
  ctl.title = [ctl.title, mods.length ? "Lange drücken oder Rechtsklick: zur Modulation springen" : hint].filter(Boolean).join("\n");
  if (mods.length) {
    ctl.classList.add("modded");
    const wrap = document.createElement("span");
    wrap.className = "mod-wrap";
    range.replaceWith(wrap);
    wrap.append(range);
    const band = document.createElement("span");
    band.className = "mod-band";
    band.setAttribute("aria-hidden", "true");
    wrap.append(band);
    const up = mods.reduce((a, m) => a + Math.max(0, m.amount), 0);
    const down = mods.reduce((a, m) => a + Math.min(0, m.amount), 0);
    const place = () => {
      const v = parseFloat(range.value);
      const span = hi - lo || 1;
      const a = Math.max(lo, Math.min(hi, v + down * span));
      const b = Math.max(lo, Math.min(hi, v + up * span));
      band.style.left = `${((a - lo) / span) * 100}%`;
      band.style.width = `${Math.max(((b - a) / span) * 100, 1)}%`;
    };
    place();
    range.addEventListener("input", place);
    const t = ctl.querySelector(".field-title");
    const names = [...new Set(mods.map((m) => sourceLabel(m.source)))];
    const tag = document.createElement("button");
    tag.type = "button";
    tag.className = "mod-tag";
    tag.title = "Moduliert von: " + names.join(", ") + ". Antippen = zur Modulation";
    tag.innerHTML = `${icon("music")}<span>${esc(names.join(", "))}</span>`;
    tag.addEventListener("click", (ev) => { ev.preventDefault(); ev.stopPropagation(); jumpToMod(holder, key, pane); });
    if (t) t.append(tag); else ctl.prepend(tag);
    // Wert gerade jetzt (mit Modulation): Punkt auf dem Regler und Zahl neben dem Titel
    const now = document.createElement("output");
    now.className = "mod-now";
    now.title = "Wert gerade jetzt, mit Modulation (braucht die 3D-Vorschau)";
    if (t) t.append(now);
    liveDot(wrap, spec, () => liveValue(holder, key), now);
  }
  if (pane === "layers") ctl.append(quickButtons(holder, key, spec, rerender));
  // Signal-Leiste: Quelle gewählt, dann dieser Regler = verbunden
  ctl._connect = (source, name) => connectSource(holder, key, spec, source, name, rerender, pane);
  // Lange drücken: Wert bleibt, wie er vor dem Drücken war
  let timer = null, start = null, before = null;
  const cancel = () => { clearTimeout(timer); timer = null; };
  const fire = () => {
    cancel();
    holder[key] = before;
    addOrJump(holder, key, rerender, pane);
  };
  ctl.addEventListener("pointerdown", (ev) => {
    if (ev.button > 0 || ev.target.closest(".mod-tag, .mod-quick, select")) return;
    start = [ev.clientX, ev.clientY];
    before = holder[key];
    cancel();
    timer = setTimeout(fire, LONG_PRESS_MS);
  });
  ctl.addEventListener("pointermove", (ev) => {
    if (timer && start && Math.hypot(ev.clientX - start[0], ev.clientY - start[1]) > 8) cancel();
  });
  for (const t of ["pointerup", "pointercancel", "pointerleave"]) ctl.addEventListener(t, cancel);
  ctl.addEventListener("contextmenu", (ev) => {
    ev.preventDefault();
    if (timer) return fire();   // Touch: das Kontextmenü kommt mit dem langen Drücken
    before = holder[key];
    addOrJump(holder, key, rerender, pane);
  });
  return ctl;
}

/** Wert eines Parameters gerade jetzt laut Entwurf (null = unbekannt). */
function liveValue(holder, key) {
  const s = latest();
  if (!s || !cur) return null;
  if (holder === cur.effect) return s.fx ? s.fx[key] ?? null : null;
  const L = s.layers && s.layers[cur.effect.layers.indexOf(holder)];
  return L && L.p ? L.p[key] ?? null : null;
}

/** Schnell-Knöpfe: Bänder des Soundprofils (Bass, Mitte, Höhen, sonst die ersten drei) und der Beat. */
function quickSources() {
  const bands = (store.state && store.state.settings.audio.bands) || [];
  const pref = ["bass", "mid", "high"].map((id) => bands.find((b) => b.id === id)).filter(Boolean);
  const picked = pref.length >= 2 ? pref : bands.slice(0, 3);
  return [...picked.map((b) => [b.id, b.name || b.id]), ["beat", "Beat"]];
}

/** Knöpfe unter dem Regler: mit einem Klick an eine Quelle koppeln, nochmal klicken = Kopplung weg. */
function quickButtons(holder, key, spec, rerender) {
  const box = document.createElement("span");
  box.className = "mod-quick";
  box.setAttribute("role", "group");
  box.setAttribute("aria-label", `${spec.title || key} koppeln an`);
  const mods = (holder.mods || []).filter((m) => m.param === key);
  box.innerHTML = quickSources().map(([src, name]) => {
    const on = mods.some((m) => m.source === src);
    return `<button type="button" class="btn small mod-quick-btn ${on ? "on" : ""}" data-quick="${esc(src)}" aria-pressed="${on}"
      style="--src: var(--src-${sourceKind(src)})" title="${on ? `Kopplung an ${esc(name)} entfernen` : `Mit ${esc(name)} koppeln`}">${esc(name)}</button>`;
  }).join("");
  box.addEventListener("click", (ev) => {
    const b = ev.target.closest("[data-quick]");
    if (!b) return;
    ev.preventDefault();
    ev.stopPropagation();
    quickToggle(holder, key, spec, b.dataset.quick, b.textContent, rerender);
  });
  return box;
}

function quickToggle(holder, key, spec, source, name, rerender) {
  holder.mods = holder.mods || [];
  const i = holder.mods.findIndex((m) => m.param === key && m.source === source);
  lastChangeAt = 0;   // eigener Rückgängig-Schritt
  if (i >= 0) {
    holder.mods.splice(i, 1);
    rerender(); changed();
    toast(`Kopplung an ${name} entfernt`);
    return;
  }
  if (holder.mods.length >= 8) return toast("Höchstens 8 Modulationen", true);
  const m = freshMod(holder, key, spec, source);
  holder.mods.push(m);
  rerender(); changed();
  toast(m.amount < 0 ? `Mit ${name} gekoppelt: senkt den Wert, weil der Regler schon fast oben steht. Stärke unten bei der Modulation`
    : `Mit ${name} gekoppelt. Stärke und Hüllkurve unten bei der Modulation`);
}

/** Neue Modulation mit Werten, die zur Art der Quelle passen. Steht der Regler schon fast oben, senkt die Quelle
 *  den Wert, sonst hebt sie ihn an. */
function freshMod(holder, key, spec, source) {
  const lo = spec.minimum ?? spec.exclusiveMinimum ?? 0;
  const hi = spec.maximum ?? spec.exclusiveMaximum ?? 1;
  const room = (hi - holder[key]) / ((hi - lo) || 1);
  const amount = room >= 0.2 ? Math.min(0.5, Math.round(room * 100) / 100) : -0.5;
  const m = { ...structuredClone(catalog.mod_default), param: key, source, amount, invert: false };
  const kind = sourceKind(source);
  if (source === "beat" || source === "bar") Object.assign(m, { attack: 0, attack_unit: "s", release: 0.5, release_unit: "beats" });
  else if (kind === "imp") Object.assign(m, { attack: 0, attack_unit: "s", release: 0.3, release_unit: "s" });
  else if (kind === "sec") Object.assign(m, { attack: 0.5, attack_unit: "s", release: 1, release_unit: "s" });
  else if (kind === "band") Object.assign(m, { attack: 0.02, attack_unit: "s", release: 0.25, release_unit: "s" });
  return m;
}

/** Signal-Leiste: gewählte Quelle an diesen Regler koppeln (gibt es die Kopplung schon, dorthin springen). */
function connectSource(holder, key, spec, source, name, rerender, pane) {
  holder.mods = holder.mods || [];
  const title = spec.title || key;
  if (holder.mods.some((m) => m.param === key && m.source === source)) {
    toast(`${title} hängt schon an ${name}`);
    jumpToMod(holder, key, pane);
    return;
  }
  if (holder.mods.length >= 8) return toast("Höchstens 8 Modulationen", true);
  lastChangeAt = 0;   // eigener Rückgängig-Schritt
  holder.mods.push(freshMod(holder, key, spec, source));
  rerender(); changed();
  toast(`${title} mit ${name} verbunden. Stärke und Hüllkurve unten bei der Modulation`);
}

// ---------- Signal-Leiste: Quellen live, Verbinden per Klick ----------

let arming = null;   // {src, name}: gewählte Quelle, nächster Klick auf einen Regler verbindet
let signals = null;

/** Alle benutzten Quellen im Entwurf (Effekt und Ebenen). */
function usedSources() {
  const out = new Set();
  if (!cur) return out;
  for (const h of [cur.effect, ...cur.effect.layers]) for (const m of h.mods || []) out.add(m.source);
  return out;
}

function arm(src, name) {
  arming = src && !(arming && arming.src === src) ? { src, name } : null;
  document.body.classList.toggle("fx-connecting", !!arming);
  if (arming) document.body.style.setProperty("--connect", `var(--src-${sourceKind(src)})`);
  else document.body.style.removeProperty("--connect");
  if (signals) signals.showArmed(arming && arming.name);
}

function initSignals() {
  signals = signalBar({
    sources: () => {
      if (!store.state || !catalog) return [];
      const spec = sourceSpec(catalog.mod.source, "");
      return spec.enum.map((id) => [id, spec.labels[id] || id]);
    },
    used: usedSources,
    armed: () => arming && arming.src,
    onArm: arm,
    open: loadPref("fx.signals", true),
    onToggle: (open) => savePref("fx.signals", open),
  });
  $(".fx-edit .fx-panes").after(signals);
  // Im Verbinden-Modus liegt über jedem Regler eine Fläche (CSS): Klick verbindet statt zu verstellen
  const target = (ev) => (arming ? ev.target.closest("#tab-effekte .modable") : null);
  document.addEventListener("pointerdown", (ev) => {
    if (target(ev)) { ev.preventDefault(); ev.stopPropagation(); }
  }, true);
  document.addEventListener("click", (ev) => {
    const ctl = target(ev);
    if (!ctl) return;
    ev.preventDefault();
    ev.stopPropagation();
    const { src, name } = arming;
    arm(null);
    if (ctl._connect) ctl._connect(src, name);
  }, true);
  document.addEventListener("keydown", (ev) => {
    if (!arming) return;
    if (ev.key === "Escape") { ev.preventDefault(); arm(null); return; }
    const ctl = ev.key === "Enter" ? target(ev) : null;   // Tastatur: Regler fokussieren, Enter = verbinden
    if (!ctl) return;
    ev.preventDefault();
    const { src, name } = arming;
    arm(null);
    if (ctl._connect) ctl._connect(src, name);
  }, true);
  on("tab", (name) => { if (name !== "effekte" && arming) arm(null); });
}

function addOrJump(holder, key, rerender, pane) {
  holder.mods = holder.mods || [];
  const has = holder.mods.some((m) => m.param === key);
  if (!has) {
    if (holder.mods.length >= 8) return toast("Höchstens 8 Modulationen", true);
    const bands = (store.state.settings.audio.bands || []).map((b) => b.id);
    const source = bands.includes("bass") ? "bass" : bands[0] || catalog.mod_default.source;
    holder.mods.push({ ...structuredClone(catalog.mod_default), param: key, source });
  }
  rerender();
  changed();
  jumpToMod(holder, key, pane, !has);
}

function jumpToMod(holder, key, pane, fresh = false) {
  if (pane !== "layers") showPane(pane);
  const box = pane === "layers" ? $("#fxLayers") : $("#fxEffectMods");
  const rows = $$(`.mod-row[data-mod-param="${key}"]`, box);
  const row = fresh ? rows[rows.length - 1] : rows[0];
  if (!row) return;
  row.scrollIntoView({ block: "nearest", behavior: "smooth" });
  row.classList.remove("flash");
  void row.offsetWidth;
  row.classList.add("flash");
  if (fresh) toast("Modulation angelegt: Quelle und Stärke unten einstellen");
}

// ---------- Test ohne Musik (Vorschau) ----------

function showTestSection(sec) {
  for (const b of document.querySelectorAll("[data-test-sec]")) b.classList.toggle("active", b.dataset.testSec === sec);
  $("#fxTest").classList.toggle("on", !!sec);
}

function initTestButtons() {
  $("#fxTest").addEventListener("click", async (e) => {
    const p = e.target.closest("[data-test-pulse]");
    const s = e.target.closest("[data-test-sec]");
    if (!p && !s) return;
    if (!previewOn()) return toast("Test braucht die 3D-Vorschau (oben einschalten)", true);
    try {
      if (p) await api("POST", "/api/draft/test", { pulse: p.dataset.testPulse });
      else {
        await api("POST", "/api/draft/test", { section: s.dataset.testSec || null });
        showTestSection(s.dataset.testSec);
      }
    } catch (err) { toast(err.message, true); }
  });
  // Bei Abschnitten „DnB“ gibt es kein Normal. Der Zustand kommt erst nach dem Verbinden,
  // beim Start ist store.state also noch leer.
  const sync = () => {
    const dnb = store.state?.settings?.audio?.section_model === "dnb";
    $("[data-test-sec=normal]").hidden = dnb;
  };
  sync();
  on("state", sync);
}

/** Bereich eines Zahlen-Parameters (Effekt oder Ebene) aus dem Katalog. */
function paramSpecOf(holder, key) {
  if (holder === cur.effect) return catalog.effect[key] || {};
  if (key in catalog.layer) return catalog.layer[key];
  return genFields(holder.generator)[key] || {};
}

function modsBlock(holder, params, title) {
  holder.mods = holder.mods || [];
  const box = document.createElement("div");
  box.className = "mods";
  const render = () => {
    box.innerHTML = `<div class="mods-head"><span class="small muted">${esc(title)}</span>
      <button class="btn small" data-add ${holder.mods.length >= 8 ? "disabled" : ""}>${icon("plus")}Modulation</button></div>`;
    holder.mods.forEach((m, j) => {
      const row = document.createElement("div");
      row.className = "mod-row";
      row.dataset.modParam = m.param;
      row.dataset.modIndex = String(j);
      const M = catalog.mod;
      const paramSpec = { title: "Parameter", enum: params.map(([k]) => k), labels: Object.fromEntries(params) };
      const tagged = (el, name) => { el.dataset.mf = name; return el; };
      row.style.setProperty("--src", `var(--src-${sourceKind(m.source)})`);
      row.append(
        fieldControl("param", paramSpec, m.param, (v) => { m.param = v; changed(); }),
        fieldControl("source", sourceSpec(M.source, m.source), m.source, (v) => { m.source = v; render(); changed(); }),
        tagged(fieldControl("amount", M.amount, m.amount, (v) => { m.amount = v; changed(); }), "amount"),
        fieldControl("invert", M.invert, !!m.invert, (v) => { m.invert = v; changed(); }),
        tagged(withUnit(fieldControl("attack", M.attack, m.attack, (v) => { m.attack = v; changed(); }), m, "attack_unit"), "attack"),
        tagged(withUnit(fieldControl("release", M.release, m.release, (v) => { m.release = v; changed(); }), m, "release_unit"), "release"),
      );
      if (m.source === "lfo" || m.source === "random") {
        row.append(fieldControl("sync", M.sync, m.sync, (v) => { m.sync = v; render(); changed(); }));
        if (m.sync === "free") row.append(fieldControl("rate", M.rate, m.rate, (v) => { m.rate = v; changed(); }));
        if (m.source === "lfo") row.append(fieldControl("shape", M.shape, m.shape, (v) => { m.shape = v; changed(); }));
      }
      const del = document.createElement("button");
      del.className = "btn small icon danger";
      del.innerHTML = icon("x");
      del.title = "Modulation entfernen";
      del.setAttribute("aria-label", "Modulation entfernen");
      del.addEventListener("click", () => { holder.mods.splice(j, 1); render(); changed(); });
      row.append(del);
      // Hüllkurve mit Griffen und Live-Verlauf; Ziehen ändert die Felder oben mit
      row.append(modGraphs(m, () => paramSpecOf(holder, m.param), () => holder[m.param],
        () => (holder === cur.effect ? { fx: true } : { li: cur.effect.layers.indexOf(holder) }), () => holder.mods.indexOf(m),
        (field) => {
          if (field) for (const inp of $$(`[data-mf="${field}"] input`, row)) inp.value = m[field];
          changed();
        }));
      box.append(row);
    });
    $("[data-add]", box).addEventListener("click", () => {
      holder.mods.push({ ...structuredClone(catalog.mod_default), param: params[0][0] });
      render(); changed();
    });
  };
  render();
  return box;
}

// ---------- KI per Copy & Paste ----------

async function copyPrompt() {
  try {
    const r = await api("POST", "/api/effects/prompt", {
      wish: $("#fxWish").value, effect: $("#fxSendCurrent").checked ? cur.effect : null,
    });
    const ta = $("#fxPrompt");
    ta.value = r.text;
    $("#fxPromptBox").open = true;
    let ok = false;
    if (navigator.clipboard && window.isSecureContext) {
      try { await navigator.clipboard.writeText(r.text); ok = true; } catch { ok = false; }
    }
    if (!ok) {  // Fallback für http im lokalen Netz (z. B. Tablet)
      ta.select();
      ok = document.execCommand && document.execCommand("copy");
    }
    toast(ok ? "Prompt kopiert. In einen KI-Chat einfügen, Antwort unten einfügen." : "Bitte den Prompt unten markieren und kopieren.");
  } catch (e) { toast(e.message, true); }
}

async function importText(text) {
  if (!text.trim()) return toast("Erst die KI-Antwort einfügen", true);
  try {
    const r = await api("POST", "/api/effects/import", { text });
    cur.effect = r.effect;
    renderEditor();
    changed();
    importNotes = r.warnings;
    showWarnings();
    const n = importNotes.length;
    toast(n ? `Übernommen mit ${n} ${n === 1 ? "Korrektur" : "Korrekturen"}, nachzulesen unter` : "Übernommen, siehe Vorschau", false, n > 0);
  } catch (e) { toast(e.message, true); }
}

// ---------- Bereiche (Ebenen | Info | Mit KI) und ⋯-Menü ----------

function showPane(name) {
  if (!$(`[data-pane="${name}"]`)) name = "layers";
  $$("[data-fxpane]").forEach((b) => {
    const on = b.dataset.fxpane === name;
    b.classList.toggle("active", on);
    b.setAttribute("aria-selected", String(on));
  });
  $$(".fx-pane").forEach((p) => { p.hidden = p.dataset.pane !== name; });
  savePref("fx.pane", name);
}

function initPanes() {
  $$("[data-fxpane]").forEach((b) => b.addEventListener("click", () => showPane(b.dataset.fxpane)));
  showPane(loadPref("fx.pane", "layers"));
}

function initMenu() {
  const menu = $("#fxMenu");
  // Nach einer Wahl und bei Klick daneben wieder zu
  menu.addEventListener("click", (e) => { if (e.target.closest("[role=menuitem]")) menu.open = false; });
  document.addEventListener("click", (e) => { if (menu.open && !menu.contains(e.target)) menu.open = false; });
  menu.addEventListener("keydown", (e) => { if (e.key === "Escape") { menu.open = false; $("summary", menu).focus(); } });
}

// ---------- Hilfe zur Formel-Animation ----------

const FORMULA_EXAMPLES = [   // Name, Farbe, Helligkeit, Tempo
  ["Wellen", "x + t * 0.2", "wave(x * 3 - t)", 0.5],
  ["Pegelbalken", "x", "step(x, bass)", 0],
  ["Schlag läuft aus", "x * 0.5", "kick * (1 - x)", 0],
  ["Glimmen", "noise(x * 4, t)", "noise(x * 6, t) ** 2", 0.3],
  ["Funken auf dem Schlag", "rnd", "step(1 - a * 0.3, rnd) * kick", 0],
  ["Röhren versetzt", "dev + t * 0.1", "tri(x * 2 + dev + t)", 0.4],
];

function formulaHelp(layer) {
  const f = catalog.formula || { variables: {}, functions: {}, levels: "" };
  const bands = (store.state && store.state.settings.audio.bands) || [];
  const box = document.createElement("details");
  box.className = "formula-help";
  box.innerHTML = `<summary class="small">${icon("info")} Formel-Hilfe und Beispiele</summary>
    <div class="formula-examples">${FORMULA_EXAMPLES.map(([n], i) => `<button type="button" class="btn small" data-fex="${i}">${esc(n)}</button>`).join("")}</div>
    <div class="formula-ref">
      <div><h4>Variablen</h4><dl>${Object.entries(f.variables).map(([k, v]) => `<dt><code>${esc(k)}</code></dt><dd>${esc(v)}</dd>`).join("")}
        ${bands.map((b) => `<dt><code>${esc(b.id)}</code></dt><dd>Pegel ${esc(b.name)} 0..1</dd>`).join("")}</dl></div>
      <div><h4>Funktionen</h4><ul>${Object.values(f.functions).map((v) => `<li><code>${esc(v.split(" – ")[0])}</code> ${esc(v.split(" – ")[1] || "")}</li>`).join("")}</ul>
        <p class="muted small">Rechnen mit + − * / % ** · Vergleich wie <code>x &lt; 0.5</code> ergibt 0 oder 1 · <code>a if x &lt; 0.5 else b</code> · <code>pi</code>, <code>tau</code>.
        Farbe = Stelle im Farbverlauf (läuft rundherum), Helligkeit 0..1. Jede Röhre rechnet für sich.</p></div>
    </div>`;
  box.addEventListener("click", (e) => {
    const b = e.target.closest("[data-fex]");
    if (!b) return;
    const [, color, bright, speed] = FORMULA_EXAMPLES[+b.dataset.fex];
    Object.assign(layer, { color, bright, speed });
    renderEditor(); changed();
  });
  return box;
}
