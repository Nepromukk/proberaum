# MIDI-Seite (Editor, Tab „MIDI“): Abweichungen vom Master

Leitfrage: Kommt die richtige Taste an, und was macht sie?
Schritt 4 aus dem UI/UX-Konzept, v0.11.0. Farben, Schrift, Fingergrößen wie in `MASTER.md`.

- **Controller-Bild** (`#midiPic`, volle Breite unter „Anschlüsse“): kein festes Modell (MIDI-Learn ist generisch), darum
  Pads = zugeordnete Noten im Raster nach Kanal/Nummer, Fader = zugeordnete CCs mit letztem Wert. Ankommende Meldungen (`status.last_in`, 2×/s) lassen Pad/Fader aufleuchten.
  Antippen startet Lernen für diese Zuordnung (gestrichelter Akzent-Rahmen). Zuordnungen ohne Taste als Knöpfe darunter.
- **Effekte als Funktion** (v0.55.0): in derselben Auswahlliste, nach den festen Funktionen, eine Gruppe je Ordner („Effekte › Ordner“). In Liste und Bild steht nur der Name (Tippen springt hin, Kacheln sind schmal),
  in der Zuordnung „Effekt „Name““. Die Auswahl bleibt nach dem Zuordnen stehen, damit mehrere Effekte nacheinander gehen.
- Anschlüsse, Liste „Steuern per Controller“ und „An andere Programme senden“ unverändert. Keine Funktion fällt weg.
- **Optionen pro Zuordnung** (v0.21.0): eine zweite Zeile `.midi-opts` in der Zuordnungszeile, nur wenn sie etwas zu sagen hat:
  „Anschlagstärke steuert die Intensität“ (Flash, Strobo, nur Noten) und „LED-Farbe“ (nur Pads, die mitleuchten, nur bei eingeschaltetem Mitleuchten; leer = globaler Wert als Platzhalter).
  Globale Werte „LED an/aus“ direkt unter dem Haken „Pads leuchten mit“.
- **Pegel als Regler (CC)**: eigener Unterabschnitt (`.midi-sub`, Stil wie die Abschnittstitel im Formular) am Ende von „An andere Programme senden“, Zeilen wie die Ereignisse: Haken, CC-Nummer, „Senden“ (schlägt einmal auf 127 aus, zum Anlernen).
