// Montage an Wand, Decke oder Boden: Position und Drehung berechnen.
// Muss zu geometry.py (wall_frame, mount_pose) passen; der Server rechnet beim Speichern dasselbe.
// Ohne Abhängigkeiten zur Oberfläche, damit es sich auch ohne Browser testen lässt.

const DEG = Math.PI / 180;

export const WALLS = ["wall1", "wall2", "wall3", "wall4"];

export function rotMatrix([rx, ry, rz]) {
  const [cx, sx, cy, sy, cz, sz] = [Math.cos(rx * DEG), Math.sin(rx * DEG), Math.cos(ry * DEG),
    Math.sin(ry * DEG), Math.cos(rz * DEG), Math.sin(rz * DEG)];
  // Rz · Ry · Rx ausmultipliziert
  return [
    [cz * cy, cz * sy * sx - sz * cx, cz * sy * cx + sz * sx],
    [sz * cy, sz * sy * sx + cz * cx, sz * sy * cx - cz * sx],
    [-sy, cy * sx, cy * cx],
  ];
}

export const apply = (R, [x, y, z]) => [
  R[0][0] * x + R[0][1] * y + R[0][2] * z,
  R[1][0] * x + R[1][1] * y + R[1][2] * z,
  R[2][0] * x + R[2][1] * y + R[2][2] * z,
];

// Wände in der Draufsicht im Uhrzeigersinn: 1 oben (y = Tiefe), 2 rechts, 3 unten, 4 links.
// start = linkes Ende von innen gesehen, along = Richtung nach rechts, normal = in den Raum.
export function wallFrame(surface, room) {
  const W = room.width_m, D = room.depth_m;
  return {
    wall1: { start: [0, D, 0], along: [1, 0, 0], normal: [0, -1, 0], length: W },
    wall2: { start: [W, D, 0], along: [0, -1, 0], normal: [-1, 0, 0], length: D },
    wall3: { start: [W, 0, 0], along: [-1, 0, 0], normal: [0, 1, 0], length: W },
    wall4: { start: [0, 0, 0], along: [0, 1, 0], normal: [1, 0, 0], length: D },
  }[surface];
}

const r4 = (v) => Math.round(v * 1e4) / 1e4 + 0;

// mount: {surface, along_m, height_m, angle, flip, offset_m}; local: Pixel relativ zur Mitte.
// position/rotation: bisherige Werte (Decke/Boden übernehmen x/y und die Drehung daraus).
export function mountPose(mount, local, room, position, rotation) {
  if (!mount || mount.surface === "free") return null;
  const off = mount.offset_m ?? 0.03;
  if (WALLS.includes(mount.surface)) {
    const f = wallFrame(mount.surface, room);
    const tilt = (mount.angle || 0) + (mount.flip ? 180 : 0);
    const rot = [0, -tilt, Math.atan2(f.along[1], f.along[0]) / DEG];
    const R = rotMatrix(rot);
    let back = 0;
    for (const p of local) {
      const q = apply(R, p);
      back = Math.max(back, -(q[0] * f.normal[0] + q[1] * f.normal[1]));
    }
    const a = mount.along_m ?? 0, d = off + back;
    const pos = [f.start[0] + f.along[0] * a + f.normal[0] * d,
      f.start[1] + f.along[1] * a + f.normal[1] * d, mount.height_m ?? 1.5];
    return { position: pos.map(r4), rotation: rot.map(r4) };
  }
  const rot = [0, 0, rotation[2] || 0];
  const R = rotMatrix(rot);
  const zs = local.map((p) => apply(R, p)[2]);
  const z = mount.surface === "ceiling"
    ? room.height_m - off - (zs.length ? Math.max(...zs) : 0)
    : off - (zs.length ? Math.min(...zs) : 0);
  return { position: [position[0], position[1], z].map(r4), rotation: rot.map(r4) };
}

// Lage eines Weltpunkts auf einer Wand: [ab linkem Ende, Höhe, Abstand von der Wand]
export function onWall(surface, room, p) {
  const f = wallFrame(surface, room);
  const v = [p[0] - f.start[0], p[1] - f.start[1]];
  return [v[0] * f.along[0] + v[1] * f.along[1], p[2], v[0] * f.normal[0] + v[1] * f.normal[1]];
}
