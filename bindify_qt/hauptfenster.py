"""Hauptfenster: Ansichtsumschalter oben, links die Leiste der Ansicht, in der Mitte die große Vorschau, rechts der
Inspektor, unten die Rendern-Leiste. Hält die EINE ``Einstellungen`` und den EINEN ``Verlauf``; die Ansichten
(``bindify_qt.widgets.Ansicht``) hängen sich über festgelegte Hooks ein.
"""
import copy
import html
import os
import sys
import time
from collections import deque

from PySide6.QtCore import QByteArray, QEvent, QObject, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QActionGroup, QKeySequence
from PySide6.QtWidgets import (QAbstractButton, QApplication, QDockWidget, QFrame, QHBoxLayout, QLabel, QLineEdit,
                               QMainWindow, QMenu, QMessageBox, QPlainTextEdit, QProgressBar, QPushButton, QSizePolicy,
                               QSplitter, QStackedWidget, QTextEdit, QToolBar, QToolButton, QVBoxLayout, QWidget)

import bindify_qt
import plattform
from bindify_qt import stil
from bindify import boegen, kodierung, projekt as projektdatei
from bindify.buch import quelle_name, quelle_pfade, quelle_vorhanden, quellen as buchquellen
from bindify.einstellungen import FELDER, Einstellungen, grenze_zu_regler, regler_grenzen, regler_zu_grenze
from bindify.konstanten import ENDUNG_FORMAT
from bindify.texte import (RENDERN_TEXTE, TEMPO_REGLER_TIPP, VORSCHAU_LEER, WERTNAMEN_FELD, dauer_text,
                           fortschritt_rest_text, regler_wert_tipp)
from bindify.verlauf import Verlauf
from bindify_qt.inspektor import Inspektor
from bindify_qt.merker import Merker
from bindify_qt.vorschau import Vorschau, gerahmt, pil_zu_qimage, rahmen_geometrie, wie_export
from bindify_qt.warteschlange import Eintrag, WarteschlangeFenster
from bindify_qt.ansicht_anordnung import AnordnungAnsicht
from bindify_qt.ansicht_boegen import BoegenAnsicht
from bindify_qt.ansicht_stehend import StehendAnsicht
from bindify_qt.widgets import ENDUNGEN, MIT_GROESSE, PROJEKT_ENDUNGEN, Dialoge, datei_pfade, oeffnbar, projekt_pfade
from buchgeometrie import auto_verhaeltnis, seitenverhaeltnis

# Feste Imports: PyInstaller findet nur statisch importierte Module (importlib-Laden fehlte im Bundle).
ANSICHTEN = (BoegenAnsicht, StehendAnsicht, AnordnungAnsicht)
RENDERN = tuple(RENDERN_TEXTE["boegen"].items())
GERAETEFELDER = ("export.tempo", "export.luefter_grenze")     # ändern nur die Rechenlast, nie das Bild
OBERFLAECHE_TEMPO = "normal"   # Blender immer mit allen Kernen (unter der Oberfläche); gebremst wird nur über den Lüfter
LUEFTER_TAKT_MS = 2000         # so oft liest die Leiste die Lüfterdrehzahl
LUEFTER_BREMST_S = 20.0        # so lange nach der letzten Pause steht „Lüfter bremst“ in der Fortschrittszeile
LUEFTER_BREMST = "Lüfter bremst"
CPU_TEXT = "Blender rechnet auf der CPU – das dauert länger."
TIPPS_RENDERN = {"vorschau": "Rechnet die Vorschau neu (Strg/Cmd+Enter).",
                 "bogen": "Rendert in voller Güte und speichert das Ergebnis (Strg/Cmd+R).",
                 "markierte": "Rendert alle mit ★ markierten Bögen in einen Ordner.",
                 "buch": "Rendert alle Bögen des Buchs."}


class _Bruecke(QObject):
    """Die Rückrufe des RenderDienst kommen aus Worker-Threads. Signale dieses Objekts (lebt im Haupt-Thread) tragen
    sie per QueuedConnection in den Haupt-Thread."""
    fortschritt = Signal(int, float, object)      # Ticket, Anteil, Rest in s oder None
    fertig = Signal(int, object)                  # Ticket, PIL-Bild (Vorschau) bzw. Pfad (Export)
    fehler = Signal(int, str)
    abgebrochen = Signal(int)
    cpu = Signal()


def _standard_fabrik(**rueckrufe):
    from bindify.render_dienst import ETA_DATEI, RenderDienst
    return RenderDienst(eta_datei=plattform.config_datei(ETA_DATEI), **rueckrufe)   # Dauern überleben den Neustart


def _standard_lader(pfad):
    from bindify.buch import Book
    return Book(pfad)


def _kurzfehler(text):
    """Die eigentliche Ursache eines Fehlertexts (Blender-Traceback): letzte aussagekräftige Zeile."""
    zeilen = [z.strip() for z in str(text).splitlines() if z.strip()]
    zeilen = [z for z in zeilen if not z.startswith("Blender quit")] or zeilen
    return zeilen[-1] if zeilen else str(text)


class Hauptfenster(QMainWindow):
    """``dienst_fabrik(**rueckrufe)`` liefert den RenderDienst (erst beim ersten Rendern, weil er Blender-Module
    lädt); ``buch_lader(pfad)`` das Book; ``dialoge`` ersetzt alle modalen Dialoge (Tests); ``ansichten``: Liste von
    Ansichtsklassen statt ``ANSICHTEN``; ``merker``: ``Merker`` für Zuletzt-Liste und Fenstergröße
    (ohne: nichts wird gemerkt)."""
    pdf_abgelegt = Signal(str)
    buch_geaendert = Signal()
    bogen_geaendert = Signal(int)
    einstellungen_geaendert = Signal()

    def __init__(self, *, dienst_fabrik=None, buch_lader=None, dialoge=None, ansichten=None, einst=None, merker=None):
        super().__init__()
        self.setWindowTitle("Bindify")
        self.resize(1280, 820)
        self.setMinimumSize(960, 600)
        self.setAcceptDrops(True)
        self.merker = merker or Merker()
        self._dienst_fabrik = dienst_fabrik or _standard_fabrik
        self._buch_lader = buch_lader or _standard_lader
        self.dialoge = dialoge or Dialoge()
        self.dialoge.startordner = self.merker.ordner() or ""           # leer: der Dialog startet auf dem Schreibtisch
        self.einst = einst or Einstellungen()
        if self.merker.wert("dateiformat") in FELDER["export.dateiformat"].werte:     # zuletzt im Dialog gewählt
            self.einst.setzen("export.dateiformat", self.merker.wert("dateiformat"))
        self.verlauf = Verlauf(self.einst)
        self.verlauf.zusatz("anordnung", self._anordnung_holen, self._anordnung_setzen)
        self.buch = self.pdf = None
        self.bogen = 0
        self.markierungen = set()
        self.anordnung = None                      # Dict wie anordnung.speichern (Ansicht Anordnung), im Projekt
        self._dienst = None
        self._ziehen = 0
        self._vorschau_ticket = None               # Ticket der Vorschau, deren Ergebnis noch gilt (sonst None)
        self._export_ticket = None                 # Ticket des laufenden Exports (``_export_laeuft``)
        self._export_laeuft = False
        self._ganz_laeuft = False                  # „Ganzes Buch“ läuft
        self._warteschlange = deque()              # wartende Renders (``warteschlange.Eintrag``) mit festem Ziel
        self._laufend = None                       # Eintrag des laufenden Exports
        self._schlange_angehalten = False          # angehalten: nach dem laufenden startet nichts Neues
        self._schlange_nummer = 0                  # fortlaufende Nummer der Einträge
        self._schlange_fenster = None              # Warteschlangen-Zentrum (erst beim Öffnen gebaut)
        self._export_info = {}                     # zum laufenden Export: Position (Bogennummern), Zielgröße, Startzeit
        self._schlangen_fehler = []                # Fehlertexte aus der Warteschlange: am Ende gemeldet, nicht überschrieben
        self._nachher = {}                         # Ansichtsname -> letztes „Nachher“ dieser Ansicht (QImage)
        self._vorschau_ansicht = None              # Ansicht, zu der ``_vorschau_ticket`` gehört
        self._hinweis_text = ""
        self._cpu_modus = False                    # Blender fiel auf die CPU zurück: Hinweis bleibt (HIGH-27)
        self._schliesst = False
        self._abgebaut = False
        self._aenderungen = 0                      # zählt Verlaufsänderungen (``ziehen_beenden`` rechnet nur bei Änderung)
        self._ziehen_start = 0
        self._ruhe = 0                             # >0: keine Vorschau anfordern (Ansichtswechsel, Projekt laden)
        self._vorschau_nachholen = False           # Vorschau wurde während eines Exports angefordert
        self._ergebnis = None
        self._vorher_roh, self._rahmen = None, None
        self._nachher_zeigen = False               # ausdrücklich gestartete Vorschau (Rendern ▸ Vorschau): danach „Nachher“ zeigen
        self._linien_pfad = None                   # Feld, dessen Schieber gerade gezogen wird (Hilfslinien über „Vorher“)
        self._leistenbreiten = {}                  # Ansicht -> zuletzt eingestellte Breite der linken Leiste
        self._schema_timer = QTimer(self)          # fasst die vielen Palette-Ereignisse eines Wechsels zusammen
        self._schema_timer.setSingleShot(True)
        self._schema_timer.timeout.connect(self._farbschema_weitergeben)

        self._bruecke = _Bruecke(self)
        for sig, slot in ((self._bruecke.fortschritt, self._bei_fortschritt), (self._bruecke.fertig, self._bei_fertig),
                          (self._bruecke.fehler, self._bei_fehler), (self._bruecke.abgebrochen, self._bei_abgebrochen),
                          (self._bruecke.cpu, self._bei_cpu)):
            sig.connect(slot, Qt.QueuedConnection)

        self.vorschau = Vorschau()
        self.ansicht = self.vorschau.view                 # Bildfläche (Zoom per Mausrad)
        self.drop_flaeche = self.vorschau.drop_flaeche
        self.drop_flaeche.pdfs_abgelegt.connect(self.pdfs_ablegen)
        self.drop_flaeche.geklickt.connect(self._pdf_waehlen)
        self.pdf_abgelegt.connect(self.pdf_laden)
        self.inspektor = Inspektor(self.einst, self.verlauf, dialoge=self.dialoge,
                                   ziehen_beginnen=self.ziehen_beginnen, ziehen_beenden=self.ziehen_beenden,
                                   seitenmasse=self._seitenmasse, buch=lambda: self.buch)
        self.leiste, self.mitte = QStackedWidget(), QStackedWidget()
        self.mitte.addWidget(self.vorschau)
        self._baue_oberflaeche()
        self._baue_ansichten(ansichten)
        self._menues()
        self.verlauf.bei_aenderung(self._geaendert)
        self._stand_ohne_tempo = self._ohne_tempo()
        self._tempo_pruefen()                       # Tempo, Lüftergrenze und Regler setzen
        self.inspektor.ziehen_feld.connect(self._ziehen_feld)
        self.inspektor.rezept_angewendet.connect(lambda r: self._aktive.rezept_angewendet(r))
        self.einstellungen_geaendert.connect(self._info_aktualisieren)
        self.einstellungen_geaendert.connect(self._rahmen_pruefen)
        self.buch_geaendert.connect(self._info_aktualisieren)
        self.buch_geaendert.connect(lambda: self._nachher.clear())      # anderes Buch: alte Renders gelten nicht mehr
        self.bogen_geaendert.connect(self._info_aktualisieren)
        self.aktionen_aktualisieren()
        self.ansicht_waehlen(next(iter(self.ansichten)))
        self.vorschau.bild_geaendert.connect(self._zoom_freigeben)
        self._zoom_freigeben()
        for k in self.findChildren(QAbstractButton):                 # Fokusring nur per Tastatur (kein Ring nach Mausklick)
            if k.focusPolicy() != Qt.NoFocus:
                k.setFocusPolicy(Qt.TabFocus)
        self._merker_anwenden()
        app = QApplication.instance()
        if app is not None:                                          # SIGTERM/Beenden ohne closeEvent: geordnet abbauen
            app.aboutToQuit.connect(self._abbauen)

    # ------------------------------------------------------------------ Aufbau
    def _baue_oberflaeche(self):
        """Werkzeugleiste (Titel | Ansichtsumschalter | Rendern), darunter Seitenleiste und Vorschau, rechts der
        Inspektor, unten eine schlichte Statuszeile."""
        self.ansicht_leiste = QToolBar("Ansicht")
        self.ansicht_leiste.setObjectName("Werkzeugleiste")
        self.ansicht_leiste.setMovable(False)
        self.ansicht_leiste.setFloatable(False)
        self.ansicht_leiste.setContextMenuPolicy(Qt.PreventContextMenu)
        self.addToolBar(Qt.TopToolBarArea, self.ansicht_leiste)

        self.titel_label = QLabel("Bindify")
        self.titel_label.setObjectName("Fenstertitel")
        self.titel_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)     # lange Namen kürzen den Rand, nicht das Layout
        self.titel_label.setMinimumWidth(0)
        self.segment = stil.Segment()
        # Lüfter/Tempo: ein stufenloser Schieber, Leise | Normal | Schnell nur als Orientierung im Hintergrund
        self.tempo_regler = stil.TempoRegler([(t, WERTNAMEN_FELD["export.tempo"][t], von, bis)
                                              for t, von, bis in regler_grenzen()], titel="Lüfter")
        self.tempo_regler.setToolTip(TEMPO_REGLER_TIPP)
        self._luefter_messung = None
        self._angehalten_zuletzt, self._bremst_bis = plattform.angehalten_s(), 0.0
        self._luefter_timer = QTimer(self)               # Live-Drehzahl neben dem Regler, auch ohne Render
        self._luefter_timer.setInterval(LUEFTER_TAKT_MS)
        self._luefter_timer.timeout.connect(self._luefter_anzeigen)
        self._luefter_timer.start()
        QTimer.singleShot(0, self._luefter_anzeigen)     # gleich nach dem Start, nicht erst nach 2 s
        self.tempo_regler.bewegt.connect(self._regler_bewegt)
        # ein Zug = ein Rückgängig-Schritt über den Gruppenschlüssel (keine offene Gruppe: deren Abschluss meldete eine
        # Änderung nach, und die rechnete die Vorschau neu); gruppe_beenden trennt zwei Züge
        self.tempo_regler.losgelassen.connect(lambda: self.verlauf.gruppe_beenden())
        self.rendern_knopf = QToolButton()
        self.rendern_knopf.setObjectName("Rendern")
        self.rendern_knopf.setText("Rendern")
        self.rendern_knopf.setPopupMode(QToolButton.InstantPopup)
        self.rendern_knopf.setCursor(Qt.PointingHandCursor)
        self.rendern_knopf.setToolTip("Rendern: Vorschau, Bogen, markierte Bögen oder das ganze Buch.")
        inhalt = QHBoxLayout()
        inhalt.setContentsMargins(16, 8, 16, 8)
        inhalt.addWidget(self.titel_label, 1, Qt.AlignLeft | Qt.AlignVCenter)
        inhalt.addWidget(self.segment, 0, Qt.AlignCenter)
        rechts = QHBoxLayout()
        rechts.setSpacing(12)
        rechts.addStretch(1)
        rechts.addWidget(self.tempo_regler)
        rechts.addWidget(self.rendern_knopf)
        inhalt.addLayout(rechts, 1)
        leiste = QWidget()
        leiste.setLayout(inhalt)
        self.ansicht_leiste.addWidget(leiste)

        self.leiste.setObjectName("Seitenleiste")
        self.leiste.setMinimumWidth(200)
        self.leiste.layout().setContentsMargins(8, 8, 8, 8)
        teiler = QSplitter(Qt.Horizontal)
        teiler.setHandleWidth(1)
        teiler.setChildrenCollapsible(False)
        teiler.addWidget(self.leiste)
        teiler.addWidget(self._baue_banner_und_mitte())
        teiler.setStretchFactor(0, 0)
        teiler.setStretchFactor(1, 1)
        teiler.setSizes([240, 780])
        self.setCentralWidget(teiler)

        self.statuszeile = QLabel()
        self.statuszeile.setObjectName("Status")
        self.statuszeile.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.statuszeile.setMinimumWidth(0)
        self.info_label = QLabel()
        self.info_label.setObjectName("Status")
        self.info_label.setToolTip("Bogen und Seitenformat des geladenen PDFs.")
        self.fortschritt_balken = QProgressBar()
        self.fortschritt_balken.setFixedWidth(160)
        self.fortschritt_balken.setTextVisible(False)
        self.fortschritt_balken.setToolTip("Fortschritt des laufenden Renders.")
        self.fortschritt_balken.hide()
        self.abbrechen_knopf = QPushButton("Abbrechen")
        self.abbrechen_knopf.setObjectName("Link")
        self.abbrechen_knopf.setToolTip("Bricht das laufende Rendern ab.")
        self.abbrechen_knopf.hide()
        self.abbrechen_knopf.clicked.connect(self.abbrechen)
        self.schlange_label = QPushButton()
        self.schlange_label.setObjectName("Link")
        self.schlange_label.setToolTip("Öffnet die Warteschlange: laufenden Render stoppen, wartende umsortieren, "
                                       "ändern oder entfernen.")
        self.schlange_label.hide()
        self.schlange_label.clicked.connect(self.warteschlange_zeigen)
        self.schlange_leeren_knopf = QPushButton("Warteschlange leeren")
        self.schlange_leeren_knopf.setObjectName("Link")
        self.schlange_leeren_knopf.setToolTip("Entfernt die wartenden Renders; der laufende rendert weiter.")
        self.schlange_leeren_knopf.hide()
        self.schlange_leeren_knopf.clicked.connect(self.warteschlange_leeren)
        sb = self.statusBar()
        sb.setSizeGripEnabled(False)
        self.statuszeile.setContentsMargins(8, 0, 0, 0)
        sb.addWidget(self.statuszeile, 1)
        for w in (self.fortschritt_balken, self.abbrechen_knopf, self.schlange_label, self.schlange_leeren_knopf,
                  self.info_label):
            sb.addPermanentWidget(w)

        dock = QDockWidget("Einstellungen")
        dock.setFeatures(QDockWidget.NoDockWidgetFeatures)
        dock.setTitleBarWidget(QWidget())                  # keine Titelleiste: der Inspektor beginnt oben bündig
        dock.setWidget(self.inspektor)
        dock.setMinimumWidth(340)
        dock.setMaximumWidth(460)
        self.addDockWidget(Qt.RightDockWidgetArea, dock)
        self.resizeDocks([dock], [380], Qt.Horizontal)
        self.inspektor_dock = dock

    def _baue_banner_und_mitte(self):
        """Grünes Banner „Fertig: Datei“ über der Mitte (Öffnen, Im Finder zeigen, ×); bleibt bis × oder zum nächsten
        Render."""
        self.fertig_banner = QFrame()
        self.fertig_banner.setObjectName("FertigBanner")
        self.fertig_label = QLabel()
        self.fertig_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.fertig_label.setMinimumWidth(0)
        self.oeffnen_knopf = QPushButton("Öffnen")
        self.oeffnen_knopf.setToolTip("Öffnet die fertige Datei (bzw. den Ordner) mit dem Standardprogramm.")
        self.oeffnen_knopf.clicked.connect(lambda: self._ergebnis and self.dialoge.oeffnen(self._ergebnis))
        self.zeige_knopf = QPushButton("Im Finder zeigen" if sys.platform == "darwin" else "Im Explorer zeigen")
        self.zeige_knopf.setToolTip("Zeigt die fertige Datei im Dateimanager.")
        self.zeige_knopf.clicked.connect(lambda: self._ergebnis and self.dialoge.zeige_im_dateimanager(self._ergebnis))
        self.banner_schliessen = QPushButton("×")
        self.banner_schliessen.setObjectName("Link")
        self.banner_schliessen.setToolTip("Meldung schließen.")
        self.banner_schliessen.clicked.connect(self.fertig_banner.hide)
        zeile = QHBoxLayout(self.fertig_banner)
        zeile.setContentsMargins(12, 6, 6, 6)
        zeile.addWidget(self.fertig_label, 1)
        for k in (self.oeffnen_knopf, self.zeige_knopf, self.banner_schliessen):
            zeile.addWidget(k)
        self.fertig_banner.hide()
        rahmen = QWidget()
        spalte = QVBoxLayout(rahmen)
        spalte.setContentsMargins(0, 0, 0, 0)
        spalte.setSpacing(0)
        banner_rand = QVBoxLayout()
        banner_rand.setContentsMargins(12, 8, 12, 0)
        banner_rand.addWidget(self.fertig_banner)
        spalte.addLayout(banner_rand)
        spalte.addWidget(self.mitte, 1)
        return rahmen

    def _baue_ansichten(self, klassen):
        erzeugt = [k(self) for k in (ANSICHTEN if klassen is None else klassen)]
        self.ansichten = {a.name: a for a in erzeugt}
        if "anordnung" in self.ansichten:                  # eigene Presets der Anordnung speichern ihr Raster mit
            a = self.ansichten["anordnung"]
            self.inspektor.raster_quelle = lambda: dict(spalten=a.modell.spalten, reihen=a.modell.reihen)
        self._leisten, self._mitten = {}, {}
        self.ansicht_aktionen = []
        gruppe = QActionGroup(self)
        gruppe.setExclusive(True)
        for a in erzeugt:
            aktion = QAction(a.titel, self, checkable=True)
            aktion.triggered.connect(lambda _c=False, n=a.name: self.ansicht_waehlen(n))
            aktion.setData(a.name)
            gruppe.addAction(aktion)
            knopf = QToolButton()
            knopf.setDefaultAction(aktion)                  # Text und Häkchen kommen von der Aktion
            knopf.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
            aktion.setShortcut(QKeySequence(f"Ctrl+{len(self.ansicht_aktionen) + 1}"))
            aktion.setToolTip(f"Ansicht „{a.titel}“ ({aktion.shortcut().toString(QKeySequence.NativeText)})")
            stil.symbol(aktion, a.name, "text2", 16)
            self.segment.add(knopf)
            self.ansicht_aktionen.append(aktion)
            self._leisten[a.name] = a.leiste()
            self.leiste.addWidget(self._leisten[a.name])
            m = a.mitte()
            self._mitten[a.name] = m
            if m is not None:
                self.mitte.addWidget(m)
            for name, titel, widget in a.inspektor_extra():
                self.inspektor.eigene_gruppe(name, titel, widget)

    def _aktion(self, text, fn, tasten=None, rolle=None):
        a = QAction(text, self)
        a.triggered.connect(lambda _c=False: fn())
        if tasten:
            a.setShortcuts([QKeySequence(t) if isinstance(t, str) else t for t in tasten])
        if rolle is not None:
            a.setMenuRole(rolle)
        self.addAction(a)                                  # Kürzel gelten im ganzen Fenster
        return a

    def _menues(self):
        mb = self.menuBar()
        ablage = mb.addMenu("Ablage")
        self.aktion_oeffnen = self._aktion("PDF öffnen …", self._pdf_waehlen, [QKeySequence.Open])
        self.aktion_projekt_oeffnen = self._aktion("Projekt öffnen …", self.projekt_oeffnen)
        self.aktion_speichern = self._aktion("Projekt speichern …", self.projekt_speichern, [QKeySequence.Save])
        beenden = self._aktion("Beenden", self.close, [QKeySequence.Quit], QAction.QuitRole)
        for a in (self.aktion_oeffnen, self.aktion_projekt_oeffnen):
            ablage.addAction(a)
        self.zuletzt_menue = ablage.addMenu("Zuletzt geöffnet")
        self.zuletzt_menue.aboutToShow.connect(self._zuletzt_aufbauen)
        ablage.addAction(self.aktion_speichern)
        ablage.addSeparator()
        ablage.addAction(beenden)
        for a, tipp in ((self.aktion_oeffnen, "Ein PDF als Buch öffnen"),
                        (self.aktion_projekt_oeffnen, "Ein Projekt (*.bindify) oder eine alte Anordnung öffnen"),
                        (self.aktion_speichern, "Einstellungen, Markierungen und Anordnung als Projekt speichern")):
            a.setStatusTip(tipp)
            a.setToolTip(tipp)

        bearbeiten = mb.addMenu("Bearbeiten")
        self.aktion_rueckgaengig = self._aktion("Rückgängig", self._rueckgaengig, [QKeySequence.Undo])
        redo = QKeySequence.keyBindings(QKeySequence.Redo)
        if QKeySequence("Ctrl+Shift+Z") not in redo:               # nie doppelt belegen (mehrdeutig)
            redo.append(QKeySequence("Ctrl+Shift+Z"))
        self.aktion_wiederholen = self._aktion("Wiederholen", self._wiederholen, redo)
        self.aktion_auto_vorschau = QAction("Vorschau automatisch aktualisieren", self, checkable=True,
                                            checked=bool(self.merker.wert("auto_vorschau", True)))
        self.aktion_auto_vorschau.toggled.connect(self._auto_vorschau_umgeschaltet)
        self.aktion_rendern = {art: self._aktion(text, lambda art=art: self.rendern(art),
                                                 {"vorschau": ["Ctrl+Return", "Ctrl+Enter"],       # Enter des Ziffernblocks
                                                  "bogen": ["Ctrl+R"]}.get(art))
                               for art, text in RENDERN}
        self.aktion_vorschau = self.aktion_rendern["vorschau"]
        self.aktion_vorschau.setText("Vorschau aktualisieren")
        self.aktion_rueckgaengig.setStatusTip("Die letzte Änderung zurücknehmen")
        self.aktion_wiederholen.setStatusTip("Die zurückgenommene Änderung wiederholen")
        for art, aktion in self.aktion_rendern.items():
            aktion.setStatusTip(TIPPS_RENDERN[art])
            aktion.setToolTip(TIPPS_RENDERN[art])
        for a in (self.aktion_rueckgaengig, self.aktion_wiederholen):
            bearbeiten.addAction(a)
        bearbeiten.addSeparator()
        bearbeiten.addAction(self.aktion_vorschau)
        bearbeiten.addAction(self.aktion_auto_vorschau)

        menue = QMenu(self.rendern_knopf)
        stil.menue_runden(menue)
        menue.setToolTipsVisible(True)
        menue.aboutToShow.connect(self.schaetzungen_zeigen)
        for art, _ in RENDERN:
            menue.addAction(self.aktion_rendern[art])
        menue.addSeparator()
        self.aktion_warteschlange = self._aktion("Warteschlange …", self.warteschlange_zeigen, ["Ctrl+Shift+R"])
        self.aktion_warteschlange.setStatusTip("Laufenden Render und wartende Aufträge zeigen, stoppen, umsortieren, ändern.")
        menue.addAction(self.aktion_warteschlange)
        self.rendern_knopf.setMenu(menue)

        self._darstellung_menue(mb)
        hilfe = mb.addMenu("Hilfe")
        hilfe.addAction(self._aktion("Über Bindify", self._ueber, rolle=QAction.AboutRole))

    def _darstellung_menue(self, mb):
        """Darstellung: Ansichten (Strg/Cmd+1–3), Zoom der Vorschau, Erscheinungsbild (System, Hell, Dunkel)."""
        menue = mb.addMenu("Darstellung")
        for a in self.ansicht_aktionen:
            menue.addAction(a)
        menue.addSeparator()
        zoom = (("Vergrößern", lambda: self.vorschau.zoomen(1.25), [QKeySequence.ZoomIn, "Ctrl+="]),
                ("Verkleinern", lambda: self.vorschau.zoomen(1 / 1.25), [QKeySequence.ZoomOut]),
                ("Einpassen", self.vorschau.einpassen, ["Ctrl+0"]))
        self.aktion_zoom = [self._aktion(text, fn, tasten) for text, fn, tasten in zoom]
        for a in self.aktion_zoom:
            a.setStatusTip("Zoom der Vorschau")
            menue.addAction(a)
        menue.addSeparator()
        gruppe = QActionGroup(self)
        self.aktion_schema = {}
        for schema, text in ((None, "Wie das System"), ("hell", "Hell"), ("dunkel", "Dunkel")):
            a = QAction(text, self, checkable=True, checked=schema is None)
            a.triggered.connect(lambda _c=False, schema=schema: self.schema_waehlen(schema))
            gruppe.addAction(a)
            menue.addAction(a)
            self.aktion_schema[schema] = a

    def schema_waehlen(self, schema):
        """Erscheinungsbild: ``None`` = wie das System, "hell" oder "dunkel"."""
        stil.anwenden(QApplication.instance(), schema)
        self.aktion_schema[schema].setChecked(True)
        self.merker.wert_setzen("schema", schema)

    def _auto_vorschau_umgeschaltet(self, an):
        self.merker.wert_setzen("auto_vorschau", bool(an))
        if an:
            self.vorschau_anfordern()                      # wieder an: der Stand von eben gilt sofort (LOW-22)

    @staticmethod
    def _textfeld_im_fokus():
        """Das Eingabefeld mit dem Fokus, wenn es ein Textfeld ist (Zeilen- und Mehrzeilenfeld, auch in Zahlenfeld und
        Auswahlfeld); sonst ``None``. Dort gehört Strg+Z dem Feld, nicht dem Verlauf (MED-38)."""
        w = QApplication.focusWidget()
        return w if isinstance(w, (QLineEdit, QTextEdit, QPlainTextEdit)) else None

    def _rueckgaengig(self):
        w = self._textfeld_im_fokus()
        if w is not None and (w.isUndoAvailable() if isinstance(w, QLineEdit) else w.document().isUndoAvailable()):
            w.undo()
            return
        self.verlauf.rueckgaengig()

    def _wiederholen(self):
        w = self._textfeld_im_fokus()
        if w is not None and (w.isRedoAvailable() if isinstance(w, QLineEdit) else w.document().isRedoAvailable()):
            w.redo()
            return
        self.verlauf.wiederholen()

    def _zoom_freigeben(self):
        """Zoom-Kürzel wirken nur, wenn die Vorschau ein Bild zeigt (sonst verstellen sie die leere Fläche)."""
        for a in self.aktion_zoom:
            a.setEnabled(self.vorschau.hat_bild())

    def _ueber(self):
        QMessageBox.about(self, "Über Bindify", f"Bindify {bindify_qt.__version__}")

    # ------------------------------------------------------------------ Ansichten
    @property
    def aktive_ansicht(self):
        return self._aktive

    def ansicht_waehlen(self, name):
        self._vorschau_verwerfen()
        alt = getattr(self, "_aktive", None)
        if alt is not None:
            self._leistenbreiten[alt.name] = self._leistenbreite()
            if alt.name != name:
                alt.deaktiviert()
        a = self._aktive = self.ansichten[name]
        self._ruhe += 1                                    # ``aktiviert`` kann das Modell ändern: erst danach eine Vorschau
        try:
            for aktion in self.ansicht_aktionen:
                aktion.setChecked(aktion.data() == name)
            for art, aktion in self.aktion_rendern.items():
                aktion.setText(a.rendern_text(art))
                aktion.setVisible(art == "vorschau" or art in RENDERN_TEXTE.get(a.name, RENDERN_TEXTE["boegen"]))
            self.leiste.setCurrentWidget(self._leisten[name])
            self._leistenbreite_setzen(self._leistenbreiten.get(name) or a.leiste_breite)
            self.mitte.setCurrentWidget(self._mitten[name] or self.vorschau)
            self.inspektor.setze_ansicht(a.inspektor_teile(), a.inspektor_versteckt(), a.inspektor_titel(),
                                         format_hinweis=a.format_hinweis)
            self.inspektor.rezepte_zeigen(a.rezepte, a.rezept_ansicht)
            a.aktiviert()                                  # vor dem Vorher-Bild: die Ansicht steht dann fertig da (MED-31)
            self._ziel_bogen_setzen()
            self.vorschau.setze_nachher(self._nachher.get(name))       # jede Ansicht zeigt nur ihr eigenes Ergebnis
            self._vorher_zeigen()
            self.aktionen_aktualisieren()
            self._info_aktualisieren()
        finally:
            self._ruhe -= 1
        self.vorschau_anfordern()

    def _auto_verhaeltnis(self):
        """Breite/Höhe des Bildes im Format „Auto“, wie der Renderer es rechnet (Repro, offener Bogen); sonst ``None``
        (dann gilt 3:2)."""
        if self._aktive.name != "boegen" or self.buch is None or not hasattr(self.buch, "page_w_mm"):
            return None
        e = self.einst.fuer_bogen(self.bogen)
        if e.bild.format.strip().lower() != "auto" or e.bild.look != "repro" or e.cover.ansicht != "none":
            return None
        return round(auto_verhaeltnis(self.buch.page_w_mm, self.buch.page_h_mm, e.seiten.ueberstand_mm,
                                      e.bild.buchgroesse / 100.0), 4)

    def _rahmen_schluessel(self):
        return (self.einst.bild.format, self._aktive.hintergrund(), self.einst.export.dateiformat,
                self._auto_verhaeltnis())

    def _vorher_rahmen_setzen(self):
        """„Vorher“ im Bildformat des Exports zeigen (Format, Hintergrund, Dateiformat wie bei „Nachher“)."""
        self._rahmen = self._rahmen_schluessel()
        roh = self._vorher_roh
        format_, hintergrund, dateiformat, auto_v = self._rahmen
        self.vorschau.setze_vorher(None if roh is None else pil_zu_qimage(
            gerahmt(roh, format_, hintergrund, dateiformat, auto_verhaeltnis=auto_v)))
        self._hilfslinien()

    def _ziehen_feld(self, pfad):
        self._linien_pfad = pfad or None
        if pfad and self._vorher_roh is not None and self._aktive.hilfslinien(pfad) and self.vorschau.modus == "nachher":
            self.vorschau.zeige("vorher")                  # die Linien gehören zu „Vorher“: beim Ziehen dorthin wechseln
        self._hilfslinien()

    def _hilfslinien(self):
        """Linien der aktiven Ansicht für das gezogene Feld über „Vorher“ legen (Bildpixel der gerahmten Vorschau)."""
        linien = []
        roh = self._vorher_roh
        if self._linien_pfad and roh is not None and self._rahmen:
            b, h, x, y, w, hh = rahmen_geometrie(roh.width(), roh.height(), self._rahmen[0],
                                                 auto_verhaeltnis=self._rahmen[3])
            for achse, anteil, raum in self._aktive.hilfslinien(self._linien_pfad):
                links, oben, breit, hoch = (x, y, w, hh) if raum == "seite" else (0, 0, b, h)
                if achse == "r":                           # Rechteck mittig: (Anteil der Breite, Breite/Höhe des Rechtecks)
                    anteil_b, verhaeltnis = anteil
                    rb, rh = anteil_b * breit, anteil_b * breit / verhaeltnis
                    x0, y0 = links + (breit - rb) / 2, oben + (hoch - rh) / 2
                    x1, y1 = x0 + rb, y0 + rh
                    linien += [(x0, y0, x1, y0), (x1, y0, x1, y1), (x1, y1, x0, y1), (x0, y1, x0, y0)]
                    continue
                linien.append((links + anteil * breit, oben, links + anteil * breit, oben + hoch) if achse == "v"
                              else (links, oben + anteil * hoch, links + breit, oben + anteil * hoch))
        self.vorschau.hilfslinien_setzen(linien)

    def _rahmen_pruefen(self):
        """Nur wenn sich Format, Hintergrund oder Dateiformat ändern, neu rahmen (das rohe Bild bleibt stehen)."""
        if self._vorher_roh is not None and self._rahmen != self._rahmen_schluessel():
            self._vorher_rahmen_setzen()

    def _info_aktualisieren(self, *_):
        """Rechts in der Statuszeile: während eines Exports, wo der Render steht („Rendere Bogen 5 von 24“), sonst was
        die aktive Ansicht gerade zeigt (Bogen, Format, Anzahl Broschüren)."""
        self.info_label.setText(self._position_text() if self._export_laeuft else self._aktive.statusinfo())
        o = self.einst.als_render_optionen(0)
        fmt = "Auto" if str(o["format"]).strip().lower() == "auto" else o["format"]
        self.vorschau.format_setzen(f"{fmt} · {self.einst.export.dateiformat} · {o['pixels']} px")

    def _leistenbreite(self):
        return self.centralWidget().sizes()[0]

    def _leistenbreite_setzen(self, breite):
        teiler = self.centralWidget()
        gesamt = sum(teiler.sizes())
        breite = max(0, self.leiste.minimumWidth(), min(int(breite), gesamt - 240))
        teiler.setSizes([breite, max(0, gesamt - breite)])

    def _ziel_bogen_setzen(self):
        self.inspektor.ziel_bogen = self._aktive.inspektor_bogen()

    # ------------------------------------------------------------------ PDF, Bogen, Projekt
    def dragEnterEvent(self, ev):
        mime = ev.mimeData()
        ev.setAccepted(bool(oeffnbar(mime) or projekt_pfade(mime)))

    def dropEvent(self, ev):
        mime = ev.mimeData()
        projekte, pfade = projekt_pfade(mime), datei_pfade(mime) if oeffnbar(mime) else []
        ev.setAccepted(bool(projekte or pfade))
        if projekte:                                       # ein Projekt ersetzt alles: es geht vor abgelegten PDFs
            self.projekt_laden(projekte[0])
        elif pfade:
            self.pdfs_ablegen(pfade)

    def dateien_oeffnen(self, pfade):
        """Dateien aus dem System (Kommandozeile, Dock, Doppelklick): ein Projekt wird geladen (es geht vor, wie beim
        Ablegen); sonst alle zusammen wie Ablegen, so werden mehrere Bilder EINE Bildfolge."""
        pfade = list(pfade)
        projekte = [p for p in pfade if p.lower().endswith(PROJEKT_ENDUNGEN)]
        if projekte:
            self.zuletzt_oeffnen(projekte[0])
        elif pfade:
            self.pdfs_ablegen(pfade)

    def pdfs_ablegen(self, pfade):
        """PDFs oder Bilder wurden abgelegt oder gewählt (Fenster, Drop-Fläche, „PDF öffnen“). ``buch.quellen`` macht
        daraus Bücher (alle Bilder zusammen eines). Die aktive Ansicht darf sie selbst verwenden (Anordnung: je Buch
        eine Broschüre, die Bögen bleiben unberührt); sonst wird das erste das Buch."""
        if not pfade:
            return
        try:
            pfade = buchquellen(pfade)
        except ValueError as e:
            self.meldung(str(e), fehler=True)
            return
        if self._aktive.pdfs_abgelegt(list(pfade)):
            return
        self.pdf_abgelegt.emit(pfade[0])
        if len(pfade) > 1 and self.pdf == pfade[0]:
            self.meldung("Es wird nur das erste PDF geladen. Mehrere PDFs lassen sich in der Ansicht „Anordnung“ ablegen.")

    @property
    def pdf_name(self):
        return os.path.splitext(os.path.basename(quelle_pfade(self.pdf)[0]))[0] if self.pdf else "bindify"

    def meldung(self, text, fehler=False, details=None):
        """Nicht-modale Rückmeldung in der Statuszeile; ``details``: voller Text als Tooltip."""
        stil.eigenschaft(self.statuszeile, "fehler", bool(fehler))
        self.statuszeile.setText(text)
        self.statuszeile.setToolTip(f"<pre>{html.escape(details)}</pre>" if details else "")

    def _pdf_waehlen(self):
        """„PDF öffnen“ (Menü, Klick auf die Drop-Fläche): wie Ablegen, die aktive Ansicht entscheidet."""
        self.pdfs_ablegen(self.dialoge.dateien_oeffnen(self))

    def pdf_laden(self, pfad):
        try:
            buch = self._buch_lader(pfad)
        except Exception as e:
            self.meldung(f"„{quelle_name(pfad)}“ lässt sich nicht öffnen: {e}", fehler=True)
            return False
        self._vorschau_verwerfen()
        alt, self.buch, self.pdf, self.bogen = self.buch, buch, pfad, 0
        self._buch_freigeben(alt)
        self.markierungen.clear()
        self._abweichungen_leeren()
        self.merker.zuletzt_merken(pfad)
        self.dialoge.startordner = os.path.dirname(os.path.abspath(quelle_pfade(pfad)[0]))
        self.merker.ordner_merken(self.dialoge.startordner)
        self.setWindowTitle(f"Bindify – {quelle_name(pfad)}")
        self.titel_label.setText(quelle_name(pfad))
        self.vorschau.setze_nachher(None)
        self.inspektor.synchronisieren()                   # „Auto (49 mm)“ rechnet mit der Seite des neuen Buchs
        self.meldung(f"{quelle_name(pfad)}: {boegen.anzahl(buch)} Bögen")
        self.buch_geaendert.emit()
        self.bogen_geaendert.emit(0)
        self._ziel_bogen_setzen()
        self._vorher_zeigen()
        self.aktionen_aktualisieren()
        self.vorschau_anfordern()
        return True

    def _buch_freigeben(self, buch):
        """Datei des abgelösten Buchs freigeben (Windows sperrt sonst das PDF). Während eines Exports nicht: der
        Export hält dieses Buch noch."""
        if buch is None or buch is self.buch or self._export_laeuft:
            return
        if any(e.quelle.get("buch") is buch for e in self._warteschlange):
            return                                     # ein wartender Auftrag rendert dieses Buch noch
        schliessen = getattr(buch, "close", None)
        if schliessen is not None:
            schliessen()

    def _buch_entladen(self):
        """Kein Buch mehr (Projekt ohne auffindbares PDF): Fenster, Titel und Ansichten wie ohne geladenes PDF."""
        alt, self.buch, self.pdf, self.bogen = self.buch, None, None, 0
        self._buch_freigeben(alt)
        self.markierungen.clear()
        self.setWindowTitle("Bindify")
        self.titel_label.setText("Bindify")
        self.vorschau.setze_nachher(None)
        self.inspektor.synchronisieren()
        self.buch_geaendert.emit()
        self.bogen_geaendert.emit(0)
        self._ziel_bogen_setzen()                          # wie pdf_laden: kein alter Bogen, kein altes Vorher-Bild
        self._vorher_zeigen()

    def _abweichungen_leeren(self):
        """Eigene Einstellungen je Bogen gehören zum alten Buch; globale bleiben. Ein Rückgängig-Schritt."""
        if not self.einst.abweichungen:
            return
        self.ziehen_beginnen()
        try:
            for i in list(self.einst.abweichungen):
                self.verlauf.abweichung_entfernen(i)
        finally:
            self.ziehen_beenden()

    def _seitenmasse(self):
        """(Breite, Höhe) einer Buchseite in mm für den Format-Hinweis im Inspektor; None ohne Buch."""
        b = getattr(self, "buch", None)
        if b is None or not hasattr(b, "page_w_mm"):
            return None
        return b.page_w_mm, b.page_h_mm

    def bogen_setzen(self, i):
        if self.buch is None:
            return
        i = max(0, min(int(i), boegen.anzahl(self.buch) - 1))
        if i == self.bogen:
            return
        self._vorschau_verwerfen()
        self.bogen = i
        self._nachher.pop(self._aktive.name, None)
        self.vorschau.setze_nachher(None)
        self.bogen_geaendert.emit(i)
        self._ziel_bogen_setzen()
        self._vorher_zeigen()
        self.vorschau_anfordern()

    def _vorher_zeigen(self):
        self.vorher_zeigen()

    def vorher_zeigen(self, wechseln=True):
        """Vorher-Bild und Hinweis der aktiven Ansicht neu setzen; ``wechseln``: auch auf „Vorher“ umschalten."""
        a = self._aktive
        bild = a.vorher_bild() if a.hat_inhalt() else None
        self._vorher_roh = bild
        self._vorher_rahmen_setzen()
        self.vorschau.platzhalter_setzen(VORSCHAU_LEER if bild is None and a.hat_inhalt() else "")
        if wechseln:
            self.vorschau.zeige("vorher")

    def projekt_speichern(self):
        vorschlag = (os.path.join(os.path.dirname(quelle_pfade(self.pdf)[0]), self.pdf_name + ".bindify") if self.pdf
                     else "Projekt.bindify")                # Bildfolge: Ordner des ersten Bildes
        pfad = self.dialoge.projekt_speichern(self, vorschlag)
        if not pfad:
            return
        try:
            projektdatei.speichern(projektdatei.Projekt(self.pdf, self.einst, sorted(self.markierungen),
                                                        self.anordnung), pfad)
        except (OSError, TypeError, ValueError) as e:
            self.meldung(f"Projekt nicht gespeichert: {e}", fehler=True)
            return
        self.merker.zuletzt_merken(pfad)
        self.meldung(f"Projekt gespeichert: {os.path.basename(pfad)}")

    def projekt_oeffnen(self):
        pfad = self.dialoge.projekt_oeffnen(self)
        if pfad:
            self.projekt_laden(pfad)

    def projekt_laden(self, pfad):
        """Projekt (``*.bindify``) oder alte Anordnung (``*.bindify.json``) öffnen. Einstellungen und Anordnung sind
        zusammen EIN Rückgängig-Schritt. Eine alte Anordnung bringt keine Einstellungen mit: die bleiben, wie sie sind."""
        try:
            p = projektdatei.laden(pfad)
        except (OSError, ValueError) as e:
            self.meldung(f"Projekt lässt sich nicht öffnen: {e}", fehler=True)
            return False
        pdf_fehlt = bool(p.pdf) and not quelle_vorhanden(p.pdf)
        self.ziehen_beginnen()                             # ein Rückgängig-Schritt, eine Vorschau für alles zusammen
        try:
            geladen = bool(p.pdf) and not pdf_fehlt and self.pdf_laden(p.pdf)     # zuerst: sonst rechnet die Vorschau fürs alte PDF
            if not geladen and not p.nur_anordnung:
                self._buch_entladen()                      # kein (lesbares) PDF im Projekt: das alte Buch passt nicht dazu
            if not p.nur_anordnung:
                p.boegen_umstellen(self.buch)               # alte Projekte: Bogenindizes auf die Folge Vorderseite … Rückseite
                self.verlauf.ersetzen(p.einstellungen)
            self.anordnung = p.anordnung
            for a in self.ansichten.values():              # vor der Vorschau, die ziehen_beenden anfordert
                a.projekt_geladen(p)
            n = boegen.anzahl(self.buch) if self.buch is not None else 0
            self.markierungen.clear()                      # vor jeder Anzeige auf gültige Bögen begrenzen
            self.markierungen.update(i for i in p.markierungen if type(i) is int and 0 <= i < n)
        finally:
            self.ziehen_beenden()
        if pdf_fehlt:
            self.meldung(f"PDF nicht gefunden: {quelle_name(p.pdf)}", fehler=True, details=p.pdf)
        if p.anordnung and not p.pdf and "anordnung" in self.ansichten and self._aktive.name != "anordnung":
            self.ansicht_waehlen("anordnung")
        self.aktionen_aktualisieren()
        self.merker.zuletzt_merken(pfad)
        return True

    # ------------------------------------------------------------------ Zuletzt geöffnet
    def _zuletzt_aufbauen(self):
        m = self.zuletzt_menue
        m.clear()
        liste = self.merker.zuletzt()
        for pfad in liste:
            a = m.addAction(quelle_name(pfad))
            a.setToolTip(pfad)
            a.setStatusTip(pfad)
            a.triggered.connect(lambda _c=False, pfad=pfad: self.zuletzt_oeffnen(pfad))
        if not liste:
            m.addAction("Keine Einträge").setEnabled(False)
            return
        m.addSeparator()
        m.addAction("Liste leeren").triggered.connect(lambda _c=False: self.merker.zuletzt_leeren())

    def zuletzt_oeffnen(self, pfad):
        """Zuletzt geöffnet oder Datei aus dem System: Projekt laden, sonst wie Ablegen (die aktive Ansicht entscheidet)."""
        if not quelle_vorhanden(pfad):
            self.meldung(f"„{quelle_name(pfad)}“ gibt es nicht mehr.", fehler=True)
        elif pfad.lower().endswith(PROJEKT_ENDUNGEN):
            self.projekt_laden(pfad)
        else:
            self.pdfs_ablegen(quelle_pfade(pfad))

    # ------------------------------------------------------------------ Zusatzzustand im Verlauf
    def _anordnung_holen(self):
        """Anordnung für den Verlauf: ohne ``global`` (das kommt aus den Einstellungen, ändert sich also von selbst)."""
        return None if self.anordnung is None else {k: copy.deepcopy(v) for k, v in self.anordnung.items()
                                                    if k != "global"}

    def _anordnung_setzen(self, wert):
        alt = (self.anordnung or {}).get("global")
        self.anordnung = None if wert is None else {**copy.deepcopy(wert), **({"global": alt} if alt else {})}

    # ------------------------------------------------------------------ Einstellungen, Verlauf
    def _regler_bewegt(self, pos):
        """Lüfterregler gezogen: Lüftergrenze setzen (ein Zug = ein Schritt); gilt sofort, auch beim Rendern."""
        grenze = regler_zu_grenze(pos)
        if grenze != self.einst.export.luefter_grenze:
            self.verlauf.aendern("export.luefter_grenze", grenze, gruppe="luefterregler")
        else:
            self._regler_nachstellen(nur_text=True)

    def _regler_nachstellen(self, *_a, nur_text=False):
        """Schieber und Werttext nach den Einstellungen; beim Ziehen bleibt der Griff, wo die Maus ist."""
        e = self.einst.export
        if not nur_text and not self.tempo_regler._zieht:
            self.tempo_regler.setze_position(grenze_zu_regler(e.luefter_grenze))
        prozent = e.luefter_grenze
        m = self._luefter_messung
        self.tempo_regler.setze_wert_text(f"{prozent} %")
        self.tempo_regler.setze_marke(m[0] / m[1] if m else None)
        self.tempo_regler.setToolTip(regler_wert_tipp(prozent, m) + "\n\n" + TEMPO_REGLER_TIPP)

    def _luefter_bremst(self):
        """True, solange der Lüfter-Regler Blender in den letzten LUEFTER_BREMST_S angehalten hat (für die Statuszeile:
        man sieht, dass die Grenze greift)."""
        jetzt, summe = time.monotonic(), plattform.angehalten_s()
        if summe > self._angehalten_zuletzt:
            self._bremst_bis = jetzt + LUEFTER_BREMST_S
        self._angehalten_zuletzt = summe
        return jetzt < self._bremst_bis

    def _luefter_anzeigen(self):
        """Timer: Drehzahl lesen (nutzt eine frische Messung des Takt-Reglers mit) und den Werttext erneuern."""
        self._luefter_messung = plattform.luefter_aktuell(LUEFTER_TAKT_MS / 1000)
        self._regler_nachstellen(nur_text=True)

    def _ohne_tempo(self):
        """Einstellungen ohne die Geräteeinstellungen (Tempo, Lüftergrenze): ändern sich nur diese, bleibt das Bild gleich."""
        d = self.einst.als_dict()
        for pfad in GERAETEFELDER:
            d["werte"].pop(pfad, None)
        return d

    def _tempo_pruefen(self):
        """Lüftergrenze aus den Einstellungen an plattform geben (der Takt-Regler liest sie bei jeder Messung, sie gilt
        also sofort, auch beim Rendern), Tempo auf OBERFLAECHE_TEMPO halten, Regler nachstellen. True bei Änderung."""
        geaendert = False
        if plattform.TEMPO != OBERFLAECHE_TEMPO:
            plattform.tempo_setzen(OBERFLAECHE_TEMPO)
            geaendert = True
        prozent = self.einst.export.luefter_grenze
        if prozent / 100 != plattform.LUEFTER_GRENZE:
            plattform.luefter_grenze_setzen(prozent)
            geaendert = True
        self._regler_nachstellen()
        return geaendert

    def _geaendert(self):
        self._aenderungen += 1
        vorher, self._stand_ohne_tempo = self._stand_ohne_tempo, self._ohne_tempo()
        nur_tempo = self._tempo_pruefen() and vorher == self._stand_ohne_tempo     # gleiches Bild: nicht neu rechnen
        self.aktionen_aktualisieren()
        self._hilfslinien()                            # Schieber wird gezogen: Linie wandert mit
        self.einstellungen_geaendert.emit()
        if not nur_tempo:
            self.vorschau_anfordern()

    def ziehen_beginnen(self):
        """Drag-Geste beginnt (Schieber, Grundriss, Raster): bis ``ziehen_beenden`` entsteht ein Rückgängig-Schritt und
        keine Vorschau."""
        if not self._ziehen:
            self._ziehen_start = self._aenderungen
        self._ziehen += 1
        self.verlauf.gruppe_beginnen()

    def ziehen_beenden(self):
        """Geste zu Ende. Nur wenn sie etwas geändert hat, melden die Ansichten sich neu und rechnet die Vorschau
        neu (ein Klick oder ein verworfener Zug lässt alles stehen, MED-31)."""
        self.verlauf.gruppe_beenden()
        self._ziehen = max(0, self._ziehen - 1)
        if not self._ziehen:
            self.aktionen_aktualisieren()
            if self._aenderungen != self._ziehen_start:
                self.einstellungen_geaendert.emit()
                self.vorschau_anfordern()

    def aktionen_aktualisieren(self):
        """Rückgängig/Wiederholen und die Einträge des Rendern-Menüs nach dem Zustand neu freigeben bzw. sperren."""
        self.aktion_rueckgaengig.setEnabled(self.verlauf.kann_rueckgaengig)
        self.aktion_wiederholen.setEnabled(self.verlauf.kann_wiederholen)
        a = getattr(self, "_aktive", None)
        for art, aktion in self.aktion_rendern.items():
            aktion.setEnabled(bool(a and a.kann(art)) and not self._gesperrt(art))
        self.rendern_knopf.setEnabled(any(x.isEnabled() for x in self.aktion_rendern.values()))

    # ------------------------------------------------------------------ Rendern
    def _gesperrt(self, art):
        """Während eines Exports kommt jeder Render in die Warteschlange; nur die Vorschau ist gesperrt."""
        return self._export_laeuft and art == "vorschau"

    @property
    def dienst(self):
        if self._dienst is None:
            self._dienst = self._dienst_fabrik(**self._rueckrufe())
        return self._dienst

    def _rueckrufe(self):
        b = self._bruecke
        return dict(fortschritt=b.fortschritt.emit, fertig=b.fertig.emit, fehler=b.fehler.emit,
                    abgebrochen=b.abgebrochen.emit, cpu_hinweis=b.cpu.emit)

    def _hinweis_setzen(self, text=""):
        """Hinweis über der Vorschau; der CPU-Hinweis bleibt dabei stehen, solange Blender auf der CPU rechnet."""
        self._hinweis_text = text
        self.vorschau.hinweis_setzen("  ·  ".join(t for t in (text, CPU_TEXT if self._cpu_modus else "") if t))

    def _vorschau_verwerfen(self):
        """Eine laufende oder wartende Vorschau gilt als veraltet (anderer Bogen, anderes PDF, andere Ansicht): ihr
        Ergebnis erscheint nicht mehr, der Blender-Prozess wird frei."""
        if self._vorschau_ticket is None:
            return
        self._vorschau_ticket = None
        if self._dienst is not None and not self._export_laeuft:
            self._dienst.abbrechen()
            self._vorschau_beendet()

    def vorschau_anfordern(self, erzwingen=False):
        """Vorschau neu rechnen (entprellt im Dienst). Ohne ``erzwingen`` nur bei eingeschalteter Automatik und nicht
        mitten in einer Drag-Geste."""
        a = getattr(self, "_aktive", None)
        if a is None or not a.kann("vorschau") or self._ziehen or self._ruhe or self._schliesst:
            return
        if self._export_laeuft:
            self._vorschau_nachholen = True            # nach dem Export einmal nachholen (_export_beendet)
            return
        if not (erzwingen or self.aktion_auto_vorschau.isChecked()):
            return
        auftraege = self._aktive.auftraege("vorschau")
        if not auftraege:
            return
        ticket = self.dienst.vorschau(auftraege[0])
        if ticket is None:
            return
        self._vorschau_ticket, self._vorschau_ansicht = ticket, a.name
        self.abbrechen_knopf.setEnabled(True)
        self.abbrechen_knopf.show()                    # schon während der Entprellung abbrechbar (LOW-22)
        self._hinweis_setzen("Vorschau wird gerechnet …")

    def rendern(self, art):
        a = self._aktive
        if not a.kann(art) or self._gesperrt(art):
            return
        if art == "vorschau":
            alt = self._vorschau_ticket
            self.vorschau_anfordern(erzwingen=True)
            self._nachher_zeigen = self._vorschau_ticket not in (None, alt)    # nur diese ausdrücklich gewollte Vorschau schaltet um
            return
        if not (a.buch_auftrag() if art == "buch" else a.auftraege(art)):
            return
        # Erst „Exportieren“ (Dateiart, Verwendung), dann Ort und Name. PDF nur, wo die Ansicht es kann. Markierte und
        # Ganzes Buch als Bilder: Ordner des Ziels, der Name ist der Anfang der Dateinamen.
        wahl = self._export_dialog_oeffnen(a.dateiformate, art)
        if not wahl:
            return
        fmt, groesse, ziel_mb, *rest = wahl
        kappe, anpassen = (list(rest) + [None, None])[:2]
        self.merker.wert_setzen("groesse", groesse)
        self.merker.wert_setzen("ziel_mb", ziel_mb)
        if anpassen is not None:
            self.merker.wert_setzen("pixel_anpassen", bool(anpassen))
        vorschlag = {"bogen": a.dateiname("bogen", ""), "markierte": f"{self.pdf_name}_bogen"}.get(art, self.pdf_name)
        ziel = self.dialoge.ziel_datei(self, vorschlag, a.dateiformate, fmt)
        if not ziel:
            return
        fmt = ENDUNG_FORMAT[os.path.splitext(ziel)[1].lower()]      # eine getippte Endung gewinnt
        self._format_merken(fmt)                       # vor den Aufträgen: sie lesen das Format aus den Einstellungen
        quelle = self._quelle(a, art)
        if quelle is not None:
            self._export_starten(self._eintrag_bauen(quelle, (fmt, groesse, ziel_mb, kappe), ziel))

    def _quelle(self, a, art, bogen=None, markierungen=None):
        """Schnappschuss eines Render-Auftrags der Ansicht ``a`` (Aufträge mit den jetzigen Einstellungen, noch ohne
        Kodierung). ``bogen``/``markierungen``: für diese Bögen statt der gewählten (Zentrum: „Aktuelle
        Einstellungen“). None, wenn es nichts zu rendern gibt."""
        alt = self.bogen, self.markierungen
        if bogen is not None:
            self.bogen = bogen
        if markierungen is not None:
            self.markierungen = set(markierungen)
        try:
            auftraege = a.buch_auftrag() if art == "buch" else a.auftraege(art)
            b, m = self.bogen, sorted(self.markierungen)
        finally:
            self.bogen, self.markierungen = alt
        if not auftraege:
            return None
        if art == "buch":
            titel = "Ganzes Buch"
        elif art == "markierte":
            titel = ("Bogen " if len(m) == 1 else "Bögen ") + ", ".join(str(i + 1) for i in m)
        elif a.name == "boegen":
            titel = f"Bogen {b + 1}"
        else:
            titel = a.rendern_text(art).rstrip(" …")
        return dict(ansicht=a.name, ansicht_titel=a.titel, art=art, buch=self.buch, bogen=b, markierungen=m,
                    pdf_name=self.pdf_name if self.buch is not None and a.name != "anordnung" else "",
                    formate=tuple(a.dateiformate), titel=titel, auftraege=auftraege)

    def _eintrag_bauen(self, q, wahl, wahl_ziel, nummer=None):
        """Eintrag der Warteschlange aus Schnappschuss ``q``, (Format, Größe, Ziel-MB) und dem Pfad aus dem
        Speichern-Dialog. Kopiert die Aufträge: derselbe Schnappschuss lässt sich mit anderer Wahl neu bauen.
        Markierte und Ganzes Buch als Bilder: Ordner des Ziels, der Name ist der Anfang der Dateinamen."""
        from bindify.render_dienst import buch_schaetzen, dauer_schaetzen
        fmt, groesse, ziel_mb, kappe = (tuple(wahl) + (None,))[:4]     # kappe: Pixel-Vorschlag zur Zielgröße
        kod = self._kodierung_fuer(fmt, groesse, ziel_mb)
        info = dict(ziel_mb=kod.get("ziel_mb"), endung=ENDUNGEN[fmt])
        stamm = os.path.splitext(os.path.basename(wahl_ziel))[0]
        art, buch, ziel = q["art"], q["buch"], wahl_ziel
        eta = getattr(self.dienst, "eta", {})
        if art == "buch":
            auftrag = dict(q["auftraege"], optionen=dict(q["auftraege"]["optionen"]), als_pdf=fmt == "PDF")
            auftrag["optionen"].update(kod)
            if kappe and fmt in MIT_GROESSE:
                auftrag["optionen"]["pixels"] = min(int(auftrag["optionen"].get("pixels") or kappe), int(kappe))
            if fmt != "PDF":
                auftrag["optionen"].update(prefix=f"{stamm}_Bogen", endung=ENDUNGEN[fmt])
                ziel = os.path.dirname(ziel)
            info["position"] = (list(range(1, boegen.anzahl(buch) + 1)), True)
            dauer = buch_schaetzen(eta, buch, auftrag["per_bogen"], auftrag["optionen"])

            def start():
                return self.dienst.ganzes_buch(buch, ziel, **auftrag)
        else:
            auftraege = [copy.copy(x) for x in q["auftraege"]]
            for x in auftraege:
                x.optionen = dict(x.optionen)
                if getattr(x, "anordnung", None) is not None:
                    x.optionen["kodierung"] = kod      # render_anordnung: eigener Parameter
                else:
                    x.optionen.update(kod)
                if kappe and fmt in MIT_GROESSE:
                    k = "pixel" if getattr(x, "anordnung", None) is not None else "pixels"   # Anordnung: deutscher Schlüssel
                    x.optionen[k] = min(int(x.optionen.get(k) or kappe), int(kappe))
            if art == "markierte":
                for i, x in zip(q["markierungen"], auftraege):
                    x.dateiname = f"{stamm}{i + 1:03d}{ENDUNGEN[fmt]}"
                ziel = os.path.dirname(ziel)
                info["position"] = ([i + 1 for i in q["markierungen"]], False)
            elif q["ansicht"] == "boegen":
                info["position"] = ([q["bogen"] + 1], False)
            else:
                info["position"] = (None, q["ansicht_titel"])
            dauer = sum(dauer_schaetzen(eta, x.optionen) for x in auftraege)

            def start():
                return self.dienst.export(auftraege, ziel)
        info.update(ziel=ziel, ordner=ziel != wahl_ziel)
        if nummer is None:
            self._schlange_nummer += 1
            nummer = self._schlange_nummer
        return Eintrag(nummer=nummer, titel=q["titel"], start=start, dauer=dauer, info=info, ganz=art == "buch",
                       wahl=(fmt, groesse, ziel_mb, kappe), wahl_ziel=wahl_ziel, quelle=q)

    def _export_dpi_text(self, groesse, kappe=None):
        """Effektive Pixel und Seiten-DPI für das Export-Fenster („4000 px · ca. 198 dpi je Seite“); ``kappe``: mit
        weniger Pixeln rendern (Vorschlag zur Zielgröße angenommen)."""
        o = self.einst.als_render_optionen(self.bogen if self._aktive.name == "boegen" else 0)
        px = kodierung.effektive_pixel(o["pixels"], groesse)
        if kappe:
            px = min(px, int(kappe))
        w_mm = getattr(self.buch, "page_w_mm", None) if self._aktive.name == "boegen" else None
        dpi = kodierung.seiten_dpi(w_mm, px, self.einst.bild.buchgroesse / 100.0) if w_mm else None
        return f"{px} px · ca. {dpi} dpi je Seite" if dpi else f"{px} px lange Kante"

    def _export_dialog_oeffnen(self, formate, art, wahl=None, eltern=None):
        """Ruft ``dialoge.export_waehlen`` auf; ``dpi_info`` wird nur übergeben, wenn die Dialog-Nahtstelle es kennt.
        ``wahl``: (Format, Größe, Ziel-MB) vorbelegen (Ändern in der Warteschlange); sonst das zuletzt Gewählte."""
        if wahl:
            args = (eltern or self, formate, wahl[0] if wahl[0] in formate else formate[0],
                    kodierung.normalisiere_groesse(wahl[1]), wahl[2], art)
        else:
            args = (self, formate, self._standard_format(formate),
                    kodierung.normalisiere_groesse(self.merker.wert("groesse", kodierung.STANDARD_GROESSE)),
                    self.merker.wert("ziel_mb", kodierung.STANDARD_ZIEL_MB), art)
        try:
            return self.dialoge.export_waehlen(
                *args, dpi_info=self._export_dpi_text, pixel_vorschlag=lambda fmt, mb: self._pixel_vorschlag(fmt, mb, art),
                pixel_anpassen=bool(self.merker.wert("pixel_anpassen", True)))
        except TypeError:
            return self.dialoge.export_waehlen(*args)

    def _pixel_vorschlag(self, fmt, ziel_mb, art):
        """(eingestellte Pixel, vorgeschlagene lange Kante oder None) für eine Zielgröße: so viele Pixel, wie nach dem
        Render in ``ziel_mb`` passen (``kodierung.vorschlag_pixel``). Ganzes Buch als PDF: alle Bögen teilen sich die
        Zielgröße."""
        px = self.einst.als_render_optionen(self.bogen if self._aktive.name == "boegen" else 0)["pixels"]
        if not px or fmt not in MIT_GROESSE:
            return px, None
        try:
            v = seitenverhaeltnis(self.einst.bild.format)
        except (ValueError, TypeError):
            v = 1.5
        bilder = boegen.anzahl(self.buch) if art == "buch" and fmt == "PDF" and self.buch is not None else 1
        return px, kodierung.vorschlag_pixel(px, ziel_mb, bilder, v, pdf=fmt == "PDF")

    def _kodierung_fuer(self, fmt, groesse, ziel_mb):
        """Nur die Kodier-Optionen, die für ``fmt`` und ``groesse`` tatsächlich gelten."""
        alle = kodierung.optionen(groesse, ziel_mb, self.einst.export.jpeg_qualitaet)
        kod = {}
        if alle.get("min_pixel"):
            kod["min_pixel"] = alle["min_pixel"]
        if fmt in MIT_GROESSE:
            for k in ("jpeg_quality", "jpeg_subsampling", "lange_kante_max", "ziel_mb"):
                kod[k] = alle[k]
            if fmt == "PDF" and alle.get("pdf_verlustfrei"):
                kod["pdf_verlustfrei"] = True
        elif fmt == "WebP":
            kod["webp_quality"] = alle["webp_quality"]
            kod["webp_lossless"] = alle["webp_lossless"]
        elif fmt == "AVIF":
            kod["avif_quality"] = alle["avif_quality"]
        return kod

    def _standard_format(self, formate):
        """Vorgewählter Dateityp: das zuletzt gewählte Format, wenn die Ansicht es kann, sonst das erste."""
        f = self.einst.export.dateiformat
        return f if f in formate else formate[0]

    def _format_merken(self, fmt):
        """Gewähltes Format ist der neue Standard: in den Einstellungen (Projekt, Vorschau „wie Export“) ohne eigenen
        Verlaufsschritt und app-weit im Merker (übersteht den Neustart)."""
        if self.einst.export.dateiformat != fmt:
            self.einst.setzen("export.dateiformat", fmt)
            self.einstellungen_geaendert.emit()        # Formatzeile und Rahmen von „Vorher“ nachziehen
        self.merker.wert_setzen("dateiformat", fmt)

    def schaetzung(self, art):
        """Geschätzte Dauer in s für „Rendern → art“ in der aktiven Ansicht (gemessene Dauern des Dienstes, je Tempo);
        None, wenn es nichts zu rendern gibt."""
        from bindify.render_dienst import buch_schaetzen, dauer_schaetzen
        a = getattr(self, "_aktive", None)
        if a is None or not a.kann(art):
            return None
        eta = getattr(self.dienst, "eta", {})
        if art == "buch":
            auftrag = a.buch_auftrag()
            return buch_schaetzen(eta, self.buch, auftrag["per_bogen"], auftrag["optionen"]) if auftrag else None
        auftraege = a.auftraege(art)
        return sum(dauer_schaetzen(eta, x.optionen) for x in auftraege) if auftraege else None

    def schaetzungen_zeigen(self):
        """Beim Öffnen des Rendern-Menüs: geschätzte Dauer je Eintrag als Tooltip und Statustipp,
        z. B. „Ganzes Buch: ca. 14 Min.“."""
        for art, aktion in self.aktion_rendern.items():
            s = self.schaetzung(art) if aktion.isVisible() and aktion.isEnabled() else None
            zeile = f"{aktion.text().rstrip(' …')}: ca. {dauer_text(s)}" if s is not None else ""
            aktion.setToolTip("\n".join(t for t in (zeile, TIPPS_RENDERN[art]) if t))
            aktion.setStatusTip(" – ".join(t for t in (zeile, TIPPS_RENDERN[art]) if t))

    def _export_starten(self, eintrag):
        """Export starten; läuft schon einer (oder ist die Warteschlange angehalten), kommt ``eintrag`` (Auftrag und
        Ziel stehen fest) in die Warteschlange und startet, wenn die vorigen fertig sind."""
        if self._export_laeuft or self._schlange_angehalten:
            self._warteschlange.append(eintrag)
            self._schlange_zeigen()
            if not self._export_laeuft:
                self.meldung(f"Warteschlange angehalten – „{eintrag.titel}“ wartet.")
            return
        ticket = eintrag.start()
        if ticket is None:
            self.meldung("Es läuft schon ein Export.", fehler=True)
            return
        self._vorschau_ticket = None                   # der Export hat die Vorschau abgelöst: kein Ereignis mehr
        self._export_ticket = ticket
        self._laufend = eintrag
        self._export_laeuft, self._ganz_laeuft = True, eintrag.ganz
        self._export_info = dict(eintrag.info, anteil=0.0, t0=time.time())
        self._ergebnis = None
        self.fertig_banner.hide()
        self.fortschritt_balken.setValue(0)
        self.fortschritt_balken.show()
        self.abbrechen_knopf.setEnabled(True)
        self.abbrechen_knopf.show()
        self._hinweis_setzen("")
        self.meldung("Rendert …")
        self._info_aktualisieren()
        self.aktionen_aktualisieren()
        self._schlange_zeigen()

    def _naechsten_starten(self):
        """Wartende starten, solange nichts läuft und die Warteschlange nicht angehalten ist."""
        while self._warteschlange and not self._export_laeuft and not self._schlange_angehalten:
            self._export_starten(self._warteschlange.popleft())

    def _schlange_zeigen(self):
        """Link „Warteschlange: n“ in der Statuszeile (während eines Renders immer, sonst nur mit Wartenden) und das
        Zentrum nachziehen."""
        n = len(self._warteschlange)
        dauer = sum(e.dauer for e in self._warteschlange if e.dauer)
        text = (f"Warteschlange: {n}" + (f" · ca. {dauer_text(dauer)}" if dauer else "")) if n else "Warteschlange"
        if self._schlange_angehalten and n:
            text += " · angehalten"
        self.schlange_label.setText(text)
        self.schlange_label.setVisible(n > 0 or self._export_laeuft)
        self.schlange_leeren_knopf.setVisible(n > 0)
        if self._schlange_fenster is not None:
            self._schlange_fenster.aktualisieren()

    def warteschlange_leeren(self):
        """Wartende Renders verwerfen; der laufende rendert weiter (Abbrechen beendet ihn)."""
        self._warteschlange.clear()
        self._schlange_zeigen()

    # ------------------------------------------------------------------ Warteschlangen-Zentrum
    @property
    def laufender_eintrag(self):
        return self._laufend if self._export_laeuft else None

    @property
    def schlange_angehalten(self):
        return self._schlange_angehalten

    def warteschlange_zeigen(self):
        """Das Warteschlangen-Zentrum öffnen (nicht modal) bzw. nach vorn holen."""
        if self._schlange_fenster is None:
            self._schlange_fenster = WarteschlangeFenster(self)
        self._schlange_fenster.aktualisieren()
        self._schlange_fenster.show()
        self._schlange_fenster.raise_()
        self._schlange_fenster.activateWindow()

    def schlange_anhalten(self, an):
        """Angehalten startet nach dem laufenden nichts Neues; aufgehoben geht es sofort weiter."""
        self._schlange_angehalten = bool(an)
        if not an and not self._export_laeuft:
            self._naechsten_starten()
        self._schlange_zeigen()

    def schlange_ordnen(self, nummern):
        """Neue Reihenfolge nach Eintragsnummern (Ziehen im Zentrum); nicht genannte bleiben hinten."""
        nach = {e.nummer: e for e in self._warteschlange}
        vorn = [nach.pop(n) for n in nummern if n in nach]
        self._warteschlange = deque(vorn + list(nach.values()))
        self._schlange_zeigen()

    def schlange_schieben(self, nummern, schritt):
        """Gewählte Einträge um einen Platz nach vorn (``schritt`` -1) oder hinten (+1)."""
        liste, wahl = list(self._warteschlange), set(nummern)
        reihen = range(len(liste)) if schritt < 0 else range(len(liste) - 1, -1, -1)
        for i in reihen:
            j = i + schritt
            if liste[i].nummer in wahl and 0 <= j < len(liste) and liste[j].nummer not in wahl:
                liste[i], liste[j] = liste[j], liste[i]
        self._warteschlange = deque(liste)
        self._schlange_zeigen()

    def schlange_zuerst(self, nummern):
        """Gewählte Einträge an die Spitze: sie starten direkt nach dem laufenden Render."""
        wahl = set(nummern)
        self._warteschlange = deque([e for e in self._warteschlange if e.nummer in wahl]
                                    + [e for e in self._warteschlange if e.nummer not in wahl])
        self._schlange_zeigen()

    def schlange_entfernen(self, nummern):
        wahl = set(nummern)
        self._warteschlange = deque(e for e in self._warteschlange if e.nummer not in wahl)
        self._schlange_zeigen()

    def _schlange_ersetzen(self, alt, neu):
        """``alt`` durch ``neu`` ersetzen, falls ``alt`` noch wartet (während eines Dialogs kann er gestartet sein)."""
        for i, e in enumerate(self._warteschlange):
            if e is alt:
                self._warteschlange[i] = neu
                return True
        return False

    def schlange_aendern(self, nummer, eltern=None):
        """Dateiart, Verwendung und Speicherort eines wartenden Auftrags neu wählen (dieselben Dialoge wie beim
        Rendern, mit seinen Werten vorbelegt). Bögen und Einstellungen bleiben."""
        e = next((x for x in self._warteschlange if x.nummer == nummer), None)
        if e is None:
            return False
        q = e.quelle
        wahl = self._export_dialog_oeffnen(q["formate"], q["art"], e.wahl, eltern)
        if not wahl:
            return False
        ziel = self.dialoge.ziel_datei(eltern or self, os.path.splitext(e.wahl_ziel)[0], q["formate"], wahl[0])
        if not ziel:
            return False
        fmt = ENDUNG_FORMAT[os.path.splitext(ziel)[1].lower()]
        kappe = wahl[3] if len(wahl) > 3 else None     # Pixel-Vorschlag zur Zielgröße angenommen
        if not self._schlange_ersetzen(e, self._eintrag_bauen(q, (fmt, wahl[1], wahl[2], kappe), ziel, nummer=e.nummer)):
            self.meldung(f"„{e.titel}“ läuft schon – die Änderung gilt nicht mehr.", fehler=True)
            return False
        self.meldung(f"„{e.titel}“ geändert.")
        self._schlange_zeigen()
        return True

    def schlange_uebernehmen(self, nummern):
        """Gewählte wartende Aufträge mit den Einstellungen neu bauen, die jetzt gelten (gleiche Bögen, gleiches Ziel).
        Geht nicht, wenn inzwischen ein anderes PDF geladen ist (außer Anordnung)."""
        wahl, geaendert, uebersprungen = set(nummern), 0, []
        for e in [x for x in self._warteschlange if x.nummer in wahl]:
            q = e.quelle
            a = self.ansichten.get(q["ansicht"])
            neu = None
            if a is not None and (q["ansicht"] == "anordnung" or q["buch"] is self.buch):
                neu = self._quelle(a, q["art"], q["bogen"], q["markierungen"])
            if neu is None:
                uebersprungen.append(e.titel)
                continue
            self._schlange_ersetzen(e, self._eintrag_bauen(neu, e.wahl, e.wahl_ziel, nummer=e.nummer))
            geaendert += 1
        if uebersprungen:
            self.meldung(f"Anderes PDF geladen – Einstellungen nicht übernommen für: {', '.join(uebersprungen)}",
                         fehler=True)
        elif geaendert:
            self.meldung("Aktuelle Einstellungen übernommen." if geaendert == 1
                         else f"Aktuelle Einstellungen für {geaendert} Aufträge übernommen.")
        self._schlange_zeigen()
        return geaendert

    def abbrechen(self):
        """Den laufenden Render abbrechen; wartende starten danach weiter (``warteschlange_leeren`` verwirft sie)."""
        if self._dienst is not None:
            self.abbrechen_knopf.setEnabled(False)     # schon gedrückt; verschwindet, wenn der Dienst „abgebrochen“ meldet
            self._dienst.abbrechen()
            self.meldung("Wird abgebrochen …")
            if self._vorschau_ticket is not None:
                self._hinweis_setzen("Wird abgebrochen …")

    def _vorschau_beendet(self):
        """Eine Vorschau ist fertig, fehlgeschlagen, abgebrochen oder abgelöst. Läuft ein Export, bleibt dessen Anzeige."""
        self._nachher_zeigen = False
        if not self._export_laeuft:
            self.fortschritt_balken.hide()
            self.abbrechen_knopf.hide()
        self._hinweis_setzen("")

    def _export_beendet(self):
        self._export_ticket = None
        self._laufend = None
        self._export_laeuft = self._ganz_laeuft = False
        self._naechsten_starten()                      # nächster wartender Render
        self._schlange_zeigen()
        if self._export_laeuft:
            return
        if self._schlangen_fehler:
            f, self._schlangen_fehler = self._schlangen_fehler, []
            self.meldung(f"Fehler beim Rendern: {_kurzfehler(f[-1])}" + (f" (+{len(f) - 1} weitere)" if len(f) > 1 else ""),
                         fehler=True, details="\n\n".join(f))
        self.fortschritt_balken.hide()
        self.abbrechen_knopf.hide()
        self._hinweis_setzen("")
        self._info_aktualisieren()                     # rechts wieder Bogen und Format statt der Render-Position
        nachholen, self._vorschau_nachholen = self._vorschau_nachholen, False
        self.aktionen_aktualisieren()
        if nachholen:
            self.vorschau_anfordern()

    def _bei_fortschritt(self, ticket, anteil, rest):
        if self._schliesst:
            return
        if ticket == self._export_ticket:
            self.fortschritt_balken.setValue(int(anteil * 100))
            self.fortschritt_balken.show()
            self._export_info["anteil"] = anteil
            self._export_info["rest"] = rest
            if self._schlange_fenster is not None and self._schlange_fenster.isVisible():
                self._schlange_fenster.fortschritt()
            self._info_aktualisieren()
            self.meldung("  ·  ".join(t for t in (f"Rendert … {int(anteil * 100)} %",
                                                  fortschritt_rest_text(rest),
                                                  LUEFTER_BREMST if self._luefter_bremst() else "") if t))
        elif ticket == self._vorschau_ticket and not self._export_laeuft:
            self.fortschritt_balken.setValue(int(anteil * 100))
            self.fortschritt_balken.show()
            self.abbrechen_knopf.show()
            self._hinweis_setzen("Vorschau wird gerechnet …" + (f"  noch ca. {dauer_text(rest)}" if rest is not None else ""))

    def _bei_fertig(self, ticket, ergebnis):
        if self._schliesst:
            return
        if ticket == self._export_ticket:
            self._ergebnis = ergebnis
            hinweis = self._zielgroesse_hinweis(ergebnis)
            self.meldung(f"Fertig: {ergebnis}" + (f"  ·  {hinweis}" if hinweis else ""))
            if not self._schlangen_fehler:             # vor _export_beendet: ein wartender Render blendet es wieder aus
                self.fertig_label.setText(f"Fertig: {os.path.basename(os.path.normpath(ergebnis))}"
                                          + (f"  ·  {hinweis}" if hinweis else ""))
                self.fertig_label.setToolTip(str(ergebnis))
                self.fertig_banner.show()
            QApplication.alert(self, 0)                # macOS: Dock-Symbol hüpft einmal; sonst Taskleiste o. nichts
            self._export_beendet()
        elif ticket == self._vorschau_ticket:
            self._vorschau_ticket = None
            e = self.einst.export
            ansicht = self._vorschau_ansicht or self._aktive.name
            bild = self._nachher[ansicht] = pil_zu_qimage(wie_export(ergebnis, e.dateiformat, e.jpeg_qualitaet))
            if ansicht == self._aktive.name:               # nur die Ansicht, die es bestellt hat, zeigt es
                self.vorschau.setze_nachher(bild)
                if self._nachher_zeigen:                   # Auto-Vorschau lässt die gewählte Ansicht („Vorher“) stehen
                    self.vorschau.zeige("nachher")
            self.meldung("Vorschau fertig")
            self._vorschau_beendet()

    def _position_text(self):
        """„Rendere Bogen 5 von 24“ (Ganzes Buch), „Rendere Bogen 7 (2 von 3)“ (Markierte), „Rendere Bogen 5“; Stehend
        und Anordnung: „Rendere Stehend“. Die Position folgt aus dem Anteil: der Dienst meldet Auftrag i von n als i/n."""
        nummern, ganz = self._export_info.get("position") or (None, None)
        if not nummern:
            return f"Rendere {ganz}" if isinstance(ganz, str) else "Rendert …"
        n = len(nummern)
        k = min(n - 1, int(self._export_info.get("anteil", 0.0) * n + 1e-6))
        if ganz is True:
            return f"Rendere Bogen {k + 1} von {n}"
        return f"Rendere Bogen {nummern[k]}" + (f" ({k + 1} von {n})" if n > 1 else "")

    def _zielgroesse_hinweis(self, ergebnis):
        """Hinweis, wenn die Zielgröße nicht erreichbar war (die kleinste Fassung wurde gespeichert); sonst ""."""
        ziel_mb, endung = self._export_info.get("ziel_mb"), self._export_info.get("endung")
        if not ziel_mb or not ergebnis:
            return ""
        if os.path.isfile(ergebnis):
            dateien = [ergebnis]
        else:                                          # Ordner: nur, was dieser Export geschrieben hat
            t0 = self._export_info.get("t0", 0) - 1
            try:
                dateien = [e.path for e in os.scandir(ergebnis) if e.is_file() and e.name.lower().endswith(endung)
                           and e.stat().st_mtime >= t0]
            except OSError:
                dateien = []
        groessen = [os.path.getsize(d) for d in dateien]
        zu_gross = [g for g in groessen if g > ziel_mb * kodierung.MB]
        if not zu_gross:
            return ""
        if len(groessen) > 1:
            return (f"Ziel {kodierung.mb_text(ziel_mb * kodierung.MB)} je Bild nicht erreichbar – "
                    f"{len(zu_gross)} von {len(groessen)} Bildern größer, bis {kodierung.mb_text(max(zu_gross))}")
        return f"Ziel {kodierung.mb_text(ziel_mb * kodierung.MB)} nicht erreichbar – Ergebnis {kodierung.mb_text(max(zu_gross))}"

    def _bei_fehler(self, ticket, text):
        if self._schliesst:
            return
        if ticket == self._export_ticket:
            self.meldung(f"Fehler beim Rendern: {_kurzfehler(text)}", fehler=True, details=text)
            if self._warteschlange or self._schlangen_fehler:
                self._schlangen_fehler.append(text)    # der nächste Render überschreibt die Meldung: am Ende zeigen
            self._export_beendet()
        elif ticket == self._vorschau_ticket:
            self._vorschau_ticket = None
            self.meldung(f"Fehler beim Rendern: {_kurzfehler(text)}", fehler=True, details=text)
            self._vorschau_beendet()

    def _bei_abgebrochen(self, ticket):
        if self._schliesst:
            return
        if ticket == self._export_ticket:
            self.meldung("Abgebrochen.")
            self._export_beendet()
        elif ticket == self._vorschau_ticket:
            self._vorschau_ticket = None
            self.meldung("Abgebrochen.")
            self._vorschau_beendet()

    def _bei_cpu(self):
        if self._schliesst:
            return
        self._cpu_modus = True                         # bleibt: weder Fertigmeldung noch Fortschritt löschen den Hinweis
        self._hinweis_setzen(self._hinweis_text)

    # ------------------------------------------------------------------ Ende
    def changeEvent(self, ev):
        if ev.type() in (QEvent.PaletteChange, QEvent.ApplicationPaletteChange) and hasattr(self, "ansichten"):
            self._schema_timer.start(0)
        super().changeEvent(ev)

    def _farbschema_weitergeben(self):
        for a in self.ansichten.values():                  # selbst gezeichnete Flächen folgen Hell/Dunkel
            a.farbschema_gewechselt()

    def _merker_anwenden(self):
        """Gemerkte Fenstergröße, Leistenbreiten, Ansicht und Erscheinungsbild wiederherstellen."""
        m = self.merker
        geometrie = m.geometrie()
        if geometrie:
            self.restoreGeometry(QByteArray.fromBase64(geometrie.encode("ascii")))
        breiten = m.wert("leistenbreiten", {})
        if isinstance(breiten, dict):
            self._leistenbreiten.update({k: b for k, b in breiten.items()
                                         if k in self.ansichten and type(b) is int and b > 0})
        schema = m.wert("schema", None)
        if schema in ("hell", "dunkel"):
            self.schema_waehlen(schema)
        name = m.wert("ansicht", None)
        if name in self.ansichten and name != self._aktive.name:
            self.ansicht_waehlen(name)
        else:
            self._leistenbreite_setzen(self._leistenbreiten.get(self._aktive.name) or self._aktive.leiste_breite)

    def _merker_sichern(self):
        self._leistenbreiten[self._aktive.name] = self._leistenbreite()
        self.merker.werte_setzen({"leistenbreiten": dict(self._leistenbreiten), "ansicht": self._aktive.name,
                                  "geometrie": bytes(self.saveGeometry().toBase64()).decode("ascii")})

    def _abbauen(self):
        """Alles anhalten und lösen, damit Python und Qt beim Beenden nichts doppelt freigeben: keine Rückrufe mehr,
        Zeitgeber aus, Render-Dienst beendet (wartet auf die Worker), dann erst Szenen leeren und Dateien schließen
        (ein Worker rastert womöglich noch). Mehrfach aufrufbar; geht sowohl über ``closeEvent`` als auch über
        ``aboutToQuit`` (SIGTERM)."""
        if self._abgebaut:
            return
        self._merker_sichern()
        self._abgebaut = True
        self._schliesst = True
        self._vorschau_nachholen = False
        self._warteschlange.clear()
        if self._schlange_fenster is not None:
            self._schlange_fenster.close()
        self._bruecke.blockSignals(True)
        self._schema_timer.stop()
        if self._dienst is not None:
            self._dienst.schliessen()
        for a in self.ansichten.values():
            a.abbauen()
        self.vorschau.abbauen()
        buch, self.buch = self.buch, None
        schliessen = getattr(buch, "close", None)
        if schliessen is not None:
            schliessen()

    def closeEvent(self, ev):
        if self._export_laeuft and not self._abgebaut:
            frage = getattr(self.dialoge, "beenden_bestaetigen", None)
            if frage is not None and not frage(self):
                ev.ignore()                                # weiterrendern: nichts abbauen
                return
        self._schliesst = True                             # ab hier startet nichts Neues
        self._abbauen()
        super().closeEvent(ev)
