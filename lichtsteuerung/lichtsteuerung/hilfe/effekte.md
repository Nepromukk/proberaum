---
titel: Effekte
reihenfolge: 40
tabs: effekte
suche: Effekt, Ebenen, Stapel, Inspektor, Mischmodus, Modulation, Preset, Einfach, Profi, Variieren, Rückgängig, Abschnitt, nicht Drop, Umkehren, Test ohne Musik, Drop testen, Ordner, Schlagwörter, Vorschau, KI, Kopieren, Solo, Stumm
---

# Kurz

## Das Wichtigste
Ein Effekt besteht aus bis zu 8 Ebenen, die übereinander gemischt werden. Zum Anpassen reicht oft **Einfach**: Vorlage wählen, vier Regler.

## So geht's
1. Oben links **Einfach** wählen, links eine Vorlage antippen und mit Farben, Tempo, Helligkeit und Musik-Reaktion anpassen.
2. **Variieren** würfelt neue Werte in sinnvollen Grenzen, **Zurück zur Vorlage** setzt zurück, **Als neuen Effekt speichern** legt eine Variante an.
3. In **Profi** steht links der Stapel: **M** schaltet eine Ebene stumm, **S** zeigt sie allein in der Vorschau. Antippen öffnet sie rechts im Inspektor.
4. Lange auf einen Regler drücken (oder Rechtsklick) legt eine **Modulation** an, z. B. mit dem Bass. Unten stellst du Quelle und Stärke ein.
5. **Speichern** sichert, **Strg+Z** nimmt die letzte Änderung zurück. Erst **Live schalten** bringt den Effekt auf die Lampen.

## Gut zu wissen
- VORSCHAU: Änderungen erscheinen zuerst nur in der Vorschau. „Live bearbeiten“ zeigt jede Änderung sofort auf den Lampen. **Test ohne Musik** darunter löst Beat, Kick, Drop usw. aus oder hält einen Abschnitt fest, nur in der Vorschau.
- ABSCHNITT: Quellen wie „Drop läuft“ sind 1, solange der Abschnitt läuft. Mit **Umkehren** wird daraus „kein Drop“.
- KOPIEREN: Strg+C im Inspektor kopiert eine Ebene samt Modulationen, Strg+V fügt sie in einem anderen Effekt ein.
- PRESETS: Speichern nur, was anders ist als im Effekt. Änderst du den Effekt, ziehen Presets mit.
- KI: Der Reiter **Mit KI** erstellt einen Prompt für einen KI-Chat, oder Claude Desktop legt Effekte direkt an.

# Ausführlich

## Bibliothek
Links stehen alle Effekte, in **Ordnern** beliebig tief. Am Punkt links ziehen sortiert um, auf einen Ordnerkopf ziehen legt hinein. Die Sortierung lässt sich auf Name oder zuletzt geändert umstellen. **Alle | Musik | Ohne** filtert nach musikreaktiven Effekten. Der Haken **Nur passend zum Soundprofil** blendet Effekte aus, deren Frequenzbänder es im eingestellten Profil nicht gibt. **Schlagwörter** aus dem Editor erscheinen über der Liste als Filter.

## Einfach und Profi
**Einfach** blendet Ebenen, Info und KI aus. Du wählst eine Vorlage und passt sie mit vier großen Reglern an. Gedacht für Gäste und Anfänger, der Browser merkt sich den Modus. **Profi** zeigt den vollen Editor.

## Ebenen: Stapel und Inspektor
Links steht der **Stapel**, die vorderste Ebene oben. Jede Zeile zeigt Art, Farben, Mischmodus, Deckkraft, die Zahl der Modulationen und als Streifen live, was die Ebene gerade beiträgt. Am Griff ziehen sortiert um.

- **M** (stumm) schaltet die Ebene aus und wird gespeichert.
- **S** (Solo) zeigt in der Vorschau nur die Solo-Ebenen, Effekt und Lampen bleiben unverändert. „Solo aus“ hebt es auf.
- Antippen öffnet die Ebene rechts im **Inspektor** mit allen Feldern, Mischmodus und Deckkraft.

## Modulation
Eine Modulation bewegt einen Wert mit einer Quelle: Pegel eines Frequenzbands, Rollen wie Synth oder Vocal, Beat, Kick, Snare, LFO, Zufall oder Fader. Am Regler zeigt ein gestreifter Bereich, wie weit die Quelle ihn schiebt. Anstieg und Abklingen gehen in Sekunden, Beats oder Takten. Takt-Sync reicht von ½ Schlag bis 16 Takte.

Die Abschnitts-Quellen (**Drop läuft**, **Build-up läuft**, **Breakdown läuft**, **Ruhige Phase läuft**, **Normal läuft**, **Stille**) sind 1, solange die Audio-Erkennung in diesem Abschnitt ist, sonst 0. „Normal läuft“ gibt es nur bei Abschnitten „Klassisch“, bei „DnB“ ist sie ausgeblendet. Anders als der Drop-Impuls klingen sie nicht von selbst ab. Der Haken **Umkehren** dreht jede Quelle um (1 − Wert): „Drop läuft“ umgekehrt heißt „immer, wenn kein Drop ist“. Anstieg und Abklingen gelten dabei weiter, damit der Wechsel weich wird.

## Presets
Regler verstellen, **Als Preset speichern …**, Namen geben. Ein Preset speichert nur die Abweichungen. Über das Feld **Preset** oben bearbeitest du ein Preset, Speichern ändert dann nur das Preset. Ebenen hinzufügen oder entfernen geht nur im Effekt selbst.

## Vorschau, Live und Rückgängig
Der Editor arbeitet zuerst an einem Entwurf, der nur in der Vorschau läuft. **Live schalten** bringt ihn auf die Lampen, **Live bearbeiten** zeigt jede Änderung sofort. **Strg+Z** und **Strg+Y** gehen bis zu 100 Schritte zurück und vor, am Tablet die runden Pfeile oben. Der Schalter **3D-Vorschau** aus spart Rechenzeit, die Lampen laufen unverändert weiter.

Unter der Vorschau steht **Test ohne Musik**. Die obere Reihe löst einzelne Impulse aus: Beat, Takt 1, Kick, Snare und den Drop-Impuls. Die untere hält einen Abschnitt fest (Drop, Build-up, Breakdown, ruhige Phase, Normal, Stille), bis du **Echt** wählst. Im Build-up steigt der Build-up-Wert in 8 Sekunden an wie bei echter Musik. So siehst du Musik-Modulationen ohne Musik. Das wirkt nur auf die Vorschau, die Lampen laufen unverändert, und beim Wechsel des Reiters springt es auf „Echt“ zurück.

## Mit KI bauen
Im Reiter **Mit KI** beschreibst du einen Effekt in Worten, kopierst den Prompt in einen KI-Chat und fügst die Antwort wieder ein. Mit Claude Desktop geht es ohne Kopieren: Claude liest eure Effekte und legt neue direkt an, schaltet aber nie etwas live.
