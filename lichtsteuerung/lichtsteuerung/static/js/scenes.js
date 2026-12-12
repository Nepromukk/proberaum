// Tab „Szenen": Szenen als große Knöpfe (mit Überblendung aktivieren) und Szenen-Editor.

import { $, $$, action, api, debounce, effectOptions, esc, icon, on, previewOn, store, targetLabel, targetOptions, toast, unitSelect, unitShort } from "./core.js";
import { RoomView } from "./room.js";

let scenes = [];
let effects = [];
let effectFolders = null;
const PAD_MODES = { hold: "Halten", toggle: "Umschalten", set: "Setzen" };
let cur = null;   // {id, scene}
let live = { active: null, modified: false };
let active = false;
let room = null;
let savedJson = "";   // gespeicherter Stand der offenen Szene (für „geändert“)

export function initScenes() {
  room = new RoomView($("#scnRoom"), { mode: "3d", source: "live" });
  $$("[data-scnview]").forEach((b) => b.addEventListener("click", () => {
    room.setMode(b.dataset.scnview);
    $$("[data-scnview]").forEach((x) => x.classList.toggle("active", x === b));
  }));
  on("tab", (name) => {
    active = name === "szenen";
    if (active) { refresh(); room.resize(); pushPreview(); }
    else api("POST", "/api/scenes/preview", { scene: null }).catch(() => {});
  });
  on("preview", () => pushPreview());
  $("#scnPads").addEventListener("click", (e) => {
    const b = e.target.closest("[data-pad-slot]");
    if (!b || !cur) return;
    const i = +b.dataset.padSlot;
    const s = cur.scene;
    s.pads = s.pads || [];
    if (!s.pads[i]) {   // freier Platz: Pad genau hier anlegen (MIDI-Nummer = Platz)
      while (s.pads.length < i) s.pads.push(null);
      s.pads[i] = { effect: effects[0] ? effects[0].id : "aus", mode: "hold" };
      renderEditor();
    }
    const row = $(`#sceneEditor [data-pad-row="${i}"]`);
    if (row) { row.scrollIntoView({ behavior: "smooth", block: "center" }); row.classList.add("flash"); setTimeout(() => row.classList.remove("flash"), 900); }
  });
  on("ws:scenes", refresh);
  on("effects-changed", refresh);
  on("live", (l) => {
    if (!l || !l.scene) return;
    const changed = l.scene.active !== live.active || l.scene.modified !== live.modified;
    live = l.scene;
    if (changed) renderButtons();
  });
  $("#sceneButtons").addEventListener("click", (e) => {
    const ed = e.target.closest("[data-scene-edit]");
    if (ed) {
      const sc = scenes.find((x) => x.id === ed.dataset.sceneEdit);
      if (sc && confirmLeave()) edit(sc.id, structuredClone(sc));
      return;
    }
    const b = e.target.closest("[data-scene]");
    if (!b) return;
    const fade = $("#sceneFadeOverride").value;
    action("scene.activate", { scene: b.dataset.scene, fade: fade === "" ? null : parseFloat(fade) });
  });
  $("#sceneEditList").addEventListener("change", (e) => {
    const id = e.target.value;
    if (id === "") return;
    const s = scenes.find((x) => x.id === id);
    if (s && confirmLeave()) edit(s.id, structuredClone(s));
    else e.target.value = cur && cur.id ? cur.id : "";
  });
  $("#sceneNew").addEventListener("click", () => confirmLeave() && edit(null, { name: "Neue Szene", description: "", fade_s: 2, color: "#ff7a30", faders: [], pads: [], entries: [{ target: "*", effect: effects[0] ? effects[0].id : "aus" }] }));
  $("#sceneCapture").addEventListener("click", async () => {
    try {
      if (!confirmLeave()) return;
      const r = await api("POST", "/api/scenes/capture", {});
      edit(null, { description: "", color: "#ff7a30", faders: [], ...r.scene });
      if (r.warnings.length) toast(r.warnings.join(" · "), true);
    } catch (e) { toast(e.message, true); }
  });
}

async function refresh() {
  try {
    const [s, e] = await Promise.all([api("GET", "/api/scenes"), api("GET", "/api/effects")]);
    scenes = s.scenes;
    effects = e.effects;
    effectFolders = e.folders;
    live = { active: s.active, modified: s.modified };
    renderButtons();
    $("#sceneEditList").innerHTML = `<option value="">Szene zum Bearbeiten wählen …</option>` +
      scenes.map((x) => `<option value="${esc(x.id)}" ${cur && cur.id === x.id ? "selected" : ""}>${esc(x.name)}</option>`).join("");
    renderEditor();
  } catch (err) { toast(err.message, true); }
}

function renderButtons() {
  $("#sceneButtons").innerHTML = scenes.map((s) => `
    <div class="scn-tile ${cur && cur.id === s.id ? "editing" : ""}">
    <button class="scene-btn ${s.id === live.active ? "active" : ""}" data-scene="${esc(s.id)}" style="--c:${esc(s.color)}" title="${esc(s.description)}" aria-pressed="${s.id === live.active}">
      ${s.id === live.active ? icon("check", "check-mark") : ""}
      <span class="scene-name">${esc(s.name)}</span>
      <span class="scene-sub">${s.entries.length} Zuweisung${s.entries.length === 1 ? "" : "en"}${(s.pads || []).filter(Boolean).length ? ` · ${(s.pads || []).filter(Boolean).length} Pads` : ""} · ${s.fade_s} ${unitShort(s.fade_unit)}</span>
      ${s.id === live.active && live.modified ? '<span class="badge warn">geändert</span>' : ""}
    </button>
    <button class="btn small icon scn-edit-btn" data-scene-edit="${esc(s.id)}" title="„${esc(s.name)}“ bearbeiten" aria-label="${esc(s.name)} bearbeiten">${icon("pencil")}</button>
    </div>`).join("") || `<p class="muted">Noch keine Szenen.</p>`;
}

const isDirty = () => !!cur && JSON.stringify(cur.scene) !== savedJson;

function confirmLeave() {
  return !isDirty() || confirm(`Änderungen an „${cur.scene.name}“ verwerfen?`);
}

function edit(id, scene) {
  cur = { id, scene };
  savedJson = id ? JSON.stringify(scene) : "";
  renderEditor();
  renderButtons();
  if (window.matchMedia("(max-width: 1000px)").matches) $(".scn-edit").scrollIntoView({ behavior: "smooth", block: "start" });
}

function markDirty() {
  $("#sceneDirty").hidden = !isDirty();
  $(".scn-edit").classList.toggle("dirty", isDirty());
  pushPreview();
}

// Szene im Raum zeigen, ohne sie live zu schalten (Entwurf, wie im Effekt-Editor)
const pushPreview = debounce(async () => {
  if (!active) return;
  const show = !!cur && previewOn();
  room.setSource(show ? "draft" : "live");
  $("#scnRoomNote").textContent = show ? "Vorschau: diese Szene (nicht live)" : "Vorschau: live";
  try {
    const r = await api("POST", "/api/scenes/preview", { scene: show ? cur.scene : null });
    if (r.warnings && r.warnings.length) $("#scnRoomNote").textContent += ` · ${r.warnings.join(" · ")}`;
  } catch (e) { $("#scnRoomNote").textContent = e.message; }
}, 120);

function renderPadGrid() {
  const box = $("#scnPads");
  if (!cur) { box.innerHTML = `<p class="muted small">Erst eine Szene öffnen.</p>`; return; }
  const pads = cur.scene.pads || [];
  const name = (pd) => pd.name || (effects.find((x) => x.id === pd.effect) || {}).name || pd.effect;
  box.innerHTML = [...Array(8).keys()].map((i) => {
    const pd = pads[i];
    return pd
      ? `<button class="scn-pad on" data-pad-slot="${i}" title="Pad ${i + 1}: ${esc(name(pd))} (${PAD_MODES[pd.mode] || pd.mode}). Antippen = bearbeiten"><span class="mono">${i + 1}</span><b>${esc(name(pd))}</b><small>${PAD_MODES[pd.mode] || pd.mode}</small></button>`
      : `<button class="scn-pad" data-pad-slot="${i}" title="Platz ${i + 1} frei: antippen = Effekt-Pad anlegen"><span class="mono">${i + 1}</span>${icon("plus")}</button>`;
  }).join("");
}
const renderPadGridSoon = debounce(renderPadGrid, 150);

function renderEditor() {
  const box = $("#sceneEditor");
  renderPadGrid();
  if (!cur) {
    box.innerHTML = `<p class="muted scn-empty">Links eine Szene mit dem Stift öffnen, „Neu“ oder „Aus aktuellen Zuweisungen“.</p>`;
    $("#sceneBarBtns").innerHTML = "";
    $("#sceneEditTitle").textContent = "Szene bearbeiten";
    markDirty();
    return;
  }
  const s = cur.scene;
  const title = () => { $("#sceneEditTitle").textContent = cur.id ? s.name || "Szene" : `${s.name || "Szene"} (neu)`; };
  title();
  $("#sceneBarBtns").innerHTML = `
      ${cur.id ? '<button class="btn small danger" id="sceneDelete">Löschen</button>' : ""}
      <button class="btn small" id="sceneTry" title="Live schalten ohne zu speichern (ohne Überblendung)">Ausprobieren</button>
      <button class="btn small primary" id="sceneSave">Speichern</button>`;
  const effOpts = (sel) => effectOptions(effects, effectFolders, sel)
    + (effects.some((e) => e.id === sel) ? "" : `<option value="${esc(sel)}" selected>${esc(sel)} (fehlt!)</option>`);
  const used = new Set(s.entries.flatMap((e) => (effects.find((x) => x.id === e.effect) || {}).faders || []));
  const presetSelect = (e, i, attr = "data-preset") => {
    const ps = (effects.find((x) => x.id === e.effect) || {}).presets || [];
    const known = !e.preset || ps.some((p) => p.id === e.preset);
    if (!ps.length && known) {
      return `<select ${attr}="${i}" disabled title="Dieser Effekt hat noch keine Presets. Anlegen im Tab Effekte mit „Als Preset speichern“"><option>kein Preset</option></select>`;
    }
    return `<select ${attr}="${i}" aria-label="Preset" title="Gespeicherte Variante des Effekts">
      <option value="">ohne Preset</option>
      ${ps.map((p) => `<option value="${esc(p.id)}" ${p.id === e.preset ? "selected" : ""}>${esc(p.name)}${p.error ? " (passt nicht mehr)" : ""}</option>`).join("")}
      ${known ? "" : `<option value="${esc(e.preset)}" selected>${esc(e.preset)} (fehlt!)</option>`}
    </select>`;
  };
  const knownTargets = new Set(["*", ...store.state.devices.map((d) => d.id),
    ...store.state.devices.flatMap((d) => d.groups.map((g) => "group:" + g))]);
  box.innerHTML = `
    <div class="grid-form compact2">
      <label>Name<input data-f="name" value="${esc(s.name)}"></label>
      <label>Überblendung<span class="with-unit"><input type="number" data-f="fade_s" min="0" max="64" step="0.1" value="${s.fade_s}">${unitSelect('data-f="fade_unit"', s.fade_unit)}</span></label>
      <label>Farbe des Knopfs<input type="color" data-f="color" value="${esc(s.color)}"></label>
      <label class="full">Beschreibung<input data-f="description" value="${esc(s.description)}"></label>
    </div>
    <div class="entries">
      ${s.entries.map((e, i) => `
        <div class="entry-row">
          <select data-target="${i}">${targetOptions(e.target)}${knownTargets.has(e.target) ? "" : `<option value="${esc(e.target)}" selected>${esc(targetLabel(e.target))} (unbekannt)</option>`}</select>
          <span class="muted arrow">${icon("arrow-right")}</span>
          <select data-effect="${i}">${effOpts(e.effect)}</select>
          ${presetSelect(e, i)}
          <button class="btn small icon danger" data-del="${i}" title="Zuweisung entfernen" aria-label="Zuweisung entfernen">${icon("x")}</button>
        </div>`).join("")}
      <div class="row wrap"><button class="btn small" id="entryAdd">${icon("plus")}Zuweisung</button>
        <input id="entryGroup" placeholder="oder Gruppe eintippen, z. B. fackeln" class="cidr" aria-label="Gruppe"><button class="btn small" id="entryAddGroup">${icon("plus")}Gruppe</button>
        <button class="btn small" data-groups title="Geräte zu Gruppen zusammenfassen">${icon("group")}Gruppen …</button></div>
      <p class="muted small">Reihenfolge egal: Gerät schlägt Gruppe, Gruppe schlägt „Alle Geräte“.</p>
    </div>
    <div class="fader-names">
      <h3 class="small muted">Fader in der Live-Ansicht</h3>
      <div class="grid-form compact2">
        ${[0, 1, 2, 3].map((i) => `<label>Fader ${i + 1}<input data-fader-name="${i}" maxlength="24" value="${esc((s.faders || [])[i] || "")}" placeholder="${used.has(i + 1) ? "genutzt, ohne Namen" : "nicht genutzt"}"></label>`).join("")}
      </div>
      <p class="muted small">Name für den DJ, z. B. „Intensität“. In der Live-Ansicht erscheinen Fader, die ein Effekt der Szene nutzt oder die hier einen Namen haben.</p>
    </div>
    <div class="scene-pads">
      <h3 class="small muted">Effekt-Pads in der Live-Ansicht</h3>
      ${(s.pads || []).map((pd, i) => pd ? `
        <div class="entry-row pad-row" data-pad-row="${i}">
          <span class="pad-slot" title="Platz ${i + 1}, per MIDI auf „Effekt-Pad ${i + 1}“">${i + 1}</span>
          <select data-pad-effect="${i}" aria-label="Effekt">${effOpts(pd.effect)}</select>
          ${presetSelect(pd, i, "data-pad-preset")}
          <select data-pad-mode="${i}" aria-label="Verhalten">${Object.entries(PAD_MODES).map(([k, l]) => `<option value="${k}" ${pd.mode === k ? "selected" : ""}>${l}</option>`).join("")}</select>
          <input data-pad-name="${i}" maxlength="24" value="${esc(pd.name || "")}" placeholder="Name (sonst Effekt)" aria-label="Name auf dem Pad">
          <button class="btn small icon danger" data-pad-del="${i}" title="Pad leeren" aria-label="Pad leeren">${icon("x")}</button>
        </div>` : "").join("")}
      <div class="row wrap"><button class="btn small" id="padAdd" ${(s.pads || []).filter(Boolean).length >= 8 ? "disabled" : ""}>${icon("plus")}Effekt-Pad</button></div>
      <p class="muted small">Ein Pad löst seinen Effekt direkt aus, auf den Gruppen, die live unter „Ziel“ gewählt sind (nichts gewählt = alle Geräte).
        <b>Halten</b>: solange gedrückt. <b>Umschalten</b>: an bis zum nächsten Tippen. <b>Setzen</b>: bleibt bis zum nächsten Pad oder Szenenwechsel.
        Per MIDI auf Platz 1–8 (Tab MIDI → „Effekt-Pad 1“ …).</p>
    </div>
`;
  box.oninput = box.onchange = () => { markDirty(); renderPadGridSoon(); title(); };
  markDirty();
  box.querySelectorAll("[data-f]").forEach((el) => el.addEventListener("input", () => {
    const k = el.dataset.f;
    s[k] = k === "fade_s" ? parseFloat(el.value) || 0 : el.value;
  }));
  box.querySelectorAll("[data-fader-name]").forEach((el) => el.addEventListener("input", () => {
    const f = [...(s.faders || [])];
    while (f.length < 4) f.push("");
    f[+el.dataset.faderName] = el.value;
    s.faders = f;
  }));
  box.querySelectorAll("[data-target]").forEach((el) => el.addEventListener("change", () => { s.entries[+el.dataset.target].target = el.value; }));
  box.querySelectorAll("[data-effect]").forEach((el) => el.addEventListener("change", () => {
    const e = s.entries[+el.dataset.effect];
    e.effect = el.value;
    delete e.preset;   // Presets gehören zum Effekt
    renderEditor();
  }));
  box.querySelectorAll("[data-preset]").forEach((el) => el.addEventListener("change", () => {
    const e = s.entries[+el.dataset.preset];
    if (el.value) e.preset = el.value; else delete e.preset;
  }));
  box.querySelectorAll("[data-del]").forEach((el) => el.addEventListener("click", () => { s.entries.splice(+el.dataset.del, 1); renderEditor(); }));
  const pads = () => { s.pads = s.pads || []; return s.pads; };
  box.querySelectorAll("[data-pad-effect]").forEach((el) => el.addEventListener("change", () => {
    const pd = pads()[+el.dataset.padEffect];
    pd.effect = el.value;
    delete pd.preset;
    renderEditor();
  }));
  box.querySelectorAll("[data-pad-preset]").forEach((el) => el.addEventListener("change", () => {
    const pd = pads()[+el.dataset.padPreset];
    if (el.value) pd.preset = el.value; else delete pd.preset;
  }));
  box.querySelectorAll("[data-pad-mode]").forEach((el) => el.addEventListener("change", () => { pads()[+el.dataset.padMode].mode = el.value; }));
  box.querySelectorAll("[data-pad-name]").forEach((el) => el.addEventListener("input", () => { pads()[+el.dataset.padName].name = el.value; }));
  box.querySelectorAll("[data-pad-del]").forEach((el) => el.addEventListener("click", () => {
    pads()[+el.dataset.padDel] = null;   // Platz bleibt frei, die anderen Pads behalten ihre Nummer (MIDI)
    while (s.pads.length && !s.pads[s.pads.length - 1]) s.pads.pop();
    renderEditor();
  }));
  $("#padAdd").addEventListener("click", () => {
    const list = pads();
    const free = list.findIndex((x) => !x);
    const pd = { effect: effects[0] ? effects[0].id : "aus", mode: "hold" };
    if (free >= 0) list[free] = pd; else if (list.length < 8) list.push(pd);
    renderEditor();
  });
  $("#entryAdd").addEventListener("click", () => {
    const used = new Set(s.entries.map((e) => e.target));
    const free = ["*", ...store.state.devices.map((d) => d.id)].find((t) => !used.has(t)) || "*";
    s.entries.push({ target: free, effect: effects[0] ? effects[0].id : "aus" });
    renderEditor();
  });
  $("#entryAddGroup").addEventListener("click", () => {
    const g = $("#entryGroup").value.trim();
    if (!g) return;
    s.entries.push({ target: "group:" + g, effect: effects[0] ? effects[0].id : "aus" });
    renderEditor();
  });
  $("#sceneSave").addEventListener("click", save);
  $("#sceneTry").addEventListener("click", async () => {
    // Ungespeichert ausprobieren: Zuweisungen direkt setzen
    for (const e of s.entries) action("effect.assign", { target: e.target, effect: e.effect, preset: e.preset || null });
    toast("Zuweisungen gesetzt (ohne Überblendung). Speichern nicht vergessen.");
  });
  if (cur.id) $("#sceneDelete").addEventListener("click", async () => {
    if (!confirm(`Szene „${s.name}" löschen?`)) return;
    try { await api("DELETE", `/api/scenes/${encodeURIComponent(cur.id)}`); cur = null; refresh(); }
    catch (e) { toast(e.message, true); }
  });
}

async function save() {
  try {
    const r = cur.id ? await api("PUT", `/api/scenes/${encodeURIComponent(cur.id)}`, { scene: cur.scene })
      : await api("POST", "/api/scenes", { scene: cur.scene });
    cur = { id: r.id, scene: r.scene };
    savedJson = JSON.stringify(r.scene);
    toast(`Szene „${r.scene.name}" gespeichert`);
    refresh();
  } catch (e) { toast(e.message, true); }
}
