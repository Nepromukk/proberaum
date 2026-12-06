// Wunschliste: Ideen schnell eintragen, abhaken, später abarbeiten. Liegt als wuensche.md im Datenordner.

import { $, api, esc, icon, toast } from "./core.js";

let items = [];        // Reihenfolge wie in der Datei (älteste zuerst)
let editing = -1;

export async function initWishes() {
  $("#wishBtn").addEventListener("click", open);
  $("#wishAdd").addEventListener("click", add);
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
  await load();
  $("#wishDialog").showModal();
  if (!window.matchMedia("(pointer: coarse)").matches) $("#wishText").focus();
}

async function add() {
  const text = $("#wishText").value.trim();
  if (!text) return;
  try {
    items = (await api("POST", "/api/wishes", { text })).items;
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
  return `<div class="wish-row ${it.done ? "done" : ""}">
    <input type="checkbox" data-done="${i}" ${it.done ? "checked" : ""} aria-label="Erledigt">
    ${text}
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
