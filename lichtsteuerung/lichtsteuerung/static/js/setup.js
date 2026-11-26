// Geräte einrichten (nur auf Knopfdruck, mit Vorschau) und Farbabgleich.

import { $, $$, api, esc, icon, on, openForm, store, toast } from "./core.js";
import { onDeviceSetup } from "./devices.js";

const fmt = (v) => (v === null || v === undefined ? "–" : typeof v === "boolean" ? (v ? "an" : "aus") : String(v));

export function initSetup() {
  onDeviceSetup(showPlan);
  $("#setupAll").addEventListener("click", setupAll);
  $("#measureLatency").addEventListener("click", measureLatency);
  on("state", renderCalibration);
  on("live", (l) => {
    const cal = l && l.calibration;
    $("#calStart").textContent = cal ? "Farbabgleich beenden" : "Farbabgleich starten";
    $("#calStart").classList.toggle("danger", !!cal);
    $("#calBody").hidden = !cal;
  });
  $("#calStart").addEventListener("click", async () => {
    const running = !$("#calBody").hidden;
    try {
      if (running) await api("DELETE", "/api/calibration");
      else await api("POST", "/api/calibration", calValues());
    } catch (e) { toast(e.message, true); }
  });
  $("#calColor").addEventListener("input", () => api("POST", "/api/calibration", calValues()).catch(() => {}));
  $("#calBright").addEventListener("change", () => api("POST", "/api/calibration", calValues()).catch(() => {}));
  $$("[data-calcolor]").forEach((b) => b.addEventListener("click", () => {
    $("#calColor").value = b.dataset.calcolor;
    api("POST", "/api/calibration", calValues()).catch((e) => toast(e.message, true));
  }));
}

function calValues() {
  return { color: $("#calColor").value, brightness: parseFloat($("#calBright").value) };
}

// ---------- Einrichtung ----------

async function showPlan(devId) {
  let plan;
  try { plan = await api("GET", `/api/devices/${encodeURIComponent(devId)}/setup`); }
  catch (e) { toast(e.message, true); return; }
  const fields = [{ type: "info", value: `WLED ${plan.wled_version || "?"}. Angehakte Punkte werden geschrieben, danach wird erneut geprüft.` }];
  for (const i of plan.items) {
    const label = `${i.label}: ${fmt(i.current)} → ${fmt(i.target)}`;
    if (i.status === "ok") fields.push({ type: "info", tone: "ok", value: `${i.label} (passt)` });
    else if (i.status === "missing") fields.push({ type: "info", tone: "warn", value: `${i.label}: nicht in der Konfiguration gefunden. ${i.hint}` });
    else fields.push({ name: `k:${i.key}`, label: label + (i.reboot ? " · Gerät startet danach kurz neu" : "") + (i.hint ? ` · ${i.hint}` : ""), type: "checkbox", value: !i.hint });
  }
  for (const w of plan.warnings) fields.push({ type: "info", tone: "warn", value: w });
  fields.push({ type: "info", value: `Ausfall-Grundlicht zieht ca. ${(plan.fallback_ma / 1000).toFixed(2)} A. Farbe und Helligkeit unter Einstellungen → Einrichtung.` });
  fields.push({ name: "reboot", label: "Danach auf jeden Fall neu starten", type: "checkbox", value: false });
  const changes = plan.items.filter((i) => i.status === "change").length;
  openForm(`${devId} einrichten`, fields, async (v) => {
    const keys = Object.entries(v).filter(([k, on_]) => k.startsWith("k:") && on_).map(([k]) => k.slice(2));
    if (!keys.length && !v.reboot) return;
    if (keys.length) {
      // reboot: null = das Programm entscheidet (nur wenn eine Einstellung erst nach dem Neustart wirkt)
      const r = await api("POST", `/api/devices/${encodeURIComponent(devId)}/setup`, { keys, reboot: v.reboot ? true : null });
      if (r.errors.length) throw new Error(r.errors.join(" · "));
      toast(`${devId}: ${r.applied.length} Einstellung(en) geschrieben${r.rebooted ? ", startet neu" : ""}`);
    } else if (v.reboot) {
      await api("POST", `/api/devices/${encodeURIComponent(devId)}/reboot`, {});
      toast(`${devId} startet neu`);
    }
  }, { okLabel: changes ? "Anwenden" : "Schließen" });
}

async function setupAll() {
  const devs = store.state.devices.filter((d) => d.type !== null && d.enabled && !d.controller);
  if (!devs.length) return toast("Keine eigenen Geräte (mit Typ) vorhanden", true);
  const plans = [];
  for (const d of devs) {
    try { plans.push(await api("GET", `/api/devices/${encodeURIComponent(d.id)}/setup`)); }
    catch (e) { plans.push({ device: d.id, error: e.message, items: [] }); }
  }
  const fields = plans.map((p) => {
    if (p.error) return { type: "info", value: `${p.device}: nicht erreichbar (${p.error})` };
    const ch = p.items.filter((i) => i.status === "change" && !i.hint);
    return ch.length
      ? { name: `d:${p.device}`, type: "checkbox", value: true, label: `${p.device}: ${ch.map((i) => i.label.split(" (")[0]).join(", ")}` }
      : { type: "info", value: `${p.device}: alles passt` };
  });
  fields.unshift({ type: "info", value: "Nur Geräte mit Typ (eigene Geräte). Punkte mit Warnhinweis (z. B. fremdes Preset überschreiben) bitte einzeln über „Einrichten“." });
  openForm("Alle eigenen Geräte einrichten", fields, async (v) => {
    let ok = 0, restarted = 0;
    const errs = [];
    for (const p of plans) {
      if (!v[`d:${p.device}`]) continue;
      const keys = p.items.filter((i) => i.status === "change" && !i.hint).map((i) => i.key);
      try {
        const r = await api("POST", `/api/devices/${encodeURIComponent(p.device)}/setup`, { keys });
        if (r.errors.length) errs.push(`${p.device}: ${r.errors.join(", ")}`); else ok++;
        if (r.rebooted) restarted++;
      } catch (e) { errs.push(`${p.device}: ${e.message}`); }
    }
    if (errs.length) throw new Error(errs.join(" · "));
    toast(`${ok} Geräte eingerichtet${restarted ? `, ${restarted} starten neu` : ""}`);
  }, { okLabel: "Anwenden" });
}

// ---------- Latenz ----------

const RATING = { gut: ["ok", "gut"], mittel: ["warn", "mittel"], schlecht: ["bad", "schlecht"], offline: ["bad", "keine Antwort"] };
const ms = (v) => `${String(v).replace(".", ",")} ms`;

async function measureLatency() {
  const btn = $("#measureLatency");
  btn.disabled = true;
  const label = btn.innerHTML;
  btn.textContent = "Messe …";
  let r;
  try { r = await api("POST", "/api/latency", {}); }
  catch (e) { toast(e.message, true); return; }
  finally { btn.disabled = false; btn.innerHTML = label; }
  const ids = Object.keys(r.devices);
  if (!ids.length) return toast("Keine aktiven Geräte", true);
  const fields = [{ type: "info", value: "Zeit vom Rechner bis zum Gerät (halbe Hin- und Rückfahrt, 20 Messungen). Unregelmäßigkeit lässt sich nicht ausgleichen, gleichmäßige Zeit schon: über den Licht-Vorlauf." }];
  for (const id of ids) {
    const d = r.devices[id];
    const sig = d.wifi_signal !== null && d.wifi_signal !== undefined ? ` · WLAN ${d.wifi_signal} %` : "";
    const vals = d.ok ? `${ms(d.median_ms)}, Ausreißer bis ${ms(d.p90_ms)}${d.lost ? ` · ${d.lost}/${d.count} verloren` : ""}` : "";
    const [tone, word] = RATING[d.rating] || [null, d.rating];
    fields.push({ type: "info", tone, value: `${word} · ${id}: ${vals}${sig}${d.hint ? " · " + d.hint : ""}` });
  }
  fields.push({ type: "info", value: "Hilft immer: Rechner per Kabel an den Router (sonst zwei Funkstrecken), eigenes 2,4-GHz-WLAN nur fürs Licht mit festem Kanal, WLAN-Schlafmodus der Geräte aus (über „Einrichten“)." });
  if (r.suggest_ms !== null) {
    fields.push({ name: "apply", type: "checkbox", value: r.suggest_ms !== r.current_ms,
      label: `Licht-Vorlauf auf ${r.suggest_ms} ms setzen (bisher ${r.current_ms} ms). Startwert, Feinabstimmung siehe Audio-Tab.` });
  }
  openForm("Latenz der Geräte", fields, async (v) => {
    if (!v.apply) return;
    await api("PUT", "/api/settings", { audio: { latency_comp_ms: r.suggest_ms } });
    toast(`Licht-Vorlauf: ${r.suggest_ms} ms`);
  }, { okLabel: r.suggest_ms !== null ? "Übernehmen" : "Schließen" });
}

// ---------- Farbabgleich ----------

function renderCalibration() {
  const box = $("#calDevices");
  // Segmente erben den Farbabgleich ihres Geräts (gleiche LEDs)
  box.innerHTML = store.state.devices.filter((d) => !d.controller).map((d) => {
    const g = d.color_gain || d.gain;
    return `<div class="cal-row" data-cal="${esc(d.id)}">
      <span class="cal-name">${esc(d.id)}${d.color_gain ? "" : ' <span class="muted small">(Standard)</span>'}</span>
      ${["R", "G", "B"].map((c, i) => `<label class="cal-ch c-${c}">${c}<input type="range" min="0" max="1" step="0.01" value="${g[i]}" data-ch="${i}"><span class="readout">${Math.round(g[i] * 100)}</span></label>`).join("")}
      <button class="btn small icon" data-reset title="Auf Standard des Typs zurück" aria-label="Farbabgleich ${esc(d.id)} zurücksetzen">${icon("undo-2")}</button>
    </div>`;
  }).join("");
  box.querySelectorAll("[data-cal]").forEach((row) => {
    const id = row.dataset.cal;
    const inputs = row.querySelectorAll("input[type=range]");
    const send = () => {
      const gain = [...inputs].map((x) => parseFloat(x.value));
      api("PUT", `/api/devices/${encodeURIComponent(id)}`, { color_gain: gain }).catch((e) => toast(e.message, true));
    };
    inputs.forEach((x) => {
      x.addEventListener("input", () => { x.nextElementSibling.textContent = Math.round(x.value * 100); });
      x.addEventListener("change", send);
    });
    row.querySelector("[data-reset]").addEventListener("click", () =>
      api("PUT", `/api/devices/${encodeURIComponent(id)}`, { color_gain: null }).catch((e) => toast(e.message, true)));
  });
}
