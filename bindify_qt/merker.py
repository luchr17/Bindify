"""Was die App sich zwischen zwei Starten merkt: Fenstergeometrie, Leistenbreiten, aktive Ansicht, Vorschau-Automatik,
Erscheinungsbild und die Zuletzt-Liste (PDFs und Projekte).

Eine kleine JSON-Datei; jeder Fehler beim Lesen oder Schreiben wird verschluckt (reiner Komfort). Geschrieben wird
atomar (Hilfsdatei, dann ersetzen), damit ein Absturz keine halbe Datei hinterlässt. ``Merker`` ohne Pfad merkt sich
nichts: so schreiben Tests nie in die echten Einstellungen. ``alt``: Pfad der ``zuletzt.json`` der tkinter-GUI, nur
gelesen, solange es noch keine eigene Liste gibt.
"""
import json
import os
import tempfile

from bindify.buch import TRENNER, quelle_pfade, quelle_vorhanden

MAX_ZULETZT = 10


class Merker:
    def __init__(self, pfad=None, alt=None):
        self.pfad, self._alt = pfad, alt
        self._daten = self._lesen(pfad) if pfad else {}
        if "zuletzt" not in self._daten and alt:
            liste = self._lesen(alt, liste=True)
            self._daten["zuletzt"] = [p for p in liste if isinstance(p, str)]

    @staticmethod
    def _lesen(pfad, liste=False):
        try:
            with open(pfad, encoding="utf-8") as f:
                d = json.load(f)
        except (OSError, ValueError):
            d = None
        art = list if liste else dict
        return d if isinstance(d, art) else art()

    def _speichern(self):
        if not self.pfad:
            return
        ordner = os.path.dirname(os.path.abspath(self.pfad))
        tmp = None
        try:
            os.makedirs(ordner, exist_ok=True)
            fd, tmp = tempfile.mkstemp(prefix=".merker_", suffix=".tmp", dir=ordner)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(self._daten, f, ensure_ascii=False, indent=1)
            os.replace(tmp, self.pfad)
            tmp = None
        except OSError:
            pass
        finally:
            if tmp is not None:
                try:
                    os.remove(tmp)
                except OSError:
                    pass

    # --- Allgemeine Werte (JSON-fähig): Leistenbreiten, Ansicht, Vorschau-Automatik, Erscheinungsbild
    def wert(self, name, standard=None):
        return self._daten.get(name, standard)

    def wert_setzen(self, name, wert):
        self.werte_setzen({name: wert})

    def werte_setzen(self, werte):
        """Mehrere Werte mit EINEM Schreibvorgang."""
        if all(self._daten.get(k, self) == v for k, v in werte.items()):       # nichts Neues: nicht schreiben
            return
        self._daten.update(werte)
        self._speichern()

    # --- Fenster
    def geometrie(self):
        g = self._daten.get("geometrie")
        return g if isinstance(g, str) else None

    def geometrie_setzen(self, base64):
        self.wert_setzen("geometrie", base64)

    # --- Startordner des PDF-Dialogs
    def ordner(self):
        """Ordner des zuletzt geöffneten PDFs, nur wenn es ihn noch gibt (sonst None: Dialog startet auf dem Schreibtisch)."""
        o = self._daten.get("ordner")
        return o if isinstance(o, str) and os.path.isdir(o) else None

    def ordner_merken(self, ordner):
        self.wert_setzen("ordner", ordner)

    # --- Zuletzt geöffnet
    @staticmethod
    def _absolut(pfad):
        """Jeden Pfad einer Quelle absolut machen (eine Bildfolge sind mehrere, mit ``TRENNER`` verbunden)."""
        return TRENNER.join(os.path.abspath(p) for p in quelle_pfade(pfad))

    @classmethod
    def _schluessel(cls, pfad):
        return TRENNER.join(os.path.normcase(p) for p in quelle_pfade(cls._absolut(pfad)))   # Windows: C:\A.pdf = c:\a.pdf

    def _liste(self):
        liste = self._daten.get("zuletzt")
        return [p for p in liste if isinstance(p, str)] if isinstance(liste, list) else []

    def zuletzt(self):
        """Neueste zuerst, nur noch vorhandene Dateien. Prüft die Dateien (auf einem getrennten Netzlaufwerk kann das
        dauern): darum nur beim Aufbau des Menüs, nie beim Merken."""
        return [p for p in self._liste() if quelle_vorhanden(p)][:MAX_ZULETZT]      # auch Bildfolgen

    def zuletzt_merken(self, pfad):
        pfad = self._absolut(pfad)
        schluessel = self._schluessel(pfad)
        rest = [p for p in self._liste() if self._schluessel(p) != schluessel]
        self.wert_setzen("zuletzt", ([pfad] + rest)[:MAX_ZULETZT])

    def zuletzt_leeren(self):
        self.wert_setzen("zuletzt", [])
