"""Montage an Wand, Decke und Boden: Position und Drehung werden daraus berechnet."""

import json
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest
from pydantic import ValidationError

from lichtsteuerung import geometry as G
from lichtsteuerung.models import Device, Room, Settings

S = Settings()   # Raum 6 × 4 × 2,6 m


def dev(shape="line", pixels=144, **geo):
    return Device(id="adegan-101", host="x", pixel_count=pixels, type="roehre", geometry={"shape": shape, **geo})


def world(d):
    return G.world_positions(G.place(d, S), S)


@pytest.mark.parametrize("wall, p1, pn", [
    # waagerecht, 1 m lang, Mitte 1 m ab dem linken Ende (von innen gesehen), 3 cm vor der Wand
    ("wall1", (0.5, 3.97, 1.5), (1.5, 3.97, 1.5)),     # oben in der Draufsicht (y = 4)
    ("wall2", (5.97, 3.5, 1.5), (5.97, 2.5, 1.5)),     # rechts (x = 6)
    ("wall3", (5.5, 0.03, 1.5), (4.5, 0.03, 1.5)),     # unten (y = 0)
    ("wall4", (0.03, 0.5, 1.5), (0.03, 1.5, 1.5)),     # links (x = 0)
])
def test_horizontal_on_each_wall_pixel1_left(wall, p1, pn):
    w = world(dev(length_m=1.0, mount={"surface": wall, "along_m": 1.0, "height_m": 1.5}))
    assert np.allclose(w[0], p1, atol=1e-3) and np.allclose(w[-1], pn, atol=1e-3)


def test_vertical_pixel1_bottom_and_flip():
    m = {"surface": "wall4", "along_m": 2.0, "height_m": 1.2, "angle": 90}
    w = world(dev(length_m=1.0, mount=m))
    assert np.allclose(w[0], (0.03, 2.0, 0.7), atol=1e-3) and np.allclose(w[-1], (0.03, 2.0, 1.7), atol=1e-3)
    w = world(dev(length_m=1.0, mount={**m, "flip": True}))
    assert w[0][2] == pytest.approx(1.7, abs=1e-3) and w[-1][2] == pytest.approx(0.7, abs=1e-3)


def test_angle_tilts_counterclockwise_seen_from_inside():
    w = world(dev(length_m=1.0, mount={"surface": "wall1", "along_m": 3.0, "height_m": 1.5, "angle": 45}))
    assert w[-1][0] > w[0][0] and w[-1][2] > w[0][2]     # nach rechts oben
    assert np.allclose(w[:, 1], 3.97, atol=1e-6)          # bleibt in der Wandebene


def test_matrix_lies_flat_on_wall():
    d = dev("matrix", pixels=64, width=8, height=8, spacing_m=0.1,
            mount={"surface": "wall2", "along_m": 2.0, "height_m": 1.5, "offset_m": 0.05})
    w = world(d)
    assert np.allclose(w[:, 0], 6 - 0.05, atol=1e-6)      # alle Pixel 5 cm vor der rechten Wand
    assert np.ptp(w[:, 1]) == pytest.approx(0.7) and np.ptp(w[:, 2]) == pytest.approx(0.7)


def test_cylinder_keeps_distance_with_its_back():
    d = dev("cylinder", pixels=50, radius_m=0.15, height_m=0.3,
            mount={"surface": "wall4", "along_m": 1.0, "height_m": 1.0, "offset_m": 0.02})
    w = world(d)
    assert w[:, 0].min() == pytest.approx(0.02, abs=0.01)   # hinterster Pixel 2 cm vor der Wand


def test_ceiling_and_floor():
    base = dict(length_m=1.0, position=(2.0, 1.5, 0.0), rotation=(10.0, 20.0, 30.0))
    d = G.place(dev(**base, mount={"surface": "ceiling", "offset_m": 0.05}), S)
    assert d.geometry.position == (2.0, 1.5, 2.55) and d.geometry.rotation == (0.0, 0.0, 30.0)
    # Hängender Topf: Oberkante 0,8 m unter der Decke
    pot = G.place(dev("cylinder", pixels=50, height_m=0.3, position=(1, 1, 0),
                      mount={"surface": "ceiling", "offset_m": 0.8}), S)
    assert G.world_positions(pot, S)[:, 2].max() == pytest.approx(2.6 - 0.8, abs=1e-3)
    d = G.place(dev(**base, mount={"surface": "floor"}), S)
    assert d.geometry.position[2] == pytest.approx(0.03)


def test_free_and_unchanged_stay_same_object():
    d = dev(position=(1, 2, 3), rotation=(4, 5, 6))
    assert G.place(d, S) is d
    m = G.place(dev(length_m=1.0, mount={"surface": "wall1"}), S)
    assert G.place(m, S) is m


def test_wall_names_validated():
    assert Room().wall_names == ("Wand 1", "Wand 2", "Wand 3", "Wand 4")
    assert Room(wall_names=[" Pult ", "Tür", "Bühne", "Fenster"]).wall_names[0] == "Pult"
    with pytest.raises(ValidationError):
        Room(wall_names=["a", "b", "c"])
    with pytest.raises(ValidationError):
        Room(wall_names=["a", "", "c", "d"])


# ---------- Browser und Server rechnen gleich ----------

CASES = [
    ("line", {"length_m": 1.0}, {"surface": "wall1", "along_m": 1.3, "height_m": 1.1, "angle": 30}),
    ("line", {"length_m": 0.8}, {"surface": "wall2", "along_m": 0.5, "height_m": 2.0, "angle": 90, "flip": True}),
    ("matrix", {"width": 6, "height": 4, "spacing_m": 0.1}, {"surface": "wall3", "along_m": 2.0, "height_m": 1.5}),
    ("cylinder", {"radius_m": 0.12, "height_m": 0.3}, {"surface": "wall4", "along_m": 3.0, "height_m": 0.9, "offset_m": 0.1}),
    ("cylinder", {"radius_m": 0.12, "height_m": 0.3}, {"surface": "ceiling", "offset_m": 0.6}),
    ("point", {}, {"surface": "floor", "offset_m": 0.0}),
]


@pytest.mark.skipif(not shutil.which("node"), reason="node nicht installiert")
def test_js_matches_python(tmp_path):
    src = Path(__file__).parents[1] / "lichtsteuerung" / "static" / "js" / "mount.js"
    shutil.copy(src, tmp_path / "mount.mjs")
    inputs, expected = [], []
    for shape, extra, mount in CASES:
        full = {"along_m": 1.0, "height_m": 1.5, "angle": 0.0, "flip": False, "offset_m": 0.03, **mount}
        d = dev(shape, pixels=24, position=(2.0, 1.0, 0.0), rotation=(0.0, 0.0, 25.0), mount=full, **extra)
        local, _ = G.local_layout(d, S)
        inputs.append({"mount": full, "local": local.tolist()})
        expected.append(G.mount_pose(d, S))
    script = tmp_path / "run.mjs"
    script.write_text(
        "import { mountPose } from './mount.mjs';\n"
        f"const room = {json.dumps(S.room.model_dump(mode='json'))};\n"
        f"const cases = {json.dumps(inputs)};\n"
        "console.log(JSON.stringify(cases.map((c) => mountPose(c.mount, c.local, room, [2, 1, 0], [0, 0, 25]))));\n")
    out = json.loads(subprocess.run(["node", str(script)], capture_output=True, text=True, check=True).stdout)
    for (pos, rot), js in zip(expected, out):
        assert np.allclose(js["position"], pos, atol=1e-3), (js, pos)
        assert np.allclose(js["rotation"], rot, atol=1e-3), (js, rot)
