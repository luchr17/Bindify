"""Projektdatei ``*.bindify`` (JSON, Version 1): PDF, Einstellungen mit Abweichungen, Markierungen ★, Anordnung.

PDF-Pfade stehen in der Datei relativ zur Projektdatei (wenn möglich), im Speicher sind sie absolut.
Alte ``*.bindify.json``-Anordnungen (Format von ``anordnung.speichern``) lädt ``laden`` als Projekt mit Anordnung.
"""
import json
import os
import re
import uuid
from dataclasses import dataclass, field
from typing import Optional

from bindify.buch import TRENNER
from bindify.einstellungen import Einstellungen

VERSION = 1
BOGENZAEHLUNG = "umschlag"      # Bogenindizes zählen Vorderseite, Innenbögen, Rückseite (ohne den Eintrag: Index in book.spreads)
_DATEIFELDER = ("seiten.einleger_bild",)                    # Einstellungsfelder mit Dateipfad (neben dem PDF)
_FREMDER_PFAD = re.compile(r"^(?:[A-Za-z]:[/\\]|\\\\)")             # Windows-Pfad (C:\ oder \\Server) auf jedem System absolut


@dataclass
class Projekt:
    pdf: Optional[str] = None
    einstellungen: Einstellungen = field(default_factory=Einstellungen)
    markierungen: list = field(default_factory=list)       # Bogenindizes mit ★
    anordnung: Optional[dict] = None                         # Format von anordnung.speichern, PDF-Pfade absolut
    nur_anordnung: bool = False                              # aus einer alten *.bindify.json: Einstellungen sind Standard
    boegen_alt: bool = False                                 # Bogenindizes noch in alter Zählung (``boegen_umstellen``)

    def boegen_umstellen(self, buch):
        """Abweichungen und Markierungen einer alten Datei (Index in ``book.spreads``) auf die Bogenliste umrechnen
        (``bindify.boegen.neuer_index``); Einträge ohne Bogen entfallen. Ohne Buch oder bei neuer Zählung: nichts."""
        if not self.boegen_alt or buch is None:
            return
        from bindify import boegen
        neu = lambda i: boegen.neuer_index(buch, i)
        e = self.einstellungen
        e.abweichungen = {neu(i): a for i, a in sorted(e.abweichungen.items(), reverse=True) if neu(i) is not None}
        self.markierungen = sorted({neu(i) for i in self.markierungen if neu(i) is not None})
        self.boegen_alt = False


def _je_datei(umrechnen):
    """Umrechnung auf jede Datei einer Quelle anwenden (ein PDF oder die Bilder einer Bildfolge)."""
    return lambda quelle: TRENNER.join(umrechnen(p) for p in quelle.split(TRENNER))


def _relativ(pfad, basis):
    if _FREMDER_PFAD.match(pfad) and os.sep == "/":           # Windows-Pfad auf POSIX: unverändert lassen
        return pfad
    try:
        return os.path.relpath(pfad, basis).replace(os.sep, "/")
    except ValueError:                                       # Windows: anderes Laufwerk
        return pfad


def _absolut(pfad, basis):
    return pfad if os.path.isabs(pfad) or _FREMDER_PFAD.match(pfad) else os.path.normpath(os.path.join(basis, pfad))


def _anordnung_pfade(a, umrechnen):
    kopie = json.loads(json.dumps(a))                         # unabhängige Kopie; wirft TypeError bei Unspeicherbarem
    buecher = kopie.get("buecher", [])
    if not isinstance(buecher, list) or not all(isinstance(b, dict) for b in buecher):
        raise ValueError("Die Anordnung ist ungültig (Bücher müssen eine Liste von Einträgen sein).")
    for b in buecher:
        if b.get("pdf"):
            if not isinstance(b["pdf"], str):
                raise ValueError("Die Anordnung ist ungültig (PDF-Pfad ist kein Text).")
            b["pdf"] = _je_datei(umrechnen)(b["pdf"])
    return kopie


def _einstellungen_pfade(d, umrechnen):
    """Kopie von ``Einstellungen.als_dict()`` mit umgerechneten Dateipfaden (global und je Bogen)."""
    d = json.loads(json.dumps(d))
    werte = d.get("werte") if isinstance(d.get("werte"), dict) else {}
    ziele = [werte]
    abw = d.get("abweichungen") if isinstance(d.get("abweichungen"), dict) else {}
    ziele += [a for a in abw.values() if isinstance(a, dict)]
    for z in ziele:
        for feld in _DATEIFELDER:
            if isinstance(z.get(feld), str) and z[feld]:
                z[feld] = umrechnen(z[feld])
    return d


def _typ(wert, typen, name, datei):
    if wert is not None and not isinstance(wert, typen):
        raise ValueError(f"„{datei}“ ist keine gültige Projektdatei (Feld „{name}“ hat den falschen Typ).")
    return wert


def laden(pfad):
    """Projekt lesen. ValueError bei kaputter Datei oder unbekannter Version, FileNotFoundError ohne Datei.
    Fehlende PDFs sind kein Fehler (der Pfad bleibt, die Oberfläche meldet es)."""
    name = os.path.basename(pfad)
    basis = os.path.dirname(os.path.abspath(pfad))
    with open(pfad, encoding="utf-8") as f:
        try:
            roh = json.load(f)
        except ValueError:
            raise ValueError(f"„{name}“ ist keine gültige Projektdatei (kein lesbares JSON).") from None
    if not isinstance(roh, dict):
        raise ValueError(f"„{name}“ ist keine gültige Projektdatei.")
    version = roh.get("version")
    if type(version) is not int or version != VERSION:        # True == 1: Wahrheitswerte sind keine Version
        raise ValueError(f"„{name}“: Version {version} wird nicht unterstützt (erwartet {VERSION}).")
    if "buecher" in roh and "anordnung" not in roh:           # alte *.bindify.json-Anordnung
        try:
            return Projekt(anordnung=_anordnung_pfade(roh, lambda p: _absolut(p, basis)), nur_anordnung=True)
        except ValueError as e:
            raise ValueError(f"„{name}“: {e}") from None
    p = Projekt(boegen_alt=roh.get("bogenzaehlung") != BOGENZAEHLUNG)
    pdf = _typ(roh.get("pdf"), str, "pdf", name)
    einst = _typ(roh.get("einstellungen"), dict, "einstellungen", name)
    marken = _typ(roh.get("markierungen"), list, "markierungen", name)
    anordnung = _typ(roh.get("anordnung"), dict, "anordnung", name)
    if pdf:
        p.pdf = _je_datei(lambda q: _absolut(q, basis))(pdf)
    p.einstellungen.aus_dict(_einstellungen_pfade(einst or {}, lambda q: _absolut(q, basis)))
    p.markierungen = sorted({i for i in marken or [] if type(i) is int and i >= 0})
    if anordnung:
        try:
            p.anordnung = _anordnung_pfade(anordnung, lambda q: _absolut(q, basis))
        except ValueError as e:
            raise ValueError(f"„{name}“: {e}") from None
    return p


def speichern(projekt, pfad):
    """Projekt schreiben (UTF-8). Erst in eine Nachbardatei, dann ersetzen: ein Fehler lässt die alte Datei
    unversehrt und keinen Rest zurück. Neue Dateien bekommen die Rechte nach der umask des Benutzers, eine
    ersetzte Datei behält die ihren."""
    basis = os.path.dirname(os.path.abspath(pfad))
    roh = {"version": VERSION, "bogenzaehlung": BOGENZAEHLUNG,
           "pdf": _je_datei(lambda q: _relativ(q, basis))(projekt.pdf) if projekt.pdf else None,
           "einstellungen": _einstellungen_pfade(projekt.einstellungen.als_dict(), lambda p: _relativ(p, basis)),
           "markierungen": sorted({int(i) for i in projekt.markierungen}),
           "anordnung": (_anordnung_pfade(projekt.anordnung, lambda p: _relativ(p, basis))
                         if projekt.anordnung else None)}
    text = json.dumps(roh, ensure_ascii=False, indent=2)       # vor dem Schreiben: Fehler hier berühren keine Datei
    tmp = os.path.join(basis, f".bindify_{uuid.uuid4().hex}.tmp")
    try:
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o666)     # Rechte = 0o666 & ~umask, ohne umask zu lesen
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())                                # erst auf der Platte, dann ersetzen
        try:
            os.chmod(tmp, os.stat(pfad).st_mode & 0o777)        # vorhandene Datei: ihre Rechte behalten
        except OSError:
            pass
        os.replace(tmp, pfad)
    except BaseException:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise
