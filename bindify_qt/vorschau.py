"""Große Vorschau: zoombare Bildfläche mit Vorher/Nachher-Umschalter und PDF-Drop im leeren Zustand."""
import io

import numpy as np
from PIL import Image, ImageDraw
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QFrame, QGraphicsDropShadowEffect, QGraphicsScene, QGraphicsView, QLabel,
                               QStackedLayout, QToolButton, QWidget)

from bindify_qt import stil
from bindify_qt.widgets import DropFlaeche
from buchgeometrie import aufloesung


def pil_zu_qimage(bild):
    """PIL-Bild als QImage (RGBA bleibt mit Transparenz, alles andere wird RGB). ``copy()``: QImage kennt den Puffer
    von ``tobytes`` sonst nur geliehen."""
    if bild.mode == "RGBA":
        b, h = bild.size
        return QImage(bild.tobytes(), b, h, 4 * b, QImage.Format_RGBA8888).copy()
    bild = bild.convert("RGB")
    b, h = bild.size
    return QImage(bild.tobytes(), b, h, 3 * b, QImage.Format_RGB888).copy()


HINTERGRUND_RGBA = {"black": (0, 0, 0, 255), "white": (255, 255, 255, 255), "white_seamless": (255, 255, 255, 255),
                    "transparent": (0, 0, 0, 0)}


def qimage_zu_pil(bild):
    q = bild.convertToFormat(QImage.Format_RGBA8888)
    return Image.frombytes("RGBA", (q.width(), q.height()), bytes(q.constBits()))


def rahmen_geometrie(breite, hoehe, format_name, lange_kante=1500, rand=0.06, auto_verhaeltnis=None):
    """(Leinwand-B, Leinwand-H, x, y, w, h): Leinwand im Format ``format_name`` und das darin eingepasste Bild
    (``breite`` × ``hoehe``) mit seiner Lage. ``gerahmt`` und die Hilfslinien über „Vorher“ rechnen damit."""
    b, h = aufloesung(format_name, lange_kante, auto_verhaeltnis)
    s = min(b * (1 - 2 * rand) / breite, h * (1 - 2 * rand) / hoehe)
    w, hh = max(1, round(breite * s)), max(1, round(hoehe * s))
    return b, h, (b - w) // 2, (h - hh) // 2, w, hh


def gerahmt(bild, format_name, hintergrund, dateiformat, lange_kante=1500, rand=0.06, auto_verhaeltnis=None):
    """„Vorher“ im Bildformat des Exports: Leinwand im Seitenverhältnis ``format_name`` und mit dem Hintergrund des
    Exports, ``bild`` (QImage, z. B. die PDF-Doppelseite) darin zentriert und mit ``rand`` Luft eingepasst. Läuft wie
    „Nachher“ durch ``wie_export`` (JPEG/PDF Weiß, Transparenz als Schachbrett), nur ohne JPEG-Komprimierung.
    Transparente Teile von ``bild`` (leere Hälfte von Vorder-/Rückseite) zeigen den Hintergrund, wie im Render."""
    quelle = qimage_zu_pil(bild)
    b, h, x, y, w, hh = rahmen_geometrie(quelle.width, quelle.height, format_name, lange_kante, rand, auto_verhaeltnis)
    leinwand = Image.new("RGBA", (b, h), HINTERGRUND_RGBA.get(hintergrund, (255, 255, 255, 255)))
    quelle = quelle.resize((w, hh), Image.LANCZOS)
    leinwand.alpha_composite(quelle, (x, y))
    box = quelle.getchannel("A").getbbox()             # Rahmenlinie nur um die sichtbaren Seiten
    if box:
        ImageDraw.Draw(leinwand).rectangle([x + box[0] - 1, y + box[1] - 1, x + box[2], y + box[3]],
                                           outline=(150, 150, 150, 255))
    return wie_export(leinwand, "PDF" if dateiformat in ("JPEG", "PDF") else dateiformat)


def wie_export(bild, dateiformat, jpeg_qualitaet=92):
    """Vorschaubild so, wie das fertige Bild im gewählten Dateiformat aussieht: JPEG und PDF kennen keine
    Transparenz (Weiß) und JPEG komprimiert verlustbehaftet; bei PNG, TIFF, WebP und AVIF bleibt Transparenz als
    Schachbrett sichtbar. Gibt ein RGB-Bild zurück."""
    rgba = bild.convert("RGBA")
    if dateiformat in ("JPEG", "PDF"):
        aus = Image.alpha_composite(Image.new("RGBA", rgba.size, "white"), rgba).convert("RGB")
        if dateiformat == "JPEG":
            puffer = io.BytesIO()
            aus.save(puffer, "JPEG", quality=int(jpeg_qualitaet))
            puffer.seek(0)
            aus = Image.open(puffer).convert("RGB")
        return aus
    if rgba.getchannel("A").getextrema()[0] < 255:
        y, x = np.indices((rgba.height, rgba.width))                # Schachbrett aus 16-px-Feldern, ohne Python-Schleife
        grau = np.where(((x // 16 + y // 16) % 2) == 0, 245, 204).astype(np.uint8)
        grund = Image.fromarray(np.dstack([grau, grau, grau, np.full_like(grau, 255)]), "RGBA")
        return Image.alpha_composite(grund, rgba).convert("RGB")
    return rgba.convert("RGB")


class ZoomAnsicht(QGraphicsView):
    """Bildfläche: Mausrad zoomt, Ziehen verschiebt. ``angepasst``: Bild passt ins Fenster (bis zum ersten Zoomen)."""

    def __init__(self, szene):
        super().__init__(szene)
        self.setRenderHint(QPainter.SmoothPixmapTransform)
        self.setDragMode(QGraphicsView.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.angepasst = True

    ZOOM_MIN, ZOOM_MAX = 0.05, 20.0                      # Maßstab der Ansicht (1 = ein Bildpixel je Bildschirmpunkt)

    def zoom(self, faktor):
        """Maßstab um ``faktor`` ändern, begrenzt auf ``ZOOM_MIN`` … ``ZOOM_MAX``."""
        jetzt = self.transform().m11()
        faktor = min(self.ZOOM_MAX, max(self.ZOOM_MIN, jetzt * faktor)) / jetzt if jetzt > 0 else 1.0
        self.angepasst = False
        self.scale(faktor, faktor)

    def einpassen(self):
        self.angepasst = True
        r = self.sceneRect()
        if not r.isEmpty():
            self.fitInView(r, Qt.KeepAspectRatio)

    def wheelEvent(self, ev):
        dy = ev.angleDelta().y()
        if dy:
            self.zoom(1.15 ** (dy / 120))
        ev.accept()

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        if self.angepasst:
            self.einpassen()


class Vorschau(QWidget):
    """Neutrale Fläche mit dem Bild (weicher Schatten). Darüber schweben Kapseln: oben Vorher | Nachher und der
    Hinweis, unten Zoom. Im leeren Zustand die Drop-Fläche. ``vorher``/``nachher`` sind QImage oder ``None``;
    ``modus`` ist "vorher" oder "nachher"."""
    RAND = 56                                  # Luft um das Bild (Szene), Platz für den Schatten
    bild_geaendert = Signal()                  # ein Bild erscheint oder verschwindet (Zoom-Kürzel an-/ausschalten)

    def __init__(self):
        super().__init__()
        self.setObjectName("Vorschau")
        self.setAttribute(Qt.WA_StyledBackground)
        self.vorher = self.nachher = None
        self.modus = "vorher"
        self._abgebaut = False
        self.szene = QGraphicsScene(self)
        self._item = None
        self._linien, self._linien_items = [], []         # Hilfslinien über „Vorher“: (x0, y0, x1, y1) in Bildpixeln
        self.view = ZoomAnsicht(self.szene)
        self.view.setFrameShape(QFrame.NoFrame)
        self.drop_flaeche = DropFlaeche("<div style='font-size:18px; font-weight:600'>PDF hierher ziehen</div>"
                                      "<div style='margin-top:4px'>oder klicken und PDF wählen</div>")
        self.hinweis = QLabel()
        self.hinweis.setObjectName("Hinweis")
        self.platzhalter = QLabel()                      # statt der Drop-Fläche, wenn Inhalt da ist, aber noch kein Bild
        self.platzhalter.setObjectName("Hinweis")
        self.platzhalter.setAlignment(Qt.AlignCenter)
        self.platzhalter.setWordWrap(True)
        self.platzhalter.setMargin(48)

        self.flaechen = QStackedLayout(self)
        self.flaechen.setContentsMargins(0, 0, 0, 0)
        self.flaechen.addWidget(self.drop_flaeche)
        self.flaechen.addWidget(self.platzhalter)
        self.flaechen.addWidget(self.view)

        # schwebende Kapseln (Kinder dieses Widgets, über der Fläche)
        self.kopf = stil.Pille(self)
        seg = stil.Segment()
        self.vorher_knopf = self._umschalter(seg, "Vorher (PDF)", "vorher", "Zeigt die PDF-Seiten, wie sie sind.")
        self.nachher_knopf = self._umschalter(seg, "Nachher (Render)", "nachher",
                                              "Zeigt das gerechnete Bild (nach dem ersten Rendern).")
        self.kopf.add(seg)
        self.hinweis_pille = stil.Pille(self)
        self.hinweis_pille.add(self.hinweis)
        self.hinweis_pille.layout().setContentsMargins(14, 6, 14, 6)
        self.hinweis_pille.hide()
        self.hinweis.hide()
        self.format_label = QLabel()
        self.format_label.setObjectName("Hinweis")
        self.format_label.setToolTip("So wird das fertige Bild: Seitenverhältnis, Dateiformat und Größe (lange Kante).")
        self.format_pille = stil.Pille(self)
        self.format_pille.add(self.format_label)
        self.format_pille.layout().setContentsMargins(14, 6, 14, 6)
        self.format_pille.hide()
        self.zoom_pille = stil.Pille(self)
        self.zoom_knoepfe = []
        for symbol, tip, fn in (("minus", "Verkleinern", lambda: self.zoomen(1 / 1.25)),
                                ("plus", "Vergrößern", lambda: self.zoomen(1.25)),
                                ("einpassen", "Ins Fenster einpassen", self.einpassen)):
            k = QToolButton()
            k.setObjectName("Symbol")
            k.setToolTip(tip)
            stil.symbol(k, symbol, "text", 16)
            k.clicked.connect(lambda _c=False, fn=fn: fn())
            self.zoom_pille.add(k)
            self.zoom_knoepfe.append(k)
        self._aktualisieren()

    def hat_bild(self):
        """Zeigt die Vorschau gerade ein Bild (sonst Drop-Fläche oder Platzhalter)?"""
        return self._item is not None

    def zoomen(self, faktor):
        if self.hat_bild():                              # auf der leeren Fläche gibt es nichts zu zoomen
            self.view.zoom(faktor)

    def einpassen(self):
        if self.hat_bild():
            self.view.einpassen()

    def _umschalter(self, seg, text, modus, tipp):
        k = QToolButton()
        k.setText(text)
        k.setToolTip(tipp)
        k.setCheckable(True)
        k.clicked.connect(lambda _c=False: self.zeige(modus))
        seg.add(k)
        return k

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        self._pillen_setzen()

    def _pillen_setzen(self):
        """Kapseln anordnen: Vorher|Nachher oben mittig, Hinweis oben rechts, Zoom unten mittig, Format unten links.
        Wird es zu eng (kleines Fenster), rutscht Hinweis bzw. Format in eine zweite Reihe statt zu überlappen."""
        for pille in (self.kopf, self.zoom_pille, self.hinweis_pille, self.format_pille):
            pille.adjustSize()
        b, h, luft = self.width(), self.height(), 16
        kopf, zoom, hinweis, fmt = self.kopf, self.zoom_pille, self.hinweis_pille, self.format_pille
        kopf.move(max(0, (b - kopf.width()) // 2), luft)
        zoom.move(max(0, (b - zoom.width()) // 2), max(0, h - zoom.height() - luft))
        x, y = b - hinweis.width() - luft, luft + (kopf.height() - hinweis.height()) // 2
        if kopf.isVisibleTo(self) and x < kopf.geometry().right() + 12:        # überlappt Vorher|Nachher: darunter
            y = kopf.geometry().bottom() + 8
        hinweis.move(max(0, x), max(0, y))
        x, y = luft, max(0, h - fmt.height() - luft)
        if zoom.isVisibleTo(self) and x + fmt.width() > zoom.geometry().left() - 12:     # überlappt den Zoom: darüber
            y = zoom.geometry().top() - fmt.height() - 8
        fmt.move(x, max(0, y))
        for pille in (kopf, zoom, hinweis, fmt):
            pille.raise_()

    def setze_vorher(self, bild):
        self.vorher = bild
        self._aktualisieren()

    def setze_nachher(self, bild):
        self.nachher = bild
        self._aktualisieren()

    def abbauen(self):
        """Szene leeren und Verweise auf ihre Items lösen (LOW-14); danach zeigt die Vorschau nichts mehr."""
        self._abgebaut = True
        self._item, self._linien_items = None, []
        self.szene.clear()

    def leeren(self):
        self.vorher = self.nachher = None
        self.modus = "vorher"
        self._aktualisieren()

    def zeige(self, modus):
        self.modus = modus
        self._aktualisieren()

    def hilfslinien_setzen(self, linien):
        """Gestrichelte Linien ``(x0, y0, x1, y1)`` in Bildpixeln über „Vorher“ (z. B. Falz oder Rand beim Ziehen eines
        Schiebers); leere Liste entfernt sie. Sofort, ohne Rendern; in „Nachher“ unsichtbar."""
        self._linien = list(linien)
        self._linien_zeichnen()

    def _linien_zeichnen(self):
        if self._abgebaut:
            return
        for it in self._linien_items:
            self.szene.removeItem(it)
        self._linien_items = []
        if self._item is None or self.modus != "vorher":
            return
        stift = QPen(QColor(255, 59, 48), 2, Qt.DashLine)
        stift.setCosmetic(True)                            # bleibt beim Zoomen zwei Pixel dick
        for l in self._linien:
            it = self.szene.addLine(*l, stift)
            it.setZValue(10)
            self._linien_items.append(it)

    def platzhalter_setzen(self, text):
        """Hinweistext statt der Drop-Fläche im leeren Zustand (Inhalt geladen, noch kein Bild); leer = Drop-Fläche."""
        self.platzhalter.setText(text)
        self._aktualisieren()

    def format_setzen(self, text):
        """Kapsel unten links: Format des fertigen Bildes (z. B. „4:5 · PNG · 4000 px“); leer = ausblenden."""
        self.format_label.setText(text)
        self.format_pille.setVisible(self.kopf.isVisibleTo(self) and bool(text))      # nur die Kapsel, nicht das Bild neu bauen
        self._pillen_setzen()

    def hinweis_setzen(self, text):
        self.hinweis.setText(text)
        self.hinweis.setVisible(bool(text))
        self.hinweis_pille.setVisible(bool(text))
        self._pillen_setzen()

    def _aktualisieren(self):
        if self._abgebaut:
            return
        if self.modus == "nachher" and self.nachher is None:
            self.modus = "vorher"                          # „Nachher“ gibt es nicht mehr: nicht auf einer leeren Fläche stehen
        self.vorher_knopf.setChecked(self.modus == "vorher")
        self.nachher_knopf.setChecked(self.modus == "nachher")
        self.nachher_knopf.setEnabled(self.nachher is not None)
        bild = self.vorher if self.modus == "vorher" else self.nachher
        if self._item is not None:
            self.szene.removeItem(self._item)
            self._item = None
        leer = self.vorher is None and self.nachher is None
        self.kopf.setVisible(not leer)
        self.zoom_pille.setVisible(not leer)
        self.format_pille.setVisible(not leer and bool(self.format_label.text()))
        for k in self.zoom_knoepfe:
            k.setEnabled(bild is not None)
        if bild is None:
            leer_flaeche = self.platzhalter if self.platzhalter.text() else self.drop_flaeche
            self.flaechen.setCurrentWidget(leer_flaeche if leer else self.view)
            self._linien_zeichnen()
            self._pillen_setzen()
            self.bild_geaendert.emit()
            return
        self._item = self.szene.addPixmap(QPixmap.fromImage(bild))
        self._item.setTransformationMode(Qt.SmoothTransformation)
        self._schatten(self._item)
        r = self._item.boundingRect()
        self.szene.setSceneRect(r.adjusted(-self.RAND, -self.RAND, self.RAND, self.RAND))
        self.flaechen.setCurrentWidget(self.view)
        self._linien_zeichnen()
        if self.view.angepasst:
            self.view.einpassen()
        self._pillen_setzen()
        self.bild_geaendert.emit()

    @staticmethod
    def _schatten(item):
        e = QGraphicsDropShadowEffect()
        e.setBlurRadius(44)
        e.setOffset(0, 10)
        e.setColor(QColor(0, 0, 0, 90))
        item.setGraphicsEffect(e)
