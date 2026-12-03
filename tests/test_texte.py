import re
from collections import Counter

from bindify import einstellungen
from bindify import texte
from buchgeometrie import COVER_MATERIALIEN
from bindify.einstellungen import Einstellungen, FELDER
from bindify.texte import (ART_AUSWAHL, ART_FREITEXT, ART_KNOPF, ART_SCHALTER, ART_ZAHL, ERWEITERT, HAUPT,
                           SPGRUENDE, TEXTE, TEXTE_ANORDNUNG, WERTNAMEN, WERTNAMEN_FELD, alle, sperrgrund_text, text)

MODELL_ART = {"zahl": ART_ZAHL, "ganzzahl": ART_ZAHL, "auswahl": ART_AUSWAHL, "schalter": ART_SCHALTER,
              "farbe": ART_KNOPF, "datei": ART_KNOPF, "text": ART_FREITEXT}


def test_texte_schluessel_gleich_feldpfade():
    assert set(TEXTE) == set(einstellungen.FELDPFADE)


def test_anordnung_tabelle_getrennt():
    assert TEXTE_ANORDNUNG
    assert all(k.startswith("anordnung.") for k in TEXTE_ANORDNUNG)
    assert not set(TEXTE_ANORDNUNG) & set(TEXTE)


def test_jeder_eintrag_hat_alle_teile():
    for t in alle():
        assert t.schluessel.count(".") >= 1, t.schluessel
        assert t.beschriftung.strip(), t.schluessel
        assert isinstance(t.einheit, str), t.schluessel
        assert t.tooltip.strip(), t.schluessel
        assert t.art in {ART_ZAHL, ART_AUSWAHL, ART_SCHALTER, ART_KNOPF, ART_FREITEXT}, t.schluessel
        assert t.gruppe in {HAUPT, ERWEITERT}, t.schluessel


def test_modell_metadaten_stimmen_ueberein():
    """Gruppe, Einheit und Art je Feld passen zum Modell (Meta), Schlüssel zu FELDER."""
    for p in einstellungen.FELDPFADE:
        meta = einstellungen.FELDER[p]
        t = TEXTE[p]
        assert t.gruppe == meta.gruppe, p
        assert t.einheit == meta.einheit, p
        assert t.art == MODELL_ART[meta.art], p


def test_schluessel_eindeutig():
    zaehler = Counter(t.schluessel for t in alle())
    assert all(n == 1 for n in zaehler.values())


def test_tooltip_hoechstens_120_zeichen_und_ein_satz():
    for t in alle():
        assert len(t.tooltip) <= 120, (t.schluessel, len(t.tooltip))
        assert t.tooltip.endswith("."), t.schluessel
        # genau ein Satz: kein Schlusspunkt mitten im Text, gefolgt von Großbuchstabe
        assert len(re.findall(r"\. [A-ZÄÖÜ]", t.tooltip)) == 0, t.schluessel


def test_keine_doppelten_beschriftungen_je_gruppe():
    je_gruppe = {}
    for t in alle():
        je_gruppe.setdefault(t.schluessel.split(".")[0], []).append(t.beschriftung)
    for gruppe, namen in je_gruppe.items():
        doppelt = [n for n, c in Counter(namen).items() if c > 1]
        assert not doppelt, (gruppe, doppelt)


def test_endbeschriftung_nur_bei_zahlenfeldern():
    for t in alle():
        if t.endbeschriftung is not None:
            assert t.art == ART_ZAHL, t.schluessel
            assert len(t.endbeschriftung) == 2 and all(s.strip() for s in t.endbeschriftung), t.schluessel


SPERRFAELLE = [
    # (Ursache-Schlüssel, Feldpfad, Bogen, Änderungen vorab)
    ("look_nicht_haptisch", "kamera.neigung", 0, []),
    ("einband_von_aussen", "seiten.einleger", 0, [("cover.ansicht", "closed")]),
    ("ohne_umschlag", "cover.klappen", 0, [("cover.material", "ohne Umschlag")]),
    ("klappen_aus", "cover.klappen_breite_mm", 0, [("cover.material", "Graupappe")]),
    ("kein_umblaettern", "seiten.aufstellung", 0, []),
    ("nicht_bogen_1", "cover.ansicht", 2, []),
    ("schaerfentiefe_aus", "kamera.blende", 0, [("bild.look", "haptisch"), ("kamera.schaerfentiefe", False)]),
    ("ohne_faden", "bindung.stichreihen", 0, []),
    ("nicht_graupappe", "cover.ton", 0, [("cover.material", "Leinen")]),
    ("nicht_leinen", "cover.farbe", 0, [("cover.material", "Graupappe")]),
]


def test_sperrgruende_kurze_saetze_ohne_anfuehrungszeichen():
    for schluessel, satz in SPGRUENDE.items():
        assert satz == satz.strip() and satz.endswith("."), schluessel
        assert len(satz) <= 80, (schluessel, len(satz))
        assert not re.search(r"[„“\"'»«]", satz), schluessel


def test_sperrgrund_je_ursache_liefert_genau_diesen_satz():
    for schluessel, pfad, bogen, aenderungen in SPERRFAELLE:
        e = Einstellungen()
        for feld, wert in aenderungen:
            e.setzen(feld, wert)
        assert e.gesperrt(pfad, bogen) == schluessel, (schluessel, pfad)
        assert sperrgrund_text(e, pfad, bogen) == SPGRUENDE[schluessel], (schluessel, pfad)


def test_sperrgrund_none_wenn_nicht_gesperrt():
    assert sperrgrund_text(Einstellungen(), "papier.grammatur") is None


def test_jeder_ursache_schluessel_hat_satz_und_umgekehrt():
    kombinationen = [[], [("bild.look", "haptisch")], [("bild.look", "haptisch"), ("kamera.schaerfentiefe", False)],
                     [("cover.ansicht", "closed")], [("cover.ansicht", "flip")], [("cover.ansicht", "hardcover"), ("cover.klappen", "vorne")], [("seiten.umblaettern", "right")],
                     [("kamera.schaerfentiefe", False)], [("bindung.art", "faden")],
                     [("cover.klappen", "vorne")]]
    kombinationen += [[("cover.material", m)] for m in COVER_MATERIALIEN]
    erreicht = set()
    for aenderungen in kombinationen:
        e = Einstellungen()
        for feld, wert in aenderungen:
            e.setzen(feld, wert)
        for pfad in FELDER:
            for bogen in (0, 2):
                schluessel = e.gesperrt(pfad, bogen)
                if schluessel:
                    erreicht.add(schluessel)
    assert erreicht == set(SPGRUENDE)


def test_wertnamen_deckt_alle_auswahlwerte_ab():
    fehlend = []
    for pfad, meta in FELDER.items():
        if meta.art != "auswahl":
            continue
        for wert in meta.werte:
            if not (WERTNAMEN_FELD.get(pfad, {}).get(wert) or WERTNAMEN.get(wert)):
                fehlend.append((pfad, wert))
    assert not fehlend, fehlend


def test_wertnamen_inhalt():
    assert WERTNAMEN["white_seamless"] == "Weiß nahtlos"
    assert WERTNAMEN_FELD["cover.ansicht"]["none"] == "Cover rechts im Aufschlag"
    assert WERTNAMEN_FELD["bindung.art"]["faden"] == "Fadenbindung"


def test_sprechende_begriffe_statt_technik():
    verboten = re.compile(r"\b(Seed|Lockerheit|Aufstellung|Shader|Alpha|Grammatur)\b")
    for t in alle():
        assert not verboten.search(t.beschriftung), t.schluessel
        assert not verboten.search(t.tooltip), t.schluessel


def test_keine_ascii_umlaut_ersatz():
    schlecht = re.compile(r"(Groesse|gross|fuer|ueber|waehr|Maessig|waehl|Waerme|Rueck|Stueck)")
    for t in alle():
        for feld in (t.beschriftung, t.tooltip, t.einheit, *(t.endbeschriftung or ())):
            assert not schlecht.search(feld), (t.schluessel, feld)


def test_beispiele_aus_dem_konzept():
    assert text("licht.hoehe").endbeschriftung == ("Streiflicht", "steil")
    assert text("seiten.seed").beschriftung == "Zufallsvariante"
    assert text("seiten.lockerheit").beschriftung == "Bindung locker/straff"
    assert text("seiten.aufstellung").beschriftung == "Blatt aufgestellt"
    e = Einstellungen()
    e.setzen("cover.ansicht", "closed")
    assert sperrgrund_text(e, "seiten.kanten") == SPGRUENDE["einband_von_aussen"]
    assert sperrgrund_text(e, "seiten.aufstellung") == SPGRUENDE["einband_von_aussen"]
    assert sperrgrund_text(e, "seiten.hand") == SPGRUENDE["einband_von_aussen"]
    e = Einstellungen()
    e.setzen("cover.material", "ohne Umschlag")
    assert sperrgrund_text(e, "cover.klappen_breite_mm") == SPGRUENDE["ohne_umschlag"]
    assert sperrgrund_text(Einstellungen(), "cover.ansicht", 2) == SPGRUENDE["nicht_bogen_1"]


def test_gruppen_wie_im_modell():
    assert text("licht.hoehe").gruppe == HAUPT
    assert text("seiten.falzschatten").gruppe == ERWEITERT


def test_regler_wert_tipp():
    from bindify.texte import regler_wert_tipp
    assert regler_wert_tipp(50, (1650.0, 7826.0)) == "Lüfter dreht jetzt mit 21 % der Höchstdrehzahl · Grenze 50 %"
    assert "keine Grenze" in regler_wert_tipp(100, (1650.0, 7826.0))
    assert "nicht auslesen" in regler_wert_tipp(70, None)
