# Lichtsteuerung

Zentrale Steuerung für alle WLED-Geräte im Proberaum (Röhren, Fackeln, Pflanzen, später Pixel-Vorhang) und für geliehene WLED-Geräte. Das Programm berechnet alle Effekte selbst und streamt sie per DDP (Distributed Display Protocol) an die ESPs. WLED ist dabei nur noch Empfänger.

Arbeitstitel, Name folgt. Der vollständige Plan steht in [`docs/projektplan.md`](docs/projektplan.md).

## Stand: Phase 1 – Pipeline

| Baustein | Stand |
|---|---|
| Geräte finden per mDNS (Multicast DNS) oder Subnetz-Scan | ✅ |
| Eigene Geräte über das optionale Namensschema `adegan-<Ziffer><Nr>`, fremde und geliehene WLED-Geräte mit Werten aus WLED selbst | ✅ |
| Geräte-Config mit Netzteil-Gruppen, Raum-Position und Form (für Phase 2) | ✅ |
| Render-Schleife im eigenen Thread, fester Takt (Standard 50 Bilder/s) | ✅ |
| DDP-Sender (Port 4048, große Geräte automatisch auf mehrere Pakete verteilt) | ✅ |
| Strombegrenzung pro Gerät und pro Netzteil | ✅ |
| Helligkeitsgrenze pro Gerät bzw. Typ (z. B. Röhren gedeckelt, damit der Floor nicht überstrahlt) | ✅ |
| Testeffekte: Aus, Einfarbig, Regenbogen, Lauflicht, Verlauf, Identifizieren (Blinken) | ✅ |
| Datenordner mit Git-Versionierung | ✅ |
| WLED-Status (erreichbar, empfängt Stream, WLAN-Signal, Pixelanzahl stimmt) | ✅ |
| Setup-Seite im Browser mit Live-Vorschau | ✅ |
| WLED-Simulator zum Testen ohne Hardware | ✅ |

Noch nicht drin, laut Plan später: Effekt-Engine mit Ebenen und Raumansicht (Phase 2), Audio (3), Szenen und Ausfall-Fallback (4), Live-Oberfläche als App und PIN-Schutz (5).

## Installation

Voraussetzung: **Python 3.11 oder neuer**. Ab 3.11 ist der Takt unter Windows genau genug.

- **Windows ohne Adminrechte:** Installer von python.org, „Install Now" (installiert nur für den eigenen Benutzer), Haken bei „Add python.exe to PATH". Alternativ: `winget install Python.Python.3.12 --scope user`
- **macOS:** `brew install python@3.12` oder Installer von python.org
- **Linux:** Python aus der Distribution

Git ist optional, wird aber für die Versionierung der Daten gebraucht.

```powershell
# Windows (PowerShell)
git clone https://github.com/Nepromukk/proberaum.git
cd proberaum\lichtsteuerung
py -3 -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

```bash
# macOS / Linux
git clone https://github.com/Nepromukk/proberaum.git
cd proberaum/lichtsteuerung
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Falls `Activate.ps1` wegen der Ausführungsrichtlinie blockiert wird: `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` (braucht kein Admin).

## Starten

```bash
python -m lichtsteuerung
```

Dann im Browser: <http://localhost:8080/editor>. Tablet oder Handy im selben Netz: `http://<IP des Rechners>:8080/editor` (die Adresse steht beim Start in der Konsole).

Windows fragt beim ersten Start nach der Firewall: **Private Netzwerke erlauben**, sonst erreichen Tablet und mDNS-Suche den Rechner nicht.

Optionen: `--data <Ordner>` (Datenordner), `--port 8080`, `--no-git`, `-v` (ausführliche Ausgabe). Geräte nur suchen, ohne Server: `python -m lichtsteuerung discover` bzw. `python -m lichtsteuerung discover --scan 192.168.50.0/24`.

> ⚠️ Noch kein PIN-Schutz (kommt in Phase 5): Jeder im selben Netz kann die Oberfläche bedienen. Nur im eigenen bzw. Licht-WLAN betreiben.

## Ohne Hardware testen: Simulator

Zweites Terminal (venv aktivieren), Server läuft schon:

```bash
python -m lichtsteuerung.sim --count 5 --register http://localhost:8080
```

Das startet fünf simulierte Röhren `adegan-101` … `adegan-105`, legt sie im Server an und zeigt ihre Pixel farbig im Terminal. Kommt 2,5 s nichts an, zeigen sie wie echtes WLED das eigene Programm (hier dunkelblau).

Ein geliehenes Fremdgerät simulieren und per „Suchen (mDNS)" finden:

```bash
python -m lichtsteuerung.sim --count 1 --prefix wled --type 9 --pixels 60 \
    --wled-name "Bar links" --maxpwr 2500 --ddp-port 4060 --http-port 8090 --mdns
```

## WLED-Geräte vorbereiten

Bis Phase 4 das automatisch erledigt, einmal pro Gerät in der WLED-Oberfläche einstellen. Die Bezeichnungen stammen aus WLED 0.14/0.15 und können je nach Version leicht abweichen.

**Config → WiFi Setup**
- *mDNS address*: z. B. `adegan-101` (eigene Geräte nach Namensschema, fremde Geräte behalten ihren Namen)
- *Disable WiFi sleep*: an (sonst ruckelt der Stream auf dem ESP8266)
- Feste IP im Licht-WLAN (am besten per DHCP-Reservierung im Router)

**Config → LED Preferences**
- LED-Anzahl (Röhre: 144) und Farbreihenfolge (WS2812B: GRB) richtig setzen. Das Programm sendet immer RGB, WLED sortiert um.
- *Automatic Brightness Limiter* ruhig eingeschaltet lassen, als zweite Sicherung. Er greift im Streaming-Betrieb nicht zuverlässig, deshalb begrenzt das Programm selbst.

**Config → Sync Interfaces → Realtime**
- *Receive UDP realtime*: an (nötig für DDP)
- *Force max brightness*: an (die Helligkeit bestimmt das Programm)
- *Disable realtime gamma correction*: an (Gammakorrektur macht ab Phase 2 das Programm)
- *Timeout*: 2500 ms (Standard). Danach kehrt WLED zum eigenen Zustand zurück.

**Ausfall-Grundlicht (bis Phase 4 von Hand):** Als normalen Zustand des Geräts ein ruhiges, dunkles Grundlicht einstellen, als Preset speichern und unter *Config → LED Preferences → Apply preset at boot* eintragen. Fällt der Rechner aus, ist der Raum dann nicht plötzlich dunkel. Das Preset sollte stromsparend sein, denn dabei greift keine Begrenzung durch das Programm.

## Eigene und fremde Geräte

- **Eigene Geräte** mit Hostname nach Namensschema (`adegan-101`) bekommen Typ, Form und Standardwerte automatisch. Die Ziffer verweist auf einen Gerätetyp (Einstellungen → Gerätetypen → `digit`).
- **Fremde oder geliehene WLED-Geräte** werden genauso gefunden. Sie bekommen Name, Pixelanzahl, Matrix-Größe und die in WLED eingestellte Stromgrenze aus dem Gerät selbst und laufen „ohne Typ". Den Typ kann man in der Oberfläche jederzeit setzen.
- Das Namensschema lässt sich in den Einstellungen abschalten oder ein anderes Präfix setzen.
- Gerätetypen sind frei definierbar (Einstellungen → Gerätetypen), z. B. ein Typ `pflanze` mit `digit: 5`.

## Strombegrenzung

Letzter Schritt vor dem Senden:

1. **Schätzung pro Bild:** Ruhestrom (1 mA pro LED) + Summe aller Kanalwerte × 20 mA (bei Wert 255). Volles Weiß ≈ 60 mA pro LED.
2. **Grenze pro Gerät:** Gerät > Typ > Standard (4 A). Röhren: 4 A, weil Hohlbuchsen 5,5×2,1 meist nur 3–5 A vertragen.
3. **Grenze pro Netzteil:** Alle Geräte am selben Netzteil teilen sich das Budget (Standard 80 % der Nennleistung, Mean Well LRS-50-5 → 8 A) und werden mit demselben Faktor gedimmt.

Die Helligkeit wird proportional gesenkt, Farben und Verläufe bleiben erhalten. Die Werte werden abgerundet, der echte Strom liegt also nie über der Schätzung. Die Oberfläche zeigt Strom pro Gerät und Netzteil und warnt, wenn ein Gerät häufig (über 20 % der Bilder) spürbar gedimmt wird.

Die **Helligkeitsgrenze** („Helligkeit max.") ist davon unabhängig: Sie ist eine gestalterische Obergrenze pro Gerät oder Typ und gilt für alles, was das Gerät zeigt.

## Datenordner und Git

Standard: `lichtsteuerung/daten/` im proberaum-Repo. Dort liegen `devices.json`, `psus.json` und `settings.json`, später auch Effekte, Szenen und Sets.

- Jede Änderung in der Oberfläche wird automatisch committet, und zwar **nur die Dateien im Datenordner**. Abschaltbar in den Einstellungen.
- `runtime.json` (letzter Zustand: Master, aktiver Effekt) wird nicht versioniert.
- Die Dateien sind von Hand bearbeitbar. Ungültige Werte meldet das Programm beim Start mit Datei und Feld.

**Abgleich zwischen Zuhause und Proberaum:**

```bash
git pull     # vor dem Arbeiten: Änderungen vom anderen Rechner holen
git push     # danach: eigene Änderungen (Code und Daten) hochladen
```

Wurde auf beiden Rechnern an denselben Daten gearbeitet, meldet `git pull` einen Konflikt. Dann im Zweifel fragen statt raten.

## Projektstruktur

```
lichtsteuerung/
  lichtsteuerung/
    __main__.py     Start, Kommandozeile
    app.py          Web-Backend: REST-API, WebSocket, Oberfläche
    core.py         gemeinsamer Kern: Konfiguration, Prüfung, Aktionen
    actions.py      zentrale Aktionen (Browser jetzt, später MIDI und Sets)
    engine.py       Render-Schleife (eigener Thread)
    power.py        Strombegrenzung
    ddp.py          DDP-Sender
    testeffects.py  Testeffekte (Phase 2: Effekt-Engine mit gleicher Schnittstelle)
    models.py       Datenmodell (pydantic)
    datastore.py    JSON-Dateien + Git
    naming.py       Namensschema und Gerätevorschläge
    discovery.py    Suche per mDNS und Subnetz-Scan
    monitor.py      WLED-Status im Hintergrund
    wled.py         WLED-JSON-API (immer ohne Proxy)
    sim.py          WLED-Simulator
    static/         Setup-Seite (HTML/JS ohne Build-Schritt)
  tests/            pytest
  docs/             Projektplan
  daten/            Datenordner (entsteht beim ersten Start)
```

## Tests

```bash
pip install pytest
python -m pytest -q
```

Die Integrationstests starten simulierte WLED-Geräte auf zufälligen Ports und prüfen den ganzen Weg: API → Render-Schleife → DDP → Simulator, inklusive Strombegrenzung, Blackout und Ausgabe aus.
