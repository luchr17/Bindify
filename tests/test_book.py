import numpy as np
import pymupdf
import pytest

from bindify.cli import Book


@pytest.fixture
def buch8(tmp_path):
    doc = pymupdf.open()
    for n in range(1, 9):
        page = doc.new_page(width=300, height=400)
        g = (40 + 20 * (n - 1)) / 255
        page.draw_rect(page.rect, color=(g, g, g), fill=(g, g, g))
    pfad = str(tmp_path / "b8.pdf")
    doc.save(pfad)
    return Book(pfad)


def grau(img):
    return round(np.asarray(img.convert("L")).mean())


def test_rechts_umblaettern(buch8):          # Bögen: (–,1) (2,3) (4,5) (6,7) (8,–)
    b = buch8.turn_images(1, "right", 20)     # Bogen 2|3
    assert [grau(b[k]) for k in ("left", "turn_front", "turn_back", "right")] == pytest.approx([60, 80, 100, 120], abs=3)  # Grauwandlung streut leicht


def test_links_umblaettern(buch8):
    b = buch8.turn_images(2, "left", 20)      # Bogen 4|5
    assert [grau(b[k]) for k in ("left", "turn_back", "turn_front", "right")] == pytest.approx([60, 80, 100, 120], abs=3)  # Grauwandlung streut leicht


def test_buchenden_sind_weiss(buch8):
    assert grau(buch8.turn_images(0, "left", 20)["turn_back"]) == 255
    assert grau(buch8.turn_images(4, "right", 20)["right"]) == 255


def test_none(buch8):
    assert set(buch8.turn_images(1, "none", 20)) == {"left", "right"}
