"""Beenden ohne Absturz (LOW-14): Szenen-Items dürfen beim Abbau des Interpreters nicht doppelt freigegeben werden
(EXC_BAD_ACCESS in ``Shiboken::callCppDestructor<QGraphicsPathItem>`` während ``gc.collect``). Läuft in einem eigenen
Prozess, weil nur der Abbau des Interpreters den Fehler zeigt. Offscreen."""
import subprocess
import sys
import textwrap
from pathlib import Path

WURZEL = Path(__file__).resolve().parents[2]

SKRIPT = textwrap.dedent("""
    import gc, os, sys
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    from PIL import Image
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication
    from bindify_qt import stil
    from bindify_qt.app import Fenster
    from bindify_qt.merker import Merker


    class Buch:
        def __init__(self, pfad):
            self.path = pfad
            self.pages = [(i, None) for i in range(6)]
            self.spreads = [(None, 1), (2, 3), (4, 5)]
            self.page_w_mm, self.page_h_mm = 100.0, 150.0

        def page_image(self, seite, dpi):
            return Image.new("RGB", (30, 45), "orange")

        def spread_images(self, idx, dpi):
            return Image.new("RGB", (40, 60), "white"), Image.new("RGB", (40, 60), "gray")


    def kein_dienst(**_):
        raise AssertionError("kein Render in diesem Test")


    def lauf(pdf, schliessen):
        app = QApplication.instance() or QApplication(sys.argv[:1])
        stil.anwenden(app)
        f = Fenster(merker=Merker(), dienst_fabrik=kein_dienst, buch_lader=Buch)
        app.aboutToQuit.connect(lambda: f._dienst.schliessen() if getattr(f, "_dienst", None) is not None else None)
        f.aktion_auto_vorschau.setChecked(False)
        f.show()
        f.pdf_laden(pdf)
        f.ansicht_waehlen("stehend")
        f.verlauf.aendern("stehend.kamera.az", 33.0)           # Grundriss und Seitenansicht neu zeichnen
        f.ansicht_waehlen("anordnung")
        f.ansicht_waehlen("stehend")
        f.verlauf.aendern("stehend.kamera.el", 40.0)
        f.ansicht_waehlen("anordnung")
        f.verlauf.aendern("bild.format", "1:1")                 # Anordnung zeichnet neu
        app.processEvents()
        if schliessen:
            f.close()
        QTimer.singleShot(0, app.quit)
        app.exec()
        return 0


    gc.disable()                                                # Zyklen bleiben bis zum Abbau liegen, wie im Testlauf
    for _ in range(3):                                          # mehrere Fenster: mehr Zyklen, mehr Reihenfolgen
        code = lauf(sys.argv[1], sys.argv[2] == "close")
    gc.enable()
    gc.collect()
    sys.exit(code)
""")


def _lauf(tmp_path, modus):
    pdf = tmp_path / "buch.pdf"
    pdf.write_bytes(b"%PDF-1.4")
    skript = tmp_path / "beenden_skript.py"
    skript.write_text(SKRIPT, encoding="utf-8")
    return subprocess.run([sys.executable, "-X", "faulthandler", str(skript), str(pdf), modus], cwd=WURZEL,
                          env={**__import__("os").environ, "PYTHONPATH": str(WURZEL), "QT_QPA_PLATFORM": "offscreen"},
                          capture_output=True, text=True, timeout=120)


def test_beenden_ohne_closeevent_stuerzt_nicht_ab(tmp_path):
    """Wie SIGTERM: ``app.quit()`` ohne ``closeEvent``, danach räumt der Interpreter auf."""
    r = _lauf(tmp_path, "quit")
    assert r.returncode == 0, f"rc={r.returncode}\n{r.stderr[-1500:]}"


def test_beenden_mit_closeevent_stuerzt_nicht_ab(tmp_path):
    r = _lauf(tmp_path, "close")
    assert r.returncode == 0, f"rc={r.returncode}\n{r.stderr[-1500:]}"
