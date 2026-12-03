"""Bildfolge Hardcover zu -> Hardcover aufgeklappt (Softcover rechts) -> erster Innenbogen mit umgeklapptem Softcover-Rücken,
und die wählbare Klappenseite (cover.klappen_seite / --klappen-seite).

Schnelle Tests (Job, Einstellungen, Fehlermeldungen) ohne Blender; die Szene prüfen zwei Blender-Tests."""
import json

import pytest

from bindify import cli
from bindify.einstellungen import Einstellungen
from tests.conftest import buch
from tests.test_szene_refactor import _blender, _job_erzeugen

SEITEN = len(buch().pages)


def _job(tmp_path, idx, **opt):
    return json.load(open(_job_erzeugen(tmp_path, idx, **opt), encoding="utf-8"))


# ------------------------------------------------------------------ schnell
def test_hardcover_ist_nur_bogen_1_innen_ohne_klappen(tmp_path):
    job = _job(tmp_path, 0, cover="hardcover", klappen="beide", klappen_seite=3, look="haptisch")
    assert job["hardcover_offen"] is True and job["cover"] == "none"
    assert job["turn_side"] == "none" and "klappen" not in job and "klappe_png" not in job


def test_hardcover_auf_innenbogen_wird_innenansicht(tmp_path):
    job = _job(tmp_path, 1, cover="hardcover")
    assert job["hardcover_offen"] is False and job["cover"] == "none"


def test_klappenseite_auto_ohne_eigenes_bild(tmp_path):
    job = _job(tmp_path, 1, klappen="vorne")
    assert job["klappen"] == "vorne" and "klappe_png" not in job


def test_klappenseite_gewaehlt_bringt_bild_mit(tmp_path):
    job = _job(tmp_path, 1, klappen="vorne", klappen_seite=5)
    assert job["klappe_png"].endswith("klappe.png")


def test_klappenseite_ausserhalb_wird_gemeldet(tmp_path):
    with pytest.raises(RuntimeError, match="Klappenseite 99 ungültig"):
        _job(tmp_path, 1, klappen="vorne", klappen_seite=99)
    assert cli.klappen_fehler("vorne", None, 148, "Graupappe", 0, SEITEN)
    assert cli.klappen_fehler("vorne", None, 148, "Graupappe", SEITEN, SEITEN) is None


def test_einstellungen_reichen_klappenseite_und_hardcover_durch():
    e = Einstellungen()
    e.setzen("cover.klappen", "vorne")
    e.setzen("cover.klappen_seite", 2)
    o = e.als_render_optionen()
    assert (o["klappen"], o["klappen_seite"]) == ("vorne", 2)
    e.setzen("cover.ansicht", "hardcover")
    assert e.als_render_optionen()["cover"] == "hardcover"
    assert e.gesperrt("cover.klappen") == "hardcover_ohne_klappen"
    assert Einstellungen().gesperrt("cover.klappen_seite") == "klappen_aus"


# ------------------------------------------------------------------ Blender
@pytest.mark.blender
def test_szene_hardcover_aufgeklappt(tmp_path):
    job = _job_erzeugen(tmp_path, 0, cover="hardcover", cover_material="Graupappe")
    aus = str(tmp_path / "probe.json")
    _blender(job, "probe", aus)
    namen = {n[2:] for n in json.load(open(aus, encoding="utf-8"))["alle"] if n.startswith("A_")}
    assert {"Hardcover_Deckel", "Hardcover_Vorsatz", "Einband_R"} <= namen
    assert not any("Falzstreifen" in n or "Spiegel" in n for n in namen)
    assert any(n.startswith("Blatt_R_") for n in namen) and not any(n.endswith("_L_0") or n.startswith("Blatt_L") for n in namen)


@pytest.mark.blender
@pytest.mark.parametrize("seite", [None, 5])
def test_szene_klappe_traegt_seitentext(tmp_path, seite):
    opt = dict(klappen="vorne", cover_material="weißer Karton", cover_staerke=0.4)
    if seite:
        opt["klappen_seite"] = seite
    job = _job_erzeugen(tmp_path, 0, **opt)                       # Klappe offen nur am ersten Aufschlag
    aus = str(tmp_path / "druck.json")
    _blender(job, "druck", aus)
    k = json.load(open(aus, encoding="utf-8"))["Klappe_V"]
    assert len(k["materialien"]) == 2 and k["materialien"][1].endswith("Klappendruck_V")
    assert k["bilder"] == ["klappe.png" if seite else "links.png"]
    assert 1 in k["flaechen"] and 0 in k["flaechen"]               # Oberseite bedruckt, Rand und Unterseite Karton
    u0, u1, v0, v1 = k["uv"]
    assert -0.05 <= u0 and u1 <= 1.05 and -0.02 <= v0 and v1 <= 1.02
    assert u1 - u0 == pytest.approx(1 / 3, abs=0.06)               # Standardklappe: ein Drittel der Seitenbreite, am Außenrand
    assert u0 < 0.05                                              # links: Außenrand der Seite = u 0
