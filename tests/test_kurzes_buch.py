"""Dünne Hefte (eine Lage, ≤ 16 Seiten): Stehend und „Mitte, umgedreht“ mit Faden haben eine leere Hälfte und müssen rendern."""
import pymupdf
import pytest
from PIL import Image

from bindify import cli

pytestmark = pytest.mark.blender          # braucht echtes Blender


def _pdf(pfad, seiten):
    doc = pymupdf.open()
    for n in range(1, seiten + 1):
        doc.new_page(width=420, height=595).insert_text((60, 120), f"Seite {n}", fontsize=30)
    doc.save(str(pfad))
    return str(pfad)


@pytest.mark.parametrize("seiten", [1, 2, 4, 8, 16])
@pytest.mark.parametrize("cover,binding,klappen", [("stand", "faden", "aus"), ("stand", "none", "aus"), ("flip", "faden", "aus"),
                                                   ("flip", "none", "aus"), ("stand", "faden", "beide"), ("flip", "faden", "beide")])
def test_kurzes_heft_rendert(tmp_path, seiten, cover, binding, klappen):
    buch = cli.Book(_pdf(tmp_path / "heft.pdf", seiten))
    out = str(tmp_path / "heft.png")
    cli.render(buch, 0, out, quality="Vorschau", look="haptisch", cover=cover, binding=binding, klappen=klappen)
    assert Image.open(out).size[0] > 0
