"""SIGTERM: Qt-App und CLI beenden sich geordnet (kein ignoriertes Signal, kein angehaltener Blender). Jeweils in
einem Unterprozess, damit das Signal nicht den Testlauf trifft."""
import inspect
import os
import subprocess
import sys
import textwrap

import pytest

posix = pytest.mark.skipif(os.name == "nt", reason="SIGTERM-Verhalten nur POSIX")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _lauf(code, timeout=5):
    return subprocess.run([sys.executable, "-c", textwrap.dedent(code)], cwd=ROOT, capture_output=True, text=True,
                          timeout=timeout, env={**os.environ, "QT_QPA_PLATFORM": "offscreen", "PYTHONDONTWRITEBYTECODE": "1"})


@posix
def test_qt_app_beendet_sich_bei_sigterm_nach_tempo_leise():
    """Reproduktion: ohne Qt-Handler hängt `app.exec()` für immer, weil plattform den Python-Handler setzt."""
    r = _lauf("""
        import os, signal, sys, threading
        from PySide6.QtWidgets import QApplication
        import plattform
        from bindify_qt import app as bapp
        qapp = QApplication([])
        herzschlag = bapp.signale_einrichten(qapp)
        plattform.tempo_setzen("leise")                      # sieht den fremden Handler und lässt ihn stehen
        assert signal.getsignal(signal.SIGTERM) is not plattform._sigterm_fortsetzen
        threading.Timer(1.0, lambda: os.kill(os.getpid(), signal.SIGTERM)).start()
        sys.exit(qapp.exec())
    """)
    assert r.returncode == 0, r.stderr


@posix
def test_qt_aboutToQuit_laeuft_bei_sigterm():
    r = _lauf("""
        import os, signal, sys, threading
        from PySide6.QtWidgets import QApplication
        from bindify_qt import app as bapp
        qapp = QApplication([])
        herzschlag = bapp.signale_einrichten(qapp)
        qapp.aboutToQuit.connect(lambda: print("aufgeraeumt", flush=True))
        threading.Timer(0.5, lambda: os.kill(os.getpid(), signal.SIGTERM)).start()
        sys.exit(qapp.exec())
    """)
    assert r.returncode == 0 and "aufgeraeumt" in r.stdout, r.stderr


def test_qt_signale_vor_dem_fenster_eingerichtet():
    """Reihenfolge in `main`: Handler vor `Fenster(...)`, dessen Konstruktor `tempo_setzen` aufruft."""
    from bindify_qt import app as bapp
    quelle = inspect.getsource(bapp.main)
    assert quelle.index("signale_einrichten(") < quelle.index("Fenster(")


@posix
def test_cli_beendet_sich_bei_sigterm_waehrend_blockierendem_lesen():
    """CLI: der Hauptthread liest blockierend Blenders Ausgabe; der plattform-Handler läuft per EINTR, `finally` bleibt."""
    r = _lauf("""
        import os, signal, subprocess, sys, threading
        import plattform
        plattform.tempo_setzen("leise")
        kind = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"], stdout=subprocess.PIPE)
        plattform._GETAKTET.add(kind)
        os.kill(kind.pid, signal.SIGSTOP)                    # wie vom Takt-Regler angehalten
        threading.Timer(1.0, lambda: os.kill(os.getpid(), signal.SIGTERM)).start()
        try:
            for _ in kind.stdout:
                pass
        finally:
            os.kill(kind.pid, signal.SIGKILL)
            kind.wait()
    """)
    assert r.returncode == 128 + 15, (r.returncode, r.stderr)
