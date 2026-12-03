"""Bögen der Qt-Oberfläche = Frames des „Ganzen Buchs“: Vorderseite, Innenbögen, Rückseite; Migration alter Indizes;
Cover-Schwarz (Host ändert das Cover-PNG nicht, Szenen-Aufhellung klein)."""
import json
import threading

import pymupdf
import pytest
from PIL import Image

from bindify import cli
from bindify import boegen, projekt, renderer
from bindify.einstellungen import Einstellungen
from buchgeometrie import COVER_DRUCK_SCHWARZ_LIFT, linear_zu_srgb
from tests.test_ganzes_buch import FakeRender, _pdf_mit_seiten


def test_liste_folgt_buch_frames(tmp_path):
    for n in (4, 5, 8):
        b = _pdf_mit_seiten(tmp_path, n, f"b{n}.pdf")
        assert [f["art"] for f in boegen.liste(b)] == [f["art"] for f in cli.buch_frames(b, True)]
        assert boegen.anzahl(b) == len(cli.buch_frames(b, True))
        assert boegen.label(b, 0) == "Vorderseite" and boegen.label(b, boegen.anzahl(b) - 1) == "Rückseite"


def test_ersatzbuch_behaelt_alte_zaehlung():
    class Fake:
        spreads = [(None, 1), (2, 3)]
    assert boegen.anzahl(Fake) == 2 and boegen.auftrag(Fake, 1, {"a": 1}) == (1, {"a": 1})


def test_vorderseite_cover_rechts_rueckseite_links(tmp_path):
    b = _pdf_mit_seiten(tmp_path, 6)
    l, r = boegen.bilder(b, 0, 30)
    assert l.getpixel((2, 2)) == (255, 255, 255) and l.size == r.size           # links leer, rechts das Cover
    assert r.tobytes() == b.page_image(b.pages[0], 30).tobytes()
    l, r = boegen.bilder(b, boegen.anzahl(b) - 1, 30)
    assert l.tobytes() == b.page_image(b.pages[-1], 30).tobytes()
    assert r.tobytes() == b.page_image(None, 30).tobytes()
    assert [x.tobytes() for x in boegen.bilder(b, 1, 30)] == [x.tobytes() for x in b.spread_images(1, 30)]   # Innenbogen wie bisher


def test_auftrag_cover_rueckseite_und_innen_unveraendert(tmp_path):
    b = _pdf_mit_seiten(tmp_path, 6)
    opt = Einstellungen().als_render_optionen(0, "Vorschau", 6)
    idx, o = boegen.auftrag(b, 0, opt)
    assert idx == 0 and (o["cover"], o["closed_side"], o["frame_fix"]) == ("closed", "right", True)
    idx, o = boegen.auftrag(b, boegen.anzahl(b) - 1, opt)
    assert idx == 0 and (o["cover"], o["closed_side"], o["frame_fix"]) == ("closed", "left", True)
    assert boegen.auftrag(b, 1, opt) == (1, {**opt, "cover": "none", "umschlag_leer": True})   # Innenbogen: gleicher Index
    for ansicht in ("flip", "hardcover"):                              # diese Einbandansichten bleiben bei Bogen 1
        assert boegen.auftrag(b, 0, {**opt, "cover": ansicht}) == (0, {**opt, "cover": ansicht})


def _druckbogen_vorn(tmp_path):
    """PDF, das mit einem Druckbogen (Querformat) beginnt, dann drei Einzelseiten: Buchseiten 1a 1b 2 3 4."""
    pdf = tmp_path / "dv.pdf"
    doc = pymupdf.open()
    doc.new_page(width=840, height=595).insert_text((40, 300), "Bogen", fontsize=30)
    for k in range(3):
        doc.new_page(width=420, height=595).insert_text((40, 300), f"Seite{k + 2}", fontsize=30)
    doc.save(str(pdf))
    return cli.Book(str(pdf))


@pytest.mark.parametrize("art", ["ungerade", "druckbogen_vorn"])
def test_innenboegen_ohne_umschlagseiten_wie_ganzes_buch(tmp_path, monkeypatch, art):
    """Ungerade Seitenzahl / Druckbogen vorn: Innenbögen zeigen (Bild, Label, Render) dieselben Seiten wie die Frames
    des „Ganzen Buchs“ – Vorder- und Rückseite tauchen nicht in einem Innenbogen auf."""
    b = _pdf_mit_seiten(tmp_path, 5) if art == "ungerade" else _druckbogen_vorn(tmp_path)
    frames = cli.buch_frames(b, True)
    innen = renderer._innenbuch(b, True)
    gesehen = []

    def fake(blender, job_path, tmp, abbrechen=None, on_progress=None):
        j = json.load(open(job_path))
        gesehen.append(tuple(Image.open(j[k]).convert("RGB").tobytes() for k in ("left_png", "right_png")))
        return 1, []
    monkeypatch.setattr(renderer, "run_blender", fake)
    monkeypatch.setattr(renderer, "_druck_ausgleichen", lambda img, *a, **k: img)
    opt = {**Einstellungen().als_render_optionen(0, "Vorschau", len(b.pages)), "cover": "flip"}
    for i, fr in enumerate(frames):
        if fr["art"] != "innen":
            continue
        erwartet = tuple(b.page_image(s, 30).tobytes() for s in fr["spread"])
        assert tuple(x.tobytes() for x in boegen.bilder(b, i, 30)) == erwartet
        assert boegen.label(b, i) == innen.label(fr["idx"])
        idx, o = boegen.auftrag(b, i, opt)
        with pytest.raises(RuntimeError):
            renderer.render(b, idx, str(tmp_path / "o.png"), blender="/x", **o)
        dpi = renderer.QUALITY["Vorschau"][2]
        assert gesehen[-1] == tuple(b.page_image(s, dpi).tobytes() for s in fr["spread"])
    assert boegen.label(b, len(frames) - 2).endswith("| –") or art != "ungerade"     # (4, –) statt (4, 5)


def test_ganzes_buch_per_frame_optionen_je_position(tmp_path, monkeypatch):
    b = _pdf_mit_seiten(tmp_path, 5)                                    # 4 Bögen, aber nur 3 Einträge in book.spreads
    fake = FakeRender()
    monkeypatch.setattr(renderer, "render", fake)
    per = boegen.per_bogen(b, lambda i: {"cam_tilt": 10.0 + i})
    cli.render_buch(b, str(tmp_path / "o"), als_pdf=False, per_bogen=per, per_frame=True, on_progress=None,
                             abbrechen=threading.Event())
    assert [c[1].get("closed_side") for c in fake.calls] == ["right", None, None, "left"]
    assert [c[1]["cam_tilt"] for c in fake.calls] == [10.0, 11.0, 12.0, 13.0]      # Position k, nicht orig


def test_neuer_index_normalfall_identisch_unrunde_seitenzahl_verschiebt(tmp_path):
    gerade = _pdf_mit_seiten(tmp_path, 8, "g.pdf")
    assert [boegen.neuer_index(gerade, i) for i in range(len(gerade.spreads))] == list(range(len(gerade.spreads)))
    ungerade = _pdf_mit_seiten(tmp_path, 5, "u.pdf")                   # spreads: (None,1) (2,3) (4,5); Bögen: V, (2,3), (4,–), H
    assert [boegen.neuer_index(ungerade, i) for i in range(3)] == [0, 1, 2]
    assert boegen.neuer_index(ungerade, 7) is None


def test_projekt_alte_datei_wird_umgestellt_neue_nicht(tmp_path):
    b = _pdf_mit_seiten(tmp_path, 5)
    e = Einstellungen()
    e.abweichung_setzen(2, "kamera.neigung", 30.0)                      # alt: dritter Eintrag in spreads = (4, 5)
    p = projekt.Projekt(pdf="x.pdf", einstellungen=e, markierungen=[1, 2, 9])
    datei = tmp_path / "p.bindify"
    projekt.speichern(p, str(datei))
    roh = json.loads(datei.read_text())
    assert roh["bogenzaehlung"] == projekt.BOGENZAEHLUNG
    neu = projekt.laden(str(datei))
    assert not neu.boegen_alt
    neu.boegen_umstellen(b)
    assert neu.einstellungen.abweichungen == {2: {"kamera.neigung": 30.0}} and neu.markierungen == [1, 2, 9]   # keine Umrechnung
    del roh["bogenzaehlung"]                                            # Datei aus der Zeit vor der Umstellung
    datei.write_text(json.dumps(roh))
    alt = projekt.laden(str(datei))
    assert alt.boegen_alt
    alt.boegen_umstellen(b)
    assert not alt.boegen_alt
    assert alt.einstellungen.abweichungen == {2: {"kamera.neigung": 30.0}}
    assert alt.markierungen == [1, 2]                                   # Bogen 9 gibt es nicht mehr
    assert boegen.anzahl(b) == 4


def test_projekt_alt_umstellung_ohne_buch_aendert_nichts(tmp_path):
    p = projekt.Projekt(boegen_alt=True, markierungen=[3])
    p.boegen_umstellen(None)
    assert p.boegen_alt and p.markierungen == [3]


# ------------------------------------------------------------------ Finding 5: gedrucktes Schwarz auf dem Cover
def test_druckschwarz_aufhellung_klein():
    """Schwarz der Druckfarbe = Papierfarbe (~0,8 linear) * Aufhellung, vor der Film-Kurve (Gain 1,9): bleibt sehr dunkel."""
    assert COVER_DRUCK_SCHWARZ_LIFT <= 0.01
    assert float(linear_zu_srgb(COVER_DRUCK_SCHWARZ_LIFT * 0.85)) * 255 <= 45


def test_cover_png_aus_dem_host_bleibt_schwarz(tmp_path, monkeypatch):
    """Cover-Seitenbild geht ohne Druckausgleich/Papierton an Blender: Schwarz im PDF bleibt 0 im Job-PNG."""
    pdf = tmp_path / "c.pdf"
    doc = pymupdf.open()
    for k in range(4):
        p = doc.new_page(width=420, height=595)
        if k == 0:
            p.draw_rect(pymupdf.Rect(60, 250, 360, 330), color=None, fill=(0, 0, 0))
    doc.save(str(pdf))
    gesehen = {}

    def fake(blender, job_path, tmp, abbrechen=None, on_progress=None):
        j = json.load(open(job_path))
        with Image.open(j["right_png"]) as img:
            gesehen["schwarz"] = img.convert("RGB").getpixel((img.width // 2, int(img.height * 290 / 595)))
        return 1, []
    monkeypatch.setattr(renderer, "run_blender", fake)
    b = cli.Book(str(pdf))
    with pytest.raises(RuntimeError):
        renderer.render(b, 0, str(tmp_path / "o.png"), blender="/x", cover="closed", cover_material="dickes Papier",
                        cover_motiv="gedruckt", frame_fix=True, closed_side="right")
    assert gesehen["schwarz"] == (0, 0, 0)
