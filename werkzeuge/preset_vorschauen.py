"""Erzeugt die Beispielbilder der eingebauten Presets: ``bindify_qt/ressourcen/presets/<Dateiname des Presets>.png``.

Mit PIL gezeichnete Skizzen (keine Renderings, keine fremden PDFs): läuft in Sekunden, ist deterministisch und
braucht kein Blender. Aufruf: ``python3 werkzeuge/preset_vorschauen.py`` (neu erzeugen nur, wenn ein Preset
dazukommt oder die Skizzen sich ändern; die PNGs liegen im Repo).
"""
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

WURZEL = Path(__file__).resolve().parent.parent
ZIEL = WURZEL / "bindify_qt" / "ressourcen" / "presets"
B, H, S = 320, 200, 3                       # Bildgröße; Zeichnen in S-facher Größe, dann verkleinern (glatte Kanten)
PAPIER, PAPIER_CREME = (250, 249, 245), (244, 236, 215)


def _seite(d, x0, y0, x1, y1, papier, rechts, bild=True):
    """Eine Seite mit Textzeilen und einem Bildblock."""
    d.rectangle((x0, y0, x1, y1), fill=papier)
    br, ho = x1 - x0, y1 - y0
    rand = br * 0.12
    if bild:
        d.rectangle((x0 + rand, y0 + ho * 0.12, x1 - rand, y0 + ho * 0.42), fill=(176, 190, 204) if rechts else (204, 190, 176))
    for i in range(6):
        y = y0 + ho * (0.50 + 0.07 * i)
        d.rectangle((x0 + rand, y, x1 - rand * (1.0 if i % 3 else 2.4), y + ho * 0.022), fill=(150, 150, 150))


def _verlauf(farben):
    """Senkrechter Verlauf von ``farben[0]`` oben nach ``farben[1]`` unten."""
    bild = Image.new("RGB", (B * S, H * S))
    d = ImageDraw.Draw(bild)
    for y in range(H * S):
        t = y / (H * S - 1)
        d.line((0, y, B * S, y), fill=tuple(round(a + (b - a) * t) for a, b in zip(*farben)))
    return bild


def _schatten(bild, form, unschaerfe, stark):
    """Weicher Schatten: ``form`` (RGBA-Maske in S-Größe) unscharf unter das Bild legen."""
    dunkel = Image.new("RGB", bild.size, (0, 0, 0))
    maske = form.filter(ImageFilter.GaussianBlur(unschaerfe * S)).point(lambda v: int(v * stark))
    bild.paste(dunkel, (0, 0), maske)


def _aufgeschlagen(hintergrund, papier=PAPIER, schraeg=0.0, schatten=0.0, breite=0.74):
    """Aufgeschlagenes Buch von vorn; ``schraeg`` verjüngt die linke Seite (Perspektive), ``schatten`` > 0 setzt Schatten."""
    bild = _verlauf(hintergrund) if isinstance(hintergrund[0], tuple) else Image.new("RGB", (B * S, H * S), hintergrund)
    w, h = B * S * breite, H * S * 0.66
    x0, x1, y0 = (B * S - w) / 2, (B * S + w) / 2, H * S * 0.17
    mitte = (x0 + x1) / 2
    sk = h * schraeg
    links = [(x0, y0 + sk), (mitte, y0), (mitte, y0 + h), (x0, y0 + h - sk)]
    rechts = [(mitte, y0), (x1, y0 + sk), (x1, y0 + h - sk), (mitte, y0 + h)]
    if schatten:
        maske = Image.new("L", bild.size, 0)
        ImageDraw.Draw(maske).polygon([(p[0] + 6 * S, p[1] + 14 * S) for p in links + rechts[::-1]], fill=255)
        _schatten(bild, maske, 7, schatten)
    for poly, r in ((links, False), (rechts, True)):
        flaeche = Image.new("RGB", bild.size, papier)
        _seite(ImageDraw.Draw(flaeche), min(p[0] for p in poly), y0, max(p[0] for p in poly), y0 + h, papier, r)
        maske = Image.new("L", bild.size, 0)
        ImageDraw.Draw(maske).polygon(poly, fill=255)
        bild.paste(flaeche, (0, 0), maske)
    falz = Image.new("L", bild.size, 0)                              # dunkler Schatten im Falz
    ImageDraw.Draw(falz).rectangle((mitte - 3 * S, y0, mitte + 3 * S, y0 + h), fill=120)
    bild.paste(Image.new("RGB", bild.size, (60, 60, 60)), (0, 0), falz.filter(ImageFilter.GaussianBlur(5 * S)))
    return bild


def _stehend(hintergrund, papier=PAPIER_CREME):
    """Aufrecht stehendes Buch in leichter Drehung: Deckel vorn, Rücken links, Seitenschnitt rechts."""
    bild = Image.new("RGB", (B * S, H * S), hintergrund)
    boden = H * S * 0.88
    maske = Image.new("L", bild.size, 0)
    ImageDraw.Draw(maske).ellipse((B * S * 0.28, boden - 6 * S, B * S * 0.78, boden + 9 * S), fill=255)
    _schatten(bild, maske, 6, 0.55)
    d = ImageDraw.Draw(bild)
    x0, x1, y0, y1 = B * S * 0.36, B * S * 0.62, H * S * 0.10, boden
    rueck = B * S * 0.045
    d.polygon([(x0 - rueck, y0 + 5 * S), (x0, y0), (x0, y1), (x0 - rueck, y1 - 4 * S)], fill=(176, 164, 140))      # Rücken
    d.polygon([(x1, y0), (x1 + rueck, y0 + 5 * S), (x1 + rueck, y1 - 4 * S), (x1, y1)], fill=papier)                # Seitenschnitt
    for i in range(1, 6):
        x = x1 + rueck * i / 6
        d.line((x, y0 + 5 * S * i / 6, x, y1 - 4 * S * i / 6), fill=(214, 206, 186), width=S)
    d.rectangle((x0, y0, x1, y1), fill=(222, 214, 196))                                                                # Deckel
    d.rectangle((x0 + (x1 - x0) * 0.14, y0 + (y1 - y0) * 0.14, x1 - (x1 - x0) * 0.14, y0 + (y1 - y0) * 0.5), fill=(150, 140, 120))
    for i in range(3):
        y = y0 + (y1 - y0) * (0.60 + 0.08 * i)
        d.rectangle((x0 + (x1 - x0) * 0.14, y, x1 - (x1 - x0) * (0.14 + 0.2 * (i == 2)), y + 3 * S), fill=(120, 112, 98))
    return bild


def _raster(spalten, reihen, hintergrund=(255, 255, 255)):
    """Mehrere Broschüren (flache Doppelseiten) im Raster."""
    bild = Image.new("RGB", (B * S, H * S), hintergrund)
    zw = 8 * S
    zb = (B * S * 0.84 - zw * (spalten - 1)) / spalten
    zh = (H * S * 0.90 - zw * (reihen - 1)) / reihen
    x_start, y_start = (B * S - (zb * spalten + zw * (spalten - 1))) / 2, (H * S - (zh * reihen + zw * (reihen - 1))) / 2
    d = ImageDraw.Draw(bild)
    for r in range(reihen):
        for c in range(spalten):
            x, y = x_start + c * (zb + zw), y_start + r * (zh + zw)
            d.rectangle((x - S, y - S, x + zb + S, y + zh + S), fill=(214, 214, 214))
            _seite(d, x, y, x + zb / 2 - S / 2, y + zh, PAPIER, False, bild=False)
            _seite(d, x + zb / 2 + S / 2, y, x + zb, y + zh, PAPIER, True, bild=False)
            d.rectangle((x + zb * 0.07, y + zh * 0.12, x + zb * 0.43, y + zh * 0.45), fill=(204, 190, 176))
            d.rectangle((x + zb * 0.57, y + zh * 0.12, x + zb * 0.93, y + zh * 0.45), fill=(176, 190, 204))
    return bild


SKIZZEN = {
    "01_studio_repro_weiss": lambda: _aufgeschlagen((255, 255, 255)),
    "02_studio_repro_schwarz": lambda: _aufgeschlagen((0, 0, 0)),
    "03_haptisch_dunkel": lambda: _aufgeschlagen(((52, 50, 48), (8, 8, 8)), schraeg=0.07, schatten=0.8),
    "04_haptisch_hell": lambda: _aufgeschlagen(((255, 255, 255), (222, 220, 215)), schraeg=0.07, schatten=0.45),
    "05_stehend_weiss": lambda: _stehend((255, 255, 255)),
    "06_freisteller_indesign": lambda: _aufgeschlagen((255, 255, 255), schatten=0.3, breite=0.8),
    "07_portfolio_anordnung_2x3": lambda: _raster(2, 3),
}


def fehlende_skizzen():
    """Presets (``bindify/rezepte_daten/*.json``) ohne Skizze und Skizzen ohne Preset; leer = alles passt."""
    presets = {p.stem for p in (WURZEL / "bindify" / "rezepte_daten").glob("*.json")}
    return sorted(presets ^ set(SKIZZEN))


def main():
    if fehlende_skizzen():
        sys.exit(f"Skizzen und Presets passen nicht zusammen: {fehlende_skizzen()}")
    ZIEL.mkdir(parents=True, exist_ok=True)
    for name, fn in SKIZZEN.items():
        fn().resize((B, H), Image.LANCZOS).save(ZIEL / f"{name}.png", optimize=True)
        print(ZIEL / f"{name}.png")


if __name__ == "__main__":
    sys.exit(main())
