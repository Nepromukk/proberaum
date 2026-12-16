// Großansicht im Effekt-Editor: die Vorschau bildschirmfüllend, darüber halbdurchsichtig die Regler einer Ebene
// (oder des ganzen Effekts) und ein X/Y-Pad, das zwei Werte mit einem Finger stellt. Zum Feintunen am Tablet,
// während man aufs Licht schaut. Esc oder „Schließen“ führt zurück in den Editor.

import { $, $$, clamp, esc, fieldControl, icon, stepOf, store } from "./core.js";
import { addDrawer, fit, label, tok } from "./fxgraph.js";
import { RoomView } from "./room.js";

const fmt = (v, d = 2) => (Number.isFinite(v) ? v.toFixed(d) : "–");
const FOCUSABLE = "button:not([disabled]), select, input, textarea, [tabindex='0']";

/**
 * opts: effect() = Effekt im Editor, layerName(i), numericParams(layer) = [[Feld, Titel]], specOf(holder, Feld),
 * selected() = Nummer der Ebene im Inspektor, liveValue(holder, Feld) = Wert gerade jetzt (mit Modulation),
 * frames = Bildquelle der Vorschau, onChange() nach jeder Änderung, onClose() nach dem Schließen.
 */
export function bigView(opts) {
  const el = document.createElement("div");
  el.className = "fx-big";
  el.hidden = true;
  el.setAttribute("role", "dialog");
  el.setAttribute("aria-modal", "true");
  el.setAttribute("aria-labelledby", "fxBigTitle");
  el.innerHTML = `
    <canvas class="fx-big-room" aria-label="Vorschau groß: ziehen dreht den Raum, Mausrad oder zwei Finger zoomen"></canvas>
    <div class="fx-big-top">
      <b id="fxBigTitle" class="fx-big-title">Großansicht</b>
      <div class="seg" role="group" aria-label="Ansicht">
        <button type="button" class="btn small" data-bigview="3d" aria-pressed="true">3D</button>
        <button type="button" class="btn small" data-bigview="top" aria-pressed="false">Draufsicht</button>
      </div>
      <span class="spacer"></span>
      <button type="button" class="btn" data-big-close>${icon("x")}Schließen (Esc)</button>
    </div>
    <section class="fx-big-panel glass" aria-label="Regler">
      <div class="fx-big-off" hidden>
        <span class="small">Die 3D-Vorschau ist aus, das Licht hier bewegt sich nicht.</span>
        <button type="button" class="btn small primary" data-big-preview>3D-Vorschau einschalten</button>
      </div>
      <label class="fx-big-pick"><span>Regler für</span><select data-big-layer></select></label>
      <label class="check small"><input type="checkbox" data-big-live> Live bearbeiten (jede Änderung sofort auf die Lampen)</label>
      <div class="fields" data-big-fields></div>
    </section>
    <section class="fx-big-xy glass" aria-label="X/Y-Pad">
      <div class="fx-big-xyhead"><b>X/Y-Pad</b><span class="muted small">zwei Werte mit einem Finger</span></div>
      <div class="xy-axes">
        <label><span>X</span><select data-xy="x" aria-label="Wert nach rechts"></select></label>
        <label><span>Y</span><select data-xy="y" aria-label="Wert nach oben"></select></label>
      </div>
      <canvas class="xy-pad" tabindex="0" aria-describedby="fxBigXyRead"></canvas>
      <div class="xy-read small mono" id="fxBigXyRead"></div>
    </section>`;
  document.body.append(el);

  const room = new RoomView($(".fx-big-room", el), { mode: "3d", source: "draft", frames: opts.frames });
  const pad = $(".xy-pad", el);
  let sel = -1;              // -1 = ganzer Effekt, sonst Nummer der Ebene
  const axes = new Map();    // Art der Ebene → [Feld X, Feld Y], bleibt für die Sitzung
  let back = null;           // Fokus vor dem Öffnen

  const effect = () => opts.effect();
  const holder = () => {
    const e = effect();
    if (!e) return null;
    if (sel >= e.layers.length) sel = e.layers.length - 1;
    return sel < 0 ? e : e.layers[sel];
  };
  const params = (h) => (h === effect() ? [["brightness", "Helligkeit"], ["speed", "Tempo-Faktor"]] : opts.numericParams(h));
  const kind = (h) => (h === effect() ? "effekt" : h.generator);
  const range = (h, k) => {
    const s = opts.specOf(h, k) || {};
    return [s.minimum ?? s.exclusiveMinimum ?? 0, s.maximum ?? s.exclusiveMaximum ?? 1, s];
  };
  const titleOf = (h, k) => (params(h).find(([x]) => x === k) || [k, k])[1];

  function axisPair(h) {
    const keys = params(h).map(([k]) => k);
    let [x, y] = axes.get(kind(h)) || [];
    if (!keys.includes(x)) x = keys.find((k) => k !== "opacity") || keys[0];
    if (!keys.includes(y) || y === x) y = keys.find((k) => k !== "opacity" && k !== x) || keys.find((k) => k !== x) || x;
    axes.set(kind(h), [x, y]);
    return [x, y];
  }

  /** Wert setzen (Schritt und Grenzen des Felds), Feld im Panel nachziehen. */
  function setValue(h, k, v) {
    const [lo, hi, spec] = range(h, k);
    const step = stepOf(spec);
    const dec = Math.max(0, Math.ceil(-Math.log10(step) - 1e-9));
    v = +clamp(Math.round(v / step) * step, lo, hi).toFixed(dec);
    if (h[k] === v) return false;
    h[k] = v;
    for (const inp of $$(`[data-big-fields] [data-pk="${k}"] input`, el)) inp.value = v;
    return true;
  }

  function render() {
    const e = effect(), h = holder();
    if (!e || !h) return;
    const opt = (v, txt) => `<option value="${v}" ${v === sel ? "selected" : ""}>${esc(txt)}</option>`;
    $("[data-big-layer]", el).innerHTML = opt(-1, "Ganzer Effekt (Helligkeit, Tempo)")
      + e.layers.map((_, i) => i).reverse().map((i) => opt(i, opts.layerName(i))).join("");
    const box = $("[data-big-fields]", el);
    box.innerHTML = "";
    for (const [k] of params(h)) {
      const ctl = fieldControl(k, opts.specOf(h, k), h[k], (v) => { h[k] = v; opts.onChange(); });
      ctl.dataset.pk = k;
      box.append(ctl);
    }
    const [x, y] = axisPair(h);
    for (const ax of ["x", "y"]) {
      const cur = ax === "x" ? x : y;
      $(`[data-xy="${ax}"]`, el).innerHTML = params(h).map(([k, t]) => `<option value="${k}" ${k === cur ? "selected" : ""}>${esc(t)}</option>`).join("");
    }
    $("[data-big-live]", el).checked = !!($("#fxLiveEdit") && $("#fxLiveEdit").checked);
  }

  // ---------- X/Y-Pad ----------

  function padSet(fx, fy) {
    const h = holder();
    if (!h) return;
    const [kx, ky] = axisPair(h);
    const [xl, xh] = range(h, kx), [yl, yh] = range(h, ky);
    const a = setValue(h, kx, xl + clamp(fx, 0, 1) * (xh - xl));
    const b = setValue(h, ky, yl + clamp(fy, 0, 1) * (yh - yl));
    if (a || b) opts.onChange();
  }
  const fromPointer = (e) => {
    const r = pad.getBoundingClientRect();
    padSet((e.clientX - r.left) / r.width, 1 - (e.clientY - r.top) / r.height);
  };
  pad.addEventListener("pointerdown", (e) => {
    pad.setPointerCapture(e.pointerId);
    pad._down = true;
    fromPointer(e);
    e.preventDefault();
  });
  pad.addEventListener("pointermove", (e) => { if (pad._down) fromPointer(e); });
  pad.addEventListener("pointerup", () => { pad._down = false; });
  pad.addEventListener("pointercancel", () => { pad._down = false; });
  pad.addEventListener("keydown", (e) => {
    const dir = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowDown: [0, -1], ArrowUp: [0, 1] }[e.key];
    if (!dir) return;
    e.preventDefault();
    const h = holder();
    const [kx, ky] = axisPair(h);
    const n = e.shiftKey ? 10 : 1;
    let changed = false;
    for (const [k, d] of [[kx, dir[0]], [ky, dir[1]]]) {
      if (!d) continue;
      const step = stepOf(range(h, k)[2]);
      changed = setValue(h, k, h[k] + d * n * step) || changed;
    }
    if (changed) opts.onChange();
  });

  function drawPad() {
    const h = holder();
    if (!h) return;
    const [kx, ky] = axisPair(h);
    const [xl, xh] = range(h, kx), [yl, yh] = range(h, ky);
    const { c, w, h: ht } = fit(pad);
    c.fillStyle = tok("--bg");
    c.fillRect(0, 0, w, ht);
    c.strokeStyle = tok("--line");
    c.lineWidth = 1;
    for (let k = 1; k < 4; k++) {
      c.beginPath();
      c.moveTo(Math.round((k * w) / 4) + 0.5, 0); c.lineTo(Math.round((k * w) / 4) + 0.5, ht);
      c.moveTo(0, Math.round((k * ht) / 4) + 0.5); c.lineTo(w, Math.round((k * ht) / 4) + 0.5);
      c.stroke();
    }
    const X = (v) => ((v - xl) / (xh - xl || 1)) * w, Y = (v) => (1 - (v - yl) / (yh - yl || 1)) * ht;
    const px = X(h[kx]), py = Y(h[ky]);
    // Wert gerade jetzt (mit Modulation) als Ring, wenn er vom eingestellten abweicht
    const lx = opts.liveValue(h, kx), ly = opts.liveValue(h, ky);
    if ((lx != null && Math.abs(lx - h[kx]) > 1e-3) || (ly != null && Math.abs(ly - h[ky]) > 1e-3)) {
      c.strokeStyle = tok("--accent-2");
      c.lineWidth = 2;
      c.beginPath();
      c.arc(X(lx ?? h[kx]), Y(ly ?? h[ky]), 6, 0, 2 * Math.PI);
      c.stroke();
      c.lineWidth = 1;
    }
    c.strokeStyle = tok("--accent");
    c.globalAlpha = 0.5;
    c.beginPath();
    c.moveTo(px, 0); c.lineTo(px, ht);
    c.moveTo(0, py); c.lineTo(w, py);
    c.stroke();
    c.globalAlpha = 1;
    c.fillStyle = tok("--accent");
    c.fillRect(px - 7, py - 7, 14, 14);
    label(c, `Y ${titleOf(h, ky)}`, 6, 10, "left", tok("--accent-2"));
    label(c, `X ${titleOf(h, kx)}`, w - 6, ht - 10, "right", tok("--accent-2"));
    const read = `X ${titleOf(h, kx)} = ${fmt(h[kx])} · Y ${titleOf(h, ky)} = ${fmt(h[ky])}`;
    const out = $(".xy-read", el);
    if (out.textContent !== read) out.textContent = read;
    pad.setAttribute("aria-label", `X/Y-Pad. ${read}. Pfeiltasten ändern die Werte, mit Umschalt in großen Schritten.`);
  }

  addDrawer(pad, () => {
    drawPad();
    $(".fx-big-off", el).hidden = !!store.dframes;
  });

  // ---------- Bedienung ----------

  el.addEventListener("change", (e) => {
    if (e.target.matches("[data-big-layer]")) { sel = +e.target.value; render(); return; }
    if (e.target.matches("[data-xy]")) {
      const h = holder();
      const pair = axisPair(h);
      pair[e.target.dataset.xy === "x" ? 0 : 1] = e.target.value;
      axes.set(kind(h), pair);
      render();
      return;
    }
    if (e.target.matches("[data-big-live]")) {
      const t = $("#fxLiveEdit");
      if (t && t.checked !== e.target.checked) { t.checked = e.target.checked; t.dispatchEvent(new Event("change")); }
    }
  });
  el.addEventListener("click", (e) => {
    if (e.target.closest("[data-big-close]")) close();
    const v = e.target.closest("[data-bigview]");
    if (v) {
      room.setMode(v.dataset.bigview);
      for (const b of $$("[data-bigview]", el)) {
        b.setAttribute("aria-pressed", String(b === v));
        b.classList.toggle("active", b === v);
      }
    }
    if (e.target.closest("[data-big-preview]")) {
      const t = $("#previewToggle");
      if (t && !t.checked) { t.checked = true; t.dispatchEvent(new Event("change")); }
    }
  });
  el.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      e.preventDefault();
      e.stopPropagation();
      close();
    } else if (e.key === "Tab") {   // Fokus bleibt in der Großansicht
      const f = $$(FOCUSABLE, el).filter((x) => x.offsetParent);
      if (!f.length) return;
      const first = f[0], last = f[f.length - 1];
      if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
      else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
    }
  });

  function open() {
    if (!effect()) return;
    back = document.activeElement;
    const s = opts.selected();
    sel = Number.isInteger(s) ? s : -1;
    render();
    el.hidden = false;
    document.body.classList.add("fx-big-open");
    room.resize();
    for (const b of $$("[data-bigview]", el)) b.classList.toggle("active", b.dataset.bigview === room.mode);
    $("[data-big-close]", el).focus();
  }
  function close() {
    if (el.hidden) return;
    el.hidden = true;
    document.body.classList.remove("fx-big-open");
    if (back && back.isConnected) back.focus();
    opts.onClose();
  }
  return { el, open, close, isOpen: () => !el.hidden, refresh: () => { if (!el.hidden) render(); } };
}
