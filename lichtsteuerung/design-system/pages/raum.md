# Raum-Seite (Editor, Tab „Raum“): Abweichungen vom Master

Leitfrage: Wo hängt was, und stimmt das mit dem echten Raum überein?
Schritt 4 aus dem UI/UX-Konzept („jede Seite für ihre Aufgabe“), v0.9.0. Farben, Schrift, Fingergrößen wie in `MASTER.md`.

## Aufteilung

- **Bühne** (`.rm-stage`): Leiste oben (Ansicht Draufsicht | Wand | 3D, Wandwahl, `Positionen geändert`, Verwerfen, Positionen speichern,
  Knopf für die Werkzeug-Leiste), darunter der Raum in voller Höhe (`100vh` minus Kopfzeile und Leiste, mindestens 420 px), Hinweis darunter.
- **Werkzeuge** rechts (340 px, sticky, eigener Scroll): Position (zuerst, weil man nach dem Antippen eines Geräts dorthin will), Effekt zuweisen,
  seit v0.38.0 darunter **Raum** (`#roomDims`): Breite, Tiefe, Höhe und die vier Wandnamen, speichert beim Verlassen eines Felds.
  Ausblendbar (`room.panel` im localStorage); ein angetipptes Gerät blendet sie wieder ein.

## Schmal (bis 1000 px)

Eine Spalte: Leiste (umbrechend, ohne Titel), Raum 58 % der Höhe, darunter die Werkzeuge.

## Unverändert

Alle Funktionen (Montage, Drehen, Wand-/3D-Ansicht, Zuweisen, Gruppen) bleiben, nur die Anordnung ist neu.
„Im Raum zeigen“ im Tab Geräte öffnet diesen Tab mit dem Gerät gewählt und eingeblendeten Werkzeugen.
