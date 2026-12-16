// Volle WLED-Konfiguration eines Geräts im Reiter „WLED“ des Geräte-Inspektors: erklärte Felder, Rohdaten,
// Sichern/Wiederherstellen, Übertragen. Geschrieben wird nur mit „Schreiben“; geänderte Felder sind bernsteinfarben markiert.

import { $, api, esc, on, openForm, store, toast } from "./core.js";

let cur = null;        // Antwort von GET /api/devices/<id>/wled
let edits = {};        // Pfad → neuer Wert (aus den Feldern)
let rawText = "";      // Rohdaten, wie sie geladen wurden

const enc = encodeURIComponent;

export function initWledConfig() {
  on("gx-wled", openConfig);
  const form = $("#wledForm");
  form.addEventListener("input", onInput);
  form.addEventListener("change", onInput);
  // Enter in einem Feld soll nichts auslösen (sonst „klickt“ der Browser den ersten Knopf)
  form.addEventListener("submit", (e) => e.preventDefault());
  $("#wledWrite").addEventListener("click", (e) => { e.preventDefault(); write(); });
  $("#wledBackup").addEventListener("click", (e) => { e.preventDefault(); backup(); });
  $("#wledRestore").addEventListener("click", (e) => { e.preventDefault(); $("#wledRestoreFile").click(); });
  $("#wledRestoreFile").addEventListener("change", restore);
  $("#wledCopy").addEventListener("click", (e) => { e.preventDefault(); copyTo(); });
  $("#wledReload").addEventListener("click", (e) => { e.preventDefault(); if (cur) openConfig(cur.device); });
}

let loading = null;   // Gerät, das gerade gelesen wird

async function openConfig(devId) {
  loading = devId;
  cur = null;
  edits = {};
  $("#wledMeta").textContent = "";
  $("#wledFields").innerHTML = `<p class="muted small">Lese die Konfiguration von ${esc(devId)} …</p>`;
  $("#wledRaw").value = rawText = "";
  $("#wledRawBox").classList.remove("changed");
  setEnabled(false);
  let r;
  try { r = await api("GET", `/api/devices/${enc(devId)}/wled`); }
  catch (e) {
    if (loading !== devId) return;
    $("#wledFields").innerHTML = `<p class="bad small">${esc(e.message)}</p>`;
    $("#wledReload").disabled = false;
    cur = { device: devId, fields: [], cfg: {} };
    return;
  }
  if (loading !== devId) return;   // inzwischen anderes Gerät gewählt
  cur = r;
  rawText = JSON.stringify(cur.cfg, null, 2);
  $("#wledMeta").textContent = `vom Gerät gelesen · WLED ${cur.wled_version || "?"}${cur.arch ? ` · ${cur.arch}` : ""}`;
  renderFields();
  $("#wledRaw").value = rawText;
  setEnabled(true);
  updateCount();
}

function setEnabled(on_) {
  for (const id of ["wledBackup", "wledRestore", "wledCopy", "wledReload", "wledRaw"]) $(`#${id}`).disabled = !on_;
  if (!on_) $("#wledWrite").disabled = true;
}

function control(f) {
  const p = esc(f.path);
  if (f.type === "bool") return `<input type="checkbox" data-path="${p}" ${f.value ? "checked" : ""}>`;
  if (f.type === "select") {
    return `<select data-path="${p}">${f.options.map(([v, l]) =>
      `<option value="${esc(v)}" ${String(v) === String(f.value) ? "selected" : ""}>${esc(l)}</option>`).join("")}</select>`;
  }
  if (f.type === "text") return `<input type="text" data-path="${p}" value="${esc(f.value ?? "")}">`;
  const step = f.step ?? (f.type === "float" ? 0.1 : 1);
  return `<input type="number" data-path="${p}" value="${esc(f.value)}" step="${step}"`
    + `${f.min !== undefined ? ` min="${f.min}"` : ""}${f.max !== undefined ? ` max="${f.max}"` : ""}>`;
}

function renderFields() {
  const groups = new Map();
  for (const f of cur.fields) {
    if (!groups.has(f.group)) groups.set(f.group, []);
    groups.get(f.group).push(f);
  }
  $("#wledFields").innerHTML = [...groups].map(([g, fs]) => `
    <fieldset class="wled-group"><legend>${esc(g)}</legend>
      ${fs.map((f) => `<label class="wled-field ${f.type === "bool" ? "check" : ""}" data-field="${esc(f.path)}">
        ${f.type === "bool" ? control(f) : ""}<span>${esc(f.label)}</span>${f.type === "bool" ? "" : control(f)}
        ${f.hint ? `<span class="hint">${esc(f.hint)}</span>` : ""}</label>`).join("")}
    </fieldset>`).join("") || `<p class="muted small">Keine bekannten Felder gefunden, siehe Rohdaten.</p>`;
}

function valueOf(el, f) {
  if (f.type === "bool") return el.checked;
  if (f.type === "text") return el.value;
  if (f.type === "select") return Number(el.value);
  const n = Number(el.value);
  return f.type === "int" ? Math.round(n) : n;
}

function onInput(e) {
  const el = e.target.closest("[data-path]");
  if (el) {
    const f = cur.fields.find((x) => x.path === el.dataset.path);
    const v = valueOf(el, f);
    if (v === f.value || (typeof v === "number" && Number.isNaN(v))) delete edits[f.path];
    else edits[f.path] = v;
    el.closest("[data-field]").classList.toggle("changed", f.path in edits);
  }
  if (e.target.id === "wledRaw") $("#wledRawBox").classList.toggle("changed", e.target.value !== rawText);
  updateCount();
}

function updateCount() {
  const n = cur && cur.cfg ? Object.keys(edits).length + ($("#wledRaw").value !== rawText ? 1 : 0) : 0;
  const btn = $("#wledWrite");
  btn.disabled = n === 0;
  btn.textContent = n ? `Schreiben (${n})` : "Schreiben";
}

/** Nach einem Neustart: Felder leeren, „Neu laden“ bleibt (WLED ist nach ein paar Sekunden wieder da). */
function rebooting(devId) {
  edits = {};
  $("#wledFields").innerHTML = `<p class="muted small">${esc(devId)} startet neu. In ein paar Sekunden „Neu laden“.</p>`;
  $("#wledRaw").value = rawText = "";
  setEnabled(false);
  $("#wledReload").disabled = false;
}

// ---------- Patch bauen ----------

const parts = (path) => path.split(".").map((p) => (/^\d+$/.test(p) ? Number(p) : p));

function getPath(obj, path) {
  let o = obj;
  for (const p of parts(path)) { if (o == null) return undefined; o = o[p]; }
  return o;
}

function nest(ps, value) {
  return ps.reduceRight((acc, p) => ({ [p]: acc }), value);
}

function isObj(x) { return x && typeof x === "object" && !Array.isArray(x); }

function merge(a, b) {
  const out = { ...a };
  for (const [k, v] of Object.entries(b)) out[k] = isObj(v) && isObj(out[k]) ? merge(out[k], v) : v;
  return out;
}

function diff(a, b) {
  if (!isObj(a) || !isObj(b)) return b;
  const out = {};
  for (const [k, v] of Object.entries(b)) {
    if (!(k in a)) out[k] = v;
    else if (JSON.stringify(a[k]) !== JSON.stringify(v)) out[k] = diff(a[k], v);
  }
  return out;
}

/** Patch aus den Feldern: Listen (z. B. hw.led.ins) gehen immer ganz an WLED, mit dem einen Wert ersetzt. */
function fieldPatch(cfg) {
  let patch = {};
  const lists = new Map();   // Pfad der Liste → Kopie
  for (const [path, v] of Object.entries(edits)) {
    const ps = parts(path);
    const i = ps.findIndex((p) => typeof p === "number");
    if (i < 0) { patch = merge(patch, nest(ps, v)); continue; }
    const head = ps.slice(0, i).join(".");
    if (!lists.has(head)) lists.set(head, structuredClone(getPath(cfg, head)));
    let o = lists.get(head);
    const rest = ps.slice(i);
    for (const p of rest.slice(0, -1)) o = o[p];
    o[rest[rest.length - 1]] = v;
  }
  for (const [head, lst] of lists) patch = merge(patch, nest(parts(head), lst));
  return patch;
}

function buildPatch() {
  let patch = fieldPatch(cur.cfg);
  const raw = $("#wledRaw").value;
  if (raw !== rawText) {
    let parsed;
    try { parsed = JSON.parse(raw); } catch (e) { throw new Error(`Rohdaten sind kein gültiges JSON: ${e.message}`); }
    if (!isObj(parsed)) throw new Error("Rohdaten müssen ein Objekt sein");
    patch = merge(diff(cur.cfg, parsed), patch);
  }
  return patch;
}

const REBOOT = ["hw", "wifi", "nw", "ap", "eth", "id.mdns"];
function needsReboot(patch, prefix = "") {
  return Object.entries(patch).some(([k, v]) => {
    const p = prefix + k;
    return REBOOT.some((r) => p === r || p.startsWith(r + ".")) || (isObj(v) && needsReboot(v, p + "."));
  });
}

async function write() {
  let patch;
  try { patch = buildPatch(); } catch (e) { toast(e.message, true); return; }
  if (!Object.keys(patch).length) return toast("Keine Änderungen");
  const touchesNet = ["nw", "ap", "eth"].some((k) => k in patch);
  if (touchesNet && !confirm("Du änderst Netzwerk-Einstellungen. Ein Fehler kann das Gerät aus dem WLAN aussperren. Trotzdem schreiben?")) return;
  const reboot = $("#wledReboot").checked ? true : (needsReboot(patch) ? null : false);
  try {
    const r = await api("PUT", `/api/devices/${enc(cur.device)}/wled`, { patch, reboot });
    toast(`${cur.device}: geschrieben${r.rebooted ? ", startet neu" : ""}`);
    if (r.rebooted) { rebooting(cur.device); return; }
    await openConfig(cur.device);
  } catch (e) { toast(e.message, true); }
}

// ---------- Sichern, Wiederherstellen, Übertragen ----------

async function backup() {
  try {
    const data = await api("GET", `/api/devices/${enc(cur.device)}/wled/backup`);
    const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `wled-${cur.device}-${data.saved.slice(0, 10)}.json`;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 2000);
    toast("Sicherung gespeichert (Konfiguration und Presets)");
  } catch (e) { toast(e.message, true); }
}

async function restore(e) {
  const file = e.target.files[0];
  e.target.value = "";
  if (!file) return;
  let data;
  try { data = JSON.parse(await file.text()); } catch { return toast("Datei ist keine WLED-Sicherung", true); }
  if (data.device && data.device !== cur.device
      && !confirm(`Die Sicherung stammt von ${data.device}. Trotzdem auf ${cur.device} schreiben? (Netzwerk bleibt unverändert)`)) return;
  if (!confirm(`Konfiguration von ${file.name} auf ${cur.device} schreiben? Das Gerät startet danach neu. WLAN/Netzwerk bleiben unverändert.`)) return;
  try {
    await api("POST", `/api/devices/${enc(cur.device)}/wled/restore`, { backup: data, reboot: true });
    toast(`${cur.device}: wiederhergestellt, startet neu`);
    rebooting(cur.device);
  } catch (err) { toast(err.message, true); }
}

function copyTo() {
  const others = store.state.devices.filter((d) => !d.controller && d.id !== cur.device);
  if (!others.length) return toast("Keine anderen Geräte", true);
  const fields = [
    { type: "info", value: `Überträgt die gewählten Teile der aktuellen WLED-Konfiguration von ${cur.device} (so wie sie gerade auf dem Gerät gespeichert ist). Pins, LED-Zahl, Name und Netzwerk bleiben bei jedem Gerät, wie sie sind.` },
    ...Object.entries(cur.copy_parts).map(([k, label]) => ({ name: `p:${k}`, type: "checkbox", label, value: k === "realtime" })),
    { type: "info", value: "Auf diese Geräte:" },
    ...others.map((d) => ({ name: `d:${d.id}`, type: "checkbox", label: `${d.id}${d.name ? ` · ${d.name}` : ""}`, value: false })),
  ];
  const src = cur.device;
  openForm(`Von ${src} übertragen`, fields, async (v) => {
    const parts_ = Object.keys(v).filter((k) => k.startsWith("p:") && v[k]).map((k) => k.slice(2));
    const targets = Object.keys(v).filter((k) => k.startsWith("d:") && v[k]).map((k) => k.slice(2));
    if (!parts_.length || !targets.length) throw new Error("Mindestens einen Teil und ein Gerät wählen");
    const r = await api("POST", `/api/devices/${enc(src)}/wled/copy`, { targets, parts: parts_ });
    if (r.errors.length) throw new Error(r.errors.join(" · "));
    toast(`Übertragen auf ${r.done.length} Gerät(e)`);
  }, { okLabel: "Übertragen" });
}
