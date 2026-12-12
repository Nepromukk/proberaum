# Geräte-Seite (Editor, Tab „Geräte“): Abweichungen vom Master

Leitfrage: Laufen alle Geräte, und wo hakt es?
Schritt 4 aus dem UI/UX-Konzept, v0.10.0. Farben, Schrift, Fingergrößen wie in `MASTER.md`.

- **Übersicht** (`#devSummary`): online/gesamt in Mono, Badges für offline (rot) und Hinweise (Bernstein) oder „alles in Ordnung“ (grün), rechts „nur Geräte mit Hinweis“.
  Hinweis = nicht online, Pixelzahl weicht ab, Strom begrenzt oder oft begrenzt.
- **Tabelle** (`.dv-table`): Status | Gerät (ID, Name/Typ, Gruppen) | Netz (Adresse, WLED, WLAN) | LEDs (Pixel, Grenze, Segmente/Netzteil) | Strom (A, Badges, Balken) | Bild (Live-Streifen) | Knöpfe als Symbole (Blinken, Segmente, Einrichten, Bearbeiten, Entfernen, je mit Titel).
  Segmente eingerückt mit └ unter ihrem Gerät. Deaktivierte Zeilen blass.
- **Bis 760 px:** jede Zeile als Karte (Status, Name, Knöpfe oben, darunter die Werte).
- Farbabgleich und Netzteile unverändert darunter. Keine Funktion fällt weg.
