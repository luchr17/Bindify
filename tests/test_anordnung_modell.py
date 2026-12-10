"""Datenmodell der Ansicht „Anordnung“ (``bindify.anordnung_modell``): reine Logik ohne Fenster."""
import copy

import pytest

from bindify import anordnung_modell as ag
from buchgeometrie import anordnung_pruefen

A5 = dict(seite_w_mm=148.0, seite_h_mm=210.0, dicke_mm=10.0, ueberstand_mm=2.0)


def modell(spalten=2, reihen=2, **kw):
    m = ag.Modell(spalten=spalten, reihen=reihen, abstand_mm=40.0, mindestabstand_mm=15.0, **kw)
    return m


def fuelle(m, n):
    return [m.hinzufuegen(f"/x/{i}.pdf", dict(A5), {"bindung": "faden"}) for i in range(n)]


def test_hinzufuegen_belegt_erste_freie_zelle_zeilenweise():
    m = modell()
    assert fuelle(m, 3) == [0, 1, 2]
    assert [b["zelle"] for b in m.buecher] == [(0, 0), (1, 0), (0, 1)]
    assert m.hinzufuegen("/x/3.pdf", dict(A5), {}) == 3
    assert m.hinzufuegen("/x/4.pdf", dict(A5), {}) is None      # Raster voll


def test_rasterbuch_position_und_oeffnung():
    m = modell(zentrieren=False)
    fuelle(m, 1)
    b = m.buecher[0]
    zw, zh = m.zelle()
    assert (zw, zh) == (350.0, 254.0)
    assert b["oeffnung_mm"] == pytest.approx(m.mitte_der_zelle(0, 0))
    assert b["position_mm"] == pytest.approx(b["oeffnung_mm"])        # zu, nicht zentriert: Rücken auf Zellmitte
    m.aendern(zentrieren=True)
    assert b["position_mm"][0] == pytest.approx(b["oeffnung_mm"][0] - (148 + b["ueberstand_mm"]) / 2)      # MED-15: mit Deckelüberstand
    assert b["oeffnung_mm"] == pytest.approx(m.mitte_der_zelle(0, 0))   # Reservierung bleibt


def test_ablegen_auf_belegte_zelle_tauscht():
    m = modell()
    fuelle(m, 2)
    assert m.ablegen_raster(0, (1, 0)) is True
    assert m.buecher[0]["zelle"] == (1, 0) and m.buecher[1]["zelle"] == (0, 0)
    assert anordnung_pruefen(m.buecher, 2, 2, 15.0) == []


def test_ablegen_auf_freie_zelle_und_ausserhalb():
    m = modell()
    fuelle(m, 1)
    assert m.ablegen_raster(0, (1, 1)) is True and m.buecher[0]["zelle"] == (1, 1)
    assert m.ablegen_raster(0, (5, 5)) is False and m.buecher[0]["zelle"] == (1, 1)


def test_frei_verschieben_gueltig_setzt_position_und_oeffnung():
    m = modell(3, 1)
    fuelle(m, 1)
    assert m.verschieben_frei(0, (500.0, 80.0)) is True
    b = m.buecher[0]
    assert b["platzierung"] == "frei" and b["position_mm"] == (500.0, 80.0) and b["oeffnung_mm"] == (500.0, 80.0)


def test_frei_verschieben_ueberlappung_springt_zurueck():
    m = modell()
    fuelle(m, 2)
    vorher = copy.deepcopy(m.buecher)
    assert m.verschieben_frei(1, m.buecher[0]["oeffnung_mm"]) is False       # genau auf dem anderen
    assert m.buecher == vorher
    nah = (m.buecher[0]["oeffnung_mm"][0] + 310.0 + 5.0, 0.0)               # nur 5 mm Abstand < 15
    assert m.frei_gueltig(1, nah, 0.0) is False
    ok = (m.buecher[0]["oeffnung_mm"][0] + 310.0 + 20.0, m.buecher[0]["oeffnung_mm"][1])
    assert m.frei_gueltig(1, ok, 0.0) is True


def test_drehen_shift_rastet_auf_15():
    m = modell(3, 1)
    fuelle(m, 1)
    assert m.drehen(0, 37.0, shift=True) is True
    assert m.buecher[0]["drehung_grad"] == 30.0
    assert m.buecher[0]["platzierung"] == "frei"
    assert m.drehen(0, 38.0, shift=True) and m.buecher[0]["drehung_grad"] == 45.0
    assert m.drehen(0, 37.0, shift=False) and m.buecher[0]["drehung_grad"] == 37.0


def test_drehen_in_den_nachbarn_wird_abgelehnt():
    m = modell(3, 1)
    fuelle(m, 2)
    assert m.verschieben_frei(1, (900.0, 0.0)) and m.verschieben_frei(0, (0.0, 0.0))
    assert m.verschieben_frei(1, (325.0, 0.0)) is True      # genau Mindestabstand
    assert m.drehen(1, 45.0) is False
    assert m.buecher[1]["drehung_grad"] == 0.0


def test_raster_verkleinern_mit_belegten_zellen_verhindert():
    m = modell(2, 2)
    fuelle(m, 4)
    meldung = m.aendern(spalten=1)
    assert meldung and "(1, 0)" in meldung and "(1, 1)" in meldung
    assert m.spalten == 2
    assert m.aendern(spalten=3) is None and m.spalten == 3


def test_ausrichten_setzt_frei_platzierte_in_naechste_freie_zelle():
    m = modell(2, 1)
    fuelle(m, 1)                                            # Zelle (0,0) belegt
    m.verschieben_frei(0, (600.0, 0.0))
    assert m.ausrichten(0) is True
    assert m.buecher[0]["platzierung"] == "raster" and m.buecher[0]["zelle"] == (1, 0)
    assert m.buecher[0]["drehung_grad"] == 0.0


def test_frei_bleibt_beim_ziehen_anderer_im_raster():
    m = modell(3, 1)
    fuelle(m, 2)
    m.verschieben_frei(1, (900.0, 0.0))
    m.ablegen_raster(0, (1, 0))
    assert m.buecher[1]["platzierung"] == "frei" and m.buecher[1]["position_mm"] == (900.0, 0.0)


def test_zustand_offen_ohne_ueberlappung_bei_gemischten_formaten():
    m = modell(2, 2, zentrieren=True)
    m.hinzufuegen("/a.pdf", dict(A5), {})
    m.hinzufuegen("/b.pdf", dict(seite_w_mm=210.0, seite_h_mm=297.0, dicke_mm=14.0, ueberstand_mm=2.0), {})
    m.hinzufuegen("/c.pdf", dict(seite_w_mm=120.0, seite_h_mm=120.0, dicke_mm=6.0, ueberstand_mm=2.0), {})
    for i in range(3):
        assert m.zustand_setzen(i, "offen") is True
    assert anordnung_pruefen(m.buecher, 2, 2, 15.0) == []


def test_zelle_bei_und_buch_bei():
    m = modell()
    fuelle(m, 1)
    x, y = m.mitte_der_zelle(1, 1)
    assert m.zelle_bei(x, y) == (1, 1)
    assert m.zelle_bei(1e6, 0) is None
    bx, by = m.buecher[0]["oeffnung_mm"]
    assert m.buch_bei(bx + 50, by) == 0               # zu: rechte Hälfte (Buch selbst)
    assert m.buch_bei(bx - 50, by) is None            # linke Hälfte: nur reservierter Platz
    m.zustand_setzen(0, "offen")
    assert m.buch_bei(bx - 50, by) == 0


def test_winkel_aus_zeiger():
    assert ag.winkel_aus_zeiger((0, 0), (0, 10)) == pytest.approx(0.0)      # Griff oben = 0°
    assert ag.winkel_aus_zeiger((0, 0), (-10, 0)) == pytest.approx(90.0)
    assert ag.winkel_aus_zeiger((0, 0), (7, 8), shift=True) % 15 == 0


def test_export_import_rundreise():
    m = modell(3, 2, zentrieren=True)
    fuelle(m, 2)
    m.verschieben_frei(1, (900.0, 100.0))
    m.drehen(1, 30.0)
    m.zustand_setzen(0, "offen")
    m.global_["look"] = "haptisch"
    d = m.exportieren()
    assert d["version"] == 1 and d["spalten"] == 3 and d["zugeklappte_zentrieren"] is True
    assert d["buecher"][0]["zustand"] == "offen" and d["buecher"][0]["zelle"] == [0, 0]
    assert d["buecher"][1]["position_mm"] == [900.0, 100.0] and d["buecher"][1]["drehung_grad"] == 30.0
    m2 = ag.Modell.importieren(d)
    assert m2.exportieren() == d
    assert m2.buecher[1]["position_mm"] == (900.0, 100.0)


def test_importieren_fehlendes_pdf_bleibt_platzhalter(tmp_path):
    d = modell().exportieren()
    d["buecher"] = [dict(pdf=str(tmp_path / "weg.pdf"), platzierung="raster", zelle=[0, 0], position_mm=[0, 0],
                         drehung_grad=0, zustand="zu", bogen=1, einstellungen={})]
    m = ag.Modell.importieren(d)
    assert m.buecher[0]["fehlt"] is True
    assert "weg.pdf" in m.fehlende()[0]


def test_masse_aus_pdf(testbuch_pdf):
    mm = ag.masse_aus_pdf(testbuch_pdf, {})
    assert mm["seite_w_mm"] == pytest.approx(148, abs=2) and mm["seite_h_mm"] == pytest.approx(210, abs=2)
    assert mm["dicke_mm"] > 0 and mm["ueberstand_mm"] >= 0



def test_kopieren_in_freie_zelle_original_bleibt():
    m = modell()
    fuelle(m, 1)
    assert m.kopieren(0, zelle=(1, 1)) is True
    assert len(m.buecher) == 2 and m.buecher[0]["zelle"] == (0, 0) and m.buecher[1]["zelle"] == (1, 1)
    assert m.buecher[1]["einstellungen"] == m.buecher[0]["einstellungen"]
    assert m.buecher[1]["einstellungen"] is not m.buecher[0]["einstellungen"]
    assert m.kopieren(0, zelle=(1, 1)) is False and len(m.buecher) == 2      # belegt
    assert m.kopieren(0, zelle=(9, 9)) is False and len(m.buecher) == 2      # außerhalb


def test_kopieren_frei_prueft_gegen_das_original():
    m = modell(3, 1)
    fuelle(m, 1)
    px, py = m.buecher[0]["position_mm"]
    assert m.kopie_frei_gueltig(0, (px, py)) is False
    assert m.kopieren(0, position=(px, py)) is False and len(m.buecher) == 1
    assert m.kopie_frei_gueltig(0, (px, py - 600)) is True
    assert m.kopieren(0, position=(px, py - 600)) is True
    assert m.buecher[1]["platzierung"] == "frei" and m.buecher[1]["position_mm"] == (px, py - 600)
    assert anordnung_pruefen(m.buecher, 3, 1, 15.0) == []


def test_blaettern_begrenzt_und_rundreise():
    m = modell()
    fuelle(m, 1)
    assert m.blaettern(0, -1, 5) is False and m.buecher[0]["bogen"] == 1
    assert m.blaettern(0, 1, 5) is True and m.buecher[0]["bogen"] == 2
    assert m.blaettern(0, 1, 2) is False and m.buecher[0]["bogen"] == 2
    assert m.exportieren()["buecher"][0]["bogen"] == 2
    assert ag.Modell.importieren(m.exportieren()).buecher[0]["bogen"] == 2


# --- Übersicht „Alle Seiten“ (Issue #2)
class _Buch:
    """Ersatz-Buch: ``n`` Buchseiten, Bögen wie ``Book`` (erste Seite rechts)."""
    def __init__(self, n):
        self.pages = [(i, None) for i in range(n)]
        seq = [None] + self.pages
        if len(seq) % 2:
            seq.append(None)
        self.spreads = [(seq[k], seq[k + 1]) for k in range(0, len(seq), 2)]


def test_uebersicht_felder_gerade_seitenzahl():
    # 8 Seiten: (–,1) (2,3) (4,5) (6,7) (8,–) -> Cover, drei Doppelseiten, Rückseite
    assert ag.uebersicht_felder(_Buch(8)) == [("zu", 1), ("offen", 2), ("offen", 3), ("offen", 4), ("hinten", 1)]


def test_uebersicht_felder_ungerade_seitenzahl():
    # 7 Seiten: (–,1) (2,3) (4,5) (6,7): der letzte Bogen zeigt noch Seite 6 -> bleibt
    assert ag.uebersicht_felder(_Buch(7)) == [("zu", 1), ("offen", 2), ("offen", 3), ("offen", 4), ("hinten", 1)]


def test_uebersicht_felder_kurze_buecher():
    assert ag.uebersicht_felder(_Buch(1)) == [("zu", 1)]
    assert ag.uebersicht_felder(_Buch(2)) == [("zu", 1), ("hinten", 1)]
    assert ag.uebersicht_felder(_Buch(3)) == [("zu", 1), ("offen", 2), ("hinten", 1)]


def test_uebersicht_felder_echtes_pdf(tmp_path):
    from bindify.buch import Book
    from tests.testbuch import erzeuge_druckbogen, erzeuge_testbuch
    for erzeuge in (erzeuge_testbuch, erzeuge_druckbogen):
        with Book(erzeuge(tmp_path / f"{erzeuge.__name__}.pdf")) as b:
            felder = ag.uebersicht_felder(b)
            assert felder[0] == ("zu", 1) and felder[-1] == ("hinten", 1)
            innen = [bogen for z, bogen in felder if z == "offen"]
            assert innen == sorted(innen) and len(set(innen)) == len(innen)
            gezeigt = {e for bogen in innen for e in b.spreads[bogen - 1] if e is not None}
            assert gezeigt | {b.pages[0], b.pages[-1]} == set(b.pages)        # jede Seite kommt vor


@pytest.mark.parametrize("n", [1, 2, 5, 12, 21, 40])
def test_raster_fuer_hat_platz_ohne_leere_spalte(n):
    spalten, reihen = ag.raster_fuer(n, (350.0, 254.0), "4:5", 55.0)
    assert spalten * reihen >= n
    assert (spalten - 1) * reihen < n and spalten * (reihen - 1) < n


def test_raster_fuer_folgt_dem_bildformat():
    hoch = ag.raster_fuer(12, (350.0, 254.0), "4:5", 90.0)
    quer = ag.raster_fuer(12, (350.0, 254.0), "16:9", 90.0)
    assert hoch[0] < quer[0]                              # Querformat: mehr Spalten
    assert ag.raster_fuer(4, (100.0, 100.0), "1:1", 90.0) == (2, 2)


def test_raster_fuer_ungueltiges_format_faellt_auf_3_2():
    assert ag.raster_fuer(6, (100.0, 100.0), "quatsch", 90.0) == ag.raster_fuer(6, (100.0, 100.0), "3:2", 90.0)


def test_uebersicht_ersetzt_anordnung_zeilenweise():
    m = modell()
    fuelle(m, 2)
    m.global_["look"] = "haptisch"
    felder = ag.uebersicht_felder(_Buch(8))
    assert m.uebersicht("/x/buch.pdf", dict(A5), {"bindung": "faden"}, felder, 3, 2)
    assert (m.spalten, m.reihen) == (3, 2)
    assert m.global_["look"] == "haptisch"                 # Szene bleibt
    assert [b["pdf"] for b in m.buecher] == ["/x/buch.pdf"] * 5
    assert [(b["zustand"], b["bogen"]) for b in m.buecher] == felder
    assert [b["zelle"] for b in m.buecher] == [(0, 0), (1, 0), (2, 0), (0, 1), (1, 1)]
    assert not m.pruefen()


def test_uebersicht_zu_kleines_raster_aendert_nichts():
    m = modell()
    fuelle(m, 1)
    vorher = copy.deepcopy(m.exportieren())
    assert not m.uebersicht("/x/buch.pdf", dict(A5), {}, ag.uebersicht_felder(_Buch(8)), 2, 2)
    assert not m.uebersicht("/x/buch.pdf", dict(A5), {}, [], 2, 2)
    assert m.exportieren() == vorher
