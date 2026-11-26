# Live-Ansicht (`/live`): Abweichungen vom Master

Für den DJ am Pult: dunkler Raum, Handy oder Tablet, oft nur ein kurzer Blick, Daumenbedienung.
Erzeugt mit `search.py … --page live --density 4`, dann angepasst. Alles andere wie in `MASTER.md`.

## Farben

- Hintergrund reines Schwarz `#000000` (OLED leuchtet dann nicht, blendet im dunklen Raum nicht).
- Text etwas dunkler: `#d9d3dd` (14,3:1), gedämpft `#9b93a3` (7,1:1). Weniger Weiß = weniger Blendung.
- Szenen-Kacheln nehmen die Farbe der Szene (`--c`) für Rand, Glühen und aktive Füllung. Text bleibt hell.
- Flash weiß hinterlegt nur solange gedrückt, Strobo in der Szenenfarbe des Strobo-Knopfs (`--strobe` = Akzent).

## Abstände und Größen (Dichte 4)

- Szenen-Kacheln mindestens 88 px hoch, Lücke 12 px. Handy 2 Spalten, Tablet 3–4, breit auto.
- Halten-Knöpfe (Flash, Strobo) und Blackout mindestens 64 px hoch, Daumenreichweite: unten.
- Master-Regler mindestens 48 px hoch (großer Griff).
- Die Leiste unten ist fest und hält Abstand zur Home-Leiste (`env(safe-area-inset-bottom)`).

## Verhalten

- Halten-Knöpfe: wirken nur solange der Finger drauf ist. Mehrere Finger gleichzeitig gehen.
  Der Browser wiederholt „an“ alle 0,4 s, der Server schaltet nach 1,2 s ohne Nachricht selbst ab (WLAN weg).
- Kein Hover nötig, keine Gesten ohne Knopf. Tastatur: `F` Flash, `S` Strobo (halten), `B` Blackout, `T` Tap, `1`–`9` Szenen.
- Zustände doppelt anzeigen: Blackout an = rote Füllung plus Text „Blackout an“, aktive Szene = Füllung plus Haken.
- Beat-Anzeige: 4 Felder, die Eins weiß. Unter reduzierter Bewegung kein Glühen, nur Wechsel.
- Keine Live-Regionen für Zahlen (BPM ändert sich ständig).
