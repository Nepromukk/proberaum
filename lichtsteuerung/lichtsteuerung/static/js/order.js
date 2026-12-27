// Reihenfolge der Geräte für Effekte über mehrere Geräte (gespiegelt, versetzt, ein langes).
// Von selbst kommt sie aus der Lage im Raum (geometry.room_chain), hier lässt sie sich von Hand festlegen.

import { $, api, esc, icon, loadState, store, toast } from "./core.js";

let rows = [];        // [{id, reverse, ways}] in der gezeigten Reihenfolge
let auto = true;      // true = aus dem Raum, beim Speichern bleibt die Liste in den Einstellungen leer

const nameOf = (id) => { const d = store.state.devices.find((x) => x.id === id); return (d && d.name) || id; };

function read() {
  rows = (store.state.chain || []).map((c) => ({ ...c }));
  auto = !(store.state.settings.chain || []).length;
  $("#orderError").textContent = "";
  render();
}

export function openOrder() {
  read();
  $("#orderDialog").showModal();
}

function render() {
  $("#orderState").textContent = auto ? "Gerade: automatisch aus dem Raum." : "Gerade: von Hand festgelegt.";
  $("#orderAuto").disabled = auto;
  $("#orderList").innerHTML = rows.map((r, i) => {
    const name = nameOf(r.id), way = r.ways[r.reverse ? 1 : 0] || (r.reverse ? "vom letzten Pixel zum ersten" : "vom ersten Pixel zum letzten");
    return `<li class="order-row" data-i="${i}">
      <span class="order-num mono">${i + 1}</span>
      <span class="order-name"><b>${esc(name)}</b><span class="muted small">läuft ${esc(way)}</span></span>
      <button type="button" class="btn small" data-turn title="Laufrichtung dieses Geräts umdrehen" aria-label="${esc(name)}: Laufrichtung umdrehen">${icon("repeat")}Umdrehen</button>
      <button type="button" class="btn small icon" data-move="-1" ${i ? "" : "disabled"} title="früher" aria-label="${esc(name)} früher">${icon("chevron-up")}</button>
      <button type="button" class="btn small icon" data-move="1" ${i < rows.length - 1 ? "" : "disabled"} title="später" aria-label="${esc(name)} später">${icon("chevron-down")}</button>
    </li>`;
  }).join("") || '<li class="muted">Noch keine Geräte.</li>';
}

async function put(chain, msg) {
  try {
    await api("PUT", "/api/settings", { chain });
    await loadState();
    toast(msg);
    return true;
  } catch (e) {
    $("#orderError").textContent = e.message;
    return false;
  }
}

export function initOrder() {
  $("#orderList").addEventListener("click", (e) => {
    const row = e.target.closest("[data-i]"), b = e.target.closest("button");
    if (!row || !b) return;
    const i = Number(row.dataset.i);
    let focus = `[data-i="${i}"] [data-turn]`;
    if (b.dataset.move) {
      const to = i + Number(b.dataset.move);
      rows.splice(to, 0, rows.splice(i, 1)[0]);
      focus = `[data-i="${to}"] [data-move="${b.dataset.move}"]:enabled, [data-i="${to}"] [data-turn]`;
    } else rows[i].reverse = !rows[i].reverse;
    auto = false;
    render();
    $("#orderList").querySelector(focus)?.focus();
  });
  $("#orderAuto").addEventListener("click", async () => {
    if (await put([], "Reihenfolge kommt wieder aus dem Raum")) read();
  });
  $("#orderForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    if (e.submitter && e.submitter.value === "cancel") return $("#orderDialog").close();
    if (auto || await put(rows.map((r) => ({ id: r.id, reverse: r.reverse })), "Reihenfolge gespeichert")) $("#orderDialog").close();
  });
}
