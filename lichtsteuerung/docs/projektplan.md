# Projektplan: Zentrale Lichtsteuerung (WLED + Audio-Engine + Effektgenerator)

*Arbeitstitel offen, Name wird festgelegt, wenn das Ganze Form annimmt · Stand: 06.12.2026*

## Umsetzungsstand

| Phase | Stand |
|---|---|
| 1 – Pipeline | ✅ umgesetzt |
| 2 – Effekt-Engine | ✅ umgesetzt |
| 3 – Audio | ✅ umgesetzt |
| 4 – Szenen & Betrieb | ✅ umgesetzt, Szenen samt Effekt-Pads in v0.54.0 wieder entfernt (nicht genutzt). Was unten zu Szenen steht, ist überholt |
| 5 – Live & App | ✅ umgesetzt: Live-Ansicht `/live` als eigene App mit Pad-Ansicht, Gruppen an/aus, PIN für den Editor, neues Design |

Alles getestet gegen den WLED-Simulator (174 automatische Tests, inkl. Ende-zu-Ende). Erste Tests mit echten Röhren laufen, dabei war eine leichte Verzögerung über WLAN sichtbar (Laptop noch im WLAN), siehe „Latenz über WLAN“. Für den ersten Praxistest reichen 10 Minuten: Programm starten, Röhren suchen, „Alle eigenen einrichten“, einen Effekt zuweisen.

**Entscheidungen aus Phase 5:**
- **Makros = benannte Fader:** Effekte koppeln Parameter über die Modulation an Fader 1–4, jeweils mit eigenem Bereich. Die Szene gibt den Fadern Namen („Intensität“). Die Live-Ansicht zeigt nur Fader, die die aktive Szene nutzt oder benennt.
- **Flash und Strobo nur solange gedrückt**, beide über Master und Blackout, aber nie über Helligkeits- und Stromgrenze. Der Browser wiederholt „an“ alle 0,4 s, ohne Nachricht schaltet der Server nach 1,2 s ab (WLAN-Abriss). Strobo-Effekt wählbar.
- **Einfrieren** hält das Effektbild an, ein Szenenwechsel hebt es auf.
- **Pad-Ansicht** (Wunsch Jan) als zweite Darstellung der Live-Ansicht: Raster wie ein MIDI-Controller, Szenen und Funktionen als Pads, Auslösen beim Drücken. Die Pads ordnen sich vorerst automatisch (Szenen alphabetisch). Eigene Anordnung später zusammen mit MIDI (Phase 6), dann mit demselben Raster wie der echte Controller.
- **Gruppen** (Wunsch Jan): Verwaltung im Editor („Gruppen …“ neben dem Ziel). Live: an/aus (Gerät in mehreren Gruppen: aus gewinnt, bleibt nach Neustart aus) und Ziel für Flash/Strobo (nichts gewählt = alle). Flash/Strobo gehen über ausgeschaltete Gruppen wie über Blackout. Umbenennen zieht Szenen und Zuweisungen mit, Löschen warnt bei genutzten Gruppen.
- **Segmente** (Wunsch Jan): die LEDs eines WLED-Geräts in Teile aufteilen, jedes Teil ein Gerät mit `controller` und `start`. IDs `<Gerät>.<Nr>`. IP, Netzteil, Stromgrenze und Einrichtung bleiben beim Gerät (die Grenze gilt für alle Segmente zusammen). Lage, Typ, Gruppen, Helligkeitsgrenze und Effekte hat jedes Segment. Effekte auf dem Gerät gelten für alle Segmente, damit bestehende Szenen weiterlaufen. Ein DDP-Bild pro Gerät, also keine zusätzliche Latenz. Bereiche lassen sich aus WLED übernehmen.
- **Effekt-Presets** (Wunsch Jan): Varianten eines Effekts, die nur die Abweichungen speichern (Werte des Effekts, geänderte Felder je Ebene). Änderungen am Effekt wirken auf alle Presets, außer bei Werten, die das Preset festlegt. Aufbau (Ebenen, ihre Art) ändert nur der Effekt; passt ein Preset nicht mehr, wird es markiert und Szenen fallen auf den Effekt zurück. Szenen-Eintrag: `{target, effect, preset?}`. Speicherort `daten/presets/<Effekt>.json`, damit das Effekt-Format für Editor und KI unverändert bleibt.
- **PIN nur für den Editor**, Live bleibt frei, vom Rechner selbst immer ohne PIN. PIN gehasht in `secret.json`, nicht in Git. Schutz gegen Gäste, keine echte Sicherheit (kein HTTPS).
- **Design:** Konsolen-Look wie ein Lichtpult (Anthrazit, Akzent Signalblau), Grundregeln aus dem Skill ui-ux-pro-max, siehe `design-system/MASTER.md`. Schrift (IBM Plex Sans Condensed, JetBrains Mono) und Symbole (Lucide) lokal, damit alles ohne Internet läuft.

**Nach Version 1 (Dezember 2026, Wünsche Jan):**
- **Fester Pegelmodus:** Schalter „Automatisch / Fest (dBFS)“. Fest = absolute Eingangspegel in dBFS, kein Einmessen (Entscheidung Jan). Pro Band ein Bereich für 0–100 %, feste Schwellen für ruhige Stelle (Bass Ø 1,5 s als Rechteckfenster), Build-up (Ø 1 s) und Drop (Bass kurz). Grund: Nach ruhigen Stellen hat die Automatik den Bezug abgesenkt, normale Lautstärke wirkte dann wie ein Drop. Die Automatik bleibt für unbekannte Quellen.
- **Frei einstellbare Frequenzbänder** (Entscheidung Jan): 1–8 Bänder mit Bereich in Hz, Überlappung erlaubt. Effekte nutzen die Band-ID als Quelle, ein fehlendes Band liefert 0 (Warnung beim Löschen, Hinweis im Editor und beim KI-Import). Pro Band wählbar, ob es als „Bass“ (ruhige Stelle, Drop, Taktanfang) oder für den Build-up zählt. Ab Werk Bass/Mitten/Höhen wie bisher.
- **Längen in Beats/Takten**, pro Feld umschaltbar (Entscheidung Jan): Überblendzeit der Szenen, Anstieg/Abklingen der Modulationen, Mindestdauer der ruhigen Stelle und Drop-Phase. Sehr kurze Zeiten (Blitzdauer, Pegel-Anstieg) bleiben in Millisekunden. Takt-Sync zusätzlich mit ½ Schlag und 16 Takten.
- **BPM-Erkennung:** Unter lautem Dauer-Bass (Reese) lag aubios Sicherheit unter 1,0, alle Beats wurden verworfen, die Anzeige blieb bei 174. Die Beat-Erkennung hört jetzt nur oberhalb von 1 kHz (Snare, Hi-Hats). Filter und Mindest-Sicherheit sind einstellbar.
- Die Vorab-Analyse einer Datei wird neu gerechnet, wenn sich analyserelevante Einstellungen ändern.
- **Git nur beim Beenden** (Entscheidung Jan): Knopf „Programm beenden“ im Editor (mit Rückfrage), sichert per Commit und lädt zu GitHub hoch. Beim Start wird Liegengebliebenes nachcommittet. Hängende Merges/Rebases zeigt der Editor als Hinweis.
- **Effekt-Bibliothek ordnen** (Entscheidung Jan): verschachtelte Ordner und eigene Reihenfolge per Ziehen (Maus und Touch), dazu Schlagwörter am Effekt als Filter und ein Umschalter Name/zuletzt geändert. Ordner und Reihenfolge in `effect-folders.json`, die Effekt-Dateien bleiben flach (IDs ändern sich nicht, Szenen bleiben gültig). Auswahlfelder gruppieren nach Ordner.
- **MIDI** (Phase 6, Entscheidung Jan: vor Praxistest und Logik-Umbau): Tab „MIDI“. Eingang generisch per MIDI-Learn auf die zentralen Aktionen, Pads lösen beim Drücken aus, Halten-Aktionen enden beim Loslassen, LED-Rückmeldung per Note zurück. Ausgang an andere Programme (z. B. MilkDrop-Ableger): Ereignisse, Szenenwechsel und Live-Knöpfe als Noten, MIDI Clock. Windows über einen Loopback-Anschluss (Windows MIDI Services oder loopMIDI), Linux/macOS als eigenes Gerät. Zuordnungen in `midi.json`, Anschlüsse pro Rechner. Bandpegel als Regler (CC) bewusst noch nicht.
- **Effekt- und Szenen-Logik** (Fragerunde mit Jan, 7. Dezember 2026): Pro Ziel nur ein Effekt, unklarer Unterschied Effekt/Preset/Szene und zu wenig Eingriff live stören. Live will Jan vor allem Szenen wechseln und Effekte direkt über Pads auslösen. Fehlt: mehrere Effekte übereinander, Ebenen nur für Drop/Build-up/ruhige Stellen, Szenen aus Effekten als Bausteinen, Szenenwechsel auf den Takt. Reihenfolge: (1) Effekt-Pads, (2) Wechsel auf den Takt, (3) Szenen als Ebenen-Stapel.
- **Effekt-Pads** (Entscheidung Jan): bis zu 8 pro Szene, lösen einen Effekt direkt aus (keine Überlagerung), auf den live unter „Ziel“ gewählten Gruppen, sonst alle. Verhalten pro Pad: Halten, Umschalten, Setzen. Zugewiesen wird pro Gerät, damit nichts Spezielleres aus der Szene gewinnt. Danach gilt wieder die Szene. Master, Blackout und Gruppen gelten. MIDI über die Plätze 1–8 der aktiven Szene.
- **Wunschliste** (Entscheidung Jan): Glühbirnen-Knopf im Editor, Eintrag mit Text, Datum, Status. Liegt als Markdown-Checkliste `daten/wuensche.md` im Datenordner, kommt beim Beenden auf GitHub und ist damit auch für Claude lesbar.
- **Neuigkeiten-Fenster** (Entscheidung Jan): `CHANGELOG.md` handgeschrieben in Alltagssprache, nach Datum und Bereich. Jede Änderung bekommt dort einen Punkt. Der Editor zeigt neue oder geänderte Punkte nach einem Update einmal pro Browser, sonst über das Megafon-Symbol.
- Weitere Wünsche (MIDI-Eingang fürs Liveboard und virtuelles MIDI-Gerät, Live-Tab, Daten-Sync, Effektbibliothek …) stehen in der Feature-Liste im Claude-Projekt.

**Entscheidungen aus Phase 1:**
- **Namensschema optional:** Eigene Geräte werden über `adegan-<Ziffer><Nr>` erkannt, fremde und geliehene WLED-Geräte genauso unterstützt. Sie bekommen Name, Pixelanzahl, Matrix-Größe und Stromgrenze aus WLED selbst. Gerätetypen sind frei definierbar, die Ziffer im Namensschema ist nur eine optionale Eigenschaft des Typs.
- **Helligkeitsgrenze pro Gerät bzw. Typ** zusätzlich zur Strombegrenzung: Die Röhren sollen ohnehin nicht voll leuchten, sonst wird es auf dem Floor zu hell.
- **Daten im proberaum-Repo** (`lichtsteuerung/daten/`): ein Repo für Code und Daten, Abgleich Zuhause ↔ Raum per `git pull`/`git push`. Auto-Commits des Programms enthalten nur den Datenordner.
- **Oberfläche:** Flask mit eingebautem Server, JavaScript-Module ohne Build-Schritt. Tabs: Raum, Szenen, Effekte, Audio, Geräte, Einstellungen.

**Entscheidungen aus Phase 2–4:**
- **Modulation und Takt-Sync** schon in Phase 2 ins Effekt-Format aufgenommen, damit der Editor nur einmal gebaut wird. Quellen: Bänder, Beat, Taktanfang, Drop, Build-up, LFO, Zufall, Fader 1–4.
- **Beat-Erkennung mit aubio** (Entscheidung Jan). Unter Windows nur über conda-forge (Python 3.11) installierbar, ohne aubio laufen Tap-Tempo und feste BPM. aubio erkennt DnB oft im halben Tempo, das korrigiert ein einstellbarer BPM-Bereich (Standard 100–200).
- **Geringstmögliche Latenz** (Anforderung Jan): Blöcke mit 256 Samples (5,8 ms), Pegel über Bandfilter statt FFT-Fenster, Drop-Erkennung ca. 10 ms nach dem echten Drop, Render-Schleife rechnet sofort bei Drops/Bass-Einsätzen und genau zum vorhergesagten Beat, Windows-Timer 1 ms, WASAPI/ASIO statt MME, optional exklusiv. Die Software-Strecke wird gemessen und angezeigt.
- **Vorab-Analyse von Dateien** speichert jede Sekunde den Analysezustand. Beim Springen in der Datei übernimmt die Live-Analyse die Vorgeschichte, Drops werden auch direkt nach dem Springen erkannt.
- **Geräte-Einrichtung nur auf Knopfdruck** (Entscheidung Jan), mit Vorschau „aktuell → Ziel“. Es werden nur Schlüssel geschrieben, die es in der WLED-Konfiguration des Geräts gibt. Fehlende werden als „von Hand prüfen“ gemeldet, nicht geraten. Leihgeräte werden nie automatisch angefasst.
- **Ausfall-Grundlicht** als WLED-Preset 250 (Standard: einfarbig #ff5010, 15 %) und Boot-Preset. Standardmäßig dunkel, weil dabei nur WLED selbst begrenzt.
- **Start als Dienst für Windows und Linux** (Entscheidung Jan): Windows über ein unsichtbares Skript im Autostart-Ordner (ohne Adminrechte, Neustart bei Absturz), Linux als systemd-Benutzerdienst.
- **WLED-Nachbauten:** Feuer (Fire 2012), Kerze, Theater, Meteor, Gewitter. Atmen, Lauflicht, Scanner, Funkeln und Regenbogen decken die vorhandenen Generatoren ab.
- **Strobo** als eigener Generator (Wunsch Jan): Tempo frei oder im Takt, Blitzdauer, Anzahl und Breite der Streifen, Unschärfe, zufällige oder gleichmäßige Stellen. Jeder Blitz leuchtet mindestens ein Bild. Neue mitgelieferte Beispiele werden bestehenden Datenordnern nachgeliefert (Liste in `beispiele.json`), gelöschte kommen nicht wieder.

**Latenz über WLAN (nach den ersten Hardware-Tests):**
- **Licht-Vorlauf:** Was vorhersehbar ist, wird um die Laufzeit Rechner → LEDs früher gerechnet. Live: die Taktuhr (Beats, Takte, taktsynchrone Ebenen). Dateien: alles, die Analyse läuft vor dem Hören. Live-Pegel und Drops lassen sich nicht vorziehen.
- **Bild-Timing passend zu WLED:** WLED zeigt höchstens alle 15 ms ein Realtime-Bild (Quellcode `udp.cpp`). Statt Extra-Bildern auf dem Beat werden die Bilder davor leicht gestreckt, nie enger als 16 ms.
- **Einrichtung:** Den WLAN-Schlafmodus übernimmt WLED erst beim Neustart. Beim D1 Mini (ESP8266) ist er ab Werk an. Die Einrichtung startet das Gerät deshalb danach neu und warnt bei schwachem Signal und ungünstigem LED-Pin.
- **Latenz messen** pro Gerät (Funkstrecke, Ausreißer) mit Vorschlag für den Licht-Vorlauf. Pakete mit WLAN-Vorrang markiert (DSCP CS6 → WMM-Sprach-Warteschlange).
- **Grenze:** Gegen unregelmäßige Verzögerung (Jitter) hilft nur ein besseres Funknetz oder eine eigene ESP-Firmware mit Zeitstempeln. Das kann WLED nicht.
- **Montage an Wand, Decke oder Boden** (Wunsch Jan): Pro Gerät wird gespeichert, wo es hängt (Wand mit Abstand/Höhe/Winkel, Decke, Boden oder frei), Position und Drehung berechnet das Programm daraus. Wandansicht zum Verschieben, Wandnamen frei wählbar. Ändern sich die Raummaße, bleiben die Geräte an ihren Flächen.
- **ASIO unter Windows** als Einstellung (Entscheidung Jan). Die Audio-Bibliothek lädt ASIO nur auf Anfrage, ein fehlerhafter ASIO-Treiber kann dabei den Prozess abstürzen lassen. Deshalb wird ASIO vorher in einem eigenen Prozess getestet, beim Einschalten und bei jedem Start. Die Datei-Ausgabe bleibt bei WASAPI.

---

## Ziel

Ein Programm, das zentral von einem Rechner aus alle WLED-Geräte im Proberaum (`korriban`) steuert: LED-Röhren, Fackeln, Pflanzen, später Pixel-Vorhang, dazu geliehene WLED-Geräte. Es vereint in einer Oberfläche:

- **Eine einheitliche, native Steuerung:** Alle Effekte, ruhig oder audioreaktiv, rechnet das Programm selbst und streamt sie per DDP an die ESPs. WLED ist nur noch Empfänger. Es gibt kein Umschalten zwischen WLED und einer Audio-Software, keine Modi.
- **Audioreaktivität eingebaut:** eigene Engine statt LedFx, als Modulationsquelle für jeden Effekt
- **Effektgenerator:** eigene Effekte bauen, einfach, detailliert oder mit einer KI (künstliche Intelligenz) nach Wahl
- **Sets & Playlists:** komplette DJ-Sets mit vorbereiteten Abläufen abdecken
- **Vorbereitung zu Hause:** Set-Aufnahmen abspielen und Effekte in einer groben Raumansicht vorab einstellen
- **Bedienung:** per App im Browser (PC, Tablet, Handy) und per MIDI-Controller, **auch für andere Leute und absolute Anfänger** (einfacher Modus)

Leitgedanke: **gezielte Effekte statt Dauergeflacker.** Ruhige Grundstimmung, audioreaktive Momente nur bewusst (z. B. Drops bei Neurofunk, ca. 185 BPM).

---

## Architektur im Überblick

```
Audio-Eingang (live oder Datei) ──► Audio-Analyse ──► Modulationsquellen (+ Tempo)
                                                            │
Set/Playlist-Ablauf ──► Szenen ──► Effekt-Engine (Ebenen + Modulation) ◄── Effekte (JSON, Git)
                                                            │                    ▲
                                    Raum-Zuordnung (Pixel → Geräte)              │
                                                            │           KI nach Wahl
                         Helligkeitsgrenze + Farbkorrektur + Strombegrenzung  (Copy & Paste / API / MCP)
                                                            ▼
                                     DDP-Stream (UDP, Port 4048), dauerhaft
                                                            ▼
                                          ESPs mit WLED (nur Empfänger)

   Render-Schleife (eigener Thread/Prozess, fester Takt)
        ▲  Befehle
Backend (Python/Flask + WebSocket) ◄──► App im Browser: /live · /editor
                                   ◄──► MIDI-Controller
```

**Prinzip: eine Steuerung, ein Weg.** Das Programm sendet ununterbrochen Pixeldaten an alle Geräte, auch bei ruhigem Grundlicht oder „aus" (dann eben schwarz). Was auf den Lampen passiert, entscheidet ausschließlich das Programm. Übergänge zwischen Szenen sind echte Überblendungen statt harter Moduswechsel.

Die WLED-JSON-API wird nur noch im Hintergrund genutzt: einmalige Einrichtung der Geräte, Statusabfrage und das Hinterlegen eines Ausfall-Presets (siehe Baustein 1).

**Render-Schleife getrennt vom Web-Teil:** Die Effekte werden in einem eigenen Thread bzw. Prozess mit festem Takt berechnet. Das Backend nimmt nur Befehle entgegen und leitet sie weiter. Klicks im Editor oder viele verbundene Clients bringen das Licht dadurch nicht ins Ruckeln.

**Latenz-Ziel:** vom Ton bis zum Licht unter 50 ms. Messung ab Phase 3 (Audiopuffer, Bildrate, WLAN).

---

## Plattform & Betrieb

- **Läuft auf jedem PC:** Linux, Windows und macOS. Laptop, fest installierter Mini-PC im Raum oder Rechner zu Hause, keine Abhängigkeit von einem bestimmten Gerät
- **Als Dienst startbar** (Linux: systemd, Windows: Dienst bzw. Autostart): startet mit dem Rechner und aktiviert sofort die zuletzt aktive Szene
- **Steuerung per App:** Die Oberfläche ist eine PWA (Progressive Web App). Sie lässt sich auf iPad, iPhone oder Android auf den Homescreen legen, startet im Vollbild und fühlt sich wie eine App an, ohne App-Store und ohne separate Entwicklung
  - Optimiert für Touch: große Buttons, Fader, Hoch- und Querformat
  - Zugriff im lokalen Netz, optional mit PIN geschützt
  - Automatisches Wiederverbinden, wenn das Tablet kurz das WLAN verliert

---

## Bausteine

### 1. Geräteverwaltung & Ausgabe
- **Geräte-Erkennung:** ESPs werden im Netz automatisch gefunden (mDNS bzw. Subnetz-Scan als Fallback). Das funktioniert für eigene und fremde WLED-Geräte gleichermaßen.
  - **Eigene Geräte, optionales Namensschema** `adegan-<Ziffer><Nr>`: Die Ziffer verweist auf einen Gerätetyp, das Programm schlägt Typ, Form und Pixelanzahl vor. Standard-Typen: 1 = Röhre (Linie, 144 Pixel), 2 = Fackel, 3 = Vorhang-Modul (2D), 4 = Kristall/Deko. Weitere Typen (z. B. Pflanze) frei ergänzbar.
  - **Fremde/geliehene Geräte:** Name, Pixelanzahl, Matrix-Größe und die in WLED eingestellte Stromgrenze kommen aus dem Gerät. Typ optional.
- Geräte-Config (Datei): ID, Host/IP, Pixelanzahl, Typ, Gruppen, Position im Raum, Netzteil-Gruppe, Strom- und Helligkeitsgrenze
- DDP-Sender (Distributed Display Protocol: 10 Byte Header + RGB-Daten per UDP), Unicast an jedes Gerät
- Gleichmäßige Bildrate (z. B. 40–60 Bilder pro Sekunde), alle Geräte im selben Takt
- WLED-API-Client, nur im Hintergrund:
  - **Einrichtung:** Geräte automatisch passend konfigurieren (Realtime-Empfang an, Helligkeit auf Maximum, damit das Programm die Helligkeit allein bestimmt)
  - **Status:** Gerät erreichbar? Empfängt es den Stream? Anzeige in der Oberfläche
  - **Ausfall-Fallback:** Auf jedem ESP wird ein ruhiges Grundlicht-Preset hinterlegt. Fällt der Rechner aus oder stürzt das Programm ab, wechselt WLED nach kurzem Timeout selbstständig dorthin. Das ist kein Modus zum Umschalten, sondern ein Sicherheitsnetz, damit der Raum nicht plötzlich dunkel ist.

### 2. Strom- und Helligkeitsbegrenzung
Die Strombegrenzung von WLED (ABL, Automatic Brightness Limiter) greift im Streaming-Betrieb nicht zuverlässig. Deshalb begrenzt das Programm selbst, und zwar als letzter Schritt vor dem Senden.

- Stromschätzung pro Bild: Ruhestrom + Summe der RGB-Werte × ca. 20 mA pro Kanal bei voller Helligkeit (≈ 60 mA pro LED bei Weiß)
- **Grenze pro Gerät:** Standard 4 A pro Röhre. Begründung: Hohlbuchsen 5,5×2,1 sind meist nur für 3–5 A ausgelegt (Datenblatt prüfen)
- **Grenze pro Netzteil-Gruppe:** Geräte am selben Netzteil teilen sich das Budget (Standard: 80 % der Nennleistung)
- Bei Überschreitung wird die Helligkeit des Geräts bzw. der Gruppe proportional gesenkt, nicht abgeschnitten. Farben und Verläufe bleiben erhalten.
- Anzeige in der Oberfläche: geschätzter Strom pro Gerät und Netzteil, Warnung bei häufigem Begrenzen
- **Helligkeitsgrenze** pro Gerät bzw. Typ als gestalterische Obergrenze, unabhängig vom Strom. Die Röhren sollen ohnehin nicht voll leuchten, sonst wird es auf dem Floor zu hell.

**Faustregel für die Röhren (WS2812B, 144 LEDs, 1 m):**

| | Wert |
|---|---|
| Maximum bei vollem Weiß | ca. 8,6 A |
| Eine Grundfarbe voll (z. B. Rot) | ca. 2,9 A |
| Begrenzung pro Röhre (wegen Hohlbuchse) | 4 A |
| Mean Well LRS-50-5 (10 A, 80 % = 8 A) | **2 Röhren pro Netzteil** |
| Mean Well LRS-150-12 | 12 V, ohne Spannungswandler nicht für die 5-V-Röhren nutzbar |

### 3. Farbkorrektur
- **Globale Gammakorrektur:** Helligkeitsstufen wirken für das Auge gleichmäßig, dunkle Töne werden nicht matschig. Wichtig fürs Dungeon-Licht mit viel niedriger Helligkeit
- **Farbabgleich pro Gerät bzw. Gerätetyp:** Verstärkung pro Farbkanal, damit dasselbe „Rot" auf Röhren und Fairy Lights gleich aussieht
- Kalibrierung über eine einfache Testansicht: Farbe auf allen Geräten gleichzeitig, pro Gerät nachregeln

### 4. Audio-Engine

**Audioquellen (Auswahl in den Einstellungen):**

| Quelle | Bewertung |
|---|---|
| **USB-Soundkarte am Mischpult** | Empfohlen. Sauberer Line-Pegel, stabil, unabhängig vom Rechner |
| **Master-Ausgang per Aux in den Rechner** | Notlösung. Viele Laptops haben nur eine kombinierte Kopfhörer-/Headset-Buchse mit Mikrofon-Eingang: Mono, für Mikrofonpegel gebaut, ein Line-Signal übersteuert leicht. MacBooks haben gar keinen Line-Eingang. Wenn Aux, dann mit Pegelabschwächung |
| **Audiodatei** (WAV, FLAC, MP3) | Zum Vorbereiten zu Hause, siehe Baustein 5 |

- Eingangsgerät wählbar, Pegelanzeige, Eingangsverstärkung einstellbar
- Automatische Pegelanpassung (langsame Normalisierung), damit Effekte nicht davon abhängen, wie laut das Pult gerade fährt
- Für die Analyse reicht ein Kanal (Mono-Summe)

**Analyse:**
- Aufnahme über `sounddevice`
- FFT (Fast Fourier Transform) mit `numpy` → Pegel je Band: Bass, Mitten, Höhen
- Beat-Erkennung (`aubio`)
- **Drop-/Build-up-Erkennung:** Bassenergie springt nach einer Phase mit wenig Bass
- Glättung, Schwellwerte und Abklingzeiten einstellbar

**Tempo-Sync (optional pro Effekt):**
- Erkannte BPM (Beats per Minute) plus **Tap-Tempo-Taste** zum Korrigieren oder manuellen Setzen
- Geschwindigkeiten wahlweise frei (Hertz/Sekunden) oder **musikalisch**: 1/4, 1/2, 1 Takt, 2 Takte, 4 Takte …
- Wellen und Lauflichter laufen dadurch im Takt mit, ohne auf jeden einzelnen Kick zu reagieren
- Tempo-Anzeige in der Live-Ansicht, Tap-Tempo auch per MIDI-Pad

### 5. Vorbereitung zu Hause (Aufnahme & Wiedergabe)
Ziel: ein Set vorab zu Hause durchspielen und die Effekte einstellen, ohne PA und ohne aufgebaute Lampen.

- **Audiodatei importieren** (z. B. ein vorab geschickter Set-Mitschnitt) und abspielen. Die Analyse läuft exakt wie live, Drops und Beats werden genauso erkannt
- **Eigene Aufnahme** im Proberaum direkt aus dem Programm heraus (Audio-Eingang → Datei)
- **Grobe Raumansicht:** Die Vorschau zeigt die Geräte so, wie sie im Raum hängen. Draufsicht bzw. einfache 3D-Ansicht auf Basis der Positionen aus der Raum-Zuordnung: Röhren an der Decke, Fackeln an der Wand, Pflanzen als Zylinder. Grob, aber ausreichend, um Wirkung und Abläufe zu beurteilen
- Transport-Steuerung: Play, Pause, Spulen, Abschnitte als Schleife wiederholen (z. B. einen Drop zehnmal hintereinander zum Feintuning)
- Erkannte Ereignisse (Beats, Build-ups, Drops) als Markierungen auf einer Zeitleiste
- Alle Einstellungen (Schwellwerte, Effekte, Szenen, Sets) werden wie live gespeichert und sind im Proberaum sofort einsatzbereit
- **Ausgabe wahlweise:** nur Vorschau, oder zusätzlich an echte Geräte, falls zu Hause ein paar Röhren angeschlossen sind

### 6. Effekt-Engine
- Effekt = Stapel von **Ebenen**
- **Generatoren:** Farbverlauf, Lauflicht, Welle, Puls, Rauschen (Feuer/Nebel), Funkeln, Balken
- **Nachbauten beliebter WLED-Effekte** als eigene Generatoren (z. B. Feuer, Lauflicht-Varianten, Funkeln, Atmen), damit nichts fehlt, was WLED selbst konnte. Dafür sind sie im Programm voll parametrierbar, mischbar und audio-modulierbar.
- **Parameter** je Generator: Farbe/Palette, Tempo, Breite, Richtung, Weichheit, Position
- **Mischmodi:** addieren, multiplizieren, maskieren, überdecken
- **Modulation:** jeder Parameter koppelbar an Audio (Band, Beat, Drop), LFO (Low Frequency Oscillator, optional tempo-synchron), Zufall oder manuellen Fader, mit Hüllkurve (Anstieg/Abklingen)
- Effekte als JSON gespeichert
- **Dokumentiertes JSON-Schema** mit Beispielen: Grundlage für Validierung und für die KI-Anbindung

### 7. Raum-Zuordnung
- Jedes Gerät hat eine Position und Form: Linie (Röhre), Punkt/Gruppe (Fackel), 2D-Fläche (Vorhang), Zylinder (Pflanzentopf)
- Montage an Wand, Decke oder Boden mit Wandansicht (umgesetzt), Position und Drehung ergeben sich daraus
- **Ab Phase 2:** Positionen erfassen und für die grobe Raumansicht nutzen
- **Später:** Effekte werden im Raum gerechnet und auf die Geräte verteilt, z. B. läuft eine Welle einmal durch alle Röhren
- Von Anfang an im Datenmodell vorgesehen (umgesetzt in Phase 1)

### 8. Szenen & Makros
- **Szene** = Zuweisung von Effekten zu Geräten bzw. Gruppen
- **Überblendung** zwischen Szenen mit einstellbarer Dauer (von hartem Schnitt bis langsamem Übergang)
- **Makro** = ein Regler, der mehrere echte Parameter gleichzeitig steuert, je mit eigenem Bereich. Die Bedeutung ist pro Szene definierbar (z. B. „Intensität" in „Dungeon")

### 9. Bedienoberflächen: drei Stufen auf demselben Kern

**Anspruch:** Gute, intuitive Bedienung ist essenziell. Auch andere Leute sollen das Licht steuern können, im einfachen Modus auch absolute Anfänger ohne Erklärung.

| Stufe | Zweck | Inhalt |
|---|---|---|
| **Live** (`/live`) | Abspielen während Musik läuft, z. B. Tablet am Mischpult | Szenen-Buttons, Master-Helligkeit, Makros (Intensität, Tempo, Farbstimmung), Tap-Tempo, Blackout, Flash, Freeze, Gruppen an/aus, Set-Steuerung (weiter/zurück) |
| **Einfach bauen** (`/editor`, einfacher Modus) | Schnell Effekte aus Vorlagen bauen | Vorlage wählen, wenige Regler, Audio-Reaktion als Auswahl, max. 2–3 Vorlagen kombinieren, „Variieren"-Button, KI-Eingabefeld |
| **Advanced** (`/editor`, Advanced-Modus) | Volle Kontrolle | alle Ebenen, Parameter, Mischmodi, Modulation, Raum-Zuordnung, Geräte, Strom, Farbkorrektur, Szenen, Makros, Sets |

- **Einfach → Advanced:** Jeder einfache Effekt lässt sich im Advanced-Editor öffnen und erweitern
- **Advanced → Einfach:** Parameter als „im einfachen Modus sichtbar" markieren (Name + Bereich), dadurch wird der Effekt zur neuen Vorlage
- Vorschau im Browser (Canvas), also auch ohne Hardware nutzbar
- Mehrere Clients gleichzeitig, synchronisiert per WebSocket
- Einfacher Modus und Live-Ansicht ohne Fachbegriffe, mit sicheren Grenzen (nichts kaputt machbar, Rückgängig)

### 10. MIDI-Steuerung (Musical Instrument Digital Interface)
- USB-MIDI-Controller am Rechner, z. B. Pad-Controller mit Fadern (Typ Akai APC Mini, Novation Launchpad, Akai LPD8)
- **Pads** (Noten-Nachrichten): Szenen auslösen, Blackout, Flash, Freeze, Gruppen an/aus, Set weiter/zurück, Tap-Tempo
  - Verhalten je Pad wählbar: *Umschalten* (einmal drücken = an, nochmal = aus) oder *Momentan* (nur solange gedrückt, z. B. Flash)
  - Anschlagstärke optional als Intensität nutzbar (z. B. stärker drücken = hellerer Blitz)
- **Fader/Drehregler** (Control-Change-Nachrichten): Makros, Master-Helligkeit, Tempo
- **MIDI-Learn:** In der Oberfläche eine Funktion anklicken, dann Pad oder Regler bewegen, und die Zuordnung steht. Keine Kanal- oder Notennummern von Hand eintragen.
- **Rückmeldung auf dem Controller:** Bei Controllern mit beleuchteten Pads zeigen die Pad-LEDs den Zustand an (aktive Szene, Blackout an …)
- Zuordnungen als JSON gespeichert, mehrere Profile möglich (z. B. pro Controller)
- MIDI ist nur ein weiterer Eingang auf dieselben Aktionen wie die Live-Oberfläche. App und Pad funktionieren gleichzeitig und bleiben synchron. (Zentrale Aktionen mit Art und Wertebereich existieren seit Phase 1.)

### 11. KI-Anbindung (KI nach Wahl)
Funktioniert, weil Effekte als JSON mit festem, dokumentiertem Schema beschrieben sind. Die KI muss keinen Code schreiben, sondern nur eine Effektbeschreibung ausfüllen. Das Programm ist an keinen Anbieter gebunden.

**Was man damit macht:**
- Effekt in Worten beschreiben, z. B. *„dunkelrotes Glimmen wie Glut, bei jedem Drop ein weißer Blitz, der langsam von der Mitte nach außen ausläuft"*
- **Nachbessern per Text:** *„langsamer"*, *„mehr Orange"*, *„weniger Funkeln"*
- **Variationen:** „Gib mir 3 Varianten davon"
- Ganze Szenen oder Set-Abläufe vorschlagen lassen

**Drei Wege, beliebig kombinierbar:**

| Weg | Wie | Aufwand |
|---|---|---|
| **Copy & Paste** | Button „Prompt kopieren" erzeugt einen Text mit Schema, Beispielen, aktuellem Effekt und Wunsch. In einen beliebigen KI-Chat einfügen, das JSON zurück ins Programm einfügen | keiner, ab Phase 2 |
| **API, Anbieter wählbar** | In den Einstellungen Anbieter, Modell und API-Schlüssel eintragen. Unterstützt werden gängige Schnittstellen (Anthropic, OpenAI und alle dazu kompatiblen Anbieter, Google). Eingabefeld direkt im Editor | gering |
| **MCP-Server** (Model Context Protocol) | Das Programm bietet Werkzeuge wie „Effekt anlegen", „Effekt ändern", „Szene bauen", „Geräte auflisten" an. Eine KI-App, die MCP unterstützt, arbeitet damit direkt im Programm, und das Ergebnis erscheint sofort in der Vorschau | mittel, optional |

**Für alle Wege gilt:**
- **Validierung:** ungültige oder unsinnige Werte werden abgefangen bzw. korrigiert, bevor etwas an die Lampen geht
- **Vorschau zuerst:** Ergebnis landet in der Vorschau, erst nach Bestätigung live
- Ergebnis ist ein normaler Effekt: im einfachen oder Advanced-Editor weiter bearbeitbar
- KI wird nur beim **Erstellen** genutzt. Live läuft alles lokal ohne KI und ohne Internet

### 12. Sets & Playlists
Ziel: ein komplettes DJ-Set mit vorbereitetem Lichtablauf abdecken.

**Stufe 1 – Setlisten (Cue-Listen)**
- Ein Set = geordnete Liste von Einträgen, je Eintrag: Track (Titel/Notiz), Szene, optional Effekt-Zuordnungen für Abschnitte (Intro, Build-up, Drop, Breakdown)
- Weiterschalten per Pad, Tastatur oder App
- Pro Set eine **Grundstimmung** (Palette, Intensitätsbereich), damit ein Set einheitlich aussieht
- Sets als JSON speicherbar, duplizierbar, umsortierbar
- Zu Hause mit dem Set-Mitschnitt durchspielbar (Baustein 5)

**Stufe 2 – Automatik innerhalb eines Tracks**
- Die Live-Analyse erkennt Build-up, Drop und Breakdown und schaltet innerhalb des aktuellen Eintrags automatisch auf die passende Abschnitts-Szene
- Regeln je Set einstellbar, z. B. „Drop-Blitz nur bei jedem 2. Drop", „nach Drop 30 s hohe Intensität, dann zurück", Mindestabstand zwischen Wechseln
- Manuelles Eingreifen jederzeit möglich (Automatik pausieren, Szene erzwingen)

### 13. Versionierung mit Git
- Alle Daten (Effekte, Szenen, Sets, Geräte, MIDI-Profile, Einstellungen) liegen als JSON im Datenordner `lichtsteuerung/daten/` des proberaum-Repos
- Änderungen nachvollziehbar, alte Stände wiederherstellbar, Abgleich zwischen Rechner zu Hause und Rechner im Raum per `git pull`/`git push`
- Speichern schreibt sofort in die Dateien. Ein Commit (nur Datenordner) entsteht beim Beenden, danach wird hochgeladen (Entscheidung Jan, Dezember 2026). Beim Start wird Liegengebliebenes nachcommittet. Vorher gab es einen Commit pro Speichern, das scheiterte während hängender Merges bei jedem Speichern

---

## Bau-Reihenfolge

| Phase | Inhalt | Ergebnis |
|---|---|---|
| **1 – Pipeline** ✅ | Geräte-Erkennung (eigene und fremde Geräte), Geräte-Config inkl. Netzteil-Gruppen, Render-Schleife im eigenen Thread, DDP-Sender, Strom- und Helligkeitsbegrenzung, Testeffekt, Git-Datenordner, Setup-Seite, Simulator | Rechner steuert die Röhren direkt und sicher an |
| **2 – Effekt-Engine** ✅ | Ebenensystem, 3–4 Generatoren, Positionen erfassen, grobe Raumansicht, Gammakorrektur, JSON-Schema dokumentieren, „Prompt kopieren"-Button | Effekte bauen und so sehen, wie sie im Raum wirken. KI per Copy & Paste nutzbar |
| **3 – Audio** ✅ | Audio-Eingang (USB/Aux), Pegelanpassung, Datei-Import, Aufnahme, Wiedergabe mit Zeitleiste, Analyse, Modulation, Drop-Erkennung, Tempo-Sync (optional), Latenzmessung | **Erstes brauchbares Werkzeug, auch zu Hause vorbereitbar** |
| **4 – Szenen & Betrieb** ✅ | Szenen, Gruppen, Überblendungen, WLED-Nachbauten, automatische Geräte-Einrichtung, Ausfall-Fallback, Farbabgleich pro Gerät, Start als Dienst | Grundlicht und Effekte nativ aus einem Programm, stabil im Dauerbetrieb |
| **5 – Live & App** ✅ | `/live`-Oberfläche als PWA, Makros, Tap-Tempo, Blackout/Flash/Freeze, PIN-Schutz, neues Design | Bedienbar per Tablet/Handy, während Musik läuft |
| | **→ Version 1 fertig. Danach neu priorisieren.** | |
| **6 – MIDI** ✅ | MIDI-Eingang, MIDI-Learn, Pad-Verhalten, LED-Rückmeldung, Ausgang an andere Programme | Bedienung mit echten Pads und Fadern |
| **7 – Sets Stufe 1** ✅ (als Playlists, Dez. 2026) | Setlisten, Weiterschalten, Grundstimmung pro Set | Ganze Sets vorbereitet abfahren |
| **8 – Einfacher Editor + KI** | Vorlagen, vereinfachte Regler, Variieren, KI per API (Anbieter wählbar), Nachbessern per Text, optional MCP-Server | Schnelles Effektebauen, auch per KI |
| **9 – Sets Stufe 2** | Automatische Abschnittswechsel, Regeln je Set | Set läuft weitgehend von selbst |
| **10 – Raum-Effekte** | Effekte im Raum rechnen und über mehrere Geräte verteilen | Installation statt einzelner Lichter |

Das Design (gemeinsamer Kern, getrennte Render-Schleife, Trennung Live/Editor, Raum-Datenmodell, zentrale Aktionen für App und MIDI, JSON-Schema) steht ab Phase 1. Die Phasen bauen danach nur Funktionen aus.

### Später prüfen (nicht eingeplant)
- **Track-Synchronisation mit DJ-Software:** Das Programm erkennt, welcher Track läuft und an welcher Stelle, und springt automatisch zum passenden Set-Eintrag. Mögliche Wege je nach Ausrüstung: Pioneer-Player per Pro DJ Link (z. B. Open-Source-Bibliothek Beat Link), MIDI-Clock oder Ableton Link (nur Tempo und Takt), Software mit offener Schnittstelle (z. B. Mixxx). **Vorher klären:** rekordbox (Lighting-Modus) und SoundSwitch bieten schon phrasenbasierte Lichtshows. Ob die sich sinnvoll mit WLED bzw. diesem Programm kombinieren lassen?
- **Weitere Generatoren**
- **Produktiver Webserver** statt des eingebauten Flask-Servers, falls der Dauerbetrieb (Phase 4) Probleme macht

---

## Technik-Stack

- **Backend:** Python ≥ 3.11, Flask, WebSocket (`flask-sock`), Render-Schleife als eigener Thread (Bilder im festen Takt plus außer der Reihe bei Audio-Ereignissen)
- **Audio:** `sounddevice`, `soundfile` (Dateien), `numpy`, `scipy` (Bandfilter), `aubio`
- **MIDI:** `mido` + `python-rtmidi`
- **KI:** HTTP-Anbindung an wählbare Anbieter, optional MCP-Server (offizielles MCP-Python-SDK), JSON-Validierung mit `pydantic`
- **Ausgabe:** DDP per UDP (eigene Implementierung); WLED-JSON-API per `requests` (ohne Proxy) nur für Einrichtung, Status und Fallback; Geräte-Suche per mDNS (`zeroconf`) oder Subnetz-Scan
- **Frontend:** HTML/JS ohne Build-Schritt, später als PWA, Canvas für Vorschau und Raumansicht
- **Daten:** JSON-Dateien im proberaum-Repo

---

## Risiken & Hinweise

- **WLAN:** Echtzeit-Streaming an mehrere D1 Minis (ESP8266) braucht ein ordentliches Router-WLAN (eigener 2,4-GHz-Access-Point, feste IPs, WLAN-Schlafmodus auf den ESPs aus). Ist geplant und teilweise umgesetzt.
- **Rechner ist Pflicht:** Ohne laufendes Programm gibt es nur das Ausfall-Grundlicht. Das ist die bewusste Kehrseite der einheitlichen Steuerung. Ein fester Mini-PC im Raum mit Start als Dienst entschärft das. Der Datenverkehr ist unkritisch (eine Röhre mit 144 LEDs ≈ 430 Byte pro Bild).
- **Stromversorgung:** Die Strombegrenzung im Programm ersetzt keine passende Hardware. Querschnitte der Kabel und Belastbarkeit der Hohlbuchsen prüfen. Bei Ausfall des Programms greift das WLED-Fallback-Preset, das deshalb ebenfalls hell genug, aber stromsparend sein muss.
- **Fremdgeräte:** Bei geliehenen Geräten sind Netzteil und Verkabelung unbekannt. Das Programm übernimmt die in WLED eingestellte Stromgrenze, wenn eine gesetzt ist, sonst gilt der globale Standard. Im Zweifel beim Besitzer nachfragen.
- **Aux-Eingang:** Bei kombinierter Headset-Buchse Übersteuerung und Mono. USB-Soundkarte bevorzugen.
- **Tuning-Aufwand:** Gute audioreaktive Effekte und eine zuverlässige Drop-Erkennung sind mehr Feinabstimmung als Code. Die Wiedergabe von Mitschnitten (Baustein 5) macht das zu Hause möglich.
- **KI-Ergebnisse:** Nicht jeder generierte Effekt sieht gut aus. Die Stärke liegt im schnellen Ausprobieren und Nachbessern, nicht im perfekten ersten Wurf.
- **Umfang:** Version 1 = Phase 1–5. Alles danach wird nach Version 1 neu priorisiert.
- **Bezug zu LedFx:** wird nicht eingebunden. LedFx kann parallel zum Vergleich oder als Ideenquelle laufen.

---

## Offene Punkte

- [ ] **Praxistest an echter Hardware** (DDP-Empfang, Bildrate über WLAN, Einrichtung, Latenz mit Musik)
- [ ] Rechner im Raum: Laptop oder fester Mini-PC? (Dienst gibt es für Windows und Linux)
- [ ] Audioquelle: welche USB-Soundkarte? Vorschlag: MOTU M2 (ca. 235 €, sehr geringe Latenz, ohne Treiber unter Linux/macOS, ASIO unter Windows), Spar-Variante Behringer UMC202HD (ca. 60 €). Anschluss: Rec-Out des Pults per Cinch auf Klinke
- [ ] Hohlbuchsen: Belastbarkeit laut Datenblatt (bestimmt die Strombegrenzung pro Röhre; bis dahin 4 A, Röhren laufen ohnehin gedimmt)
- [x] ~~Namensschema: Typ für die Pflanzentöpfe~~ → Gerätetypen frei definierbar, Pflanzen bis auf Weiteres als Kristall/Deko oder eigener Typ (z. B. `pflanze`, Ziffer 5)
- [ ] Helligkeitsgrenze der Röhren im Raum ausprobieren (wie hell ist „nicht zu hell" für den Floor?)
- [ ] Raummaße von `korriban` eintragen (Einstellungen → Raum, Standard 6 × 4 × 2,6 m)
- [ ] Beat- und Drop-Erkennung mit echten Neurofunk-Mitschnitten feinjustieren (bisher nur synthetische Testsignale). Die Erkennung der Eins im Takt ist eine Näherung, per Tap korrigierbar
- [ ] Latenz mit Laptop per LAN-Kabel und WLAN-Schlafmodus aus erneut prüfen („Latenz messen“), danach Licht-Vorlauf nach Gefühl feinjustieren
- [ ] Falls live trotzdem sichtbar: PA-Signal durch den Rechner leiten und um den Licht-Vorlauf verzögern? (Dann sind auch Pegel und Drops synchron, kostet aber eine Soundkarte mit Ausgang und ca. 20–30 ms mehr Weg für den Ton)
- [ ] MIDI-Controller: schon vorhanden oder noch auszuwählen? (Pads mit LED-Rückmeldung sind empfehlenswert)
- [ ] KI-Anbindung: welche Anbieter sollen zuerst unterstützt werden? MCP gewünscht?
- [ ] Format der Set-Mitschnitte (WAV, FLAC, MP3?)
- [ ] DJ-Setup: welche Player/Software (rekordbox, Traktor, Serato, Mixxx, CDJs …)? Relevant für „Später prüfen"
- [ ] Arbeitstitel / Name des Tools (wird festgelegt, wenn das Ganze Form annimmt)
