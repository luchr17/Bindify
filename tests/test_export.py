import glob
import os
import shutil
import tempfile

import numpy as np
import pytest
from PIL import Image

from bindify import cli
from tests.conftest import buch, fake_blender


def r(tmp_path, name, **o):
    ziel = str(tmp_path / name)
    assert cli.render(buch(), 10, ziel, quality="Vorschau", **o) == ziel
    return Image.open(ziel)


@pytest.mark.blender
def test_pixel_und_format(tmp_path, testbuch_pdf):
    assert r(tmp_path, "a.png", pixels=800).size == (800, 534)
    assert r(tmp_path, "b.png", pixels=1000, format="4:5").size == (800, 1000)


@pytest.mark.blender
def test_pixel_grenzen(tmp_path, testbuch_pdf):
    assert r(tmp_path, "c.png", pixels=100).size[0] == 500        # nach unten begrenzt
    assert cli.aufloesung("3:2", min(99999, cli.PIXEL_MAX)) == (12000, 8000)


@pytest.mark.blender
def test_jpeg(tmp_path, testbuch_pdf):
    img = r(tmp_path, "d.jpg", pixels=800, background="black")
    assert img.format == "JPEG" and img.mode == "RGB"
    assert np.asarray(img.convert("L"))[:10, :10].mean() < 10


@pytest.mark.blender
def test_jpeg_qualitaet_wirkt(tmp_path, testbuch_pdf):
    r(tmp_path, "hi.jpg", pixels=800, jpeg_quality=98)
    r(tmp_path, "lo.jpg", pixels=800, jpeg_quality=60)
    assert os.path.getsize(tmp_path / "lo.jpg") < 0.6 * os.path.getsize(tmp_path / "hi.jpg")


@pytest.mark.blender
def test_tiff(tmp_path, testbuch_pdf):
    img = r(tmp_path, "e.tif", pixels=800)
    assert img.format == "TIFF" and img.mode == "RGB" and img.size == (800, 534)


@pytest.mark.parametrize("name", ["x.bmp", "ohne_endung"])
def test_unbekanntes_format(tmp_path, testbuch_pdf, name):
    with pytest.raises(RuntimeError, match="Dateiformat"):
        cli.render(buch(), 10, str(tmp_path / name), quality="Vorschau")
    assert not os.path.exists(tmp_path / name)


@pytest.mark.blender
def test_kein_temp_rest(tmp_path, testbuch_pdf):
    r(tmp_path, "f.png", pixels=600)
    assert glob.glob(os.path.join(tempfile.gettempdir(), "bindify_render*")) == []


def test_abgebrochene_laeufe_werden_aufgeraeumt():
    # Rest eines abgebrochenen Laufs (alt) und ein gerade laufender (frisch)
    alt = tempfile.mkdtemp(prefix="bindify_render_")
    frisch = tempfile.mkdtemp(prefix="bindify_render_")
    open(os.path.join(alt, "job.json"), "w").close()
    os.utime(alt, (0, 0))
    try:
        cli._alte_reste_entfernen()
        assert not os.path.exists(alt)
        assert os.path.exists(frisch)
    finally:
        shutil.rmtree(alt, ignore_errors=True)
        shutil.rmtree(frisch, ignore_errors=True)


def _job_von_render(tmp_path, **o):
    """Ruft render() mit einem Fake-Blender auf, der nur job.json kopiert; liefert den Job."""
    import json
    ziel = tmp_path / "job_kopie.json"
    fake = fake_blender(tmp_path, "fake_blender",
                        f'import shutil, sys\nshutil.copy(sys.argv[-1], r"{ziel}")\nsys.exit(1)\n')
    o.setdefault("quality", "Vorschau")
    with pytest.raises(RuntimeError):
        cli.render(buch(), 0, str(tmp_path / "x.png"), blender=str(fake), **o)
    return json.loads(ziel.read_text())


def test_denoise_gpu_nur_in_der_vorschau(tmp_path, testbuch_pdf):
    assert _job_von_render(tmp_path)["denoise_gpu"] is True
    assert _job_von_render(tmp_path, quality="Hoch")["denoise_gpu"] is False


def test_min_pixel_hebt_aufloesung_an_aber_verkleinert_nicht(tmp_path, testbuch_pdf):
    assert _job_von_render(tmp_path, quality="Hoch", pixels=4000, min_pixel=6000)["res_x"] == 6000
    assert _job_von_render(tmp_path, quality="Hoch", pixels=8000, min_pixel=6000)["res_x"] == 8000


def test_stehend_job_enthaelt_eigene_lichter(tmp_path, testbuch_pdf):
    lichter = [dict(name="Hauptlicht", az=-10.0, el=40.0, dist=1.1, size=1.0, power=9.0, on=True)]
    cam = dict(az=5.0, el=18.0, dist=0.8, lens=85.0)
    job = _job_von_render(tmp_path, cover="stand", stand_lights=lichter, stand_cam=cam, stand_open=44.0, stand_fan=30.0)
    assert job["stand_lights"] == lichter
    assert job["stand_cam"] == cam
    assert (job["stand_open"], job["stand_fan"]) == (44.0, 30.0)


def test_stehend_standardlichter_hauptlicht_von_vorne(tmp_path, testbuch_pdf):
    job = _job_von_render(tmp_path, cover="stand")
    assert job["stand_lights"] == cli.STAND_LIGHTS_DEFAULT
    haupt = next(l for l in job["stand_lights"] if l["name"] == "Hauptlicht")
    assert abs(haupt["az"]) < 90


def test_papier_standard_aendert_den_job_nicht(tmp_path, testbuch_pdf):
    job = _job_von_render(tmp_path)
    assert job["paper_color"] == [0.86, 0.855, 0.83]
    assert (job["paper_rough"], job["paper_spec"]) == (0.72, 0.25)
    assert job["thickness_mm"] == buch().thickness_mm and job["bow_mm"] == 4.0
    assert job["paper_stiff"] == 1.0 and job["paper_trans"] == 1.0 and job["sheet_mm"] == 0.12


def test_papier_regler_wirken_im_job(tmp_path, testbuch_pdf):
    job = _job_von_render(tmp_path, papierton="creme", grammatur=200, oberflaeche="glänzend")
    from buchgeometrie import PAPIERTOENE, OBERFLAECHEN, buchdicke_mm, steifigkeit, durchscheinen
    assert job["paper_color"] == list(PAPIERTOENE["creme"])
    assert (job["paper_rough"], job["paper_spec"]) == OBERFLAECHEN["glänzend"]
    assert job["thickness_mm"] == pytest.approx(buchdicke_mm(len(buch().pages), 200))
    assert job["bow_mm"] == pytest.approx(4.0 * steifigkeit(200))
    assert job["paper_stiff"] == steifigkeit(200) and job["paper_trans"] == durchscheinen(200)


def test_papier_manuelle_dicke_bleibt(tmp_path, testbuch_pdf):
    assert _job_von_render(tmp_path, grammatur=200, thickness_mm=9.0)["thickness_mm"] == 9.0


def test_cover_standard_ist_graupappe(tmp_path, testbuch_pdf):
    c = _job_von_render(tmp_path)["cover_spec"]
    assert c == dict(material="Graupappe", thickness_mm=2.0, color=None, tone=1.0, motif="gelasert", overhang_mm=0.0, flex_mm=0.0)


def test_cover_regler_wirken_im_job(tmp_path, testbuch_pdf):
    c = _job_von_render(tmp_path, cover_material="Leinen", cover_staerke=3.0, cover_farbe="#336699",
                        cover_motiv="gelasert")["cover_spec"]
    assert (c["material"], c["thickness_mm"], c["motif"]) == ("Leinen", 3.0, "gelasert")
    assert c["color"] == pytest.approx([0.0331, 0.1329, 0.3185], abs=1e-3)
    g = _job_von_render(tmp_path, cover_ton="dunkel")["cover_spec"]
    assert g["tone"] == 0.7
    assert _job_von_render(tmp_path, cover_material="ohne Umschlag")["cover_spec"]["thickness_mm"] == pytest.approx(0.12)


@pytest.mark.blender
def test_seitenzuordnung_aus_blender(tmp_path, testbuch_pdf):
    import json
    pm = tmp_path / "page_map.json"
    r(tmp_path, "pm.png", pixels=800, page_map_out=str(pm))
    d = json.loads(pm.read_text())
    assert d["res"] == [800, 534]
    for seite in ("left", "right"):
        g = d["pages"][seite]
        assert len(g) == 41 * 41
        assert sum(p[4] for p in g) >= 0.9 * len(g)                    # fast alles sichtbar
    rechts = d["pages"]["right"]
    ecke = lambda u, v: next(p for p in rechts if abs(p[0] - u) < 1e-9 and abs(p[1] - v) < 1e-9)
    oben_links, unten_rechts = ecke(0, 0), ecke(1, 1)
    assert oben_links[2] > 400 and oben_links[3] < 267                  # rechte Hälfte, obere Bildhälfte
    assert unten_rechts[2] > oben_links[2] and unten_rechts[3] > oben_links[3]
    assert d["pages"]["left"][0][2] < 400                               # linke Seite liegt links


@pytest.mark.blender
def test_ohne_page_map_keine_datei(tmp_path, testbuch_pdf):
    r(tmp_path, "np.png", pixels=800)
    assert not list(tmp_path.glob("*.json"))


def _buchpixel(img, schwelle=30):
    a = np.asarray(img.convert("L"), dtype=float)
    ys, xs = np.nonzero(a > schwelle)
    return xs, ys, a.shape


def _geschlossen(tmp_path, name, seite, **o):
    ziel = str(tmp_path / name)
    cli.render(buch(), 0, ziel, quality="Vorschau", pixels=800, cover="closed", frame_fix=True,
                        closed_side=seite, binding="faden", **o)
    return Image.open(ziel)


@pytest.mark.blender
def test_geschlossenes_buch_rechts_und_links(tmp_path, testbuch_pdf):
    xs, ys, (h, w) = _buchpixel(_geschlossen(tmp_path, "re.png", "right"))
    assert xs.mean() > 0.55 * w and xs.min() > 0.40 * w            # Rücken etwa in der Bildmitte, Buch nach rechts
    xs, ys, (h, w) = _buchpixel(_geschlossen(tmp_path, "li.png", "left"))
    assert xs.mean() < 0.45 * w and xs.max() < 0.60 * w


@pytest.mark.blender
def test_fester_ausschnitt_gleiche_buchhoehe(tmp_path, testbuch_pdf):
    zu = _geschlossen(tmp_path, "zu.png", "right")
    ziel = str(tmp_path / "offen.png")
    cli.render(buch(), 10, ziel, quality="Vorschau", pixels=800, frame_fix=True, binding="faden")
    _, ys_zu, _ = _buchpixel(zu)
    _, ys_offen, _ = _buchpixel(Image.open(ziel))
    hoehe = lambda ys: ys.max() - ys.min()
    assert abs(hoehe(ys_zu) - hoehe(ys_offen)) / hoehe(ys_offen) < 0.03


@pytest.mark.blender
def test_ohne_frame_fix_bleibt_nur_cover_mittig(tmp_path, testbuch_pdf):
    ziel = str(tmp_path / "mitte.png")
    cli.render(buch(), 0, ziel, quality="Vorschau", pixels=800, cover="closed", binding="faden")
    xs, _, (h, w) = _buchpixel(Image.open(ziel))
    assert 0.45 * w < xs.mean() < 0.55 * w


def _pngs_von_render(tmp_path, name, **o):
    """Fake-Blender, der die übergebenen Seitenbilder (left_png/right_png/turn_*) kopiert."""
    import json
    import shutil
    ziel = tmp_path / name
    ziel.mkdir()
    fake = fake_blender(tmp_path, f"fake_{name}", f'''import json, shutil, sys
job = json.load(open(sys.argv[-1], encoding="utf-8"))
for k in ("left_png", "right_png", "turn_front_png", "turn_back_png"):
    if k in job:
        shutil.copy(job[k], r"{ziel}/" + k + ".png")
sys.exit(1)
''')
    idx = o.pop("idx", 6)
    with pytest.raises(RuntimeError):
        cli.render(buch(), idx, str(tmp_path / (name + ".png")), quality="Vorschau", blender=str(fake), **o)
    return {p.stem: np.asarray(Image.open(p).convert("RGB"), dtype=int) for p in ziel.glob("*.png")}


def test_druckausgleich_wirkt_nur_auf_seitenbilder(tmp_path, testbuch_pdf):
    aus = _pngs_von_render(tmp_path, "aus", papierton="creme", druckausgleich=0.0)
    an = _pngs_von_render(tmp_path, "an", papierton="creme", druckausgleich=1.0)
    ohne_angabe = _pngs_von_render(tmp_path, "std", papierton="creme")
    for k in ("left_png", "right_png"):
        assert not np.array_equal(aus[k], ohne_angabe[k])              # Standard: automatischer Ausgleich, immer an
        assert not np.array_equal(aus[k], an[k])
        assert an[k].min() <= aus[k].min() and (aus[k] == 255).all(axis=-1).sum() <= (an[k] == 255).all(axis=-1).sum() + 1
    # Papierweiß bleibt: reines Weiß der Seite bleibt Weiß
    weiss = (aus["right_png"] == 255).all(axis=-1)
    assert (an["right_png"][weiss] == 255).all() and (ohne_angabe["right_png"][weiss] == 255).all()
    # Cover bleibt unberührt
    c0 = _pngs_von_render(tmp_path, "c0", cover="closed", idx=0, druckausgleich=0.0)
    c1 = _pngs_von_render(tmp_path, "c1", cover="closed", idx=0, druckausgleich=1.0)
    assert np.array_equal(c0["left_png"], c1["left_png"]) and np.array_equal(c0["right_png"], c1["right_png"])
    # Umblätter-Blatt wird mit ausgeglichen
    t0 = _pngs_von_render(tmp_path, "t0", turn_side="right", druckausgleich=0.0)
    t1 = _pngs_von_render(tmp_path, "t1", turn_side="right", druckausgleich=1.0)
    assert not np.array_equal(t0["turn_front_png"], t1["turn_front_png"])


def test_oberflaeche_seidenmatt_wird_zu_matt(tmp_path):
    alt = _job_von_render(tmp_path, oberflaeche="seidenmatt")
    assert (alt["paper_rough"], alt["paper_spec"]) == (0.72, 0.25)


def test_papierton_chamois_wird_zu_creme(tmp_path):
    from buchgeometrie import PAPIERTOENE
    alt = _job_von_render(tmp_path, papierton="chamois")
    assert alt["paper_color"] == list(PAPIERTOENE["creme"])
