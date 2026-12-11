# Effektseite (Editor, Tab „Effekte“): Abweichungen vom Master

Leitfrage: Ich drehe an etwas und will sofort sehen, was es mit dem Licht macht.
Schritt 1 aus dem UI/UX-Konzept („jede Seite für ihre Aufgabe“). Farben, Schrift, Fingergrößen wie in `MASTER.md`.

## Aufteilung (breiter als 1000 px)

Drei Spalten: **Bibliothek** (250 px) | **Editor** | **Vorschau** (280–400 px, 26 % der Breite).

- Bibliothek, Leiste und Vorschau bleiben beim Scrollen stehen (`position: sticky` unter der Kopfzeile).
  Nur der Editor-Inhalt läuft durch. Die Höhe der Kopfzeile misst `main.js` (`--topbar-h`).
- Die Leiste deckt mit einem Schatten in Hintergrundfarbe den Spalt zur Kopfzeile ab, damit beim Scrollen nichts durchscheint.

## Leiste oben (fest)

- Name, `LIVE` (grün, läuft gerade), `geändert` (Bernstein `--warn`, plus Rahmen in Bernstein), Verwerfen, Speichern (Strg+S).
- Darunter das, woran man am häufigsten dreht: Preset, Helligkeit, Tempo-Faktor.
- Seltenes im **⋯-Menü**: Als neuen Effekt speichern, Als Preset speichern, Duplizieren, Preset löschen, Effekt löschen (rot).
  Das Menü schließt nach einer Wahl, bei Klick daneben und mit Esc.

## Umschalter „Ebenen | Info | Mit KI“

- Statt einer langen Seite. Die Wahl merkt sich jeder Browser (`fx.pane`).
- **Ebenen:** die Ebenen-Karten, Zahl der Ebenen am Umschalter.
- **Info:** Name, Ordner, Schlagwörter, Beschreibung, Modulation des ganzen Effekts.
- **Mit KI:** Wunsch, Prompt kopieren, Antwort einfügen, JSON.

## Vorschau (fest)

3D | Draufsicht, Hinweis „Entwurf“, Raum, darunter Ziel, Gruppen und „Live schalten“ (volle Breite), dann „Live bearbeiten“ und Hinweise.

## Schmal (Tablet hochkant, Handy, bis 1000 px)

- Eine Spalte: Bibliothek (einklappbar), Vorschau-Umschalter, **Raum fest oben** (150–240 px, 26 % der Höhe), Ziel und Live, dann Leiste und Editor.
- Die Leiste scrollt mit. **Speichern** schwebt unten rechts in Daumenreichweite (52 px hoch) und erscheint nur, wenn etwas geändert ist.
- Bis 640 px: Preset, Helligkeit und Tempo untereinander, „Verwerfen“ nur als Symbol.

## Nächster Schritt (Konzept Schritt 2)

Ebenen als Zeilen wie am Mischpult (Typ, Mischmodus, Deckkraft, Auge, Solo), aufklappbar; oberste Ebene oben; Test-Knöpfe Beat/Drop/ruhige Stelle an der Vorschau.
