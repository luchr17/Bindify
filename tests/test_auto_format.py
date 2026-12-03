"""Bildformat „Auto“: Verhältnis des aufgeschlagenen Buchs, gleicher Rand rundum (Repro)."""
import numpy as np
import pytest

from buchgeometrie import FORMAT_WERTE, aufloesung, auto_verhaeltnis, breitenanteil, seitenverhaeltnis
from bindify import texte
from bindify.einstellungen import Einstellungen
from bindify.rezepte import eingebaute


# --- reine Rechnung
@pytest.mark.parametrize("b,h,erwartet", [
    (210, 297, 420 / 297),        # A4 hoch: zwei Seiten nebeneinander, ca. 1,41
    (148, 210, 296 / 210),        # A5 hoch
    (200, 200, 2.0),              # quadratische Seiten: aufgeschlagen 2:1
])
def test_auto_verhaeltnis_aus_seitenmassen(b, h, erwartet):
    assert auto_verhaeltnis(b, h) == pytest.approx(erwartet)


def test_auto_verhaeltnis_mit_ueberstand():
    assert auto_verhaeltnis(210, 297, 5) == pytest.approx(2 * 215 / 307)


@pytest.mark.parametrize("b,h,anteil", [(210, 297, 0.82), (148, 210, 0.94), (200, 200, 0.7)])
def test_auto_verhaeltnis_gleicher_rand_rundum(b, h, anteil):
    """Bild = Buch + Rand r auf allen vier Seiten; das Buch füllt `anteil` der Breite."""
    v = auto_verhaeltnis(b, h, 0.0, anteil)
    bild_b = 2 * b / anteil
    rand = (bild_b - 2 * b) / 2
    assert bild_b / v == pytest.approx(h + 2 * rand)


def test_auto_aufloesung_folgt_dem_buch():
    assert aufloesung("auto", 4000, auto_verhaeltnis(210, 297)) == (4000, 2828)     # reines Buchverhältnis
    assert aufloesung("auto", 1500, 2.0) == (1500, 750)
    assert aufloesung("auto", 1500) == (1500, 1000)            # ohne Verhältnis: Rückfall 3:2
    assert aufloesung("Auto", 1500) == (1500, 1000)
    assert aufloesung("3:2", 1500, 2.0) == (1500, 1000)        # feste Formate ignorieren das Verhältnis


def test_seitenverhaeltnis_auto_ist_rueckfall_3_zu_2():
    assert seitenverhaeltnis("auto") == 1.5
    assert FORMAT_WERTE[0] == "auto" and "3:2" in FORMAT_WERTE


def test_breitenanteil_festes_format_zu_klein():
    # A4, 3:2, 82 %: die Höhe begrenzt (82 % der Bildhöhe), in der Breite füllt das Buch nur ~77 %
    assert breitenanteil("3:2", 82, 210, 297) == pytest.approx(0.82 * 1.4141 / 1.5, abs=0.002)
    assert breitenanteil("297x210", 94, 210, 297) == pytest.approx(0.94 * 1.4141 / (297 / 210), abs=0.002)
    assert breitenanteil("3:2", 100, 210, 297) == pytest.approx(1.4141 / 1.5, abs=0.002)    # 100 %: berührt oben/unten
    assert breitenanteil("auto", 94, 210, 297) == pytest.approx(0.94)
    assert breitenanteil("1:2", 82, 210, 297) == pytest.approx(0.82)    # schmaler als das Buch: Breite begrenzt


# --- Modell, Prüfer, Texte, Rezepte
def test_format_auto_wird_geprueft_und_normalisiert():
    e = Einstellungen()
    assert e.bild.format == "3:2"                              # Standard bleibt, alte Projekte sehen gleich aus
    e.setzen("bild.format", " Auto ")
    assert e.bild.format == "auto"
    assert e.als_render_optionen()["format"] == "auto"


def test_buchgroesse_hoechstens_100():
    e = Einstellungen()
    e.setzen("bild.buchgroesse_pct", 120)
    assert e.bild.buchgroesse_pct == 100          # 100 %: das Buch berührt den Rand


def test_texte_nennen_auto_und_rueckfall():
    assert texte.WERTNAMEN_FELD["bild.format"]["auto"] == "Auto"
    tip = texte.TEXTE["bild.format"].tooltip
    assert "Auto" in tip and "Haptisch" in tip and "Stehend" in tip and "3:2" in tip


def test_rezepte_repro_und_freisteller_nutzen_auto():
    r = {x.name: x for x in eingebaute()}
    for name in ("Studio Repro weiß", "Studio Repro schwarz", "Freisteller InDesign"):
        assert r[name].werte["bild.format"] == "auto"
    assert "bild.format" not in r["Haptisch dunkel"].werte


# --- Job für Blender (Fake-Blender: nur job.json lesen)
def _job(tmp_path, **o):
    from tests.test_export import _job_von_render
    return _job_von_render(tmp_path, **o)


def test_job_auto_repro_nimmt_buchverhaeltnis(tmp_path, testbuch_pdf):
    from tests.conftest import buch
    b = buch()
    job = _job(tmp_path, format="auto", overhang_mm=3.0)
    v = auto_verhaeltnis(b.page_w_mm, b.page_h_mm, 3.0, 0.82)        # Repro-Standard: 82 %
    assert (job["res_x"], job["res_y"]) == aufloesung("auto", 1500, v) and job["auto_rahmen"] is True
    assert job["res_x"] / job["res_y"] == pytest.approx(v, rel=2e-3)
    job = _job(tmp_path, format="auto", overhang_mm=3.0, margin=100 / 94)
    assert job["res_x"] / job["res_y"] == pytest.approx(auto_verhaeltnis(b.page_w_mm, b.page_h_mm, 3.0, 0.94), rel=2e-3)


@pytest.mark.parametrize("o", [dict(look="haptisch"), dict(cover="stand"), dict(cover="flip")])
def test_job_auto_faellt_auf_3_zu_2_zurueck(tmp_path, testbuch_pdf, o):
    job = _job(tmp_path, format="auto", frame_fix=False, **o)
    assert (job["res_x"], job["res_y"]) == (1500, 1000) and job["auto_rahmen"] is False


def test_job_festes_format_ohne_auto_rahmen(tmp_path, testbuch_pdf):
    job = _job(tmp_path, format="297x210")
    assert job["auto_rahmen"] is False and job["res_y"] == round(1500 / (297 / 210) / 2) * 2


def test_ganzes_buch_auto_rahmt_den_aufgeschlagenen_bogen(tmp_path, testbuch_pdf):
    """Zugeklappter Frame im Ganzen Buch (frame_fix): gleiches Verhältnis wie der offene Bogen, nicht das des Umschlags."""
    offen = _job(tmp_path, format="auto")
    zu = _job(tmp_path, format="auto", cover="closed", closed_side="right", frame_fix=True)
    assert (zu["res_x"], zu["res_y"]) == (offen["res_x"], offen["res_y"]) and zu["auto_rahmen"] is True
