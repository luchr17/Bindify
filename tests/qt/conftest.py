"""Qt-Tests laufen unsichtbar: Plattform-Plugin 'offscreen' vor dem ersten Qt-Import setzen."""
import os

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from pathlib import Path

import pytest

_QT_ORDNER = Path(__file__).resolve().parent


@pytest.hookimpl(tryfirst=True)
def pytest_collection_modifyitems(items):
    """Alle Tests unter ``tests/qt/`` tragen das Merkmal ``qt`` (``pytest -m qt``). Der Hook sieht alle Tests der
    Sitzung, darum nur die aus diesem Ordner markieren."""
    for item in items:
        if _QT_ORDNER in Path(item.path).resolve().parents:
            item.add_marker(pytest.mark.qt)


@pytest.fixture(autouse=True)
def kein_echter_render_dienst(monkeypatch):
    """Netz: Ein Test ohne eigene ``dienst_fabrik`` darf nie den echten RenderDienst (Blender) starten."""
    def verboten(**_):
        raise AssertionError("Test hat den echten RenderDienst angefordert (dienst_fabrik fehlt)")
    monkeypatch.setattr("bindify_qt.hauptfenster._standard_fabrik", verboten)


@pytest.fixture(autouse=True)
def fenster_wirklich_loeschen():
    """Nach jedem Test die von qtbot geschlossenen Fenster wirklich löschen: sonst polieren spätere Stilwechsel
    (``stil.anwenden``) hunderte tote Widgets und die Suite wird langsam."""
    yield
    from PySide6.QtCore import QEvent
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance()
    if app:
        app.processEvents()
        app.sendPostedEvents(None, QEvent.DeferredDelete)
