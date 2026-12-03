import json
import os
import subprocess

import pytest

import plattform


def _blender(ordner, name):
    p = ordner / name / "blender.exe"
    p.parent.mkdir(parents=True)
    p.write_text("")
    return str(p)


def test_find_blender_windows_neueste_version_numerisch(tmp_path):
    pf = tmp_path / "Program Files"
    _blender(pf / "Blender Foundation", "Blender 4.4")
    neu = _blender(pf / "Blender Foundation", "Blender 5.10")
    _blender(pf / "Blender Foundation", "Blender 5.3")
    assert plattform.find_blender("Windows", {"ProgramFiles": str(pf)}) == neu          # 5.10 > 5.3, nicht alphabetisch


def test_find_blender_windows_fallback_which_und_leer(tmp_path, monkeypatch):
    monkeypatch.setattr(plattform.shutil, "which", lambda n: r"C:\Tools\blender.exe")
    assert plattform.find_blender("Windows", {"ProgramFiles": str(tmp_path / "leer")}) == r"C:\Tools\blender.exe"
    monkeypatch.setattr(plattform.shutil, "which", lambda n: None)
    assert plattform.find_blender("Windows", {"ProgramFiles": str(tmp_path / "leer")}) == ""
    assert plattform.find_blender("Linux", {}) == ""


def test_find_blender_macos_benutzer_applications(tmp_path, monkeypatch):
    mac = tmp_path / "Applications" / "Blender.app" / "Contents" / "MacOS" / "Blender"
    mac.parent.mkdir(parents=True)
    mac.write_text("")
    monkeypatch.setattr(plattform.shutil, "which", lambda n: None)
    echt = os.path.exists
    monkeypatch.setattr(plattform.os.path, "exists", lambda p: not p.startswith("/Applications") and echt(p))   # kein System-Blender
    assert plattform.find_blender("Darwin", {}, home=str(tmp_path)) == str(mac)


@pytest.mark.skipif(os.name == "nt", reason="macOS-/Linux-Pfade mit / nur auf POSIX prüfbar")
def test_find_blender_macos_und_linux(tmp_path, monkeypatch):
    monkeypatch.setattr(plattform.os.path, "exists", lambda p: p.endswith("Blender.app/Contents/MacOS/Blender"))
    assert plattform.find_blender("Darwin", {}).endswith("Blender.app/Contents/MacOS/Blender")
    monkeypatch.setattr(plattform.os.path, "exists", lambda p: False)
    monkeypatch.setattr(plattform.shutil, "which", lambda n: "/usr/bin/blender")
    assert plattform.find_blender("Linux", {}) == "/usr/bin/blender"
    assert plattform.find_blender("Darwin", {}) == "/usr/bin/blender"


def test_laufende_kommandozeilen_fehler_ergibt_none(monkeypatch):
    def kaputt(*a, **k):
        raise FileNotFoundError("ps")
    monkeypatch.setattr(plattform.subprocess, "run", kaputt)
    for system in ("Darwin", "Windows", "Linux"):
        assert plattform.laufende_kommandozeilen(system) is None


def test_laufende_kommandozeilen_befehl_je_system(monkeypatch):
    gesehen = []

    def fake(cmd, **k):
        gesehen.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, stdout="prozess a\nprozess b\n")
    monkeypatch.setattr(plattform.subprocess, "run", fake)
    assert plattform.laufende_kommandozeilen("Darwin") == "prozess a\nprozess b\n"
    assert gesehen[0][:2] == ["ps", "-axo"]
    plattform.laufende_kommandozeilen("Windows")
    assert gesehen[1][0].lower().startswith("powershell") and "CommandLine" in " ".join(gesehen[1])


def test_waehle_geraet_reihenfolge():
    assert plattform.waehle_geraet({"CUDA": 1, "OPTIX": 1, "CPU": 1}) == "OPTIX"
    assert plattform.waehle_geraet({"HIP": 2, "CUDA": 0}) == "HIP"
    assert plattform.waehle_geraet({"METAL": 1, "CUDA": 1}) == "METAL"
    assert plattform.waehle_geraet({"CPU": 4}) is None and plattform.waehle_geraet({}) is None
    assert plattform.waehle_geraet({"ONEAPI": 1}) == "ONEAPI"


def test_schrift_je_system():
    assert plattform.monospace_schrift("Darwin") == "Menlo"
    assert plattform.monospace_schrift("Windows") == "Consolas"
    assert plattform.monospace_schrift("Linux") == "TkFixedFont"


def test_job_json_mit_umlaut_und_leerzeichen(tmp_path):
    ziel = tmp_path / "Jürgen Müller" / "Mein Buch.json"
    ziel.parent.mkdir()
    job = {"left_png": str(ziel.parent / "Seite äöü.png")}
    plattform.job_schreiben(job, str(ziel))
    assert "Jürgen" in ziel.read_text(encoding="utf-8")                  # nicht als \u00fc maskiert
    assert json.loads(ziel.read_text(encoding="utf-8")) == job


def test_cpu_hinweis_wird_gemeldet(tmp_path, monkeypatch):
    from bindify import cli
    from bindify import renderer as renderer_modul
    from tests.testbuch import erzeuge_testbuch
    from tests.conftest import fake_blender
    fake = fake_blender(tmp_path, "fake", 'print("Blender 5.3")\nprint("GERAET: CPU", flush=True)\nraise SystemExit(1)\n')
    meldungen = []
    monkeypatch.setattr(renderer_modul, "CPU_HINWEIS", lambda: meldungen.append("cpu"))
    book = cli.Book(erzeuge_testbuch(tmp_path / "t.pdf"))
    with pytest.raises(RuntimeError):
        cli.render(book, 3, str(tmp_path / "o.png"), quality="Vorschau", blender=str(fake))
    assert meldungen == ["cpu"]
    fake = fake_blender(tmp_path, "fake2", 'print("GERAET: METAL", flush=True)\nraise SystemExit(1)\n')
    with pytest.raises(RuntimeError):
        cli.render(book, 3, str(tmp_path / "o.png"), quality="Vorschau", blender=str(fake))
    assert meldungen == ["cpu"]                                      # GPU: kein Hinweis


def test_config_datei_je_system(tmp_path):
    home = tmp_path / "home"
    neu = plattform.config_datei("zuletzt.json", system="Darwin", env={}, home=str(home))
    assert neu == str(home / "Library" / "Application Support" / "Bindify" / "zuletzt.json")
    assert not os.path.exists(neu)                                                 # nur der Pfad, nichts angelegt
    assert plattform.config_datei("x.json", system="Windows", env={"APPDATA": str(tmp_path / "ad")}, home=str(home)) == str(tmp_path / "ad" / "Bindify" / "x.json")
    assert plattform.config_datei("x.json", system="Linux", env={}, home=str(home)) == str(home / ".config" / "Bindify" / "x.json")
