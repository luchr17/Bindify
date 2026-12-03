"""Hauptfenster (S6): Ansichten, Menüs, Vorschau, Rendern über den echten RenderDienst mit Fake-Render. Offscreen."""
import os
import sys
import threading
import types

import pytest
from PIL import Image
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QLabel, QWidget

from bindify.render_dienst import RenderDienst
from bindify_qt import hauptfenster as hf
from bindify_qt.hauptfenster import Hauptfenster
from bindify_qt.widgets import ENDUNGEN, Ansicht


class FakeBuch:
    def __init__(self, pfad):
        self.path = pfad
        self.pages = [(i, None) for i in range(6)]
        self.spreads = [(None, 1), (2, 3), (4, 5)]

    def ratio(self, idx):
        """Wie ``Buch.ratio``: Anteil des Blocks links."""
        return min(0.94, max(0.06, idx / max(1, len(self.spreads) - 1)))

    def spread_images(self, idx, dpi):
        return Image.new("RGB", (40, 60), "white"), Image.new("RGB", (40, 60), "gray")


class FakeDialoge:
    def __init__(self):
        self.beenden_antwort = True
        self.ziel = None
        self.ordner = None
        self.projekt = None
        self.gezeigt = []
        self.geoeffnet = []
        self.wahl = None                     # (Format, Größe, MB) im Fenster „Exportieren“; None: Vorgaben übernehmen
        self.export_abbrechen = False

    def dateien_oeffnen(self, parent): return []
    def projekt_oeffnen(self, parent): return self.projekt
    def projekt_speichern(self, parent, vorschlag): return self.projekt
    def export_waehlen(self, parent, formate, standard, groesse, ziel_mb, art):
        self.export_frage = (tuple(formate), standard, groesse, ziel_mb, art)
        return None if self.export_abbrechen else (self.wahl or (standard, groesse, ziel_mb))
    def ziel_datei(self, parent, vorschlag, formate, standard):
        """``ziel`` (fester Pfad) oder, mit ``ordner``: den Vorschlag im Ordner übernehmen (wie Enter im Dialog)."""
        self.vorschlag = (vorschlag, tuple(formate), standard)
        if self.ziel is None and self.ordner:
            return os.path.join(self.ordner, vorschlag + ENDUNGEN[standard])
        return self.ziel
    def farbe(self, parent, aktuell): return None
    def bild(self, parent): return None
    def zeige_im_dateimanager(self, pfad): self.gezeigt.append(pfad)
    def oeffnen(self, pfad): self.geoeffnet.append(pfad)
    def beenden_bestaetigen(self, parent): return self.beenden_antwort


class Rahmen:
    """Fake-Render: schreibt ein PNG, merkt sich die Aufrufe; ``blockieren`` hält ihn bis ``kill()`` an."""
    def __init__(self):
        self.aufrufe, self.buch_aufrufe = [], []
        self.laufend = []
        self.blockieren = False
        self.gestoppt = threading.Event()
        self.tor = None                      # Event: Render wartet, bis es gesetzt ist (ohne Abbruch)

    def render(self, book, idx, out, **kw):
        self.aufrufe.append((idx, out, kw))
        if self.blockieren:
            rahmen = self

            class Proc:
                def kill(self): rahmen.gestoppt.set()
            p = Proc()
            self.laufend.append(p)
            self.gestoppt.wait(5)
            self.laufend.remove(p)
            if self.gestoppt.is_set():
                raise RuntimeError("abgebrochen")
        if self.tor is not None:
            self.tor.wait(5)
        Image.new("RGB", (80, 60), "red").save(out)

    def anordnung(self, a, out, abbrechen=None, **kw):
        self.render(None, 0, out, **kw)

    def buch(self, book, ziel, **kw):
        self.buch_aufrufe.append((ziel, kw))
        return ziel


@pytest.fixture
def rahmen():
    return Rahmen()


@pytest.fixture
def dialoge():
    return FakeDialoge()


@pytest.fixture
def fenster(qtbot, rahmen, dialoge):
    def fabrik(**rueckrufe):
        return RenderDienst(rahmen.render, rahmen.anordnung, rahmen.buch, laufend=rahmen.laufend,
                            entprellung_s=0, tick_s=0.01, **rueckrufe)
    f = Hauptfenster(dienst_fabrik=fabrik, buch_lader=FakeBuch, dialoge=dialoge)
    qtbot.addWidget(f)
    return f


def _geladen(fenster, tmp_path, rahmen=None):
    pdf = tmp_path / "Büchlein Ü.pdf"
    pdf.write_bytes(b"%PDF-1.4")
    fenster.pdf_laden(str(pdf))
    if rahmen is not None:                       # pdf_laden stößt eine Vorschau an: abwarten, damit sie nicht in den Test hineinläuft
        QTest.qWait(10)
        _bis(lambda: len(rahmen.aufrufe) == 1 and not fenster.dienst.beschaeftigt)
        rahmen.aufrufe.clear()
    return str(pdf)


def _bis(bedingung, timeout_ms=5000):
    t = 0
    while not bedingung() and t < timeout_ms:
        QTest.qWait(10)
        t += 10
    assert bedingung()


def test_start_ist_leicht_und_zeigt_drop_flaeche(qtbot):
    f = Hauptfenster()
    qtbot.addWidget(f)
    assert f._dienst is None, "RenderDienst (lädt Blender-Module) erst beim ersten Rendern anlegen"
    assert f.buch is None
    assert not f.vorschau.drop_flaeche.isHidden()
    assert [a.text() for a in f.ansicht_aktionen] == ["Bögen", "Stehend", "Anordnung"]


def test_ansichtsumschalter_wechselt_leiste_inspektor_und_ruft_aktiviert(fenster):
    namen = []
    fenster.aktive_ansicht.aktiviert = lambda: namen.append("boegen")
    fenster.ansicht_waehlen("stehend")
    assert fenster.aktive_ansicht.name == "stehend"
    assert fenster.leiste.currentWidget() is fenster._leisten["stehend"]
    fenster.ansicht_waehlen("boegen")
    assert fenster.aktive_ansicht.name == "boegen"


def test_platzhalter_ansichten_haben_standard_inspektor(fenster):
    ab = fenster.inspektor.abschnitte
    assert not ab["licht"].isHidden() and ab["stehend.kamera"].isHidden()
    fenster.ansicht_waehlen("stehend")
    assert ab["licht"].isHidden()


class MeineAnsicht(Ansicht):
    name, titel = "boegen", "Bögen"

    def leiste(self): return QLabel("meine leiste")
    def mitte(self): return QLabel("meine mitte")
    def inspektor_teile(self): return ["papier", "meine"]
    def inspektor_versteckt(self): return {"papier.ton"}
    def inspektor_extra(self): return [("meine", "Meine Gruppe", QLabel("inhalt"))]
    def inspektor_bogen(self): return self.fenster.bogen
    def kann(self, art): return art == "vorschau"


def test_eigene_ansicht_haengt_sich_ein(qtbot, rahmen, dialoge):
    f = Hauptfenster(ansichten=[MeineAnsicht], dienst_fabrik=lambda **r: None, buch_lader=FakeBuch, dialoge=dialoge)
    qtbot.addWidget(f)
    assert f.leiste.currentWidget().text() == "meine leiste"
    assert f.mitte.currentWidget().text() == "meine mitte"
    assert not f.inspektor.abschnitte["meine"].isHidden()
    assert f.inspektor.abschnitte["licht"].isHidden()
    assert f.inspektor.felder["papier.ton"].isHidden()
    assert f.aktion_rendern["bogen"].isEnabled() is False


def test_echte_ansichten_statisch_importiert(fenster):
    """Bundle-Fehler: per importlib geladene Ansichten fehlten in der App, ein Platzhalter verdeckte es."""
    assert [type(a).__name__ for a in fenster.ansichten.values()] == ["BoegenAnsicht", "StehendAnsicht",
                                                                      "AnordnungAnsicht"]
    assert fenster.inspektor.rezept_knoepfe
    assert not hasattr(hf, "importlib")


def test_vorschau_kommt_nach_pdf_laden_und_ansichtswechsel(fenster, tmp_path, monkeypatch):
    rufe = []
    monkeypatch.setattr(fenster, "vorschau_anfordern", lambda erzwingen=False: rufe.append(1))
    _geladen(fenster, tmp_path)
    assert rufe
    rufe.clear()
    fenster.ansicht_waehlen("stehend")
    assert rufe


def test_rendern_menue_zeigt_nur_was_die_ansicht_kann(fenster):
    sichtbar = lambda: [k for k, a in fenster.aktion_rendern.items() if a.isVisible()]
    assert sichtbar() == ["vorschau", "bogen", "markierte", "buch"]
    fenster.ansicht_waehlen("stehend")
    assert sichtbar() == ["vorschau", "bogen"]
    assert fenster.aktion_rendern["bogen"].text() == "Stehendes Buch …"


def test_auto_aus_startet_mit_errechnetem_wert(fenster, tmp_path):
    from buchgeometrie import buchdicke_mm
    _geladen(fenster, tmp_path)
    w = fenster.inspektor.felder["papier.dicke_mm"]
    assert w.auto_start() == round(buchdicke_mm(6, fenster.einst.papier.grammatur), 1)


def test_klick_auf_drop_flaeche_oeffnet_pdf(fenster, dialoge, tmp_path):
    pdf = tmp_path / "k.pdf"
    pdf.write_bytes(b"%PDF-1.4")
    dialoge.dateien_oeffnen = lambda parent: [str(pdf)]
    fenster.drop_flaeche.geklickt.emit()
    assert fenster.buch.path == str(pdf)
    assert dialoge.startordner == str(tmp_path)


def test_pdf_laden_setzt_zustand_und_zeigt_vorher(fenster, tmp_path):
    pdf = _geladen(fenster, tmp_path)
    assert fenster.buch.path == pdf
    assert fenster.bogen == 0
    assert fenster.vorschau.drop_flaeche.isHidden()
    assert fenster.vorschau.vorher is not None
    assert "Büchlein Ü" in fenster.windowTitle()


def test_pdf_laden_fehler_ist_nicht_modal(qtbot, dialoge, tmp_path):
    def kaputt(pfad):
        raise RuntimeError("kein PDF")
    f = Hauptfenster(buch_lader=kaputt, dialoge=dialoge)
    qtbot.addWidget(f)
    f.pdf_laden(str(tmp_path / "x.pdf"))
    assert f.buch is None
    assert "kein PDF" in f.statuszeile.text()


def test_drop_laedt_pdf(fenster, tmp_path, qtbot):
    pdf = tmp_path / "a.pdf"
    pdf.write_bytes(b"x")
    fenster.vorschau.drop_flaeche.pdfs_abgelegt.emit([str(pdf)])
    assert fenster.buch is not None


def test_rueckgaengig_wiederholen_aktionen(fenster):
    assert not fenster.aktion_rueckgaengig.isEnabled()
    fenster.verlauf.aendern("seiten.woelbung_mm", 8.0)
    assert fenster.aktion_rueckgaengig.isEnabled()
    fenster.aktion_rueckgaengig.trigger()
    assert fenster.einst.seiten.woelbung_mm == 4.0
    assert fenster.aktion_wiederholen.isEnabled()
    fenster.aktion_wiederholen.trigger()
    assert fenster.einst.seiten.woelbung_mm == 8.0


def test_kuerzel(fenster):
    from PySide6.QtGui import QKeySequence
    assert fenster.aktion_rueckgaengig.shortcut() == QKeySequence.keyBindings(QKeySequence.Undo)[0]
    assert fenster.aktion_oeffnen.shortcut() == QKeySequence.keyBindings(QKeySequence.Open)[0]
    assert QKeySequence("Ctrl+Return") in [fenster.aktion_vorschau.shortcut()] + fenster.aktion_vorschau.shortcuts()
    assert fenster.aktion_rendern["bogen"].shortcut() == QKeySequence("Ctrl+R")


def test_vorschau_rendert_und_zeigt_nachher_im_hauptthread(qtbot, rahmen, dialoge, tmp_path, monkeypatch):
    original = Hauptfenster._bei_fertig
    thread = []

    def bei_fertig(self, ticket, ergebnis):
        thread.append(threading.current_thread() is threading.main_thread())
        return original(self, ticket, ergebnis)
    monkeypatch.setattr(Hauptfenster, "_bei_fertig", bei_fertig)      # vor dem Anlegen: die Brücke verbindet beim Bau
    fenster = Hauptfenster(dienst_fabrik=lambda **r: RenderDienst(
        rahmen.render, rahmen.anordnung, rahmen.buch, laufend=rahmen.laufend, entprellung_s=0, tick_s=0.01, **r),
        buch_lader=FakeBuch, dialoge=dialoge)
    qtbot.addWidget(fenster)
    _geladen(fenster, tmp_path)
    fenster.aktion_rendern["vorschau"].trigger()
    qtbot.waitUntil(lambda: fenster.vorschau.nachher is not None, timeout=5000)
    assert thread == [True]
    idx, out, kw = rahmen.aufrufe[0]
    assert idx == 0 and kw["quality"] == "Vorschau"
    assert fenster.vorschau.modus == "nachher"
    assert not os.path.exists(out)


def test_aenderung_loest_entprellte_vorschau_aus_aber_nicht_mitten_im_drag(fenster, rahmen, tmp_path, qtbot):
    _geladen(fenster, tmp_path, rahmen)
    fenster.verlauf.aendern("seiten.woelbung_mm", 7.0)
    qtbot.waitUntil(lambda: len(rahmen.aufrufe) == 1, timeout=5000)
    assert rahmen.aufrufe[0][2]["bow_mm"] == 7.0
    qtbot.waitUntil(lambda: not fenster.dienst.beschaeftigt, timeout=5000)
    fenster.ziehen_beginnen()
    fenster.verlauf.aendern("seiten.woelbung_mm", 9.0)
    fenster.verlauf.aendern("seiten.woelbung_mm", 10.0)
    qtbot.wait(100)
    assert len(rahmen.aufrufe) == 1, "mitten im Drag keine Vorschau"
    fenster.ziehen_beenden()
    qtbot.waitUntil(lambda: len(rahmen.aufrufe) == 2, timeout=5000)
    assert rahmen.aufrufe[1][2]["bow_mm"] == 10.0
    fenster.verlauf.rueckgaengig()                       # der ganze Drag = ein Schritt
    assert fenster.einst.seiten.woelbung_mm == 7.0


def test_automatische_vorschau_abschaltbar(fenster, rahmen, tmp_path, qtbot):
    _geladen(fenster, tmp_path, rahmen)
    fenster.aktion_auto_vorschau.setChecked(False)
    fenster.verlauf.aendern("seiten.woelbung_mm", 7.0)
    qtbot.wait(100)
    assert rahmen.aufrufe == []


def test_bogen_rendern_fragt_ziel_und_zeigt_im_finder(fenster, rahmen, dialoge, tmp_path, qtbot):
    _geladen(fenster, tmp_path, rahmen)
    fenster.aktion_auto_vorschau.setChecked(False)
    dialoge.ziel = str(tmp_path / "Ausgabe Ü" / "bogen.png")
    fenster.aktion_rendern["bogen"].trigger()
    qtbot.waitUntil(lambda: os.path.exists(dialoge.ziel), timeout=5000)
    qtbot.waitUntil(lambda: not fenster.zeige_knopf.isHidden(), timeout=5000)
    assert rahmen.aufrufe[0][2]["quality"] == "Hoch"
    assert dialoge.vorschlag[1:] == (("PNG", "JPEG", "TIFF", "WebP", "AVIF", "PDF"), "PNG") and "Büchlein Ü" in dialoge.vorschlag[0]
    assert fenster.fortschritt_balken.isHidden() and fenster.abbrechen_knopf.isHidden()
    fenster.zeige_knopf.click()
    assert dialoge.gezeigt == [dialoge.ziel]


def test_ziel_abbrechen_rendert_nicht(fenster, rahmen, dialoge, tmp_path, qtbot):
    _geladen(fenster, tmp_path, rahmen)
    fenster.aktion_auto_vorschau.setChecked(False)
    dialoge.ziel = None
    fenster.aktion_rendern["bogen"].trigger()
    qtbot.wait(50)
    assert rahmen.aufrufe == []


def test_ganzes_buch(fenster, rahmen, dialoge, tmp_path, qtbot):
    _geladen(fenster, tmp_path)
    fenster.aktion_auto_vorschau.setChecked(False)
    fenster.verlauf.aendern("export.dateiformat", "PDF")
    dialoge.ziel = str(tmp_path / "buch.pdf")
    fenster.aktion_rendern["buch"].trigger()
    qtbot.waitUntil(lambda: bool(rahmen.buch_aufrufe), timeout=5000)
    ziel, kw = rahmen.buch_aufrufe[0]
    assert ziel == dialoge.ziel and kw["als_pdf"] is True
    assert sorted(kw["per_bogen"]) == [0, 1, 2]
    assert "look" in kw and "seed" not in kw         # nur die Felder, die für alle Frames gleich sind


def test_markierte_ohne_markierung_gesperrt(fenster, tmp_path):
    _geladen(fenster, tmp_path)
    assert not fenster.aktion_rendern["markierte"].isEnabled()
    fenster.markierungen.add(1)
    fenster.einstellungen_geaendert.emit()
    # Standard-Ansicht kennt „Markierte“ nicht (Bögen-Ansicht, S7): bleibt gesperrt
    assert not fenster.aktion_rendern["markierte"].isEnabled()


def test_abbrechen_beendet_render_ohne_fehlerdialog(fenster, rahmen, dialoge, tmp_path, qtbot):
    _geladen(fenster, tmp_path, rahmen)                   # die Vorschau vom Laden erst abwarten: sonst läuft sie in den Test
    fenster.aktion_auto_vorschau.setChecked(False)
    rahmen.blockieren = True
    dialoge.ziel = str(tmp_path / "x.png")
    fenster.aktion_rendern["bogen"].trigger()
    qtbot.waitUntil(lambda: bool(rahmen.laufend), timeout=5000)
    assert not fenster.abbrechen_knopf.isHidden()
    assert not fenster.aktion_rendern["vorschau"].isEnabled(), "während des Exports keine neue Vorschau"
    fenster.abbrechen_knopf.click()
    qtbot.waitUntil(lambda: fenster.abbrechen_knopf.isHidden(), timeout=5000)
    assert "bgebrochen" in fenster.statuszeile.text()
    assert not os.path.exists(dialoge.ziel)
    assert fenster.aktion_rendern["vorschau"].isEnabled()


def test_render_fehler_wird_in_statuszeile_gemeldet(fenster, rahmen, tmp_path, qtbot):
    _geladen(fenster, tmp_path, rahmen)
    fenster.aktion_auto_vorschau.setChecked(False)

    def kaputt(*a, **k):
        raise RuntimeError("Blender kaputt")
    fenster.dienst._render = kaputt              # der Dienst entsteht schon beim Laden (Auto-Vorschau)
    fenster.aktion_rendern["vorschau"].trigger()
    qtbot.waitUntil(lambda: "Blender kaputt" in fenster.statuszeile.text(), timeout=5000)


def test_schliessen_beendet_dienst(fenster, rahmen, tmp_path, qtbot):
    assert fenster._dienst is None
    _geladen(fenster, tmp_path)
    fenster.aktion_rendern["vorschau"].trigger()
    qtbot.waitUntil(lambda: fenster._dienst is not None)
    dienst = fenster._dienst
    aufrufe = []
    dienst.schliessen = lambda *a, **k: aufrufe.append(1)
    fenster.close()
    assert aufrufe == [1]


def test_projekt_rundreise(fenster, dialoge, tmp_path):
    pdf = _geladen(fenster, tmp_path)
    fenster.aktion_auto_vorschau.setChecked(False)
    fenster.verlauf.aendern("seiten.woelbung_mm", 8.0)
    fenster.markierungen.update({1, 2})
    dialoge.projekt = str(tmp_path / "p.bindify")
    fenster.aktion_speichern.trigger()
    assert os.path.exists(dialoge.projekt)
    fenster.verlauf.aendern("seiten.woelbung_mm", 1.0)
    fenster.markierungen.clear()
    fenster.aktion_projekt_oeffnen.trigger()
    assert fenster.einst.seiten.woelbung_mm == 8.0
    assert fenster.markierungen == {1, 2}
    assert fenster.buch.path == pdf
    fenster.verlauf.rueckgaengig()                       # Projekt öffnen = ein Schritt
    assert fenster.einst.seiten.woelbung_mm == 1.0


def test_bogen_setzen_begrenzt_und_meldet(fenster, tmp_path, qtbot):
    _geladen(fenster, tmp_path)
    with qtbot.waitSignal(fenster.bogen_geaendert) as s:
        fenster.bogen_setzen(2)
    assert s.args == [2]
    fenster.bogen_setzen(99)
    assert fenster.bogen == 2
    fenster.bogen_setzen(-1)
    assert fenster.bogen == 0


def test_vorher_nachher_umschalter(fenster, tmp_path):
    _geladen(fenster, tmp_path)
    v = fenster.vorschau
    v.setze_nachher(__import__("PySide6.QtGui", fromlist=["QImage"]).QImage(10, 10, __import__("PySide6.QtGui", fromlist=["QImage"]).QImage.Format_RGB32))
    v.zeige("vorher")
    assert v.modus == "vorher" and v.vorher_knopf.isChecked()
    v.zeige("nachher")
    assert v.nachher_knopf.isChecked()


def test_veraltete_vorschau_erscheint_nicht_beim_neuen_bogen(fenster, rahmen, tmp_path, qtbot):
    """Review Focus: nur das neueste Bild erscheint; ein noch laufender Render des alten Bogens ist veraltet."""
    _geladen(fenster, tmp_path)
    fenster.aktion_auto_vorschau.setChecked(False)
    rahmen.tor = threading.Event()
    fenster.aktion_rendern["vorschau"].trigger()
    qtbot.waitUntil(lambda: bool(rahmen.aufrufe), timeout=5000)
    fenster.bogen_setzen(1)
    rahmen.tor.set()
    qtbot.wait(300)
    assert fenster.vorschau.nachher is None
    assert fenster.fortschritt_balken.isHidden() and fenster.abbrechen_knopf.isHidden()
    assert fenster.vorschau.hinweis.isHidden()


def test_veraltete_vorschau_erscheint_nicht_nach_neuem_pdf(fenster, rahmen, tmp_path, qtbot):
    _geladen(fenster, tmp_path)
    fenster.aktion_auto_vorschau.setChecked(False)
    rahmen.tor = threading.Event()
    fenster.aktion_rendern["vorschau"].trigger()
    qtbot.waitUntil(lambda: bool(rahmen.aufrufe), timeout=5000)
    _geladen(fenster, tmp_path)
    rahmen.tor.set()
    qtbot.wait(300)
    assert fenster.vorschau.nachher is None


def test_veraltete_vorschau_erscheint_nicht_nach_ansichtswechsel(fenster, rahmen, tmp_path, qtbot):
    _geladen(fenster, tmp_path)
    fenster.aktion_auto_vorschau.setChecked(False)
    rahmen.tor = threading.Event()
    fenster.aktion_rendern["vorschau"].trigger()
    qtbot.waitUntil(lambda: bool(rahmen.aufrufe), timeout=5000)
    fenster.ansicht_waehlen("stehend")
    rahmen.tor.set()
    qtbot.wait(300)
    assert fenster.vorschau.nachher is None


def test_projekt_oeffnen_rendert_nicht_das_alte_pdf(fenster, rahmen, dialoge, tmp_path, qtbot):
    pdf = _geladen(fenster, tmp_path)
    dialoge.projekt = str(tmp_path / "p.bindify")
    fenster.aktion_auto_vorschau.setChecked(False)
    fenster.aktion_speichern.trigger()
    fenster.aktion_auto_vorschau.setChecked(True)
    fenster.buch = None                                   # nichts geladen: Öffnen muss erst das PDF laden
    fenster.aktion_projekt_oeffnen.trigger()
    qtbot.wait(100)
    assert fenster.buch.path == pdf
    assert all(a[0] == 0 for a in rahmen.aufrufe)         # nie ein Render, solange kein Buch da war


def test_redo_kuerzel_ohne_doppelte_belegung(fenster):
    from PySide6.QtGui import QKeySequence
    belegung = fenster.aktion_wiederholen.shortcuts()
    assert len(set(k.toString() for k in belegung)) == len(belegung)
    assert QKeySequence("Ctrl+Shift+Z") in belegung


# ------------------------------------------------------------------ Realtest-Bugs 3–5
def test_aenderung_waehrend_export_holt_vorschau_danach_nach(fenster, rahmen, dialoge, tmp_path, qtbot):
    _geladen(fenster, tmp_path, rahmen)
    rahmen.tor = threading.Event()
    dialoge.ziel = str(tmp_path / "x.png")
    fenster.aktion_rendern["bogen"].trigger()
    qtbot.waitUntil(lambda: bool(rahmen.aufrufe), timeout=5000)
    assert fenster._export_laeuft
    fenster.verlauf.aendern("bild.hintergrund", "white")        # während des Exports
    assert len(rahmen.aufrufe) == 1
    rahmen.tor.set()
    qtbot.waitUntil(lambda: fenster.vorschau.nachher is not None, timeout=5000)
    assert len(rahmen.aufrufe) == 2, "nach dem Export kommt genau eine neue Vorschau"
    assert fenster._vorschau_ticket is None and fenster._export_ticket is None, "keine Tickets bleiben liegen"


def test_export_ohne_aenderung_startet_keine_vorschau(fenster, rahmen, dialoge, tmp_path, qtbot):
    _geladen(fenster, tmp_path, rahmen)
    dialoge.ziel = str(tmp_path / "x.png")
    fenster.aktion_rendern["bogen"].trigger()
    qtbot.waitUntil(lambda: not fenster.zeige_knopf.isHidden(), timeout=5000)
    qtbot.wait(100)
    assert len(rahmen.aufrufe) == 1


def test_aenderung_waehrend_export_holt_vorschau_auch_nach_abbruch_nach(fenster, rahmen, dialoge, tmp_path, qtbot):
    _geladen(fenster, tmp_path, rahmen)
    rahmen.blockieren = True
    dialoge.ziel = str(tmp_path / "x.png")
    fenster.aktion_rendern["bogen"].trigger()
    qtbot.waitUntil(lambda: bool(rahmen.laufend), timeout=5000)
    fenster.verlauf.aendern("bild.hintergrund", "white")
    rahmen.blockieren = False
    fenster.abbrechen_knopf.click()
    qtbot.waitUntil(lambda: len(rahmen.aufrufe) == 2, timeout=5000)


def test_fehler_zeigt_letzte_zeile_und_volltext_im_tooltip(fenster, rahmen, tmp_path, qtbot):
    _geladen(fenster, tmp_path, rahmen)
    fenster.aktion_auto_vorschau.setChecked(False)
    spur = ("Blender-Rendering fehlgeschlagen: Traceback (most recent call last):\n"
            '  File "blender_szene.py", line 1195, in <module>\n    m = min(range(1, len(lay)))\n'
            "IndexError: list index out of range\n\nBlender quit\n")

    def kaputt(*a, **k):
        raise RuntimeError(spur)
    fenster.dienst._render = kaputt
    fenster.aktion_rendern["vorschau"].trigger()
    qtbot.waitUntil(lambda: "IndexError" in fenster.statuszeile.text(), timeout=5000)
    assert fenster.statuszeile.text().count("\n") == 0
    assert "IndexError: list index out of range" in fenster.statuszeile.text()
    assert "line 1195" in fenster.statuszeile.toolTip() and "&lt;module&gt;" in fenster.statuszeile.toolTip()
    fenster.meldung("anderes")
    assert fenster.statuszeile.toolTip() == ""


def test_neues_pdf_leert_bogen_abweichungen_aber_nicht_global(fenster, tmp_path, qtbot):
    _geladen(fenster, tmp_path)
    fenster.verlauf.aendern("seiten.seed", 5, bogen=1)
    fenster.verlauf.aendern("export.dateiformat", "JPEG")
    fenster.markierungen.add(1)
    assert fenster.einst.abweichungen
    schritte = len(fenster.verlauf._rueck)
    pdf = tmp_path / "zwei.pdf"
    pdf.write_bytes(b"%PDF-1.4")
    fenster.pdf_laden(str(pdf))
    assert fenster.einst.abweichungen == {}
    assert fenster.einst.export.dateiformat == "JPEG"
    assert not fenster.markierungen
    assert len(fenster.verlauf._rueck) == schritte + 1           # ein Schritt
    fenster.verlauf.rueckgaengig()                               # Undo funktioniert weiter
    assert fenster.einst.abweichungen_von(1) == {"seiten.seed": 5}
    fenster.verlauf.wiederholen()
    assert fenster.einst.abweichungen == {}
