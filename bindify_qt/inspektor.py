"""Inspektor: Einstellungen als Widgets, erzeugt aus den Feld-Metadaten (bindify.einstellungen) und Texten
(bindify.texte). Jedes Feld hat genau ein Widget; die Ansichten blenden Gruppen und Felder ein und aus
("ein Zustand, eine Stelle"). Alle Änderungen laufen über ``Verlauf``.
"""
from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QFontMetrics, QPainter, QPainterPath, QPalette, QPen, QPixmap
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QFormLayout, QFrame, QGridLayout, QLabel, QLineEdit, QMenu,
                               QMessageBox, QPushButton, QScrollArea, QSizePolicy, QStyle, QStyleOptionButton,
                               QStylePainter, QVBoxLayout, QWidget)

from bindify import rezepte as rezepte_modul
from bindify import texte
from bindify.einstellungen import FELDER, GUETE_PIXEL
from buchgeometrie import breitenanteil, buchdicke_mm, cover_dicke_mm, klappen_breite
from bindify_qt import stil
from bindify_qt.widgets import Dialoge, FeldWidget

# Gruppen in Anzeigereihenfolge: (Name, Titel). Die Felder einer Gruppe stehen in der Modellreihenfolge.
GRUPPEN = [("papier", "Papier"), ("cover", "Umschlag"), ("bindung", "Bindung"), ("kamera", "Kamera"),
           ("licht", "Licht"), ("seiten", "Seiten"), ("bild", "Bild"), ("export", "Export"),
           ("stehend.kamera", "Stehend: Kamera"), ("stehend.hauptlicht", "Stehend: Hauptlicht"),
           ("stehend.aufhellung", "Stehend: Aufhellung"), ("stehend.gegenlicht", "Stehend: Gegenlicht"),
           ("stehend", "Stehend: Buch")]

# Modellfelder ohne Eingabe im Inspektor: das Dateiformat wählt der Speichern-Dialog beim Rendern (es bleibt im Modell
# als Vorgabe für den Dialog und im Projekt).
# Tempo und Lüftergrenze stellt der Lüfterregler in der Werkzeugleiste ein.
OHNE_FELD = frozenset({"export.dateiformat", "export.tempo", "export.luefter_grenze"})

# Startwert beim Abschalten von „Auto“: der Wert, den Auto gerade liefert (e: Einstellungen, b: Buch oder None).
# Ohne Buch ein fester Wert; den Kameraabstand rechnet erst Blender aus der Szene.
AUTO_START = {
    "export.pixel": lambda e, b: GUETE_PIXEL[e.export.guete],
    "bild.buchgroesse_pct": lambda e, b: e.bild.buchgroesse,
    "cover.staerke_mm": lambda e, b: cover_dicke_mm(e.cover.material, None),
    "papier.dicke_mm": lambda e, b: round(buchdicke_mm(len(b.pages), e.papier.grammatur), 1)
                                    if hasattr(b, "pages") else 10.0,
    "cover.klappen_breite_mm": lambda e, b: round(klappen_breite(b.page_w_mm)) if hasattr(b, "page_w_mm") else 15.0,
    "stehend.kamera.abstand": lambda e, b: 1.0,
}


def auto_anzeige(pfad, e, b):
    """Wert, den „Auto“ für ``pfad`` gerade liefert, für die Anzeige „Auto (49 mm)“; ``None``, wenn er sich ohne Render
    nicht billig rechnen lässt (Kameraabstand) oder das Buch dafür fehlt (Dicke, Klappenbreite)."""
    if pfad not in AUTO_START or pfad == "stehend.kamera.abstand":
        return None
    if pfad == "papier.dicke_mm" and not hasattr(b, "pages") or pfad == "cover.klappen_breite_mm" and not hasattr(b, "page_w_mm"):
        return None
    if pfad == "cover.klappen_breite_mm":
        return round(klappen_breite(b.page_w_mm), 1)                    # nicht auf ganze mm gerundet wie der Startwert
    return AUTO_START[pfad](e, b)


def gruppe_von(pfad):
    """Gruppenname eines Feldpfads: ``licht.hoehe`` -> ``licht``, ``stehend.hauptlicht.az`` -> ``stehend.hauptlicht``,
    ``stehend.oeffnung`` -> ``stehend``."""
    teile = pfad.split(".")
    if teile[0] == "stehend":
        return "stehend." + teile[1] if len(teile) == 3 else "stehend"
    return teile[0]


class Abschnitt(QWidget):
    """Eine Gruppe wie in den Systemeinstellungen: Titel darüber, darunter eine abgerundete Karte mit den
    Hauptfeldern und - eingeklappt - dem Bereich „Erweitert“."""

    def __init__(self, name, titel):
        super().__init__()
        self.name, self.standard_titel = name, titel
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 8, 0, 0)
        lay.setSpacing(8)
        self.kopf = QLabel(titel)
        self.kopf.setObjectName("Gruppentitel")
        self.kopf.setWordWrap(True)                 # lange Titel der Anordnung umbrechen, statt den Inspektor zu verbreitern
        lay.addWidget(self.kopf)
        self.karte = stil.Karte()
        karte = QVBoxLayout(self.karte)
        karte.setContentsMargins(1, 1, 1, 1)
        karte.setSpacing(0)
        lay.addWidget(self.karte)
        self.haupt = QVBoxLayout()
        self.haupt.setSpacing(0)
        karte.addLayout(self.haupt)
        self.erweitert_knopf = QPushButton("Erweitert")
        self.erweitert_knopf.setObjectName("Aufklappen")
        self.erweitert_knopf.setProperty("zeile", True)
        self.erweitert_knopf.setCheckable(True)
        self.erweitert_knopf.setToolTip("Weitere Einstellungen dieser Gruppe ein- oder ausblenden.")
        self.erweitert_knopf.setCursor(Qt.PointingHandCursor)
        stil.symbol(self.erweitert_knopf, "chevron_rechts", "text2", 12)
        self.erweitert_knopf.toggled.connect(self._umschalten)
        karte.addWidget(self.erweitert_knopf)
        self.erweitert = QWidget()
        self.erweitert_lay = QVBoxLayout(self.erweitert)
        self.erweitert_lay.setContentsMargins(0, 0, 0, 0)
        self.erweitert_lay.setSpacing(0)
        self.erweitert.hide()
        karte.addWidget(self.erweitert)
        self.erweitert_knopf.hide()

    def titel_setzen(self, titel=None):
        self.kopf.setText(titel or self.standard_titel)

    def _umschalten(self, offen):
        stil.symbol(self.erweitert_knopf, "chevron_unten" if offen else "chevron_rechts", "text2", 12)
        self.erweitert.setVisible(offen)

    def feld_hinzufuegen(self, widget, erweitert):
        (self.erweitert_lay if erweitert else self.haupt).addWidget(widget)
        if erweitert:
            self.erweitert_knopf.show()

    def inhalt_hinzufuegen(self, widget):
        self.haupt.addWidget(widget)


# Symbol einer Rezept-Kachel: Schlüsselwort im Namen vor Ansicht
REZEPT_SYMBOLE = (("schwarz", "mond"), ("dunkel", "mond"), ("freisteller", "freisteller"), ("anordnung", "anordnung"),
                  ("weiß", "sonne"), ("hell", "sonne"))
SPALTEN = 2                                            # Kacheln je Zeile im Inspektor
ANSICHT_SYMBOLE = {"stehend": "stehend", "anordnung": "anordnung"}


def rezept_symbol(name, ansicht):
    klein = name.lower()
    for wort, symbol in REZEPT_SYMBOLE:
        if wort in klein:
            return symbol
    return ANSICHT_SYMBOLE.get(ansicht, "boegen")


class RezeptKarte(QPushButton):
    """Kachel eines Presets: Beispielbild (sonst Symbol), Name, darunter der Satz als Tooltip. ``text()`` ist der Name.
    ``eigen``: vom Nutzer angelegt (Marke „Eigen“ oben rechts, Kontextmenü im Inspektor)."""
    HOEHE, BILD_HOEHE = 124, 88                        # Breite richtet sich nach der Spalte; Bild 16:10

    def __init__(self, name, beschreibung, symbol, bild=None, eigen=False):
        super().__init__(name)
        self.beschreibung, self.symbol, self.eigen = beschreibung, symbol, eigen
        datei = stil.RESSOURCEN / "presets" / f"{bild}.png" if bild else None
        self.bild = QPixmap(str(datei)) if datei and datei.is_file() else None
        if self.bild is not None and self.bild.isNull():                  # beschädigte Datei: wie fehlend
            self.bild = None
        self.bild_fehlt = bool(bild) and self.bild is None                # Beispielbild genannt, Datei fehlt (Bundle)
        self.setObjectName("Rezept")
        self.setMinimumWidth(140)
        self.setFixedHeight(self.HOEHE)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(beschreibung)

    def sizeHint(self):                                # QSS (min-height der Knöpfe) überstimmt setFixedHeight
        return QSize(self.minimumWidth(), self.HOEHE)

    minimumSizeHint = sizeHint

    def paintEvent(self, ev):
        p = QStylePainter(self)                                # Fläche und Rahmen zeichnet das QSS (#Rezept)
        opt = QStyleOptionButton()
        self.initStyleOption(opt)
        p.drawControl(QStyle.CE_PushButtonBevel, opt)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        pal = self.palette()
        breite = self.width() - 12
        feld = QRectF(6, 6, breite, self.BILD_HOEHE)
        if self.bild is not None and feld.width() > 0 and feld.height() > 0:
            pfad = QPainterPath()
            pfad.addRoundedRect(feld, 6, 6)
            p.save()
            p.setClipPath(pfad)
            m = min(self.bild.width() / feld.width(), self.bild.height() / feld.height())
            quelle = QRectF(0, 0, feld.width() * m, feld.height() * m)               # Mitte, Seitenverhältnis bleibt
            quelle.moveCenter(QRectF(self.bild.rect()).center())
            p.drawPixmap(feld, self.bild, quelle)
            p.restore()
            p.setPen(QPen(pal.color(QPalette.Mid), 1))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(feld, 6, 6)
        else:
            p.drawPixmap(int(feld.center().x()) - 12, int(feld.center().y()) - 12,
                         stil.pixmap(self.symbol, pal.color(QPalette.Highlight), 24))
        f = p.font()
        if self.eigen:                                         # Marke „Eigen“ oben rechts im Bildfeld
            f.setPixelSize(10)
            f.setWeight(f.Weight.DemiBold)
            p.setFont(f)
            marke = texte.TEXTE_PRESETS["eigen"]
            b = QFontMetrics(f).horizontalAdvance(marke) + 10
            r = QRectF(feld.right() - b - 4, feld.top() + 4, b, 16)
            p.setPen(Qt.NoPen)
            p.setBrush(pal.color(QPalette.Highlight))
            p.drawRoundedRect(r, 8, 8)
            p.setPen(pal.color(QPalette.HighlightedText))
            p.drawText(r, Qt.AlignCenter, marke)
        f.setPixelSize(12)
        f.setWeight(f.Weight.DemiBold)
        p.setFont(f)
        p.setPen(pal.color(QPalette.Text))
        fm = QFontMetrics(f)
        p.drawText(8, self.BILD_HOEHE + 10, breite - 4, self.HOEHE - self.BILD_HOEHE - 12, Qt.AlignVCenter,
                   fm.elidedText(self.text(), Qt.ElideRight, breite - 4))


class Inspektor(QWidget):
    """Rechte Leiste. ``ziel_bogen``: ``None`` schreibt ins ganze Buch; ein Bogenindex schreibt bogenfähige Felder
    als Abweichung dieses Bogens und zeigt dessen wirksame Werte. ``ziehen_beginnen/ziehen_beenden``: Rückrufe für
    Drag-Gesten (Standard: Gruppe im Verlauf)."""
    rezept_angewendet = Signal(object)                             # das angewendete ``Rezept`` (innerhalb der Gruppe)
    ziehen_feld = Signal(str)                                      # Schieber gedrückt (Feldpfad) / losgelassen ("")

    def __init__(self, einst, verlauf, *, dialoge=None, ziehen_beginnen=None, ziehen_beenden=None, seitenmasse=None,
                 buch=None):
        super().__init__()
        self.einst, self.verlauf = einst, verlauf
        self._buch = buch or (lambda: None)                        # () -> Book oder None (Auto-Startwerte)
        self._seitenmasse = seitenmasse or (lambda: None)          # () -> (Breite mm, Höhe mm) einer Seite oder None
        self.dialoge = dialoge or Dialoge()
        self._ziehen_beginnen = ziehen_beginnen or verlauf.gruppe_beginnen
        self._ziehen_beenden = ziehen_beenden or verlauf.gruppe_beenden
        self._ziel_bogen = None
        self._nur_bogen = False                                    # „Nur für diesen Bogen“: Abweichung statt global
        self._versteckt = frozenset()
        self._halten = False                                       # Fehlermeldung beim nächsten Abgleich stehen lassen
        self._format_hinweis_an = True
        self.felder, self.abschnitte, self.rezept_knoepfe = {}, {}, []
        self._rezept_ansichten = []
        self._rezepte_filter = (True, None)                        # letzter Aufruf von rezepte_zeigen (ja, ansicht)
        self.raster_quelle = lambda: None                          # () -> {"spalten", "reihen"} der Anordnung oder None

        aussen = QVBoxLayout(self)
        aussen.setContentsMargins(0, 0, 0, 0)
        self.meldung = QLabel()
        self.meldung.setWordWrap(True)
        self.meldung.setObjectName("Meldung")
        self.meldung.setContentsMargins(16, 8, 16, 0)
        self.meldung.hide()
        aussen.addWidget(self.meldung)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        aussen.addWidget(scroll)
        inhalt = QWidget()
        self._lay = QVBoxLayout(inhalt)
        self._lay.setContentsMargins(12, 4, 12, 16)
        scroll.setWidget(inhalt)

        self.rezept_bereich = QWidget()
        self._lay.addWidget(self.rezept_bereich)
        self._rezepte_laden()
        self._bogen_schalter_bauen()
        for name, titel in GRUPPEN:
            self._abschnitt(name, titel)
        for pfad, meta in FELDER.items():
            if pfad not in OHNE_FELD:
                self._feld_bauen(pfad, meta)
        self._lay.addStretch(1)
        self.setze_ansicht([n for n, _ in GRUPPEN])
        verlauf.bei_aenderung(self.synchronisieren)
        self.synchronisieren()

    # --- Aufbau
    def _abschnitt(self, name, titel, vor_dehnung=False):
        ab = Abschnitt(name, titel)
        self.abschnitte[name] = ab
        self._lay.insertWidget(self._lay.count() - 1, ab) if vor_dehnung else self._lay.addWidget(ab)
        return ab

    def _feld_bauen(self, pfad, meta):
        w = FeldWidget(meta, texte.TEXTE.get(pfad), self.dialoge)
        if pfad in AUTO_START:
            w.auto_start = lambda p=pfad: AUTO_START[p](self._wirksam(), self._buch())
        w.auto_anzeige = lambda p=pfad: auto_anzeige(p, self._wirksam(), self._buch())
        w.wert_geaendert.connect(lambda wert, p=pfad: self._geaendert(p, wert))
        w.ziehen_begonnen.connect(self._ziehen_beginnen)
        w.ziehen_beendet.connect(self._ziehen_beenden)
        w.ziehen_begonnen.connect(lambda p=pfad: self.ziehen_feld.emit(p))
        w.ziehen_beendet.connect(lambda: self.ziehen_feld.emit(""))
        self.felder[pfad] = w
        self.abschnitte[gruppe_von(pfad)].feld_hinzufuegen(w, meta.gruppe == "erweitert")
        if pfad == "bild.format":                                  # Hinweis direkt unter dem Bildformat
            self.format_hinweis = QLabel()
            self.format_hinweis.setObjectName("Hilfetext")
            self.format_hinweis.setWordWrap(True)
            self.format_hinweis.setContentsMargins(16, 0, 16, 8)
            self.format_hinweis.hide()
            self.abschnitte["bild"].inhalt_hinzufuegen(self.format_hinweis)

    def eigene_gruppe(self, name, titel, widget):
        """Gruppe einer Ansicht mit eigenem Widget (Namen in ``Ansicht.inspektor_teile`` nennen)."""
        ab = self._abschnitt(name, titel, vor_dehnung=True)
        ab.inhalt_hinzufuegen(widget)
        ab.hide()
        return ab

    def _rezepte_laden(self):
        """Rezept-Kacheln aus ``bindify.rezepte``: Raster aus Karten mit Beispielbild, darunter „Als Preset speichern“."""
        t = texte.TEXTE_PRESETS
        lay = QVBoxLayout(self.rezept_bereich)
        lay.setContentsMargins(0, 8, 0, 0)
        lay.setSpacing(8)
        titel = QLabel("Presets")
        titel.setObjectName("Gruppentitel")
        lay.addWidget(titel)
        self._raster = QGridLayout()                       # alle Presets sichtbar, zwei Spalten
        self._raster.setContentsMargins(0, 0, 0, 0)
        self._raster.setSpacing(8)
        lay.addLayout(self._raster)
        self.preset_speichern_knopf = QPushButton(t["speichern"])
        self.preset_speichern_knopf.setObjectName("Knopf")
        self.preset_speichern_knopf.setCursor(Qt.PointingHandCursor)
        self.preset_speichern_knopf.setToolTip(t["tipp_speichern"])
        self.preset_speichern_knopf.clicked.connect(self.als_preset_speichern)
        lay.addWidget(self.preset_speichern_knopf)
        self._kacheln_bauen()

    def _kacheln_bauen(self):
        """Kacheln (neu) aus ``rezepte_modul.alle()``: eingebaute, dann eigene; Filter der Ansicht bleibt."""
        for k in self.rezept_knoepfe:
            self._raster.removeWidget(k)
            k.hide()
            k.deleteLater()                                # nie sofort: Löschen läuft im Kontextmenü dieser Kachel
        self.rezept_knoepfe, self._rezept_ansichten = [], []
        modul = rezepte_modul
        for r in modul.alle():
            name = getattr(r, "name", None) or str(r)
            ansicht = getattr(r, "ansicht", None)
            eigen = not getattr(r, "eingebaut", True)
            k = RezeptKarte(name, getattr(r, "beschreibung", "") or "", rezept_symbol(name, ansicht),
                            getattr(r, "bild", None), eigen=eigen)
            k.clicked.connect(lambda _c=False, r=r, n=name: self._rezept(modul, r, n))
            if eigen:                                      # eingebaute: kein Menü, nur lesen
                k.setContextMenuPolicy(Qt.CustomContextMenu)
                k.customContextMenuRequested.connect(lambda pos, k=k, r=r: self._menue_zeigen(k, r, pos))
            self.rezept_knoepfe.append(k)
            self._rezept_ansichten.append(ansicht)
        self.rezepte_zeigen(*self._rezepte_filter)

    # --- Eigene Presets
    def _preset_fragen(self, titel, name="", beschreibung=""):
        """Name und Beschreibung (eine Zeile, optional) abfragen; ``None``: abgebrochen. Modal: Tests ersetzen das."""
        t = texte.TEXTE_PRESETS
        dlg = QDialog(self)
        dlg.setWindowTitle(titel)
        form = QFormLayout(dlg)
        name_feld, besch_feld = QLineEdit(name), QLineEdit(beschreibung)
        besch_feld.setPlaceholderText(t["beschreibung_platzhalter"])
        form.addRow(t["name"], name_feld)
        form.addRow(t["beschreibung"], besch_feld)
        knoepfe = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        knoepfe.accepted.connect(dlg.accept)
        knoepfe.rejected.connect(dlg.reject)
        ok = knoepfe.button(QDialogButtonBox.Ok)
        ok.setEnabled(bool(name.strip()))
        name_feld.textChanged.connect(lambda text: ok.setEnabled(bool(text.strip())))
        form.addRow(knoepfe)
        try:
            return (name_feld.text().strip(), besch_feld.text().strip()) if dlg.exec() else None
        finally:
            dlg.deleteLater()

    def _loeschen_bestaetigen(self, name):
        """Wirklich löschen? Modal: Tests ersetzen das."""
        t = texte.TEXTE_PRESETS
        return QMessageBox.question(self, t["loeschen_titel"], t["loeschen_frage"].format(name=name),
                                    QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes

    def preset_menue(self, rezept):
        """Kontextmenü eines eigenen Presets (ohne ``exec``): Umbenennen, Überschreiben, Löschen."""
        t = texte.TEXTE_PRESETS
        m = QMenu(self)
        for text, tun in ((t["umbenennen"], self._umbenennen), (t["ueberschreiben"], self._ueberschreiben),
                          (None, None), (t["loeschen"], self._loeschen)):
            if text is None:
                m.addSeparator()
            else:
                m.addAction(text).triggered.connect(lambda _c=False, tun=tun: tun(rezept))
        return m

    def _menue_zeigen(self, karte, rezept, pos):
        m = self.preset_menue(rezept)
        m.exec(karte.mapToGlobal(pos))
        m.deleteLater()

    def _preset_aendern(self, tun):
        """Datei der eigenen Presets ändern, Fehler als Meldung, danach Kacheln neu."""
        try:
            tun()
        except (ValueError, KeyError, OSError) as e:
            self._melden(str(e.args[0]) if e.args else str(e))
            return False
        self.meldung.hide()
        self._kacheln_bauen()
        return True

    def als_preset_speichern(self):
        """Aktuelle Einstellungen (des ganzen Buchs) als eigenes Preset der aktiven Ansicht speichern."""
        t = texte.TEXTE_PRESETS
        antwort = self._preset_fragen(t["titel_neu"])
        if not antwort:
            return False
        name, beschreibung = antwort
        if name in {r.name for r in rezepte_modul.eigene()}:       # nie stillschweigend ersetzen
            self._melden(t["gibt_es_schon"].format(name=name))
            return False
        ansicht = self._rezepte_filter[1] or "bögen"
        return self._preset_aendern(lambda: rezepte_modul.eigenes_speichern(
            self.einst, name, ansicht=ansicht, beschreibung=beschreibung,
            anordnung=self.raster_quelle() if ansicht == "anordnung" else None))

    def _umbenennen(self, rezept):
        antwort = self._preset_fragen(texte.TEXTE_PRESETS["titel_umbenennen"], rezept.name, rezept.beschreibung)
        if antwort:
            self._preset_aendern(lambda: rezepte_modul.umbenennen(rezept.name, *antwort))

    def _ueberschreiben(self, rezept):
        self._preset_aendern(lambda: rezepte_modul.eigenes_speichern(
            self.einst, rezept.name, ansicht=rezept.ansicht, beschreibung=rezept.beschreibung,
            anordnung=self.raster_quelle() if rezept.ansicht == "anordnung" else rezept.anordnung))

    def _loeschen(self, rezept):
        if self._loeschen_bestaetigen(rezept.name):
            self._preset_aendern(lambda: rezepte_modul.loeschen(rezept.name))

    def _raster_legen(self, sichtbar):
        """Die sichtbaren Kacheln lückenlos in zwei Spalten legen, die übrigen verstecken."""
        for k in self.rezept_knoepfe:
            self._raster.removeWidget(k)
            k.setVisible(k in sichtbar)
        for i, k in enumerate(sichtbar):
            self._raster.addWidget(k, i // SPALTEN, i % SPALTEN)
        for c in range(SPALTEN):
            self._raster.setColumnStretch(c, 1)

    def _bogen_schalter_bauen(self):
        """Schalter „Nur für diesen Bogen“ (nur mit Ziel-Bogen sichtbar, nach jedem Bogenwechsel aus): ohne ihn gilt jede
        Änderung für das ganze Buch."""
        t = texte.TEXTE_ANSICHTEN["boegen"]
        self.bogen_leiste = QWidget()
        lay = QVBoxLayout(self.bogen_leiste)
        lay.setContentsMargins(0, 8, 0, 0)
        lay.setSpacing(4)
        self.bogen_knopf = QPushButton(t["nur_bogen"])
        self.bogen_knopf.setObjectName("Knopf")
        self.bogen_knopf.setCheckable(True)
        self.bogen_knopf.setCursor(Qt.PointingHandCursor)
        self.bogen_knopf.setToolTip(t["tipp_nur_bogen"])
        self.bogen_knopf.toggled.connect(self._nur_bogen_umschalten)
        self.bogen_hinweis = QLabel()
        self.bogen_hinweis.setObjectName("Hilfetext")
        self.bogen_hinweis.setWordWrap(True)
        lay.addWidget(self.bogen_knopf)
        lay.addWidget(self.bogen_hinweis)
        self._lay.addWidget(self.bogen_leiste)
        self.bogen_leiste.hide()

    def _nur_bogen_umschalten(self, an):
        self._nur_bogen = an
        self._bogen_hinweis()
        self.synchronisieren()

    def _bogen_hinweis(self):
        t = texte.TEXTE_ANSICHTEN["boegen"]
        b = self._ziel_bogen
        self.bogen_hinweis.setText(t["hinweis_bogen"].format(nr=b + 1) if self._nur_bogen and b is not None
                                   else t["hinweis_buch"])

    def _rezept(self, modul, rezept, name):
        """Preset anwenden: seine Werte und (über ``rezept_angewendet``) der Rest der Ansicht sind EIN Rückgängig-Schritt.
        Ein Preset gilt immer fürs ganze Buch: „Nur für diesen Bogen“ geht aus."""
        self.bogen_knopf.setChecked(False)
        self._ziehen_beginnen()
        try:
            try:
                modul.anwenden(self.einst, rezept, self.verlauf)
            except ValueError as e:
                self._melden(str(e))
                return
            self.meldung.hide()
            self.rezept_angewendet.emit(rezept)
        finally:
            self._ziehen_beenden()

    def _melden(self, text):
        self.meldung.setText(text)
        self.meldung.show()
        self._halten = True                                        # der Abgleich danach darf die Meldung nicht löschen
        try:
            self.synchronisieren()
        finally:
            self._halten = False

    # --- Ansicht
    def setze_ansicht(self, gruppen, versteckt=(), titel=None, format_hinweis=True):
        """Nur diese Gruppen zeigen (Namen aus ``GRUPPEN`` und eigene), in der Reihenfolge der Liste (unter den
        Rezepten); ``versteckt``: einzelne Feldpfade ausblenden; ``titel``: ``{gruppe: eigener Titel}``;
        ``format_hinweis``: Hinweis zum Bildformat zeigen (nur sinnvoll, wo ein Buch im Bild steht)."""
        self._versteckt = frozenset(versteckt)
        self._format_hinweis_an = bool(format_hinweis)
        gruppen = list(gruppen)
        titel = titel or {}
        for name, ab in self.abschnitte.items():
            ab.setVisible(name in gruppen)
            ab.titel_setzen(titel.get(name))
        self.meldung.hide()
        self.synchronisieren()
        stelle = self._lay.indexOf(self.bogen_leiste) + 1
        for name in gruppen:
            ab = self.abschnitte.get(name)
            if ab is not None:
                self._lay.removeWidget(ab)
                self._lay.insertWidget(stelle, ab)
                stelle += 1
        for pfad, w in self.felder.items():
            w.setVisible(pfad not in self._versteckt)

    def rezepte_zeigen(self, ja, ansicht=None):
        """Rezept-Kacheln ein-/ausblenden; mit ``ansicht`` ("bögen", "stehend", "anordnung") nur die dieser Ansicht.
        Der Bereich bleibt mit ``ja`` sichtbar, auch ohne Kachel: „Als Preset speichern“ legt das erste an."""
        self._rezepte_filter = (ja, ansicht)
        sichtbar = [k for k, a in zip(self.rezept_knoepfe, self._rezept_ansichten)
                    if ja and (ansicht is None or a in (None, ansicht))]
        self._raster_legen(sichtbar)
        self.rezept_bereich.setVisible(bool(ja))

    @property
    def ziel_bogen(self):
        return self._ziel_bogen

    @ziel_bogen.setter
    def ziel_bogen(self, bogen):
        if bogen != self._ziel_bogen:
            self.bogen_knopf.setChecked(False)                     # Bogenwechsel: nie versehentlich im Bogen-Modus bleiben
            self.meldung.hide()                                    # eine alte Fehlermeldung gehört zum alten Bogen
        self._ziel_bogen = bogen
        self.bogen_leiste.setVisible(bogen is not None)
        self._bogen_hinweis()
        self.synchronisieren()

    # --- Verlauf <-> Widgets
    def _geaendert(self, pfad, wert):
        meta = FELDER[pfad]
        b = self._ziel_bogen
        nur = meta.pro_bogen and b is not None and self._nur_bogen
        frei = b if (not nur and b is not None and pfad in self.einst.abweichungen.get(b, {})) else None
        try:
            self.verlauf.aendern(pfad, wert, gruppe=pfad, bogen=b if nur else None, frei_bogen=frei)
        except ValueError as e:
            self._melden(str(e))
            return
        self.meldung.hide()

    def _wirksam(self):
        return self.einst if self._ziel_bogen is None else self.einst.fuer_bogen(self._ziel_bogen)

    def synchronisieren(self):
        """Werte, Sperren (mit Grund) und Markierungen aller Widgets aus dem Modell setzen. Ändert das Modell nicht."""
        b = self._ziel_bogen
        if not self._halten:
            self.meldung.hide()                                            # Undo, Projekt, Bogen- oder Ansichtswechsel
        wirksam = self._wirksam()                                          # einmal berechnen, nicht je Feld
        abw = self.einst.abweichungen.get(b, {}) if b is not None else {}
        nur_bogen = b is not None and self._nur_bogen
        for pfad, w in self.felder.items():
            meta = FELDER[pfad]
            w.setze_wert(wirksam.get(pfad))
            grund = meta.sperre(wirksam, b or 0) if meta.sperre else None
            w.setze_gesperrt(texte.SPGRUENDE[grund] if grund else None)
            w.setze_abweichend(pfad in abw)
            w.setze_nur_global(nur_bogen and not meta.pro_bogen)           # gilt trotz „Nur für diesen Bogen“ fürs Buch
        self._format_hinweis(wirksam)

    def _format_hinweis(self, wirksam):
        """Zeigt, wenn ein festes Bildformat das Buch deutlich kleiner macht als „Buchgröße im Bild“ (Repro)."""
        masse = self._seitenmasse()
        text = ""
        if self._format_hinweis_an and masse and wirksam.bild.look == "repro":
            soll = wirksam.bild.buchgroesse
            ist = breitenanteil(wirksam.bild.format, soll, masse[0], masse[1], wirksam.seiten.ueberstand_mm) * 100
            if soll - ist > texte.FORMAT_HINWEIS_SCHWELLE * 100:
                text = texte.FORMAT_HINWEIS.format(ist=round(ist), soll=soll)
        self.format_hinweis.setText(text)
        self.format_hinweis.setVisible(bool(text))
