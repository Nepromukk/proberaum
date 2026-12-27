# System-Seite (Editor, Tab „System“): Abweichungen vom Master

Leitfrage: Was betrifft das ganze Programm, und wo finde ich eine Einstellung, wenn ich nicht weiß, wo sie steht?
Seit v0.38.0 statt des Tabs „Einstellungen“. Farben, Schrift, Fingergrößen wie in `MASTER.md`. Styles in `static/system.css` (`sys-`),
Logik in `static/js/settings.js`.

## Aufbau (breit)

Zwei Spalten: links die **Abschnitte** (`.sys-nav`, 210 px, sticky), rechts Suche und Abschnitte untereinander.

- **Abschnitte links**: Knöpfe springen zum Abschnitt; der Abschnitt, der gerade unter der Kopfzeile steht, ist markiert
  (`aria-current`, Akzentstrich links).
- **Suche** oben (`#sysSearch`, 44 px hoch, Schrift 16 px): findet Beschriftungen und Überschriften in System, Audio (alle Schritte),
  MIDI und den Geräte-Werkzeugen (Netz & Suche, WLED-Einrichtung, Strom & Netzteile, Farbabgleich, Typen & Ausgabe).
  Mitgesucht werden Tooltips, Hinweise unter Feldern und die Suchwörter eines Abschnitts (`data-sys-keys`), Groß/klein und Umlaute egal.
  Treffer (`.sys-hit`, höchstens 12): Name fett mit markiertem Suchwort, darunter der Weg („Geräte › Typen & Ausgabe › Ausgabe an die Geräte“).
  Antippen oder Enter springt hin: Tab öffnen, Audio-Schritt bzw. Geräte-Werkzeug wählen, Stelle mittig zeigen und kurz aufleuchten lassen
  (`.gx-flash`), mit Maus/Tastatur auch das Feld fokussieren. Pfeil runter geht in die Trefferliste, Escape leert die Suche.
  Ausgeblendete Felder (z. B. ASIO außerhalb von Windows) werden nicht gefunden.
- **Raum**: Breite, Tiefe, Höhe, vier Wandnamen.
- **Live-Knöpfe**: welcher Effekt beim Strobo-Knopf der Live-Ansicht läuft.
- **Anzeige**: Bildrate der Vorschau, Haken „3D-Vorschau in diesem Browser“ (gleich mit dem Schalter oben).
- **Daten & GitHub**: Git-Status als Badge, Datenordner (Mono, bricht überall um), Haken „Beim Beenden in Git sichern“ und
  „… und zu GitHub hochladen“, beide mit Marke `dieser Rechner` (`.tag-pc`), weil sie in `local-settings.json` landen.
- **Party-Player**: ein Knopf „Für Party packen“ lädt die Datei herunter. Darunter steht (`role="status"`), was drin ist und was
  nicht mitkam. Kein Dialog, keine Auswahl: gepackt wird immer alles.
- **Zugang**: PIN-Status als Badge, PIN setzen, PIN entfernen, Abmelden.
- **Programm**: Version, Update suchen, Neuigkeiten, Handy verbinden, Hilfe „Updates und Daten“ (dieselben Knöpfe wie oben rechts).
- **In anderen Tabs** (`.sys-links`): „Nur auf diesem Rechner“ (Audio › Eingang, MIDI › Anschlüsse) und „Für alle Geräte“
  (Ausgabe, Typen, Strom, Ausfall-Licht). Jede Zeile mit Ziel ist ein Knopf (`data-sys-jump` = Element-ID) und springt wie ein Suchtreffer.

Alles speichert sofort beim Verlassen eines Felds. Ein alter Link auf `#einstellungen` öffnet diesen Tab.

## Schmal (bis 900 px)

Eine Spalte: Abschnitte als umbrechende Knopfreihe über der Suche (Markierung unten statt links), nicht sticky.
Bis 560 px stehen die Wegweiser-Zeilen zweizeilig (Text, darunter das Ziel). Touch: Abschnitte, Treffer und Wegweiser mindestens 44 px hoch.
