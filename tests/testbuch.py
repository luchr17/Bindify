"""Erzeugt ein Test-PDF per PyMuPDF (keine privaten Daten): 24 Einzelseiten A5 hoch oder dasselbe als Druckbogen-PDF.

Inhalt je Seite: Kopfzeile mit Seitenzahl, Überschrift, Fließtext, ein großes Suchwort "Testwort07", dazu
Graustufen-Keil (jede 3. Seite), Farbfläche (jede 4.), Liniengrafik (jede 5.). Seite 1 ist der Titel, Seite 24 die Rückseite."""
import math

import pymupdf

SEITEN = 24
BREITE, HOEHE = 148 / 25.4 * 72, 210 / 25.4 * 72      # A5 hoch in Punkt
WOERTER = ("Papier Falz Lage Faden Licht Schatten Fläche Kante Bogen Rücken Muster Druck Bild Raum Linie Ton "
           "Fläche Struktur Material Blatt Wölbung Heftung Schnitt Karton").split()


def _text(seite):
    return " ".join(WOERTER[(seite * 7 + k * 3) % len(WOERTER)] for k in range(70))


def _wellen(p, y0, y1, n=18, amp=14.0, x0=40.0, x1=None):
    x1 = x1 or BREITE - 40
    for k in range(n):
        y = y0 + (y1 - y0) * k / (n - 1)
        pts = [(x0 + (x1 - x0) * s / 60, y + amp * math.sin(s / 60 * 6.28 * 1.5 + k * 0.25)) for s in range(61)]
        p.draw_polyline(pts, color=(0.1, 0.1, 0.1), width=0.6)


def _seite(doc, n):
    p = doc.new_page(width=BREITE, height=HOEHE)
    if n == 1:
        p.insert_text((40, 150), "Testbuch", fontsize=40, fontname="hebo")
        p.insert_text((40, 180), "Beispielseiten für die Entwicklung", fontsize=11)
        _wellen(p, 260, 420, n=22, amp=18)
        return p
    if n == SEITEN:
        p.insert_text((40, 120), "Rückseite", fontsize=24, fontname="hebo")
        _wellen(p, 200, 330, n=12, amp=10)
        return p
    p.insert_text((40, 36), f"{n}", fontsize=9)
    p.insert_text((BREITE - 130, 36), "Testbuch", fontsize=8)
    p.draw_line((40, 44), (BREITE - 40, 44), width=0.4)
    p.insert_text((40, 80), f"Kapitel {n}", fontsize=16, fontname="hebo")
    p.insert_textbox(pymupdf.Rect(40, 96, BREITE - 40, 250), _text(n), fontsize=8.5)
    p.insert_text((40, 292), f"Testwort{n:02d}", fontsize=30, fontname="hebo")
    if n % 3 == 0:                                                  # Graustufen-Keil
        for k in range(10):
            v = k / 9
            p.draw_rect(pymupdf.Rect(40 + k * 33, 330, 73 + k * 33, 380), color=None, fill=(v, v, v))
    if n % 4 == 0:                                                  # Farbflächen
        for k, c in enumerate(((0.8, 0.2, 0.2), (0.2, 0.55, 0.3), (0.25, 0.35, 0.8))):
            p.draw_rect(pymupdf.Rect(40 + k * 112, 400, 140 + k * 112, 470), color=None, fill=c)
    if n % 5 == 0:
        _wellen(p, 490, 560, n=10, amp=8)
    return p


def erzeuge_testbuch(pfad):
    doc = pymupdf.open()
    for n in range(1, SEITEN + 1):
        _seite(doc, n)
    doc.save(str(pfad))
    doc.close()
    return str(pfad)


def erzeuge_druckbogen(pfad):
    """Dasselbe Buch als Druckbogen: je PDF-Seite zwei Buchseiten (Querformat); erste Hälfte leer, damit Titel rechts liegt."""
    einzel = pymupdf.open()
    for n in range(1, SEITEN + 1):
        _seite(einzel, n)
    doc = pymupdf.open()
    seq = [None] + list(range(SEITEN))
    if len(seq) % 2:
        seq.append(None)
    for k in range(0, len(seq), 2):
        p = doc.new_page(width=2 * BREITE, height=HOEHE)
        for h, idx in enumerate(seq[k:k + 2]):
            if idx is not None:
                p.show_pdf_page(pymupdf.Rect(h * BREITE, 0, (h + 1) * BREITE, HOEHE), einzel, idx)
    doc.save(str(pfad))
    doc.close()
    einzel.close()
    return str(pfad)
