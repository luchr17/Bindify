"""Druckflächen im haptischen Look: Schwarz nicht milchig, Graubalance neutral, Kontrast wie im PDF."""
import json

import numpy as np
import pymupdf
import pytest
from PIL import Image

from bindify import cli
from textebene import abbilden



pytestmark = pytest.mark.blender          # braucht echtes Blender

def _render_seite(tmp_path, zeichne, look="haptisch", background="black", cam_tilt=90.0, **kw):
    """Testbuch mit 4 Seiten; Seite 3 (rechts im Aufschlag 2) trägt die Zeichnung. Liefert (Bild, Seitenzuordnung)."""
    pdf = tmp_path / "t.pdf"
    doc = pymupdf.open()
    for k in range(4):
        p = doc.new_page(width=420, height=595)
        if k == 2:
            zeichne(p)
    doc.save(str(pdf))
    pm = tmp_path / "pm.json"
    ziel = tmp_path / "o.png"
    cli.render(cli.Book(str(pdf)), 1, str(ziel), quality="Vorschau", pixels=1200, look=look,
                        background=background, cam_tilt=cam_tilt, cam_turn=0.0, format="4:5", page_map_out=str(pm), **kw)
    return np.asarray(Image.open(ziel).convert("RGB"), dtype=float), json.loads(pm.read_text())["pages"]["right"]


def _patch(bild, gitter, x, y, r=6):
    px, py, _ = abbilden(gitter, x / 420, y / 595)
    return bild[int(py) - r:int(py) + r + 1, int(px) - r:int(px) + r + 1].reshape(-1, 3).mean(0)


def test_schwarze_druckflaeche_ist_nicht_milchig_und_grau_ist_neutral(tmp_path):
    def zeichne(p):
        for j, v in enumerate((0.0, 0.5, 1.0)):
            p.draw_rect(pymupdf.Rect(60, 80 + j * 150, 360, 200 + j * 150), color=None, fill=(v, v, v))
    bild, g = _render_seite(tmp_path, zeichne)
    schwarz, grau, weiss = _patch(bild, g, 210, 140), _patch(bild, g, 210, 290), _patch(bild, g, 210, 440)
    assert schwarz.max() <= 32, schwarz                                   # echter Druck: kein Grauschleier
    assert grau.max() - grau.min() <= 4, grau                             # Graubalance neutral
    assert weiss.mean() > 4 * schwarz.mean() and weiss.mean() > 150        # Papierweiß bleibt Papierweiß


def _foto(n=160):
    """Synthetisches Foto mit Schatten, Mitteltönen und Lichtern (deterministisch)."""
    rng = np.random.default_rng(5)
    klein = rng.random((10, 8, 3))
    gross = np.asarray(Image.fromarray((klein * 255).astype(np.uint8)).resize((n, int(n * 1.3)), Image.Resampling.BICUBIC), float) / 255
    gross = (gross - gross.min()) / (gross.max() - gross.min())
    return np.clip(gross ** 1.4 * 1.1, 0, 1)                            # dunkel betont, volle Spreizung


def _luma(rgb):
    return rgb @ np.array([0.299, 0.587, 0.114])


def test_foto_kontrast_bleibt_wie_im_pdf(tmp_path):
    foto = _foto()
    h, w = foto.shape[:2]
    png = tmp_path / "foto.png"
    Image.fromarray((foto * 255).astype(np.uint8)).save(png)
    rect = pymupdf.Rect(60, 100, 360, 100 + 300 * h / w)

    def zeichne(p):
        p.insert_image(rect, filename=str(png))
        p.draw_rect(pymupdf.Rect(60, 520, 360, 560), color=None, fill=(1, 1, 1))     # Papierweiß-Referenz im Bild
    bild, g = _render_seite(tmp_path, zeichne)
    quelle, render = [], []
    for v in np.linspace(0.04, 0.96, 24):
        for u in np.linspace(0.04, 0.96, 18):
            x, y = rect.x0 + u * rect.width, rect.y0 + v * rect.height
            px, py, sicht = abbilden(g, x / 420, y / 595)
            assert sicht
            render.append(bild[int(py), int(px)])
            quelle.append(foto[int(v * (h - 1)), int(u * (w - 1))] * 255)
    quelle, render = _luma(np.array(quelle)), _luma(np.array(render))
    papier = _luma(_patch(bild, g, 210, 540))
    dunkel = lambda a: np.sort(a)[: max(1, len(a) // 20)].mean()
    assert dunkel(render) <= dunkel(quelle) + 22                           # dunkelste 5 %: nicht milchig angehoben
    assert render.std() / papier >= 0.85 * quelle.std() / 255             # Kontrast relativ zum Papierweiß


@pytest.mark.parametrize("look", ["haptisch", "repro"])
def test_papierweiss_schwarz_und_foto_kontrast_je_look(tmp_path, look):
    """Papierweiß 225–238 ohne Ausfressen, Druckschwarz ≤ 32, Foto-Kontrast ≥ 85 % des PDFs (absolut)."""
    foto = _foto()
    h, w = foto.shape[:2]
    png = tmp_path / "foto.png"
    Image.fromarray((foto * 255).astype(np.uint8)).save(png)
    rect = pymupdf.Rect(60, 90, 300, 90 + 240 * h / w)

    def zeichne(p):
        p.insert_image(rect, filename=str(png))
        p.draw_rect(pymupdf.Rect(315, 100, 395, 160), color=None, fill=(0, 0, 0))
    bild, g = _render_seite(tmp_path, zeichne, look=look, background="white", cam_tilt=90.0)
    papier = _luma(_patch(bild, g, 210, 560))
    schwarz = _luma(_patch(bild, g, 355, 130))
    assert 225 <= papier <= 238, papier
    assert schwarz <= 32, schwarz
    punkte = [abbilden(g, u, v) for u in np.linspace(0.02, 0.98, 60) for v in np.linspace(0.02, 0.98, 60)]
    seite = np.array([_luma(bild[int(y), int(x)]) for x, y, sicht in punkte if sicht])
    assert (seite >= 254).mean() <= 0.005, (seite >= 254).mean()        # kein Ausfressen auf der Seite
    quelle, render = [], []
    for v in np.linspace(0.03, 0.97, 40):
        for u in np.linspace(0.03, 0.97, 30):
            px, py, sicht = abbilden(g, (rect.x0 + u * rect.width) / 420, (rect.y0 + v * rect.height) / 595)
            if sicht:
                render.append(bild[int(py), int(px)])
                quelle.append(foto[int(v * (h - 1)), int(u * (w - 1))] * 255)
    assert _luma(np.array(render)).std() >= 0.85 * _luma(np.array(quelle)).std()
