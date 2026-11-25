// Raumansicht: Draufsicht (zum Positionieren) und einfache 3D-Ansicht mit Live- oder Entwurfsfarben.
// Pixel kommen als lokale Koordinaten vom Server, Verschieben/Drehen rechnet die Ansicht selbst
// (gleiche Konvention wie geometry.py: R = Rz · Ry · Rx, Welt = R · lokal + Position).

import { store, on } from "./core.js";

const DEG = Math.PI / 180;

function rotMatrix([rx, ry, rz]) {
  const [cx, sx, cy, sy, cz, sz] = [Math.cos(rx * DEG), Math.sin(rx * DEG), Math.cos(ry * DEG),
    Math.sin(ry * DEG), Math.cos(rz * DEG), Math.sin(rz * DEG)];
  // Rz · Ry · Rx ausmultipliziert
  return [
    [cz * cy, cz * sy * sx - sz * cx, cz * sy * cx + sz * sx],
    [sz * cy, sz * sy * sx + cz * cx, sz * sy * cx - cz * sx],
    [-sy, cy * sx, cy * cx],
  ];
}

const sub = (a, b) => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const norm = (a) => { const l = Math.hypot(...a) || 1; return [a[0] / l, a[1] / l, a[2] / l]; };

export class RoomView {
  constructor(canvas, { mode = "3d", source = "live", editable = false, onSelect = null, onChange = null } = {}) {
    this.canvas = canvas;
    this.ctx = canvas.getContext("2d");
    this.mode = mode;
    this.source = source;
    this.editable = editable;
    this.onSelect = onSelect;
    this.onChange = onChange;
    this.overrides = {};   // id → {position, rotation, local}
    this.selected = null;
    this.cam = { yaw: -2.2, pitch: 0.5, zoom: 1 };
    this.drag = null;
    this.pending = false;
    this.visible = true;
    this._cache = new Map();
    new ResizeObserver(() => this.resize()).observe(canvas);
    on("frames", () => { if (this.source === "live" || !store.dframes) this.request(); });
    on("dframes", () => { if (this.source === "draft") this.request(); });
    on("state", () => { this._cache.clear(); this.request(); });
    this.bind();
  }

  setMode(m) { this.mode = m; this.request(); }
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
    if (this.pending) return;
    this.pending = true;
    requestAnimationFrame(() => { this.pending = false; this.draw(); });
  }

  // ---------- Daten ----------

  room() { return store.state ? store.state.settings.room : { width_m: 6, depth_m: 4, height_m: 2.6 }; }

  geometry(d) {
    const o = this.overrides[d.id] || {};
    return { position: o.position || d.geometry.position, rotation: o.rotation || d.geometry.rotation,
      local: o.local || d.layout.local };
  }

  world(d) {
    const g = this.geometry(d);
    const key = JSON.stringify([g.position, g.rotation]) + (g.local === d.layout.local ? "" : "*" + g.local.length);
    const hit = this._cache.get(d.id);
    if (hit && hit.key === key && hit.local === g.local) return hit.pts;
    const R = rotMatrix(g.rotation);
    const [px, py, pz] = g.position;
    const pts = g.local.map(([x, y, z]) => [
      R[0][0] * x + R[0][1] * y + R[0][2] * z + px,
      R[1][0] * x + R[1][1] * y + R[1][2] * z + py,
      R[2][0] * x + R[2][1] * y + R[2][2] * z + pz,
    ]);
    this._cache.set(d.id, { key, local: g.local, pts });
    return pts;
  }

  frameOf(id) {
    const src = this.source === "draft" && store.dframes ? store.dframes : store.frames;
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
    c.fillStyle = "#050406";
    c.fillRect(0, 0, this.w, this.h);
    if (this.mode === "top") this.drawTop(); else this.draw3d();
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
    c.fillStyle = "#121015";
    c.fillRect(x0, y1, x1 - x0, y0 - y1);
    for (let gx = 0; gx <= r.width_m + 1e-6; gx += 0.5) {
      const [sx] = toScreen(gx, 0);
      c.strokeStyle = Math.abs(gx % 1) < 1e-6 ? "#2c2733" : "#1c1921";
      c.beginPath(); c.moveTo(sx, y1); c.lineTo(sx, y0); c.stroke();
    }
    for (let gy = 0; gy <= r.depth_m + 1e-6; gy += 0.5) {
      const [, sy] = toScreen(0, gy);
      c.strokeStyle = Math.abs(gy % 1) < 1e-6 ? "#2c2733" : "#1c1921";
      c.beginPath(); c.moveTo(x0, sy); c.lineTo(x1, sy); c.stroke();
    }
    c.strokeStyle = "#4a4452";
    c.strokeRect(x0, y1, x1 - x0, y0 - y1);
    c.fillStyle = "#6b6474";
    c.font = "11px system-ui";
    c.fillText(`${r.width_m.toFixed(1)} × ${r.depth_m.toFixed(1)} m (Draufsicht, 1 Kästchen = 0,5 m)`, x0, y1 - 8);

    const dot = Math.max(1.5, Math.min(4, s * 0.012));
    for (const d of store.state.devices) {
      const pts = this.world(d);
      const f = this.frameOf(d.id);
      for (let i = 0; i < pts.length; i++) {
        const [sx, sy] = toScreen(pts[i][0], pts[i][1]);
        const lit = f && (f[i * 3] | f[i * 3 + 1] | f[i * 3 + 2]);
        c.fillStyle = lit ? `rgb(${f[i * 3]},${f[i * 3 + 1]},${f[i * 3 + 2]})` : "#2e2935";
        c.beginPath(); c.arc(sx, sy, dot, 0, 2 * Math.PI); c.fill();
      }
      const g = this.geometry(d);
      const [cx, cy] = toScreen(g.position[0], g.position[1]);
      if (d.id === this.selected) {
        c.strokeStyle = "#ff7a30"; c.setLineDash([4, 3]);
        const xs = pts.map((p) => toScreen(p[0], p[1]));
        const minx = Math.min(...xs.map((p) => p[0])), maxx = Math.max(...xs.map((p) => p[0]));
        const miny = Math.min(...xs.map((p) => p[1])), maxy = Math.max(...xs.map((p) => p[1]));
        c.strokeRect(minx - 8, miny - 8, maxx - minx + 16, maxy - miny + 16);
        c.setLineDash([]);
      }
      c.fillStyle = d.id === this.selected ? "#ffb07a" : "#9a93a3";
      c.fillText(`${d.id} · ${g.position[2].toFixed(1)} m`, cx + 8, cy - 8);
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
    for (const d of store.state.devices) {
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
    c.fillStyle = "#6b6474";
    c.font = "11px system-ui";
    c.fillText("Ziehen = drehen, Mausrad = zoomen", 10, this.h - 10);
  }

  // ---------- Bedienung ----------

  hitTest(sx, sy) {
    const { toScreen } = this.topTransform();
    let best = null, bestD = 14;
    for (const d of store.state.devices) {
      for (const p of this.world(d)) {
        const [x, y] = toScreen(p[0], p[1]);
        const dist = Math.hypot(x - sx, y - sy);
        if (dist < bestD) { bestD = dist; best = d.id; }
      }
    }
    return best;
  }

  bind() {
    const cv = this.canvas;
    cv.addEventListener("pointerdown", (e) => {
      const rect = cv.getBoundingClientRect();
      const sx = e.clientX - rect.left, sy = e.clientY - rect.top;
      if (this.mode === "top") {
        const id = this.hitTest(sx, sy);
        this.selected = id;
        if (this.onSelect) this.onSelect(id);
        this.request();
        if (id && this.editable) {
          const d = store.state.devices.find((x) => x.id === id);
          this.drag = { kind: "move", id, start: this.topTransform().toWorld(sx, sy), pos: [...this.geometry(d).position] };
          cv.setPointerCapture(e.pointerId);
        }
      } else {
        this.drag = { kind: "orbit", x: e.clientX, y: e.clientY, yaw: this.cam.yaw, pitch: this.cam.pitch };
        cv.setPointerCapture(e.pointerId);
      }
    });
    cv.addEventListener("pointermove", (e) => {
      if (!this.drag) return;
      if (this.drag.kind === "orbit") {
        this.cam.yaw = this.drag.yaw - (e.clientX - this.drag.x) * 0.008;
        this.cam.pitch = Math.max(0.05, Math.min(1.45, this.drag.pitch + (e.clientY - this.drag.y) * 0.006));
        this.request();
        return;
      }
      const rect = cv.getBoundingClientRect();
      const [wx, wy] = this.topTransform().toWorld(e.clientX - rect.left, e.clientY - rect.top);
      const snap = e.shiftKey ? 0.01 : 0.05;
      const round = (v) => Math.round(v / snap) * snap;
      const pos = [round(this.drag.pos[0] + wx - this.drag.start[0]), round(this.drag.pos[1] + wy - this.drag.start[1]), this.drag.pos[2]];
      this.setOverride(this.drag.id, { position: pos.map((v) => +v.toFixed(3)) });
      if (this.onChange) this.onChange(this.drag.id);
    });
    const end = () => { this.drag = null; };
    cv.addEventListener("pointerup", end);
    cv.addEventListener("pointercancel", end);
    cv.addEventListener("wheel", (e) => {
      if (this.mode === "3d") {
        this.cam.zoom = Math.max(0.4, Math.min(4, this.cam.zoom * (e.deltaY < 0 ? 1.1 : 0.9)));
        this.request();
        e.preventDefault();
      } else if (this.editable && this.selected) {
        const d = store.state.devices.find((x) => x.id === this.selected);
        const rot = [...this.geometry(d).rotation];
        rot[2] = (((rot[2] + (e.deltaY < 0 ? 1 : -1) * (e.shiftKey ? 5 : 15)) % 360) + 360) % 360;
        this.setOverride(d.id, { rotation: rot });
        if (this.onChange) this.onChange(d.id);
        e.preventDefault();
      }
    }, { passive: false });
  }
}
