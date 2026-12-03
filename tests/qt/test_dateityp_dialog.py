"""Dateiformat im Fenster „Exportieren“ und Speichern-Dialog: Dateitypen je Ansicht, Endung entscheidet, gemerkter Standard, kein Inspektorfeld."""
import os

import pytest

from bindify import projekt as projektdatei
from bindify.einstellungen import Einstellungen
from bindify_qt import widgets
from bindify_qt.hauptfenster import Hauptfenster
from bindify_qt.merker import Merker
from bindify_qt.widgets import Dialoge, ziel_mit_format
from tests.qt.test_hauptfenster import (FakeBuch, FakeDialoge, RenderDienst, _bis, _geladen, dialoge, fenster,  # noqa: F401
                                        rahmen)

pytestmark = pytest.mark.qt
ALLE = ("PNG", "JPEG", "TIFF", "WebP", "AVIF", "PDF")
OHNE_PDF = ("PNG", "JPEG", "TIFF", "WebP", "AVIF")


# ------------------------------------------------------------------ Endung gegen Dateityp
@pytest.mark.parametrize("eingabe, filter_, formate, erwartet", [
    ("/a/bild.jpg", "PNG", ALLE, ("/a/bild.jpg", "JPEG")),        # getippte Endung gewinnt
    ("/a/bild.JPEG", "TIFF", ALLE, ("/a/bild.JPEG", "JPEG")),
    ("/a/bild.tiff", "PNG", OHNE_PDF, ("/a/bild.tiff", "TIFF")),
    ("/a/bild.webp", "PNG", ALLE, ("/a/bild.webp", "WebP")),
    ("/a/bild.avif", "PNG", OHNE_PDF, ("/a/bild.avif", "AVIF")),
    ("/a/bild", "TIFF", ALLE, ("/a/bild.tif", "TIFF")),           # ohne Endung: die des Dateityps
    ("/a/bild.v2", "JPEG", ALLE, ("/a/bild.v2.jpg", "JPEG")),     # fremde Endung bleibt Teil des Namens
    ("/a/bild.pdf", "PNG", OHNE_PDF, ("/a/bild.pdf.png", "PNG")),  # PDF gibt es hier nicht
    ("/a/buch.pdf", "PNG", ALLE, ("/a/buch.pdf", "PDF")),
])
def test_endung_entscheidet_ueber_den_dateityp(eingabe, filter_, formate, erwartet):
    assert ziel_mit_format(eingabe, filter_, formate) == erwartet


class FakeDateiDialog:
    """Ersatz für QFileDialog (offscreen hängt ein echter modaler Dialog): merkt sich Filter und liefert eine Eingabe."""
    eingabe, letzter = "", None
    AcceptSave, AnyFile = 1, 0

    def __init__(self, parent, titel, start):
        FakeDateiDialog.letzter = self
        self.start, self.filter, self.suffix = start, None, None

    def setAcceptMode(self, m): pass
    def setFileMode(self, m): pass
    def setNameFilters(self, f): self.filter = list(f)
    def setDefaultSuffix(self, s): self.suffix = s
    def exec(self): return 1
    def selectedFiles(self): return [self.eingabe]


def test_speichern_dialog_ohne_typliste_endung_folgt_der_dateiart(monkeypatch, tmp_path):
    monkeypatch.setattr(widgets, "QFileDialog", FakeDateiDialog)
    FakeDateiDialog.eingabe = str(tmp_path / "Mappe")
    d = Dialoge()
    d.startordner = str(tmp_path)
    assert d.ziel_datei(None, "Mappe", OHNE_PDF, "JPEG") == str(tmp_path / "Mappe.jpg")
    dlg = FakeDateiDialog.letzter
    assert dlg.filter is None                                      # keine Liste der Dateitypen mehr
    assert dlg.start == str(tmp_path / "Mappe.jpg") and dlg.suffix == "jpg"
    assert d.startordner == str(tmp_path)
    FakeDateiDialog.eingabe = str(tmp_path / "Mappe.tif")          # getippte Endung gewinnt
    assert d.ziel_datei(None, "Mappe", OHNE_PDF, "JPEG") == str(tmp_path / "Mappe.tif")


# ------------------------------------------------------------------ Dateitypen je Ansicht
@pytest.mark.parametrize("ansicht, art, formate", [
    ("boegen", "bogen", ALLE), ("boegen", "buch", ALLE), ("boegen", "markierte", ALLE),
    ("stehend", "bogen", OHNE_PDF), ("anordnung", "bogen", OHNE_PDF),
])
def test_dateitypen_je_ansicht(fenster, dialoge, tmp_path, monkeypatch, ansicht, art, formate):
    _geladen(fenster, tmp_path)
    fenster.markierungen = {0}
    fenster.ansicht_waehlen(ansicht)
    a = fenster.aktive_ansicht
    monkeypatch.setattr(a, "kann", lambda x: True)                 # Anordnung: auch ohne Broschüre im Raster fragen
    monkeypatch.setattr(a, "auftraege", lambda x: [object()])
    dialoge.ziel = None                                            # Dialog abgebrochen: es rendert nichts
    fenster.rendern(art)
    assert dialoge.export_frage[0] == formate                      # Fenster „Exportieren“ bietet diese Dateiarten
    assert dialoge.vorschlag[1] == formate


def test_pdf_als_letztes_format_waehlt_in_stehend_png_vor(fenster, dialoge, tmp_path):
    _geladen(fenster, tmp_path)
    fenster.einst.setzen("export.dateiformat", "PDF")
    fenster.ansicht_waehlen("stehend")
    assert fenster.einst.export.dateiformat == "PDF"               # nichts wird still umgestellt
    dialoge.ziel = None
    fenster.rendern("bogen")
    assert dialoge.export_frage[:2] == (OHNE_PDF, "PNG")
    assert dialoge.vorschlag[1:] == (OHNE_PDF, "PNG")


# ------------------------------------------------------------------ Gewählter Typ ist der neue Standard
def test_gewaehltes_format_wird_standard_und_ueberlebt_neustart(qtbot, rahmen, tmp_path):
    merker = Merker(str(tmp_path / "bindify_qt.json"))
    d = FakeDialoge()

    def neu():
        f = Hauptfenster(dienst_fabrik=lambda **r: RenderDienst(rahmen.render, rahmen.anordnung, rahmen.buch,
                                                                laufend=rahmen.laufend, entprellung_s=0, tick_s=0.01, **r),
                         buch_lader=FakeBuch, dialoge=d, merker=merker)
        qtbot.addWidget(f)
        f.aktion_auto_vorschau.setChecked(False)
        return f
    f = neu()
    _geladen(f, tmp_path)
    d.ziel = str(tmp_path / "bogen.jpg")
    f.rendern("bogen")
    _bis(lambda: os.path.exists(d.ziel) and not f._export_laeuft)
    assert rahmen.aufrufe[-1][1] == d.ziel
    assert f.einst.export.dateiformat == "JPEG" and merker.wert("dateiformat") == "JPEG"
    assert not f.verlauf.kann_rueckgaengig                          # kein Verlaufsschritt für die Dateiwahl
    d.ziel = None
    f.rendern("bogen")
    assert d.vorschlag[2] == "JPEG"                                 # nächster Dialog: JPEG vorgewählt
    f2 = neu()                                                      # Neustart mit demselben Merker
    assert f2.einst.export.dateiformat == "JPEG"


def test_markierte_und_ganzes_buch_im_gewaehlten_format(fenster, rahmen, dialoge, tmp_path):
    _geladen(fenster, tmp_path, rahmen)
    fenster.aktion_auto_vorschau.setChecked(False)
    fenster.markierungen = {0, 2}
    dialoge.ziel = str(tmp_path / "Mappe.tif")
    fenster.rendern("markierte")
    _bis(lambda: not fenster._export_laeuft and len(rahmen.aufrufe) == 2)
    assert os.path.exists(tmp_path / "Mappe001.tif") and os.path.exists(tmp_path / "Mappe003.tif")
    assert {os.path.basename(a[1]) for a in rahmen.aufrufe} == {"Mappe001.tif", "Mappe003.tif"}
    dialoge.ziel = str(tmp_path / "Album.jpg")                       # Bilder: Ordner des Ziels, Name als Anfang
    fenster.rendern("buch")
    _bis(lambda: rahmen.buch_aufrufe)
    ziel, kw = rahmen.buch_aufrufe[0]
    assert ziel == str(tmp_path) and kw["als_pdf"] is False
    assert kw["endung"] == ".jpg" and kw["prefix"] == "Album_Bogen"           # an render_buch weitergereicht


# ------------------------------------------------------------------ Inspektor, alte Projekte
def test_inspektor_hat_kein_dateiformat_aber_jpeg_qualitaet(fenster, tmp_path):
    _geladen(fenster, tmp_path)
    assert "export.dateiformat" not in fenster.inspektor.felder
    q = fenster.inspektor.felder["export.jpeg_qualitaet"]
    assert q.isEnabled() and fenster.einst.gesperrt("export.jpeg_qualitaet") is None
    for name in fenster.ansichten:                                   # jede Ansicht baut den Inspektor ohne Fehler
        fenster.ansicht_waehlen(name)


def test_altes_projekt_mit_dateiformat_laedt_und_gibt_den_standard_vor(fenster, dialoge, tmp_path):
    pdf = _geladen(fenster, tmp_path)
    e = Einstellungen()
    e.setzen("export.dateiformat", "TIFF")
    pfad = str(tmp_path / "alt.bindify")
    projektdatei.speichern(projektdatei.Projekt(pdf=pdf, einstellungen=e), pfad)
    fenster.projekt_laden(pfad)
    assert fenster.einst.export.dateiformat == "TIFF"
    dialoge.ziel = None
    fenster.rendern("bogen")
    assert dialoge.vorschlag[2] == "TIFF"
