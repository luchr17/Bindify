"""Reine Mathematik für Bindify (ohne bpy): Blattprofile, Kamera, Bildformat, Tonkurve.

Wird von bindify (Host) und blender_szene.py (in Blender) importiert.
"""
import functools
import math
import re


def _steigung(t, theta0, broad):
    """Steigungswinkel im Abstand t (in Radien) vom Falz: enger Knick + weite Krümmung."""
    return theta0 * ((1.0 - broad) * math.exp(-t) + broad * math.exp(-t / 5.0))


@functools.lru_cache(maxsize=None)
def _hub_je_radius(theta0, broad):
    """Höhengewinn je Radius (numerisch): daraus folgt der Radius für eine Zielhöhe."""
    return sum(math.sin(_steigung((i + 0.5) * 0.01, theta0, broad)) * 0.01 for i in range(6000))


def _zwischenwert(laenge, k, ziel):
    """Index k mit laenge[k] <= ziel <= laenge[k + 1] (ab Start k) und Anteil f dazwischen; läuft nie über das Ende hinaus
    und teilt nie durch 0 (entartete Kurve: f = 0)."""
    while k + 1 < len(laenge) - 1 and laenge[k + 1] < ziel:
        k += 1
    nenner = laenge[k + 1] - laenge[k]
    return k, (min(1.0, max(0.0, (ziel - laenge[k]) / nenner)) if nenner > 0 else 0.0)


def blattprofil(h, bow, *, w, cover_t, gutter, broad, theta0=0.95, lift=0.0, nx=96, gutter_z=None):
    """Querschnitt eines Blatts, das in Höhe h im Stapel liegt.

    Das Blatt verlässt den Falz steil (theta0), legt sich flach und trägt dahinter
    einen Bauch der Höhe bow. Die Kurve wird auf die Bogenlänge w zugeschnitten:
    stärker gewölbte Blätter enden außen früher. lift hebt die Außenkante ab (u³).
    gutter_z: gemeinsame Höhe des Falzgrunds beider Buchhälften (der Falzgrund liegt nie höher als sie): beide Hälften
    treffen sich im Falz ohne senkrechte Stufe, auch wenn sie verschieden dick sind.
    Liefert Liste (x, z, u) mit u = Bogenlänge / w.
    """
    if w <= 0 or theta0 <= 0 or nx < 1:
        raise ValueError("blattprofil: Breite, Steigungswinkel und Stützstellen müssen positiv sein.")
    paper = h - cover_t  # Papierhöhe über dem Buchdeckel
    z_falz = cover_t + paper * gutter
    if gutter_z is not None:
        z_falz = min(z_falz, gutter_z)
    r = max((h - z_falz) / _hub_je_radius(theta0, broad), 0.0002)
    m = 500
    x, z, s_prev = 0.0, z_falz, 0.0
    curve = [(x, z)]
    for i in range(1, m + 1):
        s = 1.1 * w * (i / m) ** 2  # zum Falz hin feiner unterteilt
        theta = _steigung(0.5 * (s + s_prev) / r, theta0, broad)
        x += math.cos(theta) * (s - s_prev)
        z += math.sin(theta) * (s - s_prev)
        s_prev = s
        t = x / w
        curve.append((x, z + bow * (t / 0.3) * math.exp(1.0 - t / 0.3)))  # Bauch bei 30 %
    length = [0.0]
    for (x0, z0), (x1, z1) in zip(curve, curve[1:]):
        length.append(length[-1] + math.hypot(x1 - x0, z1 - z0))
    out, k = [], 0
    for i in range(nx + 1):
        target = w * (i / nx) ** 2
        k, f = _zwischenwert(length, k, target)
        u = target / w
        out.append((curve[k][0] + f * (curve[k + 1][0] - curve[k][0]),
                    curve[k][1] + f * (curve[k + 1][1] - curve[k][1]) + lift * u ** 3, u))
    return out


def lose_blaetter(bow, loose, share, n_loose, h_block, sheet_t, rng):
    """Staffel der lose aufliegenden Einzelblätter einer Buchhälfte (oberstes Blatt zuletzt).

    Von unten nach oben wölbt sich jedes Blatt etwas stärker und zieht sich außen etwas weiter zurück; dadurch liegen
    die Blattkanten von oben sichtbar gestaffelt übereinander. Die dickere Hälfte (share = Blockanteil) wölbt sich
    stärker, jede Hälfte streut für sich. rng: Zufallsquelle der Szene (Anzahl und Reihenfolge der Aufrufe bleiben fest,
    sonst verschiebt sich die übrige Zufallsfolge). Liefert (Wölbung des festen Blocks, [(h, bow, shift), ...]).

    bow ist der höchste Hub des obersten Blatts (in m, ±30 % Streuung je Hälfte): „Wölbung 1 mm“ hebt die Seite um
    ~1 mm. Früher legte jedes lose Blatt absolute 0,4–1,5 mm Bauch dazu; das oberste Blatt stand dann bei jeder
    Einstellung ~9 mm höher als eingestellt. Jetzt verteilt die Lockerheit nur einen Anteil von bow über die Staffel.
    """
    top_bow = bow * (0.8 + 0.4 * share) * rng.uniform(0.9, 1.1)     # oberstes Blatt: 0,72–1,32 × bow
    side_loose = loose * (0.6 + 0.8 * share) * rng.uniform(0.7, 1.3)
    stufen, shift, out = [], 0.0, []
    for k in range(n_loose):
        stufen.append(rng.uniform(0.4, 1.5))                          # Gewicht der Wölbungsstufe dieses Blatts
        shift -= (0.0001 + 0.0013 * rng.random() ** 2) * side_loose  # unregelmäßige Stufen
        out.append((h_block + (k + 1) * sheet_t, shift))
    staffel = top_bow * min(0.6, 0.3 * side_loose)                    # Wölbungsunterschied Block → oberstes Blatt
    block_bow, summe, b, res = top_bow - staffel, sum(stufen), top_bow - staffel, []
    # Gesamte Staffelung begrenzen, sonst verschwindet der Satzspiegel im Bund
    squeeze = min(1.0, 0.006 * loose / max(-shift, 1e-9))
    for (h, sh), st in zip(out, stufen):
        b += staffel * st / summe
        res.append((h, b, sh * squeeze))
    return block_bow, res


def hoehe_bei(profil, x):
    """z über x, linear interpoliert; außerhalb des Profils klemmt der Randwert."""
    if x <= profil[0][0]:
        return profil[0][1]
    for (x0, z0, _), (x1, z1, _) in zip(profil, profil[1:]):
        if x <= x1:
            return z0 if x1 == x0 else z0 + (z1 - z0) * (x - x0) / (x1 - x0)
    return profil[-1][1]


# ------------------------------------------------------------------ Bildformat & Kamera
FORMATE = {"3:2": 3 / 2, "4:5": 4 / 5, "1:1": 1.0, "16:9": 16 / 9}
AUTO = "auto"                       # Bildformat „Auto“: Verhältnis des aufgeschlagenen Buchs (nur Repro, Bögen)
AUTO_RUECKFALL = FORMATE["3:2"]     # überall, wo Auto nichts berechnen kann (Haptisch, Stehend, Anordnung, Einband)
FORMAT_WERTE = (AUTO,) + tuple(FORMATE)   # Auswahl in der Oberfläche
# (Neigung, Drehung) in Grad
KAMERA_PRESETS = {"Frontal": (55, 0), "Dreiviertel links": (50, -25), "Dreiviertel rechts": (50, 25),
                  "Flach über Vorderschnitt": (22, 75), "Senkrecht": (90, 0)}


def bogen_gesamt(seiten):
    """Bögen im Buch: 1 Bogen = gefalztes Blatt = 2 Blätter = 4 Seiten."""
    return max(1, math.ceil(seiten / 4))


def lagen_groessen(seiten, bogen_pro_lage):
    """Bögen je Lage, gleichmäßig verteilt (keine Mini-Schlusslage). Summe = Bögen gesamt."""
    b = bogen_gesamt(seiten)
    n = math.ceil(b / max(1, bogen_pro_lage))
    return [(i + 1) * b // n - i * b // n for i in range(n)]


def blattdicke(dicke, seiten):
    """Dicke eines Blattes (= 2 Seiten) bei gegebener Buchdicke."""
    return dicke / (2 * bogen_gesamt(seiten))


def lagen_layout(dicke, seiten, bogen_pro_lage):
    """(d0, d1, Bögen) je Lage entlang der Dicke; lückenlos von 0 bis dicke."""
    bogen = dicke / bogen_gesamt(seiten)
    out, d = [], 0.0
    for nb in lagen_groessen(seiten, bogen_pro_lage):
        out.append((d, d + nb * bogen, nb))
        d += nb * bogen
    out[-1] = (out[-1][0], dicke, out[-1][2])
    return out


def seitenverhaeltnis(text):
    """Breite/Höhe aus "3:2", "297x210", "1080×1350" oder "2,35:1". Erlaubt 1:10 bis 10:1, sonst ValueError."""
    if text in FORMATE:
        return FORMATE[text]
    if str(text).strip().lower() == AUTO:
        return AUTO_RUECKFALL      # ohne Buchmaße nicht berechenbar; wer sie hat, nimmt auto_verhaeltnis
    teile = re.split(r"\s*[:x×X/]\s*", str(text).strip().replace(",", "."))
    try:
        b, h = (float(t) for t in teile)
    except ValueError:
        raise ValueError(f"Format „{text}“: bitte als Breite:Höhe angeben, z. B. 3:2 oder 297x210") from None
    if b <= 0 or h <= 0 or not 0.1 <= b / h <= 10:
        raise ValueError(f"Format „{text}“: Seitenverhältnis muss zwischen 1:10 und 10:1 liegen")
    return b / h


def ist_auto(text):
    return str(text).strip().lower() == AUTO


def auto_verhaeltnis(seite_b_mm, seite_h_mm, ueberstand_mm=0.0, anteil=1.0):
    """Breite/Höhe des Bildes im Format „Auto“ (Repro, aufgeschlagenes Buch): Das Buch (zwei Seiten plus Überstand
    beidseits, so hoch wie eine Seite plus Überstand oben und unten; dieselben Größen wie K.XEXT = W + OVERHANG und
    K.D + 2·OVERHANG in blender_szene.py) füllt ``anteil`` der Bildbreite, und der Rand ist oben, unten, links
    und rechts gleich breit. anteil = 1: das reine Buchverhältnis."""
    buch_b = 2 * (seite_b_mm + ueberstand_mm)
    buch_h = seite_h_mm + 2 * ueberstand_mm
    bild_b = buch_b / anteil
    rand = (bild_b - buch_b) / 2
    return bild_b / (buch_h + 2 * rand)


def breitenanteil(format_name, buchgroesse_pct, seite_b_mm, seite_h_mm, ueberstand_mm=0.0):
    """Anteil der Bildbreite, den das aufgeschlagene Buch im Repro-Look füllt (0..1). Die Buchgröße gilt für die Seite,
    an der das Buch zuerst anstößt (100 %: es berührt den Rand). Begrenzt bei einem festen Format die Höhe, füllt das
    Buch ``buchgroesse_pct`` der Bildhöhe und weniger der Breite."""
    soll = buchgroesse_pct / 100.0
    if ist_auto(format_name):
        return soll
    f = seitenverhaeltnis(format_name)
    buch = auto_verhaeltnis(seite_b_mm, seite_h_mm, ueberstand_mm)     # reines Buchverhältnis
    return min(soll, buch / f * soll)    # frame_w = max(Breite, Höhe·f)·margin


def aufloesung(format_name, lange_kante, auto_verhaeltnis=None):
    """(res_x, res_y): längere Kante = lange_kante, beide gerade. format_name: Vorgabe oder freies Verhältnis;
    „auto“ nimmt ``auto_verhaeltnis`` (Breite/Höhe des Buchs), ohne dieses 3:2."""
    f = min(10.0, max(0.1, auto_verhaeltnis)) if ist_auto(format_name) and auto_verhaeltnis else seitenverhaeltnis(format_name)
    lange_kante = max(2, int(round(lange_kante / 2)) * 2)         # beide Kanten gerade und mindestens 2
    kurz = max(2, int(round(lange_kante / max(f, 1 / f) / 2)) * 2)
    return (lange_kante, kurz) if f >= 1 else (kurz, lange_kante)


def kamera_richtung(neigung_grad, drehung_grad):
    """Einheitsvektor vom Ziel zur Kamera. Neigung 90 = senkrecht, Drehung 0 = vor der -Y-Kante."""
    e, a = math.radians(neigung_grad), math.radians(drehung_grad)
    return (math.cos(e) * math.sin(a), -math.cos(e) * math.cos(a), math.sin(e))


def _norm(v):
    n = math.sqrt(sum(c * c for c in v))
    return tuple(c / n for c in v)


def _kreuz(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def kamera_basis(richtung, drehung_grad=None):
    """(rechts, hoch) der Kamera, die entlang -richtung blickt. Bild oben = Welt-Z, so weit möglich;
    bei senkrechtem Blick zeigt oben von der Kamera weg (Drehung 0: +Y). drehung_grad: Drehung der Kamera; sie bestimmt
    „oben“ im Zenit (Neigung 90), damit das Bild dort nicht gegenüber 89,99° springt."""
    d = _norm(richtung)
    hoch = (-d[0] * d[2], -d[1] * d[2], 1.0 - d[2] * d[2])
    if sum(c * c for c in hoch) < 1e-9:
        if drehung_grad is not None:
            a = math.radians(drehung_grad)
            hoch = (-math.sin(a), math.cos(a), 0.0)
        else:
            hoch = (-d[0], -d[1], 0.0) if abs(d[0]) + abs(d[1]) > 1e-9 else (0.0, 1.0, 0.0)
    hoch = _norm(hoch)
    return _kreuz(hoch, d), hoch


def kamera_abstand(ecken, richtung, ziel, *, brennweite_mm, sensor_mm=36.0, seitenverhaeltnis, anteil, drehung_grad=None,
                   roll_grad=0.0):
    """Kleinster Abstand, bei dem alle Ecken höchstens `anteil` von Bildbreite und -höhe belegen (anteil 1: die Ecken
    berühren den Rand). sensor_mm ist die Sensorbreite: Die Kamera muss sie auf die Bildbreite binden (sensor_fit
    HORIZONTAL). roll_grad: Drehung der Kamera um ihre Blickachse (wie in blender_szene: lokale Achsen um +roll)."""
    if seitenverhaeltnis <= 0 or anteil <= 0 or brennweite_mm <= 0 or sensor_mm <= 0:
        raise ValueError("kamera_abstand: Seitenverhältnis, Anteil, Brennweite und Sensor müssen positiv sein.")
    if not ecken:
        raise ValueError("kamera_abstand: keine Ecken, die ins Bild passen müssten.")
    d = _norm(richtung)
    rechts, hoch = kamera_basis(d, drehung_grad)
    rel = [tuple(e[i] - ziel[i] for i in range(3)) for e in ecken]
    halb_x = 0.5 * sensor_mm
    halb_y = halb_x / seitenverhaeltnis
    c, s = math.cos(math.radians(roll_grad)), math.sin(math.radians(roll_grad))

    def passt(dist):
        for p in rel:
            tiefe = dist - sum(p[i] * d[i] for i in range(3))
            if tiefe <= 0.01:
                return False
            x = sum(p[i] * rechts[i] for i in range(3)) / tiefe * brennweite_mm
            y = sum(p[i] * hoch[i] for i in range(3)) / tiefe * brennweite_mm
            px, py = x * c + y * s, -x * s + y * c
            if abs(px) > anteil * halb_x or abs(py) > anteil * halb_y:
                return False
        return True

    lo, hi = 0.05, 50.0
    while not passt(hi) and hi < 1e4:        # große Anordnungen brauchen mehr als 50 m
        lo, hi = hi, hi * 2.0
    for _ in range(40):
        mid = 0.5 * (lo + hi)
        lo, hi = (lo, mid) if passt(mid) else (mid, hi)
    return hi


# ------------------------------------------------------------------ Tonwerte
# ------------------------------------------------------------------ Umblättern
def _glatt(t):
    t = min(1.0, max(0.0, t))
    return t * t * (3 - 2 * t)


def _umblatt_roh(w, aufstellung, z0, n, laenge):
    """Punkte (x, z) eines Blatts im Umblättern, n Schritte entlang der Bogenlänge `laenge` (Form bezogen auf w)."""
    phi0 = math.radians(35 + 75 * aufstellung)  # Winkel am Blattfuß
    phi1 = phi0 - math.radians(10 + 45 * (1 - aufstellung))  # Spitze neigt sich zurück
    x, z, ds = 0.0, z0, laenge / n
    out = [(x, z)]
    for i in range(n):
        t = (i + 0.5) * ds / w
        fuss = min(1.0, t / 0.08)  # tritt flacher aus dem Falz
        phi = (0.6 + 0.4 * _glatt(fuss)) * phi0 + (phi1 - phi0) * _glatt(t)
        x += math.cos(phi) * ds
        z += math.sin(phi) * ds
        out.append((x, z))
    return out


def stapel_unterlage(eigen, gegen, boden):
    """Höhe der obersten Fläche über x (signiert) für das Umblätter-Blatt: x >= 0 über der Ursprungshälfte
    (Profile `eigen`), x < 0 über der Gegenhälfte (`gegen`). Je Profil (x, z, u), x aufsteigend. Ergebnis: höchstes
    Profil, das an dieser Stelle noch liegt, sonst `boden` (Buchdeckel)."""
    import bisect
    seiten = [[([q[0] for q in p], p) for p in profile] for profile in (eigen, gegen)]

    def hoehe(x):
        ax, best = abs(x), boden
        for xs, p in seiten[0 if x >= 0 else 1]:
            if ax <= xs[-1]:
                i = min(max(bisect.bisect_right(xs, ax), 1), len(xs) - 1)
                x0, x1 = xs[i - 1], xs[i]
                z = p[i - 1][1] if x1 == x0 else p[i - 1][1] + (p[i][1] - p[i - 1][1]) * (ax - x0) / (x1 - x0)
                best = max(best, z)
        return best
    return hoehe


def umblaetterprofil(w, aufstellung, *, z0, nx=96, unterlage=None, abstand=0.0004, falz=0.0015):
    """Querschnitt (x, z, u) eines Blatts mitten im Umblättern, x ≥ 0 zur Ursprungsseite hin.

    aufstellung 0..1; ab ~0,6 kippt das Blatt über den Falz (x wird negativ).
    unterlage (x -> Höhe der Seite darunter, signiert, siehe stapel_unterlage): das Blatt schmiegt sich an die Seiten an,
    wo es von selbst darunter läge, und liegt überall mindestens `abstand` darüber; am Falz (|x| < `falz`)
    läuft der Abstand auf null zusammen. Die Bogenlänge bleibt w, die Spitze endet dafür früher.
    """
    if unterlage is None:
        raw = _umblatt_roh(w, aufstellung, z0, nx, w)
        return [(x, z, i / nx) for i, (x, z) in enumerate(raw)]
    m = 16 * nx
    pts = _umblatt_roh(w, aufstellung, z0, m, 1.2 * w)    # etwas länger: Material, das nach dem Anheben fehlt
    glatt = 0.0005                                         # weiche Kante des Anhebens (kein Knick)
    hoch = []
    for x, z in pts:
        soll = unterlage(x) + abstand * _glatt(abs(x) / falz)
        hoch.append((x, 0.5 * (z + soll + math.sqrt((z - soll) ** 2 + glatt ** 2))))
    for i in range(1, len(hoch)):        # an Stufen der Unterlage (Blattkanten) sinkt das Blatt höchstens mit Steigung 0,5
        hoch[i] = (hoch[i][0], max(hoch[i][1], hoch[i - 1][1] - 0.5 * abs(hoch[i][0] - hoch[i - 1][0])))
    laenge = [0.0]
    for (x0, z0_), (x1, z1) in zip(hoch, hoch[1:]):
        laenge.append(laenge[-1] + math.hypot(x1 - x0, z1 - z0_))
    out, k = [], 0
    for i in range(nx + 1):
        u = (i / nx) ** 2                                  # zum Falz hin feiner unterteilt
        k, f = _zwischenwert(laenge, k, u * w)
        out.append((hoch[k][0] + f * (hoch[k + 1][0] - hoch[k][0]), hoch[k][1] + f * (hoch[k + 1][1] - hoch[k][1]), u))
    # Die groben Netzsegmente schneiden Ecken der Unterlage (Blattkanten): dort die Endpunkte nachheben
    for _ in range(8):
        fertig = True
        for i in range(nx):
            (x0, z0_, _), (x1, z1, _) = out[i], out[i + 1]
            fehl = 0.0
            for q in range(1, 12):
                x, z = x0 + (x1 - x0) * q / 12, z0_ + (z1 - z0_) * q / 12
                fehl = max(fehl, unterlage(x) + 0.8 * abstand * _glatt(abs(x) / falz) - z)
            if fehl > 0.0:
                fertig = False
                if i > 0:                                  # der Falzpunkt (i = 0) bleibt unten: sonst löst sich das Blatt vom Bund
                    out[i] = (x0, z0_ + fehl, out[i][2])
                out[i + 1] = (x1, z1 + fehl, out[i + 1][2])
        if fertig:
            break
    return out


def kugel_zu_welt(azimut_grad, hoehe_grad, abstand, ziel=(0.0, 0.0, 0.0)):
    """Punkt auf der Kugel um `ziel`. Azimut 0 = vor der Rückenseite (-Y), positiv im Uhrzeigersinn von oben."""
    r = kamera_richtung(hoehe_grad, azimut_grad)
    return tuple(ziel[i] + abstand * r[i] for i in range(3))


def welt_zu_kugel(p, ziel=(0.0, 0.0, 0.0)):
    """Umkehrung von kugel_zu_welt: (Azimut -180..180, Höhe, Abstand)."""
    dx, dy, dz = (p[i] - ziel[i] for i in range(3))
    abstand = math.sqrt(dx * dx + dy * dy + dz * dz)
    if abstand == 0.0:
        return 0.0, 0.0, 0.0
    return (math.degrees(math.atan2(dx, -dy)), math.degrees(math.asin(max(-1.0, min(1.0, dz / abstand)))), abstand)


def grundriss_zu_canvas(x, y, *, mitte_px, px_pro_m):
    """Welt (x, y) -> Canvas-Pixel; Welt-Y zeigt auf dem Bildschirm nach oben."""
    return mitte_px[0] + x * px_pro_m, mitte_px[1] - y * px_pro_m


def canvas_zu_grundriss(cx, cy, *, mitte_px, px_pro_m):
    return (cx - mitte_px[0]) / px_pro_m, (mitte_px[1] - cy) / px_pro_m


def begrenzen(azimut, hoehe, abstand, *, hoehe_min=5.0, hoehe_max=85.0, abstand_min, abstand_max):
    """Azimut auf -180..180, Höhe und Abstand in ihre Grenzen."""
    az = (azimut + 180.0) % 360.0 - 180.0
    return az, min(hoehe_max, max(hoehe_min, hoehe)), min(abstand_max, max(abstand_min, abstand))


# ------------------------------------------------------------------ Papier
# Papierton als lineares RGB; "weiß" ist der bisherige Wert (Repro und Haptisch bleiben unverändert).
PAPIERTOENE = {
    "hochweiß": (0.90, 0.92, 0.95),     # kühl, optisch aufgehellt
    "weiß": (0.86, 0.855, 0.83),
    "naturweiß": (0.8708, 0.8512, 0.8144),    # leicht warm: L* 94, a* 0, b* +2,5
    "creme": (0.8775, 0.8169, 0.7207),        # warm: L* 92,7, a* +0,4, b* +7 (Mitte zwischen früher chamois und creme)
}
PAPIERTON_STANDARD = "weiß"
PAPIER_ALIASE = {"chamois": "creme"}      # alter Name (gespeicherte Werte, Kommandozeile) -> creme
# (Rauheit, Specular). Gemessen (Repro, weiß, Druckschwarz 0-255, Innenseiten): matt 27, glänzend 37.
# „seidenmatt“ (0,50 / 0,40) entfiel: es wirkte nur milchig, ohne erkennbaren Seidenglanz; gespeicherte Werte werden matt.
OBERFLAECHEN = {
    "matt": (0.72, 0.25),
    "glänzend": (0.30, 0.60),
}
OBERFLAECHE_ALIASE = {"seidenmatt": "matt"}    # entfallene Oberfläche (gespeicherte Werte, Kommandozeile) -> matt
OBERFLAECHE_STANDARD = "matt"
GRAMMATUR_MIN, GRAMMATUR_MAX, GRAMMATUR_STANDARD = 60, 200, 110
VOLUMEN = 12.0 / 11.0                     # Volumen ca. 1,1: 110 g/m² ergeben genau die bisherigen 0,12 mm je Blatt


def _grammatur_pruefen(grammatur):
    if not grammatur or grammatur <= 0:
        raise ValueError(f"Grammatur {grammatur} g/m²: muss größer als 0 sein.")
    return grammatur


def blattdicke_mm(grammatur):
    """Blattdicke in mm aus der Grammatur (g/m²): Grammatur × Volumen / 1000."""
    return _grammatur_pruefen(grammatur) * 12.0 / 11.0 / 1000.0


def buchdicke_mm(seiten, grammatur):
    """Automatische Buchdicke: Blätter (= Seiten / 2) × Blattdicke, mindestens 3 mm."""
    return max(3.0, seiten / 2 * blattdicke_mm(grammatur))


def steifigkeit(grammatur):
    """Faktor auf Wölbung und Auffächer-Streuung: dickes Papier ist steifer (< 1), dünnes weicher (> 1)."""
    return min(2.0, max(0.4, GRAMMATUR_STANDARD / _grammatur_pruefen(grammatur)))


def durchscheinen(grammatur):
    """Faktor auf das Durchscheinen: dünnes Papier scheint stärker durch."""
    return min(2.0, max(0.4, (GRAMMATUR_STANDARD / _grammatur_pruefen(grammatur)) ** 1.5))


# ------------------------------------------------------------------ Cover
# dicke: Standardstärke in mm; farbe: lineares RGB (None = Materialfarbe aus dem Papierton bzw. grau);
# motiv: Standardmotiv; Graupappe, 2 mm, gelasert = bisheriges Aussehen.
COVER_MATERIALIEN = {
    "ohne Umschlag": dict(dicke=None, farbe=None, motiv="gedruckt"),      # nackter Block: äußeres Blatt
    "dickes Papier": dict(dicke=0.45, farbe=None, motiv="gedruckt", ueberstand=0.9, flex=1.0),   # Broschur 250–350 g
    "Graupappe": dict(dicke=2.0, farbe=None, motiv="gelasert"),
    "weißer Karton": dict(dicke=1.0, farbe=(0.80, 0.80, 0.78), motiv="gedruckt"),
    "Kraftkarton": dict(dicke=1.0, farbe=(0.40, 0.27, 0.15), motiv="gelasert"),
    "schwarzer Karton": dict(dicke=1.0, farbe=(0.025, 0.025, 0.025), motiv="geprägt"),
    "Leinen": dict(dicke=2.5, farbe=(0.10, 0.14, 0.20), motiv="geprägt"),
}
COVER_MATERIAL_STANDARD = "Graupappe"
COVER_MOTIVE = ("gelasert", "gedruckt", "geprägt")
# Gedrucktes Motiv: Anteil Weiß, der der Druckfarbe beigemischt wird (linear): Schwarz bleibt minimal aufgehellt. Gemessen
# (Repro, 55°, dickes Papier, Schwarz 0-255): 0,035 + glänzend 109; 0,006 + glänzend 100; 0,035 + seidenmatt 53; 0,006 + seidenmatt 27
# (Innenseiten ~24). Der Glanz (blender_szene.cover_stoff) war die Hauptursache, die Aufhellung die zweite.
COVER_DRUCK_SCHWARZ_LIFT = 0.006
# Glanz heller, bedruckbarer Cover (dickes Papier, weißer Karton) als (Roughness, Specular IOR Level): glänzender spiegelt
# das Studiolicht im Druckschwarz. Gemessen (Repro, 55°, weißer Karton, Schwarz 0-255): 0,45 / 0,35 (bisher) 54 = milchig;
# 0,55 / 0,2 27; 0,58 / 0,17 20; 0,6 / 0,15 15 (Innenseiten ~24).
COVER_DRUCK_GLANZ = (0.58, 0.17)
COVER_DICKE_MIN, COVER_DICKE_MAX = 0.3, 4.0
GRAUTOENE = {"hell": 1.3, "mittel": 1.0, "dunkel": 0.7}                  # Faktor auf die Graupappe; mittel = bisher
GRAUTON_STANDARD = "mittel"


_HEX6 = re.compile(r"#?[0-9a-fA-F]{6}")


def hex_zu_linear(farbe):
    """'#rrggbb' (genau 6 Hex-Ziffern) -> lineares RGB (Tupel)."""
    if not isinstance(farbe, str) or not _HEX6.fullmatch(farbe):
        raise ValueError(f"Farbe „{farbe}“ ist kein Hex-Wert (#rrggbb).")
    rgb = [int(farbe.lstrip("#")[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    return tuple(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb)


def cover_dicke_mm(material, dicke=None):
    """Stärke des Covers in mm: Standard je Material, sonst 0,3–4 mm. Ohne Umschlag ist es ein Blatt."""
    if material == "ohne Umschlag":
        return blattdicke_mm(GRAMMATUR_STANDARD)
    if dicke is None:
        return COVER_MATERIALIEN[material]["dicke"]
    return min(COVER_DICKE_MAX, max(COVER_DICKE_MIN, float(dicke)))


def cover_spec(material=COVER_MATERIAL_STANDARD, *, dicke=None, farbe=None, ton=GRAUTON_STANDARD, motiv=None):
    """Alles, was die Szene vom Cover wissen muss. Die Standardwerte ergeben das bisherige Aussehen."""
    m = COVER_MATERIALIEN[material]
    color = hex_zu_linear(farbe) if (farbe and material == "Leinen") else m["farbe"]
    return dict(material=material, thickness_mm=cover_dicke_mm(material, dicke), color=color,
                tone=GRAUTOENE[ton] if material == "Graupappe" else 1.0, motif=motiv or m["motiv"],
                overhang_mm=m.get("ueberstand", 0.0), flex_mm=m.get("flex", 0.0))


# ------------------------------------------------------------------ Druckausgleich
def srgb_zu_linear(s):
    import numpy as np
    s = np.asarray(s, dtype=np.float64)
    r = np.where(s <= 0.04045, s / 12.92, ((s + 0.055) / 1.055) ** 2.4)
    return float(r) if r.ndim == 0 else r


def linear_zu_srgb(v):
    import numpy as np
    v = np.asarray(v, dtype=np.float64)
    r = np.where(v <= 0.0031308, v * 12.92, 1.055 * np.power(np.maximum(v, 0.0), 1 / 2.4) - 0.055)
    return float(r) if r.ndim == 0 else r


_LUMA = (0.2126, 0.7152, 0.0722)


def druckausgleich(bild_lin, papier_lin, staerke, farbe=None):
    """Bereitet ein Seitenbild für farbiges Papier vor (wie die Profilwandlung für ungestrichenes Papier):
    Der Renderer multipliziert das Bild mit dem Papierton; hier wird das vorab so kompensiert, dass Tiefen
    und Mitteltöne danach neutral bleiben, mit etwas mehr Kontrast und Sättigung. Reines Weiß bleibt unverändert
    (wird zur Papierfarbe, nie weißer als das Papier). bild_lin: HxWx3, linear 0..1; staerke 0..1 (0 = Identität)
    für Kontrast, Sättigung und Schwarzpunkt, farbe 0..1 für die Graubalance (Standard = staerke)."""
    import numpy as np
    b = np.asarray(bild_lin, dtype=np.float64)
    s = min(1.0, max(0.0, float(staerke)))
    f = s if farbe is None else min(1.0, max(0.0, float(farbe)))
    if s <= 0.0 and f <= 0.0:
        return b.copy()
    # leichte Kontrastanhebung (Schwarzpunkt tiefer, S-Kurve) und Sättigung + 12 %, beides × Stärke
    e = linear_zu_srgb(np.clip(b, 0.0, 1.0))
    sp = 0.02 * s
    e = np.clip((e - sp) / (1.0 - sp), 0.0, 1.0)
    e = e + 0.3 * s * (e * e * (3.0 - 2.0 * e) - e)
    out = srgb_zu_linear(e)
    lum = (out * np.array(_LUMA)).sum(axis=-1, keepdims=True)
    out = np.clip(lum + (out - lum) * (1.0 + 0.12 * s), 0.0, 1.0)
    # Graubalance: durch den Papierton teilen, volle Wirkung bis ~60 % Luminanz, zu den Lichtern auf 0 auslaufend
    l2 = (out * np.array(_LUMA)).sum(axis=-1, keepdims=True)
    t = np.clip((l2 - 0.6) / 0.4, 0.0, 1.0)
    w = 1.0 - t * t * (3.0 - 2.0 * t)
    p = np.clip(np.asarray(papier_lin, dtype=np.float64), 1e-3, 1.0)
    return np.clip(out * (1.0 + w * f * (1.0 / p - 1.0)), 0.0, 1.0)


def druck_staerken(papier_lin):
    """Automatische Stärken aus dem Papierton: (Kontrast/Sättigung/Schwarzpunkt, Graubalance).
    Weißes Papier bekommt nur Schwarzpunkt und Kontrast, warme Töne (bis creme) zunehmend die volle Graubalance."""
    warm = float(papier_lin[0] - papier_lin[2])                       # Rot minus Blau als Maß der Wärme
    w0, w1 = PAPIERTOENE["weiß"], PAPIERTOENE["creme"]
    ref0, ref1 = w0[0] - w0[2], w1[0] - w1[2]
    farbe = min(1.0, max(0.0, (warm - ref0) / (ref1 - ref0)))
    return 0.6 + 0.4 * farbe, farbe


def druckausgleich_auto(bild_lin, papier_lin):
    """Druckausgleich mit den Stärken aus dem Papierton (immer angewendet)."""
    staerke, farbe = druck_staerken(papier_lin)
    return druckausgleich(bild_lin, papier_lin, staerke, farbe)


# ------------------------------------------------------------------ Film-Finish (Belichtung, Schwarzpunkt, Kontrast)
# Je Look: gain = Belichtungsanhebung gegenüber dem Render, schwarz = weicher Schwarzpunkt (linear),
# knie = Beginn der weichen Lichterschulter, kontrast = leichte S-Kurve. Seitenweiß landet bei ~225-238,
# Druckschwarz bei <= 32 und Fotos behalten ihren Kontrast (gemessen am Testbuch).
FILM_PROFILE = {
    "haptisch": dict(gain=1.9, schwarz=0.016, knie=0.7, kontrast=0.15),
    "repro": dict(gain=1.05, schwarz=0.016, knie=0.85, kontrast=0.2),
}
# Die Szene hellt den Boden um diesen Faktor ab, damit der Hintergrund trotz Anhebung unverändert bleibt
# (bisherige Anhebung: haptisch 1/0,8 = 1,25, repro 1,0).
FILM_BISHERIGE_ANHEBUNG = {"haptisch": 1.25, "repro": 1.0}


def boden_abdunklung(look):
    """Faktor auf die Boden-Albedo: bisherige / neue Anhebung (Hintergrund bleibt gleich hell)."""
    return FILM_BISHERIGE_ANHEBUNG[look] / FILM_PROFILE[look]["gain"]


def filmkurve(srgb, gain, schwarz, knie, kontrast):
    """sRGB 0..1 -> sRGB 0..1: Anhebung (linear), weicher Schwarzpunkt, Lichterschulter, leichte S-Kurve."""
    import numpy as np
    if not knie < 1.0:
        raise ValueError("filmkurve: knie muss kleiner als 1 sein.")
    v = srgb_zu_linear(np.asarray(srgb, dtype=np.float64)) * gain
    if schwarz > 0:
        v = np.maximum(v - schwarz * np.exp(-v / (3.0 * schwarz)), 0.0)
    ueber = np.maximum(v - knie, 0.0)
    v = np.where(v <= knie, v, knie + (1.0 - knie) * (1.0 - np.exp(-ueber / (1.0 - knie))))
    e = linear_zu_srgb(np.clip(v, 0.0, 1.0))
    return e + kontrast * (e * e * (3.0 - 2.0 * e) - e)


def flip_fn(sign, t_h, r_min, v=0.0005):
    """Hälfte eines in der Mitte aufgeschlagenen, umgedrehten Buchs (Gesicht nach unten, flach), Rahmen (s, d, y) -> Welt.
    s = Weg entlang des Blatts ab Falz, d = Abstand von der Buchmitte, y = Buchhöhe.
    Blatt: Falz oben am Rücken, senkrecht nach unten, Viertelkreis nach außen, flach bis zum Vorderschnitt.
    Alle Blätter einer Hälfte biegen konzentrisch (innen liegt tiefer, reicht kürzer). Die Hälfte `sign` bleibt auf ihrer
    Seite der Buchmitte (x · sign ≥ 0): die rechten Blätter liegen unter dem rechten, die linken unter dem linken Deckel,
    der Weg ist am Übergang vom Falz in den Bogen und vom Bogen in die Gerade stetig."""
    zc = r_min + t_h
    xc = sign * (t_h + r_min)
    zs = zc + v

    def f(s, d, y, sc=0.0):
        if s <= sc:                          # Falzrundung oberhalb
            return (sign * d, y, zs + (sc - s))
        a = s - sc
        r = r_min + t_h - d
        if a <= v:
            return (sign * d, y, zs - a)
        a -= v
        if a <= math.pi / 2 * r:
            th = a / r
            return (xc - sign * r * math.cos(th), y, zc - r * math.sin(th))
        return (xc + sign * (a - math.pi / 2 * r), y, zc - r)
    return f


# ------------------------------------------------------------------ Stehendes Buch: Fächer Blatt für Blatt
class FaecherModell:
    """Endwinkel (Bogenmaß) der Blätter eines stehenden, offenen Buchs als stetige Funktion der Stapelposition c
    (von der Deckelseite c = 0 bis zur Buchmitte c = t_h). Jedes Blatt bekommt so seinen eigenen Winkel, monoton
    über die Stapelposition und über den ganzen Öffnungswinkel `fan` gleichmäßig verteilt: ein durchgehender Fächer.
    Die Lagen sind höchstens als leichte Verdichtung erkennbar (an den Lagengrenzen ein etwas größerer Abstand, nie
    mehr als das Doppelte des Mittels). Darauf liegen sanfte, über viele Blätter korrelierte Abweichungen
    (Winkel bis ~1,7°, Biegung ±8 %, minimale Verwindung), alles skaliert mit imp und seed-stabil.
    lagen_c: [(c0, c1, nb)] vom Deckel zur Mitte."""

    def __init__(self, lagen_c, beta0, fan, imp, seed):
        import random
        import numpy as np
        self._np = np
        rng = random.Random(seed)
        self.beta0, self.fan, self.imp = beta0, fan, imp
        self.t_h = lagen_c[-1][1]
        if self.t_h <= 0 or beta0 <= 0 or fan <= 0:
            raise ValueError("FaecherModell: Stapeldicke, Öffnungswinkel und Fächerwinkel müssen positiv sein.")
        n = len(lagen_c)
        dicken = [c1 - c0 for c0, c1, _ in lagen_c]
        w = 0.25 * min(dicken) if n > 1 else 0.0                        # Fenster der Lagengrenze
        grenzen = [lagen_c[k][1] for k in range(n - 1)]
        f = [min(0.7, imp * rng.uniform(0.25, 0.6)) for _ in grenzen]    # zusätzlicher Abstand an der Grenze (Anteil des Mittels)
        S = fan / self.t_h
        extra = [S * w * fk for fk in f]
        s_in = (fan - sum(extra)) / self.t_h
        cs, win = [0.0], [beta0]
        for k, g in enumerate(grenzen):
            a, b = g - w / 2, g + w / 2
            win.append(win[-1] - s_in * (a - cs[-1]))
            cs.append(a)
            win.append(win[-1] - s_in * w - extra[k])
            cs.append(b)
        win.append(win[-1] - s_in * (self.t_h - cs[-1]))
        cs.append(self.t_h)
        self._cs, self._win = np.array(cs), np.array(win)
        # sanfte Abweichungen: wenige langwellige Anteile, am Deckel ausgeblendet; so skaliert, dass der Fächer
        # streng monoton bleibt und kein Abstand über das Doppelte des Mittels wächst
        amp = min(math.radians(1.0) * imp, math.radians(1.7))
        terms = [(rng.uniform(-1, 1) * amp * rng.uniform(0.5, 1.0) / 2, rng.uniform(0.5, 1.1) * self.t_h, rng.uniform(0, 6.28))
                 for _ in range(3)]
        self._terms = terms
        grid = np.linspace(0.0, self.t_h, 800)
        skala = 1.0
        for _ in range(12):
            self._skala = skala
            sl = np.diff([self.ende(c) for c in grid]) / np.diff(grid)
            if np.all(sl < -0.3 * s_in) and np.all(sl > -1.85 * S):
                break
            skala *= 0.7
        else:
            self._skala = 0.0
        b = [(rng.uniform(0.5, 1.0), rng.uniform(0.5, 1.3) * self.t_h, rng.uniform(0, 6.28)) for _ in range(2)]
        self._bogen = b
        self._twist = (rng.uniform(-1, 1) * math.radians(0.5) * imp, rng.uniform(0.6, 1.2) * self.t_h, rng.uniform(0, 6.28))

    def ende(self, c):
        """Endwinkel des Blatts an der Stapelposition c."""
        c = min(max(c, 0.0), self.t_h)
        basis = float(self._np.interp(c, self._cs, self._win))
        ramp = min(1.0, c / (0.08 * self.t_h)) if self.t_h > 0 else 1.0           # am Deckel bündig
        j = sum(a * math.sin(2 * math.pi * c / lam + ph) for a, lam, ph in self._terms)
        return basis + self._skala * ramp * j

    def bogen(self, c):
        """Faktor auf die Öffnungslänge (Biegung) 0,92–1,08, sanft über die Stapelposition."""
        v = sum(a * math.sin(2 * math.pi * c / lam + ph) for a, lam, ph in self._bogen) / sum(a for a, _, _ in self._bogen)
        return 1.0 + 0.07 * min(self.imp, 1.0) * v            # ±7 %, bei größerer Unregelmäßigkeit nicht mehr

    def twist(self, c):
        """Minimale Verwindung über die Buchhöhe (Bogenmaß je Halbhöhe)."""
        a, lam, ph = self._twist
        return a * math.sin(2 * math.pi * c / lam + ph)


# ------------------------------------------------------------------ Cover: Biegung und Prägung
def cover_biegung_funktion(amp, seed):
    """Wie cover_biegung, aber mit einmal gezogenen Zufallswerten: (s_rel, y_rel) -> Auslenkung. Für Netze mit tausenden
    Punkten (eine Zufallsfolge je Punkt wäre unnötig teuer)."""
    if amp <= 0.0:
        return lambda s_rel, y_rel: 0.0
    import random
    rng = random.Random(seed)
    ecke = {-1.0: rng.uniform(0.4, 1.0), 1.0: rng.uniform(0.4, 1.0)}
    f1, f2, p1, p2 = rng.uniform(1.1, 1.6), rng.uniform(0.7, 1.1), rng.uniform(0, 6.28), rng.uniform(0, 6.28)

    def biegung(s_rel, y_rel):
        k = ecke[-1.0] + (ecke[1.0] - ecke[-1.0]) * (y_rel + 1.0) / 2.0 if abs(y_rel) < 1 else ecke[1.0 if y_rel > 0 else -1.0]
        lift = k * (s_rel ** 3) * (abs(y_rel) ** 3)                # Ecken am Vorderschnitt heben sich
        bogen = 0.9 * s_rel ** 2                                    # der Umschlag liegt gewölbt, nicht plan auf: Spalt zum Block
        welle = 0.35 * math.sin(2 * math.pi * f1 * s_rel + p1) * math.sin(2 * math.pi * f2 * y_rel + p2) * s_rel ** 1.5
        return amp * (lift + bogen + welle)
    return biegung


def cover_biegung(s_rel, y_rel, amp, seed):
    """Auslenkung (m, nach außen) eines biegsamen Umschlags (dickes Papier) an der Stelle s_rel (0 = Rücken,
    1 = Vorderschnitt) und y_rel (-1 = Fuß, 1 = Kopf): am Rücken fest, die Ecken am Vorderschnitt geben nach (bis
    ~amp), dazu eine leichte, zufällige Welligkeit. Seed-stabil; amp = 0 ergibt einen planen Umschlag."""
    return cover_biegung_funktion(amp, seed)(s_rel, y_rel)


def _boxbreiten(sigma, n=3):
    """Breiten (ungerade) von n aufeinanderfolgenden Boxfiltern, die zusammen einen Gauß mit Sigma annähern."""
    ideal = math.sqrt(12.0 * sigma * sigma / n + 1.0)
    wl = int(math.floor(ideal))
    wl -= 1 - wl % 2
    wl = max(1, wl)
    m = round((12.0 * sigma * sigma - n * wl * wl - 4 * n * wl - 3 * n) / (-4.0 * wl - 4.0))
    return [wl if i < m else wl + 2 for i in range(n)]


def praegung_hoehe(bild, radius_px):
    """Höhenbild für eine Prägung: Motiv (0 = dunkel, wird vertieft) weich gefiltert, damit die Kanten im
    Streiflicht Licht und Schatten werfen, ohne Treppen. Gauß-Filter mit Radius (Sigma) in Pixeln, als drei
    Boxfilter über Summentabellen (Kosten unabhängig vom Radius, Rand ausgedehnt, volle Gleitkommagenauigkeit)."""
    import numpy as np
    a = np.asarray(bild, dtype=np.float64)
    if radius_px <= 0:
        return a
    breiten = _boxbreiten(radius_px)
    r = sum((w - 1) // 2 for w in breiten)
    for achse in (0, 1):
        pad = [(0, 0), (0, 0)]
        pad[achse] = (r, r)
        a = np.pad(a, pad, mode="edge")
        for w in breiten:
            c = np.cumsum(a, axis=achse)
            c = np.concatenate([np.zeros_like(np.take(c, [0], axis=achse)), c], axis=achse)
            n = a.shape[achse]
            a = (np.take(c, range(w, n + 1), axis=achse) - np.take(c, range(0, n - w + 1), axis=achse)) / w
    return np.clip(a, 0.0, 1.0)


# --- Raster-Mathematik für Anordnungen (mm, Grad) ---
_EPS = 1e-9


def offene_breite(seite_w_mm, dicke_mm, ueberstand_mm):
    """Breite des aufgeschlagenen Buchs inkl. Rücken und Deckelüberstand."""
    return 2.0 * (seite_w_mm + ueberstand_mm) + dicke_mm


def ueberstand_mm(overhang_mm, cover_material):
    """Überstand eines Buchs in der Anordnung: Deckelüberstand plus der des Umschlagmaterials (wie ihn die Szene
    bekommt). Modell, Oberfläche und Render rechnen alle damit."""
    return float(overhang_mm or 0.0) + COVER_MATERIALIEN.get(cover_material or COVER_MATERIAL_STANDARD, {}).get("ueberstand", 0.0)


def zellgroesse(formate, abstand_mm):
    """Zellgröße (zw, zh): größtes offenes Format plus Abstand."""
    if not formate:
        raise ValueError("Zellgröße: keine Bücher in der Anordnung.")
    zw = max(offene_breite(f["seite_w_mm"], f["dicke_mm"], f["ueberstand_mm"]) for f in formate) + abstand_mm
    zh = max(f["seite_h_mm"] + 2.0 * f["ueberstand_mm"] for f in formate) + abstand_mm
    return zw, zh


def zellmitte(spalte, reihe, spalten, reihen, zw, zh):
    """Mitte einer Zelle; Raster um (0, 0) zentriert, Reihe 0 oben (+y)."""
    x = (spalte - (spalten - 1) / 2.0) * zw
    y = ((reihen - 1) / 2.0 - reihe) * zh
    return x, y


def buch_ursprung(zellmitte, seite_w_mm, zustand, zentriert, ueberstand_mm=0.0):
    """Rücken-Mittelpunkt. Zugeklappt und zentriert: Rücken um eine halbe Seitenbreite (plus Deckelüberstand) links von der
    Mitte (Cover oben, Buch nach rechts) bzw. rechts davon (Rückseite oben, Buch nach links)."""
    x, y = zellmitte
    if zustand == "zu" and zentriert:
        return x - (seite_w_mm + ueberstand_mm) / 2.0, y
    if zustand == "hinten" and zentriert:
        return x + (seite_w_mm + ueberstand_mm) / 2.0, y
    return x, y


def reservierter_fussabdruck(position_mm, drehung_grad, seite_w_mm, seite_h_mm, dicke_mm, ueberstand_mm):
    """Vier Ecken des aufgeschlagenen Rechtecks, zentriert auf dem Rücken, gedreht um position_mm."""
    w = offene_breite(seite_w_mm, dicke_mm, ueberstand_mm) / 2.0
    h = (seite_h_mm + 2.0 * ueberstand_mm) / 2.0
    cx, cy = position_mm
    c, s = math.cos(math.radians(drehung_grad)), math.sin(math.radians(drehung_grad))
    return [(cx + c * x - s * y, cy + s * x + c * y) for x, y in ((w, h), (-w, h), (-w, -h), (w, -h))]


def _punkt_strecke(p, a, b):
    ax, ay = a
    dx, dy = b[0] - ax, b[1] - ay
    laenge2 = dx * dx + dy * dy
    t = 0.0 if laenge2 == 0 else max(0.0, min(1.0, ((p[0] - ax) * dx + (p[1] - ay) * dy) / laenge2))
    return math.hypot(p[0] - (ax + t * dx), p[1] - (ay + t * dy))


def _kanten(poly):
    return [(poly[i], poly[(i + 1) % len(poly)]) for i in range(len(poly))]


def _getrennt(a, b):
    """Trennachsen-Test: eine Kantennormale trennt die Projektionen strikt."""
    for poly in (a, b):
        for (x0, y0), (x1, y1) in _kanten(poly):
            nx, ny = y1 - y0, x0 - x1
            pa = [nx * x + ny * y for x, y in a]
            pb = [nx * x + ny * y for x, y in b]
            if max(pa) < min(pb) or max(pb) < min(pa):
                return True
    return False


def abstand_polygone(a, b):
    """Kleinster Abstand zweier konvexer Polygone; 0 bei Berührung oder Überlappung."""
    if not _getrennt(a, b):
        return 0.0
    d = min(_punkt_strecke(p, k0, k1) for p in a for k0, k1 in _kanten(b))
    return min(d, min(_punkt_strecke(p, k0, k1) for p in b for k0, k1 in _kanten(a)))


def oeffnungs_ursprung(zellmitte):
    """Rücken-Position im aufgeschlagenen Zustand. Für Rasterbücher ist das die Zellmitte, unabhängig von zentriert."""
    return zellmitte


def _fussabdruck(buch, position_mm, drehung_grad):
    return reservierter_fussabdruck(position_mm, drehung_grad, buch["seite_w_mm"], buch["seite_h_mm"],
                                    buch["dicke_mm"], buch["ueberstand_mm"])


def _reservierung(buch):
    """Fußabdruck an der Öffnungsposition (oeffnung_mm, sonst position_mm)."""
    return _fussabdruck(buch, buch.get("oeffnung_mm", buch["position_mm"]), buch["drehung_grad"])


def platz_frei(buecher, index, position_mm, drehung_grad, mindestabstand_mm):
    """Prüft den reservierten Fußabdruck von buecher[index] an neuer Lage (position_mm = Öffnungsposition) gegen alle anderen."""
    eigen = _fussabdruck(buecher[index], position_mm, drehung_grad)
    return all(abstand_polygone(eigen, _reservierung(b)) >= mindestabstand_mm - _EPS
               for j, b in enumerate(buecher) if j != index)


def anordnung_pruefen(buecher, spalten, reihen, mindestabstand_mm):
    """Fehlermeldungen (deutsch) zur Anordnung; leere Liste = in Ordnung."""
    fehler = []
    belegt = {}
    for n, b in enumerate(buecher, 1):
        if b.get("platzierung") != "raster":
            continue
        s, r = b["zelle"]
        if not (0 <= s < spalten and 0 <= r < reihen):
            fehler.append(f"Buch {n}: Zelle ({s}, {r}) liegt außerhalb des {spalten}×{reihen}-Rasters.")
        elif (s, r) in belegt:
            fehler.append(f"Zelle ({s}, {r}) ist doppelt belegt: Buch {belegt[(s, r)]} und Buch {n}.")
        else:
            belegt[(s, r)] = n
    fuss = [_reservierung(b) for b in buecher]
    for i in range(len(buecher)):
        for j in range(i + 1, len(buecher)):
            d = abstand_polygone(fuss[i], fuss[j])
            if d < mindestabstand_mm - _EPS:
                fehler.append(f"Buch {i + 1} und Buch {j + 1} zu nah: {d:.1f} mm, mindestens {mindestabstand_mm:g} mm.")
    return fehler


# ------------------------------------------------------------------ Klappenbroschur: Mathematik
KNICK_MAX_MM = 0.6                                              # knickbar bis einschließlich 0,6 mm
KNICKBARE_MATERIALIEN = {"dickes Papier", "weißer Karton", "Kraftkarton", "schwarzer Karton"}


def klappen_breite(seite_w_mm, anteil=1/3, max_rand_mm=10):
    """Klappenbreite: anteil × Seitenbreite, höchstens Seitenbreite − max_rand_mm, mindestens 0."""
    return max(0.0, min(anteil * seite_w_mm, seite_w_mm - max_rand_mm))


def knickbar(material, staerke_mm):
    """Knickbar: dickes Papier sowie weißer, Kraft- und schwarzer Karton bis 0,6 mm."""
    return material in KNICKBARE_MATERIALIEN and staerke_mm <= KNICK_MAX_MM


def klappen_quelle(material, staerke_mm):
    """Knickbar: der Umschlag selbst wird eingeschlagen. Sonst: das äußerste Lagenblatt ist die Klappe."""
    return "umschlag" if knickbar(material, staerke_mm) else "lagenblatt"


def klappen_profil(breite_mm, staerke_mm, nx=24):
    """Querschnitt der Klappe am Vorderschnitt in mm. Umschlag-Innenseite liegt bei z = 0.
    Falz: Halbkreis (Mitte r = Stärke/2) von (0, 0) nach außen vorn bis (0, −Stärke).
    Dann läuft die Klappe bei z = −Stärke zurück nach x = −breite_mm (Rücken)."""
    if nx < 2:
        raise ValueError("klappen_profil: mindestens 2 Stützstellen.")
    s = staerke_mm
    r = s / 2
    falz = [(r * math.sin(math.pi * i / (nx - 1)), -r + r * math.cos(math.pi * i / (nx - 1)))
            for i in range(nx)]
    klappe = [(-breite_mm * i / (nx - 1), -s) for i in range(1, nx)]
    return falz + klappe


KLAPPE_ABSTAND = 0.0004         # m: Klappe liegt so hoch über den Seiten, auf denen sie ruht (gefordert 0,2 mm; Reserve für Banddicke und die Steigung an Blattkanten)
KLAPPE_ANLIEGEN = 0.00004       # m: Klappe liegt auf Cover oder Block so dicht an, dass die Flächen nicht zusammenfallen


def klappen_huelle(unterlage, boden, xs, ys, *, abstand=KLAPPE_ABSTAND, anliegen=KLAPPE_ANLIEGEN, steigung=0.5):
    """Höhe z[j][i] der Klappen-Unterseite über dem Netz xs (Spalten) × ys (Zeilen), in Metern.

    `unterlage(x, y)` ist die Höhe der obersten Seitenfläche (mindestens `boden`, der Buchdeckel). Wo Seiten liegen, hat die
    Klappe `abstand` Luft darüber, sonst liegt sie `anliegen` über dem Deckel. Jeder Punkt prüft auch die Nachbarschaft
    (Netzmitten, Zeilen dazwischen), und die Höhe fällt in jede Richtung höchstens mit `steigung` ab: die Klappe überbrückt
    Stufen (Blattkanten) und Netz-Ungenauigkeiten, ohne die Seiten zu schneiden."""
    def hoch(x, y):
        u = unterlage(x, y)
        return u + (abstand if u > boden + 1e-5 else anliegen)

    n, m = len(xs), len(ys)
    z = []
    for j in range(m):
        hy = abs(ys[min(j + 1, m - 1)] - ys[max(j - 1, 0)]) / 4 if m > 1 else 0.0
        zeile = []
        for i in range(n):
            hx = abs(xs[min(i + 1, n - 1)] - xs[max(i - 1, 0)]) / 4 if n > 1 else 0.0
            zeile.append(max(hoch(xs[i] + ox, ys[j] + oy) for ox in (-hx, 0.0, hx) for oy in (-hy, 0.0, hy)))
        z.append(zeile)
    # zuerst entlang x (vor- und rückwärts), dann entlang y: Max-Plus-Abstandstransformation, mit einer Runde exakt
    for j in range(m):
        for i in range(1, n):
            z[j][i] = max(z[j][i], z[j][i - 1] - steigung * abs(xs[i] - xs[i - 1]))
        for i in range(n - 2, -1, -1):
            z[j][i] = max(z[j][i], z[j][i + 1] - steigung * abs(xs[i] - xs[i + 1]))
    for i in range(n):
        for j in range(1, m):
            z[j][i] = max(z[j][i], z[j - 1][i] - steigung * abs(ys[j] - ys[j - 1]))
        for j in range(m - 2, -1, -1):
            z[j][i] = max(z[j][i], z[j + 1][i] - steigung * abs(ys[j] - ys[j + 1]))
    return z
