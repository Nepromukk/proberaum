# proberaum

Alles rund um den Proberaum `korriban`.

## Lichtsteuerung installieren (Windows)

[![Lichtsteuerung für Windows herunterladen](https://img.shields.io/badge/⬇_Download-Lichtsteuerung_für_Windows-5b9cff?style=for-the-badge&logo=windows&logoColor=white)](https://github.com/Nepromukk/proberaum/releases/latest/download/Lichtsteuerung-Setup.exe)

[![Neueste Version](https://img.shields.io/github/v/release/Nepromukk/proberaum?label=neueste%20Version&style=flat-square)](https://github.com/Nepromukk/proberaum/releases/latest)

1. Auf den blauen Knopf klicken, `Lichtsteuerung-Setup.exe` wird heruntergeladen.
2. Doppelt anklicken. Warnt Windows („Der Computer wurde durch Windows geschützt“): „Weitere Informationen“ → „Trotzdem ausführen“.
3. Ordner wählen, „Installieren“, 5 bis 15 Minuten warten. Kein Git, keine Kommandozeile, keine Adminrechte nötig.
4. Starten über das Symbol „Lichtsteuerung“ auf dem Desktop. Updates danach per Knopf im Editor.

Alle Versionen: [Releases](https://github.com/Nepromukk/proberaum/releases) · Ausführliche Anleitung: [Installation](lichtsteuerung/README.md#installation) · Linux und macOS: [von Hand](lichtsteuerung/README.md#linux)

## Ordner

| Ordner | Inhalt |
|---|---|
| [`lichtsteuerung/`](lichtsteuerung/) | Zentrale Lichtsteuerung für alle WLED-Geräte (Röhren, Fackeln, Pflanzen, Leihgeräte). Plan: [`lichtsteuerung/docs/projektplan.md`](lichtsteuerung/docs/projektplan.md) |
| [`player/`](player/) | Party-Player: kleines eigenes Programm für den Abend, spielt fertig gepackte Effekte auch auf schwachen Laptops (Testversion, noch ohne Musik) |
| [`firmware/`](firmware/) | WLED mit eigenem Modul für die Röhren: ruhige Effekte und einfache Handy-Seite ohne Laptop (Testversion) |
