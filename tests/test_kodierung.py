"""Größe des Exports (bindify.kodierung): Stufen Druck/Standard/Klein, Zielgröße für JPEG je Bild und PDF gesamt, ohne
Blender (synthetische, verrauschte Bilder in tmp_path)."""
import os
import threading

import numpy as np
import pymupdf
import pytest
from PIL import Image, JpegImagePlugin

from bindify import kodierung, renderer
from textebene import bild_seite_anhaengen


def _bild(w, h, seed=1, rauschen=12.0):
    """Verlauf mit Rauschen: komprimiert wie ein Foto (nicht wie reines Rauschen, nicht wie eine Fläche)."""
    rng = np.random.default_rng(seed)
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    basis = np.stack([x / w * 200, y / h * 180, (x + y) / (w + h) * 255], axis=2)
    return Image.fromarray(np.clip(basis + rng.normal(0, rauschen, (h, w, 3)), 0, 255).astype(np.uint8))


def _png(tmp_path, im, name="src.png"):
    pfad = str(tmp_path / name)
    im.save(pfad)
    return pfad


def _qualitaet(quelle):
    """JPEG-Qualität (1–100), deren Quantisierungstabellen die Datei/Bytes hat (Unterabtastung ändert sie nicht)."""
    import io
    with Image.open(io.BytesIO(quelle) if isinstance(quelle, bytes) else quelle) as im:
        tabellen = im.quantization
    probe = Image.new("RGB", (16, 16))
    for q in range(1, 101):
        with Image.open(io.BytesIO(kodierung.jpeg_bytes(probe, q, 0))) as ref:
            if ref.quantization == tabellen:
                return q
    raise AssertionError("Qualität nicht bestimmbar")


def _pdf_bilder(pfad):
    """(Breite, Höhe, Qualität) je Seite."""
    with pymupdf.open(pfad) as d:
        out = []
        for p in d:
            info = d.extract_image(p.get_images()[0][0])
            out.append((info["width"], info["height"], _qualitaet(info["image"])))
        return out


def test_optionen_der_stufen():
    o_druck = kodierung.optionen("druck", druck_qualitaet=93)
    assert (o_druck["jpeg_quality"], o_druck["jpeg_subsampling"], o_druck["lange_kante_max"],
            o_druck["ziel_mb"], o_druck["min_pixel"], o_druck["pdf_verlustfrei"]) == (93, 0, None, None, 6000, False)
    o_vf = kodierung.optionen("druck_verlustfrei", druck_qualitaet=93)
    assert o_vf["pdf_verlustfrei"] is True and o_vf["webp_lossless"] is True and o_vf["min_pixel"] == 6000
    o_dig = kodierung.optionen("digital")
    assert (o_dig["jpeg_quality"], o_dig["jpeg_subsampling"], o_dig["lange_kante_max"],
            o_dig["min_pixel"]) == (85, 0, None, None)
    assert kodierung.optionen("standard")["jpeg_quality"] == 85 and kodierung.optionen("standard")["jpeg_subsampling"] == 0
    assert (kodierung.optionen("klein")["jpeg_quality"], kodierung.optionen("klein")["lange_kante_max"]) == (80, 2400)
    assert kodierung.optionen("ziel", 2.5)["ziel_mb"] == 2.5
    assert kodierung.STANDARD_GROESSE == "digital"
    assert kodierung.normalisiere_groesse("standard") == "digital"
    assert kodierung.normalisiere_groesse("klein") == "digital"
    assert kodierung.normalisiere_groesse("druck_verlustfrei") == "druck_verlustfrei"
    assert kodierung.normalisiere_groesse("unbekannt") == "digital"
    assert [kodierung.unterabtastung(q) for q in (75, 84, 85, 95)] == [2, 2, 0, 0]
    assert kodierung.mb_text(10 * kodierung.MB) == "10 MB" and kodierung.mb_text(1.44 * kodierung.MB) == "1,4 MB"


def test_seiten_dpi_und_effektive_pixel():
    assert kodierung.seiten_dpi(210.0, 4000, 0.82) == 198
    assert kodierung.seiten_dpi(210.0, 6000, 0.82) == 298
    assert kodierung.seiten_dpi(0, 4000, 0.82) is None
    assert kodierung.effektive_pixel(4000, "digital") == 4000
    assert kodierung.effektive_pixel(4000, "druck") == 6000
    assert kodierung.effektive_pixel(4000, "druck_verlustfrei") == 6000
    assert kodierung.effektive_pixel(8000, "druck") == 8000


@pytest.mark.parametrize("groesse, q, sub", [("druck", 92, 0), ("digital", 85, 0), ("klein", 80, 2)])
def test_film_finish_jpeg_je_stufe(tmp_path, groesse, q, sub):
    src = _png(tmp_path, _bild(600, 400))
    ziel = str(tmp_path / "x.jpg")
    o = kodierung.optionen(groesse)
    renderer.film_finish(src, ziel, 7, jpeg_quality=o["jpeg_quality"], jpeg_subsampling=o["jpeg_subsampling"],
                         lange_kante_max=o["lange_kante_max"])
    with Image.open(ziel) as im:
        assert JpegImagePlugin.get_sampling(im) == sub and im.size == (600, 400)
    assert _qualitaet(ziel) == q


def test_film_finish_standard_bleibt_444():
    """Ohne neue Argumente (CLI, alte Aufrufer): 4:4:4 wie bisher."""
    import inspect
    assert inspect.signature(renderer.film_finish).parameters["jpeg_subsampling"].default == 0


def test_jpeg_mit_optimierten_tabellen():
    im = _bild(800, 600)
    import io
    roh = io.BytesIO()
    im.save(roh, "JPEG", quality=85, subsampling=2)
    assert len(kodierung.jpeg_bytes(im, 85, 2)) < len(roh.getvalue())          # optimize=True: kleiner, gleiche Qualität


def test_klein_begrenzt_lange_kante_auf_2400(tmp_path):
    src = _png(tmp_path, _bild(3600, 2400, rauschen=4))
    ziel = str(tmp_path / "k.jpg")
    o = kodierung.optionen("klein")
    renderer.film_finish(src, ziel, 7, jpeg_quality=o["jpeg_quality"], jpeg_subsampling=o["jpeg_subsampling"],
                         lange_kante_max=o["lange_kante_max"])
    with Image.open(ziel) as im:
        assert im.size == (2400, 1600) and JpegImagePlugin.get_sampling(im) == 2


def test_pdf_seite_mit_unterabtastung_und_kante_behaelt_seitengroesse(tmp_path):
    src = _png(tmp_path, _bild(3600, 2400, rauschen=4))
    with pymupdf.open() as doc:
        page = bild_seite_anhaengen(doc, src, 300, 80, 2, 2400)
        assert page.rect == pymupdf.Rect(0, 0, 3600 * 72 / 300, 2400 * 72 / 300)
        info = doc.extract_image(page.get_images()[0][0])
        assert (info["width"], info["height"]) == (2400, 1600) and info["ext"] == "jpeg"


def _teil_pdf(tmp_path, k, im):
    """Wie render(..., pdf_verlustfrei=True): verlustfreies Seitenbild plus Text."""
    src = _png(tmp_path, im, f"seite{k}.png")
    pfad = str(tmp_path / f"teil{k}.pdf")
    with pymupdf.open() as doc:
        page = bild_seite_anhaengen(doc, src, 300, None)
        page.insert_text((20, 30), f"Seite{k} Suchwort", render_mode=3)
        doc.save(pfad)
    return pfad


def test_erreichbares_ziel_behaelt_volle_pixel_pdf(tmp_path):
    """Qualität zuerst: passt das Ziel bei voller Pixelzahl, wird nicht verkleinert; eine Qualität für alle Seiten."""
    teile = [_teil_pdf(tmp_path, k, _bild(3200, 2000, seed=k, rauschen=4 + 10 * k)) for k in range(3)]
    q80 = len(kodierung.pdf_kodieren(teile, 80))
    ziel_mb = q80 * 1.02 / kodierung.MB
    ziel = str(tmp_path / "buch.pdf")
    assert kodierung.pdf_auf_ziel(teile, ziel, ziel_mb)
    assert os.path.getsize(ziel) <= ziel_mb * kodierung.MB
    bilder = _pdf_bilder(ziel)
    assert {(w, h) for w, h, _q in bilder} == {(3200, 2000)}                     # volle Pixel
    assert len({q for *_wh, q in bilder}) == 1 and bilder[0][2] >= 80            # gleiche Qualität, nicht schlechter
    with pymupdf.open(ziel) as d:
        assert d[0].rect == pymupdf.Rect(0, 0, 3200 * 72 / 300, 2000 * 72 / 300)       # Seite behält ihre Größe
        assert all(f"Seite{k} Suchwort" in d[k].get_text() for k in range(3))        # Textebene bleibt


def test_verkleinert_erst_wenn_q75_nicht_passt_und_in_kleinen_schritten(tmp_path):
    teile = [_teil_pdf(tmp_path, k, _bild(3200, 2000, seed=k, rauschen=20)) for k in range(2)]
    voll75 = len(kodierung.pdf_kodieren(teile, 75))
    ziel_mb = voll75 * 0.9 / kodierung.MB                         # q75 bei vollen Pixeln knapp zu groß
    ziel = str(tmp_path / "z.pdf")
    assert kodierung.pdf_auf_ziel(teile, ziel, ziel_mb)
    bilder = _pdf_bilder(ziel)
    assert {(w, h) for w, h, _q in bilder} == {(2880, 1800)}                     # ein Schritt: 90 %
    assert min(q for *_wh, q in bilder) >= 75 and len({q for *_wh, q in bilder}) == 1


def test_zielgroesse_jpeg_je_bild_behaelt_volle_pixel(tmp_path):
    src = _png(tmp_path, _bild(3200, 2000))
    ziel = str(tmp_path / "z.jpg")
    ziel_mb = len(kodierung.jpeg_bytes(Image.open(src), 85, 0)) * 1.01 / kodierung.MB
    renderer.film_finish(src, ziel, 7, ziel_mb=ziel_mb)
    assert os.path.getsize(ziel) <= ziel_mb * kodierung.MB
    with Image.open(ziel) as im:
        assert im.size == (3200, 2000)
    assert _qualitaet(ziel) >= 85


def test_zielgroesse_unerreichbar_notstufe_bis_1200_px_und_q50(tmp_path):
    teile = [_teil_pdf(tmp_path, k, _bild(3200, 2000, seed=k, rauschen=60)) for k in range(2)]
    ziel = str(tmp_path / "klein.pdf")
    assert not kodierung.pdf_auf_ziel(teile, ziel, 0.05)
    bilder = _pdf_bilder(ziel)
    assert {(w, h) for w, h, _q in bilder} == {(1200, 750)}                      # Notstufe: nie unter 1200 px
    assert {q for *_wh, q in bilder} == {kodierung.Q_NOT}                       # nie unter Qualität 50
    with pymupdf.open(ziel) as d:
        assert "Suchwort" in d[0].get_text()
    src = _png(tmp_path, _bild(1200, 800, rauschen=60), "klein_src.png")      # kleiner als 2400: nie vergrößert
    assert not kodierung.jpeg_auf_ziel(Image.open(src), str(tmp_path / "k.jpg"), 0.01)
    with Image.open(tmp_path / "k.jpg") as im:
        assert im.size == (1200, 800)
    assert _qualitaet(str(tmp_path / "k.jpg")) == kodierung.Q_NOT


def test_zielgroesse_pdf_viele_boegen_wird_eingehalten(tmp_path):
    """Fehler 12,3 statt 10 MB: passt das PDF bei 2400 px und Qualität 75 nicht ins Ziel (viele Bögen), greift die
    Notstufe (Qualität unter 75, dann unter 2400 px) und die Datei hält die Zielgröße trotzdem ein."""
    teile = [_teil_pdf(tmp_path, k, _bild(3200, 2000, seed=k, rauschen=20)) for k in range(4)]
    boden = len(kodierung.pdf_kodieren(teile, kodierung.Q_MIN, kodierung.MIN_KANTE / 3200))
    for anteil, nur_qualitaet in ((0.8, True), (0.4, False)):     # erst nur Qualität, dann auch weniger Pixel
        ziel_mb = boden * anteil / kodierung.MB
        ziel = str(tmp_path / f"viele_{anteil}.pdf")
        assert kodierung.pdf_auf_ziel(teile, ziel, ziel_mb)
        assert os.path.getsize(ziel) <= ziel_mb * kodierung.MB
        bilder = _pdf_bilder(ziel)
        assert len({(w, h) for w, h, _q in bilder}) == 1 and len({q for *_wh, q in bilder}) == 1
        w, _h, q = bilder[0]
        if nur_qualitaet:
            assert w == kodierung.MIN_KANTE and kodierung.Q_NOT <= q < kodierung.Q_MIN
        else:
            assert kodierung.NOT_KANTE <= w < kodierung.MIN_KANTE and q >= kodierung.Q_NOT
        with pymupdf.open(ziel) as d:
            assert len(d) == 4 and "Suchwort" in d[0].get_text()


def test_zielgroesse_jpeg_notstufe_wird_eingehalten(tmp_path):
    src = _png(tmp_path, _bild(3200, 2000, rauschen=30))
    boden = len(kodierung.jpeg_bytes(kodierung.skaliert(Image.open(src).convert("RGB"), kodierung.MIN_KANTE / 3200),
                                     kodierung.Q_MIN, 2))
    ziel_mb = boden * 0.7 / kodierung.MB
    ziel = str(tmp_path / "not.jpg")
    assert kodierung.jpeg_auf_ziel(Image.open(src), ziel, ziel_mb)
    assert os.path.getsize(ziel) <= ziel_mb * kodierung.MB
    with Image.open(ziel) as im:
        assert kodierung.NOT_KANTE <= max(im.size) <= kodierung.MIN_KANTE


def test_render_buch_pdf_zielgroesse_fuer_die_ganze_datei(tmp_path, monkeypatch):
    """render_buch: Frames verlustfrei (pdf_verlustfrei), ziel_mb gilt der ganzen PDF, nicht jedem Frame."""
    gesehen = []

    def fake_render(book, idx, out, **kw):
        gesehen.append(kw)
        with pymupdf.open(_teil_pdf(tmp_path, len(gesehen), _bild(1800, 1200, seed=len(gesehen)))) as d:
            assert d.extract_image(d[0].get_images()[0][0])["ext"] == "png"
            d.save(out)
    monkeypatch.setattr(renderer, "render", fake_render)

    class Buch:
        pages = list(range(4))
        spreads = [(None, 0), (1, 2), (3, None)]
    ziel = str(tmp_path / "ganz.pdf")
    renderer.render_buch(Buch(), ziel, als_pdf=True, per_bogen={}, on_progress=None, abbrechen=threading.Event(),
                         umschlag_seiten=False, ziel_mb=3.0)
    assert all(kw.get("pdf_verlustfrei") and "ziel_mb" not in kw for kw in gesehen)
    assert os.path.getsize(ziel) <= 3.0 * kodierung.MB
    with pymupdf.open(ziel) as d:
        assert len(d) == 3 and "Suchwort" in d[2].get_text()


def _laut_und_ruhig_ziel(laut):
    """Ziel, bei dem ein lautes 3200er-Bild mit q75 nicht passt, verkleinert auf 90 % aber schon."""
    voll = len(kodierung.jpeg_bytes(laut, 75, 2))
    klein = len(kodierung.jpeg_bytes(kodierung.skaliert(laut, 0.9), 75, 2))
    return (voll + klein) / 2 / kodierung.MB


def test_render_buch_bilder_zielgroesse_je_bild_mit_gleichen_pixeln(tmp_path, monkeypatch):
    """JPEG-Ordner: Frames werden PNG-Vorlagen, danach ein Maßstab für alle, die Qualität je Bild; alle gleich groß."""
    bilder = [_bild(3200, 2000, seed=k, rauschen=r) for k, r in enumerate((3, 6, 30))]
    ziel_mb = _laut_und_ruhig_ziel(bilder[2])
    gesehen = []

    def fake_render(book, idx, out, **kw):
        bilder[len(gesehen)].save(kw["jpeg_vorlage"])
        gesehen.append(kw)
    monkeypatch.setattr(renderer, "render", fake_render)

    class Buch:
        pages = list(range(6))
        spreads = [(0, 1), (2, 3), (4, 5)]
    ordner = tmp_path / "bilder"
    renderer.render_buch(Buch(), str(ordner), als_pdf=False, per_bogen={}, on_progress=None,
                         abbrechen=threading.Event(), umschlag_seiten=False, endung=".jpg", ziel_mb=ziel_mb)
    assert all("ziel_mb" not in kw for kw in gesehen)
    dateien = sorted(ordner.iterdir())
    assert len(dateien) == 3 and all(os.path.getsize(d) <= ziel_mb * kodierung.MB for d in dateien)
    assert {Image.open(d).size for d in dateien} == {(2880, 1800)}             # alle gleich, ein Schritt kleiner
    assert all(_qualitaet(str(d)) >= 75 for d in dateien)


def test_zielgroesse_pdf_alle_seiten_gleich_viele_pixel_und_gleiche_qualitaet(tmp_path):
    teile = [_teil_pdf(tmp_path, k, _bild(3200, 2000, seed=k, rauschen=3 + 30 * k)) for k in range(3)]
    ziel = str(tmp_path / "gleich.pdf")
    kodierung.pdf_auf_ziel(teile, ziel, len(kodierung.pdf_kodieren(teile, 75)) * 0.85 / kodierung.MB)
    bilder = _pdf_bilder(ziel)
    assert len({(w, h) for w, h, _q in bilder}) == 1 and len({q for *_wh, q in bilder}) == 1
    with pymupdf.open(ziel) as d:
        assert len({tuple(p.rect) for p in d}) == 1


def test_markierte_jpeg_zielgroesse_gleiche_pixel(tmp_path):
    """RenderDienst.export (Markierte): PNG-Vorlagen, ein Maßstab für alle Bögen."""
    from bindify.render_dienst import Auftrag, RenderDienst
    bilder = [_bild(3200, 2000, seed=k, rauschen=r) for k, r in enumerate((3, 30, 6))]
    ziel_mb = _laut_und_ruhig_ziel(bilder[1])

    def render(book, idx, out, abbrechen=None, **kw):
        assert kw.get("jpeg_vorlage") and not os.path.exists(out)
        bilder[idx].save(kw["jpeg_vorlage"])
    fertig = threading.Event()
    d = RenderDienst(render, lambda *a, **k: None, lambda *a, **k: None, laufend=[], tick_s=0.01,
                     fertig=lambda t, e: fertig.set(), fehler=lambda t, e: (print(e), fertig.set()))
    auftraege = [Auftrag(None, i, {"ziel_mb": ziel_mb}, dateiname=f"M{i}.jpg") for i in range(3)]
    d.export(auftraege, str(tmp_path))
    assert fertig.wait(120)
    dateien = [tmp_path / f"M{i}.jpg" for i in range(3)]
    assert {Image.open(p).size for p in dateien} == {(2880, 1800)}
    assert all(os.path.getsize(p) <= ziel_mb * kodierung.MB for p in dateien)
    assert sorted(os.listdir(tmp_path)) == ["M0.jpg", "M1.jpg", "M2.jpg"]


def test_film_finish_zielgroesse_bricht_sofort_ab_ohne_datei(tmp_path):
    """Einzel-JPEG mit Zielgröße: gesetztes abbrechen-Event bricht vor dem Schreiben mit RenderAbbruch ab."""
    src = _png(tmp_path, _bild(800, 600))
    ziel = tmp_path / "abgebrochen.jpg"
    stop = threading.Event()
    stop.set()
    with pytest.raises(renderer.RenderAbbruch):
        renderer.film_finish(src, str(ziel), 7, ziel_mb=0.1, abbrechen=stop)
    assert not ziel.exists()


def test_pdf_auf_ziel_kodiert_q_min_nicht_doppelt(tmp_path, monkeypatch):
    """pdf_auf_ziel nutzt die bei Q_MIN bereits berechneten Bytes aus _gemeinsamer_faktor weiter (kein Doppel-Durchlauf)."""
    teile = [_teil_pdf(tmp_path, 0, _bild(1600, 1000, seed=1, rauschen=15))]
    aufrufe = []
    echt = kodierung.pdf_kodieren

    def zaehlen(t, q, faktor=1.0):
        aufrufe.append((q, round(faktor, 6)))
        return echt(t, q, faktor)
    monkeypatch.setattr(kodierung, "pdf_kodieren", zaehlen)

    # Erreichbares Ziel: (75, 1.0) darf nur genau einmal kodiert werden
    assert kodierung.pdf_auf_ziel(teile, str(tmp_path / "ok.pdf"), 5.0)
    assert aufrufe.count((kodierung.Q_MIN, 1.0)) == 1

    # Unerreichbares Ziel (auch die Notstufe scheitert): keine Kodierung läuft doppelt, die letzte ist die kleinste
    aufrufe.clear()
    assert not kodierung.pdf_auf_ziel(teile, str(tmp_path / "zu_klein.pdf"), 0.001)
    assert len(aufrufe) == len(set(aufrufe))
    assert aufrufe[-1] == (kodierung.Q_NOT, round(kodierung.NOT_KANTE / 1600, 6))


def test_zielgroesse_eingaben_werden_geprueft(tmp_path):
    src = _png(tmp_path, _bild(200, 150))
    with pytest.raises(ValueError):
        kodierung.jpegs_auf_ziel([src], [], 1.0)
    with pytest.raises(ValueError):
        kodierung.jpegs_auf_ziel([src], [str(tmp_path / "a.jpg")], 0.0)
    with pytest.raises(ValueError):
        kodierung.pdf_auf_ziel([], str(tmp_path / "leer.pdf"), 1.0)
    with pytest.raises(ValueError):
        kodierung.pdf_auf_ziel([src], str(tmp_path / "neg.pdf"), -1.0)
    assert kodierung.jpegs_auf_ziel([], [], 1.0) is True


def test_film_finish_tiff_nutzt_deflate_verlustfrei(tmp_path):
    """TIFF nutzt adobe_deflate statt LZW (verlustfrei, deutlich kleiner und schneller)."""
    src = _png(tmp_path, _bild(600, 400, rauschen=4))
    ziel = str(tmp_path / "bild.tif")
    renderer.film_finish(src, ziel, 7)
    with Image.open(ziel) as im:
        assert im.info.get("compression") == "tiff_adobe_deflate"


def test_jpeg_bytes_crasht_nicht_bei_detailreichem_444_bild():
    """q=90..94 mit 4:4:4 und optimize=True überschreitet Pillows Puffer (W×H) bei detailreichen Bildern:
    Fallback über MAXBLOCK liefert trotzdem gültiges, optimiertes JPEG."""
    im = _bild(1600, 1000, seed=1, rauschen=25)
    for q in (90, 92, 94, 95, 100):
        daten = kodierung.jpeg_bytes(im, q, 0)
        assert daten[:2] == b"\xff\xd8" and _qualitaet(daten) == q


def test_filmkorn_repro_glatt_und_haptisch_maskiert(tmp_path):
    """Auto: Repro ohne künstliches Korn (glatte Flächen -> winziges PNG), Haptisch dezent und auf Buch maskiert."""
    arr = np.zeros((300, 400, 3), dtype=np.uint8)
    arr[80:220, 100:300] = 200                                      # helles Buch auf rein schwarzem Grund
    src = _png(tmp_path, Image.fromarray(arr), "flach.png")

    repro_auto = str(tmp_path / "repro_auto.png")
    repro_stark = str(tmp_path / "repro_stark.png")
    hap_auto = str(tmp_path / "hap_auto.png")
    hap_aus = str(tmp_path / "hap_aus.png")

    renderer.film_finish(src, repro_auto, 7, profil="repro", filmkorn="auto")
    renderer.film_finish(src, repro_stark, 7, profil="repro", filmkorn="stark")
    renderer.film_finish(src, hap_auto, 7, profil="haptisch", filmkorn="auto")
    renderer.film_finish(src, hap_aus, 7, profil="haptisch", filmkorn="aus")

    ra = np.asarray(Image.open(repro_auto))
    rs = np.asarray(Image.open(repro_stark))
    ha = np.asarray(Image.open(hap_auto))
    ho = np.asarray(Image.open(hap_aus))

    assert np.std(ra[100:200, 120:280]) == 0.0                      # Repro Auto: kein Korn
    assert np.std(rs[100:200, 120:280]) > 0.5                       # Stark: deutliches Korn
    assert os.path.getsize(repro_auto) < os.path.getsize(repro_stark) * 0.25
    assert np.std(ho[100:200, 120:280]) == 0.0                      # Haptisch Aus: kein Korn
    assert np.std(ha[100:200, 120:280]) > 0.1                       # Haptisch Auto: dezentes Korn auf dem Buch
    assert np.all(ha[0:40, 0:40] == ha[0, 0])                       # schwarzer Hintergrund bleibt völlig rauschfrei


def test_webp_und_avif_export_mit_transparenz(tmp_path):
    """WebP (verlustbehaftet + verlustfrei RGBA) und AVIF (RGB + RGBA) über film_finish."""
    rgba = np.zeros((160, 200, 4), dtype=np.uint8)
    rgba[40:120, 50:150] = (180, 120, 60, 255)
    src = _png(tmp_path, Image.fromarray(rgba, "RGBA"), "rgba.png")

    wp = str(tmp_path / "bild.webp")
    wp_vf = str(tmp_path / "bild_vf.webp")
    av = str(tmp_path / "bild.avif")

    renderer.film_finish(src, wp, 7, profil="repro", freisteller="transparent", webp_quality=88, webp_lossless=False)
    renderer.film_finish(src, wp_vf, 7, profil="repro", freisteller="transparent", webp_lossless=True)
    renderer.film_finish(src, av, 7, profil="repro", freisteller="transparent", avif_quality=80)

    for pfad in (wp, wp_vf, av):
        with Image.open(pfad) as im:
            assert im.size == (200, 160) and im.mode == "RGBA"
            assert im.getpixel((5, 5))[3] == 0 and im.getpixel((100, 80))[3] == 255


def test_druck_verlustfrei_pdf_einbettung_und_kompression(tmp_path):
    """pdf_verlustfrei bettet Flate/PNG ein; compress_level=6 ist kleiner als die schnelle Vorlage (Level 1)."""
    src = _png(tmp_path, _bild(800, 600, rauschen=8))
    p1, p6 = str(tmp_path / "l1.pdf"), str(tmp_path / "l6.pdf")
    for pfad, stufe in ((p1, 1), (p6, 6)):
        with pymupdf.open() as doc:
            bild_seite_anhaengen(doc, src, 300, None, compress_level=stufe)
            doc.save(pfad, garbage=3, deflate=True)
    with pymupdf.open(p6) as d:
        info = d.extract_image(d[0].get_images()[0][0])
        assert info["ext"] == "png" and (info["width"], info["height"]) == (800, 600)
    assert os.path.getsize(p6) <= os.path.getsize(p1)


@pytest.mark.blender
def test_render_pdf_zielgroesse_und_standard_jpeg(tmp_path, testbuch_pdf):
    """Echter Render: PDF mit Zielgröße bleibt darunter und durchsuchbar; JPEG „Digital“ ist 4:4:4."""
    from bindify import cli
    from tests.conftest import buch
    druck = str(tmp_path / "d.pdf")
    cli.render(buch(), 10, druck, quality="Vorschau", pixels=4000, jpeg_quality=95)
    # 70 % von „Druck“: ohne Repro-Filmkorn ist schon „Druck“ kompakt, bei 4000 px bleibt genug Spielraum über der Textebene
    ziel, ziel_mb = str(tmp_path / "z.pdf"), 0.7 * os.path.getsize(druck) / kodierung.MB
    cli.render(buch(), 10, ziel, quality="Vorschau", pixels=4000, ziel_mb=ziel_mb)
    assert os.path.getsize(ziel) <= ziel_mb * kodierung.MB
    with pymupdf.open(ziel) as d:
        assert d[0].get_text().strip()
    jpg = str(tmp_path / "s.jpg")
    cli.render(buch(), 10, jpg, quality="Vorschau", pixels=800, **kodierung.optionen("digital"))
    with Image.open(jpg) as im:
        assert JpegImagePlugin.get_sampling(im) == 0


# ------------------------------------------------------------------ Renderauflösung zur Zielgröße
def test_vorschlag_pixel_lohnt_nur_bei_starker_kompression():
    assert kodierung.vorschlag_pixel(4000, 10) is None                    # ein Bild, 10 MB: volle Pixel passen
    assert kodierung.vorschlag_pixel(4000, 25, bilder=12, pdf=True) is None
    k = kodierung.vorschlag_pixel(4000, 10, bilder=20, pdf=True)          # 20 Bögen in 10 MB: ~0,5 MB je Bild
    assert k is not None and kodierung.MIN_KANTE <= k <= 4000 * kodierung.VORSCHLAG_AB and k % 100 == 0


def test_vorschlag_pixel_nie_unter_min_kante_und_nie_ueber_px():
    assert kodierung.vorschlag_pixel(6000, 0.2) == kodierung.MIN_KANTE    # winziges Ziel: Untergrenze der Kodierung
    assert kodierung.vorschlag_pixel(kodierung.MIN_KANTE, 0.2) is None     # schon an der Untergrenze: nichts zu sparen
    for mb in (0.3, 0.8, 1.5, 3.0, 8.0):
        k = kodierung.vorschlag_pixel(8000, mb)
        assert k is None or kodierung.MIN_KANTE <= k < 8000


def test_vorschlag_pixel_waechst_mit_dem_ziel_und_sinkt_mit_der_bildzahl():
    kanten = [kodierung.vorschlag_pixel(9000, mb) or 9000 for mb in (0.5, 1, 2, 4, 8)]
    assert kanten == sorted(kanten)
    assert kodierung.vorschlag_pixel(9000, 4, bilder=8) < kodierung.vorschlag_pixel(9000, 4, bilder=2)
    assert kodierung.vorschlag_pixel(9000, 1, pdf=True) <= kodierung.vorschlag_pixel(9000, 1)


def test_vorschlag_pixel_passt_zur_kodierung():
    """Die vorgeschlagene Fläche bei BPP_VORSCHLAG Bits je Pixel liegt im Budget."""
    k = kodierung.vorschlag_pixel(9000, 2.0, verhaeltnis=1.5)
    assert k * (k / 1.5) * kodierung.BPP_VORSCHLAG / 8 <= 2.0 * kodierung.MB
    assert kodierung.vorschlag_pixel(9000, 2.0, verhaeltnis=1 / 1.5) == k           # Hochformat wie Querformat


def test_vorschlag_pixel_ohne_angaben():
    for args in ((None, 1), (4000, None), (4000, 0), (4000, -1), (4000, 1, 1, 0)):
        assert kodierung.vorschlag_pixel(*args) is None


def test_zeitersparnis():
    assert kodierung.zeitersparnis(4000, 2000) == pytest.approx(0.75)
    assert kodierung.zeitersparnis(4000, 4000) == 0.0 and kodierung.zeitersparnis(4000, None) == 0.0
