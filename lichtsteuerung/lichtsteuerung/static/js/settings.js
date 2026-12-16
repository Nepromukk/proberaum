// Einstellungen, die keinen eigenen Tab mehr haben: Sie stehen dort, wo sie wirken.
// - System-Fenster (Zahnrad oben rechts): Daten & GitHub, PIN, Anzeige, Programm und Wegweiser
// - Raum › Werkzeuge › Raum: Raummaße und Wandnamen
// - Szenen neben den Effekt-Pads: Effekt für den Strobo-Knopf der Live-Ansicht
// Geräte-Einstellungen (Typen, Strom, Ausgabe, Ausfall-Licht) stehen im Tab Geräte (devtools.js, setup.js).
// Alles speichert sofort beim Verlassen eines Felds.

import { $, api, effectOptions, emit, on, previewOn, renderWhenIdle, saveSettings, setPreview, store, toast } from "./core.js";
import { openHelp } from "./help.js";

export function initSettings() {
  on("state", () => {
    renderWhenIdle($("#systemDialog"), renderSystem);
    renderWhenIdle($("#roomDims"), renderRoom);
    renderStrobe();
  });
  on("effects-changed", renderStrobe);
  initSystem();
  initPin();

  $("#roomDims").addEventListener("change", saveRoom);
  $("#strobeEffect").addEventListener("change", (e) => saveSettings({ live: { strobe_effect: e.target.value } }));
}

// ---------- System-Fenster ----------

export function openSystem() {
  if (store.state) renderSystem();
  pinStatus();
  $("#sysPreview").checked = previewOn();
  const dlg = $("#systemDialog");
  if (!dlg.open) dlg.showModal();
}

function initSystem() {
  const dlg = $("#systemDialog");
  $("#systemBtn").addEventListener("click", openSystem);
  $("#gitAutoCommit").addEventListener("change", (e) => saveSettings({ git: { auto_commit: e.target.checked } }));
  $("#gitPush").addEventListener("change", (e) => saveSettings({ git: { push: e.target.checked } }));
  $("#previewFps").addEventListener("change", (e) => {
    const v = parseInt(e.target.value, 10);
    if (v >= 1 && v <= 60) saveSettings({ preview_fps: v });
    else e.target.value = store.state.settings.preview_fps;
  });
  $("#sysPreview").addEventListener("change", (e) => {
    setPreview(e.target.checked);
    $("#previewToggle").checked = e.target.checked;
  });
  $("#sysHelp").addEventListener("click", () => { dlg.close(); openHelp("update"); });
  dlg.addEventListener("click", (e) => {
    const c = e.target.closest("[data-sys-click]");
    if (c) { dlg.close(); document.getElementById(c.dataset.sysClick).click(); return; }
    const g = e.target.closest("[data-sys-go]");
    if (g) { dlg.close(); goTo(g.dataset.sysGo); }
  });
}

/** Wegweiser: "raum:<anker>", "szenen:<anker>", "audio", "midi" oder "geraete:tool:<name>:<anker>". */
function goTo(target) {
  const [tab, ...rest] = target.split(":");
  location.hash = `#${tab}`;
  if (tab === "geraete") {
    emit("gx-select", { sel: `${rest[0]}:${rest[1]}`, anchor: rest[2] });
    return;
  }
  if (tab === "raum") emit("room-panel");
  const anchor = rest[0];
  if (!anchor) return;
  requestAnimationFrame(() => {
    const el = document.getElementById(anchor);
    if (!el) return;
    el.scrollIntoView({ block: "center", behavior: "smooth" });
    el.classList.remove("gx-flash");
    void el.offsetWidth;
    el.classList.add("gx-flash");
  });
}

function renderSystem() {
  const st = store.state;
  const s = st.settings;
  $("#dataInfo").textContent = `Datenordner: ${st.data_dir}`;
  $("#gitState").textContent = st.git ? "Git aktiv" : "Git nicht verfügbar";
  $("#gitState").className = `badge ${st.git ? "ok" : "warn"}`;
  $("#gitAutoCommit").checked = s.git.auto_commit;
  $("#gitPush").checked = s.git.push;
  $("#gitAutoCommit").disabled = $("#gitPush").disabled = !st.git;
  $("#previewFps").value = s.preview_fps;
  $("#sysVersion").textContent = $("#appVersion").textContent;
}

// ---------- Zugang (PIN) ----------

async function pinStatus() {
  try {
    const r = await api("GET", "/api/pin");
    $("#pinState").textContent = r.set ? "PIN aktiv" : "ohne PIN";
    $("#pinState").className = "badge " + (r.set ? "ok" : "");
    $("#pinClear").disabled = !r.set;
    $("#pinLogout").hidden = !r.set || r.local;
  } catch (e) { $("#pinError").textContent = e.message; }
}

function initPin() {
  $("#pinForm").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    $("#pinError").textContent = "";
    try {
      await api("PUT", "/api/pin", { pin: $("#pinNew").value });
      $("#pinNew").value = "";
      toast("PIN gesetzt. Andere Geräte fragen beim nächsten Öffnen des Editors danach.");
      pinStatus();
    } catch (e) { $("#pinError").textContent = e.message; }
  });
  $("#pinClear").addEventListener("click", async () => {
    if (!confirm("PIN entfernen? Dann kann jeder im WLAN den Editor öffnen.")) return;
    try { await api("PUT", "/api/pin", { pin: null }); toast("PIN entfernt"); pinStatus(); }
    catch (e) { $("#pinError").textContent = e.message; }
  });
  $("#pinLogout").addEventListener("click", async () => {
    await api("POST", "/api/pin/logout", {}).catch(() => {});
    location.reload();
  });
}

// ---------- Raum › Werkzeuge › Raum ----------

function renderRoom() {
  const r = store.state.settings.room;
  $("#roomW").value = r.width_m;
  $("#roomD").value = r.depth_m;
  $("#roomH").value = r.height_m;
  r.wall_names.forEach((n, i) => { $(`#wall${i}`).value = n; });
}

function saveRoom(ev) {
  const r = store.state.settings.room;
  const id = ev.target.id;
  if (id.startsWith("wall")) {
    const names = [0, 1, 2, 3].map((i) => $(`#wall${i}`).value.trim());
    if (names.some((n) => !n)) { toast("Wandnamen dürfen nicht leer sein", true); renderRoom(); return; }
    saveSettings({ room: { wall_names: names } });
    return;
  }
  const key = { roomW: "width_m", roomD: "depth_m", roomH: "height_m" }[id];
  const v = parseFloat(ev.target.value);
  if (!key) return;
  if (!(v > 0)) { renderRoom(); return; }
  if (v !== r[key]) saveSettings({ room: { [key]: v } });
}

// ---------- Szenen: Strobo-Knopf ----------

function renderStrobe() {
  const st = store.state;
  if (!st) return;
  const sel = $("#strobeEffect");
  if (document.activeElement === sel) return;
  const html = effectOptions(st.effects, st.effect_folders, st.settings.live.strobe_effect);
  if (sel.dataset.h !== html) { sel.dataset.h = html; sel.innerHTML = html; }
  sel.value = st.settings.live.strobe_effect;
}

