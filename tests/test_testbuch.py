import pymupdf
import pytest

from bindify import cli
from textebene import woerter
from tests.testbuch import erzeuge_druckbogen, erzeuge_testbuch


def test_testbuch_struktur(tmp_path):
    doc = pymupdf.open(erzeuge_testbuch(tmp_path / "t.pdf"))
    assert len(doc) == 24
    assert doc[0].rect.width * 25.4 / 72 == pytest.approx(148, abs=0.1)
    assert doc[0].rect.height * 25.4 / 72 == pytest.approx(210, abs=0.1)
    assert len(doc[6].search_for("Testwort07")) == 1            # Seite 7
    assert "Testbuch" in doc[0].get_text()


def test_testbuch_wird_vom_renderer_gelesen(tmp_path):
    b = cli.Book(erzeuge_testbuch(tmp_path / "t.pdf"))
    assert len(b.pages) == 24 and len(b.spreads) == 13
    assert b.spreads[0] == (None, b.pages[0]) and b.spreads[-1] == (b.pages[23], None)
    assert abs(b.page_w_mm - 148) < 0.2 and abs(b.page_h_mm - 210) < 0.2


def test_druckbogen_variante_liefert_dieselben_woerter(tmp_path):
    b = cli.Book(erzeuge_druckbogen(tmp_path / "d.pdf"))
    assert len(b.pages) == 26 and abs(b.page_w_mm - 148) < 0.5
    rechts = [e for e in b.pages if "Testwort07" in [w[4] for w in woerter(b, e)]]
    assert len(rechts) == 1 and rechts[0][1] == 1                # Wort liegt auf einer rechten Hälfte
