// Wunschliste: Ideen schnell eintragen, abhaken, später abarbeiten. Liegt als wuensche.md im Datenordner.
// Jeder Wunsch kann einen Bezug haben („Effekte › Ebenen“), vorgewählt ist, wo man gerade ist.

import { $, $$, api, esc, icon, toast } from "./core.js";

let items = [];        // Reihenfolge wie in der Datei (älteste zuerst)
let editing = -1;

const SEP = " › ";
const OTHER = "__anderes__";   // Wert der Auswahl „Anderes …“
const NONE = "";
// Bereiche und ihre Teile, in der Reihenfolge der Oberfläche. Schlüssel = data-tab bzw. eigener Name.
const AREAS = [
  ["raum", "Raum", ["Raumansicht", "Effekt zuweisen", "Position"]],
  ["szenen", "Szenen", ["Szenen-Knöpfe", "Szene bearbeiten", "Effekt-Pads"]],
  ["effekte", "Effekte", ["Bibliothek", "Vorschau", "Presets", "Ebenen", "Farben", "Modulation", "Mit KI bauen"]],
  ["audio", "Audio", ["Profil", "Eingang", "Bänder", "Pegel einmessen", "Treffer", "Tempo", "Abschnitte", "Dateien & Aufnahme", "Fader"]],
  ["midi", "MIDI", ["Anschlüsse", "Steuern per Controller", "An andere Programme senden"]],
  ["geraete", "Geräte", ["Geräteliste", "Status", "Programm", "Segmente", "WLED", "Netz & Suche", "WLED-Einrichtung", "Strom & Netzteile", "Farbabgleich", "Typen & Ausgabe", "Gruppen"]],
  ["system", "System", ["Suche", "Raummaße & Wände", "Strobo-Knopf", "Anzeige", "Daten & GitHub", "Zugang (PIN)", "Programm"]],
  ["live", "Live-Ansicht", ["Szenen", "Effekt-Pads", "Flash & Strobo", "Gruppen", "Pad-Ansicht"]],
  ["kopf", "Kopfleiste", ["Tap & Tempo", "Ausgabe", "Master", "Blackout"]],
  ["sonst", "Programm", ["Start & Update", "Beenden & Sichern", "Neuigkeiten", "Wunschliste", "Handy & Tablet", "Design & Bedienung"]],
];

function currentTab() {
  const b = $$("[data-tab]").find((x) => x.classList.contains("active"));
  return b ? b.dataset.tab : "";
}

// Was gerade offen ist: Bereich und, wenn erkennbar, das bearbeitete Ding (Effekt, Szene).
function here() {
  const tab = currentTab();
  const area = AREAS.find(([k]) => k === tab);
  if (!area) return { area: null, item: "" };
  let item = "";
  if (tab === "effekte") {
    const t = ($("#fxTitle")?.textContent || "").trim();
    if (t && t !== "Effekt") item = `Effekt „${t.replace(/\s*•$/, "")}“`;
  } else if (tab === "szenen") {
    const sel = $("#sceneEditList");
    const t = sel && sel.selectedIndex >= 0 ? (sel.options[sel.selectedIndex].textContent || "").trim() : "";
    if (t) item = `Szene „${t}“`;
  }
  return { area, item };
}

const opt = (value, label, selected = false) =>
  `<option value="${esc(value)}"${selected ? " selected" : ""}>${esc(label)}</option>`;

function fillContext() {
  const { area, item } = here();
  let html = "";
  if (area) {
    const [, name, parts] = area;
    html += `<optgroup label="Hier">`
      + (item ? opt(item, item, true) : "")
      + opt(name, `${name} allgemein`, !item)
      + parts.map((p) => opt(name + SEP + p, `${name} › ${p}`)).join("")
      + `</optgroup>`;
  }
  html += opt(NONE, "Ohne Bezug", !area);
  for (const [k, name, parts] of AREAS) {
    if (area && area[0] === k) continue;
    html += `<optgroup label="${esc(name)}">` + opt(name, `${name} allgemein`)
      + parts.map((p) => opt(name + SEP + p, `${name} › ${p}`)).join("") + `</optgroup>`;
  }
  html += opt(OTHER, "Anderes … (selbst eintippen)");
  $("#wishContext").innerHTML = html;
  syncFree();
}

function syncFree() {
  const free = $("#wishContext").value === OTHER;
  $("#wishFreeRow").hidden = !free;
  return free;
}

function chosenContext() {
  const v = $("#wishContext").value;
  return v === OTHER ? $("#wishContextFree").value.trim() : v;
}

export async function initWishes() {
  $("#wishBtn").addEventListener("click", open);
  $("#wishAdd").addEventListener("click", add);
  $("#wishContext").addEventListener("change", () => { if (syncFree()) $("#wishContextFree").focus(); });
  $("#wishContextFree").addEventListener("keydown", (e) => {
    if (e.key === "Enter") { e.preventDefault(); $("#wishText").focus(); }
  });
  $("#wishText").addEventListener("keydown", (e) => {
    if (e.key === "Enter") { e.preventDefault(); add(); }
  });
  $("#wishList").addEventListener("change", (e) => {
    const i = e.target.dataset.done;
    if (i === undefined) return;
    items[+i].done = e.target.checked;
    save();
  });
  $("#wishList").addEventListener("click", (e) => {
    const del = e.target.closest("[data-del]");
    const txt = e.target.closest("[data-edit]");
    if (del) {
      const i = +del.dataset.del;
      if (!confirm(`Wunsch löschen?\n\n„${items[i].text}“`)) return;
      items.splice(i, 1);
      save();
    } else if (txt && editing < 0) {
      editing = +txt.dataset.edit;
      render();
      const inp = $("#wishEdit");
      inp.focus();
      inp.setSelectionRange(inp.value.length, inp.value.length);
    }
  });
  $("#wishList").addEventListener("keydown", (e) => {
    if (e.target.id !== "wishEdit") return;
    if (e.key === "Enter") { e.preventDefault(); finishEdit(true); }
    if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); finishEdit(false); }
  });
  $("#wishList").addEventListener("focusout", (e) => { if (e.target.id === "wishEdit") finishEdit(true); });
  await load();
}

async function load() {
  try { items = (await api("GET", "/api/wishes")).items; } catch { items = []; }
  render();
}

async function open() {
  editing = -1;
  fillContext();
  await load();
  $("#wishDialog").showModal();
  if (!window.matchMedia("(pointer: coarse)").matches) $("#wishText").focus();
}

async function add() {
  const text = $("#wishText").value.trim();
  if (!text) return;
  const context = chosenContext();
  try {
    items = (await api("POST", "/api/wishes", { text, context })).items;
    $("#wishText").value = "";
    render();
  } catch (e) { toast(e.message, true); }
}

async function save() {
  try { items = (await api("PUT", "/api/wishes", { items })).items; }
  catch (e) { toast(e.message, true); await load(); return; }
  render();
}

function finishEdit(keep) {
  if (editing < 0) return;
  const i = editing;
  const val = $("#wishEdit").value.trim();
  editing = -1;
  if (keep && val && val !== items[i].text) { items[i].text = val; save(); } else render();
}

function fmtDate(d) {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(d || "");
  return m ? `${+m[3]}.${+m[2]}.${m[1]}` : "";
}

function row(it, i) {
  const text = editing === i
    ? `<input id="wishEdit" maxlength="500" value="${esc(it.text)}" aria-label="Wunsch bearbeiten">`
    : `<span class="wish-text" data-edit="${i}" title="Antippen zum Bearbeiten">${esc(it.text)}</span>`;
  const ctx = it.context ? `<span class="wish-ctx">${esc(it.context)}</span>` : "";
  return `<div class="wish-row ${it.done ? "done" : ""}">
    <input type="checkbox" data-done="${i}" ${it.done ? "checked" : ""} aria-label="Erledigt">
    <div class="wish-body">${ctx}${text}</div>
    <span class="wish-date muted small">${fmtDate(it.date)}</span>
    <button type="button" class="btn small icon" data-del="${i}" title="Löschen" aria-label="Wunsch löschen">${icon("x")}</button>
  </div>`;
}

function render() {
  const open = items.map((it, i) => [it, i]).filter(([it]) => !it.done).reverse();
  const done = items.map((it, i) => [it, i]).filter(([it]) => it.done).reverse();
  $("#wishList").innerHTML =
    (open.length ? open.map(([it, i]) => row(it, i)).join("") : `<p class="muted small">Nichts offen.</p>`)
    + (done.length ? `<details class="wish-done" ${editing >= 0 && items[editing] && items[editing].done ? "open" : ""}>
        <summary>Erledigt (${done.length})</summary>${done.map(([it, i]) => row(it, i)).join("")}</details>` : "");
  const n = open.length;
  const badge = $("#wishCount");
  badge.hidden = !n;
  badge.textContent = n > 99 ? "99+" : String(n);
  $("#wishBtn").title = n ? `Wunschliste: ${n} offen` : "Wunschliste: Ideen und Wünsche eintragen";
}
