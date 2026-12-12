# MIDI-Seite (Editor, Tab „MIDI“): Abweichungen vom Master

Leitfrage: Kommt die richtige Taste an, und was macht sie?
Schritt 4 aus dem UI/UX-Konzept, v0.11.0. Farben, Schrift, Fingergrößen wie in `MASTER.md`.

- **Controller-Bild** (`#midiPic`, volle Breite unter „Anschlüsse“): kein festes Modell (MIDI-Learn ist generisch), darum
  Pads = zugeordnete Noten im Raster nach Kanal/Nummer, Fader = zugeordnete CCs mit letztem Wert. Ankommende Meldungen (`status.last_in`, 2×/s) lassen Pad/Fader aufleuchten.
  Antippen startet Lernen für diese Zuordnung (gestrichelter Akzent-Rahmen). Zuordnungen ohne Taste als Knöpfe darunter.
- Anschlüsse, Liste „Steuern per Controller“ und „An andere Programme senden“ unverändert. Keine Funktion fällt weg.
