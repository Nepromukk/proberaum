# Effektseite (Editor, Tab „Effekte“): Abweichungen vom Master

Leitfrage: Ich drehe an etwas und will sofort sehen, was es mit dem Licht macht.
Schritt 1 aus dem UI/UX-Konzept („jede Seite für ihre Aufgabe“). Farben, Schrift, Fingergrößen wie in `MASTER.md`.

## Aufteilung (breiter als 1000 px)

Drei Spalten: **Bibliothek** (250 px) | **Editor** | **Vorschau** (280–400 px, 26 % der Breite).

- Bibliothek, Ebenen-Stapel und Vorschau bleiben beim Scrollen stehen (`position: sticky` unter der Kopfzeile).
  Der Editor samt Leiste läuft durch. Die Höhe der Kopfzeile misst `main.js` (`--topbar-h`).

## Leiste oben (scrollt mit, seit v0.52.0)

- Die Leiste bleibt nicht stehen, damit beim Bearbeiten mehr Höhe für die Ebenen da ist. Sind ihre Knöpfe aus dem Bild (`.is-away`)
  und ist etwas geändert, schwebt **Speichern** unten rechts in der Editor-Spalte.

- Name, `LIVE` (grün, läuft gerade), `geändert` (Bernstein `--warn`, plus Rahmen in Bernstein), Rückgängig/Wiederholen (Icon-Knöpfe `rotate-ccw`/`rotate-cw`, Strg+Z, Strg+Y), Verwerfen, Speichern (Strg+S).
- Rückgängig: Schnappschüsse von Effekt und Ordner, Änderungen innerhalb von 700 ms = ein Schritt, max. 100, neu bei jedem geöffneten Effekt. In Textfeldern greift das Browser-Rückgängig.
- Darunter das, woran man am häufigsten dreht: Preset, Helligkeit, Tempo-Faktor.
- Danach **Mehrere Geräte** (`#fxSpread`, seit v0.57.0): Seg „Normal | Gleich | Gespiegelt | Versetzt | Ein langes“, eine Zeile Erklärung zur Wahl.
  Der Regler „Versatz“ steht nur bei „Versetzt“ da, „Reihenfolge …“ (`list`) nur bei gespiegelt, versetzt und langem Gerät.
  Der Dialog `#orderDialog` (`static/js/order.js`) listet die Geräte mit Nummer, Laufrichtung in Worten, „Umdrehen“ (am Handy nur Symbol `repeat`) und Pfeilen.
- Seltenes im **⋯-Menü**: Als neuen Effekt speichern, Als Preset speichern, Duplizieren, Preset löschen, Effekt löschen (rot).
  Das Menü schließt nach einer Wahl, bei Klick daneben und mit Esc.

## Umschalter „Ebenen | Info | Mit KI“

- Statt einer langen Seite. Die Wahl merkt sich jeder Browser (`fx.pane`).
- **Ebenen:** die Ebenen-Karten, Zahl der Ebenen am Umschalter.
- **Info:** Name, Ordner, Schlagwörter, Beschreibung, Modulation des ganzen Effekts.
- **Mit KI:** Wunsch, Prompt kopieren, Antwort einfügen, JSON.

## Vorschau (fest)

3D | Draufsicht, Hinweis „Entwurf“, Raum, darunter Ziel, Gruppen und „Live schalten“ (volle Breite) mit „Stopp“ (leert das Ziel), dann „Live bearbeiten“, **Test ohne Musik** und Hinweise.

**Test ohne Musik** (seit v0.30): oben eine Reihe Impulse (Beat, Takt 1, Kick, Snare, Drop-Impuls), darunter ein Umschalter für den Abschnitt (Echt | Drop | Build-up | Breakdown | Ruhig | Normal | Stille; Normal fehlt bei Abschnitten „DnB“). Ein festgehaltener Abschnitt färbt die Überschrift Bernstein, damit man nicht vergisst, dass die Vorschau nicht die echte Musik zeigt. Wirkt nur auf den Entwurf; Tab-Wechsel setzt auf „Echt“ zurück.

## Schmal (Tablet hochkant, Handy, bis 1000 px)

- Eine Spalte: Bibliothek (einklappbar), Vorschau-Umschalter, **Raum fest oben** (150–240 px, 26 % der Höhe), Ziel und Live, dann Leiste und Editor.
- Die Leiste scrollt mit. **Speichern** schwebt unten rechts in Daumenreichweite (52 px hoch) und erscheint nur, wenn etwas geändert ist.
- Bis 640 px: Preset, Helligkeit und Tempo untereinander, „Verwerfen“ nur als Symbol.

## Ebenen: Stapel + Inspektor (Konzept Schritt 2, v0.4.0)

Jans Wahl aus dem Modell (Variante B): https://claude.ai/artifact/LZQ7JJn5g41qny6rrj8ARq

- **Stapel** links (210–250 px, bleibt beim Scrollen stehen): oberste Ebene oben. Zeile = Griff, `E<n>`, Art, Farbstreifen
  aus den Farben der Ebene, darunter Mischmodus · Deckkraft · ♫ Zahl der Modulationen, rechts **M** und **S**.
  Gewählte Zeile: Akzent-Streifen links und leicht blauer Grund. Stumme oder nicht-solo Ebenen sind abgedunkelt.
- **M** = `enabled: false`, wird gespeichert (Bernstein). **S** = Solo, nur Vorschau, nicht gespeichert (Akzent).
  Bei Solo „Solo aus“ unter dem Stapel.
- **Inspektor** rechts: die heutige Ebenen-Karte der gewählten Ebene, unverändert (Art, aktiv, Pfeile, Duplizieren,
  Löschen, Felder, Formel-Hilfe, Modulation).
- Umsortieren: am Griff ziehen (Maus und Finger) oder Pfeile im Inspektor. Tastatur: Pfeil hoch/runter im Stapel.
- Schmal (Container unter 640 px): Stapel über dem Inspektor.

## Ordner in der Bibliothek

- Beim Laden der Seite sind alle Ordner zu. Aufgeklapptes gilt bis zum Neuladen und wird nicht gespeichert.
- Suche und Schlagwörter öffnen Ordner mit Treffern. „Musik | Ohne“ und „Nur passend zum Soundprofil“ merkt sich der Browser, sie öffnen deshalb nichts.
- Wird ein Effekt neu gespeichert oder verschoben, klappt sein Ordner auf.

## Filter in der Bibliothek

- Unter dem Suchfeld: „Alle | Musik | Ohne“ (Segment), darunter der Haken „Nur passend zum Soundprofil“ mit den aktuellen Bändern in grau daneben (eine Zeile, wird abgeschnitten). Fingerhöhe 44 px auf Touch.
- Passt = Effekt nutzt Bänder oder Rollen, und jedes seiner Bänder gibt es im eingestellten Profil. Die Liste vom Server liefert dafür `bands` und `roles` je Effekt.

## Export und Import (v0.51.0)

- Bibliothek: `download`-Knopf (`#fxExportMany`) rechts neben dem Suchfeld, über „Neuer Ordner“ (im Kopf neben Import und „Neu“ wäre „Neu“ in die zweite Zeile gerutscht). Export öffnet ein Fenster mit einer Auswahl „Was“: Treffer der Suche (nur bei aktivem Filter, dann vorgewählt), ganze Bibliothek, jeder Ordner mit Pfad und Anzahl. „Herunterladen“ lädt ein ZIP.
- Einzelner Effekt: ⋯-Menü der Leiste, „Als Datei exportieren“ (`#fxExport`, `download`) unter „Duplizieren“, aus bei ungespeichertem neuem Effekt. Exportiert den gespeicherten Stand, bei Änderungen sagt die Meldung das.
- Downloads laufen per `fetch` (Sitzungs-Cookie, geht mit PIN vom Handy), Fehler kommen als Meldung statt als Datei.

## Modulation am Regler

- Modulierter Zahlen-Regler: Feldname in `--accent`, daneben Schild `.mod-tag` (Musik-Icon + Quellen, Mono 11 px, Rahmen `--accent`).
- Über der Regler-Spur `.mod-band`: blau gestreift von Wert + Summe negativer Stärken bis Wert + Summe positiver Stärken (Stärke = Anteil des Wertebereichs), wandert beim Ziehen mit.
- Lange drücken (550 ms, höchstens 8 px Bewegung) oder Rechtsklick: Modulation anlegen (Quelle `bass`, sonst erstes Band) oder zur vorhandenen springen. Ziel-Zeile blinkt kurz (`.mod-row.flash`). Helligkeit/Tempo-Faktor springen in den Tab Info.
- Live (v0.37.0): auf modulierten Reglern ein Rauten-Punkt `.mod-live` (`--accent-2`, Rand `--bg`) an der Stelle, die der Wert gerade hat, und die Zahl `.mod-now` (Mono 12 px) hinter dem Titel. Nur mit 3D-Vorschau (sonst ausgeblendet).
- Schnell-Knöpfe `.mod-quick` unter jedem Zahlen-Regler im Inspektor: die Bänder Bass/Mitte/Höhen des Soundprofils (sonst die ersten drei) und Beat. Klick koppelt (Stärke +0,5, bei Regler fast oben −0,5; Beat mit Abklingen ½ Beat), nochmal Klick entkoppelt. Rahmen und Text in der Quellen-Farbe, an = gefüllt 14 %, `aria-pressed`. 28 px hoch, 44 px auf Touch.

## Grafiken (v0.37.0, `static/js/fxgraph.js`)

- Daten: WebSocket `dinfo` (ca. 20/s, nur mit Entwurf und 3D-Vorschau): je Ebene modulierte Parameter `p`, je Modulation `[Quelle, Ergebnis]` `m`, Phase `ph`, Formel-Werte `v` (sec, kick, drop), dazu `fx` (Helligkeit, Tempo, Modulationen) und `ctx` (Pegel, Abschnitt, Build-up, Beat-Zählung, BPM, Fader, Impulse seit dem letzten Mal). Der Browser hält 20 s Verlauf. Ohne Vorschau läuft eine Uhr mit 120 BPM ohne Pegel (Anzeige „ohne Musik (3D-Vorschau aus)“).
- Quellen-Farben: Pegel `--src-band`, Impuls `--src-imp`, Abschnitt `--src-sec`, Schwingung `--src-lfo`, Fader `--src-fader`. Jede Modulations-Zeile hat links einen 3-px-Rand in ihrer Quellen-Farbe.
- **Formel-Graph** `.fgraph` unter den Feldern einer Formel-Ebene: Leiste mit Seg „Kurve | Zeitspur“, Zoom (`zoom-out`, `zoom-in`), „Ganze Röhre“, „Zurück zu jetzt“ (nur Zeitspur, wenn zurückgeblättert), Haken „Farbwert als Linie“, Gerät (nur bei mehreren im Ziel), rechts Status „live“ (`--ok`) bzw. „ohne Musik“. Canvas 240 px hoch.
  - Kurve: x = Stelle auf dem Gerät (−1…2 zoombar), y = Helligkeit −0,05…1,3, über 1 rot schraffiert. Fläche in der Formel-Farbe 32 %, Linie 2,5 px. Unten die echten Pixel (10 px). Maus: Fadenkreuz, Ablesezeile darunter.
  - Zeitspur: jede Zeile ein Moment (oben jetzt, Höhe 0,5–16 s, Umschalt + Rad), Beats als feine, Takte als helle Linien. Senkrecht ziehen blättert bis 20 s zurück.
  - Ziehen verschiebt, Mausrad/zwei Finger zoomen, Doppelklick = ganze Röhre.
  - Darunter Chips `.fgraph-chip` je Variable der Formel (ohne x, i, n, rnd, dev) mit Wert und Mini-Balken. Antippen hält die Variable fest (Rand `--warn`), darunter ein Regler `.fgraph-pin` und „Loslassen“. Festhalten wirkt nur im Graphen.
  - Rechnet im Browser mit `static/js/formula.js` (gleiche Regeln und Ergebnisse wie `effects/formula.py`, geprüft von `tests/test_formula_js.py`).
- **Hüllkurve** `.mod-graphs` in jeder Modulations-Zeile, zwei Bilder nebeneinander (ab 280 px je Bild, sonst untereinander), 130 px hoch:
  - links Beispiel: Quelle dünn gestrichelt in Quellen-Farbe (Impuls bzw. Signal an/aus, LFO-Form), Ergebnis am Regler dick `--accent`, Grundwert gestrichelt. Griffe (12-px-Quadrate, Treffer 14 px Maus, 24 px Finger): A = Ende Anstieg, R = Ende Abklingen (waagrecht), S = Stärke (senkrecht). Werte als Text im Kopf (`.mod-env-vals`, Mono 12 px). Ziehen ändert die Felder darüber mit und ist ein Rückgängig-Schritt.
  - rechts „Live, letzte 4 s“: Quelle dünn (Impulse als Striche), Wert dick, Schläge als Linien, Abschnitt als Streifen unten.

## Vorschau-Werkzeuge (v0.39.0, `static/js/fxview.js`, `static/js/mix.js`)

- Daten: zum Entwurf schickt die Engine für ein Gerät die Ebenen einzeln mit (`dinfo.dl`: je Ebene RGBA base64, Farbe Gamma 2,2, Deckung linear, dazu Deckkraft, Mischen, aktiv, Effekt-Helligkeit). Gerät = gewähltes (`POST /api/draft/inspect`, auch `inspect` in `/api/draft`), sonst das erste im Ziel. Gemischt wird im Browser mit `mix.js` genau wie `CompiledEffect.render` (geprüft von `tests/test_mix_js.py`).
- **Stapel**: `.layer-strips` je Zeile, zwei Streifen 10 px mit Beschriftung „allein“ / „bis hier“ (Mono 12 px). „bis hier“ nur mit Gerätedaten (`#fxStack.has-mix`), sonst bleibt die Mini-Vorschau. Über dem Stapel „Streifen für“ mit Geräte-Auswahl `#fxStackDev` ab zwei Geräten. Das Gerät teilen Streifen, Lupe und Formel-Graph.
- **Mischmodus** im Inspektor `.blend-field`: vier Knöpfe `.blend-opt` (Raster ab 110 px, gewählt = `--accent`-Rand, `aria-pressed`), darin je ein Streifen `.blend-prev` mit dem Ergebnis bis hier in diesem Modus.
- **Vorschau-Seg** „3D | Draufsicht | Pixel“. Pixel `.fx-pixels`: je Gerät Kopf (Name, LEDs), `canvas.px-strip` 22 px (ein Kästchen je LED, ab 5 px mit 1 px Fuge, fokussierbar), darunter `canvas.px-trail` 56 px (letzte 2 s, oben jetzt; Haken „Zeitspur“). Lupe `.px-lupe` (fest am Zeiger, `--card-2`, Rand `--line-strong`): Gerät, Pixel k von n, Farbfeld und R/G/B an die Röhre, Tabelle je Ebene (oben = vorne) mit „allein“, „bis hier“ und Prozent. Maus: folgt; Finger: antippen heftet an; Tastatur: Fokus, Pfeile, Pos1/Ende, Esc.
- **Wiedergabe** `.fx-play` unter der Vorschau: „Einfrieren“ (`snowflake`, eingefroren: „Weiter“ mit `play`, Rand `--info`), Bild zurück/vor (`skip-back`, `skip-forward`, Pfeiltasten), Seg „Echtzeit | Zeitlupe“ (¼ Tempo ab Klick), darunter Zustand in Mono. Nur Anzeige: der Browser zeigt Bilder und Werte aus seinem Verlauf (20 s), die Lampen laufen weiter.
- **Signal-Leiste** `details.fx-signals` zwischen „Ebenen | Info | Mit KI“ und dem Bereich, zuklappbar (`localStorage` `fx.signals`). Gruppen „Pegel“, „Impulse“, „Abschnitte“, „Sonstige“, je Quelle ein Knopf `.sig` (links 3-px-Rand `--src-*`, Name, Wert in Mono, Balken unten 3 px). Benutzte Quelle: ganzer Rand in Quellen-Farbe. Gewählt: Umriss, Leiste `.sig-connect` mit Text und „Abbrechen (Esc)“, `body.fx-connecting` legt über jeden modulierbaren Regler „Hier verbinden“ (gestrichelt in `--connect` = Quellen-Farbe).

## Formbild (v0.40.0, `static/js/fxshape.js`, `static/js/shapemath.js`)

- Für Welle, Lauflicht, Strobo, Farbverlauf, Scanner und Pulsringe unter den Feldern der Ebene: `.fshape` (gestrichelte Linie oben wie der Formel-Graph), Kopf „Formbild · Art“ mit einem Satz, was man ziehen kann, darunter `canvas.fshape-canvas` 180 px (`role="img"`, Felder bleiben der Weg für Tastatur und Screenreader).
- Aufbau: Welle, Lauflicht, Pulsringe links die Form aus den Grundwerten, rechts live auf der Röhre (unter 460 px Breite untereinander, Fläche 300 px hoch). Strobo: Zeitleiste mit Schlägen, darunter ein Blitz auf der Röhre. Farbverlauf: Balken, Griff darunter, Farbfelder und Tempo. Scanner: Röhre live oben, darunter der Weg über einen Durchgang (Zeit nach rechts) als Wärmebild.
- Griffe wie bei der Hüllkurve: Quadrat 12 px in `--accent` (aktiv gefüllt), Beschriftung Mono 12 px in `--accent-2`, am oberen Rand unter dem Griff. Fangradius Maus 14 px, Finger 24 px. Ziehen setzt das Feld in Schritt und Grenzen des Felds, die Zahl im Feld zieht mit, Rückgängig fasst ein Ziehen zusammen.
- Farben: Form in der Farbe der Ebene (Fläche 35 %, Linie mindestens 35 % hell), Grundhelligkeit und Lebensdauer gestrichelt `--warn`, Hilfslinien `--line-strong`, Strich „jetzt“ `--accent-2` 2 px.
- Live: Phase und modulierte Werte aus `dinfo`, Pulsringe zusätzlich die Ringe (`v.r`, Alter und Nummer; Ursprung pro Gerät wie in `render.py`). Ohne Vorschau die einfache Uhr. Die Formeln in `shapemath.js` prüft `tests/test_fxshape_js.py` gegen `render.py`.

## Großansicht (v0.41.0, `static/js/fxbig.js`)

- Öffnen: Symbol-Knopf `maximize` `[data-fxbig]` rechts neben dem Seg „3D | Draufsicht | Pixel“. `.fx-big` ist ein Dialog (`role="dialog"`, `aria-modal`), fest über allem (z-index 90, unter Farbwahl und Beenden-Fenster), Grund `--bg`, darin eine eigene `RoomView` (Entwurf, eingefroren/Zeitlupe wie die kleine Vorschau). Fokus beim Öffnen auf „Schließen (Esc)“, Tab bleibt im Dialog, Esc schließt, danach Fokus zurück und `renderLayers()`.
- Oben links Titel (unter 760 px ausgeblendet) und Seg „3D | Draufsicht“, rechts „Schließen (Esc)“ mit `x`.
- Glas-Felder `.glass`: `--card` zu 80 %, Unschärfe 8 px, Rand `--line-strong`. **Regler** `.fx-big-panel` links unten, 380 px, scrollt: Auswahl „Regler für“ (Ganzer Effekt, Ebenen oben = vorne), Haken „Live bearbeiten“ (spiegelt `#fxLiveEdit`), Zahlen-Regler einspaltig. Bei ausgeschalteter Vorschau oben ein Hinweis in `--warn` mit Knopf „3D-Vorschau einschalten“.
- **X/Y-Pad** `.fx-big-xy` rechts unten, 290 px (unter 760 px oben rechts unter der Leiste): zwei Auswahlen X/Y aus den Zahlen-Reglern (Wahl merkt sich je Ebenen-Art), `canvas.xy-pad` 240 px (Handy 170 px, Raster 4×4 in `--line`, Fadenkreuz und Quadrat 14 px in `--accent`, Ring 6 px `--accent-2` = Wert gerade jetzt mit Modulation), darunter die Werte in Mono. Tastatur: Pfeile ein Schritt, Umschalt zehn.


- Inspektor-Kopf: nach „duplizieren“ (`copy`) der Knopf „kopieren“ (`clipboard-copy`). Stapel-Fuß: „Einfügen“ (`clipboard-paste`), nur sichtbar, wenn etwas kopiert ist; Titel nennt Ebene und Herkunft.
- Ablage in `localStorage` `fx.layerClip`, damit es zwischen Effekten und Fenstern geht. Strg+C/Strg+V nur außerhalb von Textfeldern und ohne markierten Text.

## Mini-Vorschau im Stapel

- `.layer-strip` (10 px hoch) pro Stapel-Zeile: Hintergrund = statischer Farbstreifen, darüber `canvas.layer-live` (48 × 1 px, gestreckt). Sobald Live-Daten kommen, Klasse `live` (schwarzer Grund, feine Linie).
- Daten: WebSocket `lframes` (pro Ebene 48 RGB-Pixel, Gamma 2,2), nur solange ein Entwurf im Effekt-Editor läuft. Die Engine rechnet sie mit eigenem Zufalls-Zustand, damit Feuer/Blitze der Geräte nicht gestört werden.

## Einfacher Modus (v0.18.0)

- Seg `#fxMode` „Einfach | Profi“ als erstes Element der Leiste, Wahl in `localStorage` `fx.mode`.
- Einfach: Klasse `.fx-simple-on` am Tab blendet `.fx-edit`, `.fx-quick`, `.fx-spread` und den Preset-Hinweis aus und zeigt die Karte `#fxSimple`.
- Vier große Regler im 2er-Raster (unter 700 px einspaltig), je mit Icon, Wert in Mono und Hinweiszeile darunter. Fingergröße wie Master.
- Die Regler rechnen immer von der Vorlage aus (kein Aufschaukeln): Farbton-Drehung in HSV, Tempo und Helligkeit als Faktor, Musik skaliert die Stärke der Audio-Modulationen.
- Knöpfe: Variieren (`dices`), Zurück zur Vorlage, Als neuen Effekt speichern (Primär). Speichern legt immer eine Kopie an.

