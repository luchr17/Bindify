"""Bugfixes v1.1.1 (Qt-Teil): Bildfolgen-Pfade, Anordnung, Lebenszyklus und Dialoge. Offscreen, Fake-Render."""
import json
import os

import pytest
from PIL import Image
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication

from bindify import projekt as projektdatei
from bindify.buch import TRENNER, quelle_name
from bindify_qt.ansicht_anordnung import AnordnungAnsicht
from bindify_qt.hauptfenster import Hauptfenster
from bindify_qt.merker import Merker
from bindify_qt.widgets import Dialoge
from tests.qt.test_ansicht_anordnung import MASSE, BuchMitCover
from tests.qt.test_hauptfenster import FakeDialoge, _bis, _geladen, dialoge, fenster, rahmen  # noqa: F401

pytestmark = pytest.mark.qt


def bilder(ordner, *namen):
    ordner.mkdir(parents=True, exist_ok=True)
    pfade = []
    for n in namen:
        p = ordner / n
        Image.new("RGB", (20, 30), "white").save(p)
        pfade.append(str(p))
    return pfade


class ZaehlDienst:
    """Render-Dienst ohne Render: zählt Vorschauen und Abbrüche."""
    def __init__(self):
        self.vorschauen, self.abbrueche, self.auftraege = 0, 0, []

    def vorschau(self, auftrag):
        self.auftraege.append(auftrag)
        self.vorschauen += 1
        return self.vorschauen

    def abbrechen(self):
        self.abbrueche += 1

    def schliessen(self):
        pass


@pytest.fixture
def af(qtbot):
    """Hauptfenster mit allen Ansichten, Anordnung ohne PDF-Lader (feste Maße)."""
    dienst = ZaehlDienst()
    f = Hauptfenster(dienst_fabrik=lambda **r: dienst, buch_lader=BuchMitCover, dialoge=FakeDialoge())
    qtbot.addWidget(f)
    f.ansichten["anordnung"].masse_fn = lambda pdf, einst: dict(MASSE)
    f.zaehl_dienst = dienst
    return f


def alte_anordnung(f, tmp_path, faden="#00ff00"):
    """Alte ``*.bindify.json`` mit einer Broschüre, deren gespeicherte Fadenfarbe nicht der aktuellen Einstellung
    entspricht und der ``oberflaeche`` fehlt."""
    import anordnung as alt
    pdf = tmp_path / "a.pdf"
    pdf.write_bytes(b"%PDF-1.4")
    a = f.ansichten["anordnung"]
    a.buch_hinzufuegen(str(pdf))
    daten = a.modell.exportieren()
    daten.pop("global", None)
    e = daten["buecher"][0]["einstellungen"]
    e["thread_color"] = faden
    e.pop("oberflaeche", None)
    datei = tmp_path / "Alt.bindify.json"
    alt.speichern(daten, str(datei))
    f.verlauf.rueckgaengig()                               # die Broschüre gehört nur in die Datei
    assert a.modell.buecher == []
    return str(datei)


# ------------------------------------------------------------------ 2: Projekt speichern mit Bildfolge
def test_projekt_speichern_schlaegt_ordner_der_bildfolge_vor(fenster, tmp_path):
    p = bilder(tmp_path / "scans", "1.png", "2.png")
    fenster.pdfs_ablegen(p)
    assert fenster.pdf == TRENNER.join(p)
    gesehen = []
    fenster.dialoge.projekt_speichern = lambda parent, vorschlag: gesehen.append(vorschlag)
    fenster.projekt_speichern()
    assert gesehen == [os.path.join(str(tmp_path / "scans"), "1.bindify")]


# ------------------------------------------------------------------ 4: Bildfolgen in Merker, app, Statuszeile
def test_merker_macht_jeden_pfad_der_bildfolge_absolut(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    bilder(tmp_path, "a.png", "b.png")
    m = Merker()
    m.zuletzt_merken("a.png" + TRENNER + "b.png")
    soll = TRENNER.join(os.path.abspath(n) for n in ("a.png", "b.png"))
    assert m._liste() == [soll]
    m.zuletzt_merken(soll)                                  # dieselbe Bildfolge absolut: kein zweiter Eintrag
    assert m._liste() == [soll]


def test_mehrere_bilder_aus_dem_system_werden_eine_bildfolge(fenster, tmp_path):
    p = bilder(tmp_path, "10.png", "2.png")
    fenster.dateien_oeffnen(p)
    assert fenster.pdf == TRENNER.join(reversed(p)), "eine Quelle, natürlich sortiert (2 vor 10)"


def test_projekt_aus_dem_system_geht_vor(fenster, tmp_path):
    pfad = str(tmp_path / "p.bindify")
    projektdatei.speichern(projektdatei.Projekt(), pfad)
    geladen = []
    fenster.projekt_laden = lambda p: geladen.append(p)
    fenster.dateien_oeffnen(bilder(tmp_path, "a.png") + [pfad])
    assert geladen == [pfad] and fenster.pdf is None


def test_dateioeffner_sammelt_einzelne_dateiereignisse(qtbot):
    from bindify_qt.app import DateiOeffner

    class Fake:
        def __init__(self):
            self.aufrufe = []

        def dateien_oeffnen(self, pfade):
            self.aufrufe.append(list(pfade))

    app = QApplication.instance()
    o = DateiOeffner(app)
    try:
        f = Fake()
        o.oeffnen("vor.png")                               # vor dem Fenster (Start per Doppelklick)
        o.fenster_setzen(f)
        assert f.aufrufe == [["vor.png"]]
        o.oeffnen("a.png")                                 # macOS meldet jede Datei einzeln
        o.oeffnen("b.png")
        qtbot.waitUntil(lambda: len(f.aufrufe) == 2, timeout=2000)
        assert f.aufrufe[1] == ["a.png", "b.png"]
    finally:
        app.removeEventFilter(o)
        o.setParent(None)


def test_fehlende_bildfolge_im_projekt_zeigt_den_namen(fenster, tmp_path):
    folge = TRENNER.join(str(tmp_path / "weg" / n) for n in ("1.png", "2.png"))
    pfad = str(tmp_path / "p.bindify")
    projektdatei.speichern(projektdatei.Projekt(pdf=folge), pfad)
    fenster.projekt_laden(pfad)
    text = fenster.statuszeile.text()
    assert quelle_name(folge) in text and "\n" not in text


# ------------------------------------------------------------------ 5: Anordnung
def test_klappenseite_in_der_anordnung_versteckt(af):
    assert "cover.klappen_seite" in af.ansichten["anordnung"].inspektor_versteckt()


def test_alte_anordnung_behaelt_gespeicherte_werte_bis_zur_aenderung(af, tmp_path):
    datei = alte_anordnung(af, tmp_path)
    af.projekt_laden(datei)
    a = af.ansichten["anordnung"]
    e = a.render_daten()["buecher"][0]["einstellungen"]
    assert e["thread_color"] == "#00ff00", "gespeicherter Wert der alten Datei bleibt"
    assert e["oberflaeche"] == a._buch_einstellungen()["oberflaeche"], "fehlender Wert kommt aus den Einstellungen"
    af.verlauf.aendern("bindung.fadenfarbe", "#abcdef")
    assert a.render_daten()["buecher"][0]["einstellungen"]["thread_color"] == "#abcdef", "Änderung gilt für alle"


def test_alte_anordnung_erste_vorschau_in_der_anordnung_mit_gespeicherten_werten(af, tmp_path):
    datei = alte_anordnung(af, tmp_path)
    af.ansicht_waehlen("anordnung")
    af.zaehl_dienst.auftraege.clear()
    af.projekt_laden(datei)
    (auftrag,) = af.zaehl_dienst.auftraege
    assert auftrag.anordnung["buecher"][0]["einstellungen"]["thread_color"] == "#00ff00"


def test_pdf_format_beim_wechsel_in_die_anordnung_bleibt_still(af, tmp_path):
    """PDF als zuletzt gewähltes Format: die Anordnung bietet es im Dialog nicht an, stellt aber nichts still um."""
    p = tmp_path / "a.pdf"
    p.write_bytes(b"%PDF-1.4")
    af.pdf_laden(str(p))
    af.verlauf.aendern("export.dateiformat", "PDF")
    af.ansicht_waehlen("anordnung")                        # übernimmt das PDF als Broschüre
    assert af.einst.export.dateiformat == "PDF" and "PDF gibt es nur" not in af.statuszeile.text()
    assert len(af.ansichten["anordnung"].modell.buecher) == 1


# ------------------------------------------------------------------ 6: letzte Broschüre entfernt
def test_letzte_broschuere_entfernt_leert_das_nachher_bild(af, tmp_path):
    af.ansicht_waehlen("anordnung")
    a = af.ansichten["anordnung"]
    p = tmp_path / "a.pdf"
    p.write_bytes(b"%PDF-1.4")
    a.buch_hinzufuegen(str(p))
    bild = QImage(10, 10, QImage.Format_RGB32)
    af._nachher["anordnung"] = bild
    af.vorschau.setze_nachher(bild)
    a.waehle(0)
    a.entfernen()
    assert "anordnung" not in af._nachher and af.vorschau.nachher is None


# ------------------------------------------------------------------ 9: Lebenszyklus und Dialoge
def test_buch_entladen_setzt_vorher_und_zielbogen_zurueck(fenster, tmp_path):
    _geladen(fenster, tmp_path)
    fenster.bogen_setzen(2)
    assert fenster._vorher_roh is not None
    pfad = str(tmp_path / "leer.bindify")
    projektdatei.speichern(projektdatei.Projekt(), pfad)
    fenster.projekt_laden(pfad)
    assert fenster.buch is None and fenster._vorher_roh is None
    assert fenster.inspektor.ziel_bogen == fenster.aktive_ansicht.inspektor_bogen()


def test_projekt_laden_in_der_anordnung_bricht_die_vorschau_nicht_ab(af, tmp_path):
    datei = alte_anordnung(af, tmp_path)
    af.projekt_laden(datei)
    assert af.aktive_ansicht.name == "anordnung"
    vorher = af.zaehl_dienst.abbrueche
    af.projekt_laden(datei)
    assert af.zaehl_dienst.abbrueche == vorher, "schon in der Anordnung: kein Ansichtswechsel, kein Abbruch"


def test_dialog_projekt_speichern_relativer_vorschlag_und_startordner(tmp_path, monkeypatch):
    gesehen = []
    ziel = tmp_path / "neu" / "p.bindify"
    monkeypatch.setattr(Dialoge, "_speichern_dialog",
                        staticmethod(lambda parent, titel, start, filter_, endung: gesehen.append(start) or str(ziel)))
    d = Dialoge()
    d.startordner = str(tmp_path)
    assert d.projekt_speichern(None, "Projekt.bindify") == str(ziel)
    assert gesehen == [os.path.join(str(tmp_path), "Projekt.bindify")]
    assert d.startordner == str(tmp_path / "neu")


def test_fenster_pruefen_leert_den_pixmap_speicher(monkeypatch):
    from bindify_qt import __main__ as start, stil
    aufrufe = []
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setattr(stil, "anwenden", lambda app: None)        # Stil der Testsitzung nicht umstellen
    monkeypatch.setattr(stil, "cache_leeren", lambda: aufrufe.append(1))
    start._fenster_pruefen()
    assert aufrufe
