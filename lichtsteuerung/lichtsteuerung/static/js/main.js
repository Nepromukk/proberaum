// Einstieg: Tabs, Kopfzeile, Tab „Raum" (Ansicht, Positionen, Zuweisungen).

import { $, $$, action, api, connect, emit, esc, initDialog, on, store, targetLabel, targetOptions, toast } from "./core.js";
import { initAudio } from "./audio.js";
import { initDevices } from "./devices.js";
import { initEffects } from "./effects.js";
import { RoomView } from "./room.js";
import { initScenes } from "./scenes.js";
import { initSetup } from "./setup.js";
import { initSettings } from "./settings.js";

// ---------- Tabs ----------

function showTab(name) {
  const tabs = $$("[data-tab]").map((b) => b.dataset.tab);
  if (!tabs.includes(name)) name = tabs[0];
  for (const t of tabs) $(`#tab-${t}`).hidden = t !== name;
  $$("[data-tab]").forEach((b) => b.classList.toggle("active", b.dataset.tab === name));
  if (location.hash !== "#" + name) history.replaceState(null, "", "#" + name);
  emit("tab", name);
}

// ---------- Kopfzeile ----------

function initHeader() {
  on("connection", (ok) => { $("#conn").className = ok ? "dot on" : "dot"; });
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
  $("#output").addEventListener("change", (e) => action("output.set", { on: e.target.checked }));
  $("#blackout").addEventListener("click", () => action("blackout.toggle"));
  on("live", (l) => {
    const eng = (l && l.engine) || {};
    const rt = eng.runtime || {};
    $("#fps").textContent = eng.fps !== undefined ? `${Math.round(eng.fps)} / ${eng.fps_target} fps` : "– fps";
    if (!dragging && rt.master !== undefined) {
      master.value = rt.master;
      $("#masterVal").textContent = Math.round(rt.master * 100) + " %";
    }
    if (rt.output !== undefined) $("#output").checked = rt.output;
    $("#blackout").classList.toggle("active", !!rt.blackout);
  });
}

// ---------- Raum ----------

let room = null;
let selected = null;

function initRoom() {
  room = new RoomView($("#roomCanvas"), {
    mode: "top", source: "live", editable: true,
    onSelect: (id) => { selected = id; renderInspector(); },
    onChange: () => { renderInspector(); updatePendingButtons(); },
  });
  $$("[data-roomview]").forEach((b) => b.addEventListener("click", () => {
    room.setMode(b.dataset.roomview);
    $$("[data-roomview]").forEach((x) => x.classList.toggle("active", x === b));
    $("#roomHint").textContent = b.dataset.roomview === "top"
      ? "Gerät anklicken und ziehen = verschieben (Raster 5 cm, Shift = fein), Mausrad = drehen"
      : "";
  }));
  on("tab", (name) => { if (name === "raum") room.resize(); });
  on("state", () => {
    $("#assignTarget").innerHTML = targetOptions($("#assignTarget").value || "*");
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

async function loadEffectOptions() {
  try {
    const r = await api("GET", "/api/effects");
    const sel = $("#assignEffect");
    const prev = sel.value;
    sel.innerHTML = r.effects.map((x) => `<option value="${esc(x.id)}">${esc(x.name)}${x.audio ? " ♪" : ""}</option>`).join("");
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
      <button class="btn small" data-unassign="${esc(t)}" title="Zuweisung entfernen">✕</button></div>`).join("")
    : `<p class="muted small">Nichts zugewiesen: alles schwarz.</p>`;
  if ($("#assignList").innerHTML !== html) $("#assignList").innerHTML = html;
}

function updatePendingButtons() {
  const n = Object.keys(room.pendingChanges()).length;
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

function renderInspector() {
  const box = $("#inspector");
  const d = store.state && store.state.devices.find((x) => x.id === selected);
  if (!d) {
    box.innerHTML = `<p class="muted small">Gerät in der Draufsicht anklicken, um es zu positionieren.</p>`;
    updatePendingButtons();
    return;
  }
  const g = room.geometry(d);
  const o = room.overrides[d.id] || {};
  const shapeVals = { ...d.geometry, ...(o.shape || {}) };
  const num = (name, label, value, step) =>
    `<label>${esc(label)}<input type="number" step="${step}" data-geo="${name}" value="${value ?? ""}"></label>`;
  box.innerHTML = `
    <div class="row wrap"><b>${esc(d.id)}</b><span class="muted small">${esc(d.name || "")}</span>
      <button class="btn small" id="inspIdentify">Blinken</button></div>
    <div class="grid-form compact">
      ${num("x", "x (m)", g.position[0], 0.05)}${num("y", "y (m)", g.position[1], 0.05)}${num("z", "Höhe z (m)", g.position[2], 0.05)}
      ${num("rz", "Drehung (°)", g.rotation[2], 5)}${num("ry", "Neigung (°)", g.rotation[1], 5)}${num("rx", "Rollen (°)", g.rotation[0], 5)}
      <label>Form<select data-geo="shape">${SHAPES.map(([v, l]) => `<option value="${v}" ${v === shapeVals.shape ? "selected" : ""}>${l}</option>`).join("")}</select></label>
      ${(SHAPE_FIELDS[shapeVals.shape] || []).map(([k, l, s]) => num(k, l, shapeVals[k], s)).join("")}
      ${shapeVals.shape === "matrix" ? `<label class="check"><input type="checkbox" data-geo="serpentine" ${shapeVals.serpentine ? "checked" : ""}> Zickzack verkabelt</label>` : ""}
    </div>`;
  $("#inspIdentify").addEventListener("click", () => action("device.identify", { device: d.id, seconds: 5 }));
  box.querySelectorAll("[data-geo]").forEach((el) => el.addEventListener("change", () => onGeoInput(d, el)));
  updatePendingButtons();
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

initDialog();
initHeader();
initRoom();
initDevices();
initSettings();
initAudio();
initScenes();
initSetup();
$$("[data-tab]").forEach((b) => b.addEventListener("click", () => showTab(b.dataset.tab)));
window.addEventListener("hashchange", () => showTab(location.hash.slice(1)));
connect();
initEffects().catch((e) => toast("Effekte nicht geladen: " + e.message, true));
showTab(location.hash.slice(1) || "raum");
