"""Step 3 (Plattform): Takt-Regler (HIGH-07), Prozessliste (HIGH-08), AppleSMC (MED-18), Blender-Suche und
-Version (LOW-09, LOW-26). POSIX-only Tests sind markiert, HIGH-08 läuft mit Mocks überall."""
import math
import os
import signal
import subprocess
import sys
import tempfile
import threading
import time
import warnings

import pytest

from bindify import cli
from bindify import renderer as renderer_modul
import plattform

posix = pytest.mark.skipif(os.name == "nt", reason="SIGSTOP/SIGCONT/SIGTERM-Verhalten nur POSIX")


@pytest.fixture(autouse=True)
def zuruecksetzen(monkeypatch):
    yield
    plattform.tempo_setzen("normal")


class FakeProc:
    def __init__(self):
        self.signale, self.ende = [], None

    def poll(self):
        return self.ende

    def send_signal(self, sig):
        self.signale.append(sig)


def _zustand(pid):
    return subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True).stdout.strip()


def _bis(bed, s=10):
    ende = time.time() + s
    while time.time() < ende and not bed():
        time.sleep(0.02)
    return bed()


# ------------------------------------------------------------------ HIGH-07
def test_high07_getaktet_wird_nur_unter_sperre_geaendert(monkeypatch):
    zaehler = []

    class Sperre:
        def __enter__(self):
            zaehler.append("rein")

        def __exit__(self, *a):
            zaehler.append("raus")
    monkeypatch.setattr(plattform, "_GETAKTET_LOCK", Sperre())
    p = FakeProc()
    p.ende = 0                                           # sofort zu Ende: Thread räumt gleich wieder auf
    plattform.takt_starten(p, "Linux").join(5)
    assert zaehler == ["rein", "raus", "rein", "raus"] and p not in plattform._GETAKTET


def test_high07_kein_sigstop_nach_tempowechsel_waehrend_der_luefterabfrage():
    plattform.tempo_setzen("leise")
    p = FakeProc()

    class Regler:
        def pause(self):
            plattform.tempo_setzen("normal")             # Nutzer wechselt, während der Lüfter gelesen wird
            return 6

    plattform.takt_zyklus(p, Regler(), lambda proc, s, b: True)
    assert p.signale == []                               # nie angehalten


def test_high07_kein_sigstop_bei_beendetem_prozess_nach_der_abfrage():
    plattform.tempo_setzen("leise")
    p = FakeProc()

    class Regler:
        def pause(self):
            p.ende = 0
            return 6
    plattform.takt_zyklus(p, Regler(), lambda proc, s, b: True)
    assert p.signale == []


@posix
def test_high07_sigstop_dauer_ist_gedeckelt():
    plattform.tempo_setzen("leise")
    p, waren = FakeProc(), []

    class Regler:
        def pause(self):
            return 30                                    # AUS_MAX: länger als erlaubt

    plattform.takt_zyklus(p, Regler(), lambda proc, s, b: waren.append(s) or True)
    assert waren == [plattform.AN_S, plattform.STOP_MAX_S]
    assert p.signale == [signal.SIGSTOP, signal.SIGCONT]


@posix
def test_high07_sigterm_setzt_angehaltenen_prozess_fort_und_beendet_ueber_systemexit():
    proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    plattform._GETAKTET.add(proc)
    try:
        os.kill(proc.pid, signal.SIGSTOP)
        assert _bis(lambda: _zustand(proc.pid).startswith("T"))
        with pytest.raises(SystemExit) as e:             # SystemExit statt Selbst-SIGTERM: finally und atexit laufen
            plattform._sigterm_fortsetzen(signal.SIGTERM, None)
        assert e.value.code == 128 + signal.SIGTERM
        assert _bis(lambda: not _zustand(proc.pid).startswith("T")), "Blender blieb angehalten"
    finally:
        plattform._GETAKTET.discard(proc)
        proc.kill()
        proc.wait()


@posix
def test_high07_sigterm_handler_nur_im_hauptthread_und_nur_ohne_fremden_handler(monkeypatch):
    gesetzt = []
    monkeypatch.setattr(plattform.signal, "signal", lambda sig, h: gesetzt.append((sig, h)))
    monkeypatch.setattr(plattform.signal, "getsignal", lambda sig: signal.SIG_DFL)
    plattform._sigterm_einrichten()
    assert gesetzt == [(signal.SIGTERM, plattform._sigterm_fortsetzen)]
    gesetzt.clear()
    monkeypatch.setattr(plattform.signal, "getsignal", lambda sig: print)      # jemand anderes behandelt SIGTERM
    plattform._sigterm_einrichten()
    assert gesetzt == []
    monkeypatch.setattr(plattform.signal, "getsignal", lambda sig: signal.SIG_DFL)
    t = threading.Thread(target=plattform._sigterm_einrichten)                 # Nebenthread: signal.signal ginge nicht
    t.start()
    t.join()
    assert gesetzt == []


# ------------------------------------------------------------------ HIGH-08
def test_high08_powershell_ohne_konsolenfenster_ps_ohne_flags(monkeypatch):
    gesehen = []

    def fake(cmd, **k):
        gesehen.append((cmd, k))
        return subprocess.CompletedProcess(cmd, 0, stdout="x")
    monkeypatch.setattr(plattform.subprocess, "run", fake)
    plattform.laufende_kommandozeilen("Windows")
    plattform.laufende_kommandozeilen("Darwin")
    assert gesehen[0][1]["creationflags"] == plattform._OHNE_FENSTER == 0x08000000
    assert "creationflags" not in gesehen[1][1]            # auf POSIX ist der Parameter sogar ein Fehler


@pytest.mark.parametrize("fehler", [OSError("weg"), subprocess.TimeoutExpired("ps", 20),
                                    subprocess.CalledProcessError(1, "ps")])
def test_high08_fehler_ergibt_none(monkeypatch, fehler):
    def kaputt(*a, **k):
        raise fehler
    monkeypatch.setattr(plattform.subprocess, "run", kaputt)
    assert plattform.laufende_kommandozeilen("Windows") is None


def test_high08_fehlercode_oder_leere_ausgabe_ergibt_none(monkeypatch):
    for r in (subprocess.CompletedProcess("x", 1, stdout="a"), subprocess.CompletedProcess("x", 0, stdout="")):
        monkeypatch.setattr(plattform.subprocess, "run", lambda *a, r=r, **k: r)
        assert plattform.laufende_kommandozeilen("Windows") is None


def _alter_ordner(tmp_path, name):
    ordner = tmp_path / name
    ordner.mkdir()
    alt = time.time() - 3600
    os.utime(ordner, (alt, alt))
    return ordner


def test_high08_ohne_prozessliste_wird_nichts_geloescht(tmp_path, monkeypatch):
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    ordner = _alter_ordner(tmp_path, "bindify_render_laeuft")
    monkeypatch.setattr(plattform, "laufende_kommandozeilen", lambda system=None: None)
    cli._alte_reste_entfernen()
    assert ordner.exists()                                # ein laufender Render könnte dabei sein


def test_high08_abgleich_ueber_basisnamen_ohne_gross_klein(tmp_path, monkeypatch):
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    benutzt = _alter_ordner(tmp_path, "bindify_render_AbC123")
    verwaist = _alter_ordner(tmp_path, "bindify_render_zzz999")
    frisch = tmp_path / "bindify_render_frisch"
    frisch.mkdir()
    # Windows meldet den Pfad in 8.3-Kurzform und anderer Schreibweise: nur der Ordnername stimmt noch
    monkeypatch.setattr(plattform, "laufende_kommandozeilen",
                        lambda system=None: r"blender.exe -P x.py -- C:\Users\MAX~1\AppData\Local\Temp\BINDIFY_RENDER_abc123\job.json")
    cli._alte_reste_entfernen()
    assert benutzt.exists() and frisch.exists() and not verwaist.exists()


def test_high08_ordner_eigener_renders_bleiben_auch_wenn_alt(tmp_path, monkeypatch):
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    ordner = _alter_ordner(tmp_path, "bindify_render_eigener")
    monkeypatch.setattr(plattform, "laufende_kommandozeilen", lambda system=None: "nichts\n")
    monkeypatch.setattr(renderer_modul, "_AKTIVE_TMP", {str(ordner)})
    cli._alte_reste_entfernen()
    assert ordner.exists()


def test_high08_aufraeumen_ist_gedrosselt(monkeypatch):
    aufrufe = []
    monkeypatch.setattr(renderer_modul, "_alte_reste_entfernen", lambda *a, **k: aufrufe.append(1))
    monkeypatch.setattr(renderer_modul, "_letzte_aufraeumung", None)
    for _ in range(5):
        cli._alte_reste_gedrosselt()
    assert aufrufe == [1]
    monkeypatch.setattr(renderer_modul, "_letzte_aufraeumung", time.monotonic() - cli.AUFRAEUM_INTERVALL_S - 1)
    cli._alte_reste_gedrosselt()
    assert aufrufe == [1, 1]


# ------------------------------------------------------------------ MED-18
def _smc(monkeypatch, werte):
    aufrufe = []

    def fake(namen):
        aufrufe.append(list(namen))
        return {n: werte.get(n) for n in namen}
    monkeypatch.setattr(plattform, "_smc_werte", fake)
    return aufrufe


def test_med18_paart_je_luefter_ac_und_mx(monkeypatch):
    # Lüfter 0: 2000/7000 (29 %), Lüfter 1: 3000/4000 (75 %): getrennte Maxima ergäben (3000, 7000) = 43 %
    aufrufe = _smc(monkeypatch, {"FNum": 2, "F0Ac": 2000.0, "F0Mx": 7000.0, "F1Ac": 3000.0, "F1Mx": 4000.0})
    assert plattform.luefter_lesen("Darwin") == (3000.0, 4000.0)
    assert len(aufrufe) == 1                                # eine einzige SMC-Verbindung je Abfrage


@pytest.mark.parametrize("schlecht", [math.nan, math.inf, -math.inf, -1.0])
def test_med18_nan_und_unsinn_werden_uebersprungen(monkeypatch, schlecht):
    _smc(monkeypatch, {"FNum": 2, "F0Ac": 1500.0, "F0Mx": 6000.0, "F1Ac": schlecht, "F1Mx": 5000.0})
    assert plattform.luefter_lesen("Darwin") == (1500.0, 6000.0)
    _smc(monkeypatch, {"FNum": 1, "F0Ac": 1500.0, "F0Mx": schlecht})
    assert plattform.luefter_lesen("Darwin") is None
    _smc(monkeypatch, {"FNum": 1, "F0Ac": 1500.0, "F0Mx": 0.0})                # Maximum 0: keine Division
    assert plattform.luefter_lesen("Darwin") is None


def test_med18_iokit_wird_einmal_geladen_mit_prototypen(monkeypatch):
    geladen = []

    class Lib:
        def __init__(self, pfad):
            geladen.append(pfad)
            for n in ("IOServiceMatching", "IOServiceGetMatchingService", "IOServiceOpen", "IOServiceClose",
                      "IOObjectRelease", "IOConnectCallStructMethod"):
                setattr(self, n, type("F", (), {})())
    monkeypatch.setattr(plattform.ctypes, "CDLL", Lib)
    monkeypatch.setattr(plattform, "_IOKIT", None)
    erste = plattform._iokit_laden()
    assert plattform._iokit_laden() is erste and len(geladen) == 2        # IOKit + libSystem, nur einmal
    assert erste[0].IOConnectCallStructMethod.restype is not None and erste[0].IOServiceOpen.argtypes


# ------------------------------------------------------------------ LOW-09
def test_low09_glob_escape_bei_klammern_im_programmordner(tmp_path):
    ordner = tmp_path / "Programme [x86]" / "Blender Foundation"
    for v in ("Blender 5.2", "Blender 5.3"):
        (ordner / v).mkdir(parents=True)
        (ordner / v / "blender.exe").write_text("")
    treffer = plattform.find_blender("Windows", {"ProgramFiles": str(tmp_path / "Programme [x86]")})
    assert treffer.endswith(os.path.join("Blender 5.3", "blender.exe"))


@pytest.mark.skipif(os.name == "nt", reason="macOS-Pfade mit / nur auf POSIX prüfbar")
def test_low09_macos_findet_versionierte_app(monkeypatch):
    neu = "/Applications/Blender 5.4.app/Contents/MacOS/Blender"
    alt = "/Applications/Blender 5.3.app/Contents/MacOS/Blender"
    monkeypatch.setattr(plattform.glob, "glob", lambda muster: [alt, neu] if muster.startswith("/Applications/") else [])
    monkeypatch.setattr(plattform.os.path, "exists", lambda p: p in (alt, neu))
    monkeypatch.setattr(plattform.shutil, "which", lambda n: None)
    assert plattform.find_blender("Darwin", {}, home="/home/x") == neu
    monkeypatch.setattr(plattform.os.path, "exists", lambda p: p == "/Applications/Blender.app/Contents/MacOS/Blender" or p == alt)
    assert plattform.find_blender("Darwin", {}, home="/home/x").endswith("Blender.app/Contents/MacOS/Blender")   # Standardname zuerst


def test_low09_blender_popen_verknuepft_creationflags_des_aufrufers(monkeypatch):
    gesehen = {}

    class P:
        def __init__(self, cmd, **k):
            gesehen.update(k)
    monkeypatch.setattr(plattform.subprocess, "Popen", P)
    monkeypatch.setattr(plattform, "takt_starten", lambda proc: None)
    monkeypatch.setattr(plattform.platform, "system", lambda: "Windows")
    plattform.tempo_setzen("normal")
    plattform.blender_popen("B.exe", ["-b", "-P", "s.py"], creationflags=0x200)
    assert gesehen["creationflags"] == 0x200 | plattform._UNTER_NORMAL | plattform._OHNE_FENSTER


# ------------------------------------------------------------------ LOW-26 / UPG-04
@pytest.fixture
def frische_warnungen(monkeypatch):
    monkeypatch.setattr(plattform, "_GEWARNT", set())
    monkeypatch.setattr(plattform, "_VERSIONEN", {})


def test_low26_umgebungsvariable_hat_vorrang(tmp_path, frische_warnungen):
    exe = tmp_path / "mein-blender"
    exe.write_text("")
    assert plattform.find_blender("Linux", {plattform.BLENDER_ENV: str(exe)}) == str(exe)
    assert plattform.find_blender("Darwin", {plattform.BLENDER_ENV: str(exe)}) == str(exe)


def test_low26_ungueltige_umgebungsvariable_warnt_einmal_und_sucht_weiter(tmp_path, monkeypatch, frische_warnungen):
    monkeypatch.setattr(plattform.shutil, "which", lambda n: "/usr/bin/blender")
    env = {plattform.BLENDER_ENV: str(tmp_path / "fehlt")}
    with pytest.warns(RuntimeWarning, match="BINDIFY_BLENDER"):
        assert plattform.find_blender("Linux", env) == "/usr/bin/blender"
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        plattform.find_blender("Linux", env)                # zweites Mal still


def _version_ausgabe(monkeypatch, text):
    aufrufe = []

    def fake(cmd, **k):
        aufrufe.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, stdout=text)
    monkeypatch.setattr(plattform.subprocess, "run", fake)
    return aufrufe


def test_low26_alter_blender_warnt_einmalig(monkeypatch, frische_warnungen):
    aufrufe = _version_ausgabe(monkeypatch, "Blender 5.2.1\n\tbuild date: 2026\n")
    with pytest.warns(RuntimeWarning, match="Blender 5.2 gefunden"):
        plattform.blender_version_pruefen("/x/blender")
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        plattform.blender_version_pruefen("/x/blender")
    assert len(aufrufe) == 1                                # `--version` je Pfad nur einmal erfragt


@pytest.mark.parametrize("text", ["Blender 5.3.0\n", "Blender 6.0.1\n", "Python 3.13\n", ""])
def test_low26_neuer_oder_unlesbarer_blender_warnt_nicht(monkeypatch, frische_warnungen, text):
    _version_ausgabe(monkeypatch, text)
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        plattform.blender_version_pruefen("/x/blender")


def test_low26_blender_nicht_startbar_warnt_nicht(monkeypatch, frische_warnungen):
    def kaputt(*a, **k):
        raise FileNotFoundError("blender")
    monkeypatch.setattr(plattform.subprocess, "run", kaputt)
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        plattform.blender_version_pruefen("/x/blender")
    assert plattform.blender_version("/x/blender") is None
