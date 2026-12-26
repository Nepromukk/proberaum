"""Die Effekte des Moduls müssen aussehen wie in der Lichtsteuerung: Pixel für Pixel mit dem Original verglichen."""

import ctypes
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

FIRMWARE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(FIRMWARE / "tools"))
import generate  # noqa: E402  (legt auch den Pfad zur Lichtsteuerung an)

from lichtsteuerung.effects.modulation import ModContext  # noqa: E402
from lichtsteuerung.effects.render import CompiledEffect  # noqa: E402

N, SEED = 144, 4711
KEYS = [k for k, _, _ in generate.EFFECTS]


@pytest.fixture(scope="session")
def lib(tmp_path_factory):
    out = tmp_path_factory.mktemp("engine") / "engine.so"
    subprocess.run(["g++", "-std=c++17", "-O1", "-Wall", "-Wextra", "-fsanitize=undefined", "-fno-sanitize-recover",
                    "-static-libubsan", "-shared", "-fPIC", "-o", str(out),
                    str(FIRMWARE / "tests" / "engine_host.cpp")], check=True)
    so = ctypes.CDLL(str(out))
    so.create.restype = ctypes.c_void_p
    so.destroy.argtypes = [ctypes.c_void_p]
    so.render.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_uint32, ctypes.c_float, ctypes.c_uint32,
                          ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p]
    return so


class Tube:
    def __init__(self, lib, key, seed=SEED, n=N):
        self.lib, self.i, self.n, self.run = lib, KEYS.index(key), n, lib.create(seed)

    def at(self, ms, tempo=1.0, bpm=0, tint=None):
        buf = ctypes.create_string_buffer(self.n * 3)
        self.lib.render(self.run, self.i, ms, tempo, bpm, bytes(tint) if tint else None, self.n, buf)
        return np.frombuffer(buf.raw, np.uint8).reshape(self.n, 3).astype(int)


def original(key, times, bpm=174.0, n=N, seed=SEED):
    """Bilder der Lichtsteuerung zu den Zeitpunkten in ms, Start bei 0."""
    fx, u, t = CompiledEffect(generate.load(key)), np.linspace(0, 1, n, dtype=np.float32), 0
    out = []
    for ms in times:
        fx.advance((ms - t) / 1000, ModContext(beat_pos=ms / 60000 * bpm, bpm=bpm))
        t = ms
        out.append((fx.render(u, seed) * 255 + 0.5).astype(int))
    return out


@pytest.mark.parametrize("key", KEYS)
def test_looks_like_the_original(lib, key):
    times = list(range(0, 20000, 16))
    tube = Tube(lib, key)
    diff = np.array([np.abs(tube.at(ms) - ref) for ms, ref in zip(times, original(key, times))])
    print(f"{key}: Mittel {diff.mean():.2f}, 99,9 % {np.percentile(diff, 99.9):.0f}, größte {diff.max()} von 255")
    assert diff.mean() < 1.0
    assert np.percentile(diff, 99.9) <= 4


@pytest.mark.parametrize("key", KEYS)
def test_runs_for_days_without_jumps(lib, key):
    """Nach 12 Tagen Dauerbetrieb läuft die Bewegung so weich wie am Anfang."""
    def biggest_step(start):
        tube = Tube(lib, key)
        frames = [tube.at((start + i * 16) % 2**32) for i in range(300)]
        return max(np.abs(b - a).mean() for a, b in zip(frames, frames[1:]))
    assert biggest_step(12 * 86400 * 1000) <= biggest_step(0) * 1.6 + 0.5


@pytest.mark.parametrize("key", KEYS)
def test_clock_jump_and_tempo_do_not_flash(lib, key):
    """Uhr zurückgesetzt (Tippen auf einem Handy) oder am Tempo gedreht: ohne Takt läuft alles weich weiter."""
    if any(x.sync != "free" for x in generate.load(key).layers):
        pytest.skip("läuft im Takt, soll beim Tippen auf die Eins springen")
    tube = Tube(lib, key)
    frames = [tube.at(100_000 + i * 16) for i in range(100)]
    normal = max(np.abs(b - a).mean() for a, b in zip(frames, frames[1:]))
    assert np.abs(tube.at(0) - frames[-1]).mean() <= normal + 0.5
    a = tube.at(16)
    assert np.abs(tube.at(32, tempo=2.0) - a).mean() <= normal * 2 + 0.5


def test_two_tubes_run_in_step(lib):
    """Später eingeschaltet, trotzdem gleiche Stelle: das Lauflicht hängt an der gemeinsamen Uhr."""
    a, b = Tube(lib, "lauflicht-rot"), Tube(lib, "lauflicht-rot", seed=99)
    for ms in range(0, 60000, 16):
        last = a.at(ms)
    assert np.abs(last - b.at(ms)).max() <= 3


def test_tapped_beat(lib):
    """120 BPM getippt: Das Lauflicht braucht 2 Takte (4 s), das Auge einen Takt hin und zurück (2 s)."""
    for key, period in (("lauflicht-rot", 4000), ("waechterauge", 2000)):
        red = [Tube(lib, key).at(ms, bpm=120)[:, 0].argmax() for ms in (300, 300 + period)]
        assert abs(red[0] - red[1]) <= 1
        assert abs(red[0] - Tube(lib, key).at(300 + period // 3, bpm=120)[:, 0].argmax()) > 10


def test_own_color(lib):
    """Eigene Farbe: Farbton vom Nutzer, Hell und Dunkel vom Effekt, und wieder zurück."""
    tube = Tube(lib, "fackelfeuer")
    before = tube.at(5000)
    blue = tube.at(5000, tint=(40, 80, 255))
    assert blue[:, 2].sum() > 3 * blue[:, 0].sum()
    assert np.abs(blue.max(axis=1) - before.max(axis=1)).max() <= 4
    assert np.array_equal(tube.at(5000), before)


@pytest.mark.parametrize("n", [1, 2, 7, 300])
def test_other_lengths(lib, n):
    """Auch Fackeln mit 7 LEDs und lange Streifen (300) laufen, ohne Rechenfehler."""
    for key in KEYS:
        tube = Tube(lib, key, n=n)
        for ms in (0, 16, 5000, 2**32 - 8, 8):
            tube.at(ms, bpm=174)


def test_fits_into_wled(lib):
    """Beim Überblenden rechnet WLED zwei Effekte gleichzeitig, der ESP8266 hat dafür 6 KB."""
    assert lib.run_size() * 2 < 6 * 1024


def test_generated_files_are_current():
    hint = "veraltet: python firmware/tools/generate.py ausführen"
    usermod = FIRMWARE / "usermod"
    assert (usermod / "effects_gen.h").read_text(encoding="utf-8") == generate.effects_header(), hint
    # Seite ausgepackt vergleichen: die gepackten Bytes hängen von der zlib-Version des Rechners ab
    assert generate.unpack_page((usermod / "page_gen.h").read_text(encoding="utf-8")) == generate.page_html(), hint
