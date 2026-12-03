"""Glänzendes Innenpapier: Druckschwarz bleibt schwarz (kein milchiger Schleier durch gespiegelte Softboxen)."""
import numpy as np
import pymupdf
import pytest
from PIL import Image

from bindify import cli

pytestmark = pytest.mark.blender


def _innen(maske, r=3):
    """Pixel, deren ganze Umgebung (Radius r) in der Maske liegt: Schwarzfläche ohne Kantenpixel."""
    m = maske.copy()
    for achse in (0, 1):
        for d in range(1, r + 1):
            m &= np.roll(maske, d, axis=achse) & np.roll(maske, -d, axis=achse)
    return m


@pytest.fixture(scope="module")
def buch(tmp_path_factory):
    pdf = tmp_path_factory.mktemp("glanz") / "s.pdf"
    doc = pymupdf.open()
    for _ in range(6):
        p = doc.new_page(width=420, height=595)
        p.draw_rect(pymupdf.Rect(60, 150, 360, 450), color=None, fill=(0, 0, 0))
    doc.save(str(pdf))
    return cli.Book(str(pdf))


@pytest.mark.parametrize("oberflaeche, grenze", [("glänzend", 42)])
def test_druckschwarz_auf_glanzpapier_nicht_milchig(tmp_path, buch, oberflaeche, grenze):
    """Die Repro-Softboxen lagen quer zum Rücken und reichten bis über die Buchmitte: Glanzpapier spiegelte sie flächig,
    Druckschwarz kam bei 101/255 (glänzend) an, matt bei ~27."""
    ziel = str(tmp_path / f"{oberflaeche}.png")
    cli.render(buch, 1, ziel, quality="Vorschau", pixels=900, look="repro", background="white",
                        oberflaeche=oberflaeche)
    luma = np.asarray(Image.open(ziel).convert("L"), dtype=float)
    innen = _innen(luma < 110)
    assert innen.sum() > 50000, innen.sum()
    assert np.median(luma[innen]) <= grenze, np.median(luma[innen])
    assert np.percentile(luma, 95) > 235                                 # das Papier bleibt hell
