# Geräte-Seite (Editor, Tab „Geräte“): Abweichungen vom Master

Leitfrage: Laufen alle Geräte, und wo hakt es?
Schritt 4 aus dem UI/UX-Konzept, v0.10.0. Farben, Schrift, Fingergrößen wie in `MASTER.md`.

- **Übersicht** (`#devSummary`): online/gesamt in Mono, Badges für offline (rot) und Hinweise (Bernstein) oder „alles in Ordnung“ (grün), rechts „nur Geräte mit Hinweis“.
  Hinweis = nicht online, Pixelzahl weicht ab, Strom begrenzt oder oft begrenzt.
- **Tabelle** (`.dv-table`): Status | Gerät (ID, Name/Typ, Gruppen) | Netz (Adresse, WLED, WLAN) | LEDs (Pixel, Grenze, Segmente/Netzteil) | Strom (A, Badges, Balken) | Bild (Live-Streifen) | Knöpfe als Symbole (Blinken, Segmente, Einrichten, WLED-Konfiguration, Bearbeiten, Entfernen, je mit Titel).
- **WLED-Konfiguration** (`#wledDialog`, seit v0.32): Felder in Gruppen als Kästen in einem Raster (min. 300 px), geänderte Felder Bernstein (`--warn`), darunter aufklappbar die Rohdaten (Monospace). Knöpfe unten: Sichern, Wiederherstellen …, Auf andere übertragen …, Neu laden, Schließen, Schreiben (n). Alle Knöpfe `type="button"`, Enter löst nichts aus.
  Segmente eingerückt mit └ unter ihrem Gerät. Deaktivierte Zeilen blass.
- **Bis 760 px:** jede Zeile als Karte (Status, Name, Knöpfe oben, darunter die Werte).
- Farbabgleich und Netzteile unverändert darunter. Keine Funktion fällt weg.
