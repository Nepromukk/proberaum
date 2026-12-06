// Tab „Szenen": Szenen als große Knöpfe (mit Überblendung aktivieren) und Szenen-Editor.

import { $, action, api, esc, icon, on, store, targetLabel, targetOptions, toast, unitSelect, unitShort } from "./core.js";

let scenes = [];
let effects = [];
let cur = null;   // {id, scene}
let live = { active: null, modified: false };

export function initScenes() {
  on("tab", (name) => { if (name === "szenen") refresh(); });
  on("ws:scenes", refresh);
  on("effects-changed", refresh);
  on("live", (l) => {
    if (!l || !l.scene) return;
    const changed = l.scene.active !== live.active || l.scene.modified !== live.modified;
    live = l.scene;
    if (changed) renderButtons();
  });
  $("#sceneButtons").addEventListener("click", (e) => {
    const b = e.target.closest("[data-scene]");
    if (!b) return;
    const fade = $("#sceneFadeOverride").value;
    action("scene.activate", { scene: b.dataset.scene, fade: fade === "" ? null : parseFloat(fade) });
  });
  $("#sceneEditList").addEventListener("change", (e) => {
    const id = e.target.value;
    if (id === "") return;
    const s = scenes.find((x) => x.id === id);
    if (s) edit(s.id, structuredClone(s));
  });
  $("#sceneNew").addEventListener("click", () => edit(null, { name: "Neue Szene", description: "", fade_s: 2, color: "#ff7a30", faders: [], entries: [{ target: "*", effect: effects[0] ? effects[0].id : "aus" }] }));
  $("#sceneCapture").addEventListener("click", async () => {
    try {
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
    live = { active: s.active, modified: s.modified };
    renderButtons();
    $("#sceneEditList").innerHTML = `<option value="">Szene zum Bearbeiten wählen …</option>` +
      scenes.map((x) => `<option value="${esc(x.id)}" ${cur && cur.id === x.id ? "selected" : ""}>${esc(x.name)}</option>`).join("");
    if (cur) renderEditor();
  } catch (err) { toast(err.message, true); }
}

function renderButtons() {
  $("#sceneButtons").innerHTML = scenes.map((s) => `
    <button class="scene-btn ${s.id === live.active ? "active" : ""}" data-scene="${esc(s.id)}" style="--c:${esc(s.color)}" title="${esc(s.description)}" aria-pressed="${s.id === live.active}">
      ${s.id === live.active ? icon("check", "check-mark") : ""}
      <span class="scene-name">${esc(s.name)}</span>
      <span class="scene-sub">${s.entries.length} Zuweisung${s.entries.length === 1 ? "" : "en"} · ${s.fade_s} ${unitShort(s.fade_unit)}</span>
      ${s.id === live.active && live.modified ? '<span class="badge warn">geändert</span>' : ""}
    </button>`).join("") || `<p class="muted">Noch keine Szenen.</p>`;
}

function edit(id, scene) {
  cur = { id, scene };
  renderEditor();
}

function renderEditor() {
  const box = $("#sceneEditor");
  if (!cur) { box.innerHTML = ""; return; }
  const s = cur.scene;
  const effOpts = (sel) => effects.map((e) => `<option value="${esc(e.id)}" ${e.id === sel ? "selected" : ""}>${esc(e.name)}</option>`).join("")
    + (effects.some((e) => e.id === sel) ? "" : `<option value="${esc(sel)}" selected>${esc(sel)} (fehlt!)</option>`);
  const used = new Set(s.entries.flatMap((e) => (effects.find((x) => x.id === e.effect) || {}).faders || []));
  const presetSelect = (e, i) => {
    const ps = (effects.find((x) => x.id === e.effect) || {}).presets || [];
    const known = !e.preset || ps.some((p) => p.id === e.preset);
    if (!ps.length && known) {
      return `<select data-preset="${i}" disabled title="Dieser Effekt hat noch keine Presets. Anlegen im Tab Effekte mit „Als Preset speichern“"><option>kein Preset</option></select>`;
    }
    return `<select data-preset="${i}" aria-label="Preset" title="Gespeicherte Variante des Effekts">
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
    <div class="row end">
      ${cur.id ? '<button class="btn small danger" id="sceneDelete">Löschen</button>' : ""}
      <button class="btn small" id="sceneTry">Ausprobieren</button>
      <button class="btn small primary" id="sceneSave">Speichern</button>
    </div>`;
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
    toast(`Szene „${r.scene.name}" gespeichert`);
    refresh();
  } catch (e) { toast(e.message, true); }
}
