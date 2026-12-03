"""Rezepte (bindify/rezepte.py): Voreinstellungen als Kacheln. Kein Blender, keine GUI.

Eigene Rezepte landen in einer Datei; die Tests biegen den Pfad per monkeypatch auf tmp_path um, nie in den echten
Konfigordner.
"""
import pytest

from bindify import cli
from bindify import rezepte
from bindify.einstellungen import FELDER, FELDPFADE, Einstellungen
from bindify.verlauf import Verlauf

PFLICHT = {"Studio Repro weiß", "Studio Repro schwarz", "Haptisch dunkel", "Haptisch hell", "Stehend weiß",
           "Freisteller InDesign", "Portfolio Anordnung 2×3"}
ANSICHTEN = {"bögen", "stehend", "anordnung"}


@pytest.fixture
def eigene_datei(tmp_path, monkeypatch):
    pfad = tmp_path / "rezepte_eigene.json"
    monkeypatch.setattr(rezepte, "_eigene_datei", lambda: pfad)
    return pfad


def basis(ansicht="bögen", **mehr):
    """Was ein eigenes Preset ohne Änderungen speichert: die Pflichtfelder der Ansicht mit Standardwert."""
    return {**{p: FELDER[p].standard for p in rezepte.ANSICHT_PFLICHT[ansicht]}, **mehr}


def verstellt():
    """Ein Zustand, den kein Rezept als Standard hat: jeder Rezept-Schritt ändert etwas."""
    e = Einstellungen()
    e.setzen("bild.look", "haptisch")
    e.setzen("bild.hintergrund", "transparent")
    e.setzen("stehend.hintergrund", "black")
    e.setzen("export.dateiformat", "TIFF")
    return e


# ------------------------------------------------------------------ eingebaute Rezepte
def test_pflichtrezepte_sind_da():
    namen = {r.name for r in rezepte.alle()}
    assert PFLICHT <= namen


def test_reihenfolge_der_kacheln_ist_stabil():
    assert [r.name for r in rezepte.alle()] == [r.name for r in rezepte.alle()]
    assert [r.name for r in rezepte.eingebaute()][:2] == ["Studio Repro weiß", "Studio Repro schwarz"]


def test_jedes_rezept_hat_name_satz_und_ansicht():
    for r in rezepte.alle():
        assert r.name.strip()
        assert r.beschreibung.strip().endswith(".")
        assert "\n" not in r.beschreibung
        assert r.ansicht in ANSICHTEN


def test_nur_gueltige_feldpfade_und_werte_bleiben_wie_geschrieben():
    for r in rezepte.alle():
        for pfad, wert in r.werte.items():
            assert pfad in FELDPFADE, (r.name, pfad)
            e = Einstellungen()
            e.setzen(pfad, wert)
            assert e.get(pfad) == wert, (r.name, pfad)


def test_rezept_setzt_keinen_gesperrten_regler():
    """Feld gesetzt, aber durch die Sperrbedingung im Zustand des Rezepts nicht erreichbar: Fehler."""
    for r in rezepte.alle():
        e = Einstellungen()
        v = Verlauf(e)
        rezepte.anwenden(e, r, v)
        for pfad in r.werte:
            assert e.gesperrt(pfad) is None, (r.name, pfad, e.gesperrt(pfad))


def test_render_optionen_sind_gueltig():
    for r in rezepte.alle():
        e = Einstellungen()
        rezepte.anwenden(e, r, Verlauf(e))
        o = e.als_render_optionen(guete="Vorschau", seiten=200)
        assert set(o) <= set(cli.DEFAULTS), r.name
        if r.ansicht == "stehend":
            s = e.als_stehend_optionen(vorschau=True, seiten=200)
            assert set(s) <= set(cli.DEFAULTS), r.name


def test_freisteller_hat_nahtloses_weiss():
    r = next(x for x in rezepte.alle() if x.name == "Freisteller InDesign")
    assert r.werte["bild.hintergrund"] == "white_seamless"


def test_portfolio_hat_raster_zwei_mal_drei():
    r = next(x for x in rezepte.alle() if x.name == "Portfolio Anordnung 2×3")
    assert r.ansicht == "anordnung"
    assert r.anordnung == {"spalten": 2, "reihen": 3}


def test_stehend_weiss_ist_stehend():
    r = next(x for x in rezepte.alle() if x.name == "Stehend weiß")
    assert r.ansicht == "stehend"


# ------------------------------------------------------------------ anwenden und Rückgängig
@pytest.mark.parametrize("name", sorted(PFLICHT))
def test_anwenden_ist_genau_ein_rueckgaengig_schritt(name):
    r = next(x for x in rezepte.alle() if x.name == name)
    e = verstellt()
    start = e.als_dict()
    v = Verlauf(e)
    rezepte.anwenden(e, r, v)
    assert e.als_dict() != start, "Rezept muss hier etwas ändern, sonst prüft der Test nichts"
    assert v.kann_rueckgaengig
    v.rueckgaengig()
    assert e.als_dict() == start
    assert not v.kann_rueckgaengig


def test_anwenden_setzt_nur_die_felder_des_rezepts():
    r = next(x for x in rezepte.alle() if x.name == "Freisteller InDesign")
    e = verstellt()
    vorher = e.als_dict()["werte"]
    rezepte.anwenden(e, r, Verlauf(e))
    nachher = e.als_dict()["werte"]
    geaendert = {p for p in FELDPFADE if vorher[p] != nachher[p]}
    assert geaendert <= set(r.werte)


def test_feld_meta_kennt_jedes_rezeptfeld():
    for r in rezepte.alle():
        for pfad in r.werte:
            assert pfad in FELDER


# ------------------------------------------------------------------ eigene Rezepte
def test_eigene_rundreise(eigene_datei):
    e = Einstellungen()
    e.setzen("bild.look", "haptisch")
    e.setzen("bild.hintergrund", "white")
    rezepte.eigenes_speichern(e, "Mein Test Ü/×")
    eig = rezepte.eigene()
    assert [r.name for r in eig] == ["Mein Test Ü/×"]
    assert eig[0].werte == basis(**{"bild.look": "haptisch", "bild.hintergrund": "white"})
    assert "Mein Test Ü/×" in {r.name for r in rezepte.alle()}

    neu = Einstellungen()
    v = Verlauf(neu)
    rezepte.anwenden(neu, eig[0], v)
    assert neu.get("bild.look") == "haptisch"
    assert neu.get("bild.hintergrund") == "white"

    rezepte.loeschen("Mein Test Ü/×")
    assert rezepte.eigene() == []
    assert eigene_datei.exists()


def test_eigene_felder_auswahl(eigene_datei):
    e = Einstellungen()
    e.setzen("licht.hoehe", 45.0)
    e.setzen("bild.look", "haptisch")
    rezepte.eigenes_speichern(e, "Nur Licht", felder=["licht.hoehe"])
    assert rezepte.eigene()[0].werte == {"licht.hoehe": 45.0}


def test_eigene_standardwerte_bleiben_weg_ausser_pflichtfeldern(eigene_datei):
    rezepte.eigenes_speichern(Einstellungen(), "Leer")
    assert rezepte.eigene()[0].werte == basis()


def test_eigene_datei_schliesst_datei_felder_aus(eigene_datei):
    e = Einstellungen()
    e.setzen("bild.look", "haptisch")
    rezepte.eigenes_speichern(e, "Ohne Dateien")
    assert "seiten.einleger_bild" not in rezepte.eigene()[0].werte


def test_eigene_name_darf_eingebauten_nicht_ueberschreiben(eigene_datei):
    with pytest.raises(ValueError):
        rezepte.eigenes_speichern(Einstellungen(), "Studio Repro weiß")


def test_eingebaute_nicht_loeschbar(eigene_datei):
    with pytest.raises(ValueError):
        rezepte.loeschen("Studio Repro weiß")


def test_leerer_name_wird_abgelehnt(eigene_datei):
    with pytest.raises(ValueError):
        rezepte.eigenes_speichern(Einstellungen(), "   ")


def test_defekte_datei_ergibt_keine_eigenen(eigene_datei):
    eigene_datei.write_text("{kaputt", encoding="utf-8")
    assert rezepte.eigene() == []
    assert PFLICHT <= {r.name for r in rezepte.alle()}


def test_eigene_speichern_ueberschreibt_gleichen_namen(eigene_datei):
    e = Einstellungen()
    e.setzen("bild.look", "haptisch")
    rezepte.eigenes_speichern(e, "Gleich")
    rezepte.eigenes_speichern(Einstellungen(), "Gleich")
    assert [r.name for r in rezepte.eigene()] == ["Gleich"]
    assert rezepte.eigene()[0].werte == basis()



def test_anwenden_raeumt_abweichungen_der_rezeptfelder_ab():
    """Ein Rezept muss auch Bögen mit eigener Einstellung treffen; andere Abweichungen bleiben."""
    e = Einstellungen()
    e.abweichung_setzen(2, "licht.hoehe", 50)
    e.abweichung_setzen(2, "kamera.neigung", 30.0)
    e.abweichung_setzen(5, "licht.hoehe", 20)
    v = Verlauf(e)
    r = rezepte.Rezept(name="T", beschreibung="T.", ansicht="bögen", werte={"licht.hoehe": 40})
    rezepte.anwenden(e, r, v)
    assert e.licht.hoehe == 40 and e.als_render_optionen(bogen=2)["light_height"] == 40
    assert e.als_render_optionen(bogen=5)["light_height"] == 40
    assert e.abweichungen == {2: {"kamera.neigung": 30.0}}
    v.rueckgaengig()                                          # ein Schritt stellt alles her
    assert e.licht.hoehe == Einstellungen().licht.hoehe
    assert e.abweichungen == {2: {"licht.hoehe": 50, "kamera.neigung": 30.0}, 5: {"licht.hoehe": 20}}


def test_ueberschreiben_behaelt_platz(eigene_datei):
    rezepte.eigenes_speichern(Einstellungen(), "A")
    rezepte.eigenes_speichern(Einstellungen(), "B")
    e = Einstellungen()
    e.setzen("bild.look", "haptisch")
    rezepte.eigenes_speichern(e, "A")
    assert [r.name for r in rezepte.eigene()] == ["A", "B"]
    assert rezepte.eigene()[0].werte == basis(**{"bild.look": "haptisch"})


def test_umbenennen_behaelt_platz_werte_und_raster(eigene_datei):
    e = Einstellungen()
    e.setzen("bild.look", "haptisch")
    rezepte.eigenes_speichern(e, "A", ansicht="anordnung", beschreibung="Alt.", anordnung={"spalten": 2, "reihen": 3})
    rezepte.eigenes_speichern(Einstellungen(), "B")
    rezepte.umbenennen("A", " Neu ")
    a, b = rezepte.eigene()
    assert (a.name, a.beschreibung, a.ansicht, a.werte, a.anordnung, b.name) == (
        "Neu", "Alt.", "anordnung", basis("anordnung", **{"bild.look": "haptisch"}), {"spalten": 2, "reihen": 3}, "B")
    rezepte.umbenennen("Neu", "Neu", beschreibung="Andere Zeile.")
    assert rezepte.eigene()[0].beschreibung == "Andere Zeile."


def test_umbenennen_lehnt_ab(eigene_datei):
    rezepte.eigenes_speichern(Einstellungen(), "A")
    rezepte.eigenes_speichern(Einstellungen(), "B")
    eingebaut = rezepte.eingebaute()[0].name
    for alt, neu in (("A", "B"), ("A", "  "), ("A", eingebaut), (eingebaut, "X")):
        with pytest.raises(ValueError):
            rezepte.umbenennen(alt, neu)
    with pytest.raises(KeyError):
        rezepte.umbenennen("Fehlt", "X")
    assert [r.name for r in rezepte.eigene()] == ["A", "B"]


def test_jedes_eingebaute_preset_hat_eine_skizze():
    """MED-41: werkzeuge/preset_vorschauen.py zeichnet genau die Presets aus rezepte_daten/ (kein Auseinanderlaufen)."""
    from werkzeuge import preset_vorschauen
    assert preset_vorschauen.fehlende_skizzen() == []


# ------------------------------------------------------------------ v1.1.1: eigene Presets je Ansicht
def test_eigenes_preset_ohne_tempo(eigene_datei):
    e = Einstellungen()
    e.setzen("export.tempo", "leise")
    rezepte.eigenes_speichern(e, "Leise")
    assert "export.tempo" not in rezepte.eigene()[0].werte


def test_altes_preset_mit_tempo_setzt_es_nicht(eigene_datei):
    """v1.1.0 hat das Tempo (Gerät, Lüfter) mitgespeichert: beim Lesen fällt es weg."""
    import json
    eigene_datei.write_text(json.dumps({"version": 1, "rezepte": [
        {"name": "Alt", "ansicht": "bögen", "werte": {"export.tempo": "schnell", "licht.hoehe": 40.0}}]}),
        encoding="utf-8")
    assert rezepte.eigene()[0].werte == {"licht.hoehe": 40.0}


def test_eigenes_repro_preset_setzt_haptisch_zurueck(eigene_datei):
    rezepte.eigenes_speichern(Einstellungen(), "Mein Repro")       # Look und Hintergrund stehen auf Standard
    e = Einstellungen()
    v = Verlauf(e)
    rezepte.anwenden(e, next(r for r in rezepte.alle() if r.name == "Haptisch hell"), v)
    assert (e.bild.look, e.bild.hintergrund) != ("repro", "black")
    rezepte.anwenden(e, next(r for r in rezepte.eigene() if r.name == "Mein Repro"), v)
    assert (e.bild.look, e.bild.hintergrund) == ("repro", "black")


def test_eigenes_preset_nur_mit_feldern_seiner_ansicht(eigene_datei):
    e = Einstellungen()
    e.setzen("bild.look", "haptisch")                             # in „Stehend“ versteckt
    e.setzen("seiten.woelbung_mm", 9.0)                           # nur „Bögen“
    e.setzen("stehend.kamera.az", 30.0)                           # nur „Stehend“
    e.setzen("cover.klappen_seite", 2)                            # in der Anordnung versteckt
    steh = rezepte.eigenes_speichern(e, "S", ansicht="stehend").werte
    assert "stehend.kamera.az" in steh and "stehend.hintergrund" in steh
    assert not {"bild.look", "seiten.woelbung_mm"} & set(steh)
    boe = rezepte.eigenes_speichern(e, "B", ansicht="boegen").werte
    assert boe["bild.look"] == "haptisch" and "seiten.woelbung_mm" in boe and "stehend.kamera.az" not in boe
    ano = rezepte.eigenes_speichern(e, "A", ansicht="anordnung").werte
    assert not {"seiten.woelbung_mm", "stehend.kamera.az", "cover.klappen_seite"} & set(ano)


@pytest.mark.parametrize("raster", [{"spalten": "2", "reihen": 1}, {"spalten": 0, "reihen": 2},
                                    {"spalten": True, "reihen": 2}, {"spalten": 2}])
def test_eigenes_preset_mit_kaputtem_raster_ohne_raster(eigene_datei, raster):
    import json
    eigene_datei.write_text(json.dumps({"version": 1, "rezepte": [
        {"name": "R", "ansicht": "anordnung", "werte": {}, "anordnung": raster}]}), encoding="utf-8")
    assert rezepte.eigene()[0].anordnung is None


def test_eigenes_preset_ohne_luefter_grenze(eigene_datei):
    e = Einstellungen()
    e.setzen("export.luefter_grenze", 50)
    rezepte.eigenes_speichern(e, "Leiser")
    assert "export.luefter_grenze" not in rezepte.eigene()[0].werte
