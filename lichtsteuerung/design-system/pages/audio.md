# Audio-Seite (Editor, Tab „Audio“): Abweichungen vom Master

Leitfrage: Hört die Analyse die Musik richtig, und wo stelle ich nach, wenn nicht?
Neu aufgebaut in v0.34.0 nach dem Signalweg (vorher über Versionen gewachsen: Karten Quelle, Tempo, Analyse, Treffer,
Frequenzbänder, Pegel einmessen, Aufnahme, Dateien, Fader, Feineinstellung). Farben, Schrift, Fingergrößen wie in `MASTER.md`.
Eigene Regeln in `static/audio.css`, gemeinsame Bausteine (Karten, Felder, Pegel, Abschnitts-Abzeichen, Beat-Zellen, Treffer-Lampen) aus `style.css`.

## Aufbau

1. **Profil-Leiste** `.audio-prof` ganz oben: Auswahl, „geändert“ (`#bandProfileChanged`, Bernstein), Laden, Speichern als …, Export, Import, Löschen.
   „geändert“: Der Browser holt das Profil (`GET /api/audio/profiles/<id>`) und vergleicht nur die Schlüssel, die das Profil enthält, mit den Einstellungen.
   Beim Öffnen wird das passende Profil vorgewählt, sonst das zuletzt gewählte (`localStorage` `audio.profile`), sonst „– kein Profil gewählt –“.
2. **Live-Leiste = Reiter** `#audioLive` (`role="tablist"`), sticky unter der Kopfzeile (`--topbar-h`). Sechs Schritte im Signalweg:
   Eingang › Bänder › Treffer › Tempo › Abschnitt, dazu Dateien. Jeder Schritt zeigt live seinen Wert und ist ein `role="tab"`.
   Gewählt: Akzent-Strich oben, Titel in Akzent. Pfeiltasten/Pos1/Ende wechseln (roving tabindex). Gewählter Reiter in `localStorage` `audio.step`.
   In einem Tab-Knopf steckt nichts Bedienbares: Der Hinweis „Tempo außerhalb des Bereichs“ steht als Marke „Bereich?“ in der Leiste, der Knopf im Reiter Tempo.
3. **Reiter-Inhalt** `.audio-panel#ap-<schritt>`: `.audio-cols` (5 : 7) links „was ankommt“ (Karten mit Schild `Live`), rechts „was man einstellt“.
   Beim Wechsel springt die Seite an den Anfang des Reiters, falls er unter der Leiste weggescrollt war.

| Reiter | Links (live) | Rechts (einstellen) |
|---|---|---|
| Eingang | Pegel groß (grün, ab −6 dB Bernstein, übersteuert rot), Quelle, Fehler, gemessene Verzögerung | Quelle Aus/Live/Datei, Eingang, Verstärkung, Autostart, Ausgabe, hörbar, Licht-Vorlauf, Exklusiv, ASIO |
| Bänder | ganze Breite: Pegel Automatisch/Fest, Einmessen … (klappt auf), Spektrum mit ziehbaren Bändern, Band-Zeilen mit Live-Pegel und Rollen, Zeile „Gesamt“ | darunter Rollen-Pegel und Anstieg/Abklingen (aufklappbar) |
| Treffer | 4 Lampen mit Zählern | Empfindlichkeit Kick/Snare, letzte 4 s |
| Tempo | BPM groß, Beat, Sicherheit mit ziehbarem Strich (Mindest-Sicherheit), Knopf „Bereich erweitern“ | Tap/Automatisch/BPM, Bereich als Balken + Felder, Beat-Raster mit 8-Schritt-Vorschau, Experte (aubio) |
| Abschnitte | Modell oben über die ganze Breite (Ablauf, aktueller leuchtet); links Jetzt, Build-up, Messwerte mit Schwellen | je Abschnitt eine Karte (Breakdown, Ruhige Phase, Build-up, Drop, Stille), aktuelle Karte mit Akzent-Kante |
| Dateien | Aufnahme, Fader 1–4 | Dateien, Zeitleiste, Transport |

## Regeln

- **Nur zeigen, was wirkt:** `[data-when=auto|fixed]` folgt dem Pegel-Modus, `[data-model=dnb|classic]` dem Abschnitts-Modell. Ausgeblendete Werte bleiben gespeichert.
- **Sofort speichern:** Felder mit `data-a="<schlüssel>"` (auch `volume_range.lo_db`) speichern beim Verlassen, Seg-Schalter `data-seg` beim Tippen, Toast „Gespeichert“.
  Abgelehnte Werte (Prüfung im Server) setzen das Feld zurück. Ausnahme: **Bänder** (Grenzen, Namen, Rollen) sind ein Entwurf und gehen mit „Speichern“ raus.
- **Ziehen statt tippen:** Schwellen-Striche in `#secMeters` (Fest: dBFS −72…0 in 0,5-dB-Schritten, Automatisch: Anteil 0…1,5 in 0,05-Schritten,
  Werte `ratio_fast`/`ratio_slow` aus dem Status), 0-/100-%-Ränder in den Band-Zeilen (nur Fest), Bandgrenzen im Spektrum, Mindest-Sicherheit am Sicherheits-Balken.
  Die Anzeige rechts in einer Ziehzeile hat feste Breite, damit die Spur beim Ziehen nicht springt.
- **dieser Rechner:** Felder, die nicht über GitHub wandern (`LOCAL_SETTING_KEYS`), tragen das Schild `.pc-tag` (Cyan).
- **Geräte neu einlesen:** Quadratischer Knopf `.dev-refresh` (Symbol `refresh-cw`) direkt rechts neben den Auswahlen Eingang und Ausgabe, vor dem Schild. Während des Einlesens dreht sich das Symbol (`.busy`, bei reduzierter Bewegung nur blasser). Ist das gespeicherte Gerät nicht da, steht es als „… · nicht gefunden“ in der Auswahl statt „Standard“. Getrennter Eingang: Quelle-Zeile und Leiste zeigen „Eingang weg“, der Fehlertext sagt, dass er von selbst wiederkommt.
- Querverweise sind Knöpfe (`data-astep-go`), z. B. „In „Bänder“ ändern“ unter den Messwerten.

## Breiten

- Bis 900 px: Leiste in zwei Zeilen zu je drei Schritten, Reiter-Inhalt einspaltig.
- Bis 600 px: Leiste eine Zeile zum seitlichen Wischen (gewählter Schritt rutscht ins Bild), Band-Zeilen: Name über die ganze Breite, Löschen oben rechts.
