// Tab „Playlists": Effekte nacheinander abspielen, mit Regeln pro Abschnitt (Breakdown, Build-up, Drop)
// und automatischem Weiterschalten. Oben: abspielen und steuern, unten: bearbeiten.

import { $, action, api, effectOptions, esc, icon, on, store, targetLabel, targetOptions, toast, unitSelect } from "./core.js";

const SECTIONS = [["breakdown", "Breakdown"], ["buildup", "Build-up"], ["drop", "Drop"]];
const ADVANCE = { manual: "nur per Knopf", bars: "nach … Takten", drop: "beim nächsten Drop",
  breakdown: "beim nächsten Breakdown", buildup: "beim nächsten Build-up" };
const BLEND = { add: "Addieren", normal: "Überdecken", multiply: "Multiplizieren", mask: "Maskieren" };

let playlists = [];
let effects = [];
let effectFolders = null;
let playing = null;      // Status der laufenden Playlist
let cur = null;          // {id, pl}

export function initPlaylists() {
  on("tab", (name) => { if (name === "playlists") refresh(); });
  on("ws:playlists", refresh);
  on("effects-changed", refresh);
  on("live", (l) => {
    const p = (l && l.playlist) || null;
    if (JSON.stringify(p) === JSON.stringify(playing)) return;
    playing = p;
    renderPlayer();
  });
  $("#plList").addEventListener("click", (e) => {
    const b = e.target.closest("[data-pl-start]");
    if (b) action("playlist.start", { playlist: b.dataset.plStart, index: 0 });
  });
  $("#plPlayer").addEventListener("click", (e) => {
    const b = e.target.closest("[data-pl-do]");
    if (!b) return;
    if (b.dataset.plDo === "goto") action("playlist.goto", { index: +b.dataset.index });
    else action(`playlist.${b.dataset.plDo}`);
  });
  $("#plEditList").addEventListener("change", (e) => {
    const p = playlists.find((x) => x.id === e.target.value);
    if (p) { const { id, ...pl } = structuredClone(p); edit(id, pl); }
  });
  $("#plNew").addEventListener("click", () => edit(null, {
    name: "Neue Playlist", description: "", color: "#5b9cff", loop: false,
    entries: [newEntry()],
  }));
}

function newEntry() {
  return { name: "", effect: effects[0] ? effects[0].id : "aus", target: "*", transition: { fade: 2, unit: "beats" },
    cues: {}, advance: "manual", advance_bars: 32 };
}

async function refresh() {
  try {
    const [p, e] = await Promise.all([api("GET", "/api/playlists"), api("GET", "/api/effects")]);
    playlists = p.playlists;
    playing = p.playing;
    effects = e.effects;
    effectFolders = e.folders;
    renderList();
    renderPlayer();
    $("#plEditList").innerHTML = `<option value="">Playlist zum Bearbeiten wählen …</option>` +
      playlists.map((x) => `<option value="${esc(x.id)}" ${cur && cur.id === x.id ? "selected" : ""}>${esc(x.name)}</option>`).join("");
    if (cur) renderEditor();
  } catch (err) { toast(err.message, true); }
}

const srcName = (id) => ((store.state.settings.audio.bands.find((b) => b.id === id) || {}).name
  || { synth: "Synth", vocal: "Vocal", hihat: "Hi-Hats", volume: "Gesamtpegel" }[id] || id);
const effName = (id) => (effects.find((e) => e.id === id) || { name: id }).name;

function renderList() {
  $("#plList").innerHTML = playlists.map((p) => {
    const on = playing && playing.id === p.id;
    return `<button class="scene-btn ${on ? "active" : ""}" data-pl-start="${esc(p.id)}" style="--c:${esc(p.color)}" aria-pressed="${!!on}"
      title="Von vorn starten">
      ${on ? icon("check", "check-mark") : ""}
      <span class="scene-name">${esc(p.name)}</span>
      <span class="scene-sub">${p.entries.length} Eintr${p.entries.length === 1 ? "ag" : "äge"}${p.loop ? " · Schleife" : ""}</span>
    </button>`;
  }).join("") || `<p class="muted">Noch keine Playlists. Unten mit „Neu“ anlegen.</p>`;
}

function renderPlayer() {
  const box = $("#plPlayer");
  if (!box) return;
  renderList();
  if (!playing) { box.innerHTML = `<p class="muted small">Keine Playlist läuft. Antippen startet sie von vorn.</p>`; return; }
  const p = playlists.find((x) => x.id === playing.id);
  const adv = playing.advance === "bars" ? `nach ${playing.advance_bars} Takten` : ADVANCE[playing.advance];
  box.innerHTML = `
    <div class="pl-now">
      <span class="led ok" aria-hidden="true"></span>
      <span class="pl-now-name">${esc(playing.name)} · <b>${playing.index + 1}/${playing.count}</b> ${esc(playing.entry)}</span>
      ${playing.cue ? `<span class="badge warn">${esc(SECTIONS.find(([k]) => k === playing.cue)[1])}-Regel</span>` : ""}
      ${playing.ended ? `<span class="badge">Ende</span>` : ""}
      ${playing.waiting ? `<span class="badge">wartet auf ${esc(srcName(playing.waiting))}</span>` : ""}
    </div>
    <p class="muted small">Weiter ${esc(adv)}${playing.next ? `, danach: ${esc(playing.next)}` : ", das ist der letzte Eintrag"}.
      ${playing.warnings.length ? `<span class="warn-text">${esc(playing.warnings.join(" · "))}</span>` : ""}</p>
    <div class="row wrap">
      <button class="btn" data-pl-do="prev">${icon("rewind")}Zurück</button>
      <button class="btn primary" data-pl-do="next">${icon("skip-forward")}Weiter</button>
      <button class="btn" data-pl-do="stop" title="Automatik aus, das Licht bleibt wie es ist">${icon("pause")}Anhalten</button>
    </div>
    ${p ? `<ol class="pl-steps">${p.entries.map((e, i) => `<li><button class="btn small ${i === playing.index ? "active" : ""}" data-pl-do="goto" data-index="${i}">${i + 1}. ${esc(e.name || effName(e.effect))}</button></li>`).join("")}</ol>` : ""}`;
}

function edit(id, pl) {
  cur = { id, pl };
  renderEditor();
}

function presetSelect(effect, preset, attrs) {
  const ps = (effects.find((x) => x.id === effect) || {}).presets || [];
  const known = !preset || ps.some((p) => p.id === preset);
  if (!ps.length && known) return `<select ${attrs} disabled title="Dieser Effekt hat keine Presets"><option>kein Preset</option></select>`;
  return `<select ${attrs} aria-label="Preset"><option value="">ohne Preset</option>
    ${ps.map((p) => `<option value="${esc(p.id)}" ${p.id === preset ? "selected" : ""}>${esc(p.name)}</option>`).join("")}
    ${known ? "" : `<option value="${esc(preset)}" selected>${esc(preset)} (fehlt!)</option>`}</select>`;
}

/** Pegel-Quellen für Übergänge: Bänder aus dem Tab Audio, Rollen, Gesamtpegel */
function sourceOptions(sel) {
  const a = store.state.settings.audio;
  const opts = [...a.bands.map((b) => [b.id, b.name]), ["synth", "Synth (Rolle)"], ["vocal", "Vocal (Rolle)"],
    ["hihat", "Hi-Hats (Rolle)"], ["volume", "Gesamtpegel"]];
  const known = !sel || opts.some(([v]) => v === sel);
  return `<option value="">–</option>` + opts.map(([v, l]) => `<option value="${esc(v)}" ${v === sel ? "selected" : ""}>${esc(l)}</option>`).join("")
    + (known ? "" : `<option value="${esc(sel)}" selected>${esc(sel)} (fehlt!)</option>`);
}

/** Übergang: Länge plus, aufklappbar, Steuerung per Frequenzband. key: "e:<i>" oder "c:<i>:<abschnitt>" */
function transitionFields(t, key, title) {
  t = t || { fade: 0, unit: "beats" };
  const on = t.drive || t.wait_band;
  const summary = on ? [t.drive && `Tempo: ${srcName(t.drive)}`, t.wait_band && `wartet auf ${srcName(t.wait_band)}`].filter(Boolean).join(", ") : "Band";
  return `<span class="with-unit" title="${esc(title)}"><input type="number" data-tr="${key}" data-k="fade" min="0" max="64" step="0.5" value="${t.fade}" aria-label="Übergang">${unitSelect(`data-tr="${key}" data-k="unit"`, t.unit)}</span>
    <details class="pl-band" ${on ? "open" : ""}><summary title="Übergang von einem Frequenzband steuern lassen">${icon("audio-lines")}${esc(summary)}</summary>
      <div class="pl-band-body">
        <label title="Viel Pegel = schnellere Überblendung, wenig = langsamer (still: 0,15-fach, halb: normal, voll: doppelt)">Tempo treibt
          <select data-tr="${key}" data-k="drive">${sourceOptions(t.drive)}</select></label>
        <label title="Der Übergang startet erst, wenn dieses Band laut genug ist, z. B. wenn die Kick wieder einsetzt">Warten auf
          <select data-tr="${key}" data-k="wait_band">${sourceOptions(t.wait_band)}</select></label>
        ${t.wait_band ? `<label>ab Pegel %<input type="number" data-tr="${key}" data-k="wait_level" min="5" max="100" step="5" value="${Math.round((t.wait_level ?? 0.6) * 100)}"></label>
        <label title="Spätestens dann trotzdem">höchstens Takte<input type="number" data-tr="${key}" data-k="wait_max_bars" min="0.25" max="64" step="0.25" value="${t.wait_max_bars ?? 4}"></label>` : ""}
      </div>
    </details>`;
}

function renderEditor() {
  const box = $("#plEditor");
  if (!cur) { box.innerHTML = ""; return; }
  const pl = cur.pl;
  const effOpts = (sel) => effectOptions(effects, effectFolders, sel)
    + (effects.some((e) => e.id === sel) ? "" : `<option value="${esc(sel)}" selected>${esc(sel)} (fehlt!)</option>`);
  const groups = [...new Set(store.state.devices.flatMap((d) => d.groups))];
  const known = new Set(["*", ...store.state.devices.map((d) => d.id), ...groups.map((g) => "group:" + g)]);
  const cueRow = (e, i, [sec, label]) => {
    const c = e.cues[sec];
    const kind = c ? c.action : "";
    return `<div class="pl-cue">
      <span class="pl-cue-sec">${label}</span>
      <select data-cue-kind="${i}:${sec}" aria-label="${label}: was passiert">
        <option value="" ${!kind ? "selected" : ""}>nichts</option>
        <option value="switch" ${kind === "switch" ? "selected" : ""}>wechseln auf</option>
        <option value="layer" ${kind === "layer" ? "selected" : ""}>Ebene drauf</option>
      </select>
      ${c ? `<select data-cue-effect="${i}:${sec}" aria-label="${label}: Effekt">${effOpts(c.effect)}</select>
        ${presetSelect(c.effect, c.preset, `data-cue-preset="${i}:${sec}"`)}
        ${c.action === "layer" ? `<select data-cue-blend="${i}:${sec}" aria-label="Mischmodus">${Object.entries(BLEND).map(([k, l]) => `<option value="${k}" ${k === (c.blend || "add") ? "selected" : ""}>${l}</option>`).join("")}</select>` : ""}
        ${transitionFields(c.transition, `c:${i}:${sec}`, "Übergang hinein und wieder heraus, 0 = harter Schnitt")}` : ""}
    </div>`;
  };
  box.innerHTML = `
    <div class="grid-form compact2">
      <label>Name<input data-f="name" value="${esc(pl.name)}" maxlength="60"></label>
      <label>Farbe<input type="color" data-f="color" value="${esc(pl.color)}"></label>
      <label class="check"><input type="checkbox" data-f="loop" ${pl.loop ? "checked" : ""}> Nach dem letzten Eintrag von vorn</label>
      <label class="full">Beschreibung<input data-f="description" value="${esc(pl.description || "")}" maxlength="300"></label>
    </div>
    <ol class="pl-entries">
      ${pl.entries.map((e, i) => `
      <li class="pl-entry">
        <div class="pl-entry-head">
          <span class="pl-num">${i + 1}</span>
          <input data-e-name="${i}" value="${esc(e.name || "")}" maxlength="60" placeholder="${esc(effName(e.effect))} (Track oder Notiz)" aria-label="Name des Eintrags">
          <button class="btn small icon" data-move="${i}:-1" ${i === 0 ? "disabled" : ""} title="Nach oben" aria-label="Nach oben">${icon("chevron-up")}</button>
          <button class="btn small icon" data-move="${i}:1" ${i === pl.entries.length - 1 ? "disabled" : ""} title="Nach unten" aria-label="Nach unten">${icon("chevron-down")}</button>
          <button class="btn small icon danger" data-e-del="${i}" ${pl.entries.length <= 1 ? "disabled" : ""} title="Eintrag löschen" aria-label="Eintrag löschen">${icon("x")}</button>
        </div>
        <div class="pl-entry-main">
          <select data-e-target="${i}" aria-label="Ziel">${targetOptions(e.target)}${known.has(e.target) ? "" : `<option value="${esc(e.target)}" selected>${esc(targetLabel(e.target))} (unbekannt)</option>`}</select>
          <select data-e-effect="${i}" aria-label="Grund-Effekt">${effOpts(e.effect)}</select>
          ${presetSelect(e.effect, e.preset, `data-e-preset="${i}"`)}
          <span class="pl-tr">${transitionFields(e.transition, `e:${i}`, "Überblendung beim Start des Eintrags")}</span>
        </div>
        <div class="pl-cues">${SECTIONS.map((s) => cueRow(e, i, s)).join("")}</div>
        <div class="pl-adv">
          <span class="muted small">Weiter</span>
          <select data-e-adv="${i}" aria-label="Wann es weitergeht">${Object.entries(ADVANCE).map(([k, l]) => `<option value="${k}" ${k === e.advance ? "selected" : ""}>${l}</option>`).join("")}</select>
          ${e.advance === "bars" ? `<input type="number" data-e-bars="${i}" min="1" max="512" value="${e.advance_bars}" aria-label="Takte" class="pl-bars"> <span class="muted small">Takte</span>` : ""}
        </div>
      </li>`).join("")}
    </ol>
    <div class="row wrap"><button class="btn small" id="plEntryAdd" ${pl.entries.length >= 64 ? "disabled" : ""}>${icon("plus")}Eintrag</button></div>
    <p class="muted small">Pro Eintrag läuft der Grund-Effekt. In Breakdown, Build-up und Drop (erkannt von der Audio-Analyse) wechselt er auf einen anderen Effekt oder bekommt eine Ebene drauf, danach geht es zurück. Weiter geht es per Knopf (Live-Ansicht, MIDI) und je Eintrag optional automatisch. Eine Szene von Hand beendet die Playlist.
      Unter „Band“ steuert ein Frequenzband den Übergang: „Tempo treibt“ macht die Überblendung bei viel Pegel schneller und bei wenig langsamer, „Warten auf“ startet sie erst, wenn das Band laut genug ist (spätestens nach den eingestellten Takten).</p>
    <div class="row end">
      ${cur.id ? '<button class="btn small danger" id="plDelete">Löschen</button>' : ""}
      <button class="btn small primary" id="plSave">Speichern</button>
      ${cur.id ? `<button class="btn small" id="plStart">${icon("play")}Speichern und starten</button>` : ""}
    </div>`;
  bindEditor(box, pl);
}

function bindEditor(box, pl) {
  const at = (v) => { const [i, sec] = v.split(":"); return [pl.entries[+i], sec]; };
  const all = (sel, ev, fn) => box.querySelectorAll(sel).forEach((el) => el.addEventListener(ev, () => fn(el)));
  all("[data-f]", "input", (el) => { pl[el.dataset.f] = el.type === "checkbox" ? el.checked : el.value; });
  all("[data-e-name]", "input", (el) => { pl.entries[+el.dataset.eName].name = el.value; });
  all("[data-e-target]", "change", (el) => { pl.entries[+el.dataset.eTarget].target = el.value; });
  all("[data-e-effect]", "change", (el) => { const e = pl.entries[+el.dataset.eEffect]; e.effect = el.value; delete e.preset; renderEditor(); });
  all("[data-e-preset]", "change", (el) => { const e = pl.entries[+el.dataset.ePreset]; if (el.value) e.preset = el.value; else delete e.preset; });
  const trOf = (key) => {
    const [kind, i, sec] = key.split(":");
    const e = pl.entries[+i];
    if (kind === "e") return e.transition || (e.transition = { fade: 2, unit: "beats" });
    const c = e.cues[sec];
    return c.transition || (c.transition = { fade: 0, unit: "beats" });
  };
  all("[data-tr]", "change", (el) => {
    const t = trOf(el.dataset.tr), k = el.dataset.k;
    if (k === "unit") t.unit = el.value;
    else if (k === "fade") t.fade = parseFloat(el.value) || 0;
    else if (k === "wait_level") t.wait_level = Math.min(1, Math.max(0.05, (parseFloat(el.value) || 60) / 100));
    else if (k === "wait_max_bars") t.wait_max_bars = Math.max(0.25, parseFloat(el.value) || 4);
    else { if (el.value) t[k] = el.value; else delete t[k]; if (k === "wait_band") renderEditor(); }
  });
  all("[data-e-adv]", "change", (el) => { pl.entries[+el.dataset.eAdv].advance = el.value; renderEditor(); });
  all("[data-e-bars]", "input", (el) => { pl.entries[+el.dataset.eBars].advance_bars = Math.max(1, parseInt(el.value, 10) || 1); });
  all("[data-e-del]", "click", (el) => { pl.entries.splice(+el.dataset.eDel, 1); renderEditor(); });
  all("[data-move]", "click", (el) => {
    const [i, d] = el.dataset.move.split(":").map(Number);
    const [x] = pl.entries.splice(i, 1);
    pl.entries.splice(i + d, 0, x);
    renderEditor();
  });
  all("[data-cue-kind]", "change", (el) => {
    const [e, sec] = at(el.dataset.cueKind);
    if (!el.value) delete e.cues[sec];
    else e.cues[sec] = { ...(e.cues[sec] || { effect: e.effect, transition: { fade: 0, unit: "beats" }, blend: "add" }), action: el.value };
    renderEditor();
  });
  all("[data-cue-effect]", "change", (el) => { const [e, sec] = at(el.dataset.cueEffect); e.cues[sec].effect = el.value; delete e.cues[sec].preset; renderEditor(); });
  all("[data-cue-preset]", "change", (el) => { const [e, sec] = at(el.dataset.cuePreset); if (el.value) e.cues[sec].preset = el.value; else delete e.cues[sec].preset; });
  all("[data-cue-blend]", "change", (el) => { const [e, sec] = at(el.dataset.cueBlend); e.cues[sec].blend = el.value; });
  $("#plEntryAdd").addEventListener("click", () => { pl.entries.push(newEntry()); renderEditor(); });
  $("#plSave").addEventListener("click", () => save(false));
  if (cur.id) {
    $("#plStart").addEventListener("click", () => save(true));
    $("#plDelete").addEventListener("click", async () => {
      if (!confirm(`Playlist „${pl.name}“ löschen?`)) return;
      try { await api("DELETE", `/api/playlists/${encodeURIComponent(cur.id)}`); cur = null; refresh(); } catch (e) { toast(e.message, true); }
    });
  }
}

async function save(start) {
  try {
    const r = cur.id ? await api("PUT", `/api/playlists/${encodeURIComponent(cur.id)}`, { playlist: cur.pl })
      : await api("POST", "/api/playlists", { playlist: cur.pl });
    cur = { id: r.id, pl: r.playlist };
    toast(`Playlist „${r.playlist.name}“ gespeichert`);
    if (start) action("playlist.start", { playlist: r.id, index: 0 });
    refresh();
  } catch (e) { toast(e.message, true); }
}

