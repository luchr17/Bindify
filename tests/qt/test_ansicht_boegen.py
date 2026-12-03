"""Ansicht Bögen (S7): Bogenliste mit Miniaturen, ★, „eigene Einstellungen“, „für alle übernehmen“, Rendern-Menü.
Alles offscreen, Render nur als Fake (kein Blender)."""
import os

import pytest
from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence

from bindify.render_dienst import RenderDienst
from bindify_qt import ansicht_boegen
from bindify_qt.ansicht_boegen import BoegenAnsicht
from bindify_qt.hauptfenster import Hauptfenster
from bindify_qt.widgets import ENDUNGEN

pytestmark = pytest.mark.qt


class FakeBuch:
    def __init__(self, pfad):
        self.path = pfad
        self.pages = [(i, None) for i in range(8)]
        self.spreads = [(None, 1), (2, 3), (4, 5), (6, 7)]

    def spread_images(self, idx, dpi):
        return Image.new("RGB", (40, 60), "white"), Image.new("RGB", (40, 60), "gray")

    def label(self, idx):
        return f"S. {idx * 2} | {idx * 2 + 1}"


class FakeDialoge:
    def __init__(self):
        self.ziel = self.ordner = None

    def dateien_oeffnen(self, parent): return []
    def projekt_oeffnen(self, parent): return None
    def projekt_speichern(self, parent, vorschlag): return None
    def export_waehlen(self, parent, formate, standard, groesse, ziel_mb, art):
        return standard, groesse, ziel_mb                        # „Weiter“ mit den Vorgaben
    def ziel_datei(self, parent, vorschlag, formate, standard):
        if self.ziel is None and self.ordner:                    # Vorschlag im Ordner übernehmen (wie Enter im Dialog)
            return os.path.join(self.ordner, vorschlag + ENDUNGEN[standard])
        return self.ziel
    def farbe(self, parent, aktuell): return None
    def bild(self, parent): return None
    def zeige_im_dateimanager(self, pfad): pass


class Rahmen:
    """Fake-Render: schreibt ein PNG, merkt sich die Aufrufe."""

    def __init__(self):
        self.aufrufe, self.buch_aufrufe = [], []

    def render(self, book, idx, out, **kw):
        self.aufrufe.append((idx, out, kw))
        Image.new("RGB", (80, 60), "red").save(out)

    def anordnung(self, a, out, abbrechen=None, **kw):
        self.render(None, 0, out, **kw)

    def buch(self, book, ziel, **kw):
        self.buch_aufrufe.append((ziel, kw))
        return ziel


@pytest.fixture
def rahmen():
    return Rahmen()


@pytest.fixture
def dialoge():
    return FakeDialoge()


@pytest.fixture
def fenster(qtbot, rahmen, dialoge, tmp_path):
    def fabrik(**r):
        return RenderDienst(rahmen.render, rahmen.anordnung, rahmen.buch, laufend=[], entprellung_s=0,
                            tick_s=0.01, **r)
    f = Hauptfenster(ansichten=[BoegenAnsicht], dienst_fabrik=fabrik, buch_lader=FakeBuch, dialoge=dialoge)
    qtbot.addWidget(f)
    f.aktion_auto_vorschau.setChecked(False)               # nur Tests, die Vorschau wollen, schalten sie ein
    pdf = tmp_path / "Büchlein Ü.pdf"
    pdf.write_bytes(b"%PDF-1.4")
    f.pdf_laden(str(pdf))
    return f


@pytest.fixture
def ansicht(fenster):
    a = fenster.ansichten["boegen"]
    a.miniaturen_laden()
    return a


def _text(ansicht, i):
    return ansicht.liste.item(i).text()


def test_ersetzt_den_platzhalter(fenster):
    assert isinstance(fenster.ansichten["boegen"], BoegenAnsicht)
    assert fenster.ansichten["boegen"].name == "boegen" and fenster.ansichten["boegen"].titel == "Bögen"


def test_liste_zeigt_alle_boegen_mit_miniaturen(ansicht):
    assert ansicht.liste.count() == 4
    assert all(not ansicht.liste.item(i).icon().isNull() for i in range(4))
    assert "Bogen 1" in _text(ansicht, 0) and "S. 2 | 3" in _text(ansicht, 1)
    assert ansicht.liste.currentRow() == 0


def test_zeile_waehlen_setzt_bogen_und_umgekehrt(fenster, ansicht):
    ansicht.liste.setCurrentRow(2)
    assert fenster.bogen == 2
    fenster.bogen_setzen(1)
    assert ansicht.liste.currentRow() == 1
    assert fenster.inspektor.ziel_bogen == 1


def test_neues_pdf_baut_liste_neu(fenster, ansicht, tmp_path):
    fenster.markierungen.add(1)
    pdf = tmp_path / "zwei.pdf"
    pdf.write_bytes(b"%PDF-1.4")
    fenster.pdf_laden(str(pdf))
    assert ansicht.liste.count() == 4 and ansicht.liste.currentRow() == 0
    assert "★" not in _text(ansicht, 1)


def test_leertaste_markiert_nur_mit_fokus_in_der_liste(fenster, ansicht, qtbot):
    ansicht.liste.setCurrentRow(1)
    qtbot.keyClick(ansicht.liste, Qt.Key_Space)
    assert fenster.markierungen == {1} and "★" in _text(ansicht, 1)
    qtbot.keyClick(ansicht.liste, Qt.Key_Space)
    assert fenster.markierungen == set() and "★" not in _text(ansicht, 1)
    qtbot.keyClick(fenster.vorschau, Qt.Key_Space)         # anderswo bewirkt die Leertaste nichts
    qtbot.keyClick(fenster.inspektor, Qt.Key_Space)
    assert fenster.markierungen == set()
    leer = QKeySequence(Qt.Key_Space)
    assert all(leer not in a.shortcuts() for a in fenster.actions()), "kein fensterweites Leertasten-Kürzel"


def test_stern_knopf_zeigt_zustand_und_schaltet_markierte_im_menue(fenster, ansicht):
    ansicht.liste.setCurrentRow(2)
    assert not ansicht.stern_knopf.isChecked()
    assert not fenster.aktion_rendern["markierte"].isEnabled()
    ansicht.stern_knopf.click()
    assert fenster.markierungen == {2} and ansicht.stern_knopf.isChecked()
    assert fenster.aktion_rendern["markierte"].isEnabled()
    ansicht.liste.setCurrentRow(0)
    assert not ansicht.stern_knopf.isChecked()
    ansicht.liste.setCurrentRow(2)
    assert ansicht.stern_knopf.isChecked()
    ansicht.stern_knopf.click()
    assert fenster.markierungen == set() and not fenster.aktion_rendern["markierte"].isEnabled()


def test_eigene_einstellungen_werden_gekennzeichnet(fenster, ansicht):
    assert fenster.aktive_ansicht is ansicht
    fenster.bogen_setzen(1)
    fenster.inspektor.bogen_knopf.click()                                       # „Nur für diesen Bogen“
    fenster.inspektor.felder["seiten.woelbung_mm"].wert_geaendert.emit(9.0)     # wie ein Schieber im Inspektor
    assert fenster.einst.abweichungen == {1: {"seiten.woelbung_mm": 9.0}}
    assert "eigene Einstellungen" in _text(ansicht, 1)
    assert "eigene Einstellungen" not in _text(ansicht, 0)
    assert ansicht.zuruecksetzen_knopf.isEnabled()
    fenster.verlauf.rueckgaengig()
    assert "eigene Einstellungen" not in _text(ansicht, 1)
    assert not ansicht.zuruecksetzen_knopf.isEnabled()


def test_fuer_alle_uebernehmen_ist_ein_schritt_und_rueckgaengig(fenster, ansicht):
    fenster.bogen_setzen(2)
    fenster.verlauf.aendern("seiten.woelbung_mm", 9.0, bogen=2)
    fenster.verlauf.aendern("licht.hoehe", 40.0, bogen=1)
    ansicht.alle_knopf.click()
    assert fenster.einst.seiten.woelbung_mm == 9.0 and fenster.einst.abweichungen == {}
    assert all("eigene Einstellungen" not in _text(ansicht, i) for i in range(4))
    fenster.verlauf.rueckgaengig()
    assert fenster.einst.seiten.woelbung_mm == 4.0
    assert fenster.einst.abweichungen[2] == {"seiten.woelbung_mm": 9.0}
    assert "eigene Einstellungen" in _text(ansicht, 2) and "eigene Einstellungen" in _text(ansicht, 1)


def test_eigene_einstellungen_entfernen(fenster, ansicht):
    fenster.bogen_setzen(1)
    fenster.verlauf.aendern("seiten.woelbung_mm", 9.0, bogen=1)
    ansicht.zuruecksetzen_knopf.click()
    assert fenster.einst.abweichungen == {}
    fenster.verlauf.rueckgaengig()
    assert fenster.einst.abweichungen == {1: {"seiten.woelbung_mm": 9.0}}


def test_knoepfe_ohne_buch_aus(qtbot, dialoge):
    f = Hauptfenster(ansichten=[BoegenAnsicht], dienst_fabrik=lambda **r: None, buch_lader=FakeBuch, dialoge=dialoge)
    qtbot.addWidget(f)
    a = f.ansichten["boegen"]
    assert a.liste.count() == 0
    assert not a.stern_knopf.isEnabled() and not a.alle_knopf.isEnabled()
    assert not a.kann("markierte") and not a.kann("buch")


def test_vorschau_zeigt_pdf_doppelseite_dann_ergebnis(qtbot, rahmen, fenster):
    assert fenster.vorschau.vorher is not None and fenster.vorschau.modus == "vorher"
    v = fenster.vorschau.vorher                                       # Doppelseite im Bildformat des Exports gerahmt
    assert (v.width(), v.height()) == (1500, 1000)
    fenster.aktion_rendern["vorschau"].trigger()
    qtbot.waitUntil(lambda: fenster.vorschau.nachher is not None, timeout=5000)
    assert fenster.vorschau.modus == "nachher" and rahmen.aufrufe[0][2]["quality"] == "Vorschau"
    fenster.vorschau.zeige("vorher")
    assert fenster.vorschau.modus == "vorher"


def test_inspektor_bietet_umblaettern_einleger_hand_einband_je_bogen(fenster, ansicht):
    sichtbar = fenster.inspektor
    for pfad in ("seiten.umblaettern", "seiten.einleger", "seiten.hand", "cover.ansicht", "seiten.aufstellung"):
        assert sichtbar.felder[pfad].isVisibleTo(sichtbar), pfad
    assert fenster.inspektor.ziel_bogen == 0
    # Bogen 2: Einband von außen gilt nur bei Bogen 1
    fenster.bogen_setzen(2)
    assert fenster.einst.gesperrt("cover.ansicht", 2) == "nicht_bogen_1"


def test_pro_bogen_optionen_gehen_in_den_render(qtbot, rahmen, fenster):
    fenster.verlauf.aendern("cover.ansicht", "closed")               # Einband: nur Cover (Bogen 1)
    fenster.verlauf.aendern("seiten.umblaettern", "right", bogen=2)
    fenster.verlauf.aendern("seiten.hand", True, bogen=2)
    fenster.verlauf.aendern("seiten.einleger", True, bogen=2)
    a = fenster.ansichten["boegen"]
    assert a.auftraege("bogen")[0].optionen["cover"] == "closed"
    fenster.bogen_setzen(2)
    o = a.auftraege("vorschau")[0].optionen
    assert (o["cover"], o["turn_side"], o["hand"], o["insert"]) == ("none", "right", True, True)
    fenster.verlauf.aendern("cover.ansicht", "flip")                 # Mitte, umgedreht
    assert a.auftraege("bogen")[0].optionen["cover"] == "none"
    fenster.bogen_setzen(0)
    assert a.auftraege("bogen")[0].optionen["cover"] == "flip"


def test_markierte_rendern_je_bogen_mit_dateiname(qtbot, rahmen, dialoge, fenster, tmp_path):
    fenster.markierungen.update({1, 3})
    fenster.aktionen_aktualisieren()
    ordner = tmp_path / "Ausgabe"
    ordner.mkdir()
    dialoge.ordner = str(ordner)
    fenster.aktion_rendern["markierte"].trigger()
    qtbot.waitUntil(lambda: len(rahmen.aufrufe) == 2, timeout=5000)
    assert sorted(i for i, _o, _k in rahmen.aufrufe) == [1, 3]
    qtbot.waitUntil(lambda: os.path.exists(ordner / "Büchlein Ü_bogen004.png"), timeout=5000)
    assert os.path.exists(ordner / "Büchlein Ü_bogen002.png")


def test_ganzes_buch_ueber_das_menue(qtbot, rahmen, dialoge, fenster, tmp_path):
    fenster.verlauf.aendern("seiten.hand", False)
    fenster.verlauf.aendern("seiten.umblaettern", "left", bogen=1)
    dialoge.ordner = str(tmp_path)
    assert fenster.aktion_rendern["buch"].isEnabled()
    fenster.aktion_rendern["buch"].trigger()
    qtbot.waitUntil(lambda: bool(rahmen.buch_aufrufe), timeout=5000)
    kw = rahmen.buch_aufrufe[0][1]
    assert sorted(kw["per_bogen"]) == [0, 1, 2, 3] and kw["per_bogen"][1]["turn_side"] == "left"
    assert kw["per_bogen"][0]["turn_side"] == "none"


def test_miniaturen_fehler_stoert_nicht(qtbot, dialoge):
    class Kaputt(FakeBuch):
        def spread_images(self, idx, dpi):
            if idx == 1:
                raise RuntimeError("kaputte Seite")
            return super().spread_images(idx, dpi)
    f = Hauptfenster(ansichten=[BoegenAnsicht], dienst_fabrik=lambda **r: None, buch_lader=Kaputt, dialoge=dialoge)
    qtbot.addWidget(f)
    f.aktion_auto_vorschau.setChecked(False)
    f.pdf_laden("x.pdf")
    f.ansichten["boegen"].miniaturen_laden()
    assert f.ansichten["boegen"].liste.item(1).icon().isNull()
    assert not f.ansichten["boegen"].liste.item(2).icon().isNull()


def test_miniaturen_kommen_ohne_blockieren_nach_der_reihe(fenster, qtbot):
    a = fenster.ansichten["boegen"]
    qtbot.waitUntil(lambda: all(not a.liste.item(i).icon().isNull() for i in range(4)), timeout=5000)


def test_modul_hat_keinen_blender_import():
    assert "bindify.cli" not in open(ansicht_boegen.__file__, encoding="utf-8").read()


def test_bild_einstellung_im_inspektor_gilt_fuer_alle_boegen(fenster):
    """Hintergrund bei Bogen 4 weiß, Bogen wechseln: bleibt weiß (kein Abweichungs-Eintrag)."""
    fenster.bogen_setzen(3)
    w = fenster.inspektor.felder["bild.hintergrund"]
    w.eingabe.setCurrentIndex(w.eingabe.findData("white"))
    assert fenster.einst.abweichungen == {} and fenster.einst.bild.hintergrund == "white"
    fenster.bogen_setzen(0)
    assert fenster.inspektor.felder["bild.hintergrund"].eingabe.currentData() == "white"
    assert fenster.ansichten["boegen"].auftraege("vorschau")[0].optionen["background"] == "white"


def test_ganzes_buch_nimmt_bogenwerte_je_bogen_und_bild_global(qtbot, rahmen, dialoge, fenster, tmp_path):
    fenster.verlauf.aendern("kamera.neigung", 30.0, bogen=2)
    fenster.verlauf.aendern("bild.hintergrund", "white")
    dialoge.ordner = str(tmp_path)
    fenster.aktion_rendern["buch"].trigger()
    qtbot.waitUntil(lambda: bool(rahmen.buch_aufrufe), timeout=5000)
    kw = rahmen.buch_aufrufe[0][1]
    wirksam = {i: {**kw["per_bogen"][i], **kw} for i in range(4)}      # wie render_buch: Optionen gewinnen
    assert wirksam[2]["cam_tilt"] == 30.0 and wirksam[0]["cam_tilt"] == 55.0
    assert all(w["background"] == "white" for w in wirksam.values())


def test_ganzes_buch_dateien_heissen_nach_dem_pdf(qtbot, rahmen, dialoge, fenster, tmp_path):
    dialoge.ordner = str(tmp_path)
    fenster.aktion_rendern["buch"].trigger()
    qtbot.waitUntil(lambda: bool(rahmen.buch_aufrufe), timeout=5000)
    assert rahmen.buch_aufrufe[0][1]["prefix"] == "Büchlein Ü_Bogen"


def test_markierte_ueberschreiben_vorhandene_dateien_nicht(qtbot, rahmen, dialoge, fenster, tmp_path):
    fenster.markierungen.add(1)
    fenster.aktionen_aktualisieren()
    (tmp_path / "Büchlein Ü_bogen002.png").write_bytes(b"alt")
    dialoge.ordner = str(tmp_path)
    fenster.aktion_rendern["markierte"].trigger()
    qtbot.waitUntil(lambda: os.path.exists(tmp_path / "Büchlein Ü_bogen002_2.png"), timeout=5000)
    assert (tmp_path / "Büchlein Ü_bogen002.png").read_bytes() == b"alt"
