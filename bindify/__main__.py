"""Bindify-Kommandozeile: ``python3 -m bindify buch.pdf --bogen 12 -o bild.png`` (Hilfe: ``--help``)."""
import sys

# Kein Python-Cache (__pycache__) neben buchgeometrie.py: weder im Projekt noch im App-Bundle (nur beim Start als
# Kommandozeile; als Bibliothek importiert, ändert ``bindify.cli`` die Einstellung des Aufrufers nicht).
sys.dont_write_bytecode = True

from bindify.cli import main  # noqa: E402

main()
