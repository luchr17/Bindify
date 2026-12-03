"""Bögen-Ansicht mit echtem Book: Bogen 1 = Vorderseite, dann Innenbögen, letzter = Rückseite (wie „Ganzes Buch“).
Liste, Miniatur, Vorher, Auftrag und ganzes Buch; Render nur als Fake (kein Blender)."""
import pymupdf
import pytest
from PIL import Image

from bindify.buch import Book
from bindify.render_dienst import RenderDienst
from bindify_qt.ansicht_boegen import BoegenAnsicht
from bindify_qt.hauptfenster import Hauptfenster
from bindify_qt.vorschau import pil_zu_qimage, rahmen_geometrie

from tests.qt.test_ansicht_boegen import FakeDialoge, Rahmen

pytestmark = pytest.mark.qt


@pytest.fixture
def fenster(qtbot, tmp_path):
    rahmen = Rahmen()
    f = Hauptfenster(ansichten=[BoegenAnsicht], dialoge=FakeDialoge(), buch_lader=Book,
                     dienst_fabrik=lambda **r: RenderDienst(rahmen.render, rahmen.anordnung, rahmen.buch, laufend=[],
                                                            entprellung_s=0, tick_s=0.01, **r))
    qtbot.addWidget(f)
    f.aktion_auto_vorschau.setChecked(False)
    pdf = tmp_path / "b.pdf"
    doc = pymupdf.open()
    for k in range(8):
        doc.new_page(width=420, height=595).insert_text((40, 300), f"Seite {k + 1}", fontsize=40)
    doc.save(str(pdf))
    f.pdf_laden(str(pdf))
    f.rahmen = rahmen
    return f


def test_liste_vorderseite_innen_rueckseite(fenster):
    a = fenster.ansichten["boegen"]
    a.miniaturen_laden()
    n = a.liste.count()
    assert n == 5 and "Vorderseite" in a.liste.item(0).text() and "Rückseite" in a.liste.item(n - 1).text()
    assert "S. 2 | 3" in a.liste.item(1).text()
    assert all(not a.liste.item(i).icon().isNull() for i in range(n))


def test_vorher_bogen_1_cover_rechts_letzter_rueckseite_links(fenster):
    a = fenster.ansichten["boegen"]
    b = fenster.buch
    cover = pil_zu_qimage(b.page_image(b.pages[0], 70)).width()
    v = a.vorher_bild()
    assert abs(v.width() - 2 * cover) <= 2                             # Doppelseite: links leer, rechts das Cover
    assert v.pixelColor(5, 5).alpha() == 0                              # linke Hälfte leer (transparent: Hintergrund)
    fenster.bogen_setzen(4)
    assert abs(a.vorher_bild().width() - 2 * cover) <= 2
    assert fenster.bogen == 4
    fenster.bogen_setzen(9)                                            # nicht über den letzten Bogen hinaus
    assert fenster.bogen == 4


def test_render_auftraege_bogen_1_innen_letzter(fenster):
    a = fenster.ansichten["boegen"]
    o = a.auftraege("bogen")[0]
    assert (o.idx, o.optionen["cover"], o.optionen["closed_side"], o.optionen["frame_fix"]) == (0, "closed", "right", True)
    fenster.bogen_setzen(2)
    o = a.auftraege("vorschau")[0]
    assert o.idx == 2 and o.optionen["cover"] == "none" and not o.optionen.get("frame_fix")
    fenster.bogen_setzen(4)
    o = a.auftraege("bogen")[0]
    assert (o.idx, o.optionen["cover"], o.optionen["closed_side"], o.optionen["frame_fix"]) == (0, "closed", "left", True)


def test_ganzes_buch_optionen_je_frame(fenster):
    fenster.verlauf.aendern("kamera.neigung", 33.0, bogen=3)
    k = fenster.ansichten["boegen"].buch_auftrag()
    assert k["optionen"]["per_frame"] and sorted(k["per_bogen"]) == [0, 1, 2, 3, 4]
    assert k["per_bogen"][3]["cam_tilt"] == 33.0 and k["per_bogen"][2]["cam_tilt"] != 33.0


def test_klappenlinie_nur_auf_innenbogen_vorder_und_rueckseite_geschlossen(qtbot, tmp_path):
    """Die Klappe liegt offen nur auf dem ersten/letzten INNENbogen (Render: klappe_vorne_offen/klappe_hinten_offen), auch
    wenn der zweite Innenbogen noch wenig vom Block trägt (früher Anteil <= 0,12: Klappe auf den ersten 3 Aufschlägen); Bogen 1 und letzter
    Bogen sind geschlossene Umschläge ohne Linie."""
    rahmen = Rahmen()
    f = Hauptfenster(ansichten=[BoegenAnsicht], dialoge=FakeDialoge(), buch_lader=Book,
                     dienst_fabrik=lambda **r: RenderDienst(rahmen.render, rahmen.anordnung, rahmen.buch, laufend=[],
                                                            entprellung_s=0, tick_s=0.01, **r))
    qtbot.addWidget(f)
    f.aktion_auto_vorschau.setChecked(False)
    pdf = tmp_path / "lang.pdf"
    doc = pymupdf.open()
    for k in range(40):                                                # 20 Aufschläge: auch der 2. Innenbogen trägt nur 2/19
        doc.new_page(width=420, height=595)
    doc.save(str(pdf))
    f.pdf_laden(str(pdf))
    f.verlauf.aendern("cover.klappen", "beide")
    f.verlauf.aendern("cover.klappen_breite_mm", 20.0)
    a = f.ansichten["boegen"]
    n = a.liste.count()
    seite = f.buch.page_w_mm
    x = 20.0 / (2 * seite)
    soll = {0: [], 1: [("v", x, "seite")], 2: [], 3: [], n // 2: [], n - 4: [], n - 3: [], n - 2: [("v", 1 - x, "seite")],
            n - 1: []}
    for bogen, erwartet in soll.items():
        f.bogen_setzen(bogen)
        assert a.hilfslinien("cover.klappen_breite_mm") == erwartet, bogen


def _leer_und_seite(f):
    """Farben der Vorher-Pixel (Bildmitte senkrecht) bei 1/4 und 3/4 der gerahmten Doppelseite."""
    roh, (fmt, _, _, auto_v) = f._vorher_roh, f._rahmen
    _, _, x, y, w, hh = rahmen_geometrie(roh.width(), roh.height(), fmt, auto_verhaeltnis=auto_v)
    v = f.vorschau.vorher
    return [v.pixelColor(x + k * w // 4, y + hh // 2).getRgb()[:3] for k in (1, 3)]


@pytest.mark.parametrize("hintergrund, dateiformat, farben", [
    ("black", "PNG", {(0, 0, 0)}),
    ("transparent", "PNG", {(245, 245, 245), (204, 204, 204)}),       # Schachbrett wie bei „Nachher“
])
def test_vorher_cover_boegen_leere_haelfte_zeigt_hintergrund(fenster, hintergrund, dateiformat, farben):
    """Punkt 10: Auf Vorder- und Rückseite zeigt die leere Hälfte von „Vorher“ den Export-Hintergrund wie der Render,
    kein weißes Papier."""
    fenster.verlauf.aendern("export.dateiformat", dateiformat)
    fenster.verlauf.aendern("bild.hintergrund", hintergrund)
    links, rechts = _leer_und_seite(fenster)                            # Bogen 1: Cover rechts, links leer
    assert links in farben and rechts not in farben
    fenster.bogen_setzen(fenster.ansichten["boegen"].liste.count() - 1)
    links, rechts = _leer_und_seite(fenster)                            # letzter Bogen: Rückseite links, rechts leer
    assert rechts in farben and links not in farben
