"""Unsichtbare, wortweise verzerrte Textebene über einem gerenderten Seitenbild (PDF-Export).

Reine Host-Logik ohne Blender: Die Szene schreibt ein 41 × 41-Gitter (u, v, x, y, sichtbar) je Seite,
hier werden die Wörter des Original-PDFs darüber gelegt."""
import io
import math

import pymupdf
from PIL import Image

from bindify.kodierung import jpeg_bytes


def seitenbox(page):
    """Trimbox der Seite im gedrehten Seitenraum (wie ``get_pixmap``-Clip und Anzeige), normalisiert."""
    box = pymupdf.Rect(page.trimbox) * page.rotation_matrix
    box.normalize()
    return box


def woerter(book, entry):
    """Wörter einer Buchseite als (u0, v0, u1, v1, text), auf 0..1 der (Hälfte der) Trimbox normiert.
    entry = (PDF-Seite, Hälfte|None) oder None (leere Seite). Greift unter ``book.sperre`` auf das Dokument zu
    (MuPDF ist nicht thread-sicher)."""
    if entry is None:
        return []
    with book.sperre:
        return _woerter(book.doc[entry[0]], entry[1])


def _woerter(page, half):
    # Bildpunkte (get_pixmap, clip) liegen im gedrehten Seitenraum; trimbox und get_text("words") liefern unrotierte
    # Koordinaten. Beides über rotation_matrix in den gedrehten Raum bringen, sonst sitzt der Text bei /Rotate daneben.
    rot = page.rotation_matrix
    clip = seitenbox(page)
    if clip.width <= 0 or clip.height <= 0:
        return []
    if half is not None:
        mid = (clip.x0 + clip.x1) / 2
        clip = pymupdf.Rect(clip.x0, clip.y0, mid, clip.y1) if half == 0 else pymupdf.Rect(mid, clip.y0, clip.x1, clip.y1)
    out = []
    for *box, text, _b, _l, _w in page.get_text("words"):
        wort = pymupdf.Rect(box) * rot
        wort.normalize()
        x0, y0, x1, y1 = wort
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        if not (clip.x0 <= cx <= clip.x1 and clip.y0 <= cy <= clip.y1):
            continue
        out.append(((x0 - clip.x0) / clip.width, (y0 - clip.y0) / clip.height,
                    (x1 - clip.x0) / clip.width, (y1 - clip.y0) / clip.height, text))
    return out


def abbilden(gitter, u, v, n=41):
    """Bilinear im n × n-Gitter (Zeilen = v, Spalten = u): (x, y, sichtbar). Sichtbar nur, wenn alle 4 Nachbarn es sind."""
    fu, fv = min(max(u, 0.0), 1.0) * (n - 1), min(max(v, 0.0), 1.0) * (n - 1)
    i, j = min(int(fu), n - 2), min(int(fv), n - 2)
    tu, tv = fu - i, fv - j
    p = [gitter[(j + dj) * n + (i + di)] for dj in (0, 1) for di in (0, 1)]   # 00, 10, 01, 11
    w = [(1 - tu) * (1 - tv), tu * (1 - tv), (1 - tu) * tv, tu * tv]
    x = sum(wi * pi[2] for wi, pi in zip(w, p))
    y = sum(wi * pi[3] for wi, pi in zip(w, p))
    return x, y, all(pi[4] for pi in p)


_FS = 10.0   # lokale Schriftgröße; die Matrix streckt das Wort auf seine verzerrte Fläche
_FONT = pymupdf.Font("helv")
_ASC, _HOEHE = _FONT.ascender * _FS, (_FONT.ascender - _FONT.descender) * _FS   # Grundlinie und Zeilenhöhe lokal
_MESSFLAECHE = pymupdf.Rect(0, 0, 1, 1)


def _wortbreite(text):
    """Vorschub des Worts in lokalen Einheiten, mit Ersatzschriften für Zeichen, die „helv“ nicht kennt."""
    return pymupdf.TextWriter(_MESSFLAECHE).append((0, _ASC), text, font=_FONT, fontsize=_FS)[1].x


def textebene_einfuegen(pdf_page, wort_liste, gitter, px_zu_pt, n=None):
    """Legt die Wörter als unsichtbaren Text (render_mode 3) über die Seite. Je Wort werden die Ecken oben-links,
    oben-rechts und unten-links abgebildet (unten-rechts muss ebenfalls sichtbar sein); nur dann wird das Wort affin verzerrt gesetzt.
    Der Text läuft über einen TextWriter: Er bildet Ligaturen (ﬁ), Minus (−), Umlaute, Griechisch, Kyrillisch und CJK
    mit Ersatzschriften und ToUnicode-Zuordnung ab, damit sie durchsuchbar bleiben (die Standardschrift „helv“ kann nur
    WinAnsi). n = Gitterkantenlänge (Standard: aus der Gittergröße)."""
    n = n or math.isqrt(len(gitter))
    for u0, v0, u1, v1, text in wort_liste:
        tl, tr, bl, br = (abbilden(gitter, u, v, n) for u, v in ((u0, v0), (u1, v0), (u0, v1), (u1, v1)))
        if not (tl[2] and tr[2] and bl[2] and br[2]):
            continue
        ex = ((tr[0] - tl[0]) * px_zu_pt, (tr[1] - tl[1]) * px_zu_pt)
        ey = ((bl[0] - tl[0]) * px_zu_pt, (bl[1] - tl[1]) * px_zu_pt)
        wlen = _wortbreite(text)
        if wlen <= 0:
            continue
        m = pymupdf.Matrix(ex[0] / wlen, -ex[1] / wlen, -ey[0] / _HOEHE, ey[1] / _HOEHE, 0, 0)   # morph rechnet mit y nach oben
        if abs(m.a * m.d - m.b * m.c) < 1e-6:        # singuläre Matrix (Wort zusammengedrückt): nicht darstellbar
            continue
        o = pymupdf.Point(tl[0] * px_zu_pt, tl[1] * px_zu_pt)
        tw = pymupdf.TextWriter(pdf_page.rect)
        tw.append(o + (0, _ASC), text, font=_FONT, fontsize=_FS)
        tw.write_text(pdf_page, morph=(o, m), render_mode=3)


def pdf_speichern(doc, ziel):
    """Speichert das Export-PDF. Die Ersatzschriften der Textebene werden auf die benutzten Zeichen verkleinert
    (sonst trägt jede Seite mit Nicht-Latein-Text mehrere MB); ohne fontTools bleiben sie vollständig. ``garbage=3``
    entfernt die nach dem Verkleinern unbenutzten Vollschriften wirklich aus der Datei (sonst ~16× größer)."""
    try:
        doc.subset_fonts()
    except Exception:
        pass
    doc.save(ziel, garbage=3, deflate=True)


def bild_seite_anhaengen(doc, bild_png, dpi=300, jpeg_quality=95, subsampling=0, kante=None, compress_level=1):
    """Hängt eine Seite in Bildgröße an (Punkte = px × 72 / dpi); das Bild ist als JPEG eingebettet (``subsampling``:
    0 = 4:4:4, 2 = 4:2:0; ``kante``: lange Kante des eingebetteten Bilds höchstens, die Seite behält ihre Größe).
    ``jpeg_quality=None``: verlustfrei (Flate/PNG, z. B. Druck verlustfrei oder Vorlage für ``pdf_auf_ziel``)."""
    if dpi <= 0:
        raise ValueError("dpi muss größer als 0 sein.")
    with Image.open(bild_png) as im:
        if "A" in im.getbands() or im.mode == "P":     # Transparenz auf Weiß setzen, sonst wird sie schwarz
            im = im.convert("RGBA")
            weiss = Image.new("RGB", im.size, "white")
            weiss.paste(im, mask=im.getchannel("A"))
            im = weiss
        im = im.convert("RGB")
        w, h = im.size
        if jpeg_quality is None:
            buf = io.BytesIO()
            im.save(buf, "PNG", compress_level=int(compress_level))
            daten = buf.getvalue()
        else:
            daten = jpeg_bytes(im, jpeg_quality, subsampling, kante)
    page = doc.new_page(width=w * 72 / dpi, height=h * 72 / dpi)    # Größe aus dem Render: die Textebene passt dazu
    page.insert_image(page.rect, stream=daten)
    return page


def bild_pdf_schreiben(bild_png, ziel_pdf, dpi=300, jpeg_quality=95):
    with pymupdf.open() as doc:
        bild_seite_anhaengen(doc, bild_png, dpi, jpeg_quality)
        doc.save(ziel_pdf, garbage=3, deflate=True)
