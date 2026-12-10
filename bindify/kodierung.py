"""Export-Modi und Kodierung (JPEG, PDF, WebP, AVIF): „Digitale Präsentation“ (mit optionaler Zielgröße in MB) und
„Druck / Archiv“ (mindestens 6000 px, 4:4:4, optional verlustfrei). Ohne GUI-Import.

Für die Zielgröße wird nach dem Render nur neu kodiert (nie neu gerendert): erst die volle Pixelzahl behalten und die
Qualität suchen (Binärsuche 75–95; ab 85 4:4:4, darunter 4:2:0). Nur wenn selbst Qualität 75 zu groß ist, wird in
Schritten von 10 % verkleinert und die Qualität neu gesucht, bis 2400 px lange Kante bei Qualität 75. Passt selbst das
nicht (z. B. ein ganzes Buch mit vielen Bögen als PDF), gilt die Zielgröße trotzdem: Notstufe mit Qualität bis 50 und
weiter verkleinert bis 1200 px lange Kante; erst wenn auch das nicht passt, ist das Ziel unerreichbar.
Alle Seiten eines Exports behalten gleich viele Pixel: der Maßstab gilt immer für den ganzen Export (PDF oder
Bildordner), nie je Seite; ein PDF hat eine Qualität für alle Seiten. PDF: die Gesamtgröße der Datei zählt, die Seiten
(und ihre Textebene) behalten ihre Größe in Punkten, nur das eingebettete Bild wird ersetzt.
"""
import io
import threading

import pymupdf
from PIL import Image, ImageFile

_MAXBLOCK_SPERRE = threading.Lock()

GROESSEN = ("digital", "druck")
MODI = GROESSEN
STANDARD_GROESSE = "digital"
STANDARD_ZIEL_MB = 10.0
DRUCK_MIN_PIXEL = 6000      # Druck / Archiv: ~300 dpi je A4-Seite (Repro), ~226 dpi (Haptisch)
# Stufe -> (Qualität oder None = JPEG-Qualität der Einstellungen, Unterabtastung (PIL: 0 = 4:4:4, 2 = 4:2:0), lange Kante max.)
STUFEN = {
    "digital": (85, 0, None),
    "druck": (None, 0, None),
    "druck_verlustfrei": (None, 0, None),
    "standard": (85, 0, None),              # alter Merker-Wert -> wie digital
    "klein": (80, 2, 2400),                 # alter Wert für direkte Aufrufer/Tests
}
Q_MIN, Q_MAX = 75, 95       # Zielgröße: darunter zeigen sich Blockartefakte und treppige Schrift
Q_444 = 85                  # ab dieser Qualität ohne Farbunterabtastung (4:4:4), darunter 4:2:0
MIN_KANTE = 2400            # Zielgröße verkleinert nie unter diese lange Kante
Q_NOT = 50                  # Notstufe: so tief sinkt die Qualität, wenn Q_MIN bei MIN_KANTE nicht passt
NOT_KANTE = 1200            # Notstufe: so weit wird danach höchstens verkleinert (Zielgröße geht vor Bildqualität)
SCHRITT = 0.10              # Verkleinerung je Stufe (90 %, 80 % …), wenn Qualität 75 noch zu groß ist
MB = 1_000_000           # wie der Finder: 1 MB = 1000 × 1000 Byte
BPP_VORSCHLAG = 0.8     # Bits je Pixel eines Renders als JPEG mit Qualität 90 (4:4:4); Referenz-Renders: 0,6–0,8
PDF_RESERVE = 0.95      # PDF: Seiten, Schriften und Textebene brauchen etwas von der Zielgröße
VORSCHLAG_RASTER = 100  # vorgeschlagene lange Kante auf volle 100 px abgerundet
VORSCHLAG_AB = 0.9      # erst vorschlagen, wenn er höchstens 90 % der eingestellten Kante hat (spart ≥ 19 % Zeit)


def normalisiere_groesse(groesse):
    """Bildet alte gemerkte Stufen („standard“, „klein“) sauber auf die aktuellen Modi ab."""
    if groesse in ("digital", "ziel", "druck", "druck_verlustfrei"):
        return groesse
    return STANDARD_GROESSE


def effektive_pixel(px_basis, groesse, auto_pixel=True):
    """Effektive lange Kante in Pixeln für einen Export-Modus (Druck hebt mindestens auf ``DRUCK_MIN_PIXEL`` an)."""
    px = int(px_basis)
    if groesse in ("druck", "druck_verlustfrei"):
        return max(px, DRUCK_MIN_PIXEL)
    return px


def seiten_dpi(seite_w_mm, px, buch_anteil=0.82):
    """Effektive Auflösung (dpi) einer einzelnen Buchseite im aufgeschlagenen Bogen (2 × Seitenbreite im Bild)."""
    if not seite_w_mm or seite_w_mm <= 0 or not px or px <= 0 or not buch_anteil or buch_anteil <= 0:
        return None
    buch_px = float(px) * float(buch_anteil)
    return round(buch_px / (2.0 * float(seite_w_mm) / 25.4))


def vorschlag_pixel(px, ziel_mb, bilder=1, verhaeltnis=1.5, pdf=False):
    """Lange Kante für einen Render, dessen Export auf ``ziel_mb`` begrenzt ist: so viele Pixel, wie bei Qualität ~90
    in die Zielgröße passen (``bilder``: Bilder, die sich die Zielgröße teilen, z. B. alle Bögen einer PDF). Mehr Pixel
    würde die Kodierung ohnehin verkleinern oder stärker komprimieren; weniger Pixel sparen Renderzeit. Nie unter
    ``MIN_KANTE`` (darunter verkleinert auch die Kodierung nicht). None, wenn sich ein Vorschlag nicht lohnt
    (höchstens 10 % unter ``px``) oder die Angaben fehlen. ``verhaeltnis``: lange / kurze Kante des Bilds."""
    if not px or not ziel_mb or ziel_mb <= 0 or not verhaeltnis or verhaeltnis <= 0:
        return None
    px = int(px)
    budget = float(ziel_mb) * MB * (PDF_RESERVE if pdf else 1.0) / max(1, int(bilder or 1))
    flaeche = budget * 8 / BPP_VORSCHLAG                       # Pixel (Breite × Höhe), die bei Qualität ~90 passen
    v = max(float(verhaeltnis), 1.0 / float(verhaeltnis))
    kante = max(MIN_KANTE, int((flaeche * v) ** 0.5) // VORSCHLAG_RASTER * VORSCHLAG_RASTER)
    return kante if kante <= px * VORSCHLAG_AB else None


def zeitersparnis(px, kante):
    """Ungefähr gesparter Anteil der Renderzeit (0..1), wenn mit ``kante`` statt ``px`` gerendert wird (Zeit ~ Pixelzahl)."""
    if not px or not kante or kante >= px:
        return 0.0
    return 1.0 - (float(kante) / float(px)) ** 2


def optionen(groesse, ziel_mb=None, druck_qualitaet=92):
    """Render-Optionen eines Modus („digital“, „ziel“, „druck“, „druck_verlustfrei“; alte Stufen kompatibel)."""
    if groesse == "ziel":
        return dict(jpeg_quality=Q_MAX, jpeg_subsampling=0, lange_kante_max=None,
                    ziel_mb=float(ziel_mb or STANDARD_ZIEL_MB), pdf_verlustfrei=False, min_pixel=None,
                    webp_quality=88, webp_lossless=False, avif_quality=80)
    if groesse == "druck_verlustfrei":
        return dict(jpeg_quality=int(druck_qualitaet), jpeg_subsampling=0, lange_kante_max=None,
                    ziel_mb=None, pdf_verlustfrei=True, min_pixel=DRUCK_MIN_PIXEL,
                    webp_quality=100, webp_lossless=True, avif_quality=95)
    if groesse == "druck":
        return dict(jpeg_quality=int(druck_qualitaet), jpeg_subsampling=0, lange_kante_max=None,
                    ziel_mb=None, pdf_verlustfrei=False, min_pixel=DRUCK_MIN_PIXEL,
                    webp_quality=95, webp_lossless=False, avif_quality=90)
    if groesse == "klein":
        return dict(jpeg_quality=80, jpeg_subsampling=2, lange_kante_max=2400,
                    ziel_mb=None, pdf_verlustfrei=False, min_pixel=None,
                    webp_quality=80, webp_lossless=False, avif_quality=72)
    q, sub, kante = STUFEN.get(groesse, STUFEN[STANDARD_GROESSE])
    return dict(jpeg_quality=q or int(druck_qualitaet), jpeg_subsampling=sub, lange_kante_max=kante,
                ziel_mb=None, pdf_verlustfrei=False, min_pixel=None,
                webp_quality=88, webp_lossless=False, avif_quality=80)


def mb_text(n_bytes):
    """„10 MB“, „1,4 MB“."""
    return f"{n_bytes / MB:.1f}".removesuffix(".0").replace(".", ",") + " MB"


def unterabtastung(q):
    """Zielgröße: 4:4:4 (0) ab Qualität 85, darunter 4:2:0 (2)."""
    return 0 if q >= Q_444 else 2


def verkleinert(im, kante):
    """Bild mit langer Kante höchstens ``kante`` (None: unverändert); nie vergrößert."""
    if not kante or max(im.size) <= kante:
        return im
    f = kante / max(im.size)
    return im.resize((max(1, round(im.width * f)), max(1, round(im.height * f))), Image.LANCZOS)


def webp_bytes(im, quality=88, lossless=False):
    """RGB/RGBA-Bild als WebP-Bytes (``lossless=True`` verlustfrei, bei RGBA mit ``exact=True``)."""
    bild = im.convert("RGBA") if "A" in im.getbands() else im.convert("RGB")
    buf = io.BytesIO()
    if lossless:
        bild.save(buf, "WEBP", lossless=True, quality=100, method=4, exact=bild.mode == "RGBA")
    else:
        bild.save(buf, "WEBP", quality=int(quality), method=4)
    return buf.getvalue()


def avif_bytes(im, quality=80, speed=6):
    """RGB/RGBA-Bild als AVIF-Bytes."""
    bild = im.convert("RGBA") if "A" in im.getbands() else im.convert("RGB")
    buf = io.BytesIO()
    bild.save(buf, "AVIF", quality=int(quality), speed=int(speed))
    return buf.getvalue()


def jpeg_bytes(im, quality=95, subsampling=0, kante=None):
    """RGB-Bild als JPEG-Bytes (``kante``: lange Kante höchstens); mit optimierten Huffman-Tabellen (kleiner, verlustfrei)."""
    rgb = verkleinert(im.convert("RGB"), kante)
    opts = dict(quality=int(quality), subsampling=subsampling, optimize=True)
    buf = io.BytesIO()
    try:
        rgb.save(buf, "JPEG", **opts)
        return buf.getvalue()
    except OSError:
        # Pillow reserviert bei optimize=True für q=90..94 nur W×H Byte; detailreiche 4:4:4-Bilder überschreiten das
        # („Suspension not allowed here“). Kurzzeitig größerer MAXBLOCK rettet optimize=True ohne dauerhaften RAM-Bedarf.
        buf = io.BytesIO()
        with _MAXBLOCK_SPERRE:
            alt = ImageFile.MAXBLOCK
            ImageFile.MAXBLOCK = max(alt, rgb.width * rgb.height * 4)
            try:
                rgb.save(buf, "JPEG", **opts)
            finally:
                ImageFile.MAXBLOCK = alt
        return buf.getvalue()


def skaliert(im, faktor):
    """Bild mit ``faktor`` (≤ 1) verkleinert. Gleich große Bilder ergeben bei gleichem Faktor gleich große Ergebnisse."""
    if faktor >= 1:
        return im
    return im.resize((max(1, round(im.width * faktor)), max(1, round(im.height * faktor))), Image.LANCZOS)


def _faktoren(lange, min_kante=MIN_KANTE, start=1.0):
    """Gemeinsame Maßstäbe ``start``, −10 %, −20 % … bis die längste Kante ``min_kante`` erreicht (nie darunter, nie
    vergrößert)."""
    faktoren = [start]
    while lange * faktoren[-1] > min_kante + 0.5:
        faktoren.append(max(min_kante / lange, round(faktoren[-1] - SCHRITT, 6)))
    return faktoren


def _gemeinsamer_faktor(passt, lange, pruefen=None):
    """Gemeinsamer Maßstab und untere Qualität: ``passt(faktor, q)`` gilt, wenn alles bei Qualität ``q`` ins Ziel passt.
    Erst der größte Maßstab bis ``MIN_KANTE`` mit ``Q_MIN``; passt keiner, die Notstufe: ``Q_NOT`` beim kleinsten
    Maßstab, dann weiter verkleinert bis ``NOT_KANTE``. Liefert (faktor, q_unten, True); sonst (kleinster, Q_NOT, False)."""
    for f in _faktoren(lange):
        if pruefen:
            pruefen()
        if passt(f, Q_MIN):
            return f, Q_MIN, True
    for f in _faktoren(lange, NOT_KANTE, start=f):        # Notstufe: erst Qualität unter 75, dann unter 2400 px
        if pruefen:
            pruefen()
        if passt(f, Q_NOT):
            return f, Q_NOT, True
    return f, Q_NOT, False


def _beste_qualitaet(kodieren, ziel_bytes, pruefen=None, min_daten=None, q_unten=Q_MIN):
    """Höchste Qualität (``q_unten``–95) mit ``len(kodieren(q)) <= ziel_bytes``: (bytes, True); passt nicht einmal
    ``q_unten``: (bytes bei ``q_unten``, False). ``kodieren(q)`` wählt die Unterabtastung selbst (``unterabtastung``).
    ``min_daten``: bereits berechnete Bytes für ``q_unten`` (spart einen kompletten Durchlauf)."""
    daten = kodieren(q_unten) if min_daten is None else min_daten
    if len(daten) > ziel_bytes:
        return daten, False
    lo, hi = q_unten + 1, Q_MAX
    while lo <= hi:
        if pruefen:
            pruefen()
        mitte = (lo + hi) // 2
        d = kodieren(mitte)
        if len(d) <= ziel_bytes:
            daten, lo = d, mitte + 1
        else:
            hi = mitte - 1
    return daten, True


def _rgb(quelle):
    if isinstance(quelle, Image.Image):
        return quelle.convert("RGB")
    with Image.open(quelle) as im:
        return im.convert("RGB")


def jpegs_auf_ziel(quellen, ziele, ziel_mb, pruefen=None):
    """Bilder (PIL oder Pfade, z. B. PNG-Vorlagen) als JPEG nach ``ziele``, jedes höchstens ``ziel_mb`` groß.
    Alle Bilder bekommen denselben Maßstab (gleich große Vorlagen bleiben gleich groß): volle Pixel, wenn jedes Bild
    mit Qualität 75 passt, sonst der größte passende Schritt (Notstufe siehe ``_gemeinsamer_faktor``); die Qualität
    sucht dann jedes Bild für sich (je Bild hat sein eigenes Ziel). Liefert ``erreicht`` (alle unter dem Ziel)."""
    # Hinweis: lädt die Vorlagen je Suchschritt neu (wenig Speicher statt alle Bilder gleichzeitig im RAM)
    if len(quellen) != len(ziele):
        raise ValueError("quellen und ziele müssen gleich lang sein.")
    if ziel_mb is None or ziel_mb <= 0:
        raise ValueError("ziel_mb muss größer als 0 sein.")
    if not quellen:
        return True
    ziel_bytes = ziel_mb * MB
    lange = 0
    for q in quellen:
        if isinstance(q, Image.Image):
            lange = max(lange, *q.size)
        else:
            with Image.open(q) as im:
                lange = max(lange, *im.size)
    faktor, q_unten, erreicht = _gemeinsamer_faktor(
        lambda f, qual: all(len(jpeg_bytes(skaliert(_rgb(q), f), qual, unterabtastung(qual))) <= ziel_bytes
                            for q in quellen),
        lange, pruefen)
    fertig = []                                    # erst alles kodieren, dann schreiben: ein Abbruch hinterlässt nichts
    for q in quellen:
        im = skaliert(_rgb(q), faktor)
        fertig.append(_beste_qualitaet(lambda qual: jpeg_bytes(im, qual, unterabtastung(qual)), ziel_bytes, pruefen,
                                       q_unten=q_unten)[0])
    for daten, ziel in zip(fertig, ziele):
        with open(ziel, "wb") as f:
            f.write(daten)
    return erreicht


def jpeg_auf_ziel(im, ziel, ziel_mb, pruefen=None):
    """Ein Bild als JPEG nach ``ziel``, höchstens ``ziel_mb`` groß, wenn erreichbar. Liefert ``erreicht``."""
    return jpegs_auf_ziel([im], [ziel], ziel_mb, pruefen)


def _seitenbilder(doc):
    """(Seite, xref) der eingebetteten Bilder."""
    return [(page, xref) for page in doc for xref in dict.fromkeys(i[0] for i in page.get_images(full=True))]


def _pil(doc, xref):
    pix = pymupdf.Pixmap(doc, xref)
    if pix.n - pix.alpha != 3:
        pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
    if pix.alpha:
        pix = pymupdf.Pixmap(pix, 0)
    return Image.frombytes("RGB", (pix.width, pix.height), pix.samples)


def pdf_kodieren(teile, q, faktor=1.0):
    """Ein PDF aus den Teil-PDFs (Bilder verlustfrei eingebettet), jedes Seitenbild als JPEG mit derselben Qualität ``q``
    und demselben Maßstab ``faktor``. Seitengröße und Textebene bleiben: ``replace_image`` behält das Platzierungsrechteck."""
    # Hinweis: dekodiert die Seitenbilder bei jedem Suchschritt neu (wenig Speicher, ~0,1 s je Seite und Schritt)
    with pymupdf.open() as aus:
        for pfad in teile:
            with pymupdf.open(pfad) as d:
                for page, xref in _seitenbilder(d):
                    page.replace_image(xref, stream=jpeg_bytes(skaliert(_pil(d, xref), faktor), q, unterabtastung(q)))
                aus.insert_pdf(d)
        return aus.tobytes(garbage=4, deflate=True)     # 4: gleiche Schriften der Seiten nur einmal (spart je Seite ~40 KB)


def pdf_auf_ziel(teile, ziel, ziel_mb, pruefen=None):
    """Teil-PDFs zu einem PDF höchstens ``ziel_mb`` groß (gesamte Datei), wenn erreichbar. Ein Maßstab für alle Seiten
    (volle Pixel, wenn das PDF mit Qualität 75 passt, sonst der größte passende Schritt, notfalls die Notstufe aus
    ``_gemeinsamer_faktor``), dann die höchste passende Qualität, gleich für alle Seiten. Unerreichbar: Qualität
    ``Q_NOT`` bei ``NOT_KANTE``. Liefert ``erreicht``."""
    if not teile:
        raise ValueError("teile darf nicht leer sein.")
    if ziel_mb is None or ziel_mb <= 0:
        raise ValueError("ziel_mb muss größer als 0 sein.")
    ziel_bytes = ziel_mb * MB
    lange = 0
    for pfad in teile:
        with pymupdf.open(pfad) as d:
            lange = max([lange] + [max(i[2], i[3]) for page in d for i in page.get_images(full=True)])
    letzte_min = [None]

    def passt(f, q):
        letzte_min[0] = pdf_kodieren(teile, q, f)
        return len(letzte_min[0]) <= ziel_bytes

    faktor, q_unten, erreicht = _gemeinsamer_faktor(passt, lange or MIN_KANTE, pruefen)
    if erreicht:
        daten, _ok = _beste_qualitaet(lambda q: pdf_kodieren(teile, q, faktor), ziel_bytes, pruefen,
                                      min_daten=letzte_min[0], q_unten=q_unten)
    else:
        daten = letzte_min[0]
    with open(ziel, "wb") as f:
        f.write(daten)
    return erreicht
