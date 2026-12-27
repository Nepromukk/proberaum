// Tab „Audio“ als Signalweg in Reitern: Die Live-Leiste oben ist zugleich die Navigation
// (Eingang › Bänder › Treffer › Tempo › Abschnitte, dazu Dateien). Jeder Reiter zeigt links, was ankommt,
// und rechts, was man einstellt. Felder speichern beim Verlassen, die Bänder mit „Speichern“.
// Darüber die Profil-Leiste (Profil umfasst Bänder, Rollen, Tempo-Bereich, Beat-Erkennung und Abschnitte).
// Dazu BPM/Beat-Anzeige und Tap in der Kopfzeile. Layout: design-system/pages/audio.md

import { $, $$, action, api, debounce, esc, icon, on, store, toast, unitSelect } from "./core.js";

const SECTION_LABELS = { silence: "Stille", normal: "Normal", breakdown: "Breakdown", quiet: "Ruhige Phase", buildup: "Build-up", drop: "DROP" };
const STEPS = ["eingang", "baender", "treffer", "tempo", "abschnitte", "dateien"];
// Abschnitts-Modelle: Reihenfolge für die Anzeige und Erklärung
const MODELS = {
  dnb: { flow: ["drop", "breakdown", "quiet", "buildup"],
    hint: "Immer einer von vier Abschnitten, kein Normal. Der Drop hat Vorrang: Kommt der Bass zurück, ist sofort Drop." },
  classic: { flow: ["normal", "breakdown", "buildup", "drop"],
    hint: "Normal, Breakdown, Build-up, Drop. Nach der Drop-Phase geht es zurück auf Normal." },
};
// Fester Pegelmodus: Anzeige von -72 bis 0 dBFS. Automatisch: Anteil am üblichen Bass-Pegel 0 bis 1,5
const DB_MIN = -72, DB_MAX = 0, RATIO_MAX = 1.5;
// Zuordnung der Bänder: Bass/Build-up steuern die Abschnitte, Synth/Vocal/Hi-Hats sind eigene Quellen für Effekte
const ROLES = [
  { key: "section", setting: "section_bands", label: "Bass", title: "Zählt für Breakdown, Drop und Taktanfang" },
  { key: "buildup", setting: "buildup_bands", label: "Build-up", title: "Zählt für den Build-up" },
  { key: "synth", setting: "synth_bands", label: "Synth", title: "Quelle „Synth (Rolle)“ in Effekten: lautestes der angehakten Bänder" },
  { key: "vocal", setting: "vocal_bands", label: "Vocal", title: "Quelle „Vocal (Rolle)“ in Effekten: lautestes der angehakten Bänder" },
  { key: "hihat", setting: "hihat_bands", label: "Hi-Hats", title: "Quelle „Hi-Hats (Rolle)“ in Effekten: lautestes der angehakten Bänder" },
];
const SOURCE_ROLES = ROLES.filter((r) => !["section", "buildup"].includes(r.key));
const bandNames = (a, ids) => ids.map((id) => (a.bands.find((b) => b.id === id) || { name: id }).name).join("+");
// Treffer-Erkennung (Kick, Snare) und Einsätze (Hi-Hats, Vocal)
const HITS = [
  { key: "kick_hit", label: "Kick", sens: "kick_sensitivity" },
  { key: "snare_hit", label: "Snare", sens: "snare_sensitivity" },
  { key: "hihat_on", label: "Hi-Hats setzen ein", role: "hihat_bands" },
  { key: "vocal_on", label: "Vocal setzt ein", role: "vocal_bands" },
];
const HIT_FLASH_S = 0.18;

let audio = null;          // letzter Audio-Status
let audioAt = 0;           // Empfangszeitpunkt (performance.now)
let timeline = null;
let timelineFile = null;
let active = false;        // Tab Audio offen
let step = STEPS.includes(localStorage.getItem("audio.step")) ? localStorage.getItem("audio.step") : "eingang";
let meterSig = "";
let secSig = "";

export function initAudio() {
  on("live", (l) => {
    if (!l || !l.audio) return;
    audio = l.audio;
    audioAt = performance.now();
    renderStatus();
    maybeLoadTimeline();
  });
  on("state", () => { renderSettings(); renderDevices(); checkProfileChanged(); });
  initHits();
  on("tab", (name) => {
    active = name === "audio";
    if (active) { loadDevices(); loadFiles(); showStep(step); }
  });

  // Kopfzeile
  for (const id of ["#tapBtn", "#tapMenu"]) $(id).addEventListener("click", () => action("tempo.tap"));
  document.addEventListener("keydown", (e) => {
    if (e.key === "t" && !["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement.tagName)) action("tempo.tap");
  });

  bindSteps();
  bindFields();
  showStep(step);

  // Eingang
  $("#srcOff").addEventListener("click", () => api("DELETE", "/api/audio/source").catch((e) => toast(e.message, true)));
  $("#srcLive").addEventListener("click", async () => {
    try { await api("POST", "/api/audio/live", { device: $("#inDevice").value || null }); toast("Live-Eingang läuft"); }
    catch (e) { toast(e.message, true); }
  });
  $("#srcFile").addEventListener("click", () => showStep("dateien"));
  $("#inDevice").addEventListener("change", (e) => saveAudio({ input_device: e.target.value || null }));
  $("#outDevice").addEventListener("change", (e) => saveAudio({ output_device: e.target.value || null }));
  $("#inRefresh").addEventListener("click", refreshDevices);
  $("#outRefresh").addEventListener("click", refreshDevices);
  $("#playOutput").addEventListener("change", (e) => saveAudio({ play_output: e.target.checked }));
  $("#exclusive").addEventListener("change", (e) => saveAudio({ wasapi_exclusive: e.target.checked }));
  $("#autostart").addEventListener("change", (e) => saveField("source", e.target.checked ? "live" : "off"));
  $("#asio").addEventListener("change", setAsio);
  $("#gain").addEventListener("input", (e) => { $("#gainVal").textContent = `${(+e.target.value).toFixed(1)} dB`; saveGain(); });

  // Bänder und Pegel
  $("#levelMode").addEventListener("click", (e) => {
    const b = e.target.closest("[data-mode]");
    if (b) saveAudio({ level_mode: b.dataset.mode });
  });
  $("#calToggle").addEventListener("click", () => {
    const open = $("#calCard").hidden;
    $("#calCard").hidden = !open;
    $("#calToggle").setAttribute("aria-expanded", String(open));
  });
  bindBands();
  bindLaneDrag();
  bindDbDrag($("#bandRows"));
  bindDbDrag($("#secMeters"));
  bindProfiles();

  // Tempo
  $("#bigTap").addEventListener("click", () => action("tempo.tap"));
  $("#tempoAuto").addEventListener("click", () => action("tempo.auto"));
  $("#tempoOutside").addEventListener("click", widenTempo);
  $("#bpmSet").addEventListener("change", (e) => { const v = parseFloat(e.target.value); if (v > 0) action("tempo.set", { bpm: v }); });
  bindConfDrag();

  // Dateien, Aufnahme, Fader
  $("#recBtn").addEventListener("click", () => action("audio.record", { on: !(audio && audio.recording) }));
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
  $$("[data-fader]").forEach((el) => el.addEventListener("input", () =>
    action("fader.set", { index: +el.dataset.fader, value: parseFloat(el.value) })));

  requestAnimationFrame(animate);
}

// ---------- Reiter (Live-Leiste) ----------

function showStep(name, focus = false) {
  if (!STEPS.includes(name)) name = "eingang";
  step = name;
  try { localStorage.setItem("audio.step", name); } catch { /* egal */ }
  for (const b of $$("#audioLive [data-astep]")) {
    const on = b.dataset.astep === name;
    b.setAttribute("aria-selected", String(on));
    b.tabIndex = on ? 0 : -1;
  }
  for (const p of $$("#tab-audio .audio-panel")) p.hidden = p.id !== `ap-${name}`;
  const btn = $(`#as-${name}`), strip = $("#audioLive");
  if (focus) btn.focus();
  // Handy: Die Leiste wischt seitlich, der gewählte Schritt bleibt sichtbar
  if (strip.scrollWidth > strip.clientWidth
    && (btn.offsetLeft < strip.scrollLeft || btn.offsetLeft + btn.offsetWidth > strip.scrollLeft + strip.clientWidth)) {
    strip.scrollLeft = Math.max(0, btn.offsetLeft - 24);
  }
  if (name === "dateien") resizeTimeline();
  // Leiste klebt oben: Ist der Reiter darunter weggescrollt, zu seinem Anfang springen
  const panel = $(`#ap-${name}`);
  if (active && panel) {
    const gap = panel.getBoundingClientRect().top - strip.getBoundingClientRect().bottom;
    if (gap < 0) window.scrollBy(0, gap - 8);
  }
}

function bindSteps() {
  const strip = $("#audioLive");
  strip.addEventListener("click", (e) => {
    const b = e.target.closest("[data-astep]");
    if (b) showStep(b.dataset.astep);
  });
  strip.addEventListener("keydown", (e) => {
    const i = STEPS.indexOf(step);
    const to = { ArrowRight: i + 1, ArrowLeft: i - 1, Home: 0, End: STEPS.length - 1 }[e.key];
    if (to == null) return;
    e.preventDefault();
    showStep(STEPS[(to + STEPS.length) % STEPS.length], true);
  });
  $("#tab-audio").addEventListener("click", (e) => {
    const go = e.target.closest("[data-astep-go]");
    if (go) showStep(go.dataset.astepGo);
  });
}

// ---------- Felder: speichern beim Verlassen ----------

const getKey = (a, key) => key.split(".").reduce((o, k) => (o == null ? o : o[k]), a);

function bindFields() {
  // Einheiten-Auswahl (Sekunden, Beats, Takte) einsetzen
  for (const el of $$("#tab-audio [data-unit]")) el.outerHTML = unitSelect(`data-a="${esc(el.dataset.unit)}"`, "s");
  const tab = $("#tab-audio");
  tab.addEventListener("change", (e) => {
    const el = e.target.closest("[data-a]");
    if (!el) return;
    const v = el.type === "number" ? parseFloat(el.value) : el.value;
    if (el.type === "number" && !Number.isFinite(v)) { renderSettings(true); return; }
    saveField(el.dataset.a, v);
  });
  tab.addEventListener("click", (e) => {
    const b = e.target.closest("[data-seg] [data-v]");
    if (b) saveField(b.closest("[data-seg]").dataset.seg, b.dataset.v);
  });
}

async function saveField(key, v) {
  const a = store.state.settings.audio;
  if (getKey(a, key) === v) return;
  const patch = key.startsWith("volume_range.") ? { volume_range: { ...a.volume_range, [key.split(".")[1]]: v } } : { [key]: v };
  if (await saveAudio(patch)) toast("Gespeichert");
}

async function saveAudio(patch) {
  try { await api("PUT", "/api/settings", { audio: patch }); return true; }
  catch (e) { toast(e.message, true); renderSettings(true); return false; }
}

// ---------- Pegel je Band: live in den Band-Zeilen, im festen Modus mit Bereich zum Ziehen ----------

const dbPos = (db) => `${(Math.min(1, Math.max(0, (db - DB_MIN) / (DB_MAX - DB_MIN))) * 100).toFixed(2)}%`;
const ratioPos = (r) => `${(Math.min(1, Math.max(0, r / RATIO_MAX)) * 100).toFixed(2)}%`;
const fmtDb = (db) => (db <= -119 ? "–" : `${db.toFixed(0)} dB`);
const fmtRatio = (r) => r.toFixed(2).replace(".", ",");

/** Bereich (0 %/100 %) eines Bands: im Entwurf, solange die Bänder ungespeichert sind, sonst gespeichert. */
function rangeOf(id) {
  const a = store.state.settings.audio;
  if (id === "volume") return a.volume_range;
  return (bandDraft && bandDraft.bands.find((b) => b.id === id)) || a.bands.find((b) => b.id === id);
}

/** Leiste (Bänder) und Rollen-Pegel neu bauen, wenn sich Bänder oder Rollen geändert haben. */
function buildMeters() {
  const a = store.state.settings.audio;
  const sig = JSON.stringify([a.bands.map((b) => [b.id, b.name]), ROLES.map((r) => a[r.setting])]);
  if (sig === meterSig) return;
  meterSig = sig;
  const rows = [...a.bands.map((b) => ({ id: b.id, name: b.name })), { id: "volume", name: "Gesamt" }];
  $("#liveBands").innerHTML = rows.map((r) =>
    `<span class="al-band" title="${esc(r.name)}"><span class="al-band-track"><i data-lvl="${esc(r.id)}" data-vert></i></span><span class="al-band-name">${esc(r.name)}</span></span>`).join("");
  $("#roleMeters").innerHTML = SOURCE_ROLES.map((r) => {
    const from = bandNames(a, a[r.setting]);
    return `<label title="${esc(r.title)}">${esc(r.label)}<span class="meter"><i data-lvl="${r.key}"></i></span>`
      + `<span class="muted small">${from ? `aus ${esc(from)}` : "kein Band (liefert 0)"}</span></label>`;
  }).join("");
}

function renderBandLevels(a) {
  const st = store.state.settings.audio;
  if (st.level_mode !== "fixed") {
    for (const el of $$("#bandRows [data-lvl-pct]")) el.textContent = `${Math.round((a.levels[el.dataset.lvlPct] || 0) * 100)} %`;
    return;
  }
  for (const el of $$("#bandRows [data-dbm]")) {
    const id = el.dataset.dbm, r = rangeOf(id);
    if (!r) continue;
    const db = a.db && a.db[id] != null ? a.db[id] : -120;   // -120 = kein Signal
    if (!dbDrag || dbDrag.row !== el) setRange(el, r.lo_db, r.hi_db);
    el.querySelector(".bar").style.width = dbPos(db);
    if (!dbDrag || dbDrag.row !== el) {
      el.querySelector(".readout").textContent = db <= -119 ? "–" : `${db.toFixed(0)} dB · ${Math.round((a.levels[id] || 0) * 100)} %`;
    }
  }
}

function setRange(el, lo, hi) {
  const r = el.querySelector(".range");
  r.style.left = dbPos(lo);
  r.style.width = `calc(${dbPos(hi)} - ${dbPos(lo)})`;
}

// ---------- Abschnitte: Messwerte mit Schwellen-Strichen ----------

/** Messwerte der Abschnitts-Erkennung und ihre Schwellen. Fest: dBFS, Automatisch: Anteil am üblichen Bass-Pegel.
 *  „Bass weg heißt“ entscheidet, ob der Breakdown am kurzen Pegel oder am Durchschnitt hängt. */
function sectionRows(a) {
  const bass = bandNames(a, a.section_bands), hm = bandNames(a, a.buildup_bands);
  const short = a.breakdown_measure !== "avg";
  if (a.level_mode === "fixed") {
    return [
      { key: short ? "bass_fast_db" : "bass_slow_db", label: `${bass} ${short ? "kurz" : "Ø 1,5 s"}`, mark: "quiet", setting: "quiet_db", below: true,
        title: "Breakdown, wenn der Pegel die Mindestdauer lang unter dem blauen Strich liegt" },
      { key: "hm_db", label: `${hm} Ø 1 s`, mark: "buildup", setting: "buildup_db",
        title: "Build-up (nur aus Breakdown heraus), wenn der Pegel über dem gelben Strich liegt" },
      { key: "bass_fast_db", label: `${bass} kurz`, mark: "drop", setting: "drop_db",
        title: "Drop (nach einem Breakdown), wenn der Pegel über den roten Strich springt" },
    ];
  }
  return [
    { key: short ? "ratio_fast" : "ratio_slow", label: `${bass} ${short ? "kurz" : "Ø"} / üblich`, mark: "quiet", setting: "breakdown_ratio", below: true, ratio: true,
      min: 0.05, max: 0.95, title: "Breakdown, wenn der Bass die Mindestdauer lang unter dem blauen Strich liegt (Anteil am üblichen Pegel)" },
    { key: "ratio_fast", label: `${bass} kurz / üblich`, mark: "drop", setting: "drop_ratio", ratio: true,
      min: 0.05, max: RATIO_MAX, title: "Drop (nach einem Breakdown), wenn der Bass über den roten Strich springt" },
  ];
}

function buildSecMeters() {
  const a = store.state.settings.audio;
  const rows = sectionRows(a);
  const sig = JSON.stringify([a.level_mode, rows.map((r) => [r.key, r.label])]);
  if (sig === secSig) return;
  secSig = sig;
  const ratio = a.level_mode !== "fixed";
  const ticks = ratio ? [0, 0.5, 1, 1.5].map((r) => `<span style="left:${ratioPos(r)}">${fmtRatio(r)}</span>`)
    : [-72, -48, -24, 0].map((d) => `<span style="left:${dbPos(d)}">${d}</span>`);
  $("#secMeters").innerHTML = `<div class="dbm"><span></span><span class="dbm-scale">${ticks.join("")}</span><span class="readout">${ratio ? "Anteil" : "dBFS"}</span></div>`
    + rows.map((r) => `<div class="dbm" data-dbm="sec:${r.setting}" title="${esc(r.title)}"><span>${esc(r.label)}</span>
      <span class="dbm-track"><i class="mark ${r.mark}"></i><i class="bar"></i></span><span class="readout"></span></div>`).join("");
  $("#secMetersHint").textContent = ratio
    ? "Automatisch: Bass im Verhältnis zum üblichen Pegel, den das Programm aus der Musik lernt. Striche ziehen = Schwelle setzen: blau Breakdown, rot Drop. Gespeichert beim Loslassen."
    : "Striche ziehen = Schwelle setzen: blau Breakdown, gelb Build-up, rot Drop. Der Balken färbt sich, wenn die Schwelle gerade greift. Gespeichert beim Loslassen.";
}

function renderSecMeters(a) {
  const st = store.state.settings.audio;
  // Farbig nur, wenn die Schwelle gerade zählt: Build-up und Drop gibt es nur nach einem Breakdown
  const armed = ["breakdown", "buildup", "quiet"].includes(a.section);
  const counts = { quiet: !armed, buildup: armed, drop: armed || a.section === "drop" };
  for (const r of sectionRows(st)) {
    const el = $(`#secMeters [data-dbm="sec:${r.setting}"]`);
    if (!el) continue;
    const pos = r.ratio ? ratioPos : dbPos;
    const v = a[r.key] ?? (r.ratio ? 0 : DB_MIN), th = st[r.setting];
    const dragging = dbDrag && dbDrag.row === el;
    if (!dragging) el.querySelector(".mark").style.left = pos(th);
    const bar = el.querySelector(".bar");
    bar.style.width = pos(v);
    const known = r.ratio ? v > 0 : v > -119;
    const hit = counts[r.mark] && known && (r.below ? v < th : v > th);
    bar.className = `bar${hit ? ` hit-${r.mark}` : ""}`;
    if (!dragging) el.querySelector(".readout").textContent = !known ? "–" : r.ratio ? fmtRatio(v) : fmtDb(v);
  }
}

// Ziehen an den Pegelbalken: Schwellen-Striche (Abschnitte) und Ränder der grauen Bereiche (Bänder).
// Schwellen und der Gesamt-Bereich speichern beim Loslassen. Band-Bereiche auch, außer die Bänder haben
// ungespeicherte Änderungen: Dann landet der Wert im Entwurf und geht mit „Speichern“ raus.
let dbDrag = null;
function bindDbDrag(box) {
  const valueAt = (track, x, ratio) => {
    const b = track.getBoundingClientRect();
    const f = Math.min(1, Math.max(0, (x - b.left) / b.width));
    return ratio ? Math.round(f * RATIO_MAX * 20) / 20 : Math.round((DB_MIN + f * (DB_MAX - DB_MIN)) * 2) / 2;
  };
  box.addEventListener("pointerdown", (ev) => {
    const track = ev.target.closest(".dbm-track");
    const row = track && track.closest("[data-dbm]");
    if (!row || ev.button > 0) return;
    const st = store.state.settings.audio;
    const key = row.dataset.dbm;
    if (key.startsWith("sec:")) {
      const sec = sectionRows(st).find((r) => r.setting === key.slice(4));
      if (!sec) return;
      dbDrag = { key, row, track, sec, value: st[sec.setting] };
    } else {
      const r = rangeOf(key);
      if (!r) return;
      const db = valueAt(track, ev.clientX, false);
      const edge = Math.abs(db - r.lo_db) <= Math.abs(db - r.hi_db) ? "lo" : "hi";
      dbDrag = { key, row, track, edge, lo: r.lo_db, hi: r.hi_db };
    }
    ev.preventDefault();
    track.setPointerCapture(ev.pointerId);
    row.classList.add("dragging");
    move(ev);
  });
  const move = (ev) => {
    if (!dbDrag || !box.contains(dbDrag.row)) return;
    const d = dbDrag;
    if (d.sec) {
      let v = valueAt(d.track, ev.clientX, !!d.sec.ratio);
      if (d.sec.ratio) v = Math.min(d.sec.max, Math.max(d.sec.min, v));
      d.value = v;
      d.row.querySelector(".mark").style.left = d.sec.ratio ? ratioPos(v) : dbPos(v);
      d.row.querySelector(".readout").textContent = `Schwelle ${d.sec.ratio ? fmtRatio(v) : `${v} dB`}`;
    } else {
      const v = valueAt(d.track, ev.clientX, false);
      if (d.edge === "lo") d.lo = Math.min(v, d.hi - 1);
      else d.hi = Math.max(v, d.lo + 1);
      setRange(d.row, d.lo, d.hi);
      d.row.querySelector(".readout").textContent = `${d.lo} … ${d.hi} dB`;
      const bandRow = d.row.closest(".band-row");
      const lo = bandRow && bandRow.querySelector('[data-k="lo_db"], [data-a="volume_range.lo_db"]');
      const hi = bandRow && bandRow.querySelector('[data-k="hi_db"], [data-a="volume_range.hi_db"]');
      if (lo) lo.value = d.lo;
      if (hi) hi.value = d.hi;
    }
  };
  box.addEventListener("pointermove", move);
  const end = async () => {
    if (!dbDrag || !box.contains(dbDrag.row)) return;
    const d = dbDrag;
    dbDrag = null;
    d.row.classList.remove("dragging");
    const st = store.state.settings.audio;
    if (d.sec) {
      if (d.value !== st[d.sec.setting]) await saveAudio({ [d.sec.setting]: d.value });
    } else if (d.key === "volume") {
      await saveAudio({ volume_range: { lo_db: d.lo, hi_db: d.hi } });
    } else if (bandDirty) {
      const b = bandDraft.bands.find((x) => x.id === d.key);
      if (b) { b.lo_db = d.lo; b.hi_db = d.hi; }
      toast("Bereich im Entwurf: mit „Speichern“ übernehmen");
    } else {
      await saveAudio({ bands: st.bands.map((b) => (b.id === d.key ? { ...b, lo_db: d.lo, hi_db: d.hi } : b)) });
    }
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

/** Band-Zeilen samt Live-Pegel. force: auch neu bauen, wenn gerade ein Feld darin den Fokus hat. */
function renderBands(force = false) {
  // Nicht unter den Fingern umbauen: beim Ziehen oder Tippen in einer Zeile wartet das bis zum nächsten Mal
  if (!force && (dbDrag || $("#bandRows").contains(document.activeElement))) return;
  if (!bandDraft || !bandDirty) bandsFromSettings();
  const st = store.state.settings.audio;
  const fixed = st.level_mode === "fixed";
  const d = bandDraft;
  const ticks = [20, 50, 100, 200, 500, 1000, 2000, 5000, 10000, 20000];
  $("#bandViz").innerHTML = `<canvas id="bandSpec" class="band-spec" aria-hidden="true"></canvas>`
    + `<div class="axis">${ticks.map((t) => `<span style="left:${hzPos(t)}">${fmtHz(t)}</span>`).join("")}</div>`
    + `<div class="spec-room"></div>`
    + d.bands.map((b, i) => `<div class="lane"><i data-lane="${i}" style="left:${hzPos(b.lo_hz)};width:calc(${hzPos(b.hi_hz)} - ${hzPos(b.lo_hz)})"
        title="${esc(b.name)}: ${fmtHz(b.lo_hz)}–${fmtHz(b.hi_hz)} Hz. Rand ziehen = Grenze, Mitte ziehen = verschieben">${esc(b.name)}</i></div>`).join("");
  const num = (i, k, label, step, min, max) =>
    `<label>${label}<input type="number" data-band="${i}" data-k="${k}" step="${step}" min="${min}" max="${max}" value="${d.bands[i][k]}"></label>`;
  const lvl = (id) => {
    if (!id) return `<span class="muted small">nach dem Speichern</span>`;
    return fixed
      ? `<div class="dbm" data-dbm="${esc(id)}" title="Grau: Bereich, der für die Effekte 0 bis 100 % ergibt. Ränder ziehen"><span class="dbm-track"><i class="range"></i><i class="bar"></i></span><span class="readout"></span></div>`
      : `<span class="band-meter"><span class="meter"><i data-lvl="${esc(id)}"></i></span><span class="readout" data-lvl-pct="${esc(id)}"></span></span>`;
  };
  const vr = st.volume_range;
  $("#bandRows").innerHTML = d.bands.map((b, i) => `
    <div class="band-row ${fixed ? "fixed" : ""}">
      <label>Name<input data-band="${i}" data-k="name" maxlength="20" value="${esc(b.name)}"><span class="band-id">${b.id ? `Quelle: ${esc(b.id)}` : "neu"}</span></label>
      ${num(i, "lo_hz", "von Hz", 1, 10, 20000)}
      ${num(i, "hi_hz", "bis Hz", 1, 20, 24000)}
      ${fixed ? num(i, "lo_db", "0 % bei dBFS", 1, -120, 0) + num(i, "hi_db", "100 % bei dBFS", 1, -120, 0) : ""}
      <div class="band-lvl"><span class="band-lbl">Pegel</span>${lvl(b.id)}</div>
      <span class="band-roles">${ROLES.map((r) => `<label class="check" title="${esc(r.title)}"><input type="checkbox" data-band="${i}" data-sel="${r.key}" ${d.roles[r.key].has(b.id) ? "checked" : ""}> ${r.label}</label>`).join("")}</span>
      <button class="btn small icon danger" data-band-del="${i}" title="Band löschen" aria-label="Band ${esc(b.name)} löschen" ${d.bands.length <= 1 ? "disabled" : ""}>${icon("x")}</button>
    </div>`).join("")
    + `<div class="band-row total ${fixed ? "fixed" : ""}">
      <div class="band-total"><b>Gesamt</b><span class="band-id">Quelle: volume · ganzes Signal</span></div>
      ${fixed ? `<label>0 % bei dBFS<input type="number" data-a="volume_range.lo_db" step="1" min="-120" max="0" value="${vr.lo_db}"></label>
        <label>100 % bei dBFS<input type="number" data-a="volume_range.hi_db" step="1" min="-120" max="0" value="${vr.hi_db}"></label>` : ""}
      <div class="band-lvl"><span class="band-lbl">Pegel</span>${lvl("volume")}</div>
    </div>`;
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
    if (el.dataset.k === "lo_hz" || el.dataset.k === "hi_hz" || el.dataset.k === "name") placeLane(i);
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
    renderBands(true);
  });
  $("#bandAdd").addEventListener("click", () => {
    if (bandDraft.bands.length >= 8) return;
    const last = bandDraft.bands[bandDraft.bands.length - 1];
    const lo = Math.min(10000, last ? last.hi_hz : 100);
    bandDraft.bands.push({ id: "", name: `Band ${bandDraft.bands.length + 1}`, lo_hz: lo, hi_hz: Math.min(20000, lo * 4), lo_db: -50, hi_db: -20 });
    bandDirty = true;
    renderBands(true);
  });
  $("#bandReset").addEventListener("click", () => { bandDirty = false; renderBands(true); });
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
  if (!c) return;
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

// ---------- Profile: speichern, laden, exportieren, importieren; „geändert“, wenn der Stand abweicht ----------

let profiles = [];
const profileAudio = new Map();   // id → audio-Teil des Profils, für den Vergleich

async function loadProfiles(select) {
  try {
    profiles = (await api("GET", "/api/audio/profiles")).items;
  } catch (e) { toast(e.message, true); return; }
  renderProfiles(select);
  if (!select) await pickMatchingProfile();
  checkProfileChanged();
}

function renderProfiles(select) {
  const sel = $("#bandProfile");
  const keep = select || sel.value;
  const opt = (p) => `<option value="${esc(p.id)}">${esc(p.name)}</option>`;
  const own = profiles.filter((p) => !p.builtin), fixed = profiles.filter((p) => p.builtin);
  // „kein Profil“: Der Stand passt zu keinem Profil und noch keins wurde gewählt
  sel.innerHTML = `<option value="">– kein Profil gewählt –</option>`
    + `<optgroup label="Musikrichtungen">${fixed.map(opt).join("")}</optgroup>`
    + (own.length ? `<optgroup label="Eigene">${own.map(opt).join("")}</optgroup>` : "");
  sel.value = profiles.some((p) => p.id === keep) ? keep : "";
  profileInfo();
}

function profileInfo() {
  const p = profiles.find((x) => x.id === $("#bandProfile").value);
  $("#bandProfileDelete").disabled = !p || p.builtin;
  $("#bandProfileLoad").disabled = $("#bandProfileExport").disabled = !p;
  $("#bandProfileInfo").textContent = p
    ? `${p.description ? `${p.description} ` : ""}Bänder: ${p.bands.join(", ")}`
    : "Eigener Stand. Profil wählen und „Laden“ übernimmt es, „Speichern als …“ sichert den jetzigen Stand.";
}

async function audioOfProfile(id) {
  if (!profileAudio.has(id)) profileAudio.set(id, (await api("GET", `/api/audio/profiles/${encodeURIComponent(id)}`)).audio || {});
  return profileAudio.get(id);
}

/** Weicht der aktuelle Stand von den Werten des Profils ab? Verglichen wird nur, was das Profil enthält. */
function differs(want, have) {
  if (Array.isArray(want)) return !Array.isArray(have) || want.length !== have.length || want.some((w, i) => differs(w, have[i]));
  if (want && typeof want === "object") return !have || typeof have !== "object" || Object.keys(want).some((k) => differs(want[k], have[k]));
  return want !== have;
}

/** Beim Öffnen: das Profil vorwählen, das genau zum Stand passt, sonst das zuletzt gewählte. */
async function pickMatchingProfile() {
  if (!store.state) return;
  const cur = store.state.settings.audio;
  for (const p of profiles) {
    try { if (!differs(await audioOfProfile(p.id), cur)) { $("#bandProfile").value = p.id; profileInfo(); return; } }
    catch { /* nächstes */ }
  }
  const last = localStorage.getItem("audio.profile");
  if (last && profiles.some((p) => p.id === last)) { $("#bandProfile").value = last; profileInfo(); }
}

async function checkProfileChanged() {
  const id = $("#bandProfile").value;
  const badge = $("#bandProfileChanged");
  if (!id || !store.state) { badge.hidden = true; return; }
  try { badge.hidden = !differs(await audioOfProfile(id), store.state.settings.audio); }
  catch { badge.hidden = true; }
}

function rememberProfile() {
  try { localStorage.setItem("audio.profile", $("#bandProfile").value); } catch { /* egal */ }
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
    rememberProfile();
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
    profileAudio.delete(r.id);
    renderProfiles(r.id);
    rememberProfile();
    checkProfileChanged();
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
    profileAudio.delete(r.id);
    renderProfiles(r.id);
    checkProfileChanged();
    toast(`Profil importiert. Mit „Laden“ übernehmen.${r.notes.length ? ` ${r.notes.join(" ")}` : ""}`);
  } catch (err) { toast(err.message, true); }
}

async function deleteProfile() {
  const p = profiles.find((x) => x.id === $("#bandProfile").value);
  if (!p || p.builtin || !confirm(`Profil „${p.name}“ löschen?`)) return;
  try {
    await api("DELETE", `/api/audio/profiles/${encodeURIComponent(p.id)}`);
    profileAudio.delete(p.id);
    await loadProfiles();
    toast("Profil gelöscht");
  } catch (e) { toast(e.message, true); }
}

function bindProfiles() {
  $("#bandProfile").addEventListener("change", () => { profileInfo(); rememberProfile(); checkProfileChanged(); });
  $("#bandProfileLoad").addEventListener("click", applyProfile);
  $("#bandProfileSave").addEventListener("click", saveProfile);
  $("#bandProfileExport").addEventListener("click", exportProfile);
  $("#bandProfileImport").addEventListener("click", () => $("#bandProfileFile").click());
  $("#bandProfileFile").addEventListener("change", importProfile);
  $("#bandProfileDelete").addEventListener("click", deleteProfile);
  let asked = false;   // Profile einmal laden, sobald die Einstellungen da sind
  on("state", () => { if (!asked) { asked = true; loadProfiles(); } });
  on("import-done", (r) => { if (r.results.some((x) => x.kind === "profile" && x.id)) loadProfiles(); });
  if (store.state) { asked = true; loadProfiles(); }
}

// ---------- Einstellungen anzeigen ----------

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

async function widenTempo() {
  const fix = audio && outsideFix(audio);
  if (!fix) return;
  const { text, ...patch } = fix;
  if (await saveAudio(patch)) toast(`Tempo-Bereich ${text} BPM erweitert`);
}
const saveGain = debounce(() => saveAudio({ gain_db: parseFloat($("#gain").value) }), 300);

/** Werte aus den Einstellungen in die Felder. force: auch das Feld mit Fokus (nach einem abgelehnten Speichern). */
function renderSettings(force = false) {
  if (!store.state) return;
  const a = store.state.settings.audio;
  const fixed = a.level_mode === "fixed";
  renderHitSettings(a);
  // Eingang
  if (force || document.activeElement !== $("#gain")) {
    $("#gain").value = a.gain_db;
    $("#gainVal").textContent = `${a.gain_db.toFixed(1)} dB`;
  }
  $("#playOutput").checked = a.play_output;
  $("#exclusive").checked = a.wasapi_exclusive;
  $("#autostart").checked = a.source === "live";
  if (!$("#asio").disabled) $("#asio").checked = a.asio;
  // Alle Felder mit data-a (außer in den Band-Zeilen, die baut renderBands)
  for (const el of $$("#tab-audio [data-a]")) {
    if (el.closest("#bandRows") || (!force && document.activeElement === el)) continue;
    const v = getKey(a, el.dataset.a);
    if (v != null && String(el.value) !== String(v)) el.value = v;
  }
  for (const seg of $$("#tab-audio [data-seg]")) {
    for (const b of $$("[data-v]", seg)) b.classList.toggle("active", a[seg.dataset.seg] === b.dataset.v);
  }
  $$("#levelMode [data-mode]").forEach((b) => b.classList.toggle("active", b.dataset.mode === a.level_mode));
  // Nur zeigen, was im aktuellen Modus wirkt; ausgeblendete Werte bleiben gespeichert
  for (const el of $$("#tab-audio [data-when]")) el.hidden = el.dataset.when !== a.level_mode;
  for (const el of $$("#tab-audio [data-model]")) el.hidden = el.dataset.model !== a.section_model;
  const bass = bandNames(a, a.section_bands), hm = bandNames(a, a.buildup_bands);
  $$("#tab-audio [data-bass]").forEach((el) => { el.textContent = bass; });
  $$("#tab-audio [data-hm]").forEach((el) => { el.textContent = hm; });
  $("#levelHint").textContent = fixed
    ? "Fest: feste Eingangspegel in dBFS. Grau = Bereich, der für die Effekte 0 bis 100 % ergibt; die Ränder lassen sich in der Zeile ziehen. Für abgemischten Sound mit verlässlichem Pegel, am besten per „Einmessen“."
    : "Automatisch: Jedes Band misst sich an seinem eigenen Spitzenwert, der langsam absinkt. Für unbekannte Quellen wie Gast-DJs.";
  $("#secBandsInfo").textContent = `Zählt: Bass = ${bass} · Build-up = ${hm}.`;
  // Abschnitte: Modell
  const M = MODELS[a.section_model] || MODELS.classic;
  $("#secFlow").innerHTML = M.flow.map((s) => `<span class="section-badge s-${s}" data-flow="${s}">${SECTION_LABELS[s]}</span>`).join(`<span class="sec-arrow" aria-hidden="true">⇄</span>`)
    + `<span class="sec-arrow" aria-hidden="true">·</span><span class="section-badge s-silence" data-flow="silence">Stille</span>`;
  $("#secModelHint").textContent = M.hint;
  // Tempo: Beat-Raster und Bereich
  const on8 = a.beat_grid === "twostep" ? [0, 2, 5, 6] : [0, 2, 4, 6];
  $("#beatGrid8").innerHTML = ["1", "+", "2", "+", "3", "+", "4", "+"].map((l, i) => `<span class="${on8.includes(i) ? "on" : ""}">${l}</span>`).join("");
  const bpmX = (v) => `${((Math.min(300, Math.max(40, v)) - 40) / 260 * 100).toFixed(2)}%`;
  const rin = $("#bpmRange .in");
  rin.style.left = bpmX(a.bpm_min);
  rin.style.width = `calc(${bpmX(a.bpm_max)} - ${bpmX(a.bpm_min)})`;
  if (!confDrag) $("#confMark").style.left = `${(Math.min(1, a.tempo_min_confidence / 3) * 100).toFixed(2)}%`;
  buildMeters();
  buildSecMeters();
  renderBands(force);
}

let devList = null;   // letzte Geräteliste vom Programm

async function loadDevices() {
  try {
    devList = await api("GET", "/api/audio/devices");
    renderDevices();
  } catch (e) { toast(e.message, true); }
}

/** Knopf ↻: Geräte neu einlesen (nach dem Ein- oder Umstecken einer Soundkarte) */
async function refreshDevices() {
  const btns = [$("#inRefresh"), $("#outRefresh")];
  if (btns[0].disabled) return;
  btns.forEach((b) => { b.disabled = true; b.classList.add("busy"); });
  try {
    devList = await api("POST", "/api/audio/devices/refresh");
    renderDevices();
    const r = devList.result;
    toast(r ? `Geräte neu eingelesen · ${r}` : "Geräte neu eingelesen", !!r && /nicht/.test(r));
  } catch (e) { toast(e.message, true); }
  finally { btns.forEach((b) => { b.disabled = false; b.classList.remove("busy"); }); }
}

/** Auswahl füllen. Braucht Liste und Einstellungen; was zuerst kommt, wartet auf das andere. */
function renderDevices() {
  const d = devList;
  if (!d || !store.state) return;
  const a = store.state.settings.audio;
  const val = (x) => x.value ?? x.name;
  // Gespeichertes Gerät in der Liste finden. Windows nummeriert eine Karte an einer anderen USB-Buchse neu
  // („Line (2- UMC204HD)“), das Programm findet sie trotzdem, also hier auch.
  const base = (n) => String(n).replace(/(^|\()\d+- /g, "$1").toLowerCase();
  const pick = (list, sel) => {
    if (!sel) return "";
    const hit = list.find((x) => val(x) === sel) || list.find((x) => base(val(x)).includes(base(sel)));
    return hit ? val(hit) : null;
  };
  const opt = (x, sel) => {
    const v = val(x);
    return `<option value="${esc(v)}" ${v === sel ? "selected" : ""}>${esc(x.name)} · ${esc(x.hostapi)} · ${x.latency_ms} ms${x.default ? " (Standard)" : ""}</option>`;
  };
  // Gewähltes Gerät gerade nicht da (ausgesteckt): trotzdem zeigen, sonst stünde dort „Standard“
  const missing = (sel, found) => sel && found === null ? `<option value="${esc(sel)}" selected>${esc(sel)} · nicht gefunden</option>` : "";
  const inSel = pick(d.inputs, a.input_device), outSel = pick(d.outputs, a.output_device);
  // Eingänge: erst Soundkarten-Eingänge, dann Ausgänge zum Mithören (was auf die Lautsprecher geht)
  const mics = d.inputs.filter((x) => x.kind !== "loopback");
  const loops = d.inputs.filter((x) => x.kind === "loopback");
  $("#inDevice").innerHTML = `<option value="">Standard</option>`
    + (mics.length ? `<optgroup label="Eingänge">${mics.map((x) => opt(x, inSel)).join("")}</optgroup>` : "")
    + (loops.length ? `<optgroup label="Ausgänge mithören (was auf den Lautsprechern läuft)">${loops.map((x) => opt(x, inSel)).join("")}</optgroup>` : "")
    + missing(a.input_device, inSel);
  $("#outDevice").innerHTML = `<option value="">Standard</option>` + d.outputs.map((x) => opt(x, outSel)).join("")
    + missing(a.output_device, outSel);
  $("#deviceError").textContent = [d.error || d.note, d.loopback_note].filter(Boolean).join(" · ");
}

// ---------- Tempo: Sicherheit mit ziehbarem Strich ----------

let confDrag = null;
function bindConfDrag() {
  const track = $("#confTrack");
  const valAt = (x) => {
    const b = track.getBoundingClientRect();
    return Math.round(Math.min(1, Math.max(0, (x - b.left) / b.width)) * 30) / 10;
  };
  track.addEventListener("pointerdown", (ev) => {
    if (ev.button > 0) return;
    ev.preventDefault();
    track.setPointerCapture(ev.pointerId);
    confDrag = { value: valAt(ev.clientX) };
    track.classList.add("dragging");
    moveConf(ev);
  });
  const moveConf = (ev) => {
    if (!confDrag) return;
    confDrag.value = valAt(ev.clientX);
    $("#confMark").style.left = `${(confDrag.value / 3 * 100).toFixed(2)}%`;
    $("#confInfo").textContent = `Mindest-Sicherheit ${confDrag.value.toFixed(1).replace(".", ",")}`;
  };
  track.addEventListener("pointermove", moveConf);
  const end = async () => {
    if (!confDrag) return;
    const v = confDrag.value;
    confDrag = null;
    track.classList.remove("dragging");
    $("#confInfo").textContent = "Musik mit Beat liegt meist bei 0,6–1,8. Schätzungen unter dem Strich zählen nicht. Strich ziehen stellt die Mindest-Sicherheit ein.";
    if (v !== store.state.settings.audio.tempo_min_confidence && await saveAudio({ tempo_min_confidence: v })) toast("Gespeichert");
  };
  track.addEventListener("pointerup", end);
  track.addEventListener("pointercancel", end);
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
  $("#tempoOutsideMark").hidden = !fix;
  if (!fix) return;
  const st = store.state.settings.audio;
  btn.textContent = `Läuft wohl mit ${Math.round(a.tempo_outside)} BPM · Bereich ${st.bpm_min}–${st.bpm_max} · ${fix.text} erweitern`;
  btn.title = "Die Tempo-Erkennung zählt nur zwischen BPM min und max. Die Musik passt knapp daneben besser. "
    + "Antippen erweitert den Bereich (Reiter Tempo → Bereich).";
}

function bar(el, v) { el.style.width = `${Math.round(Math.min(1, Math.max(0, v)) * 100)}%`; }

function renderStatus() {
  const a = audio;
  renderAsio();
  const bpm = a.bpm.toFixed(1);
  $("#bpmHead").textContent = bpm;
  $("#bpmMenu").textContent = `${bpm} BPM`;
  $("#bpmBig").textContent = bpm;
  $("#bpmNow").textContent = bpm;
  const minConf = store.state ? store.state.settings.audio.tempo_min_confidence : 0.4;
  const src = a.source;
  const quiet = src.kind === "off";
  const conf = a.confidence.toFixed(1).replace(".", ",");
  $("#tempoMode").textContent = a.manual ? "manuell (Tap)" : quiet ? "keine Quelle" : `Sicherheit ${conf}`;
  $("#tempoModeBig").textContent = a.manual ? "manuell (Tap)"
    : quiet ? "automatisch · keine Quelle"
    : `automatisch${a.tempo_source === "auto" ? "" : " · sucht noch"} · Sicherheit ${conf}${a.confidence < minConf ? ` (zählt erst ab ${String(minConf).replace(".", ",")})` : ""}`;
  bar($("#confBar"), a.confidence / 3);
  $("#confBar").classList.toggle("low", a.confidence < minConf);
  if (document.activeElement !== $("#bpmSet")) $("#bpmSet").value = bpm;
  $("#bpmRange .cur").style.left = `${((Math.min(300, Math.max(40, a.bpm)) - 40) / 260 * 100).toFixed(2)}%`;
  renderTempoOutside(a);
  // Eingang
  $("#srcOff").classList.toggle("active", src.kind === "off");
  $("#srcLive").classList.toggle("active", src.kind === "live");
  $("#srcFile").classList.toggle("active", src.kind === "file");
  let info = "Keine Quelle: Pegel sind 0, die Taktuhr läuft mit dem eingestellten Tempo.";
  if (src.kind === "live") info = `${src.loopback ? "Mithören" : "Live"}: ${src.device} · ${src.hostapi}${src.exclusive ? " exklusiv" : ""} · ${src.samplerate} Hz · Treiberlatenz ${src.latency_ms} ms${src.note ? ` · ${src.note}` : ""}`;
  if (src.kind === "file") info = `Datei: ${src.file} · ${src.audible ? "hörbar" : "stumm"}${src.output_error ? ` (${src.output_error})` : ""}`;
  const lost = a.reconnecting;   // Gerät ausgesteckt, das Programm sucht es
  if (lost && lost.kind === "live") info = `Eingang „${lost.device}“ getrennt, seit ${lost.seconds} s. Pegel sind 0, die Taktuhr läuft weiter.`;
  $("#srcInfo").textContent = info;
  $("#srcShort").textContent = lost && lost.kind === "live" ? `Eingang weg · ${lost.device}`
    : src.kind === "live" ? `${src.loopback ? "Mithören" : "Live"} · ${src.device}` : src.kind === "file" ? "Datei" : "keine Quelle";
  $("#srcLive").classList.toggle("active", src.kind === "live" || !!(lost && lost.kind === "live"));
  $("#audioError").textContent = a.error || "";
  const lvl = (a.level_db + 60) / 60;
  bar($("#lvl-db"), lvl);
  bar($("#inMeter"), lvl);
  $("#inMeter").parentElement.classList.toggle("limited", a.level_db > -6 && !a.clipping);
  $("#inMeter").parentElement.classList.toggle("warn", !!a.clipping);
  const dbTxt = a.level_db > -119 ? `${a.level_db.toFixed(0)} dB` : "–";
  $("#dbVal").textContent = dbTxt;
  $("#inMeterDb").textContent = dbTxt;
  $("#clip").hidden = $("#clipBig").hidden = !a.clipping;
  // Bänder
  if (store.state) {
    buildMeters();
    buildSecMeters();
    $$("#tab-audio [data-lvl]").forEach((el) => {
      const v = Math.round(Math.min(1, Math.max(0, a.levels[el.dataset.lvl] || 0)) * 100);
      if (el.hasAttribute("data-vert")) el.style.height = `${v}%`; else el.style.width = `${v}%`;
    });
    renderBandLevels(a);
    renderSecMeters(a);
  }
  // Abschnitte
  for (const el of [$("#section"), $("#sectionBig")]) {
    el.textContent = SECTION_LABELS[a.section] || a.section;
    el.className = `section-badge s-${a.section}`;
  }
  $$("#secFlow [data-flow]").forEach((el) => el.classList.toggle("now", el.dataset.flow === a.section));
  $$("#tab-audio [data-sec-card]").forEach((el) => el.classList.toggle("now", el.dataset.secCard === a.section));
  bar($("#buildupBar"), a.buildup);
  $("#drops").textContent = $("#dropsBig").textContent = a.drops;
  renderHits(a);
  const L = a.latency;
  $("#latencyInfo").innerHTML = src.kind === "off" ? "Gemessen wird, sobald eine Quelle läuft."
    : src.kind === "live"
      ? `Ton am Eingang → Bild gerechnet <b>Ø ${L.to_frame_avg_ms} ms</b> (max ${L.to_frame_max_ms} ms), davon Treiber ${L.input_ms} ms. Blockgröße ${L.block_ms} ms.`
        + ` Dazu kommen WLAN und ESP. Takt-Effekte gleicht der Licht-Vorlauf (${L.lookahead_ms} ms) aus, Pegel und Drops live nicht.`
      : `Datei: Licht wird ${L.lookahead_ms} ms vor dem Ton gerechnet (Licht-Vorlauf), Takt, Pegel und Drops kommen also gleichzeitig mit dem Ton an.`
        + (L.lookahead_ok ? "" : " <b>Vorlauf größer als der Ausgabepuffer: Datei neu öffnen.</b>");
  // Dateien, Aufnahme, Fader
  const rec = a.recording;
  $("#recBtn span").textContent = rec ? "Aufnahme stoppen" : "Aufnahme starten";
  $("#recBtn").classList.toggle("danger", !!rec);
  $("#recBtn").disabled = src.kind !== "live";
  $("#recInfo").innerHTML = rec ? `${icon("circle-dot", "rec-dot")} ${esc(rec.file)} · ${fmtTime(rec.seconds)}` : src.kind === "live" ? "" : "Nur mit Live-Eingang";
  const fs = $("#filesShort");
  fs.classList.toggle("rec", !!rec);
  fs.textContent = rec ? `● Aufnahme ${fmtTime(rec.seconds)}` : src.kind === "file" ? `${src.playing ? "▶" : "Ⅱ"} ${src.file}` : "Aufnahme, Mitschnitte";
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

// Beat-Anzeige zwischen den Status-Updates (4 pro Sekunde) selbst weiterrechnen.
// Etwa 30 Bilder pro Sekunde reichen dafür und sparen auf schwachen Rechnern die Hälfte des Neuzeichnens.
let animAt = 0;
function animate(now) {
  requestAnimationFrame(animate);
  if (!audio || now - animAt < 30) return;
  animAt = now;
  const pos = audio.beat_pos + ((performance.now() - audioAt) / 1000) * audio.bpm / 60;
  const beat = ((Math.floor(pos) % 4) + 4) % 4;
  const flash = 1 - (pos - Math.floor(pos));
  $("#beatDot").style.opacity = 0.25 + 0.75 * flash * flash;
  if (!active) return;
  $$("#tab-audio .beat-cells").forEach((cells) => $$(".beat-cell", cells).forEach((el, i) => {
    el.classList.toggle("on", i === beat);
    el.style.opacity = i === beat ? 0.4 + 0.6 * flash : 1;
  }));
  if (step === "dateien" && audio.source.kind === "file") drawTimeline();
  if (step === "baender") drawSpectrum();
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
}

function renderHitSettings(a) {
  for (const el of $$("[data-hit-sens]")) {
    if (document.activeElement === el) continue;
    el.value = a[el.dataset.hitSens] ?? 0.5;
    $(`[data-hit-sens-out="${el.dataset.hitSens}"]`).textContent = `${Math.round(el.value * 100)} %`;
  }
  for (const h of HITS.filter((x) => x.role)) {
    const off = !(a[h.role] || []).length;
    const name = h.label.split(" ")[0];
    const lamp = $(`[data-hit="${h.key}"]`);
    lamp.classList.toggle("off", off);
    lamp.title = off ? `Keine Bänder für ${name} angehakt (Reiter „Bänder“)` : "";
    const dot = $(`[data-hit-dot="${h.key}"]`);
    if (dot) dot.classList.toggle("off", off);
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
  if (step === "treffer") drawHitLane();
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
  if (!tlCtx || !tlW) resizeTimeline();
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
    const step4 = bars.length && X(bars[Math.min(bars.length - 1, 4)] - bars[0]) / 4 < 6 ? 16 : 4;
    c.fillStyle = "rgba(255,255,255,0.08)";
    for (let i = 0; i < bars.length; i += step4) c.fillRect(X(bars[i]), 0, 1, tlH);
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
