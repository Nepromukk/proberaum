// Tab „Audio": Quelle, Analyse (Pegel, BPM, Abschnitt), Tap-Tempo, Aufnahme, Dateien mit Zeitleiste,
// Fader und Feineinstellung. Dazu BPM/Beat-Anzeige und Tap in der Kopfzeile.

import { $, $$, action, api, debounce, esc, icon, on, store, toast } from "./core.js";

const SECTION_LABELS = { silence: "Stille", normal: "Normal", breakdown: "Breakdown", buildup: "Build-up", drop: "DROP" };
let audio = null;          // letzter Audio-Status
let audioAt = 0;           // Empfangszeitpunkt (performance.now)
let timeline = null;
let timelineFile = null;
let active = false;

export function initAudio() {
  on("live", (l) => {
    if (!l || !l.audio) return;
    audio = l.audio;
    audioAt = performance.now();
    renderStatus();
    maybeLoadTimeline();
  });
  on("state", renderSettings);
  on("tab", (name) => {
    active = name === "audio";
    if (active) { loadDevices(); loadFiles(); resizeTimeline(); }
  });

  // Kopfzeile
  $("#tapBtn").addEventListener("click", () => action("tempo.tap"));
  document.addEventListener("keydown", (e) => {
    if (e.key === "t" && !["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement.tagName)) action("tempo.tap");
  });

  // Quelle
  $("#srcOff").addEventListener("click", () => api("DELETE", "/api/audio/source").catch((e) => toast(e.message, true)));
  $("#srcLive").addEventListener("click", async () => {
    try { await api("POST", "/api/audio/live", { device: $("#inDevice").value || null }); toast("Live-Eingang läuft"); }
    catch (e) { toast(e.message, true); }
  });
  $("#inDevice").addEventListener("change", (e) => saveAudio({ input_device: e.target.value || null }));
  $("#outDevice").addEventListener("change", (e) => saveAudio({ output_device: e.target.value || null }));
  $("#playOutput").addEventListener("change", (e) => saveAudio({ play_output: e.target.checked }));
  $("#exclusive").addEventListener("change", (e) => saveAudio({ wasapi_exclusive: e.target.checked }));
  $("#asio").addEventListener("change", setAsio);
  $("#gain").addEventListener("input", (e) => { $("#gainVal").textContent = `${(+e.target.value).toFixed(1)} dB`; saveGain(); });

  // Tempo
  $("#bigTap").addEventListener("click", () => action("tempo.tap"));
  $("#tempoAuto").addEventListener("click", () => action("tempo.auto"));
  $("#bpmSet").addEventListener("change", (e) => { const v = parseFloat(e.target.value); if (v > 0) action("tempo.set", { bpm: v }); });

  // Aufnahme
  $("#recBtn").addEventListener("click", () => action("audio.record", { on: !(audio && audio.recording) }));

  // Dateien
  $("#fileUpload").addEventListener("change", upload);
  $("#fileList").addEventListener("click", async (e) => {
    const b = e.target.closest("[data-file]");
    if (!b) return;
    const name = b.dataset.file;
    if (b.dataset.act === "open") {
      try { await api("POST", "/api/audio/open", { name }); timeline = null; timelineFile = null; loadFiles(); }
      catch (err) { toast(err.message, true); }
    }
    if (b.dataset.act === "delete" && confirm(`${name} löschen?`)) {
      try { await api("DELETE", `/api/audio/files/${encodeURIComponent(name)}`); loadFiles(); }
      catch (err) { toast(err.message, true); }
    }
  });
  $("#tPlay").addEventListener("click", () => action("audio.toggle"));
  $("#tBack").addEventListener("click", () => audio && action("audio.seek", { t: Math.max(0, playPos() - 10) }));
  $("#tFwd").addEventListener("click", () => audio && action("audio.seek", { t: playPos() + 10 }));
  $("#tDrop").addEventListener("click", () => action("audio.next_drop"));
  $("#tLoopOff").addEventListener("click", () => action("audio.loop", {}));
  bindTimeline();

  // Fader
  $$("[data-fader]").forEach((el) => el.addEventListener("input", () =>
    action("fader.set", { index: +el.dataset.fader, value: parseFloat(el.value) })));

  $("#audioSettings").addEventListener("submit", saveTuning);
  requestAnimationFrame(animate);
}

// ---------- Einstellungen ----------

let asioError = "";

async function setAsio(e) {
  const box = e.target;
  const enable = box.checked;
  box.disabled = true;
  if (enable) $("#asioInfo").textContent = "Teste ASIO-Treiber …";
  try {
    const st = await api("POST", "/api/audio/asio", { enable });
    asioError = "";
    toast(st.restart_needed ? "Gespeichert. Wirkt nach einem Neustart des Programms."
      : enable ? "ASIO eingeschaltet" : "ASIO ausgeschaltet");
    loadDevices();
  } catch (err) {
    box.checked = !enable;
    asioError = `ASIO nicht eingeschaltet: ${err.message}`;
    toast(err.message, true);
  } finally {
    box.disabled = false;
    $("#asioInfo").textContent = asioError;
  }
}

function renderAsio() {
  const st = audio && audio.asio;
  $("#asioRow").hidden = !(st && st.available);
  if (!st || !st.available) return;
  let txt = "";
  if (st.error) txt = `ASIO nicht aktiv: ${st.error}`;
  else if (st.restart_needed) txt = st.wanted ? "ASIO wird nach einem Neustart des Programms aktiv." : "ASIO ist bis zum Neustart des Programms noch aktiv.";
  else if (st.active) txt = `ASIO aktiv${st.devices.length ? `: ${st.devices.join(", ")}` : ""}. Eingang oben mit „ASIO“ wählen.`;
  else if (asioError) txt = asioError;
  if ($("#asioInfo").textContent !== txt && !$("#asio").disabled) $("#asioInfo").textContent = txt;
}

async function saveAudio(patch) {
  try { await api("PUT", "/api/settings", { audio: patch }); }
  catch (e) { toast(e.message, true); }
}
const saveGain = debounce(() => saveAudio({ gain_db: parseFloat($("#gain").value) }), 300);

function renderSettings() {
  const a = store.state.settings.audio;
  $("#gain").value = a.gain_db;
  $("#gainVal").textContent = `${a.gain_db.toFixed(1)} dB`;
  $("#playOutput").checked = a.play_output;
  $("#exclusive").checked = a.wasapi_exclusive;
  if (!$("#asio").disabled) $("#asio").checked = a.asio;
  const f = $("#audioSettings");
  const num = (name, label, v, step, hint = "") =>
    `<label>${esc(label)}<input type="number" name="${name}" step="${step}" value="${v}">${hint ? `<span class="hint">${esc(hint)}</span>` : ""}</label>`;
  f.innerHTML = `
    ${num("bpm_min", "BPM min", a.bpm_min, 1, "Erkanntes halbes/doppeltes Tempo wird in diesen Bereich gefaltet")}
    ${num("bpm_max", "BPM max", a.bpm_max, 1)}
    ${num("default_bpm", "Standard-BPM", a.default_bpm, 1, "Tempo ohne Musik")}
    ${num("latency_comp_ms", "Licht-Vorlauf (ms)", a.latency_comp_ms, 1, "So lange braucht ein Bild bis zu den LEDs (WLAN, WLED). Takt-Effekte und Dateien kommen um so viel früher. Messen: Geräte → Latenz messen")}
    ${num("level_attack_ms", "Pegel Anstieg (ms)", a.level_attack_ms, 1)}
    ${num("level_release_ms", "Pegel Abklingen (ms)", a.level_release_ms, 10)}
    ${num("breakdown_ratio", "Breakdown unter (Anteil Bass)", a.breakdown_ratio, 0.05)}
    ${num("min_breakdown_s", "Breakdown mindestens (s)", a.min_breakdown_s, 0.5)}
    ${num("drop_ratio", "Drop ab (Anteil Bass)", a.drop_ratio, 0.05)}
    ${num("drop_hold_s", "Drop-Phase (s)", a.drop_hold_s, 1)}
    ${num("noise_floor_db", "Stille unter (dB)", a.noise_floor_db, 1)}
    <label class="check"><input type="checkbox" name="autostart" ${a.source === "live" ? "checked" : ""}> Live-Eingang beim Start öffnen</label>
    <div class="full row end"><button class="btn primary" type="submit">Speichern</button></div>`;
}

async function saveTuning(ev) {
  ev.preventDefault();
  const f = new FormData(ev.target);
  const patch = {};
  for (const k of ["bpm_min", "bpm_max", "default_bpm", "latency_comp_ms", "level_attack_ms", "level_release_ms",
    "breakdown_ratio", "min_breakdown_s", "drop_ratio", "drop_hold_s", "noise_floor_db"]) patch[k] = parseFloat(f.get(k));
  patch.source = f.get("autostart") === "on" ? "live" : "off";
  try { await api("PUT", "/api/settings", { audio: patch }); toast("Audio-Einstellungen gespeichert"); }
  catch (e) { toast(e.message, true); }
}

async function loadDevices() {
  try {
    const d = await api("GET", "/api/audio/devices");
    const a = store.state.settings.audio;
    const opt = (x, sel) => {
      const v = x.value ?? x.name;
      return `<option value="${esc(v)}" ${v === sel ? "selected" : ""}>${esc(x.name)} · ${esc(x.hostapi)} · ${x.latency_ms} ms${x.default ? " (Standard)" : ""}</option>`;
    };
    const opts = (list, sel) => `<option value="">Standard</option>` + list.map((x) => opt(x, sel)).join("");
    // Eingänge: erst Soundkarten-Eingänge, dann Ausgänge zum Mithören (was auf die Lautsprecher geht)
    const mics = d.inputs.filter((x) => x.kind !== "loopback");
    const loops = d.inputs.filter((x) => x.kind === "loopback");
    $("#inDevice").innerHTML = `<option value="">Standard</option>`
      + (mics.length ? `<optgroup label="Eingänge">${mics.map((x) => opt(x, a.input_device)).join("")}</optgroup>` : "")
      + (loops.length ? `<optgroup label="Ausgänge mithören (was auf den Lautsprechern läuft)">${loops.map((x) => opt(x, a.input_device)).join("")}</optgroup>` : "");
    $("#outDevice").innerHTML = opts(d.outputs, a.output_device);
    $("#deviceError").textContent = [d.error || d.note, d.loopback_note].filter(Boolean).join(" · ");
  } catch (e) { toast(e.message, true); }
}

// ---------- Status ----------

function bar(el, v) { el.style.width = `${Math.round(Math.min(1, Math.max(0, v)) * 100)}%`; }

function renderStatus() {
  const a = audio;
  renderAsio();
  $("#bpmHead").innerHTML = `${a.bpm.toFixed(1)}<span class="unit"> BPM</span>`;
  $("#bpmBig").textContent = a.bpm.toFixed(1);
  $("#tempoMode").textContent = a.manual ? "manuell (Tap)" : a.aubio ? `automatisch · Sicherheit ${a.confidence}` : "fest (aubio fehlt)";
  if (document.activeElement !== $("#bpmSet")) $("#bpmSet").value = a.bpm.toFixed(1);
  const src = a.source;
  $("#srcOff").classList.toggle("active", src.kind === "off");
  $("#srcLive").classList.toggle("active", src.kind === "live");
  let info = "Keine Quelle: Pegel sind 0, die Taktuhr läuft mit dem eingestellten Tempo.";
  if (src.kind === "live") info = `${src.loopback ? "Mithören" : "Live"}: ${src.device} · ${src.hostapi}${src.exclusive ? " exklusiv" : ""} · ${src.samplerate} Hz · Treiberlatenz ${src.latency_ms} ms${src.note ? ` · ${src.note}` : ""}`;
  if (src.kind === "file") info = `Datei: ${src.file} · ${src.audible ? "hörbar" : "stumm"}${src.output_error ? ` (${src.output_error})` : ""}`;
  $("#srcInfo").textContent = info;
  $("#audioError").textContent = a.error || "";
  $("#aubioHint").hidden = a.aubio;
  for (const k of ["bass", "mid", "high", "volume"]) bar($(`#lvl-${k}`), a.levels[k] || 0);
  bar($("#lvl-db"), (a.level_db + 60) / 60);
  $("#dbVal").textContent = a.level_db > -119 ? `${a.level_db.toFixed(0)} dB` : "–";
  $("#clip").hidden = !a.clipping;
  const sec = $("#section");
  sec.textContent = SECTION_LABELS[a.section] || a.section;
  sec.className = `section-badge s-${a.section}`;
  bar($("#buildupBar"), a.buildup);
  $("#drops").textContent = a.drops;
  const L = a.latency;
  $("#latencyInfo").innerHTML = src.kind === "off" ? "Gemessen wird, sobald eine Quelle läuft."
    : src.kind === "live"
      ? `Gemessen: Ton am Eingang → Bild gerechnet <b>Ø ${L.to_frame_avg_ms} ms</b> (max ${L.to_frame_max_ms} ms), davon Treiber ${L.input_ms} ms. Blockgröße ${L.block_ms} ms.`
        + ` Dazu kommen WLAN und ESP. Takt-Effekte gleicht der Licht-Vorlauf (${L.lookahead_ms} ms) aus, Pegel und Drops live nicht.`
      : `Datei: Licht wird ${L.lookahead_ms} ms vor dem Ton gerechnet (Licht-Vorlauf), Takt, Pegel und Drops kommen also gleichzeitig mit dem Ton an.`
        + (L.lookahead_ok ? "" : " <b>Vorlauf größer als der Ausgabepuffer: Datei neu öffnen.</b>");
  const rec = a.recording;
  $("#recBtn span").textContent = rec ? "Aufnahme stoppen" : "Aufnahme starten";
  $("#recBtn").classList.toggle("danger", !!rec);
  $("#recBtn").disabled = src.kind !== "live";
  $("#recInfo").innerHTML = rec ? `${icon("circle-dot", "rec-dot")} ${esc(rec.file)} · ${fmtTime(rec.seconds)}` : src.kind === "live" ? "" : "Nur mit Live-Eingang";
  for (const el of $$("[data-fader]")) {
    if (document.activeElement !== el) el.value = a.faders[+el.dataset.fader - 1];
  }
  const fileOpen = src.kind === "file";
  $("#transport").hidden = !fileOpen;
  if (fileOpen) {
    if ($("#tPlay").dataset.playing !== String(src.playing)) {
      $("#tPlay").dataset.playing = String(src.playing);
      $("#tPlay").innerHTML = src.playing ? `${icon("pause")}<span>Pause</span>` : `${icon("play")}<span>Abspielen</span>`;
    }
    const an = a.analysis || {};
    $("#analysisInfo").textContent = an.state === "running" ? `Analysiere … ${Math.round(an.progress * 100)} %`
      : an.state === "error" ? `Analyse fehlgeschlagen: ${an.error}` : "";
  }
}

function fmtTime(s) {
  if (s == null) return "–";
  const m = Math.floor(s / 60);
  return `${m}:${String(Math.floor(s % 60)).padStart(2, "0")}`;
}

// Beat-Anzeige zwischen den Status-Updates (4 pro Sekunde) selbst weiterrechnen
function animate() {
  requestAnimationFrame(animate);
  if (!audio) return;
  const pos = audio.beat_pos + ((performance.now() - audioAt) / 1000) * audio.bpm / 60;
  const beat = ((Math.floor(pos) % 4) + 4) % 4;
  const flash = 1 - (pos - Math.floor(pos));
  $("#beatDot").style.opacity = 0.25 + 0.75 * flash * flash;
  $$(".beat-cell").forEach((el, i) => {
    el.classList.toggle("on", i === beat);
    el.style.opacity = i === beat ? 0.4 + 0.6 * flash : 1;
  });
  if (active && audio.source.kind === "file") drawTimeline();
}

// ---------- Dateien ----------

async function loadFiles() {
  try {
    const files = await api("GET", "/api/audio/files");
    $("#fileList").innerHTML = files.length ? files.map((f) => `
      <div class="file-row ${f.open ? "open" : ""}">
        <span class="file-name">${esc(f.name)}</span>
        <span class="muted small">${fmtTime(f.duration)}${f.bpm ? ` · ${f.bpm} BPM` : ""}${f.drops != null ? ` · ${f.drops} Drops` : ""} · ${(f.size / 1e6).toFixed(1)} MB</span>
        <span class="spacer"></span>
        <button class="btn small ${f.open ? "active" : ""}" data-file="${esc(f.name)}" data-act="open">${f.open ? "Geöffnet" : "Öffnen"}</button>
        <button class="btn small icon danger" data-file="${esc(f.name)}" data-act="delete" title="Datei löschen" aria-label="${esc(f.name)} löschen">${icon("trash-2")}</button>
      </div>`).join("") : `<p class="muted small">Noch keine Dateien. Set-Mitschnitt hochladen oder im Proberaum aufnehmen.</p>`;
  } catch (e) { toast(e.message, true); }
}

function upload(ev) {
  const file = ev.target.files[0];
  if (!file) return;
  const fd = new FormData();
  fd.append("file", file);
  const xhr = new XMLHttpRequest();
  xhr.open("POST", "/api/audio/files");
  xhr.upload.onprogress = (e) => { if (e.lengthComputable) $("#uploadInfo").textContent = `Lade hoch … ${Math.round(e.loaded / e.total * 100)} %`; };
  xhr.onload = () => {
    $("#uploadInfo").textContent = "";
    ev.target.value = "";
    if (xhr.status === 201) { toast(`${file.name} hochgeladen`); loadFiles(); }
    else { try { toast(JSON.parse(xhr.responseText).error, true); } catch { toast(`Upload fehlgeschlagen (${xhr.status})`, true); } }
  };
  xhr.onerror = () => toast("Upload fehlgeschlagen", true);
  xhr.send(fd);
}

// ---------- Zeitleiste ----------

async function maybeLoadTimeline() {
  const src = audio.source;
  if (src.kind !== "file") { timeline = null; timelineFile = null; return; }
  const done = audio.analysis && audio.analysis.state === "done";
  if (timelineFile === src.file && timeline) return;
  if (!done) return;
  timelineFile = src.file;
  try {
    const r = await api("GET", "/api/audio/timeline");
    timeline = r.timeline;
    loadFiles();
  } catch (e) { toast(e.message, true); }
}

function playPos() {
  const s = audio.source;
  if (s.kind !== "file") return 0;
  let p = s.position + (s.playing ? (performance.now() - audioAt) / 1000 : 0);
  if (s.loop && p > s.loop[1]) p = s.loop[0] + (p - s.loop[1]);
  return Math.min(p, s.duration);
}

let tlCtx = null, tlW = 0, tlH = 0, tlDrag = null;

function resizeTimeline() {
  const cv = $("#timeline");
  const dpr = window.devicePixelRatio || 1;
  tlW = cv.clientWidth; tlH = cv.clientHeight;
  if (!tlW) return;
  cv.width = tlW * dpr; cv.height = tlH * dpr;
  tlCtx = cv.getContext("2d");
  tlCtx.setTransform(dpr, 0, 0, dpr, 0, 0);
}

function drawTimeline() {
  if (!tlCtx) resizeTimeline();
  if (!tlCtx || !audio) return;
  const c = tlCtx, s = audio.source, dur = s.duration || 1;
  const X = (t) => (t / dur) * tlW;
  c.fillStyle = "#08070a"; c.fillRect(0, 0, tlW, tlH);
  if (timeline) {
    const ev = timeline.events;
    for (let i = 0; i < ev.length; i++) {
      if (ev[i].kind === "drop") continue;
      const end = (ev.slice(i + 1).find((e) => e.kind === "drop" || e.kind === "breakdown") || { t: dur }).t;
      c.fillStyle = ev[i].kind === "buildup" ? "rgba(245,165,36,0.16)" : "rgba(80,120,200,0.16)";
      c.fillRect(X(ev[i].t), 0, X(end) - X(ev[i].t), tlH);
    }
    const ov = timeline.overview, n = ov.volume.length, bw = tlW / n;
    for (let i = 0; i < n; i++) {
      const v = ov.volume[i] * (tlH - 16), b = ov.bass[i] * (tlH - 16);
      c.fillStyle = "#3a3542"; c.fillRect(i * bw, tlH - v, Math.max(1, bw), v);
      c.fillStyle = "rgba(255,122,48,0.7)"; c.fillRect(i * bw, tlH - b, Math.max(1, bw), b);
    }
    const bars = timeline.bars;
    const step = bars.length && X(bars[Math.min(bars.length - 1, 4)] - bars[0]) / 4 < 6 ? 16 : 4;
    c.fillStyle = "rgba(255,255,255,0.08)";
    for (let i = 0; i < bars.length; i += step) c.fillRect(X(bars[i]), 0, 1, tlH);
    c.font = "11px system-ui";
    for (const e of ev.filter((x) => x.kind === "drop")) {
      c.fillStyle = "#e5484d"; c.fillRect(X(e.t) - 1, 0, 2, tlH);
      c.fillText("Drop", X(e.t) + 4, 12);
    }
  } else {
    c.fillStyle = "#6b6474"; c.font = "12px system-ui";
    c.fillText("Zeitleiste erscheint nach der Analyse", 10, tlH / 2);
  }
  if (s.loop) {
    c.fillStyle = "rgba(70,167,88,0.18)";
    c.fillRect(X(s.loop[0]), 0, X(s.loop[1]) - X(s.loop[0]), tlH);
  }
  if (tlDrag && tlDrag.loop) {
    c.fillStyle = "rgba(70,167,88,0.25)";
    c.fillRect(Math.min(tlDrag.x0, tlDrag.x1), 0, Math.abs(tlDrag.x1 - tlDrag.x0), tlH);
  }
  const p = playPos();
  c.fillStyle = "#fff"; c.fillRect(X(p) - 1, 0, 2, tlH);
  $("#tTime").textContent = `${fmtTime(p)} / ${fmtTime(dur)}`;
}

// Schleife setzen ohne Shift-Taste (Touch): Knopf an, dann auf der Zeitleiste ziehen
let loopMode = false;
function setLoopMode(on) {
  loopMode = on;
  $("#tLoopMode").classList.toggle("active", on);
}

function bindTimeline() {
  $("#tLoopMode").addEventListener("click", () => setLoopMode(!loopMode));
  const cv = $("#timeline");
  new ResizeObserver(resizeTimeline).observe(cv);
  const tAt = (e) => { const r = cv.getBoundingClientRect(); return Math.max(0, Math.min(1, (e.clientX - r.left) / r.width)); };
  cv.addEventListener("pointerdown", (e) => {
    if (!audio || audio.source.kind !== "file") return;
    const x = e.clientX - cv.getBoundingClientRect().left;
    tlDrag = { loop: e.shiftKey || loopMode, x0: x, x1: x, f0: tAt(e) };
    cv.setPointerCapture(e.pointerId);
  });
  cv.addEventListener("pointermove", (e) => { if (tlDrag) tlDrag.x1 = e.clientX - cv.getBoundingClientRect().left; });
  cv.addEventListener("pointerup", (e) => {
    if (!tlDrag) return;
    const dur = audio.source.duration;
    const f1 = tAt(e);
    if (tlDrag.loop && Math.abs(f1 - tlDrag.f0) * dur > 0.3) {
      action("audio.loop", { start: Math.min(tlDrag.f0, f1) * dur, end: Math.max(tlDrag.f0, f1) * dur });
      setLoopMode(false);
    } else if (tlDrag.loop && loopMode) {
      // nur angetippt: im Schleifen-Modus nicht springen, Modus bleibt an
    } else {
      action("audio.seek", { t: f1 * dur });
    }
    tlDrag = null;
  });
}
