// Raumansicht: Draufsicht und Wandansicht (zum Positionieren) und einfache 3D-Ansicht mit Live- oder Entwurfsfarben.
// Pixel kommen als lokale Koordinaten vom Server, Verschieben/Drehen rechnet die Ansicht selbst
// (gleiche Konvention wie geometry.py: R = Rz · Ry · Rx, Welt = R · lokal + Position).

import { on, previewOn, roomDevices, store } from "./core.js";
import { WALLS, apply, mountPose, onWall, rotMatrix, wallFrame } from "./mount.js";

// Zeiger festhalten, damit Ziehen auch außerhalb der Fläche weiterläuft (kann bei Touch scheitern)
function capture(el, e) {
  try { el.setPointerCapture(e.pointerId); } catch { /* egal, Ziehen geht trotzdem */ }
}

const sub = (a, b) => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const norm = (a) => { const l = Math.hypot(...a) || 1; return [a[0] / l, a[1] / l, a[2] / l]; };

export class RoomView {
  constructor(canvas, { mode = "3d", source = "live", editable = false, onSelect = null, onChange = null, frames = null } = {}) {
    this.canvas = canvas;
    this.ctx = canvas.getContext("2d");
    this.mode = mode;
    this.source = source;
    this.editable = editable;
    this.onSelect = onSelect;
    this.onChange = onChange;
    this.framesFn = frames;   // eigene Bildquelle (Effekt-Editor: eingefroren oder Zeitlupe)
    this.overrides = {};   // id → {position, rotation, local, shape, mount}
    this.selected = null;
    this.wall = "wall1";   // Wandansicht: welche Wand
    this.pointers = new Map();   // aktive Finger/Zeiger für Zwei-Finger-Zoom
    this.touch = window.matchMedia("(pointer: coarse)").matches;
    this.cam = { yaw: -2.2, pitch: 0.5, zoom: 1 };
    this.drag = null;
    this.pending = false;
    this.visible = true;
    this._cache = new Map();
    new ResizeObserver(() => this.resize()).observe(canvas);
    on("frames", () => { if (this.source === "live" || !store.dframes) this.request(); });
    on("dframes", () => { if (this.source === "draft") this.request(); });
    on("preview", () => this.request());
    on("state", () => { this._cache.clear(); this.request(); });
    this.bind();
  }

  setMode(m) { this.mode = m; this.request(); }
  setWall(w) { this.wall = w; this.request(); }
  setSource(s) { this.source = s; this.request(); }

  resize() {
    const dpr = window.devicePixelRatio || 1;
    const w = this.canvas.clientWidth, h = this.canvas.clientHeight;
    if (!w || !h) return;
    this.canvas.width = Math.round(w * dpr);
    this.canvas.height = Math.round(h * dpr);
    this.ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    this.w = w; this.h = h;
    this.request();
  }

  request() {
    // Ansicht in einem anderen Tab: nicht zeichnen. Beim Zurückwechseln meldet sich der ResizeObserver
    if (this.pending || !this.canvas.offsetParent) return;
    this.pending = true;
    requestAnimationFrame(() => { this.pending = false; this.draw(); });
  }

  // ---------- Daten ----------

  room() {
    return store.state ? store.state.settings.room
      : { width_m: 6, depth_m: 4, height_m: 2.6, wall_names: ["Wand 1", "Wand 2", "Wand 3", "Wand 4"] };
  }

  // Lage inklusive noch nicht gespeicherter Änderungen; montierte Geräte rechnen ihre Lage selbst
  geometry(d) {
    const o = this.overrides[d.id] || {};
    const mount = "mount" in o ? o.mount : d.geometry.mount;
    let position = o.position || d.geometry.position, rotation = o.rotation || d.geometry.rotation;
    const local = o.local || d.layout.local;
    const pose = mountPose(mount, local, this.room(), position, rotation);
    if (pose) ({ position, rotation } = pose);
    return { position, rotation, local, mount: mount || null };
  }

  wallOf(d) {
    const m = this.geometry(d).mount;
    return m && WALLS.includes(m.surface) ? m.surface : null;
  }

  world(d) {
    const g = this.geometry(d);
    const key = JSON.stringify([g.position, g.rotation]) + (g.local === d.layout.local ? "" : "*" + g.local.length);
    const hit = this._cache.get(d.id);
    if (hit && hit.key === key && hit.local === g.local) return hit.pts;
    const R = rotMatrix(g.rotation);
    const [px, py, pz] = g.position;
    const pts = g.local.map((p) => { const q = apply(R, p); return [q[0] + px, q[1] + py, q[2] + pz]; });
    this._cache.set(d.id, { key, local: g.local, pts });
    return pts;
  }

  frameOf(id) {
    if (!previewOn()) return null;   // Vorschau aus: Geräte grau
    const own = this.framesFn ? this.framesFn() : null;
    const src = own || (this.source === "draft" && store.dframes ? store.dframes : store.frames);
    return src ? src[id] : null;
  }

  setOverride(id, patch) {
    this.overrides[id] = { ...(this.overrides[id] || {}), ...patch };
    this.request();
  }

  pendingChanges() {
    const out = {};
    for (const [id, o] of Object.entries(this.overrides)) {
      const g = {};
      if (o.position) g.position = o.position;
      if (o.rotation) g.rotation = o.rotation;
      if (o.shape) Object.assign(g, o.shape);
      if ("mount" in o) g.mount = o.mount;
      if (Object.keys(g).length) out[id] = g;
    }
    return out;
  }

  clearPending() { this.overrides = {}; this._cache.clear(); this.request(); }

  // ---------- Zeichnen ----------

  draw() {
    if (!this.w || !store.state) return;
    const c = this.ctx;
    c.clearRect(0, 0, this.w, this.h);
    c.fillStyle = "#050607";
    c.fillRect(0, 0, this.w, this.h);
    if (this.mode === "top") this.drawTop();
    else if (this.mode === "wall") this.drawWall();
    else this.draw3d();
    if (!previewOn()) {
      c.save();
      c.font = "12px system-ui";
      c.fillStyle = "#8a919c";
      c.textAlign = "right";
      c.fillText("3D-Vorschau aus (oben einschalten)", this.w - 10, 18);
      c.restore();
    }
  }

  pixelColor(f, i) {
    const lit = f && (f[i * 3] | f[i * 3 + 1] | f[i * 3 + 2]);
    return lit ? `rgb(${f[i * 3]},${f[i * 3 + 1]},${f[i * 3 + 2]})` : "#2b2f36";
  }

  selectionBox(xs) {
    const c = this.ctx;
    c.strokeStyle = "#5b9cff"; c.setLineDash([4, 3]);
    const minx = Math.min(...xs.map((p) => p[0])), maxx = Math.max(...xs.map((p) => p[0]));
    const miny = Math.min(...xs.map((p) => p[1])), maxy = Math.max(...xs.map((p) => p[1]));
    c.strokeRect(minx - 8, miny - 8, maxx - minx + 16, maxy - miny + 16);
    c.setLineDash([]);
  }

  topTransform() {
    const r = this.room();
    const pad = 28;
    const s = Math.min((this.w - 2 * pad) / r.width_m, (this.h - 2 * pad) / r.depth_m);
    const ox = (this.w - r.width_m * s) / 2, oy = (this.h + r.depth_m * s) / 2;
    return { s, toScreen: (x, y) => [ox + x * s, oy - y * s], toWorld: (sx, sy) => [(sx - ox) / s, (oy - sy) / s] };
  }

  drawTop() {
    const c = this.ctx, r = this.room();
    const { s, toScreen } = this.topTransform();
    const [x0, y0] = toScreen(0, 0), [x1, y1] = toScreen(r.width_m, r.depth_m);
    c.fillStyle = "#0f1114";
    c.fillRect(x0, y1, x1 - x0, y0 - y1);
    for (let gx = 0; gx <= r.width_m + 1e-6; gx += 0.5) {
      const [sx] = toScreen(gx, 0);
      c.strokeStyle = Math.abs(gx % 1) < 1e-6 ? "#262a31" : "#181b20";
      c.beginPath(); c.moveTo(sx, y1); c.lineTo(sx, y0); c.stroke();
    }
    for (let gy = 0; gy <= r.depth_m + 1e-6; gy += 0.5) {
      const [, sy] = toScreen(0, gy);
      c.strokeStyle = Math.abs(gy % 1) < 1e-6 ? "#262a31" : "#181b20";
      c.beginPath(); c.moveTo(x0, sy); c.lineTo(x1, sy); c.stroke();
    }
    c.strokeStyle = "#454b55";
    c.strokeRect(x0, y1, x1 - x0, y0 - y1);
    c.fillStyle = "#6a717c";
    c.font = "11px system-ui";
    c.fillText(`${r.width_m.toFixed(1)} × ${r.depth_m.toFixed(1)} m (1 Kästchen = 0,5 m)`, x0, y0 + 16);
    // Wandnamen an den Seiten (im Uhrzeigersinn: oben, rechts, unten, links)
    const names = r.wall_names || ["Wand 1", "Wand 2", "Wand 3", "Wand 4"];
    c.fillStyle = "#8e95a0";
    c.textAlign = "center";
    c.fillText(names[0], (x0 + x1) / 2, y1 - 10);
    c.textAlign = "right";
    c.fillText(names[2], x1, y0 + 16);
    c.textAlign = "center";
    for (const [name, x, ang] of [[names[1], x1 + 14, Math.PI / 2], [names[3], x0 - 14, -Math.PI / 2]]) {
      c.save(); c.translate(x, (y0 + y1) / 2); c.rotate(ang); c.fillText(name, 0, 4); c.restore();
    }
    c.textAlign = "left";

    const dot = Math.max(1.5, Math.min(4, s * 0.012));
    for (const d of roomDevices()) {
      const pts = this.world(d);
      const f = this.frameOf(d.id);
      for (let i = 0; i < pts.length; i++) {
        const [sx, sy] = toScreen(pts[i][0], pts[i][1]);
        c.fillStyle = this.pixelColor(f, i);
        c.beginPath(); c.arc(sx, sy, dot, 0, 2 * Math.PI); c.fill();
      }
      const g = this.geometry(d);
      const [cx, cy] = toScreen(g.position[0], g.position[1]);
      if (d.id === this.selected) this.selectionBox(pts.map((p) => toScreen(p[0], p[1])));
      c.fillStyle = d.id === this.selected ? "#8fbaff" : "#9aa1ac";
      // Geräte an der oberen Wand: Beschriftung nach innen, sonst liegt sie auf dem Wandnamen
      c.fillText(`${d.id} · ${g.position[2].toFixed(1)} m`, cx + 8, cy - y1 < 16 ? cy + 16 : cy - 8);
    }
  }

  // ---------- Wandansicht ----------

  wallTransform() {
    const r = this.room(), f = wallFrame(this.wall, r);
    const pad = 34;
    const s = Math.min((this.w - 2 * pad) / f.length, (this.h - 2 * pad - 10) / r.height_m);
    const ox = (this.w - f.length * s) / 2, oy = (this.h + r.height_m * s) / 2 + 6;
    return { s, f, toScreen: (a, z) => [ox + a * s, oy - z * s], toWall: (sx, sy) => [(sx - ox) / s, (oy - sy) / s] };
  }

  drawWall() {
    const c = this.ctx, r = this.room();
    const { s, f, toScreen } = this.wallTransform();
    const L = f.length, H = r.height_m;
    const [x0, y0] = toScreen(0, 0), [x1, y1] = toScreen(L, H);
    c.fillStyle = "#0f1114";
    c.fillRect(x0, y1, x1 - x0, y0 - y1);
    for (let a = 0; a <= L + 1e-6; a += 0.5) {
      const [sx] = toScreen(a, 0);
      c.strokeStyle = Math.abs(a % 1) < 1e-6 ? "#262a31" : "#181b20";
      c.beginPath(); c.moveTo(sx, y1); c.lineTo(sx, y0); c.stroke();
    }
    for (let z = 0; z <= H + 1e-6; z += 0.5) {
      const [, sy] = toScreen(0, z);
      c.strokeStyle = Math.abs(z % 1) < 1e-6 ? "#262a31" : "#181b20";
      c.beginPath(); c.moveTo(x0, sy); c.lineTo(x1, sy); c.stroke();
    }
    c.strokeStyle = "#454b55";
    c.strokeRect(x0, y1, x1 - x0, y0 - y1);
    c.strokeStyle = "#6a717c";
    c.beginPath(); c.moveTo(x0, y0); c.lineTo(x1, y0); c.stroke();   // Boden
    const names = r.wall_names || ["Wand 1", "Wand 2", "Wand 3", "Wand 4"];
    const i = WALLS.indexOf(this.wall);
    c.font = "11px system-ui";
    c.fillStyle = "#8e95a0";
    c.fillText(`${names[i]} von innen · ${L.toFixed(1)} × ${H.toFixed(1)} m (1 Kästchen = 0,5 m)`, x0, y1 - 10);
    c.fillStyle = "#6a717c";
    c.fillText(`← ${names[(i + 3) % 4]}`, x0, y0 + 16);
    c.textAlign = "right";
    c.fillText(`${names[(i + 1) % 4]} →`, x1, y0 + 16);
    c.textAlign = "left";

    const dot = Math.max(1.5, Math.min(4, s * 0.012));
    let any = false;
    for (const d of roomDevices()) {
      if (this.wallOf(d) !== this.wall) continue;
      any = true;
      const pts = this.world(d).map((p) => { const [a, z] = onWall(this.wall, r, p); return toScreen(a, z); });
      const f2 = this.frameOf(d.id);
      for (let k = 0; k < pts.length; k++) {
        c.fillStyle = this.pixelColor(f2, k);
        c.beginPath(); c.arc(pts[k][0], pts[k][1], dot, 0, 2 * Math.PI); c.fill();
      }
      if (pts.length) {   // Pixel 1 markieren, damit man die Richtung sieht
        c.strokeStyle = "#9aa1ac";
        c.beginPath(); c.arc(pts[0][0], pts[0][1], dot + 3, 0, 2 * Math.PI); c.stroke();
      }
      if (d.id === this.selected && pts.length) this.selectionBox(pts);
      const g = this.geometry(d);
      const [a, z] = onWall(this.wall, r, g.position);
      const [cx, cy] = toScreen(a, z);
      c.fillStyle = d.id === this.selected ? "#8fbaff" : "#9aa1ac";
      c.fillText(d.id, cx + 10, cy - 10);
    }
    if (!any) {
      c.fillStyle = "#6a717c";
      c.textAlign = "center";
      c.fillText("Noch kein Gerät an dieser Wand. Gerät auswählen und rechts unter „Montage“ die Wand wählen.",
        (x0 + x1) / 2, (y0 + y1) / 2);
      c.textAlign = "left";
    }
  }

  camera() {
    const r = this.room();
    const target = [r.width_m / 2, r.depth_m / 2, r.height_m * 0.35];
    const dist = Math.max(r.width_m, r.depth_m) * 1.5 / this.cam.zoom;
    const { yaw, pitch } = this.cam;
    const pos = [target[0] + dist * Math.cos(pitch) * Math.cos(yaw),
      target[1] + dist * Math.cos(pitch) * Math.sin(yaw), target[2] + dist * Math.sin(pitch)];
    const fwd = norm(sub(target, pos));
    const right = norm(cross(fwd, [0, 0, 1]));
    const up = cross(right, fwd);
    const f = this.h * 1.1;
    return (p) => {
      const d = sub(p, pos);
      const z = dot(d, fwd);
      if (z < 0.05) return null;
      return [this.w / 2 + f * dot(d, right) / z, this.h / 2 - f * dot(d, up) / z, z];
    };
  }

  draw3d() {
    const c = this.ctx, r = this.room();
    const P = this.camera();
    const line = (a, b, color) => {
      const pa = P(a), pb = P(b);
      if (!pa || !pb) return;
      c.strokeStyle = color; c.beginPath(); c.moveTo(pa[0], pa[1]); c.lineTo(pb[0], pb[1]); c.stroke();
    };
    for (let x = 0; x <= r.width_m + 1e-6; x += 1) line([x, 0, 0], [x, r.depth_m, 0], "#1d1a22");
    for (let y = 0; y <= r.depth_m + 1e-6; y += 1) line([0, y, 0], [r.width_m, y, 0], "#1d1a22");
    const W = r.width_m, D = r.depth_m, H = r.height_m;
    const corners = [[0, 0], [W, 0], [W, D], [0, D]];
    for (let i = 0; i < 4; i++) {
      const [a, b] = [corners[i], corners[(i + 1) % 4]];
      line([...a, 0], [...b, 0], "#3a3542");
      line([...a, H], [...b, H], "#26222c");
      line([...a, 0], [...a, H], "#26222c");
    }

    const pts = [];
    for (const d of roomDevices()) {
      const f = this.frameOf(d.id);
      const world = this.world(d);
      for (let i = 0; i < world.length; i++) {
        const p = P(world[i]);
        if (!p) continue;
        pts.push([p[2], p[0], p[1], f ? f[i * 3] : 0, f ? f[i * 3 + 1] : 0, f ? f[i * 3 + 2] : 0]);
      }
    }
    pts.sort((a, b) => b[0] - a[0]);
    const k = this.h * 0.018;
    c.globalCompositeOperation = "lighter";
    for (const [z, x, y, R, G, B] of pts) {
      const size = Math.max(1, k / z);
      if (R | G | B) {
        c.fillStyle = `rgba(${R},${G},${B},0.16)`;
        c.beginPath(); c.arc(x, y, size * 3.2, 0, 2 * Math.PI); c.fill();
        c.fillStyle = `rgb(${R},${G},${B})`;
      } else {
        c.fillStyle = "#1e1b23";
      }
      c.beginPath(); c.arc(x, y, size, 0, 2 * Math.PI); c.fill();
    }
    c.globalCompositeOperation = "source-over";
    c.fillStyle = "#6a717c";
    c.font = "11px system-ui";
    c.fillText(this.touch ? "Wischen = drehen, zwei Finger = zoomen" : "Ziehen = drehen, Mausrad = zoomen", 10, this.h - 10);
  }

  // ---------- Bedienung ----------

  hitTest(sx, sy) {
    const r = this.room();
    const project = this.mode === "wall"
      ? ((t) => (p) => { const [a, z] = onWall(this.wall, r, p); return t(a, z); })(this.wallTransform().toScreen)
      : ((t) => (p) => t(p[0], p[1]))(this.topTransform().toScreen);
    let best = null, bestD = this.touch ? 26 : 14;   // Finger treffen ungenauer
    for (const d of roomDevices()) {
      if (this.mode === "wall" && this.wallOf(d) !== this.wall) continue;
      for (const p of this.world(d)) {
        const [x, y] = project(p);
        const dist = Math.hypot(x - sx, y - sy);
        if (dist < bestD) { bestD = dist; best = d.id; }
      }
    }
    return best;
  }

  // Montage eines Geräts ändern (mit allen Feldern, damit der Server nichts ergänzen muss)
  setMount(d, patch) {
    const m = this.geometry(d).mount || {};
    this.setOverride(d.id, { mount: { along_m: 1, height_m: 1.5, angle: 0, flip: false, offset_m: 0.03, ...m, ...patch } });
  }

  turn(d, step) {
    const wall = this.wallOf(d);
    if (wall) {
      const a = (this.geometry(d).mount.angle || 0) + step;
      this.setMount(d, { angle: ((((a + 180) % 360) + 360) % 360) - 180 });
    } else {
      const rot = [...this.geometry(d).rotation];
      rot[2] = (((rot[2] + step) % 360) + 360) % 360;
      this.setOverride(d.id, { rotation: rot });
    }
    if (this.onChange) this.onChange(d.id);
  }

  bind() {
    const cv = this.canvas;
    cv.addEventListener("pointerdown", (e) => {
      this.touch = e.pointerType === "touch" || (e.pointerType !== "mouse" && this.touch);
      this.pointers.set(e.pointerId, [e.clientX, e.clientY]);
      if (this.pointers.size === 2 && this.mode === "3d") {   // zweiter Finger: zoomen statt drehen
        const [a, b] = [...this.pointers.values()];
        this.drag = { kind: "pinch", dist: Math.hypot(a[0] - b[0], a[1] - b[1]) || 1, zoom: this.cam.zoom };
        capture(cv, e);
        return;
      }
      if (this.pointers.size > 1) return;
      const rect = cv.getBoundingClientRect();
      const sx = e.clientX - rect.left, sy = e.clientY - rect.top;
      if (this.mode === "top" || this.mode === "wall") {
        const id = this.hitTest(sx, sy);
        this.selected = id;
        if (this.onSelect) this.onSelect(id);
        this.request();
        if (id && this.editable) {
          const d = store.state.devices.find((x) => x.id === id);
          const g = this.geometry(d);
          const start = this.mode === "wall" ? this.wallTransform().toWall(sx, sy) : this.topTransform().toWorld(sx, sy);
          this.drag = { kind: this.mode, id, start, pos: [...g.position], mount: g.mount ? { ...g.mount } : null };
          capture(cv, e);
        }
      } else {
        this.drag = { kind: "orbit", x: e.clientX, y: e.clientY, yaw: this.cam.yaw, pitch: this.cam.pitch };
        capture(cv, e);
      }
    });
    cv.addEventListener("pointermove", (e) => {
      if (this.pointers.has(e.pointerId)) this.pointers.set(e.pointerId, [e.clientX, e.clientY]);
      if (!this.drag) return;
      if (this.drag.kind === "pinch") {
        if (this.pointers.size < 2) return;
        const [a, b] = [...this.pointers.values()];
        const d = Math.hypot(a[0] - b[0], a[1] - b[1]);
        this.cam.zoom = Math.max(0.4, Math.min(4, this.drag.zoom * d / this.drag.dist));
        this.request();
        return;
      }
      if (this.drag.kind === "orbit") {
        this.cam.yaw = this.drag.yaw - (e.clientX - this.drag.x) * 0.008;
        this.cam.pitch = Math.max(0.05, Math.min(1.45, this.drag.pitch + (e.clientY - this.drag.y) * 0.006));
        this.request();
        return;
      }
      const rect = cv.getBoundingClientRect();
      const sx = e.clientX - rect.left, sy = e.clientY - rect.top;
      const snap = e.shiftKey ? 0.01 : 0.05;
      const round = (v) => +(Math.round(v / snap) * snap).toFixed(3);
      const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));
      const dr = this.drag, d = store.state.devices.find((x) => x.id === dr.id);
      const r = this.room();
      const wall = dr.mount && WALLS.includes(dr.mount.surface) ? dr.mount.surface : null;
      if (dr.kind === "wall" && wall) {
        const [a, z] = this.wallTransform().toWall(sx, sy);
        this.setMount(d, { along_m: clamp(round(dr.mount.along_m + a - dr.start[0]), 0, wallFrame(wall, r).length),
          height_m: clamp(round(dr.mount.height_m + z - dr.start[1]), 0, r.height_m) });
      } else if (wall) {
        // Draufsicht: Wandgeräte rutschen nur an ihrer Wand entlang
        const [wx, wy] = this.topTransform().toWorld(sx, sy);
        const delta = onWall(wall, r, [wx, wy, 0])[0] - onWall(wall, r, [...dr.start, 0])[0];
        this.setMount(d, { along_m: clamp(round(dr.mount.along_m + delta), 0, wallFrame(wall, r).length) });
      } else if (dr.kind === "top") {
        const [wx, wy] = this.topTransform().toWorld(sx, sy);
        this.setOverride(dr.id, { position: [round(dr.pos[0] + wx - dr.start[0]), round(dr.pos[1] + wy - dr.start[1]), dr.pos[2]] });
      }
      if (this.onChange) this.onChange(dr.id);
    });
    const end = (e) => { this.pointers.delete(e.pointerId); this.drag = null; };
    cv.addEventListener("pointerup", end);
    cv.addEventListener("pointercancel", end);
    cv.addEventListener("wheel", (e) => {
      if (this.mode === "3d") {
        this.cam.zoom = Math.max(0.4, Math.min(4, this.cam.zoom * (e.deltaY < 0 ? 1.1 : 0.9)));
        this.request();
        e.preventDefault();
      } else if (this.editable && this.selected) {
        const d = store.state.devices.find((x) => x.id === this.selected);
        if (d) this.turn(d, (e.deltaY < 0 ? 1 : -1) * (e.shiftKey ? 5 : 15));
        e.preventDefault();
      }
    }, { passive: false });
  }
}
