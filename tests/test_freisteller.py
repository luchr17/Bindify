"""Hintergrund „Weiß nahtlos“ und „Transparent“ (Schattenfänger, Freisteller für Layouts auf Weiß)."""
import numpy as np
import pytest
from PIL import Image

from bindify import cli
from bindify.cli import film_finish, hintergrund_fuer_format
from tests.conftest import buch
from tests.test_export import _job_von_render


# ------------------------------------------------------------------ ohne Blender
def _render_rgba(pfad, alpha_bild):
    """Roh-Render nachbauen: Buch (grau, deckend) links, Schatten (schwarz, Alpha) rechts daneben, Rest Alpha 0."""
    h, w = alpha_bild.shape
    rgb = np.full((h, w, 3), 180, np.uint8)
    rgb[alpha_bild < 255] = 0
    Image.fromarray(np.dstack([rgb, alpha_bild])).save(pfad)


def _alpha_vorlage():
    a = np.zeros((300, 400), np.uint8)
    a[100:200, 100:200] = 255                                   # Buch
    a[100:200, 200:240] = np.linspace(120, 0, 40).astype(np.uint8)   # Schatten rechts, läuft aus
    a[50, 50] = 90                                              # Ausreißer (Rauschen)
    a[0, 399] = 51                                              # Ausreißer in der Bildecke
    a[:, :3] = 4                                                # Rauschen am Rand
    return a


@pytest.mark.parametrize("profil", ["haptisch", "repro"])
def test_film_finish_weiss_nahtlos(tmp_path, profil):
    _render_rgba(tmp_path / "r.png", _alpha_vorlage())
    ziel = tmp_path / "o.png"
    film_finish(str(tmp_path / "r.png"), str(ziel), 7, profil=profil, freisteller="white_seamless")
    a = np.asarray(Image.open(ziel))
    assert a.shape == (300, 400, 3)
    assert (a[:40] == 255).all() and (a[-40:] == 255).all() and (a[:, :40] == 255).all() and (a[:, -40:] == 255).all()
    assert a[50, 50].min() == 255 and a[0, 399].min() == 255                       # Ausreißer weg
    assert a[100:200, 205:215].mean() < 245                                          # Schatten bleibt sichtbar
    assert a[110:190, 110:190].mean() > 150                                          # Buch bleibt hell


def test_film_finish_transparent_png_und_tiff(tmp_path):
    _render_rgba(tmp_path / "r.png", _alpha_vorlage())
    for endung in (".png", ".tif"):
        ziel = tmp_path / ("o" + endung)
        film_finish(str(tmp_path / "r.png"), str(ziel), 7, profil="haptisch", freisteller="transparent")
        im = Image.open(ziel)
        assert im.mode == "RGBA"
        a = np.asarray(im)
        assert (a[:40, :, 3] == 0).all() and (a[:, :40, 3] == 0).all() and (a[:, -40:, 3] == 0).all()
        assert a[50, 50, 3] == 0 and a[0, 399, 3] == 0
        assert (a[100:200, 100:200, 3] == 255).all()                                 # Buch deckend
        schatten = a[100:200, 205:215]
        assert 0 < schatten[..., 3].mean() < 255 and schatten[..., :3].max() <= 3   # schwarz mit Alpha
        assert (a[a[..., 3] == 0][:, :3] == 0).all()                                 # kein Farbrest unter Alpha 0


def test_film_finish_schatten_laeuft_zum_rand_aus(tmp_path):
    """Schatten bis zum Bildrand (Stehend): wird ausgeblendet statt am Rahmen abgeschnitten."""
    a = np.zeros((300, 400), np.uint8)
    a[100:200, 100:200] = 255
    a[100:200, 200:] = 100                                      # Schatten reicht bis zum rechten Rand
    _render_rgba(tmp_path / "r.png", a)
    film_finish(str(tmp_path / "r.png"), str(tmp_path / "o.png"), 7, profil="repro", freisteller="white_seamless")
    o = np.asarray(Image.open(tmp_path / "o.png"))
    assert (o[:, -10:] == 255).all()      # äußere 4 % der kurzen Seite: Weiß
    assert o[150, 250:300].mean() < 240


def test_transparent_bei_jpeg_und_pdf_wird_weiss_nahtlos():
    for ext in (".jpg", ".jpeg", ".pdf"):
        assert hintergrund_fuer_format("transparent", ext) == "white_seamless"
    for ext in (".png", ".tif", ".tiff"):
        assert hintergrund_fuer_format("transparent", ext) == "transparent"
    assert hintergrund_fuer_format("black", ".jpg") == "black" and hintergrund_fuer_format("white", ".pdf") == "white"


def test_schattenfaenger_in_allen_modi_an(tmp_path, testbuch_pdf):
    for kw in (dict(), dict(look="haptisch"), dict(cover="closed", frame_fix=True), dict(cover="stand", frame_fix=True),
               dict(look="haptisch", turn_side="right"), dict(look="haptisch", turn_side="right", hand=True)):
        for bg in ("white_seamless", "transparent"):
            assert _job_von_render(tmp_path, background=bg, **kw)["shadow_catcher"] is True
    assert _job_von_render(tmp_path, background="black")["shadow_catcher"] is False
    assert _job_von_render(tmp_path, background="white")["shadow_catcher"] is False
    assert _job_von_render(tmp_path, background="white", cover="stand")["shadow_catcher"] is True   # wie bisher


def test_jpeg_mit_transparent_rendert_als_weiss_nahtlos(tmp_path, testbuch_pdf):
    job = _job_von_render_ext(tmp_path, ".jpg", background="transparent")
    assert job["background"] == "white_seamless" and job["shadow_catcher"] is True
    assert _job_von_render_ext(tmp_path, ".png", background="transparent")["background"] == "transparent"


def _job_von_render_ext(tmp_path, ext, **o):
    import json
    from tests.conftest import fake_blender
    ziel = tmp_path / "job_kopie.json"
    fake = fake_blender(tmp_path, "fake_blender_ext", f'import shutil, sys\nshutil.copy(sys.argv[-1], r"{ziel}")\nsys.exit(1)\n')
    with pytest.raises(RuntimeError):
        cli.render(buch(), 0, str(tmp_path / ("x" + ext)), quality="Vorschau", blender=str(fake), **o)
    return json.loads(ziel.read_text())


# ------------------------------------------------------------------ mit Blender (Vorschau 800 px)
_PAARE = {}
MODI = {
    "haptisch": (7, dict(look="haptisch")),
    "repro": (7, dict(look="repro")),
    "nur_cover": (1, dict(look="haptisch", cover="closed", frame_fix=True)),
    "stehend": (1, dict(look="haptisch", cover="stand", frame_fix=True)),
}


def _paar(tmp_path_factory, name):
    """(weiß nahtlos RGB, transparent RGBA) desselben Bogens, einmal gerendert."""
    if name not in _PAARE:
        bogen, kw = MODI[name]
        ordner = tmp_path_factory.mktemp("freisteller_" + name)
        arr = {}
        for bg, endung in (("white_seamless", ".png"), ("transparent", ".png")):
            pfad = str(ordner / (bg + endung))
            cli.render(buch(), bogen - 1, pfad, quality="Vorschau", pixels=800, background=bg, **kw)
            arr[bg] = np.asarray(Image.open(pfad))
        _PAARE[name] = (arr["white_seamless"], arr["transparent"])
    return _PAARE[name]


def _rahmen(a, n=20):
    return np.concatenate([a[:n].reshape(-1, a.shape[2]), a[-n:].reshape(-1, a.shape[2]),
                           a[:, :n].reshape(-1, a.shape[2]), a[:, -n:].reshape(-1, a.shape[2])])


def _dilate(maske, r):
    out = maske.copy()
    for dy in range(-r, r + 1):
        for dx in range(-r, r + 1):
            out |= np.roll(np.roll(maske, dy, 0), dx, 1)
    return out


@pytest.mark.blender
@pytest.mark.parametrize("name", list(MODI))
def test_weiss_nahtlos_rahmen_exakt_weiss_und_schatten(tmp_path_factory, testbuch_pdf, name):
    nahtlos, trans = _paar(tmp_path_factory, name)
    assert nahtlos.shape[2] == 3
    assert (_rahmen(nahtlos) == 255).all()                                          # keine Kante am Rahmen
    assert (nahtlos[0, 0] == 255).all() and (nahtlos[-1, -1] == 255).all()
    alpha = trans[..., 3]
    schatten = (alpha > 20) & (alpha < 230) & ~_dilate(alpha >= 230, 4)           # weich, nicht am Buchrand
    assert schatten.sum() > 200
    assert nahtlos[schatten].mean() < 245                                           # Schatten messbar dunkler
    assert (nahtlos[alpha == 0] == 255).mean() > 0.99          # sonst reines Weiß (Rest: Schattenausläufer, Render-Rauschen)


@pytest.mark.blender
@pytest.mark.parametrize("name", list(MODI))
def test_transparent_rgba_buch_deckend_schatten_schwarz_mit_alpha(tmp_path_factory, testbuch_pdf, name):
    _, trans = _paar(tmp_path_factory, name)
    assert trans.shape[2] == 4
    alpha = trans[..., 3]
    assert (_rahmen(trans)[:, 3] == 0).all()                                        # Rahmen vollständig transparent
    h, w = alpha.shape
    assert (alpha == 255).mean() > 0.1                                              # Buch deckend
    if name in ("haptisch", "repro"):
        assert alpha[h // 2, w // 2] == 255
    schatten = (alpha > 0) & (alpha < 255) & ~_dilate(alpha >= 230, 4)
    assert schatten.sum() > 200
    assert trans[schatten][:, :3].mean() < 3                                         # Schattenfarbe ≈ Schwarz
    assert (trans[alpha == 0][:, :3] == 0).all()


@pytest.mark.blender
def test_schwarz_und_weiss_ohne_alpha(tmp_path, testbuch_pdf):
    for bg in ("black", "white"):
        pfad = str(tmp_path / (bg + ".png"))
        cli.render(buch(), 6, pfad, quality="Vorschau", pixels=800, look="haptisch", background=bg)
        assert Image.open(pfad).mode == "RGB"
