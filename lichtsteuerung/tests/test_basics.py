import json
import os
import shutil
import subprocess

import numpy as np
import pytest

from lichtsteuerung import ddp, power, testeffects
from lichtsteuerung.datastore import DataError, DataStore
from lichtsteuerung.models import Device, Psu, Settings
from lichtsteuerung.naming import parse_hostname, suggest_device


# ---------- DDP ----------

def test_ddp_single_packet():
    rgb = bytes(range(6))  # 2 Pixel
    [pkt] = ddp.build_packets(rgb, seq=3)
    assert pkt[:10] == bytes([0x41, 3, 0x0B, 0x01, 0, 0, 0, 0, 0, 6])
    assert pkt[10:] == rgb


def test_ddp_split_large_frame():
    rgb = bytes(600 * 3)  # 600 Pixel → 1440 + 360 Byte
    pkts = ddp.build_packets(rgb, seq=1)
    assert len(pkts) == 2
    h1, h2 = ddp.parse_header(pkts[0]), ddp.parse_header(pkts[1])
    assert (h1["offset"], h1["length"], h1["push"]) == (0, 1440, False)
    assert (h2["offset"], h2["length"], h2["push"]) == (1440, 360, True)


def test_ddp_rejects_partial_pixel():
    with pytest.raises(ValueError):
        ddp.build_packets(b"\x00\x01")


# ---------- Namensschema ----------

@pytest.mark.parametrize("name,expected", [
    ("adegan-101", (1, 1)),
    ("Adegan-208.local.", (2, 8)),
    ("adegan-305._wled._tcp.local.", (3, 5)),
    ("adegan-1001", None),
    ("wled-abc123", None),
    ("adegan-10", None),
])
def test_parse_hostname(name, expected):
    p = parse_hostname(name)
    assert (p.digit, p.number) == expected if expected else p is None


def test_suggest_device_tube_defaults():
    d = suggest_device(names=["adegan-103.local.", "WLED"], host="10.0.0.13", settings=Settings())
    assert d.id == "adegan-103" and d.type == "roehre" and d.pixel_count == 144
    assert d.geometry.shape == "line" and d.name == "Röhre 03" and d.current_limit_a is None


def test_suggest_device_prefers_reported_led_count():
    d = suggest_device(names=["adegan-201"], host="10.0.0.21", settings=Settings(),
                       info={"leds": {"count": 24}})
    assert d.type == "fackel" and d.pixel_count == 24


def test_suggest_foreign_device_uses_wled_values():
    """Leihgerät ohne Namensschema: Werte kommen aus WLED selbst."""
    info = {"name": "Bar links", "mac": "aabbccddeeff",
            "leds": {"count": 256, "maxpwr": 5000, "matrix": {"w": 16, "h": 16}}}
    d = suggest_device(names=["wled-1a2b3c._wled._tcp.local."], host="10.0.0.50",
                       settings=Settings(), info=info)
    assert d.id == "wled-1a2b3c" and d.type is None and d.name == "Bar links"
    assert d.pixel_count == 256 and d.current_limit_a == 5.0
    assert (d.geometry.shape, d.geometry.width, d.geometry.height) == ("matrix", 16, 16)


def test_suggest_foreign_device_from_scan_without_mdns():
    d = suggest_device(names=["Strip Küche"], host="10.0.0.51", settings=Settings(),
                       info={"name": "Strip Küche", "leds": {"count": 60, "maxpwr": 0}})
    assert d.id == "strip-kueche" and d.current_limit_a is None and d.geometry.shape == "line"


def test_naming_scheme_can_be_disabled():
    s = Settings.model_validate({"naming": {"enabled": False}})
    d = suggest_device(names=["adegan-101"], host="10.0.0.11", settings=s)
    assert d.type is None and d.id == "adegan-101"


def test_device_type_digits_unique():
    with pytest.raises(ValueError):
        Settings.model_validate({"device_types": {"a": {"name": "A", "digit": 1},
                                                  "b": {"name": "B", "digit": 1}}})


# ---------- Strombegrenzung ----------

def _settings():
    return Settings()


def test_power_device_limit_full_white():
    s = _settings()
    dev = Device(id="adegan-101", host="x", pixel_count=144, type="roehre")
    frames = {dev.id: np.ones((144, 3), np.float32)}
    rep = power.apply_limits(frames, [dev], [], s)
    # ungebremst: 144 × 60 mA + 144 × 1 mA Ruhestrom
    assert rep.device_raw_ma[dev.id] == pytest.approx(144 * 61)
    assert rep.device_ma[dev.id] == pytest.approx(4000, rel=1e-6)
    idle, color = power.estimate_ma(frames[dev.id], 20, 1)
    assert idle + color == pytest.approx(4000, rel=1e-4)
    # Farbe bleibt erhalten: alle Kanäle gleich stark gesenkt
    assert np.allclose(frames[dev.id], frames[dev.id][0, 0])


def test_power_no_limit_below_threshold():
    s = _settings()
    dev = Device(id="a", host="x", pixel_count=144, type="roehre")
    f = np.zeros((144, 3), np.float32)
    f[:, 0] = 1.0  # volles Rot ≈ 2,9 A
    frames = {"a": f.copy()}
    rep = power.apply_limits(frames, [dev], [], s)
    assert rep.device_factor["a"] == 1.0
    assert np.array_equal(frames["a"], f)


def test_power_psu_group_shared_budget():
    s = _settings()
    psu = Psu(id="nt-01", rated_current_a=10, budget_factor=0.8)  # 8 A
    devs = [Device(id=f"d{i}", host="x", pixel_count=144, type="roehre", psu="nt-01") for i in range(3)]
    frames = {d.id: np.ones((144, 3), np.float32) for d in devs}
    rep = power.apply_limits(frames, devs, [psu], s)
    assert rep.psu_ma["nt-01"] == pytest.approx(8000, rel=1e-6)
    assert rep.psu_factor["nt-01"] < 1.0
    for d in devs:
        assert rep.device_ma[d.id] <= 4000 + 1e-6
    # alle Geräte am Netzteil gleich gedimmt
    assert len({round(rep.device_factor[d.id], 6) for d in devs}) == 1


def test_power_device_override_beats_type():
    s = _settings()
    dev = Device(id="a", host="x", pixel_count=144, type="roehre", current_limit_a=2.0)
    frames = {"a": np.ones((144, 3), np.float32)}
    rep = power.apply_limits(frames, [dev], [], s)
    assert rep.device_ma["a"] == pytest.approx(2000, rel=1e-6)


# ---------- Testeffekte ----------

@pytest.mark.parametrize("effect_id", list(testeffects.EFFECTS))
def test_effects_shape_and_range(effect_id):
    e = testeffects.create(effect_id)
    for n in (1, 7, 144):
        out = e.render(1.234, n)
        assert out.shape == (n, 3)
        assert out.min() >= 0.0 and out.max() <= 1.0


def test_effect_param_validation():
    e = testeffects.create("chase", {"width": 9999, "speed": "12"})
    assert e.values["width"] == 200 and e.values["speed"] == 12.0
    with pytest.raises(ValueError):
        testeffects.create("solid", {"color": "rot"})
    with pytest.raises(ValueError):
        testeffects.create("gibtsnicht")


def test_gradient_direction():
    out = testeffects.create("gradient", {"brightness": 1.0}).render(0, 10)
    assert out[0, 0] == pytest.approx(1.0) and out[0, 2] == pytest.approx(0.0)
    assert out[-1, 2] == pytest.approx(1.0) and out[-1, 0] == pytest.approx(0.0)


# ---------- Datenordner ----------

def test_datastore_roundtrip_and_git(tmp_path):
    store = DataStore(tmp_path / "daten")
    assert store.load_devices() == []
    dev = Device(id="adegan-101", host="10.0.0.11", pixel_count=144, type="roehre")
    store.save_devices([dev], "Test-Commit")
    assert DataStore(tmp_path / "daten").load_devices() == [dev]
    if store.git_enabled:
        log = subprocess.run(["git", "log", "--format=%s"], cwd=store.path, capture_output=True, text=True).stdout
        assert "Test-Commit" in log
        ignored = (store.path / ".gitignore").read_text()
        assert "runtime.json" in ignored


def test_datastore_reports_broken_file(tmp_path):
    store = DataStore(tmp_path, use_git=False)
    (tmp_path / "devices.json").write_text('{"devices": [{"id": "x"}]}')
    with pytest.raises(DataError, match="ungültige Werte"):
        store.load_devices()
    (tmp_path / "devices.json").write_text("{kaputt")
    with pytest.raises(DataError, match="kein gültiges JSON"):
        store.load_devices()


def test_settings_reject_typos(tmp_path):
    store = DataStore(tmp_path, use_git=False)
    (tmp_path / "settings.json").write_text(json.dumps({"fsp": 50}))
    with pytest.raises(DataError):
        store.load_settings()


def test_datastore_inside_existing_repo_commits_only_data(tmp_path):
    """Datenordner im proberaum-Repo: Commits enthalten nur Dateien aus dem Datenordner."""
    if not shutil.which("git"):
        pytest.skip("git fehlt")
    repo = tmp_path / "proberaum"
    repo.mkdir()
    git = lambda *a: subprocess.run(["git", *a], cwd=repo, capture_output=True, text=True,
                                    env={**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
                                         "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"})
    git("init", "-q")
    (repo / "code.py").write_text("print('halb fertig')\n")
    git("add", "code.py")  # fremde, bereits vorgemerkte Änderung

    store = DataStore(repo / "lichtsteuerung" / "daten")
    assert not (repo / "lichtsteuerung" / "daten" / ".git").exists()  # kein verschachteltes Repo
    store.save_devices([Device(id="a", host="1.2.3.4", pixel_count=3)], "Gerät a")

    committed = git("log", "--name-only", "--format=").stdout.split()
    assert "lichtsteuerung/daten/devices.json" in committed
    assert "code.py" not in committed
    assert "code.py" in git("diff", "--cached", "--name-only").stdout  # bleibt vorgemerkt
