"""Auto-Bildformat im echten Blender (Repro): Rand oben/unten gleich links/rechts."""
import numpy as np
import pytest

from tests.conftest import render_vorschau

pytestmark = pytest.mark.blender


def _raender_px(img, schwelle=60):
    """(Breite, Höhe, links, rechts, oben, unten): Abstand des hellen Buchs vom Bildrand in Pixeln (Schwarzgrund)."""
    a = np.asarray(img.convert("L"), dtype=float)
    ys, xs = np.where(a > schwelle)
    h, w = a.shape
    return w, h, xs.min(), w - 1 - xs.max(), ys.min(), h - 1 - ys.max()


@pytest.mark.parametrize("pct", [82, 94])
def test_auto_rand_rundum_gleich(tmp_path, testbuch_pdf, pct):
    img = render_vorschau(tmp_path, 3, background="black", format="auto", margin=100 / pct)
    w, h, l, r, o, u = _raender_px(img)
    toleranz = 0.015 * w
    print(f"Auto {pct} %: Bild {w}x{h}, Rand in % der Bildbreite l/r/o/u = " + "/".join(f"{100 * v / w:.2f}" for v in (l, r, o, u)))
    assert abs(l - r) <= toleranz and abs(o - u) <= toleranz
    assert abs((l + r) / 2 - (o + u) / 2) <= toleranz                   # oben/unten gleich links/rechts
    assert abs(100 * (w - l - r) / w - pct) <= 1.5                       # Buchgröße gilt für die Breite


@pytest.mark.parametrize("fmt, pct", [("3:2", 98), ("4:5", 98), ("auto", 98)])
def test_buchgroesse_gilt_fuer_die_knappere_seite(tmp_path, testbuch_pdf, fmt, pct):
    """Repro: die Buchgröße gilt dort, wo das Buch zuerst anstößt (3:2: Höhe, 4:5: Breite); 100 % berührt den Rand."""
    w, h, l, r, o, u = _raender_px(render_vorschau(tmp_path, 3, background="black", format=fmt, margin=100 / pct))
    voll = max(100 * (w - l - r) / w, 100 * (h - o - u) / h)
    assert abs(voll - pct) <= 1.5, voll
    assert min(l, r, o, u) > 0                                           # nichts angeschnitten


def test_festes_format_laesst_oben_unten_mehr_rand(tmp_path, testbuch_pdf):
    """Gegenprobe: bei 3:2 begrenzt die Höhe den Ausschnitt, links/rechts bleibt viel mehr Rand als oben/unten."""
    w, h, l, r, o, u = _raender_px(render_vorschau(tmp_path, 3, background="black", format="3:2"))
    assert (l + r) / 2 - (o + u) / 2 > 0.04 * w
