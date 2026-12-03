"""Step 4 (UPG-01, LOW-01/02): Modulaufteilung ohne Zirkelimporte, Schnittstelle der Kommandozeile (bindify.cli), Szene-Modul."""
import ast
import os
import subprocess
import sys

import pytest

from bindify import cli
from bindify import buch, konstanten, renderer
from tests.conftest import ROOT, buch as _testbuch, fake_blender


def _python(code):
    env = {k: v for k, v in os.environ.items() if k != "PYTHONDONTWRITEBYTECODE"}     # sonst wäre das Flag schon gesetzt
    return subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=env, capture_output=True, text=True,
                          check=True).stdout


def test_kern_module_importieren_die_kommandozeile_nicht():
    """Weder der Renderer noch anordnung, render_dienst oder das Anordnungs-Modell laden das Hauptmodul."""
    ausgabe = _python("import anordnung, bindify.render_dienst, bindify.anordnung_modell, bindify.renderer, sys\n"
                      "print('bindify.cli' in sys.modules)")
    assert ausgabe.strip() == "False"


def test_anordnung_modell_kennt_keinen_main_trick():
    quelle = open(os.path.join(ROOT, "bindify", "anordnung_modell.py"), encoding="utf-8").read()
    assert "__main__" not in quelle and "bindify.cli" not in quelle and "import cli" not in quelle


def test_anordnung_nutzt_keine_privaten_symbole_des_renderers():
    """anordnung.py greift nur auf öffentliche Namen von bindify.renderer/buch zu (kein ``_xyz``)."""
    baum = ast.parse(open(os.path.join(ROOT, "anordnung.py"), encoding="utf-8").read())
    privat = {n.attr for n in ast.walk(baum) if isinstance(n, ast.Attribute) and n.attr.startswith("_")
              and isinstance(n.value, ast.Name) and n.value.id in ("renderer", "buch", "konstanten")}
    assert privat == set()


def test_kommandozeile_reicht_die_schnittstelle_weiter():
    for name in ("Book", "render", "render_buch", "film_finish", "buch_frames", "klappen_fehler", "RenderAbbruch",
                 "hintergrund_fuer_format", "DEFAULTS", "QUALITY", "PIXEL_MIN", "PIXEL_MAX", "KLAPPEN", "INSERT_MM",
                 "EXPORT_FORMATE", "BG_ANZEIGE", "STAND_CAM_DEFAULT", "STAND_LIGHTS_DEFAULT", "MM_PER_PT", "_LAUFEND",
                 "_LAUFEND_LOCK", "_AKTIVE_TMP", "_blender_laufen", "_alte_reste_entfernen", "_alte_reste_gedrosselt",
                 "_beim_beenden_aufraeumen", "_hex_to_linear", "_ENDUNG_FORMAT", "find_blender", "aufloesung", "main",
                 "SCENE_SCRIPT", "HERE"):
        assert hasattr(cli, name), name
    assert cli.Book is buch.Book and cli.render is renderer.render
    assert cli.DEFAULTS is konstanten.DEFAULTS and cli._LAUFEND is renderer._LAUFEND
    assert renderer._blender_laufen is renderer.run_blender and os.path.isfile(konstanten.SCENE_SCRIPT)


def test_low01_bytecode_nur_beim_skriptstart():
    """Als Bibliothek importiert, verändert bindify.cli ``sys.dont_write_bytecode`` nicht; ``python -m bindify`` schon."""
    assert _python("import sys; import bindify.cli; print(sys.dont_write_bytecode)").strip() == "False"
    assert _python("import sys, runpy\n"
                   "sys.argv = ['x', '--help']\n"
                   "try:\n    runpy.run_module('bindify', run_name='__main__')\nexcept SystemExit:\n    pass\n"
                   "print(sys.dont_write_bytecode)").strip().endswith("True")


def test_blender_szene_hat_main_und_nichts_auf_modulebene():
    """``blender_szene.py`` läuft nur über ``main`` unter ``__name__ == "__main__"`` (Blender setzt das für -P)."""
    baum = ast.parse(open(os.path.join(ROOT, "blender_szene.py"), encoding="utf-8").read())
    namen = {n.name for n in baum.body if isinstance(n, ast.FunctionDef)}
    assert {"main", "einrichten", "szene_fertigstellen", "baue_buch", "baue_buecher"} <= namen
    aufrufe = [ast.unparse(n.value.func) for n in baum.body if isinstance(n, ast.Expr) and isinstance(n.value, ast.Call)]
    assert aufrufe == ["sys.path.insert"]                  # sonst kein Aufruf auf Modulebene (nur unter dem __main__-Wächter)
    assert any(isinstance(n, ast.If) and "__main__" in ast.dump(n.test) for n in baum.body)


def test_low02_klappen_pruefung_und_cover_job_einmal_je_render(tmp_path, monkeypatch):
    zaehler = {"klappen_fehler": 0, "cover_job": 0}
    echt_kf, echt_cj = renderer.klappen_fehler, renderer.cover_job

    def kf(*a, **k):
        zaehler["klappen_fehler"] += 1
        return echt_kf(*a, **k)

    def cj(opt):
        zaehler["cover_job"] += 1
        return echt_cj(opt)
    monkeypatch.setattr(renderer, "klappen_fehler", kf)
    monkeypatch.setattr(renderer, "cover_job", cj)
    fake = fake_blender(tmp_path, "fake", "import sys\nsys.exit(1)\n")
    with pytest.raises(RuntimeError, match="Blender-Rendering fehlgeschlagen"):
        renderer.render(_testbuch(), 2, str(tmp_path / "x.png"), blender=fake, quality="Vorschau", klappen="vorne",
                        klappen_seite=2, cover_material="Graupappe")
    assert zaehler == {"klappen_fehler": 1, "cover_job": 1}


def test_cli_ohne_argumente_zeigt_hilfe_statt_alter_oberflaeche():
    """Step 6 (LOW-03): Die tkinter-Oberfläche ist weg; ohne Argumente zeigt die CLI ihre Hilfe und den Weg zur Qt-App."""
    r = subprocess.run([sys.executable, "-m", "bindify"], cwd=ROOT, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0 and "python3 -m bindify_qt" in r.stdout and "--titel" in r.stdout
    assert not hasattr(cli, "run_gui") and not os.path.exists(os.path.join(ROOT, "anordnung_gui.py"))


def test_jeder_blender_start_laeuft_ueber_den_lueftertakt():
    """Bögen, Stehend und Anordnung starten Blender über ``renderer.run_blender`` -> ``plattform.blender_popen``
    (dort hängt ``takt_starten``): die Lüftergrenze gilt für alle Render-Arten. Niemand sonst startet Blender."""
    import inspect
    import anordnung
    import plattform
    from bindify import renderer
    assert "_render_buecher(" in inspect.getsource(anordnung.render_anordnung)
    assert "renderer.run_blender(" in inspect.getsource(anordnung._render_buecher)
    assert "run_blender(" in inspect.getsource(renderer.render)
    assert "plattform.blender_popen(" in inspect.getsource(renderer.run_blender)
    assert "takt_starten(proc)" in inspect.getsource(plattform.blender_popen)
    wurzel = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    for pfad in ["anordnung.py", *(os.path.join(d, f) for d in ("bindify", "bindify_qt")
                                                      for f in os.listdir(os.path.join(wurzel, d)) if f.endswith(".py"))]:
        with open(os.path.join(wurzel, pfad), encoding="utf-8") as f:
            assert "subprocess.Popen([blender" not in f.read().replace(" ", ""), pfad
