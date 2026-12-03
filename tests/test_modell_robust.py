"""Step 3 (Modell): Einstellungen, Projekt, Rezepte, Verlauf, Texte. Kein Blender, keine GUI."""
import json
import os
import stat

import pytest

from bindify import projekt, rezepte, texte
from bindify.einstellungen import Einstellungen
from bindify.rezepte import Rezept
from bindify.verlauf import Verlauf

posix = pytest.mark.skipif(os.name == "nt", reason="Dateirechte/umask nur POSIX")


@pytest.fixture
def eigene_datei(tmp_path, monkeypatch):
    pfad = tmp_path / "rezepte_eigene.json"
    monkeypatch.setattr(rezepte, "_eigene_datei", lambda: pfad)
    return pfad


# ------------------------------------------------------------------ HIGH-19
def test_high19_ohne_umschlag_und_hardcover_liefern_keine_klappen():
    e = Einstellungen()
    e.setzen("cover.klappen", "vorne")
    e.setzen("cover.klappen_breite_mm", 40)
    e.setzen("cover.klappen_seite", 3)
    o = e.als_render_optionen()
    assert (o["klappen"], o["klappen_breite_mm"], o["klappen_seite"]) == ("vorne", 40.0, 3)
    e.setzen("cover.material", "ohne Umschlag")                   # Klappen sind jetzt gesperrt und nicht darstellbar
    o = e.als_render_optionen()
    assert (o["klappen"], o["klappen_breite_mm"], o["klappen_seite"]) == ("aus", None, None)
    e.setzen("cover.material", "Graupappe")
    e.setzen("cover.ansicht", "hardcover")
    o = e.als_render_optionen()
    assert (o["klappen"], o["klappen_breite_mm"], o["klappen_seite"]) == ("aus", None, None)
    assert e.als_stehend_optionen()["klappen"] == "aus"


def test_high19_render_optionen_mit_gesperrten_klappen_werden_vom_render_akzeptiert():
    from bindify import cli
    e = Einstellungen()
    e.setzen("cover.klappen", "beide")
    e.setzen("cover.material", "ohne Umschlag")
    o = e.als_render_optionen()
    assert cli.klappen_fehler(o["klappen"], o["klappen_breite_mm"], 105.0, o["cover_material"],
                                       o["klappen_seite"], 24) is None


# ------------------------------------------------------------------ HIGH-20
def schreibe(tmp_path, inhalt, name="p.bindify"):
    pfad = tmp_path / name
    pfad.write_text(inhalt if isinstance(inhalt, str) else json.dumps(inhalt), encoding="utf-8")
    return str(pfad)


@pytest.mark.parametrize("roh", [
    {"version": True},                                   # True == 1, aber keine Version
    {"version": 1.0},
    {"version": "1"},
    {"version": 1, "pdf": 5},
    {"version": 1, "einstellungen": [1, 2]},
    {"version": 1, "markierungen": "abc"},
    {"version": 1, "anordnung": [1]},
    {"version": 1, "anordnung": {"buecher": "text"}},
    {"version": 1, "anordnung": {"buecher": [5]}},
    {"version": 1, "anordnung": {"buecher": [{"pdf": 7}]}},
    {"version": 1, "buecher": "text"},                   # alte *.bindify.json-Anordnung
    {"version": 1, "buecher": [None]},
    [1, 2, 3],
])
def test_high20_kaputte_projekte_werfen_nur_valueerror(tmp_path, roh):
    with pytest.raises(ValueError):
        projekt.laden(schreibe(tmp_path, roh))


def test_high20_markierungen_werden_bereinigt_und_einstellungen_toleriert(tmp_path):
    p = projekt.laden(schreibe(tmp_path, {"version": 1, "markierungen": [3, "x", -1, True, 1.5, 3, 0],
                                          "einstellungen": {"werte": [1], "abweichungen": {"a": 5, "-2": {"licht.hoehe": 20},
                                                                                           "1": [1]}}}))
    assert p.markierungen == [0, 3]
    assert p.einstellungen.abweichungen == {}


def test_high20_aus_dict_mit_muell_wirft_nie():
    for d in (None, [], "x", 5, {"werte": [], "abweichungen": []}, {"werte": {1: 2, "licht.hoehe": "abc"}},
              {"abweichungen": {"0": {"cover.ansicht": "closed"}, "2": {"cover.ansicht": "closed"}, "x": {}}}):
        e = Einstellungen()
        e.aus_dict(d)
        assert e.licht.hoehe == 30.0


def test_high20_eigene_rezepte_mit_muell_werden_weggelassen(eigene_datei):
    eigene_datei.write_text(json.dumps({"rezepte": [
        5, None, {"name": 7}, {"name": ""}, {"name": "ok1", "ansicht": "gibtsnicht"},
        {"name": "ok2", "werte": ["abc"]},
        {"name": "gut", "ansicht": "boegen", "werte": {"licht.hoehe": 999, "licht.seite": "oben", "bild.look": "haptisch",
                                                      "gibt.es.nicht": 1, "kamera.blende": "abc"}},
    ]}), encoding="utf-8")
    namen = [r.name for r in rezepte.eigene()]
    assert namen == ["ok2", "gut"]
    gut = rezepte.eigene()[1]
    assert gut.ansicht == "bögen"                                # ASCII-Alias wird zur kanonischen Schreibweise
    assert gut.werte == {"licht.hoehe": 70.0, "bild.look": "haptisch"}     # geklemmt; ungültiges fliegt raus
    e = Einstellungen()
    rezepte.anwenden(e, gut, Verlauf(e))                         # das gespeicherte Rezept lässt sich anwenden
    assert e.licht.hoehe == 70.0


def test_high20_rezepte_datei_kein_dict(eigene_datei):
    for inhalt in ("[1,2]", '{"rezepte": 5}', "kaputt{"):
        eigene_datei.write_text(inhalt, encoding="utf-8")
        assert rezepte.eigene() == []


# ------------------------------------------------------------------ HIGH-21 / MED-26
def test_high21_gruppe_mit_ausnahme_rollt_zurueck():
    e = Einstellungen()
    v = Verlauf(e)
    gemeldet = []
    v.bei_aenderung(lambda: gemeldet.append(1))
    with pytest.raises(RuntimeError):
        with v.gruppe():
            v.aendern("licht.hoehe", 50.0)
            v.aendern("kamera.neigung", 70.0)
            raise RuntimeError("Drag abgebrochen")
    assert e.licht.hoehe == 30.0 and e.kamera.neigung == 55.0
    assert not v.kann_rueckgaengig and v._offen == 0
    assert gemeldet[-1:] == [1]                                   # die Oberfläche erfährt vom Zurückrollen
    v.aendern("licht.hoehe", 40.0)                                # danach geht alles wieder normal
    assert v.kann_rueckgaengig


def test_high21_ausnahme_in_innerer_gruppe_rollt_die_aeussere_zurueck():
    e = Einstellungen()
    v = Verlauf(e)
    with v.gruppe():
        v.aendern("licht.hoehe", 50.0)
        try:
            with v.gruppe():
                v.aendern("kamera.neigung", 70.0)
                raise ValueError("innen")
        except ValueError:
            pass
    assert e.licht.hoehe == 30.0 and e.kamera.neigung == 55.0 and not v.kann_rueckgaengig


def test_med26_gruppe_ohne_fehler_ist_ein_schritt_und_meldet_beim_beenden():
    e = Einstellungen()
    v = Verlauf(e)
    gemeldet = []
    v.bei_aenderung(lambda: gemeldet.append(v.kann_rueckgaengig))
    with v.gruppe():
        v.aendern("licht.hoehe", 50.0)
        v.aendern("licht.hoehe", 60.0)
    assert gemeldet[-1] is True                                   # Meldung nach dem Commit: jetzt gibt es Rückgängig
    v.rueckgaengig()
    assert e.licht.hoehe == 30.0 and not v.kann_rueckgaengig


def test_med26_gruppe_ohne_aenderung_meldet_nichts():
    v = Verlauf(Einstellungen())
    gemeldet = []
    v.bei_aenderung(lambda: gemeldet.append(1))
    with v.gruppe():
        pass
    assert gemeldet == []


def test_med26_zusammenfassen_30_40_30_hinterlaesst_keinen_leeren_schritt():
    e = Einstellungen()
    v = Verlauf(e)
    for wert in (40.0, 30.0):                                     # 30 → 40 → 30 mit demselben Gruppenschlüssel
        v.aendern("licht.hoehe", wert, gruppe="h")
    assert e.licht.hoehe == 30.0 and not v.kann_rueckgaengig
    v.aendern("licht.hoehe", 44.0, gruppe="h")                    # neuer Schritt beginnt sauber
    v.aendern("licht.hoehe", 46.0, gruppe="h")
    v.rueckgaengig()
    assert e.licht.hoehe == 30.0 and not v.kann_rueckgaengig


def test_med26_in_gruppe_keine_schnappschuesse_je_aenderung():
    e = Einstellungen()
    v = Verlauf(e)
    zaehler = []
    echt = e.als_dict
    e.als_dict = lambda: zaehler.append(1) or echt()
    with v.gruppe():
        for w in (40, 42, 44, 46, 48):
            v.aendern("licht.hoehe", float(w))
    assert len(zaehler) == 2                                      # Anfang und Ende, nicht 2 je Änderung


def test_med26_grenze_null_behaelt_nichts_und_grenze_wird_eingehalten():
    e = Einstellungen()
    v = Verlauf(e, grenze=0)
    v.aendern("licht.hoehe", 40.0)
    assert not v.kann_rueckgaengig
    e2 = Einstellungen()
    v2 = Verlauf(e2, grenze=3)
    for w in range(40, 50):
        v2.aendern("licht.hoehe", float(w))
    assert len(v2._rueck) == 3


# ------------------------------------------------------------------ LOW-12
def test_low12_abmelden_und_zusatz_wird_beim_herstellen_kopiert():
    e = Einstellungen()
    v = Verlauf(e)
    gemeldet = []
    abmelden = v.bei_aenderung(lambda: gemeldet.append(1))
    v.aendern("licht.hoehe", 40.0)
    abmelden()
    v.aendern("licht.hoehe", 42.0)
    assert gemeldet == [1]
    abmelden()                                                    # doppelt abmelden ist harmlos

    zustand = {"liste": [1]}
    erhalten = []
    v.zusatz("z", lambda: json.loads(json.dumps(zustand)), lambda w: erhalten.append(w))
    v.aendern("licht.hoehe", 44.0)
    v.rueckgaengig()
    erhalten[0]["liste"].append(99)                               # der lebende Zustand ändert die Schritt-Kopie nicht
    v.wiederholen()
    v.rueckgaengig()
    assert erhalten[-1] == {"liste": [1]}


# ------------------------------------------------------------------ MED-23
def test_med23_einleger_bild_wird_relativ_gespeichert_und_wieder_aufgeloest(tmp_path):
    ordner = tmp_path / "proj"
    ordner.mkdir()
    bild = tmp_path / "bilder" / "einleger.png"
    p = projekt.Projekt(pdf=str(tmp_path / "buch.pdf"))
    p.einstellungen.setzen("seiten.einleger_bild", str(bild))
    p.einstellungen.abweichung_setzen(2, "seiten.einleger_bild", str(tmp_path / "bilder" / "zwei.png"))
    ziel = str(ordner / "x.bindify")
    projekt.speichern(p, ziel)
    roh = json.loads(open(ziel, encoding="utf-8").read())
    assert roh["einstellungen"]["werte"]["seiten.einleger_bild"] == "../bilder/einleger.png"
    assert roh["einstellungen"]["abweichungen"]["2"]["seiten.einleger_bild"] == "../bilder/zwei.png"
    q = projekt.laden(ziel)
    assert q.einstellungen.seiten.einleger_bild == str(bild)
    assert q.einstellungen.abweichungen[2]["seiten.einleger_bild"] == str(tmp_path / "bilder" / "zwei.png")


@posix
def test_med23_windows_laufwerkspfade_bleiben_auf_posix_unveraendert(tmp_path):
    p = projekt.Projekt(pdf="C:\\Bücher\\buch.pdf")
    p.einstellungen.setzen("seiten.einleger_bild", "D:/bilder/e.png")
    p.anordnung = {"buecher": [{"pdf": "C:\\Bücher\\a.pdf"}, {"pdf": "\\\\server\\share\\b.pdf"}]}
    ziel = str(tmp_path / "w.bindify")
    projekt.speichern(p, ziel)
    roh = json.loads(open(ziel, encoding="utf-8").read())
    assert roh["pdf"] == "C:\\Bücher\\buch.pdf" and roh["anordnung"]["buecher"][1]["pdf"] == "\\\\server\\share\\b.pdf"
    q = projekt.laden(ziel)
    assert q.pdf == "C:\\Bücher\\buch.pdf" and q.einstellungen.seiten.einleger_bild == "D:/bilder/e.png"
    assert q.anordnung["buecher"][0]["pdf"] == "C:\\Bücher\\a.pdf"


@posix
def test_med23_neue_datei_folgt_der_umask_und_vorhandene_behaelt_ihre_rechte(tmp_path):
    alt = os.umask(0o027)
    try:
        ziel = str(tmp_path / "neu.bindify")
        projekt.speichern(projekt.Projekt(), ziel)
        assert stat.S_IMODE(os.stat(ziel).st_mode) == 0o640
        os.chmod(ziel, 0o600)
        projekt.speichern(projekt.Projekt(), ziel)
        assert stat.S_IMODE(os.stat(ziel).st_mode) == 0o600
        assert [n for n in os.listdir(tmp_path) if n.endswith(".tmp")] == []
    finally:
        os.umask(alt)


def test_med23_fehler_beim_schreiben_laesst_alte_datei_und_keinen_rest(tmp_path, monkeypatch):
    ziel = tmp_path / "a.bindify"
    projekt.speichern(projekt.Projekt(), str(ziel))
    vorher = ziel.read_text(encoding="utf-8")
    monkeypatch.setattr(projekt.os, "replace", lambda *a: (_ for _ in ()).throw(OSError("voll")))
    with pytest.raises(OSError):
        projekt.speichern(projekt.Projekt(pdf="x.pdf"), str(ziel))
    assert ziel.read_text(encoding="utf-8") == vorher and [n for n in os.listdir(tmp_path) if n.endswith(".tmp")] == []


# ------------------------------------------------------------------ MED-24
def test_med24_klappenbreite_ist_auch_bei_hardcover_gesperrt():
    e = Einstellungen()
    e.setzen("cover.klappen", "vorne")
    assert e.gesperrt("cover.klappen_breite_mm") is None
    e.setzen("cover.ansicht", "hardcover")
    assert e.gesperrt("cover.klappen_breite_mm") == "hardcover_ohne_klappen"
    assert e.gesperrt("cover.klappen_seite") == "hardcover_ohne_klappen"
    assert e.gesperrt("cover.klappen") == "hardcover_ohne_klappen"


def test_med24_einleger_felder_sind_ohne_einleger_gesperrt():
    e = Einstellungen()
    for pfad in ("seiten.einleger_format", "seiten.einleger_farbe", "seiten.einleger_bild"):
        assert e.gesperrt(pfad) == "kein_einleger"
    e.setzen("seiten.einleger", True)
    for pfad in ("seiten.einleger_format", "seiten.einleger_farbe", "seiten.einleger_bild"):
        assert e.gesperrt(pfad) is None
    e.setzen("cover.ansicht", "closed")
    assert e.gesperrt("seiten.einleger_format") == "einband_von_aussen"       # Einband hat Vorrang
    assert texte.sperrgrund_text(Einstellungen(), "seiten.einleger_bild") == texte.SPGRUENDE["kein_einleger"]


def test_med24_abweichung_prueft_bogenindex_und_cover_ansicht():
    e = Einstellungen()
    for i in (-1, True, "1", 1.5, None):
        with pytest.raises(ValueError):
            e.abweichung_setzen(i, "licht.hoehe", 40.0)
    with pytest.raises(ValueError, match="Bogen 1"):
        e.abweichung_setzen(2, "cover.ansicht", "closed")
    e.abweichung_setzen(0, "cover.ansicht", "closed")
    assert e.abweichungen == {0: {"cover.ansicht": "closed"}}


def test_med24_alter_zustand_mit_muell_stuerzt_nicht():
    e = Einstellungen.aus_altem_zustand({"klappen_breite": None, "klappen": "vorne", "stand": "kaputt"})
    assert e.cover.klappen == "vorne" and e.cover.klappen_breite_mm is None
    e = Einstellungen.aus_altem_zustand({"klappen_breite": "abc", "lights": [1, None, {"name": "Hauptlicht", "az": 10}],
                                         "cam": [1, 2], "stand": {"cam": 5, "lights": "x", "open": 40}})
    assert e.cover.klappen_breite_mm is None and e.stehend.oeffnung == 40
    e = Einstellungen.aus_altem_zustand({"cover": "closed"}, pro_bogen={"2": {"cover": "flip"}, "x": {}, "3": 5, "-1": {"tilt": 40}})
    assert e.abweichungen == {}                                   # kein totes cover.ansicht für Bogen 3, nichts für „-1“/„x“


# ------------------------------------------------------------------ MED-25 / LOW-10
def test_med25_rezept_besitzt_seine_dicts():
    werte = {"licht.hoehe": 40.0}
    r = Rezept(name="a", beschreibung="", ansicht="bögen", werte=werte, anordnung={"spalten": 2, "reihen": 1})
    werte["licht.hoehe"] = 99.0
    assert r.werte == {"licht.hoehe": 40.0}


def test_med25_schreiben_raeumt_hilfsdatei_bei_fehler_auf(eigene_datei, monkeypatch):
    e = Einstellungen()
    rezepte.eigenes_speichern(e, "Eins", felder=["licht.hoehe"])
    vorher = eigene_datei.read_text(encoding="utf-8")
    monkeypatch.setattr(rezepte.os, "replace", lambda *a: (_ for _ in ()).throw(OSError("voll")))
    with pytest.raises(OSError):
        rezepte.eigenes_speichern(e, "Zwei", felder=["licht.hoehe"])
    assert eigene_datei.read_text(encoding="utf-8") == vorher
    assert [n for n in os.listdir(eigene_datei.parent) if n != eigene_datei.name] == []


def test_low10_eingebaute_gecacht_aber_kopien(monkeypatch):
    rezepte._eingebaute_laden.cache_clear()
    a = rezepte.eingebaute()
    b = rezepte.eingebaute()
    assert rezepte._eingebaute_laden.cache_info().hits >= 1 and a == b and a is not b
    a[0].werte["licht.hoehe"] = 1.0                                # darf den Zwischenspeicher nicht verfälschen
    assert "licht.hoehe" not in rezepte.eingebaute()[0].werte or rezepte.eingebaute()[0].werte["licht.hoehe"] != 1.0
    a.clear()
    assert len(rezepte.eingebaute()) >= 7


def test_low10_eigenes_rezept_mit_raster_und_boegen_alias(eigene_datei):
    e = Einstellungen()
    r = rezepte.eigenes_speichern(e, "Raster", felder=["bild.look"], ansicht="anordnung",
                                  anordnung={"spalten": 2, "reihen": 3, "unsinn": 1})
    assert r.anordnung == {"spalten": 2, "reihen": 3}
    assert rezepte.eigene()[0].anordnung == {"spalten": 2, "reihen": 3}
    assert rezepte.eigenes_speichern(e, "Boegen", felder=[], ansicht="boegen").ansicht == "bögen"
    for schlecht in ({"spalten": 0, "reihen": 1}, {"spalten": 2}, {"spalten": 2.0, "reihen": 1}, "2x3", [2, 3]):
        with pytest.raises(ValueError):
            rezepte.eigenes_speichern(e, "Bad", felder=[], ansicht="anordnung", anordnung=schlecht)
    with pytest.raises(ValueError, match="Ansicht"):
        rezepte.eigenes_speichern(e, "Bad", felder=[], ansicht="irgendwas")


# ------------------------------------------------------------------ LOW-11 / MED-29
def test_low11_freisteller_rezept_setzt_look_repro_fuer_auto_format():
    r = next(r for r in rezepte.eingebaute() if r.name == "Freisteller InDesign")
    assert r.werte["bild.format"] == "auto" and r.werte["bild.look"] == "repro"


def test_med29_stehend_lichtabstand_und_kamerahoehe_texte():
    for teil in ("hauptlicht", "aufhellung", "gegenlicht"):
        assert texte.text(f"stehend.{teil}.abstand").endbeschriftung == ("nah", "fern")      # 0,3 m links … 2,5 m rechts
    assert texte.text("stehend.kamera.abstand").endbeschriftung == ("nah", "fern")
    el = texte.text("stehend.kamera.el")
    assert "85" in el.tooltip and "90" not in el.tooltip
