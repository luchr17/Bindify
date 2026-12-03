"""Doku: Links und Bilder der Nutzer-Doku zeigen auf vorhandene Dateien, keine privaten Daten in der gesamten Doku."""
import glob
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NUTZER_DOKU = ("README.md", "docs/anleitung.md", "CONTRIBUTING.md")
ALLE_DOKU = sorted({os.path.relpath(p, ROOT).replace(os.sep, "/") for p in
                    glob.glob(os.path.join(ROOT, "*.md")) + glob.glob(os.path.join(ROOT, "docs", "**", "*.md"), recursive=True)})

EMAIL = re.compile(r"[\w.+-]+@[A-Za-z][\w-]*(\.[\w-]+)*\.[A-Za-z]{2,}\b")
# Persönlicher Ordner mit Benutzername (macOS, Linux, Windows); Platzhalter wie C:\Users\<Name> sind erlaubt
HEIMORDNER = re.compile(r"(?:/Users/|/home/|[A-Za-z]:\\Users\\|[A-Za-z]:/Users/)(?!<)[A-Za-z0-9]", re.IGNORECASE)


def _text(datei):
    with open(os.path.join(ROOT, datei), encoding="utf-8") as f:
        return f.read()


def _ziele(text):
    """Ziele von Markdown-Links/-Bildern und von HTML ``<img src>`` / ``<a href>``."""
    return (re.findall(r"!?\[[^\]]*\]\(([^)\s]+)\)", text)
            + re.findall(r"<(?:img|a)\b[^>]*?\b(?:src|href)=\"([^\"]+)\"", text))


def test_links_und_bilder_der_nutzer_doku_existieren():
    for datei in NUTZER_DOKU:
        basis = os.path.dirname(os.path.join(ROOT, datei))
        for ziel in _ziele(_text(datei)):
            if ziel.startswith(("http://", "https://", "#", "mailto:", "../../")):    # extern, Anker, GitHub-Seiten
                continue
            pfad = os.path.normpath(os.path.join(basis, ziel.split("#")[0]))
            assert os.path.exists(pfad), f"{datei}: {ziel}"


def test_html_bilder_werden_erkannt():
    assert _ziele('<p><img src="a/b.png" width="9"></p> ![x](c.png)') == ["c.png", "a/b.png"]


def test_keine_privaten_daten_in_der_doku():
    assert {"README.md", "CONTRIBUTING.md", "docs/anleitung.md"} <= set(ALLE_DOKU)
    for datei in ALLE_DOKU:
        text = _text(datei)
        treffer = HEIMORDNER.search(text)
        assert not treffer, f"{datei}: persönlicher Pfad „{text[treffer.start():treffer.start() + 30]}“"
        mail = EMAIL.search(text)
        assert not mail, f"{datei}: E-Mail-Adresse „{mail.group(0)}“"


def test_heimordner_muster():
    for privat in ("/Users/max/x", "/home/max", r"C:\Users\Max\Desktop", "c:/users/max"):
        assert HEIMORDNER.search(privat), privat
    for ok in ("`/Users/`", r"C:\Users\<Name>\Desktop", "/Users/<name>"):
        assert not HEIMORDNER.search(ok), ok
