import math
import math

import numpy as np
import pytest

from buchgeometrie import blattprofil, hoehe_bei, klappen_breite, klappen_profil, klappen_quelle, knickbar

K = dict(w=0.210, cover_t=0.002, gutter=0.16, broad=0.35)


def bogenlaenge(p):
    return sum(math.hypot(b[0]-a[0], b[1]-a[1]) for a, b in zip(p, p[1:]))


def test_bogenlaenge_ist_seitenbreite():
    for bow in (0.0, 0.004, 0.012):
        assert abs(bogenlaenge(blattprofil(0.010, bow, **K)) - 0.210) < 0.001


def test_staerkere_woelbung_endet_frueher():
    assert blattprofil(0.010, 0.012, **K)[-1][0] < blattprofil(0.010, 0.0, **K)[-1][0]


def test_blatt_startet_ueber_dem_deckel():
    assert blattprofil(0.010, 0.004, **K)[0][1] >= 0.002


def test_lift_hebt_nur_aussen():
    a, b = blattprofil(0.010, 0.004, **K), blattprofil(0.010, 0.004, lift=0.004, **K)
    assert abs(b[0][1] - a[0][1]) < 1e-9 and b[-1][1] - a[-1][1] > 0.003


def test_hoehe_bei_interpoliert_und_klemmt():
    p = [(0.0, 0.002, 0.0), (0.1, 0.012, 0.5), (0.2, 0.010, 1.0)]
    assert abs(hoehe_bei(p, 0.05) - 0.007) < 1e-9
    assert hoehe_bei(p, 0.5) == 0.010 and hoehe_bei(p, -1) == 0.002


from buchgeometrie import aufloesung, kamera_richtung, kamera_abstand, KAMERA_PRESETS

BUCH = [(x, y, z) for x in (-0.21, 0.21) for y in (-0.1485, 0.1485) for z in (0.0, 0.02)]


def test_freies_seitenverhaeltnis():
    from buchgeometrie import seitenverhaeltnis
    assert seitenverhaeltnis("3:2") == pytest.approx(1.5)
    assert seitenverhaeltnis("297 x 210") == pytest.approx(297 / 210)      # Maße statt Verhältnis
    assert seitenverhaeltnis("2,35:1") == pytest.approx(2.35)               # Komma als Dezimalzeichen
    assert seitenverhaeltnis("1080×1350") == pytest.approx(0.8)
    assert aufloesung("21:9", 4200) == (4200, 1800)
    assert aufloesung("210x297", 2970) == (2100, 2970)
    for falsch in ("", "abc", "3:0", "0:2", "-3:2", "100:1"):              # leer, Unsinn, 0, negativ, > 10:1
        with pytest.raises(ValueError):
            seitenverhaeltnis(falsch)


def test_aufloesung():
    assert aufloesung("3:2", 1500) == (1500, 1000)
    assert aufloesung("4:5", 4000) == (3200, 4000)
    assert aufloesung("1:1", 1500) == (1500, 1500)
    assert aufloesung("16:9", 4000) == (4000, 2250)


def test_richtung():
    assert kamera_richtung(90, 0) == pytest.approx((0, 0, 1), abs=1e-9)
    assert kamera_richtung(0, 0) == pytest.approx((0, -1, 0), abs=1e-9)
    assert kamera_richtung(0, 90)[0] == pytest.approx(1)


def test_senkrecht_entspricht_alter_formel():
    d = kamera_abstand([(x, y, 0) for x in (-0.21, 0.21) for y in (-0.1, 0.1)], (0, 0, 1), (0, 0, 0),
                       brennweite_mm=200, seitenverhaeltnis=1.5, anteil=0.82)
    assert d == pytest.approx(0.42 / 0.82 * 200 / 36, rel=0.01)


def test_hundert_prozent_beruehrt_den_rand_auch_mit_rollwinkel():
    """Buchgröße 100 %: das Buch (hier ein flaches Rechteck von oben) stößt genau an, an der Breite oder an der Höhe."""
    ecken = [(x, y, 0) for x in (-0.21, 0.21) for y in (-0.15, 0.15)]
    breit = kamera_abstand(ecken, (0, 0, 1), (0, 0, 0), brennweite_mm=200, seitenverhaeltnis=2.0, anteil=1.0)
    assert breit == pytest.approx(0.30 * 2.0 * 200 / 36, rel=1e-3)        # Höhe stößt an (0,30 m × Format 2:1)
    gerollt = kamera_abstand(ecken, (0, 0, 1), (0, 0, 0), brennweite_mm=200, seitenverhaeltnis=2.0, anteil=1.0,
                             roll_grad=0.4)
    c, s = math.cos(math.radians(0.4)), math.sin(math.radians(0.4))
    halb_y = 18.0 / 2.0
    py = max(abs(-x * s + y * c) * 200 / gerollt for x, y, _ in ecken)    # gerollte Bildachse, Tiefe = Abstand
    assert gerollt > breit and py == pytest.approx(halb_y, rel=1e-3)       # passt genau, nichts ragt hinaus


@pytest.mark.parametrize("neigung,drehung,fmt", [(20, 90, 0.8), (55, 0, 1.5), (22, 75, 16/9), (50, -25, 1.0)])
def test_buch_passt_ins_bild(neigung, drehung, fmt):
    r = kamera_richtung(neigung, drehung)
    d = kamera_abstand(BUCH, r, (0, 0, 0.01), brennweite_mm=70, seitenverhaeltnis=fmt, anteil=0.65)
    assert 0.2 < d < 20
    assert kamera_abstand(BUCH, r, (0, 0, 0.01), brennweite_mm=70,
                          seitenverhaeltnis=fmt, anteil=0.60) > d


def test_presets_vollstaendig():
    assert set(KAMERA_PRESETS) == {"Frontal", "Dreiviertel links", "Dreiviertel rechts",
                                   "Flach über Vorderschnitt", "Senkrecht"}


from buchgeometrie import umblaetterprofil


def test_umblaettern_bogenlaenge():
    for a in (0.0, 0.5, 1.0):
        assert abs(bogenlaenge(umblaetterprofil(0.21, a, z0=0.004)) - 0.21) < 0.001


def test_umblaettern_steht_hoch_und_bleibt_ueber_tisch():
    p = umblaetterprofil(0.21, 0.5, z0=0.004)
    assert max(z for _, z, _ in p) > 0.08 and min(z for _, z, _ in p) >= 0.004


def test_mehr_aufstellung_kippt_weiter():
    assert umblaetterprofil(0.21, 0.9, z0=0.004)[-1][0] < umblaetterprofil(0.21, 0.2, z0=0.004)[-1][0]
    assert umblaetterprofil(0.21, 1.0, z0=0.004)[-1][0] < 0


def test_lagen_mathematik():
    from buchgeometrie import blattdicke, bogen_gesamt, lagen_groessen, lagen_layout
    assert bogen_gesamt(228) == 57 and bogen_gesamt(230) == 58
    g = lagen_groessen(228, 4)
    assert len(g) == 15 and sum(g) == 57 and max(g) <= 4 and min(g) >= 3
    assert len(lagen_groessen(228, 6)) == 10
    assert abs(blattdicke(0.014, 228) * 2 * 57 - 0.014) < 1e-12
    lay = lagen_layout(0.014, 228, 4)
    assert lay[0][0] == 0.0 and abs(lay[-1][1] - 0.014) < 1e-12
    assert all(abs(a[1] - b[0]) < 1e-12 for a, b in zip(lay, lay[1:]))
    assert sum(nb for _, _, nb in lay) == 57


from buchgeometrie import kugel_zu_welt, welt_zu_kugel, grundriss_zu_canvas, canvas_zu_grundriss, begrenzen


def test_kugel_welt_rundreise():
    for az, h, r in [(0, 20, 1.0), (90, 45, 0.6), (-135, 10, 2.0), (180, 80, 1.2)]:
        p = kugel_zu_welt(az, h, r)
        az2, h2, r2 = welt_zu_kugel(p)
        assert (round(az2) % 360, round(h2), round(r2, 6)) == (az % 360, h, r)


def test_kugel_gleich_kamera_richtung():
    p = kugel_zu_welt(30, 25, 1.0)
    assert all(abs(a - b) < 1e-9 for a, b in zip(p, kamera_richtung(25, 30)))


def test_grundriss_canvas_rundreise():
    for x, y in [(0, 0), (0.3, -0.2), (-1.1, 0.7)]:
        cx, cy = grundriss_zu_canvas(x, y, mitte_px=(200, 150), px_pro_m=100)
        assert canvas_zu_grundriss(cx, cy, mitte_px=(200, 150), px_pro_m=100) == pytest.approx((x, y))
    assert grundriss_zu_canvas(0, 1, mitte_px=(0, 0), px_pro_m=10) == (0, -10)


def test_begrenzen():
    assert begrenzen(190, 95, 0.01, abstand_min=0.3, abstand_max=3.0) == (-170, 85.0, 0.3)
    assert begrenzen(-10, -20, 9, abstand_min=0.3, abstand_max=3.0) == (-10, 5.0, 3.0)


from buchgeometrie import (PAPIERTOENE, PAPIERTON_STANDARD, OBERFLAECHEN, GRAMMATUR_STANDARD, GRAMMATUR_MIN,
                           GRAMMATUR_MAX, blattdicke_mm, buchdicke_mm, steifigkeit, durchscheinen)


def test_papiertoene_tabelle():
    assert list(PAPIERTOENE) == ["hochweiß", "weiß", "naturweiß", "creme"]
    assert PAPIERTON_STANDARD == "weiß" and PAPIERTOENE["weiß"] == (0.86, 0.855, 0.83)   # heutiger Wert
    r = [PAPIERTOENE[k][0] - PAPIERTOENE[k][2] for k in PAPIERTOENE]                     # Rot minus Blau = Wärme
    assert r == sorted(r) and r[0] < 0 < r[-1]                                           # kühl -> warm, streng steigend
    assert all(0.5 < c <= 1.0 for rgb in PAPIERTOENE.values() for c in rgb)


def test_oberflaechen_tabelle():
    assert OBERFLAECHEN["matt"] == (0.72, 0.25)                                          # heutiger Wert
    assert list(OBERFLAECHEN) == ["matt", "glänzend"]                                    # seidenmatt entfiel (milchig)
    assert OBERFLAECHEN["glänzend"][0] < OBERFLAECHEN["matt"][0] and OBERFLAECHEN["glänzend"][1] > OBERFLAECHEN["matt"][1]


def test_seidenmatt_ist_ein_alias_fuer_matt():
    from buchgeometrie import OBERFLAECHE_ALIASE
    assert OBERFLAECHE_ALIASE == {"seidenmatt": "matt"} and "seidenmatt" not in OBERFLAECHEN


def test_dicke_aus_grammatur():
    assert blattdicke_mm(GRAMMATUR_STANDARD) == 0.12                                     # wie bisher SHEET_MM
    assert buchdicke_mm(228, GRAMMATUR_STANDARD) == pytest.approx(13.68)                 # 228 Seiten wie bisher
    assert buchdicke_mm(4, GRAMMATUR_STANDARD) == 3.0                                    # Mindestdicke bleibt
    assert blattdicke_mm(200) > blattdicke_mm(110) > blattdicke_mm(60)
    assert (GRAMMATUR_MIN, GRAMMATUR_MAX) == (60, 200)


def test_steifigkeit_und_durchscheinen():
    assert steifigkeit(GRAMMATUR_STANDARD) == 1.0 and durchscheinen(GRAMMATUR_STANDARD) == 1.0
    assert steifigkeit(200) < 1.0 < steifigkeit(60)          # dick = weniger Wölbung, dünn = mehr
    assert durchscheinen(60) > 1.0 > durchscheinen(200)      # dünn scheint stärker durch
    assert 0.4 <= steifigkeit(200) and steifigkeit(60) <= 2.0


from buchgeometrie import (COVER_MATERIALIEN, COVER_MATERIAL_STANDARD, COVER_MOTIVE, GRAUTOENE, GRAUTON_STANDARD,
                           cover_dicke_mm, cover_spec)


def test_cover_tabelle():
    assert list(COVER_MATERIALIEN) == ["ohne Umschlag", "dickes Papier", "Graupappe", "weißer Karton",
                                       "Kraftkarton", "schwarzer Karton", "Leinen"]
    assert COVER_MATERIAL_STANDARD == "Graupappe" and COVER_MOTIVE == ("gelasert", "gedruckt", "geprägt")
    assert GRAUTON_STANDARD == "mittel" and list(GRAUTOENE) == ["hell", "mittel", "dunkel"] and GRAUTOENE["mittel"] == 1.0
    assert GRAUTOENE["hell"] > 1.0 > GRAUTOENE["dunkel"]
    for name, m in COVER_MATERIALIEN.items():
        assert m["motiv"] in COVER_MOTIVE, name


def test_cover_standarddicken():
    assert cover_dicke_mm("Graupappe") == 2.0                        # heute
    assert cover_dicke_mm("dickes Papier") == 0.45 and cover_dicke_mm("Leinen") == 2.5
    assert cover_dicke_mm("ohne Umschlag") == pytest.approx(0.12)    # ein Blatt
    assert cover_dicke_mm("weißer Karton") == 1.0


def test_cover_dicke_begrenzt():
    assert cover_dicke_mm("Graupappe", 9.0) == 4.0 and cover_dicke_mm("Graupappe", 0.1) == 0.3
    assert cover_dicke_mm("ohne Umschlag", 3.0) == pytest.approx(0.12)   # nackter Block: fest ein Blatt


def test_cover_spec_standard_ist_heute():
    s = cover_spec()
    assert (s["material"], s["thickness_mm"], s["tone"], s["motif"]) == ("Graupappe", 2.0, 1.0, "gelasert")
    k = cover_spec("Kraftkarton", motiv="gedruckt", dicke=1.2)
    assert (k["thickness_mm"], k["motif"]) == (1.2, "gedruckt")
    assert cover_spec("Leinen", farbe="#336699")["color"] == pytest.approx((0.0331, 0.1329, 0.3185), abs=1e-3)
    assert cover_spec("Leinen")["motif"] == "geprägt"


from buchgeometrie import druckausgleich, srgb_zu_linear, linear_zu_srgb

CREME = PAPIERTOENE["creme"]


def _fleck(wert, n=4):
    return np.full((n, n, 3), wert, dtype=float)


def _bunt(a):
    return a.max(axis=-1) - a.min(axis=-1)


def test_druckausgleich_staerke_null_ist_identitaet():
    rng = np.random.default_rng(1)
    bild = rng.random((8, 8, 3))
    assert np.array_equal(druckausgleich(bild, CREME, 0.0), bild)


@pytest.mark.parametrize("wert", [0.5, srgb_zu_linear(0.5)])     # 50 % linear und 50 % sRGB-Grau
def test_grauer_fleck_auf_creme_wird_neutral(wert):
    papier = np.array(CREME)
    ohne = _bunt(_fleck(wert) * papier)
    mit = _bunt(druckausgleich(_fleck(wert), CREME, 1.0) * papier)
    assert mit.max() < 0.2 * ohne.max()


def test_weiss_bleibt_weiss():
    assert np.allclose(druckausgleich(_fleck(1.0), CREME, 1.0), 1.0)


def test_schwarz_bleibt_schwarz_und_nichts_wird_heller_als_papier():
    assert np.all(druckausgleich(_fleck(0.0), CREME, 1.0) <= 0.0 + 1e-12)
    rng = np.random.default_rng(2)
    out = druckausgleich(rng.random((16, 16, 3)), CREME, 1.0)
    assert out.min() >= 0.0 and out.max() <= 1.0
    assert np.all(out * np.array(CREME) <= np.array(CREME) + 1e-12)      # nie "weißer als Papier"


def test_kontrast_und_saettigung_wirken_mit_staerke():
    bild = np.zeros((2, 2, 3)) + np.array([0.30, 0.20, 0.12])
    schwach, stark = druckausgleich(bild, (1, 1, 1), 0.3), druckausgleich(bild, (1, 1, 1), 1.0)
    assert _bunt(stark).max() > _bunt(schwach).max() > _bunt(bild).max()       # Sättigung steigt mit der Stärke
    grau = _fleck(0.1)
    assert druckausgleich(grau, (1, 1, 1), 1.0).max() < 0.1                    # Tiefen satter (dunkler)


def test_srgb_rundreise():
    x = np.linspace(0, 1, 11)
    assert np.allclose(linear_zu_srgb(srgb_zu_linear(x)), x)
    assert srgb_zu_linear(1.0) == pytest.approx(1.0) and srgb_zu_linear(0.0) == 0.0


def _lab(rgb_lin):
    """Lineares sRGB -> CIELAB (D65), nur für die Tests."""
    m = np.array([[0.4124564, 0.3575761, 0.1804375], [0.2126729, 0.7151522, 0.0721750], [0.0193339, 0.1191920, 0.9503041]])
    xyz = m @ np.array(rgb_lin) / np.array([0.95047, 1.0, 1.08883])
    f = np.where(xyz > 0.008856, np.cbrt(xyz), 7.787 * xyz + 16 / 116)
    return 116 * f[1] - 16, 500 * (f[0] - f[1]), 200 * (f[1] - f[2])


@pytest.mark.parametrize("ton,ziel", [("naturweiß", (94.0, 0.0, 2.5)), ("creme", (92.7, 0.4, 7.0))])
def test_warme_papiertoene_lab_zielwerte(ton, ziel):
    assert _lab(PAPIERTOENE[ton]) == pytest.approx(ziel, abs=0.5)


def test_warme_papiertoene_reihenfolge_und_unveraenderte_toene():
    b = [_lab(PAPIERTOENE[t])[2] for t in ("naturweiß", "creme")]
    assert b[0] < b[1]
    assert PAPIERTOENE["weiß"] == (0.86, 0.855, 0.83) and PAPIERTOENE["hochweiß"] == (0.90, 0.92, 0.95)


from buchgeometrie import druck_staerken


def test_druck_staerken_aus_dem_papierton():
    farbe = {t: druck_staerken(PAPIERTOENE[t])[1] for t in PAPIERTOENE}
    stark = {t: druck_staerken(PAPIERTOENE[t])[0] for t in PAPIERTOENE}
    assert farbe["weiß"] == 0.0 and farbe["hochweiß"] == 0.0 and farbe["creme"] == 1.0   # weiß: nur Schwarzpunkt/Kontrast
    assert farbe["naturweiß"] < farbe["creme"]
    assert all(0.5 <= v <= 1.0 for v in stark.values()) and stark["creme"] == 1.0 and stark["weiß"] < 1.0


def test_druckausgleich_auto_creme_neutral_weiss_nur_kontrast():
    from buchgeometrie import druckausgleich_auto
    papier = np.array(CREME)
    grau = _fleck(0.5)
    assert _bunt(druckausgleich_auto(grau, CREME) * papier).max() < 0.2 * _bunt(grau * papier).max()
    w = np.array(PAPIERTOENE["weiß"])
    assert np.allclose(druckausgleich_auto(_fleck(1.0), w), 1.0)                          # Papierweiß bleibt
    dunkel = _fleck(0.03)
    assert druckausgleich_auto(dunkel, w).max() < 0.03                                    # Schwarzpunkt/Kontrast: satter


from buchgeometrie import FILM_PROFILE, filmkurve


def test_filmkurve_eigenschaften():
    x = np.linspace(0, 1, 101)
    for profil in FILM_PROFILE.values():
        y = filmkurve(x, **profil)
        assert y[0] == 0.0 and np.all(np.diff(y) >= -1e-12)                # monoton, Schwarz bleibt 0
        assert y.max() <= 1.0 and y[-1] > 0.97                              # Weiß läuft weich aus, nichts über 1
        assert np.all(y[: 8] <= x[: 8] + 0.02)                              # Tiefen werden nicht angehoben (Schwarzpunkt)


def test_filmkurve_papierweiss_und_schwarz_bereiche():
    # Seitenweiß im Render vor dem Finish (~0,416 linear) landet im Zielbereich 225–238 von 255, Schwarz (~0,0137 linear) tief
    weiss, schwarz = linear_zu_srgb(0.416), linear_zu_srgb(0.0137 / 1.25 * 1.0)
    y = filmkurve(np.array([weiss, schwarz]), **FILM_PROFILE["haptisch"]) * 255
    assert 225 <= y[0] <= 238 and y[1] <= 32
    assert FILM_PROFILE["haptisch"]["gain"] > FILM_PROFILE["repro"]["gain"] >= 1.0


def test_chamois_ist_ein_alias_fuer_creme():
    from buchgeometrie import PAPIER_ALIASE
    assert PAPIER_ALIASE == {"chamois": "creme"} and "chamois" not in PAPIERTOENE


from buchgeometrie import FaecherModell


def _lagen_c(n_lagen=8, dicke=0.9e-3, nb=4):
    return [(k * dicke, (k + 1) * dicke, nb) for k in range(n_lagen)]


def _blatt_c(lagen):
    """Mitten aller Blätter (je Bogen zwei) in der Stapelrichtung, vom Deckel aus."""
    out = []
    for c0, c1, nb in lagen:
        out += [c0 + (j + 0.5) * (c1 - c0) / (2 * nb) for j in range(2 * nb)]
    return np.array(out)


def test_faecher_blatt_fuer_blatt_gleichmaessig_ohne_unregelmaessigkeit():
    lagen = _lagen_c()
    m = FaecherModell(lagen, math.radians(50), math.radians(48), 0.0, seed=3)
    w = np.array([m.ende(c) for c in _blatt_c(lagen)])
    luecken = -np.diff(w)
    assert len(w) == 64 and w[0] == pytest.approx(math.radians(50), abs=math.radians(0.5))
    assert np.allclose(luecken, luecken[0], rtol=1e-9) and luecken[0] > 0           # je Blatt ein eigener Winkel, gleiche Abstände


@pytest.mark.parametrize("imp", [0.5, 1.0, 1.5, 2.0])
def test_faecher_geschlossen_ohne_bloecke_und_keilluecken(imp):
    lagen = _lagen_c()
    c = _blatt_c(lagen)
    mittel = math.radians(48) / (len(c) - 1)
    for seed in range(25):
        m = FaecherModell(lagen, math.radians(50), math.radians(48), imp, seed=seed)
        w = np.array([m.ende(x) for x in c])
        l = -np.diff(w)
        assert np.all(l > 0), (imp, seed)                                           # streng monoton über die Stapelposition
        assert l.max() <= 2.0 * mittel + 1e-9, (imp, seed, l.max() / mittel)         # höchstens doppelter Abstand an der Lagengrenze
        assert l.std() / l.mean() <= 0.45, (imp, seed)                              # gleichmäßig verteilt
        assert abs((w[0] - w[-1]) - math.radians(48)) <= math.radians(3.0)           # Fächer nutzt den ganzen Öffnungswinkel
        ideal = math.radians(50) - math.radians(48) * (c - c[0]) / (c[-1] - c[0])
        assert np.abs(w - ideal).max() <= math.radians(2.0) + 1e-9                  # Winkel ±2 Grad um den gleichmäßigen Fächer
        b = np.array([m.bogen(x) for x in c])
        assert b.min() >= 0.92 and b.max() <= 1.08 and np.abs(np.diff(b)).max() <= 0.02   # Biegung ±8 %, benachbarte Blätter ähnlich


def test_faecher_seed_stabil_und_skalierbar():
    lagen = _lagen_c(5)
    c = _blatt_c(lagen)
    a = [FaecherModell(lagen, 0.9, 0.8, 1.0, seed=7).ende(x) for x in c]
    assert a == [FaecherModell(lagen, 0.9, 0.8, 1.0, seed=7).ende(x) for x in c]
    assert a != [FaecherModell(lagen, 0.9, 0.8, 1.0, seed=8).ende(x) for x in c]
    grund = [FaecherModell(lagen, 0.9, 0.8, 0.0, seed=7).ende(x) for x in c]
    abw = lambda imp: max(abs(FaecherModell(lagen, 0.9, 0.8, imp, seed=7).ende(x) - g) for x, g in zip(c, grund))
    assert 0 < abw(0.5) < abw(1.0) < abw(2.0)                                       # Stärke wirkt wie eingestellt

from buchgeometrie import cover_biegung, praegung_hoehe


def test_cover_spec_dickes_papier_unterscheidet_sich_von_ohne_umschlag():
    d, o = cover_spec("dickes Papier"), cover_spec("ohne Umschlag")
    assert 0.35 <= d["thickness_mm"] <= 0.45
    assert d["overhang_mm"] == pytest.approx(0.9) and 0.5 <= d["overhang_mm"] <= 1.0   # Umschlag steht am Vorderschnitt über
    assert d["flex_mm"] > 0.0 and o["flex_mm"] == 0.0 and o["overhang_mm"] == 0.0       # biegsam; der nackte Block nicht
    assert cover_spec("Graupappe")["flex_mm"] == 0.0 and cover_spec("Leinen")["overhang_mm"] == 0.0


def test_cover_biegung_ecken_und_seed():
    amp = 1.0e-3
    assert cover_biegung(0.0, 0.0, amp, seed=1) == 0.0 or abs(cover_biegung(0.0, 0.0, amp, seed=1)) < 0.2 * amp   # am Rücken fest
    assert cover_biegung(0.5, 0.5, 0.0, seed=1) == 0.0                                                          # ohne Amplitude plan
    werte = [cover_biegung(s, y, amp, seed=4) for s in np.linspace(0, 1, 21) for y in np.linspace(-1, 1, 21)]
    assert max(abs(w) for w in werte) <= 2.4 * amp
    assert cover_biegung(1.0, 1.0, amp, seed=4) == cover_biegung(1.0, 1.0, amp, seed=4)                         # seed-stabil
    ecken = [abs(cover_biegung(1.0, sy, amp, seed=sd)) for sd in range(6) for sy in (-1.0, 1.0)]
    assert max(ecken) > 0.4 * amp                                                                                # Ecken geben nach
    assert 1.0e-3 <= max(ecken) <= 2.4e-3                                                                        # Ecken heben sich 1–2 mm


def test_praegung_hoehe_weiche_kanten():
    bild = np.zeros((40, 40))
    bild[:, 20:] = 1.0                                                  # harte Kante (Motiv schwarz = vertieft)
    h = praegung_hoehe(bild, radius_px=3.0)
    assert h.shape == bild.shape and h.min() >= 0.0 and h.max() <= 1.0
    assert np.abs(np.diff(h, axis=1)).max() < 0.25                       # Kante ist weich gefiltert
    assert h[:, 0].mean() < 0.02 and h[:, -1].mean() > 0.98 and np.all(np.diff(h[20]) >= -1e-9)
    assert np.array_equal(praegung_hoehe(bild, radius_px=0.0), bild)


# ------------------------------------------------------------------ Umblätter-Blatt liegt über der Unterlage
def _stapel(rng, w, lift_faktor):
    """Wie die Szene: lose Blätter (Höhe, Wölbung, Rückzug, abhebende Kante) auf einem festen Block; Profile je Blatt."""
    bow_seite = rng.uniform(0.002, 0.008)
    n = rng.randint(2, 14)
    block = rng.uniform(0.0015, 0.045)
    falz = rng.uniform(0.0, 2.0)
    k = dict(w=w, cover_t=rng.choice((0.0004, 0.002)), gutter=max(0.05, 0.30 - 0.14 * falz),
             broad=min(0.6, 0.35 * falz))
    profile, bow, shift, lift = [], bow_seite, 0.0, 0.0
    for i in range(n):
        lift += rng.uniform(0.0, 0.0007) * lift_faktor
        bow += rng.uniform(0.0004, 0.0015) * rng.uniform(0.7, 1.3)
        shift = max(-0.006, shift - (0.0001 + 0.0013 * rng.random() ** 2) * rng.uniform(0.7, 1.3))
        p = blattprofil(k["cover_t"] + block + (i + 1) * 0.00012, bow, lift=lift, **k)
        profile.append([(x + shift * min(1.0, 4 * u), z + 0.00015 * math.sin(2.2 * u + i) * math.sin(3.1 * u), u)
                        for x, z, u in p])
    return profile, k


def _unterlage_exakt(eigen, gegen):
    def f(x):
        zeilen = eigen if x >= 0 else gegen
        return max([hoehe_bei(p, abs(x)) for p in zeilen if abs(x) <= p[-1][0]] or [0.0])
    return f


def _abstaende(profil, unterlage):
    """Senkrechter Abstand (z - Unterlage) an den Stützpunkten und an fünf Zwischenpunkten je Segment."""
    out = []
    for (x0, z0, _), (x1, z1, _) in zip(profil, profil[1:]):
        for q in range(6):
            t = q / 6
            x, z = x0 + t * (x1 - x0), z0 + t * (z1 - z0)
            out.append((abs(x), z - unterlage(x)))
    return out


def test_umblaetterblatt_liegt_ueber_der_unterlage():
    import random
    from buchgeometrie import stapel_unterlage, umblaetterprofil
    schlecht_ohne = 0
    for seed in range(30):
        rng = random.Random(seed)
        w = rng.choice((0.148, 0.210))
        eigen, k = _stapel(rng, w, rng.choice((0.0, 1.0, 2.0)))
        gegen, _ = _stapel(rng, w, 1.0)
        exakt = _unterlage_exakt(eigen, gegen)
        z0 = hoehe_bei(eigen[-1], 0.0) + 0.0003
        for amount in (0.0, 0.2, 0.35, 0.5, 0.65, 0.8, 1.0):
            roh = _abstaende(umblaetterprofil(w, amount, z0=z0), exakt)
            schlecht_ohne += min(g for _, g in roh) < 0
            prof = umblaetterprofil(w, amount, z0=z0, unterlage=stapel_unterlage(eigen, gegen, 0.0))
            assert abs(bogenlaenge(prof) - w) < 0.001
            for ax, g in _abstaende(prof, exakt):
                assert g >= 0.0003 or ax < 0.002 and g > -1e-9, (seed, amount, ax, g)
    assert schlecht_ohne > 20      # ohne Unterlage durchdringt das Blatt oft: der Test prüft also etwas


# --- Raster-Mathematik für Anordnungen (mm, Grad) ---
from buchgeometrie import (offene_breite, zellgroesse, zellmitte, buch_ursprung, reservierter_fussabdruck,
                           abstand_polygone, platz_frei, anordnung_pruefen, oeffnungs_ursprung)

A5 = dict(seite_w_mm=148, seite_h_mm=210, dicke_mm=10, ueberstand_mm=0)
A4 = dict(seite_w_mm=210, seite_h_mm=297, dicke_mm=10, ueberstand_mm=0)
QUADRAT = dict(seite_w_mm=200, seite_h_mm=200, dicke_mm=6, ueberstand_mm=1.5)


def _fp(buch, position, drehung):
    return reservierter_fussabdruck(position, drehung, buch["seite_w_mm"], buch["seite_h_mm"],
                                    buch["dicke_mm"], buch["ueberstand_mm"])


def _raster_buch(zelle, spalten, reihen, zw, zh, fmt=A5, zustand="zu", zentriert=False):
    mitte = zellmitte(zelle[0], zelle[1], spalten, reihen, zw, zh)
    pos = buch_ursprung(mitte, fmt["seite_w_mm"], zustand, zentriert)
    return dict(fmt, platzierung="raster", zelle=list(zelle), position_mm=list(pos), drehung_grad=0.0,
                zustand=zustand, oeffnung_mm=list(oeffnungs_ursprung(mitte)))


def test_offene_breite():
    assert offene_breite(148, 10, 0) == pytest.approx(306)          # 2 * 148 + 10
    assert offene_breite(200, 6, 1.5) == pytest.approx(409)         # 2 * 201.5 + 6


def test_zellgroesse_richtet_sich_nach_a4():
    zw, zh = zellgroesse([A5, A4], 40)                              # A4 offen 430, hoch 297
    assert zw == pytest.approx(470) and zh == pytest.approx(337)
    zw, zh = zellgroesse([QUADRAT], 10)
    assert zw == pytest.approx(419) and zh == pytest.approx(213)    # Überstand auf beiden Seiten in der Höhe


def test_zellmitte_2x3_symmetrisch_und_reihe0_oben():
    cells = [zellmitte(s, r, 2, 3, 100, 50) for s in range(2) for r in range(3)]
    assert sum(x for x, _ in cells) == pytest.approx(0) and sum(y for _, y in cells) == pytest.approx(0)
    assert zellmitte(0, 0, 2, 3, 100, 50) == pytest.approx((-50, 50))   # links, oben
    assert zellmitte(1, 0, 2, 3, 100, 50) == pytest.approx((50, 50))
    assert zellmitte(1, 2, 2, 3, 100, 50) == pytest.approx((50, -50))   # rechts, unten


def test_buch_ursprung_drei_faelle():
    assert buch_ursprung((10, 20), 148, "offen", False) == (10, 20)
    assert buch_ursprung((10, 20), 148, "offen", True) == (10, 20)       # offen: Rücken immer auf Zellmitte
    assert buch_ursprung((10, 20), 148, "zu", False) == (10, 20)
    assert buch_ursprung((10, 20), 148, "zu", True) == pytest.approx((-64, 20))   # 10 - 148/2


def test_reservierter_fussabdruck_zentriert_auf_dem_ruecken():
    ecken = _fp(A5, (0, 0), 0)
    np.testing.assert_allclose(sorted(ecken), sorted([(-153, -105), (-153, 105), (153, -105), (153, 105)]), atol=1e-9)
    gedreht = _fp(A5, (0, 0), 90)                                   # 90° gegen den Uhrzeigersinn: Breite wird Höhe
    np.testing.assert_allclose(sorted(gedreht), sorted([(-105, -153), (-105, 153), (105, -153), (105, 153)]), atol=1e-9)


def quadrat(x0, y0, s):
    return [(x0, y0), (x0 + s, y0), (x0 + s, y0 + s), (x0, y0 + s)]


def test_abstand_polygone_achsparallel():
    assert abstand_polygone(quadrat(0, 0, 1), quadrat(11, 0, 1)) == pytest.approx(10)
    assert abstand_polygone(quadrat(0, 0, 1), quadrat(11, 11, 1)) == pytest.approx(math.hypot(10, 10))   # Ecke-Ecke


def test_abstand_polygone_beruehrend_und_ueberlappend_ist_null():
    assert abstand_polygone(quadrat(0, 0, 1), quadrat(1, 0, 1)) == 0.0          # Kante an Kante
    assert abstand_polygone(quadrat(0, 0, 1), quadrat(1, 1, 1)) == 0.0          # Ecke an Ecke
    assert abstand_polygone(quadrat(0, 0, 2), quadrat(1, 1, 2)) == 0.0          # überlappend
    assert abstand_polygone(quadrat(0, 0, 4), quadrat(1, 1, 1)) == 0.0          # enthalten


def test_abstand_polygone_um_45_grad_gedreht():
    # Raute um (4, 0.5) mit Halbdiagonale 1: Ecken (3, 0.5), (5, 0.5), (4, -0.5), (4, 1.5).
    # Nächstes Paar: linke Ecke (3, 0.5) zur rechten Kante x = 1 des Quadrats [0,1]²: Abstand 2.
    # Die Ecke (3, 0.5) zu den Ecken (1, 0) und (1, 1) ist weiter (√4.25 ≈ 2.06).
    raute = [(5, 0.5), (4, 1.5), (3, 0.5), (4, -0.5)]
    assert abstand_polygone(quadrat(0, 0, 1), raute) == pytest.approx(2.0)
    assert abstand_polygone(raute, quadrat(0, 0, 1)) == pytest.approx(2.0)


def test_platz_frei_frei_gedreht():
    buecher = [dict(A5, position_mm=[0, 0], drehung_grad=30), dict(A5, position_mm=[0, 0], drehung_grad=30)]
    pos = (400.0, 0.0)
    d = abstand_polygone(_fp(A5, (0, 0), 30), _fp(A5, pos, 30))
    assert d > 0
    assert platz_frei(buecher, 1, pos, 30, d - 0.01) is True
    assert platz_frei(buecher, 1, pos, 30, d + 0.01) is False


def test_nie_ueberlappend():
    import random
    rng = random.Random(20261117)
    formate = [A5, A4, QUADRAT]
    for _ in range(200):
        spalten, reihen = rng.randint(1, 4), rng.randint(1, 3)
        abstand = rng.uniform(0, 60)
        zellen = [(s, r) for s in range(spalten) for r in range(reihen)]
        gewaehlt = rng.sample(zellen, rng.randint(1, len(zellen)))
        fmts = []
        for _ in gewaehlt:
            f = dict(rng.choice(formate), dicke_mm=rng.uniform(2, 20), ueberstand_mm=rng.uniform(0, 3))
            fmts.append(f)
        zw, zh = zellgroesse(fmts, abstand)
        buecher = []
        for (s, r), f in zip(gewaehlt, fmts):
            zustand = rng.choice(["zu", "offen"])
            zentriert = rng.choice([True, False])
            buecher.append(_raster_buch((s, r), spalten, reihen, zw, zh, fmt=f, zustand=zustand, zentriert=zentriert))
        fuss = [_fp(b, b["oeffnung_mm"], 0.0) for b in buecher]
        for i in range(len(fuss)):
            for j in range(i + 1, len(fuss)):
                assert abstand_polygone(fuss[i], fuss[j]) >= abstand - 1e-6
        assert anordnung_pruefen(buecher, spalten, reihen, abstand) == []


def test_anordnung_pruefen_gueltig_leer():
    zw, zh = zellgroesse([A5], 40)
    buecher = [_raster_buch((0, 0), 2, 1, zw, zh), _raster_buch((1, 0), 2, 1, zw, zh)]
    assert anordnung_pruefen(buecher, 2, 1, 40) == []


def test_anordnung_pruefen_doppelte_zelle():
    zw, zh = zellgroesse([A5], 40)
    buecher = [_raster_buch((0, 0), 2, 1, zw, zh), _raster_buch((0, 0), 2, 1, zw, zh)]
    assert any("doppelt" in m for m in anordnung_pruefen(buecher, 2, 1, 40))


def test_anordnung_pruefen_zelle_ausserhalb():
    zw, zh = zellgroesse([A5], 40)
    buecher = [_raster_buch((2, 0), 2, 1, zw, zh)]
    assert any("außerhalb" in m for m in anordnung_pruefen(buecher, 2, 1, 40))


def test_anordnung_pruefen_zu_nah():
    zw, zh = zellgroesse([A5], 40)                                  # Abstand 40 mm, Mindestabstand 50 mm
    buecher = [_raster_buch((0, 0), 2, 1, zw, zh), _raster_buch((1, 0), 2, 1, zw, zh)]
    assert any("zu nah" in m for m in anordnung_pruefen(buecher, 2, 1, 50))


def test_zentriert_mit_oeffnung_mm_ueberlappt_nicht():
    # Der Fall aus dem Review: offen in Zelle 0, zu zentriert in Zelle 1 (A5, Abstand 40).
    zw, zh = zellgroesse([A5], 40)
    buecher = [_raster_buch((0, 0), 2, 1, zw, zh, zustand="offen"),
               _raster_buch((1, 0), 2, 1, zw, zh, zustand="zu", zentriert=True)]
    assert abstand_polygone(_fp(A5, buecher[0]["oeffnung_mm"], 0), _fp(A5, buecher[1]["oeffnung_mm"], 0)) >= 40 - 1e-6
    assert anordnung_pruefen(buecher, 2, 1, 40) == []


def test_zentriert_ohne_oeffnung_mm_meldet_konflikt():
    # Fehlbenutzung: ohne oeffnung_mm zählt die zentrierte Lage des zugeklappten Buchs.
    zw, zh = zellgroesse([A5], 40)
    buecher = [_raster_buch((0, 0), 2, 1, zw, zh, zustand="offen"),
               _raster_buch((1, 0), 2, 1, zw, zh, zustand="zu", zentriert=True)]
    for b in buecher:
        del b["oeffnung_mm"]
    assert any("zu nah" in m for m in anordnung_pruefen(buecher, 2, 1, 40))


def test_platz_frei_nutzt_oeffnung_der_anderen():
    zw, zh = zellgroesse([A5], 40)
    buecher = [_raster_buch((0, 0), 2, 1, zw, zh, zustand="offen"),
               _raster_buch((1, 0), 2, 1, zw, zh, zustand="zu", zentriert=True)]
    zelle1 = oeffnungs_ursprung(zellmitte(1, 0, 2, 1, zw, zh))
    assert platz_frei(buecher, 1, zelle1, 0.0, 40 - 1e-6) is True


# ------------------------------------------------------------------ Klappenbroschur: Mathematik
def test_klappen_breite_standard_ein_drittel():
    assert klappen_breite(210) == pytest.approx(70.0)


def test_klappen_breite_anteil_frei_waehlbar():
    assert klappen_breite(210, anteil=0.6) == pytest.approx(126.0)


def test_klappen_breite_begrenzt_auf_seite_minus_rand():
    # 0,99 × 210 = 207,9 → höchstens 210 − 10 = 200
    assert klappen_breite(210, anteil=0.99) == pytest.approx(200.0)
    assert klappen_breite(100, anteil=1.0, max_rand_mm=10) == pytest.approx(90.0)


def test_klappen_breite_nie_negativ():
    assert klappen_breite(5) == 0.0
    assert klappen_breite(0) == 0.0


def test_knickbar_papier_und_karton_bis_0_6():
    assert knickbar("dickes Papier", 0.45) is True
    assert knickbar("weißer Karton", 1.0) is False  # über 0,6 mm
    assert knickbar("weißer Karton", 0.5) is True
    assert knickbar("Kraftkarton", 0.5) is True
    assert knickbar("schwarzer Karton", 0.5) is True


def test_knickbar_grenzfall_0_6():
    assert knickbar("weißer Karton", 0.6) is True
    assert knickbar("Kraftkarton", 0.6) is True
    assert knickbar("schwarzer Karton", 0.61) is False


def test_nicht_knickbar_graupappe_leinen_unbekannt():
    assert knickbar("Graupappe", 2.0) is False
    assert knickbar("Graupappe", 0.5) is False
    assert knickbar("Leinen", 2.5) is False
    assert knickbar("Leinen", 0.5) is False
    assert knickbar("ohne Umschlag", 0.1) is False


def test_klappen_quelle():
    assert klappen_quelle("dickes Papier", 0.45) == "umschlag"
    assert klappen_quelle("weißer Karton", 0.6) == "umschlag"
    assert klappen_quelle("Graupappe", 2.0) == "lagenblatt"
    assert klappen_quelle("Leinen", 2.5) == "lagenblatt"


def test_klappen_profil_konkrete_punkte():
    p = klappen_profil(70.0, 0.6, nx=24)
    assert p[0] == pytest.approx((0.0, 0.0), abs=1e-9)           # Umschlag am Vorderschnitt
    assert p[-1] == pytest.approx((-70.0, -0.6), abs=1e-9)        # Klappe am Rücken-Ende, Abstand = Stärke
    arc = p[:24]
    assert max(x for x, _ in arc) == pytest.approx(0.3, abs=1e-3)  # Falz: Radius = Stärke / 2 (Mitte)
    assert min(z for _, z in arc) == pytest.approx(-0.6, abs=1e-9)
    assert len(p) == 2 * 24 - 1


def test_klappen_profil_stetig():
    breite, s, nx = 70.0, 0.6, 24
    p = klappen_profil(breite, s, nx=nx)
    schritte = [math.hypot(b[0]-a[0], b[1]-a[1]) for a, b in zip(p, p[1:])]
    erlaubt = max(breite / (nx - 1), math.pi * s / 2 / (nx - 1))
    assert max(schritte) <= erlaubt + 1e-9


def test_klappen_profil_keine_selbstdurchdringung():
    # Umschlag-Innenseite liegt bei z = 0; die Klappe muss immer darunter liegen.
    for s in (0.45, 0.6):
        p = klappen_profil(70.0, s, nx=24)
        klappe = [z for x, z in p if x < -1e-9]
        assert klappe and all(z <= -s + 1e-9 for z in klappe)


# ------------------------------------------------------------------ Step 2: Guards und Korrekturen (CRIT-05, HIGH-10/11/12, MED-13..16, LOW-05)
from buchgeometrie import (blattprofil as _blattprofil, flip_fn, kamera_basis, umblaetterprofil as _umblaetterprofil,   # noqa: E402
                           stapel_unterlage as _stapel_unterlage, hex_zu_linear, filmkurve, cover_biegung_funktion,
                           klappen_huelle, blattdicke_mm, steifigkeit, durchscheinen, praegung_hoehe as _praegung)

_KP = dict(w=0.2, cover_t=0.002, gutter=0.2, broad=0.1)


@pytest.mark.parametrize("sign", [1, -1])
@pytest.mark.parametrize("t_h", [0.001, 0.006, 0.014])
def test_flip_fn_stetig_und_bleibt_auf_der_eigenen_seite(sign, t_h):
    """CRIT-05: kein Sprung am Übergang Falz -> Bogen -> Gerade; die Hälfte bleibt auf ihrer Seite (x·sign ≥ 0)."""
    r_min, v, sc = 0.004, 0.0005, 0.003
    f = flip_fn(sign, t_h, r_min, v)
    for d in (0.0, t_h / 2, t_h):
        r = r_min + t_h - d
        for a in (0.0, v, v + math.pi / 2 * r):
            vor, nach = f(sc + a - 1e-9, d, 0.0, sc), f(sc + a + 1e-9, d, 0.0, sc)
            assert max(abs(vor[i] - nach[i]) for i in range(3)) < 1e-6, (a, vor, nach)
        weg = [f(sc + 0.2 * k / 50, d, 0.0, sc) for k in range(51)]
        assert all(sign * p[0] >= -1e-9 for p in weg)
        assert sign * weg[-1][0] > sign * weg[10][0] > 0                 # läuft nach außen, nicht zurück über die Mitte
        assert weg[-1][2] == pytest.approx(d)                            # flach auf der Höhe der Lage (d = Abstand von der Mitte)


def test_flip_fn_rechts_und_links_spiegeln_sich():
    r, l = flip_fn(1, 0.005, 0.004), flip_fn(-1, 0.005, 0.004)
    for s in (0.0, 0.004, 0.01, 0.02, 0.1):
        p, q = r(s, 0.002, 0.0, 0.003), l(s, 0.002, 0.0, 0.003)
        assert (p[0], p[1], p[2]) == pytest.approx((-q[0], q[1], q[2]))


def test_blattprofil_guards_und_entartung():
    with pytest.raises(ValueError):
        _blattprofil(0.01, 0.0, **{**_KP, "w": 0.0})
    with pytest.raises(ValueError):
        _blattprofil(0.01, 0.0, theta0=0.0, **_KP)
    for bow in (0.0, 0.05, 0.5):                                         # extreme Wölbung: nie IndexError / ZeroDivision
        p = _blattprofil(0.004, bow, **_KP)
        assert len(p) == 97 and all(b[0] >= a[0] - 1e-12 for a, b in zip(p, p[1:]))


def test_blattprofil_gemeinsamer_falzgrund_ohne_stufe():
    """MED-16: zwei verschieden dicke Hälften treffen sich im Falz auf derselben Höhe."""
    flach, dick = 0.0035, 0.012
    gz = _KP["cover_t"] + (flach - _KP["cover_t"]) * _KP["gutter"]
    a, b = _blattprofil(flach, 0.001, gutter_z=gz, **_KP), _blattprofil(dick, 0.001, gutter_z=gz, **_KP)
    assert a[0][1] == pytest.approx(b[0][1]) == pytest.approx(gz)
    assert b[-1][1] > a[-1][1]                                           # die Außenkante liegt weiterhin je Hälfte höher
    ohne = _blattprofil(dick, 0.001, **_KP)[0][1]
    assert ohne > gz + 1e-4                                              # ohne gutter_z: Stufe


def test_umblaetterprofil_hebt_den_falzpunkt_nie():
    """HIGH-10: das Nachheben an Blattkanten fasst den Falzpunkt (i = 0) nicht an."""
    eigen = [[(0.0, 0.004, 0.0), (0.05, 0.0041, 0.2), (0.1, 0.0042, 0.5), (0.1001, 0.002, 0.5), (0.2, 0.002, 1.0)]]
    unterlage = _stapel_unterlage(eigen, [], 0.002)
    prof = _umblaetterprofil(0.2, 0.3, z0=0.0042, unterlage=unterlage)
    roh = _umblaetterprofil(0.2, 0.3, z0=0.0042)
    assert prof[0][0] == 0.0 and prof[0][1] == pytest.approx(0.0042, abs=3e-4)       # bleibt am Bund (weiche Anhebung höchstens 0,2 mm)
    assert len(prof) == len(roh)


def test_kamera_abstand_waechst_mit_grossen_anordnungen():
    """HIGH-11: kein festes 50-m-Limit; ungültige Eingaben melden einen ValueError."""
    ecken = [(x, y, 0.0) for x in (-300.0, 300.0) for y in (-100.0, 100.0)]
    d = kamera_abstand(ecken, (0, 0, 1), (0, 0, 0), brennweite_mm=70, seitenverhaeltnis=1.5, anteil=0.9)
    assert d > 50.0
    sensor, halb = 36.0, 18.0
    assert 300.0 / d * 70 <= 0.9 * halb + 1e-6 and 300.0 / d * 70 >= 0.9 * halb * 0.98       # füllt die Breite genau
    for fehler in (dict(seitenverhaeltnis=0.0), dict(anteil=0.0)):
        kw = dict(brennweite_mm=70, seitenverhaeltnis=1.5, anteil=0.9) | fehler
        with pytest.raises(ValueError):
            kamera_abstand(ecken, (0, 0, 1), (0, 0, 0), **kw)
    with pytest.raises(ValueError):
        kamera_abstand([], (0, 0, 1), (0, 0, 0), brennweite_mm=70, seitenverhaeltnis=1.5, anteil=0.9)


def test_kamera_abstand_hochformat_braucht_sensor_horizontal():
    """CRIT-04 (Host-Seite): kamera_abstand rechnet mit 36 mm über die Breite. Blender muss sensor_fit HORIZONTAL setzen,
    sonst bindet AUTO die 36 mm bei Hochformat an die Höhe und die Kamera sitzt 1/aspect zu nah."""
    ecken = [(x, y, 0.0) for x in (-0.2, 0.2) for y in (-0.1, 0.1)]
    quer = kamera_abstand(ecken, (0, 0, 1), (0, 0, 0), brennweite_mm=200, seitenverhaeltnis=1.0, anteil=0.8)
    hoch = kamera_abstand(ecken, (0, 0, 1), (0, 0, 0), brennweite_mm=200, seitenverhaeltnis=0.8, anteil=0.8)
    assert hoch == pytest.approx(quer)                     # die Breite bindet: gleiche Breite, gleicher Abstand


def test_kamera_basis_zenit_folgt_der_drehung():
    """MED-13: bei Neigung 90 bleibt „oben“ von der Drehung abhängig (kein Sprung gegenüber 89,99°)."""
    for drehung in (0, 30, 75, -120):
        fast = kamera_basis(kamera_richtung(89.99, drehung))
        genau = kamera_basis(kamera_richtung(90.0, drehung), drehung)
        for a, b in zip(fast[1], genau[1]):
            assert a == pytest.approx(b, abs=2e-3)
        assert kamera_basis(kamera_richtung(90.0, drehung))[1] is not None      # Aufruf ohne Drehung bleibt gültig


@pytest.mark.parametrize("kante", [1, 3, 1001, 1499, 4999])
def test_aufloesung_gerade_und_mindestens_zwei(kante):
    for fmt, v in (("3:2", None), ("4:5", None), ("auto", 0.0001), ("auto", 1e6), ("1:1", None)):
        x, y = aufloesung(fmt, kante, v)
        assert x % 2 == 0 and y % 2 == 0 and min(x, y) >= 2


def test_buch_ursprung_beruecksichtigt_den_ueberstand():
    assert buch_ursprung((10, 20), 148, "zu", True, 2.0) == pytest.approx((10 - 75.0, 20))
    assert buch_ursprung((10, 20), 148, "offen", True, 2.0) == (10, 20)
    assert buch_ursprung((10, 20), 148, "hinten", True, 2.0) == pytest.approx((10 + 75.0, 20))
    assert buch_ursprung((10, 20), 148, "hinten", False, 2.0) == (10, 20)
    assert buch_ursprung((10, 20), 148, "umgedreht", True, 2.0) == (10, 20)


def test_faecher_modell_validiert():
    with pytest.raises(ValueError):
        FaecherModell([(0.0, 0.0, 1)], 0.9, 0.8, 1.0, seed=1)
    with pytest.raises(ValueError):
        FaecherModell([(0.0, 0.01, 1)], 0.9, 0.0, 1.0, seed=1)


def test_low05_guards():
    for g in (0, -5, None):
        for fn in (blattdicke_mm, steifigkeit, durchscheinen):
            with pytest.raises(ValueError):
                fn(g)
    for schlecht in ("abc", "#12345", "#1234567", "##123456", 5):
        with pytest.raises(ValueError):
            hex_zu_linear(schlecht)
    assert hex_zu_linear("#ffffff") == pytest.approx((1.0, 1.0, 1.0))
    with pytest.raises(ValueError):
        filmkurve([0.5], 1.0, 0.01, 1.0, 0.1)
    from buchgeometrie import druckausgleich
    assert np.allclose(druckausgleich(np.full((2, 2, 3), 0.3), (0.8, 0.8, 0.8), -1.0), 0.3)       # negative Stärke = 0 = Identität


def test_cover_biegung_funktion_gleich_cover_biegung():
    f = cover_biegung_funktion(0.001, 42)
    for s, y in ((0.0, -1.0), (0.3, 0.2), (1.0, 1.0), (0.7, -0.6)):
        assert f(s, y) == cover_biegung(s, y, 0.001, 42)
    assert cover_biegung_funktion(0.0, 1)(0.5, 0.5) == 0.0


def test_klappen_huelle_haelt_die_steigungsgrenze():
    xs, ys = [0.0, 0.002, 0.004, 0.006], [0.0, 0.002, 0.004]
    z = klappen_huelle(lambda x, y: 0.01 if (x, y) == (0.002, 0.002) else 0.0, 0.0, xs, ys, steigung=0.5)
    for j in range(3):
        for i in range(4):
            for j2 in range(3):
                for i2 in range(4):
                    assert z[j][i] >= z[j2][i2] - 0.5 * (abs(xs[i] - xs[i2]) + abs(ys[j] - ys[j2])) - 1e-12


def test_praegung_hoehe_nahe_am_exakten_gauss():
    rng = np.random.RandomState(3)
    bild = (rng.rand(120, 160) > 0.6).astype(float)
    bild[40:80, 40:100] = 0.0
    sig = 3.0
    r = int(math.ceil(3 * sig))
    x = np.arange(-r, r + 1)
    k = np.exp(-0.5 * (x / sig) ** 2)
    k /= k.sum()
    ref = bild
    for achse in (0, 1):
        pad = [(0, 0), (0, 0)]
        pad[achse] = (r, r)
        ref = np.apply_along_axis(lambda v: np.convolve(v, k, mode="valid"), achse, np.pad(ref, pad, mode="edge"))
    assert np.abs(_praegung(bild, sig) - ref).mean() < 0.005
    assert np.array_equal(_praegung(bild, 0.0), bild)


@pytest.mark.parametrize("bow_mm", [1.0, 5.0])
def test_woelbung_in_mm_ist_hoechster_hub_des_obersten_blatts(bow_mm):
    """Finding 12: „Wölbung 1 mm“ hob das oberste Blatt um ~10 mm, weil jedes lose Blatt absolute 0,4–1,5 mm Bauch
    dazulegte. Gemessen wird der höchste Punkt des sichtbaren Blatts über seiner Ruhehöhe, über Seeds, Blockanteile
    und Lockerheit."""
    import random
    from buchgeometrie import lose_blaetter
    bow, cover_t, sheet_t = bow_mm / 1000, 0.002, 0.00012
    for seed in range(8):
        for share in (0.1, 0.5, 0.95):
            for loose in (1.0, 2.0):
                n = round(3 + 11 * share)
                h_block = cover_t + 0.012 * share - n * sheet_t
                block_bow, blaetter = lose_blaetter(bow, loose, share, n, h_block, sheet_t, random.Random(seed))
                h, b, _ = blaetter[-1]
                hub = max(z for _, z, _ in blattprofil(h, b, w=0.148, cover_t=cover_t, gutter=0.16, broad=0.35)) - h
                assert 0.6 * bow <= hub <= 1.4 * bow, (seed, share, loose, hub)
                woelbungen = [block_bow] + [bk for _, bk, _ in blaetter]
                assert woelbungen == sorted(woelbungen)          # nach oben nie flacher: kein Durchdringen


def test_ohne_woelbung_liegen_die_blaetter_flach():
    import random
    from buchgeometrie import lose_blaetter
    block_bow, blaetter = lose_blaetter(0.0, 2.0, 0.5, 8, 0.006, 0.00012, random.Random(1))
    assert block_bow == 0.0 and all(bk == 0.0 for _, bk, _ in blaetter)
