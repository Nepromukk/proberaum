---
titel: Playlists
reihenfolge: 50
tabs: playlists
suche: Playlist, Eintrag, Grund-Effekt, Regeln, Breakdown, Build-up, Drop, Genre, Song-Aufbau, Takte, Varianten, Übergang, Band, Song analysieren, KI, Tags
---

# Kurz

## Das Wichtigste
Eine Playlist ist eine Folge von Einträgen; jeder hat einen Grund-Effekt und Regeln, was bei Breakdown, Build-up und Drop passiert. Live entscheidet nur das Programm, ohne KI und ohne Internet.

## So geht's
1. Oben auf **Neu**, im Editor **Genre** wählen. Darunter steht der Song-Aufbau in Takten (Intro 32 · Build-up 16 · Drop 32 …), jede Zahl änderbar, jeder Teil per Haken abschaltbar.
2. **Erkennung**: **Automatisch** nimmt die Abschnitte aus der Audio-Analyse, **Nach Takten** zählt ab Takt 1 den Aufbau ab.
3. Pro Eintrag **Grund-Effekt** mit Ziel und Überblendung wählen. Für Breakdown, Build-up und Drop jeweils „nichts“, „wechseln auf“ oder „Ebene drauf“.
4. **Weiter**: per Knopf, nach einer Zahl Takten oder beim nächsten Drop, Breakdown oder Build-up. Per Knopf geht es immer, live mit Taste **N**.
5. **Speichern**, dann Playlist antippen: Sie startet von vorn. **Anhalten** schaltet die Automatik aus, das Licht bleibt.

## Gut zu wissen
- VARIANTEN: „+ Variante“ setzt bis zu 8 Effekte an eine Stelle. Pro Durchlauf läuft ein anderer, der Reihe nach oder per Zufall.
- ÜBERGANG: „Band“ neben der Überblendzeit: Ein Pegel treibt das Tempo des Übergangs oder der Übergang wartet, bis ein Band einsetzt.
- SONG: „Song analysieren“ erkennt BPM und Aufbau einer Datei und übernimmt ihn auf Wunsch in die Playlist.
- ENDE: **Stopp** und **Raumlicht** beenden die laufende Playlist.

# Ausführlich

## Aufbau einer Playlist
Jeder Eintrag hat einen **Grund-Effekt** mit Ziel (alle Geräte, Gruppe oder Gerät), Preset und Überblendung beim Start. Dazu kommen **Regeln** für Breakdown, ruhige Phase (nur mit dem DnB-Modell im Tab Audio), Build-up und Drop:

- **nichts**: Der Grund-Effekt läuft weiter.
- **wechseln auf**: Ein anderer Effekt übernimmt.
- **Ebene drauf**: Die Ebenen eines zweiten Effekts kommen über den Grund-Effekt, zusammen höchstens 8.

Jede Regel hat einen Übergang hinein und heraus, 0 ist ein harter Schnitt. Endet der Abschnitt, läuft wieder der Grund-Effekt. Startet ein Eintrag mitten in einem Drop, gilt die Drop-Regel sofort.

## Genre, Song-Aufbau und Erkennung
Das **Genre** gibt eine Vorlage für den Song-Aufbau. Der Aufbau gilt für alle Einträge der Playlist. Mit **Automatisch** kommen die Abschnitte aus der [[audio|Audio-Analyse]]. Mit **Nach Takten** beginnt jeder Eintrag bei Takt 1 und läuft den Aufbau ab, Refrain und Solo zählen wie Drop, Bridge wie Breakdown. Beim Abspielen zeigen Tab und Live-Ansicht den aktuellen Teil und die restlichen Takte. **Takt 1 jetzt** zählt neu, **Nächster Teil** springt weiter.

## Varianten
Mit **+ Variante** unter dem Grund-Effekt oder einer Regel stehen mehrere Effekte an derselben Stelle. Der Grund-Effekt wechselt, wenn der Eintrag neu beginnt, eine Regel bei jedem neuen Abschnitt. „der Reihe nach“ geht 1, 2, 3, 1 …, „Zufall“ nimmt nie zweimal hintereinander denselben. Welche gerade läuft, steht beim Eintrag, z. B. „2/3“.

## Übergänge per Frequenzband
**Tempo treibt**: Der Pegel eines Bands bestimmt, wie schnell überblendet wird, still 0,15-fach, voll doppelt so schnell. **Warten auf**: Der Übergang startet erst, wenn ein Band einen Pegel erreicht, spätestens nach der eingestellten Zahl Takte.

## Song analysieren
Oben im Tab eine Datei wählen (WAV, FLAC, MP3, OGG) und **Analysieren**. Du siehst BPM, Länge, den erkannten Aufbau und die Pegel jedes Bands pro Takt. **Aufbau in Playlist übernehmen** setzt ihn in die offene Playlist und schaltet auf „Nach Takten“. **Song-Log kopieren** holt die Pegel als Text für einen KI-Chat.

## Mit KI bauen
Unten im Tab Musikrichtung, Anzahl und Stimmung wählen, **Prompt kopieren** und in einen KI-Chat einfügen. Die Antwort wieder einfügen und **Prüfen**: Unbekanntes wird weggelassen und angezeigt. Erst **Übernehmen** speichert. Mit Claude Desktop geht es ohne Kopieren. Die KI hilft nur beim Bauen, abgespielt wird ohne sie.

## Ordnen
Über der Liste gruppierst du nach Genre, Ersteller, Art oder Tag und filterst auf einen Wert. Eigene Tags trägst du im Editor mit Komma getrennt ein.
