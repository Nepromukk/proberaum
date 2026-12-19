// Tab „Geräte“: links die Liste aller Geräte mit Live-Status, darunter „Für alle Geräte“. Rechts der Inspektor
// für das Gewählte: ein Gerät mit den Reitern Status, Programm, Segmente und WLED (Segmente nur Status und Programm)
// oder eine Aufgabe für alle. Die Aufgaben selbst stehen in devtools.js (Netz, Strom, Typen) und setup.js
// (WLED-Einrichtung, Farbabgleich). Andere Teile springen mit emit("gx-select", { sel, tab, anchor }) hierher.

import { $, $$, action, api, emit, esc, fmtA, icon, isSplit, ledRange, loadState, on, orderedDevices, renderWhenIdle, store, toast, typeName } from "./core.js";
import { openSegments } from "./segments.js";
import { WALLS } from "./mount.js";

const TOOLS = ["netz", "wled", "strom", "farbe", "typen"];
const WEAK_WIFI = 50;          // Prozent laut WLED, darunter kommt das Bild oft verzögert an
const strips = new Map();      // Geräte-ID → [{ctx, img}]: Streifen in der Liste und groß im Status
const segAt = new Map();       // Segment-ID → {ctrl, start}: Segmente malen zusätzlich in den Streifen ihres Geräts

let sel = null;                // "dev:<id>" oder "tool:<name>"
let itab = "status";           // Reiter des Geräts
let filter = "all";            // Liste: alle oder nur mit Hinweis
let shown = "";                // was der Inspektor zuletzt geladen hat (Segmente/WLED nur bei Wechsel neu laden)
let lastLive = null;

try {
  sel = localStorage.getItem("geraete.sel");
  itab = localStorage.getItem("geraete.itab") || "status";
} catch { /* egal */ }

const byId = (id) => store.state.devices.find((d) => d.id === id);
const split = (s) => { const i = (s || "").indexOf(":"); return i < 0 ? ["", ""] : [s.slice(0, i), s.slice(i + 1)]; };
const pct = (v) => Math.round(v * 100);

export function initDevices() {
  on("state", onState);
  on("live", applyLive);
  on("frames", drawStrips);
  on("latency", () => { if (current()) renderStatus(current()); });
  on("gx-select", ({ sel: s, tab, anchor } = {}) => select(s, { tab, anchor }));
  on("tab", (name) => { if (name === "geraete" && store.state) showPane(); });

  const tab = $("#tab-geraete");
  tab.addEventListener("click", onClick);
  $("#gxDevProg").addEventListener("change", onProgChange);
  $("#gxDevHead").addEventListener("change", async (ev) => {
    if (!ev.target.matches("[data-f=enabled]")) return;
    await saveDevice(current(), { enabled: ev.target.checked });
  });
  $("#gxDevTabs").addEventListener("keydown", (ev) => {   // Pfeiltasten wie bei Reitern üblich
    if (!["ArrowLeft", "ArrowRight"].includes(ev.key)) return;
    const tabs = $$("[data-itab]:not([hidden])", $("#gxDevTabs"));
    const i = tabs.indexOf(document.activeElement);
    if (i < 0) return;
    const next = tabs[(i + (ev.key === "ArrowRight" ? 1 : tabs.length - 1)) % tabs.length];
    next.focus();
    setTab(next.dataset.itab);
  });
}

// ---------- Auswahl ----------

function current() {
  const [kind, id] = split(sel);
  return kind === "dev" && store.state ? byId(id) || null : null;
}

/** Etwas im Inspektor zeigen. s: "dev:<id>" oder "tool:<name>", tab: Reiter des Geräts, anchor: Element-ID zum Hinscrollen. */
export function select(s, { tab, anchor } = {}) {
  if (s) sel = s;
  if (tab) itab = tab;
  try { localStorage.setItem("geraete.sel", sel); localStorage.setItem("geraete.itab", itab); } catch { /* egal */ }
  if (!store.state) return;
  showPane();
  if (anchor) {
    requestAnimationFrame(() => {
      const el = document.getElementById(anchor);
      if (!el) return;
      el.scrollIntoView({ block: "center", behavior: "smooth" });
      el.classList.remove("gx-flash");
      void el.offsetWidth;
      el.classList.add("gx-flash");
    });
  } else if (window.matchMedia("(max-width: 900px)").matches) {
    $("#gxInsp").scrollIntoView({ block: "start", behavior: "smooth" });
  }
}

function setTab(t) {
  itab = t;
  try { localStorage.setItem("geraete.itab", itab); } catch { /* egal */ }
  showPane();
}

function validSel() {
  const [kind, id] = split(sel);
  if (kind === "dev" && byId(id)) return;
  if (kind === "tool" && TOOLS.includes(id)) return;
  const first = orderedDevices()[0];
  sel = first ? `dev:${first.id}` : "tool:netz";
}

function showPane() {
  validSel();
  const [kind, id] = split(sel);
  $("#gxDev").hidden = kind !== "dev";
  for (const t of TOOLS) $(`#gxt-${t}`).hidden = !(kind === "tool" && id === t);
  $$("#devices [data-gx]").forEach((b) => b.setAttribute("aria-current", String(b.dataset.gx === sel)));
  $$(".gx-tools [data-gx]").forEach((b) => b.setAttribute("aria-current", String(b.dataset.gx === sel)));
  const key = `${sel}|${kind === "dev" ? itab : ""}`;
  const changed = key !== shown;
  shown = key;
  if (kind === "dev") renderDevice(byId(id), changed);
  else if (changed) emit("gx-tool", id);
}

function onClick(ev) {
  const go = ev.target.closest("[data-gx]");
  if (go) { select(go.dataset.gx, { tab: go.dataset.gxTab, anchor: go.dataset.gxAnchor }); return; }
  const t = ev.target.closest("[data-itab]");
  if (t) { setTab(t.dataset.itab); return; }
  const f = ev.target.closest("[data-devfilter]");
  if (f) {
    filter = f.dataset.devfilter;
    $$("[data-devfilter]").forEach((b) => { b.classList.toggle("active", b === f); b.setAttribute("aria-pressed", String(b === f)); });
    $("#devices").classList.toggle("only-problems", filter === "prob");
    return;
  }
  const a = ev.target.closest("[data-act]");
  if (!a) return;
  const d = current();
  if (!d) return;
  if (a.dataset.act === "identify") action("device.identify", { device: d.id, seconds: 5 });
  if (a.dataset.act === "reboot") rebootDevice(d);
  if (a.dataset.act === "delete") removeDevice(d);
  if (a.dataset.act === "room") {
    location.hash = "#raum";
    emit("room-select", d.id);
  }
}

// WLED neu starten, z. B. wenn ein Gerät hängt oder nicht mehr reagiert. Ein Segment startet sein ganzes Gerät neu.
async function rebootDevice(d) {
  const id = d.controller || d.id;
  if (!confirm(`${id} neu starten?${d.controller ? ` Das startet das ganze Gerät mit allen Segmenten.` : ""}\n\n`
    + "Seine Lampen sind ein paar Sekunden dunkel, danach verbindet sich das Programm von selbst wieder.")) return;
  try {
    await api("POST", `/api/devices/${encodeURIComponent(id)}/reboot`);
    toast(`${id} startet neu`);
  } catch (e) { toast(e.message, true); }
}

async function removeDevice(d) {
  const segs = (d.segments || []).length;
  if (!confirm(d.controller ? `Segment ${d.id} entfernen? Seine LEDs bleiben dann dunkel.`
    : segs ? `Gerät ${d.id} samt ${segs} Segmenten entfernen?` : `Gerät ${d.id} entfernen?`)) return;
  try {
    await api("DELETE", `/api/devices/${encodeURIComponent(d.id)}`);
    toast(`${d.id} entfernt`);
    sel = d.controller ? `dev:${d.controller}` : null;
  } catch (e) { toast(e.message, true); }
}

// ---------- Zustand neu ----------

function onState() {
  const st = store.state;
  if (!$("#scanCidr").value && st.subnet_guess) $("#scanCidr").value = st.subnet_guess;
  renderList();
  renderToolSubs();
  showPane();
  if (lastLive) applyLive(lastLive);
}

function renderToolSubs() {
  const st = store.state;
  const nPsu = st.psus.length;
  $("#gxtStrom").textContent = nPsu ? `${nPsu} Netzteil${nPsu === 1 ? "" : "e"}` : "noch kein Netzteil";
  const nTypes = Object.keys(st.settings.device_types).length;
  $("#gxtTypen").textContent = `${nTypes} Typen · ${st.settings.fps} Bilder/s`;
}

// ---------- Liste ----------

function rowHtml(d) {
  const pw = d.controller
    ? `<span class="mono">${ledRange(d).replace("LED ", "")}</span>`
    : `<span class="mono"><span data-ma>–</span> / ${d.limit_a} A</span><span class="meter" data-meter><i></i></span>`;
  const sub = d.name || (d.controller ? "Segment" : typeName(d.type));
  return `<button class="gx-row ${d.controller ? "seg" : ""} ${d.enabled ? "" : "disabled"}" data-gx="dev:${esc(d.id)}" data-dev="${esc(d.id)}" aria-current="false">
      <span class="dot off" data-st aria-hidden="true"></span>
      <span class="gx-nm"><b class="mono">${esc(d.id)}</b><small>${esc(sub)}${d.enabled ? "" : " · aus"}</small></span>
      <span class="gx-pw">${pw}</span>
      <canvas class="strip" width="${d.pixel_count}" height="1" data-strip="${esc(d.id)}" aria-hidden="true"></canvas>
      <span class="gx-hint" data-hint></span>
    </button>`;
}

function renderList() {
  const box = $("#devices");
  const list = orderedDevices();
  box.classList.toggle("only-problems", filter === "prob");
  box.innerHTML = list.length ? list.map(rowHtml).join("")
    : `<p class="muted small gx-empty">Noch keine Geräte. Unten bei <b>Netz &amp; Suche</b> finden oder von Hand hinzufügen.</p>`;
  segAt.clear();
  for (const d of list) if (d.controller) segAt.set(d.id, { ctrl: d.controller, start: d.start });
  collectStrips();
}

function collectStrips() {
  strips.clear();
  for (const c of $$("#tab-geraete canvas[data-strip]")) {
    const ctx = c.getContext("2d");
    const id = c.dataset.strip;
    if (!strips.has(id)) strips.set(id, []);
    strips.get(id).push({ ctx, img: ctx.createImageData(c.width, 1) });
  }
}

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
  const touched = new Set();
  for (const [id, data] of Object.entries(frames)) {
    for (const s of strips.get(id) || []) { paint(s, data, 0); touched.add(s); }
    const at = segAt.get(id);
    for (const p of (at && strips.get(at.ctrl)) || []) { paint(p, data, at.start); touched.add(p); }
  }
  for (const s of touched) s.ctx.putImageData(s.img, 0, 0);
}

// ---------- Live-Status ----------

/** Zustand eines Geräts aus den Live-Daten: Punkt, Netz-Text, Strom und Hinweise (mit Sprungzielen). */
function devStatus(d, l) {
  const s = ((l && l.devices) || {})[d.controller || d.id];
  const power = (l && l.engine && l.engine.power) || { devices: {} };
  const p = power.devices[d.id];
  const hints = [];
  let dot, net;
  if (d.controller) {
    dot = !s ? "off" : s.online ? "on" : "bad";
    net = `über ${d.controller}` + (s && !s.online ? " · offline" : "");
    if (s && !s.online) hints.push({ text: `${d.controller} ist offline`, tone: "bad", go: [["Zum Gerät", `dev:${d.controller}`, "status"]] });
  } else if (!s) {
    dot = "off"; net = "noch nicht geprüft";
  } else if (s.online) {
    dot = s.pixel_mismatch ? "warn" : "on";
    net = [`WLED ${s.version}`, s.live ? "empfängt" : ""].filter(Boolean).join(" · ");
    if (s.pixel_mismatch) {
      hints.push({ text: `Pixelzahl: WLED ${s.leds}, Programm ${d.pixel_count}`, tone: "warn",
        go: [["Im Programm ändern", `dev:${d.id}`, "programm"], ["In WLED ändern", `dev:${d.id}`, "wled"]] });
    }
    if (s.wifi_signal != null && s.wifi_signal < WEAK_WIFI) {
      hints.push({ text: `WLAN ${s.wifi_signal} %: Bild kommt oft verzögert an`, tone: "warn", go: [["Latenz messen", "tool:netz"]] });
    }
  } else {
    dot = "bad";
    net = "offline";
    hints.push({ text: "offline" + (s.error ? `: ${s.error.slice(0, 80)}` : ""), tone: "bad", go: [["Netz & Suche", "tool:netz"]] });
  }
  if (p && p.factor < 0.999) hints.push({ text: `Strom begrenzt auf ${pct(p.factor)} %`, tone: "warn", go: [["Netzteil ansehen", "tool:strom"]] });
  if (p && p.warn) hints.push({ text: "Wird oft spürbar begrenzt", tone: "bad", go: [["Strom-Grundwerte", "tool:strom"]] });
  const wifi = !d.controller && s && s.online && s.wifi_signal != null ? s.wifi_signal : null;
  // Wie bisher: Hinweis = nicht online, Pixelzahl weicht ab, Strom begrenzt oder oft begrenzt (WLAN zeigt nur an)
  const problem = dot !== "on" || hints.some((h) => !h.text.startsWith("WLAN"));
  return { s, p, dot, net, hints, wifi, problem };
}

const dotClass = (dot) => ({ on: "dot on", off: "dot off", warn: "dot warn", bad: "dot" }[dot]);

function applyLive(l) {
  lastLive = l;
  const st = store.state;
  if (!l || !st) return;
  const count = { all: 0, on: 0, off: 0, problem: 0 };
  for (const d of st.devices) {
    const r = devStatus(d, l);
    const el = $(`#devices [data-dev="${CSS.escape(d.id)}"]`);
    if (el) {
      $("[data-st]", el).className = dotClass(r.dot);
      const ma = $("[data-ma]", el);
      if (ma && r.p) {
        ma.textContent = fmtA(r.p.ma);
        const m = $("[data-meter]", el);
        $("i", m).style.width = Math.min(100, (r.p.ma / (d.limit_a * 1000)) * 100) + "%";
        m.classList.toggle("limited", r.p.factor < 0.999);
        m.classList.toggle("warn", !!r.p.warn);
      }
      const h = r.hints[0];
      const hint = $("[data-hint]", el);
      const txt = h ? h.text : "";
      if (hint.textContent !== txt) { hint.textContent = txt; hint.className = `gx-hint ${h ? h.tone : ""}`; }
      el.classList.toggle("problem", r.problem && d.enabled);
    }
    if (d.enabled) {
      count.all++;
      if (r.dot === "on") count.on++; else if (r.dot !== "off") count.off++;
      if (r.problem) count.problem++;
    }
  }
  const html = `<span class="mono"><b>${count.on}</b>/${count.all} online</span>
    ${count.off ? `<span class="badge bad">${count.off} offline</span>` : ""}
    ${count.problem ? `<span class="badge warn">${count.problem} mit Hinweis</span>` : count.all ? `<span class="badge ok">alles in Ordnung</span>` : ""}`;
  const sum = $("#devSummary");
  if (sum.dataset.h !== html) { sum.dataset.h = html; sum.innerHTML = html; }   // nicht 4× pro Sekunde neu bauen
  const d = current();
  if (d) liveStatus(d, devStatus(d, l));
}

// ---------- Inspektor: Gerät ----------

function renderDevice(d, changed) {
  const seg = !!d.controller;
  const host = !seg && d.host ? `http://${d.host}${d.http_port && d.http_port !== 80 ? `:${d.http_port}` : ""}/` : null;
  $("#gxDevHead").innerHTML = `
    <span class="dot off" data-st-head aria-hidden="true"></span>
    <div class="gx-title"><h2 class="mono">${esc(d.id)}</h2>
      <span class="muted small">${esc(d.name || (seg ? "Segment" : typeName(d.type)))} · ${seg
        ? `Segment von ${esc(d.controller)}, ${ledRange(d)}`
        : `${esc(typeName(d.type))} · <span class="mono">${esc(d.host)}</span>`}</span></div>
    <span class="spacer"></span>
    ${host ? `<a class="btn small" href="${esc(host)}" target="_blank" rel="noopener" title="WLED-Oberfläche des Geräts in einem neuen Fenster">In WLED öffnen ↗</a>` : ""}
    <button class="btn small" data-act="identify" title="${seg ? "Segment" : "Gerät"} 5 s weiß blinken lassen">${icon("lightbulb")}Blinken</button>
    <button class="btn small" data-act="reboot" title="${seg ? `Ganzes Gerät ${esc(d.controller)} neu starten (WLED)` : "WLED auf dem Gerät neu starten, z. B. wenn es hängt"}">${icon("rotate-cw")}Neu starten</button>
    <label class="check small" title="Aktiv = wird vom Programm angesteuert"><input type="checkbox" data-f="enabled" ${d.enabled ? "checked" : ""}> aktiv</label>
    <button class="btn small icon danger" data-act="delete" title="${seg ? "Segment" : "Gerät"} entfernen" aria-label="${esc(d.id)} entfernen">${icon("trash-2")}</button>`;
  // Segmente haben nur Status und Programm (IP, Netzteil, WLED kommen vom Gerät)
  $("#gxtab-segmente").hidden = seg;
  $("#gxtab-wled").hidden = seg;
  if (seg && ["segmente", "wled"].includes(itab)) itab = "status";
  const panes = { status: "#gxDevStatus", programm: "#gxDevProg", segmente: "#gxDevSeg", wled: "#gxDevWled" };
  for (const [k, p] of Object.entries(panes)) {
    $(`#gxtab-${k}`).setAttribute("aria-selected", String(k === itab));
    $(`#gxtab-${k}`).tabIndex = k === itab ? 0 : -1;
    $(p).hidden = k !== itab;
  }
  if (itab === "status") renderStatus(d);
  if (itab === "programm") renderWhenIdle($("#gxDevProg"), () => { $("#gxDevProg").innerHTML = progHtml(d); bindCalRows($("#gxDevProg")); });
  if (itab === "segmente" && changed) openSegments(d.id);
  if (itab === "wled" && changed) emit("gx-wled", d.id);
  collectStrips();
  if (lastLive) liveStatus(d, devStatus(d, lastLive));
}

function mountText(d) {
  const m = d.geometry && d.geometry.mount;
  const names = store.state.settings.room.wall_names;
  if (!m || m.surface === "free") return "frei (als Zahlen)";
  if (m.surface === "ceiling") return "Decke";
  if (m.surface === "floor") return "Boden";
  const i = WALLS.indexOf(m.surface);
  return i >= 0 ? `Wand „${names[i]}“` : m.surface;
}

function renderStatus(d) {
  const st = store.state;
  const ctrl = d.controller ? byId(d.controller) || d : d;
  const psu = st.psus.find((p) => p.id === ctrl.psu);
  const groups = d.groups.length ? d.groups.map((g) => `<span class="chip">${esc(g)}</span>`).join("") : `<span class="muted">keine</span>`;
  const lat = ((store.latency && store.latency.devices) || {})[ctrl.id];
  const latAt = store.latency ? store.latency.at.toLocaleTimeString("de-DE", { hour: "2-digit", minute: "2-digit" }) : "";
  $("#gxDevStatus").innerHTML = `
    <div class="gx-kpis">
      <div class="gx-kpi"><span class="gx-k">Strom</span><b><span data-k="ma">–</span> <small>/ ${ctrl.limit_a} A</small></b>
        <div class="meter" data-k="meter"><i></i></div><small data-k="powinfo">${d.controller ? "gilt für das ganze Gerät" : ""}</small></div>
      <div class="gx-kpi"><span class="gx-k">Netz</span><b data-k="wifi">–</b><small data-k="net"></small></div>
      <div class="gx-kpi"><span class="gx-k">LEDs</span><b>${d.pixel_count} <small>px</small></b>
        <small>${d.controller ? ledRange(d) : isSplit(d) ? `${d.segments.length} Segmente` : ""}${d.brightness_cap < 1 ? ` · max. ${pct(d.brightness_cap)} %` : ""}</small></div>
      <div class="gx-kpi"><span class="gx-k">Latenz</span>
        <b>${lat && lat.ok ? `${String(lat.median_ms).replace(".", ",")} <small>ms</small>` : "–"}</b>
        <small>${lat ? (lat.ok ? `${lat.rating} · gemessen ${latAt}` : `keine Antwort · ${latAt}`) : `<button class="btn small link" data-gx="tool:netz" data-gx-anchor="measureLatency">messen</button>`}</small></div>
    </div>
    <canvas class="strip gx-bigstrip" width="${d.pixel_count}" height="1" data-strip="${esc(d.id)}" aria-hidden="true"></canvas>
    <div class="gx-hints" data-k="hints"></div>
    <dl class="gx-kv">
      <dt>Netzteil</dt><dd>${d.controller ? `über ${esc(d.controller)}: ` : ""}${psu
        ? `<button class="btn small" data-gx="tool:strom">${esc(psu.name || psu.id)} · ${psu.budget_a.toFixed(1)} A</button>`
        : `keins (nur die Grenze pro Gerät) <button class="btn small" data-gx="dev:${esc(ctrl.id)}" data-gx-tab="programm">zuordnen</button>`}</dd>
      <dt>Gruppen</dt><dd class="chips">${groups}<button class="btn small" data-groups="" title="Geräte zu Gruppen zusammenfassen">${icon("group")}Gruppen …</button></dd>
      <dt>Lage im Raum</dt><dd>${esc(mountText(d))} <button class="btn small" data-act="room">Im Raum zeigen</button></dd>
      <dt>Typ</dt><dd>${esc(typeName(d.type))} <button class="btn small" data-gx="dev:${esc(d.id)}" data-gx-tab="programm">ändern</button></dd>
    </dl>`;
  collectStrips();
}

function liveStatus(d, r) {
  const head = $("[data-st-head]");
  if (head) head.className = dotClass(r.dot);
  const box = $("#gxDevStatus");
  if (box.hidden || !$("[data-k=ma]", box)) return;
  const ctrl = d.controller ? byId(d.controller) || d : d;
  const pCtrl = ((lastLive && lastLive.engine && lastLive.engine.power) || { devices: {} }).devices[ctrl.id] || r.p;
  if (pCtrl) {
    $("[data-k=ma]", box).textContent = fmtA(pCtrl.ma);
    const m = $("[data-k=meter]", box);
    $("i", m).style.width = Math.min(100, (pCtrl.ma / (ctrl.limit_a * 1000)) * 100) + "%";
    m.classList.toggle("limited", pCtrl.factor < 0.999);
    m.classList.toggle("warn", !!pCtrl.warn);
    if (!d.controller) $("[data-k=powinfo]", box).textContent = pCtrl.factor < 0.999 ? `begrenzt auf ${pct(pCtrl.factor)} %` : "nicht begrenzt";
  }
  const rc = d.controller ? devStatus(ctrl, lastLive) : r;
  $("[data-k=wifi]", box).innerHTML = rc.wifi != null ? `${rc.wifi} <small>% WLAN</small>` : rc.dot === "bad" ? "offline" : "–";
  $("[data-k=net]", box).textContent = r.net;
  const html = r.hints.map((h) => `<div class="gx-hintline ${h.tone}">${icon(h.tone === "bad" ? "x" : "triangle-alert")}<span>${esc(h.text)}</span>
      ${(h.go || []).map(([label, s, t]) => `<button class="btn small" data-gx="${esc(s)}"${t ? ` data-gx-tab="${t}"` : ""}>${esc(label)}</button>`).join("")}</div>`).join("")
    + (d.enabled ? "" : `<div class="gx-hintline">${icon("info")}<span>Deaktiviert: wird nicht angesteuert (Haken „aktiv“ oben).</span></div>`);
  const hb = $("[data-k=hints]", box);
  if (hb.dataset.h !== html) { hb.dataset.h = html; hb.innerHTML = html; }
}

// ---------- Programm ----------

function opts(list, cur) {
  return list.map(([v, l]) => `<option value="${esc(v)}" ${String(v) === String(cur ?? "") ? "selected" : ""}>${esc(l)}</option>`).join("");
}

function progHtml(d) {
  const st = store.state;
  const types = Object.entries(st.settings.device_types).map(([k, t]) => [k, t.name]);
  const head = `<div class="card-head"><h2>Im Programm</h2><span class="muted small">speichert beim Verlassen eines Felds</span></div>`;
  const roomNote = `<p class="muted small gx-note">Position und Form im Raum stellst du im Tab „Raum“ ein. <button class="btn small" data-act="room">Im Raum zeigen</button></p>`;
  if (d.controller) {
    const ctrl = byId(d.controller) || {};
    return `<div class="card">${head}
      <div class="grid-form">
        <label>Anzeigename<input data-f="name" value="${esc(d.name)}" maxlength="60" placeholder="z. B. Links"></label>
        <label>Typ<select data-f="type">${opts([["", "ohne Typ"], ...types], d.type)}</select></label>
        <label>Helligkeit max. (%)<input data-f="max_brightness_pct" type="number" min="0" max="100" step="1"
          value="${d.max_brightness == null ? "" : pct(d.max_brightness)}" placeholder="${pct(ctrl.brightness_cap ?? 1)}">
          <span class="hint">leer = wie ${esc(d.controller)} (${pct(ctrl.brightness_cap ?? 1)} %)</span></label>
        <label class="full">Gruppen<input data-f="groups" value="${esc((d.groups || []).join(", "))}">
          <span class="hint">${(ctrl.groups || []).length ? `kommagetrennt, zusätzlich zu denen von ${esc(d.controller)}: ${esc(ctrl.groups.join(", "))}` : "kommagetrennt, z. B. decke, links"}</span></label>
        <div class="full row wrap"><span>Bereich: <b class="mono">${ledRange(d)}</b></span>
          <button class="btn small" data-gx="dev:${esc(d.controller)}" data-gx-tab="segmente">Bei ${esc(d.controller)} ändern</button></div>
      </div>${roomNote}</div>`;
  }
  const dt = d.type ? st.settings.device_types[d.type] : null;
  const stdLimit = (dt && dt.current_limit_a) || st.settings.power.default_current_limit_a;
  const stdBri = dt && dt.max_brightness != null ? pct(dt.max_brightness) : 100;
  const psus = [["", "kein Netzteil"], ...st.psus.map((p) => [p.id, `${p.name || p.id} (${p.budget_a} A)`])];
  return `<div class="card">${head}
      <div class="grid-form">
        <label>ID (Hostname)<input data-f="id" value="${esc(d.id)}" required spellcheck="false"><span class="hint">Segmente ziehen beim Umbenennen mit, Szenen mit der alten ID nicht</span></label>
        <label>Anzeigename<input data-f="name" value="${esc(d.name)}" maxlength="60"></label>
        <label>IP-Adresse oder Hostname<input data-f="host" value="${esc(d.host)}" required spellcheck="false"></label>
        <label>Pixelanzahl<input data-f="pixel_count" type="number" min="1" value="${d.pixel_count}" required></label>
        <label>Typ<select data-f="type">${opts([["", "ohne Typ (z. B. Leihgerät)"], ...types], d.type)}</select></label>
        <label>Netzteil<select data-f="psu">${opts(psus, d.psu)}</select></label>
        <label>Stromgrenze (A)<input data-f="current_limit_a" type="number" step="0.1" min="0.1" value="${d.current_limit_a ?? ""}" placeholder="${stdLimit}">
          <span class="hint">leer = Standard (${stdLimit} A)</span></label>
        <label>Helligkeit max. (%)<input data-f="max_brightness_pct" type="number" min="0" max="100" step="1"
          value="${d.max_brightness == null ? "" : pct(d.max_brightness)}" placeholder="${stdBri}"><span class="hint">leer = Standard (${stdBri} %)</span></label>
        <label class="full">Gruppen<input data-f="groups" value="${esc((d.groups || []).join(", "))}"><span class="hint">kommagetrennt, z. B. decke, links</span></label>
      </div>
      ${roomNote}
    </div>
    <div class="card">
      <div class="card-head"><h2>Farbabgleich dieses Geräts</h2><button class="btn small" data-gx="tool:farbe">Alle abgleichen …</button></div>
      <p class="muted small">Kanäle absenken, bis das Gerät wie die anderen aussieht. Segmente übernehmen den Abgleich ihres Geräts.</p>
      <div class="cal-list">${calRowHtml(d)}</div>
    </div>
    <details class="card gx-expert">
      <summary>Experte: Ports</summary>
      <div class="grid-form compact2">
        <label>DDP-Port<input data-f="ddp_port" type="number" min="1" max="65535" value="${d.ddp_port}"></label>
        <label>HTTP-Port<input data-f="http_port" type="number" min="1" max="65535" value="${d.http_port}"></label>
      </div>
    </details>`;
}

async function saveDevice(d, body) {
  if (!d) return false;
  try {
    await api("PUT", `/api/devices/${encodeURIComponent(d.id)}`, body);
    if (body.id && body.id !== d.id) { sel = `dev:${body.id}`; try { localStorage.setItem("geraete.sel", sel); } catch { /* egal */ } }
    toast("Gespeichert");
    return true;
  } catch (e) {
    toast(e.message, true);
    loadState();
    return false;
  }
}

async function onProgChange(ev) {
  const el = ev.target.closest("[data-f]");
  const d = current();
  if (!el || !d) return;
  const f = el.dataset.f;
  const v = el.value.trim();
  const body = {};
  if (["id", "host"].includes(f)) {
    if (!v) { toast(f === "id" ? "ID darf nicht leer sein" : "Adresse darf nicht leer sein", true); el.value = d[f]; return; }
    body[f] = v;
  } else if (f === "name") body.name = v;
  else if (["pixel_count", "ddp_port", "http_port"].includes(f)) {
    const n = parseInt(v, 10);
    if (!(n > 0)) { el.value = d[f]; return; }
    body[f] = n;
  } else if (["type", "psu"].includes(f)) body[f] = v === "" ? null : v;
  else if (f === "current_limit_a") body.current_limit_a = v === "" ? null : parseFloat(v);
  else if (f === "max_brightness_pct") body.max_brightness = v === "" ? null : Math.min(100, Math.max(0, parseFloat(v))) / 100;
  else if (f === "groups") body.groups = v.split(",").map((x) => x.trim()).filter(Boolean);
  else return;
  await saveDevice(d, body);
}

// ---------- Farbabgleich je Gerät (auch im Werkzeug „Farbabgleich“) ----------

/** Zeile mit R/G/B-Reglern für ein Gerät (ohne Segmente: die erben den Abgleich ihres Geräts). */
export function calRowHtml(d) {
  const g = d.color_gain || d.gain;
  return `<div class="cal-row" data-cal="${esc(d.id)}">
      <span class="cal-name"><span class="mono">${esc(d.id)}</span>${d.color_gain ? "" : ' <span class="muted small">(Standard)</span>'}</span>
      ${["R", "G", "B"].map((c, i) => `<label class="cal-ch c-${c}">${c}<input type="range" min="0" max="1" step="0.01" value="${g[i]}" data-ch="${i}" aria-label="${c} ${esc(d.id)}"><span class="readout">${Math.round(g[i] * 100)}</span></label>`).join("")}
      <button class="btn small icon" data-reset title="Auf Standard des Typs zurück" aria-label="Farbabgleich ${esc(d.id)} zurücksetzen">${icon("undo-2")}</button>
    </div>`;
}

/** Regler in box anschließen: Ziehen zeigt den Wert, Loslassen speichert. */
export function bindCalRows(box) {
  box.querySelectorAll("[data-cal]").forEach((row) => {
    const id = row.dataset.cal;
    const inputs = row.querySelectorAll("input[type=range]");
    const send = () => {
      const gain = [...inputs].map((x) => parseFloat(x.value));
      api("PUT", `/api/devices/${encodeURIComponent(id)}`, { color_gain: gain }).catch((e) => toast(e.message, true));
    };
    inputs.forEach((x) => {
      x.addEventListener("input", () => { x.nextElementSibling.textContent = Math.round(x.value * 100); });
      x.addEventListener("change", send);
    });
    row.querySelector("[data-reset]").addEventListener("click", () =>
      api("PUT", `/api/devices/${encodeURIComponent(id)}`, { color_gain: null }).catch((e) => toast(e.message, true)));
  });
}
