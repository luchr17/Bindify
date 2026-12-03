"""Bilder als Buch (Nutzertest Runde 2, Punkt 17): eine Seite je Bild, natürliche Reihenfolge, Seitengröße aus Pixeln
und dpi (ohne Angabe 300 dpi), klare Ablehnung von Gemischtem und Fremdem. Eingaben entstehen in ``tmp_path``."""
import pytest
from PIL import Image

from bindify.buch import Book, TRENNER, quelle_name, quelle_vorhanden, quellen
from bindify.konstanten import MM_PER_PT


def bild(tmp_path, name, groesse=(600, 900), farbe="white", **info):
    p = tmp_path / name
    Image.new("RGB", groesse, farbe).save(p, **info)
    return str(p)


def seite_mm(b, i):
    r = b.doc[i].rect
    return round(r.width * MM_PER_PT, 2), round(r.height * MM_PER_PT, 2)


def test_eine_seite_je_bild_natuerlich_sortiert(tmp_path):
    # Breite verrät das Bild: 10.png = 610 px, 2.png = 602 px, 1.png = 601 px (alle 300 dpi, hochkant)
    pfade = [bild(tmp_path, f"{n}.png", (600 + n, 900)) for n in (10, 2, 1)]
    q = quellen(pfade)
    assert q == [TRENNER.join([pfade[2], pfade[1], pfade[0]])]
    with Book(q[0]) as b:
        assert len(b.pages) == 3 and len(b.doc) == 3
        breiten = [round(b.doc[i].rect.width / 72 * 300) for i in range(3)]
        assert breiten == [601, 602, 610]


def test_seitengroesse_300_dpi_ohne_angabe(tmp_path):
    with Book(bild(tmp_path, "a.png")) as b:                     # PNG ohne pHYs: 300 dpi
        assert seite_mm(b, 0) == (50.8, 76.2)
        assert (round(b.page_w_mm, 2), round(b.page_h_mm, 2)) == (50.8, 76.2)


def test_seitengroesse_150_dpi(tmp_path):
    q = quellen([bild(tmp_path, "b.jpg", dpi=(150, 150)), bild(tmp_path, "c.tif", dpi=(150, 150))])[0]
    with Book(q) as b:
        assert seite_mm(b, 0) == seite_mm(b, 1) == (101.6, 152.4)   # 600 × 900 px bei 150 dpi


def test_unbrauchbare_dpi_gilt_als_fehlend(tmp_path):
    with Book(bild(tmp_path, "d.jpg", dpi=(1, 1))) as b:          # JFIF ohne Einheit: nur Seitenverhältnis
        assert seite_mm(b, 0) == (50.8, 76.2)


def test_seitenbild_rendert(tmp_path):
    with Book(bild(tmp_path, "e.png", farbe="red")) as b:
        r, g, _ = b.page_image(b.pages[0], 50).getpixel((5, 5))
        assert r > 200 and g < 50


def test_gemischt_wird_abgelehnt(tmp_path):
    with pytest.raises(ValueError, match="PDF und Bilder"):
        quellen([str(tmp_path / "a.pdf"), bild(tmp_path, "b.png")])
    with pytest.raises(ValueError, match="PDF und Bilder"):
        Book(TRENNER.join([bild(tmp_path, "c.png"), str(tmp_path / "d.pdf")]))


def test_fremde_datei_wird_abgelehnt(tmp_path):
    with pytest.raises(ValueError, match="„x.docx“ lässt sich nicht öffnen: nur PDF oder Bilder"):
        quellen([bild(tmp_path, "a.png"), str(tmp_path / "x.docx")])


def test_kaputtes_oder_fehlendes_bild(tmp_path):
    kaputt = tmp_path / "k.png"
    kaputt.write_bytes(b"kein Bild")
    with pytest.raises(ValueError, match="„k.png“ ist kein lesbares Bild"):
        Book(str(kaputt))
    with pytest.raises(ValueError, match="nicht gefunden"):
        Book(str(tmp_path / "weg.png"))


def test_pdfs_bleiben_einzeln_und_quelle_hilfen(tmp_path):
    assert quellen(["/x/a.pdf", "/x/b.pdf"]) == ["/x/a.pdf", "/x/b.pdf"]
    q = quellen([bild(tmp_path, "2.png"), bild(tmp_path, "1.png")])[0]
    assert quelle_vorhanden(q) and quelle_name(q) == "1.png … (2 Bilder)"
    assert not quelle_vorhanden(q + TRENNER + str(tmp_path / "fehlt.png"))


def test_querformat_bild_bleibt_eine_seite(tmp_path):
    """Ein Querformat-PDF gilt als Druckbogen (zwei Seiten); ein Querformat-Bild bleibt eine Seite."""
    with Book(bild(tmp_path, "quer.png", (900, 600))) as b:
        assert b.pages == [(0, None)]
        assert (round(b.page_w_mm, 2), round(b.page_h_mm, 2)) == (76.2, 50.8)


def test_bildfolge_besteht_die_pruefung_der_anordnung(tmp_path):
    """Der Render der Anordnung prüft die Quelle (nicht nur Dateien): eine Bildfolge fehlt nicht."""
    import anordnung
    q = quellen([bild(tmp_path, "1.png"), bild(tmp_path, "2.png")])[0]
    a = {"version": 1, "spalten": 1, "reihen": 1, "buecher": [{"pdf": q, "zelle": [0, 0], "zustand": "zu"}]}
    assert not [f for f in anordnung.pruefen(a) if "nicht gefunden" in f]
    a["buecher"][0]["pdf"] = q + TRENNER + str(tmp_path / "weg.png")
    assert any("nicht gefunden" in f for f in anordnung.pruefen(a))


def test_exif_ausrichtung_wird_beachtet(tmp_path):
    """Handyfoto: quer gespeichert (600 × 300 px, links rot) mit EXIF-Ausrichtung 6 (90° im Uhrzeigersinn) ist hochkant,
    das Rot oben."""
    p = tmp_path / "foto.jpg"
    img = Image.new("RGB", (600, 300), "white")
    img.paste((255, 0, 0), (0, 0, 150, 300))
    exif = Image.Exif()
    exif[0x0112] = 6
    img.save(p, exif=exif, dpi=(150, 300))
    with Book(str(p)) as b:
        assert seite_mm(b, 0) == (25.4, 101.6)                      # 300 px / 300 dpi × 600 px / 150 dpi
        s = b.page_image(b.pages[0], 50)
        assert s.height > s.width
        r, g, _ = s.getpixel((s.width // 2, 3))
        assert r > 200 and g < 60
        assert s.getpixel((s.width // 2, s.height - 3))[1] > 200


@pytest.mark.parametrize("name, modus", [("c.jpg", "CMYK"), ("c.tif", "CMYK"), ("g.jpg", "L")])
def test_exif_gedreht_cmyk_und_grau(tmp_path, name, modus):
    """Gedrehte CMYK-/Graustufenbilder lassen sich öffnen (PNG kann kein CMYK) und stehen hochkant."""
    p = tmp_path / name
    exif = Image.Exif()
    exif[0x0112] = 6
    extra = dict(tiffinfo={0x0112: 6}) if name.endswith(".tif") else dict(exif=exif)
    Image.new(modus, (600, 300)).save(p, dpi=(300, 300), **extra)
    with Book(str(p)) as b:
        assert seite_mm(b, 0) == (25.4, 50.8)


def test_dpi_je_achse_und_unbrauchbar(tmp_path):
    from bindify.buch import _dpi
    with Book(bild(tmp_path, "x.tif", dpi=(150, 300))) as b:          # 600 px / 150 dpi × 900 px / 300 dpi
        assert seite_mm(b, 0) == (101.6, 76.2)
    assert _dpi((float("inf"), 150)) == _dpi(float("nan")) == _dpi(None) == (300, 300)
