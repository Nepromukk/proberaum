"""Zeichnet Vorschaubilder für die Kacheln, ohne Fenster und mit niedrigem Vorrang.

Befehle (JSON-Zeilen): {"auftrag": [[id, pfad, zieldatei], …], "zugleich": n} ersetzt die Warteschlange,
{"langsam": true/false} für ein Bild nach dem anderen mit Pausen. Antworten: {"id", "farbe"} oder {"id", "fehler"}, vorher {"id", "beginnt"}.
"""
import colorsys
import ctypes as C
import json
import os
import select
import sys
import time

import numpy as np
from PySide6.QtGui import QImage

import pm

BREITE, HOEHE = 640, 360      # so wird gezeichnet, gespeichert wird halb so groß
FPS = 30
DAUER, HOECHSTENS = 2.5, 5.0
DUNKEL = 5.0


def egl_kontext():
    """OpenGL 3.3 ohne Fenster. projectM braucht einen echten Framebuffer 0, daher ein Pbuffer."""
    egl = C.CDLL("libEGL.so.1")
    P = C.c_void_p
    egl.eglGetPlatformDisplay.restype = egl.eglGetDisplay.restype = P
    egl.eglCreateContext.restype = egl.eglCreatePbufferSurface.restype = P
    egl.eglGetPlatformDisplay.argtypes = [C.c_uint, P, P]
    egl.eglGetDisplay.argtypes = [P]
    egl.eglInitialize.argtypes = [P, P, P]
    egl.eglChooseConfig.argtypes = [P, P, P, C.c_int, P]
    egl.eglCreateContext.argtypes = [P, P, P, P]
    egl.eglCreatePbufferSurface.argtypes = [P, P, P]
    egl.eglMakeCurrent.argtypes = [P] * 4
    feld = lambda *w: (C.c_int * len(w))(*w)
    for plattform in (0x31DD, None):            # Mesa ohne Fenster, sonst Standard
        dpy = egl.eglGetPlatformDisplay(plattform, None, None) if plattform else egl.eglGetDisplay(None)
        if not dpy or not egl.eglInitialize(dpy, None, None):
            continue
        egl.eglBindAPI(0x30A2)
        conf, n = P(), C.c_int()
        wahl = feld(0x3033, 0x0001, 0x3040, 0x0008, 0x3024, 8, 0x3023, 8, 0x3022, 8, 0x3021, 8, 0x3038)
        if not egl.eglChooseConfig(dpy, wahl, C.byref(conf), 1, C.byref(n)) or not n.value:
            continue
        ktx = egl.eglCreateContext(dpy, conf, None, feld(0x3098, 3, 0x30FB, 3, 0x30FD, 1, 0x3038))
        fl = egl.eglCreatePbufferSurface(dpy, conf, feld(0x3057, BREITE, 0x3056, HOEHE, 0x3038))
        if ktx and fl and egl.eglMakeCurrent(dpy, fl, fl, ktx):
            return
    raise RuntimeError("OpenGL ohne Fenster geht hier nicht")


def testmusik():
    """Acht Sekunden einfache Musik, damit sich in den Vorschaubildern etwas bewegt."""
    r = 44100
    t = np.arange(8 * r) / r
    zufall = np.random.default_rng(1)
    beat = t % 0.5
    kick = np.sin(2 * np.pi * (50 * beat + 6 * (1 - np.exp(-beat * 30)))) * np.exp(-beat * 9)
    halb = (t + 0.5) % 1.0
    snare = zufall.normal(size=len(t)) * np.exp(-halb * 16) * 0.35
    hut = zufall.normal(size=len(t)) * np.exp(-(t % 0.25) * 60) * 0.15
    ton = 110 * 2 ** (np.floor(t / 2) % 4 * 3 / 12)
    flaeche = sum(np.sin(2 * np.pi * ton * k * t) / k for k in (1, 1.5, 2, 3, 5)) * 0.12
    links = kick * 0.7 + snare + hut + flaeche
    rechts = kick * 0.7 + snare - hut + np.roll(flaeche, 300)
    return np.clip(np.stack((links, rechts), 1) * 0.7, -1, 1).astype(np.float32)


def _hell(rgb):
    return sum(g * (c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4)
               for g, c in zip((0.2126, 0.7152, 0.0722), rgb))


def akzentfarbe(bild):
    """Kräftigste Farbe des Bilds, so aufgehellt, dass sie auf dem dunklen Bedienfenster lesbar ist."""
    p = bild.reshape(-1, 3).astype(np.float32) / 255
    hoch, tief = p.max(1), p.min(1)
    bunt = (hoch - tief)
    if float(bunt.max()) < 0.12:
        return "#c3c8d0"
    r, g, b = p.T
    d = np.maximum(bunt, 1e-6)
    ton = np.where(hoch == r, ((g - b) / d) % 6, np.where(hoch == g, (b - r) / d + 2, (r - g) / d + 4)) / 6
    summe = np.bincount((ton * 24).astype(int) % 24, weights=bunt ** 2, minlength=24)
    fach = int(np.argmax(summe + 0.5 * (np.roll(summe, 1) + np.roll(summe, -1))))
    h = (fach + 0.5) / 24
    s, v = 0.62, 0.92
    grund = _hell((0x10 / 255, 0x12 / 255, 0x16 / 255))
    while s > 0.05 and (_hell(colorsys.hsv_to_rgb(h, s, v)) + 0.05) / (grund + 0.05) < 6:
        s, v = s - 0.04, min(1.0, v + 0.02)
    return "#%02x%02x%02x" % tuple(round(c * 255) for c in colorsys.hsv_to_rgb(h, s, v))


def speichern(bild, ziel):
    klein = bild.reshape(HOEHE // 2, 2, BREITE // 2, 2, 3).mean((1, 3)).astype(np.uint8)
    q = QImage(klein.tobytes(), BREITE // 2, HOEHE // 2, BREITE // 2 * 3, QImage.Format_RGB888)
    halb = ziel + ".neu"
    if not q.save(halb, "JPG", 86):
        raise OSError("Bild nicht gespeichert: " + ziel)
    os.replace(halb, ziel)


class Arbeit:
    def __init__(self, lib, texturen, id_, pfad, ziel):
        self.id, self.ziel = id_, ziel
        self.start = time.monotonic()
        self.bilder = 0
        self.pm = pm.ProjectM(lib, BREITE, HOEHE, FPS, texturen)
        self.fehler = self.pm.laden(pfad)


def main():
    aus = os.fdopen(os.dup(1), "w", buffering=1, encoding="utf-8")
    os.dup2(2, 1)
    try:
        os.nice(15)
    except OSError:
        pass
    egl_kontext()
    lib, gl = pm.projectm_bibliothek(), pm.GL()
    texturen = pm.texturordner(sys.argv[1:])
    musik = testmusik()
    warten, laufend, zugleich, langsam, frei_ab, rest = [], [], 1, False, 0.0, b""

    def melde(**d):
        aus.write(json.dumps(d, ensure_ascii=False) + "\n")

    while True:
        beginn = time.monotonic()
        ruhe = not (warten or laufend)
        if select.select([0], [], [], None if ruhe else 0)[0]:
            roh = os.read(0, 1 << 20)
            if not roh:
                break
            *zeilen, rest = (rest + roh).split(b"\n")
            for z in zeilen:
                d = json.loads(z)
                if "auftrag" in d:
                    da = {a.id for a in laufend}
                    warten = [w for w in d["auftrag"] if w[0] not in da]
                    zugleich = d.get("zugleich", 1)
                langsam = d.get("langsam", langsam)
            continue
        while warten and len(laufend) < (1 if langsam else zugleich) and not (langsam and beginn < frei_ab):
            id_, pfad, ziel = warten.pop(0)
            melde(id=id_, beginnt=True)
            laufend.append(Arbeit(lib, texturen, id_, pfad, ziel))
        n = 44100 // FPS
        for a in list(laufend):
            if a.fehler is None:
                ab = (a.bilder * n) % (len(musik) - n)
                a.pm.ton(musik[ab:ab + n])
                gl.leeren(BREITE, HOEHE)
                a.pm.zeichnen()
                a.bilder += 1
            alt = time.monotonic() - a.start
            if a.fehler is None and (alt < DAUER or a.bilder < 20):
                continue
            if a.fehler is None:
                gl.gl.glBindFramebuffer(pm.LESE_FB, 0)
                bild = np.frombuffer(gl.lesen(BREITE, HOEHE), np.uint8).reshape(HOEHE, BREITE, 3)[::-1]
                if bild.mean() < DUNKEL and alt < HOECHSTENS:
                    continue
                speichern(bild, a.ziel)
                melde(id=a.id, farbe=akzentfarbe(bild))
            else:
                melde(id=a.id, fehler=a.fehler)
            a.pm.zu()
            laufend.remove(a)
            frei_ab = time.monotonic() + 1.5
        time.sleep(max(0.004, 1 / FPS - (time.monotonic() - beginn)))
    aus.flush()
    os._exit(0)


if __name__ == "__main__":
    main()
