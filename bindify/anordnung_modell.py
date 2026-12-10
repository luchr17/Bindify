"""Anordnung: Modell (reine Logik ohne Fenster, ohne GUI-Importe): Raster, freie Platzierung, Drehung, Prüfung,
Speichern/Laden. Die Ansicht „Anordnung“ der Qt-App (``bindify_qt.ansicht_anordnung``) baut darauf auf.
"""
import copy
import math

from bindify.buch import Book, quelle_name, quelle_vorhanden
from buchgeometrie import (anordnung_pruefen, aufloesung, buch_ursprung, oeffnungs_ursprung, platz_frei,
                           reservierter_fussabdruck, ueberstand_mm, zellgroesse, zellmitte)

MASSE_STANDARD = dict(seite_w_mm=148.0, seite_h_mm=210.0, dicke_mm=10.0, ueberstand_mm=2.0)   # A5, Platzhalter
MASS_KEYS = tuple(MASSE_STANDARD)
GLOBAL_STANDARD = {"look": "repro", "hintergrund": "white", "format": "4:5",
                   "seed": 7, "exposure": 0.0, "margin": None, "jpeg_quality": 95,
                   "kamera": {"neigung": 55.0, "drehung": 0.0, "blende": 8.0},
                   "licht": {"seite": "left", "hoehe": 30.0, "azimut": 15.0, "aufhellung": 0.25}}
AENDERBAR = ("spalten", "reihen", "abstand_mm", "mindestabstand_mm", "zentrieren")
SCHRITT_GRAD = 15.0
UEBERSICHT_HINWEIS_AB = 24      # ab so vielen Feldern rät die Übersicht zu höherer Auflösung


def masse_aus_pdf(pdf, einst):
    """Seitenmaße der Broschüre aus dem PDF (mm). Überstand wie im Render (``buchgeometrie.ueberstand_mm``)."""
    from buchgeometrie import GRAMMATUR_STANDARD, buchdicke_mm
    with Book(pdf) as b:                       # Datei gleich wieder freigeben (Windows)
        dicke = buchdicke_mm(len(b.pages), einst.get("grammatur", GRAMMATUR_STANDARD))
        return dict(seite_w_mm=round(b.page_w_mm, 2), seite_h_mm=round(b.page_h_mm, 2), dicke_mm=round(dicke, 2),
                    ueberstand_mm=ueberstand_mm(einst.get("overhang_mm"), einst.get("cover_material")))


def _mischen(basis, neu):
    """``neu`` über ``basis`` legen, verschachtelte dicts (kamera, licht) Schlüssel für Schlüssel."""
    aus = copy.deepcopy(basis)
    for k, v in neu.items():
        aus[k] = _mischen(aus[k], v) if isinstance(v, dict) and isinstance(aus.get(k), dict) else copy.deepcopy(v)
    return aus


def winkel_aus_zeiger(position, zeiger, shift=False):
    """Drehwinkel (Grad) aus der Zeigerlage relativ zum Rücken; Griff oben (+y) = 0°, gegen den Uhrzeigersinn positiv."""
    grad = math.degrees(math.atan2(-(zeiger[0] - position[0]), zeiger[1] - position[1]))
    return _norm(grad, shift)


def _norm(grad, shift=False):
    if shift:
        grad = round(grad / SCHRITT_GRAD) * SCHRITT_GRAD
    grad = (grad + 180.0) % 360.0 - 180.0
    return float(grad)


def _drehe(p, grad, um):
    c, s = math.cos(math.radians(grad)), math.sin(math.radians(grad))
    x, y = p[0] - um[0], p[1] - um[1]
    return um[0] + c * x - s * y, um[1] + s * x + c * y


def _im_polygon(p, poly):
    """Punkt in konvexem Polygon (beliebiger Umlaufsinn)."""
    zeichen = [(b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])
               for a, b in zip(poly, poly[1:] + poly[:1])]
    return all(z >= 0 for z in zeichen) or all(z <= 0 for z in zeichen)


def sichtbares_polygon(b):
    """Polygon der Broschüre selbst: offen und umgedreht ganze Fläche, zu nur die rechte Hälfte ab dem Rücken, hinten
    (Rückseite oben) die linke."""
    if b["zustand"] in ("offen", "umgedreht"):
        return reservierter_fussabdruck(b["position_mm"], b["drehung_grad"], b["seite_w_mm"], b["seite_h_mm"],
                                        b["dicke_mm"], b["ueberstand_mm"])
    px, py = b["position_mm"]
    u, d = b["ueberstand_mm"], b["dicke_mm"] / 2
    h = b["seite_h_mm"] / 2 + u
    s = -1.0 if b["zustand"] == "hinten" else 1.0
    pts = [(px - s * d, py + h), (px + s * (b["seite_w_mm"] + u + d), py + h),
           (px + s * (b["seite_w_mm"] + u + d), py - h), (px - s * d, py - h)]
    return [_drehe(p, b["drehung_grad"], (px, py)) for p in pts]


def uebersicht_felder(buch):
    """Felder der Übersicht „Alle Seiten“ als ``[(zustand, bogen)]`` in Lesereihenfolge: zuerst das Cover (zugeklappt),
    dann jede Doppelseite aufgeschlagen (``bogen`` = Index in ``buch.spreads`` + 1), zuletzt die Rückseite. Bögen, die
    nur Cover und/oder Rückseite zeigen, entfallen (die stehen schon als eigene Felder da)."""
    seiten = list(buch.pages)
    umschlag = {seiten[0], seiten[-1]}
    felder = [("zu", 1)]
    for idx, bogen in enumerate(buch.spreads):
        if any(e is not None and e not in umschlag for e in bogen):
            felder.append(("offen", idx + 1))
    if len(seiten) > 1:
        felder.append(("hinten", 1))
    return felder


def raster_fuer(anzahl, zelle_wh, bildformat="4:5", neigung_grad=90.0):
    """(spalten, reihen) für ``anzahl`` Felder: das Raster soll im Bild (``bildformat``, z. B. „4:5“; „auto“ = 3:2)
    möglichst formatfüllend liegen. Die Kamera-Neigung staucht die Tiefe (Reihen) im Bild um sin(Neigung).
    Bei gleichem Seitenverhältnis gewinnt das Raster mit weniger leeren Zellen."""
    anzahl = max(1, int(anzahl))
    try:
        bx, by = aufloesung(bildformat, 1000)
    except ValueError:                                  # freies Format ungültig: wie „auto“ ohne Buchmaße (3:2)
        bx, by = 3, 2
    ziel = math.log(bx / by)
    zw, zh = zelle_wh
    stauchung = max(0.2, math.sin(math.radians(neigung_grad)))
    beste = None
    for spalten in range(1, anzahl + 1):
        reihen = math.ceil(anzahl / spalten)
        if spalten > 1 and (spalten - 1) * reihen >= anzahl:      # eine ganze Spalte bliebe leer
            continue
        abweichung = abs(math.log(spalten * zw / (reihen * zh * stauchung)) - ziel)
        wert = (round(abweichung, 6), spalten * reihen - anzahl)
        if beste is None or wert < beste[0]:
            beste = (wert, spalten, reihen)
    return beste[1], beste[2]


class Modell:
    """Anordnung: Raster, Bücher (dicts wie in buchgeometrie.anordnung_pruefen), globale Szene. Alle Änderungen
    sind Transaktionen: führen sie zu einer Überlappung, bleibt der alte Stand und die Methode meldet Misserfolg."""

    def __init__(self, spalten=2, reihen=3, abstand_mm=40.0, mindestabstand_mm=15.0, zentrieren=False):
        self.spalten, self.reihen = spalten, reihen
        self.abstand_mm, self.mindestabstand_mm, self.zentrieren = abstand_mm, mindestabstand_mm, zentrieren
        self.buecher = []
        self.global_ = copy.deepcopy(GLOBAL_STANDARD)

    # --- Raster
    def zelle(self):
        return zellgroesse([{k: b[k] for k in MASS_KEYS} for b in self.buecher] or [MASSE_STANDARD], self.abstand_mm)

    def mitte_der_zelle(self, s, r):
        return zellmitte(s, r, self.spalten, self.reihen, *self.zelle())

    def zelle_bei(self, x, y):
        zw, zh = self.zelle()
        for s in range(self.spalten):
            for r in range(self.reihen):
                cx, cy = self.mitte_der_zelle(s, r)
                if abs(x - cx) <= zw / 2 and abs(y - cy) <= zh / 2:
                    return (s, r)
        return None

    def neu_berechnen(self):
        """Position und Öffnungsposition der Rasterbücher aus ihrer Zelle; freie: Öffnung = Position."""
        for b in self.buecher:
            if b["platzierung"] == "raster":
                zm = self.mitte_der_zelle(*b["zelle"]) if self._in_raster(b["zelle"]) else (0.0, 0.0)
                b["position_mm"] = tuple(buch_ursprung(zm, b["seite_w_mm"], b["zustand"], self.zentrieren,
                                                        b["ueberstand_mm"]))
                b["oeffnung_mm"] = tuple(oeffnungs_ursprung(zm))
                b["drehung_grad"] = 0.0
            else:
                b["oeffnung_mm"] = tuple(b["position_mm"])

    def _in_raster(self, zelle):
        return 0 <= zelle[0] < self.spalten and 0 <= zelle[1] < self.reihen

    def belegt(self):
        return {tuple(b["zelle"]): i for i, b in enumerate(self.buecher) if b["platzierung"] == "raster"}

    def pruefen(self):
        return anordnung_pruefen(self.buecher, self.spalten, self.reihen, self.mindestabstand_mm)

    def _versuch(self, aenderung):
        """Änderung anwenden und prüfen; bei Konflikten alles zurücksetzen. Liefert Fehlerliste."""
        alt = copy.deepcopy((self.buecher, self.spalten, self.reihen, self.abstand_mm, self.mindestabstand_mm,
                             self.zentrieren))
        aenderung()
        self.neu_berechnen()
        fehler = self.pruefen()
        if fehler:
            (self.buecher, self.spalten, self.reihen, self.abstand_mm, self.mindestabstand_mm,
             self.zentrieren) = alt
        return fehler

    # --- Bücher
    def hinzufuegen(self, pdf, masse, einstellungen, bogen=1, fehlt=False):
        """Neues Buch (zu) in der ersten freien Zelle (zeilenweise). None, wenn kein Platz."""
        belegt = self.belegt()
        for r in range(self.reihen):
            for s in range(self.spalten):
                if (s, r) in belegt:
                    continue
                buch = dict(pdf=pdf, platzierung="raster", zelle=(s, r), position_mm=(0.0, 0.0), drehung_grad=0.0,
                            zustand="zu", bogen=bogen, einstellungen=dict(einstellungen), fehlt=fehlt,
                            **{k: float(masse[k]) for k in MASS_KEYS})
                if not self._versuch(lambda: self.buecher.append(buch)):
                    return len(self.buecher) - 1
        return None

    def kopie_frei_gueltig(self, i, position):
        """Passt eine Kopie von Buch ``i`` frei an ``position``? (das Original bleibt als Hindernis stehen)"""
        b = dict(self.buecher[i], position_mm=tuple(position), oeffnung_mm=tuple(position))
        return platz_frei(self.buecher + [b], len(self.buecher), tuple(position), b["drehung_grad"],
                          self.mindestabstand_mm)

    def uebersicht(self, pdf, masse, einstellungen, felder, spalten, reihen):
        """Anordnung ersetzen durch die Übersicht eines PDFs: je Feld (``uebersicht_felder``) eine Broschüre, zeilenweise
        im Raster ``spalten`` × ``reihen``. Szene (``global_``), Abstände und Zentrieren bleiben. False (und nichts
        geändert), wenn das Raster zu klein ist oder sich etwas überschneidet."""
        if not felder or spalten * reihen < len(felder):
            return False

        def tun():
            self.spalten, self.reihen = spalten, reihen
            self.buecher = [dict(pdf=pdf, platzierung="raster", zelle=(n % spalten, n // spalten), position_mm=(0.0, 0.0),
                                 drehung_grad=0.0, zustand=zustand, bogen=bogen, einstellungen=dict(einstellungen),
                                 fehlt=False, **{k: float(masse[k]) for k in MASS_KEYS})
                            for n, (zustand, bogen) in enumerate(felder)]
        return not self._versuch(tun)

    def kopieren(self, i, zelle=None, position=None):
        """Kopie von Buch ``i`` ans Ende der Liste: auf freie ``zelle`` (Raster) oder frei an ``position``; das Original
        bleibt. False (und nichts geändert) bei belegter Zelle oder Überlappung. ValueError ohne Zelle und Position."""
        if zelle is None and position is None:
            raise ValueError("kopieren braucht eine Zelle oder eine Position.")
        neu = copy.deepcopy(self.buecher[i])
        if zelle is not None:
            zelle = tuple(zelle)
            if not self._in_raster(zelle) or zelle in self.belegt():
                return False
            neu.update(platzierung="raster", zelle=zelle)
        else:
            position = (float(position[0]), float(position[1]))
            neu.update(platzierung="frei", position_mm=position, oeffnung_mm=position)
        return not self._versuch(lambda: self.buecher.append(neu))

    def blaettern(self, i, schritt, anzahl):
        """Bogen (1-basiert) von Buch ``i`` um ``schritt`` weiter, begrenzt auf 1..``anzahl``. False am Rand."""
        b = self.buecher[i]
        n = b["bogen"] + schritt
        if not 1 <= n <= anzahl:
            return False
        b["bogen"] = n
        return True

    def entfernen(self, i):
        del self.buecher[i]
        self.neu_berechnen()

    def ablegen_raster(self, i, zelle):
        """Auf Zelle ablegen: belegt -> Plätze tauschen (nur Rasterbuch); sonst belegen. False bei Misserfolg."""
        zelle = tuple(zelle)
        if not self._in_raster(zelle):
            return False
        b = self.buecher[i]
        j = self.belegt().get(zelle)
        if j == i:
            return True
        if j is not None and b["platzierung"] != "raster":
            return False

        def tun():
            if j is not None:
                self.buecher[j]["zelle"] = tuple(b["zelle"])
            b.update(platzierung="raster", zelle=zelle)
        return not self._versuch(tun)

    def frei_gueltig(self, i, position, drehung):
        return platz_frei(self.buecher, i, tuple(position), drehung, self.mindestabstand_mm)

    def verschieben_frei(self, i, position):
        position = (float(position[0]), float(position[1]))
        b = self.buecher[i]
        if not self.frei_gueltig(i, position, b["drehung_grad"]):
            return False
        b.update(platzierung="frei", position_mm=position, oeffnung_mm=position)
        return True

    def drehen(self, i, grad, shift=False):
        grad = _norm(grad, shift)
        b = self.buecher[i]
        if not self.frei_gueltig(i, b["position_mm"], grad):
            return False
        b.update(platzierung="frei", drehung_grad=grad, oeffnung_mm=tuple(b["position_mm"]))
        return True

    def ausrichten(self, i):
        """Frei platziertes Buch in die nächste freie, passende Zelle setzen (Drehung 0)."""
        b = self.buecher[i]
        belegt = self.belegt()
        px, py = b["position_mm"]
        zellen = sorted(((s, r) for s in range(self.spalten) for r in range(self.reihen)
                         if belegt.get((s, r), i) == i),
                        key=lambda z: math.hypot(self.mitte_der_zelle(*z)[0] - px, self.mitte_der_zelle(*z)[1] - py))
        return any(self.ablegen_raster(i, z) for z in zellen)

    def zustand_setzen(self, i, zustand):
        return not self._versuch(lambda: self.buecher[i].__setitem__("zustand", zustand))

    def aendern(self, **werte):
        """spalten, reihen, abstand_mm, mindestabstand_mm, zentrieren. Meldung bei Misserfolg, sonst None."""
        for k, v in werte.items():
            if k not in AENDERBAR:
                return f"„{k}“ lässt sich an der Anordnung nicht ändern."
            if k in ("spalten", "reihen") and (type(v) is not int or v < 1):
                return f"{k.capitalize()}: {v!r} ungültig (ganze Zahl ab 1)."
            if k in ("abstand_mm", "mindestabstand_mm") and (isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0):
                return f"{k}: {v!r} ungültig (Zahl ab 0)."
        s, r = werte.get("spalten", self.spalten), werte.get("reihen", self.reihen)
        ausserhalb = sorted((z for z in self.belegt() if not (0 <= z[0] < s and 0 <= z[1] < r)),
                            key=lambda z: (z[1], z[0]))
        if ausserhalb:
            return ("Raster lässt sich nicht verkleinern, belegte Zellen würden wegfallen: "
                    + ", ".join(f"({a}, {b})" for a, b in ausserhalb) + ".")

        def tun():
            for k, v in werte.items():
                setattr(self, k, v)
        fehler = self._versuch(tun)
        return fehler[0] if fehler else None

    # --- Treffer
    def sichtbar(self, i):
        return sichtbares_polygon(self.buecher[i])

    def buch_bei(self, x, y):
        for i in reversed(range(len(self.buecher))):
            if _im_polygon((x, y), self.sichtbar(i)):
                return i
        return None

    def fehlende(self):
        return [f"Buch {i + 1}: PDF fehlt ({quelle_name(b['pdf'])})"
                for i, b in enumerate(self.buecher) if b.get("fehlt")]

    # --- Speichern / Laden (Format: siehe Plan Task 3)
    def exportieren(self):
        buecher = []
        for b in self.buecher:
            e = {k: b[k] for k in ("pdf", "platzierung", "zustand", "bogen")}
            e.update(zelle=list(b["zelle"]), position_mm=list(b["position_mm"]), oeffnung_mm=list(b["oeffnung_mm"]),
                     drehung_grad=b["drehung_grad"], einstellungen=copy.deepcopy(b["einstellungen"]),
                     **{k: b[k] for k in MASS_KEYS})
            buecher.append(e)
        return {"version": 1, "spalten": self.spalten, "reihen": self.reihen, "abstand_mm": self.abstand_mm,
                "zugeklappte_zentrieren": self.zentrieren, "mindestabstand_mm": self.mindestabstand_mm,
                "global": copy.deepcopy(self.global_), "buecher": buecher}

    @classmethod
    def importieren(cls, d, masse_fn=masse_aus_pdf):
        m = cls(d["spalten"], d["reihen"], d.get("abstand_mm", 40.0), d.get("mindestabstand_mm", 15.0),
                d.get("zugeklappte_zentrieren", False))
        m.global_ = _mischen(GLOBAL_STANDARD, d.get("global") or {})
        for e in d["buecher"]:
            fehlt = not quelle_vorhanden(e["pdf"])            # PDF oder Bildfolge
            masse = {k: e[k] for k in MASS_KEYS} if all(k in e for k in MASS_KEYS) else None
            if masse is None:
                try:
                    masse = masse_fn(e["pdf"], e.get("einstellungen", {})) if not fehlt else dict(MASSE_STANDARD)
                except Exception:
                    masse, fehlt = dict(MASSE_STANDARD), True
            pos = tuple(e.get("position_mm", (0.0, 0.0)))
            m.buecher.append(dict(
                pdf=e["pdf"], platzierung=e.get("platzierung", "raster"), zelle=tuple(e.get("zelle", (0, 0))),
                position_mm=pos, drehung_grad=float(e.get("drehung_grad", 0.0)), zustand=e.get("zustand", "zu"),
                bogen=e.get("bogen", 1), einstellungen=dict(e.get("einstellungen", {})), fehlt=fehlt,
                **{k: float(v) for k, v in masse.items()}))
        m.neu_berechnen()
        return m
