// Einstieg: Tabs, Kopfzeile, Tab „Raum" (Ansicht, Positionen, Zuweisungen).

import { $, $$, action, api, connect, effectOptions, emit, esc, icon, initDialog, keepAwake, on, previewOn, setPreview, store, targetLabel, targetOptions, showVersion, toast } from "./core.js";
import { initAudio } from "./audio.js";
import { initCalibrate } from "./calibrate.js";
import { initDevices } from "./devices.js";
import { initDevTools } from "./devtools.js";
import { initEffects } from "./effects.js";
import { initGroups } from "./groups.js";
import { initSegments } from "./segments.js";
import { RoomView } from "./room.js";
import { WALLS, onWall, wallFrame } from "./mount.js";
import { initPlaylists } from "./playlists.js";
import { initSetup } from "./setup.js";
import { initSettings } from "./settings.js";
import { initNews } from "./news.js";
import { initHelp } from "./help.js";
import { initImport } from "./importer.js";
import { initUpdate, overlay, sleep, started } from "./update.js";
import { initHandy } from "./handy.js";
import { initWledConfig } from "./wledcfg.js";
import { initMessages } from "./messages.js";
import { initTopbar, markTab } from "./topbar.js";
import { initMidi } from "./midi.js";
import { initWishes } from "./wishes.js";
import { initColorPicker } from "./colorpick.js";

let roomLocalAt = 0;   // Raumlicht eben selbst geschaltet: kurz keinen älteren Server-Stand drüberschreiben

// ---------- Tabs ----------

function showTab(name) {
  // Früherer Tab „Einstellungen“ (Lesezeichen): jetzt der Tab System
  if (name === "einstellungen") name = "system";
  if (name === "szenen") name = "effekte";   // gab es bis v0.53
  const tabs = $$("[data-tab]").map((b) => b.dataset.tab);
  if (!tabs.includes(name)) name = tabs[0];
  for (const t of tabs) $(`#tab-${t}`).hidden = t !== name;
  markTab(name);
  if (location.hash !== "#" + name) history.replaceState(null, "", "#" + name);
  emit("tab", name);
}

// ---------- Kopfzeile ----------

function initHeader() {
  // Höhe der Kopfzeile für alles, was darunter stehen bleibt (z. B. Leiste und Vorschau der Effektseite)
  const bar = document.querySelector(".topbar");
  const setH = () => document.documentElement.style.setProperty("--topbar-h", `${Math.ceil(bar.getBoundingClientRect().height)}px`);
  new ResizeObserver(setH).observe(bar);
  setH();
  initTopbar();
  // Punkt links: grün verbunden, gelb wenn etwas klemmt (dann steht der Wert statt der Version da), rot ohne Verbindung
  let connected = null;
  const strain = { fps: null, cpu: null };   // Anzeige und Erklärung, solange es klemmt
  const showStatus = () => {
    const bad = connected === false ? null : strain.fps || strain.cpu;
    $("#conn").className = connected === false ? "dot" : bad ? "dot warn" : connected ? "dot on" : "dot off";
    $("#connText").textContent = connected ? "ok" : connected === false ? "unterbrochen, versucht es weiter" : "wird aufgebaut";
    $("#connText").className = connected ? "ok" : connected === false ? "bad" : "";
    $("#statusWarn").hidden = !bad;
    $("#statusWarn").textContent = bad ? bad.short : "";
    $("#appVersion").hidden = !!bad;
    $("#statusHint").hidden = !bad;
    $("#statusHint").textContent = bad ? bad.hint : "";
    $("#statusMenu").textContent = connected === false ? "unterbrochen" : `${$("#fps").textContent} · CPU ${$("#cpuLoad").textContent}`;
    bar.classList.toggle("offline", connected === false);
    bar.classList.toggle("strained", !!bad);
  };
  on("connection", (ok) => { connected = ok; showStatus(); });
  let dragging = false;
  let timer = null;
  const master = $("#master");
  master.addEventListener("pointerdown", () => { dragging = true; });
  master.addEventListener("pointerup", () => setTimeout(() => { dragging = false; }, 400));
  master.addEventListener("input", () => {
    $("#masterVal").textContent = Math.round(master.value * 100) + " %";
    if (timer) return;
    timer = setTimeout(() => { timer = null; action("master.set", { value: parseFloat(master.value) }); }, 40);
  });
  // Ausgabe gibt es zweimal: als Knopf und (Tablet hochkant, Handy) im Menü ⋯
  const showOutput = (v) => {
    $("#output").checked = $("#outputMenu").checked = v;
    bar.classList.toggle("no-output", !v);
  };
  for (const id of ["#output", "#outputMenu"]) {
    $(id).addEventListener("change", (e) => { showOutput(e.target.checked); action("output.set", { on: e.target.checked }); });
  }
  $("#previewToggle").checked = previewOn();
  $("#previewToggle").addEventListener("change", (e) => setPreview(e.target.checked));
  $$("[data-preview-on]").forEach((b) => b.addEventListener("click", () => setPreview(true)));
  on("preview", (v) => { $("#previewToggle").checked = v; $("#sysPreview").checked = v; });
  $("#blackout").addEventListener("click", () => action("blackout.toggle"));
  $("#roomBtn").addEventListener("click", () => {
    const b = $("#roomBtn");
    const on = b.getAttribute("aria-pressed") !== "true";
    b.classList.toggle("active", on);
    b.setAttribute("aria-pressed", String(on));
    roomLocalAt = performance.now();
    action("room.toggle");
  });
  $("#quitBtn").addEventListener("click", quitProgram);
  $("#restartBtn").addEventListener("click", restartProgram);
  on("state", () => {
    const msg = store.state.git_problem;
    const box = $("#gitProblem");
    box.hidden = !msg;
    if (msg) box.textContent = `Git-Problem: ${msg} Bis dahin werden Änderungen nur in die Dateien gespeichert, nicht in Git.`;
    // Kaputte Einstellungsdatei beim Start ersetzt: einmal sagen, was passiert ist, bis „Verstanden“
    const data = store.state.data_problem;
    const seen = localStorage.getItem("dataProblemSeen");
    $("#dataProblem").hidden = !data || seen === data;
    if (data) $("#dataProblemText").textContent = data;
  });
  $("#dataProblemOk").addEventListener("click", () => {
    if (store.state && store.state.data_problem) localStorage.setItem("dataProblemSeen", store.state.data_problem);
    $("#dataProblem").hidden = true;
  });
  // Ursache, wenn die Bildrate fällt: selbst zu viel gerechnet (CPU-Zeit pro Bild) oder ausgebremst (gewartet)
  const fpsHint = (eng, slow) => {
    const ms = (v) => (v ?? "–").toString().replace(".", ",");
    let t = "Bilder pro Sekunde, die das Programm für die Lampen rechnet (Ist / Soll)."
      + `\nPro Bild: ${ms(eng.tick_ms)} ms, davon selbst gerechnet ${ms(eng.tick_cpu_ms)} ms. Zu spät dran: ${ms(eng.late_ms)} ms.`;
    if (!slow) return t;
    const budget = 1000 / Math.max(1, eng.fps_target);
    if ((eng.tick_cpu_ms ?? 0) > budget * 0.7) {
      t += "\nDas Programm rechnet zu viel für diesen Rechner: 3D-Vorschau aus, einfachere Effekte oder Bildrate senken (Geräte › Typen & Ausgabe).";
    } else {
      t += "\nDas Programm wird ausgebremst, es wartet mehr, als es rechnet. Meist belegt ein anderes Programm (oft der Browser) den Rechner: "
        + "andere Programme und Tabs schließen, Energiesparmodus aus.";
    }
    return t;
  };
  // Bildrate des Programms (nicht des Browsers). Bleibt sie einige Sekunden deutlich unter dem Soll: gelb mit Tipp
  let slowSince = null;
  const showFps = (eng) => {
    const el = $("#fps");
    if (eng.fps === undefined) { el.textContent = "– fps"; return; }
    el.textContent = `${Math.round(eng.fps)} / ${eng.fps_target} fps`;
    const now = performance.now();
    slowSince = eng.fps < eng.fps_target * 0.8 ? (slowSince ?? now) : null;
    const slow = slowSince !== null && now - slowSince > 3000;
    el.classList.toggle("slow", slow);
    el.title = fpsHint(eng, slow);
    strain.fps = slow ? { short: `${Math.round(eng.fps)} / ${eng.fps_target} fps`, hint: el.title } : null;
  };
  // Auslastung des Rechners: Prozessor gesamt, Details im Tooltip. Lange über 90 %: gelb
  let busySince = null;
  const num = (v, d = 0) => v.toLocaleString("de-DE", { maximumFractionDigits: d });
  const showLoad = (sys) => {
    const el = $("#cpuLoad");
    if (!sys) { el.textContent = "–"; return; }
    const cpu = sys.cpu;
    el.textContent = cpu === undefined ? "–" : `${Math.round(cpu)} %`;
    const now = performance.now();
    busySince = cpu >= 90 ? (busySince ?? now) : null;
    const busy = busySince !== null && now - busySince > 3000;
    el.classList.toggle("slow", busy);
    const lines = [`Prozessor gesamt (${sys.cores} Kerne): ${cpu === undefined ? "–" : num(cpu) + " %"}`,
      `davon dieses Programm: ${sys.proc_cpu === undefined ? "–" : num(sys.proc_cpu, 1) + " %"}`];
    if (sys.mem_total_mb) {
      lines.push(`Arbeitsspeicher: ${num(sys.mem_used_mb / 1024, 1)} von ${num(sys.mem_total_mb / 1024, 1)} GB belegt (${num(sys.mem)} %)`);
    }
    if (sys.proc_mem_mb !== undefined) lines.push(`davon dieses Programm: ${num(sys.proc_mem_mb)} MB`);
    if (!sys.psutil) lines.push("Für die Gesamtwerte fehlt das Paket psutil. Es kommt mit dem nächsten Update "
      + "oder über „pip install -r requirements.txt“.");
    if (busy) lines.push("Der Rechner ist fast voll ausgelastet. Hilft: andere Programme schließen, 3D-Vorschau aus.");
    el.title = "Auslastung des Rechners, einmal pro Sekunde gemessen\n" + lines.join("\n");
    strain.cpu = busy ? { short: `CPU ${Math.round(cpu)} %`, hint: lines.join("\n") } : null;
  };
  on("live", (l) => {
    const eng = (l && l.engine) || {};
    const rt = eng.runtime || {};
    showFps(eng);
    showLoad(eng.sys);
    showStatus();
    if (!dragging && rt.master !== undefined) {
      master.value = rt.master;
      $("#masterVal").textContent = Math.round(rt.master * 100) + " %";
    }
    if (rt.output !== undefined) showOutput(rt.output);
    $("#blackout").classList.toggle("active", !!rt.blackout);
    $("#blackout").setAttribute("aria-pressed", String(!!rt.blackout));
    if (performance.now() - roomLocalAt > 700) {
      const room = !!(l && l.room && l.room.on);
      $("#roomBtn").classList.toggle("active", room);
      $("#roomBtn").setAttribute("aria-pressed", String(room));
    }
    // In der Live-Ansicht ausgeschaltete Gruppen: sonst wundert man sich hier über dunkle Geräte
    const off = (eng.live && eng.live.groups_off) || [];
    const box = $("#groupsOffInfo");
    const key = off.join("|");
    if (box.dataset.key !== key) {
      box.dataset.key = key;
      box.hidden = !off.length;
      box.innerHTML = off.length ? `${icon("triangle-alert")}<span>In der Live-Ansicht aus: ${off.map(esc).join(", ")}</span>
        <button class="btn small" id="groupsAllOn">Alle an</button>` : "";
      if (off.length) $("#groupsAllOn").addEventListener("click", () => off.forEach((g) => action("group.set", { group: g, on: true })));
    }
  });
}

// ---------- Programm beenden ----------

async function quitProgram() {
  const git = store.state && store.state.settings.git;
  const what = !store.state || !store.state.git || !git.auto_commit ? ""
    : git.push ? " Vorher werden die Daten in Git gesichert und zu GitHub hochgeladen." : " Vorher werden die Daten in Git gesichert.";
  if (!confirm(`Programm beenden?${what}\n\nDie Lampen fallen danach nach ein paar Sekunden auf ihr Grundlicht zurück. `
    + "Neu starten mit start-windows.bat (Autostart: beim nächsten Windows-Start).")) return;
  const box = document.createElement("div");
  box.className = "quit-overlay";
  box.innerHTML = `<div class="card"><h2>Programm wird beendet …</h2><p class="muted">Daten werden gesichert${git && git.push ? " und hochgeladen" : ""}. Das kann ein paar Sekunden dauern.</p></div>`;
  document.body.append(box);
  let r;
  try { r = await api("POST", "/api/quit"); }
  catch (e) {
    box.querySelector(".card").innerHTML = `<h2>Beenden ging nicht</h2><p class="bad">${esc(e.message)}</p>
      <div class="row end"><button class="btn" id="quitClose">Schließen</button></div>`;
    $("#quitClose").addEventListener("click", () => box.remove());
    return;
  }
  const lines = [];
  if (r.skipped) lines.push(`<p class="muted">Git-Sicherung ist ausgeschaltet (Tab System › Daten &amp; GitHub).</p>`);
  else if (r.error) lines.push(`<p class="bad">Daten nicht in Git gesichert: ${esc(r.error)}</p><p class="muted">Die Dateien selbst sind gespeichert.</p>`);
  else {
    lines.push(`<p class="ok">${r.committed ? "Daten in Git gesichert." : "Keine neuen Änderungen, in Git ist alles aktuell."}</p>`);
    if (r.pushed === true) lines.push(`<p class="ok">Zu GitHub hochgeladen.</p>`);
    else if (r.push_error) lines.push(`<p class="bad">Nicht hochgeladen: ${esc(r.push_error)}</p>`);
  }
  box.querySelector(".card").innerHTML = `<h2>Programm beendet</h2>${lines.join("")}
    <p class="muted small">Neu starten mit start-windows.bat, per Autostart beim nächsten Windows-Start. Dieses Fenster kann zu.</p>`;
}

// ---------- Programm neu starten ----------
// Beenden und frisch starten, z. B. wenn eine Soundkarte oder ein Treiber hängt. Wer neu startet:
// Autostart bzw. start-windows.bat (im selben Fenster), sonst das Programm selbst. Diese Seite wartet und lädt neu.

async function restartProgram() {
  if (!confirm("Programm neu starten?\n\nDie Lampen sind dabei ein paar Sekunden ohne Bild. Die Daten werden vorher "
    + "gesichert, zu GitHub hochgeladen wird erst beim nächsten Beenden.")) return;
  overlay("Neustart …", `<p class="muted">Daten werden gesichert, dann startet das Programm neu.</p>`);
  let res;
  try { res = await api("POST", "/api/restart"); }
  catch (e) {
    const box = overlay("Neustart ging nicht", `<p class="bad">${esc(e.message)}</p>
      <div class="row end"><button class="btn" id="restartClose">Schließen</button></div>`);
    box.querySelector("#restartClose").addEventListener("click", () => box.remove());
    return;
  }
  // Neues Programm erkennen: anderer Startzeitpunkt, oder einmal weg und wieder da
  const t0 = Date.now();
  let wentDown = false;
  while (Date.now() - t0 < 90 * 1000) {
    await sleep(500);
    const now = await started();
    const s = Math.round((Date.now() - t0) / 1000);
    if (!now.up) wentDown = true;
    if (now.up && ((now.started && now.started !== res.started) || (wentDown && !now.started))) {
      overlay("Neustart fertig", `<p class="ok">Das Programm läuft wieder (${s} s). Seite lädt neu …</p>`);
      await sleep(600);
      location.reload();
      return;
    }
    overlay("Neustart …", `<p class="muted">${wentDown ? "Programm startet wieder." : "Daten werden gesichert, dann wird das Programm kurz beendet."} (${s} s)</p>`);
  }
  const box = overlay("Neustart dauert länger", `<p class="bad">Das Programm ist noch nicht wieder da.</p>
    <p class="muted">Läuft es nicht, starte es mit start-windows.bat. Steht im Programmfenster ein Fehler, schick ihn an Claude.</p>
    <div class="row end"><button class="btn" id="restartReload">Seite neu laden</button></div>`);
  box.querySelector("#restartReload").addEventListener("click", () => location.reload());
}

// ---------- Raum ----------

let room = null;
let selected = null;

function initRoom() {
  room = new RoomView($("#roomCanvas"), {
    mode: "top", source: "live", editable: true,
    onSelect: (id) => { selected = id; renderInspector(); if (id) setPanel(true); },
    onChange: () => { renderInspector(); updatePendingButtons(); },
  });
  $$("[data-roomview]").forEach((b) => b.addEventListener("click", () => setRoomView(b.dataset.roomview)));
  $("#wallPick").addEventListener("change", (e) => room.setWall(e.target.value));
  setRoomView("top");
  setPanel(localStorage.getItem("room.panel") !== "closed", false);
  $("#rmPanelToggle").addEventListener("click", () => setPanel($("#roomLayout").classList.contains("rm-collapsed")));
  on("tab", (name) => { if (name === "raum") room.resize(); });
  // Aus dem Tab Geräte: „Im Raum zeigen“ wählt das Gerät hier aus
  on("room-select", (id) => {
    selected = id;
    room.selected = id;
    setPanel(true);
    renderInspector();
    requestAnimationFrame(() => room.resize());
  });
  on("state", () => {
    $("#assignTarget").innerHTML = targetOptions($("#assignTarget").value || "*");
    renderWallPick();
    renderInspector();
  });
  on("live", renderAssignments);
  $("#assignBtn").addEventListener("click", () => {
    const effect = $("#assignEffect").value;
    if (effect) action("effect.assign", { target: $("#assignTarget").value, effect });
  });
  $("#assignList").addEventListener("click", (e) => {
    const b = e.target.closest("[data-unassign]");
    if (b) action("effect.unassign", { target: b.dataset.unassign });
  });
  $("#geoSave").addEventListener("click", saveGeometry);
  $("#geoDiscard").addEventListener("click", () => { room.clearPending(); renderInspector(); updatePendingButtons(); });
  on("effects-changed", loadEffectOptions);
  loadEffectOptions();
}

const TOUCH = window.matchMedia("(pointer: coarse)").matches;
const ROOM_HINTS = TOUCH ? {
  top: "Gerät antippen und ziehen = verschieben (Raster 5 cm), drehen mit den Dreh-Knöpfen bei „Position“. Geräte an einer Wand rutschen an ihr entlang.",
  wall: "Wand von innen gesehen. Gerät ziehen = verschieben, Winkel mit den Dreh-Knöpfen bei „Position“. Der Ring markiert Pixel 1.",
  "3d": "",
} : {
  top: "Gerät anklicken und ziehen = verschieben (Raster 5 cm, Shift = fein), Mausrad = drehen. Geräte an einer Wand rutschen an ihr entlang.",
  wall: "Wand von innen gesehen. Gerät ziehen = verschieben (Raster 5 cm, Shift = fein), Mausrad = Winkel. Der Ring markiert Pixel 1.",
  "3d": "",
};

function wallNames() { return store.state ? store.state.settings.room.wall_names : ["Wand 1", "Wand 2", "Wand 3", "Wand 4"]; }

function renderWallPick() {
  const names = wallNames();
  const html = WALLS.map((w, i) => `<option value="${w}" ${w === room.wall ? "selected" : ""}>${esc(names[i])}</option>`).join("");
  if ($("#wallPick").innerHTML !== html) $("#wallPick").innerHTML = html;
}

function setRoomView(mode) {
  if (mode === "wall") {   // Wand des gewählten Geräts zeigen, falls es an einer hängt
    const d = store.state && store.state.devices.find((x) => x.id === selected);
    const w = d && room.wallOf(d);
    if (w) room.setWall(w);
    renderWallPick();
  }
  room.setMode(mode);
  $$("[data-roomview]").forEach((x) => x.classList.toggle("active", x.dataset.roomview === mode));
  $("#wallPick").hidden = mode !== "wall";
  $("#roomHint").textContent = ROOM_HINTS[mode] || "";
}

async function loadEffectOptions() {
  try {
    const r = await api("GET", "/api/effects");
    const sel = $("#assignEffect");
    const prev = sel.value;
    sel.innerHTML = effectOptions(r.effects, r.folders, prev);
    if (prev) sel.value = prev;
  } catch (e) { toast(e.message, true); }
}

function renderAssignments(l) {
  const eng = (l && l.engine) || {};
  const assign = (eng.runtime || {}).assignments || {};
  const names = eng.assignment_names || {};
  const entries = Object.keys(assign).sort((a, b) => (a === "*" ? -1 : b === "*" ? 1 : a.localeCompare(b)));
  const html = entries.length ? entries.map((t) => `<div class="assign-row"><span>${esc(targetLabel(t))}</span>
      <b>${esc(names[t] || "?")}</b>${assign[t].inline ? ' <span class="badge" title="nicht gespeicherter Stand aus dem Editor">ungespeichert</span>' : ""}
      <button class="btn small icon" data-unassign="${esc(t)}" title="Zuweisung entfernen" aria-label="Zuweisung ${esc(targetLabel(t))} entfernen">${icon("x")}</button></div>`).join("")
    : `<p class="muted small">Nichts zugewiesen: alles schwarz.</p>`;
  if ($("#assignList").innerHTML !== html) $("#assignList").innerHTML = html;
}

// Werkzeug-Leiste rechts ein-/ausblenden: ohne sie bekommt der Raum die ganze Breite
function setPanel(open, remember = true) {
  const lay = $("#roomLayout");
  if (lay.classList.contains("rm-collapsed") === !open) return;
  lay.classList.toggle("rm-collapsed", !open);
  $("#rmPanelToggle").setAttribute("aria-expanded", String(open));
  $("#rmPanelToggle").classList.toggle("active", open);
  if (remember) { try { localStorage.setItem("room.panel", open ? "open" : "closed"); } catch { /* egal */ } }
  requestAnimationFrame(() => room && room.resize());
}

function updatePendingButtons() {
  const n = Object.keys(room.pendingChanges()).length;
  $("#geoDirty").hidden = !n;
  $("#geoSave").disabled = !n;
  $("#geoDiscard").disabled = !n;
  $("#geoSave").textContent = n ? `Positionen speichern (${n})` : "Positionen speichern";
}

const SHAPES = [["line", "Linie (Röhre)"], ["point", "Punkt (Fackel)"], ["matrix", "Fläche (Vorhang)"], ["cylinder", "Zylinder (Pflanzentopf)"]];
const SHAPE_FIELDS = {
  line: [["length_m", "Länge (m)", 0.01]],
  matrix: [["width", "Breite (Pixel)", 1], ["height", "Höhe (Pixel)", 1], ["spacing_m", "Pixelabstand (m)", 0.01]],
  cylinder: [["radius_m", "Radius (m)", 0.01], ["height_m", "Höhe (m)", 0.01], ["turns", "Windungen", 0.5]],
  point: [],
};

const SURFACE_LABELS = { free: "Frei (Zahlen)", ceiling: "Decke", floor: "Boden" };
// Drehen ohne Mausrad (Touch): gegen bzw. mit dem Uhrzeigersinn
const TURN_BUTTONS = `<button class="btn small" data-turn="15" title="15° gegen den Uhrzeigersinn">${icon("rotate-ccw")}15°</button>
  <button class="btn small" data-turn="-15" title="15° im Uhrzeigersinn">${icon("rotate-cw")}15°</button>`;

function renderInspector() {
  const box = $("#inspector");
  const d = store.state && store.state.devices.find((x) => x.id === selected);
  if (!d) {
    box.innerHTML = `<p class="muted small">Gerät in der Ansicht anklicken, um es zu positionieren.</p>`;
    updatePendingButtons();
    return;
  }
  const g = room.geometry(d);
  const o = room.overrides[d.id] || {};
  const shapeVals = { ...d.geometry, ...(o.shape || {}) };
  const m = g.mount || { surface: "free" };
  const r = store.state.settings.room;
  const names = wallNames();
  const num = (name, label, value, step, attr = "data-geo") =>
    `<label>${esc(label)}<input type="number" step="${step}" ${attr}="${name}" value="${value ?? ""}"></label>`;
  const mnum = (name, label, value, step) => num(name, label, value, step, "data-mount");
  const surfaces = [["free", SURFACE_LABELS.free], ["ceiling", SURFACE_LABELS.ceiling], ["floor", SURFACE_LABELS.floor],
    ...WALLS.map((w, i) => [w, `Wand: ${names[i]}`])];
  let fields;
  if (WALLS.includes(m.surface)) {
    const L = wallFrame(m.surface, r).length;
    fields = `${mnum("along_m", `Ab linkem Ende (m, Wand ${L.toFixed(1)} m)`, m.along_m, 0.05)}
      ${mnum("height_m", "Höhe Mitte (m)", m.height_m, 0.05)}
      ${mnum("angle", "Winkel (°)", m.angle, 5)}
      <div class="row wrap full"><button class="btn small" data-angle="0">waagerecht</button>
        <button class="btn small" data-angle="90">senkrecht</button>${TURN_BUTTONS}</div>
      <label class="check"><input type="checkbox" data-mount="flip" ${m.flip ? "checked" : ""}> Pixel 1 am anderen Ende</label>
      ${mnum("offset_m", "Abstand zur Wand (m)", m.offset_m, 0.01)}`;
  } else if (m.surface === "ceiling" || m.surface === "floor") {
    fields = `${num("x", "x (m)", g.position[0], 0.05)}${num("y", "y (m)", g.position[1], 0.05)}
      ${num("rz", "Drehung (°)", g.rotation[2], 5)}
      ${mnum("offset_m", m.surface === "ceiling" ? "Abstand zur Decke (m)" : "Abstand zum Boden (m)", m.offset_m, 0.01)}
      <div class="row wrap full">${TURN_BUTTONS}</div>`;
  } else {
    fields = `${num("x", "x (m)", g.position[0], 0.05)}${num("y", "y (m)", g.position[1], 0.05)}${num("z", "Höhe z (m)", g.position[2], 0.05)}
      ${num("rz", "Drehung (°)", g.rotation[2], 5)}${num("ry", "Neigung (°)", g.rotation[1], 5)}${num("rx", "Rollen (°)", g.rotation[0], 5)}
      <div class="row wrap full">${TURN_BUTTONS}</div>`;
  }
  box.innerHTML = `
    <div class="row wrap"><b>${esc(d.id)}</b><span class="muted small">${esc(d.name || "")}</span>
      <button class="btn small" id="inspIdentify">Blinken</button></div>
    <div class="grid-form compact">
      <label class="full">Montage<select id="inspSurface">${surfaces.map(([v, l]) =>
        `<option value="${v}" ${v === m.surface ? "selected" : ""}>${esc(l)}</option>`).join("")}</select></label>
      ${fields}
      <label>Form<select data-geo="shape">${SHAPES.map(([v, l]) => `<option value="${v}" ${v === shapeVals.shape ? "selected" : ""}>${l}</option>`).join("")}</select></label>
      ${(SHAPE_FIELDS[shapeVals.shape] || []).map(([k, l, s]) => num(k, l, shapeVals[k], s)).join("")}
      ${shapeVals.shape === "matrix" ? `<label class="check"><input type="checkbox" data-geo="serpentine" ${shapeVals.serpentine ? "checked" : ""}> Zickzack verkabelt</label>` : ""}
    </div>`;
  $("#inspIdentify").addEventListener("click", () => action("device.identify", { device: d.id, seconds: 5 }));
  $("#inspSurface").addEventListener("change", (e) => setSurface(d, e.target.value));
  box.querySelectorAll("[data-geo]").forEach((el) => el.addEventListener("change", () => onGeoInput(d, el)));
  box.querySelectorAll("[data-mount]").forEach((el) => el.addEventListener("change", () => {
    const k = el.dataset.mount;
    const v = el.type === "checkbox" ? el.checked : parseFloat(el.value);
    if (el.type !== "checkbox" && Number.isNaN(v)) return;
    room.setMount(d, { [k]: v });
    updatePendingButtons();
  }));
  box.querySelectorAll("[data-turn]").forEach((b) => b.addEventListener("click", () => {
    room.turn(d, +b.dataset.turn);
    renderInspector();
  }));
  box.querySelectorAll("[data-angle]").forEach((b) => b.addEventListener("click", () => {
    room.setMount(d, { angle: +b.dataset.angle });
    fitOnWall(d);
    renderInspector();
  }));
  updatePendingButtons();
}

// Montage wechseln: Das Gerät bleibt möglichst da, wo es gerade ist
function setSurface(d, surface) {
  const g = room.geometry(d);
  const r = store.state.settings.room;
  const prev = g.mount || {};
  if (surface === "free") {
    room.setOverride(d.id, { mount: null, position: g.position, rotation: g.rotation });
  } else if (surface === "ceiling" || surface === "floor") {
    room.setOverride(d.id, { position: g.position, rotation: [0, 0, WALLS.includes(prev.surface) ? 0 : g.rotation[2]] });
    room.setMount(d, { surface, offset_m: 0.03 });
  } else {
    const [a, z] = onWall(surface, r, g.position);
    const L = wallFrame(surface, r).length;
    const snap = (v) => +(Math.round(v / 0.05) * 0.05).toFixed(2);
    room.setMount(d, { surface, along_m: Math.max(0, Math.min(L, snap(a))),
      height_m: z > 0.05 && z < r.height_m ? snap(z) : Math.min(1.5, snap(r.height_m / 2)),
      angle: WALLS.includes(prev.surface) ? prev.angle : 0, offset_m: 0.03 });
    fitOnWall(d);
  }
  if (room.mode === "wall" && WALLS.includes(surface)) { room.setWall(surface); renderWallPick(); }
  renderInspector();
}

// Gerät ganz auf die Wand rücken, falls es über eine Ecke, den Boden oder die Decke hinausragt
function fitOnWall(d) {
  const m = room.geometry(d).mount;
  if (!m || !WALLS.includes(m.surface)) return;
  const r = store.state.settings.room;
  const L = wallFrame(m.surface, r).length;
  const pts = room.world(d).map((p) => onWall(m.surface, r, p));
  if (!pts.length) return;
  const shift = (lo, hi, max) => (hi - lo > max ? 0 : lo < 0 ? -lo : hi > max ? max - hi : 0);
  const as = pts.map((p) => p[0]), zs = pts.map((p) => p[1]);
  const da = shift(Math.min(...as), Math.max(...as), L);
  const dz = shift(Math.min(...zs), Math.max(...zs), r.height_m);
  const r2 = (v) => +(Math.round(v * 100) / 100).toFixed(2);
  if (da || dz) room.setMount(d, { along_m: r2(m.along_m + da), height_m: r2(m.height_m + dz) });
}

async function onGeoInput(d, el) {
  const k = el.dataset.geo;
  const g = room.geometry(d);
  const v = el.type === "checkbox" ? el.checked : el.tagName === "SELECT" ? el.value : parseFloat(el.value);
  if (["x", "y", "z"].includes(k)) {
    const pos = [...g.position]; pos["xyz".indexOf(k)] = v || 0;
    room.setOverride(d.id, { position: pos });
  } else if (["rx", "ry", "rz"].includes(k)) {
    const rot = [...g.rotation]; rot["xyz".indexOf(k[1])] = v || 0;
    room.setOverride(d.id, { rotation: rot });
  } else {
    const shape = { ...((room.overrides[d.id] || {}).shape || {}), [k]: Number.isNaN(v) ? null : v };
    try {
      const layout = await api("POST", `/api/layout/${encodeURIComponent(d.id)}`, shape);
      room.setOverride(d.id, { shape, local: layout.local });
    } catch (e) { toast(e.message, true); }
    if (k === "shape") renderInspector();
  }
  updatePendingButtons();
}

async function saveGeometry() {
  const changes = room.pendingChanges();
  try {
    await api("PUT", "/api/geometry", changes);
    room.clearPending();
    toast("Positionen gespeichert");
  } catch (e) { toast(e.message, true); }
}

// ---------- Start ----------

// PIN gesetzt und Sitzung abgelaufen: Seite neu laden, der Server zeigt dann die PIN-Abfrage
on("pin-required", () => location.reload());
initDialog();
initImport();
initGroups();
initSegments();
initHeader();
initRoom();
initDevices();
initDevTools();
initSettings();
initColorPicker();
initAudio();
initCalibrate();
initPlaylists();
initMidi();
initSetup();
$$("[data-tab]").forEach((b) => b.addEventListener("click", () => showTab(b.dataset.tab)));
window.addEventListener("hashchange", () => showTab(location.hash.slice(1)));
on("show-tab", showTab);
connect();
initEffects().catch((e) => toast("Effekte nicht geladen: " + e.message, true));
showTab(location.hash.slice(1) || "raum");
keepAwake();
initNews();
initHelp(() => ($("[data-tab].active") || {}).dataset?.tab || location.hash.slice(1));
initUpdate();
initHandy();
initWledConfig();
showVersion();
initWishes();
initMessages();
