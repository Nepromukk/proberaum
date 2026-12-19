---
titel: Szenen
reihenfolge: 30
tabs: szenen
suche: Szene, Kachel, Überblendung, Effekt-Pads, Fader, Zuweisungen, Vorschau, Preset
---

# Kurz

## Das Wichtigste
Eine Szene legt fest, welcher Effekt auf welchem Gerät oder welcher Gruppe läuft. Antippen blendet dorthin über, der Stift öffnet den Editor.

## So geht's
1. **Kachel antippen**: Das Licht blendet zur Szene über, mit ihrer Überblendzeit.
2. **Stift** auf der Kachel öffnet den Editor daneben. Rechts zeigt der Raum die Szene schon vor dem Speichern, die Lampen bleiben unverändert.
3. Pro Eintrag **Ziel** (alle, Gruppe oder Gerät), **Effekt** und optional **Preset** wählen. Mehrere Einträge decken verschiedene Bereiche ab, z. B. Decke und Fackeln.
4. Unter **Effekt-Pads** freien Platz antippen = Pad anlegen, bis zu 8. Sie erscheinen in der Live-Ansicht und auf dem MIDI-Controller.
5. **Speichern**. „Aus aktuellen Zuweisungen“ übernimmt, was gerade auf den Geräten läuft.

## Gut zu wissen
- ÜBERBLENDEN: Zeit in Sekunden, Beats oder Takten. Beats und Takte folgen dem aktuellen Tempo.
- TASTEN: In der Live-Ansicht wählen 1–9 die ersten neun Szenen.
- FADER: Unter „Fader in der Live-Ansicht“ bekommen Fader 1–4 einen Namen, dann erscheinen sie live.
- DATEIEN: Jede Szene liegt als eigene Datei in `daten/scenes/` und wandert über Git mit.

# Ausführlich

## Szenen abrufen
Der Tab zeigt alle Szenen als Kacheln. Antippen blendet mit der eingestellten Zeit dorthin über, genau wie in der [[live|Live-Ansicht]]. Eine Szene von Hand beendet eine laufende Playlist.

## Szenen bauen
Der Stift auf einer Kachel öffnet den Editor neben den Kacheln. Rechts zeigt die Raumansicht die Szene bereits beim Bearbeiten, ohne dass die Lampen etwas davon sehen. Erst Antippen der Kachel schaltet sie live.

Jeder Eintrag verbindet ein **Ziel** mit einem **Effekt**. Ziele sind alle Geräte, eine Gruppe oder ein einzelnes Gerät bzw. Segment. Neben dem Effekt kannst du ein **Preset** wählen, also eine gespeicherte Einstellung desselben Effekts. Passt ein Preset nicht mehr zum Effekt, läuft dort der Effekt ohne Preset.

## Effekt-Pads
Unter dem Raum stehen 8 Plätze für **Effekt-Pads**. Freien Platz antippen legt eines an. Pro Pad wählst du den Effekt und die Art: **Halten** (läuft, solange gedrückt), **Umschalten** (an bis zum nächsten Tippen) oder **Setzen** (bleibt bis zum nächsten Pad, zur nächsten Szene oder bis du es nochmal tippst). Die Pads wechseln mit der Szene. Am MIDI-Controller lernst du „Effekt-Pad 1“ bis „Effekt-Pad 8“ einmal, dann liegt immer das Pad der laufenden Szene darauf.

## Fader
Effekte können „Fader 1–4“ als Quelle nutzen, etwa für Tempo oder Farbe. Gibt die Szene einem Fader einen Namen oder nutzt einer ihrer Effekte ihn, erscheint er in der Live-Ansicht.
