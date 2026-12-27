# Lichtsteuerung

Zentrale Steuerung für alle WLED-Geräte im Proberaum (Röhren, Fackeln, Pflanzen, später Pixel-Vorhang) und für geliehene WLED-Geräte. Das Programm berechnet alle Effekte selbst, ruhig oder audioreaktiv, und streamt sie per DDP (Distributed Display Protocol) an die ESPs. WLED ist dabei nur noch Empfänger.

[![Lichtsteuerung für Windows herunterladen](https://img.shields.io/badge/⬇_Download-Lichtsteuerung_für_Windows-5b9cff?style=for-the-badge&logo=windows&logoColor=white)](https://github.com/Nepromukk/proberaum/releases/latest/download/Lichtsteuerung-Setup.exe)

[![Installer für Linux und macOS](https://img.shields.io/badge/⬇_Download-Linux_und_macOS-5b9cff?style=for-the-badge&logo=linux&logoColor=white)](https://github.com/Nepromukk/proberaum/releases/latest/download/install-unix.sh)

**Installieren unter Linux und macOS:** im Terminal

```bash
curl -fsSL https://github.com/Nepromukk/proberaum/releases/latest/download/install-unix.sh -o install-unix.sh && bash install-unix.sh
```

Das Skript fragt nach dem Ordner (Standard `~/Lichtsteuerung`) und nach dem Autostart, braucht keine Adminrechte und legt eine eigene Python-Umgebung an. Vorher nötig: Python 3.10+ mit venv und git (fehlt etwas, sagt das Skript genau, wie man es nachinstalliert). Danach: Linux im Startmenü „Lichtsteuerung“, macOS `Lichtsteuerung.command` auf dem Schreibtisch. **Update:** im Editor oben rechts auf den Pfeil nach unten ([Update-Knopf](#update-knopf)). Das Skript nochmal ausführen geht auch, die Daten bleiben.

**Installieren unter Windows:** Knopf oben klicken, `Lichtsteuerung-Setup.exe` doppelt anklicken, Ordner wählen, fertig. Details: [Windows mit Setup-Datei](#windows-mit-setup-datei-am-einfachsten).

Arbeitstitel, der Name folgt. Plan und Stand: [`docs/projektplan.md`](docs/projektplan.md). Effekt-Format: [`docs/effekt-schema.md`](docs/effekt-schema.md).

**Stand:** Phasen 1–4 und die Live-Ansicht aus Phase 5 sind umgesetzt und gegen einen WLED-Simulator getestet (174 automatische Tests). **An echter Hardware ist es noch nicht getestet.**

## Inhalt

- [Was es kann](#was-es-kann)
- [Installation](#installation)
- [Starten](#starten)
- [WLED-Geräte vorbereiten](#wled-geräte-vorbereiten)
- [Latenz: so gering wie möglich](#latenz-so-gering-wie-möglich)
- [Bedienung](#bedienung)
- [Playlists](#playlists)
- [Live-Ansicht](#live-ansicht)
- [Auf Handy und Tablet](#auf-handy-und-tablet)
- [Start mit dem Rechner](#start-mit-dem-rechner)
- [Datenordner und Git](#datenordner-und-git)
- [KI über Claude Desktop](#ki-über-claude-desktop)
- [Ohne Hardware testen](#ohne-hardware-testen)
- [Für die Party packen](#für-die-party-packen)
- [Versionen](#versionen)
- [Projektstruktur und Tests](#projektstruktur-und-tests)

## Was es kann

| Bereich | Umfang |
|---|---|
| **Geräte** | Suche per mDNS (Multicast DNS) oder Subnetz-Scan. Eigene Geräte über das optionale Namensschema `adegan-<Ziffer><Nr>`, fremde/geliehene WLED-Geräte mit Werten aus WLED selbst. Status: erreichbar, empfängt, WLAN-Signal, Pixelanzahl |
| **Ausgabe** | Render-Schleife im eigenen Thread, 60 Bilder/s plus Zusatzbilder genau auf Beats, Drops und Bass-Einsätzen. Gammakorrektur, Farbabgleich pro Gerät/Typ |
| **Sicherheit** | Strombegrenzung pro Gerät (Standard 4 A) und pro Netzteil (80 %), proportional statt abgeschnitten. Helligkeitsgrenze pro Gerät/Typ (Floor nicht überstrahlen) |
| **Effekte** | Ebenen mit Mischmodi (überdecken, addieren, multiplizieren, maskieren). 20 Ebenen-Arten: Farbverlauf, Welle, Lauflicht, Rauschen, Funkeln, Strobo (Tempo, Blitzdauer, Streifenbreite, Anzahl, Unschärfe), die WLED-Nachbauten Feuer, Kerze, Theater, Meteor, Gewitter und seit v0.17.0 Plasma, Scanner, Pulsringe (bei Beat, Takt, Drop oder nach Zeit), Pendel, Polarlicht, Tropfen, Glitch und Funkenflug. Dazu „Formel“: Farbe und Helligkeit pro Pixel als Rechenausdruck (Position, Zeit, Takt, Bänder, Fader, Zufall; nur Mathe, sicher geprüft, Hilfe im Editor). 33 Beispiel-Effekte, neue Beispiele kommen bei Updates automatisch dazu. Presets: Varianten eines Effekts (z. B. ruhig, wild), live und in Playlists wählbar |
| **Modulation** | Jeder Zahlen-Parameter koppelbar an Bass/Mitten/Höhen/Gesamtpegel, Beat, Taktanfang, Drop, Build-up, LFO (Low Frequency Oscillator, Schwingung), Zufall, Fader 1–4, mit Anstieg/Abklingen. Takt-Sync für Bewegungen |
| **Audio** | Live-Eingang (Windows: WASAPI, optional exklusiv oder ASIO) oder Ausgang mithören (was auf den Lautsprechern läuft), Dateien abspielen mit Zeitleiste, Spulen, Schleife, „Nächster Drop“. Aufnahme als FLAC. eigene Tempo-Erkennung (aubio optional für die Phase), Taktuhr mit Tap-Tempo, Breakdown/Build-up/Drop-Erkennung |
| **Raum** | Geräte an Wand, Decke oder Boden montieren oder frei positionieren, Draufsicht, Wandansicht, 3D-Ansicht, Formen Linie/Punkt/Fläche/Zylinder |
| **Gruppen** | Geräte per Antippen zu Gruppen zusammenfassen (z. B. decke, fackeln), Ziel für Effekte und Playlists, in der Live-Ansicht an/aus und als Ziel für Flash/Strobo |
| **Segmente** | LEDs an einem WLED-Gerät in Teile aufteilen (z. B. ein Streifen über zwei Wände), jedes Teil wie ein eigenes Gerät: eigene Lage, Gruppen, Effekte. Bereiche auch aus WLED übernehmbar |
| **Live** | Eigene Seite `/live` für den Abend: jeder Effekt der Bibliothek direkt antippbar, als Liste oder als Pads wie an einem MIDI-Controller, Playlists, Master, Blackout, Einfrieren, Flash und Strobo zum Halten, Tap, Fader. Als App installierbar. Optional PIN für den Editor |
| **Playlists** | Effekte nacheinander abspielen, nach Genre sortiert. Pro Eintrag Regeln für Breakdown, Build-up und Drop: auf einen anderen Effekt wechseln oder eine Ebene draufsetzen. Abschnitte aus der Audio-Erkennung oder nach Takten laut Song-Aufbau. Weiter per Knopf, nach Takten, am Song-Ende oder beim nächsten Drop/Breakdown/Build-up |
| **KI** | Prompt kopieren → beliebige KI → Antwort einfügen. Die Antwort wird tolerant geprüft (Werte begrenzt, Farben repariert) und landet zuerst in der Vorschau. Oder direkt: Claude Desktop legt Effekte und Playlists selbst im Programm an ([KI über Claude Desktop](#ki-über-claude-desktop)) |
| **Betrieb** | Geräte-Einrichtung auf Knopfdruck mit Vorschau, Ausfall-Grundlicht als Boot-Preset, Start mit dem Rechner (Windows ohne Adminrechte, Linux systemd, macOS LaunchAgent), Installer für Windows, Linux und macOS |

Noch nicht drin (laut Plan später): KI per API und einfacher Editor (8).

## Installation

Voraussetzung: **Python 3.11 oder neuer**, Git für die Versionierung der Daten.

### Windows mit Setup-Datei (am einfachsten)

Für alle, die nichts mit Git oder der Kommandozeile zu tun haben wollen:

1. [Lichtsteuerung-Setup.exe herunterladen](https://github.com/Nepromukk/proberaum/releases/latest/download/Lichtsteuerung-Setup.exe) (immer die neueste Version)
2. Doppelt anklicken. Windows warnt bei neuen Programmen („Der Computer wurde durch Windows geschützt“): „Weitere Informationen“ → „Trotzdem ausführen“
3. Ordner wählen (Standard: `Dokumente\Lichtsteuerung`), Haken für Desktop-Symbol und Autostart setzen, „Installieren“
4. Warten: Beim ersten Mal lädt das Setup Python mit aubio (Miniforge) und das Programm und richtet alles ein, 5 bis 15 Minuten. Keine Adminrechte nötig
5. Fertig: Lichtsteuerung über das Desktop-Symbol starten, der Editor öffnet sich unter http://localhost:8080/editor

Git bringt das Setup selbst mit (in `<Ordner>\git`, nur genutzt, wenn keins installiert ist), damit Update-Knopf und Daten-Abgleich über GitHub genauso funktionieren. Updates danach über den **Update-Knopf** im Editor; das Setup muss man nicht erneut laden. Im Startmenü liegen außerdem „Editor im Browser öffnen“, „Aktualisieren“ und „Programmordner“.

Deinstallieren über Windows-Einstellungen → Apps → „Lichtsteuerung“: entfernt Autostart, Verknüpfungen und das mitgelieferte Git. Programm und **Daten bleiben** im Ordner `<Ordner>\proberaum` (von Hand löschen, wenn sie weg sollen), Miniforge bleibt ebenfalls.

Klappt etwas nicht, steht das Protokoll in `<Ordner>\setup\install.log`. Das Setup kann gefahrlos noch einmal gestartet werden. Die Setup-Datei baut GitHub bei jeder neuen Version selbst (`installer/lichtsteuerung.iss`, Workflow `.github/workflows/lichtsteuerung-installer.yml`) und probiert sie dabei auf einem frischen Windows aus.

### Windows mit Skript

**Installieren:** `install-windows.bat` per Doppelklick. Es holt, was fehlt: Git (per winget), Miniforge, das Repo, die Umgebung `licht` mit aubio und die Pakete. Mehrfach ausführen schadet nicht, es wird nur nachgeholt, was fehlt.

- Auf einem neuen Rechner gibt es das Repo noch nicht. Dann die Datei einzeln herunterladen: auf GitHub [lichtsteuerung/install-windows.bat](https://github.com/Nepromukk/proberaum/blob/main/lichtsteuerung/install-windows.bat) öffnen, oben rechts „Download raw file“. Das Repo landet dann in `%USERPROFILE%\Documents\Lichtsteuerung\proberaum`, ein anderes Ziel geht als Argument (`install-windows.bat D:\Licht`).
- Windows warnt bei heruntergeladenen Skripten („Der Computer wurde durch Windows geschützt“): „Weitere Informationen“ → „Trotzdem ausführen“.
- Adminrechte braucht nur die Git-Installation, falls Git fehlt.

**Aktualisieren:** `update-windows.bat` per Doppelklick. Es schaut auf GitHub nach einem neuen Stand und macht nur dann etwas: Programm kurz beenden (auch im Autostart), Datenordner nach `%LOCALAPPDATA%\Lichtsteuerung\daten-vor-update` kopieren und ungespeicherte Daten committen, `git pull`, neue Pakete nachziehen, wieder so starten wie vorher. Haben GitHub und dieser Rechner dieselbe Stelle einer Datei geändert, gewinnt dieser Rechner. Danach im Browser Strg+F5. Klappt `git pull` nicht, stellt es den alten Stand wieder her und startet die alte Version.

Das komplette Update in einem Rutsch per Doppelklick gibt es weiter, bequemer geht es mit dem [Update-Knopf](#update-knopf).

### Windows von Hand (ohne Adminrechte)

aubio (Beat-Erkennung) gibt es für Windows nur fertig über conda-forge, und zwar bis Python 3.11. Deshalb über Miniforge:

1. [Miniforge](https://github.com/conda-forge/miniforge) herunterladen und „Just Me“ installieren (kein Admin nötig)
2. „Miniforge Prompt“ öffnen:

```bat
git clone https://github.com/Nepromukk/proberaum.git
cd proberaum\lichtsteuerung
conda create -n licht -c conda-forge python=3.11 aubio "libblas=*=*openblas"
conda activate licht
pip install -r requirements.txt
```

Ohne aubio läuft alles, auch die automatische Tempo-Erkennung. aubio zieht nur zusätzlich die Phase nach.

Außerdem einmalig `git config --global pull.rebase true` (Grund siehe „Datenordner und Git“).

`libblas=*=*openblas` sorgt dafür, dass numpy mit OpenBLAS statt Intel MKL kommt. Mit MKL stürzte die Tempo-Rechnung auf einem Rechner mit Fehler `0xc06d007f` ab. Bei einer schon bestehenden Umgebung nachträglich: `conda install -n licht -c conda-forge "libblas=*=*openblas"`.

Danach startet `start-windows.bat` im Ordner `lichtsteuerung` das Programm per Doppelklick (sucht Miniforge in den üblichen Ordnern).

### Linux

Am einfachsten mit dem Skript ganz oben (`install-unix.sh`). Vorher die Systempakete installieren:

```bash
# Debian/Ubuntu
sudo apt install python3-venv python3-dev build-essential libportaudio2 libasound2-dev pulseaudio-utils git
# Arch/CachyOS
sudo pacman -Syu --needed base-devel git python portaudio pipewire-jack pipewire-alsa alsa-lib libpulse
```

- **MIDI ab Python 3.13** (Arch, CachyOS): `python-rtmidi` gibt es dafür nicht fertig. Das Skript baut es selbst, dafür sind `base-devel` und `alsa-lib` in der Liste.
- **Neues Python im System** (Arch, CachyOS, z. B. von 3.14 auf 3.15): Danach startet das Programm nicht mehr, bis das Skript einmal neu gelaufen ist. Es legt die Python-Umgebung dann neu an, die Daten bleiben. Lief das Programm noch, reicht auch der Update-Knopf, sobald es ein Update gibt.
- **Firewall:** CachyOS bringt `ufw` mit. Damit Handy und Tablet den Editor erreichen: `sudo ufw allow 8080/tcp`

Von Hand, ohne Skript:

```bash
git clone https://github.com/Nepromukk/proberaum.git
cd proberaum/lichtsteuerung
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt aubio python-rtmidi
```

### macOS

```bash
brew install python@3.12 portaudio
git clone https://github.com/Nepromukk/proberaum.git && cd proberaum/lichtsteuerung
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt aubio
```

### Update-Knopf

Im Editor oben rechts (Pfeil nach unten), unter Windows, Linux und macOS. Eine Zahl daran zeigt, wie viele Änderungen auf GitHub warten. Der Knopf zeigt die Liste und arbeitet in zwei Schritten, damit das Licht nur kurz aus ist:

1. **Update laden** holt den neuen Stand im Hintergrund (`git fetch`), das Programm und das Licht laufen weiter, am Programmordner ändert sich noch nichts. Kommen mit dem Update ganz neue Pakete dazu, werden sie gleich mit installiert.
2. **Jetzt neu starten** beendet das Programm auf dem Rechner, auf dem es läuft, auch wenn du vom Tablet aus drückst (Daten werden committet, nicht hochgeladen). Ein Skript kopiert und committet die Daten, setzt den geholten Stand ein (`git rebase`, ohne erneut zu GitHub zu gehen) und startet wieder wie vorher. Die Lampen sind dabei nur einige Sekunden ohne Bild. Haben GitHub und dieser Rechner dieselbe Stelle einer Datei geändert, gewinnt dieser Rechner. Müsste ein schon installiertes Paket erneuert werden, passiert das erst in diesem Schritt, dann dauert die Pause länger; der Dialog sagt das vorher.

Die Seite wartet, bis das neue Programm antwortet, und lädt dann neu. Ist eine PIN gesetzt, braucht der Knopf sie.

- **Windows:** `update-windows.bat 8080 neustart <PID>` läuft in einem eigenen Fenster und zeigt dort Fortschritt und Fehler.
- **Linux und macOS:** `update-unix.sh` läuft dort, wo das Programm lief: im selben Terminal bzw. im selben Autostart-Dienst. Die Kopie der Daten (ohne Aufnahmen) liegt in `~/.local/share/lichtsteuerung/daten-vor-update`. Klappt etwas nicht, startet die alte Version wieder, und der Grund steht im Editor im Update-Dialog, das Protokoll in `daten/logs/update.log`. Hat das System inzwischen ein neueres Python (Arch, CachyOS), legt das Update die Python-Umgebung gleich neu an.

## Starten

```bash
python -m lichtsteuerung
```

Oberfläche: <http://localhost:8080/editor>. Tablet oder Handy im selben Netz: `http://<IP des Rechners>:8080/editor` (steht beim Start in der Konsole). Windows fragt beim ersten Start nach der Firewall: **private Netzwerke erlauben**.

Mit Optionen muss `serve` davor stehen: `python -m lichtsteuerung serve --port 8081`. Optionen: `--data <Ordner>`, `--port 8080`, `--log-file <Datei>`, `--no-git`. Ausführliche Ausgabe: `python -m lichtsteuerung -v serve`. Geräte nur suchen: `python -m lichtsteuerung discover [--scan 192.168.50.0/24]`.

Den Editor schützt eine PIN (Tab System → Zugang), vom Rechner selbst geht er immer ohne. Die Live-Ansicht `/live` bleibt für alle im Netz frei. Das ist Schutz gegen Gäste, keine echte Sicherheit (kein HTTPS), also nur im eigenen bzw. Licht-WLAN betreiben.

## WLED-Geräte vorbereiten

Im Tab **Geräte** unter **Für alle Geräte → WLED-Einrichtung** stehen die Soll-Werte und eine Tabelle mit dem Stand jedes Geräts, dort gibt es **Anwenden** pro Gerät und **Alle eigenen einrichten**. Einzeln geht es im Reiter **WLED** des Geräts: Das Programm liest die Konfiguration vom Gerät, zeigt jeden Punkt mit „auf dem Gerät“ und „Soll“ und schreibt nur, was du anhakst. Danach liest es erneut und prüft. Fremde/geliehene Geräte werden nie automatisch angefasst.

| Punkt | Warum |
|---|---|
| Realtime-Empfang an (`if.live.en`) | ohne kommt kein DDP an |
| Realtime: maximale Helligkeit (`if.live.maxbri`) | die Helligkeit regelt das Programm |
| Realtime: Gamma in WLED aus (`if.live.no-gc`) | Gamma macht das Programm, sonst doppelt |
| Realtime-Timeout (`if.live.timeout`, Standard 10 s) | so lange hält WLED das letzte Bild (Neustart, Update des Programms), danach Ausfall-Grundlicht |
| WLAN-Schlafmodus aus (`wifi.sleep`) | **wichtig für die Latenz**, sonst oft 100 ms und mehr, unregelmäßig. Beim D1 Mini (ESP8266) ist er ab Werk **an**. Wirkt erst nach einem Neustart, das Gerät startet deshalb danach von selbst neu |
| Ausfall-Grundlicht als Preset 250 + Boot-Preset (`def.ps`) | fällt der Rechner aus, wird der Raum nicht dunkel. WLED speichert Presets nicht, solange es Bilder empfängt, deshalb ignoriert das Gerät sie beim Schreiben ein bis zwei Sekunden (`lor`) und zeigt das Grundlicht |

Gibt es einen Schlüssel in der WLED-Version des Geräts nicht, wird er nicht geraten, sondern als „von Hand prüfen“ angezeigt (mit dem Weg in der WLED-Oberfläche).

Die Einrichtung warnt außerdem vor zwei Hardware-Ursachen für Verzögerung: schwaches WLAN-Signal (unter 50 %) und beim ESP8266 ein LED-Datenpin außer GPIO2 (D4) oder GPIO3 (RX). An den anderen Pins sperrt WLED beim Ausgeben die Interrupts, WLAN-Pakete bleiben dann liegen.

Alles Weitere in WLED geht über die **WLED-Konfiguration** (Reiter **WLED** des Geräts, unter den Soll-Werten): erklärte Felder, alle Rohdaten (`/json/cfg`), Sichern/Wiederherstellen (ohne Netzwerk) und Übertragen auf andere Geräte. Von Hand bleiben: feste IP im Licht-WLAN (DHCP-Reservierung), und WLEDs eigene Strombegrenzung (*Automatic Brightness Limiter*) als zweite Sicherung eingeschaltet lassen. Im Ausfall-Grundlicht begrenzt nur WLED selbst, deshalb ist es standardmäßig dunkel (15 %). Unter **WLED-Einrichtung** kann es auch ganz „Dunkel“ sein.

## Latenz: so gering wie möglich

Der Weg vom Ton bis zum Licht, mit den Maßnahmen im Programm:

| Abschnitt | Typisch | Was das Programm tut |
|---|---|---|
| Soundkarten-Treiber | Windows MME 50–100 ms, WASAPI ca. 10 ms, WASAPI exklusiv/ASIO 3–5 ms, Linux ALSA/PipeWire 3–10 ms | nimmt unter Windows WASAPI statt MME, optional exklusiv oder ASIO (siehe unten) |
| Audioblock | 5,8 ms | 256 Samples pro Block |
| Analyse | unter 0,2 ms | Bandfilter im Zeitbereich statt FFT-Fenster (Fast Fourier Transform, würde 20–50 ms verschmieren) |
| Warten auf das nächste Bild | 0 ms | Drops und Bass-Einsätze lösen sofort ein Bild aus. Vor einem vorhergesagten Beat werden die Bilder leicht gestreckt, sodass eins genau auf den Beat fällt |
| WLAN | 1–5 ms je Funkstrecke | Pakete mit Vorrang markiert (siehe unten). Laptop im WLAN = zwei Funkstrecken |
| WLED | 0–16 ms | WLED zeigt höchstens alle 15 ms ein neues Bild. Das Programm sendet nie enger, sonst würde das Bild im Gerät warten |
| LED-Ausgabe | 144 LEDs ca. 4,3 ms | – |

### Licht-Vorlauf

Was vorhersehbar ist, rechnet das Programm um den **Licht-Vorlauf** früher (Tab Audio → Eingang). Dann leuchtet es genau mit dem Ton, obwohl die Daten noch durchs WLAN müssen:

| Quelle | Ausgeglichen | Nicht ausgeglichen |
|---|---|---|
| Live-Eingang | Taktuhr: Beat- und Takt-Auslöser, taktsynchrone Ebenen | Pegel, Bass-Einsätze, Drops (die Zukunft kennt hier niemand) |
| Datei | alles, auch Pegel und Drops. Die Analyse läuft um den Vorlauf vor dem Hören | – |

So stellst du ihn ein:

1. Tab **Geräte → Netz & Suche → Latenz messen**. Das misst die Funkstrecke zu jedem Gerät (Ø und Ausreißer) und schlägt einen Startwert vor.
2. Eine Datei mit klarem Kick abspielen, Effekt „Bass-Puls“. Den Vorlauf ändern, bis Blitz und Kick zusammenfallen.

**Unregelmäßigkeit (Jitter) lässt sich nicht ausgleichen**, nur gleichmäßige Verzögerung. Zeigt die Messung große Ausreißer, liegt es am Funk. Gegen Jitter hilft nur eine Firmware mit Zeitstempeln und Puffer auf dem ESP, das kann WLED nicht.

### Was du am Netz tun kannst, absteigend nach Wirkung

1. **WLAN-Schlafmodus auf allen ESPs aus** (WLED-Einrichtung, Gerät startet danach neu). Beim D1 Mini ist er ab Werk an
2. **Rechner per LAN-Kabel an den Router/Access-Point.** Im WLAN geht jedes Paket zweimal durch die Luft, und Laptops sparen im Akkubetrieb gern Funkenergie
3. **Eigenes 2,4-GHz-WLAN nur fürs Licht**, fester Kanal (1, 6 oder 11, den am wenigsten belegten), keine Handys darin, Router mittig im Raum. Ein ESP als WLAN-Hotspot (ohne Router) ist für die Latenz schlechter: Jedes Paket läuft dann über den schwachen ESP
4. **USB-Soundkarte am Pult** statt Klinke, unter Windows mit „Exklusiv-Modus“ oder „ASIO-Treiber“ (Tab Audio). Unter Linux ist der Treiber von Haus aus schnell. Am DJ-Pult den Rec-Out (Cinch) mit einem Kabel „2× Cinch auf 2× 6,3-mm-Klinke“ in die Line-Eingänge stecken, nicht in XLR (das ist der Mikrofonweg)
5. **ESP32 mit LAN-Anschluss statt D1 Mini** (z. B. WT32-ETH01, QuinLED-Boards). Damit fällt WLAN als größter Unsicherheitsfaktor weg

### ASIO unter Windows

ASIO (Audio Stream Input/Output) ist der schnellste Treiberweg unter Windows. Er braucht den ASIO-Treiber vom Hersteller der Soundkarte.

1. Treiber der Soundkarte installieren.
2. Tab **Audio → „ASIO-Treiber (Windows)“** anhaken. Das Programm lädt ASIO zuerst in einem eigenen Testprozess. Hängt oder stürzt dabei ein installierter ASIO-Treiber ab, bleibt der Haken aus, und die Meldung sagt warum.
3. Programm neu starten (bzw. den Dienst). Danach den Eingang mit „ASIO“ in der Liste wählen.

Gut zu wissen:
- Das klappt nur, wenn `sounddevice` per **pip** installiert ist (so steht es oben in der Installation). Über conda installiert fehlt ASIO.
- ASIO sperrt die Soundkarte für andere Programme. Die Ausgabe für Dateien läuft deshalb weiter über WASAPI, dort gleicht der Licht-Vorlauf die Verzögerung aus.
- Auch bei jedem Start wird ASIO erst getestet. Fällt der Test aus (z. B. nach Installation eines anderen Treibers), läuft das Programm ohne ASIO weiter und zeigt den Grund im Audio-Tab.
- Ohne ASIO ist der „Exklusiv-Modus“ (WASAPI) fast genauso schnell.

### Ausgänge mithören (Musik vom selben Rechner)

Statt eines Eingangs lässt sich ein **Ausgang** wählen, z. B. die Lautsprecher: Tab Audio → Eingang → Gruppe „Ausgänge mithören“. Das Licht reagiert dann auf alles, was der Rechner abspielt (Spotify, YouTube, DJ-Software). Praktisch zu Hause. Im Proberaum nur, wenn die Musik über den Laptop läuft. Kommt sie vom Pult, bleibt die Soundkarte am Pult der Weg.

- **Windows:** über das Paket PyAudioWPatch, kommt mit `pip install -r requirements.txt`. Nach einem Update, das es neu braucht, diesen Befehl einmal in der Umgebung `licht` ausführen. Der Exklusiv-Modus geht beim Mithören nicht.
- **Linux:** über die Monitor-Quellen von PulseAudio bzw. PipeWire. Braucht `pactl` und `parec` (Paket `pulseaudio-utils`, bei PipeWire meist schon installiert).
- **macOS:** kann das nicht von selbst. Mit dem kostenlosen Treiber BlackHole erscheint der Ausgang als normaler Eingang.

Läuft gerade nichts, liefert Windows beim Mithören gar keine Daten. Das Programm füllt dann mit Stille auf, damit Pegel abklingen und der Takt weiterläuft. Aufnehmen geht auch beim Mithören.

### Vorrang im WLAN (WMM)

Die Lichtpakete tragen die Markierung DSCP CS6 (Differentiated Services Code Point). Router mit WMM (Wi-Fi Multimedia, praktisch alle) schicken sie dann über die Sprach-Warteschlange: mit Vorrang und ohne auf weitere Pakete zum Bündeln zu warten. Das hilft vor allem, wenn im WLAN noch anderes los ist. Unter Linux und macOS passiert das automatisch. **Windows** ignoriert die Markierung aus Programmen, dort braucht es einmalig eine Richtlinie (PowerShell als Administrator):

```powershell
New-NetQosPolicy -Name "Lichtsteuerung" -AppPathNameMatchCondition "python.exe" -IPProtocolMatchCondition UDP -IPDstPortMatchCondition 4048 -DSCPAction 48 -NetworkProfile All
```

Läuft der Dienst mit `pythonw.exe`, dafür eine zweite Richtlinie mit anderem Namen anlegen. Optional, ohne geht es auch.

## Bedienung

| Tab | Wofür |
|---|---|
| **Raum** | Raumansicht so groß wie der Bildschirm. Oben die Leiste: Draufsicht, Wand, 3D, „Positionen speichern“ und der Knopf ganz rechts, der die Werkzeuge (Position, Effekt zuweisen, „Gruppen …“) ein- und ausblendet. Gerät antippen öffnet die Werkzeuge wieder |
| **Effekte** | Bibliothek und Editor: Ebenen, Mischmodi, Modulation, Takt-Sync, Presets. Änderungen erscheinen zuerst in der Vorschau, „Live schalten“ bringt sie auf die Lampen, „Live bearbeiten“ macht jede Änderung sofort sichtbar. Unten: Mit KI bauen |
| **Audio** | Profil oben, darunter die Live-Leiste als Reiter im Signalweg: Eingang (Quelle, Live-Eingang oder Datei), Bänder (Pegel automatisch oder fest in dBFS, Einmessen, Spektrum), Treffer (Kick, Snare), Tempo mit Tap (Taste **T** geht überall), Abschnitte (Breakdown/Build-up/Drop), Dateien mit Zeitleiste, Aufnahme und Fader 1–4 |
| **Geräte** | Links die Liste: eine Zeile pro Gerät (Segmente eingerückt) mit Status, Strom und Live-Bild, Hinweise direkt in der Zeile, darüber „3/3 online“ und der Filter „Mit Hinweis“. Darunter **Für alle Geräte**: Netz & Suche (mDNS, Scan, von Hand, Latenz), WLED-Einrichtung (Soll-Werte, Stand je Gerät), Strom & Netzteile, Farbabgleich, Typen & Ausgabe (Gerätetypen, Namensschema, Bildrate, Gamma). Rechts das gewählte Gerät mit den Reitern Status, Programm (alle Werte des Programms, speichert beim Verlassen eines Felds), Segmente und WLED (Soll-Werte und ganze WLED-Konfiguration) |
| **System** | Was das ganze Programm betrifft, links die Abschnitte: Raum (Maße, Wandnamen), Live-Knöpfe (welcher Effekt beim Strobo-Knopf läuft), Anzeige (Bildrate der Vorschau, 3D-Vorschau), Daten & GitHub (Sichern beim Beenden, Hochladen), Zugang (PIN), Programm (Version, Update, Neuigkeiten, Handy) und Wegweiser zu dem, was in Audio, MIDI und Geräte steht. Oben die **Suche über alle Einstellungen**: findet Felder und Überschriften in System, Audio, MIDI und den Geräte-Werkzeugen (z. B. „Gamma“, „PIN“, „Soundkarte“), ein Treffer öffnet den Tab und lässt die Stelle kurz aufleuchten. Alte Links auf `#einstellungen` landen hier |
| **Meldungen** | Alle Fehler und Hinweise zum Nachlesen, neueste oben: was in Editor und Live-Ansicht kurz unten erscheint, jede Korrektur beim Import und was das Programm im Hintergrund meldet. Der Zähler am Tab zeigt Ungesehenes (rot = Fehler dabei). „Alle kopieren“ nimmt die Liste samt technischen Details mit, z. B. für einen KI-Chat. Liegt als `daten/logs/meldungen.json` nur auf diesem Rechner |
| **Live** (oben rechts) | öffnet die Live-Ansicht |
| **Glühbirne** (oben rechts) | Wunschliste: Ideen und Wünsche eintragen, abhaken, bearbeiten. Unter „Wozu?“ wählst du, wozu ein Wunsch gehört (vorgewählt: wo du gerade bist, sonst „Anderes …“ und frei eintippen). Liegt als `daten/wuensche.md` im Datenordner, von Hand bearbeitbar (`- [ ]` offen, `- [x]` erledigt, Bezug in eckigen Klammern vor dem Text). Die Zahl am Knopf zeigt, wie viele offen sind |
| **Fragezeichen** (oben rechts) | Hilfe: öffnet die Seite zum aktuellen Tab, auch in der Live-Ansicht (Taste **?** oder **F1**). Schalter „Kurz (ADHS)“ = das Wichtigste, 5 Schritte, Fakten; „Ausführlich“ = Erklärungen. Die Texte liegen als Markdown in `lichtsteuerung/hilfe/`, Aufbau siehe `hilfe.py` |
| **Megafon** (oben rechts) | Neuigkeiten: was sich mit den Updates geändert hat (`CHANGELOG.md`). Geht nach einem Update einmal pro Browser von selbst auf |
| **Ein/Aus** (oben rechts) | Programm beenden, vorher Daten sichern und zu GitHub hochladen |

**Effekt-Bibliothek ordnen** (Tab Effekte, links):

- **Ordner:** Knopf mit dem Ordner-Plus legt einen an, auch in einem anderen Ordner (beliebig tief). „…“ am Ordner: umbenennen, verschieben, löschen (der Inhalt wandert eine Ebene höher, Effekte bleiben). Pfeil oder Name klappt auf und zu, das merkt sich der Browser
- **Reihenfolge:** an den Punkten links ziehen, mit Maus oder Finger. Auf einen Ordnerkopf ziehen = hinein, an den Rand = davor oder dahinter. Ziehen geht bei „Eigene Reihenfolge“, solange nicht gesucht oder gefiltert wird. Alternativ im Editor das Feld „Ordner“ ändern und speichern
- **Sortierung:** Eigene Reihenfolge, Name A–Z oder zuletzt geändert (innerhalb der Ordner)
- **Nur passend zum Soundprofil** (Haken unter „Alle | Musik | Ohne“): zeigt nur Effekte, die Frequenzbänder oder Rollen (Synth, Vocal, Hi-Hats) nutzen und deren Bänder es im eingestellten Soundprofil gibt. Effekte mit einem Band, das im Profil fehlt (z. B. „sub“ beim Hip-Hop-Profil), fallen raus, weil sie darauf nicht reagieren würden. Neben dem Haken stehen die aktuellen Bänder
- **Schlagwörter** (im Editor, mit Komma getrennt, z. B. „Drop, ruhig, rot“): erscheinen über der Liste als Filter. Mehrere angetippt = Effekte mit allen davon. Die Suche findet sie auch
- Neue Effekte landen im Ordner des gerade offenen Effekts, Kopien direkt hinter dem Original
- Die Auswahlfelder (Raum, Playlists, Strobo-Effekt) zeigen die Effekte in der eigenen Reihenfolge, gruppiert nach Ordner
- Gespeichert in `daten/effect-folders.json`, kommt also per Git mit auf den anderen Rechner. Fehlt dort ein Effekt im Baum, steht er unten auf oberster Ebene

**Einfacher Modus:** Der Umschalter „Einfach | Profi“ ganz links oben auf der Effektseite blendet Ebenen, Info und KI aus. Dann Vorlage links in der Bibliothek wählen und mit vier großen Reglern anpassen: Farben (Farbkreis drehen), Tempo, Helligkeit, Musik-Reaktion. „Variieren“ würfelt neue Werte in sinnvollen Grenzen, „Zurück zur Vorlage“ setzt zurück, „Als neuen Effekt speichern“ legt eine Variante an. Gedacht für Gäste und Anfänger; Profi bleibt unverändert, der Browser merkt sich den Modus.

**Mini-Vorschau:** Im Stapel zeigt jede Ebene als Streifen live, was sie gerade beiträgt (Ebene allein auf Schwarz, mit Deckkraft und Modulation; Masken weiß). Stumme Ebenen zeigen, was sie täten. Der Streifen läuft, solange der Tab Effekte offen ist.

**Ebene kopieren:** Im Inspektor der Klemmbrett-Knopf (oder Strg+C) kopiert die Ebene mit allen Modulationen. In einem anderen Effekt fügt „Einfügen“ unter dem Stapel (oder Strg+V) sie über der gewählten Ebene ein. Gilt auch über Browser-Fenster hinweg. In einem Preset geht Einfügen nicht, wie Ebene hinzufügen.

**Modulation am Regler:** Hängt an einem Regler eine Modulation, zeigt ein blau gestreifter Bereich, wie weit die Quelle den Wert schiebt, und neben dem Namen steht die Quelle (antippen = zur Modulation springen). Lange auf einen Regler drücken oder Rechtsklick legt eine Modulation für diesen Wert an (Quelle Bass, danach unten Quelle und Stärke einstellen). Gilt für Zahlen-Regler der Ebenen und für Helligkeit und Tempo-Faktor oben.

**Rückgängig:** Strg+Z nimmt im Effekt-Editor die letzte Änderung zurück, Strg+Y (oder Strg+Umschalt+Z) holt sie wieder, auf dem Tablet die runden Pfeile oben in der Leiste. Ein gezogener Regler ist ein Schritt. Bis zu 100 Schritte, gilt pro geöffnetem Effekt. In Textfeldern (Name, Beschreibung, Formel) bleibt das Rückgängig des Browsers.

**Ebenen bearbeiten:** Links steht der **Stapel** mit allen Ebenen, die vorderste oben. Jede Zeile zeigt Art, Farben, Mischmodus, Deckkraft und die Zahl der Modulationen (♫). Antippen öffnet die Ebene rechts im **Inspektor** mit allen Feldern. Am Griff ziehen sortiert um, die Pfeile im Inspektor gehen auch. **M** (stumm) schaltet die Ebene aus und wird gespeichert, wie „aktiv“. **S** (Solo) zeigt in der Vorschau nur die Solo-Ebenen, ändert aber nichts am Effekt und an den Lampen; „Solo aus“ unter dem Stapel hebt es auf. Ist der Editor schmal (Handy), steht der Stapel über dem Inspektor.

**3D-Vorschau** (Schalter oben, am Handy „3D“): Aus = Raumansicht und Effekt-Vorschau zeigen keine Live-Farben mehr, das Programm schickt diesem Browser keine Vorschaubilder und rechnet im Effekt-Editor keinen Entwurf. Spart Rechenzeit im Browser und im Programm, die Lampen laufen unverändert weiter. Gilt pro Browser und bleibt nach dem Neuladen erhalten. Positionieren im Raum geht weiter, die Geräte sind dann grau. Unabhängig davon zeichnet eine Raumansicht nur, solange ihr Tab offen ist.

**Geräte positionieren:** Gerät anklicken, rechts unter „Montage“ wählen, wo es hängt:

| Montage | Was man einstellt |
|---|---|
| Wand | Abstand vom linken Wandende und Höhe der Mitte (von innen gesehen), Winkel (Knöpfe für waagerecht/senkrecht), welches Ende Pixel 1 ist, Abstand zur Wand |
| Decke / Boden | Lage in der Draufsicht und Drehung, Abstand zur Decke bzw. zum Boden (z. B. für hängende Töpfe) |
| Frei | Position und alle drei Drehwinkel als Zahlen |

In der **Wandansicht** (Wand oben auswählen) zieht man Geräte auf der Wand herum, das Mausrad ändert den Winkel, ein Ring markiert Pixel 1. In der Draufsicht rutschen Wandgeräte beim Ziehen an ihrer Wand entlang. Die Wände heißen in der Draufsicht im Uhrzeigersinn Wand 1 (oben) bis Wand 4 (links), eigene Namen und die Raummaße und Wandnamen gibt es im Tab **System** unter **Raum**. Ändern sich die Raummaße, bleiben montierte Geräte an ihrer Wand bzw. unter der Decke.

**Zu Hause vorbereiten:** Set-Mitschnitt im Tab Audio hochladen und öffnen. Die Vorab-Analyse zeigt Breakdowns (blau), Build-ups (gelb) und Drops (rot) auf der Zeitleiste. „Nächster Drop“ springt 4 Takte davor, Shift + Ziehen auf der Zeitleiste setzt eine Schleife. Beim Springen übernimmt die Live-Analyse die Vorgeschichte aus der Vorab-Analyse, Drops werden deshalb auch direkt nach dem Springen erkannt. Die Lichter reagieren genau wie live, auf echten Geräten oder nur in der Raumansicht (Schalter „Ausgabe“ oben).

**Pegel: automatisch oder fest.** Tab Audio → Analyse → „Pegel“:

- **Automatisch:** Jedes Band misst sich an seinem eigenen Spitzenwert, der langsam absinkt. Passt zu unbekannten Quellen, z. B. Gast-DJs. Nach längeren ruhigen Stellen wirkt normale Lautstärke aber wieder wie „voll“, und die Rückkehr des Basses zählt schnell als Drop.
- **Fest (dBFS):** Für abgemischten Sound mit verlässlichem Pegel. Die Pegelbalken zeigen dann den Eingangspegel jedes Bands in dBFS (dB unter Vollaussteuerung). Grau hinterlegt ist der Bereich, der für die Effekte 0–100 % ergibt (pro Band und für den Gesamtpegel in den Zeilen im Reiter „Bänder“). Im Reiter „Abschnitte“ stehen die festen Schwellen: **ruhige Stelle** (Bass die ganze Mindestdauer unter der Schwelle, z. B. 1 Beat, einstellbar in 0,1-Schritten; wahlweise wie früher der Durchschnitt der letzten 1,5 s), **Build-up** (Build-up-Bänder darüber, nur in einer ruhigen Stelle) und **Drop** (Bass kurz darüber, nur nach einer ruhigen Stelle). Die Schwellen sind als Striche in den Balken eingezeichnet, ein Balken färbt sich, wenn seine Schwelle gerade greift. Einstellen am besten mit einem Mitschnitt: Datei öffnen, Stellen anspringen, Werte ablesen. Ändert sich der Pegel am Pult oder an der Soundkarte, müssen die Werte neu gesetzt werden.

**Aufbau des Tabs Audio:** Ganz oben das Profil (mit „geändert“, wenn der Stand vom Profil abweicht). Darunter steht fest eine Live-Leiste, die beim Scrollen sichtbar bleibt. Sie folgt dem Signalweg: Eingang (Pegel, Quelle), Bänder (ein Balken je Band), Treffer (K, S, H, V), Tempo (BPM, Beat, Sicherheit), Abschnitt mit Drop-Zähler, Dateien. Jeder Schritt ist ein Reiter: Antippen zeigt darunter links, was ankommt, und rechts, was man einstellt. Felder speichern beim Verlassen, die Bänder mit „Speichern“. Schwellen lassen sich direkt an den Balken im Reiter „Abschnitte“ ziehen (im Modus Fest in dBFS, im Modus Automatisch als Anteil vom üblichen Bass-Pegel), die 0-/100-%-Bereiche in den Band-Zeilen. Gespeichert wird beim Loslassen. Im Reiter „Bänder“ läuft das Live-Spektrum (20 Hz bis 20 kHz) hinter den Bändern: Rand eines Bands ziehen ändert die Grenze, Mitte ziehen verschiebt das ganze Band, danach „Speichern“. Die Zahlenfelder bleiben zum genauen Eintippen.

**Pegel einmessen:** „Einmessen …“ im Reiter „Bänder“ rechnet die festen Werte aus einem Song vor, statt sie von Hand abzulesen. Datei wählen (am besten eine Aufnahme vom Live-Eingang, 2–5 Minuten mit ruhiger Stelle und Drop), Charakter wählen (**Weich**: selten ganz aus oder voll, **Normal**, **Knackig**: oft aus, Spitzen oft voll), „Einmessen“. Das Programm spielt den Song einmal durch die Analyse und legt pro Band 0 % knapp über die leisen Stellen und 100 % auf die lauten Spitzen. Die Schwellen für ruhige Stelle, Build-up und Drop setzt es zwischen die Pegel, die die automatische Erkennung in diesen Abschnitten gemessen hat. Die Tabelle zeigt vorher und nachher: Bereich in dBFS und wie viel der Zeit jedes Band aus ist, im Mittel steht und voll ist. Darunter: welche Abschnitte die festen Werte im Song erkennen würden, verglichen mit der Automatik. „Übernehmen“ schaltet auf „Fest (dBFS)“ mit diesen Werten, „Speichern als …“ in der Profil-Leiste oben sichert sie als Band-Profil. **Mit KI anpassen** (optional): Wunsch in Worten eintragen („Bass erst im Drop voll“), Prompt kopieren, Antwort der KI einfügen, „Antwort prüfen“. Die KI darf nur Pegelbereiche und Schwellen ändern, du siehst ihre Werte mit derselben Vorschau, bevor du übernimmst.

Ändern sich Schwellen oder Bänder, rechnet das Programm die Zeitleiste einer offenen Datei neu.

**Treffer (Kick, Snare, Einsätze):** Karte „Treffer“ im Tab Audio, dazu die Lämpchen K und S in der Leiste oben. Das Programm erkennt jede Kick und jede Snare selbst, abgestimmt auf DnB und Neurofunk (Kick auch unter einem lauten Reese-Bass, Hi-Hats zählen nicht als Snare). Außerdem merkt es, wenn **Hi-Hats** oder **Vocal** nach einer Pause von mindestens 2 Sekunden wieder einsetzen (nutzt die Rollen-Bänder aus „Frequenzbänder“). In Effekten gibt es dafür die Quellen „Kick (Impuls)“, „Snare (Impuls)“, „Hi-Hats setzen ein (Impuls)“ und „Vocal setzt ein (Impuls)“, sie funktionieren wie „Beat (Impuls)“ mit Anstieg und Abklingen. Pulsringe können auch „jede Kick“ oder „jede Snare“ als Auslöser nehmen. **Einfach** zeigt nur die vier Lampen mit Zählern. **Profi** zeigt dazu je Kick und Snare den Ausschlag (Pegelsprung im Verhältnis zur Schwelle) und die Empfindlichkeit (rechts = auch leisere Schläge, wird gespeichert) und einen Verlauf der letzten 4 Sekunden mit Beat-Gitter. Zum Einstellen einen Song abspielen und schauen, ob die Lampen mit den Schlägen gehen. Anders als „Beat (Impuls)“ kommt ein Treffer erst, wenn der Schlag da ist (ca. 10–20 ms später, live ohne Licht-Vorlauf).

**Frequenzbänder:** Reiter „Bänder“ im Tab Audio. Bis zu 8 Bänder mit eigenem Bereich in Hz, Überlappungen sind erlaubt. Ab Werk Bass (30–150 Hz), Mitten (150–2000 Hz) und Höhen (2–10 kHz). Beispiel Sub: **+ Band**, Name „Sub“, 20 bis 60 Hz, Haken bei „Bass“, Speichern. Jedes Band ist danach in Effekten als Quelle „Pegel Sub“ wählbar (ID `sub`). „Bass“ heißt: zählt für ruhige Stelle, Drop und die Erkennung des Taktanfangs. „Build-up“: zählt für den Build-up. **Synth, Vocal, Hi-Hats** sind Rollen: In Effekten gibt es dafür die Quellen „Synth (Rolle)“, „Vocal (Rolle)“ und „Hi-Hats (Rolle)“, jeweils der Pegel des lautesten angehakten Bands. Effekte, die an einer Rolle hängen, laufen weiter, wenn du die Bänder später umbaust. Ab Werk: Synth und Vocal = Mitten, Hi-Hats = Höhen. Bänder trennen nur nach Frequenz, ein Vocal-Band hört also auch Synths und Snare in seinem Bereich. Löschst du ein Band, das Effekte nutzen, warnt das Programm vorher. Diese Modulationen liefern danach 0, bis sie umgestellt sind (im Editor steht dann „Band fehlt“).

**Band-Profile:** Profil-Leiste ganz oben im Tab Audio. Ein Profil enthält Bänder, Rollen, Abschnitts-Erkennung (Breakdown, Build-up, Drop), Beat-Filter, Tempo-Bereich und Pegel-Glättung, aber nichts, was am Rechner hängt (Soundkarte, Verstärkung, Vorlauf). „Laden“ übernimmt es, „Speichern als …“ sichert die aktuellen Einstellungen (gleicher Name überschreibt), „Export“ lädt eine Datei herunter, „Import“ liest sie ein. Eigene Profile liegen in `daten/band-profiles/` und wandern über Git mit. Fertig dabei: Neurofunk/DnB (Sub, Reese, Mitten, Snare, Höhen, 160–200 BPM), Dubstep (Sub, Wobble, Mitten, Snare, Höhen, 125–160 BPM), Hip-Hop (Kick/808, tiefe Mitten, Stimme, Höhen, 70–110 BPM), Rock (Kick/Bass, tiefe Mitten, Gitarren, Becken, 90–180 BPM) und 80s/90s Disco (Kick, Bassline, Mitten, Hi-Hats, 100–135 BPM). Alle behalten die IDs `bass`, `mid` und `high`, damit vorhandene Effekte weiter reagieren. Fehlen im geladenen Profil Bänder, die Effekte nutzen, warnt das Programm vorher.

**Beat-Raster:** Reiter „Tempo“ → „Beat-Raster“: „Gerade 4/4“ (Schläge 1, 2, 3, 4) oder „DnB Two-Step“ (1, 2, 3 und, 4: der 3. Schlag einen halben Beat später, wie die zweite Kick im DnB). Gilt für alle Beat-Auslöser, also Effekte mit „jeder Beat“ bzw. Quelle „Beat (Impuls)“ und die MIDI-Beat-Note. Takt-Eins, Tempo, Takt-Sync von Ebenen und die Formel-Variable `beat` bleiben gerade.

**Abschnitte bei DnB:** Reiter „Abschnitte“ → Modell: „Klassisch“ (Normal, Breakdown, Build-up, Drop) oder „DnB“. Im DnB-Modell läuft immer einer von vier Abschnitten, es gibt kein Normal: Drop (Bass da), Breakdown (Bass fehlt die Mindestdauer lang, Drums laufen), ruhige Phase (zusätzlich keine Kick und Snare für die eingestellte Dauer, Standard 1 Takt; zurück erst bei mindestens zwei Schlägen) und Build-up (Build-up-Bänder steigen gegenüber dem Breakdown-Anfang, im Modus Fest zusätzlich über der Schwelle, und mindestens 1 Kick pro Takt; ohne Kick zurück auf Breakdown bzw. ruhige Phase). Bass zurück = Drop, das hat immer Vorrang. Das Profil Neurofunk/DnB stellt das DnB-Modell mit 1 Beat und 1 Takt ein. Playlists haben eine Regel „Ruhige Phase“, MIDI sendet Note 49 bei ihrem Beginn.

**Längen in Beats und Takten:** Überblendzeit in Playlists, Anstieg und Abklingen von Modulationen sowie „Ruhige Stelle mindestens“ und „Drop-Phase“ haben eine Auswahl Sekunden / Beats / Takte. Beats und Takte richten sich nach dem aktuellen Tempo der Taktuhr. Takt-Sync von Ebenen, LFO und Zufall geht von ½ Schlag bis 16 Takte.

**BPM stimmt nicht:** Das Tempo erkennt das Programm selbst aus den Einsätzen von Kick, Snare und Hi-Hats der letzten 8 Sekunden, nach 4 bis 6 Sekunden Musik steht es. Bei „Tempo“ steht die Sicherheit (Musik mit Beat meist 0,6–1,8, zählt ab „Tempo: Mindest-Sicherheit“, Standard 0,4). Liegt das Tempo außerhalb von „BPM min/max“, wird halbes oder doppeltes Tempo gewählt: Bereich anpassen oder passendes Band-Profil laden. Zum Nachvollziehen im Tab Audio ca. 60 s aufnehmen und die Datei per Download-Knopf als ZIP holen: Es enthält ein Tempo-Protokoll. Notfalls Tap-Tempo.

**Eigene und fremde Geräte:** Hostnamen nach Namensschema (`adegan-101`) bekommen Typ und Standardwerte automatisch. Fremde WLED-Geräte bekommen Name, Pixelanzahl, Matrix-Größe und Stromgrenze aus WLED und laufen „ohne Typ“. Gerätetypen sind frei definierbar (Geräte → Typen & Ausgabe, z. B. `pflanze` mit `digit: 5`).

**Mehrere Geräte:** Jeder Effekt hat oben die Wahl, wie er sich auf die Geräte im Ziel verteilt: Normal (Gleichschritt, Zufall je Gerät anders), Gleich, Gespiegelt (jedes zweite andersherum), Versetzt (jedes Gerät an einer anderen Stelle im Ablauf, Regler „Versatz“) oder Ein langes (der Effekt läuft hintereinander über alle). Versetzte Ebenen mit Takt-Sync bleiben auf dem Beat, Musik-Reaktionen kommen überall gleichzeitig. Die Reihenfolge der Geräte kommt aus dem Tab Raum und lässt sich über „Reihenfolge …“ selbst festlegen (`chain` in `settings.json`).

**Effekt-Presets:** Im Tab Effekte einen Effekt öffnen, Regler verstellen, **Als Preset speichern …** und einen Namen geben, z. B. „wild“. Gespeichert wird nur, was anders ist als im Effekt. Änderst du später den Effekt selbst, ändern sich alle Presets mit, außer bei den Werten, die sie selbst festlegen. Über das Feld **Preset** oben im Editor öffnest du ein Preset zum Bearbeiten, „Speichern“ ändert dann nur das Preset. Ebenen hinzufügen, entfernen oder ihre Art ändern geht nur im Effekt selbst. Passt ein Preset danach nicht mehr (z. B. weil seine Ebene fehlt), steht „passt nicht mehr“ daneben, und es läuft dort der Effekt ohne Preset. In Playlists gibt es neben dem Effekt ein Feld für das Preset, in der Live-Ansicht stehen Presets als kleine Knöpfe unter dem Effekt. Die Presets liegen in `daten/presets/<Effekt>.json`.

**Segmente:** Im Tab Geräte das Gerät wählen, dann Reiter **Segmente**. Dort Bereiche anlegen („von LED“, „bis LED“, gezählt ab 1 wie in WLED) oder mit **Aus WLED übernehmen** die Segmente lesen, die in der WLED-Oberfläche des Geräts eingestellt sind. Jedes Segment bekommt die ID `<Gerät>.<Nr>`, z. B. `adegan-101.1`, und taucht danach überall wie ein eigenes Gerät auf: Raumansicht, Gruppen, Ziele für Effekte und Playlists, Blinken. Ein neues Segment liegt im Raum genau dort, wo seine LEDs am Gerät waren.

| Was | Wo es hingehört |
|---|---|
| IP, Ports, Netzteil, Stromgrenze, WLED-Einrichtung, Status | beim Gerät. Die Stromgrenze gilt für alle Segmente zusammen |
| Lage im Raum, Name, Typ, Gruppen, Helligkeitsgrenze, Effekt | beim Segment. Gruppen, Helligkeitsgrenze und Farbabgleich des Geräts gelten mit, solange das Segment keine eigenen hat |
| Effekt auf dem Gerät | gilt für alle seine Segmente, bestehende Playlists laufen also weiter. Ein Effekt auf einem Segment geht vor |
| LEDs ohne Segment | bleiben dunkel |

Gesendet wird weiter ein Bild pro WLED-Gerät, die Segmente werden vorher zusammengesetzt. Das kostet keine Latenz. Segmente, die in WLED eingestellt sind, spielen für die Ausgabe keine Rolle, das Programm schickt immer den ganzen Streifen. Gerät löschen löscht seine Segmente mit, alle Segmente entfernen hebt die Aufteilung auf.

**Strombegrenzung:** Ruhestrom (1 mA/LED) + Kanalwerte × 20 mA bei 255. Grenze pro Gerät (Gerät > Typ > Standard 4 A, Segmente teilen sich die Grenze ihres Geräts), dann pro Netzteil (alle Geräte am selben Netzteil teilen sich 80 % der Nennleistung). Die Helligkeit wird proportional gesenkt, die Werte werden abgerundet: Der echte Strom liegt nie über der Schätzung.

### Farben wählen

Jedes Farbfeld öffnet ein eigenes Menü wie in WLED: **Farbrad** (Farbton rundherum, Sättigung zur Mitte), daneben der Regler für die **Helligkeit**, darunter **Hex** und **R, G, B** zum Eintippen, **Schnellfarben** (Rot, Orange, Warmweiß, Weiß, Aus, Blau, Cyan … und Zufall) und die **zuletzt benutzten** Farben dieses Browsers. Änderungen wirken sofort (Vorschau), „Fertig“ oder Klick daneben übernimmt, „Zurück“ oder Esc stellt die alte Farbe wieder her.

**Farbverläufe** (Felder mit mehreren Farben, z. B. „Farben“ bei Feuer oder Verlauf) zeigen oben eine Leiste wie in LedFx: Punkt antippen = Farbe wählen, Punkt ziehen = Reihenfolge ändern, freie Stelle antippen = dort eine Farbe einfügen (sie bekommt die Mischfarbe an dieser Stelle). Dazu **Vorlagen** (Regenbogen, Feuer, Glut, Ozean, Dungeon, Gift, Sonnenuntergang, Eis) und ⇄ zum Umdrehen.

## Playlists

Tab **Playlists**. Eine Playlist ist eine Liste von Einträgen, die nacheinander laufen. Pro Eintrag:

- **Grund-Effekt** mit Ziel (alle Geräte, Gruppe oder Gerät), Preset und Überblendung beim Start (Sekunden, Beats oder Takte)
- **Regeln pro Abschnitt:** Für Breakdown, Build-up und Drop jeweils „nichts“, „wechseln auf“ (anderer Effekt) oder „Ebene drauf“ (die Ebenen des zweiten Effekts kommen über den Grund-Effekt, die erste mit dem gewählten Mischmodus, zusammen höchstens 8 Ebenen). Dazu ein Übergang hinein und wieder heraus, 0 = harter Schnitt. Endet der Abschnitt, läuft wieder der Grund-Effekt. Die Abschnitte erkennt die Audio-Analyse (siehe Audio). Startet ein Eintrag mitten in einem Drop, gilt die Drop-Regel sofort
- **Weiter:** nur per Knopf, nach einer Zahl Takten, oder beim nächsten Drop, Breakdown oder Build-up. Per Knopf geht es immer: im Tab Playlists, in der Live-Ansicht (Karte „Playlist“, Taste **N**) und per MIDI („Playlist: weiter/zurück“)

**Genre und Song-Aufbau:** Oben im Editor wählst du das Genre (Neurofunk/DnB, Dubstep, Hip-Hop, Rock, 80s/90s Disco oder ohne). Die Liste ist nach Genre gruppiert, mit Filter. Darunter steht der Song-Aufbau als Felder nebeneinander, z. B. Intro 32 · Build-up 16 · Drop 32 · Breakdown 32 … Takte. Die Vorlage kommt aus dem Genre, jede Zahl lässt sich schnell ändern, jeder Teil per Haken abschalten (wenn ein Song ihn nicht hat). Der Aufbau gilt für alle Einträge der Playlist. Die Erkennung schaltest du um: **Automatisch** = Breakdown, Build-up und Drop kommen aus der Audio-Analyse, **Nach Takten** = jeder Eintrag beginnt bei Takt 1 und läuft den Aufbau ab (Refrain und Solo zählen wie Drop, Bridge wie Breakdown, Intro, Strophe und Outro wie der Grund-Effekt). „Weiter am Song-Ende“ schaltet nach der Länge des Aufbaus weiter. Beim Abspielen zeigen Tab und Live-Ansicht den aktuellen Teil und die restlichen Takte, mit „Takt 1 jetzt“ (neu zählen, der Effekt läuft weiter) und „Nächster Teil“ zum Nachkorrigieren.

**Sortieren, Filtern, Tags:** Über der Liste wählst du „Gruppieren“ nach Genre, Ersteller (Eigene oder von der KI), Art (für einen Song, nach Takten, automatische Erkennung) oder Tag, und einen Filter auf einen dieser Werte. Der Browser merkt sich beides. Eigene Tags trägst du im Editor ein (mit Komma getrennt, bis 12). Der Ersteller wird automatisch gesetzt (KI-Import = „Von der KI“), lässt sich aber ändern. „Für Song“ setzt „Aufbau in Playlist übernehmen“. Der KI-Prompt erklärt diese Felder, die KI vergibt Genre und Tags gleich mit.

**Song analysieren:** Karte oben im Tab Playlists. Datei wählen oder hochladen (WAV, FLAC, MP3, OGG), „Analysieren“. Du siehst BPM, Länge, den erkannten Aufbau (Intro, Breakdown, Build-up, Drop …, mit Takten) und darunter die Pegel jedes Bands pro Takt als Farbstreifen. „Aufbau in Playlist übernehmen“ setzt den Aufbau in die Playlist im Editor (ohne offene Playlist entsteht eine neue) und schaltet auf „Nach Takten“. „Song-Log kopieren“ holt die Pegel pro Takt als Text, z. B. für einen KI-Chat. In der KI-Karte „Playlist mit KI bauen“ schickt das Häkchen „Song-Log mitschicken“ das Log mit (ausgegraut, bis oben ein Song analysiert ist; nach Neuladen der Seite einmal neu analysieren, das geht dank Zwischenspeicher sofort): Die KI baut dann eine Playlist genau für diesen Song. Die Analyse nutzt die Bänder und Schwellen aus dem Tab Audio und wird neben der Datei zwischengespeichert.

**Übergänge per Frequenzband:** Neben jeder Überblendzeit (Eintrag und Regeln) klappt „Band“ zwei Optionen auf. **Tempo treibt:** Der Pegel eines Bands (oder einer Rolle, oder des Gesamtpegels) bestimmt, wie schnell überblendet wird: still 0,15-fach, halber Pegel etwa normal, voller Pegel doppelt so schnell. So zieht z. B. ein Bass-Lauf den Übergang mit. **Warten auf:** Der Übergang startet erst, wenn das Band einen Pegel erreicht (z. B. Höhen ab 60 %, wenn die Hi-Hats wieder einsetzen), spätestens nach der eingestellten Zahl Takte. Solange zeigt die Playlist „wartet auf …“. Die Bänder kommen aus dem Tab Audio, beim Speichern prüft das Programm, ob es sie gibt.

**Varianten (mehrere Effekte an einer Stelle):** Im Playlist-Editor setzt „+ Variante“ unter dem Grund-Effekt oder unter einer Regel (Breakdown, Build-up, Drop) weitere Effekte an dieselbe Stelle, bis zu 8 zusammen. Bei jedem Durchlauf läuft ein anderer: Der Grund-Effekt wechselt, wenn der Eintrag neu beginnt (z. B. mit „Nach dem letzten Eintrag von vorn“), eine Regel bei jedem neuen Drop, Build-up oder Breakdown. „der Reihe nach“ geht 1, 2, 3, 1 …, „Zufall“ wählt zufällig, nie zweimal hintereinander denselben. Welche Variante gerade läuft, steht beim laufenden Eintrag (z. B. „2/3“), auch in der Live-Ansicht. Die KI kennt Varianten und kann sie selbst setzen.

**Playlist mit KI bauen:** Karte unten im Tab Playlists. Musikrichtung, Anzahl Einträge und Stimmung wählen, optional einen Wunsch dazu, „Prompt kopieren“ und in einen beliebigen KI-Chat einfügen. Der Prompt enthält das Playlist-Format, eure Effekte samt Presets, die Bänder, Geräte und Gruppen. Die KI darf auch neue Effekte vorschlagen. Unter „Effekte im Prompt“ hakst du ab, welche Effekte mitgehen (Alle, Keine, Nur musikreaktive oder einzeln, gemerkt pro Browser). Die KI nimmt dann nur diese oder schlägt neue vor. Antwort einfügen, „Prüfen“: Unbekannte Effekte, Presets oder Bänder werden weggelassen und als Hinweis gezeigt, die Vorschau zeigt jeden Eintrag mit seinen Regeln. Erst „Übernehmen“ speichert: neue Effekte landen im Ordner „KI · <Name>“, dann die Playlist. „Im Editor öffnen“ holt den Vorschlag ohne Speichern in den Editor (ohne neue Effekte).

Antippen einer Playlist startet sie von vorn. „Anhalten“ schaltet die Automatik aus, das Licht bleibt so, wie es gerade ist. „Stopp“ und „Raumlicht“ beenden die Playlist. „Nach dem letzten Eintrag von vorn“ macht eine Schleife daraus. Playlists liegen als JSON in `daten/playlists/` und wandern über Git mit. Live entscheidet nur das Programm nach diesen Regeln, ohne KI und ohne Internet.

## Live-Ansicht

`http://<IP des Rechners>:8080/live`, oder oben rechts im Editor auf **Live**. Gedacht für den DJ am Pult: dunkel, große Knöpfe, Bedienung unten in Daumenreichweite. Auf dem Tablet quer stehen die Knöpfe rechts.

**Aufbau:** Unten vier Reiter: Effekte, Playlist (nur wenn es welche gibt), Pads und Mehr (Fader, Gruppen, Ziel, Handy). Darüber immer die Not-Leiste mit Master, Blackout, Einfrieren, Flash und Strobo, am Handy in einer Zeile, am Handy quer als schmale Spalte rechts. Oben die Statuszeile: Tempo, Abschnitt der Audio-Erkennung, laufender Playlist-Teil und eine Verbindungs-LED (grün = verbunden, rot = keine Verbindung). Unter Mehr → Handy: Vibrieren bei Tipp (Android) an/aus. Der Bildschirm bleibt an, solange die Seite offen ist.

**Handy verbinden:** Im Editor oben das Handy-Symbol: QR-Code mit der fertigen Adresse (die IP des Rechners, der Port, `/live`), darunter die Geräte, die in den letzten 15 Minuten verbunden waren. **Firewall prüfen** fragt unter Windows nur lesend ab, ob das Netzprofil „Privat“ ist und eine Regel Python eingehend erlaubt (Block-Regeln gewinnen), und nennt, welcher Haken fehlt (auch „Alle eingehenden Verbindungen blocken“). **Firewall reparieren …** erledigt das auf Wunsch: Nach der Windows-Adminabfrage schaltet es Block-Regeln für die Python der App ab, legt eigene Regeln (Gruppe „Lichtsteuerung“, Programm + TCP-Port) neu an, erlaubt eingehende Regeln wieder und stellt öffentliche Netze auf „Privat“ (abwählbar). Danach wird automatisch neu geprüft.

| Knopf | Was passiert |
|---|---|
| Master | Gesamthelligkeit |
| Blackout | alles aus, nochmal drücken = wieder an |
| Einfrieren | hält das aktuelle Bild an. Master, Blackout, Flash und Strobo wirken weiter |
| Flash (halten) | alles weiß, solange der Finger drauf ist |
| Gruppen an/aus | Gruppe dunkel schalten bzw. wieder an, z. B. Fackeln aus. Ist ein Gerät in mehreren Gruppen, gewinnt „aus“ |
| Playlist | Nur wenn es Playlists gibt. Antippen startet eine Playlist von vorn. Läuft eine, stehen darüber der aktuelle Eintrag, der nächste und große Knöpfe Zurück, Weiter (Taste **N**) und Anhalten |
| Effekte | Die ganze Effekt-Bibliothek, nach Ordnern, mit Suchfeld (Taste **/**). Antippen = der Effekt läuft auf dem Ziel (Gruppen unter „Ziel“, nichts gewählt = alle Geräte) und bleibt, bis du etwas anderes antippst oder eine Playlist startest. Den laufenden Effekt nochmal antippen beendet ihn, darunter läuft wieder, was vorher lief. Presets stehen als kleine Knöpfe unter dem Effekt. Laufende Effekte haben einen grünen Rand und eine grüne LED. Ohne Ziel ersetzt der Effekt alles, was vorher lief |
| Ziel für Flash, Strobo und Effekte | Gruppen antippen, auf die Flash, Strobo und Effekte wirken sollen, z. B. nur die Decke. Nichts gewählt = alle |
| Strobo (halten) | Strobo über allem, solange der Finger drauf ist. Welcher Strobo: Tab System → Live-Knöpfe |
| Tap | Tempo antippen, der erste Tap legt die Eins fest |
| Fader | erscheinen unter „Mehr“, solange ein laufender Effekt „Fader 1–4“ nutzt |

Flash und Strobo gehen auch über Blackout und Master hinweg (gewollt: Blackout, dann Flash auf den Drop). Die Helligkeitsgrenze der Geräte und die Strombegrenzung gelten immer. Mehrere Finger gleichzeitig gehen. Reißt das WLAN beim Halten ab, schaltet das Programm Flash bzw. Strobo nach gut einer Sekunde selbst aus.

Am Rechner mit Tastatur: **T** Tap, **B** Blackout, **E** Einfrieren, **F** und **S** gedrückt halten für Flash und Strobo.

**Pad-Ansicht:** Reiter **Pads** unten. Dann sieht alles aus wie ein MIDI-Controller: oben die ganze Effekt-Bibliothek als Pads („Alle Effekte“ oder nur „Musik“), laufende Effekte leuchten grün, darunter Gruppen und eine Reihe mit Blackout, Freeze (Einfrieren), Flash, Strobo, Tap und Stopp, ganz unten der Master. Pads lösen schon beim Antippen aus, nicht erst beim Loslassen. Passt die Bibliothek nicht auf den Bildschirm, wird sie scrollbar: Effekte lösen per Finger dann beim Loslassen aus, die Funktionsreihe bleibt unten stehen. Das Tap-Pad blinkt im Takt, die Eins weiß. Handy hochkant: 3 Pads pro Reihe, quer 6, sonst 8. Den gewählten Reiter merkt sich jedes Gerät, `/live#pad` öffnet direkt die Pads. Fader gibt es nur unter „Mehr“.

Als eigene App installieren wie unten bei Handy und Tablet, dann heißt sie „Licht Live“ und startet direkt in der Live-Ansicht.

**Gruppen anlegen:** Im Editor neben „Ziel“ (Tab Raum, Effekte) auf **Gruppen …**. Dort Gruppen anlegen, umbenennen, löschen und Geräte per Antippen zuordnen. Ein Gerät darf in mehreren Gruppen sein. Beim Umbenennen ziehen laufende Zuweisungen mit, in Playlists das Ziel danach neu wählen. Ist eine Gruppe in der Live-Ansicht aus, zeigt der Tab Raum das an, mit Knopf „Alle an“. Flash und Strobo gehen auch über ausgeschaltete Gruppen hinweg, wie über Blackout.

**PIN für den Editor:** Tab System → Zugang. Mit PIN fragt der Editor auf anderen Geräten danach, die Live-Ansicht bleibt frei. Am Rechner selbst geht es immer ohne PIN, so kann man sich nicht aussperren. Wer die Startadresse ohne `/editor` öffnet, landet ohne PIN in der Live-Ansicht. Die PIN ist gegen neugierige Gäste gedacht, nicht als echte Sicherheit: Die Verbindung im WLAN ist unverschlüsselt. Sie liegt gehasht in `daten/secret.json`, die Datei ist nicht in Git.

## Auf Handy und Tablet

Im selben WLAN `http://<IP des Rechners>:8080/editor` öffnen. Die Adresse steht beim Start in der Konsole. Beim ersten Start fragt die Windows-Firewall nach: private Netzwerke erlauben.

**Als App auf den Startbildschirm:**
- iPhone/iPad: Safari → Teilen → „Zum Home-Bildschirm“
- Android: Chrome → Menü → „App installieren“ bzw. „Zum Startbildschirm hinzufügen“

Danach startet sie im Vollbild ohne Browserleiste.

Die Oberfläche passt sich an:
- **Handy:** Oben Tempo, Tap, Master und Blackout, darunter die Tabs zum Wischen.
- **Tablet hochkant:** Raumansicht und Bedienfelder untereinander.
- **Tablet quer:** wie am Rechner.

**Bedienung mit dem Finger:**

| Wo | Geste |
|---|---|
| Raum: Draufsicht/Wand | Gerät antippen und ziehen = verschieben, drehen mit den Dreh-Knöpfen unter „Position“ |
| Raum und Effekte: 3D | Wischen = drehen, zwei Finger = zoomen |
| Effekte | „Liste zeigen“ klappt die Bibliothek auf, nach der Auswahl klappt sie wieder zu |
| Audio: Zeitleiste | Tippen = springen; „Schleife ziehen“ und dann über die Stelle ziehen = Schleife |

Dass der Bildschirm von selbst anbleibt, erlauben Browser nur über HTTPS. Über die normale WLAN-Adresse geht das nicht. Am Tablet am Pult deshalb die automatische Sperre in den Geräteeinstellungen abschalten oder verlängern.

## Start mit dem Rechner

```bash
python -m lichtsteuerung service install      # einrichten und gleich starten
python -m lichtsteuerung service status
python -m lichtsteuerung service uninstall
```

- **Windows:** unsichtbares Skript im Autostart-Ordner des Benutzers (kein Admin nötig), startet bei der Anmeldung und nach einem Absturz neu. Für den Raum-PC: automatische Anmeldung einrichten
- **Linux:** systemd-Benutzerdienst mit Neustart bei Absturz. Damit er schon vor der Anmeldung läuft: einmalig `sudo loginctl enable-linger <benutzer>`
- **macOS:** LaunchAgent (`~/Library/LaunchAgents/de.lichtsteuerung.plist`), startet bei der Anmeldung und nach einem Absturz neu. Nach „Beenden“ im Editor bleibt es bis zur nächsten Anmeldung aus

Beim Start kommt der letzte Zustand zurück (laufende Effekte, Master, Live-Eingang falls in Audio → Eingang aktiviert). Log: `daten/logs/lichtsteuerung.log`.

## Datenordner und Git

Standard: `lichtsteuerung/daten/` im proberaum-Repo, mit `devices.json`, `psus.json`, `settings.json`, `effects/`, `effect-folders.json` (Ordner und Reihenfolge der Effekte), `midi.json` (MIDI-Zuordnungen), `wuensche.md` (Wunschliste), `playlists/`. Ein Ordner `scenes/` stammt von vor v0.54.0 und wird nicht mehr gelesen.

- Änderungen in der Oberfläche landen sofort in den Dateien. **Git-Commit erst beim Beenden**, ein Commit für die ganze Sitzung (die einzelnen Änderungen stehen in der Commit-Nachricht), und zwar **nur der Datenordner**. Danach lädt das Programm zu GitHub hoch. Beides abschaltbar im Tab System unter Daten & GitHub
- **Beenden:** Knopf mit dem Ein/Aus-Symbol rechts neben „Live“. Er sichert, lädt hoch, beendet das Programm und zeigt, ob alles geklappt hat. Läuft das Programm per Autostart, bleibt es bis zum nächsten Windows-Start aus. Strg+C in der Konsole sichert genauso. Wird das Fenster einfach geschlossen oder der Rechner ausgeschaltet, holt das Programm den Commit beim nächsten Start nach (hochgeladen wird dann beim nächsten Beenden)
- Hochladen klappt nicht, wenn auf GitHub ein neuerer Stand liegt: erst aktualisieren (Update-Knopf), dann wird beim nächsten Beenden hochgeladen. Das Update-Skript selbst committet beim Stoppen nur und lädt nicht hoch
- Steckt Git in einem unfertigen Merge oder Rebase, zeigt der Editor oben einen Hinweis mit den Befehlen zum Aufräumen. Bis dahin wird nur in die Dateien gespeichert
- **Nur für diesen Rechner:** `local-settings.json` mit Soundkarte (Eingang, Ausgabe, ASIO/Exklusiv), Verstärkung, Licht-Vorlauf, „Live-Eingang beim Start“, Port der Oberfläche und den beiden Git-Schaltern. Die Datei ist nicht in Git, damit jeder Rechner seine eigene Soundkarte behält. Beim ersten Start übernimmt das Programm diese Werte aus `settings.json` und nimmt sie dort heraus. Daneben liegt `local-settings.backup.json` als zweite Kopie. Ist `local-settings.json` kaputt (z. B. leer nach einem Absturz von Windows), startet das Programm trotzdem: Es legt die Datei als `local-settings.kaputt-<Zeit>.json` beiseite, nimmt die Kopie oder Standardwerte und sagt das oben im Editor
- Gespeichert wird jede Datei erst in eine temporäre Datei, die fest auf die Platte geschrieben und dann umbenannt wird. Nach einem Absturz oder Stromausfall steht so die alte oder die neue Fassung da, keine leere Datei
- Nicht versioniert: `local-settings.json` (mit Kopie und beiseitegelegten kaputten Fassungen), `runtime.json` (letzter Zustand), `secret.json` (PIN), `recordings/` (Audio), `logs/`
- Die Dateien sind von Hand bearbeitbar. Ungültige Werte meldet das Programm mit Datei und Feld

Einmalig pro Rechner, sonst bricht `git pull` ab, sobald das Programm eigene Daten-Commits gemacht hat und neuer Code dazukommt:

```bash
git config --global pull.rebase true
```

Abgleich zwischen Zuhause und Proberaum: Hochladen passiert beim Beenden. Den Stand vom anderen Rechner holt der Update-Knopf (oder von Hand `git pull`). Hochladen von Hand geht weiter mit `git push`.

## MIDI

Tab **MIDI** (MIDI = Musical Instrument Digital Interface). Zwei Richtungen, beide optional:

**Controller steuert die Lichtsteuerung** (jeder Controller mit Pads oder Reglern)
1. Controller anstecken, „Neu suchen“, unter „Controller (Eingang)“ auswählen
2. Funktion wählen (einzelner Effekt, Blackout, Raumlicht, Flash/Strobo halten, Einfrieren, Master, Fader 1–4, Gruppe an/aus, Tap, Wiedergabe …), „Zuordnen“, dann am Controller das Pad drücken oder den Regler bewegen
3. Pads lösen beim Drücken aus. Ein Effekt-Pad startet den Effekt auf dem Ziel der Live-Ansicht (gewählte Gruppen, sonst alle) und beendet ihn beim nächsten Drücken. Flash und Strobo laufen, solange das Pad gehalten wird. Regler (CC, Control Change) setzen Master und Fader. Eine Taste, die schon belegt war, wird dort gelöst
4. „Pads leuchten mit“: Das Programm schickt dem Controller die Note zurück (Standard 127 = an, 0 = aus), für laufende Effekte, Blackout, Einfrieren, Flash, Strobo und Gruppen. Das verstehen die meisten Pad-Controller. Bei vielen wählt der Wert die LED-Farbe (Tabelle im Handbuch des Controllers): „LED an“ und „LED aus“ gelten für alle Pads, bei jeder Zuordnung lässt sich unter „LED-Farbe“ ein eigener Wert für „an“ setzen. Ein „aus“-Wert über 0 lässt dunkle Pads gedimmt leuchten
5. „Anschlagstärke steuert die Intensität“ (bei Flash und Strobo): Leicht angeschlagen leuchtet es schwächer, voll angeschlagen voll. Der Anschlag beim Drücken gilt, solange das Pad läuft; ganz leicht bleibt bei 10 %, damit man etwas sieht

**Lichtsteuerung steuert andere Programme** (z. B. Milkwave, MDropDX12, NestDrop, Resolume)
- Pro Signal lässt sich wählen, wann es läuft: immer, nur im Drop, nur im Build-up, nur im Breakdown oder nur außerhalb davon. Zum Beispiel die Beat-Note auf jeden Beat, aber nur im Drop
- Beat und Takt-Eins mit Tempo-Wahl: ¼, ½ (nur jedes 4./2. Signal, ½ auf 1 und 3), 1×, 2× oder 4× (zusätzliche Signale gleichmäßig dazwischen, Abstand aus dem erkannten Tempo)
- Gesendet werden Noten für Beat, Takt-Eins, Drop, Build-up, ruhige Stelle, ruhige Phase (49), Stille (50, sobald die Erkennung „Stille“ meldet), Musik-Einsatz nach Stille (51), jede Kick und Snare, Einsätze von Hi-Hats und Vocal, Flash/Strobo/Blackout/Einfrieren (solange an), dazu optional das Tempo als MIDI Clock. Alles einzeln abschaltbar, Noten und Kanal änderbar
- **Pegel als Regler (CC):** Jedes Band (Sub, Bass …), der Gesamtpegel, die Rollen Synth/Vocal/Hi-Hats und die Build-up-Spannung lassen sich laufend als Regler-Wert 0–127 senden, z. B. damit Visuals mit dem Bass atmen. Einschalten vergibt die nächste freie Regler-Nummer ab 20, änderbar. Gesendet wird nur, wenn sich der Wert ändert (höchstens gut 60 Mal pro Sekunde), mit demselben Vorlauf wie das Licht
- Ereignisse kommen um den Licht-Vorlauf früher, genau wie beim Licht
- Im Zielprogramm MIDI-Learn starten und hier „Senden“ drücken, so lernt es jedes Signal einzeln
- **Linux und macOS:** Ausgang „Eigenes Gerät „Lichtsteuerung““ wählen, das Zielprogramm sieht dann ein MIDI-Gerät dieses Namens
- **Windows:** Ein Programm kann dort kein eigenes MIDI-Gerät anlegen. Einmal pro Rechner einen Loopback-Anschluss anlegen:
  - Windows 11 mit Windows MIDI Services: in der App „MIDI Settings“ einen Loopback anlegen (bei der ersten Einrichtung bietet sie Standard-Loopbacks an)
  - oder das Gratis-Programm loopMIDI installieren und einen Anschluss anlegen
  - Danach im Tab MIDI „Neu suchen“, den Anschluss als Ausgang wählen. Das Zielprogramm wählt denselben Anschluss als Eingang
- MilkDrop3 selbst kann kein MIDI empfangen. Die Ableger Milkwave und MDropDX12 haben MIDI-Learn

**Controller als Bild:** Oben im Tab MIDI steht dein Controller als Bild: jede zugeordnete Taste als Pad (Nummer und Funktion), jeder Regler als Fader mit seinem letzten Wert. Was du am Controller drückst, leuchtet dort auf, so siehst du sofort, ob die richtige Taste ankommt. Pad oder Fader antippen lernt die Zuordnung neu, Funktionen ohne Taste stehen darunter. Die Liste „Steuern per Controller“ bleibt wie gehabt.

Die Auswahl der Anschlüsse gilt nur für diesen Rechner (`local-settings.json`). Zuordnungen und Noten stehen in `daten/midi.json` und wandern über GitHub mit. Nötig sind die Pakete `mido` und `python-rtmidi` (stehen in `requirements.txt`, `update-windows.bat` installiert sie).

## KI über Claude Desktop

Claude Desktop (die App von Anthropic, läuft mit dem normalen Pro-Abo, ohne API-Schlüssel und ohne Zusatzkosten) kann direkt mit der Lichtsteuerung reden. Du schreibst dort z. B. „Bau mir eine Neurofunk-Playlist für den Song von gestern“, und Claude liest eure Effekte, schlägt das Format nach und legt die Playlist samt neuer Effekte im Programm an. Kein Kopieren und Einfügen mehr. „Prompt kopieren“ für andere KIs bleibt wie bisher.

**Einrichten (einmal pro Rechner):**

1. Claude Desktop installieren und anmelden (claude.ai/download).
2. Im Ordner `lichtsteuerung` doppelt auf `claude-desktop-einrichten.bat` klicken. Es trägt die Lichtsteuerung in die Einstellungen von Claude Desktop ein (andere Einträge bleiben, die alte Datei wird als `.bak` gesichert). Läuft die Lichtsteuerung nicht auf Port 8080: `claude-desktop-einrichten.bat --port 8081`.
3. Claude Desktop ganz beenden (auch das Symbol unten rechts im Infobereich) und neu starten.
4. Lichtsteuerung starten. In Claude Desktop erscheint unter dem Werkzeug-Symbol im Eingabefeld „lichtsteuerung“. Beim ersten Benutzen fragt Claude, ob es die Werkzeuge verwenden darf.

Klappt das Eintragen nicht (z. B. Claude Desktop aus dem Microsoft Store), zeigt das Skript den Eintrag an. Dann in Claude Desktop unter Einstellungen → Entwickler → „Konfiguration bearbeiten“ einfügen. Anzeigen ohne Schreiben: `python -m lichtsteuerung claude-einrichten`.

**Was Claude darf:** Effekte, Presets, Playlists, Band-Profile und Song-Logs lesen (auch einen Song analysieren), das Effekt- und Playlist-Format nachschlagen, Effekte prüfen, Effekte und Playlists neu anlegen und ändern. Neue Effekte aus Playlists landen im Ordner „KI · <Name>“, Playlists bekommen den Ersteller „KI“.

**Was Claude nicht darf:** löschen, etwas live schalten oder eine Playlist starten, Geräte oder Einstellungen ändern. Dafür gibt es schlicht keine Werkzeuge. Live entscheidet weiter nur das Programm, gestartet wird von dir.

**Technik:** Claude Desktop startet `python -m lichtsteuerung mcp --port 8080` selbst (Model Context Protocol über stdin/stdout). Dieser kleine Server ruft die laufende Lichtsteuerung über `http://127.0.0.1:<port>` auf, also nur auf demselben Rechner und ohne PIN. Er braucht keine zusätzlichen Pakete. Läuft die Lichtsteuerung nicht, sagt Claude das, statt Fehler zu werfen.

## Ohne Hardware testen

```bash
python -m lichtsteuerung.sim --count 5 --register http://localhost:8080
```

Fünf simulierte Röhren `adegan-101` … `adegan-105` mit farbiger Terminal-Anzeige. Sie beantworten auch Konfiguration und Presets wie WLED, die Einrichtung lässt sich also testen. Ein Leihgerät simulieren: `--prefix wled --type 9 --pixels 60 --wled-name "Bar links" --maxpwr 2500 --ddp-port 4060 --http-port 8090 --mdns`.

## Für die Party packen

Der **Party-Player** ([`player/`](../player/)) ist ein eigenes, kleines Programm nur für den Abend. Er ist noch im Test und spielt bisher Effekte ohne Musik. Im Tab System unter „Party-Player“ schreibt „Für Party packen“ (`GET /api/party`) alles in eine Datei: Effekte mit Presets, Geräte, Stromgrenzen. Dabei wird jeder Effekt einmal gerechnet, Formeln werden in einfache Rechenschritte übersetzt. Was nicht rechnet, bleibt draußen und wird angezeigt.

Wer an der Effekt-Rechnung etwas ändert (`effects/`, `engine.py`, `geometry.py`, `power.py`), zieht den Player mit: `python -m pytest ../player/tests` vergleicht beide Bild für Bild.

## Versionen

Die Version steht oben neben „Lichtsteuerung“ (Maus darüber zeigt Stand und Datum) und bei jedem Abschnitt der Neuigkeiten.

1. **0.n.0** zählt hoch, wenn eine neue Funktion dazukommt (z. B. 0.2.0 → 0.3.0).
2. **0.n.m** zählt hoch bei Fehlerkorrekturen und Anpassungen an bestehenden Funktionen (z. B. 0.3.0 → 0.3.1).
3. Jede Änderung am Programm bekommt eine neue Nummer. Sie steht in `lichtsteuerung/__init__.py` und am Ende der obersten Überschrift in `CHANGELOG.md`, ein Test prüft, dass beide gleich sind.
4. Wann die **1.0** kommt, entscheidet Jan. Ab dann bekommt jede große Version einen Namen nach einem festen Schema.

## Projektstruktur und Tests

```
lichtsteuerung/
  lichtsteuerung/
    __main__.py     Start, Kommandozeile (serve, discover, service, schema-doc, mcp, claude-einrichten)
    app.py          Web-Backend: REST-API, WebSocket, Oberfläche, PIN-Prüfung
    access.py       PIN für den Editor
    core.py         gemeinsamer Kern: Konfiguration, Prüfung, Aktionen, Einrichtung
    engine.py       Render-Schleife (eigener Thread)
    effects/        Effekt-Format, Generatoren, Modulation, Prüfung, KI-Prompt, Beispiele
    audio/          Analyse, Taktuhr, Quellen, Vorab-Analyse
    party.py        „Für Party packen“: Datei für den Party-Player (party_formula.py übersetzt die Formeln)
    segments.py     Segmente: Teile eines WLED-Geräts als eigene Geräte
    wled_setup.py   Geräte-Einrichtung
    service.py      Start mit dem Rechner
    mcp_server.py   KI über Claude Desktop (MCP über stdio, ruft die API auf 127.0.0.1)
    power.py, ddp.py, geometry.py, models.py, datastore.py, library.py, …
    sim.py          WLED-Simulator
    static/         Oberfläche (HTML/JS-Module ohne Build-Schritt): editor.html, live.html,
                    Schrift und Symbole lokal (fonts/, icons.svg, siehe LICENSES.md)
  tests/            pytest (194 Tests, inkl. Ende-zu-Ende gegen den Simulator)
  docs/             Projektplan, Effekt-Format
  design-system/    Farben, Schrift, Regeln der Oberfläche (MASTER.md, pages/live.md)
  daten/            Datenordner (entsteht beim ersten Start)
```

```bash
pip install pytest
python -m pytest -q
```

**Design absichern** (`tests/test_ui_design.py`, läuft nur mit Playwright und Chromium, sonst übersprungen):
1. **Screenshots:** 12 Ansichten (alle Editor-Tabs, Effekte und Audio am Handy, Live-Ansicht) mit frischem Datenordner, verglichen mit `tests/visual/baseline/`. Zappelige Teile (3D-Vorschau, Spektrum, fps, Version) sind abgedeckt, Animationen aus. Weicht mehr als 0,4 % der Pixel ab, schlägt der Test fehl und legt Ist-Bild und Unterschied (rot markiert) in `tests/visual/_out/`.
2. **Gewollte Änderung:** `LICHT_VISUAL_UPDATE=1 python -m pytest tests/test_ui_design.py` schreibt neue Vergleichsbilder, dann mit committen. Die Bilder hängen an Betriebssystem und Browser-Version (`baseline/meta.json`); passt das nicht, wird nicht verglichen statt falsch zu melden.
3. **Barrierefreiheit** (auf jedem System mit Playwright): Kontrast aller sichtbaren Texte nach WCAG (4,5:1, große Schrift 3:1) in allen Tabs am PC und Handy, jedes Bedienelement hat einen Namen, kein positiver tabindex, sichtbarer Fokus beim Durchtabben, Dialoge schließen mit Esc.
4. Installieren auf einem Entwicklungsrechner: `pip install playwright` und `python -m playwright install chromium`.

Oberfläche ändern: vorher `design-system/MASTER.md` lesen (Farbvariablen, Symbole aus `static/icons.svg`, Prüfliste). Für die Live-Ansicht gilt zusätzlich `design-system/pages/live.md`.
