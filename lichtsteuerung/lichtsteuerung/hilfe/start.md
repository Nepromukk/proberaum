---
titel: Erste Schritte
reihenfolge: 10
tabs:
suche: Installation, Setup, Start, Adresse, Tablet, Handy, PIN, Firewall, Überblick
---

# Kurz

## Das Wichtigste
Das Programm läuft auf dem Rechner im Proberaum und schickt die Bilder per WLAN an die WLED-Geräte; bedient wird im Browser, am Rechner, Tablet oder Handy.

## So geht's
1. Installieren: `Lichtsteuerung-Setup.exe` von GitHub laden, Ordner wählen, durchklicken. Danach läuft das Programm und der Browser öffnet sich.
2. Im Tab **Geräte** unter **Netz & Suche** auf **Suchen (mDNS)** und neue Geräte übernehmen. Dann unter **WLED-Einrichtung** einmal **Alle eigenen einrichten**.
3. Im Tab **Raum** jedes Gerät dorthin ziehen, wo es hängt, dann **Positionen speichern**.
4. Oben rechts **Live** öffnen und im Reiter **Effekte** einen Effekt antippen = Licht geht an.
5. Die Live-Ansicht ist auch die Seite für den Abend: große Knöpfe für Effekte, Playlists, Blackout, Flash und Strobo.

## Gut zu wissen
- ADRESSE: Am Rechner `localhost:8080/editor`, im WLAN `<IP des Rechners>:8080/editor`. Die IP steht beim Start in der Konsole.
- FIREWALL: Windows fragt beim ersten Start. „Private Netzwerke erlauben“, sonst kommen Tablet und Handy nicht drauf.
- PIN: Tab System → Zugang. Schützt den Editor auf anderen Geräten, die Live-Ansicht bleibt frei, am Rechner selbst geht es immer ohne.
- BEENDEN: Ein/Aus-Knopf oben rechts. Sichert die Daten und lädt sie zu GitHub hoch.
- NEU STARTEN: Kreispfeil links neben dem Ein/Aus-Knopf. Sichert die Daten und startet das Programm frisch, das Licht ist ein paar Sekunden aus.

# Ausführlich

## Was das Programm macht
Die Lichtsteuerung rechnet alle Effekte auf dem Rechner und schickt jedem WLED-Gerät viele Male pro Sekunde ein fertiges Bild. Die Geräte selbst müssen dafür nichts können außer Empfangen. Die Musik kommt über die Soundkarte oder als Datei, daraus erkennt das Programm Tempo, Pegel und Abschnitte wie Breakdown, Build-up und Drop.

Bedient wird alles im Browser. Der **Editor** ist für das Einrichten und Bauen: Raum, Effekte, Playlists, Audio, MIDI und Geräte; was das ganze Programm betrifft (Raum, Daten, PIN, Version), steht im Tab System, dessen Suche jede Einstellung findet. Die **Live-Ansicht** ist für den Abend am Pult: dunkel, große Knöpfe, nichts, was man aus Versehen verstellt.

## Installieren
Am einfachsten mit der Setup-Datei: Im Repo auf GitHub ganz oben auf den Knopf „Download für Windows“, `Lichtsteuerung-Setup.exe` starten, Ordner wählen und durchklicken. Adminrechte braucht es nicht, Git kommt unsichtbar mit. Auf Wunsch legt das Setup ein Symbol auf den Desktop und startet das Programm mit Windows. Unter Linux und macOS lädt man vom selben Repo `install-unix.sh` (Knopf „Linux und macOS“) und startet es im Terminal mit `bash install-unix.sh`. Es fragt nach Ordner und Autostart und braucht keine Adminrechte. Updates kommen danach überall über den Pfeil nach unten oben rechts. Weitere Wege stehen im README.

## Der erste Abend
Zuerst die Geräte: Im Tab [[geraete|Raum und Geräte]] sucht **Suchen (mDNS)** unter **Netz & Suche** alle WLED-Geräte im Netz. Die **WLED-Einrichtung** stellt bei den Geräten die Punkte ein, die für geringe Verzögerung wichtig sind, und zeigt vorher in einer Tabelle, was sie ändern will. Dann im Tab **Raum** die Geräte an ihren Platz ziehen.

Danach in der [[live|Live-Ansicht]] einen Effekt antippen, für den Abend reicht sie schon. Eigene Lichtbilder baust du im Tab [[effekte|Effekte]], Abläufe im Tab [[playlists|Playlists]]. Soll das Licht zur Musik reagieren, im Tab [[audio|Audio]] die Quelle wählen.

## Oben rechts im Editor
- **Live** öffnet die Live-Ansicht.
- **Fragezeichen** öffnet diese Hilfe, immer auf der Seite zum Tab, in dem du gerade bist.
- **Glühbirne** ist die Wunschliste: Ideen eintragen und abhaken.
- **Pfeil nach unten** sucht ein Update. Siehe [[update|Updates und Daten]].
- **Megafon** zeigt, was sich mit den Updates geändert hat.
- **Ein/Aus** beendet das Programm und sichert vorher die Daten.

## Auf Tablet und Handy
Im selben WLAN die Adresse öffnen, die im Editor oben links unter der Versionsnummer steht (z. B. `192.168.1.103:8080`), am Handy ganz unten auf der Seite. Über „Zum Home-Bildschirm“ (iPhone, Safari → Teilen) oder „App installieren“ (Android, Chrome → Menü) wird daraus eine eigene App im Vollbild. Die Oberfläche passt sich der Bildschirmgröße an. Den Bildschirm von selbst anlassen dürfen Browser nur über HTTPS, deshalb am Tablet am Pult die automatische Sperre in den Geräteeinstellungen abschalten.
