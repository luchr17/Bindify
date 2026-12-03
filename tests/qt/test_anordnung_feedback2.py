"""Nutzertest Runde 2, Anordnung: Seiten in der Pille (16), Pfeile und Drehgriff überlappen nie (18), Umschlag-
Einstellungen erreichen vorhandene Broschüren (20), „PDF hinzufügen“-Feld und Öffnen-Routing (15). Offscreen, ohne Blender."""
import itertools
import os

import pymupdf
import pytest
from PIL import Image
from PySide6.QtCore import QRectF
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QGraphicsSimpleTextItem

from bindify.buch import Book, quelle_pfade
from bindify_qt.ansicht_anordnung import GRIFF_RADIUS_PX, T, pillentext
from tests.qt.test_ansicht_anordnung import MASSE, ansicht, fenster, pdf, rahmen  # noqa: F401 (Fixtures)


def echtes_pdf(tmp_path, name="buch.pdf", seiten=8):
    p = tmp_path / name
    doc = pymupdf.open()
    for _ in range(seiten):
        doc.new_page(width=420, height=595)               # A5 hoch
    doc.save(p)
    doc.close()
    return str(p)


@pytest.fixture
def echt(fenster, ansicht):
    """Anordnung mit echtem ``Book`` (Seitenzahlen kommen aus dem PDF)."""
    fenster._buch_lader = Book
    ansicht.masse_fn = ansicht._masse_aus_pdf
    return ansicht


def pillen(a):
    return sorted(it.text() for it in a.szene.items() if isinstance(it, QGraphicsSimpleTextItem)
                  and it.parentItem() is not None and it.text() not in ("‹", "›"))


# ------------------------------------------------------------------------------------------ 16: Pille
def test_pillentext_cover_innen_einzelseite(tmp_path):
    with Book(echtes_pdf(tmp_path)) as b:                 # 8 Seiten: (–,1) (2,3) (4,5) (6,7) (8,–)
        assert pillentext(b, "zu", 3) == "Cover"
        assert pillentext(b, "hinten", 3) == "Rückseite"
        assert pillentext(b, "umgedreht", 3) == "Cover + Rückseite"
        assert pillentext(b, "offen", 1) == "Cover"
        assert pillentext(b, "offen", 2) == "S. 2–3"
        assert pillentext(b, "offen", 4) == "S. 6–7"
        assert pillentext(b, "offen", 5) == "S. 8"
        assert pillentext(b, "offen", 99) == "S. 8"         # hinter dem letzten Bogen: der letzte


def test_pille_zeigt_seiten_und_folgt_dem_blaettern(echt, tmp_path):
    a = echt
    assert a.buch_hinzufuegen(echtes_pdf(tmp_path)) == 0
    assert pillen(a) == ["Cover"]                          # zugeklappt
    assert a.modell.zustand_setzen(0, "offen")
    a.neu_zeichnen()
    assert pillen(a) == ["Cover"]                          # Bogen 1: Cover rechts
    a.blaettern(0, 1)
    assert pillen(a) == ["S. 2–3"]
    a.blaettern(0, 1)
    assert pillen(a) == ["S. 4–5"]
    a.blaettern(0, -1)
    assert pillen(a) == ["S. 2–3"]


def test_pille_ohne_pdf_meldet_fehlt(ansicht, tmp_path):
    ansicht.buch_hinzufuegen(pdf(tmp_path, "a.pdf"))
    ansicht.modell.buecher[0]["fehlt"] = True
    ansicht.neu_zeichnen()
    assert pillen(ansicht) == [f"1  {T['fehlt']}"]


# ------------------------------------------------------------------------------------------ 18: Pfeile und Griff
def _kreise(a, b, ppm):
    r = GRIFF_RADIUS_PX / ppm                               # Trefferradius in mm
    punkte = [(x, y) for x, y, _ in a._pfeile_mm(b, ppm)] + [a._griff_von(b, ppm)]
    return [QRectF(x - r, y - r, 2 * r, 2 * r) for x, y in punkte]


@pytest.mark.parametrize("ppm", [0.15, 0.4, 1.0, 3.0, 8.0])     # sehr kleine bis große Kachel (Pixel je mm)
@pytest.mark.parametrize("drehung", [0.0, 90.0, 180.0, -37.0])
def test_pfeile_und_griff_ueberlappen_nie(ansicht, tmp_path, ppm, drehung):
    ansicht.buch_hinzufuegen(pdf(tmp_path, "a.pdf"))
    assert ansicht.modell.zustand_setzen(0, "offen")
    b = dict(ansicht.modell.buecher[0], drehung_grad=drehung)
    for r1, r2 in itertools.combinations(_kreise(ansicht, b, ppm), 2):
        assert not r1.intersects(r2), (ppm, drehung, r1, r2)


@pytest.mark.parametrize("ppm", [0.15, 4.0])
def test_pfeile_und_griff_einzeln_klickbar(ansicht, tmp_path, ppm):
    ansicht._ppm = lambda: ppm
    ansicht._bogenzahl = lambda b: 3
    ansicht.buch_hinzufuegen(pdf(tmp_path, "a.pdf"))
    assert ansicht.modell.zustand_setzen(0, "offen")
    ansicht.modell.buecher[0]["bogen"] = 2
    tol = GRIFF_RADIUS_PX / ppm                             # so rechnet RasterView die Toleranz
    zurueck, weiter = sorted(ansicht._pfeile_mm(ansicht.modell.buecher[0]), key=lambda p: p[2])
    ansicht.druecken(weiter[0], weiter[1], tol)
    ansicht.loslassen(weiter[0], weiter[1])
    assert ansicht.modell.buecher[0]["bogen"] == 3
    ansicht.druecken(zurueck[0], zurueck[1], tol)
    ansicht.loslassen(zurueck[0], zurueck[1])
    assert ansicht.modell.buecher[0]["bogen"] == 2
    ansicht.waehle(0)
    gx, gy = ansicht.griff_mm(0)
    ansicht.druecken(gx, gy, tol)
    assert ansicht.drag and ansicht.drag["art"] == "drehen"
    ansicht.geste_abbrechen()


# ------------------------------------------------------------------------------------------ 20: Umschlag-Einstellungen
def test_umschlagfarbe_erreicht_vorhandene_broschuere(fenster, ansicht, tmp_path):
    ansicht.buch_hinzufuegen(pdf(tmp_path, "a.pdf"))
    alt = ansicht.auftraege("vorschau")[0].anordnung["buecher"][0]["einstellungen"]
    assert alt["cover_farbe"] == fenster.einst.cover.farbe
    fenster.verlauf.aendern("cover.farbe", "#aa3311")
    fenster.verlauf.aendern("cover.ton", "dunkel")
    for art in ("vorschau", "bogen"):
        e = ansicht.auftraege(art)[0].anordnung["buecher"][0]["einstellungen"]
        assert (e["cover_farbe"], e["cover_ton"]) == ("#aa3311", "dunkel"), art


def test_aufdruck_und_staerke_erreichen_vorhandene_broschuere(fenster, ansicht, tmp_path):
    ansicht.buch_hinzufuegen(pdf(tmp_path, "a.pdf"))
    fenster.verlauf.aendern("cover.motiv", "geprägt")
    fenster.verlauf.aendern("cover.staerke_mm", 1.5)
    e = ansicht.auftraege("vorschau")[0].anordnung["buecher"][0]["einstellungen"]
    assert (e["cover_motiv"], e["cover_staerke"]) == ("geprägt", 1.5)


def test_eigene_wahl_je_broschuere_bleibt(fenster, ansicht, tmp_path):
    """Was man je Broschüre wählt (Material, Bindung, Papierton, Klappen), überschreibt die Vorgabe nicht."""
    ansicht.buch_hinzufuegen(pdf(tmp_path, "a.pdf"))
    ansicht._buch_einstellung("bindung", "none")
    fenster.verlauf.aendern("bindung.art", "faden")
    assert ansicht.auftraege("vorschau")[0].anordnung["buecher"][0]["einstellungen"]["bindung"] == "none"


# ------------------------------------------------------------------------------------------ 15: Öffnen-Felder, Routing
@pytest.fixture
def haupt(qtbot):
    from tests.qt.test_politur import bauen
    return bauen(qtbot)


def bild(tmp_path, name, groesse=(60, 90), **info):
    p = tmp_path / name
    Image.new("RGB", groesse, "white").save(p, **info)
    return str(p)


def test_pdf_in_anordnung_bleibt_aus_den_boegen(haupt, tmp_path):
    f = haupt
    f.ansicht_waehlen("anordnung")
    a = f.ansichten["anordnung"]
    assert not a.drop_feld.isHidden()
    a.dateien_hinzufuegen([pdf(tmp_path, "a.pdf")])               # Feld „PDF hinzufügen“
    f.dialoge.pdf = pdf(tmp_path, "b.pdf")
    f._pdf_waehlen()                                             # Ablage ▸ PDF öffnen (Cmd+O) in der Anordnung
    f.zuletzt_oeffnen(pdf(tmp_path, "c.pdf"))                    # Zuletzt geöffnet in der Anordnung
    assert [os.path.basename(b["pdf"]) for b in a.modell.buecher] == ["a.pdf", "b.pdf", "c.pdf"]
    assert f.buch is None and f.pdf is None                      # die Bögen bekommen kein Buch
    assert not a.drop_feld.isHidden()                            # das Feld bleibt, auch mit Broschüren
    f.vorschau.setze_nachher(QImage(10, 10, QImage.Format_RGB32))   # eine Anordnungs-Vorschau liegt vor
    f.ansicht_waehlen("boegen")
    assert f.vorschau.nachher is None
    assert f.vorschau.flaechen.currentWidget() is f.drop_flaeche  # Bögen zeigen weiter „PDF öffnen“
    f.ansicht_waehlen("anordnung")
    assert len(a.modell.buecher) == 3 and not a.drop_feld.isHidden()


def test_pdf_aus_den_boegen_wird_erste_broschuere(haupt, tmp_path):
    f = haupt
    f.pdfs_ablegen([pdf(tmp_path, "buch.pdf")])                  # in „Bögen“
    assert f.pdf.endswith("buch.pdf")
    f.ansicht_waehlen("anordnung")
    assert [b["pdf"] for b in f.ansichten["anordnung"].modell.buecher] == [f.pdf]


def test_bilder_aufs_feld_sind_eine_broschuere(haupt, tmp_path):
    f = haupt
    f.ansicht_waehlen("anordnung")
    a = f.ansichten["anordnung"]
    pfade = [bild(tmp_path, n) for n in ("10.png", "2.jpg", "1.tif")]
    a.dateien_hinzufuegen(pfade)
    assert len(a.modell.buecher) == 1
    assert quelle_pfade(a.modell.buecher[0]["pdf"]) == [pfade[2], pfade[1], pfade[0]]
    f.verlauf.rueckgaengig()
    f.verlauf.wiederholen()                                      # neu importiert: die Bildfolge gilt nicht als fehlend
    assert not a.modell.buecher[0]["fehlt"] and not a.modell.fehlende()


def test_gemischt_oder_fremd_wird_abgelehnt(haupt, tmp_path):
    f = haupt
    f.ansicht_waehlen("anordnung")
    a = f.ansichten["anordnung"]
    a.dateien_hinzufuegen([pdf(tmp_path, "a.pdf"), bild(tmp_path, "b.png")])
    assert a.modell.buecher == [] and "PDF und Bilder" in f.statuszeile.text()
    f.ansicht_waehlen("boegen")
    doc = tmp_path / "c.docx"
    doc.write_bytes(b"x")
    f.pdfs_ablegen([str(doc)])
    assert f.buch is None and "nur PDF oder Bilder" in f.statuszeile.text()


def test_bildfolge_als_buch_in_den_boegen(qtbot, tmp_path):
    from bindify_qt.hauptfenster import Hauptfenster
    from tests.qt.test_ansicht_anordnung import StummerDienst
    from tests.qt.test_politur import Dialoge
    f = Hauptfenster(buch_lader=Book, dienst_fabrik=lambda **r: StummerDienst(), dialoge=Dialoge())
    qtbot.addWidget(f)
    f.aktion_auto_vorschau.setChecked(False)
    f.pdfs_ablegen([bild(tmp_path, f"s{i}.png") for i in (3, 1, 2)])
    assert len(f.buch.pages) == 3 and "3 Bilder" in f.windowTitle()
    assert f.pdf_name == "s1"
