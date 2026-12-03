"""Bögen der Qt-Oberfläche: Vorderseite, Innenbögen, Rückseite – dieselbe Folge wie ``renderer.buch_frames`` („Ganzes Buch“).

Bogen 1 zeigt nur das Cover (geschlossen, rechte Hälfte eines Aufschlags, Rücken in der Bildmitte), der letzte Bogen nur die
Rückseite (linke Hälfte). Innenbögen bleiben ``render(book, orig)`` ohne festen Bildausschnitt, aber wie im „Ganzen Buch“
ohne Umschlagseiten (``umschlag_leer``): bei ungerader Seitenzahl oder Druckbogen vorn landet das Cover nicht im Innenbogen.
Ersatz-Bücher ohne ``Book`` (Tests) behalten die alte Zählung: ein Bogen je ``spreads``-Eintrag.
"""
from bindify.buch import Book
from bindify.renderer import _innenbuch, buch_frames


def liste(buch):
    """Frames ``{"art": "vorn"|"innen"|"hinten", "idx", "orig", "spread"}`` in Anzeigereihenfolge."""
    if isinstance(buch, Book):
        return buch_frames(buch, True)
    return [{"art": "innen", "idx": i, "orig": i, "spread": s} for i, s in enumerate(buch.spreads)]


def anzahl(buch):
    return len(liste(buch))


def _frame(buch, i):
    frames = liste(buch)
    return frames[i] if 0 <= i < len(frames) else None


def innen_ursprung(buch, i):
    """Index in ``book.spreads`` des Innenbogens ``i`` (so rendert ihn ``render``), None bei Vorder- und Rückseite."""
    fr = _frame(buch, i)
    return fr["orig"] if fr is not None and fr["art"] == "innen" else None


def label(buch, i):
    fr = _frame(buch, i)
    if fr is not None and fr["art"] == "vorn":
        return "Vorderseite"
    if fr is not None and fr["art"] == "hinten":
        return "Rückseite"
    if fr is not None and isinstance(buch, Book):          # Innenbogen wie im „Ganzen Buch“: ohne Umschlagseiten
        return _innenbuch(buch, True).label(fr["idx"])
    return buch.label(fr["orig"] if fr else i) if hasattr(buch, "label") else ""


def bilder(buch, i, dpi):
    """(links, rechts) der PDF-Seiten dieses Bogens: Vorderseite = (leer, Cover), Rückseite = (Rückseite, leer)."""
    fr = _frame(buch, i)
    if fr is None or not isinstance(buch, Book):
        return buch.spread_images(fr["orig"] if fr else i, dpi)
    links, rechts = fr["spread"]                           # Innenbogen ohne Umschlagseiten, wie im „Ganzen Buch“
    return buch.page_image(links, dpi), buch.page_image(rechts, dpi)


def auftrag(buch, i, optionen):
    """(Bogenindex fürs Buch, Render-Optionen) für Bogen ``i``. Vorder-/Rückseite: geschlossenes Buch mit festem
    Ausschnitt (``closed_side`` right/left). Einband „Mitte, umgedreht“ und „Hardcover“ gelten weiter für Bogen 1;
    „Cover rechts im Aufschlag“ und „Nur Cover“ ergeben dort dasselbe: das Cover rechts im Aufschlag."""
    fr = _frame(buch, i)
    if fr is None or not isinstance(buch, Book):
        return (fr["orig"] if fr else i), optionen
    if fr["art"] == "innen":                               # Umschlagseiten leer, nie Einbandansicht (wie „Ganzes Buch“)
        return fr["orig"], {**optionen, "cover": "none", "umschlag_leer": True}
    o = dict(optionen)
    if fr["art"] == "hinten":
        o["cover"] = "closed"
    elif o.get("cover", "none") in ("none", "closed"):
        o["cover"] = "closed"
    else:
        return 0, o
    o.update(frame_fix=True, closed_side="right" if fr["art"] == "vorn" else "left", turn_side="none", insert=False, hand=False)
    return 0, o


def per_bogen(buch, je_bogen):
    """Optionen je Frame-Index (``je_bogen(i)``) fürs ganze Buch: ``render_buch(..., per_frame=True)``."""
    return {k: je_bogen(k) for k in range(anzahl(buch))}


def neuer_index(buch, alt):
    """Alter Bogenindex (Index in ``book.spreads``) -> Index in der Bogenliste, oder None. Der Innenbogen mit diesem
    Ursprung gewinnt, sonst Vorder- bzw. Rückseite. Normalfall (gerade Seitenzahl): gleicher Index."""
    frames = liste(buch)
    for k, fr in enumerate(frames):
        if fr["art"] == "innen" and fr["orig"] == alt:
            return k
    for k, fr in enumerate(frames):
        if fr["art"] != "innen" and fr["orig"] == alt:
            return k
    return None
