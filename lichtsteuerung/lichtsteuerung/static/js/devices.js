// Tab „Geräte": Geräte, Suche, Netzteile, Live-Status und Strom.

import { $, $$, api, esc, fmtA, icon, isSplit, ledRange, on, openForm, orderedDevices, store, toast, typeName, action } from "./core.js";
import { openSegments } from "./segments.js";

const strips = new Map(); // Geräte-ID → {ctx, img}
const segAt = new Map();  // Segment-ID → {ctrl, start}: Segmente malen zusätzlich in den Streifen ihres Geräts
let lastFound = [];

export function initDevices() {
  on("state", () => { renderDevices(); renderPsus(); });
  on("live", applyLive);
  on("frames", drawStrips);

  $("#devices").addEventListener("click", async (ev) => {
    const btn = ev.target.closest("[data-act]");
    if (!btn) return;
    const id = btn.closest("[data-dev]").dataset.dev;
    const dev = store.state.devices.find((d) => d.id === id);
    if (btn.dataset.act === "identify") action("device.identify", { device: id, seconds: 5 });
    if (btn.dataset.act === "edit") deviceForm(dev, false);
    const segs = (dev.segments || []).length;
    if (btn.dataset.act === "segments") openSegments(id);
    if (btn.dataset.act === "delete" && confirm(dev.controller ? `Segment ${id} entfernen? Seine LEDs bleiben dann dunkel.`
      : segs ? `Gerät ${id} samt ${segs} Segmenten entfernen?` : `Gerät ${id} entfernen?`)) {
      try { await api("DELETE", `/api/devices/${encodeURIComponent(id)}`); toast(`${id} entfernt`); }
      catch (e) { toast(e.message, true); }
    }
    if (btn.dataset.act === "setup") emitSetup(id);
    if (btn.dataset.act === "wled" && wledHandler) wledHandler(id);
  });
  $("#addDevice").addEventListener("click", () => deviceForm(null, true));
  $("#devices").addEventListener("change", (ev) => {
    if (ev.target.id !== "devOnlyProblems") return;
    onlyProblems = ev.target.checked;
    const t = $("#devices .dv-table");
    if (t) t.classList.toggle("only-problems", onlyProblems);
  });
  $("#discoverMdns").addEventListener("click", () => discover("mdns"));
  $("#discoverScan").addEventListener("click", () => discover("scan"));
  $("#discoverResult").addEventListener("click", onFoundClick);

  $("#psus").addEventListener("click", async (ev) => {
    const btn = ev.target.closest("[data-act]");
    if (!btn) return;
    const id = btn.closest("[data-psu]").dataset.psu;
    const psu = store.state.psus.find((p) => p.id === id);
    if (btn.dataset.act === "edit") psuForm(psu, false);
    if (btn.dataset.act === "delete" && confirm(`Netzteil ${id} entfernen? Die Geräte daran verlieren die Zuordnung.`)) {
      try { await api("DELETE", `/api/psus/${encodeURIComponent(id)}`); toast(`${id} entfernt`); }
      catch (e) { toast(e.message, true); }
    }
  });
  $("#addPsu").addEventListener("click", () => psuForm(null, true));
}

// Einrichtung (Phase 4) hängt sich hier ein
let setupHandler = null;
export function onDeviceSetup(fn) { setupHandler = fn; }
let wledHandler = null;
export function onDeviceWled(fn) { wledHandler = fn; }
function emitSetup(id) { if (setupHandler) setupHandler(id); }

// ---------- Liste ----------

function renderDevices() {
  const st = store.state;
  const box = $("#devices");
  strips.clear();
  if (!$("#scanCidr").value && st.subnet_guess) $("#scanCidr").value = st.subnet_guess;
  if (!st.devices.length) {
    box.innerHTML = `<p class="muted">Noch keine Geräte. Über „Suchen" oder „Netz scannen" finden oder von Hand hinzufügen.</p>`;
    return;
  }
  const psuName = (id) => { const p = st.psus.find((x) => x.id === id); return p ? (p.name || p.id) : null; };
  const capBadge = (d) => d.brightness_cap < 1 ? ` <span class="badge" title="Helligkeitsgrenze">max. ${Math.round(d.brightness_cap * 100)} %</span>` : "";
  const groups = (d) => d.groups.length ? " · " + d.groups.map(esc).join(", ") : "";
  // Kompakte Statustabelle: eine Zeile pro Gerät, Segmente eingerückt darunter
  const acts = (d) => d.controller ? `
          <button class="btn small icon" data-act="identify" title="Segment 5 s weiß blinken lassen" aria-label="${esc(d.id)} blinken">${icon("lightbulb")}</button>
          <button class="btn small icon" data-act="edit" title="Bearbeiten" aria-label="${esc(d.id)} bearbeiten">${icon("pencil")}</button>
          <button class="btn small icon danger" data-act="delete" title="Segment entfernen" aria-label="Segment ${esc(d.id)} entfernen">${icon("trash-2")}</button>` : `
          <button class="btn small icon" data-act="identify" title="Gerät 5 s weiß blinken lassen" aria-label="${esc(d.id)} blinken">${icon("lightbulb")}</button>
          <button class="btn small icon" data-act="segments" title="Segmente: LEDs in Teile aufteilen, die wie eigene Geräte funktionieren" aria-label="${esc(d.id)} Segmente">${icon("layout-grid")}</button>
          <button class="btn small icon" data-act="setup" title="Einrichten: WLED-Einstellungen prüfen und einrichten" aria-label="${esc(d.id)} einrichten">${icon("settings")}</button>
          <button class="btn small icon" data-act="wled" title="WLED-Konfiguration: alle Einstellungen lesen, ändern, sichern, übertragen" aria-label="${esc(d.id)} WLED-Konfiguration">${icon("sliders-horizontal")}</button>
          <button class="btn small icon" data-act="edit" title="Bearbeiten" aria-label="${esc(d.id)} bearbeiten">${icon("pencil")}</button>
          <button class="btn small icon danger" data-act="delete" title="Entfernen" aria-label="${esc(d.id)} entfernen">${icon("trash-2")}</button>`;
  const row = (d) => `
    <tr class="${d.enabled ? "" : "disabled"} ${d.controller ? "segment" : ""}" data-dev="${esc(d.id)}">
      <td class="dv-st"><span class="dot off" data-st></span></td>
      <td class="dv-name"><b>${esc(d.id)}</b><small>${esc(d.name || (d.controller ? "Segment" : typeName(d.type)))}${d.enabled ? "" : " · deaktiviert"}${groups(d)}</small></td>
      <td class="dv-net"><span class="mono">${d.controller ? ledRange(d) : esc(d.host)}</span><small data-info>–</small></td>
      <td class="dv-px"><span class="mono">${d.pixel_count} px</span>${capBadge(d)}<small>${d.controller ? esc(typeName(d.type))
        : `${isSplit(d) ? `${d.segments.length} Segmente · ` : ""}${esc(psuName(d.psu) || "kein Netzteil")}`}</small></td>
      <td class="dv-pow"><span class="mono"><span data-ma>–</span>${d.controller ? " A" : ` / ${d.limit_a} A`}</span> <span data-badges></span><div class="meter" data-meter><i></i></div></td>
      <td class="dv-strip"><canvas class="strip" width="${d.pixel_count}" height="1" data-strip></canvas></td>
      <td class="actions dv-act">${acts(d)}</td>
    </tr>`;
  const list = orderedDevices();
  box.innerHTML = `<div class="dv-summary" id="devSummary"></div>
    <div class="dv-wrap"><table class="dv-table ${onlyProblems ? "only-problems" : ""}">
      <thead><tr><th class="dv-st" aria-label="Status"></th><th>Gerät</th><th>Netz</th><th>LEDs</th><th>Strom</th><th>Bild</th><th></th></tr></thead>
      <tbody>${list.map(row).join("")}</tbody></table></div>`;
  segAt.clear();
  for (const d of list) {
    const canvas = $(`[data-dev="${CSS.escape(d.id)}"] [data-strip]`);
    const ctx = canvas.getContext("2d");
    strips.set(d.id, { ctx, img: ctx.createImageData(d.pixel_count, 1) });
    if (d.controller) segAt.set(d.id, { ctrl: d.controller, start: d.start });
  }
}

let onlyProblems = false;

function paint(s, data, offset) {
  const px = s.img.data;
  const n = Math.min(data.length / 3, s.img.width - offset);
  for (let i = 0; i < n; i++) {
    const o = (offset + i) * 4;
    px[o] = data[i * 3]; px[o + 1] = data[i * 3 + 1]; px[o + 2] = data[i * 3 + 2]; px[o + 3] = 255;
  }
}

function drawStrips(frames) {
  if ($("#tab-geraete").hidden) return;
  const parents = new Set();
  for (const [id, data] of Object.entries(frames)) {
    const s = strips.get(id);
    if (!s) continue;
    paint(s, data, 0);
    s.ctx.putImageData(s.img, 0, 0);
    const at = segAt.get(id);
    const p = at && strips.get(at.ctrl);
    if (p) { paint(p, data, at.start); parents.add(p); }
  }
  for (const p of parents) p.ctx.putImageData(p.img, 0, 0);
}

function applyLive(l) {
  const st = store.state;
  if (!l || !st) return;
  const power = (l.engine && l.engine.power) || { devices: {}, psus: {} };
  const count = { all: 0, on: 0, off: 0, problem: 0 };
  for (const d of st.devices) {
    const el = $(`[data-dev="${CSS.escape(d.id)}"]`);
    if (!el) continue;
    const s = (l.devices || {})[d.controller || d.id];
    const dot = $("[data-st]", el);
    const info = $("[data-info]", el);
    const badges = [];
    if (d.controller) {   // Segment: Verbindung läuft über das Gerät
      dot.className = !s ? "dot off" : s.online ? "dot on" : "dot";
      info.textContent = `an ${d.controller}` + (s && !s.online ? " · offline" : "");
    } else if (!s) {
      dot.className = "dot off"; info.textContent = "noch nicht geprüft";
    } else if (s.online) {
      dot.className = s.pixel_mismatch ? "dot warn" : "dot on";
      const parts = [`WLED ${s.version}`];
      if (s.wifi_signal !== undefined && s.wifi_signal !== null) parts.push(`WLAN ${s.wifi_signal} %`);
      info.textContent = parts.join(" · ");
      if (s.live) badges.push('<span class="badge">empfängt</span>');
      if (s.pixel_mismatch) badges.push(`<span class="badge bad" title="Pixelanzahl in WLED weicht ab">WLED: ${s.leds} px</span>`);
    } else {
      dot.className = "dot"; info.textContent = s.error ? "offline · " + s.error.slice(0, 60) : "offline";
    }
    const p = power.devices[d.id];
    const meter = $("[data-meter]", el);
    if (p) {
      $("[data-ma]", el).textContent = fmtA(p.ma);
      $("i", meter).style.width = Math.min(100, (p.ma / (d.limit_a * 1000)) * 100) + "%";
      meter.classList.toggle("limited", p.factor < 0.999);
      meter.classList.toggle("warn", !!p.warn);
      if (p.factor < 0.999) badges.push(`<span class="badge warn" title="Helligkeit wird gesenkt">begrenzt ${Math.round(p.factor * 100)} %</span>`);
      if (p.warn) badges.push('<span class="badge bad" title="Wird häufig spürbar begrenzt">oft begrenzt</span>');
    }
    $("[data-badges]", el).innerHTML = badges.join("");
    const ok = dot.className === "dot on" && !badges.some((x) => x.includes("badge warn") || x.includes("badge bad"));
    el.classList.toggle("problem", !ok && d.enabled);
    if (d.enabled) { count.all++; if (dot.className === "dot on") count.on++; else if (dot.className !== "dot off") count.off++; if (!ok) count.problem++; }
  }
  const sum = $("#devSummary");
  if (sum) {
    const html = `<span class="mono"><b>${count.on}</b>/${count.all} online</span>
      ${count.off ? `<span class="badge bad">${count.off} offline</span>` : ""}
      ${count.problem ? `<span class="badge warn">${count.problem} mit Hinweis</span>` : `<span class="badge ok">alles in Ordnung</span>`}
      <label class="check small"><input type="checkbox" id="devOnlyProblems" ${onlyProblems ? "checked" : ""}> nur Geräte mit Hinweis</label>`;
    if (sum.dataset.h !== html) { sum.dataset.h = html; sum.innerHTML = html; }   // nicht 4× pro Sekunde neu bauen
  }
  for (const psu of st.psus) {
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

// ---------- Formulare ----------

function segmentForm(d) {
  const st = store.state;
  const ctrl = st.devices.find((x) => x.id === d.controller) || {};
  const typeOpts = [["", "ohne Typ"], ...Object.entries(st.settings.device_types).map(([k, t]) => [k, t.name])];
  openForm(`Segment ${d.id} bearbeiten`, [
    { type: "info", value: `Teil von ${d.controller}, ${ledRange(d)}. Den Bereich änderst du über „Segmente“ beim Gerät. IP, Netzteil und Stromgrenze gelten vom Gerät.` },
    { name: "name", label: "Anzeigename", value: d.name, hint: "z. B. Links" },
    { name: "type", label: "Typ", type: "select", options: typeOpts, value: d.type ?? "" },
    { name: "max_brightness_pct", label: "Helligkeit max. (%)", type: "number", step: 1, min: 0, max: 100,
      value: d.max_brightness == null ? "" : Math.round(d.max_brightness * 100),
      hint: `leer = wie ${d.controller} (${Math.round((ctrl.brightness_cap ?? 1) * 100)} %)` },
    { name: "groups", label: "Gruppen", value: (d.groups || []).join(", "),
      hint: (ctrl.groups || []).length ? `kommagetrennt, zusätzlich zu denen von ${d.controller}: ${ctrl.groups.join(", ")}` : "kommagetrennt, z. B. decke, links" },
    { name: "enabled", label: "Aktiv (vom Programm angesteuert)", type: "checkbox", value: d.enabled },
    { type: "info", value: "Position und Form im Raum stellst du im Tab „Raum“ ein." },
  ], async (v) => {
    await api("PUT", `/api/devices/${encodeURIComponent(d.id)}`, {
      name: v.name.trim(), type: v.type === "" ? null : v.type,
      max_brightness: v.max_brightness_pct === "" ? null : parseFloat(v.max_brightness_pct) / 100,
      groups: v.groups.split(",").map((x) => x.trim()).filter(Boolean), enabled: v.enabled,
    });
    toast(`${d.id} gespeichert`);
  });
}

export function deviceForm(dev, isNew, onSaved = null) {
  if (dev && dev.controller && !isNew) return segmentForm(dev);
  const st = store.state;
  const d = dev || { id: "", name: "", host: "", pixel_count: 60, type: null, psu: null, current_limit_a: null,
    max_brightness: null, groups: [], enabled: true, ddp_port: 4048, http_port: 80 };
  const typeOpts = [["", "ohne Typ (z. B. Leihgerät)"],
    ...Object.entries(st.settings.device_types).map(([k, t]) => [k, t.name])];
  const psuOpts = [["", "kein Netzteil"], ...st.psus.map((p) => [p.id, `${p.name || p.id} (${p.budget_a} A)`])];
  const dt = d.type ? st.settings.device_types[d.type] : null;
  openForm(isNew ? "Gerät hinzufügen" : `Gerät ${d.id} bearbeiten`, [
    { name: "id", label: "ID (Hostname)", value: d.id, required: true, hint: "z. B. adegan-101" },
    { name: "name", label: "Anzeigename", value: d.name },
    { name: "host", label: "IP-Adresse oder Hostname", value: d.host, required: true },
    { name: "pixel_count", label: "Pixelanzahl", type: "number", value: d.pixel_count, min: 1, required: true },
    { name: "type", label: "Typ", type: "select", options: typeOpts, value: d.type ?? "" },
    { name: "psu", label: "Netzteil", type: "select", options: psuOpts, value: d.psu ?? "" },
    { name: "current_limit_a", label: "Stromgrenze (A)", type: "number", step: 0.1, value: d.current_limit_a ?? "",
      hint: `leer = Standard (${(dt && dt.current_limit_a) || st.settings.power.default_current_limit_a} A)` },
    { name: "max_brightness_pct", label: "Helligkeit max. (%)", type: "number", step: 1, min: 0, max: 100,
      value: d.max_brightness == null ? "" : Math.round(d.max_brightness * 100),
      hint: `leer = Standard (${dt && dt.max_brightness != null ? Math.round(dt.max_brightness * 100) : 100} %)` },
    { name: "groups", label: "Gruppen", value: (d.groups || []).join(", "), hint: "kommagetrennt, z. B. decke, links" },
    { name: "ddp_port", label: "DDP-Port", type: "number", value: d.ddp_port, min: 1 },
    { name: "http_port", label: "HTTP-Port", type: "number", value: d.http_port, min: 1 },
    { name: "enabled", label: "Aktiv (vom Programm angesteuert)", type: "checkbox", value: d.enabled },
    { type: "info", value: "Position und Form im Raum stellst du im Tab „Raum“ ein." },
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
    };
    if (isNew) {
      if (dev && dev.geometry) body.geometry = dev.geometry;
      await api("POST", "/api/devices", body);
    } else {
      await api("PUT", `/api/devices/${encodeURIComponent(d.id)}`, body);
    }
    toast(isNew ? `${body.id} hinzugefügt` : `${body.id} gespeichert`);
    if (onSaved) onSaved(body);
  });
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

// ---------- Suche ----------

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

async function onFoundClick(ev) {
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
}

// ---------- Netzteile ----------

function renderPsus() {
  const st = store.state;
  const box = $("#psus");
  if (!st.psus.length) {
    box.innerHTML = `<p class="muted">Noch keine Netzteile. Ohne Netzteil-Zuordnung gilt nur die Grenze pro Gerät.</p>`;
    return;
  }
  box.innerHTML = `<div class="list">${st.psus.map((p) => {
    const devs = st.devices.filter((d) => d.psu === p.id);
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
          <div class="sub">${devs.map((d) => esc(d.id)).join(", ") || "–"}${devs.length ? ` (Grenzen Σ ${limitSum.toFixed(1)} A)` : ""}</div></div>
        <div class="actions">
          <button class="btn small" data-act="edit">Bearbeiten</button>
          <button class="btn small icon danger" data-act="delete" title="Entfernen" aria-label="Entfernen">${icon("trash-2")}</button>
        </div>
      </div>
    </div>`;
  }).join("")}</div>`;
}
