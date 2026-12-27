"""Ton: Quellen auflisten, aufnehmen (parec, geht mit PipeWire und PulseAudio) und auswerten."""
import collections
import json
import os
import subprocess
import threading
import time

import numpy as np

RATE = 44100
LAPTOP = "@laptop"
_C = {**os.environ, "LC_ALL": "C.UTF-8"}


def _pactl(*args):
    try:
        r = subprocess.run(["pactl", *args], capture_output=True, text=True, timeout=3, env=_C)
        return r.stdout if r.returncode == 0 else ""
    except (OSError, subprocess.TimeoutExpired):
        return ""


def quellen_aus(liste, ausgang, eingang):
    """Macht aus der pactl-Liste kurze, verständliche Einträge. Zuerst, was der Rechner abspielt."""
    def kurz(q):
        text = q.get("description") or q["name"]
        for vorne in ("Monitor of ", "Monitor von "):
            text = text.removeprefix(vorne)
        return text

    aus, ein, rest = [], [], []
    for q in liste:
        if q["name"].endswith(".monitor") or q.get("properties", {}).get("device.class") == "monitor":
            if ausgang and q["name"] == ausgang + ".monitor":
                aus.append({"id": LAPTOP, "geraet": q["name"], "name": "Was der Laptop abspielt", "hinweis": kurz(q)})
            else:
                rest.append({"id": q["name"], "geraet": q["name"], "name": kurz(q), "hinweis": "Wiedergabe über dieses Gerät"})
        else:
            standard = q["name"] == eingang
            ein.append({"id": q["name"], "geraet": q["name"], "name": kurz(q),
                        "hinweis": "Eingang, als Standard eingestellt" if standard else "Eingang", "s": not standard})
    ein.sort(key=lambda q: q.pop("s"))
    if not aus:
        aus = [{"id": LAPTOP, "geraet": "@DEFAULT_MONITOR@", "name": "Was der Laptop abspielt", "hinweis": ""}]
    return aus + ein + rest


def quellen():
    try:
        liste = json.loads(_pactl("-f", "json", "list", "sources") or "[]")
    except ValueError:
        liste = []
    return quellen_aus(liste, _pactl("get-default-sink").strip(), _pactl("get-default-source").strip())


def parec(geraet, rate=RATE, kanaele=2, form="float32le", latenz=15):
    return ["parec", "--raw", f"--device={geraet}", f"--format={form}", f"--rate={rate}", f"--channels={kanaele}",
            f"--latency-msec={latenz}", "--client-name=projectM Bedienung"]


class Aufnahme:
    """Nimmt im Hintergrund auf und startet neu, wenn die Verbindung abreißt."""

    def __init__(self):
        self._teile = collections.deque(maxlen=400)
        self._sperre = threading.Lock()
        self._proc = None
        self._geraet = None
        self._lauf = 0
        self.fehler = ""

    def waehle(self, geraet):
        if geraet == self._geraet:
            return
        self._geraet = geraet
        self._lauf += 1
        self._stopp()
        threading.Thread(target=self._schleife, args=(geraet, self._lauf), daemon=True).start()

    def _stopp(self):
        p, self._proc = self._proc, None
        if p and p.poll() is None:
            p.terminate()

    def zu(self):
        self._lauf += 1
        self._stopp()

    def _schleife(self, geraet, lauf):
        while lauf == self._lauf:
            try:
                p = subprocess.Popen(parec(geraet), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=_C)
            except OSError:
                self.fehler = "parec fehlt (Paket libpulse)"
                return
            if lauf != self._lauf:
                p.terminate()
                return
            self._proc = p
            fd, uebrig = p.stdout.fileno(), b""
            while True:
                roh = os.read(fd, 65536)
                if not roh or lauf != self._lauf:
                    break
                roh = uebrig + roh
                voll = len(roh) - len(roh) % 8
                uebrig = roh[voll:]
                if voll:
                    with self._sperre:
                        self._teile.append(np.frombuffer(roh[:voll], np.float32).reshape(-1, 2))
            p.terminate()
            p.wait()
            if lauf == self._lauf:
                time.sleep(1)

    def holen(self):
        """Alles, was seit dem letzten Aufruf ankam, als Feld (n, 2)."""
        with self._sperre:
            teile, self._teile = list(self._teile), collections.deque(maxlen=400)
        return np.concatenate(teile) if teile else np.zeros((0, 2), np.float32)


class Dynamik:
    """Reaktion: macht laute Stellen gegenüber dem Durchschnitt lauter oder leiser.

    projectM 4 wertet seine eigene Beat-Empfindlichkeit nicht aus, deshalb passiert das hier am Ton.
    """
    STUFEN = (-0.7, -0.35, 0.0, 0.5, 1.0)
    BLOCK = 256

    def __init__(self):
        self.stufe = 2
        self._schnell = self._langsam = 0.0
        self._gain = 1.0

    def __call__(self, x):
        k = self.STUFEN[self.stufe]
        n = len(x)
        if not n or (k == 0 and abs(self._gain - 1) < 0.01):
            return x
        punkte, werte = [0], [self._gain]
        for i in range(0, n, self.BLOCK):
            teil = x[i:i + self.BLOCK]
            rms = float(np.sqrt(np.mean(teil * teil))) + 1e-6
            anteil = len(teil) / RATE
            self._schnell += (rms - self._schnell) * (1 - np.exp(-anteil / 0.012))
            self._langsam += (rms - self._langsam) * (1 - np.exp(-anteil / 1.5))
            ziel = (max(self._schnell, 1e-6) / max(self._langsam, 1e-6)) ** k if self._langsam > 1e-4 else 1.0
            self._gain = min(4.0, max(0.25, ziel))
            punkte.append(min(n, i + self.BLOCK))
            werte.append(self._gain)
        verlauf = np.interp(np.arange(n), punkte, werte).astype(np.float32)
        return np.clip(x * verlauf[:, None], -1, 1).astype(np.float32)


class Auswertung:
    """Pegel für Bass, Mitten und Höhen, starke Beats und Stille."""
    BAENDER = ((30, 150), (150, 2500), (2500, 14000))

    def __init__(self):
        self._ring = np.zeros(2048, np.float32)
        self._fenster = np.hanning(2048).astype(np.float32)
        f = np.fft.rfftfreq(2048, 1 / RATE)
        self._masken = [(f >= a) & (f < b) for a, b in self.BAENDER]
        self._max = [1e-3] * 3
        self._bass = collections.deque(maxlen=30)
        self._seit_beat = 9.0
        self._seit_ton = 0.0

    def __call__(self, neu, dt):
        """neu: (n, 2), dt: Sekunden seit dem letzten Aufruf. Gibt (pegel, beat, still) zurück."""
        if len(neu):
            mono = neu.mean(axis=1)[-2048:]
            self._ring = np.concatenate((self._ring[len(mono):], mono))
        else:
            self._ring = np.concatenate((self._ring[int(dt * RATE):], np.zeros(min(2048, int(dt * RATE)), np.float32)))[-2048:]
        laut = float(np.abs(self._ring).max())
        self._seit_ton = 0.0 if laut > 0.0008 else self._seit_ton + dt
        spektrum = np.abs(np.fft.rfft(self._ring * self._fenster))
        pegel = []
        roh = []
        for i, maske in enumerate(self._masken):
            e = float(np.sqrt(np.sum(spektrum[maske] ** 2))) / 512
            roh.append(e)
            self._max[i] = max(e, self._max[i] * 0.5 ** (dt / 8), 2e-3)
            db = 20 * np.log10(max(e, 1e-7) / self._max[i])
            pegel.append(float(min(1.0, max(0.0, 1 + db / 30))))
        self._seit_beat += dt
        mittel = sum(self._bass) / len(self._bass) if self._bass else roh[0]
        vorher = self._bass[-1] if self._bass else roh[0]
        beat = (len(self._bass) > 10 and self._seit_beat > 0.25 and roh[0] > 0.6 * self._max[0]
                and roh[0] > 1.35 * mittel and roh[0] > 1.1 * vorher)
        self._bass.append(roh[0])
        if beat:
            self._seit_beat = 0.0
        return pegel, bool(beat), self._seit_ton > 2.0
