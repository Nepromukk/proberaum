import json
import os
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest

from lichtsteuerung import ddp, power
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


# ---------- Datenordner ----------

def test_datastore_roundtrip_and_git(tmp_path):
    store = DataStore(tmp_path / "daten")
    assert store.load_devices() == []
    dev = Device(id="adegan-101", host="10.0.0.11", pixel_count=144, type="roehre")
    store.save_devices([dev], "Test-Commit")
    assert DataStore(tmp_path / "daten").load_devices() == [dev]
    if store.git_enabled:
        # Neues DataStore-Objekt hat beim Start das Liegengebliebene committet
        log = subprocess.run(["git", "log", "--format=%B"], cwd=store.path, capture_output=True, text=True).stdout
        assert "beim Start" in log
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
    assert "devices.json" not in git("log", "--name-only", "--format=").stdout   # erst beim Beenden
    assert store.sync()["committed"]

    committed = git("log", "--name-only", "--format=").stdout.split()
    assert "lichtsteuerung/daten/devices.json" in committed
    assert "code.py" not in committed
    assert "code.py" in git("diff", "--cached", "--name-only").stdout  # bleibt vorgemerkt


def test_ddp_socket_asks_for_wifi_priority():
    import socket
    import sys
    from lichtsteuerung.ddp import TOS_CS6, DdpSender
    sender = DdpSender()
    try:
        if sys.platform.startswith("linux"):
            assert sender.sock.getsockopt(socket.IPPROTO_IP, socket.IP_TOS) == TOS_CS6
    finally:
        sender.close()


def test_netcheck_rating_and_suggestion():
    from lichtsteuerung import netcheck
    good = netcheck.summarize([3.0, 4.0, 3.5, 5.0] * 5, 0, 20)
    assert good["rating"] == "gut" and good["median_ms"] == 1.9 and not good["hint"]
    sleepy = netcheck.summarize([60.0, 210.0, 120.0, 90.0] * 5, 0, 20)
    assert sleepy["rating"] == "schlecht" and "Schlafmodus" in sleepy["hint"]
    spiky = netcheck.summarize([4.0] * 16 + [40.0] * 4, 0, 20)
    assert spiky["rating"] == "mittel" and "Ausreißer" in spiky["hint"]
    assert not netcheck.summarize([], 20, 20)["ok"]
    # langsamstes Gerät + ESP + LED-Ausgabe bis zur Mitte (144 px × 30 µs / 2 ≈ 2 ms)
    assert netcheck.suggest_lookahead_ms({"a": good, "b": {"ok": True, "median_ms": 6.0}},
                                         {"a": 144, "b": 144}) == 10
    assert netcheck.suggest_lookahead_ms({"a": {"ok": False}}, {}) is None


def test_netcheck_measures_tcp_round_trip():
    import socket
    import threading
    from lichtsteuerung import netcheck
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(32)
    port = srv.getsockname()[1]

    def accept():
        while True:
            try:
                c, _ = srv.accept()
                c.close()
            except OSError:
                return
    threading.Thread(target=accept, daemon=True).start()
    r = netcheck.measure("127.0.0.1", port, count=5, interval=0.01)
    srv.close()
    assert r["ok"] and r["lost"] == 0 and r["median_ms"] < 5 and r["rating"] == "gut"


# ---------- Git: Sichern beim Beenden, Hochladen ----------

def _git(cwd, *a):
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}
    return subprocess.run(["git", *a], cwd=cwd, capture_output=True, text=True, env=env)


@pytest.fixture
def repo_with_remote(tmp_path):
    """proberaum-Klon mit eigenem „GitHub“ (leeres Repo im Ordner)."""
    if not shutil.which("git"):
        pytest.skip("git fehlt")
    remote = tmp_path / "github.git"
    _git(tmp_path, "init", "-q", "--bare", "-b", "main", str(remote))
    seed = tmp_path / "seed"
    _git(tmp_path, "clone", "-q", str(remote), str(seed))
    (seed / "README.md").write_text("x\n")
    _git(seed, "add", "README.md")
    _git(seed, "commit", "-q", "-m", "Start")
    _git(seed, "push", "-q", "origin", "HEAD:main")
    clone = tmp_path / "proberaum"
    _git(tmp_path, "clone", "-q", str(remote), str(clone))
    return remote, seed, clone


def test_sync_commits_once_with_summary_and_pushes(repo_with_remote):
    remote, seed, clone = repo_with_remote
    store = DataStore(clone / "lichtsteuerung" / "daten")
    store.save_devices([Device(id="a", host="1.2.3.4", pixel_count=3)], "Gerät a")
    store.save_devices([Device(id="b", host="1.2.3.5", pixel_count=3)], "Gerät b")
    before = _git(clone, "rev-list", "--count", "HEAD").stdout.strip()
    r = store.sync(push=True)
    assert r["committed"] and r["pushed"] is True and not r["error"]
    assert int(_git(clone, "rev-list", "--count", "HEAD").stdout) == int(before) + 1   # ein Commit
    body = _git(clone, "log", "-1", "--format=%B").stdout
    assert "Gerät a" in body and "Gerät b" in body
    assert _git(remote, "log", "-1", "--format=%s", "main").stdout.startswith("Daten gesichert")
    again = store.sync(push=True)
    assert not again["committed"] and again["pushed"] is None   # nichts Neues


def test_push_rejected_when_github_is_ahead(repo_with_remote):
    remote, seed, clone = repo_with_remote
    store = DataStore(clone / "lichtsteuerung" / "daten")
    (seed / "neu.txt").write_text("y\n")
    _git(seed, "add", "neu.txt")
    _git(seed, "commit", "-q", "-m", "Neuer Code")
    _git(seed, "push", "-q", "origin", "HEAD:main")
    store.save_devices([Device(id="a", host="1.2.3.4", pixel_count=3)], "Gerät a")
    r = store.sync(push=True)
    assert r["committed"] and r["pushed"] is False and "neuerer Stand" in r["push_error"]


def test_unfinished_merge_is_reported_instead_of_failing(repo_with_remote):
    _, _, clone = repo_with_remote
    store = DataStore(clone / "lichtsteuerung" / "daten")
    head = _git(clone, "rev-parse", "HEAD").stdout.strip()
    (clone / ".git" / "MERGE_HEAD").write_text(head + "\n")
    store.save_devices([Device(id="a", host="1.2.3.4", pixel_count=3)], "Gerät a")
    assert "unfertigen Merge" in store.git_problem()
    r = store.sync()
    assert not r["committed"] and "git merge --abort" in r["error"]
    assert DataStore(clone / "lichtsteuerung" / "daten").load_devices()[0].id == "a"   # Datei ist gespeichert


# ---------- Einstellungen nur für diesen Rechner ----------

def test_machine_settings_stay_local_and_migrate(tmp_path):
    import json
    data = tmp_path / "daten"
    data.mkdir()
    # alte settings.json mit Rechner-Werten drin (vor der Aufteilung bzw. frisch vom anderen Rechner gepullt)
    old = Settings().model_dump(mode="json")
    old["audio"]["input_device"] = "MOTU M2"
    old["audio"]["latency_comp_ms"] = 42
    old["web"]["port"] = 8081
    old["fps"] = 50
    (data / "settings.json").write_text(json.dumps(old), encoding="utf-8")
    store = DataStore(data, use_git=False)
    s = store.load_settings()
    assert s.audio.input_device == "MOTU M2" and s.web.port == 8081 and s.fps == 50
    shared = json.loads((data / "settings.json").read_text(encoding="utf-8"))
    local = json.loads((data / "local-settings.json").read_text(encoding="utf-8"))
    assert "input_device" not in shared["audio"] and "port" not in shared["web"] and shared["fps"] == 50
    assert local["audio"]["input_device"] == "MOTU M2" and local["audio"]["latency_comp_ms"] == 42

    # Der andere Rechner schiebt seine Werte per git pull wieder in settings.json: die lokalen gewinnen
    other = dict(shared)
    other["audio"] = {**shared["audio"], "input_device": "Realtek", "gain_db": 6}
    other["fps"] = 30
    (data / "settings.json").write_text(json.dumps(other), encoding="utf-8")
    s = DataStore(data, use_git=False).load_settings()
    assert s.audio.input_device == "MOTU M2" and s.audio.gain_db == 0 and s.fps == 30
    assert "input_device" not in json.loads((data / "settings.json").read_text(encoding="utf-8"))["audio"]

    # Speichern teilt wieder auf
    s.audio.input_device = "Focusrite"
    s.room.width_m = 7
    store.save_settings(s)
    assert json.loads((data / "local-settings.json").read_text(encoding="utf-8"))["audio"]["input_device"] == "Focusrite"
    assert json.loads((data / "settings.json").read_text(encoding="utf-8"))["room"]["width_m"] == 7


def test_local_settings_are_git_ignored(tmp_path):
    if not shutil.which("git"):
        pytest.skip("git fehlt")
    store = DataStore(tmp_path / "daten")
    store.load_settings()
    assert "local-settings.json" in (store.path / ".gitignore").read_text(encoding="utf-8")
    store.sync()
    tracked = subprocess.run(["git", "ls-files"], cwd=store.path, capture_output=True, text=True).stdout
    assert "settings.json" in tracked and "local-settings.json" not in tracked


# ---------- Kaputte Rechner-Einstellungen ----------

def _local_setup(tmp_path, device="MOTU M2"):
    data = tmp_path / "daten"
    store = DataStore(data, use_git=False)
    s = store.load_settings()
    s.audio.input_device = device
    s.web.port = 8081
    s.fps = 50
    store.save_settings(s)
    return data


@pytest.mark.parametrize("content", [b"", b"\x00" * 300, b"{\"audio\": {\"input_dev", b"[1, 2]"])
def test_broken_local_settings_restored_from_backup(tmp_path, content):
    """Leere, genullte (Absturz von Windows) oder abgeschnittene local-settings.json: Start klappt mit der Kopie."""
    data = _local_setup(tmp_path)
    assert json.loads((data / "local-settings.backup.json").read_text(encoding="utf-8"))["audio"]["input_device"] == "MOTU M2"
    (data / "local-settings.json").write_bytes(content)
    store = DataStore(data, use_git=False)
    s = store.load_settings()
    assert s.audio.input_device == "MOTU M2" and s.web.port == 8081 and s.fps == 50
    aside = list(data.glob("local-settings.kaputt-*.json"))
    assert len(aside) == 1 and aside[0].read_bytes() == content
    assert json.loads((data / "local-settings.json").read_text(encoding="utf-8"))["audio"]["input_device"] == "MOTU M2"
    assert "Sicherungskopie" in store.data_problem and aside[0].name in store.data_problem
    # Beim nächsten Start ist alles wieder normal
    again = DataStore(data, use_git=False)
    assert again.load_settings().audio.input_device == "MOTU M2" and again.data_problem is None


def test_broken_local_settings_without_backup_start_with_defaults(tmp_path):
    """Genau der Fall aus v0.43.0: leere Datei, noch keine Kopie. Start mit Standardwerten statt Abbruch."""
    data = _local_setup(tmp_path)
    (data / "local-settings.backup.json").unlink()
    (data / "local-settings.json").write_text("", encoding="utf-8")
    store = DataStore(data, use_git=False)
    s = store.load_settings()
    assert s.audio.input_device is None and s.web.port == Settings().web.port
    assert s.fps == 50   # gemeinsame Einstellungen bleiben
    assert "Standard" in store.data_problem and "Datei leer" in store.data_problem
    assert json.loads((data / "local-settings.json").read_text(encoding="utf-8")) == {}
    assert (data / "local-settings.backup.json").exists()


def test_local_settings_with_invalid_values_and_broken_backup(tmp_path):
    data = _local_setup(tmp_path)
    local = json.loads((data / "local-settings.json").read_text(encoding="utf-8"))
    local["audio"]["gain_db"] = 999
    (data / "local-settings.json").write_text(json.dumps(local), encoding="utf-8")
    (data / "local-settings.backup.json").write_text("{kaputt", encoding="utf-8")
    store = DataStore(data, use_git=False)
    s = store.load_settings()
    assert s.audio.gain_db == 0 and s.audio.input_device is None
    assert "ungültige Werte" in store.data_problem and "gain_db" in store.data_problem
    assert len(list(data.glob("local-settings.kaputt-*.json"))) == 1


def test_local_settings_with_bom_still_load(tmp_path):
    """Mit dem Windows-Editor gespeichert (UTF-8 mit BOM): kein Grund, die Datei wegzulegen."""
    data = _local_setup(tmp_path)
    text = (data / "local-settings.json").read_text(encoding="utf-8")
    (data / "local-settings.json").write_text("\ufeff" + text, encoding="utf-8")
    store = DataStore(data, use_git=False)
    assert store.load_settings().audio.input_device == "MOTU M2" and store.data_problem is None
    assert not list(data.glob("local-settings.kaputt-*.json"))


def test_broken_shared_settings_still_stop_the_start(tmp_path):
    """settings.json ist versioniert und gilt für alle Rechner: dort nichts still zurücksetzen."""
    data = _local_setup(tmp_path)
    (data / "settings.json").write_text("", encoding="utf-8")
    with pytest.raises(DataError, match="settings.json: kein gültiges JSON"):
        DataStore(data, use_git=False).load_settings()
    assert (data / "local-settings.json").exists() and not list(data.glob("local-settings.kaputt-*.json"))


def test_backup_created_for_existing_local_settings(tmp_path):
    """Rechner, die von v0.43.0 kommen, haben noch keine Kopie: beim ersten Start anlegen."""
    data = _local_setup(tmp_path)
    (data / "local-settings.backup.json").unlink()
    DataStore(data, use_git=False).load_settings()
    assert json.loads((data / "local-settings.backup.json").read_text(encoding="utf-8"))["audio"]["input_device"] == "MOTU M2"


def test_data_files_are_flushed_to_disk_before_replace(tmp_path, monkeypatch):
    """Ohne fsync kann die Datei nach einem Absturz von Windows leer sein, obwohl sie umbenannt wurde."""
    from lichtsteuerung import access, datastore
    events = []
    real_fsync, real_replace = os.fsync, os.replace
    monkeypatch.setattr(datastore.os, "fsync", lambda fd: (events.append("fsync"), real_fsync(fd))[1])
    monkeypatch.setattr(datastore.os, "replace", lambda a, b: (events.append(("replace", Path(b).name)), real_replace(a, b))[1])
    store = DataStore(tmp_path / "daten", use_git=False)
    store.save_settings(Settings())
    names = [e[1] for e in events if e != "fsync"]
    assert names == ["local-settings.json", "local-settings.backup.json", "settings.json"]
    for i, e in enumerate(events):
        if e != "fsync":
            assert events[i - 1] == "fsync", events
    events.clear()
    access.Access(tmp_path / "daten")
    assert events[0] == "fsync" and events[1] == ("replace", "secret.json")
    if os.name != "nt":
        assert (tmp_path / "daten" / "secret.json").stat().st_mode & 0o077 == 0


def test_core_starts_with_empty_local_settings_and_tells_the_editor(tmp_path):
    from lichtsteuerung.core import Core
    data = _local_setup(tmp_path)
    (data / "local-settings.backup.json").unlink()
    (data / "local-settings.json").write_bytes(b"")
    core = Core(data, use_git=False)
    assert "zurückgesetzt" in core.state()["data_problem"]
    assert Core(data, use_git=False).state()["data_problem"] is None


def test_set_aside_local_settings_stay_out_of_git(tmp_path):
    if not shutil.which("git"):
        pytest.skip("git fehlt")
    store = DataStore(tmp_path / "daten")
    store.load_settings()
    (store.path / "local-settings.json").write_text("", encoding="utf-8")
    store = DataStore(tmp_path / "daten")
    store.load_settings()
    store.sync()
    tracked = subprocess.run(["git", "ls-files"], cwd=store.path, capture_output=True, text=True).stdout
    assert "local-settings" not in tracked
    assert list(store.path.glob("local-settings.kaputt-*.json")) and (store.path / "local-settings.backup.json").exists()


def test_repo_data_gitignore_matches_program():
    """Die versionierte daten/.gitignore enthält alle Einträge, die das Programm selbst ergänzen würde."""
    from lichtsteuerung.datastore import GITIGNORE
    have = (Path(__file__).parent.parent / "daten" / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert "local-settings.*.json" in have
    assert all(ln in have for ln in GITIGNORE.splitlines() if ln and not ln.startswith("#"))


# ---------- Neuigkeiten ----------

def test_changelog_parses_and_is_well_formed():
    from lichtsteuerung import changelog
    entries = changelog.load()
    assert entries, "CHANGELOG.md fehlt oder ist leer"
    for e in entries:
        assert e["date"] and e["groups"], e
        for g in e["groups"]:
            assert g["name"] and g["items"], (e["date"], g)
    sample = changelog.parse("""# Titel
Vorwort
<!-- - kein Punkt -->
## 7. Dezember 2026 – Test · v0.3.1-pre-alpha
Einleitung
### Audio
- **A:** eins
  weiter
- zwei
## 6. Dezember 2026
- ohne Bereich
""")
    assert sample[0] == {"date": "7. Dezember 2026", "title": "Test", "version": "0.3.1-pre-alpha", "intro": "Einleitung",
                         "groups": [{"name": "Audio", "items": ["**A:** eins weiter", "zwei"]}]}
    assert sample[1]["groups"] == [{"name": "", "items": ["ohne Bereich"]}] and sample[1]["version"] is None


def test_version_matches_changelog_and_api():
    """Die oberste Überschrift in CHANGELOG.md trägt die aktuelle Version: beim Hochzählen beides ändern."""
    from lichtsteuerung import __version__, changelog
    from lichtsteuerung import version as V
    assert changelog.load()[0]["version"] == __version__
    info = V.info()
    assert info["version"] == __version__ and info["label"] == f"v{__version__}"


# ---------- Wunschliste ----------

def test_wishes_roundtrip_and_hand_edits(tmp_path):
    from lichtsteuerung import wishes as W
    store = DataStore(tmp_path / "daten", use_git=False)
    w = W.Wishes(store)
    assert w.list() == []
    w.add("  Strobo   nur auf die Röhren ")
    items = w.add("MIDI-Fader für Master")
    assert items[0]["text"] == "Strobo nur auf die Röhren" and not items[0]["done"] and len(items[0]["date"]) == 10
    text = (store.path / W.FILE).read_text(encoding="utf-8")
    assert "- [ ] " in text and "Strobo nur auf die Röhren" in text and text.startswith("# Wunschliste")
    # Von Hand: abhaken, neue Zeile ohne Datum, Kommentar dazwischen
    (store.path / W.FILE).write_text(text.replace("\n- [ ] 2", "\n- [x] 2", 1) + "Notiz\n* [ ] ohne Datum\n", encoding="utf-8")
    items = w.list()
    assert [i["done"] for i in items] == [True, False, False] and items[2] == {"done": False, "date": "", "context": "", "text": "ohne Datum"}
    items[1]["done"] = True
    w.replace(items)
    assert [i["done"] for i in w.list()] == [True, True, False]
    with pytest.raises(ValueError, match="leer"):
        w.add("   ")
    with pytest.raises(ValueError, match="Datum"):
        w.replace([{"text": "x", "date": "6.12."}])


def test_wishes_api(tmp_path):
    from lichtsteuerung.app import create_app
    from lichtsteuerung.core import Core
    core = Core(tmp_path / "daten", use_git=False)
    app, _ = create_app(core)
    c = app.test_client()
    assert c.post("/api/wishes", json={"text": "Mehr Nebel"}).status_code == 201
    assert c.post("/api/wishes", json={"text": ""}).status_code == 400
    items = c.get("/api/wishes").json["items"]
    items[0]["done"] = True
    assert c.put("/api/wishes", json={"items": items}).json["items"][0]["done"] is True
    assert "- [x]" in (core.store.path / "wuensche.md").read_text(encoding="utf-8")
    r = c.post("/api/wishes", json={"text": "Vorschau soll stehen bleiben", "context": "Effekte › Vorschau"})
    assert r.status_code == 201 and r.json["items"][-1]["context"] == "Effekte › Vorschau"
    assert c.post("/api/wishes", json={"text": "x", "context": "y" * 81}).status_code == 400


def test_wishes_context(tmp_path):
    from lichtsteuerung import wishes as W
    store = DataStore(tmp_path / "daten", use_git=False)
    w = W.Wishes(store)
    w.add("Ebenen einklappbar", "  Effekte ›  Ebenen ")
    w.add("Ohne Bezug")
    w.add("Klammern [raus]", "Effekt [Glut]")
    text = (store.path / W.FILE).read_text(encoding="utf-8")
    assert "– [Effekte › Ebenen] Ebenen einklappbar" in text
    assert "– [Effekt (Glut)] Klammern [raus]" in text
    items = w.list()
    assert [i["context"] for i in items] == ["Effekte › Ebenen", "", "Effekt (Glut)"]
    assert items[2]["text"] == "Klammern [raus]"
    # Von Hand geschrieben, ohne Datum, mit Bezug
    (store.path / W.FILE).write_text(text + "- [ ] [MIDI] Fader lernen\n", encoding="utf-8")
    assert w.list()[-1] == {"done": False, "date": "", "context": "MIDI", "text": "Fader lernen"}
    # Bezug bleibt beim Abhaken erhalten
    items = w.list()
    items[0]["done"] = True
    w.replace(items)
    assert w.list()[0] == {**items[0], "done": True}


def test_band_profiles_builtin_keep_effect_sources():
    from lichtsteuerung.bandprofiles import BUILTIN, merged
    from lichtsteuerung.models import AudioSettings
    assert set(BUILTIN) == {"neurofunk", "dubstep", "hiphop", "rock", "disco"}
    for key, prof in BUILTIN.items():
        a = merged(AudioSettings(), prof["audio"])
        ids = {b.id for b in a.bands}
        assert {"bass", "mid", "high"} <= ids, key   # vorhandene Effekte reagieren weiter
        assert a.bpm_min <= a.default_bpm <= a.bpm_max, key


def test_band_profiles_api(tmp_path):
    from lichtsteuerung.app import create_app
    from lichtsteuerung.core import Core
    core = Core(tmp_path / "daten", use_git=False)
    app, _ = create_app(core)
    c = app.test_client()
    items = c.get("/api/audio/profiles").json["items"]
    assert [i["id"] for i in items if i["builtin"]][:1] == ["builtin:neurofunk"]
    # Fertiges Profil laden: Bänder und Tempo wechseln, Soundkarte bleibt
    c.put("/api/settings", json={"audio": {"gain_db": 6}})
    s = c.post("/api/audio/profiles/builtin:hiphop/apply").json["audio"]
    assert [b["id"] for b in s["bands"]] == ["bass", "mid", "stimme", "high"]
    assert s["vocal_bands"] == ["stimme"] and s["default_bpm"] == 90 and s["gain_db"] == 6
    # Aktuelles als eigenes Profil speichern, gleicher Name überschreibt
    r = c.post("/api/audio/profiles", json={"name": "Mein Rap"})
    assert r.status_code == 201 and r.json["id"] == "mein-rap"
    assert c.post("/api/audio/profiles", json={"name": "Mein Rap"}).json["id"] == "mein-rap"
    assert (core.store.path / "band-profiles" / "mein-rap.json").exists()
    assert c.post("/api/audio/profiles", json={"name": " "}).status_code == 400
    # Export → Import legt eine Kopie mit neuer ID an
    exp = c.get("/api/audio/profiles/mein-rap").json
    assert exp["format"] == "lichtsteuerung-band-profile" and "gain_db" not in exp["audio"]
    r = c.post("/api/audio/profiles/import", json={"text": json.dumps({**exp, "audio": {**exp["audio"], "gain_db": 3}})})
    assert r.status_code == 201 and r.json["id"] == "mein-rap-2" and "gain_db" in r.json["notes"][0]
    # Ungültiges wird abgelehnt
    bad = {**exp, "audio": {**exp["audio"], "section_bands": ["gibtsnicht"]}}
    assert c.post("/api/audio/profiles/import", json={"text": json.dumps(bad)}).status_code == 400
    assert c.post("/api/audio/profiles/import", json={"text": "kein json"}).status_code == 400
    # Eigenes laden, löschen; fertige nicht löschbar
    c.post("/api/audio/profiles/builtin:rock/apply")
    s = c.post("/api/audio/profiles/mein-rap/apply").json["audio"]
    assert s["vocal_bands"] == ["stimme"]
    assert c.delete("/api/audio/profiles/mein-rap-2").status_code == 204
    assert c.delete("/api/audio/profiles/builtin:rock").status_code == 400
    assert c.delete("/api/audio/profiles/gibtsnicht").status_code == 404
    assert c.post("/api/audio/profiles/gibtsnicht/apply").status_code == 404


def test_effect_list_names_profile_bands_and_roles():
    """Effekt-Liste nennt Bänder und Rollen, damit „Nur passend zum Soundprofil“ filtern kann."""
    from lichtsteuerung.effects.library import profile_sources
    from lichtsteuerung.effects.model import Effect
    e = Effect.model_validate({"name": "T", "mods": [{"param": "brightness", "source": "sub"}], "layers": [
        {"generator": "formula", "colors": ["#ffffff"], "color": "0", "bright": "snare * beat + synth"},
        {"generator": "gradient", "colors": ["#ff0000"],
         "mods": [{"param": "opacity", "source": "hihat"}, {"param": "opacity", "source": "lfo"},
                  {"param": "opacity", "source": "volume"}, {"param": "opacity", "source": "fader2"}]}]})
    assert profile_sources(e) == {"bands": ["snare", "sub"], "roles": ["hihat", "synth"]}
    calm = Effect.model_validate({"name": "Ruhig", "layers": [{"generator": "gradient", "colors": ["#ff0000"]}]})
    assert profile_sources(calm) == {"bands": [], "roles": []}


def test_effect_list_api_has_bands(tmp_path):
    from lichtsteuerung.app import create_app
    from lichtsteuerung.core import Core
    core = Core(tmp_path / "daten", use_git=False)
    app, _ = create_app(core)
    fx = {e["id"]: e for e in app.test_client().get("/api/effects").json["effects"]}
    assert fx["bass-puls"]["bands"] == ["bass"] and fx["bass-puls"]["roles"] == []
    assert all("bands" in e and "roles" in e for e in fx.values())
