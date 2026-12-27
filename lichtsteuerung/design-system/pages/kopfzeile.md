# Kopfzeile (Editor, alle Tabs): Abweichungen vom Master

Leitfrage: Läuft alles, wo bin ich, und wie mache ich sofort dunkel? Seit v0.60.0.
Styles in `static/topbar.css`, Öffnen und Schließen in `static/js/topbar.js`, Werte und Aktionen in `main.js` (`initHeader`).

**Eine Zeile auf jeder Breite**, 53 px (Finger 57 px). Neue Knöpfe kommen ins Menü ⋯, nicht in die Zeile.
`--topbar-h` misst `main.js`, daran hängen alle klebenden Bereiche (`.fx-layout`, `.rm-stage`, `.sys-nav`).

## Reihenfolge

1. **Status** (`#topStatus`): Punkt, Version, Adresse. Grün = verbunden. Gelb = Bildrate oder Prozessor klemmt seit 3 s, dann steht
   der Wert statt der Version da. Rot = keine Verbindung. Klick: Verbindung, Bildrate, Prozessor, Adresse und bei Gelb der Tipp dazu.
2. **Reiter** (`#tabNav`): Symbole mit Tooltip, nur der offene mit Namen. Er ist immer 132 px breit, damit rechts nichts springt.
   Zähler der Meldungen am Reiter, Live-Ansicht als letztes Symbol.
3. **Raumlicht** (`#roomBtn`).
4. **Tempo** (`#tapBtn`): Taktlicht, BPM und Tap sind ein Knopf.
5. **Ausgabe** (`#outputBtn`, Lämpchen), **Master**, **Blackout** (rot).
6. **⋯** (`#topMore`): 3D-Vorschau, Hilfe, Handy verbinden, Wunschliste, Neuigkeiten, Update, Neu starten, Beenden.
   Blaue Zahl = Änderungen warten auf GitHub.

## Stufen

| Breite (Maus / Finger) | Was sich ändert |
|---|---|
| ab 1366 / 1461 | alles, Raumlicht mit Namen |
| bis 1365 / 1460 | Raumlicht nur als Symbol |
| bis 1272 / 1350 | Reiter als Liste (`#tabPick`), Master nutzt den freien Platz |
| bis 1100 | Ausgabe im Menü ⋯ (`.only-tight`), Tempo zweizeilig. ⋯ wird gelb, solange die Ausgabe aus ist |
| bis 860 | Prozentzahl am Master weg |
| bis 767 | Handy: Reiter, Raumlicht, Master, Blackout (Symbol), ⋯. Tempo und Verbindung im Menü (`.only-phone`), Version und Adresse ganz unten auf der Seite. ⋯ gelb = es klemmt, rot = keine Verbindung |

## Regeln

- Immer nur eins offen (Status, Liste, ⋯). Klick daneben oder Esc schließt, der Fokus geht zurück an den Knopf.
- Ein Eintrag in ⋯ schließt das Menü, außer Haken und „Tempo antippen“ (`data-stay`).
- Was es doppelt gibt (`#output` und `#outputMenu`, `#tapBtn` und `#tapMenu`), zeigt immer denselben Stand.
- Prüfen: `tests/test_topbar_ui.py` misst alle Breiten auf Überlauf, Überlappung und Zeilenhöhe.
