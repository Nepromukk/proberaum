// Segmente: die LEDs eines Geräts in Teile aufteilen, die wie eigene Geräte funktionieren.
// Steht im Reiter „Segmente“ des Geräte-Inspektors. Anzeige ab LED 1 (wie in WLED-Oberflächen üblich), gespeichert wird ab 0.
// Gespeichert wird mit „Speichern“, weil die Bereiche erst zusammen passen müssen.

import { $, api, emit, esc, icon, loadState, store, toast } from "./core.js";

const COLORS = ["var(--accent)", "var(--info)", "var(--ok)", "var(--warn)", "#c08cff", "#5fd4d4", "#ff8fb0", "#d8d070"];

let ctrl = null;    // Gerät, das aufgeteilt wird
let rows = [];      // [{id|null, name, from, to}] – from/to ab 1, inklusive
let wasSplit = false;
let dirty = false;

function usedIn(id) {
  return (store.state.scenes || []).filter((s) => s.entries.some((e) => e.target === id)).map((s) => s.name);
}

export function openSegments(ctrlId) {
  if (dirty && ctrl) {
    if (ctrl.id === ctrlId) return;   // gleiches Gerät: Entwurf behalten
    if (!confirm(`Die Segmente von ${ctrl.id} sind noch nicht gespeichert. Verwerfen?`)) {
      emit("gx-select", { sel: `dev:${ctrl.id}`, tab: "segmente" });
      return;
    }
  }
  ctrl = store.state.devices.find((d) => d.id === ctrlId);
  if (!ctrl) return;
  const segs = store.state.devices.filter((d) => d.controller === ctrlId).sort((a, b) => a.start - b.start);
  rows = segs.map((d) => ({ id: d.id, name: d.name, from: d.start + 1, to: d.start + d.pixel_count }));
  wasSplit = rows.length > 0;
  $("#segTotal").textContent = `${ctrl.pixel_count} LEDs`;
  $("#segError").textContent = "";
  setDirty(false);
  render();
}

function setDirty(on) {
  dirty = on;
  $("#segDirty").hidden = !on;
  $("#segOk").disabled = !on;
  $("#segReset").disabled = !on;
}

/** Fehler der aktuellen Eingabe, leer = in Ordnung. */
function problems() {
  const n = ctrl.pixel_count;
  for (const [i, r] of rows.entries()) {
    if (!Number.isInteger(r.from) || !Number.isInteger(r.to)) return `Segment ${i + 1}: von und bis als ganze Zahl angeben`;
    if (r.from < 1 || r.to > n) return `Segment ${i + 1}: nur LED 1 bis ${n}`;
    if (r.to < r.from) return `Segment ${i + 1}: „bis“ liegt vor „von“`;
  }
  const sorted = rows.map((r, i) => ({ ...r, i })).sort((a, b) => a.from - b.from);
  for (let k = 1; k < sorted.length; k++) {
    if (sorted[k].from <= sorted[k - 1].to) {
      return `Segment ${sorted[k - 1].i + 1} und ${sorted[k].i + 1} überschneiden sich (LED ${sorted[k].from}–${Math.min(sorted[k].to, sorted[k - 1].to)})`;
    }
  }
  return "";
}

function renderBar() {
  const n = ctrl.pixel_count;
  const bad = problems();
  $("#segBar").innerHTML = rows.map((r, i) => {
    if (!(r.to >= r.from)) return "";
    const left = ((Math.max(1, r.from) - 1) / n) * 100;
    const width = ((Math.min(n, r.to) - Math.max(1, r.from) + 1) / n) * 100;
    return `<span style="left:${left}%;width:${Math.max(0, width)}%;background:${COLORS[i % COLORS.length]}">${i + 1}</span>`;
  }).join("");
  const covered = rows.reduce((s, r) => s + Math.max(0, Math.min(n, r.to) - Math.max(1, r.from) + 1), 0);
  $("#segFree").textContent = bad ? "" : rows.length ? (covered >= n ? "alle LEDs verteilt" : `${n - covered} LEDs ohne Segment bleiben dunkel`) : "";
  $("#segError").textContent = bad;
}

function render() {
  $("#segList").innerHTML = rows.length ? rows.map((r, i) => {
    const used = r.id ? usedIn(r.id) : [];
    return `<div class="seg-row" data-i="${i}">
      <span class="seg-swatch" style="background:${COLORS[i % COLORS.length]}" aria-hidden="true">${i + 1}</span>
      <label class="seg-name">Name <input data-f="name" value="${esc(r.name)}" maxlength="60" placeholder="z. B. Links"></label>
      <label>von LED <input data-f="from" type="number" inputmode="numeric" min="1" max="${ctrl.pixel_count}" value="${r.from}"></label>
      <label>bis LED <input data-f="to" type="number" inputmode="numeric" min="1" max="${ctrl.pixel_count}" value="${r.to}"></label>
      <button type="button" class="btn small icon danger" data-del="${i}" title="Segment entfernen" aria-label="Segment ${i + 1} entfernen">${icon("trash-2")}</button>
      <span class="muted small seg-meta">${r.id ? esc(r.id) : "neu"} · <span data-count>${Math.max(0, r.to - r.from + 1)}</span> LEDs${used.length ? ` · in ${used.map(esc).join(", ")}` : ""}</span>
    </div>`;
  }).join("") : `<p class="muted">Noch nicht aufgeteilt. „Segment hinzufügen“ legt das erste Teil an, danach „bis LED“ anpassen.</p>`;
  renderBar();
}

function addRow() {
  const n = ctrl.pixel_count;
  const from = rows.reduce((m, r) => Math.max(m, r.to || 0), 0) + 1;
  if (from > n) { $("#segError").textContent = "Alle LEDs sind schon verteilt. Erst ein Segment kürzen."; return; }
  rows.push({ id: null, name: "", from, to: n });
  setDirty(true);
  render();
  $(`.seg-row[data-i="${rows.length - 1}"] [data-f="to"]`)?.focus();
}

async function fromWled() {
  const btn = $("#segWled");
  btn.disabled = true;
  try {
    const r = await api("GET", `/api/devices/${encodeURIComponent(ctrl.id)}/wled-segments`);
    if (!r.segments.length) { toast("In WLED ist kein Segment eingestellt", true); return; }
    // Gleicher Anfang wie ein bestehendes Segment: dessen ID (und damit Lage, Gruppen, Effekte) behalten
    rows = r.segments.map((x) => {
      const same = rows.find((o) => o.id && o.from === x.start + 1);
      return { id: same ? same.id : null, name: x.name, from: x.start + 1, to: x.start + x.count };
    });
    setDirty(true);
    render();
    toast(`${rows.length} Segment${rows.length === 1 ? "" : "e"} aus WLED übernommen. Noch speichern.`);
  } catch (e) {
    $("#segError").textContent = e.message;
  } finally {
    btn.disabled = false;
  }
}

async function save(ev) {
  ev.preventDefault();
  const bad = problems();
  if (bad) { $("#segError").textContent = bad; return; }
  if (!rows.length && wasSplit && !confirm(`Aufteilung von ${ctrl.id} aufheben? Die Segmente werden gelöscht.`)) return;
  $("#segOk").disabled = true;
  try {
    const r = await api("PUT", `/api/devices/${encodeURIComponent(ctrl.id)}/segments`, {
      segments: rows.map((x) => ({ id: x.id || undefined, name: x.name.trim(), start: x.from - 1, count: x.to - x.from + 1 })),
    });
    setDirty(false);
    toast(r.warnings.length ? r.warnings.join(" · ")
      : rows.length ? `${ctrl.id}: ${rows.length} Segment${rows.length === 1 ? "" : "e"} gespeichert` : `${ctrl.id} nicht mehr aufgeteilt`,
      r.warnings.length > 0);
    await loadState();
    openSegments(ctrl.id);   // neue Segmente haben jetzt ihre IDs
  } catch (e) {
    $("#segError").textContent = e.message;
  } finally {
    $("#segOk").disabled = false;
  }
}

export function initSegments() {
  $("#segAdd").addEventListener("click", addRow);
  $("#segWled").addEventListener("click", fromWled);
  $("#segReset").addEventListener("click", () => { if (ctrl) { dirty = false; openSegments(ctrl.id); } });
  $("#segList").addEventListener("input", (e) => {
    const row = e.target.closest("[data-i]");
    const f = e.target.dataset.f;
    if (!row || !f) return;
    const r = rows[+row.dataset.i];
    r[f] = f === "name" ? e.target.value : parseInt(e.target.value, 10);
    const c = $("[data-count]", row);
    if (c) c.textContent = Math.max(0, (r.to || 0) - (r.from || 0) + 1);
    setDirty(true);
    renderBar();
  });
  $("#segList").addEventListener("click", (e) => {
    const del = e.target.closest("[data-del]");
    if (!del) return;
    const r = rows[+del.dataset.del];
    const used = r.id ? usedIn(r.id) : [];
    if (used.length && !confirm(`${r.id} wird in ${used.join(", ")} genutzt. Trotzdem entfernen?`)) return;
    rows.splice(+del.dataset.del, 1);
    setDirty(true);
    render();
  });
  $("#segmentsForm").addEventListener("submit", save);
}
