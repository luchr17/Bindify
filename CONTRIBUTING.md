# Mitarbeiten an Bindify

Danke für dein Interesse! Fehlerberichte und Ideen sind genauso willkommen wie Code.

## Fehler melden und Ideen vorschlagen

Am einfachsten über ein [Issue auf GitHub](../../issues/new/choose) mit den Vorlagen **Fehler melden** oder
**Funktion vorschlagen**. Bitte keine privaten PDFs anhängen – ein Bildschirmfoto oder ein kleines Beispiel ohne
persönliche Inhalte genügt.

## Code beitragen

1. Repository forken und einen eigenen Branch anlegen.
2. Umgebung einrichten wie im [README](README.md) unter „Aus dem Quellcode“ beschrieben.
3. Kleine, gezielte Änderungen; vorhandene Hilfsfunktionen wiederverwenden; neue Abhängigkeiten bitte vorher in
   einem Issue ansprechen.
4. Neue Logik bekommt einen Test, eine Fehlerbehebung zuerst einen fehlschlagenden Test.
5. Vor dem Pull Request prüfen:

   ```bash
   export QT_QPA_PLATFORM=offscreen
   python -m pytest -m "not blender" -q        # schnelle Tests, ohne Blender
   python -m bindify_qt --selftest
   ```

   Die Render-Tests (`-m blender`, einige Minuten, brauchen Blender 5.3) sind nur nötig, wenn du die Blender-Szene
   oder den Renderer änderst.
6. Pull Request nach `main` öffnen und kurz beschreiben, was sich ändert und warum.

## Aufbau

- `bindify/` – Kern ohne Oberfläche (Buch, Bögen, Renderer, Presets, Export, Einstellungen); `python -m bindify` ist
  die Kommandozeile
- `bindify_qt/` – Qt-Oberfläche (PySide6); die Versionsnummer steht in `bindify_qt/__init__.py`
- `blender_szene.py`, `buchgeometrie.py`, `textebene.py`, `anordnung.py`, `plattform.py` – Blender-Szene, Geometrie
  und Plattformabhängiges
- `Bindify.spec` – App-Build mit PyInstaller; `tests/` – Tests (Qt-Tests unter `tests/qt/`)
- Begriffe und Tooltips der Einstellungen stehen in `bindify/texte.py`; ändert sich die Bedienung, bitte
  [docs/anleitung.md](docs/anleitung.md) mitpflegen.

## Stil

- Code-Bezeichner, Kommentare, Commits und Doku sind auf Deutsch.
- Commit-Nachrichten: `fix: …`, `feat: …`, `test: …`, `docs: …`, `chore: …` – kurz und auf Deutsch.
- Keine privaten Daten committen: eigene PDFs, Renders, Pfade mit Benutzernamen, E-Mail-Adressen. Testdaten erzeugen
  die Tests selbst (`tests/testbuch.py`).

## Lizenz

Mit einem Beitrag stimmst du zu, dass er unter der [AGPL-3.0](LICENSE) wie der Rest von Bindify veröffentlicht wird.
