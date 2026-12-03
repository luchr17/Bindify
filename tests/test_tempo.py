"""Render-Tempo: Plattform-Logik, Einstellung, Popen-Aufbau, CLI. Ohne echtes Blender."""
import json
import os
import subprocess
import sys

import pytest

from bindify import cli
import plattform
from bindify.einstellungen import FELDER, Einstellungen
from bindify.texte import TEXTE, WERTNAMEN_FELD
from tests.conftest import fake_blender

IDLE, BELOW = 0x40, 0x4000


@pytest.fixture(autouse=True)
def tempo_zuruecksetzen():
    yield
    plattform.tempo_setzen("normal")


# ------------------------------------------------------------------ plattform.tempo_start
def test_schnell_ist_wie_bisher_auf_jedem_system():
    for system in ("Darwin", "Windows", "Linux"):
        assert plattform.tempo_start("schnell", system) == ([], [], {})


def test_leise_macos_background_und_effizienzkerne():
    vor, args, kw = plattform.tempo_start("leise", "Darwin", kerne=10, effizienz=4)
    assert vor == ["taskpolicy", "-b"]
    assert args == ["-t", "4"]
    assert kw == {}


def test_leise_macos_ohne_effizienzkerne_faellt_auf_2(monkeypatch):
    monkeypatch.setattr(plattform, "effizienzkerne", lambda: None)             # Intel-Mac: sysctl liefert nichts
    assert plattform.tempo_start("leise", "Darwin", kerne=8, effizienz=None)[1] == ["-t", "2"]
    assert plattform.tempo_start("leise", "Darwin", kerne=8, effizienz=0)[1] == ["-t", "2"]


def test_leise_windows_idle_prioritaet_und_halbe_kerne():
    vor, args, kw = plattform.tempo_start("leise", "Windows", kerne=12)
    assert vor == []
    assert args == ["-t", "6"]
    assert kw == {"creationflags": IDLE}


def test_leise_linux_nice_19_und_halbe_kerne_mindestens_1():
    assert plattform.tempo_start("leise", "Linux", kerne=8) == (["nice", "-n", "19"], ["-t", "4"], {})
    assert plattform.tempo_start("leise", "Linux", kerne=1)[1] == ["-t", "1"]


def test_normal_hat_niedrigere_prioritaet_als_die_oberflaeche_aber_alle_threads():
    assert plattform.tempo_start("normal", "Darwin") == (["nice", "-n", "10"], [], {})
    assert plattform.tempo_start("normal", "Linux") == (["nice", "-n", "10"], [], {})
    assert plattform.tempo_start("normal", "Windows") == ([], [], {"creationflags": BELOW})


def test_unbekanntes_tempo_wirft():
    with pytest.raises(ValueError):
        plattform.tempo_start("turbo", "Linux")
    with pytest.raises(ValueError):
        plattform.tempo_setzen("turbo")


def test_effizienzkerne_liest_sysctl(monkeypatch):
    monkeypatch.setattr(plattform.subprocess, "run",
                        lambda *a, **k: subprocess.CompletedProcess(a[0], 0, stdout="4\n"))
    assert plattform.effizienzkerne() == 4

    def kaputt(*a, **k):
        raise OSError
    monkeypatch.setattr(plattform.subprocess, "run", kaputt)
    assert plattform.effizienzkerne() is None


# ------------------------------------------------------------------ laufender Prozess
def _laufend_aufzeichnen(monkeypatch, nice_fehler=()):
    """subprocess.run und os.setpriority mitschreiben; nice-Werte in ``nice_fehler`` scheitern wie ohne root."""
    aufrufe = []
    monkeypatch.setattr(plattform.subprocess, "run", lambda cmd, **k: aufrufe.append(cmd))

    def nice(art, pid, wert):
        if wert in nice_fehler:
            raise PermissionError(13, "Permission denied")
        aufrufe.append(("nice", pid, wert))
    monkeypatch.setattr(plattform.os, "setpriority", nice, raising=False)    # Windows kennt beides nicht
    monkeypatch.setattr(plattform.os, "PRIO_PROCESS", 0, raising=False)
    return aufrufe


@pytest.mark.parametrize("tempo, erwartet", [
    ("leise", [["taskpolicy", "-b", "-p", "123"]]),                          # macOS leise: nur QoS, wie beim Start
    ("normal", [["taskpolicy", "-B", "-p", "123"], ("nice", 123, 10)]),
    ("schnell", [["taskpolicy", "-B", "-p", "123"], ("nice", 123, 0)]),
])
def test_tempo_laufend_macos_qos_und_nice(monkeypatch, tempo, erwartet):
    aufrufe = _laufend_aufzeichnen(monkeypatch)
    assert plattform.tempo_laufend(123, tempo, "Darwin") is True
    assert aufrufe == erwartet


@pytest.mark.parametrize("tempo, nice", [("leise", 19), ("normal", 10), ("schnell", 0)])
def test_tempo_laufend_linux_nur_nice(monkeypatch, tempo, nice):
    aufrufe = _laufend_aufzeichnen(monkeypatch)
    assert plattform.tempo_laufend(7, tempo, "Linux") is True
    assert aufrufe == [("nice", 7, nice)]


def test_tempo_laufend_hoehere_prioritaet_ohne_root_gilt_erst_spaeter(monkeypatch):
    """Normal → Schnell senkt nice 10 → 0: ohne root verboten. QoS wird trotzdem gesetzt, Ergebnis False."""
    aufrufe = _laufend_aufzeichnen(monkeypatch, nice_fehler=(0,))
    assert plattform.tempo_laufend(5, "schnell", "Darwin") is False
    assert aufrufe == [["taskpolicy", "-B", "-p", "5"]]


@pytest.mark.parametrize("alt, neu", [("leise", "normal"), ("normal", "leise"), ("normal", "schnell"),
                                      ("schnell", "normal"), ("schnell", "leise"), ("leise", "schnell")])
def test_tempo_laufend_jeder_wechsel_nimmt_das_neue_tempo(monkeypatch, alt, neu):
    aufrufe = _laufend_aufzeichnen(monkeypatch)
    plattform.tempo_setzen(alt)
    plattform.tempo_setzen(neu)
    plattform.tempo_laufend(9, system="Darwin")                 # ohne tempo: das aktuelle plattform.TEMPO
    assert aufrufe[0] == ["taskpolicy", "-b" if neu == "leise" else "-B", "-p", "9"]
    assert aufrufe[1:] == ([] if neu == "leise" else [("nice", 9, {"normal": 10, "schnell": 0}[neu])])


def test_tempo_laufend_windows_tut_nichts(monkeypatch):
    monkeypatch.setattr(plattform.subprocess, "run", lambda *a, **k: pytest.fail("darf nichts starten"))
    monkeypatch.setattr(plattform.os, "setpriority", lambda *a: pytest.fail("darf nichts ändern"), raising=False)
    assert plattform.tempo_laufend(1, "leise", "Windows") is False


def test_naechster_blender_start_nimmt_neues_tempo(monkeypatch):
    """Ganzes Buch und Warteschlange starten je Bogen einen eigenen Blender: der nimmt das dann gültige Tempo."""
    gestartet = []

    class Proc:
        pid = 1

        def poll(self):
            return 0
    gelaufen = []
    monkeypatch.setattr(plattform.subprocess, "Popen", lambda cmd, **k: gestartet.append(cmd) or Proc())
    monkeypatch.setattr(plattform.subprocess, "run", lambda cmd, **k: gelaufen.append(cmd))
    monkeypatch.setattr(plattform, "takt_starten", lambda proc, system=None: None)
    monkeypatch.setattr(plattform, "effizienzkerne", lambda: 4)
    monkeypatch.setattr(plattform.platform, "system", lambda: "Darwin")
    plattform.tempo_setzen("leise")
    plattform.blender_popen("blender", ["-b", "szene.blend"])
    assert gelaufen == []                                            # Leise bleibt auf den Effizienzkernen
    plattform.tempo_setzen("schnell")
    plattform.blender_popen("blender", ["-b", "szene.blend"])
    assert gestartet == [["taskpolicy", "-b", "blender", "-b", "-t", "4", "szene.blend"], ["blender", "-b", "szene.blend"]]
    assert gelaufen == [["taskpolicy", "-B", "-p", "1"]]             # Normal/Schnell: App-Nap-Erbe aufheben


# ------------------------------------------------------------------ blender_popen
def _argv_fake(tmp_path):
    ziel = tmp_path / "argv.json"
    fake = fake_blender(tmp_path, "fake_blender",
                        f'import json, sys\njson.dump(sys.argv[1:], open(r"{ziel}", "w"))\n')
    return fake, ziel


def test_blender_popen_startet_mit_aktuellem_tempo(tmp_path):
    fake, ziel = _argv_fake(tmp_path)
    plattform.tempo_setzen("schnell")
    p = plattform.blender_popen(fake, ["-b", "--", "job"], stdout=subprocess.PIPE, text=True)
    p.wait()
    assert json.loads(ziel.read_text()) == ["-b", "--", "job"]


@pytest.mark.skipif(sys.platform == "win32", reason="nice/taskpolicy gibt es nur auf POSIX")
def test_blender_popen_leise_haengt_threads_vor_die_argumente(tmp_path):
    fake, ziel = _argv_fake(tmp_path)
    plattform.tempo_setzen("leise")
    p = plattform.blender_popen(fake, ["-b", "--", "job"], stdout=subprocess.PIPE, text=True)
    assert p.wait() == 0
    argv = json.loads(ziel.read_text())
    assert argv[0] == "-b" and argv[1] == "-t" and argv[3:] == ["--", "job"]


def test_blender_popen_baut_kommando_und_flags_zusammen(monkeypatch):
    gesehen = {}
    monkeypatch.setattr(plattform.subprocess, "Popen", lambda cmd, **kw: gesehen.update(cmd=cmd, kw=kw))
    monkeypatch.setattr(plattform.platform, "system", lambda: "Windows")
    monkeypatch.setattr(plattform.os, "cpu_count", lambda: 8)
    plattform.tempo_setzen("leise")
    plattform.blender_popen("B.exe", ["-b", "-P", "s.py"], stdout=1)
    assert gesehen["cmd"] == ["B.exe", "-b", "-t", "4", "-P", "s.py"]
    assert gesehen["kw"]["creationflags"] == 0x08000000 | IDLE     # kein Konsolenfenster + Idle
    assert gesehen["kw"]["stdout"] == 1


def test_render_nutzt_blender_popen_mit_tempo(tmp_path, testbuch_pdf, monkeypatch):
    """Das Tempo gilt beim Start des Blender-Prozesses (nächster Bogen im Ganzen Buch nimmt das neue)."""
    from tests.conftest import buch
    gesehen = []
    echt = plattform.blender_popen
    monkeypatch.setattr(plattform, "blender_popen", lambda *a, **k: gesehen.append(plattform.TEMPO) or echt(*a, **k))
    fake = fake_blender(tmp_path, "fb", "import sys\nsys.exit(1)\n")
    for t in ("leise", "schnell"):
        plattform.tempo_setzen(t)
        with pytest.raises(RuntimeError):
            cli.render(buch(), 0, str(tmp_path / "x.png"), quality="Vorschau", blender=fake)
    assert gesehen == ["leise", "schnell"]


# ------------------------------------------------------------------ Einstellung
def test_feld_export_tempo():
    m = FELDER["export.tempo"]
    assert (m.art, m.standard, m.werte, m.pro_bogen) == ("auswahl", "normal", ("leise", "normal", "schnell"), False)
    assert "export.tempo" in TEXTE and set(WERTNAMEN_FELD["export.tempo"]) == set(m.werte)


def test_tempo_runde_hin_und_zurueck():
    e = Einstellungen()
    e.setzen("export.tempo", "leise")
    neu = Einstellungen()
    neu.aus_dict(json.loads(json.dumps(e.als_dict())))
    assert neu.export.tempo == "leise"
    with pytest.raises(ValueError):
        e.setzen("export.tempo", "turbo")


def test_altes_projekt_ohne_tempo_ist_normal():
    d = Einstellungen().als_dict()
    del d["werte"]["export.tempo"]
    e = Einstellungen()
    e.setzen("export.tempo", "leise")
    e.aus_dict(d)
    assert e.export.tempo == "normal"


def test_tempo_aendert_die_render_optionen_nicht():
    """Gleiches Bild: Optionen (und damit Vorschau-Caches, ETA-Schlüssel) bleiben gleich."""
    a, b = Einstellungen(), Einstellungen()
    b.setzen("export.tempo", "leise")
    assert a.als_render_optionen(0) == b.als_render_optionen(0)
    assert a.als_render_optionen(None, "Vorschau") == b.als_render_optionen(None, "Vorschau")
    assert a.als_stehend_optionen() == b.als_stehend_optionen()


# ------------------------------------------------------------------ CLI
def _cli(monkeypatch, tmp_path, testbuch_pdf, *args):
    monkeypatch.setattr(cli, "render", lambda book, idx, out, **kw: out)
    monkeypatch.setattr(sys, "argv", ["bindify", testbuch_pdf, "-o", str(tmp_path / "x.png"), *args])
    cli.main()


def test_cli_tempo_setzt_plattform_tempo(monkeypatch, tmp_path, testbuch_pdf):
    _cli(monkeypatch, tmp_path, testbuch_pdf, "--tempo", "leise")
    assert plattform.TEMPO == "leise"


def test_cli_ohne_tempo_bleibt_normal(monkeypatch, tmp_path, testbuch_pdf):
    _cli(monkeypatch, tmp_path, testbuch_pdf)
    assert plattform.TEMPO == "normal"


def test_cli_tempo_ungueltig(monkeypatch, tmp_path, testbuch_pdf):
    with pytest.raises(SystemExit):
        _cli(monkeypatch, tmp_path, testbuch_pdf, "--tempo", "turbo")
