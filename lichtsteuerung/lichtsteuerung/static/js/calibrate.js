// Tab „Audio", Karte „Pegel einmessen": Datei durchrechnen, feste Pegelbereiche und Schwellen vorschlagen,
// vorher/nachher zeigen und übernehmen. Optional mit KI: Prompt kopieren, Antwort prüfen.

import { $, $$, api, esc, on, store, toast } from "./core.js";
import { copyText } from "./playlists.js";

let res = null;        // letztes Ergebnis: {file, keys, names, stats, proposal, current, preview, why?, notes?}
let punch = "normal";
let busy = false;

const SEC = [
  { key: "quiet_db", label: "Ruhige Stelle unter" },
  { key: "buildup_db", label: "Build-up über" },
  { key: "drop_db", label: "Drop über" },
];
const db = (v) => Number(v).toFixed(1).replace(/\.0$/, "");

async function loadFiles() {
  try {
    const files = await api("GET", "/api/audio/files");
    const keep = $("#calFile").value;
    $("#calFile").innerHTML = files.length
      ? files.map((f) => `<option value="${esc(f.name)}" ${f.name === keep ? "selected" : ""}>${esc(f.name)}</option>`).join("")
      : `<option value="">Noch keine Dateien: erst aufnehmen oder hochladen</option>`;
    $("#calGo").disabled = !files.length;
  } catch (e) { toast(e.message, true); }
}

const rangeOf = (bands, vr, k) => (k === "volume" ? vr : bands.find((b) => b.id === k));

// Balken: Anteil der Zeit bei 0 % (dunkel), dazwischen, bei 100 % (Akzent)
function usageBar(u) {
  if (!u) return "";
  const mid = Math.max(0, 100 - u.off - u.full);
  return `<span class="cal-bar" title="${u.off} % der Zeit aus, Ø ${u.avg} %, ${u.full} % voll">`
    + `<i class="off" style="width:${u.off}%"></i><i class="mid" style="width:${mid}%"></i><i class="full" style="width:${u.full}%"></i></span>`
    + `<span class="cal-num">${u.off} / ${u.avg} / ${u.full}</span>`;
}

const countText = (c) => (c ? `${c.breakdown} ruhig · ${c.buildup} Build-up · ${c.drop} Drop` : "–");

function render() {
  const v = $("#calView");
  if (!res) { v.innerHTML = ""; $("#calAi").hidden = true; return; }
  const { proposal: p, current: c, preview: pv, names } = res;
  const fixedNow = c.level_mode === "fixed";
  const rows = res.keys.map((k) => {
    const a = rangeOf(c.bands, c.volume_range, k), b = rangeOf(p.bands, p.volume_range, k);
    const changed = a.lo_db !== b.lo_db || a.hi_db !== b.hi_db;
    return `<tr><th>${esc(names[k] || k)}</th>
      <td class="mono">${db(a.lo_db)} … ${db(a.hi_db)}</td><td>${usageBar(pv.usage.before[k])}</td>
      <td class="mono ${changed ? "chg" : ""}">${db(b.lo_db)} … ${db(b.hi_db)}</td><td>${usageBar(pv.usage.after[k])}</td></tr>`;
  }).join("");
  const secRows = SEC.map((s) => `<tr class="cal-sec"><th>${s.label}</th><td class="mono" colspan="2">${db(c[s.key])} dB</td>
      <td class="mono ${c[s.key] !== p[s.key] ? "chg" : ""}" colspan="2">${db(p[s.key])} dB</td></tr>`).join("");
  const sc = pv.sections;
  v.innerHTML = `
    ${res.why ? `<p class="small"><b>KI:</b> ${esc(res.why)}</p>` : ""}
    ${(res.notes || []).map((n) => `<p class="small warn">${esc(n)}</p>`).join("")}
    <div class="cal-table-wrap"><table class="cal-table">
      <thead><tr><th></th><th colspan="2">Jetzt${fixedNow ? " (fest)" : " (Modus automatisch: Werte ruhen)"}</th><th colspan="2">${res.why ? "KI-Vorschlag" : "Vorschlag"} (fest)</th></tr>
        <tr class="muted small"><th>Band</th><th>0 % … 100 % dBFS</th><th>aus / Ø / voll in %</th><th>0 % … 100 % dBFS</th><th>aus / Ø / voll in %</th></tr></thead>
      <tbody>${rows}${secRows}</tbody></table></div>
    <p class="small">Erkannt im Song · automatisch: <b>${countText(sc.auto)}</b>${sc.before ? ` · jetzt fest: <b>${countText(sc.before)}</b> (${sc.agree_before} % gleich)` : ""}
      · mit Vorschlag: <b>${countText(sc.after)}</b> (${sc.agree_after} % der Zeit gleich wie automatisch)</p>
    <div class="row wrap">
      <button class="btn small primary" data-cal="apply">Übernehmen (Pegel fest)</button>
      ${res.why ? `<button class="btn small" data-cal="reset">Zurück zum Programm-Vorschlag</button>` : ""}
      <span class="muted small">Danach unter „Frequenzbänder“ mit „Speichern als …“ als Band-Profil sichern.</span>
    </div>`;
  $("#calAi").hidden = false;
}

async function run(body = {}, url = "calibrate") {
  const name = $("#calFile").value;
  if (!name || busy) return;
  busy = true;
  $("#calGo").disabled = true;
  if (!res || res.file !== name) {
    $("#calView").innerHTML = `<p class="muted small">Rechne ${esc(name)} durch … (etwa ein Zehntel der Songlänge, bei festem Pegel länger)</p>`;
  }
  try {
    res = await api("POST", `/api/audio/files/${encodeURIComponent(name)}/${url}`, { punch, ...body });
    render();
  } catch (e) {
    toast(e.message, true);
    if (!res) $("#calView").innerHTML = "";
  }
  busy = false;
  $("#calGo").disabled = false;
}

async function apply() {
  if (!res) return;
  try {
    await api("PUT", "/api/settings", { audio: res.proposal });
    toast("Pegel übernommen: Modus „Fest (dBFS)“");
    res.current = JSON.parse(JSON.stringify(res.proposal));
    const pv = res.preview;
    pv.usage.before = pv.usage.after;
    pv.sections.before = pv.sections.after;
    pv.sections.agree_before = pv.sections.agree_after;
    render();
  } catch (e) { toast(e.message, true); }
}

export function initCalibrate() {
  on("tab", (name) => { if (name === "audio") loadFiles(); });
  $("#calGo").addEventListener("click", () => run());
  $("#calPunch").addEventListener("click", (e) => {
    const b = e.target.closest("[data-punch]");
    if (!b) return;
    punch = b.dataset.punch;
    $$("#calPunch [data-punch]").forEach((x) => x.classList.toggle("active", x === b));
    if (res) run();
  });
  $("#calView").addEventListener("click", (e) => {
    const b = e.target.closest("[data-cal]");
    if (!b) return;
    if (b.dataset.cal === "apply") apply();
    if (b.dataset.cal === "reset") run();
  });
  $("#calPromptCopy").addEventListener("click", async () => {
    const name = $("#calFile").value;
    if (!name) return;
    try {
      const { text } = await api("POST", `/api/audio/files/${encodeURIComponent(name)}/calibrate/prompt`,
        { punch, wish: $("#calWish").value });
      const ta = $("#calPrompt");
      ta.hidden = false;
      const ok = await copyText(ta, text);
      toast(ok ? "Prompt kopiert" : "Bitte den Text markieren und kopieren", !ok);
    } catch (e) { toast(e.message, true); }
  });
  $("#calAnswerGo").addEventListener("click", () => {
    const text = $("#calAnswer").value.trim();
    if (!text) { toast("Erst die Antwort der KI einfügen", true); return; }
    run({ text }, "calibrate/answer");
  });
  // Bänder anderswo geändert: das alte Ergebnis passt nicht mehr
  on("state", () => {
    if (!res || busy || !store.state?.settings) return;
    const ids = store.state.settings.audio.bands.map((b) => b.id).join();
    if (ids !== res.keys.filter((k) => k !== "volume").join()) { res = null; render(); }
  });
}
