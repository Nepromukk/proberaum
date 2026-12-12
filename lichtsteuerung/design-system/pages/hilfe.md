# Hilfe-Fenster (`help.js`): Abweichungen vom Master

Aufgabe: schnell die richtige Antwort finden, auch mit wenig Geduld. Modell, das Jan abgenommen hat: https://claude.ai/artifact/6aYg37i2kd7YATLZJVWyh7

## Aufbau

- Fenster statt eigener Seite: Die Hilfe liegt über dem Tab, aus dem sie geöffnet wurde, und öffnet dort die passende Seite (`tabs:` in der Markdown-Datei). Esc oder Klick daneben schließt.
- Links Seitenliste mit Suche (alle Wörter müssen vorkommen), rechts Titel und der Schalter „Kurz (ADHS)“ | „Ausführlich“ (gemerkt in `localStorage` `help.mode`, Standard Kurz).
- Handy (bis 720 px): Vollbild, Seiten als waagerecht wischbare Reiter über dem Inhalt.

## Kurz (ADHS)

Jans Vorgabe: knapp und informativ, aber nicht zu vereinfacht.

1. „Das Wichtigste“: ein Satz mit dem, was man sonst falsch macht. Bernstein-Kasten (`--warn`), damit er als Erstes ins Auge fällt.
2. „So geht's“: genau 5 nummerierte Schritte mit den echten Knopfnamen fett. Nummern als Akzent-Quadrate in Mono.
3. „Gut zu wissen“: 3–5 Fakten als Schlüssel (Mono, Großbuchstaben, Akzent-hell) und Text. Zum Überfliegen.

Ein Test (`tests/test_hilfe.py`) prüft diesen Aufbau für jede Seite.

## Ausführlich

Abschnitte mit `##`, Absätze höchstens 72 Zeichen breit, Listen für Aufzählungen. `[[seite|Text]]` springt zu einer anderen Hilfe-Seite.
