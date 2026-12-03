"""Klappenbroschur, Host-Seite: Job-Schlüssel, CLI, Anordnung (Fake-Blender, ohne Szene)."""
import json
import sys

import pytest

from bindify import cli
import anordnung
from buchgeometrie import klappen_breite
from tests.conftest import buch
from tests.test_anordnung import _anordnung, _job_von
from tests.test_export import _job_von_render

SCHLUESSEL = ("klappen", "klappen_breite_mm", "klappen_quelle")


def test_standard_aendert_job_nicht(tmp_path, testbuch_pdf):
    job = _job_von_render(tmp_path)
    assert not any(k in job for k in SCHLUESSEL)
    assert _job_von_render(tmp_path, klappen="aus").keys() == job.keys()


def test_job_enthaelt_klappen_schluessel(tmp_path, testbuch_pdf):
    w = buch().page_w_mm
    job = _job_von_render(tmp_path, klappen="vorne")
    assert (job["klappen"], job["klappen_quelle"]) == ("vorne", "lagenblatt")          # Graupappe: starr
    assert job["klappen_breite_mm"] == pytest.approx(klappen_breite(w))
    job = _job_von_render(tmp_path, klappen="beide", klappen_breite_mm=30, cover_material="weißer Karton",
                          cover_staerke=0.4)
    assert (job["klappen"], job["klappen_breite_mm"], job["klappen_quelle"]) == ("beide", 30, "umschlag")


def test_starres_cover_aendert_dicke_und_seitenzahl_nicht(tmp_path, testbuch_pdf):
    a, b = _job_von_render(tmp_path), _job_von_render(tmp_path, klappen="hinten")
    for k in ("thickness_mm", "pages_total"):
        assert a[k] == b[k]


@pytest.mark.parametrize("breite", [0, -5, 1000])
def test_ungueltige_breite_meldung(tmp_path, testbuch_pdf, breite):
    with pytest.raises(RuntimeError, match="Klappenbreite"):
        cli.render(buch(), 0, str(tmp_path / "x.png"), quality="Vorschau", blender="/nix",
                            klappen="vorne", klappen_breite_mm=breite)


def test_ungueltige_klappenart_und_ohne_umschlag(tmp_path, testbuch_pdf):
    with pytest.raises(RuntimeError, match="Klappen"):
        cli.render(buch(), 0, str(tmp_path / "x.png"), quality="Vorschau", blender="/nix", klappen="links")
    with pytest.raises(RuntimeError, match="Umschlag"):
        cli.render(buch(), 0, str(tmp_path / "x.png"), quality="Vorschau", blender="/nix",
                            klappen="vorne", cover_material="ohne Umschlag")


def _cli(monkeypatch, tmp_path, testbuch_pdf, *args):
    seen = {}
    monkeypatch.setattr(cli, "render", lambda book, idx, out, **kw: seen.update(kw) or out)
    monkeypatch.setattr(sys, "argv", ["bindify", testbuch_pdf, "-o", str(tmp_path / "x.png"), *args])
    cli.main()
    return seen


def test_cli_klappen(monkeypatch, tmp_path, testbuch_pdf):
    kw = _cli(monkeypatch, tmp_path, testbuch_pdf, "--klappen", "beide", "--klappen-breite", "35")
    assert (kw["klappen"], kw["klappen_breite_mm"]) == ("beide", 35.0)
    kw = _cli(monkeypatch, tmp_path, testbuch_pdf)
    assert "klappen" not in kw and "klappen_breite_mm" not in kw


@pytest.mark.parametrize("args", [("--klappen", "links"), ("--klappen", "vorne", "--klappen-breite", "0"),
                                  ("--klappen", "vorne", "--klappen-breite", "999"), ("--klappen-breite", "20")])
def test_cli_ungueltig(monkeypatch, tmp_path, testbuch_pdf, capsys, args):
    with pytest.raises(SystemExit) as e:
        _cli(monkeypatch, tmp_path, testbuch_pdf, *args)
    assert e.value.code == 2
    assert "klappen" in capsys.readouterr().err.lower()


def test_anordnung_job_klappen(tmp_path, testbuch_pdf):
    a = _anordnung(testbuch_pdf)
    plain = _job_von(tmp_path, a)
    assert not any(k in b for b in plain["buecher"] for k in SCHLUESSEL)
    a["buecher"][1]["einstellungen"].update(klappen="hinten", klappen_breite_mm=25)
    job = _job_von(tmp_path, a)
    assert not any(k in job["buecher"][0] for k in SCHLUESSEL)
    b = job["buecher"][1]
    assert (b["klappen"], b["klappen_breite_mm"], b["klappen_quelle"]) == ("hinten", 25, "lagenblatt")
    assert b["thickness_mm"] == plain["buecher"][1]["thickness_mm"]


def test_anordnung_klappen_rundreise(tmp_path, testbuch_pdf):
    a = _anordnung(testbuch_pdf)
    a["buecher"][0]["einstellungen"].update(klappen="beide", klappen_breite_mm=28.5)
    datei = str(tmp_path / "k.bindify.json")
    anordnung.speichern(a, datei)
    assert anordnung.laden(datei)["buecher"][0]["einstellungen"] == {"klappen": "beide", "klappen_breite_mm": 28.5}
