"""Klappenbroschur in der Szene (blender_szene.py): Klappen sind da, wo sie sichtbar sind, und durchdringen nichts.

Abstand gemessen am ausgewerteten Netz (BVH, tests/szene_treiber.py "abstand"): Klappe gegen Seiten, Lagen, Umblätter-Blatt,
Einleger und Faden, mindestens 0,2 mm. Je ein knickbares (weißer Karton 0,4 mm: der Umschlag selbst wird eingeschlagen) und
ein starres Material (Graupappe: das äußerste Lagenblatt ist die Klappe).
Ohne Klappe bleibt alles wie vorher: test_szene_refactor (Objektzählung) und test_repro_unveraendert (Pixel)."""
import json
import os

import pytest

import anordnung

from buchgeometrie import klappen_breite
from tests.conftest import buch, fake_blender
from tests.test_szene_refactor import _blender, _job_erzeugen

pytestmark = pytest.mark.blender          # braucht echtes Blender

MATERIAL = {"starr": dict(cover_material="Graupappe"),
            "knickbar": dict(cover_material="weißer Karton", cover_staerke=0.4)}
H = dict(look="haptisch", binding="faden")
LETZTER = 12                                                    # Testbuch: 13 Aufschläge
# Fall: (Bogen-Index, Optionen, erwartete Klappen {Name: Seite})
FAELLE = {
    "auf_bogen1_vorne": (0, dict(klappen="vorne"), {"Klappe_V": -1}),
    "auf_bogen1_beide": (0, dict(klappen="beide", **H), {"Klappe_V": -1}),
    "letzter_bogen_hinten": (LETZTER, dict(klappen="hinten"), {"Klappe_H": 1}),
    "bogen1_umblaettern_hand_einleger": (0, dict(klappen="vorne", turn_side="right", hand=True, insert=True,
                                                 insert_color="#c0392b", look="haptisch"), {"Klappe_V": -1}),
    "letzter_umblaettern_einleger": (LETZTER, dict(klappen="hinten", turn_side="left", insert=True,
                                                   insert_color="#c0392b", look="haptisch"), {"Klappe_H": 1}),
    "auf_bogen1_ueberstand": (0, dict(klappen="vorne", overhang_mm=3.0), {"Klappe_V": -1}),
    "auf_bogen1_maximalbreite": (0, dict(klappen="vorne", klappen_breite_mm=137.9), {"Klappe_V": -1}),
    "mitte_verdeckt": (6, dict(klappen="beide"), {}),
    "nur_cover": (0, dict(cover="closed", klappen="beide"), {"Klappe_V": 0, "Klappe_H": 0}),
    "zu_rueckseite_oben": (0, dict(cover="closed", frame_fix=True, closed_side="left", klappen="vorne", **H), {"Klappe_V": 0}),
    "zu_titel_oben": (0, dict(cover="closed", frame_fix=True, closed_side="right", klappen="vorne", **H), {"Klappe_V": 0}),
    "ganzes_buch_faden": (0, dict(cover="closed", frame_fix=True, klappen="beide", **H), {"Klappe_V": 0, "Klappe_H": 0}),
    "mitte_umgedreht": (0, dict(cover="flip", klappen="beide", **H), {"Klappe_V": 0, "Klappe_H": 0}),
    "stehend": (0, dict(cover="stand", background="white", klappen="beide", **H), {"Klappe_V": 0, "Klappe_H": 0}),
}


@pytest.fixture(scope="module", params=list(MATERIAL))
def material(request):
    return request.param


@pytest.fixture(scope="module")
def messung(tmp_path_factory, testbuch_pdf, material):
    """Fall -> Messung; jeder Fall wird einmal gebaut."""
    cache = {}

    def messe(fall):
        if fall not in cache:
            idx, opt, _ = FAELLE[fall]
            ordner = tmp_path_factory.mktemp("klappe")
            job = _job_erzeugen(ordner, idx, **{**MATERIAL[material], **opt})
            aus = str(ordner / "abstand.json")
            _blender(job, "abstand", aus)
            cache[fall] = json.load(open(aus, encoding="utf-8"))
            cache[fall]["job"] = json.load(open(job, encoding="utf-8"))
        return cache[fall]
    return messe


def test_testbuch_hat_13_aufschlaege():
    assert len(buch().spreads) == LETZTER + 1


@pytest.mark.parametrize("fall", list(FAELLE))
def test_klappen_vorhanden_und_mindestabstand(messung, fall):
    m = messung(fall)
    _, _, erwartet = FAELLE[fall]
    assert sorted(m["klappen"]) == sorted(erwartet), m["klappen"]
    if not erwartet:
        return
    assert m["min"] is not None, "kein Objekt in Reichweite: Test misst nichts"
    assert m["min"] >= 0.2e-3 - 1e-9, f"Klappe {m['min'] * 1000:.3f} mm von {m['naechster']} (alle: {m['pro_objekt']})"


def test_zugeklappt_vorne_unten_wenn_rueckseite_oben(messung):
    """Geschlossen: oben liegt der Titel (vorn) bzw. bei „Rückseite oben“ die hintere Klappe; die vordere liegt dann unten."""
    mitte = lambda m: (m["bbox"][0][2] + m["bbox"][1][2]) / 2
    ref = messung("zu_titel_oben")
    unten = messung("zu_rueckseite_oben")
    cover = ref["job"]["cover_spec"]["thickness_mm"] / 1000
    halb = (2 * cover + ref["job"]["thickness_mm"] / 1000) / 2
    assert mitte(ref) > halb > mitte(unten)


@pytest.mark.parametrize("fall", ["auf_bogen1_vorne", "letzter_bogen_hinten", "nur_cover", "stehend"])
def test_klappe_ohne_geglaetteten_rand(messung, fall):
    """Glatt schattierte Flächen der Klappe knicken nirgends über 35° ab: kein Helligkeitsverlauf vom Blattrand auf die Fläche."""
    assert messung(fall)["glatt_knick"] <= 35.0


@pytest.mark.parametrize("fall", ["auf_bogen1_vorne", "letzter_bogen_hinten", "auf_bogen1_maximalbreite"])
def test_klappe_breite_und_seite(messung, fall):
    """Aufgeschlagen: Klappe liegt am Vorderschnitt der Deckelseite (vorn links, hinten rechts) und ist so breit wie eingestellt."""
    m = messung(fall)
    _, _, erwartet = FAELLE[fall]
    seite = next(iter(erwartet.values()))
    (x0, _, _), (x1, _, _) = m["bbox"]
    w = buch().page_w_mm
    soll = messung(fall)["job"].get("klappen_breite_mm", klappen_breite(w))
    assert (x1 - x0) * 1000 == pytest.approx(soll, abs=2.0)
    assert (x0 < 0) == (seite < 0) and (x1 > 0) == (seite > 0)
    assert abs(x0 if seite < 0 else x1) * 1000 >= w - 1.0          # reicht bis zum Vorderschnitt


def _anordnungsjob(ordner, a):
    """Job einer Anordnung samt Bildern (Blender-Ersatz sichert ihn, statt zu rendern)."""
    ziel = str(ordner / "job")
    code = (
        "import json, os, shutil, sys\n"
        "from PIL import Image\n"
        "src = sys.argv[sys.argv.index('--') + 1]\n"
        f"ziel = {ziel!r}\n"
        "shutil.copytree(os.path.dirname(src), ziel)\n"
        "job = json.load(open(src, encoding='utf-8'))\n"
        "alt = os.path.dirname(src)\n"
        "def neu(v):\n"
        "    if isinstance(v, str) and v.startswith(alt):\n"
        "        return ziel + v[len(alt):]\n"
        "    if isinstance(v, dict):\n"
        "        return {k: neu(w) for k, w in v.items()}\n"
        "    if isinstance(v, list):\n"
        "        return [neu(w) for w in v]\n"
        "    return v\n"
        "json.dump(neu(job), open(os.path.join(ziel, 'job.json'), 'w', encoding='utf-8'))\n"
        "Image.new('RGB', (8, 8)).save(job['out_png'])\n")
    fake = fake_blender(ordner, "fakeblender", code)
    anordnung.render_anordnung(a, str(ordner / "x.png"), qualitaet="Vorschau", pixel=700, blender=fake)
    return os.path.join(ziel, "job.json")


def test_anordnung_mit_klappenbroschueren(tmp_path, testbuch_pdf):
    """Anordnung: jedes Buch baut seine eigenen Klappen (Präfix B01_ ...), ein Buch ohne Klappe bleibt ohne."""
    def buch_(zelle, **einst):
        return {"pdf": testbuch_pdf, "platzierung": "raster", "zelle": zelle, "position_mm": [0, 0], "drehung_grad": 0,
                "zustand": einst.pop("zustand", "zu"), "bogen": einst.pop("bogen", 7), "einstellungen": einst}
    a = {"version": 1, "spalten": 2, "reihen": 2, "abstand_mm": 40, "zugeklappte_zentrieren": False, "mindestabstand_mm": 15,
         "global": {"look": "repro", "hintergrund": "schwarz", "format": "1:1", "seed": 11},
         "buecher": [buch_([0, 0], zustand="offen", bogen=1, klappen="vorne"),
                     buch_([1, 0], klappen="beide", cover_material="weißer Karton", cover_staerke=0.4),
                     buch_([0, 1]),
                     buch_([1, 1], klappen="hinten", cover_material="Leinen")]}
    job = _anordnungsjob(tmp_path, a)
    aus = str(tmp_path / "abstand.json")
    _blender(job, "abstand", aus)
    erg = json.load(open(aus, encoding="utf-8"))["buecher"]
    assert [sorted(e["klappen"]) for e in erg] == [["Klappe_V"], ["Klappe_H", "Klappe_V"], [], ["Klappe_H"]]
    for e in erg:
        assert e["min"] is None or e["min"] >= 0.2e-3 - 1e-9, e


def _messe_einzeln(ordner, idx, job_aendern=None, **opt):
    job = _job_erzeugen(ordner, idx, **opt)
    if job_aendern:
        j = json.load(open(job, encoding="utf-8"))
        job_aendern(j)
        json.dump(j, open(job, "w", encoding="utf-8"))
    aus = str(ordner / "abstand.json")
    _blender(job, "abstand", aus)
    return json.load(open(aus, encoding="utf-8")), json.load(open(job, encoding="utf-8"))


def test_aufgeschlagen_klappe_am_deckelrand_mit_umschlag_ueberstand(tmp_path):
    """Dickes Papier steht 0,9 mm über den Schnitt (Einband ``EX``): die eingeschlagene Klappe sitzt am Rand dieses Deckels,
    nicht 0,9 mm innerhalb, und ist so hoch wie er (Seitenhöhe + 2 × 0,9 mm)."""
    m, job = _messe_einzeln(tmp_path, 0, cover_material="dickes Papier", klappen="vorne")
    assert sorted(m["klappen"]) == ["Klappe_V"]
    (x0, y0, _), (_, y1, _) = m["bbox"]
    ex = job["cover_spec"]["overhang_mm"]
    assert ex == pytest.approx(0.9)
    assert (y1 - y0) * 1000 == pytest.approx(buch().page_h_mm + 2 * ex, abs=0.3)
    assert -x0 * 1000 >= buch().page_w_mm + ex


def test_zugeklappt_ohne_klappenbreite_keine_klappe(tmp_path):
    """Klappenbreite 0 (zu schmales Buch): auch zugeklappt entsteht keine entartete Klappe ohne Fläche."""
    m, _ = _messe_einzeln(tmp_path, 0, lambda j: j.update(klappen_breite_mm=0.0), cover="closed", klappen="beide",
                          **MATERIAL["starr"])
    assert not m["klappen"]
