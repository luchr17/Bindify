"""Ansicht Stehend (S8): Ziehen im Grundriss und in der Seitenansicht, Grenzen, Rückgängig, Auto-Abstand, Aufträge.
Alles offscreen, ohne Render-Dienst (kein Blender): die Auto-Vorschau ist aus, ``kein_dienst`` schlägt sonst an."""
import math

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from bindify_qt import stil
from bindify_qt.ansicht_stehend import StehendAnsicht, pfad_von
from bindify_qt.hauptfenster import Hauptfenster
from tests.qt.screenshots import FakeBuch, kein_dienst


@pytest.fixture
def fenster(qtbot):
    f = Hauptfenster(ansichten=[StehendAnsicht], buch_lader=FakeBuch, dienst_fabrik=kein_dienst)
    f.aktion_auto_vorschau.setChecked(False)
    qtbot.addWidget(f)
    f.resize(1200, 800)
    f.show()
    QApplication.processEvents()
    return f


@pytest.fixture
def ansicht(fenster):
    return fenster.ansichten["stehend"]


def ziehen(ansicht, art, name, ziel, schritte=4):
    """Echter Mausweg: drückt auf das Symbol, zieht in Schritten nach ``ziel`` (Szenenkoordinate), lässt los."""
    ans = ansicht.plan_ansicht if art == "plan" else ansicht.seite_ansicht
    vp = ans.viewport()
    start = ans.mapFromScene(ansicht.symbol_position(name, art))
    ende = ans.mapFromScene(ziel)
    QTest.mousePress(vp, Qt.LeftButton, Qt.NoModifier, start)
    for k in range(1, schritte + 1):
        p = QPoint(round(start.x() + (ende.x() - start.x()) * k / schritte),
                   round(start.y() + (ende.y() - start.y()) * k / schritte))
        QTest.mouseMove(vp, p)
        QApplication.processEvents()
    QTest.mouseRelease(vp, Qt.LeftButton, Qt.NoModifier, ende)
    QApplication.processEvents()


def szene_punkt(ansicht, art, az, el, dist):
    return ansicht.plan_punkt(az, el, dist) if art == "plan" else ansicht.seiten_punkt(el, dist)


def test_hauptfenster_findet_die_ansicht_statt_des_platzhalters(qtbot):
    f = Hauptfenster(buch_lader=FakeBuch, dienst_fabrik=kein_dienst)
    qtbot.addWidget(f)
    assert isinstance(f.ansichten["stehend"], StehendAnsicht)


def test_symbole_stehen_dort_wo_das_modell_es_sagt(ansicht):
    for art in ("plan", "seite"):
        for name, az, el, dist, _ in ansicht.symbol_werte():
            p = ansicht.symbole[art][name].pos()
            soll = szene_punkt(ansicht, art, az, el, dist)
            assert (p - soll).manhattanLength() < 0.01, (art, name)


def test_grundriss_ziehen_aendert_azimut_und_abstand(fenster, ansicht):
    e = fenster.einst.stehend.hauptlicht
    el = e.el
    ziehen(ansicht, "plan", "Hauptlicht", szene_punkt(ansicht, "plan", 70.0, el, 1.0))
    assert e.az == pytest.approx(70.0, abs=1.0)
    assert e.abstand == pytest.approx(1.0, abs=0.05)
    assert e.el == el, "der Grundriss ändert die Höhe nicht"


def test_seitenansicht_ziehen_aendert_hoehe_und_abstand(fenster, ansicht):
    e = fenster.einst.stehend.aufhellung
    az = e.az
    ziehen(ansicht, "seite", "Aufhellung", szene_punkt(ansicht, "seite", az, 60.0, 1.2))
    assert e.el == pytest.approx(60.0, abs=1.0)
    assert e.abstand == pytest.approx(1.2, abs=0.05)
    assert e.az == az, "die Seitenansicht ändert den Azimut nicht"


def test_ziehen_ueber_die_grenzen_wird_begrenzt(fenster, ansicht):
    e = fenster.einst.stehend.gegenlicht
    ziehen(ansicht, "seite", "Gegenlicht", ansicht.seiten_punkt(89.0, 0.5))
    assert e.el <= 85.0
    # weit über den Rand des Grundrisses hinaus: Abstand höchstens 2,5 m, Azimut bleibt -180..180
    ziehen(ansicht, "plan", "Gegenlicht", ansicht.plan_punkt(-150.0, e.el, 9.0))
    assert e.abstand <= 2.5 + 1e-9 and -180.0 <= e.az <= 180.0
    ziehen(ansicht, "seite", "Gegenlicht", ansicht.seiten_punkt(-20.0, 1.0))
    assert e.el >= 5.0


def test_hoehe_wird_unabhaengig_von_der_zeichnung_begrenzt(fenster, ansicht):
    """Direkter Weg ohne Maus: auch ein Punkt tief unter dem Boden ergibt höchstens 5° bzw. 85°."""
    from PySide6.QtCore import QPointF
    ansicht.zug_beginnen("Hauptlicht")
    ansicht.zug_bewegt("seite", QPointF(100, 1000))
    assert fenster.einst.stehend.hauptlicht.el == 5.0
    ansicht.zug_bewegt("seite", QPointF(35, -1000))
    assert fenster.einst.stehend.hauptlicht.el == 85.0
    ansicht.zug_beenden()


def test_ein_zug_ist_genau_ein_rueckgaengig_schritt(fenster, ansicht):
    e = fenster.einst.stehend.kamera
    vorher = (e.az, e.el, e.abstand)
    ziehen(ansicht, "plan", "Kamera", ansicht.plan_punkt(-60.0, e.el, 1.4), schritte=8)
    assert e.az != vorher[0]
    assert len(fenster.verlauf._rueck) == 1
    fenster.verlauf.rueckgaengig()
    assert (e.az, e.el, e.abstand) == vorher
    assert not fenster.verlauf.kann_rueckgaengig
    for name, az, el, dist, _ in ansicht.symbol_werte():          # Szene folgt dem Rückgängig
        assert (ansicht.symbole["plan"][name].pos() - szene_punkt(ansicht, "plan", az, el, dist)).manhattanLength() < 0.01
    fenster.verlauf.wiederholen()
    assert e.az != vorher[0]


def test_zwei_zuege_sind_zwei_schritte(fenster, ansicht):
    ziehen(ansicht, "plan", "Hauptlicht", ansicht.plan_punkt(10.0, 35.0, 1.4))
    ziehen(ansicht, "seite", "Hauptlicht", ansicht.seiten_punkt(50.0, 1.4))
    assert len(fenster.verlauf._rueck) == 2


def test_waehrend_des_ziehens_keine_vorschau_erst_beim_loslassen(fenster, ansicht, tmp_path):
    pdf = tmp_path / "b.pdf"
    pdf.write_bytes(b"%PDF-1.4")
    fenster.pdf_laden(str(pdf))
    gestartet = []
    ansicht.auftraege = lambda art: gestartet.append(fenster._ziehen)       # None: kein Dienst, nur mitzählen
    fenster.aktion_auto_vorschau.setChecked(True)                           # wieder an: rechnet sofort einmal (LOW-22)
    gestartet.clear()
    ansicht.zug_beginnen("Hauptlicht")
    from PySide6.QtCore import QPointF
    ansicht.zug_bewegt("plan", QPointF(40, 40))
    assert fenster._ziehen == 1
    ansicht.zug_beenden()
    assert gestartet == [0], "Vorschau wird genau einmal angefragt, nach dem Loslassen"


def test_kamera_mit_auto_abstand_aendert_nur_azimut_im_grundriss(fenster, ansicht):
    k = fenster.einst.stehend.kamera
    assert k.abstand is None
    ziehen(ansicht, "plan", "Kamera", ansicht.plan_punkt(-40.0, k.el, 1.0))
    assert k.abstand is None, "Auto-Abstand bleibt Auto"
    assert k.az == pytest.approx(-40.0, abs=1.5)


def test_doppelklick_schaltet_licht_um_und_ist_ein_schritt(fenster, ansicht):
    assert fenster.einst.stehend.aufhellung.an is True
    ansicht.licht_umschalten("Aufhellung")
    assert fenster.einst.stehend.aufhellung.an is False
    assert not ansicht.symbole["plan"]["Aufhellung"].an
    fenster.verlauf.rueckgaengig()
    assert fenster.einst.stehend.aufhellung.an is True
    ansicht.licht_umschalten("Kamera")                                # die Kamera hat kein „an“
    assert not fenster.verlauf.kann_rueckgaengig and not fenster.verlauf._rueck


def test_doppelklick_mit_der_maus_schaltet_licht_um(fenster, ansicht):
    ans = ansicht.plan_ansicht
    pos = ans.mapFromScene(ansicht.symbol_position("Gegenlicht", "plan"))
    QTest.mouseDClick(ans.viewport(), Qt.LeftButton, Qt.NoModifier, pos)
    assert fenster.einst.stehend.gegenlicht.an is False


def test_eingabe_im_inspektor_bewegt_das_symbol(fenster, ansicht):
    fenster.verlauf.aendern("stehend.hauptlicht.az", 120.0)
    p = ansicht.symbole["plan"]["Hauptlicht"].pos()
    e = fenster.einst.stehend.hauptlicht
    assert (p - ansicht.plan_punkt(120.0, e.el, e.abstand)).manhattanLength() < 0.01


def test_pfade_sind_gueltige_modellpfade(fenster):
    for name in ("Kamera", "Hauptlicht", "Aufhellung", "Gegenlicht"):
        fenster.einst.get(pfad_von(name) + ".az")
        fenster.einst.get(pfad_von(name) + ".el")


def test_auftraege_benutzen_die_stehend_optionen(fenster, ansicht, tmp_path):
    assert not ansicht.kann("vorschau") and ansicht.auftraege("vorschau") is None
    pdf = tmp_path / "b.pdf"
    pdf.write_bytes(b"%PDF-1.4")
    fenster.pdf_laden(str(pdf))
    assert ansicht.kann("vorschau") and ansicht.kann("bogen")
    assert not ansicht.kann("markierte") and not ansicht.kann("buch") and ansicht.buch_auftrag() is None
    (a,) = ansicht.auftraege("vorschau")
    assert a.optionen["cover"] == "stand" and a.optionen["pixels"] < 1000
    assert [l["name"] for l in a.optionen["stand_lights"]] == ["Hauptlicht", "Aufhellung", "Gegenlicht"]
    (b,) = ansicht.auftraege("bogen")
    assert b.optionen["pixels"] != a.optionen["pixels"]


def test_inspektor_zeigt_stehend_gruppen_ohne_cover_ansicht(fenster):
    teile = fenster.ansichten["stehend"].inspektor_teile()
    assert "stehend.hauptlicht" in teile and "bogen" not in teile
    assert "cover.ansicht" in fenster.ansichten["stehend"].inspektor_versteckt()


@pytest.mark.parametrize("schema", ["hell", "dunkel"])
def test_zeichnet_in_beiden_schemata(fenster, ansicht, schema):
    app = QApplication.instance()
    stil.anwenden(app, schema)
    ansicht.zeichnen()
    bild = fenster.grab()
    assert not bild.isNull()
    assert ansicht.plan_ansicht.backgroundBrush().color().name() == stil.aktuell().farben.leinwand
    stil.anwenden(app, "hell")


def test_auftrag_nutzt_globale_einstellungen_nicht_bogen_eins(fenster, ansicht, tmp_path):
    """Eine Abweichung von Bogen 1 darf den Stehend-Render nicht verändern; Bild-Felder sind global."""
    pdf = tmp_path / "b.pdf"
    pdf.write_bytes(b"%PDF-1.4")
    fenster.pdf_laden(str(pdf))
    fenster.verlauf.aendern("seiten.woelbung_mm", 9.0, bogen=0)
    fenster.verlauf.aendern("bild.belichtung", 1.0)
    o = ansicht.auftraege("bogen")[0].optionen
    assert o["bow_mm"] == 4.0 and o["exposure"] == 1.0


def test_jeder_buchstabe_hat_eine_erklaerung_wie_im_inspektor(fenster, ansicht):
    from bindify import texte
    from bindify_qt.ansicht_stehend import BUCHSTABE, SYMBOLE
    legende = texte.STEHEND_LEGENDE
    assert sorted(legende) == sorted(BUCHSTABE.values()) and len(set(BUCHSTABE.values())) == len(SYMBOLE)
    beschriftungen = [t.beschriftung for t in texte.EINTRAEGE if t.schluessel.startswith("stehend.")]
    for name in SYMBOLE:
        k = BUCHSTABE[name]
        assert legende[k][0] == name and legende[k][1].startswith(name + ":")      # Tooltip nennt das Feld
        assert any(b.startswith(name) for b in beschriftungen)                    # gleiches Wort im Inspektor
        for art in ("plan", "seite"):
            assert ansicht.symbole[art][name].toolTip() == legende[k][1]
        assert f"{k}</b>&nbsp;{name}" in ansicht.legende.text()
    gezeichnet = {t.text() for szene in (ansicht.plan, ansicht.seite) for t in szene.items()
                  if hasattr(t, "text") and t.text()}
    assert gezeichnet == set(BUCHSTABE.values())                                  # nur erklärte Buchstaben im Bild
