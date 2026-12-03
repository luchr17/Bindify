"""Politur (S10): Rückgängig-Schritte, Zusatzzustand Anordnung, Drop, Tooltips, Zuletzt-Liste, Fenstergröße, Hell/Dunkel,
Hooks je Ansicht. Offscreen, ohne Render-Dienst und ohne Blender."""
import json
import os
import types

import pytest
from PIL import Image
from PySide6.QtCore import QMimeData, QPoint, QPointF, Qt, QUrl
from PySide6.QtGui import QDropEvent, QKeySequence
from PySide6.QtWidgets import QAbstractButton, QApplication, QPushButton

from bindify import texte
from bindify_qt import stil
from bindify_qt.hauptfenster import Hauptfenster
from bindify_qt.merker import Merker
from tests.qt.test_ansicht_anordnung import MASSE, BuchMitCover, StummerDienst, griff_ziehen, pdf, ziehe, zwei_buecher
from tests.qt.test_ansicht_stehend import szene_punkt, ziehen
from tests.qt.test_hauptfenster import FakeDialoge


def schritte(f):
    return len(f.verlauf._rueck)


class Dialoge(FakeDialoge):
    def __init__(self):
        super().__init__()
        self.pdf = None

    def dateien_oeffnen(self, parent):
        return [self.pdf] if self.pdf else []


def bauen(qtbot, merker=None, dialoge=None):
    f = Hauptfenster(buch_lader=BuchMitCover, dienst_fabrik=lambda **r: StummerDienst(),
                     dialoge=dialoge or Dialoge(), merker=merker)
    qtbot.addWidget(f)
    f.aktion_auto_vorschau.setChecked(False)
    f.ansichten["anordnung"].masse_fn = lambda pdf_, einst: dict(MASSE)
    f.resize(1280, 800)
    f.show()
    QApplication.processEvents()
    return f


@pytest.fixture
def fenster(qtbot):
    return bauen(qtbot)


@pytest.fixture
def anordnung(fenster):
    fenster.ansicht_waehlen("anordnung")
    return fenster.ansichten["anordnung"]


# ------------------------------------------------------------------------------------------ ein Drag = ein Schritt
def test_schieber_ziehen_ist_ein_schritt(fenster):
    w = fenster.inspektor.felder["licht.hoehe"]
    n = schritte(fenster)
    w.regler.sliderPressed.emit()
    for k in range(1, 6):
        w.regler.setValue(w.regler.value() + k)
    w.regler.sliderReleased.emit()
    assert schritte(fenster) == n + 1
    fenster.verlauf.rueckgaengig()
    assert schritte(fenster) == n


def test_stehend_ziehen_ist_ein_schritt(fenster):
    fenster.ansicht_waehlen("stehend")
    a = fenster.ansichten["stehend"]
    n = schritte(fenster)
    ziehen(a, "plan", "Hauptlicht", szene_punkt(a, "plan", 70.0, fenster.einst.stehend.hauptlicht.el, 1.0))
    assert schritte(fenster) == n + 1


def test_anordnung_ziehen_ist_ein_schritt(fenster, anordnung, tmp_path):
    anordnung.buch_hinzufuegen(pdf(tmp_path, "a.pdf"))
    n = schritte(fenster)
    griff_ziehen(anordnung, 0, 45.0, shift=True)
    assert schritte(fenster) == n + 1 and anordnung.modell.buecher[0]["drehung_grad"] == 45.0
    ziehe(anordnung, 0, anordnung.modell.mitte_der_zelle(1, 1))
    assert schritte(fenster) == n + 2 and anordnung.modell.buecher[0]["zelle"] == (1, 1)


def test_abgelehnte_geste_nach_look_aenderung_ist_kein_schritt(fenster, anordnung, tmp_path):
    anordnung.buch_hinzufuegen(pdf(tmp_path, "a.pdf"))
    fenster.verlauf.aendern("bild.look", "haptisch")              # ändert „global“ der Anordnung, nicht ihren Inhalt
    n = schritte(fenster)
    assert anordnung._aendern(lambda: False) is False
    assert schritte(fenster) == n


# ------------------------------------------------------------------------------------------ Zusatzzustand
def test_projekt_oeffnen_rueckgaengig_wiederholen_stellt_anordnung_her(qtbot, fenster, anordnung, tmp_path):
    zwei_buecher(anordnung, tmp_path)
    fenster.dialoge.projekt = str(tmp_path / "p.bindify")
    fenster.projekt_speichern()
    for i in (1, 0):                                              # leeren, dann das Projekt öffnen
        anordnung.waehle(i)
        anordnung.entfernen()
    assert anordnung.modell.buecher == []
    n = schritte(fenster)
    fenster.projekt_oeffnen()
    assert len(anordnung.modell.buecher) == 2 and schritte(fenster) == n + 1
    fenster.verlauf.rueckgaengig()
    assert anordnung.modell.buecher == [], "Rückgängig nimmt die Anordnung aus dem Projekt mit zurück"
    fenster.verlauf.wiederholen()
    assert len(anordnung.modell.buecher) == 2, "Wiederholen stellt sie wieder her"


def test_alte_anordnungsdatei_oeffnen_laesst_die_einstellungen_stehen(fenster, tmp_path):
    import anordnung as alt
    fenster.verlauf.aendern("licht.hoehe", 41.0)
    daten = {"spalten": 2, "reihen": 1, "abstand_mm": 40.0, "mindestabstand_mm": 15.0, "buecher": []}
    datei = tmp_path / "Raster.bindify.json"
    alt.speichern(daten, str(datei))
    fenster.dialoge.projekt = str(datei)
    fenster.projekt_oeffnen()
    assert fenster.einst.licht.hoehe == 41.0
    assert fenster.aktive_ansicht.name == "anordnung" and fenster.anordnung["spalten"] == 2


def test_pdf_aendern_ersetzt_pdf_und_ist_ein_schritt(fenster, anordnung, tmp_path):
    anordnung.buch_hinzufuegen(pdf(tmp_path, "a.pdf"))
    neu = pdf(tmp_path, "b.pdf")
    n = schritte(fenster)
    assert anordnung.pdf_aendern(0, neu)
    assert anordnung.modell.buecher[0]["pdf"] == neu and schritte(fenster) == n + 1
    fenster.verlauf.rueckgaengig()
    assert os.path.basename(anordnung.modell.buecher[0]["pdf"]) == "a.pdf"


def test_buch_einstellung_je_broschuere_ist_ein_schritt(fenster, anordnung, tmp_path):
    zwei_buecher(anordnung, tmp_path)
    anordnung.waehle(1)
    n = schritte(fenster)
    box = anordnung.f_buch["klappen"]
    box.setCurrentIndex(box.findData("vorne"))
    box.activated.emit(box.currentIndex())
    assert anordnung.modell.buecher[1]["einstellungen"]["klappen"] == "vorne"
    assert anordnung.modell.buecher[0]["einstellungen"]["klappen"] != "vorne"
    assert schritte(fenster) == n + 1
    fenster.verlauf.rueckgaengig()
    assert anordnung.modell.buecher[1]["einstellungen"]["klappen"] != "vorne"


# ------------------------------------------------------------------------------------------ Drop, Ansicht-Hooks
def test_mehrere_pdfs_in_der_anordnung_sind_eine_aenderung(fenster, anordnung, tmp_path):
    pfade = [pdf(tmp_path, f"{n}.pdf") for n in "abc"]
    n = schritte(fenster)
    fenster.pdfs_ablegen(pfade)
    assert [os.path.basename(b["pdf"]) for b in anordnung.modell.buecher] == ["a.pdf", "b.pdf", "c.pdf"]
    assert schritte(fenster) == n + 1 and fenster.buch is None
    fenster.verlauf.rueckgaengig()
    assert anordnung.modell.buecher == []


def test_drop_aufs_fenster_geht_an_die_aktive_ansicht(fenster, anordnung, tmp_path):
    m = QMimeData()
    m.setUrls([QUrl.fromLocalFile(pdf(tmp_path, f"{n}.pdf")) for n in "ab"])
    ev = QDropEvent(QPointF(50, 50), Qt.CopyAction, m, Qt.LeftButton, Qt.NoModifier)
    fenster.dropEvent(ev)
    assert len(anordnung.modell.buecher) == 2


def test_mehrere_pdfs_in_boegen_laedt_das_erste_und_sagt_es(fenster, tmp_path):
    a, b = pdf(tmp_path, "a.pdf"), pdf(tmp_path, "b.pdf")
    fenster.pdfs_ablegen([a, b])
    assert fenster.pdf == a and "erste PDF" in fenster.statuszeile.text()


def test_drop_flaeche_meldet_alle_pdfs_auf_einmal(fenster, tmp_path, qtbot):
    m = QMimeData()
    m.setUrls([QUrl.fromLocalFile(pdf(tmp_path, f"{n}.pdf")) for n in "ab"])
    ev = QDropEvent(QPointF(5, 5), Qt.CopyAction, m, Qt.LeftButton, Qt.NoModifier)
    with qtbot.waitSignal(fenster.drop_flaeche.pdfs_abgelegt) as sig:
        fenster.drop_flaeche.dropEvent(ev)
    assert len(sig.args[0]) == 2


def test_dateiname_und_menuetext_je_ansicht(fenster, tmp_path):
    fenster.pdf_laden(pdf(tmp_path, "Buch.pdf"))
    fenster.ansicht_waehlen("boegen")
    assert fenster.aktive_ansicht.dateiname("bogen", ".png") == "Buch_bogen001.png"
    assert fenster.aktion_rendern["bogen"].text() == "Dieser Bogen …"
    fenster.ansicht_waehlen("stehend")
    assert fenster.aktive_ansicht.dateiname("bogen", ".jpg") == "Buch_stehend.jpg"
    assert fenster.aktion_rendern["bogen"].text() == "Stehendes Buch …"
    fenster.ansicht_waehlen("anordnung")
    assert fenster.aktive_ansicht.dateiname("bogen", ".png") == "Anordnung.png"
    assert fenster.aktion_rendern["bogen"].text() == "Anordnung …"
    fenster.ansicht_waehlen("boegen")
    assert fenster.aktion_rendern["bogen"].text() == "Dieser Bogen …"


def test_vorschau_der_anordnung_braucht_kein_bogen_pdf(fenster, anordnung, tmp_path):
    angefordert = []
    fenster._dienst = type("D", (), {"vorschau": lambda s, a: angefordert.append(a) or None,
                                     "abbrechen": lambda s: None, "schliessen": lambda s: None})()
    anordnung.buch_hinzufuegen(pdf(tmp_path, "a.pdf"))
    fenster.rendern("vorschau")
    assert fenster.buch is None and len(angefordert) == 1 and angefordert[0].anordnung["buecher"]


def test_markierungen_aktualisieren_das_menue_ueber_die_oeffentliche_methode(fenster, tmp_path):
    fenster.pdf_laden(pdf(tmp_path, "Buch.pdf"))
    assert not fenster.aktion_rendern["markierte"].isEnabled()
    fenster.markierungen.add(1)
    fenster.aktionen_aktualisieren()
    assert fenster.aktion_rendern["markierte"].isEnabled()


def test_leistenbreite_je_ansicht_und_gemerkt(fenster):
    breiten = {}
    for name in ("boegen", "stehend", "anordnung"):
        fenster.ansicht_waehlen(name)
        breiten[name] = fenster.centralWidget().sizes()[0]
        assert abs(breiten[name] - fenster.ansichten[name].leiste_breite) <= 2, name
    fenster.centralWidget().setSizes([400, sum(fenster.centralWidget().sizes()) - 400])
    fenster.ansicht_waehlen("boegen")
    fenster.ansicht_waehlen("anordnung")
    assert abs(fenster.centralWidget().sizes()[0] - 400) <= 2


def test_anordnung_karten_stehen_oben_im_inspektor(fenster):
    fenster.ansicht_waehlen("anordnung")
    lay = fenster.inspektor._lay
    namen = [lay.itemAt(i).widget().name for i in range(lay.count())
             if getattr(lay.itemAt(i).widget(), "name", None) and not lay.itemAt(i).widget().isHidden()]
    assert namen[:2] == ["anordnung.raster", "anordnung.buch"]


def test_statuszeile_zeigt_bogen_und_broschueren(fenster, anordnung, tmp_path):
    fenster.ansicht_waehlen("boegen")
    assert fenster.info_label.text() == ""
    fenster.pdf_laden(pdf(tmp_path, "Buch.pdf"))
    assert fenster.info_label.text() == "Bogen 1/3"
    fenster.buch.page_w_mm, fenster.buch.page_h_mm = 148.0, 210.0
    fenster.bogen_geaendert.emit(0)
    assert fenster.info_label.text() == "Bogen 1/3 · 148×210 mm"
    fenster.ansicht_waehlen("anordnung")
    assert fenster.info_label.text() == "1 Broschüre"          # geladenes PDF wird die erste Broschüre
    anordnung.buch_hinzufuegen(pdf(tmp_path, "a.pdf"))
    assert fenster.info_label.text() == "2 Broschüren"


# ------------------------------------------------------------------------------------------ Kürzel, Menüs, Tooltips
def test_kuerzel_sind_belegt_und_eindeutig(fenster):
    soll = {"PDF öffnen …": QKeySequence.Open, "Projekt speichern …": QKeySequence.Save,
            "Rückgängig": QKeySequence.Undo}
    alle = [a for a in fenster.findChildren(type(fenster.aktion_oeffnen)) + fenster.actions()]
    for text, taste in soll.items():
        a = next(a for a in alle if a.text() == text)
        assert QKeySequence(taste) in a.shortcuts() or QKeySequence.keyBindings(taste)[0] in a.shortcuts()
    assert fenster.aktion_rendern["bogen"].shortcut().toString() == "Ctrl+R"
    assert fenster.aktion_rendern["vorschau"].shortcut().toString() == "Ctrl+Return"
    assert [a.shortcut().toString() for a in fenster.ansicht_aktionen] == ["Ctrl+1", "Ctrl+2", "Ctrl+3"]
    belegt = [k.toString() for a in set(alle) for k in a.shortcuts()]
    assert len(belegt) == len(set(belegt)), "keine doppelte Belegung"


def test_darstellung_menue_hat_zoom_und_erscheinungsbild(fenster):
    namen = [a.text().replace("&", "") for a in fenster.menuBar().actions()]
    assert "Darstellung" in namen
    ansicht = fenster.vorschau.view
    assert not any(a.isEnabled() for a in fenster.aktion_zoom), "auf der leeren Fläche gibt es nichts zu zoomen"
    from PySide6.QtGui import QImage
    fenster.vorschau.setze_vorher(QImage(40, 30, QImage.Format_RGB32))
    assert all(a.isEnabled() for a in fenster.aktion_zoom)
    ansicht.einpassen()
    fenster.aktion_zoom[0].trigger()
    assert not ansicht.angepasst
    fenster.aktion_zoom[2].trigger()
    assert ansicht.angepasst
    assert set(fenster.aktion_schema) == {None, "hell", "dunkel"}


def _wirksamer_tooltip(w):
    while w is not None:
        if w.toolTip():
            return w.toolTip()
        w = w.parentWidget()
    return ""


@pytest.mark.parametrize("ansicht", ["boegen", "stehend", "anordnung"])
def test_jeder_sichtbare_knopf_hat_einen_tooltip(fenster, tmp_path, ansicht):
    fenster.pdf_laden(pdf(tmp_path, "Buch.pdf"))
    fenster.ansicht_waehlen(ansicht)
    if ansicht == "anordnung":
        fenster.ansichten["anordnung"].buch_hinzufuegen(pdf(tmp_path, "a.pdf"))
    for ab in fenster.inspektor.abschnitte.values():
        ab.erweitert_knopf.setChecked(True)
    QApplication.processEvents()
    ohne = [(type(b).__name__, b.objectName(), b.text()) for b in fenster.findChildren(QAbstractButton)
            if b.isVisibleTo(fenster) and not _wirksamer_tooltip(b)]
    assert ohne == []


def test_alle_ansichts_texte_sind_kurz_und_vollstaendig():
    for ansicht, t in texte.TEXTE_ANSICHTEN.items():
        for schluessel, text in t.items():
            assert text.strip(), (ansicht, schluessel)
            if schluessel.startswith("tipp"):
                assert len(text) <= 120, (ansicht, schluessel)
    assert set(texte.RENDERN_TEXTE["boegen"]) == {"vorschau", "bogen", "markierte", "buch"}


# ------------------------------------------------------------------------------------------ Merker
def test_zuletzt_liste_rundreise(qtbot, tmp_path):
    datei = str(tmp_path / "z.json")
    a, b = pdf(tmp_path, "a.pdf"), pdf(tmp_path, "b.pdf")
    f = bauen(qtbot, Merker(datei))
    f.pdf_laden(a)
    f.pdf_laden(b)
    f.pdf_laden(a)
    assert Merker(datei).zuletzt() == [a, b]
    f2 = bauen(qtbot, Merker(datei))
    f2.zuletzt_menue.aboutToShow.emit()
    eintraege = [x.text() for x in f2.zuletzt_menue.actions() if x.text()]
    assert eintraege[:2] == ["a.pdf", "b.pdf"] and eintraege[-1] == "Liste leeren"
    f2.zuletzt_menue.actions()[1].trigger()
    assert f2.pdf == b


def test_zuletzt_liste_kennt_projekte_und_vergisst_geloeschte(qtbot, tmp_path):
    datei = str(tmp_path / "z.json")
    f = bauen(qtbot, Merker(datei))
    f.dialoge.projekt = str(tmp_path / "p.bindify")
    f.projekt_speichern()
    p = Merker(datei)
    assert p.zuletzt() == [f.dialoge.projekt]
    f.zuletzt_oeffnen(f.dialoge.projekt)
    os.remove(f.dialoge.projekt)
    assert Merker(datei).zuletzt() == []
    f.zuletzt_oeffnen(f.dialoge.projekt)
    assert "gibt es nicht mehr" in f.statuszeile.text()


def test_zuletzt_liste_uebernimmt_die_alte_liste_nur_lesend(tmp_path):
    alt = tmp_path / "zuletzt.json"
    pdf_ = pdf(tmp_path, "x.pdf")
    alt.write_text(json.dumps([pdf_, "/gibt/es/nicht.pdf"]), encoding="utf-8")
    vorher = alt.read_text(encoding="utf-8")
    m = Merker(str(tmp_path / "neu.json"), alt=str(alt))
    assert m.zuletzt() == [pdf_]
    m.zuletzt_merken(pdf_)
    assert alt.read_text(encoding="utf-8") == vorher


def test_merker_ohne_pfad_schreibt_nichts(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    m = Merker()
    m.zuletzt_merken(pdf(tmp_path, "a.pdf"))
    m.geometrie_setzen("abc")
    assert sorted(os.listdir(tmp_path)) == ["a.pdf"]


def test_kaputte_merkerdatei_ist_kein_fehler(tmp_path):
    datei = tmp_path / "z.json"
    datei.write_text("{kaputt", encoding="utf-8")
    m = Merker(str(datei))
    assert m.zuletzt() == [] and m.geometrie() is None


def test_fenstergroesse_wird_gemerkt(qtbot, tmp_path):
    datei = str(tmp_path / "z.json")
    f = bauen(qtbot, Merker(datei))
    f.resize(1111, 777)
    QApplication.processEvents()
    f.close()
    assert Merker(datei).geometrie()
    f2 = Hauptfenster(buch_lader=BuchMitCover, dienst_fabrik=lambda **r: StummerDienst(), dialoge=Dialoge(),
                      merker=Merker(datei))
    qtbot.addWidget(f2)
    # Qt begrenzt die Größe auf den Bildschirm; offscreen ist er klein. Wichtig: nicht mehr die Standardgröße.
    assert (f2.width(), f2.height()) != (1280, 820)


# ------------------------------------------------------------------------------------------ Hell/Dunkel
def test_szenen_folgen_dem_farbschema(qtbot, fenster, anordnung, tmp_path):
    app = QApplication.instance()
    anordnung.buch_hinzufuegen(pdf(tmp_path, "a.pdf"))
    fenster.ansicht_waehlen("stehend")
    try:
        stil.anwenden(app, "hell")
        QApplication.processEvents()
        hell = (anordnung.view.backgroundBrush().color().name(),
                fenster.ansichten["stehend"].plan_ansicht.backgroundBrush().color().name())
        stil.anwenden(app, "dunkel")
        QApplication.processEvents()
        dunkel = (anordnung.view.backgroundBrush().color().name(),
                  fenster.ansichten["stehend"].plan_ansicht.backgroundBrush().color().name())
        assert hell[0] != dunkel[0] and hell[1] != dunkel[1]
        assert dunkel[0] == stil.DUNKEL.leinwand and dunkel[1] == stil.DUNKEL.leinwand
    finally:
        stil.anwenden(app, "hell")


def test_erscheinungsbild_menue_wirkt_und_folgt_dem_system_nur_bei_system(fenster):
    app = QApplication.instance()
    try:
        fenster.schema_waehlen("dunkel")
        assert stil.aktuell().dunkel and app._bindify_schema == "dunkel"
        fenster.schema_waehlen("hell")
        assert not stil.aktuell().dunkel
        fenster.schema_waehlen(None)
        assert app._bindify_schema is None
    finally:
        stil.anwenden(app, "hell")


def test_icons_haben_mindestens_doppelte_pixeldichte():
    pm = stil.pixmap("plus", "#000000", 16)
    assert pm.devicePixelRatio() >= 2 and pm.width() >= 32


# ------------------------------------------------------------------------------------------ Vorschau wie Export
def test_wie_export_flacht_fuer_jpeg_und_pdf_ab_und_zeigt_transparenz_bei_png():
    from bindify_qt.vorschau import wie_export
    transparent = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    for fmt in ("JPEG", "PDF"):
        bild = wie_export(transparent, fmt, 80)
        assert bild.mode == "RGB" and bild.getpixel((5, 5)) == (255, 255, 255)
    png = wie_export(transparent, "PNG")
    assert png.getpixel((5, 5)) != png.getpixel((20, 5)), "Transparenz erscheint als Schachbrett"
    deckend = Image.new("RGB", (8, 8), (10, 20, 30))
    assert wie_export(deckend, "PNG").getpixel((1, 1)) == (10, 20, 30)


def test_wie_export_jpeg_komprimiert_je_nach_qualitaet():
    from bindify_qt.vorschau import wie_export
    rausch = Image.effect_noise((64, 64), 80).convert("RGB")
    hoch, tief = wie_export(rausch, "JPEG", 100), wie_export(rausch, "JPEG", 10)
    assert hoch.tobytes() != tief.tobytes() and tief.tobytes() != rausch.tobytes()


def test_vorschau_zeigt_format_dateiformat_und_groesse(fenster, tmp_path):
    fenster.pdf_laden(pdf(tmp_path, "Buch.pdf"))
    fenster.verlauf.aendern("bild.format", "4:5")
    fenster.verlauf.aendern("export.dateiformat", "JPEG")
    assert fenster.vorschau.format_label.text().startswith("4:5 · JPEG · ")
    assert fenster.vorschau.format_label.toolTip()
    fenster.ansicht_waehlen("stehend")
    assert fenster.vorschau.format_label.text().startswith("4:5 · JPEG")


def test_fertige_vorschau_bekommt_das_exportformat(qtbot, tmp_path):
    from PySide6.QtGui import QColor
    f = bauen(qtbot)
    f.verlauf.aendern("export.dateiformat", "JPEG")
    f.pdf_laden(pdf(tmp_path, "Buch.pdf"))
    f._vorschau_ticket = 7
    f._bei_fertig(7, Image.new("RGBA", (40, 30), (0, 0, 0, 0)))
    assert QColor(f.vorschau.nachher.pixel(3, 3)).name() == "#ffffff"


@pytest.mark.parametrize("format_", ["4:5", "21:9", "1:1"])
def test_vorschau_auftrag_traegt_das_bildformat_in_jeder_ansicht(fenster, anordnung, tmp_path, format_):
    fenster.pdf_laden(pdf(tmp_path, "Buch.pdf"))
    anordnung.buch_hinzufuegen(pdf(tmp_path, "a.pdf"))
    fenster.verlauf.aendern("bild.format", format_)
    for name in ("boegen", "stehend"):
        fenster.ansicht_waehlen(name)
        (auftrag,) = fenster.aktive_ansicht.auftraege("vorschau")
        assert auftrag.optionen["format"] == format_, name
    fenster.ansicht_waehlen("anordnung")
    (auftrag,) = fenster.aktive_ansicht.auftraege("vorschau")
    assert auftrag.anordnung["global"]["format"] == format_


# ------------------------------------------------------------------------------------------ Mitte nie leer bei Inhalt
def test_stehend_zeigt_das_cover_statt_der_drop_flaeche(fenster, tmp_path):
    fenster.pdf_laden(pdf(tmp_path, "Buch.pdf"))
    fenster.ansicht_waehlen("stehend")
    v = fenster.vorschau
    assert v.vorher is not None and v.flaechen.currentWidget() is v.view
    assert v.drop_flaeche.isHidden() or v.flaechen.currentWidget() is not v.drop_flaeche


def test_stehend_ohne_seitenbild_zeigt_einen_hinweis(qtbot, tmp_path):
    from tests.qt.test_hauptfenster import FakeBuch                    # hat kein page_image
    f = Hauptfenster(buch_lader=FakeBuch, dienst_fabrik=lambda **r: StummerDienst(), dialoge=Dialoge())
    qtbot.addWidget(f)
    f.aktion_auto_vorschau.setChecked(False)
    f.ansicht_waehlen("stehend")
    assert f.vorschau.flaechen.currentWidget() is f.vorschau.drop_flaeche, "ohne PDF: Drop-Fläche"
    f.pdf_laden(pdf(tmp_path, "Buch.pdf"))
    assert f.vorschau.flaechen.currentWidget() is f.vorschau.platzhalter
    assert f.vorschau.platzhalter.text() == texte.VORSCHAU_LEER
    f.vorschau.setze_nachher(Image_qt())
    f.vorschau.zeige("nachher")
    assert f.vorschau.flaechen.currentWidget() is f.vorschau.view


def Image_qt():
    from PySide6.QtGui import QImage
    b = QImage(20, 10, QImage.Format_RGB32)
    b.fill(0xffffff)
    return b


def test_anordnung_zeigt_die_draufsicht_und_fuehrt_sie_nach(fenster, anordnung, tmp_path):
    v = fenster.vorschau
    assert v.flaechen.currentWidget() is v.drop_flaeche, "ohne Broschüren: Drop-Fläche"
    anordnung.buch_hinzufuegen(pdf(tmp_path, "a.pdf"))
    assert v.vorher is not None and v.flaechen.currentWidget() is v.view
    eins = v.vorher.copy()
    anordnung.buch_hinzufuegen(pdf(tmp_path, "b.pdf"))
    assert v.vorher != eins, "die Draufsicht folgt der Anordnung"
    anordnung.waehle(0)
    anordnung.entfernen()
    anordnung.waehle(0)
    anordnung.entfernen()
    assert v.vorher is None and v.flaechen.currentWidget() is v.drop_flaeche


# ------------------------------------------------------------------------------------------ „Vorher“ im Exportformat
def _farbe(qimage, x, y):
    from PySide6.QtGui import QColor
    return QColor(qimage.pixel(x, y)).name()


def test_gerahmt_hat_exportformat_hintergrund_und_zentriertes_bild():
    from bindify_qt.vorschau import gerahmt, pil_zu_qimage
    from buchgeometrie import aufloesung
    rot = pil_zu_qimage(Image.new("RGB", (80, 60), (200, 0, 0)))
    for fmt in ("3:2", "4:5", "21:9", "1:1"):
        b = gerahmt(rot, fmt, "white", "PNG", 600)
        assert b.size == aufloesung(fmt, 600)
        assert b.getpixel((2, 2)) == (255, 255, 255)
        assert b.getpixel((b.width // 2, b.height // 2)) == (200, 0, 0)
    schwarz = gerahmt(rot, "3:2", "black", "PNG", 600)
    assert schwarz.getpixel((2, 2)) == (0, 0, 0)
    transparent = gerahmt(rot, "3:2", "transparent", "PNG", 600)
    assert transparent.getpixel((2, 2)) != transparent.getpixel((20, 2)), "Schachbrett wie bei „Nachher“"
    assert gerahmt(rot, "3:2", "transparent", "JPEG", 600).getpixel((2, 2)) == (255, 255, 255)


@pytest.mark.parametrize("ansicht", ["boegen", "stehend", "anordnung"])
def test_vorher_ist_in_jeder_ansicht_im_bildformat_des_exports(fenster, tmp_path, ansicht):
    fenster.pdf_laden(pdf(tmp_path, "Buch.pdf"))
    fenster.ansicht_waehlen(ansicht)
    if ansicht == "anordnung":
        fenster.ansichten["anordnung"].buch_hinzufuegen(pdf(tmp_path, "a.pdf"))
    for fmt, (breit, hoch) in (("3:2", (3, 2)), ("4:5", (4, 5)), ("21:9", (21, 9))):
        fenster.verlauf.aendern("bild.format", fmt)
        v = fenster.vorschau.vorher
        assert abs(v.width() / v.height() - breit / hoch) < 0.01, (ansicht, fmt)


def test_vorher_hat_den_hintergrund_der_ansicht(fenster, tmp_path):
    fenster.pdf_laden(pdf(tmp_path, "Buch.pdf"))
    fenster.verlauf.aendern("bild.hintergrund", "black")
    assert _farbe(fenster.vorschau.vorher, 3, 3) == "#000000"
    fenster.ansicht_waehlen("stehend")                          # Stehend hat einen eigenen Hintergrund
    fenster.verlauf.aendern("stehend.hintergrund", "white")
    assert _farbe(fenster.vorschau.vorher, 3, 3) == "#ffffff"
    fenster.verlauf.aendern("stehend.hintergrund", "black")
    assert _farbe(fenster.vorschau.vorher, 3, 3) == "#000000"


def test_nur_format_hintergrund_dateiformat_rahmen_neu(fenster, tmp_path, monkeypatch):
    fenster.pdf_laden(pdf(tmp_path, "Buch.pdf"))
    a = fenster.aktive_ansicht
    aufrufe = []
    original = a.vorher_bild
    monkeypatch.setattr(a, "vorher_bild", lambda: aufrufe.append(1) or original())
    fenster.verlauf.aendern("bild.format", "4:5")
    fenster.verlauf.aendern("bild.hintergrund", "black")
    fenster.verlauf.aendern("export.dateiformat", "JPEG")
    assert aufrufe == [], "das rohe Bild wird nicht neu erzeugt, nur neu gerahmt"
    fenster.verlauf.aendern("licht.hoehe", 41.0)
    assert aufrufe == []


def test_ansichts_texte_stehen_in_texte_py(fenster, tmp_path):
    """Tooltip der Bogenliste und Titel der Anordnungs-Karten kommen aus ``bindify.texte``, nicht aus den Ansichten."""
    T = texte.TEXTE_ANSICHTEN
    assert fenster.ansichten["boegen"].liste.toolTip() == T["boegen"]["tipp_liste"]
    titel = {n: t for n, t, _w in fenster.ansichten["anordnung"].inspektor_extra()}
    assert titel == {"anordnung.raster": T["anordnung"]["titel_raster"],
                     "anordnung.buch": T["anordnung"]["titel_buch"]}


@pytest.mark.parametrize("ansicht", ["boegen", "stehend", "anordnung"])
def test_knoepfe_der_linken_leisten_sind_stil_knoepfe(fenster, tmp_path, ansicht):
    fenster.pdf_laden(pdf(tmp_path, "Buch.pdf"))
    fenster.ansicht_waehlen(ansicht)
    leiste = fenster._leisten[ansicht]
    knoepfe = leiste.findChildren(QPushButton)
    assert ansicht == "stehend" or knoepfe
    assert [(k.text(), k.objectName()) for k in knoepfe if k.objectName() not in ("Knopf", "Link")] == []


# ------------------------------------------------------------------------------------------ PDF-Dialog: Startordner
def test_pdf_dialog_startet_auf_schreibtisch_dann_im_letzten_ordner(qtbot, tmp_path, monkeypatch):
    from bindify_qt import widgets
    gesehen = []

    def fake(parent, titel, start, filt):
        gesehen.append(start)
        return ([str(tmp_path / "sub" / "a.pdf"), str(tmp_path / "sub" / "b.pdf")], "")

    monkeypatch.setattr(widgets.QFileDialog, "getOpenFileNames", staticmethod(fake))
    d = widgets.Dialoge()
    assert d.dateien_oeffnen(None) == [str(tmp_path / "sub" / "a.pdf"), str(tmp_path / "sub" / "b.pdf")]
    assert gesehen[0] == widgets.schreibtisch()                 # erster Start: Schreibtisch (oder Home)
    d.dateien_oeffnen(None)
    assert gesehen[1] == str(tmp_path / "sub")                  # danach der zuletzt gewählte Ordner


def test_letzter_pdf_ordner_ueberlebt_neustart(qtbot, tmp_path):
    datei = str(tmp_path / "z.json")
    (tmp_path / "ordner").mkdir()
    a = pdf(tmp_path / "ordner", "a.pdf")
    f = bauen(qtbot, Merker(datei))
    assert f.dialoge.startordner == ""
    f.pdf_laden(a)
    assert Merker(datei).ordner() == str(tmp_path / "ordner")
    assert bauen(qtbot, Merker(datei)).dialoge.startordner == str(tmp_path / "ordner")
    assert Merker(str(tmp_path / "leer.json")).ordner() is None


# ------------------------------------------------------------------------------------------ Hilfslinien über „Vorher“
def _linien_x(f):
    return sorted(round(it.line().x1(), 1) for it in f.vorschau._linien_items)


def test_klappenbreite_schieber_zeigt_linie_in_vorher_ohne_render(qtbot, tmp_path):
    from bindify_qt.vorschau import rahmen_geometrie
    f = bauen(qtbot)
    f.pdf_laden(pdf(tmp_path, "a.pdf"))
    f.buch.page_w_mm, f.buch.page_h_mm = 100.0, 150.0
    f.verlauf.aendern("cover.klappen", "vorne")
    f.verlauf.aendern("cover.klappen_breite_mm", 20.0)
    assert f.vorschau.modus == "vorher" and f.vorschau._linien_items == []      # ohne Ziehen keine Linie
    w = f.inspektor.felder["cover.klappen_breite_mm"]
    w.regler.sliderPressed.emit()
    w.regler.setValue(29)                                                       # 30 mm
    roh = f._vorher_roh
    b, h, x, y, br, ho = rahmen_geometrie(roh.width(), roh.height(), f._rahmen[0])
    assert _linien_x(f) == [round(x + (30 / 200) * br, 1)]                      # vorne = links: Außenkante links plus Klappenbreite
    it = f.vorschau._linien_items[0].line()
    assert (round(it.y1(), 1), round(it.y2(), 1)) == (float(y), float(y + ho))
    w.regler.setValue(49)                                                       # Linie wandert mit
    assert _linien_x(f) == [round(x + (50 / 200) * br, 1)]
    w.regler.sliderReleased.emit()
    assert f.vorschau._linien_items == []


def test_klappenlinie_seite_wie_im_render_vorne_links_hinten_rechts(qtbot, tmp_path):
    """Render (blender_szene.klappen_offen): vorne liegt links und nur am ersten Bogen, hinten rechts und nur am letzten."""
    f = bauen(qtbot)
    f.pdf_laden(pdf(tmp_path, "a.pdf"))
    f.buch.page_w_mm, f.buch.page_h_mm = 100.0, 150.0
    f.verlauf.aendern("cover.klappen_breite_mm", 20.0)
    a = f.ansichten["boegen"]
    letzter = len(f.buch.spreads) - 1
    links, rechts = [("v", 0.1, "seite")], [("v", 0.9, "seite")]
    f.bogen_setzen(0)
    assert a.hilfslinien("cover.klappen_breite_mm") == []                       # Klappen aus
    for klappen, erster, mitte, letzte in (("vorne", links, [], []), ("hinten", [], [], rechts),
                                           ("beide", links, [], rechts)):
        f.verlauf.aendern("cover.klappen", klappen)
        for bogen, soll in ((0, erster), (letzter // 2, mitte), (letzter, letzte)):
            f.bogen_setzen(bogen)
            assert a.hilfslinien("cover.klappen_breite_mm") == soll, (klappen, bogen)
    f.bogen_setzen(0)
    f.verlauf.aendern("cover.ansicht", "hardcover")                             # Hardcover aufgeklappt: keine Klappen
    assert a.hilfslinien("cover.klappen_breite_mm") == []
    assert a.hilfslinien("licht.hoehe") == []


def test_klappenlinie_hinten_zeigt_vorher_rechts_und_nachher_keine_linie(qtbot, tmp_path):
    from bindify_qt.vorschau import rahmen_geometrie
    f = bauen(qtbot)
    f.pdf_laden(pdf(tmp_path, "a.pdf"))
    f.buch.page_w_mm, f.buch.page_h_mm = 100.0, 150.0
    f.verlauf.aendern("cover.klappen", "hinten")
    f.verlauf.aendern("cover.klappen_breite_mm", 20.0)
    f.bogen_setzen(len(f.buch.spreads) - 1)
    w = f.inspektor.felder["cover.klappen_breite_mm"]
    w.regler.sliderPressed.emit()
    w.regler.setValue(29)
    roh = f._vorher_roh
    b, h, x, y, br, ho = rahmen_geometrie(roh.width(), roh.height(), f._rahmen[0])
    assert _linien_x(f) == [round(x + (1 - 30 / 200) * br, 1)]
    f.vorschau.nachher = f.vorschau.vorher
    f.vorschau.zeige("nachher")
    assert f.vorschau._linien_items == []                                       # in „Nachher“ keine Linie
    w.regler.sliderReleased.emit()


def test_buchgroesse_zeigt_rechteck_im_buchformat_nicht_in_nachher(qtbot, tmp_path):
    """Das Rechteck zeigt das aufgeschlagene Buch (Seitenverhältnis des Buchs), nicht das Bildformat."""
    f = bauen(qtbot)
    f.pdf_laden(pdf(tmp_path, "a.pdf"))
    f.buch.page_w_mm, f.buch.page_h_mm = 100.0, 150.0                        # Fake-Buch: Maße setzen
    w = f.inspektor.felder["bild.buchgroesse_pct"]
    f.verlauf.aendern("bild.buchgroesse_pct", 80)
    w.regler.sliderPressed.emit()
    w.regler.setValue(w.regler.value())
    f.verlauf.aendern("bild.buchgroesse_pct", 70)
    breite, hoehe = f.vorschau.vorher.width(), f.vorschau.vorher.height()
    seiten = [it.line() for it in f.vorschau._linien_items]
    assert len(seiten) == 4                                                     # ein geschlossenes Rechteck
    xs = sorted({round(l.x1(), 1) for l in seiten} | {round(l.x2(), 1) for l in seiten})
    ys = sorted({round(l.y1(), 1) for l in seiten} | {round(l.y2(), 1) for l in seiten})
    from buchgeometrie import auto_verhaeltnis, breitenanteil
    b, e = f.buch, f.einst
    anteil = breitenanteil(e.bild.format, 70, b.page_w_mm, b.page_h_mm, e.seiten.ueberstand_mm)
    buch = auto_verhaeltnis(b.page_w_mm, b.page_h_mm, e.seiten.ueberstand_mm)
    assert xs[1] - xs[0] == pytest.approx(anteil * breite, abs=0.2)            # so breit wie das Buch im Render
    assert (xs[1] - xs[0]) / (ys[1] - ys[0]) == pytest.approx(buch, rel=0.01)  # Seitenverhältnis des Buchs ...
    assert abs(buch - breite / hoehe) > 0.1                                     # ... nicht das des Bildes
    assert (xs[0] + xs[1]) / 2 == pytest.approx(breite / 2, abs=0.2) and (ys[0] + ys[1]) / 2 == pytest.approx(hoehe / 2, abs=0.2)
    f.vorschau.nachher = f.vorschau.vorher                                      # „Nachher“ zeigt keine Linien
    f.vorschau.zeige("nachher")
    assert f.vorschau._linien_items == []
    f.vorschau.zeige("vorher")
    assert len(f.vorschau._linien_items) == 4
    w.regler.sliderReleased.emit()
    assert f.vorschau._linien_items == []


# ------------------------------------------------------------------------------------------ Vorher bleibt, Auto-Wert
def test_auto_vorschau_laesst_vorher_stehen_ausdrueckliche_schaltet_um(qtbot, tmp_path):
    f = bauen(qtbot)
    f.pdf_laden(pdf(tmp_path, "a.pdf"))
    f.vorschau.zeige("vorher")
    f._vorschau_ticket = 1                                                      # Auto-Vorschau nach einer Änderung
    f._bei_fertig(1, Image.new("RGB", (8, 8)))
    assert f.vorschau.nachher is not None and f.vorschau.modus == "vorher"      # Nachher aktualisiert, Auswahl bleibt
    f.vorschau.zeige("nachher")
    f._vorschau_ticket = 2
    f._bei_fertig(2, Image.new("RGB", (8, 8)))
    assert f.vorschau.modus == "nachher"                                        # wer Nachher gewählt hat, behält es
    f.vorschau.zeige("vorher")
    f._vorschau_ticket, f._nachher_zeigen = 3, True                             # Rendern ▸ Vorschau (ausdrücklich)
    f._bei_fertig(3, Image.new("RGB", (8, 8)))
    assert f.vorschau.modus == "nachher" and not f._nachher_zeigen
    f.vorschau.zeige("vorher")
    f._vorschau_ticket = 4
    f._bei_fertig(4, Image.new("RGB", (8, 8)))
    assert f.vorschau.modus == "vorher"                                         # das Flag gilt nur für eine Vorschau


def test_rendern_vorschau_merkt_umschalten_nur_mit_laufender_vorschau(qtbot, tmp_path):
    f = bauen(qtbot)
    f.pdf_laden(pdf(tmp_path, "a.pdf"))
    f._dienst = types.SimpleNamespace(vorschau=lambda auftrag: 7, abbrechen=lambda: None, schliessen=lambda: None)
    f.rendern("vorschau")
    assert f._vorschau_ticket == 7 and f._nachher_zeigen
    f._vorschau_beendet()
    assert not f._nachher_zeigen
    f._dienst = types.SimpleNamespace(vorschau=lambda auftrag: None, abbrechen=lambda: None, schliessen=lambda: None)   # Dienst nimmt nichts an
    f.rendern("vorschau")
    assert not f._nachher_zeigen


def test_auto_zeigt_den_gerechneten_wert(qtbot, tmp_path):
    f = bauen(qtbot)
    kb = f.inspektor.felder["cover.klappen_breite_mm"]
    assert kb.feld.specialValueText() == "Auto"                                 # ohne Buch kein Wert
    f.pdf_laden(pdf(tmp_path, "a.pdf"))
    f.buch.page_w_mm, f.buch.page_h_mm = 147.0, 210.0
    f.inspektor.synchronisieren()
    assert kb.feld.specialValueText() == "Auto (49 mm)"                         # ein Drittel der Seitenbreite
    f.buch.page_w_mm = 12.0                                                     # höchstens Seitenbreite minus 10 mm
    f.inspektor.synchronisieren()
    assert kb.feld.specialValueText() == "Auto (2 mm)"
    dicke = f.inspektor.felder["papier.dicke_mm"]
    assert dicke.feld.specialValueText().startswith("Auto (") and dicke.feld.specialValueText().endswith(" mm)")
    f.verlauf.aendern("cover.klappen_breite_mm", 30.0)                          # eigener Wert: kein Auto-Text
    assert kb.feld.specialValueText() == ""
    assert "ein Drittel der Seitenbreite" in texte.TEXTE["cover.klappen_breite_mm"].tooltip
    assert "10 mm" in texte.TEXTE["cover.klappen_breite_mm"].tooltip
