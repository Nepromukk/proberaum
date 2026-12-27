# Party-Player

Ein eigenes, kleines Programm nur für den Abend. Vorbereitet wird in der Lichtsteuerung, der Player spielt nur noch ab: eine einzige Datei, keine Installation, kein Browser, kein Python. Läuft unter Windows und Linux, auch auf schwachen Laptops.

**Stand: Testversion.** Alle Effekte laufen, Musik, Playlists, Handy und MIDI fehlen noch. Effekte, die auf Musik reagieren, zeigen bis dahin nur ihren Grundzustand oder den eingebauten Probe-Takt.

## Benutzen

1. In der Lichtsteuerung im Tab **System** unter **Party-Player** auf **Für Party packen** klicken. Das ergibt `party-<Datum>.json`.
2. Die Datei neben den Player legen, zum Beispiel auf einen USB-Stick.
3. **Lichtsteuerung beenden.** Laufen beide, flackern die Lampen zwischen zwei Bildern.
4. `licht-player` starten. Er nimmt die neueste `party*.json` neben sich.
5. Nummer eintippen und Enter: dieser Effekt. Nur Enter: der nächste.

Weitere Tasten, jeweils mit Enter: `+` / `-` Helligkeit, `b` Blackout, `t` Probe-Takt an/aus, `l` Liste, `s` Stand, `q` Ende.

Windows warnt beim ersten Start („Der Computer wurde durch Windows geschützt“), weil die Datei nicht signiert ist: „Weitere Informationen“, dann „Trotzdem ausführen“.

| Befehl | Zweck |
|---|---|
| `licht-player party.json` | genau diese Datei spielen |
| `licht-player pruefen party.json` | nur prüfen, nichts senden |
| `licht-player messen party.json` | Rechenzeit je Effekt auf diesem Rechner |

Die Party-Datei wird nur gelesen, nie geändert. Fertige Programme baut GitHub (Workflow „Party-Player“) und hängt sie an den Lauf.

## Aufbau

| Datei | Inhalt |
|---|---|
| `src/party.rs` | Party-Datei lesen und prüfen. Gegenstück: `lichtsteuerung/lichtsteuerung/party.py` |
| `src/show.rs` | Der Takt: Effekt, Überblendung, Master, Blackout, Gamma, Strom, 8 Bit |
| `src/effect.rs`, `src/layer.rs` | Ebenen rechnen und mischen, Verteilung über mehrere Geräte |
| `src/modulation.rs`, `src/formula.rs` | Modulationen, Formeln (schon beim Packen in Schritte übersetzt) |
| `src/rig.rs`, `src/send.rs` | Reihenfolge im Raum, Strombegrenzung, Senden per DDP |
| `src/rng.rs` | dieselben Zufallszahlen wie numpy, sonst wären Funken und Feuer nicht vergleichbar |
| `src/check.rs`, `src/probe.rs` | Vergleich, Messen, Probe-Takt |
| `tests/test_vergleich.py` | Player gegen Lichtsteuerung, Bild für Bild |

Bricht ein einzelner Effekt ab, bleibt das letzte Bild stehen und der Rest läuft weiter.

```bash
cd player
cargo build --release
cargo test
python -m pytest tests          # braucht die Pakete der Lichtsteuerung (requirements.txt)
```

Ändert sich der Aufbau der Party-Datei, `FORMAT` in `party.py` und `party.rs` erhöhen. Ein Player lehnt Dateien mit fremdem Format mit einer klaren Meldung ab.
