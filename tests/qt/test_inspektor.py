"""Inspektor (S6): Widgets aus Feld-Metadaten und Texten, Verlauf, Sperrgründe, Rezepte. Nur offscreen."""
import sys
import types

import pytest
from PySide6.QtWidgets import QCheckBox, QLabel

from bindify import texte
from bindify.einstellungen import FELDER, FELDPFADE, Einstellungen
from bindify.verlauf import Verlauf
from bindify_qt import inspektor as insp_modul
from bindify_qt.inspektor import Inspektor


class FakeDialoge:
    """Ersetzt alle modalen Dialoge (hängen offscreen)."""
    farbe_antwort = None
    bild_antwort = None

    def farbe(self, parent, aktuell):
        return self.farbe_antwort

    def bild(self, parent):
        return self.bild_antwort


@pytest.fixture
def insp(qtbot):
    einst = Einstellungen()
    verlauf = Verlauf(einst)
    i = Inspektor(einst, verlauf, dialoge=FakeDialoge())
    qtbot.addWidget(i)
    return i


def test_jedes_feld_hat_ein_widget(insp):
    # Dateityp: Speichern-Dialog; Tempo und Lüftergrenze: Lüfterregler in der Werkzeugleiste
    assert set(insp.felder) == set(FELDPFADE) - {"export.dateiformat", "export.tempo", "export.luefter_grenze"}
    for pfad, w in insp.felder.items():
        assert w.pfad == pfad
        assert w.parent() is not None


def test_beschriftung_und_tooltip_aus_texten(insp):
    w = insp.felder["licht.hoehe"]
    t = texte.TEXTE["licht.hoehe"]
    assert t.beschriftung in w.label.text()
    assert w.toolTip() == t.tooltip


def test_schieber_drag_ist_ein_rueckgaengig_schritt(insp):
    w = insp.felder["licht.hoehe"]
    standard = FELDER["licht.hoehe"].standard
    w.regler.setSliderDown(True)
    for v in (3, 5, 9):
        w.regler.setValue(v)
    w.regler.setSliderDown(False)
    neu = insp.einst.licht.hoehe
    assert neu != standard
    insp.verlauf.rueckgaengig()
    assert insp.einst.licht.hoehe == standard
    assert not insp.verlauf.kann_rueckgaengig, "ein Drag darf genau einen Schritt ergeben"


def test_zahlenfeld_setzt_wert_und_wird_begrenzt(insp):
    w = insp.felder["seiten.woelbung_mm"]
    w.feld.setValue(6.5)
    assert insp.einst.seiten.woelbung_mm == 6.5
    assert w.regler.value() == round((6.5 - FELDER["seiten.woelbung_mm"].min) / FELDER["seiten.woelbung_mm"].schritt)


def test_auswahl_schreibt_renderwert(insp):
    w = insp.felder["bild.look"]
    w.eingabe.setCurrentIndex(w.eingabe.findData("haptisch"))
    assert insp.einst.bild.look == "haptisch"
    assert w.eingabe.currentText() == "Haptisch"


def test_schalter(insp):
    w = insp.felder["seiten.hand"]
    w.eingabe.setChecked(True)
    assert insp.einst.seiten.hand is True


def test_rueckgaengig_synchronisiert_widgets_ohne_neuen_schritt(insp):
    w = insp.felder["seiten.woelbung_mm"]
    w.feld.setValue(9.0)
    insp.verlauf.rueckgaengig()
    assert w.feld.value() == FELDER["seiten.woelbung_mm"].standard
    assert not insp.verlauf.kann_rueckgaengig
    assert insp.verlauf.kann_wiederholen
    insp.verlauf.wiederholen()
    assert w.feld.value() == 9.0


def test_sperrgrund_sichtbar_und_aufgehoben(insp):
    w = insp.felder["licht.hoehe"]
    assert not w.hinweis.isHidden()
    assert "Haptisch" in w.hinweis.text()
    assert not w.eingaben.isEnabled()
    insp.verlauf.aendern("bild.look", "haptisch")
    assert w.hinweis.isHidden()
    assert w.eingaben.isEnabled()


def test_jede_sperre_hat_einen_anzeigetext(insp):
    """Kein gesperrtes Feld zeigt einen leeren Hinweis, in welchem Zustand auch immer."""
    zustaende = [{}, {"bild.look": "haptisch"}, {"bild.look": "haptisch", "kamera.schaerfentiefe": False},
                 {"cover.material": "ohne Umschlag"}, {"cover.ansicht": "closed"}, {"export.dateiformat": "JPEG"},
                 {"bindung.art": "faden"}, {"cover.material": "Leinen", "cover.klappen": "vorne"}]
    for z in zustaende:
        e = Einstellungen()
        for p, v in z.items():
            e.setzen(p, v)
        for pfad, meta in FELDER.items():
            grund = meta.sperre(e, 0) if meta.sperre else None
            if grund:
                assert texte.SPGRUENDE[grund].strip()


def test_auto_felder_koennen_none(insp):
    w = insp.felder["papier.dicke_mm"]
    assert insp.einst.papier.dicke_mm is None
    assert w.auto.isChecked()
    assert not w.feld.isEnabled()
    w.auto.setChecked(False)
    assert isinstance(insp.einst.papier.dicke_mm, float)
    w.auto.setChecked(True)
    assert insp.einst.papier.dicke_mm is None


def test_auto_aus_startet_mit_sinnvollem_wert(insp):
    """Wer „Auto“ abschaltet, startet beim Wert, den Auto liefert, nicht am Rand des Bereichs (z. B. 500 px)."""
    insp.felder["export.pixel"].auto.setChecked(False)
    assert insp.einst.export.pixel == 4000                     # Güte Hoch
    insp.verlauf.aendern("bild.look", "haptisch")
    insp.felder["bild.buchgroesse_pct"].auto.setChecked(False)
    assert insp.einst.bild.buchgroesse_pct == 65               # Vorgabe des Looks
    insp.felder["papier.dicke_mm"].auto.setChecked(False)
    assert insp.einst.papier.dicke_mm == 10.0


def test_auto_auswahl(insp):
    w = insp.felder["cover.motiv"]
    assert w.eingabe.currentData() is None
    w.eingabe.setCurrentIndex(w.eingabe.findData("geprägt"))
    assert insp.einst.cover.motiv == "geprägt"


def test_ungueltiges_bildformat_zeigt_meldung_und_bleibt_unveraendert(insp):
    w = insp.felder["bild.format"]
    vorher = insp.einst.bild.format
    w.eingabe.setEditText("Unsinn")
    w.eingabe.lineEdit().editingFinished.emit()
    assert insp.einst.bild.format == vorher
    assert not insp.meldung.isHidden()
    assert w.eingabe.currentText() == vorher
    w.eingabe.setEditText("297x210")
    w.eingabe.lineEdit().editingFinished.emit()
    assert insp.einst.bild.format == "297x210"
    assert insp.meldung.isHidden()


def test_farbe_ueber_dialog(insp):
    insp.verlauf.aendern("cover.material", "Leinen")       # Leinenfarbe ist sonst gesperrt
    insp.dialoge.farbe_antwort = "#112233"
    insp.felder["cover.farbe"].eingabe.click()
    assert insp.einst.cover.farbe == "#112233"
    insp.dialoge.farbe_antwort = None            # Abbruch im Dialog ändert nichts
    insp.felder["cover.farbe"].eingabe.click()
    assert insp.einst.cover.farbe == "#112233"


def test_bild_waehlen_und_entfernen(insp):
    insp.verlauf.aendern("seiten.einleger", True)     # ohne Einleger ist das Bildfeld gesperrt (MED-24)
    w = insp.felder["seiten.einleger_bild"]
    insp.dialoge.bild_antwort = "/tmp/x.png"
    w.waehlen.click()
    assert insp.einst.seiten.einleger_bild == "/tmp/x.png"
    w.entfernen.click()
    assert insp.einst.seiten.einleger_bild is None


def test_ziel_bogen_schreibt_abweichung_nur_bei_bogenfaehigen_feldern(insp):
    insp.ziel_bogen = 2
    insp.bogen_knopf.click()                         # ausdrücklich: nur für diesen Bogen
    insp.felder["licht.hoehe"].feld.setValue(50.0)
    assert insp.einst.abweichungen[2] == {"licht.hoehe": 50.0}
    assert insp.einst.licht.hoehe == FELDER["licht.hoehe"].standard
    assert insp.felder["licht.hoehe"].abweichend
    insp.felder["export.guete"].eingabe.setCurrentIndex(insp.felder["export.guete"].eingabe.findData("Maximal"))
    assert insp.einst.export.guete == "Maximal"      # Buch-Feld bleibt global
    insp.ziel_bogen = 1                              # anderer Bogen: Standardwert, keine Markierung
    assert insp.felder["licht.hoehe"].feld.value() == FELDER["licht.hoehe"].standard
    assert not insp.felder["licht.hoehe"].abweichend


def test_erweitert_ist_eingeklappt(insp):
    ab = insp.abschnitte["seiten"]
    w = insp.felder["seiten.lockerheit"]
    assert FELDER["seiten.lockerheit"].gruppe == "erweitert"
    assert w.isHidden() or w.parent().isHidden()
    ab.erweitert_knopf.click()
    assert not w.parent().isHidden() and not w.isHidden()
    assert not insp.felder["seiten.woelbung_mm"].isHidden()    # Haupt war immer offen


def test_ansicht_zeigt_nur_gewaehlte_gruppen_und_blendet_felder_aus(insp):
    insp.setze_ansicht(["stehend.kamera", "papier"], versteckt={"papier.grammatur"})
    assert not insp.abschnitte["stehend.kamera"].isHidden()
    assert insp.abschnitte["licht"].isHidden()
    assert insp.felder["papier.grammatur"].isHidden()
    assert not insp.felder["papier.ton"].isHidden()


def test_eigene_gruppe_einer_ansicht(insp, qtbot):
    from PySide6.QtWidgets import QLabel
    insp.eigene_gruppe("anordnung", "Anordnung", QLabel("Spalten"))
    insp.setze_ansicht(["anordnung"])
    assert not insp.abschnitte["anordnung"].isHidden()
    assert insp.abschnitte["licht"].isHidden()


def test_ein_zustand_papier_in_beiden_ansichten_dasselbe_widget(insp):
    w = insp.felder["papier.ton"]
    insp.setze_ansicht(["papier"])
    assert insp.felder["papier.ton"] is w
    insp.setze_ansicht(["papier", "stehend.kamera"])
    assert insp.felder["papier.ton"] is w


def _fake_rezepte(monkeypatch, angewendet):
    mod = types.SimpleNamespace()
    mod.alle = lambda: [types.SimpleNamespace(name="Studio Repro weiß", ansicht="bögen", beschreibung="weiß"),
                        types.SimpleNamespace(name="Haptisch dunkel", ansicht="stehend", beschreibung="")]
    mod.anwenden = lambda einst, rezept, verlauf: angewendet.append(rezept.name)
    monkeypatch.setattr(insp_modul, "rezepte_modul", mod)


def test_rezepte_kacheln_wenn_modul_da(qtbot, monkeypatch):
    angewendet = []
    _fake_rezepte(monkeypatch, angewendet)
    einst = Einstellungen()
    i = Inspektor(einst, Verlauf(einst), dialoge=FakeDialoge())
    qtbot.addWidget(i)
    assert [k.text() for k in i.rezept_knoepfe] == ["Studio Repro weiß", "Haptisch dunkel"]
    i.rezept_knoepfe[1].click()
    assert angewendet == ["Haptisch dunkel"]


def test_rezepte_nur_der_aktiven_ansicht(qtbot, monkeypatch):
    _fake_rezepte(monkeypatch, [])
    einst = Einstellungen()
    i = Inspektor(einst, Verlauf(einst), dialoge=FakeDialoge())
    qtbot.addWidget(i)
    i.rezepte_zeigen(True, "stehend")
    assert [k.isHidden() for k in i.rezept_knoepfe] == [True, False]
    assert i.rezept_knoepfe[0].toolTip() == "weiß"
    i.rezepte_zeigen(False)
    assert i.rezept_bereich.isHidden()


def test_checkbox_fuer_schalter_hat_keine_doppelte_beschriftung(insp):
    w = insp.felder["kamera.schaerfentiefe"]
    assert isinstance(w.eingabe, QCheckBox)
    assert w.eingabe.text() == texte.TEXTE["kamera.schaerfentiefe"].beschriftung


# --- Bildformat „Auto“ und Hinweis bei zu kleinem Buch
@pytest.fixture
def insp_a4(qtbot):
    einst = Einstellungen()
    i = Inspektor(einst, Verlauf(einst), dialoge=FakeDialoge(), seitenmasse=lambda: (210, 297))
    qtbot.addWidget(i)
    return i


def test_bildformat_bietet_auto_zuerst_an(insp):
    w = insp.felder["bild.format"]
    assert w.eingabe.itemText(0) == "Auto" and w.eingabe.itemText(1) == "3:2"
    w.eingabe.setEditText("Auto")
    w.eingabe.lineEdit().editingFinished.emit()
    assert insp.einst.bild.format == "auto"
    assert w.eingabe.currentText() == "Auto"                   # Anzeige über Wertnamen, Modell hat "auto"


def test_hinweis_bei_festem_format_mit_vorschlag_auto(insp_a4):
    insp_a4.verlauf.aendern("bild.format", "16:9")             # A4 + 82 %: oben/unten an, Breite nur ~65 %
    assert not insp_a4.format_hinweis.isHidden()
    t = insp_a4.format_hinweis.text()
    assert "65 %" in t and "82 % der Bildhöhe" in t and "Auto" in t
    insp_a4.verlauf.aendern("bild.format", "auto")
    assert insp_a4.format_hinweis.isHidden()


def test_hinweis_nur_ab_acht_prozentpunkten_und_nur_repro(insp_a4):
    insp_a4.verlauf.aendern("bild.format", "3:2")              # 82 % -> ~77 % der Breite: nur 5 Punkte weniger
    assert insp_a4.format_hinweis.isHidden()
    insp_a4.verlauf.aendern("bild.format", "16:9")
    assert not insp_a4.format_hinweis.isHidden()
    insp_a4.verlauf.aendern("bild.look", "haptisch")
    assert insp_a4.format_hinweis.isHidden()


def test_kein_hinweis_ohne_buch(insp):
    assert insp.format_hinweis.isHidden()


def test_bild_feld_schreibt_global_auch_mit_ziel_bogen(insp):
    insp.ziel_bogen = 3
    w = insp.felder["bild.hintergrund"]
    w.eingabe.setCurrentIndex(w.eingabe.findData("white"))
    assert insp.einst.bild.hintergrund == "white" and insp.einst.abweichungen == {}
    insp.ziel_bogen = 0
    assert insp.felder["bild.hintergrund"].eingabe.currentData() == "white"


# --- Presets als Kacheln mit Beispielbild
def test_alle_presets_als_kacheln_mit_beispielbild(qtbot):
    from bindify import rezepte
    einst = Einstellungen()
    i = Inspektor(einst, Verlauf(einst), dialoge=FakeDialoge())
    qtbot.addWidget(i)
    eingebaut = [r for r in rezepte.alle() if r.eingebaut]
    assert len(eingebaut) >= 5
    karten = {k.text(): k for k in i.rezept_knoepfe}
    for r in eingebaut:
        k = karten[r.name]
        assert r.bild and k.bild is not None and not k.bild.isNull() and not k.bild_fehlt, r.name
    assert not any(k.bild_fehlt for k in i.rezept_knoepfe)


def test_presets_raster_zwei_spalten_alle_sichtbar_ohne_luecken(qtbot):
    einst = Einstellungen()
    i = Inspektor(einst, Verlauf(einst), dialoge=FakeDialoge())
    qtbot.addWidget(i)
    i.show()
    r = i._raster
    pos = [r.getItemPosition(r.indexOf(k))[:2] for k in i.rezept_knoepfe]
    assert pos == [(n // 2, n % 2) for n in range(len(pos))]
    assert all(k.isVisible() for k in i.rezept_knoepfe)
    assert max(c for _, c in pos) == 1                                   # zwei Spalten, nicht ein Streifen
    i.rezepte_zeigen(True, "stehend")                                    # Filter: lückenlos neu legen
    sichtbar = [k for k in i.rezept_knoepfe if not k.isHidden()]
    assert 0 < len(sichtbar) < len(i.rezept_knoepfe)
    assert [r.getItemPosition(r.indexOf(k))[:2] for k in sichtbar] == [(n // 2, n % 2) for n in range(len(sichtbar))]


def test_presets_titel_statt_rezepte(qtbot):
    einst = Einstellungen()
    i = Inspektor(einst, Verlauf(einst), dialoge=FakeDialoge())
    qtbot.addWidget(i)
    titel = [l.text() for l in i.rezept_bereich.findChildren(QLabel)]
    assert "Presets" in titel and not any("Rezept" in t for t in titel)


def test_beispielbilder_im_build_gebuendelt():
    from pathlib import Path
    spec = (Path(__file__).resolve().parents[2] / "Bindify.spec").read_text(encoding="utf-8")
    assert "('bindify_qt/ressourcen', 'bindify_qt/ressourcen')" in spec        # Ordner presets/ liegt darin
    assert "('THIRD_PARTY_LICENSES.txt', '.')" in spec and "('LICENSE', '.')" in spec and "collect_submodules('fontTools.subset')" in spec
    from bindify import rezepte
    assert all((rezepte.ORDNER.parent.parent / "bindify_qt" / "ressourcen" / "presets" / f"{r.bild}.png").is_file()
               for r in rezepte.eingebaute())


# --- Einstellungen gelten standardmäßig fürs ganze Buch; Abweichung nur per „Nur für diesen Bogen“
def test_standard_ist_global_auch_mit_ziel_bogen(insp):
    insp.ziel_bogen = 2
    assert not insp.bogen_knopf.isChecked() and not insp.bogen_leiste.isHidden()
    insp.felder["licht.hoehe"].feld.setValue(50.0)
    assert insp.einst.licht.hoehe == 50.0 and insp.einst.abweichungen == {}
    assert "ganze Buch" in insp.bogen_hinweis.text()


def test_nur_bogen_schalter_schreibt_abweichung_und_geht_beim_bogenwechsel_aus(insp):
    insp.ziel_bogen = 2
    insp.bogen_knopf.click()
    assert "Bogen 3" in insp.bogen_hinweis.text()
    insp.felder["licht.hoehe"].feld.setValue(50.0)
    assert insp.einst.abweichungen == {2: {"licht.hoehe": 50.0}}
    insp.ziel_bogen = 1
    assert not insp.bogen_knopf.isChecked()
    insp.felder["licht.hoehe"].feld.setValue(40.0)
    assert insp.einst.licht.hoehe == 40.0 and insp.einst.abweichungen == {2: {"licht.hoehe": 50.0}}


def test_globale_aenderung_ersetzt_abweichung_des_aktuellen_bogens_in_einem_schritt(insp):
    insp.einst.abweichung_setzen(2, "licht.hoehe", 50.0)
    insp.einst.abweichung_setzen(3, "licht.hoehe", 20.0)
    insp.ziel_bogen = 2
    insp.felder["licht.hoehe"].feld.setValue(44.0)
    assert insp.einst.licht.hoehe == 44.0
    assert insp.einst.abweichungen == {3: {"licht.hoehe": 20.0}}       # nur Bogen 3 behält seine
    assert insp.felder["licht.hoehe"].feld.value() == 44.0
    insp.verlauf.rueckgaengig()
    assert insp.einst.abweichungen[2] == {"licht.hoehe": 50.0} and insp.einst.licht.hoehe != 44.0


def test_schalter_nur_mit_ziel_bogen_sichtbar(insp):
    assert insp.bogen_leiste.isHidden()
    insp.ziel_bogen = 0
    assert not insp.bogen_leiste.isHidden()
    insp.ziel_bogen = None
    assert insp.bogen_leiste.isHidden()


# --- Klappenseite: Zahlenfeld statt Schieber
def test_klappenseite_ist_zahlenfeld_ohne_schieber(insp):
    from PySide6.QtWidgets import QSpinBox
    w = insp.felder["cover.klappen_seite"]
    assert isinstance(w.feld, QSpinBox) and w.regler.isHidden()
    assert w.eingaben.layout().indexOf(w.regler) == -1
    assert w.auto is not None                                          # „Auto“ bleibt
    w2 = insp.felder["cover.klappen_breite_mm"]
    assert w2.eingaben.layout().indexOf(w2.regler) != -1               # andere Zahlenfelder behalten den Schieber
    insp.einst.cover.klappen = "vorne"
    insp.synchronisieren()
    w.auto.setChecked(False)
    w.feld.setValue(7)
    assert insp.einst.cover.klappen_seite == 7


# --- Eigene Presets: speichern, umbenennen, überschreiben, löschen (Datei nur in tmp_path)
@pytest.fixture
def eigene_insp(qtbot, tmp_path, monkeypatch):
    from bindify import rezepte
    monkeypatch.setattr(rezepte, "_eigene_datei", lambda: tmp_path / "rezepte_eigene.json")

    def bauen():
        einst = Einstellungen()
        i = Inspektor(einst, Verlauf(einst), dialoge=FakeDialoge())
        qtbot.addWidget(i)
        i.antworten, i.bestaetigt = [], []
        i._preset_fragen = lambda titel, name="", beschreibung="": i.antworten.pop(0)
        i._loeschen_bestaetigen = lambda name: i.bestaetigt.pop(0)
        return i
    return bauen


def _karte(i, name):
    return next(k for k in i.rezept_knoepfe if k.text() == name)


def test_speichern_legt_eigene_kachel_hinter_den_eingebauten_an(eigene_insp):
    from bindify import rezepte
    i = eigene_insp()
    n = len(i.rezept_knoepfe)
    i.verlauf.aendern("bild.look", "haptisch")
    i.antworten.append(("Mein Look", "Eine Zeile."))
    i.preset_speichern_knopf.click()
    assert len(i.rezept_knoepfe) == n + 1
    k = i.rezept_knoepfe[-1]
    assert (k.text(), k.toolTip(), k.eigen, k.bild_fehlt) == ("Mein Look", "Eine Zeile.", True, False)
    assert not any(x.eigen for x in i.rezept_knoepfe[:-1])
    k.resize(160, k.HOEHE)
    assert not k.grab().isNull()                                   # Marke „Eigen“ zeichnet ohne Fehler
    assert rezepte.eigene()[0].werte["bild.look"] == "haptisch"
    i.antworten.append(None)                                       # Abbrechen ändert nichts
    i.preset_speichern_knopf.click()
    assert len(i.rezept_knoepfe) == n + 1


def test_speichern_ersetzt_nie_stillschweigend(eigene_insp):
    from bindify import rezepte
    i = eigene_insp()
    i.antworten += [("A", ""), ("A", "")]
    i.als_preset_speichern()
    i.verlauf.aendern("bild.look", "haptisch")
    i.als_preset_speichern()
    assert not i.meldung.isHidden() and "Überschreiben" in i.meldung.text()
    assert rezepte.eigene()[0].werte["bild.look"] == "repro"      # der erste Stand blieb


def test_speichern_in_der_aktiven_ansicht_filter_bleibt(eigene_insp):
    from bindify import rezepte
    i = eigene_insp()
    i.rezepte_zeigen(True, "stehend")
    i.antworten.append(("Steh", ""))
    i.als_preset_speichern()
    assert rezepte.eigene()[0].ansicht == "stehend"
    sichtbar = [k for k in i.rezept_knoepfe if not k.isHidden()]
    assert _karte(i, "Steh") in sichtbar and all(a == "stehend" for k, a in zip(i.rezept_knoepfe, i._rezept_ansichten)
                                                  if not k.isHidden())


def test_umbenennen_ueberschreiben_loeschen_per_kontextmenue(eigene_insp):
    from bindify import rezepte
    i = eigene_insp()
    i.antworten.append(("A", "Satz."))
    i.als_preset_speichern()
    menue = i.preset_menue(rezepte.eigene()[0])
    aktionen = {a.text(): a for a in menue.actions() if a.text()}
    assert list(aktionen) == ["Umbenennen …", "Mit aktuellen Einstellungen überschreiben", "Löschen"]

    i.antworten.append(("B", "Satz."))
    aktionen["Umbenennen …"].trigger()
    assert [r.name for r in rezepte.eigene()] == ["B"] and _karte(i, "B").eigen

    i.verlauf.aendern("bild.look", "haptisch")
    i.preset_menue(rezepte.eigene()[0]).actions()[1].trigger()     # überschreiben
    assert rezepte.eigene()[0].werte["bild.look"] == "haptisch" and rezepte.eigene()[0].beschreibung == "Satz."

    loeschen = i.preset_menue(rezepte.eigene()[0]).actions()[-1]
    i.bestaetigt.append(False)                                     # Nein: bleibt
    loeschen.trigger()
    assert [r.name for r in rezepte.eigene()] == ["B"]
    i.bestaetigt.append(True)
    loeschen.trigger()
    assert rezepte.eigene() == [] and not any(k.text() == "B" for k in i.rezept_knoepfe)


def test_eigene_presets_ueberstehen_neustart(eigene_insp):
    i = eigene_insp()
    i.antworten.append(("Bleibt", ""))
    i.als_preset_speichern()
    neu = eigene_insp()                                            # neuer Inspektor liest die Datei
    assert _karte(neu, "Bleibt").eigen


def test_eingebaute_ohne_menue_und_nicht_loeschbar(eigene_insp):
    from PySide6.QtCore import Qt
    from bindify import rezepte
    i = eigene_insp()
    eingebaut = [k for k in i.rezept_knoepfe if not k.eigen]
    assert eingebaut and all(k.contextMenuPolicy() != Qt.CustomContextMenu for k in eingebaut)
    with pytest.raises(ValueError):
        rezepte.loeschen(eingebaut[0].text())


def test_bereich_mit_speichern_knopf_auch_ohne_kachel(qtbot, monkeypatch):
    _fake_rezepte(monkeypatch, [])
    einst = Einstellungen()
    i = Inspektor(einst, Verlauf(einst), dialoge=FakeDialoge())
    qtbot.addWidget(i)
    i.rezepte_zeigen(True, "anordnung")
    assert not i.rezept_bereich.isHidden() and not i.preset_speichern_knopf.isHidden()


def test_preset_der_anordnung_speichert_das_raster(eigene_insp):
    from bindify import rezepte
    i = eigene_insp()
    i.raster_quelle = lambda: {"spalten": 3, "reihen": 2}
    i._rezepte_filter = (True, "anordnung")
    i.antworten.append(("Tisch", ""))
    i.als_preset_speichern()
    assert rezepte.eigene()[0].anordnung == {"spalten": 3, "reihen": 2}
    i.raster_quelle = lambda: {"spalten": 1, "reihen": 4}
    i._ueberschreiben(rezepte.eigene()[0])
    assert rezepte.eigene()[0].anordnung == {"spalten": 1, "reihen": 4}
