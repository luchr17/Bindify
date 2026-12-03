"""Einstieg der Qt-Oberfläche: ``Fenster`` ist das Hauptfenster, ``main`` startet die Anwendung."""
import os
import signal

from PySide6.QtCore import QEvent, QLibraryInfo, QLocale, QObject, QTimer, QTranslator
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

import plattform
from bindify.konstanten import HERE
from bindify_qt import stil
from bindify_qt.hauptfenster import Hauptfenster as Fenster
from bindify_qt.merker import Merker

__all__ = ["Fenster", "main"]

ICON = os.path.join(HERE, "assets", "icon", "bindify_256.png")


def qt_deutsch(app):
    """Deutsche Texte der Qt-Standarddialoge (Knöpfe, Datei- und Farbdialog): ``qtbase_de.qm`` aus dem Qt-Ordner (im
    Bundle mitgeliefert). Gibt den Übersetzer zurück (Referenz halten) oder None, wenn die Datei fehlt."""
    import PySide6

    t = QTranslator(app)
    paket = os.path.dirname(PySide6.__file__)
    for ordner in (QLibraryInfo.path(QLibraryInfo.TranslationsPath),                  # Qt-Installation
                   os.path.join(paket, "Qt", "translations"),                          # PyInstaller-Paket (macOS)
                   os.path.join(paket, "translations")):                               # PySide6 unter Windows
        if t.load(QLocale(QLocale.German, QLocale.Germany), "qtbase", "_", ordner):
            app.installTranslator(t)
            return t
    return None


def signale_einrichten(app):
    """SIGTERM beendet die App geordnet (``app.quit()``, dabei baut ``aboutToQuit`` das Fenster ab: Blender endet,
    Temp-Ordner verschwinden). Python-Signalhandler laufen nur, wenn der Hauptthread Python-Code ausführt; eine
    ruhende Qt-Ereignisschleife tut das nie. Darum weckt ein leerer 250-ms-Timer den Interpreter (PySide-Standardmuster).
    Muss vor dem ersten ``plattform.tempo_setzen`` laufen: Dessen eigener SIGTERM-Handler (für die CLI) sieht dann einen
    fremden Handler und lässt ihn in Ruhe. Gibt den Timer zurück (Referenz halten). Windows: nichts zu tun."""
    if os.name == "nt":
        return None
    signal.signal(signal.SIGTERM, lambda signum, frame: app.quit())
    herzschlag = QTimer(app)
    herzschlag.timeout.connect(lambda: None)
    herzschlag.start(250)
    return herzschlag


def dateien_aus_argumenten(argv):
    """Dateien auf der Kommandozeile (``argv[1:]``): vorhandene PDFs und Projekte. Optionen (``--…``) und die
    Prozessnummer, die macOS beim Start aus dem Finder anhängt (``-psn_…``), zählen nicht."""
    return [a for a in argv[1:] if not a.startswith("-") and os.path.isfile(a)]


class DateiOeffner(QObject):
    """macOS meldet „Datei öffnen“ (Doppelklick, auf das Dock-Symbol ziehen) als ``QEvent.FileOpen`` an die Anwendung,
    je Datei ein Ereignis. Der Filter sammelt sie kurz und gibt sie dem Fenster zusammen (mehrere Bilder = EINE
    Bildfolge). Kommen sie vor dem Fenster (Start per Doppelklick), gehen sie mit ``fenster_setzen`` hinüber."""
    SAMMELN_MS = 150

    def __init__(self, app):
        super().__init__(app)
        self.fenster, self.wartend = None, []
        self._takt = QTimer(self)
        self._takt.setSingleShot(True)
        self._takt.setInterval(self.SAMMELN_MS)
        self._takt.timeout.connect(self._abgeben)
        app.installEventFilter(self)

    def eventFilter(self, obj, ev):
        if ev.type() == QEvent.FileOpen:
            self.oeffnen(ev.file())
            return True
        return False

    def oeffnen(self, pfad):
        self.wartend.append(pfad)
        if self.fenster is not None:
            self._takt.start()                      # jedes weitere Ereignis verlängert das Sammeln

    def _abgeben(self):
        pfade, self.wartend = self.wartend, []
        if pfade and self.fenster is not None:
            self.fenster.dateien_oeffnen(pfade)

    def fenster_setzen(self, fenster):
        self.fenster = fenster
        self._abgeben()


def main(argv):
    app = QApplication.instance() or QApplication(argv)
    app.setApplicationName("Bindify")
    app.setWindowIcon(QIcon(ICON))                  # Fenster- und Dock-Symbol (auch beim Start aus dem Quellcode)
    uebersetzer = qt_deutsch(app)
    stil.anwenden(app)                              # vor dem ersten Fenster
    herzschlag = signale_einrichten(app)            # vor dem Fenster: dessen Konstruktor ruft plattform.tempo_setzen
    oeffner = DateiOeffner(app)
    # Zuletzt-Liste und Fenstergröße; die Liste der tkinter-GUI wird nur gelesen, nie beschrieben
    f = Fenster(merker=Merker(plattform.config_datei("bindify_qt.json"), alt=plattform.config_datei("zuletzt.json")))
    f.show()
    oeffner.wartend += dateien_aus_argumenten(argv)  # zusammen mit Dateien aus dem Finder: mehrere Bilder = eine Bildfolge
    oeffner.fenster_setzen(f)                       # der Fenster-Konstruktor hängt ``aboutToQuit`` an den Abbau
    code = app.exec()
    del herzschlag, uebersetzer
    return code
