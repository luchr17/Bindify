"""baue_buch (blender_szene.py): ein Buch an eine Lage setzen, ohne das Einzelbuch zu verändern.

Der Pixelvergleich vorher/nachher des Umbaus lief einmalig per Skript (alle Modi, Abweichung auf dem Niveau des
Renderrauschens, siehe Commit). Dauerhaft festgehalten wird hier: Ecken und Objekte (Anzahl je Art, Parent, Präfix) eines
Einzelbuchs bei Ursprung (0, 0) in jedem Modus, dasselbe Buch verschoben und gedreht (jedes Objekt liegt mitgedreht) und
die Lage im gerenderten Bild."""
import json
import math
import os
import re
import subprocess
from collections import Counter

import numpy as np
import pytest
from PIL import Image

from bindify import cli
from tests.conftest import ROOT, buch, fake_blender

pytestmark = pytest.mark.blender          # braucht echtes Blender

TREIBER = os.path.join(ROOT, "tests", "szene_treiber.py")
H = dict(look="haptisch", binding="faden")
# Modus: (Bogen-Index, Host-Optionen)
MODI = {
    "innen": (6, dict(background="black", margin=2.6)),
    "innen_bundfaden": (4, dict(**H)),
    "umblaettern_hand_einleger": (4, dict(look="haptisch", turn_side="right", hand=True, insert=True, insert_color="#c0392b")),
    "umblaettern_links_repro": (7, dict(turn_side="left")),
    "mitte_umgedreht": (0, dict(cover="flip", **H)),
    "stehend": (0, dict(cover="stand", background="white", **H)),
    "ganzes_buch_zu_links": (0, dict(cover="closed", frame_fix=True, closed_side="left", **H)),
    "cover_dickes_papier": (0, dict(cover="closed", cover_material="dickes Papier", **H)),
    "nur_cover": (0, dict(cover="closed")),
}
_FADEN = {"Heftung_#_fib": 7, "Heftung_#_fuzz": 7, "Heftung_#_ply#": 21, "Rueckenlicht": 1}      # Fuzz und Fasern je Faden als ein Kurvenobjekt
_STEH = {"Deckel_L": 1, "Deckel_R": 1, "Falz_L#_#": 3, "Falz_R#_#": 3, "Heftung_L#_fib": 7, "Heftung_L#_fuzz": 7,
         "Heftung_L#_ply#": 21, "Heftung_R#_fib": 7, "Heftung_R#_fuzz": 7, "Heftung_R#_ply#": 21,
         "Rueckenlicht": 1}
# Objekte je Art (Ziffern -> #), vom alten Code vor dem Umbau auf denselben Jobs gezählt (nur Buchobjekte, ohne Wurzel)
ERWARTET = {
    "innen": {"Blatt_L_#": 8, "Blatt_R_#": 8, "Einband_L": 1, "Einband_R": 1, "Lage_L_#": 1, "Lage_R_#": 2},
    "innen_bundfaden": {"Blatt_L_#": 6, "Blatt_R_#": 10, "Bundfaden_fib": 1, "Bundfaden_fib.#": 5, "Bundfaden_fuzz": 1,
                        "Bundfaden_fuzz.#": 5, "Bundfaden_ply#": 3, "Bundfaden_ply#.#": 15, "Einband_L": 1, "Einband_R": 1,
                        "Lage_L_#": 1, "Lage_R_#": 3},
    "umblaettern_hand_einleger": {"Blatt_L_#": 6, "Blatt_R_#": 10, "Einband_L": 1, "Einband_R": 1, "Einleger": 1, "Hand": 1,
                                  "Lage_L_#": 1, "Lage_R_#": 3, "Umblattblatt": 1},
    "umblaettern_links_repro": {"Blatt_L_#": 9, "Blatt_R_#": 8, "Einband_L": 1, "Einband_R": 1, "Lage_L_#": 2, "Lage_R_#": 1,
                                "Umblattblatt": 1},
    "mitte_umgedreht": {"Deckel_L": 1, "Deckel_R": 1, "Falz_L#_#": 3, "Falz_R#_#": 3, "Heftung_L#_fib": 7,
                        "Heftung_L#_fuzz": 7, "Heftung_L#_ply#": 21, "Heftung_R#_fib": 7,
                        "Heftung_R#_fuzz": 7, "Heftung_R#_ply#": 21, "Rueckenlicht": 1},
    "stehend": _STEH,
    "ganzes_buch_zu_links": {"Boden": 1, "Falz_#_#": 6, "Titel": 1, **_FADEN},
    "cover_dickes_papier": {"Boden": 1, "Falz_#_#": 6, "Titel": 1, **_FADEN},
    "nur_cover": {"Block": 1, "Boden": 1, "Rueckenblatt": 1, "Titel": 1},
}


def _job_erzeugen(ordner, idx, book=None, **optionen):
    """Job-Datei, wie der Host sie schreibt: ein Blender-Ersatz sichert den Job samt Seitenbildern, statt zu rendern."""
    ziel = str(ordner / "job")
    code = (
        "import json, os, shutil, sys\n"
        "from PIL import Image\n"
        "src = sys.argv[sys.argv.index('--') + 1]\n"
        f"ziel = {ziel!r}\n"
        "shutil.copytree(os.path.dirname(src), ziel)\n"
        "job = json.load(open(src, encoding='utf-8'))\n"
        "alt = os.path.dirname(src)\n"
        "job = {k: (ziel + v[len(alt):] if isinstance(v, str) and v.startswith(alt) else v) for k, v in job.items()}\n"
        "json.dump(job, open(os.path.join(ziel, 'job.json'), 'w', encoding='utf-8'))\n"
        "Image.new('RGB', (8, 8)).save(job['out_png'].replace(ziel, alt))\n")
    blender = fake_blender(ordner, "fakeblender", code)
    cli.render(book or buch(), idx, str(ordner / "x.png"), blender=blender, quality="Vorschau", pixels=700, **optionen)
    return os.path.join(ziel, "job.json")


@pytest.fixture(scope="module", params=list(MODI))
def modus(request, tmp_path_factory, testbuch_pdf):
    idx, optionen = MODI[request.param]
    return request.param, _job_erzeugen(tmp_path_factory.mktemp("szenejob"), idx, **optionen), ERWARTET[request.param]


@pytest.fixture(scope="module")
def job_innen(tmp_path_factory, testbuch_pdf):
    """Repro, schwarzer Grund, weiter Rand: so liegt auch das gedrehte, verschobene Buch ganz im Bild."""
    return _job_erzeugen(tmp_path_factory.mktemp("szenejob"), 6, background="black", margin=2.6)


def _blender(*args):
    proc = subprocess.run([cli.find_blender(), "-b", "--factory-startup", "-P", TREIBER, "--", *args],
                          capture_output=True, text=True, env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
    assert proc.returncode == 0, proc.stdout[-1500:] + proc.stderr[-1500:]


def _dreh(p, grad, ursprung):
    c, s = math.cos(math.radians(grad)), math.sin(math.radians(grad))
    return [p[0] * c - p[1] * s + ursprung[0], p[0] * s + p[1] * c + ursprung[1], p[2]]


def _art(name):
    return re.sub(r"\d+", "#", name)


def test_ecken_und_objekte_einzelbuch_und_verschoben(tmp_path, modus):
    name, job_pfad, erwartet = modus
    ausgabe = str(tmp_path / "probe.json")
    _blender(job_pfad, "probe", ausgabe)
    d = json.load(open(ausgabe, encoding="utf-8"))
    a, b = d["a"], d["b"]
    # nichts ausserhalb der beiden Bücher: jedes Objekt der Szene hängt an einer Wurzel und trägt deren Präfix
    assert sorted(d["alle"]) == sorted(["A_Buch", "B_Buch"] + a["kinder"] + b["kinder"])
    assert all(n.startswith("A_") for n in a["kinder"]) and all(n.startswith("B_") for n in b["kinder"])
    assert len(a["kinder"]) == len(b["kinder"]) == len(a["objekte"])
    # Objekte je Art wie im Code vor dem Umbau (gezählt auf demselben Job)
    art = Counter(_art(n[2:]) for n in a["kinder"])
    assert {k: art[k] for k in erwartet} == erwartet and sum(art.values()) == sum(erwartet.values()), art
    # Einzelbuch bei (0, 0): nichts verschoben; Ecken umschließen das Buch bis ztop
    assert a["ort"] == [0.0, 0.0, 0.0] and a["drehung"] == 0.0 and a["ztop"] > 0.01
    assert len(a["ecken"]) >= 8 and max(e[2] for e in a["ecken"]) >= a["ztop"] - 1e-12
    if name == "innen":                                       # aufgeschlagen: Rechteck des Einbands, acht Ecken
        job = json.load(open(job_pfad, encoding="utf-8"))
        ex, ey = (job["page_w_mm"] + job["overhang_mm"]) / 1000, (job["page_h_mm"] / 2 + job["overhang_mm"]) / 1000
        erw = {(sx * ex, sy * ey, z) for sx in (-1, 1) for sy in (-1, 1) for z in (0.0, a["ztop"])}
        assert len(a["ecken"]) == 8 and all(min(math.dist(e, w) for w in erw) < 1e-9 for e in a["ecken"])
    # verschoben und um 30° gedreht: Wurzel, Ecken und jedes Objekt (gleicher Seed, gleiche Form) liegen mitgedreht
    assert b["ort"][:2] == pytest.approx([0.05, -0.03]) and b["drehung"] == pytest.approx(math.radians(30))
    assert len(b["ecken"]) == len(a["ecken"])
    for ea, eb in zip(a["ecken"], b["ecken"]):
        assert eb == pytest.approx(_dreh(ea, 30, (0.05, -0.03)), abs=1e-9)
    assert [n[2:] for n in a["kinder"]] == [n[2:] for n in b["kinder"]]
    for n, pa in a["objekte"].items():
        assert b["objekte"][n] == pytest.approx(_dreh(pa, 30, (0.05, -0.03)), abs=1e-6), n
    if name == "innen":
        sa = a["seiten"]
        assert sa == {"left": f"A_Blatt_L_{art['Blatt_L_#'] - 1}", "right": f"A_Blatt_R_{art['Blatt_R_#'] - 1}"}


def _maske(png):
    """Bildpunkte des Buchs (hell gegen schwarzen Grund): Schwerpunkt, Hauptachsenwinkel (Grad, y nach oben), Breite."""
    g = np.asarray(Image.open(png).convert("L"), dtype=float)
    ys, xs = np.nonzero(g > 40)
    x, y = xs - g.shape[1] / 2, g.shape[0] / 2 - ys          # Bildmitte = Weltursprung, y nach oben
    w, v = np.linalg.eigh(np.cov(np.vstack([x, y])))
    return np.array([x.mean(), y.mean()]), math.degrees(math.atan2(v[1, 1], v[0, 1])) % 180, xs.max() - xs.min() + 1


def test_bild_verschoben_und_gedreht(tmp_path, job_innen):
    job = json.load(open(job_innen, encoding="utf-8"))
    bilder = {}
    for name, args in (("ref", (0.0, 0.0, 0.0)), ("lage", (0.05, -0.03, 30.0))):
        job["out_png"] = str(tmp_path / f"{name}.png")
        pfad = str(tmp_path / f"{name}.json")
        json.dump(job, open(pfad, "w", encoding="utf-8"))
        _blender(pfad, "render", *map(str, args))
        bilder[name] = job["out_png"]
    (c0, w0, breite0), (c1, w1, _) = _maske(bilder["ref"]), _maske(bilder["lage"])
    assert w0 == pytest.approx(0.0, abs=2.0) or w0 == pytest.approx(180.0, abs=2.0)     # Rücken senkrecht, Buch liegt waagerecht
    assert w1 == pytest.approx(30.0, abs=3.0)                                           # um 30° gedreht
    px_je_m = breite0 / (2 * (job["page_w_mm"] + job["overhang_mm"]) / 1000)
    soll = np.array([0.05, -0.03]) * px_je_m
    assert np.abs((c1 - c0) - soll).max() < 0.02 * breite0, (c1 - c0, soll)             # um (5 cm, -3 cm) verschoben


# ------------------------------------------------------------------ Step 2: CRIT-04..07
def _ausgabe(tmp_path, job_pfad, modus_name):
    ziel = str(tmp_path / f"{modus_name}.json")
    _blender(job_pfad, modus_name, ziel)
    return json.load(open(ziel, encoding="utf-8"))


@pytest.mark.parametrize("look,idx,optionen", [("repro", 6, {}), ("haptisch", 6, dict(look="haptisch"))])
def test_kamera_hochformat_4zu5_zeigt_das_ganze_buch(tmp_path, testbuch_pdf, look, idx, optionen):
    """CRIT-04: sensor_fit HORIZONTAL; bei Hochformat (4:5) zoomt AUTO sonst um 1/aspect zu nah und schneidet das Buch ab."""
    job_pfad = _job_erzeugen(tmp_path, idx, format="4:5", **optionen)
    job = json.load(open(job_pfad, encoding="utf-8"))
    d = _ausgabe(tmp_path, job_pfad, "kamera")
    assert d["sensor_fit"] == "HORIZONTAL" and d["res"][0] < d["res"][1]
    x, y = d["x"], d["y"]
    assert min(x) >= -0.005 and max(x) <= 1.005 and min(y) >= -0.005 and max(y) <= 1.005, (min(x), max(x), min(y), max(y))
    anteil = 1.0 / job["margin"]
    if look == "repro":                       # Breite bestimmt den Ausschnitt: das Buch belegt 1/margin der Bildbreite
        assert max(x) - min(x) == pytest.approx(anteil, abs=0.02)
    else:                                     # kamera_abstand: die Ecken füllen den Anteil in Breite oder Höhe genau
        voll = max(2 * max(abs(v - 0.5) for v in x), 2 * max(abs(v - 0.5) for v in y))
        assert voll == pytest.approx(anteil, abs=0.02)


def test_buchgroesse_100_haptisch_beruehrt_den_rand(tmp_path, testbuch_pdf):
    """Haptisch, 100 %: die Ecken des Buchs füllen die knappere Bildseite genau und ragen nicht hinaus."""
    job_pfad = _job_erzeugen(tmp_path, 6, format="3:2", look="haptisch", margin=1.0)
    d = _ausgabe(tmp_path, job_pfad, "kamera")
    x, y = d["x"], d["y"]
    assert min(x) >= -0.005 and max(x) <= 1.005 and min(y) >= -0.005 and max(y) <= 1.005, (min(x), max(x), min(y), max(y))
    assert max(max(x) - min(x), max(y) - min(y)) == pytest.approx(1.0, abs=0.02)


def _kurzes_pdf(pfad, seiten):
    import pymupdf
    from tests.testbuch import BREITE, HOEHE
    doc = pymupdf.open()
    for n in range(1, seiten + 1):
        p = doc.new_page(width=BREITE, height=HOEHE)
        p.insert_text((40, 300), f"Seite{n}", fontsize=30, fontname="hebo")
    doc.save(str(pfad))
    doc.close()
    return cli.Book(str(pfad))


@pytest.mark.parametrize("seiten", [24, 12, 16])
def test_mitte_umgedreht_haelften_bleiben_unter_ihrem_deckel(tmp_path, seiten):
    """CRIT-05 / MED-08: keine X-förmige Durchdringung am Rücken und kein Durchstoßen des Deckels: jede Hälfte bleibt auf
    ihrer Seite der Buchmitte, die flachen Lagen liegen höchstens bis zur Unterkante des eigenen Deckels. 24 Seiten = zwei
    Lagen zu je drei Bögen (ungerade); 12/16 Seiten = nur eine Lage (verteilt auf beide Hälften)."""
    book = _kurzes_pdf(tmp_path / "k.pdf", seiten)
    job_pfad = _job_erzeugen(tmp_path, 0, book=book, cover="flip", look="haptisch")
    d = _ausgabe(tmp_path, job_pfad, "geometrie")
    for tag, vorz in (("R", 1), ("L", -1)):
        h = d[tag]
        assert h["anzahl"] > 0, f"Hälfte {tag} ist leer (eine einzelne Lage muss auf beide Hälften verteilt werden)"
        assert vorz * (h["xmin"] if vorz > 0 else h["xmax"]) >= -1e-6, h               # nie über die Mitte hinaus
        assert h["flach_zmax"] <= h["deckel_zmin"] + 1e-4, h                           # kein Durchstoßen des Deckels


def test_biegsamer_umschlag_stehend_uv_deckt_die_ganze_flaeche(tmp_path, testbuch_pdf):
    """CRIT-06: UV des biegsamen Deckels aus dem Gitter, 0..1 in beiden Richtungen und gleichmäßig verteilt (vorher wurde
    mit der Rahmenachse bei d = 0 gerechnet: stehend um etwa das 1,56fache gestreckt, ein Drittel des Motivs abgeschnitten)."""
    job_pfad = _job_erzeugen(tmp_path, 0, cover="stand", cover_material="dickes Papier", background="white", look="haptisch")
    d = _ausgabe(tmp_path, job_pfad, "flexuv")
    assert set(d) == {"Deckel_R", "Deckel_L"}
    for name, e in d.items():
        assert e["u"] == pytest.approx([0.0, 1.0], abs=1e-6) and e["v"] == pytest.approx([0.0, 1.0], abs=1e-6), (name, e)
        schritte = [b - a for a, b in zip(e["u_werte"], e["u_werte"][1:])]
        assert len(e["u_werte"]) == 29 and max(schritte) - min(schritte) < 1e-5, name
        assert e["flaechen"] == 28 * 36


@pytest.mark.parametrize("seite", ["right", "left"])
def test_pdf_export_umblaettern_behaelt_den_text_der_festen_seite(tmp_path, seite):
    """CRIT-07: „Druck_Umblatt“ überschreibt die Seitenzuordnung nicht mehr; der Text der festen Seiten bleibt durchsuchbar
    und liegt auf der richtigen Bildhälfte (beim Umblättern zeigen die festen Seiten die Nachbarbögen)."""
    import pymupdf
    pdf = tmp_path / "w.pdf"
    doc = pymupdf.open()
    from tests.testbuch import BREITE, HOEHE
    for n in range(1, 7):
        p = doc.new_page(width=BREITE, height=HOEHE)
        p.insert_text((40, 300), {2: "Linkswort", 5: "Rechtswort"}.get(n, f"Seite{n}"), fontsize=30, fontname="hebo")
    doc.save(str(pdf))
    doc.close()
    book = cli.Book(str(pdf))                    # Bögen: (-, S1) (S2, S3) (S4, S5) (S6, -)
    ziel = tmp_path / "t.pdf"
    # rechts umblättern bei Bogen 2: feste Seiten S. 2 links und S. 5 (Bogen 3 rechts) rechts; links umblättern bei Bogen 3: S. 2 und S. 5
    cli.render(book, 1 if seite == "right" else 2, str(ziel), quality="Vorschau", pixels=1200, turn_side=seite, turn_amount=0.88,
                        background="white")
    with pymupdf.open(str(ziel)) as out:
        page = out[0]
        wort, rechts = ("Rechtswort", True) if seite == "right" else ("Linkswort", False)   # die jeweils freiliegende feste Seite
        treffer = page.search_for(wort)
        assert len(treffer) == 1, f"{wort} nicht durchsuchbar"
        assert ((treffer[0].x0 + treffer[0].x1) / 2 > page.rect.width / 2) == rechts
