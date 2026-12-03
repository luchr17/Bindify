"""Fenster „Exportieren“ (Dateiart, Größe), Render-Position in der Statuszeile und grünes Fertig-Banner. Offscreen,
Fake-Render (kein Blender)."""
import os
import threading

import pytest
from PIL import Image

from bindify import kodierung
from bindify.render_dienst import RenderDienst
from bindify_qt import hauptfenster as hf
from bindify_qt.hauptfenster import Hauptfenster
from bindify_qt.merker import Merker
from bindify_qt.widgets import Dialoge, ExportDialog, ziel_bezug
from tests.qt.test_hauptfenster import (FakeBuch, FakeDialoge, _bis, _geladen, dialoge, fenster,  # noqa: F401
                                        rahmen)

ALLE = ("PNG", "JPEG", "TIFF", "WebP", "AVIF", "PDF")
OHNE_PDF = ("PNG", "JPEG", "TIFF", "WebP", "AVIF")


# ------------------------------------------------------------------ Fenster „Exportieren“
def test_dialog_bietet_die_formate_und_waehlt_standard_vor(qtbot):
    d = ExportDialog(None, OHNE_PDF, "JPEG", "druck", 3.0, "bogen")
    qtbot.addWidget(d)
    assert tuple(d.format_knoepfe) == OHNE_PDF and "PDF" not in d.format_knoepfe
    assert d.wahl() == ("JPEG", "druck", 3.0)
    assert d.windowTitle() == "Exportieren"
    assert (d.abbrechen_knopf.text(), d.weiter_knopf.text()) == ("Abbrechen", "Weiter …")


def test_verwendung_immer_sichtbar_und_optionen_je_format(qtbot):
    d = ExportDialog(None, ALLE, "PNG", "digital", 10.0, "bogen")
    qtbot.addWidget(d)
    for fmt, mit_ziel, mit_vf in (("PNG", False, False), ("JPEG", True, False), ("TIFF", False, False),
                                  ("WebP", False, True), ("AVIF", False, False), ("PDF", True, True)):
        d.format_knoepfe[fmt].setChecked(True)
        assert not d.groesse_widget.isHidden() and not d.groesse_titel.isHidden(), fmt
        assert d.ziel_zeile_widget.isHidden() is (not mit_ziel), fmt
        assert d.verlustfrei_zeile_widget.isHidden() is (not mit_vf), fmt


def test_zielfeld_und_verlustfrei_haken(qtbot):
    d = ExportDialog(None, ALLE, "PDF", "digital", 10.0, "bogen")
    qtbot.addWidget(d)
    assert d.ziel_check.isEnabled() and not d.ziel_feld.isEnabled()
    d.ziel_check.setChecked(True)
    assert d.ziel_feld.isEnabled()
    d.ziel_feld.setValue(2.5)
    assert d.wahl() == ("PDF", "ziel", 2.5)
    d.groesse_knoepfe["druck"].setChecked(True)
    assert not d.ziel_check.isEnabled() and d.verlustfrei_check.isEnabled()
    assert d.wahl() == ("PDF", "druck", 2.5)
    d.verlustfrei_check.setChecked(True)
    assert d.wahl() == ("PDF", "druck_verlustfrei", 2.5)


def test_dpi_info_aktualisiert_sich_beim_moduswechsel(qtbot):
    d = ExportDialog(None, ALLE, "PDF", "digital", 10.0, "buch",
                     dpi_info=lambda g: "6000 px · ca. 298 dpi je Seite" if g.startswith("druck")
                     else "4000 px · ca. 198 dpi je Seite")
    qtbot.addWidget(d)
    assert not d.dpi_label.isHidden() and "198 dpi" in d.dpi_label.text()
    d.groesse_knoepfe["druck"].setChecked(True)
    assert "298 dpi" in d.dpi_label.text()


def test_unbekannte_und_alte_groesse_fallen_auf_standard(qtbot):
    for alt in ("gibtsnicht", "standard", "klein"):
        d = ExportDialog(None, ALLE, "JPEG", alt, None, "bogen")
        qtbot.addWidget(d)
        assert d.wahl() == ("JPEG", "digital", kodierung.STANDARD_ZIEL_MB)


@pytest.mark.parametrize("fmt, art, text", [
    ("PDF", "buch", "für die ganze PDF"), ("JPEG", "buch", "je Bild"), ("JPEG", "markierte", "je Bild"),
    ("PDF", "markierte", "je PDF (eine je Bogen)"), ("JPEG", "bogen", "für das Bild"), ("PDF", "bogen", "für die PDF"),
])
def test_zielgroesse_bezug(qtbot, fmt, art, text):
    assert ziel_bezug(fmt, art) == text
    d = ExportDialog(None, ALLE, fmt, "ziel", 5.0, art)
    qtbot.addWidget(d)
    assert d.bezug_label.text() == text


def test_echter_dialog_abbrechen_liefert_none(monkeypatch):
    monkeypatch.setattr(ExportDialog, "exec", lambda self: 0)
    assert Dialoge().export_waehlen(None, ALLE, "PNG", "digital", 10.0, "bogen") is None
    monkeypatch.setattr(ExportDialog, "exec", lambda self: 1)
    assert Dialoge().export_waehlen(None, ALLE, "PDF", "druck", 10.0, "bogen") == ("PDF", "druck", 10.0)


def test_abbrechen_exportiert_nichts(fenster, rahmen, dialoge, tmp_path, qtbot):
    _geladen(fenster, tmp_path, rahmen)
    fenster.aktion_auto_vorschau.setChecked(False)
    dialoge.export_abbrechen = True
    dialoge.ziel = str(tmp_path / "x.png")
    for art in ("bogen", "buch"):
        fenster.rendern(art)
    qtbot.wait(50)
    assert not hasattr(dialoge, "vorschlag"), "nach Abbrechen kommt kein Speichern-Dialog"
    assert rahmen.aufrufe == [] and rahmen.buch_aufrufe == [] and not fenster._export_laeuft


def test_groesse_wird_gemerkt_und_an_den_render_gegeben(qtbot, rahmen, tmp_path):
    merker = Merker(str(tmp_path / "bindify_qt.json"))
    d = FakeDialoge()

    def neu():
        f = Hauptfenster(dienst_fabrik=lambda **r: RenderDienst(rahmen.render, rahmen.anordnung, rahmen.buch,
                                                                laufend=rahmen.laufend, entprellung_s=0, tick_s=0.01, **r),
                         buch_lader=FakeBuch, dialoge=d, merker=merker)
        qtbot.addWidget(f)
        f.aktion_auto_vorschau.setChecked(False)
        return f
    f = neu()
    _geladen(f, tmp_path)
    d.ziel = None
    f.rendern("bogen")
    assert d.export_frage[2:] == ("digital", kodierung.STANDARD_ZIEL_MB, "bogen")    # Standard: „Digitale Präsentation“
    d.wahl, d.ziel = ("JPEG", "ziel", 2.5), str(tmp_path / "b.jpg")
    f.rendern("bogen")
    _bis(lambda: os.path.exists(d.ziel) and not f._export_laeuft)
    kw = rahmen.aufrufe[-1][2]
    assert kw["ziel_mb"] == 2.5
    assert merker.wert("groesse") == "ziel" and merker.wert("ziel_mb") == 2.5 and merker.wert("dateiformat") == "JPEG"
    d.wahl, d.ziel = None, None
    f2 = neu()                                                       # Neustart mit demselben Merker
    _geladen(f2, tmp_path)
    f2.rendern("bogen")
    assert d.export_frage[1:4] == ("JPEG", "ziel", 2.5)


def test_png_ignoriert_ziel_und_getippte_endung_gewinnt(fenster, rahmen, dialoge, tmp_path):
    _geladen(fenster, tmp_path, rahmen)
    fenster.aktion_auto_vorschau.setChecked(False)
    dialoge.wahl, dialoge.ziel = ("JPEG", "digital", 5.0), str(tmp_path / "b.png")    # JPEG gewählt, .png getippt
    fenster.rendern("bogen")
    _bis(lambda: rahmen.aufrufe and not fenster._export_laeuft)
    kw = rahmen.aufrufe[-1][2]
    assert rahmen.aufrufe[-1][1] == dialoge.ziel and "lange_kante_max" not in kw and "ziel_mb" not in kw
    assert fenster.einst.export.dateiformat == "PNG"


def test_druck_modus_setzt_min_pixel_und_verlustfrei(fenster, rahmen, dialoge, tmp_path):
    _geladen(fenster, tmp_path, rahmen)
    fenster.aktion_auto_vorschau.setChecked(False)
    dialoge.wahl, dialoge.ziel = ("PDF", "druck_verlustfrei", 10.0), str(tmp_path / "druck.pdf")
    fenster.rendern("bogen")
    _bis(lambda: rahmen.aufrufe and not fenster._export_laeuft)
    kw = rahmen.aufrufe[-1][2]
    assert kw["min_pixel"] == kodierung.DRUCK_MIN_PIXEL and kw["pdf_verlustfrei"] is True and kw["jpeg_subsampling"] == 0
    dialoge.wahl, dialoge.ziel = ("WebP", "druck_verlustfrei", 10.0), str(tmp_path / "druck.webp")
    fenster.rendern("bogen")
    _bis(lambda: len(rahmen.aufrufe) == 2 and not fenster._export_laeuft)
    kw2 = rahmen.aufrufe[-1][2]
    assert kw2["min_pixel"] == kodierung.DRUCK_MIN_PIXEL and kw2["webp_lossless"] is True


def test_anordnung_bekommt_die_kodierung(qtbot, dialoge, tmp_path, monkeypatch):
    gesehen = []
    f = _fenster_mit_buch_fn(qtbot, dialoge, None, anordnung_fn=lambda an, out, abbrechen=None, **kw: (
        gesehen.append(kw), Image.new("RGB", (8, 8)).save(out)))
    _geladen(f, tmp_path)
    f.ansicht_waehlen("anordnung")
    a = f.aktive_ansicht
    from bindify.render_dienst import Auftrag
    monkeypatch.setattr(a, "kann", lambda x: True)
    monkeypatch.setattr(a, "auftraege", lambda x: [Auftrag(anordnung={"buecher": []}, optionen={"qualitaet": "Hoch"})])
    dialoge.wahl, dialoge.ziel = ("JPEG", "digital", 10.0), str(tmp_path / "a.jpg")
    f.rendern("bogen")
    _bis(lambda: gesehen and not f._export_laeuft)
    assert gesehen[0]["kodierung"]["jpeg_quality"] == 85 and gesehen[0]["kodierung"]["jpeg_subsampling"] == 0
    assert f.info_label.text() != "" and f._position_text() == "Rendere Anordnung"


# ------------------------------------------------------------------ Statuszeile: Render-Position
def _fenster_mit_buch_fn(qtbot, dialoge, buch_fn, render_fn=None, anordnung_fn=None):
    """Hauptfenster mit eigenen Fake-Funktionen und ausgeschalteter Auto-Vorschau."""
    def fabrik(**r):
        return RenderDienst(render_fn or (lambda *a, **k: None), anordnung_fn or (lambda *a, **k: None), buch_fn, laufend=[],
                            entprellung_s=0, tick_s=0.01, **r)
    f = Hauptfenster(dienst_fabrik=fabrik, buch_lader=FakeBuch, dialoge=dialoge)
    qtbot.addWidget(f)
    f.aktion_auto_vorschau.setChecked(False)
    return f


def test_statuszeile_zeigt_render_position_im_ganzen_buch(qtbot, dialoge, tmp_path):
    weiter, angekommen = threading.Event(), threading.Event()

    def buch_fn(book, ziel, *, on_progress, abbrechen, **kw):
        on_progress(1, 3)
        on_progress(2, 3)
        angekommen.set()
        weiter.wait(5)
        on_progress(3, 3)
        return ziel
    f = _fenster_mit_buch_fn(qtbot, dialoge, buch_fn)
    _geladen(f, tmp_path)
    assert f.info_label.text() == "Bogen 1/3"
    dialoge.ziel = str(tmp_path / "buch.pdf")
    f.rendern("buch")
    qtbot.waitUntil(angekommen.is_set, timeout=5000)
    qtbot.waitUntil(lambda: f.info_label.text() == "Rendere Bogen 2 von 3", timeout=5000)
    f.bogen_setzen(2)                                                # Klick auf einen Bogen überschreibt sie nicht
    assert f.info_label.text() == "Rendere Bogen 2 von 3"
    assert not f.fortschritt_balken.isHidden()
    weiter.set()
    qtbot.waitUntil(lambda: not f._export_laeuft, timeout=5000)
    assert f.info_label.text() == "Bogen 3/3"                        # danach wieder die normale Info


def test_statuszeile_markierte_und_einzelner_bogen(fenster, rahmen, dialoge, tmp_path, qtbot):
    _geladen(fenster, tmp_path, rahmen)
    fenster.aktion_auto_vorschau.setChecked(False)
    rahmen.tor = threading.Event()
    fenster.markierungen = {1, 2}
    dialoge.ziel = str(tmp_path / "M.png")
    fenster.rendern("markierte")
    qtbot.waitUntil(lambda: fenster.info_label.text() == "Rendere Bogen 2 (1 von 2)", timeout=5000)
    fenster.rendern("bogen")                                         # Warteschlange: eigene Position
    rahmen.tor.set()
    qtbot.waitUntil(lambda: not fenster._export_laeuft, timeout=5000)
    assert fenster.info_label.text() == "Bogen 1/3"
    assert fenster._position_text() == "Rendere Bogen 1"             # zuletzt gelaufen: Bogen 1 allein


# ------------------------------------------------------------------ Fertig-Banner
@pytest.fixture
def alarme(monkeypatch):
    liste = []
    monkeypatch.setattr(hf.QApplication, "alert", staticmethod(lambda w, ms=0: liste.append((w, ms))))
    return liste


def test_banner_bei_erfolg_mit_oeffnen_und_finder(fenster, rahmen, dialoge, tmp_path, qtbot, alarme):
    _geladen(fenster, tmp_path, rahmen)
    fenster.aktion_auto_vorschau.setChecked(False)
    assert fenster.fertig_banner.isHidden()
    dialoge.ziel = str(tmp_path / "bogen.png")
    fenster.rendern("bogen")
    qtbot.waitUntil(lambda: not fenster.fertig_banner.isHidden(), timeout=5000)
    assert fenster.fertig_label.text() == "Fertig: bogen.png" and os.path.isfile(dialoge.ziel)
    fenster.oeffnen_knopf.click()
    fenster.zeige_knopf.click()
    assert dialoge.geoeffnet == [dialoge.ziel] and dialoge.gezeigt == [dialoge.ziel]
    assert alarme == [(fenster, 0)]
    fenster.banner_schliessen.click()
    assert fenster.fertig_banner.isHidden()


def test_banner_verschwindet_beim_naechsten_render(fenster, rahmen, dialoge, tmp_path, qtbot, alarme):
    _geladen(fenster, tmp_path, rahmen)
    fenster.aktion_auto_vorschau.setChecked(False)
    dialoge.ziel = str(tmp_path / "a.png")
    fenster.rendern("bogen")
    qtbot.waitUntil(lambda: not fenster.fertig_banner.isHidden(), timeout=5000)
    fenster.rendern("vorschau")                                      # eine Vorschau lässt es stehen
    qtbot.waitUntil(lambda: fenster._vorschau_ticket is None, timeout=5000)
    assert not fenster.fertig_banner.isHidden()
    rahmen.tor = threading.Event()
    dialoge.ziel = str(tmp_path / "b.png")
    fenster.rendern("bogen")
    assert fenster.fertig_banner.isHidden()
    rahmen.tor.set()
    qtbot.waitUntil(lambda: not fenster.fertig_banner.isHidden(), timeout=5000)


def test_kein_banner_bei_fehler(qtbot, dialoge, tmp_path, alarme):
    def kaputt(book, idx, out, **kw):
        raise RuntimeError("Blender kaputt")
    f = _fenster_mit_buch_fn(qtbot, dialoge, None, render_fn=kaputt)
    _geladen(f, tmp_path)
    dialoge.ziel = str(tmp_path / "x.png")
    f.rendern("bogen")
    qtbot.waitUntil(lambda: not f._export_laeuft and "Fehler" in f.statuszeile.text(), timeout=5000)
    assert f.fertig_banner.isHidden() and alarme == []


def test_kein_banner_bei_abbruch(fenster, rahmen, dialoge, tmp_path, qtbot, alarme):
    _geladen(fenster, tmp_path, rahmen)
    fenster.aktion_auto_vorschau.setChecked(False)
    rahmen.blockieren = True
    dialoge.ziel = str(tmp_path / "x.png")
    fenster.rendern("bogen")
    qtbot.waitUntil(lambda: bool(rahmen.laufend), timeout=5000)
    fenster.abbrechen()
    qtbot.waitUntil(lambda: not fenster._export_laeuft, timeout=5000)
    assert fenster.fertig_banner.isHidden() and alarme == [] and fenster.statuszeile.text() == "Abgebrochen."


def test_hinweis_wenn_zielgroesse_nicht_erreicht(qtbot, dialoge, tmp_path, alarme):
    """Der Fake-Render kodiert nicht: die Datei ist größer als das Ziel, Banner und Statuszeile nennen die echte Größe."""
    def gross(book, idx, out, **kw):
        with open(out, "wb") as f:
            f.write(b"\0" * 300_000)
    f = _fenster_mit_buch_fn(qtbot, dialoge, None, render_fn=gross)
    _geladen(f, tmp_path)
    dialoge.wahl, dialoge.ziel = ("JPEG", "ziel", 0.1), str(tmp_path / "z.jpg")
    f.rendern("bogen")
    qtbot.waitUntil(lambda: not f.fertig_banner.isHidden(), timeout=5000)
    assert "Ziel 0,1 MB nicht erreichbar – Ergebnis 0,3 MB" in f.fertig_label.text()
    assert "nicht erreichbar" in f.statuszeile.text()


# ------------------------------------------------------------------ Renderauflösung zur Zielgröße
def _vorschlag(fmt, mb):
    return 4000, (2400 if fmt in ("JPEG", "PDF") and mb < 3 else None)


def test_pixel_vorschlag_nur_mit_zielgroesse(qtbot):
    gesehen = []
    d = ExportDialog(None, ALLE, "JPEG", "digital", 2.0, "bogen", pixel_vorschlag=_vorschlag,
                     dpi_info=lambda g, kappe=None: gesehen.append(kappe) or f"{kappe or 4000} px")
    qtbot.addWidget(d)
    assert d.pixel_zeile_widget.isHidden() and d.pixel_kappe() is None          # ohne Zielgröße kein Vorschlag
    d.ziel_check.setChecked(True)
    assert not d.pixel_zeile_widget.isHidden() and d.pixel_kappe() == 2400
    assert "2400 statt 4000 px" in d.pixel_check.text() and "64 %" in d.pixel_check.text()
    assert d.dpi_label.text() == "2400 px"                                       # Auflösung zeigt die neue Kante
    d.ziel_feld.setValue(5.0)                                                    # großes Ziel: lohnt nicht
    assert d.pixel_zeile_widget.isHidden() and d.pixel_kappe() is None and d.dpi_label.text() == "4000 px"
    d.ziel_feld.setValue(1.0)
    d.pixel_check.setChecked(False)
    assert d.pixel_kappe() is None and d.wahl() == ("JPEG", "ziel", 1.0)
    d.pixel_check.setChecked(True)
    d.format_knoepfe["PNG"].setChecked(True)                                     # PNG: keine Zielgröße
    assert d.pixel_kappe() is None
    d.format_knoepfe["PDF"].setChecked(True)
    d.groesse_knoepfe["druck"].setChecked(True)                                  # Druck: volle Pixel
    assert d.pixel_kappe() is None


def test_pixel_vorschlag_haekchen_vorgabe(qtbot):
    d = ExportDialog(None, ALLE, "JPEG", "ziel", 1.0, "bogen", pixel_vorschlag=_vorschlag, pixel_anpassen=False)
    qtbot.addWidget(d)
    assert not d.pixel_zeile_widget.isHidden() and not d.pixel_check.isChecked() and d.pixel_kappe() is None


def test_echter_dialog_liefert_pixel_kappe(monkeypatch):
    monkeypatch.setattr(ExportDialog, "exec", lambda self: 1)
    assert Dialoge().export_waehlen(None, ALLE, "JPEG", "ziel", 1.0, "bogen", pixel_vorschlag=_vorschlag) == (
        "JPEG", "ziel", 1.0, 2400, True)
    assert Dialoge().export_waehlen(None, ALLE, "JPEG", "ziel", 1.0, "bogen", pixel_vorschlag=_vorschlag,
                                    pixel_anpassen=False) == ("JPEG", "ziel", 1.0, None, False)


def test_pixel_kappe_senkt_die_renderpixel(fenster, rahmen, dialoge, tmp_path):
    _geladen(fenster, tmp_path, rahmen)
    fenster.aktion_auto_vorschau.setChecked(False)
    px = fenster.einst.als_render_optionen(0)["pixels"]
    assert px > 2400
    dialoge.wahl, dialoge.ziel = ("JPEG", "ziel", 0.5, 2400, True), str(tmp_path / "k.jpg")
    fenster.rendern("bogen")
    _bis(lambda: rahmen.aufrufe and not fenster._export_laeuft)
    assert rahmen.aufrufe[-1][2]["pixels"] == 2400
    assert fenster.merker.wert("pixel_anpassen") is True
    dialoge.wahl, dialoge.ziel = ("PNG", "digital", 0.5, 2400, False), str(tmp_path / "k.png")   # PNG: keine Kappe
    fenster.rendern("bogen")
    _bis(lambda: len(rahmen.aufrufe) == 2 and not fenster._export_laeuft)
    assert rahmen.aufrufe[-1][2]["pixels"] == px and fenster.merker.wert("pixel_anpassen") is False


def test_pixel_vorschlag_des_fensters(fenster, tmp_path):
    _geladen(fenster, tmp_path)
    px = fenster.einst.als_render_optionen(0)["pixels"]
    assert fenster._pixel_vorschlag("JPEG", 100.0, "bogen") == (px, None)
    assert fenster._pixel_vorschlag("PNG", 0.1, "bogen") == (px, None)
    einzeln = fenster._pixel_vorschlag("PDF", 0.6, "bogen")[1]
    ganz = fenster._pixel_vorschlag("PDF", 0.6, "buch")[1]          # alle Bögen teilen sich die PDF
    assert ganz is not None and (einzeln is None or ganz <= einzeln)
    assert kodierung.MIN_KANTE <= ganz < px
