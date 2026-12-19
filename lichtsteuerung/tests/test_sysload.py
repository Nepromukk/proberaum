"""Anzeige der Rechner-Auslastung: Werte kommen billig, im Hintergrund und im Engine-Snapshot an."""

from __future__ import annotations

import time

from lichtsteuerung import sysload
from lichtsteuerung.sysload import SysLoad


def _burn(seconds: float) -> None:
    end = time.perf_counter() + seconds
    while time.perf_counter() < end:
        pass


def test_sample_has_program_share_and_totals():
    s = SysLoad()
    s._prime()
    _burn(0.2)
    v = s.sample()
    assert v["cores"] >= 1
    assert 0 < v["proc_cpu"] <= 100
    if sysload.psutil is not None:
        assert 0 <= v["cpu"] <= 100
        assert 0 < v["mem_used_mb"] <= v["mem_total_mb"]
        assert v["proc_mem_mb"] > 0


def test_without_psutil_only_program_share(monkeypatch):
    monkeypatch.setattr(sysload, "psutil", None)
    s = SysLoad()
    s._prime()
    _burn(0.05)
    v = s.sample()
    assert v["psutil"] is False and "proc_cpu" in v
    assert "cpu" not in v and "mem_total_mb" not in v


def test_sampling_is_cheap():
    s = SysLoad()
    s._prime()
    t0 = time.perf_counter()
    for _ in range(20):
        s.sample()
    assert (time.perf_counter() - t0) / 20 < 0.005


def test_background_thread_updates_and_stops():
    s = SysLoad(interval=0.05)
    s.start()
    try:
        deadline = time.monotonic() + 2
        while "proc_cpu" not in s.values() and time.monotonic() < deadline:
            time.sleep(0.02)
        assert "proc_cpu" in s.values()
    finally:
        s.stop()
    assert s._thread is None


def test_engine_snapshot_carries_load():
    from lichtsteuerung.engine import Engine
    from lichtsteuerung.models import Settings

    eng = Engine(Settings(fps=10), [], [], resolve=lambda d: None)
    eng._sysload._interval = 0.05
    try:
        eng.start()
        deadline = time.monotonic() + 3
        while "proc_cpu" not in eng.snapshot().get("sys", {}) and time.monotonic() < deadline:
            time.sleep(0.05)
        assert "proc_cpu" in eng.snapshot()["sys"]
    finally:
        eng.stop()
    assert eng._sysload._thread is None
