"""Anordnung: Knopf „Alle Seiten …“ (Issue #2) – ein PDF als Übersicht: Cover zugeklappt, Doppelseiten, Rückseite.
Offscreen, ohne Render."""
import pytest
from PIL import Image

from bindify.render_dienst import RenderDienst
from bindify_qt.ansicht_anordnung import AnordnungAnsicht
from bindify_qt.hauptfenster import Hauptfenster
from tests.qt.test_ansicht_anordnung import MASSE, pdf, schritte
from tests.qt.test_hauptfenster import FakeDialoge, Rahmen


class AchtSeiten:
    """Ersatz-Buch mit 8 Buchseiten, Bögen wie ``Book``: (–,1) (2,3) (4,5) (6,7) (8,–)."""
    def __init__(self, pfad):
        self.path = pfad
        self.pages = [(i, None) for i in range(8)]
        seq = [None] + self.pages + [None]
        self.spreads = [(seq[k], seq[k + 1]) for k in range(0, len(seq), 2)]

    def ratio(self, idx):
        return min(0.94, max(0.06, idx / max(1, len(self.spreads) - 1)))

    def spread_images(self, idx, dpi):
        return Image.new("RGB", (40, 60), "white"), Image.new("RGB", (40, 60), "gray")

    def page_image(self, seite, dpi):
        return Image.new("RGB", (30, 45), "orange")


class Dialoge(FakeDialoge):
    def __init__(self):
        super().__init__()
        self.dateien = []

    def dateien_oeffnen(self, parent):
        return list(self.dateien)


@pytest.fixture
def fenster(qtbot):
    rahmen = Rahmen()

    def fabrik(**rueckrufe):
        return RenderDienst(rahmen.render, rahmen.anordnung, rahmen.buch, laufend=rahmen.laufend,
                            entprellung_s=0, tick_s=0.01, **rueckrufe)
    f = Hauptfenster(ansichten=[AnordnungAnsicht], dienst_fabrik=fabrik, buch_lader=AchtSeiten, dialoge=Dialoge())
    qtbot.addWidget(f)
    f.aktion_auto_vorschau.setChecked(False)
    f.ansichten["anordnung"].masse_fn = lambda pdf, einst: dict(MASSE)
    return f


@pytest.fixture
def ansicht(fenster):
    return fenster.ansichten["anordnung"]


FELDER = [("zu", 1), ("offen", 2), ("offen", 3), ("offen", 4), ("hinten", 1)]


def felder(a):
    return [(b["zustand"], b["bogen"]) for b in a.modell.buecher]


def test_knopf_nimmt_geladenes_pdf(fenster, ansicht, tmp_path):
    fenster.pdf = pdf(tmp_path, "buch.pdf")
    assert ansicht.knopf_alle.isEnabled()
    ansicht.knopf_alle.click()
    assert felder(ansicht) == FELDER
    assert {b["pdf"] for b in ansicht.modell.buecher} == {fenster.pdf}
    m = ansicht.modell
    assert m.spalten * m.reihen >= 5 and not m.pruefen()
    assert [b["zelle"] for b in m.buecher] == [(n % m.spalten, n // m.spalten) for n in range(5)]
    assert len(fenster.anordnung["buecher"]) == 5
    assert "5 Felder" in ansicht.hinweis.text()


def test_gewaehlte_broschuere_geht_vor(fenster, ansicht, tmp_path):
    fenster.pdf = pdf(tmp_path, "geladen.pdf")
    ansicht.buch_hinzufuegen(pdf(tmp_path, "gewaehlt.pdf"))
    ansicht.waehle(0)
    ansicht.alle_seiten()
    assert {b["pdf"] for b in ansicht.modell.buecher} == {str(tmp_path / "gewaehlt.pdf")}


def test_ohne_pdf_fragt_der_dateidialog(fenster, ansicht, tmp_path):
    ansicht.alle_seiten()                                  # Dialog abgebrochen: nichts passiert
    assert ansicht.modell.buecher == []
    fenster.dialoge.dateien = [pdf(tmp_path, "neu.pdf")]
    ansicht.alle_seiten()
    assert felder(ansicht) == FELDER


def test_ersetzt_anordnung_in_einem_rueckgaengig_schritt(fenster, ansicht, tmp_path):
    ansicht.buch_hinzufuegen(pdf(tmp_path, "a.pdf"))
    ansicht.buch_hinzufuegen(pdf(tmp_path, "b.pdf"))
    vorher = [b["pdf"] for b in ansicht.modell.buecher]
    n = schritte(fenster)
    assert ansicht.uebersicht(pdf(tmp_path, "buch.pdf"))
    assert schritte(fenster) == n + 1
    fenster.verlauf.rueckgaengig()
    assert [b["pdf"] for b in ansicht.modell.buecher] == vorher
    fenster.verlauf.wiederholen()
    assert felder(ansicht) == FELDER


def test_unlesbares_pdf_meldet_und_aendert_nichts(fenster, ansicht, tmp_path):
    def kaputt(pdf, einst):
        raise ValueError("kaputt")
    ansicht.masse_fn = kaputt
    assert not ansicht.uebersicht(pdf(tmp_path, "x.pdf"))
    assert ansicht.modell.buecher == [] and "kaputt" in ansicht.hinweis.text()


def test_viele_felder_raten_zu_hoeherer_aufloesung(fenster, ansicht, tmp_path, monkeypatch):
    import bindify_qt.ansicht_anordnung as aa
    monkeypatch.setattr(aa, "UEBERSICHT_HINWEIS_AB", 5)
    ansicht.uebersicht(pdf(tmp_path, "buch.pdf"))
    assert "Lange Kante" in ansicht.hinweis.text()


def test_uebersicht_folgt_keinem_neu_geladenen_pdf(fenster, ansicht, tmp_path):
    fenster.pdf = pdf(tmp_path, "a.pdf")
    ansicht.aktiviert()                                    # a.pdf automatisch als Broschüre 1
    ansicht.uebersicht(fenster.pdf)
    fenster.pdf = pdf(tmp_path, "b.pdf")
    ansicht.aktiviert()
    assert {b["pdf"] for b in ansicht.modell.buecher} == {str(tmp_path / "a.pdf")}
