"""Gestaltung "Apple 2026": ein Stil für macOS und Windows. Qt-Stil „Fusion“ + eigene Palette + QSS, damit
Offscreen-Screenshots dem echten Fenster entsprechen. Hell/Dunkel folgt dem System (``anwenden``).

Farben stehen nur hier (``HELL``, ``DUNKEL``); Widgets lesen sie aus der Palette (Base = Karte, Mid = Linie,
Dark = Schiene, PlaceholderText = Zweitfarbe), damit ein Wechsel von Hell zu Dunkel ohne Neubau wirkt.
Eigene Bausteine: ``Karte`` (abgerundete Gruppe mit Trennlinien), ``Toggle``, ``Segment``, ``Pille``.
"""
import colorsys
import math
import sys
import weakref
from dataclasses import dataclass
from pathlib import Path

from shiboken6 import isValid
from PySide6.QtCore import QByteArray, QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QIcon, QPainter, QPalette, QPen, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (QApplication, QCheckBox, QFrame, QGraphicsDropShadowEffect, QHBoxLayout, QWidget)

RESSOURCEN = Path(__file__).resolve().parent / "ressourcen"
RADIUS = 10                       # Karten; Bedienelemente 8, Kapseln halbe Höhe
MIN_HOEHE = 24                    # kleinste Höhe eines Bedienelements in px


@dataclass(frozen=True)
class Farben:
    fenster: str                  # Fensterfläche, Inspektor, Werkzeugleiste
    seitenleiste: str
    karte: str                    # Karten, Eingabeflächen
    leinwand: str                 # Vorschau-Hintergrund
    text: str
    text2: str                    # Zweitfarbe: Hilfetexte, Beschriftungen
    linie: str                    # dünne Trennlinien, Rahmen
    fuellung: str                 # Knöpfe, Popups, Zahlenfelder
    schiene: str                  # Schieberrinne, Toggle aus
    segment_aktiv: str
    fehler: str
    akzent_standard: str
    schatten: str                 # rgba für Bildschatten

    def __getitem__(self, k):
        return getattr(self, k)


HELL = Farben(fenster="#f5f5f7", seitenleiste="#ebebf0", karte="#ffffff", leinwand="#e2e2e7", text="#1d1d1f",
              text2="#636366", linie="#d8d8dd", fuellung="#ececf0", schiene="#d1d1d6", segment_aktiv="#ffffff",
              fehler="#c4271f", akzent_standard="#007aff", schatten="rgba(0,0,0,70)")
DUNKEL = Farben(fenster="#1e1e20", seitenleiste="#262628", karte="#2c2c2e", leinwand="#131315", text="#f5f5f7",
                text2="#aeaeb2", linie="#3d3d40", fuellung="#3a3a3c", schiene="#58585c", segment_aktiv="#5a5a5e",
                fehler="#ff8a80", akzent_standard="#0a84ff", schatten="rgba(0,0,0,160)")
WEISS = "#ffffff"


# ------------------------------------------------------------------ Kontrast
def _lin(c):
    c /= 255
    return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4


def leuchtdichte(farbe):
    c = QColor(farbe)
    return 0.2126 * _lin(c.red()) + 0.7152 * _lin(c.green()) + 0.0722 * _lin(c.blue())


def kontrast(a, b):
    """WCAG-Kontrastverhältnis zweier Farben (1 … 21)."""
    la, lb = sorted((leuchtdichte(a), leuchtdichte(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


# Alle SVG-Symbole, die die Oberfläche lädt (``--version`` prüft, dass sie im Bundle liegen)
ICONS = ("anordnung", "boegen", "chevron_rechts", "chevron_unten", "einpassen", "freisteller", "minus", "mond", "pdf",
         "pfeil_auf_ab_dunkel", "pfeil_auf_ab_hell", "pfeil_unten_weiss", "plus", "sonne", "stehend")


def fehlende_icons():
    return [n for n in ICONS if not (RESSOURCEN / f"{n}.svg").is_file()]


def _verschieben(farbe, ziel, mindest, richtung):
    """Farbe in kleinen Helligkeitsschritten (richtung -1 dunkler, +1 heller) verschieben, bis ``kontrast`` zu
    ``ziel`` (eine Farbe oder eine Liste: die schlechteste zählt) mindestens ``mindest`` beträgt."""
    c = QColor(farbe)
    ziele = [ziel] if isinstance(ziel, str) else list(ziel)
    h, l, s = colorsys.rgb_to_hls(c.redF(), c.greenF(), c.blueF())
    while min(kontrast(QColor.fromRgbF(*colorsys.hls_to_rgb(h, l, s)).name(), z) for z in ziele) < mindest:
        if l <= 0 and richtung < 0 or l >= 1 and richtung > 0:         # Ende der Skala (reines Schwarz/Weiß): aufgeben
            break
        l = min(1, max(0, l + richtung * 0.01))
    return QColor.fromRgbF(*colorsys.hls_to_rgb(h, l, s)).name()


def akzent_fuer(basis, dunkel):
    """(Füllfarbe mit weißem Text ≥ 4,5:1, Linkfarbe auf Karte/Fenster ≥ 4,5:1) aus dem System-Akzent."""
    fuell = _verschieben(basis, WEISS, 4.5, -1)
    farben = DUNKEL if dunkel else HELL
    link = _verschieben(basis, (farben.karte, farben.fenster, farben.seitenleiste, farben.fuellung), 4.5,
                        1 if dunkel else -1)
    return fuell, link


@dataclass(frozen=True)
class Stil:
    dunkel: bool
    farben: Farben
    akzent: str
    akzent_link: str
    palette: QPalette
    qss: str


def kontrast_paare(stil):
    """(Name, Vordergrund, Hintergrund) aller Textfarben, die die Oberfläche benutzt. Test: je ≥ 4,5:1."""
    f = stil.farben
    p = [("text/fenster", f.text, f.fenster), ("text/karte", f.text, f.karte), ("text/seitenleiste", f.text, f.seitenleiste),
         ("text/leinwand", f.text, f.leinwand), ("text/fuellung", f.text, f.fuellung),
         ("text/segment", f.text, f.segment_aktiv),
         ("text2/fenster", f.text2, f.fenster), ("text2/karte", f.text2, f.karte),
         ("text2/seitenleiste", f.text2, f.seitenleiste), ("text2/leinwand", f.text2, f.leinwand),
         ("text2/fuellung", f.text2, f.fuellung),
         ("weiss/akzent", WEISS, stil.akzent), ("link/karte", stil.akzent_link, f.karte),
         ("link/fenster", stil.akzent_link, f.fenster), ("link/seitenleiste", stil.akzent_link, f.seitenleiste),
         ("text/schiene", f.text, f.schiene), ("fehler/fenster", f.fehler, f.fenster),
         ("fehler/karte", f.fehler, f.karte)]
    return p


# ------------------------------------------------------------------ Palette und QSS
def _schrift():
    f = QFont()
    if sys.platform == "darwin":
        f.setFamily(".AppleSystemUIFont")
    elif sys.platform.startswith("win"):
        f.setFamilies(["Segoe UI Variable", "Segoe UI"])
    f.setPixelSize(13)
    return f


def _palette(f, akzent, akzent_link):
    p = QPalette()
    p.setColor(QPalette.Window, f.fenster)
    p.setColor(QPalette.WindowText, f.text)
    p.setColor(QPalette.Base, f.karte)
    p.setColor(QPalette.AlternateBase, f.fuellung)
    p.setColor(QPalette.Text, f.text)
    p.setColor(QPalette.Button, f.fuellung)
    p.setColor(QPalette.ButtonText, f.text)
    p.setColor(QPalette.BrightText, WEISS)
    p.setColor(QPalette.Highlight, akzent)
    p.setColor(QPalette.HighlightedText, WEISS)
    p.setColor(QPalette.PlaceholderText, f.text2)
    p.setColor(QPalette.ToolTipBase, f.karte)
    p.setColor(QPalette.ToolTipText, f.text)
    p.setColor(QPalette.Link, akzent_link)
    p.setColor(QPalette.Mid, f.linie)
    p.setColor(QPalette.Midlight, f.linie)
    p.setColor(QPalette.Dark, f.schiene)
    p.setColor(QPalette.Light, f.karte)
    p.setColor(QPalette.Shadow, "#000000")
    p.setColor(QPalette.Accent, akzent)
    off = QColor(f.text)
    off.setAlphaF(0.4)
    for rolle in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText):
        p.setColor(QPalette.Disabled, rolle, off)
    return p


def _qss(f, akzent, akzent_link, dunkel):
    pfeil = (RESSOURCEN / ("pfeil_auf_ab_dunkel.svg" if dunkel else "pfeil_auf_ab_hell.svg")).as_posix()
    pfeil_weiss = (RESSOURCEN / "pfeil_unten_weiss.svg").as_posix()
    hover = "rgba(128,128,128,34)"
    gedrueckt = "rgba(128,128,128,64)"
    return f"""
QMainWindow, QDialog {{ background: {f.fenster}; }}
QToolTip {{ background: {f.karte}; color: {f.text}; border: 1px solid {f.linie}; border-radius: 6px;
           padding: 4px 8px; }}
QLabel {{ background: transparent; }}
QLabel#Hilfetext {{ color: {f.text2}; font-size: 11px; }}
QLabel#Gruppentitel {{ color: {f.text2}; font-size: 12px; font-weight: 600; padding: 0 16px; }}
QLabel#Status {{ color: {f.text2}; font-size: 12px; }}
QLabel#Status[fehler="true"], QLabel#Meldung {{ color: {f.fehler}; }}
QLabel#Fenstertitel {{ color: {f.text2}; font-size: 13px; font-weight: 600; }}
QLabel#Hinweis {{ color: {f.text2}; font-size: 12px; background: transparent; }}
QFrame#FertigBanner {{ background: {"#1e3b22" if dunkel else "#e3f3e1"}; border: 1px solid {"#2f6b36" if dunkel else "#9fd19a"};
                      border-radius: 8px; }}
QFrame#FertigBanner QLabel {{ color: {"#b4e6b6" if dunkel else "#1d5e22"}; font-weight: 600; }}
QLabel#DropFlaeche {{ color: {f.text2}; font-size: 13px; border: 2px dashed {f.schiene}; border-radius: 16px;
                     margin: 48px; }}
QLabel#DropFlaeche[ziehen="true"] {{ border-color: {akzent}; background: rgba(128,128,128,24); }}

QToolBar#Werkzeugleiste {{ background: {f.fenster}; border: none; border-bottom: 1px solid {f.linie};
                          padding: 8px 12px; spacing: 8px; }}
QStatusBar {{ background: {f.fenster}; border-top: 1px solid {f.linie}; }}
QStatusBar::item {{ border: none; }}
QMainWindow::separator {{ background: {f.linie}; width: 1px; height: 1px; }}
QSplitter::handle {{ background: {f.linie}; }}
QDockWidget {{ border: none; }}
QStackedWidget#Seitenleiste, QWidget#Seitenleiste {{ background: {f.seitenleiste}; }}
QStackedWidget#Seitenleiste > QWidget {{ background: transparent; }}

QPushButton, QToolButton {{ background: {f.fuellung}; color: {f.text}; border: none; border-radius: 8px;
                           padding: 3px 12px; min-height: 18px; }}
QPushButton:hover, QToolButton:hover {{ background: {f.schiene}; }}
QPushButton:pressed, QToolButton:pressed {{ background: {f.schiene}; }}
QPushButton:disabled, QToolButton:disabled {{ color: {f.text2}; background: {f.fuellung}; }}
QPushButton:checked {{ background: {akzent}; color: {WEISS}; }}
/* Fokusring (nur per Tastatur, siehe Hauptfenster): Rand +1 px, Padding −1 px, die Größe bleibt */
QPushButton:focus, QToolButton:focus {{ border: 1px solid {akzent}; padding: 2px 11px; }}
QPushButton#Knopf {{ background: {f.karte}; border: 1px solid {f.linie}; padding: 3px 12px; }}
QPushButton#Knopf:focus {{ border: 1px solid {akzent}; padding: 3px 12px; }}
QPushButton#Knopf:hover {{ background: {f.fuellung}; }}
QPushButton#Knopf:pressed {{ background: {f.schiene}; }}
QPushButton#Knopf:disabled {{ background: transparent; color: {f.text2}; border: 1px solid {f.linie}; }}
QPushButton#Knopf:checked {{ background: {akzent}; color: {WEISS}; border: 1px solid {akzent}; }}
QPushButton#Link, QToolButton#Link {{ background: transparent; color: {akzent_link}; padding: 3px 6px; }}
QPushButton#Link:hover, QToolButton#Link:hover {{ background: {hover}; }}
QPushButton#Rezept {{ background: {f.karte}; border: 1px solid {f.linie}; border-radius: {RADIUS}px; padding: 0; }}
QPushButton#Rezept:focus {{ border: 1px solid {akzent}; }}
QPushButton#Rezept:hover {{ background: {f.fuellung}; }}
QPushButton#Rezept:pressed {{ background: {f.schiene}; }}
QPushButton#Aufklappen {{ background: transparent; color: {f.text2}; text-align: left; border-radius: 0;
                         padding: 8px 16px; min-height: 20px; }}
QPushButton#Aufklappen:checked {{ background: transparent; color: {f.text2}; }}
QPushButton#Aufklappen:hover {{ color: {f.text}; background: transparent; }}
QToolButton#Rendern {{ background: {akzent}; color: {WEISS}; font-weight: 600; border-radius: 9px;
                      padding: 4px 30px 4px 16px; min-height: 20px; }}
QToolButton#Rendern:hover {{ background: {_verschieben(akzent, WEISS, 6.0, -1)}; }}
QToolButton#Rendern:disabled {{ background: {f.schiene}; color: {f.text2}; }}
QToolButton#Rendern::menu-indicator {{ image: url("{pfeil_weiss}"); width: 12px; height: 12px;
                                      subcontrol-origin: padding; subcontrol-position: right center; right: 12px; }}
QToolButton#Rendern::menu-button {{ border: none; }}
QToolButton#Symbol {{ background: transparent; padding: 2px; min-width: 24px; min-height: 24px; }}
QToolButton#Symbol:hover {{ background: {hover}; }}
QToolButton#Symbol:pressed {{ background: {gedrueckt}; }}

QFrame#Segment {{ background: {f.fuellung}; border-radius: 15px; }}
QFrame#Segment QToolButton {{ background: transparent; color: {f.text2}; border-radius: 13px; padding: 2px 14px;
                             min-height: 22px; font-weight: 500; }}
QFrame#Segment QToolButton:hover {{ color: {f.text}; }}
QFrame#Segment QToolButton:checked {{ background: {f.segment_aktiv}; color: {f.text}; font-weight: 600;
                                     border: 1px solid {f.linie}; }}

QComboBox {{ background: {f.fuellung}; color: {f.text}; border: none; border-radius: 8px;
            padding: 3px 28px 3px 10px; min-height: 18px; }}
QComboBox:focus {{ border: 1px solid {akzent}; padding: 2px 27px 2px 9px; }}
QComboBox:hover {{ background: {f.schiene}; }}
QComboBox:disabled {{ color: {f.text2}; }}
QComboBox::drop-down {{ border: none; width: 24px; subcontrol-origin: padding; subcontrol-position: right center; }}
QComboBox::down-arrow {{ image: url("{pfeil}"); width: 14px; height: 14px; }}
QComboBox QAbstractItemView {{ background: {f.karte}; color: {f.text}; border: 1px solid {f.linie};
                               border-radius: 8px; padding: 4px; outline: none;
                               selection-background-color: {akzent}; selection-color: {WEISS}; }}
QComboBox QLineEdit {{ background: transparent; border: none; padding: 0; }}

QLineEdit, QSpinBox, QDoubleSpinBox {{ background: {f.fuellung}; color: {f.text}; border: none; border-radius: 6px;
                                       padding: 2px 8px; min-height: 18px; min-width: 56px;
                                       selection-background-color: {akzent}; selection-color: {WEISS}; }}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus {{ border: 1px solid {akzent}; padding: 1px 7px; }}
QSpinBox:disabled, QDoubleSpinBox:disabled {{ color: {f.text2}; }}

QSlider {{ min-height: {MIN_HOEHE}px; }}
QSlider::groove:horizontal {{ height: 4px; background: {f.schiene}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {akzent}; border-radius: 2px; }}
QSlider::handle:horizontal {{ width: 16px; height: 16px; margin: -7px 0; border-radius: 9px; background: {WEISS};
                             border: 1px solid {"#8e8e93" if not dunkel else "#2c2c2e"}; }}
QSlider::sub-page:horizontal:disabled {{ background: {f.schiene}; }}
QSlider::handle:horizontal:disabled {{ background: {f.fuellung}; border: 1px solid {f.schiene}; }}
QSlider::handle:horizontal:focus {{ border: 1px solid {akzent}; }}

QScrollArea {{ background: transparent; border: none; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QScrollBar:vertical {{ width: 10px; background: transparent; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {f.schiene}; border-radius: 3px; min-height: 32px; margin: 0 1px; }}
QScrollBar:horizontal {{ height: 10px; background: transparent; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {f.schiene}; border-radius: 3px; min-width: 32px; margin: 1px 0; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}

QProgressBar {{ border: none; border-radius: 2px; background: {f.schiene}; max-height: 4px; min-height: 4px; }}
QProgressBar::chunk {{ background: {akzent}; border-radius: 2px; }}

QMenu {{ background: {f.karte}; color: {f.text}; border: 1px solid {f.linie}; border-radius: 10px; padding: 6px; }}
QMenu::item {{ padding: 6px 22px 6px 14px; border-radius: 6px; }}
QMenu::item:selected {{ background: {akzent}; color: {WEISS}; }}
QMenu::item:disabled {{ color: {f.text2}; }}
QMenu::separator {{ height: 1px; background: {f.linie}; margin: 4px 8px; }}

QListView, QListWidget, QTreeView {{ background: transparent; border: none; outline: none; }}
QListView::item {{ border-radius: 8px; padding: 4px; }}
QListView::item:hover {{ background: {hover}; }}
QListView::item:selected {{ background: {akzent}; color: {WEISS}; }}
QWidget#Vorschau {{ background: {f.leinwand}; }}
QGraphicsView {{ border: none; background: {f.leinwand}; }}
"""


def _bauen(dunkel, akzent_basis=None):
    f = DUNKEL if dunkel else HELL
    akzent, link = akzent_fuer(akzent_basis or f.akzent_standard, dunkel)
    return Stil(dunkel, f, akzent, link, _palette(f, akzent, link), _qss(f, akzent, link, dunkel))


_system_akzent = None
_aktuell = None
_symbole = weakref.WeakKeyDictionary()        # Widget/Aktion -> (Name, Farbschlüssel, Größe): bei Wechsel neu färben


def aktuell():
    """Der zuletzt angewandte ``Stil`` (vor ``anwenden``: Hell mit Standardakzent)."""
    return _aktuell or _bauen(False)


def ist_dunkel(app, schema=None):
    if schema in ("hell", "dunkel"):
        return schema == "dunkel"
    return app.styleHints().colorScheme() == Qt.ColorScheme.Dark


def anwenden(app=None, schema=None):
    """Stil auf die Anwendung legen (vor dem ersten Fenster). ``schema``: "hell", "dunkel" oder ``None`` = System;
    bei ``None`` folgt der Stil späteren Wechseln des Systems. Gibt den ``Stil`` zurück."""
    global _aktuell, _system_akzent
    app = app or QApplication.instance()
    if _system_akzent is None:                                   # vor dem ersten Überschreiben der Palette lesen
        a = app.palette().color(QPalette.Accent)
        _system_akzent = a.name() if a.isValid() else ""
    if not getattr(app, "_bindify_fusion", False):               # nicht bei jedem Wechsel neu: das polierte alle Widgets
        app._bindify_fusion = True
        app.setStyle("Fusion")
    app.setFont(_schrift())
    if not getattr(app, "_bindify_cache_verbunden", False):      # Pixmaps dürfen den QApplication nicht überleben
        app._bindify_cache_verbunden = True
        app.aboutToQuit.connect(cache_leeren)
    s = _aktuell = _bauen(ist_dunkel(app, schema), _system_akzent or None)
    app.setPalette(s.palette)
    app.setStyleSheet(s.qss)
    for objekt, (name, schluessel, groesse) in list(_symbole.items()):
        if isValid(objekt):                                      # Qt hat das Widget evtl. schon abgebaut
            objekt.setIcon(icon(name, schluessel, groesse))
    app._bindify_schema = schema                                 # Wechsel des Systems zählt nur bei „wie das System“
    if not getattr(app, "_bindify_schema_verbunden", False):
        app._bindify_schema_verbunden = True
        app.styleHints().colorSchemeChanged.connect(
            lambda *_: app._bindify_schema is None and anwenden(app, None))
    return s


# ------------------------------------------------------------------ Icons
def bildschirm_dpr():
    """Pixeldichte für Icons: mindestens 2, bei 3×-Bildschirmen mehr (scharf auch auf HiDPI)."""
    app = QApplication.instance()
    return max(2.0, math.ceil(max((s.devicePixelRatio() for s in app.screens()), default=1.0))) if app else 2.0


_PIXMAPS = {}                                   # (Name, Farbe, Größe, dpr) -> QPixmap; nur zum Zeichnen, nie verändern
_PIXMAPS_MAX = 128


def cache_leeren():
    """Pixmap-Zwischenspeicher leeren (beim Beenden: ein QPixmap darf nicht über QApplication hinaus leben)."""
    _PIXMAPS.clear()


def pixmap(name, farbe, groesse=16, dpr=None):
    """Linien-Icon aus ``ressourcen/<name>.svg`` in ``farbe`` als QPixmap (``groesse`` in Punkten). Zwischengespeichert:
    Zeichenroutinen (``paintEvent``) rufen es bei jedem Neuzeichnen auf; Aufrufer dürfen das Bild nur zeichnen."""
    dpr = dpr or bildschirm_dpr()
    schluessel = (name, QColor(farbe).name(), groesse, dpr)
    pm = _PIXMAPS.get(schluessel)
    if pm is None:
        if len(_PIXMAPS) >= _PIXMAPS_MAX:
            _PIXMAPS.clear()
        pm = _PIXMAPS[schluessel] = _pixmap_bauen(name, farbe, groesse, dpr)
    return pm


def _pixmap_bauen(name, farbe, groesse, dpr):
    pm = QPixmap(int(groesse * dpr), int(groesse * dpr))
    pm.fill(Qt.transparent)
    try:
        svg = (RESSOURCEN / f"{name}.svg").read_text("utf-8").replace("currentColor", QColor(farbe).name())
    except OSError:                                            # fehlende Ressource (Bundle): leeres Symbol statt Absturz
        svg = None
    if svg:
        p = QPainter(pm)
        QSvgRenderer(QByteArray(svg.encode("utf-8"))).render(p)
        p.end()
    pm.setDevicePixelRatio(dpr)
    return pm


def icon(name, schluessel="text", groesse=16):
    """QIcon in einer Stilfarbe ("text", "text2", "weiss", "akzent_link")."""
    s = aktuell()
    farbe = {"weiss": WEISS, "akzent_link": s.akzent_link}.get(schluessel) or s.farben[schluessel]
    return QIcon(pixmap(name, farbe, groesse))


def symbol(objekt, name, schluessel="text", groesse=16):
    """Icon an ein Widget/eine Aktion hängen; ``anwenden`` färbt es bei Hell/Dunkel-Wechsel neu."""
    _symbole[objekt] = (name, schluessel, groesse)
    objekt.setIcon(icon(name, schluessel, groesse))
    if hasattr(objekt, "setIconSize"):
        objekt.setIconSize(QSize(groesse, groesse))


def eigenschaft(widget, name, wert):
    """Dynamische Eigenschaft setzen und QSS neu auswerten (Status „fehler“ u. ä.)."""
    widget.setProperty(name, wert)
    widget.style().unpolish(widget)
    widget.style().polish(widget)


def schatten(widget, radius=24, versatz=6, deckkraft=60):
    e = QGraphicsDropShadowEffect(widget)
    e.setBlurRadius(radius)
    e.setOffset(0, versatz)
    e.setColor(QColor(0, 0, 0, deckkraft))
    widget.setGraphicsEffect(e)


def menue_runden(menue):
    """Popup-Menü mit abgerundeten Ecken (Rahmenloses, durchsichtiges Fenster; QSS zeichnet die Fläche)."""
    menue.setWindowFlags(menue.windowFlags() | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
    menue.setAttribute(Qt.WA_TranslucentBackground)


# ------------------------------------------------------------------ Bausteine
class Karte(QFrame):
    """Abgerundete Fläche (Palette: Base, Rahmen: Mid). Zeichnet dünne Trennlinien über jeder sichtbaren Zeile
    (Widget mit Eigenschaft ``zeile``) außer der ersten, eingerückt wie in den Systemeinstellungen."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("Karte")

    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        pal = self.palette()
        p.setPen(QPen(pal.color(QPalette.Mid), 1))
        p.setBrush(pal.color(QPalette.Base))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), RADIUS, RADIUS)
        zeilen = sorted((w.mapTo(self, w.rect().topLeft()).y() for w in self.findChildren(QWidget)
                         if w.property("zeile") and w.isVisibleTo(self)))
        for y in zeilen[1:]:
            p.drawLine(QPointF(16, y + 0.5), QPointF(self.width() - 1, y + 0.5))      # Pixelmitte: scharfe 1-px-Linie


class Toggle(QCheckBox):
    """Schalter im macOS-Stil (Kapsel mit rundem Griff). Ein Text steht links, der Schalter rechts."""
    BREITE, HOEHE = 38, 22
    RING = 2                                        # Platz rundum für den Fokusring (er liegt außerhalb des Schalters)

    def __init__(self, text="", parent=None):
        super().__init__(text, parent)
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumHeight(self.HOEHE + 2 * self.RING)

    def sizeHint(self):
        text = self.fontMetrics().horizontalAdvance(self.text()) + 12 if self.text() else 0
        return QSize(text + self.BREITE + 2 * self.RING, self.HOEHE + 2 * self.RING)

    def hitButton(self, pos):
        return self.rect().contains(pos)

    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        pal, an, aktiv = self.palette(), self.isChecked(), self.isEnabled()
        p.setOpacity(1.0 if aktiv else 0.45)
        schalter = QRectF(self.width() - self.BREITE - self.RING, (self.height() - self.HOEHE) / 2, self.BREITE, self.HOEHE)
        if self.text():
            p.setPen(pal.color(QPalette.Text))
            p.drawText(QRectF(0, 0, schalter.left() - 8, self.height()), Qt.AlignVCenter | Qt.AlignLeft, self.text())
        p.setPen(Qt.NoPen)
        p.setBrush(pal.color(QPalette.Highlight if an else QPalette.Dark))
        p.drawRoundedRect(schalter, self.HOEHE / 2, self.HOEHE / 2)
        d = self.HOEHE - 4
        x = schalter.right() - d - 2 if an else schalter.left() + 2
        p.setBrush(QColor(WEISS))
        p.drawEllipse(QRectF(x, schalter.top() + 2, d, d))
        if self.hasFocus():
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(pal.color(QPalette.Highlight), 2))
            p.drawRoundedRect(schalter.adjusted(-1, -1, 1, 1), self.HOEHE / 2 + 1, self.HOEHE / 2 + 1)    # Linie 2 px: bleibt im Widget


class Segment(QFrame):
    """Segmentierter Umschalter: Knöpfe (QToolButton, checkable) in einer Kapsel; der gewählte hat eine helle
    Kapsel. Gestaltung per QSS (``QFrame#Segment``)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("Segment")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(2, 2, 2, 2)
        lay.setSpacing(2)

    def add(self, knopf):
        self.layout().addWidget(knopf)
        return knopf


class TempoRegler(QWidget):
    """Stufenloser Schieber in einer Kapsel wie ``Segment``: links ``titel`` („Lüfter“), rechts ``wert_text`` („49 %“),
    dazwischen die Bahn mit Füllung bis zum Griff. Die Bereiche (``[(Name, Beschriftung, von, bis)]``, Position 0…1)
    stehen klein und blass als Orientierung auf der Bahn; ``marke`` (0…1 oder None) zeigt als feiner Strich, wo der
    Lüfter gerade dreht. Signale: ``bewegt(pos)`` bei Klick, Ziehen und Pfeiltasten (nicht bei ``setze_position``),
    ``gedrueckt`` und ``losgelassen`` rahmen einen Zug ein (ein Rückgängig-Schritt)."""
    bewegt = Signal(float)
    gedrueckt = Signal()
    losgelassen = Signal()
    HOEHE, GRIFF, GRIFF_HOEHE, RAND = 30, 6, 20, 12     # schmaler Griff: verdeckt die Orientierungstexte kaum
    ABSTAND = 10                                    # zwischen Titel/Wert und Bahn
    SCHRITT = 0.01                                  # Pfeiltaste; mit Umschalt das Fünffache
    WERT_MUSTER = "100 %"                           # Platz für den längsten Wert: die Bahn springt nicht

    def __init__(self, bereiche, titel="", parent=None):
        super().__init__(parent)
        self.bereiche = list(bereiche)
        self.titel = titel
        self.wert_text = ""
        self.marke = None
        self._pos = 0.0
        self._zieht = False
        self.setObjectName("TempoRegler")
        self.setFocusPolicy(Qt.StrongFocus)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(self.HOEHE)
        self.setMinimumWidth(280)

    def sizeHint(self):
        return QSize(340, self.HOEHE)

    def position(self):
        return self._pos

    def setze_position(self, pos):
        self._pos = min(1.0, max(0.0, float(pos)))
        self.update()

    def setze_wert_text(self, text):
        if text != self.wert_text:
            self.wert_text = text
            self.update()

    def setze_marke(self, pos):
        pos = None if pos is None else min(1.0, max(0.0, float(pos)))
        if pos != self.marke:
            self.marke = pos
            self.update()

    def _fett(self):
        f = QFont(self.font())
        f.setBold(True)
        return f

    def _klein(self):
        f = QFont(self.font())
        f.setPointSizeF(max(7.0, f.pointSizeF() * 0.78))
        return f

    def _bahn(self):
        """(x links, Breite) der Strecke, die der Griffmittelpunkt abfährt: zwischen Titel und Wert."""
        fm = QFontMetrics(self._fett())
        links = self.RAND + (fm.horizontalAdvance(self.titel) + self.ABSTAND if self.titel else 0) + self.GRIFF / 2
        rechts = self.width() - self.RAND - fm.horizontalAdvance(self.WERT_MUSTER) - self.ABSTAND - self.GRIFF / 2
        return links, max(1.0, rechts - links)

    def pos_bei(self, x):
        links, breite = self._bahn()
        return min(1.0, max(0.0, (x - links) / breite))

    def x_bei(self, pos):
        links, breite = self._bahn()
        return links + pos * breite

    def _bewegen(self, pos):
        pos = min(1.0, max(0.0, pos))
        if pos != self._pos:
            self._pos = pos
            self.update()
            self.bewegt.emit(pos)

    def mousePressEvent(self, ev):
        if ev.button() != Qt.LeftButton or not self.isEnabled():
            return super().mousePressEvent(ev)
        self._zieht = True
        self.gedrueckt.emit()
        self._bewegen(self.pos_bei(ev.position().x()))

    def mouseMoveEvent(self, ev):
        if self._zieht:
            self._bewegen(self.pos_bei(ev.position().x()))

    def mouseReleaseEvent(self, ev):
        if self._zieht and ev.button() == Qt.LeftButton:
            self._zieht = False
            self.losgelassen.emit()

    def keyPressEvent(self, ev):
        schritt = self.SCHRITT * (5 if ev.modifiers() & Qt.ShiftModifier else 1)
        richtung = {Qt.Key_Left: -1, Qt.Key_Down: -1, Qt.Key_Right: 1, Qt.Key_Up: 1}.get(ev.key())
        if richtung is None:
            return super().keyPressEvent(ev)
        self.gedrueckt.emit()
        self._bewegen(self._pos + richtung * schritt)
        self.losgelassen.emit()

    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        pal = self.palette()
        p.setOpacity(1.0 if self.isEnabled() else 0.45)
        h = self.height()
        kapsel = QRectF(0.5, 0.5, self.width() - 1, h - 1)
        p.setPen(Qt.NoPen)
        p.setBrush(pal.color(QPalette.Button))
        p.drawRoundedRect(kapsel, kapsel.height() / 2, kapsel.height() / 2)
        x = self.x_bei(self._pos)
        fuell = QColor(pal.color(QPalette.Highlight))
        fuell.setAlphaF(0.22)
        p.setBrush(fuell)
        p.drawRoundedRect(QRectF(kapsel.left() + 2, kapsel.top() + 2, max(kapsel.height() - 4, x + self.GRIFF / 2 - 2),
                                 kapsel.height() - 4), (kapsel.height() - 4) / 2, (kapsel.height() - 4) / 2)
        # Orientierung: klein und blass, der Bereich mit dem Griff etwas deutlicher
        p.setFont(self._klein())
        for name, text, von, bis in self.bereiche:
            aktiv = von - 1e-9 <= self._pos <= bis + 1e-9 and not (self._pos == von and von > 0)
            farbe = QColor(pal.color(QPalette.Text))
            farbe.setAlphaF(0.55 if aktiv else 0.3)
            p.setPen(farbe)
            mitte, halb = (self.x_bei(von) + self.x_bei(bis)) / 2, p.fontMetrics().horizontalAdvance(text) / 2 + 3
            if abs(x - mitte) < halb + self.GRIFF / 2:
                continue                            # Griff steht darauf: lieber weglassen als zerschneiden
            p.drawText(QRectF(mitte - halb, 0, 2 * halb, h), Qt.AlignCenter, text)
        if self.marke is not None:                  # wo der Lüfter gerade dreht
            farbe = QColor(pal.color(QPalette.Text))
            farbe.setAlphaF(0.45)
            p.setPen(QPen(farbe, 2, Qt.SolidLine, Qt.RoundCap))
            xm = self.x_bei(self.marke)
            p.drawLine(QPointF(xm, 7), QPointF(xm, h - 7))
        p.setFont(self._fett())
        p.setPen(pal.color(QPalette.Text))
        if self.titel:
            p.drawText(QRectF(self.RAND, 0, self.width(), h), Qt.AlignVCenter | Qt.AlignLeft, self.titel)
        p.drawText(QRectF(0, 0, self.width() - self.RAND, h), Qt.AlignVCenter | Qt.AlignRight, self.wert_text)
        p.setPen(QPen(pal.color(QPalette.Mid), 0.5))
        p.setBrush(QColor(WEISS))
        p.drawRoundedRect(QRectF(x - self.GRIFF / 2, (h - self.GRIFF_HOEHE) / 2, self.GRIFF, self.GRIFF_HOEHE),
                          self.GRIFF / 2, self.GRIFF / 2)
        if self.hasFocus():
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(pal.color(QPalette.Highlight), 2))
            p.drawRoundedRect(kapsel.adjusted(1, 1, -1, -1), kapsel.height() / 2 - 1, kapsel.height() / 2 - 1)


class Pille(QFrame):
    """Schwebende, halbtransparente Kapsel über der Vorschau (Zoom, Vorher/Nachher) mit weichem Schatten."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("Pille")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.setSpacing(2)
        schatten(self, 20, 4, 50)

    def add(self, widget):
        self.layout().addWidget(widget)
        return widget

    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        pal = self.palette()
        fill = pal.color(QPalette.Window)
        fill.setAlphaF(0.88)
        p.setPen(QPen(pal.color(QPalette.Mid), 1))
        p.setBrush(fill)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
