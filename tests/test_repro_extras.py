import pytest
import numpy as np
from tests.conftest import render_vorschau

pytestmark = pytest.mark.blender          # braucht echtes Blender


def hell(img):
    return np.asarray(img.convert("L"), dtype=float)


def test_repro_einleger_sichtbar_und_vollstaendig(tmp_path, testbuch_pdf):
    ohne = hell(render_vorschau(tmp_path, 8, look="repro", background="black"))
    mit = hell(render_vorschau(tmp_path, 8, look="repro", background="black",
                               insert=True, insert_color="#c0392b"))
    assert np.abs(mit - ohne).mean() > 1.0           # Einleger ist da
    assert mit[:6].max() < 40                        # oberste Bildzeilen schwarz: nicht abgeschnitten
    assert mit[:, :6].max() < 40 and mit[:, -6:].max() < 40


def test_repro_umblaettern_sichtbar(tmp_path, testbuch_pdf):
    ohne = hell(render_vorschau(tmp_path, 5, look="repro"))
    mit = hell(render_vorschau(tmp_path, 5, look="repro", turn_side="right", turn_amount=0.5))
    assert np.abs(mit - ohne).mean() > 3
    assert mit[:6].max() < 40 and mit[-6:].max() < 40   # Blatt ragt nicht aus dem Bild


def test_repro_buchenden(tmp_path, testbuch_pdf):
    render_vorschau(tmp_path, 1, look="repro", turn_side="left")
    render_vorschau(tmp_path, 13, look="repro", turn_side="right", insert=True)


def test_repro_kanten_und_hand_bleiben_aus(tmp_path, testbuch_pdf):
    a = hell(render_vorschau(tmp_path, 5, look="repro"))
    b = hell(render_vorschau(tmp_path, 5, look="repro", edge_lift=2.0, hand=True))
    assert np.abs(a - b).mean() < 1.5
