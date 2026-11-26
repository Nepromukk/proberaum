# Designsystem Lichtsteuerung

Gilt für alle Seiten. Abweichungen einer Seite stehen in `pages/<seite>.md` und gehen vor.
Umgesetzt in `lichtsteuerung/static/style.css` (Variablen in `:root`).

**Herkunft:** erzeugt mit dem Skill [ui-ux-pro-max](https://github.com/nextlevelbuilder/ui-ux-pro-max-skill)
(`search.py "lighting control console dark stage music" --design-system --density 7`), dann angepasst:

| Vom Skill übernommen | Angepasst |
|---|---|
| Stil „Dark Mode (OLED)“: sehr dunkel, hoher Kontrast, wenig Weiß, leichtes Glühen, sichtbarer Fokus | Farben: statt Mitternachtsblau und Grün das Dungeon-Thema (Stein, Glut, Fackel) |
| Schrift aus der Kombination „Modern Dark Cinema“: Inter | Lokal mitgeliefert statt Google Fonts (im Proberaum evtl. kein Internet). Dazu Cinzel nur für den Schriftzug |
| Regeln: Kontrast 4,5:1, Fingerziele ab 44 px, SVG-Symbole statt Emoji, Übergänge 150–300 ms, reduzierte Bewegung, Safe Areas | – |
| Abstände in 4/8-px-Schritten (Dichte 7) | – |
| Nicht übernommen: Seitenmuster „Feature-Rich Showcase“ (ist für Werbeseiten) | – |

## Farben

| Rolle | Wert | Variable | Kontrast |
|---|---|---|---|
| Hintergrund | `#0b0a0d` | `--bg` | – |
| Fläche (Karte) | `#141217` | `--card` | – |
| Fläche erhöht (Felder, Listen) | `#1c1920` | `--card-2` | – |
| Fläche Hover | `#25212a` | `--card-3` | – |
| Trennlinie | `#2c2832` | `--line` | nur Deko |
| Rand von Eingabefeldern | `#6b6375` | `--line-strong` | 3,2:1 auf Karte |
| Text | `#eee9f0` | `--text` | 14,5:1 |
| Text gedämpft | `#a8a0b0` | `--muted` | 6,9:1 auf erhöhter Fläche |
| Akzent (Glut) | `#ff7a30` | `--accent` | 6,7:1 |
| Akzent hell (Text, Fokus) | `#ffa66b` | `--accent-2` | 9,0:1 |
| Text auf Akzent | `#1a0d05` | `--on-accent` | 7,3:1 |
| Gefahr (Text, Rand) | `#f0555a` | `--danger` | 5,1:1 |
| Gefahr gefüllt (Blackout an) | `#c8363b` | `--danger-fill` | Weiß darauf 5,2:1 |
| OK | `#4fbf65` | `--ok` | 7,4:1 |
| Warnung | `#f5a524` | `--warn` | 8,5:1 |
| Info (Breakdown) | `#8fb0ff` | `--info` | 8,1:1 |

Regeln: Farben nur über Variablen. Zustand nie nur über Farbe zeigen (zusätzlich Text, Symbol oder Rahmen).

## Schrift

- **Inter** (variabel, 100–900) für alles. Datei: `static/fonts/inter-latin-wght-normal.woff2`.
- **Cinzel** 700 nur für den Schriftzug „Lichtsteuerung“. Datei: `static/fonts/cinzel-latin-700-normal.woff2`.
- Größen: Fließtext 15 px (Maus) bzw. 16 px (Finger, sonst zoomt iOS in Felder), klein 13 px, Abzeichen 12 px. Nie kleiner.
- Zahlen, die sich ändern (BPM, %, fps): `font-variant-numeric: tabular-nums`, damit nichts springt.

## Abstände, Radien, Schatten

| Variable | Wert | Wofür |
|---|---|---|
| `--s1` … `--s6` | 4, 8, 12, 16, 24, 32 px | Lücken und Innenabstände |
| `--radius` | 12 px | Karten, Dialoge |
| `--radius-sm` | 8 px | Knöpfe, Felder |
| `--glow` | `0 0 18px color-mix(accent 35 %)` | aktive Elemente glühen leicht (Fackel) |
| `--shadow` | `0 8px 24px rgb(0 0 0 / .45)` | Dialoge, Toast |

## Bewegung

- `--t-fast` 120 ms (Drücken), `--t` 180 ms (Hover, Farbwechsel). Nur Farbe, Rand, Schatten, Deckkraft, nie Größe oder Position.
- `prefers-reduced-motion`: alle Übergänge aus.
- Gedrückt-Rückmeldung sofort (`:active` dunkler), ohne dass sich das Layout verschiebt.

## Bausteine

- **Knopf** `.btn`: gefüllt `--card-2`, Rand `--line`, Text `--text`, mindestens 36 px hoch (Maus) bzw. 44 px (Finger). Varianten: `.primary` (Akzent gefüllt), `.danger` (roter Rand, aktiv rot gefüllt), `.small`, `.icon` (nur Symbol, braucht `aria-label`).
- **Feld** (input, select, textarea): `--card-2`, Rand `--line-strong`, Fokus 2 px `--accent-2`. Beschriftung immer sichtbar über dem Feld, nie nur Platzhalter.
- **Karte** `.card`: `--card`, Rand `--line`, Radius 12 px, Innenabstand 16 px (Handy 12 px).
- **Symbole**: Lucide (ISC-Lizenz) als SVG-Sprite `static/icons.svg`, Strich 2 px, Größe 18 px (`.ic`), 16 px in kleinen Knöpfen. Neben Text mit `aria-hidden="true"`, allein mit `aria-label` am Knopf. Hinzufügen: Symbol aus `lucide-static` in den Sprite kopieren.
- **Fokus**: `:focus-visible` 2 px `--accent-2` mit 2 px Abstand. Nie entfernen.

## Verboten

- Emoji oder Unicode-Zeichen als Bedienelement (✕ ⟲ ▶ ♪ …)
- Gedämpfter Text unter 4,5:1, Grau auf Grau
- Feste Hexwerte in JS oder HTML (Ausnahme: Farben von Szenen und Effekten, die sind Daten)
- Hover als einzige Bedienung, Schriften oder Symbole aus dem Internet laden

## Prüfliste vor der Abgabe

- [ ] Keine Emoji/Unicode-Symbole als Bedienelemente, alle Symbole aus dem Sprite
- [ ] Alle klickbaren Elemente mit `cursor: pointer` und Gedrückt-Rückmeldung
- [ ] Text 4,5:1, Feldränder und Symbole 3:1
- [ ] Fokus mit Tastatur sichtbar, Reihenfolge wie auf dem Bildschirm
- [ ] `prefers-reduced-motion` beachtet
- [ ] 375, 768, 1024, 1440 px ohne waagerechtes Scrollen, Safe Areas beachtet
- [ ] Fingerziele ab 44 px
