"""Cover: Prägung sichtbar, dickes Papier unterscheidet sich vom nackten Block, Leinen mit erkennbarem Gewebe."""
import numpy as np
import pymupdf
import pytest
from PIL import Image

from bindify import cli

pytestmark = pytest.mark.blender


def _box(a, r):
    """Mittelwertfilter (Radius r) per Summentabelle, ohne weitere Abhängigkeiten."""
    k = 2 * r + 1
    for achse in (0, 1):
        p = np.pad(a, [(r, r) if i == achse else (0, 0) for i in range(2)], mode="edge")
        c = np.cumsum(p, axis=achse)
        c = np.concatenate([np.zeros_like(np.take(c, [0], axis=achse)), c], axis=achse)
        a = (np.take(c, range(k, c.shape[achse]), axis=achse) - np.take(c, range(0, c.shape[achse] - k), axis=achse)) / k
    return a


def _buch(tmp_path, name, mit_motiv):
    pdf = tmp_path / name
    doc = pymupdf.open()
    for k in range(4):
        p = doc.new_page(width=420, height=595)
        if k == 0 and mit_motiv:
            p.insert_text((40, 150), "Testbuch", fontsize=52, fontname="hebo")
            p.draw_rect(pymupdf.Rect(60, 250, 360, 330), color=None, fill=(0, 0, 0))
    doc.save(str(pdf))
    return cli.Book(str(pdf))


def _cover(tmp_path, book, name, pixel=1100, **kw):
    ziel = str(tmp_path / name)
    cli.render(book, 0, ziel, quality="Vorschau", pixels=pixel, look="haptisch", background="white", cover="closed",
                        binding="faden", cam_tilt=60.0, cam_turn=-20.0, **kw)
    return np.asarray(Image.open(ziel).convert("L"), dtype=float)


@pytest.mark.parametrize("material", ["Leinen", "schwarzer Karton"])
def test_praegung_ist_sichtbar_und_hat_weiche_kanten(tmp_path, material):
    mit = _cover(tmp_path, _buch(tmp_path, "m.pdf", True), "m.png", cover_material=material, cover_motiv="geprägt")
    ohne = _cover(tmp_path, _buch(tmp_path, "o.pdf", False), "o.png", cover_material=material, cover_motiv="geprägt")
    diff = np.abs(mit - ohne)
    lokal = _box(diff, 4)
    assert lokal.max() >= 4.0, lokal.max()                              # Motiv klar im Streiflicht lesbar
    assert (diff > 2.5).sum() > 400                                     # nicht nur ein paar Pixel
    # materialfarben: das Motiv trägt keine Farbe auf, die Fläche außerhalb bleibt gleich
    assert np.median(diff) < 0.6


def test_dickes_papier_sieht_anders_aus_als_ohne_umschlag(tmp_path):
    b = _buch(tmp_path, "p.pdf", True)
    a = _cover(tmp_path, b, "a.png", cover_material="ohne Umschlag")
    d = _cover(tmp_path, b, "d.png", cover_material="dickes Papier")
    diff = np.abs(a - d)
    assert (diff > 3).sum() > 600                                       # eigene Oberfläche, überstehende Umschlagkante


def test_leinen_gewebe_in_normaler_ansicht_erkennbar(tmp_path):
    b = _buch(tmp_path, "l.pdf", False)
    l = _cover(tmp_path, b, "l.png", pixel=2400, cover_material="Leinen", cover_motiv="geprägt")
    g = _cover(tmp_path, b, "g.png", pixel=2400, cover_material="weißer Karton", cover_motiv="geprägt")
    h, w = l.shape
    mitte = (slice(int(h * 0.42), int(h * 0.62)), slice(int(w * 0.42), int(w * 0.58)))
    energie = lambda a: (a - _box(a, 2))[mitte].std()                  # Hochpass: feine Struktur
    assert energie(l) >= 1.8 * energie(g), (energie(l), energie(g))      # Gewebe deutlich über der glatten Vergleichsfläche


def test_gedruckt_schwarz_auf_dickem_papier_ist_tief_schwarz(tmp_path):
    """Finding 5: Druckschwarz auf dem Cover (dickes Papier, gedruckt) war grau (~54/255, Aufhellung 0,035), nun wie innen (<= 32)."""
    b = _buch(tmp_path, "s.pdf", True)
    bild = _cover(tmp_path, b, "s.png", cover_material="dickes Papier", cover_motiv="gedruckt")
    dunkel = bild[bild < 110]                                           # Schwarzfläche und Titel; Papier und Boden sind heller
    assert dunkel.size > 3000
    assert np.median(dunkel) <= 32, np.median(dunkel)


def test_gedruckt_schwarz_auf_weissem_karton_ist_schwarz_ohne_farbstich(tmp_path):
    """Finding 14: Druckschwarz auf weißem Karton (Repro, App-Standard) war milchig (54/255): der Karton glänzte (Roughness
    0,45 / Specular 0,35) und spiegelte das Studiolicht. Jetzt wie die Innenseiten, neutral und der Karton bleibt hell."""
    pdf = tmp_path / "k.pdf"
    doc = pymupdf.open()
    for k in range(4):
        p = doc.new_page(width=420, height=595)
        if k == 0:
            p.draw_rect(pymupdf.Rect(60, 150, 360, 450), color=None, fill=(0, 0, 0))
    doc.save(str(pdf))
    ziel = str(tmp_path / "k.png")
    cli.render(cli.Book(str(pdf)), 0, ziel, quality="Vorschau", pixels=900, look="repro", background="white",
                        cover="closed", cover_material="weißer Karton", cover_motiv="gedruckt")
    rgb = np.asarray(Image.open(ziel).convert("RGB"), dtype=float)
    luma = rgb.mean(axis=2)
    innen = _box((luma < 110).astype(float), 3) > 0.999                # Schwarzfläche ohne Kantenpixel
    assert innen.sum() > 20000, innen.sum()
    schwarz = rgb[innen].mean(axis=0)
    assert schwarz.mean() < 35 and np.ptp(schwarz) < 6, schwarz
    zeilen, spalten = np.nonzero(innen)
    oben, h = zeilen.min(), zeilen.max() - zeilen.min()                # über dem Quadrat liegen 150 pt Karton (= h / 2)
    karton = rgb[oben - int(0.4 * h):oben - int(0.1 * h), spalten.min():spalten.max()].reshape(-1, 3).mean(axis=0)
    assert karton.mean() > 220 and np.ptp(karton) < 6, karton
