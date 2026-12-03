"""Ansicht „Bögen“: links die Bogenliste mit Miniaturen (★ markieren, „eigene Einstellungen“ je Bogen), in der Mitte
die gemeinsame Vorschau (PDF-Doppelseite, nach dem Rendern das Ergebnis), rechts der Inspektor mit den Einstellungen
des gewählten Bogens. Umblättern, Einleger, Hand und Einband sind Felder des Inspektors; Rendern (Vorschau, Bogen,
Markierte, Ganzes Buch) läuft über das Rendern-Menü des Hauptfensters.
"""
from collections import deque

from PIL import Image
from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import QLabel, QListWidget, QListWidgetItem, QPushButton, QVBoxLayout, QWidget

from bindify import boegen, texte
from bindify_qt import stil
from bindify_qt.vorschau import pil_zu_qimage
from bindify_qt.widgets import Ansicht, doppelseite
from buchgeometrie import auto_verhaeltnis, breitenanteil, klappen_breite

MINIATUR_DPI = 24                      # klein: Miniaturen entstehen nacheinander im Leerlauf des Fensters
TEXTE = texte.TEXTE_ANSICHTEN["boegen"]


class BogenListe(QListWidget):
    """Bogenliste. Die Leertaste markiert den aktuellen Bogen, aber nur, solange die Liste den Fokus hat."""

    def __init__(self, stern_umschalten):
        super().__init__()
        self._stern = stern_umschalten
        self.setObjectName("Bogenliste")
        self.setToolTip(TEXTE["tipp_liste"])
        self.setViewMode(QListWidget.ListMode)             # Miniatur links, Beschriftung rechts: mehr Bögen sichtbar
        self.setMovement(QListWidget.Static)
        self.setUniformItemSizes(True)
        self.setIconSize(QSize(96, 64))
        self.setSpacing(2)
        self.setWordWrap(True)                              # „● eigene Einstellungen“ bricht um statt zu kürzen
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

    def keyPressEvent(self, ev):
        if ev.key() == Qt.Key_Space and not ev.isAutoRepeat() and self.currentRow() >= 0:
            self._stern(self.currentRow())
            ev.accept()
            return
        super().keyPressEvent(ev)


class BoegenAnsicht(Ansicht):
    name = "boegen"
    titel = TEXTE["titel"]
    format_hinweis = True

    def __init__(self, fenster):
        super().__init__(fenster)
        self.liste = BogenListe(self.stern_umschalten)
        self._erzeugung = 0                  # zählt Listenaufbauten: Miniaturen eines alten Buchs verfallen
        self._offen = deque()                # noch fehlende Miniaturen (Bogenindizes)
        self._timer = QTimer(self.liste)
        self._timer.setInterval(0)
        self._timer.timeout.connect(self._naechste_miniatur)

    # ------------------------------------------------------------------ Oberfläche
    def leiste(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(8)
        kopf = QLabel(TEXTE["titel"])
        kopf.setObjectName("Gruppentitel")
        kopf.setContentsMargins(4, 0, 0, 0)
        self.hinweis = QLabel(TEXTE["leer"])
        self.hinweis.setObjectName("Hinweis")
        self.hinweis.setWordWrap(True)
        self.stern_knopf = self._knopf(TEXTE["stern"], TEXTE["tipp_stern"], self._stern_knopf, checkable=True)
        self.alle_knopf = self._knopf(TEXTE["alle"], TEXTE["tipp_alle"], self._fuer_alle)
        self.zuruecksetzen_knopf = self._knopf(TEXTE["zuruecksetzen"], TEXTE["tipp_zurueck"], self._zuruecksetzen)
        for x in (kopf, self.hinweis):
            lay.addWidget(x)
        lay.addWidget(self.liste, 1)
        for k in (self.stern_knopf, self.alle_knopf, self.zuruecksetzen_knopf):
            lay.addWidget(k)
        self._neu_aufbauen()
        f = self.fenster                                   # erst jetzt verbinden: die Rückrufe brauchen die Knöpfe
        self.liste.currentRowChanged.connect(self._zeile_gewaehlt)
        f.buch_geaendert.connect(self._neu_aufbauen)
        f.bogen_geaendert.connect(self._bogen_zeigen)
        f.einstellungen_geaendert.connect(self._beschriftungen)
        return w

    @staticmethod
    def _knopf(text, tipp, fn, checkable=False):
        k = QPushButton(text)
        k.setObjectName("Knopf")
        k.setCheckable(checkable)
        k.setToolTip(tipp)
        k.setCursor(Qt.PointingHandCursor)
        (k.toggled if checkable else k.clicked).connect(lambda _c=False: fn())
        return k

    def vorher_bild(self):
        """Vorder- und Rückseite: die leere Hälfte der Doppelseite ist transparent, damit „Vorher“ dort wie der Render
        den Hintergrund zeigt (nicht weißes Papier). Innenbögen wie in ``Ansicht``."""
        f = self.fenster
        frames = boegen.liste(f.buch) if f.buch is not None else []
        art = frames[f.bogen]["art"] if 0 <= f.bogen < len(frames) else "innen"
        if art == "innen":
            return super().vorher_bild()
        try:
            links, rechts = boegen.bilder(f.buch, f.bogen, 70)
        except Exception:                    # kaputte Seite oder schon geschlossenes Buch: kein Vorher-Bild
            return None
        bild = Image.new("RGBA", (links.width + rechts.width, max(links.height, rechts.height)), (0, 0, 0, 0))
        if art == "vorn":
            bild.paste(rechts.convert("RGBA"), (links.width, 0))
        else:
            bild.paste(links.convert("RGBA"), (0, 0))
        return pil_zu_qimage(bild)

    def inspektor_bogen(self):
        """Ohne geladenes Buch gibt es keinen Bogen: der Schalter „Nur für diesen Bogen“ wäre sinnlos."""
        return self.fenster.bogen if self.fenster.buch is not None else None

    def hilfslinien(self, pfad):
        """Klappenbreite: Falz der Klappe auf der Doppelseite (Außenkante minus Breite), wie der Render sie legt: vorne
        links, hinten rechts, und nur auf dem ersten (vorne) bzw. letzten (hinten) Innenbogen, wo die Klappe offen liegt
        (Vorder- und Rückseite sind geschlossen: keine Linie); Buchgröße:
        Rechteck, das das aufgeschlagene Buch im fertigen Bild einnimmt (Anteil der Bildbreite, Seitenverhältnis des Buchs)."""
        f = self.fenster
        e = f.einst.fuer_bogen(f.bogen)
        if pfad == "cover.klappen_breite_mm":
            seite = getattr(f.buch, "page_w_mm", None)
            if not seite or e.cover.klappen == "aus" or e.cover.ansicht != "none":      # Hardcover/Umschlag: keine Klappen
                return []
            kb = e.cover.klappen_breite_mm
            x = min(0.5, (klappen_breite(seite) if kb is None else kb) / (2 * seite))      # nie über den Falz (0,5) hinaus
            innen = [i for i in range(len(boegen.liste(f.buch))) if boegen.innen_ursprung(f.buch, i) is not None]
            if f.bogen not in innen:
                return []
            return ([("v", x, "seite")] if e.cover.klappen in ("vorne", "beide") and f.bogen == innen[0] else []) + \
                   ([("v", 1 - x, "seite")] if e.cover.klappen in ("hinten", "beide") and f.bogen == innen[-1] else [])
        if pfad == "bild.buchgroesse_pct":           # Rechteck im Buchformat (aufgeschlagen), so breit wie im Render
            seite_b, seite_h = getattr(f.buch, "page_w_mm", None), getattr(f.buch, "page_h_mm", None)
            if not seite_b or not seite_h:
                return []
            ue = e.seiten.ueberstand_mm
            return [("r", (breitenanteil(e.bild.format, e.bild.buchgroesse, seite_b, seite_h, ue),
                           auto_verhaeltnis(seite_b, seite_h, ue)), "bild")]
        return []

    def aktiviert(self):
        self._beschriftungen()
        if self._offen:
            self._timer.start()                              # Miniaturen laufen nur, solange die Ansicht sichtbar ist

    def deaktiviert(self):
        self._timer.stop()

    def abbauen(self):
        self._timer.stop()
        self._offen.clear()

    # ------------------------------------------------------------------ Rendern
    def kann(self, art):
        if art == "markierte":
            return self.fenster.buch is not None and bool(self.fenster.markierungen)
        return super().kann(art)

    # ------------------------------------------------------------------ Liste
    def _beschriftung(self, i):
        f = self.fenster
        buch = f.buch
        seiten = boegen.label(buch, i)
        zeilen = [("★ " if i in f.markierungen else "") + f"Bogen {i + 1}", seiten]
        if f.einst.abweichungen.get(i):
            zeilen.append(TEXTE["eigene"])
        return "\n".join(z for z in zeilen if z)

    def _neu_aufbauen(self):
        self._erzeugung += 1
        self._timer.stop()
        self.liste.blockSignals(True)
        self.liste.clear()
        buch = self.fenster.buch
        n = boegen.anzahl(buch) if buch is not None else 0
        for i in range(n):
            self.liste.addItem(QListWidgetItem(self._beschriftung(i)))
        if n:
            self.liste.setCurrentRow(min(self.fenster.bogen, n - 1))
        self.liste.blockSignals(False)
        self._offen = deque(range(n))
        if n and getattr(self.fenster, "_aktive", self) is self:      # nur sichtbar: sonst startet ``aktiviert`` den Zeitgeber
            self._timer.start()
        self.hinweis.setVisible(not n)
        self._knoepfe()

    def miniaturen_laden(self):
        """Alle fehlenden Miniaturen sofort erzeugen (sonst kommen sie nacheinander im Leerlauf)."""
        while self._offen:
            self._naechste_miniatur()

    def _naechste_miniatur(self):
        if not self._offen:
            self._timer.stop()
            return
        i = self._offen.popleft()
        buch, gen = self.fenster.buch, self._erzeugung
        item = self.liste.item(i)
        if buch is None or item is None:
            return
        try:
            pm = QPixmap.fromImage(pil_zu_qimage(doppelseite(buch, i, MINIATUR_DPI)))
        except Exception:                    # eine kaputte Seite lässt die Miniatur leer, mehr nicht
            return
        if gen == self._erzeugung:
            icon = QIcon(pm)
            icon.addPixmap(pm, QIcon.Selected)            # gewählt: Miniatur nicht einfärben
            item.setIcon(icon)

    def _beschriftungen(self):
        for i in range(self.liste.count()):
            t = self._beschriftung(i)
            if self.liste.item(i).text() != t:
                self.liste.item(i).setText(t)
        self._knoepfe()

    def _zeile_gewaehlt(self, zeile):
        if zeile >= 0:
            self.fenster.bogen_setzen(zeile)
        self._knoepfe()

    def _bogen_zeigen(self, i):
        if i != self.liste.currentRow() and 0 <= i < self.liste.count():
            self.liste.blockSignals(True)
            self.liste.setCurrentRow(i)
            self.liste.blockSignals(False)
        self._knoepfe()

    def _knoepfe(self):
        f = self.fenster
        mit_buch = f.buch is not None and self.liste.count() > 0
        self.stern_knopf.blockSignals(True)
        markiert = mit_buch and f.bogen in f.markierungen
        self.stern_knopf.setChecked(markiert)
        self.stern_knopf.setText(TEXTE["stern_an"] if markiert else TEXTE["stern"])
        self.stern_knopf.blockSignals(False)
        self.stern_knopf.setEnabled(mit_buch)
        self.alle_knopf.setEnabled(mit_buch)
        self.zuruecksetzen_knopf.setEnabled(mit_buch and bool(f.einst.abweichungen.get(f.bogen)))

    # ------------------------------------------------------------------ Aktionen
    def stern_umschalten(self, i):
        f = self.fenster
        if f.buch is None or not 0 <= i < self.liste.count():
            return
        f.markierungen.symmetric_difference_update({i})
        self.liste.item(i).setText(self._beschriftung(i))
        self._knoepfe()
        f.aktionen_aktualisieren()                       # „Markierte …“ im Rendern-Menü ein-/ausschalten

    def _stern_knopf(self):
        self.stern_umschalten(self.fenster.bogen)

    def _fuer_alle(self):
        self.fenster.verlauf.auf_alle_anwenden(self.fenster.bogen)
        self.fenster.meldung(TEXTE["meldung_alle"].format(nr=self.fenster.bogen + 1))

    def _zuruecksetzen(self):
        self.fenster.verlauf.abweichung_entfernen(self.fenster.bogen)
