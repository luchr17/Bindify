"""Bindify-Kommandozeile: PDF-Doppelseite (oder Bildfolge) als fotorealistisches Studiofoto.

    python3 -m bindify buch.pdf --bogen 12 --hintergrund schwarz -o bild.png
    python3 -m bindify --help

Die Oberfläche ist die Qt-App: ``python3 -m bindify_qt``. Das PDF darf aus Einzelseiten, Druckbögen (Doppelseiten)
oder einer Mischung bestehen. Gerendert wird mit Blender/Cycles (blender_szene.py).

Die Kernlogik liegt in ``bindify/`` (``konstanten``, ``buch``, ``renderer``); dieses Modul ist die Befehlszeile und reicht
die frühere Schnittstelle (``Book``, ``render``, ``render_buch``, ``film_finish`` ...) weiter. Zustand (``CPU_HINWEIS``,
``_LAUFEND`` ...) gehört ``bindify.renderer``: wer ihn ersetzen will (Tests, Oberflächen), setzt ihn dort.
"""
import argparse
import os
import sys
import threading

import plattform
import pymupdf  # noqa: F401  (Tests ersetzen ``cli.pymupdf.open``)

from bindify.buch import Book
from bindify.konstanten import (ALPHA_FORMATE, ALPHA_RAUSCHEN, BG_ANZEIGE, CLI_HINTERGRUND, DEFAULTS, ENDUNG_FORMAT,  # noqa: F401
                                EXPORT_FORMATE, FILMKORN, FREISTELLER, HERE, INSERT_MM, KLAPPEN, MARGIN, MM_PER_PT,
                                PDF_DPI, PIXEL_MAX, PIXEL_MIN, QUALITY, SCENE_SCRIPT, STAND_CAM_DEFAULT,
                                STAND_LIGHTS_DEFAULT, STAND_WEISS, _ENDUNG_FORMAT, hintergrund_fuer_format,
                                transparent_hinweis)
from bindify.renderer import (AUFRAEUM_INTERVALL_S, RenderAbbruch, _AKTIVE_TMP, _LAUFEND, _LAUFEND_LOCK,  # noqa: F401
                              _alte_reste_entfernen, _alte_reste_gedrosselt, _beim_beenden_aufraeumen, _blender_laufen,
                              _cover_job, _hex_to_linear, _klappen_job, build_book_job, buch_frames, find_blender,
                              film_finish, klappen_fehler, render, render_buch, rgb_auf_weiss, run_blender)
from buchgeometrie import (COVER_DICKE_MAX, COVER_DICKE_MIN, COVER_MATERIAL_STANDARD, COVER_MATERIALIEN, COVER_MOTIVE,  # noqa: F401
                           FORMATE, GRAMMATUR_MAX, GRAMMATUR_MIN, GRAMMATUR_STANDARD, GRAUTON_STANDARD, GRAUTOENE,
                           KAMERA_PRESETS, OBERFLAECHE_STANDARD, OBERFLAECHEN, OBERFLAECHE_ALIASE, PAPIER_ALIASE, PAPIERTON_STANDARD,
                           PAPIERTOENE, aufloesung, begrenzen, buchdicke_mm, canvas_zu_grundriss, cover_dicke_mm,
                           grundriss_zu_canvas, klappen_breite, klappen_quelle, kugel_zu_welt, seitenverhaeltnis)
from textebene import seitenbox  # noqa: F401

# ------------------------------------------------------------------ CLI
# Zahl-Argumente -> Feld des Einstellungsmodells: dessen Bereich gilt auch hier (Klappenbreite/-seite prüft klappen_fehler
# gegen das Buch, der Seed ist frei)
CLI_FELD = {"pixel": "export.pixel", "jpeg_qualitaet": "export.jpeg_qualitaet", "dicke": "papier.dicke_mm",
            "woelbung": "seiten.woelbung_mm", "unregelmaessigkeit": "seiten.unregelmaessigkeit",
            "locker": "seiten.lockerheit", "falzschatten": "seiten.falzschatten", "ueberstand": "seiten.ueberstand_mm",
            "buchgroesse": "bild.buchgroesse_pct", "belichtung": "bild.belichtung", "neigung": "kamera.neigung",
            "drehung": "kamera.drehung", "blende": "kamera.blende", "lichthoehe": "licht.hoehe",
            "lichtrichtung": "licht.richtung", "aufhellung": "licht.aufhellung", "kanten": "seiten.kanten",
            "reihen": "bindung.stichreihen", "grammatur": "papier.grammatur", "cover_staerke": "cover.staerke_mm",
            "aufstellung": "seiten.aufstellung"}


def _zahlen_pruefen(p, a):
    """Zahl-Argumente im Bereich des Einstellungsmodells (NaN/unendlich nie); sonst sauberer Fehler (Exit 2)."""
    from bindify.einstellungen import FELDER
    for dest, pfad in CLI_FELD.items():
        wert, meta = getattr(a, dest), FELDER[pfad]
        if wert is None or (dest == "blende" and wert == 0):          # Blende 0 = keine Schärfentiefe
            continue
        if not meta.min <= wert <= meta.max:
            p.error(f"--{dest.replace('_', '-')}: {wert:g} liegt außerhalb von {meta.min:g}–{meta.max:g}"
                    + (f" {meta.einheit}" if meta.einheit else "") + ".")


def main():
    for strom in (sys.stdout, sys.stderr):   # Windows-Konsole (cp1252) kennt z. B. „−“ nicht: ersetzen statt abstürzen
        if hasattr(strom, "reconfigure"):
            strom.reconfigure(errors="replace")
    p = argparse.ArgumentParser(prog="python3 -m bindify", description="Bindify: PDF-Doppelseite als Studiofoto rendern",
                                epilog="Die Oberfläche startet mit: python3 -m bindify_qt")
    p.add_argument("pdf", help="PDF oder Bild (PNG, JPEG, TIFF); mehrere Bilder als ein Buch nur in der Oberfläche")
    p.add_argument("--bogen", type=int, help="Nummer des Bogens (1 = Titel; Standard 2, mit --titel außer innen 1)")
    p.add_argument("--hintergrund", choices=list(CLI_HINTERGRUND),
                   help="weiss-nahtlos: Hintergrund exakt 255 mit Schatten (für Weiß in InDesign); transparent: Alpha, PNG/TIFF/WebP/AVIF (JPEG/PDF: weiss-nahtlos)")
    p.add_argument("--qualitaet", choices=list(QUALITY), default="Hoch", help="Render-Güte (Samples)")
    p.add_argument("--pixel", type=int, help=f"lange Bildkante in px ({PIXEL_MIN}–{PIXEL_MAX}, Standard je nach Güte)")
    p.add_argument("--jpeg-qualitaet", type=int, default=95, help="60–100 (nur .jpg)")
    p.add_argument("--dicke", type=float, help="Buchdicke in mm (Standard: aus Seitenzahl)")
    p.add_argument("--woelbung", type=float, help="Seitenwölbung in mm")
    p.add_argument("--unregelmaessigkeit", type=float)
    p.add_argument("--locker", type=float, help="0–2: wie locker die obersten Blätter liegen")
    p.add_argument("--falzschatten", type=float, help="0–2, Standard 1")
    p.add_argument("--ueberstand", type=float, help="Deckel-Überstand in mm")
    p.add_argument("--buchgroesse", type=float, help="Breite des Buchs in Prozent der Bildbreite (Standard 82)")
    p.add_argument("--belichtung", type=float, help="Belichtungskorrektur in Blenden")
    p.add_argument("--seed", type=int)
    p.add_argument("--look", choices=["repro", "haptisch"])
    p.add_argument("--filmkorn", choices=list(FILMKORN), help="Filmkorn: auto (Repro aus, Haptisch dezent), aus, dezent, stark")
    p.add_argument("--ansicht", choices=list(KAMERA_PRESETS), help="Kamera-Voreinstellung (haptisch)")
    p.add_argument("--neigung", type=float, help="Kameraneigung 20–90 (90 = senkrecht)")
    p.add_argument("--drehung", type=float, help="Blickrichtung −180–180")
    p.add_argument("--blende", type=float, help="Blende, z. B. 8; 0 = keine Schärfentiefe")
    p.add_argument("--lichtseite", choices=["links", "rechts"])
    p.add_argument("--lichthoehe", type=float, help="8–70 Grad")
    p.add_argument("--lichtrichtung", type=float, help="−90–90 Grad: 0 = seitlich, + = von hinten (Standard 15)")
    p.add_argument("--aufhellung", type=float, help="0–1")
    p.add_argument("--format", help="Seitenverhältnis: auto (passt zum aufgeschlagenen Buch, Repro), " + ", ".join(FORMATE) + " oder frei als Breite:Höhe bzw. Maße (z. B. 21:9, 297x210)")
    p.add_argument("--kanten", type=float, help="0–2: Blattkanten heben ab (haptisch, Standard 1)")
    p.add_argument("--umblaettern", choices=["aus", "rechts", "links"], help="Blatt mitten im Umblättern")
    p.add_argument("--hand", action="store_true", help="[Alpha] Hand hält das Umblätter-Blatt (haptisch, mit --umblaettern)")
    p.add_argument("--titel", choices=["innen", "zu", "hardcover", "mitte", "aussen", "rueckenansicht", "stehend"], help="Bogen 1: innen aufgeschlagen (Standard), zu = nur Cover, hardcover = Hardcover aufgeklappt (links Deckel-Innenseite mit Klebestreifen, rechts Softcover), mitte = in der Mitte aufgeschlagen, umgedreht, stehend = aufrecht, Deckel als V, Seiten fächern (aussen/rueckenansicht = Alias)")
    p.add_argument("--bindung", choices=["keine", "faden"], help="Bindung am Rücken (Titel außen flach)")
    p.add_argument("--reihen", type=int, help="Fadenbindung: Anzahl Stichreihen (Standard 5)")
    p.add_argument("--faden-farbe", help="Fadenbindung: Hex, z. B. #c0392b")
    p.add_argument("--boegen-pro-lage", type=int, choices=[4, 5, 6], help="Fadenbindung: Bögen je Lage (4-6, Standard 4)")
    p.add_argument("--papierton", choices=list(PAPIERTOENE), type=lambda v: PAPIER_ALIASE.get(v, v),
                   help="Papierton (Standard weiß); „chamois“ wird als creme gelesen")
    p.add_argument("--grammatur", type=int, help=f"{GRAMMATUR_MIN}–{GRAMMATUR_MAX} g/m²: Blattdicke, Steifigkeit, Durchscheinen (Standard {GRAMMATUR_STANDARD})")
    p.add_argument("--oberflaeche", choices=list(OBERFLAECHEN), type=lambda v: OBERFLAECHE_ALIASE.get(v, v), help="Papieroberfläche (Standard matt)")
    p.add_argument("--druckausgleich", type=float, help=argparse.SUPPRESS)   # nur Fehlersuche: 0 = Ausgleich aus
    p.add_argument("--cover-material", choices=list(COVER_MATERIALIEN), help="Cover (Standard Graupappe)")
    p.add_argument("--cover-staerke", type=float, help=f"Cover-Stärke {COVER_DICKE_MIN}–{COVER_DICKE_MAX} mm (Standard je Material)")
    p.add_argument("--cover-farbe", help="Leinen: Hex, z. B. #1a2433")
    p.add_argument("--cover-ton", choices=list(GRAUTOENE), help="Graupappe: hell/mittel/dunkel (Standard mittel)")
    p.add_argument("--cover-motiv", choices=list(COVER_MOTIVE), help="gelasert / gedruckt / geprägt (Standard je Material)")
    p.add_argument("--klappen", choices=list(KLAPPEN), help="Klappenbroschur: Umschlag nach innen eingeschlagen (Standard aus)")
    p.add_argument("--klappen-breite", type=float, metavar="MM", help="Klappenbreite in mm (Standard: ein Drittel der Seitenbreite)")
    p.add_argument("--klappen-seite", type=int, metavar="N", help="Buchseite (1…, wie „S. n“), die auf der Klappe gedruckt erscheint (Standard: die überdeckte Seite)")
    p.add_argument("--ganzes-buch", action="store_true", help="alle Bögen rendern (Vorderseite, Innenbögen, Rückseite): -o ziel.pdf oder -o ordner/")
    p.add_argument("--ohne-umschlagseiten", action="store_true", help="mit --ganzes-buch: erste/letzte Seite nicht als geschlossenen Umschlag, alle Bögen offen")
    p.add_argument("--einleger", action="store_true", help="Einlegeblatt auf die Seite legen")
    p.add_argument("--einleger-groesse", choices=list(INSERT_MM))
    p.add_argument("--einleger-farbe", help="Hex, z. B. #c0392b")
    p.add_argument("--einleger-bild", help="eigenes Bild (PNG/JPG/PDF)")
    p.add_argument("--aufstellung", type=float, help="0–1: wie weit das Blatt aufsteht (Standard 0,5)")
    p.add_argument("--tempo", choices=plattform.TEMPOS, default="normal",
                   help="Render-Tempo: leise (Sparkerne/wenige Threads, ruhiger Lüfter), normal (Standard), schnell (volle Priorität)")
    p.add_argument("--luefter-grenze", type=int, metavar="PROZENT",
                   help=f"Lüfter höchstens so viel Prozent der Höchstdrehzahl ({plattform.LUEFTER_GRENZE_MIN}–"
                        f"{plattform.LUEFTER_GRENZE_MAX}; 100 = keine Grenze; Standard: leise "
                        f"{plattform.LUEFTER_GRENZE_STANDARD}, sonst keine); weniger ist leiser, rechnet aber länger")
    p.add_argument("-o", "--out", help="Ziel; Format aus der Endung (.png, .jpg, .tif, .webp, .avif, .pdf mit markierbarem Text; Standard bindify.png, mit --ganzes-buch buch_ganz.pdf oder ein Ordner)")
    if len(sys.argv) == 1:                  # früher: alte tkinter-Oberfläche; die Oberfläche ist jetzt die Qt-App
        p.print_help()
        return 0
    a = p.parse_args()
    if a.format:
        try:
            seitenverhaeltnis(a.format)
        except ValueError as e:
            p.error(str(e))
    if a.titel not in (None, "innen"):      # Einband-Ansichten gibt es nur für Bogen 1
        if a.bogen not in (None, 1):
            p.error("--titel gilt nur für Bogen 1 (ohne --bogen oder mit --bogen 1).")
        a.bogen = 1
    elif a.bogen is None:
        a.bogen = 2
    if a.buchgroesse is not None and a.buchgroesse <= 0:
        p.error("--buchgroesse muss größer als 0 sein (Prozent der Bildbreite).")
    _zahlen_pruefen(p, a)
    for opt_name, wert in (("--faden-farbe", a.faden_farbe), ("--einleger-farbe", a.einleger_farbe),
                           ("--cover-farbe", a.cover_farbe)):
        if wert is not None:
            try:
                _hex_to_linear(wert)
            except RuntimeError:
                p.error(f"{opt_name}: „{wert}“ ist kein Hex-Wert (#rrggbb).")
    if a.ganzes_buch and a.out and os.path.splitext(a.out)[1].lower() in _ENDUNG_FORMAT and not a.out.lower().endswith(".pdf"):
        p.error("--ganzes-buch: -o muss ein .pdf oder ein Ordner sein, keine einzelne Bilddatei.")
    try:
        plattform.luefter_grenze_setzen(a.luefter_grenze if a.luefter_grenze is not None
                                        else plattform.LUEFTER_GRENZE_STANDARD if a.tempo == "leise" else 100)
    except ValueError as e:
        p.error(f"--luefter-grenze: {e}")
    plattform.tempo_setzen(a.tempo)
    try:
        book = Book(a.pdf)
    except Exception as e:
        p.error(f"PDF „{a.pdf}“ kann nicht geöffnet werden ({e.__class__.__name__}: {e}).")
    with book:                              # Datei freigeben, auch bei Fehlern (Windows sperrt geöffnete Dateien)
        _mit_buch(p, a, book)


def _mit_buch(p, a, book):
    if a.klappen in (None, "aus"):
        if a.klappen_breite is not None:
            p.error("--klappen-breite braucht --klappen (vorne, hinten oder beide)")
        if a.klappen_seite is not None:
            p.error("--klappen-seite braucht --klappen (vorne, hinten oder beide)")
    f = klappen_fehler(a.klappen or "aus", a.klappen_breite, book.page_w_mm, a.cover_material or COVER_MATERIAL_STANDARD,
                       a.klappen_seite, len(book.pages))
    if f:
        p.error(f)
    if not 1 <= a.bogen <= len(book.spreads):
        sys.exit(f"Bogen {a.bogen} existiert nicht (1–{len(book.spreads)}).")
    neigung, drehung = KAMERA_PRESETS.get(a.ansicht, (None, None))
    kw = dict(look=a.look, filmkorn=a.filmkorn,
                 cam_tilt=a.neigung if a.neigung is not None else neigung,
                 cam_turn=a.drehung if a.drehung is not None else drehung,
                 fstop=8.0 if a.blende is None else a.blende,
                 light_side={"links": "left", "rechts": "right"}.get(a.lichtseite),
                 light_height=a.lichthoehe, light_az=a.lichtrichtung, cover={"aussen": "flip", "rueckenansicht": "flip", "mitte": "flip", "zu": "closed", "hardcover": "hardcover", "stehend": "stand"}.get(a.titel), binding={"faden": "faden", "keine": "none"}.get(a.bindung), thread_rows=a.reihen, thread_color=a.faden_farbe, bogen_pro_lage=a.boegen_pro_lage, fill=a.aufhellung, format=a.format,
                 edge_lift=a.kanten, insert=a.einleger or None, insert_size=a.einleger_groesse,
                 insert_color=a.einleger_farbe, insert_image=a.einleger_bild, turn_amount=a.aufstellung, hand=a.hand or None,
                 turn_side={"aus": "none", "rechts": "right", "links": "left"}.get(a.umblaettern),
                 background=CLI_HINTERGRUND.get(a.hintergrund),
                 quality=a.qualitaet, pixels=a.pixel, jpeg_quality=max(60, min(100, a.jpeg_qualitaet)), thickness_mm=a.dicke, bow_mm=a.woelbung,
                 papierton=a.papierton, grammatur=None if a.grammatur is None else max(GRAMMATUR_MIN, min(GRAMMATUR_MAX, a.grammatur)),
                 oberflaeche=a.oberflaeche,
                 druckausgleich=None if a.druckausgleich is None else max(0.0, min(1.0, a.druckausgleich)),
                 cover_material=a.cover_material, cover_staerke=a.cover_staerke,
                 cover_farbe=a.cover_farbe, cover_ton=a.cover_ton, cover_motiv=a.cover_motiv,
                 imperfection=a.unregelmaessigkeit, gutter=a.falzschatten, loose=a.locker,
                 overhang_mm=a.ueberstand, klappen=a.klappen, klappen_breite_mm=a.klappen_breite, klappen_seite=a.klappen_seite,
                 margin=100.0 / a.buchgroesse if a.buchgroesse else None, exposure=a.belichtung, seed=a.seed)
    kw = {k: v for k, v in kw.items() if v is not None}
    if a.titel == "stehend":    # wie die Ansicht „Stehend“: Look/Kante/Kamera/Lichter fest, der Rest nur ohne eigene Angabe
        from bindify.einstellungen import Einstellungen
        st = Einstellungen().als_stehend_optionen()
        kw.update({k: st[k] for k in ("cover", "look", "edge_lift", "stand_cam", "stand_lights", "stand_open", "stand_fan")})
        for k in ("background", "binding", "thread_rows", "thread_color", "imperfection", "seed", "margin"):
            kw.setdefault(k, st[k])
    kw.setdefault("background", "black")
    if a.ganzes_buch:
        abbruch = threading.Event()
        ziel = a.out or "buch_ganz.pdf"
        out = render_buch(book, ziel, als_pdf=ziel.lower().endswith(".pdf"), per_bogen={}, abbrechen=abbruch,
                          umschlag_seiten=not a.ohne_umschlagseiten,
                          on_progress=lambda k, n: print(f"Frame {k} von {n}", flush=True), **kw)
    else:
        out = render(book, a.bogen - 1, a.out or "bindify.png", on_progress=lambda s: print(f"\rSample {s}   ", end="", flush=True), **kw)
    print(f"\n{out}")
