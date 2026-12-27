// Knopf „Update“ (oben rechts unter ⋯): auf GitHub nach einem neuen Stand schauen, in zwei Schritten aktualisieren.
// 1. „Update laden“ holt den neuen Stand (und neue Pakete) im Hintergrund, das Licht läuft weiter.
// 2. „Jetzt neu starten“ startet das Update-Skript auf dem Rechner mit dem Programm (update-windows.bat bzw.
//    update-unix.sh): Programm beendet sich, Daten werden gesichert, der Stand eingesetzt, neu gestartet. Die
//    Lampen sind nur wenige Sekunden ohne Bild. Diese Seite wartet und lädt dann neu.
//    Unter Windows zeigt ein eigenes Fenster den Fortschritt (info.window). Unter Linux und macOS gibt es keins:
//    klappt es dort nicht, startet die alte Version, und der Grund steht hier (prepared: error mit log).

import { $, api, esc, icon } from "./core.js";

let info = null;
let busy = false;

function when(ts) {
  if (!ts) return "";
  return new Date(ts * 1000).toLocaleTimeString("de-DE", { hour: "2-digit", minute: "2-digit" });
}

function setDot() {
  const n = info && info.available ? info.behind : 0;
  const text = n > 9 ? "9+" : String(n);
  $("#updateCount").hidden = $("#moreCount").hidden = !n;   // im Menü und außen an ⋯
  $("#updateCount").textContent = `${text} neu`;
  $("#moreCount").textContent = text;
  $("#topMore summary").setAttribute("aria-label", n ? "Mehr, Update verfügbar" : "Mehr");
  $("#updateBtn").title = n ? `Update da: ${n} ${n === 1 ? "Änderung" : "Änderungen"} auf GitHub` : "Update: auf GitHub nach einer neuen Version schauen";
}

const hasWindow = () => !info || info.window !== false;

function errorText(p) {
  const log = p.log && p.log.length
    ? `<details class="update-log"><summary>Protokoll (bei Fragen an Claude schicken)</summary><pre>${esc(p.log.join("\n"))}</pre></details>` : "";
  return `<p class="bad">${icon("triangle-alert")} ${esc(p.error || "Laden ging nicht.")}</p>${log}`;
}

function prepText(p) {
  if (!p) return "";
  if (p.state === "loading") {
    return `<p>${icon("download")} <strong>Update wird geladen …</strong> ${esc(p.step || "")}</p>
      <p class="muted small">Das Licht läuft dabei weiter. Du kannst das Fenster schließen, es lädt trotzdem fertig.</p>`;
  }
  if (p.state === "ready") {
    const pkgs = p.installed && p.installed.length ? `<p class="muted small">Neue Pakete schon installiert: ${esc(p.installed.join(", "))}.</p>` : "";
    const pause = p.pip_after_stop
      ? `<p class="bad">${icon("triangle-alert")} Diesmal werden Pakete erneuert. Das geht erst, wenn das Programm aus ist,
          die Pause dauert deshalb länger (etwa eine Minute).</p>`
      : `<p class="muted small">Beim Neustart sind die Lampen etwa 5 bis 10 Sekunden ohne Bild und fallen solange auf ihr Grundlicht.
          Am besten zwischen zwei Songs.</p>`;
    return `<p class="ok">${icon("check")} <strong>Update geladen, bereit zum Neustart.</strong></p>${pkgs}${pause}
      <p class="muted small">${hasWindow() ? "Auf dem Rechner mit dem Programm geht kurz ein Fenster mit dem Fortschritt auf. " : ""}Danach läuft es wieder
        wie vorher (Autostart oder Fenster), und diese Seite lädt von selbst neu.</p>`;
  }
  if (p.state === "error") return errorText(p);
  if (p.state === "restarting") return `<p class="muted">Neustart läuft …</p>`;
  return "";
}

function render() {
  const body = $("#updateBody");
  const go = $("#updateGo");
  go.hidden = true;
  if (busy) { body.innerHTML = `<p class="muted">Frage GitHub …</p>`; return; }
  if (!info) { body.innerHTML = ""; return; }
  const p = info.prepared || {};
  const parts = [];
  if (info.error) {
    parts.push(`<p class="bad">${icon("triangle-alert")} ${esc(info.error)}</p>`);
  } else if (!info.available && p.state !== "ready") {
    if (p.state === "error") parts.push(errorText(p));
    parts.push(`<p class="ok">${icon("check")} Du hast die neueste Version.</p>`);
  } else {
    const n = info.behind || p.behind || 0;
    const commits = info.commits && info.commits.length ? info.commits : (p.commits || []);
    parts.push(`<p><strong>${n} ${n === 1 ? "Änderung" : "Änderungen"} auf GitHub.</strong></p>`);
    if (commits.length) {
      parts.push(`<ul class="update-list">${commits.map((c) => `<li>${esc(c)}</li>`).join("")}</ul>`);
      if (n > commits.length) parts.push(`<p class="muted small">… und weitere.</p>`);
    }
    if (info.can_run) {
      parts.push(prepText(p));
      if (p.state === "ready") {
        go.textContent = "Jetzt neu starten";
        go.hidden = false;
      } else if (p.state !== "loading" && p.state !== "restarting") {
        parts.push(`<p class="muted small">„Update laden“ holt die neue Version im Hintergrund, das Licht läuft dabei weiter.
          Neu gestartet wird erst, wenn du es sagst. Vorher werden deine Daten gesichert.</p>`);
        go.textContent = "Update laden";
        go.hidden = false;
      }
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
  pollPrepared();
}

export const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

let polling = false;
async function pollPrepared() {
  if (polling) return;
  polling = true;
  try {
    while (info && info.prepared && info.prepared.state === "loading") {
      await sleep(1000);
      try { info = await api("GET", "/api/update"); } catch { break; }
      setDot();
      if ($("#updateDialog").open) render();
    }
  } finally { polling = false; }
}

async function load() {
  try { info = { ...info, prepared: await api("POST", "/api/update/laden") }; }
  catch (e) { info = { ...info, prepared: { state: "error", error: e.message } }; }
  render();
  pollPrepared();
}

async function alive() {
  try {
    const r = await fetch("/api/live", { cache: "no-store" });
    return r.ok;
  } catch { return false; }
}

export function overlay(title, html) {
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

export async function started() {
  try {
    const r = await fetch("/api/version", { cache: "no-store" });
    if (!r.ok) return { up: r.status !== 502 && r.status !== 503, started: null };
    return { up: true, started: (await r.json()).started };
  } catch { return { up: false, started: null }; }
}

async function restart() {
  $("#updateDialog").close();
  overlay("Neustart …", `<p class="muted">Daten werden gesichert, dann startet das Programm mit der neuen Version.</p>`);
  let res;
  try { res = await api("POST", "/api/update/neustart"); }
  catch (e) {
    const box = overlay("Neustart ging nicht", `<p class="bad">${esc(e.message)}</p>
      <div class="row end"><button class="btn" id="updateClose">Schließen</button></div>`);
    box.querySelector("#updateClose").addEventListener("click", () => box.remove());
    return;
  }
  // Warten, bis ein neues Programm antwortet: anderer Startzeitpunkt, oder einmal weg und wieder da.
  // Kurz abfragen, damit auch eine Pause von wenigen Sekunden nicht durchrutscht.
  const t0 = Date.now();
  const limit = (res.pip ? 5 : 2) * 60 * 1000;
  let wentDown = false;
  while (Date.now() - t0 < limit) {
    await sleep(500);
    const now = await started();
    const s = Math.round((Date.now() - t0) / 1000);
    if (!now.up) wentDown = true;
    if (now.up && ((now.started && now.started !== res.started) || (wentDown && !now.started))) {
      let state = null;
      try { state = await api("GET", "/api/update/stand"); } catch { /* zeigt dann eben der Dialog */ }
      if (state && state.state === "error") {
        const box = overlay("Update nicht eingesetzt", `${errorText(state)}
          <div class="row end"><button class="btn" id="updateReload">Seite neu laden</button></div>`);
        box.querySelector("#updateReload").addEventListener("click", () => location.reload());
        return;
      }
      overlay("Update fertig", `<p class="ok">Das Programm läuft wieder (${s} s). Seite lädt neu …</p>`);
      await sleep(600);
      location.reload();
      return;
    }
    if (now.up && !wentDown && s > 60) break;   // nie beendet: siehe Fenster auf dem Rechner
    overlay("Neustart …", `<p class="muted">${wentDown ? "Neue Version wird eingesetzt und gestartet."
      : "Daten werden gesichert, dann wird das Programm kurz beendet."} (${s} s)</p>
      ${res.pip ? `<p class="muted small">Pakete werden erneuert, das dauert etwas.</p>` : ""}
      ${hasWindow() ? `<p class="muted small">Den Fortschritt zeigt das Fenster „Lichtsteuerung aktualisieren“ auf dem Rechner mit dem Programm.</p>` : ""}`);
  }
  const box = overlay("Neustart dauert länger", `<p class="bad">Das Programm ${wentDown ? "ist noch nicht wieder da" : "wurde nicht beendet"}.</p>
    <p class="muted">${hasWindow() ? `Schau ins Update-Fenster auf dem Rechner mit dem Programm. Steht dort ein Fehler, schick ihn an Claude.
    Läuft das Programm nicht, starte es mit start-windows.bat.` : `Läuft das Programm nicht, starte es auf dem Rechner über „Lichtsteuerung“
    im Startmenü. Startet es nicht, schick Claude die Datei daten/logs/update.log.`}</p>
    <div class="row end"><button class="btn" id="updateReload">Seite neu laden</button></div>`);
  box.querySelector("#updateReload").addEventListener("click", () => location.reload());
}

export function initUpdate() {
  $("#updateBtn").addEventListener("click", () => {
    $("#updateDialog").showModal();
    check(false);
  });
  $("#updateAgain").addEventListener("click", (e) => { e.preventDefault(); check(true); });
  $("#updateGo").addEventListener("click", (e) => {
    e.preventDefault();
    if (info && info.prepared && info.prepared.state === "ready") restart();
    else load();
  });
  // Einmal beim Laden still nachsehen (der Server fragt GitHub höchstens alle 10 Minuten)
  setTimeout(async () => {
    try { info = await api("GET", "/api/update"); setDot(); pollPrepared(); } catch { /* dann eben beim Klick */ }
  }, 4000);
}
