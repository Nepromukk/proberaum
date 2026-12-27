# Neuigkeiten

Was sich in der Lichtsteuerung geändert hat, neueste zuerst. Der Editor zeigt diese Datei nach einem Update einmal als Fenster „Neuigkeiten“, danach jederzeit oben rechts unter „⋯ › Neuigkeiten“.

<!--
Pflege: Mit jeder Änderung oben im neuesten Abschnitt einen Punkt ergänzen (neuer Tag = neuer Abschnitt).
Version: steht in lichtsteuerung/__init__.py (__version__) und am Ende der obersten Überschrift, beide gleich.
Neue Funktionen = zweite Zahl hoch (0.3.0), Fehlerkorrekturen und Anpassungen an Funktionen = dritte Zahl (0.3.1). 1.0 entscheidet Jan.
Aufbau: „## <Datum> – <kurze Überschrift> · v<Version>“, darunter „### <Bereich>“ und Punkte „- **Was:** Erklärung“.
Alltagssprache, kein Code. Jeder neue oder geänderte Punkt erscheint im Fenster als „neu“.
-->

## 27. Dezember 2026 – Aufgeräumte Kopfzeile: alles in einer Zeile · v0.60.0

### Kopfzeile
- **Eine Zeile statt drei:** Die Leiste oben im Editor ist jetzt auf jedem Bildschirm nur noch eine Zeile hoch. Auf dem Laptop bleiben dadurch rund 100 Pixel mehr für Effekte, Raum und Playlists.
- **Reiter als Symbole:** Nur der offene Reiter zeigt seinen Namen, die anderen zeigen ihn beim Draufzeigen mit der Maus. Auf Tablet und Handy gibt es dafür eine Liste zum Aufklappen, mit Symbol und Namen.
- **Knopf „⋯“ ganz rechts:** Hier steht alles, was man selten braucht: 3D-Vorschau, Hilfe, Handy verbinden, Wunschliste, Neuigkeiten, Update, Neu starten und Beenden. Wartet ein Update, steht eine blaue Zahl am Knopf.
- **Punkt links:** Grün heißt, alles läuft. Kommt der Rechner nicht hinterher, wird der Punkt gelb und der Wert steht daneben. Ein Klick zeigt Verbindung, Bildrate, Prozessor und Adresse.
- **Tempo und Tap sind ein Knopf:** Zahl, Taktlicht und Antippen an einer Stelle. Die Taste T geht weiter überall.
- **Ausgabe mit Lämpchen:** Grün heißt, die Lampen bekommen Licht. Auf Tablet und Handy steht die Ausgabe unter „⋯“, und der Knopf wird gelb, solange sie aus ist.

### Tablet und Handy
- **Blackout auf dem Tablet:** Hochkant war der Knopf am rechten Rand abgeschnitten. Er ist jetzt immer ganz zu sehen.
- **Master am Handy:** Der Regler war auf null Breite zusammengeschoben und lässt sich wieder bedienen.
- **Effekte am Handy:** Der Knopf „⋯“ über dem Effekt lag neben dem Bildschirm und ist wieder da.

## 27. Dezember 2026 – Tab „Meldungen“: alle Fehler zum Nachlesen · v0.58.0

### Meldungen
- **Neuer Tab „Meldungen“:** Alles, was sonst nur kurz unten erscheint, steht jetzt hier zum Nachlesen, neueste oben, mit Uhrzeit und Stelle im Programm: Fehler aus Editor und Live-Ansicht, Hinweise beim Import und was das Programm im Hintergrund meldet, zum Beispiel eine verschwundene Soundkarte. Die Liste bleibt auch nach einem Neustart erhalten.
- **Zähler am Tab:** Zeigt, wie viele Meldungen du noch nicht gesehen hast. Rot heißt, ein Fehler ist dabei, Bernstein heißt, es sind nur Hinweise.
- **Kopieren:** Eine Meldung oder die ganze Liste geht mit einem Klick in die Zwischenablage, mit den technischen Details, zum Beispiel für einen KI-Chat.
- **Direkt hin:** Fehlermeldungen unten am Bildschirm haben einen Knopf „Meldungen“.

### Effekte
- **Korrekturen bleiben stehen:** Was beim Übernehmen einer KI-Antwort geändert wurde, verschwand sofort wieder. Es bleibt jetzt unter der Vorschau, bis du speicherst oder einen anderen Effekt öffnest, und steht zusätzlich unter „Meldungen“.
- **Presets in der KI-Antwort:** Enthält der eingefügte Text Presets, sagt der Hinweis jetzt klar, dass sie nur beim Import als Datei mitkommen.

## 27. Dezember 2026 – Röhren gleich, gespiegelt, versetzt oder als eine lange · v0.57.0

### Effekte
- **Mehrere Geräte:** Bei jedem Effekt steht oben jetzt, wie er sich auf die Röhren verteilt. **Normal** ist wie bisher. **Gleich** zeigt überall genau dasselbe Bild, **Gespiegelt** dreht jede zweite Röhre um, bei **Versetzt** ist jede Röhre an einer anderen Stelle im Ablauf, und **Ein langes** lässt den Effekt hintereinander über alle laufen, als wären sie ein Gerät.
- **Versatz:** Der Regler sagt, wie weit die Röhren auseinander sind, von „wandert von Röhre zu Röhre“ bis „alle deutlich verschieden“. Der Takt bleibt dabei heil: Was auf dem Beat liegt, bleibt auf dem Beat, und Kick, Drop und Pegel wirken überall gleichzeitig.
- **Reihenfolge der Geräte:** Sie kommt von selbst aus dem Tab Raum. Über „Reihenfolge …“ kannst du sie ändern und einzelne Röhren umdrehen, das gilt dann für alle Effekte.
- **Presets und KI:** Ein Preset kann eine andere Einstellung haben als sein Effekt, und der Prompt für den KI-Chat kennt sie auch.
- **Mehrere Rechner:** Bitte alle auf diese Version bringen. Ältere Versionen können Effekte mit der neuen Einstellung nicht lesen.

## 27. Dezember 2026 – Startet ohne Warten auf das Netz · v0.56.1

### Start
- **Kein Warten mehr beim Starten:** Das Programm fragte beim Start nach dem Namen des Rechners im Netz, obwohl es ihn nicht braucht. Unter macOS konnte das über eine Minute dauern. Die Frage ist weg.

## 27. Dezember 2026 – Update-Knopf auch unter Linux und macOS · v0.56.0

### Update
- **Update-Knopf unter Linux und macOS:** Der Pfeil nach unten oben rechts aktualisiert jetzt auch dort, genau wie unter Windows: erst „Update laden“, das Licht läuft weiter, dann „Jetzt neu starten“. Das Programm startet im selben Terminal bzw. im Autostart-Dienst wieder. Beim ersten Mal muss `install-unix.sh` noch einmal laufen, danach reicht der Knopf.
- **Klappt etwas nicht:** Unter Linux und macOS startet dann die alte Version wieder, und der Grund steht mit Protokoll direkt im Update-Dialog.
- **Neues Python im System:** Hat Linux inzwischen ein neueres Python bekommen (zum Beispiel unter CachyOS), richtet das Update die Python-Umgebung gleich mit neu ein.

### Installation
- **`install-unix.sh` nochmal ausführen:** Das Skript sichert vorher deine Daten. Haben GitHub und dieser Rechner dieselbe Stelle geändert, gewinnt dieser Rechner, wie beim Update unter Windows.

## 26. Dezember 2026 – Effekte direkt per MIDI-Controller starten · v0.55.0

### MIDI
- **Effekt auf eine Taste legen:** In der Funktionsliste stehen unter „Effekte“ jetzt alle Effekte der Bibliothek, sortiert nach deinen Ordnern. Einmal drücken startet den Effekt, nochmal drücken beendet ihn, genau wie in der Live-Ansicht. Sind dort Gruppen als Ziel gewählt, gilt das auch für den Controller.
- **Taste leuchtet mit:** Solange der Effekt läuft, leuchtet sein Pad am Controller, auch wenn er am Handy oder aus einer Playlist gestartet wurde.
- **Mehrere nacheinander:** Die Liste merkt sich nach dem Zuordnen, wo du warst.

## 26. Dezember 2026 – Szenen sind raus · v0.54.0

### Aufgeräumt
- **Keine Szenen mehr:** Der Tab Szenen im Editor und der Reiter Szenen in der Live-Ansicht sind weg, samt den Effekt-Pads, die zu einer Szene gehörten. Licht schaltest du direkt über Effekte und Playlists. Raumlicht, Stopp und Blackout gehen wie bisher.
- **Deine Daten bleiben:** Die alten Szenen-Dateien liegen weiter im Ordner `daten/scenes`, das Programm liest sie nur nicht mehr. Beim Import einer alten Szene steht das als Hinweis dabei.

### Live-Ansicht
- **Startet mit den Effekten:** Unten sind es jetzt vier Reiter: Effekte, Playlist, Pads und Mehr. Die Pads zeigen alle Effekte oder nur die musikreaktiven.
- **Pads mit vielen Effekten:** Passt die Bibliothek nicht auf den Bildschirm, lässt sie sich scrollen, ohne dabei etwas auszulösen. Blackout, Freeze, Flash, Strobo, Tap und Stopp bleiben unten stehen.
- **Fader passend zum Effekt:** Unter „Mehr“ erscheinen die Fader jetzt, sobald irgendein laufender Effekt sie nutzt, auch aus einer Playlist. Die Tasten 1–9 sind frei.

### MIDI
- **Ohne Szenen:** Zuordnungen auf Szenen und Effekt-Pads und die Noten beim Szenenwechsel fallen weg. Alle anderen Zuordnungen bleiben.

## 26. Dezember 2026 – Ordner auch in der Live-Ansicht auf- und zuklappen · v0.53.0

### Live-Ansicht
- **Ordner zum Auf- und Zuklappen:** Im Reiter Effekte ist jeder Ordner jetzt eine Zeile mit der Zahl seiner Effekte. Beim Öffnen sind alle zu, ein Tipp klappt auf. Das bleibt so, bis die Seite neu geladen wird. Effekte ohne Ordner stehen weiter direkt da.
- **Läuft gerade:** Steckt ein laufender Effekt in einem Ordner, steht „läuft“ in dessen Zeile, auch wenn er zu ist.
- **Suche:** Sie klappt Ordner mit Treffern von selbst auf.

## 26. Dezember 2026 – Mehr Platz beim Bearbeiten, Adresse im Blick, Ordner zu · v0.52.0

### Effekte
- **Kopf scrollt mit weg:** Der Kasten mit Einfach/Profi, Effektname, Preset, Helligkeit und Tempo bleibt beim Scrollen nicht mehr stehen. Der Platz gehört dann den Ebenen. Ist etwas geändert, schwebt „Speichern“ unten in der Editor-Spalte, bis der Kopf wieder zu sehen ist.
- **Stapel ganz zu sehen:** Die Liste der Ebenen links bleibt weiter stehen und wird nicht mehr vom Kopf verdeckt. Passt sie nicht auf den Bildschirm, lässt sie sich für sich scrollen.
- **Ordner sind erst einmal zu:** In der Bibliothek sind beim Öffnen alle Ordner zugeklappt, auch die von KI-Playlists. Was du aufklappst, bleibt offen, bis die Seite neu geladen wird. Die Suche und die Schlagwörter öffnen Ordner mit Treffern weiterhin von selbst.

### Überall
- **Adresse im Netz:** Unter der Versionsnummer steht jetzt, unter welcher Adresse die Lichtsteuerung im WLAN zu erreichen ist, im Editor und in der Live-Ansicht. Am Handy steht sie ganz unten auf der Seite. Wechselt der Rechner das Netz, zieht die Anzeige nach spätestens einer halben Minute nach.

## 26. Dezember 2026 – Ausfall-Grundlicht speichert auch im laufenden Betrieb · v0.51.1

### Geräte
- **Speichern klappt wieder:** Das Ausfall-Grundlicht ließ sich nicht ändern, solange das Programm Bilder an die Lampen schickt, denn WLED speichert dann nicht. „Anwenden“ hält die Bilder jetzt für dieses Gerät kurz an. Es zeigt dabei ein bis zwei Sekunden das Grundlicht und macht danach normal weiter.
- **Mehr zu sehen:** Unter „auf dem Gerät“ stehen jetzt auch Farbe und Helligkeit des gespeicherten Grundlichts, nicht nur der Name.
- **Ausgeschaltetes WLED fällt auf:** Ist ein Gerät in WLED selbst ausgeschaltet oder steht es auf etwas anderem, käme beim Ausfall nicht das Grundlicht. Das steht jetzt in der Tabelle, „Anwenden“ behebt es.

## 19. Dezember 2026 – Effekte als Datei exportieren, auch vom Handy · v0.51.0

### Bibliothek
- **Einen Effekt exportieren:** Im Effekt-Editor lädt ⋯ › „Als Datei exportieren“ den gespeicherten Effekt als Datei herunter. Das klappt von jedem Gerät, das im Browser auf die Lichtsteuerung zugreift, also auch vom Handy oder einem anderen Rechner.
- **Viele auf einmal:** Der neue Pfeil nach unten neben dem Suchfeld der Bibliothek lädt eine ZIP-Datei: die ganze Bibliothek, einen Ordner oder nur die Treffer der Suche. Die Ordner stecken als Unterordner im ZIP.
- **Presets kommen mit:** In der Datei stehen auch die Presets des Effekts. Der Import liest sie wieder ein, auf einem anderen Rechner genauso. Passt ein Preset nicht zum Effekt, fehlt nur dieses, mit Hinweis.

## 19. Dezember 2026 – Weniger Last durch die Effekt-Vorschau · v0.50.1

### Leistung
- **Vorschau im Editor sparsamer:** Ist ein Effekt im Editor offen, rechnet das Programm seine Vorschau nur noch so oft, wie der Browser sie anzeigt (meist 20-mal pro Sekunde), statt in jedem Bild für die Lampen. Ist die 3D-Vorschau aus oder der Tab versteckt, rechnet es sie gar nicht. Mit offenem Effekt sinkt die Rechenzeit pro Bild so etwa auf die Hälfte.
- **Woran es hakt:** Der Hinweis an der fps-Zahl zeigt jetzt, wie viel das Programm pro Bild selbst rechnet und wie viel es wartet. Fällt die Bildrate, steht dort, ob das Programm zu viel rechnet oder von einem anderen Programm ausgebremst wird.

## 19. Dezember 2026 – Auslastung des Rechners im Blick · v0.50.0

### Oben in der Leiste
- **CPU-Anzeige neben der Bildrate:** Oben steht jetzt, wie stark der Prozessor des Rechners gerade ausgelastet ist. Fährt man mit der Maus darüber, steht da auch, wie viel davon auf die Lichtsteuerung selbst entfällt und wie voll der Arbeitsspeicher ist (gesamt und für das Programm).
- **Kostet fast nichts:** Die Werte werden nur einmal pro Sekunde im Hintergrund abgefragt, das merkt die Lichtausgabe nicht. Ist der Rechner einige Sekunden fast voll ausgelastet, wird die Anzeige gelb.
- **Neues Paket:** Für die Gesamtwerte braucht das Programm das Paket psutil. „Update laden“ installiert es von selbst. Fehlt es, steht oben nur ein Strich, und beim Drüberfahren sieht man den Anteil der Lichtsteuerung.

## 19. Dezember 2026 – Viele Dateien auf einmal importieren · v0.49.0

### Bibliothek
- **Mehrere Dateien importieren:** Neuer Knopf „Import“ bei Effekte, Playlists und Szenen. Man kann viele Dateien auf einmal auswählen oder einfach ins Editor-Fenster ziehen. Es gehen einzelne Dateien, Dateien mit einer ganzen Liste, ZIP-Archive und auch kopierte KI-Antworten als Textdatei.
- **Art wird erkannt:** Ob Effekt, Playlist, Szene oder Band-Profil, sieht das Programm am Inhalt. Vor dem Speichern zeigt ein Fenster, was gefunden wurde und was nicht lesbar ist.
- **Gleicher Name:** Gibt es einen Namen schon, fragt das Fenster nach: als Kopie mit Nummer im Namen, den vorhandenen ersetzen oder überspringen.
- **Passt zusammen:** Kommen eine Playlist und ihre Effekte im selben Import, zeigt die Playlist danach auf die neu gespeicherten Effekte. Mehrere neue Effekte landen gemeinsam in einem Ordner „Import <Datum>“.
- **Übersicht am Ende:** Danach steht kurz da, was neu ist, was ersetzt oder übersprungen wurde und was warum nicht ging.

## 19. Dezember 2026 – Formeln drehen auf Schläge um · v0.48.0

### Effekte
- **Richtung wechseln bei Formeln:** Formel-Ebenen haben jetzt dieselben Felder „Richtung wechseln“ wie die Lauflichter. Auf einen Schlag läuft die Zeit der Formel rückwärts weiter, beim nächsten wieder vorwärts. Das Muster springt dabei nicht, auch mit Takt-Sync bleibt es im Takt. Effekte ohne diese Einstellung laufen wie bisher.

## 19. Dezember 2026 – Schneller auf schwachen Rechnern · v0.47.0

### Leistung
- **Flüssiger auf schwachen Rechnern:** Das Programm rechnet die Bilder für die Lampen jetzt auch dann im Takt, wenn nebenbei die Musik ausgewertet wird. Vorher haben sich beide auf langsamen Laptops gegenseitig ausgebremst, sodass aus 30 Bildern pro Sekunde nur 6 wurden.
- **Musik-Auswertung sparsamer:** Die Auswertung der Frequenzbänder braucht nur noch etwa ein Drittel der Rechenzeit, mit genau denselben Ergebnissen.
- **3D-Vorschau aus:** Ist der Schalter „3D-Vorschau“ aus, verschwinden die Vorschau-Fenster in Effekte und Szenen ganz und werden nicht mehr gezeichnet. Stattdessen steht dort ein Knopf „Einschalten“. Die Raumansicht zum Platzieren der Geräte bleibt.
- **Tab im Hintergrund:** Ist der Editor-Tab nicht zu sehen, schickt das Programm ihm keine Vorschaubilder mehr. Beim Zurückwechseln geht es sofort weiter.
- **Bildrate oben:** Die Anzeige „fps“ zählt die Bilder, die das Programm für die Lampen rechnet (nicht die des Browsers). Bleibt sie einige Sekunden deutlich unter dem Soll, wird sie gelb, und der Hinweis beim Darüberfahren nennt Rechenzeit und Tipps.

## 19. Dezember 2026 – Geräte einzeln neu starten · v0.46.0

### Geräte
- **Neu starten:** Oben im Geräte-Inspektor startet ein Knopf WLED auf dem gewählten Gerät neu, etwa wenn es hängt. Nach einer Rückfrage sind seine Lampen ein paar Sekunden dunkel, danach verbindet sich das Programm von selbst wieder. Bei einem Segment startet das ganze Gerät.

## 19. Dezember 2026 – Effekte beenden, Knopf Raumlicht · v0.45.0

### Live
- **Nochmal tippen = aus:** Ein laufender Effekt in der Live-Ansicht (Reiter Effekte und Pads) endet, wenn du ihn nochmal antippst. Darunter läuft wieder, was vorher lief, zum Beispiel die Szene. Mit gewähltem Ziel endet er nur dort.
- **Effekt-Pads:** Auch Pads mit „Setzen“ leuchten jetzt, solange sie laufen, und gehen mit einem zweiten Tipp wieder aus.
- **Stopp:** Neuer Knopf in der Not-Leiste und bei den Funktions-Pads (Taste X). Er beendet alles, was läuft: Szene, Pads, Effekte, Playlist und Raumlicht. Die Lampen blenden in einer Sekunde aus.
- **Raumlicht:** Neuer Knopf oben in der Mitte, in der Live-Ansicht und im Editor (Taste R). Er blendet weich auf ruhiges, warmes Licht ohne Flackern. Nochmal tippen holt Szene und Pads von vorher zurück. Der Effekt heißt „Raumlicht“ und lässt sich wie jeder andere anpassen, unter System › Live-Knöpfe kannst du auch einen anderen wählen.
- **Handy mit PIN:** Effekt-Pads, Stopp und Raumlicht gehen auch auf Handys, wenn für den Editor eine PIN gesetzt ist.
- **Master am Handy:** Der Schieber rutschte unter die Prozentzahl. Behoben.

### Effekte
- **Läuft gerade:** Neben jedem laufenden Effekt beendet ein Quadrat genau diesen, darunter „Alle stoppen“.
- **Stopp neben „Live schalten“:** nimmt, was auf dem gewählten Ziel läuft, wieder von den Lampen und beendet „Live bearbeiten“.

### MIDI
- **Neue Funktionen:** „Raumlicht an/aus“ (Pad leuchtet mit) und „Alle Effekte stoppen“ lassen sich auf Controller-Tasten legen.

## 19. Dezember 2026 – Lauflichter drehen auf die Kick um · v0.44.0

### Effekte
- **Richtung wechseln bei:** Lauflicht, Theater, Meteor, Scanner und Pendel können auf einen Schlag (Kick, Snare, Beat, Drop oder einen Pegel wie Bass mit Schwelle) die Laufrichtung umdrehen und beim nächsten Schlag wieder zurück. Das Licht springt dabei nicht, der Schweif läuft über den alten Weg mit um. Takt-Sync bleibt im Takt.
- **Mal kurz, mal lang:** Mit „Wahrscheinlichkeit“ drehen nur manche Schläge um, „Mindestabstand“ verhindert Zappeln bei schnellen Kicks, „Zurück nach“ holt das Licht nach einer zufälligen Strecke von selbst zurück.
- **KI:** Die KI kennt die neuen Felder und kann sie in Effekten einsetzen.

## 19. Dezember 2026 – Soundkarte öffnet wieder per Klick · v0.43.2

### Audio
- **Eingang öffnen:** Unter Windows scheiterte das Öffnen eines Eingangs per Klick oft, obwohl Windows die Karte hörte. Je nach Treiber kam „Invalid device“, „Unanticipated host error“ (mit einem WDM-KS-Text) oder bei ASIO „Failed to load ASIO driver“. Das Programm hat die Karte aus wechselnden Hintergrund-Threads geöffnet, Windows verlangt dafür aber immer denselben. Jetzt laufen Einlesen, Öffnen, Starten und Schließen alle in einem festen Audio-Thread, auch nach ↻ und beim Wiederverbinden.
- **Verständlichere Meldung:** Klappt das Öffnen trotzdem nicht, nennt die Meldung das Gerät und die Antwort von Windows bzw. vom ASIO-Treiber, oft mit dem nächsten Schritt (z. B. Mikrofon-Zugriff in den Windows-Einstellungen erlauben, anderes Programm belegt die Karte). Alte, unpassende Treibertexte werden nicht mehr angehängt.

## 18. Dezember 2026 – Start trotz kaputter Einstellungsdatei · v0.43.1

### Programm
- **Kaputte Rechner-Einstellungen:** War `local-settings.json` beschädigt (zum Beispiel leer nach einem Absturz von Windows), brach der Start mit „kein gültiges JSON“ ab. Jetzt legt das Programm die Datei beiseite, startet mit der Sicherungskopie oder mit Standardwerten und sagt oben im Editor, was passiert ist.
- **Sicherungskopie:** Die Einstellungen für diesen Rechner liegen jetzt doppelt im Datenordner, damit beim nächsten Mal Soundkarte und Port erhalten bleiben.
- **Sicheres Speichern:** Alle Dateien im Datenordner werden vor dem Ersetzen fest auf die Platte geschrieben. Nach einem Absturz oder Stromausfall steht die alte oder die neue Fassung da, keine leere Datei.

## 18. Dezember 2026 – Soundkarte umstecken, Neustart-Knopf · v0.43.0

### Audio
- **Soundkarte ausstecken:** Kommt vom Eingang nichts mehr an, schaltet das Programm ihn sauber ab. Die Lichter bleiben nicht mehr auf dem letzten Pegel hängen, die Taktuhr läuft weiter. Oben steht „Eingang weg“.
- **Wieder einstecken:** Das Programm sucht die Karte alle paar Sekunden und verbindet sich von selbst, sobald sie wieder da ist. Auch an einer anderen USB-Buchse, wo Windows sie umbenennt („2- …“).
- **Ausgabe einer Datei:** Wird die Karte beim Abspielen gezogen, läuft die Datei stumm im Takt weiter und der Ton kommt zurück, sobald die Karte wieder steckt.
- **Knopf ↻ neben Eingang und Ausgabe:** liest die Geräte sofort neu ein, z. B. für eine frisch angesteckte Karte. Ein laufender Eingang wird dafür kurz neu geöffnet.
- **Fehlermeldung beim Öffnen:** Stand beim Laden der Seite der Tab Audio offen, kam manchmal „can't access property settings …“. Behoben.
- **Gerät nicht da:** Steckt die gewählte Karte gerade nicht, steht sie als „nicht gefunden“ in der Auswahl statt „Standard“.

### Programm
- **Neu starten:** Neuer Knopf mit Kreispfeil links neben dem Ein/Aus-Knopf. Sichert die Daten und startet das Programm frisch (im selben Fenster bzw. per Autostart), die Seite lädt danach von selbst neu. Das Licht ist dabei ein paar Sekunden aus.

## 17. Dezember 2026 – Update ohne lange Licht-Pause · v0.42.0

### Update
- **Erst laden, dann neu starten:** Der Update-Knopf holt die neue Version jetzt mit **Update laden** im Hintergrund, das Licht läuft dabei weiter. Neu gestartet wird erst, wenn du **Jetzt neu starten** drückst, zum Beispiel zwischen zwei Songs.
- **Kurze Pause:** Beim Neustart sind die Lampen nur noch etwa 5 bis 10 Sekunden ohne Bild statt einer halben Minute oder länger. Deine Daten werden vorher wie gewohnt gesichert.
- **Neue Pakete:** Bringt ein Update neue Pakete mit, werden sie schon beim Laden installiert. Muss ein vorhandenes Paket erneuert werden, sagt der Dialog vorher, dass die Pause diesmal länger dauert.

## 16. Dezember 2026 – Effekt-Editor: Großansicht mit X/Y-Pad · v0.41.0

### Effekte
- **Großansicht:** Der Knopf mit den vier Ecken neben „3D | Draufsicht | Pixel“ zeigt die Vorschau bildschirmfüllend. Die Regler einer Ebene (oder Helligkeit und Tempo des ganzen Effekts) liegen halbdurchsichtig darüber. Esc schließt.
- **X/Y-Pad:** In der Großansicht stellt ein Feld zwei Regler gleichzeitig mit einem Finger, z. B. Wellen nach rechts und Tempo nach oben. Welche zwei, wählst du darüber. Mit „Live bearbeiten“ siehst du es sofort auf den Lampen.

## 16. Dezember 2026 – Effekt-Editor: Formbilder mit Griffen · v0.40.0

### Effekte
- **Formbild:** Welle, Lauflicht, Strobo, Farbverlauf, Scanner und Pulsringe zeigen unter ihren Feldern ein Bild ihrer Form. Die Quadrate darin sind Griffe: Breite, Weichheit, Länge, Schweif, Blitzdauer, Abstand, Wiederholungen, Tempo oder Lebensdauer direkt im Bild ziehen. Die Felder ziehen mit, Strg+Z nimmt es zurück.
- **Live auf der Röhre:** Neben der Form liegt die Ebene so auf der Röhre, wie sie gerade läuft, mit Modulation und Tempo. Beim Strobo läuft ein Strich über die Blitze, bei Pulsringen siehst du die Ringe gerade jetzt.
- **Farbverlauf verschieben:** Im Balken des Farbverlaufs waagrecht ziehen verschiebt die Position.

## 16. Dezember 2026 – Effekt-Editor: Ebenen-Streifen, Pixel-Lupe und Signal-Leiste · v0.39.0

### Effekte
- **Allein und bis hier:** Jede Ebene im Stapel hat zwei Streifen. „allein“ zeigt nur diese Ebene, „bis hier“ das Ergebnis nach dem Mischen bis zu ihr. So siehst du, was jede Ebene wirklich beiträgt. Die Streifen gelten für ein Gerät, bei mehreren Geräten im Ziel wählst du es über dem Stapel.
- **Mischmodus mit Vorschau:** Überdecken, Addieren, Multiplizieren und Maskieren sind jetzt vier Knöpfe. Jeder zeigt als Streifen, was herauskäme, wenn die Ebene so mischen würde.
- **Pixel-Ansicht:** Neben 3D und Draufsicht zeigt „Pixel“ jedes Gerät als Reihe von LEDs, darunter die letzten 2 Sekunden als Zeitspur. Maus auf ein Pixel (Tablet: antippen, Tastatur: Pfeiltasten) zeigt die Lupe mit Farbwert und dem Anteil jeder Ebene.
- **Einfrieren und Zeitlupe:** Unter der Vorschau hält „Einfrieren“ alles an (Raum, Pixel, Streifen und Grafiken), mit den Pfeilen gehst du Bild für Bild vor und zurück. „Zeitlupe“ spielt ab jetzt mit einem Viertel des Tempos. Das wirkt nur auf die Anzeige, die Lampen laufen weiter.
- **Signal-Leiste:** Über den Ebenen stehen alle Quellen mit ihrem Wert gerade jetzt, in der Farbe ihrer Art. Benutzte sind umrandet. Quelle anklicken, dann einen Regler: schon gekoppelt. Esc bricht ab.

## 16. Dezember 2026 – Geräte und Einstellungen neu geordnet · v0.38.0

### Geräte
- **Liste und Gerät nebeneinander:** Links stehen alle Geräte mit Status-Punkt, Strom, Live-Bild und Hinweisen direkt in der Zeile, darüber „3/3 online“ und der Filter „Mit Hinweis“. Ein Gerät antippen zeigt rechts alles dazu, statt vieler kleiner Symbole und Fenster.
- **Vier Reiter pro Gerät:** **Status** (Strom, WLAN, LEDs, Latenz, Hinweise mit Knopf zum Beheben, Netzteil, Gruppen, Lage im Raum), **Programm** (Name, IP, Typ, Netzteil, Grenzen, Gruppen und Farbabgleich dieses Geräts, speichert beim Verlassen eines Felds), **Segmente** und **WLED** (Soll-Werte des Programms und die ganze WLED-Konfiguration auf einer Seite).
- **Für alle Geräte:** Unter der Liste stehen die Werkzeuge, die alle Geräte betreffen: Netz & Suche (mit Latenz messen), WLED-Einrichtung, Strom & Netzteile, Farbabgleich sowie Typen & Ausgabe.
- **WLED-Einrichtung als Tabelle:** Soll-Werte oben, darunter für jedes Gerät auf einen Blick, welcher Punkt passt (✓) und welcher abweicht (≠). „Anwenden“ pro Gerät oder „Alle eigenen einrichten“. Fremde Geräte weiter nur einzeln.
- **Latenz im Status:** Nach „Latenz messen“ steht die Zeit auch im Status jedes Geräts.
- **Im Raum zeigen:** springt in den Tab Raum, mit dem Gerät schon ausgewählt.

### Einstellungen → System
- **Neuer Tab „System“ statt „Einstellungen“:** Links die Abschnitte Raum, Live-Knöpfe, Anzeige, Daten & GitHub, Zugang und Programm, ein Antippen springt hin. Es fällt nichts weg. Ein altes Lesezeichen auf „Einstellungen“ öffnet den neuen Tab.
- **Suche über alle Einstellungen:** Oben im Tab System einfach eintippen, was du suchst, z. B. „Gamma“, „PIN“ oder „Soundkarte“. Gefunden wird auch, was in Audio, MIDI und den Geräte-Werkzeugen steht. Ein Treffer öffnet den richtigen Tab und lässt die Stelle kurz aufleuchten.
- **Raummaße, Wandnamen und Strobo-Knopf:** stehen jetzt im Tab System unter „Raum“ und „Live-Knöpfe“.
- **Gerätetypen, Namensschema, Bildrate, Gamma, Strom-Grundwerte, Ausfall-Licht:** im Tab Geräte unter „Für alle Geräte“. Der Abschnitt „In anderen Tabs“ im Tab System führt mit einem Klick dorthin.

## 16. Dezember 2026 – Effekt-Editor: Formel-Graph und Hüllkurven · v0.37.0

### Effekte
- **Formel-Graph:** Ebenen der Art „Formel“ zeigen ihre Formel als Bild. „Kurve“ zeigt die Helligkeit von Anfang bis Ende des Geräts in der Farbe aus der Formel, darunter die echten Pixel, über 1 ist rot schraffiert. „Zeitspur“ zeigt die letzten Sekunden untereinander, Takte als Linien. Ziehen verschiebt, Mausrad oder zwei Finger zoomen. Die Variablen der Formel stehen darunter mit ihrem Wert gerade jetzt und lassen sich zum Ausprobieren festhalten.
- **Hüllkurve mit Griffen:** Jede Modulation zeigt, wie sie auf einen Schlag oder ein Signal reagiert. Die Griffe A (Anstieg), R (Abklingen) und S (Stärke) lassen sich ziehen, die Felder ziehen mit. Daneben der echte Verlauf der letzten 4 Sekunden: Quelle, Wert am Regler, Schläge und Abschnitt.
- **Regler zeigen den Wert gerade jetzt:** Modulierte Regler haben eine kleine Raute an der Stelle, an der der Wert gerade steht, und die Zahl dazu hinter dem Namen.
- **Schnell koppeln:** Unter jedem Zahlen-Regler einer Ebene koppeln Bass, Mitten, Höhen oder Beat ihn mit einem Klick an die Musik. Nochmal Klick = wieder weg.
- **Live-Werte** kommen aus der Vorschau und brauchen die 3D-Vorschau. Ohne sie bewegen sich Formeln trotzdem, nur ohne Musik.

## 16. Dezember 2026 – Effekte laden wieder · v0.36.1

### Effekte
- **Effektliste wieder da:** Seit v0.30.0 blieb die Bibliothek im Tab Effekte leer („Keine Treffer“) und unten kam „Effekte nicht geladen“. Schuld waren die neuen Knöpfe „Test ohne Musik“: Sie haben beim Start nach den Audio-Einstellungen geschaut, bevor die vom Programm geladen waren, und damit den ganzen Effekt-Tab angehalten. Betraf jeden Zugriff, ob am Rechner selbst oder übers Netz.

## 16. Dezember 2026 – Beat-MIDI mit halbem und doppeltem Tempo · v0.36.0

### MIDI
- **Tempo für Beat und Takt-Eins:** Im MIDI-Ausgang gibt es neben „Wann senden“ eine Tempo-Wahl: ¼ und ½ senden nur jedes 4. bzw. 2. Signal (½ auf 1 und 3 im Takt), 2× und 4× senden zusätzlich gleichmäßig dazwischen. Den Abstand nimmt das Programm aus dem erkannten Tempo. Standard bleibt 1×.

## 12. Dezember 2026 – Firewall reparieren per Knopf · v0.35.0

### Handy
- **Firewall reparieren:** Im Handy-Fenster gibt es neben „Firewall prüfen“ jetzt „Firewall reparieren …“ (nur Windows). Nach einer Adminabfrage am Rechner werden Block-Regeln für die Python der App abgeschaltet, eigene Regeln (Programm und TCP-Port) neu angelegt, eingehende Regeln wieder erlaubt und öffentliche Netze auf „Privat“ gestellt (abwählbar). Danach wird automatisch neu geprüft.
- **Firewall prüfen** erkennt jetzt auch den Haken „Alle eingehenden Verbindungen blocken“.

## 12. Dezember 2026 – Audio-Seite neu aufgebaut · v0.34.0

### Audio
- **Aufbau nach dem Signalweg:** Die Leiste oben ist jetzt die Navigation: Eingang, Bänder, Treffer, Tempo, Abschnitt und Dateien. Jeder Schritt zeigt live, was die Analyse gerade hört. Antippen öffnet darunter, was zu ihm gehört, links was ankommt, rechts was man einstellt. Die Sammelkarten „Analyse“ und „Feineinstellung“ gibt es nicht mehr, jede Einstellung steht bei ihrem Schritt.
- **Profil ganz oben:** Laden, Speichern als …, Export und Import stehen in einer eigenen Leiste über allem. Weicht der Stand vom gewählten Profil ab, steht daneben „geändert“.
- **Nur, was wirkt:** Felder erscheinen nur im passenden Pegel-Modus und Abschnitts-Modell, zum Beispiel „Ruhige Phase“ nur bei DnB. Ausgeblendete Werte bleiben gespeichert.
- **Sofort gespeichert:** Felder speichern beim Verlassen, ein Knopf „Speichern“ gibt es nur noch für die Bänder.
- **Abschnitte:** Je Abschnitt eine Karte mit seinen Werten, der laufende ist markiert. Die Schwellen lassen sich jetzt auch im Modus Automatisch an den Balken ziehen.
- **Bänder:** Jede Band-Zeile zeigt ihren Pegel live, im Modus Fest mit ziehbarem 0-bis-100-%-Bereich. „Einmessen …“ klappt direkt dort auf.
- **Tempo:** Die Mindest-Sicherheit ist ein Strich am Sicherheits-Balken zum Ziehen, der Tempo-Bereich steht als Balken mit dem aktuellen Tempo darin.

## 12. Dezember 2026 – Installer für Linux und macOS · v0.33.0

### Installation
- **Linux und macOS:** Neues Installer-Skript `install-unix.sh` (Download-Knopf im README, hängt an jedem Release). Es prüft Python und git, lädt das Programm, legt eine eigene Python-Umgebung an und richtet Startmenü (Linux) bzw. Schreibtisch-Symbol (macOS) und auf Wunsch den Autostart ein. Keine Adminrechte nötig. Nochmal ausführen = Update, die Daten bleiben.
- **Autostart unter macOS:** `service install` legt jetzt auch unter macOS einen Autostart an (LaunchAgent, Neustart nach Absturz).

## 12. Dezember 2026 – Volle WLED-Konfiguration · v0.32.0

### Geräte
- **WLED-Konfiguration:** Neues Regler-Symbol in jeder Gerätezeile. Es zeigt alle WLED-Einstellungen des Geräts: wichtige als erklärte Felder (Name, LEDs, Pin, Farbreihenfolge, Strombegrenzung, Einschalten, Realtime, Gamma, Übergang, WLAN-Schlaf), alles Weitere als Rohdaten zum Bearbeiten. Geschrieben wird nur mit „Schreiben“. Wenn nötig, startet das Gerät danach neu.
- **Sichern und Wiederherstellen:** Konfiguration und Presets als Datei. Beim Zurückschreiben bleibt das WLAN immer, wie es ist.
- **Auf andere Geräte übertragen:** Realtime, Einschalten, Licht, Strombegrenzung oder WLAN-Schlafmodus mit einem Klick auf mehrere Geräte. Pins und LED-Zahl bleiben je Gerät.

## 12. Dezember 2026 – Kein Gelb mehr beim Neustart · v0.31.0

### Geräte
- **Letztes Bild halten:** Der Realtime-Timeout steht neu auf 10 s. So lange hält WLED einfach das letzte Bild, wenn das Programm neu startet oder ein Update macht, statt in sein eigenes Licht zu springen. Wichtig: Steht bei dir noch ein alter Wert (2,5 s), unter Einstellungen → Einrichtung auf 10 stellen und danach bei den Geräten „Alle eigenen einrichten …“ drücken. Bei Geräten, die nie eingerichtet wurden, kommt sonst WLEDs eigenes Gelb.
- **Ausfall-Grundlicht „Dunkel“:** Wer nach dem Timeout lieber gar kein Licht will, wählt unter Einstellungen → Einrichtung den Effekt „Dunkel“.
- **Hinweis beim Einrichten:** Ist der Timeout kürzer als 8 s, sagt „Einrichten“, dass beim Neustart das Grundlicht anspringt.

## 12. Dezember 2026 – Test ohne Musik in der Vorschau · v0.30.0

### Effekte
- **Test ohne Musik:** Unter der Effekt-Vorschau lösen Knöpfe Beat, Takt 1, Kick, Snare oder den Drop-Impuls aus. Ein Umschalter hält einen Abschnitt fest (Drop, Build-up, Breakdown, ruhige Phase, Stille), bis du „Echt“ wählst. So siehst du Musik-Modulationen, ohne dass Musik läuft. Das wirkt nur auf die Vorschau, nie auf die Lampen.

## 12. Dezember 2026 – Abschnitte als Quelle, „nicht Drop“ · v0.29.0

### Effekte
- **Abschnitte als Modulations-Quelle:** Neue Quellen „Drop läuft“, „Build-up läuft“, „Breakdown läuft“, „Ruhige Phase läuft“, „Normal läuft“ (nur bei Abschnitten „Klassisch“, bei „DnB“ ausgeblendet) und „Stille“. Sie sind voll an, solange der Abschnitt läuft, statt wie der Drop-Impuls abzuklingen.
- **Umkehren:** Jede Modulation hat den Haken „Umkehren“. „Drop läuft“ umgekehrt heißt „immer, wenn kein Drop ist“. Anstieg und Abklingen machen den Wechsel weich.

## 12. Dezember 2026 – Handy-Fernsteuerung überarbeitet · v0.28.0

### Live-Ansicht
- **Reiter unten:** Szenen, Effekte, Playlist, Pads und Mehr. Statt einer langen Seite zum Scrollen steht in der Mitte nur, was du gerade brauchst. Fader, Gruppen und Ziel liegen unter „Mehr“.
- **Statuszeile oben:** Neben dem Tempo stehen jetzt der Abschnitt der Audio-Erkennung (Drop, Breakdown, ruhige Phase, Build-up), der laufende Playlist-Teil und eine Verbindungs-LED.
- **Schmale Not-Leiste:** Master, Blackout, Einfrieren, Flash und Strobo passen am Handy in eine Zeile und bleiben immer sichtbar. Quer stehen sie als schmale Spalte rechts, so bleibt die ganze Höhe für Szenen und Effekte.
- **Große Pads am Handy:** Hochkant drei Pads nebeneinander statt fünf kleiner.
- **Vibrieren:** Jeder Tipp gibt am Android-Handy ein kurzes Vibrieren, abschaltbar unter „Mehr“.

### Editor
- **Handy verbinden:** Das Handy-Symbol oben zeigt einen QR-Code mit der fertigen Adresse und welche Geräte zuletzt verbunden waren. „Firewall prüfen“ sagt unter Windows, ob das Netz als „Privat“ eingestellt ist und Python durch die Firewall darf.

## 12. Dezember 2026 – Build-up nur mit Kick · v0.27.1

### Audio
- **Build-up braucht die Kick:** Im DnB-Modell gilt ein Build-up nur, solange mindestens eine Kick pro Takt kommt. Fehlt sie einen Takt lang, wird daraus wieder Breakdown und ohne Drums dann die ruhige Phase. Kommt der Bass zurück, ist sofort Drop, das hat immer Vorrang.

## 12. Dezember 2026 – MIDI-Signal bei Stille · v0.27.0

### MIDI
- **Stille als Signal:** Die Lichtsteuerung schickt Note 50, sobald die Erkennung „Stille“ meldet (keine Musik, wie oben in der Live-Leiste), und Note 51, wenn danach die Musik wieder einsetzt. Bei jedem Signal lässt sich außerdem „nur in Stille“ wählen.

## 12. Dezember 2026 – Beat-Raster DnB Two-Step · v0.26.0

### Audio
- **Beat-Raster wählbar:** Unter Feineinstellung → „Beat-Raster“ gibt es neben „Gerade 4/4“ jetzt „DnB Two-Step“. Dann kommt der 3. Schlag jedes Takts einen halben Beat später, wie die zweite Kick im DnB (1, 2, 3 und, 4). Das gilt für alle Beat-Auslöser: Effekte, die auf „jeder Beat“ reagieren, und die Beat-Note bei MIDI. Takt-Eins und Tempo bleiben gleich.

## 12. Dezember 2026 – Vier Abschnitte für DnB · v0.25.0

### Audio
- **DnB ohne „Normal“:** Unter Feineinstellung → „Abschnitte“ gibt es jetzt „DnB“. Dann läuft immer einer von vier Abschnitten: Drop, Breakdown, ruhige Phase oder Build-up. Nach dem Drop kommt immer der Breakdown, sobald der Bass fehlt. Kommt dann einen Takt lang keine Kick und keine Snare mehr, wird daraus die ruhige Phase. Das Profil Neurofunk/DnB stellt das so ein, „Klassisch“ bleibt wie bisher.
- **Build-up im Modus Fest genauer:** Im DnB-Modell müssen die Build-up-Bänder über der Schwelle liegen und seit Beginn des Breakdowns lauter geworden sein. Vorher galt bei Neurofunk fast jeder Breakdown sofort als Build-up.

### Playlists und MIDI
- **Regel für die ruhige Phase:** Playlist-Einträge haben eine eigene Regel „Ruhige Phase“, auch „Weiter bei“ kennt sie. MIDI schickt Note 49, wenn sie beginnt, und Signale lassen sich auf „nur in der ruhigen Phase“ stellen.

## 12. Dezember 2026 – Breakdown ab 1 Beat, MIDI je Abschnitt · v0.24.0

### Audio
- **Breakdown, sobald der Bass fehlt:** Die ruhige Stelle beginnt jetzt, wenn der Bass die ganze Mindestdauer unter der Schwelle bleibt, z. B. 1 Beat. Vorher zählte der Durchschnitt der letzten 1,5 Sekunden, das reagierte träger. Unter Feineinstellung → „Bass weg heißt“ lässt sich das alte Verhalten wieder wählen.
- **Mindestdauer in 0,1-Schritten:** „Ruhige Stelle mindestens“ geht jetzt ab 0,1 in Zehnteln, in Sekunden, Beats oder Takten.

### MIDI
- **Signale nur in bestimmten Abschnitten:** Bei jedem Signal, das die Lichtsteuerung an andere Programme schickt, wählst du, wann es läuft: immer, nur im Drop, nur im Build-up, nur im Breakdown oder nur außerhalb davon. Zum Beispiel die Beat-Note auf jeden Beat, aber nur im Drop.

## 12. Dezember 2026 – Schneller DnB und Stille nach dem Song · v0.23.1

### Audio
- **Tempo über 185 BPM:** Das Band-Profil Neurofunk/DnB zählt jetzt bis 200 BPM. Vorher landete ein Track mit 190 BPM fest bei 185, weil die Erkennung nur bis zum Bereichsende zählen durfte.
- **Hinweis, wenn der Bereich zu eng ist:** Passt die Musik knapp außerhalb von BPM min/max deutlich besser (z. B. 190 bei max 185), steht unter dem Tempo im Tab Audio ein gelber Knopf „Läuft wohl mit 190 BPM … erweitern“. Antippen erweitert den Bereich.
- **Stille nach dem Song:** Rauscht der Eingang nach dem Song-Ende leise weiter (z. B. beim Mithören), erkennt das Programm nach 2 Sekunden trotzdem „Stille“. Vorher blieb der letzte Abschnitt (etwa Build-up) stehen, bis wieder Musik kam.

## 12. Dezember 2026 – Hilfe im Programm · v0.23.0

### Bedienung
- **Hilfe zu jedem Tab:** Das Fragezeichen oben rechts (im Editor und in der Live-Ansicht) öffnet die Hilfe direkt auf der Seite zum Tab, in dem du gerade bist. Taste **?** oder **F1** geht auch.
- **Kurz (ADHS) oder Ausführlich:** Der Schalter oben wählt zwischen dem Wichtigsten in einem Satz, 5 genauen Schritten und Fakten zum Nachschlagen, oder den Erklärungen in ganzen Sätzen. Der Browser merkt sich die Wahl.
- **Neun Seiten:** Erste Schritte, Live steuern, Szenen, Effekte, Playlists, Audio, MIDI, Raum und Geräte, Updates und Daten. Mit Suche über alle Seiten, am Handy im Vollbild.

## 12. Dezember 2026 – Download-Knopf auf GitHub · v0.22.1

### Installation
- **Gut sichtbarer Download:** Ganz oben auf der Startseite des Repos und in der Anleitung steht jetzt ein großer blauer Knopf „Download Lichtsteuerung für Windows“ mit der neuesten Version und vier Schritten zur Installation.

## 12. Dezember 2026 – Setup-Datei für Windows · v0.22.0

### Installation
- **Eine Datei zum Installieren:** `Lichtsteuerung-Setup.exe` herunterladen, Ordner wählen, Haken für Desktop-Symbol und Autostart, fertig. Python, aubio, Git und das Programm richten sich von selbst ein, ohne Adminrechte und ohne Kommandozeile. Link in der Anleitung (README, „Windows mit Setup-Datei“).
- **Git kommt mit:** Wer kein Git hat, bekommt ein kleines unsichtbares. Update-Knopf und Daten-Abgleich funktionieren damit wie gewohnt.
- **Deinstallieren** über die Windows-Einstellungen. Deine Daten bleiben dabei erhalten.
- Das bisherige `install-windows.bat` funktioniert weiter wie vorher.

## 12. Dezember 2026 – MIDI: Pegel senden, Anschlagstärke, LED-Farben · v0.21.0

### MIDI
- **Pegel als Regler an andere Programme:** Bänder, Gesamtpegel, Synth/Vocal/Hi-Hats und die Build-up-Spannung gehen auf Wunsch laufend als Regler (CC 0–127) raus, z. B. für Visuals, die mit dem Bass atmen. Neuer Abschnitt „Pegel als Regler (CC)“ in der Karte „An andere Programme senden“.
- **Kick, Snare und Einsätze als Noten:** Jede erkannte Kick und Snare und das Einsetzen von Hi-Hats und Vocal gehen als eigene Note an andere Programme (Noten 45–48, änderbar).
- **Anschlagstärke:** Bei Effekt-Pads, Flash und Strobo lässt sich pro Zuordnung einschalten, dass leichter Anschlag schwächer leuchtet.
- **LED-Farben für den Controller:** Werte für „an“ und „aus“ einstellbar (bei vielen Controllern ist das die Farbe), pro Pad ein eigener Wert. Bisheriges Verhalten bleibt der Standard.

## 12. Dezember 2026 – Design abgesichert · v0.20.1

### Bedienung
- **Bildschirmleser und Tastatur:** Die Zahlenfelder neben den Reglern im Effekt-Editor, die einzelnen Farben eines Verlaufs und das Prompt-Feld der KI-Playlist haben jetzt Namen. Sonst ändert sich nichts.

### Hinter den Kulissen
- **Automatische Prüfungen fürs Aussehen:** Tests vergleichen 12 Ansichten mit Vergleichsbildern und merken, wenn sich eine Seite ungewollt verändert. Dazu Prüfungen auf Kontrast, benannte Bedienelemente und sichtbaren Fokus beim Bedienen per Tastatur.

## 12. Dezember 2026 – Kick, Snare und Einsätze · v0.20.0

### Audio
- **Kick und Snare erkennen:** Das Programm erkennt jede Kick und jede Snare selbst, abgestimmt auf DnB und Neurofunk. Die Kick wird auch unter einem lauten Reese-Bass gefunden, Hi-Hats zählen nicht als Snare. Neue Karte „Treffer“ im Tab Audio und zwei Lämpchen K und S oben in der Leiste.
- **Einsätze:** Ein Impuls, wenn Hi-Hats oder Vocal nach mindestens 2 Sekunden Pause wieder einsetzen (nutzt die Rollen-Bänder).
- **Einfach und Profi:** Einfach zeigt vier Lampen mit Zählern. Profi zeigt dazu den Ausschlag, die Empfindlichkeit für Kick und Snare zum Einstellen und einen Verlauf der letzten 4 Sekunden.

### Effekte
- **Neue Quellen** für die Modulation: „Kick (Impuls)“, „Snare (Impuls)“, „Hi-Hats setzen ein (Impuls)“ und „Vocal setzt ein (Impuls)“. Pulsringe können „jede Kick“ oder „jede Snare“ als Auslöser nehmen.

## 12. Dezember 2026 – KI über Claude Desktop · v0.19.0

### KI
- **Claude Desktop legt selbst an:** Nach einmaligem Einrichten (Doppelklick auf `claude-desktop-einrichten.bat`, Claude Desktop neu starten) kann Claude in seiner App eure Effekte, Playlists, Band-Profile und Song-Logs lesen und Effekte und Playlists direkt im Programm anlegen oder ändern. Kein Kopieren und Einfügen, keine API-Kosten, läuft über das normale Abo.
- **Sicher:** Claude kann nichts löschen, nichts live schalten und keine Playlist starten. Das machst weiter nur du. „Prompt kopieren“ für andere KIs bleibt.

## 12. Dezember 2026 – Einfacher Modus · v0.18.0

### Effekte
- **Einfach | Profi** (Umschalter ganz links oben auf der Effektseite): Im einfachen Modus verschwinden Ebenen, Info und KI. Stattdessen gibt es vier große Regler für die gewählte Vorlage: **Farben** (alle Farben im Farbkreis drehen), **Tempo**, **Helligkeit** und **Musik-Reaktion** (schwächer bis doppelt so stark; reagiert die Vorlage noch nicht auf Musik, pulsiert sie nach rechts mit dem Bass).
- **Variieren** würfelt Farben, Tempo, Helligkeit, Musik und die Feinwerte der Ebenen in sinnvollen Grenzen neu. **Zurück zur Vorlage** setzt alles zurück, **Als neuen Effekt speichern** legt eine Variante an, die Vorlage bleibt unverändert.
- Profi bleibt genau wie bisher. Der Browser merkt sich den gewählten Modus.

## 12. Dezember 2026 – Größere Effektbibliothek

### Effekte
- **8 neue Ebenen-Arten** (Auswahl oben im Inspektor, wie Farbverlauf oder Welle), Ideen von WLED, LedFx, Resolume und Chromatik, selbst programmiert:
  **Plasma** (fließende Farbfelder wie eine Lavalampe), **Scanner** (Licht gleitet hin und her mit Schweif, bremst an den Enden), **Pulsringe** (Ringe breiten sich aus, bei jedem Beat, Takt, Drop oder nach Zeit), **Pendel** (mehrere Punkte schwingen verschieden schnell), **Polarlicht** (weiche wandernde Lichtvorhänge), **Tropfen** (fallen beschleunigt und glimmen am Ende auf), **Glitch** (digitale Störblöcke, im Takt möglich) und **Funkenflug** (Funken fliegen hoch und verglühen). Alle rechnen pro Gerät und lassen sich modulieren.
- **12 neue fertige Effekte** im Dungeon- und Neurofunk-Stil: Lava-Plasma, Wächterauge, Pulsringe, Drop-Schockwelle, Irrlichter, Polarlicht, Kerkertropfen, Neuro-Glitch, Funkenschmiede, Höllenschlund, Bass-Scanner und Geisterpendel. Sie stehen unten in der Bibliothek.

## 12. Dezember 2026 – Mini-Vorschau pro Ebene · v0.16.0

### Effekte
- **Mini-Vorschau im Stapel:** Jede Ebene im Stapel zeigt jetzt live, was genau sie gerade beiträgt, als schmalen Streifen (wie die Vorschaubilder in Resolume). So siehst du sofort, welche Ebene auf den Bass reagiert, welche dunkel ist oder was eine Maske ausschneidet (Masken erscheinen weiß). Stumme Ebenen zeigen, was sie täten. Solange keine Live-Daten da sind, steht dort wie bisher der Farbstreifen.

## 12. Dezember 2026 – Ebene kopieren · v0.15.0

### Effekte
- **Ebene in einen anderen Effekt kopieren:** Im Inspektor kopiert der neue Knopf mit dem Klemmbrett (oder Strg+C) die Ebene samt Modulationen. Dann einen anderen Effekt öffnen und unter dem Stapel „Einfügen“ drücken (oder Strg+V): Die Ebene landet über der gewählten Ebene. Geht auch zwischen zwei Browser-Fenstern. Fehlt ein Band der Ebene im Soundprofil, sagt ein Hinweis welches.
- **Rückgängig:** Ebene hinzufügen, einfügen, duplizieren und entfernen sind jetzt jeweils ein eigener Schritt.

## 12. Dezember 2026 – Modulation am Regler · v0.14.0

### Effekte
- **Modulation am Regler sehen:** Ein Regler, an dem eine Modulation hängt, hat einen blau gestreiften Bereich: So weit schiebt die Quelle den Wert. Neben dem Namen steht die Quelle (z. B. „Pegel Bass“), Antippen springt zur Modulation und lässt sie kurz aufleuchten.
- **Modulation am Regler anlegen:** Lange auf einen Regler drücken (oder Rechtsklick) legt eine Modulation für genau diesen Wert an, Quelle Bass, und springt hin. Hat der Regler schon eine, springt es nur hin. Der Wert des Reglers bleibt dabei, wie er war. Geht für alle Zahlen-Regler einer Ebene und für Helligkeit und Tempo-Faktor oben. Die Modulations-Liste unten bleibt wie bisher.

## 12. Dezember 2026 – Rückgängig im Effekt-Editor · v0.13.0

### Effekte
- **Rückgängig und Wiederholen:** Im Effekt-Editor nimmt Strg+Z die letzte Änderung zurück, Strg+Y oder Strg+Umschalt+Z holt sie wieder. Auf Tablet und Handy gehen die zwei runden Pfeile oben in der Leiste neben „Verwerfen“. Ein gezogener Regler zählt als ein Schritt, nicht jeder Zwischenwert. Bis zu 100 Schritte pro Effekt; beim Öffnen eines anderen Effekts beginnt die Liste neu. In Textfeldern gilt weiter das normale Rückgängig des Browsers.

## 12. Dezember 2026 – Effekte passend zum Soundprofil · v0.12.0

### Effekte
- **Nur passend zum Soundprofil:** Neuer Haken in der Effekt-Bibliothek unter „Alle | Musik | Ohne“. Angehakt zeigt die Liste nur Effekte, die Frequenzbänder oder Rollen (Synth, Vocal, Hi-Hats) nutzen und deren Bänder es im gerade eingestellten Soundprofil gibt. Neben dem Haken stehen die Bänder, die gerade eingestellt sind. Lädst du ein anderes Band-Profil, filtert die Liste sofort neu. Der Browser merkt sich den Haken.

## 12. Dezember 2026 – MIDI-Seite: Controller als Bild · v0.11.0

### MIDI
- **Controller als Bild:** Oben im Tab MIDI siehst du alle zugeordneten Tasten als Pads und alle Regler als Fader. Was du am Controller drückst, leuchtet dort auf, Fader zeigen ihren Wert. Antippen lernt eine Taste neu, Funktionen ohne Taste stehen darunter. Die bisherige Liste bleibt.

## 12. Dezember 2026 – Geräte-Seite: kompakte Statustabelle · v0.10.0

### Geräte
- **Statustabelle:** Alle Geräte stehen jetzt als Tabelle, eine Zeile pro Gerät, Segmente eingerückt darunter. Status, Adresse mit WLED-Version und WLAN, LEDs, Strom und das Live-Bild sind auf einen Blick sichtbar, die Knöpfe (Blinken, Segmente, Einrichten, Bearbeiten, Entfernen) sitzen kompakt am Zeilenende.
- **Übersicht oben:** „3/3 online“, offline und Hinweise (z. B. begrenzt, Pixelzahl weicht ab) gezählt. „nur Geräte mit Hinweis“ blendet alles aus, was in Ordnung ist.

## 12. Dezember 2026 – Raum-Seite: Raum so groß wie möglich · v0.9.0

### Raum
- **Mehr Platz für den Raum:** Die Raumansicht nimmt jetzt die ganze Höhe des Bildschirms ein. Ansicht, Wand und „Positionen speichern“ stehen in einer Leiste direkt darüber, „Positionen geändert“ zeigt ungespeicherte Verschiebungen.
- **Werkzeuge ausblendbar:** Der Knopf rechts in der Leiste blendet Position und „Effekt zuweisen“ aus, dann bekommt der Raum die volle Breite. Die Wahl merkt sich der Browser, ein angetipptes Gerät blendet die Werkzeuge wieder ein.

## 12. Dezember 2026 – Farbauswahl wie in WLED und LedFx · v0.8.0

### Bedienung
- **Neues Farbmenü überall:** Jedes Farbfeld öffnet jetzt ein Menü wie in WLED: Farbrad, Helligkeitsregler, Hex und R/G/B zum Eintippen, Schnellfarben und die zuletzt benutzten Farben. „Zurück“ oder Esc stellt die alte Farbe wieder her.
- **Farbverläufe wie in LedFx:** Felder mit mehreren Farben zeigen den Verlauf als Leiste. Punkte antippen, ziehen oder an einer freien Stelle neue einfügen. Dazu fertige Vorlagen (Regenbogen, Feuer, Ozean, Dungeon …) und ein Knopf zum Umdrehen.

## 12. Dezember 2026 – Szenen-Seite: Kacheln, Editor daneben, Raumvorschau · v0.7.0

### Szenen
- **Neuer Aufbau:** Links die Szenen als Kacheln, daneben der Editor. Kachel antippen schaltet die Szene wie bisher live, der Stift auf der Kachel öffnet sie zum Bearbeiten.
- **Raumvorschau:** Neben dem Editor zeigt der Raum die geöffnete Szene, auch ungespeichert, ohne dass etwas live geht. Jede Änderung siehst du sofort.
- **Effekt-Pads auf einen Blick:** Die 8 Pad-Plätze stehen als Raster unter der Vorschau. Freien Platz antippen legt dort ein Pad an (Platz = MIDI-Nummer), belegten antippen springt zu seinen Einstellungen.
- **„geändert“:** Ungespeicherte Änderungen zeigt die Leiste in Bernstein, Speichern und Ausprobieren stehen fest oben. Vor dem Wechsel zu einer anderen Szene fragt das Programm, ob Änderungen verworfen werden sollen.

### MIDI
- **Lernen speichert sicher:** Wer mehrere Tasten schnell hintereinander lernt, konnte beim Speichern einen älteren Stand erwischen, dann fehlte nach einem Neustart die zuletzt gelernte Taste. Jetzt wird immer der neueste Stand gespeichert.

## 12. Dezember 2026 – Playlists: mehrere Effekte an einer Stelle · v0.6.0

### Playlists
- **Varianten:** Mit „+ Variante“ stellst du an eine Stelle der Playlist mehrere Effekte, beim Grund-Effekt und bei Breakdown, Build-up und Drop. Bei jedem Durchlauf läuft ein anderer, wahlweise der Reihe nach oder per Zufall (nie zweimal hintereinander derselbe). So sieht nicht jeder Drop gleich aus.
- **Anzeige:** Beim laufenden Eintrag steht, welche Variante gerade dran ist (z. B. „2/3“), auch in der Live-Ansicht.
- **KI:** Der Playlist-Prompt erklärt Varianten, die KI kann sie selbst setzen.

## 11. Dezember 2026 – Audio-Seite: Live-Leiste und Ziehen · v0.5.0

### Audio
- **Live-Leiste oben:** BPM mit Beat-Anzeige, Abschnitt mit Drops, ein Balken je Band und der Eingangspegel stehen jetzt fest oben im Tab Audio und bleiben beim Scrollen sichtbar. So siehst du beim Einstellen immer, ob die Analyse die Musik richtig hört.
- **Schwellen ziehen:** Im Modus „Fest (dBFS)“ ziehst du die Striche für ruhige Stelle, Build-up und Drop direkt im Pegelbalken, ebenso die Ränder des grauen Bereichs (0 % und 100 %). Gespeichert wird beim Loslassen.
- **Live-Spektrum bei den Bändern:** In der Karte „Frequenzbänder“ läuft das Spektrum der Musik hinter den Bändern mit. Bänder lassen sich dort ziehen: Rand = Grenze ändern, Mitte = ganzes Band verschieben. Die Zahlenfelder bleiben.

### Playlists
- **„Song-Log mitschicken“ immer sichtbar:** Das Häkchen in „Playlist mit KI bauen“ erschien bisher erst nach einer Song-Analyse und war deshalb schwer zu finden. Jetzt steht es immer da, ausgegraut mit dem Hinweis, oben in „Song analysieren“ zuerst einen Song zu analysieren.

## 11. Dezember 2026 – Song-Log für die KI genauer · v0.4.1

### Playlists
- **KI nutzt das Song-Log besser:** Das Song-Log nennt bei jedem Band jetzt Name und Kennung (z. B. „Reese (bass)“), damit die KI „Tempo treibt“ und „Warten auf“ dem richtigen Band zuordnet. Oben steht neu eine Übersicht mit den typischen Pegeln jedes Bands in Drop, Breakdown und Build-up. Daraus liest die KI Schwellen wie „Höhen ab 60 %“ direkt ab, und die Werte sind dieselben, die live ankommen, auch nach dem Einmessen. Songs werden dafür einmal neu analysiert.

## 11. Dezember 2026 – Ebenen als Stapel · v0.4.0

### Effekte
- **Ebenen neu aufgebaut:** Links steht jetzt ein Stapel mit allen Ebenen, die vorderste oben, wie in Profi-Licht- und VJ-Programmen. Jede Zeile zeigt Art, Farben, Mischmodus, Deckkraft und wie viele Modulationen dranhängen. Rechts bearbeitest du die angetippte Ebene mit allen Feldern wie bisher. Umsortieren per Ziehen am Griff, die Pfeile gibt es weiter.
- **Stumm und Solo:** M schaltet eine Ebene aus (wird gespeichert, wie bisher „aktiv“). S zeigt in der Vorschau nur diese Ebene(n), damit du siehst, was genau sie beiträgt. Solo ändert nichts am Effekt und nichts auf den Lampen.

## 11. Dezember 2026 – Pegel einmessen · v0.3.0

### Audio
- **Pegel einmessen:** Neue Karte im Tab Audio. Song oder Aufnahme wählen, Charakter (Weich, Normal, Knackig) antippen, „Einmessen“. Das Programm rechnet für jedes Band aus, ab welchem Pegel es 0 % und 100 % geben soll, und setzt die Schwellen für ruhige Stelle, Build-up und Drop passend zum Song. Eine Tabelle zeigt vorher und nachher, wie oft jedes Band aus, mittel oder voll ist und welche Abschnitte erkannt würden. „Übernehmen“ stellt auf festen Pegel um. Optional formulierst du einen Wunsch für die KI, z. B. „Bass erst im Drop voll“, und prüfst ihre Werte mit derselben Vorschau.

## 11. Dezember 2026 – Ordner einklappen repariert · v0.2.1

### Effekte
- **Ordner lassen sich wieder einklappen:** War in der Bibliothek ein Filter aktiv (z. B. „Musik“, den sich der Browser merkt), eine Suche oder ein Schlagwort, standen alle Ordner fest offen und ein Tipp auf den Ordner tat nichts. Jetzt klappt ein Tipp den Ordner auch mit Filter zu. Mit Filter gilt das nur, solange der Filter gleich bleibt. Ohne Filter merkt sich der Browser wie bisher, welche Ordner zu sind.

## 11. Dezember 2026 – Neuer Look, Wünsche mit Bezug, Band-Profile · v0.2.0

### Allgemein
- **Versionsnummer:** Oben neben „Lichtsteuerung“ (und in der Live-Ansicht) steht jetzt die Version, gerade v0.2.0. Fährst du mit der Maus darüber, siehst du den genauen Stand und das Datum. In den Neuigkeiten steht bei jedem Abschnitt, zu welcher Version er gehört.

### Audio
- **Mithören repariert, Tempo stimmt jetzt:** Beim Mithören eines Ausgangs (Windows) hat das Programm immer dann kurze Stille eingefügt, wenn Windows den Ton ein paar Millisekunden später lieferte. Die Musik kam dadurch zerhackt an, bis zu einem Fünftel bestand aus Lücken. Deshalb blieb das Tempo bei 174 und die Sicherheit bei 0,1. Stille wird jetzt erst nach einer echten Pause von einer Viertelsekunde eingefügt.
- **Tempo-Erkennung neu:** Die BPM-Anzeige blieb oft auf 174 stehen, weil die alte Erkennung (aubio) unter lautem Bass nie sicher genug war. Jetzt erkennt das Programm das Tempo selbst aus Kick, Snare und Hi-Hats der letzten 8 Sekunden. Nach 4 bis 6 Sekunden Musik stimmt es auf etwa 0,2 BPM, auch bei 165 oder 140 BPM. In Breakdowns bleibt das Tempo stehen. Takt-Effekte und Playlists nach Takten laufen damit im richtigen Tempo.
- **Tempo-Protokoll:** Eine Aufnahme im Tab Audio speichert jetzt mit, was die Tempo-Erkennung jede halbe Sekunde gemeint hat. Der neue Download-Knopf bei der Datei holt beides als ZIP, zum Weitergeben, wenn das Tempo mal nicht stimmt.
- **Band-Profile:** In der Karte „Frequenzbänder“ wählst du oben ein Profil und tippst „Laden“. Fertig dabei: Neurofunk/DnB, Dubstep, Hip-Hop, Rock und 80s/90s Disco, jeweils mit passenden Bändern, Rollen und Tempo-Bereich. Deine eigene Einstellung sicherst du mit „Speichern als …“. „Export“ lädt ein Profil als Datei herunter, „Import“ liest so eine Datei ein, z. B. vom anderen Rechner. Soundkarte und Vorlauf bleiben beim Laden, wie sie sind. Die fertigen Profile behalten die Quellen Bass, Mitten und Höhen, deine Effekte reagieren also weiter.

### Playlists
- **Playlists sortieren und taggen:** Über der Liste gruppierst du nach Genre, Ersteller (eigene oder von der KI), Art (für einen Song, nach Takten, automatische Erkennung) oder eigenen Tags und filterst auf einen Wert. Tags trägst du im Editor ein. Playlists aus dem KI-Generator sind automatisch als „Von der KI“ markiert, und die KI vergibt Genre und Tags gleich mit.
- **Song analysieren:** Neue Karte oben im Tab Playlists. Song-Datei wählen oder hochladen, „Analysieren“ tippen. Du siehst Tempo, den erkannten Aufbau mit Takten (Intro, Breakdown, Build-up, Drop …) und die Pegel jedes Bands pro Takt als Farbstreifen. Ein Tipp übernimmt den Aufbau in die Playlist. Das Song-Log (Pegel pro Takt als Text) lässt sich kopieren oder direkt in den KI-Prompt mitschicken, dann baut die KI eine Playlist genau für diesen Song.
- **Genre und Song-Aufbau nach Takten:** Jede Playlist hat ein Genre, die Liste ist danach gruppiert. Oben im Editor stehen die Song-Teile mit ihren Takten nebeneinander (Intro, Build-up, Drop, Breakdown, Outro …, je nach Genre auch Strophe, Refrain, Solo). Zahlen schnell ändern, Teile abhaken, wenn ein Song sie nicht hat. Umschalter „Automatisch“ (Audio-Erkennung) oder „Nach Takten“ (der Aufbau bestimmt, wann Drop-, Breakdown- und Build-up-Regeln greifen). Neu: „Weiter am Song-Ende“. Beim Abspielen siehst du den aktuellen Teil und die restlichen Takte, mit „Takt 1 jetzt“ und „Nächster Teil“ zum Nachkorrigieren, auch in der Live-Ansicht.
- **Neuer Tab „Playlists“:** Effekte nacheinander abspielen. Pro Eintrag legst du fest, was bei Breakdown, Build-up und Drop passiert: auf einen anderen Effekt wechseln oder eine Ebene draufsetzen, z. B. Strobo zum Drop. Danach geht es von selbst zurück zum Grund-Effekt. Weiter geht es per Knopf, nach einer Zahl Takten oder beim nächsten Drop. Steuern kannst du sie im Tab, in der Live-Ansicht (Taste N) und per MIDI.
- **Playlist mit KI bauen:** Unten im Tab Playlists Musikrichtung, Anzahl und Stimmung wählen, Prompt kopieren, in eine beliebige KI einfügen, Antwort zurück. Die KI kennt eure Effekte, Bänder und Gruppen und darf neue Effekte vorschlagen. Du siehst erst eine Vorschau, gespeichert wird beim Übernehmen. Neue Effekte landen im Ordner „KI · Name der Playlist“.
- **KI-Playlist: Effekte auswählen:** Unter „Effekte im Prompt“ hakst du an, welche eurer Effekte die KI verwenden darf. Schnell geht es mit „Alle“, „Keine“ oder „Nur musikreaktive“, sonst einzeln, auch mit Suche. Der Browser merkt sich die Auswahl, neue Effekte sind automatisch dabei.
- **Übergänge per Frequenzband:** Unter „Band“ neben jeder Überblendzeit. „Tempo treibt“: viel Bass (oder ein anderes Band) = schnellere Überblendung, wenig = langsamer. „Warten auf“: der Wechsel startet erst, wenn ein Band laut genug ist, z. B. wenn die Hi-Hats wieder einsetzen, spätestens nach ein paar Takten.

### Filter
- **Nach Musik filtern und sortieren:** Überall, wo Effekte zur Auswahl stehen, siehst du jetzt ♫ bei Effekten, die auf Musik oder Takt reagieren. Im Tab Effekte filterst du mit „Alle | Musik | Ohne“ und sortierst mit „Musikreaktiv zuerst“. In der Live-Ansicht gibt es denselben Filter neben der Suche und in der Pad-Ansicht eine eigene Bank „Musik“. In Szenen, Playlists und Einstellungen steht ♫ hinter dem Namen.

### Live
- **Effekte direkt auf dem Live-Pad:** Die Live-Ansicht hat jetzt eine Karte „Effekte“ mit der ganzen Bibliothek, nach Ordnern und mit Suche. Antippen = der Effekt läuft sofort auf dem Ziel (gewählte Gruppen, sonst alles), auch ohne Szene. Presets gibt es als kleine Knöpfe darunter. In der Pad-Ansicht schaltest du oben zwischen „Szenen“ und „Effekte“ um. Was gerade läuft, leuchtet grün.

### Effekte
- **Neue Animation „Formel“:** Farbe und Helligkeit jedes Pixels als kleine Rechenformel, z. B. `wave(x * 3 - t)` für Wellen oder `step(x, bass)` für einen Pegelbalken. Zur Verfügung stehen Position, Zeit, Takt, Schlag, Drop, alle Frequenzbänder, Fader, zwei freie Regler A und B und Zufall pro Pixel oder Röhre. Unter „Formel-Hilfe“ stehen alle Bausteine und sechs Beispiele zum Antippen. Jede Röhre rechnet für sich. Die KI kennt die Formeln auch und kann damit ganz neue Effekte bauen. Neu dabei: „Pegelbalken“ und „Glutadern“.
- **Effektseite neu geordnet:** Die Vorschau steht jetzt rechts fest und bleibt beim Scrollen stehen, darunter Ziel und „Live schalten“. Oben steht eine feste Leiste mit Name, „geändert“, Verwerfen und Speichern (auch Strg+S), dazu Preset, Helligkeit und Tempo. Seltenes wie Duplizieren, Als Preset speichern und Löschen steckt im „⋯“-Menü. Statt einer langen Seite schaltest du zwischen „Ebenen“, „Info“ (Name, Ordner, Schlagwörter) und „Mit KI“ um. Auf dem Handy steht die Vorschau oben fest, Speichern schwebt unten rechts, sobald du etwas geändert hast.

### Bedienung
- **Update-Knopf:** Oben rechts im Editor gibt es jetzt einen Knopf mit Pfeil nach unten. Eine Zahl daran heißt: auf GitHub gibt es etwas Neues. Antippen zeigt, was neu ist, „Jetzt aktualisieren“ sichert deine Daten, holt den neuen Stand und startet das Programm neu. Die Seite lädt danach von selbst neu. Kein Doppelklick auf `update-windows.bat` mehr nötig.
- **Update bricht nicht mehr wegen neuer Effekte ab:** `update-windows.bat` kopiert vor dem Update den Datenordner (nach `%LOCALAPPDATA%\Lichtsteuerung\daten-vor-update`) und speichert neue oder geänderte Effekte und Einstellungen selbst in Git. Ändern beide Rechner dieselbe Stelle, gewinnt der Rechner, auf dem du das Update startest.
- **Sehen, was live läuft:** Über der Effekt-Bibliothek steht „Läuft gerade“ mit Effekt und Ziel, antippen öffnet ihn. In der Liste leuchtet bei laufenden Effekten ein grüner Punkt, auch an zugeklappten Ordnern. Der offene Effekt zeigt „LIVE“ neben dem Namen. Nach dem Neuladen öffnet die Seite den Effekt, der gerade läuft.
- **Neuer Look wie ein Lichtpult:** Anthrazit statt Lila-Grau, Signalblau statt Orange als Akzent, schmale technische Schrift, Zahlen in Festbreiten-Schrift, kantige Panels mit Kopfleiste. Farben haben jetzt feste Bedeutungen: Blau = Auswahl und Hauptaktion, Rot = Blackout und Gefahr, Grün = läuft, Bernstein = geändert. Eure Effekt- und Szenenfarben bleiben, wie sie sind.
- **Wunschliste mit „Wozu?“:** Beim Eintragen wählst du, wozu der Wunsch gehört, z. B. „Effekte › Ebenen“ oder der gerade offene Effekt. Vorgewählt ist, wo du gerade bist. Passt nichts, wählst du ganz unten „Anderes …“ und tippst selbst etwas ein. Der Bezug steht in der Liste über jedem Wunsch.

## 7. Dezember 2026 – Effekt-Pads in Szenen

### Live
- **Effekt-Pads:** Jede Szene kann bis zu 8 Effekte auf Pads mitbringen (Szenen → bearbeiten → „Effekt-Pads“). Live tippst du erst die Gruppen unter „Ziel“ an, dann das Pad, und der Effekt läuft dort. Nichts gewählt = alle Geräte.
- **Drei Arten pro Pad:** Halten (solange gedrückt), Umschalten (an bis zum nächsten Tippen), Setzen (bleibt bis zum nächsten Pad oder Szenenwechsel). Danach läuft wieder, was die Szene vorgesehen hat.
- **Per MIDI:** „Effekt-Pad 1“ bis „Effekt-Pad 8“ einmal auf den Controller lernen, die Belegung wechselt mit der Szene. Laufende Pads leuchten am Controller.

## 6. Dezember 2026 – Feste Pegel, Ordner für Effekte, Beenden-Knopf

### MIDI
- **Controller anschließen:** Neuer Tab „MIDI“. Szenen, Blackout, Flash und Strobo (halten), Einfrieren, Master, Fader, Gruppen, Tap und Wiedergabe lassen sich auf Pads und Regler legen: Funktion wählen, „Zuordnen“, Pad drücken. Die Pads leuchten mit.
- **Andere Programme steuern:** Die Lichtsteuerung sendet Beat, Takt-Eins, Drop, Build-up, ruhige Stellen, Szenenwechsel und die Live-Knöpfe als MIDI-Noten, auf Wunsch auch das Tempo als MIDI Clock. So reagieren z. B. Visualizer wie Milkwave oder NestDrop auf dieselbe Musik-Analyse. Unter Windows braucht es dafür einmal einen Loopback-Anschluss (steht im README).

### Bedienung
- **Wunschliste:** Glühbirnen-Knopf oben rechts. Ideen und Dinge, die stören, sofort eintragen, abhaken, bearbeiten. Die Liste liegt im Datenordner und kommt beim Beenden mit auf GitHub.
- **Neuigkeiten-Fenster:** Nach einem Update zeigt der Editor einmal, was neu ist. Danach jederzeit über das Megafon-Symbol oben rechts.
- **Programm beenden:** Knopf mit dem Ein/Aus-Symbol rechts neben „Live“. Er sichert die Daten, lädt sie zu GitHub hoch und beendet das Programm. Danach steht da, ob alles geklappt hat.
- **Schalter „3D-Vorschau“:** Spart Rechenleistung, wenn du die Live-Vorschau im Browser nicht brauchst. Die Lampen laufen unverändert weiter.

### Audio
- **Fester Pegel:** Neben „Automatisch“ gibt es „Fest (dBFS)“, also Pegel in Dezibel bezogen auf die Vollaussteuerung. Du legst selbst fest, ab wann eine Stelle ruhig ist, was ein Build-up und was ein Drop ist. Nach ruhigen Stellen tut das Licht nicht mehr so, als käme ein Drop.
- **Frequenzbänder frei einstellbar:** 1 bis 8 Bänder mit eigenen Bereichen in Hertz, z. B. Sub, Bass, Mitten, Höhen. Pro Band wählbar, ob es für ruhige Stellen, Drops und Build-ups zählt.
- **Rollen Synth, Vocal und Hi-Hats:** pro Band anhakbar. Jede Rolle ist eine eigene Quelle für Effekte, die Bänder dahinter lassen sich umbauen, ohne Effekte anzufassen.
- **Tempo-Erkennung repariert:** Bei lautem Bass blieb die Anzeige der Schläge pro Minute (BPM) bei 174 stehen. Jetzt hört die Erkennung auf Snare und Hi-Hats.
- **Soundkarte bleibt auf dem Rechner:** Eingang, Ausgabe, Verstärkung, ASIO, Exklusiv-Modus und Licht-Vorlauf wandern nicht mehr über GitHub auf den anderen PC.

### Effekte und Szenen
- **Längen in Beats und Takten:** Überblendzeit, Anstieg und Abklingen sowie die Längen der Abschnitts-Erkennung lassen sich pro Feld in Sekunden, Beats oder Takten einstellen.
- **Abklingen-Regler bis 11:** Dadurch lassen sich Werte unter einer Sekunde feiner einstellen.
- **Ordner und Schlagwörter:** Effekte in Ordner sortieren (auch Ordner in Ordnern), per Ziehen umordnen, nach Schlagwörtern wie „Drop“ oder „ruhig“ filtern, nach Name oder Änderungsdatum sortieren. Die Auswahlfelder zeigen die Ordner als Gruppen.

### Daten und Updates
- **Git nur noch beim Beenden:** Keine Git-Fehlermeldungen mehr während des Betriebs. Hängt Git (z. B. ein unfertiger Merge), zeigt der Editor oben, was zu tun ist.
- **Installieren und Aktualisieren per Doppelklick:** `install-windows.bat` richtet alles ein, `update-windows.bat` holt den neuen Stand und startet das Programm wieder.

## 26. November 2026 – Live-Ansicht, Gruppen, Segmente, Presets

### Live
- **Live-Ansicht** unter `/live`, auch als App auf Handy und Tablet: Szenen als große Kacheln, Master, Blackout, Einfrieren, Tap, Flash und Strobo zum Halten, Fader der laufenden Szene.
- **Pad-Ansicht:** Szenen und Funktionen als Pads wie auf einem MIDI-Controller (MIDI = Musical Instrument Digital Interface, Standard für Musik-Steuergeräte).
- **Gruppen an und aus** schalten, Flash und Strobo nur auf bestimmte Gruppen.
- **PIN für den Editor:** Die Live-Ansicht bleibt frei bedienbar, am Rechner selbst geht es immer ohne PIN.

### Geräte und Raum
- **Montage an Wand, Decke oder Boden** statt Zahlen für Position und Drehung, mit Wandansicht zum Ziehen.
- **Segmente:** die LEDs eines Geräts aufteilen. Jedes Segment verhält sich wie ein eigenes Gerät, z. B. ein Streifen über zwei Wände.
- **Gruppen verwalten:** anlegen, umbenennen, Geräte per Antippen zuordnen.

### Effekte
- **Strobo** mit Tempo, Blitzdauer, Anzahl und Breite der Streifen, Unschärfe und zufälligen Stellen.
- **Presets:** gespeicherte Varianten eines Effekts wie „Feuer – ruhig“ und „Feuer – wild“, in Szenen pro Eintrag wählbar.

### Audio
- **Ausgänge mithören:** Das Licht reagiert auf alles, was der Rechner abspielt, z. B. Spotify, YouTube oder DJ-Software.

### Bedienung
- **Handy und Tablet:** passendes Layout, größere Knöpfe, lässt sich auf den Startbildschirm legen.
- **Neues Design** mit eigenen Schriften und Symbolen.

## 25. November 2026 – Erste Version · v0.1.0

### Grundlage
- **Geräte finden und direkt ansteuern:** WLED-Geräte im Netz suchen, der Rechner schickt die Bilder direkt an die Lampen. Strom- und Helligkeitsgrenze pro Gerät und Netzteil.
- **Effekt-Editor** mit Ebenen, Mischmodi, Modulation und Vorschau im 3D-Raum. Effekte per KI bauen: Prompt kopieren, Antwort einfügen.
- **Audio:** Live-Eingang oder Datei mit Zeitleiste, Aufnahme, Tempo und Takt, Erkennung von ruhigen Stellen, Build-ups und Drops.
- **Szenen** mit Überblendung, Grundlicht bei Ausfall des Rechners, Farbabgleich pro Gerät, Start mit dem Rechner.

### Latenz und Windows
- **Licht-Vorlauf und „Latenz messen“:** gleichen die Verzögerung über WLAN aus.
- **ASIO** (schneller Soundkarten-Treiber unter Windows) als Schalter im Audio-Tab.
- **Erste Windows-Installation:** Timing, Umlaute und Start per Doppelklick repariert.
