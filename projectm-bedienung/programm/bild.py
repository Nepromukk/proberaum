"""Bildfenster: zeigt nur das Visual. Eigener Prozess, damit die Bedienung das Bild nie bremst.

Bekommt Befehle als JSON-Zeilen auf der Standardeingabe und meldet Ereignisse auf der Standardausgabe.
"""
import base64
import json
import os
import sys
import time

import numpy as np
from PySide6.QtCore import QBuffer, QByteArray, QSize, QSocketNotifier, Qt, QTimer
from PySide6.QtGui import QGuiApplication, QImage, QSurfaceFormat
from PySide6.QtOpenGL import QOpenGLWindow

import pm
import ton

KLEIN = (320, 180)
FADE = 0.4
FPS = 30        # wie die Kamera in OBS. Mehr kostet nur Leistung und macht Rückkopplungen in den Visuals schneller.
FREI = 16777215


class Bild(QOpenGLWindow):
    def __init__(self, melde, texturen):
        super().__init__()
        self.melde = melde
        self.texturen = texturen
        self.projectm = self.gl = None
        self.aufnahme = ton.Aufnahme()
        self.dynamik = ton.Dynamik()
        self.auswertung = ton.Auswertung()
        self.px = (1280, 720)
        self.wunsch = None        # (pfad, dauer), wird beim nächsten Bild geladen
        self.schwarz = False
        self.deckung = 1.0        # startet schwarz und blendet ein
        self.neu = []
        self.zuletzt = self.pegel_zeit = self.fps_zeit = time.monotonic()
        self.klein_zeit = 0.0
        self.bilder = 0
        self.setTitle("projectM Bild")
        self.setFlag(Qt.FramelessWindowHint, True)
        self.setCursor(Qt.BlankCursor)
        self.frameSwapped.connect(self.naechstes)
        self.takt = QTimer(self)
        self.takt.setTimerType(Qt.PreciseTimer)
        self.takt.setSingleShot(True)
        self.takt.timeout.connect(self.update)
        self.puls = QTimer(self)
        self.puls.setTimerType(Qt.PreciseTimer)
        self.puls.setInterval(50)
        self.puls.timeout.connect(self.pegel)
        self.puls.start()

    # ---------- Fenster ----------
    def groesse(self):
        """Feste Größe in echten Bildpunkten, damit in OBS genau 1280 × 720 ankommen."""
        if self.windowState() & Qt.WindowFullScreen:
            return
        teiler = self.devicePixelRatio() or 1.0
        ziel = QSize(max(1, round(self.px[0] / teiler)), max(1, round(self.px[1] / teiler)))
        self.setMinimumSize(ziel)
        self.setMaximumSize(ziel)
        self.resize(ziel)

    def vollbild(self, an, nicht_auf=""):
        if an:
            self.setMinimumSize(QSize(0, 0))
            self.setMaximumSize(QSize(FREI, FREI))
            andere = [s for s in QGuiApplication.screens() if s.name() != nicht_auf]
            if andere and len(QGuiApplication.screens()) > 1:
                self.setScreen(andere[0])
                self.setPosition(andere[0].geometry().topLeft())
            self.showFullScreen()
        else:
            self.showNormal()
            self.groesse()
        self.melde(ev="vollbild", an=an)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape and self.windowState() & Qt.WindowFullScreen:
            self.vollbild(False)

    def mouseDoubleClickEvent(self, _e):
        self.vollbild(not self.windowState() & Qt.WindowFullScreen)

    def event(self, e):
        if e.type() == e.Type.DevicePixelRatioChange:
            QTimer.singleShot(0, self.groesse)
        elif e.type() == e.Type.Close:
            self.melde(ev="zu")
            QTimer.singleShot(0, QGuiApplication.quit)
        return super().event(e)

    # ---------- Bild ----------
    def flaeche(self):
        t = self.devicePixelRatio()
        return max(1, round(self.width() * t)), max(1, round(self.height() * t))

    def initializeGL(self):
        b, h = self.flaeche()
        self.gl = pm.GL()
        self.projectm = pm.ProjectM(pm.projectm_bibliothek(), b, h, FPS, self.texturen)
        self.melde(ev="bereit")

    def resizeGL(self, *_):
        if self.projectm:
            self.projectm.groesse(*self.flaeche())

    def paintGL(self):
        jetzt = time.monotonic()
        dt, self.zuletzt = min(0.1, jetzt - self.zuletzt), jetzt
        b, h = self.flaeche()
        if self.wunsch:
            (pfad, dauer), self.wunsch = self.wunsch, None
            fehler = self.projectm.laden(pfad, 0 if self.deckung >= 1 else dauer)
            self.melde(ev="geladen" if fehler is None else "fehler", pfad=pfad, text=fehler or "")
        ziel = 1.0 if self.schwarz else 0.0
        schritt = dt / FADE
        self.deckung = min(ziel, self.deckung + schritt) if ziel > self.deckung else max(ziel, self.deckung - schritt)
        neu = self.aufnahme.holen()
        if len(neu):
            self.neu.append(neu)
            self.projectm.ton(self.dynamik(neu))
        if self.deckung >= 1:
            self.gl.leeren(b, h)
        else:
            self.projectm.zeichnen()
            if self.deckung > 0:
                self.gl.abdunkeln(self.deckung, b, h)
        self.bilder += 1
        if jetzt - self.klein_zeit > 0.1:
            self.klein_zeit = jetzt
            self.vorschau(b, h)

    def vorschau(self, b, h):
        roh = self.gl.verkleinert(b, h, *KLEIN)
        bild = QImage(roh, KLEIN[0], KLEIN[1], KLEIN[0] * 3, QImage.Format_RGB888).flipped(Qt.Vertical)
        daten = QByteArray()
        puffer = QBuffer(daten)
        puffer.open(QBuffer.WriteOnly)
        bild.save(puffer, "JPG", 80)
        self.melde(ev="bild", jpg=base64.b64encode(daten.data()).decode())

    def naechstes(self):
        # etwas vor der Zeit bereit sein, dann passt das Bild in den nächsten Bildwechsel des Schirms
        pause = 0.1 if self.deckung >= 1 and self.schwarz else 1 / FPS - 0.0015
        self.takt.start(max(0, round((self.zuletzt + pause - time.monotonic()) * 1000)))

    # ---------- Ton ----------
    def pegel(self):
        jetzt = time.monotonic()
        dt, self.pegel_zeit = jetzt - self.pegel_zeit, jetzt
        neu = np.concatenate(self.neu) if self.neu else np.zeros((0, 2), np.float32)
        self.neu = []
        if not self.isExposed():   # ohne sichtbares Fenster zeichnet niemand, Ton trotzdem abholen
            neu = self.aufnahme.holen()
        werte, beat, still = self.auswertung(neu, dt)
        self.melde(ev="pegel", w=[round(v, 3) for v in werte], beat=beat, still=still)
        if jetzt - self.fps_zeit >= 1:
            self.melde(ev="fps", wert=round(self.bilder / (jetzt - self.fps_zeit), 1), sichtbar=self.isExposed())
            self.fps_zeit, self.bilder = jetzt, 0

    # ---------- Befehle ----------
    def befehl(self, d):
        c = d.get("cmd")
        if c == "laden":
            self.wunsch = (d["pfad"], float(d.get("dauer", 0)))
        elif c == "schwarz":
            self.schwarz = bool(d["an"])
        elif c == "ton":
            self.aufnahme.waehle(d["geraet"])
        elif c == "reaktion":
            self.dynamik.stufe = min(4, max(0, int(d["stufe"])))
        elif c == "groesse":
            self.px = (int(d["b"]), int(d["h"]))
            self.groesse()
        elif c == "vollbild":
            self.vollbild(bool(d["an"]), d.get("nicht_auf", ""))
        elif c == "ende":
            QGuiApplication.quit()


def main():
    aus = os.fdopen(os.dup(1), "w", buffering=1, encoding="utf-8")
    os.dup2(2, 1)   # was Bibliotheken ausgeben, stört das Protokoll nicht

    def melde(**d):
        try:
            aus.write(json.dumps(d, ensure_ascii=False) + "\n")
        except (BrokenPipeError, ValueError):
            QGuiApplication.quit()

    f = QSurfaceFormat()
    f.setVersion(3, 3)
    f.setProfile(QSurfaceFormat.CoreProfile)
    f.setAlphaBufferSize(0)
    f.setSwapInterval(1)
    QSurfaceFormat.setDefaultFormat(f)
    app = QGuiApplication(sys.argv[:1])
    app.setApplicationName("projectm-bild")
    app.setDesktopFileName("projectm-bild")
    fenster = Bild(melde, pm.texturordner(sys.argv[1:]))
    rest = b""

    def lesen(*_):
        nonlocal rest
        roh = os.read(0, 65536)
        if not roh:
            app.quit()
            return
        *zeilen, rest = (rest + roh).split(b"\n")
        for z in zeilen:
            try:
                fenster.befehl(json.loads(z))
            except (ValueError, KeyError, TypeError) as fehler:
                print("Befehl nicht verstanden:", z[:200], fehler, file=sys.stderr)

    waechter = QSocketNotifier(0, QSocketNotifier.Read)
    waechter.activated.connect(lesen)
    fenster.groesse()
    fenster.show()
    fenster.groesse()
    code = app.exec()
    fenster.aufnahme.zu()
    sys.stdout.flush()
    os._exit(code)


if __name__ == "__main__":
    main()
