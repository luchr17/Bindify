"""Rezepte: Voreinstellungen, die der Nutzer als Kacheln anklickt. Ohne GUI-Import.

Eingebaute Rezepte liegen als JSON in ``bindify/rezepte_daten/`` (Dateinamen nummeriert, damit die Reihenfolge stimmt).
Eigene Rezepte stehen in einer einzigen Datei im Benutzer-Konfigordner. Ein Rezept setzt nur seine ``werte``
(Feldpfade aus FELDPFADE) und liefert optional ein Raster für die Anordnung; ``anwenden`` setzt es als einen
Rückgängig-Schritt.
"""
import copy
import functools
import json
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path

from bindify.einstellungen import FELDER, Einstellungen, _pruefen

ORDNER = Path(__file__).resolve().parent / "rezepte_daten"
ANSICHTEN = ("bögen", "stehend", "anordnung")
_ANSICHT_ALIAS = {"boegen": "bögen"}     # ASCII-Schreibweise des internen Ansicht-Schlüssels (Qt: ``name == "boegen"``)
EIGENE_DATEI_NAME = "rezepte_eigene.json"
# Ein eigenes Preset speichert nur Felder seiner Ansicht: die Feldgruppen, die der Inspektor dort zeigt, ohne die dort
# versteckten Felder. Render-Tempo und Lüftergrenze sind Geräteeinstellungen und gehören in kein Preset.
ANSICHT_GRUPPEN = {"bögen": ("papier", "cover", "bindung", "kamera", "licht", "seiten", "bild", "export"),
                   "stehend": ("papier", "cover", "stehend", "bild", "export"),
                   "anordnung": ("papier", "cover", "bindung", "kamera", "licht", "bild", "export")}
ANSICHT_VERSTECKT = {"bögen": (),
                     "stehend": ("cover.ansicht", "bild.look", "bild.hintergrund", "bild.buchgroesse_pct"),
                     "anordnung": ("cover.ansicht", "cover.klappen_seite")}
# Immer gespeichert, auch mit Standardwert: sonst setzt ein eigenes Repro-Preset nach „Haptisch“ den Look nicht zurück
ANSICHT_PFLICHT = {"bögen": ("bild.look", "bild.hintergrund", "bild.format", "cover.ansicht"),
                   "stehend": ("stehend.hintergrund", "bild.format"),
                   "anordnung": ("bild.look", "bild.hintergrund", "bild.format")}
NIE_IM_PRESET = frozenset({"export.tempo", "export.luefter_grenze"})


@dataclass(frozen=True)
class Rezept:
    name: str
    beschreibung: str
    ansicht: str
    werte: dict
    anordnung: dict = None        # nur Anordnung: {"spalten": n, "reihen": n}; wendet anwenden() nicht an
    eingebaut: bool = False
    bild: str = None              # Dateiname (ohne .png) des Beispielbilds in bindify_qt/ressourcen/presets; None: keins

    def __post_init__(self):          # frozen schützt nur die Felder: die Dicts gehören dem Rezept, nicht dem Aufrufer
        object.__setattr__(self, "werte", copy.deepcopy(self.werte))
        object.__setattr__(self, "anordnung", copy.deepcopy(self.anordnung))


def _ansicht(wert):
    wert = _ANSICHT_ALIAS.get(wert, wert)
    return wert if wert in ANSICHTEN else None


def _eigene_datei():
    import plattform
    return Path(plattform.config_datei(EIGENE_DATEI_NAME))


@functools.lru_cache(maxsize=1)
def _eingebaute_laden():
    out = []
    for pfad in sorted(ORDNER.glob("*.json")):
        d = json.loads(pfad.read_text(encoding="utf-8"))
        out.append(Rezept(name=d["name"], beschreibung=d["beschreibung"], ansicht=d["ansicht"],
                          werte=dict(d["werte"]), anordnung=d.get("anordnung"), eingebaut=True, bild=pfad.stem))
    return tuple(out)


def eingebaute():
    """Die eingebauten Rezepte (einmal gelesen, je Aufruf eine neue Liste)."""
    return copy.deepcopy(list(_eingebaute_laden()))     # Kopie: Aufrufer dürfen die Werte nicht im Cache verändern


def _raster(anordnung):
    """Raster der Anordnung ``{"spalten": n, "reihen": n}`` (ganze Zahlen ab 1, keine Wahrheitswerte) oder None."""
    if isinstance(anordnung, dict) and all(type(anordnung.get(k)) is int and anordnung[k] >= 1
                                           for k in ("spalten", "reihen")):
        return {"spalten": anordnung["spalten"], "reihen": anordnung["reihen"]}
    return None


def _rezept_aus_dict(d):
    """Eigenes Rezept aus einem JSON-Eintrag oder None, wenn er unbrauchbar ist. Unbekannte Feldpfade und Werte, die
    ``Einstellungen`` ablehnen würde, werden weggelassen (die Anwendung des Rezepts würde sonst später scheitern)."""
    if not isinstance(d, dict):
        return None
    name, ansicht = d.get("name"), _ansicht(d.get("ansicht", "bögen"))
    if not isinstance(name, str) or not name.strip() or ansicht is None:
        return None
    roh = d.get("werte") if isinstance(d.get("werte"), dict) else {}
    werte = {}
    for pfad, wert in roh.items():
        if pfad in FELDER and pfad not in NIE_IM_PRESET:         # v1.1.0 hat das Tempo noch mitgespeichert
            try:
                werte[pfad] = _pruefen(FELDER[pfad], wert)
            except (ValueError, TypeError):
                continue
    beschreibung = d.get("beschreibung")
    return Rezept(name=name, beschreibung=beschreibung if isinstance(beschreibung, str) and beschreibung else "Eigenes Preset.",
                  ansicht=ansicht, werte=werte, anordnung=_raster(d.get("anordnung")))


def eigene():
    """Eigene Rezepte. Eine defekte Datei ergibt keine eigenen Rezepte, statt die App zu stoppen; einzelne
    unbrauchbare Einträge und Werte werden weggelassen."""
    try:
        roh = json.loads(_eigene_datei().read_text(encoding="utf-8"))
        eintraege = roh.get("rezepte", [])
        if not isinstance(eintraege, list):
            return []
    except (OSError, ValueError, AttributeError):
        return []
    return [r for r in map(_rezept_aus_dict, eintraege) if r is not None]


def alle():
    """Eingebaute, dann eigene Rezepte: so viele Kacheln, wie der Nutzer anklicken kann."""
    return eingebaute() + eigene()


def anwenden(einst, rezept, verlauf):
    """Die Werte des Rezepts setzen und Bogen-Abweichungen dieser Felder entfernen; ein Rückgängig-Schritt. Ungültige Werte werfen, bevor etwas geändert ist.
    ``einst`` muss das Objekt sein, das ``verlauf`` verwaltet."""
    neu = einst.kopie()
    for pfad, wert in rezept.werte.items():
        neu.setzen(pfad, wert)
        for i in list(neu.abweichungen):                      # sonst bliebe ein Bogen mit eigenem Wert unberührt
            neu.abweichung_entfernen(i, pfad)
    verlauf.ersetzen(neu)


def eigenes_speichern(einst, name, felder=None, ansicht="bögen", beschreibung="", anordnung=None):
    """Eigenes Rezept speichern. felder=None: die Felder der Ansicht (``ANSICHT_GRUPPEN`` ohne ``ANSICHT_VERSTECKT``),
    die vom Standard abweichen, dazu immer ``ANSICHT_PFLICHT`` (Dateien und Tempo ausgenommen); sonst nur die
    genannten Pfade. Gleicher Name wie ein eigenes: ersetzt es. Eingebaute Namen sind gesperrt.
    anordnung: optional das Raster ``{"spalten": n, "reihen": n}`` (nur Ansicht „anordnung“)."""
    name = (name or "").strip()
    if not name:
        raise ValueError("Ein Preset braucht einen Namen.")
    if name in {r.name for r in eingebaute()}:
        raise ValueError(f"„{name}“ ist ein eingebautes Preset.")
    kanonisch = _ansicht(ansicht)
    if kanonisch is None:
        raise ValueError(f"Ansicht „{ansicht}“ gibt es nicht (erlaubt: {', '.join(ANSICHTEN)}).")
    ansicht = kanonisch
    if anordnung is not None:
        anordnung = _raster(anordnung)
        if anordnung is None:
            raise ValueError("Raster der Anordnung: Spalten und Reihen als ganze Zahlen ab 1 angeben.")
    if felder is None:
        gruppen, versteckt, pflicht = ANSICHT_GRUPPEN[ansicht], ANSICHT_VERSTECKT[ansicht], ANSICHT_PFLICHT[ansicht]
        felder = [p for p in FELDER
                  if FELDER[p].art != "datei" and p.split(".")[0] in gruppen and p not in versteckt
                  and (p in pflicht or einst.get(p) != FELDER[p].standard)]
    werte = {}
    for pfad in felder:
        if pfad not in FELDER:
            raise KeyError(f"Unbekanntes Feld „{pfad}“")
        if pfad not in NIE_IM_PRESET:
            werte[pfad] = einst.get(pfad)
    neu = Rezept(name=name, beschreibung=beschreibung or "Eigenes Preset.", ansicht=ansicht, werte=werte,
                 anordnung=anordnung)
    liste = eigene()
    stelle = next((i for i, r in enumerate(liste) if r.name == name), None)
    if stelle is None:
        liste.append(neu)
    else:
        liste[stelle] = neu                               # Überschreiben: die Kachel bleibt an ihrem Platz
    _schreiben(liste)
    return neu


def umbenennen(alt, neu, beschreibung=None):
    """Eigenes Rezept umbenennen (Platz und Werte bleiben); ``beschreibung``: None lässt sie unverändert."""
    neu = (neu or "").strip()
    if not neu:
        raise ValueError("Ein Preset braucht einen Namen.")
    if alt in {r.name for r in eingebaute()}:
        raise ValueError(f"„{alt}“ ist ein eingebautes Preset und bleibt.")
    if neu in {r.name for r in eingebaute()}:
        raise ValueError(f"„{neu}“ ist ein eingebautes Preset.")
    liste = eigene()
    if neu != alt and neu in {r.name for r in liste}:
        raise ValueError(f"Ein eigenes Preset „{neu}“ gibt es schon.")
    stelle = next((i for i, r in enumerate(liste) if r.name == alt), None)
    if stelle is None:
        raise KeyError(f"Kein eigenes Preset „{alt}“")
    r = liste[stelle]
    liste[stelle] = Rezept(name=neu, beschreibung=r.beschreibung if beschreibung is None else
                           (beschreibung.strip() or "Eigenes Preset."), ansicht=r.ansicht, werte=r.werte,
                           anordnung=r.anordnung)
    _schreiben(liste)
    return liste[stelle]


def loeschen(name):
    """Eigenes Rezept entfernen. Eingebaute bleiben immer."""
    if name in {r.name for r in eingebaute()}:
        raise ValueError(f"„{name}“ ist ein eingebautes Preset und bleibt.")
    liste = eigene()
    rest = [r for r in liste if r.name != name]
    if len(rest) == len(liste):
        raise KeyError(f"Kein eigenes Preset „{name}“")
    _schreiben(rest)


def _schreiben(liste):
    """Atomar: erst in eine Hilfsdatei (eindeutiger Name, bei Fehlern entfernt), dann ersetzen, damit ein Absturz
    keine halbe Datei hinterlässt."""
    pfad = _eigene_datei()
    pfad.parent.mkdir(parents=True, exist_ok=True)
    eintraege = []
    for r in liste:
        d = {"name": r.name, "beschreibung": r.beschreibung, "ansicht": r.ansicht, "werte": r.werte}
        if r.anordnung:
            d["anordnung"] = r.anordnung
        eintraege.append(d)
    text = json.dumps({"version": 1, "rezepte": eintraege}, ensure_ascii=False, indent=2)
    fd, tmp = tempfile.mkstemp(prefix=pfad.name + ".", suffix=".tmp", dir=str(pfad.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, pfad)
    except BaseException:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise
