"""Rückgängig/Wiederholen für Einstellungen, ohne GUI-Import.

Jeder Schritt speichert den Zustand davor und danach (``Einstellungen.als_dict``): so sind auch Sammeländerungen
wie „auf alle Bögen“ oder ein Rezept ein Schritt. Ein Drag oder gezogener Schieber = eine Gruppe = ein Schritt.
"""
import copy
from contextlib import contextmanager


class _Schritt:
    __slots__ = ("vorher", "nachher", "gruppe")

    def __init__(self, vorher, nachher, gruppe):
        self.vorher, self.nachher, self.gruppe = vorher, nachher, gruppe


class Verlauf:
    def __init__(self, einst, grenze=200):
        self.einst = einst
        self.grenze = grenze
        self._rueck, self._wieder, self._beobachter = [], [], []
        self._offen = 0            # Verschachtelungstiefe von gruppe_beginnen
        self._offen_vorher = None
        self._gruppe_fehler = False   # eine Gruppe endete mit Ausnahme: die äußerste wird zurückgerollt
        self._letzte = None        # Schlüssel des Schritts, den die vorige Änderung erzeugt/erweitert hat
        self._zusatz = {}          # Name -> (holen, setzen): Zustand außerhalb der Einstellungen, siehe zusatz()

    # --- Zusatzzustand
    def zusatz(self, name, holen, setzen):
        """Zustand außerhalb von ``Einstellungen`` (z. B. die Anordnung) gehört zu jedem Schritt: ``holen()`` liefert
        eine unabhängige Kopie (vergleichbar mit ``==``), ``setzen(wert)`` stellt sie wieder her. Rückgängig und
        Wiederholen rufen ``setzen`` nach ``aus_dict`` und vor dem Melden auf."""
        self._zusatz[name] = (holen, setzen)

    def _zustand(self):
        d = self.einst.als_dict()
        if self._zusatz:
            d["_zusatz"] = {n: holen() for n, (holen, _s) in self._zusatz.items()}
        return d

    def _herstellen(self, d):
        zusatz = d.get("_zusatz", {})
        self.einst.aus_dict({k: v for k, v in d.items() if k != "_zusatz"})
        for n, (_h, setzen) in self._zusatz.items():
            if n in zusatz:
                setzen(copy.deepcopy(zusatz[n]))     # der Schritt behält sein Original: der lebende Zustand ist eine Kopie

    # --- Zustand
    @property
    def kann_rueckgaengig(self):
        return bool(self._rueck)

    @property
    def kann_wiederholen(self):
        return bool(self._wieder)

    def bei_aenderung(self, callback):
        """callback() läuft nach jeder Änderung, auch nach Rückgängig/Wiederholen und mitten in einer Gruppe.
        Liefert eine Funktion, die den Rückruf wieder abmeldet."""
        self._beobachter.append(callback)

        def abmelden():
            if callback in self._beobachter:
                self._beobachter.remove(callback)
        return abmelden

    def _melden(self):
        for cb in list(self._beobachter):
            cb()

    # --- Änderungen
    def aendern(self, pfad, wert, gruppe=None, bogen=None, frei_bogen=None):
        """Feld setzen (bogen=None: global, sonst als Abweichung dieses Bogens). ``frei_bogen``: beim globalen Setzen
        die Abweichung dieses Bogens für das Feld mit entfernen (er zeigt dann den neuen Wert). ``gruppe``: Schlüssel, der
        unmittelbar aufeinanderfolgende Änderungen mit demselben Schlüssel zu einem Schritt vereint. Der Schlüssel
        endet mit jeder Änderung anderen Schlüssels, mit Rückgängig/Wiederholen und mit gruppe_beenden(); wer zwei
        Drags ohne etwas dazwischen trennen will, ruft nach dem ersten gruppe_beenden() oder wählt neue Schlüssel.
        Bevorzugt: gruppe_beginnen() beim Drücken, gruppe_beenden() beim Loslassen."""
        if bogen is None:
            def setzen(e):
                e.setzen(pfad, wert)
                if frei_bogen is not None:
                    e.abweichung_entfernen(frei_bogen, pfad)
            self._mutieren(setzen, gruppe)
        else:
            self._mutieren(lambda e: e.abweichung_setzen(bogen, pfad, wert), gruppe)

    def aendern_mehrere(self, paare, gruppe=None):
        """Mehrere globale Felder ``[(pfad, wert), ...]`` auf einmal setzen: ein Schritt, EINE Meldung an die Beobachter
        (Drags, die mehrere Felder je Mausbewegung ändern, lösen sonst je Feld einen Abgleich der Oberfläche aus)."""
        paare = list(paare)

        def setzen(e):
            for pfad, wert in paare:
                e.setzen(pfad, wert)
        self._mutieren(setzen, gruppe)

    def abweichung_entfernen(self, bogen, pfad=None, gruppe=None):
        self._mutieren(lambda e: e.abweichung_entfernen(bogen, pfad), gruppe)

    def auf_alle_anwenden(self, bogen):
        self._mutieren(lambda e: e.auf_alle_anwenden(bogen), None)

    def ersetzen(self, neu, gruppe=None):
        """Alles durch ``neu`` (Einstellungen) ersetzen, z. B. Projekt öffnen oder Rezept: ein Schritt."""
        self._mutieren(lambda e: e.uebernehmen(neu), gruppe)

    def _begrenzen(self):
        ueber = len(self._rueck) - max(0, self.grenze)       # grenze 0: nichts behalten (nicht `[:-0]`, das nichts löscht)
        if ueber > 0:
            del self._rueck[:ueber]

    def _mutieren(self, fn, gruppe):
        if self._offen:                       # in einer Gruppe zählt nur Anfang und Ende: keine Schnappschüsse je Änderung
            fn(self.einst)
            self._melden()
            return
        vorher = self._zustand()
        fn(self.einst)                        # ungültige Werte werfen hier, bevor etwas geändert ist
        nachher = self._zustand()
        if nachher == vorher:
            return
        if gruppe is not None and self._rueck and self._letzte == gruppe:
            schritt = self._rueck[-1]
            schritt.nachher = nachher
            if nachher == schritt.vorher:     # 30 → 40 → 30: kein Schritt, der nichts ändert
                self._rueck.pop()
                gruppe = None
        else:
            self._rueck.append(_Schritt(vorher, nachher, gruppe))
            self._begrenzen()
        self._letzte = gruppe
        self._wieder.clear()
        self._melden()

    # --- Gruppen
    def gruppe_beginnen(self):
        if not self._offen:
            self._offen_vorher = self._zustand()
            self._gruppe_fehler = False
        self._offen += 1

    def gruppe_beenden(self, verwerfen=False):
        """Gruppe schließen: die Änderungen darin werden ein Schritt. ``verwerfen`` (auch eine Ausnahme in einer
        verschachtelten Gruppe) stellt beim Schließen der äußersten den Zustand vor der Gruppe wieder her."""
        self._letzte = None
        if not self._offen:
            return
        self._gruppe_fehler = self._gruppe_fehler or verwerfen
        self._offen -= 1
        if self._offen:
            return
        vorher, self._offen_vorher = self._offen_vorher, None
        if self._gruppe_fehler:
            self._gruppe_fehler = False
            self._herstellen(vorher)
            self._melden()
            return
        nachher = self._zustand()
        if nachher != vorher:
            self._rueck.append(_Schritt(vorher, nachher, None))
            self._begrenzen()
            self._wieder.clear()
            self._melden()                    # jetzt gibt es Rückgängig

    @contextmanager
    def gruppe(self):
        """Mehrere Änderungen = ein Schritt. Endet der Block mit einer Ausnahme, bleibt keine Teiländerung."""
        self.gruppe_beginnen()
        try:
            yield
        except BaseException:
            self.gruppe_beenden(verwerfen=True)
            raise
        self.gruppe_beenden()

    # --- Rückgängig / Wiederholen
    def rueckgaengig(self):
        if self._offen or not self._rueck:
            return
        schritt = self._rueck.pop()
        self._letzte = None
        self._wieder.append(schritt)
        self._herstellen(schritt.vorher)
        self._melden()

    def wiederholen(self):
        if self._offen or not self._wieder:
            return
        schritt = self._wieder.pop()
        self._letzte = None
        self._rueck.append(schritt)
        self._herstellen(schritt.nachher)
        self._melden()
