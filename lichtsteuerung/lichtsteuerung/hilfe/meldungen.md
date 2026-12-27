---
titel: Meldungen
reihenfolge: 95
tabs: meldungen
suche: Fehler, Fehlermeldung, Hinweis, Warnung, Korrektur, Protokoll, Log, verschwunden, Import, technische Details, kopieren, Zähler
---

# Kurz

## Das Wichtigste
Jeder Fehler und jeder Hinweis, der unten kurz erscheint, steht danach im Tab **Meldungen** und bleibt dort, auch nach einem Neustart.

## So geht's
1. Zahl am Tab **Meldungen**: so viele hast du noch nicht gesehen. Rot = ein Fehler ist dabei, Bernstein = nur Hinweise.
2. Tab öffnen, oder unten in der kurzen Meldung auf **Meldungen** tippen. Das Neueste steht oben, Ungesehenes trägt „neu“.
3. Mit **Fehler** und **Hinweise** filterst du die Liste.
4. **Technische Details** aufklappen zeigt, wo im Programm es passiert ist.
5. Das Kopier-Symbol nimmt eine Meldung, **Alle kopieren** die ganze Liste. So lässt sie sich in einen KI-Chat einfügen.

## Gut zu wissen
- FEHLER: Etwas hat nicht geklappt, zum Beispiel Speichern oder eine Verbindung.
- HINWEIS: Es hat geklappt, aber nicht ganz wie erwartet. Beim Import steht jede Korrektur einzeln da.
- MEHRFACH: Dieselbe Meldung innerhalb einer Stunde steht einmal da, mit Zahl (3×).
- NUR HIER: Die Liste gehört zu diesem Rechner, geht nicht zu GitHub und behält die letzten 300 Meldungen.

# Ausführlich

## Was hier landet
- **Aus Editor und Live-Ansicht**: jede rote Meldung, die unten erscheint, und jeder Fehler in einem Fenster, auch vom Handy. Dahinter steht, in welchem Tab es war, bei anderen Geräten auch deren Adresse.
- **Import**: Korrekturen an Effekten, Playlists und Band-Profilen im Wortlaut, zum Beispiel „auf 1.0 gesetzt“ oder „unbekanntes Feld entfernt“. Das gilt auch für Antworten aus dem KI-Chat (siehe [[effekte|Effekte]]).
- **Vom Programm selbst**: was im Hintergrund schiefgeht, zum Beispiel eine Soundkarte, die verschwindet, eine kaputte Datei oder ein Update, das nicht geklappt hat.

Fehler in einer Formel, die du gerade tippst, stehen nur direkt daneben. Sonst wäre die Liste nach jedem Tippen voll.

## Ohne Verbindung
Ist das Programm gerade nicht erreichbar, sammelt der Browser seine Fehler und trägt sie nach, sobald die Verbindung wieder steht.

## Wo die Liste liegt
In `daten/logs/meldungen.json`. **Leeren** löscht sie für alle Browser. Der Zähler am Tab gilt pro Browser: Was du am Rechner gelesen hast, zählt am Handy noch als neu.
