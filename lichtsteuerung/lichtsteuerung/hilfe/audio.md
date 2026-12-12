---
titel: Audio
reihenfolge: 60
tabs: audio
suche: Audio, Quelle, Soundkarte, Mithören, Loopback, Tempo, BPM, Tap, Pegel, dBFS, Einmessen, Frequenzbänder, Band-Profil, Soundprofil, Kick, Snare, Treffer, Breakdown, Build-up, Drop, Aufnahme, Datei, Zeitleiste
---

# Kurz

## Das Wichtigste
Aus der Musik erkennt das Programm Tempo, Pegel pro Frequenzband und die Abschnitte Breakdown, Build-up und Drop; die Live-Leiste oben zeigt jederzeit, ob es richtig hört.

## So geht's
1. **Quelle** wählen: Live-Eingang (Soundkarte am Pult oder „Mithören“ des eigenen Rechners) oder eine Datei.
2. Passendes **Band-Profil** laden (Neurofunk/DnB, Dubstep, Hip-Hop, Rock, 80s/90s Disco). Es setzt Bänder, Tempo-Bereich und Abschnitts-Erkennung.
3. In der Live-Leiste prüfen: BPM steht nach 4–6 Sekunden, die Lämpchen **K** und **S** gehen mit Kick und Snare.
4. **Pegel**: **Automatisch** für unbekannte Quellen wie Gast-DJs. **Fest (dBFS)** für verlässlichen Pegel, am besten per **Pegel einmessen** mit einem Song.
5. Zum Vorbereiten einen Mitschnitt öffnen: Die Zeitleiste zeigt Breakdowns (blau), Build-ups (gelb) und Drops (rot). „Nächster Drop“ springt 4 Takte davor.

## Gut zu wissen
- TEMPO FALSCH: Gezählt wird nur zwischen „BPM min/max“. Liegt die Musik knapp daneben, erscheint unter BPM ein gelber Knopf, der den Bereich erweitert. Notfalls Tap (Taste **T**).
- SCHWELLEN: Im Modus Fest lassen sich Schwellen und Bereiche direkt an den Pegelbalken ziehen, gespeichert wird beim Loslassen.
- BÄNDER: Bis zu 8, Überlappung erlaubt. Jedes wird in Effekten zur Quelle „Pegel <Name>“.
- DNB: Feineinstellung → „Abschnitte“ = „DnB: …“: immer Drop, Breakdown, ruhige Phase oder Build-up, kein „Normal“. Das Profil Neurofunk/DnB stellt das ein. „Beat-Raster: DnB Two-Step“ legt den 3. Schlag auf „3 und“.
- DIAGNOSE: 60 s aufnehmen und per Download-Knopf als ZIP holen, es enthält ein Tempo-Protokoll.

# Ausführlich

## Live-Leiste
Oben im Tab steht fest eine Leiste, die beim Scrollen sichtbar bleibt: BPM mit Beat-Anzeige, Tempo-Modus, der aktuelle Abschnitt mit Drop-Zähler, ein Balken pro Band und der Eingangspegel mit Übersteuerungs-Warnung. So siehst du beim Einstellen weiter unten immer, ob die Analyse die Musik richtig hört.

## Tempo
Das Tempo erkennt das Programm aus den Einsätzen von Kick, Snare und Hi-Hats der letzten 8 Sekunden. Bei „Tempo“ steht die Sicherheit, Musik mit Beat liegt meist bei 0,6–1,8. **Tap** (Taste **T**, geht überall) setzt das Tempo von Hand, der erste Tap legt die Eins fest.

## Pegel: automatisch oder fest
**Automatisch** misst jedes Band an seinem eigenen Spitzenwert, der langsam absinkt. Das passt zu unbekannten Quellen, nach langen ruhigen Stellen wirkt normale Lautstärke aber schnell wieder wie „voll“.

**Fest (dBFS)** nutzt feste Werte. Die Balken zeigen den Eingangspegel jedes Bands, grau hinterlegt ist der Bereich, der 0–100 % ergibt. Dazu kommen Schwellen für **ruhige Stelle**, **Build-up** und **Drop**. **Pegel einmessen** rechnet diese Werte aus einem Song aus (2–5 Minuten mit ruhiger Stelle und Drop) und zeigt vorher und nachher. Ändert sich der Pegel am Pult, müssen die Werte neu gesetzt werden.

## Beat-Raster
Unter Feineinstellung → „Beat-Raster“: **Gerade 4/4** schlägt auf 1, 2, 3, 4. **DnB Two-Step** schlägt auf 1, 2, „3 und“, 4: der dritte Schlag kommt einen halben Beat später, wie die zweite Kick im DnB. Das gilt für alle Beat-Auslöser, also Effekte mit „jeder Beat“ und die Beat-Note bei MIDI. Takt-Eins und Tempo ändern sich nicht.

## Abschnitte: Klassisch oder DnB
Unter Feineinstellung wählst du bei „Abschnitte“ das Modell. **Klassisch** kennt Normal, Breakdown, Build-up und Drop; nach der Drop-Phase geht es zurück auf Normal. **DnB** kennt kein Normal, es läuft immer einer von vier Abschnitten:
- **Drop:** Der Bass (Sub) ist da.
- **Breakdown:** Der Bass fehlt so lange wie „Ruhige Stelle mindestens“ (z. B. 1 Beat), die Drums laufen weiter.
- **Ruhige Phase:** Im Breakdown kommt so lange wie „Ruhige Phase nach“ (Standard 1 Takt) keine Kick und keine Snare mehr. Zurück zum Breakdown erst, wenn wieder mindestens zwei Schläge kommen, ein einzelner Fill reicht nicht.
- **Build-up:** Aus Breakdown oder ruhiger Phase heraus werden die Build-up-Bänder lauter, und pro Takt kommt mindestens eine Kick. Fehlt die Kick einen Takt lang, geht es zurück auf Breakdown bzw. ruhige Phase. Im Modus Fest müssen sie über der Build-up-Schwelle liegen und seit Beginn des Breakdowns gestiegen sein.
Kommt der Bass über die Drop-Schwelle zurück, ist wieder Drop. Für die ruhige Phase gibt es in Playlists eine eigene Regel und bei MIDI die Note 49.

## Frequenzbänder und Rollen
Ab Werk gibt es Bass, Mitten und Höhen. Ein Band hat einen Bereich in Hz. Der Haken **Bass** heißt: zählt für ruhige Stelle, Drop und Taktanfang, **Build-up** zählt für den Build-up. **Synth, Vocal, Hi-Hats** sind Rollen: Effekte, die an einer Rolle hängen, laufen weiter, wenn du die Bänder umbaust. Im Live-Spektrum ziehst du Bandgrenzen direkt. Bänder trennen nur nach Frequenz, ein Vocal-Band hört auch Synths in seinem Bereich.

## Band-Profile
Ein Profil enthält Bänder, Rollen, Abschnitts-Erkennung, Beat-Filter, Tempo-Bereich und Glättung, aber nichts, was am Rechner hängt. **Laden**, **Speichern als …**, **Export** und **Import** stehen oben in der Karte „Frequenzbänder“. Eigene Profile wandern über Git mit.

## Treffer: Kick, Snare, Einsätze
Die Karte „Treffer“ erkennt jede Kick und Snare und merkt, wenn Hi-Hats oder Vocal nach mindestens 2 Sekunden Pause wieder einsetzen. Effekte nutzen das als Quellen „Kick (Impuls)“ usw. In **Profi** stellst du die Empfindlichkeit ein. Ein Treffer kommt erst, wenn der Schlag da ist, etwa 10–20 ms später als „Beat (Impuls)“.

## Dateien und Aufnahme
Mitschnitte hochladen und öffnen: Die Lichter reagieren genau wie live, auf echten Geräten oder nur in der Raumansicht (Schalter „Ausgabe“ oben). Tippen auf die Zeitleiste springt, Shift + Ziehen setzt eine Schleife. Die Aufnahme speichert den Live-Eingang als Datei.
