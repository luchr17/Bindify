"""Start: python -m bindify_qt

--version: baut Fenster unsichtbar (offscreen), gibt Version und Aufbauzeit aus, beendet sich sofort.
Dient der Startzeit-Messung im Build (kein sichtbares Fenster) und prüft, dass alle Ansichten, Presets, deren Beispielbilder
und alle Symbole im Bundle sind (Exit 1 sonst).
--selftest: zusätzlich alles, was erst zur Laufzeit geladen wird (Render-Module, Bibliotheken, Blender-Dateien); für den
Rauchtest des gebauten Pakets.
"""
import os
import sys
import time


def _fenster_pruefen():
    """Fenster unsichtbar bauen und Bundle-Inhalt prüfen. Gibt (Meldung bei Fehler oder None, Version) zurück."""
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    from PySide6.QtWidgets import QApplication

    import bindify_qt
    from bindify_qt import stil
    from bindify_qt.app import Fenster

    app = QApplication.instance() or QApplication(sys.argv[:1])
    stil.anwenden(app)                              # wie in ``main``: sonst gilt der Systemstil und die Icons fehlen
    f = Fenster()
    try:
        f.show()
        app.processEvents()
        fehlt = [n for n in ("boegen", "stehend", "anordnung") if n not in f.ansichten]
        ohne_bild = [k.text() for k in f.inspektor.rezept_knoepfe if k.bild_fehlt]
        icons = stil.fehlende_icons()
        presets = len(f.inspektor.rezept_knoepfe)
    finally:
        f.close()                                   # baut Szenen und Dienst sauber ab (kein Absturz beim Beenden)
        app.processEvents()
        stil.cache_leeren()                         # ohne app.exec() kommt kein aboutToQuit: QPixmaps vor QApplication lösen
    if fehlt or ohne_bild or icons or not presets:
        return (f"Bundle unvollständig: Ansichten fehlen {fehlt}, Presets {presets}, Beispielbilder fehlen {ohne_bild}, "
                f"Symbole fehlen {icons}"), bindify_qt.__version__
    return None, bindify_qt.__version__


def _version():
    t0 = time.perf_counter()
    fehler, version = _fenster_pruefen()
    if fehler:
        print(fehler)
        return 1
    print(f"Bindify {version} Start {time.perf_counter() - t0:.2f} s")
    return 0


def _schrift_verkleinern():
    """Wie ``doc.subset_fonts()`` beim PDF-Export: eine eingebaute Schrift mit fontTools auf zwei Zeichen kürzen.
    fontTools lädt seine Tabellen-Module erst hier (dynamisch); fehlen sie im Paket, wirft das."""
    import io

    import pymupdf
    from fontTools import subset, ttLib

    schrift = ttLib.TTFont(io.BytesIO(pymupdf.Font("cjk").buffer))      # eingebaute TrueType-Schrift von MuPDF
    s = subset.Subsetter()
    s.populate(text="Bä")
    s.subset(schrift)
    schrift.save(io.BytesIO())


def _selftest():
    """Alles, was das Programm erst beim Rendern importiert oder liest, muss im Paket stehen."""
    t0 = time.perf_counter()
    fehler, version = _fenster_pruefen()
    probleme = [fehler] if fehler else []
    import importlib
    from pathlib import Path

    for modul in ("bindify.cli", "anordnung", "pymupdf", "numpy", "PIL", "bindify.render_dienst", "bindify.renderer",
                  "bindify.buch", "bindify.boegen", "bindify.kodierung", "buchgeometrie", "plattform", "textebene",
                  "fontTools.subset"):
        try:
            importlib.import_module(modul)
        except Exception as e:
            probleme.append(f"Modul {modul} lässt sich nicht laden: {e}")
    try:
        _schrift_verkleinern()
    except Exception as e:                          # textebene.pdf_speichern schluckt diesen Fehler: hier fällt er auf
        probleme.append(f"Schriften lassen sich nicht verkleinern (fontTools): {e.__class__.__name__}: {e}")
    try:
        from PIL import Image
        from bindify.kodierung import avif_bytes, webp_bytes
        probe = Image.new("RGBA", (8, 8), (120, 140, 160, 200))
        if not webp_bytes(probe, lossless=True) or not avif_bytes(probe):
            probleme.append("WebP/AVIF-Kodierung liefert leere Daten")
    except Exception as e:
        probleme.append(f"WebP/AVIF-Kodierung fehlgeschlagen: {e.__class__.__name__}: {e}")
    from PySide6.QtWidgets import QApplication

    from bindify_qt.app import qt_deutsch
    if qt_deutsch(QApplication.instance()) is None:
        probleme.append("Deutsche Qt-Übersetzung (qtbase_de.qm) fehlt")
    from bindify.konstanten import HERE
    wurzel = Path(HERE)
    for datei in ("blender_szene.py", "buchgeometrie.py", "plattform.py", os.path.join("assets", "hand.blend"),
                  os.path.join("assets", "icon", "bindify_256.png"), "THIRD_PARTY_LICENSES.txt", "LICENSE"):
        if not (wurzel / datei).is_file():
            probleme.append(f"Datei fehlt im Paket: {datei}")
    if probleme:
        print("Selbsttest fehlgeschlagen:\n  " + "\n  ".join(probleme))
        return 1
    print(f"Bindify {version} Selbsttest bestanden ({time.perf_counter() - t0:.2f} s)")
    return 0


def main():
    args = sys.argv[1:]
    if "--selftest" in args:
        return _selftest()
    if "--version" in args:
        return _version()
    from bindify_qt.app import main as app_main

    return app_main(sys.argv)


if __name__ == "__main__":
    sys.exit(main())
