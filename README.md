<p align="center"><img src="assets/icon/bindify_256.png" width="128" alt="Bindify-Logo"></p>

<h1 align="center">Bindify</h1>

<p align="center">Fotorealistische Buchaufnahmen aus PDF-Seiten, gerendert mit Blender.<br>Für macOS und Windows</p>

<p align="center"><img src="docs/bilder/vorher_nachher.jpg" alt="Links flache PDF-Seiten, rechts derselbe Aufschlag als fotorealistisches Buch, gerendert mit Bindify"></p>

<p align="center"><a href="../../releases/latest"><b>Download für macOS und Windows</b></a> · <a href="docs/anleitung.md">Anleitung</a> · <a href="../../issues/new/choose">Fehler melden oder Wunsch äußern</a></p>

Bindify macht aus den Seiten eines PDFs Studioaufnahmen eines gebundenen Buchs: aufgeschlagene Doppelseiten, Umblättern, Fadenbindung, Cover aus Graupappe, Karton oder Leinen, ein stehendes offenes Buch oder mehrere Broschüren im Raster. Statt eines PDFs gehen auch Bilder. Gerendert wird mit Blender (Cycles), bedient wird Bindify über die App oder die Kommandozeile.

## Funktionen

- **Echte Buchgeometrie:** Lagen aus gefalzten Bögen, Papierstärke und Grammatur, Fadenbindung, Umblättern, Softcover mit Klappen und Hardcover.
- **Cover:** dickes Papier, Graupappe, weißer, schwarzer oder Kraftkarton, Leinen; Motiv gelasert, gedruckt oder geprägt.
- **Papier:** hochweiß, weiß, naturweiß oder creme, matt oder glänzend.
- **Zwei Looks:** *Repro* (originalgetreu, gleichmäßiges Licht) und *Haptisch* (Studiolicht mit Tiefe).
- **Drei Ansichten:** *Bögen* (Doppelseiten einzeln oder als ganzes Buch), *Stehend* (offenes Buch mit Grundriss) und *Anordnung* (mehrere Broschüren im Raster bis 99 × 99, je Buch zugeklappt, aufgeschlagen, mit Rückseite oben oder umgedreht).
- **Presets:** mitgelieferte und eigene, Einstellungen pro Bogen, Projekte speichern, Rückgängig für jede Änderung.
- **Export:** PNG, JPEG, TIFF, WebP, AVIF und PDF mit markierbarem Text. Für JPEG und PDF lässt sich eine Zielgröße in MB vorgeben; Bindify schlägt dazu eine passende, schnellere Renderauflösung vor.
- **Warteschlange:** Renders laufen nacheinander und lassen sich im Warteschlangen-Zentrum umsortieren, ändern, anhalten oder stoppen.
- **Leiser Betrieb:** ein Regler begrenzt die Lüfterdrehzahl stufenlos von 0 bis 100 %, auch während eines Renders. Die Restzeit-Schätzung lernt aus bisherigen Renders.
- **Kommandozeile** für einzelne Bögen, ganze Bücher und Skripte.

## Galerie

| Repro (originalgetreu) | Haptisch (Studiolicht) |
|---|---|
| ![Repro](docs/bilder/repro.jpg) | ![Haptisch](docs/bilder/haptisch.jpg) |
| **Fadenbindung** | **Stehend** |
| ![Fadenbindung](docs/bilder/faden.jpg) | ![Stehend](docs/bilder/stehend.jpg) |
| **Papiertöne und Grammatur** | **Cover-Materialien** |
| ![Papiere](docs/bilder/papiere.jpg) | ![Cover](docs/bilder/cover.jpg) |

## Installation

Bindify steuert Blender im Hintergrund. Blender wird nicht mitgeliefert und muss einmal installiert werden. Danach entweder die fertige App aus den Releases nutzen (empfohlen) oder aus dem Quellcode starten.

### Systemvoraussetzungen

| | macOS | Windows |
|---|---|---|
| System | macOS 14 oder neuer, Apple Silicon (M1–M4) | Windows 10/11, 64 Bit |
| Blender | 5.3 | 5.3 |
| Grafikkarte | Apple-GPU (Metal) | NVIDIA (OptiX/CUDA), AMD (HIP) oder Intel Arc (oneAPI) |
| Speicher | 16 GB RAM empfohlen, ca. 1 GB frei | 16 GB RAM empfohlen, ca. 1 GB frei |

Ohne passende Grafikkarte rendert Blender auf der CPU. Das funktioniert, ist aber deutlich langsamer. Die App weist einmal darauf hin.

### 1. Blender installieren

1. [blender.org/download](https://www.blender.org/download/) öffnen und **Blender 5.3** für dein System laden.
2. Installieren:
   - **macOS:** `.dmg` öffnen und `Blender.app` in den Ordner **Programme** ziehen.
   - **Windows:** Installer (`.msi`) ausführen und den vorgeschlagenen Ordner beibehalten (`C:\Program Files\Blender Foundation\Blender 5.3`). Alternativ im Terminal: `winget install BlenderFoundation.Blender`.
3. Blender einmal starten und wieder schließen. Beim ersten Rendern übersetzt Blender die GPU-Programme, das dauert einmalig ein bis zwei Minuten.

Bindify sucht Blender automatisch an diesen Orten. Liegt Blender woanders, den Ordner mit `blender` bzw. `blender.exe` zur `PATH`-Umgebungsvariable hinzufügen oder den Pfad der Programmdatei in der Umgebungsvariable `BINDIFY_BLENDER` angeben (hat Vorrang). Ist die gefundene Version älter als 5.3, warnt Bindify einmalig.

### 2a. Fertige App (empfohlen)

Die fertige App liegt unter [Releases](../../releases) auf GitHub, ein Login ist nicht nötig.

**macOS**
1. In den [Releases](../../releases) `Bindify-macOS.zip` laden und entpacken.
2. `Bindify.app` in den Ordner **Programme** ziehen. Liegt dort schon eine ältere `Bindify.app`, beim Nachfragen **Ersetzen** wählen. Einstellungen, eigene Presets und die Zuletzt-Liste bleiben erhalten (sie liegen in `~/Library/Application Support/Bindify`).
3. Beim ersten Start warnt macOS, siehe [Erster Start](#erster-start).

**Windows**
1. In den [Releases](../../releases) `Bindify-Windows.zip` laden.
2. Rechtsklick → **Alle extrahieren**, z. B. nach `C:\Programme\Bindify` oder auf den Desktop. Den Ordner vollständig lassen, `Bindify.exe` braucht den Unterordner `_internal`.
3. `Bindify.exe` starten. Zur Warnung von Windows siehe [Erster Start](#erster-start).
4. Optional: Rechtsklick auf `Bindify.exe` → Senden an → Desktop (Verknüpfung erstellen).

### Erster Start

Die App ist nicht von Apple oder Microsoft signiert, deshalb warnt das System beim ersten Öffnen.

- **macOS:** Nach der Warnung **Systemeinstellungen → Datenschutz & Sicherheit** öffnen und unten **Dennoch öffnen** klicken. Rechtsklick → Öffnen reicht seit macOS 15 nicht mehr.
- **Windows:** SmartScreen meldet „Der Computer wurde durch Windows geschützt“. **Weitere Informationen → Trotzdem ausführen** klicken.

### 2b. Aus dem Quellcode

Für Entwicklung oder wenn die fertige App nicht startet.

1. **Python 3.13** installieren:
   - **macOS:** Installer von [python.org](https://www.python.org/downloads/) oder `brew install python@3.13`.
   - **Windows:** Installer von [python.org](https://www.python.org/downloads/), dabei **„Add python.exe to PATH“** anhaken. Alternativ `winget install Python.Python.3.13`.
2. **Git** installieren (macOS: in Xcode-Befehlszeilenwerkzeugen enthalten, `xcode-select --install`; Windows: `winget install Git.Git`) und optional die **GitHub CLI** (`brew install gh` bzw. `winget install GitHub.cli`, danach `gh auth login`).
3. Repo klonen und Umgebung einrichten:

   **macOS**
   ```bash
   gh repo clone luchr17/Bindify    # oder: git clone https://github.com/luchr17/Bindify.git
   cd Bindify
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   python -m bindify_qt
   ```

   **Windows (PowerShell)**
   ```powershell
   gh repo clone luchr17/Bindify    # oder: git clone https://github.com/luchr17/Bindify.git
   cd Bindify
   py -3.13 -m venv .venv
   .venv\Scripts\Activate.ps1      # bei Fehler einmalig: Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
   pip install -r requirements.txt
   python -m bindify_qt
   ```
4. Später erneut starten: in den Ordner wechseln, Umgebung aktivieren (`source .venv/bin/activate` bzw. `.venv\Scripts\Activate.ps1`), `python -m bindify_qt`.

Python-Pakete (aus `requirements.txt`, Versionen fest):

| Paket | Wofür | Nötig für |
|---|---|---|
| PyMuPDF | PDF lesen, Seitenbilder, Export-PDF mit Textebene | App und Kommandozeile |
| Pillow, numpy | Bildbearbeitung | App und Kommandozeile |
| PySide6 | Oberfläche (Qt 6) | App |
| fontTools | verkleinert die Schriften der Textebene im Export-PDF | App und Kommandozeile (ohne: größere PDFs) |
| pytest, pytest-qt | Tests | nur Entwicklung |
| PyInstaller | App bauen | nur Entwicklung |

### Installation prüfen

```bash
/Applications/Bindify.app/Contents/MacOS/Bindify --selftest   # fertige App, macOS
python -m bindify_qt --selftest                               # aus dem Quellcode
```
Der Selbsttest öffnet kein Fenster und endet mit Exit-Code 0, wenn alles vollständig ist.

### Installation mit einer KI (Claude Code o. ä.)

<details>
<summary>Prompt für einen KI-Assistenten mit Terminalzugriff</summary>

Statt die Schritte selbst auszuführen, kannst du einem KI-Assistenten mit Terminalzugriff (z. B. [Claude Code](https://claude.com/claude-code)) diesen Prompt geben. Er fragt vor jeder Installation nach.

```text
Installiere mir Bindify (https://github.com/luchr17/Bindify).
Erkläre kurz jeden Schritt und frag mich, bevor du etwas installierst oder Systemeinstellungen änderst.

1. Ermittle Betriebssystem, Prozessor und Grafikkarte und sag mir, ob die GPU unterstützt wird
   (Apple Silicon/Metal, NVIDIA, AMD, Intel Arc; sonst CPU-Rendering, langsam).
2. Prüfe, ob Blender 5.3 am Standardort installiert ist
   (macOS: /Applications/Blender.app, Windows: C:\Program Files\Blender Foundation\Blender 5.3).
   Falls nicht: installieren (Windows: winget install BlenderFoundation.Blender; macOS: Download von
   blender.org, .dmg öffnen, Blender.app nach /Applications kopieren).
3. Frag mich, ob ich die fertige App oder den Quellcode möchte.
   a) Fertige App: das ZIP für mein System von https://github.com/luchr17/Bindify/releases/latest laden, entpacken
      (macOS: nach /Applications; Windows: kompletten Ordner z. B. nach %LOCALAPPDATA%\Programs\Bindify)
      und eine Desktop-Verknüpfung anlegen. Sag mir, wie ich die Sicherheitswarnung beim ersten Start
      bestätige (macOS: Systemeinstellungen → Datenschutz & Sicherheit → Dennoch öffnen;
      Windows: Weitere Informationen → Trotzdem ausführen).
   b) Quellcode: Python 3.13 und Git installieren falls nötig, Repo klonen,
      virtuelle Umgebung `.venv` anlegen, `pip install -r requirements.txt`.
4. Prüfen: bei 3b `python -m bindify --help` und den Schnelltest mit gesetzter Umgebungsvariable
   QT_QPA_PLATFORM=offscreen: `python -m pytest -m "not blender" -q`. Bei 3a den Selbsttest der App
   (macOS: /Applications/Bindify.app/Contents/MacOS/Bindify --selftest; Windows im App-Ordner:
   (Start-Process .\Bindify.exe -ArgumentList '--selftest' -Wait -PassThru).ExitCode; Exit-Code 0 = in Ordnung)
   und die App einmal starten lassen.
5. Fasse zusammen, was installiert wurde, wo die App liegt und wie ich sie starte.
Ändere keine Dateien im Repo und pushe nichts.
```

</details>

### Häufige Probleme

- **„Blender nicht gefunden“:** Blender liegt nicht am Standardort. Standardort nutzen, Blender-Ordner zum `PATH` hinzufügen oder `BINDIFY_BLENDER` setzen.
- **Erstes Rendering sehr langsam:** Blender übersetzt einmalig die GPU-Programme. Ab dem zweiten Bild geht es schnell.
- **Hinweis „CPU-Rendering“:** Keine unterstützte Grafikkarte gefunden oder Treiber zu alt. Grafiktreiber aktualisieren.
- **Start aus dem Quellcode: „No module named PySide6“:** Umgebung nicht aktiviert oder Pakete fehlen. `.venv` aktivieren, `pip install -r requirements.txt`.
- **App startet nicht:** `--selftest` (siehe oben) prüft das Paket. macOS nennt im Terminal, was fehlt; Windows meldet nur den Exit-Code (0 = in Ordnung).

## Bedienung

Start über `Bindify.app` bzw. `Bindify.exe`, aus dem Quellcode mit `python -m bindify_qt`.

Oben wählst du die Ansicht: **Bögen**, **Stehend** oder **Anordnung**. Links liegt die Leiste der Ansicht, in der Mitte die Vorschau, rechts der Inspektor mit Presets und Einstellungen. Ein gesperrtes Feld nennt den Grund.

- **Öffnen:** ein PDF oder Bilder (PNG, JPEG, TIFF); mehrere Bilder werden ein Buch, eine Seite je Bild.
- **Presets:** *Als Preset speichern …* unter den Kacheln; Rechtsklick auf eine eigene Kachel zum Umbenennen, Überschreiben oder Löschen.
- **Rendern:** Vorschau, dieser Bogen, markierte Bögen oder das ganze Buch. Das Menü nennt die geschätzte Dauer, die Statuszeile Restzeit und Uhrzeit des Endes.
- **Exportieren:** Dateiart und Verwendung wählen, *Digitale Präsentation* (optional mit Zielgröße) oder *Druck / Archiv*. Ist der Render fertig, zeigt ein Banner *Öffnen* und *Im Finder zeigen*.
- **Warteschlange:** Läuft ein Render, kommt jeder weitere in die Warteschlange. Ein Klick auf *Warteschlange* in der Statuszeile (oder ⌘⇧R bzw. Strg+Umschalt+R) öffnet das Warteschlangen-Zentrum.
- **Lüfter:** Der Regler in der Werkzeugleiste setzt die Lüftergrenze; daneben steht die aktuelle Drehzahl. Bindify hält Blender dafür kurz an, gerechnet wird mit allen Kernen.
- **Anordnung:** Pillen zeigen je Broschüre *Cover* oder die Seiten (*S. 12–13*), ‹ › blättert, ⌥/Alt-Ziehen kopiert, *PDF hinzufügen* nimmt weitere Dateien an.
- **Darstellung:** Ansichten mit ⌘1–3 bzw. Strg+1–3, Zoom, Erscheinungsbild Hell/Dunkel/System.

![Ansicht Bögen mit Vorschau und Inspektor](docs/bilder/ui_oberflaeche.png)

| Stehend | Anordnung |
|---|---|
| ![Stehend mit Grundriss](docs/bilder/ui_stehend.png) | ![Anordnung im Raster](docs/bilder/ui_anordnung.png) |

Die Bilder zeigen das Testbuch. Alle Schritte und Einstellungen stehen in der [Anleitung](docs/anleitung.md).

## Kommandozeile

```bash
# Ein Bogen, haptisch, Fadenbindung
python -m bindify buch.pdf --bogen 12 --look haptisch --bindung faden -o bogen12.png

# Stehendes Buch auf weißem Grund, cremefarbenes Papier
python -m bindify buch.pdf --titel stehend --bindung faden --papierton creme --hintergrund weiss -o stehend.png

# Hardcover aufgeklappt (Softcover rechts), danach Bogen 2 mit umgeklapptem Softcover-Rücken; Klappenseite wählbar
python -m bindify buch.pdf --titel hardcover -o hardcover_offen.png
python -m bindify buch.pdf --bogen 2 --klappen vorne --klappen-seite 2 -o klappe.png

# Ganzes Buch als PDF (Text bleibt markierbar)
python -m bindify buch.pdf --ganzes-buch --look repro -o buch_ganz.pdf

# Bogen 3 auf exakt reinem Weiß ohne Bildkante (z. B. für InDesign), Format 21:9
python -m bindify buch.pdf --bogen 3 --hintergrund weiss-nahtlos --format 21:9 -o bogen3.png
```
Alle Optionen: `python -m bindify --help`. Statt `buch.pdf` geht ein einzelnes Bild. Die Ansicht **Anordnung** und mehrere Bilder als ein Buch gibt es nur in der App.

## Wie es funktioniert

```mermaid
flowchart LR
    A[PDF] --> B[Seitenbilder<br/>PyMuPDF]
    B --> C[Blender-Szene<br/>Buchblock, Papier, Licht]
    C --> D[Cycles-Rendering]
    D --> E[Film-Finish<br/>Ton, Korn]
    E --> F[PNG / JPEG / TIFF]
    E --> G[PDF mit Textebene]
```

Die Seiten werden als Bilder auf echte Blattgeometrie gelegt (Lagen aus gefalzten Bögen, Fadenbindung, Deckel aus Pappe). Für den PDF-Export schreibt Blender eine Zuordnung von Seitenposition zu Bildpixel, danach wird der Text des Originals unsichtbar und mitverzerrt über das Render gelegt.

## Lizenzen und Quellen

Bindify ist freie Software unter der AGPL-3.0 (siehe [LICENSE](LICENSE)). Wegen PyMuPDF (AGPL) steht auch Bindify unter dieser Lizenz.

- **PyMuPDF** steht unter der AGPL-3.0.
- **Qt / PySide6** stehen unter der LGPL-3.0. Die App liefert die Qt-Bibliotheken als eigene, austauschbare Dateien mit.
- **fontTools** (MIT), **Pillow** (MIT-CMU), **numpy** (BSD-3-Clause).
- Alle mitgelieferten Komponenten mit Lizenz und Quelle: [THIRD_PARTY_LICENSES.txt](THIRD_PARTY_LICENSES.txt) (liegt auch in der App).
- **Blender** (GPL) wird nicht mitgeliefert.
- Texturen und Hand: Leinen von [Poly Haven](https://polyhaven.com) (CC0), Haut aus dem MakeHuman-Skinpack (CC0).

## Fehler melden und Ideen vorschlagen

Fehler und Wünsche bitte als [Issue auf GitHub](../../issues) melden. Es gibt die Vorlagen **Fehler melden** und **Funktion vorschlagen**. Bitte keine privaten PDFs anhängen, ein Screenshot oder eine kurze Beschreibung genügt.

## Entwicklung

```bash
export QT_QPA_PLATFORM=offscreen     # Qt-Tests ohne sichtbares Fenster (Windows: $env:QT_QPA_PLATFORM="offscreen")
python -m pytest                      # alle Tests (Render-Tests brauchen Blender)
python -m pytest -m "not blender"     # ohne Blender
python -m pytest -m qt                # nur die Qt-Oberfläche (tests/qt/)
python tests/qt/screenshots.py        # Bilder docs/bilder/ui_*.png aus dem Testbuch neu erzeugen
pyinstaller Bindify.spec --noconfirm  # App bauen: dist/Bindify.app bzw. dist/Bindify
```
Die gebaute App prüft sich mit `--selftest` (Bundle vollständig, Exit-Code 0). Wie du mitarbeitest: [CONTRIBUTING.md](CONTRIBUTING.md).

Die Versionsnummer steht in `bindify_qt/__init__.py`.
