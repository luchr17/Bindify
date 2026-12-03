"""Lüfterregler im Hauptfenster: stufenlose Lüftergrenze in der Werkzeugleiste, Blender immer mit allen Kernen,
Verlauf, kein Neurendern, laufender Export, Live-Drehzahl."""
import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest

import plattform
from bindify_qt.hauptfenster import OBERFLAECHE_TEMPO
from tests.qt.test_hauptfenster import _bis, _geladen, fenster, rahmen, dialoge  # noqa: F401


@pytest.fixture(autouse=True)
def tempo_zuruecksetzen():
    plattform.LUEFTER_ZULETZT = None            # keine Messung aus anderen Tests in der Anzeige
    yield
    plattform.tempo_setzen("normal")
    plattform.luefter_grenze_setzen(100)


def _klick(fenster, pos):
    r = fenster.tempo_regler
    r.resize(300, r.HOEHE)
    QTest.mouseClick(r, Qt.LeftButton, Qt.NoModifier, QPoint(round(r.x_bei(pos)), r.HOEHE // 2))


def test_regler_zeigt_orientierung_und_grenze(fenster):
    r = fenster.tempo_regler
    assert [b[1] for b in r.bereiche] == ["Leise", "Normal", "Schnell"]
    assert r.titel == "Lüfter" and r.wert_text == "70 %" and r.marke is None
    assert r.position() == pytest.approx(0.70)
    assert r.toolTip()
    assert r.parent() is not fenster.statusBar()        # in der Werkzeugleiste, nicht Statuszeile
    assert "export.tempo" not in fenster.inspektor.felder and "export.luefter_grenze" not in fenster.inspektor.felder


def test_regler_stellt_nur_die_grenze_kerne_bleiben_voll(fenster):
    for pos in (0.25, 0.55, 0.9):
        _klick(fenster, pos)
        g = fenster.einst.export.luefter_grenze
        assert abs(g - pos * 100) <= 1
        assert plattform.LUEFTER_GRENZE == pytest.approx(g / 100)
        assert plattform.TEMPO == OBERFLAECHE_TEMPO == "normal"          # alle Kerne, egal wo der Regler steht
        assert fenster.tempo_regler.wert_text == f"{g} %"
    _klick(fenster, 1.0)
    assert fenster.einst.export.luefter_grenze == 100 and not plattform.takt_aktiv()     # 100 %: keine Grenze
    _klick(fenster, 0.0)
    assert fenster.einst.export.luefter_grenze == 0 and plattform.takt_aktiv()


def test_alte_einstellung_leise_rechnet_trotzdem_mit_allen_kernen(fenster):
    neu = type(fenster.einst)()
    neu.setzen("export.tempo", "leise")
    neu.setzen("export.luefter_grenze", 40)
    fenster.verlauf.ersetzen(neu)
    assert plattform.TEMPO == "normal"
    assert plattform.LUEFTER_GRENZE == pytest.approx(0.40)
    assert fenster.tempo_regler.position() == pytest.approx(0.40)


def test_regler_zug_ist_ein_rueckgaengig_schritt(fenster):
    r = fenster.tempo_regler
    r.resize(300, r.HOEHE)
    y = r.HOEHE // 2
    QTest.mousePress(r, Qt.LeftButton, Qt.NoModifier, QPoint(round(r.x_bei(0.1)), y))
    for pos in (0.2, 0.25, 0.3):
        QTest.mouseMove(r, QPoint(round(r.x_bei(pos)), y))
    QTest.mouseRelease(r, Qt.LeftButton, Qt.NoModifier, QPoint(round(r.x_bei(0.3)), y))
    assert abs(fenster.einst.export.luefter_grenze - 30) <= 1
    fenster.verlauf.rueckgaengig()
    assert fenster.einst.export.luefter_grenze == 70
    assert plattform.LUEFTER_GRENZE == pytest.approx(0.70)
    assert not fenster.verlauf.kann_rueckgaengig


def test_regler_pfeiltasten(fenster):
    QTest.keyClick(fenster.tempo_regler, Qt.Key_Left)
    assert fenster.einst.export.luefter_grenze == 69
    QTest.keyClick(fenster.tempo_regler, Qt.Key_Right, Qt.ShiftModifier)
    assert fenster.einst.export.luefter_grenze == 74


def test_grenze_aendern_rechnet_keine_vorschau_neu(fenster, rahmen, tmp_path):
    _geladen(fenster, tmp_path, rahmen)
    QTest.qWait(150)
    rahmen.aufrufe.clear()
    _klick(fenster, 0.2)
    QTest.qWait(150)
    assert plattform.LUEFTER_GRENZE == pytest.approx(0.20)
    assert rahmen.aufrufe == []
    fenster.verlauf.aendern("licht.hoehe", 20)          # andere Änderung rechnet weiter
    _bis(lambda: len(rahmen.aufrufe) == 1)


def test_regler_bleibt_beim_rendern_bedienbar_und_wirkt_sofort(fenster, rahmen, dialoge, tmp_path):
    _geladen(fenster, tmp_path, rahmen)
    rahmen.blockieren = True
    dialoge.ziel = str(tmp_path / "x.png")
    fenster.rendern("bogen")
    _bis(lambda: rahmen.laufend)
    assert fenster._export_laeuft and fenster.tempo_regler.isEnabled()
    _klick(fenster, 0.15)
    assert plattform.LUEFTER_GRENZE == pytest.approx(0.15)
    assert rahmen.aufrufe[-1][2].get("luefter_grenze") is None     # kein Bild-Parameter
    fenster.abbrechen()
    _bis(lambda: not fenster._export_laeuft)
    assert fenster._vorschau_nachholen is False


def test_drehzahl_neben_der_grenze_live(fenster, monkeypatch):
    monkeypatch.setattr(plattform, "luefter_aktuell", lambda *a, **k: (1650.0, 7826.0))
    fenster._luefter_anzeigen()
    r = fenster.tempo_regler
    assert r.wert_text == "70 %" and r.marke == pytest.approx(1650 / 7826)
    assert "jetzt mit 21 %" in r.toolTip() and "Grenze 70 %" in r.toolTip()
    _klick(fenster, 0.25)
    assert r.wert_text == "25 %" and "Grenze 25 %" in r.toolTip()
    assert fenster._luefter_timer.isActive()


def test_fortschritt_zeigt_wenn_der_luefter_bremst(fenster, rahmen, dialoge, tmp_path, monkeypatch):
    from bindify_qt.hauptfenster import LUEFTER_BREMST
    summe = [100.0]
    monkeypatch.setattr(plattform, "angehalten_s", lambda: summe[0])
    fenster._angehalten_zuletzt = 100.0
    _geladen(fenster, tmp_path, rahmen)
    rahmen.blockieren = True
    dialoge.ziel = str(tmp_path / "x.png")
    fenster.rendern("bogen")
    _bis(lambda: rahmen.laufend)
    fenster._bei_fortschritt(fenster._export_ticket, 0.5, 70)
    assert LUEFTER_BREMST not in fenster.statuszeile.text()
    summe[0] = 106.0                                        # Regler hat 6 s angehalten
    fenster._bei_fortschritt(fenster._export_ticket, 0.6, 60)
    assert fenster.statuszeile.text().endswith(LUEFTER_BREMST)
    fenster.abbrechen()
    _bis(lambda: not fenster._export_laeuft)
