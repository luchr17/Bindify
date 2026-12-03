"""Warteschlangen-Zentrum: zeigt den laufenden Render und die wartenden Aufträge. Dort lassen sie sich stoppen,
umsortieren (Ziehen, ↑/↓, „Als Nächstes“), mit anderer Dateiart/anderem Ziel neu einreihen oder auf die aktuellen
Einstellungen bringen. Die Logik liegt im ``Hauptfenster`` (``schlange_*``); dieses Fenster zeigt nur an und ruft auf.
"""
import os
from dataclasses import dataclass, field

from PySide6.QtCore import QByteArray, Qt, QTimer
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QDialog, QFrame, QHBoxLayout, QLabel, QListWidget,
                               QListWidgetItem, QProgressBar, QPushButton, QVBoxLayout)

from bindify.texte import dauer_text, rest_text

LEER_TEXT = "Keine wartenden Renders. Was du über „Rendern“ startest, während schon einer läuft, landet hier."


@dataclass
class Eintrag:
    """Ein Render-Auftrag mit festem Ziel. ``start()`` startet ihn im Dienst (Ticket oder None). ``quelle``: Schnappschuss
    zum Neubauen (Ansicht, Art, Buch, Bögen, Aufträge ohne Kodierung); ``wahl``: (Format, Größe, Ziel-MB) und
    ``wahl_ziel`` (Pfad aus dem Speichern-Dialog) – beides lässt sich im Zentrum ändern."""
    nummer: int
    titel: str
    start: object
    dauer: float = None
    info: dict = field(default_factory=dict)
    ganz: bool = False
    wahl: tuple = ("PNG", None, None)
    wahl_ziel: str = ""
    quelle: dict = field(default_factory=dict)

    @property
    def format(self):
        return self.wahl[0]

    def zeile(self):
        """Zweite Zeile im Zentrum: „JPEG · Datei.jpg“ bzw. „PNG · in Ordner“."""
        ziel = self.info.get("ziel") or self.wahl_ziel
        ort = (f"in {os.path.basename(os.path.normpath(ziel))}/" if self.info.get("ordner")
               else os.path.basename(ziel))
        teile = [self.quelle.get("pdf_name") or "", self.format, ort]
        if self.dauer:
            teile.append(f"ca. {dauer_text(self.dauer)}")
        return " · ".join(t for t in teile if t)


class WarteschlangeFenster(QDialog):
    """Nicht-modales Fenster „Warteschlange“. ``aktualisieren()`` liest alles neu aus dem Hauptfenster."""

    def __init__(self, fenster):
        super().__init__(fenster)
        self.fenster = fenster
        self.setWindowTitle("Warteschlange")
        self.setModal(False)
        self.resize(520, 440)

        self.lauf_titel = QLabel()
        self.lauf_titel.setObjectName("Gruppentitel")
        self.lauf_text = QLabel()
        self.lauf_text.setObjectName("Hinweis")
        self.lauf_text.setWordWrap(True)
        self.lauf_balken = QProgressBar()
        self.lauf_balken.setTextVisible(False)
        self.stoppen_knopf = QPushButton("Stoppen")
        self.stoppen_knopf.setToolTip("Bricht den laufenden Render ab. Die wartenden starten danach weiter "
                                      "(außer die Warteschlange ist angehalten).")
        self.stoppen_knopf.clicked.connect(fenster.abbrechen)
        kopf = QHBoxLayout()
        kopf.addWidget(self.lauf_titel, 1)
        kopf.addWidget(self.stoppen_knopf)
        lauf = QFrame()
        lv = QVBoxLayout(lauf)
        lv.addLayout(kopf)
        lv.addWidget(self.lauf_text)
        lv.addWidget(self.lauf_balken)

        self.anhalten = QCheckBox("Warteschlange anhalten")
        self.anhalten.setToolTip("Angehalten startet nach dem laufenden Render nichts Neues; neue Renders warten hier. "
                                 "Haken weg: es geht weiter.")
        self.anhalten.toggled.connect(fenster.schlange_anhalten)

        self.warte_titel = QLabel()
        self.warte_titel.setObjectName("Gruppentitel")
        self.liste = QListWidget()
        self.liste.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.liste.setDragDropMode(QAbstractItemView.InternalMove)
        self.liste.setDefaultDropAction(Qt.MoveAction)
        self.liste.setDropIndicatorShown(True)
        self.liste.setSpacing(2)
        self.liste.setToolTip("Ziehen ändert die Reihenfolge (auch mehrere gewählte). Doppelklick oder ↩: ändern. "
                              "Rechtsklick: alle Befehle.")
        self.liste.model().rowsMoved.connect(self._gezogen)
        self.liste.itemSelectionChanged.connect(self._knoepfe)
        self.liste.itemDoubleClicked.connect(lambda _i: self._aendern())
        self.leer = QLabel(LEER_TEXT)
        self.leer.setObjectName("Hinweis")
        self.leer.setWordWrap(True)

        self.hoch_knopf = self._knopf("↑", "Eins nach vorn.", lambda: self._schieben(-1))
        self.runter_knopf = self._knopf("↓", "Eins nach hinten.", lambda: self._schieben(1))
        self.zuerst_knopf = self._knopf("Als Nächstes", "Startet direkt nach dem laufenden Render.", self._zuerst)
        self.aendern_knopf = self._knopf("Ändern …", "Dateiart, Verwendung und Speicherort neu wählen.", self._aendern)
        self.uebernehmen_knopf = self._knopf(
            "Aktuelle Einstellungen", "Übernimmt die Einstellungen, die jetzt im Inspektor stehen (Licht, Kamera, "
            "Papier …), für diesen Auftrag. Bögen, Dateiart und Ziel bleiben.", self._uebernehmen)
        self.entfernen_knopf = self._knopf("Entfernen", "Nimmt die gewählten Aufträge aus der Warteschlange.",
                                           self._entfernen)
        self.leeren_knopf = self._knopf("Alle entfernen", "Leert die Warteschlange; der laufende Render läuft weiter.",
                                        fenster.warteschlange_leeren)
        reihe = QHBoxLayout()
        for k in (self.hoch_knopf, self.runter_knopf, self.zuerst_knopf, self.aendern_knopf, self.uebernehmen_knopf):
            reihe.addWidget(k)
        reihe.addStretch(1)
        reihe2 = QHBoxLayout()
        reihe2.addWidget(self.entfernen_knopf)
        reihe2.addStretch(1)
        reihe2.addWidget(self.leeren_knopf)

        self._tastatur(lauf)
        aussen = QVBoxLayout(self)
        aussen.addWidget(lauf)
        aussen.addWidget(self.anhalten)
        aussen.addSpacing(6)
        aussen.addWidget(self.warte_titel)
        aussen.addWidget(self.liste, 1)
        aussen.addWidget(self.leer)
        aussen.addLayout(reihe)
        aussen.addLayout(reihe2)
        self.aktualisieren()
        geometrie = fenster.merker.wert("warteschlange_geometrie", None)
        if isinstance(geometrie, str) and geometrie:
            self.restoreGeometry(QByteArray.fromBase64(geometrie.encode("ascii")))

    def _tastatur(self, lauf):
        """Befehle als Aktionen: Kürzel im Fenster, Rechtsklick-Menü der Liste (und „Stoppen“ auf dem laufenden
        Render), Kürzel stehen in den Tooltips der Knöpfe."""
        def aktion(text, tasten, fn, knopf=None):
            a = QAction(text, self)
            a.setShortcuts([QKeySequence(t) if isinstance(t, str) else t for t in tasten])
            a.setShortcutContext(Qt.WindowShortcut)
            a.triggered.connect(lambda _c=False: fn())
            self.addAction(a)
            if knopf is not None and a.shortcuts():
                knopf.setToolTip(f"{knopf.toolTip()} ({a.shortcuts()[0].toString(QKeySequence.NativeText)})")
            return a
        self.aktion_zuerst = aktion("Als Nächstes", ["Ctrl+Shift+Up"], self._zuerst, self.zuerst_knopf)
        self.aktion_hoch = aktion("Nach vorn", ["Ctrl+Up"], lambda: self._schieben(-1), self.hoch_knopf)
        self.aktion_runter = aktion("Nach hinten", ["Ctrl+Down"], lambda: self._schieben(1), self.runter_knopf)
        self.aktion_aendern = aktion("Ändern …", ["Return", "Enter"], self._aendern, self.aendern_knopf)
        self.aktion_uebernehmen = aktion("Aktuelle Einstellungen übernehmen", [], self._uebernehmen)
        self.aktion_entfernen = aktion("Entfernen", [QKeySequence.Delete, "Backspace"], self._entfernen,
                                       self.entfernen_knopf)
        self.aktion_stoppen = aktion("Laufenden Render stoppen", ["Ctrl+."], self.fenster.abbrechen,
                                     self.stoppen_knopf)
        aktion("Schließen", [QKeySequence.Close], self.close)
        trenner = QAction(self)
        trenner.setSeparator(True)
        self.liste.setContextMenuPolicy(Qt.ActionsContextMenu)
        self.liste.addActions([self.aktion_zuerst, self.aktion_hoch, self.aktion_runter, trenner,
                               self.aktion_aendern, self.aktion_uebernehmen, trenner, self.aktion_entfernen])
        lauf.setContextMenuPolicy(Qt.ActionsContextMenu)
        lauf.addAction(self.aktion_stoppen)

    def hideEvent(self, ev):
        self.fenster.merker.wert_setzen("warteschlange_geometrie", bytes(self.saveGeometry().toBase64()).decode("ascii"))
        super().hideEvent(ev)

    def keyPressEvent(self, ev):
        if ev.key() in (Qt.Key_Return, Qt.Key_Enter):      # QDialog drückte sonst den ersten Knopf
            self._aendern()
            return
        if ev.key() in (Qt.Key_Delete, Qt.Key_Backspace):  # falls das Kürzel nicht greift (Fenster nicht aktiv)
            self._entfernen()
            return
        super().keyPressEvent(ev)

    def _knopf(self, text, tipp, fn):
        k = QPushButton(text)
        k.setToolTip(tipp)
        k.clicked.connect(lambda _c=False: fn())
        return k

    # ------------------------------------------------------------------ Anzeige
    def aktualisieren(self):
        """Laufenden Render und Liste aus dem Hauptfenster übernehmen; die Auswahl bleibt erhalten."""
        f = self.fenster
        lauf = f.laufender_eintrag
        if lauf is not None:
            self.lauf_titel.setText(f"Läuft: {lauf.titel}")
            self.lauf_text.setText(lauf.zeile())
        elif f._export_laeuft:
            self.lauf_titel.setText("Läuft")
            self.lauf_text.setText("")
        else:
            self.lauf_titel.setText("Gerade läuft kein Render")
            self.lauf_text.setText("Angehalten: nichts startet, bis der Haken weg ist." if f.schlange_angehalten else "")
        self.lauf_balken.setVisible(f._export_laeuft)
        self.stoppen_knopf.setEnabled(f._export_laeuft)
        if hasattr(self, "aktion_stoppen"):
            self.aktion_stoppen.setEnabled(f._export_laeuft)
        self.fortschritt()
        self.anhalten.blockSignals(True)
        self.anhalten.setChecked(f.schlange_angehalten)
        self.anhalten.blockSignals(False)

        gewaehlt = self._gewaehlt()
        schlange = list(f._warteschlange)
        dauer = sum(e.dauer for e in schlange if e.dauer)
        self.warte_titel.setText(f"Wartend: {len(schlange)}" + (f" · ca. {dauer_text(dauer)}" if dauer else ""))
        self.liste.blockSignals(True)
        self.liste.clear()
        for i, e in enumerate(schlange):
            item = QListWidgetItem(f"{i + 1}.  {e.titel}\n      {e.zeile()}")
            item.setData(Qt.UserRole, e.nummer)
            item.setToolTip(e.info.get("ziel") or e.wahl_ziel)
            self.liste.addItem(item)
            item.setSelected(e.nummer in gewaehlt)
        self.liste.blockSignals(False)
        self.liste.setVisible(bool(schlange))
        self.leer.setVisible(not schlange)
        self._knoepfe()

    def fortschritt(self):
        """Nur Balken und Positionszeile des laufenden Renders (häufig, ohne die Liste neu zu bauen)."""
        f = self.fenster
        if not f._export_laeuft:
            return
        anteil = f._export_info.get("anteil", 0.0)
        self.lauf_balken.setValue(int(anteil * 100))
        lauf = f.laufender_eintrag
        teile = [f._position_text(), f"{int(anteil * 100)} %"]
        rest = f._export_info.get("rest")
        if rest is not None:
            teile.append(rest_text(rest))
        self.lauf_text.setText("\n".join(t for t in (lauf.zeile() if lauf else "", " · ".join(teile)) if t))

    def _gewaehlt(self):
        return [it.data(Qt.UserRole) for it in self.liste.selectedItems()]

    def _knoepfe(self):
        n = len(self._gewaehlt())
        zeilen = self.liste.count()
        reihen = sorted(self.liste.row(it) for it in self.liste.selectedItems())
        self.hoch_knopf.setEnabled(n >= 1 and reihen[0] > 0)
        self.runter_knopf.setEnabled(n >= 1 and reihen[-1] < zeilen - 1)
        self.zuerst_knopf.setEnabled(n >= 1 and reihen != list(range(n)))
        self.aendern_knopf.setEnabled(n == 1)
        self.uebernehmen_knopf.setEnabled(n >= 1)
        self.entfernen_knopf.setEnabled(n >= 1)
        self.leeren_knopf.setEnabled(zeilen > 0)
        if hasattr(self, "aktion_zuerst"):
            for aktion, knopf in ((self.aktion_zuerst, self.zuerst_knopf), (self.aktion_hoch, self.hoch_knopf),
                                  (self.aktion_runter, self.runter_knopf), (self.aktion_aendern, self.aendern_knopf),
                                  (self.aktion_uebernehmen, self.uebernehmen_knopf),
                                  (self.aktion_entfernen, self.entfernen_knopf)):
                aktion.setEnabled(knopf.isEnabled())
            self.aktion_stoppen.setEnabled(self.stoppen_knopf.isEnabled())

    # ------------------------------------------------------------------ Aktionen
    def _gezogen(self, *_):
        QTimer.singleShot(0, self._ordnen)             # nicht mitten im Verschieben des Modells neu aufbauen

    def _ordnen(self):
        reihenfolge = [self.liste.item(i).data(Qt.UserRole) for i in range(self.liste.count())]
        self.fenster.schlange_ordnen(reihenfolge)

    def _schieben(self, schritt):
        self.fenster.schlange_schieben(self._gewaehlt(), schritt)

    def _zuerst(self):
        self.fenster.schlange_zuerst(self._gewaehlt())

    def _aendern(self):
        g = self._gewaehlt()
        if len(g) == 1:
            self.fenster.schlange_aendern(g[0], eltern=self)

    def _uebernehmen(self):
        self.fenster.schlange_uebernehmen(self._gewaehlt())

    def _entfernen(self):
        self.fenster.schlange_entfernen(self._gewaehlt())
