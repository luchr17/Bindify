"""Projektdatei *.bindify (bindify/projekt.py): Rundreise, relative Pfade, Migration, sicheres Schreiben."""
import json
import os

import pytest

import anordnung
from bindify import projekt
from bindify.einstellungen import Einstellungen
from bindify.projekt import Projekt


def _anordnung(pdf1, pdf2):
    return {"version": 1, "spalten": 2, "reihen": 1, "abstand_mm": 40, "mindestabstand_mm": 15,
            "zugeklappte_zentrieren": False,
            "global": {"look": "haptisch", "hintergrund": "weiss", "format": "3:2", "seed": 7},
            "buecher": [
                {"pdf": pdf1, "platzierung": "raster", "zelle": [0, 0], "zustand": "offen", "bogen": 2},
                {"pdf": pdf2, "platzierung": "frei", "position_mm": [10.0, 20.0], "drehung_grad": 15.0,
                 "zustand": "zu", "einstellungen": {"cover_material": "Leinen"}}]}


def _projekt(ordner):
    e = Einstellungen()
    e.setzen("bild.look", "haptisch")
    e.setzen("licht.hoehe", 44)
    e.setzen("cover.klappen", "vorne")
    e.abweichung_setzen(3, "seiten.woelbung_mm", 9.0)
    return Projekt(pdf=str(ordner / "Büchlein.pdf"), einstellungen=e, markierungen=[5, 2, 2],
                   anordnung=_anordnung(str(ordner / "a.pdf"), str(ordner / "sub" / "b.pdf")))


def test_rundreise_mit_umlauten_und_leerzeichen(tmp_path):
    ordner = tmp_path / "Mein Bücher Ordner"
    ordner.mkdir()
    p = _projekt(ordner)
    datei = ordner / "Projekt Ä.bindify"
    projekt.speichern(p, str(datei))
    q = projekt.laden(str(datei))
    assert q.pdf == p.pdf
    assert q.einstellungen == p.einstellungen
    assert q.markierungen == [2, 5]
    assert q.anordnung == p.anordnung
    assert "Büchlein" in datei.read_text(encoding="utf-8")                    # UTF-8, nicht \u-escaped


def test_pfade_stehen_relativ_in_der_datei(tmp_path):
    p = _projekt(tmp_path)
    datei = tmp_path / "p.bindify"
    projekt.speichern(p, str(datei))
    roh = json.loads(datei.read_text(encoding="utf-8"))
    assert roh["version"] == 1
    assert roh["pdf"] == "Büchlein.pdf"
    assert [b["pdf"] for b in roh["anordnung"]["buecher"]] == ["a.pdf", "sub/b.pdf"]


def test_projekt_mit_pdfs_verschoben_findet_pdfs_wieder(tmp_path):
    alt, neu = tmp_path / "alt", tmp_path / "neu"
    alt.mkdir()
    p = _projekt(alt)
    projekt.speichern(p, str(alt / "p.bindify"))
    os.rename(alt, neu)
    q = projekt.laden(str(neu / "p.bindify"))
    assert q.pdf == str(neu / "Büchlein.pdf")
    assert q.anordnung["buecher"][1]["pdf"] == str(neu / "sub" / "b.pdf")


def test_pdf_ausserhalb_des_projektordners(tmp_path):
    (tmp_path / "pdfs").mkdir()
    (tmp_path / "proj").mkdir()
    p = Projekt(pdf=str(tmp_path / "pdfs" / "x.pdf"))
    projekt.speichern(p, str(tmp_path / "proj" / "p.bindify"))
    assert json.loads((tmp_path / "proj" / "p.bindify").read_text(encoding="utf-8"))["pdf"] == "../pdfs/x.pdf"
    assert projekt.laden(str(tmp_path / "proj" / "p.bindify")).pdf == str(tmp_path / "pdfs" / "x.pdf")


def test_fehlendes_pdf_ist_kein_ladefehler(tmp_path):
    p = Projekt(pdf=str(tmp_path / "weg.pdf"))
    projekt.speichern(p, str(tmp_path / "p.bindify"))
    assert projekt.laden(str(tmp_path / "p.bindify")).pdf == str(tmp_path / "weg.pdf")


def test_leeres_projekt_rundreise(tmp_path):
    projekt.speichern(Projekt(), str(tmp_path / "p.bindify"))
    q = projekt.laden(str(tmp_path / "p.bindify"))
    assert q.pdf is None and q.anordnung is None and q.markierungen == [] and q.einstellungen == Einstellungen()


def test_unbekannte_version_und_kaputte_datei(tmp_path):
    (tmp_path / "neu.bindify").write_text(json.dumps({"version": 99}), encoding="utf-8")
    with pytest.raises(ValueError, match="Version 99"):
        projekt.laden(str(tmp_path / "neu.bindify"))
    (tmp_path / "kaputt.bindify").write_text("{nicht json", encoding="utf-8")
    with pytest.raises(ValueError, match="kaputt.bindify"):
        projekt.laden(str(tmp_path / "kaputt.bindify"))
    (tmp_path / "liste.bindify").write_text("[1, 2]", encoding="utf-8")
    with pytest.raises(ValueError):
        projekt.laden(str(tmp_path / "liste.bindify"))
    with pytest.raises(FileNotFoundError):
        projekt.laden(str(tmp_path / "gibtsnicht.bindify"))


def test_unbekannte_felder_und_werte_werden_uebersprungen(tmp_path):
    roh = {"version": 1, "pdf": None, "zukunft": [1],
           "einstellungen": {"version": 1, "werte": {"licht.hoehe": 44, "neues.feld": 1}, "abweichungen": {}}}
    (tmp_path / "p.bindify").write_text(json.dumps(roh), encoding="utf-8")
    assert projekt.laden(str(tmp_path / "p.bindify")).einstellungen.licht.hoehe == 44


def test_alte_anordnungsdatei_wird_migriert(tmp_path):
    alt = tmp_path / "Raster.bindify.json"
    anordnung.speichern(_anordnung(str(tmp_path / "a.pdf"), str(tmp_path / "b.pdf")), str(alt))
    p = projekt.laden(str(alt))
    assert p.anordnung == anordnung.laden(str(alt))
    assert p.pdf is None and p.markierungen == []
    assert p.einstellungen == Einstellungen()
    assert p.nur_anordnung, "alte Anordnung: die Oberfläche darf die Einstellungen nicht überschreiben"


def test_neues_projekt_ist_nicht_nur_anordnung(tmp_path):
    p = projekt.Projekt(anordnung=_anordnung(str(tmp_path / "a.pdf"), str(tmp_path / "b.pdf")))
    projekt.speichern(p, str(tmp_path / "n.bindify"))
    assert not projekt.laden(str(tmp_path / "n.bindify")).nur_anordnung


def test_migrierte_anordnung_wird_als_projekt_gespeichert(tmp_path):
    alt = tmp_path / "Raster.bindify.json"
    anordnung.speichern(_anordnung(str(tmp_path / "a.pdf"), str(tmp_path / "b.pdf")), str(alt))
    projekt.speichern(projekt.laden(str(alt)), str(tmp_path / "neu.bindify"))
    q = projekt.laden(str(tmp_path / "neu.bindify"))
    assert q.anordnung == anordnung.laden(str(alt))


def test_speichern_ist_atomar_und_laesst_keine_reste(tmp_path):
    datei = tmp_path / "p.bindify"
    projekt.speichern(Projekt(markierungen=[1]), str(datei))
    vorher = datei.read_text(encoding="utf-8")
    kaputt = Projekt(anordnung={"buecher": [], "unspeicherbar": object()})
    with pytest.raises(TypeError):
        projekt.speichern(kaputt, str(datei))
    assert datei.read_text(encoding="utf-8") == vorher                           # alte Datei unversehrt
    assert sorted(os.listdir(tmp_path)) == ["p.bindify"]                         # kein *.tmp-Rest


def test_speichern_legt_ordner_nicht_an_aber_meldet_klar(tmp_path):
    with pytest.raises(OSError):
        projekt.speichern(Projekt(), str(tmp_path / "gibtsnicht" / "p.bindify"))
    assert os.listdir(tmp_path) == []


def test_speichern_veraendert_das_projekt_nicht(tmp_path):
    p = _projekt(tmp_path)
    kopie = json.dumps(p.anordnung, sort_keys=True), list(p.markierungen), p.pdf
    projekt.speichern(p, str(tmp_path / "p.bindify"))
    assert (json.dumps(p.anordnung, sort_keys=True), list(p.markierungen), p.pdf) == kopie


@pytest.mark.skipif(os.name == "nt", reason="POSIX-Rechte")
def test_dateirechte_wie_normale_datei_und_bestehende_bleiben(tmp_path):
    datei = tmp_path / "p.bindify"
    projekt.speichern(Projekt(), str(datei))
    assert datei.stat().st_mode & 0o777 == 0o644
    datei.chmod(0o640)
    projekt.speichern(Projekt(markierungen=[1]), str(datei))
    assert datei.stat().st_mode & 0o777 == 0o640


def test_altes_projekt_mit_bild_abweichungen_laedt(tmp_path):
    roh = {"version": 1, "pdf": None, "markierungen": [],
           "einstellungen": {"version": 1, "werte": {"bild.hintergrund": "white"},
                             "abweichungen": {"2": {"bild.hintergrund": "black", "licht.hoehe": 44}}}}
    datei = tmp_path / "alt.bindify"
    datei.write_text(json.dumps(roh), encoding="utf-8")
    e = projekt.laden(str(datei)).einstellungen
    assert e.bild.hintergrund == "white" and e.abweichungen == {2: {"licht.hoehe": 44}}


def test_bildfolge_rundreise_relativ_und_verschoben(tmp_path):
    """Eine Bildfolge (Bildpfade mit TRENNER verbunden) wird Datei für Datei relativ gespeichert und wiedergefunden."""
    from bindify.buch import TRENNER, quelle_vorhanden
    alt, neu = tmp_path / "alt", tmp_path / "neu"
    (alt / "bilder").mkdir(parents=True)
    bilder = [alt / "bilder" / f"{n}.png" for n in (1, 2)]
    for b in bilder:
        b.write_bytes(b"")
    p = Projekt(pdf=TRENNER.join(map(str, bilder)))
    p.anordnung = {"buecher": [{"pdf": p.pdf}]}
    projekt.speichern(p, str(alt / "p.bindify"))
    roh = json.loads((alt / "p.bindify").read_text(encoding="utf-8"))
    assert roh["pdf"] == "bilder/1.png\nbilder/2.png"
    assert roh["anordnung"]["buecher"][0]["pdf"] == roh["pdf"]
    os.rename(alt, neu)
    q = projekt.laden(str(neu / "p.bindify"))
    assert q.pdf == TRENNER.join(str(neu / "bilder" / f"{n}.png") for n in (1, 2))
    assert quelle_vorhanden(q.pdf) and q.anordnung["buecher"][0]["pdf"] == q.pdf
