// Tab „MIDI“: Anschlüsse, Zuordnungen per MIDI-Learn, Signale an andere Programme.

import { $, api, debounce, esc, icon, on, toast } from "./core.js";

let info = null;          // GET /api/midi
let active = false;
let poll = null;
let stale = true;
const ccVal = new Map();   // zuletzt gesehener Wert pro Regler (Kanal:Nummer), für die Balken im Bild
let lastSeen = "";         // letzte Meldung, damit ein Druck nur einmal aufleuchtet

export function initMidi() {
  on("tab", (name) => {
    active = name === "midi";
    clearInterval(poll);
    if (!active) { if (info && info.status.learning) api("POST", "/api/midi/learn", { id: null }).catch(() => {}); return; }
    load();
    poll = setInterval(pollStatus, 500);
  });
  on("ws:scenes", () => { stale = true; if (active) load(); });
  on("ws:playlists", () => { stale = true; if (active) load(); });
  on("state", () => { stale = true; if (active) load(); });

  $("#midiRefresh").addEventListener("click", load);
  $("#midiIn").addEventListener("change", connect);
  $("#midiOut").addEventListener("change", connect);
  $("#midiAdd").addEventListener("click", addBinding);
  $("#midiFeedback").addEventListener("change", (e) => saveConfig((c) => { c.feedback = e.target.checked; }));
  $("#midiChannel").innerHTML = Array.from({ length: 16 }, (_, i) => `<option value="${i + 1}">${i + 1}</option>`).join("");
  $("#midiChannel").addEventListener("change", (e) => saveConfig((c) => { c.out.channel = parseInt(e.target.value, 10); }));
  $("#midiClock").addEventListener("change", (e) => saveConfig((c) => { c.out.clock = e.target.checked; }));
  $("#midiScenesOn").addEventListener("change", (e) => saveConfig((c) => { c.out.scenes_on = e.target.checked; }));
  for (const [sel, key, min] of [["#midiFbOn", "feedback_on", 1], ["#midiFbOff", "feedback_off", 0]]) {
    $(sel).addEventListener("change", (e) => {
      const v = clamp(e.target.value, min, info.config[key]);
      e.target.value = v;
      saveConfig((c) => { c[key] = v; }, true);
    });
  }
  $("#midiBindings").addEventListener("change", (e) => {
    const el = e.target;
    const id = el.dataset.vel ?? el.dataset.led;
    if (id === undefined) return;
    saveConfig((c) => {
      const b = c.bindings.find((x) => x.id === id);
      if (!b) return;
      if (el.dataset.vel !== undefined) b.velocity = el.checked;
      else b.led = el.value === "" ? null : clamp(el.value, 1, null);
    }, el.dataset.led !== undefined);
  });
  $("#midiCc").addEventListener("change", (e) => {
    const el = e.target;
    if (el.dataset.ccon !== undefined) {
      const key = el.dataset.ccon;
      saveConfig((c) => {
        const cur = c.out.cc[key];
        if (cur) cur.on = el.checked;
        else if (el.checked) c.out.cc[key] = { on: true, number: freeCc(c.out.cc) };
      });
    } else if (el.dataset.cc !== undefined) {
      const key = el.dataset.cc;
      const v = clamp(el.value, 0, 0);
      el.value = v;
      saveConfig((c) => { c.out.cc[key] = { on: c.out.cc[key]?.on ?? true, number: v }; }, true);
    }
  });

  $("#midiPic").addEventListener("click", async (e) => {
    const t = e.target.closest("[data-pic]");
    if (!t || !info.status.input_open) return;
    const id = t.dataset.pic;
    const stop = info.status.learning === id;
    info.status = (await api("POST", "/api/midi/learn", { id: stop ? null : id })).status;
    renderBindings();
    renderPic();
  });
  $("#midiBindings").addEventListener("click", async (e) => {
    const learn = e.target.closest("[data-learn]");
    const del = e.target.closest("[data-del]");
    if (learn) {
      const id = learn.dataset.learn;
      const stop = info.status.learning === id;
      info.status = (await api("POST", "/api/midi/learn", { id: stop ? null : id })).status;
      renderBindings();
    } else if (del) {
      saveConfig((c) => { c.bindings = c.bindings.filter((b) => b.id !== del.dataset.del); });
    }
  });
  for (const box of ["#midiEvents", "#midiScenes", "#midiCc"]) {
    $(box).addEventListener("click", async (e) => {
      const b = e.target.closest("[data-send]");
      if (!b) return;
      try { await api("POST", "/api/midi/send", { what: b.dataset.send }); toast("Gesendet"); }
      catch (err) { toast(err.message, true); }
    });
    if (box === "#midiCc") continue;
    $(box).addEventListener("change", (e) => {
      const el = e.target;
      if (el.dataset.note !== undefined) {
        const v = Math.max(0, Math.min(127, parseInt(el.value, 10) || 0));
        el.value = v;
        saveConfig((c) => {
          if (el.dataset.note.startsWith("scene:")) c.out.scenes[el.dataset.note.slice(6)] = v;
          else c.out.events[el.dataset.note].note = v;
        }, true);
      } else if (el.dataset.evon !== undefined) {
        saveConfig((c) => { c.out.events[el.dataset.evon].on = el.checked; });
      } else if (el.dataset.evwhen !== undefined) {
        saveConfig((c) => { c.out.events[el.dataset.evwhen].when = el.value; });
      } else if (el.dataset.evrate !== undefined) {
        saveConfig((c) => { c.out.events[el.dataset.evrate].rate = parseFloat(el.value); });
      }
    });
  }
}

async function load() {
  try { info = await api("GET", "/api/midi"); stale = false; }
  catch (e) { toast(e.message, true); return; }
  render();
}

async function pollStatus() {
  if (!active || !info) return;
  let r;
  try { r = await api("GET", "/api/midi/status"); } catch { return; }
  const before = info.status;
  info.status = r.status;
  const portsChanged = JSON.stringify(r.ports) !== JSON.stringify(info.ports);
  info.ports = r.ports;
  const learned = r.status.learned && (!before.learned || before.learned.id !== r.status.learned.id
    || JSON.stringify(before.learned.msg) !== JSON.stringify(r.status.learned.msg));
  if (learned) { await load(); toast("Gelernt: " + describe(r.status.learned.msg)); return; }
  if (before.learning !== r.status.learning) { renderBindings(); renderPic(); }
  if (portsChanged) renderPorts();
  renderStatus();
  flashPic(r.status.last_in);
}

/** Zahl 0–127 aus einem Feld, sonst Ersatzwert. */
function clamp(v, min, fallback) {
  const n = parseInt(v, 10);
  return Number.isNaN(n) ? (fallback ?? min) : Math.max(min, Math.min(127, n));
}

/** Nächste freie Regler-Nummer ab cc_start (20). */
function freeCc(cc) {
  const used = new Set(Object.values(cc).map((x) => x.number));
  let n = info.cc_start ?? 20;
  while (used.has(n) && n < 127) n++;
  return n;
}

function describe(m) {
  if (!m) return "–";
  return `${m.type === "note" ? "Note" : "Regler (CC)"} ${m.number}, Kanal ${m.channel}`;
}

function render() {
  const st = info.status;
  $("#midiUnavailable").hidden = st.available;
  $("#midiUnavailable").textContent = st.error || "";
  renderPorts();
  renderStatus();
  $("#midiFeedback").checked = info.config.feedback;
  $("#midiFbOn").value = info.config.feedback_on;
  $("#midiFbOff").value = info.config.feedback_off;
  $("#midiChannel").value = String(info.config.out.channel);
  $("#midiClock").checked = info.config.out.clock;
  $("#midiScenesOn").checked = info.config.out.scenes_on;
  renderAddSelect();
  renderBindings();
  renderPic();
  renderOut();
}

// ---------- Controller als Bild ----------
// Ohne festes Modell: Tasten (Noten) als Pads im Raster nach Notennummer, Regler (CC) als Fader daneben.
// Was ankommt, leuchtet auf; Regler zeigen ihren letzten Wert.

const msgKey = (m) => `${m.type === "note" ? "n" : "c"}:${m.channel}:${m.number}`;

function renderPic() {
  const box = $("#midiPic");
  if (!box || !info) return;
  const list = info.config.bindings;
  const learning = info.status.learning;
  const pads = list.filter((b) => b.msg && b.msg.type === "note").sort((a, b) => a.msg.channel - b.msg.channel || a.msg.number - b.msg.number);
  const faders = list.filter((b) => b.msg && b.msg.type === "cc").sort((a, b) => a.msg.channel - b.msg.channel || a.msg.number - b.msg.number);
  const open = list.filter((b) => !b.msg);
  const tile = (b) => `<button type="button" class="midi-pad ${learning === b.id ? "learning" : ""}" data-pic="${esc(b.id)}" data-k="${msgKey(b.msg)}"
      title="${esc(fnLabel(b))}: ${esc(describe(b.msg))}. Antippen = neu lernen"><span class="mono">${b.msg.number}</span><b>${esc(fnLabel(b))}</b></button>`;
  const fader = (b) => {
    const v = ccVal.get(msgKey(b.msg));
    return `<button type="button" class="midi-fader ${learning === b.id ? "learning" : ""}" data-pic="${esc(b.id)}" data-k="${msgKey(b.msg)}"
      title="${esc(fnLabel(b))}: ${esc(describe(b.msg))}. Antippen = neu lernen"><span class="midi-fader-track"><i style="height:${v === undefined ? 0 : Math.round(v / 127 * 100)}%"></i></span>
      <span class="mono">CC ${b.msg.number}</span><b>${esc(fnLabel(b))}</b></button>`;
  };
  box.innerHTML = !list.length ? `<p class="muted small">Noch keine Zuordnungen. Unten unter „Steuern per Controller“ eine Funktion wählen und „Zuordnen“.</p>` : `
    ${pads.length ? `<div class="midi-pads">${pads.map(tile).join("")}</div>` : ""}
    ${faders.length ? `<div class="midi-faders">${faders.map(fader).join("")}</div>` : ""}
    ${open.length ? `<div class="midi-open"><span class="muted small">Noch ohne Taste:</span> ${open.map((b) =>
      `<button type="button" class="btn small ${learning === b.id ? "primary" : ""}" data-pic="${esc(b.id)}" title="Antippen, dann am Controller drücken">${esc(fnLabel(b))}</button>`).join("")}</div>` : ""}
    ${info.status.input_open ? "" : `<p class="muted small">Kein Controller verbunden: oben unter „Anschlüsse“ wählen, dann leuchtet hier mit, was du drückst.</p>`}`;
}

function flashPic(l) {
  if (!l) return;
  const sig = JSON.stringify(l);
  if (sig === lastSeen) return;
  lastSeen = sig;
  const key = `${l.type === "note" ? "n" : "c"}:${l.channel}:${l.number}`;
  if (l.type !== "note") {
    ccVal.set(key, l.value);
    const bar = $(`#midiPic .midi-fader[data-k="${key}"] i`);
    if (bar) bar.style.height = `${Math.round(l.value / 127 * 100)}%`;
  }
  const el = $(`#midiPic [data-k="${key}"]`);
  if (!el) return;
  el.classList.toggle("hit", l.type !== "note" || l.on);
  clearTimeout(el._t);
  el._t = setTimeout(() => el.classList.remove("hit"), l.type === "note" && l.on ? 600 : 250);
}

function renderPorts() {
  const s = info.settings, p = info.ports, st = info.status;
  const opt = (v, label, sel) => `<option value="${esc(v)}" ${sel ? "selected" : ""}>${esc(label)}</option>`;
  const ins = [opt("", "– aus –", !s.input), ...p.inputs.map((n) => opt(n, n, n === s.input))];
  if (s.input && !p.inputs.includes(s.input)) ins.push(opt(s.input, `${s.input} (nicht angeschlossen)`, true));
  $("#midiIn").innerHTML = ins.join("");
  const outs = [opt("", "– aus –", !s.output)];
  if (st.can_virtual) outs.push(opt("@virtual", "Eigenes Gerät „Lichtsteuerung“", s.output === "@virtual"));
  outs.push(...p.outputs.filter((n) => n !== st.feedback_port).map((n) => opt(n, n, n === s.output)));
  if (s.output && s.output !== "@virtual" && !p.outputs.includes(s.output)) outs.push(opt(s.output, `${s.output} (nicht da)`, true));
  $("#midiOut").innerHTML = outs.join("");
}

function renderStatus() {
  const st = info.status, s = info.settings;
  const parts = [];
  if (st.input_open) parts.push(st.feedback_port ? `Pads leuchten über „${esc(st.feedback_port)}“.` : "Kein Rückkanal zum Controller gefunden, die Pads leuchten nicht mit.");
  if (st.windows && !s.output) {
    parts.push("Ausgang unter Windows: einmal einen Loopback-Anschluss anlegen, z. B. in der App „MIDI Settings“ "
      + "der Windows MIDI Services oder mit loopMIDI. Danach „Neu suchen“ und hier auswählen. "
      + "Das Zielprogramm wählt denselben Anschluss als Eingang.");
  }
  $("#midiPortInfo").innerHTML = parts.join(" ");
  const errs = Object.values(st.errors || {});
  $("#midiError").textContent = errs.join(" · ");
  const badge = $("#midiState");
  const ok = (st.input_open || !s.input) && (st.output_open || !s.output);
  badge.className = "badge " + (!st.available ? "bad" : (s.input || s.output) ? (ok ? "ok" : "warn") : "");
  badge.textContent = !st.available ? "nicht verfügbar" : !(s.input || s.output) ? "aus" : ok ? "verbunden" : "Problem";
  const l = st.last_in;
  $("#midiLast").textContent = l
    ? `Zuletzt empfangen: ${l.type === "note" ? `Note ${l.number} ${l.on ? "gedrückt" : "losgelassen"}` : `Regler (CC) ${l.number} = ${l.value}`}, Kanal ${l.channel}`
    : "Zuletzt empfangen: –";
}

async function connect() {
  try {
    const r = await api("POST", "/api/midi/connect", { input: $("#midiIn").value || null, output: $("#midiOut").value || null });
    info.status = r.status;
    info.settings = { input: $("#midiIn").value || null, output: $("#midiOut").value || null };
    renderPorts(); renderStatus();
  } catch (e) { toast(e.message, true); }
}

const fnKey = (action, params) => action + JSON.stringify(Object.keys(params || {}).sort().map((k) => [k, params[k]]));

function fnLabel(b) {
  const f = info.functions.find((x) => fnKey(x.action, x.params) === fnKey(b.action, b.params));
  if (f) return f.label;
  if (b.action === "scene.activate") return `Szene „${b.params.scene}“ (gibt es nicht mehr)`;
  if (b.action === "group.toggle") return `Gruppe „${b.params.group}“ (gibt es nicht mehr)`;
  return b.action;
}

function renderAddSelect() {
  const groups = new Map();
  info.functions.forEach((f, i) => {
    if (!groups.has(f.group)) groups.set(f.group, []);
    groups.get(f.group).push(`<option value="${i}">${esc(f.label)}</option>`);
  });
  $("#midiAddFn").innerHTML = [...groups].map(([g, opts]) => `<optgroup label="${esc(g)}">${opts.join("")}</optgroup>`).join("");
}

function renderBindings() {
  const list = info.config.bindings;
  const learning = info.status.learning;
  const hint = { pad: "Pad", hold: "Pad, halten", fader: "Regler" };
  $("#midiBindings").innerHTML = list.length ? list.map((b) => {
    const f = info.functions.find((x) => fnKey(x.action, x.params) === fnKey(b.action, b.params));
    const kind = f ? f.kind : "pad";
    const wait = learning === b.id;
    const isNote = !b.msg || b.msg.type === "note";
    const vel = isNote && info.velocity_actions.includes(b.action);
    const led = isNote && info.config.feedback && info.feedback_actions.includes(b.action);
    const opts = vel || led ? `<div class="midi-opts">
        ${vel ? `<label class="check"><input type="checkbox" data-vel="${esc(b.id)}" ${b.velocity ? "checked" : ""}> Anschlagstärke steuert die Intensität</label>` : ""}
        ${led ? `<label class="midi-note">LED-Farbe <input type="number" min="1" max="127" data-led="${esc(b.id)}" value="${b.led ?? ""}" placeholder="${info.config.feedback_on}" aria-label="LED-Wert für ${esc(fnLabel(b))}"></label>` : ""}
      </div>` : "";
    return `<div class="midi-row ${wait ? "learning" : ""}">
      <span class="midi-fn">${esc(fnLabel(b))} <span class="muted small">${hint[kind]}</span></span>
      <span class="midi-msg ${b.msg ? "" : "muted"}">${wait ? (kind === "fader" ? "Regler bewegen …" : "Pad drücken …") : esc(describe(b.msg))}</span>
      <button class="btn small ${wait ? "primary" : ""}" data-learn="${esc(b.id)}" ${info.status.input_open ? "" : "disabled title=\"Erst oben einen Controller wählen\""}>${wait ? "Abbrechen" : "Lernen"}</button>
      <button class="btn small icon" data-del="${esc(b.id)}" title="Zuordnung entfernen" aria-label="Zuordnung entfernen">${icon("x")}</button>
      ${opts}
    </div>`;
  }).join("") : `<p class="muted small">Noch keine Zuordnungen.</p>`;
}

function renderOut() {
  const ev = info.config.out.events;
  const canSend = info.status.output_open;
  const sendBtn = (what) => `<button class="btn small" data-send="${esc(what)}" ${canSend ? "" : "disabled title=\"Erst oben einen Ausgang wählen\""}>Senden</button>`;
  $("#midiEvents").innerHTML = info.events.map((e) => `<div class="midi-row">
      <label class="check midi-fn"><input type="checkbox" data-evon="${e.key}" ${ev[e.key].on ? "checked" : ""}> ${esc(e.label)}</label>
      <label class="midi-note">Note <input type="number" min="0" max="127" data-note="${e.key}" value="${ev[e.key].note}"></label>
      ${e.held ? `<span class="midi-when-none"></span>` : `<select class="midi-when" data-evwhen="${e.key}" aria-label="Wann senden" title="Nur senden, solange dieser Abschnitt läuft (Audio-Analyse)">${
        Object.entries(info.conditions || { always: "immer" }).map(([k, l]) =>
          `<option value="${k}" ${(ev[e.key].when || "always") === k ? "selected" : ""}>${esc(l)}</option>`).join("")}</select>`}
      ${(info.rate_events || []).includes(e.key) ? `<select class="midi-rate" data-evrate="${e.key}" aria-label="Tempo" title="Tempo: ½ und ¼ senden nur jedes 2./4. Signal, 2× und 4× senden zusätzlich gleichmäßig dazwischen">${
        (info.rates || []).map((r) => `<option value="${r.value}" ${Number(ev[e.key].rate ?? 1) === r.value ? "selected" : ""}>${esc(r.label)}</option>`).join("")}</select>` : `<span class="midi-rate-none"></span>`}
      ${sendBtn(e.key)}
    </div>`).join("");
  const sc = info.config.out.scenes;
  $("#midiScenes").innerHTML = info.scenes.length ? info.scenes.map((s) => `<div class="midi-row">
      <span class="midi-fn">Szene „${esc(s.name)}“</span>
      <label class="midi-note">Note <input type="number" min="0" max="127" data-note="scene:${esc(s.id)}" value="${sc[s.id] ?? ""}"></label>
      ${sendBtn("scene:" + s.id)}
    </div>`).join("") : `<p class="muted small">Noch keine Szenen.</p>`;
  const cc = info.config.out.cc;
  $("#midiCc").innerHTML = info.cc_sources.map((s) => {
    const c = cc[s.key];
    return `<div class="midi-row">
      <label class="check midi-fn"><input type="checkbox" data-ccon="${esc(s.key)}" ${c && c.on ? "checked" : ""}> ${esc(s.label)}</label>
      <label class="midi-note">CC <input type="number" min="0" max="127" data-cc="${esc(s.key)}" value="${c ? c.number : ""}" placeholder="–" aria-label="Regler-Nummer für ${esc(s.label)}"></label>
      ${c && c.on ? sendBtn("cc:" + s.key) : `<button class="btn small" disabled title="Erst einschalten">Senden</button>`}
    </div>`;
  }).join("");
}

async function addBinding() {
  const f = info.functions[parseInt($("#midiAddFn").value, 10)];
  if (!f) return;
  const id = Array.from(crypto.getRandomValues(new Uint8Array(4)), (x) => x.toString(16).padStart(2, "0")).join("");
  await saveConfig((c) => { c.bindings.push({ id, action: f.action, params: f.params, msg: null }); });
  if (info.status.input_open) {
    info.status = (await api("POST", "/api/midi/learn", { id })).status;
    renderBindings();
  }
}

async function putConfig() {
  try {
    info.config = (await api("PUT", "/api/midi", info.config)).config;
  } catch (e) { toast(e.message, true); await load(); return; }
  renderBindings();
  renderPic();
  renderOut();
}
const putLater = debounce(putConfig, 300);

/** Änderung sofort anzeigen und speichern (Zahlenfelder gesammelt, alles andere gleich). */
function saveConfig(fn, later = false) {
  fn(info.config);
  if (later) return putLater();
  return putConfig();
}
