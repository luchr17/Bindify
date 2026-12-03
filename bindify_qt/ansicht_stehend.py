"""Ansicht „Stehend“: Grundriss (von oben) und Seitenansicht (Höhe) als ``QGraphicsScene``. Kamera mit Sichtkegel und die
drei Lichter sind ziehbare Symbole. Ein Zug ist genau ein Rückgängig-Schritt (``fenster.ziehen_beginnen/-beenden``), die
Vorschau startet erst beim Loslassen. Die Mathematik kommt aus ``buchgeometrie`` (``kugel_zu_welt``,
``grundriss_zu_canvas``, ``canvas_zu_grundriss``, ``begrenzen``); die Werte stehen im Modell unter ``stehend.*``.

Die Symbole werden nie selbst verschoben: Jede Mausbewegung schreibt ins Modell, und die Szene zeichnet sich aus dem
Modell neu (auch bei Rückgängig, Rezepten und Eingaben im Inspektor).
"""
import math
import weakref

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import (QGraphicsItem, QGraphicsItemGroup, QGraphicsPathItem, QGraphicsScene, QGraphicsSimpleTextItem,
                               QGraphicsView, QLabel, QVBoxLayout, QWidget)

from bindify import texte
from bindify.einstellungen import STEH_LICHT_PFAD
from bindify_qt import stil
from bindify_qt.vorschau import pil_zu_qimage
from bindify_qt.widgets import Ansicht
from buchgeometrie import begrenzen, canvas_zu_grundriss, grundriss_zu_canvas, kugel_zu_welt

PLAN_PX = 250                                     # Grundriss-Szene: Quadrat, Mitte = (0, 0)
SIDE_W, SIDE_H = 250, 190                         # Seitenansicht-Szene; Ursprung (Buch) links unten
SIDE_OX, SIDE_OY = 30, SIDE_H - 16
ABSTAND_MIN, ABSTAND_MAX = 0.3, 2.5               # wie Meta von ``stehend.*.abstand``
HOEHE_MIN, HOEHE_MAX = 5.0, 85.0                  # wie Meta von ``stehend.*.el``
SENSOR_MM = 36.0                                  # Vollformat: Sichtkegel aus der Brennweite
GRIFF_R = 8                                       # gezeichneter Radius des Symbols
TREFFER_R = 14                                    # Trefferfläche (größer als das Symbol)
SYMBOLE = ("Kamera", "Hauptlicht", "Aufhellung", "Gegenlicht")

# Farben der Lichter je Schema (hell: kräftiger, damit sie auf hellem Grund lesbar bleiben)
LICHT_FARBEN = {False: {"Hauptlicht": "#d98200", "Aufhellung": "#1f7fd1", "Gegenlicht": "#d63b6b"},
                True: {"Hauptlicht": "#ffb84d", "Aufhellung": "#7fc4ff", "Gegenlicht": "#ff8fb0"}}

T = texte.TEXTE_ANSICHTEN["stehend"]
TITEL_GRUNDRISS, TITEL_SEITE, HILFE = T["grundriss"], T["seite"], T["hilfe"]
BUCHSTABE = {"Kamera": "K", "Hauptlicht": "H", "Aufhellung": "A", "Gegenlicht": "G"}   # Beschriftung im Bild


def pfad_von(name):
    """Modellpfad eines Symbols: ``stehend.kamera`` bzw. ``stehend.hauptlicht`` …"""
    return "stehend." + ("kamera" if name == "Kamera" else STEH_LICHT_PFAD[name])


class Symbol(QGraphicsPathItem):
    """Kamera (Rechteck) oder Licht (Kreis, ausgefüllt = an). Reicht Mausereignisse an die Ansicht weiter."""

    def __init__(self, ansicht, name, art):
        super().__init__()
        self._ansicht = weakref.ref(ansicht)          # schwach: kein Zyklus Ansicht <-> Symbol (LOW-14)
        self.name, self.art = name, art
        pfad = QPainterPath()
        if name == "Kamera":
            pfad.addRoundedRect(QRectF(-9, -6, 18, 12), 2, 2)
        else:
            pfad.addEllipse(QPointF(0, 0), GRIFF_R, GRIFF_R)
        self.setPath(pfad)
        self.setAcceptHoverEvents(True)
        self.setCursor(Qt.OpenHandCursor)
        self.setZValue(10)
        self.farbe, self.an, self.aktiv = QColor("white"), True, False
        self.setToolTip(texte.STEHEND_LEGENDE[BUCHSTABE[name]][1])

    @property
    def ansicht(self):
        return self._ansicht()

    def shape(self):
        p = QPainterPath()
        p.addEllipse(QPointF(0, 0), TREFFER_R, TREFFER_R)
        return p

    def boundingRect(self):
        return QRectF(-TREFFER_R, -TREFFER_R, 2 * TREFFER_R, 2 * TREFFER_R)

    def paint(self, p, option, widget=None):
        p.setRenderHint(QPainter.Antialiasing)
        if self.aktiv:                                            # Griff-Hof beim Überfahren und Ziehen
            hof = QColor(self.farbe)
            hof.setAlpha(60)
            p.setPen(Qt.NoPen)
            p.setBrush(hof)
            p.drawEllipse(QPointF(0, 0), TREFFER_R, TREFFER_R)
        p.setPen(QPen(self.farbe, 2))
        p.setBrush(QBrush(self.farbe) if self.an else Qt.NoBrush)
        p.drawPath(self.path())

    def hoverEnterEvent(self, ev):
        self.aktiv = True
        self.update()

    def hoverLeaveEvent(self, ev):
        self.aktiv = self.ansicht is not None and self.ansicht.zieht == self.name
        self.update()

    def mousePressEvent(self, ev):
        if ev.button() == Qt.LeftButton:
            self.ansicht.zug_beginnen(self.name)
            self.setCursor(Qt.ClosedHandCursor)
            self.aktiv = True
            ev.accept()
        else:
            ev.ignore()

    def mouseMoveEvent(self, ev):
        a = self.ansicht
        if a is None or a.zieht != self.name:
            return
        if not ev.buttons() & Qt.LeftButton:               # die Taste ging verloren (Fensterwechsel): Zug beenden
            self._zug_aus()
            return
        a.zug_bewegt(self.art, ev.scenePos())

    def _zug_aus(self):
        a = self.ansicht
        self.setCursor(Qt.OpenHandCursor)
        self.aktiv = self.isUnderMouse()
        self.update()
        if a is not None:
            a.zug_beenden()

    def sceneEvent(self, ev):
        """Verliert das Symbol den Maus-Griff (Alt-Tab, Menü, Fensterwechsel), kommt kein Loslassen mehr: den Zug dann
        hier beenden, sonst bliebe die Rückgängig-Gruppe offen (kein Undo, keine Vorschau mehr)."""
        if ev.type() == QEvent.UngrabMouse and self.ansicht is not None and self.ansicht.zieht == self.name:
            self._zug_aus()
        return super().sceneEvent(ev)

    def mouseReleaseEvent(self, ev):
        if self.ansicht is not None and self.ansicht.zieht == self.name:
            self._zug_aus()

    def mouseDoubleClickEvent(self, ev):
        self.ansicht.licht_umschalten(self.name)


class Zeichnung(QGraphicsView):
    """Szene hinter einem festen Seitenverhältnis; passt sich der Breite der Leiste an."""

    def __init__(self, szene):
        super().__init__(szene)
        self.setRenderHint(QPainter.Antialiasing)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setFrameShape(QGraphicsView.NoFrame)
        r = szene.sceneRect()
        self.setMinimumSize(200, round(200 * r.height() / r.width()))
        self.setObjectName("Zeichnung")

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        self.fitInView(self.scene().sceneRect(), Qt.KeepAspectRatio)

    def _zug_beenden(self):
        for s in self.scene().items():
            if isinstance(s, Symbol) and s.ansicht is not None and s.ansicht.zieht == s.name:
                s._zug_aus()

    def event(self, ev):
        if ev.type() == QEvent.WindowDeactivate:           # Fenster verliert den Fokus mitten im Zug (Alt-Tab)
            self._zug_beenden()
        return super().event(ev)

    def keyPressEvent(self, ev):
        if ev.key() == Qt.Key_Escape:                      # Esc beendet den Zug (die bisherigen Werte gelten, ein Schritt)
            self._zug_beenden()
        super().keyPressEvent(ev)


class StehendAnsicht(Ansicht):
    name = "stehend"
    titel = T["titel"]
    leiste_breite = 320                 # Grundriss und Seitenansicht brauchen etwas Breite

    def __init__(self, fenster):
        super().__init__(fenster)
        self.zieht = None                              # Name des gerade gezogenen Symbols
        self._skala = {}                               # "plan"/"seite" -> eingefrorener Maßstab während des Zugs
        self._abgebaut = False
        self._schmutzig = True                         # beim nächsten Sichtbarwerden neu zeichnen
        self.plan = QGraphicsScene(-PLAN_PX / 2, -PLAN_PX / 2, PLAN_PX, PLAN_PX, fenster)     # Qt-Eltern: Qt räumt die
        self.seite = QGraphicsScene(0, 0, SIDE_W, SIDE_H, fenster)                              # Szenen mit dem Fenster ab
        self.symbole = {"plan": {}, "seite": {}}
        for art, szene in (("plan", self.plan), ("seite", self.seite)):
            for name in SYMBOLE:
                s = Symbol(self, name, art)
                szene.addItem(s)
                self.symbole[art][name] = s
        self._deko = {}                               # Szene -> Gruppe mit Hilfslinien, Buch, Kegel: je Zeichnen neu

    # ------------------------------------------------------------------ Oberfläche
    def leiste(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(6)
        self.plan_ansicht, self.seite_ansicht = Zeichnung(self.plan), Zeichnung(self.seite)
        for titel, tipp, ansicht in ((TITEL_GRUNDRISS, T["tipp_grundriss"], self.plan_ansicht),
                                     (TITEL_SEITE, T["tipp_seite"], self.seite_ansicht)):
            l = QLabel(titel)
            l.setObjectName("Hilfetext")
            for teil in (l, ansicht):
                teil.setToolTip(tipp)
            lay.addWidget(l)
            lay.addWidget(ansicht)
        self.legende = QLabel()                                    # Buchstaben erklärt, Farben wie die Symbole
        self.legende.setObjectName("Hilfetext")
        self.legende.setWordWrap(True)
        self.legende.setTextFormat(Qt.RichText)
        lay.addWidget(self.legende)
        hilfe = QLabel(HILFE)
        hilfe.setObjectName("Hilfetext")
        hilfe.setWordWrap(True)
        lay.addWidget(hilfe)
        lay.addStretch(1)
        self.fenster.einstellungen_geaendert.connect(self.zeichnen)
        self.fenster.buch_geaendert.connect(self.zeichnen)
        self.zeichnen()
        return w

    dateiformate = ("PNG", "JPEG", "TIFF", "WebP", "AVIF")             # ein PDF gibt es nur im Ganzen Buch

    def inspektor_teile(self):
        return ["papier", "cover", "stehend.kamera", "stehend.hauptlicht", "stehend.aufhellung",
                "stehend.gegenlicht", "stehend", "bild", "export"]

    def inspektor_versteckt(self):
        # Look, Hintergrund und Buchgröße gelten hier nicht (eigener Hintergrund unter „Stehend: Buch“)
        return frozenset({"cover.ansicht", "bild.look", "bild.hintergrund", "bild.buchgroesse_pct"})

    def aktiviert(self):
        self._schmutzig = True
        self.zeichnen()

    def _sichtbar(self):
        """Ist diese Ansicht die gewählte? Eine versteckte Ansicht zeichnet nicht (``aktiviert`` holt es nach)."""
        return getattr(self.fenster, "_aktive", self) is self

    def hintergrund(self):
        return self.fenster.einst.stehend.hintergrund

    def farbschema_gewechselt(self):
        self.zeichnen()

    def abbauen(self):
        """Szenen vor dem Interpreter-Ende leeren und alle Python-Verweise auf Szenen-Items lösen (LOW-14): sonst
        geben Python und Qt dieselben Items beim Abbau doppelt frei. Danach zeichnet die Ansicht nichts mehr."""
        self._abgebaut = True
        self._deko.clear()
        for szene in (self.plan, self.seite):
            szene.clear()
        self.symbole = {"plan": {}, "seite": {}}

    def vorher_bild(self):
        """Cover (erste Seite) des Buchs; ohne Seitenbild ``None`` (dann steht ein Hinweis da)."""
        buch = self.fenster.buch
        try:
            return pil_zu_qimage(buch.page_image(buch.pages[0], 70))
        except Exception:
            return None

    # ------------------------------------------------------------------ Rendern
    def kann(self, art):
        return self.fenster.buch is not None and art in ("vorschau", "bogen")

    def auftraege(self, art):
        from bindify.render_dienst import Auftrag
        f = self.fenster
        if f.buch is None or art not in ("vorschau", "bogen"):
            return None
        n = len(f.buch.pages)
        o = f.einst.als_stehend_optionen(vorschau=art == "vorschau", seiten=n)
        return [Auftrag(f.buch, 0, o)]

    def buch_auftrag(self):
        return None

    # ------------------------------------------------------------------ Modell lesen
    def symbol_werte(self):
        """[(Name, az, el, abstand, an)] der Kamera und der drei Lichter. Kamera ohne Abstand (Auto): 1,0 m."""
        s = self.fenster.einst.stehend
        k = s.kamera
        aus = [("Kamera", k.az, k.el, k.abstand or 1.0, True)]
        for name, pfad in STEH_LICHT_PFAD.items():
            l = getattr(s, pfad)
            aus.append((name, l.az, l.el, l.abstand, bool(l.an)))
        return aus

    def plan_skala(self):
        if "plan" in self._skala:
            return self._skala["plan"]
        r = max([0.5] + [d * math.cos(math.radians(el)) for _, _, el, d, _ in self.symbol_werte()])
        return (PLAN_PX / 2 - 24) / r

    def seiten_skala(self):
        if "seite" in self._skala:
            return self._skala["seite"]
        md = max(1.0, max(d for _, _, _, d, _ in self.symbol_werte()))
        return min(SIDE_W - 56, SIDE_OY - 24) / md

    def plan_punkt(self, az, el, dist):
        x, y, _ = kugel_zu_welt(az, el, dist)
        return QPointF(*grundriss_zu_canvas(x, y, mitte_px=(0.0, 0.0), px_pro_m=self.plan_skala()))

    def seiten_punkt(self, el, dist):
        sp, e = self.seiten_skala(), math.radians(el)
        return QPointF(SIDE_OX + dist * sp * math.cos(e), SIDE_OY - dist * sp * math.sin(e))

    def symbol_position(self, name, art):
        """Szenenkoordinate des Symbols (für Tests und Hilfslinien)."""
        _, az, el, dist, _ = next(s for s in self.symbol_werte() if s[0] == name)
        return self.plan_punkt(az, el, dist) if art == "plan" else self.seiten_punkt(el, dist)

    # ------------------------------------------------------------------ Zeichnen
    def zeichnen(self, *_):
        if self._abgebaut:
            return
        stil_ = stil.aktuell()
        f, farben = stil_.farben, LICHT_FARBEN[stil_.dunkel]
        grund = QColor(f.leinwand)
        for ansicht in (getattr(self, "plan_ansicht", None), getattr(self, "seite_ansicht", None)):
            if ansicht is not None:
                ansicht.setBackgroundBrush(grund)                 # billig: gilt auch für die versteckte Ansicht
        if not self._sichtbar():
            self._schmutzig = True
            return
        self._schmutzig = False
        werte = self.symbol_werte()
        farbe_von = {n: QColor(f.text if n == "Kamera" else farben[n]) for n, *_ in werte}
        if getattr(self, "legende", None) is not None:
            self.legende.setText("  ".join(
                f'<b style="color:{farbe_von[n].name()}">{BUCHSTABE[n]}</b>&nbsp;{n}' for n, *_ in werte)
                + "<br>" + T["legende_ringe"])
        for art in ("plan", "seite"):
            for name, az, el, dist, an in werte:
                s = self.symbole[art][name]
                s.setPos(self.plan_punkt(az, el, dist) if art == "plan" else self.seiten_punkt(el, dist))
                s.farbe, s.an = farbe_von[name], an
                s.update()
        self._zeichne_deko(f, farbe_von, werte)

    def _deko_neu(self, szene):
        """Frische Gruppe für die Deko einer Szene; die alte samt Inhalt wird entfernt (Python behält keine Liste von
        Szenen-Items: ein Item gehört genau einem Besitzer)."""
        alt = self._deko.pop(szene, None)
        if alt is not None:
            szene.removeItem(alt)                 # Python besitzt sie wieder; mit dem Verweis fällt sie samt Kindern weg
        gruppe = QGraphicsItemGroup()
        szene.addItem(gruppe)
        self._deko[szene] = gruppe
        return gruppe

    def _zeichne_deko(self, f, farbe_von, werte):
        gruppen = {self.plan: self._deko_neu(self.plan), self.seite: self._deko_neu(self.seite)}
        linie, text2 = QColor(f.linie), QColor(f.text2)

        def neu(szene, pfad, stift=None, pinsel=None, z=0):
            item = QGraphicsPathItem(pfad, gruppen[szene])
            item.setPen(stift or QPen(Qt.NoPen))
            item.setBrush(pinsel or QBrush(Qt.NoBrush))
            item.setZValue(z)
            return item

        def beschriftung(szene, text, pos, farbe):
            t = QGraphicsSimpleTextItem(text, gruppen[szene])
            t.setBrush(farbe)
            t.setPos(pos.x() - t.boundingRect().width() / 2, pos.y() - 16 - t.boundingRect().height() / 2)
            t.setZValue(11)

        # --- Grundriss: Ringe (Meter), Buch als V, Linien zur Mitte, Sichtkegel
        sc = self.plan_skala()
        ringe = QPainterPath()
        for r in (0.5, 1.0, 1.5, 2.0):
            if r * sc > PLAN_PX / 2 - 4:                                 # nicht über den Szenenrand hinaus
                break
            ringe.addEllipse(QPointF(0, 0), r * sc, r * sc)
        neu(self.plan, ringe, QPen(linie, 1))
        wm = (getattr(self.fenster.buch, "page_w_mm", None) or 210) / 1000.0
        b = math.radians(self.fenster.einst.stehend.oeffnung)
        yb = wm * math.cos(b)
        buch = QPainterPath(QPointF(-wm * math.sin(b) * sc, -yb / 2 * sc))
        buch.lineTo(0, yb / 2 * sc)
        buch.lineTo(wm * math.sin(b) * sc, -yb / 2 * sc)
        pen = QPen(text2, 3)
        pen.setJoinStyle(Qt.RoundJoin)
        pen.setCapStyle(Qt.RoundCap)
        neu(self.plan, buch, pen, z=1)
        for name, az, el, dist, an in werte:
            p = self.symbole["plan"][name].pos()
            pen = QPen(farbe_von[name], 1, Qt.DotLine)
            weg = QPainterPath(p)
            weg.lineTo(0, 0)
            neu(self.plan, weg, pen, z=2)
            beschriftung(self.plan, BUCHSTABE[name], p, farbe_von[name])
        k = self.fenster.einst.stehend.kamera
        pk = self.symbole["plan"]["Kamera"].pos()
        halb = math.atan(SENSOR_MM / 2 / k.brennweite)
        richt = math.atan2(-pk.y(), -pk.x())
        laenge = 70
        kegel = QPolygonF([pk] + [QPointF(pk.x() + laenge * math.cos(richt + w), pk.y() + laenge * math.sin(richt + w))
                                  for w in (-halb, halb)])
        fl = QColor(farbe_von["Kamera"])
        fl.setAlpha(40)
        neu(self.plan, _poly(kegel), QPen(text2, 1), QBrush(fl), z=3)

        # --- Seitenansicht: Boden, Buch, Grenzwinkel, Linien zum Buch
        boden = QPainterPath(QPointF(8, SIDE_OY))
        boden.lineTo(SIDE_W - 8, SIDE_OY)
        neu(self.seite, boden, QPen(text2, 1))
        grenzen = QPainterPath()
        for el in (HOEHE_MIN, HOEHE_MAX):
            grenzen.moveTo(SIDE_OX, SIDE_OY)
            grenzen.lineTo(SIDE_OX + 200 * math.cos(math.radians(el)), SIDE_OY - 200 * math.sin(math.radians(el)))
        neu(self.seite, grenzen, QPen(linie, 1))
        stand = QPainterPath()
        stand.addRoundedRect(QRectF(SIDE_OX - 6, SIDE_OY - 26, 8, 26), 1.5, 1.5)
        neu(self.seite, stand, None, QBrush(text2), z=1)
        for name, *_ in werte:
            p = self.symbole["seite"][name].pos()
            weg = QPainterPath(p)
            weg.lineTo(SIDE_OX, SIDE_OY - 8)
            neu(self.seite, weg, QPen(farbe_von[name], 1, Qt.DotLine), z=2)
            beschriftung(self.seite, BUCHSTABE[name], p, farbe_von[name])

    # ------------------------------------------------------------------ Ziehen
    def zug_beginnen(self, name):
        self.zieht = name
        self._skala = {"plan": self.plan_skala(), "seite": self.seiten_skala()}     # Maßstab festhalten
        self.fenster.ziehen_beginnen()

    def zug_beenden(self):
        if self.zieht is None:
            return
        self.zieht = None
        self._skala = {}
        self.fenster.ziehen_beenden()
        self.zeichnen()                                                  # Maßstab neu anpassen

    def zug_bewegt(self, art, szenenpunkt):
        """Symbol ``self.zieht`` wurde in der Zeichnung ``art`` ("plan" oder "seite") nach ``szenenpunkt`` gezogen:
        Azimut/Abstand (Grundriss) bzw. Höhe/Abstand (Seitenansicht) ins Modell schreiben."""
        name = self.zieht
        _, az, el, dist, _ = next(s for s in self.symbol_werte() if s[0] == name)
        pfad = pfad_von(name)
        auto = name == "Kamera" and self.fenster.einst.stehend.kamera.abstand is None
        if art == "plan":
            x, y = canvas_zu_grundriss(szenenpunkt.x(), szenenpunkt.y(), mitte_px=(0.0, 0.0), px_pro_m=self.plan_skala())
            rho = math.hypot(x, y)
            if rho > 1e-6:                                               # genau über dem Buch: Azimut bleibt
                az = math.degrees(math.atan2(x, -y))
                if not auto:
                    dist = rho / math.cos(math.radians(el))
        else:
            dx, dy = szenenpunkt.x() - SIDE_OX, SIDE_OY - szenenpunkt.y()
            el = math.degrees(math.atan2(dy, max(1.0, dx)))
            if not auto:
                dist = math.hypot(max(1.0, dx), dy) / self.seiten_skala()
        az, el, dist = begrenzen(az, el, dist, hoehe_min=HOEHE_MIN, hoehe_max=HOEHE_MAX,
                                 abstand_min=ABSTAND_MIN, abstand_max=ABSTAND_MAX)
        werte = [(pfad + ".az", round(az, 2)), (pfad + ".el", round(el, 2))]
        if not auto:
            werte.append((pfad + ".abstand", round(dist, 3)))
        self.fenster.verlauf.aendern_mehrere(werte)         # ein Schritt, ein Abgleich des Inspektors je Mausbewegung

    def licht_umschalten(self, name):
        if name == "Kamera":
            return
        pfad = pfad_von(name) + ".an"
        self.fenster.verlauf.aendern(pfad, not self.fenster.einst.get(pfad))


def _poly(polygon):
    p = QPainterPath()
    p.addPolygon(polygon)
    p.closeSubpath()
    return p

