import numpy as np
import pytest
from tests.conftest import render_vorschau

pytestmark = pytest.mark.blender          # braucht echtes Blender


def hell(img):  # Helligkeit 0..255
    return np.asarray(img.convert("L"), dtype=float)


def test_haptisch_format_und_luft(tmp_path, testbuch_pdf):
    img = render_vorschau(tmp_path, 10, look="haptisch", format="4:5", background="black")
    assert img.size == (1200, 1500)
    a = hell(img)
    assert a[:40].mean() < 12 and a[-40:].mean() < 12      # oben/unten Luft, Buch nicht angeschnitten
    assert a[:, :40].mean() < 12 and a[:, -40:].mean() < 12


def test_lichter_nicht_ausgefressen(tmp_path, testbuch_pdf):
    a = hell(render_vorschau(tmp_path, 7, look="haptisch", background="black"))
    assert (a >= 254).mean() < 0.005           # praktisch kein Clipping (≤ 0,5 %)
    assert 225 < np.percentile(a[a > 60], 95) < 252   # Papier hell (Seitenweiß 225–238), aber mit Zeichnung


def test_lichtseite_wirkt(tmp_path, testbuch_pdf):
    l = hell(render_vorschau(tmp_path, 7, look="haptisch", cam_tilt=90, light_side="left"))
    r = hell(render_vorschau(tmp_path, 7, look="haptisch", cam_tilt=90, light_side="right"))
    h, w = l.shape
    links = (slice(h//3, 2*h//3), slice(w//4, w//3))
    rechts = (slice(h//3, 2*h//3), slice(2*w//3, 3*w//4))
    assert l[links].mean() - r[links].mean() > 3
    assert r[rechts].mean() - l[rechts].mean() > 3


def test_blende_aus_und_null(tmp_path, testbuch_pdf):
    for f in (None, 0):
        assert render_vorschau(tmp_path, 10, look="haptisch", fstop=f).size == (1500, 1000)


def test_weiss_hat_schlagschatten(tmp_path, testbuch_pdf):
    a = hell(render_vorschau(tmp_path, 7, look="haptisch", cam_tilt=90,
                             light_side="left", background="white"))
    h, w = a.shape
    assert a[h//3:2*h//3, 20:60].mean() - a[h//3:2*h//3, -60:-20].mean() > 4


def test_umblaetter_blatt_sichtbar(tmp_path, testbuch_pdf):
    ohne = hell(render_vorschau(tmp_path, 5, look="haptisch", cam_tilt=40))
    mit = hell(render_vorschau(tmp_path, 5, look="haptisch", cam_tilt=40, turn_side="right"))
    assert np.abs(mit - ohne).mean() > 3


def test_duenne_haelfte_mit_umblaettern(tmp_path, testbuch_pdf):
    for bogen, seite in ((2, "left"), (12, "right")):
        assert render_vorschau(tmp_path, bogen, look="haptisch", turn_side=seite).size == (1500, 1000)


def test_buchenden_mit_umblaettern(tmp_path, testbuch_pdf):
    render_vorschau(tmp_path, 1, look="haptisch", turn_side="left")
    render_vorschau(tmp_path, 13, look="haptisch", turn_side="right")


def test_einlegeblatt_sichtbar(tmp_path, testbuch_pdf):
    ohne = hell(render_vorschau(tmp_path, 8, look="haptisch", cam_tilt=90))
    mit = hell(render_vorschau(tmp_path, 8, look="haptisch", cam_tilt=90,
                               insert=True, insert_color="#c0392b"))
    h, w = mit.shape
    oben_rechts = (slice(0, h // 2), slice(w // 2, w))
    assert np.abs(mit - ohne)[oben_rechts].mean() > 4
    assert np.abs(mit - ohne)[:, : w // 3].mean() < 1.5


def test_einleger_datei_fehlt(tmp_path, testbuch_pdf):
    with pytest.raises(RuntimeError, match="Einlegeblatt"):
        render_vorschau(tmp_path, 8, look="haptisch", insert=True, insert_image="/gibt/es/nicht.png")


def test_einleger_kein_bild(tmp_path, testbuch_pdf):
    kaputt = tmp_path / "x.png"
    kaputt.write_text("kein bild")
    with pytest.raises(RuntimeError, match="Einlegeblatt"):
        render_vorschau(tmp_path, 8, look="haptisch", insert=True, insert_image=str(kaputt))


def test_hand_haelt_blatt(tmp_path, testbuch_pdf):
    ohne = hell(render_vorschau(tmp_path, 3, look="haptisch", turn_side="right"))
    mit = hell(render_vorschau(tmp_path, 3, look="haptisch", turn_side="right", hand=True))
    assert ohne.shape == mit.shape
    h, w = mit.shape
    rechts = (slice(0, h), slice(int(w * 0.6), w))                 # Arm kommt von rechts ins Bild
    assert np.abs(ohne[rechts] - mit[rechts]).mean() > 3
    links = (slice(0, h), slice(0, w // 3))                        # linke Bildhälfte bleibt unberührt
    assert np.abs(ohne[links] - mit[links]).mean() < 1.0


def test_hand_ohne_umblaettern_wirkungslos(tmp_path, testbuch_pdf):
    a = hell(render_vorschau(tmp_path, 3, look="haptisch"))
    b = hell(render_vorschau(tmp_path, 3, look="haptisch", hand=True))
    assert np.abs(a - b).mean() < 0.01


@pytest.mark.parametrize("seite,bogen", [("right", 3), ("left", 11)])
def test_arm_kommt_von_der_seite(tmp_path, testbuch_pdf, seite, bogen):
    k = dict(look="haptisch", cam_tilt=90, background="black", turn_side=seite)
    ohne = hell(render_vorschau(tmp_path, bogen, **k))
    mit = hell(render_vorschau(tmp_path, bogen, hand=True, **k))
    diff = np.abs(mit - ohne) > 25
    h, w = diff.shape
    rand_arm = diff[:, -8:] if seite == "right" else diff[:, :8]
    rand_gegen = diff[:, :8] if seite == "right" else diff[:, -8:]
    assert rand_arm.any()               # Arm verlässt das Bild auf seiner Seite
    assert not rand_gegen.any()
    assert not diff[-8:, w // 4: 3 * w // 4].any()   # kommt nicht mehr von unten/aus der Kamera


def test_stehend_vorderseite_hell_und_hintergrund_neutral(tmp_path, testbuch_pdf):
    kw = dict(look="haptisch", cover="stand", binding="faden")
    w = hell(render_vorschau(tmp_path, 1, background="white", **kw))
    s = hell(render_vorschau(tmp_path, 1, background="black", **kw))
    h, b = w.shape
    mitte = (slice(int(h * .45), int(h * .55)), slice(int(b * .45), int(b * .55)))
    assert w[mitte].mean() > 110                           # Vorderseite liegt nicht im Schatten
    for a, lim, ok in ((w, 225, lambda e: e >= 225), (s, 8, lambda e: e <= 8)):
        for ecke in (a[:40, :40], a[:40, -40:], a[-40:, :40], a[-40:, -40:]):
            assert ok(ecke.mean()), (lim, ecke.mean())     # Hintergrund neutral, keine dunkle/helle Ecke


@pytest.mark.parametrize("datei,kw", [("cover_graupappe_closed.png", dict(cover="closed")),
                                      ("cover_graupappe_stand.png", dict(cover="stand"))])
def test_cover_standard_bleibt_graupappe(tmp_path, testbuch_pdf, datei, kw):
    """Standardwerte des Cover-Reglers ergeben den bisherigen Graupappe-Render (Referenz von vor der Cover-Auswahl)."""
    from PIL import Image
    neu = render_vorschau(tmp_path, 1, look="haptisch", background="white", binding="faden", **kw)
    neu = np.asarray(neu.resize((neu.width // 2, neu.height // 2)), dtype=float)
    alt = np.asarray(Image.open(f"tests/referenz/{datei}").convert("RGB"), dtype=float)
    assert neu.shape == alt.shape
    assert np.abs(neu - alt).mean() < 1.5
