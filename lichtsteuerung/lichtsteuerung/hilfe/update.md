---
titel: Updates und Daten
reihenfolge: 90
tabs: system
suche: Update, Update laden, Neustart, Neu starten, Pause, Version, Daten, Git, GitHub, Sichern, Beenden, Hochladen, Abgleich, Neuigkeiten, Einstellungen, System, Suche, Zahnrad, Autostart, PIN, Party, Party-Player, packen, Wunschliste, Claude Desktop
---

# Kurz

## Das Wichtigste
Alle Einstellungen landen sofort in Dateien im Ordner `daten`. Beim Beenden sichert das Programm sie per Git und lädt sie zu GitHub hoch, so haben Zuhause und Proberaum denselben Stand.

## So geht's
1. **Update**: Pfeil nach unten oben rechts, dann **Update laden**. Die neue Version kommt im Hintergrund, das Licht läuft weiter. Danach **Jetzt neu starten**: Das Programm sichert und startet neu, die Lampen sind nur ein paar Sekunden ohne Bild.
2. **Beenden** mit dem Ein/Aus-Knopf: sichert, lädt zu GitHub hoch und zeigt, ob alles geklappt hat.
3. Den Stand vom anderen Rechner holt ebenfalls **Update**. Bei Konflikten gewinnen die Daten des Rechners, auf dem du gerade bist.
4. **Megafon** zeigt, was sich mit den Updates geändert hat. Nach einem Update geht es einmal von selbst auf.
5. Der Tab **System** sammelt, was das ganze Programm betrifft: Raum, Strobo-Knopf, Anzeige, Daten & GitHub, PIN und Version. Die Suche oben darin findet jede Einstellung im Programm und springt hin.

## Gut zu wissen
- VORHER: Vor jedem Update liegt eine Kopie der Daten unter `%LOCALAPPDATA%\Lichtsteuerung\daten-vor-update` (Windows) bzw. `~/.local/share/lichtsteuerung/daten-vor-update` (Linux, macOS).
- ABSTURZ: Wird das Fenster einfach geschlossen, holt das Programm die Sicherung beim nächsten Start nach.
- NEU STARTEN: Kreispfeil neben dem Ein/Aus-Knopf. Sichert (ohne Hochladen) und startet frisch, im selben Fenster bzw. per Autostart.
- NUR HIER: Soundkarte, Verstärkung, Licht-Vorlauf und Port stehen in `local-settings.json` (mit Sicherungskopie) und bleiben pro Rechner. Ist die Datei kaputt, startet das Programm trotzdem.
- VERSION: Steht oben neben dem Namen. Zweite Zahl = neue Funktionen, dritte = Fehlerbehebungen.

# Ausführlich

## Wo die Daten liegen
Standard ist der Ordner `lichtsteuerung/daten` im Repo: Geräte, Netzteile, Einstellungen, Effekte, Ordner, Playlists, Band-Profile, MIDI-Zuordnungen und die Wunschliste. Alles sind lesbare Dateien und von Hand bearbeitbar. Ungültige Werte meldet das Programm mit Datei und Feld.

Nicht in Git sind `local-settings.json` (Soundkarte und alles, was nur zu diesem Rechner gehört), `runtime.json` (letzter Zustand), `secret.json` (PIN), Aufnahmen und Logs.

Von `local-settings.json` liegt immer eine zweite Kopie daneben (`local-settings.backup.json`). Ist die Datei beim Start kaputt, benennt das Programm sie in `local-settings.kaputt-<Datum-Uhrzeit>.json` um, nimmt die Kopie und startet. Taugt auch die Kopie nicht, startet es mit Standardwerten: Dann im Tab Audio Soundkarte, ASIO, Verstärkung und MIDI neu wählen. Ein Hinweis oben im Editor sagt, was passiert ist.

## Sichern und Hochladen
Änderungen werden sofort in die Dateien geschrieben. Ein Git-Commit entsteht erst beim Beenden, einer für die ganze Sitzung und nur für den Datenordner. Danach lädt das Programm zu GitHub hoch. Beides lässt sich im Tab **System** unter **Daten & GitHub** abschalten. Steckt Git in einem unfertigen Zustand, zeigt der Editor oben einen Hinweis mit den Befehlen zum Aufräumen.

## Update
Der Knopf **Update** fragt GitHub nach einer neuen Version. Aktualisiert wird in zwei Schritten, damit das Licht nur kurz aus ist:

1. **Update laden** holt den neuen Stand, während das Programm weiterläuft. Kommen neue Pakete dazu, installiert es sie gleich mit. Du kannst das Fenster schließen, es lädt trotzdem fertig.
2. **Jetzt neu starten** sichert die Daten, committet sie, setzt den geladenen Stand ein und startet das Programm neu. Die Lampen fallen dabei für etwa 5 bis 10 Sekunden auf ihr Grundlicht, am besten also zwischen zwei Songs. Die Seite lädt sich danach selbst.

Muss ein schon installiertes Paket erneuert werden, geht das erst, wenn das Programm aus ist. Dann sagt der Dialog vorher, dass die Pause diesmal länger dauert. Bei einem Konflikt gewinnt der Rechner, auf dem du das Update startest.

Unter Windows zeigt ein eigenes Fenster den Fortschritt, und per Doppelklick auf `update-windows.bat` geht das Update weiter in einem Rutsch. Unter Linux und macOS läuft alles im selben Terminal bzw. im Autostart-Dienst. Klappt dort etwas nicht, startet die alte Version wieder, und der Grund steht samt Protokoll im Update-Dialog. Hat das System inzwischen ein neueres Python bekommen (Arch, CachyOS), richtet das Update die Python-Umgebung gleich neu ein, die Pause dauert dann ein paar Minuten.

## Mit Windows starten
Das Setup bietet einen Haken für den Autostart. Von Hand geht es mit `python -m lichtsteuerung service install`. Beim Start kommt der letzte Zustand zurück: laufende Effekte und Master.

## Für die Party packen
Der **Party-Player** ist ein eigenes, kleines Programm nur für den Abend: Er spielt fertige Effekte ab und sonst nichts, braucht keine Installation und läuft auch auf schwachen Laptops mit Windows oder Linux. Im Tab **System** unter **Party-Player** schreibt **Für Party packen** alles, was er braucht, in eine Datei: Effekte, Presets, Geräte, Stromgrenzen. Vorher wird jeder Effekt einmal durchgerechnet. Was nicht rechnet, steht darunter in einer Liste und kommt nicht mit.

Die Datei legst du neben den Player und startest ihn. Er ändert sie nie. Hast du danach noch etwas an Effekten oder Geräten geändert, packst du neu. Der Player ist noch im Test: Musik, Playlists und Bedienung per Handy oder Controller fehlen, das Programm liegt deshalb noch nicht bei den Downloads.

Player und Lichtsteuerung nie gleichzeitig laufen lassen, sonst flackern die Lampen zwischen beiden Bildern.

## Zugang
Im Tab **System** setzt du unter **Zugang** eine PIN für den Editor. Die Live-Ansicht bleibt frei, am Rechner selbst geht es immer ohne PIN. Das schützt vor neugierigen Gästen, ist aber keine echte Sicherheit, weil die Verbindung im WLAN unverschlüsselt ist.

## Wo die Einstellungen stehen
Was das ganze Programm betrifft, steht im Tab **System**, alles andere dort, wo es wirkt. Wer nicht weiß, wo etwas steht, tippt es oben im Tab System in die Suche (z. B. „Gamma“, „PIN“, „Soundkarte“). Ein Treffer öffnet den richtigen Tab und lässt die Stelle kurz aufleuchten.

- **System**: Raummaße und Wandnamen, welcher Effekt beim Strobo-Knopf läuft, Bildrate der Vorschau, Daten & GitHub, Party-Player, PIN, Version, Update, Neuigkeiten, Handy.
- **Geräte → Für alle Geräte**: Gerätetypen, Namensschema, Bildrate und Gamma der Ausgabe (Typen & Ausgabe), Strom-Grundwerte (Strom & Netzteile), Ausfall-Grundlicht und WLED-Soll-Werte (WLED-Einrichtung).
- **Audio → Eingang** und **MIDI**: was nur zu diesem Rechner gehört (Soundkarte, Verstärkung, Licht-Vorlauf, MIDI-Anschlüsse).

## KI über Claude Desktop
Mit `claude-desktop-einrichten.bat` kann Claude Desktop (normales Pro-Abo, kein API-Schlüssel) Effekte und Playlists lesen und anlegen. Löschen, live schalten oder Geräte ändern kann Claude nicht. Details stehen im README.
