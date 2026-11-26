// Tab „Effekte": Bibliothek, Editor mit Ebenen und Modulation, Entwurfs-Vorschau, KI per Copy & Paste.
// Jede Änderung geht sofort als Entwurf an den Server (nur Vorschau, nie an die Geräte),
// erst „Live schalten" oder „Live bearbeiten" bringt den Effekt auf die Lampen.

import { $, $$, action, api, debounce, esc, fieldControl, icon, on, store, targetOptions, toast } from "./core.js";
import { RoomView } from "./room.js";

let catalog = null;
let list = [];
let cur = null;          // {id, effect}
let savedJson = "";
let target = "*";
let liveEdit = false;
let active = false;
let room = null;

const isDirty = () => cur && JSON.stringify(cur.effect) !== savedJson;

export async function initEffects() {
  room = new RoomView($("#fxRoom"), { mode: "3d", source: "draft" });
  $$("[data-fxview]").forEach((b) => b.addEventListener("click", () => {
    room.setMode(b.dataset.fxview);
    $$("[data-fxview]").forEach((x) => x.classList.toggle("active", x === b));
  }));
  on("state", () => { $("#fxTarget").innerHTML = targetOptions(target); });
  on("effects-changed", refreshList);
  on("tab", (name) => {
    active = name === "effekte";
    if (active) { room.resize(); pushDraft(); } else api("POST", "/api/draft", { effect: null }).catch(() => {});
  });
  $("#fxTarget").addEventListener("change", (e) => { target = e.target.value; pushDraft(); });
  $("#fxSearch").addEventListener("input", renderList);
  $("#fxToggle").addEventListener("click", () => setListCollapsed(!$(".fx-list").classList.contains("collapsed")));
  setListCollapsed(NARROW.matches);
  NARROW.addEventListener("change", (m) => setListCollapsed(m.matches));
  $("#fxList").addEventListener("click", (e) => {
    const item = e.target.closest("[data-fx]");
    if (item) {
      openEffect(item.dataset.fx);
      if (NARROW.matches) setListCollapsed(true);
    }
  });
  $("#fxNew").addEventListener("click", () => {
    if (!confirmDiscard()) return;
    setCurrent(null, { name: "Neuer Effekt", description: "", brightness: 1, speed: 1, mods: [],
      layers: [layerFromDefaults("gradient")] }, true);
  });
  $("#fxDuplicate").addEventListener("click", () => {
    if (!cur) return;
    setCurrent(null, { ...structuredClone(cur.effect), name: cur.effect.name + " (Kopie)" }, true);
  });
  $("#fxSave").addEventListener("click", () => save(false));
  $("#fxSaveNew").addEventListener("click", () => save(true));
  $("#fxDelete").addEventListener("click", remove);
  $("#fxRevert").addEventListener("click", () => { if (cur && cur.id) openEffect(cur.id, true); });
  $("#fxLive").addEventListener("click", goLive);
  $("#fxLiveEdit").addEventListener("change", (e) => {
    liveEdit = e.target.checked;
    if (liveEdit) { pushLive(); toast("Änderungen gehen jetzt direkt auf die Lampen"); }
  });
  $("#fxAddLayer").addEventListener("click", () => {
    if (cur.effect.layers.length >= 8) return toast("Höchstens 8 Ebenen", true);
    cur.effect.layers.push(layerFromDefaults("twinkle", { blend: "add" }));
    renderEditor(); changed();
  });
  $("#fxPromptCopy").addEventListener("click", copyPrompt);
  $("#fxImport").addEventListener("click", () => importText($("#fxAnswer").value));
  $("#fxJsonApply").addEventListener("click", () => importText($("#fxJson").value));
  $("#fxJsonDetails").addEventListener("toggle", () => { $("#fxJson").value = JSON.stringify(cur.effect, null, 2); });
  window.addEventListener("beforeunload", (e) => { if (isDirty()) e.preventDefault(); });

  catalog = (await api("GET", "/api/effects/schema")).catalog;
  await refreshList();
  const first = list.find((x) => x.id === "glut") || list[0];
  if (first) await openEffect(first.id, true);
}

// ---------- Bibliothek ----------

async function refreshList() {
  const r = await api("GET", "/api/effects");
  list = r.effects;
  renderList();
  const errs = Object.entries(r.errors || {});
  $("#fxErrors").innerHTML = errs.length
    ? `<p class="error">Fehlerhafte Effekt-Dateien: ${errs.map(([k, v]) => `<b>${esc(k)}</b>: ${esc(v)}`).join("<br>")}</p>` : "";
}

// Tablet hochkant und Handy: Liste nach der Auswahl einklappen, damit der Editor sofort sichtbar ist
const NARROW = window.matchMedia("(max-width: 1000px)");

function setListCollapsed(on) {
  $(".fx-list").classList.toggle("collapsed", on);
  $("#fxToggle").textContent = on ? "Liste zeigen" : "Liste ausblenden";
}

function renderList() {
  const q = $("#fxSearch").value.trim().toLowerCase();
  $("#fxList").innerHTML = list
    .filter((x) => !q || x.name.toLowerCase().includes(q) || x.description.toLowerCase().includes(q))
    .map((x) => `<button class="fx-item ${cur && cur.id === x.id ? "active" : ""}" data-fx="${esc(x.id)}" title="${esc(x.description)}">
      <span>${esc(x.name)}</span>${x.audio ? `<span class="badge" title="reagiert auf Musik oder Takt" aria-label="reagiert auf Musik">${icon("music")}</span>` : ""}</button>`)
    .join("") || `<p class="muted small">Keine Treffer</p>`;
}

function confirmDiscard() {
  return !isDirty() || confirm("Ungespeicherte Änderungen verwerfen?");
}

async function openEffect(id, force = false) {
  if (!force && !confirmDiscard()) return;
  try {
    const r = await api("GET", `/api/effects/${encodeURIComponent(id)}`);
    setCurrent(r.id, r.effect, false);
  } catch (e) { toast(e.message, true); }
}

function setCurrent(id, effect, dirty) {
  cur = { id, effect };
  savedJson = dirty ? "" : JSON.stringify(effect);
  renderList();
  renderEditor();
  changed(false);
}

// ---------- Ändern ----------

const pushDraft = debounce(async () => {
  if (!cur || !active) return;
  try {
    const r = await api("POST", "/api/draft", { target, effect: cur.effect });
    showWarnings(r.warnings);
  } catch (e) { showWarnings([e.message]); }
}, 80);

const pushLive = debounce(async () => {
  if (!cur) return;
  try { await api("POST", "/api/live", { target, effect: cur.effect }); }
  catch (e) { toast(e.message, true); }
}, 120);

function changed(send = true) {
  $("#fxTitle").textContent = (cur.effect.name || "Effekt") + (isDirty() ? " •" : "");
  $("#fxSave").disabled = !isDirty();
  $("#fxRevert").disabled = !cur.id || !isDirty();
  $("#fxDelete").disabled = !cur.id;
  if (send) {
    pushDraft();
    if (liveEdit) pushLive();
  } else {
    pushDraft();
  }
}

function showWarnings(w) {
  $("#fxWarnings").innerHTML = w && w.length ? w.map((x) => `<div>${icon("triangle-alert")}<span>${esc(x)}</span></div>`).join("") : "";
}

async function save(asNew) {
  try {
    const r = cur.id && !asNew
      ? await api("PUT", `/api/effects/${encodeURIComponent(cur.id)}`, { effect: cur.effect })
      : await api("POST", "/api/effects", { effect: cur.effect });
    setCurrent(r.id, r.effect, false);
    await refreshList();
    toast(`„${r.effect.name}" gespeichert`);
  } catch (e) { toast(e.message, true); }
}

async function remove() {
  if (!cur.id || !confirm(`Effekt „${cur.effect.name}" löschen?`)) return;
  try {
    await api("DELETE", `/api/effects/${encodeURIComponent(cur.id)}`);
    savedJson = JSON.stringify(cur.effect);
    await refreshList();
    if (list[0]) await openEffect(list[0].id, true);
    toast("Gelöscht");
  } catch (e) { toast(e.message, true); }
}

async function goLive() {
  try {
    if (cur.id && !isDirty()) action("effect.assign", { target, effect: cur.id });
    else { await api("POST", "/api/live", { target, effect: cur.effect }); toast("Ungespeicherter Stand ist live"); }
  } catch (e) { toast(e.message, true); }
}

// ---------- Editor ----------

function genFields(gen) { return catalog.generators[gen].fields; }

function layerFromDefaults(gen, extra = {}) {
  const d = structuredClone(catalog.generators[gen].defaults);
  return { ...d, ...extra };
}

function numericParams(layer) {
  const out = [["opacity", catalog.layer.opacity.title]];
  for (const [k, spec] of Object.entries(genFields(layer.generator))) {
    if (spec.type === "number" || spec.type === "integer") out.push([k, spec.title]);
  }
  return out;
}

function renderEditor() {
  const e = cur.effect;
  const head = $("#fxEffectFields");
  head.innerHTML = "";
  const F = catalog.effect;
  head.append(
    fieldControl("name", F.name, e.name, (v) => { e.name = v; changed(); }),
    fieldControl("brightness", F.brightness, e.brightness, (v) => { e.brightness = v; changed(); }),
    fieldControl("speed", F.speed, e.speed, (v) => { e.speed = v; changed(); }),
  );
  const desc = fieldControl("description", F.description, e.description, (v) => { e.description = v; changed(); });
  desc.classList.add("full");
  head.append(desc);
  $("#fxEffectMods").replaceChildren(modsBlock(e, [["brightness", "Helligkeit"], ["speed", "Tempo-Faktor"]], "Modulation des ganzen Effekts"));

  const box = $("#fxLayers");
  box.innerHTML = "";
  e.layers.forEach((layer, i) => box.append(layerCard(layer, i)));
  if (!e.layers.length) box.innerHTML = `<p class="muted">Keine Ebenen: der Effekt ist schwarz.</p>`;
}

function layerCard(layer, i) {
  const e = cur.effect;
  const card = document.createElement("div");
  card.className = "layer";
  const gens = Object.entries(catalog.generators)
    .map(([k, g]) => `<option value="${k}" ${k === layer.generator ? "selected" : ""}>${esc(g.label)}</option>`).join("");
  card.innerHTML = `
    <div class="layer-head">
      <span class="layer-num">Ebene ${i + 1}${i === 0 ? " (unten)" : i === e.layers.length - 1 ? " (oben)" : ""}</span>
      <select data-gen title="${esc(catalog.generators[layer.generator].description)}">${gens}</select>
      <label class="check"><input type="checkbox" data-en ${layer.enabled ? "checked" : ""}> aktiv</label>
      <span class="spacer"></span>
      <button class="btn small icon" data-up ${i === 0 ? "disabled" : ""} title="nach unten im Stapel" aria-label="Ebene nach unten">${icon("chevron-down")}</button>
      <button class="btn small icon" data-down ${i === e.layers.length - 1 ? "disabled" : ""} title="nach oben im Stapel" aria-label="Ebene nach oben">${icon("chevron-up")}</button>
      <button class="btn small icon" data-dup title="Ebene duplizieren" aria-label="Ebene duplizieren">${icon("copy")}</button>
      <button class="btn small icon danger" data-del title="Ebene entfernen" aria-label="Ebene entfernen">${icon("trash-2")}</button>
    </div>
    <p class="muted small">${esc(catalog.generators[layer.generator].description)}</p>
    <div class="fields" data-common></div>
    <div class="fields" data-params></div>`;
  const common = $("[data-common]", card);
  for (const k of ["blend", "opacity", "direction", "sync"]) {
    common.append(fieldControl(k, catalog.layer[k], layer[k], (v) => { layer[k] = v; changed(); }));
  }
  const params = $("[data-params]", card);
  for (const [k, spec] of Object.entries(genFields(layer.generator))) {
    params.append(fieldControl(k, spec, layer[k], (v) => { layer[k] = v; changed(); }));
  }
  card.append(modsBlock(layer, numericParams(layer), "Modulation dieser Ebene"));

  $("[data-gen]", card).addEventListener("change", (ev) => {
    const keep = { enabled: layer.enabled, blend: layer.blend, opacity: layer.opacity,
      direction: layer.direction, sync: layer.sync };
    const fresh = layerFromDefaults(ev.target.value, keep);
    const allowed = new Set(numericParams(fresh).map(([k]) => k));
    fresh.mods = (layer.mods || []).filter((m) => allowed.has(m.param));
    e.layers[i] = fresh;
    renderEditor(); changed();
  });
  $("[data-en]", card).addEventListener("change", (ev) => { layer.enabled = ev.target.checked; changed(); });
  const move = (d) => { const j = i + d; [e.layers[i], e.layers[j]] = [e.layers[j], e.layers[i]]; renderEditor(); changed(); };
  $("[data-up]", card).addEventListener("click", () => move(-1));
  $("[data-down]", card).addEventListener("click", () => move(1));
  $("[data-dup]", card).addEventListener("click", () => {
    if (e.layers.length >= 8) return toast("Höchstens 8 Ebenen", true);
    e.layers.splice(i + 1, 0, structuredClone(layer)); renderEditor(); changed();
  });
  $("[data-del]", card).addEventListener("click", () => { e.layers.splice(i, 1); renderEditor(); changed(); });
  return card;
}

function modsBlock(holder, params, title) {
  holder.mods = holder.mods || [];
  const box = document.createElement("div");
  box.className = "mods";
  const render = () => {
    box.innerHTML = `<div class="mods-head"><span class="small muted">${esc(title)}</span>
      <button class="btn small" data-add ${holder.mods.length >= 8 ? "disabled" : ""}>${icon("plus")}Modulation</button></div>`;
    holder.mods.forEach((m, j) => {
      const row = document.createElement("div");
      row.className = "mod-row";
      const M = catalog.mod;
      const paramSpec = { title: "Parameter", enum: params.map(([k]) => k), labels: Object.fromEntries(params) };
      row.append(
        fieldControl("param", paramSpec, m.param, (v) => { m.param = v; changed(); }),
        fieldControl("source", M.source, m.source, (v) => { m.source = v; render(); changed(); }),
        fieldControl("amount", M.amount, m.amount, (v) => { m.amount = v; changed(); }),
        fieldControl("attack", M.attack, m.attack, (v) => { m.attack = v; changed(); }),
        fieldControl("release", M.release, m.release, (v) => { m.release = v; changed(); }),
      );
      if (m.source === "lfo" || m.source === "random") {
        row.append(fieldControl("sync", M.sync, m.sync, (v) => { m.sync = v; render(); changed(); }));
        if (m.sync === "free") row.append(fieldControl("rate", M.rate, m.rate, (v) => { m.rate = v; changed(); }));
        if (m.source === "lfo") row.append(fieldControl("shape", M.shape, m.shape, (v) => { m.shape = v; changed(); }));
      }
      const del = document.createElement("button");
      del.className = "btn small icon danger";
      del.innerHTML = icon("x");
      del.title = "Modulation entfernen";
      del.setAttribute("aria-label", "Modulation entfernen");
      del.addEventListener("click", () => { holder.mods.splice(j, 1); render(); changed(); });
      row.append(del);
      box.append(row);
    });
    $("[data-add]", box).addEventListener("click", () => {
      holder.mods.push({ ...structuredClone(catalog.mod_default), param: params[0][0] });
      render(); changed();
    });
  };
  render();
  return box;
}

// ---------- KI per Copy & Paste ----------

async function copyPrompt() {
  try {
    const r = await api("POST", "/api/effects/prompt", {
      wish: $("#fxWish").value, effect: $("#fxSendCurrent").checked ? cur.effect : null,
    });
    const ta = $("#fxPrompt");
    ta.value = r.text;
    $("#fxPromptBox").open = true;
    let ok = false;
    if (navigator.clipboard && window.isSecureContext) {
      try { await navigator.clipboard.writeText(r.text); ok = true; } catch { ok = false; }
    }
    if (!ok) {  // Fallback für http im lokalen Netz (z. B. Tablet)
      ta.select();
      ok = document.execCommand && document.execCommand("copy");
    }
    toast(ok ? "Prompt kopiert. In einen KI-Chat einfügen, Antwort unten einfügen." : "Bitte den Prompt unten markieren und kopieren.");
  } catch (e) { toast(e.message, true); }
}

async function importText(text) {
  if (!text.trim()) return toast("Erst die KI-Antwort einfügen", true);
  try {
    const r = await api("POST", "/api/effects/import", { text });
    cur.effect = r.effect;
    renderEditor();
    changed();
    showWarnings(r.warnings);
    toast(r.warnings.length ? `Übernommen, ${r.warnings.length} Korrekturen (siehe Hinweise)` : "Übernommen, siehe Vorschau");
  } catch (e) { toast(e.message, true); }
}
