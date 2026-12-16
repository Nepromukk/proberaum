// Geräte › Für alle Geräte: Netz & Suche (finden, von Hand hinzufügen, Latenz), Strom & Netzteile,
// Typen & Ausgabe. Felder speichern beim Verlassen. WLED-Einrichtung und Farbabgleich stehen in setup.js.

import { $, $$, api, emit, esc, fmtA, icon, on, openForm, renderWhenIdle, saveSettings, store, toast, typeName } from "./core.js";

let lastFound = [];
const SHAPES = [["line", "Linie (Röhre)"], ["point", "Punkt (Fackel)"], ["matrix", "Fläche (Vorhang)"], ["cylinder", "Zylinder (Topf)"]];

export function initDevTools() {
  on("state", () => {
    renderAddTypes();
    renderWhenIdle($("#psus"), renderPsus);
    renderWhenIdle($("#powerBase"), renderPowerBase);
    renderWhenIdle($("#typesCard"), renderTypes);
    renderWhenIdle($("#outputFields"), renderOutput);
  });
  on("live", applyPsuLive);

  // Netz & Suche
  $("#discoverMdns").addEventListener("click", () => discover("mdns"));
  $("#discoverScan").addEventListener("click", () => discover("scan"));
  $("#discoverResult").addEventListener("click", onFoundClick);
  $("#addForm").addEventListener("submit", addByHand);
  $("#addId").addEventListener("input", guessType);
  $("#addType").addEventListener("change", () => { $("#addType").dataset.touched = "1"; });
  $("#measureLatency").addEventListener("click", measureLatency);
  $("#latencyResult").addEventListener("click", applyLookahead);

  // Strom
  $("#addPsu").addEventListener("click", () => psuForm(null, true));
  $("#psus").addEventListener("click", onPsuClick);
  $("#psus").addEventListener("change", async (ev) => {
    const s = ev.target.closest("[data-psu-of]");
    if (!s) return;
    try {
      await api("PUT", `/api/devices/${encodeURIComponent(s.dataset.psuOf)}`, { psu: s.value || null });
      toast("Gespeichert");
    } catch (e) { toast(e.message, true); }
  });
  $("#powerBase").addEventListener("change", savePowerBase);

  // Typen & Ausgabe
  $("#typesCard").addEventListener("change", onTypesChange);
  $("#typesCard").addEventListener("click", onTypesClick);
  $("#typesJsonSave").addEventListener("click", saveTypesJson);
  $("#outputFields").addEventListener("change", saveOutput);
}

// ---------- Netz & Suche ----------

async function discover(mode) {
  const box = $("#discoverResult");
  box.classList.remove("hidden");
  box.innerHTML = `<span class="muted">${mode === "scan" ? "Scanne Netz …" : "Suche per mDNS …"}</span>`;
  $$("#discoverMdns, #discoverScan").forEach((b) => { b.disabled = true; });
  try {
    lastFound = await api("POST", "/api/discover", { mode, cidr: $("#scanCidr").value.trim() || null });
    renderFound();
  } catch (e) {
    box.innerHTML = `<span class="error">${esc(e.message)}</span>`;
  } finally {
    $$("#discoverMdns, #discoverScan").forEach((b) => { b.disabled = false; });
  }
}

function renderFound() {
  const box = $("#discoverResult");
  if (!lastFound.length) {
    box.innerHTML = `<span class="muted">Nichts gefunden. Tipp: Bei mDNS-Problemen „Netz scannen“ mit dem Subnetz des Licht-WLANs probieren.</span>
      <button class="btn small" data-close>Schließen</button>`;
    return;
  }
  const fresh = lastFound.filter((f) => !f.known_as);
  box.innerHTML = lastFound.map((f, i) => `
    <div class="found">
      <div><b class="mono">${esc(f.device.id)}</b>${f.device.name ? ` <span class="small">${esc(f.device.name)}</span>` : ""}
        <span class="muted small">${esc(f.device.host)} · ${f.device.pixel_count} px · ${esc(typeName(f.device.type))}${f.device.current_limit_a ? ` · WLED-Stromgrenze ${f.device.current_limit_a} A` : ""} · WLED ${esc(f.wled_version || "?")}</span></div>
      ${f.known_as ? `<button class="btn small" data-show="${esc(f.known_as)}">bekannt als ${esc(f.known_as)} ›</button>` : `<button class="btn small primary" data-take="${i}">Übernehmen</button>`}
    </div>`).join("") + `
    <div class="row wrap end">
      <span class="muted small">Übernehmen legt das Gerät an und öffnet es gleich rechts zum Prüfen.</span>
      ${fresh.length > 1 ? `<button class="btn small primary" data-take-all>Alle ${fresh.length} neuen übernehmen</button>` : ""}
      <button class="btn small" data-close>Schließen</button>
    </div>`;
}

async function onFoundClick(ev) {
  if (ev.target.closest("[data-close]")) { $("#discoverResult").classList.add("hidden"); return; }
  const show = ev.target.closest("[data-show]");
  if (show) { emit("gx-select", { sel: `dev:${show.dataset.show}` }); return; }
  const take = ev.target.closest("[data-take]");
  if (take) {
    const f = lastFound[+take.dataset.take];
    try {
      await api("POST", "/api/devices", f.device);
      f.known_as = f.device.id;
      toast(`${f.device.id} hinzugefügt`);
      renderFound();
      emit("gx-select", { sel: `dev:${f.device.id}`, tab: "programm" });
    } catch (e) { toast(`${f.device.id}: ${e.message}`, true); }
    return;
  }
  if (ev.target.closest("[data-take-all]")) {
    let ok = 0;
    for (const f of lastFound.filter((x) => !x.known_as)) {
      try { await api("POST", "/api/devices", f.device); ok++; f.known_as = f.device.id; }
      catch (e) { toast(`${f.device.id}: ${e.message}`, true); }
    }
    toast(`${ok} Geräte übernommen. Netzteile noch zuordnen (Strom & Netzteile)!`);
    renderFound();
  }
}

function renderAddTypes() {
  const sel = $("#addType");
  const cur = sel.value;
  sel.innerHTML = `<option value="">ohne Typ (z. B. Leihgerät)</option>` + Object.entries(store.state.settings.device_types)
    .map(([k, t]) => `<option value="${esc(k)}">${esc(t.name)}</option>`).join("");
  sel.value = cur;
}

/** Namensschema: aus adegan-1xx gleich Typ und Pixelzahl vorschlagen, solange der Typ nicht von Hand gewählt ist. */
function guessType(ev) {
  const s = store.state.settings;
  if (!s.naming.enabled || $("#addType").dataset.touched) return;
  const m = ev.target.value.trim().match(new RegExp(`^${s.naming.prefix}-(\\d)\\d+$`, "i"));
  const hit = m && Object.entries(s.device_types).find(([, t]) => t.digit === +m[1]);
  $("#addType").value = hit ? hit[0] : "";
  if (hit && hit[1].default_pixels) $("#addPixels").value = hit[1].default_pixels;
}

async function addByHand(ev) {
  ev.preventDefault();
  const f = new FormData(ev.target);
  const body = { id: f.get("id").trim(), host: f.get("host").trim(), pixel_count: parseInt(f.get("pixel_count"), 10),
    type: f.get("type") || null, enabled: true };
  $("#addError").textContent = "";
  try {
    await api("POST", "/api/devices", body);
    toast(`${body.id} hinzugefügt`);
    ev.target.reset();
    delete $("#addType").dataset.touched;
    emit("gx-select", { sel: `dev:${body.id}`, tab: "programm" });
  } catch (e) { $("#addError").textContent = e.message; }
}

// ---------- Latenz ----------

const RATING = { gut: ["ok", "gut"], mittel: ["warn", "mittel"], schlecht: ["bad", "schlecht"], offline: ["bad", "keine Antwort"] };
const ms = (v) => `${String(v).replace(".", ",")} ms`;
let lastLatency = null;

async function measureLatency() {
  const btn = $("#measureLatency");
  btn.disabled = true;
  btn.textContent = "Messe …";
  let r;
  try { r = await api("POST", "/api/latency", {}); }
  catch (e) { toast(e.message, true); return; }
  finally { btn.disabled = false; btn.textContent = "Latenz messen"; }
  if (!Object.keys(r.devices).length) return toast("Keine aktiven Geräte", true);
  lastLatency = r;
  store.latency = { devices: r.devices, at: new Date() };
  renderLatency();
  emit("latency");
}

function renderLatency() {
  const r = lastLatency;
  const rows = Object.entries(r.devices).map(([id, d]) => {
    const [tone, word] = RATING[d.rating] || ["", d.rating];
    return `<tr><td><button class="btn small link mono" data-show-dev="${esc(id)}">${esc(id)}</button></td>
      <td class="mono">${d.ok ? ms(d.median_ms) : "–"}</td><td class="mono">${d.ok ? ms(d.p90_ms) : "–"}</td>
      <td class="mono">${d.lost ? `${d.lost}/${d.count}` : "–"}</td>
      <td class="mono">${d.wifi_signal != null ? `${d.wifi_signal} %` : "–"}</td>
      <td><span class="badge ${tone}">${esc(word)}</span>${d.hint ? `<small class="muted">${esc(d.hint)}</small>` : ""}</td></tr>`;
  }).join("");
  const at = store.latency.at.toLocaleTimeString("de-DE", { hour: "2-digit", minute: "2-digit" });
  $("#latencyResult").innerHTML = `<div class="gx-scroll"><table class="gx-table">
      <thead><tr><th>Gerät</th><th>Median</th><th>Ausreißer bis</th><th>verloren</th><th>WLAN</th><th>Bewertung · ${at}</th></tr></thead>
      <tbody>${rows}</tbody></table></div>
    ${r.suggest_ms !== null ? `<div class="row wrap gx-lookahead">
      <span>Licht-Vorlauf auf <b class="mono">${r.suggest_ms} ms</b> setzen (bisher ${r.current_ms} ms) <span class="tag-pc">dieser Rechner</span></span>
      <button class="btn small primary" data-apply-lookahead ${r.suggest_ms === r.current_ms ? "disabled" : ""}>Übernehmen</button>
      <span class="muted small">Startwert, Feinabstimmung in Audio › Eingang.</span></div>` : ""}`;
}

async function applyLookahead(ev) {
  const dev = ev.target.closest("[data-show-dev]");
  if (dev) { emit("gx-select", { sel: `dev:${dev.dataset.showDev}`, tab: "status" }); return; }
  if (!ev.target.closest("[data-apply-lookahead]") || !lastLatency) return;
  const v = lastLatency.suggest_ms;
  if (await saveSettings({ audio: { latency_comp_ms: v } }, `Licht-Vorlauf: ${v} ms`)) {
    lastLatency.current_ms = v;
    renderLatency();
  }
}

// ---------- Strom & Netzteile ----------

function renderPsus() {
  const st = store.state;
  const box = $("#psus");
  const own = st.devices.filter((d) => !d.controller);
  const psuOpts = (cur) => `<option value="">keins</option>` + st.psus.map((p) =>
    `<option value="${esc(p.id)}" ${p.id === cur ? "selected" : ""}>${esc(p.id)}</option>`).join("");
  const cards = st.psus.map((p) => {
    const devs = own.filter((d) => d.psu === p.id);
    const limitSum = devs.reduce((s, d) => s + d.limit_a, 0);
    return `<div class="gx-psu" data-psu="${esc(p.id)}">
      <div class="row between"><b class="mono">${esc(p.id)}</b><span class="muted small">${esc(p.name || "")}</span></div>
      <div class="muted small">${p.voltage} V · ${p.rated_current_a} A Nennstrom · nutzbar ${Math.round(p.budget_factor * 100)} % = ${p.budget_a.toFixed(1)} A</div>
      <div class="row between"><span class="mono gx-big"><span data-ma>–</span> <small>/ ${p.budget_a.toFixed(1)} A</small></span><span data-badges></span></div>
      <div class="meter" data-meter><i></i></div>
      ${devs.map((d) => `<label class="gx-psu-dev"><span class="mono">${esc(d.id)}</span><select data-psu-of="${esc(d.id)}" aria-label="Netzteil von ${esc(d.id)}">${psuOpts(d.psu)}</select></label>`).join("")
        || `<span class="muted small">noch kein Gerät</span>`}
      ${devs.length ? `<span class="muted small">Grenzen Σ ${limitSum.toFixed(1)} A</span>` : ""}
      <div class="row end"><button class="btn small" data-act="edit">Bearbeiten</button>
        <button class="btn small icon danger" data-act="delete" title="Netzteil entfernen" aria-label="Netzteil ${esc(p.id)} entfernen">${icon("trash-2")}</button></div>
    </div>`;
  }).join("");
  const free = own.filter((d) => !d.psu);
  box.innerHTML = (cards ? `<div class="gx-psus">${cards}</div>` : `<p class="muted">Noch keine Netzteile. Ohne Netzteil-Zuordnung gilt nur die Grenze pro Gerät.</p>`)
    + (free.length && st.psus.length ? `<div class="gx-free"><span class="muted small">Ohne Netzteil (nur Grenze pro Gerät):</span>
      ${free.map((d) => `<label class="gx-psu-dev"><span class="mono">${esc(d.id)}</span><select data-psu-of="${esc(d.id)}" aria-label="Netzteil von ${esc(d.id)}">${psuOpts(null)}</select></label>`).join("")}</div>` : "");
  if (store.live) applyPsuLive(store.live);
}

function applyPsuLive(l) {
  const st = store.state;
  if (!l || !st || $("#gxt-strom").hidden) return;
  const power = (l.engine && l.engine.power) || { psus: {} };
  for (const psu of st.psus) {
    const el = $(`#psus [data-psu="${CSS.escape(psu.id)}"]`);
    if (!el) continue;
    const p = power.psus[psu.id];
    const meter = $("[data-meter]", el);
    if (!p) { $("[data-ma]", el).textContent = "–"; continue; }
    $("[data-ma]", el).textContent = fmtA(p.ma);
    $("i", meter).style.width = Math.min(100, (p.ma / (psu.budget_a * 1000)) * 100) + "%";
    meter.classList.toggle("limited", p.factor < 0.999);
    meter.classList.toggle("warn", !!p.warn);
    const b = p.factor < 0.999 ? `<span class="badge warn">begrenzt ${Math.round(p.factor * 100)} %</span>` : "";
    if ($("[data-badges]", el).innerHTML !== b) $("[data-badges]", el).innerHTML = b;
  }
}

async function onPsuClick(ev) {
  const btn = ev.target.closest("[data-act]");
  if (!btn) return;
  const id = btn.closest("[data-psu]").dataset.psu;
  const psu = store.state.psus.find((p) => p.id === id);
  if (btn.dataset.act === "edit") psuForm(psu, false);
  if (btn.dataset.act === "delete" && confirm(`Netzteil ${id} entfernen? Die Geräte daran verlieren die Zuordnung.`)) {
    try { await api("DELETE", `/api/psus/${encodeURIComponent(id)}`); toast(`${id} entfernt`); }
    catch (e) { toast(e.message, true); }
  }
}

function psuForm(psu, isNew) {
  const st = store.state;
  const n = st.psus.length + 1;
  const p = psu || { id: `nt-${String(n).padStart(2, "0")}`, name: "Mean Well LRS-50-5", voltage: 5,
    rated_current_a: 10, budget_factor: st.settings.power.psu_budget_factor };
  openForm(isNew ? "Netzteil hinzufügen" : `Netzteil ${p.id} bearbeiten`, [
    { name: "id", label: "ID", value: p.id, required: true },
    { name: "name", label: "Bezeichnung", value: p.name },
    { name: "voltage", label: "Spannung (V)", type: "number", step: 0.1, value: p.voltage },
    { name: "rated_current_a", label: "Nennstrom (A)", type: "number", step: 0.1, value: p.rated_current_a, required: true },
    { name: "budget_pct", label: "Nutzbar (% der Nennleistung)", type: "number", step: 1, min: 1, max: 100,
      value: Math.round(p.budget_factor * 100) },
  ], async (v) => {
    const body = { id: v.id.trim(), name: v.name.trim(), voltage: parseFloat(v.voltage),
      rated_current_a: parseFloat(v.rated_current_a), budget_factor: parseFloat(v.budget_pct) / 100 };
    if (isNew) await api("POST", "/api/psus", body);
    else await api("PUT", `/api/psus/${encodeURIComponent(p.id)}`, body);
    toast(`Netzteil ${body.id} gespeichert`);
  });
}

const POWER = [
  ["ma_per_channel", "Strom pro Kanal bei 255", "mA", 0.5, 1, "WS2812B: ca. 20 mA, also 60 mA bei Weiß"],
  ["idle_ma_per_led", "Ruhestrom pro LED", "mA", 0.1, 1, "fließt auch bei Schwarz"],
  ["default_current_limit_a", "Standard-Grenze pro Gerät", "A", 0.1, 1, "wenn weder Gerät noch Typ eine eigene haben"],
  ["psu_budget_factor", "Neue Netzteile: nutzbar", "%", 1, 100, "Vorschlag beim Anlegen eines Netzteils"],
  ["warn_ratio", "Warnung ab Anteil begrenzter Bilder", "%", 1, 100, "„oft begrenzt“ in den letzten ~10 s"],
];

function renderPowerBase() {
  const p = store.state.settings.power;
  $("#powerBase").innerHTML = POWER.map(([k, label, unit, step, mul, hint]) => {
    const v = mul === 100 ? Math.round(p[k] * 100) : p[k];
    return `<label>${esc(label)} (${unit})<input type="number" data-k="${k}" step="${step}" min="0" ${mul === 100 ? 'max="100"' : ""} value="${v}"><span class="hint">${esc(hint)}</span></label>`;
  }).join("");
}

function savePowerBase(ev) {
  const el = ev.target.closest("[data-k]");
  if (!el) return;
  const def = POWER.find((x) => x[0] === el.dataset.k);
  const v = parseFloat(el.value);
  if (Number.isNaN(v)) { renderPowerBase(); return; }
  saveSettings({ power: { [def[0]]: def[4] === 100 ? v / 100 : v } });
}

// ---------- Typen & Ausgabe ----------

function renderTypes() {
  const s = store.state.settings;
  const used = new Set(store.state.devices.map((d) => d.type).filter(Boolean));
  const num = (k, field, v, step, attrs = "") =>
    `<input type="number" data-t="${esc(k)}" data-field="${field}" value="${v ?? ""}" step="${step}" ${attrs} aria-label="${field}">`;
  const rows = Object.entries(s.device_types).map(([k, t]) => `<tr data-type="${esc(k)}">
      <td>${used.has(k) ? `<span class="mono" title="Wird von Geräten verwendet, die ID bleibt fest">${esc(k)}</span>`
        : `<input class="mono" data-t="${esc(k)}" data-field="key" value="${esc(k)}" aria-label="Typ-ID" spellcheck="false">`}</td>
      <td><input data-t="${esc(k)}" data-field="name" value="${esc(t.name)}" aria-label="Name"></td>
      <td>${num(k, "digit", t.digit, 1, 'min="0" max="9" class="gx-n1"')}</td>
      <td><select data-t="${esc(k)}" data-field="shape" aria-label="Form">${SHAPES.map(([v, l]) => `<option value="${v}" ${v === t.shape ? "selected" : ""}>${l}</option>`).join("")}</select></td>
      <td>${num(k, "default_pixels", t.default_pixels, 1, 'min="1"')}</td>
      <td>${num(k, "current_limit_a", t.current_limit_a, 0.1, 'min="0.1"')}</td>
      <td>${num(k, "max_brightness", t.max_brightness == null ? "" : Math.round(t.max_brightness * 100), 1, 'min="0" max="100"')}</td>
      <td>${num(k, "length_m", t.length_m, 0.01, 'min="0.01"')}</td>
      <td>${used.has(k) ? `<span class="muted small">${[...store.state.devices].filter((d) => d.type === k).length} Geräte</span>`
        : `<button class="btn small icon danger" data-del-type="${esc(k)}" title="Typ löschen" aria-label="Typ ${esc(t.name)} löschen">${icon("trash-2")}</button>`}</td>
    </tr>`).join("");
  $("#typesTable").innerHTML = `<div class="gx-scroll"><table class="gx-table gx-types">
      <thead><tr><th>Typ-ID</th><th>Name</th><th title="Ziffer im Namensschema, z. B. 1 für adegan-1xx">Ziffer</th><th>Form</th><th>Pixel</th><th>Grenze A</th><th>Hell. max %</th><th>Länge m</th><th></th></tr></thead>
      <tbody>${rows}</tbody></table></div>
    <div class="row wrap"><button class="btn small" data-add-type>${icon("plus")}Typ</button>
      <span class="muted small">Leere Felder = kein Standard. Ziffer: Typ wird bei der Suche am Hostnamen erkannt.</span></div>`;
  $("#namingFields").innerHTML = `
    <label class="check"><input type="checkbox" data-naming="enabled" ${s.naming.enabled ? "checked" : ""}> Namensschema für eigene Geräte nutzen</label>
    <label>Präfix<input data-naming="prefix" value="${esc(s.naming.prefix)}" spellcheck="false"><span class="hint">Hostname &lt;Präfix&gt;-&lt;Ziffer&gt;&lt;Nr&gt;, z. B. ${esc(s.naming.prefix)}-101 → Typ mit Ziffer 1</span></label>`;
  const box = $("#typesJson");
  if (document.activeElement !== box) box.value = JSON.stringify(s.device_types, null, 2);
}

function typesCopy() { return structuredClone(store.state.settings.device_types); }

async function saveTypes(types) {
  if (await saveSettings({ device_types: types })) return true;
  return false;
}

async function onTypesChange(ev) {
  const nm = ev.target.closest("[data-naming]");
  if (nm) {
    const k = nm.dataset.naming;
    saveSettings({ naming: { [k]: k === "enabled" ? nm.checked : nm.value.trim() } });
    return;
  }
  const el = ev.target.closest("[data-t]");
  if (!el) return;
  const types = typesCopy();
  const k = el.dataset.t;
  const f = el.dataset.field;
  const t = types[k];
  if (!t) return;
  const v = el.value.trim();
  if (f === "key") {
    if (!/^[a-z0-9_-]{1,40}$/i.test(v)) { toast("Typ-ID: nur Buchstaben, Ziffern, - und _", true); el.value = k; return; }
    if (v === k) return;
    if (types[v]) { toast(`Typ ${v} gibt es schon`, true); el.value = k; return; }
    const out = {};
    for (const [kk, tt] of Object.entries(types)) out[kk === k ? v : kk] = tt;   // Reihenfolge behalten
    await saveTypes(out);
    return;
  }
  if (f === "name") { if (!v) { el.value = t.name; return; } t.name = v; }
  else if (f === "shape") t.shape = v;
  else if (f === "max_brightness") t.max_brightness = v === "" ? null : Math.min(100, Math.max(0, parseFloat(v))) / 100;
  else if (["digit", "default_pixels"].includes(f)) t[f] = v === "" ? null : parseInt(v, 10);
  else t[f] = v === "" ? null : parseFloat(v);
  await saveTypes(types);
}

async function onTypesClick(ev) {
  if (ev.target.closest("[data-add-type]")) {
    const types = typesCopy();
    let n = 1;
    while (types[`typ${n}`]) n++;
    types[`typ${n}`] = { name: `Neuer Typ ${n}`, shape: "point" };
    await saveTypes(types);
    return;
  }
  const del = ev.target.closest("[data-del-type]");
  if (del) {
    const types = typesCopy();
    if (!confirm(`Typ „${types[del.dataset.delType].name}“ löschen?`)) return;
    delete types[del.dataset.delType];
    await saveTypes(types);
  }
}

async function saveTypesJson() {
  let types;
  try { types = JSON.parse($("#typesJson").value); }
  catch { toast("Gerätetypen: kein gültiges JSON", true); return; }
  if (!types || typeof types !== "object" || Array.isArray(types)) { toast("Gerätetypen: ein Objekt erwartet", true); return; }
  if (await saveTypes(types)) $("#typesJson").blur();
}

const OUTPUT = [
  ["fps", "Bildrate Ausgabe (Bilder/s)", 'min="10" max="60" step="1"', "Mehr als 60 zeigt WLED nicht an"],
  ["gamma", "Gamma", 'min="1" max="3" step="0.1"', "1 = aus. 2,2 = Helligkeitsstufen wirken gleichmäßig, dunkle Töne bleiben sauber"],
  ["status_interval_s", "Statusabfrage alle (s)", 'min="2" step="1"', "Wie oft das Programm fragt, ob die Geräte erreichbar sind"],
];

function renderOutput() {
  const s = store.state.settings;
  const val = { fps: s.fps, gamma: s.color.gamma, status_interval_s: s.status_interval_s };
  $("#outputFields").innerHTML = OUTPUT.map(([k, label, attrs, hint]) =>
    `<label>${esc(label)}<input type="number" data-k="${k}" ${attrs} value="${val[k]}"><span class="hint">${esc(hint)}</span></label>`).join("");
}

function saveOutput(ev) {
  const el = ev.target.closest("[data-k]");
  if (!el) return;
  const v = parseFloat(el.value);
  if (Number.isNaN(v)) { renderOutput(); return; }
  const k = el.dataset.k;
  saveSettings(k === "gamma" ? { color: { gamma: v } } : { [k]: k === "fps" ? Math.round(v) : v });
}
