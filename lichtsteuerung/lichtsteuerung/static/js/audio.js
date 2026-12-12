// Tab „Audio": Quelle, Analyse (Pegel, BPM, Abschnitt), Tap-Tempo, Aufnahme, Dateien mit Zeitleiste,
// Fader und Feineinstellung. Dazu BPM/Beat-Anzeige und Tap in der Kopfzeile.

import { $, $$, action, api, debounce, esc, icon, on, store, toast, unitSelect } from "./core.js";

const SECTION_LABELS = { silence: "Stille", normal: "Normal", breakdown: "Breakdown", quiet: "Ruhige Phase", buildup: "Build-up", drop: "DROP" };
// Fester Pegelmodus: Anzeige von -72 bis 0 dBFS
const DB_MIN = -72, DB_MAX = 0;
// Messwerte der Abschnitts-Erkennung und ihre Schwelle (Richtung: Schwelle unter- bzw. überschritten)
// Beschriftung mit den Namen der Bänder, die für ruhige Stelle/Drop bzw. Build-up zählen
const SECTION_ROWS = [
  { key: "bass_slow_db", label: (b, _) => `${b} Ø 1,5 s`, mark: "quiet", setting: "quiet_db", below: true, title: "Ruhige Stelle, wenn der Durchschnitt unter dem blauen Strich liegt" },
  { key: "hm_db", label: (_, h) => `${h} Ø 1 s`, mark: "buildup", setting: "buildup_db", below: false, title: "Build-up (nur in einer ruhigen Stelle), wenn der Pegel über dem gelben Strich liegt" },
  { key: "bass_fast_db", label: (b, _) => `${b} kurz`, mark: "drop", setting: "drop_db", below: false, title: "Drop (nur nach einer ruhigen Stelle), wenn der Pegel über den roten Strich springt" },
];
// Zuordnung der Bänder: Bass/Build-up steuern die Abschnitte, Synth/Vocal/Hi-Hats sind eigene Quellen für Effekte
const ROLES = [
  { key: "section", setting: "section_bands", label: "Bass", title: "Zählt für ruhige Stelle, Drop und Taktanfang" },
  { key: "buildup", setting: "buildup_bands", label: "Build-up", title: "Zählt für den Build-up" },
  { key: "synth", setting: "synth_bands", label: "Synth", title: "Quelle „Synth (Rolle)“ in Effekten: lautestes der angehakten Bänder" },
  { key: "vocal", setting: "vocal_bands", label: "Vocal", title: "Quelle „Vocal (Rolle)“ in Effekten: lautestes der angehakten Bänder" },
  { key: "hihat", setting: "hihat_bands", label: "Hi-Hats", title: "Quelle „Hi-Hats (Rolle)“ in Effekten: lautestes der angehakten Bänder" },
];
const SOURCE_ROLES = ROLES.filter((r) => !["section", "buildup"].includes(r.key));
const bandNames = (a, ids) => ids.map((id) => (a.bands.find((b) => b.id === id) || { name: id }).name).join("+");
// Pegel-Zeilen: alle Bänder plus Gesamtpegel
const levelRows = (a) => [...a.bands.map((b) => ({ id: b.id, name: b.name, lo_db: b.lo_db, hi_db: b.hi_db })),
  { id: "volume", name: "Gesamt", ...a.volume_range }];
let meterSig = "";
let audio = null;          // letzter Audio-Status
let audioAt = 0;           // Empfangszeitpunkt (performance.now)
let timeline = null;
let timelineFile = null;
let active = false;
// Treffer-Erkennung (Kick, Snare) und Einsätze (Hi-Hats, Vocal)
const HITS = [
  { key: "kick_hit", label: "Kick", sens: "kick_sensitivity" },
  { key: "snare_hit", label: "Snare", sens: "snare_sensitivity" },
  { key: "hihat_on", label: "Hi-Hats setzen ein", role: "hihat_bands" },
  { key: "vocal_on", label: "Vocal setzt ein", role: "vocal_bands" },
];
const HIT_FLASH_S = 0.18;
let hitsView = localStorage.getItem("audio.hits") === "pro" ? "pro" : "simple";

export function initAudio() {
  on("live", (l) => {
    if (!l || !l.audio) return;
    audio = l.audio;
    audioAt = performance.now();
    renderStatus();
    maybeLoadTimeline();
  });
  on("state", renderSettings);
  initHits();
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
  $("#tempoOutside").addEventListener("click", widenTempo);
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
  $("#levelMode").addEventListener("click", (e) => {
    const b = e.target.closest("[data-mode]");
    if (b) saveAudio({ level_mode: b.dataset.mode });
  });
  bindBands();
  bindLaneDrag();
  bindDbDrag();
  bindProfiles();
  requestAnimationFrame(animate);
}

// ---------- Fester Pegelmodus: Pegel in dBFS mit Bereichen und Schwellen ----------

const dbPos = (db) => `${(Math.min(1, Math.max(0, (db - DB_MIN) / (DB_MAX - DB_MIN))) * 100).toFixed(2)}%`;
const fmtDb = (db) => (db <= -119 ? "–" : `${db.toFixed(0)} dB`);

/** Pegelanzeigen passend zu den Bändern bauen (nur wenn sich Bänder oder Auswahl geändert haben). */
function buildMeters() {
  const a = store.state.settings.audio;
  const sig = JSON.stringify([a.bands.map((b) => [b.id, b.name]), ROLES.map((r) => a[r.setting])]);
  if (sig === meterSig) return;
  meterSig = sig;
  const rows = levelRows(a);
  const lvlRow = (id, name, title = "") =>
    `<label title="${esc(title)}">${esc(name)}<span class="meter"><i data-lvl="${esc(id)}"></i></span></label>`;
  const roleRows = SOURCE_ROLES.map((r) => lvlRow(r.key, r.label,
    `Rolle aus: ${bandNames(a, a[r.setting]) || "kein Band (liefert 0)"}`)).join("");
  $("#liveBands").innerHTML = rows.map((r) =>
    `<span class="al-band" title="${esc(r.name)}"><span class="al-band-track"><i data-lvl="${esc(r.id)}" data-vert></i></span><span class="al-band-name">${esc(r.name)}</span></span>`).join("");
  $("#autoMeters").innerHTML = rows.map((r) => lvlRow(r.id, r.name)).join("")
    + `<h4 class="meters-sub">Rollen</h4>` + roleRows;
  const row = (key, label, title, inner) => `
    <div class="dbm" data-dbm="${esc(key)}" title="${esc(title)}"><span>${esc(label)}</span>
      <span class="dbm-track">${inner}<i class="bar"></i></span><span class="readout"></span></div>`;
  const ticks = [];
  for (let d = DB_MIN; d <= DB_MAX; d += 24) ticks.push(`<span style="left:${dbPos(d)}">${d}</span>`);
  const bass = bandNames(a, a.section_bands), hm = bandNames(a, a.buildup_bands);
  $("#dbMeters").innerHTML = `
    <div class="dbm"><span></span><span class="dbm-scale">${ticks.join("")}</span><span class="readout">dBFS</span></div>`
    + rows.map((r) => row(r.id, r.name, "Grau: Bereich, der für die Effekte 0 bis 100 % ergibt", `<i class="range"></i>`)).join("")
    + `<h4>Rollen</h4><div class="meters">${roleRows}</div>`
    + `<h4>Abschnitte</h4>`
    + SECTION_ROWS.map((r) => row(r.key, r.label(bass, hm), r.title, `<i class="mark ${r.mark}"></i>`)).join("")
    + `<p class="muted small">Grau = Bereich für 0–100 %. Striche = Schwellen: blau ruhige Stelle, gelb Build-up, rot Drop. Der Balken färbt sich, wenn die Schwelle gerade greift. Ziehen stellt ein: Strich = Schwelle, Rand des grauen Bereichs = 0 % oder 100 %. Gespeichert wird beim Loslassen.</p>`;
}

function renderDbMeters(a) {
  const st = store.state.settings.audio;
  for (const r of levelRows(st)) {
    const el = $(`[data-dbm="${CSS.escape(r.id)}"]`);
    if (!el) continue;
    const db = a.db && a.db[r.id] != null ? a.db[r.id] : DB_MIN;
    if (!dbDrag || dbDrag.key !== r.id) setRange(el, r.lo_db, r.hi_db);
    el.querySelector(".bar").style.width = dbPos(db);
    el.querySelector(".readout").textContent = db <= -119 ? "–" : `${db.toFixed(0)} dB · ${Math.round((a.levels[r.id] || 0) * 100)} %`;
  }
  // Farbig nur, wenn die Schwelle gerade zählt: Build-up und Drop gibt es nur nach einer ruhigen Stelle
  const armed = ["breakdown", "buildup", "quiet"].includes(a.section);
  const counts = { quiet: true, buildup: armed, drop: armed || a.section === "drop" };
  for (const r of SECTION_ROWS) {
    const el = $(`[data-dbm="${r.key}"]`);
    if (!el) continue;
    const db = a[r.key] ?? DB_MIN, th = st[r.setting];
    const bar = el.querySelector(".bar");
    if (!dbDrag || dbDrag.key !== r.key) el.querySelector(".mark").style.left = dbPos(th);
    bar.style.width = dbPos(db);
    const hit = counts[r.mark] && db > -119 && (r.below ? db < th : db > th);
    bar.className = `bar${hit ? ` hit-${r.mark}` : ""}`;
    el.querySelector(".readout").textContent = fmtDb(db);
  }
}

function setRange(el, lo, hi) {
  const r = el.querySelector(".range");
  r.style.left = dbPos(lo);
  r.style.width = `calc(${dbPos(hi)} - ${dbPos(lo)})`;
}

// Ziehen an den Pegelbalken: Schwellen-Striche und Ränder der grauen Bereiche. Gespeichert wird beim Loslassen.
let dbDrag = null;
function bindDbDrag() {
  const box = $("#dbMeters");
  const dbAt = (track, x) => {
    const b = track.getBoundingClientRect();
    const f = Math.min(1, Math.max(0, (x - b.left) / b.width));
    return Math.round((DB_MIN + f * (DB_MAX - DB_MIN)) * 2) / 2;
  };
  box.addEventListener("pointerdown", (ev) => {
    const track = ev.target.closest(".dbm-track");
    const row = track && track.closest("[data-dbm]");
    if (!row || ev.button > 0) return;
    const st = store.state.settings.audio;
    const key = row.dataset.dbm;
    const sec = SECTION_ROWS.find((r) => r.key === key);
    const db = dbAt(track, ev.clientX);
    if (sec) {
      dbDrag = { key, row, track, sec, value: st[sec.setting] };
    } else {
      const r = levelRows(st).find((x) => x.id === key);
      if (!r) return;
      const edge = Math.abs(db - r.lo_db) <= Math.abs(db - r.hi_db) ? "lo" : "hi";
      dbDrag = { key, row, track, edge, lo: r.lo_db, hi: r.hi_db };
    }
    ev.preventDefault();
    track.setPointerCapture(ev.pointerId);
    row.classList.add("dragging");
    moveDb(ev);
  });
  const moveDb = (ev) => {
    if (!dbDrag) return;
    const v = dbAt(dbDrag.track, ev.clientX);
    if (dbDrag.sec) {
      dbDrag.value = v;
      dbDrag.row.querySelector(".mark").style.left = dbPos(v);
      dbDrag.row.querySelector(".readout").textContent = `Schwelle ${v} dB`;
    } else {
      if (dbDrag.edge === "lo") dbDrag.lo = Math.min(v, dbDrag.hi - 1);
      else dbDrag.hi = Math.max(v, dbDrag.lo + 1);
      setRange(dbDrag.row, dbDrag.lo, dbDrag.hi);
      dbDrag.row.querySelector(".readout").textContent = `0 % ${dbDrag.lo} · 100 % ${dbDrag.hi}`;
    }
  };
  box.addEventListener("pointermove", moveDb);
  const end = async () => {
    if (!dbDrag) return;
    const d = dbDrag;
    dbDrag = null;
    d.row.classList.remove("dragging");
    const st = store.state.settings.audio;
    let patch;
    if (d.sec) {
      if (d.value === st[d.sec.setting]) return;
      patch = { [d.sec.setting]: d.value };
    } else if (d.key === "volume") {
      patch = { volume_range: { lo_db: d.lo, hi_db: d.hi } };
    } else {
      patch = { bands: st.bands.map((b) => (b.id === d.key ? { ...b, lo_db: d.lo, hi_db: d.hi } : b)) };
    }
    await saveAudio(patch);
  };
  box.addEventListener("pointerup", end);
  box.addEventListener("pointercancel", end);
}

// ---------- Frequenzbänder ----------

const HZ_MIN = 20, HZ_MAX = 20000;
const hzPos = (hz) => `${(Math.log(Math.min(HZ_MAX, Math.max(HZ_MIN, hz)) / HZ_MIN) / Math.log(HZ_MAX / HZ_MIN) * 100).toFixed(2)}%`;
const fmtHz = (hz) => (hz >= 1000 ? `${+(hz / 1000).toFixed(1)}k` : `${Math.round(hz)}`);
const RESERVED = ["volume", "beat", "bar", "drop", "buildup", "lfo", "random", "fader1", "fader2", "fader3", "fader4",
  "synth", "vocal", "hihat", "kick_hit", "snare_hit", "hihat_on", "vocal_on"];
let bandDraft = null;      // bearbeitete Kopie: {bands, roles: {section: Set, buildup: Set, synth: Set …}}
let bandDirty = false;

function bandsFromSettings() {
  const a = store.state.settings.audio;
  bandDraft = {
    bands: a.bands.map((b) => ({ ...b })),
    roles: Object.fromEntries(ROLES.map((r) => [r.key, new Set(a[r.setting] || [])])),
  };
  bandDirty = false;
}

/** ID aus dem Namen: klein, ohne Umlaute/Leerzeichen, eindeutig, keine feste Quelle. */
function bandId(name, taken) {
  let base = name.toLowerCase().replace(/ä/g, "ae").replace(/ö/g, "oe").replace(/ü/g, "ue").replace(/ß/g, "ss")
    .replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "").slice(0, 14);
  if (!/^[a-z]/.test(base)) base = `b_${base}`.slice(0, 14);
  if (RESERVED.includes(base)) base = `${base}_band`.slice(0, 14);
  let id = base, n = 2;
  while (taken.has(id)) id = `${base}${n++}`;
  return id;
}

function renderBands() {
  if (!bandDraft || !bandDirty) bandsFromSettings();
  const fixed = store.state.settings.audio.level_mode === "fixed";
  const d = bandDraft;
  const ticks = [20, 50, 100, 200, 500, 1000, 2000, 5000, 10000, 20000];
  $("#bandViz").innerHTML = `<canvas id="bandSpec" class="band-spec" aria-hidden="true"></canvas>`
    + `<div class="axis">${ticks.map((t) => `<span style="left:${hzPos(t)}">${fmtHz(t)}</span>`).join("")}</div>`
    + `<div class="spec-room"></div>`
    + d.bands.map((b, i) => `<div class="lane"><i data-lane="${i}" style="left:${hzPos(b.lo_hz)};width:calc(${hzPos(b.hi_hz)} - ${hzPos(b.lo_hz)})"
        title="${esc(b.name)}: ${fmtHz(b.lo_hz)}–${fmtHz(b.hi_hz)} Hz. Rand ziehen = Grenze, Mitte ziehen = verschieben">${esc(b.name)}</i></div>`).join("");
  const num = (i, k, label, step, min, max) =>
    `<label>${label}<input type="number" data-band="${i}" data-k="${k}" step="${step}" min="${min}" max="${max}" value="${d.bands[i][k]}"></label>`;
  $("#bandRows").innerHTML = d.bands.map((b, i) => `
    <div class="band-row ${fixed ? "fixed" : ""}">
      <label>Name<input data-band="${i}" data-k="name" maxlength="20" value="${esc(b.name)}"><span class="band-id">${b.id ? `Quelle: ${esc(b.id)}` : "neu"}</span></label>
      ${num(i, "lo_hz", "von Hz", 1, 10, 20000)}
      ${num(i, "hi_hz", "bis Hz", 1, 20, 24000)}
      ${fixed ? num(i, "lo_db", "0 % bei dBFS", 1, -120, 0) + num(i, "hi_db", "100 % bei dBFS", 1, -120, 0) : ""}
      <span class="band-roles">${ROLES.map((r) => `<label class="check" title="${esc(r.title)}"><input type="checkbox" data-band="${i}" data-sel="${r.key}" ${d.roles[r.key].has(b.id) ? "checked" : ""}> ${r.label}</label>`).join("")}</span>
      <button class="btn small icon danger" data-band-del="${i}" title="Band löschen" aria-label="Band ${esc(b.name)} löschen" ${d.bands.length <= 1 ? "disabled" : ""}>${icon("x")}</button>
    </div>`).join("");
  $("#bandAdd").disabled = d.bands.length >= 8;
}

function bindBands() {
  const rows = $("#bandRows");
  rows.addEventListener("input", (e) => {
    const el = e.target, i = +el.dataset.band;
    if (Number.isNaN(i) || !bandDraft.bands[i]) return;
    bandDirty = true;
    const b = bandDraft.bands[i];
    if (el.dataset.k === "name") b.name = el.value;
    else if (el.dataset.k) b[el.dataset.k] = parseFloat(el.value);
    if (el.dataset.k === "lo_hz" || el.dataset.k === "hi_hz" || el.dataset.k === "name") {
      placeLane(i);
    }
  });
  rows.addEventListener("change", (e) => {
    const el = e.target, i = +el.dataset.band;
    if (!el.dataset.sel || !bandDraft.bands[i]) return;
    bandDirty = true;
    const b = bandDraft.bands[i];
    if (!b.id) b.id = bandId(b.name, new Set(bandDraft.bands.map((x) => x.id).filter(Boolean)));
    const set = bandDraft.roles[el.dataset.sel];
    if (el.checked) set.add(b.id); else set.delete(b.id);
  });
  rows.addEventListener("click", (e) => {
    const del = e.target.closest("[data-band-del]");
    if (!del) return;
    const b = bandDraft.bands.splice(+del.dataset.bandDel, 1)[0];
    for (const set of Object.values(bandDraft.roles)) set.delete(b.id);
    bandDirty = true;
    renderBands();
  });
  $("#bandAdd").addEventListener("click", () => {
    if (bandDraft.bands.length >= 8) return;
    const last = bandDraft.bands[bandDraft.bands.length - 1];
    const lo = Math.min(10000, last ? last.hi_hz : 100);
    bandDraft.bands.push({ id: "", name: `Band ${bandDraft.bands.length + 1}`, lo_hz: lo, hi_hz: Math.min(20000, lo * 4), lo_db: -50, hi_db: -20 });
    bandDirty = true;
    renderBands();
  });
  $("#bandReset").addEventListener("click", () => { bandDirty = false; renderBands(); });
  $("#bandSave").addEventListener("click", saveBands);
}

function placeLane(i) {
  const b = bandDraft.bands[i];
  const el = $(`#bandViz [data-lane="${i}"]`);
  if (!el) return;
  el.style.left = hzPos(b.lo_hz);
  el.style.width = `calc(${hzPos(b.hi_hz)} - ${hzPos(b.lo_hz)})`;
  el.textContent = b.name;
}

const roundHz = (hz) => (hz < 100 ? Math.round(hz) : hz < 1000 ? Math.round(hz / 5) * 5 : Math.round(hz / 50) * 50);

// Bänder im Spektrum ziehen: Rand = Grenze, Mitte = ganzes Band verschieben (Breite in Oktaven bleibt)
function bindLaneDrag() {
  const viz = $("#bandViz");
  let drag = null;
  const fracAt = (x) => { const r = viz.getBoundingClientRect(); return Math.min(1, Math.max(0, (x - r.left) / r.width)); };
  const hzAt = (f) => HZ_MIN * Math.pow(HZ_MAX / HZ_MIN, f);
  viz.addEventListener("pointerdown", (ev) => {
    const lane = ev.target.closest("[data-lane]");
    if (!lane || ev.button > 0) return;
    const i = +lane.dataset.lane, b = bandDraft.bands[i];
    const r = lane.getBoundingClientRect();
    const edge = ev.clientX - r.left < 10 ? "lo" : r.right - ev.clientX < 10 ? "hi" : "move";
    drag = { i, edge, f0: fracAt(ev.clientX), lo: b.lo_hz, hi: b.hi_hz };
    ev.preventDefault();
    lane.setPointerCapture(ev.pointerId);
    lane.classList.add("dragging");
  });
  viz.addEventListener("pointermove", (ev) => {
    const lane = ev.target.closest("[data-lane]");
    if (!drag) {   // Cursor zeigt, was passiert
      if (lane) {
        const r = lane.getBoundingClientRect();
        lane.style.cursor = ev.clientX - r.left < 10 || r.right - ev.clientX < 10 ? "ew-resize" : "grab";
      }
      return;
    }
    const b = bandDraft.bands[drag.i];
    const f = fracAt(ev.clientX);
    if (drag.edge === "lo") b.lo_hz = Math.min(roundHz(hzAt(f)), Math.floor(b.hi_hz / 1.1));
    else if (drag.edge === "hi") b.hi_hz = Math.max(roundHz(hzAt(f)), Math.ceil(b.lo_hz * 1.1));
    else {
      const k = Math.pow(HZ_MAX / HZ_MIN, f - drag.f0);
      const lo = Math.max(10, drag.lo * k), hi = Math.min(24000, drag.hi * k);
      if (hi / lo >= (drag.hi / drag.lo) * 0.99) { b.lo_hz = roundHz(lo); b.hi_hz = roundHz(hi); }
    }
    b.lo_hz = Math.max(10, b.lo_hz); b.hi_hz = Math.min(24000, b.hi_hz);
    bandDirty = true;
    placeLane(drag.i);
    for (const k of ["lo_hz", "hi_hz"]) {
      const inp = $(`#bandRows input[data-band="${drag.i}"][data-k="${k}"]`);
      if (inp) inp.value = b[k];
    }
  });
  const end = () => {
    if (!drag) return;
    $$("#bandViz [data-lane]").forEach((el) => el.classList.remove("dragging"));
    drag = null;
  };
  viz.addEventListener("pointerup", end);
  viz.addEventListener("pointercancel", end);
}

// Live-Spektrum hinter den Bändern (Status kommt 4× pro Sekunde, dazwischen weich nachziehen)
let specCur = [];
function drawSpectrum() {
  const c = $("#bandSpec");
  if (!c || !active) return;
  const target = (audio && audio.spectrum) || [];
  if (specCur.length !== target.length) specCur = target.map(() => -100);
  for (let i = 0; i < target.length; i++) specCur[i] += (target[i] - specCur[i]) * 0.2;
  const w = c.clientWidth, h = c.clientHeight;
  if (!w || !h) return;
  const dpr = window.devicePixelRatio || 1;
  if (c.width !== Math.round(w * dpr)) { c.width = Math.round(w * dpr); c.height = Math.round(h * dpr); }
  const g = c.getContext("2d");
  g.setTransform(dpr, 0, 0, dpr, 0, 0);
  g.clearRect(0, 0, w, h);
  const n = specCur.length;
  if (!n) return;
  // Die Bins sind log-verteilt von 20 Hz bis 20 kHz, genau wie die Achse
  const bw = w / n;
  g.fillStyle = "rgba(91, 156, 255, 0.35)";
  for (let i = 0; i < n; i++) {
    const v = Math.min(1, Math.max(0, (specCur[i] + 84) / 84));
    const bh = v * h;
    g.fillRect(i * bw + 0.5, h - bh, Math.max(1, bw - 1), bh);
  }
}

async function saveBands() {
  const d = bandDraft;
  const taken = new Set(d.bands.map((b) => b.id).filter(Boolean));
  for (const b of d.bands) {
    b.name = b.name.trim() || "Band";
    if (!b.id) { b.id = bandId(b.name, taken); taken.add(b.id); }
  }
  const ids = new Set(d.bands.map((b) => b.id));
  const removed = store.state.settings.audio.bands.map((b) => b.id).filter((id) => !ids.has(id));
  if (removed.length) {
    try {
      const usage = await api("GET", "/api/audio/band-usage");
      const hits = removed.filter((id) => usage[id] && usage[id].length)
        .map((id) => `„${id}“: ${usage[id].join(", ")}`);
      if (hits.length && !confirm(`Diese Effekte nutzen gelöschte Bänder und liefern dort 0:\n\n${hits.join("\n")}\n\nTrotzdem speichern?`)) return;
    } catch (e) { toast(e.message, true); return; }
  }
  try {
    await api("PUT", "/api/settings", { audio: {
      bands: d.bands,
      ...Object.fromEntries(ROLES.map((r) => [r.setting, [...d.roles[r.key]].filter((id) => ids.has(id))])),
    } });
    bandDirty = false;
    toast("Frequenzbänder gespeichert");
  } catch (e) { toast(e.message, true); }
}

// ---------- Band-Profile: speichern, laden, exportieren, importieren ----------

let profiles = [];

async function loadProfiles(select) {
  try {
    profiles = (await api("GET", "/api/audio/profiles")).items;
  } catch (e) { toast(e.message, true); return; }
  renderProfiles(select);
}

function renderProfiles(select) {
  const sel = $("#bandProfile");
  const keep = select || sel.value;
  const opt = (p) => `<option value="${esc(p.id)}">${esc(p.name)}</option>`;
  const own = profiles.filter((p) => !p.builtin), fixed = profiles.filter((p) => p.builtin);
  sel.innerHTML = `<optgroup label="Musikrichtungen">${fixed.map(opt).join("")}</optgroup>`
    + (own.length ? `<optgroup label="Eigene">${own.map(opt).join("")}</optgroup>` : "");
  if (profiles.some((p) => p.id === keep)) sel.value = keep;
  profileInfo();
}

function profileInfo() {
  const p = profiles.find((x) => x.id === $("#bandProfile").value);
  $("#bandProfileDelete").disabled = !p || p.builtin;
  $("#bandProfileLoad").disabled = $("#bandProfileExport").disabled = !p;
  $("#bandProfileInfo").textContent = p
    ? `${p.description ? `${p.description} ` : ""}Bänder: ${p.bands.join(", ")}`
    : "";
}

async function applyProfile() {
  const p = profiles.find((x) => x.id === $("#bandProfile").value);
  if (!p) return;
  if (bandDirty && !confirm("Ungespeicherte Änderungen an den Bändern gehen verloren. Trotzdem laden?")) return;
  const removed = store.state.settings.audio.bands.map((b) => b.id).filter((id) => !p.band_ids.includes(id));
  if (removed.length) {
    try {
      const usage = await api("GET", "/api/audio/band-usage");
      const hits = removed.filter((id) => usage[id] && usage[id].length).map((id) => `„${id}“: ${usage[id].join(", ")}`);
      if (hits.length && !confirm(`Das Profil hat diese Bänder nicht. Diese Effekte nutzen sie und liefern dort 0:\n\n${hits.join("\n")}\n\nTrotzdem laden?`)) return;
    } catch (e) { toast(e.message, true); return; }
  }
  try {
    await api("POST", `/api/audio/profiles/${encodeURIComponent(p.id)}/apply`);
    bandDirty = false;
    toast(`Profil „${p.name}“ geladen`);
  } catch (e) { toast(e.message, true); }
}

async function saveProfile() {
  if (bandDirty) { toast("Erst die Bänder speichern, dann das Profil", true); return; }
  const cur = profiles.find((x) => x.id === $("#bandProfile").value && !x.builtin);
  const name = prompt("Name für das Profil (gleicher Name überschreibt):", cur ? cur.name : "");
  if (name == null) return;
  try {
    const r = await api("POST", "/api/audio/profiles", { name });
    profiles = r.items;
    renderProfiles(r.id);
    toast("Profil gespeichert");
  } catch (e) { toast(e.message, true); }
}

async function exportProfile() {
  const p = profiles.find((x) => x.id === $("#bandProfile").value);
  if (!p) return;
  try {
    const data = await api("GET", `/api/audio/profiles/${encodeURIComponent(p.id)}`);
    const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }));
    const a = document.createElement("a");
    a.href = url;
    a.download = `band-profil-${p.id.replace(/^builtin:/, "")}.json`;
    document.body.append(a);
    a.click();
    a.replaceWith();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  } catch (e) { toast(e.message, true); }
}

async function importProfile(e) {
  const file = e.target.files[0];
  e.target.value = "";
  if (!file) return;
  try {
    const r = await api("POST", "/api/audio/profiles/import", { text: await file.text() });
    profiles = r.items;
    renderProfiles(r.id);
    toast(`Profil importiert. Mit „Laden“ übernehmen.${r.notes.length ? ` ${r.notes.join(" ")}` : ""}`);
  } catch (err) { toast(err.message, true); }
}

async function deleteProfile() {
  const p = profiles.find((x) => x.id === $("#bandProfile").value);
  if (!p || p.builtin || !confirm(`Profil „${p.name}“ löschen?`)) return;
  try {
    await api("DELETE", `/api/audio/profiles/${encodeURIComponent(p.id)}`);
    await loadProfiles();
    toast("Profil gelöscht");
  } catch (e) { toast(e.message, true); }
}

function bindProfiles() {
  $("#bandProfile").addEventListener("change", profileInfo);
  $("#bandProfileLoad").addEventListener("click", applyProfile);
  $("#bandProfileSave").addEventListener("click", saveProfile);
  $("#bandProfileExport").addEventListener("click", exportProfile);
  $("#bandProfileImport").addEventListener("click", () => $("#bandProfileFile").click());
  $("#bandProfileFile").addEventListener("change", importProfile);
  $("#bandProfileDelete").addEventListener("click", deleteProfile);
  loadProfiles();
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
async function widenTempo() {
  const fix = audio && outsideFix(audio);
  if (!fix) return;
  const { text, ...patch } = fix;
  await saveAudio(patch);
  toast(`Tempo-Bereich ${text} BPM erweitert`);
}
const saveGain = debounce(() => saveAudio({ gain_db: parseFloat($("#gain").value) }), 300);

function renderSettings() {
  const a = store.state.settings.audio;
  renderHitSettings(a);
  $("#gain").value = a.gain_db;
  $("#gainVal").textContent = `${a.gain_db.toFixed(1)} dB`;
  $("#playOutput").checked = a.play_output;
  $("#exclusive").checked = a.wasapi_exclusive;
  if (!$("#asio").disabled) $("#asio").checked = a.asio;
  const fixed = a.level_mode === "fixed";
  $$("#levelMode [data-mode]").forEach((b) => b.classList.toggle("active", b.dataset.mode === a.level_mode));
  $("#autoMeters").hidden = fixed;
  $("#dbMeters").hidden = !fixed;
  buildMeters();
  renderBands();
  const f = $("#audioSettings");
  const num = (name, label, v, step, hint = "", unit = null) =>
    `<label>${esc(label)}${unit
      ? `<span class="with-unit"><input type="number" name="${name}" step="${step}" value="${v}">${unitSelect(`name="${unit}"`, a[unit])}</span>`
      : `<input type="number" name="${name}" step="${step}" value="${v}">`}${hint ? `<span class="hint">${esc(hint)}</span>` : ""}</label>`;
  const bass = bandNames(a, a.section_bands), hm = bandNames(a, a.buildup_bands);
  const measure = `<label>Bass weg heißt
      <select name="breakdown_measure">
        <option value="short" ${a.breakdown_measure !== "avg" ? "selected" : ""}>kurzer Pegel: die ganze Mindestdauer darunter</option>
        <option value="avg" ${a.breakdown_measure === "avg" ? "selected" : ""}>Durchschnitt der letzten 1,5 s darunter (träger)</option>
      </select><span class="hint">Kurz: Breakdown, sobald ${esc(bass)} z. B. 1 Beat lang fehlt. Kurze Lücken zählen dann auch</span></label>`;
  const dnb = a.section_model === "dnb";
  const model = `<label>Abschnitte
      <select name="section_model">
        <option value="classic" ${dnb ? "" : "selected"}>Normal, Breakdown, Build-up, Drop</option>
        <option value="dnb" ${dnb ? "selected" : ""}>DnB: Drop, Breakdown, ruhige Phase, Build-up (kein Normal)</option>
      </select><span class="hint">DnB: Drop, solange ${esc(bass)} da ist. Breakdown, sobald er fehlt. Ruhige Phase, wenn auch Kick und Snare fehlen</span></label>
    ${dnb ? num("quiet_phase_s", "Ruhige Phase: ohne Kick/Snare mindestens", a.quiet_phase_s, 0.1, "Kick und Snare aus der Karte „Treffer“", "quiet_phase_unit") : ""}`;
  const quietHint = a.breakdown_measure === "avg" ? "Durchschnitt der letzten 1,5 s" : "Kurzer Pegel, die ganze Mindestdauer lang";
  const sections = fixed
    ? `<h3 class="full">Fester Pegel (dBFS)</h3>
      ${num("volume_lo", "Gesamt: 0 % bei", a.volume_range.lo_db, 1, "Bereiche der Bänder: Karte „Frequenzbänder“")}
      ${num("volume_hi", "Gesamt: 100 % bei", a.volume_range.hi_db, 1)}
      <h3 class="full">Abschnitte (dBFS)</h3>
      ${num("quiet_db", `Ruhige Stelle: ${bass} unter`, a.quiet_db, 1, quietHint)}
      ${num("min_breakdown_s", "Ruhige Stelle mindestens", a.min_breakdown_s, 0.1, "In 0,1-Schritten, Sekunden, Beats oder Takte", "min_breakdown_unit")}
      ${measure}
      ${model}
      ${num("buildup_db", `Build-up: ${hm} über`, a.buildup_db, 1, "Nur in einer ruhigen Stelle, Ø der letzten 1 s")}
      ${num("drop_db", `Drop: ${bass} über`, a.drop_db, 1, "Nur nach einer ruhigen Stelle. Muss über der Schwelle für ruhige Stellen liegen")}
      ${num("drop_hold_s", "Drop-Phase", a.drop_hold_s, 1, "", "drop_hold_unit")}
      ${num("noise_floor_db", "Stille unter (dB)", a.noise_floor_db, 1)}
      <h3 class="full">Allgemein</h3>`
    : `${num("breakdown_ratio", "Breakdown unter (Anteil Bass)", a.breakdown_ratio, 0.05)}
      ${num("min_breakdown_s", "Breakdown mindestens", a.min_breakdown_s, 0.1, "In 0,1-Schritten, Sekunden, Beats oder Takte", "min_breakdown_unit")}
      ${measure}
      ${model}
      ${num("drop_ratio", "Drop ab (Anteil Bass)", a.drop_ratio, 0.05)}
      ${num("drop_hold_s", "Drop-Phase", a.drop_hold_s, 1, "", "drop_hold_unit")}
      ${num("noise_floor_db", "Stille unter (dB)", a.noise_floor_db, 1)}`;
  f.innerHTML = `
    ${fixed ? sections : ""}
    ${num("bpm_min", "BPM min", a.bpm_min, 1, "Erkanntes halbes/doppeltes Tempo wird in diesen Bereich gefaltet")}
    ${num("bpm_max", "BPM max", a.bpm_max, 1)}
    ${num("default_bpm", "Standard-BPM", a.default_bpm, 1, "Tempo ohne Musik")}
    <label>Beat-Raster
      <select name="beat_grid">
        <option value="straight" ${a.beat_grid !== "twostep" ? "selected" : ""}>Gerade 4/4</option>
        <option value="twostep" ${a.beat_grid === "twostep" ? "selected" : ""}>DnB Two-Step (3. Schlag ½ später)</option>
      </select><span class="hint">Für alle Beat-Auslöser in Effekten und MIDI. Two-Step: der 3. Schlag kommt einen halben Beat später, wie die zweite Kick im DnB</span></label>
    ${num("beat_hp_hz", "aubio hört ab (Hz)", a.beat_hp_hz, 50, "Nur mit aubio: hört oberhalb (Snare, Hi-Hats) statt auf den Dauer-Bass. 0 = ganzes Signal")}
    ${num("tempo_min_confidence", "Tempo: Mindest-Sicherheit", a.tempo_min_confidence, 0.1, "Tempo-Schätzungen darunter werden ignoriert (Musik mit Beat meist 0,6–1,8). Sicherheit steht oben bei „Tempo“")}
    ${num("beat_min_confidence", "aubio: Mindest-Sicherheit", a.beat_min_confidence, 0.1, "Nur mit aubio: erkannte Beats darunter ziehen die Phase nicht nach")}
    ${num("latency_comp_ms", "Licht-Vorlauf (ms)", a.latency_comp_ms, 1, "So lange braucht ein Bild bis zu den LEDs (WLAN, WLED). Takt-Effekte und Dateien kommen um so viel früher. Messen: Geräte → Latenz messen")}
    ${num("level_attack_ms", "Pegel Anstieg (ms)", a.level_attack_ms, 1)}
    ${num("level_release_ms", "Pegel Abklingen (ms)", a.level_release_ms, 10)}
    ${fixed ? "" : sections}
    <label class="check"><input type="checkbox" name="autostart" ${a.source === "live" ? "checked" : ""}> Live-Eingang beim Start öffnen</label>
    <div class="full row end"><button class="btn primary" type="submit">Speichern</button></div>`;
}

async function saveTuning(ev) {
  ev.preventDefault();
  const f = new FormData(ev.target);
  const patch = {};
  for (const k of ["bpm_min", "bpm_max", "default_bpm", "latency_comp_ms", "level_attack_ms", "level_release_ms",
    "breakdown_ratio", "min_breakdown_s", "quiet_phase_s", "drop_ratio", "drop_hold_s", "noise_floor_db", "quiet_db", "buildup_db", "drop_db",
    "beat_hp_hz", "beat_min_confidence", "tempo_min_confidence"]) {
    if (f.has(k)) patch[k] = parseFloat(f.get(k));
  }
  for (const k of ["min_breakdown_unit", "drop_hold_unit", "breakdown_measure", "section_model", "quiet_phase_unit", "beat_grid"]) if (f.has(k)) patch[k] = f.get(k);
  if (f.has("volume_lo")) patch.volume_range = { lo_db: parseFloat(f.get("volume_lo")), hi_db: parseFloat(f.get("volume_hi")) };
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

/** Tempo liegt wohl außerhalb von BPM min/max (z. B. 190 bei max 185): Hinweis mit Knopf zum Erweitern. */
function outsideFix(a) {
  const st = store.state && store.state.settings.audio;
  const t = a.tempo_outside;
  if (!st || !t || a.manual) return null;
  if (t > st.bpm_max) return { bpm_max: Math.min(300, Math.ceil((t + 5) / 5) * 5), text: `bis ${Math.min(300, Math.ceil((t + 5) / 5) * 5)}` };
  if (t < st.bpm_min) return { bpm_min: Math.max(40, Math.floor((t - 5) / 5) * 5), text: `ab ${Math.max(40, Math.floor((t - 5) / 5) * 5)}` };
  return null;
}

function renderTempoOutside(a) {
  const btn = $("#tempoOutside");
  const fix = outsideFix(a);
  btn.hidden = !fix;
  if (!fix) return;
  const st = store.state.settings.audio;
  btn.textContent = `Läuft wohl mit ${Math.round(a.tempo_outside)} BPM · Bereich ${st.bpm_min}–${st.bpm_max} · ${fix.text} erweitern`;
  btn.title = "Die Tempo-Erkennung zählt nur zwischen BPM min und max. Die Musik passt knapp daneben besser. "
    + "Antippen erweitert den Bereich (Feineinstellung → BPM min/max).";
}

function bar(el, v) { el.style.width = `${Math.round(Math.min(1, Math.max(0, v)) * 100)}%`; }

function renderStatus() {
  const a = audio;
  renderAsio();
  $("#bpmHead").innerHTML = `${a.bpm.toFixed(1)}<span class="unit"> BPM</span>`;
  $("#bpmBig").textContent = a.bpm.toFixed(1);
  const minConf = store.state ? store.state.settings.audio.tempo_min_confidence : 0.4;
  const quiet = a.source.kind === "off";
  $("#tempoMode").textContent = a.manual ? "manuell (Tap)"
    : quiet ? "automatisch · keine Quelle"
    : `automatisch${a.tempo_source === "auto" ? "" : " · sucht noch"} · Sicherheit ${a.confidence.toFixed(1)}${a.confidence < minConf ? ` (zählt erst ab ${minConf})` : ""}`;
  if (document.activeElement !== $("#bpmSet")) $("#bpmSet").value = a.bpm.toFixed(1);
  renderTempoOutside(a);
  const src = a.source;
  $("#srcOff").classList.toggle("active", src.kind === "off");
  $("#srcLive").classList.toggle("active", src.kind === "live");
  let info = "Keine Quelle: Pegel sind 0, die Taktuhr läuft mit dem eingestellten Tempo.";
  if (src.kind === "live") info = `${src.loopback ? "Mithören" : "Live"}: ${src.device} · ${src.hostapi}${src.exclusive ? " exklusiv" : ""} · ${src.samplerate} Hz · Treiberlatenz ${src.latency_ms} ms${src.note ? ` · ${src.note}` : ""}`;
  if (src.kind === "file") info = `Datei: ${src.file} · ${src.audible ? "hörbar" : "stumm"}${src.output_error ? ` (${src.output_error})` : ""}`;
  $("#srcInfo").textContent = info;
  $("#audioError").textContent = a.error || "";
  if (store.state) {
    buildMeters();
    if (store.state.settings.audio.level_mode === "fixed") renderDbMeters(a);
    $$("#autoMeters [data-lvl], #dbMeters [data-lvl]").forEach((el) => bar(el, a.levels[el.dataset.lvl] || 0));
    $$("#liveBands [data-lvl]").forEach((el) => { el.style.height = `${Math.round(Math.min(1, Math.max(0, a.levels[el.dataset.lvl] || 0)) * 100)}%`; });
  }
  bar($("#lvl-db"), (a.level_db + 60) / 60);
  $("#dbVal").textContent = a.level_db > -119 ? `${a.level_db.toFixed(0)} dB` : "–";
  $("#clip").hidden = !a.clipping;
  const sec = $("#section");
  sec.textContent = SECTION_LABELS[a.section] || a.section;
  sec.className = `section-badge s-${a.section}`;
  bar($("#buildupBar"), a.buildup);
  $("#drops").textContent = a.drops;
  renderHits(a);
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
  if (active) drawSpectrum();
  animateHits();
}

// ---------- Treffer ----------

function initHits() {
  $("#hitLamps").innerHTML = HITS.map((h) => `
    <div class="hit-lamp" data-hit="${h.key}">
      <span class="hit-light"></span>
      <span class="hit-name">${esc(h.label)}</span>
      <span class="hit-count mono" data-hit-count="${h.key}">0</span>
    </div>`).join("");
  $("#hitTune").innerHTML = HITS.filter((h) => h.sens).map((h) => `
    <label class="hit-row">${esc(h.label)}
      <span class="hit-meter" title="Pegelsprung im Verhältnis zur Schwelle"><i data-hit-meter="${h.key}"></i><b></b></span>
      <span class="range" title="Empfindlichkeit: rechts zählen auch leisere Schläge">
        <input type="range" min="0" max="1" step="0.05" data-hit-sens="${h.sens}" aria-label="Empfindlichkeit ${esc(h.label)}">
        <span class="readout" data-hit-sens-out="${h.sens}"></span>
      </span>
    </label>`).join("");
  for (const el of $$("[data-hit-sens]")) {
    const save = debounce(() => saveAudio({ [el.dataset.hitSens]: parseFloat(el.value) }), 250);
    el.addEventListener("input", () => { $(`[data-hit-sens-out="${el.dataset.hitSens}"]`).textContent = `${Math.round(el.value * 100)} %`; save(); });
  }
  $$("#hitsView [data-view]").forEach((b) => b.addEventListener("click", () => {
    hitsView = b.dataset.view;
    localStorage.setItem("audio.hits", hitsView);
    renderHitsView();
  }));
  renderHitsView();
}

function renderHitsView() {
  $$("#hitsView [data-view]").forEach((b) => b.classList.toggle("active", b.dataset.view === hitsView));
  $("#hitsCard").classList.toggle("pro", hitsView === "pro");
}

function renderHitSettings(a) {
  for (const el of $$("[data-hit-sens]")) {
    if (document.activeElement === el) continue;
    el.value = a[el.dataset.hitSens] ?? 0.5;
    $(`[data-hit-sens-out="${el.dataset.hitSens}"]`).textContent = `${Math.round(el.value * 100)} %`;
  }
  for (const h of HITS.filter((x) => x.role)) {
    const off = !(a[h.role] || []).length;
    const lamp = $(`[data-hit="${h.key}"]`);
    lamp.classList.toggle("off", off);
    lamp.title = off ? `Keine Bänder für ${h.label.split(" ")[0]} angehakt (Karte „Frequenzbänder“)` : "";
  }
}

function hitAgo(key) {
  const h = audio && audio.hits;
  if (!h || h.ago[key] == null) return null;
  return h.ago[key] + (performance.now() - audioAt) / 1000;
}

function animateHits() {
  if (!audio || !audio.hits) return;
  for (const h of HITS) {
    const ago = hitAgo(h.key);
    const f = ago == null ? 0 : Math.max(0, 1 - ago / (h.role ? 1.2 : HIT_FLASH_S));
    const lamp = $(`[data-hit="${h.key}"]`);
    if (lamp) lamp.style.setProperty("--flash", f.toFixed(3));
    const dot = $(`[data-hit-dot="${h.key}"]`);
    if (dot) dot.style.setProperty("--flash", f.toFixed(3));
  }
  if (active && hitsView === "pro") drawHitLane();
}

function renderHits(a) {
  const h = a.hits;
  if (!h) return;
  for (const x of HITS) $(`[data-hit-count="${x.key}"]`).textContent = h.counts[x.key] ?? 0;
  for (const [k, v] of Object.entries(h.meter || {})) {
    const el = $(`[data-hit-meter="${k}"]`);
    if (el) el.style.width = `${Math.min(100, v / 2 * 100)}%`;
  }
}

function drawHitLane() {
  const cv = $("#hitLane");
  const w = cv.clientWidth;
  if (!w) return;
  const dpr = window.devicePixelRatio || 1;
  if (cv.width !== Math.round(w * dpr)) { cv.width = Math.round(w * dpr); cv.height = Math.round(96 * dpr); }
  const ctx = cv.getContext("2d");
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, w, 96);
  const css = getComputedStyle(document.documentElement);
  const line = css.getPropertyValue("--line").trim() || "#262a31";
  const muted = css.getPropertyValue("--muted").trim() || "#888";
  const accent = css.getPropertyValue("--accent").trim() || "#5b9cff";
  const warn = css.getPropertyValue("--warn").trim() || "#ffb020";
  const rowH = 96 / HITS.length;
  const labelW = 70;
  const span = 4;
  const elapsed = (performance.now() - audioAt) / 1000;
  ctx.font = "11px 'IBM Plex Sans Condensed', sans-serif";
  ctx.textBaseline = "middle";
  // Taktgitter: jeder Beat ein Strich, rechts = jetzt
  const bpm = audio.bpm || 120;
  const pos = audio.beat_pos + elapsed * bpm / 60;
  ctx.strokeStyle = line;
  for (let b = Math.floor(pos); b > pos - span * bpm / 60 - 1; b--) {
    const ago = (pos - b) * 60 / bpm;
    const x = w - (ago / span) * (w - labelW);
    if (x < labelW) break;
    ctx.globalAlpha = b % 4 === 0 ? 0.9 : 0.4;
    ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, 96); ctx.stroke();
  }
  ctx.globalAlpha = 1;
  HITS.forEach((h, i) => {
    const y = i * rowH + rowH / 2;
    ctx.fillStyle = muted;
    ctx.fillText(h.label.split(" ")[0], 4, y);
  });
  for (const [ago0, key] of audio.hits.recent || []) {
    const i = HITS.findIndex((h) => h.key === key);
    if (i < 0) continue;
    const ago = ago0 + elapsed;
    if (ago > span) continue;
    const x = w - (ago / span) * (w - labelW);
    ctx.fillStyle = HITS[i].role ? warn : accent;
    ctx.fillRect(x - 2, i * rowH + 4, 4, rowH - 8);
  }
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
        <a class="btn small icon" href="/api/audio/files/${encodeURIComponent(f.name)}/zip" download title="Als ZIP herunterladen (mit Tempo-Protokoll, falls aufgenommen)" aria-label="${esc(f.name)} herunterladen">${icon("download")}</a>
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
  c.fillStyle = "#08090b"; c.fillRect(0, 0, tlW, tlH);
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
      c.fillStyle = "#363b44"; c.fillRect(i * bw, tlH - v, Math.max(1, bw), v);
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
    c.fillStyle = "#6a717c"; c.font = "12px system-ui";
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
