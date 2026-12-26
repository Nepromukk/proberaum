# Designsystem Lichtsteuerung

Gilt für alle Seiten. Abweichungen einer Seite stehen in `pages/<seite>.md` und gehen vor.
Umgesetzt in `lichtsteuerung/static/style.css` (Variablen in `:root`).

**Leitbild (seit 11.12.2026):** Konsolen-Look wie ein professionelles Lichtpult, kein Web-Look. Kantig, dicht, Anthrazit,
ein Akzent in Signalblau, Zahlen in Festbreiten-Schrift, Zustände wie LEDs. Entschieden von Jan anhand des Modells
„Effektseite – neues Layout“ (Variante B, Farbkonzept 2 „Signalblau“).

**Herkunft:** Grundregeln aus dem Skill [ui-ux-pro-max](https://github.com/nextlevelbuilder/ui-ux-pro-max-skill)
(Kontrast 4,5:1, Fingerziele ab 44 px, SVG-Symbole statt Emoji, Übergänge 150–300 ms, reduzierte Bewegung, Safe Areas,
Abstände in 4/8-px-Schritten). Das frühere Dungeon-Thema (Glut-Orange, Inter, Cinzel, runde Karten) ist ersetzt.

## Farben

| Rolle | Wert | Variable | Kontrast |
|---|---|---|---|
| Hintergrund | `#0a0b0d` | `--bg` | – |
| Fläche (Panel) | `#0f1114` | `--card` | – |
| Fläche erhöht (Felder, Panel-Kopf) | `#16191e` | `--card-2` | – |
| Fläche Hover, aktiver Tab | `#1d2127` | `--card-3` | – |
| Trennlinie | `#262a31` | `--line` | nur Deko |
| Rand von Eingabefeldern | `#5c6470` | `--line-strong` | 3,2:1 auf Panel |
| Text | `#d8dce2` | `--text` | 13,7:1 |
| Text gedämpft | `#9aa1ac` | `--muted` | 6,8:1 auf erhöhter Fläche |
| Akzent (Signalblau) | `#5b9cff` | `--accent` | 6,9:1 |
| Akzent hell (Text, Fokus) | `#8fbaff` | `--accent-2` | 9,6:1 |
| Text auf Akzent | `#06101f` | `--on-accent` | 6,9:1 |
| Gefahr, Blackout (Text, Rand) | `#ff5a5f` | `--danger` | 6,2:1 |
| Gefahr gefüllt (Blackout an) | `#c8363b` | `--danger-fill` | Weiß darauf 5,2:1 |
| Läuft, online | `#3ddc84` | `--ok` | 10,6:1 |
| Geändert, Warnung | `#ffb020` | `--warn` | 10,3:1 |
| Info (Breakdown, Einfrieren) | `#22d3ee` | `--info` | 10,5:1 |
| Quelle Pegel/Band (Graphen, Schnell-Knöpfe) | `#b18cff` | `--src-band` | 6,8:1 |
| Quelle Impuls (Beat, Kick, Drop-Impuls) | `#ff7aa8` | `--src-imp` | 7,2:1 |
| Quelle Abschnitt (Drop läuft, Build-up) | `#ff9d5c` | `--src-sec` | 8,6:1 |
| Quelle Schwingung (LFO, Zufall) | `#4fd6c4` | `--src-lfo` | 9,9:1 |
| Quelle Fader | `#9aa1ac` | `--src-fader` | 6,8:1 |

Regeln: Farben nur über Variablen. Zustand nie nur über Farbe zeigen (zusätzlich Text, Symbol oder Rahmen).
Farbe hat Bedeutung: Blau = Auswahl und Hauptaktion, Rot = Gefahr, Grün = läuft, Bernstein = geändert. Effekt- und Playlist-Farben sind Daten und bleiben, wie sie sind.

## Schrift

- **IBM Plex Sans Condensed** (400, 500, 600, 700) für alles. Schmal, technisch, viel Text auf wenig Platz. Dateien: `static/fonts/ibm-plex-sans-condensed-latin-*-normal.woff2`.
- **JetBrains Mono** (variabel) für Zahlen, Messwerte und den Schriftzug: BPM, Prozent, fps, dB. Datei: `static/fonts/jetbrains-mono-latin-wght-normal.woff2`.
- Beide lokal mitgeliefert (im Proberaum evtl. kein Internet), SIL Open Font License, siehe `static/LICENSES.md`.
- Größen: Fließtext 15 px (Maus) bzw. 16 px (Finger, sonst zoomt iOS in Felder), klein 13 px, Abzeichen und Panel-Köpfe 12 px. Nie kleiner.
- Panel-Köpfe, Tabs, Abschnitts-Abzeichen: Großbuchstaben mit Sperrung (`letter-spacing` .08–.16em).
- Zahlen, die sich ändern: `var(--mono)` und `tabular-nums`, damit nichts springt.

## Abstände, Radien, Schatten

| Variable | Wert | Wofür |
|---|---|---|
| `--s1` … `--s6` | 4, 8, 12, 16, 24, 32 px | Lücken und Innenabstände |
| `--radius` | 3 px | Panels, Dialoge |
| `--radius-sm` | 2 px | Knöpfe, Felder, Abzeichen |
| `--card-pad` | 16 px (Handy 12 px) | Innenabstand der Panels, auch für den Panel-Kopf |
| `--glow` | `0 0 10px color-mix(accent 40 %)` | Hauptaktion unter der Maus |
| `--led` | `0 0 6px currentColor` | Leuchtpunkte (Beat, Marke) |
| `--shadow` | `0 8px 24px rgb(0 0 0 / .5)` | Dialoge, Toast |

## Bewegung

- `--t-fast` 120 ms (Drücken), `--t` 160 ms (Hover, Farbwechsel). Nur Farbe, Rand, Schatten, Deckkraft, nie Größe oder Position.
- `prefers-reduced-motion`: alle Übergänge aus.
- Gedrückt-Rückmeldung sofort (`:active` dunkler), ohne dass sich das Layout verschiebt.

## Bausteine

- **Knopf** `.btn`: gefüllt `--card-2`, Rand `--line`, Text `--text`, mindestens 36 px hoch (Maus) bzw. 44 px (Finger). Varianten: `.primary` (Akzent gefüllt), `.danger` (roter Rand, aktiv rot gefüllt), `.small`, `.icon` (nur Symbol, braucht `aria-label`).
- **Feld** (input, select, textarea): `--card-2`, Rand `--line-strong`, Fokus 2 px `--accent-2`. Beschriftung immer sichtbar über dem Feld, nie nur Platzhalter.
- **Panel** `.card`: `--card`, Rand `--line`, Radius 3 px, Innenabstand `--card-pad`. Ein `.card-head` als erstes Kind wird zur Kopfleiste: volle Breite, `--card-2`, Linie darunter, Titel 12 px in Großbuchstaben, gedämpft.
- **Tabs**: Großbuchstaben, aktiv = `--card-3` mit 2 px Akzentlinie unten. Segment-Umschalter (`.seg`) genauso.
- **Leuchtpunkte**: eckig, Farbe der Bedeutung, mit `--led`.
- **Symbole**: Lucide (ISC-Lizenz) als SVG-Sprite `static/icons.svg`, Strich 2 px, Größe 18 px (`.ic`), 16 px in kleinen Knöpfen. Neben Text mit `aria-hidden="true"`, allein mit `aria-label` am Knopf. Hinzufügen: Symbol aus `lucide-static` in den Sprite kopieren.
- **Fokus**: `:focus-visible` 2 px `--accent-2` mit 2 px Abstand. Nie entfernen.

## Verboten

- Emoji oder Unicode-Zeichen als Bedienelement (✕ ⟲ ▶ ♪ …)
- Gedämpfter Text unter 4,5:1, Grau auf Grau
- Feste Hexwerte in JS oder HTML (Ausnahme: Farben von Playlists und Effekten, die sind Daten)
- Hover als einzige Bedienung, Schriften oder Symbole aus dem Internet laden

## Prüfliste vor der Abgabe

- [ ] Keine Emoji/Unicode-Symbole als Bedienelemente, alle Symbole aus dem Sprite
- [ ] Alle klickbaren Elemente mit `cursor: pointer` und Gedrückt-Rückmeldung
- [ ] Text 4,5:1, Feldränder und Symbole 3:1
- [ ] Fokus mit Tastatur sichtbar, Reihenfolge wie auf dem Bildschirm
- [ ] `prefers-reduced-motion` beachtet
- [ ] 375, 768, 1024, 1440 px ohne waagerechtes Scrollen, Safe Areas beachtet
- [ ] Fingerziele ab 44 px
- [ ] `python -m pytest tests/test_ui_design.py` grün (Kontrast, Namen, Fokus; Screenshots bei gewollter Änderung mit `LICHT_VISUAL_UPDATE=1` neu)
