# Geräte-Seite (Editor, Tab „Geräte“): Abweichungen vom Master

Leitfrage: Laufen alle Geräte, und wo hakt es? Danach: alles zu einem Gerät an einer Stelle.
Erst Schritt 4 aus dem UI/UX-Konzept (v0.10.0), neu aufgebaut in v0.38.0 als Liste links und Inspektor rechts.
Farben, Schrift, Fingergrößen wie in `MASTER.md`. Styles in `static/geraete.css` (Präfix `gx-`).

## Aufteilung (breiter als 900 px)

- **Links** (`.gx-side`, 300–380 px, sticky, eigener Scroll):
  - Übersicht (`#devSummary`): online/gesamt in Mono, Badges für offline (rot), Hinweise (Bernstein) oder „alles in Ordnung“ (grün).
  - Filter `Alle | Mit Hinweis` (Segment-Schalter).
  - **Liste** (`#devices`): eine Zeile (`.gx-row`, Knopf) pro Gerät mit Status-Punkt, Name, Strom gegen Grenze (Mono + Balken),
    Mini-Streifen des Live-Bilds und einer Hinweiszeile. Segmente eingerückt mit └ und gestrichelt. Gewählte Zeile mit Akzent-Rand.
  - „Gerät hinzufügen …“ (öffnet Netz & Suche).
  - **Für alle Geräte** (`.gx-tools`): Netz & Suche, WLED-Einrichtung, Strom & Netzteile, Farbabgleich, Typen & Ausgabe,
    jeweils mit einer kurzen Zustandszeile rechts (z. B. „1 Netzteil“, „4 Typen · 60 Bilder/s“).
- **Rechts** (`.gx-insp`): entweder das gewählte Gerät oder ein Werkzeug. Die Wahl merkt sich der Browser (`geraete.sel`, `geraete.itab`).

## Ein Gerät

- **Kopf** (`#gxDevHead`): Status-Punkt, ID (Mono), Typ und Adresse, rechts „In WLED öffnen ↗“, Blinken, Neu starten (mit Rückfrage), Haken „aktiv“, Entfernen.
- **Reiter** (`role="tablist"`): Status | Programm | Segmente | WLED. Segmente haben nur Status und Programm.
  - **Status**: vier Kennzahlen (Strom, Netz, LEDs, Latenz), großer Live-Streifen, Hinweise mit Knopf zum Beheben,
    Liste Netzteil / Gruppen / Lage im Raum / Typ mit Sprung-Knöpfen.
  - **Programm**: alle Felder des Programms (ID, Name, Host, Pixel, Typ, Netzteil, Stromgrenze, Helligkeit max., Gruppen),
    Farbabgleich dieses Geräts, aufklappbar „Experte: Ports“. Speichert beim Verlassen eines Felds, kein Speichern-Knopf.
  - **Segmente**: Balken über alle LEDs, Liste der Bereiche, „Segment hinzufügen“, „Aus WLED übernehmen“.
    Hier bleibt ein Speichern-Knopf (mit Verwerfen), weil die Bereiche erst zusammen passen müssen.
  - **WLED**: oben „Soll-Werte vom Programm“ (Tabelle Punkt | auf dem Gerät | Soll | Haken), darunter „Alle WLED-Einstellungen“:
    Felder in Kästen (Raster, min. 300 px), geänderte Felder Bernstein, Rohdaten aufklappbar, Knöpfe Sichern, Wiederherstellen …,
    Auf andere übertragen …, Neu laden, Schreiben (n).

## Für alle Geräte

- **Netz & Suche**: Suchen (mDNS), Subnetz + Netz scannen, Ergebnisliste mit „Übernehmen“, von Hand hinzufügen, Latenz messen (Tabelle).
- **WLED-Einrichtung**: Soll-Werte (speichern sofort), darunter Raster Gerät × Punkt mit ✓ / ≠ / ? / –, je Zeile „Anwenden (n)“,
  unten „Alle eigenen einrichten“. Fremde Geräte nur einzeln („einzeln ›“ springt zum Reiter WLED).
- **Strom & Netzteile**: Netzteil-Karten mit Live-Last, Zuordnung je Gerät, Strom-Grundwerte.
- **Farbabgleich**: Start/Ende, Testfarbe, je Gerät R/G/B-Regler.
- **Typen & Ausgabe**: Typen-Tabelle (bearbeitbar), Namensschema, JSON für Experten, Ausgabe (Bildrate, Gamma, Statusabfrage).

## Schmal (bis 900 px)

Eine Spalte: Liste und Werkzeuge oben, das Gewählte darunter (Antippen scrollt dorthin). Breite Tabellen scrollen in sich.
Unter 1200 px stehen die Kennzahlen zu zweit; bis 560 px bricht der Kopf um und die Liste im Status steht einspaltig. Bei Fingerbedienung alle Zeilen und Reiter mindestens 44 px.

## Unverändert

Keine Funktion fällt weg: Suche, Scan, von Hand, Blinken, Segmente, Einrichten, WLED-Konfiguration, Netzteile, Farbabgleich,
Latenz und die früheren Felder aus dem Tab Einstellungen (Typen, Namensschema, Strom, Ausgabe, Ausfall-Licht) stehen jetzt hier.
