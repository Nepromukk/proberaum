---
titel: Raum und Geräte
reihenfolge: 80
tabs: raum, geraete
suche: Raum, Geräte, WLED, Suchen, Einrichten, WLED-Einrichtung, WLED-Konfiguration, Sichern, Wiederherstellen, Übertragen, Rohdaten, Segmente, Montage, Wand, Decke, Draufsicht, 3D, Position, Raummaße, Wandnamen, Gruppen, Blinken, Neu starten, Neustart, hängt, Strom, Netzteil, Helligkeitsgrenze, Farbabgleich, Latenz, WLAN, Gerätetypen, Namensschema, Bildrate, Gamma, Programm, Status
---

# Kurz

## Das Wichtigste
Im Tab Geräte steht links die Liste mit allen Geräten und den Werkzeugen „für alle Geräte“, rechts alles zum gewählten Gerät; im Tab Raum legst du fest, wo die Geräte hängen.

## So geht's
1. Unter **Für alle Geräte → Netz & Suche** auf **Suchen (mDNS)** oder **Netz scannen**, dann neue Geräte **Übernehmen**.
2. Unter **WLED-Einrichtung** auf **Prüfen**: Die Tabelle zeigt pro Gerät, was schon passt (✓) und was abweicht (≠). **Alle eigenen einrichten** schreibt die Soll-Werte.
3. Ein Gerät in der Liste antippen. Rechts stehen die Reiter **Status**, **Programm** (Name, IP, Typ, Strom, Gruppen, Farbabgleich), **Segmente** und **WLED**.
4. Im Tab **Raum** ein Gerät antippen und unter **Montage** Wand, Decke/Boden oder Frei wählen, dann ziehen und **Positionen speichern**.
5. Neben „Ziel“ unter **Gruppen …** Gruppen anlegen und Geräte zuordnen, z. B. „Decke“ oder „Fackeln“.

## Gut zu wissen
- FREMDE GERÄTE: Geliehene WLED-Geräte werden nie von selbst umgestellt, nur einzeln im Reiter **WLED** des Geräts.
- STROM: Grenze pro Gerät (Standard 4 A) und pro Netzteil (80 % der Nennleistung). Die Helligkeit wird dann gleichmäßig gesenkt.
- AUSFALL: Ohne Daten hält WLED 10 s das letzte Bild (Neustart, Update), danach das Ausfall-Grundlicht (Preset 250, 15 % oder „Dunkel“).
- VERZÖGERUNG: Warnung bei WLAN-Signal unter 50 % und beim D1 Mini bei einem Datenpin außer GPIO2 (D4) oder GPIO3 (RX).

# Ausführlich

## Tab Geräte
Links steht eine Zeile pro Gerät mit Status-Punkt, Strom gegen Grenze und Live-Bild, Segmente eingerückt. Darüber die Übersicht, etwa „3/3 online“, und der Filter **Mit Hinweis**. Hat ein Gerät ein Problem (offline, schwaches WLAN, oft begrenzt), steht der Hinweis direkt in der Zeile. Darunter folgen **Gerät hinzufügen …** und die Werkzeuge **Für alle Geräte**: Netz & Suche, WLED-Einrichtung, Strom & Netzteile, Farbabgleich sowie Typen & Ausgabe. Was gerade gewählt ist, erscheint rechts. Am Handy steht es unter der Liste.

## Ein Gerät
Oben stehen Name, Adresse, **In WLED öffnen**, **Blinken**, **Neu starten** (startet WLED auf dem Gerät neu, z. B. wenn es hängt; die Lampen sind ein paar Sekunden dunkel, bei einem Segment startet das ganze Gerät), der Haken **aktiv** und Entfernen. Darunter vier Reiter:

- **Status**: Strom, WLAN, LEDs und Latenz, das Live-Bild, Hinweise mit Knopf zum Beheben, Netzteil, Gruppen, Lage im Raum und Typ.
- **Programm**: alles, was das Programm über das Gerät weiß: ID, Anzeigename, IP, Pixelanzahl, Typ, Netzteil, Stromgrenze, Helligkeitsgrenze, Gruppen und der Farbabgleich dieses Geräts. Gespeichert wird beim Verlassen eines Felds. Beim Umbenennen der ID ziehen Segmente mit, Szenen mit der alten ID nicht.
- **Segmente**: siehe unten.
- **WLED**: oben die Soll-Werte des Programms mit „auf dem Gerät“ und „Soll“, darunter die ganze WLED-Konfiguration.

## Für alle Geräte
- **Netz & Suche**: Suchen (mDNS), Netz scannen, Geräte von Hand hinzufügen und **Latenz messen**. Die gemessene Latenz steht danach auch im Status jedes Geräts.
- **WLED-Einrichtung**: die Soll-Werte für alle Geräte (Realtime-Timeout, Ausfall-Licht, Farbe, Helligkeit, Preset-Platz) und eine Tabelle mit dem Stand auf jedem Gerät. **Anwenden** richtet ein Gerät ein, **Alle eigenen einrichten** alle eigenen. Wird das Ausfall-Licht geschrieben, zeigt das Gerät es dabei ein bis zwei Sekunden. Fremde Geräte gehen nur einzeln. Feste IP bleibt Handarbeit am Router.
- **Strom & Netzteile**: Netzteile mit Live-Last, welches Gerät an welchem hängt, und die Strom-Grundwerte.
- **Farbabgleich**: alle Geräte zeigen dieselbe Testfarbe, pro Gerät die Kanäle absenken, bis alle gleich aussehen.
- **Typen & Ausgabe**: Gerätetypen mit Standardwerten, Namensschema, Bildrate, Gamma und Statusabfrage.

## WLED-Konfiguration
Im Reiter **WLED** steht die ganze WLED-Konfiguration des Geräts, direkt vom Gerät gelesen. Die wichtigen Einstellungen sind erklärte Felder: Name, LED-Zahl, Daten-Pin, Farbreihenfolge, Strombegrenzung, was beim Einschalten passiert, Realtime-Timeout, Gamma, Übergang, WLAN-Schlafmodus. Unter **Alle Einstellungen (Rohdaten)** steht alles andere als WLED-JSON und lässt sich ebenfalls ändern. Geänderte Felder werden bernsteinfarben, erst **Schreiben** schickt sie ans Gerät. Betrifft eine Änderung LEDs, WLAN oder den mDNS-Namen, startet das Gerät danach von selbst neu.

**Sichern** speichert Konfiguration und Presets als Datei. **Wiederherstellen …** schreibt die Konfiguration aus so einer Datei zurück. WLAN und Netzwerk bleiben dabei immer unverändert, damit sich das Gerät nicht aussperrt. **Auf andere übertragen …** kopiert gewählte Teile (Realtime, Beim Einschalten, Licht, Strombegrenzung, WLAN-Schlafmodus) auf andere Geräte. Pins, LED-Zahl und Name bleiben dabei gerätespezifisch.

## Eigene und fremde Geräte
Hostnamen nach Namensschema (z. B. `adegan-101`) bekommen Typ und Standardwerte automatisch. Fremde Geräte übernehmen Name, Pixelanzahl und Stromgrenze aus WLED und laufen „ohne Typ“. Gerätetypen legst du unter **Für alle Geräte → Typen & Ausgabe** an.

## Segmente
Im Reiter **Segmente** legst du Bereiche an („von LED“, „bis LED“, ab 1 gezählt wie in WLED) oder übernimmst sie aus WLED. Erst **Speichern** übernimmt sie, weil die Bereiche zusammen passen müssen. Jedes Segment heißt `<Gerät>.<Nr>` und taucht überall wie ein eigenes Gerät auf: im Raum, in Gruppen, als Ziel. Die Stromgrenze gilt für alle Segmente eines Geräts zusammen. LEDs ohne Segment bleiben dunkel.

## Tab Raum
Oben wählst du Draufsicht, Wand oder 3D. Der Knopf ganz rechts blendet die Werkzeuge ein und aus. Unter **Montage**:

- **Wand**: Abstand vom linken Wandende, Höhe, Winkel und welches Ende Pixel 1 ist.
- **Decke / Boden**: Lage in der Draufsicht, Drehung und Abstand, z. B. für hängende Töpfe.
- **Frei**: Position und alle drei Drehwinkel als Zahlen.

In der Wandansicht ändert das Mausrad den Winkel, ein Ring markiert Pixel 1. Die Wände heißen im Uhrzeigersinn Wand 1 (oben) bis Wand 4 (links). Raummaße und eigene Wandnamen stehen im Tab **System** unter **Raum**.

## Gruppen
Ein Gerät darf in mehreren Gruppen sein. Gruppen sind Ziele für Szenen, Effekte und Playlists, und in der Live-Ansicht lassen sie sich an- und ausschalten. Beim Umbenennen ziehen Szenen mit.
