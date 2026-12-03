"""Ansicht Anordnung (S9): Ablegen, Tauschen, Zurückspringen, Drehen mit Umschalt, Rückgängig. Offscreen, Fake-Render.
Gesten gehen über die Methoden ``druecken/bewegen/loslassen`` (mm), nicht über synthetische Mausereignisse."""
import json
import subprocess
import sys

import pytest
from PIL import Image
from PySide6.QtCore import QPointF
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QGraphicsPolygonItem

from bindify.render_dienst import RenderDienst
from bindify_qt.ansicht_anordnung import GRUEN, AnordnungAnsicht
from bindify_qt.hauptfenster import Hauptfenster
from tests.qt.test_hauptfenster import FakeBuch, FakeDialoge, Rahmen

MASSE = dict(seite_w_mm=100.0, seite_h_mm=150.0, dicke_mm=8.0, ueberstand_mm=2.0)


class StummerDienst:
    """Render-Dienst, der nichts rendert (Tests, die nur Zustand prüfen, aber eine Vorschau auslösen können)."""
    def vorschau(self, auftrag):
        return None

    def abbrechen(self):
        pass

    def schliessen(self):
        pass


class BuchMitCover(FakeBuch):
    def page_image(self, seite, dpi):
        return Image.new("RGB", (30, 45), "orange")


@pytest.fixture
def rahmen():
    return Rahmen()


@pytest.fixture
def fenster(qtbot, rahmen):
    def fabrik(**rueckrufe):
        return RenderDienst(rahmen.render, rahmen.anordnung, rahmen.buch, laufend=rahmen.laufend,
                            entprellung_s=0, tick_s=0.01, **rueckrufe)
    f = Hauptfenster(ansichten=[AnordnungAnsicht], dienst_fabrik=fabrik, buch_lader=BuchMitCover,
                     dialoge=FakeDialoge())
    qtbot.addWidget(f)
    f.aktion_auto_vorschau.setChecked(False)                     # Vorschau nur auf Wunsch: keine Render-Threads nebenbei
    f.ansichten["anordnung"].masse_fn = lambda pdf, einst: dict(MASSE)
    return f


@pytest.fixture
def ansicht(fenster):
    return fenster.ansichten["anordnung"]


def pdf(tmp_path, name):
    p = tmp_path / name
    p.write_bytes(b"%PDF-1.4")
    return str(p)


def schritte(f):
    return len(f.verlauf._rueck)


def zelle_mitte(a, s, r):
    return a.modell.mitte_der_zelle(s, r)


def ziehe(a, i, nach, shift=False, schritte_=3):
    """Broschüre ``i`` an der Rückenlinie packen und zu ``nach`` (mm) ziehen."""
    px, py = a.modell.buecher[i]["position_mm"]
    a.druecken(px + 5, py, 3.0)
    for k in range(1, schritte_ + 1):
        a.bewegen(px + 5 + (nach[0] - px - 5) * k / schritte_, py + (nach[1] - py) * k / schritte_, shift)
    a.loslassen(*nach, shift)


def zwei_buecher(a, tmp_path):
    assert a.buch_hinzufuegen(pdf(tmp_path, "a.pdf")) == 0
    assert a.buch_hinzufuegen(pdf(tmp_path, "b.pdf")) == 1


# ------------------------------------------------------------------------------------------ Aufbau
def test_ersetzt_den_platzhalter(fenster):
    assert type(fenster.ansichten["anordnung"]) is AnordnungAnsicht
    assert not fenster.inspektor.abschnitte["anordnung.raster"].isHidden()
    assert not fenster.inspektor.abschnitte["anordnung.buch"].isHidden()


def test_modul_ohne_tkinter():
    r = subprocess.run([sys.executable, "-c", "import sys, bindify.anordnung_modell; "
                        "sys.exit('tkinter' in sys.modules)"], capture_output=True)
    assert r.returncode == 0, "bindify.anordnung_modell darf tkinter nicht laden"


# ------------------------------------------------------------------------------------------ Hinzufügen, Undo
def test_geladenes_pdf_wird_erste_broschuere(fenster, ansicht, tmp_path):
    fenster.pdf = pdf(tmp_path, "a.pdf")
    ansicht.aktiviert()
    ansicht.aktiviert()
    assert [b["pdf"] for b in ansicht.modell.buecher] == [fenster.pdf]


def test_hinzufuegen_ist_ein_schritt_und_rueckgaengig(fenster, ansicht, tmp_path):
    zwei_buecher(ansicht, tmp_path)
    assert [b["zelle"] for b in ansicht.modell.buecher] == [(0, 0), (1, 0)]
    assert len(fenster.anordnung["buecher"]) == 2
    assert schritte(fenster) == 2
    fenster.verlauf.rueckgaengig()
    assert len(ansicht.modell.buecher) == 1 and len(fenster.anordnung["buecher"]) == 1
    fenster.verlauf.rueckgaengig()
    assert ansicht.modell.buecher == [] and not fenster.verlauf.kann_rueckgaengig
    fenster.verlauf.wiederholen()
    assert len(ansicht.modell.buecher) == 1


def test_rueckgaengig_ueber_die_aktion_des_fensters(fenster, ansicht, tmp_path):
    zwei_buecher(ansicht, tmp_path)
    assert fenster.aktion_rueckgaengig.isEnabled()
    fenster.aktion_rueckgaengig.trigger()
    assert len(ansicht.modell.buecher) == 1


def test_kein_platz_meldet_und_aendert_nichts(fenster, ansicht, tmp_path):
    ansicht.f_spalten.setValue(1)
    ansicht.f_reihen.setValue(1)
    assert ansicht.modell.spalten == ansicht.modell.reihen == 1
    assert ansicht.buch_hinzufuegen(pdf(tmp_path, "a.pdf")) == 0
    n = schritte(fenster)
    assert ansicht.buch_hinzufuegen(pdf(tmp_path, "b.pdf")) is None
    assert schritte(fenster) == n and len(ansicht.modell.buecher) == 1
    assert "Kein Platz" in fenster.statuszeile.text()


def test_einstellungen_aendern_sich_unabhaengig_vom_undo_der_anordnung(fenster, ansicht, tmp_path):
    zwei_buecher(ansicht, tmp_path)
    fenster.verlauf.aendern("bild.look", "haptisch")
    assert ansicht.modell.global_["look"] == "haptisch"
    fenster.verlauf.rueckgaengig()                      # nur der Look
    assert len(ansicht.modell.buecher) == 2 and ansicht.modell.global_["look"] == "repro"


# ------------------------------------------------------------------------------------------ Ablegen / Tauschen
def test_ablegen_auf_freie_zelle_ein_drag_ein_schritt(fenster, ansicht, tmp_path):
    zwei_buecher(ansicht, tmp_path)
    vorher = schritte(fenster)
    ziehe(ansicht, 0, zelle_mitte(ansicht, 1, 1))
    assert ansicht.modell.buecher[0]["zelle"] == (1, 1)
    assert schritte(fenster) == vorher + 1, "ein Drag = ein Rückgängig-Schritt, trotz vieler Mausbewegungen"
    fenster.verlauf.rueckgaengig()
    assert ansicht.modell.buecher[0]["zelle"] == (0, 0)
    fenster.verlauf.wiederholen()
    assert ansicht.modell.buecher[0]["zelle"] == (1, 1)


def test_tauschen_auf_belegter_zelle(fenster, ansicht, tmp_path):
    zwei_buecher(ansicht, tmp_path)
    ziehe(ansicht, 0, zelle_mitte(ansicht, 1, 0))
    assert [b["zelle"] for b in ansicht.modell.buecher] == [(1, 0), (0, 0)]
    fenster.verlauf.rueckgaengig()
    assert [b["zelle"] for b in ansicht.modell.buecher] == [(0, 0), (1, 0)]


def test_zurueckspringen_ausserhalb_des_rasters(fenster, ansicht, tmp_path):
    zwei_buecher(ansicht, tmp_path)
    n, vorher = schritte(fenster), ansicht.modell.exportieren()
    ziehe(ansicht, 0, (5000.0, 5000.0))
    assert ansicht.modell.exportieren() == vorher
    assert schritte(fenster) == n, "abgewiesenes Ablegen ist kein Rückgängig-Schritt"
    assert ansicht.drag is None


def test_zurueckspringen_wenn_frei_platziertes_buch_belegte_zelle_trifft(fenster, ansicht, tmp_path):
    zwei_buecher(ansicht, tmp_path)
    ansicht.f_einrasten.setChecked(False)
    ziehe(ansicht, 0, (-20.0, -200.0))
    assert ansicht.modell.buecher[0]["platzierung"] == "frei"
    ansicht.f_einrasten.setChecked(True)
    n = schritte(fenster)
    ziehe(ansicht, 0, zelle_mitte(ansicht, 1, 0))               # belegt, aber freies Buch: Tauschen unmöglich
    assert ansicht.modell.buecher[0]["platzierung"] == "frei"
    assert schritte(fenster) == n


def test_freie_platzierung_und_zurueck_ins_raster(fenster, ansicht, tmp_path):
    zwei_buecher(ansicht, tmp_path)
    ansicht.f_einrasten.setChecked(False)
    ziel = (-30.0, -250.0)
    ziehe(ansicht, 0, ziel)
    b = ansicht.modell.buecher[0]
    assert b["platzierung"] == "frei"
    assert b["position_mm"] == pytest.approx((ziel[0] - 5, ziel[1]), abs=0.01)   # Griffversatz 5 mm bleibt
    ansicht.auswahl = 0
    ansicht.ausrichten()
    assert ansicht.modell.buecher[0]["platzierung"] == "raster"
    fenster.verlauf.rueckgaengig()
    assert ansicht.modell.buecher[0]["platzierung"] == "frei"


def test_gruen_und_rot_beim_ziehen(ansicht, tmp_path):
    zwei_buecher(ansicht, tmp_path)
    ansicht.f_einrasten.setChecked(False)
    px, py = ansicht.modell.buecher[0]["position_mm"]
    ansicht.druecken(px + 5, py, 3.0)
    ansicht.bewegen(px + 5, py - 300)                            # weit weg: frei
    assert ansicht.drag["gueltig"] is True and _randfarben(ansicht) >= {GRUEN}
    qx, qy = ansicht.modell.buecher[1]["position_mm"]
    ansicht.bewegen(qx + 5, qy)                                  # auf der anderen Broschüre: berührt
    assert ansicht.drag["gueltig"] is False
    assert QColor(_fehlerfarbe()).name() in _randfarben(ansicht)
    ansicht.loslassen(qx + 5, qy)
    assert ansicht.modell.buecher[0]["platzierung"] == "raster", "ungültig: zurückgesprungen"


def _randfarben(a):
    return {it.pen().color().name() for it in a.szene.items() if isinstance(it, QGraphicsPolygonItem)}


def _fehlerfarbe():
    from bindify_qt import stil
    return stil.aktuell().farben.fehler


def test_ziel_zelle_beim_einrasten_hervorgehoben(ansicht, tmp_path):
    zwei_buecher(ansicht, tmp_path)
    px, py = ansicht.modell.buecher[0]["position_mm"]
    ansicht.druecken(px + 5, py, 3.0)
    ansicht.bewegen(*zelle_mitte(ansicht, 1, 2))
    assert ansicht.drag["zelle"] == (1, 2)


# ------------------------------------------------------------------------------------------ Drehen
def griff_ziehen(a, i, grad, shift):
    """Griff der gewählten Broschüre packen und so ziehen, dass der Zeiger im Winkel ``grad`` zum Rücken steht."""
    import math
    a.waehle(i)
    gx, gy = a.griff_mm(i)
    a.druecken(gx, gy, 3.0)
    assert a.drag and a.drag["art"] == "drehen"
    px, py = a.modell.buecher[i]["position_mm"]
    r = 200.0
    zx, zy = px - r * math.sin(math.radians(grad)), py + r * math.cos(math.radians(grad))
    a.bewegen(zx, zy, shift)
    a.loslassen(zx, zy, shift)                       # der Zeiger lässt dort los, wo er zuletzt stand


def test_drehen_mit_umschalt_rastet_in_15_grad_schritten(fenster, ansicht, tmp_path):
    ansicht.buch_hinzufuegen(pdf(tmp_path, "a.pdf"))
    n = schritte(fenster)
    griff_ziehen(ansicht, 0, 37.0, shift=True)
    b = ansicht.modell.buecher[0]
    assert b["drehung_grad"] == pytest.approx(30.0)
    assert b["platzierung"] == "frei"
    assert schritte(fenster) == n + 1


def test_drehen_ohne_umschalt_ist_stufenlos(ansicht, tmp_path):
    ansicht.buch_hinzufuegen(pdf(tmp_path, "a.pdf"))
    griff_ziehen(ansicht, 0, 37.0, shift=False)
    assert ansicht.modell.buecher[0]["drehung_grad"] == pytest.approx(37.0, abs=0.01)


def test_drehen_ist_rueckgaengig_machbar(fenster, ansicht, tmp_path):
    ansicht.buch_hinzufuegen(pdf(tmp_path, "a.pdf"))
    griff_ziehen(ansicht, 0, 45.0, shift=True)
    assert ansicht.modell.buecher[0]["drehung_grad"] == pytest.approx(45.0)
    fenster.verlauf.rueckgaengig()
    b = ansicht.modell.buecher[0]
    assert b["drehung_grad"] == 0.0 and b["platzierung"] == "raster"
    assert ansicht.f_drehung.value() == 0.0


def test_drehen_springt_zurueck_wenn_es_nicht_passt(fenster, ansicht, tmp_path):
    zwei_buecher(ansicht, tmp_path)
    ansicht.modell.mindestabstand_mm = 5000.0                    # jede Drehung berührt die Nachbarin
    n = schritte(fenster)
    griff_ziehen(ansicht, 0, 60.0, shift=True)
    assert ansicht.modell.buecher[0]["drehung_grad"] == 0.0
    assert schritte(fenster) == n
    assert "Drehen nicht möglich" in fenster.statuszeile.text()


def test_drehfeld(fenster, ansicht, tmp_path):
    ansicht.buch_hinzufuegen(pdf(tmp_path, "a.pdf"))
    ansicht.f_drehung.setValue(90.0)
    assert ansicht.modell.buecher[0]["drehung_grad"] == 90.0
    fenster.verlauf.rueckgaengig()
    assert ansicht.modell.buecher[0]["drehung_grad"] == 0.0


# ------------------------------------------------------------------------------------------ Felder, Auswahl
def test_raster_felder_und_verkleinern_wird_abgewiesen(fenster, ansicht, tmp_path):
    zwei_buecher(ansicht, tmp_path)
    ansicht.f_spalten.setValue(3)
    assert ansicht.modell.spalten == 3
    fenster.verlauf.rueckgaengig()
    assert ansicht.modell.spalten == 2 and ansicht.f_spalten.value() == 2
    n = schritte(fenster)
    ansicht.f_spalten.setValue(1)                                # Buch 2 liegt in Spalte 1: würde wegfallen
    assert ansicht.modell.spalten == 2 and schritte(fenster) == n
    assert ansicht.f_spalten.value() == 2
    assert "nicht verkleinern" in fenster.statuszeile.text()


def test_zustand_aufschlagen_und_auswahl_wirkt_auf_felder(ansicht, tmp_path):
    ansicht.buch_hinzufuegen(pdf(tmp_path, "a.pdf"))
    assert ansicht.auswahl == 0 and ansicht._buch_widget.isEnabled()
    k = ansicht.f_zustand.findData("offen")
    ansicht.f_zustand.setCurrentIndex(k)
    ansicht.f_zustand.activated.emit(k)
    assert ansicht.modell.buecher[0]["zustand"] == "offen"
    assert ansicht.f_bogen.isEnabled()
    for zustand in ("hinten", "umgedreht"):
        k = ansicht.f_zustand.findData(zustand)
        ansicht.f_zustand.setCurrentIndex(k)
        ansicht.f_zustand.activated.emit(k)
        assert ansicht.modell.buecher[0]["zustand"] == zustand and not ansicht.f_bogen.isEnabled()
    ansicht.druecken(5000.0, 5000.0)                              # ins Leere: abwählen
    assert ansicht.auswahl is None and not ansicht._buch_widget.isEnabled()


def test_entfernen(fenster, ansicht, tmp_path):
    zwei_buecher(ansicht, tmp_path)
    ansicht.waehle(0)
    ansicht.entfernen()
    assert len(ansicht.modell.buecher) == 1 and ansicht.auswahl is None
    fenster.verlauf.rueckgaengig()
    assert len(ansicht.modell.buecher) == 2


# ------------------------------------------------------------------------------------------ Projekt, Rendern
def test_anordnung_im_projekt_wird_geladen(qtbot, fenster, ansicht, tmp_path):
    zwei_buecher(ansicht, tmp_path)
    daten = fenster.anordnung
    f2 = Hauptfenster(ansichten=[AnordnungAnsicht], dienst_fabrik=lambda **r: StummerDienst(), buch_lader=BuchMitCover,
                      dialoge=FakeDialoge())
    qtbot.addWidget(f2)
    f2.anordnung = daten
    f2.einstellungen_geaendert.emit()
    assert len(f2.ansichten["anordnung"].modell.buecher) == 2
    f2.anordnung = None
    f2.einstellungen_geaendert.emit()
    assert f2.ansichten["anordnung"].modell.buecher == []


def test_rendern_hooks(fenster, ansicht, tmp_path):
    assert not ansicht.kann("vorschau") and ansicht.auftraege("vorschau") is None
    ansicht.buch_hinzufuegen(pdf(tmp_path, "a.pdf"))
    assert ansicht.kann("vorschau") and ansicht.kann("bogen")
    assert not ansicht.kann("buch") and not ansicht.kann("markierte")
    (a,) = ansicht.auftraege("vorschau")
    assert a.optionen == dict(qualitaet="Vorschau", pixel=800)
    assert len(a.anordnung["buecher"]) == 1 and a.anordnung["global"]["look"] == "repro"
    (a,) = ansicht.auftraege("bogen")
    assert a.optionen["qualitaet"] == fenster.einst.export.guete
    ansicht.modell.buecher[0]["fehlt"] = True
    assert not ansicht.kann("vorschau"), "fehlende PDFs: nicht rendern"


def test_vorschau_rendert_die_anordnung_mit_fake_dienst(qtbot, fenster, ansicht, rahmen, tmp_path):
    ansicht.buch_hinzufuegen(pdf(tmp_path, "a.pdf"))
    rahmen.aufrufe.clear()
    fenster.rendern("vorschau")
    qtbot.waitUntil(lambda: bool(rahmen.aufrufe), timeout=5000)
    assert rahmen.aufrufe[-1][2]["qualitaet"] == "Vorschau"


# ------------------------------------------------------------------------------------------ Zeichnung
def test_miniatur_passt_auf_die_broschuere_auch_gedreht(ansicht, tmp_path):
    ansicht.buch_hinzufuegen(pdf(tmp_path, "a.pdf"))
    ansicht.modell.drehen(0, 30.0)
    ansicht.neu_zeichnen()
    from PySide6.QtWidgets import QGraphicsPixmapItem
    (pm,) = [i for i in ansicht.szene.items() if isinstance(i, QGraphicsPixmapItem)]
    w, h = pm.pixmap().width(), pm.pixmap().height()
    ecken = [pm.transform().map(QPointF(x, y)) for x, y in ((0, 0), (w, 0), (w, h), (0, h))]
    from bindify.anordnung_modell import sichtbares_polygon
    soll = sorted((round(x, 1), round(-y, 1)) for x, y in sichtbares_polygon(ansicht.modell.buecher[0]))
    ist = sorted((round(p.x(), 1), round(p.y(), 1)) for p in ecken)
    assert ist == soll


def test_fehlendes_pdf_zeichnet_ohne_miniatur(ansicht, tmp_path):
    ansicht.buch_hinzufuegen(pdf(tmp_path, "a.pdf"))
    ansicht.modell.buecher[0]["fehlt"] = True
    ansicht.neu_zeichnen()
    from PySide6.QtWidgets import QGraphicsPixmapItem
    assert not [i for i in ansicht.szene.items() if isinstance(i, QGraphicsPixmapItem)]


# ------------------------------------------------------------------------------------------ Nachträge
def test_klick_auf_drehgriff_ohne_bewegung_aendert_nichts(fenster, ansicht, tmp_path):
    ansicht.buch_hinzufuegen(pdf(tmp_path, "a.pdf"))
    n, vorher = schritte(fenster), ansicht.modell.exportieren()
    gx, gy = ansicht.griff_mm(0)
    ansicht.druecken(gx, gy, 3.0)
    assert ansicht.drag["art"] == "drehen"
    ansicht.loslassen(gx, gy)
    assert schritte(fenster) == n and ansicht.modell.exportieren() == vorher
    assert ansicht.modell.buecher[0]["platzierung"] == "raster"


def test_klick_auf_broschuere_ohne_bewegung_aendert_nichts(fenster, ansicht, tmp_path):
    zwei_buecher(ansicht, tmp_path)
    n = schritte(fenster)
    px, py = ansicht.modell.buecher[1]["position_mm"]
    ansicht.druecken(px + 5, py, 3.0)
    ansicht.loslassen(px + 5, py)
    assert ansicht.auswahl == 1 and schritte(fenster) == n


def test_bogen_rendern_ohne_geladenes_pdf(qtbot, fenster, ansicht, rahmen, tmp_path):
    ansicht.buch_hinzufuegen(pdf(tmp_path, "a.pdf"))
    assert fenster.buch is None
    fenster.dialoge.ziel = str(tmp_path / "Anordnung.png")
    fenster.rendern("bogen")
    qtbot.waitUntil(lambda: bool(rahmen.aufrufe), timeout=5000)
    assert ansicht.dateiname("bogen", ".png") == "Anordnung.png"


def test_masse_aus_dem_echten_lader(qtbot, testbuch_pdf):
    from bindify.anordnung_modell import masse_aus_pdf
    f = Hauptfenster(ansichten=[AnordnungAnsicht], dienst_fabrik=lambda **r: StummerDienst(), dialoge=FakeDialoge())
    qtbot.addWidget(f)
    soll, ist = masse_aus_pdf(testbuch_pdf, {}), f.ansichten["anordnung"]._masse_aus_pdf(testbuch_pdf, {})
    assert ist == soll


def test_projekt_rundreise_ueber_die_datei(qtbot, fenster, ansicht, tmp_path):
    zwei_buecher(ansicht, tmp_path)
    ziehe(ansicht, 0, zelle_mitte(ansicht, 1, 1))
    griff_ziehen(ansicht, 1, 45.0, shift=True)
    soll = ansicht.modell.exportieren()
    fenster.dialoge.projekt = str(tmp_path / "p.bindify")
    fenster.projekt_speichern()
    f2 = Hauptfenster(ansichten=[AnordnungAnsicht], dienst_fabrik=lambda **r: StummerDienst(), buch_lader=BuchMitCover,
                      dialoge=fenster.dialoge)
    qtbot.addWidget(f2)
    f2.projekt_oeffnen()
    assert f2.ansichten["anordnung"].modell.exportieren() == soll


# ------------------------------------------------------------------------------------------ Neues PDF laden
def test_neues_pdf_ersetzt_automatisch_uebernommene_broschuere(fenster, ansicht, tmp_path):
    a, b = pdf(tmp_path, "a.pdf"), pdf(tmp_path, "b.pdf")
    fenster.pdf = a
    ansicht.aktiviert()
    ansicht.modell.buecher[0]["zustand"] = "offen"
    fenster.anordnung = ansicht.daten()
    fenster.pdf = b
    ansicht.aktiviert()
    assert [x["pdf"] for x in ansicht.modell.buecher] == [b]
    assert ansicht.modell.buecher[0]["zustand"] == "offen", "Platzierung und Zustand bleiben"
    fenster.verlauf.rueckgaengig()
    assert [x["pdf"] for x in ansicht.modell.buecher] == [a]


def test_neues_pdf_laesst_absichtlich_hinzugefuegte_broschueren_stehen(fenster, ansicht, tmp_path):
    a, b, c = pdf(tmp_path, "a.pdf"), pdf(tmp_path, "b.pdf"), pdf(tmp_path, "c.pdf")
    fenster.pdf = a
    ansicht.aktiviert()
    ansicht.buch_hinzufuegen(b)
    fenster.pdf = c
    ansicht.aktiviert()
    assert [x["pdf"] for x in ansicht.modell.buecher][1] == b
    assert [x["pdf"] for x in ansicht.modell.buecher][0] == c


def test_absichtlich_hinzugefuegte_erste_broschuere_bleibt(fenster, ansicht, tmp_path):
    a, b = pdf(tmp_path, "a.pdf"), pdf(tmp_path, "b.pdf")
    ansicht.buch_hinzufuegen(a)                                   # vom Nutzer, nicht automatisch
    fenster.pdf = a
    ansicht.aktiviert()
    fenster.pdf = b
    ansicht.aktiviert()
    assert [x["pdf"] for x in ansicht.modell.buecher] == [a]


# ------------------------------------------------------------------------------------------ ⌥-Ziehen = Kopie
def ziehe_kopie(a, i, nach, schritte_=3):
    px, py = a.modell.buecher[i]["position_mm"]
    a.druecken(px + 5, py, 3.0, True)
    for k in range(1, schritte_ + 1):
        a.bewegen(px + 5 + (nach[0] - px - 5) * k / schritte_, py + (nach[1] - py) * k / schritte_)
    a.loslassen(*nach)


def test_option_ziehen_kopiert_in_freie_zelle_ein_schritt(fenster, ansicht, tmp_path):
    ansicht.buch_hinzufuegen(pdf(tmp_path, "a.pdf"))
    n = schritte(fenster)
    ziehe_kopie(ansicht, 0, zelle_mitte(ansicht, 1, 1))
    assert [b["zelle"] for b in ansicht.modell.buecher] == [(0, 0), (1, 1)]
    assert ansicht.modell.buecher[1]["pdf"] == ansicht.modell.buecher[0]["pdf"]
    assert ansicht.auswahl == 1 and schritte(fenster) == n + 1
    fenster.verlauf.rueckgaengig()
    assert len(ansicht.modell.buecher) == 1


def test_option_ziehen_original_bleibt_waehrend_der_geste(ansicht, tmp_path):
    ansicht.buch_hinzufuegen(pdf(tmp_path, "a.pdf"))
    px, py = ansicht.modell.buecher[0]["position_mm"]
    ansicht.druecken(px + 5, py, 3.0, True)
    ansicht.bewegen(*zelle_mitte(ansicht, 1, 1))
    assert ansicht._bild_von(0)["position_mm"] == (px, py)                 # Original steht
    assert ansicht._bild_von(0, True)["position_mm"] != (px, py)           # Geisterbild wandert
    ansicht.loslassen(*zelle_mitte(ansicht, 1, 1))


def test_option_ziehen_auf_belegte_zelle_springt_zurueck(fenster, ansicht, tmp_path):
    zwei_buecher(ansicht, tmp_path)
    n = schritte(fenster)
    ziehe_kopie(ansicht, 0, zelle_mitte(ansicht, 1, 0))
    assert len(ansicht.modell.buecher) == 2 and schritte(fenster) == n


def test_option_ziehen_frei_gruen_rot_und_kopie(fenster, ansicht, tmp_path):
    ansicht.buch_hinzufuegen(pdf(tmp_path, "a.pdf"))
    ansicht.f_einrasten.setChecked(False)
    px, py = ansicht.modell.buecher[0]["position_mm"]
    ansicht.druecken(px + 5, py, 3.0, True)
    ansicht.bewegen(px + 5, py)                                            # auf dem Original: berührt
    assert ansicht.drag["gueltig"] is False
    ansicht.bewegen(px + 5, py - 400)
    assert ansicht.drag["gueltig"] is True and GRUEN in _randfarben(ansicht)
    ansicht.loslassen(px + 5, py - 400)
    assert len(ansicht.modell.buecher) == 2 and ansicht.modell.buecher[1]["platzierung"] == "frei"
    assert ansicht.modell.buecher[0]["position_mm"] == (px, py)
    n = schritte(fenster)
    ziehe_kopie(ansicht, 0, (px + 5, py))                                  # unmöglich: nichts passiert
    assert len(ansicht.modell.buecher) == 2 and schritte(fenster) == n


# ------------------------------------------------------------------------------------------ Blätterpfeile
def pfeil_klick(a, i, schritt):
    b = a.modell.buecher[i]
    ax, ay, _ = next(p for p in a._pfeile_mm(b) if p[2] == schritt)
    a.druecken(ax, ay, 3.0)
    a.loslassen(ax, ay)


def test_pfeile_blaettern_ein_schritt_und_begrenzt(fenster, ansicht, tmp_path):
    ansicht.buch_hinzufuegen(pdf(tmp_path, "a.pdf"))
    assert ansicht.modell.zustand_setzen(0, "offen")
    ansicht._bogenzahl = lambda b: 3
    pfeil_klick(ansicht, 0, -1)                                            # am Anfang gesperrt
    assert ansicht.modell.buecher[0]["bogen"] == 1
    n = schritte(fenster)
    pfeil_klick(ansicht, 0, 1)
    assert ansicht.modell.buecher[0]["bogen"] == 2 and schritte(fenster) == n + 1
    assert fenster.anordnung["buecher"][0]["bogen"] == 2                   # geht so in den Render
    pfeil_klick(ansicht, 0, 1)
    pfeil_klick(ansicht, 0, 1)                                             # am Ende gesperrt
    assert ansicht.modell.buecher[0]["bogen"] == 3 and schritte(fenster) == n + 2
    fenster.verlauf.rueckgaengig()
    assert ansicht.modell.buecher[0]["bogen"] == 2


def _pfeilkreise(a):
    from bindify_qt.ansicht_anordnung import T
    return sum(it.toolTip() in (T["tipp_weiter"], T["tipp_zurueck"]) for it in a.szene.items())


def test_pfeile_nur_bei_aufgeschlagenen(ansicht, tmp_path):
    ansicht.buch_hinzufuegen(pdf(tmp_path, "a.pdf"))
    ansicht._bogenzahl = lambda b: 3
    assert ansicht.modell.buecher[0]["zustand"] == "zu"
    ansicht.neu_zeichnen()
    assert _pfeilkreise(ansicht) == 0
    ax, ay, _ = ansicht._pfeile_mm(ansicht.modell.buecher[0])[1]
    ansicht.druecken(ax, ay, 3.0)                                          # zu: kein Pfeil, nur Klick ins Leere
    ansicht.loslassen(ax, ay)
    assert ansicht.modell.buecher[0]["bogen"] == 1
    ansicht.modell.zustand_setzen(0, "offen")
    ansicht.neu_zeichnen()
    assert _pfeilkreise(ansicht) == 2


# ------------------------------------------------------------------------------------------ Vertrag Oberfläche -> Render
def test_vertrag_szene_der_oberflaeche_landet_im_job(fenster, ansicht, tmp_path, testbuch_pdf):
    """CRIT-03/HIGH-15: Kamera, Licht, Blende, Belichtung, Ausschnitt, Seed und JPEG-Güte aus den Einstellungen
    kommen mit englischen Schlüsseln im job.json an (nicht mehr stillschweigend die Standardwerte)."""
    import anordnung
    from tests.test_anordnung import _job_von
    e = fenster.einst
    for pfad, wert in (("bild.look", "haptisch"), ("kamera.neigung", 70.0), ("kamera.drehung", 25.0),
                       ("kamera.blende", 4.0), ("licht.seite", "right"), ("licht.hoehe", 50.0),
                       ("licht.richtung", -30.0), ("licht.aufhellung", 0.6), ("bild.belichtung", 1.2),
                       ("bild.buchgroesse_pct", 70), ("seiten.seed", 42), ("export.dateiformat", "JPEG"),
                       ("export.jpeg_qualitaet", 80)):
        e.setzen(pfad, wert)
    ansicht.buch_hinzufuegen(testbuch_pdf)
    d = ansicht.daten()
    for sicht in (d, json.loads(json.dumps(d))):        # auch so, wie es in der Datei steht
        o = anordnung._optionen(sicht, sicht["buecher"][0])
        assert (o["cam_tilt"], o["cam_turn"], o["fstop"]) == (70.0, 25.0, 4.0)
        assert (o["light_side"], o["light_height"], o["light_az"], o["fill"]) == ("right", 50.0, -30.0, 0.6)
        assert (o["exposure"], o["seed"], o["jpeg_quality"]) == (1.2, 42, 80)
        assert o["margin"] == pytest.approx(100 / 70)
    d["buecher"][0].update(zustand="offen", bogen=1)
    job = _job_von(tmp_path, d)
    for k, v in dict(cam_tilt=70.0, cam_turn=25.0, fstop=4.0, light_side="right", light_height=50.0, light_az=-30.0,
                     fill=0.6, exposure=1.2, seed=42).items():
        assert job[k] == v, k
    assert job["margin"] == pytest.approx(100 / 70)


def test_vertrag_blende_aus_bleibt_aus(fenster, ansicht, testbuch_pdf):
    import anordnung
    fenster.einst.setzen("kamera.schaerfentiefe", False)
    ansicht.buch_hinzufuegen(testbuch_pdf)
    d = ansicht.daten()
    assert d["global"]["kamera"]["blende"] is None
    assert anordnung._optionen(d, d["buecher"][0])["fstop"] is None


def test_masse_ueberstand_wie_im_render(ansicht, testbuch_pdf):
    """MED-27: Überstand im Editor = Überstand, den der Render für das Buch ansetzt."""
    import anordnung
    from bindify.cli import Book
    ansicht.fenster._buch_lader = Book                  # echtes Buch statt Fake
    ansicht.buch_hinzufuegen(testbuch_pdf)
    m = ansicht._masse_aus_pdf(testbuch_pdf, {"cover_material": "dickes Papier"})
    d = ansicht.daten()
    d["buecher"][0]["einstellungen"] = {"cover_material": "dickes Papier"}
    g = anordnung._geometrie(ansicht._buch(testbuch_pdf), d["buecher"][0], anordnung._optionen(d, d["buecher"][0]))
    assert m["ueberstand_mm"] == g["ueberstand_mm"] > 0
