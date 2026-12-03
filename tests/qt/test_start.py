"""Start (S3): Minimalfenster entsteht und nimmt PDF-Drops an. Nur offscreen."""
from PySide6.QtCore import QMimeData, QPoint, QPointF, Qt, QUrl
from PySide6.QtGui import QDragEnterEvent, QDropEvent, QWheelEvent

from bindify_qt.app import Fenster


def _mime(*pfade):
    m = QMimeData()
    m.setUrls([QUrl.fromLocalFile(p) for p in pfade])
    return m


def _drop(ziel, *pfade):
    mime = _mime(*pfade)   # Referenz halten: das Ereignis besitzt die Mime-Daten nicht
    ev = QDropEvent(QPointF(5, 5), Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier)
    ziel.dropEvent(ev)
    return ev


def test_fenster_entsteht(qtbot):
    f = Fenster()
    qtbot.addWidget(f)
    assert f.windowTitle() == "Bindify"
    assert [a.text().replace("&", "") for a in f.menuBar().actions()] == ["Ablage", "Bearbeiten", "Darstellung", "Hilfe"]
    assert not f.isVisible()


def test_drop_pdf_loest_signal_aus(qtbot, tmp_path):
    f = Fenster()
    qtbot.addWidget(f)
    pdf = tmp_path / "Büchlein Ünï.pdf"
    pdf.write_bytes(b"%PDF-1.4")
    with qtbot.waitSignal(f.pdf_abgelegt, timeout=1000) as sig:
        ev = _drop(f.drop_flaeche, str(pdf))
    assert sig.args == [str(pdf)]
    assert ev.isAccepted()


def test_drop_ohne_pdf_oder_bild_wird_ignoriert(qtbot, tmp_path):
    """Bilder sind seit Runde 2 erlaubt (eine Bildfolge = ein Buch); anderes nimmt die Fläche nicht an."""
    f = Fenster()
    qtbot.addWidget(f)
    doc = tmp_path / "a.docx"
    doc.write_bytes(b"x")
    with qtbot.assertNotEmitted(f.pdf_abgelegt):
        _drop(f.drop_flaeche, str(doc))


def test_drag_enter_nur_fuer_pdf(qtbot, tmp_path):
    f = Fenster()
    qtbot.addWidget(f)
    for name, erwartet in (("a.pdf", True), ("a.txt", False)):
        mime = _mime(str(tmp_path / name))
        ev = QDragEnterEvent(QPoint(5, 5), Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier)
        f.drop_flaeche.dragEnterEvent(ev)
        assert ev.isAccepted() is erwartet


def test_mausrad_zoomt(qtbot):
    f = Fenster()
    qtbot.addWidget(f)
    v = f.ansicht
    vorher = v.transform().m11()
    ev = QWheelEvent(QPointF(10, 10), QPointF(10, 10), QPoint(0, 0), QPoint(0, 120),
                     Qt.NoButton, Qt.NoModifier, Qt.NoScrollPhase, False)
    v.wheelEvent(ev)
    assert v.transform().m11() > vorher
