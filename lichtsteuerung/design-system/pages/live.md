# Live-Ansicht (`/live`): Abweichungen vom Master

Für den DJ am Pult: dunkler Raum, Handy oder Tablet, oft nur ein kurzer Blick, Daumenbedienung.
Erzeugt mit `search.py … --page live --density 4`, dann angepasst. Alles andere wie in `MASTER.md`.

## Farben

- Hintergrund reines Schwarz `#000000` (OLED leuchtet dann nicht, blendet im dunklen Raum nicht).
- Text etwas dunkler: `#cdd2d9` (13,8:1), gedämpft `#8e95a0` (7,0:1). Weniger Weiß = weniger Blendung. Flächen neutral grau wie im Master (`#0b0c0e`, `#121418`, `#1a1d22`).
- Flash weiß hinterlegt nur solange gedrückt, Strobo in der Farbe des Strobo-Knopfs (`--strobe` = Akzent).

## Abstände und Größen (Dichte 4)

- Halten-Knöpfe (Flash, Strobo) und Blackout mindestens 64 px hoch, Daumenreichweite: unten.
- Master-Regler mindestens 48 px hoch (großer Griff).
- Die Leiste unten ist fest und hält Abstand zur Home-Leiste (`env(safe-area-inset-bottom)`).

## Verhalten

- Halten-Knöpfe: wirken nur solange der Finger drauf ist. Mehrere Finger gleichzeitig gehen.
  Der Browser wiederholt „an“ alle 0,4 s, der Server schaltet nach 1,2 s ohne Nachricht selbst ab (WLAN weg).
- Kein Hover nötig, keine Gesten ohne Knopf. Tastatur: `F` Flash, `S` Strobo (halten), `B` Blackout, `T` Tap.
- Zustände doppelt anzeigen: Blackout an = rote Füllung plus Text „Blackout an“, laufender Effekt = grüner Rand plus grüne LED.
- Beat-Anzeige: 4 Felder, die Eins weiß. Unter reduzierter Bewegung kein Glühen, nur Wechsel.
- Keine Live-Regionen für Zahlen (BPM ändert sich ständig).

## Aufbau seit v0.28: Reiter, Statuszeile, Not-Leiste

- **Reiter unten** (`.live-tabs`, 52–54 px hoch, Symbol + Wort): Effekte, Playlist (nur mit Playlists), Pads, Mehr. In der Mitte steht nur der gewählte Bereich, die Sektionen tragen `data-tab`. Gemerkt pro Gerät (`licht.liveTab`).
- **Statuszeile oben:** BPM + Beat, Abschnitts-Plakette (Drop Akzent, Build-up Bernstein, Breakdown Violett, ruhig Blaugrau, Stille grau), Knopf **Raumlicht** mittig (leuchtet warm Bernstein #e88a48, solange es läuft, Taste R), Playlist-Teil gekürzt mit Auslassung (höchstens 30 % Breite), Verbindungs-LED (grün/rot). Am Handy fallen Marke, Vollbild, Hilfe und Editor oben weg, sie stehen unter „Mehr“.
- **Not-Leiste** bleibt fest über den Reitern. Fünf Knöpfe: Blackout, Einfrieren, Flash, Strobo, Stopp (Taste X). Handy hochkant: eine Zeile, Master links, fünf 42-px-Knöpfe rechts. Tablet quer: Stopp über volle Breite unter den vier großen Knöpfen. Pad-Ansicht: Stopp als sechstes Funktions-Pad. Handy quer (Höhe unter 520 px): 84 px breite Spalte rechts, Master senkrecht, Knöpfe nur als Symbol. Tablet quer: Seitenspalte wie bisher.
- **Vibrieren:** 12 ms bei jedem Tipp auf Knopf, Pad oder Chip, nur bei Touch, abschaltbar (`licht.vibrate`).

## Pad-Ansicht (`/live#pad`)

Reiter „Pads“ unten. Sieht aus wie ein MIDI-Controller (Vorbild Akai APC Mini):

- **Pad:** Gummi-Optik (dunkler Verlauf, innerer Schatten, Kante oben), Ecken ca. 12 %. Gedimmter LED-Ring in der Farbe der Funktion, Effekte grün (`--c`).
- **Leuchtet** (laufender Effekt, Blackout/Freeze an, Flash/Strobo gedrückt): voll gefüllt in `--c` mit Glühen, Textfarbe `--on` mit gutem Kontrast.
- **Anschlag:** sofort kurz heller (`filter: brightness`), ohne Größe oder Lage zu ändern. Pads lösen beim Drücken aus (`pointerdown`), Tastatur über Enter/Leertaste.
- **Leere Pads** ohne LED-Ring, füllen die Effektreihen auf (mindestens zwei Reihen), aus dem Bedienbaum ausgeblendet.
- **Raster:** Handy hochkant 3 Spalten (Pads bis 190 px, Funktionsreihe auf zwei Reihen), Handy quer 6, sonst 8. Pads werden per JavaScript so groß, dass alles ohne Scrollen passt (56–150 px, auf dem Handy bis 1,35-mal so hoch wie breit). Passt die Bibliothek nicht (`.pad-view.scrolls`): Pads nach der Breite, Gruppen oben, Funktionsreihe klebt unten, Effekt-Pads lösen per Finger erst beim Loslassen aus, damit Wischen nichts schaltet.
- **Funktionsreihe** mit Abstand unter den Effekten: Blackout (rot), Freeze (Info-Cyan), Flash (weiß), Strobo (Akzent), Tap (Akzent hell, blinkt im Takt, die Eins weiß). Freeze statt „Einfrieren“, damit es aufs Pad passt.
- **Umschalter „Alle Effekte | ♫ Musik“** über dem oberen Raster (wie Bänke am Controller, merkt sich jedes Gerät). „Alle Effekte“ = ganze Bibliothek in Ordner-Reihenfolge, LED grün (`--ok`) = läuft gerade auf mindestens einem Gerät. „♫ Musik“ = nur Effekte, die auf Musik oder Takt reagieren. In der Live-Ansicht filtert „Alle | Musik | Ohne“ neben der Suche die Effekte-Karte (gemerkt pro Gerät).
- Master bleibt als Regler unten, auch auf breiten Bildschirmen (keine Seitenspalte).
- **Gruppen** (wenn es welche gibt) zwischen Effekten und Funktionen, je eine Reihe mit kleiner Überschrift:
  - „Gruppen an/aus“: LED grün (`--ok`) = an, dazu Text „an“/„aus“ im Pad (nicht nur Farbe).
  - „Flash & Strobo nur auf“: Blitz-Symbol, leuchtet im Akzent = Ziel. Nichts gewählt = alle.
  - Überschriften gehen in die Größenberechnung ein, alles passt weiter ohne Scrollen.
- Live-Ansicht (Kacheln): Karte „Effekte“, Suchfeld (Taste `/`), Kacheln pro Ordner. Ordner-Zeile `.live-fx-head` (48 px, Pfeil, Zahl, „läuft“ mit grüner LED) klappt auf und zu, beim Laden sind alle zu, die Suche öffnet Treffer. Presets als kleine Knöpfe (36 px hoch) in der Kachel. Läuft = grüner Rand plus grüne LED (nicht nur Farbe: LED und Rand).
- Live-Ansicht (Kacheln): dieselben zwei Reihen als Chips unter den Fadern, Glühbirne an/aus als Symbol.
- Kopfzeile auf dem Handy: kein Schriftzug, Tap ohne Symbol, damit „Live | Pad“ und der Editor-Knopf ab 360 px Breite voll passen.
