"""Begriffe, Tooltips, Endbeschriftungen und Sperrgründe für alle Einstellungsfelder.

Neutral: keine GUI-Importe. ``TEXTE`` hat genau die Schlüssel aus ``bindify.einstellungen.FELDPFADE``
(Feldpfad ``gruppe.feld``). ``TEXTE_ANORDNUNG`` hat die Einträge der Anordnungs-Ansicht; das sind keine
Modellfelder, deshalb eine eigene Tabelle.
"""
import math
from dataclasses import dataclass
from datetime import datetime, timedelta

HAUPT = "haupt"
ERWEITERT = "erweitert"

ART_ZAHL = "zahl"          # Schieber + Zahlenfeld, mit Einheit
ART_AUSWAHL = "auswahl"    # Auswahlliste oder Optionsschalter
ART_SCHALTER = "schalter"  # Ja/Nein
ART_KNOPF = "knopf"        # Farbwahl, Bildwahl
ART_FREITEXT = "freitext"  # Auswahl plus freie Eingabe (Bildformat)

# Sperrgründe: Ursache-Schlüssel, den das Modell liefert (``Einstellungen.gesperrt``) -> Satz für die Oberfläche.
# Liegen mehrere Ursachen vor, liefert das Modell die vorrangige zuerst.
SPGRUENDE = {
    "look_nicht_haptisch": "Nur mit Bildstil Haptisch verfügbar.",
    "einband_von_aussen": "Einband zeigt nur den Umschlag oder die umgedrehte Mitte.",
    "ohne_umschlag": "Ohne Umschlag gibt es dieses Feld nicht.",
    "klappen_aus": "Klappen sind aus, es gibt keine Klappe.",
    "hardcover_ohne_klappen": "Ansicht Hardcover aufgeklappt zeigt keine Klappen.",
    "kein_einleger": "Der Einleger ist aus, es gibt keinen Einleger.",
    "kein_umblaettern": "Umblättern ist aus, es gibt kein umgeblättertes Blatt.",
    "nicht_bogen_1": "Einband gibt es nur bei Bogen 1.",
    "schaerfentiefe_aus": "Schärfentiefe ist aus, der Hintergrund bleibt scharf.",
    "ohne_faden": "Nur bei Fadenbindung gibt es Fäden am Rücken.",
    "nicht_graupappe": "Nur bei Material Graupappe.",
    "nicht_leinen": "Nur bei Material Leinen.",
}

# Hinweis im Inspektor: festes Bildformat macht das Buch kleiner als „Buchgröße im Bild“ (mehr als 8 Prozentpunkte).
FORMAT_HINWEIS_SCHWELLE = 0.08
FORMAT_HINWEIS = ("Bei diesem Format stößt das Buch oben und unten an: Es füllt {soll} % der Bildhöhe, aber nur etwa "
                  "{ist} % der Breite. Mit Bildformat „Auto“ ist der Rand rundum gleich.")

# Beschriftungen je Auswahlwert; inhaltsgleich zur früheren Tabelle in bindify_qt/widgets.py.
# WERTNAMEN_FELD ergänzt für jedes Auswahlfeld die Werte, die die Tabelle allgemein nicht kennt.
WERTNAMEN = {"repro": "Repro", "haptisch": "Haptisch", "black": "Schwarz", "white": "Weiß",
             "white_seamless": "Weiß nahtlos", "transparent": "Transparent"}
WERTNAMEN_FELD = {
    "cover.ansicht": {"none": "Cover rechts im Aufschlag", "closed": "Nur Cover", "flip": "Mitte, umgedreht",
                      "hardcover": "Hardcover aufgeklappt"},
    "bindung.art": {"none": "Ohne (nur Rücken)", "faden": "Fadenbindung"},
    "stehend.bindung": {"none": "Ohne (nur Rücken)", "faden": "Fadenbindung"},
    "seiten.umblaettern": {"none": "aus", "right": "rechts", "left": "links"},
    "licht.seite": {"left": "links", "right": "rechts"},
    "papier.ton": {"hochweiß": "Hochweiß", "weiß": "Weiß", "naturweiß": "Naturweiß", "creme": "Creme"},
    "papier.oberflaeche": {"matt": "Matt", "glänzend": "Glänzend"},
    "cover.material": {"ohne Umschlag": "Ohne Umschlag", "dickes Papier": "Dickes Papier", "Graupappe": "Graupappe",
                       "weißer Karton": "Weißer Karton", "Kraftkarton": "Kraftkarton",
                       "schwarzer Karton": "Schwarzer Karton", "Leinen": "Leinen"},
    "cover.motiv": {"gelasert": "Gelasert", "gedruckt": "Gedruckt", "geprägt": "Geprägt"},
    "cover.ton": {"hell": "Hell", "mittel": "Mittel", "dunkel": "Dunkel"},
    "cover.klappen": {"aus": "Aus", "vorne": "Vorne", "hinten": "Hinten", "beide": "Beide"},
    "seiten.einleger_format": {"A6": "A6", "A5": "A5", "Karte": "Karte"},
    "bild.format": {"auto": "Auto"},
    "bild.filmkorn": {"auto": "Auto", "aus": "Aus", "dezent": "Dezent", "stark": "Stark"},
    "export.guete": {"Hoch": "Hoch", "Maximal": "Maximal"},
    "export.dateiformat": {"PNG": "PNG", "JPEG": "JPEG", "TIFF": "TIFF", "WebP": "WebP", "AVIF": "AVIF", "PDF": "PDF"},
    "export.tempo": {"leise": "Leise", "normal": "Normal", "schnell": "Schnell"},
}


def sperrgrund_text(einst, feldpfad, bogen=0):
    """Satz, warum das Feld bei diesem Bogen gesperrt ist; None, wenn es frei ist.

    ``einst`` ist ein ``Einstellungen``-Objekt; das Modell liefert den Ursache-Schlüssel.
    """
    schluessel = einst.gesperrt(feldpfad, bogen)
    return SPGRUENDE[schluessel] if schluessel else None


@dataclass(frozen=True)
class Feldtext:
    schluessel: str                          # Feldpfad, z. B. "licht.hoehe"
    beschriftung: str                        # kurz, ohne Klammer-Erklärung
    einheit: str                             # wie im Modell (Meta.einheit), "" wenn keine
    tooltip: str                             # ein Satz, ≤ 120 Zeichen, was sich im Bild sichtbar ändert
    art: str                                 # ART_*
    gruppe: str                              # HAUPT oder ERWEITERT, wie im Modell
    endbeschriftung: tuple[str, str] | None = None   # (links/unten, rechts/oben), nur bei ART_ZAHL


def _t(schluessel, beschriftung, einheit, tooltip, art, gruppe, endbeschriftung=None):
    return Feldtext(schluessel, beschriftung, einheit, tooltip, art, gruppe, endbeschriftung)


# --- Papier, Cover, Bindung
_PAPIER_COVER_BINDUNG = [
    _t("papier.ton", "Papierton", "", "Farbton der Seiten von Hochweiß bis Creme; wärmer wirkt das Papier gelblicher.",
       ART_AUSWAHL, HAUPT),
    _t("papier.grammatur", "Papiergewicht", "g/m²",
       "Schwereres Papier wirkt fester und dicker, dünneres lässt das Licht durchscheinen.",
       ART_ZAHL, HAUPT, ("dünn", "schwer")),
    _t("papier.oberflaeche", "Oberfläche", "", "Glänzend spiegelt das Licht stark, matt wirkt samtig und weich.",
       ART_AUSWAHL, ERWEITERT),
    _t("papier.dicke_mm", "Buchdicke", "mm",
       "Dicke des Buchblocks; Auto: Seiten ÷ 2 × Blattdicke, mindestens 3 mm, sonst zählt der Wert.",
       ART_ZAHL, ERWEITERT, ("dünn", "dick")),
    _t("cover.ansicht", "Einband", "",
       "Bogen 1 zeigt den Umschlag im Aufschlag, die Mitte umgedreht oder das Hardcover aufgeklappt.",
       ART_AUSWAHL, HAUPT),
    _t("cover.material", "Material", "", "Wählt den Umschlag, etwa Graupappe, Leinen oder ohne Umschlag; ändert Dicke und Farbe.",
       ART_AUSWAHL, HAUPT),
    _t("cover.staerke_mm", "Stärke", "mm", "Dicke des Umschlags: dicker wirkt das Buch fester und steht mehr auf.",
       ART_ZAHL, ERWEITERT, ("dünn", "dick")),
    _t("cover.motiv", "Aufdruck", "", "Wie das Motiv auf den Umschlag kommt: gedruckt, gelasert oder geprägt.",
       ART_AUSWAHL, ERWEITERT),
    _t("cover.ton", "Pappenton", "", "Heller oder dunkler Ton der Graupappe; dunkler wirkt der Umschlag schwerer.",
       ART_AUSWAHL, ERWEITERT),
    _t("cover.farbe", "Leinenfarbe", "", "Farbe des Leinens auf dem Umschlag.",
       ART_KNOPF, ERWEITERT),
    _t("cover.klappen", "Klappen", "", "Umschlagklappen vorne und/oder hinten, die über die Seiten greifen.",
       ART_AUSWAHL, HAUPT),
    _t("cover.klappen_breite_mm", "Klappenbreite", "mm",
       "Breite der Klappe; Auto: ein Drittel der Seitenbreite, höchstens Seitenbreite minus 10 mm.",
       ART_ZAHL, HAUPT, ("schmal", "breit")),
    _t("cover.klappen_seite", "Klappenseite", "",
       "Welche Buchseite auf der Klappe gedruckt erscheint (Nummer wie „S. n“); Auto zeigt die Seite, die die Klappe überdeckt.",
       ART_ZAHL, HAUPT),
    _t("bindung.art", "Art der Bindung", "",
       "Ohne Faden zeigt nur den Rücken; Fadenbindung zeigt sichtbare Heftfäden am Falz.",
       ART_AUSWAHL, HAUPT),
    _t("bindung.stichreihen", "Stichreihen", "",
       "Anzahl der Fadenreihen am Rücken; mehr Reihen wirken dichter genäht.",
       ART_ZAHL, ERWEITERT, ("wenige", "viele")),
    _t("bindung.boegen_pro_lage", "Bögen pro Lage", "",
       "Wie viele Bögen eine Lage bilden; ändert das Muster der Fadenbindung am Rücken.",
       ART_ZAHL, ERWEITERT),
    _t("bindung.fadenfarbe", "Fadenfarbe", "", "Farbe des Fadens am Rücken.",
       ART_KNOPF, ERWEITERT),
]

# --- Kamera, Licht (Look Haptisch)
_KAMERA_LICHT = [
    _t("kamera.neigung", "Neigung", "°", "Kippt die Kamera: flach zeigt die Buchkante schräg, 90 blickt senkrecht drauf.",
       ART_ZAHL, HAUPT, ("flach", "senkrecht")),
    _t("kamera.drehung", "Drehung", "°", "Dreht die Kamera um das Buch: die Rückenkante wandert nach links oder rechts.",
       ART_ZAHL, HAUPT, ("links", "rechts")),
    _t("kamera.schaerfentiefe", "Schärfentiefe", "", "Hintergrund wird unscharf, das Buch bleibt scharf.",
       ART_SCHALTER, ERWEITERT),
    _t("kamera.blende", "Blende", "f/", "Kleine Zahl macht den Hintergrund unschärfer, große Zahl hält alles scharf.",
       ART_ZAHL, ERWEITERT, ("viel Unschärfe", "alles scharf")),
    _t("licht.seite", "Lichtseite", "", "Seite, von der das Hauptlicht kommt; die Schatten fallen auf die andere Seite.",
       ART_AUSWAHL, HAUPT),
    _t("licht.hoehe", "Lichthöhe", "°", "Flaches Licht betont Papierstruktur und lange Schatten, steiles hellt gleichmäßig auf.",
       ART_ZAHL, HAUPT, ("Streiflicht", "steil")),
    _t("licht.richtung", "Lichtrichtung", "°", "Verschiebt die Schatten: 0 seitlich, plus von hinten, minus von vorn.",
       ART_ZAHL, HAUPT, ("von vorn", "von hinten")),
    _t("licht.aufhellung", "Aufhellung", "", "Hellt die Schatten auf; mehr Aufhellung wirkt flacher und heller.",
       ART_ZAHL, HAUPT, ("keine", "stark")),
]

# --- Seiten, Umblättern, Einleger
_SEITEN = [
    _t("seiten.woelbung_mm", "Wölbung", "mm",
       "Wie stark die Seiten zum Rücken hin gebogen sind; mehr Wölbung zeigt tiefere Falze.",
       ART_ZAHL, HAUPT, ("flach", "stark")),
    _t("seiten.lockerheit", "Bindung locker/straff", "",
       "Wie locker die obersten Blätter aufliegen: locker wirkt der Stapel ungleichmäßiger und weicher.",
       ART_ZAHL, ERWEITERT, ("straff", "locker")),
    _t("seiten.falzschatten", "Falzschatten", "", "Dunkelt den Bereich am Buchrücken ab; mehr Wert, dunklerer Falz.",
       ART_ZAHL, ERWEITERT, ("kein", "tief")),
    _t("seiten.unregelmaessigkeit", "Unregelmäßigkeit", "",
       "Macht Seiten und Kanten leicht ungleich, wie bei gebrauchten Büchern.",
       ART_ZAHL, ERWEITERT, ("glatt", "ungleich")),
    _t("seiten.ueberstand_mm", "Überstand des Deckels", "mm",
       "Wie weit der Deckel über die Seiten steht; mehr Überstand zeigt einen sichtbaren Rand.",
       ART_ZAHL, ERWEITERT, ("bündig", "vorstehend")),
    _t("seiten.kanten", "Kanten heben ab", "",
       "Die Seitenkanten stehen vom Stapel ab, als wäre das Buch aufgeschlagen.",
       ART_ZAHL, ERWEITERT, ("anliegend", "abstehend")),
    _t("seiten.seed", "Zufallsvariante", "",
       "Andere Nummer, andere Verteilung der Unregelmäßigkeiten; dieselbe Nummer rendert immer gleich.",
       ART_ZAHL, ERWEITERT),
    _t("seiten.umblaettern", "Umblättern", "", "Zeigt ein Blatt in der Mitte umgeblättert, rechts oder links.",
       ART_AUSWAHL, HAUPT),
    _t("seiten.aufstellung", "Blatt aufgestellt", "",
       "Wie weit das umgeblätterte Blatt vom Stapel absteht; mehr Wert, steiler Blattwinkel.",
       ART_ZAHL, HAUPT, ("flach", "hochgestellt")),
    _t("seiten.hand", "Hand hält das Blatt", "",
       "Eine Hand hält das umgeblätterte Blatt im Bild.",
       ART_SCHALTER, HAUPT),
    _t("seiten.einleger", "Einlegeblatt", "", "Legt ein zusätzliches Blatt zwischen die Seiten, etwa eine Karte.",
       ART_SCHALTER, HAUPT),
    _t("seiten.einleger_format", "Einlegeformat", "", "Größe des Einlegeblatts: A6, A5 oder Karte.",
       ART_AUSWAHL, ERWEITERT),
    _t("seiten.einleger_farbe", "Einlegefarbe", "", "Farbe des Einlegeblatts; ein eigenes Bild ersetzt die Farbe.",
       ART_KNOPF, ERWEITERT),
    _t("seiten.einleger_bild", "Einlegebild", "", "Ein eigenes Bild auf dem Einlegeblatt, statt einer Farbe.",
       ART_KNOPF, ERWEITERT),
]

# --- Bild, Export
_BILD_EXPORT = [
    _t("bild.look", "Bildstil", "", "Repro zeigt die Seiten flach von oben, Haptisch zeigt das Buch schräg mit Schatten.",
       ART_AUSWAHL, HAUPT),
    _t("bild.hintergrund", "Hintergrund", "", "Farbe hinter dem Buch: Schwarz, Weiß, Weiß nahtlos oder Transparent.",
       ART_AUSWAHL, HAUPT),
    _t("bild.format", "Bildformat", "",
       "Auto: Seitenverhältnis des Buchs, Rand rundum gleich (Haptisch, Stehend: 3:2); sonst frei, etwa 297x210.",
       ART_FREITEXT, HAUPT),
    _t("bild.buchgroesse_pct", "Buchgröße im Bild", "%",
       "Anteil an Bildbreite oder -höhe, je nachdem, wo das Buch zuerst anstößt; 100 %: es berührt den Rand.",
       ART_ZAHL, ERWEITERT, ("klein", "groß")),
    _t("bild.belichtung", "Belichtung", "EV",
       "Hellt das ganze Bild auf oder dunkelt es ab, ohne die Schatten zu verändern.",
       ART_ZAHL, ERWEITERT, ("dunkler", "heller")),
    _t("bild.filmkorn", "Filmkorn", "",
       "Feines Korn auf dem Bild: Auto lässt Repro glatt und gibt Haptisch eine dezente Struktur.",
       ART_AUSWAHL, ERWEITERT),
    _t("export.guete", "Render-Güte", "", "Maximal rechnet länger und rauscht weniger; Hoch reicht für Vorschau und Prüfung.",
       ART_AUSWAHL, HAUPT),
    _t("export.pixel", "Lange Kante", "px",
       "Pixelzahl der längeren Bildseite; die kürzere ergibt sich aus dem Bildformat.",
       ART_ZAHL, HAUPT, ("klein", "groß")),
    _t("export.dateiformat", "Dateiformat", "",
       "Ändert nur die Datei, nicht das Bild: JPEG, WebP und AVIF sind kleiner; PNG, TIFF, WebP und AVIF haben Transparenz.",
       ART_AUSWAHL, HAUPT),
    _t("export.jpeg_qualitaet", "JPEG-Qualität", "",
       "Qualität im Modus „Druck / Archiv“ (JPEG und PDF); digitale Präsentation und Zielgröße wählst du beim Exportieren.",
       ART_ZAHL, ERWEITERT, ("klein", "beste")),
    _t("export.tempo", "Render-Tempo", "",
       "Nur die Rechenlast, nicht das Bild; auch beim Rendern umschaltbar, die Kernzahl gilt ab dem nächsten Bogen.",
       ART_AUSWAHL, HAUPT),
    _t("export.luefter_grenze", "Lüfter höchstens", "%",
       "Anteil der Höchstdrehzahl, über dem Blender öfter pausiert; weniger ist leiser, rechnet aber länger.",
       ART_ZAHL, HAUPT, ("leiser", "schneller")),
]

# --- Stehend: Kamera, Lichter (je Licht eigene Feldgruppe-Beschriftungen), Buch
_STEHEND_KAMERA_BUCH = [
    _t("stehend.kamera.az", "Kamera seitlich", "°",
       "Dreht die Kamera um das stehende Buch; 0 blickt auf die Rückenseite.",
       ART_ZAHL, HAUPT, ("links", "rechts")),
    _t("stehend.kamera.el", "Kamera hoch", "°",
       "Blickwinkel von oben: flach sieht man die Seiten schräg, 85 fast senkrecht von oben.",
       ART_ZAHL, HAUPT, ("flach", "von oben")),
    _t("stehend.kamera.abstand", "Kamera Abstand", "m",
       "Abstand der Kamera zum Buch; Auto passt ihn so an, dass das ganze Buch ins Bild passt.",
       ART_ZAHL, ERWEITERT, ("nah", "fern")),
    _t("stehend.kamera.brennweite", "Brennweite", "mm",
       "Kurze Brennweite wirkt weitwinklig und verzerrt das Buch; lange flacht die Perspektive ab.",
       ART_ZAHL, ERWEITERT, ("weitwinklig", "tele")),
    _t("stehend.oeffnung", "Öffnungswinkel", "°",
       "Wie weit das Buch aufgeschlagen ist: mehr Grad öffnet die Seiten stärker.",
       ART_ZAHL, HAUPT, ("zu", "weit offen")),
    _t("stehend.faecher", "Auffächerung", "°",
       "Wie weit die Blätter fächerförmig auseinanderlaufen; 0 stapelt sie gerade.",
       ART_ZAHL, HAUPT, ("keine", "stark")),
    _t("stehend.hintergrund", "Hintergrund", "",
       "Farbe hinter dem stehenden Buch: Schwarz, Weiß, Weiß nahtlos oder Transparent.",
       ART_AUSWAHL, HAUPT),
    _t("stehend.bindung", "Art der Bindung", "",
       "Ohne Faden zeigt nur den Rücken; Fadenbindung zeigt sichtbare Heftfäden am Falz.",
       ART_AUSWAHL, HAUPT),
    _t("stehend.stichreihen", "Stichreihen", "",
       "Anzahl der Fadenreihen am Rücken; mehr Reihen wirken dichter genäht.",
       ART_ZAHL, ERWEITERT, ("wenige", "viele")),
    _t("stehend.fadenfarbe", "Fadenfarbe", "", "Farbe des Fadens am Rücken des stehenden Buchs.",
       ART_KNOPF, ERWEITERT),
    _t("stehend.unregelmaessigkeit", "Unregelmäßigkeit", "",
       "Macht Seiten und Kanten leicht ungleich, wie bei gebrauchten Büchern.",
       ART_ZAHL, ERWEITERT, ("glatt", "ungleich")),
    _t("stehend.seed", "Zufallsvariante", "",
       "Andere Nummer, andere Verteilung der Unregelmäßigkeiten; dieselbe Nummer rendert immer gleich.",
       ART_ZAHL, ERWEITERT),
]

# Die drei Lichter im Stehend-Bild: je Licht an, seitlich, hoch, Abstand, Größe, Leistung
_STEHEND_LICHTER = []
for _name, _key in (("Hauptlicht", "hauptlicht"), ("Aufhellung", "aufhellung"), ("Gegenlicht", "gegenlicht")):
    _STEHEND_LICHTER += [
        _t(f"stehend.{_key}.an", f"{_name} an", "",
           f"{_name}: schaltet das Licht im Stehend-Bild ein oder aus.", ART_SCHALTER, HAUPT),
        _t(f"stehend.{_key}.az", f"{_name} seitlich", "°",
           f"{_name}: dreht sich um das stehende Buch; 0 ist die Rückenseite.",
           ART_ZAHL, ERWEITERT, ("links", "rechts")),
        _t(f"stehend.{_key}.el", f"{_name} hoch", "°",
           f"{_name}: Winkel über dem Buch; flach gibt lange Schatten, steil hellt gleichmäßig auf.",
           ART_ZAHL, ERWEITERT, ("flach", "steil")),
        _t(f"stehend.{_key}.abstand", f"{_name} Abstand", "m",
           f"{_name}: Nähe zum Buch; näher wirkt das Licht heller und härter.",
           ART_ZAHL, ERWEITERT, ("nah", "fern")),
        _t(f"stehend.{_key}.groesse", f"{_name} Größe", "m",
           f"{_name}: Größe der Lichtquelle; groß ergibt weichere Schatten.",
           ART_ZAHL, ERWEITERT, ("hart", "weich")),
        _t(f"stehend.{_key}.leistung", f"{_name} Leistung", "W",
           f"{_name}: Lichtstärke; mehr Leistung hellt die Seiten stärker auf.",
           ART_ZAHL, HAUPT, ("dunkel", "hell")),
    ]

# Anordnungs-Ansicht: keine Modellfelder, eigene Tabelle
TEXTE_ANORDNUNG = {t.schluessel: t for t in [
    _t("anordnung.spalten", "Spalten", "", "Wie viele Broschüren nebeneinander auf dem Raster liegen.",
       ART_ZAHL, HAUPT),
    _t("anordnung.reihen", "Reihen", "", "Wie viele Broschüren untereinander auf dem Raster liegen.",
       ART_ZAHL, HAUPT),
    _t("anordnung.abstand", "Abstand", "mm",
       "Abstand zwischen den Broschüren auf dem Raster: mehr Abstand wirkt luftiger.",
       ART_ZAHL, ERWEITERT, ("eng", "weit")),
    _t("anordnung.mindestabstand", "Mindestabstand bei freier Anordnung", "mm",
       "Kleinster Abstand, den Broschüren bei freier Anordnung zueinander halten.",
       ART_ZAHL, ERWEITERT, ("eng", "weit")),
    _t("anordnung.einrasten", "Am Raster einrasten", "",
       "Broschüren rasten beim Verschieben am Raster ein, statt frei zu liegen.",
       ART_SCHALTER, ERWEITERT),
    _t("anordnung.zentrieren", "Zugeklappte zentrieren", "",
       "Zugeklappte Broschüren (Cover oder Rückseite oben) werden in ihrer Zelle mittig gesetzt.",
       ART_SCHALTER, ERWEITERT),
    _t("anordnung.zustand", "Zustand", "", "Zeigt die Broschüre zugeklappt, umgedreht mit Cover und Rückseite oder aufgeschlagen.",
       ART_AUSWAHL, HAUPT),
    _t("anordnung.bogen", "Bogen", "", "Welcher Bogen der Broschüre im Bild steht.",
       ART_AUSWAHL, HAUPT),
    _t("anordnung.drehung", "Drehung der Broschüre", "°",
       "Dreht nur diese Broschüre auf dem Raster, nicht die Kamera.",
       ART_ZAHL, ERWEITERT, ("links", "rechts")),
]}

# Ansichten (Knöpfe, Tooltips, Titel, Meldungen): einfache Strings je Ansicht, keine Modellfelder.
TEXTE_ANSICHTEN = {
    "boegen": dict(
        titel="Bögen", stern="★ Markieren", stern_an="★ Markiert", alle="Für alle übernehmen",
        zuruecksetzen="Eigene Einstellungen entfernen", eigene="● eigene Einstellungen",
        leer="PDF öffnen, dann erscheinen hier die Bögen.",
        tipp_liste="Bögen des Buchs: wählen zeigt den Bogen in der Vorschau.",
        tipp_stern="Bogen für „Markierte rendern“ vormerken (Leertaste in der Liste).",
        tipp_alle="Die Einstellungen dieses Bogens gelten danach für alle Bögen (rückgängig machbar).",
        tipp_zurueck="Dieser Bogen folgt wieder den Einstellungen des ganzen Buchs.",
        nur_bogen="Nur für diesen Bogen",
        tipp_nur_bogen="Aus: Änderungen gelten für das ganze Buch. An: nur für diesen Bogen (● markiert).",
        hinweis_buch="Änderungen gelten für das ganze Buch.",
        hinweis_bogen="Änderungen gelten nur für Bogen {nr}.",
        meldung_alle="Einstellungen von Bogen {nr} gelten jetzt für alle Bögen."),
    "stehend": dict(
        titel="Stehend", grundriss="Grundriss (von oben)", seite="Seitenansicht (Höhe)",
        hilfe="Symbole ziehen oder Werte rechts ändern. Doppelklick schaltet ein Licht an oder aus.",
        tipp_grundriss="Kamera und Lichter von oben: ziehen ändert Richtung und Abstand.",
        tipp_seite="Kamera und Lichter von der Seite: ziehen ändert Höhe und Abstand.",
        legende_ringe="Ringe: Abstand in Metern"),
    "anordnung": dict(
        titel="Anordnung", titel_raster="Raster", titel_buch="Gewählte Broschüre", hinzu="Broschüre hinzufügen …", weg="Entfernen", raster="Ins Raster",
        pdf_aendern="PDF ändern …",
        tipp_hinzu="Fügt ein PDF als Broschüre hinzu. PDFs lassen sich auch aufs Fenster ziehen.",
        tipp_weg="Entfernt die gewählte Broschüre aus der Anordnung (Entf).",
        tipp_raster="Setzt die gewählte Broschüre in die nächste freie Zelle.",
        tipp_pdf_aendern="Ersetzt das PDF der gewählten Broschüre; Platz und Einstellungen bleiben.",
        alle="Alle Seiten …",
        tipp_alle="Ganzes PDF als Übersicht: Cover zu, jede Doppelseite offen, Rückseite. Ersetzt die Anordnung.",
        uebersicht_fertig="Übersicht: {n} Felder ({spalten} × {reihen}). Rückgängig holt die alte Anordnung zurück.",
        uebersicht_gross=("Übersicht: {n} Felder ({spalten} × {reihen}). Bei so vielen Feldern wird jede Seite klein: "
                          "für lesbare Seiten „Lange Kante“ im Export erhöhen."),
        kein_uebersicht="Übersicht nicht möglich: die Felder würden sich überschneiden.",
        leer="Broschüren hinzufügen und anordnen", fehlt="PDF fehlt",
        zugeklappt="Zugeklappt, Cover", zugeklappt_hinten="Zugeklappt, Rückseite", umgedreht="Umgedreht, Cover und Rückseite",
        aufgeschlagen="Aufgeschlagen",
        kein_pdf="PDF nicht lesbar: {fehler}",
        kein_platz="Kein Platz: alle Zellen belegt. Raster vergrößern oder Broschüre entfernen.",
        kein_ausrichten="Keine freie Zelle zum Ausrichten.",
        kein_drehen="Drehen nicht möglich: würde eine andere Broschüre berühren.",
        kein_ablegen="Ablegen nicht möglich: würde eine andere Broschüre berühren.",
        kein_verschieben="Dort ist kein Platz: der Aufschlagbereich würde eine andere Broschüre berühren.",
        kein_aufschlagen="Aufschlagen hier nicht möglich: würde eine andere Broschüre berühren.",
        tipp_zurueck="Vorherige Doppelseite", tipp_weiter="Nächste Doppelseite",
        kein_wechsel="Ändern nicht möglich: die Broschüre würde eine andere berühren.",
        pille_cover="Cover", pille_rueckseite="Rückseite", pille_umgedreht="Cover + Rückseite", pille_seite="S. {n}", pille_seiten="S. {a}–{b}",
        drop="<b>PDF hinzufügen</b><br>hierher ziehen oder klicken",
        tipp_drop="Fügt PDFs oder Bilder als Broschüren hinzu: klicken oder Dateien hierher ziehen."),
}

# Eigene Presets im Inspektor (Knopf, Dialog, Kontextmenü)
TEXTE_PRESETS = dict(
    speichern="Als Preset speichern …", tipp_speichern="Speichert die aktuellen Einstellungen als eigenes Preset.",
    titel_neu="Als Preset speichern", titel_umbenennen="Preset umbenennen", name="Name", beschreibung="Beschreibung",
    beschreibung_platzhalter="optional, eine Zeile",
    umbenennen="Umbenennen …", ueberschreiben="Mit aktuellen Einstellungen überschreiben", loeschen="Löschen",
    loeschen_titel="Preset löschen?", loeschen_frage="„{name}“ endgültig löschen? Das lässt sich nicht rückgängig machen.",
    gibt_es_schon="„{name}“ gibt es schon: Rechtsklick auf die Kachel › Überschreiben.", eigen="Eigen")

# Stehend-Ansicht: Buchstabe im Bild -> (Name wie in den Feldern rechts, Tooltip des Symbols)
STEHEND_LEGENDE = dict(
    K=("Kamera", "Kamera: ziehen ändert Richtung, Höhe und Abstand (Felder „Kamera …“ rechts)."),
    H=("Hauptlicht", "Hauptlicht: ziehen ändert seitlich, hoch und Abstand; Doppelklick schaltet es an oder aus."),
    A=("Aufhellung", "Aufhellung: ziehen ändert seitlich, hoch und Abstand; Doppelklick schaltet sie an oder aus."),
    G=("Gegenlicht", "Gegenlicht: ziehen ändert seitlich, hoch und Abstand; Doppelklick schaltet es an oder aus."))

VORSCHAU_LEER = "Noch keine Vorschau. „Rendern → Vorschau aktualisieren“ (Strg/Cmd+Enter) rechnet sie."

# Menüeinträge „Rendern“ je Ansicht (fehlt ein Eintrag, gilt der von "boegen") und Dateinamen-Vorschläge.
RENDERN_TEXTE = {
    "boegen": {"vorschau": "Vorschau aktualisieren", "bogen": "Dieser Bogen …", "markierte": "Markierte …",
               "buch": "Ganzes Buch …"},
    "stehend": {"bogen": "Stehendes Buch …"},
    "anordnung": {"bogen": "Anordnung …"},
}
# Fenster „Exportieren“: Renderauflösung passend zur Zielgröße
PIXEL_VORSCHLAG = "Mit {kante} statt {px} px rendern (ca. {spart} % schneller)"
PIXEL_VORSCHLAG_TIPP = ("Mehr Pixel, als in die Zielgröße passen, würde Bindify nach dem Render ohnehin verkleinern oder "
                        "stärker komprimieren. Mit weniger Pixeln ist der Render schneller und der Lüfter leiser; die "
                        "Schrift bleibt bei JPEG-Qualität um 90 scharf. Gilt nur für diesen Export.")
DATEINAME_BOGEN = {"boegen": "{pdf}_bogen{nr:03d}", "stehend": "{pdf}_stehend", "anordnung": "Anordnung"}

EINTRAEGE = (_PAPIER_COVER_BINDUNG + _KAMERA_LICHT + _SEITEN + _BILD_EXPORT
             + _STEHEND_KAMERA_BUCH + _STEHEND_LICHTER)
TEXTE = {t.schluessel: t for t in EINTRAEGE}


def text(schluessel):
    """Feldtext zum Feldpfad (Modell oder Anordnung), KeyError wenn unbekannt."""
    if schluessel in TEXTE:
        return TEXTE[schluessel]
    return TEXTE_ANORDNUNG[schluessel]


def alle():
    """Alle Einträge: erst Modellfelder in Anzeigereihenfolge, dann Anordnung."""
    return list(EINTRAEGE) + list(TEXTE_ANORDNUNG.values())


# ------------------------------------------------------------------ Dauer, Restzeit, Tempo-Hinweis
def dauer_text(s):
    """Dauer auf Deutsch: „45 Sek.“, „14 Min. 30 Sek.“, ab einer Stunde ohne Sekunden „1 Std. 12 Min.“.
    Angefangene Sekunden zählen voll (eine Restzeit steht nie bei 0, solange noch gerechnet wird)."""
    s = max(0, math.ceil(s))
    if s < 60:
        return f"{s} Sek."
    if s < 3600:
        m, sek = divmod(s, 60)
        return f"{m} Min." + (f" {sek} Sek." if sek else "")
    std, m = divmod((s + 30) // 60, 60)
    return f"{std} Std." + (f" {m} Min." if m else "")


GLEICH_FERTIG = "gleich fertig …"


def fortschritt_rest_text(rest_s, jetzt=None):
    """Rest für die Fortschrittszeile: "" unbekannt, „gleich fertig …“ unter 1 s (die Schätzung ist erreicht oder
    die Samples sind durch, Blender entrauscht und speichert noch), sonst ``rest_text``."""
    if rest_s is None:
        return ""
    return GLEICH_FERTIG if rest_s < 1 else rest_text(rest_s, jetzt)


def rest_text(rest_s, jetzt=None):
    """„noch 12 Min. 10 Sek. · fertig ca. 11:42“ (Uhrzeit = jetzt + Rest)."""
    fertig = (jetzt or datetime.now()) + timedelta(seconds=math.ceil(max(0, rest_s)))
    return f"noch {dauer_text(rest_s)} · fertig ca. {fertig:%H:%M}"


TEMPO_REGLER_TIPP = ("Lüftergrenze 0–100 % der Höchstdrehzahl, stufenlos und sofort, auch beim Rendern: Darüber pausiert "
                     "Bindify Blender kurz. Weniger ist leiser, rechnet aber länger; 100 % = keine Grenze. Blender rechnet "
                     "immer mit allen Kernen; Leise, Normal und Schnell dienen nur der Orientierung.")


def _anteil(messung):
    """Aktuelle Drehzahl in Prozent der Höchstdrehzahl (ganzzahlig)."""
    return round(100 * messung[0] / messung[1])


def regler_wert_tipp(prozent, messung):
    """Tooltip dazu."""
    grenze = "keine Grenze" if prozent >= 100 else f"Grenze {prozent} %"
    if not messung:
        return f"Lüfter: {grenze}. Die Drehzahl lässt sich auf diesem Rechner nicht auslesen."
    return f"Lüfter dreht jetzt mit {_anteil(messung)} % der Höchstdrehzahl · {grenze}"
