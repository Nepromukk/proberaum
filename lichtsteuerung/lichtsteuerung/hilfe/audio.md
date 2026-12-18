---
titel: Audio
reihenfolge: 60
tabs: audio
suche: Audio, Quelle, Eingang, Soundkarte, Ausstecken, Umstecken, Neu einlesen, Mithören, Loopback, Tempo, BPM, Tap, Pegel, dBFS, Einmessen, Bänder, Frequenzbänder, Band-Profil, Soundprofil, Profil, Kick, Snare, Treffer, Abschnitte, Breakdown, Build-up, Drop, Ruhige Phase, Aufnahme, Datei, Zeitleiste, Fader
---

# Kurz

## Das Wichtigste
Der Tab folgt dem Weg des Signals: Die Leiste oben zeigt live Eingang, Bänder, Treffer, Tempo und Abschnitt, und ein Tipp auf einen Schritt öffnet darunter seine Einstellungen.

## So geht's
1. Oben ein **Profil** wählen (Neurofunk/DnB, Dubstep, Hip-Hop, Rock, 80s/90s Disco) und **Laden**. Es setzt Bänder, Tempo-Bereich und Abschnitte.
2. Reiter **Eingang**: Quelle wählen, Live-Eingang (Soundkarte am Pult oder „Mithören“ des eigenen Rechners) oder eine Datei.
3. In der Leiste prüfen: BPM steht nach 4–6 Sekunden, **K** und **S** blinken mit Kick und Snare, der Abschnitt wechselt mit der Musik.
4. Reiter **Bänder**: **Automatisch** für unbekannte Quellen wie Gast-DJs, **Fest (dBFS)** für verlässlichen Pegel, am besten per **Einmessen …** mit einem Song.
5. Passt etwas nicht, den Schritt in der Leiste antippen und dort nachstellen. Felder speichern beim Verlassen, die Bänder mit **Speichern**.

## Gut zu wissen
- GEÄNDERT: Weicht der Stand vom gewählten Profil ab, steht daneben „geändert“. „Laden“ stellt das Profil wieder her, „Speichern als …“ sichert den Stand.
- TEMPO FALSCH: Gezählt wird nur zwischen BPM min und max. Liegt die Musik knapp daneben, zeigt die Leiste „Bereich?“ und der Reiter Tempo einen Knopf zum Erweitern. Notfalls Tap (Taste **T**).
- ZIEHEN: Schwellen und Pegelbereiche lassen sich direkt an den Balken ziehen, Bandgrenzen im Spektrum. Gespeichert wird beim Loslassen.
- DNB: Reiter Abschnitte, Modell **DnB**: immer Drop, Breakdown, ruhige Phase oder Build-up, kein „Normal“. Reiter Tempo, **DnB Two-Step** legt den 3. Schlag auf „3 und“.
- DIAGNOSE: Reiter Dateien, 60 s aufnehmen und per Download-Knopf als ZIP holen, es enthält ein Tempo-Protokoll.

# Ausführlich

## Aufbau: Leiste = Reiter
Oben steht das **Profil**. Darunter bleibt die Leiste beim Scrollen sichtbar. Sie zeigt den Signalweg der Analyse von links nach rechts: **Eingang** (Pegel, Quelle, Übersteuerung), **Bänder** (ein Balken je Band und Gesamt), **Treffer** (K, S, H, V), **Tempo** (BPM, Beat, Sicherheit), **Abschnitt** (mit Drop-Zähler) und **Dateien**. Jeder Schritt ist zugleich ein Reiter: Antippen öffnet darunter, was zu ihm gehört, links was ankommt, rechts was man einstellt. Mit der Tastatur wechseln die Pfeiltasten den Reiter. Auf dem Handy lässt sich die Leiste seitlich wischen.

## Profil
Ein Profil enthält Bänder, Rollen, Abschnitts-Erkennung, Beat-Filter, Tempo-Bereich und Glättung, aber nichts, was am Rechner hängt. **Laden**, **Speichern als …**, **Export** und **Import** stehen in der Profil-Leiste ganz oben. Weicht der Stand vom gewählten Profil ab, erscheint „geändert“. Passt der Stand zu keinem Profil, steht dort „kein Profil gewählt“. Eigene Profile wandern über Git mit.

## Eingang
**Quelle**: Aus, Live-Eingang oder Datei (öffnet den Reiter Dateien). Eingang, Verstärkung, Ausgabe, Licht-Vorlauf, Exklusiv-Modus und ASIO tragen das Schild „dieser Rechner“: Sie gelten nur hier und wandern nicht über GitHub mit. Links stehen der Eingangspegel groß, die Quelle und die gemessene Verzögerung vom Ton bis zum fertigen Bild.

**Soundkarte aus- oder umstecken**: Kommt vom Eingang nichts mehr an, schaltet das Programm ihn ab (Pegel 0, die Taktuhr läuft weiter) und sucht ihn alle paar Sekunden. Ist er wieder da, geht es von selbst weiter. Ebenso die Ausgabe einer Datei: Sie läuft stumm im Takt weiter, bis die Karte wieder steckt. Der Knopf **↻** neben Eingang und Ausgabe liest die Geräte sofort neu ein, z. B. für eine frisch angesteckte Karte. Ein laufender Eingang wird dafür kurz neu geöffnet. Hilft das nicht, startet der Knopf **Neu starten** oben rechts das ganze Programm neu.

**Eingang lässt sich nicht öffnen**: Die Meldung nennt das Gerät und, wenn es eine gibt, die Antwort von Windows oder vom ASIO-Treiber, oft mit dem nächsten Schritt. Beispiele: Mikrofon-Zugriff für Desktop-Apps in den Windows-Einstellungen gesperrt, die Karte ist von einem anderen Programm exklusiv belegt, der ASIO-Treiber ist schon in einer DAW offen. Zeigt Windows unter System › Sound › Eingabe beim Reinsprechen Pegel, liegt es nicht an der Karte.

## Bänder und Pegel
**Automatisch** misst jedes Band an seinem eigenen Spitzenwert, der langsam absinkt. **Fest (dBFS)** nutzt feste Werte: Jede Band-Zeile zeigt dann ihren Pegel mit grau hinterlegtem Bereich, der 0–100 % ergibt, die Ränder lassen sich ziehen. **Einmessen …** rechnet die festen Werte und die Schwellen der Abschnitte aus einem Song aus (2–5 Minuten mit ruhiger Stelle und Drop).

Ein Band hat einen Bereich in Hz, im Spektrum ziehst du die Grenzen direkt. Die Haken je Band: **Bass** zählt für Breakdown, Drop und Taktanfang, **Build-up** für den Build-up. **Synth, Vocal, Hi-Hats** sind Rollen, Effekte an einer Rolle laufen weiter, wenn du die Bänder umbaust. Bänder trennen nur nach Frequenz, ein Vocal-Band hört auch Synths in seinem Bereich. Änderungen an den Bändern gelten erst mit **Speichern**.

## Treffer: Kick, Snare, Einsätze
Erkennt jede Kick und Snare und merkt, wenn Hi-Hats oder Vocal nach mindestens 2 Sekunden Pause wieder einsetzen. Effekte nutzen das als Quellen „Kick (Impuls)“ usw. Rechts stehen die Empfindlichkeit und die Treffer der letzten 4 Sekunden. Ein Treffer kommt erst, wenn der Schlag da ist, etwa 10–20 ms später als „Beat (Impuls)“.

## Tempo und Beat-Raster
Das Tempo erkennt das Programm aus den Einsätzen der letzten 8 Sekunden. Die **Sicherheit** liegt bei Musik mit Beat meist bei 0,6–1,8. Der gelbe Strich ist die Mindest-Sicherheit, darunter zählt eine Schätzung nicht, und er lässt sich ziehen. **Tap** (Taste **T**, geht überall) setzt das Tempo von Hand, der erste Tap legt die Eins fest. Der **Bereich** zeigt BPM min und max und das aktuelle Tempo.

**Beat-Raster**: **Gerade 4/4** schlägt auf 1, 2, 3, 4. **DnB Two-Step** schlägt auf 1, 2, „3 und“, 4. Das gilt für alle Beat-Auslöser, also Effekte mit „jeder Beat“ und die Beat-Note bei MIDI.

## Abschnitte: Klassisch oder DnB
Oben wählst du das Modell, darunter steht der Ablauf, der aktuelle Abschnitt leuchtet. **Klassisch** kennt Normal, Breakdown, Build-up und Drop; nach der Drop-Phase geht es zurück auf Normal. **DnB** kennt kein Normal:
- **Drop:** Der Bass ist da. Hat immer Vorrang.
- **Breakdown:** Der Bass fehlt mindestens so lange wie eingestellt (z. B. 1 Beat), die Drums laufen weiter.
- **Ruhige Phase:** Im Breakdown kommt so lange keine Kick und keine Snare mehr (Standard 1 Takt). Zurück erst, wenn wieder mindestens zwei Schläge kommen.
- **Build-up:** Aus Breakdown oder ruhiger Phase heraus werden die Build-up-Bänder lauter, und pro Takt kommt mindestens eine Kick.

Links laufen die Messwerte mit ihren Schwellen als Striche: blau Breakdown, gelb Build-up, rot Drop. Im Modus Fest in dBFS, im Modus Automatisch als Anteil vom üblichen Bass-Pegel. Die Striche lassen sich ziehen. Jede Karte rechts zeigt nur die Felder, die im aktuellen Pegel-Modus und Modell wirken.

## Dateien, Aufnahme und Fader
Mitschnitte hochladen und öffnen: Die Lichter reagieren genau wie live, auf echten Geräten oder nur in der Raumansicht (Schalter „Ausgabe“ oben). Tippen auf die Zeitleiste springt, „Schleife ziehen“ oder Shift + Ziehen setzt eine Schleife. Die Aufnahme speichert den Live-Eingang als Datei. Die **Fader 1–4** sind freie Quellen für Effekte, auch in der Live-Ansicht und per MIDI.
