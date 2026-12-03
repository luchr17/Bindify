"""Render-Dienst: Vorschau, Export, Ganzes Buch, Abbruch und Fortschritt, ohne GUI-Import.

Übernimmt das Verhalten der früheren tkinter-Oberfläche (`start`, `tick`, `finished`,
`_stand_preview_start`, `ganzes_buch`, `eta`, CPU-Hinweis, Abbruch über `_LAUFEND`), damit eine
Oberfläche nur noch anzeigt.

Threads und Ereignisse
----------------------
Jeder Auftrag läuft in einem eigenen Daemon-Thread. Die Rückrufe werden **aus diesen Worker-Threads**
aufgerufen, nicht aus dem Haupt-Thread der Oberfläche. Die Oberfläche (später Qt) leitet sie selbst in
ihren Haupt-Thread weiter (z. B. Signal mit `Qt.QueuedConnection`, tkinter: `root.after(0, ...)`).
Pro Ticket kommt zuerst beliebig oft `fortschritt`, am Ende genau eines von `fertig`, `fehler`,
`abgebrochen`. Danach kommt für dieses Ticket nichts mehr. Eine Ausnahme im Rückruf wird auf stderr
gemeldet und stört den Dienst nicht.

    fortschritt(ticket, anteil, rest_s)   anteil 0..1, rest_s in Sekunden oder None (unbekannt)
    fertig(ticket, ergebnis)              Vorschau: PIL-Bild (RGB, Transparenz auf Weiß);
                                          Export/Ganzes Buch: Pfad (Datei bzw. Ordner)
    fehler(ticket, text)                  Render fehlgeschlagen
    abgebrochen(ticket)                   `abbrechen()` oder `schliessen()` hat den Auftrag beendet
    cpu_hinweis()                         einmalig: Blender rendert auf der CPU (langsam)

Eine Vorschau, die eine neuere Vorschau oder ein Export ablöst, verschwindet still (kein Ereignis):
Es zählt nur das neueste Ticket.

Regeln
------
* `vorschau()` entprellt (Standard 300 ms), beendet die laufende Vorschau samt Blender-Prozess und
  liefert nur das Ergebnis des neuesten Tickets.
* Läuft ein Export oder „Ganzes Buch“, gehört der Blender-Prozess diesem Auftrag: `vorschau()`,
  `export()` und `ganzes_buch()` liefern dann `None` (Oberfläche: Knopf sperren). Der Export dagegen
  löst eine laufende Vorschau ab.
* Es läuft nie mehr als ein Render gleichzeitig.
* Abbruch trifft nur den eigenen Auftrag: `abbrechen()` setzt dessen Stopp-Event (die Render-Funktionen beenden
  ihren Blender selbst) und beendet zusätzlich die Prozesse in `laufend`, die erst nach dem Start dieses Auftrags
  dort eingetragen wurden. Ein später gestarteter Auftrag bleibt unberührt.
* **Eine Instanz je Prozess:** `bindify.renderer._LAUFEND` ist global; der Abbruch beendet auch fremde Einträge, die
  während des Auftrags dort erscheinen. Eine zweite Instanz mit eigenem Auftrag würde also den der ersten töten.
* `schliessen()` weist danach neue Aufträge ab (`None`) und gibt den CPU-Hinweis-Haken in `bindify.renderer` frei.
"""
import dataclasses
import json
import os
import re
import sys
import tempfile
import threading
import time
import traceback
from dataclasses import dataclass, field

from PIL import Image

import plattform
from bindify import kodierung
from bindify.renderer import RenderAbbruch, freier_pfad

STANDARD_DAUER_S = 30.0     # Schätzung ohne Messung (wie `eta.get(key, 30.0)` in der tkinter-GUI)
# Dauer je Tempo relativ zueinander, nur zum Umrechnen einer Messung mit anderem Tempo.
# ponytail: grobe Annahme (Leise rechnet auf Effizienzkernen und pausiert im Takt); genauer wird es mit der ersten Messung.
TEMPO_FAKTOR = {"schnell": 1.0, "normal": 1.1, "leise": 3.0}
ETA_DATEI = "render_dauer.json"     # gemessene Dauern im Einstellungsordner (``plattform.config_datei``)
MAX_ANTEIL = 0.97           # Balken bleibt unter 100 %, bis der Render wirklich fertig ist
MIN_ETA_S = 0.05            # kleinste Dauer, mit der `schaetzung` rechnet
MIN_SAMPLES = 0.02          # ab so viel gemeldeten Samples zählt der echte Fortschritt statt der Schätzung


@dataclass
class Auftrag:
    """Ein Render. `optionen` geht unverändert als **kwargs an `render()` (bzw. `render_anordnung()`).
    `anordnung` (Dict wie `anordnung.laden`) statt `book`/`idx`: Anordnung rendern.
    `dateiname`: nur für Export mehrerer Aufträge in einen Ordner."""
    book: object = None
    idx: int = 0
    optionen: dict = field(default_factory=dict)
    anordnung: dict = None
    dateiname: str = None


def schaetzung(vergangen_s, eta_s, samples=None):
    """(Anteil 0..0,97, Rest in s). Ohne ``samples`` nach der Dauer des letzten gleichartigen Renders. ``samples``
    (0..1, aus Blenders „Sample x/y“): ab MIN_SAMPLES zählt der echte Fortschritt, der Rest wird aus der bisherigen
    Rechenzeit hochgerechnet; Szene aufbauen, Entrauschen und Speichern sind darin nicht enthalten."""
    eta_s = max(MIN_ETA_S, eta_s)                  # eine ~0 s „gemessene“ Dauer darf nicht durch 0 teilen lassen
    vergangen_s = max(0.0, vergangen_s)
    if samples is not None and samples >= MIN_SAMPLES:
        samples = min(1.0, samples)
        return min(MAX_ANTEIL, samples * MAX_ANTEIL), vergangen_s * (1 - samples) / samples
    return min(MAX_ANTEIL, vergangen_s / eta_s), max(0.0, eta_s - vergangen_s)


_SAMPLE = re.compile(r"(\d+)\s*/\s*(\d+)")


def sample_anteil(text):
    """„12/64“ (Text nach „Sample “ in Blenders Ausgabe) -> 0.1875; None, wenn nicht lesbar."""
    m = _SAMPLE.search(text or "")
    if not m or int(m.group(2)) <= 0:
        return None
    return min(1.0, int(m.group(1)) / int(m.group(2)))


def _schluessel(optionen, tempo=None):
    """(Güte, Pixel, Art, Tempo). Art: Look, bei Stehend "stehend"; die Anordnung hat deutsche Schlüssel."""
    if "qualitaet" in optionen:
        return optionen.get("qualitaet"), optionen.get("pixel"), "anordnung", tempo or plattform.TEMPO
    art = "stehend" if optionen.get("cover") == "stand" else optionen.get("look")
    return optionen.get("quality"), optionen.get("pixels"), art, tempo or plattform.TEMPO


def dauer_schaetzen(eta, optionen, tempo=None):
    """Geschätzte Dauer eines Renders in s: die Messung für genau diese Güte, Pixelzahl, Art und dieses Tempo; sonst
    eine Messung mit anderem Tempo, umgerechnet mit ``TEMPO_FAKTOR``; sonst ``STANDARD_DAUER_S``."""
    key = _schluessel(optionen, tempo)
    if key in eta:
        return eta[key]
    for k, dauer in list(eta.items()):         # Kopie: ein Render-Thread kann gerade messen
        if k[:3] == key[:3] and k[3] in TEMPO_FAKTOR:
            return dauer * TEMPO_FAKTOR.get(key[3], 1.0) / TEMPO_FAKTOR[k[3]]
    return STANDARD_DAUER_S


def buch_schaetzen(eta, book, per_bogen, optionen, tempo=None):
    """Geschätzte Dauer von „Ganzes Buch“ (mit Umschlagseiten, wie ``ganzes_buch``): Summe der Schätzungen je Frame,
    Optionen je Frame wie in ``render_buch``."""
    from bindify import boegen
    je_frame = optionen.get("per_frame", False)
    return sum(dauer_schaetzen(eta, {**per_bogen.get(k if je_frame else fr["orig"], {}), **optionen}, tempo)
               for k, fr in enumerate(boegen.liste(book)))


def eta_laden(pfad):
    """Gemessene Dauern aus ``pfad`` (JSON-Liste ``[[Güte, Pixel, Art, Tempo], s]``); kaputt oder fehlend: leer."""
    try:
        with open(pfad, encoding="utf-8") as f:
            return {tuple(k): float(s) for k, s in json.load(f) if len(k) == 4 and float(s) > 0}
    except (OSError, ValueError, TypeError):
        return {}


def eta_speichern(pfad, eta):
    """Atomar schreiben (erst Temp-Datei, dann umbenennen); ein Fehler kostet nur die Schätzung."""
    ordner = os.path.dirname(os.path.abspath(pfad))
    tmp = None
    try:
        os.makedirs(ordner, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=".dauer_", suffix=".tmp", dir=ordner)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump([[list(k), s] for k, s in eta.items()], f, ensure_ascii=False)
        os.replace(tmp, pfad)
        tmp = None
    except OSError:
        pass
    finally:
        if tmp is not None:
            try:
                os.remove(tmp)
            except OSError:
                pass


def _vorschaubild(pfad):
    """Vorschaubild mit Transparenz (RGBA), wenn der Render welche hat: die Oberfläche zeigt sie je nach Dateiformat
    als Schachbrett (PNG, TIFF) oder auf Weiß (JPEG, PDF), ``vorschau.wie_export``."""
    with Image.open(pfad) as bild:
        return bild.convert("RGBA" if bild.mode in ("RGBA", "LA", "PA") or "transparency" in bild.info else "RGB")


def _als_vorlage(auftrag, pfad, tmp, n, vorlagen):
    """Zielgröße bei mehreren JPEGs (Markierte): der Render schreibt eine PNG-Vorlage, kodiert wird erst nach allen
    Bögen mit einem gemeinsamen Maßstab, damit alle Bilder gleich viele Pixel behalten."""
    if n < 2 or auftrag.anordnung is not None or not auftrag.optionen.get("ziel_mb") \
            or not pfad.lower().endswith((".jpg", ".jpeg")):
        return auftrag
    vorlage = os.path.join(tmp, f"vorlage_{len(vorlagen):04d}.png")
    vorlagen.append(vorlage)
    return dataclasses.replace(auftrag, optionen={**auftrag.optionen, "jpeg_vorlage": vorlage})


class _Job:
    def __init__(self, ticket, art):
        self.ticket, self.art = ticket, art        # art: "vorschau" | "export" | "ganz"
        self.stop = threading.Event()              # abbrechen oder ablösen
        self.ersetzt = False                       # abgelöst: still verwerfen
        self.ende = threading.Event()              # Render/Abbruch vorbei (Blender-Prozess ist weg)
        self.thread = None
        self.vorbestand = None                     # Prozesse in `laufend`, als der Auftrag zu rendern begann (nicht seine)


class RenderDienst:
    """`render_fn`, `anordnung_fn`, `buch_fn` ersetzbar (Tests: Fake). Standard (None):
    `renderer.render`, `anordnung.render_anordnung`, `renderer.render_buch` (`bindify.renderer`), geladen erst beim Anlegen,
    und `renderer._LAUFEND` als `laufend` (Blender-Prozesse → Temp-Ordner, Abbruch ruft `proc.kill()`).
    Mit dem Standard-`render_fn` hängt sich `cpu_hinweis` in `renderer.CPU_HINWEIS` ein.
    `eta`: (Güte, Pixel, Art, Tempo) → gemessene Renderdauer in s (``dauer_schaetzen``); mit `eta_datei` geladen und
    nach jeder Messung gespeichert (ohne: nur im Speicher, z. B. in Tests)."""

    def __init__(self, render_fn=None, anordnung_fn=None, buch_fn=None, *, fortschritt=None, fertig=None,
                 fehler=None, abgebrochen=None, cpu_hinweis=None, entprellung_s=0.3, tick_s=0.2, laufend=None,
                 eta_datei=None):
        self._cpu_modul = None                     # Modul, dessen CPU_HINWEIS auf uns zeigt (schliessen() gibt es frei)
        from bindify import renderer
        self._laufend_sperre = renderer._LAUFEND_LOCK   # schützt `laufend` (Render-Threads tragen ein und aus)
        if None in (render_fn, anordnung_fn, buch_fn, laufend):
            import anordnung
            self._render = render_fn or renderer.render
            self._anordnung = anordnung_fn or anordnung.render_anordnung
            self._buch = buch_fn or renderer.render_buch
            self._laufend = renderer._LAUFEND if laufend is None else laufend
            if render_fn is None:
                renderer.CPU_HINWEIS = self.cpu_hinweis_melden
                self._cpu_modul = renderer
        else:
            self._render, self._anordnung, self._buch, self._laufend = render_fn, anordnung_fn, buch_fn, laufend
        self._rueckrufe = dict(fortschritt=fortschritt, fertig=fertig, fehler=fehler, abgebrochen=abgebrochen,
                               cpu_hinweis=cpu_hinweis)
        self.entprellung_s, self.tick_s = entprellung_s, tick_s
        self.eta_datei = eta_datei
        self.eta = eta_laden(eta_datei) if eta_datei else {}
        self._eta_sperre = threading.Lock()
        self._sperre = threading.Lock()
        self._ende_sperre = threading.Lock()       # `ende` setzen und Prozesse eines Auftrags beenden schließen sich aus
        self._jobs = []
        self._ticket = 0
        self._cpu_gemeldet = False
        self._geschlossen = False

    # ------------------------------------------------------------ öffentlich
    @property
    def beschaeftigt(self):
        """Läuft (oder wartet, entprellt) irgendein Auftrag?"""
        with self._sperre:
            return any(not j.ende.is_set() for j in self._jobs)

    def vorschau(self, auftrag):
        """Vorschau-Ticket; Ergebnis kommt als `fertig(ticket, bild)`. `None`, wenn ein Export/Ganzes Buch läuft."""
        def arbeit(job):
            with tempfile.TemporaryDirectory(prefix="bindify_vorschau_") as tmp:
                out = os.path.join(tmp, "vorschau.png")
                self._einzeln(job, auftrag, out, 0, 1, 0.0)
                return _vorschaubild(out)
        return self._starten("vorschau", arbeit, entprellen=True)

    def export(self, auftraege, ziel):
        """Rendert die Aufträge nacheinander. Ein Auftrag ohne `dateiname`: `ziel` ist die Datei;
        sonst ist `ziel` der Ordner und jeder Auftrag braucht einen `dateiname`. `fertig(ticket, ziel)`.
        `None`, wenn schon ein Export/Ganzes Buch läuft; löst eine laufende Vorschau ab."""
        auftraege = list(auftraege)
        if not auftraege:
            raise ValueError("Keine Aufträge zum Exportieren.")
        if len(auftraege) > 1 and not all(a.dateiname for a in auftraege):
            raise ValueError("Mehrere Aufträge brauchen je einen Dateinamen.")

        def arbeit(job):
            with tempfile.TemporaryDirectory(prefix="bindify_vorlagen_") as tmp:
                vorlagen, pfade, ziel_mb = [], [], None
                for i, a in enumerate(auftraege):
                    if job.stop.is_set():              # abgebrochen: keine weiteren Bögen beginnen
                        break
                    pfad = freier_pfad(os.path.join(ziel, a.dateiname)) if a.dateiname else ziel   # Datei: Dialog fragte
                    while pfad in pfade:               # noch nicht geschrieben (Vorlage): nicht doppelt vergeben
                        pfad = freier_pfad(os.path.splitext(pfad)[0] + "_2" + os.path.splitext(pfad)[1])
                    os.makedirs(os.path.dirname(os.path.abspath(pfad)), exist_ok=True)
                    spaeter = sum(dauer_schaetzen(self.eta, b.optionen) for b in auftraege[i + 1:])
                    a = _als_vorlage(a, pfad, tmp, len(auftraege), vorlagen)
                    if a.optionen.get("jpeg_vorlage"):
                        ziel_mb = a.optionen["ziel_mb"]
                        pfade.append(pfad)
                    self._einzeln(job, a, pfad, i, len(auftraege), spaeter)
                if vorlagen and not job.stop.is_set():  # Zielgröße mehrerer JPEGs: ein Maßstab für alle
                    def pruefen():
                        if job.stop.is_set():
                            raise RenderAbbruch()
                    kodierung.jpegs_auf_ziel(vorlagen, pfade, ziel_mb, pruefen)
            return ziel
        return self._starten("export", arbeit)

    def ganzes_buch(self, book, ziel, *, als_pdf, per_bogen, optionen, umschlag_seiten=True):
        """`renderer.render_buch` im Dienst: `ziel` ist die PDF-Datei bzw. der Bildordner. Fortschritt je Frame,
        Rest = Dauer je Frame × verbleibende Frames. Dauer je Frame: bisheriger Schnitt, solange das Tempo gleich
        blieb, sonst (und vor dem ersten Frame) die Schätzung. Am Ende wird der Schnitt je Frame gemessen."""
        def arbeit(job):
            t0, key = time.monotonic(), _schluessel(optionen)
            frames = [0]

            def frame(k, n):
                frames[0] = n
                if not job.stop.is_set():
                    n = max(1, n)
                    je_frame = ((time.monotonic() - t0) / (k - 1) if k > 1 and key[3] == plattform.TEMPO
                                else dauer_schaetzen(self.eta, optionen))
                    self._melden("fortschritt", job.ticket, (k - 1) / n, je_frame * (n - k + 1))
            self._buch(book, ziel, als_pdf=als_pdf, per_bogen=per_bogen, on_progress=frame, abbrechen=job.stop,
                       umschlag_seiten=umschlag_seiten, **optionen)
            if not job.stop.is_set() and frames[0]:
                self._messen(key, (time.monotonic() - t0) / frames[0])
            return ziel
        return self._starten("ganz", arbeit)

    def abbrechen(self):
        """Laufenden Auftrag beenden (Blender-Prozess beenden, nichts am Ziel) → `abgebrochen(ticket)`."""
        with self._sperre:
            aktiv = [j for j in self._jobs if not j.ende.is_set()]
        for j in aktiv:
            j.stop.set()
        self._beenden_und_warten(aktiv, blockieren=False)

    def schliessen(self, timeout=10.0):
        """App-Ende: alles abbrechen und auf die Worker warten (kein hängender Blender, kein Temp-Rest). Danach nehmen
        `vorschau()`, `export()` und `ganzes_buch()` nichts mehr an (`None`). `timeout` gilt für alles zusammen."""
        with self._sperre:
            self._geschlossen = True
        self.abbrechen()
        frist = time.monotonic() + timeout
        with self._sperre:
            threads = [j.thread for j in self._jobs if j.thread is not None]
        for t in threads:
            t.join(max(0.0, frist - time.monotonic()))
        modul = self._cpu_modul
        if modul is not None and modul.CPU_HINWEIS == self.cpu_hinweis_melden:
            modul.CPU_HINWEIS = None               # der Haken zeigte sonst auf einen toten Dienst

    def tempo_anwenden(self):
        """Das aktuelle ``plattform.TEMPO`` auch auf den laufenden Blender-Prozess anwenden (QoS, nice; der Lüftertakt
        liest ``TEMPO`` selbst). None: kein Blender läuft; True: gilt sofort voll; False: ein Teil (höhere Priorität)
        gilt erst ab dem nächsten Blender-Start. Die Thread-Zahl gilt immer erst ab dem nächsten Start (nächster Bogen)."""
        pids = [p for p in (getattr(proc, "pid", None) for proc in self._laufende()) if p]
        if not pids:
            return None
        return all([plattform.tempo_laufend(pid) for pid in pids])

    def cpu_hinweis_melden(self):
        """Vom Render-Thread aufgerufen, wenn Blender "GERAET: CPU" meldet; löst `cpu_hinweis()` einmalig aus."""
        with self._sperre:
            if self._cpu_gemeldet:
                return
            self._cpu_gemeldet = True
        self._melden("cpu_hinweis")

    # ------------------------------------------------------------ intern
    def _laufende(self):
        """Momentaufnahme der laufenden Blender-Prozesse, unter ``renderer._LAUFEND_LOCK`` gelesen."""
        with self._laufend_sperre:
            return list(self._laufend)

    def _messen(self, key, dauer_s):
        """Gemessene Dauer merken (und speichern). Hat sich das Tempo seit dem Start geändert, ist sie gemischt: weg."""
        if key[3] != plattform.TEMPO:
            return
        with self._eta_sperre:
            self.eta[key] = dauer_s
            if self.eta_datei:
                eta_speichern(self.eta_datei, self.eta)

    def _melden(self, name, *args):
        rueckruf = self._rueckrufe.get(name)
        if rueckruf:
            try:
                rueckruf(*args)
            except Exception:
                traceback.print_exc(file=sys.stderr)

    def _kill_auftrag(self, job):
        """Die Blender-Prozesse dieses Auftrags beenden: die, die in `laufend` standen, als er zu rendern begann, und
        die danach dazukamen. Ein schon beendeter Auftrag (dessen Nachfolger evtl. läuft) bleibt unberührt."""
        with self._ende_sperre:
            if job.ende.is_set() or job.vorbestand is None:
                return
            for proc in [p for p in self._laufende() if p not in job.vorbestand]:
                try:
                    proc.kill()
                except Exception:
                    pass

    def _beenden_und_warten(self, jobs, blockieren=True):
        """Blender-Prozess der Jobs beenden. `kill` wiederholen, bis die Jobs fertig sind: ein Job zwischen
        „Stopp geprüft“ und `Popen` würde sonst einen verwaisten Blender starten."""
        if not jobs:
            return
        for j in jobs:
            self._kill_auftrag(j)

        def warten():
            for j in jobs:
                while not j.ende.wait(0.05):
                    self._kill_auftrag(j)
        if blockieren:
            warten()
        else:
            threading.Thread(target=warten, daemon=True).start()

    def _starten(self, art, arbeit, entprellen=False):
        with self._sperre:
            if self._geschlossen:
                return None
            aktiv = [j for j in self._jobs if not j.ende.is_set()]
            if any(j.art != "vorschau" for j in aktiv):
                return None                        # Export/Ganzes Buch läuft: der Blender gehört ihm
            for j in aktiv:                        # alte Vorschau(en) ablösen; ein schon abgebrochener
                if not j.stop.is_set():            # Auftrag meldet weiter `abgebrochen`
                    j.ersetzt = True
                j.stop.set()                       # vor dem Start des neuen Threads: der alte meldet keinen Fortschritt mehr
            self._ticket += 1
            job = _Job(self._ticket, art)
            # Thread und Eintrag unter der Sperre: schliessen() sieht nie einen Auftrag ohne (gestarteten) Thread
            job.thread = threading.Thread(target=self._lauf, args=(job, aktiv, arbeit, entprellen), daemon=True)
            self._jobs = [j for j in self._jobs if not j.ende.is_set()] + [job]
            job.thread.start()
        for j in aktiv:
            self._kill_auftrag(j)                  # alte Vorschau sofort beenden; der neue Job wartet auf sie
        return job.ticket

    def _lauf(self, job, vorher, arbeit, entprellen):
        ergebnis = fehler = None
        try:
            if entprellen and job.stop.wait(self.entprellung_s):
                pass                               # neuere Vorschau/Abbruch während der Entprellung
            else:
                self._beenden_und_warten(vorher)
                if not job.stop.is_set():
                    with self._ende_sperre:
                        job.vorbestand = frozenset(self._laufende())
                    try:
                        ergebnis = arbeit(job)
                    except Exception as e:
                        fehler = str(e) or e.__class__.__name__
        finally:
            with self._ende_sperre:
                job.ende.set()
        if job.stop.is_set():
            if not job.ersetzt:
                self._melden("abgebrochen", job.ticket)
        elif fehler is not None:
            self._melden("fehler", job.ticket, fehler)
        else:
            self._melden("fertig", job.ticket, ergebnis)

    def _einzeln(self, job, auftrag, ziel, i, n, spaeter_s):
        """Ein Render mit geschätztem Fortschritt (Auftrag i von n, `spaeter_s` = Schätzung der übrigen)."""
        key = _schluessel(auftrag.optionen)
        eta = dauer_schaetzen(self.eta, auftrag.optionen)
        t0, a0 = time.monotonic(), plattform.angehalten_s()
        fertig = threading.Event()
        samples = [None]                            # höchster gemeldeter Anteil (ein zweiter Durchlauf springt nicht zurück)

        def rechenzeit():
            """Vergangene Zeit ohne die Pausen des Lüfter-Reglers: Messung und Schätzung bleiben vergleichbar."""
            return max(0.0, time.monotonic() - t0 - (plattform.angehalten_s() - a0))

        def sample(text):
            f = sample_anteil(text)
            if f is not None:
                samples[0] = max(samples[0] or 0.0, f)

        def ticken():
            while not job.stop.is_set() and not fertig.is_set():
                anteil, rest = schaetzung(rechenzeit(), eta, samples[0])
                self._melden("fortschritt", job.ticket, (i + anteil) / n, rest + spaeter_s)
                if fertig.wait(self.tick_s):
                    return
        ticker = threading.Thread(target=ticken, daemon=True)
        ticker.start()
        try:
            if auftrag.anordnung is not None:
                self._anordnung(auftrag.anordnung, ziel, abbrechen=job.stop, on_progress=sample, **auftrag.optionen)
            else:
                self._render(auftrag.book, auftrag.idx, ziel, abbrechen=job.stop, on_progress=sample,
                             **auftrag.optionen)
        finally:
            fertig.set()
            ticker.join()
        if not job.stop.is_set():                  # ein abgebrochener Lauf sagt nichts über die Dauer eines ganzen
            self._messen(key, rechenzeit())
