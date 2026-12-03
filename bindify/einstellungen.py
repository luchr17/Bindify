"""Einstellungsmodell von Bindify: alle Regler als Dataclasses mit Metadaten, ohne GUI-Import.

Jedes Feld ist ein Blatt mit einem Pfad wie ``licht.hoehe`` (siehe FELDPFADE) und einer ``Meta``-Beschreibung
(Art, Bereich, Einheit, Standard, Gruppe haupt/erweitert, Sperrbedingung mit Grund, bogenfähig).
``Einstellungen`` gilt fürs ganze Buch; einzelne Bögen können Felder überschreiben (``abweichungen``).
``als_render_optionen`` liefert die Optionen von ``bindify.renderer.render`` (für die Standardwerte exakt die der
bisherigen GUI), ``als_stehend_optionen`` die des Stehend-Modus.
"""
import copy
import dataclasses
import math
import re
from dataclasses import dataclass, field, fields, is_dataclass
from typing import Any, Callable, Optional

from plattform import LUEFTER_GRENZE_MAX, LUEFTER_GRENZE_MIN, TEMPOS
from bindify.konstanten import (BG_ANZEIGE, EXPORT_FORMATE, FILMKORN, INSERT_MM, KLAPPEN, MARGIN, PIXEL_MAX, PIXEL_MIN,
                                QUALITY, STAND_CAM_DEFAULT, STAND_LIGHTS_DEFAULT)
from buchgeometrie import (COVER_DICKE_MAX, COVER_DICKE_MIN, COVER_MATERIAL_STANDARD, COVER_MATERIALIEN, COVER_MOTIVE,
                           FORMAT_WERTE, GRAMMATUR_MAX, GRAMMATUR_MIN, GRAMMATUR_STANDARD, GRAUTON_STANDARD, GRAUTOENE,
                           OBERFLAECHE_STANDARD, OBERFLAECHEN, OBERFLAECHE_ALIASE, PAPIER_ALIASE, PAPIERTON_STANDARD, PAPIERTOENE,
                           buchdicke_mm, cover_dicke_mm, ist_auto, klappen_quelle, seitenverhaeltnis)

# --- Konstanten aus bindify.konstanten (Quelle der Wahrheit), in der Form des Modells
GUETE_PIXEL = {k: v[0] for k, v in QUALITY.items()}
GUETEN = ("Hoch", "Maximal")                       # Export-Güte; "Vorschau" gibt es nur als Argument
EINLEGER_FORMATE = tuple(INSERT_MM)
DATEIFORMATE = tuple(EXPORT_FORMATE)
HINTERGRUENDE = tuple(BG_ANZEIGE)
LOOKS = ("repro", "haptisch")
BUCHGROESSE_STANDARD = {"repro": 82, "haptisch": 65}  # Buchbreite im Bild in Prozent (Look-Vorgabe, = 100 / MARGIN)
STEH_PIXEL_VORSCHAU = 800
STEH_KAMERA_STANDARD = dict(STAND_CAM_DEFAULT)
STEH_LICHTER_STANDARD = {l["name"]: {k: v for k, v in l.items() if k != "name"} for l in STAND_LIGHTS_DEFAULT}
STEH_LICHT_PFAD = {"Hauptlicht": "hauptlicht", "Aufhellung": "aufhellung", "Gegenlicht": "gegenlicht"}
_STEH_LICHT_FELD = {"az": "az", "el": "el", "dist": "abstand", "size": "groesse", "power": "leistung", "on": "an"}

_FARBE = re.compile(r"^#[0-9a-fA-F]{6}$")


# ------------------------------------------------------------------ Metadaten
@dataclass(frozen=True)
class Meta:
    """Beschreibung eines Feldes. ``sperre(einst, bogen) -> str | None`` liefert den Ursache-Schlüssel, falls gesperrt."""
    art: str                         # zahl | ganzzahl | auswahl | schalter | farbe | text | datei
    standard: Any
    gruppe: str = "haupt"            # "haupt" oder "erweitert"
    einheit: str = ""
    min: Optional[float] = None
    max: Optional[float] = None
    schritt: Optional[float] = None
    werte: tuple = ()                # auswahl: erlaubte Werte; text: Vorgaben zur Auswahl
    auto: bool = False               # None ist erlaubt und heißt "Auto"/"Standard"
    pro_bogen: bool = False          # darf je Bogen abweichen
    regler: bool = True              # zahl/ganzzahl: Schieber zeigen (False: nur Zahlenfeld)
    sperre: Optional[Callable] = None
    pruefer: Optional[Callable] = None
    pfad: str = ""


def _f(standard, art, **kw):
    return field(default=standard, metadata={"meta": Meta(art=art, standard=standard, **kw)})


def _zahl(standard, lo, hi, schritt, einheit="", **kw):
    return _f(standard, "zahl", min=lo, max=hi, schritt=schritt, einheit=einheit, **kw)


def _ganz(standard, lo, hi, schritt, einheit="", **kw):
    return _f(standard, "ganzzahl", min=lo, max=hi, schritt=schritt, einheit=einheit, **kw)


def _wahl(standard, werte, **kw):
    return _f(standard, "auswahl", werte=tuple(werte), **kw)


# ------------------------------------------------------------------ Sperrbedingungen (aus der bisherigen GUI übernommen)
# Jede Sperrbedingung liefert einen Ursache-Schlüssel (Satz dazu in ``bindify.texte.SPGRUENDE``) oder None.
# Die vorrangige Ursache steht zuerst.
def _haptisch(e, b):
    return None if e.bild.look == "haptisch" else "look_nicht_haptisch"


def _blende(e, b):
    return _haptisch(e, b) or (None if e.kamera.schaerfentiefe else "schaerfentiefe_aus")


def _seiten_gruppe(e, b):
    return "einband_von_aussen" if e.cover.ansicht != "none" else None


def _umblaettern_noetig(e, b):
    return _seiten_gruppe(e, b) or (None if e.seiten.umblaettern != "none" else "kein_umblaettern")


def _kanten(e, b):
    return _seiten_gruppe(e, b) or _haptisch(e, b)


def _hand(e, b):
    return _seiten_gruppe(e, b) or _haptisch(e, b) or _umblaettern_noetig(e, b)


def _einleger(e, b):
    return _seiten_gruppe(e, b) or (None if e.seiten.einleger else "kein_einleger")


def _nur_bogen_1(e, b):
    return None if not b else "nicht_bogen_1"


def _faden(e, b):
    return None if e.bindung.art == "faden" else "ohne_faden"


def _steh_faden(e, b):
    return None if e.stehend.bindung == "faden" else "ohne_faden"


def _mit_umschlag(e, b):
    return "ohne_umschlag" if e.cover.material == "ohne Umschlag" else None


def _graupappe(e, b):
    return None if e.cover.material == "Graupappe" else "nicht_graupappe"


def _leinen(e, b):
    return None if e.cover.material == "Leinen" else "nicht_leinen"


def _klappenbreite(e, b):
    return _klappen_ansicht(e, b) or (None if e.cover.klappen != "aus" else "klappen_aus")


def _klappen_ansicht(e, b):
    """Klappen gibt es nicht in der Ansicht Hardcover aufgeklappt (dort liegt ein Hardcover, kein Umschlag mit Klappe)."""
    return _mit_umschlag(e, b) or ("hardcover_ohne_klappen" if e.cover.ansicht == "hardcover" else None)


def _format_pruefen(wert):
    seitenverhaeltnis(wert)               # wirft ValueError mit verständlicher Meldung
    return "auto" if ist_auto(wert) else str(wert).strip()


# ------------------------------------------------------------------ Teile
@dataclass
class Papier:
    ton: str = _wahl(PAPIERTON_STANDARD, PAPIERTOENE)
    grammatur: int = _ganz(GRAMMATUR_STANDARD, GRAMMATUR_MIN, GRAMMATUR_MAX, 5, "g/m²")
    oberflaeche: str = _wahl(OBERFLAECHE_STANDARD, OBERFLAECHEN, gruppe="erweitert")
    dicke_mm: Optional[float] = _zahl(None, 2.0, 80.0, 0.5, "mm", gruppe="erweitert", auto=True, pro_bogen=True)


@dataclass
class Cover:
    ansicht: str = _wahl("none", ("none", "closed", "flip", "hardcover"), pro_bogen=True, sperre=_nur_bogen_1)
    material: str = _wahl(COVER_MATERIAL_STANDARD, COVER_MATERIALIEN)
    staerke_mm: Optional[float] = _zahl(None, COVER_DICKE_MIN, COVER_DICKE_MAX, 0.1, "mm", gruppe="erweitert",
                                        auto=True, sperre=_mit_umschlag)
    motiv: Optional[str] = _wahl(None, COVER_MOTIVE, gruppe="erweitert", auto=True, sperre=_mit_umschlag)
    ton: str = _wahl(GRAUTON_STANDARD, GRAUTOENE, gruppe="erweitert", sperre=_graupappe)
    farbe: str = _f("#1a2433", "farbe", gruppe="erweitert", sperre=_leinen)
    klappen: str = _wahl("aus", KLAPPEN, sperre=_klappen_ansicht)
    klappen_breite_mm: Optional[float] = _zahl(None, 1.0, 300.0, 1.0, "mm", auto=True,
                                               sperre=_klappenbreite)
    klappen_seite: Optional[int] = _ganz(None, 1, 9999, 1, auto=True, regler=False, sperre=_klappenbreite)   # Buchseite auf der Klappe; Auto = überdeckte Seite

    @property
    def klappen_quelle(self):
        """„umschlag“ (Umschlag wird eingeschlagen, knickbar) oder „lagenblatt“ (breiteres Lagenblatt). Abgeleitet."""
        return klappen_quelle(self.material, cover_dicke_mm(self.material, self.staerke_mm))


@dataclass
class Bindung:
    art: str = _wahl("none", ("none", "faden"), pro_bogen=True)
    stichreihen: int = _ganz(5, 1, 12, 1, gruppe="erweitert", pro_bogen=True, sperre=_faden)
    boegen_pro_lage: int = _ganz(4, 4, 6, 1, gruppe="erweitert", pro_bogen=True, sperre=_faden)
    fadenfarbe: str = _f("#c0392b", "farbe", gruppe="erweitert", pro_bogen=True, sperre=_faden)


@dataclass
class Kamera:
    neigung: float = _zahl(55.0, 20.0, 90.0, 1.0, "°", pro_bogen=True, sperre=_haptisch)
    drehung: float = _zahl(0.0, -180.0, 180.0, 5.0, "°", pro_bogen=True, sperre=_haptisch)
    schaerfentiefe: bool = _f(True, "schalter", gruppe="erweitert", pro_bogen=True, sperre=_haptisch)
    blende: float = _zahl(8.0, 2.8, 16.0, 0.2, "f/", gruppe="erweitert", pro_bogen=True, sperre=_blende)


@dataclass
class Licht:
    seite: str = _wahl("left", ("left", "right"), pro_bogen=True, sperre=_haptisch)
    hoehe: float = _zahl(30.0, 8.0, 70.0, 2.0, "°", pro_bogen=True, sperre=_haptisch)
    richtung: float = _zahl(15.0, -90.0, 90.0, 5.0, "°", pro_bogen=True, sperre=_haptisch)
    aufhellung: float = _zahl(0.25, 0.0, 1.0, 0.05, pro_bogen=True, sperre=_haptisch)


@dataclass
class Seiten:
    woelbung_mm: float = _zahl(4.0, 0.0, 12.0, 0.5, "mm", pro_bogen=True)
    lockerheit: float = _zahl(1.0, 0.0, 2.0, 0.1, gruppe="erweitert", pro_bogen=True)
    falzschatten: float = _zahl(1.0, 0.0, 2.0, 0.1, gruppe="erweitert", pro_bogen=True)
    unregelmaessigkeit: float = _zahl(1.0, 0.0, 2.0, 0.1, gruppe="erweitert", pro_bogen=True)
    ueberstand_mm: float = _zahl(0.0, 0.0, 8.0, 0.5, "mm", gruppe="erweitert", pro_bogen=True)
    kanten: float = _zahl(1.0, 0.0, 2.0, 0.1, gruppe="erweitert", pro_bogen=True, sperre=_kanten)
    seed: int = _ganz(7, 1, 999, 1, gruppe="erweitert", pro_bogen=True)
    umblaettern: str = _wahl("none", ("none", "right", "left"), pro_bogen=True, sperre=_seiten_gruppe)
    aufstellung: float = _zahl(0.5, 0.0, 1.0, 0.05, pro_bogen=True, sperre=_umblaettern_noetig)
    hand: bool = _f(False, "schalter", pro_bogen=True, sperre=_hand)
    einleger: bool = _f(False, "schalter", pro_bogen=True, sperre=_seiten_gruppe)
    einleger_format: str = _wahl("A6", EINLEGER_FORMATE, gruppe="erweitert", pro_bogen=True, sperre=_einleger)
    einleger_farbe: str = _f("#efeee9", "farbe", gruppe="erweitert", pro_bogen=True, sperre=_einleger)
    einleger_bild: Optional[str] = _f(None, "datei", gruppe="erweitert", auto=True, pro_bogen=True,
                                      sperre=_einleger)


@dataclass
class Bild:
    look: str = _wahl("repro", LOOKS)
    hintergrund: str = _wahl("black", HINTERGRUENDE)
    format: str = _f("3:2", "text", werte=FORMAT_WERTE, pruefer=_format_pruefen)
    # Anteil der Bildbreite oder -höhe (was zuerst anstößt), den das Buch füllt; 100 %: es berührt den Rand
    buchgroesse_pct: Optional[int] = _ganz(None, 40, 100, 2, "%", gruppe="erweitert", auto=True)
    belichtung: float = _zahl(0.0, -3.0, 3.0, 0.1, "EV", gruppe="erweitert")
    filmkorn: str = _wahl("auto", FILMKORN, gruppe="erweitert")

    @property
    def buchgroesse(self):
        """Buchbreite im Bild in Prozent: eigener Wert oder Vorgabe des Looks (82 Repro, 65 Haptisch)."""
        return self.buchgroesse_pct or BUCHGROESSE_STANDARD[self.look]


@dataclass
class Export:
    guete: str = _wahl("Hoch", GUETEN)
    pixel: Optional[int] = _ganz(None, PIXEL_MIN, PIXEL_MAX, 500, "px", auto=True)
    dateiformat: str = _wahl("PNG", DATEIFORMATE)     # Vorgabe des Fensters „Exportieren“ (zuletzt gewählt), kein Inspektorfeld
    # JPEG-Qualität der Größe „Druck“ (JPEG und PDF); Standard, Klein und Zielgröße legt das Fenster „Exportieren“ fest
    jpeg_qualitaet: int = _ganz(95, 60, 100, 1, gruppe="erweitert")
    tempo: str = _wahl("normal", TEMPOS)                 # nur Rechenlast, nie das Bild: nicht in als_render_optionen
    # Lüftergrenze (Prozent der Maximaldrehzahl, 100: keine); die Oberfläche stellt nur sie ein (Lüfterregler)
    luefter_grenze: int = _ganz(70, LUEFTER_GRENZE_MIN, LUEFTER_GRENZE_MAX, 1, "%")


# ------------------------------------------------------------------ Lüfterregler der Werkzeugleiste
# Ein Schieber 0…1 = Lüftergrenze 0…100 % über die ganze Breite (100 % = keine Grenze). Blender rechnet in der Oberfläche
# immer mit allen Kernen; Leise | Normal | Schnell stehen nur zur Orientierung im Hintergrund.
REGLER_BEREICHE = (("leise", 0.35), ("normal", 0.4), ("schnell", 0.25))     # Anteil der Schieberbreite je Wort


def regler_grenzen():
    """[(Name, von, bis), ...] der Orientierungsbereiche auf dem Schieber (0…1)."""
    aus, von = [], 0.0
    for name, anteil in REGLER_BEREICHE:
        aus.append((name, von, von + anteil))
        von += anteil
    return aus


def regler_zu_grenze(pos):
    """Schieberposition 0…1 -> Lüftergrenze in ganzen Prozent."""
    return int(round(min(1.0, max(0.0, float(pos))) * LUEFTER_GRENZE_MAX))


def grenze_zu_regler(grenze):
    """Lüftergrenze in Prozent -> Schieberposition 0…1."""
    return min(LUEFTER_GRENZE_MAX, max(LUEFTER_GRENZE_MIN, grenze)) / LUEFTER_GRENZE_MAX


@dataclass
class StehKamera:
    az: float = _zahl(12.0, -180.0, 180.0, 1.0, "°")
    el: float = _zahl(20.0, 5.0, 85.0, 1.0, "°")
    abstand: Optional[float] = _zahl(None, 0.3, 2.5, 0.05, "m", auto=True, gruppe="erweitert")
    brennweite: float = _zahl(70.0, 35.0, 135.0, 5.0, "mm", gruppe="erweitert")


def _licht_felder(w, **ueber):
    return dict(
        an=_f(w["on"], "schalter", **ueber.get("an", {})),
        az=_zahl(w["az"], -180.0, 180.0, 1.0, "°", gruppe="erweitert"),
        el=_zahl(w["el"], 5.0, 85.0, 1.0, "°", gruppe="erweitert"),
        abstand=_zahl(w["dist"], 0.3, 2.5, 0.05, "m", gruppe="erweitert"),
        groesse=_zahl(w["size"], 0.2, 3.0, 0.1, "m", gruppe="erweitert"),
        leistung=_zahl(w["power"], 0.0, 400.0, 0.5, "W"))


def _steh_licht_klasse(name):
    felder = _licht_felder(STEH_LICHTER_STANDARD[name])
    return dataclasses.make_dataclass(
        "Steh" + name, [(k, type(v.default), v) for k, v in felder.items()])


StehHauptlicht = _steh_licht_klasse("Hauptlicht")
StehAufhellung = _steh_licht_klasse("Aufhellung")
StehGegenlicht = _steh_licht_klasse("Gegenlicht")


@dataclass
class Stehend:
    kamera: StehKamera = field(default_factory=StehKamera)
    hauptlicht: StehHauptlicht = field(default_factory=StehHauptlicht)
    aufhellung: StehAufhellung = field(default_factory=StehAufhellung)
    gegenlicht: StehGegenlicht = field(default_factory=StehGegenlicht)
    oeffnung: float = _zahl(50.0, 20.0, 80.0, 1.0, "°")
    faecher: float = _zahl(48.0, 0.0, 80.0, 1.0, "°")
    hintergrund: str = _wahl("white", HINTERGRUENDE)
    bindung: str = _wahl("faden", ("none", "faden"))
    stichreihen: int = _ganz(5, 1, 12, 1, gruppe="erweitert", sperre=_steh_faden)
    fadenfarbe: str = _f("#c0392b", "farbe", gruppe="erweitert", sperre=_steh_faden)
    unregelmaessigkeit: float = _zahl(1.0, 0.0, 2.0, 0.1, gruppe="erweitert")
    seed: int = _ganz(7, 0, 9999, 1, gruppe="erweitert")


_TEILE = ("papier", "cover", "bindung", "kamera", "licht", "seiten", "bild", "export", "stehend")


def _feldregister():
    """pfad -> Meta, in Reihenfolge der Dataclasses (= Inspektor-Reihenfolge)."""
    reg = {}

    def lauf(klasse, vorne):
        for f in fields(klasse):
            pfad = vorne + f.name
            meta = f.metadata.get("meta")
            if meta is not None:
                reg[pfad] = dataclasses.replace(meta, pfad=pfad)
            elif is_dataclass(f.default_factory):
                lauf(f.default_factory, pfad + ".")
    lauf(Einstellungen, "")
    return reg


# ------------------------------------------------------------------ Einstellungen
@dataclass
class Einstellungen:
    papier: Papier = field(default_factory=Papier)
    cover: Cover = field(default_factory=Cover)
    bindung: Bindung = field(default_factory=Bindung)
    kamera: Kamera = field(default_factory=Kamera)
    licht: Licht = field(default_factory=Licht)
    seiten: Seiten = field(default_factory=Seiten)
    bild: Bild = field(default_factory=Bild)
    export: Export = field(default_factory=Export)
    stehend: Stehend = field(default_factory=Stehend)
    abweichungen: dict = field(default_factory=dict)      # Bogenindex -> {Pfad: Wert}

    # --- Zugriff über Pfade
    def _teil(self, pfad):
        *vorne, name = pfad.split(".")
        obj = self
        for k in vorne:
            obj = getattr(obj, k)
        return obj, name

    def get(self, pfad):
        if pfad not in FELDER:
            raise KeyError(f"Unbekanntes Feld „{pfad}“")
        obj, name = self._teil(pfad)
        return getattr(obj, name)

    def setzen(self, pfad, wert):
        """Wert prüfen (Zahlen werden begrenzt, Auswahl und Farbe geprüft) und setzen. ValueError bei Ungültigem."""
        meta = FELDER.get(pfad)
        if meta is None:
            raise KeyError(f"Unbekanntes Feld „{pfad}“")
        if pfad == "papier.oberflaeche" and isinstance(wert, str):
            wert = OBERFLAECHE_ALIASE.get(wert, wert)       # entfallenes „seidenmatt“ aus Projekten und Rezepten
        wert = _pruefen(meta, wert)
        obj, name = self._teil(pfad)
        setattr(obj, name, wert)

    def gesperrt(self, pfad, bogen=0):
        """Ursache-Schlüssel (str, s. ``bindify.texte.SPGRUENDE``), warum das Feld bei diesem Bogen gesperrt ist, sonst None."""
        meta = FELDER[pfad]
        if meta.sperre is None:
            return None
        return meta.sperre(self.fuer_bogen(bogen), bogen or 0)

    # --- Pro-Bogen-Abweichungen
    def fuer_bogen(self, i):
        """Wirksame Einstellungen eines Bogens: global, überlagert von den Abweichungen. Der Einband von außen
        gilt nur bei Bogen 1."""
        k = self.kopie()
        k.abweichungen = {}
        for pfad, wert in self.abweichungen.get(i, {}).items():
            k.setzen(pfad, wert)
        if i:
            k.cover.ansicht = "none"
        return k

    def abweichung_setzen(self, i, pfad, wert):
        meta = FELDER.get(pfad)
        if meta is None:
            raise KeyError(f"Unbekanntes Feld „{pfad}“")
        if not meta.pro_bogen:
            raise ValueError(f"„{pfad}“ gilt für das ganze Buch und kann nicht je Bogen abweichen.")
        if isinstance(i, bool) or not isinstance(i, int) or i < 0:
            raise ValueError(f"Bogen {i!r} ungültig (ganze Zahl ab 0).")
        if pfad == "cover.ansicht" and i:
            raise ValueError("Der Einband von außen gilt nur bei Bogen 1.")
        self.abweichungen.setdefault(int(i), {})[pfad] = _pruefen(meta, wert)

    def abweichung_entfernen(self, i, pfad=None):
        """Eine (pfad) oder alle Abweichungen des Bogens entfernen."""
        if pfad is None:
            self.abweichungen.pop(i, None)
            return
        ab = self.abweichungen.get(i, {})
        ab.pop(pfad, None)
        if not ab:
            self.abweichungen.pop(i, None)

    def abweichungen_von(self, i):
        return dict(self.abweichungen.get(i, {}))

    def auf_alle_anwenden(self, i):
        """Die Einstellungen des Bogens werden Standard für alle Bögen; alle Abweichungen entfallen."""
        wirksam = self.fuer_bogen(i)
        for pfad, meta in FELDER.items():
            if meta.pro_bogen and not (i and pfad == "cover.ansicht"):
                self.setzen(pfad, wirksam.get(pfad))
        self.abweichungen = {}

    # --- Render-Optionen
    def als_render_optionen(self, bogen=0, guete=None, seiten=None):
        """Optionen für bindify.renderer.render für einen Bogen (bogen=None: nur die globalen Werte). guete: "Vorschau", "Hoch" oder "Maximal" (Standard:
        Export-Güte). seiten: Seitenzahl des PDFs; mit ihr wird die automatische Dicke wie in der GUI bestimmt."""
        e = self.fuer_bogen(bogen)
        guete = guete or e.export.guete
        hap = e.bild.look == "haptisch"
        px = None if guete == "Vorschau" else min(PIXEL_MAX, max(PIXEL_MIN, int(e.export.pixel or GUETE_PIXEL[guete])))
        keine_klappen = e.cover.material == "ohne Umschlag" or e.cover.ansicht == "hardcover"   # nicht darstellbar (Sperre)
        dicke = e.papier.dicke_mm
        if dicke is None and seiten:
            dicke = round(buchdicke_mm(seiten, e.papier.grammatur), 1)
        o = dict(
            background=e.bild.hintergrund, thickness_mm=dicke,
            imperfection=e.seiten.unregelmaessigkeit, bow_mm=e.seiten.woelbung_mm,
            gutter=e.seiten.falzschatten, loose=e.seiten.lockerheit,
            overhang_mm=e.seiten.ueberstand_mm, margin=100.0 / e.bild.buchgroesse,
            seed=e.seiten.seed, quality=guete, look=e.bild.look,
            pixels=px, jpeg_quality=e.export.jpeg_qualitaet, format=e.bild.format,
            cam_tilt=e.kamera.neigung, cam_turn=e.kamera.drehung,
            fstop=e.kamera.blende if e.kamera.schaerfentiefe else None,
            light_side=e.licht.seite, light_height=e.licht.hoehe, light_az=e.licht.richtung, fill=e.licht.aufhellung,
            edge_lift=e.seiten.kanten if hap else 0.0, turn_side=e.seiten.umblaettern,
            turn_amount=e.seiten.aufstellung, hand=bool(e.seiten.hand), insert=bool(e.seiten.einleger),
            insert_size=e.seiten.einleger_format, insert_color=e.seiten.einleger_farbe,
            insert_image=e.seiten.einleger_bild,
            cover=e.cover.ansicht, binding=e.bindung.art, thread_rows=e.bindung.stichreihen,
            thread_color=e.bindung.fadenfarbe, bogen_pro_lage=e.bindung.boegen_pro_lage,
            papierton=e.papier.ton, grammatur=e.papier.grammatur, oberflaeche=e.papier.oberflaeche,
            cover_material=e.cover.material, cover_staerke=cover_dicke_mm(e.cover.material, e.cover.staerke_mm),
            cover_farbe=e.cover.farbe, cover_ton=e.cover.ton,
            cover_motiv=e.cover.motiv or COVER_MATERIALIEN[e.cover.material]["motiv"],
            klappen="aus" if keine_klappen else e.cover.klappen,
            klappen_breite_mm=None if keine_klappen else e.cover.klappen_breite_mm,
            klappen_seite=None if keine_klappen else e.cover.klappen_seite)
        if e.bild.belichtung:                    # die tk-GUI übergibt keine Belichtung: nur bei Abweichung vom Standard
            o["exposure"] = e.bild.belichtung
        if e.bild.filmkorn != "auto":            # Standard („auto“) gilt ohnehin in DEFAULTS
            o["filmkorn"] = e.bild.filmkorn
        return o

    def als_stehend_optionen(self, guete=None, vorschau=False, seiten=None):
        """Optionen des Stehend-Modus: die Buchteile von Bogen 1 plus die eigenen Stehend-Felder
        (wie App.stand_options). vorschau: kleine Schnellvorschau (Güte "Vorschau", 800 px)."""
        o = self.als_render_optionen(None, "Vorschau" if vorschau else guete, seiten)   # global, nicht Bogen 1
        s = self.stehend
        kamera = dict(az=s.kamera.az, el=s.kamera.el, dist=s.kamera.abstand, lens=s.kamera.brennweite)
        lichter = []
        for name, pfad in STEH_LICHT_PFAD.items():
            teil = getattr(s, pfad)
            lichter.append(dict(name=name, **{k: getattr(teil, v) for k, v in _STEH_LICHT_FELD.items()}))
        o.update(cover="stand", look="haptisch", background=s.hintergrund, binding=s.bindung,
                 thread_rows=s.stichreihen, thread_color=s.fadenfarbe, imperfection=s.unregelmaessigkeit,
                 seed=s.seed, margin=MARGIN["haptisch"], edge_lift=1.0, stand_cam=kamera, stand_lights=lichter,
                 stand_open=s.oeffnung, stand_fan=s.faecher)
        if vorschau:
            o["pixels"] = STEH_PIXEL_VORSCHAU
        return o

    # --- Speichern
    def kopie(self):
        return copy.deepcopy(self)

    def als_dict(self):
        """JSON-fähig: alle Werte flach nach Pfad, dazu die Abweichungen (Bogenindex als Text)."""
        return {"version": 1, "werte": {p: self.get(p) for p in FELDPFADE},
                "abweichungen": {str(i): dict(a) for i, a in sorted(self.abweichungen.items())}}

    def aus_dict(self, d):
        """Alles aus ``als_dict`` übernehmen (in place, vorher zurück auf die Standardwerte). Unbekannte Pfade und
        ungültige Werte werden übersprungen, damit ältere und neuere Dateien nicht an einem Feld scheitern; auch
        falsch aufgebaute Teile (kein Dict) ergeben nur Standardwerte, nie eine Ausnahme."""
        neu = Einstellungen()
        if not isinstance(d, dict):
            d = {}
        werte = d.get("werte")
        for pfad, wert in (werte.items() if isinstance(werte, dict) else ()):
            if isinstance(pfad, str):
                _versuche(lambda: neu.setzen(pfad, wert))
        abw = d.get("abweichungen")
        for i, ab in (abw.items() if isinstance(abw, dict) else ()):
            try:
                idx = int(i)
            except (TypeError, ValueError):
                continue
            for pfad, wert in (ab.items() if isinstance(ab, dict) else ()):
                if isinstance(pfad, str):
                    _versuche(lambda: neu.abweichung_setzen(idx, pfad, wert))
        self.uebernehmen(neu)

    def uebernehmen(self, andere):
        """Alle Werte einer anderen Einstellungen übernehmen (in place: Verweise auf die Teile bleiben gültig)."""
        for name in _TEILE:
            _kopiere_teil(getattr(self, name), getattr(andere, name))
        self.abweichungen = copy.deepcopy(andere.abweichungen)

    @classmethod
    def aus_altem_zustand(cls, d, pro_bogen=None, seiten=None):
        """Alten Zustand übernehmen: ``snapshot()`` der bisherigen GUI (mit „stand“ und den globalen App-Variablen
        papierton, cover_mat, quality … falls vorhanden), den Stehend-Zustand allein (``stand_default()``-Form) und
        die Liste aus ``zuletzt.json`` (enthält nur PDF-Pfade, also keine Einstellungen). pro_bogen: der alte
        Pro-Bogen-Zustand {Bogenindex: snapshot}; Unterschiede zu ``d`` werden zu Abweichungen. seiten: Seitenzahl des PDFs; mit ihr bleibt eine Dicke, die der
        Auto-Dicke entspricht, „Auto“ (der alte Snapshot speichert sie als Zahl)."""
        e = cls()
        if not isinstance(d, dict):
            return e
        _alt_anwenden(e, d, seiten)
        for i, snap in (pro_bogen or {}).items():
            if not isinstance(snap, dict):
                continue
            e_i = cls()
            _alt_anwenden(e_i, snap, seiten)
            try:
                idx = int(i)
            except (TypeError, ValueError):
                continue
            for pfad, meta in FELDER.items():
                if meta.pro_bogen and e_i.get(pfad) != e.get(pfad) and not (idx and pfad == "cover.ansicht"):
                    _versuche(lambda: e.abweichung_setzen(idx, pfad, e_i.get(pfad)))
        return e


def _versuche(fn):
    try:
        fn()
    except (ValueError, KeyError, TypeError):
        pass


def _kopiere_teil(ziel, quelle):
    for f in fields(ziel):
        wert = getattr(quelle, f.name)
        if is_dataclass(wert):
            _kopiere_teil(getattr(ziel, f.name), wert)
        else:
            setattr(ziel, f.name, wert)


def _pruefen(meta, wert):
    if wert is None:
        if meta.auto:
            return None
        raise ValueError(f"„{meta.pfad}“ braucht einen Wert")
    if meta.art in ("zahl", "ganzzahl"):
        if isinstance(wert, bool) or not isinstance(wert, (int, float, str)):
            raise ValueError(f"„{meta.pfad}“: Zahl erwartet, bekam {wert!r}")
        try:
            z = float(wert)
        except ValueError:
            raise ValueError(f"„{meta.pfad}“: Zahl erwartet, bekam {wert!r}") from None
        if math.isnan(z) or math.isinf(z):
            raise ValueError(f"„{meta.pfad}“: ungültige Zahl")
        z = min(meta.max, max(meta.min, z))
        return int(round(z)) if meta.art == "ganzzahl" else z
    if meta.art == "auswahl":
        if wert not in meta.werte:
            raise ValueError(f"„{wert}“ ist für „{meta.pfad}“ nicht erlaubt (erlaubt: {', '.join(map(str, meta.werte))})")
        return wert
    if meta.art == "schalter":
        if not isinstance(wert, bool):
            raise ValueError(f"„{meta.pfad}“: ja/nein erwartet, bekam {wert!r}")
        return wert
    if meta.art == "farbe":
        if not isinstance(wert, str) or not _FARBE.match(wert):
            raise ValueError(f"„{meta.pfad}“: Farbe als #rrggbb erwartet, bekam {wert!r}")
        return wert.lower()
    if meta.art == "text":
        return meta.pruefer(wert) if meta.pruefer else str(wert)
    if meta.art == "datei":
        if not isinstance(wert, str) or not wert:
            raise ValueError(f"„{meta.pfad}“: Dateipfad erwartet")
        return wert
    raise ValueError(f"Unbekannte Art „{meta.art}“")


# ------------------------------------------------------------------ alte Zustände
# Name in snapshot() der bisherigen GUI -> Feldpfad (Reihenfolge: look vor size_pct, cover_mat vor cover_staerke)
_ALT = {
    "look": "bild.look", "bg": "bild.hintergrund", "tilt": "kamera.neigung", "turn": "kamera.drehung",
    "dof_on": "kamera.schaerfentiefe", "fstop": "kamera.blende", "light_side": "licht.seite",
    "light_h": "licht.hoehe", "light_az": "licht.richtung", "fillv": "licht.aufhellung",
    "thickness": "papier.dicke_mm", "bow": "seiten.woelbung_mm", "loose": "seiten.lockerheit",
    "gutter": "seiten.falzschatten", "imperfection": "seiten.unregelmaessigkeit", "overhang": "seiten.ueberstand_mm",
    "seed": "seiten.seed", "edge_lift": "seiten.kanten", "turn_side": "seiten.umblaettern",
    "turn_amount": "seiten.aufstellung", "hand_on": "seiten.hand", "insert_on": "seiten.einleger",
    "insert_size": "seiten.einleger_format", "insert_color": "seiten.einleger_farbe",
    "insert_image": "seiten.einleger_bild", "cover": "cover.ansicht", "binding": "bindung.art",
    "thread_rows": "bindung.stichreihen", "thread_color": "bindung.fadenfarbe",
    "bogen_pro_lage": "bindung.boegen_pro_lage", "format": "bild.format", "size_pct": "bild.buchgroesse_pct",
    # globale App-Variablen (nicht im snapshot, aber im alten Zustand möglich)
    "papierton": "papier.ton", "grammatur": "papier.grammatur", "oberflaeche": "papier.oberflaeche",
    "cover_mat": "cover.material", "cover_staerke": "cover.staerke_mm", "cover_motiv": "cover.motiv",
    "cover_ton": "cover.ton", "cover_farbe": "cover.farbe", "klappen": "cover.klappen",
    "klappen_breite": "cover.klappen_breite_mm", "quality": "export.guete", "pixels": "export.pixel",
    "file_format": "export.dateiformat", "jpeg_q": "export.jpeg_qualitaet",
}
_ALT_COVER = {"open": "flip", "spine": "flip", "stand": "none"}


def _alt_anwenden(e, d, seiten=None):
    """Werte eines alten Zustands in e eintragen; Unbrauchbares wird übersprungen."""
    if "lights" in d and "cam" in d:                       # Stehend-Zustand allein
        _stehend_alt(e, d)
    for name, pfad in _ALT.items():
        if name not in d:
            continue
        wert = d[name]
        if name == "cover":
            wert = _ALT_COVER.get(wert, wert)
        elif name == "papierton":
            wert = PAPIER_ALIASE.get(wert, wert)
        elif name == "klappen_breite":
            t = "" if wert is None else str(wert).strip().replace(",", ".")
            try:
                wert = float(t) if t else None
            except ValueError:
                continue
        _versuche(lambda: e.setzen(pfad, wert))
    # Werte, die dem Standard folgen sollen, solange der Nutzer nichts eigenes einstellte
    if e.bild.buchgroesse_pct == BUCHGROESSE_STANDARD[e.bild.look]:
        e.bild.buchgroesse_pct = None
    if e.cover.material == "ohne Umschlag" or e.cover.staerke_mm == COVER_MATERIALIEN[e.cover.material]["dicke"]:
        e.cover.staerke_mm = None
    if e.cover.motiv == COVER_MATERIALIEN[e.cover.material]["motiv"]:
        e.cover.motiv = None
    if e.export.pixel == GUETE_PIXEL[e.export.guete]:
        e.export.pixel = None
    if seiten and e.papier.dicke_mm == round(buchdicke_mm(seiten, e.papier.grammatur), 1):
        e.papier.dicke_mm = None
    if isinstance(d.get("stand"), dict):
        _stehend_alt(e, d["stand"])


def _stehend_alt(e, s):
    st = e.stehend
    if not isinstance(s, dict):
        return st
    cam = s.get("cam") if isinstance(s.get("cam"), dict) else {}
    for k, pfad in (("az", "stehend.kamera.az"), ("el", "stehend.kamera.el"), ("dist", "stehend.kamera.abstand"),
                    ("lens", "stehend.kamera.brennweite")):
        if k in cam:
            _versuche(lambda: e.setzen(pfad, cam[k]))
    lichter = s.get("lights") if isinstance(s.get("lights"), list) else []
    for licht in lichter:
        if not isinstance(licht, dict):
            continue
        teil = STEH_LICHT_PFAD.get(licht.get("name"))
        if teil:
            for k, feld in _STEH_LICHT_FELD.items():
                if k in licht:
                    _versuche(lambda: e.setzen(f"stehend.{teil}.{feld}", licht[k]))
    for k, pfad in (("open", "stehend.oeffnung"), ("fan", "stehend.faecher"), ("background", "stehend.hintergrund"),
                    ("binding", "stehend.bindung"), ("thread_rows", "stehend.stichreihen"),
                    ("thread_color", "stehend.fadenfarbe"), ("imperfection", "stehend.unregelmaessigkeit"),
                    ("seed", "stehend.seed")):
        if k in s:
            _versuche(lambda: e.setzen(pfad, s[k]))
    return st


FELDER = _feldregister()
FELDPFADE = tuple(FELDER)
