---
titel: MIDI
reihenfolge: 70
tabs: midi
suche: MIDI, Controller, Effekt starten, Pad, Regler, Fader, Zuordnen, Lernen, LED, Anschlagstärke, Velocity, Ausgang, Loopback, loopMIDI, Clock, CC, Visuals, Milkwave, Resolume
---

# Kurz

## Das Wichtigste
MIDI geht in zwei Richtungen: Ein Controller steuert die Lichtsteuerung, und die Lichtsteuerung schickt Beat, Drops und Pegel an andere Programme wie Visuals.

## So geht's
1. Controller anstecken, **Neu suchen**, unter „Controller (Eingang)“ auswählen.
2. Funktion wählen (Effekt, Blackout, Flash, Raumlicht, Master, Playlist …), **Zuordnen**, dann am Controller das Pad drücken oder den Regler bewegen.
3. Oben zeigt das Bild deines Controllers jede belegte Taste. Was du drückst, leuchtet dort auf. Pad antippen lernt es neu.
4. **Pads leuchten mit**: Das Programm schickt den Status zurück. **LED an** und **LED aus** wählen bei vielen Controllern die Farbe.
5. Für Visuals einen Ausgang wählen, im Zielprogramm MIDI-Learn starten und hier **Senden** drücken.

## Gut zu wissen
- EFFEKTE: Einmal drücken startet, nochmal drücken beendet. Das Ziel ist dasselbe wie in der Live-Ansicht: gewählte Gruppen, sonst alle Geräte.
- ANSCHLAG: Bei Flash und Strobo steuert die Anschlagstärke die Intensität, ganz leicht bleibt bei 10 %.
- WINDOWS: Für einen Ausgang an andere Programme einmal einen Loopback anlegen (Windows MIDI Services oder loopMIDI).
- PEGEL: Bänder, Rollen und Build-up-Spannung lassen sich laufend als Regler-Wert (CC) 0–127 senden, ab Nummer 20.
- DATEIEN: Zuordnungen stehen in `daten/midi.json` und wandern mit, die Anschlusswahl gilt nur für diesen Rechner.

# Ausführlich

## Controller steuert die Lichtsteuerung
Jeder Controller mit Pads oder Reglern geht, ein festes Modell braucht es nicht. Pads lösen beim Drücken aus, Flash und Strobo laufen, solange das Pad gehalten wird. Regler (CC) setzen Master und Fader. Einzelne Effekte stehen unten in der Funktionsliste, sortiert nach deinen Ordnern. Eine Taste startet den Effekt und beendet ihn beim nächsten Drücken, danach läuft wieder, was vorher lief. Eine Taste, die schon belegt war, wird dort gelöst.

## Pads leuchten mit
Das Programm schickt dem Controller die Note zurück: für laufende Effekte, Blackout, Einfrieren, Flash, Strobo, Raumlicht und Gruppen. Bei vielen Controllern wählt der Wert die LED-Farbe, die Tabelle steht im Handbuch des Controllers. Bei jeder Zuordnung lässt sich unter „LED-Farbe“ ein eigener Wert für „an“ setzen. Ein „aus“-Wert über 0 lässt dunkle Pads gedimmt leuchten.

## Lichtsteuerung steuert andere Programme
Gesendet werden Noten für Beat, Takt-Eins, Drop, Build-up, ruhige Stelle, ruhige Phase (DnB), Stille und Musik-Einsatz danach, Kick, Snare, Einsätze von Hi-Hats und Vocal, Flash, Strobo, Blackout und Einfrieren, dazu optional das Tempo als MIDI Clock. Alles ist einzeln abschaltbar, und pro Signal wählst du, wann es läuft: immer oder nur in einem Abschnitt, etwa die Beat-Note nur im Drop. Beat und Takt-Eins haben dazu ein Tempo: **½** und **¼** senden nur jedes 2. bzw. 4. Signal (½ auf 1 und 3 im Takt), **2×** und **4×** senden zusätzlich gleichmäßig dazwischen, passend zum erkannten Tempo. Die Signale kommen um den Licht-Vorlauf früher, genau wie beim Licht. Pegel als Regler werden nur gesendet, wenn sich der Wert ändert.

## Ausgang einrichten
Unter Linux und macOS den Ausgang „Eigenes Gerät „Lichtsteuerung““ wählen. Unter Windows kann ein Programm kein eigenes MIDI-Gerät anlegen: einmal pro Rechner in „MIDI Settings“ (Windows MIDI Services) einen Loopback anlegen oder das Gratis-Programm loopMIDI nutzen, dann hier **Neu suchen** und den Anschluss wählen. MilkDrop3 selbst kann kein MIDI, die Ableger Milkwave und MDropDX12 schon.
