// Werkzeuge der Effekt-Vorschau (Paket 2 des grafischen Editors):
// - Ebenen-Streifen „allein / bis hier“ im Stapel und Mischmodus-Knöpfe mit Vorschau im Inspektor,
// - Pixel-Ansicht je Gerät mit Lupe (Farbwert und Anteil jeder Ebene) und Zeitspur der letzten 2 s,
// - Einfrieren, Bild vor/zurück und Zeitlupe (nur die Anzeige, nie die Lampen),
// - Signal-Leiste: alle Modulations-Quellen live, Quelle anklicken und dann einen Regler = verbunden.
// Die Ebenen eines Geräts schickt der Server mit den Werten des Entwurfs („dinfo“ → dl), gemischt wird hier
// mit static/js/mix.js genau wie in effects/render.py.

import { $, $$, clamp, esc, icon, store } from "./core.js";
import { addDrawer, clock, feed, isLive, latest, sampleAt, setDevice, setPlayback, sourceKind, stepFrame, tok, viewNow } from "./fxgraph.js";
import { alone, decodeLayers, mixUpTo, toScreen } from "./mix.js";

// ---------- Ebenen des Geräts gerade jetzt ----------

/** Entschlüsselte Ebenen des gezeigten Moments (null ohne 3D-Vorschau oder ohne Gerät im Ziel). */
export function layersNow() {
  const s = latest();
  if (!s || !s.dl || !isLive()) return null;
  if (!s._D) s._D = decodeLayers(s.dl);
  return s._D;
}

/** Linearen Streifen (n·3) in eine Zeichenfläche n × 1 schreiben (CSS streckt ihn, Pixel bleiben scharf). */
function putStrip(cv, lin, n) {
  if (cv.width !== n) cv.width = n;
  if (cv.height !== 1) cv.height = 1;
  const c = cv.getContext("2d");
  const img = c.createImageData(n, 1);
  for (let i = 0; i < n; i++) {
    img.data[i * 4] = toScreen(lin[i * 3]);
    img.data[i * 4 + 1] = toScreen(lin[i * 3 + 1]);
    img.data[i * 4 + 2] = toScreen(lin[i * 3 + 2]);
    img.data[i * 4 + 3] = 255;
  }
  c.putImageData(img, 0, 0);
}

const css = (lin, i) => `rgb(${toScreen(lin[i * 3])},${toScreen(lin[i * 3 + 1])},${toScreen(lin[i * 3 + 2])})`;

// ---------- Stapel: Streifen „allein“ und „bis hier“ ----------

/** Zeichnet die Streifen im Stapel (box = #fxStack). count() = Zahl der Ebenen im Editor. Liefert true, wenn
 *  Gerätedaten da waren (sonst bleibt die einfache Mini-Vorschau vom Server stehen). */
export function stackStrips(box, count, onDevice) {
  addDrawer(box, () => {
    const D = layersNow();
    const ok = !!D && D.L.length === count();
    box.classList.toggle("has-mix", ok);
    if (!ok) return;
    for (const cv of $$("canvas[data-lstrip]", box)) {
      const k = Number(cv.dataset.lstrip);
      putStrip(cv, alone(D, k), D.n);
      cv.parentElement.classList.add("live");
    }
    for (const cv of $$("canvas[data-lmix]", box)) putStrip(cv, mixUpTo(D, Number(cv.dataset.lmix)), D.n);
    if (onDevice) onDevice(D.dev);
  });
}

// ---------- Inspektor: Mischmodus mit Vorschau ----------

const BLEND_HELP = {
  normal: "Deckt ab, was darunter liegt (dunkle und durchsichtige Stellen lassen durch)",
  add: "Addiert das Licht: wird heller, nie dunkler",
  multiply: "Färbt ein und dunkelt ab: Licht bleibt nur, wo diese Ebene hell ist",
  mask: "Maske: von den Ebenen darunter bleibt nur, wo diese Ebene leuchtet",
};

/** Knöpfe je Mischmodus, jeder mit dem Ergebnis „bis hier“, wenn die Ebene so mischen würde. */
export function blendControl(layer, li, spec, onPick) {
  const box = document.createElement("div");
  box.className = "field blend-field full";
  box.setAttribute("role", "group");
  box.setAttribute("aria-label", spec.title || "Mischmodus");
  const labels = spec.labels || {};
  box.innerHTML = `<span class="field-title">${esc(spec.title || "Mischmodus")}</span>
    <div class="blend-opts">${(spec.enum || []).map((b) => `
      <button type="button" class="blend-opt ${b === layer.blend ? "on" : ""}" data-blend="${esc(b)}" aria-pressed="${b === layer.blend}"
        title="${esc(BLEND_HELP[b] || "")}"><span>${esc(labels[b] || b)}</span><canvas class="blend-prev" width="48" height="1" aria-hidden="true"></canvas></button>`).join("")}
    </div>
    <span class="blend-note small muted">Streifen: so sähe das Ergebnis bis zu dieser Ebene aus</span>`;
  box.addEventListener("click", (e) => {
    const b = e.target.closest("[data-blend]");
    if (!b || b.dataset.blend === layer.blend) return;
    for (const x of $$("[data-blend]", box)) {
      const on = x === b;
      x.classList.toggle("on", on);
      x.setAttribute("aria-pressed", String(on));
    }
    onPick(b.dataset.blend);
  });
  addDrawer(box, () => {
    const D = layersNow(), k = li();
    const ok = !!D && k >= 0 && k < D.L.length;
    box.classList.toggle("has-prev", ok);
    if (!ok) return;
    for (const cv of $$(".blend-opt canvas", box)) {
      const mode = cv.parentElement.dataset.blend;
      putStrip(cv, mixUpTo(D, k, { b: mode, e: true }), D.n);
    }
  });
  return box;
}

// ---------- Wiedergabe: Einfrieren, Bild vor/zurück, Zeitlupe ----------

const fmtS = (ms) => (ms / 1000).toFixed(2).replace(".", ",");

/** Leiste unter der Vorschau. redraw() zeichnet die Raumansicht neu (sie zeigt framesNow()). */
export function playerBar(redraw) {
  const box = document.createElement("div");
  box.className = "fx-play";
  box.setAttribute("role", "group");
  box.setAttribute("aria-label", "Vorschau anhalten und langsam abspielen");
  box.innerHTML = `
    <button type="button" class="btn small" data-play="freeze" aria-pressed="false"
      title="Hält nur die Vorschau an (Raum, Pixel, Streifen, Grafiken). Die Lampen laufen weiter.">${icon("snowflake")}<span>Einfrieren</span></button>
    <button type="button" class="btn small icon" data-play="back" disabled title="Ein Bild zurück (Pfeil links)" aria-label="Ein Bild zurück">${icon("skip-back")}</button>
    <button type="button" class="btn small icon" data-play="fwd" disabled title="Ein Bild vor (Pfeil rechts)" aria-label="Ein Bild vor">${icon("skip-forward")}</button>
    <div class="seg" role="group" aria-label="Tempo der Vorschau">
      <button type="button" class="btn small active" data-play="live" aria-pressed="true" title="Vorschau in Echtzeit">Echtzeit</button>
      <button type="button" class="btn small" data-play="slow" aria-pressed="false" title="Vorschau mit einem Viertel des Tempos, ab jetzt">Zeitlupe</button>
    </div>
    <span class="fx-play-state small mono" data-play-state aria-live="polite">live</span>`;
  const state = $("[data-play-state]", box);
  const sync = () => {
    const m = clock.mode;
    const fz = $("[data-play=freeze]", box);
    fz.setAttribute("aria-pressed", String(m === "frozen"));
    fz.classList.toggle("on", m === "frozen");
    fz.innerHTML = m === "frozen" ? `${icon("play")}<span>Weiter</span>` : `${icon("snowflake")}<span>Einfrieren</span>`;
    $("[data-play=back]", box).disabled = m !== "frozen";
    $("[data-play=fwd]", box).disabled = m !== "frozen";
    for (const b of $$("[data-play=live], [data-play=slow]", box)) {
      const on = b.dataset.play === (m === "slow" ? "slow" : "live");
      b.classList.toggle("active", on);
      b.setAttribute("aria-pressed", String(on));
    }
    redraw();
  };
  box.addEventListener("click", (e) => {
    const b = e.target.closest("[data-play]");
    if (!b || b.disabled) return;
    const k = b.dataset.play;
    if (k === "freeze") setPlayback(clock.mode === "frozen" ? "live" : "frozen");
    else if (k === "back") stepFrame(-1);
    else if (k === "fwd") stepFrame(1);
    else if (k === "slow") setPlayback(clock.mode === "slow" ? "live" : "slow");
    else if (k === "live") setPlayback("live");
    sync();
  });
  box.addEventListener("keydown", (e) => {
    if (clock.mode !== "frozen" || (e.key !== "ArrowLeft" && e.key !== "ArrowRight")) return;
    e.preventDefault();
    stepFrame(e.key === "ArrowLeft" ? -1 : 1);
    redraw();
  });
  let last = "";
  addDrawer(box, () => {
    let txt = "live";
    if (clock.mode === "frozen") {
      const d = clock.head - clock.at;
      txt = `eingefroren${Math.abs(d) > 1 ? ` · ${d < 0 ? "−" : "+"}${fmtS(Math.abs(d))} s` : ""} · Änderungen erst nach „Weiter“`;
    } else if (clock.mode === "slow") {
      txt = `Zeitlupe · ${fmtS(performance.now() - viewNow())} s zurück`;
      redraw();
    } else if (!isLive()) txt = "ohne 3D-Vorschau";
    if (txt !== last) { state.textContent = txt; last = txt; }
  });
  box.sync = sync;
  return box;
}

// ---------- Pixel-Ansicht mit Lupe und Zeitspur ----------

const TRAIL_MS = 2000;

/**
 * Pixel-Ansicht: je Gerät im Ziel ein Streifen (ein Kästchen pro LED) und darunter die Zeitspur der letzten 2 s
 * (oben = jetzt). Lupe: Maus über ein Pixel, am Tablet antippen, mit der Tastatur Pfeiltasten.
 * devices() = Geräte im Ziel, layerName(k) = Name der Ebene k im Editor, blendLabel(b) = Name des Mischmodus.
 */
export function pixelView(devices, layerName, blendLabel) {
  const box = document.createElement("div");
  box.className = "fx-pixels";
  box.innerHTML = `
    <div class="px-bar">
      <label class="check small"><input type="checkbox" data-px-trail checked> Zeitspur (2 s, oben = jetzt)</label>
      <span class="spacer"></span>
      <span class="small muted">Maus auf ein Pixel: Farbe und Anteil jeder Ebene</span>
    </div>
    <div class="px-devs" data-px-devs></div>
    <div class="px-lupe" data-px-lupe hidden role="status"></div>`;
  const devBox = $("[data-px-devs]", box), lupe = $("[data-px-lupe]", box);
  let sig = "", hov = null;   // hov = {dev, i, pinned, x, y}
  let trail = true;
  $("[data-px-trail]", box).addEventListener("change", (e) => { trail = e.target.checked; box.classList.toggle("no-trail", !trail); });

  const build = (list) => {
    devBox.innerHTML = list.map((d) => `
      <div class="px-dev" data-dev="${esc(d.id)}">
        <div class="px-dev-head small"><span>${esc(d.name || d.id)}</span><span class="mono muted">${d.pixel_count || 0} LEDs</span></div>
        <canvas class="px-strip" tabindex="0" role="img" aria-label="Pixel von ${esc(d.name || d.id)}. Pfeiltasten wählen ein Pixel für die Lupe"></canvas>
        <canvas class="px-trail" aria-hidden="true"></canvas>
      </div>`).join("") || `<p class="muted small">Keine Geräte im Ziel.</p>`;
  };
  const devOf = (el) => {
    const row = el.closest("[data-dev]");
    return row ? devices().find((d) => d.id === row.dataset.dev) : null;
  };
  const pixelAt = (cv, d, clientX) => {
    const r = cv.getBoundingClientRect();
    return clamp(Math.floor((clientX - r.left) / r.width * d.pixel_count), 0, d.pixel_count - 1);
  };
  const place = (x, y) => {
    const w = lupe.offsetWidth || 240, h = lupe.offsetHeight || 160;
    lupe.style.left = `${clamp(x + 16, 8, window.innerWidth - w - 8)}px`;
    lupe.style.top = `${y + 16 + h > window.innerHeight - 8 ? Math.max(8, y - h - 12) : y + 16}px`;
  };
  devBox.addEventListener("pointermove", (e) => {
    const cv = e.target.closest(".px-strip");
    if (!cv || (hov && hov.pinned)) return;
    const d = devOf(cv);
    if (!d) return;
    hov = { dev: d.id, i: pixelAt(cv, d, e.clientX), pinned: false, x: e.clientX, y: e.clientY };
    setDevice(d.id);
  });
  devBox.addEventListener("pointerleave", () => { if (hov && !hov.pinned) hov = null; });
  devBox.addEventListener("pointerdown", (e) => {
    const cv = e.target.closest(".px-strip");
    if (!cv || e.pointerType === "mouse") return;
    const d = devOf(cv);
    if (!d) return;
    const i = pixelAt(cv, d, e.clientX);
    hov = hov && hov.pinned && hov.dev === d.id && hov.i === i ? null : { dev: d.id, i, pinned: true, x: e.clientX, y: e.clientY };
    setDevice(d.id);
  });
  devBox.addEventListener("focusin", (e) => {
    const cv = e.target.closest(".px-strip");
    const d = cv && devOf(cv);
    if (!d) return;
    const r = cv.getBoundingClientRect();
    const i = hov && hov.dev === d.id ? hov.i : 0;
    hov = { dev: d.id, i, pinned: true, key: true, x: r.left + (i + 0.5) / d.pixel_count * r.width, y: r.bottom };
    setDevice(d.id);
  });
  devBox.addEventListener("focusout", () => { if (hov && hov.key) hov = null; });
  devBox.addEventListener("keydown", (e) => {
    const cv = e.target.closest(".px-strip");
    const d = cv && devOf(cv);
    if (!d || !hov) return;
    if (e.key === "Escape") { hov = null; return; }
    const step = { ArrowLeft: -1, ArrowRight: 1, Home: -1e9, End: 1e9 }[e.key];
    if (step === undefined) return;
    e.preventDefault();
    hov.i = clamp(hov.i + step, 0, d.pixel_count - 1);
    const r = cv.getBoundingClientRect();
    hov.x = r.left + (hov.i + 0.5) / d.pixel_count * r.width;
    hov.y = r.bottom;
  });
  document.addEventListener("pointerdown", (e) => {
    if (hov && hov.pinned && !hov.key && !e.target.closest(".px-strip, .px-lupe")) hov = null;
  });

  const off = document.createElement("canvas");
  function drawStrip(cv, d, fr, hi) {
    const r = cv.getBoundingClientRect();
    const dpr = window.devicePixelRatio || 1;
    const W = Math.max(1, Math.round(r.width * dpr)), H = Math.max(1, Math.round(r.height * dpr));
    if (cv.width !== W || cv.height !== H) { cv.width = W; cv.height = H; }
    const c = cv.getContext("2d");
    c.setTransform(dpr, 0, 0, dpr, 0, 0);
    c.fillStyle = tok("--bg");
    c.fillRect(0, 0, r.width, r.height);
    const n = d.pixel_count, cw = r.width / n, gap = cw >= 5 ? 1 : 0;
    if (fr) {
      for (let i = 0; i < n; i++) {
        c.fillStyle = `rgb(${fr[i * 3] || 0},${fr[i * 3 + 1] || 0},${fr[i * 3 + 2] || 0})`;
        c.fillRect(i * cw, 0, Math.max(1, cw - gap), r.height);
      }
    }
    if (hi !== null) {
      c.strokeStyle = tok("--text");
      c.lineWidth = 2;
      c.strokeRect(hi * cw + 1, 1, Math.max(2, cw - 2), r.height - 2);
    }
  }
  function drawTrail(cv, d, now) {
    const h = feed.hist, n = d.pixel_count;
    const rows = [];
    for (let k = h.length - 1; k >= 0 && rows.length < 90; k--) {
      const s = h[k];
      if (s.at > now) continue;
      if (now - s.at > TRAIL_MS) break;
      if (s.frames && s.frames[d.id]) rows.push(s.frames[d.id]);
    }
    const r = cv.getBoundingClientRect();
    const dpr = window.devicePixelRatio || 1;
    const W = Math.max(1, Math.round(r.width * dpr)), H = Math.max(1, Math.round(r.height * dpr));
    if (cv.width !== W || cv.height !== H) { cv.width = W; cv.height = H; }
    const c = cv.getContext("2d");
    c.fillStyle = tok("--bg");
    c.fillRect(0, 0, W, H);
    if (!rows.length) return;
    off.width = n; off.height = rows.length;
    const oc = off.getContext("2d"), img = oc.createImageData(n, rows.length);
    rows.forEach((fr, y) => {
      for (let i = 0; i < n; i++) {
        const o = (y * n + i) * 4;
        img.data[o] = fr[i * 3] || 0; img.data[o + 1] = fr[i * 3 + 1] || 0; img.data[o + 2] = fr[i * 3 + 2] || 0; img.data[o + 3] = 255;
      }
    });
    oc.putImageData(img, 0, 0);
    c.imageSmoothingEnabled = false;
    c.drawImage(off, 0, 0, W, Math.round(H * rows.length / Math.max(rows.length, TRAIL_MS / 50)));
  }
  function lupeHtml(d, fr) {
    const i = hov.i, n = d.pixel_count;
    const rgb = fr ? [fr[i * 3] || 0, fr[i * 3 + 1] || 0, fr[i * 3 + 2] || 0] : null;
    let rows = "";
    const D = layersNow();
    if (D && D.dev === d.id && D.n === n) {
      for (let k = D.L.length - 1; k >= 0; k--) {
        const l = D.L[k], solo = alone(D, k), mix = mixUpTo(D, k);
        const pct = Math.round(Math.max(mix[i * 3], mix[i * 3 + 1], mix[i * 3 + 2]) * 100);
        rows += `<tr class="${l.e ? "" : "off"}"><td><b>${esc(layerName(k))}</b><span class="muted">${l.e ? `${esc(blendLabel(l.b))} · ${l.o.toFixed(2)}` : "stumm"}</span></td>
          <td><span class="px-sw" style="background:${css(solo, i)}"></span></td>
          <td><span class="px-sw" style="background:${css(mix, i)}"></span><span class="mono">${pct} %</span></td></tr>`;
      }
      rows = `<table class="px-layers"><thead><tr><th>Ebene (oben = vorne)</th><th>allein</th><th>bis hier</th></tr></thead><tbody>${rows}</tbody></table>`;
    } else {
      rows = `<p class="muted">${isLive() ? "Ebenen-Anteile kommen gleich" : "Ebenen-Anteile brauchen die 3D-Vorschau"}</p>`;
    }
    return `<div class="px-lupe-head"><b>${esc(d.name || d.id)}</b> · Pixel ${i + 1} von ${n}</div>
      <div class="px-out"><span class="px-sw big" style="background:${rgb ? `rgb(${rgb.join(",")})` : "transparent"}"></span>
        <span class="mono">${rgb ? `R ${rgb[0]} · G ${rgb[1]} · B ${rgb[2]}` : "kein Bild"}</span><span class="muted">an die Röhre</span></div>${rows}`;
  }

  let lastLupe = "";
  addDrawer(box, () => {
    const list = devices();
    const s = list.map((d) => `${d.id}:${d.pixel_count}`).join(",");
    if (s !== sig) { sig = s; build(list); hov = null; }
    const now = viewNow();
    const frames = clock.mode === "live" ? store.dframes : (sampleAt(now) || {}).frames || store.dframes;
    for (const row of $$("[data-dev]", devBox)) {
      const d = list.find((x) => x.id === row.dataset.dev);
      if (!d) continue;
      const fr = isLive() && frames ? frames[d.id] : null;
      drawStrip($(".px-strip", row), d, fr, hov && hov.dev === d.id ? hov.i : null);
      if (trail) drawTrail($(".px-trail", row), d, now);
    }
    const d = hov && list.find((x) => x.id === hov.dev);
    lupe.hidden = !d;
    if (!d) { lastLupe = ""; return; }
    const html = lupeHtml(d, isLive() && frames ? frames[d.id] : null);
    if (html !== lastLupe) { lupe.innerHTML = html; lastLupe = html; }
    place(hov.x, hov.y);
  });
  return box;
}

// ---------- Signal-Leiste ----------

const KIND_NAME = { band: "Pegel", imp: "Impulse", sec: "Abschnitte", lfo: "Sonstige", fader: "Sonstige" };
const short = (label) => label.replace(/^Pegel\s+/, "").replace(/\s*\((Impuls|Abschnitt|Rolle|Schwingung|weich|steigt an)\)$/, "");

/**
 * Leiste mit allen Modulations-Quellen und ihrem Wert gerade jetzt. sources() = [[id, Name], …] in der Reihenfolge
 * der Quellen-Auswahl, used() = Set benutzter Quellen, onArm(id, Name) beim Anklicken, armed() = gewählte Quelle.
 */
export function signalBar({ sources, used, onArm, armed, open, onToggle }) {
  const box = document.createElement("details");
  box.className = "fx-signals";
  box.open = open;
  box.innerHTML = `<summary><span class="fx-signals-title">Signale</span>
      <span class="small muted">Quelle anklicken, dann einen Regler: verbunden</span></summary>
    <div class="sig-groups" data-sigs></div>
    <div class="sig-connect" data-sig-connect hidden role="status">
      <span data-sig-text></span>
      <button type="button" class="btn small" data-sig-cancel>Abbrechen (Esc)</button>
    </div>`;
  box.addEventListener("toggle", () => onToggle(box.open));
  const wrap = $("[data-sigs]", box);
  let sig = "";
  const build = () => {
    const groups = new Map();
    for (const [id, label] of sources()) {
      const g = KIND_NAME[sourceKind(id)];
      if (!groups.has(g)) groups.set(g, []);
      groups.get(g).push([id, label]);
    }
    wrap.innerHTML = [...groups].map(([g, list]) => `
      <div class="sig-group"><span class="sig-kind">${esc(g)}</span><div class="sig-list">${list.map(([id, label]) => `
        <button type="button" class="sig" data-sig="${esc(id)}" style="--src: var(--src-${sourceKind(id)})" aria-pressed="false"
          title="${esc(label)}: anklicken, dann einen Regler zum Verbinden"><span class="sig-name">${esc(short(label))}</span><span class="sig-val mono"></span><span class="sig-bar"><i></i></span></button>`).join("")}
      </div></div>`).join("");
  };
  wrap.addEventListener("click", (e) => {
    const b = e.target.closest("[data-sig]");
    if (!b) return;
    onArm(b.dataset.sig, $(".sig-name", b).textContent);
  });
  $("[data-sig-cancel]", box).addEventListener("click", () => onArm(null));
  addDrawer(box, () => {
    const src = sources();
    const s2 = src.map(([id]) => id).join(",");
    if (s2 !== sig) { sig = s2; build(); }
    const now = viewNow();
    const hits = new Map();   // Impuls → Zeit (ms) des letzten Treffers in der letzten Sekunde
    for (let k = feed.hist.length - 1; k >= 0; k--) {
      const h = feed.hist[k];
      if (h.at > now) continue;
      if (now - h.at > 1200) break;
      for (const t of (h.ctx && h.ctx.trig) || []) if (!hits.has(t)) hits.set(t, h.at);
    }
    const s = latest();
    const ctx = (s && s.ctx) || { lv: {}, fad: [0, 0, 0, 0], sec: "", bu: 0 };
    const live = isLive();
    const usedNow = used(), arm = armed();
    for (const b of $$("[data-sig]", wrap)) {
      const id = b.dataset.sig, kind = sourceKind(id);
      let v = null, txt = "";
      if (!live) txt = "";
      else if (kind === "band") v = ctx.lv[id] ?? 0;
      else if (kind === "imp") { const at = hits.get(id); v = at !== undefined ? Math.exp(-(now - at) / 180) : 0; txt = v > 0.5 ? "jetzt" : ""; }
      else if (id === "buildup") v = ctx.bu ?? 0;
      else if (kind === "sec") { v = ctx.sec === id.slice(4) ? 1 : 0; txt = v ? "läuft" : ""; }
      else if (kind === "fader") v = (ctx.fad || [])[Number(id.slice(5)) - 1] ?? 0;
      else txt = "je Regler";
      if (v !== null && !txt) txt = v.toFixed(2);
      const val = $(".sig-val", b);
      if (val.textContent !== txt) val.textContent = txt;
      $(".sig-bar i", b).style.width = `${v === null ? 0 : clamp(v, 0, 1) * 100}%`;
      b.classList.toggle("used", usedNow.has(id));
      const on = arm === id;
      b.classList.toggle("armed", on);
      if (b.getAttribute("aria-pressed") !== String(on)) b.setAttribute("aria-pressed", String(on));
    }
  });
  box.showArmed = (name) => {
    const c = $("[data-sig-connect]", box);
    c.hidden = !name;
    if (name) {
      $("[data-sig-text]", box).textContent = `${name} gewählt: jetzt einen Regler anklicken, der damit gekoppelt werden soll.`;
      box.open = true;
    }
  };
  return box;
}
