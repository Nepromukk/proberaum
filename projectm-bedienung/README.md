# projectM-Bedienung

Eigene Oberfläche für [projectM](https://github.com/projectM-visualizer/projectm) mit zwei Fenstern:

- **projectM Bedienung:** Visuals mit Vorschaubild auswählen, Tonquelle, Wechsel, Überblenden, Schwarz.
- **projectM Bild:** nur das Visual, ohne Rahmen, Knöpfe und Mauszeiger. Dieses Fenster nimmt OBS auf.

Für Arch und CachyOS, getestet mit PySide6 6.12 und libprojectM 4.1.8.

## Installieren und aktualisieren

```
curl -fsSL https://raw.githubusercontent.com/Nepromukk/proberaum/main/projectm-bedienung/install.sh | bash
```

Das holt fehlende Pakete mit `pacman` (fragt nach dem Passwort), legt das Programm nach `~/.local/share/projectm-bedienung/app` und macht einen Eintrag im Startmenü. Zum Aktualisieren denselben Befehl nochmal ausführen. Einstellungen, Favoriten und eigene Visuals bleiben.

Entfernen: die Ordner `~/.local/share/projectm-bedienung`, `~/.config/projectm-bedienung` und `~/.cache/projectm-bedienung` löschen, dazu `~/.local/bin/projectm-bedienung` und `~/.local/share/applications/projectm-bedienung.desktop`.

## Mit OBS

1. „projectM Bedienung“ starten. Beide Fenster gehen auf.
2. In OBS eine Quelle „Fensteraufnahme (PipeWire)“ anlegen und „projectM Bild“ wählen.
3. „Virtuelle Kamera starten“.

Das Bildfenster hat genau 1280 × 720 oder 960 × 540 Bildpunkte und zeichnet 30 Bilder pro Sekunde. Wie viele der Rechner wirklich schafft, steht unten rechts im Bedienfenster. Ist es nicht zu sehen und nimmt es niemand auf, hält der Fenstermanager es an. Das steht dann im Bedienfenster.

## Bedienung

| | |
|---|---|
| Ton von | „Was der Laptop abspielt“ oder ein Eingang. In der Liste zeigt jede Quelle ihren Pegel. |
| Reaktion | Wie stark laute Stellen gegenüber leisen herausstechen. |
| Weiter, Zurück, Wechsel | Bleiben in dem Ordner (oder der Suche), aus dem das laufende Visual gewählt wurde. |
| Beim Beat | Wechselt auf einem kräftigen Bass, frühestens nach 8 Sekunden. |
| Vollbild | Nimmt den zweiten Bildschirm, wenn einer da ist. Zurück mit Esc, Doppelklick oder „Vollbild aus“. |
| Eigene Visuals | `.milk`-Dateien in `~/.local/share/projectm-bedienung/visuals`. Eine Datei mit gleichem Namen ersetzt die beigelegte. |

Lässt sich ein Visual nicht laden oder stürzt das Bildfenster damit ab, geht das Bildfenster von selbst wieder auf und das Visual wird übersprungen.

## Aufbau

| Datei | Aufgabe |
|---|---|
| `programm/bedienung.py`, `programm/oberflaeche/` | Bedienfenster (Qt Quick) |
| `programm/bild.py` | Bildfenster, eigener Prozess: Ton aufnehmen, projectM zeichnen |
| `programm/vorschau.py` | Vorschaubilder, eigener Prozess ohne Fenster |
| `programm/pm.py` | Anbindung an libprojectM 4 per ctypes |
| `programm/ton.py` | Tonquellen, Aufnahme mit `parec`, Pegel und Beats |
| `programm/sammlung.py` | Visuals finden, Einstellungen lesen und schreiben |
| `visuals/` | beigelegte eigene Visuals |

Die Prozesse sprechen über JSON-Zeilen miteinander.

Tests: `python -m pytest projectm-bedienung/tests`. Die Tests mit Bild brauchen libprojectM 4 und laufen sonst nicht mit.

Schrift: IBM Plex Sans Condensed, SIL Open Font License 1.1, siehe `programm/schrift/LIZENZ.txt`.
