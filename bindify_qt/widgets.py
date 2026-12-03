"""Gemeinsame Bausteine der Qt-Oberfläche: Feld-Widgets, Dialog-Nahtstelle, Drop-Fläche und die Basisklasse
``Ansicht``, an der sich Bögen, Stehend und Anordnung ins Hauptfenster einhängen (Beschreibung: ``Ansicht``).
"""
import os
import subprocess
import sys

from PySide6.QtCore import Qt, QStandardPaths, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QPainter
from PySide6.QtWidgets import (QAbstractSpinBox, QButtonGroup, QCheckBox, QColorDialog, QComboBox, QDialog,
                               QDoubleSpinBox, QFileDialog, QFormLayout, QHBoxLayout, QLabel, QMessageBox, QPushButton,
                               QRadioButton, QSizePolicy, QSlider, QSpinBox, QVBoxLayout, QWidget)
from PIL import Image

from bindify_qt import stil

from bindify import boegen, kodierung
from bindify.buch import BILD_ENDUNGEN
from bindify.konstanten import ENDUNG_FORMAT, EXPORT_FORMATE
from bindify.texte import (DATEINAME_BOGEN, PIXEL_VORSCHLAG, PIXEL_VORSCHLAG_TIPP, RENDERN_TEXTE, WERTNAMEN,
                           WERTNAMEN_FELD)

ENDUNGEN = dict(EXPORT_FORMATE)                     # Dateiformat -> Endung
MIT_GROESSE = ("JPEG", "PDF")                       # Dateiarten mit Zielgröße in MB
MIT_VERLUSTFREI = ("PDF", "WebP")                   # Dateiarten mit Option „Verlustfrei“ im Druck-Modus
GROESSE_TEXTE = {
    "digital": ("Digitale Präsentation", "kleine Datei, scharfe Schrift (4:4:4)"),
    "druck": ("Druck / Archiv", f"Dateigröße egal, mind. {kodierung.DRUCK_MIN_PIXEL} px, 4:4:4"),
}


def ziel_mit_format(pfad, filter_format, formate):
    """(Pfad, Dateiformat) aus der Eingabe im Speichern-Dialog: Eine getippte Endung eines erlaubten Formats gewinnt
    über den gewählten Dateityp (``bild.jpg`` → JPEG); sonst (keine oder fremde Endung) kommt die des Dateityps dazu."""
    fmt = ENDUNG_FORMAT.get(os.path.splitext(pfad)[1].lower())
    if fmt in formate:
        return pfad, fmt
    return pfad + ENDUNGEN[filter_format], filter_format


def ziel_bezug(fmt, art):
    """Worauf sich die Zielgröße bezieht: ``art`` "buch", "markierte" oder ein einzelnes Bild ("bogen")."""
    if art == "buch":
        return "für die ganze PDF" if fmt == "PDF" else "je Bild"
    if art == "markierte":
        return "je PDF (eine je Bogen)" if fmt == "PDF" else "je Bild"
    return "für die PDF" if fmt == "PDF" else "für das Bild"


class ExportDialog(QDialog):
    """Kleines Fenster vor dem Speichern: Dateiart und Verwendung (Digitale Präsentation vs. Druck / Archiv).
    ``wahl()`` = (Format, Modus, Ziel-MB) mit Modus in ("digital", "ziel", "druck", "druck_verlustfrei").
    ``pixel_vorschlag(format, ziel_mb)`` -> (eingestellte Pixel, vorgeschlagene lange Kante oder None): mit Zielgröße
    bietet das Fenster an, mit weniger Pixeln zu rendern (``pixel_kappe()``); ``pixel_anpassen``: Häkchen vorgewählt."""

    def __init__(self, parent, formate, standard, groesse, ziel_mb, art, dpi_info=None, pixel_vorschlag=None,
                 pixel_anpassen=True):
        super().__init__(parent)
        self.setWindowTitle("Exportieren")
        self.setModal(True)
        self.art = art
        self.dpi_info = dpi_info
        self.pixel_vorschlag = pixel_vorschlag
        self._kante = None                                 # aktueller Vorschlag (lange Kante) oder None
        groesse = kodierung.normalisiere_groesse(groesse)
        ist_druck = groesse in ("druck", "druck_verlustfrei")
        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignRight)
        reihe = QHBoxLayout()
        self.format_gruppe = QButtonGroup(self)
        self.format_knoepfe = {}
        for f in formate:
            k = QRadioButton(f)
            k.setChecked(f == standard)
            self.format_gruppe.addButton(k)
            self.format_knoepfe[f] = k
            reihe.addWidget(k)
            k.toggled.connect(self._aktualisieren)
        reihe.addStretch(1)
        form.addRow("Dateiart:", reihe)

        self.groesse_widget = QWidget()
        spalte = QVBoxLayout(self.groesse_widget)
        spalte.setContentsMargins(0, 0, 0, 0)
        spalte.setSpacing(4)
        self.groesse_gruppe = QButtonGroup(self)
        self.groesse_knoepfe = {}
        for g in kodierung.GROESSEN:
            name, hinweis = GROESSE_TEXTE[g]
            zeile = QHBoxLayout()
            k = QRadioButton(name)
            k.setChecked((g == "druck") if ist_druck else (g == "digital"))
            k.toggled.connect(self._aktualisieren)
            self.groesse_gruppe.addButton(k)
            self.groesse_knoepfe[g] = k
            zeile.addWidget(k)
            h = QLabel(hinweis)
            h.setObjectName("Hinweis")
            zeile.addWidget(h)
            zeile.addStretch(1)
            spalte.addLayout(zeile)
            if g == "digital":
                self.ziel_zeile_widget = QWidget()
                zlay = QHBoxLayout(self.ziel_zeile_widget)
                zlay.setContentsMargins(22, 0, 0, 4)
                self.ziel_check = QCheckBox("Zielgröße begrenzen:")
                self.ziel_check.setChecked(groesse == "ziel")
                self.ziel_check.toggled.connect(self._aktualisieren)
                self.ziel_feld = QDoubleSpinBox()
                self.ziel_feld.setRange(0.1, 1000.0)
                self.ziel_feld.setDecimals(1)
                self.ziel_feld.setSingleStep(0.5)
                self.ziel_feld.setSuffix(" MB")
                self.ziel_feld.setValue(float(ziel_mb or kodierung.STANDARD_ZIEL_MB))
                self.bezug_label = QLabel()
                self.bezug_label.setObjectName("Hinweis")
                zlay.addWidget(self.ziel_check)
                zlay.addWidget(self.ziel_feld)
                zlay.addWidget(self.bezug_label)
                zlay.addStretch(1)
                spalte.addWidget(self.ziel_zeile_widget)
                self.ziel_feld.valueChanged.connect(self._aktualisieren)
                self.pixel_zeile_widget = QWidget()
                play = QHBoxLayout(self.pixel_zeile_widget)
                play.setContentsMargins(44, 0, 0, 4)
                self.pixel_check = QCheckBox()
                self.pixel_check.setChecked(bool(pixel_anpassen))
                self.pixel_check.setToolTip(PIXEL_VORSCHLAG_TIPP)
                self.pixel_check.toggled.connect(self._aktualisieren)
                play.addWidget(self.pixel_check)
                play.addStretch(1)
                spalte.addWidget(self.pixel_zeile_widget)
            elif g == "druck":
                self.verlustfrei_zeile_widget = QWidget()
                vlay = QHBoxLayout(self.verlustfrei_zeile_widget)
                vlay.setContentsMargins(22, 0, 0, 0)
                self.verlustfrei_check = QCheckBox("Verlustfrei (sehr groß, null Artefakte)")
                self.verlustfrei_check.setChecked(groesse == "druck_verlustfrei")
                self.verlustfrei_check.toggled.connect(self._aktualisieren)
                vlay.addWidget(self.verlustfrei_check)
                vlay.addStretch(1)
                spalte.addWidget(self.verlustfrei_zeile_widget)
        self.groesse_titel = QLabel("Verwendung:")
        form.addRow(self.groesse_titel, self.groesse_widget)

        self.dpi_titel = QLabel("Auflösung:")
        self.dpi_label = QLabel()
        self.dpi_label.setObjectName("Hinweis")
        form.addRow(self.dpi_titel, self.dpi_label)

        self.abbrechen_knopf = QPushButton("Abbrechen")
        self.weiter_knopf = QPushButton("Weiter …")
        self.weiter_knopf.setDefault(True)
        self.abbrechen_knopf.clicked.connect(self.reject)
        self.weiter_knopf.clicked.connect(self.accept)
        knoepfe = QHBoxLayout()
        knoepfe.addStretch(1)
        knoepfe.addWidget(self.abbrechen_knopf)
        knoepfe.addWidget(self.weiter_knopf)
        lay = QVBoxLayout(self)
        lay.addLayout(form)
        lay.addLayout(knoepfe)
        self._aktualisieren()

    def format(self):
        return next(f for f, k in self.format_knoepfe.items() if k.isChecked())

    def _basis_modus(self):
        return "druck" if self.groesse_knoepfe["druck"].isChecked() else "digital"

    def groesse(self):
        basis = self._basis_modus()
        if basis == "druck":
            if self.format() in MIT_VERLUSTFREI and self.verlustfrei_check.isChecked():
                return "druck_verlustfrei"
            return "druck"
        if self.format() in MIT_GROESSE and self.ziel_check.isChecked():
            return "ziel"
        return "digital"

    def _aktualisieren(self, *_):
        if not any(k.isChecked() for k in self.format_knoepfe.values()):
            return                                         # Umschalten: kurz ist keiner gewählt
        fmt = self.format()
        basis = self._basis_modus()
        mit_ziel = fmt in MIT_GROESSE
        self.ziel_zeile_widget.setVisible(mit_ziel)
        self.ziel_check.setEnabled(basis == "digital" and mit_ziel)
        self.ziel_feld.setEnabled(basis == "digital" and mit_ziel and self.ziel_check.isChecked())
        self.bezug_label.setText(ziel_bezug(fmt, self.art))
        self._kante, px = None, None
        if callable(self.pixel_vorschlag) and self.groesse() == "ziel":
            px, self._kante = self.pixel_vorschlag(fmt, self.ziel_feld.value())
        self.pixel_zeile_widget.setVisible(bool(self._kante))
        if self._kante:
            self.pixel_check.setText(PIXEL_VORSCHLAG.format(
                kante=self._kante, px=px, spart=round(100 * kodierung.zeitersparnis(px, self._kante))))
        mit_vf = fmt in MIT_VERLUSTFREI
        self.verlustfrei_zeile_widget.setVisible(mit_vf)
        self.verlustfrei_check.setEnabled(basis == "druck" and mit_vf)
        dpi_text = ""
        if callable(self.dpi_info):
            kappe = self.pixel_kappe()
            dpi_text = (self.dpi_info(self.groesse(), kappe) if kappe else self.dpi_info(self.groesse())) or ""
        elif isinstance(self.dpi_info, dict):
            dpi_text = self.dpi_info.get(basis, "")
        self.dpi_titel.setVisible(bool(dpi_text))
        self.dpi_label.setVisible(bool(dpi_text))
        self.dpi_label.setText(dpi_text)

    def wahl(self):
        return self.format(), self.groesse(), self.ziel_feld.value()

    def pixel_kappe(self):
        """Lange Kante, mit der dieser Export rendern soll (Vorschlag angenommen), sonst None."""
        return self._kante if self._kante and self.pixel_check.isChecked() else None


def wertname(pfad, wert):
    return WERTNAMEN_FELD.get(pfad, {}).get(wert) or WERTNAMEN.get(wert) or str(wert)


def _lokale_pfade(mime, endungen):
    return [os.path.normpath(u.toLocalFile()) for u in mime.urls()
            if u.isLocalFile() and u.toLocalFile().lower().endswith(endungen)]


PROJEKT_ENDUNGEN = (".bindify", ".bindify.json")
BUCH_ENDUNGEN = (".pdf",) + BILD_ENDUNGEN
DATEI_FILTER = "PDF oder Bilder (*.pdf *.png *.jpg *.jpeg *.tif *.tiff)"


def datei_pfade(mime):
    """Alle lokalen Dateien aus Drop-Daten außer Projektdateien (Systemschreibweise). Was davon kein PDF oder Bild ist,
    meldet ``buch.quellen`` beim Öffnen."""
    return [p for p in _lokale_pfade(mime, "") if not p.lower().endswith(PROJEKT_ENDUNGEN)]


def oeffnbar(mime):
    """Liegt ein PDF oder Bild in den Drop-Daten? (Sonst nimmt die Fläche den Drop nicht an.)"""
    return bool(_lokale_pfade(mime, BUCH_ENDUNGEN))


def projekt_pfade(mime):
    """Lokale Projektdateien (``*.bindify``, alte Anordnung ``*.bindify.json``) aus Drop-Daten."""
    return _lokale_pfade(mime, PROJEKT_ENDUNGEN)


def doppelseite(buch, i, dpi):
    """PDF-Doppelseite von Bogen ``i`` als PIL-Bild (links und rechts nebeneinander auf Weiß); Bogen 1 = Cover rechts, letzter = Rückseite links."""
    return nebeneinander(*boegen.bilder(buch, i, dpi))


def nebeneinander(links, rechts):
    """Zwei Seitenbilder als eine Doppelseite auf Weiß."""
    bild = Image.new("RGB", (links.width + rechts.width, max(links.height, rechts.height)), "white")
    bild.paste(links, (0, 0))
    bild.paste(rechts, (links.width, 0))
    return bild


class DropFlaeche(QLabel):
    """Nimmt PDFs und Bilder per Drag & Drop an. ``pdfs_abgelegt(pfade)``: alle abgelegten Dateien auf einmal
    (``buch.quellen`` macht daraus Bücher und meldet Unpassendes)."""
    pdfs_abgelegt = Signal(list)
    geklickt = Signal()

    def __init__(self, text="PDF hier ablegen"):
        super().__init__(text)
        self.setObjectName("DropFlaeche")
        self.setAlignment(Qt.AlignCenter)
        self.setAcceptDrops(True)
        self.setMinimumWidth(160)
        self.setCursor(Qt.PointingHandCursor)
        self.setContentsMargins(0, 72, 0, 0)               # Platz für das Symbol über dem Text
        self._gedrueckt = False                            # Klick zählt nur, wenn er auf der Fläche beginnt und endet

    def paintEvent(self, ev):
        super().paintEvent(ev)
        p = QPainter(self)
        ich = self.contentsRect()
        pm = stil.pixmap("pdf", self.palette().color(self.palette().ColorRole.PlaceholderText), 40)
        p.drawPixmap(self.rect().center().x() - 20, ich.center().y() - 56, pm)

    def mousePressEvent(self, ev):
        self._gedrueckt = ev.button() == Qt.LeftButton

    def mouseReleaseEvent(self, ev):
        gedrueckt, self._gedrueckt = self._gedrueckt, False
        if gedrueckt and ev.button() == Qt.LeftButton and self.rect().contains(ev.position().toPoint()):
            self.geklickt.emit()

    def _ziehen_zeigen(self, an):
        stil.eigenschaft(self, "ziehen", an)               # QSS: farbiger Rahmen, solange etwas darüber schwebt

    def dragEnterEvent(self, ev):
        ok = oeffnbar(ev.mimeData())
        ev.setAccepted(ok)
        self._ziehen_zeigen(ok)

    def dragLeaveEvent(self, ev):
        self._ziehen_zeigen(False)

    def dropEvent(self, ev):
        self._ziehen_zeigen(False)
        pfade = datei_pfade(ev.mimeData()) if oeffnbar(ev.mimeData()) else []
        ev.setAccepted(bool(pfade))
        if pfade:
            self.pdfs_abgelegt.emit(pfade)


def schreibtisch():
    """Startordner beim ersten Öffnen: der Schreibtisch (auch ein umgeleiteter, z. B. OneDrive), sonst der Home-Ordner."""
    desktop = QStandardPaths.writableLocation(QStandardPaths.DesktopLocation)
    if desktop and os.path.isdir(desktop):
        return desktop
    home = os.path.expanduser("~")
    desktop = os.path.join(home, "Desktop")
    return desktop if os.path.isdir(desktop) else home


class Dialoge:
    """Alle modalen Dialoge und Systemaufrufe an einer Stelle. Tests und Ansichten ersetzen sie
    (``Hauptfenster(dialoge=...)``): modale Dialoge hängen offscreen, „Im Finder zeigen“ raubt den Fokus.
    ``startordner``: Startordner der Dateidialoge (Ordner des geladenen PDFs, danach der zuletzt gewählte)."""
    startordner = ""

    def _start(self):
        """Startordner: leer hieße „aktuelles Verzeichnis“, in einer macOS-App also `/`."""
        return self.startordner or schreibtisch()

    def _gewaehlt(self, pfad, ist_ordner=False):
        if pfad:
            self.startordner = pfad if ist_ordner else os.path.dirname(pfad)
        return pfad or None

    @staticmethod
    def _speichern_dialog(parent, titel, start, filter_, endung):
        """Speichern-Dialog mit festem Suffix: Der Dialog hängt ihn selbst an und fragt erst danach nach dem Überschreiben."""
        dlg = QFileDialog(parent, titel, start, filter_)
        dlg.setAcceptMode(QFileDialog.AcceptSave)
        dlg.setFileMode(QFileDialog.AnyFile)
        dlg.setDefaultSuffix(endung.lstrip("."))
        if not dlg.exec():
            return ""
        pfad = dlg.selectedFiles()[0]
        return pfad if pfad.lower().endswith(endung) else pfad + endung

    def dateien_oeffnen(self, parent):
        """PDFs oder Bilder wählen (mehrere erlaubt); Liste der Pfade, leer bei Abbruch."""
        pfade = QFileDialog.getOpenFileNames(parent, "PDF oder Bilder öffnen", self._start(), DATEI_FILTER)[0]
        if pfade:
            self._gewaehlt(pfade[0])
        return list(pfade)

    def projekt_oeffnen(self, parent):
        return self._gewaehlt(QFileDialog.getOpenFileName(parent, "Projekt öffnen", self._start(),
                                                          "Bindify-Projekt (*.bindify *.bindify.json)")[0])

    def projekt_speichern(self, parent, vorschlag):
        """``vorschlag`` ohne Ordner („Projekt.bindify“) startet im Startordner, nicht im Arbeitsverzeichnis (``/``)."""
        return self._gewaehlt(self._speichern_dialog(parent, "Projekt speichern", os.path.join(self._start(), vorschlag),
                                                     "Bindify-Projekt (*.bindify)", ".bindify"))

    def export_waehlen(self, parent, formate, standard, groesse, ziel_mb, art, dpi_info=None, pixel_vorschlag=None,
                       pixel_anpassen=True):
        """Fenster „Exportieren“: Dateiart (``formate``, ``standard`` vorgewählt) und Verwendung. (Format, Modus, Ziel-MB)
        oder None (Abbrechen); mit ``pixel_vorschlag`` dazu (Pixel-Kappe oder None, Häkchen „weniger Pixel“)."""
        dlg = ExportDialog(parent, formate, standard, groesse, ziel_mb, art, dpi_info=dpi_info,
                           pixel_vorschlag=pixel_vorschlag, pixel_anpassen=pixel_anpassen)
        if not dlg.exec():
            return None
        if pixel_vorschlag is None:
            return dlg.wahl()
        return dlg.wahl() + (dlg.pixel_kappe(), dlg.pixel_check.isChecked())

    def ziel_datei(self, parent, vorschlag, formate, standard):
        """Ort und Name wählen (ohne Liste der Dateitypen): Endung des gewählten Formats ``standard``; ``vorschlag`` ohne
        Endung. Eine getippte Endung eines der ``formate`` gewinnt (``ziel_mit_format``). Pfad mit Endung oder None."""
        dlg = QFileDialog(parent, "Rendern und speichern", os.path.join(self._start(), vorschlag + ENDUNGEN[standard]))
        dlg.setAcceptMode(QFileDialog.AcceptSave)
        dlg.setFileMode(QFileDialog.AnyFile)
        dlg.setDefaultSuffix(ENDUNGEN[standard].lstrip("."))       # der Dialog fragt dann mit Endung nach Überschreiben
        if not dlg.exec():
            return None
        pfad, _ = ziel_mit_format(dlg.selectedFiles()[0], standard, formate)
        return self._gewaehlt(pfad)

    def farbe(self, parent, aktuell):
        c = QColorDialog.getColor(QColor(aktuell), parent)
        return c.name() if c.isValid() else None

    def bild(self, parent):
        return self._gewaehlt(QFileDialog.getOpenFileName(parent, "Bild wählen", self._start(),
                                                          "Bilder (*.png *.jpg *.jpeg *.tif *.tiff)")[0])

    def beenden_bestaetigen(self, parent):
        """Ein Export läuft noch: wirklich beenden (bricht ihn ab)? ``True`` = beenden."""
        antwort = QMessageBox.question(parent, "Bindify beenden?",
                                       "Es läuft noch ein Export. Beenden bricht ihn ab.\n\nTrotzdem beenden?",
                                       QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        return antwort == QMessageBox.Yes

    def oeffnen(self, pfad):
        """Datei oder Ordner mit dem Standardprogramm des Systems öffnen."""
        QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.abspath(pfad)))

    def zeige_im_dateimanager(self, pfad):
        pfad = os.path.abspath(pfad)
        ordner = pfad if os.path.isdir(pfad) else os.path.dirname(pfad)
        try:
            if sys.platform == "darwin":
                subprocess.Popen(["open", "-R", pfad])
            elif sys.platform.startswith("win"):
                subprocess.Popen(["explorer", f"/select,{os.path.normpath(pfad)}"])    # ein Argument, ohne Leerzeichen
            else:
                QDesktopServices.openUrl(QUrl.fromLocalFile(ordner))
        except OSError:
            QDesktopServices.openUrl(QUrl.fromLocalFile(ordner))


class _NurMitFokus:
    """Mausrad ändert ein Bedienelement nur, wenn es den Fokus hat; sonst rollt es die Leiste weiter (MED-33).
    Der Fokus kommt per Klick oder Tab, nicht per Rad."""

    def wheelEvent(self, ev):
        if self.hasFocus():
            super().wheelEvent(ev)
        else:
            ev.ignore()                                    # geht an die Scroll-Fläche


def _radsicher(widget):
    widget.setFocusPolicy(Qt.StrongFocus)
    return widget


class RadSlider(_NurMitFokus, QSlider):
    def __init__(self, *a):
        super().__init__(*a)
        _radsicher(self)


class RadSpinBox(_NurMitFokus, QSpinBox):
    def __init__(self, *a):
        super().__init__(*a)
        _radsicher(self)


class RadDoubleSpinBox(_NurMitFokus, QDoubleSpinBox):
    def __init__(self, *a):
        super().__init__(*a)
        _radsicher(self)


class RadComboBox(_NurMitFokus, QComboBox):
    def __init__(self, *a):
        super().__init__(*a)
        _radsicher(self)
        self.setInsertPolicy(QComboBox.NoInsert)           # getippte Werte nie als neuen Eintrag aufnehmen


def _nachkommastellen(schritt):
    s = f"{schritt:.6f}".rstrip("0")
    return len(s.split(".")[1]) if "." in s else 0


class FeldWidget(QWidget):
    """Ein Einstellungsfeld, gebaut aus ``Meta`` (Art, Bereich, Einheit) und ``Feldtext``. Gestaltet wie eine Zeile
    der Systemeinstellungen: Beschriftung links, Bedienelement rechts; Schieber unter der Kopfzeile.

    Signale: ``wert_geaendert(wert)`` (Python-Wert, ``None`` = Auto), ``ziehen_begonnen/ziehen_beendet``
    (Schieber gedrückt/losgelassen: ein Drag = ein Rückgängig-Schritt). ``setze_wert`` meldet nichts."""
    wert_geaendert = Signal(object)
    ziehen_begonnen = Signal()
    ziehen_beendet = Signal()

    def __init__(self, meta, feldtext, dialoge, parent=None):
        super().__init__(parent)
        self.setProperty("zeile", True)                        # Karte zeichnet Trennlinien über Zeilen
        self.meta, self.pfad, self.dialoge, self.feldtext = meta, meta.pfad, dialoge, feldtext
        self.abweichend = False
        self.nur_global = False
        self.auto_start = None             # Rückruf: Wert, bei dem „Auto“ abgeschaltet beginnt
        self.auto_anzeige = None           # Rückruf: Wert, den Auto gerade liefert (oder None): „Auto (49 mm)“
        self._grund = None
        self._beschriftung = feldtext.beschriftung if feldtext else meta.pfad
        self.eingabe = self.regler = self.feld = self.auto = self.waehlen = self.entfernen = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 8, 16, 8)
        lay.setSpacing(0)
        self.label = QLabel()
        self.label.setWordWrap(True)
        self.label.setMinimumWidth(40)
        self.label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.eingaben = QWidget()                              # alles, was sich sperren lässt (samt Beschriftung)
        innen = QVBoxLayout(self.eingaben)
        innen.setContentsMargins(0, 0, 0, 0)
        innen.setSpacing(2)
        getattr(self, "_baue_" + meta.art)(innen)
        lay.addWidget(self.eingaben)
        self.hinweis = QLabel()
        self.hinweis.setObjectName("Hilfetext")
        self.hinweis.setWordWrap(True)
        self.hinweis.setContentsMargins(0, 4, 0, 0)
        self.hinweis.hide()
        lay.addWidget(self.hinweis)
        self._beschriften()
        if feldtext:
            self.setToolTip(feldtext.tooltip)

    def _kopf(self, *rechts):
        """Kopfzeile: Beschriftung links (dehnt sich), ``rechts`` die Bedienelemente."""
        zeile = QHBoxLayout()
        zeile.setSpacing(8)
        zeile.addWidget(self.label, 1)
        for w in rechts:
            zeile.addWidget(w, 0, Qt.AlignRight | Qt.AlignVCenter)
        return zeile

    # --- Aufbau je Art
    def _baue_zahl(self, lay):
        m = self.meta
        ganz = m.art == "ganzzahl"
        self.regler = RadSlider(Qt.Horizontal, self)             # ohne ``meta.regler`` unsichtbar mitgeführt (Zahlenfeld only)
        self.regler.setRange(0, max(1, round((m.max - m.min) / m.schritt)))
        if ganz:
            self.feld = RadSpinBox()
            self.feld.setRange(int(m.min), int(m.max))
            self.feld.setSingleStep(max(1, int(m.schritt)))
        else:
            self.feld = RadDoubleSpinBox()
            self.feld.setDecimals(_nachkommastellen(m.schritt))
            self.feld.setRange(m.min, m.max)
            self.feld.setSingleStep(m.schritt)
        self.feld.setKeyboardTracking(False)
        self.feld.setButtonSymbols(QAbstractSpinBox.NoButtons)
        self.feld.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        if m.einheit:
            (self.feld.setPrefix if m.einheit.endswith("/") else self.feld.setSuffix)(
                m.einheit if m.einheit.endswith("/") else " " + m.einheit)
        rechts = [self.feld]
        self._letzter = None                               # letzter Wert ohne Auto (Rückfall beim Abschalten von Auto)
        if m.auto:
            self.auto = stil.Toggle("Auto")
            self.auto.toggled.connect(self._auto_umgeschaltet)
            rechts.insert(0, self.auto)
        lay.addLayout(self._kopf(*rechts))
        if m.regler:
            lay.addWidget(self.regler)
        else:
            self.regler.hide()
        end = self.feldtext.endbeschriftung if self.feldtext else None
        if end:
            ez = QHBoxLayout()
            ez.setContentsMargins(8, 0, 8, 0)
            for k, t in enumerate(end):
                l = QLabel(t)
                l.setObjectName("Hilfetext")
                ez.addWidget(l, 0, Qt.AlignLeft if k == 0 else Qt.AlignRight)
            lay.addLayout(ez)
        self.regler.sliderPressed.connect(self.ziehen_begonnen)
        self.regler.sliderReleased.connect(self.ziehen_beendet)
        self.regler.valueChanged.connect(self._regler_bewegt)
        self.feld.valueChanged.connect(self._feld_geaendert)

    _baue_ganzzahl = _baue_zahl

    def _regler_wert(self, idx):
        m = self.meta
        w = m.min + idx * m.schritt
        return int(round(w)) if m.art == "ganzzahl" else round(w, _nachkommastellen(m.schritt) + 1)

    def _regler_bewegt(self, idx):
        wert = self._regler_wert(idx)
        self._letzter = wert
        self.feld.blockSignals(True)
        self.feld.setValue(wert)
        self.feld.blockSignals(False)
        self.wert_geaendert.emit(wert)

    def _feld_geaendert(self, wert):
        self._letzter = wert
        self.regler.blockSignals(True)
        self.regler.setValue(round((wert - self.meta.min) / self.meta.schritt))
        self.regler.blockSignals(False)
        self.wert_geaendert.emit(wert)

    def _zahl_setzen(self, wert):
        """Anzeige von Feld und Regler auf ``wert`` setzen, ohne Signale."""
        for w in (self.regler, self.feld):
            w.blockSignals(True)
        self.feld.setValue(wert)
        self.regler.setValue(round((self.feld.value() - self.meta.min) / self.meta.schritt))
        for w in (self.regler, self.feld):
            w.blockSignals(False)

    def _auto_text(self, an):
        """„Auto“ steht im Zahlenfeld nur, solange Auto an ist (Wert = Minimum); sonst wäre auch ein echter Minimalwert
        „Auto“. Kennt ``auto_anzeige`` den Wert, den Auto liefert, steht er dahinter: „Auto (49 mm)“."""
        text = ""
        if an:
            text = "Auto"
            wert = self.auto_anzeige() if self.auto_anzeige else None
            if wert is not None:
                zahl = f"{round(float(wert), 1):g}".replace(".", self.feld.locale().decimalPoint())
                text += f" ({zahl} {self.meta.einheit})" if self.meta.einheit else f" ({zahl})"
        self.feld.setSpecialValueText(text)

    def _auto_umgeschaltet(self, an):
        self.regler.setEnabled(not an)
        self.feld.setEnabled(not an)
        self._auto_text(an)
        if an:
            self._zahl_setzen(self.meta.min)               # Minimum zeigt „Auto“ (specialValueText)
        else:
            start = self.auto_start() if self.auto_start else None
            if start is None:
                start = self._letzter
            if start is not None:
                self._zahl_setzen(start)
                self._letzter = start
            elif self.feld.value() == self.feld.minimum():
                self._zahl_setzen(self.meta.min)
        self.wert_geaendert.emit(None if an else self.feld.value())

    def _auswahlfeld(self, lay, *vor):
        self.eingabe.setMinimumWidth(120)
        self.eingabe.setMaximumWidth(190)
        lay.addLayout(self._kopf(*vor, self.eingabe))

    def _baue_auswahl(self, lay):
        self.eingabe = RadComboBox()
        if self.meta.auto:
            self.eingabe.addItem("Auto", None)
        for v in self.meta.werte:
            self.eingabe.addItem(wertname(self.pfad, v), v)
        self.eingabe.currentIndexChanged.connect(lambda _i: self.wert_geaendert.emit(self.eingabe.currentData()))
        self._auswahlfeld(lay)

    def _baue_text(self, lay):
        self.eingabe = RadComboBox()
        self.eingabe.setEditable(True)
        self.eingabe.addItems([wertname(self.pfad, v) for v in self.meta.werte])     # „Auto“ statt auto
        self.eingabe.lineEdit().editingFinished.connect(lambda: self.wert_geaendert.emit(self.eingabe.currentText()))
        self.eingabe.activated.connect(lambda _i: self.wert_geaendert.emit(self.eingabe.currentText()))
        self._auswahlfeld(lay)

    def _baue_schalter(self, lay):
        self.eingabe = stil.Toggle()                           # Text (Beschriftung) steht im Toggle selbst
        self.eingabe.toggled.connect(lambda an: self.wert_geaendert.emit(an))
        lay.addWidget(self.eingabe)

    def _baue_farbe(self, lay):
        self.eingabe = QPushButton()
        self.eingabe.setMinimumWidth(96)
        self.eingabe.clicked.connect(self._farbe_waehlen)
        lay.addLayout(self._kopf(self.eingabe))

    def _farbe_waehlen(self):
        neu = self.dialoge.farbe(self, self.eingabe.property("farbe") or "#ffffff")
        if neu:
            self.wert_geaendert.emit(neu)

    def _baue_datei(self, lay):
        self.eingabe = QLabel("keins")
        self.eingabe.setObjectName("Hilfetext")
        self.eingabe.setWordWrap(True)                     # lange Dateinamen brechen um statt das Feld zu weiten
        self.eingabe.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.waehlen = QPushButton("Wählen …")
        self.entfernen = QPushButton("Entfernen")
        self.waehlen.clicked.connect(self._bild_waehlen)
        self.entfernen.clicked.connect(lambda: self.wert_geaendert.emit(None))
        lay.addLayout(self._kopf(self.waehlen, self.entfernen))
        lay.addWidget(self.eingabe)

    def _bild_waehlen(self):
        pfad = self.dialoge.bild(self)
        if pfad:
            self.wert_geaendert.emit(pfad)

    # --- Zustand von außen
    def setze_wert(self, wert):
        """Anzeige auf ``wert`` setzen, ohne ``wert_geaendert`` auszulösen."""
        m = self.meta
        if m.art in ("zahl", "ganzzahl"):
            auto = wert is None
            for w in (self.regler, self.feld):
                w.blockSignals(True)
            if self.auto:
                self.auto.blockSignals(True)
                self.auto.setChecked(auto)
                self.auto.blockSignals(False)
            if not auto:
                self.feld.setValue(wert)
                self.regler.setValue(round((wert - m.min) / m.schritt))
                self._letzter = wert
            elif m.auto:
                self.feld.setValue(self.feld.minimum())      # zeigt „Auto“
                self.regler.setValue(0)
            if m.auto:
                self._auto_text(auto)
            self.regler.setEnabled(not auto)
            self.feld.setEnabled(not auto)
            for w in (self.regler, self.feld):
                w.blockSignals(False)
        elif m.art == "auswahl":
            self.eingabe.blockSignals(True)
            self.eingabe.setCurrentIndex(max(0, self.eingabe.findData(wert)))
            self.eingabe.blockSignals(False)
        elif m.art == "text":
            self.eingabe.blockSignals(True)
            self.eingabe.setEditText(wertname(self.pfad, wert))
            self.eingabe.blockSignals(False)
        elif m.art == "schalter":
            self.eingabe.blockSignals(True)
            self.eingabe.setChecked(bool(wert))
            self.eingabe.blockSignals(False)
        elif m.art == "farbe":
            if self.eingabe.property("farbe") != wert:       # QSS-Neuauswertung ist teuer: nur bei neuer Farbe
                self.eingabe.setProperty("farbe", wert)
                self.eingabe.setText(str(wert))
                c = QColor(wert)
                text = "#000000" if stil.kontrast(c.name(), "#000000") >= stil.kontrast(c.name(), "#ffffff") else "#ffffff"
                aus = f"rgba({c.red()},{c.green()},{c.blue()},90)"
                self.eingabe.setStyleSheet(
                    f"QPushButton {{ background-color: {c.name()}; color: {text};"
                    f" border: 1px solid rgba(128,128,128,90); }}"
                    f"QPushButton:disabled {{ background-color: {aus}; color: {stil.aktuell().farben.text2}; }}")
        elif m.art == "datei":
            self.eingabe.setText(os.path.basename(wert) if wert else "keins")
            self.eingabe.setToolTip(str(wert) if wert else "")                # voller Pfad
            self.entfernen.setEnabled(bool(wert))

    def setze_gesperrt(self, grund):
        """Grund (Text) sperrt das Feld und zeigt den Grund als kleinen Hilfetext; ``None`` hebt die Sperre auf."""
        self._grund = grund
        self.eingaben.setEnabled(not grund)
        self.hinweis.setText(grund or "")
        self.hinweis.setVisible(bool(grund))

    def setze_abweichend(self, ja):
        self.abweichend = ja
        self._beschriften()

    def setze_nur_global(self, ja):
        """Im Modus „Nur für diesen Bogen“ gilt dieses Feld trotzdem fürs ganze Buch: das zeigt die Beschriftung."""
        if ja != self.nur_global:
            self.nur_global = ja
            self._beschriften()

    def _beschriften(self):
        text = (self._beschriftung + ("  ●" if self.abweichend else "")        # Einheit steht im Zahlenfeld
                + ("  · ganzes Buch" if self.nur_global else ""))
        (self.eingabe if self.meta.art == "schalter" else self.label).setText(text)


class Ansicht:
    """Basisklasse einer Ansicht (Bögen, Stehend, Anordnung). ``Hauptfenster`` legt je Ansicht genau eine
    Instanz an: ``MeineAnsicht(fenster)``. Alles hat Standardwerte, eine Ansicht überschreibt nur, was sie braucht.

    ``fenster`` liefert (nur lesen bzw. über die genannten Wege ändern):
      ``einst`` (die EINE Einstellungen), ``verlauf`` (der EINE Verlauf; Änderungen nur über ``verlauf.aendern``
      bzw. ``fenster.ziehen_beginnen()/ziehen_beenden()`` für Drag-Gesten), ``buch`` (Book oder None), ``bogen``,
      ``markierungen`` (set), ``anordnung`` (dict oder None, wird im Projekt gespeichert), ``vorschau``
      (gemeinsame Vorschau), ``inspektor``, ``dialoge``, ``meldung(text)``, ``vorschau_anfordern()``,
      ``bogen_setzen(i)`` sowie die Signale ``buch_geaendert``, ``bogen_geaendert(int)``,
      ``einstellungen_geaendert``."""

    name = "ansicht"
    titel = "Ansicht"
    rezepte = True                       # Rezept-Kacheln oben im Inspektor zeigen
    leiste_breite = 260                  # gewünschte Breite der linken Leiste in Punkten
    dateiformate = ("PNG", "JPEG", "TIFF", "WebP", "AVIF", "PDF")     # Dateiformate, die diese Ansicht rendern kann
    format_hinweis = False               # Hinweis „Buch im Bild kleiner als gewünscht“ im Inspektor zeigen

    @property
    def rezept_ansicht(self):
        """Wert von ``Rezept.ansicht`` für diese Ansicht: "bögen", "stehend" oder "anordnung"."""
        return "bögen" if self.name == "boegen" else self.name

    def __init__(self, fenster):
        self.fenster = fenster

    # --- Oberfläche
    def leiste(self):
        """Widget der linken Leiste (einmal erzeugt, vom Fenster gehalten)."""
        l = QLabel(f"{self.titel}: noch nicht gebaut")
        l.setObjectName("Hinweis")
        l.setAlignment(Qt.AlignCenter)
        l.setWordWrap(True)
        return l

    def mitte(self):
        """Eigener Inhalt der Mitte oder ``None`` = die gemeinsame Vorschau."""
        return None

    def inspektor_teile(self):
        """Namen der Inspektor-Gruppen dieser Ansicht, in dieser Reihenfolge sichtbar: Modellgruppen
        (``papier, cover, bindung, kamera, licht, seiten, bild, export, stehend.kamera, stehend.hauptlicht,
        stehend.aufhellung, stehend.gegenlicht, stehend``) und die Namen aus ``inspektor_extra``."""
        return ["papier", "cover", "bindung", "kamera", "licht", "seiten", "bild", "export"]

    def inspektor_versteckt(self):
        """Feldpfade, die in dieser Ansicht nicht erscheinen sollen."""
        return frozenset()

    def inspektor_titel(self):
        """Eigene Titel für Inspektor-Gruppen dieser Ansicht: ``{gruppenname: titel}`` (Standard: keine)."""
        return {}

    def rezept_angewendet(self, rezept):
        """Ein Preset wurde angewendet (innerhalb derselben Rückgängig-Gruppe wie seine Werte): die Ansicht darf den
        Teil übernehmen, der nicht in den Einstellungen steht (Anordnung: das Raster)."""

    def inspektor_extra(self):
        """Eigene Gruppen: Liste ``(name, titel, QWidget)``; ``name`` steht in ``inspektor_teile``."""
        return []

    def inspektor_bogen(self):
        """Bogenindex, für den der Inspektor Abweichungen schreibt (``bogen_pro``-Felder); ``None`` = global."""
        return None

    def hilfslinien(self, pfad):
        """Linien, die „Vorher“ beim Ziehen des Schiebers ``pfad`` zeigt: Liste ``(achse, anteil, raum)`` mit achse
        "v"/"h", anteil 0..1 und raum "seite" (im PDF-Bild) oder "bild" (im Bildformat des Exports). Standard: keine."""
        return []

    def aktiviert(self):
        """Die Ansicht wurde gewählt (nach Umbau von Leiste, Mitte und Inspektor)."""

    def abbauen(self):
        """Das Fenster wird abgebaut (``closeEvent`` oder ``aboutToQuit``): Szenen leeren und Python-Verweise auf
        Szenen-Items lösen, damit Python und Qt sie beim Interpreter-Ende nicht doppelt freigeben (LOW-14)."""

    def deaktiviert(self):
        """Eine andere Ansicht wurde gewählt: laufende Hintergrundarbeit dieser Ansicht anhalten."""

    def projekt_geladen(self, projekt):
        """Ein Projekt (``bindify.projekt.Projekt``) wurde geöffnet; Einstellungen und Anordnung stehen schon."""

    def farbschema_gewechselt(self):
        """Hell/Dunkel hat gewechselt (``stil.aktuell()`` ist neu): selbst gezeichnete Flächen neu zeichnen."""

    def hintergrund(self):
        """Hintergrund des fertigen Bildes in dieser Ansicht (Modellwert: black, white, white_seamless, transparent)."""
        return self.fenster.einst.bild.hintergrund

    def hat_inhalt(self):
        """Gibt es etwas zu zeigen (Standard: ein PDF ist geladen)? Dann steht in der Mitte nie die Drop-Fläche."""
        return self.fenster.buch is not None

    def pdfs_abgelegt(self, pfade):
        """PDFs wurden aufs Fenster gezogen. ``True`` = die Ansicht hat sie verwendet; sonst lädt das Fenster das
        erste PDF als Buch."""
        return False

    def statusinfo(self):
        """Text rechts in der Statuszeile (Standard: Bogen n/N und Seitenformat)."""
        buch = self.fenster.buch
        if buch is None:
            return ""
        text = f"Bogen {self.fenster.bogen + 1}/{boegen.anzahl(buch)}"
        w, h = getattr(buch, "page_w_mm", None), getattr(buch, "page_h_mm", None)
        return text + (f" · {w:.0f}×{h:.0f} mm" if w and h else "")

    def dateiname(self, art, endung):
        """Vorschlag für den Dateinamen beim Rendern ("bogen")."""
        f = self.fenster
        vorlage = DATEINAME_BOGEN.get(self.name, DATEINAME_BOGEN["boegen"])
        return vorlage.format(pdf=f.pdf_name, nr=f.bogen + 1) + endung

    def rendern_text(self, art):
        """Beschriftung des Menüeintrags „Rendern → art“ in dieser Ansicht."""
        return RENDERN_TEXTE.get(self.name, {}).get(art) or RENDERN_TEXTE["boegen"][art]

    def vorher_bild(self):
        """QImage für „Vorher“ in der Vorschau (Standard: PDF-Doppelseite des aktuellen Bogens) oder None."""
        from bindify_qt.vorschau import pil_zu_qimage
        buch = self.fenster.buch
        if buch is None:
            return None
        try:
            return pil_zu_qimage(doppelseite(buch, self.fenster.bogen, 70))
        except Exception:                    # kaputte Seite oder schon geschlossenes Buch: kein Vorher-Bild statt Absturz
            return None

    # --- Rendern (Menü „Rendern“): art = "vorschau" | "bogen" | "markierte" | "buch"
    def kann(self, art):
        return self.fenster.buch is not None and art in ("vorschau", "bogen", "buch")

    def auftraege(self, art):
        """Liste ``render_dienst.Auftrag`` für "vorschau" (einer, Güte „Vorschau“), "bogen" (einer) und "markierte"
        (je Bogen mit ``dateiname``); ``None`` = nicht möglich."""
        from bindify.render_dienst import Auftrag
        f = self.fenster
        if f.buch is None:
            return None
        n = len(f.buch.pages)
        if art == "vorschau":
            return [Auftrag(f.buch, *boegen.auftrag(f.buch, f.bogen, f.einst.als_render_optionen(f.bogen, "Vorschau", n)))]
        if art == "bogen":
            return [Auftrag(f.buch, *boegen.auftrag(f.buch, f.bogen, f.einst.als_render_optionen(f.bogen, None, n)))]
        if art == "markierte" and f.markierungen:
            ext = ENDUNGEN[f.einst.export.dateiformat]
            return [Auftrag(f.buch, *boegen.auftrag(f.buch, i, f.einst.als_render_optionen(i, None, n)),
                            dateiname=f"{f.pdf_name}_bogen{i + 1:03d}{ext}") for i in sorted(f.markierungen)]
        return None

    def buch_auftrag(self):
        """Argumente für ``RenderDienst.ganzes_buch`` (ohne ``book`` und ``ziel``) oder ``None``."""
        f = self.fenster
        if f.buch is None:
            return None
        n = len(f.buch.pages)
        ganz_global = ("background", "margin", "look", "quality", "pixels", "format", "jpeg_quality")   # Bild/Export:
        # nie pro_bogen; Kamera und Licht kommen je Bogen aus per_bogen (optionen gewinnen in render_buch)
        return dict(als_pdf=f.einst.export.dateiformat == "PDF",
                    per_bogen=boegen.per_bogen(f.buch, lambda i: f.einst.als_render_optionen(i, None, n)),
                    optionen={**{k: v for k, v in f.einst.als_render_optionen(None, None, n).items() if k in ganz_global},
                              "prefix": f"{f.pdf_name}_Bogen", "per_frame": True})
