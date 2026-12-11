// Knopf „Update“ oben rechts: auf GitHub nach einem neuen Stand schauen und update-windows.bat starten.
// Das Skript läuft in einem eigenen Fenster auf dem Rechner mit dem Programm, sichert die Daten,
// beendet das Programm, holt den neuen Stand und startet wieder. Diese Seite wartet und lädt dann neu.

import { $, api, esc, icon } from "./core.js";

let info = null;
let busy = false;

function when(ts) {
  if (!ts) return "";
  return new Date(ts * 1000).toLocaleTimeString("de-DE", { hour: "2-digit", minute: "2-digit" });
}

function setDot() {
  const n = info && info.available ? info.behind : 0;
  const dot = $("#updateCount");
  dot.hidden = !n;
  dot.textContent = n > 9 ? "9+" : String(n);
  $("#updateBtn").title = n ? `Update da: ${n} ${n === 1 ? "Änderung" : "Änderungen"} auf GitHub` : "Update: auf GitHub nach einer neuen Version schauen";
}

function render() {
  const body = $("#updateBody");
  const go = $("#updateGo");
  go.hidden = true;
  if (busy) { body.innerHTML = `<p class="muted">Frage GitHub …</p>`; return; }
  if (!info) { body.innerHTML = ""; return; }
  const parts = [];
  if (info.error) {
    parts.push(`<p class="bad">${icon("triangle-alert")} ${esc(info.error)}</p>`);
  } else if (!info.available) {
    parts.push(`<p class="ok">${icon("check")} Du hast die neueste Version.</p>`);
  } else {
    const n = info.behind;
    parts.push(`<p><strong>${n} ${n === 1 ? "Änderung" : "Änderungen"} auf GitHub.</strong></p>`);
    if (info.commits.length) {
      parts.push(`<ul class="update-list">${info.commits.map((c) => `<li>${esc(c)}</li>`).join("")}</ul>`);
      if (n > info.commits.length) parts.push(`<p class="muted small">… und weitere.</p>`);
    }
    if (info.can_run) {
      parts.push(`<p class="muted small">Beim Aktualisieren werden zuerst deine Daten gesichert. Dann ist das Programm etwa eine Minute aus,
        die Lampen fallen solange auf ihr Grundlicht. Auf dem Rechner mit dem Programm geht ein Fenster mit dem Fortschritt auf.
        Danach läuft es wieder wie vorher (Autostart oder Fenster), und diese Seite lädt von selbst neu.</p>`);
      go.hidden = false;
    } else if (info.hint) {
      parts.push(`<p class="muted">${esc(info.hint)}</p>`);
    }
  }
  const meta = [info.current ? `Installiert: ${esc(info.current)}` : "", info.checked ? `geprüft ${when(info.checked)} Uhr` : ""].filter(Boolean);
  if (meta.length) parts.push(`<p class="muted small">${meta.join(" · ")}</p>`);
  body.innerHTML = parts.join("");
}

async function check(force) {
  busy = true;
  render();
  try { info = await api("GET", `/api/update${force ? "?force=1" : ""}`); }
  catch (e) { info = { error: e.message, available: false, commits: [] }; }
  busy = false;
  setDot();
  render();
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function alive() {
  try {
    const r = await fetch("/api/live", { cache: "no-store" });
    return r.ok;
  } catch { return false; }
}

function overlay(title, html) {
  let box = $("#updateOverlay");
  if (!box) {
    box = document.createElement("div");
    box.id = "updateOverlay";
    box.className = "quit-overlay";
    box.setAttribute("role", "status");
    document.body.append(box);
  }
  box.innerHTML = `<div class="card"><h2>${esc(title)}</h2>${html}</div>`;
  return box;
}

async function run() {
  $("#updateDialog").close();
  overlay("Update läuft …", `<p class="muted">Daten werden gesichert, dann wird das Programm kurz beendet.</p>`);
  try { await api("POST", "/api/update"); }
  catch (e) {
    const box = overlay("Update ging nicht", `<p class="bad">${esc(e.message)}</p>
      <div class="row end"><button class="btn" id="updateClose">Schließen</button></div>`);
    box.querySelector("#updateClose").addEventListener("click", () => box.remove());
    return;
  }
  // Warten, bis das Programm weg ist und wieder da (höchstens 5 Minuten)
  const t0 = Date.now();
  let wentDown = false;
  while (Date.now() - t0 < 5 * 60 * 1000) {
    await sleep(2000);
    const up = await alive();
    const s = Math.round((Date.now() - t0) / 1000);
    if (!up && !wentDown) {
      wentDown = true;
    }
    if (up && wentDown) {
      overlay("Update fertig", `<p class="ok">Das Programm läuft wieder. Seite lädt neu …</p>`);
      await sleep(800);
      location.reload();
      return;
    }
    if (up && !wentDown && s > 90) break;   // nie beendet: siehe Fenster auf dem Rechner
    overlay("Update läuft …", `<p class="muted">${wentDown ? "Neuer Stand wird geholt und das Programm neu gestartet."
      : "Daten werden gesichert, dann wird das Programm kurz beendet."} (${s} s)</p>
      <p class="muted small">Den Fortschritt zeigt das Fenster „Lichtsteuerung aktualisieren“ auf dem Rechner mit dem Programm.</p>`);
  }
  const box = overlay("Update dauert länger", `<p class="bad">Das Programm ${wentDown ? "ist noch nicht wieder da" : "wurde nicht beendet"}.</p>
    <p class="muted">Schau ins Update-Fenster auf dem Rechner mit dem Programm. Steht dort ein Fehler, schick ihn an Claude.
    Läuft das Programm nicht, starte es mit start-windows.bat.</p>
    <div class="row end"><button class="btn" id="updateReload">Seite neu laden</button></div>`);
  box.querySelector("#updateReload").addEventListener("click", () => location.reload());
}

export function initUpdate() {
  $("#updateBtn").addEventListener("click", () => {
    $("#updateDialog").showModal();
    check(false);
  });
  $("#updateAgain").addEventListener("click", (e) => { e.preventDefault(); check(true); });
  $("#updateGo").addEventListener("click", (e) => { e.preventDefault(); run(); });
  // Einmal beim Laden still nachsehen (der Server fragt GitHub höchstens alle 10 Minuten)
  setTimeout(async () => {
    try { info = await api("GET", "/api/update"); setDot(); } catch { /* dann eben beim Klick */ }
  }, 4000);
}
