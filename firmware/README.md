# Firmware für die Röhren

WLED 16.0.1 mit einem eigenen Modul: ruhige Effekte aus der Lichtsteuerung laufen direkt auf der Röhre, ohne Laptop. Bedient wird mit einer einfachen Seite im Browser, `http://<Adresse der Röhre>/licht`. Alles andere (WLAN, Presets, Strombegrenzung, Empfang vom Laptop) ist unverändertes WLED.

**Stand: Version für eine Teströhre.** Geprüft ist die Rechnung am PC, auf einem D1 Mini lief sie noch nicht.

## Aufspielen

Für D1 Mini (ESP8266, 4 MB), auf dem schon WLED 16.0.1 „ESP8266“ läuft.

1. In WLED unter **Config → Security & Updates** Einstellungen und Presets sichern („Backup configuration“, „Backup presets“).
2. Unter **Config → LED Preferences** prüfen: Die Strombegrenzung ist an und passt zum Netzteil, und „Use Gamma correction for color“ ist an (sonst wirken die Effekte blass).
3. **Config → Security & Updates → Manual OTA Update** öffnen, die `.bin` auswählen, „Update!“. Nach etwa einer Minute ist die Röhre wieder da.
4. `http://<Adresse>/licht` öffnen und eine Kachel antippen.

**Zurück zum Original:** dieselbe Update-Seite mit der [Originaldatei von WLED](https://github.com/wled/wled/releases/tag/v16.0.1) (`WLED_16.0.1_ESP8266.bin`). Startet die Röhre gar nicht mehr, hilft nur das Aufspielen per USB, zum Beispiel über [install.wled.me](https://install.wled.me).

## Aufbau

| Datei | Inhalt |
|---|---|
| `usermod/engine.h` | Die Effekt-Rechnung in ganzen Zahlen, ohne WLED, am PC testbar |
| `usermod/lichtsteuerung.cpp` | Anbindung an WLED: meldet die Effekte an, liefert `/licht` und `/licht/info` aus |
| `usermod/*_gen.h` | Erzeugt, nicht von Hand ändern |
| `web/licht.html` | Die Handy-Seite |
| `tools/generate.py` | Macht aus Effektbibliothek und Handy-Seite die `*_gen.h`. Hier steht auch, welche Effekte dabei sind |
| `tests/` | Vergleich mit dem Original Pixel für Pixel, Handy-Seite im Browser |

Nach Änderungen an Effekten oder Seite: `python firmware/tools/generate.py`, dann `python -m pytest firmware/tests`. Die `.bin` baut GitHub (Workflow „Firmware“) und hängt sie an den Lauf.

Das Modul kann bis zu zwei Ebenen aus Verlauf, Rauschen, Welle, Lauflicht und Scanner, ohne Musik und Formeln. Braucht ein Effekt mehr, bricht `generate.py` mit einer Meldung ab.

WLED steht unter der [EUPL 1.2](https://github.com/wled/wled/blob/v16.0.1/LICENSE). Der Quellcode zu jeder hier gebauten Datei ist WLED v16.0.1 plus dieser Ordner.
