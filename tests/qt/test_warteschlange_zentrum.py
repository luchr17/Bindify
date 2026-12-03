"""Warteschlangen-Zentrum: laufenden Render und wartende Aufträge sehen, stoppen, umsortieren, anhalten, ändern und
auf die aktuellen Einstellungen bringen. Offscreen, Fake-Render statt Blender."""
import threading

import pytest
from PySide6.QtCore import Qt

from tests.qt.test_warteschlange import _bogen_rendern, _fabrik, dialoge, fenster, rahmen  # noqa: F401 (Fixtures)
from tests.qt.test_hauptfenster import _geladen

pytestmark = pytest.mark.qt


def _bereit(f, rahmen, tmp_path):
    _geladen(f, tmp_path, rahmen)
    f.aktion_auto_vorschau.setChecked(False)
    rahmen.tor = threading.Event()


def _drei(f, rahmen, dialoge, tmp_path, qtbot):
    """Bogen 1 läuft (wartet am Tor), Bogen 2 und 3 warten."""
    ziele = [tmp_path / f"{n}.png" for n in "abc"]
    for i, z in enumerate(ziele):
        f.bogen_setzen(i)
        _bogen_rendern(f, dialoge, z)
    qtbot.waitUntil(lambda: bool(rahmen.aufrufe), timeout=5000)
    return ziele


def _fertig(f, rahmen, qtbot, n):
    rahmen.tor.set()
    qtbot.waitUntil(lambda: len(rahmen.aufrufe) == n and not f._export_laeuft, timeout=5000)


def test_link_in_der_statuszeile_oeffnet_das_zentrum_mit_laufendem_und_wartenden(fenster, rahmen, dialoge, tmp_path,
                                                                                 qtbot):
    _bereit(fenster, rahmen, tmp_path)
    _drei(fenster, rahmen, dialoge, tmp_path, qtbot)
    assert not fenster.schlange_label.isHidden()
    fenster.schlange_label.click()
    z = fenster._schlange_fenster
    assert z.isVisible()
    assert z.lauf_titel.text() == "Läuft: Bogen 1" and z.stoppen_knopf.isEnabled()
    assert [z.liste.item(i).text().split("\n")[0] for i in range(z.liste.count())] == ["1.  Bogen 2", "2.  Bogen 3"]
    assert "b.png" in z.liste.item(0).text()
    _fertig(fenster, rahmen, qtbot, 3)
    assert z.lauf_titel.text() == "Gerade läuft kein Render" and not z.stoppen_knopf.isEnabled()
    assert z.liste.count() == 0 and not z.leer.isHidden()


def test_waehrend_eines_einzelrenders_zeigt_die_statuszeile_den_link_auch_ohne_wartende(fenster, rahmen, dialoge,
                                                                                        tmp_path, qtbot):
    _bereit(fenster, rahmen, tmp_path)
    fenster.markierungen.update({0, 1})
    fenster.aktionen_aktualisieren()
    dialoge.ziel = str(tmp_path / "m.png")
    fenster.aktion_rendern["markierte"].trigger()
    qtbot.waitUntil(lambda: bool(rahmen.aufrufe), timeout=5000)
    assert fenster.schlange_label.text() == "Warteschlange" and not fenster.schlange_label.isHidden()
    assert fenster.laufender_eintrag.titel == "Bögen 1, 2"
    rahmen.tor.set()
    qtbot.waitUntil(lambda: len(rahmen.aufrufe) == 2 and not fenster._export_laeuft, timeout=5000)
    assert fenster.schlange_label.isHidden()


def test_als_naechstes_im_zentrum_aendert_die_reihenfolge(fenster, rahmen, dialoge, tmp_path, qtbot):
    _bereit(fenster, rahmen, tmp_path)
    ziele = _drei(fenster, rahmen, dialoge, tmp_path, qtbot)
    fenster.warteschlange_zeigen()
    z = fenster._schlange_fenster
    z.liste.item(1).setSelected(True)                          # Bogen 3
    assert z.zuerst_knopf.isEnabled() and not z.runter_knopf.isEnabled()
    z.zuerst_knopf.click()
    assert [e.titel for e in fenster._warteschlange] == ["Bogen 3", "Bogen 2"]
    assert z.liste.item(0).isSelected(), "die Auswahl wandert mit"
    _fertig(fenster, rahmen, qtbot, 3)
    assert [a[1] for a in rahmen.aufrufe] == [str(ziele[0]), str(ziele[2]), str(ziele[1])]


def test_schieben_und_ziehen_ordnen_die_warteschlange(fenster, rahmen, dialoge, tmp_path, qtbot):
    _bereit(fenster, rahmen, tmp_path)
    _drei(fenster, rahmen, dialoge, tmp_path, qtbot)
    f = fenster
    nummern = [e.nummer for e in f._warteschlange]
    f.schlange_schieben([nummern[0]], 1)
    assert [e.titel for e in f._warteschlange] == ["Bogen 3", "Bogen 2"]
    f.schlange_schieben([nummern[0]], 1)                       # schon hinten: bleibt
    assert [e.titel for e in f._warteschlange] == ["Bogen 3", "Bogen 2"]
    f.schlange_ordnen(nummern)                                 # wie nach Ziehen in der Liste
    assert [e.titel for e in f._warteschlange] == ["Bogen 2", "Bogen 3"]
    _fertig(f, rahmen, qtbot, 3)


def test_entfernen_und_stoppen(fenster, rahmen, dialoge, tmp_path, qtbot):
    _bereit(fenster, rahmen, tmp_path)
    ziele = _drei(fenster, rahmen, dialoge, tmp_path, qtbot)
    fenster.warteschlange_zeigen()
    z = fenster._schlange_fenster
    z.liste.item(0).setSelected(True)
    z.entfernen_knopf.click()
    assert [e.titel for e in fenster._warteschlange] == ["Bogen 3"]
    rahmen.tor.set()
    qtbot.waitUntil(lambda: ziele[2].exists() and not fenster._export_laeuft, timeout=5000)
    assert not ziele[1].exists()


def test_angehalten_startet_nichts_bis_der_haken_weg_ist(fenster, rahmen, dialoge, tmp_path, qtbot):
    _bereit(fenster, rahmen, tmp_path)
    ziele = _drei(fenster, rahmen, dialoge, tmp_path, qtbot)
    fenster.warteschlange_zeigen()
    z = fenster._schlange_fenster
    z.anhalten.setChecked(True)
    assert "angehalten" in fenster.schlange_label.text()
    rahmen.tor.set()
    qtbot.waitUntil(lambda: ziele[0].exists() and not fenster._export_laeuft, timeout=5000)
    qtbot.wait(50)
    assert len(rahmen.aufrufe) == 1 and len(fenster._warteschlange) == 2
    _bogen_rendern(fenster, dialoge, tmp_path / "d.png")       # neu, während angehalten: wartet auch
    assert len(fenster._warteschlange) == 3 and not fenster._export_laeuft
    z.anhalten.setChecked(False)
    qtbot.waitUntil(lambda: len(rahmen.aufrufe) == 4 and not fenster._export_laeuft, timeout=5000)
    assert (tmp_path / "d.png").exists()


def test_aendern_waehlt_dateiart_und_ziel_neu(fenster, rahmen, dialoge, tmp_path, qtbot):
    _bereit(fenster, rahmen, tmp_path)
    _drei(fenster, rahmen, dialoge, tmp_path, qtbot)
    e = fenster._warteschlange[0]
    neu = tmp_path / "neu.jpg"
    dialoge.wahl, dialoge.ziel = ("JPEG", "digital", 5.0), str(neu)
    assert fenster.schlange_aendern(e.nummer)
    assert dialoge.export_frage[1] == "PNG", "das Fenster „Exportieren“ zeigt die Wahl des Auftrags"
    g = fenster._warteschlange[0]
    assert g.nummer == e.nummer and g.format == "JPEG" and g.info["ziel"] == str(neu)
    _fertig(fenster, rahmen, qtbot, 3)
    assert rahmen.aufrufe[1][1] == str(neu)


def test_aktuelle_einstellungen_uebernehmen(fenster, rahmen, dialoge, tmp_path, qtbot):
    _bereit(fenster, rahmen, tmp_path)
    fenster.verlauf.aendern("bild.hintergrund", "black")
    _drei(fenster, rahmen, dialoge, tmp_path, qtbot)
    fenster.bogen_setzen(0)
    fenster.verlauf.aendern("bild.hintergrund", "white")
    zweiter = fenster._warteschlange[0]
    assert fenster.schlange_uebernehmen([zweiter.nummer]) == 1
    _fertig(fenster, rahmen, qtbot, 3)
    assert [a[0] for a in rahmen.aufrufe] == [0, 1, 2], "die Bögen bleiben, auch wenn ein anderer gewählt ist"
    assert [a[2]["background"] for a in rahmen.aufrufe] == ["black", "white", "black"]
    assert fenster.bogen == 0


def test_aktuelle_einstellungen_gehen_nicht_nach_pdf_wechsel(fenster, rahmen, dialoge, tmp_path, qtbot):
    _bereit(fenster, rahmen, tmp_path)
    _drei(fenster, rahmen, dialoge, tmp_path, qtbot)
    alt = fenster._warteschlange[0].quelle["buch"]
    anderes = tmp_path / "anderes.pdf"
    anderes.write_bytes(b"%PDF-1.4")
    fenster.pdf_laden(str(anderes))
    assert fenster.schlange_uebernehmen([fenster._warteschlange[0].nummer]) == 0
    assert "Anderes PDF" in fenster.statuszeile.text()
    assert fenster._warteschlange[0].quelle["buch"] is alt
    _fertig(fenster, rahmen, qtbot, 3)


def test_ganzes_buch_laesst_sich_hinter_einen_bogen_haengen(fenster, rahmen, dialoge, tmp_path, qtbot):
    _bereit(fenster, rahmen, tmp_path)
    _bogen_rendern(fenster, dialoge, tmp_path / "a.png")
    qtbot.waitUntil(lambda: bool(rahmen.aufrufe), timeout=5000)
    dialoge.ziel, dialoge.ordner = None, str(tmp_path / "buch")
    fenster.aktion_rendern["buch"].trigger()
    assert [e.titel for e in fenster._warteschlange] == ["Ganzes Buch"] and fenster._warteschlange[0].ganz
    rahmen.tor.set()
    qtbot.waitUntil(lambda: bool(rahmen.buch_aufrufe) and not fenster._export_laeuft, timeout=5000)
    assert not fenster._warteschlange


def test_doppelklick_oeffnet_aendern(fenster, rahmen, dialoge, tmp_path, qtbot):
    _bereit(fenster, rahmen, tmp_path)
    _drei(fenster, rahmen, dialoge, tmp_path, qtbot)
    fenster.warteschlange_zeigen()
    z = fenster._schlange_fenster
    dialoge.export_abbrechen = True
    item = z.liste.item(0)
    item.setSelected(True)
    z.liste.itemDoubleClicked.emit(item)
    assert dialoge.export_frage[-1] == "bogen"
    assert z.liste.item(0).data(Qt.UserRole) == fenster._warteschlange[0].nummer
    _fertig(fenster, rahmen, qtbot, 3)


def test_ziehen_in_der_liste_ordnet_die_warteschlange(fenster, rahmen, dialoge, tmp_path, qtbot):
    from PySide6.QtCore import QModelIndex
    _bereit(fenster, rahmen, tmp_path)
    _drei(fenster, rahmen, dialoge, tmp_path, qtbot)
    fenster.warteschlange_zeigen()
    z = fenster._schlange_fenster
    assert z.liste.model().moveRow(QModelIndex(), 1, QModelIndex(), 0)       # wie Ziehen: Bogen 3 nach oben
    qtbot.waitUntil(lambda: [e.titel for e in fenster._warteschlange] == ["Bogen 3", "Bogen 2"], timeout=2000)
    assert z.liste.item(0).text().startswith("1.  Bogen 3")
    _fertig(fenster, rahmen, qtbot, 3)


def _zentrum(f, rahmen, dialoge, tmp_path, qtbot):
    _bereit(f, rahmen, tmp_path)
    _drei(f, rahmen, dialoge, tmp_path, qtbot)
    f.warteschlange_zeigen()
    z = f._schlange_fenster
    z.liste.setFocus()
    return z


def test_tastatur_entf_entfernt_und_cmd_pfeile_sortieren(fenster, rahmen, dialoge, tmp_path, qtbot):
    from PySide6.QtCore import Qt as _Qt
    z = _zentrum(fenster, rahmen, dialoge, tmp_path, qtbot)
    z.liste.setCurrentRow(1)
    z.aktion_zuerst.trigger()
    assert [e.titel for e in fenster._warteschlange] == ["Bogen 3", "Bogen 2"]
    z.aktion_runter.trigger()
    assert [e.titel for e in fenster._warteschlange] == ["Bogen 2", "Bogen 3"]
    qtbot.keyClick(z.liste, _Qt.Key_Backspace)                 # gewählt ist noch Bogen 3
    assert [e.titel for e in fenster._warteschlange] == ["Bogen 2"]
    assert z.aktion_entfernen.shortcuts() and z.aktion_zuerst.shortcuts()
    _fertig(fenster, rahmen, qtbot, 2)


def test_rechtsklick_menue_und_kuerzel_in_tooltips(fenster, rahmen, dialoge, tmp_path, qtbot):
    z = _zentrum(fenster, rahmen, dialoge, tmp_path, qtbot)
    texte = [a.text() for a in z.liste.actions() if not a.isSeparator()]
    assert texte == ["Als Nächstes", "Nach vorn", "Nach hinten", "Ändern …", "Aktuelle Einstellungen übernehmen",
                     "Entfernen"]
    assert "(" in z.entfernen_knopf.toolTip() and "(" in z.stoppen_knopf.toolTip()
    assert not z.aktion_entfernen.isEnabled(), "ohne Auswahl gesperrt wie der Knopf"
    z.liste.setCurrentRow(0)
    assert z.aktion_entfernen.isEnabled() and z.aktion_stoppen.isEnabled()
    _fertig(fenster, rahmen, qtbot, 3)
    assert not z.aktion_stoppen.isEnabled()


def test_enter_oeffnet_aendern_und_die_fenstergroesse_bleibt(fenster, rahmen, dialoge, tmp_path, qtbot):
    from PySide6.QtCore import Qt as _Qt
    z = _zentrum(fenster, rahmen, dialoge, tmp_path, qtbot)
    z.liste.setCurrentRow(0)
    dialoge.export_abbrechen = True
    qtbot.keyClick(z, _Qt.Key_Return)
    assert dialoge.export_frage[-1] == "bogen"
    z.close()
    assert fenster.merker.wert("warteschlange_geometrie")
    _fertig(fenster, rahmen, qtbot, 3)
