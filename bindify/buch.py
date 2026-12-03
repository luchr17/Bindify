"""Book: zerlegt ein PDF in Buchseiten und fasst sie zu aufgeschlagenen Bögen zusammen (thread-sicher, mit close()).

Statt eines PDFs geht auch eine Bildfolge (PNG, JPEG, TIFF): ``quellen()`` macht aus gewählten Dateien Buchquellen.
Eine Bildfolge ist EINE Zeichenkette (Pfade mit Zeilenumbruch verbunden), damit Oberfläche, Anordnung und Verlauf sie
wie einen PDF-Pfad weiterreichen; ``Book`` baut daraus ein PDF im Speicher, der Rest bleibt PDF-basiert.
"""
import os
import re
import threading

import pymupdf
import io

from PIL import Image

from bindify.konstanten import MM_PER_PT
from buchgeometrie import GRAMMATUR_STANDARD, buchdicke_mm
from textebene import seitenbox

BILD_ENDUNGEN = (".png", ".jpg", ".jpeg", ".tif", ".tiff")
TRENNER = "\n"                     # verbindet die Bildpfade einer Bildfolge zu einer Quelle
STANDARD_DPI = 300                 # Bilder ohne (brauchbare) Auflösungsangabe


def _natuerlich(pfad):
    """Sortierschlüssel nach Dateiname, Zahlen als Zahlen: „2.png“ vor „10.png“."""
    return [(0, int(t), "") if t.isdigit() else (1, 0, t) for t in re.split(r"(\d+)", os.path.basename(pfad).lower())]


def quellen(pfade):
    """Gewählte oder abgelegte Dateien -> Buchquellen: jedes PDF eine Quelle, alle Bilder zusammen EINE (eine Seite je
    Bild, natürlich nach Dateinamen sortiert). ``ValueError`` mit deutscher Meldung bei unbekannten Dateien oder
    PDFs und Bildern gemischt."""
    pfade = [str(p) for p in pfade]
    for p in pfade:
        if not p.lower().endswith((".pdf",) + BILD_ENDUNGEN):
            raise ValueError(f"„{os.path.basename(p)}“ lässt sich nicht öffnen: nur PDF oder Bilder (PNG, JPEG, TIFF).")
    bilder = [p for p in pfade if p.lower().endswith(BILD_ENDUNGEN)]
    if not bilder:
        return pfade
    if len(bilder) != len(pfade):
        raise ValueError("PDF und Bilder lassen sich nicht zusammen öffnen: bitte nur PDFs oder nur Bilder wählen.")
    return [TRENNER.join(sorted(bilder, key=_natuerlich))]


def quelle_pfade(quelle):
    """Einzelne Dateipfade einer Quelle (ein PDF oder die Bilder einer Bildfolge)."""
    return str(quelle).split(TRENNER)


def quelle_vorhanden(quelle):
    return all(os.path.isfile(p) for p in quelle_pfade(quelle))


def quelle_name(quelle):
    """Anzeigename: Dateiname, bei einer Bildfolge mit der Zahl der Bilder."""
    pfade = quelle_pfade(quelle)
    name = os.path.basename(pfade[0])
    return name if len(pfade) == 1 else f"{name} … ({len(pfade)} Bilder)"


def _dpi(info):
    """(x, y)-Auflösung aus ``Image.info["dpi"]``; fehlt sie oder ist unbrauchbar (0, 1 = nur Seitenverhältnis,
    unendlich, keine Zahl), 300 dpi für beide Achsen."""
    werte = info if isinstance(info, (tuple, list)) else (info, info)
    try:
        x, y = (float(w) for w in werte[:2]) if len(werte) >= 2 else (float(werte[0]),) * 2
    except (TypeError, ValueError, IndexError):
        return STANDARD_DPI, STANDARD_DPI
    if not all(10 <= w < 1e6 for w in (x, y)):           # auch NaN und unendlich
        return STANDARD_DPI, STANDARD_DPI
    return x, y


_AUSRICHTUNG = {2: Image.Transpose.FLIP_LEFT_RIGHT, 3: Image.Transpose.ROTATE_180, 4: Image.Transpose.FLIP_TOP_BOTTOM,
                5: Image.Transpose.TRANSPOSE, 6: Image.Transpose.ROTATE_270, 7: Image.Transpose.TRANSVERSE,
                8: Image.Transpose.ROTATE_90}       # EXIF-Ausrichtung -> Drehung (wie ImageOps.exif_transpose)


def _bilder_als_pdf(pfade):
    """Ein PDF im Speicher, eine Seite je Bild; Seitengröße = Pixel / dpi. Die EXIF-Ausrichtung (Handyfotos) gilt:
    MuPDF beachtet sie nicht, gedrehte Bilder gehen deshalb aufgerichtet ins PDF (JPEG als JPEG, sonst PNG)."""
    doc = pymupdf.open()
    try:
        for p in pfade:
            name = os.path.basename(p)
            if not os.path.isfile(p):
                raise ValueError(f"„{name}“ nicht gefunden.")
            try:
                with Image.open(p) as bild:
                    dpi_x, dpi_y = _dpi(bild.info.get("dpi"))
                    ausrichtung = bild.getexif().get(0x0112, 1)
                    daten = None
                    if ausrichtung in _AUSRICHTUNG:        # selbst drehen: Pillow verwirft das TIFF-Tag beim Laden
                        aufrecht = bild.transpose(_AUSRICHTUNG[ausrichtung])
                        if ausrichtung >= 5:                   # 90°-Drehung: Achsen tauschen
                            dpi_x, dpi_y = dpi_y, dpi_x
                        puffer = io.BytesIO()
                        if bild.format == "JPEG":               # JPEG bleibt JPEG: klein, auch CMYK
                            aufrecht.save(puffer, "JPEG", quality=95, subsampling=0)
                        else:
                            if aufrecht.mode not in ("1", "L", "LA", "P", "RGB", "RGBA"):   # z. B. CMYK-TIFF
                                aufrecht = aufrecht.convert("RGBA" if "A" in aufrecht.getbands() else "RGB")
                            aufrecht.save(puffer, "PNG")
                        daten = puffer.getvalue()
                        w, h = aufrecht.size
                    else:
                        w, h = bild.size
                seite = doc.new_page(width=w / dpi_x * 72, height=h / dpi_y * 72)
                if daten is None:
                    seite.insert_image(seite.rect, filename=p, keep_proportion=False)   # dpi je Achse
                else:
                    seite.insert_image(seite.rect, stream=daten, keep_proportion=False)
            except Exception as e:
                raise ValueError(f"„{name}“ ist kein lesbares Bild ({e.__class__.__name__}).") from None
    except BaseException:
        doc.close()
        raise
    return doc


class Book:
    """Zerlegt ein PDF in Buchseiten und fasst sie zu aufgeschlagenen Bögen zusammen.

    Das Dokument darf von mehreren Threads benutzt werden (Miniaturen der Oberfläche, Render-Thread): jeder Zugriff
    geschieht unter ``sperre`` (MuPDF ist nicht thread-sicher). ``close()`` bzw. ``with Book(pfad) as b:`` gibt die
    Datei frei (wichtig unter Windows). Ungültige PDFs werfen ``ValueError`` mit deutscher Meldung.
    ``path`` darf auch eine Bildfolge sein (siehe ``quellen``)."""

    def __init__(self, path):
        self.sperre = threading.RLock()
        self.path = path
        name = quelle_name(path)
        pfade = quelle_pfade(path)
        self.bildfolge = any(p.lower().endswith(BILD_ENDUNGEN) for p in pfade)
        if self.bildfolge:
            quellen(pfade)                                 # Gemisch oder Fremdes: klare Meldung
            self.doc = _bilder_als_pdf(pfade)
        else:
            self.doc = self._pdf_oeffnen(path, name)
        try:
            self._einlesen(name)
        except BaseException:
            self.doc.close()
            raise

    @staticmethod
    def _pdf_oeffnen(path, name):
        try:
            return pymupdf.open(path)
        except Exception as e:
            if not os.path.exists(path):
                raise ValueError(f"„{name}“ nicht gefunden.") from None
            raise ValueError(f"„{name}“ ist keine lesbare PDF-Datei ({e.__class__.__name__}).") from None

    def _einlesen(self, name):
        doc = self.doc
        if not doc.is_pdf:
            raise ValueError(f"„{name}“ ist kein PDF.")
        if doc.needs_pass:
            raise ValueError(f"„{name}“ ist passwortgeschützt. Bitte erst das Kennwort entfernen.")
        if len(doc) == 0:
            raise ValueError(f"„{name}“ enthält keine Seiten.")
        # Buchseite = (PDF-Seite, Hälfte): None = ganze Seite, 0/1 = linke/rechte Hälfte
        self.pages = []
        boxen = []
        for i, page in enumerate(doc):
            box = seitenbox(page)       # gedrehter Seitenraum: ein um 90° gedrehtes Hochformat ist ein Druckbogen
            if not (box.width > 0 and box.height > 0):
                raise ValueError(f"„{name}“: Seite {i + 1} hat keine gültige Größe (Beschnittrahmen leer).")
            boxen.append(box)
            if box.width > box.height * 1.15 and not self.bildfolge:  # Querformat = Druckbogen (ein Bild bleibt eine Seite)
                self.pages += [(i, 0), (i, 1)]
            else:
                self.pages.append((i, None))
        # Erste Buchseite liegt rechts (Titel). Beginnt das PDF mit einem Druckbogen,
        # ist dessen linke Hälfte bereits eine linke Seite.
        first_is_spread = self.pages[0][1] == 0
        seq = self.pages if first_is_spread else [None] + self.pages
        if len(seq) % 2:
            seq = seq + [None]
        self.spreads = [(seq[k], seq[k + 1]) for k in range(0, len(seq), 2)]
        mitte = self.pages[len(self.pages) // 2]
        ref = boxen[mitte[0]]
        halves = 2 if mitte[1] is not None else 1
        self.page_w_mm = ref.width / halves * MM_PER_PT
        self.page_h_mm = ref.height * MM_PER_PT
        self.thickness_mm = buchdicke_mm(len(self.pages), GRAMMATUR_STANDARD)

    def close(self):
        """Dokument freigeben (mehrfach aufrufbar). Danach liefert ``page_image`` für PDF-Seiten einen Fehler."""
        with self.sperre:
            if not self.doc.is_closed:
                self.doc.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def page_image(self, entry, dpi):
        if entry is None:
            w = round(self.page_w_mm / 25.4 * dpi)
            h = round(self.page_h_mm / 25.4 * dpi)
            return Image.new("RGB", (w, h), "white")
        index, half = entry
        with self.sperre:
            page = self.doc[index]
            clip = seitenbox(page)          # get_pixmap-Clip liegt im gedrehten Raum, die Trimbox im unrotierten
            if half is not None:
                mid = (clip.x0 + clip.x1) / 2
                clip = pymupdf.Rect(clip.x0, clip.y0, mid, clip.y1) if half == 0 \
                    else pymupdf.Rect(mid, clip.y0, clip.x1, clip.y1)
            pix = page.get_pixmap(dpi=dpi, clip=clip, alpha=False)
            return Image.frombytes("RGB", (pix.width, pix.height), pix.samples)

    def spread_images(self, idx, dpi):
        left, right = self.spreads[idx]
        return self.page_image(left, dpi), self.page_image(right, dpi)

    def turn_images(self, idx, side, dpi):
        """Seitenbilder für ein umblätterndes Blatt (side: "none"/"right"/"left").

        "right": rechtes Blatt wandert nach links; "left": linkes Blatt nach rechts.
        Fehlt der Nachbarbogen (Buchanfang/-ende), ist die Seite weiß.
        """
        def entry(i, k):
            return self.spreads[i][k] if 0 <= i < len(self.spreads) else None

        def img(i, k):
            return self.page_image(entry(i, k), dpi)

        if side == "right":
            return dict(left=img(idx, 0), turn_front=img(idx, 1), turn_back=img(idx + 1, 0),
                        right=img(idx + 1, 1))
        if side == "left":
            return dict(right=img(idx, 1), turn_front=img(idx, 0), turn_back=img(idx - 1, 1),
                        left=img(idx - 1, 0))
        return dict(left=img(idx, 0), right=img(idx, 1))

    def cover_images(self, dpi):
        """(Rückseite, Titel) des Einbands: erste und letzte Buchseite."""
        return self.page_image(self.pages[-1], dpi), self.page_image(self.pages[0], dpi)

    def label(self, idx):
        def number(entry):
            return str(self.pages.index(entry) + 1) if entry else "–"
        left, right = self.spreads[idx]
        return f"S. {number(left)} | {number(right)}"

    def ratio(self, idx):
        """Anteil des Buchblocks, der bei diesem Bogen links liegt."""
        n = len(self.spreads)
        return min(0.94, max(0.06, idx / max(1, n - 1)))
