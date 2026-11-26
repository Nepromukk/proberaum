// Gemeinsame Bausteine: DOM-Helfer, API, WebSocket, Zustand, Dialog, Regler.

export const $ = (sel, el = document) => el.querySelector(sel);
export const $$ = (sel, el = document) => [...el.querySelectorAll(sel)];
export const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) =>
  ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
export const fmtA = (ma) => (ma / 1000).toFixed(2);
export const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));

// ---------- Ereignisse ----------

const handlers = new Map();
export function on(name, fn) {
  if (!handlers.has(name)) handlers.set(name, []);
  handlers.get(name).push(fn);
}
export function emit(name, data) {
  for (const fn of handlers.get(name) || []) {
    try { fn(data); } catch (e) { console.error(name, e); }
  }
}

// ---------- Zustand ----------

export const store = { state: null, live: null, frames: {}, dframes: null };

export async function api(method, url, body) {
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

export async function loadState() {
  try {
    store.state = await api("GET", "/api/state");
    store.live = store.state.live;
    emit("state", store.state);
    emit("live", store.live);
  } catch (e) {
    toast("Zustand nicht geladen: " + e.message, true);
  }
}

let toastTimer = null;
export function toast(msg, isError = false) {
  const t = $("#toast");
  t.textContent = msg;
  t.className = "toast" + (isError ? " err" : "");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => t.classList.add("hidden"), isError ? 6000 : 2500);
}

// ---------- WebSocket ----------

let ws = null;
let wsSeq = 0;

export function connect() {
  const proto = location.protocol === "https:" ? "wss" : "ws";
  ws = new WebSocket(`${proto}://${location.host}/ws`);
  ws.onopen = () => { emit("connection", true); loadState(); };
  ws.onclose = () => { emit("connection", false); setTimeout(connect, 1500); };
  ws.onmessage = (ev) => {
    const m = JSON.parse(ev.data);
    if (m.t === "frames") { store.frames = decodeFrames(m.d); emit("frames", store.frames); }
    else if (m.t === "dframes") { store.dframes = decodeFrames(m.d); emit("dframes", store.dframes); }
    else if (m.t === "live") { store.live = m.d; emit("live", m.d); }
    else if (m.t === "config") loadState();
    else if (m.t === "effects") emit("effects-changed");
    else if (m.t === "result" && !m.ok) toast(m.error, true);
    else emit("ws:" + m.t, m);
  };
}

function decodeFrames(d) {
  const out = {};
  for (const [id, b64] of Object.entries(d)) {
    const bin = atob(b64);
    const a = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) a[i] = bin.charCodeAt(i);
    out[id] = a;
  }
  return out;
}

// Alle Bedienungen laufen über benannte Aktionen (später auch MIDI)
export function action(name, params = {}) {
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({ t: "action", id: ++wsSeq, name, params }));
  } else {
    api("POST", `/api/action/${name}`, params).catch((e) => toast(e.message, true));
  }
}

// ---------- Hilfen für Anzeige ----------

export function typeName(t) {
  if (t === null || t === undefined || t === "") return "ohne Typ";
  const dt = store.state.settings.device_types[t];
  return dt ? dt.name : t;
}

export function targetLabel(target) {
  if (target === "*") return "Alle Geräte";
  if (target.startsWith("group:")) return "Gruppe " + target.slice(6);
  const d = store.state.devices.find((x) => x.id === target);
  return d && d.name ? `${target} (${d.name})` : target;
}

export function targetOptions(selected, { all = true } = {}) {
  const st = store.state;
  const groups = [...new Set(st.devices.flatMap((d) => d.groups))].sort();
  const opts = [];
  if (all) opts.push(["*", "Alle Geräte"]);
  for (const g of groups) opts.push([`group:${g}`, `Gruppe: ${g}`]);
  for (const d of st.devices) opts.push([d.id, d.id + (d.name ? ` · ${d.name}` : "")]);
  return opts.map(([v, l]) => `<option value="${esc(v)}" ${v === selected ? "selected" : ""}>${esc(l)}</option>`).join("");
}

export function debounce(fn, ms) {
  let t = null;
  return (...args) => { clearTimeout(t); t = setTimeout(() => fn(...args), ms); };
}

// ---------- Regler aus Schema-Beschreibung ----------

export function stepOf(spec) {
  if (spec.step) return spec.step;
  if (spec.type === "integer") return 1;
  const range = (spec.maximum ?? 1) - (spec.minimum ?? 0);
  return range > 10 ? 0.1 : 0.01;
}

/** Ein Regler für ein Feld (Zahl, Farbe, Palette, Auswahl, Schalter). onChange(wert). */
export function fieldControl(name, spec, value, onChange) {
  const wrap = document.createElement("label");
  wrap.className = "field";
  wrap.title = spec.description || "";
  const title = `<span class="field-title">${esc(spec.title || name)}</span>`;
  if (spec.format === "color") {
    wrap.innerHTML = `${title}<input type="color" value="${esc(value)}">`;
    $("input", wrap).addEventListener("input", (e) => onChange(e.target.value));
  } else if (spec.format === "palette") {
    wrap.classList.add("palette-field");
    const render = (cols) => {
      wrap.innerHTML = `${title}<div class="palette">${cols.map((c, i) =>
        `<span class="swatch"><input type="color" value="${esc(c)}" data-i="${i}">${cols.length > (spec.minItems || 1)
          ? `<button type="button" class="x" data-del="${i}" title="Farbe entfernen">×</button>` : ""}</span>`).join("")}
        ${cols.length < (spec.maxItems || 8) ? `<button type="button" class="btn small" data-add>+</button>` : ""}</div>`;
    };
    let cols = [...value];
    render(cols);
    wrap.addEventListener("input", (e) => {
      if (e.target.dataset.i !== undefined) { cols[+e.target.dataset.i] = e.target.value; onChange([...cols]); }
    });
    wrap.addEventListener("click", (e) => {
      if (e.target.dataset.del !== undefined) { cols.splice(+e.target.dataset.del, 1); render(cols); onChange([...cols]); }
      if (e.target.dataset.add !== undefined) { cols.push(cols[cols.length - 1] || "#ffffff"); render(cols); onChange([...cols]); }
      e.preventDefault();
    });
  } else if (spec.enum) {
    const labels = spec.labels || {};
    wrap.innerHTML = `${title}<select>${spec.enum.map((v) =>
      `<option value="${esc(v)}" ${v === value ? "selected" : ""}>${esc(labels[v] || v)}</option>`).join("")}</select>`;
    $("select", wrap).addEventListener("change", (e) => onChange(e.target.value));
  } else if (spec.type === "boolean") {
    wrap.classList.add("check");
    wrap.innerHTML = `<input type="checkbox" ${value ? "checked" : ""}>${title}`;
    $("input", wrap).addEventListener("change", (e) => onChange(e.target.checked));
  } else if (spec.type === "number" || spec.type === "integer") {
    const step = stepOf(spec);
    const lo = spec.minimum ?? spec.exclusiveMinimum ?? 0;
    const hi = spec.maximum ?? spec.exclusiveMaximum ?? 1;
    wrap.innerHTML = `${title}<span class="range"><input type="range" min="${lo}" max="${hi}" step="${step}" value="${value}">
      <input type="number" min="${lo}" max="${hi}" step="${step}" value="${value}"></span>`;
    const [r, n] = $$("input", wrap);
    const parse = (v) => (spec.type === "integer" ? parseInt(v, 10) : parseFloat(v));
    r.addEventListener("input", () => { n.value = r.value; onChange(parse(r.value)); });
    n.addEventListener("change", () => {
      const v = clamp(parse(n.value) || 0, lo, hi);
      n.value = v; r.value = v; onChange(v);
    });
  } else {
    wrap.innerHTML = `${title}<input value="${esc(value)}">`;
    $("input", wrap).addEventListener("change", (e) => onChange(e.target.value));
  }
  return wrap;
}

// ---------- Formular-Dialog ----------

let dialogSubmit = null;

export function openForm(title, fields, onSubmit, { okLabel = "Speichern" } = {}) {
  $("#dialogTitle").textContent = title;
  $("#dialogError").textContent = "";
  $("#dialogOk").textContent = okLabel;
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
    if (f.type === "textarea") {
      return `<label class="full">${esc(f.label)}<textarea name="${f.name}" rows="${f.rows || 6}">${esc(f.value)}</textarea>${hint}</label>`;
    }
    if (f.type === "info") return `<p class="full muted small">${esc(f.value)}</p>`;
    const attrs = [f.min !== undefined ? `min="${f.min}"` : "", f.max !== undefined ? `max="${f.max}"` : "",
      f.step !== undefined ? `step="${f.step}"` : ""].join(" ");
    return `<label>${esc(f.label)}<input type="${f.type || "text"}" name="${f.name}" value="${esc(f.value)}" ${attrs} ${req}>${hint}</label>`;
  }).join("");
  dialogSubmit = onSubmit;
  // Auf Touch-Geräten nicht gleich ins erste Feld springen, sonst klappt sofort die Tastatur auf
  $("#dialogTitle").toggleAttribute("autofocus", window.matchMedia("(pointer: coarse)").matches);
  $("#dialog").showModal();
}

export function initDialog() {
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
}
