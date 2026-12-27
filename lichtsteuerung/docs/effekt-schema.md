# Effekt-Format

*Automatisch erzeugt aus dem Datenmodell: `python -m lichtsteuerung schema-doc > docs/effekt-schema.md`. Nicht von Hand bearbeiten.*

Effekte liegen als JSON im Datenordner unter `effects/<id>.json`. Das maschinenlesbare JSON-Schema liefert der Server unter `/api/effects/schema`.

## Effekt (oberste Ebene)
| Feld | Typ | Bereich | Standard | Bedeutung |
|---|---|---|---|---|
| `version` | Ganzzahl |  | `1` | Schema-Version |
| `name` | Text |  | *Pflicht* | Name |
| `description` | Text |  | `""` | Beschreibung |
| `tags` | array |  | `[]` | Schlagwörter: Kategorien zum Filtern in der Bibliothek, z. B. Drop, ruhig, rot |
| `brightness` | Zahl | 0 … 1 | `1.0` | Helligkeit: Gesamthelligkeit des Effekts |
| `speed` | Zahl | 0 … 5 | `1.0` | Tempo-Faktor: Multipliziert das Tempo aller Ebenen |
| `spread` | `normal` \| `same` \| `mirror` \| `offset` \| `long` |  | `"normal"` | Mehrere Geräte: Wie sich der Effekt auf mehrere Geräte verteilt. normal = im Gleichschritt, Zufall je Gerät anders; same = exakt dasselbe Bild; mirror = jedes zweite Gerät andersherum; offset = jedes Gerät an einer anderen Stelle im Ablauf; long = alle hintereinander wie ein langes Gerät |
| `offset` | Zahl | 0.02 … 1 | `0.38` | Versatz: Nur bei spread = offset: Abstand von Gerät zu Gerät als Anteil eines Durchlaufs. Klein = der Effekt wandert von Gerät zu Gerät, 0.38 = alle deutlich verschieden, 0.5 = immer zwei im Wechsel. Ebenen im Takt rasten auf Beats ein |
| `mods` | Liste von Modulationen (max. 8) |  | `[]` | Modulationen: Für brightness oder speed des ganzen Effekts |

`layers`: Liste von 0–8 Ebenen, unterste zuerst. Jede Ebene hat ein Feld `generator` und dessen Parameter. Leere Liste = schwarz.

Alle Positionen und Längen sind relativ zum Gerät (0 = Anfang, 1 = Ende), damit derselbe Effekt auf jedem Gerät gleich aussieht, egal wie viele Pixel es hat.

## Mehrere Geräte
`spread` gilt für den ganzen Effekt und jede Ebenen-Art:
- `normal` (Normal): Alle laufen im Gleichschritt. Zufälliges wie Feuer, Rauschen oder Funkeln sieht auf jedem Gerät anders aus.
- `same` (Gleich): Alle zeigen genau dasselbe Bild, auch bei Feuer, Rauschen und Funkeln.
- `mirror` (Gespiegelt): Alle zeigen dasselbe Bild, jedes zweite Gerät andersherum.
- `offset` (Versetzt): Jedes Gerät ist an einer anderen Stelle im Ablauf. Der Takt und alles, was direkt auf die Musik reagiert, bleibt überall gleichzeitig.
- `long` (Ein langes): Der Effekt läuft hintereinander über alle Geräte im Ziel, als wären sie eins.

`offset` wirkt nur bei `spread: "offset"` und ist der Abstand von Gerät zu Gerät als Anteil eines Durchlaufs. Klein (0.05–0.15) wandert der Effekt von Gerät zu Gerät, 0.38 macht alle deutlich verschieden, 0.5 lässt immer zwei Geräte abwechseln. Ebenen mit Takt-Sync verschieben sich um ganze Schritte im Takt, Blitze im Takt und Modulationen durch Musik gar nicht. Für einen Versatz braucht eine Formel also kein `dev`.

## Felder jeder Ebene
| Feld | Typ | Bereich | Standard | Bedeutung |
|---|---|---|---|---|
| `enabled` | `true`/`false` |  | `true` | Aktiv |
| `blend` | `normal` \| `add` \| `multiply` \| `mask` |  | `"normal"` | Mischmodus: Wie die Ebene mit den Ebenen darunter verrechnet wird. normal = überdecken (dunkle/transparente Stellen lassen durch), add = Licht addieren, multiply = einfärben/abdunkeln, mask = nur dort sichtbar lassen, wo diese Ebene hell ist |
| `opacity` | Zahl | 0 … 1 | `1.0` | Deckkraft |
| `direction` | `forward` \| `backward` \| `center_out` \| `center_in` |  | `"forward"` | Richtung: Laufrichtung bzw. Ausrichtung entlang des Geräts. center_out/center_in spiegeln an der Mitte |
| `sync` | `free` \| `1/8` \| `1/4` \| `1/2` \| `1` \| `2` \| `4` \| `8` \| `16` |  | `"free"` | Takt-Sync: frei = Tempo in Hertz bzw. pro Sekunde. Sonst ein Durchlauf pro Takt-Länge, ausgerichtet am Beat (Vorzeichen von speed bestimmt die Richtung, 0 = Stillstand) |
| `mods` | Liste von Modulationen (max. 8) |  | `[]` | Modulationen |

Mischmodi im Detail:
- `normal`: überdeckt die Ebenen darunter. Transparente Stellen (z. B. zwischen Lauflichtern, dunkle Wellentäler) lassen durch
- `add`: addiert Licht, gut für Funkeln oder Blitze über einem Grundlicht
- `multiply`: färbt bzw. dunkelt die Ebenen darunter ab
- `mask`: die Ebenen darunter bleiben nur dort sichtbar, wo diese Ebene hell ist

## Modulation
Jede Ebene (und der Effekt selbst für `brightness`/`speed`) kann Zahlen-Parameter an Quellen koppeln. Wert = Grundwert + `amount` × Quelle (0..1) × Wertebereich des Parameters, begrenzt auf den Bereich. Ein Parameter, der angehoben werden soll, braucht also einen niedrigen Grundwert (z. B. `opacity: 0` und `amount: 1` für einen Blitz).

| Feld | Typ | Bereich | Standard | Bedeutung |
|---|---|---|---|---|
| `param` | Text |  | *Pflicht* | Parameter: Name eines Zahlen-Feldes der Ebene, z. B. opacity oder speed |
| `source` | Quelle, siehe unten |  | *Pflicht* | Quelle: ID eines Frequenzbands aus den Audio-Einstellungen (z. B. bass) oder eine feste Quelle |
| `amount` | Zahl | -1 … 1 | `0.5` | Stärke: Anteil des Wertebereichs, um den die Quelle den Wert anhebt (negativ = absenken) |
| `invert` | `true`/`false` |  | `false` | Umkehren: Quelle umdrehen (1 − Wert): z. B. „Drop läuft“ umgekehrt = immer, wenn kein Drop ist |
| `attack` | Zahl | 0 … 16 | `0.01` | Anstieg: In der Einheit attack_unit |
| `attack_unit` | `s` \| `beats` \| `bars` |  | `"s"` | Einheit Anstieg: Sekunden, Beats oder Takte |
| `release` | Zahl | 0 … 11 | `0.3` | Abklingen: In der Einheit release_unit |
| `release_unit` | `s` \| `beats` \| `bars` |  | `"s"` | Einheit Abklingen: Sekunden, Beats oder Takte |
| `rate` | Zahl | 0.01 … 20 | `0.5` | Rate (Hz): Nur LFO/Zufall, wenn nicht im Takt |
| `sync` | `free` \| `1/8` \| `1/4` \| `1/2` \| `1` \| `2` \| `4` \| `8` \| `16` |  | `"free"` | Im Takt: Nur LFO/Zufall: eine Periode pro Takt-Länge statt Rate |
| `shape` | `sine` \| `triangle` \| `saw` \| `square` |  | `"sine"` | Form: Nur LFO |

Quellen (`source`): die Frequenzbänder der Audio-Analyse über ihre ID, dazu feste Quellen.

Frequenzbänder (in dieser Installation eingestellt):
- `bass`: Pegel Bass (30 Hz–150 Hz)
- `mid`: Pegel Mitten (150 Hz–2 kHz)
- `high`: Pegel Höhen (2 kHz–10 kHz)

Rollen (Pegel des lautesten zugeordneten Bands, ohne Band 0). Für Effekte, die auf eine Art Klang reagieren sollen, besser als ein einzelnes Band:
- `synth`: Synth (Mitten)
- `vocal`: Vocal (Mitten)
- `hihat`: Hi-Hats (Höhen)

Feste Quellen:
- `volume`: Gesamtpegel
- `beat`: Beat (Impuls)
- `bar`: Taktanfang (Impuls)
- `drop`: Drop (Impuls)
- `kick_hit`: Kick (Impuls)
- `snare_hit`: Snare (Impuls)
- `hihat_on`: Hi-Hats setzen ein (Impuls)
- `vocal_on`: Vocal setzt ein (Impuls)
- `buildup`: Build-up (steigt an)
- `sec_drop`: Drop läuft (Abschnitt)
- `sec_buildup`: Build-up läuft (Abschnitt)
- `sec_breakdown`: Breakdown läuft (Abschnitt)
- `sec_quiet`: Ruhige Phase läuft (Abschnitt)
- `sec_normal`: Normal läuft (Abschnitt)
- `sec_silence`: Stille (Abschnitt)
- `lfo`: LFO (Schwingung)
- `random`: Zufall (weich)
- `fader1`: Fader 1
- `fader2`: Fader 2
- `fader3`: Fader 3
- `fader4`: Fader 4

Impulse (`beat`, `bar`, `drop`) springen auf 1 und klingen mit `release` ab. Pegel (Bänder und `volume`) liegen zwischen 0 und 1. `buildup` steigt während eines Build-ups von 0 auf 1. Pegel, LFO, Zufall und Fader werden mit `attack`/`release` geglättet.

## Richtung wechseln (Lauflichter und Formeln)
Die Generatoren `chase`, `theater`, `meteor`, `formula`, `scanner`, `juggle` können auf Schläge die Laufrichtung umdrehen und beim nächsten Schlag wieder zurück. Die Position springt dabei nicht, der Schweif läuft mit um. Mit Takt-Sync bleibt das Tempo im Takt. Beispiel: `"flip_on": "kick_hit", "flip_chance": 0.5, "flip_min": 2` dreht bei etwa jeder zweiten Kick, frühestens 2 Beats nach dem letzten Wechsel. Mit einem Band (z. B. `bass`) zählt jedes Überschreiten von `flip_level`.

| Feld | Typ | Bereich | Standard | Bedeutung |
|---|---|---|---|---|
| `flip_on` | Quelle: `off`, Impuls oder Pegel (siehe Modulation) |  | `"off"` | Richtung wechseln bei: off = nie. Ein Impuls (kick_hit, snare_hit, beat …) oder ein Pegel (Band-ID wie bass, volume, Rolle, Fader), der die Schwelle überschreitet |
| `flip_level` | Zahl | 0 … 1 | `0.6` | Schwelle: Nur bei Pegeln: so laut muss der Schlag werden, damit er zählt. Impulse (Kick, Snare …) zählen immer |
| `flip_chance` | Zahl | 0 … 1 | `1.0` | Wahrscheinlichkeit: Anteil der Schläge, die wirklich umdrehen. Unter 1 = mal kurze, mal lange Strecken |
| `flip_min` | Zahl | 0 … 16 | `1.0` | Mindestabstand (Beats): So lange läuft das Licht nach einem Wechsel mindestens, bevor ein Schlag es wieder umdreht |
| `flip_max` | Zahl | 0 … 32 | `0.0` | Zurück nach (Beats): 0 = läuft umgekehrt bis zum nächsten Schlag. Sonst kehrt es nach einer zufälligen Zeit zwischen Mindestabstand und diesem Wert von selbst um |

## Generator `gradient`: Farbverlauf
Farbverlauf: Farben über das Gerät verteilt, optional wandernd. Eine Farbe = einfarbig.

| Feld | Typ | Bereich | Standard | Bedeutung |
|---|---|---|---|---|
| `colors` | Liste von 1–8 Farben `#rrggbb` |  | `["#ff3000", "#400000"]` | Farben |
| `repeat` | Zahl | 0.1 … 10 | `1.0` | Wiederholungen: Wie oft der Verlauf über die Gerätelänge läuft |
| `offset` | Zahl | 0 … 1 | `0.0` | Position: Verschiebung des Verlaufs |
| `speed` | Zahl | -2 … 2 | `0.0` | Tempo: Wanderung in Gerätelängen pro Sekunde, 0 = steht still |
| `wrap` | `true`/`false` |  | `false` | Nahtlos: true = letzte Farbe geht in die erste über (z. B. Regenbogen). false = Verlauf läuft hin und zurück |

## Generator `wave`: Welle
Welle: helle und dunkle Bereiche wandern über das Gerät. Wellen = 0 ergibt Atmen.

| Feld | Typ | Bereich | Standard | Bedeutung |
|---|---|---|---|---|
| `color` | Farbe `#rrggbb` |  | `"#ff2000"` | Farbe |
| `waves` | Zahl | 0 … 20 | `1.0` | Wellen pro Gerät: 0 = ganzes Gerät pulsiert gleichzeitig (Atmen) |
| `speed` | Zahl | -10 … 10 | `0.5` | Tempo: Wellen pro Sekunde |
| `width` | Zahl | 0.05 … 0.95 | `0.5` | Breite: Anteil jeder Welle, der leuchtet |
| `softness` | Zahl | 0 … 1 | `1.0` | Weichheit: 1 = weiche Sinuswelle, 0 = harte Balken |
| `min` | Zahl | 0 … 1 | `0.0` | Grundhelligkeit: Helligkeit in den dunklen Bereichen |

## Generator `chase`: Lauflicht
Lauflicht/Komet: ein oder mehrere Lichter mit auslaufendem Schweif.

| Feld | Typ | Bereich | Standard | Bedeutung |
|---|---|---|---|---|
| `color` | Farbe `#rrggbb` |  | `"#ff2000"` | Farbe |
| `count` | Ganzzahl | 1 … 20 | `1` | Anzahl: Lichter gleichzeitig auf dem Gerät |
| `length` | Zahl | 0.01 … 1 | `0.15` | Länge: Länge eines Lichts in Gerätelängen |
| `tail` | Zahl | 0 … 1 | `0.7` | Schweif: Anteil der Länge, der weich ausläuft |
| `speed` | Zahl | -10 … 10 | `0.5` | Tempo: Durchläufe pro Sekunde |
| `bounce` | `true`/`false` |  | `false` | Pendeln: Hin und her statt im Kreis |

Dazu die Felder unter „Richtung wechseln“ (`flip_on` …).

## Generator `noise`: Rauschen (Feuer/Nebel)
Rauschen: fließende, zufällige Strukturen, z. B. Feuer, Glut, Nebel, Wasser.

| Feld | Typ | Bereich | Standard | Bedeutung |
|---|---|---|---|---|
| `colors` | Liste von 1–8 Farben `#rrggbb` |  | `["#000000", "#5a0a00", "#ff4000", "#ffb000"]` | Farben: Von dunkel (wenig Rauschen) nach hell (viel Rauschen) |
| `scale` | Zahl | 0.2 … 50 | `4.0` | Körnung: Strukturen pro Gerät |
| `speed` | Zahl | 0 … 10 | `0.5` | Tempo: Wie schnell sich das Muster verändert |
| `flow` | Zahl | -5 … 5 | `0.0` | Strömung: Bewegung entlang des Geräts in Gerätelängen pro Sekunde, z. B. aufsteigende Flammen |
| `contrast` | Zahl | 0.2 … 4 | `1.0` | Kontrast: über 1 = mehr dunkle Bereiche, helle Stellen seltener |

## Generator `twinkle`: Funkeln
Funkeln: einzelne Pixel blitzen zufällig auf und verglimmen.

| Feld | Typ | Bereich | Standard | Bedeutung |
|---|---|---|---|---|
| `colors` | Liste von 1–8 Farben `#rrggbb` |  | `["#ffffff"]` | Farben: Jedes Funkeln nimmt zufällig eine davon |
| `density` | Zahl | 0 … 1 | `0.1` | Dichte: Anteil der Pixel, die funkeln |
| `speed` | Zahl | 0.05 … 10 | `1.0` | Tempo: Funkel-Durchgänge pro Sekunde |
| `sharpness` | Zahl | 0.5 … 8 | `2.0` | Schärfe: höher = kürzeres Aufblitzen |

## Generator `fire`: Feuer (WLED)
Feuer (WLED „Fire 2012“): Hitze steigt vom Anfang des Geräts auf, kühlt ab, Funken zünden nach.

| Feld | Typ | Bereich | Standard | Bedeutung |
|---|---|---|---|---|
| `colors` | Liste von 1–8 Farben `#rrggbb` |  | `["#000000", "#ff0000", "#ffa000", "#ffffc0"]` | Farben: Von kalt nach heiß |
| `cooling` | Zahl | 0 … 1 | `0.5` | Abkühlung: hoch = kurze Flammen |
| `sparking` | Zahl | 0 … 1 | `0.5` | Funken: hoch = lebhaftes Feuer |
| `speed` | Zahl | 0.1 … 4 | `1.0` | Tempo |

## Generator `candle`: Kerze (WLED)
Kerze (WLED „Candle“): ruhiges Flackern, wahlweise jedes Pixel einzeln.

| Feld | Typ | Bereich | Standard | Bedeutung |
|---|---|---|---|---|
| `color` | Farbe `#rrggbb` |  | `"#ff8a20"` | Farbe |
| `intensity` | Zahl | 0 … 1 | `0.5` | Flackerstärke |
| `speed` | Zahl | 0.05 … 10 | `1.0` | Tempo |
| `multi` | `true`/`false` |  | `false` | Jedes Pixel einzeln: false = ganzes Gerät flackert gemeinsam |

## Generator `theater`: Theater (WLED)
Theater-Lauflicht (WLED „Theater“): jedes n-te Pixel leuchtet, das Muster rückt schrittweise weiter.

| Feld | Typ | Bereich | Standard | Bedeutung |
|---|---|---|---|---|
| `color` | Farbe `#rrggbb` |  | `"#ff3000"` | Farbe |
| `spacing` | Ganzzahl | 2 … 20 | `3` | Abstand (Pixel) |
| `width` | Ganzzahl | 1 … 19 | `1` | Breite (Pixel) |
| `speed` | Zahl | 0 … 60 | `10.0` | Tempo: Schritte pro Sekunde |

Dazu die Felder unter „Richtung wechseln“ (`flip_on` …).

## Generator `meteor`: Meteor (WLED)
Meteor (WLED „Meteor“): heller Kopf, der Schweif verglimmt zufällig ungleichmäßig.

| Feld | Typ | Bereich | Standard | Bedeutung |
|---|---|---|---|---|
| `color` | Farbe `#rrggbb` |  | `"#ffd0a0"` | Farbe |
| `size` | Zahl | 0.01 … 0.5 | `0.05` | Kopfgröße: Anteil der Gerätelänge |
| `decay` | Zahl | 0.01 … 1 | `0.15` | Verglimmen: hoch = kurzer Schweif |
| `speed` | Zahl | 0.05 … 5 | `0.5` | Tempo: Durchläufe pro Sekunde |

Dazu die Felder unter „Richtung wechseln“ (`flip_on` …).

## Generator `lightning`: Gewitter (WLED)
Gewitter (WLED „Lightning“): unregelmäßige Folgen kurzer Blitze, an zufälliger Stelle.

| Feld | Typ | Bereich | Standard | Bedeutung |
|---|---|---|---|---|
| `color` | Farbe `#rrggbb` |  | `"#e8f0ff"` | Farbe |
| `frequency` | Zahl | 0 … 5 | `0.3` | Häufigkeit: Blitzfolgen pro Sekunde (Mittel) |
| `full` | `true`/`false` |  | `false` | Ganzes Gerät: false = Blitz trifft einen zufälligen Abschnitt |

## Generator `strobe`: Strobo
Stroboskop: kurze Blitze, wahlweise als Streifen. Ein Streifen über das ganze Gerät = klassischer Strobo.

| Feld | Typ | Bereich | Standard | Bedeutung |
|---|---|---|---|---|
| `colors` | Liste von 1–8 Farben `#rrggbb` |  | `["#ffffff"]` | Farben: Jeder Blitz nimmt die nächste Farbe |
| `speed` | Zahl | 0.1 … 30 | `10.0` | Tempo: Blitze pro Sekunde. Im Takt: Blitze pro Takt-Länge (gerundet) |
| `duration` | Zahl | 0.005 … 0.5 | `0.03` | Blitzdauer (s): Wie lange ein Blitz leuchtet, höchstens die halbe Pause. Mindestens ein Bild, auch wenn kürzer |
| `count` | Ganzzahl | 1 … 20 | `1` | Anzahl Streifen |
| `width` | Zahl | 0.01 … 1 | `1.0` | Streifenbreite: Anteil der Gerätelänge, 1 = ganzes Gerät |
| `blur` | Zahl | 0 … 1 | `0.0` | Unschärfe: 0 = harte Kanten, 1 = Streifen läuft ganz weich aus |
| `random` | `true`/`false` |  | `true` | Zufällige Stelle: Streifen springen bei jedem Blitz woandershin, aus = gleichmäßig verteilt |

## Generator `formula`: Formel
Formel: Farbe und Helligkeit jedes Pixels als Rechenausdruck, z. B. Wellen, Muster, Pegelbalken.
Die Farbe ist eine Stelle im Farbverlauf (0..1), die Helligkeit 0..1. Rechnet pro Gerät.

| Feld | Typ | Bereich | Standard | Bedeutung |
|---|---|---|---|---|
| `colors` | Liste von 1–8 Farben `#rrggbb` |  | `["#ff2000", "#ffa000", "#400000"]` | Farben: Farbverlauf, aus dem die Formel „Farbe“ wählt |
| `color` | Formel (Text) |  | `"x + t"` | Farbe (Formel): Stelle im Farbverlauf 0..1 (läuft rundherum), z. B. x + t |
| `bright` | Formel (Text) |  | `"wave(x * 3 - t)"` | Helligkeit (Formel): 0 = aus (durchsichtig), 1 = voll, z. B. wave(x * 3 - t) * bass |
| `speed` | Zahl | -10 … 10 | `0.5` | Tempo: Wie schnell t läuft (pro Sekunde). Im Takt: ein Durchlauf von t pro Takt-Länge |
| `a` | Zahl | 0 … 1 | `0.5` | Regler A: Frei für die Formel (Variable a), modulierbar |
| `b` | Zahl | 0 … 1 | `0.5` | Regler B: Frei für die Formel (Variable b), modulierbar |

Dazu die Felder unter „Richtung wechseln“ (`flip_on` …).

Formeln (Python-Schreibweise, nur Mathe):
Variablen: `x` = Position entlang des Geräts, 0 = Anfang, 1 = Ende (nach „Richtung“); `i` = Nummer des Pixels, 0, 1, 2 …; `n` = Anzahl Pixel des Geräts; `t` = Zeit, läuft mit „Tempo“ (pro Sekunde) bzw. im Takt, wenn Takt-Sync an ist. Mit „Richtung wechseln“ läuft t ab dem Schlag rückwärts, ohne Sprung; `sec` = Sekunden seit dem Start, ohne Tempo; `beat` = Position im Schlag 0..1 (0 = genau auf dem Schlag); `bar` = Position im Takt 0..1 (0 = Taktanfang); `kick` = 1 bei jedem Schlag, klingt in 0,25 s auf 0 ab; `drop` = 1 beim Drop, klingt in 2 s auf 0 ab; `buildup` = Build-up-Fortschritt 0..1; `bpm` = Tempo der Musik in BPM; `a` = Regler A (0..1), modulierbar; `b` = Regler B (0..1), modulierbar; `f1` = Fader 1 (0..1); `f2` = Fader 2 (0..1); `f3` = Fader 3 (0..1); `f4` = Fader 4 (0..1); `rnd` = Zufallszahl 0..1 pro Pixel, bleibt fest; `dev` = Zufallszahl 0..1 pro Gerät, bleibt fest (Geräte unterscheiden sich); Frequenzbänder und Pegel 0..1 unter ihrer ID, z. B. bass, mid, high, volume.
Funktionen: `sin()` Sinus (Bogenmaß); `cos()` Kosinus (Bogenmaß); `tan()` Tangens; `abs()` Betrag; `sqrt()` Wurzel (negativ = 0); `exp()` e hoch x; `log()` natürlicher Logarithmus; `floor()` abrunden; `ceil()` aufrunden; `round()` runden; `fract()` Nachkommaanteil 0..1, z. B. fract(t) = Sägezahn; `tri()` Dreieck 0→1→0, Periode 1; `wave()` weiche Welle 0→1→0, Periode 1; `min()` kleinerer Wert; `max()` größerer Wert; `pow()` Potenz |a| hoch b; `step()` 0 unter der Kante, 1 ab der Kante; `clamp()` begrenzen, Standard 0..1; `mix()` überblenden von a nach b mit Anteil k; `smooth()` weicher Übergang 0..1 zwischen zwei Kanten; `noise()` weiches Rauschen 0..1, z. B. noise(x*8, t).
Konstanten: `pi`, `tau`. Rechenzeichen: + - * / % ** und Vergleiche (< > <= >= == !=, ergeben 0 oder 1). Bedingung: `a if x < 0.5 else b`. Ergebnis wird auf 0..1 begrenzt.

Ideen: `x + t` (Verlauf wandert), `wave(x * 4 - t)` (Wellen), `step(x, bass)` (Pegelbalken vom Anfang), `kick * (1 - x)` (Schlag läuft aus), `noise(x * 6, t) ** 2` (Glimmen), `step(1 - a * 0.2, rnd) * kick` (zufällige Pixel blitzen auf dem Schlag), `tri(x * 2 + dev)` (jedes Gerät etwas anders).

## Generator `plasma`: Plasma
Plasma: weich fließende Farbfelder aus überlagerten Wellen (wie WLED „Plasma“, Lavalampe).

| Feld | Typ | Bereich | Standard | Bedeutung |
|---|---|---|---|---|
| `colors` | Liste von 1–8 Farben `#rrggbb` |  | `["#200040", "#a00060", "#ff5000", "#200040"]` | Farben: Läuft rundherum, letzte Farbe geht in die erste über |
| `scale` | Zahl | 0.2 … 12 | `2.0` | Größe: Farbfelder pro Gerät |
| `speed` | Zahl | -5 … 5 | `0.2` | Tempo |
| `contrast` | Zahl | 0 … 1 | `0.4` | Kontrast: 0 = nur Farben, 1 = dunkle Täler zwischen den Feldern |

## Generator `scanner`: Scanner
Scanner: ein Licht gleitet hin und her und zieht einen Schweif (Larson-Scanner, WLED „Scanner“).

| Feld | Typ | Bereich | Standard | Bedeutung |
|---|---|---|---|---|
| `color` | Farbe `#rrggbb` |  | `"#ff1000"` | Farbe |
| `width` | Zahl | 0.01 … 0.5 | `0.08` | Breite: Größe des Lichts in Gerätelängen |
| `tail` | Zahl | 0 … 1 | `0.5` | Schweif: 0 = kein Schweif, 1 = langer Schweif |
| `speed` | Zahl | -5 … 5 | `0.5` | Tempo: Durchgänge (hin und zurück) pro Sekunde |
| `count` | Ganzzahl | 1 … 4 | `1` | Anzahl: Mehrere Scanner, versetzt |

Dazu die Felder unter „Richtung wechseln“ (`flip_on` …).

## Generator `ripple`: Pulsringe
Pulsringe: Ringe breiten sich von einem Punkt aus und verblassen, auf Wunsch bei jedem Beat oder Drop.

| Feld | Typ | Bereich | Standard | Bedeutung |
|---|---|---|---|---|
| `colors` | Liste von 1–8 Farben `#rrggbb` |  | `["#ffffff", "#5b9cff"]` | Farben: Jeder Ring nimmt die nächste Farbe |
| `trigger` | `time` \| `beat` \| `bar` \| `drop` \| `kick_hit` \| `snare_hit` |  | `"beat"` | Auslöser: Wann ein neuer Ring startet |
| `rate` | Zahl | 0.05 … 10 | `1.0` | Rate: Ringe pro Sekunde, nur bei Auslöser Zeit |
| `origin` | `random` \| `center` \| `start` \| `end` |  | `"random"` | Ursprung |
| `speed` | Zahl | 0.05 … 8 | `1.0` | Tempo: Ausbreitung in Gerätelängen pro Sekunde |
| `width` | Zahl | 0.01 … 0.5 | `0.06` | Ringbreite |
| `life` | Zahl | 0.1 … 5 | `0.8` | Lebensdauer (s) |

## Generator `juggle`: Pendel
Pendel: mehrere farbige Punkte schwingen unterschiedlich schnell hin und her (WLED „Juggle“, „Sinelon“).

| Feld | Typ | Bereich | Standard | Bedeutung |
|---|---|---|---|---|
| `colors` | Liste von 1–8 Farben `#rrggbb` |  | `["#ff2000", "#ff8000", "#5b9cff"]` | Farben: Verteilt auf die Punkte |
| `count` | Ganzzahl | 1 … 8 | `4` | Anzahl |
| `size` | Zahl | 0.005 … 0.3 | `0.04` | Größe |
| `spread` | Zahl | 0 … 1 | `0.25` | Versatz: Wie verschieden schnell die Punkte schwingen |
| `tail` | Zahl | 0 … 1 | `0.4` | Schweif |
| `speed` | Zahl | -5 … 5 | `0.3` | Tempo: Schwingungen pro Sekunde |

Dazu die Felder unter „Richtung wechseln“ (`flip_on` …).

## Generator `aurora`: Polarlicht
Polarlicht: langsam wandernde, weiche Lichtvorhänge mit wechselnden Farben (WLED „Aurora“).

| Feld | Typ | Bereich | Standard | Bedeutung |
|---|---|---|---|---|
| `colors` | Liste von 1–8 Farben `#rrggbb` |  | `["#00ff80", "#00a0ff", "#8000ff"]` | Farben |
| `scale` | Zahl | 0.3 … 10 | `2.0` | Größe: Vorhänge pro Gerät |
| `speed` | Zahl | 0 … 3 | `0.15` | Tempo |
| `drift` | Zahl | -1 … 1 | `0.05` | Wandern: Bewegung entlang des Geräts pro Sekunde |
| `softness` | Zahl | 0 … 1 | `0.6` | Weichheit: 0 = scharfe Kanten, 1 = ganz weich |

## Generator `drip`: Tropfen
Tropfen: Tropfen lösen sich am Anfang, fallen beschleunigt und glimmen am Ende kurz auf (WLED „Drip“).

| Feld | Typ | Bereich | Standard | Bedeutung |
|---|---|---|---|---|
| `color` | Farbe `#rrggbb` |  | `"#40a0ff"` | Farbe |
| `rate` | Zahl | 0.05 … 10 | `0.8` | Rate: Tropfen pro Sekunde |
| `speed` | Zahl | 0.1 … 5 | `1.0` | Fallgeschwindigkeit |
| `size` | Zahl | 0.005 … 0.2 | `0.03` | Größe |
| `splash` | Zahl | 0 … 1 | `0.5` | Aufprall: Wie stark es am Ende aufleuchtet |

## Generator `glitch`: Glitch
Glitch: digitale Blöcke springen zufällig an und aus, wie ein gestörtes Signal (Neurofunk, Resolume-Stil).

| Feld | Typ | Bereich | Standard | Bedeutung |
|---|---|---|---|---|
| `colors` | Liste von 1–8 Farben `#rrggbb` |  | `["#ffffff", "#ff0040", "#00e0ff"]` | Farben |
| `density` | Zahl | 0 … 1 | `0.25` | Dichte: Anteil der Blöcke, die leuchten |
| `blocks` | Ganzzahl | 2 … 64 | `12` | Blöcke: Blöcke pro Gerät |
| `jitter` | Zahl | 0 … 1 | `0.5` | Zerhacken: Wie unregelmäßig die Blöcke sind |
| `speed` | Zahl | 0 … 40 | `8.0` | Tempo: Wechsel pro Sekunde. Im Takt: pro Takt-Länge |

## Generator `sparks`: Funkenflug
Funkenflug: Funken schießen vom Anfang hoch, werden langsamer, fallen zurück und verglühen (Fontäne).

| Feld | Typ | Bereich | Standard | Bedeutung |
|---|---|---|---|---|
| `colors` | Liste von 1–8 Farben `#rrggbb` |  | `["#ffffff", "#ffc040", "#ff4000"]` | Farben: Von jung nach alt |
| `rate` | Zahl | 0.1 … 40 | `6.0` | Rate: Funken pro Sekunde |
| `height` | Zahl | 0.05 … 1 | `0.7` | Höhe: Wie hoch die Funken höchstens fliegen |
| `speed` | Zahl | 0.1 … 5 | `1.0` | Tempo |
| `size` | Zahl | 0.003 … 0.1 | `0.015` | Größe |

## Beispiele

### Glut mit Drop-Blitz

```json
{
  "name": "Glut mit Drop-Blitz",
  "description": "Glut als Grundstimmung. Bei jedem Drop ein weißer Blitz in der Mitte, der sich nach außen ausbreitet und dabei verglimmt.",
  "layers": [
    {
      "generator": "noise",
      "colors": [
        "#000000",
        "#2a0300",
        "#7a1200",
        "#d04000"
      ],
      "scale": 3.0,
      "speed": 0.15,
      "contrast": 1.2
    },
    {
      "generator": "wave",
      "blend": "add",
      "opacity": 0.0,
      "direction": "center_out",
      "mods": [
        {
          "param": "opacity",
          "source": "drop",
          "amount": 1.0,
          "attack": 0.0,
          "release": 2.5
        },
        {
          "param": "width",
          "source": "drop",
          "amount": -1.0,
          "attack": 0.0,
          "release": 1.5
        }
      ],
      "color": "#ffffff",
      "waves": 0.5,
      "speed": 0.0,
      "width": 0.95
    }
  ]
}
```

### Kristallfunkeln

```json
{
  "name": "Kristallfunkeln",
  "description": "Dunkles Violett, darüber funkeln kalte Kristalle.",
  "layers": [
    {
      "generator": "gradient",
      "colors": [
        "#14002a",
        "#05000e"
      ],
      "speed": 0.03,
      "wrap": true
    },
    {
      "generator": "twinkle",
      "blend": "add",
      "colors": [
        "#60e0ff",
        "#ffffff",
        "#a070ff"
      ],
      "density": 0.08,
      "speed": 0.8,
      "sharpness": 4.0
    }
  ]
}
```

### Beat-Lauflicht

```json
{
  "name": "Beat-Lauflicht",
  "description": "Oranges Lauflicht, ein Durchlauf pro Takt, Kopf blitzt auf jedem Beat.",
  "layers": [
    {
      "generator": "gradient",
      "colors": [
        "#1a0400"
      ]
    },
    {
      "generator": "chase",
      "opacity": 0.6,
      "sync": "1",
      "mods": [
        {
          "param": "opacity",
          "source": "beat",
          "amount": 0.4,
          "attack": 0.0,
          "release": 0.2
        }
      ],
      "color": "#ff6000",
      "length": 0.3,
      "tail": 0.9,
      "speed": 1.0
    }
  ]
}
```
