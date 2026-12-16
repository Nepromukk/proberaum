---
titel: Live steuern
reihenfolge: 20
tabs: live
suche: Live-Ansicht, Handy, QR-Code, Firewall, Reiter, Vibrieren, Blackout, Flash, Strobo, Master, Einfrieren, Freeze, Pads, Gruppen, Ziel, Tap, Fader, Pad-Ansicht, Tastatur
---

# Kurz

## Das Wichtigste
Blackout schaltet alles aus, aber Flash und Strobo gehen trotzdem durch. So geht „Blackout, dann Flash auf den Drop“.

## So geht's
1. Unten wählst du den **Reiter**: Szenen, Effekte, Playlist, Pads oder Mehr (Fader, Gruppen, Ziel). **Szene** antippen: Das Licht blendet dorthin über, ein laufendes Einfrieren endet.
2. **Effekt-Pads** der Szene: **Halten** läuft, solange der Finger drauf ist, **Umschalten** bis zum nächsten Tippen, **Setzen** bis zum nächsten Pad oder zur nächsten Szene.
3. **Flash** macht weiß, **Strobo** blitzt, beides nur solange du hältst. Welcher Strobo läuft, stellst du im Tab Szenen unter „Halten-Knöpfe der Live-Ansicht“ ein.
4. **Master** regelt die Gesamthelligkeit. **Einfrieren** hält das Bild an, Master, Blackout, Flash und Strobo wirken weiter.
5. Unter **Ziel** Gruppen antippen, dann treffen Flash, Strobo und Effekt-Pads nur diese. Nichts gewählt = alle Geräte.

## Gut zu wissen
- GRENZE: Helligkeitsgrenze der Geräte und Strombegrenzung gelten immer, auch bei Flash und Strobo.
- HÄNGT ES?: Reißt das WLAN beim Halten ab, schaltet das Programm Flash und Strobo nach gut einer Sekunde selbst aus.
- PIN: Die Live-Ansicht braucht keine PIN, der Editor auf anderen Geräten schon.
- HANDY: Editor → Handy-Symbol oben zeigt einen QR-Code mit der Adresse. Kommt das Handy nicht durch: dort „Firewall prüfen“, dann „Firewall reparieren“.
- MIDI: Mit Anschlagstärke leuchten leicht angeschlagene Pads, Flash und Strobo schwächer.

# Ausführlich

## Wofür die Live-Ansicht da ist
Die Live-Ansicht (`/live`, oder oben rechts im Editor auf **Live**) ist für den Abend am Pult gedacht: dunkel, große Knöpfe, die Bedienung unten in Daumenreichweite. Unten wählen fünf **Reiter**, was in der Mitte steht: Szenen (mit den Effekt-Pads der Szene), Effekte, Playlist (nur wenn es Playlists gibt), Pads und Mehr (Fader, Gruppen, Ziel, Handy-Einstellungen). Darüber steht immer die **Not-Leiste** mit Master, Blackout, Einfrieren, Flash und Strobo. Oben zeigt die **Statuszeile** Tempo, den Abschnitt der Audio-Erkennung (Drop, Breakdown …), den laufenden Playlist-Teil und eine Verbindungs-LED (grün = verbunden). Am Handy quer stehen Master und Not-Knöpfe als schmale Spalte rechts, am Tablet quer als breite Spalte.

## Handy verbinden
Im Editor oben auf das **Handy-Symbol**: Es zeigt einen QR-Code mit der fertigen Adresse (z. B. `http://192.168.1.103:8080/live`). Das Handy muss im selben WLAN sein, mobile Daten kommen nicht an den Rechner. Darunter steht, welche Geräte in den letzten 15 Minuten verbunden waren. Kommt das Handy nicht durch, prüft **Firewall prüfen** unter Windows, ob das Netz als „Privat“ eingestellt ist und Python dort freigegeben ist, und sagt, welcher Haken fehlt. **Firewall reparieren …** behebt das: Am Rechner fragt Windows einmal nach Adminrechten (mit „Ja“ bestätigen), dann werden Block-Regeln für die App abgeschaltet, passende Regeln neu angelegt und das Netz auf „Privat“ gestellt (abwählbar). Klappt es danach immer noch nicht, liegt es meist an einem Virenschutz mit eigener Firewall oder an einem Gäste-WLAN.

Unter **Mehr → Handy**: **Vibrieren bei Tipp** (Android, iPhone-Browser können es nicht) und der Hinweis, dass der Bildschirm anbleibt, solange die Seite offen ist. Mehrere Finger gleichzeitig gehen, etwa Flash halten und dabei eine Szene antippen.

## Szenen, Effekt-Pads und Effekte
Eine **Szene** blendet mit ihrer eingestellten Überblendzeit um. Jede Szene kann bis zu 8 **Effekt-Pads** haben (Szenen → bearbeiten → „Effekt-Pads“). Sie wechseln mit der Szene und kennen drei Arten: Halten, Umschalten und Setzen. Endet ein Pad, läuft wieder, was die Szene dort vorgesehen hat.

In der Karte **Effekte** steht die ganze Bibliothek nach Ordnern, mit Suche (Taste **/**). Antippen startet den Effekt auf dem Ziel, bis du etwas anderes antippst oder eine Szene kommt. Presets stehen als kleine Knöpfe darunter, laufende Effekte haben einen grünen Rand.

## Blackout, Flash, Strobo, Einfrieren
**Blackout** schaltet alles aus, nochmal drücken schaltet wieder an. **Flash** und **Strobo** gehen bewusst über Blackout, Master und ausgeschaltete Gruppen hinweg. **Einfrieren** hält das aktuelle Bild an. Eine Szene hebt das Einfrieren auf.

## Gruppen und Ziel
**Gruppen an/aus** schaltet z. B. alle Fackeln dunkel. Ist ein Gerät in mehreren Gruppen, gewinnt „aus“. Das **Ziel** legt fest, auf welche Gruppen Flash, Strobo und Effekt-Pads wirken. Gruppen legst du im Editor neben „Ziel“ unter **Gruppen …** an.

## Playlist und Fader
Gibt es Playlists, startet Antippen eine von vorn. Läuft eine, stehen der aktuelle und der nächste Eintrag darüber, mit Zurück, Weiter (Taste **N**) und Anhalten. **Fader** erscheinen, wenn ein Effekt der Szene „Fader 1–4“ nutzt oder die Szene einem Fader einen Namen gibt.

## Pad-Ansicht und Tastatur
Reiter **Pads**: Dann sieht alles aus wie ein MIDI-Controller, Pads lösen schon beim Antippen aus. Am Handy hochkant stehen drei große Pads nebeneinander. „Szenen | Effekte“ wechselt, was die oberen Pads zeigen. `/live#pad` öffnet direkt die Pads.

Am Rechner mit Tastatur: **1–9** Szene, **T** Tap, **B** Blackout, **E** Einfrieren, **F** und **S** gedrückt halten für Flash und Strobo, **N** nächster Playlist-Eintrag.
