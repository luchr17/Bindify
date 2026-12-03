"""Nutzertest Runde 2: Warteschlange für Einzel-Renders (Punkt 11) und Vorschau je Ansicht (Punkt 19). Offscreen,
Fake-Render statt Blender."""
import os
import threading

import pytest
from PIL import Image

from bindify.render_dienst import Auftrag, RenderDienst
from bindify_qt.hauptfenster import Hauptfenster
from bindify_qt.widgets import Ansicht
from tests.qt.test_hauptfenster import FakeBuch, FakeDialoge, Rahmen, _geladen

pytestmark = pytest.mark.qt


class TorRahmen(Rahmen):
    """Wie ``Rahmen``; Anordnung rendert blau (Bögen rot), „Ganzes Buch“ wartet wie ``render`` am ``tor``; ein Ziel
    mit ``kaputt`` im Namen schlägt fehl."""

    def render(self, book, idx, out, **kw):
        if "kaputt" in out:
            self.aufrufe.append((idx, out, kw))
            raise RuntimeError("Traceback …\nKaputter Bogen")
        super().render(book, idx, out, **kw)

    def anordnung(self, a, out, abbrechen=None, **kw):
        self.aufrufe.append(("anordnung", out, kw))
        if self.tor is not None:
            self.tor.wait(5)
        Image.new("RGB", (80, 60), "blue").save(out)

    def buch(self, book, ziel, **kw):
        self.buch_aufrufe.append((ziel, kw))
        if self.tor is not None:
            self.tor.wait(5)
        return ziel


@pytest.fixture
def rahmen():
    return TorRahmen()


@pytest.fixture
def dialoge():
    return FakeDialoge()


def _fabrik(rahmen):
    return lambda **r: RenderDienst(rahmen.render, rahmen.anordnung, rahmen.buch, laufend=rahmen.laufend,
                                    entprellung_s=0, tick_s=0.01, **r)


@pytest.fixture
def fenster(qtbot, rahmen, dialoge):
    f = Hauptfenster(dienst_fabrik=_fabrik(rahmen), buch_lader=FakeBuch, dialoge=dialoge)
    qtbot.addWidget(f)
    return f


def _bogen_rendern(f, dialoge, ziel):
    dialoge.ziel = str(ziel)
    f.aktion_rendern["bogen"].trigger()


# ------------------------------------------------------------------ Punkt 11: Warteschlange
def test_drei_einzel_renders_laufen_nacheinander_mit_eigenen_einstellungen(fenster, rahmen, dialoge, tmp_path, qtbot):
    _geladen(fenster, tmp_path, rahmen)
    fenster.aktion_auto_vorschau.setChecked(False)
    fenster.verlauf.aendern("bild.hintergrund", "black")
    fenster.aktion_auto_vorschau.setChecked(True)              # Auto-Vorschau an (rechnet einmal): sie muss auf die Schlange warten
    qtbot.waitUntil(lambda: len(rahmen.aufrufe) == 1 and not fenster.dienst.beschaeftigt, timeout=5000)
    qtbot.wait(20)
    rahmen.aufrufe.clear()
    rahmen.tor = threading.Event()
    ziele = [tmp_path / f"{n}.png" for n in "abc"]
    _bogen_rendern(fenster, dialoge, ziele[0])
    qtbot.waitUntil(lambda: bool(rahmen.aufrufe), timeout=5000)
    fenster.bogen_setzen(1)
    fenster.verlauf.aendern("bild.hintergrund", "white")       # Schnappschuss: Job 2 rendert Weiß, Job 1 bleibt Schwarz
    _bogen_rendern(fenster, dialoge, ziele[1])
    fenster.bogen_setzen(2)
    _bogen_rendern(fenster, dialoge, ziele[2])
    assert fenster.rendern_knopf.isEnabled() and fenster.aktion_rendern["bogen"].isEnabled()
    assert fenster.aktion_rendern["buch"].isEnabled(), "auch Ganzes Buch lässt sich anhängen"
    assert not fenster.aktion_rendern["vorschau"].isEnabled()
    # zwei wartende Bögen, ungemessen je 30 s: die Summe steht mit dabei
    assert fenster.schlange_label.text() == "Warteschlange: 2 · ca. 1 Min." and not fenster.schlange_label.isHidden()
    assert len(rahmen.aufrufe) == 1, "nie zwei Renders gleichzeitig"
    rahmen.tor.set()
    qtbot.waitUntil(lambda: len(rahmen.aufrufe) == 4, timeout=5000)
    exporte, vorschau = rahmen.aufrufe[:3], rahmen.aufrufe[3]
    assert [a[1] for a in exporte] == [str(z) for z in ziele]
    assert [a[0] for a in exporte] == [0, 1, 2]
    assert [a[2]["background"] for a in exporte] == ["black", "white", "white"]
    assert all(a[2]["quality"] != "Vorschau" for a in exporte)
    assert vorschau[2]["quality"] == "Vorschau", "die Auto-Vorschau kommt erst nach der leeren Warteschlange"
    assert all(os.path.exists(z) for z in ziele)
    assert fenster.schlange_label.isHidden() and not fenster._export_laeuft


def test_waehrend_ganzes_buch_kommt_ein_bogen_in_die_warteschlange(fenster, rahmen, dialoge, tmp_path, qtbot):
    _geladen(fenster, tmp_path, rahmen)
    fenster.aktion_auto_vorschau.setChecked(False)
    rahmen.tor = threading.Event()
    dialoge.ordner = str(tmp_path / "buch")
    fenster.aktion_rendern["buch"].trigger()
    qtbot.waitUntil(lambda: bool(rahmen.buch_aufrufe), timeout=5000)
    assert fenster.aktion_rendern["bogen"].isEnabled() and not fenster.aktion_rendern["vorschau"].isEnabled()
    _bogen_rendern(fenster, dialoge, tmp_path / "x.png")
    assert [e.titel for e in fenster._warteschlange] == ["Bogen 1"] and rahmen.aufrufe == []
    rahmen.tor.set()
    qtbot.waitUntil(lambda: (tmp_path / "x.png").exists() and not fenster._export_laeuft, timeout=5000)


def test_abbrechen_trifft_nur_den_laufenden_render(fenster, rahmen, dialoge, tmp_path, qtbot):
    _geladen(fenster, tmp_path, rahmen)
    fenster.aktion_auto_vorschau.setChecked(False)
    rahmen.blockieren = True
    a, b = tmp_path / "a.png", tmp_path / "b.png"
    _bogen_rendern(fenster, dialoge, a)
    qtbot.waitUntil(lambda: bool(rahmen.laufend), timeout=5000)
    _bogen_rendern(fenster, dialoge, b)
    rahmen.blockieren = False                                  # der zweite Render läuft durch
    fenster.abbrechen_knopf.click()
    qtbot.waitUntil(lambda: b.exists() and not fenster._export_laeuft, timeout=5000)
    assert not a.exists()
    assert fenster.schlange_label.isHidden()


def test_warteschlange_leeren_laesst_den_laufenden_render_fertig_werden(fenster, rahmen, dialoge, tmp_path, qtbot):
    _geladen(fenster, tmp_path, rahmen)
    fenster.aktion_auto_vorschau.setChecked(False)
    rahmen.tor = threading.Event()
    ziele = [tmp_path / f"{n}.png" for n in "abc"]
    for z in ziele:
        _bogen_rendern(fenster, dialoge, z)
    qtbot.waitUntil(lambda: bool(rahmen.aufrufe), timeout=5000)
    assert not fenster.schlange_leeren_knopf.isHidden()
    fenster.schlange_leeren_knopf.click()
    assert fenster.schlange_label.text() == "Warteschlange" and fenster.schlange_leeren_knopf.isHidden()
    rahmen.tor.set()
    qtbot.waitUntil(lambda: not fenster._export_laeuft, timeout=5000)
    qtbot.wait(50)
    assert ziele[0].exists() and not ziele[1].exists() and not ziele[2].exists()
    assert len(rahmen.aufrufe) == 1


def test_fehler_in_der_warteschlange_bleibt_am_ende_sichtbar(fenster, rahmen, dialoge, tmp_path, qtbot):
    _geladen(fenster, tmp_path, rahmen)
    fenster.aktion_auto_vorschau.setChecked(False)
    rahmen.tor = threading.Event()
    gut = tmp_path / "gut.png"
    _bogen_rendern(fenster, dialoge, tmp_path / "erst.png")
    qtbot.waitUntil(lambda: bool(rahmen.aufrufe), timeout=5000)
    _bogen_rendern(fenster, dialoge, tmp_path / "kaputt.png")
    _bogen_rendern(fenster, dialoge, gut)
    rahmen.tor.set()
    qtbot.waitUntil(lambda: gut.exists() and not fenster._export_laeuft, timeout=5000)
    assert "Kaputter Bogen" in fenster.statuszeile.text()
    assert fenster.statuszeile.property("fehler")


# ------------------------------------------------------------------ Punkt 19: Vorschau gehört ihrer Ansicht
class BoegenTest(Ansicht):
    name, titel = "boegen", "Bögen"


class AnordnungTest(Ansicht):
    name, titel = "anordnung", "Anordnung"

    def auftraege(self, art):
        return [Auftrag(anordnung={"buecher": []}, optionen={"quality": art})]


@pytest.fixture
def zwei(qtbot, rahmen, dialoge, tmp_path):
    f = Hauptfenster(dienst_fabrik=_fabrik(rahmen), buch_lader=FakeBuch, dialoge=dialoge,
                     ansichten=[BoegenTest, AnordnungTest])
    qtbot.addWidget(f)
    f.aktion_auto_vorschau.setChecked(False)
    _geladen(f, tmp_path)
    return f


def _farbe(bild):
    return bild.pixelColor(bild.width() // 2, bild.height() // 2).getRgb()[:3]


def _vorschau(f, qtbot):
    f.aktion_rendern["vorschau"].trigger()
    qtbot.waitUntil(lambda: f._vorschau_ticket is None and not f.dienst.beschaeftigt, timeout=5000)


def test_jede_ansicht_zeigt_ihr_eigenes_nachher(zwei, qtbot):
    _vorschau(zwei, qtbot)
    assert _farbe(zwei.vorschau.nachher) == (255, 0, 0)
    zwei.ansicht_waehlen("anordnung")
    assert zwei.vorschau.nachher is None, "Anordnung hat noch kein eigenes Ergebnis: Bögen-Bild nicht zeigen"
    _vorschau(zwei, qtbot)
    assert _farbe(zwei.vorschau.nachher) == (0, 0, 255)
    zwei.ansicht_waehlen("boegen")
    assert _farbe(zwei.vorschau.nachher) == (255, 0, 0), "Bögen zeigt sein eigenes Bild, nicht das der Anordnung"
    assert zwei.vorschau.modus == "vorher"
    zwei.ansicht_waehlen("anordnung")
    assert _farbe(zwei.vorschau.nachher) == (0, 0, 255)


def test_anordnung_ticket_aendert_nachher_der_boegen_nicht(zwei, rahmen, qtbot):
    _vorschau(zwei, qtbot)
    rot = zwei.vorschau.nachher
    zwei.ansicht_waehlen("anordnung")
    rahmen.tor = threading.Event()
    zwei.aktion_rendern["vorschau"].trigger()
    qtbot.waitUntil(lambda: bool(rahmen.aufrufe) and rahmen.aufrufe[-1][0] == "anordnung", timeout=5000)
    ticket = zwei._vorschau_ticket
    zwei.ansicht_waehlen("boegen")
    rahmen.tor.set()
    qtbot.waitUntil(lambda: not zwei.dienst.beschaeftigt, timeout=5000)
    qtbot.wait(50)
    zwei._vorschau_ticket, zwei._vorschau_ansicht = ticket, "anordnung"      # auch ein durchgekommenes Ergebnis …
    zwei._bei_fertig(ticket, Image.new("RGB", (80, 60), "blue"))
    assert zwei.vorschau.nachher is rot                                       # … ändert das Bögen-Nachher nicht
    zwei.ansicht_waehlen("anordnung")
    assert _farbe(zwei.vorschau.nachher) == (0, 0, 255)                       # sondern gehört der Anordnung


def test_neuer_bogen_und_neues_pdf_verwerfen_das_nachher(zwei, tmp_path, qtbot):
    _vorschau(zwei, qtbot)
    zwei.bogen_setzen(1)
    zwei.ansicht_waehlen("anordnung")
    zwei.ansicht_waehlen("boegen")
    assert zwei.vorschau.nachher is None
    _vorschau(zwei, qtbot)
    _geladen(zwei, tmp_path)
    zwei.ansicht_waehlen("anordnung")
    zwei.ansicht_waehlen("boegen")
    assert zwei.vorschau.nachher is None
