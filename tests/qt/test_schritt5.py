"""Review Schritt 5 (Qt-Oberfläche): Tickets und Beenden (HIGH-09), Transparenz (HIGH-22), Projekt laden (HIGH-23),
Bogen-Schalter (HIGH-24), Presets (HIGH-25), Stehend (HIGH-26), CPU-Hinweis (HIGH-27), Tempo (HIGH-28), Anordnung
(MED-30/37, UPG-04) und die Politur-Punkte MED-31…38, LOW-13…22. Offscreen, kein Blender."""
import os
import subprocess
import sys
from collections import deque
from pathlib import Path

import pytest
from PIL import Image
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QCloseEvent, QColor, QFileOpenEvent, QImage, QKeyEvent, QMouseEvent, QWheelEvent
from PySide6.QtWidgets import (QApplication, QGraphicsRectItem, QGraphicsSceneMouseEvent, QLineEdit, QWidget)

import anordnung as anordnung_modul
from bindify import projekt as projektdatei
from bindify.einstellungen import Einstellungen
from bindify_qt import app as app_modul
from bindify_qt import stil
from bindify_qt import vorschau as vorschau_modul
from bindify_qt.hauptfenster import CPU_TEXT, Hauptfenster
from bindify_qt.merker import Merker
from bindify_qt.widgets import DropFlaeche, Dialoge, RadComboBox, RadSlider, projekt_pfade, schreibtisch
from tests.qt.test_hauptfenster import FakeBuch, FakeDialoge

WURZEL = Path(__file__).resolve().parents[2]


class BuchMitMassen(FakeBuch):
    page_w_mm, page_h_mm = 100.0, 150.0

    def page_image(self, seite, dpi):
        return Image.new("RGB", (30, 45), "orange")


class StummerDienst:
    """Rendert nichts, gibt aber Tickets aus und merkt sich Abbrüche (Tickets und Rückrufe prüfen die Tests selbst)."""
    def __init__(self, **rueckrufe):
        self.rueckrufe, self.tickets, self.abgebrochen, self.geschlossen = rueckrufe, [], 0, 0

    def vorschau(self, auftrag):
        self.tickets.append(len(self.tickets) + 1)
        return self.tickets[-1]

    def abbrechen(self):
        self.abgebrochen += 1

    def schliessen(self):
        self.geschlossen += 1

    def tempo_anwenden(self):
        pass


def pdf(tmp_path, name="buch.pdf"):
    p = tmp_path / name
    p.write_bytes(b"%PDF-1.4")
    return str(p)


@pytest.fixture
def dialoge():
    return FakeDialoge()


@pytest.fixture
def fenster(qtbot, dialoge):
    f = Hauptfenster(dienst_fabrik=StummerDienst, buch_lader=BuchMitMassen, dialoge=dialoge)
    qtbot.addWidget(f)
    f.aktion_auto_vorschau.setChecked(False)
    return f


@pytest.fixture
def mit_vorschau(fenster):
    fenster.aktion_auto_vorschau.setChecked(True)
    return fenster


# ------------------------------------------------------------------ HIGH-09: Tickets, Beenden
def test_spaete_vorschau_ereignisse_beenden_keinen_export(fenster):
    fenster._export_laeuft, fenster._export_ticket = True, 5
    fenster._vorschau_ticket = 3
    for ereignis in (lambda: fenster._bei_fehler(3, "x"), lambda: fenster._bei_abgebrochen(3),
                     lambda: fenster._bei_fertig(2, Image.new("RGB", (4, 4)))):
        ereignis()
        assert fenster._export_laeuft, "eine Vorschau darf den laufenden Export nicht beenden"
    fenster._bei_fertig(5, "ziel.png")
    assert not fenster._export_laeuft and fenster._export_ticket is None


def test_vorschau_ticket_wird_nach_dem_ergebnis_geloescht(fenster, tmp_path):
    fenster.pdf_laden(pdf(tmp_path))
    fenster._vorschau_ticket = 4
    fenster._bei_fertig(4, Image.new("RGB", (8, 8), "red"))
    assert fenster._vorschau_ticket is None
    fenster._bei_fertig(4, Image.new("RGB", (8, 8), "blue"))        # ein zweites, spätes Ergebnis: ignoriert
    assert fenster.vorschau.nachher.pixelColor(1, 1).name() == "#ff0000"


def test_beenden_fragt_bei_laufendem_export_und_kann_abgelehnt_werden(fenster, dialoge):
    fenster._export_laeuft = True
    dialoge.beenden_antwort = False
    ev = QCloseEvent()
    fenster.closeEvent(ev)
    assert not ev.isAccepted() and not fenster._abgebaut and not fenster._schliesst
    dialoge.beenden_antwort = True
    ev = QCloseEvent()
    fenster.closeEvent(ev)
    assert ev.isAccepted() and fenster._abgebaut


def test_nach_dem_beenden_startet_nichts_mehr(fenster, tmp_path):
    fenster.pdf_laden(pdf(tmp_path))
    fenster._vorschau_nachholen = True
    fenster.close()
    assert not fenster._vorschau_nachholen
    fenster.aktion_auto_vorschau.setChecked(True)                    # würde sonst anfordern
    fenster.vorschau_anfordern(erzwingen=True)
    assert fenster._vorschau_ticket is None
    fenster._bei_abgebrochen(1)                                      # späte Rückrufe sind wirkungslos
    fenster._bei_fertig(1, Image.new("RGB", (4, 4)))


def test_beenden_schliesst_dienst_vor_dem_buch_und_ist_wiederholbar(fenster, tmp_path):
    reihenfolge = []

    class Buch(BuchMitMassen):
        def close(self):
            reihenfolge.append("buch")

    fenster._buch_lader = Buch
    fenster.pdf_laden(pdf(tmp_path))
    dienst = fenster.dienst
    dienst.schliessen = lambda: reihenfolge.append("dienst")
    fenster.close()
    fenster.close()
    assert reihenfolge == ["dienst", "buch"], "erst die Worker beenden, dann die Datei schließen"


def test_neues_pdf_schliesst_das_alte_buch_ausser_waehrend_eines_exports(fenster, tmp_path):
    zu = []

    class Buch(BuchMitMassen):
        def close(self):
            zu.append(self.path)

    fenster._buch_lader = Buch
    a, b = pdf(tmp_path, "a.pdf"), pdf(tmp_path, "b.pdf")
    fenster.pdf_laden(a)
    fenster.pdf_laden(b)
    assert zu == [a]
    fenster._export_laeuft = True
    fenster.pdf_laden(a)
    assert zu == [a], "der Export hält das Buch noch"


# ------------------------------------------------------------------ HIGH-27: CPU-Hinweis bleibt
def test_cpu_hinweis_ueberlebt_fortschritt_und_ende_der_vorschau(fenster, tmp_path):
    fenster.pdf_laden(pdf(tmp_path))
    fenster._vorschau_ticket = 9
    fenster._bei_cpu()
    assert CPU_TEXT in fenster.vorschau.hinweis.text()
    fenster._bei_fortschritt(9, 0.5, 3.0)                            # überschrieb den Hinweis früher
    text = fenster.vorschau.hinweis.text()
    assert CPU_TEXT in text and "Vorschau wird gerechnet" in text
    fenster._bei_fertig(9, Image.new("RGB", (8, 8), "red"))          # und das Ende löschte ihn
    assert CPU_TEXT in fenster.vorschau.hinweis.text()
    assert fenster.vorschau.hinweis_pille.isVisibleTo(fenster.vorschau)


# ------------------------------------------------------------------ HIGH-22: Transparenz in „Nachher“
def test_vorschaubild_behaelt_transparenz(tmp_path):
    from bindify.render_dienst import _vorschaubild
    Image.new("RGBA", (4, 4), (0, 0, 0, 0)).save(tmp_path / "a.png")
    Image.new("RGB", (4, 4), "red").save(tmp_path / "b.png")
    assert _vorschaubild(str(tmp_path / "a.png")).mode == "RGBA"
    assert _vorschaubild(str(tmp_path / "b.png")).mode == "RGB"


def test_nachher_zeigt_schachbrett_bei_png_und_weiss_bei_jpeg(fenster, tmp_path):
    fenster.pdf_laden(pdf(tmp_path))
    glas = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    fenster._vorschau_ticket = 1
    fenster._bei_fertig(1, glas)                                     # Standard-Dateiformat PNG
    assert {fenster.vorschau.nachher.pixelColor(2, 2).name(), fenster.vorschau.nachher.pixelColor(20, 2).name()} \
        == {"#f5f5f5", "#cccccc"}
    fenster.verlauf.aendern("export.dateiformat", "JPEG")
    fenster._vorschau_ticket = 2
    fenster._bei_fertig(2, glas)
    assert fenster.vorschau.nachher.pixelColor(2, 2).name() == "#ffffff"


def test_schachbrett_ist_16_pixel_gross(tmp_path):
    bild = vorschau_modul.wie_export(Image.new("RGBA", (40, 40), (0, 0, 0, 0)), "PNG")
    assert bild.getpixel((0, 0)) == (245, 245, 245) and bild.getpixel((16, 0)) == (204, 204, 204)
    assert bild.getpixel((16, 16)) == (245, 245, 245) and bild.getpixel((0, 16)) == (204, 204, 204)


# ------------------------------------------------------------------ HIGH-23: Projekt laden
def test_projekt_mit_fehlendem_pdf_leert_das_buch_und_ist_ein_schritt(fenster, tmp_path):
    fenster.pdf_laden(pdf(tmp_path, "alt.pdf"))
    fenster.markierungen.update({1})
    einst = Einstellungen()
    einst.setzen("bild.format", "4:5")
    datei = str(tmp_path / "p.bindify")
    projektdatei.speichern(projektdatei.Projekt(str(tmp_path / "weg.pdf"), einst, [0, 99, -1]), datei)
    schritte = len(fenster.verlauf._rueck)
    assert fenster.projekt_laden(datei)
    assert fenster.buch is None and fenster.pdf is None, "das alte Buch passt nicht zum Projekt"
    assert fenster.markierungen == set()
    assert fenster.einst.bild.format == "4:5"
    assert len(fenster.verlauf._rueck) - schritte == 1
    assert "nicht gefunden" in fenster.statuszeile.text()


def test_projekt_markierungen_werden_auf_vorhandene_boegen_begrenzt(fenster, tmp_path):
    datei = str(tmp_path / "p.bindify")
    projektdatei.speichern(projektdatei.Projekt(pdf(tmp_path), Einstellungen(), [0, 2, 7, -1]), datei)
    fenster.projekt_laden(datei)
    assert fenster.markierungen == {0, 2}                            # FakeBuch hat 3 Bögen


def test_projekt_laden_rechnet_hoechstens_eine_vorschau(mit_vorschau, tmp_path):
    f = mit_vorschau
    datei = str(tmp_path / "p.bindify")
    projektdatei.speichern(projektdatei.Projekt(pdf(tmp_path), Einstellungen(), [1]), datei)
    f.projekt_laden(datei)
    assert len(f.dienst.tickets) == 1, "pdf_laden, Einstellungen und Anordnung zusammen: eine Vorschau"


# ------------------------------------------------------------------ HIGH-24: Nur für diesen Bogen
def test_bogen_schalter_erst_mit_geladenem_buch(fenster, tmp_path):
    assert fenster.inspektor.ziel_bogen is None and fenster.inspektor.bogen_leiste.isHidden()
    fenster.pdf_laden(pdf(tmp_path))
    assert fenster.inspektor.ziel_bogen == 0


def test_im_bogen_modus_sind_globale_felder_gekennzeichnet_und_ein_preset_schaltet_ihn_aus(fenster, tmp_path):
    fenster.pdf_laden(pdf(tmp_path))
    i = fenster.inspektor
    i.bogen_knopf.setChecked(True)
    assert "ganzes Buch" in i.felder["bild.look"].label.text()
    assert "ganzes Buch" not in i.felder["papier.dicke_mm"].label.text(), "pro Bogen: kein Hinweis nötig"
    i.rezept_knoepfe[0].click()
    assert not i.bogen_knopf.isChecked()
    assert "ganzes Buch" not in i.felder["bild.look"].label.text()


# ------------------------------------------------------------------ HIGH-25: Preset mit Raster
def test_portfolio_preset_stellt_das_raster_ein_in_einem_schritt(fenster):
    fenster.ansicht_waehlen("anordnung")
    ansicht = fenster.ansichten["anordnung"]
    karte = next(k for k in fenster.inspektor.rezept_knoepfe if k.text() == "Portfolio Anordnung 2×3")
    assert not karte.isHidden()
    ansicht.f_spalten.setValue(4)                                    # erst ein anderes Raster (Standard ist schon 2×3)
    ansicht.f_reihen.setValue(1)
    assert (ansicht.modell.spalten, ansicht.modell.reihen) == (4, 1)
    schritte = len(fenster.verlauf._rueck)
    karte.click()
    assert (ansicht.modell.spalten, ansicht.modell.reihen) == (2, 3)
    assert (fenster.anordnung["spalten"], fenster.anordnung["reihen"]) == (2, 3)
    assert len(fenster.verlauf._rueck) - schritte == 1, "Werte und Raster sind EIN Rückgängig-Schritt"
    fenster.verlauf.rueckgaengig()
    assert (ansicht.modell.spalten, ansicht.modell.reihen) == (4, 1)


def test_preset_fehler_zeigt_meldung_statt_abzustuerzen(fenster, monkeypatch):
    def kaputt(*a, **k):
        raise ValueError("Wert nicht erlaubt")
    monkeypatch.setattr("bindify.rezepte.anwenden", kaputt)
    fenster.inspektor.rezept_knoepfe[0].click()
    assert "Wert nicht erlaubt" in fenster.inspektor.meldung.text() and not fenster.inspektor.meldung.isHidden()
    assert fenster._ziehen == 0


def test_portfolio_preset_hat_keine_toten_schluessel():
    from bindify import rezepte
    r = next(r for r in rezepte.eingebaute() if r.name == "Portfolio Anordnung 2×3")
    assert not any(k.startswith(("seiten.", "cover.ansicht")) for k in r.werte)
    assert r.anordnung == {"spalten": 2, "reihen": 3}


# ------------------------------------------------------------------ HIGH-26: Stehend
def _ereignis(typ, tasten=Qt.NoButton, pos=QPointF(0, 0)):
    ev = QGraphicsSceneMouseEvent(typ)
    ev.setButtons(tasten)
    ev.setScenePos(pos)
    return ev


def test_unterbrochener_zug_beendet_gruppe_und_vorschau_laeuft_weiter(mit_vorschau, tmp_path):
    f = mit_vorschau
    f.pdf_laden(pdf(tmp_path))
    f.ansicht_waehlen("stehend")
    ansicht = f.ansichten["stehend"]
    symbol = ansicht.symbole["plan"]["Hauptlicht"]
    ansicht.zug_beginnen("Hauptlicht")
    ansicht.zug_bewegt("plan", QPointF(40, 40))
    symbol.sceneEvent(QEvent(QEvent.UngrabMouse))                    # Alt-Tab, Menü …: kein Loslassen mehr
    assert ansicht.zieht is None and f._ziehen == 0
    assert f.verlauf.kann_rueckgaengig
    n = len(f.dienst.tickets)
    f.verlauf.aendern("kamera.neigung", 40.0)
    assert len(f.dienst.tickets) > n, "die automatische Vorschau läuft weiter"


def test_mausbewegung_ohne_taste_beendet_den_zug(fenster):
    fenster.ansicht_waehlen("stehend")
    ansicht = fenster.ansichten["stehend"]
    ansicht.zug_beginnen("Hauptlicht")
    ansicht.symbole["plan"]["Hauptlicht"].mouseMoveEvent(_ereignis(QEvent.GraphicsSceneMouseMove, Qt.NoButton))
    assert ansicht.zieht is None and fenster._ziehen == 0


def test_stehend_zeigt_bild_und_export(fenster):
    ansicht = fenster.ansichten["stehend"]
    assert "bild" in ansicht.inspektor_teile() and "export" in ansicht.inspektor_teile()
    assert {"bild.look", "bild.hintergrund", "bild.buchgroesse_pct"} <= ansicht.inspektor_versteckt()
    assert ansicht.dateiformate == ("PNG", "JPEG", "TIFF", "WebP", "AVIF")  # PDF bietet der Speichern-Dialog hier nicht an


def test_esc_beendet_den_zug_im_grundriss(fenster):
    fenster.ansicht_waehlen("stehend")
    ansicht = fenster.ansichten["stehend"]
    ansicht.zug_beginnen("Hauptlicht")
    ansicht.plan_ansicht.keyPressEvent(QKeyEvent(QEvent.KeyPress, Qt.Key_Escape, Qt.NoModifier))
    assert ansicht.zieht is None and fenster._ziehen == 0


# ------------------------------------------------------------------ HIGH-28: Tempo
def test_format_setzen_baut_das_bild_nicht_neu(fenster, monkeypatch):
    aufrufe = []
    monkeypatch.setattr(fenster.vorschau, "_aktualisieren", lambda: aufrufe.append(1))
    fenster.vorschau.format_setzen("4:5 · PNG · 800 px")
    assert aufrufe == [] and fenster.vorschau.format_label.text() == "4:5 · PNG · 800 px"


def test_versteckte_stehend_ansicht_zeichnet_nicht_aber_beim_aktivieren(fenster, monkeypatch):
    ansicht = fenster.ansichten["stehend"]
    aufrufe = []
    original = ansicht._zeichne_deko
    monkeypatch.setattr(ansicht, "_zeichne_deko", lambda *a: (aufrufe.append(1), original(*a)))
    fenster.verlauf.aendern("stehend.kamera.az", 50.0)               # Bögen ist aktiv, Stehend versteckt
    assert aufrufe == [] and ansicht._schmutzig
    fenster.ansicht_waehlen("stehend")
    assert aufrufe and not ansicht._schmutzig


def test_zug_bewegt_aendert_in_einem_abgleich(fenster):
    fenster.ansicht_waehlen("stehend")
    ansicht = fenster.ansichten["stehend"]
    meldungen = []
    fenster.verlauf.bei_aenderung(lambda: meldungen.append(1))
    ansicht.zug_beginnen("Hauptlicht")
    meldungen.clear()
    ansicht.zug_bewegt("plan", QPointF(40, 40))
    assert len(meldungen) == 1, "Azimut, Höhe und Abstand zusammen: eine Meldung"
    ansicht.zug_beenden()


def test_farbknopf_setzt_das_stylesheet_nur_bei_neuer_farbe(fenster, monkeypatch):
    w = fenster.inspektor.felder["bindung.fadenfarbe"]
    aufrufe = []
    monkeypatch.setattr(w.eingabe, "setStyleSheet", lambda t: aufrufe.append(t))
    w.setze_wert("#336699")
    w.setze_wert("#336699")
    assert len(aufrufe) == 1
    w.setze_wert("#993366")
    assert len(aufrufe) == 2


def test_auswahl_per_klick_rechnet_das_vorher_bild_nicht_neu(fenster, tmp_path, monkeypatch):
    fenster.ansicht_waehlen("anordnung")
    a = fenster.ansichten["anordnung"]
    a.buch_hinzufuegen(pdf(tmp_path))
    a.auswahl = None
    aufrufe = []
    monkeypatch.setattr(a, "_vorher_aktualisieren", lambda: aufrufe.append(1))
    x, y = a.modell.buecher[0]["position_mm"]
    a.druecken(x + 5, y + 5)
    a.loslassen(x + 5, y + 5)
    assert a.auswahl == 0 and aufrufe == [], "ein Klick wählt nur aus"


def test_pixmaps_werden_zwischengespeichert_und_beim_beenden_geleert():
    a = stil.pixmap("pdf", "#112233", 16)
    assert stil.pixmap("pdf", QColor("#112233"), 16) is a
    assert stil.pixmap("pdf", "#112244", 16) is not a
    stil.cache_leeren()
    assert not stil._PIXMAPS


def test_miniatur_zeitgeber_laeuft_nur_in_der_sichtbaren_bogenansicht(fenster, tmp_path):
    ansicht = fenster.ansichten["boegen"]
    fenster.pdf_laden(pdf(tmp_path))
    assert isinstance(ansicht._offen, deque)
    fenster.ansicht_waehlen("stehend")
    assert not ansicht._timer.isActive()
    ansicht._offen = deque([1, 2])
    fenster.ansicht_waehlen("boegen")
    assert ansicht._timer.isActive()


# ------------------------------------------------------------------ MED-30/37 und UPG-04: Anordnung
@pytest.fixture
def anordnung(fenster):
    fenster.ansicht_waehlen("anordnung")
    return fenster.ansichten["anordnung"]


def test_nummernpille_sitzt_in_der_mitte_der_broschuere(anordnung, tmp_path):
    anordnung.buch_hinzufuegen(pdf(tmp_path))
    pillen = [i for i in anordnung.szene.items() if isinstance(i, QGraphicsRectItem)
              and i.flags() & i.GraphicsItemFlag.ItemIgnoresTransformations and i.brush().color().alpha() == 220]
    assert len(pillen) == 1
    r = pillen[0].rect()
    assert (r.center().x(), r.center().y()) == pytest.approx((0, 0)), "Pixel um den Nullpunkt, nicht in Millimetern"
    b = anordnung._bild_von(0)
    poly = anordnung._poly(__import__("bindify.anordnung_modell", fromlist=["x"]).sichtbares_polygon(b))
    assert pillen[0].pos() == poly.boundingRect().center()


def test_leere_anordnung_zeigt_den_text_zentriert(anordnung):
    texte = [i for i in anordnung.szene.items() if i.flags() & i.GraphicsItemFlag.ItemIgnoresTransformations]
    assert len(texte) == 1
    assert (texte[0].pos().x(), texte[0].pos().y()) == pytest.approx(
        (anordnung.szene.sceneRect().center().x(), anordnung.szene.sceneRect().center().y()))


def test_anordnung_gibt_ueberstand_und_buchoptionen_an_den_render(fenster, anordnung, tmp_path):
    """Seit Schritt 1 ging ``seiten.ueberstand_mm`` der Anordnung verloren: der Render rechnete mit 0 mm, Modell und
    Prüfung mit dem Überstand der Einstellungen."""
    fenster.verlauf.aendern("seiten.ueberstand_mm", 3.0)
    fenster.verlauf.aendern("seiten.unregelmaessigkeit", 1.8)
    anordnung.buch_hinzufuegen(pdf(tmp_path))
    d = anordnung.daten()
    e = d["buecher"][0]
    opt = anordnung_modul._optionen(d, e)                                # was der Render daraus macht
    assert opt["overhang_mm"] == 3.0 and opt["imperfection"] == 1.8
    from buchgeometrie import ueberstand_mm
    assert e["ueberstand_mm"] == pytest.approx(ueberstand_mm(opt["overhang_mm"], opt["cover_material"])), \
        "Modell und Render rechnen mit demselben Überstand"
    (auftrag,) = anordnung.auftraege("bogen")
    assert auftrag.anordnung["buecher"][0]["einstellungen"]["overhang_mm"] == 3.0
    for schluessel in ("hand", "insert", "turn_side", "thickness_mm"):
        assert schluessel not in e["einstellungen"], "nur Optionen, die die Anordnung kennt"
    assert "edge_lift" not in e["einstellungen"], "Kantenhebung gehört zum Look der Anordnung, nicht zur Broschüre"
    fenster.verlauf.aendern("bild.look", "haptisch")                        # Look später gewechselt: Broschüre folgt ihm
    assert anordnung_modul._optionen(anordnung.daten(), anordnung.daten()["buecher"][0])["edge_lift"] is None


def test_anordnung_global_enthaelt_alle_szenenwerte(fenster, anordnung):
    fenster.verlauf.aendern("kamera.neigung", 33.0)
    fenster.verlauf.aendern("bild.belichtung", 0.5)
    fenster.verlauf.aendern("export.jpeg_qualitaet", 80)
    szene = anordnung_modul._szene({"global": anordnung.daten()["global"]})
    assert szene["cam_tilt"] == 33.0 and szene["exposure"] == 0.5 and szene["jpeg_quality"] == 80


def test_loslassen_zaehlt_die_umschalttaste_beim_loslassen(anordnung, tmp_path):
    import math
    anordnung.buch_hinzufuegen(pdf(tmp_path))
    anordnung.waehle(0)
    gx, gy = anordnung.griff_mm(0)
    anordnung.druecken(gx, gy, 3.0)
    px, py = anordnung.modell.buecher[0]["position_mm"]
    zx, zy = px - 200 * math.sin(math.radians(37)), py + 200 * math.cos(math.radians(37))
    anordnung.bewegen(zx, zy, False)
    anordnung.loslassen(zx, zy, True)                                    # Umschalt erst beim Loslassen
    assert anordnung.modell.buecher[0]["drehung_grad"] == pytest.approx(30.0)


def test_esc_bricht_das_ziehen_ab(anordnung, tmp_path):
    anordnung.buch_hinzufuegen(pdf(tmp_path))
    vorher = anordnung.daten()
    x, y = anordnung.modell.buecher[0]["position_mm"]
    anordnung.druecken(x + 5, y + 5)
    anordnung.bewegen(x + 80, y + 80)
    assert anordnung.drag
    anordnung.view.keyPressEvent(QKeyEvent(QEvent.KeyPress, Qt.Key_Escape, Qt.NoModifier))
    assert anordnung.drag is None
    assert anordnung.daten()["buecher"] == vorher["buecher"]


def test_gespeicherte_anordnung_hat_die_aktuellen_globalen_werte(fenster, anordnung, tmp_path):
    anordnung.buch_hinzufuegen(pdf(tmp_path))
    fenster.verlauf.aendern("bild.look", "haptisch")
    assert fenster.anordnung["global"]["look"] == "haptisch"


def test_umschlagwechsel_aktualisiert_den_ueberstand_der_broschuere(anordnung, tmp_path):
    anordnung.buch_hinzufuegen(pdf(tmp_path))
    anordnung.waehle(0)
    vorher = anordnung.modell.buecher[0]["ueberstand_mm"]
    box = anordnung.f_buch["cover_material"]
    neu = next(v for k in range(box.count()) if (v := box.itemData(k)) != anordnung.modell.buecher[0]["einstellungen"]
               ["cover_material"] and v != "ohne Umschlag")
    anordnung._buch_einstellung("cover_material", neu)
    from buchgeometrie import ueberstand_mm
    b = anordnung.modell.buecher[0]
    assert b["ueberstand_mm"] == pytest.approx(ueberstand_mm(b["einstellungen"].get("overhang_mm"), neu))
    assert isinstance(vorher, float)


def test_bogenfeld_ist_bei_zugeklappter_broschuere_gesperrt_und_der_bogen_wird_geklemmt(anordnung, tmp_path):
    anordnung.buch_hinzufuegen(pdf(tmp_path))
    anordnung.waehle(0)
    anordnung.modell.buecher[0]["zustand"] = "zu"
    anordnung._felder_fuellen()
    assert not anordnung.f_bogen.isEnabled()
    anordnung.modell.buecher[0]["bogen"] = 999
    assert anordnung.daten()["buecher"][0]["bogen"] == 3                # FakeBuch: 3 Bögen


def test_anordnung_schliesst_nicht_mehr_gebrauchte_buecher(fenster, tmp_path):
    zu = []

    class Buch(BuchMitMassen):
        def close(self):
            zu.append(os.path.basename(self.path))

    fenster._buch_lader = Buch
    fenster.ansicht_waehlen("anordnung")
    a = fenster.ansichten["anordnung"]
    a.buch_hinzufuegen(pdf(tmp_path, "x.pdf"))
    a.waehle(0)
    a.entfernen()
    assert zu == ["x.pdf"] and "x.pdf" not in [os.path.basename(p) for p in a._buecher]


def test_anordnung_inspektor_hat_titel_zeilen_und_ohne_cover_ansicht(fenster):
    fenster.ansicht_waehlen("anordnung")
    a = fenster.ansichten["anordnung"]
    assert "cover.ansicht" in a.inspektor_versteckt()
    assert "Vorgabe für neue Broschüren" in fenster.inspektor.abschnitte["papier"].kopf.text()
    fenster.ansicht_waehlen("boegen")
    assert "Vorgabe" not in fenster.inspektor.abschnitte["papier"].kopf.text()
    zeilen = [w for w in a._buch_widget.findChildren(QWidget) if w.property("zeile")]
    assert len(zeilen) >= 6, "Zeilen mit Trennlinie wie im Inspektor"


# ------------------------------------------------------------------ MED-31
def test_ziehen_ohne_aenderung_rechnet_nicht_neu(mit_vorschau, tmp_path):
    f = mit_vorschau
    f.pdf_laden(pdf(tmp_path))
    n, signale = len(f.dienst.tickets), []
    f.einstellungen_geaendert.connect(lambda: signale.append(1))
    f.ziehen_beginnen()
    f.ziehen_beenden()
    assert len(f.dienst.tickets) == n and signale == []
    f.ziehen_beginnen()
    f.verlauf.aendern("kamera.neigung", 40.0)
    f.ziehen_beenden()
    assert len(f.dienst.tickets) == n + 1


def test_ansichtswechsel_zeigt_das_vorher_bild_der_fertig_aktivierten_ansicht(fenster, tmp_path):
    fenster.pdf_laden(pdf(tmp_path))
    fenster.ansicht_waehlen("anordnung")                                 # ``aktiviert`` übernimmt das PDF als Broschüre
    assert fenster.ansichten["anordnung"].modell.buecher
    assert fenster._vorher_roh is not None, "Vorher zeigt schon die übernommene Broschüre"


def test_ansichtswechsel_rechnet_eine_vorschau(mit_vorschau, tmp_path):
    f = mit_vorschau
    f.pdf_laden(pdf(tmp_path))
    n = len(f.dienst.tickets)
    f.ansicht_waehlen("anordnung")
    assert len(f.dienst.tickets) == n + 1, "nicht doppelt (aktiviert + Wechsel)"


# ------------------------------------------------------------------ MED-32: Dialoge
def test_dialoge_starten_nie_im_aktuellen_verzeichnis():
    d = Dialoge()
    assert d.startordner == "" and os.path.isdir(d._start())
    assert os.path.isdir(schreibtisch())


def test_explorer_bekommt_ein_argument_und_linux_oeffnet_den_ordner_selbst(tmp_path, monkeypatch):
    aufrufe, urls = [], []
    monkeypatch.setattr(subprocess, "Popen", lambda args, **k: aufrufe.append(args))
    monkeypatch.setattr("bindify_qt.widgets.QDesktopServices.openUrl", lambda u: urls.append(u.toLocalFile()))
    ziel = str(tmp_path / "ordner mit Leerzeichen")
    os.makedirs(ziel)
    monkeypatch.setattr(sys, "platform", "win32")
    Dialoge().zeige_im_dateimanager(ziel)
    assert aufrufe == [["explorer", "/select," + os.path.normpath(ziel)]]
    monkeypatch.setattr(sys, "platform", "linux")
    Dialoge().zeige_im_dateimanager(ziel)
    assert [os.path.normpath(u) for u in urls] == [os.path.normpath(ziel)], "ein Ordner wird selbst geöffnet, nicht sein Elternordner"


def test_projekt_pfade_erkennt_bindify_dateien():
    from PySide6.QtCore import QMimeData, QUrl
    m = QMimeData()
    m.setUrls([QUrl.fromLocalFile(p) for p in ("/a/b.bindify", "/a/c.BINDIFY.json", "/a/d.pdf")])
    assert [os.path.basename(p) for p in projekt_pfade(m)] == ["b.bindify", "c.BINDIFY.json"]


def test_bindify_projekt_wird_aufs_fenster_gelegt(fenster, tmp_path):
    from PySide6.QtCore import QMimeData, QUrl
    from PySide6.QtGui import QDragEnterEvent, QDropEvent
    datei = str(tmp_path / "p.bindify")
    einst = Einstellungen()
    einst.setzen("bild.format", "1:1")
    projektdatei.speichern(projektdatei.Projekt(None, einst), datei)
    m = QMimeData()
    m.setUrls([QUrl.fromLocalFile(datei)])
    ev = QDragEnterEvent(QPoint(5, 5), Qt.CopyAction, m, Qt.LeftButton, Qt.NoModifier)
    fenster.dragEnterEvent(ev)
    assert ev.isAccepted()
    fenster.dropEvent(QDropEvent(QPointF(5, 5), Qt.CopyAction, m, Qt.LeftButton, Qt.NoModifier))
    assert fenster.einst.bild.format == "1:1"


# ------------------------------------------------------------------ MED-33
def test_mausrad_aendert_nur_das_fokussierte_bedienelement(qtbot):
    regler = RadSlider(Qt.Horizontal)
    regler.setRange(0, 10)
    qtbot.addWidget(regler)
    regler.show()
    ev = QWheelEvent(QPointF(5, 5), QPointF(5, 5), QPoint(0, 0), QPoint(0, 120), Qt.NoButton, Qt.NoModifier,
                     Qt.NoScrollPhase, False)
    regler.wheelEvent(ev)
    assert regler.value() == 0 and not ev.isAccepted(), "ohne Fokus rollt das Rad die Leiste weiter"
    assert RadComboBox().insertPolicy() == RadComboBox.InsertPolicy.NoInsert


@pytest.mark.parametrize("farbe, text", [("#ffff00", "#000000"), ("#00aa00", "#000000"), ("#102030", "#ffffff")])
def test_farbknopf_hat_lesbaren_text(fenster, farbe, text):
    w = fenster.inspektor.felder["bindung.fadenfarbe"]
    w.setze_wert(farbe)
    assert f"color: {text};" in w.eingabe.styleSheet() and ":disabled" in w.eingabe.styleSheet()


def test_vorher_bild_faengt_fehler_ab(fenster, tmp_path):
    class Kaputt(BuchMitMassen):
        def spread_images(self, idx, dpi):
            raise RuntimeError("Seite kaputt")
    fenster._buch_lader = Kaputt
    fenster.pdf_laden(pdf(tmp_path))
    assert fenster._vorher_roh is None


# ------------------------------------------------------------------ MED-34
def test_gerahmt_beachtet_das_auto_verhaeltnis():
    b, h, *_ = vorschau_modul.rahmen_geometrie(100, 100, "auto", auto_verhaeltnis=2.0)
    assert b == 2 * h
    assert vorschau_modul.rahmen_geometrie(100, 100, "auto")[0:2] == vorschau_modul.rahmen_geometrie(100, 100, "3:2")[0:2]


def test_vorher_rahmen_nutzt_das_auto_verhaeltnis_des_bogens(fenster, tmp_path):
    fenster.pdf_laden(pdf(tmp_path))
    fenster.verlauf.aendern("bild.format", "auto")
    v = fenster._rahmen[3]
    assert v and v > 1.0, "zwei Seiten nebeneinander: breiter als hoch"
    fenster.verlauf.aendern("bild.look", "haptisch")
    assert fenster._rahmen[3] is None, "Haptisch nimmt 3:2"


def test_zoom_ist_begrenzt(qtbot):
    v = vorschau_modul.Vorschau()
    qtbot.addWidget(v)
    v.setze_vorher(QImage(100, 100, QImage.Format_RGB32))
    for _ in range(80):
        v.zoomen(2.0)
    assert v.view.transform().m11() <= v.view.ZOOM_MAX + 1e-6
    for _ in range(80):
        v.zoomen(0.5)
    assert v.view.transform().m11() >= v.view.ZOOM_MIN - 1e-6


def test_nachher_weg_faellt_auf_vorher_zurueck(qtbot):
    v = vorschau_modul.Vorschau()
    qtbot.addWidget(v)
    v.setze_vorher(QImage(10, 10, QImage.Format_RGB32))
    v.setze_nachher(QImage(10, 10, QImage.Format_RGB32))
    v.zeige("nachher")
    v.setze_nachher(None)
    assert v.modus == "vorher" and v.hat_bild()


def test_kapseln_ueberlappen_bei_schmalem_fenster_nicht(qtbot):
    v = vorschau_modul.Vorschau()
    qtbot.addWidget(v)
    v.resize(960, 600)
    v.show()
    v.setze_vorher(QImage(10, 10, QImage.Format_RGB32))
    v.hinweis_setzen("Vorschau wird gerechnet …  noch ca. 12 s  ·  " + CPU_TEXT)
    v.format_setzen("Auto · PNG · 4000 px")
    v._pillen_setzen()
    assert not v.hinweis_pille.geometry().intersects(v.kopf.geometry())
    assert not v.format_pille.geometry().intersects(v.zoom_pille.geometry())


def test_klappenlinie_bleibt_links_vom_falz(fenster, tmp_path):
    fenster.pdf_laden(pdf(tmp_path))
    fenster.verlauf.aendern("cover.klappen", "beide")
    fenster.verlauf.aendern("cover.klappen_breite_mm", 300.0)
    for bogen in (0, len(fenster.buch.spreads) - 1):                # vorne am ersten, hinten am letzten Bogen
        fenster.bogen_setzen(bogen)
        linien = fenster.ansichten["boegen"].hilfslinien("cover.klappen_breite_mm")
        assert [x for _, x, _ in linien] == [0.5]


def test_ziehen_eines_schiebers_schaltet_von_nachher_auf_vorher_um(fenster, tmp_path):
    fenster.pdf_laden(pdf(tmp_path))
    fenster._vorschau_ticket = 1
    fenster._bei_fertig(1, Image.new("RGB", (8, 8)))
    fenster.vorschau.zeige("nachher")                                # der Nutzer wählt Nachher selbst
    assert fenster.vorschau.modus == "nachher"
    fenster._ziehen_feld("bild.buchgroesse_pct")
    assert fenster.vorschau.modus == "vorher", "die Hilfslinien gehören zu Vorher"


# ------------------------------------------------------------------ MED-35
def test_kontrastsuche_haelt_bei_reinem_schwarz_und_weiss_an():
    assert stil._verschieben("#000000", "#000000", 4.5, -1) == "#000000"      # kann nicht dunkler werden
    assert stil._verschieben("#ffffff", "#ffffff", 4.5, 1) == "#ffffff"
    assert stil.akzent_fuer("#000000", False) and stil.akzent_fuer("#ffffff", True)


def test_stil_setzt_fusion_nur_einmal(qtbot, monkeypatch):
    app = QApplication.instance()
    stil.anwenden(app, "hell")
    aufrufe = []
    monkeypatch.setattr(app, "setStyle", lambda s: aufrufe.append(s))
    stil.anwenden(app, "dunkel")
    assert aufrufe == []
    stil.anwenden(app, "hell")


def test_toggle_fokusring_passt_ins_widget(qtbot):
    t = stil.Toggle("Auto")
    qtbot.addWidget(t)
    assert t.sizeHint().height() >= t.HOEHE + 2 * t.RING and t.minimumHeight() >= t.HOEHE + 2 * t.RING


# ------------------------------------------------------------------ MED-36
def test_rezeptkarte_mit_beschaedigtem_beispielbild_gilt_als_fehlend(tmp_path, monkeypatch):
    from bindify_qt.inspektor import RezeptKarte
    (tmp_path / "presets").mkdir()
    (tmp_path / "presets" / "kaputt.png").write_bytes(b"kein png")
    monkeypatch.setattr(stil, "RESSOURCEN", tmp_path)
    k = RezeptKarte("Name", "Text", "boegen", "kaputt")
    assert k.bild is None and k.bild_fehlt
    k.setFixedWidth(1)
    k.grab()                                                               # kein Absturz, keine Division durch 0


def test_format_hinweis_nur_in_der_bogenansicht(fenster, tmp_path):
    fenster.pdf_laden(pdf(tmp_path))
    fenster.verlauf.aendern("bild.format", "10:1")                        # sehr breit: das Buch wird kleiner als gewünscht
    fenster.verlauf.aendern("bild.look", "repro")
    assert not fenster.inspektor.format_hinweis.isHidden() and fenster.inspektor.format_hinweis.text()
    fenster.ansicht_waehlen("anordnung")
    assert fenster.inspektor.format_hinweis.isHidden()


# ------------------------------------------------------------------ MED-38
def test_lange_namen_sprengen_das_layout_nicht(fenster):
    assert fenster.titel_label.sizePolicy().horizontalPolicy().name == "Ignored"
    assert fenster.statuszeile.sizePolicy().horizontalPolicy().name == "Ignored"
    breite = fenster.sizeHint().width()
    fenster.meldung("x" * 600)
    fenster.titel_label.setText("y" * 600)
    assert fenster.sizeHint().width() <= breite + 5


def test_ctrl_enter_vom_ziffernblock_rendert_die_vorschau(fenster):
    tasten = [k.toString() for k in fenster.aktion_rendern["vorschau"].shortcuts()]
    assert tasten == ["Ctrl+Return", "Ctrl+Enter"]


def test_strg_z_im_textfeld_gehoert_dem_feld(fenster, monkeypatch):
    fenster.verlauf.aendern("kamera.neigung", 40.0)
    feld = QLineEdit()
    feld.insert("abc")
    monkeypatch.setattr(fenster, "_textfeld_im_fokus", lambda: feld)
    fenster._rueckgaengig()
    assert feld.text() == "" and fenster.verlauf.kann_rueckgaengig, "das Feld nimmt zurück, nicht der Verlauf"
    fenster._rueckgaengig()                                                # nichts mehr im Feld: jetzt der Verlauf
    assert not fenster.verlauf.kann_rueckgaengig


# ------------------------------------------------------------------ LOW-13: Merker
def test_merker_speichert_atomar_und_merkt_werte(tmp_path):
    datei = str(tmp_path / "sub" / "m.json")
    m = Merker(datei)
    m.werte_setzen({"ansicht": "stehend", "leistenbreiten": {"boegen": 300}})
    m.wert_setzen("auto_vorschau", False)
    assert [n for n in os.listdir(tmp_path / "sub")] == ["m.json"], "keine Hilfsdatei bleibt liegen"
    m2 = Merker(datei)
    assert (m2.wert("ansicht"), m2.wert("auto_vorschau"), m2.wert("leistenbreiten")) == ("stehend", False, {"boegen": 300})


def test_merker_merken_prueft_keine_dateien_und_entdoppelt(tmp_path, monkeypatch):
    m = Merker(str(tmp_path / "m.json"))
    monkeypatch.setattr(os.path, "isfile", lambda p: (_ for _ in ()).throw(AssertionError("isfile beim Merken")))
    m.zuletzt_merken(str(tmp_path / "a.pdf"))
    m.zuletzt_merken(str(tmp_path / "x" / ".." / "a.pdf"))                 # gleiche Datei, andere Schreibweise
    assert len(m._liste()) == 1


def test_fenster_stellt_gemerkte_ansicht_leiste_schema_und_automatik_wieder_her(qtbot, tmp_path):
    datei = str(tmp_path / "m.json")
    f = Hauptfenster(dienst_fabrik=StummerDienst, merker=Merker(datei))
    qtbot.addWidget(f)
    f.schema_waehlen("dunkel")
    f.aktion_auto_vorschau.setChecked(False)
    f.ansicht_waehlen("stehend")
    f.close()
    g = Hauptfenster(dienst_fabrik=StummerDienst, merker=Merker(datei))
    qtbot.addWidget(g)
    try:
        assert g.aktive_ansicht.name == "stehend" and not g.aktion_auto_vorschau.isChecked()
        assert g.aktion_schema["dunkel"].isChecked()
    finally:
        stil.anwenden(QApplication.instance(), "hell")


# ------------------------------------------------------------------ LOW-15, LOW-16
def test_kommandozeilendateien_ohne_optionen(tmp_path):
    p = pdf(tmp_path)
    assert app_modul.dateien_aus_argumenten(["bindify", "--version", "-psn_0_12345", p, str(tmp_path / "weg.pdf")]) == [p]


def test_file_open_ereignis_oeffnet_die_datei(qtbot, tmp_path):
    app = QApplication.instance()
    oeffner = app_modul.DateiOeffner(app)
    try:
        geoeffnet = []

        class F:
            def dateien_oeffnen(self, pfade):
                geoeffnet.append(list(pfade))
        p = pdf(tmp_path)
        QApplication.sendEvent(app, QFileOpenEvent(p))                       # vor dem Fenster: merkt sich den Pfad
        assert geoeffnet == [] and oeffner.wartend == [p]
        oeffner.fenster_setzen(F())
        assert geoeffnet == [[p]]
        QApplication.sendEvent(app, QFileOpenEvent(p))
        qtbot.waitUntil(lambda: geoeffnet == [[p], [p]], timeout=2000)
    finally:
        app.removeEventFilter(oeffner)
        oeffner.deleteLater()


def test_selftest_laeuft_durch():
    r = subprocess.run([sys.executable, "-X", "faulthandler", "-m", "bindify_qt", "--selftest"], cwd=WURZEL,
                       env={**os.environ, "QT_QPA_PLATFORM": "offscreen"}, capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stdout + r.stderr[-800:]
    assert "Selbsttest bestanden" in r.stdout


def test_alle_icons_liegen_vor():
    assert stil.fehlende_icons() == [] and stil.RESSOURCEN.is_absolute()


# ------------------------------------------------------------------ LOW-18
def test_dropflaeche_klick_braucht_druecken_und_loslassen_auf_der_flaeche(qtbot):
    d = DropFlaeche()
    qtbot.addWidget(d)
    d.resize(200, 100)
    klicks = []
    d.geklickt.connect(lambda: klicks.append(1))

    def maus(typ, pos):
        return QMouseEvent(typ, QPointF(pos), QPointF(pos), Qt.LeftButton,
                           Qt.LeftButton if typ == QEvent.MouseButtonPress else Qt.NoButton, Qt.NoModifier)
    d.mouseReleaseEvent(maus(QEvent.MouseButtonRelease, QPoint(5, 5)))       # kein Drücken auf der Fläche
    d.mousePressEvent(maus(QEvent.MouseButtonPress, QPoint(5, 5)))
    d.mouseReleaseEvent(maus(QEvent.MouseButtonRelease, QPoint(500, 500)))   # woanders losgelassen
    assert klicks == []
    d.mousePressEvent(maus(QEvent.MouseButtonPress, QPoint(5, 5)))
    d.mouseReleaseEvent(maus(QEvent.MouseButtonRelease, QPoint(6, 6)))
    assert klicks == [1]


def test_dropflaeche_hebt_sich_beim_darueber_ziehen_hervor(qtbot, tmp_path):
    from PySide6.QtCore import QMimeData, QUrl
    from PySide6.QtGui import QDragEnterEvent, QDragLeaveEvent
    d = DropFlaeche()
    qtbot.addWidget(d)
    m = QMimeData()
    m.setUrls([QUrl.fromLocalFile(pdf(tmp_path))])
    d.dragEnterEvent(QDragEnterEvent(QPoint(5, 5), Qt.CopyAction, m, Qt.LeftButton, Qt.NoModifier))
    assert d.property("ziehen") is True
    d.dragLeaveEvent(QDragLeaveEvent())
    assert d.property("ziehen") is False


def test_auto_feld_zeigt_auto_im_zahlenfeld_und_merkt_den_alten_wert(fenster):
    w = fenster.inspektor.felder["export.pixel"]
    w.setze_wert(None)
    assert w.feld.text().startswith("Auto") and not w.feld.isEnabled()
    assert w.feld.text() == f"Auto ({fenster.einst.als_render_optionen(0)['pixels']} px)"   # Auto zeigt, was es liefert
    w.setze_wert(2500)
    assert w.feld.text().startswith("2500") and w.feld.isEnabled() and w.feld.specialValueText() == ""
    w.setze_wert(w.feld.minimum())                                         # ein echter Minimalwert ist nicht „Auto“
    assert w.feld.text() != "Auto" and w.feld.text().startswith(str(w.feld.minimum()))
    seiten = fenster.inspektor.felder["cover.klappen_seite"]               # kein Auto-Startwert hinterlegt
    seiten.setze_wert(4)
    seiten.auto.setChecked(True)
    seiten.auto.setChecked(False)
    assert seiten.feld.value() == 4, "ohne Startwert kehrt das Feld zum letzten Wert zurück"
    seiten.setze_wert(1)                                                    # Minimum, Auto aus: zeigt 1, nicht „Auto“
    assert seiten.feld.text() == "1"


def test_datei_feld_bricht_um_und_zeigt_den_pfad_als_tooltip(fenster):
    w = fenster.inspektor.felder["seiten.einleger_bild"]
    w.setze_wert("/ein/sehr/langer/pfad/zum/bild.png")
    assert w.eingabe.wordWrap() and w.eingabe.text() == "bild.png" and "/ein/sehr/langer" in w.eingabe.toolTip()


# ------------------------------------------------------------------ LOW-19
def test_fehlermeldung_bleibt_nach_fehler_aber_geht_bei_undo_und_wechsel(fenster, tmp_path):
    fenster.pdf_laden(pdf(tmp_path))
    i = fenster.inspektor
    i._geaendert("bild.format", "kaputt")
    assert not i.meldung.isHidden(), "die Meldung zum Fehler bleibt stehen"
    fenster.verlauf.aendern("kamera.neigung", 40.0)
    fenster.verlauf.rueckgaengig()
    assert i.meldung.isHidden(), "Undo räumt sie weg"
    i._geaendert("bild.format", "kaputt")
    fenster.bogen_setzen(1)
    assert i.meldung.isHidden(), "Bogenwechsel auch"


# ------------------------------------------------------------------ LOW-22
def test_automatik_wieder_an_rechnet_sofort(fenster, tmp_path):
    fenster.pdf_laden(pdf(tmp_path))
    n = len(fenster.dienst.tickets)
    fenster.aktion_auto_vorschau.setChecked(True)
    assert len(fenster.dienst.tickets) == n + 1


def test_abbrechen_ist_schon_waehrend_der_entprellung_sichtbar(mit_vorschau, tmp_path):
    f = mit_vorschau
    f.pdf_laden(pdf(tmp_path))
    assert not f.abbrechen_knopf.isHidden()
    f.abbrechen_knopf.click()
    assert "abgebrochen" in f.statuszeile.text() and not f.abbrechen_knopf.isEnabled()
    assert f.dienst.abgebrochen >= 1


def test_format_pille_schreibt_auto_gross(fenster):
    fenster.verlauf.aendern("bild.format", "auto")
    assert fenster.vorschau.format_label.text().startswith("Auto · ")


def test_leistenbreite_wird_nie_negativ(fenster):
    fenster._leistenbreite_setzen(10 ** 6)
    assert all(b >= 0 for b in fenster.centralWidget().sizes())


# ------------------------------------------------------------------ Verlauf.aendern_mehrere
def test_aendern_mehrere_ist_ein_schritt_und_eine_meldung():
    from bindify.verlauf import Verlauf
    e = Einstellungen()
    v = Verlauf(e)
    meldungen = []
    v.bei_aenderung(lambda: meldungen.append(1))
    v.aendern_mehrere([("kamera.neigung", 40.0), ("kamera.drehung", 10.0)])
    assert (e.kamera.neigung, e.kamera.drehung) == (40.0, 10.0) and len(meldungen) == 1 and len(v._rueck) == 1
    v.rueckgaengig()
    assert e.kamera.neigung != 40.0


def test_beenden_im_hauptfenster_ruft_den_abbau_der_ansichten(fenster):
    gerufen = []
    for a in fenster.ansichten.values():
        a.abbauen = lambda a=a: gerufen.append(a.name)
    fenster.close()
    assert sorted(gerufen) == ["anordnung", "boegen", "stehend"]


def test_lange_abschnittstitel_verbreitern_den_inspektor_nicht(fenster, qtbot):
    """Step 6: „Umschlag (Material und Klappen: Vorgabe für neue Broschüren, Rest für alle)“ in der Anordnung brach nicht
    um und schob die rechte Spalte des Inspektors aus dem Bild."""
    fenster.ansicht_waehlen("anordnung")
    kopf = fenster.inspektor.abschnitte["papier"].kopf
    assert "Vorgabe" in kopf.text() and kopf.wordWrap()
    assert kopf.minimumSizeHint().width() < 300
