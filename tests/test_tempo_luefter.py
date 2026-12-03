"""Leise: Takt-Regler nach Lüfterdrehzahl (SMC lesen, SIGSTOP/SIGCONT). Ohne echte Hardware."""
import ctypes
import os
import signal
import subprocess
import sys
import time

import pytest

import plattform

posix = pytest.mark.skipif(os.name == "nt", reason="SIGSTOP/SIGCONT nur POSIX")


@pytest.fixture(autouse=True)
def tempo_zuruecksetzen():
    plattform.luefter_grenze_setzen(plattform.LUEFTER_GRENZE_STANDARD)      # die Reglertests rechnen mit 30 %
    yield
    plattform.tempo_setzen("normal")
    plattform.luefter_grenze_setzen(100)
    plattform.LUEFTER_ZULETZT = None


# ------------------------------------------------------------------ SMC-Struct
def test_smc_struct_hat_die_groesse_des_kernel_structs():
    S = plattform._SMCKeyData
    assert ctypes.sizeof(S) == 80
    assert (S.key_info.offset, S.result.offset, S.data8.offset, S.data32.offset, S.bytes.offset) == (28, 40, 42, 44, 48)
    assert S.p_limit.offset == 12


def test_smc_wert_dekodiert_float_little_endian_und_ui8():
    import struct
    assert plattform._smc_wert(b"flt ", struct.pack("<f", 2530.0)) == pytest.approx(2530.0)
    assert plattform._smc_wert(b"ui8 ", b"\x02") == 2
    assert plattform._smc_wert(b"fpe2", b"\x4e\x20") is None          # Intel-Format: unbekannt -> None
    assert plattform._smc_wert(b"flt ", b"") is None


def test_luefter_lesen_ohne_smc_ist_none(monkeypatch):
    assert plattform.luefter_lesen("Windows") is None
    assert plattform.luefter_lesen("Linux") is None

    def kaputt(*a, **k):
        raise OSError("kein IOKit")
    monkeypatch.setattr(plattform.ctypes, "CDLL", kaputt)
    monkeypatch.setattr(plattform, "_IOKIT", None)            # sonst käme die zwischengespeicherte Bibliothek zum Zug
    assert plattform.luefter_lesen("Darwin") is None


def test_luefter_lesen_nimmt_hoechste_drehzahl_und_maximum(monkeypatch):
    werte = {"FNum": 2, "F0Ac": 1200.0, "F1Ac": 2530.0, "F0Mx": 7826.0, "F1Mx": 7826.0}
    monkeypatch.setattr(plattform, "_smc_werte", lambda namen: {n: werte.get(n) for n in namen})
    assert plattform.luefter_lesen("Darwin") == (2530.0, 7826.0)


def test_luefter_lesen_ohne_fan_oder_maximum_ist_none(monkeypatch):
    monkeypatch.setattr(plattform, "_smc_werte", lambda namen: {"FNum": 0})
    assert plattform.luefter_lesen("Darwin") is None
    monkeypatch.setattr(plattform, "_smc_werte", lambda namen: {"FNum": 1, "F0Ac": 100.0, "F0Mx": None})
    assert plattform.luefter_lesen("Darwin") is None


# ------------------------------------------------------------------ Regler
def test_regler_start_3_und_grenze_30_prozent():
    assert plattform.LUEFTER_GRENZE == 0.30
    r = plattform.LuefterRegler(lambda: (0.0, 7826.0))
    assert r.aus == 3


def test_regler_ueber_grenze_pause_plus_3_hoechstens_stop_max():
    r = plattform.LuefterRegler(lambda: (2530.0, 7826.0))    # Grenze 2347,8
    assert r.pause() == 6
    assert r.pause() == 9
    for _ in range(20):
        r.pause()
    assert r.aus == plattform.STOP_MAX_S == 10


def test_regler_nach_hitze_sofort_wieder_kuerzer():
    """Nach langer Hitze zählt der Regler von der wirksamen Pause (10 s) herunter, nicht von 30 s (20 Takte bei 10 s)."""
    folge = iter([(2530.0, 7826.0)] * 15 + [(0.0, 7826.0)] * 3)
    r = plattform.LuefterRegler(lambda: next(folge))
    assert [r.pause() for _ in range(18)][-3:] == [9, 8, 7]


def test_regler_unter_85_prozent_der_grenze_pause_minus_1_mindestens_2():
    r = plattform.LuefterRegler(lambda: (0.0, 7826.0))
    assert [r.pause(), r.pause(), r.pause()] == [2, 2, 2]
    r2 = plattform.LuefterRegler(lambda: (2347.0, 7826.0))   # knapp unter Grenze, aber über 85 %: halten
    assert r2.pause() == 3


def test_regler_hysterese_lueftet_rauf_und_runter():
    folge = iter([(2530.0, 7826.0)] * 3 + [(0.0, 7826.0)] * 4)
    r = plattform.LuefterRegler(lambda: next(folge))
    assert [r.pause() for _ in range(7)] == [6, 9, 10, 9, 8, 7, 6]


def test_regler_ohne_luefterwerte_fester_takt_6_zu_6():
    plattform.tempo_setzen("leise")                   # ohne Lüfterwerte taktet nur Leise
    r = plattform.LuefterRegler(lambda: None)
    assert [r.pause() for _ in range(3)] == [6, 6, 6]


# ------------------------------------------------------------------ Takt-Zyklus mit Fake-Prozess
class FakeProc:
    def __init__(self):
        self.signale, self.ende = [], None

    def poll(self):
        return self.ende

    def send_signal(self, sig):
        self.signale.append(sig)


def _warten_protokoll(protokoll, wert=True):
    def warten(proc, sekunden, bedingung):
        protokoll.append(sekunden)
        return wert
    return warten


@posix
def test_zyklus_rechnet_6s_pausiert_dann_fort():
    plattform.tempo_setzen("leise")
    p, prot = FakeProc(), []
    plattform.takt_zyklus(p, plattform.LuefterRegler(lambda: (2530.0, 7826.0)), _warten_protokoll(prot))
    assert prot == [6, 6]
    assert p.signale == [signal.SIGSTOP, signal.SIGCONT]


def test_zyklus_prozess_waehrend_rechnen_zu_ende_stoppt_nie():
    p = FakeProc()
    plattform.takt_zyklus(p, plattform.LuefterRegler(lambda: None), _warten_protokoll([], wert=False))
    assert p.signale == []


@posix
def test_zyklus_setzt_auch_nach_ausnahme_fort():
    plattform.tempo_setzen("leise")
    p = FakeProc()

    def warten(proc, s, b):
        if len(p.signale) == 1:
            raise RuntimeError("Abbruch mitten in der Pause")
        return True
    with pytest.raises(RuntimeError):
        plattform.takt_zyklus(p, plattform.LuefterRegler(lambda: None), warten)
    assert p.signale == [signal.SIGSTOP, signal.SIGCONT]


@posix
def test_fortsetzen_ignoriert_toten_prozess_und_fehler():
    p = FakeProc()
    p.ende = 0
    plattform._fortsetzen(p)
    assert p.signale == []

    class Weg(FakeProc):
        def send_signal(self, sig):
            raise ProcessLookupError
    plattform._fortsetzen(Weg())


# ------------------------------------------------------------------ echter Prozess (POSIX)


def _zustand(pid):
    return subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True).stdout.strip()


def _bis(bed, s=10):
    ende = time.time() + s
    while time.time() < ende and not bed():
        time.sleep(0.05)
    return bed()


@posix
def test_takt_stoppt_im_leise_modus_und_abbruch_hinterlaesst_nichts_gestopptes(monkeypatch):
    monkeypatch.setattr(plattform, "AN_S", 0.2)
    monkeypatch.setattr(plattform, "luefter_lesen", lambda system=None: None)
    monkeypatch.setattr(plattform, "TAKT_SCHEIBE_S", 0.02)
    plattform.tempo_setzen("leise")
    proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        t = plattform.takt_starten(proc, "Linux")
        assert _bis(lambda: _zustand(proc.pid).startswith("T")), "Prozess wurde nie angehalten"
        proc.kill()                       # wie RenderDienst._kill: auch ein angehaltener Prozess stirbt
        assert proc.wait(5) == -signal.SIGKILL
        t.join(5)
        assert not t.is_alive()
    finally:
        proc.kill()


@posix
def test_tempowechsel_zu_normal_setzt_angehaltenen_prozess_fort(monkeypatch):
    monkeypatch.setattr(plattform, "AN_S", 0.2)
    monkeypatch.setattr(plattform, "luefter_lesen", lambda system=None: (9999.0, 7826.0))   # lange Pausen
    monkeypatch.setattr(plattform, "TAKT_SCHEIBE_S", 0.02)
    plattform.tempo_setzen("leise")
    proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        t = plattform.takt_starten(proc, "Linux")
        assert _bis(lambda: _zustand(proc.pid).startswith("T"))
        plattform.tempo_setzen("normal")
        assert _bis(lambda: not _zustand(proc.pid).startswith("T")), "Prozess blieb angehalten"
    finally:
        proc.kill()
        proc.wait()


def test_windows_bekommt_keinen_takt():
    assert plattform.takt_starten(FakeProc(), "Windows") is None


# ------------------------------------------------------------------ Einstellbare Lüftergrenze
@pytest.fixture
def grenze_zuruecksetzen():
    yield
    plattform.luefter_grenze_setzen(100)


def test_luefter_grenze_setzen_in_prozent_und_bereich(grenze_zuruecksetzen):
    plattform.luefter_grenze_setzen(50)
    assert plattform.LUEFTER_GRENZE == pytest.approx(0.50)
    plattform.luefter_grenze_setzen(100)
    assert plattform.LUEFTER_GRENZE == pytest.approx(1.0)
    plattform.luefter_grenze_setzen(50)
    for falsch in (-1, 101, "40", None, True):
        with pytest.raises(ValueError):
            plattform.luefter_grenze_setzen(falsch)
    assert plattform.LUEFTER_GRENZE == pytest.approx(0.50)


def test_regler_nimmt_grenze_sofort_auch_waehrend_er_laeuft(grenze_zuruecksetzen):
    r = plattform.LuefterRegler(lambda: (3000.0, 7826.0))       # 38 %: über 30 %, unter 85 % von 50 %
    assert r.pause() == 6
    plattform.luefter_grenze_setzen(50)
    assert r.pause() == plattform.AUS_MIN                         # neue Grenze: springt sofort
    plattform.luefter_grenze_setzen(20)
    assert r.pause() == plattform.AUS_MAX


def test_regler_kuerzt_rechentakt_wenn_laengste_pause_nicht_reicht():
    folge = iter([(5000.0, 7826.0)] * 6 + [(0.0, 7826.0)] * 5)
    r = plattform.LuefterRegler(lambda: next(folge))
    an = []
    for _ in range(11):
        r.pause()
        an.append(r.an())
    # aus: 6, 9, 10 – erst bei längster Pause wird der Takt kürzer (bis AN_MIN_S), beim Abkühlen 1 s je Takt länger
    assert an == [6, 6, 6, 4, 2, 2, 3, 4, 5, 6, 6]
    assert min(an) == plattform.AN_MIN_S


def test_regler_ohne_luefterwerte_voller_takt():
    plattform.tempo_setzen("leise")                   # ohne Lüfterwerte taktet nur Leise
    r = plattform.LuefterRegler(lambda: None)
    r.kuerzer = 4
    assert r.pause() == plattform.AUS_FEST and r.an() == plattform.AN_S


@posix
def test_takt_zyklus_rechnet_so_lange_wie_der_regler_sagt():
    p, prot = FakeProc(), []
    plattform.tempo_setzen("leise")
    r = plattform.LuefterRegler(lambda: (2530.0, 7826.0))
    r.kuerzer = 4
    plattform.takt_zyklus(p, r, _warten_protokoll(prot))
    assert prot[0] == 2


def test_luefter_zuletzt_nur_frisch(monkeypatch):
    monkeypatch.setattr(plattform, "LUEFTER_ZULETZT", None)
    assert plattform.luefter_zuletzt() is None
    plattform.LuefterRegler(lambda: (1650.0, 7826.0)).pause()
    assert plattform.luefter_zuletzt() == (1650.0, 7826.0)
    assert plattform.luefter_zuletzt(time.monotonic() + plattform.LUEFTER_FRISCH_S + 1) is None


def test_grenze_0_drosselt_sobald_der_luefter_dreht_und_gibt_frei_wenn_er_steht(grenze_zuruecksetzen):
    plattform.luefter_grenze_setzen(0)
    folge = iter([(1200.0, 7826.0)] * 5 + [(0.0, 7826.0)] * 3)
    r = plattform.LuefterRegler(lambda: next(folge))
    werte = [(r.pause(), r.an()) for _ in range(8)]
    assert werte[:5] == [(6, 6), (9, 6), (10, 6), (10, 4), (10, 2)]
    assert werte[5:] == [(9, 3), (8, 4), (7, 5)]


@posix
def test_takt_auch_bei_normal_wenn_grenze_unter_100():
    plattform.tempo_setzen("normal")
    plattform.luefter_grenze_setzen(100)
    assert not plattform.takt_aktiv()
    plattform.luefter_grenze_setzen(60)
    assert plattform.takt_aktiv()
    p, prot = FakeProc(), []
    plattform.takt_zyklus(p, plattform.LuefterRegler(lambda: (5000.0, 7826.0)), _warten_protokoll(prot))
    assert p.signale == [signal.SIGSTOP, signal.SIGCONT] and prot == [plattform.AN_S, 6]


@posix
def test_ohne_luefterwerte_takten_nur_leise():
    plattform.tempo_setzen("normal")
    plattform.luefter_grenze_setzen(60)
    p = FakeProc()
    plattform.takt_zyklus(p, plattform.LuefterRegler(lambda: None), _warten_protokoll([]))
    assert p.signale == []                               # Linux/Windows/ohne SMC: Normal bleibt ungebremst
    plattform.tempo_setzen("leise")
    plattform.takt_zyklus(p, plattform.LuefterRegler(lambda: None), _warten_protokoll([]))
    assert p.signale == [signal.SIGSTOP, signal.SIGCONT]


def test_luefter_aktuell_nutzt_frische_messung_sonst_liest_und_merkt(monkeypatch):
    monkeypatch.setattr(plattform, "LUEFTER_ZULETZT", (1500.0, 7826.0, time.monotonic()))
    assert plattform.luefter_aktuell(2.0, lesen=lambda: pytest.fail("frisch: nicht lesen")) == (1500.0, 7826.0)
    monkeypatch.setattr(plattform, "LUEFTER_ZULETZT", (1500.0, 7826.0, time.monotonic() - 5))
    assert plattform.luefter_aktuell(2.0, lesen=lambda: (1800.0, 7826.0)) == (1800.0, 7826.0)
    assert plattform.luefter_zuletzt() == (1800.0, 7826.0)
    monkeypatch.setattr(plattform, "LUEFTER_ZULETZT", None)
    assert plattform.luefter_aktuell(2.0, lesen=lambda: None) is None


def test_regler_springt_bei_neuer_grenze_sofort():
    r = plattform.LuefterRegler(lambda: (3000.0, 7826.0))       # 38 % der Höchstdrehzahl
    plattform.luefter_grenze_setzen(60)
    assert r.pause() == 2                                         # erste Messung: normal, unter der Grenze
    plattform.luefter_grenze_setzen(20)
    assert r.pause() == plattform.AUS_MAX and r.an() == plattform.AN_MIN_S     # sofort volle Bremse
    plattform.luefter_grenze_setzen(80)
    assert r.pause() == plattform.AUS_MIN and r.an() == plattform.AN_S         # sofort frei


@posix
def test_neue_grenze_bricht_laufenden_takt_ab_und_misst_sofort():
    """Grenze ändert sich während der Rechenzeit: Warten endet, gleich wird gemessen und angehalten; die Pause endet
    bei der nächsten Änderung ebenfalls sofort."""
    plattform.tempo_setzen("normal")
    plattform.luefter_grenze_setzen(90)
    p, gesehen = FakeProc(), []

    def warten(proc, sekunden, bedingung):
        gesehen.append((sekunden, bedingung()))
        plattform.luefter_grenze_setzen(20 if len(gesehen) == 1 else 90)     # Nutzer zieht den Regler
        ergebnis = bedingung()
        gesehen.append(ergebnis)
        return ergebnis

    r = plattform.LuefterRegler(lambda: (3000.0, 7826.0))
    r.grenze = 0.90                                               # vorige Messung mit 90 %
    plattform.takt_zyklus(p, r, warten)
    assert gesehen[0] == (plattform.AN_S, True) and gesehen[1] is False       # Rechenzeit abgebrochen
    assert gesehen[2] == (plattform.AUS_MAX, True) and gesehen[3] is False    # Pause abgebrochen
    assert p.signale == [signal.SIGSTOP, signal.SIGCONT]
