# Meldungen (Editor, Tab „Meldungen“): Abweichungen vom Master

Leitfrage: Was stand da gerade, und was genau war los? Seit v0.58.0.
Styles in `static/meldungen.css` (`msg-`), Logik in `static/js/messages.js`, Protokoll in `messages.py`.

## Tab und Zähler

- Reiter hinter „System“, Symbol `triangle-alert`. Zähler (`#msgCount`, `.btn-count`) = Meldungen, die dieser Browser noch nicht gesehen hat:
  `.bad` (rot gefüllt, weiß), sobald ein Fehler dabei ist, sonst `.warn` (Bernstein). Die Zahl steht auch im Tooltip.
- Gesehen ist eine Meldung, sobald der Tab offen und das Fenster sichtbar ist (`localStorage` `messages.seen`).

## Liste

- Neueste oben, nach Tagen gruppiert („Heute, …“). Eine Zeile: Uhrzeit (Mono), Art mit Symbol und Wort, Text, Kopier-Knopf. Links ein Streifen in der Farbe der Art.
- Unter dem Text, falls vorhanden: einzelne Punkte immer offen (Korrekturen beim Import), technischer Hergang zugeklappt, dann die Stelle im Programm.
- Marken: „neu“ für alles seit dem letzten Besuch, „3×“ für Wiederholungen.
- Bis 640 px: Uhrzeit, Art und Kopier-Knopf in einer Zeile, Text darunter über die ganze Breite.

## Kurze Meldung unten (`.toast`)

Fehler bleiben 6 Sekunden und haben einen Knopf „Meldungen“ (nur im Editor). Wer selbst eine Meldung mit Knopf braucht: `toast(text, false, true)`.
Alles, was mit `toast(text, true)` erscheint, landet von selbst im Protokoll.
