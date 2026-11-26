// Gruppen verwalten: Geräte per Antippen zu Gruppen zusammenfassen, Gruppen anlegen, umbenennen, löschen.
// Geöffnet über jeden Knopf mit data-groups="<id einer Ziel-Auswahl>". Eine neu angelegte Gruppe wird dort gleich gewählt.

import { $, api, esc, icon, loadState, orderedDevices, store, toast } from "./core.js";

let model = [];          // [{name, orig, members: Set}] – orig = Name beim Öffnen (für Umbenennen), null = neu
let returnTo = null;     // Ziel-Auswahl, aus der geöffnet wurde

const devLabel = (d) => (d.name ? `${d.id} · ${d.name}` : d.id) + ((d.segments || []).length ? " (alle Segmente)" : "");

/** In welchen Szenen wird die Gruppe genutzt? */
function usedIn(name) {
  return (store.state.scenes || []).filter((s) => s.entries.some((e) => e.target === `group:${name}`)).map((s) => s.name);
}

function open(selectId) {
  returnTo = selectId || null;
  const names = [...new Set(store.state.devices.flatMap((d) => d.groups))].sort((a, b) => a.localeCompare(b, "de"));
  model = names.map((n) => ({ name: n, orig: n, members: new Set(store.state.devices.filter((d) => d.groups.includes(n)).map((d) => d.id)) }));
  $("#groupNewName").value = "";
  $("#groupsError").textContent = "";
  render();
  $("#groupsDialog").showModal();
  if (!model.length) $("#groupNewName").focus();
}

function render() {
  const devices = orderedDevices();
  $("#groupsList").innerHTML = model.length ? model.map((g, i) => {
    const used = g.orig ? usedIn(g.orig) : [];
    return `<div class="group-card" data-i="${i}">
      <div class="group-head">
        <input class="group-name" data-name="${i}" value="${esc(g.name)}" maxlength="40" aria-label="Name der Gruppe">
        <span class="muted small">${g.members.size} Gerät${g.members.size === 1 ? "" : "e"}</span>
        <button type="button" class="btn small icon danger" data-del="${i}" title="Gruppe löschen" aria-label="Gruppe ${esc(g.name)} löschen">${icon("trash-2")}</button>
      </div>
      <div class="chips" role="group" aria-label="Geräte in ${esc(g.name)}">
        ${devices.map((d) => {
          const on = g.members.has(d.id);
          return `<button type="button" class="chip ${on ? "on" : ""}" data-g="${i}" data-dev="${esc(d.id)}" aria-pressed="${on}">${on ? icon("check") : ""}${esc(devLabel(d))}</button>`;
        }).join("") || '<span class="muted small">Noch keine Geräte.</span>'}
      </div>
      ${used.length ? `<p class="muted small">Genutzt in: ${used.map(esc).join(", ")}${g.orig !== g.name ? " (wird mit umbenannt)" : ""}</p>` : ""}
    </div>`;
  }).join("") : '<p class="muted">Noch keine Gruppen. Unten eine anlegen, z. B. „decke“ oder „fackeln“.</p>';
}

function addGroup() {
  const name = $("#groupNewName").value.trim();
  if (!name) return;
  if (model.some((g) => g.name.toLowerCase() === name.toLowerCase())) {
    $("#groupsError").textContent = `Gruppe „${name}“ gibt es schon`;
    return;
  }
  model.push({ name, orig: null, members: new Set() });
  $("#groupNewName").value = "";
  $("#groupsError").textContent = "";
  render();
  const card = $(`.group-card[data-i="${model.length - 1}"]`);
  if (card) { card.scrollIntoView({ block: "nearest" }); $(".chip", card)?.focus(); }
}

async function save(ev) {
  ev.preventDefault();
  if (ev.submitter && ev.submitter.value === "cancel") { $("#groupsDialog").close(); return; }
  const names = model.map((g) => g.name.trim());
  const bad = names.find((n) => !n || /[,:]/.test(n));
  if (bad !== undefined) { $("#groupsError").textContent = "Gruppennamen dürfen nicht leer sein und kein Komma oder Doppelpunkt enthalten"; return; }
  const dup = names.find((n, i) => names.findIndex((m) => m.toLowerCase() === n.toLowerCase()) !== i);
  if (dup) { $("#groupsError").textContent = `Gruppe „${dup}“ doppelt`; return; }
  const groups = Object.fromEntries(model.map((g, i) => [names[i], [...g.members]]));
  const renames = Object.fromEntries(model.filter((g) => g.orig && g.orig !== g.name.trim()).map((g) => [g.orig, g.name.trim()]));
  const added = model.filter((g) => !g.orig && g.members.size).map((g) => g.name.trim());
  $("#groupsOk").disabled = true;
  try {
    const r = await api("PUT", "/api/groups", { groups, renames });
    $("#groupsDialog").close();
    toast(r.warnings.length ? r.warnings.join(" · ") : "Gruppen gespeichert", r.warnings.length > 0);
    await loadState();
    // Neu angelegte Gruppe gleich als Ziel nehmen
    const sel = returnTo && document.getElementById(returnTo);
    if (sel && added.length === 1 && [...sel.options].some((o) => o.value === `group:${added[0]}`)) {
      sel.value = `group:${added[0]}`;
      sel.dispatchEvent(new Event("change"));
    }
  } catch (e) {
    $("#groupsError").textContent = e.message;
  } finally {
    $("#groupsOk").disabled = false;
  }
}

export function initGroups() {
  document.addEventListener("click", (e) => {
    const b = e.target.closest("[data-groups]");
    if (b && store.state) open(b.dataset.groups);
  });
  $("#groupAdd").addEventListener("click", addGroup);
  $("#groupNewName").addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); addGroup(); } });
  $("#groupsList").addEventListener("click", (e) => {
    const chip = e.target.closest("[data-dev]");
    if (chip) {
      const g = model[+chip.dataset.g];
      const id = chip.dataset.dev;
      g.members.has(id) ? g.members.delete(id) : g.members.add(id);
      render();
      $(`[data-g="${chip.dataset.g}"][data-dev="${CSS.escape(id)}"]`)?.focus();
      return;
    }
    const del = e.target.closest("[data-del]");
    if (del) {
      const g = model[+del.dataset.del];
      const used = g.orig ? usedIn(g.orig) : [];
      if (used.length && !confirm(`Gruppe „${g.name}“ wird in ${used.join(", ")} genutzt. Trotzdem löschen? Die Szene wirkt dann dort nicht mehr.`)) return;
      model.splice(+del.dataset.del, 1);
      render();
    }
  });
  $("#groupsList").addEventListener("input", (e) => {
    const i = e.target.dataset.name;
    if (i !== undefined) model[+i].name = e.target.value;
  });
  $("#groupsList").addEventListener("change", (e) => { if (e.target.dataset.name !== undefined) render(); });
  $("#groupsForm").addEventListener("submit", save);
}

export { open as openGroups };
