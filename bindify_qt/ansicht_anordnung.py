"""Ansicht „Anordnung“: mehrere Broschüren im Raster oder frei auf einer Fläche (Grundriss, Maße in mm).

Das Modell steckt in ``bindify.anordnung_modell.Modell`` (ohne GUI). Diese Datei zeichnet es als ``QGraphicsScene``
und übersetzt Mausgesten in Modelländerungen:

* Raster: Broschüre auf eine Zelle ziehen = ablegen; ist die Zelle belegt, tauschen beide die Plätze.
* Frei (Einrasten aus): Broschüre an beliebige Stelle ziehen, solange der Aufschlagbereich frei bleibt.
* Mit gehaltener ⌥-Taste (Alt) ziehen legt eine Kopie am Zielort ab; das Original bleibt (gleiche Regeln).
* Aufgeschlagene Broschüren haben kleine ‹ ›-Pfeile: ein Klick zeigt die vorherige/nächste Doppelseite.
* Drehen: Griff über der gewählten Broschüre ziehen, mit Umschalt in 15°-Schritten.
* Beim Ziehen zeigt der Rand grün (passt) oder rot (berührt eine andere Broschüre); Unmögliches springt zurück.

Rückgängig: Jede Änderung läuft als Geste über ``fenster.ziehen_beginnen()/ziehen_beenden()``, also EIN Schritt im
EINEN ``Verlauf``. Die Anordnung liegt in ``fenster.anordnung`` und ist als Zusatzzustand im Verlauf angemeldet
(``Verlauf.zusatz``); nach Rückgängig/Wiederholen baut ``_abgleichen`` das Modell daraus neu.
"""
import math
import weakref

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QImage, QPainter, QPen, QPixmap, QPolygonF, QTransform
from PySide6.QtWidgets import (QGraphicsEllipseItem, QGraphicsItem, QGraphicsLineItem,
                               QGraphicsPixmapItem, QGraphicsPolygonItem, QGraphicsRectItem, QGraphicsScene,
                               QGraphicsSimpleTextItem, QGraphicsView, QHBoxLayout, QLabel, QPushButton, QSizePolicy,
                               QVBoxLayout, QWidget)

from bindify import texte
from bindify.anordnung_modell import (GLOBAL_STANDARD, MASS_KEYS, SCHRITT_GRAD, UEBERSICHT_HINWEIS_AB, Modell, _drehe,
                                      raster_fuer, sichtbares_polygon, uebersicht_felder, winkel_aus_zeiger)
from bindify.buch import quelle_name, quellen
from bindify.einstellungen import FELDER
from bindify.render_dienst import Auftrag
from bindify_qt import stil
from bindify_qt.vorschau import pil_zu_qimage
from bindify_qt.widgets import Ansicht, DropFlaeche, RadComboBox, RadDoubleSpinBox, RadSpinBox, nebeneinander, wertname

from buchgeometrie import reservierter_fussabdruck, ueberstand_mm, zellgroesse

GRUEN = "#34c759"
GRIFF_ABSTAND_MM = 14.0          # Drehgriff: mindestens so weit über dem oberen Rand der Broschüre
GRIFF_RADIUS_PX = 9              # Trefferfläche von Griff und Pfeilen in Bildschirmpunkten
PFEIL_ABSTAND_MM = 12.0          # Blätterpfeile: mindestens so weit unter dem unteren Rand und links/rechts der Mitte
LUECKE_PX = 4                    # Abstand zwischen den Kreisen (und zum Rand) in Bildschirmpunkten
T = texte.TEXTE_ANSICHTEN["anordnung"]
ZUSTAENDE = (("zu", T["zugeklappt"]), ("hinten", T["zugeklappt_hinten"]), ("umgedreht", T["umgedreht"]),
             ("offen", T["aufgeschlagen"]))
ZUGEKLAPPT = ("zu", "hinten")
MAX_RASTER = 99     # praktisch unbegrenzt; Modell und Szene haben keine Obergrenze, das Zahlenfeld braucht eine
# Je Broschüre wählbar: Schlüssel in ``einstellungen`` der Broschüre (= Render-Option) -> Feldpfad im Modell
BUCH_FELDER = (("cover_material", "cover.material"), ("bindung", "bindung.art"), ("papierton", "papier.ton"),
               ("klappen", "cover.klappen"))
# Weitere Render-Optionen, die jede Broschüre beim Hinzufügen aus den Einstellungen übernimmt (Überstand, Seitenlook,
# Faden). Nicht dabei: Kantenhebung (hängt am Look der Anordnung), Umblättern, Einleger, Hand und Klappenseite (die Anordnung kennt sie nicht), Dicke (rechnet das Modell
# je PDF) sowie Umschlagstärke und -motiv (hängen vom Material der Broschüre ab).
BUCH_OPTIONEN = ("overhang_mm", "imperfection", "bow_mm", "gutter", "loose", "thread_rows", "thread_color",
                 "bogen_pro_lage", "cover_farbe", "cover_ton")     # nicht ``edge_lift``: im Repro-Look 0,0, das gälte später auch im Haptisch-Look
# Davon gelten beim Rendern immer die aktuellen Einstellungen für ALLE Broschüren: je Broschüre nicht wählbar, und sie
# ändern die Fläche nicht. Überstand, Grammatur und Klappenbreite bleiben beim Stand des Hinzufügens: sie ändern die
# reservierte Fläche, die das Modell beim Hinzufügen auf Überschneidung geprüft hat.
LIVE_OPTIONEN = ("imperfection", "bow_mm", "gutter", "loose", "thread_rows", "thread_color", "bogen_pro_lage",
                 "cover_farbe", "cover_ton", "cover_motiv", "cover_staerke", "oberflaeche")


def pillentext(buch, zustand, bogen):
    """Text der Pille auf der Broschüre: die gezeigten Seiten wie im Render (``book.spreads[bogen − 1]``).
    Zugeklappt oder auf dem Titel „Cover“, Rückseite oben „Rückseite“, umgedreht „Cover + Rückseite“, eine einzelne
    Seite „S. 7“, eine Doppelseite „S. 12–13“."""
    if zustand == "zu":
        return T["pille_cover"]
    if zustand == "hinten":
        return T["pille_rueckseite"]
    if zustand == "umgedreht":
        return T["pille_umgedreht"]
    links, rechts = buch.spreads[max(1, min(bogen, len(buch.spreads))) - 1]
    nummern = [buch.pages.index(e) + 1 for e in (links, rechts) if e is not None]
    if nummern == [1]:
        return T["pille_cover"]
    if len(nummern) == 1:
        return T["pille_seite"].format(n=nummern[0])
    return T["pille_seiten"].format(a=nummern[0], b=nummern[1])


def _ohne_global(daten):
    return {k: v for k, v in (daten or {}).items() if k != "global"}


class RasterView(QGraphicsView):
    """Leitet Mausgesten in Millimetern an die Ansicht weiter (Szene: x = mm, y = −mm)."""

    def __init__(self, ansicht):
        super().__init__(ansicht.szene)
        self._ansicht = weakref.ref(ansicht)           # schwach: kein Zyklus Ansicht <-> View (LOW-14)
        self.setRenderHint(QPainter.Antialiasing)
        self.setFrameShape(QGraphicsView.NoFrame)
        self.setMinimumSize(320, 240)
        self.setFocusPolicy(Qt.StrongFocus)

    @property
    def ansicht(self):
        return self._ansicht()

    @property
    def px_pro_mm(self):
        return abs(self.transform().m11()) or 1.0

    def einpassen(self):
        r = self.scene().sceneRect()
        if r.isValid() and not r.isEmpty():
            self.fitInView(r, Qt.KeepAspectRatio)

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        self.einpassen()

    def _mm(self, ev):
        p = self.mapToScene(ev.position().toPoint())
        return p.x(), -p.y()

    def mousePressEvent(self, ev):
        if ev.button() == Qt.LeftButton:
            self.setFocus()
            self.ansicht.druecken(*self._mm(ev), GRIFF_RADIUS_PX / self.px_pro_mm, bool(ev.modifiers() & Qt.AltModifier))

    def mouseMoveEvent(self, ev):
        if ev.buttons() & Qt.LeftButton:
            self.ansicht.bewegen(*self._mm(ev), bool(ev.modifiers() & Qt.ShiftModifier))
        elif self.ansicht.drag:                              # Taste ging verloren (Fensterwechsel): Geste verwerfen
            self.ansicht.geste_abbrechen()

    def focusOutEvent(self, ev):
        self.ansicht.geste_abbrechen()
        super().focusOutEvent(ev)

    def mouseReleaseEvent(self, ev):
        if ev.button() == Qt.LeftButton:
            self.ansicht.loslassen(*self._mm(ev), bool(ev.modifiers() & Qt.ShiftModifier))

    def keyPressEvent(self, ev):
        if ev.key() == Qt.Key_Escape and self.ansicht.drag:
            self.ansicht.geste_abbrechen()                   # Esc bricht das Ziehen ab: alles bleibt, wie es war
        elif ev.key() in (Qt.Key_Delete, Qt.Key_Backspace):
            self.ansicht.entfernen()
        else:
            super().keyPressEvent(ev)


class AnordnungAnsicht(Ansicht):
    name, titel = "anordnung", T["titel"]
    leiste_breite = 480                  # das Raster braucht Platz

    def __init__(self, fenster):
        super().__init__(fenster)
        self.modell = Modell()
        self.auswahl = None                 # Index der gewählten Broschüre
        self.drag = None                    # laufende Geste (Dict), sonst None
        self.einrasten = True               # Ansichtseinstellung, kein Teil der Anordnung
        self.masse_fn = self._masse_aus_pdf
        self._buecher = {}                  # pdf -> Book (Miniaturen, Bogenzahl)
        self._bilder = {}                   # (pdf, zustand, bogen) -> QImage | None
        self._sperre = False                # Felder werden gerade aus dem Modell gefüllt
        self._uebernommen = None            # PDF, das ``aktiviert`` automatisch als Broschüre 1 übernommen hat
        self._live_bezug = None             # alte *.bindify.json: ``_buch_einstellungen()`` beim Laden (render_daten)
        self._abgebaut = False
        self._schmutzig = True                             # versteckt geändert: ``aktiviert`` zeichnet nach
        self.szene = QGraphicsScene(fenster)               # Qt-Eltern: Qt räumt die Szene mit dem Fenster ab (LOW-14)
        self.view = RasterView(self)
        self._felder_bauen()
        fenster.einstellungen_geaendert.connect(self._abgleichen)
        self.neu_zeichnen()

    # ------------------------------------------------------------------ Hooks der Basisklasse
    def leiste(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(8)
        zeile = QHBoxLayout()
        self.knopf_hinzu = self._knopf(T["hinzu"], T["tipp_hinzu"], self.hinzufuegen_dialog)
        self.knopf_weg = self._knopf(T["weg"], T["tipp_weg"], self.entfernen)
        self.knopf_ausrichten = self._knopf(T["raster"], T["tipp_raster"], self.ausrichten)
        self.knopf_alle = self._knopf(T["alle"], T["tipp_alle"], self.alle_seiten)
        for k in (self.knopf_hinzu, self.knopf_alle, self.knopf_weg, self.knopf_ausrichten):
            zeile.addWidget(k)
        lay.addLayout(zeile)
        lay.addWidget(self.view, 1)
        self.drop_feld = DropFlaeche(T["drop"])            # immer da: in der Anordnung kommen beliebig viele PDFs dazu
        self.drop_feld.setContentsMargins(0, 64, 0, 8)
        self.drop_feld.setMinimumHeight(124)
        self.drop_feld.setToolTip(T["tipp_drop"])
        self.drop_feld.pdfs_abgelegt.connect(self.dateien_hinzufuegen)
        self.drop_feld.geklickt.connect(self.hinzufuegen_dialog)
        lay.addWidget(self.drop_feld)
        self.hinweis = QLabel()
        self.hinweis.setObjectName("Hilfetext")
        self.hinweis.setWordWrap(True)
        lay.addWidget(self.hinweis)
        return w

    @staticmethod
    def _knopf(text, tipp, fn):
        k = QPushButton(text)
        k.setObjectName("Knopf")
        k.setToolTip(tipp)
        k.setCursor(Qt.PointingHandCursor)
        k.clicked.connect(lambda _c=False: fn())
        return k

    dateiformate = ("PNG", "JPEG", "TIFF", "WebP", "AVIF")             # ein PDF gibt es nur im Ganzen Buch

    def inspektor_teile(self):
        return ["anordnung.raster", "anordnung.buch", "papier", "cover", "bindung", "kamera", "licht", "bild", "export"]

    def inspektor_versteckt(self):
        return frozenset({"cover.ansicht",                   # Ansichten (Hardcover, Stehend …) gibt es hier nicht
                          "cover.klappen_seite"})            # die Anordnung kennt keine Klappenseite (BUCH_OPTIONEN)

    def inspektor_titel(self):
        """Papier, Umschlag und Bindung sind Vorgaben für neu hinzugefügte Broschüren (je Broschüre wählt man sie unter
        „Gewählte Broschüre“); was ``LIVE_OPTIONEN`` nennt, gilt sofort für alle."""
        return {"papier": "Papier (Oberfläche für alle, sonst Vorgabe für neue Broschüren)",
                "cover": "Umschlag (Material und Klappen: Vorgabe für neue Broschüren, Rest für alle)",
                "bindung": "Bindung (Faden für alle, sonst Vorgabe für neue Broschüren)"}

    def rezept_angewendet(self, rezept):
        """Ein Preset mit Raster (``anordnung``) stellt Spalten und Reihen ein: im selben Rückgängig-Schritt wie seine Werte."""
        r = rezept.anordnung
        if not r:
            return
        meldung = []

        def tun():
            meldung.append(self.modell.aendern(spalten=r["spalten"], reihen=r["reihen"]))
            return meldung[0] is None
        self._aendern(tun)
        self._melden(meldung[0] or "")
        self._alles_aktualisieren()

    def inspektor_extra(self):
        return [("anordnung.raster", T["titel_raster"], self._raster_widget),
                ("anordnung.buch", T["titel_buch"], self._buch_widget)]

    def statusinfo(self):
        n = len(self.modell.buecher)
        return f"{n} Broschüre" + ("" if n == 1 else "n")

    def farbschema_gewechselt(self):
        self.view.setBackgroundBrush(QBrush(QColor(stil.aktuell().farben.leinwand)))     # billig, auch versteckt
        self.neu_zeichnen()
        self._vorher_aktualisieren()

    def pdfs_abgelegt(self, pfade):
        """Jedes abgelegte PDF wird eine Broschüre (alle zusammen ein Rückgängig-Schritt)."""
        f = self.fenster
        f.ziehen_beginnen()
        try:
            for pdf in pfade:
                self.buch_hinzufuegen(pdf)
        finally:
            f.ziehen_beenden()
        return True

    def hat_inhalt(self):
        return bool(self.modell.buecher)

    def vorher_bild(self):
        """Draufsicht der Anordnung (das Raster samt Miniaturen) als Bild; ohne Broschüren ``None``."""
        if not self.modell.buecher:
            return None
        r = self.szene.sceneRect()
        b = 1000
        bild = QImage(b, max(1, round(b * r.height() / r.width())), QImage.Format_RGB32)
        bild.fill(QColor(stil.aktuell().farben.leinwand))
        p = QPainter(bild)
        p.setRenderHint(QPainter.Antialiasing)
        self.szene.render(p, QRectF(bild.rect()), r)
        p.end()
        return bild

    def _vorher_aktualisieren(self):
        """Die Draufsicht in der Vorschau nachführen (nur solange diese Ansicht aktiv ist)."""
        f = self.fenster
        if getattr(f, "_aktive", None) is self:
            f.vorher_zeigen(wechseln=False)

    def _sichtbar(self):
        """Ist diese Ansicht die gewählte? Eine versteckte Ansicht zeichnet nicht (``aktiviert`` holt es nach)."""
        return getattr(self.fenster, "_aktive", self) is self

    def aktiviert(self):
        self._schmutzig = True
        self._abgleichen()
        pdf = self.fenster.pdf
        if not pdf:
            return
        if not self.modell.buecher:                          # schon geladenes PDF wird die erste Broschüre
            if self.buch_hinzufuegen(pdf) is not None:
                self._uebernommen = pdf
        elif self._uebernommen and self._uebernommen != pdf and self.modell.buecher[0]["pdf"] == self._uebernommen:
            self._uebernahme_ersetzen(pdf)                   # neues PDF geladen: nur die automatische Broschüre folgt

    def deaktiviert(self):
        """Eine andere Ansicht wird gewählt: das Nachher-Bild dieser Anordnung gehört nicht dorthin (sonst verdeckt es
        in „Bögen“ ohne Buch das Feld „PDF öffnen“)."""
        self.fenster.vorschau.setze_nachher(None)

    def _uebernahme_ersetzen(self, pdf):
        """Broschüre 1 (automatisch übernommen) bekommt das neue PDF; Platz, Drehung und Zustand bleiben."""
        try:
            masse = self.masse_fn(pdf, self._buch_einstellungen())
        except Exception as e:
            self._melden(T["kein_pdf"].format(fehler=e))
            return

        def tun():
            def setzen():
                self.modell.buecher[0].update(pdf=pdf, bogen=1, fehlt=False, **{k: float(masse[k]) for k in MASS_KEYS})
            return not self.modell._versuch(setzen)
        if not self._aendern(tun):
            self._melden(T["kein_platz"])
            return
        self._uebernommen = pdf
        self._melden("", False)
        self._buecher_aufraeumen()
        self._alles_aktualisieren()

    # ------------------------------------------------------------------ Rendern
    def _bereit(self):
        m = self.modell
        return bool(m.buecher) and not m.fehlende() and not m.pruefen()

    def kann(self, art):
        return art in ("vorschau", "bogen") and self._bereit()

    def daten(self):
        """Anordnung samt globalen Bildwerten aus den Einstellungen (das, was ``render_anordnung`` bekommt)."""
        d = self.modell.exportieren()
        for b in d.get("buecher", []):
            if not b.get("fehlt"):
                b["bogen"] = max(1, min(b["bogen"], self._bogenzahl(b)))     # nach PDF-Wechsel nie hinter dem letzten Bogen
        d["global"] = self._global()
        return d

    def auftraege(self, art):
        if not self.kann(art):
            return None
        if art == "vorschau":
            optionen = dict(qualitaet="Vorschau", pixel=800)
        else:
            e = self.fenster.einst
            optionen = dict(qualitaet=e.export.guete, pixel=e.als_render_optionen(0)["pixels"])
        return [Auftrag(anordnung=self.render_daten(), optionen=optionen)]

    def render_daten(self):
        """``daten()`` mit den aktuellen Werten aus ``LIVE_OPTIONEN`` je Broschüre: eine geänderte Umschlagfarbe
        oder Druckart erreicht auch schon vorhandene Broschüren (gespeichert bleibt die Anordnung, wie sie ist)."""
        d = self.daten()
        jetzt, bezug = self._buch_einstellungen(), self._live_bezug
        for b in d["buecher"]:
            e = b["einstellungen"]
            e.update({k: jetzt[k] for k in LIVE_OPTIONEN if bezug is None or k not in e or jetzt[k] != bezug[k]})
        return d

    def projekt_geladen(self, projekt):
        """Eine alte ``*.bindify.json`` bringt keine Einstellungen mit: ihre Broschüren behalten die gespeicherten Werte
        aus ``LIVE_OPTIONEN``, bis der Nutzer die Einstellung ändert (dann gilt sie wie sonst für alle)."""
        self._live_bezug = self._buch_einstellungen() if projekt.nur_anordnung else None

    def buch_auftrag(self):
        return None

    # ------------------------------------------------------------------ Einstellungen -> Anordnung
    def _optionen(self):
        return self.fenster.einst.als_render_optionen(0)

    def _global(self):
        o = self._optionen()
        return {**GLOBAL_STANDARD, "look": o["look"], "hintergrund": o["background"], "format": o["format"],
                "seed": o["seed"], "exposure": o.get("exposure", 0.0), "margin": o["margin"],
                "jpeg_quality": o["jpeg_quality"], "filmkorn": self.fenster.einst.bild.filmkorn,
                "kamera": {"neigung": o["cam_tilt"], "drehung": o["cam_turn"], "blende": o["fstop"]},   # None = Schärfentiefe aus
                "licht": {"seite": o["light_side"], "hoehe": o["light_height"], "azimut": o["light_az"],
                          "aufhellung": o["fill"]}}

    def _buch_einstellungen(self):
        o = self._optionen()
        c = self.fenster.einst.cover
        e = {"cover_material": o["cover_material"], "bindung": o["binding"], "papierton": o["papierton"],
             "grammatur": o["grammatur"], "oberflaeche": o["oberflaeche"], "klappen": o["klappen"],
             # Aufdruck und Stärke roh (None = Standard des Materials): sie passen so zum Material JEDER Broschüre
             "cover_motiv": c.motiv, "cover_staerke": c.staerke_mm,
             **{k: o[k] for k in BUCH_OPTIONEN}}
        if o["klappen_breite_mm"] is not None:
            e["klappen_breite_mm"] = o["klappen_breite_mm"]
        return e

    def _buch(self, pdf):
        if pdf not in self._buecher:
            self._buecher[pdf] = self.fenster._buch_lader(pdf)
        return self._buecher[pdf]

    def _buecher_aufraeumen(self, alle=False):
        """Geöffnete PDFs freigeben, die keine Broschüre mehr braucht (gelöscht, ersetzt, anderes Projekt): sonst
        bleiben sie offen und Windows sperrt die Dateien. ``alle``: beim Abbau."""
        gebraucht = set() if alle else {b["pdf"] for b in self.modell.buecher}
        for pdf in [p for p in self._buecher if p not in gebraucht]:
            schliessen = getattr(self._buecher.pop(pdf), "close", None)
            if schliessen is not None:
                schliessen()
        for schl in [k for k in self._bilder if k[0] not in gebraucht]:
            del self._bilder[schl]

    def _masse_aus_pdf(self, pdf, einst):
        """Seitenmaße der Broschüre (mm), über denselben Lader wie das Hauptfenster."""
        from buchgeometrie import GRAMMATUR_STANDARD, buchdicke_mm
        b = self._buch(pdf)
        dicke = buchdicke_mm(len(b.pages), einst.get("grammatur", GRAMMATUR_STANDARD))
        return dict(seite_w_mm=round(b.page_w_mm, 2), seite_h_mm=round(b.page_h_mm, 2), dicke_mm=round(dicke, 2),
                    ueberstand_mm=ueberstand_mm(einst.get("overhang_mm"), einst.get("cover_material")))

    # ------------------------------------------------------------------ Änderungen (je eine Geste = ein Schritt)
    def _aendern(self, fn):
        """``fn()`` ändert das Modell und liefert True bei Erfolg. Ein Rückgängig-Schritt, wenn sich etwas ändert."""
        f = self.fenster
        f.ziehen_beginnen()
        try:
            return bool(fn())
        finally:
            f.anordnung = self.daten()
            f.ziehen_beenden()

    def _melden(self, text, fehler=True):
        self.hinweis.setText(text)
        if text:
            self.fenster.meldung(text, fehler=fehler)

    def hinzufuegen_dialog(self):
        self.dateien_hinzufuegen(self.fenster.dialoge.dateien_oeffnen(self.fenster))

    def dateien_hinzufuegen(self, pfade):
        """Gewählte oder aufs Feld gezogene Dateien: je PDF eine Broschüre, alle Bilder zusammen eine. Das Buch der
        Ansicht „Bögen“ bleibt, wie es ist."""
        if not pfade:
            return
        try:
            q = quellen(pfade)
        except ValueError as e:
            self._melden(str(e))
            return
        self.pdfs_abgelegt(q)

    def buch_hinzufuegen(self, pdf):
        try:
            masse = self.masse_fn(pdf, self._buch_einstellungen())
        except Exception as e:
            self._melden(T["kein_pdf"].format(fehler=e))
            return None
        neu = []

        def tun():
            neu.append(self.modell.hinzufuegen(pdf, masse, self._buch_einstellungen()))
            return neu[0] is not None
        if not self._aendern(tun):
            self._melden(T["kein_platz"])
            return None
        self._melden("", False)
        self.auswahl = neu[0]
        self._alles_aktualisieren()
        return neu[0]

    def alle_seiten(self):
        """Knopf „Alle Seiten …“: PDF der gewählten Broschüre, sonst das geladene PDF, sonst eins aus dem Dateidialog."""
        pdf = None
        if self.auswahl is not None and not self.modell.buecher[self.auswahl].get("fehlt"):
            pdf = self.modell.buecher[self.auswahl]["pdf"]
        pdf = pdf or self.fenster.pdf
        if not pdf:
            pfade = self.fenster.dialoge.dateien_oeffnen(self.fenster)
            if not pfade:
                return
            try:
                pdf = quellen(pfade)[0]                      # mehrere PDFs: das erste; Bilder zusammen als eins
            except (ValueError, IndexError) as e:
                self._melden(str(e))
                return
        self.uebersicht(pdf)

    def uebersicht(self, pdf):
        """Anordnung durch die Übersicht von ``pdf`` ersetzen (ein Rückgängig-Schritt): Cover zugeklappt, jede
        Doppelseite aufgeschlagen, Rückseite; Raster passend zum Bildformat. True bei Erfolg."""
        einst = self._buch_einstellungen()
        try:
            masse = self.masse_fn(pdf, einst)
            felder = uebersicht_felder(self._buch(pdf))
        except Exception as e:
            self._melden(T["kein_pdf"].format(fehler=e))
            return False
        o = self._optionen()
        spalten, reihen = raster_fuer(len(felder), zellgroesse([masse], self.modell.abstand_mm), o["format"],
                                      o["cam_tilt"])
        if not self._aendern(lambda: self.modell.uebersicht(pdf, masse, einst, felder, spalten, reihen)):
            self._melden(T["kein_uebersicht"])
            return False
        self._uebernommen = None                             # die Übersicht folgt keinem neu geladenen PDF
        self.auswahl = None
        self._buecher_aufraeumen()
        text = T["uebersicht_gross" if len(felder) >= UEBERSICHT_HINWEIS_AB else "uebersicht_fertig"]
        self._melden(text.format(n=len(felder), spalten=spalten, reihen=reihen), False)
        self._alles_aktualisieren()
        return True

    def entfernen(self):
        if self.auswahl is None:
            return
        i = self.auswahl
        self.auswahl = None
        self._aendern(lambda: self.modell.entfernen(i) or True)
        self._buecher_aufraeumen()
        self._alles_aktualisieren()

    def ausrichten(self):
        if self.auswahl is None:
            return
        if not self._aendern(lambda: self.modell.ausrichten(self.auswahl)):
            self._melden(T["kein_ausrichten"])
        self._alles_aktualisieren()

    def waehle(self, i):
        self.auswahl = i
        self._alles_aktualisieren(vorher=False)

    # ------------------------------------------------------------------ Mausgesten (in mm)
    def _ppm(self):
        """Aktueller Maßstab (Bildschirmpunkte je mm): Griff und Pfeile halten ihren Abstand in Pixeln."""
        return self.view.px_pro_mm

    def griff_mm(self, i):
        """Lage des Drehgriffs der Broschüre ``i`` (oder des Geisterbilds) in mm."""
        return self._griff_von(self._bild_von(i), self._ppm())

    def _bild_von(self, i, geist=False):
        """Broschüre als Dict, bei der gezogenen mit Position/Drehung der laufenden Geste (beim Kopieren bleibt das
        Original stehen, nur das ``geist``-Bild wandert)."""
        b = dict(self.modell.buecher[i])
        d = self.drag
        if d and d["i"] == i and (geist or not d.get("kopie")):
            if d.get("position") is not None:
                b["position_mm"] = b["oeffnung_mm"] = d["position"]
            if d.get("drehung") is not None:
                b["drehung_grad"] = d["drehung"]
        return b

    def _pfeile_mm(self, b, px_pro_mm=None):
        """Blätterpfeile einer aufgeschlagenen Broschüre: [(x, y, schritt)] in mm (Schritt −1 = zurück), unter dem
        unteren Rand links und rechts der Mitte. Die Abstände gelten auch in Pixeln: klein gezoomt liegen die Kreise
        nie übereinander (der Drehgriff sitzt über dem oberen Rand)."""
        ppm = px_pro_mm or self._ppm()
        x0, y0, x1, _ = self._lokales_rechteck(b)
        px, py = b["position_mm"]
        dx = max(PFEIL_ABSTAND_MM, (1.5 * GRIFF_RADIUS_PX + LUECKE_PX / 2) / ppm)    # auch gedreht ≥ √2·Radius
        mx, my = (x0 + x1) / 2, y0 - max(PFEIL_ABSTAND_MM, (GRIFF_RADIUS_PX + LUECKE_PX) / ppm)
        return [(*_drehe((mx + s * dx, my), b["drehung_grad"], (px, py)), s) for s in (-1, 1)]

    def _pfeil_aktiv(self, b, schritt):
        return 1 <= b["bogen"] + schritt <= self._bogenzahl(b)

    def blaettern(self, i, schritt):
        """Doppelseite der aufgeschlagenen Broschüre ``i`` vor/zurück (ein Rückgängig-Schritt)."""
        self.auswahl = i
        n = self._bogenzahl(self.modell.buecher[i])
        self._aendern(lambda: self.modell.blaettern(i, schritt, n))
        self._alles_aktualisieren()

    def druecken(self, x, y, tol_mm=3.0, kopie=False):
        m = self.modell
        if self.auswahl is not None and self.auswahl < len(m.buecher):
            gx, gy = self.griff_mm(self.auswahl)
            if math.hypot(x - gx, y - gy) <= tol_mm:
                self.drag = dict(i=self.auswahl, art="drehen", position=None, gueltig=None, drehung=None)
                return
        for i, b in enumerate(m.buecher):
            if b["zustand"] == "offen" and not b.get("fehlt"):
                for ax, ay, schritt in self._pfeile_mm(b):
                    if self._pfeil_aktiv(b, schritt) and math.hypot(x - ax, y - ay) <= tol_mm:
                        self.drag = None
                        self.blaettern(i, schritt)
                        return
        i = m.buch_bei(x, y)
        self.auswahl = i
        if i is None:
            self.drag = None
        else:
            px, py = m.buecher[i]["position_mm"]
            self.drag = dict(i=i, art="schieben", offset=(x - px, y - py), position=None, drehung=None, zelle=None,
                             gueltig=None, kopie=kopie)
        self._alles_aktualisieren(vorher=False)              # nur die Auswahl wechselt: das Vorher-Bild bleibt gültig

    def _nachfuehren(self, x, y, shift):
        """Position bzw. Winkel der laufenden Geste für die Zeigerlage (x, y) und die Umschalttaste ``shift`` neu
        berechnen und prüfen."""
        d = self.drag
        m = self.modell
        b = m.buecher[d["i"]]
        if d["art"] == "drehen":
            d["drehung"] = winkel_aus_zeiger(b["position_mm"], (x, y), shift)
            d["gueltig"] = m.frei_gueltig(d["i"], b["position_mm"], d["drehung"])
        else:
            d["position"] = (x - d["offset"][0], y - d["offset"][1])
            if self.einrasten:
                d["zelle"] = m.zelle_bei(x, y)
                d["gueltig"] = None
            else:
                d["gueltig"] = (m.kopie_frei_gueltig(d["i"], d["position"]) if d["kopie"]
                                else m.frei_gueltig(d["i"], d["position"], b["drehung_grad"]))

    def bewegen(self, x, y, shift=False):
        if not self.drag:
            return
        self._nachfuehren(x, y, shift)
        self.neu_zeichnen()

    def geste_abbrechen(self):
        """Laufende Geste verwerfen (Esc, Fokus weg, Maustaste verloren): das Modell bleibt, wie es war."""
        if self.drag:
            self.drag = None
            self._alles_aktualisieren(vorher=False)

    def loslassen(self, x, y, shift=False):
        d = self.drag
        bewegt = bool(d and (d["position"] is not None or d["art"] == "drehen" and d["drehung"] is not None))
        if bewegt:
            self._nachfuehren(x, y, shift)                   # Zeigerlage und Umschalttaste beim Loslassen zählen
        self.drag = None
        if bewegt:
            i = d["i"]
            if d["art"] == "drehen":
                if d["gueltig"]:
                    self._aendern(lambda: self.modell.drehen(i, d["drehung"]))
                else:
                    self._melden(T["kein_drehen"])
            elif self.einrasten:
                z = self.modell.zelle_bei(x, y)
                tun = ((lambda: self.modell.kopieren(i, zelle=z)) if d["kopie"]
                       else (lambda: self.modell.ablegen_raster(i, z)))
                if z is not None and not self._aendern(tun):
                    self._melden(T["kein_ablegen"])
                elif z is not None and d["kopie"]:
                    self.auswahl = len(self.modell.buecher) - 1
            elif d["gueltig"]:
                if d["kopie"]:
                    if self._aendern(lambda: self.modell.kopieren(i, position=d["position"])):
                        self.auswahl = len(self.modell.buecher) - 1
                    else:
                        self._melden(T["kein_verschieben"])
                else:
                    self._aendern(lambda: self.modell.verschieben_frei(i, d["position"]))
            else:
                self._melden(T["kein_verschieben"])
        self._alles_aktualisieren(vorher=bewegt)             # ein bloßer Klick wählt nur aus: Vorher-Bild bleibt

    # ------------------------------------------------------------------ Abgleich mit dem Fenster
    def _abgleichen(self):
        """Nach jeder Änderung von außen (Rückgängig, Projekt öffnen, Inspektor): Modell, Felder, Zeichnung."""
        if self.drag:
            return
        a = self.fenster.anordnung
        if a is None:                                      # Zustand vor der ersten Änderung: leeres Standardraster
            if _ohne_global(self.modell.exportieren()) != _ohne_global(Modell().exportieren()):
                self.modell = Modell()
        elif _ohne_global(a) != _ohne_global(self.modell.exportieren()):
            self.modell = Modell.importieren(a, masse_fn=self.masse_fn)
        self.modell.global_ = self._global()
        if a is not None:
            a["global"] = self._global()                     # gespeichert wird, was jetzt in den Einstellungen steht
        if self.auswahl is not None and self.auswahl >= len(self.modell.buecher):
            self.auswahl = None
        self._buecher_aufraeumen()
        self._alles_aktualisieren()

    # ------------------------------------------------------------------ Felder (Inspektor)
    def _felder_bauen(self):
        def zeile(lay, schluessel, widget):
            """Eine Zeile wie im Inspektor: Beschriftung links, Bedienelement rechts, Trennlinie darüber."""
            t = texte.text(schluessel)
            reihe = QWidget()
            reihe.setProperty("zeile", True)                   # die Karte zeichnet Trennlinien über Zeilen
            z = QHBoxLayout(reihe)
            z.setContentsMargins(16, 8, 16, 8)
            etikett = QLabel(t.beschriftung + (f" ({t.einheit})" if t.einheit else ""))
            etikett.setWordWrap(True)
            etikett.setMinimumWidth(40)
            etikett.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            reihe.setToolTip(t.tooltip)
            z.addWidget(etikett, 1)
            z.addWidget(widget, 0, Qt.AlignRight | Qt.AlignVCenter)
            lay.addWidget(reihe)

        def spin(klasse, lo, hi, schritt=None):
            s = klasse()
            s.setRange(lo, hi)
            s.setKeyboardTracking(False)           # ein Schritt je Eingabe, nicht je Ziffer
            if schritt:
                s.setSingleStep(schritt)
            return s

        self._raster_widget = QWidget()
        lay = QVBoxLayout(self._raster_widget)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.f_spalten, self.f_reihen = spin(RadSpinBox, 1, MAX_RASTER), spin(RadSpinBox, 1, MAX_RASTER)
        self.f_abstand = spin(RadDoubleSpinBox, 0, 300, 5)
        self.f_mindest = spin(RadDoubleSpinBox, 0, 300, 5)
        self.f_zentrieren, self.f_einrasten = stil.Toggle(), stil.Toggle()
        self.f_einrasten.setChecked(True)
        for k, w in (("spalten", self.f_spalten), ("reihen", self.f_reihen), ("abstand", self.f_abstand),
                     ("mindestabstand", self.f_mindest), ("einrasten", self.f_einrasten),
                     ("zentrieren", self.f_zentrieren)):
            zeile(lay, "anordnung." + k, w)
        for w in (self.f_spalten, self.f_reihen, self.f_abstand, self.f_mindest):
            w.valueChanged.connect(self._raster_aus_feldern)
        self.f_zentrieren.toggled.connect(self._raster_aus_feldern)
        self.f_einrasten.toggled.connect(self._einrasten_umschalten)

        self._buch_widget = QWidget()
        lay = QVBoxLayout(self._buch_widget)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.f_name = QLabel("–")
        self.f_name.setWordWrap(True)
        self.f_name.setContentsMargins(16, 8, 16, 8)
        lay.addWidget(self.f_name)
        self.f_zustand = RadComboBox()
        for wert, name in ZUSTAENDE:
            self.f_zustand.addItem(name, wert)
        self.f_bogen = spin(RadSpinBox, 1, 999)
        self.f_drehung = spin(RadDoubleSpinBox, -180, 180, SCHRITT_GRAD)
        self.f_drehung.setWrapping(True)
        for k, w in (("zustand", self.f_zustand), ("bogen", self.f_bogen), ("drehung", self.f_drehung)):
            zeile(lay, "anordnung." + k, w)
        self.f_zustand.activated.connect(self._zustand_aus_feld)
        self.f_bogen.valueChanged.connect(self._bogen_aus_feld)
        self.f_drehung.valueChanged.connect(self._drehung_aus_feld)
        self.f_buch = {}                                  # Cover, Bindung, Papierton, Klappen dieser Broschüre
        for schluessel, pfad in BUCH_FELDER:
            box = RadComboBox()
            for v in FELDER[pfad].werte:
                box.addItem(wertname(pfad, v), v)
            self.f_buch[schluessel] = box
            zeile(lay, pfad, box)
            box.activated.connect(lambda _i, k=schluessel, b=box: self._buch_einstellung(k, b.currentData()))
        self.knopf_pdf = self._knopf(T["pdf_aendern"], T["tipp_pdf_aendern"], self.pdf_aendern_dialog)
        lay.addWidget(self.knopf_pdf)
        lay.setContentsMargins(0, 0, 0, 8)

    def _buch_einstellung(self, schluessel, wert):
        i = self.auswahl
        if self._sperre or i is None:
            return
        # Modell._versuch prüft die Fläche danach und setzt bei Überschneidung alles zurück (Klappen u. a. ändern sie)
        def setzen():
            b = self.modell.buecher[i]
            b["einstellungen"][schluessel] = wert
            if schluessel in ("cover_material", "overhang_mm"):          # dicker Umschlag steht weiter über: Fläche neu
                b["ueberstand_mm"] = ueberstand_mm(b["einstellungen"].get("overhang_mm"),
                                                   b["einstellungen"].get("cover_material"))
        if not self._aendern(lambda: not self.modell._versuch(setzen)):
            self._melden(T["kein_wechsel"])
        self._alles_aktualisieren()

    def pdf_aendern_dialog(self):
        pfade = self.fenster.dialoge.dateien_oeffnen(self.fenster)
        if not pfade or self.auswahl is None:
            return
        try:
            q = quellen(pfade)
        except ValueError as e:
            self._melden(str(e))
            return
        self.pdf_aendern(self.auswahl, q[0])                # mehrere PDFs gewählt: das erste

    def pdf_aendern(self, i, pdf):
        """PDF der Broschüre ``i`` ersetzen: Platz und Einstellungen bleiben, Maße kommen aus dem neuen PDF, Bogen 1."""
        try:
            masse = self.masse_fn(pdf, self.modell.buecher[i]["einstellungen"])
        except Exception as e:
            self._melden(T["kein_pdf"].format(fehler=e))
            return False
        if not self._aendern(lambda: not self.modell._versuch(
                lambda: self.modell.buecher[i].update(pdf=pdf, bogen=1, fehlt=False,
                                                      **{k: float(masse[k]) for k in MASS_KEYS}))):
            self._melden(T["kein_wechsel"])
            self._alles_aktualisieren()
            return False
        self._melden("", False)
        self._buecher_aufraeumen()
        self._alles_aktualisieren()
        return True

    def _raster_aus_feldern(self, *_):
        if self._sperre:
            return
        werte = dict(spalten=self.f_spalten.value(), reihen=self.f_reihen.value(), abstand_mm=self.f_abstand.value(),
                     mindestabstand_mm=self.f_mindest.value(), zentrieren=self.f_zentrieren.isChecked())
        meldung = []

        def tun():
            meldung.append(self.modell.aendern(**werte))
            return meldung[0] is None
        self._aendern(tun)
        self._melden(meldung[0] or "")
        self._alles_aktualisieren()

    def _einrasten_umschalten(self, an):
        self.einrasten = an

    def _zustand_aus_feld(self, *_):
        i = self.auswahl
        if self._sperre or i is None:
            return
        if not self._aendern(lambda: self.modell.zustand_setzen(i, self.f_zustand.currentData())):
            self._melden(T["kein_aufschlagen"])
        self._alles_aktualisieren()

    def _bogen_aus_feld(self, n):
        i = self.auswahl
        if self._sperre or i is None:
            return
        self._aendern(lambda: self.modell.buecher[i].update(bogen=n) or True)
        self._alles_aktualisieren()

    def _drehung_aus_feld(self, grad):
        i = self.auswahl
        if self._sperre or i is None:
            return
        if not self._aendern(lambda: self.modell.drehen(i, grad)):
            self._melden(T["kein_drehen"])
        self._alles_aktualisieren()

    def _felder_fuellen(self):
        m = self.modell
        self._sperre = True
        try:
            for w, v in ((self.f_spalten, m.spalten), (self.f_reihen, m.reihen), (self.f_abstand, m.abstand_mm),
                         (self.f_mindest, m.mindestabstand_mm)):
                w.setValue(v)
            self.f_zentrieren.setChecked(m.zentrieren)
            i = self.auswahl
            self._buch_widget.setEnabled(i is not None)
            self.knopf_pdf.setEnabled(i is not None)
            if i is None:
                self.f_name.setText("–")
                return
            b = m.buecher[i]
            self.f_name.setText(f"{i + 1}: {quelle_name(b['pdf'])}" + (f"  ({T['fehlt']})" if b.get("fehlt") else ""))
            self.f_zustand.setCurrentIndex(self.f_zustand.findData(b["zustand"]))
            n = self._bogenzahl(b)
            self.f_bogen.setMaximum(n)
            self.f_bogen.setValue(min(b["bogen"], n))
            self.f_bogen.setEnabled(b["zustand"] == "offen")                  # sonst nur der Einband von außen
            self.f_drehung.setValue(b["drehung_grad"])
            vorgabe = self._buch_einstellungen()
            for k, box in self.f_buch.items():
                box.setCurrentIndex(max(0, box.findData(b["einstellungen"].get(k, vorgabe[k]))))
        finally:
            self._sperre = False

    def _bogenzahl(self, b):
        try:
            return max(1, len(self._buch(b["pdf"]).spreads)) if not b.get("fehlt") else max(b["bogen"], 1)
        except Exception:
            return max(b["bogen"], 1)

    # ------------------------------------------------------------------ Zeichnen
    def _alles_aktualisieren(self, vorher=True):
        """Felder und Zeichnung nachführen. ``vorher=False``: das Vorher-Bild der Vorschau (teuer) bleibt, weil sich nur
        die Auswahl geändert hat. Eine versteckte Ansicht zeichnet nicht, ``aktiviert`` holt es nach."""
        if self._abgebaut:
            return
        if not self._sichtbar():
            self._schmutzig = True
            return
        self._schmutzig = False
        if not self.modell.buecher:                          # leer (entfernt, Rückgängig): altes Nachher weg, Feld zeigen
            self.fenster._vorschau_verwerfen()
            self.fenster._nachher.pop(self.name, None)
            self.fenster.vorschau.setze_nachher(None)
        self._felder_fuellen()
        self.knopf_weg.setEnabled(self.auswahl is not None)
        self.knopf_ausrichten.setEnabled(self.auswahl is not None)
        self.neu_zeichnen()
        if vorher:
            self._vorher_aktualisieren()

    def _umriss(self):
        """Sichtbarer Bereich in Szenenkoordinaten: Raster und alle reservierten Flächen, mit Rand."""
        m = self.modell
        zw, zh = m.zelle()
        pts = []
        for s in (0, m.spalten - 1):
            for r in (0, m.reihen - 1):
                cx, cy = m.mitte_der_zelle(s, r)
                pts += [(cx - zw / 2, cy - zh / 2), (cx + zw / 2, cy + zh / 2)]
        for b in m.buecher:
            pts += reservierter_fussabdruck(b["oeffnung_mm"], b["drehung_grad"], b["seite_w_mm"], b["seite_h_mm"],
                                            b["dicke_mm"], b["ueberstand_mm"])
        x0, x1 = min(p[0] for p in pts), max(p[0] for p in pts)
        y0, y1 = min(p[1] for p in pts), max(p[1] for p in pts)
        rand = 0.04 * max(x1 - x0, y1 - y0) + 4
        return QRectF(x0 - rand, -(y1 + rand), x1 - x0 + 2 * rand, y1 - y0 + 2 * rand)

    @staticmethod
    def _poly(punkte):
        return QPolygonF([QPointF(x, -y) for x, y in punkte])

    @staticmethod
    def _stift(farbe, breite=1.0, gestrichelt=False):
        s = QPen(QColor(farbe), breite)
        s.setCosmetic(True)
        if gestrichelt:
            s.setStyle(Qt.DashLine)
        return s

    def abbauen(self):
        """Szene vor dem Interpreter-Ende leeren (LOW-14); danach zeichnet die Ansicht nichts mehr."""
        self._abgebaut = True
        self.drag = None
        self.szene.clear()
        self._buecher_aufraeumen(alle=True)
        self._bilder.clear()

    def neu_zeichnen(self):
        if self._abgebaut:
            return
        if not self._sichtbar():
            self._schmutzig = True
            return
        sz, f = self.szene, stil.aktuell()
        sz.clear()
        self.view.setBackgroundBrush(QBrush(QColor(f.farben.leinwand)))
        m = self.modell
        sz.setSceneRect(self._umriss())
        self.view.einpassen()                              # Maßstab vor den Items: Griff und Pfeile rechnen in Pixeln
        zw, zh = m.zelle()
        ziel = self.drag.get("zelle") if self.drag else None
        for s in range(m.spalten):
            for r in range(m.reihen):
                cx, cy = m.mitte_der_zelle(s, r)
                rechteck = QGraphicsRectItem(QRectF(cx - zw / 2, -(cy + zh / 2), zw, zh))
                aktiv = (s, r) == ziel
                rechteck.setPen(self._stift(f.akzent if aktiv else f.farben.linie, 2.5 if aktiv else 1.0))
                if aktiv:
                    c = QColor(f.akzent)
                    c.setAlpha(40)
                    rechteck.setBrush(QBrush(c))
                sz.addItem(rechteck)
        for i in range(len(m.buecher)):
            self._buch_zeichnen(i)
        if self.drag and self.drag.get("kopie") and self.drag["position"] is not None:
            self._buch_zeichnen(self.drag["i"], geist=True)
        if not m.buecher:
            anker = QGraphicsRectItem()                        # Nullpunkt in der Mitte (mm); der Text liegt in Pixeln darum
            anker.setFlag(QGraphicsItem.ItemIgnoresTransformations)
            anker.setPen(QPen(Qt.NoPen))
            anker.setPos(sz.sceneRect().center())
            t = QGraphicsSimpleTextItem(T["leer"], anker)
            t.setBrush(QBrush(QColor(f.farben.text2)))
            t.setPos(-t.boundingRect().width() / 2, -t.boundingRect().height() / 2)
            sz.addItem(anker)

    def _lokales_rechteck(self, b):
        """Sichtbare Fläche der Broschüre ungedreht (x0, y0, x1, y1) in mm, bezogen auf Szene/Weltachsen."""
        px, py = b["position_mm"]
        lokal = [_drehe(p, -b["drehung_grad"], (px, py)) for p in sichtbares_polygon(b)]
        return (min(p[0] for p in lokal), min(p[1] for p in lokal), max(p[0] for p in lokal),
                max(p[1] for p in lokal))

    def miniatur_transform(self, b, bild):
        """Abbildung Bildpunkte -> Szene: skaliert aufs Rechteck der Broschüre, gedreht um den Rücken."""
        px, py = b["position_mm"]
        x0, y0, x1, y1 = self._lokales_rechteck(b)
        t = QTransform()
        t.translate(px, -py)
        t.rotate(-b["drehung_grad"])                      # Szene hat y nach unten: gegen den Uhrzeigersinn = −
        t.translate(x0 - px, -(y1 - py))
        t.scale((x1 - x0) / bild.width(), (y1 - y0) / bild.height())
        return t

    def _basis_bild(self, b):
        """Miniatur (Cover, Rückseite, beide nebeneinander oder aufgeschlagene Seiten), ungedreht und gecacht; ``None``
        bei fehlendem PDF/Fehlern."""
        if b.get("fehlt"):
            return None
        schl = (b["pdf"], b["zustand"], b["bogen"])
        if schl not in self._bilder:
            if len(self._bilder) > 300:
                self._bilder.clear()
            try:
                buch = self._buch(b["pdf"])
                if b["zustand"] == "offen":                # derselbe Bogen wie im Render (``book.spreads``)
                    bild = nebeneinander(*buch.spread_images(min(b["bogen"], len(buch.spreads)) - 1, 25))
                elif b["zustand"] == "umgedreht":          # wie im Render: Rückseite links, Cover rechts
                    bild = nebeneinander(buch.page_image(buch.pages[-1], 25), buch.page_image(buch.pages[0], 25))
                elif b["zustand"] == "hinten":
                    bild = buch.page_image(buch.pages[-1], 25)
                else:
                    bild = buch.page_image(buch.pages[0], 25)
                self._bilder[schl] = pil_zu_qimage(bild)
            except Exception:
                self._bilder[schl] = None
        return self._bilder[schl]

    def bilder_verwerfen(self):
        self._bilder.clear()

    def _buch_zeichnen(self, i, geist=False):
        sz, f = self.szene, stil.aktuell()
        b = self._bild_von(i, geist)
        ziehend = geist or bool(self.drag and self.drag["i"] == i and not self.drag.get("kopie"))
        if b["zustand"] in ZUGEKLAPPT:                    # reservierter Aufschlagplatz gestrichelt
            fuss = reservierter_fussabdruck(b["oeffnung_mm"], b["drehung_grad"], b["seite_w_mm"], b["seite_h_mm"],
                                            b["dicke_mm"], b["ueberstand_mm"])
            it = QGraphicsPolygonItem(self._poly(fuss))
            it.setPen(self._stift(f.farben.text2, 1.0, gestrichelt=True))
            sz.addItem(it)
        poly = sichtbares_polygon(b)
        rand, breite = f.farben.text2, 1.0
        if ziehend and self.drag.get("gueltig") is not None:
            rand, breite = (GRUEN if self.drag["gueltig"] else f.farben.fehler), 3.0
        elif i == self.auswahl and not geist:
            rand, breite = f.akzent, 2.5
        koerper = QGraphicsPolygonItem(self._poly(poly))
        koerper.setBrush(QBrush(QColor(f.farben.schiene)))
        koerper.setPen(self._stift(rand, breite))
        koerper.setZValue(1)
        sz.addItem(koerper)
        bild = self._basis_bild(b)
        if bild is not None:
            pm = QGraphicsPixmapItem(QPixmap.fromImage(bild))
            pm.setTransform(self.miniatur_transform(b, bild))
            pm.setZValue(2)
            sz.addItem(pm)
            kontur = QGraphicsPolygonItem(self._poly(poly))
            kontur.setPen(self._stift(rand, breite))
            kontur.setZValue(3)
            sz.addItem(kontur)
        mitte = self._poly(poly).boundingRect().center()
        nr = QGraphicsSimpleTextItem(self._pille(i, b))
        nr.setBrush(QBrush(QColor("#1d1d1f")))              # fester dunkler Text auf heller Pille: auf jeder Miniatur lesbar
        schrift = nr.font()
        schrift.setBold(True)
        schrift.setPixelSize(13)                            # wie überall in der Oberfläche in Pixeln
        nr.setFont(schrift)
        w, h = nr.boundingRect().width() + 12, nr.boundingRect().height() + 2
        pille = QGraphicsRectItem(-w / 2, -h / 2, w, h)     # um den Nullpunkt (Pixel); der liegt auf ``mitte`` (mm)
        pille.setBrush(QBrush(QColor(255, 255, 255, 220)))
        pille.setPen(QPen(Qt.NoPen))
        pille.setFlag(QGraphicsItem.ItemIgnoresTransformations)
        pille.setPos(mitte)
        pille.setZValue(4)
        nr.setParentItem(pille)
        nr.setPos(-w / 2 + 6, -h / 2 + 1)
        sz.addItem(pille)
        if i == self.auswahl and not geist:
            self._griff_zeichnen(i, b, f)
        if b["zustand"] == "offen" and not geist and not b.get("fehlt"):
            self._pfeile_zeichnen(b, f)

    def _pille(self, i, b):
        """Seiten der Broschüre für die Pille; ohne lesbares PDF die Nummer mit „PDF fehlt“."""
        if not b.get("fehlt"):
            try:
                return pillentext(self._buch(b["pdf"]), b["zustand"], b["bogen"])
            except Exception:
                pass
        return f"{i + 1}  {T['fehlt']}" if b.get("fehlt") else str(i + 1)

    def _pfeile_zeichnen(self, b, f):
        for ax, ay, schritt in self._pfeile_mm(b):
            an = self._pfeil_aktiv(b, schritt)
            kreis = QGraphicsEllipseItem(-GRIFF_RADIUS_PX, -GRIFF_RADIUS_PX, 2 * GRIFF_RADIUS_PX, 2 * GRIFF_RADIUS_PX)
            kreis.setFlag(QGraphicsItem.ItemIgnoresTransformations)
            kreis.setBrush(QBrush(QColor(f.akzent if an else f.farben.linie)))
            kreis.setPen(QPen(Qt.NoPen))
            kreis.setPos(ax, -ay)
            kreis.setZValue(7)
            kreis.setToolTip(T["tipp_weiter" if schritt > 0 else "tipp_zurueck"])
            pfeil = QGraphicsSimpleTextItem("›" if schritt > 0 else "‹", kreis)
            pfeil.setBrush(QBrush(QColor("white")))
            pfeil.setPos(-pfeil.boundingRect().width() / 2, -pfeil.boundingRect().height() / 2)
            self.szene.addItem(kreis)

    def _griff_zeichnen(self, i, b, f):
        gx, gy = self._griff_von(b, self._ppm())
        px, py = b["position_mm"]
        linie = QGraphicsLineItem(px, -py, gx, -gy)
        linie.setPen(self._stift(f.akzent, 1.5))
        linie.setZValue(5)
        kreis = QGraphicsEllipseItem(-6, -6, 12, 12)
        kreis.setFlag(QGraphicsItem.ItemIgnoresTransformations)
        kreis.setBrush(QBrush(QColor(f.akzent)))
        kreis.setPen(QPen(Qt.NoPen))
        kreis.setPos(gx, -gy)
        kreis.setZValue(6)
        self.szene.addItem(linie)
        self.szene.addItem(kreis)

    @staticmethod
    def _griff_von(b, px_pro_mm):
        """Drehgriff über dem oberen Rand, auf der Rückenlinie; mindestens Trefferradius plus Lücke darüber."""
        px, py = b["position_mm"]
        abstand = max(GRIFF_ABSTAND_MM, (GRIFF_RADIUS_PX + LUECKE_PX) / px_pro_mm)
        return _drehe((px, py + b["seite_h_mm"] / 2 + b["ueberstand_mm"] + abstand), b["drehung_grad"], (px, py))
