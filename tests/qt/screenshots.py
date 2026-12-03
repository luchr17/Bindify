"""Screenshots der Oberfläche (Hilfsmodul für test_stil.py und test_ansicht_stehend.py, kein Test): das echte Hauptfenster
mit den echten Ansichten (Bögen, Stehend, Anordnung), 1440×900. Alles offscreen per ``grab()``; kein Render, kein Blender.

``QT_QPA_PLATFORM=offscreen python3 tests/qt/screenshots.py``: Bilder der Doku ``docs/bilder/ui_*.png`` (hell) mit dem
erzeugten Testbuch (tests/testbuch.py, keine privaten Daten; Stehend zeigt das Testbuch-Render docs/bilder/stehend.jpg).
``... screenshots.py <Zielordner>``: ``qt_<ansicht>_<hell|dunkel>.png`` mit Fake-Buch (schnell, für Stilvergleiche).
"""
import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:                                      # Aufruf als Skript
    sys.path.insert(0, str(ROOT))

from PIL import Image, ImageDraw
from PySide6.QtWidgets import QApplication

from bindify_qt import stil
from bindify_qt.hauptfenster import Hauptfenster
from bindify_qt.merker import Merker
from bindify_qt.vorschau import pil_zu_qimage, wie_export
from buchgeometrie import aufloesung

ANSICHTEN = ("boegen", "stehend", "anordnung")
SEITE_MM = (148.0, 210.0)                                          # A5


def seite(b, h, nr, ton=(250, 248, 243)):
    bild = Image.new("RGB", (b, h), ton)
    d = ImageDraw.Draw(bild)
    r = b // 10
    d.rectangle([r, r, b - r, int(h * 0.42)], fill=(60 + nr * 11 % 120, 90 + nr * 23 % 110, 120 + nr * 7 % 100))
    for k in range(9):
        y = int(h * 0.5) + k * h // 20
        d.rectangle([r, y, b - r - (k % 3) * b // 6, y + max(2, h // 90)], fill=(70, 70, 74))
    return bild


def doppelseite(nr, b=360, h=520):
    bild = Image.new("RGB", (2 * b + 4, h), (200, 198, 194))
    bild.paste(seite(b, h, nr), (0, 0))
    bild.paste(seite(b, h, nr + 1, (246, 244, 238)), (b + 4, 0))
    return bild


class FakeBuch:
    """Book-Ersatz: 24 Seiten, 12 Bögen, Seiten wachsen mit der Auflösung (wie ein PDF)."""
    page_w_mm, page_h_mm = SEITE_MM

    def __init__(self, pfad):
        self.path = pfad
        self.pages = [(i, None) for i in range(24)]
        self.spreads = [(None, 1)] + [(2 * i, 2 * i + 1) for i in range(1, 12)]

    def ratio(self, idx):
        """Wie ``Buch.ratio``: Anteil des Blocks links."""
        return min(0.94, max(0.06, idx / max(1, len(self.spreads) - 1)))

    def label(self, i):
        return "Seite 1" if i == 0 else f"Seiten {2 * i}–{2 * i + 1}"

    def _groesse(self, dpi):
        return round(SEITE_MM[0] / 25.4 * dpi), round(SEITE_MM[1] / 25.4 * dpi)

    def spread_images(self, idx, dpi):
        b, h = self._groesse(dpi)
        return seite(b, h, idx), seite(b, h, idx + 1)

    def page_image(self, seite_, dpi):
        return seite(*self._groesse(dpi), 3)


def kein_dienst(**_):
    raise AssertionError("Screenshots dürfen keinen Render-Dienst (Blender) starten")


def stehend_bild(b=900, h=600):
    """Platzhalter für den Stehend-Render: Tisch, Schatten, aufgestelltes Buch."""
    bild = Image.new("RGB", (b, h), (236, 234, 230))
    d = ImageDraw.Draw(bild)
    d.ellipse([b * 0.12, h * 0.70, b * 0.88, h * 0.80], fill=(205, 202, 197))
    d.polygon([(b * .22, h * .72), (b * .50, h * .78), (b * .50, h * .20), (b * .22, h * .16)], fill=(250, 248, 243))
    d.polygon([(b * .50, h * .78), (b * .78, h * .72), (b * .78, h * .16), (b * .50, h * .20)], fill=(243, 240, 233))
    return bild


def anordnung_bild(b=900, h=600):
    bild = Image.new("RGB", (b, h), (255, 255, 255))
    d = ImageDraw.Draw(bild)
    for k, (x, y) in enumerate(((.12, .10), (.54, .10), (.12, .40), (.54, .40), (.12, .70))):
        d.rectangle([b * x, h * y, b * (x + .34), h * (y + .25)], fill=(250, 248, 243), outline=(200, 198, 194))
        d.rectangle([b * (x + .03), h * (y + .02), b * (x + .31), h * (y + .12)], fill=(70 + 25 * k, 100, 140))
    return bild


def _anordnung_fuellen(f):
    a = f.ansichten["anordnung"]
    for k in range(5):
        a.buch_hinzufuegen(f"/tmp/Buch {k + 1}.pdf")
    a.modell.zustand_setzen(1, "offen")
    a.modell.drehen(3, 30.0)
    a.waehle(3)


def fenster_bauen(app, ansicht="boegen"):
    f = Hauptfenster(buch_lader=FakeBuch, dienst_fabrik=kein_dienst, merker=Merker())
    f.aktion_auto_vorschau.setChecked(False)                     # niemals Blender anstoßen
    f.resize(1440, 900)
    f.pdf_laden("/tmp/Testbuch Atelier.pdf")
    f.ansichten["boegen"].miniaturen_laden()
    f.show()
    if ansicht == "boegen":
        f.bogen_setzen(2)
        f.vorschau.zeige("vorher")                               # PDF-Doppelseite, im Bildformat gerahmt
        f.inspektor.abschnitte["seiten"].erweitert_knopf.setChecked(True)
        f.inspektor.felder["seiten.kanten"].setze_gesperrt("Nur im Look „Haptisch“ verfügbar.")
    else:
        f.ansicht_waehlen(ansicht)
        if ansicht == "anordnung":
            _anordnung_fuellen(f)
        b, h = aufloesung(f.einst.bild.format, 900)                # Seitenverhältnis wie im Export
        bild = (stehend_bild if ansicht == "stehend" else anordnung_bild)(b, h)
        e = f.einst.export
        f.vorschau.setze_nachher(pil_zu_qimage(wie_export(bild, e.dateiformat, e.jpeg_qualitaet)))
        f.vorschau.zeige("nachher")
    app.processEvents()
    return f


def aufnehmen(schema, pfad, ansicht="boegen"):
    app = QApplication.instance() or QApplication([])
    stil.anwenden(app, schema)
    f = fenster_bauen(app, ansicht)
    f.resize(1440, 900)
    app.processEvents()
    f.grab().save(pfad)
    f.close()
    return pfad


DOKU_BILDER = {"boegen": "ui_oberflaeche.png", "stehend": "ui_stehend.png", "anordnung": "ui_anordnung.png"}


def doku_fenster(app, ansicht, pdf):
    """Hauptfenster mit dem echten Testbuch-PDF (echter Buch-Lader), ohne Render-Dienst."""
    f = Hauptfenster(dienst_fabrik=kein_dienst, merker=Merker())
    f.aktion_auto_vorschau.setChecked(False)                     # niemals Blender anstoßen
    f.resize(1440, 900)
    f.pdf_laden(pdf)
    f.ansichten["boegen"].miniaturen_laden()
    f.show()
    if ansicht == "boegen":
        f.bogen_setzen(3)
        f.vorschau.zeige("vorher")
    elif ansicht == "stehend":
        f.ansicht_waehlen("stehend")
        b, h = aufloesung(f.einst.bild.format, 1200)
        render = Image.open(ROOT / "docs" / "bilder" / "stehend.jpg").convert("RGB")   # Testbuch, mit Blender gerendert
        q = min(render.width / b, render.height / h)
        bw, bh = round(b * q), round(h * q)
        render = render.crop(((render.width - bw) // 2, (render.height - bh) // 2,
                              (render.width + bw) // 2, (render.height + bh) // 2)).resize((b, h), Image.LANCZOS)
        f.vorschau.setze_nachher(pil_zu_qimage(render))
        f.vorschau.zeige("nachher")
    else:
        f.ansicht_waehlen("anordnung")
        a = f.ansichten["anordnung"]
        for _ in range(3):                                        # das geladene PDF ist schon die erste Broschüre
            a.buch_hinzufuegen(pdf)
        a.modell.zustand_setzen(1, "offen")
        a.blaettern(1, 6)                                         # Seitenpille „S. 12–13“ statt „Cover“
        a.waehle(1)
        f.vorschau.zeige("vorher")
    app.processEvents()
    return f


def doku_bilder(ziel=ROOT / "docs" / "bilder"):
    """Schreibt ``docs/bilder/ui_*.png`` (hell). Das Testbuch entsteht in einem Temp-Ordner und verschwindet danach."""
    import tempfile

    from tests.testbuch import erzeuge_testbuch
    app = QApplication.instance() or QApplication([])
    stil.anwenden(app, "hell")
    with tempfile.TemporaryDirectory(prefix="bindify_doku_") as tmp:
        pdf = erzeuge_testbuch(Path(tmp) / "Testbuch.pdf")
        for ansicht, datei in DOKU_BILDER.items():
            f = doku_fenster(app, ansicht, str(pdf))
            f.grab().save(str(Path(ziel) / datei))
            f.close()
            app.processEvents()
            print(Path(ziel) / datei)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        doku_bilder()
    else:
        ziel = sys.argv[1]
        os.makedirs(ziel, exist_ok=True)
        for a in ANSICHTEN:
            for s in ("hell", "dunkel"):
                print(aufnehmen(s, os.path.join(ziel, f"qt_{a}_{s}.png"), a))
