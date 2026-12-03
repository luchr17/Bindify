"""Zeitschätzung: Dauer-Text, Restzeit mit Uhrzeit, gemessene Dauern je Tempo und ihre Datei. Nur Fake-Render."""
import json
import os
from datetime import datetime

import pytest

import plattform
from bindify import render_dienst
from bindify.boegen import per_bogen
from bindify.render_dienst import (STANDARD_DAUER_S, TEMPO_FAKTOR, Auftrag, RenderDienst, buch_schaetzen,
                                   dauer_schaetzen, eta_laden, eta_speichern)
from bindify.renderer import buch_frames
from bindify.texte import dauer_text, rest_text
from tests.conftest import buch
from tests.test_render_dienst import FakeBlender, Sammler, warte

HOCH = {"quality": "Hoch", "pixels": 3000, "look": "repro"}


@pytest.mark.parametrize("s, text", [
    (0, "0 Sek."), (45, "45 Sek."), (44.2, "45 Sek."), (59, "59 Sek."), (60, "1 Min."), (870, "14 Min. 30 Sek."),
    (840, "14 Min."), (3599, "59 Min. 59 Sek."), (3600, "1 Std."), (3661, "1 Std. 1 Min."), (4320, "1 Std. 12 Min."),
    (7199, "2 Std."), (-3, "0 Sek."),
])
def test_dauer_text(s, text):
    assert dauer_text(s) == text


def test_rest_text_mit_uhrzeit():
    assert rest_text(730, datetime(2026, 11, 26, 11, 29, 50)) == "noch 12 Min. 10 Sek. · fertig ca. 11:42"
    assert rest_text(4320, datetime(2026, 11, 26, 23, 30)) == "noch 1 Std. 12 Min. · fertig ca. 00:42"


# ------------------------------------------------------------------ Schätzung je Tempo
def test_schluessel_je_tempo_stehend_und_anordnung():
    assert render_dienst._schluessel(HOCH, "leise") == ("Hoch", 3000, "repro", "leise")
    assert render_dienst._schluessel({**HOCH, "look": "haptisch", "cover": "stand"}, "normal")[2] == "stehend"
    assert render_dienst._schluessel({"qualitaet": "Hoch", "pixel": 2000}, "normal") == ("Hoch", 2000, "anordnung", "normal")


def test_schaetzung_gemessen_umgerechnet_oder_standard():
    eta = {("Hoch", 3000, "repro", "normal"): 110.0}
    assert dauer_schaetzen(eta, HOCH, "normal") == 110.0
    assert dauer_schaetzen(eta, HOCH, "leise") == pytest.approx(110.0 * TEMPO_FAKTOR["leise"] / TEMPO_FAKTOR["normal"])
    assert dauer_schaetzen(eta, {**HOCH, "pixels": 4000}, "normal") == STANDARD_DAUER_S


def test_ganzes_buch_schaetzung_ist_summe_je_frame():
    b = buch()
    eta = {("Hoch", 3000, "repro", "normal"): 40.0, ("Hoch", 3000, "haptisch", "normal"): 90.0}
    je_bogen = per_bogen(b, lambda i: {"look": "haptisch" if i % 2 else "repro", "quality": "Hoch", "pixels": 3000})
    optionen = {"quality": "Hoch", "pixels": 3000}               # ohne look: der kommt je Bogen aus per_bogen
    frames = buch_frames(b, True)
    erwartet = sum(dauer_schaetzen(eta, {**je_bogen.get(fr["orig"], {}), **optionen}, "normal") for fr in frames)
    assert buch_schaetzen(eta, b, je_bogen, optionen, tempo="normal") == pytest.approx(erwartet)
    assert {40.0, 90.0} <= {dauer_schaetzen(eta, {**je_bogen.get(fr["orig"], {}), **optionen}, "normal") for fr in frames}
    assert buch_schaetzen({}, b, {}, optionen, tempo="normal") == len(frames) * STANDARD_DAUER_S


# ------------------------------------------------------------------ Datei
def test_eta_datei_rundreise(tmp_path):
    pfad = tmp_path / "ordner" / "render_dauer.json"
    eta = {("Hoch", 3000, "repro", "leise"): 312.5, ("Vorschau", None, "haptisch", "normal"): 4.0}
    eta_speichern(str(pfad), eta)
    assert eta_laden(str(pfad)) == eta
    assert [p.name for p in pfad.parent.iterdir()] == ["render_dauer.json"]       # keine Temp-Reste


@pytest.mark.parametrize("inhalt", ["", "{kaputt", '{"a": 1}', '[[["Hoch", 1, "repro"], 3]]', '[[["a","b","c","d"], "x"]]'])
def test_eta_datei_kaputt_ist_leer(tmp_path, inhalt):
    pfad = tmp_path / "render_dauer.json"
    pfad.write_text(inhalt, encoding="utf-8")
    assert eta_laden(str(pfad)) == {}
    assert eta_laden(str(tmp_path / "fehlt.json")) == {}


def _dienst(fake, sammler, **kw):
    return RenderDienst(fake.render, fake.anordnung, fake.buch, laufend=fake.laufend, fortschritt=sammler.fortschritt,
                        fertig=sammler.fertig, fehler=sammler.fehler, abgebrochen=sammler.abgebrochen,
                        entprellung_s=0.01, tick_s=0.02, **kw)


def test_messung_ueberlebt_neustart_je_tempo(tmp_path, monkeypatch):
    """Config-Ordner umgelenkt: die Fabrik des Hauptfensters legt die Datei dort an, ein neuer Dienst liest sie."""
    monkeypatch.setattr(plattform, "config_datei", lambda name, **k: str(tmp_path / "Bindify" / name))
    pfad = plattform.config_datei(render_dienst.ETA_DATEI)
    fake, s = FakeBlender(dauer=0.05), Sammler()
    plattform.tempo_setzen("schnell")
    d = _dienst(fake, s, eta_datei=pfad)
    d.export([Auftrag(book="b", optionen=HOCH)], str(tmp_path / "a.png"))
    warte(lambda: s.von("fertig"))
    d.schliessen()
    neu = _dienst(fake, Sammler(), eta_datei=pfad)
    assert set(neu.eta) == {("Hoch", 3000, "repro", "schnell")}
    assert 0.03 < neu.eta[("Hoch", 3000, "repro", "schnell")] < 2.0
    assert json.loads((tmp_path / "Bindify" / "render_dauer.json").read_text(encoding="utf-8"))
    neu.schliessen()


def test_ohne_eta_datei_schreibt_nichts(tmp_path, monkeypatch):
    monkeypatch.setattr(render_dienst, "eta_speichern", lambda *a: pytest.fail("ohne Datei nichts schreiben"))
    fake, s = FakeBlender(dauer=0.02), Sammler()
    d = _dienst(fake, s)
    d.export([Auftrag(book="b", optionen=HOCH)], str(tmp_path / "a.png"))
    warte(lambda: s.von("fertig"))
    d.schliessen()
    assert ("Hoch", 3000, "repro", "normal") in d.eta


def test_tempowechsel_waehrend_render_misst_nicht(tmp_path):
    """Eine Dauer, in der das Tempo wechselte, ist gemischt: sie verfälscht die Schätzung nicht."""
    fake, s = FakeBlender(dauer=0.02), Sammler()

    render = fake.render

    def render_mit_wechsel(*a, **k):                          # Tempowechsel mitten im Render, ohne Zeitabhängigkeit
        plattform.tempo_setzen("schnell")
        return render(*a, **k)
    fake.render = render_mit_wechsel
    d = _dienst(fake, s)
    d.export([Auftrag(book="b", optionen=HOCH)], str(tmp_path / "a.png"))
    warte(lambda: s.von("fertig"), timeout=30)
    d.schliessen()
    assert d.eta == {}


def test_ganzes_buch_misst_schnitt_je_frame(tmp_path):
    fake, s = FakeBlender(dauer=0.05), Sammler()
    d = _dienst(fake, s)
    d.ganzes_buch("buch", str(tmp_path / "b.pdf"), als_pdf=True, per_bogen={}, optionen=HOCH)
    warte(lambda: s.von("fertig"))
    d.schliessen()
    je_frame = d.eta[("Hoch", 3000, "repro", "normal")]
    assert 0.04 < je_frame < 0.5                                  # Fake: 4 Frames à 0,05 s


# ------------------------------------------------------------------ echter Fortschritt, Lüfterpausen, Ende
def test_sample_anteil_liest_blender_zeilen():
    from bindify.render_dienst import sample_anteil
    assert sample_anteil("12/64") == pytest.approx(0.1875)
    assert sample_anteil("64/64 | Denoising") == 1.0
    assert sample_anteil("kaputt") is None and sample_anteil("3/0") is None and sample_anteil(None) is None


def test_schaetzung_mit_samples_rechnet_rest_aus_rechenzeit():
    from bindify.render_dienst import MAX_ANTEIL, schaetzung
    assert schaetzung(30, 20) == (MAX_ANTEIL, 0.0)                       # ohne Samples: Schätzung überschritten
    anteil, rest = schaetzung(30, 20, samples=0.5)
    assert anteil == pytest.approx(0.5 * MAX_ANTEIL) and rest == pytest.approx(30)
    assert schaetzung(30, 20, samples=0.01) == (MAX_ANTEIL, 0.0)        # zu früh: noch die Schätzung
    assert schaetzung(30, 20, samples=1.0) == (MAX_ANTEIL, 0.0)


def test_fortschritt_rest_text_gleich_fertig():
    from bindify.texte import GLEICH_FERTIG, fortschritt_rest_text
    assert fortschritt_rest_text(None) == ""
    assert fortschritt_rest_text(0) == GLEICH_FERTIG == "gleich fertig …"
    assert fortschritt_rest_text(0.4) == GLEICH_FERTIG
    assert fortschritt_rest_text(90, datetime(2026, 1, 1, 10, 0)).startswith("noch 1 Min. 30 Sek.")


def test_export_nutzt_blender_samples_fuer_den_fortschritt(tmp_path):
    fake, s = FakeBlender(dauer=0.3), Sammler()
    render = fake.render

    def mit_samples(*a, on_progress=None, **k):
        on_progress("Sample 32/64")
        return render(*a, **k)
    fake.render = mit_samples
    d = _dienst(fake, s)
    d.export([Auftrag(book="b", optionen=HOCH)], str(tmp_path / "a.png"))
    warte(lambda: s.von("fertig"), timeout=30)
    d.schliessen()
    anteile = [a[2] for a in s.von("fortschritt")]
    assert any(a == pytest.approx(0.5 * render_dienst.MAX_ANTEIL) for a in anteile)


def test_luefterpausen_zaehlen_nicht_zur_rechenzeit(tmp_path, monkeypatch):
    """Die Uhr der Schätzung und die Messung laufen nur, während Blender rechnet."""
    fake, s = FakeBlender(dauer=0.3), Sammler()
    start = plattform.angehalten_s()
    uhr = iter([start] + [start + 0.25] * 1000)                   # ab dem ersten Tick: 0,25 s angehalten
    monkeypatch.setattr(plattform, "angehalten_s", lambda: next(uhr))
    d = _dienst(fake, s)
    d.export([Auftrag(book="b", optionen=HOCH)], str(tmp_path / "a.png"))
    warte(lambda: s.von("fertig"), timeout=30)
    d.schliessen()
    gemessen = list(d.eta.values())[0]
    assert gemessen < 0.25                                         # 0,3 s Wandzeit − 0,25 s Pause (plus Rauschen)


@pytest.mark.skipif(os.name == "nt", reason="SIGSTOP/SIGCONT nur POSIX")
def test_angehalten_s_zaehlt_pausen_des_takts(monkeypatch):
    import signal as sig

    class Proc:
        signale = []

        def poll(self):
            return None

        def send_signal(self, s):
            self.signale.append(s)
    plattform.tempo_setzen("leise")
    try:
        vorher = plattform.angehalten_s()

        def warten(proc, sekunden, bedingung):
            if sig.SIGSTOP in proc.signale:
                assert plattform.angehalten_s() > vorher - 1e-9    # laufende Pause zählt schon mit
                import time as t
                t.sleep(0.05)
            return True
        plattform.takt_zyklus(Proc(), plattform.LuefterRegler(lambda: None), warten)
        assert plattform.angehalten_s() - vorher >= 0.05
    finally:
        plattform.tempo_setzen("normal")


def test_gescheitertes_anhalten_laesst_keine_pause_offen():
    """Scheitert das Anhalten (z. B. ohne SIGSTOP unter Windows), darf angehalten_s nicht ewig weiterzählen."""
    class Proc:
        def poll(self):
            return None

        def send_signal(self, s):
            raise AttributeError("kein SIGSTOP")
    plattform.tempo_setzen("leise")
    try:
        vorher = plattform.angehalten_s()
        with pytest.raises(AttributeError):
            plattform.takt_zyklus(Proc(), plattform.LuefterRegler(lambda: None), lambda proc, s, b: True)
        import time as t
        t.sleep(0.05)
        assert plattform.angehalten_s() - vorher < 0.01
    finally:
        plattform.tempo_setzen("normal")
