import threading
import numpy as np
import pymupdf
import pytest
from PIL import Image

from bindify import cli
from textebene import abbilden, bild_pdf_schreiben, textebene_einfuegen, woerter


def identitaet(n=41, breite=1000.0, hoehe=1000.0, unsichtbar=()):
    return [[i / (n - 1), j / (n - 1), i / (n - 1) * breite, j / (n - 1) * hoehe, 0 if (i, j) in unsichtbar else 1]
            for j in range(n) for i in range(n)]


def test_abbilden_gitterpunkte_und_linear():
    g = [[i / 40, j / 40, 100 + 10 * i + 2 * j, 50 + 3 * i + 9 * j, 1] for j in range(41) for i in range(41)]
    assert abbilden(g, 0.0, 0.0) == (100, 50, True)
    assert abbilden(g, 1.0, 1.0) == (100 + 400 + 80, 50 + 120 + 360, True)
    x, y, s = abbilden(g, 0.5 / 40, 0.0)                      # halber Schritt in u
    assert (x, y, s) == pytest.approx((105, 51.5, True))


def test_abbilden_unsichtbarer_nachbar():
    g = identitaet(unsichtbar={(5, 5)})
    assert abbilden(g, 5 / 40, 5 / 40)[2] is False           # Punkt selbst unsichtbar
    assert abbilden(g, 4.5 / 40, 4.5 / 40)[2] is False       # einer der vier Nachbarn unsichtbar
    assert abbilden(g, 8 / 40, 8 / 40)[2] is True


def _pdf(pfad, seiten):
    doc = pymupdf.open()
    for breite, hoehe, texte in seiten:
        p = doc.new_page(width=breite, height=hoehe)
        for (x, y), t, gr in texte:
            p.insert_text((x, y), t, fontsize=gr, fontname="hebo")
    doc.save(str(pfad))
    doc.close()


def test_woerter_druckbogen_rechte_haelfte(tmp_path):
    pdf = tmp_path / "bogen.pdf"
    _pdf(pdf, [(800, 400, [((60, 200), "Links", 30), ((560, 200), "Rechts", 30)])])
    book = cli.Book(str(pdf))
    assert book.pages == [(0, 0), (0, 1)]
    w = woerter(book, (0, 1))
    assert [x[4] for x in w] == ["Rechts"]
    u0, v0, u1, v1, _ = w[0]
    assert 0.35 < u0 < u1 < 0.75 and 0 < v0 < v1 < 1                # 0..1 der rechten Hälfte (Seite 400 pt breit)
    assert [x[4] for x in woerter(book, (0, 0))] == ["Links"]
    assert woerter(book, None) == []


def test_textebene_einfuegen_ueberspringt_unsichtbare_woerter():
    doc = pymupdf.open()
    page = doc.new_page(width=1000, height=1000)
    g = identitaet(unsichtbar={(10, 10)})
    ws = [(0.2, 0.2, 0.4, 0.25, "sichtbar"), (0.25, 0.25, 0.3, 0.3, "verdeckt")]   # zweites Wort liegt auf (10,10)
    textebene_einfuegen(page, ws, g, 1.0)
    assert [w[4] for w in page.get_text("words")] == ["sichtbar"]
    r = page.search_for("sichtbar")[0]
    assert (r.x0, r.y0, r.x1, r.y1) == pytest.approx((200, 200, 400, 250), abs=8)


def test_textebene_verzerrt_affin():
    doc = pymupdf.open()
    page = doc.new_page(width=1000, height=1000)
    g = [[i / 40, j / 40, 100 + 800 * i / 40 + 100 * j / 40, 100 + 600 * j / 40, 1] for j in range(41) for i in range(41)]
    textebene_einfuegen(page, [(0.0, 0.0, 0.5, 0.2, "schief")], g, 1.0)
    r = page.search_for("schief")[0]
    assert r.x0 >= 95 and r.x1 <= 100 + 400 + 20 + 100 and r.y0 >= 95 and r.y1 <= 100 + 120 + 10


def test_bild_pdf_schreiben(tmp_path):
    png = tmp_path / "b.png"
    Image.new("RGB", (600, 300), (200, 30, 30)).save(png)
    pdf = tmp_path / "b.pdf"
    bild_pdf_schreiben(str(png), str(pdf), dpi=300)
    doc = pymupdf.open(str(pdf))
    assert len(doc) == 1 and doc[0].rect.width == pytest.approx(600 * 72 / 300)
    assert doc[0].get_images()


def _buch_mit_wort(tmp_path):
    pdf = tmp_path / "wort.pdf"
    seiten = [(420, 595, [((40, 300), "Vorne", 30)]), (420, 595, [((40, 300), "Links", 30)]),
              (420, 595, [((30, 300), "Bindifytest", 34)]), (420, 595, [((40, 300), "Hinten", 30)])]
    _pdf(pdf, seiten)
    return cli.Book(str(pdf))


@pytest.mark.parametrize("look,toleranz", [("repro", 0.015), ("haptisch", 0.03)])
@pytest.mark.blender
def test_pdf_export_text_sitzt_auf_dem_wort(tmp_path, look, toleranz):
    book = _buch_mit_wort(tmp_path)
    ziel = tmp_path / "out.pdf"
    cli.render(book, 1, str(ziel), quality="Vorschau", pixels=1200, look=look, background="white")
    doc = pymupdf.open(str(ziel))
    page = doc[0]
    treffer = page.search_for("Bindifytest")
    assert len(treffer) == 1
    r = treffer[0]
    pix = page.get_pixmap(dpi=150)
    a = np.asarray(Image.frombytes("RGB", (pix.width, pix.height), pix.samples).convert("L"), dtype=float)
    # dunkle Schriftpixel in der Umgebung des gefundenen Rechtecks (Buchrand und Schatten liegen weiter weg)
    k = pix.width / page.rect.width
    x0, x1 = int((r.x0 - 0.5 * r.width) * k), int((r.x1 + 0.5 * r.width) * k)
    y0, y1 = int((r.y0 - 0.5 * r.height) * k), int((r.y1 + 0.5 * r.height) * k)
    ys, xs = np.nonzero(a[y0:y1, x0:x1] < 120)
    assert len(xs) > 150
    sx, sy = (xs.mean() + x0) / a.shape[1], (ys.mean() + y0) / a.shape[0]
    cx, cy = (r.x0 + r.x1) / 2 / page.rect.width, (r.y0 + r.y1) / 2 / page.rect.height
    assert abs(cx - sx) < toleranz and abs(cy - sy) < toleranz * page.rect.width / page.rect.height
    assert page.get_text("words")[0][4] == "Bindifytest" or "Bindifytest" in page.get_text()
    doc.close()


# ------------------------------------------------------------------ Step 2: Unicode, Rotation, Guards (HIGH-17/18, MED-20, LOW-08)
UNICODE_WOERTER = ["ﬁnden", "ﬂach", "−5", "Größe", "αβγ", "Привет", "中文"]


def test_textebene_unicode_durchsuchbar_nach_speichern(tmp_path):
    """Ligaturen, Minus, Umlaute, Griechisch, Kyrillisch und CJK bleiben im gespeicherten PDF durchsuchbar (HIGH-17)."""
    from textebene import pdf_speichern
    doc = pymupdf.open()
    page = doc.new_page(width=1000, height=1000)
    ws = [(0.05, 0.1 + 0.1 * k, 0.45, 0.17 + 0.1 * k, t) for k, t in enumerate(UNICODE_WOERTER)]
    textebene_einfuegen(page, ws, identitaet(), 1.0)
    ziel = tmp_path / "u.pdf"
    pdf_speichern(doc, str(ziel))
    doc.close()
    assert ziel.stat().st_size < 60_000           # nur die Teilschriften; mit den Vollschriften ~330 kB
    with pymupdf.open(str(ziel)) as d:
        assert [w[4] for w in d[0].get_text("words")] == UNICODE_WOERTER
        for t in UNICODE_WOERTER:
            assert d[0].search_for(t), t


def test_textebene_gitterkante_aus_gittergroesse():
    """n folgt der Gittergröße statt fest 41 (MED-20)."""
    n = 21
    g = [[i / (n - 1), j / (n - 1), i / (n - 1) * 1000.0, j / (n - 1) * 1000.0, 1] for j in range(n) for i in range(n)]
    doc = pymupdf.open()
    page = doc.new_page(width=1000, height=1000)
    textebene_einfuegen(page, [(0.2, 0.2, 0.4, 0.25, "Gitter")], g, 1.0)
    r = page.search_for("Gitter")[0]
    assert (r.x0, r.y0, r.x1, r.y1) == pytest.approx((200, 200, 400, 250), abs=8)


def test_textebene_ueberspringt_singulaere_matrix_und_verdeckte_ecke():
    doc = pymupdf.open()
    page = doc.new_page(width=1000, height=1000)
    g = identitaet(unsichtbar={(12, 12)})
    textebene_einfuegen(page, [(0.2, 0.2, 0.3, 0.2, "flach"),             # Höhe 0: Matrix singulär
                               (0.1, 0.1, 0.3, 0.31, "ecke")],            # nur die Ecke unten-rechts verdeckt (12/40 = 0,3)
                        g, 1.0)
    assert page.get_text("words") == []


def test_woerter_gedrehte_seite_und_leere_trimbox(tmp_path):
    """Gedrehte Seite: trimbox und Wortkoordinaten im selben Raum (HIGH-18); Seite ohne Fläche liefert nichts."""
    pdf = tmp_path / "rot.pdf"
    doc = pymupdf.open()
    p = doc.new_page(width=400, height=600)
    p.insert_text((50, 100), "Oben", fontsize=30, fontname="hebo")
    p.set_rotation(90)
    doc.save(str(pdf))
    doc.close()
    book = cli.Book(str(pdf))
    w = woerter(book, (0, None))
    assert [x[4] for x in w] == ["Oben"]
    u0, v0, u1, v1, _ = w[0]
    assert 0 <= u0 < u1 <= 1 and 0 <= v0 < v1 <= 1
    assert u0 > 0.6                      # um 90° gedreht liegt „Oben“ jetzt rechts oben (Wort steht senkrecht)
    assert v1 - v0 > u1 - u0


def test_woerter_leere_flaeche_liefert_leere_liste(monkeypatch):
    class Seite:
        trimbox = pymupdf.Rect(10, 10, 10, 50)
        rotation_matrix = pymupdf.Identity

        def get_text(self, _):
            return [(10, 10, 10, 20, "x", 0, 0, 0)]

    class Buch:
        doc = [Seite()]
        sperre = threading.RLock()
    assert woerter(Buch(), (0, None)) == []


def test_bild_seite_anhaengen_transparenz_weiss_und_dpi(tmp_path):
    from textebene import bild_seite_anhaengen
    png = tmp_path / "t.png"
    Image.new("RGBA", (60, 30), (0, 0, 0, 0)).save(png)
    doc = pymupdf.open()
    page = bild_seite_anhaengen(doc, str(png), dpi=72)
    pix = page.get_pixmap()
    assert min(pix.samples) > 250                       # durchsichtig wird weiß, nicht schwarz
    with pytest.raises(ValueError):
        bild_seite_anhaengen(doc, str(png), dpi=0)
