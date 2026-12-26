// Tab „Playlists": Effekte nacheinander abspielen, mit Regeln pro Abschnitt (Breakdown, Build-up, Drop)
// und automatischem Weiterschalten. Oben: abspielen und steuern, unten: bearbeiten.

import { $, action, api, effectOptions, esc, icon, on, store, targetLabel, targetOptions, toast, unitSelect } from "./core.js";

// „Ruhige Phase“ erkennt die Analyse nur mit den DnB-Abschnitten (Tab Audio)
const SECTIONS = [["breakdown", "Breakdown"], ["quiet", "Ruhige Phase"], ["buildup", "Build-up"], ["drop", "Drop"]];
const ADVANCE = { manual: "nur per Knopf", bars: "nach … Takten", song: "am Song-Ende", drop: "beim nächsten Drop",
  breakdown: "beim nächsten Breakdown", buildup: "beim nächsten Build-up", quiet: "bei der nächsten ruhigen Phase" };
const BLEND = { add: "Addieren", normal: "Überdecken", multiply: "Multiplizieren", mask: "Maskieren" };

let playlists = [];
let effects = [];
let effectFolders = null;
let playing = null;      // Status der laufenden Playlist
let cur = null;          // {id, pl}
let meta = { genres: [], segments: [], detection: {} };   // Genres mit Song-Aufbau, Arten von Song-Teilen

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
  $("#plList").addEventListener("change", (e) => {
    if (e.target.id === "plGroup") { listGroup = e.target.value; localStorage.setItem("pl.group", listGroup); renderList(); }
    if (e.target.id === "plFilter") { listFilter = e.target.value; localStorage.setItem("pl.filter", listFilter); renderList(); }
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
  initAi();
  initSong();
  $("#plNew").addEventListener("click", () => edit(null, {
    name: "Neue Playlist", description: "", color: "#5b9cff", loop: false,
    genre: genreFilter(), detection: "auto", structure: genreStructure(genreFilter()), origin: "user", song: "", tags: [],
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
    if (p.meta) meta = p.meta;
    renderAiFx();
    renderList();
    renderPlayer();
    $("#plEditList").innerHTML = `<option value="">Playlist zum Bearbeiten wählen …</option>` +
      byGenre(playlists).map(([g, list]) => `<optgroup label="${esc(genreLabel(g))}">${list.map((x) =>
        `<option value="${esc(x.id)}" ${cur && cur.id === x.id ? "selected" : ""}>${esc(x.name)}</option>`).join("")}</optgroup>`).join("");
    if (cur) renderEditor();
  } catch (err) { toast(err.message, true); }
}

const srcName = (id) => ((store.state.settings.audio.bands.find((b) => b.id === id) || {}).name
  || { synth: "Synth", vocal: "Vocal", hihat: "Hi-Hats", volume: "Gesamtpegel" }[id] || id);
const effName = (id) => (effects.find((e) => e.id === id) || { name: id }).name;

const genreLabel = (g) => (meta.genres.find((x) => x.id === g) || { label: g || "Ohne Genre" }).label;
const segLabel = (k) => (meta.segments.find((x) => x.id === k) || { label: k }).label;
const segSection = (k) => (meta.segments.find((x) => x.id === k) || { section: "normal" }).section;
const genreStructure = (g) => structuredClone((meta.genres.find((x) => x.id === g) || meta.genres.find((x) => x.id === "") || { structure: [] }).structure)
  .map((s) => ({ ...s, on: true }));
const songBars = (pl) => (pl.structure || []).reduce((n, s) => n + (s.on === false ? 0 : s.bars), 0);
const kindOf = (p) => (p.song ? "song" : p.detection || "auto");
// Liste: gruppieren nach Genre, Ersteller, Art oder Tag, filtern nach einem Wert (gemerkt im Browser)
let listGroup = localStorage.getItem("pl.group") || "genre";
let listFilter = localStorage.getItem("pl.filter") || "";   // "genre:x", "origin:ai", "kind:song", "tag:x" oder ""
const genreFilter = () => (listFilter.startsWith("genre:") ? listFilter.slice(6) : "");
const GROUPS = { genre: "Genre", origin: "Ersteller", kind: "Art", tag: "Tag" };

/** Playlists nach Genre gruppiert, in der Reihenfolge der Genres (kommt schon sortiert vom Server) */
function byGenre(list) {
  return groupBy(list, "genre");
}

/** [[Gruppenname, [Playlists]], …] in fester Reihenfolge; bei Tags kann eine Playlist in mehreren Gruppen stehen */
function groupBy(list, how) {
  const keysOf = (p) => (how === "genre" ? [p.genre || ""] : how === "origin" ? [p.origin || "user"]
    : how === "kind" ? [kindOf(p)] : (p.tags && p.tags.length ? p.tags : [""]));
  const order = how === "genre" ? meta.genres.map((g) => g.id) : how === "origin" ? Object.keys(meta.origins || {})
    : how === "kind" ? Object.keys(meta.kinds || {}) : null;
  const map = new Map();
  for (const p of list) for (const k of keysOf(p)) { if (!map.has(k)) map.set(k, []); map.get(k).push(p); }
  const keys = [...map.keys()].sort((a, b) => (order ? order.indexOf(a) - order.indexOf(b)
    : (a === "") - (b === "") || a.localeCompare(b, "de")));
  return keys.map((k) => [k, map.get(k).slice().sort((a, b) => a.name.localeCompare(b.name, "de"))]);
}

function groupLabel(how, k) {
  if (how === "genre") return genreLabel(k);
  if (how === "origin") return (meta.origins || {})[k] || k;
  if (how === "kind") return (meta.kinds || {})[k] || k;
  return k ? `# ${k}` : "Ohne Tag";
}

const allTags = () => [...new Set(playlists.flatMap((p) => p.tags || []))].sort((a, b) => a.localeCompare(b, "de"));

function matches(p, f) {
  if (!f) return true;
  const [how, v] = [f.slice(0, f.indexOf(":")), f.slice(f.indexOf(":") + 1)];
  if (how === "genre") return (p.genre || "") === v;
  if (how === "origin") return (p.origin || "user") === v;
  if (how === "kind") return kindOf(p) === v;
  return (p.tags || []).includes(v);
}

function renderList() {
  const opt = (v, l) => `<option value="${esc(v)}" ${v === listFilter ? "selected" : ""}>${esc(l)}</option>`;
  const has = (how, v) => playlists.some((p) => matches(p, `${how}:${v}`));
  if (listFilter && !playlists.some((p) => matches(p, listFilter))) listFilter = "";
  const filterOpts = opt("", "alle")
    + `<optgroup label="Ersteller">${Object.entries(meta.origins || {}).filter(([k]) => has("origin", k)).map(([k, l]) => opt(`origin:${k}`, l)).join("")}</optgroup>`
    + `<optgroup label="Art">${Object.entries(meta.kinds || {}).filter(([k]) => has("kind", k)).map(([k, l]) => opt(`kind:${k}`, l)).join("")}</optgroup>`
    + `<optgroup label="Genre">${meta.genres.filter((g) => has("genre", g.id)).map((g) => opt(`genre:${g.id}`, g.label)).join("")}</optgroup>`
    + (allTags().length ? `<optgroup label="Tags">${allTags().map((x) => opt(`tag:${x}`, `# ${x}`)).join("")}</optgroup>` : "");
  const tools = playlists.length > 1 ? `<div class="pl-list-tools">
      <label>Gruppieren <select id="plGroup">${Object.entries(GROUPS).map(([k, l]) => `<option value="${k}" ${k === listGroup ? "selected" : ""}>${l}</option>`).join("")}</select></label>
      <label>Filter <select id="plFilter">${filterOpts}</select></label>
    </div>` : "";
  const shown = playlists.filter((p) => matches(p, listFilter));
  let groups = groupBy(shown, listGroup);
  if (listGroup === "tag" && listFilter.startsWith("tag:")) groups = groups.filter(([g]) => `tag:${g}` === listFilter);
  $("#plList").innerHTML = tools + groups.map(([g, list]) => `
    ${groups.length > 1 || g ? `<h3 class="pl-genre-head">${esc(groupLabel(listGroup, g))} <span class="muted small">${list.length}</span></h3>` : ""}
    ${list.map((p) => {
    const on = playing && playing.id === p.id;
    const kind = kindOf(p);
    const sub = [`${p.entries.length} Eintr${p.entries.length === 1 ? "ag" : "äge"}`, p.loop && "Schleife",
      kind === "song" ? `Song: ${p.song}` : kind === "bars" ? `nach Takten (${songBars(p)})` : "automatisch",
      p.origin === "ai" && "KI"].filter(Boolean).join(" · ");
    return `<button class="pl-tile ${on ? "active" : ""}" data-pl-start="${esc(p.id)}" style="--c:${esc(p.color)}" aria-pressed="${!!on}"
      title="Von vorn starten">
      ${on ? icon("check", "check-mark") : ""}
      <span class="pl-tile-name">${esc(p.name)}</span>
      <span class="pl-tile-sub">${esc(sub)}</span>
      ${p.tags && p.tags.length ? `<span class="pl-tags">${p.tags.map((x) => `<span class="tag">#${esc(x)}</span>`).join("")}</span>` : ""}
    </button>`;
  }).join("")}`).join("") || `<p class="muted">Noch keine Playlists. Unten mit „Neu“ anlegen.</p>`;
}

function renderPlayer() {
  const box = $("#plPlayer");
  if (!box) return;
  renderList();
  if (!playing) { box.innerHTML = `<p class="muted small">Keine Playlist läuft. Antippen startet sie von vorn.</p>`; return; }
  const p = playlists.find((x) => x.id === playing.id);
  const adv = playing.advance === "bars" ? `nach ${playing.advance_bars} Takten`
    : playing.advance === "song" ? `am Song-Ende (${playing.song_bars} Takte)` : ADVANCE[playing.advance];
  const seg = playing.segment;
  const songTools = playing.detection === "bars" || playing.advance === "song";
  box.innerHTML = `
    <div class="pl-now">
      <span class="led ok" aria-hidden="true"></span>
      <span class="pl-now-name">${esc(playing.name)} · <b>${playing.index + 1}/${playing.count}</b> ${esc(playing.entry)}${playing.variant ? ` <small class="muted" title="Variante dieses Durchlaufs">${esc(playing.effect)} · ${playing.variant.n}/${playing.variant.of}</small>` : ""}</span>
      ${playing.cue ? `<span class="badge warn">${esc(SECTIONS.find(([k]) => k === playing.cue)[1])}-Regel</span>` : ""}
      ${playing.ended ? `<span class="badge">Ende</span>` : ""}
      ${playing.waiting ? `<span class="badge">wartet auf ${esc(srcName(playing.waiting))}</span>` : ""}
    </div>
    ${songTools && seg ? `<p class="pl-seg-now"><span class="muted small">${playing.detection === "bars" ? "Teil (nach Takten)" : "Song-Aufbau"}</span>
      <b>${esc(seg.label)}</b>${seg.index !== null ? ` <span class="mono">noch ${seg.left} T.</span>` : ""}</p>` : ""}
    <p class="muted small">Weiter ${esc(adv)}${playing.next ? `, danach: ${esc(playing.next)}` : ", das ist der letzte Eintrag"}.
      ${playing.warnings.length ? `<span class="warn-text">${esc(playing.warnings.join(" · "))}</span>` : ""}</p>
    <div class="row wrap">
      <button class="btn" data-pl-do="prev">${icon("rewind")}Zurück</button>
      <button class="btn primary" data-pl-do="next">${icon("skip-forward")}Weiter</button>
      <button class="btn" data-pl-do="stop" title="Automatik aus, das Licht bleibt wie es ist">${icon("pause")}Anhalten</button>
      ${songTools ? `<button class="btn" data-pl-do="restart_song" title="Song-Aufbau ab jetzt neu zählen: jetzt ist Takt 1 (Effekt läuft weiter)">${icon("rotate-ccw")}Takt 1 jetzt</button>
      <button class="btn" data-pl-do="skip_segment" title="Laufenden Teil beenden, weiter mit dem nächsten Teil">${icon("skip-forward")}Nächster Teil</button>` : ""}
    </div>
    ${p ? `<ol class="pl-steps">${p.entries.map((e, i) => `<li><button class="btn small ${i === playing.index ? "active" : ""}" data-pl-do="goto" data-index="${i}">${i + 1}. ${esc(e.name || effName(e.effect))}</button></li>`).join("")}</ol>` : ""}`;
}

function edit(id, pl) {
  cur = { id, pl };
  $("#plEditList").value = id || "";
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
  // Varianten: weitere Effekte für dieselbe Stelle, pro Durchlauf wird gewechselt
  const varBlock = (o, key, what) => {
    const vs = o.variants || [];
    return `<div class="pl-vars">
      ${vs.map((v, j) => `<span class="pl-var"><span class="pl-var-n mono">${j + 2}</span>
        <select data-var-effect="${key}:${j}" aria-label="${what}: Variante ${j + 2}">${effOpts(v.effect)}</select>
        ${presetSelect(v.effect, v.preset, `data-var-preset="${key}:${j}"`)}
        <button class="btn small icon danger" data-var-del="${key}:${j}" title="Variante entfernen" aria-label="Variante ${j + 2} entfernen">${icon("x")}</button></span>`).join("")}
      <span class="pl-var-tools">
        <button class="btn small" data-var-add="${key}" ${vs.length >= 7 ? "disabled" : ""} title="Weiteren Effekt für diese Stelle: bei jedem Durchlauf läuft ein anderer">${icon("plus")}Variante</button>
        ${vs.length ? `<select data-var-pick="${key}" aria-label="${what}: Wechsel" title="Wie pro Durchlauf gewechselt wird">
          <option value="order" ${(o.pick || "order") === "order" ? "selected" : ""}>der Reihe nach</option>
          <option value="random" ${o.pick === "random" ? "selected" : ""}>Zufall</option></select>` : ""}
      </span>
    </div>`;
  };
  const groups = [...new Set(store.state.devices.flatMap((d) => d.groups))];
  const known = new Set(["*", ...store.state.devices.map((d) => d.id), ...groups.map((g) => "group:" + g)]);
  const cueRow = (e, i, [sec, label]) => {
    const c = e.cues[sec];
    const kind = c ? c.action : "";
    return `<div class="pl-cue">
      <span class="pl-cue-sec">${label}${det === "bars" && usedBy(sec) ? `<small>${esc(usedBy(sec))}</small>` : ""}</span>
      <select data-cue-kind="${i}:${sec}" aria-label="${label}: was passiert">
        <option value="" ${!kind ? "selected" : ""}>nichts</option>
        <option value="switch" ${kind === "switch" ? "selected" : ""}>wechseln auf</option>
        <option value="layer" ${kind === "layer" ? "selected" : ""}>Ebene drauf</option>
      </select>
      ${c ? `<select data-cue-effect="${i}:${sec}" aria-label="${label}: Effekt">${effOpts(c.effect)}</select>
        ${presetSelect(c.effect, c.preset, `data-cue-preset="${i}:${sec}"`)}
        ${c.action === "layer" ? `<select data-cue-blend="${i}:${sec}" aria-label="Mischmodus">${Object.entries(BLEND).map(([k, l]) => `<option value="${k}" ${k === (c.blend || "add") ? "selected" : ""}>${l}</option>`).join("")}</select>` : ""}
        ${transitionFields(c.transition, `c:${i}:${sec}`, "Übergang hinein und wieder heraus, 0 = harter Schnitt")}
        ${varBlock(c, `c:${i}:${sec}`, label)}` : ""}
    </div>`;
  };
  if (!pl.structure) pl.structure = genreStructure(pl.genre || "");
  const det = pl.detection || "auto";
  const usedBy = (sec) => {
    const names = [...new Set(pl.structure.filter((s) => s.on !== false && segSection(s.kind) === sec).map((s) => s.kind))];
    if (!names.length) return "kommt nicht vor";
    const other = names.filter((k) => k !== sec).map(segLabel);
    return other.length ? `auch ${other.join(", ")}` : "";
  };
  const counts = {};
  box.innerHTML = `
    <div class="pl-song">
      <div class="pl-song-head">
        <label>Genre<select data-pl-genre aria-label="Genre">${meta.genres.map((g) => `<option value="${esc(g.id)}" ${g.id === (pl.genre || "") ? "selected" : ""}>${esc(g.label)}</option>`).join("")}</select></label>
        <div class="seg" role="group" aria-label="Erkennung der Song-Teile">
          <button class="btn small ${det === "auto" ? "active" : ""}" data-pl-det="auto" aria-pressed="${det === "auto"}" title="Breakdown, Build-up und Drop erkennt die Audio-Analyse">Automatisch</button>
          <button class="btn small ${det === "bars" ? "active" : ""}" data-pl-det="bars" aria-pressed="${det === "bars"}" title="Teile laufen nach Takten laut Song-Aufbau, ab Start des Eintrags">Nach Takten</button>
        </div>
        <span class="pl-song-total mono" id="plSongTotal">${songBars(pl)} Takte</span>
        <button class="btn small" data-pl-struct-reset title="Song-Aufbau auf die Vorlage des Genres zurücksetzen">${icon("rotate-ccw")}Vorlage</button>
      </div>
      <div class="pl-segs ${det === "auto" ? "is-auto" : ""}">
        ${pl.structure.map((s, i) => {
    counts[s.kind] = (counts[s.kind] || 0) + 1;
    const many = pl.structure.filter((x) => x.kind === s.kind).length > 1;
    const name = segLabel(s.kind) + (many ? ` ${counts[s.kind]}` : "");
    return `<div class="pl-seg ${s.on === false ? "off" : ""}" data-sec="${esc(segSection(s.kind))}">
          <label class="pl-seg-on" title="${s.on === false ? "Einschalten" : "Abschalten, wenn der Song diesen Teil nicht hat"}"><input type="checkbox" data-seg-on="${i}" ${s.on === false ? "" : "checked"}><span>${esc(name)}</span></label>
          <input type="number" data-seg-bars="${i}" min="1" max="256" value="${s.bars}" aria-label="${esc(name)}: Takte" ${s.on === false ? "disabled" : ""}>
        </div>`;
  }).join("")}
      </div>
      <p class="muted small">${det === "bars"
    ? "Nach Takten: jeder Eintrag beginnt bei Takt 1 und läuft diese Teile ab. Die Regeln unten (Breakdown, Build-up, Drop) greifen im passenden Teil. Gilt für alle Einträge, abgeschaltete Teile werden übersprungen."
    : "Automatisch: Breakdown, Build-up und Drop kommen aus der Audio-Analyse. Die Takte zählen nur für „Weiter am Song-Ende“."}</p>
    </div>
    <div class="grid-form compact2">
      <label>Name<input data-f="name" value="${esc(pl.name)}" maxlength="60"></label>
      <label>Farbe<input type="color" data-f="color" value="${esc(pl.color)}"></label>
      <label class="check"><input type="checkbox" data-f="loop" ${pl.loop ? "checked" : ""}> Nach dem letzten Eintrag von vorn</label>
      <label>Tags<input data-pl-tags value="${esc((pl.tags || []).join(", "))}" placeholder="z. B. düster, Warm-up, Fackeln" list="plTagList" title="Eigene Schlagwörter, mit Komma getrennt. Danach lässt sich die Liste gruppieren und filtern">
        <datalist id="plTagList">${allTags().map((x) => `<option value="${esc(x)}">`).join("")}</datalist></label>
      <label>Erstellt<select data-f="origin">${Object.entries(meta.origins || { user: "Eigene", ai: "Von der KI" }).map(([k, l]) => `<option value="${k}" ${k === (pl.origin || "user") ? "selected" : ""}>${esc(l)}</option>`).join("")}</select></label>
      <label class="full">Für Song<span class="pl-song-file"><input data-f="song" value="${esc(pl.song || "")}" maxlength="120" placeholder="leer = allgemein (sonst Dateiname, setzt „Aufbau in Playlist übernehmen“)"></span></label>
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
        ${varBlock(e, `e:${i}`, "Grund-Effekt")}
        <div class="pl-cues">${SECTIONS.map((s) => cueRow(e, i, s)).join("")}</div>
        <div class="pl-adv">
          <span class="muted small">Weiter</span>
          <select data-e-adv="${i}" aria-label="Wann es weitergeht">${Object.entries(ADVANCE).map(([k, l]) => `<option value="${k}" ${k === e.advance ? "selected" : ""}>${k === "song" ? `${l} (${songBars(pl)} Takte)` : l}</option>`).join("")}</select>
          ${e.advance === "bars" ? `<input type="number" data-e-bars="${i}" min="1" max="512" value="${e.advance_bars}" aria-label="Takte" class="pl-bars"> <span class="muted small">Takte</span>` : ""}
        </div>
      </li>`).join("")}
    </ol>
    <div class="row wrap"><button class="btn small" id="plEntryAdd" ${pl.entries.length >= 64 ? "disabled" : ""}>${icon("plus")}Eintrag</button></div>
    <p class="muted small">Pro Eintrag läuft der Grund-Effekt. In Breakdown, Build-up und Drop (erkannt von der Audio-Analyse) wechselt er auf einen anderen Effekt oder bekommt eine Ebene drauf, danach geht es zurück. Weiter geht es per Knopf (Live-Ansicht, MIDI) und je Eintrag optional automatisch. „Stopp“ und „Raumlicht“ beenden die Playlist.
      „+ Variante“ setzt weitere Effekte an dieselbe Stelle: Bei jedem Durchlauf (Eintrag beginnt neu, z. B. in der Schleife, oder der Drop kommt wieder) läuft ein anderer, der Reihe nach oder per Zufall (nie zweimal hintereinander derselbe).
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
  all("[data-f=origin]", "change", (el) => { pl.origin = el.value; });
  all("[data-pl-tags]", "input", (el) => {
    pl.tags = [...new Set(el.value.split(",").map((x) => x.trim().slice(0, 24)).filter(Boolean))].slice(0, 12);
  });
  all("[data-pl-genre]", "change", (el) => {
    const old = JSON.stringify(genreStructure(pl.genre || "")), mine = JSON.stringify(pl.structure.map((s) => ({ ...s, on: s.on !== false })));
    pl.genre = el.value;
    if (old === mine || confirm(`Song-Aufbau durch die Vorlage für ${genreLabel(el.value)} ersetzen?`)) pl.structure = genreStructure(el.value);
    renderEditor();
  });
  all("[data-pl-det]", "click", (el) => { pl.detection = el.dataset.plDet; renderEditor(); });
  all("[data-pl-struct-reset]", "click", () => { pl.structure = genreStructure(pl.genre || ""); renderEditor(); });
  all("[data-seg-on]", "change", (el) => { pl.structure[+el.dataset.segOn].on = el.checked; renderEditor(); });
  all("[data-seg-bars]", "input", (el) => {
    pl.structure[+el.dataset.segBars].bars = Math.min(256, Math.max(1, parseInt(el.value, 10) || 1));
    $("#plSongTotal").textContent = `${songBars(pl)} Takte`;
  });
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
  const spotOf = (key) => {   // "e:3" = Eintrag, "c:3:drop" = Regel; bei Varianten noch ":j" dahinter
    const [kind, i, a, b] = key.split(":");
    const e = pl.entries[+i];
    return kind === "e" ? [e, a] : [e.cues[a], b];
  };
  all("[data-var-add]", "click", (el) => {
    const [o] = spotOf(el.dataset.varAdd);
    (o.variants || (o.variants = [])).push({ effect: o.effect });
    renderEditor();
  });
  all("[data-var-del]", "click", (el) => {
    const [o, j] = spotOf(el.dataset.varDel);
    o.variants.splice(+j, 1);
    if (!o.variants.length) { delete o.variants; delete o.pick; }
    renderEditor();
  });
  all("[data-var-effect]", "change", (el) => { const [o, j] = spotOf(el.dataset.varEffect); o.variants[+j] = { effect: el.value }; renderEditor(); });
  all("[data-var-preset]", "change", (el) => { const [o, j] = spotOf(el.dataset.varPreset); if (el.value) o.variants[+j].preset = el.value; else delete o.variants[+j].preset; });
  all("[data-var-pick]", "change", (el) => { const [o] = spotOf(el.dataset.varPick); o.pick = el.value; });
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


// ---------- Song analysieren ----------

let song = null;   // Ergebnis der Analyse: {file, bpm, duration, keys, names, per_bar, structure, text}
const SEC_COLOR = { drop: "var(--accent)", buildup: "var(--warn)", breakdown: "#8a7dff", quiet: "#4a6a8a", normal: "var(--line)" };

async function loadSongFiles(select) {
  try {
    const files = await api("GET", "/api/audio/files");
    const keep = select || $("#songFile").value;
    $("#songFile").innerHTML = files.length
      ? files.map((f) => `<option value="${esc(f.name)}" ${f.name === keep ? "selected" : ""}>${esc(f.name)}${f.bpm ? ` · ${Math.round(f.bpm)} BPM` : ""}</option>`).join("")
      : `<option value="">Noch keine Dateien, erst hochladen</option>`;
    $("#songGo").disabled = !files.length;
  } catch (e) { toast(e.message, true); }
}

function initSong() {
  on("tab", (name) => { if (name === "playlists") loadSongFiles(); });
  $("#songUpload").addEventListener("change", async (ev) => {
    const file = ev.target.files[0];
    if (!file) return;
    const fd = new FormData();
    fd.append("file", file);
    $("#songView").innerHTML = `<p class="muted small">Lade ${esc(file.name)} hoch …</p>`;
    try {
      const r = await fetch("/api/audio/files", { method: "POST", body: fd });
      const d = await r.json();
      if (!r.ok) throw new Error(d.error || `HTTP ${r.status}`);
      await loadSongFiles(d.name);
      analyzeSong();
    } catch (e) { toast(e.message, true); $("#songView").innerHTML = ""; }
    ev.target.value = "";
  });
  $("#songGo").addEventListener("click", analyzeSong);
  $("#songView").addEventListener("click", async (e) => {
    const b = e.target.closest("[data-song]");
    if (!b || !song) return;
    if (b.dataset.song === "copy") {
      const ok = await copyText($("#songLog"), song.text);
      toast(ok ? "Song-Log kopiert" : "Bitte den Text unten markieren und kopieren", !ok);
    }
    if (b.dataset.song === "apply") applySongStructure();
  });
  window.addEventListener("resize", () => { if (song) drawSong(); });
}

async function analyzeSong() {
  const name = $("#songFile").value;
  if (!name) return;
  $("#songGo").disabled = true;
  $("#songView").innerHTML = `<p class="muted small">Analysiere ${esc(name)} … (dauert bei langen Songs bis zu einer Minute)</p>`;
  try {
    song = await api("POST", `/api/audio/files/${encodeURIComponent(name)}/song`);
    renderSong();
  } catch (e) { toast(e.message, true); $("#songView").innerHTML = ""; }
  $("#songGo").disabled = false;
}

function renderSong() {
  const s = song;
  renderAiSong();
  const total = s.structure.reduce((n, x) => n + x.bars, 0);
  const mins = `${Math.floor(s.duration / 60)}:${String(Math.round(s.duration % 60)).padStart(2, "0")}`;
  $("#songView").innerHTML = s.per_bar.length ? `
    <p class="song-meta mono">${s.bpm ? `${s.bpm.toFixed(1)} BPM` : "BPM ?"} · ${mins} · ${s.per_bar.length} Takte</p>
    <div class="song-struct" aria-label="Erkannter Aufbau">${s.structure.map((x) => `<span style="flex:${x.bars};--c:${SEC_COLOR[segSection(x.kind)] || SEC_COLOR.normal}" title="${esc(segLabel(x.kind))}: ${x.bars} Takte">${esc(segLabel(x.kind))} <b>${x.bars}</b></span>`).join("")}</div>
    <canvas id="songCanvas" class="song-canvas" aria-label="Pegel pro Takt und Band"></canvas>
    <div class="row wrap">
      <button class="btn small primary" data-song="apply" title="Aufbau als Song-Aufbau der Playlist im Editor setzen (ohne offene Playlist: neue Playlist), Erkennung „Nach Takten“">${icon("chevron-down")}Aufbau in Playlist übernehmen (${total} Takte)</button>
      <button class="btn small" data-song="copy" title="Pegel pro Takt als Text, zum Einfügen in einen KI-Chat">${icon("copy")}Song-Log kopieren</button>
    </div>
    <details class="song-log"><summary class="muted small">Song-Log ansehen</summary><textarea id="songLog" rows="8" readonly>${esc(s.text)}</textarea></details>`
    : `<p class="muted small">In der Datei wurde keine Musik erkannt.</p><textarea id="songLog" hidden></textarea>`;
  if (s.per_bar.length) drawSong();
}

/** Pegel-Streifen: eine Zeile pro Band, eine Spalte pro Takt, oben der erkannte Abschnitt */
function drawSong() {
  const c = $("#songCanvas");
  if (!c) return;
  const rows = song.per_bar, keys = song.keys;
  const dpr = window.devicePixelRatio || 1;
  const w = c.clientWidth, rowH = 14, top = 0, h = top + keys.length * rowH;
  c.width = Math.round(w * dpr); c.height = Math.round(h * dpr); c.style.height = `${h}px`;
  const g = c.getContext("2d");
  g.scale(dpr, dpr);
  const css = getComputedStyle(document.documentElement);
  const col = (v) => (v.startsWith("var(") ? css.getPropertyValue(v.slice(4, -1)).trim() : v);
  const bw = w / rows.length;
  rows.forEach((r, i) => {
    keys.forEach((k, j) => {
      const v = Math.min(100, r.avg[j]) / 100;
      g.fillStyle = `rgba(91,156,255,${(0.08 + 0.92 * v).toFixed(3)})`;
      g.fillRect(i * bw, top + j * rowH, Math.max(1, bw - 0.5), rowH - 2);
    });
  });
  // Band-Namen links in die Zeilen
  g.font = `11px ${css.getPropertyValue("--mono").trim() || "monospace"}`;
  g.textBaseline = "middle";
  keys.forEach((k, j) => {
    const name = song.names[k] || k, y = top + j * rowH + (rowH - 2) / 2;
    g.fillStyle = "rgba(10,11,13,.75)";
    g.fillRect(0, top + j * rowH, g.measureText(name).width + 8, rowH - 2);
    g.fillStyle = col("var(--text)") || "#e6e8eb";
    g.fillText(name, 4, y);
  });
}

/** In der KI-Karte: Song-Log mitschicken (nur wenn ein Song analysiert ist) */
function renderAiSong() {
  const box = $("#plAiSongBox");
  if (!box) return;
  const ok = !!(song && song.per_bar.length);
  const cb = $("#plAiSong");
  if (cb.disabled && ok) cb.checked = true;   // frisch analysiert: standardmäßig mitschicken
  cb.disabled = !ok;
  if (!ok) cb.checked = false;
  $("#plAiSongName").textContent = ok ? song.file : "kein Song analysiert";
  $("#plAiSongHint").textContent = ok ? "(Playlist für genau diesen Song, Aufbau nach Takten)"
    : "(erst oben in „Song analysieren“ einen Song analysieren, dann baut die KI die Playlist genau für diesen Song)";
}

function applySongStructure() {
  if (!cur) {
    edit(null, { name: song.file.replace(/\.[^.]+$/, "").slice(0, 60) || "Song", description: `Aufbau aus ${song.file}`,
      color: "#5b9cff", loop: false, genre: genreFilter(), detection: "bars", structure: [], origin: "user", song: "", tags: [], entries: [newEntry()] });
  }
  cur.pl.structure = song.structure.map((x) => ({ ...x }));
  cur.pl.song = song.file;
  cur.pl.detection = "bars";
  renderEditor();
  toast(`Aufbau aus ${song.file} übernommen. Speichern nicht vergessen.`);
  $("#plEditor").scrollIntoView({ behavior: "smooth", block: "start" });
}

// ---------- KI per Copy & Paste ----------

let aiPreview = null;   // {playlist, effects, warnings}
let aiSongFile = "";     // Song, dessen Log im zuletzt kopierten Prompt war

function aiWish() {
  const parts = [];
  const genre = $("#plAiGenre").value, n = $("#plAiCount").value, mood = $("#plAiMood").value.trim();
  if (genre) parts.push(`Musik: ${genre}.`);
  if (n) parts.push(`${n} Einträge.`);
  if (mood) parts.push(`Stimmung: ${mood}.`);
  const w = $("#plAiWish").value.trim();
  if (w) parts.push(w);
  return parts.join(" ");
}

export async function copyText(ta, text) {
  ta.value = text;
  let ok = false;
  if (navigator.clipboard && window.isSecureContext) {
    try { await navigator.clipboard.writeText(text); ok = true; } catch { ok = false; }
  }
  if (!ok) { ta.select(); ok = document.execCommand && document.execCommand("copy"); }
  return ok;
}

function initAi() {
  $("#plAiFxSearch").addEventListener("input", renderAiFx);
  $("#plAiFxBox").addEventListener("click", (e) => {
    const b = e.target.closest("[data-aifx]");
    if (!b) return;
    const shown = aiFxShown();
    for (const x of shown) {
      const on = b.dataset.aifx === "all" || (b.dataset.aifx === "audio" && x.audio);
      if (on) aiOff.delete(x.id); else aiOff.add(x.id);
    }
    saveAiOff();
    renderAiFx();
  });
  $("#plAiFxList").addEventListener("change", (e) => {
    const cb = e.target.closest("[data-aifx-id]");
    if (!cb) return;
    if (cb.checked) aiOff.delete(cb.dataset.aifxId); else aiOff.add(cb.dataset.aifxId);
    saveAiOff();
    renderAiCount();
  });
  $("#plAiCopy").addEventListener("click", async () => {
    try {
      const chosen = effects.filter((e) => !aiOff.has(e.id)).map((e) => e.id);
      if (!chosen.length && !confirm("Kein Effekt angehakt: Die KI schlägt dann nur neue Effekte vor. Trotzdem?")) return;
      const body = chosen.length === effects.length ? { wish: aiWish() } : { wish: aiWish(), effects: chosen };
      aiSongFile = "";
      if (song && $("#plAiSong") && $("#plAiSong").checked) { body.song = song.text; aiSongFile = song.file; }
      const r = await api("POST", "/api/playlists/prompt", body);
      $("#plAiPromptBox").open = true;
      const ok = await copyText($("#plAiPrompt"), r.text);
      toast(ok ? "Prompt kopiert. In einen KI-Chat einfügen, Antwort unten einfügen." : "Bitte den Prompt unten markieren und kopieren.");
    } catch (e) { toast(e.message, true); }
  });
  $("#plAiCheck").addEventListener("click", async () => {
    const text = $("#plAiAnswer").value;
    if (!text.trim()) { toast("Erst die KI-Antwort einfügen", true); return; }
    try {
      aiPreview = await api("POST", "/api/playlists/import", { text });
      if (aiSongFile) aiPreview.playlist.song = aiSongFile;
      renderAiPreview();
    } catch (e) { aiPreview = null; renderAiPreview(); toast(e.message, true); }
  });
  $("#plAiPreview").addEventListener("click", async (e) => {
    const b = e.target.closest("[data-ai]");
    if (!b || !aiPreview) return;
    if (b.dataset.ai === "edit") {   // in den Editor, neue Effekte gehen dabei nicht mit
      if (aiPreview.effects.length && !confirm("Neue Effekte der KI gehen im Editor verloren (Einträge mit ihnen fallen weg). Trotzdem?")) return;
      const keys = new Set(aiPreview.effects.map((x) => x.key));
      const pl = structuredClone(aiPreview.playlist);
      pl.entries = pl.entries.filter((x) => !keys.has(x.effect)).map((x) => ({ ...x,
        cues: Object.fromEntries(Object.entries(x.cues || {}).filter(([, c]) => !keys.has(c.effect))) }));
      if (!pl.entries.length) { toast("Ohne die neuen Effekte bleibt kein Eintrag übrig", true); return; }
      edit(null, pl);
      $("#plEditor").scrollIntoView({ behavior: "smooth", block: "start" });
      return;
    }
    try {
      const r = await api("POST", "/api/playlists/accept", { playlist: aiPreview.playlist, effects: aiPreview.effects });
      toast(`Playlist gespeichert${r.effects.length ? `, ${r.effects.length} neue Effekte im Ordner „KI · ${aiPreview.playlist.name}“` : ""}`);
      if (b.dataset.ai === "start") action("playlist.start", { playlist: r.id, index: 0 });
      aiPreview = null;
      $("#plAiAnswer").value = "";
      renderAiPreview();
      cur = null;
      await refresh();
      const p = playlists.find((x) => x.id === r.id);
      if (p) { const { id, ...pl } = structuredClone(p); edit(id, pl); }
    } catch (err) { toast(err.message, true); }
  });
}

function renderAiPreview() {
  const box = $("#plAiPreview");
  const p = aiPreview;
  if (!p) { box.innerHTML = ""; return; }
  const newFx = new Map(p.effects.map((x) => [x.key, x.effect.name]));
  const nm = (id) => (newFx.has(id) ? `${newFx.get(id)} (neu)` : effName(id));
  const tr = (t) => {
    if (!t) return "";
    const bits = [`${t.fade} ${{ s: "s", beats: "Beats", bars: "Takte" }[t.unit] || t.unit}`];
    if (t.drive) bits.push(`Tempo ${srcName(t.drive)}`);
    if (t.wait_band) bits.push(`wartet auf ${srcName(t.wait_band)}`);
    return bits.join(", ");
  };
  box.innerHTML = `
    <div class="pl-ai-prev">
      <h3>${esc(p.playlist.name)} <span class="muted small">${p.playlist.entries.length} Einträge${p.effects.length ? ` · ${p.effects.length} neue${p.effects.length === 1 ? "r" : ""} Effekt${p.effects.length === 1 ? "" : "e"}` : ""}</span></h3>
      ${p.playlist.description ? `<p class="muted small">${esc(p.playlist.description)}</p>` : ""}
      <ol class="pl-ai-list">${p.playlist.entries.map((e) => `<li>
        <b>${esc(e.name || nm(e.effect))}</b> <span class="muted">· ${esc(nm(e.effect))} · Übergang ${esc(tr(e.transition))}</span>
        ${Object.entries(e.cues || {}).map(([sec, c]) => `<div class="small">${esc(SECTIONS.find(([k]) => k === sec)[1])}: ${c.action === "layer" ? "Ebene" : "wechseln auf"} ${esc(nm(c.effect))}${c.transition ? ` (${esc(tr(c.transition))})` : ""}</div>`).join("")}
        <div class="small muted">Weiter ${esc(e.advance === "bars" ? `nach ${e.advance_bars} Takten` : ADVANCE[e.advance || "manual"])}</div>
      </li>`).join("")}</ol>
      ${p.warnings.length ? `<details class="pl-ai-warn" open><summary class="small">${p.warnings.length} Hinweis${p.warnings.length === 1 ? "" : "e"}</summary><ul class="small">${p.warnings.map((w) => `<li>${esc(w)}</li>`).join("")}</ul></details>` : ""}
      <div class="row end">
        <button class="btn small" data-ai="edit" title="Ohne Speichern in den Editor oben">Im Editor öffnen</button>
        <button class="btn small primary" data-ai="save">Übernehmen</button>
        <button class="btn small" data-ai="start">${icon("play")}Übernehmen und starten</button>
      </div>
    </div>`;
}

// ---------- Welche Effekte gehen im KI-Prompt mit ----------
// Gemerkt werden die abgewählten, damit neue Effekte von selbst dabei sind.

const AI_OFF_KEY = "pl.aiFxOff";
const aiOff = new Set((() => {
  try { const v = JSON.parse(localStorage.getItem(AI_OFF_KEY)); return Array.isArray(v) ? v : []; } catch { return []; }
})());
function saveAiOff() {
  try { localStorage.setItem(AI_OFF_KEY, JSON.stringify([...aiOff].filter((id) => effects.some((e) => e.id === id)))); } catch { /* egal */ }
}

/** Effekte in Ordner-Reihenfolge: [{path, items}] */
function effectsByFolder() {
  const byId = new Map(effects.map((e) => [e.id, e]));
  const used = new Set();
  const out = [];
  const walk = (items, path) => {
    const here = items.filter((it) => typeof it === "string" && byId.has(it)).map((it) => { used.add(it); return byId.get(it); });
    if (here.length) out.push({ path, items: here });
    for (const it of items) if (it && typeof it === "object") walk(it.items || [], path ? `${path} / ${it.name}` : it.name);
  };
  walk((effectFolders && effectFolders.items) || [], "");
  const rest = effects.filter((e) => !used.has(e.id));
  if (rest.length) out.push({ path: "", items: rest });
  return out;
}

function aiFxShown() {
  const q = $("#plAiFxSearch").value.trim().toLowerCase();
  return effects.filter((e) => !q || e.name.toLowerCase().includes(q) || (e.tags || []).some((t) => t.toLowerCase().includes(q)));
}

function renderAiCount() {
  const n = effects.filter((e) => !aiOff.has(e.id)).length;
  $("#plAiFxCount").textContent = n === effects.length ? `alle ${n}` : `${n} von ${effects.length}`;
  $("#plAiFxBox").classList.toggle("partial", n !== effects.length);
}

function renderAiFx() {
  const shown = new Set(aiFxShown().map((e) => e.id));
  const groups = effectsByFolder().map((g) => ({ ...g, items: g.items.filter((e) => shown.has(e.id)) })).filter((g) => g.items.length);
  $("#plAiFxList").innerHTML = groups.map((g) => `<div class="pl-ai-fx-group">${g.path ? `<div class="pl-ai-fx-folder">${icon("folder")}${esc(g.path)}</div>` : ""}
    ${g.items.map((e) => `<label class="check"><input type="checkbox" data-aifx-id="${esc(e.id)}" ${aiOff.has(e.id) ? "" : "checked"}>
      <span>${esc(e.name)}</span>${e.audio ? `<span class="badge" title="reagiert auf Musik oder Takt" aria-label="reagiert auf Musik">${icon("music")}</span>` : ""}</label>`).join("")}</div>`).join("")
    || `<p class="muted small">Nichts gefunden.</p>`;
  renderAiCount();
}
