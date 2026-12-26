// Live-Ansicht: Szenen, Master, Blackout, Einfrieren, Flash/Strobo zum Halten, Tap und Fader der Szene.
// Zwei Darstellungen: "Live" (Kacheln, Knopfleiste) und "Pad" (Raster wie ein MIDI-Controller).
// Läuft ohne PIN, nutzt nur die Live-Aktionen.

import { $, $$, action, api, connect, esc, icon, keepAwake, on, showVersion, toast } from "./core.js";
import { initHelp } from "./help.js";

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
    renderGroups();
    renderEffPads();
    renderFx();
    renderPlaylists();
    renderPads();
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
  activePads = new Set();
  renderScenes();
  renderEffPads();
  updatePads();
  renderFaders(true);
}

// ---------- Effekt-Pads der Szene ----------

let activePads = new Set();   // Plätze, die gerade laufen (Halten, Umschalten, Setzen)
let effKey = "";
const MODE_SHORT = { hold: "halten", toggle: "an/aus", set: "setzen" };

function scenePads() {
  const s = panel.scenes.find((x) => x.id === activeScene);
  return s && s.pads ? s.pads : [];
}

function renderEffPads() {
  const pads = scenePads();
  const key = activeScene + "|" + JSON.stringify(pads) + "|" + padCols;
  if (key === effKey) return paintEffPads();
  effKey = key;
  const btn = (p, i, cls) => p
    ? `<button class="${cls}" data-eff="${p.slot}" data-pmode="${p.mode}" aria-pressed="false" title="${esc(p.label)} · ${MODE_SHORT[p.mode]}">
        <span class="lbl">${esc(p.label)}</span><span class="mode">${MODE_SHORT[p.mode]}</span></button>`
    : `<div class="${cls} empty" aria-hidden="true"></div>`;
  $("#effPadBox").hidden = !pads.some(Boolean);
  $("#effPads").innerHTML = pads.map((p, i) => btn(p, i, "live-effpad")).join("");
  const rows = pads.length ? Math.ceil(pads.length / padCols) : 0;
  $("#padEffBox").hidden = !pads.some(Boolean);
  const cur = panel.scenes.find((x) => x.id === activeScene);
  $("#padEffScene").textContent = cur ? `· ${cur.name}` : "";
  $("#padEffects").innerHTML = pads.map((p, i) => btn(p, i, "pad eff")).join("")
    + '<div class="pad empty" aria-hidden="true"></div>'.repeat(Math.max(0, rows * padCols - pads.length));
  effRows = pads.some(Boolean) ? rows : 0;
  paintEffPads();
  fitPads();
}

function paintEffPads() {
  for (const el of $$("[data-eff]")) {
    const on = activePads.has(+el.dataset.eff) || !!el._held;
    el.classList.toggle("on", on);
    el.setAttribute("aria-pressed", String(on));
  }
}

function initEffPads() {
  for (const box of [$("#effPads"), $("#padEffects")]) {
    box.addEventListener("pointerdown", (e) => {
      const b = e.target.closest("[data-eff]");
      if (!b) return;
      e.preventDefault();
      if (b.classList.contains("pad")) hit(b);
      const slot = +b.dataset.eff;
      if (b.dataset.pmode === "hold") {
        try { b.setPointerCapture(e.pointerId); } catch { /* synthetische Zeiger */ }
        b._held = true;
        const end = () => {
          if (!b._held) return;
          b._held = false;
          activePads.delete(slot);
          paintEffPads();
          action("pad.press", { slot, on: false });
        };
        for (const ev of ["pointerup", "pointercancel", "lostpointercapture"]) b.addEventListener(ev, end, { once: true });
        activePads.add(slot);
      } else {   // Umschalten und Setzen: leuchtendes Pad nochmal = aus
        activePads.has(slot) ? activePads.delete(slot) : activePads.add(slot);
      }
      padsLocalAt = performance.now();
      paintEffPads();
      action("pad.press", { slot, on: true });
    });
    box.addEventListener("click", (e) => {       // Tastatur: Enter/Leertaste wie Tippen
      const b = e.target.closest("[data-eff]");
      if (!b || e.detail !== 0) return;
      action("pad.press", { slot: +b.dataset.eff, on: true });
      if (b.dataset.pmode === "hold") setTimeout(() => action("pad.press", { slot: +b.dataset.eff, on: false }), 300);
    });
    box.addEventListener("contextmenu", (e) => e.preventDefault());
  }
}
let padsLocalAt = 0;
let effRows = 0;

// ---------- Playlist ----------

let plKey = "";

function renderPlaylists() {
  const pls = panel.playlists || [];
  $("#plBox").hidden = !pls.length;
  const plTab = $('[data-tab-btn="pl"]');
  if (plTab.hidden !== !pls.length) {
    plTab.hidden = !pls.length;
    if (!pls.length && tab === "pl") setTab("sc");
  }
  const pl = live && live.playlist;
  const seg = pl && pl.segment;
  const key = JSON.stringify([pls.map((p) => [p.id, p.name, p.color, p.genre]), pl && [pl.id, pl.index, pl.entry, pl.variant && pl.variant.n, pl.next, pl.cue, pl.ended,
    pl.detection, pl.advance, seg && [seg.label, seg.left]]]);
  if (key === plKey) return;
  plKey = key;
  const genres = new Set(pls.map((p) => p.genre || ""));
  let lastGenre = null;
  $("#plStart").innerHTML = pls.map((p) => {
    const head = genres.size > 1 && p.genre !== lastGenre ? `<span class="live-genre">${esc(p.genre_label || "")}</span>` : "";
    lastGenre = p.genre;
    return head + `<button class="chip ${pl && pl.id === p.id ? "on" : ""}" data-pl="${esc(p.id)}"
    aria-pressed="${!!(pl && pl.id === p.id)}" style="--c:${esc(p.color)}" title="Von vorn starten">${icon("play")}${esc(p.name)}</button>`;
  }).join("");
  $("#plNow").hidden = !pl;
  $("#plMini").textContent = pl ? `${pl.index + 1}/${pl.count} ${pl.entry}${seg ? ` · ${seg.label}${seg.index !== null ? ` · noch ${seg.left} T.` : ""}` : ""}` : "";
  $("#plState").textContent = pl ? `· ${pl.name}` : "";
  if (pl) {
    $("#plNowText").innerHTML = `${pl.index + 1}/${pl.count} ${esc(pl.entry)}${pl.variant ? ` · ${pl.variant.n}/${pl.variant.of}` : ""}`
      + `${pl.cue ? ` <span class="sub">· ${esc({ drop: "Drop", buildup: "Build-up", breakdown: "Breakdown", quiet: "Ruhige Phase" }[pl.cue])}</span>` : ""}`
      + ` <span class="sub">${pl.ended ? "· Ende" : pl.next ? `· danach ${esc(pl.next)}` : ""}</span>`;
    $("#plNext").disabled = !!pl.ended && !pl.next;
    const song = pl.detection === "bars" || pl.advance === "song";
    $("#plSong").hidden = !song || !seg;
    if (song && seg) $("#plSeg").innerHTML = `<b>${esc(seg.label)}</b>${seg.index !== null ? ` · noch ${seg.left} T.` : ""}`;
  }
}

function initPlaylists() {
  $("#plStart").addEventListener("click", (e) => {
    const b = e.target.closest("[data-pl]");
    if (b) action("playlist.start", { playlist: b.dataset.pl, index: 0 });
  });
  $("#plNext").addEventListener("click", () => action("playlist.next"));
  $("#plPrev").addEventListener("click", () => action("playlist.prev"));
  $("#plStop").addEventListener("click", () => action("playlist.stop"));
  $("#plRestartSong").addEventListener("click", () => action("playlist.restart_song"));
  $("#plSkipSeg").addEventListener("click", () => action("playlist.skip_segment"));
}

// ---------- Effekte aus der Bibliothek ----------

let liveFx = new Map();      // Effekt-ID → Set der laufenden Presets ("" = ohne Preset)
let fxKey = "";
let fxLiveKey = "";

let fxAudio = "all";          // all | audio | calm, gemerkt pro Gerät
try { fxAudio = JSON.parse(localStorage.getItem("licht.fxAudio")) || "all"; } catch { /* egal */ }
const audioMatch = (e, f) => f === "all" || !!e.audio === (f === "audio");
// Auf- und zugeklappte Ordner (Pfad → offen?). Beim Öffnen der Seite sind alle zu. Die Suche klappt Ordner mit
// Treffern auf, was man dabei zuklappt, gilt nur für diese Suche
const folderOpen = new Map();
let searchOpen = new Map();
let searchFor = "";

function renderFx() {
  const fx = (panel.effects || []).filter((e) => audioMatch(e, fxAudio));
  const q = $("#fxFilter").value.trim().toLowerCase();
  const key = JSON.stringify(fx) + "|" + q + "|" + fxAudio;
  for (const b of $$("#fxAudio [data-audio]")) b.setAttribute("aria-pressed", String(b.dataset.audio === fxAudio));
  if (key === fxKey) return paintFx();
  fxKey = key;
  if (q !== searchFor) { searchFor = q; searchOpen = new Map(); }
  $("#fxBox").hidden = !(panel.effects || []).length;
  $("#fxEmpty").hidden = !$("#fxBox").hidden;
  const hits = q ? fx.filter((e) => [e.name, e.folder, ...(e.tags || []), ...e.presets.map((p) => p.name)]
    .some((t) => String(t).toLowerCase().includes(q))) : fx;
  const folders = new Map();
  for (const e of hits) {
    if (!folders.has(e.folder)) folders.set(e.folder, []);
    folders.get(e.folder).push(e);
  }
  const tile = (e) => `
    <div class="live-fx-tile" data-fx-tile="${esc(e.id)}">
      <button class="live-fx-main" data-fx="${esc(e.id)}" aria-pressed="false" title="${esc(e.name)} auf das Ziel setzen">
        <span class="led" aria-hidden="true"></span><span>${esc(e.name)}</span>${e.audio ? `<span class="live-fx-audio-mark" title="reagiert auf Musik" aria-label="reagiert auf Musik">${icon("music")}</span>` : ""}</button>
      ${e.presets.length ? `<div class="live-fx-presets">${e.presets.map((p) =>
        `<button data-fx="${esc(e.id)}" data-preset="${esc(p.id)}" aria-pressed="false" title="${esc(e.name)} · ${esc(p.name)}">${esc(p.name)}</button>`).join("")}</div>` : ""}
    </div>`;
  $("#liveFx").innerHTML = hits.length
    ? [...folders].map(([f, list]) => {
      const open = !f || (q ? searchOpen.get(f) ?? true : folderOpen.get(f) ?? false);   // ohne Ordner: immer zu sehen
      return `<div class="live-fx-folder ${open ? "open" : ""}">${f ? `<h3><button class="live-fx-head" data-folder="${esc(f)}" aria-expanded="${open}">
          ${icon("chevron-right", "caret")}${icon("folder")}<span class="name">${esc(f)}</span>
          <span class="run" hidden><span class="led ok" aria-hidden="true"></span>läuft</span><span class="count">${list.length}</span></button></h3>` : ""}
        <div class="live-fx-grid">${list.map(tile).join("")}</div></div>`;
    }).join("")
    : `<p class="live-fx-empty">Kein Effekt gefunden.</p>`;
  paintFx();
}

/** Laufende Effekte markieren: grüne LED in der Liste, leuchtendes Pad in der Pad-Ansicht */
function paintFx() {
  for (const el of $$("[data-fx]")) {
    const run = liveFx.get(el.dataset.fx);
    const on = !!run && (el.dataset.preset ? run.has(el.dataset.preset) : (el.classList.contains("pad") || run.has("")));
    el.classList.toggle("on", on);
    el.setAttribute("aria-pressed", String(on));
  }
  for (const t of $$("[data-fx-tile]")) {
    const on = liveFx.has(t.dataset.fxTile);
    t.classList.toggle("on", on);
    $(".led", t).classList.toggle("ok", on);
  }
  for (const h of $$(".live-fx-head")) $(".run", h).hidden = !$(".live-fx-tile.on", h.closest(".live-fx-folder"));
}

function toggleFolder(head) {
  const open = head.closest(".live-fx-folder").classList.toggle("open");
  head.setAttribute("aria-expanded", String(open));
  (searchFor ? searchOpen : folderOpen).set(head.dataset.folder, open);
}

function onLiveFx(rt) {
  const map = new Map();
  for (const spec of Object.values(rt.assignments || {})) {
    if (!spec || !spec.effect) continue;
    if (!map.has(spec.effect)) map.set(spec.effect, new Set());
    map.get(spec.effect).add(spec.preset || "");
  }
  const key = JSON.stringify([...map].map(([k, v]) => [k, [...v].sort()]).sort());
  if (key === fxLiveKey) return;
  fxLiveKey = key;
  liveFx = map;
  paintFx();
}

/** Effekt auf das Ziel setzen. Läuft er dort schon, beendet ihn derselbe Tipp (darunter läuft wieder, was vorher lief). */
function pressFx(b) {
  const params = { effect: b.dataset.fx };
  if (b.dataset.preset) params.preset = b.dataset.preset;
  action("live.effect_toggle", params);
}

/** Alles beenden: Szene, Pads, Playlist und Raumlicht aus, die Lampen blenden aus */
function stopAll() {
  action("live.stop", {});
  activeScene = null;
  activePads = new Set();
  padsLocalAt = performance.now();
  paintRoom(false);
  roomLocalAt = performance.now();
  renderScenes();
  renderEffPads();
  updatePads();
  renderFaders(true);
}

function initFx() {
  $("#liveFx").addEventListener("click", (e) => {
    const head = e.target.closest("[data-folder]");
    if (head) return toggleFolder(head);
    const b = e.target.closest("[data-fx]");
    if (b) pressFx(b);
  });
  $("#fxFilter").addEventListener("input", renderFx);
  $("#fxAudio").addEventListener("click", (e) => {
    const b = e.target.closest("[data-audio]");
    if (!b) return;
    fxAudio = b.dataset.audio;
    try { localStorage.setItem("licht.fxAudio", JSON.stringify(fxAudio)); } catch { /* egal */ }
    renderFx();
  });
  $("#fxFilter").addEventListener("keydown", (e) => {
    e.stopPropagation();   // Tastenkürzel (1–9, B, F …) nicht beim Tippen auslösen
    if (e.key === "Escape") { e.target.value = ""; renderFx(); e.target.blur(); }
    if (e.key === "Enter") { const b = $$("#liveFx [data-fx]").find((x) => x.offsetParent); if (b) pressFx(b); }   // nichts aus zugeklappten Ordnern
  });
  $("#fxFilter").addEventListener("keyup", (e) => e.stopPropagation());
}

// ---------- Pad-Ansicht ----------

let mode = "live";
let padKey = "";             // welches Raster gerade aufgebaut ist
let padCols = 8;
let padRows = 2;
let fnRows = 1;               // Funktions-Pads (Blackout … Tap) brauchen bei 3 Spalten 2 Reihen
let groupRows = 0;
let bank = "scenes";          // obere Pads: Szenen oder Effekte aus der Bibliothek
try { const v = localStorage.getItem("licht.padBank"); if (v === "effects" || v === "audio") bank = v; } catch { /* egal */ }
const isFxBank = () => bank === "effects" || bank === "audio";   // audio = nur musikreaktive Effekte

// ---------- Gruppen: an/aus und Ziel für Flash/Strobo ----------

let groupsOff = new Set();   // Stand vom Server, beim Antippen sofort vorweggenommen
let holdGroups = new Set();
let groupsKey = "";
let groupsLocalAt = 0;       // eben selbst geschaltet: kurz keinen älteren Server-Stand drüberschreiben

function renderGroups() {
  const groups = panel.groups || [];
  const key = groups.join("|");
  if (key === groupsKey) return paintGroups();
  groupsKey = key;
  $("#groupBox").hidden = !groups.length;
  $("#liveGroups").innerHTML = groups.map((g) => `<button class="chip grp" data-grp="${esc(g)}" aria-pressed="true"></button>`).join("");
  $("#liveHold").innerHTML = groups.map((g) => `<button class="chip" data-hold="${esc(g)}" aria-pressed="false">${icon("zap")}${esc(g)}</button>`).join("");
  paintGroups();
}

function paintGroups() {
  for (const el of $$("[data-grp]")) {
    const on = !groupsOff.has(el.dataset.grp);
    el.classList.toggle("on", on);
    el.setAttribute("aria-pressed", String(on));
    const html = el.classList.contains("pad")
      ? `<span class="lbl">${esc(el.dataset.grp)}</span><span class="state">${on ? "an" : "aus"}</span>`
      : `${icon(on ? "lightbulb" : "lightbulb-off")}${esc(el.dataset.grp)}${on ? "" : " · aus"}`;
    if (el._html !== html) { el._html = html; el.innerHTML = html; }
  }
  for (const el of $$("[data-hold]")) {
    const on = holdGroups.has(el.dataset.hold);
    el.classList.toggle("on", on);
    el.setAttribute("aria-pressed", String(on));
  }
}

function toggleGroup(g) {
  groupsLocalAt = performance.now();
  groupsOff.has(g) ? groupsOff.delete(g) : groupsOff.add(g);
  paintGroups();
  action("group.set", { group: g, on: !groupsOff.has(g) });
}

function toggleHold(g) {
  groupsLocalAt = performance.now();
  holdGroups.has(g) ? holdGroups.delete(g) : holdGroups.add(g);
  paintGroups();
  action("live.hold_groups", { groups: [...holdGroups] });
}

/** Textfarbe auf einem leuchtenden Pad: dunkel oder weiß, je nachdem was mehr Kontrast hat */
function onColor(hex) {
  const n = parseInt(String(hex).slice(1), 16);
  const ch = [n >> 16, (n >> 8) & 255, n & 255].map((v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; });
  const L = 0.2126 * ch[0] + 0.7152 * ch[1] + 0.0722 * ch[2];
  return (L + 0.05) / 0.0547 >= 1.05 / (L + 0.05) ? "#120e0a" : "#fff";   // 0.0547 = Leuchtdichte von #120e0a + 0.05
}

function renderPads() {
  const view = $("#padView");
  if (view.hidden) return;
  // Handy hochkant 3 (große Pads, Daumen), Handy quer 6, sonst 8 wie ein APC Mini
  padCols = view.clientWidth < 600 ? 3 : view.clientHeight < 500 ? 6 : 8;
  const fx = (panel.effects || []).filter((e) => bank !== "audio" || e.audio);
  const n = isFxBank() ? fx.length : panel.scenes.length;
  padRows = Math.max(padCols < 5 ? 1 : 2, Math.ceil(n / padCols));
  const key = padCols + "|" + bank + "|" + panel.scenes.map((s) => s.id + s.name + s.color).join()
    + "|" + fx.map((e) => e.id + e.name).join() + "|" + (panel.groups || []).join("|");
  if (key !== padKey) {
    padKey = key;
    const free = padRows * padCols - n;
    for (const b of $$("[data-bank]")) b.setAttribute("aria-pressed", String(b.dataset.bank === bank));
    $("#padScenes").setAttribute("aria-label", bank === "audio" ? "Musikreaktive Effekte" : bank === "effects" ? "Effekte" : "Szenen");
    $("#padScenes").innerHTML = (isFxBank()
      ? fx.map((e) => `<button class="pad fx" data-fx="${esc(e.id)}" aria-pressed="false"
          title="${esc(e.folder ? `${e.folder} › ${e.name}` : e.name)}"><span class="lbl">${esc(e.name)}</span></button>`).join("")
      : panel.scenes.map((s, i) => `
      <button class="pad scene" data-scene="${esc(s.id)}" style="--c:${esc(s.color)};--on:${onColor(s.color)}"
        aria-pressed="false" title="${esc(s.description || s.name)}">
        ${i < 9 ? `<span class="key" aria-hidden="true">${i + 1}</span>` : ""}<span class="lbl">${esc(s.name)}</span>
      </button>`).join("")) + '<div class="pad empty" aria-hidden="true"></div>'.repeat(free);
    $$("#padFn .pad.empty").forEach((el) => el.remove());
    const fnCount = $$("#padFn .pad.fn").length;
    fnRows = Math.ceil(fnCount / padCols);
    $("#padFn").insertAdjacentHTML("beforeend", '<div class="pad empty" aria-hidden="true"></div>'.repeat(fnRows * padCols - fnCount));
    const groups = panel.groups || [];
    groupRows = Math.ceil(groups.length / padCols);
    const fill = '<div class="pad empty" aria-hidden="true"></div>'.repeat(groupRows * padCols - groups.length);
    $("#padGroupBox").hidden = !groups.length;
    $("#padGroups").innerHTML = groups.map((g) => `<button class="pad grp" data-grp="${esc(g)}" aria-pressed="true"></button>`).join("") + fill;
    $("#padHold").innerHTML = groups.map((g) => `<button class="pad tgt" data-hold="${esc(g)}" aria-pressed="false" title="Flash und Strobo nur auf ${esc(g)}">${icon("zap")}<span class="lbl">${esc(g)}</span></button>`).join("") + fill;
    groupsKey = "";   // Live-Ansicht ggf. auch neu
    renderGroups();
  }
  effKey = "";
  renderEffPads();
  updatePads();
  paintFx();
  fitPads();
}

/** Pads so groß wie möglich, ohne dass man scrollen muss (Pads lösen beim Drücken aus, Wischen würde stören) */
function fitPads() {
  const view = $("#padView");
  if (view.hidden) return;
  const cs = getComputedStyle(view);
  const W = view.clientWidth - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight);
  const H = view.clientHeight - parseFloat(cs.paddingTop) - parseFloat(cs.paddingBottom);
  const gap = W < 600 ? 8 : 12;
  const section = gap * 2;
  const byW = (W - gap * (padCols - 1)) / padCols;
  // Feste Höhen: Abstände zwischen den Blöcken, in den Rastern, Überschriften der Gruppenreihen
  let fixed = section + gap * (padRows - 1) + $("#padBank").offsetHeight + section;
  fixed += gap * (fnRows - 1);
  let rows = padRows + fnRows;
  if (groupRows) {
    const caps = $$("#padGroupBox .pad-cap", view).reduce((h, el) => h + el.offsetHeight, 0);
    fixed += section + caps + gap * 3 + 2 * gap * (groupRows - 1);
    rows += 2 * groupRows;
  }
  if (effRows) {
    fixed += section + $("#padEffBox .pad-cap").offsetHeight + gap + gap * (effRows - 1);
    rows += effRows;
  }
  const byH = (H - fixed) / rows;
  // Quadratisch, solange es passt. Ist nach oben Platz (Handy hochkant), dürfen Pads höher werden: größere Ziele
  const max = padCols < 5 ? 190 : 150;   // Handy hochkant: drei große Pads nebeneinander
  const w = Math.floor(Math.max(56, Math.min(byW, byH, max)));
  const h = Math.floor(Math.max(56, Math.min(byH, w * 1.35, max)));
  view.style.setProperty("--pad", Math.min(w, h) + "px");
  view.style.setProperty("--pad-w", w + "px");
  view.style.setProperty("--pad-h", h + "px");
  view.style.setProperty("--cols", padCols);
  view.style.setProperty("--pad-gap", gap + "px");
  view.style.setProperty("--pad-section", section + "px");
}

function updatePads() {
  for (const el of $$("#padScenes [data-scene]")) {
    const on = el.dataset.scene === activeScene;
    el.classList.toggle("on", on);
    el.setAttribute("aria-pressed", String(on));
  }
}

/** Kurzes Aufblitzen beim Anschlag */
function hit(el) {
  el.classList.add("hit");
  clearTimeout(el._hit);
  el._hit = setTimeout(() => el.classList.remove("hit"), 90);
}

/** Pad, das beim Drücken auslöst (wie am Controller). Tastatur (Enter/Leertaste) über click ohne Zeiger. */
function pressPad(el, fn) {
  el.addEventListener("pointerdown", (e) => { e.preventDefault(); hit(el); fn(); });
  el.addEventListener("click", (e) => { if (e.detail === 0) { hit(el); fn(); } });
  el.addEventListener("contextmenu", (e) => e.preventDefault());
}

function initPads() {
  const grid = $("#padScenes");
  const runPad = (b) => { hit(b); if (b.dataset.fx) pressFx(b); else activate(b.dataset.scene); };
  grid.addEventListener("pointerdown", (e) => {
    const b = e.target.closest("[data-scene], [data-fx]");
    if (!b) return;
    e.preventDefault();
    runPad(b);
  });
  grid.addEventListener("click", (e) => {
    const b = e.target.closest("[data-scene], [data-fx]");
    if (b && e.detail === 0) runPad(b);
  });
  for (const b of $$("[data-bank]")) b.addEventListener("click", () => {
    bank = ["effects", "audio"].includes(b.dataset.bank) ? b.dataset.bank : "scenes";
    try { localStorage.setItem("licht.padBank", bank); } catch { /* egal */ }
    renderPads();
  });
  grid.addEventListener("contextmenu", (e) => e.preventDefault());
  for (const box of ["#padGroups", "#padHold", "#liveGroups", "#liveHold"]) {
    const el = $(box);
    const run = (b) => { if (b.dataset.grp) toggleGroup(b.dataset.grp); else toggleHold(b.dataset.hold); };
    const pick = (e) => e.target.closest("[data-grp], [data-hold]");
    if (box.startsWith("#pad")) {
      el.addEventListener("pointerdown", (e) => { const b = pick(e); if (b) { e.preventDefault(); hit(b); run(b); } });
      el.addEventListener("click", (e) => { const b = pick(e); if (b && e.detail === 0) { hit(b); run(b); } });
      el.addEventListener("contextmenu", (e) => e.preventDefault());
    } else {
      el.addEventListener("click", (e) => { const b = pick(e); if (b) run(b); });
    }
  }
  pressPad($("#padBlackout"), () => action("blackout.toggle"));
  pressPad($("#padFreeze"), () => action("live.freeze_toggle"));
  pressPad($("#padTap"), () => action("tempo.tap"));
  pressPad($("#padStop"), stopAll);
  holds.pad = { f: holdButton($("#padFlash"), "live.flash"), s: holdButton($("#padStrobe"), "live.strobe") };
  new ResizeObserver(() => { if (mode === "pad") renderPads(); }).observe($("#padView"));
}

// ---------- Reiter unten: Szenen, Effekte, Playlist, Pads, Mehr ----------

const TABS = ["sc", "fx", "pl", "pd", "mo"];
let tab = "sc";
function setTab(t) {
  tab = TABS.includes(t) ? t : "sc";
  if ($(`[data-tab-btn="${tab}"]`).hidden) tab = "sc";
  for (const b of $$("[data-tab-btn]")) b.setAttribute("aria-selected", String(b.dataset.tabBtn === tab));
  for (const el of $$("#liveView [data-tab]")) el.classList.toggle("tab-off", el.dataset.tab !== tab);
  $("#liveView").scrollTop = 0;
  try { localStorage.setItem("licht.liveTab", tab); } catch { /* egal */ }
  setMode(tab === "pd" ? "pad" : "live");
}

function setMode(m) {
  mode = m === "pad" ? "pad" : "live";
  document.body.classList.toggle("pad-mode", mode === "pad");
  $("#liveView").hidden = mode === "pad";
  $("#padView").hidden = mode !== "pad";
  history.replaceState(null, "", mode === "pad" ? "#pad" : location.pathname);
  for (const h of Object.values(holds)) { h.f.stop(); h.s.stop(); }
  if (mode === "pad") renderPads();
}

function startMode() {
  let t = location.hash === "#pad" ? "pd" : null;
  if (!t) {
    try {
      t = localStorage.getItem("licht.liveTab");
      if (!t && localStorage.getItem("licht.liveMode") === "pad") t = "pd";   // Einstellung von vor v0.28
    } catch { /* egal */ }
  }
  for (const b of $$("[data-tab-btn]")) b.addEventListener("click", () => setTab(b.dataset.tabBtn));
  setTab(t || "sc");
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
const serverHold = { "live.flash": false, "live.strobe": false };   // was der Server meldet (auch andere Geräte)
const holdEls = [];
function paintHold(el) {
  const on = !!el._held || serverHold[el._hold];
  el.classList.toggle("on", on);
  el.setAttribute("aria-pressed", String(on));
}

function holdButton(el, name) {
  let timer = null;
  el._hold = name;
  holdEls.push(el);
  const start = () => {
    if (timer) return;
    el._held = true;
    paintHold(el);
    action(name, { on: true });
    timer = setInterval(() => action(name, { on: true }), 400);
  };
  const stop = () => {
    if (!timer) return;
    clearInterval(timer);
    timer = null;
    el._held = false;
    paintHold(el);
    action(name, { on: false });
  };
  el.addEventListener("pointerdown", (e) => {
    e.preventDefault();
    try { el.setPointerCapture(e.pointerId); } catch { /* synthetische Zeiger */ }
    if (el.classList.contains("pad")) hit(el);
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

const holds = {};   // je Ansicht: f = Flash, s = Strobo
function initButtons() {
  holds.live = { f: holdButton($("#liveFlash"), "live.flash"), s: holdButton($("#liveStrobe"), "live.strobe") };
  $("#liveBlackout").addEventListener("click", () => action("blackout.toggle"));
  $("#liveFreeze").addEventListener("click", () => action("live.freeze_toggle"));
  $("#liveTap").addEventListener("click", () => action("tempo.tap"));
  $("#liveStop").addEventListener("click", stopAll);
  $("#liveRoom").addEventListener("click", toggleRoom);
  $("#scenes").addEventListener("click", (e) => {
    const b = e.target.closest("[data-scene]");
    if (b) activate(b.dataset.scene);
  });
  if (document.fullscreenEnabled) {
    const toggleFull = () => {
      if (document.fullscreenElement) document.exitFullscreen();
      else document.documentElement.requestFullscreen().catch(() => {});
    };
    $("#fullscreen").hidden = false;
    $("#moreFullscreen").hidden = false;
    $("#fullscreen").addEventListener("click", toggleFull);
    $("#moreFullscreen").addEventListener("click", toggleFull);
    document.addEventListener("fullscreenchange", () => {
      $("#fullscreen").innerHTML = icon(document.fullscreenElement ? "minimize" : "maximize");
    });
  }
}

// ---------- Handy: kurz vibrieren bei jedem Tipp (Android; iPhone-Browser können das nicht) ----------

let vibrateOn = true;
function initVibrate() {
  try { vibrateOn = localStorage.getItem("licht.vibrate") !== "0"; } catch { /* egal */ }
  const btn = $("#vibrateToggle");
  if (!("wakeLock" in navigator)) $("#awakeChip").hidden = true;
  if (!("vibrate" in navigator)) { btn.hidden = true; vibrateOn = false; return; }
  const paint = () => { btn.setAttribute("aria-pressed", String(vibrateOn)); btn.classList.toggle("on", vibrateOn); };
  paint();
  btn.addEventListener("click", () => {
    vibrateOn = !vibrateOn;
    try { localStorage.setItem("licht.vibrate", vibrateOn ? "1" : "0"); } catch { /* egal */ }
    paint();
  });
  document.addEventListener("pointerdown", (e) => {
    if (vibrateOn && e.pointerType === "touch" && e.target.closest("button, .pad, .chip")) {
      try { navigator.vibrate(12); } catch { /* egal */ }
    }
  }, true);
}

function initKeys() {
  const typing = () => ["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement.tagName)
    && document.activeElement.type !== "range";
  document.addEventListener("keydown", (e) => {
    if (e.ctrlKey || e.metaKey || e.altKey || typing() || $("#helpDialog[open]")) return;
    const k = e.key.toLowerCase();
    if (k === "f" && !e.repeat) holds[mode].f.start();
    else if (k === "s" && !e.repeat) holds[mode].s.start();
    else if (e.repeat) return;
    else if (k === "t") action("tempo.tap");
    else if (k === "b") action("blackout.toggle");
    else if (k === "e") action("live.freeze_toggle");
    else if (k === "r") toggleRoom();
    else if (k === "x") stopAll();
    else if (/^[1-9]$/.test(k) && panel.scenes[+k - 1]) activate(panel.scenes[+k - 1].id);
    else if (k === "n" && live && live.playlist) action("playlist.next");
    else if (k === "/" && !$("#fxBox").hidden) { e.preventDefault(); setTab("fx"); $("#fxFilter").focus(); }
  });
  document.addEventListener("keyup", (e) => {
    const k = e.key.toLowerCase();
    if (k === "f") holds[mode].f.stop();
    if (k === "s") holds[mode].s.stop();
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
  if (performance.now() - roomLocalAt > 700) paintRoom(!!(l.room && l.room.on));
  for (const [el, on] of [[$("#padBlackout"), !!rt.blackout], [$("#padFreeze"), !!st.frozen]]) {
    el.classList.toggle("on", on);
    el.setAttribute("aria-pressed", String(on));
  }
  const off = (st.groups_off || []).join("|");
  const hold = (st.hold_groups || []).join("|");
  if (performance.now() - groupsLocalAt > 700
      && (off !== [...groupsOff].sort().join("|") || hold !== [...holdGroups].sort().join("|"))) {
    groupsOff = new Set(st.groups_off || []);
    holdGroups = new Set(st.hold_groups || []);
    paintGroups();
  }
  serverHold["live.flash"] = !!st.flash;
  serverHold["live.strobe"] = !!st.strobe;
  holdEls.forEach(paintHold);
  onLiveFx(rt);
  renderPlaylists();
  const a = l.audio || {};
  $("#bpm").textContent = a.bpm ? Math.round(a.bpm) : "–";
  const sec = a.source && a.source.kind !== "off" ? a.section : null;
  const badge = $("#liveSec");
  if (badge.dataset.sec !== (sec || "")) {
    badge.dataset.sec = sec || "";
    badge.textContent = sec ? SECTION_SHORT[sec] || sec : "";
  }
  const scene = l.scene ? l.scene.active : null;
  if (scene !== activeScene || (l.scene && l.scene.modified) !== lastModified) {
    activeScene = scene;
    lastModified = l.scene && l.scene.modified;
    renderScenes();
    renderEffPads();
    updatePads();
  }
  const ap = (l.scene && l.scene.pads) || [];
  if (performance.now() - padsLocalAt > 700 && ap.join("|") !== [...activePads].sort().join("|")) {
    activePads = new Set(ap);
    paintEffPads();
  }
  renderFaders();
  updateFaders();
}
let lastModified = false;

// ---------- Raumlicht ----------

let roomLocalAt = 0;   // eben selbst geschaltet: kurz keinen älteren Server-Stand drüberschreiben
function paintRoom(on) {
  const b = $("#liveRoom");
  b.classList.toggle("on", on);
  b.setAttribute("aria-pressed", String(on));
}
function toggleRoom() {
  paintRoom($("#liveRoom").getAttribute("aria-pressed") !== "true");
  roomLocalAt = performance.now();
  action("room.toggle");
}
const SECTION_SHORT = { silence: "Stille", normal: "Normal", breakdown: "Breakdown", quiet: "Ruhig", buildup: "Build-up", drop: "Drop" };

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
  if (mode === "pad") {
    const tap = $("#padTap");
    tap.style.setProperty("--beat", (0.25 + 0.75 * flash * flash).toFixed(3));
    tap.classList.toggle("one", beat === 0);
  }
}

// ---------- Start ----------

// Ohne WebSocket (z. B. Proxy, WLAN wackelt) per HTTP weiter: Status jede Sekunde abfragen, Knöpfe gehen
// ohnehin über HTTP, wenn der WebSocket fehlt. "Keine Verbindung" nur, wenn auch das scheitert.
let wsOpen = false;
let httpOk = true;
const showOffline = () => {
  const ok = wsOpen || httpOk;
  $("#offline").hidden = ok;
  const led = $("#connLed");
  led.classList.toggle("ok", ok);
  led.setAttribute("aria-label", ok ? "Verbunden" : "Keine Verbindung");
  led.title = led.getAttribute("aria-label");
};
on("connection", (ok) => { wsOpen = ok; showOffline(); });
setInterval(async () => {
  if (wsOpen) return;
  try { onLive(await api("GET", "/api/live")); httpOk = true; } catch { httpOk = false; }
  showOffline();
}, 1000);
on("live", onLive);
on("ws:scenes", loadPanel);
on("ws:playlists", loadPanel);
on("effects-changed", loadPanel);
showVersion();
initMaster();
initButtons();
initPads();
initEffPads();
initFx();
initPlaylists();
initKeys();
initVibrate();
initHelp(() => "live");
startMode();
loadPanel();
connect({ onOpen: loadPanel, frames: false });
requestAnimationFrame(animate);
keepAwake();
document.addEventListener("pointerdown", keepAwake, { once: true });   // manche Browser wollen erst eine Berührung
