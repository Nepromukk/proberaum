"use strict";

// ---------- Hilfsfunktionen ----------

const $ = (sel, el = document) => el.querySelector(sel);
const $$ = (sel, el = document) => [...el.querySelectorAll(sel)];
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) =>
  ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fmtA = (ma) => (ma / 1000).toFixed(2);

let state = null;       // Antwort von /api/state
let live = null;        // letzter Live-Status
let ws = null;
let wsSeq = 0;
const strips = new Map(); // Geräte-ID → {ctx, img}

async function api(method, url, body) {
  const r = await fetch(url, {
    method,
    headers: body !== undefined ? { "Content-Type": "application/json" } : {},
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  if (r.status === 204) return null;
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.error || `HTTP ${r.status}`);
  return data;
}

let toastTimer = null;
function toast(msg, isError = false) {
  const t = $("#toast");
  t.textContent = msg;
  t.className = "toast" + (isError ? " err" : "");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => t.classList.add("hidden"), isError ? 6000 : 2500);
}

// Alle Bedienungen laufen über benannte Aktionen (später auch MIDI)
function action(name, params = {}) {
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({ t: "action", id: ++wsSeq, name, params }));
  } else {
    api("POST", `/api/action/${name}`, params).catch((e) => toast(e.message, true));
  }
}

function typeName(t) {
  if (t === null || t === undefined || t === "") return "ohne Typ";
  const dt = state.settings.device_types[t];
  return dt ? dt.name : t;
}

// ---------- Verbindung ----------

function connect() {
  const proto = location.protocol === "https:" ? "wss" : "ws";
  ws = new WebSocket(`${proto}://${location.host}/ws`);
  ws.onopen = () => { $("#conn").className = "dot on"; loadState(); };
  ws.onclose = () => { $("#conn").className = "dot"; setTimeout(connect, 1500); };
  ws.onmessage = (ev) => {
    const m = JSON.parse(ev.data);
    if (m.t === "frames") drawFrames(m.d);
    else if (m.t === "live") applyLive(m.d);
    else if (m.t === "config") loadState();
    else if (m.t === "result" && !m.ok) toast(m.error, true);
  };
}

async function loadState() {
  try {
    state = await api("GET", "/api/state");
  } catch (e) {
    toast("Zustand nicht geladen: " + e.message, true);
    return;
  }
  live = state.live;  // vor renderTest: aktive Zuweisungen vorbelegen
  renderTest();
  renderDevices();
  renderPsus();
  renderSettings();
  applyLive(state.live);
  if (!$("#scanCidr").value && state.subnet_guess) $("#scanCidr").value = state.subnet_guess;
}

// ---------- Kopfzeile ----------

let masterDragging = false;
let masterTimer = null;
const masterEl = $("#master");
masterEl.addEventListener("pointerdown", () => { masterDragging = true; });
masterEl.addEventListener("pointerup", () => setTimeout(() => { masterDragging = false; }, 400));
masterEl.addEventListener("input", () => {
  $("#masterVal").textContent = Math.round(masterEl.value * 100) + " %";
  if (masterTimer) return;
  masterTimer = setTimeout(() => {   // höchstens ~25 Befehle pro Sekunde
    masterTimer = null;
    action("master.set", { value: parseFloat(masterEl.value) });
  }, 40);
});
$("#output").addEventListener("change", (e) => action("output.set", { on: e.target.checked }));
$("#blackout").addEventListener("click", () => action("blackout.toggle"));

function applyLive(l) {
  if (!l || !state) return;
  live = l;
  const eng = l.engine || {};
  const rt = eng.runtime || {};
  $("#fps").textContent = eng.fps !== undefined ? `${Math.round(eng.fps)} / ${eng.fps_target} fps` : "– fps";
  if (!masterDragging && rt.master !== undefined) {
    masterEl.value = rt.master;
    $("#masterVal").textContent = Math.round(rt.master * 100) + " %";
  }
  if (rt.output !== undefined) $("#output").checked = rt.output;
  $("#blackout").classList.toggle("active", !!rt.blackout);
  renderAssignments(rt.assignments || {});

  const power = eng.power || { devices: {}, psus: {} };
  for (const d of state.devices) {
    const el = $(`[data-dev="${CSS.escape(d.id)}"]`);
    if (!el) continue;
    const st = (l.devices || {})[d.id];
    const dot = $("[data-st]", el);
    const info = $("[data-info]", el);
    const badges = [];
    if (!st) {
      dot.className = "dot off"; info.textContent = "noch nicht geprüft";
    } else if (st.online) {
      dot.className = st.pixel_mismatch ? "dot warn" : "dot on";
      const parts = [`WLED ${st.version}`];
      if (st.wifi_signal !== undefined && st.wifi_signal !== null) parts.push(`WLAN ${st.wifi_signal} %`);
      info.textContent = parts.join(" · ");
      if (st.live) badges.push('<span class="badge">empfängt</span>');
      if (st.pixel_mismatch) badges.push(`<span class="badge bad" title="Pixelanzahl in WLED weicht ab">WLED: ${st.leds} px</span>`);
    } else {
      dot.className = "dot"; info.textContent = st.error ? "offline · " + st.error.slice(0, 60) : "offline";
    }
    const p = power.devices[d.id];
    const meter = $("[data-meter]", el);
    if (p) {
      $("[data-ma]", el).textContent = fmtA(p.ma);
      $("i", meter).style.width = Math.min(100, (p.ma / (d.limit_a * 1000)) * 100) + "%";
      meter.classList.toggle("limited", p.factor < 0.999);
      meter.classList.toggle("warn", !!p.warn);
      if (p.factor < 0.999) badges.push(`<span class="badge warn" title="Helligkeit wird gesenkt">begrenzt ${Math.round(p.factor * 100)} %</span>`);
      if (p.warn) badges.push('<span class="badge bad" title="Wird häufig begrenzt">oft begrenzt</span>');
    }
    $("[data-badges]", el).innerHTML = badges.join("");
  }
  for (const psu of state.psus) {
    const el = $(`[data-psu="${CSS.escape(psu.id)}"]`);
    if (!el) continue;
    const p = power.psus[psu.id];
    const meter = $("[data-meter]", el);
    if (!p) { $("[data-ma]", el).textContent = "–"; continue; }
    $("[data-ma]", el).textContent = fmtA(p.ma);
    $("i", meter).style.width = Math.min(100, (p.ma / (psu.budget_a * 1000)) * 100) + "%";
    meter.classList.toggle("limited", p.factor < 0.999);
    meter.classList.toggle("warn", !!p.warn);
    $("[data-badges]", el).innerHTML = p.factor < 0.999
      ? `<span class="badge warn">begrenzt ${Math.round(p.factor * 100)} %</span>` : "";
  }
}

// ---------- Vorschau ----------

function drawFrames(frames) {
  for (const [id, b64] of Object.entries(frames)) {
    const s = strips.get(id);
    if (!s) continue;
    const bin = atob(b64);
    const px = s.img.data;
    const n = Math.min(bin.length / 3, s.img.width);
    for (let i = 0; i < n; i++) {
      px[i * 4] = bin.charCodeAt(i * 3);
      px[i * 4 + 1] = bin.charCodeAt(i * 3 + 1);
      px[i * 4 + 2] = bin.charCodeAt(i * 3 + 2);
      px[i * 4 + 3] = 255;
    }
    s.ctx.putImageData(s.img, 0, 0);
  }
}

// ---------- Testeffekt ----------

function renderTest() {
  const tSel = $("#testTarget");
  const prevTarget = tSel.value || "*";
  const groups = [...new Set(state.devices.flatMap((d) => d.groups))].sort();
  tSel.innerHTML =
    `<option value="*">Alle Geräte</option>` +
    groups.map((g) => `<option value="group:${esc(g)}">Gruppe: ${esc(g)}</option>`).join("") +
    state.devices.map((d) => `<option value="${esc(d.id)}">${esc(d.id)}${d.name ? " · " + esc(d.name) : ""}</option>`).join("");
  tSel.value = [...tSel.options].some((o) => o.value === prevTarget) ? prevTarget : "*";

  const eSel = $("#testEffect");
  const prevEffect = eSel.value;
  eSel.innerHTML = state.effects.map((e) => `<option value="${e.id}">${esc(e.label)}</option>`).join("");
  if (prevEffect) eSel.value = prevEffect;
  loadTargetAssignment();
}

function currentAssignments() {
  return ((live && live.engine && live.engine.runtime) || {}).assignments || {};
}

function loadTargetAssignment() {
  const a = currentAssignments()[$("#testTarget").value];
  if (a) $("#testEffect").value = a.effect;
  renderTestParams(a ? a.values : null);
}

function renderTestParams(values) {
  const eff = state.effects.find((e) => e.id === $("#testEffect").value);
  const box = $("#testParams");
  box.innerHTML = "";
  if (!eff) return;
  for (const p of eff.params) {
    const v = values && values[p.name] !== undefined ? values[p.name] : p.default;
    const label = document.createElement("label");
    if (p.kind === "color") {
      label.innerHTML = `${esc(p.label)} <input type="color" data-param="${p.name}" value="${esc(v)}">`;
    } else {
      label.innerHTML = `${esc(p.label)} <input type="range" data-param="${p.name}" min="${p.min}" max="${p.max}" step="${p.step}" value="${v}"><span class="readout">${v}</span>`;
      const input = $("input", label);
      input.addEventListener("input", () => { $(".readout", label).textContent = input.value; });
    }
    box.appendChild(label);
  }
}

function collectTestValues() {
  const values = {};
  for (const input of $$("[data-param]", $("#testParams"))) {
    values[input.dataset.param] = input.type === "color" ? input.value : parseFloat(input.value);
  }
  return values;
}

$("#testTarget").addEventListener("change", loadTargetAssignment);
$("#testEffect").addEventListener("change", () => renderTestParams(null));
$("#testApply").addEventListener("click", () => {
  action("test.set", { target: $("#testTarget").value, effect: $("#testEffect").value, values: collectTestValues() });
});
// Änderungen an Reglern direkt übernehmen, wenn der Effekt schon aktiv ist
$("#testParams").addEventListener("change", () => {
  const a = currentAssignments()[$("#testTarget").value];
  if (a && a.effect === $("#testEffect").value) $("#testApply").click();
});

function renderAssignments(assign) {
  const label = (target) => target === "*" ? "Alle" : target.startsWith("group:") ? "Gruppe " + target.slice(6) : target;
  const effName = (id) => (state.effects.find((e) => e.id === id) || { label: id }).label;
  const parts = Object.entries(assign).map(([t, a]) => `${esc(label(t))}: ${esc(effName(a.effect))}`);
  $("#assignments").innerHTML = parts.length ? "Aktiv: " + parts.join(" · ") : "";
}

// ---------- Geräte ----------

function renderDevices() {
  const box = $("#devices");
  strips.clear();
  if (!state.devices.length) {
    box.innerHTML = `<p class="muted">Noch keine Geräte. Über „Suchen" oder „Netz scannen" finden oder von Hand hinzufügen.</p>`;
    return;
  }
  const psuName = (id) => { const p = state.psus.find((x) => x.id === id); return p ? (p.name || p.id) : null; };
  box.innerHTML = `<div class="list">${state.devices.map((d) => `
    <div class="item ${d.enabled ? "" : "disabled"}" data-dev="${esc(d.id)}">
      <div class="item-main">
        <span class="dot off" data-st></span>
        <div><div class="title">${esc(d.id)}</div><div class="sub">${esc(d.name || typeName(d.type))}${d.enabled ? "" : " · deaktiviert"}</div></div>
        <div><div>${esc(d.host)}</div><div class="sub" data-info>–</div></div>
        <div><div>${d.pixel_count} px${d.brightness_cap < 1 ? ` <span class="badge" title="Helligkeitsgrenze">max. ${Math.round(d.brightness_cap * 100)} %</span>` : ""}</div><div class="sub">${esc(psuName(d.psu) || "kein Netzteil")}</div></div>
        <div>
          <div class="sub"><span data-ma>–</span> / ${d.limit_a} A <span data-badges></span></div>
          <div class="meter" data-meter><i></i></div>
        </div>
        <div class="actions">
          <button class="btn small" data-act="identify" title="Gerät 5 s weiß blinken lassen">Blinken</button>
          <button class="btn small" data-act="edit">Bearbeiten</button>
          <button class="btn small danger" data-act="delete" title="Entfernen">✕</button>
        </div>
      </div>
      <canvas class="strip" width="${d.pixel_count}" height="1" data-strip></canvas>
    </div>`).join("")}</div>`;
  for (const d of state.devices) {
    const canvas = $(`[data-dev="${CSS.escape(d.id)}"] [data-strip]`);
    const ctx = canvas.getContext("2d");
    strips.set(d.id, { ctx, img: ctx.createImageData(d.pixel_count, 1) });
  }
}

$("#devices").addEventListener("click", async (ev) => {
  const btn = ev.target.closest("[data-act]");
  if (!btn) return;
  const id = btn.closest("[data-dev]").dataset.dev;
  const dev = state.devices.find((d) => d.id === id);
  if (btn.dataset.act === "identify") action("device.identify", { device: id, seconds: 5 });
  if (btn.dataset.act === "edit") deviceForm(dev, false);
  if (btn.dataset.act === "delete" && confirm(`Gerät ${id} entfernen?`)) {
    try { await api("DELETE", `/api/devices/${encodeURIComponent(id)}`); toast(`${id} entfernt`); }
    catch (e) { toast(e.message, true); }
  }
});

$("#addDevice").addEventListener("click", () => deviceForm(null, true));

function deviceForm(dev, isNew, onSaved = null) {
  const d = dev || { id: "", name: "", host: "", pixel_count: 60, type: null, psu: null, current_limit_a: null,
    max_brightness: null, groups: [], enabled: true, ddp_port: 4048, http_port: 80,
    geometry: { shape: "line", position: [0, 0, 0] } };
  const typeOpts = [["", "ohne Typ (z. B. Leihgerät)"],
    ...Object.entries(state.settings.device_types).map(([k, t]) => [k, t.name])];
  const psuOpts = [["", "kein Netzteil"], ...state.psus.map((p) => [p.id, `${p.name || p.id} (${p.budget_a} A)`])];
  const pos = d.geometry.position || [0, 0, 0];
  const dt = d.type ? state.settings.device_types[d.type] : null;
  const limitHint = `leer = Standard (${(dt && dt.current_limit_a) || state.settings.power.default_current_limit_a} A)`;
  const capHint = `leer = Standard (${dt && dt.max_brightness != null ? Math.round(dt.max_brightness * 100) : 100} %)`;
  openForm(isNew ? "Gerät hinzufügen" : `Gerät ${d.id} bearbeiten`, [
    { name: "id", label: "ID (Hostname)", value: d.id, required: true, hint: "z. B. adegan-101" },
    { name: "name", label: "Anzeigename", value: d.name },
    { name: "host", label: "IP-Adresse oder Hostname", value: d.host, required: true },
    { name: "pixel_count", label: "Pixelanzahl", type: "number", value: d.pixel_count, min: 1, required: true },
    { name: "type", label: "Typ", type: "select", options: typeOpts, value: d.type ?? "" },
    { name: "psu", label: "Netzteil", type: "select", options: psuOpts, value: d.psu ?? "" },
    { name: "current_limit_a", label: "Stromgrenze (A)", type: "number", step: 0.1, value: d.current_limit_a ?? "", hint: limitHint },
    { name: "max_brightness_pct", label: "Helligkeit max. (%)", type: "number", step: 1, min: 0, max: 100,
      value: d.max_brightness == null ? "" : Math.round(d.max_brightness * 100), hint: capHint },
    { name: "groups", label: "Gruppen", value: (d.groups || []).join(", "), hint: "kommagetrennt, z. B. decke, links" },
    { name: "shape", label: "Form", type: "select", value: d.geometry.shape,
      options: [["line", "Linie (Röhre)"], ["point", "Punkt/Gruppe (Fackel)"], ["matrix", "Fläche (Vorhang)"], ["cylinder", "Zylinder (Pflanzentopf)"]] },
    { name: "pos_x", label: "Position x (m)", type: "number", step: 0.01, value: pos[0] },
    { name: "pos_y", label: "Position y (m)", type: "number", step: 0.01, value: pos[1] },
    { name: "pos_z", label: "Höhe z (m)", type: "number", step: 0.01, value: pos[2] },
    { name: "ddp_port", label: "DDP-Port", type: "number", value: d.ddp_port, min: 1 },
    { name: "http_port", label: "HTTP-Port", type: "number", value: d.http_port, min: 1 },
    { name: "enabled", label: "Aktiv (vom Programm angesteuert)", type: "checkbox", value: d.enabled },
  ], async (v) => {
    const body = {
      id: v.id.trim(), name: v.name.trim(), host: v.host.trim(),
      pixel_count: parseInt(v.pixel_count, 10),
      type: v.type === "" ? null : v.type,
      psu: v.psu === "" ? null : v.psu,
      current_limit_a: v.current_limit_a === "" ? null : parseFloat(v.current_limit_a),
      max_brightness: v.max_brightness_pct === "" ? null : parseFloat(v.max_brightness_pct) / 100,
      groups: v.groups.split(",").map((s) => s.trim()).filter(Boolean),
      enabled: v.enabled,
      ddp_port: parseInt(v.ddp_port, 10), http_port: parseInt(v.http_port, 10),
      geometry: { ...d.geometry, shape: v.shape,
        position: [parseFloat(v.pos_x) || 0, parseFloat(v.pos_y) || 0, parseFloat(v.pos_z) || 0] },
    };
    if (isNew) await api("POST", "/api/devices", body);
    else await api("PUT", `/api/devices/${encodeURIComponent(d.id)}`, body);
    toast(isNew ? `${body.id} hinzugefügt` : `${body.id} gespeichert`);
    if (onSaved) onSaved(body);
  });
}

// ---------- Suche ----------

let lastFound = [];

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
    box.innerHTML = `<span class="muted">Nichts gefunden. Tipp: Bei mDNS-Problemen „Netz scannen" mit dem Subnetz des Licht-WLANs probieren.</span>
      <button class="btn small" data-close>Schließen</button>`;
    return;
  }
  const fresh = lastFound.filter((f) => !f.known_as);
  box.innerHTML = lastFound.map((f, i) => `
    <div class="found">
      <div><b>${esc(f.device.id)}</b>${f.device.name ? ` <span class="small">${esc(f.device.name)}</span>` : ""}
        <span class="muted small">${esc(f.device.host)} · ${f.device.pixel_count} px · ${esc(typeName(f.device.type))}${f.device.current_limit_a ? ` · WLED-Stromgrenze ${f.device.current_limit_a} A` : ""} · WLED ${esc(f.wled_version || "?")}</span></div>
      ${f.known_as ? `<span class="badge">bekannt als ${esc(f.known_as)}</span>` : `<button class="btn small" data-take="${i}">Übernehmen …</button>`}
    </div>`).join("") + `
    <div class="row end">
      ${fresh.length > 1 ? `<button class="btn small primary" data-take-all>Alle ${fresh.length} neuen übernehmen</button>` : ""}
      <button class="btn small" data-close>Schließen</button>
    </div>`;
}

$("#discoverMdns").addEventListener("click", () => discover("mdns"));
$("#discoverScan").addEventListener("click", () => discover("scan"));
$("#discoverResult").addEventListener("click", async (ev) => {
  if (ev.target.closest("[data-close]")) { $("#discoverResult").classList.add("hidden"); return; }
  const take = ev.target.closest("[data-take]");
  if (take) {
    const f = lastFound[+take.dataset.take];
    deviceForm(f.device, true, (saved) => { f.known_as = saved.id; renderFound(); });
    return;
  }
  if (ev.target.closest("[data-take-all]")) {
    let ok = 0;
    for (const f of lastFound.filter((x) => !x.known_as)) {
      try { await api("POST", "/api/devices", f.device); ok++; f.known_as = f.device.id; }
      catch (e) { toast(`${f.device.id}: ${e.message}`, true); }
    }
    toast(`${ok} Geräte übernommen. Netzteile noch zuordnen!`);
    renderFound();
  }
});

// ---------- Netzteile ----------

function renderPsus() {
  const box = $("#psus");
  if (!state.psus.length) {
    box.innerHTML = `<p class="muted">Noch keine Netzteile. Ohne Netzteil-Zuordnung gilt nur die Grenze pro Gerät.</p>`;
    return;
  }
  box.innerHTML = `<div class="list">${state.psus.map((p) => {
    const devs = state.devices.filter((d) => d.psu === p.id);
    const limitSum = devs.reduce((s, d) => s + d.limit_a, 0);
    return `
    <div class="item" data-psu="${esc(p.id)}">
      <div class="item-psu">
        <div><div class="title">${esc(p.name || p.id)}</div><div class="sub">${esc(p.id)} · ${p.voltage} V · ${p.rated_current_a} A Nennstrom</div></div>
        <div><div>Budget ${p.budget_a.toFixed(1)} A</div><div class="sub">${Math.round(p.budget_factor * 100)} % der Nennleistung</div></div>
        <div>
          <div class="sub"><span data-ma>–</span> / ${p.budget_a.toFixed(1)} A <span data-badges></span></div>
          <div class="meter" data-meter><i></i></div>
        </div>
        <div><div>${devs.length} Gerät${devs.length === 1 ? "" : "e"}</div>
          <div class="sub" title="Summe der Gerätegrenzen">${devs.map((d) => esc(d.id)).join(", ") || "–"}${devs.length ? ` (Grenzen Σ ${limitSum.toFixed(1)} A)` : ""}</div></div>
        <div class="actions">
          <button class="btn small" data-act="edit">Bearbeiten</button>
          <button class="btn small danger" data-act="delete" title="Entfernen">✕</button>
        </div>
      </div>
    </div>`;
  }).join("")}</div>`;
}

$("#psus").addEventListener("click", async (ev) => {
  const btn = ev.target.closest("[data-act]");
  if (!btn) return;
  const id = btn.closest("[data-psu]").dataset.psu;
  const psu = state.psus.find((p) => p.id === id);
  if (btn.dataset.act === "edit") psuForm(psu, false);
  if (btn.dataset.act === "delete" && confirm(`Netzteil ${id} entfernen? Die Geräte daran verlieren die Zuordnung.`)) {
    try { await api("DELETE", `/api/psus/${encodeURIComponent(id)}`); toast(`${id} entfernt`); }
    catch (e) { toast(e.message, true); }
  }
});

$("#addPsu").addEventListener("click", () => psuForm(null, true));

function psuForm(psu, isNew) {
  const n = state.psus.length + 1;
  const p = psu || { id: `nt-${String(n).padStart(2, "0")}`, name: "Mean Well LRS-50-5", voltage: 5,
    rated_current_a: 10, budget_factor: state.settings.power.psu_budget_factor };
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

// ---------- Einstellungen ----------

function renderSettings() {
  const s = state.settings;
  const f = $("#settingsForm");
  f.innerHTML = `
    <label>Bildrate Ausgabe (Bilder/s)<input type="number" name="fps" min="10" max="120" value="${s.fps}"></label>
    <label>Bildrate Vorschau (Bilder/s)<input type="number" name="preview_fps" min="1" max="60" value="${s.preview_fps}"></label>
    <label>Statusabfrage alle (s)<input type="number" name="status_interval_s" min="2" step="1" value="${s.status_interval_s}"></label>
    <label class="check"><input type="checkbox" name="naming_enabled" ${s.naming.enabled ? "checked" : ""}> Namensschema für eigene Geräte nutzen</label>
    <label>Präfix Namensschema<input name="naming_prefix" value="${esc(s.naming.prefix)}"><span class="hint">Hostname &lt;Präfix&gt;-&lt;Ziffer&gt;&lt;Nr&gt;, z. B. adegan-101</span></label>
    <label>Strom pro Kanal bei 255 (mA)<input type="number" name="ma_per_channel" step="0.5" value="${s.power.ma_per_channel}"></label>
    <label>Ruhestrom pro LED (mA)<input type="number" name="idle_ma_per_led" step="0.1" value="${s.power.idle_ma_per_led}"></label>
    <label>Standard-Grenze pro Gerät (A)<input type="number" name="default_current_limit_a" step="0.1" value="${s.power.default_current_limit_a}"></label>
    <label>Neue Netzteile: nutzbar (%)<input type="number" name="psu_budget_pct" min="1" max="100" value="${Math.round(s.power.psu_budget_factor * 100)}"></label>
    <label>Warnung ab Anteil begrenzter Bilder (%)<input type="number" name="warn_pct" min="0" max="100" value="${Math.round(s.power.warn_ratio * 100)}"></label>
    <label class="check"><input type="checkbox" name="auto_commit" ${s.git.auto_commit ? "checked" : ""}> Beim Speichern automatisch Git-Commit</label>
    <label class="full">Gerätetypen (JSON)
      <textarea name="device_types" rows="7" spellcheck="false" style="font-family: ui-monospace, monospace; background: var(--card-2); color: var(--text); border: 1px solid var(--line); border-radius: 6px; padding: 8px;">${esc(JSON.stringify(s.device_types, null, 2))}</textarea>
      <span class="hint">Schlüssel = interne Typ-ID. Felder: name, digit (Ziffer im Namensschema, optional), shape (line/point/matrix/cylinder), default_pixels, current_limit_a, max_brightness (0–1), length_m</span>
    </label>
    <div class="full row end"><button class="btn primary" type="submit">Einstellungen speichern</button></div>`;
  $("#dataInfo").textContent = `Datenordner: ${state.data_dir} · Git: ${state.git ? "aktiv" : "nicht verfügbar"}`;
}

$("#settingsForm").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const f = new FormData(ev.target);
  let types;
  try { types = JSON.parse(f.get("device_types")); }
  catch (e) { toast("Gerätetypen: kein gültiges JSON", true); return; }
  const body = {
    fps: parseInt(f.get("fps"), 10),
    preview_fps: parseInt(f.get("preview_fps"), 10),
    status_interval_s: parseFloat(f.get("status_interval_s")),
    naming: { enabled: f.get("naming_enabled") === "on", prefix: f.get("naming_prefix").trim() },
    device_types: types,
    power: {
      ma_per_channel: parseFloat(f.get("ma_per_channel")),
      idle_ma_per_led: parseFloat(f.get("idle_ma_per_led")),
      default_current_limit_a: parseFloat(f.get("default_current_limit_a")),
      psu_budget_factor: parseFloat(f.get("psu_budget_pct")) / 100,
      warn_ratio: parseFloat(f.get("warn_pct")) / 100,
    },
    git: { auto_commit: f.get("auto_commit") === "on" },
  };
  try { await api("PUT", "/api/settings", body); toast("Einstellungen gespeichert"); }
  catch (e) { toast(e.message, true); }
});

// ---------- Formular-Dialog ----------

let dialogSubmit = null;

function openForm(title, fields, onSubmit) {
  $("#dialogTitle").textContent = title;
  $("#dialogError").textContent = "";
  $("#dialogBody").innerHTML = fields.map((f) => {
    const req = f.required ? "required" : "";
    const hint = f.hint ? `<span class="hint">${esc(f.hint)}</span>` : "";
    if (f.type === "checkbox") {
      return `<label class="check full"><input type="checkbox" name="${f.name}" ${f.value ? "checked" : ""}> ${esc(f.label)}</label>`;
    }
    if (f.type === "select") {
      const opts = f.options.map(([v, l]) =>
        `<option value="${esc(v)}" ${String(v) === String(f.value) ? "selected" : ""}>${esc(l)}</option>`).join("");
      return `<label>${esc(f.label)}<select name="${f.name}">${opts}</select>${hint}</label>`;
    }
    const attrs = [f.min !== undefined ? `min="${f.min}"` : "", f.max !== undefined ? `max="${f.max}"` : "",
      f.step !== undefined ? `step="${f.step}"` : ""].join(" ");
    return `<label>${esc(f.label)}<input type="${f.type || "text"}" name="${f.name}" value="${esc(f.value)}" ${attrs} ${req}>${hint}</label>`;
  }).join("");
  dialogSubmit = onSubmit;
  $("#dialog").showModal();
}

$("#dialogForm").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  if (ev.submitter && ev.submitter.value === "cancel") { $("#dialog").close(); return; }
  const values = {};
  for (const el of $$("[name]", $("#dialogBody"))) {
    values[el.name] = el.type === "checkbox" ? el.checked : el.value;
  }
  $("#dialogOk").disabled = true;
  try {
    await dialogSubmit(values);
    $("#dialog").close();
  } catch (e) {
    $("#dialogError").textContent = e.message;
  } finally {
    $("#dialogOk").disabled = false;
  }
});

connect();
