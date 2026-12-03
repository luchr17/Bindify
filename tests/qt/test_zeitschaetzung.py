"""Zeitschätzung im Hauptfenster: Dauer vor dem Rendern im Rendern-Menü, Restzeit mit Uhrzeit beim Rendern."""
import re

import pytest

from bindify.render_dienst import buch_schaetzen, dauer_schaetzen
from tests.qt.test_hauptfenster import _bis, _geladen, dialoge, fenster, rahmen  # noqa: F401

pytestmark = pytest.mark.qt


def _gemessen(fenster, s):
    """Alle Bögen-Renders (Güte Hoch) gelten als gemessen mit ``s`` Sekunden."""
    o = fenster.einst.als_render_optionen(0)
    fenster.dienst.eta[(o["quality"], o["pixels"], o["look"], "normal")] = s


def test_menue_zeigt_geschaetzte_dauer_vor_dem_rendern(fenster, tmp_path):
    _geladen(fenster, tmp_path)
    _gemessen(fenster, 290)
    fenster.schaetzungen_zeigen()
    a = fenster._aktive.buch_auftrag()
    gesamt = buch_schaetzen(fenster.dienst.eta, fenster.buch, a["per_bogen"], a["optionen"])
    assert gesamt == pytest.approx(290 * 3)                         # FakeBuch: Vorderseite, ein Innenbogen, Rückseite
    assert fenster.aktion_rendern["buch"].toolTip().startswith("Ganzes Buch: ca. 14 Min. 30 Sek.\n")
    assert fenster.aktion_rendern["buch"].statusTip().startswith("Ganzes Buch: ca. 14 Min. 30 Sek. – ")
    assert fenster.aktion_rendern["bogen"].toolTip().startswith("Dieser Bogen: ca. 4 Min. 50 Sek.")
    assert fenster.rendern_knopf.menu().toolTipsVisible()


def test_menue_ohne_buch_zeigt_keine_schaetzung(fenster):
    fenster.schaetzungen_zeigen()
    assert "ca." not in fenster.aktion_rendern["buch"].toolTip()


def test_schaetzung_markierte_ist_summe(fenster, tmp_path):
    _geladen(fenster, tmp_path)
    _gemessen(fenster, 60)
    fenster.markierungen = {0, 2}
    assert fenster.schaetzung("markierte") == pytest.approx(
        sum(dauer_schaetzen(fenster.dienst.eta, x.optionen) for x in fenster._aktive.auftraege("markierte")))
    assert fenster.schaetzung("markierte") == pytest.approx(120)


def test_fortschritt_zeigt_rest_und_uhrzeit(fenster, rahmen, dialoge, tmp_path):
    _geladen(fenster, tmp_path, rahmen)
    rahmen.blockieren = True
    dialoge.ziel = str(tmp_path / "x.png")
    fenster.rendern("bogen")
    _bis(lambda: rahmen.laufend)
    fenster._bei_fortschritt(fenster._export_ticket, 0.25, 730)
    assert re.fullmatch(r"Rendert … 25 %  ·  noch 12 Min\. 10 Sek\. · fertig ca\. \d\d:\d\d", fenster.statuszeile.text())
    fenster.abbrechen()
    _bis(lambda: not fenster._export_laeuft)
