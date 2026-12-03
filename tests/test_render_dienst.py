"""Render-Dienst: Vorschau (entprellt), Export, Ganzes Buch, Abbruch, Fortschritt. Nur Fake-Render, kein Blender."""
import os
import subprocess
import sys
import tempfile
import threading
import time

import pytest
from PIL import Image

from bindify.render_dienst import Auftrag, RenderDienst, schaetzung

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class FakeProc:
    def __init__(self):
        self.killed = False

    def kill(self):
        self.killed = True


class FakeBlender:
    """Ersatz für cli.render/render_buch: schläft, registriert einen Fake-Prozess in `laufend`
    (wie cli._LAUFEND), bricht ab, sobald der Prozess beendet wird, und schreibt eine Bilddatei."""

    def __init__(self, dauer=0.05):
        self.dauer = dauer
        self.laufend = {}
        self.aufrufe = []
        self.prozesse = []

    def render(self, book, idx, out_path, **opts):
        proc = FakeProc()
        self.prozesse.append(proc)
        self.laufend[proc] = os.path.dirname(out_path)
        self.aufrufe.append((idx, out_path, opts))
        try:
            ende = time.time() + self.dauer
            while time.time() < ende:
                if proc.killed:
                    raise RuntimeError("Blender-Rendering fehlgeschlagen")
                time.sleep(0.005)
            Image.new("RGBA" if opts.get("rgba") else "RGB", (8, 6), (200, 100, 50, 0) if opts.get("rgba") else (200, 100, 50)).save(out_path)
            return out_path
        finally:
            del self.laufend[proc]

    def anordnung(self, a, ziel, *, abbrechen=None, **opts):
        """Wie render_anordnung: bricht über das Abbruch-Event ab, unabhängig von `laufend`."""
        self.aufrufe.append(("anordnung", ziel, opts))
        self.anordnung_event = abbrechen
        ende = time.time() + self.dauer
        while time.time() < ende:
            if abbrechen is not None and abbrechen.is_set():
                raise RuntimeError("abgebrochen")
            time.sleep(0.005)
        Image.new("RGB", (8, 6)).save(ziel)
        return ziel

    def buch(self, book, ziel, *, als_pdf, per_bogen, on_progress, abbrechen, umschlag_seiten=True, **options):
        self.aufrufe.append(("buch", ziel, options))
        n = 4
        for k in range(1, n + 1):
            if abbrechen.is_set():
                raise RuntimeError("abgebrochen")
            on_progress(k, n)
            time.sleep(self.dauer)
        if abbrechen.is_set():
            raise RuntimeError("abgebrochen")
        with open(ziel, "wb") as f:
            f.write(b"%PDF")
        return ziel


class Sammler:
    """Zeichnet alle Ereignisse auf (aus beliebigen Threads) und wartet auf bestimmte."""

    def __init__(self):
        self.ereignisse = []
        self._sperre = threading.Lock()

    def __getattr__(self, name):
        def rueckruf(*args):
            with self._sperre:
                self.ereignisse.append((name, *args))
        return rueckruf

    def von(self, art):
        with self._sperre:
            return [e for e in self.ereignisse if e[0] == art]

    def warte(self, art, anzahl=1, timeout=5.0):
        ende = time.time() + timeout
        while time.time() < ende:
            if len(self.von(art)) >= anzahl:
                return self.von(art)
            time.sleep(0.01)
        raise AssertionError(f"kein Ereignis '{art}' (x{anzahl}); gesehen: {self.ereignisse[-5:]}")


def warte(bedingung, timeout=5.0):
    ende = time.time() + timeout
    while time.time() < ende:
        if bedingung():
            return
        time.sleep(0.005)
    raise AssertionError("Bedingung nicht erfüllt")


@pytest.fixture
def werkstatt(tmp_path, monkeypatch):
    """(fake, sammler, dienst-Fabrik); prüft am Ende: keine Temp-Reste."""
    temp = tmp_path / "temp"
    temp.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(temp))
    fake, sammler, dienste = FakeBlender(), Sammler(), []

    def neu(**kw):
        kw = {"render_fn": fake.render, "anordnung_fn": fake.anordnung, "buch_fn": fake.buch, "laufend": fake.laufend,
              "fortschritt": sammler.fortschritt, "fertig": sammler.fertig, "fehler": sammler.fehler,
              "abgebrochen": sammler.abgebrochen, "cpu_hinweis": sammler.cpu_hinweis,
              "entprellung_s": 0.05, "tick_s": 0.02, **kw}
        d = RenderDienst(**kw)
        dienste.append(d)
        return d

    yield fake, sammler, neu
    for d in dienste:
        d.schliessen()
    assert os.listdir(temp) == []
    assert fake.laufend == {}


def auftrag(idx=0, **opt):
    return Auftrag(book="buch", idx=idx, optionen={"quality": "Vorschau", "pixels": 800, "look": "repro", **opt})


# ---------------------------------------------------------------- Vorschau
def test_vorschau_liefert_bild_und_fortschritt(werkstatt):
    fake, s, neu = werkstatt
    ticket = neu().vorschau(auftrag())
    assert isinstance(ticket, int)
    (_, t, bild), = s.warte("fertig")
    assert t == ticket and bild.mode == "RGB" and bild.size == (8, 6)
    assert fake.aufrufe[0][2]["quality"] == "Vorschau"       # Optionen unverändert durchgereicht
    for _, tk, anteil, rest in s.von("fortschritt"):
        assert tk == ticket and 0.0 <= anteil <= 1.0 and (rest is None or rest >= 0)


def test_vorschau_behaelt_transparenz(werkstatt):
    """Die Oberfläche braucht die Transparenz: sie zeigt PNG/TIFF als Schachbrett, JPEG/PDF auf Weiß (``wie_export``)."""
    _, s, neu = werkstatt
    neu().vorschau(auftrag(rgba=True))
    (_, _, bild), = s.warte("fertig")
    assert bild.mode == "RGBA" and bild.getpixel((0, 0))[3] == 0


def test_vorschau_entprellt_nur_neueste(werkstatt):
    fake, s, neu = werkstatt
    d = neu(entprellung_s=0.15)
    tickets = [d.vorschau(auftrag(i)) for i in range(5)]
    assert tickets == sorted(set(tickets))                    # aufsteigend, eindeutig
    (_, t, _), = s.warte("fertig")
    time.sleep(0.2)
    assert t == tickets[-1] and len(s.von("fertig")) == 1
    assert [a[0] for a in fake.aufrufe] == [4]                # nur der letzte Auftrag wurde gerendert
    assert s.von("abgebrochen") == [] and s.von("fehler") == []


def test_neue_vorschau_beendet_laufende_und_liefert_nur_neueste(werkstatt):
    fake, s, neu = werkstatt
    d = neu()
    fake.dauer = 30
    erste = d.vorschau(auftrag(1))
    warte(lambda: len(fake.aufrufe) == 1)
    fake.dauer = 0.05
    zweite = d.vorschau(auftrag(2))
    (_, t, _), = s.warte("fertig")
    assert t == zweite and erste != zweite
    assert fake.prozesse[0].killed                            # Blender der alten Vorschau beendet
    assert s.von("fehler") == [] and s.von("abgebrochen") == []   # abgelöst: still verworfen
    assert len(s.von("fertig")) == 1


def test_abbrechen_beendet_vorschau(werkstatt):
    fake, s, neu = werkstatt
    d = neu()
    fake.dauer = 30
    ticket = d.vorschau(auftrag())
    warte(lambda: len(fake.aufrufe) == 1)
    d.abbrechen()
    assert s.warte("abgebrochen")[0][1] == ticket
    assert fake.prozesse[0].killed and s.von("fertig") == [] and s.von("fehler") == []
    fake.dauer = 0.05
    assert d.vorschau(auftrag()) is not None                  # Dienst ist wieder frei
    s.warte("fertig")


def test_abbrechen_waehrend_entprellung(werkstatt):
    fake, s, neu = werkstatt
    d = neu(entprellung_s=0.3)
    ticket = d.vorschau(auftrag())
    d.abbrechen()
    assert s.warte("abgebrochen")[0][1] == ticket
    assert fake.aufrufe == []


def test_fehler_beim_rendern(werkstatt):
    fake, s, neu = werkstatt

    def kaputt(*a, **k):
        raise RuntimeError("Blender nicht gefunden")
    d = neu(render_fn=kaputt)
    ticket = d.vorschau(auftrag())
    assert s.warte("fehler")[0][1:] == (ticket, "Blender nicht gefunden")
    assert s.von("fertig") == []


def test_vorschau_anordnung(werkstatt):
    fake, s, neu = werkstatt
    neu().vorschau(Auftrag(anordnung={"buecher": []}, optionen={"qualitaet": "Vorschau", "pixel": 800}))
    s.warte("fertig")
    assert fake.aufrufe[0][0] == "anordnung" and fake.aufrufe[0][2]["qualitaet"] == "Vorschau"


def test_abbrechen_anordnung_ueber_event(werkstatt):
    fake, s, neu = werkstatt
    d = neu()
    fake.dauer = 30
    ticket = d.vorschau(Auftrag(anordnung={"buecher": []}, optionen={"qualitaet": "Vorschau"}))
    warte(lambda: len(fake.aufrufe) == 1)
    d.abbrechen()
    assert s.warte("abgebrochen")[0][1] == ticket
    assert fake.anordnung_event.is_set() and s.von("fertig") == [] and s.von("fehler") == []


def test_abbrechen_und_sofort_neue_vorschau(werkstatt):
    fake, s, neu = werkstatt
    d = neu()
    fake.dauer = 30
    alt = d.vorschau(auftrag(1))
    warte(lambda: len(fake.aufrufe) == 1)
    fake.dauer = 0.05
    d.abbrechen()
    neu_t = d.vorschau(auftrag(2))                            # ohne Pause: Review-Focus-Szenario
    (_, t, _), = s.warte("fertig")
    assert t == neu_t and fake.prozesse[0].killed
    assert [e[:2] for e in s.von("abgebrochen")] == [("abgebrochen", alt)]
    assert len(s.von("fertig")) == 1 and s.von("fehler") == []
    assert len(fake.prozesse) == 2 and not fake.prozesse[1].killed   # der neue Blender blieb unberührt


def test_leerlauf_beendet_fremden_blender_nicht(werkstatt):
    """`_LAUFEND` ist global: ein Dienst ohne eigenen Auftrag darf keinen fremden Prozess töten."""
    fake, s, neu = werkstatt
    fremd = FakeProc()
    fake.laufend[fremd] = "x"
    try:
        d = neu()
        d.abbrechen()
        d.vorschau(auftrag())
        s.warte("fertig")
        assert not fremd.killed
    finally:
        del fake.laufend[fremd]


def test_laufend_nur_unter_renderer_sperre_gelesen(werkstatt):
    """Render-Threads tragen in `laufend` ein und aus: der Dienst liest es nur unter `renderer._LAUFEND_LOCK`."""
    from bindify import renderer
    fake, s, neu = werkstatt
    ohne_sperre = []

    class PruefDict(dict):
        def __iter__(self):
            if not renderer._LAUFEND_LOCK.locked():
                ohne_sperre.append(1)
            return super().__iter__()
    fake.laufend = PruefDict()
    d = neu(laufend=fake.laufend)
    d.vorschau(auftrag())
    s.warte("fertig")
    d.tempo_anwenden()
    d.vorschau(auftrag(1))
    d.abbrechen()
    assert not ohne_sperre


def test_rueckruf_fehler_stoert_dienst_nicht(werkstatt):
    fake, s, neu = werkstatt

    def boese(*a):
        raise ValueError("Oberfläche kaputt")
    d = neu(fertig=boese)
    d.vorschau(auftrag())
    warte(lambda: not d.beschaeftigt)
    assert d.vorschau(auftrag()) is not None


# ---------------------------------------------------------------- Export
def test_export_einzeldatei(werkstatt, tmp_path):
    fake, s, neu = werkstatt
    ziel = str(tmp_path / "aus" / "bogen.png")
    os.makedirs(os.path.dirname(ziel))
    ticket = neu().export([auftrag(3, quality="Hoch")], ziel)
    (_, t, ergebnis), = s.warte("fertig")
    assert (t, ergebnis) == (ticket, ziel) and os.path.exists(ziel)
    assert fake.aufrufe[0][:2] == (3, ziel) and fake.aufrufe[0][2]["quality"] == "Hoch"


def test_export_mehrere_in_reihenfolge_mit_fortschritt(werkstatt, tmp_path):
    fake, s, neu = werkstatt
    jobs = [Auftrag(book="b", idx=i, optionen={"quality": "Hoch", "pixels": 100, "look": "repro"},
                    dateiname=f"Buch_Bogen_{i + 1:03d}.png") for i in (4, 2, 7)]
    ticket = neu().export(jobs, str(tmp_path / "ordner"))
    (_, t, ergebnis), = s.warte("fertig")
    assert (t, ergebnis) == (ticket, str(tmp_path / "ordner"))
    assert [a[0] for a in fake.aufrufe] == [4, 2, 7]
    assert sorted(os.listdir(ergebnis)) == ["Buch_Bogen_003.png", "Buch_Bogen_005.png", "Buch_Bogen_008.png"]
    anteile = [e[2] for e in s.von("fortschritt")]
    assert anteile == sorted(anteile) and anteile[-1] <= 1.0
    assert max(anteile) > 1 / 3                               # mindestens der zweite Bogen wurde erreicht


def test_export_mehrere_ueberschreibt_nichts(werkstatt, tmp_path):
    fake, s, neu = werkstatt
    ordner = tmp_path / "ordner"
    ordner.mkdir()
    (ordner / "b_bogen003.png").write_bytes(b"alt")
    jobs = [Auftrag(book="b", idx=i, optionen={"quality": "Hoch", "pixels": 100, "look": "repro"},
                    dateiname=f"b_bogen{i + 1:03d}.png") for i in (2, 4)]
    neu().export(jobs, str(ordner))
    s.warte("fertig")
    assert sorted(os.listdir(ordner)) == ["b_bogen003.png", "b_bogen003_2.png", "b_bogen005.png"]
    assert (ordner / "b_bogen003.png").read_bytes() == b"alt"


def test_export_mehrere_ohne_dateinamen_abgelehnt(werkstatt, tmp_path):
    _, _, neu = werkstatt
    with pytest.raises(ValueError):
        neu().export([auftrag(0), auftrag(1)], str(tmp_path))


def test_export_bricht_laufende_vorschau_ab(werkstatt, tmp_path):
    fake, s, neu = werkstatt
    d = neu()
    fake.dauer = 30
    d.vorschau(auftrag())
    warte(lambda: len(fake.aufrufe) == 1)
    fake.dauer = 0.05
    ticket = d.export([auftrag()], str(tmp_path / "x.png"))
    (_, t, _), = s.warte("fertig")
    assert t == ticket and fake.prozesse[0].killed
    assert s.von("abgebrochen") == []


def test_export_sperrt_vorschau_und_zweiten_export(werkstatt, tmp_path):
    fake, s, neu = werkstatt
    d = neu()
    fake.dauer = 0.3
    d.export([auftrag()], str(tmp_path / "a.png"))
    assert d.beschaeftigt
    assert d.vorschau(auftrag()) is None                      # gehört dem Export: keine Vorschau
    assert d.export([auftrag()], str(tmp_path / "b.png")) is None
    s.warte("fertig")
    assert len(s.von("fertig")) == 1 and not os.path.exists(tmp_path / "b.png")
    warte(lambda: not d.beschaeftigt)
    assert d.vorschau(auftrag()) is not None


def test_export_abbrechen_stoppt_weitere_bogen(werkstatt, tmp_path):
    fake, s, neu = werkstatt
    d = neu()
    fake.dauer = 30
    jobs = [Auftrag(book="b", idx=i, optionen={}, dateiname=f"{i}.png") for i in range(3)]
    ticket = d.export(jobs, str(tmp_path))
    warte(lambda: len(fake.aufrufe) == 1)
    d.abbrechen()
    assert s.warte("abgebrochen")[0][1] == ticket
    assert len(fake.aufrufe) == 1 and s.von("fertig") == []
    assert fake.prozesse[0].killed


# ---------------------------------------------------------------- Ganzes Buch
def test_ganzes_buch_fortschritt_restzeit_fertig(werkstatt, tmp_path):
    fake, s, neu = werkstatt
    ziel = str(tmp_path / "buch.pdf")
    ticket = neu().ganzes_buch("buch", ziel, als_pdf=True, per_bogen={}, optionen={"quality": "Hoch"})
    (_, t, ergebnis), = s.warte("fertig")
    assert (t, ergebnis) == (ticket, ziel) and os.path.exists(ziel)
    assert fake.aufrufe[0][2]["quality"] == "Hoch"
    fort = s.von("fortschritt")
    assert [e[2] for e in fort] == [0.0, 0.25, 0.5, 0.75]
    assert fort[0][3] == pytest.approx(4 * 30.0)                         # vor Frame 1: Schätzung (ungemessen 30 s je Frame)
    assert all(e[3] > 0 for e in fort[1:])                               # danach: bisheriger Schnitt je Frame
    assert fort[1][3] > fort[3][3]                                       # und er sinkt


def test_ganzes_buch_abbrechen(werkstatt, tmp_path):
    fake, s, neu = werkstatt
    fake.dauer = 0.3
    d = neu()
    ticket = d.ganzes_buch("buch", str(tmp_path / "buch.pdf"), als_pdf=True, per_bogen={}, optionen={})
    s.warte("fortschritt", 2)
    d.abbrechen()
    assert s.warte("abgebrochen")[0][1] == ticket
    assert s.von("fertig") == [] and s.von("fehler") == [] and not os.path.exists(tmp_path / "buch.pdf")


# ---------------------------------------------------------------- Restzeit, CPU, Import
def test_schaetzung_wie_tkinter_balken():
    assert schaetzung(0, 30) == (0.0, 30.0)
    assert schaetzung(15, 30) == (0.5, 15.0)
    anteil, rest = schaetzung(100, 30)          # Überschreitung: Balken bleibt bei 97 %, Rest 0
    assert anteil == 0.97 and rest == 0.0


def test_vorschau_lernt_dauer_je_guete_pixel_look(werkstatt):
    fake, s, neu = werkstatt
    d = neu()
    fake.dauer = 0.2
    d.vorschau(auftrag(look="haptisch"))
    s.warte("fertig")
    assert 0.15 < d.eta[("Vorschau", 800, "haptisch", "normal")] < 1.0
    assert ("Vorschau", 800, "repro", "normal") not in d.eta


def test_standard_schaetzung_30_s_ohne_messung(werkstatt):
    fake, s, neu = werkstatt
    fake.dauer = 0.3
    neu().vorschau(auftrag(look="haptisch"))
    s.warte("fertig")
    fort = s.von("fortschritt")
    assert fort and fort[0][3] > 20                           # ungemessen: 30 s angesetzt


def test_cpu_hinweis_einmalig(werkstatt):
    _, s, neu = werkstatt
    d = neu()
    d.cpu_hinweis_melden()
    d.cpu_hinweis_melden()
    assert len(s.von("cpu_hinweis")) == 1


def test_standardfunktionen_und_cpu_hook_des_renderers(monkeypatch):
    import anordnung
    from bindify import renderer
    monkeypatch.setattr(renderer, "CPU_HINWEIS", None)
    gemeldet = []
    d = RenderDienst(cpu_hinweis=lambda: gemeldet.append(1))
    assert d._render is renderer.render and d._anordnung is anordnung.render_anordnung
    assert d._buch is renderer.render_buch and d._laufend is renderer._LAUFEND
    renderer.CPU_HINWEIS()                                    # so ruft render() es aus dem Blender-Log auf
    renderer.CPU_HINWEIS()
    assert gemeldet == [1]


def test_kein_gui_import():
    code = "import sys, bindify.render_dienst as r; r.RenderDienst(); bad=[m for m in sys.modules if m.split('.')[0] in ('tkinter','PySide6','PyQt6')]; print(bad)"
    out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True,
                         env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
    assert out.returncode == 0, out.stderr
    assert out.stdout.strip() == "[]"
