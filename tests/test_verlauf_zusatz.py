"""Verlauf mit Zusatzzustand (z. B. Anordnung): gehört zu jedem Schritt. Kein Qt, kein Blender."""
import copy

from bindify.einstellungen import Einstellungen
from bindify.verlauf import Verlauf


class Zusatz:
    """Zustand außerhalb der Einstellungen, wie ``fenster.anordnung``."""
    def __init__(self):
        self.wert = None

    def holen(self):
        return copy.deepcopy(self.wert)

    def setzen(self, wert):
        self.wert = copy.deepcopy(wert)


def bauen():
    e, z = Einstellungen(), Zusatz()
    v = Verlauf(e)
    v.zusatz("anordnung", z.holen, z.setzen)
    return e, z, v


def schritte(v):
    return len(v._rueck)


def test_zusatz_allein_ist_ein_schritt_und_rueckgaengig_stellt_ihn_her():
    e, z, v = bauen()
    v.gruppe_beginnen()
    z.wert = {"buecher": [1]}
    v.gruppe_beenden()
    assert schritte(v) == 1
    v.rueckgaengig()
    assert z.wert is None
    v.wiederholen()
    assert z.wert == {"buecher": [1]}


def test_einstellungen_und_zusatz_zusammen_sind_ein_schritt():
    e, z, v = bauen()
    alt = e.get("licht.hoehe")
    v.gruppe_beginnen()
    v.aendern("licht.hoehe", 40.0)
    z.wert = {"buecher": [1, 2]}
    v.gruppe_beenden()
    assert schritte(v) == 1
    v.rueckgaengig()
    assert e.get("licht.hoehe") == alt and z.wert is None
    v.wiederholen()
    assert e.get("licht.hoehe") == 40.0 and z.wert == {"buecher": [1, 2]}


def test_ohne_aenderung_kein_schritt():
    e, z, v = bauen()
    z.wert = {"a": 1}
    v.gruppe_beginnen()
    v.gruppe_beenden()                                    # holen() vor und nach der Gruppe gleich
    assert schritte(v) == 0


def test_beobachter_sieht_den_wiederhergestellten_zusatz():
    e, z, v = bauen()
    gesehen = []
    v.bei_aenderung(lambda: gesehen.append(copy.deepcopy(z.wert)))
    v.gruppe_beginnen()
    z.wert = {"x": 1}
    v.gruppe_beenden()
    v.rueckgaengig()
    assert gesehen[-1] is None                            # Zusatz steht schon zurück, wenn gemeldet wird
    v.wiederholen()
    assert gesehen[-1] == {"x": 1}


def test_verlauf_ohne_zusatz_bleibt_wie_vorher():
    e = Einstellungen()
    v = Verlauf(e)
    v.aendern("licht.hoehe", 41.0)
    assert schritte(v) == 1 and "_zusatz" not in v._rueck[0].vorher
    v.rueckgaengig()
    assert e.get("licht.hoehe") != 41.0
