"""anordnung.py: Laden/Speichern, Prüfung, Job für Blender (Fake-Blender) und Render mehrerer Bücher (Blender)."""
import json
import os
import shutil

import numpy as np
import pytest
from PIL import Image

import anordnung
from bindify import buch
from bindify import cli
from tests.conftest import fake_blender


def _buch(pdf, **o):
    return {"pdf": pdf, "platzierung": "raster", "zelle": [0, 0], "position_mm": [0, 0], "drehung_grad": 0,
            "zustand": "zu", "bogen": 7, "einstellungen": {}, **o}


def _flaechen(maske, wachsen=3):
    """Größen der zusammenhängenden Flächen (4er-Nachbarschaft) einer Bool-Maske, nachdem sie ``wachsen`` Schritte mit
    einem Kreuz gewachsen ist; wie ``scipy.ndimage.label(binary_dilation(maske, iterations=wachsen))``, nur NumPy."""
    m = np.asarray(maske, dtype=bool).copy()
    for _ in range(wachsen):
        g = m.copy()
        g[1:] |= m[:-1]
        g[:-1] |= m[1:]
        g[:, 1:] |= m[:, :-1]
        g[:, :-1] |= m[:, 1:]
        m = g
    h, w = m.shape
    offen = m.tolist()                       # Listen statt Array-Zugriffen: die Flutfüllung bleibt schnell
    groessen = []
    for y0, x0 in zip(*np.nonzero(m)):
        if not offen[y0][x0]:
            continue
        offen[y0][x0] = False
        stapel, n = [(int(y0), int(x0))], 0
        while stapel:
            y, x = stapel.pop()
            n += 1
            for ny, nx in ((y - 1, x), (y + 1, x), (y, x - 1), (y, x + 1)):
                if 0 <= ny < h and 0 <= nx < w and offen[ny][nx]:
                    offen[ny][nx] = False
                    stapel.append((ny, nx))
        groessen.append(n)
    return groessen


def test_flaechen_zaehlt_wie_scipy():
    m = np.zeros((40, 60), bool)
    m[2:10, 2:10] = True                     # Fläche 1
    m[2:10, 15:20] = True                    # 5 px Lücke: nach 3 Schritten verbunden
    m[30:35, 40:58] = True                   # Fläche 3, weit weg
    m[20, 30] = m[21, 31] = True             # diagonal: nach dem Wachsen eine Fläche
    assert sorted(_flaechen(m, 0)) == [1, 1, 40, 64, 90]
    assert len(_flaechen(m, 3)) == 3
    assert len(_flaechen(m, 2)) == 4         # 2 px Wachstum: Lücke von 5 px bleibt (10+2 < 15-2)


def _anordnung(pdf, **o):
    return {"version": 1, "spalten": 2, "reihen": 2, "abstand_mm": 40, "zugeklappte_zentrieren": False,
            "mindestabstand_mm": 15,
            "global": {"look": "repro", "hintergrund": "schwarz", "format": "1:1", "seed": 11},
            "buecher": [_buch(pdf, zelle=[0, 0], zustand="offen"), _buch(pdf, zelle=[1, 0]),
                        _buch(pdf, zelle=[0, 1], einstellungen={"cover_material": "Leinen"})], **o}


def _job_von(tmp_path, a, **kw):
    """render_anordnung mit Fake-Blender, der nur job.json kopiert und abbricht; liefert den Job."""
    ziel = tmp_path / "job_kopie.json"
    fake = fake_blender(tmp_path, "fake_blender",
                        f'import shutil, sys\nshutil.copy(sys.argv[-1], r"{ziel}")\nsys.exit(1)\n')
    with pytest.raises(RuntimeError):
        anordnung.render_anordnung(a, str(tmp_path / "x.png"), qualitaet="Vorschau", pixel=700, blender=fake, **kw)
    return json.loads(ziel.read_text())


def test_speichern_laden_rundreise_mit_relativen_pfaden(tmp_path, testbuch_pdf):
    ordner = tmp_path / "projekt"
    ordner.mkdir()
    pdf = str(shutil.copy(testbuch_pdf, ordner / "a.pdf"))
    a = _anordnung(pdf)
    datei = str(ordner / "meine.bindify.json")
    anordnung.speichern(a, datei)
    roh = json.loads(open(datei, encoding="utf-8").read())
    assert [b["pdf"] for b in roh["buecher"]] == ["a.pdf"] * 3          # relativ zur Datei
    assert anordnung.laden(datei) == a                                  # laden liefert absolute Pfade wie gespeichert


def test_laden_fehlendes_pdf_bleibt_platzhalter(tmp_path):
    a = _anordnung(str(tmp_path / "weg.pdf"))
    datei = str(tmp_path / "x.bindify.json")
    anordnung.speichern(a, datei)
    assert anordnung.laden(datei)["buecher"][0]["pdf"] == str(tmp_path / "weg.pdf")


def test_unbekannte_version_wird_abgelehnt(tmp_path):
    datei = tmp_path / "x.bindify.json"
    datei.write_text(json.dumps({"version": 99, "buecher": []}), encoding="utf-8")
    with pytest.raises(ValueError, match="Version"):
        anordnung.laden(str(datei))


def test_bildfolge_rundreise_je_datei_relativ(tmp_path):
    """Bildfolge = mehrere Pfade mit TRENNER in einem Eintrag: jeder Pfad einzeln relativ bzw. wieder absolut."""
    ordner = tmp_path / "projekt"
    (ordner / "bilder").mkdir(parents=True)
    bilder = [str(ordner / "bilder" / f"{k}.png") for k in (1, 2)]
    a = _anordnung(buch.TRENNER.join(bilder))
    datei = str(ordner / "f.bindify.json")
    anordnung.speichern(a, datei)
    roh = json.loads(open(datei, encoding="utf-8").read())
    assert roh["buecher"][0]["pdf"] == "bilder/1.png\nbilder/2.png"
    assert anordnung.laden(datei)["buecher"][0]["pdf"].split(buch.TRENNER) == bilder


@pytest.mark.skipif(os.name == "nt", reason="Windows-Pfade auf POSIX")
def test_windows_pfade_auf_posix_bleiben_beim_speichern(tmp_path):
    pfade = ["\\\\server\\freigabe\\a.pdf", "C:\\Daten\\b.pdf"]
    a = _anordnung(pfade[0])
    a["buecher"][1]["pdf"] = pfade[1]
    datei = str(tmp_path / "w.bindify.json")
    anordnung.speichern(a, datei)
    roh = json.loads(open(datei, encoding="utf-8").read())
    assert [b["pdf"] for b in roh["buecher"][:2]] == pfade
    assert [b["pdf"] for b in anordnung.laden(datei)["buecher"][:2]] == pfade


@pytest.mark.parametrize("version", [True, 1.0, "1"])
def test_version_muss_ganze_zahl_sein(tmp_path, version):
    datei = tmp_path / "x.bindify.json"
    datei.write_text(json.dumps({"version": version, "buecher": []}), encoding="utf-8")
    with pytest.raises(ValueError, match="Version"):
        anordnung.laden(str(datei))


def test_null_werte_wie_fehlend(tmp_path, testbuch_pdf):
    datei = tmp_path / "n.bindify.json"
    datei.write_text(json.dumps({"version": 1, "buecher": None}), encoding="utf-8")
    assert anordnung.laden(str(datei))["buecher"] == []
    a = {"global": {"look": None, "format": None, "hintergrund": None}}
    o = anordnung._optionen(a, _buch(testbuch_pdf, einstellungen=None))
    assert (o["look"], o["format"], o["background"]) == ("repro", anordnung.DEFAULTS["format"], "white")


def test_fehlendes_pdf_verweigert_mit_dateiname(tmp_path, testbuch_pdf):
    a = _anordnung(testbuch_pdf)
    a["buecher"][1]["pdf"] = str(tmp_path / "fehlt_Broschuere.pdf")
    with pytest.raises(RuntimeError, match="fehlt_Broschuere.pdf"):
        anordnung.render_anordnung(a, str(tmp_path / "x.png"), qualitaet="Vorschau", pixel=700, blender="/nix")


def test_konflikt_verweigert(tmp_path, testbuch_pdf):
    a = _anordnung(testbuch_pdf)
    a["buecher"][1]["zelle"] = [0, 0]                                   # doppelt belegt
    with pytest.raises(RuntimeError, match="doppelt belegt"):
        anordnung.render_anordnung(a, str(tmp_path / "x.png"), qualitaet="Vorschau", pixel=700, blender="/nix")


def test_stehend_nicht_erlaubt(tmp_path, testbuch_pdf):
    a = _anordnung(testbuch_pdf)
    a["buecher"][0]["zustand"] = "stehend"
    with pytest.raises(RuntimeError, match="stehend"):
        anordnung.render_anordnung(a, str(tmp_path / "x.png"), qualitaet="Vorschau", pixel=700, blender="/nix")


def test_job_enthaelt_alle_buecher_mit_ursprung(tmp_path, testbuch_pdf):
    job = _job_von(tmp_path, _anordnung(testbuch_pdf))
    assert (job["look"], job["background"], job["seed"]) == ("repro", "black", 11)
    assert len(job["buecher"]) == 3 and "stand_cam" not in job
    pdfbuch = cli.Book(testbuch_pdf)
    zw, zh = anordnung.zellraster(_anordnung(testbuch_pdf), [pdfbuch] * 3)[:2]
    # 2x2-Raster um den Ursprung: Zelle (0,0) links oben, (1,0) rechts oben, (0,1) links unten
    erw = [(-zw / 2, zh / 2), (zw / 2, zh / 2), (-zw / 2, -zh / 2)]
    for b, (x, y) in zip(job["buecher"], erw):
        assert b["ursprung_mm"] == pytest.approx([x, y]) and b["drehung_grad"] == 0
    assert [b["cover"] for b in job["buecher"]] == ["none", "closed", "closed"]
    assert job["buecher"][1]["frame_fix"] and job["buecher"][1]["closed_side"] == "right"
    assert job["buecher"][2]["cover_spec"]["material"] == "Leinen"
    for b in job["buecher"]:
        assert os.path.basename(b["left_png"]).startswith("b") and b["page_w_mm"] == pytest.approx(pdfbuch.page_w_mm)
    assert len({b["left_png"] for b in job["buecher"]}) == 3            # je Buch eigene Bilder


def test_zugeklappt_zentriert_und_frei_gedreht(tmp_path, testbuch_pdf):
    a = _anordnung(testbuch_pdf, zugeklappte_zentrieren=True)
    a["buecher"][2].update(platzierung="frei", position_mm=[10.0, -300.0], drehung_grad=30)
    job = _job_von(tmp_path, a)
    pdfbuch = cli.Book(testbuch_pdf)
    zw, zh = anordnung.zellraster(a, [pdfbuch] * 3)[:2]
    assert job["buecher"][1]["ursprung_mm"] == pytest.approx([zw / 2 - pdfbuch.page_w_mm / 2, zh / 2])
    assert job["buecher"][2]["ursprung_mm"] == [10.0, -300.0] and job["buecher"][2]["drehung_grad"] == 30


def test_zustaende_hinten_und_umgedreht_im_job(tmp_path, testbuch_pdf):
    """Rückseite oben: zugeklappt nach links (Rücken rechts), zentriert rechts der Zellmitte; umgedreht: Mitte
    aufgeschlagen, Seiten nach unten, Rücken auf der Zellmitte. Beide zeigen die Umschlagseiten."""
    a = _anordnung(testbuch_pdf, zugeklappte_zentrieren=True)
    a["buecher"][1]["zustand"] = "hinten"
    a["buecher"][2]["zustand"] = "umgedreht"
    job = _job_von(tmp_path, a)
    pdfbuch = cli.Book(testbuch_pdf)
    zw, zh = anordnung.zellraster(a, [pdfbuch] * 3)[:2]
    b1, b2 = job["buecher"][1], job["buecher"][2]
    assert (b1["cover"], b1["closed_side"], b1["frame_fix"]) == ("closed", "left", True)
    assert b1["ursprung_mm"] == pytest.approx([zw / 2 + pdfbuch.page_w_mm / 2, zh / 2])
    assert (b2["cover"], b2["frame_fix"], b2["gutter_thread"]) == ("flip", False, False)
    assert b2["ursprung_mm"] == pytest.approx([-zw / 2, -zh / 2])      # umgedreht: nie verschoben


@pytest.mark.blender
@pytest.mark.parametrize("zustand", ["hinten", "umgedreht"])
def test_render_hinten_und_umgedreht(tmp_path, testbuch_pdf, zustand):
    """Rückseite oben bzw. umgedreht: rendert ohne Fehler, Bücher bleiben getrennt und im Bild."""
    a = _anordnung(testbuch_pdf)
    for b in a["buecher"]:
        b["zustand"] = zustand
    ziel = str(tmp_path / "zustand.png")
    anordnung.render_anordnung(a, ziel, qualitaet="Vorschau", pixel=1000)
    grau = np.asarray(Image.open(ziel).convert("L"))
    gross = [f for f in _flaechen(grau > 40, wachsen=3) if f > 2000]
    assert len(gross) == 3, gross
    assert not np.any(grau[:3] > 40)


@pytest.mark.blender
def test_render_zwei_mal_zwei_drei_getrennte_buchflaechen(tmp_path, testbuch_pdf):
    """Drei Bücher (eines offen) im 2×2-Raster: drei getrennte Flächen auf Schwarz, keine berührt eine andere."""
    a = _anordnung(testbuch_pdf)
    ziel = str(tmp_path / "raster.png")
    anordnung.render_anordnung(a, ziel, qualitaet="Vorschau", pixel=1200)
    maske = np.asarray(Image.open(ziel).convert("L")) > 40
    flaechen = _flaechen(maske, wachsen=3)
    gross = [f for f in flaechen if f > 2000]
    assert len(gross) == 3, flaechen
    assert not np.any(np.asarray(Image.open(ziel).convert("L"))[:3] > 40)    # nichts am Bildrand abgeschnitten


@pytest.mark.blender
@pytest.mark.parametrize("hintergrund", ["weiss-nahtlos", "transparent"])
def test_freisteller_mit_anordnung(tmp_path, testbuch_pdf, hintergrund):
    """Schattenfänger-Hintergründe: Rand exakt Weiß bzw. Alpha 0, Bücher deckend."""
    a = _anordnung(testbuch_pdf)
    a["global"]["hintergrund"] = hintergrund
    ziel = str(tmp_path / "frei.png")
    anordnung.render_anordnung(a, ziel, qualitaet="Vorschau", pixel=800)
    bild = Image.open(ziel)
    if hintergrund == "transparent":
        assert bild.mode == "RGBA" and np.asarray(bild)[:5, :5, 3].max() == 0 and np.asarray(bild)[..., 3].max() == 255
    else:
        assert np.asarray(bild.convert("RGB"))[:5, :5].min() == 255


def test_freies_format_wird_durchgereicht_und_ungueltiges_vor_blender_gemeldet(tmp_path, testbuch_pdf):
    a = _anordnung(testbuch_pdf)
    a["global"]["format"] = "21:9"
    job = _job_von(tmp_path, a)
    assert job["res_x"] / job["res_y"] == pytest.approx(21 / 9, rel=0.01)
    a["global"]["format"] = "quatsch"
    with pytest.raises(RuntimeError, match="(?i)format|verh"):
        anordnung.render_anordnung(a, str(tmp_path / "x.png"), qualitaet="Vorschau", pixel=700, blender="/nix")


def test_kodierung_erreicht_das_jpeg_ohne_blender(tmp_path, testbuch_pdf):
    """Fake-Blender schreibt ein Bild in Jobgröße: „Digital“ wird ein 4:4:4-JPEG, WebP & min_pixel greifen."""
    from PIL import Image, JpegImagePlugin
    from bindify import kodierung
    fake = fake_blender(tmp_path, "fake_groesse",
                        "import json, sys\nfrom PIL import Image\nj = json.load(open(sys.argv[-1], encoding='utf-8'))\n"
                        "Image.new('RGB', (j['res_x'], j['res_y']), 'gray').save(j['out_png'])\n")
    ziel = str(tmp_path / "a.jpg")
    anordnung.render_anordnung(_anordnung(testbuch_pdf), ziel, qualitaet="Vorschau", pixel=700, blender=fake,
                               kodierung=kodierung.optionen("digital"))
    with Image.open(ziel) as im:
        assert JpegImagePlugin.get_sampling(im) == 0
    wp = str(tmp_path / "a.webp")
    anordnung.render_anordnung(_anordnung(testbuch_pdf), wp, qualitaet="Vorschau", pixel=700, blender=fake,
                               kodierung=kodierung.optionen("digital"))
    with Image.open(wp) as im:
        assert im.format == "WEBP" and max(im.size) == 700
