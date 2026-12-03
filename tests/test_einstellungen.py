"""Einstellungsmodell und Verlauf (bindify/einstellungen.py, bindify/verlauf.py). Kein Blender, keine GUI.

Die Referenzen unten sind aus dem Code der tkinter-GUI abgeleitet (App.options / App.stand_options der früheren tkinter-Oberfläche,
Startwerte der tk-Variablen in App.__init__), nicht durch Starten der GUI: so entsteht kein Fenster.
Annahme: PDF mit 200 Seiten geöffnet (Auto-Dicke = round(200/2 * 0.12, 1) = 12.0), Güte "Hoch", Look repro.
"""
import copy
import os
import subprocess
import sys

import pytest

from bindify import cli
from bindify.einstellungen import FELDER, FELDPFADE, Einstellungen
from bindify.verlauf import Verlauf

SEITEN = 200

REF_HOCH = dict(
    background="black", thickness_mm=12.0, imperfection=1.0, bow_mm=4.0, gutter=1.0, loose=1.0, overhang_mm=0.0,
    margin=100.0 / 82, seed=7, quality="Hoch", look="repro", pixels=4000, jpeg_quality=95, format="3:2",
    cam_tilt=55.0, cam_turn=0.0, fstop=8.0, light_side="left", light_height=30.0, light_az=15.0, fill=0.25,
    edge_lift=0.0, turn_side="none", turn_amount=0.5, hand=False, insert=False, insert_size="A6",
    insert_color="#efeee9", insert_image=None, cover="none", binding="none", thread_rows=5,
    thread_color="#c0392b", bogen_pro_lage=4, papierton="weiß", grammatur=110, oberflaeche="matt",
    cover_material="Graupappe", cover_staerke=2.0, cover_farbe="#1a2433", cover_ton="mittel",
    cover_motiv="gelasert", klappen="aus", klappen_breite_mm=None, klappen_seite=None)
REF_VORSCHAU = {**REF_HOCH, "quality": "Vorschau", "pixels": None}
REF_STEHEND_VORSCHAU = {
    **REF_VORSCHAU, "cover": "stand", "look": "haptisch", "background": "white", "binding": "faden",
    "thread_rows": 5, "thread_color": "#c0392b", "imperfection": 1.0, "seed": 7, "margin": 100.0 / 65,
    "edge_lift": 1.0, "pixels": 800, "stand_cam": dict(az=12.0, el=20.0, dist=None, lens=70.0),
    "stand_lights": [
        dict(name="Hauptlicht", az=-35.0, el=35.0, dist=1.4, size=1.4, power=20.69, on=True),
        dict(name="Aufhellung", az=60.0, el=25.0, dist=1.6, size=1.8, power=6.21, on=True),
        dict(name="Gegenlicht", az=160.0, el=50.0, dist=1.3, size=0.9, power=3.5, on=True)],
    "stand_open": 50.0, "stand_fan": 48.0}


# ------------------------------------------------------------------ Standard = heutige GUI
def test_standard_hoch_ist_wie_die_tk_gui():
    assert Einstellungen().als_render_optionen(guete="Hoch", seiten=SEITEN) == REF_HOCH


def test_standard_vorschau_ist_wie_die_tk_gui():
    assert Einstellungen().als_render_optionen(guete="Vorschau", seiten=SEITEN) == REF_VORSCHAU


def test_standard_stehend_vorschau_ist_wie_die_tk_gui():
    assert Einstellungen().als_stehend_optionen(vorschau=True, seiten=SEITEN) == REF_STEHEND_VORSCHAU


def test_guete_standard_ist_die_exportguete():
    e = Einstellungen()
    assert e.als_render_optionen(seiten=SEITEN) == REF_HOCH
    e.setzen("export.guete", "Maximal")
    o = e.als_render_optionen(seiten=SEITEN)
    assert (o["quality"], o["pixels"]) == ("Maximal", cli.QUALITY["Maximal"][0])


def test_optionsschluessel_kennt_render():
    erlaubt = set(cli.DEFAULTS)
    assert set(REF_HOCH) <= erlaubt
    assert set(Einstellungen().als_stehend_optionen(seiten=SEITEN)) <= erlaubt
    for verboten in ("exposure", "druckausgleich", "klappen_quelle"):
        assert verboten not in Einstellungen().als_render_optionen(seiten=SEITEN)


def test_konstanten_wie_in_der_kommandozeile():
    """Wächter: kopierte Konstanten laufen nicht auseinander."""
    from bindify import einstellungen as E
    assert E.GUETE_PIXEL == {k: v[0] for k, v in cli.QUALITY.items()}
    assert (E.PIXEL_MIN, E.PIXEL_MAX) == (cli.PIXEL_MIN, cli.PIXEL_MAX)
    assert E.KLAPPEN == cli.KLAPPEN
    assert set(E.EINLEGER_FORMATE) == set(cli.INSERT_MM)
    assert E.DATEIFORMATE == tuple(cli.EXPORT_FORMATE)
    assert E.HINTERGRUENDE == tuple(cli.BG_ANZEIGE)
    assert E.STEH_KAMERA_STANDARD == cli.STAND_CAM_DEFAULT
    assert [dict(name=n, **v) for n, v in E.STEH_LICHTER_STANDARD.items()] == cli.STAND_LIGHTS_DEFAULT
    d = cli.DEFAULTS
    e = Einstellungen()
    for pfad, schluessel in (("kamera.neigung", "cam_tilt"), ("kamera.drehung", "cam_turn"), ("kamera.blende", "fstop"),
                             ("licht.hoehe", "light_height"), ("licht.richtung", "light_az"),
                             ("licht.aufhellung", "fill"), ("seiten.woelbung_mm", "bow_mm"),
                             ("seiten.lockerheit", "loose"), ("seiten.falzschatten", "gutter"),
                             ("seiten.unregelmaessigkeit", "imperfection"), ("seiten.seed", "seed"),
                             ("seiten.aufstellung", "turn_amount"), ("bild.format", "format"),
                             ("papier.grammatur", "grammatur"), ("papier.ton", "papierton"),
                             ("papier.oberflaeche", "oberflaeche"), ("cover.material", "cover_material"),
                             ("cover.ton", "cover_ton"), ("export.jpeg_qualitaet", "jpeg_quality"),
                             ("bindung.stichreihen", "thread_rows"), ("bindung.fadenfarbe", "thread_color"),
                             ("bindung.boegen_pro_lage", "bogen_pro_lage"), ("stehend.oeffnung", "stand_open"),
                             ("stehend.faecher", "stand_fan")):
        assert e.get(pfad) == d[schluessel], pfad


@pytest.mark.parametrize("pfad", ["bindify/__init__.py", "bindify/einstellungen.py", "bindify/verlauf.py",
                                  "bindify/projekt.py"])
def test_keine_gui_importe_im_quelltext(pfad):
    import os
    wurzel = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    text = open(os.path.join(wurzel, pfad), encoding="utf-8").read()
    for verboten in ("tkinter", "PySide6", "PyQt"):
        assert verboten not in text


def test_import_laedt_weder_tk_noch_qt():
    code = ("import sys, bindify.einstellungen, bindify.verlauf, bindify.projekt; "
            "bad = [m for m in sys.modules if m.split('.')[0] in ('tkinter', 'PySide6', 'PyQt5', 'PyQt6')]; "
            "sys.exit(1 if bad else 0)")
    assert subprocess.run([sys.executable, "-B", "-c", code], cwd=_wurzel(),
                          env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}).returncode == 0


def _wurzel():
    import os
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


# ------------------------------------------------------------------ Umrechnungen in render()-Optionen
def test_edge_lift_nur_haptisch():
    e = Einstellungen()
    e.setzen("seiten.kanten", 1.4)
    assert e.als_render_optionen(seiten=SEITEN)["edge_lift"] == 0.0           # repro
    e.setzen("bild.look", "haptisch")
    assert e.als_render_optionen(seiten=SEITEN)["edge_lift"] == 1.4


def test_filmkorn_standard_und_weitergabe():
    e = Einstellungen()
    assert e.bild.filmkorn == "auto" and "filmkorn" not in e.als_render_optionen(seiten=SEITEN)
    e.setzen("bild.filmkorn", "stark")
    assert e.als_render_optionen(seiten=SEITEN)["filmkorn"] == "stark"


def test_schaerfentiefe_aus_gibt_fstop_none():
    e = Einstellungen()
    e.setzen("kamera.schaerfentiefe", False)
    assert e.als_render_optionen(seiten=SEITEN)["fstop"] is None


def test_gesperrte_werte_bleiben_in_den_optionen():
    """Wie die tk-GUI: Kamera und Licht gehen auch im Look Repro mit (nur grau, nicht weggelassen)."""
    e = Einstellungen()
    e.setzen("kamera.neigung", 40)
    e.setzen("licht.hoehe", 12)
    o = e.als_render_optionen(seiten=SEITEN)
    assert (o["cam_tilt"], o["light_height"]) == (40.0, 12.0)


def test_buchgroesse_standard_folgt_dem_look():
    e = Einstellungen()
    e.setzen("bild.look", "haptisch")
    assert e.als_render_optionen(seiten=SEITEN)["margin"] == pytest.approx(100.0 / 65)
    e.setzen("bild.buchgroesse_pct", 70)
    assert e.als_render_optionen(seiten=SEITEN)["margin"] == pytest.approx(100.0 / 70)


def test_pixel_und_jpeg_werden_begrenzt():
    e = Einstellungen()
    e.setzen("export.pixel", 20000)
    e.setzen("export.jpeg_qualitaet", 10)
    o = e.als_render_optionen(seiten=SEITEN)
    assert (o["pixels"], o["jpeg_quality"]) == (12000, 60)
    assert e.als_render_optionen(guete="Vorschau", seiten=SEITEN)["pixels"] is None


def test_dicke_auto_aus_seitenzahl_und_grammatur():
    e = Einstellungen()
    assert e.als_render_optionen()["thickness_mm"] is None                    # ohne PDF: render rechnet selbst
    e.setzen("papier.grammatur", 80)
    assert e.als_render_optionen(seiten=200)["thickness_mm"] == 8.7           # round(100 * 0.0872727, 1)
    e.setzen("papier.dicke_mm", 15)
    assert e.als_render_optionen(seiten=200)["thickness_mm"] == 15.0


def test_cover_staerke_und_motiv_folgen_dem_material():
    e = Einstellungen()
    e.setzen("cover.material", "Leinen")
    o = e.als_render_optionen(seiten=SEITEN)
    assert (o["cover_staerke"], o["cover_motiv"]) == (2.5, "geprägt")
    e.setzen("cover.staerke_mm", 3.0)
    e.setzen("cover.motiv", "gedruckt")
    o = e.als_render_optionen(seiten=SEITEN)
    assert (o["cover_staerke"], o["cover_motiv"]) == (3.0, "gedruckt")
    e.setzen("cover.material", "ohne Umschlag")
    assert e.als_render_optionen(seiten=SEITEN)["cover_staerke"] == pytest.approx(0.12)


def test_klappen_optionen_und_quelle():
    e = Einstellungen()
    e.setzen("cover.klappen", "beide")
    e.setzen("cover.klappen_breite_mm", 60)
    o = e.als_render_optionen(seiten=SEITEN)
    assert (o["klappen"], o["klappen_breite_mm"]) == ("beide", 60.0)
    assert "klappen_quelle" not in o
    assert e.cover.klappen_quelle == "lagenblatt"                             # Graupappe 2 mm: nicht knickbar
    e.setzen("cover.material", "dickes Papier")
    assert e.cover.klappen_quelle == "umschlag"


def test_belichtung_nur_wenn_nicht_null():
    e = Einstellungen()
    e.setzen("bild.belichtung", 0.5)
    assert e.als_render_optionen(seiten=SEITEN)["exposure"] == 0.5


def test_stehend_optionen_aus_eigenen_feldern():
    e = Einstellungen()
    e.setzen("stehend.oeffnung", 60)
    e.setzen("stehend.hintergrund", "transparent")
    e.setzen("stehend.hauptlicht.leistung", 99.5)
    e.setzen("stehend.kamera.abstand", 1.1)
    e.setzen("stehend.gegenlicht.an", False)
    e.setzen("stehend.seed", 1234)
    o = e.als_stehend_optionen(guete="Maximal", seiten=SEITEN)
    assert (o["stand_open"], o["background"], o["seed"], o["pixels"], o["quality"]) == (
        60.0, "transparent", 1234, 6000, "Maximal")
    assert o["stand_cam"]["dist"] == 1.1
    assert o["stand_lights"][0]["power"] == 99.5 and o["stand_lights"][2]["on"] is False
    assert e.seiten.seed == 7 and e.seiten.unregelmaessigkeit == 1.0          # getrennt vom Seiten-Seed


def test_stehend_nutzt_die_globalen_buchteile():
    e = Einstellungen()
    e.abweichung_setzen(0, "seiten.woelbung_mm", 9.0)
    e.abweichung_setzen(3, "seiten.woelbung_mm", 1.0)
    e.setzen("seiten.woelbung_mm", 6.0)
    assert e.als_stehend_optionen(seiten=SEITEN)["bow_mm"] == 6.0


# ------------------------------------------------------------------ Feld-Metadaten
ERWARTETE_PFADE = """
papier.ton papier.grammatur papier.oberflaeche papier.dicke_mm
cover.ansicht cover.material cover.staerke_mm cover.motiv cover.ton cover.farbe cover.klappen cover.klappen_breite_mm cover.klappen_seite
bindung.art bindung.stichreihen bindung.boegen_pro_lage bindung.fadenfarbe
kamera.neigung kamera.drehung kamera.schaerfentiefe kamera.blende
licht.seite licht.hoehe licht.richtung licht.aufhellung
seiten.woelbung_mm seiten.lockerheit seiten.falzschatten seiten.unregelmaessigkeit seiten.ueberstand_mm seiten.kanten
seiten.seed seiten.umblaettern seiten.aufstellung seiten.hand seiten.einleger seiten.einleger_format
seiten.einleger_farbe seiten.einleger_bild
bild.look bild.hintergrund bild.format bild.buchgroesse_pct bild.belichtung bild.filmkorn
export.guete export.pixel export.dateiformat export.jpeg_qualitaet export.tempo export.luefter_grenze
stehend.kamera.az stehend.kamera.el stehend.kamera.abstand stehend.kamera.brennweite
""".split() + [f"stehend.{l}.{f}" for l in ("hauptlicht", "aufhellung", "gegenlicht")
               for f in ("an", "az", "el", "abstand", "groesse", "leistung")] + """
stehend.oeffnung stehend.faecher stehend.hintergrund stehend.bindung stehend.stichreihen stehend.fadenfarbe
stehend.unregelmaessigkeit stehend.seed
""".split()


def test_feldpfade_vollstaendig_und_stabil():
    """S4 (texte.py) und S6 (Inspektor) hängen an diesen Pfaden: Änderung nur bewusst."""
    assert list(FELDPFADE) == ERWARTETE_PFADE
    assert len(set(FELDPFADE)) == len(FELDPFADE)


def test_jedes_feld_hat_vollstaendige_metadaten():
    for pfad in FELDPFADE:
        m = FELDER[pfad]
        assert m.pfad == pfad
        assert m.gruppe in ("haupt", "erweitert"), pfad
        assert m.art in ("zahl", "ganzzahl", "auswahl", "schalter", "farbe", "text", "datei"), pfad
        assert isinstance(m.einheit, str)
        assert Einstellungen().get(pfad) == m.standard, pfad                  # Standard der Metadaten = Standardwert
        if m.art in ("zahl", "ganzzahl"):
            assert None not in (m.min, m.max, m.schritt) and m.min < m.max, pfad
            if m.standard is not None:
                assert m.min <= m.standard <= m.max, pfad
        if m.art == "auswahl":
            assert m.standard in m.werte or (m.auto and m.standard is None), pfad


def test_gruppen_beide_belegt():
    assert {m.gruppe for m in FELDER.values()} == {"haupt", "erweitert"}


@pytest.mark.parametrize("pfad", ["papier.grammatur", "cover.staerke_mm", "kamera.neigung", "stehend.oeffnung",
                                  "stehend.hauptlicht.leistung", "export.jpeg_qualitaet"])
def test_zahl_wird_begrenzt(pfad):
    m, e = FELDER[pfad], Einstellungen()
    e.setzen(pfad, m.max + 1000)
    assert e.get(pfad) == m.max
    e.setzen(pfad, m.min - 1000)
    assert e.get(pfad) == m.min


def test_ungueltige_werte_werden_abgelehnt():
    e = Einstellungen()
    for pfad, wert in (("bild.look", "gold"), ("kamera.schaerfentiefe", 1), ("licht.hoehe", "viel"),
                       ("licht.hoehe", float("nan")), ("bindung.fadenfarbe", "rot"), ("bild.format", "abc"),
                       ("gibt.es.nicht", 1), ("papier.ton", None)):
        with pytest.raises((ValueError, KeyError)):
            e.setzen(pfad, wert)
    assert e == Einstellungen()


def test_auto_felder_nehmen_none():
    e = Einstellungen()
    e.setzen("papier.dicke_mm", 10)
    e.setzen("papier.dicke_mm", None)
    assert e.papier.dicke_mm is None


def test_freies_format_wird_geprueft():
    e = Einstellungen()
    e.setzen("bild.format", "21:9")
    e.setzen("bild.format", "297x210")
    with pytest.raises(ValueError):
        e.setzen("bild.format", "1:50")


def test_farbe_wird_normalisiert():
    e = Einstellungen()
    e.setzen("cover.farbe", "#ABCDEF")
    assert e.cover.farbe == "#abcdef"


# ------------------------------------------------------------------ Sperrgründe
def gesperrt(e, pfad, bogen=0):
    return e.gesperrt(pfad, bogen)


def test_standard_ist_nichts_gesperrt_ausser_look_abhaengigem():
    e = Einstellungen()
    assert gesperrt(e, "papier.grammatur") is None
    assert gesperrt(e, "bild.look") is None
    assert gesperrt(e, "licht.hoehe") == "look_nicht_haptisch"
    assert gesperrt(e, "kamera.neigung") == "look_nicht_haptisch"
    assert gesperrt(e, "seiten.kanten") == "look_nicht_haptisch"


def test_haptisch_entsperrt_kamera_und_licht_aber_blende_braucht_schaerfentiefe():
    e = Einstellungen()
    e.setzen("bild.look", "haptisch")
    assert gesperrt(e, "licht.hoehe") is None and gesperrt(e, "kamera.drehung") is None
    assert gesperrt(e, "kamera.blende") is None
    e.setzen("kamera.schaerfentiefe", False)
    assert gesperrt(e, "kamera.blende") == "schaerfentiefe_aus"


def test_umblaettern_haengt_an_seite_und_look():
    e = Einstellungen()
    assert gesperrt(e, "seiten.aufstellung") == "kein_umblaettern"
    e.setzen("seiten.umblaettern", "right")
    assert gesperrt(e, "seiten.aufstellung") is None
    assert gesperrt(e, "seiten.hand") == "look_nicht_haptisch"
    e.setzen("bild.look", "haptisch")
    assert gesperrt(e, "seiten.hand") is None


def test_einband_von_aussen_sperrt_umblaettern_einleger_hand():
    e = Einstellungen()
    e.setzen("cover.ansicht", "closed")
    for pfad in ("seiten.umblaettern", "seiten.einleger", "seiten.hand", "seiten.einleger_farbe"):
        assert gesperrt(e, pfad) == "einband_von_aussen", pfad


def test_einbandansicht_nur_bei_bogen_eins():
    e = Einstellungen()
    assert gesperrt(e, "cover.ansicht", 0) is None
    assert gesperrt(e, "cover.ansicht", 2) == "nicht_bogen_1"


def test_faden_felder_nur_mit_fadenbindung():
    e = Einstellungen()
    for pfad in ("bindung.stichreihen", "bindung.boegen_pro_lage", "bindung.fadenfarbe"):
        assert gesperrt(e, pfad) == "ohne_faden", pfad
    e.setzen("bindung.art", "faden")
    assert gesperrt(e, "bindung.stichreihen") is None
    assert gesperrt(e, "stehend.stichreihen") is None                           # Stehend: Standard ist Faden
    e.setzen("stehend.bindung", "none")
    assert gesperrt(e, "stehend.stichreihen") == "ohne_faden"


def test_jpeg_qualitaet_immer_einstellbar():
    """Den Dateityp wählt erst der Speichern-Dialog: die JPEG-Qualität ist nie gesperrt."""
    e = Einstellungen()
    assert gesperrt(e, "export.jpeg_qualitaet") is None
    e.setzen("export.dateiformat", "TIFF")
    assert gesperrt(e, "export.jpeg_qualitaet") is None


def test_cover_felder_je_material():
    e = Einstellungen()
    assert gesperrt(e, "cover.ton") is None and gesperrt(e, "cover.farbe") == "nicht_leinen"
    assert gesperrt(e, "cover.klappen_breite_mm") == "klappen_aus" and gesperrt(e, "cover.klappen") is None
    e.setzen("cover.material", "Leinen")
    assert gesperrt(e, "cover.farbe") is None and gesperrt(e, "cover.ton") == "nicht_graupappe"
    e.setzen("cover.klappen", "vorne")
    assert gesperrt(e, "cover.klappen_breite_mm") is None
    e.setzen("cover.material", "ohne Umschlag")
    for pfad in ("cover.staerke_mm", "cover.motiv", "cover.klappen", "cover.klappen_breite_mm"):
        assert gesperrt(e, pfad) == "ohne_umschlag", pfad


def test_jedes_feld_hat_eine_sperrfunktion_die_str_oder_none_liefert():
    e = Einstellungen()
    for pfad in FELDPFADE:
        assert e.gesperrt(pfad, 0) is None or isinstance(e.gesperrt(pfad, 0), str)
        assert e.gesperrt(pfad, 5) is None or isinstance(e.gesperrt(pfad, 5), str)


# ------------------------------------------------------------------ Pro-Bogen-Abweichungen
def test_fuer_bogen_ueberlagert_global():
    e = Einstellungen()
    e.abweichung_setzen(3, "seiten.woelbung_mm", 9.0)
    assert e.abweichungen_von(3) == {"seiten.woelbung_mm": 9.0}
    assert e.fuer_bogen(3).seiten.woelbung_mm == 9.0
    assert e.fuer_bogen(2).seiten.woelbung_mm == 4.0
    assert e.seiten.woelbung_mm == 4.0                                       # global unberührt
    assert e.abweichungen_von(2) == {}


def test_abweichung_nur_fuer_bogenfaehige_felder():
    e = Einstellungen()
    for pfad in ("papier.grammatur", "cover.material", "export.guete", "stehend.oeffnung", "cover.klappen",
                 "bild.look", "bild.hintergrund", "bild.format", "bild.buchgroesse_pct", "bild.belichtung"):
        with pytest.raises(ValueError):
            e.abweichung_setzen(1, pfad, FELDER[pfad].standard)


def test_einbandansicht_wirkt_nur_bei_bogen_eins():
    e = Einstellungen()
    e.setzen("cover.ansicht", "closed")
    assert e.fuer_bogen(0).cover.ansicht == "closed"
    assert e.fuer_bogen(4).cover.ansicht == "none"
    assert e.als_render_optionen(bogen=4, seiten=SEITEN)["cover"] == "none"


def test_als_render_optionen_pro_bogen():
    e = Einstellungen()
    e.abweichung_setzen(2, "kamera.neigung", 30.0)
    assert e.als_render_optionen(bogen=2, seiten=SEITEN)["cam_tilt"] == 30.0
    assert e.als_render_optionen(bogen=1, seiten=SEITEN)["cam_tilt"] == 55.0


def test_bild_felder_gelten_fuers_ganze_buch():
    """Look, Hintergrund, Format, Größe, Belichtung: eine Wahl für die Bildserie, nie je Bogen."""
    assert not any(m.pro_bogen for p, m in FELDER.items() if p.startswith("bild."))
    assert all(FELDER[p].pro_bogen for p in ("kamera.neigung", "licht.hoehe"))
    e = Einstellungen()
    e.setzen("bild.hintergrund", "white")
    for i in (0, 3):
        assert e.als_render_optionen(bogen=i, seiten=SEITEN)["background"] == "white"


def test_global_ohne_bogen_ignoriert_abweichungen_von_bogen_eins():
    e = Einstellungen()
    e.abweichung_setzen(0, "seiten.woelbung_mm", 9.0)
    assert e.als_render_optionen(bogen=0, seiten=SEITEN)["bow_mm"] == 9.0
    assert e.als_render_optionen(bogen=None, seiten=SEITEN)["bow_mm"] == 4.0


def test_sperre_wird_je_bogen_ausgewertet():
    e = Einstellungen()
    e.abweichung_setzen(2, "seiten.umblaettern", "right")
    assert e.gesperrt("seiten.aufstellung", 2) is None
    assert e.gesperrt("seiten.aufstellung", 1) is not None


def test_abweichung_entfernen():
    e = Einstellungen()
    e.abweichung_setzen(2, "licht.hoehe", 40)
    e.abweichung_setzen(2, "licht.seite", "right")
    e.abweichung_entfernen(2, "licht.hoehe")
    assert e.abweichungen_von(2) == {"licht.seite": "right"}
    e.abweichung_entfernen(2)
    assert e.abweichungen == {}


def test_auf_alle_anwenden_macht_bogen_zum_standard():
    e = Einstellungen()
    e.abweichung_setzen(3, "seiten.woelbung_mm", 9.0)
    e.abweichung_setzen(5, "licht.hoehe", 50)
    e.auf_alle_anwenden(3)
    assert e.seiten.woelbung_mm == 9.0
    assert e.abweichungen == {}


# ------------------------------------------------------------------ Rundreise und alte Zustände
def _veraendert():
    e = Einstellungen()
    for pfad, wert in (("bild.look", "haptisch"), ("licht.hoehe", 44), ("cover.material", "Leinen"),
                       ("cover.farbe", "#123456"), ("cover.klappen", "beide"), ("cover.klappen_breite_mm", 55),
                       ("papier.dicke_mm", 9.5), ("bild.format", "21:9"), ("export.pixel", 5000),
                       ("stehend.hauptlicht.az", -50), ("stehend.kamera.abstand", 0.9),
                       ("seiten.einleger_bild", "/tmp/ü b.png"), ("seiten.einleger", True)):
        e.setzen(pfad, wert)
    e.abweichung_setzen(7, "seiten.woelbung_mm", 8.0)
    e.abweichung_setzen(7, "licht.seite", "right")
    return e


def test_rundreise_dict_und_json():
    import json
    e = _veraendert()
    d = json.loads(json.dumps(e.als_dict()))
    e2 = Einstellungen()
    e2.aus_dict(d)
    assert e2 == e
    assert e2.abweichungen_von(7) == {"seiten.woelbung_mm": 8.0, "licht.seite": "right"}      # int-Schlüssel nach JSON


def test_aus_dict_ignoriert_unbekanntes_und_ungueltiges():
    e = Einstellungen()
    e.aus_dict({"version": 1, "werte": {"licht.hoehe": 44, "gibt.es.nicht": 3, "bild.look": "gold"},
                "abweichungen": {"x": {"licht.hoehe": 5}, "2": {"nix": 1, "licht.seite": "right"}}})
    assert e.licht.hoehe == 44 and e.bild.look == "repro"
    assert e.abweichungen == {2: {"licht.seite": "right"}}


def test_aus_dict_ersetzt_alles_in_place():
    e = _veraendert()
    kennung = id(e.licht)
    e.aus_dict(Einstellungen().als_dict())
    assert e == Einstellungen() and id(e.licht) == kennung


def test_kopie_ist_unabhaengig():
    e = _veraendert()
    k = e.kopie()
    assert k == e
    k.setzen("licht.hoehe", 10)
    k.abweichung_setzen(7, "licht.seite", "left")
    assert e.licht.hoehe == 44 and e.abweichungen_von(7)["licht.seite"] == "right"


ALTER_SNAPSHOT = dict(
    look="haptisch", bg="white_seamless", view="Eigene", tilt=47.0, turn=12.0, dof_on=False, fstop=5.6,
    light_side="right", light_h=22.0, light_az=-20.0, fillv=0.4, thickness=17.5, bow=6.0, loose=1.5, gutter=0.5,
    imperfection=1.2, overhang=2.0, seed=11, edge_lift=1.5, turn_side="left", turn_amount=0.7, hand_on=True,
    insert_on=True, insert_size="A5", cover="open", binding="faden", thread_rows=7, thread_color="#112233",
    bogen_pro_lage=5, format="21:9", size_pct=70, insert_color="#aabbcc", insert_image="/x/ü.png")


def test_alter_snapshot_wird_uebernommen():
    e = Einstellungen.aus_altem_zustand(ALTER_SNAPSHOT)
    erwartet = {
        "bild.look": "haptisch", "bild.hintergrund": "white_seamless", "kamera.neigung": 47.0,
        "kamera.drehung": 12.0, "kamera.schaerfentiefe": False, "kamera.blende": 5.6, "licht.seite": "right",
        "licht.hoehe": 22.0, "licht.richtung": -20.0, "licht.aufhellung": 0.4, "papier.dicke_mm": 17.5,
        "seiten.woelbung_mm": 6.0, "seiten.lockerheit": 1.5, "seiten.falzschatten": 0.5,
        "seiten.unregelmaessigkeit": 1.2, "seiten.ueberstand_mm": 2.0, "seiten.seed": 11, "seiten.kanten": 1.5,
        "seiten.umblaettern": "left", "seiten.aufstellung": 0.7, "seiten.hand": True, "seiten.einleger": True,
        "seiten.einleger_format": "A5", "seiten.einleger_farbe": "#aabbcc", "seiten.einleger_bild": "/x/ü.png",
        "cover.ansicht": "flip",                                                  # alter Wert „open“
        "bindung.art": "faden", "bindung.stichreihen": 7, "bindung.fadenfarbe": "#112233",
        "bindung.boegen_pro_lage": 5, "bild.format": "21:9", "bild.buchgroesse_pct": 70}
    for pfad, wert in erwartet.items():
        assert e.get(pfad) == wert, pfad
    assert e.stehend == Einstellungen().stehend


def test_alter_snapshot_lueckenlos_gegen_die_tk_optionen():
    """Rundreise: tk-Optionen aus altem Snapshot == Optionen des Modells (Güte Hoch, 200 Seiten)."""
    e = Einstellungen.aus_altem_zustand(ALTER_SNAPSHOT)
    o = e.als_render_optionen(seiten=SEITEN)
    assert (o["thickness_mm"], o["imperfection"], o["bow_mm"], o["gutter"], o["loose"], o["overhang_mm"], o["seed"]) == (
        17.5, 1.2, 6.0, 0.5, 1.5, 2.0, 11)
    assert (o["margin"], o["edge_lift"], o["fstop"], o["cover"], o["binding"]) == (
        pytest.approx(100 / 70), 1.5, None, "flip", "faden")
    assert o["hand"] is True and o["insert"] is True and o["insert_image"] == "/x/ü.png"


@pytest.mark.parametrize("alt,neu", [("open", "flip"), ("spine", "flip"), ("stand", "none"), ("closed", "closed")])
def test_alte_einbandwerte(alt, neu):
    assert Einstellungen.aus_altem_zustand({"cover": alt}).cover.ansicht == neu


def test_buchgroesse_gleich_look_vorgabe_bleibt_automatisch():
    assert Einstellungen.aus_altem_zustand({"look": "repro", "size_pct": 82}).bild.buchgroesse_pct is None
    assert Einstellungen.aus_altem_zustand({"look": "haptisch", "size_pct": 65}).bild.buchgroesse_pct is None
    assert Einstellungen.aus_altem_zustand({"look": "haptisch", "size_pct": 82}).bild.buchgroesse_pct == 82


def test_alte_globale_werte_chamois_und_klappen():
    e = Einstellungen.aus_altem_zustand({
        "papierton": "chamois", "grammatur": 90, "oberflaeche": "seidenmatt", "cover_mat": "Leinen",
        "cover_staerke": 2.5, "cover_motiv": "geprägt", "cover_ton": "dunkel", "cover_farbe": "#010203",
        "klappen": "vorne", "klappen_breite": "42,5", "quality": "Maximal", "pixels": 6000, "file_format": "JPEG",
        "jpeg_q": 80})
    assert (e.papier.ton, e.papier.grammatur, e.papier.oberflaeche) == ("creme", 90, "matt")
    assert (e.cover.material, e.cover.staerke_mm, e.cover.motiv) == ("Leinen", None, None)    # == Materialstandard
    assert (e.cover.ton, e.cover.farbe, e.cover.klappen, e.cover.klappen_breite_mm) == (
        "dunkel", "#010203", "vorne", 42.5)
    assert (e.export.guete, e.export.pixel, e.export.dateiformat, e.export.jpeg_qualitaet) == (
        "Maximal", None, "JPEG", 80)                                                          # pixel == Güte-Vorgabe


def test_alte_globale_werte_eigene_staerke_und_pixel_bleiben():
    e = Einstellungen.aus_altem_zustand({"cover_mat": "Leinen", "cover_staerke": 3.1, "pixels": 5000,
                                         "klappen_breite": ""})
    assert (e.cover.staerke_mm, e.export.pixel, e.cover.klappen_breite_mm) == (3.1, 5000, None)


STAND_ALT = dict(cam=dict(az=30.0, el=15.0, dist=0.8, lens=85.0),
                 lights=[dict(name="Hauptlicht", az=-20.0, el=40.0, dist=1.5, size=1.0, power=30.0, on=True),
                         dict(name="Aufhellung", az=70.0, el=20.0, dist=1.7, size=2.0, power=5.0, on=False),
                         dict(name="Gegenlicht", az=150.0, el=55.0, dist=1.2, size=0.8, power=4.0, on=True)],
                 open=65.0, fan=30.0, background="transparent", binding="none", thread_rows=3,
                 thread_color="#445566", imperfection=0.4, seed=99)


def test_stehend_zustand_standalone():
    e = Einstellungen.aus_altem_zustand(STAND_ALT)
    o = e.als_stehend_optionen(seiten=SEITEN, vorschau=True)
    assert o["stand_cam"] == dict(az=30.0, el=15.0, dist=0.8, lens=85.0)
    assert o["stand_lights"] == STAND_ALT["lights"]
    assert (o["stand_open"], o["stand_fan"], o["background"], o["binding"], o["thread_rows"], o["thread_color"],
            o["imperfection"], o["seed"]) == (65.0, 30.0, "transparent", "none", 3, "#445566", 0.4, 99)
    assert e.bild.look == "repro"                                                              # Hauptteil unberührt


def test_stehend_zustand_im_snapshot_und_dist_auto():
    stand = copy.deepcopy(STAND_ALT)
    stand["cam"]["dist"] = None
    e = Einstellungen.aus_altem_zustand({**ALTER_SNAPSHOT, "stand": stand})
    assert e.stehend.kamera.abstand is None and e.stehend.hauptlicht.leistung == 30.0
    assert e.bild.look == "haptisch"


def test_alte_dicke_folgt_weiter_der_automatik():
    """Der tk-Snapshot enthält die Auto-Dicke als Zahl; mit Seitenzahl bleibt sie „Auto“ (folgt der Grammatur)."""
    auto = round(100 * 0.12, 1)
    e = Einstellungen.aus_altem_zustand({"thickness": auto, "grammatur": 110}, seiten=200)
    assert e.papier.dicke_mm is None
    e = Einstellungen.aus_altem_zustand({"thickness": 9.0, "grammatur": 110}, seiten=200)
    assert e.papier.dicke_mm == 9.0
    e = Einstellungen.aus_altem_zustand({"thickness": auto})                    # ohne Seitenzahl: Wert bleibt
    assert e.papier.dicke_mm == auto


def test_pro_bogen_zustand_wird_zu_abweichungen():
    per = {0: {**ALTER_SNAPSHOT}, 3: {**ALTER_SNAPSHOT, "bow": 9.0, "look": "repro", "bg": "black"}}
    e = Einstellungen.aus_altem_zustand(ALTER_SNAPSHOT, pro_bogen=per)
    assert e.abweichungen == {3: {"seiten.woelbung_mm": 9.0}}          # Bild-Unterschiede entfallen (gelten global)


def test_liste_aus_zuletzt_json_stuerzt_nicht_ab():
    """zuletzt.json enthält nur eine Liste von PDF-Pfaden und keine Einstellungen."""
    assert Einstellungen.aus_altem_zustand(["/a.pdf", "/b.pdf"]) == Einstellungen()
    assert Einstellungen.aus_altem_zustand(None) == Einstellungen()


def test_alter_zustand_mit_unbrauchbaren_werten_nimmt_den_rest():
    e = Einstellungen.aus_altem_zustand({"tilt": "kaputt", "light_h": 33, "unbekannt": 1})
    assert e.kamera.neigung == 55.0 and e.licht.hoehe == 33.0


# ------------------------------------------------------------------ Verlauf
def neuer_verlauf():
    e = Einstellungen()
    return e, Verlauf(e)


def test_aendern_rueckgaengig_wiederholen():
    e, v = neuer_verlauf()
    assert not v.kann_rueckgaengig and not v.kann_wiederholen
    v.aendern("licht.hoehe", 44)
    v.aendern("licht.seite", "right")
    assert e.licht.hoehe == 44 and v.kann_rueckgaengig
    v.rueckgaengig()
    assert e.licht.seite == "left" and e.licht.hoehe == 44
    v.rueckgaengig()
    assert e == Einstellungen()
    assert not v.kann_rueckgaengig and v.kann_wiederholen
    v.wiederholen()
    v.wiederholen()
    assert e.licht.hoehe == 44 and e.licht.seite == "right"
    v.rueckgaengig()
    v.aendern("licht.hoehe", 20)                                                 # neue Änderung löscht Wiederholen
    assert not v.kann_wiederholen


def test_rueckgaengig_ohne_verlauf_ist_harmlos():
    e, v = neuer_verlauf()
    v.rueckgaengig()
    v.wiederholen()
    assert e == Einstellungen()


def test_gleicher_wert_macht_keinen_schritt():
    e, v = neuer_verlauf()
    v.aendern("licht.hoehe", 30)
    assert not v.kann_rueckgaengig


def test_ungueltiger_wert_aendert_nichts_und_macht_keinen_schritt():
    e, v = neuer_verlauf()
    with pytest.raises(ValueError):
        v.aendern("bild.look", "gold")
    assert e == Einstellungen() and not v.kann_rueckgaengig


def test_gruppe_ein_drag_ist_ein_schritt():
    e, v = neuer_verlauf()
    v.gruppe_beginnen()
    for wert in range(10, 60, 5):
        v.aendern("licht.hoehe", wert)
    v.gruppe_beenden()
    assert e.licht.hoehe == 55
    v.rueckgaengig()
    assert e.licht.hoehe == 30 and not v.kann_rueckgaengig
    v.wiederholen()
    assert e.licht.hoehe == 55


def test_gruppe_mit_mehreren_feldern_und_kontextmanager():
    e, v = neuer_verlauf()
    with v.gruppe():
        v.aendern("stehend.hauptlicht.az", -50)
        v.aendern("stehend.hauptlicht.abstand", 1.0)
    v.rueckgaengig()
    assert e == Einstellungen()


def test_leere_gruppe_macht_keinen_schritt():
    e, v = neuer_verlauf()
    v.gruppe_beginnen()
    v.aendern("licht.hoehe", 50)
    v.aendern("licht.hoehe", 30)
    v.gruppe_beenden()
    assert not v.kann_rueckgaengig


def test_gruppe_schluessel_fasst_folgende_aenderungen_zusammen():
    e, v = neuer_verlauf()
    for wert in (35, 40, 45):
        v.aendern("licht.hoehe", wert, gruppe="drag-1")
    v.aendern("licht.seite", "right")
    v.aendern("licht.hoehe", 50, gruppe="drag-2")
    v.rueckgaengig()                                                              # drag-2
    v.rueckgaengig()                                                              # Seite
    assert e.licht.hoehe == 45
    v.rueckgaengig()                                                              # drag-1 als ein Schritt
    assert e.licht.hoehe == 30 and not v.kann_rueckgaengig


def test_gruppe_schluessel_verschmilzt_nicht_ueber_rueckgaengig_hinweg():
    e, v = neuer_verlauf()
    v.aendern("licht.hoehe", 40, gruppe="k")
    v.aendern("licht.seite", "right")
    v.rueckgaengig()                                                              # Seite zurück
    v.aendern("licht.hoehe", 50, gruppe="k")                                      # neuer Schritt, nicht in den alten
    v.rueckgaengig()
    assert e.licht.hoehe == 40
    v.rueckgaengig()
    assert e.licht.hoehe == 30


def test_gruppe_schluessel_verschmilzt_nicht_ueber_gruppenende_hinweg():
    e, v = neuer_verlauf()
    v.aendern("licht.hoehe", 40, gruppe="k")
    v.gruppe_beenden()                                                            # Drag zu Ende (auch ohne offene Gruppe)
    v.aendern("licht.hoehe", 50, gruppe="k")
    v.rueckgaengig()
    assert e.licht.hoehe == 40


def test_gruppe_schluessel_aenderung_ohne_wirkung_unterbricht_nicht():
    e, v = neuer_verlauf()
    v.aendern("licht.hoehe", 40, gruppe="k")
    v.aendern("licht.hoehe", 40, gruppe="k")                                      # gleicher Wert: kein Schritt
    v.aendern("licht.hoehe", 45, gruppe="k")
    v.rueckgaengig()
    assert e.licht.hoehe == 30


def test_verschachtelte_gruppen_zaehlen_als_eine():
    e, v = neuer_verlauf()
    v.gruppe_beginnen()
    v.gruppe_beginnen()
    v.aendern("licht.hoehe", 40)
    v.gruppe_beenden()
    v.aendern("licht.seite", "right")
    v.gruppe_beenden()
    v.rueckgaengig()
    assert e == Einstellungen()


def test_beobachter_wird_bei_jeder_aenderung_gerufen():
    e, v = neuer_verlauf()
    n = []
    v.bei_aenderung(lambda: n.append(1))
    v.aendern("licht.hoehe", 40)
    v.rueckgaengig()
    v.wiederholen()
    assert len(n) == 3
    v.aendern("licht.hoehe", 40)                                                  # gleicher Wert: kein Aufruf
    assert len(n) == 3


def test_abweichungen_sind_rueckgaengig_machbar():
    e, v = neuer_verlauf()
    v.aendern("seiten.woelbung_mm", 9.0, bogen=3)
    assert e.fuer_bogen(3).seiten.woelbung_mm == 9.0
    v.rueckgaengig()
    assert e.abweichungen == {}
    v.wiederholen()
    v.abweichung_entfernen(3, "seiten.woelbung_mm")
    assert e.abweichungen == {}
    v.rueckgaengig()
    assert e.abweichungen_von(3) == {"seiten.woelbung_mm": 9.0}


def test_auf_alle_anwenden_ist_ein_schritt_und_rueckgaengig():
    e, v = neuer_verlauf()
    v.aendern("seiten.woelbung_mm", 9.0, bogen=3)
    v.aendern("licht.hoehe", 50, bogen=5)
    v.auf_alle_anwenden(3)
    assert e.seiten.woelbung_mm == 9.0 and e.abweichungen == {}
    v.rueckgaengig()
    assert e.seiten.woelbung_mm == 4.0
    assert e.abweichungen_von(3) == {"seiten.woelbung_mm": 9.0} and e.abweichungen_von(5) == {"licht.hoehe": 50}


def test_aendern_mit_vielen_werten_als_ein_schritt_wie_ein_rezept():
    e, v = neuer_verlauf()
    with v.gruppe():
        for pfad, wert in (("bild.look", "haptisch"), ("bild.hintergrund", "white"), ("licht.hoehe", 20)):
            v.aendern(pfad, wert)
    v.rueckgaengig()
    assert e == Einstellungen()


def test_verlauf_begrenzt_und_aeltester_faellt_weg():
    e = Einstellungen()
    v = Verlauf(e, grenze=3)
    for wert in (31, 32, 33, 34, 35):
        v.aendern("licht.hoehe", wert)
    for _ in range(10):
        v.rueckgaengig()
    assert e.licht.hoehe == 32


def test_ersetzen_ist_ein_schritt():
    e, v = neuer_verlauf()
    neu = _veraendert()
    v.ersetzen(neu)
    assert e == neu
    v.rueckgaengig()
    assert e == Einstellungen()


def _cli_stehend(monkeypatch, tmp_path, testbuch_pdf, *args):
    seen = {}
    monkeypatch.setattr(cli, "render", lambda book, idx, out, **kw: seen.update(kw) or out)
    monkeypatch.setattr(sys, "argv", ["bindify", testbuch_pdf, "-o", str(tmp_path / "x.png"), *args])
    cli.main()
    return seen


def test_cli_titel_stehend_wie_stehend_ansicht(monkeypatch, tmp_path, testbuch_pdf):
    ref = Einstellungen().als_stehend_optionen(seiten=SEITEN)
    kw = _cli_stehend(monkeypatch, tmp_path, testbuch_pdf, "--titel", "stehend")
    for k in ("cover", "look", "background", "binding", "thread_rows", "thread_color", "imperfection", "seed",
              "margin", "edge_lift", "stand_cam", "stand_lights", "stand_open", "stand_fan"):
        assert kw[k] == ref[k], k


def test_cli_titel_stehend_look_erzwungen_rest_explizit(monkeypatch, tmp_path, testbuch_pdf):
    kw = _cli_stehend(monkeypatch, tmp_path, testbuch_pdf, "--titel", "stehend", "--look", "repro",
                      "--hintergrund", "schwarz", "--bindung", "keine", "--seed", "3", "--buchgroesse", "70")
    assert kw["look"] == "haptisch" and kw["cover"] == "stand"            # Ansicht erzwingt beides
    assert (kw["background"], kw["binding"], kw["seed"]) == ("black", "none", 3)
    assert kw["margin"] == pytest.approx(100 / 70)


def test_alte_bild_abweichungen_werden_verworfen_ohne_absturz():
    """Projekte aus der Zeit, als Bild-Felder je Bogen abweichen durften: Abweichung entfällt, Rest bleibt."""
    e = Einstellungen()
    e.aus_dict({"version": 1, "werte": {"bild.hintergrund": "white"},
                "abweichungen": {"3": {"bild.hintergrund": "black", "bild.look": "haptisch", "licht.hoehe": 44}}})
    assert e.bild.hintergrund == "white" and e.bild.look == "repro"
    assert e.abweichungen == {3: {"licht.hoehe": 44}}
    assert e.als_render_optionen(bogen=3, seiten=SEITEN)["background"] == "white"


def test_gespeichertes_seidenmatt_wird_matt():
    """„seidenmatt“ entfiel (wirkte nur milchig): Projekte, Rezepte und Abweichungen mit dem alten Wert laden als matt."""
    e = Einstellungen()
    e.setzen("papier.oberflaeche", "glänzend")
    e.setzen("papier.oberflaeche", "seidenmatt")
    assert e.papier.oberflaeche == "matt"
    n = Einstellungen()
    n.aus_dict({"werte": {"papier.oberflaeche": "seidenmatt"}})
    assert n.papier.oberflaeche == "matt"


def test_luefter_grenze_0_bis_100_nicht_im_bild():
    e = Einstellungen()
    assert e.export.luefter_grenze == 70 and e.gesperrt("export.luefter_grenze") is None
    e.setzen("export.luefter_grenze", 100)
    assert e.export.luefter_grenze == 100
    e.setzen("export.luefter_grenze", 0)
    assert e.export.luefter_grenze == 0
    assert "luefter_grenze" not in str(e.als_render_optionen(0))      # nur Rechenlast, nie das Bild


def test_cli_luefter_grenze_ausserhalb_bricht_ab():
    r = subprocess.run([sys.executable, "-m", "bindify", "x.pdf", "--tempo", "leise", "--luefter-grenze", "101"],
                       capture_output=True, text=True, cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    assert r.returncode == 2 and "--luefter-grenze" in r.stderr


def test_regler_abbildung_grenze_ueber_ganze_breite():
    from bindify.einstellungen import grenze_zu_regler, regler_grenzen, regler_zu_grenze
    assert [n for n, _, _ in regler_grenzen()] == ["leise", "normal", "schnell"]       # nur Orientierung
    assert regler_grenzen()[-1][2] == pytest.approx(1.0)
    assert [regler_zu_grenze(p) for p in (0.0, 0.354, 0.5, 1.0, -1, 2)] == [0, 35, 50, 100, 0, 100]
    for g in (0, 17, 35, 70, 100):
        assert regler_zu_grenze(grenze_zu_regler(g)) == g
