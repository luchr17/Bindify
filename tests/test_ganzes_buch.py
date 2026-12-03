import glob
import os
import tempfile
import threading

import pymupdf
import pytest
from PIL import Image

from bindify import cli
from bindify import renderer as renderer_modul
from tests.conftest import buch
from tests.test_textebene import _pdf


def _pdf_mit_seiten(tmp_path, n, name="b.pdf"):
    pdf = tmp_path / name
    _pdf(pdf, [(420, 595, [((40, 300), f"Seite{k + 1}", 30)]) for k in range(n)])
    return cli.Book(str(pdf))


def _temp():
    return set(glob.glob(os.path.join(tempfile.gettempdir(), "bindify_render*")))


def test_frames_testbuch_pdf(testbuch_pdf):
    b = buch()
    frames = cli.buch_frames(b, True)
    assert len(frames) == len(b.spreads)                              # Vorderseite + Innenbögen + Rückseite
    assert frames[0]["art"] == "vorn" and frames[-1]["art"] == "hinten"
    innen = [f for f in frames if f["art"] == "innen"]
    assert all(f["spread"] != (None, None) for f in innen)
    assert innen[0]["spread"] == (b.pages[1], b.pages[2])               # Seite 2 liegt links im ersten Innenbogen
    assert b.pages[0] not in [e for f in innen for e in f["spread"]]    # Umschlagseiten sind nicht mehr im Innenteil
    assert b.pages[-1] not in [e for f in innen for e in f["spread"]]


def test_klappe_offen_nur_am_ersten_und_letzten_innenbogen(tmp_path):
    """Ganzes Buch mit Klappe vorne: früher lag sie auf jedem Aufschlag mit Anteil <= 0,12 (bei kurzen Büchern die ersten
    3). Jetzt nur auf dem ersten bzw. letzten Innenbogen, im Ganzen Buch (Innenbuch) wie in der Bögen-Ansicht
    (umschlag_leer, Bogenindizes wie im PDF)."""
    b = _pdf_mit_seiten(tmp_path, 40)
    innen = renderer_modul._innenbuch(b, True)
    offen = [renderer_modul.klappen_offen(innen, k) for k in range(len(innen.spreads))]
    assert [k for k, o in enumerate(offen) if o["klappe_vorne_offen"]] == [0]
    assert [k for k, o in enumerate(offen) if o["klappe_hinten_offen"]] == [len(innen.spreads) - 1]
    leer = renderer_modul.umschlag_leer(b)
    orig = [f["orig"] for f in cli.buch_frames(b, True) if f["art"] == "innen"]
    assert [i for i in range(len(b.spreads)) if renderer_modul.klappen_offen(leer, i)["klappe_vorne_offen"]] == [orig[0]]
    assert [i for i in range(len(b.spreads)) if renderer_modul.klappen_offen(leer, i)["klappe_hinten_offen"]] == [orig[-1]]


@pytest.mark.parametrize("n,erwartet", [(5, [(1, 2), (3, None)]), (4, [(1, 2)]), (8, [(1, 2), (3, 4), (5, 6)])])
def test_frames_seitenzahlen(tmp_path, n, erwartet):
    b = _pdf_mit_seiten(tmp_path, n)
    frames = cli.buch_frames(b, True)
    assert [f["art"] for f in frames] == ["vorn"] + ["innen"] * len(erwartet) + ["hinten"]
    pg = lambda k: None if k is None else b.pages[k]
    assert [f["spread"] for f in frames[1:-1]] == [(pg(l), pg(r)) for l, r in erwartet]
    assert all(f["spread"] != (None, None) for f in frames[1:-1])


def test_frames_ohne_umschlagseiten(tmp_path):
    b = _pdf_mit_seiten(tmp_path, 8)
    frames = cli.buch_frames(b, False)
    assert len(frames) == len(b.spreads) and {f["art"] for f in frames} == {"innen"}


class FakeRender:
    def __init__(self, abbrechen=None, nach=None):
        self.calls, self.abbrechen, self.nach = [], abbrechen, nach

    def __call__(self, book, idx, out, **o):
        self.calls.append((idx, dict(o), out))
        if out.endswith(".pdf"):
            doc = pymupdf.open()
            doc.new_page(width=200, height=100).insert_text((20, 50), f"Frame{len(self.calls)}")
            doc.save(out)
        else:
            Image.new("RGB", (40, 30), (len(self.calls), 0, 0)).save(out)
        if self.abbrechen and len(self.calls) == self.nach:
            self.abbrechen.set()
        return out


def test_render_buch_pdf_reihenfolge_und_gleicher_ausschnitt(tmp_path, monkeypatch):
    b = _pdf_mit_seiten(tmp_path, 8)
    fake = FakeRender()
    monkeypatch.setattr(renderer_modul, "render", fake)
    ziel = tmp_path / "buch.pdf"
    vor = _temp()
    cli.render_buch(b, str(ziel), als_pdf=True, per_bogen={}, on_progress=None, abbrechen=threading.Event(),
                             cam_tilt=40.0, format="4:5", look="haptisch", background="white", quality="Vorschau")
    assert len(pymupdf.open(str(ziel))) == 5                          # vorn + 3 Innenbögen + hinten
    assert [c[1].get("cover") for c in fake.calls] == ["closed", "none", "none", "none", "closed"]
    assert [c[1].get("closed_side") for c in fake.calls][::4] == ["right", "left"]
    assert all(c[1]["frame_fix"] and c[1]["cam_tilt"] == 40.0 and c[1]["format"] == "4:5" for c in fake.calls)
    assert [c[1]["seed"] for c in fake.calls] == sorted({c[1]["seed"] for c in fake.calls})   # Seed läuft weiter
    assert _temp() == vor


def test_render_buch_bildfolge(tmp_path, monkeypatch):
    b = _pdf_mit_seiten(tmp_path, 8)
    monkeypatch.setattr(renderer_modul, "render", FakeRender())
    ziel = tmp_path / "bilder"
    cli.render_buch(b, str(ziel), als_pdf=False, per_bogen={}, on_progress=None, abbrechen=threading.Event())
    assert sorted(os.listdir(ziel)) == [f"Buch_{k:03d}.png" for k in range(1, 6)]


@pytest.mark.parametrize("endung", [".jpg", ".tif"])
def test_render_buch_bildfolge_im_gewaehlten_format(tmp_path, monkeypatch, endung):
    """Im Speichern-Dialog gewählter Dateityp: jeder Frame wird gleich in diesem Format gerendert."""
    b = _pdf_mit_seiten(tmp_path, 8)
    fake = FakeRender()
    monkeypatch.setattr(renderer_modul, "render", fake)
    ziel = tmp_path / "bilder"
    cli.render_buch(b, str(ziel), als_pdf=False, per_bogen={}, on_progress=None, abbrechen=threading.Event(),
                             prefix="Mappe_Bogen", endung=endung)
    assert sorted(os.listdir(ziel)) == [f"Mappe_Bogen_{k:03d}{endung}" for k in range(1, 6)]
    assert all(c[2].endswith(endung) and "endung" not in c[1] for c in fake.calls)


def test_render_buch_abbruch_hinterlaesst_nichts(tmp_path, monkeypatch):
    b = _pdf_mit_seiten(tmp_path, 8)
    stop = threading.Event()
    monkeypatch.setattr(renderer_modul, "render", FakeRender(stop, 2))
    ziel = tmp_path / "buch.pdf"
    vor = _temp()
    with pytest.raises(cli.RenderAbbruch):
        cli.render_buch(b, str(ziel), als_pdf=True, per_bogen={}, on_progress=None, abbrechen=stop)
    assert not ziel.exists() and _temp() == vor
    ordner = tmp_path / "bilder"
    stop2 = threading.Event()
    monkeypatch.setattr(renderer_modul, "render", FakeRender(stop2, 2))
    with pytest.raises(cli.RenderAbbruch):
        cli.render_buch(b, str(ordner), als_pdf=False, per_bogen={}, on_progress=None, abbrechen=stop2)
    assert not ordner.exists() and _temp() == vor


def test_render_buch_fortschritt(tmp_path, monkeypatch):
    b = _pdf_mit_seiten(tmp_path, 8)
    monkeypatch.setattr(renderer_modul, "render", FakeRender())
    meldungen = []
    cli.render_buch(b, str(tmp_path / "p.pdf"), als_pdf=True, per_bogen={},
                             on_progress=lambda k, n: meldungen.append((k, n)), abbrechen=threading.Event())
    assert meldungen == [(1, 5), (2, 5), (3, 5), (4, 5), (5, 5)]


def test_render_buch_bildfolge_mit_prefix_und_ohne_ueberschreiben(tmp_path, monkeypatch):
    b = _pdf_mit_seiten(tmp_path, 8)
    monkeypatch.setattr(renderer_modul, "render", FakeRender())
    ziel = tmp_path / "bilder"
    for _ in range(2):                                                 # zweiter Lauf in denselben Ordner
        cli.render_buch(b, str(ziel), als_pdf=False, per_bogen={}, on_progress=None,
                                 abbrechen=threading.Event(), prefix="Mein Buch_Bogen")
    erwartet = [f"Mein Buch_Bogen_{k:03d}{s}.png" for s in ("", "_2") for k in range(1, 6)]
    assert sorted(os.listdir(ziel)) == sorted(erwartet)


@pytest.mark.parametrize("format_, als_pdf", [("Auto", False), ("4:5", False), ("Auto", True)])
def test_ganzes_buch_alle_frames_gleich_viele_pixel(tmp_path, format_, als_pdf):
    """Echter Render-Pfad (Fake-Blender schreibt ein Bild in Jobgröße): Vorder-, Innen- und Rückseite gleich groß."""
    from tests.conftest import fake_blender
    fake = fake_blender(tmp_path, "fake_groesse",
                        "import json, sys\nfrom PIL import Image\nj = json.load(open(sys.argv[-1], encoding='utf-8'))\n"
                        "Image.new('RGB', (j['res_x'], j['res_y']), 'gray').save(j['out_png'])\n")
    b = _pdf_mit_seiten(tmp_path, 8)
    ziel = tmp_path / ("buch.pdf" if als_pdf else "bilder")
    cli.render_buch(b, str(ziel), als_pdf=als_pdf, per_bogen={}, on_progress=None, abbrechen=threading.Event(),
                             blender=fake, quality="Vorschau", pixels=600, format=format_, look="repro")
    if als_pdf:
        with pymupdf.open(str(ziel)) as d:
            masse = {tuple(p.rect) for p in d}
            assert len(d) == 5
    else:
        dateien = sorted(ziel.iterdir())
        masse = {Image.open(p).size for p in dateien}
        assert len(dateien) == 5
    assert len(masse) == 1, masse
