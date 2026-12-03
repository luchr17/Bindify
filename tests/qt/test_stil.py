"""Gestaltung "Apple 2026" (S6b): Stil angewandt, Hell/Dunkel, Kontrast, Mindesthöhe, Screenshots. Offscreen."""
import os

import pytest
from PySide6.QtGui import QImage, QPalette
from PySide6.QtWidgets import (QAbstractSpinBox, QComboBox, QPushButton, QSlider, QToolButton, QWidget)

from tests.qt import screenshots
from bindify_qt import stil

pytestmark = pytest.mark.qt


@pytest.fixture
def app(qapp):
    yield qapp
    qapp.setStyleSheet("")                        # nachfolgende Tests ohne QSS


def test_stil_wird_angewandt(app):
    s = stil.anwenden(app, "hell")
    assert app.styleSheet() == s.qss and "QSlider::handle" in s.qss
    app.setStyleSheet("")                         # mit QSS umhüllt Qt den Stil; darunter liegt Fusion
    assert app.style().name().lower() == "fusion"
    assert app.font().pixelSize() == 13
    assert app.palette().color(QPalette.Window).name() == stil.HELL.fenster


def test_hell_und_dunkel_palette(app):
    hell, dunkel = stil.anwenden(app, "hell"), stil.anwenden(app, "dunkel")
    assert dunkel.dunkel and not hell.dunkel
    assert app.palette().color(QPalette.Window).name() == stil.DUNKEL.fenster
    assert app.palette().color(QPalette.WindowText).name() == stil.DUNKEL.text
    assert stil.leuchtdichte(stil.DUNKEL.fenster) < stil.leuchtdichte(stil.HELL.fenster)
    assert stil.leuchtdichte(stil.DUNKEL.text) > stil.leuchtdichte(stil.DUNKEL.fenster)


def test_system_schema_folgt_der_app(app):
    """Ohne ``schema`` entscheidet ``colorScheme`` des Systems (offscreen: unbekannt = hell)."""
    assert stil.anwenden(app, None).dunkel == (app.styleHints().colorScheme().name == "Dark")


@pytest.mark.parametrize("dunkel", [False, True])
@pytest.mark.parametrize("akzent", ["#007aff", "#ff9500", "#34c759", "#ff2d55", "#af52de", "#a2845e", "#8e8e93"])
def test_kontrast_aller_textfarben(dunkel, akzent):
    s = stil._bauen(dunkel, akzent)
    for name, vorn, hinten in stil.kontrast_paare(s):
        assert stil.kontrast(vorn, hinten) >= 4.5, f"{name} ({vorn} auf {hinten}) bei Akzent {akzent}"


def test_kontrast_rechnung():
    assert stil.kontrast("#000000", "#ffffff") == pytest.approx(21)
    assert stil.kontrast("#777777", "#777777") == pytest.approx(1)


@pytest.mark.parametrize("schema", ["hell", "dunkel"])
def test_bedienelemente_mindestens_24px_hoch(app, schema, qtbot):
    stil.anwenden(app, schema)
    f = screenshots.fenster_bauen(app)
    qtbot.addWidget(f)
    for ab in f.inspektor.abschnitte.values():
        ab.erweitert_knopf.setChecked(True)
    f.inspektor.setze_ansicht(list(f.inspektor.abschnitte), ())
    app.processEvents()
    arten = (QPushButton, QToolButton, QComboBox, QSlider, QAbstractSpinBox, stil.Toggle)
    zu_klein = [(type(w).__name__, w.objectName() or w.text() if hasattr(w, "text") else "", w.height())
                for w in f.findChildren(QWidget) if isinstance(w, arten) and w.isVisibleTo(f) and w.height() < 24]
    assert zu_klein == []


def test_sperrgrund_ist_ein_dezenter_hilfetext(app, qtbot):
    stil.anwenden(app, "hell")
    f = screenshots.fenster_bauen(app)
    qtbot.addWidget(f)
    h = f.inspektor.felder["seiten.kanten"].hinweis
    assert h.objectName() == "Hilfetext" and not h.text().startswith("Gesperrt")
    assert not h.isHidden()


def test_ansichten_sind_ein_segment_statt_reiter(app, qtbot):
    stil.anwenden(app, "hell")
    f = screenshots.fenster_bauen(app)
    qtbot.addWidget(f)
    knoepfe = f.segment.findChildren(QToolButton)
    assert [k.text() for k in knoepfe] == ["Bögen", "Stehend", "Anordnung"]
    assert f.rendern_knopf.objectName() == "Rendern" and f.rendern_knopf.menu() is not None
    knoepfe[1].click()
    assert f.aktive_ansicht.name == "stehend" and knoepfe[1].isChecked() and not knoepfe[0].isChecked()


def test_hell_dunkel_wechsel_faerbt_symbole_neu(app, qtbot):
    stil.anwenden(app, "hell")
    f = screenshots.fenster_bauen(app)
    qtbot.addWidget(f)
    knopf = f.vorschau.zoom_knoepfe[0]
    vorher = knopf.icon().pixmap(16, 16).toImage()
    stil.anwenden(app, "dunkel")
    assert knopf.icon().pixmap(16, 16).toImage() != vorher


@pytest.mark.parametrize("schema", ["hell", "dunkel"])
def test_screenshot(app, schema, tmp_path):
    """Schreibt ``qt_stil_<schema>.png`` (1440×900) nach ``$BINDIFY_SCREENSHOTS`` bzw. ins tmp-Verzeichnis."""
    ziel = os.environ.get("BINDIFY_SCREENSHOTS") or str(tmp_path)
    pfad = screenshots.aufnehmen(schema, os.path.join(ziel, f"qt_stil_{schema}.png"))
    bild = QImage(pfad)
    assert (bild.width(), bild.height()) == (1440, 900)
    farben = {bild.pixel(x, y) for x in range(0, 1440, 37) for y in range(0, 900, 29)}
    assert len(farben) > 20                                    # nicht leer


@pytest.mark.parametrize("schema", ["hell", "dunkel"])
@pytest.mark.parametrize("ansicht", screenshots.ANSICHTEN)
def test_screenshot_aller_ansichten(app, schema, ansicht, tmp_path):
    """Die echten Ansichten (Bögen, Stehend, Anordnung) hell und dunkel, 1440×900, offscreen."""
    pfad = screenshots.aufnehmen(schema, str(tmp_path / f"qt_{ansicht}_{schema}.png"), ansicht)
    bild = QImage(pfad)
    assert (bild.width(), bild.height()) == (1440, 900)
    assert len({bild.pixel(x, y) for x in range(0, 1440, 37) for y in range(0, 900, 29)}) > 20
