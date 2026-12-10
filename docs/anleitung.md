# Anleitung

Diese Anleitung beschreibt die App Bindify. Start der fertigen App per Doppelklick, aus dem Quellcode mit `python3 -m bindify_qt` (Windows: `python -m bindify_qt`). Die Kommandozeile steht am Ende.

## Oberfläche im Überblick

- **Oben**: Name des geöffneten PDFs, der Umschalter **Bögen | Stehend | Anordnung**, der **Lüfterregler** (Lüftergrenze 0–100 %) und der Knopf **Rendern**.
- **Links**: die Leiste der gewählten Ansicht. Bögen zeigt die Liste mit Miniaturen, Stehend den Grundriss und die Seitenansicht, Anordnung das Raster.
- **Mitte**: die Vorschau. Mit den Umschaltern *Vorher (PDF)* und *Nachher (Render)* siehst du Original oder Render. Zoom mit dem Mausrad oder mit den Knöpfen unten.
- **Rechts**: der Inspektor. Oben die Presets als Kacheln, darunter die Gruppen (Papier, Umschlag, Bindung, Kamera, Licht …). Jede Gruppe hat einen Bereich *Erweitert*, der eingeklappt ist.
- **Unten**: die Statuszeile. Sie zeigt Meldungen, den Fortschritt eines Renders mit *Abbrechen*, während eines Renders den Link *Warteschlange* (mit wartenden: *Warteschlange: N*, öffnet das Warteschlangen-Zentrum) und *Warteschlange leeren* und nach dem Render *Im Finder zeigen* bzw. *Im Explorer zeigen*.
- **Menüs**: *Ablage* (PDF öffnen, Zuletzt geöffnet, Projekt öffnen und speichern, Beenden), *Bearbeiten* (Rückgängig, Wiederholen, Vorschau aktualisieren, Vorschau automatisch aktualisieren), *Darstellung* (Ansichten ⌘1–3 bzw. Strg+1–3, Vergrößern, Verkleinern, Einpassen ⌘0 bzw. Strg+0, Erscheinungsbild *Wie das System*, *Hell*, *Dunkel*), *Hilfe*.

## Schritt für Schritt

### 1. PDF oder Bilder öffnen

1. *Ablage → PDF öffnen …* wählen (⌘O bzw. Strg+O) oder die Datei in das Fenster ziehen. Auf dem Mac geht auch: Datei aufs Bindify-Symbol im Dock ziehen oder ein Projekt (`*.bindify`) doppelklicken.
2. Das PDF kann aus Einzelseiten oder aus Druckbögen bestehen.
3. Statt eines PDFs gehen auch Bilder (PNG, JPEG, TIFF). Mehrere Bilder zusammen gewählt oder gezogen werden **ein** Buch: eine Seite je Bild, sortiert nach Dateiname („2.png“ vor „10.png“). PDFs und Bilder lassen sich nicht mischen.
4. Die Statuszeile zeigt die Zahl der Bögen, z. B. „13 Bögen“. Lässt sich die Datei nicht öffnen, steht der Grund in der Statuszeile.
5. *Ablage → Zuletzt geöffnet* listet die letzten Dateien.

### 2. Preset wählen

1. Im Inspektor oben die Preset-Kacheln ansehen. Jede Ansicht zeigt ihre eigenen, z. B. *Studio Repro weiß*, *Haptisch dunkel*, *Freisteller InDesign* (Bögen), *Stehend weiß* (Stehend) oder *Portfolio Anordnung 2×3* (Anordnung).
2. Ein Klick auf eine Kachel setzt nur die Felder, die zu diesem Preset gehören.
3. Das Preset lässt sich mit *Rückgängig* zurücknehmen.

**Eigene Presets**
1. Einstellungen wählen und unter den Kacheln **Als Preset speichern …** klicken. Name und optional eine Beschreibung eingeben.
2. Das Preset erscheint als Kachel mit der Marke *Eigen* in der Ansicht, in der es gespeichert wurde.
3. **Rechtsklick** auf eine eigene Kachel: *Umbenennen …*, *Mit aktuellen Einstellungen überschreiben* oder *Löschen*. Löschen fragt nach und lässt sich nicht rückgängig machen. Eingebaute Presets lassen sich nicht ändern.
4. Eigene Presets liegen in den App-Einstellungen (macOS: `~/Library/Application Support/Bindify/rezepte_eigene.json`, Windows: `%APPDATA%\Bindify\rezepte_eigene.json`).

### 3. Einstellungen im Inspektor

1. Die Gruppen mit den Hauptfeldern sind offen. Für Feinheiten *Erweitert* aufklappen.
2. Schieber haben eine Endbeschriftung (z. B. *dünn … schwer*). Das Zahlenfeld zeigt die Einheit.
3. Fährst du mit der Maus über ein Feld, erklärt ein Tooltip in einem Satz, was sich sichtbar ändert.
4. Ein gesperrtes Feld ist ausgegraut. Der Grund steht darunter, z. B. „Nur mit Bildstil Haptisch verfügbar.“ oder „Einband gibt es nur bei Bogen 1.“
5. **Bildstil**: *Repro* zeigt die Seiten flach von oben und ist schnell. *Haptisch* zeigt das Buch schräg mit Studiolicht und Schatten.

### 4. Bögen markieren und einzeln einstellen (Ansicht Bögen)

1. Bogen in der Liste links wählen. Mit den Pfeiltasten blätterst du.
2. **★ Markieren** oder die Leertaste setzt den Bogen auf die Liste für *Markierte …* im Rendern-Menü.
3. Änderungen im Inspektor gelten standardmäßig für das ganze Buch. Soll eine Änderung nur für den gewählten Bogen gelten, klickst du zuerst auf **Nur für diesen Bogen** (der Schalter geht beim Bogenwechsel wieder aus). Die Liste markiert den Bogen dann mit „● eigene Einstellungen“.
   Beim Ziehen der Schieber *Klappenbreite* und *Buchgröße im Bild* zeigt „Vorher“ sofort eine gestrichelte Linie an Falz bzw. Rand, ganz ohne Rendern.
   Der **Lüfterregler** oben rechts stellt stufenlos ein, wie schnell sich der Lüfter höchstens drehen soll: 0–100 % der Höchstdrehzahl, die Grenze steht rechts in der Kapsel (z. B. *49 %*). Ein feiner Strich auf dem Regler zeigt, wo der Lüfter gerade dreht; die genauen Werte stehen im Tooltip (alle 2 s neu gelesen, auch ohne Render). Dreht der Lüfter schneller, pausiert Bindify Blender länger und rechnet in kürzeren Takten, bis er wieder darunter liegt. Weniger ist leiser, rechnet aber länger; 100 % heißt keine Grenze. Bei 0 % drosselt Bindify, sobald der Lüfter überhaupt anläuft, und gibt wieder frei, wenn er steht; das rechnet sehr langsam, und Macs, deren Lüfter nie ganz stehen, rechnen dann dauerhaft gedrosselt.

   Die kleinen Wörter *Leise | Normal | Schnell* auf dem Regler dienen nur der Orientierung. Blender rechnet immer mit allen Kernen, etwas unter der Priorität der Oberfläche; gebremst wird ausschließlich über die Lüftergrenze. Das gilt für Bögen, Stehend und Anordnung gleichermaßen; solange Bindify bremst, steht *Lüfter bremst* in der Fortschrittszeile. Eine neue Grenze gilt sofort, auch mitten in einem Bogen: Liegt der Lüfter darüber, bremst Bindify gleich voll, liegt er deutlich darunter, rechnet Blender gleich wieder frei.

   Es ist eine weiche Grenze: Bindify steuert den Lüfter nicht selbst, macOS kann kurz darüber gehen. Ein Zug am Regler ist ein Schritt für *Rückgängig*; die Pfeiltasten verstellen ihn um 1 % (mit Umschalt um 5 %). Unter Windows gibt es keine Lüfterwerte, dort wirken nur Kerne und Priorität.
4. *Für alle übernehmen* kopiert die Einstellungen dieses Bogens auf alle Bögen. Das lässt sich mit *Rückgängig* zurücknehmen.
5. *Eigene Einstellungen entfernen* setzt den Bogen wieder auf die gemeinsamen Werte.

### 5. Stehend mit Grundriss

1. Ansicht **Stehend** wählen. Links stehen der **Grundriss (von oben)** und die **Seitenansicht (Höhe)**.
2. Kamera und Lichter ziehen. Werte rechts im Inspektor ändern dieselben Größen.
3. Doppelklick auf ein Licht schaltet es an oder aus.
4. Das Preset *Stehend weiß* liefert einen Ausgangspunkt.

### 6. Anordnung mit Raster

1. Ansicht **Anordnung** wählen. Links liegt das Raster.
2. **Broschüre hinzufügen …** öffnet die PDF-Auswahl. Die Broschüre landet in einer freien Zelle.
3. Broschüre auf eine Zelle ziehen. Ist die Zelle belegt, tauschen die beiden Broschüren den Platz.
4. Mit **Am Raster einrasten** (Gruppe Raster im Inspektor) rasten Broschüren beim Ziehen am Raster ein. Ohne Einrasten lassen sie sich frei verschieben, solange der Aufschlagbereich frei bleibt.
5. **Kopieren**: mit gehaltener ⌥-Taste (Windows: Alt) ziehen. Die Kopie landet am Zielort, das Original bleibt.
6. **Drehen**: den blauen Griff über der gewählten Broschüre ziehen. Mit gehaltener Umschalttaste rastet die Drehung in 15°-Schritten.
7. **Ins Raster** setzt die gewählte Broschüre in die nächste freie Zelle. **Entfernen** (oder Entf) nimmt sie weg. *Esc* bricht ein Ziehen ab.
8. Jede Broschüre zeigt eine Pille mit dem, was zu sehen ist: *Cover*, *Rückseite*, *Cover + Rückseite* oder die Seiten, z. B. *S. 12–13*. Aufgeschlagene Broschüren haben kleine Pfeile **‹ ›**: ein Klick zeigt die vorherige bzw. nächste Doppelseite.
9. Unter dem Raster liegt immer das Feld **PDF hinzufügen**: klicken oder PDFs bzw. Bilder hineinziehen.
10. **PDF ändern …** (Gruppe *Gewählte Broschüre*) ersetzt das PDF der gewählten Broschüre. Platz und Einstellungen bleiben.
11. Spalten, Reihen und Abstand stellst du in der Gruppe Raster ein.
12. Jede aufgeschlagene Broschüre bekommt einen reservierten Platz für den Falz. Andere Broschüren rücken nicht hinein. Ist kein Platz frei, meldet die Leiste das.
13. Je Broschüre gibt es eigenes PDF, eigenen Zustand (*Zugeklappt, Cover*; *Zugeklappt, Rückseite*; *Umgedreht, Cover und Rückseite*: in der Mitte aufgeschlagen, Seiten nach unten, Cover, Rücken und Rückseite liegen flach nebeneinander; oder *Aufgeschlagen*), Bogen, Drehung und eigene Cover-, Bindungs- und Papiereinstellungen. Die Abschnittstitel im Inspektor sagen, was für alle gilt und was nur Vorgabe für neue Broschüren ist.
14. Umblättern, Einlegeblatt, Hand, Stehend und Text-PDF gibt es in Anordnungen nicht.
15. Die Anordnung wird mit dem Projekt gespeichert (siehe Schritt 9).

**Speicherbedarf**: 12 offene Broschüren in Güte *Hoch* brauchen etwa 3 Minuten und rund 8 GB Arbeitsspeicher.

### 7. Rendern

Der Knopf **Rendern** öffnet ein Menü:

| Menüpunkt | Was passiert | Kürzel |
|---|---|---|
| Vorschau aktualisieren | Kleines Bild des gewählten Bogens | ⌘↩ bzw. Strg+Enter |
| Dieser Bogen … | Bogen als Bild oder PDF speichern | ⌘R bzw. Strg+R |
| Markierte … | Alle mit ★ markierten Bögen speichern | |
| Ganzes Buch … | Vorderseite, alle Innenbögen und Rückseite mit gleichem Bildausschnitt | |

Jeder Eintrag zeigt beim Darüberfahren die geschätzte Dauer, z. B. *Ganzes Buch: ca. 14 Min.* Die Schätzung lernt aus den bisherigen Renders, getrennt nach Güte, Pixeln, Bildstil und Render-Tempo, und bleibt über einen Neustart erhalten.

Jeder Export öffnet zuerst das kleine Fenster **Exportieren**:

- **Dateiart**: PNG, JPEG, TIFF, WebP, AVIF und, in der Ansicht Bögen, PDF (Stehend und Anordnung haben kein PDF). Vorgewählt ist die zuletzt benutzte.
- **Verwendung**:
  - *Digitale Präsentation* (Vorgabe): kleine Datei, scharfe Schrift (JPEG-Qualität 85 ohne Farbunterabtastung 4:4:4, volle Pixel). Optional mit Häkchen *Zielgröße begrenzen* in MB (JPEG und PDF). Daneben steht, worauf sie sich bezieht: *für die ganze PDF* (Ganzes Buch als PDF), *je PDF* (Markierte als PDF, eine Datei je Bogen), *je Bild* (Markierte oder Ganzes Buch als JPEG) oder *für das Bild* bzw. *für die PDF* (ein Bogen). Bindify rendert wie immer und sucht danach bei voller Pixelzahl die beste Qualität, die in die Größe passt (Qualität 75 bis 95, ab 85 mit 4:4:4; ein PDF hat eine Qualität für alle Seiten). Reicht selbst Qualität 75 nicht, verkleinert es alle Bilder des Exports gleich in Schritten von 10 % (alle Seiten behalten dieselben Pixelmaße), zunächst bis 2400 px lange Kante. Passt selbst das nicht (z. B. ein ganzes Buch mit vielen Bögen als PDF), hat die Zielgröße Vorrang: Bindify senkt die Qualität bis 50 und verkleinert notfalls weiter bis 1200 px lange Kante. Nur wenn auch das nicht reicht, speichert es diese kleinste Fassung und nennt ihre echte Größe, z. B. *Ziel 10 MB nicht erreichbar – Ergebnis 14 MB*. Der Text im PDF bleibt durchsuchbar. Ist die Zielgröße so klein, dass die eingestellten Pixel danach ohnehin stark komprimiert würden (z. B. ein ganzes Buch als PDF in wenigen MB), bietet Bindify darunter an, mit weniger Pixeln zu rendern, etwa *Mit 2600 statt 4000 px rendern (ca. 58 % schneller)*. Der Vorschlag rechnet so viele Pixel, wie bei JPEG-Qualität um 90 in die Größe passen, nie unter 2400 px. Das spart Renderzeit und hält den Lüfter leiser. Das Häkchen gilt nur für diesen Export und bleibt gemerkt; die Zeile *Auflösung* zeigt dann die neue Kante.
  - *Druck / Archiv*: Dateigröße egal, hebt die Auflösung automatisch auf mindestens 6000 px an (~300 dpi je A4-Seite im Repro-Look) und kodiert mit der JPEG-Qualität aus *Export → Erweitert* (4:4:4). Bei PDF und WebP lässt sich zusätzlich *Verlustfrei* wählen (Flate/PNG im PDF bzw. verlustfreies WebP, sehr groß, null Artefakte).
- **Auflösung**: zeigt live die wirksame lange Kante in Pixeln und die daraus resultierende Seiten-Auflösung (z. B. *4000 px · ca. 198 dpi je Seite* bzw. *6000 px · ca. 298 dpi je Seite*).

Verwendung und Zielgröße merkt sich Bindify für das nächste Mal. **Weiter …** öffnet den Speichern-Dialog für Ort und Name; die Endung folgt der Dateiart. Tippst du eine andere Endung (`bild.png`), gilt sie. Bei *Markierte …* und *Ganzes Buch …* als Bilder landen die Dateien im gewählten Ordner, der Name ist ihr Anfang (`Name001.png` bzw. `Name_Bogen_001.png`).

1. Die Vorschau aktualisiert sich nach jeder Änderung, solange *Vorschau automatisch aktualisieren* unter *Bearbeiten* aktiv ist. Ausschalten spart Rechenzeit.
2. Fortschritt, Restzeit und voraussichtliches Ende stehen in der Statuszeile, z. B. *noch 12 Min. 10 Sek. · fertig ca. 11:42*. Rechts steht, wo der Render gerade ist, z. B. *Rendere Bogen 5 von 24*. *Abbrechen* beendet den Lauf. Am Ziel bleibt dann nichts zurück.
3. **Warteschlange**: Läuft schon ein Render, kommt jeder weitere (*Dieser Bogen …*, *Markierte …*, *Ganzes Buch …*, Stehend, Anordnung) in die Warteschlange und rendert danach. Nur *Vorschau aktualisieren* ist währenddessen gesperrt. Die Statuszeile zeigt *Warteschlange: N* mit der geschätzten Dauer; ein Klick darauf (oder *Rendern ▸ Warteschlange …*, Strg/Cmd+Umschalt+R) öffnet das **Warteschlangen-Zentrum**:
   - oben der laufende Render mit Fortschritt und **Stoppen** (bricht nur ihn ab, die wartenden laufen weiter),
   - **Warteschlange anhalten**: nach dem laufenden startet nichts Neues, neue Renders sammeln sich; Haken weg, und es geht weiter,
   - die wartenden Aufträge: Reihenfolge per Ziehen, **↑**/**↓** oder **Als Nächstes** ändern,
   - **Ändern …** (oder Doppelklick): Dateiart, Verwendung und Speicherort neu wählen,
   - **Aktuelle Einstellungen**: übernimmt, was jetzt im Inspektor steht (gleiche Bögen, gleiches Ziel); geht nicht mehr, wenn inzwischen ein anderes PDF geladen ist,
   - **Entfernen** bzw. **Alle entfernen** (wie *Warteschlange leeren*).
   - Tastatur und Maus: Rechtsklick auf einen Auftrag zeigt alle Befehle, Rechtsklick auf den laufenden Render *Stoppen*. Entf/⌫ entfernt, ↩ oder Doppelklick ändert, Cmd+↑/↓ verschiebt, Cmd+Umschalt+↑ setzt an die Spitze, Cmd+. stoppt (Windows: Strg statt Cmd). Mehrere Aufträge lassen sich mit Cmd/Umschalt wählen und zusammen ziehen. Das Fenster merkt sich Größe und Lage.
4. Ist der Render fertig, erscheint über der Vorschau ein grünes Banner *Fertig: Dateiname* mit **Öffnen** und **Im Finder zeigen** bzw. **Im Explorer zeigen**; auf dem Mac hüpft das Dock-Symbol einmal. Das Banner bleibt, bis du es mit × schließt oder der nächste Render startet. Nach einem Fehler oder Abbruch erscheint es nicht.
5. In der Ansicht Anordnung ist **Rendern** aus, solange keine Broschüre im Raster liegt.

### 8. Rückgängig

- *Bearbeiten → Rückgängig* (⌘Z bzw. Strg+Z) nimmt den letzten Schritt zurück. *Wiederholen* (⇧⌘Z bzw. Strg+Umschalt+Z) holt ihn zurück.
- Auch Presets, *Für alle übernehmen* und Änderungen in der Anordnung (Hinzufügen, Verschieben, Drehen) sind Schritte. Ein Ziehen zählt als ein Schritt.

### 9. Projekt speichern

1. *Ablage → Projekt speichern …* (⌘S bzw. Strg+S) wählen.
2. Die Datei `*.bindify` enthält PDF-Pfad, Einstellungen, Abweichungen je Bogen, Markierungen und die Anordnung.
3. *Ablage → Projekt öffnen …* lädt die Datei wieder.

## Einstellungen im Überblick

Gilt in der App und, soweit es eine Option gibt, in der Kommandozeile.

**Look**
- *Repro*: originalgetreue Wiedergabe der Seiten, Blick von oben, schnell.
- *Haptisch*: Studiolicht, Perspektive, Schärfentiefe; Kamera, Licht, abhebende Blattkanten, Umblättern und Hand.

**Seiten**: *Wölbung* ist ein echtes Maß in Millimetern (0–12 mm, Standard 4 mm): so hoch wölbt sich das oberste Blatt etwa über den Block. Dünnes Papier wölbt sich stärker, dickes weniger. *Lockerheit* verteilt einen Teil der Wölbung auf die obersten Blätter.

**Papier** (gilt fürs ganze Buch): Papierton (hochweiß bis creme), Grammatur (60–200 g/m², bestimmt Blattdicke, Steifigkeit und Durchscheinen), Oberfläche (matt, glänzend). Die Buchdicke folgt automatisch der Seitenzahl und der Grammatur, kann aber von Hand gesetzt werden. Die Seitenbilder werden automatisch auf den Papierton abgestimmt, damit Grafiken auch auf warmem Papier neutral und kräftig bleiben.

**Cover** (gilt fürs ganze Buch): Material (ohne Umschlag, dickes Papier, Graupappe, weißer Karton, Kraftkarton, schwarzer Karton, Leinen), Stärke (0,3–4 mm), Motiv (gelasert, gedruckt, geprägt), bei Graupappe der Ton, bei Leinen die Farbe.

**Einband und Bindung** (nur Bogen 1): *Cover rechts im Aufschlag*, *Nur Cover*, *Mitte, umgedreht*, *Hardcover aufgeklappt*. Bindung *Fadenbindung* baut den Block aus Lagen mit Heftfaden.

**Klappen** (gilt fürs ganze Buch): *Klappen* (vorne, hinten, beide), *Klappenbreite* und *Klappenseite*. Die Klappe trägt die gewählte Buchseite (Nummer wie „S. n“). Auto zeigt die Seite, die die Klappe überdeckt: der Seitentext läuft über die Klappe weiter. Eine andere Nummer druckt deren Außenstreifen auf die Klappe.

**Bildfolge Hardcover → Softcover → umgeklappter Rücken**:
1. Hardcover zu: Ansicht *Nur Cover* (`--titel zu`), Material z. B. *Weißer Karton* oder *Graupappe*.
2. Hardcover aufgeklappt (Bogen 1): Ansicht *Hardcover aufgeklappt* (`--titel hardcover`). Links liegt die Deckel-Innenseite im Deckelmaterial (*Cover-Material*, Farbe wie gewählt). Sichtbar ist nur das Vorsatzpapier, das vom Block über die Falznut auf den Deckel hängt. Der Klebestreifen darunter bleibt verdeckt. Rechts liegt das Softcover mit Seite 1 außen. Klappen gibt es hier nicht.
3. Erster Innenbogen (Bogen 2): Ansicht *Cover rechts im Aufschlag*, *Klappen* = vorne. Das Softcover-Außenbild ist nirgends mehr zu sehen, die Innenseite ist Papier. Der Softcover-Rücken liegt als Klappe links umgeklappt mit dem Seitentext darauf. Mit *Klappenseite* wählst du eine andere Seite.

Beispiel: `python -m bindify buch.pdf --bogen 2 --klappen vorne --klappen-seite 7 -o bogen2.png`

**Export & Bild**: Güte, Pixel der langen Kante, Seitenverhältnis, *Filmkorn* (unter *Bild → Erweitert*: *Auto* lässt Repro glatt für scharfe Schrift und deutlich kleinere Dateien, gibt Haptisch eine dezente Struktur auf Buch und Schatten; *Aus*, *Dezent*, *Stark*) und (unter *Export → Erweitert*) die JPEG-Qualität des Modus *Druck / Archiv*. Dateiart und Verwendung wählst du erst beim Exportieren (siehe Rendern). Das Seitenverhältnis wählst du aus den Vorgaben (**Auto**, 3:2, 4:5, 1:1, 16:9) oder gibst es frei ein: als Verhältnis wie `21:9` oder `2,35:1`, als Maße wie `297x210`. Erlaubt ist alles von 1:10 bis 10:1. **Auto** (Standard der Presets „Studio Repro“ und „Freisteller“) passt das Bild dem aufgeschlagenen Buch an: Das Buch füllt die eingestellte Buchgröße der Breite, der Rand ist rundum gleich breit. Bei Haptisch und Stehend gilt 3:2. Macht ein festes Format das Buch deutlich kleiner als die Buchgröße, schlägt der Inspektor „Auto“ vor. Beim PDF-Export bleibt der Text der Seiten markier- und durchsuchbar (nicht der Text der Cover, nicht verdeckte Stellen).

## Kommandozeile

Hintergrund: *Weiß nahtlos* ist die Option für Layouts (Hintergrund-Option in der Oberfläche, CLI `--hintergrund weiss-nahtlos`). Das Bild ist überall exakt reines Weiß, nur Buch und Schatten sind sichtbar. Es gibt keine Kante am Bildrand, etwa für InDesign. *Transparent* speichert den Schatten als Transparenz (PNG/TIFF/WebP/AVIF, Buch deckend). Bei JPEG und PDF wird daraus automatisch *Weiß nahtlos*.

Beispiel: `python -m bindify buch.pdf --bogen 3 --hintergrund weiss-nahtlos --format 21:9 -o bogen3.png`. Das Format akzeptiert dieselben Eingaben wie in der Oberfläche.

Eingabe ist ein PDF oder ein einzelnes Bild. Mehrere Bilder als ein Buch und die Ansicht **Anordnung** gibt es nur in der App. `-o` bestimmt das Format über die Endung (`.png`, `.jpg`, `.tif`, `.webp`, `.avif`, `.pdf` mit markierbarem Text); mit `--ganzes-buch` ein `.pdf` oder ein Ordner.

Wichtige Optionen (alle mit `--help`): `--bogen`, `--look`, `--filmkorn` (`auto`, `aus`, `dezent`, `stark`), `--hintergrund`, `--format`, `--titel` (`innen`, `zu`, `hardcover`, `mitte`, `stehend`), `--woelbung` (mm), `--tempo` (`leise`, `normal`, `schnell`), `--luefter-grenze` (Prozent, 100 = keine Grenze), `--klappen`, `--klappen-breite`, `--klappen-seite`, `--bindung faden`, `--papierton`, `--grammatur`, `--oberflaeche`, `--cover-material`, `--cover-staerke`, `--cover-farbe`, `--cover-motiv`, `--ganzes-buch`, `--qualitaet`, `--pixel`, `-o`.

## Fehlersuche

- **„Blender nicht gefunden“**: Blender 5.3 installieren (Windows: Standardordner unter *Programme*; macOS: Ordner *Programme*) oder `blender` in den Pfad legen.
- **Rendern dauert sehr lang**: ohne passende Grafikkarte läuft Blender auf der CPU. Die Qualität *Vorschau* verwenden.
- **Start aus dem Quellcode scheitert, Modul `PySide6` fehlt**: `pip install -r requirements.txt` im aktivierten `.venv` ausführen.
- **App startet nicht oder ein Teil fehlt**: Im Terminal prüft `/Applications/Bindify.app/Contents/MacOS/Bindify --selftest` das Paket und nennt, was fehlt. Windows (PowerShell im App-Ordner): `(Start-Process .\Bindify.exe -ArgumentList '--selftest' -Wait -PassThru).ExitCode` zeigt nur den Exit-Code (0 = in Ordnung).
- **Pfade mit Umlauten oder Leerzeichen** sind erlaubt.
