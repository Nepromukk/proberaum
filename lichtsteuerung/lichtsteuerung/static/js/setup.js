// Geräte › WLED-Einrichtung (Soll-Werte für alle, Stand je Gerät als Raster, „Alle eigenen einrichten“),
// der Teil „Soll-Werte vom Programm“ im Reiter WLED eines Geräts und Geräte › Farbabgleich.
// In WLED geschrieben wird nur auf Knopfdruck; danach prüft das Programm nach (wled_setup.py).

import { $, $$, api, emit, esc, on, renderWhenIdle, saveSettings, store, toast } from "./core.js";
import { bindCalRows, calRowHtml } from "./devices.js";

const fmt = (v) => (v === null || v === undefined ? "–" : typeof v === "boolean" ? (v ? "an" : "aus") : String(v));
// Spalten des Rasters = Punkte des Einrichtungs-Plans (wled_setup.CFG_ITEMS + Preset)
const COLS = [
  ["if.live.en", "Realtime an"], ["if.live.maxbri", "Hell. max."], ["if.live.no-gc", "Gamma aus"], ["if.live.timeout", "Timeout"],
  ["wifi.sleep", "WLAN-Schlaf aus"], ["def.ps", "Boot-Preset"], ["def.on", "Beim Start an"], ["preset", "Ausfall-Licht"],
];
const FX = [["solid", "Einfarbig"], ["breathe", "Atmen"], ["off", "Dunkel"]];
const STALE_MS = 60000;

const plans = new Map();   // Geräte-ID → Plan von GET /api/devices/<id>/setup (oder {error})
let checkedAt = 0;
let planDev = null;        // Gerät im Reiter WLED

const enc = encodeURIComponent;
const controllers = () => store.state.devices.filter((d) => !d.controller);
const own = () => controllers().filter((d) => d.type !== null && d.enabled);
const todo = (p) => (p && p.items ? p.items.filter((i) => i.status === "change" && !i.hint) : []);

export function initSetup() {
  on("state", () => {
    renderWhenIdle($("#setupSoll"), renderSoll);
    renderMatrix();
    renderCalibration();
  });
  on("gx-tool", (t) => { if (t === "wled" && Date.now() - checkedAt > STALE_MS) checkAll(); });
  on("gx-wled", (id) => loadPlan(id));

  $("#setupSoll").addEventListener("change", saveSoll);
  $("#setupSoll").addEventListener("click", (ev) => {
    const b = ev.target.closest("[data-fx]");
    if (b) saveSettings({ setup: { fallback_effect: b.dataset.fx } });
  });
  $("#setupCheck").addEventListener("click", checkAll);
  $("#setupAll").addEventListener("click", setupAll);
  $("#setupMatrix").addEventListener("click", onMatrixClick);
  $("#gxPlan").addEventListener("click", onPlanClick);
  $("#gxPlan").addEventListener("change", updatePlanButton);

  // Farbabgleich
  on("live", (l) => {
    const cal = l && l.calibration;
    $("#calStart").textContent = cal ? "Farbabgleich beenden" : "Farbabgleich starten";
    $("#calStart").classList.toggle("danger", !!cal);
    $("#calStart").classList.toggle("primary", !cal);
    $("#calBody").hidden = !cal;
  });
  $("#calStart").addEventListener("click", async () => {
    const running = !$("#calBody").hidden;
    try {
      if (running) await api("DELETE", "/api/calibration");
      else await api("POST", "/api/calibration", calValues());
    } catch (e) { toast(e.message, true); }
  });
  $("#calColor").addEventListener("input", () => api("POST", "/api/calibration", calValues()).catch(() => {}));
  $("#calBright").addEventListener("change", () => api("POST", "/api/calibration", calValues()).catch(() => {}));
  $$("[data-calcolor]").forEach((b) => b.addEventListener("click", () => {
    $("#calColor").value = b.dataset.calcolor;
    api("POST", "/api/calibration", calValues()).catch((e) => toast(e.message, true));
  }));
}

// ---------- Soll-Werte für alle Geräte ----------

function renderSoll() {
  const s = store.state.settings.setup;
  const off = s.fallback_effect === "off";
  $("#setupSoll").innerHTML = `
    <label>Realtime-Timeout (s)<input type="number" data-k="realtime_timeout_s" min="0.5" max="60" step="0.5" value="${s.realtime_timeout_s}">
      <span class="hint">So lange hält WLED ohne Daten das letzte Bild (Neustart, Update), erst danach kommt das Ausfall-Licht. Empfohlen 10 s</span></label>
    <div class="full"><span class="gx-label">Ausfall-Licht danach</span>
      <div class="seg" role="group" aria-label="Ausfall-Licht">${FX.map(([k, l]) =>
        `<button type="button" class="btn small ${s.fallback_effect === k ? "active" : ""}" data-fx="${k}" aria-pressed="${s.fallback_effect === k}">${l}</button>`).join("")}</div></div>
    ${off ? `<p class="muted small full">Dunkel: kein Grundlicht. Farbe und Helligkeit sind ausgeblendet und bleiben gespeichert.</p>` : `
    <label>Farbe<input type="color" data-k="fallback_color" value="${esc(s.fallback_color)}"></label>
    <label>Helligkeit (%)<input type="number" data-k="fallback_brightness" min="1" max="100" value="${Math.round(s.fallback_brightness * 100)}">
      <span class="hint">Niedrig halten: dabei begrenzt nur WLED selbst</span></label>`}
    <label>Preset-Platz in WLED<input type="number" data-k="fallback_preset" min="1" max="250" value="${s.fallback_preset}"></label>
    <p class="muted small full">Nach einer Änderung unten „Prüfen“ und „Alle eigenen einrichten“, erst dann steht es in den Geräten.</p>`;
}

function saveSoll(ev) {
  const el = ev.target.closest("[data-k]");
  if (!el) return;
  const k = el.dataset.k;
  let v = el.type === "color" ? el.value : parseFloat(el.value);
  if (typeof v === "number" && Number.isNaN(v)) { renderSoll(); return; }
  if (k === "fallback_brightness") v /= 100;
  if (k === "fallback_preset") v = Math.round(v);
  saveSettings({ setup: { [k]: v } });
}

// ---------- Stand auf den Geräten ----------

async function fetchPlan(id) {
  try { plans.set(id, await api("GET", `/api/devices/${enc(id)}/setup`)); }
  catch (e) { plans.set(id, { device: id, error: e.message, items: [], warnings: [] }); }
  return plans.get(id);
}

async function checkAll() {
  const btn = $("#setupCheck");
  btn.disabled = true;
  btn.textContent = "Prüfe …";
  checkedAt = Date.now();
  try { await Promise.all(controllers().filter((d) => d.enabled).map((d) => fetchPlan(d.id))); }
  finally { btn.disabled = false; btn.textContent = "Prüfen"; }
  renderMatrix();
}

function renderMatrix() {
  if (!store.state) return;
  const devs = controllers();
  const box = $("#setupMatrix");
  if (!devs.length) { box.innerHTML = `<p class="muted small">Noch keine Geräte.</p>`; updateAllButton(); return; }
  if (!plans.size) { box.innerHTML = `<p class="muted small">Noch nicht geprüft. „Prüfen“ liest alle aktiven Geräte.</p>`; updateAllButton(); return; }
  const rows = devs.map((d) => {
    const p = plans.get(d.id);
    const name = `<td><button class="btn small link mono" data-show-dev="${esc(d.id)}" title="Reiter WLED dieses Geräts">${esc(d.id)}</button><small>${esc(d.type === null ? "fremd, ohne Typ" : d.name || d.type)}</small></td>`;
    if (!d.enabled) return `<tr class="off">${name}<td colspan="${COLS.length + 1}" class="muted small">deaktiviert</td></tr>`;
    if (!p) return `<tr>${name}<td colspan="${COLS.length + 1}" class="muted small">noch nicht geprüft</td></tr>`;
    if (p.error) return `<tr>${name}<td colspan="${COLS.length + 1}" class="bad small">nicht erreichbar: ${esc(p.error)}</td></tr>`;
    const cells = COLS.map(([k, label]) => {
      const i = p.items.find((x) => x.key === k);
      if (!i) return `<td class="c na" title="${esc(label)}">–</td>`;
      if (i.status === "ok") return `<td class="c ok" title="${esc(label)}: passt">✓</td>`;
      if (i.status === "missing") return `<td class="c na" title="${esc(i.label)}: nicht gefunden. ${esc(i.hint)}">?</td>`;
      return `<td class="c ne" title="${esc(i.label)}: ${esc(fmt(i.current))} → ${esc(fmt(i.target))}${i.hint ? ` · ${esc(i.hint)}` : ""}">≠${i.hint ? "!" : ""}</td>`;
    }).join("");
    const n = todo(p).length;
    const act = d.type === null ? `<button class="btn small" data-show-dev="${esc(d.id)}">einzeln ›</button>`
      : n ? `<button class="btn small" data-apply="${esc(d.id)}">Anwenden (${n})</button>`
        : p.items.some((i) => i.status === "change") ? `<button class="btn small" data-show-dev="${esc(d.id)}">einzeln ›</button>`
          : `<span class="ok mono">passt</span>`;
    return `<tr>${name}${cells}<td>${act}</td></tr>`;
  }).join("");
  const warns = devs.flatMap((d) => ((plans.get(d.id) || {}).warnings || []).map((w) => `<li><b class="mono">${esc(d.id)}</b>: ${esc(w)}</li>`));
  box.innerHTML = `<div class="gx-scroll"><table class="gx-table gx-mx">
      <thead><tr><th>Gerät</th>${COLS.map(([, l]) => `<th class="c">${esc(l)}</th>`).join("")}<th></th></tr></thead>
      <tbody>${rows}</tbody></table></div>
    ${warns.length ? `<ul class="gx-warns warnings">${warns.join("")}</ul>` : ""}`;
  updateAllButton();
}

function updateAllButton() {
  const ps = own().map((d) => plans.get(d.id)).filter((p) => p && !p.error);
  const withTodo = ps.filter((p) => todo(p).length);
  const n = withTodo.reduce((s, p) => s + todo(p).length, 0);
  $("#setupAll").textContent = plans.size && withTodo.length
    ? `Alle eigenen einrichten (${withTodo.length} Gerät${withTodo.length === 1 ? "" : "e"}, ${n} Punkt${n === 1 ? "" : "e"})`
    : "Alle eigenen einrichten";
}

async function applyTo(id, keys, reboot) {
  // reboot: null = das Programm entscheidet (nur wenn eine Einstellung erst nach dem Neustart wirkt)
  const r = await api("POST", `/api/devices/${enc(id)}/setup`, { keys, reboot });
  if (r.errors.length) throw new Error(r.errors.join(" · "));
  return r;
}

async function onMatrixClick(ev) {
  const show = ev.target.closest("[data-show-dev]");
  if (show) { emit("gx-select", { sel: `dev:${show.dataset.showDev}`, tab: "wled" }); return; }
  const b = ev.target.closest("[data-apply]");
  if (!b) return;
  const id = b.dataset.apply;
  b.disabled = true;
  try {
    const r = await applyTo(id, todo(plans.get(id)).map((i) => i.key), $("#setupAllReboot").checked ? true : null);
    toast(`${id}: ${r.applied.length} Einstellung(en) geschrieben${r.rebooted ? ", startet neu" : ""}`);
  } catch (e) { toast(`${id}: ${e.message}`, true); }
  await fetchPlan(id);
  renderMatrix();
}

async function setupAll() {
  if (!own().length) return toast("Keine eigenen Geräte (mit Typ) vorhanden", true);
  if (Date.now() - checkedAt > STALE_MS) await checkAll();
  const list = own().map((d) => plans.get(d.id)).filter((p) => p && !p.error && todo(p).length);
  if (!list.length) return toast("Alle eigenen Geräte passen schon");
  const n = list.reduce((s, p) => s + todo(p).length, 0);
  if (!confirm(`${n} Punkt${n === 1 ? "" : "e"} auf ${list.length} Gerät${list.length === 1 ? "" : "en"} in WLED schreiben?\n\n${list.map((p) =>
    `${p.device}: ${todo(p).map((i) => i.label.split(" (")[0]).join(", ")}`).join("\n")}`)) return;
  const reboot = $("#setupAllReboot").checked ? true : null;
  let ok = 0, restarted = 0;
  const errs = [];
  for (const p of list) {
    try {
      const r = await applyTo(p.device, todo(p).map((i) => i.key), reboot);
      ok++;
      if (r.rebooted) restarted++;
    } catch (e) { errs.push(`${p.device}: ${e.message}`); }
  }
  if (errs.length) toast(errs.join(" · "), true);
  else toast(`${ok} Geräte eingerichtet${restarted ? `, ${restarted} starten neu` : ""}`);
  await Promise.all(list.map((p) => fetchPlan(p.device)));
  renderMatrix();
}

// ---------- Reiter WLED eines Geräts: Soll-Werte ----------

async function loadPlan(id) {
  planDev = id;
  const box = $("#gxPlan");
  box.innerHTML = `<p class="muted small">Lese ${esc(id)} …</p>`;
  const p = await fetchPlan(id);
  if (planDev !== id) return;   // inzwischen anderes Gerät gewählt
  renderPlan(p);
  renderMatrix();
}

function renderPlan(p) {
  const box = $("#gxPlan");
  if (p.error) {
    box.innerHTML = `<p class="bad small">Nicht erreichbar: ${esc(p.error)}</p><button class="btn small" data-replan>Erneut versuchen</button>`;
    return;
  }
  const rows = p.items.map((i) => {
    let mark;
    if (i.status === "ok") mark = `<span class="ok" title="passt">✓</span>`;
    else if (i.status === "missing") mark = `<span class="muted" title="nicht in der Konfiguration gefunden">?</span>`;
    else mark = `<input type="checkbox" data-key="${esc(i.key)}" ${i.hint ? "" : "checked"} aria-label="${esc(i.label)} schreiben">`;
    const note = i.status === "missing" ? `Nicht gefunden. ${i.hint}` : [i.reboot && i.status === "change" ? "Gerät startet danach kurz neu" : "", i.hint].filter(Boolean).join(" · ");
    return `<tr class="${i.status === "change" ? "chg" : ""}"><td>${esc(i.label)}${note ? `<small class="${i.hint && i.status === "change" ? "warn" : "muted"}">${esc(note)}</small>` : ""}</td>
      <td class="mono ${i.status === "change" ? "ne" : ""}">${esc(fmt(i.current))}</td><td class="mono">${esc(fmt(i.target))}</td><td class="c">${mark}</td></tr>`;
  }).join("");
  box.innerHTML = `<p class="muted small">WLED ${esc(p.wled_version || "?")}. Angehakte Punkte werden geschrieben, danach wird erneut geprüft.</p>
    <div class="gx-scroll"><table class="gx-table gx-plan"><thead><tr><th>Punkt</th><th>auf dem Gerät</th><th>Soll</th><th class="c"></th></tr></thead>
      <tbody>${rows}</tbody></table></div>
    ${p.warnings.length ? `<ul class="gx-warns warnings">${p.warnings.map((w) => `<li>${esc(w)}</li>`).join("")}</ul>` : ""}
    <p class="muted small">Ausfall-Licht zieht ca. ${(p.fallback_ma / 1000).toFixed(2).replace(".", ",")} A.</p>
    <div class="row wrap">
      <button class="btn small primary" data-plan-apply>Anwenden</button>
      <label class="check small"><input type="checkbox" data-plan-reboot> danach auf jeden Fall neu starten</label>
      <span class="spacer"></span>
      <button class="btn small" data-replan>Erneut prüfen</button>
    </div>`;
  updatePlanButton();
}

function updatePlanButton() {
  const btn = $("#gxPlan [data-plan-apply]");
  if (!btn) return;
  const n = $$("#gxPlan [data-key]:checked").length;
  const reboot = $("#gxPlan [data-plan-reboot]").checked;
  btn.textContent = n ? `Anwenden (${n})` : reboot ? "Neu starten" : "Anwenden";
  btn.disabled = !n && !reboot;
}

async function onPlanClick(ev) {
  if (!planDev) return;
  if (ev.target.closest("[data-replan]")) { loadPlan(planDev); return; }
  const btn = ev.target.closest("[data-plan-apply]");
  if (!btn) return;
  const id = planDev;
  const keys = $$("#gxPlan [data-key]:checked").map((x) => x.dataset.key);
  const reboot = $("#gxPlan [data-plan-reboot]").checked;
  btn.disabled = true;
  try {
    if (keys.length) {
      const r = await applyTo(id, keys, reboot ? true : null);
      toast(`${id}: ${r.applied.length} Einstellung(en) geschrieben${r.rebooted ? ", startet neu" : ""}`);
    } else if (reboot) {
      await api("POST", `/api/devices/${enc(id)}/reboot`, {});
      toast(`${id} startet neu`);
    }
  } catch (e) { toast(e.message, true); }
  if (planDev === id) loadPlan(id);
}

// ---------- Farbabgleich ----------

function calValues() {
  return { color: $("#calColor").value, brightness: parseFloat($("#calBright").value) };
}

function renderCalibration() {
  const box = $("#calDevices");
  // Segmente erben den Farbabgleich ihres Geräts (gleiche LEDs)
  box.innerHTML = controllers().map(calRowHtml).join("") || `<p class="muted small">Noch keine Geräte.</p>`;
  bindCalRows(box);
}
