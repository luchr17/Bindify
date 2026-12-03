import numpy as np, pytest
from PIL import Image
from tests.conftest import render_vorschau

pytestmark = pytest.mark.blender          # braucht echtes Blender


@pytest.mark.parametrize("bogen,hintergrund,datei", [
    (3, "black", "repro_testbuch_03.png"), (7, "white", "repro_testbuch_07.png")])
def test_repro_bleibt_bildgleich(tmp_path, testbuch_pdf, bogen, hintergrund, datei):
    neu = np.asarray(render_vorschau(tmp_path, bogen, background=hintergrund), dtype=float)
    alt = np.asarray(Image.open(f"tests/referenz/{datei}").convert("RGB"), dtype=float)
    assert neu.shape == alt.shape
    assert np.abs(neu - alt).mean() < 1.5  # Rauschen + GPU-Streuung, keine Bildänderung
