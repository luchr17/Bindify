"""Datenschutz: Binär- und Asset-Dateien (Blender, Bilder, Icons) enthalten keine persönlichen Pfade oder Benutzernamen.
Ergänzt die Prüfung der Doku in test_readme.py. hand.blend wird bewusst unkomprimiert gespeichert, damit sich der Inhalt
ohne Zusatzpaket prüfen lässt."""
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PRUEFEN = (".blend", ".png", ".jpg", ".jpeg", ".webp", ".ico", ".icns")
AUSGELASSEN = {".git", ".venv", "venv", "build", "dist", "__pycache__", ".pytest_cache", "node_modules"}

# Persönliche Ordner, Temp-/Scratchpad-Pfade, Windows-Benutzerordner, Cloud-Ordner (Bytes, groß-/kleinschreibungsfrei)
PRIVAT = re.compile(rb"(?:/Users/|/home/|/tmp/|/private/var/|/var/folders/|[A-Za-z]:\\+Users\\+|[A-Za-z]:/Users/"
                    rb"|scratchpad|Dropbox|iCloud)", re.IGNORECASE)


def _dateien():
    for ordner, unter, namen in os.walk(ROOT):
        unter[:] = [u for u in unter if u not in AUSGELASSEN]
        for name in namen:
            if name.lower().endswith(PRUEFEN):
                yield os.path.join(ordner, name)


def test_keine_privaten_pfade_in_binaerdateien():
    dateien = list(_dateien())
    assert any(d.endswith("hand.blend") for d in dateien) and len(dateien) > 10
    for pfad in dateien:
        with open(pfad, "rb") as f:
            daten = f.read()
        treffer = PRIVAT.search(daten)
        assert not treffer, (f"{os.path.relpath(pfad, ROOT)}: privater Pfad "
                             f"„{daten[max(0, treffer.start() - 10):treffer.end() + 30]!r}“")


def test_hand_blend_ist_unkomprimiert_lesbar():
    with open(os.path.join(ROOT, "assets", "hand.blend"), "rb") as f:
        assert f.read(7) == b"BLENDER"      # zstd/gzip beginnt anders: dann wäre die Prüfung oben blind


def test_privatmuster():
    for privat in (b"/Users/max/x", b"/tmp/bindify", b"C:\\\\Users\\\\Rico", b"x/scratchpad/sk", b"Poly Haven Dropbox"):
        assert PRIVAT.search(privat), privat
    for ok in (b"//Aksel_Skin_NRM.png", b"IMrough_linen_diff_1k.jpg"):
        assert not PRIVAT.search(ok), ok
