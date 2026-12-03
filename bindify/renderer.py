"""Render-Pipeline: Job für Blender bauen (``build_book_job``), Blender starten (``run_blender``), Film-Look
(``film_finish``), ``render`` (ein Bogen) und ``render_buch`` (ganzes Buch). Gemeinsame Grundlage von CLI, Oberflächen
und ``anordnung``. Alle veränderlichen Zustände (``CPU_HINWEIS``, ``_LAUFEND``, ``_AKTIVE_TMP`` ...) liegen nur hier."""
import atexit
import copy
from contextlib import contextmanager
import glob
import json
import re
import os
import shutil
import subprocess
import tempfile
import threading
import time

import numpy as np
import plattform
import pymupdf
from PIL import Image

from bindify.konstanten import (DEFAULTS, ENDUNG_FORMAT, FILMKORN, FREISTELLER, INSERT_MM, KLAPPEN, MARGIN, PDF_DPI,
                                PIXEL_MAX, PIXEL_MIN, QUALITY, SCENE_SCRIPT, STAND_CAM_DEFAULT, STAND_LIGHTS_DEFAULT,
                                STAND_WEISS, ALPHA_RAUSCHEN, hintergrund_fuer_format)
from bindify.kodierung import avif_bytes, jpeg_auf_ziel, jpeg_bytes, jpegs_auf_ziel, pdf_auf_ziel, webp_bytes
from textebene import bild_seite_anhaengen, pdf_speichern, textebene_einfuegen, woerter
from buchgeometrie import (praegung_hoehe, druckausgleich, druckausgleich_auto, linear_zu_srgb, srgb_zu_linear, cover_spec, OBERFLAECHEN,
                           PAPIERTOENE, PAPIER_ALIASE, OBERFLAECHE_ALIASE, blattdicke_mm, buchdicke_mm, durchscheinen, steifigkeit, aufloesung,
                           auto_verhaeltnis, ist_auto, FILM_PROFILE, boden_abdunklung, filmkurve, klappen_breite, klappen_quelle)


def rgb_auf_weiss(bild):
    """Bild für die Anzeige: Transparenz (Freisteller) auf Weiß legen."""
    if bild.mode != "RGBA":
        return bild.convert("RGB")
    grund = Image.new("RGB", bild.size, (255, 255, 255))
    grund.paste(bild, mask=bild.getchannel("A"))
    return grund


CPU_HINWEIS = None   # die GUI setzt hier eine Funktion, die einmalig "CPU-Rendering, langsam" anzeigt
find_blender = plattform.find_blender   # macOS, Windows (neueste Version) und PATH, siehe plattform.py


def _boxsumme(a, r):
    """Summe über das (2r+1)²-Fenster (Rand mit 0 aufgefüllt) per Verschiebungen, ohne scipy; a: (h, w) float32."""
    h, w = a.shape
    p = np.pad(a, r)
    zeilen = sum(p[:, i:i + w] for i in range(2 * r + 1))
    return sum(zeilen[i:i + h] for i in range(2 * r + 1))


def _alpha_inseln_entfernen(alpha, r=3):
    """Einzelne Alpha-Ausreißer im Schatten entfernen (Rauschen des Schattenfängers, vor allem in Bildecken):
    mittleres Alpha (< 0,6) deutlich über dem seiner Nachbarn -> 0. Echte Schattenverläufe und Buchkanten haben
    ähnlich helle Nachbarn und bleiben. alpha: (h, w, 1) 0..1."""
    a = alpha[..., 0]
    h, w = a.shape
    n1 = lambda n: np.convolve(np.ones(n), np.ones(2 * r + 1))[r:r + n]       # gültige Fensterfelder je Zeile/Spalte
    anzahl = n1(h)[:, None] * n1(w)[None, :]
    nachbarn = (_boxsumme(a, r) - a) / np.maximum(anzahl - 1.0, 1.0)
    ausreisser = (a < 0.6) & (a > 2.5 * nachbarn + 0.02)
    return np.where(ausreisser, 0.0, a)[..., None].astype(np.float32)


def _schatten_randausblendung(alpha):
    """Schatten läuft zum Bildrand hin auf 0 aus (Stehend: lange Schatten reichen sonst bis zum Rahmen und würden dort
    abgeschnitten, das gäbe eine Kante auf Weiß). Äußere 4 % der kurzen Seite: Alpha 0, die nächsten 6 %: weicher
    Übergang. Deckende Pixel (Buch) bleiben unberührt. alpha: (h, w, 1) 0..1."""
    h, w = alpha.shape[:2]
    m = min(h, w)
    dy = np.minimum(np.arange(h), np.arange(h)[::-1])
    dx = np.minimum(np.arange(w), np.arange(w)[::-1])
    t = np.clip((np.minimum(dy[:, None], dx[None, :]) - 0.04 * m) / (0.06 * m), 0.0, 1.0)
    f = (t * t * (3.0 - 2.0 * t))[..., None].astype(np.float32)
    return np.where(alpha >= 0.99, alpha, alpha * f)


def _filmkorn_staerke(filmkorn, profil):
    """(Stärke, auf Buch+Schatten maskiert): Auto lässt Repro glatt und gibt Haptisch dezentes Korn."""
    art = "auto" if filmkorn is None else filmkorn
    if art not in FILMKORN:
        art = "auto"
    if art == "aus":
        return 0.0, False
    if art == "dezent":
        return 0.5, True
    if art == "stark":
        return 1.0, False
    return (0.0, False) if profil == "repro" else (0.5, True)


def film_finish(src_png, ziel, seed, profil=None, jpeg_quality=95, untergrund=None, freisteller=None, jpeg_subsampling=0,
                lange_kante_max=None, ziel_mb=None, jpeg_vorlage=None, abbrechen=None, filmkorn="auto",
                webp_quality=88, webp_lossless=False, avif_quality=80):
    """Film-Look: Belichtung, weicher Schwarzpunkt, Lichterschulter und leichter Kontrast je Look (profil
    "haptisch"/"repro", siehe buchgeometrie.FILM_PROFILE), dann optional dezentes Sensorrauschen (``filmkorn``:
    "auto" lässt Repro glatt und maskiert Haptisch dezent auf Buch und Schatten; "aus", "dezent", "stark").
    Liest src_png, schreibt ziel im Format der Endung (PNG, JPEG, TIFF, WebP, AVIF; 8 Bit, RGB oder bei "transparent" RGBA).

    untergrund: Zahl = flacher Grauwert unter dem Schatten (Stehend auf Weiß).
    freisteller (Render mit Schattenfänger, Hintergrund = Alpha 0): "white_seamless" = auf exakt 255 komponiert,
    "transparent" = RGBA mit Schatten als Schwarz mit Alpha. Das Rauschen wirkt nur dort, wo Alpha > 0 (Buch und
    Schatten), gewichtet mit Alpha: der reine Hintergrund bleibt exakt 255 bzw. Alpha 0, am Rahmen ist keine Kante.

    Nur JPEG: ``jpeg_subsampling`` (0 = 4:4:4, 2 = 4:2:0), ``lange_kante_max`` (Obergrenze lange Kante), ``ziel_mb``
    (Zielgröße, ``bindify.kodierung.jpeg_auf_ziel``; Qualität und Unterabtastung sucht dann die Kodierung).
    ``jpeg_vorlage``: statt des JPEGs ein verlustfreies PNG dorthin (Zielgröße mehrerer Bilder mit gemeinsamem Maßstab)."""
    fmt = ENDUNG_FORMAT.get(os.path.splitext(ziel)[1].lower())
    if fmt is None:
        raise RuntimeError(f"Dateiformat „{os.path.splitext(ziel)[1]}“ wird nicht unterstützt (PNG, JPEG, TIFF, WebP, AVIF, PDF)")
    with Image.open(src_png) as geoeffnet:
        quelle = geoeffnet.copy()        # Datei sofort freigeben (Windows: sonst nicht löschbar)
    alpha = None
    if (untergrund is not None or freisteller) and quelle.mode == "RGBA":     # Schattenfänger: Boden fehlt im Render
        alpha = np.asarray(quelle, dtype=np.float32)[..., 3:4] / 255.0
    if freisteller:
        if alpha is None:
            alpha = np.ones(quelle.size[::-1] + (1,), np.float32)
        alpha = _alpha_inseln_entfernen(alpha)
        alpha = np.maximum(alpha - ALPHA_RAUSCHEN, 0.0) / (1.0 - ALPHA_RAUSCHEN)   # Schattenausläufer endet stetig bei 0
        alpha = _schatten_randausblendung(alpha)
    img = np.asarray(quelle.convert("RGB"), dtype=np.float32)
    if profil:    # Filmkurve auf das Buch; Schatten ist Schwarz (0 bleibt 0), der Hintergrund kommt erst danach
        img = (filmkurve(img / 255.0, **FILM_PROFILE[profil]) * 255.0).astype(np.float32)
    if alpha is not None and freisteller != "transparent":   # flacher, neutraler Untergrund mit weichem Schatten
        img = img * alpha + float(255.0 if freisteller else untergrund) * (1.0 - alpha)
    staerke, maskiert = _filmkorn_staerke(filmkorn, profil)
    if staerke > 0:
        rng = np.random.default_rng(seed)
        luma_noise = rng.normal(0.0, 1.1 * staerke, img.shape[:2] + (1,))
        chroma_noise = rng.normal(0.0, 0.35 * staerke, img.shape)
        rauschen = luma_noise + chroma_noise
        if alpha is not None and (freisteller or maskiert):
            rauschen = rauschen * alpha
        elif maskiert:
            hell = np.clip((img.max(axis=2, keepdims=True) - 6.0) / 14.0, 0.0, 1.0)
            rauschen = rauschen * hell
        out = np.clip(img + rauschen, 0, 255).astype(np.uint8)
    else:
        out = np.clip(np.rint(img), 0, 255).astype(np.uint8)
    if freisteller == "transparent":
        a8 = np.clip(np.rint(alpha * 255.0), 0, 255).astype(np.uint8)
        out = np.where(a8 > 0, out, 0).astype(np.uint8)     # kein Farbrest unter Alpha 0
        out = np.concatenate([out, a8], axis=2)
    bild = Image.fromarray(out)
    if fmt == "JPEG" and jpeg_vorlage:
        bild.convert("RGB").save(jpeg_vorlage, "PNG", compress_level=1)
    elif fmt == "JPEG" and ziel_mb:
        def pruefen():
            if abbrechen is not None and abbrechen.is_set():
                raise RenderAbbruch()
        jpeg_auf_ziel(bild, ziel, ziel_mb, pruefen if abbrechen is not None else None)
    elif fmt == "JPEG":
        with open(ziel, "wb") as f:
            f.write(jpeg_bytes(bild, jpeg_quality, jpeg_subsampling, lange_kante_max))
    elif fmt == "TIFF":
        bild.save(ziel, "TIFF", compression="tiff_adobe_deflate")
    elif fmt == "WebP":
        with open(ziel, "wb") as f:
            f.write(webp_bytes(bild, webp_quality, webp_lossless))
    elif fmt == "AVIF":
        with open(ziel, "wb") as f:
            f.write(avif_bytes(bild, avif_quality))
    else:
        bild.save(ziel, "PNG")


_HEX6 = re.compile(r"#?[0-9a-fA-F]{6}")


def _hex_to_linear(farbe):
    """'#rrggbb' (genau 6 Hex-Ziffern) -> [r, g, b] linear 0..1."""
    if not isinstance(farbe, str) or not _HEX6.fullmatch(farbe):
        raise RuntimeError(f"Farbe „{farbe}“ ist kein Hex-Wert (#rrggbb)")
    h = farbe.lstrip("#")
    rgb = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    return [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]


def _insert_image(pfad, ziel_png):
    """Eigenes Einleger-Bild prüfen und als PNG ablegen; liefert Seitenverhältnis Höhe/Breite."""
    try:
        if pfad.lower().endswith(".pdf"):
            with pymupdf.open(pfad) as doc:
                pix = doc[0].get_pixmap(dpi=150, alpha=False)
                img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
        else:
            with Image.open(pfad) as f:
                img = f.convert("RGB")
    except Exception as e:
        raise RuntimeError(f"Einlegeblatt: Datei „{pfad}“ kann nicht gelesen werden ({e.__class__.__name__})")
    img.save(ziel_png)
    return img.height / img.width


_LAUFEND = {}  # laufende Blender-Prozesse -> ihr Temp-Ordner
_LAUFEND_LOCK = threading.Lock()   # schützt _LAUFEND und _AKTIVE_TMP (Render-Threads, Abbruch, atexit)
_AKTIVE_TMP = set()                # Arbeitsordner laufender Renders dieses Prozesses: nie „alte Reste“
AUFRAEUM_INTERVALL_S = 3600        # _alte_reste_gedrosselt: höchstens einmal je Stunde (jeder Render ruft es auf)
_letzte_aufraeumung = None


def _arbeitsordner_anlegen():
    tmp = tempfile.mkdtemp(prefix="bindify_render_")
    with _LAUFEND_LOCK:
        _AKTIVE_TMP.add(tmp)
    return tmp


def _arbeitsordner_entfernen(tmp):
    with _LAUFEND_LOCK:
        _AKTIVE_TMP.discard(tmp)
    shutil.rmtree(tmp, ignore_errors=True)


@contextmanager
def arbeitsordner():
    """Temp-Ordner für einen Render (``bindify_render_*``): als aktiv gemeldet, beim Verlassen entfernt. Öffentliche Form von
    ``_arbeitsordner_anlegen``/``_arbeitsordner_entfernen`` (für ``anordnung``)."""
    tmp = _arbeitsordner_anlegen()
    try:
        yield tmp
    finally:
        _arbeitsordner_entfernen(tmp)


def _prozess_beenden(proc):
    """Prozess beenden, auf ihn warten und stdout schließen (Zombie, offene Handles, Windows-Dateisperre).
    SIGKILL wirkt auch auf einen angehaltenen (SIGSTOP) Prozess."""
    try:
        if proc.poll() is None:
            proc.kill()
        proc.wait(timeout=5)
    except (OSError, subprocess.SubprocessError):
        pass
    try:
        if proc.stdout:
            proc.stdout.close()
    except (OSError, ValueError):
        pass


@atexit.register
def _beim_beenden_aufraeumen():
    """Wird das Programm mitten im Rendern geschlossen, endet der Render-Thread ohne `finally`.
    Blender liefe dann verwaist weiter und der Temp-Ordner bliebe liegen."""
    with _LAUFEND_LOCK:
        laufende = list(_LAUFEND.items())
    for proc, tmp in laufende:
        _prozess_beenden(proc)
        shutil.rmtree(tmp, ignore_errors=True)


def run_blender(blender, job_path, tmp, abbrechen=None, on_progress=None):
    """Blender mit dem Job starten und sein Log lesen: (Rückgabecode, letzte 25 Zeilen). Wirft ``RenderAbbruch``,
    sobald ``abbrechen`` (threading.Event) gesetzt ist; ein Wächter-Thread beendet den Prozess dann sofort, auch
    während der Takt-Regler ihn angehalten hat oder Blender still rechnet. Beim Verlassen (auch bei Fehlern) ist der
    Prozess beendet und abgemeldet: erst danach darf der Aufrufer ``tmp`` löschen."""
    if abbrechen is not None and abbrechen.is_set():
        raise RenderAbbruch()
    plattform.blender_version_pruefen(blender)        # einmalige Warnung bei Blender < 5.3
    proc = plattform.blender_popen(blender, ["-b", "--factory-startup", "-P", SCENE_SCRIPT, "--", job_path],   # Tempo: plattform.TEMPO
                                   stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                   encoding="utf-8", errors="replace",
                                   env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})  # kein __pycache__ im Projekt
    with _LAUFEND_LOCK:
        _LAUFEND[proc] = tmp
    fertig = threading.Event()
    wache = None
    try:
        if abbrechen is not None:
            def wachen():
                while not fertig.is_set():
                    if abbrechen.wait(0.1):
                        try:        # nur kill: das Lesen von stdout im Render-Thread endet dann von selbst
                            proc.kill()
                        except OSError:
                            pass
                        return
            wache = threading.Thread(target=wachen, daemon=True)
            wache.start()
        tail = []
        for line in proc.stdout:
            tail = (tail + [line.rstrip()])[-25:]
            if line.startswith("GERAET:") and "CPU" in line and CPU_HINWEIS:
                CPU_HINWEIS()
            if on_progress and "Sample " in line:
                on_progress(line.rsplit("Sample ", 1)[1].strip())
        code = proc.wait()
        if abbrechen is not None and abbrechen.is_set():
            raise RenderAbbruch()
        return code, tail
    finally:
        fertig.set()
        _prozess_beenden(proc)
        with _LAUFEND_LOCK:
            _LAUFEND.pop(proc, None)
        if wache is not None:
            wache.join(2)


_blender_laufen = run_blender   # alter Name (Tests, ältere Aufrufer)


def alte_reste_aufraeumen():
    """Alte Arbeitsordner früherer, abgebrochener Läufe entfernen (höchstens einmal je Stunde)."""
    _alte_reste_gedrosselt()


def _alte_reste_gedrosselt():
    """``_alte_reste_entfernen`` höchstens einmal je ``AUFRAEUM_INTERVALL_S`` (jeder Render ruft es auf; unter Windows
    startet es PowerShell)."""
    global _letzte_aufraeumung
    jetzt = time.monotonic()
    with _LAUFEND_LOCK:
        if _letzte_aufraeumung is not None and jetzt - _letzte_aufraeumung < AUFRAEUM_INTERVALL_S:
            return
        _letzte_aufraeumung = jetzt
    _alte_reste_entfernen()


def _alte_reste_entfernen(min_alter_s=120):
    """Temp-Ordner früherer, abgebrochener Läufe löschen (z. B. nach Absturz oder Sofort-Beenden).
    Ordner laufender Renders dieses Prozesses, Ordner, die ein anderer laufender Prozess noch benutzt (Name in
    dessen Kommandozeile, ohne Groß-/Kleinschreibung: Windows kürzt Pfade), und ganz frische bleiben unangetastet.
    Lässt sich die Prozessliste nicht lesen, wird nichts gelöscht."""
    laufend = plattform.laufende_kommandozeilen()
    if laufend is None:
        return
    laufend = laufend.lower()
    with _LAUFEND_LOCK:
        aktiv = set(_AKTIVE_TMP)
    jetzt = time.time()
    for pfad in glob.glob(os.path.join(tempfile.gettempdir(), "bindify_render_*")):
        if pfad in aktiv:
            continue
        try:
            alt = jetzt - os.path.getmtime(pfad) > min_alter_s
        except OSError:
            continue
        if alt and os.path.basename(pfad).lower() not in laufend:
            shutil.rmtree(pfad, ignore_errors=True)


def freier_pfad(pfad):
    """``pfad``, wenn es ihn nicht gibt, sonst ``name_2.ext``, ``name_3.ext`` …: Exporte überschreiben nichts."""
    wurzel, endung = os.path.splitext(pfad)
    n = 1
    while os.path.exists(pfad):
        n += 1
        pfad = f"{wurzel}_{n}{endung}"
    return pfad


class RenderAbbruch(Exception):
    """Ganzes Buch wurde abgebrochen."""


def umschlag_leer(book):
    """Buch, dessen erste und letzte Buchseite (Umschlag) leer sind; Bogenindizes bleiben gleich."""
    ersatz = {book.pages[0], book.pages[-1]}
    b = copy.copy(book)
    b.spreads = [(None if l in ersatz else l, None if r in ersatz else r) for l, r in book.spreads]
    return b


def _innenbuch(book, umschlag_seiten):
    """Buch mit Innenbögen: erste und letzte Buchseite (Umschlag) fehlen, leere Bögen entfallen."""
    if not umschlag_seiten:
        return book
    innen = umschlag_leer(book)
    innen.spreads = [s for s in innen.spreads if s != (None, None)]
    return innen


def buch_frames(book, umschlag_seiten=True):
    """Frame-Liste fürs ganze Buch. umschlag_seiten: erste/letzte PDF-Seite sind Vorder-/Rückseite des Umschlags
    (geschlossen rechts bzw. links), dazwischen die Innenbögen; sonst alle Bögen offen."""
    innen = _innenbuch(book, umschlag_seiten)
    if umschlag_seiten:
        ersatz = {book.pages[0], book.pages[-1]}
        orig = [i for i, (l, r) in enumerate(book.spreads) if (None if l in ersatz else l, None if r in ersatz else r) != (None, None)]
    else:
        orig = list(range(len(book.spreads)))
    frames = [{"art": "innen", "idx": k, "orig": o, "spread": innen.spreads[k]} for k, o in enumerate(orig)]
    if umschlag_seiten:
        frames = [{"art": "vorn", "idx": 0, "orig": 0, "spread": (None, book.pages[0])}] + frames \
            + [{"art": "hinten", "idx": 0, "orig": len(book.spreads) - 1, "spread": (book.pages[-1], None)}]
    return frames


def render_buch(book, ziel, *, als_pdf, per_bogen, on_progress, abbrechen, umschlag_seiten=True, prefix="Buch",
                per_frame=False, endung=".png", **options):
    """Rendert alle Frames mit festem Bildausschnitt: als ein mehrseitiges PDF (mit Textebene) oder als Ordner
    mit <prefix>_001<endung> (.png, .jpg, .tif), ... (nichts wird überschrieben: bei Kollision <prefix>_001_2.png). Alles entsteht in einem Temp-Ordner; erst am Ende landet das Ergebnis am Ziel.
    Bei Abbruch (abbrechen-Event) bleibt am Ziel nichts zurück. per_bogen: Optionen je Ursprungsbogen (``orig``), mit
    per_frame=True je Frame-Position (0 = Vorderseite), wie die Bogenliste der Qt-Oberfläche.
    ``ziel_mb`` (Zielgröße): als PDF für die ganze Datei, als JPEG je Bild; beides erst nach allen Frames kodiert, mit
    einem Maßstab für alle (gleiche Pixelmaße)."""
    frames = buch_frames(book, umschlag_seiten)
    innen = _innenbuch(book, umschlag_seiten)
    # Zielgröße: erst alle Frames verlustfrei (PDF) bzw. als PNG-Vorlage (JPEG), dann einmal mit gemeinsamem Maßstab
    # kodieren, damit alle Seiten gleich viele Pixel behalten; PDF: Größe der ganzen Datei, JPEG: je Bild
    ziel_mb = options.pop("ziel_mb", None) if als_pdf or ENDUNG_FORMAT.get(endung.lower()) == "JPEG" else None
    if ziel_mb and als_pdf:
        options["pdf_verlustfrei"] = True
        options["pdf_vorlage"] = True
    vorlagen = []
    basis_seed = options.get("seed", DEFAULTS["seed"])
    tmp = _arbeitsordner_anlegen()
    try:
        teile = []
        for k, fr in enumerate(frames, 1):
            if abbrechen.is_set():
                raise RenderAbbruch()
            if on_progress:
                on_progress(k, len(frames))
            kw = {**per_bogen.get(k - 1 if per_frame else fr["orig"], {}), **options, "frame_fix": True, "seed": basis_seed + k}
            kw.pop("page_map_out", None)
            kw["abbrechen"] = abbrechen
            if fr["art"] == "innen":
                kw["cover"] = "none"
                quelle = innen
            else:
                kw.update(cover="closed", closed_side="right" if fr["art"] == "vorn" else "left")
                quelle = book
            teil = os.path.join(tmp, f"frame_{k:04d}" + (".pdf" if als_pdf else endung))
            if ziel_mb and not als_pdf:
                kw["jpeg_vorlage"] = os.path.join(tmp, f"vorlage_{k:04d}.png")
                vorlagen.append(kw["jpeg_vorlage"])
            try:
                render(quelle, fr["idx"], teil, **kw)
            except Exception:
                if abbrechen.is_set():
                    raise RenderAbbruch()
                raise
            teile.append(teil)
        if abbrechen.is_set():
            raise RenderAbbruch()

        def pruefen():
            if abbrechen.is_set():
                raise RenderAbbruch()
        if vorlagen:
            jpegs_auf_ziel(vorlagen, teile, ziel_mb, pruefen)
        if als_pdf and ziel_mb:
            fertig = os.path.join(tmp, "buch.pdf")
            pdf_auf_ziel(teile, fertig, ziel_mb, pruefen)
            os.makedirs(os.path.dirname(os.path.abspath(ziel)), exist_ok=True)
            shutil.move(fertig, ziel)
        elif als_pdf:
            fertig = os.path.join(tmp, "buch.pdf")
            with pymupdf.open() as doc:
                for t in teile:
                    with pymupdf.open(t) as d:
                        doc.insert_pdf(d)
                doc.save(fertig, garbage=4, deflate=True)     # 4: gleiche Schriften der Frames nur einmal
            os.makedirs(os.path.dirname(os.path.abspath(ziel)), exist_ok=True)
            shutil.move(fertig, ziel)
        else:
            os.makedirs(ziel, exist_ok=True)
            for k, t in enumerate(teile, 1):
                shutil.move(t, freier_pfad(os.path.join(ziel, f"{prefix}_{k:03d}{endung}")))
        return ziel
    finally:
        _arbeitsordner_entfernen(tmp)


def _sichtbare_seiten(book, idx, turn_side="none"):
    """Buchseiten (Einträge wie book.spreads), die links und rechts im Bild stehen. Beim Umblättern zeigen die festen
    Seiten die Nachbarbögen (siehe Book.turn_images); das umblätternde Blatt selbst trägt keinen Text."""
    def eintrag(i, k):
        return book.spreads[i][k] if 0 <= i < len(book.spreads) else None
    if turn_side == "right":
        return eintrag(idx, 0), eintrag(idx + 1, 1)
    if turn_side == "left":
        return eintrag(idx - 1, 0), eintrag(idx, 1)
    return eintrag(idx, 0), eintrag(idx, 1)


def _pdf_mit_text(book, idx, png, ziel, map_json, jpeg_quality, turn_side="none", subsampling=0, kante=None,
                  compress_level=1):
    """Einseitiges PDF: Renderbild plus unsichtbarer, verzerrter Text der beiden Buchseiten (wo sichtbar).
    ``jpeg_quality=None``: Bild verlustfrei (Druck verlustfrei oder Vorlage für die Zielgröße)."""
    with pymupdf.open() as doc:
        page = bild_seite_anhaengen(doc, png, PDF_DPI, jpeg_quality, subsampling, kante, compress_level)
        if map_json and os.path.exists(map_json):
            with open(map_json, encoding="utf-8") as f:
                pm = json.load(f)
            for seite, entry in zip(("left", "right"), _sichtbare_seiten(book, idx, turn_side)):
                if pm["pages"].get(seite):
                    textebene_einfuegen(page, woerter(book, entry), pm["pages"][seite], 72.0 / PDF_DPI)
        pdf_speichern(doc, ziel)


def _lagenmitte(book, idx, pp):
    """Liegt der Aufschlag genau in der Mitte einer Lage (dort sieht man den Faden im Bund)?"""
    rechts = book.spreads[idx][1]
    return rechts is not None and book.pages.index(rechts) % max(4, pp) == max(4, pp) // 2


def render(book, idx, out_path, blender=None, on_progress=None, abbrechen=None, **options):
    """Rendert einen Bogen nach ``out_path``. ``abbrechen`` (threading.Event): wird er gesetzt, endet der Render so
    früh wie möglich (vor dem Seitenrastern, vor Blender, mitten in Blender) mit ``RenderAbbruch``."""
    def abbruch_pruefen():
        if abbrechen is not None and abbrechen.is_set():
            raise RenderAbbruch()
    abbruch_pruefen()
    _alte_reste_gedrosselt()
    if options.pop("umschlag_leer", False):  # Innenbogen der Bögen-Ansicht: Umschlagseiten nicht im Innenbogen
        book = umschlag_leer(book)
    opt = {**DEFAULTS, **{k: v for k, v in options.items() if v is not None}}
    opt["papierton"] = PAPIER_ALIASE.get(opt["papierton"], opt["papierton"])    # "chamois" ist jetzt "creme"
    opt["oberflaeche"] = OBERFLAECHE_ALIASE.get(opt["oberflaeche"], opt["oberflaeche"])    # "seidenmatt" ist jetzt "matt"
    if "fstop" in options:
        opt["fstop"] = options["fstop"]  # None/0 = Schärfentiefe aus
    if opt["look"] != "haptisch":  # Repro: nur Umblättern und Einleger, keine abhebenden Kanten, keine Hand
        opt["edge_lift"], opt["hand"] = 0.0, False
    elif opt["edge_lift"] is None:
        opt["edge_lift"] = 1.0
    if opt["cover"] in ("open", "spine"):  # alte Werte „außen aufgeklappt“ / „Rückenansicht“
        opt["cover"] = "flip"
    hardcover = opt["cover"] == "hardcover" and idx == 0     # Hardcover aufgeklappt: Bogen 1, Szene wie „innen“ plus Deckel
    if (idx != 0 and not opt["frame_fix"]) or opt["cover"] not in ("flip", "closed", "stand"):
        opt["cover"] = "none"
    if opt["cover"] != "none" or hardcover:  # Einband von außen / Hardcover: kein Umblättern, Einleger oder Hand, keine Klappen
        opt["turn_side"], opt["insert"], opt["hand"] = "none", False, False
    if hardcover:
        opt["klappen"], opt["klappen_breite_mm"], opt["klappen_seite"] = "aus", None, None
    f = klappen_fehler(opt["klappen"], opt["klappen_breite_mm"], book.page_w_mm, opt["cover_material"], opt["klappen_seite"], len(book.pages))
    if f:                                   # vor dem Seitenbild der Klappe melden
        raise RuntimeError(f)
    if opt["margin"] is None:
        opt["margin"] = MARGIN[opt["look"]]
    ziel = os.path.abspath(out_path)
    ext = os.path.splitext(ziel)[1].lower()
    if ext not in ENDUNG_FORMAT:  # vor der Blender-Suche prüfen
        raise RuntimeError(f"Dateiformat „{ext}“ wird nicht unterstützt (PNG, JPEG, TIFF, WebP, AVIF, PDF)")
    opt["background"] = hintergrund_fuer_format(opt["background"], ext)
    freisteller = opt["background"] in FREISTELLER
    blender = blender or find_blender()
    if not blender:
        raise RuntimeError("Blender nicht gefunden. Bitte Blender 5.3 installieren: https://www.blender.org/download/")
    width, samples, dpi = QUALITY[opt["quality"]]
    px = int(opt["pixels"] or width)
    if opt.get("min_pixel"):
        px = max(px, int(opt["min_pixel"]))
    px = min(PIXEL_MAX, max(PIXEL_MIN, px))
    dpi = min(600, max(150, round(dpi * px / width)))  # Textur-Auflösung folgt der Pixelzahl
    try:
        # Auto: Verhältnis des aufgeschlagenen Buchs, nur Repro mit offenem Bogen (auch Rahmen des Ganzen Buchs);
        # Haptisch, Stehend und Einband-Ansichten nehmen 3:2 (aufloesung ohne Verhältnis)
        auto_v = None
        if ist_auto(opt["format"]) and opt["look"] == "repro" and (
                opt["cover"] == "none" or (opt["cover"] == "closed" and opt["frame_fix"])):
            auto_v = auto_verhaeltnis(book.page_w_mm, book.page_h_mm, opt["overhang_mm"], 1.0 / opt["margin"])
        res_x, res_y = aufloesung(opt["format"], px, auto_v)
    except ValueError as e:                                  # freies Format ungültig: vor dem Blender-Start melden
        raise RuntimeError(str(e)) from None
    tmp = _arbeitsordner_anlegen()
    try:
        abbruch_pruefen()
        bilder = book.turn_images(idx, opt["turn_side"], dpi)
        left_png, right_png = os.path.join(tmp, "links.png"), os.path.join(tmp, "rechts.png")
        if opt["cover"] != "none":
            bilder["left"], bilder["right"] = book.cover_images(dpi)       # Cover: kein Druckausgleich
        elif opt["druckausgleich"] != 0:       # immer (Stärke aus dem Papierton); 0 = aus (nur Fehlersuche)
            if opt["klappen_seite"] and opt["klappen"] != "aus":
                bilder["klappe"] = book.page_image(book.pages[int(opt["klappen_seite"]) - 1], dpi)
            for k in [k for k in ("left", "right", "turn_front", "turn_back", "klappe") if k in bilder]:
                bilder[k] = _druck_ausgleichen(bilder[k], PAPIERTOENE[opt["papierton"]], opt["druckausgleich"])
        bilder["left"].save(left_png)
        bilder["right"].save(right_png)
        extra = {}
        if opt["klappen_seite"] and opt["klappen"] != "aus" and opt["cover"] == "none":    # Klappe trägt diese Buchseite
            if "klappe" not in bilder:                                                       # Druckausgleich aus
                bilder["klappe"] = book.page_image(book.pages[int(opt["klappen_seite"]) - 1], dpi)
            extra["klappe_png"] = os.path.join(tmp, "klappe.png")
            bilder["klappe"].save(extra["klappe_png"])
        abbruch_pruefen()
        cj = cover_job(opt)
        if opt["cover"] != "none" and cj["motif"] == "geprägt":     # Prägung: weich gefiltertes Höhenbild je Deckel
            extra.update(_praegung_bilder(bilder, dpi, tmp))
        if opt["insert"]:
            ins_w, ins_h = INSERT_MM[opt["insert_size"]]
            extra.update(insert=True, insert_w_mm=ins_w, insert_h_mm=ins_h)    # klappe_png u. a. bleiben
            if opt["insert_color"]:
                extra["insert_color"] = _hex_to_linear(opt["insert_color"])
            if opt["insert_image"]:
                png = os.path.join(tmp, "einleger.png")
                extra["insert_h_mm"] = ins_w * _insert_image(opt["insert_image"], png)
                extra["insert_png"] = png
        if opt["turn_side"] != "none":
            extra.update(turn_front_png=os.path.join(tmp, "umblatt_vorn.png"),
                         turn_back_png=os.path.join(tmp, "umblatt_hinten.png"))
            bilder["turn_front"].save(extra["turn_front_png"])
            bilder["turn_back"].save(extra["turn_back_png"])
        job = dict(
            left_png=left_png, right_png=right_png, out_png=os.path.join(tmp, "render.png"),
            background=opt["background"], margin=opt["margin"],
            seed=opt["seed"] + idx, exposure=opt["exposure"],
            samples=samples, denoise_gpu=opt["quality"] == "Vorschau", res_x=res_x, res_y=res_y, auto_rahmen=auto_v is not None,
            look=opt["look"], cam_tilt=opt["cam_tilt"], cam_turn=opt["cam_turn"], fstop=opt["fstop"],
            light_side=opt["light_side"], light_height=opt["light_height"], light_az=opt["light_az"], fill=opt["fill"],
            cover=opt["cover"],
            floor_albedo=round(0.93 * boden_abdunklung(opt["look"]), 5),    # Hintergrund bleibt trotz Film-Anhebung gleich hell
            frame_fix=bool(opt["frame_fix"]), closed_side=opt["closed_side"],
            page_map_json=opt["page_map_out"] or (os.path.join(tmp, "page_map.json") if ext == ".pdf" else None),
            stand_cam=opt["stand_cam"] or dict(STAND_CAM_DEFAULT),
            stand_lights=opt["stand_lights"] or [dict(l) for l in STAND_LIGHTS_DEFAULT],
            shadow_catcher=freisteller or (opt["cover"] == "stand" and opt["background"] != "black"),
            stand_open=float(opt["stand_open"]), stand_fan=float(opt["stand_fan"]),
            gutter_thread=opt["binding"] == "faden" and opt["cover"] == "none" and _lagenmitte(book, idx, 4 * int(opt["bogen_pro_lage"])),
            hardcover_offen=hardcover,
            **_buch_schluessel(book, idx, opt, cj, _klappen_schluessel(opt, book.page_w_mm, cj),
                               opt["thickness_mm"] or buchdicke_mm(len(book.pages), opt["grammatur"])),
            edge_lift=opt["edge_lift"], turn_side=opt["turn_side"], turn_amount=opt["turn_amount"], hand=bool(opt["hand"]) and opt["turn_side"] != "none", **extra,
        )
        job_path = os.path.join(tmp, "job.json")
        plattform.job_schreiben(job, job_path)
        code, tail = run_blender(blender, job_path, tmp, abbrechen, on_progress)
        if code != 0 or not os.path.exists(job["out_png"]):
            raise RuntimeError("Blender-Rendering fehlgeschlagen:\n" + "\n".join(tail))
        final = os.path.join(tmp, "final.png") if ext == ".pdf" else ziel
        ziel_mb = opt.get("ziel_mb")
        film_finish(job["out_png"], final, job["seed"], profil=opt["look"],
                    jpeg_quality=opt["jpeg_quality"], untergrund=None if freisteller else STAND_WEISS if job.get("shadow_catcher") else None,
                    freisteller=opt["background"] if freisteller else None, jpeg_subsampling=opt.get("jpeg_subsampling", 0),
                    lange_kante_max=opt.get("lange_kante_max"), ziel_mb=ziel_mb, jpeg_vorlage=opt.get("jpeg_vorlage"),
                    abbrechen=abbrechen, filmkorn=opt["filmkorn"], webp_quality=opt.get("webp_quality", 88),
                    webp_lossless=bool(opt.get("webp_lossless", False)), avif_quality=opt.get("avif_quality", 80))
        if ext == ".pdf":
            # Zielgröße oder verlustfreier Druck-Export (pdf_verlustfrei): Bild als Flate/PNG einbetten
            verlustfrei = bool(ziel_mb or opt.get("pdf_verlustfrei"))
            vorlage = os.path.join(tmp, "vorlage.pdf") if ziel_mb else ziel
            stufe = 1 if (ziel_mb or opt.get("pdf_vorlage")) else 6
            _pdf_mit_text(book, idx, final, vorlage, job.get("page_map_json"), None if verlustfrei else opt["jpeg_quality"],
                          opt["turn_side"], opt.get("jpeg_subsampling", 0), opt.get("lange_kante_max"),
                          compress_level=stufe)
            if ziel_mb:
                pdf_auf_ziel([vorlage], ziel, ziel_mb, abbruch_pruefen)
        return ziel
    finally:
        _arbeitsordner_entfernen(tmp)


def _druck_ausgleichen(img, papier_lin, staerke=None):
    """Druckausgleich fürs Seitenbild (sRGB in/out, Rechnung linear), siehe buchgeometrie.druckausgleich.
    staerke None = automatisch aus dem Papierton."""
    lin = srgb_zu_linear(np.asarray(img.convert("RGB"), dtype=np.float64) / 255.0)
    aus = linear_zu_srgb(druckausgleich_auto(lin, papier_lin) if staerke is None
                         else druckausgleich(lin, papier_lin, staerke))
    return Image.fromarray(np.clip(np.rint(aus * 255.0), 0, 255).astype(np.uint8))


def klappen_fehler(klappen, breite_mm, seite_w_mm, material, seite=None, seiten=None):
    """Fehlermeldung (str) zu ungültigen Klappen-Angaben, sonst None. seite: Buchseite auf der Klappe (1…seiten)."""
    if klappen not in KLAPPEN:
        return f"Klappen „{klappen}“ unbekannt (erlaubt: {', '.join(KLAPPEN)})."
    if klappen == "aus":
        return None
    if material == "ohne Umschlag":
        return "Klappen brauchen einen Umschlag (Cover „ohne Umschlag“ hat keinen)."
    hoechst = klappen_breite(seite_w_mm, 1)
    if breite_mm is not None and not 0 < breite_mm <= hoechst:
        return f"Klappenbreite {breite_mm:g} mm ungültig: erlaubt sind mehr als 0 bis {hoechst:g} mm (Seitenbreite {seite_w_mm:g} mm)."
    if seite is not None and seiten is not None and not 1 <= seite <= seiten:
        return f"Klappenseite {seite} ungültig: das Buch hat die Seiten 1 bis {seiten}."
    return None


def _klappen_schluessel(opt, seite_w_mm, cj):
    """Job-Schlüssel der Klappenbroschur ohne Prüfung (die Angaben sind schon geprüft); bei „aus“ leer."""
    k, b = opt["klappen"], opt["klappen_breite_mm"]
    if k == "aus":
        return {}
    return dict(klappen=k, klappen_breite_mm=klappen_breite(seite_w_mm) if b is None else b,
                klappen_quelle=klappen_quelle(cj["material"], cj["thickness_mm"]))


def klappen_job(opt, seite_w_mm, seiten=None, cj=None):
    """Job-Schlüssel der Klappenbroschur; bei „aus“ leer (Job bleibt unverändert). Wirft RuntimeError bei ungültigen Angaben.
    ``cj``: schon berechnetes ``cover_job(opt)``."""
    f = klappen_fehler(opt["klappen"], opt["klappen_breite_mm"], seite_w_mm, opt["cover_material"], opt["klappen_seite"], seiten)
    if f:
        raise RuntimeError(f)
    return _klappen_schluessel(opt, seite_w_mm, cj or cover_job(opt))


_klappen_job = klappen_job   # alter Name


def cover_job(opt):
    c = cover_spec(opt["cover_material"], dicke=opt["cover_staerke"], farbe=opt["cover_farbe"], ton=opt["cover_ton"],
                   motiv=opt["cover_motiv"])
    if c["color"] is not None:
        c["color"] = list(c["color"])
    return c


_cover_job = cover_job   # alter Name


def _praegung_bilder(bilder, dpi, tmp, pre=""):
    """Prägung: weich gefiltertes Höhenbild je Deckel (aus den Seitenbildern right/left); liefert die Job-Schlüssel."""
    radius = 0.25 / 25.4 * dpi                                    # Kantenbreite ~0,25 mm
    extra = {}
    for key, img in (("cover_hoehe_png", bilder["right"]), ("cover_hoehe_back_png", bilder["left"])):
        h = praegung_hoehe(np.asarray(img.convert("L"), dtype=np.float64) / 255.0, radius)
        extra[key] = os.path.join(tmp, pre + key + ".png")
        Image.fromarray((h * 65535).astype(np.uint16)).save(extra[key])
    return extra


def _buch_schluessel(book, idx, opt, cj, klappen, dicke_mm):
    """Buchbezogene Job-Schlüssel, die der Einzelrender und die Anordnung gemeinsam haben (Maße, Papier, Bindung, Cover,
    Klappen). Bilder, Szene und Modus kommen vom Aufrufer."""
    return dict(
        page_w_mm=book.page_w_mm, page_h_mm=book.page_h_mm, thickness_mm=dicke_mm, ratio=book.ratio(idx),
        imperfection=opt["imperfection"], bow_mm=opt["bow_mm"] * steifigkeit(opt["grammatur"]), gutter=opt["gutter"],
        loose=opt["loose"], overhang_mm=opt["overhang_mm"], binding=opt["binding"], thread_rows=int(opt["thread_rows"]),
        thread_color=_hex_to_linear(opt["thread_color"]), bogen_pro_lage=int(opt["bogen_pro_lage"]),
        pages_total=len(book.pages), cover_spec=cj,
        paper_color=list(PAPIERTOENE[opt["papierton"]]), paper_rough=OBERFLAECHEN[opt["oberflaeche"]][0],
        paper_spec=OBERFLAECHEN[opt["oberflaeche"]][1], paper_stiff=steifigkeit(opt["grammatur"]),
        paper_trans=durchscheinen(opt["grammatur"]), sheet_mm=blattdicke_mm(opt["grammatur"]), **klappen,
        **klappen_offen(book, idx))


def klappen_offen(book, idx):
    """Wo die Klappe aufgeschlagen sichtbar ist: vorne nur auf dem ersten, hinten nur auf dem letzten Bogen mit Seiten.
    Auf allen anderen liegen umgeblätterte Seiten über ihr. Leere Bögen (Umschlagseiten im Innenbogen) zählen nicht."""
    belegt = [i for i, s in enumerate(book.spreads) if s != (None, None)]
    return dict(klappe_vorne_offen=bool(belegt) and idx == belegt[0], klappe_hinten_offen=bool(belegt) and idx == belegt[-1])


# Zustand eines liegenden Buchs der Anordnung -> (cover, closed_side) der Szene
ANORDNUNG_COVER = {"zu": ("closed", "right"), "hinten": ("closed", "left"), "umgedreht": ("flip", "right"),
                   "offen": ("none", "right")}


def build_book_job(book, idx, opt, tmp, *, dpi, dicke_mm, zu=False, zustand=None, praefix="", ursprung_mm=(0.0, 0.0),
                   drehung_grad=0.0, meldung=""):
    """Job-Eintrag eines Buchs der Anordnung (liegend; ``zustand``: zu = Cover oben, hinten = Rückseite oben,
    umgedreht = Mitte aufgeschlagen mit den Seiten nach unten, offen = Bogen ``idx`` aufgeschlagen; ``zu=True`` ist die
    alte Schreibweise für „zu“): schreibt die
    Seitenbilder (und Klappe/Prägung) mit ``praefix`` in ``tmp`` und liefert die buchbezogenen Job-Schlüssel samt Lage
    (``ursprung_mm``, ``drehung_grad``). ``opt``: Render-Optionen wie für ``render``; ``meldung``: Vorspann für
    Fehlertexte (z. B. „Buch 2: “)."""
    zustand = zustand or ("zu" if zu else "offen")
    cover, seite = ANORDNUNG_COVER[zustand]
    zu = cover != "none"                                                     # Einband von außen: nur die Umschlagseiten
    cj = cover_job(opt)
    try:                        # vor den Seitenbildern: die Klappenseite muss es geben
        klappen = klappen_job(opt, book.page_w_mm, len(book.pages), cj)
    except RuntimeError as e:
        raise RuntimeError(f"{meldung}{e}") from None
    links, rechts = os.path.join(tmp, praefix + "links.png"), os.path.join(tmp, praefix + "rechts.png")
    extra = {}
    if zu:
        bilder = dict(zip(("left", "right"), book.cover_images(dpi)))       # Cover: kein Druckausgleich
        if cj["motif"] == "geprägt":
            extra.update(_praegung_bilder(bilder, dpi, tmp, praefix))
    else:
        bilder = book.turn_images(idx, "none", dpi)
        if opt["klappen_seite"] and opt["klappen"] != "aus":                # Klappe trägt diese Buchseite
            bilder["klappe"] = book.page_image(book.pages[int(opt["klappen_seite"]) - 1], dpi)
        if opt["druckausgleich"] != 0:
            for k in [k for k in ("left", "right", "klappe") if k in bilder]:
                bilder[k] = _druck_ausgleichen(bilder[k], PAPIERTOENE[opt["papierton"]], opt["druckausgleich"])
        if "klappe" in bilder:
            extra["klappe_png"] = os.path.join(tmp, praefix + "klappe.png")
            bilder["klappe"].save(extra["klappe_png"])
    bilder["left"].save(links)
    bilder["right"].save(rechts)
    haptisch = opt["look"] == "haptisch"
    return dict(
        left_png=links, right_png=rechts,
        **_buch_schluessel(book, idx, opt, cj, klappen, dicke_mm),
        cover=cover, frame_fix=cover == "closed", closed_side=seite,
        gutter_thread=opt["binding"] == "faden" and not zu and _lagenmitte(book, idx, 4 * int(opt["bogen_pro_lage"])),
        edge_lift=(1.0 if opt["edge_lift"] is None else opt["edge_lift"]) if haptisch else 0.0,
        turn_side="none", turn_amount=0.5, hand=False, page_map_json=None,
        ursprung_mm=list(ursprung_mm), drehung_grad=float(drehung_grad), **extra)
