# System-Fenster (Editor, Zahnrad oben rechts): Abweichungen vom Master

Leitfrage: Was betrifft das ganze Programm, und wo steht der Rest?
Seit v0.38.0 statt des Tabs „Einstellungen“. Farben, Schrift, Fingergrößen wie in `MASTER.md`. Styles in `static/geraete.css` (`sys-`).

## Aufbau

Dialog (`#systemDialog`, max. 760 px breit), Kästen (`.sys-box`) untereinander:

- **Daten & GitHub**: Git-Status als Badge, Datenordner (Mono, bricht überall um), Haken „Beim Beenden in Git sichern“ und
  „… und zu GitHub hochladen“, beide mit Marke `dieser Rechner` (`.tag-pc`), weil sie in `local-settings.json` landen.
- **Zugang**: PIN-Status als Badge, PIN setzen, PIN entfernen, Abmelden.
- **Anzeige**: Bildrate der Vorschau, Haken „3D-Vorschau in diesem Browser“ (gleich mit dem Schalter oben).
- **Programm**: Version, Update suchen, Neuigkeiten, Handy verbinden, Hilfe „Updates und Daten“ (dieselben Knöpfe wie oben rechts).
- **Wegweiser** (`.sys-links`): „Nur auf diesem Rechner“ (Audio › Eingang, MIDI › Anschlüsse) und
  „Früher unter ‚Einstellungen‘, jetzt dort“ (Raummaße, Strobo-Knopf, Ausgabe, Typen, Strom, Ausfall-Licht).
  Jede Zeile ist ein Knopf: schließt das Fenster, öffnet die Stelle und lässt sie kurz aufleuchten (`.gx-flash`).

Alles speichert sofort. Ein alter Link auf `#einstellungen` öffnet den Raum und darüber dieses Fenster.

## Schmal (bis 560 px)

Wegweiser-Zeilen zweizeilig (Text, darunter das Ziel). Fenster füllt die Breite.
