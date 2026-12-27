"""Bedienfenster: startet das Bildfenster und steuert es."""
import base64
import hashlib
import json
import os
import signal
import sys
import threading
import time
from pathlib import Path

import numpy as np
from PySide6.QtCore import (Property, QAbstractListModel, QFileSystemWatcher, QModelIndex, QObject, QProcess, Qt,
                            QTimer, QUrl, Signal, Slot)
from PySide6.QtGui import QDesktopServices, QFont, QFontDatabase, QGuiApplication, QIcon, QImage
from PySide6.QtQml import QQmlApplicationEngine, qmlRegisterType
from PySide6.QtQuick import QQuickPaintedItem

import sammlung
import ton

HIER = Path(__file__).resolve().parent
GRAU = "#c3c8d0"
BEAT_PAUSE = 8.0           # so lange bleibt ein Visual beim Wechsel im Beat mindestens
ZEITEN = (15, 30, 60, 300)
GROESSEN = {"960": (960, 540), "1280": (1280, 720)}
STANDARD = {"favoriten": [], "modus": "zeit", "zeit": 30, "blende": 3, "reaktion": 2, "ton": ton.LAPTOP,
            "tonname": "Was der Laptop abspielt", "groesse": "1280", "zuletzt": "", "quelle": "meine"}


class Kacheln(QAbstractListModel):
    ROLLEN = ("vid", "name", "bild", "farbe", "fav", "laeuft", "kaputt")

    def __init__(self, z):
        super().__init__()
        self.z = z
        self.liste = []

    def roleNames(self):
        return {Qt.UserRole + i: n.encode() for i, n in enumerate(self.ROLLEN)}

    def rowCount(self, eltern=QModelIndex()):
        return 0 if eltern.isValid() else len(self.liste)

    def data(self, index, rolle=Qt.DisplayRole):
        if not index.isValid() or not 0 <= index.row() < len(self.liste):
            return None
        v, z = self.liste[index.row()], self.z
        i = rolle - Qt.UserRole
        if not 0 <= i < len(self.ROLLEN):
            return v.name if rolle == Qt.DisplayRole else None
        return (v.id, v.name, z.bild_von(v), z.farbe_von(v), v.id in z.favoriten, v.id == z.laeuft_id,
                z.kaputt.get(v.id, ""))[i]

    def setze(self, liste):
        self.beginResetModel()
        self.liste = liste
        self.endResetModel()

    def neu(self, *ids):
        for zeile, v in enumerate(self.liste):
            if v.id in ids:
                i = self.index(zeile)
                self.dataChanged.emit(i, i)


class LiveBild(QQuickPaintedItem):
    """Zeigt die verkleinerte Vorschau aus dem Bildfenster."""

    def __init__(self, eltern=None):
        super().__init__(eltern)
        self._bild = QImage()
        self.setOpaquePainting(True)
        if Zentrale.eine:
            Zentrale.eine.live.connect(self.zeige)

    def zeige(self, bild):
        self._bild = bild
        self.update()

    def paint(self, maler):
        r = self.boundingRect()
        maler.fillRect(r, Qt.black)
        if not self._bild.isNull():
            maler.setRenderHint(maler.RenderHint.SmoothPixmapTransform)
            groesse = self._bild.size().scaled(r.size().toSize(), Qt.KeepAspectRatio)
            r.adjust((r.width() - groesse.width()) / 2, (r.height() - groesse.height()) / 2,
                     -(r.width() - groesse.width()) / 2, -(r.height() - groesse.height()) / 2)
            maler.drawImage(r, self._bild)


class Helfer(QProcess):
    """Unterprozess, der JSON-Zeilen spricht."""
    zeile = Signal(dict)

    def __init__(self, eltern, skript, *args):
        super().__init__(eltern)
        self.setProgram(sys.executable)
        self.setArguments([str(HIER / skript), *map(str, args)])
        self.setProcessChannelMode(QProcess.ForwardedErrorChannel)
        self.readyReadStandardOutput.connect(self._lesen)
        self._rest = b""

    def _lesen(self):
        *zeilen, self._rest = (self._rest + bytes(self.readAllStandardOutput())).split(b"\n")
        for z in zeilen:
            try:
                self.zeile.emit(json.loads(z))
            except ValueError:
                pass

    def senden(self, **d):
        if self.state() != QProcess.NotRunning:
            self.write((json.dumps(d, ensure_ascii=False) + "\n").encode())

    def beenden(self):
        if self.state() != QProcess.NotRunning:
            self.closeWriteChannel()
            if not self.waitForFinished(1500):
                self.kill()
                self.waitForFinished(1000)


class Zentrale(QObject):
    eine = None
    live = Signal(QImage)
    stand = Signal()            # was läuft, Status, Schwarz, Bildfenster
    fortschritt_neu = Signal()
    pegel_neu = Signal()
    ton_neu = Signal()
    quellen_neu = Signal()
    ordner_neu = Signal()
    wahl_neu = Signal()         # Modus, Zeit, Überblenden, Reaktion, Größe
    ansicht_neu = Signal()
    _gefunden = Signal(list)

    def __init__(self):
        super().__init__()
        Zentrale.eine = self
        self.datei = sammlung.config_ordner() / "einstellungen.json"
        self.e = {**STANDARD, **sammlung.json_lesen(self.datei, {})}
        self._pruefe_einstellungen()
        self.favoriten = dict.fromkeys(self.e["favoriten"])
        self.kaputt = {}
        self.laeuft_id = ""
        self.schwarz_an = False
        self.vollbild_an = False
        self.offen = False
        self.meldung = ""
        self.fps_wert = 0.0
        self.versteckt = False
        self.pegel_werte = [0.0, 0.0, 0.0]
        self.still_da = False
        self.seit = 0.0
        self.takt_zeit = time.monotonic()
        self.lebt = time.monotonic()
        self.abstuerze = []
        self.geladen_um = 0.0
        self.quellen_liste = []
        self.quellen_offen = False
        self._messer = {}
        self.ansicht, self.suchtext, self.ausgeklappt = "meine", "", False
        self.quelle_laeuft, self.schnappschuss = self.e["quelle"], []

        self.bilder = sammlung.cache_ordner() / "bilder"
        self.bilder.mkdir(parents=True, exist_ok=True)
        self.farben_datei = sammlung.cache_ordner() / "farben.json"
        self.farben = sammlung.json_lesen(self.farben_datei, {})
        self._bildnamen = {}
        self.model = Kacheln(self)
        self.sammeln()

        self.speicher = QTimer(self, singleShot=True, interval=400)
        self.speicher.timeout.connect(self.speichern)
        self.takt = QTimer(self, interval=200)
        self.takt.timeout.connect(self.tick)
        self.takt.start()
        self.ton_takt = QTimer(self, interval=3000)
        self.ton_takt.timeout.connect(self.quellen_suchen)
        self.ton_takt.start()
        self._gefunden.connect(self.quellen_da)
        self.stand.connect(self.fortschritt_neu)

        sammlung.eigener_ordner().mkdir(parents=True, exist_ok=True)
        self.waechter = QFileSystemWatcher([str(sammlung.eigener_ordner())], self)
        self.nachsehen = QTimer(self, singleShot=True, interval=500)
        self.nachsehen.timeout.connect(self.sammeln)
        self.waechter.directoryChanged.connect(lambda _: self.nachsehen.start())

        self.maler = None
        self.maler_offen, self.maler_wunsch, self.einzeln = [], [], []
        self.maler_langsam = False
        self.wunsch_takt = QTimer(self, singleShot=True, interval=150)
        self.wunsch_takt.timeout.connect(self.maler_auftrag)
        self.sichtbar = (0, 11)

        self.bild = None
        self.bild_starten()
        self.quellen_suchen()
        erstes = self.visuals.get(self.e["zuletzt"])
        if not erstes:
            self.quelle_laeuft = "meine" if self.meine else "projectm"
            erstes = next(iter(self.spielliste()), None)
        if erstes:
            self.ansicht = self.quelle_laeuft if not self.quelle_laeuft.startswith("suche") else erstes.ordner
            self.ausgeklappt = self.ansicht.startswith("projectm")
            self.spiele(erstes, sofort=True)
        self.zeige_liste()

    # ---------- Einstellungen ----------
    def _pruefe_einstellungen(self):
        e = self.e
        gut = {"modus": lambda w: w in ("hand", "zeit", "beat"), "zeit": lambda w: w in ZEITEN,
               "blende": lambda w: isinstance(w, int) and 0 <= w <= 8,
               "reaktion": lambda w: isinstance(w, int) and 0 <= w <= 4, "groesse": lambda w: w in GROESSEN,
               "favoriten": lambda w: isinstance(w, list) and all(isinstance(x, str) for x in w)}
        for k, sonst in STANDARD.items():
            if type(e[k]) is not type(sonst) or not gut.get(k, lambda w: True)(e[k]):
                e[k] = sonst

    def merke(self, **werte):
        self.e.update(werte)
        self.speicher.start()

    def speichern(self):
        self.e["favoriten"] = list(self.favoriten)
        try:
            sammlung.json_schreiben(self.datei, self.e)
        except OSError as f:
            print("Einstellungen nicht gespeichert:", f, file=sys.stderr)

    # ---------- Sammlung ----------
    def sammeln(self):
        self.meine = sammlung.eigene()
        if not hasattr(self, "mit"):
            self.mit = sammlung.mitgelieferte()
            self.unterordner = {}
            for v in self.mit:
                self.unterordner[v.ordner] = self.unterordner.get(v.ordner, 0) + 1
        self.visuals = {v.id: v for v in self.meine + self.mit}
        self._bildnamen.clear()
        self.zeige_liste()

    def liste_von(self, ort):
        if ort == "favoriten":
            return [self.visuals[i] for i in self.favoriten if i in self.visuals]
        if ort == "meine":
            return self.meine
        if ort == "projectm":
            return self.mit
        return [v for v in self.mit if v.ordner == ort]

    def spielliste(self):
        if self.quelle_laeuft.startswith("suche"):
            return [self.visuals[i] for i in self.schnappschuss if i in self.visuals]
        return self.liste_von(self.quelle_laeuft)

    def zeige_liste(self):
        worte = self.suchtext.casefold().split()
        if worte:
            liste = [v for v in self.meine + self.mit if all(w in v.suche for w in worte)]
        else:
            liste = self.liste_von(self.ansicht)
        self.model.setze(liste)
        self.ansicht_neu.emit()
        self.ordner_neu.emit()
        self.maler_wuenschen()

    # ---------- Vorschaubilder ----------
    def bilddatei(self, v):
        if v.id not in self._bildnamen:
            try:
                s = os.stat(v.pfad)
                kennung = f"{v.pfad}|{s.st_size}|{int(s.st_mtime)}|2"
            except OSError:
                kennung = v.pfad
            name = hashlib.sha1(kennung.encode()).hexdigest()[:20]
            self._bildnamen[v.id] = [name, (self.bilder / (name + ".jpg")).exists()]
        return self._bildnamen[v.id]

    def bild_von(self, v):
        name, da = self.bilddatei(v)
        return QUrl.fromLocalFile(str(self.bilder / (name + ".jpg"))).toString() if da else ""

    def farbe_von(self, v):
        return self.farben.get(self.bilddatei(v)[0], GRAU)

    @Slot(int, int)
    def sichtbar_ist(self, von, bis):
        self.sichtbar = (von, bis)
        self.maler_wuenschen()

    def maler_wuenschen(self):
        if hasattr(self, "wunsch_takt"):
            self.wunsch_takt.start()

    def maler_auftrag(self):
        von, bis = self.sichtbar
        wunsch = self.model.liste[max(0, von):bis + 1]
        jetzt = self.visuals.get(self.laeuft_id)
        if jetzt:
            wunsch = [jetzt, *wunsch]
        self.maler_wunsch = [v for v in dict.fromkeys(wunsch) if not self.bilddatei(v)[1] and v.id not in self.kaputt]
        if self.einzeln:                       # nach einem Absturz: Verdächtige einzeln
            liste, zugleich = self.einzeln, 1
        else:
            liste, zugleich = self.maler_wunsch, 2
        if not liste:
            if self.maler:
                self.maler.senden(auftrag=[])
            return
        if not self.maler:
            self.maler = Helfer(self, "vorschau.py", *self.preset_orte())
            self.maler.zeile.connect(self.maler_antwort)
            self.maler.finished.connect(self.maler_weg)
            self.maler.start()
        self.maler.senden(auftrag=[[v.id, v.pfad, str(self.bilder / (self.bilddatei(v)[0] + ".jpg"))] for v in liste],
                          zugleich=zugleich, langsam=self.maler_langsam)

    def maler_antwort(self, d):
        v = self.visuals.get(d.get("id"))
        if d.get("beginnt"):
            self.maler_offen.append(d["id"])
            return
        if d.get("id") in self.maler_offen:
            self.maler_offen.remove(d["id"])
        self.einzeln = [x for x in self.einzeln if x.id != d.get("id")]
        if not v:
            return
        if "fehler" in d:
            self.kaputt[v.id] = "Lässt sich nicht laden"
        else:
            name = self.bilddatei(v)[0]
            self._bildnamen[v.id][1] = True
            self.farben[name] = d["farbe"]
            sammlung.json_schreiben(self.farben_datei, self.farben)
        self.model.neu(v.id)
        if v.id == self.laeuft_id:
            self.stand.emit()
        if not self.maler_offen and not self.einzeln:
            self.maler_wuenschen()

    def maler_weg(self, *_):
        offen, self.maler_offen = self.maler_offen, []
        self.maler = None
        if len(offen) == 1:
            self.kaputt[offen[0]] = "Stürzt ab"
            self.einzeln = [x for x in self.einzeln if x.id != offen[0]]
            self.model.neu(offen[0])
        elif offen:
            self.einzeln = [self.visuals[i] for i in offen if i in self.visuals]
        else:
            print("Vorschaubilder gehen hier nicht", file=sys.stderr)
            return
        self.maler_wuenschen()

    def preset_orte(self):
        orte = [HIER.parent / "visuals", sammlung.eigener_ordner(), sammlung.mitgeliefert_ordner()]
        return [o for o in orte if o]

    # ---------- Bildfenster ----------
    def bild_starten(self):
        self.bild = Helfer(self, "bild.py", *self.preset_orte())
        self.bild.zeile.connect(self.bild_meldet)
        self.bild.finished.connect(self.bild_weg)
        self.lebt = time.monotonic() + 15      # Anlauf
        self.bild.start()
        b, h = GROESSEN[self.e["groesse"]]
        self.bild.senden(cmd="groesse", b=b, h=h)
        self.bild.senden(cmd="reaktion", stufe=self.e["reaktion"])
        self.bild.senden(cmd="schwarz", an=self.schwarz_an)
        self.ton_senden()
        self.offen = True

    def bild_meldet(self, d):
        ev = d.get("ev")
        self.lebt = max(self.lebt, time.monotonic())
        if ev == "bild":
            self.live.emit(QImage.fromData(base64.b64decode(d["jpg"]), "JPG"))
        elif ev == "pegel":
            self.pegel_werte = d["w"]
            self.pegel_neu.emit()
            if d["still"] != self.still_da:
                self.still_da = d["still"]
                self.ton_neu.emit()
            if d["beat"] and self.e["modus"] == "beat" and not self.schwarz_an and self.seit >= BEAT_PAUSE:
                self.schritt(1)
        elif ev == "fps":
            self.fps_wert = d["wert"] if d["sichtbar"] and not self.schwarz_an else 0.0
            self.versteckt = not d["sichtbar"]
            langsam = 0 < self.fps_wert < 25       # dann haben die Vorschaubilder Zeit
            if langsam != self.maler_langsam:
                self.maler_langsam = langsam
                if self.maler:
                    self.maler.senden(langsam=langsam)
            self.stand.emit()
        elif ev == "geladen":
            self.geladen_um = time.monotonic()
        elif ev == "fehler":
            self.ist_kaputt(self.laeuft_id, "Lässt sich nicht laden")
        elif ev == "vollbild":
            self.vollbild_an = d["an"]
            self.stand.emit()
        elif ev == "zu":
            self.offen = False

    def ist_kaputt(self, vid, text):
        v = self.visuals.get(vid)
        if not v:
            return
        self.kaputt[vid] = text
        self.model.neu(vid)
        self.meldung = f"„{v.name}“ geht nicht, übersprungen"
        QTimer.singleShot(6000, self.meldung_weg)
        self.schritt(1)

    def meldung_weg(self):
        self.meldung = ""
        self.stand.emit()

    def bild_weg(self, *_):
        """Bildfenster beendet: vom Nutzer geschlossen oder abgestürzt."""
        self.bild = None
        self.vollbild_an = False
        self.fps_wert, self.pegel_werte, self.versteckt = 0.0, [0.0, 0.0, 0.0], False
        self.pegel_neu.emit()
        self.live.emit(QImage())
        if self.offen:
            jetzt = time.monotonic()
            self.abstuerze = [t for t in self.abstuerze if jetzt - t < 60] + [jetzt]
            if len(self.abstuerze) > 5:
                self.offen = False
                self.meldung = "Bildfenster startet nicht. Starte „projectm-bedienung“ im Terminal, dort steht warum."
            else:
                schuldig = self.laeuft_id if jetzt - self.geladen_um < 5 else ""
                self.bild_starten()
                if schuldig:
                    self.ist_kaputt(schuldig, "Stürzt ab")
                else:
                    self.nochmal()
        self.stand.emit()

    def nochmal(self):
        v = self.visuals.get(self.laeuft_id)
        if v:
            self.bild.senden(cmd="laden", pfad=v.pfad, dauer=0)

    @Slot()
    def bild_oeffnen(self):
        if self.bild is None:
            self.abstuerze, self.meldung = [], ""
            self.bild_starten()
            self.nochmal()
            self.stand.emit()

    @Slot(str)
    def vollbild(self, mein_bildschirm):
        if self.bild:
            self.bild.senden(cmd="vollbild", an=not self.vollbild_an, nicht_auf=mein_bildschirm)

    # ---------- Abspielen ----------
    def spiele(self, v, sofort=False):
        alt, self.laeuft_id = self.laeuft_id, v.id
        self.seit = 0.0
        self.geladen_um = time.monotonic()
        if self.bild:
            self.bild.senden(cmd="laden", pfad=v.pfad, dauer=0 if sofort else self.e["blende"])
        self.model.neu(alt, v.id)
        self.merke(zuletzt=v.id, quelle="meine" if self.quelle_laeuft.startswith("suche") and v.ordner == "meine"
                   else v.ordner if self.quelle_laeuft.startswith("suche") else self.quelle_laeuft)
        self.maler_wuenschen()
        self.stand.emit()
        self.fortschritt_neu.emit()

    @Slot(str)
    def waehle(self, vid):
        v = self.visuals.get(vid)
        if not v:
            return
        if self.suchtext.strip():
            self.quelle_laeuft = "suche"
            self.schnappschuss = [x.id for x in self.model.liste]
        else:
            self.quelle_laeuft = self.ansicht
        self.kaputt.pop(vid, None)
        if self.schwarz_an:
            self.schwarz()
        if vid != self.laeuft_id:
            self.spiele(v)
        else:
            self.seit = 0.0
            self.nochmal() if self.meldung else None
            self.stand.emit()

    @Slot(int)
    def schritt(self, wohin):
        liste = self.spielliste()
        gut = [v for v in liste if v.id not in self.kaputt]
        if not gut:
            self.quelle_laeuft = "meine"
            gut = [v for v in self.meine if v.id not in self.kaputt]
        if not gut:
            self.stand.emit()
            return
        ids = [v.id for v in liste]
        if self.laeuft_id in ids:
            i = ids.index(self.laeuft_id)
            for _ in ids:
                i = (i + wohin) % len(ids)
                if ids[i] not in self.kaputt:
                    break
            ziel = self.visuals[ids[i]]
        else:
            ziel = gut[0 if wohin > 0 else -1]
        if ziel.id == self.laeuft_id:
            self.seit = 0.0
            return
        self.spiele(ziel)

    @Slot()
    def schwarz(self):
        self.schwarz_an = not self.schwarz_an
        if self.bild:
            self.bild.senden(cmd="schwarz", an=self.schwarz_an)
        self.stand.emit()

    def tick(self):
        jetzt = time.monotonic()
        dt, self.takt_zeit = min(1.0, jetzt - self.takt_zeit), jetzt
        if self.bild and jetzt - self.lebt > 15:
            print("Bildfenster antwortet nicht, Neustart", file=sys.stderr)
            self.lebt = jetzt + 15
            self.geladen_um = jetzt
            self.bild.kill()
            return
        if self.schwarz_an or not self.offen or self.e["modus"] == "hand":
            return
        self.seit += dt
        if self.e["modus"] == "zeit" and self.seit >= self.e["zeit"]:
            self.schritt(1)
        self.fortschritt_neu.emit()

    # ---------- Ton ----------
    def quellen_suchen(self):
        threading.Thread(target=lambda: self._gefunden.emit(ton.quellen()), daemon=True).start()

    def quellen_da(self, liste):
        alt, self.quellen_liste = self.quellen_liste, liste
        gewaehlt = next((q for q in liste if q["id"] == self.e["ton"]), None)
        if gewaehlt and gewaehlt["name"] != self.e["tonname"]:
            self.merke(tonname=gewaehlt["name"])
        if [(q["id"], q["geraet"], q["hinweis"]) for q in alt] != [(q["id"], q["geraet"], q["hinweis"]) for q in liste]:
            self.ton_senden()
            self.ton_neu.emit()
            self.messer_stellen()
            self.quellen_neu.emit()

    def ton_senden(self):
        if not self.bild:
            return
        q = next((q for q in self.quellen_liste if q["id"] == self.e["ton"]), None)
        geraet = q["geraet"] if q else "@DEFAULT_MONITOR@" if self.e["ton"] == ton.LAPTOP else self.e["ton"]
        self.bild.senden(cmd="ton", geraet=geraet)

    @Slot(str)
    def ton_waehlen(self, id_):
        q = next((q for q in self.quellen_liste if q["id"] == id_), None)
        if q:
            self.merke(ton=id_, tonname=q["name"])
            self.ton_senden()
            self.ton_neu.emit()
            self.quellen_neu.emit()

    @Slot(bool)
    def quellen_zeigen(self, an):
        self.quellen_offen = an
        if an:
            self.quellen_suchen()
        self.messer_stellen()

    def messer_stellen(self):
        """Solange die Auswahl offen ist, wird jede Quelle kurz mitgehört, um ihren Pegel zu zeigen."""
        soll = {q["id"]: q["geraet"] for q in self.quellen_liste} if self.quellen_offen else {}
        for id_ in [i for i, m in self._messer.items() if m.geraet != soll.get(i)]:
            self._messer.pop(id_).zu()
        for id_, geraet in soll.items():
            if id_ not in self._messer:
                self._messer[id_] = Messer(self, geraet)

    @Slot(str, result=float)
    def pegel_von(self, id_):
        m = self._messer.get(id_)
        return m.pegel() if m else 0.0

    # ---------- Wahl ----------
    @Slot(str)
    def favorit(self, vid):
        if vid in self.favoriten:
            del self.favoriten[vid]
        else:
            self.favoriten[vid] = None
        self.speicher.start()
        if self.ansicht == "favoriten" and not self.suchtext.strip():
            self.zeige_liste()
        else:
            self.model.neu(vid)
            self.ordner_neu.emit()

    @Slot(str)
    def ordner_waehlen(self, id_):
        if id_ == "projectm":
            self.ausgeklappt = not self.ausgeklappt if self.ansicht == "projectm" and not self.suchtext else True
        self.ansicht, self.suchtext = id_, ""
        self.zeige_liste()

    @Slot(str)
    def suchen(self, text):
        if text != self.suchtext:
            self.suchtext = text
            self.zeige_liste()

    @Slot()
    def eigene_oeffnen(self):
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(sammlung.eigener_ordner())))

    @Slot(str)
    def setze_modus(self, m):
        self.seit = 0.0
        self.merke(modus=m)
        self.wahl_neu.emit()
        self.fortschritt_neu.emit()

    @Slot(int)
    def setze_zeit(self, s):
        self.seit = 0.0
        self.merke(zeit=s)
        self.wahl_neu.emit()
        self.fortschritt_neu.emit()

    @Slot(int)
    def setze_blende(self, s):
        self.merke(blende=s)
        self.wahl_neu.emit()

    @Slot(int)
    def setze_reaktion(self, s):
        self.merke(reaktion=s)
        if self.bild:
            self.bild.senden(cmd="reaktion", stufe=s)
        self.wahl_neu.emit()

    @Slot(str)
    def setze_groesse(self, g):
        self.merke(groesse=g)
        if self.bild:
            b, h = GROESSEN[g]
            self.bild.senden(cmd="groesse", b=b, h=h)
        self.wahl_neu.emit()

    # ---------- fürs Fenster ----------
    def _name(self):
        v = self.visuals.get(self.laeuft_id)
        return v.name if v else "Kein Visual gefunden"

    def _farbe(self):
        v = self.visuals.get(self.laeuft_id)
        return self.farbe_von(v) if v else GRAU

    def _status(self):
        if self.meldung:
            return self.meldung
        if not self.offen:
            return "Bildfenster ist zu"
        if self.schwarz_an:
            return "Bild ist schwarz"
        if self.versteckt:
            return "Bildfenster ist nicht zu sehen und steht still"
        if self.e["modus"] == "zeit":
            rest = max(1, round(self.e["zeit"] - self.seit + 0.4))
            return f"Wechselt in {rest} s" if rest < 100 else f"Wechselt in {round(rest / 60)} min"
        if self.e["modus"] == "beat":
            rest = BEAT_PAUSE - self.seit
            return "Wechselt beim nächsten starken Beat" if rest <= 0 else f"Wechselt beim Beat, frühestens in {int(rest) + 1} s"
        return "Bleibt, bis du wechselst"

    def _fortschritt(self):
        ganz = {"zeit": self.e["zeit"], "beat": BEAT_PAUSE}.get(self.e["modus"])
        return min(1.0, self.seit / ganz) if ganz else 0.0

    def _hinweis(self):
        such = self.suchtext.strip()
        if such:
            return "" if self.model.liste else f"Nichts gefunden für „{such}“."
        if self.ansicht == "favoriten" and not self.model.liste:
            return "Noch keine Favoriten. Klick bei einem Visual auf den Stern."
        if self.ansicht.startswith("projectm") and not self.mit:
            return "Keine mitgelieferten Visuals gefunden. Sie kommen mit dem Paket „projectm“: sudo pacman -S projectm"
        return ""

    def _ordner(self):
        such = bool(self.suchtext.strip())
        f = lambda id_, name, zahl, unter=False: {"id": id_, "name": name, "zahl": zahl, "unter": unter,
                                                  "an": not such and self.ansicht == id_, "auf": id_ == "projectm"}
        liste = [f("favoriten", "Favoriten", sum(i in self.visuals for i in self.favoriten)),
                 f("meine", "Meine Visuals", len(self.meine)), f("projectm", "Mitgeliefert", len(self.mit))]
        if self.ausgeklappt:
            liste += [f(o, sammlung.ordnername(o), n, True)
                      for o, n in sorted(self.unterordner.items(), key=lambda x: -x[1])]
        return liste

    def _tonhinweis(self):
        q = next((q for q in self.quellen_liste if q["id"] == self.e["ton"]), None)
        if self.quellen_liste and not q:
            return "Diese Quelle ist nicht angeschlossen. Wähl eine andere."
        if self.still_da:
            return "Hier kommt gerade kein Ton an. Spiel etwas ab oder wähl eine andere Quelle."
        return ""

    kacheln = Property(QObject, lambda s: s.model, constant=True)
    name = Property(str, _name, notify=stand)
    farbe = Property(str, _farbe, notify=stand)
    istSchwarz = Property(bool, lambda s: s.schwarz_an, notify=stand)
    istVollbild = Property(bool, lambda s: s.vollbild_an, notify=stand)
    bildOffen = Property(bool, lambda s: s.offen, notify=stand)
    fps = Property(int, lambda s: round(s.fps_wert), notify=stand)
    status = Property(str, _status, notify=fortschritt_neu)
    fortschritt = Property(float, _fortschritt, notify=fortschritt_neu)
    pegel = Property(list, lambda s: s.pegel_werte, notify=pegel_neu)
    tonName = Property(str, lambda s: s.e["tonname"], notify=ton_neu)
    tonId = Property(str, lambda s: s.e["ton"], notify=ton_neu)
    tonHinweis = Property(str, _tonhinweis, notify=ton_neu)
    quellen = Property(list, lambda s: s.quellen_liste, notify=quellen_neu)
    ordner = Property(list, _ordner, notify=ordner_neu)
    ansichtId = Property(str, lambda s: s.ansicht, notify=ansicht_neu)
    ausklapp = Property(bool, lambda s: s.ausgeklappt, notify=ordner_neu)
    suche = Property(str, lambda s: s.suchtext, notify=ansicht_neu)
    hinweis = Property(str, _hinweis, notify=ansicht_neu)
    modus = Property(str, lambda s: s.e["modus"], notify=wahl_neu)
    zeit = Property(int, lambda s: s.e["zeit"], notify=wahl_neu)
    blende = Property(int, lambda s: s.e["blende"], notify=wahl_neu)
    reaktion = Property(int, lambda s: s.e["reaktion"], notify=wahl_neu)
    groesse = Property(str, lambda s: s.e["groesse"], notify=wahl_neu)

    def ende(self):
        self.offen = False
        self.speichern()
        self.quellen_offen = False
        self.messer_stellen()
        for p in (self.bild, self.maler):
            if p:
                p.blockSignals(True)
                p.beenden()


class Messer(QProcess):
    """Hört eine Quelle leise mit und liefert ihren Pegel."""

    def __init__(self, eltern, geraet):
        super().__init__(eltern)
        self.geraet = geraet
        self._pegel, self._um = 0.0, time.monotonic()
        self.readyReadStandardOutput.connect(self._lesen)
        cmd, *args = ton.parec(geraet, rate=8000, kanaele=1, latenz=60)
        self.start(cmd, args)

    def _lesen(self):
        roh = bytes(self.readAllStandardOutput())
        x = np.frombuffer(roh[:len(roh) // 4 * 4], np.float32)
        if len(x):
            db = 20 * np.log10(max(float(np.abs(x).max()), 1e-6))
            self._pegel = max(self.pegel(), min(1.0, max(0.0, 1 + db / 54)))
            self._um = time.monotonic()

    def pegel(self):
        return max(0.0, self._pegel - (time.monotonic() - self._um) * 1.2)

    def zu(self):
        self.terminate()
        self.finished.connect(self.deleteLater)


def starte():
    """Baut Programm und Fenster auf. Gibt (app, zentrale, engine) zurück."""
    app = QGuiApplication(sys.argv)
    app.setApplicationName("projectm-bedienung")
    app.setApplicationDisplayName("projectM Bedienung")
    app.setDesktopFileName("projectm-bedienung")
    app.setWindowIcon(QIcon(str(HIER / "symbol.svg")))
    for datei in sorted((HIER / "schrift").glob("*.woff")):
        QFontDatabase.addApplicationFont(str(datei))
    schrift = QFont("IBM Plex Sans Condensed")
    schrift.setPixelSize(16)
    app.setFont(schrift)
    zentrale = Zentrale()
    app.aboutToQuit.connect(zentrale.ende)
    for s in (signal.SIGINT, signal.SIGTERM):
        signal.signal(s, lambda *_: app.quit())
    qmlRegisterType(LiveBild, "Bedienung", 1, 0, "LiveBild")
    engine = QQmlApplicationEngine()
    engine.rootContext().setContextProperty("app", zentrale)
    engine.load(QUrl.fromLocalFile(str(HIER / "oberflaeche" / "Bedienung.qml")))
    if not engine.rootObjects():
        zentrale.ende()
        raise SystemExit("Die Oberfläche startet nicht. Fehlt das Paket qt6-declarative?")
    return app, zentrale, engine


def main():
    app, _zentrale, engine = starte()
    code = app.exec()
    del engine
    return code


if __name__ == "__main__":
    sys.exit(main())
