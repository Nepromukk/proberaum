---
titel: Raum und Geräte
reihenfolge: 80
tabs: raum, geraete
suche: Raum, Geräte, WLED, Suchen, Einrichten, WLED-Konfiguration, Sichern, Wiederherstellen, Übertragen, Rohdaten, Segmente, Montage, Wand, Decke, Draufsicht, 3D, Position, Gruppen, Blinken, Strom, Netzteil, Helligkeitsgrenze, Farbabgleich, Latenz, WLAN
---

# Kurz

## Das Wichtigste
Der Tab Geräte zeigt, ob alle WLED-Geräte laufen; im Tab Raum legst du fest, wo sie hängen. Effekte rechnen mit dieser Lage.

## So geht's
1. Im Tab **Geräte** auf **Suchen (mDNS)**, oder mit **Netz scannen** ein Subnetz durchsuchen.
2. Bei eigenen Geräten **Einrichten**: Das Programm zeigt „aktuell → Ziel“ und schreibt nur, was du anhakst. Wichtig ist vor allem „WLAN-Schlafmodus aus“.
3. **Blinken** zeigt, welches Gerät welches ist. **Segmente** teilt einen Streifen in Teile, die überall wie eigene Geräte auftauchen.
4. Im Tab **Raum** ein Gerät antippen und unter **Montage** Wand, Decke/Boden oder Frei wählen, dann ziehen und **Positionen speichern**.
5. Neben „Ziel“ unter **Gruppen …** Gruppen anlegen und Geräte zuordnen, z. B. „Decke“ oder „Fackeln“.

## Gut zu wissen
- FREMDE GERÄTE: Geliehene WLED-Geräte werden nie von selbst umgestellt, nur auf Knopfdruck. Die **WLED-Konfiguration** (Regler-Symbol) zeigt und ändert jede WLED-Einstellung.
- STROM: Grenze pro Gerät (Standard 4 A) und pro Netzteil (80 % der Nennleistung). Die Helligkeit wird dann gleichmäßig gesenkt.
- AUSFALL: Ohne Daten hält WLED 10 s das letzte Bild (Neustart, Update), danach das Ausfall-Grundlicht (Preset 250, 15 % oder „Dunkel“).
- VERZÖGERUNG: Warnung bei WLAN-Signal unter 50 % und beim D1 Mini bei einem Datenpin außer GPIO2 (D4) oder GPIO3 (RX).

# Ausführlich

## Tab Geräte
Eine Zeile pro Gerät, Segmente eingerückt, mit Status, Adresse, WLED-Version, WLAN, LEDs, Strom und Live-Bild. Oben steht die Übersicht, etwa „3/3 online“, und der Haken „nur Geräte mit Hinweis“. Pro Zeile gibt es Blinken, Segmente, Einrichten, Bearbeiten und Entfernen, oben Suchen, Farbabgleich und Netzteile.

## Geräte einrichten
**Einrichten** liest die Konfiguration vom Gerät und zeigt jeden Punkt mit „aktuell → Ziel“: Realtime-Empfang, maximale Helligkeit, Gamma in WLED aus, Timeout, WLAN-Schlafmodus aus und das Ausfall-Grundlicht. Geschrieben wird nur, was du anhakst, danach prüft das Programm nach. **Alle eigenen einrichten …** macht das für alle eigenen Geräte. Feste IP bleibt Handarbeit am Router.

## WLED-Konfiguration
Das Regler-Symbol in der Gerätezeile öffnet die ganze WLED-Konfiguration des Geräts, direkt vom Gerät gelesen. Oben stehen die wichtigen Einstellungen als erklärte Felder: Name, LED-Zahl, Daten-Pin, Farbreihenfolge, Strombegrenzung, was beim Einschalten passiert, Realtime-Timeout, Gamma, Übergang, WLAN-Schlafmodus. Unter **Alle Einstellungen (Rohdaten)** steht alles andere als WLED-JSON und lässt sich ebenfalls ändern. Geänderte Felder werden bernsteinfarben, erst **Schreiben** schickt sie ans Gerät. Betrifft eine Änderung LEDs, WLAN oder den mDNS-Namen, startet das Gerät danach von selbst neu.

**Sichern** speichert Konfiguration und Presets als Datei. **Wiederherstellen …** schreibt die Konfiguration aus so einer Datei zurück. WLAN und Netzwerk bleiben dabei immer unverändert, damit sich das Gerät nicht aussperrt. **Auf andere übertragen …** kopiert gewählte Teile (Realtime, Beim Einschalten, Licht, Strombegrenzung, WLAN-Schlafmodus) auf andere Geräte. Pins, LED-Zahl und Name bleiben dabei gerätespezifisch. **In WLED öffnen** führt zur WLED-Oberfläche des Geräts.

## Eigene und fremde Geräte
Hostnamen nach Namensschema (z. B. `adegan-101`) bekommen Typ und Standardwerte automatisch. Fremde Geräte übernehmen Name, Pixelanzahl und Stromgrenze aus WLED und laufen „ohne Typ“. Gerätetypen legst du unter Einstellungen → Gerätetypen an.

## Segmente
Unter **Segmente** legst du Bereiche an („von LED“, „bis LED“, ab 1 gezählt wie in WLED) oder übernimmst sie aus WLED. Jedes Segment heißt `<Gerät>.<Nr>` und taucht überall wie ein eigenes Gerät auf: im Raum, in Gruppen, als Ziel. Die Stromgrenze gilt für alle Segmente eines Geräts zusammen. LEDs ohne Segment bleiben dunkel.

## Tab Raum
Oben wählst du Draufsicht, Wand oder 3D. Der Knopf ganz rechts blendet die Werkzeuge ein und aus. Unter **Montage**:

- **Wand**: Abstand vom linken Wandende, Höhe, Winkel und welches Ende Pixel 1 ist.
- **Decke / Boden**: Lage in der Draufsicht, Drehung und Abstand, z. B. für hängende Töpfe.
- **Frei**: Position und alle drei Drehwinkel als Zahlen.

In der Wandansicht ändert das Mausrad den Winkel, ein Ring markiert Pixel 1. Die Wände heißen im Uhrzeigersinn Wand 1 (oben) bis Wand 4 (links), eigene Namen gibt es unter Einstellungen → Raum.

## Gruppen
Ein Gerät darf in mehreren Gruppen sein. Gruppen sind Ziele für Szenen, Effekte und Playlists, und in der Live-Ansicht lassen sie sich an- und ausschalten. Beim Umbenennen ziehen Szenen mit.
