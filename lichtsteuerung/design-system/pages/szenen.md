# Szenen-Seite (Editor, Tab „Szenen“): Abweichungen vom Master

Leitfrage: Welche Stimmung schalte ich, und wie sieht sie im Raum aus?
Schritt 3 aus dem UI/UX-Konzept („jede Seite für ihre Aufgabe“), v0.7.0. Farben, Schrift, Fingergrößen wie in `MASTER.md`.

## Aufteilung (breiter als 1000 px)

- Links **Kacheln** (260–340 px, sticky): Kachel antippen = Szene live schalten (wie bisher), Stift oben rechts = bearbeiten.
  Die bearbeitete Kachel hat einen Akzent-Rahmen. Darunter Auswahlliste, „Aus aktuellen Zuweisungen“, „Neu“.
- Rechts **Editor** mit fester Leiste: Name, `geändert` (Bernstein, plus Rahmen), Löschen, Ausprobieren, Speichern.
- Im Editor rechts (ab 1180 px, sonst oben): **Raumvorschau** der offenen Szene (`POST /api/scenes/preview`, Entwurf wie im Effekt-Editor,
  nie an die Geräte) mit 3D | Draufsicht, darunter das **Pad-Raster** 4 × 2 (Platz = MIDI-Nummer). Freier Platz = Pad anlegen, belegter = zur Zeile springen.
- Darunter seit v0.38.0 **Halten-Knöpfe der Live-Ansicht**: Auswahl, welcher Effekt beim Strobo-Knopf läuft (`#strobeEffect`, speichert sofort).

## Schmal (bis 1000 px)

Eine Spalte: Kacheln, dann Editor (Stift scrollt dorthin), Vorschau über den Feldern.

## Unverändert

Alle Felder (Zuweisungen, Gruppen, Fader-Namen, Pad-Zeilen mit Verhalten und Namen) bleiben, nichts fällt weg.
