"""Schritt 1 der Review (CRIT-01..03, HIGH-14..16, MED-04/17/27/28): CLI, render()-Job, Anordnung. Fake-Blender, kein echtes Rendering."""
import json
import os
import sys

import pytest

import anordnung
from bindify import cli
from bindify.anordnung_modell import GLOBAL_STANDARD, Modell
from tests.conftest import buch, fake_blender
from tests.test_anordnung import _anordnung, _buch, _job_von


# ------------------------------------------------------------------ CRIT-02: CLI --titel ohne --bogen
def _cli(monkeypatch, tmp_path, testbuch_pdf, *args):
    seen = {}

    def fake(book, idx, out, **kw):
        seen.update(kw, idx=idx)
        return out
    monkeypatch.setattr(cli, "render", fake)
    monkeypatch.setattr(sys, "argv", ["bindify", testbuch_pdf, "-o", str(tmp_path / "x.png"), *args])
    cli.main()
    return seen


@pytest.mark.parametrize("titel, cover", [("stehend", "stand"), ("hardcover", "hardcover"), ("zu", "closed"),
                                          ("mitte", "flip")])
def test_cli_titel_ohne_bogen_rendert_bogen_eins(monkeypatch, tmp_path, testbuch_pdf, titel, cover):
    kw = _cli(monkeypatch, tmp_path, testbuch_pdf, "--titel", titel)
    assert kw["idx"] == 0 and kw["cover"] == cover


def test_cli_ohne_titel_bleibt_bogen_zwei_und_titel_mit_bogen_eins_geht(monkeypatch, tmp_path, testbuch_pdf):
    assert _cli(monkeypatch, tmp_path, testbuch_pdf)["idx"] == 1
    assert _cli(monkeypatch, tmp_path, testbuch_pdf, "--titel", "innen", "--bogen", "4")["idx"] == 3
    assert _cli(monkeypatch, tmp_path, testbuch_pdf, "--titel", "zu", "--bogen", "1")["idx"] == 0


def test_cli_titel_mit_anderem_bogen_ist_fehler(monkeypatch, tmp_path, testbuch_pdf, capsys):
    with pytest.raises(SystemExit) as e:
        _cli(monkeypatch, tmp_path, testbuch_pdf, "--titel", "zu", "--bogen", "3")
    assert e.value.code == 2
    assert "--titel gilt nur für Bogen 1" in capsys.readouterr().err


# ------------------------------------------------------------------ MED-28: CLI-Prüfungen, Farben
@pytest.mark.parametrize("args, teil", [(("--buchgroesse", "0"), "buchgroesse"), (("--buchgroesse", "-5"), "buchgroesse"),
                                        (("--klappen", "aus", "--klappen-breite", "20"), "klappen-breite"),
                                        (("--klappen", "aus", "--klappen-seite", "2"), "klappen-seite"),
                                        (("--faden-farbe", "#c0392"), "faden-farbe"),
                                        (("--einleger-farbe", "#c0392b00"), "einleger-farbe"),
                                        (("--cover-farbe", "rot"), "cover-farbe")])
def test_cli_ungueltige_angaben_sind_sauberer_fehler(monkeypatch, tmp_path, testbuch_pdf, capsys, args, teil):
    with pytest.raises(SystemExit) as e:
        _cli(monkeypatch, tmp_path, testbuch_pdf, *args)
    assert e.value.code == 2
    assert teil in capsys.readouterr().err


@pytest.mark.parametrize("args, teil", [(("--dicke", "-5"), "--dicke"), (("--neigung", "500"), "--neigung"),
                                        (("--reihen", "0"), "--reihen"), (("--aufhellung", "nan"), "--aufhellung"),
                                        (("--lichthoehe", "inf"), "--lichthoehe"), (("--pixel", "50"), "--pixel"),
                                        (("--jpeg-qualitaet", "5"), "--jpeg-qualitaet"), (("--buchgroesse", "10"), "--buchgroesse"),
                                        (("--cover-staerke", "9"), "--cover-staerke"), (("--blende", "-1"), "--blende")])
def test_cli_zahlen_im_bereich_des_einstellungsmodells(monkeypatch, tmp_path, testbuch_pdf, capsys, args, teil):
    with pytest.raises(SystemExit) as e:
        _cli(monkeypatch, tmp_path, testbuch_pdf, *args)
    assert e.value.code == 2
    assert teil in capsys.readouterr().err


def test_cli_grenzwerte_und_blende_0_erlaubt(monkeypatch, tmp_path, testbuch_pdf):
    kw = _cli(monkeypatch, tmp_path, testbuch_pdf, "--blende", "0", "--neigung", "90", "--dicke", "2", "--seed", "123456")
    assert (kw["fstop"], kw["cam_tilt"], kw["thickness_mm"], kw["seed"]) == (0.0, 90.0, 2.0, 123456)


def test_cli_gibt_das_pdf_frei(monkeypatch, tmp_path, testbuch_pdf):
    buecher = []
    monkeypatch.setattr(cli, "render", lambda book, idx, out, **kw: buecher.append(book) or out)
    monkeypatch.setattr(sys, "argv", ["bindify", testbuch_pdf, "-o", str(tmp_path / "x.png")])
    cli.main()
    assert buecher and buecher[0].doc.is_closed


def test_cli_ganzes_buch_mit_bilddatei_ist_fehler_ohne_o_gilt_pdf(monkeypatch, tmp_path, testbuch_pdf, capsys):
    with pytest.raises(SystemExit) as e:
        monkeypatch.setattr(sys, "argv", ["bindify", testbuch_pdf, "--ganzes-buch", "-o", str(tmp_path / "out.jpg")])
        cli.main()
    assert e.value.code == 2 and "--ganzes-buch" in capsys.readouterr().err
    seen = {}
    monkeypatch.setattr(cli, "render_buch", lambda book, ziel, **kw: seen.update(ziel=ziel, **kw) or ziel)
    monkeypatch.setattr(sys, "argv", ["bindify", testbuch_pdf, "--ganzes-buch"])
    cli.main()
    assert seen["ziel"] == "buch_ganz.pdf" and seen["als_pdf"] is True


def test_cli_kaputtes_pdf_ist_sauberer_fehler(monkeypatch, tmp_path, capsys):
    kaputt = tmp_path / "kaputt.pdf"
    kaputt.write_bytes(b"kein pdf")
    monkeypatch.setattr(sys, "argv", ["bindify", str(kaputt), "-o", str(tmp_path / "x.png")])
    with pytest.raises(SystemExit) as e:
        cli.main()
    assert e.value.code == 2 and "kann nicht geöffnet werden" in capsys.readouterr().err


@pytest.mark.parametrize("farbe", ["#c0392b", "c0392b", "#FFFFFF"])
def test_hex_streng_gueltig(farbe):
    assert len(cli._hex_to_linear(farbe)) == 3


@pytest.mark.parametrize("farbe", ["#c0392", "#c0392b0", "#c0392b00", "#gggggg", "", None, "#12 456"])
def test_hex_streng_ungueltig_mit_neutraler_meldung(farbe):
    with pytest.raises(RuntimeError, match="kein Hex-Wert") as e:
        cli._hex_to_linear(farbe)
    assert "Einlegeblatt" not in str(e.value)


# ------------------------------------------------------------------ CRIT-01: insert behält klappe_png
def _job_render(tmp_path, **opt):
    ziel = tmp_path / "job_kopie.json"
    fake = fake_blender(tmp_path, "fake_blender",
                        f'import shutil, sys\nshutil.copy(sys.argv[-1], r"{ziel}")\nsys.exit(1)\n')
    with pytest.raises(RuntimeError):
        cli.render(buch(), 1, str(tmp_path / "x.png"), quality="Vorschau", blender=fake, **opt)
    return json.loads(ziel.read_text())


def test_einleger_und_klappe_zusammen_im_job(tmp_path, testbuch_pdf):
    job = _job_render(tmp_path, insert=True, klappen="vorne", klappen_seite=2)
    assert job["insert"] is True and job["insert_w_mm"] > 0
    assert os.path.basename(job["klappe_png"]) == "klappe.png"
    assert job["klappen"] == "vorne"


# ------------------------------------------------------------------ HIGH-14: Anordnung mit klappen_seite
def test_anordnung_offenes_buch_traegt_klappenseite(tmp_path, testbuch_pdf):
    a = _anordnung(testbuch_pdf)
    a["buecher"][0]["einstellungen"].update(klappen="vorne", klappen_seite=2)
    job = _job_von(tmp_path, a)
    assert job["buecher"][0]["klappe_png"].endswith("b01_klappe.png")
    assert "klappe_png" not in job["buecher"][1]                          # zugeklappt: keine Klappenseite


def test_anordnung_klappenseite_ausserhalb_ist_klare_meldung(tmp_path, testbuch_pdf):
    a = _anordnung(testbuch_pdf)
    a["buecher"][0]["einstellungen"].update(klappen="vorne", klappen_seite=999)
    with pytest.raises(RuntimeError, match=r"Buch 1: Klappenseite 999 ungültig"):
        anordnung.render_anordnung(a, str(tmp_path / "x.png"), qualitaet="Vorschau", blender="/nix")


# ------------------------------------------------------------------ HIGH-15 / CRIT-03: Szene aus global
def test_anordnung_szene_aus_global_und_deutsche_schluessel(tmp_path, testbuch_pdf):
    a = _anordnung(testbuch_pdf)
    a["global"].update(kamera={"neigung": 61.0, "drehung": -12.0, "blende": 5.6},
                       licht={"seite": "rechts", "hoehe": 44.0, "azimut": -20.0, "aufhellung": 0.5},
                       exposure=0.7, margin=1.6, jpeg_quality=77)
    job = _job_von(tmp_path, a)
    assert (job["cam_tilt"], job["cam_turn"], job["fstop"]) == (61.0, -12.0, 5.6)
    assert (job["light_side"], job["light_height"], job["light_az"], job["fill"]) == ("right", 44.0, -20.0, 0.5)
    assert (job["exposure"], job["margin"], job["seed"]) == (0.7, 1.6, 11)


def test_anordnung_englische_schluessel_bleiben_gueltig(tmp_path, testbuch_pdf):
    a = _anordnung(testbuch_pdf)
    a["global"].update(kamera={"cam_tilt": 33.0, "fstop": None}, licht={"light_side": "right", "fill": 0.9})
    o = anordnung._optionen(a, a["buecher"][0])
    assert (o["cam_tilt"], o["fstop"], o["light_side"], o["fill"]) == (33.0, None, "right", 0.9)


def test_none_ueberschreibt_keine_standards_und_buch_null_kapert_nichts():
    a = _anordnung("x.pdf")
    a["global"].update(kamera={"neigung": None}, licht={"hoehe": None}, exposure=None)
    a["buecher"][0]["einstellungen"] = {"bow_mm": None, "klappen_breite_mm": None, "look": "haptisch",
                                        "cam_tilt": 80.0, "unbekannt": 1}
    o = anordnung._optionen(a, a["buecher"][0])
    assert (o["cam_tilt"], o["light_height"], o["exposure"], o["bow_mm"]) == (55.0, 30.0, 0.0, 4.0)
    assert o["look"] == "repro" and "unbekannt" not in o                  # Szene und Unbekanntes sind nicht je Buch
    assert anordnung._optionen(a, a["buecher"][1])["cam_tilt"] == 55.0


def test_szene_kommt_nicht_vom_ersten_buch(tmp_path, testbuch_pdf):
    a = _anordnung(testbuch_pdf)
    a["buecher"][0]["einstellungen"].update(look="haptisch", cam_tilt=80.0, exposure=2.0)
    job = _job_von(tmp_path, a)
    assert job["look"] == "repro" and job["cam_tilt"] == 55.0 and job["exposure"] == 0.0


# ------------------------------------------------------------------ MED-04: Denoising-GPU nur in der Vorschau
def test_anordnung_denoise_gpu_nur_in_der_vorschau(tmp_path, testbuch_pdf):
    a = _anordnung(testbuch_pdf)
    assert _job_von(tmp_path, a)["denoise_gpu"] is True                   # _job_von rendert "Vorschau"
    ziel = tmp_path / "hoch.json"
    fake = fake_blender(tmp_path, "fb_hoch", f'import shutil, sys\nshutil.copy(sys.argv[-1], r"{ziel}")\nsys.exit(1)\n')
    with pytest.raises(RuntimeError):
        anordnung.render_anordnung(a, str(tmp_path / "x.png"), qualitaet="Hoch", pixel=700, blender=fake)
    assert json.loads(ziel.read_text())["denoise_gpu"] is False


# ------------------------------------------------------------------ HIGH-16: pruefen()
def test_pruefen_leere_buecher_ist_klare_meldung(testbuch_pdf):
    a = _anordnung(testbuch_pdf, )
    a["buecher"] = []
    assert anordnung.pruefen(a) == ["Die Anordnung enthält keine Broschüre."]
    assert anordnung.pruefen(a, books=[]) == ["Die Anordnung enthält keine Broschüre."]
    assert anordnung.pruefen({}, books=[]) == ["Die Anordnung enthält keine Broschüre."]


@pytest.mark.parametrize("aenderung, teil", [({"spalten": 0}, "Spalten"), ({"reihen": -1}, "Reihen"),
                                             ({"spalten": 1.5}, "Spalten"), ({"spalten": None}, "Spalten")])
def test_pruefen_raster_ungueltig(testbuch_pdf, aenderung, teil):
    f = anordnung.pruefen({**_anordnung(testbuch_pdf), **aenderung}, books=[buch()] * 3)
    assert any(x.startswith(teil) for x in f)


def test_pruefen_spalten_fehlen_ohne_absturz(testbuch_pdf):
    a = _anordnung(testbuch_pdf)
    del a["spalten"]
    assert any(x.startswith("Spalten") for x in anordnung.pruefen(a, books=[buch()] * 3))


def test_pruefen_platzierung_bogen_zelle(testbuch_pdf):
    a = _anordnung(testbuch_pdf)
    a["buecher"][0]["platzierung"] = "schwebend"
    a["buecher"][1]["bogen"] = 0
    a["buecher"][2]["zelle"] = [0]
    f = "\n".join(anordnung.pruefen(a, books=[buch()] * 3))
    assert "Buch 1: Platzierung „schwebend“" in f and "Buch 2: Bogen 0" in f and "Buch 3: Zelle [0]" in f


def test_pruefen_mit_buechern_bogen_bereich_und_klappen(testbuch_pdf):
    a = _anordnung(testbuch_pdf)
    a["buecher"][0]["bogen"] = 999
    a["buecher"][1]["einstellungen"].update(klappen="vorne", klappen_seite=999)
    f = anordnung.pruefen(a, books=[buch()] * 3)
    assert any(x.startswith("Buch 1: Bogen 999 gibt es nicht") for x in f)
    assert any(x.startswith("Buch 2: Klappenseite 999") for x in f)


def test_pruefen_gueltige_anordnung_ist_leer(testbuch_pdf):
    assert anordnung.pruefen(_anordnung(testbuch_pdf), books=[buch()] * 3) == []


def test_zellgroesse_ohne_formate_ist_klare_meldung():
    from buchgeometrie import zellgroesse
    with pytest.raises(ValueError, match="keine Bücher"):
        zellgroesse([], 40)


# ------------------------------------------------------------------ MED-17: speichern / laden
def test_speichern_ohne_pdf_stuerzt_nicht_ab(tmp_path):
    a = _anordnung(None)
    del a["buecher"][1]["pdf"]
    a["buecher"][2]["pdf"] = ""
    datei = tmp_path / "x.bindify.json"
    anordnung.speichern(a, str(datei))
    roh = json.loads(datei.read_text(encoding="utf-8"))
    assert roh["buecher"][0]["pdf"] is None and "pdf" not in roh["buecher"][1]
    assert anordnung.laden(str(datei))["buecher"][2]["pdf"] == ""


def test_speichern_ist_atomar_alte_datei_bleibt_und_kein_rest(tmp_path):
    datei = tmp_path / "x.bindify.json"
    anordnung.speichern(_anordnung(str(tmp_path / "a.pdf")), str(datei))
    alt = datei.read_text(encoding="utf-8")
    kaputt = _anordnung(str(tmp_path / "a.pdf"))
    kaputt["global"]["unspeicherbar"] = object()
    with pytest.raises(TypeError):
        anordnung.speichern(kaputt, str(datei))
    assert datei.read_text(encoding="utf-8") == alt
    assert [p.name for p in tmp_path.iterdir()] == ["x.bindify.json"]


@pytest.mark.skipif(os.name == "nt", reason="Rechtebits gibt es unter Windows nicht")
def test_speichern_behaelt_rechte_der_alten_datei_sonst_0644(tmp_path):
    datei = tmp_path / "x.bindify.json"
    anordnung.speichern(_anordnung("a.pdf"), str(datei))
    assert datei.stat().st_mode & 0o777 == 0o644
    datei.chmod(0o600)
    anordnung.speichern(_anordnung("a.pdf"), str(datei))
    assert datei.stat().st_mode & 0o777 == 0o600


def test_laden_laesst_windows_pfade_unberuehrt(tmp_path):
    a = _anordnung("C:\\Bücher\\a.pdf")
    a["buecher"][1]["pdf"] = "D:/Bücher/b.pdf"
    a["buecher"][2]["pdf"] = "\\\\server\\share\\c.pdf"
    datei = tmp_path / "x.bindify.json"
    datei.write_text(json.dumps({**a, "version": 1}), encoding="utf-8")
    assert [b["pdf"] for b in anordnung.laden(str(datei))["buecher"]] == ["C:\\Bücher\\a.pdf", "D:/Bücher/b.pdf",
                                                                           "\\\\server\\share\\c.pdf"]


@pytest.mark.skipif(os.name == "nt", reason="auf Windows ist C:\\ ein echter absoluter Pfad")
def test_speichern_macht_windows_pfade_nicht_relativ(tmp_path):
    datei = tmp_path / "x.bindify.json"
    anordnung.speichern(_anordnung("C:\\Bücher\\a.pdf"), str(datei))
    assert json.loads(datei.read_text(encoding="utf-8"))["buecher"][0]["pdf"] == "C:\\Bücher\\a.pdf"


@pytest.mark.parametrize("inhalt", ["[]", "3", "\"x\"", json.dumps({"version": 1, "buecher": [3]})])
def test_laden_ungueltige_struktur_ist_valueerror(tmp_path, inhalt):
    datei = tmp_path / "x.bindify.json"
    datei.write_text(inhalt, encoding="utf-8")
    with pytest.raises(ValueError):
        anordnung.laden(str(datei))


# ------------------------------------------------------------------ MED-27: Modell
def _modell(n=1):
    m = Modell(spalten=3, reihen=3)
    for i in range(n):
        m.buecher.append(dict(pdf=f"{i}.pdf", platzierung="raster", zelle=(i, 0), position_mm=(0.0, 0.0), drehung_grad=0.0,
                              zustand="zu", bogen=1, einstellungen={}, fehlt=False, seite_w_mm=100.0, seite_h_mm=150.0,
                              dicke_mm=8.0, ueberstand_mm=2.0))
    m.neu_berechnen()
    return m


def test_modell_global_standard_hat_alle_szene_schluessel():
    g = GLOBAL_STANDARD
    assert {"seed", "exposure", "margin", "jpeg_quality"} <= set(g)
    assert "blende" in g["kamera"] and "aufhellung" in g["licht"]


def test_importieren_mischt_global_tief():
    d = _modell().exportieren()
    d["global"] = {"look": "haptisch", "kamera": {"neigung": 70.0}}      # alte Datei: nur ein Teil von kamera
    k = Modell.importieren(d, masse_fn=lambda *a: pytest.fail("Maße stehen in der Datei")).global_["kamera"]
    assert k == {**GLOBAL_STANDARD["kamera"], "neigung": 70.0}
    assert GLOBAL_STANDARD["kamera"]["neigung"] == 55.0                  # Vorlage bleibt unverändert


def test_importieren_ohne_global_und_mit_null():
    d = _modell().exportieren()
    d["global"] = None
    assert Modell.importieren(d).global_ == GLOBAL_STANDARD


@pytest.mark.parametrize("werte", [{"spalten": 0}, {"reihen": -2}, {"spalten": 2.5}, {"abstand_mm": -1},
                                   {"mindestabstand_mm": "viel"}, {"zentrieren_sich": True}, {"buecher": []},
                                   {"global_": {}}])
def test_aendern_lehnt_ungueltiges_ab_und_laesst_alles(werte):
    m = _modell()
    vorher = (m.spalten, m.reihen, m.abstand_mm, m.mindestabstand_mm, list(m.buecher))
    assert isinstance(m.aendern(**werte), str)
    assert (m.spalten, m.reihen, m.abstand_mm, m.mindestabstand_mm, list(m.buecher)) == vorher


def test_aendern_gueltig_geht_weiter():
    m = _modell()
    assert m.aendern(spalten=4, abstand_mm=50.0, zentrieren=True) is None
    assert (m.spalten, m.abstand_mm, m.zentrieren) == (4, 50.0, True)


def test_kopieren_braucht_zelle_oder_position():
    m = _modell()
    with pytest.raises(ValueError, match="Zelle oder eine Position"):
        m.kopieren(0)
    assert len(m.buecher) == 1
    assert m.kopieren(0, zelle=(2, 2)) is True


def test_ueberstand_ein_helfer_fuer_editor_und_render():
    from bindify.anordnung_modell import masse_aus_pdf
    from buchgeometrie import ueberstand_mm
    assert ueberstand_mm(None, "dickes Papier") == 0.9 and ueberstand_mm(1.5, "Graupappe") == 1.5
    assert ueberstand_mm(None, None) == ueberstand_mm(0.0, "Graupappe")
    assert masse_aus_pdf(buch().path, {"cover_material": "dickes Papier", "overhang_mm": 1.0})["ueberstand_mm"] == 1.9
