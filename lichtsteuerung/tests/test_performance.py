"""Leistung auf schwachen Rechnern: schnelles Bandfilter, Thread-Wechsel der Render-Schleife."""

from __future__ import annotations

import sys

import numpy as np
import pytest
from scipy.signal import butter, sosfilt, sosfilt_zi

from lichtsteuerung.audio import filt
from lichtsteuerung.engine import THREAD_SWITCH_S, Engine
from lichtsteuerung.models import Settings


def _filters():
    return [butter(2, 120, "lowpass", fs=48000, output="sos"),
            butter(4, [200, 2000], "bandpass", fs=48000, output="sos"),
            butter(2, 6000, "highpass", fs=48000, output="sos")]


def test_fast_filter_matches_scipy():
    rng = np.random.default_rng(3)
    for sos in _filters():
        zi_a = zi_b = sosfilt_zi(sos) * 0.0
        for _ in range(20):   # Zustand läuft über viele Blöcke mit
            x = (rng.standard_normal(256) * 0.3).astype(np.float32)
            ya, zi_a = filt.sosfilt_block(sos, x, zi_a)
            yb, zi_b = sosfilt(sos, x, zi=zi_b)
            assert ya.shape == yb.shape and ya.dtype == yb.dtype
            np.testing.assert_allclose(ya, yb, rtol=1e-12, atol=1e-15)
            np.testing.assert_allclose(zi_a, zi_b, rtol=1e-12, atol=1e-15)


@pytest.mark.parametrize("kernel", ["raises", "wrong"])
def test_fast_filter_falls_back_to_scipy(monkeypatch, kernel):
    def broken(sos, x, zi):
        if kernel == "raises":
            raise TypeError("andere scipy-Version")
        x *= 2.0   # rechnet falsch
    monkeypatch.setattr(filt, "_kernel", broken)
    monkeypatch.setattr(filt, "_checked", False)
    sos = _filters()[1]
    x = np.linspace(-0.5, 0.5, 256, dtype=np.float32)
    y, z = filt.sosfilt_block(sos, x, sosfilt_zi(sos) * 0.0)
    ref, ref_z = sosfilt(sos, x, zi=sosfilt_zi(sos) * 0.0)
    np.testing.assert_array_equal(y, ref)
    np.testing.assert_array_equal(z, ref_z)
    assert filt._kernel is None   # ab jetzt immer scipy


def test_engine_start_switches_threads_often():
    old = sys.getswitchinterval()
    sys.setswitchinterval(0.005)
    eng = Engine(Settings(fps=10), [], [], resolve=lambda d: None)
    try:
        eng.start()
        assert sys.getswitchinterval() <= THREAD_SWITCH_S + 1e-9
    finally:
        eng.stop()
        sys.setswitchinterval(old)

