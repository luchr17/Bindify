"""Step 3 (Nebenläufigkeit): Render-Dienst (HIGH-01..03, MED-22), Blender-Lauf und Abbruch (HIGH-02/04),
`Book` (HIGH-05/06, /Rotate). Kein echter Blender: ein Fake-Popen ersetzt ihn."""
import os
import signal
import subprocess
import sys
import threading
import time

import pymupdf
import pytest
from PIL import Image

from bindify import cli
from bindify import buch as buch_modul
from bindify import renderer as renderer_modul
import anordnung
import plattform
from bindify import render_dienst
from bindify.render_dienst import Auftrag, RenderDienst, schaetzung

posix = pytest.mark.skipif(os.name == "nt", reason="SIGSTOP/SIGKILL-Verhalten nur POSIX")


# ------------------------------------------------------------------ Hilfen
class FakePopen:
    """Blender-Ersatz: ``stdout`` liefert Zeilen und blockiert dann, bis ``kill()`` kommt oder ``dauer`` um ist.
    Die Ereignisse (kill, wait, close) stehen in ``ereignisse`` (Reihenfolge prüfbar)."""
    instanzen = []

    def __init__(self, dauer=0.0, zeilen=(), code=0, ereignisse=None):
        self.pid = 4242
        self._tot = threading.Event()
        self.dauer, self.zeilen, self.code = dauer, list(zeilen), code
        self.ereignisse = ereignisse if ereignisse is not None else []
        self.killed = False
        self.stdout = self._Stdout(self)
        FakePopen.instanzen.append(self)

    class _Stdout:
        def __init__(self, proc):
            self.proc = proc

        def __iter__(self):
            yield from self.proc.zeilen
            self.proc._tot.wait(self.proc.dauer)

        def close(self):
            self.proc.ereignisse.append("close")

    def poll(self):
        return (-9 if self.killed else self.code) if self._tot.is_set() or self.killed else None

    def kill(self):
        self.ereignisse.append("kill")
        self.killed = True
        self._tot.set()

    def wait(self, timeout=None):
        self._tot.wait(self.dauer if timeout is None else timeout)
        self._tot.set()
        self.ereignisse.append("wait")
        return -9 if self.killed else self.code


@pytest.fixture(autouse=True)
def sauber(monkeypatch):
    FakePopen.instanzen = []
    monkeypatch.setattr(plattform, "blender_version_pruefen", lambda blender: None)
    yield
    assert cli._LAUFEND == {}


def fake_popen(monkeypatch, **kw):
    """``plattform.blender_popen`` liefert ``FakePopen(**kw)``."""
    monkeypatch.setattr(plattform, "blender_popen", lambda blender, args, **k: FakePopen(**kw))


def warte(bedingung, timeout=5.0):
    ende = time.time() + timeout
    while time.time() < ende:
        if bedingung():
            return True
        time.sleep(0.005)
    raise AssertionError("Bedingung nicht erfüllt")


class Sammler:
    def __init__(self):
        self.ereignisse, self._s = [], threading.Lock()

    def __getattr__(self, name):
        def rueckruf(*args):
            with self._s:
                self.ereignisse.append((name, *args))
        return rueckruf

    def von(self, art):
        with self._s:
            return [e for e in self.ereignisse if e[0] == art]


def bild_schreiben(ziel):
    Image.new("RGB", (8, 6), (1, 2, 3)).save(ziel)
    return ziel


def dienst(render_fn, **kw):
    s = Sammler()
    d = RenderDienst(render_fn=render_fn, anordnung_fn=render_fn, buch_fn=lambda *a, **k: None,
                     laufend=cli._LAUFEND, fortschritt=s.fortschritt, fertig=s.fertig, fehler=s.fehler,
                     abgebrochen=s.abgebrochen, entprellung_s=0.0, tick_s=0.02, **kw)
    return d, s


def blender_render(tmp_path):
    """render_fn, die wie ``cli.render`` über ``_blender_laufen`` einen (Fake-)Prozess führt."""
    def render(book, idx, ziel, abbrechen=None, **opt):
        code, _tail = cli._blender_laufen("blender", "job.json", str(tmp_path), abbrechen)
        if code != 0:
            raise RuntimeError("Blender-Rendering fehlgeschlagen")
        return bild_schreiben(ziel)
    return render


# ------------------------------------------------------------------ HIGH-01: Abbruch trifft nur den eigenen Auftrag
def test_high01_abbruch_von_auftrag_1_beendet_blender_von_auftrag_2_nicht(tmp_path, monkeypatch):
    prozesse = []

    def popen(blender, args, **k):
        p = FakePopen(dauer=30 if not prozesse else 0.3)     # 1: hängt bis zum Abbruch; 2: rechnet kurz
        prozesse.append(p)
        return p
    monkeypatch.setattr(plattform, "blender_popen", popen)
    d, s = dienst(blender_render(tmp_path))
    try:
        t1 = d.vorschau(Auftrag(book="b", optionen={}))
        warte(lambda: len(prozesse) == 1)
        d.abbrechen()
        t2 = d.vorschau(Auftrag(book="b", optionen={}))          # sofort danach: der Killer-Thread von 1 läuft noch
        warte(lambda: s.von("fertig"))
        assert s.von("fertig")[0][1] == t2 and t1 != t2
        assert prozesse[0].killed and len(prozesse) == 2 and not prozesse[1].killed
        assert [e[1] for e in s.von("abgebrochen")] == [t1]
    finally:
        d.schliessen()


def test_high01_kill_auftrag_trifft_nur_eigene_prozesse():
    class P:
        killed = False

        def kill(self):
            self.killed = True
    fremd, eigen, spaeter = P(), P(), P()
    laufend = {fremd: "x"}
    d = RenderDienst(render_fn=lambda *a, **k: None, anordnung_fn=lambda *a, **k: None, buch_fn=lambda *a, **k: None,
                     laufend=laufend)
    job = render_dienst._Job(1, "vorschau")
    d._kill_auftrag(job)                                     # noch nicht gestartet: nichts zu beenden
    assert not fremd.killed
    job.vorbestand = frozenset(laufend)                       # Auftrag beginnt: `fremd` ist nicht seiner
    laufend[eigen] = "y"
    d._kill_auftrag(job)
    assert eigen.killed and not fremd.killed
    job.ende.set()                                            # Auftrag zu Ende, Nachfolger registriert Prozess
    laufend[spaeter] = "z"
    d._kill_auftrag(job)
    assert not spaeter.killed


# ------------------------------------------------------------------ HIGH-02: Abbruch zwischen Bögen, ETA
def test_high02_export_beginnt_nach_abbruch_keinen_weiteren_bogen_und_eta_bleibt_leer(tmp_path):
    aufrufe, holder = [], {}

    def render(book, idx, ziel, abbrechen=None, **opt):
        aufrufe.append((idx, abbrechen))
        holder["d"].abbrechen()                               # Abbruch mitten im ersten Bogen, der trotzdem fertig wird
        return bild_schreiben(ziel)
    d, s = dienst(render)
    holder["d"] = d
    jobs = [Auftrag(book="b", idx=i, optionen={"quality": "Hoch", "pixels": 100, "look": "repro"},
                    dateiname=f"{i}.png") for i in range(3)]
    ticket = d.export(jobs, str(tmp_path))
    warte(lambda: s.von("abgebrochen"))
    d.schliessen()
    assert [a[0] for a in aufrufe] == [0]                     # kein zweiter Bogen
    assert isinstance(aufrufe[0][1], threading.Event)          # der Render bekommt das Stopp-Event
    assert s.von("abgebrochen")[0][1] == ticket and s.von("fertig") == []
    assert d.eta == {}                                        # der abgebrochene Lauf verfälscht die Schätzung nicht


def test_high02_erfolgreicher_lauf_lernt_eta(tmp_path):
    d, s = dienst(lambda book, idx, ziel, **k: bild_schreiben(ziel))
    d.vorschau(Auftrag(book="b", optionen={"quality": "Vorschau", "pixels": 800, "look": "repro"}))
    warte(lambda: s.von("fertig"))
    d.schliessen()
    assert ("Vorschau", 800, "repro", "normal") in d.eta


def test_high02_render_bricht_vor_der_schweren_arbeit_ab():
    class Buch:                                               # jede Berührung wäre schwere Arbeit
        def __getattr__(self, name):
            raise AssertionError(f"Book.{name} berührt")
    ereignis = threading.Event()
    ereignis.set()
    with pytest.raises(cli.RenderAbbruch):
        cli.render(Buch(), 0, "x.png", abbrechen=ereignis)


def test_high02_blender_lauf_startet_nach_abbruch_keinen_prozess(monkeypatch, tmp_path):
    monkeypatch.setattr(plattform, "blender_popen", lambda *a, **k: pytest.fail("Blender gestartet"))
    ereignis = threading.Event()
    ereignis.set()
    with pytest.raises(cli.RenderAbbruch):
        cli._blender_laufen("blender", "job.json", str(tmp_path), ereignis)


# ------------------------------------------------------------------ HIGH-03: schliessen
def test_high03_schliessen_weist_neue_auftraege_ab_und_gibt_cpu_haken_frei(monkeypatch):
    monkeypatch.setattr(renderer_modul, "CPU_HINWEIS", None)
    d = RenderDienst()                                        # Standardfunktionen: hängt sich in CPU_HINWEIS ein
    assert renderer_modul.CPU_HINWEIS == d.cpu_hinweis_melden
    d.schliessen()
    assert renderer_modul.CPU_HINWEIS is None
    assert d.vorschau(Auftrag(book="b")) is None
    assert d.export([Auftrag(book="b")], "x.png") is None
    assert d.ganzes_buch("b", "x.pdf", als_pdf=True, per_bogen={}, optionen={}) is None


def test_high03_fremder_cpu_haken_bleibt(monkeypatch):
    monkeypatch.setattr(renderer_modul, "CPU_HINWEIS", None)
    d = RenderDienst()
    fremd = lambda: None
    renderer_modul.CPU_HINWEIS = fremd
    d.schliessen()
    assert renderer_modul.CPU_HINWEIS is fremd


def test_high03_frist_gilt_fuer_alle_threads_zusammen():
    frei = threading.Event()

    def haengt(book, idx, ziel, **k):
        frei.wait(30)                                         # ignoriert Abbruch: nur die Frist hilft
        return bild_schreiben(ziel)
    d, s = dienst(haengt)
    d.vorschau(Auftrag(book="b", optionen={}))
    time.sleep(0.1)
    d.vorschau(Auftrag(book="b", optionen={}))                # zweiter Thread wartet auf den ersten
    try:
        t0 = time.monotonic()
        d.schliessen(timeout=0.3)
        assert time.monotonic() - t0 < 0.55                   # nicht 2 × 0,3 s
    finally:
        frei.set()


def test_high03_schliessen_parallel_zu_neuen_auftraegen_wirft_nie():
    d, s = dienst(lambda book, idx, ziel, **k: bild_schreiben(ziel))
    fehler = []

    def start():
        try:
            for _ in range(15):
                d.vorschau(Auftrag(book="b", optionen={}))
        except Exception as e:                                # noqa: BLE001
            fehler.append(e)
    threads = [threading.Thread(target=start) for _ in range(4)]
    for t in threads:
        t.start()
    d.schliessen(timeout=3)
    for t in threads:
        t.join(5)
    assert fehler == []


# ------------------------------------------------------------------ MED-22
def test_med22_schaetzung_teilt_nie_durch_null():
    assert schaetzung(1.0, 0.0)[0] == render_dienst.MAX_ANTEIL
    assert schaetzung(-5.0, 10.0) == (0.0, 15.0) or schaetzung(-5.0, 10.0)[0] == 0.0
    anteil, rest = schaetzung(0.0, -3.0)
    assert 0.0 <= anteil <= 1.0 and rest >= 0.0


def test_med22_kein_wanduhr_zeit_im_dienst():
    import inspect
    assert "time.time(" not in inspect.getsource(render_dienst)       # monotonic: NTP-Sprünge ändern nichts


def test_med22_ganzes_buch_mit_null_frames_teilt_nicht_durch_null():
    def buch(book, ziel, *, on_progress, **k):
        on_progress(1, 0)
        on_progress(2, 0)
        return ziel
    s = Sammler()
    d = RenderDienst(render_fn=lambda *a, **k: None, anordnung_fn=lambda *a, **k: None, buch_fn=buch, laufend={},
                     fortschritt=s.fortschritt, fertig=s.fertig, fehler=s.fehler)
    d.ganzes_buch("b", "x.pdf", als_pdf=True, per_bogen={}, optionen={})
    warte(lambda: s.von("fertig") or s.von("fehler"))
    d.schliessen()
    assert s.von("fehler") == [] and len(s.von("fertig")) == 1


# ------------------------------------------------------------------ HIGH-04: Blender-Lauf
def test_high04_lauf_liefert_code_und_log_und_meldet_ab(monkeypatch, tmp_path):
    fake_popen(monkeypatch, zeilen=["GERAET: GPU\n", "Sample 3/8\n", "fertig\n"], code=0)
    fortschritt = []
    code, tail = cli._blender_laufen("blender", "job.json", str(tmp_path), None, fortschritt.append)
    assert code == 0 and tail[-1] == "fertig" and fortschritt == ["3/8"]


def test_high04_finally_beendet_wartet_und_schliesst_vor_dem_aufraeumen(monkeypatch, tmp_path):
    ereignisse = []
    fake_popen(monkeypatch, dauer=30, zeilen=["Sample 1/2\n"], ereignisse=ereignisse)

    def kaputt(_):
        assert cli._LAUFEND, "Prozess muss während des Laufs angemeldet sein"
        raise ValueError("Rückruf kaputt")
    with pytest.raises(ValueError):
        cli._blender_laufen("blender", "job.json", str(tmp_path), None, kaputt)
    assert ereignisse == ["kill", "wait", "close"]            # erst danach darf der Aufrufer rmtree(tmp) aufrufen
    assert cli._LAUFEND == {}


def test_high04_cpu_hinweis_wird_gemeldet(monkeypatch, tmp_path):
    fake_popen(monkeypatch, zeilen=["GERAET: CPU\n"])
    gemeldet = []
    monkeypatch.setattr(renderer_modul, "CPU_HINWEIS", lambda: gemeldet.append(1))
    cli._blender_laufen("blender", "job.json", str(tmp_path))
    assert gemeldet == [1]


def test_high04_laufend_register_ist_unter_sperre_nebenlaeufig_sicher(monkeypatch, tmp_path):
    assert cli._LAUFEND_LOCK.acquire(False) and not cli._LAUFEND_LOCK.acquire(False)
    cli._LAUFEND_LOCK.release()
    fake_popen(monkeypatch, zeilen=["x\n"])
    fehler = []

    def lauf():
        try:
            for _ in range(30):
                cli._blender_laufen("blender", "job.json", str(tmp_path))
        except Exception as e:                                # noqa: BLE001
            fehler.append(e)
    threads = [threading.Thread(target=lauf) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(20)
    assert fehler == [] and cli._LAUFEND == {}


@posix
def test_high04_abbruch_waehrend_sigstop_beendet_sofort(monkeypatch, tmp_path):
    """Der Takt-Regler hält Blender an: `for line in proc.stdout` blockiert. Der Wächter muss ihn trotzdem beenden."""
    proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"], stdout=subprocess.PIPE, text=True)
    monkeypatch.setattr(plattform, "blender_popen", lambda *a, **k: proc)
    ereignis, ergebnis = threading.Event(), []

    def lauf():
        try:
            cli._blender_laufen("blender", "job.json", str(tmp_path), ereignis)
        except cli.RenderAbbruch:
            ergebnis.append("abbruch")
    try:
        t = threading.Thread(target=lauf)
        t.start()
        warte(lambda: cli._LAUFEND)
        os.kill(proc.pid, signal.SIGSTOP)
        warte(lambda: subprocess.run(["ps", "-o", "stat=", "-p", str(proc.pid)], capture_output=True,
                                     text=True).stdout.strip().startswith("T"))
        t0 = time.monotonic()
        ereignis.set()
        t.join(3)
        assert not t.is_alive() and ergebnis == ["abbruch"] and time.monotonic() - t0 < 2
        assert proc.poll() == -signal.SIGKILL and proc.stdout.closed
    finally:
        proc.kill()
        proc.wait()


def test_high04_atexit_ueberlebt_fehler_und_raeumt_auf(tmp_path):
    class Kaputt:
        def kill(self):
            raise OSError("schon weg")

        def poll(self):
            return None

        def wait(self, timeout=None):
            raise subprocess.TimeoutExpired("x", 1)
        stdout = None
    ordner = tmp_path / "bindify_render_x"
    ordner.mkdir()
    cli._LAUFEND[Kaputt()] = str(ordner)
    try:
        cli._beim_beenden_aufraeumen()
        assert not ordner.exists()
    finally:
        cli._LAUFEND.clear()


# ------------------------------------------------------------------ Hilfen für PDFs
def pdf(pfad, seiten=2, breite=300, hoehe=400, text="Hallo"):
    d = pymupdf.open()
    for i in range(seiten):
        p = d.new_page(width=breite, height=hoehe)
        p.insert_text((40, 80), f"{text} {i}", fontsize=20)
    d.save(str(pfad))
    d.close()
    return str(pfad)


# ------------------------------------------------------------------ HIGH-05: Zugriff nur unter Sperre
def test_high05_page_image_und_woerter_warten_auf_die_sperre(tmp_path):
    from textebene import woerter
    with cli.Book(pdf(tmp_path / "a.pdf")) as book:
        fertig = {"bild": threading.Event(), "woerter": threading.Event()}
        with book.sperre:                                     # anderer Thread arbeitet gerade im Dokument
            t1 = threading.Thread(target=lambda: (book.page_image(book.pages[0], 50), fertig["bild"].set()))
            t2 = threading.Thread(target=lambda: (woerter(book, book.pages[0]), fertig["woerter"].set()))
            t1.start()
            t2.start()
            time.sleep(0.2)
            assert not fertig["bild"].is_set() and not fertig["woerter"].is_set()
        assert fertig["bild"].wait(5) and fertig["woerter"].wait(5)
        t1.join()
        t2.join()


def test_high05_zwei_threads_gleichzeitig_liefern_dieselben_ergebnisse(tmp_path):
    from textebene import woerter
    with cli.Book(pdf(tmp_path / "a.pdf", seiten=4)) as book:
        erwartet = [(book.page_image(e, 60).tobytes()[:150], woerter(book, e)) for e in book.pages]
        fehler = []

        def lauf():
            try:
                for _ in range(15):
                    for e, (px, w) in zip(book.pages, erwartet):
                        assert book.page_image(e, 60).tobytes()[:150] == px
                        assert woerter(book, e) == w
            except Exception as ex:                           # noqa: BLE001
                fehler.append(ex)
        threads = [threading.Thread(target=lauf) for _ in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(30)
        assert fehler == []


# ------------------------------------------------------------------ HIGH-06: Book-Randfälle
def test_high06_verschluesseltes_pdf_gibt_deutsche_meldung(tmp_path):
    d = pymupdf.open()
    d.new_page()
    ziel = tmp_path / "geheim.pdf"
    d.save(str(ziel), encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="a", owner_pw="b")
    d.close()
    with pytest.raises(ValueError, match="passwortgeschützt"):
        cli.Book(str(ziel))


def test_high06_pdf_ohne_seiten(tmp_path):
    ziel = tmp_path / "leer.pdf"
    ziel.write_bytes(b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n2 0 obj<</Type/Pages/Kids[]/Count 0>>endobj\n"
                     b"trailer<</Root 1 0 R/Size 3>>\n%%EOF\n")
    with pytest.raises(ValueError, match="keine Seiten"):
        cli.Book(str(ziel))


def test_high06_kein_pdf_und_fehlende_datei(tmp_path):
    bild = tmp_path / "b.gif"                       # PNG/JPEG/TIFF öffnet Book als Bildfolge; GIF bleibt „kein PDF“
    Image.new("RGB", (10, 10)).save(bild)
    with pytest.raises(ValueError, match="kein PDF"):
        cli.Book(str(bild))
    text = tmp_path / "t.pdf"
    text.write_text("kein PDF, nur Text")
    with pytest.raises(ValueError):
        cli.Book(str(text))
    with pytest.raises(ValueError, match="nicht gefunden"):
        cli.Book(str(tmp_path / "gibt-es-nicht.pdf"))


def test_high06_trimbox_ohne_flaeche_und_handle_wird_geschlossen(tmp_path, monkeypatch):
    pfad = pdf(tmp_path / "a.pdf")
    geoeffnet = []
    echt = pymupdf.open

    def merken(*a, **k):
        d = echt(*a, **k)
        geoeffnet.append(d)
        return d
    monkeypatch.setattr(cli.pymupdf, "open", merken)
    monkeypatch.setattr(buch_modul, "seitenbox", lambda page: pymupdf.Rect(0, 0, 0, 0))
    with pytest.raises(ValueError, match="Seite 1 hat keine gültige Größe"):
        cli.Book(pfad)
    assert len(geoeffnet) == 1 and geoeffnet[0].is_closed     # kein Handle-Leck bei Fehlern im Konstruktor


def test_high06_kontextmanager_schliesst_und_close_ist_mehrfach_aufrufbar(tmp_path):
    with cli.Book(pdf(tmp_path / "a.pdf")) as book:
        assert not book.doc.is_closed
    assert book.doc.is_closed
    book.close()
    book.close()


def test_high06_render_anordnung_oeffnet_jedes_pdf_einmal_und_schliesst_alle(tmp_path, monkeypatch):
    p1, p2 = pdf(tmp_path / "eins.pdf"), pdf(tmp_path / "zwei.pdf")
    instanzen = []
    echt = cli.Book

    def zaehlen(pfad):
        b = echt(pfad)
        instanzen.append(b)
        return b
    monkeypatch.setattr(buch_modul, "Book", zaehlen)
    monkeypatch.setattr(renderer_modul, "_alte_reste_gedrosselt", lambda: None)
    fake_popen(monkeypatch, code=1, zeilen=["Fehler\n"])
    a = {"spalten": 3, "reihen": 1, "buecher": [{"pdf": p1, "zelle": [0, 0]}, {"pdf": p1, "zelle": [1, 0]},
                                                 {"pdf": p2, "zelle": [2, 0]}]}
    with pytest.raises(RuntimeError, match="Blender-Rendering fehlgeschlagen"):
        anordnung.render_anordnung(a, str(tmp_path / "aus.png"), qualitaet="Vorschau", blender="blender")
    assert [os.path.basename(b.path) for b in instanzen] == ["eins.pdf", "zwei.pdf"]      # eins nur einmal geöffnet
    assert all(b.doc.is_closed for b in instanzen)
    assert cli._AKTIVE_TMP == set()                  # Arbeitsordner abgemeldet und gelöscht


def test_high06_render_anordnung_schliesst_buecher_auch_bei_ungueltigem_pdf(tmp_path, monkeypatch):
    gut = pdf(tmp_path / "gut.pdf")
    schlecht = tmp_path / "schlecht.pdf"
    schlecht.write_text("kaputt")
    instanzen = []
    echt = cli.Book

    def zaehlen(pfad):
        b = echt(pfad)
        instanzen.append(b)
        return b
    monkeypatch.setattr(buch_modul, "Book", zaehlen)
    a = {"spalten": 2, "reihen": 1, "buecher": [{"pdf": gut, "zelle": [0, 0]}, {"pdf": str(schlecht), "zelle": [1, 0]}]}
    with pytest.raises(ValueError):
        anordnung.render_anordnung(a, str(tmp_path / "aus.png"), qualitaet="Vorschau", blender="blender")
    assert len(instanzen) == 1 and instanzen[0].doc.is_closed


# ------------------------------------------------------------------ /Rotate (Nachtrag aus Step 2)
def test_rotate_page_image_und_masse_nutzen_gedrehte_trimbox(tmp_path):
    """Trimbox 200×300 pt (Hochformat) mit /Rotate 90 = Querformat 300×200 = Druckbogen. Der Clip muss im gedrehten
    Raum liegen: richtige Größe, Markierung an der richtigen Ecke."""
    d = pymupdf.open()
    p = d.new_page(width=300, height=400)
    p.set_trimbox(pymupdf.Rect(20, 40, 220, 340))
    p.draw_rect(pymupdf.Rect(20, 40, 60, 80), color=None, fill=(1, 0, 0))      # links oben der ungedrehten Trimbox
    p.set_rotation(90)                                                          # im Uhrzeigersinn: Marke rechts oben
    ziel = tmp_path / "rot.pdf"
    d.save(str(ziel))
    d.close()
    with cli.Book(str(ziel)) as book:
        assert book.pages == [(0, 0), (0, 1)]                  # gedreht ist es ein Querformat: Druckbogen
        assert book.page_w_mm == pytest.approx(150 * cli.MM_PER_PT)
        assert book.page_h_mm == pytest.approx(200 * cli.MM_PER_PT)
        rechts = book.page_image(book.pages[1], 72)
        links = book.page_image(book.pages[0], 72)
        assert rechts.size == links.size == (150, 200)
        assert rechts.getpixel((rechts.width - 3, 3))[0] > 200 and rechts.getpixel((rechts.width - 3, 3))[1] < 60
        assert links.getpixel((3, 3)) == (255, 255, 255)


def test_high01_abgeloeste_vorschau_ist_gestoppt_bevor_der_neue_thread_startet():
    """Sonst meldet der alte Auftrag noch einen Fortschritt, den die Oberfläche (veraltetes Ticket) als aktuell zeigt."""
    frei = threading.Event()

    def haengt(book, idx, ziel, **k):
        frei.wait(5)
        return bild_schreiben(ziel)
    d, s = dienst(haengt)
    gesehen = []
    try:
        d.vorschau(Auftrag(book="b", optionen={}))
        warte(lambda: d._jobs and d._jobs[0].vorbestand is not None)

        def lauf(job, vorher, arbeit, entprellen):
            gesehen.append([j.stop.is_set() for j in vorher])
            job.ende.set()
        d._lauf = lauf
        d.vorschau(Auftrag(book="b", optionen={}))
        warte(lambda: gesehen)
        assert gesehen == [[True]]
    finally:
        frei.set()
        d.schliessen()
