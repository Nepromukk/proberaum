// Tab „Einstellungen".

import { $, api, effectOptions, esc, on, store, toast } from "./core.js";

export function initSettings() {
  on("state", render);
  $("#settingsForm").addEventListener("submit", submit);
  initPin();
}

// ---------- Zugang (PIN) ----------

async function pinStatus() {
  try {
    const r = await api("GET", "/api/pin");
    $("#pinState").textContent = r.set ? "PIN aktiv" : "ohne PIN";
    $("#pinState").className = "badge " + (r.set ? "ok" : "");
    $("#pinClear").disabled = !r.set;
    $("#pinLogout").hidden = !r.set || r.local;
  } catch (e) { $("#pinError").textContent = e.message; }
}

function initPin() {
  on("tab", (name) => { if (name === "einstellungen") pinStatus(); });
  $("#pinForm").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    $("#pinError").textContent = "";
    try {
      await api("PUT", "/api/pin", { pin: $("#pinNew").value });
      $("#pinNew").value = "";
      toast("PIN gesetzt. Andere Geräte fragen beim nächsten Öffnen des Editors danach.");
      pinStatus();
    } catch (e) { $("#pinError").textContent = e.message; }
  });
  $("#pinClear").addEventListener("click", async () => {
    if (!confirm("PIN entfernen? Dann kann jeder im WLAN den Editor öffnen.")) return;
    try { await api("PUT", "/api/pin", { pin: null }); toast("PIN entfernt"); pinStatus(); }
    catch (e) { $("#pinError").textContent = e.message; }
  });
  $("#pinLogout").addEventListener("click", async () => {
    await api("POST", "/api/pin/logout", {}).catch(() => {});
    location.reload();
  });
}

function render() {
  const s = store.state.settings;
  $("#settingsForm").innerHTML = `
    <h3 class="full">Ausgabe</h3>
    <label>Bildrate Ausgabe (Bilder/s)<input type="number" name="fps" min="10" max="60" value="${s.fps}"><span class="hint">Mehr als 60 zeigt WLED nicht an</span></label>
    <label>Bildrate Vorschau (Bilder/s)<input type="number" name="preview_fps" min="1" max="60" value="${s.preview_fps}"></label>
    <label>Gamma<input type="number" name="gamma" min="1" max="3" step="0.1" value="${s.color.gamma}">
      <span class="hint">1 = aus. 2,2 = Helligkeitsstufen wirken gleichmäßig, dunkle Töne bleiben sauber</span></label>
    <label>Statusabfrage alle (s)<input type="number" name="status_interval_s" min="2" step="1" value="${s.status_interval_s}"></label>

    <h3 class="full">Live-Ansicht</h3>
    <label>Effekt für den Strobo-Knopf<select name="strobe_effect">${effectOptions(store.state.effects, store.state.effect_folders, s.live.strobe_effect)}</select>
      <span class="hint">Läuft, solange „Strobo“ gedrückt ist, über allem</span></label>

    <h3 class="full">Raum</h3>
    <label>Breite x (m)<input type="number" name="room_w" min="0.5" step="0.1" value="${s.room.width_m}"></label>
    <label>Tiefe y (m)<input type="number" name="room_d" min="0.5" step="0.1" value="${s.room.depth_m}"></label>
    <label>Höhe z (m)<input type="number" name="room_h" min="0.5" step="0.1" value="${s.room.height_m}"></label>
    <p class="muted small full">Wandnamen, so wie sie in der Draufsicht liegen. Geräte an einer Wand bleiben dort, wenn sich die Raummaße ändern.</p>
    ${["oben", "rechts", "unten", "links"].map((pos, i) =>
      `<label>Wand ${pos}<input type="text" name="wall_${i}" maxlength="40" value="${esc(s.room.wall_names[i])}"></label>`).join("")}

    <h3 class="full">Strom</h3>
    <label>Strom pro Kanal bei 255 (mA)<input type="number" name="ma_per_channel" step="0.5" value="${s.power.ma_per_channel}"></label>
    <label>Ruhestrom pro LED (mA)<input type="number" name="idle_ma_per_led" step="0.1" value="${s.power.idle_ma_per_led}"></label>
    <label>Standard-Grenze pro Gerät (A)<input type="number" name="default_current_limit_a" step="0.1" value="${s.power.default_current_limit_a}"></label>
    <label>Neue Netzteile: nutzbar (%)<input type="number" name="psu_budget_pct" min="1" max="100" value="${Math.round(s.power.psu_budget_factor * 100)}"></label>
    <label>Warnung ab Anteil begrenzter Bilder (%)<input type="number" name="warn_pct" min="0" max="100" value="${Math.round(s.power.warn_ratio * 100)}"></label>

    <h3 class="full">Geräte</h3>
    <label class="check"><input type="checkbox" name="naming_enabled" ${s.naming.enabled ? "checked" : ""}> Namensschema für eigene Geräte nutzen</label>
    <label>Präfix Namensschema<input name="naming_prefix" value="${esc(s.naming.prefix)}"><span class="hint">Hostname &lt;Präfix&gt;-&lt;Ziffer&gt;&lt;Nr&gt;, z. B. adegan-101</span></label>
    <label class="full">Gerätetypen (JSON)
      <textarea name="device_types" rows="8" spellcheck="false" class="mono">${esc(JSON.stringify(s.device_types, null, 2))}</textarea>
      <span class="hint">Schlüssel = interne Typ-ID. Felder: name, digit (Ziffer im Namensschema, optional), shape (line/point/matrix/cylinder), default_pixels, current_limit_a, max_brightness (0–1), length_m</span>
    </label>

    <h3 class="full">Einrichtung der Geräte (Ausfall-Grundlicht)</h3>
    <label>Realtime-Timeout (s)<input type="number" name="rt_timeout" min="0.5" max="60" step="0.5" value="${s.setup.realtime_timeout_s}"><span class="hint">So lange hält WLED ohne Daten das letzte Bild (Neustart, Update), erst danach kommt das Grundlicht. Empfohlen 10 s</span></label>
    <label>Farbe<input type="color" name="fb_color" value="${esc(s.setup.fallback_color)}"></label>
    <label>Helligkeit (%)<input type="number" name="fb_bri" min="1" max="100" value="${Math.round(s.setup.fallback_brightness * 100)}"><span class="hint">Niedrig halten: dabei begrenzt nur WLED selbst</span></label>
    <label>Effekt<select name="fb_fx"><option value="solid" ${s.setup.fallback_effect === "solid" ? "selected" : ""}>Einfarbig</option><option value="breathe" ${s.setup.fallback_effect === "breathe" ? "selected" : ""}>Atmen</option><option value="off" ${s.setup.fallback_effect === "off" ? "selected" : ""}>Dunkel (kein Grundlicht)</option></select></label>
    <label>Preset-Platz<input type="number" name="fb_preset" min="1" max="250" value="${s.setup.fallback_preset}"></label>

    <h3 class="full">Daten</h3>
    <label class="check" title="Gespeichert wird sofort in die Dateien. Ein Git-Commit entsteht beim Beenden (Knopf oben rechts) und beim Start, falls vom letzten Mal etwas liegen geblieben ist"><input type="checkbox" name="auto_commit" ${s.git.auto_commit ? "checked" : ""}> Beim Beenden Daten in Git sichern</label>
    <label class="check" title="Braucht einmal eine GitHub-Anmeldung auf diesem Rechner. Klappt es nicht (kein Internet), wird es beim nächsten Beenden nachgeholt"><input type="checkbox" name="git_push" ${s.git.push ? "checked" : ""}> … und zu GitHub hochladen</label>
    <p class="full muted small">Diese zwei Schalter gelten nur für diesen Rechner (Datei local-settings.json im Datenordner, nicht in Git). Ebenso Soundkarte, Verstärkung und Licht-Vorlauf im Audio-Tab.</p>
    <div class="full row end"><button class="btn primary" type="submit">Einstellungen speichern</button></div>`;
  $("#dataInfo").textContent = `Datenordner: ${store.state.data_dir} · Git: ${store.state.git ? "aktiv" : "nicht verfügbar"}`;
}

async function submit(ev) {
  ev.preventDefault();
  const f = new FormData(ev.target);
  let types;
  try { types = JSON.parse(f.get("device_types")); }
  catch { toast("Gerätetypen: kein gültiges JSON", true); return; }
  const num = (k) => parseFloat(f.get(k));
  const body = {
    fps: parseInt(f.get("fps"), 10),
    preview_fps: parseInt(f.get("preview_fps"), 10),
    status_interval_s: num("status_interval_s"),
    color: { gamma: num("gamma") },
    room: { width_m: num("room_w"), depth_m: num("room_d"), height_m: num("room_h"),
      wall_names: [0, 1, 2, 3].map((i) => f.get(`wall_${i}`)) },
    naming: { enabled: f.get("naming_enabled") === "on", prefix: f.get("naming_prefix").trim() },
    device_types: types,
    power: {
      ma_per_channel: num("ma_per_channel"),
      idle_ma_per_led: num("idle_ma_per_led"),
      default_current_limit_a: num("default_current_limit_a"),
      psu_budget_factor: num("psu_budget_pct") / 100,
      warn_ratio: num("warn_pct") / 100,
    },
    git: { auto_commit: f.get("auto_commit") === "on", push: f.get("git_push") === "on" },
    live: { strobe_effect: f.get("strobe_effect") },
    setup: {
      realtime_timeout_s: num("rt_timeout"), fallback_color: f.get("fb_color"),
      fallback_brightness: num("fb_bri") / 100, fallback_effect: f.get("fb_fx"), fallback_preset: parseInt(f.get("fb_preset"), 10),
    },
  };
  try { await api("PUT", "/api/settings", body); toast("Einstellungen gespeichert"); }
  catch (e) { toast(e.message, true); }
}
