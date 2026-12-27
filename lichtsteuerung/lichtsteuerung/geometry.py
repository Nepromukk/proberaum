"""Raum-Geometrie: wo jeder Pixel im Raum sitzt.

Jedes Gerät hat eine Form (Linie, Punkt, Fläche, Zylinder) mit Pixeln in lokalen
Koordinaten, zentriert um den Nullpunkt. Position und Drehung setzen es in den Raum.
Die Oberfläche bekommt die lokalen Koordinaten und rechnet Verschieben/Drehen selbst,
damit das Positionieren flüssig ist. Drehung: R = Rz · Ry · Rx (Grad), Welt = R · lokal + Position.

u (0..1) ist die Position entlang des Geräts, mit der die Effekte rechnen:
Linie/Punkt: Pixelreihenfolge, Zylinder: von oben nach unten, Fläche: Zeile von oben nach unten.

Montage (models.Mount): Hängt ein Gerät an einer Wand, an der Decke oder am Boden, berechnet
mount_pose() Position und Drehung daraus. Ändern sich die Raummaße, bleibt es so an seiner Fläche.
static/js/mount.js rechnet dasselbe für die Vorschau beim Ziehen und muss dazu passen.

Reihenfolge (room_chain): für Effekte über mehrere Geräte, z. B. alle hintereinander wie ein langes Gerät.
"""

from __future__ import annotations

import math

import numpy as np

from .models import Device, Geometry, Room, Settings, device_type

LEDS_PER_M_DEFAULT = 60.0


def rotation_matrix(rot_deg: tuple[float, float, float]) -> np.ndarray:
    rx, ry, rz = (math.radians(a) for a in rot_deg)
    cx, sx, cy, sy, cz, sz = math.cos(rx), math.sin(rx), math.cos(ry), math.sin(ry), math.cos(rz), math.sin(rz)
    Rx = np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]])
    Ry = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]])
    Rz = np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]])
    return Rz @ Ry @ Rx


def matrix_size(g: Geometry, n: int) -> tuple[int, int]:
    w = g.width or (g.height and math.ceil(n / g.height)) or math.ceil(math.sqrt(n))
    h = g.height or math.ceil(n / w)
    return int(w), int(h)


def local_layout(device: Device, settings: Settings | None = None) -> tuple[np.ndarray, np.ndarray]:
    """(Positionen (n, 3) in Metern relativ zum Gerätemittelpunkt, u (n,))."""
    g = device.geometry
    n = device.pixel_count
    i = np.arange(n, dtype=np.float64)
    t = i / max(n - 1, 1)
    pos = np.zeros((n, 3))

    if g.shape == "line":
        dtype = device_type(device, settings) if settings else None
        length = g.length_m or (dtype.length_m if dtype else None) or n / LEDS_PER_M_DEFAULT
        pos[:, 0] = (t - 0.5) * length
        u = t
    elif g.shape == "matrix":
        w, h = matrix_size(g, n)
        sp = g.spacing_m or 0.1
        row = np.floor(i / w)
        col = i % w
        if g.serpentine:
            col = np.where(row % 2 == 1, w - 1 - col, col)
        pos[:, 0] = (col - (w - 1) / 2) * sp
        pos[:, 2] = ((h - 1) / 2 - row) * sp
        u = row / max(h - 1, 1)
    elif g.shape == "cylinder":
        r = g.radius_m or 0.12
        height = g.height_m or 0.3
        turns = g.turns or max(1.0, n / 10)
        a = 2 * math.pi * turns * t
        pos[:, 0] = r * np.cos(a)
        pos[:, 1] = r * np.sin(a)
        pos[:, 2] = height / 2 - t * height
        u = t
    else:  # point: kleine Spirale, z. B. Fackel
        a = i * math.radians(137.5)
        pos[:, 0] = 0.04 * np.cos(a)
        pos[:, 1] = 0.04 * np.sin(a)
        pos[:, 2] = (t - 0.5) * 0.12
        u = t
    return pos, u.astype(np.float32)


def world_positions(device: Device, settings: Settings | None = None) -> np.ndarray:
    local, _ = local_layout(device, settings)
    R = rotation_matrix(device.geometry.rotation)
    return local @ R.T + np.array(device.geometry.position)


WALLS = ("wall1", "wall2", "wall3", "wall4")


def wall_frame(surface: str, room: Room) -> tuple[np.ndarray, np.ndarray, np.ndarray, float]:
    """(linkes Ende von innen gesehen, Richtung nach rechts, Normale in den Raum, Länge) einer Wand.
    Wände in der Draufsicht im Uhrzeigersinn: 1 oben (y = Tiefe), 2 rechts, 3 unten, 4 links."""
    W, D = room.width_m, room.depth_m
    start, along, normal, length = {
        "wall1": ((0, D), (1, 0), (0, -1), W),
        "wall2": ((W, D), (0, -1), (-1, 0), D),
        "wall3": ((W, 0), (-1, 0), (0, 1), W),
        "wall4": ((0, 0), (0, 1), (1, 0), D),
    }[surface]
    return (np.array([*start, 0.0], dtype=float), np.array([*along, 0.0], dtype=float),
            np.array([*normal, 0.0], dtype=float), float(length))


def mount_pose(device: Device, settings: Settings) -> tuple[tuple[float, float, float], tuple[float, float, float]] | None:
    """Position und Drehung aus der Montage, None bei freier Lage."""
    g = device.geometry
    m = g.mount
    if m is None or m.surface == "free":
        return None
    room = settings.room
    local, _ = local_layout(device, settings)
    if m.surface in WALLS:
        start, along, normal, _ = wall_frame(m.surface, room)
        tilt = m.angle + (180.0 if m.flip else 0.0)
        rot = (0.0, -tilt, math.degrees(math.atan2(along[1], along[0])))
        pts = local @ rotation_matrix(rot).T
        back = max(0.0, float(-(pts @ normal).min())) if len(pts) else 0.0   # Tiefe hinter der Mitte (Zylinder)
        pos = start + along * m.along_m + normal * (m.offset_m + back) + np.array([0.0, 0.0, m.height_m])
    else:
        rot = (0.0, 0.0, float(g.rotation[2]))
        pts = local @ rotation_matrix(rot).T
        if m.surface == "ceiling":
            z = room.height_m - m.offset_m - (float(pts[:, 2].max()) if len(pts) else 0.0)
        else:
            z = m.offset_m - (float(pts[:, 2].min()) if len(pts) else 0.0)
        pos = np.array([g.position[0], g.position[1], z])
    r4 = lambda v: round(float(v), 4) + 0.0   # + 0.0 macht aus -0.0 eine 0.0
    return (r4(pos[0]), r4(pos[1]), r4(pos[2])), (r4(rot[0]), r4(rot[1]), r4(rot[2]))


def place(device: Device, settings: Settings) -> Device:
    """Gerät mit Position/Drehung aus seiner Montage (unverändert, wenn frei oder schon passend)."""
    pose = mount_pose(device, settings)
    if pose is None or (tuple(device.geometry.position), tuple(device.geometry.rotation)) == pose:
        return device
    g = device.geometry.model_copy(update={"position": pose[0], "rotation": pose[1]})
    return device.model_copy(update={"geometry": g})


# ---------- Reihenfolge der Geräte im Raum ----------

SAME_SPOT_M = 0.01   # so viel näher muss ein Ende liegen, damit es als das nähere gilt


def ends(device: Device, settings: Settings) -> tuple[np.ndarray, np.ndarray]:
    """Erstes und letztes Pixel im Raum."""
    pts = world_positions(device, settings)
    return pts[0], pts[-1]


def run_length(device: Device, settings: Settings) -> float:
    """Länge in Metern entlang u: Linie der Länge nach, sonst von oben nach unten."""
    local, _ = local_layout(device, settings)
    return max(float(np.ptp(local[:, 0 if device.geometry.shape == "line" else 2])), 0.02)


def _placed(d: Device) -> bool:
    m = d.geometry.mount
    return (m is not None and m.surface != "free") or any(abs(c) > 1e-6 for c in d.geometry.position)


def _room_order(devices: list[Device], room: Room) -> list[Device]:
    """Erst die Wände im Uhrzeigersinn (Start hinter der größten Lücke), dann Decke, Boden und frei Hängendes
    entlang der Richtung, in der es am weitesten auseinanderliegt, zuletzt Geräte ohne Platz im Raum."""
    around = {"wall1": 0.0, "wall2": room.width_m, "wall3": room.width_m + room.depth_m,
              "wall4": 2 * room.width_m + room.depth_m}
    walls: list[tuple[float, float, Device]] = []
    free: list[Device] = []
    for d in devices:
        m = d.geometry.mount
        if m is not None and m.surface in around:
            walls.append((around[m.surface] + m.along_m, -m.height_m, d))
        elif _placed(d):
            free.append(d)
    walls.sort(key=lambda w: w[:2])
    if len(walls) > 1:
        total = 2 * (room.width_m + room.depth_m)
        gaps = [(walls[i][0] - walls[i - 1][0]) % total for i in range(len(walls))]   # Lücke vor jedem Gerät
        first = max(range(len(walls)), key=lambda i: (gaps[i] > gaps[0] + SAME_SPOT_M, gaps[i]))
        walls = walls[first:] + walls[:first]
    if len(free) > 1:
        pos = np.array([d.geometry.position for d in free])
        axes = np.argsort(-np.ptp(pos, axis=0), kind="stable")
        # In der Höhe von oben nach unten, sonst mit der Achse
        key = pos[:, axes] * np.where(axes == 2, -1.0, 1.0)
        free = [free[i] for i in sorted(range(len(free)), key=lambda i: tuple(np.round(key[i], 3)))]
    done = {d.id for d in (*(w[2] for w in walls), *free)}
    return [w[2] for w in walls] + free + [d for d in devices if d.id not in done]


def room_chain(devices: list[Device], settings: Settings) -> list[tuple[Device, bool]]:
    """Geräte in der Reihenfolge für Effekte über mehrere Geräte, je mit „letztes Pixel zuerst“.

    Was in settings.chain steht, gilt wie eingestellt. Der Rest kommt aus der Lage im Raum dahinter und läuft
    jeweils an dem Ende los, das näher am vorigen Gerät liegt (Röhren nebeneinander also im Zickzack)."""
    by_id = {d.id: d for d in devices}
    fixed = {c.id: c.reverse for c in settings.chain if c.id in by_id}
    order = [by_id[i] for i in fixed] + _room_order([d for d in devices if d.id not in fixed], settings.room)
    out: list[tuple[Device, bool]] = []
    last: np.ndarray | None = None
    dist = lambda a, b: float(np.linalg.norm(a - b))
    for k, d in enumerate(order):
        a, b = ends(d, settings)
        if d.id in fixed:
            rev = fixed[d.id]
        elif last is not None:
            rev = dist(b, last) < dist(a, last) - SAME_SPOT_M
        elif len(order) > 1:   # das erste läuft auf das zweite zu
            nxt = np.array(order[k + 1].geometry.position)
            rev = dist(a, nxt) < dist(b, nxt) - SAME_SPOT_M
        else:
            rev = False
        out.append((d, rev))
        last = a if rev else b
    return out


def way(device: Device, reverse: bool, settings: Settings) -> str:
    """Laufrichtung in Worten, z. B. „von unten nach oben“. Leer, wenn es keine deutliche gibt."""
    a, b = ends(device, settings)
    v = (a - b) if reverse else (b - a)
    if device.geometry.shape not in ("line", "cylinder") or float(np.linalg.norm(v)) < 0.05:
        return ""
    if abs(v[2]) >= max(abs(v[0]), abs(v[1])):
        return "von unten nach oben" if v[2] > 0 else "von oben nach unten"
    m = device.geometry.mount
    if m is not None and m.surface in WALLS:
        _, along, _, _ = wall_frame(m.surface, settings.room)
        return "von links nach rechts" if float(v @ along) > 0 else "von rechts nach links"
    if abs(v[0]) >= abs(v[1]):
        return "in der Draufsicht nach rechts" if v[0] > 0 else "in der Draufsicht nach links"
    return "in der Draufsicht nach oben" if v[1] > 0 else "in der Draufsicht nach unten"
