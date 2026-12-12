# Audio-Seite (Editor, Tab „Audio“): Abweichungen vom Master

Leitfrage: Hört die Analyse die Musik richtig?
Schritt 3 aus dem UI/UX-Konzept („jede Seite für ihre Aufgabe“), v0.5.0. Farben, Schrift, Fingergrößen wie in `MASTER.md`.

## Live-Leiste (fest oben)

- `#audioLive`, `position: sticky` unter der Kopfzeile (`--topbar-h`), Hintergrund deckt den Spalt ab.
- Von links: **Tempo** (BPM groß in Mono, 4 Beat-Zellen, Modus und Sicherheit), **Abschnitt** (Normal/Breakdown/Build-up/Drop, Drops),
  **Bänder** (ein senkrechter Balken je Band, `#liveBands`), **Eingang** rechts (Pegelbalken, dB, Übersteuerung).
- Die Karten Tempo und Analyse zeigen diese Werte nicht mehr doppelt, ihre Köpfe verweisen auf die Leiste.
- Bis 700 px: zwei Zeilen (Tempo + Abschnitt, darunter Eingang und Bänder über die volle Breite).

## Treffer (v0.20.0)

- Leiste: zwei Lämpchen `K`/`S` (`.hit-dot`) rechts neben dem Abschnitt, leuchten 0,18 s nach einem Treffer (Akzent).
- Karte `#hitsCard` mit Seg „Einfach | Profi“ (`localStorage` `audio.hits`). Einfach: 4 Lampen (Kick, Snare = Akzent; Einsätze = Bernstein, 1,2 s Nachleuchten) mit Zähler.
  Rolle ohne Bänder: Lampe halbtransparent mit Hinweis.
- Profi: je Kick/Snare Ausschlag-Balken (Strich in der Mitte = Schwelle, voll = doppelte Schwelle) und Empfindlichkeit 0–100 % (`kick_sensitivity`, `snare_sensitivity`),
  darunter Canvas „letzte 4 s“ mit Beat-Gitter (Taktanfang kräftiger), eine Zeile je Quelle, rechts = jetzt.
- Status 4×/s liefert `hits.ago` (Sekunden seit Treffer) und `hits.recent`; der Browser rechnet das Nachleuchten zwischen den Updates selbst weiter.

## Direkt ziehen statt Zahlen tippen

- **Pegelbalken** (Karte Analyse, nur „Fest (dBFS)“): Strich = Schwelle (`quiet_db`, `buildup_db`, `drop_db`),
  Rand des grauen Bereichs = 0 % / 100 % (Band: `bands[].lo_db/hi_db`, Gesamt: `volume_range`). Greift das Nächstliegende.
  Speichert beim Loslassen; die gezogene Zeile wird solange nicht vom Live-Status überschrieben.
- **Spektrum** (Karte Frequenzbänder): Canvas mit 48 log-verteilten Bins 20 Hz bis 20 kHz in dBFS (`status.spectrum`, 4×/s, im Browser weich nachgezogen).
  Darunter je Band eine Spur: Rand ziehen = Grenze, Mitte ziehen = verschieben (Breite in Oktaven bleibt). Setzt nur den Entwurf, gespeichert wird mit „Speichern“.
- Zahlenfelder bleiben für genaue Werte. Keine Funktion fällt weg.
