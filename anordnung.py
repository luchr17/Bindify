"""Mehrere Broschüren in einer Szene: Dateiformat (*.bindify.json), Prüfung und Render (Host-Seite, ohne bpy).

Eine Anordnung ist ein dict:
  spalten, reihen, abstand_mm, mindestabstand_mm, zugeklappte_zentrieren,
  global: look, hintergrund (schwarz/weiss/weiss-nahtlos/transparent oder die Host-Namen), format, seed, exposure, margin,
          kamera {cam_tilt, cam_turn, fstop}, licht {light_side, light_height, light_az, fill}
  buecher: [{pdf, platzierung "raster"|"frei", zelle [spalte, reihe], position_mm [x, y], drehung_grad,
             zustand "zu"|"hinten"|"umgedreht"|"offen", bogen (1-basiert wie in der Bogenliste), einstellungen {...}}]
`einstellungen` nimmt die Optionen von bindify.renderer.render (cover_material, papierton, grammatur, klappen, klappen_breite_mm, ...), dazu "bindung"
für "binding". Nur liegend: "zu" (Cover oben, Rücken auf der Zellmitte, Buch nach rechts), "hinten" (Rückseite oben,
Buch nach links), "umgedreht" (in der Mitte aufgeschlagen, Seiten nach unten: Cover und Rückseite mit Rücken) oder
"offen" (Bogen aufgeschlagen).
In `laden` sind PDF-Pfade absolut, in der Datei relativ zur Datei (wenn möglich).
"""
import json
import os
import re
import tempfile

from bindify import buch, renderer
from bindify.konstanten import (DEFAULTS, ENDUNG_FORMAT, FREISTELLER, MARGIN, PIXEL_MAX, PIXEL_MIN, QUALITY,
                                hintergrund_fuer_format)
from buchgeometrie import (OBERFLAECHE_ALIASE, PAPIER_ALIASE, anordnung_pruefen, aufloesung, boden_abdunklung, buch_ursprung, buchdicke_mm,
                           oeffnungs_ursprung, ueberstand_mm, zellgroesse, zellmitte)
import plattform

VERSION = 1
HINTERGRUND = {"schwarz": "black", "weiss": "white", "weiß": "white", "weiss-nahtlos": "white_seamless",
               "nahtlos": "white_seamless", "transparent": "transparent"}
EINST_ALIAS = {"bindung": "binding"}
ZUSTAENDE = ("zu", "hinten", "umgedreht", "offen")
PLATZIERUNGEN = ("raster", "frei")
# Szene-Optionen gelten für die ganze Anordnung (aus ``global``), nie je Buch
SZENE = ("look", "format", "background", "seed", "exposure", "margin", "quality", "jpeg_quality", "filmkorn",
         "cam_tilt", "cam_turn", "fstop", "light_side", "light_height", "light_az", "fill")
# Gespeichert wird deutsch (Modell, Oberfläche, ältere Dateien), der Renderer kennt englische Schlüssel
KAMERA_ALIAS = {"neigung": "cam_tilt", "drehung": "cam_turn", "blende": "fstop"}
LICHT_ALIAS = {"seite": "light_side", "hoehe": "light_height", "azimut": "light_az", "aufhellung": "fill"}
SEITE_ALIAS = {"links": "left", "rechts": "right"}
_LAUFWERK = re.compile(r"[A-Za-z]:[/\\]")


def _ist_absolut(pfad):
    """Absolut auf dem aktuellen System oder als Windows-Pfad (Laufwerk, UNC): so gespeicherte Pfade nie umbauen."""
    return os.path.isabs(pfad) or bool(_LAUFWERK.match(pfad)) or pfad.startswith("\\\\")


def laden(pfad):
    """Anordnung lesen. PDF-Pfade werden absolut (relativ zur Datei aufgelöst); fehlende PDFs bleiben als Platzhalter."""
    name = os.path.basename(pfad)
    with open(pfad, encoding="utf-8") as f:
        a = json.load(f)
    if not isinstance(a, dict):
        raise ValueError(f"Anordnung „{name}“ ist keine gültige Anordnungsdatei.")
    if type(a.get("version")) is not int or a["version"] != VERSION:       # true/1.0 sind keine Version 1
        raise ValueError(f"Anordnung „{name}“: Version {a.get('version')} wird nicht unterstützt "
                         f"(erwartet {VERSION}).")
    basis = os.path.dirname(os.path.abspath(pfad))
    if a.get("buecher") is None:                    # "buecher": null wie fehlend
        a["buecher"] = []
    for b in a["buecher"]:
        if not isinstance(b, dict):
            raise ValueError(f"Anordnung „{name}“: ein Buch-Eintrag ist ungültig.")
        if isinstance(b.get("pdf"), str) and b["pdf"]:          # je Datei: PDF oder Bilder einer Bildfolge
            b["pdf"] = buch.TRENNER.join(p if _ist_absolut(p) else os.path.normpath(os.path.join(basis, p))
                                         for p in buch.quelle_pfade(b["pdf"]))
    return a


def _relativ(pfad, basis):
    """Pfad relativ zu ``basis``, wenn möglich; Windows-Pfade (Laufwerk, UNC) auf POSIX bleiben unverändert."""
    if os.name != "nt" and (_LAUFWERK.match(pfad) or pfad.startswith("\\\\")):
        return pfad
    try:
        return os.path.relpath(pfad, basis).replace(os.sep, "/")
    except ValueError:              # Windows: anderes Laufwerk
        return pfad


def speichern(a, pfad):
    """Anordnung schreiben (UTF-8). PDF-Pfade relativ zur Datei, wenn möglich (sonst absolut). Erst in eine
    Nachbardatei, dann ersetzen: ein Fehler lässt die alte Datei unversehrt und keinen Rest zurück."""
    basis = os.path.dirname(os.path.abspath(pfad))
    kopie = json.loads(json.dumps(a))
    kopie["version"] = VERSION
    for b in kopie.get("buecher") or []:
        pdf = b.get("pdf")
        if isinstance(pdf, str) and pdf:                        # je Datei: PDF oder Bilder einer Bildfolge
            b["pdf"] = buch.TRENNER.join(_relativ(p, basis) for p in buch.quelle_pfade(pdf))
    text = json.dumps(kopie, ensure_ascii=False, indent=2)
    fd, tmp = tempfile.mkstemp(prefix=".bindify_", suffix=".tmp", dir=basis)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        try:                        # mkstemp legt 0600 an: Rechte der alten Datei bzw. 0644
            modus = os.stat(pfad).st_mode & 0o777
        except OSError:
            modus = 0o644
        os.chmod(tmp, modus)
        os.replace(tmp, pfad)
    except BaseException:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise


def _setzen(opt, k, v):
    """Wert übernehmen; None überschreibt nur Schlüssel, für die None etwas heißt (Standard None oder Blende aus)."""
    if v is None and DEFAULTS.get(k) is not None and k != "fstop":
        return
    opt[k] = v


def _szene(a):
    """Szene-Optionen der ganzen Anordnung aus ``global`` (deutsche und englische Schlüssel, ältere Dateien eingeschlossen)."""
    g = a.get("global") or {}
    s = {k: DEFAULTS[k] for k in SZENE}
    hg = g.get("hintergrund") or "weiss"                       # null wie fehlend
    s.update(look=g.get("look") or "repro", format=g.get("format") or s["format"],
             background=HINTERGRUND.get(hg, hg))
    for k in ("seed", "exposure", "margin", "quality", "jpeg_quality", "filmkorn", "fstop", "fill"):
        if k in g:
            _setzen(s, k, g[k])
    for tabelle, alias in ((g.get("kamera"), KAMERA_ALIAS), (g.get("licht"), LICHT_ALIAS)):
        for k, v in (tabelle or {}).items():
            k = alias.get(k, k)
            if k == "light_side":
                v = SEITE_ALIAS.get(v, v)
            if k in SZENE:
                _setzen(s, k, v)
    return s


def _optionen(a, eintrag):
    """Render-Optionen eines Buchs: Host-Standard, Szene aus ``global``, dann die eigenen Einstellungen (nur
    Buch-Optionen: Szene-Schlüssel und Unbekanntes werden ignoriert)."""
    opt = dict(DEFAULTS)
    opt.update(_szene(a))
    for k, v in (eintrag.get("einstellungen") or {}).items():
        k = EINST_ALIAS.get(k, k)
        if k in DEFAULTS and k not in SZENE:
            _setzen(opt, k, v)
    opt["papierton"] = PAPIER_ALIASE.get(opt["papierton"], opt["papierton"])
    opt["oberflaeche"] = OBERFLAECHE_ALIASE.get(opt["oberflaeche"], opt["oberflaeche"])
    return opt


def _geometrie(book, eintrag, opt):
    """Maße (mm) eines Buchs für die Raster-Mathematik; Position kommt in zellraster dazu."""
    dicke = opt["thickness_mm"] or buchdicke_mm(len(book.pages), opt["grammatur"])
    # Überstand: Deckelüberstand plus der des dicken Umschlags, beides steht über den Block hinaus
    return dict(seite_w_mm=book.page_w_mm, seite_h_mm=book.page_h_mm, dicke_mm=dicke,
                ueberstand_mm=ueberstand_mm(opt["overhang_mm"], opt["cover_material"]),
                platzierung=eintrag.get("platzierung", "raster"), zelle=eintrag.get("zelle", [0, 0]),
                drehung_grad=eintrag.get("drehung_grad", 0.0), zustand=eintrag.get("zustand", "offen"),
                position_mm=list(eintrag.get("position_mm", [0.0, 0.0])))


def zellraster(a, books, optionen=None):
    """(zw, zh, buecher): Zellgröße und je Buch das Geometrie-dict für buchgeometrie.platz_frei/anordnung_pruefen,
    mit position_mm (Lage des Rückens) und oeffnung_mm (Rücken im aufgeschlagenen Zustand). Rasterbücher werden aus
    ihrer Zelle berechnet, freie behalten position_mm und drehung_grad."""
    opts = optionen or [_optionen(a, e) for e in a["buecher"]]
    geo = [_geometrie(bk, e, o) for bk, e, o in zip(books, a["buecher"], opts)]
    zw, zh = zellgroesse([{k: g[k] for k in ("seite_w_mm", "seite_h_mm", "dicke_mm", "ueberstand_mm")} for g in geo],
                         a.get("abstand_mm", 40))
    for g in geo:
        if g["platzierung"] == "raster":
            s, r = g["zelle"]
            zm = zellmitte(s, r, a["spalten"], a["reihen"], zw, zh)
            g["position_mm"] = list(buch_ursprung(zm, g["seite_w_mm"], g["zustand"],
                                                   a.get("zugeklappte_zentrieren", False), g["ueberstand_mm"]))
            g["oeffnung_mm"] = list(oeffnungs_ursprung(zm))
            g["drehung_grad"] = 0.0
        else:
            g["oeffnung_mm"] = list(g["position_mm"])
    return zw, zh, geo


def _zahl(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def pruefen(a, books=None):
    """Fehlermeldungen: Raster, fehlende PDFs, nicht erlaubte Werte, Konflikte im Raster (leere Liste = in Ordnung).
    Mit ``books`` (die geöffneten Book-Objekte, gleiche Reihenfolge) auch Bogen- und Klappen-Angaben und die Geometrie."""
    buecher = a.get("buecher") or []
    if not buecher:
        return ["Die Anordnung enthält keine Broschüre."]
    fehler = []
    for key, name in (("spalten", "Spalten"), ("reihen", "Reihen")):
        if type(a.get(key)) is not int or a[key] < 1:
            fehler.append(f"{name}: {a.get(key)!r} ungültig (ganze Zahl ab 1).")
    for n, e in enumerate(buecher, 1):
        if not e.get("pdf") or not buch.quelle_vorhanden(e["pdf"]):          # PDF oder Bildfolge
            fehler.append(f"Buch {n}: PDF „{buch.quelle_name(e.get('pdf') or '')}“ nicht gefunden ({e.get('pdf')}).")
        if e.get("zustand", "offen") not in ZUSTAENDE:
            fehler.append(f"Buch {n}: Zustand „{e.get('zustand')}“ wird nicht unterstützt (nur liegend: zu, hinten, umgedreht oder offen; "
                          f"stehend gibt es nur für ein einzelnes Buch).")
        platzierung = e.get("platzierung", "raster")
        if platzierung not in PLATZIERUNGEN:
            fehler.append(f"Buch {n}: Platzierung „{platzierung}“ unbekannt (raster oder frei).")
        elif platzierung == "raster":
            z = e.get("zelle", [0, 0])
            if not (isinstance(z, (list, tuple)) and len(z) == 2 and all(type(i) is int for i in z)):
                fehler.append(f"Buch {n}: Zelle {z!r} ungültig (Spalte und Reihe als ganze Zahlen).")
        else:
            p = e.get("position_mm", [0.0, 0.0])
            if not (isinstance(p, (list, tuple)) and len(p) == 2 and all(_zahl(i) for i in p)):
                fehler.append(f"Buch {n}: Position {p!r} ungültig (x und y in mm).")
        b = e.get("bogen", 1)
        if type(b) is not int or b < 1:
            fehler.append(f"Buch {n}: Bogen {b!r} ungültig (ganze Zahl ab 1).")
    if fehler or books is None:
        return fehler
    for n, (bk, e) in enumerate(zip(books, buecher), 1):
        if e.get("bogen", 1) > len(bk.spreads):
            fehler.append(f"Buch {n}: Bogen {e['bogen']} gibt es nicht (1 bis {len(bk.spreads)}).")
        o = _optionen(a, e)
        f = renderer.klappen_fehler(o["klappen"], o["klappen_breite_mm"], bk.page_w_mm, o["cover_material"],
                                   o["klappen_seite"], len(bk.pages))
        if f:
            fehler.append(f"Buch {n}: {f}")
    if fehler:
        return fehler
    _, _, geo = zellraster(a, books)
    return anordnung_pruefen(geo, a["spalten"], a["reihen"], a.get("mindestabstand_mm", 15))


def _buch_job(n, book, eintrag, opt, geo, dpi, tmp):
    """Job-Eintrag von Buch ``n`` (1-basiert): Bogen und Zustand aus dem Eintrag, Lage aus ``geo``; die Bilder und die
    buchbezogenen Schlüssel kommen aus ``renderer.build_book_job``."""
    idx = int(eintrag.get("bogen", 1)) - 1
    if not 0 <= idx < len(book.spreads):
        raise RuntimeError(f"Buch {n}: Bogen {idx + 1} gibt es nicht (1 bis {len(book.spreads)}).")
    return renderer.build_book_job(book, idx, opt, tmp, dpi=dpi, dicke_mm=geo["dicke_mm"],
                                   zustand=eintrag.get("zustand", "offen"), praefix=f"b{n:02d}_",
                                   ursprung_mm=geo["position_mm"], drehung_grad=geo["drehung_grad"], meldung=f"Buch {n}: ")


def render_anordnung(a, ziel, *, qualitaet="Hoch", pixel=None, on_progress=None, abbrechen=None, blender=None,
                     kodierung=None):
    """Rendert die Anordnung nach `ziel` (PNG, JPEG oder TIFF) und liefert den Zielpfad. Prüft vorher alles und
    verweigert bei Konflikten mit einer klaren Meldung (RuntimeError). `abbrechen`: threading.Event.
    `kodierung`: Größe des JPEGs (``bindify.kodierung.optionen``), ersetzt die JPEG-Qualität der Anordnung."""
    if not a.get("buecher"):
        raise RuntimeError("Die Anordnung enthält keine Broschüre.")
    fehler = pruefen(a)
    if fehler:
        raise RuntimeError("Anordnung nicht renderbar:\n" + "\n".join(fehler))
    ziel = os.path.abspath(ziel)
    ext = os.path.splitext(ziel)[1].lower()
    if ext == ".pdf":
        raise RuntimeError("PDF-Export für Anordnungen gibt es noch nicht (PNG, JPEG, TIFF, WebP oder AVIF wählen).")
    if ext not in ENDUNG_FORMAT:
        raise RuntimeError(f"Dateiformat „{ext}“ wird nicht unterstützt (PNG, JPEG, TIFF, WebP, AVIF)")
    cache = {}
    try:
        for e in a["buecher"]:
            if e["pdf"] not in cache:                       # jedes PDF nur einmal öffnen
                if abbrechen is not None and abbrechen.is_set():
                    raise renderer.RenderAbbruch()
                cache[e["pdf"]] = buch.Book(e["pdf"])
        books = [cache[e["pdf"]] for e in a["buecher"]]
        return _render_buecher(a, books, ziel, ext, qualitaet, pixel, on_progress, abbrechen, blender, kodierung)
    finally:
        for b in cache.values():                            # Handles freigeben (Windows: PDFs bleiben sonst gesperrt)
            b.close()


def _render_buecher(a, books, ziel, ext, qualitaet, pixel, on_progress, abbrechen, blender, kodierung=None):
    fehler = pruefen(a, books)                              # Bogen, Klappen und Geometrie
    if fehler:
        raise RuntimeError("Anordnung nicht renderbar:\n" + "\n".join(fehler))
    opts = [_optionen(a, e) for e in a["buecher"]]
    _, _, geo = zellraster(a, books, opts)
    opt = _szene(a)                                         # Szene gehört der Anordnung, nicht dem ersten Buch
    blender = blender or renderer.find_blender()
    if not blender:
        raise RuntimeError("Blender nicht gefunden. Bitte Blender 5.3 installieren: https://www.blender.org/download/")
    renderer.alte_reste_aufraeumen()
    bg = hintergrund_fuer_format(opt["background"], ext)
    freisteller = bg in FREISTELLER
    breite, samples, dpi = QUALITY[qualitaet]
    kod = dict(kodierung or {})
    min_px = kod.pop("min_pixel", None)
    kod.pop("pdf_verlustfrei", None)
    px = int(pixel or breite)
    if min_px:
        px = max(px, int(min_px))
    px = min(PIXEL_MAX, max(PIXEL_MIN, px))
    dpi = min(600, max(150, round(dpi * px / breite)))
    try:
        res_x, res_y = aufloesung(opt["format"], px)
    except ValueError as e:                                 # freies Format ungültig: vor dem Blender-Start melden
        raise RuntimeError(str(e)) from None
    with renderer.arbeitsordner() as tmp:
        if abbrechen is not None and abbrechen.is_set():
            raise renderer.RenderAbbruch()
        job = dict(
            out_png=os.path.join(tmp, "render.png"), background=bg, look=opt["look"], samples=samples,
            denoise_gpu=qualitaet == "Vorschau",
            res_x=res_x, res_y=res_y, exposure=opt["exposure"], seed=opt["seed"],
            margin=opt["margin"] or MARGIN[opt["look"]],
            cam_tilt=opt["cam_tilt"], cam_turn=opt["cam_turn"], fstop=opt["fstop"],
            light_side=opt["light_side"], light_height=opt["light_height"], light_az=opt["light_az"], fill=opt["fill"],
            floor_albedo=round(0.93 * boden_abdunklung(opt["look"]), 5), shadow_catcher=freisteller,
            buecher=[_buch_job(n, bk, e, o, g, dpi, tmp)
                     for n, (bk, e, o, g) in enumerate(zip(books, a["buecher"], opts, geo), 1)])
        job_path = os.path.join(tmp, "job.json")
        plattform.job_schreiben(job, job_path)
        code, tail = renderer.run_blender(blender, job_path, tmp, abbrechen, on_progress)
        if code != 0 or not os.path.exists(job["out_png"]):
            raise RuntimeError("Blender-Rendering fehlgeschlagen:\n" + "\n".join(tail))
        renderer.film_finish(job["out_png"], ziel, job["seed"], profil=opt["look"],
                             freisteller=bg if freisteller else None, abbrechen=abbrechen, filmkorn=opt["filmkorn"],
                             **{"jpeg_quality": opt["jpeg_quality"], **kod})
        return ziel
