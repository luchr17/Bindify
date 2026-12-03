"""buchgeometrie.klappen_huelle: Höhe der Klappe über Seiten (ohne Blender)."""
import pytest

from buchgeometrie import KLAPPE_ABSTAND, KLAPPE_ANLIEGEN, klappen_huelle

BODEN = 0.002


def _stufe(x, y):
    """Stapel von 0,5 mm Dicke bis x = 0,10 m, dahinter nur der Deckel."""
    return BODEN + 0.0005 if x <= 0.10 else BODEN


XS = [0.05 + 0.0004 * i for i in range(160)]
YS = [-0.1 + 0.2 * j / 6 for j in range(7)]


def test_klappe_liegt_ueber_stapel_und_auf_deckel():
    z = klappen_huelle(_stufe, BODEN, XS, YS)
    for zeile in z:
        for x, h in zip(XS, zeile):
            assert h >= _stufe(x, 0) + min(KLAPPE_ABSTAND, KLAPPE_ANLIEGEN) - 1e-12
            if x <= 0.10:
                assert h >= BODEN + 0.0005 + KLAPPE_ABSTAND - 1e-12      # 0,2 mm Luft + Reserve über den Seiten
            if x > 0.103:
                assert h == pytest.approx(BODEN + KLAPPE_ANLIEGEN)       # auf dem Deckel dicht an


def test_stufe_wird_flach_ueberbrueckt():
    z = klappen_huelle(_stufe, BODEN, XS, YS)[3]
    for a, b, h0, h1 in zip(XS, XS[1:], z, z[1:]):
        assert abs(h1 - h0) <= 0.5 * (b - a) + 1e-12             # höchstens Steigung 0,5, kein Knick an der Blattkante


def test_stapelkante_zwischen_zeilen_schneidet_nicht():
    """Die Kante liegt je Zeile woanders (Streuung der Blätter): die Hülle folgt der höchsten Nachbarzeile."""
    def schief(x, y):
        return BODEN + 0.0005 if x <= 0.10 + 0.0004 * (y > 0) else BODEN
    z = klappen_huelle(schief, BODEN, XS, YS)
    for j, y in enumerate(YS):
        for x, h in zip(XS, z[j]):
            assert h >= schief(x, y) + KLAPPE_ABSTAND * (schief(x, y) > BODEN) - 1e-12
