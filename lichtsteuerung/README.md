# Lichtsteuerung

Zentrale Steuerung für alle WLED-Geräte im Proberaum (Röhren, Fackeln, Pflanzen, später Pixel-Vorhang) und für geliehene WLED-Geräte. Das Programm berechnet alle Effekte selbst, ruhig oder audioreaktiv, und streamt sie per DDP (Distributed Display Protocol) an die ESPs. WLED ist dabei nur noch Empfänger.

Arbeitstitel, der Name folgt. Plan und Stand: [`docs/projektplan.md`](docs/projektplan.md). Effekt-Format: [`docs/effekt-schema.md`](docs/effekt-schema.md).

**Stand:** Phasen 1–4 sind umgesetzt und gegen einen WLED-Simulator getestet (128 automatische Tests). **An echter Hardware ist es noch nicht getestet.**

## Inhalt

- [Was es kann](#was-es-kann)
- [Installation](#installation)
- [Starten](#starten)
- [WLED-Geräte vorbereiten](#wled-geräte-vorbereiten)
- [Latenz: so gering wie möglich](#latenz-so-gering-wie-möglich)
- [Bedienung](#bedienung)
- [Start mit dem Rechner](#start-mit-dem-rechner)
- [Datenordner und Git](#datenordner-und-git)
- [Ohne Hardware testen](#ohne-hardware-testen)
- [Projektstruktur und Tests](#projektstruktur-und-tests)

## Was es kann

| Bereich | Umfang |
|---|---|
| **Geräte** | Suche per mDNS (Multicast DNS) oder Subnetz-Scan. Eigene Geräte über das optionale Namensschema `adegan-<Ziffer><Nr>`, fremde/geliehene WLED-Geräte mit Werten aus WLED selbst. Status: erreichbar, empfängt, WLAN-Signal, Pixelanzahl |
| **Ausgabe** | Render-Schleife im eigenen Thread, 60 Bilder/s plus Zusatzbilder genau auf Beats, Drops und Bass-Einsätzen. Gammakorrektur, Farbabgleich pro Gerät/Typ |
| **Sicherheit** | Strombegrenzung pro Gerät (Standard 4 A) und pro Netzteil (80 %), proportional statt abgeschnitten. Helligkeitsgrenze pro Gerät/Typ (Floor nicht überstrahlen) |
| **Effekte** | Ebenen mit Mischmodi (überdecken, addieren, multiplizieren, maskieren). 10 Generatoren: Farbverlauf, Welle, Lauflicht, Rauschen, Funkeln sowie die WLED-Nachbauten Feuer, Kerze, Theater, Meteor, Gewitter. 16 Beispiel-Effekte |
| **Modulation** | Jeder Zahlen-Parameter koppelbar an Bass/Mitten/Höhen/Gesamtpegel, Beat, Taktanfang, Drop, Build-up, LFO (Low Frequency Oscillator, Schwingung), Zufall, Fader 1–4, mit Anstieg/Abklingen. Takt-Sync für Bewegungen |
| **Audio** | Live-Eingang (Windows: WASAPI/ASIO bevorzugt, optional exklusiv), Dateien abspielen mit Zeitleiste, Spulen, Schleife, „Nächster Drop“. Aufnahme als FLAC. Beat-Erkennung mit aubio, Taktuhr mit Tap-Tempo, Breakdown/Build-up/Drop-Erkennung |
| **Raum** | Draufsicht zum Positionieren (ziehen, drehen), 3D-Ansicht, Formen Linie/Punkt/Fläche/Zylinder |
| **Szenen** | Effekte auf Geräte/Gruppen, Aktivieren mit Überblendung, „Aus aktuellen Zuweisungen“ |
| **KI** | Prompt kopieren → beliebige KI → Antwort einfügen. Die Antwort wird tolerant geprüft (Werte begrenzt, Farben repariert) und landet zuerst in der Vorschau |
| **Betrieb** | Geräte-Einrichtung auf Knopfdruck mit Vorschau, Ausfall-Grundlicht als Boot-Preset, Start mit dem Rechner (Windows ohne Adminrechte, Linux systemd) |

Noch nicht drin (laut Plan später): Live-Oberfläche als App mit Makros und PIN-Schutz (Phase 5), MIDI (6), Setlisten (7), KI per API und einfacher Editor (8).

## Installation

Voraussetzung: **Python 3.11 oder neuer**, Git für die Versionierung der Daten.

### Windows (ohne Adminrechte)

aubio (Beat-Erkennung) gibt es für Windows nur fertig über conda-forge, und zwar bis Python 3.11. Deshalb über Miniforge:

1. [Miniforge](https://github.com/conda-forge/miniforge) herunterladen und „Just Me“ installieren (kein Admin nötig)
2. „Miniforge Prompt“ öffnen:

```bat
git clone https://github.com/Nepromukk/proberaum.git
cd proberaum\lichtsteuerung
conda create -n licht -c conda-forge python=3.11 aubio
conda activate licht
pip install -r requirements.txt
```

Ohne aubio läuft alles außer der automatischen Beat-Erkennung (Tap-Tempo und feste BPM gehen trotzdem).

### Linux

```bash
sudo apt install python3-venv python3-dev build-essential libportaudio2 git   # Debian/Ubuntu
git clone https://github.com/Nepromukk/proberaum.git
cd proberaum/lichtsteuerung
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt aubio
```

### macOS

```bash
brew install python@3.12 portaudio
git clone https://github.com/Nepromukk/proberaum.git && cd proberaum/lichtsteuerung
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt aubio
```

## Starten

```bash
python -m lichtsteuerung
```

Oberfläche: <http://localhost:8080/editor>. Tablet oder Handy im selben Netz: `http://<IP des Rechners>:8080/editor` (steht beim Start in der Konsole). Windows fragt beim ersten Start nach der Firewall: **private Netzwerke erlauben**.

Optionen: `--data <Ordner>`, `--port 8080`, `--log-file <Datei>`, `--no-git`, `-v`. Geräte nur suchen: `python -m lichtsteuerung discover [--scan 192.168.50.0/24]`.

> ⚠️ Noch kein PIN-Schutz (kommt in Phase 5): Jeder im selben Netz kann die Oberfläche bedienen. Nur im eigenen bzw. Licht-WLAN betreiben.

## WLED-Geräte vorbereiten

Im Tab **Geräte** gibt es pro Gerät **Einrichten** und oben **Alle eigenen einrichten …**. Das Programm liest die Konfiguration vom Gerät, zeigt jeden Punkt mit „aktuell → Ziel“ und schreibt nur, was du anhakst. Danach liest es erneut und prüft. Fremde/geliehene Geräte werden nie automatisch angefasst.

| Punkt | Warum |
|---|---|
| Realtime-Empfang an (`if.live.en`) | ohne kommt kein DDP an |
| Realtime: maximale Helligkeit (`if.live.maxbri`) | die Helligkeit regelt das Programm |
| Realtime: Gamma in WLED aus (`if.live.no-gc`) | Gamma macht das Programm, sonst doppelt |
| Realtime-Timeout (`if.live.timeout`) | danach zeigt WLED das Ausfall-Grundlicht |
| WLAN-Schlafmodus aus (`wifi.sleep`) | **wichtig für die Latenz**, sonst 100 ms und mehr |
| Ausfall-Grundlicht als Preset 250 + Boot-Preset (`def.ps`) | fällt der Rechner aus, wird der Raum nicht dunkel |

Gibt es einen Schlüssel in der WLED-Version des Geräts nicht, wird er nicht geraten, sondern als „von Hand prüfen“ angezeigt (mit dem Weg in der WLED-Oberfläche). Manche Punkte (z. B. WLAN-Schlafmodus) wirken erst nach einem Neustart, dafür gibt es im Dialog einen Haken.

Von Hand bleiben: LED-Anzahl und Farbreihenfolge in WLED (*LED Preferences*), feste IP im Licht-WLAN (DHCP-Reservierung), und WLEDs eigene Strombegrenzung (*Automatic Brightness Limiter*) als zweite Sicherung eingeschaltet lassen. Im Ausfall-Grundlicht begrenzt nur WLED selbst, deshalb ist es standardmäßig dunkel (15 %).

## Latenz: so gering wie möglich

Der Weg vom Ton bis zum Licht, mit den Maßnahmen im Programm:

| Abschnitt | Typisch | Was das Programm tut |
|---|---|---|
| Soundkarten-Treiber | Windows MME 50–100 ms, WASAPI ca. 10 ms, WASAPI exklusiv/ASIO 3–5 ms, Linux ALSA/PipeWire 3–10 ms | bevorzugt unter Windows ASIO/WASAPI statt MME, optional exklusiv |
| Audioblock | 5,8 ms | 256 Samples pro Block |
| Analyse | unter 0,2 ms | Bandfilter im Zeitbereich statt FFT-Fenster (Fast Fourier Transform, würde 20–50 ms verschmieren) |
| Warten auf das nächste Bild | 0 ms | Drops und Bass-Einsätze lösen sofort ein Bild aus. Beats sagt die Taktuhr voraus, das Bild kommt genau zum Beat (plus Latenzausgleich, Standard 30 ms früher) |
| Senden + WLAN + ESP | ca. 5–15 ms | nur mit WLAN-Schlafmodus aus. 144 LEDs übertragen dauert am ESP ca. 4,3 ms |

Die Software-Strecke wird **gemessen** (Tab Audio → Analyse): Zeit vom Eintreffen eines Audioblocks bis das Bild gerechnet ist. Im Test mit Datei-Wiedergabe: Ø 3 ms. Live kommt die Treiberlatenz dazu.

Was du für noch weniger tun kannst, absteigend nach Wirkung:

1. **WLAN-Schlafmodus auf allen ESPs aus** (Einrichten-Dialog)
2. **USB-Soundkarte am Pult** statt Klinke, unter Windows mit „Exklusiv-Modus“ (Tab Audio) oder ASIO-Treiber. Unter Linux ist der Treiber von Haus aus schnell
3. **Eigener 2,4-GHz-Access-Point** nur fürs Licht, Rechner per LAN-Kabel daran
4. **ESP32 statt D1 Mini (ESP8266)**, für die größte Wirkung mit LAN-Anschluss (z. B. WT32-ETH01, QuinLED-Boards). Damit fällt WLAN als größter Unsicherheitsfaktor weg
5. Latenzausgleich (Tab Audio → Feineinstellung) so einstellen, dass Beat-Blitze genau mit dem Kick kommen

## Bedienung

| Tab | Wofür |
|---|---|
| **Raum** | Geräte positionieren (Draufsicht: ziehen = verschieben, Mausrad = drehen), 3D-Ansicht mit Live-Farben, Effekte zuweisen |
| **Szenen** | Szene antippen = Überblendung dorthin. Szenen bauen, „Aus aktuellen Zuweisungen“ übernehmen |
| **Effekte** | Bibliothek und Editor: Ebenen, Mischmodi, Modulation, Takt-Sync. Änderungen erscheinen zuerst in der Vorschau, „Live schalten“ bringt sie auf die Lampen, „Live bearbeiten“ macht jede Änderung sofort sichtbar. Unten: Mit KI bauen |
| **Audio** | Quelle (Live-Eingang oder Datei), Tempo mit Tap (Taste **T** geht überall), Pegel, Abschnitt (Breakdown/Build-up/Drop), Aufnahme, Dateien mit Zeitleiste, Fader 1–4, Feineinstellung |
| **Geräte** | Suchen, Einrichten, Farbabgleich, Netzteile, Strom pro Gerät/Netzteil |
| **Einstellungen** | Bildrate, Gamma, Raummaße, Strom, Namensschema, Gerätetypen, Ausfall-Grundlicht |

**Zu Hause vorbereiten:** Set-Mitschnitt im Tab Audio hochladen und öffnen. Die Vorab-Analyse zeigt Breakdowns (blau), Build-ups (gelb) und Drops (rot) auf der Zeitleiste. „Nächster Drop“ springt 4 Takte davor, Shift + Ziehen auf der Zeitleiste setzt eine Schleife. Beim Springen übernimmt die Live-Analyse die Vorgeschichte aus der Vorab-Analyse, Drops werden deshalb auch direkt nach dem Springen erkannt. Die Lichter reagieren genau wie live, auf echten Geräten oder nur in der Raumansicht (Schalter „Ausgabe“ oben).

**Eigene und fremde Geräte:** Hostnamen nach Namensschema (`adegan-101`) bekommen Typ und Standardwerte automatisch. Fremde WLED-Geräte bekommen Name, Pixelanzahl, Matrix-Größe und Stromgrenze aus WLED und laufen „ohne Typ“. Gerätetypen sind frei definierbar (Einstellungen → Gerätetypen, z. B. `pflanze` mit `digit: 5`).

**Strombegrenzung:** Ruhestrom (1 mA/LED) + Kanalwerte × 20 mA bei 255. Grenze pro Gerät (Gerät > Typ > Standard 4 A), dann pro Netzteil (alle Geräte am selben Netzteil teilen sich 80 % der Nennleistung). Die Helligkeit wird proportional gesenkt, die Werte werden abgerundet: Der echte Strom liegt nie über der Schätzung.

## Start mit dem Rechner

```bash
python -m lichtsteuerung service install      # einrichten und gleich starten
python -m lichtsteuerung service status
python -m lichtsteuerung service uninstall
```

- **Windows:** unsichtbares Skript im Autostart-Ordner des Benutzers (kein Admin nötig), startet bei der Anmeldung und nach einem Absturz neu. Für den Raum-PC: automatische Anmeldung einrichten
- **Linux:** systemd-Benutzerdienst mit Neustart bei Absturz. Damit er schon vor der Anmeldung läuft: einmalig `sudo loginctl enable-linger <benutzer>`

Beim Start kommt der letzte Zustand zurück (Szene, Zuweisungen, Master, Live-Eingang falls in Audio → Feineinstellung aktiviert). Log: `daten/logs/lichtsteuerung.log`.

## Datenordner und Git

Standard: `lichtsteuerung/daten/` im proberaum-Repo, mit `devices.json`, `psus.json`, `settings.json`, `effects/`, `scenes/`.

- Jede Änderung in der Oberfläche wird automatisch committet, und zwar **nur der Datenordner** (abschaltbar)
- Nicht versioniert: `runtime.json` (letzter Zustand), `recordings/` (Audio), `logs/`
- Die Dateien sind von Hand bearbeitbar. Ungültige Werte meldet das Programm mit Datei und Feld

Abgleich zwischen Zuhause und Proberaum:

```bash
git pull     # vorher: Änderungen vom anderen Rechner holen
git push     # danach: eigene Änderungen hochladen
```

## Ohne Hardware testen

```bash
python -m lichtsteuerung.sim --count 5 --register http://localhost:8080
```

Fünf simulierte Röhren `adegan-101` … `adegan-105` mit farbiger Terminal-Anzeige. Sie beantworten auch Konfiguration und Presets wie WLED, die Einrichtung lässt sich also testen. Ein Leihgerät simulieren: `--prefix wled --type 9 --pixels 60 --wled-name "Bar links" --maxpwr 2500 --ddp-port 4060 --http-port 8090 --mdns`.

## Projektstruktur und Tests

```
lichtsteuerung/
  lichtsteuerung/
    __main__.py     Start, Kommandozeile (serve, discover, service, schema-doc)
    app.py          Web-Backend: REST-API, WebSocket, Oberfläche
    core.py         gemeinsamer Kern: Konfiguration, Prüfung, Aktionen, Szenen, Einrichtung
    engine.py       Render-Schleife (eigener Thread)
    effects/        Effekt-Format, Generatoren, Modulation, Prüfung, KI-Prompt, Beispiele
    audio/          Analyse, Taktuhr, Quellen, Vorab-Analyse
    scenes.py       Szenen
    wled_setup.py   Geräte-Einrichtung
    service.py      Start mit dem Rechner
    power.py, ddp.py, geometry.py, models.py, datastore.py, library.py, …
    sim.py          WLED-Simulator
    static/         Oberfläche (HTML/JS-Module ohne Build-Schritt)
  tests/            pytest (128 Tests, inkl. Ende-zu-Ende gegen den Simulator)
  docs/             Projektplan, Effekt-Format
  daten/            Datenordner (entsteht beim ersten Start)
```

```bash
pip install pytest
python -m pytest -q
```
