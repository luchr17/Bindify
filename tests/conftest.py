import os
import signal

import pytest

from bindify import cli
import plattform
from PIL import Image
from tests.testbuch import erzeuge_testbuch

@pytest.fixture(autouse=True)
def _tempo_und_sigterm_zuruecksetzen():
    """``plattform.tempo_setzen("leise")`` im Hauptthread installiert einen SIGTERM-Handler, der Blender fortsetzt und das
    Signal danach verschluckt: ohne Rücksetzen würde ein hängender Testlauf auf SIGTERM nicht mehr enden."""
    tempo, handler = plattform.TEMPO, signal.getsignal(signal.SIGTERM)
    yield
    plattform.TEMPO = tempo
    if signal.getsignal(signal.SIGTERM) is not handler:
        signal.signal(signal.SIGTERM, handler)


def fake_blender(ordner, name, python_code):
    """Startbarer Blender-Ersatz aus Python-Code: POSIX per Shebang, Windows per .cmd-Hülle."""
    import sys
    skript = ordner / (name + ".py")
    skript.write_text(python_code, encoding="utf-8")
    if os.name == "nt":
        huelle = ordner / (name + ".cmd")
        huelle.write_text(f'@"{sys.executable}" "{skript}" %*\r\n', encoding="utf-8")
        return str(huelle)
    skript.write_text(f"#!{sys.executable}\n" + python_code, encoding="utf-8")
    skript.chmod(0o755)
    return str(skript)


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_books = {}


@pytest.fixture(scope="session")
def testbuch_pdf(tmp_path_factory):
    """Generiertes Test-PDF (24 Seiten A5, siehe tests/testbuch.py): keine privaten Daten, keine Dateien im Repo."""
    return _pfad(tmp_path_factory)


_pfad_cache = {}


def _pfad(tmp_path_factory=None):
    if "pdf" not in _pfad_cache:
        import atexit
        import shutil
        import tempfile
        if tmp_path_factory is not None:
            ordner = tmp_path_factory.mktemp("testbuch")
        else:   # ohne pytest-Fixture: eigener Temp-Ordner, beim Beenden wieder weg (kein Datenmüll)
            ordner = __import__("pathlib").Path(tempfile.mkdtemp(prefix="testbuch_"))
            atexit.register(shutil.rmtree, ordner, ignore_errors=True)
        _pfad_cache["pdf"] = erzeuge_testbuch(ordner / "testbuch.pdf")
    return _pfad_cache["pdf"]


def buch():
    """Gecachtes Book des Testbuchs."""
    pfad = _pfad()
    if pfad not in _books:
        _books[pfad] = cli.Book(pfad)
    return _books[pfad]


def render_vorschau(tmp_path, bogen, **optionen):
    """Rendert Bogen (1-basiert) des Testbuchs in Vorschau-Qualität und liefert das geladene Bild."""
    out = os.path.join(str(tmp_path), "vorschau.png")
    cli.render(buch(), bogen - 1, out, quality="Vorschau", **optionen)
    img = Image.open(out).convert("RGB")
    os.remove(out)
    return img
