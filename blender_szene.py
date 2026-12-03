"""Blender-Szene: aufgeschlagenes Buch, Studio-Top-Shot.

Aufruf (durch bindify/renderer.py):
    Blender -b -P blender_szene.py -- job.json

Einheiten: Meter. Buchrücken liegt auf der Y-Achse, Kamera blickt senkrecht nach unten.

Der Buchbau steckt in baue_buch(): jedes Buch hängt an einem Empty (Ursprung, Drehung) und trägt einen Namenspräfix.
Beim Import geschieht nichts: `main(job_path)` richtet Blender ein (`einrichten`), baut die Bücher (`baue_buecher`),
dann Studio, Licht und Kamera (`szene_fertigstellen`) und rendert. Blender startet das Skript mit `__name__ == "__main__"`.
"""
import bpy
import json
import math
import random
import os
import sys
from mathutils import Matrix, Vector

# Blenders Python ignoriert PYTHONDONTWRITEBYTECODE: Cache sonst neben buchgeometrie.py
# (im Projekt bzw. im App-Bundle).
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from buchgeometrie import (cover_biegung_funktion, FaecherModell, blattprofil, flip_fn, hoehe_bei, kamera_abstand, kamera_basis,  # noqa: E402
                           COVER_DRUCK_GLANZ, COVER_DRUCK_SCHWARZ_LIFT,
                           kamera_richtung, klappen_huelle, KLAPPE_ABSTAND, KLAPPE_ANLIEGEN, kugel_zu_welt, lagen_layout, lose_blaetter, stapel_unterlage, umblaetterprofil)


job = None            # der geladene Job: setzt `einrichten`
scene = None          # die Blender-Szene: setzt `einrichten`
BLACK = False         # schwarzer Hintergrund: setzt `einrichten`
LOOK, HAPTISCH = "repro", False      # setzt `einrichten`
cam = None            # die Kamera und alle Buchecken: setzt `szene_fertigstellen` (die Seitenzuordnung braucht sie)
ALLE_ECKEN = []

MM = 0.001

def einrichten(job_path):
    """Job lesen und Blender einrichten: leere Szene, Cycles, Gerät (GPU oder CPU), Auflösung, Farbverwaltung."""
    global job, scene, BLACK, LOOK, HAPTISCH
    job = json.load(open(job_path, encoding="utf-8"))
    BLACK = job["background"] == "black"

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene

    # ------------------------------------------------------------------ Render-Setup
    scene.render.engine = "CYCLES"
    GERAET = "CPU"
    try:
        from plattform import GPU_REIHENFOLGE, waehle_geraet
        prefs = bpy.context.preferences.addons["cycles"].preferences
        anzahl = {}

        def geraete_aktualisieren():
            try:
                prefs.refresh_devices()                  # Blender 5: get_devices() ist veraltet
            except AttributeError:
                prefs.get_devices()

        for typ in GPU_REIHENFOLGE:                      # METAL, OPTIX, CUDA, HIP, ONEAPI: erste verfügbare GPU-Art
            try:
                prefs.compute_device_type = typ
                geraete_aktualisieren()
                anzahl[typ] = sum(1 for d in prefs.devices if d.type == typ)
            except Exception:
                anzahl[typ] = 0
        GERAET = waehle_geraet(anzahl) or "CPU"
        if GERAET != "CPU":
            prefs.compute_device_type = GERAET
            geraete_aktualisieren()
            for dev in prefs.devices:
                dev.use = dev.type == GERAET             # nur GPU: CPU-Mitrendern bremst
            scene.cycles.device = "GPU"
            print("Renderdevice:", [d.name for d in prefs.devices if d.use])
    except Exception:
        GERAET = "CPU"
    if GERAET == "CPU":
        scene.cycles.device = "CPU"
        try:                                             # zuletzt probierte GPU-Art nicht stehen lassen
            bpy.context.preferences.addons["cycles"].preferences.compute_device_type = "NONE"
        except Exception:
            pass
    print("GERAET:", GERAET, flush=True)      # der Host zeigt bei CPU einen Hinweis
    scene.cycles.samples = job["samples"]
    scene.cycles.use_denoising = True
    if job.get("denoise_gpu") and GERAET != "CPU":       # Vorschau: OIDN auf der GPU statt CPU (gleiches Ergebnis, ~4x schneller)
        if hasattr(scene.cycles, "denoising_use_gpu"):
            scene.cycles.denoising_use_gpu = True
    scene.cycles.max_bounces = 6
    scene.render.resolution_x = job["res_x"]
    scene.render.resolution_y = job["res_y"]
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_depth = "8"    # Pillow liest im Host ohnehin nur 8 Bit (film_finish)
    scene.render.dither_intensity = 0.0
    scene.view_settings.view_transform = "Standard"  # farbtreu zum PDF, kein Filmic-Graustich
    scene.view_settings.look = "None"
    LOOK = job.get("look", "repro")
    HAPTISCH = LOOK == "haptisch"
    # haptisch: 20 % Kopfraum, die die Tonkurve im Host wieder aufhebt (Lichter laufen weich aus)
    scene.view_settings.exposure = job.get("exposure", 0.0) + (math.log2(0.8) if HAPTISCH else 0.0)



# ------------------------------------------------------------------ Materialien
def new_material(name):
    mat = bpy.data.materials.new(name)
    if not mat.node_tree:                    # Blender 5: Materialien tragen schon einen Knotenbaum, use_nodes ist veraltet
        mat.use_nodes = True
    nt = mat.node_tree
    return mat, nt, nt.nodes["Principled BSDF"]


def board_color(nt, coord):
    """Farbe der Graupappe: feines Korn, wolkige Grobstruktur, gestreckte Fasern, einzelne helle/dunkle Einschlüsse.
    Gibt (Farb-Ausgang, Höhen-Ausgang für Bump) zurück."""
    def noise(scale, detail, rough=0.5, vec_scale=None):
        n = nt.nodes.new("ShaderNodeTexNoise")
        n.inputs["Scale"].default_value = scale
        n.inputs["Detail"].default_value = detail
        n.inputs["Roughness"].default_value = rough
        if vec_scale is None:
            nt.links.new(n.inputs["Vector"], coord.outputs["Object"])
        else:
            mp = nt.nodes.new("ShaderNodeMapping")
            mp.inputs["Scale"].default_value = vec_scale
            nt.links.new(mp.inputs["Vector"], coord.outputs["Object"])
            nt.links.new(n.inputs["Vector"], mp.outputs["Vector"])
        return n

    def mix(a, b, f):
        m = nt.nodes.new("ShaderNodeMix")
        m.data_type = "FLOAT"
        m.inputs["Factor"].default_value = f
        nt.links.new(m.inputs["A"], a.outputs["Fac"] if a.bl_idname == "ShaderNodeTexNoise" else a.outputs["Result"])
        nt.links.new(m.inputs["B"], b.outputs["Fac"] if b.bl_idname == "ShaderNodeTexNoise" else b.outputs["Result"])
        return m

    fine = noise(700.0, 8.0)
    coarse = noise(70.0, 5.0, 0.6)
    fiber = noise(1.0, 4.0, 0.55, vec_scale=(260.0, 26.0, 260.0))
    h1 = mix(fine, coarse, 0.45)
    h = mix(h1, fiber, 0.35)
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.28
    ramp.color_ramp.elements[0].color = (0.25, 0.245, 0.23, 1.0)
    ramp.color_ramp.elements[1].position = 0.72
    ramp.color_ramp.elements[1].color = (0.38, 0.375, 0.35, 1.0)
    nt.links.new(ramp.inputs["Fac"], h.outputs["Result"])
    # Einschlüsse: seltene dunkle und helle Flecken
    sp = noise(160.0, 2.0, 0.5)
    dark = nt.nodes.new("ShaderNodeMapRange")
    dark.inputs["From Min"].default_value = 0.70
    dark.inputs["From Max"].default_value = 0.76
    dark.inputs["To Min"].default_value = 1.0
    dark.inputs["To Max"].default_value = 0.62
    sp2 = noise(233.0, 2.0, 0.5)
    light = nt.nodes.new("ShaderNodeMapRange")
    light.inputs["From Min"].default_value = 0.72
    light.inputs["From Max"].default_value = 0.78
    light.inputs["To Min"].default_value = 1.0
    light.inputs["To Max"].default_value = 1.55
    nt.links.new(dark.inputs["Value"], sp.outputs["Fac"])
    nt.links.new(light.inputs["Value"], sp2.outputs["Fac"])
    m1 = nt.nodes.new("ShaderNodeMix")
    m1.data_type = "RGBA"
    m1.blend_type = "MULTIPLY"
    m1.inputs["Factor"].default_value = 1.0
    nt.links.new(m1.inputs["A"], ramp.outputs["Color"])
    nt.links.new(m1.inputs["B"], dark.outputs["Result"])
    m2 = nt.nodes.new("ShaderNodeMix")
    m2.data_type = "RGBA"
    m2.blend_type = "MULTIPLY"
    m2.inputs["Factor"].default_value = 1.0
    nt.links.new(m2.inputs["A"], m1.outputs["Result"])
    nt.links.new(m2.inputs["B"], light.outputs["Result"])
    return m2.outputs["Result"], h.outputs["Result"]


def plain_material(name, color, roughness=0.9, specular=0.1):
    mat, _, bsdf = new_material(name)
    bsdf.inputs["Base Color"].default_value = (*color, 1.0)
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Specular IOR Level"].default_value = specular
    return mat


def _resample(pts, step):
    out = [Vector(pts[0])]
    for a, b in zip(pts[:-1], pts[1:]):
        a, b = Vector(a), Vector(b)
        n = max(1, int((b - a).length / step))
        out += [a.lerp(b, k / n) for k in range(1, n + 1)]
    return out


def frame_fn(ox, oz, ex, ez, nx, nz):
    """Rahmen: (s, d, y) -> Welt. s = vom Rücken zum Vorderschnitt, d = Stapelrichtung, y = Buchhöhe."""
    return lambda s, d, y, sc=0.0: (ox + ex * s + nx * d, y, oz + ez * s + nz * d)


NX, NY = 96, 16


class Buch:
    """Ein Buch der Szene. `spec` trägt die buchbezogenen Job-Schlüssel (Maße, Dicke, Bilder, Cover, Bindung, Papier,
    Umblättern, Einleger, Hand, Modus, Seed). Alle Objekte hängen an `wurzel` (Empty bei `ursprung` in Metern, um
    `drehung_grad` um die Hochachse gedreht); Namen von Objekten, Meshes und Materialien tragen `praefix`."""

    def __init__(self, spec, ursprung=(0.0, 0.0), drehung_grad=0.0, praefix=""):
        self.spec = spec
        self.p = praefix
        self.ursprung = (float(ursprung[0]), float(ursprung[1]))
        self.drehung = math.radians(drehung_grad)
        self.objekte = []
        self.seiten_objekte = {"left": None, "right": None}
        self.wurzel = bpy.data.objects.new(praefix + "Buch", None)
        self.wurzel.location = (self.ursprung[0], self.ursprung[1], 0.0)
        self.wurzel.rotation_euler = (0.0, 0.0, self.drehung)
        scene.collection.objects.link(self.wurzel)
        job = spec
        self.W = job["page_w_mm"] * MM            # Breite Einzelseite
        self.D = job["page_h_mm"] * MM            # Höhe Einzelseite
        self.T = job["thickness_mm"] * MM         # Dicke Buchblock
        self.RATIO = job["ratio"]                 # Anteil des Blocks, der links liegt
        self.IMP = job["imperfection"]            # 0..2, Stärke der Unregelmäßigkeiten
        self.BOW = job["bow_mm"] * MM             # Wölbung des Blocks hinter dem Falz
        self.LOOSE = job["loose"]                 # 0..2, wie locker die obersten Blätter aufliegen
        self.OVERHANG = job["overhang_mm"] * MM   # Überstand Buchdeckel (0 = bündig beschnitten)
        self.CSPEC = job.get("cover_spec") or dict(material="Graupappe", thickness_mm=2.0, color=None, tone=1.0, motif="gelasert")
        self.COVER_T = self.CSPEC["thickness_mm"] * MM  # Cover: Material und Stärke aus dem Job (Standard: Graupappe, 2 mm)
        self.EX = self.CSPEC.get("overhang_mm", 0.0) * MM   # dickes Papier: Umschlag steht am Schnitt über (0,9 mm)
        self.GUTTER_Z = None                      # gemeinsamer Falzgrund beider Buchhälften (setzt bauen() für aufgeschlagene Bücher)
        self.SHEET_T = job.get("sheet_mm", 0.12) * MM   # Blattdicke aus der Grammatur
        self.THETA0 = 0.95                        # Steigungswinkel der Seite direkt am Falz (rad)
        self.FAN = 0.30                           # zusätzlicher Vorschub tieferer Lagen je Höhe
        self.EDGE_LIFT = job.get("edge_lift", 0.0)       # 0..2, abhebende Blattkanten (0 = Repro)
        self.TURN_SIDE = job.get("turn_side", "none")   # Blatt mitten im Umblättern: none/left/right
        self.FALZ = job["gutter"]                 # 0..2, Stärke des Falzschattens
        self.GUTTER = max(0.05, 0.30 - 0.14 * self.FALZ)   # Höhe des Falzgrunds als Anteil der Stapelhöhe
        self.BROAD = min(0.6, 0.35 * self.FALZ)        # Anteil der weiten, flachen Krümmung hinter dem Falz
        self.PAPER = tuple(job.get("paper_color", (0.86, 0.855, 0.83))) + (1.0,)   # Papierton (Standard: weiß)
        self.PAPER_ROUGH = job.get("paper_rough", 0.72)     # Oberfläche: matt / glänzend
        self.PAPER_SPEC = job.get("paper_spec", 0.25)
        self.PAPER_STIFF = job.get("paper_stiff", 1.0)      # Steifigkeit aus der Grammatur (dick < 1, dünn > 1)
        self.PAPER_TRANS = job.get("paper_trans", 1.0)      # Durchscheinen aus der Grammatur
        self.FLAECHEN = {1: [], -1: []}   # je Buchhälfte: Zeilenprofile (x ≥ 0, z, u) jedes Blatts bzw. jeder Lage (Unterlage fürs Umblättern)
        self.EXTRA_ECKEN = []     # Punkte, die ins Bild passen müssen (hochstehendes Blatt), buchlokal
        self.EINLEGER_ECKEN = []  # Einleger: nur der Repro-Ausschnitt rechnet sie ein (haptisch schrumpft nicht)
        self.KLAPPE_OBEN = {}     # Klappenbroschur, aufgeschlagen: Seite (+1/-1) -> Netz der Klappenoberseite (xs, ys, z)
        # Titelbogen: Einband von außen
        self.COVER = job.get("cover", "none")    # none = innen aufgeschlagen, closed = nur Cover, flip = Mitte aufgeschlagen, umgedreht
        self.XEXT = self.W + self.OVERHANG + self.EX        # halbe Breite des Motivs (für den Bildausschnitt)
        self.ZTOP = self.COVER_T + self.T + 0.03            # höchster Punkt (für den Bildausschnitt)
        self.ZMID = self.T / 2                         # Zielhöhe der Kamera
        self.YBACK = 0.0                          # stehend: Tiefe des Buchs hinter dem Rücken
        self.FRAME_FIX = bool(job.get("frame_fix"))   # Bildausschnitt wie bei einem aufgeschlagenen Innenbogen (ganzes Buch)
        self.CLOSED_SIDE = job.get("closed_side", "right")
        if self.COVER == "closed" and self.FRAME_FIX:
            pass                             # XEXT, ZTOP, ZMID bleiben wie beim offenen Bogen
        elif self.COVER == "closed":
            self.XEXT = (self.W + self.OVERHANG) / 2
            self.ZTOP = 2 * self.COVER_T + self.T + 0.03
        elif self.COVER == "stand":
            self.BETA0 = math.radians(max(5.0, job.get("stand_open", 50.0)))   # halber Öffnungswinkel der Deckel (Rücken zur Kamera), mindestens 5°
            self.STAND_FAN = math.radians(max(1.0, job.get("stand_fan", 48.0)))             # Auffächerung der innersten Lage gegenüber dem Deckel, mindestens 1°
            self.XEXT = self.T / 2 + (self.W + self.OVERHANG) * math.sin(self.BETA0)
            self.YBACK = (self.W + self.OVERHANG) * math.cos(self.BETA0)
            self.ZTOP = self.D + 2 * self.OVERHANG
            self.ZMID = self.ZTOP / 2
        elif self.COVER == "flip":
            self.R_MIN = 0.004                    # engster Biegeradius der Deckelseite am Rücken
            self.XEXT = self.T / 2 + self.R_MIN + self.W + self.OVERHANG
            self.ZTOP = self.T / 2 + self.R_MIN + self.COVER_T + 0.03

    def add(self, obj):
        """Objekt an die Wurzel hängen und in die Szene stellen."""
        obj.parent = self.wurzel
        scene.collection.objects.link(obj)
        self.objekte.append(obj)
        return obj

    def objekte_mit(self, *anfaenge):
        """Objekte dieses Buchs, deren Name (ohne Präfix) so beginnt."""
        n = len(self.p)
        return [o for o in self.objekte if o.name[n:].startswith(anfaenge)]

    def new_material(self, name):
        return new_material(self.p + name)

    def zu_welt(self, p):
        """Buchlokaler Punkt -> Weltpunkt (Drehung um die Hochachse, dann Verschiebung)."""
        c, s = math.cos(self.drehung), math.sin(self.drehung)
        return (p[0] * c - p[1] * s + self.ursprung[0], p[0] * s + p[1] * c + self.ursprung[1], p[2])

    def ecken_welt(self):
        """Weltpunkte, die ins Bild passen müssen (Hülle des Buchs plus hochstehendes Blatt)."""
        ex, ey = self.XEXT, self.D / 2 + self.OVERHANG + (self.EX if self.COVER == "none" else 0.0)
        if self.spec.get("ecken_eng") and self.COVER == "closed" and self.FRAME_FIX:
            # Anordnung: zugeklapptes Buch (Rücken bei x = 0, Buch nach ±x) rahmt nur seine wirkliche Fläche, nicht den
            # leeren Aufschlagplatz (der ist reserviert, gehört aber nicht ins Bild)
            ex_a = self.W + self.OVERHANG + self.CSPEC.get("overhang_mm", 0.0) * MM
            ey += self.CSPEC.get("overhang_mm", 0.0) * MM
            x0, x1 = (-ex_a, 0.0) if self.CLOSED_SIDE == "left" else (0.0, ex_a)
            return [self.zu_welt((x, y, z)) for x in (x0, x1) for y in (-ey, ey) for z in (0.0, self.ZTOP)]
        if self.COVER == "stand":
            lokal = [(x, y, z) for x in (-ex, ex) for y in (-0.01, self.YBACK) for z in (0.0, self.ZTOP)]
        else:
            lokal = [(x, y, z) for x in (-ex, ex) for y in (-ey, ey) for z in (0.0, self.ZTOP)] + self.EXTRA_ECKEN
        return [self.zu_welt(p) for p in lokal]

    def bauen(self):
        random.seed(self.spec["seed"])
        job = self.spec
        self.mat_stack = self.stack_material()
        self.mat_cover = self.board_material()
        if self.COVER == "none" and job.get("hardcover_offen"):
            self.hardcover_offen()
        elif self.COVER == "none":
            hoehen = [self.COVER_T + max(b, 3 * self.SHEET_T) for b in (self.T * self.RATIO, self.T * (1.0 - self.RATIO))]
            self.GUTTER_Z = self.COVER_T + (min(hoehen) - self.COVER_T) * self.GUTTER      # beide Hälften treffen sich im Falz auf einer Höhe
            self.prof_links = self.book_half(-1, self.T * self.RATIO, job["left_png"])
            self.prof_rechts = self.book_half(+1, self.T * (1.0 - self.RATIO), job["right_png"])
            if job.get("klappen", "aus") != "aus":
                self.klappen_offen()
            if job.get("gutter_thread"):
                self.gutter_thread(self.prof_rechts, max(1, int(job.get("thread_rows", 5))))
        else:
            self.cover_scene()
        if self.TURN_SIDE != "none":
            self.turning_sheet(1 if self.TURN_SIDE == "right" else -1, job["turn_front_png"], job["turn_back_png"],
                               job.get("turn_amount", 0.5))
            if job.get("hand"):
                self.hand_at_sheet(1 if self.TURN_SIDE == "right" else -1, job.get("turn_amount", 0.5))
        if job.get("insert"):
            # gegenüber dem Umblätter-Blatt; ohne Umblättern rechts
            self.insert_sheet(-1 if self.TURN_SIDE == "right" else 1,
                              self.prof_links if self.TURN_SIDE == "right" else self.prof_rechts,
                              getattr(self, "prof_rechts" if self.TURN_SIDE == "right" else "prof_links", None))

    def paper_surface(self, nt, bsdf):
        """Papierfaser: feines Relief + rauer, kaum glänzender Strich."""
        bsdf.inputs["Roughness"].default_value = self.PAPER_ROUGH
        bsdf.inputs["Specular IOR Level"].default_value = self.PAPER_SPEC
        coord = nt.nodes.new("ShaderNodeTexCoord")
        noise = nt.nodes.new("ShaderNodeTexNoise")
        noise.inputs["Scale"].default_value = 2500.0
        noise.inputs["Detail"].default_value = 6.0
        bump = nt.nodes.new("ShaderNodeBump")
        bump.inputs["Strength"].default_value = 0.08
        bump.inputs["Distance"].default_value = 0.00005
        nt.links.new(noise.inputs["Vector"], coord.outputs["Object"])
        nt.links.new(bump.inputs["Height"], noise.outputs["Fac"])
        nt.links.new(bsdf.inputs["Normal"], bump.outputs["Normal"])
        return coord, noise


    def page_material(self, name, image_path, back_path=None):
        """Seitenmaterial. Mit back_path trägt die Rückseite (Backfacing) ein zweites Bild,
        U gespiegelt: Das Blatt dreht sich um den Falz, die Rückseite wird zur anderen Seite."""
        mat, nt, bsdf = self.new_material(name)
        self.paper_surface(nt, bsdf)
        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.image = bpy.data.images.load(image_path, check_existing=True)
        tex.extension = "EXTEND"
        tex.interpolation = "Cubic"
        farbe = tex.outputs["Color"]
        if back_path:
            uv = nt.nodes.new("ShaderNodeTexCoord")
            mapping = nt.nodes.new("ShaderNodeMapping")
            mapping.inputs["Scale"].default_value = (-1.0, 1.0, 1.0)
            mapping.inputs["Location"].default_value = (1.0, 0.0, 0.0)
            tex_b = nt.nodes.new("ShaderNodeTexImage")
            tex_b.image = bpy.data.images.load(back_path, check_existing=True)
            tex_b.extension = "EXTEND"
            tex_b.interpolation = "Cubic"
            geo = nt.nodes.new("ShaderNodeNewGeometry")
            wahl = nt.nodes.new("ShaderNodeMix")
            wahl.data_type = "RGBA"
            nt.links.new(mapping.inputs["Vector"], uv.outputs["UV"])
            nt.links.new(tex_b.inputs["Vector"], mapping.outputs["Vector"])
            nt.links.new(wahl.inputs["Factor"], geo.outputs["Backfacing"])
            nt.links.new(wahl.inputs["A"], tex.outputs["Color"])
            nt.links.new(wahl.inputs["B"], tex_b.outputs["Color"])
            farbe = wahl.outputs["Result"]
        # Druckfarbe liegt auf dem Papier: Bild mit Papierton multiplizieren,
        # Schwarz bleibt minimal aufgehellt (Offsetdruck erreicht kein echtes Schwarz).
        lift = nt.nodes.new("ShaderNodeMix")
        lift.data_type = "RGBA"
        lift.inputs["Factor"].default_value = 0.012
        lift.inputs["B"].default_value = (1, 1, 1, 1)
        mul = nt.nodes.new("ShaderNodeMix")
        mul.data_type = "RGBA"
        mul.blend_type = "MULTIPLY"
        mul.inputs["Factor"].default_value = 1.0
        mul.inputs["B"].default_value = self.PAPER
        nt.links.new(lift.inputs["A"], farbe)
        nt.links.new(mul.inputs["A"], lift.outputs["Result"])
        nt.links.new(bsdf.inputs["Base Color"], mul.outputs["Result"])
        return mat


    def stack_material(self):
        """Blattlagen unter der Schauseite: Papierton mit feiner Streuung je Lage."""
        mat, nt, bsdf = self.new_material("Papierlagen")
        self.paper_surface(nt, bsdf)
        info = nt.nodes.new("ShaderNodeObjectInfo")  # Zufallswert je Lage
        ramp = nt.nodes.new("ShaderNodeValToRGB")
        ramp.color_ramp.elements[0].color = tuple(c * 0.90 for c in self.PAPER[:3]) + (1.0,)
        ramp.color_ramp.elements[1].color = self.PAPER
        nt.links.new(ramp.inputs["Fac"], info.outputs["Random"])
        nt.links.new(bsdf.inputs["Base Color"], ramp.outputs["Color"])
        return mat


    def _graupappe_board(self):
        """Graue Finnpappe: matt, faserig, wolkig."""
        mat, nt, bsdf = self.new_material("Finnpappe")
        bsdf.inputs["Roughness"].default_value = 0.95
        bsdf.inputs["Specular IOR Level"].default_value = 0.1
        coord = nt.nodes.new("ShaderNodeTexCoord")
        col, hgt = board_color(nt, coord)
        bump = nt.nodes.new("ShaderNodeBump")
        bump.inputs["Strength"].default_value = 0.35
        bump.inputs["Distance"].default_value = 0.0001
        nt.links.new(bump.inputs["Height"], hgt)
        nt.links.new(bsdf.inputs["Base Color"], col)
        nt.links.new(bsdf.inputs["Normal"], bump.outputs["Normal"])
        return mat


    def _graupappe_edge(self):
        """Stirnkante der Pappe: heller und faseriger als die Fläche (Schnittkante, Lagen sichtbar)."""
        mat, nt, bsdf = self.new_material("Pappkante")
        bsdf.inputs["Roughness"].default_value = 1.0
        bsdf.inputs["Specular IOR Level"].default_value = 0.05
        coord = nt.nodes.new("ShaderNodeTexCoord")
        col, hgt = board_color(nt, coord)
        lift = nt.nodes.new("ShaderNodeMix")
        lift.data_type = "RGBA"
        lift.blend_type = "MULTIPLY"
        lift.inputs["Factor"].default_value = 1.0
        lift.inputs["B"].default_value = (1.45, 1.42, 1.35, 1.0)
        nt.links.new(lift.inputs["A"], col)
        bump = nt.nodes.new("ShaderNodeBump")
        bump.inputs["Strength"].default_value = 0.8
        bump.inputs["Distance"].default_value = 0.0002
        nt.links.new(bump.inputs["Height"], hgt)
        nt.links.new(bsdf.inputs["Base Color"], lift.outputs["Result"])
        nt.links.new(bsdf.inputs["Normal"], bump.outputs["Normal"])
        return mat


    def cover_stoff(self, nt, bsdf, coord, edge=False):
        """Grundfarbe und Höhenrelief des Covermaterials: (Farb-Ausgang, Höhen-Ausgang, Bump-Stärke, Bump-Distanz)."""
        m = self.CSPEC["material"]

        def rgb(c):
            n = nt.nodes.new("ShaderNodeRGB")
            n.outputs[0].default_value = (*c, 1.0)
            return n.outputs[0]

        def mult(col, f):
            n = nt.nodes.new("ShaderNodeMix")
            n.data_type = "RGBA"
            n.blend_type = "MULTIPLY"
            n.inputs["Factor"].default_value = 1.0
            n.inputs["B"].default_value = (*f, 1.0)
            nt.links.new(n.inputs["A"], col)
            return n.outputs["Result"]

        def fine(scale, vec=None):
            n = nt.nodes.new("ShaderNodeTexNoise")
            n.inputs["Scale"].default_value = scale
            n.inputs["Detail"].default_value = 6.0
            if vec is None:
                nt.links.new(n.inputs["Vector"], coord.outputs["Object"])
            else:
                mp = nt.nodes.new("ShaderNodeMapping")
                mp.inputs["Scale"].default_value = vec
                nt.links.new(mp.inputs["Vector"], coord.outputs["Object"])
                nt.links.new(n.inputs["Vector"], mp.outputs["Vector"])
            return n.outputs["Fac"]

        if m == "Graupappe":
            col, hgt = board_color(nt, coord)
            if self.CSPEC["tone"] != 1.0:
                col = mult(col, (self.CSPEC["tone"],) * 3)
            bsdf.inputs["Roughness"].default_value, bsdf.inputs["Specular IOR Level"].default_value = 0.95, 0.1
            return col, hgt, 0.35, 0.0001
        if m == "dickes Papier":              # Umschlagpapier: gestrichen, etwas weißer, seidenglänzend; die Kante ist hell
            # Glanz: mit Roughness 0,25 / Spec 0,6 spiegelte Druckschwarz das helle Studio (Repro, 55°): 100/255 statt ~24 wie
            # innen; COVER_DRUCK_GLANZ (gemeinsam mit weißem Karton) lässt einen leichten Schimmer
            bsdf.inputs["Roughness"].default_value, bsdf.inputs["Specular IOR Level"].default_value = COVER_DRUCK_GLANZ
            return rgb(tuple(min(1.0, x * (1.12 if edge else 1.05)) for x in self.PAPER[:3])), fine(2500.0), 0.03, 0.00002
        if m == "ohne Umschlag":              # nackter Block: das äußere Blatt, wie die Seiten
            bsdf.inputs["Roughness"].default_value = self.PAPER_ROUGH
            bsdf.inputs["Specular IOR Level"].default_value = self.PAPER_SPEC
            return rgb(self.PAPER[:3]), fine(2500.0), 0.08, 0.00005
        if m == "Kraftkarton":
            col, hgt = board_color(nt, coord)
            c = self.CSPEC["color"]
            col = mult(col, tuple(x / 0.31 * (1.25 if edge else 1.0) for x in c))
            bsdf.inputs["Roughness"].default_value, bsdf.inputs["Specular IOR Level"].default_value = 0.95, 0.08
            return col, hgt, 0.35, 0.0001
        if m == "Leinen":
            def faden(richtung):
                # Wave-Textur: n = Koordinate * Scale * 20, Periode = 2*pi / (20 * Scale); Scale 690 = ca. 0,45 mm = 22 Fäden/cm
                w = nt.nodes.new("ShaderNodeTexWave")
                w.wave_type = "BANDS"
                w.bands_direction = richtung
                w.wave_profile = "SIN"
                w.inputs["Scale"].default_value = 690.0
                w.inputs["Distortion"].default_value = 0.6
                w.inputs["Detail"].default_value = 0.0
                nt.links.new(w.inputs["Vector"], coord.outputs["Object"])
                return w.outputs["Fac"]

            def rechne(op, a, b, wert=None):
                n = nt.nodes.new("ShaderNodeMath")
                n.operation = op
                nt.links.new(n.inputs[0], a)
                if b is None:
                    n.inputs[1].default_value = wert
                else:
                    nt.links.new(n.inputs[1], b)
                return n.outputs["Value"]
            # Gewebe: senkrechte Fäden (Wellen in X und Y) plus waagerechte (Wellen in Z) ergeben das Fadengitter,
            # unabhängig von der Lage des Covers im Raum; langwellige Unregelmäßigkeit wie bei Leinengarn
            senkr = rechne("MULTIPLY", rechne("ADD", faden("X"), faden("Y")), None, 0.5)
            hn = rechne("MULTIPLY", rechne("ADD", senkr, faden("Z")), None, 0.5)
            slub = fine(70.0)
            hn = rechne("ADD", rechne("MULTIPLY", hn, None, 0.8), rechne("MULTIPLY", slub, None, 0.2))
            c = self.CSPEC["color"]
            shade = nt.nodes.new("ShaderNodeMapRange")
            shade.inputs["From Min"].default_value = 0.0
            shade.inputs["From Max"].default_value = 1.0
            shade.inputs["To Min"].default_value = 0.68
            shade.inputs["To Max"].default_value = 1.12
            nt.links.new(shade.inputs["Value"], hn)
            f = nt.nodes.new("ShaderNodeCombineColor")
            for k in range(3):
                nt.links.new(f.inputs[k], shade.outputs["Result"])
            col = nt.nodes.new("ShaderNodeMix")
            col.data_type = "RGBA"
            col.blend_type = "MULTIPLY"
            col.inputs["Factor"].default_value = 1.0
            col.inputs["A"].default_value = (*c, 1.0)
            nt.links.new(col.inputs["B"], f.outputs["Color"])
            bsdf.inputs["Roughness"].default_value, bsdf.inputs["Specular IOR Level"].default_value = 0.95, 0.05
            return col.outputs["Result"], hn, 2.5, 0.00025
        # weißer / schwarzer Karton: glatt, durchgefärbt bzw. gestrichen
        c = self.CSPEC["color"]
        if edge and m == "weißer Karton":
            c = tuple(min(1.0, x * 1.15) for x in c)
        # weißer Karton: seidenmatt wie dickes Papier, sonst spiegelt das Studiolicht milchig im Druckschwarz
        bsdf.inputs["Roughness"].default_value, bsdf.inputs["Specular IOR Level"].default_value = \
            COVER_DRUCK_GLANZ if m == "weißer Karton" else (0.8, 0.15)
        return rgb(c), fine(1800.0), 0.05, 0.00005


    def cover_material(self, name, image_path, hoehe_path=None):
        """Cover mit Motiv. Gelasert: dunkel eingebrannt (warm, leicht vertieft); gedruckt: Farbdruck auf dem
        Material; geprägt: nur Vertiefung, materialfarben. Standard (Graupappe, gelasert) wie bisher."""
        mat, nt, bsdf = self.new_material(name)
        coord = nt.nodes.new("ShaderNodeTexCoord")
        col, hgt, strength, dist = self.cover_stoff(nt, bsdf, coord)
        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.image = bpy.data.images.load(image_path, check_existing=True)
        tex.extension = "EXTEND"
        tex.interpolation = "Cubic"
        bw = nt.nodes.new("ShaderNodeRGBToBW")
        nt.links.new(bw.inputs["Color"], tex.outputs["Color"])
        bump1 = nt.nodes.new("ShaderNodeBump")
        bump1.inputs["Strength"].default_value = strength
        bump1.inputs["Distance"].default_value = dist
        nt.links.new(bump1.inputs["Height"], hgt)
        motif = self.CSPEC["motif"]
        mul = nt.nodes.new("ShaderNodeMix")
        mul.data_type = "RGBA"
        mul.blend_type = "MULTIPLY"
        mul.inputs["Factor"].default_value = 1.0
        nt.links.new(mul.inputs["A"], col)
        if motif == "gelasert":
            burn = nt.nodes.new("ShaderNodeValToRGB")          # Laserbrand: leicht warm, nicht reinschwarz
            burn.color_ramp.elements[0].position = 0.0
            burn.color_ramp.elements[0].color = (0.17, 0.14, 0.115, 1.0)
            burn.color_ramp.elements[1].position = 1.0
            burn.color_ramp.elements[1].color = (1.0, 1.0, 1.0, 1.0)
            nt.links.new(burn.inputs["Fac"], bw.outputs["Val"])
            nt.links.new(mul.inputs["B"], burn.outputs["Color"])
            depth = 0.25
        elif motif == "gedruckt":
            lift = nt.nodes.new("ShaderNodeMix")                # Druckfarbe: Schwarz bleibt minimal aufgehellt
            lift.data_type = "RGBA"
            lift.inputs["Factor"].default_value = COVER_DRUCK_SCHWARZ_LIFT
            lift.inputs["B"].default_value = (1, 1, 1, 1)
            nt.links.new(lift.inputs["A"], tex.outputs["Color"])
            nt.links.new(mul.inputs["B"], lift.outputs["Result"])
            depth = 0.0
        else:                                                   # geprägt: Materialfarbe, Motiv nur als Vertiefung (Höheninformation)
            mul.inputs["B"].default_value = (1, 1, 1, 1)
            if hoehe_path:                                      # weich gefiltertes Höhenbild vom Host: Kanten werfen Licht/Schatten
                ht = nt.nodes.new("ShaderNodeTexImage")
                ht.image = bpy.data.images.load(hoehe_path, check_existing=True)
                ht.image.colorspace_settings.name = "Non-Color"
                ht.extension = "EXTEND"
                ht.interpolation = "Cubic"
                nt.links.new(bw.inputs["Color"], ht.outputs["Color"])
            depth = 1.0
        nt.links.new(bsdf.inputs["Base Color"], mul.outputs["Result"])
        if depth > 0.0:
            bump2 = nt.nodes.new("ShaderNodeBump")
            bump2.inputs["Strength"].default_value = depth
            bump2.inputs["Distance"].default_value = 0.00015 if motif == "gelasert" else 0.0004     # Prägetiefe 0,4 mm
            nt.links.new(bump2.inputs["Height"], bw.outputs["Val"])
            nt.links.new(bump2.inputs["Normal"], bump1.outputs["Normal"])
            nt.links.new(bsdf.inputs["Normal"], bump2.outputs["Normal"])
        else:
            nt.links.new(bsdf.inputs["Normal"], bump1.outputs["Normal"])
        return mat


    def _cover_plain(self, name, edge):
        mat, nt, bsdf = self.new_material(name)
        coord = nt.nodes.new("ShaderNodeTexCoord")
        col, hgt, strength, dist = self.cover_stoff(nt, bsdf, coord, edge=edge)
        bump = nt.nodes.new("ShaderNodeBump")
        bump.inputs["Strength"].default_value = strength
        bump.inputs["Distance"].default_value = dist
        nt.links.new(bump.inputs["Height"], hgt)
        nt.links.new(bsdf.inputs["Base Color"], col)
        nt.links.new(bsdf.inputs["Normal"], bump.outputs["Normal"])
        return mat


    def board_material(self):
        """Cover ohne Motiv (Rückseite, Innenseite, Boden): Material wie das Cover."""
        return self._graupappe_board() if (self.CSPEC["material"] == "Graupappe" and self.CSPEC["tone"] == 1.0) else self._cover_plain("Covermaterial", False)


    def board_edge_material(self):
        """Stirnkante: Graupappe heller und faseriger, Karton dünn und hell, Leinen als umgeschlagener Bezug."""
        return self._graupappe_edge() if (self.CSPEC["material"] == "Graupappe" and self.CSPEC["tone"] == 1.0) else self._cover_plain("Coverkante", True)


    def sheet(self, name, sign, h, bow, thickness, mat, uv=False, shift=0.0, jitter=0.0, wave=(0.0, 0.0), lift=0.0):
        """Ein Blatt bzw. eine Blattlage. sign = -1 links, +1 rechts.

        shift verschiebt die Außenkante (negativ = zurückgezogen).
        """
        name = self.p + name
        prof = blattprofil(h, bow, w=self.W, cover_t=self.COVER_T, gutter=self.GUTTER, broad=self.BROAD, theta0=self.THETA0, lift=lift, nx=NX,
                           gutter_z=self.GUTTER_Z)
        dx = shift + random.uniform(-1, 1) * jitter
        dy = random.uniform(-1, 1) * jitter
        rot = random.uniform(-1, 1) * jitter / self.W  # minimal verdreht eingebunden
        verts, uvs, zeilen = [], [], []
        for j in range(NY + 1):
            v = j / NY
            y0 = (v - 0.5) * self.D
            zeilen.append([])
            xx_vor = 0.0
            for x, z, u in prof:
                hinge = min(1.0, u * 4.0)  # am Falz fixiert
                xx = max(xx_vor, x + (dx - rot * y0) * hinge)   # nie hinter den Falz und nie zurück: schmale Bücher, lose Blätter
                xx_vor = xx
                yy = y0 + (dy + rot * x) * hinge
                # leichte Welligkeit des Papiers (für alle Lagen einer Seite identisch,
                # sonst durchdringen sie sich)
                zz = z + 0.00015 * self.IMP * hinge * math.sin(wave[0] + 4.0 * v + 2.2 * u) \
                    * math.sin(wave[1] + 3.1 * u)
                verts.append((sign * xx, yy, zz))
                zeilen[-1].append((xx, zz, u))
                uvs.append((u if sign > 0 else 1.0 - u, v))
        self.FLAECHEN[sign].append(zeilen)
        faces = []
        for j in range(NY):
            for i in range(NX):
                a = j * (NX + 1) + i
                quad = (a, a + 1, a + NX + 2, a + NX + 1)
                faces.append(quad if sign > 0 else quad[::-1])  # Normale nach oben
        mesh = bpy.data.meshes.new(name)
        mesh.from_pydata(verts, [], faces)
        dick = thickness > 1.05 * self.SHEET_T      # Einzelblatt (auch bei Gleitkomma-Rest) bleibt eine Fläche
        if not dick:
            mesh.polygons.foreach_set("use_smooth", [True] * len(faces))
        if uv:
            layer = mesh.uv_layers.new(name="UVMap")
            for loop in mesh.loops:
                layer.data[loop.index].uv = uvs[loop.vertex_index]
        mesh.materials.append(mat)
        obj = bpy.data.objects.new(name, mesh)
        self.add(obj)
        if dick:
            # Einzelblätter bleiben Flächen: 0,12 mm sind unsichtbar, und geglättete
            # Solidify-Ränder erzeugen einen falschen Helligkeitsverlauf an der Blattkante.
            solid = obj.modifiers.new("Dicke", "SOLIDIFY")
            solid.thickness = thickness
            solid.offset = -1.0
        return obj, prof


    def block_heights(self, h_top):
        """Höhen der Bündel im Block von oben nach unten, wechselnde Stärke."""
        heights, h = [h_top], h_top
        while True:
            h -= self.SHEET_T * random.choice((1, 2, 3, 5))
            if h <= self.COVER_T + 2 * self.SHEET_T:
                return heights + [self.COVER_T + self.SHEET_T]
            heights.append(h)


    def book_half(self, sign, block_h, image_path):
        tag = "L" if sign < 0 else "R"
        h_top = self.COVER_T + max(block_h, 3 * self.SHEET_T)
        wave = (random.uniform(0, 6.28), random.uniform(0, 6.28))

        # Lose aufliegende Einzelblätter (buchgeometrie.lose_blaetter); die dickere Buchhälfte trägt mehr davon
        share = block_h / self.T
        n_loose = max(1, min(round(3 + 11 * share), int(block_h / self.SHEET_T) - 2))
        h_block = h_top - n_loose * self.SHEET_T
        block_bow, loose = lose_blaetter(self.BOW, self.LOOSE, share, n_loose, h_block, self.SHEET_T, random)
        # Abhebende Kanten: eigene Zufallsfolge, damit die Repro-Folge unberührt bleibt
        lift_rng = random.Random(self.spec["seed"] + (1000 if sign > 0 else 1001))      # je Hälfte eigene Folge: keine gespiegelten Kantenhebungen
        lift_sum, lifts = 0.0, []
        for k in range(n_loose):
            if self.EDGE_LIFT > 0:
                lift_sum += lift_rng.uniform(0.0, 0.0007) * self.EDGE_LIFT
            lifts.append(lift_sum)
        prof_top = None
        for k, (h, bow_k, shift_k) in enumerate(loose):
            top = k == n_loose - 1
            mat = self.page_material(f"Druck_{tag}", image_path) if top else self.mat_stack
            obj_blatt, prof = self.sheet(f"Blatt_{tag}_{k}", sign, h, bow_k, self.SHEET_T, mat, uv=top, shift=shift_k,
                            jitter=0.0 if top else 0.0004 * self.IMP, wave=wave, lift=lifts[k])
            if top:
                prof_top = prof
                self.seiten_objekte["left" if sign < 0 else "right"] = obj_blatt

        # Fester Block darunter: tiefere Lagen ragen außen leicht vor (Fächerung).
        heights = self.block_heights(h_block)
        for k in range(len(heights) - 1):
            h = heights[k]
            self.sheet(f"Lage_{tag}_{k}", sign, h, block_bow * h / h_block, h - heights[k + 1], self.mat_stack,
                  shift=self.FAN * (h_block - h), jitter=0.0002 * self.IMP, wave=wave)
        # Einband: flach auf dem Tisch
        cw, cd = self.W + self.OVERHANG + self.EX, self.D + 2 * (self.OVERHANG + self.EX)
        mesh = bpy.data.meshes.new(f"{self.p}Einband_{tag}")
        x0, x1 = (0.0, sign * cw) if sign > 0 else (sign * cw, 0.0)
        v = [(x, y, z) for z in (0.0, self.COVER_T) for x, y in
             ((x0, -cd / 2), (x1, -cd / 2), (x1, cd / 2), (x0, cd / 2))]
        f = [(3, 2, 1, 0), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
        mesh.from_pydata(v, [], f)
        mesh.materials.append(self.mat_cover)
        self.add(bpy.data.objects.new(mesh.name, mesh))
        return prof_top


    def slab(self, name, x0, x1, y0, y1, z0, z1, mat_top, mat_side, image_top=False):
        """Quader; Oberseite mit mat_top (optional UV 0..1 über die Fläche), Rest mat_side."""
        name = self.p + name
        v = [(x, y, z) for z in (z0, z1) for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]
        f = [(3, 2, 1, 0), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
        mesh = bpy.data.meshes.new(name)
        mesh.from_pydata(v, [], f)
        mesh.materials.append(mat_side)
        mesh.materials.append(mat_top)
        mesh.polygons[1].material_index = 1
        if image_top:
            layer = mesh.uv_layers.new(name="UVMap")
            uv = {4: (0, 0), 5: (1, 0), 6: (1, 1), 7: (0, 1)}
            for loop in mesh.loops:
                layer.data[loop.index].uv = uv.get(loop.vertex_index, (0, 0))
        obj = bpy.data.objects.new(name, mesh)
        self.add(obj)
        return obj


    def board_flex(self, name, frame, s0, s1, d0, d1, y0, y1, mat_top, mat_side, image_top=False, flip_u=False, amp=0.0, seed=0,
                   n_s=28, n_y=36):
        """Biegsamer Umschlag (dickes Papier): wie board(), aber als Gitter; die Ecken am Vorderschnitt geben nach und der
        Umschlag ist leicht wellig (buchgeometrie.cover_biegung, seed-stabil). Die Auslenkung geht nach außen (+d).
        Die Bildseite (Ebene „o“) bekommt ihre UV direkt aus den Gitterindizes: 0..1 über die ganze Fläche, unabhängig von
        der Lage des Rahmens (stehend ist er an der Stelle d = 0 ein ganz anderer als am starren Deckel)."""
        import bmesh
        name = self.p + name
        bm = bmesh.new()
        gitter = {}
        biegung = cover_biegung_funktion(amp, seed)
        for j in range(n_y + 1):
            for i in range(n_s + 1):
                sr, yr = i / n_s, j / n_y
                b = biegung(sr, 2.0 * yr - 1.0)
                for ebene, d in (("u", d0), ("o", d1)):
                    gitter[(ebene, i, j)] = bm.verts.new(frame(s0 + (s1 - s0) * sr, d + b, y0 + (y1 - y0) * yr))
        oben = []                                  # (Fläche, Spalte, Zeile) der Bildseite
        for j in range(n_y):
            for i in range(n_s):
                oben.append((bm.faces.new([gitter[("o", i, j)], gitter[("o", i + 1, j)], gitter[("o", i + 1, j + 1)], gitter[("o", i, j + 1)]]), i, j))
                bm.faces.new([gitter[("u", i, j)], gitter[("u", i, j + 1)], gitter[("u", i + 1, j + 1)], gitter[("u", i + 1, j)]])
        for i in range(n_s):
            for j0, j1 in ((0, 0), (n_y, n_y)):
                bm.faces.new([gitter[("u", i, j0)], gitter[("u", i + 1, j0)], gitter[("o", i + 1, j0)], gitter[("o", i, j0)]])
        for j in range(n_y):
            for i0 in (0, n_s):
                bm.faces.new([gitter[("u", i0, j)], gitter[("u", i0, j + 1)], gitter[("o", i0, j + 1)], gitter[("o", i0, j)]])
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
        mesh = bpy.data.meshes.new(name)
        uv_layer = bm.loops.layers.uv.new("UVMap") if image_top else None
        index = {gitter[("o", i, j)]: (i, j) for j in range(n_y + 1) for i in range(n_s + 1)}
        for f in bm.faces:
            f.material_index = 0
            f.smooth = False
        for f, _i, _j in oben:
            f.material_index = 1
            f.smooth = True
            if uv_layer is not None:
                for l in f.loops:
                    i, j = index[l.vert]
                    u = i / n_s
                    l[uv_layer].uv = (1.0 - u if flip_u else u, j / n_y)
        bm.to_mesh(mesh)
        bm.free()
        mesh.materials.append(mat_side)
        mesh.materials.append(mat_top)
        obj = bpy.data.objects.new(name, mesh)
        self.add(obj)
        return obj


    def thread_material(self, name="Faden"):
        """Garn: Principled BSDF mit Sheen (matte Fasern), leichte Farbschwankung entlang des Fadens."""
        m, nt, bsdf = self.new_material(name)
        col = tuple(self.spec.get("thread_color", (0.55, 0.10, 0.04)))
        bsdf.inputs["Roughness"].default_value = 0.7
        bsdf.inputs["Specular IOR Level"].default_value = 0.25
        if "Sheen Weight" in bsdf.inputs:
            bsdf.inputs["Sheen Weight"].default_value = 0.7
            bsdf.inputs["Sheen Roughness"].default_value = 0.4
        coord = nt.nodes.new("ShaderNodeTexCoord")
        noise = nt.nodes.new("ShaderNodeTexNoise")
        noise.inputs["Scale"].default_value = 900.0
        noise.inputs["Detail"].default_value = 4.0
        mix = nt.nodes.new("ShaderNodeMix")
        mix.data_type = "RGBA"
        mix.blend_type = "MULTIPLY"
        mix.inputs["Factor"].default_value = 0.35
        mix.inputs["A"].default_value = (*col, 1.0)
        nt.links.new(noise.inputs["Vector"], coord.outputs["Object"])
        nt.links.new(mix.inputs["B"], noise.outputs["Color"])
        nt.links.new(bsdf.inputs["Base Color"], mix.outputs["Result"])
        return m


    def _poly_curve(self, name, pts, rad, mat, res=2):
        self._poly_kurven(name, [pts], rad, mat, res)


    def _poly_kurven(self, name, pfade, rad, mat, res=2):
        """Ein Kurvenobjekt mit einem Poly-Spline je Pfad (gleicher Radius): weit weniger Objekte als ein Objekt je Faser."""
        if not pfade:
            return
        name = self.p + name
        curve = bpy.data.curves.new(name, "CURVE")
        curve.dimensions = "3D"
        curve.bevel_depth = rad
        curve.bevel_resolution = res
        curve.use_fill_caps = True
        for pts in pfade:
            sp = curve.splines.new("POLY")
            sp.points.add(len(pts) - 1)
            for i, (x, y, z) in enumerate(pts):
                sp.points[i].co = (x, y, z, 1.0)
        curve.materials.append(mat)
        self.add(bpy.data.objects.new(name, curve))


    def thread_ply(self, name, pts, rad, mat, rng, fuzz=True):
        """Garn aus 3 verdrillten Plies (Zwirn) entlang des Pfads, dazu feine abstehende Fasern.
        rad = Außenradius des Garns (18/3 Leinen: Ø ca. 0,55 mm)."""
        path = _resample(pts, rad * 0.45)
        if len(path) < 3:
            return
        d_ply = rad * 2 / 2.15
        ring = d_ply / math.sqrt(3.0)
        pitch = rad * 5.0
        phase = rng.uniform(0, 6.28)
        up = Vector((0, 0, 1))
        frames, s_acc = [], 0.0
        for i, p in enumerate(path):
            t = (path[min(i + 1, len(path) - 1)] - path[max(i - 1, 0)]).normalized()
            u = t.cross(up)
            u = u.normalized() if u.length > 1e-4 else Vector((1, 0, 0))
            v = t.cross(u)
            if i:
                s_acc += (path[i] - path[i - 1]).length
            frames.append((p, u, v, s_acc))
        for k in range(3):
            ph = phase + k * 2 * math.pi / 3
            pl = []
            for p, u, v, sa in frames:
                ang = ph + 2 * math.pi * sa / pitch
                pl.append(p + u * (ring * math.cos(ang)) + v * (ring * math.sin(ang)))
            self._poly_curve(f"{name}_ply{k}", pl, d_ply / 2, mat)
        if fuzz:
            lose = []
            for k in range(rng.randint(3, 9)):  # lose Fasern, spiralig um das Garn
                ph = rng.uniform(0, 6.28)
                rr = rad * rng.uniform(1.0, 1.5)
                pl = []
                for p, u, v, sa in frames:
                    ang = ph + 2 * math.pi * sa / (pitch * 1.3)
                    pl.append(p + u * (rr * math.cos(ang)) + v * (rr * math.sin(ang)))
                lose.append(pl)
            self._poly_kurven(f"{name}_fuzz", lose, rad * 0.05, mat, res=0)
            einzel = []
            for _ in range(max(6, len(path) // 5)):  # abstehende Einzelfasern
                i = rng.randrange(len(frames))
                p, u, v, _s = frames[i]
                ang = rng.uniform(0, 6.28)
                dirn = (u * math.cos(ang) + v * math.sin(ang)).normalized()
                t = (frames[min(i + 1, len(frames) - 1)][0] - frames[max(i - 1, 0)][0]).normalized()
                ln = rng.uniform(0.0004, 0.0014)
                tip = p + dirn * ln + t * rng.uniform(-0.0004, 0.0004)
                mid = p + dirn * ln * 0.5 + t * rng.uniform(-0.0002, 0.0002)
                einzel.append([tuple(p + dirn * rad * 0.7), tuple(mid), tuple(tip)])
            self._poly_kurven(f"{name}_fib", einzel, rad * 0.035, mat, res=0)


    def station_ys(self, rows):
        margin = min(0.022, self.D * 0.12)        # schmale Hefte: Stationen bleiben innerhalb der Buchhöhe in der richtigen Reihenfolge
        return [-self.D / 2 + margin + (self.D - 2 * margin) * (k + 1) / (rows + 1) for k in range(rows)]


    def stand_fn(self, sign, t_h, beta0, fan, lagen, rng, zoff):
        """Hälfte eines stehenden, geöffneten Buchs (Rücken zur Kamera bei -Y, Buchhöhe = Welt-Z).
        s = Weg ab Rücken, d = Stapelposition (Deckel bei d = t_h), y = Buchhöhe.
        Rücken: die Lagen liegen lückenlos nebeneinander auf einer gemeinsamen Achse (Buchmitte x = 0); die Austritts-
        richtung dreht von der Deckelrichtung (außen) bis senkrecht (Mitte). Ab s0 öffnen sich die Lagen zum
        Vorderschnitt, innere stärker.
        Fächer Blatt für Blatt (buchgeometrie.FaecherModell, skaliert mit IMP): jedes Blatt hat seinen eigenen Endwinkel,
        monoton über die Stapelposition, gleichmäßig über den Öffnungswinkel verteilt; die Lagen sind höchstens als leichte
        Verdichtung erkennbar. Sanfte Abweichungen in Winkel, Biegung und Verwindung, keine Ausreißer."""
        s0 = 0.005
        deg = math.pi / 180.0
        fan = max(1.0 * deg, min(fan, beta0 - 3.0 * deg))       # innerste Blätter überkreuzen die Buchmitte nicht; Fächer mindestens 1°
        # Fächer Blatt für Blatt: ein stetiger Endwinkel über die Stapelposition (siehe buchgeometrie.FaecherModell)
        lagen_c = sorted(((t_h - d1, t_h - d0, nb_) for d0, d1, nb_ in lagen))
        # leere Hälfte (dünnes Heft, eine Lage): nur der Deckel steht da; t_h = 0, f() nimmt immer den starren Zweig
        modell = FaecherModell(lagen_c, beta0, fan, self.IMP * self.PAPER_STIFF, rng.randrange(10 ** 9)) if lagen_c and t_h > 0 else None
        k = t_h / beta0

        def f(s, d, y, sc=0.0):
            c = t_h - d
            if c <= 0.0:                         # Deckelstärke außerhalb: starr in Deckelrichtung
                b0, b_end, s1 = beta0, beta0, self.W
                ax = k * math.sin(beta0) + (-c) * math.cos(beta0)
                ay = k * (math.cos(beta0) - 1.0) - (-c) * math.sin(beta0)
            else:
                b0 = beta0 * (1.0 - min(c, t_h) / t_h)
                ax, ay = k * math.sin(b0), k * (math.cos(b0) - 1.0)
                b_end = modell.ende(c) + modell.twist(c) * y / (self.D / 2)
                s1 = 0.4 * self.W * modell.bogen(c)   # lange, weiche Öffnung: kein Knick; benachbarte Blätter biegen ähnlich
            px, py = ax, ay
            if s < 0.0:
                px, py = px + math.sin(b0) * s, py + math.cos(b0) * s
            else:
                sa = min(s, s0)
                px += math.sin(b0) * sa
                py += math.cos(b0) * sa
                if s > s0:
                    m = max(6, int((s - s0) / 0.004))
                    ds = (s - s0) / m
                    for q in range(m):
                        sig = s0 + (q + 0.5) * ds
                        t = min(1.0, (sig - s0) / s1)
                        w = t * t * (3 - 2 * t)              # weiche Öffnung
                        b = b0 + (b_end - b0) * w
                        px += math.sin(b) * ds
                        py += math.cos(b) * ds
            return (sign * px, py, y + zoff)
        return f


    def falz_material(self):
        mat_paper, nt, bsdf = self.new_material("Falzpapier")
        self.paper_surface(nt, bsdf)
        bsdf.inputs["Roughness"].default_value = 0.85 + (self.PAPER_ROUGH - 0.72)
        bsdf.inputs["Specular IOR Level"].default_value = 0.08 * self.PAPER_SPEC / 0.25
        coord = nt.nodes.new("ShaderNodeTexCoord")
        mp = nt.nodes.new("ShaderNodeMapping")
        mp.inputs["Scale"].default_value = (4000.0, 120.0, 4000.0)
        fib = nt.nodes.new("ShaderNodeTexNoise")
        fib.inputs["Detail"].default_value = 8.0
        bmp = nt.nodes.new("ShaderNodeBump")
        bmp.inputs["Strength"].default_value = 0.2
        bmp.inputs["Distance"].default_value = 0.0001
        nt.links.new(mp.inputs["Vector"], coord.outputs["Object"])
        nt.links.new(fib.inputs["Vector"], mp.outputs["Vector"])
        nt.links.new(bmp.inputs["Height"], fib.outputs["Fac"])
        nt.links.new(bsdf.inputs["Normal"], bmp.outputs["Normal"])
        oi = nt.nodes.new("ShaderNodeObjectInfo")
        tone = nt.nodes.new("ShaderNodeMapRange")
        tone.inputs["To Min"].default_value = 0.9
        tone.inputs["To Max"].default_value = 1.08
        shade = nt.nodes.new("ShaderNodeMix")
        shade.data_type = "RGBA"
        shade.blend_type = "MULTIPLY"
        shade.inputs["Factor"].default_value = 1.0
        shade.inputs["A"].default_value = tuple(c * (0.97 if self.COVER == "stand" else 0.62) for c in self.PAPER[:3]) + (1.0,)  # Rücken streift hell: Albedo senken (stehend: Seiten fast weiß)
        nt.links.new(tone.inputs["Value"], oi.outputs["Random"])
        nt.links.new(shade.inputs["B"], tone.outputs["Result"])
        # Fugen zwischen den gerundeten Lagen: Umgebungsverdeckung dunkelt nur enge Spalten ab
        ao = nt.nodes.new("ShaderNodeAmbientOcclusion")
        ao.inputs["Distance"].default_value = 0.0012 if self.COVER == "stand" else 0.0030
        ao.only_local = True
        rng_ao = nt.nodes.new("ShaderNodeMapRange")
        rng_ao.inputs["From Min"].default_value = 0.45
        rng_ao.inputs["From Max"].default_value = 0.90
        rng_ao.inputs["To Min"].default_value = 0.40 if self.COVER == "stand" else 0.05
        rng_ao.inputs["To Max"].default_value = 1.0
        dark = nt.nodes.new("ShaderNodeMix")
        dark.data_type = "RGBA"
        dark.blend_type = "MULTIPLY"
        dark.inputs["Factor"].default_value = 1.0
        nt.links.new(rng_ao.inputs["Value"], ao.outputs["AO"])
        nt.links.new(dark.inputs["A"], shade.outputs["Result"])
        nt.links.new(dark.inputs["B"], rng_ao.outputs["Result"])
        nt.links.new(bsdf.inputs["Base Color"], dark.outputs["Result"])
        if self.COVER == "stand":
            # dünne Blätter: Licht scheint durch (Gegenlicht hellt die Zwischenräume weich auf)
            tr = nt.nodes.new("ShaderNodeBsdfTranslucent")
            nt.links.new(tr.inputs["Color"], dark.outputs["Result"])
            mixs = nt.nodes.new("ShaderNodeMixShader")
            mixs.inputs["Fac"].default_value = min(0.7, 0.35 * self.PAPER_TRANS)
            out = nt.nodes["Material Output"]
            nt.links.new(mixs.inputs[1], bsdf.outputs["BSDF"])
            nt.links.new(mixs.inputs[2], tr.outputs["BSDF"])
            nt.links.new(out.inputs["Surface"], mixs.outputs["Shader"])
        return mat_paper


    def lage_bauen(self, name, frame, d0, d1, nb, w_end, rng, mat, sign=1, dicht=False):
        """Eine Lage: nb ineinander gesteckte Bögen (U-Streifen Blatt-Falz-Blatt, je Blatt echte Dicke).
        Falz außen bei s = 0. Gibt (Mitte d, halbe Breite, Falzhöhe) für den Faden zurück.
        sign = -1: der Rahmen spiegelt die Hälfte, die Flächen werden umgekehrt gewunden (Normalen nach außen).
        dicht: Stützstellen der Blätter zum Falz hin eng (quadratisch), damit Rahmen mit Biegung dort (flip) rund werden."""
        t = d1 - d0
        pt = t / (2 * nb)
        r0 = t / 2
        ek = rng.uniform(1.25, 1.7)          # Falz: gerundetes Paket, Fugen dazwischen
        sc = ek * r0
        dc = (d0 + d1) / 2
        ph = (rng.uniform(0, 6.28), rng.uniform(0, 6.28))
        amp = 0.00005 * self.IMP
        na, nl, ny = 12, (24 if dicht else 6), 8

        def anteil(t):                                    # Ort entlang des Blatts ab dem Falz (0) bis zum Vorderschnitt (1)
            return t * t if dicht else t
        for k in range(nb):
            rk = r0 - (k + 0.5) * pt
            we = w_end - rng.uniform(0.0, 0.0003) * self.IMP
            tail = rng.uniform(0.0, 0.00025) * self.IMP
            path = []
            for j in range(nl + 1):                       # Blatt A: Vorderschnitt -> Falz
                path.append((sc + (we - sc) * anteil(1.0 - j / nl), dc - rk))
            for j in range(1, na):                        # Falzrundung
                a = math.pi * j / na
                path.append((sc - ek * rk * math.sin(a), dc - rk * math.cos(a)))
            for j in range(nl + 1):                       # Blatt B: Falz -> Vorderschnitt
                path.append((sc + (we - sc) * anteil(j / nl), dc + rk))
            verts, faces = [], []
            for jy in range(ny + 1):
                y = (-self.D / 2 + tail) + (self.D - 2 * tail) * jy / ny
                for sv, dv in path:
                    wv = amp * math.sin(ph[0] + 22.0 * sv) * math.sin(ph[1] + 6.0 * y / self.D) * min(1.0, sv / 0.02)
                    verts.append(frame(sv, dv + wv, y, sc))
            row = len(path)
            for jy in range(ny):
                for q in range(row - 1):
                    i0 = jy * row + q
                    quad = (i0, i0 + 1, i0 + row + 1, i0 + row)
                    faces.append(quad if sign > 0 else quad[::-1])
            mesh = bpy.data.meshes.new(f"{self.p}Falz_{name}_{k}")
            mesh.from_pydata(verts, [], faces)
            mesh.polygons.foreach_set("use_smooth", [True] * len(faces))
            mesh.materials.append(mat)
            obj = bpy.data.objects.new(mesh.name, mesh)
            self.add(obj)
            sol = obj.modifiers.new("Dicke", "SOLIDIFY")
            sol.thickness = pt * 0.88
            sol.offset = 0.0
        return dc, t / 2 * 0.99, sc


    def board(self, name, frame, s0, s1, d0, d1, y0, y1, mat_top, mat_side, image_top=False, flip_u=False):
        """Pappdeckel im Rahmen. Oberseite (d1) mit mat_top."""
        name = self.p + name
        v = [frame(s, d, y) for d in (d0, d1) for s, y in ((s0, y0), (s1, y0), (s1, y1), (s0, y1))]
        f = [(3, 2, 1, 0), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
        n_ref = Vector(frame(0, 1, 0)) - Vector(frame(0, 0, 0))
        a, b, c = (Vector(v[i]) for i in (4, 5, 6))
        if (b - a).cross(c - b).dot(n_ref) < 0:
            f = [fc[::-1] for fc in f]
        mesh = bpy.data.meshes.new(name)
        mesh.from_pydata(v, [], f)
        mesh.materials.append(mat_side)
        mesh.materials.append(mat_top)
        mesh.polygons[1].material_index = 1
        if image_top:
            layer = mesh.uv_layers.new(name="UVMap")
            uv = {4: (0, 0), 5: (1, 0), 6: (1, 1), 7: (0, 1)}
            if flip_u:
                uv = {k: (1 - u, w) for k, (u, w) in uv.items()}
            for loop in mesh.loops:
                layer.data[loop.index].uv = uv.get(loop.vertex_index, (0, 0))
        obj = bpy.data.objects.new(name, mesh)
        self.add(obj)
        return obj


    def faden_auf_lagen(self, frame, ridges, rows, rng, tag, si0=0):
        """Heftfaden auf den Lagenrücken einer Block-Hälfte. ridges: [(Mitte d, halbe Breite, Falzhöhe)] in
        Stapelrichtung. Faden tritt an den Stationen aus dem Falz, liegt als Stück auf der Lage und führt
        über die Fuge zur Nachbarlage (Leitermuster); Kettstich an Kopf und Fuß."""
        n = len(ridges)
        if not n:                    # leere Hälfte (dünnes Heft): kein Rücken, kein Faden
            return
        r_th = 0.00027  # Leinengarn 18/3: Ø ca. 0,55 mm

        def hoehe(d):
            """Rückenhöhe (nach außen, negatives s) über dem Falzgrund bei Stapelposition d."""
            for dc, a0, hr in ridges:
                t = (d - dc) / a0
                if abs(t) < 1:
                    return hr * math.sqrt(1 - t * t)
            return 0.0

        def punkt(d, extra, y):
            sc = ridges[min(range(n), key=lambda i: abs(ridges[i][0] - d))][2]
            return frame(sc - hoehe(d) - extra, d, y, sc)  # Falzgrund bei s = sc, Scheitel bei s = 0

        mat = self.thread_material()
        stat = self.station_ys(rows)
        rand = min(0.006, self.D * 0.12)
        kopf, fuss = -self.D / 2 + rand, self.D / 2 - rand
        for si, (y0, amp) in enumerate([(y, 0.0011) for y in stat] + [(kopf, 0.0014), (fuss, 0.0014)]):
            y0 += rng.uniform(-0.0006, 0.0006)
            pts = []
            for i in range(n):
                up = ((i + si + si0) % 2 == 0)
                a1 = amp * rng.uniform(0.75, 1.15)
                ya, yb = (y0 - a1, y0 + a1) if up else (y0 + a1, y0 - a1)
                dci = ridges[i][0] + rng.uniform(-0.04, 0.04) * ridges[i][1] * 2
                dy = rng.uniform(-0.0003, 0.0003)
                for q in range(4):
                    pts.append(punkt(dci, r_th * 0.6 + rng.uniform(0, 0.00012), ya + dy + (yb - ya) * q / 3))
                if i < n - 1:
                    nd = ridges[i + 1][0]
                    for q in range(1, 5):
                        dd = dci + (nd - dci) * q / 5
                        pts.append(punkt(dd, r_th * 0.8, yb + rng.uniform(-0.00012, 0.00012)))
            self.thread_ply(f"Heftung_{tag}{si}", pts, r_th * rng.uniform(0.92, 1.08), mat, rng)


    def block_haelfte(self, tag, frame, lagen, w_end, rng, mat, sign=1, dicht=False):
        """lagen: [(d0, d1, nb)] von der Spreizseite (d klein) zum Deckel (d groß)."""
        ridges = [self.lage_bauen(f"{tag}{i}", frame, d0, d1, nb, w_end, rng, mat, sign, dicht) for i, (d0, d1, nb) in enumerate(lagen)]
        return ridges


    def buchblock(self, modus):
        """closed: liegendes, zugeklapptes Buch, Rücken links, Titel oben.
        flip: in der Mitte aufgeschlagen, Gesicht nach unten, beide Hälften flach; Deckel oben, dazwischen
        der aufgewölbte Rücken mit den Lagen."""
        rng = random.Random(self.spec["seed"] + 3000)
        nb = max(4, min(6, int(self.spec.get("bogen_pro_lage", 4))))
        lay = lagen_layout(self.T, self.spec.get("pages_total", 100), nb)
        rows = max(1, int(self.spec.get("thread_rows", 5)))
        mat = self.falz_material()
        mat_edge = self.board_edge_material()
        mat_front = self.cover_material("Deckel_Titel", self.spec["right_png"], self.spec.get("cover_hoehe_png"))
        EX = self.CSPEC.get("overhang_mm", 0.0) * MM         # dickes Papier: Umschlag steht am Schnitt über
        FLEX = self.CSPEC.get("flex_mm", 0.0) * MM           # dickes Papier: biegsam
        cd = self.D + 2 * (self.OVERHANG + EX)
        sb = 0.0004                           # Deckelkante am Rücken: Lagenscheitel ragen etwas vor
        faden = self.spec.get("binding", "none") == "faden"
        if modus == "closed":
            cw = self.W + self.OVERHANG + EX
            if self.FRAME_FIX:       # Rücken bei x = 0: rechts = Titel oben, Buch nach +x; links = Rückseite oben, Buch nach -x
                links = self.CLOSED_SIDE == "left"
                fr = frame_fn(0.0, self.COVER_T, -1 if links else 1, 0, 0, 1)
                if links:
                    mat_front = self.cover_material("Deckel_Rueck", self.spec["left_png"], self.spec.get("cover_hoehe_back_png"))
            else:
                links = False
                fr = frame_fn(-cw / 2, self.COVER_T, 1, 0, 0, 1)
            # Klappen: oben liegt der Titel (vorn) bzw. bei Rückseite oben die hintere; Klappen liegen innen am Deckel, der Deckel
            # steht dafür um den Hub vom Block ab (Boden: der Block rückt hoch, der Boden bleibt auf dem Tisch)
            oben_vorn = not links
            kl_oben = self.klappen_an("vorne" if oben_vorn else "hinten")
            kl_unten = self.klappen_an("hinten" if oben_vorn else "vorne")
            hub = self.klappen_hub()[3]
            dt, db = (hub if kl_oben else 0.0), (hub if kl_unten else 0.0)
            if db:
                fr = frame_fn(fr(0, 0, 0)[0], self.COVER_T + db, -1 if links else 1, 0, 0, 1)
            ridges = self.block_haelfte("", fr, lay, self.W, rng, mat, -1 if links else 1)
            if faden:
                self.faden_auf_lagen(fr, ridges, rows, rng, "")
            self.board("Boden", fr, sb, cw, -self.COVER_T - db, -db, -cd / 2, cd / 2, self.mat_cover, self.mat_cover)
            if FLEX > 0:
                self.board_flex("Titel", fr, sb, cw, self.T + dt, self.T + dt + self.COVER_T, -cd / 2, cd / 2, mat_front, mat_edge, image_top=True, flip_u=links,
                           amp=FLEX, seed=self.spec["seed"] + 5000)
            else:
                self.board("Titel", fr, sb, cw, self.T + dt, self.T + dt + self.COVER_T, -cd / 2, cd / 2, mat_front, self.mat_cover, image_top=True, flip_u=links)
            if kl_oben or kl_unten:
                yh = cd / 2 if self.klappen_art()[0] == "umschlag" else self.D / 2
                if kl_oben:       # biegsamer Umschlag: die Klappe folgt der Auslenkung des Deckels
                    bieg = self._deckel_biegung(FLEX, self.spec["seed"] + 5000, sb, cw, cd / 2) if FLEX > 0 else None
                    self.klappe_flach("Klappe_V" if oben_vorn else "Klappe_H", fr, self.T + dt, -1, cw, self.W, yh, biegung=bieg)
                if kl_unten:
                    self.klappe_flach("Klappe_H" if oben_vorn else "Klappe_V", fr, -db, +1, cw, self.W, yh)
        else:
            mat_back = self.cover_material("Deckel_Rueck", self.spec["left_png"], self.spec.get("cover_hoehe_back_png"))
            # Teilung nach Lagen so, dass beide Hälften möglichst gleich dick sind
            if len(lay) > 1:
                m = min(range(1, len(lay)), key=lambda i: abs(lay[i - 1][1] - self.T / 2))
                t_r = lay[m - 1][1]
                right = [(t_r - d1, t_r - d0, nb_) for d0, d1, nb_ in reversed(lay[:m])]  # vorn, rechts
                left = [(d0 - t_r, d1 - t_r, nb_) for d0, d1, nb_ in lay[m:]]               # hinten, links
            else:                                  # eine einzige Lage (kurzes Heft): ihre Bögen auf beide Hälften verteilen
                nb_ = lay[0][2]
                nb_r = max(1, nb_ // 2)
                t_r = self.T * nb_r / nb_
                right = [(0.0, t_r, nb_r)]
                left = [(0.0, self.T - t_r, nb_ - nb_r)] if nb_ > nb_r else []     # ein einzelner Bogen bleibt ganz vorn
            t_l = self.T - t_r
            deckel_flip = []                       # Klappen: Deckel erst, wenn beide Hälften stehen
            for tag, sign, lg, t_h, mt in (("R", 1, right, t_r, mat_front), ("L", -1, left, t_l, mat_back)):
                if modus == "stand":
                    fr = self.stand_fn(sign, t_h, self.BETA0, self.STAND_FAN, lg, rng, cd / 2)
                    ridges = self.block_haelfte(tag, fr, lg, self.W, rng, mat, sign)
                    if faden:
                        self.faden_auf_lagen(fr, ridges, rows, rng, tag, si0=1 if tag == "L" else 0)
                    # Klappe: innen am Deckel (starr in Deckelrichtung, d > t_h), der Deckel steht um den Hub vom Block ab
                    kl = self.klappen_an("vorne" if tag == "R" else "hinten")
                    dd = self.klappen_hub()[3] if kl else 0.0
                    if kl:
                        s_edge = self.W + self.OVERHANG + EX
                        seed_d = self.spec["seed"] + 5000 + (0 if sign > 0 else 1)
                        self.klappe_flach("Klappe_V" if tag == "R" else "Klappe_H", fr, t_h + dd, -1, s_edge, self.W,
                                          cd / 2 if self.klappen_art()[0] == "umschlag" else self.D / 2,
                                          biegung=self._deckel_biegung(FLEX, seed_d, sb, s_edge, cd / 2) if FLEX > 0 else None)
                    if FLEX > 0:
                        self.board_flex("Deckel_" + tag, fr, sb, self.W + self.OVERHANG + EX, t_h + dd, t_h + dd + self.COVER_T, -cd / 2, cd / 2, mt, mat_edge,
                                   image_top=True, flip_u=(sign < 0), amp=FLEX, seed=self.spec["seed"] + 5000 + (0 if sign > 0 else 1))
                        continue
                    ob = self.board("Deckel_" + tag, fr, sb, self.W + self.OVERHANG, t_h + dd, t_h + dd + self.COVER_T, -cd / 2, cd / 2, mt, mat_edge,
                               image_top=True, flip_u=(sign < 0))
                    ob.data.polygons[0].material_index = 2          # Innenseite des Deckels: Pappe, nicht Kante
                    ob.data.materials.append(self.mat_cover)
                    bev = ob.modifiers.new("Kante", "BEVEL")
                    bev.width = 0.00035
                    bev.segments = 2
                    bev.limit_method = "ANGLE"
                    continue
                fr = flip_fn(sign, t_h, self.R_MIN)
                ridges = self.block_haelfte(tag, fr, lg, self.W, rng, mat, sign, dicht=True)
                if faden:
                    self.faden_auf_lagen(fr, ridges, rows, rng, tag, si0=1 if tag == "L" else 0)
                xc = sign * (t_h + self.R_MIN)
                x_far = xc + sign * (self.W + self.OVERHANG - 0.007)
                x0, x1 = sorted((xc, x_far))
                if self.spec.get("klappen", "aus") != "aus":
                    deckel_flip.append((tag, sign, t_h, xc, x_far, x0, x1, mt))
                    continue
                self.slab("Deckel_" + tag, x0, x1, -cd / 2, cd / 2, t_h, t_h + self.COVER_T, mt, self.mat_cover, image_top=True)
            for tag, sign, t_h, xc, x_far, x0, x1, mt in deckel_flip:
                # Klappe: unter dem Deckel; der Deckel liegt um den Hub über dem tatsächlich darunterliegenden Block
                # (die flachen Lagen unter dem Deckel einer Seite gehören zur eigenen Hälfte, siehe flip_fn)
                flach = [v.co for o in self.objekte_mit("Falz_") for v in o.data.vertices if sign * v.co.x > sign * xc + 0.02]
                z_block = max((c.z for c in flach), default=t_h) + 0.00015       # leere Hälfte (dünnes Heft): nichts darunter
                s_rand = max((sign * c.x for c in flach), default=sign * xc + self.W) - sign * xc
                kl = self.klappen_an("vorne" if tag == "R" else "hinten")
                dd = self.klappen_hub()[3] if kl else 0.0
                if kl:
                    self.klappe_flach("Klappe_V" if tag == "R" else "Klappe_H", lambda s_, d_, y_, sc=0.0, xc=xc, sign=sign: (xc + sign * s_, y_, d_),
                                      z_block + dd, -1, self.W + self.OVERHANG - 0.007, s_rand,
                                      cd / 2 if self.klappen_art()[0] == "umschlag" else self.D / 2)
                self.slab("Deckel_" + tag, x0, x1, -cd / 2, cd / 2, z_block + dd if kl else t_h, (z_block + dd if kl else t_h) + self.COVER_T, mt,
                          self.mat_cover, image_top=True)
            if modus != "stand":
                self.XEXT = max(t_r, t_l) + self.R_MIN + self.W + self.OVERHANG
                self.ZTOP = max(t_r, t_l) + self.R_MIN + self.COVER_T + 0.03
                self.ZMID = self.ZTOP / 2
        self.rueck_licht()


    def rueck_licht(self):
        """Weicher Akzent nur für den Rücken (Light Linking): Seiten und globales Licht bleiben unverändert."""
        coll = bpy.data.collections.new(self.p + "Rueckenempfaenger")
        for o in self.objekte_mit("Falz_", "Heftung_"):
            if o.type in {"MESH", "CURVE"}:
                coll.objects.link(o)
        data = bpy.data.lights.new(self.p + "Rueckenlicht", "AREA")
        data.shape = "RECTANGLE"
        data.size, data.size_y = 0.10, self.D * 0.9
        data.energy = self.spec.get("spine_light", 0.1)
        obj = bpy.data.objects.new(self.p + "Rueckenlicht", data)
        seite = 1.0 if (self.COVER == "closed" and self.FRAME_FIX and self.CLOSED_SIDE == "left") else -1.0   # Rücken liegt dann rechts am Buch
        obj.location = (seite * 0.12, -0.15, 0.2) if self.COVER == "stand" else (seite * 0.12, 0.0, 0.16)  # steil von der Seite: Falzrundungen hell, Fugen dunkel
        obj.rotation_euler = (-Vector(obj.location)).to_track_quat("-Z", "Y").to_euler()
        self.add(obj)
        obj.light_linking.receiver_collection = coll


    def gutter_thread(self, prof, rows):
        """Aufschlag in der Mitte einer Lage: der Heftfaden liegt im Bund zwischen den Stationen."""
        mat = self.thread_material()
        rng = random.Random(self.spec["seed"] + 4000)
        rand = min(0.006, self.D * 0.12)
        marken = [-self.D / 2 + rand] + self.station_ys(rows) + [self.D / 2 - rand]
        zg = hoehe_bei(prof, 0.0)
        for a, b in zip(marken[:-1], marken[1:]):
            einzug = 0.0025 if b - a >= 0.006 else 0.0025 * max(b - a, 0.0) / 0.006     # enge Abschnitte: Einzug schrumpft mit
            ya, yb = a + einzug, b - einzug
            n = 10
            pts = [(rng.uniform(-0.00015, 0.00015), ya + (yb - ya) * q / n,
                    zg + 0.0003 + rng.uniform(-0.00004, 0.00004)) for q in range(n + 1)]
            self.thread_ply("Bundfaden", pts, 0.00027, mat, rng)


    def hardcover_offen(self):
        """Hardcover aufgeklappt (Bogen 1): rechts der Block mit dem Softcover obenauf (Seite 1 außen), links der Deckel flach
        auf dem Tisch. Seine Innenseite ist das Deckelmaterial (cover.material). Nur das Vorsatzpapier ist sichtbar, das vom
        Block über die Falznut auf den Deckel hängt; der Klebestreifen darunter bleibt unsichtbar."""
        self.prof_rechts = self.book_half(+1, self.T, self.spec["right_png"])
        cw, cd = self.W + self.OVERHANG, self.D + 2 * self.OVERHANG
        nut, streifen = 0.008, 0.026                                   # Falznut, Breite des Vorsatzes auf dem Deckel
        z0 = self.COVER_T
        self.slab("Hardcover_Deckel", -cw, -nut, -cd / 2, cd / 2, 0.0, z0, self.mat_cover, self.board_edge_material())
        papier = plain_material(self.p + "Vorsatz", tuple(0.97 * c for c in self.PAPER[:3]),
                                roughness=self.PAPER_ROUGH, specular=self.PAPER_SPEC)
        self.slab("Hardcover_Vorsatz", -streifen, 0.0, -self.D / 2, self.D / 2, z0, z0 + 0.00012, papier, self.mat_stack)


    def cover_scene(self):
        """Zugeklapptes Buch (nur Titel bzw. Rückenansicht). Mit Fadenbindung echter Block aus Lagen."""
        if (self.COVER in ("flip", "stand") or (self.COVER == "closed" and self.FRAME_FIX) or self.spec.get("binding", "none") == "faden"
                or self.CSPEC.get("flex_mm", 0.0) > 0 or self.spec.get("klappen", "aus") != "aus"):
            self.buchblock(self.COVER)
            return
        cw, cd = self.W + self.OVERHANG, self.D + 2 * self.OVERHANG
        mat_front = self.cover_material("Deckel_Titel", self.spec["right_png"], self.spec.get("cover_hoehe_png"))
        x0 = -cw / 2
        self.slab("Boden", x0, x0 + cw, -cd / 2, cd / 2, 0.0, self.COVER_T, self.mat_cover, self.mat_cover)
        self.slab("Block", x0, x0 + self.W, -self.D / 2, self.D / 2, self.COVER_T, self.COVER_T + self.T, self.mat_stack, self.mat_stack)
        self.slab("Titel", x0, x0 + cw, -cd / 2, cd / 2, self.COVER_T + self.T, 2 * self.COVER_T + self.T, mat_front, self.mat_cover,
             image_top=True)
        self.slab("Rueckenblatt", x0 - 0.0004, x0, -cd / 2, cd / 2, 0.0, 2 * self.COVER_T + self.T, self.mat_cover, self.board_edge_material())


    # ------------------------------------------------------------------ Klappenbroschur
    def klappen_art(self):
        """(Quelle, Stärke in m). "umschlag" (knickbar): der Umschlag selbst ist die Klappe, so dick wie das Cover.
        "lagenblatt" (starr): das äußerste Blatt der Lage, so dick wie ein Blatt, vollflächig auf die Pappe geklebt."""
        quelle = self.spec.get("klappen_quelle", "lagenblatt")
        return quelle, (self.COVER_T if quelle == "umschlag" else self.SHEET_T)


    def klappen_breite(self):
        return max(0.0, min(self.spec["klappen_breite_mm"] * MM, self.W - 0.010))


    def klappen_offen(self):
        """Aufgeschlagen: vorn links, hinten rechts. Die Klappe liegt dort, wo sie zu sehen ist: auf dem ersten bzw. letzten
        Aufschlag (Job: klappe_vorne_offen/klappe_hinten_offen). Sonst liegen umgeblätterte Seiten über ihr (unsichtbar),
        dort wird sie nicht gebaut."""
        k = self.spec.get("klappen", "aus")
        if k in ("vorne", "beide") and self.spec.get("klappe_vorne_offen"):
            self.klappe_auf_stapel(-1, "Klappe_V")
        if k in ("hinten", "beide") and self.spec.get("klappe_hinten_offen"):
            self.klappe_auf_stapel(+1, "Klappe_H")


    def klappe_auf_stapel(self, sign, name):
        """Band am Vorderschnitt der Buchhälfte `sign`: (Block der Klappe, nur starr) Leimstreifen auf dem Deckel, Falz, dann
        zurück über den Stapel. Höhe aus den Blattprofilen der Hälfte (FLAECHEN: Wellen, abhebende Kanten), Abstand ≥ 0,2 mm."""
        quelle, t = self.klappen_art()
        umschlag = quelle == "umschlag"
        h = 0.45 * t                                           # halbe Banddicke; die Lagen des Falzes lassen Luft
        kb = self.klappen_breite()
        if kb <= 0.0:                                          # zu schmales Buch: keine Klappe möglich
            return
        rows = self.FLAECHEN[sign]
        unt = [stapel_unterlage([f[j] for f in rows], [], self.COVER_T) for j in range(NY + 1)]
        rand = max(f[j][-1][0] for f in rows for j in range(NY + 1))     # äußerste Blattkante des Stapels
        ov = self.OVERHANG + self.EX                           # Deckelrand wie beim Einband (dickes Papier steht über)
        xe = self.W + ov
        xb = xe if umschlag else rand + 0.0004                 # Beginn des Streifens am Deckel
        xf = max(xe, xb + 0.0006)                              # Falz
        xi = xf - kb
        zb = self.COVER_T / 2 if umschlag else self.COVER_T + 0.00003 + h   # Streifen: Deckelebene bzw. aufgeklebt
        y_in = [(j / NY - 0.5) * self.D for j in range(NY + 1)]
        ys = list(y_in)
        if umschlag and ov > 0:
            ys = [-(self.D / 2 + ov)] + ys + [self.D / 2 + ov]
        d0 = 1 if len(ys) > len(y_in) else 0
        nx = max(24, int(kb / 0.0004))
        xs = [xi + kb * i / nx for i in range(nx + 1)]

        def unterlage(x, y):
            if abs(y) > self.D / 2:
                return self.COVER_T
            f = (y / self.D + 0.5) * NY
            return max(unt[min(NY, max(0, int(math.floor(f))))](x), unt[min(NY, max(0, int(math.ceil(f))))](x))

        zl = klappen_huelle(unterlage, self.COVER_T, xs, ys)
        for z in zl:
            for i, x in enumerate(xs):
                if x >= xb:
                    z[i] = max(z[i], zb + 1.5 * h)             # über dem Streifen, Falz mit Innenradius > 0
        oben = []
        for j, y in enumerate(ys):
            pfad = []
            if xf - xb > 1e-6:
                pfad += [(xb + (xf - xb) * q / 5, zb) for q in range(5)]
            zf = zl[j][-1] + h
            r = (zf - zb) / 2
            pfad += [(xf + r * math.sin(math.pi * q / 10), zb + r - r * math.cos(math.pi * q / 10)) for q in range(11)]
            pfad += [(xs[i], zl[j][i] + h) for i in range(len(xs) - 2, -1, -1)]
            oben.append(pfad)
        self.klappen_band(name, [[(sign * x, y, z) for x, z in pfad] for y, pfad in zip(ys, oben)], h,
                          self.mat_cover if umschlag else self.mat_stack, druck=self.klappe_druck(name, sign))
        # Oberseite der Klappe: für das Umblätter-Blatt (liegt darüber), Einleger und Hand
        flap_rows = []
        for j in range(NY + 1):
            zrow = zl[j + d0]
            flap_rows.append([(0.0, 0.0, 0.0), (xs[0] - 1e-6, 0.0, 0.0)] + [(x, zrow[i] + 2 * h, 0.0) for i, x in enumerate(xs)])
        self.FLAECHEN[sign].append(flap_rows)
        self.KLAPPE_OBEN[sign] = (xs, ys, [[z + 2 * h for z in zrow] for zrow in zl])


    def klappen_band(self, name, zeilen, h, mat, druck=None):
        """Band der Dicke 2h um die Mittelfläche `zeilen` (je Zeile y eine Punktfolge entlang des Bands, buchlokal). Ober- und
        Unterseite glatt, die vier Ränder flach mit eigenen Punkten: Solidify würde die Glättung über den Rand ziehen und einen
        falschen Helligkeitsverlauf auf die Fläche legen (wie bei den Einzelblättern)."""
        import bmesh
        m, n = len(zeilen), len(zeilen[0])
        P = [[Vector(p) for p in z] for z in zeilen]

        def normale(j, i):
            t = P[j][min(i + 1, n - 1)] - P[j][max(i - 1, 0)]
            u = P[min(j + 1, m - 1)][i] - P[max(j - 1, 0)][i]
            return t.cross(u).normalized()
        N = [[normale(j, i) for i in range(n)] for j in range(m)]
        bm = bmesh.new()
        seite = [[[bm.verts.new(P[j][i] + vz * h * N[j][i]) for i in range(n)] for j in range(m)] for vz in (1.0, -1.0)]
        glatt = []
        for sv in seite:
            for j in range(m - 1):
                for i in range(n - 1):
                    glatt.append(bm.faces.new([sv[j][i], sv[j][i + 1], sv[j + 1][i + 1], sv[j + 1][i]]))
        flach = []

        def rand(oben, unten):        # Streifen zwischen Ober- und Unterseite mit eigenen Punkten
            a = [bm.verts.new(v.co) for v in oben]
            b = [bm.verts.new(v.co) for v in unten]
            for k in range(len(a) - 1):
                flach.append(bm.faces.new([a[k], a[k + 1], b[k + 1], b[k]]))
        for j in (0, m - 1):
            rand(seite[0][j], seite[1][j])
        for i in (0, n - 1):
            rand([seite[0][j][i] for j in range(m)], [seite[1][j][i] for j in range(m)])
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
        glatt = set(glatt)
        for f in bm.faces:
            f.smooth = f in glatt
        if druck:           # bedruckte Oberseite: Material 2 und UV auf den glatten, nach oben zeigenden Flächen
            mat_druck, uv_fn = druck
            uv = bm.loops.layers.uv.new("UVMap")
            for f in glatt:
                if f.normal.z > 0.5:
                    f.material_index = 1
                    for l in f.loops:
                        l[uv].uv = uv_fn(l.vert.co.x, l.vert.co.y)
        mesh = bpy.data.meshes.new(self.p + name)
        bm.to_mesh(mesh)
        bm.free()
        mesh.materials.append(mat)
        if druck:
            mesh.materials.append(druck[0])
        obj = bpy.data.objects.new(self.p + name, mesh)
        self.add(obj)
        return obj


    def klappe_druck(self, name, sign):
        """Bedruckung der Klappe (Material, UV-Abbildung buchlokal): die Buchseite `klappe_png` des Jobs, sonst die Seite, die
        die Klappe überdeckt (links bzw. rechts des Aufschlags). UV wie die Blätter: die Klappe zeigt den Randstreifen der Seite,
        auf dem sie liegt (Auto = nahtlos der Seitentext)."""
        bild = self.spec.get("klappe_png") or self.spec["left_png" if sign < 0 else "right_png"]
        mat = self.page_material("Klappendruck_" + name[-1], bild)
        w, d = self.W, self.D
        return mat, (lambda x, y: ((abs(x) / w) if sign > 0 else 1.0 - abs(x) / w, y / d + 0.5))


    def klappen_an(self, wer):
        """Hat die vordere ("vorne") bzw. hintere ("hinten") Klappe?"""
        return self.spec.get("klappen", "aus") in (wer, "beide")


    def klappen_hub(self):
        """Höhen einer Klappe über der Deckel-Innenseite nach innen (m): (Mitte des Leimstreifens, Unterseite der Klappe,
        halbe Banddicke, Höhe, auf der der Block unter der Klappe beginnt). Der Block liegt so weit ab, dass er die Klappe
        mit 0,2 mm Luft nicht berührt (KLAPPE_ABSTAND, plus die Welligkeit der Lagen)."""
        quelle, t = self.klappen_art()
        h = 0.45 * t
        if quelle == "umschlag":                 # Deckel = Klappe: Streifen in der Deckelebene, Klappe liegt dicht darauf
            mitte, unten = -self.COVER_T / 2, KLAPPE_ANLIEGEN
        else:                                    # starr: aufgeklebtes Blatt, darüber die Klappe
            mitte, unten = 0.00003 + h, 0.00003 + 2 * h + KLAPPE_ANLIEGEN
        unten = max(unten, mitte + 1.5 * h)      # Falz: Innenradius > 0, sonst entarten die Flächen an der Innenseite
        return mitte, unten, h, unten + 2 * h + KLAPPE_ABSTAND + 0.00012


    def _deckel_biegung(self, amp, seed, s0, s1, y_halb):
        """(s, y) -> Auslenkung des biegsamen Deckels (+d) an dieser Stelle: dieselbe Funktion wie in board_flex, damit die
        Klappe am Deckel bleibt (Rahmenstellen jenseits des Deckelrands behalten den Randwert)."""
        bf = cover_biegung_funktion(amp, seed)
        return lambda s, y: bf(min(1.0, max(0.0, (s - s0) / (s1 - s0))), min(1.0, max(-1.0, y / y_halb)))


    def klappe_flach(self, name, frame, d_boden, innen, s_edge, s_rand, y_halb, biegung=None):
        """Klappe an einem ebenen oder starren Deckel (zugeklappt, Mitte umgedreht, stehend): Band von der Block-Kante
        (starr: Leimstreifen) um den Falz am Deckelrand, zurück über die Breite der Klappe. frame(s, d, y) bildet auf buchlokale
        Punkte ab (s vom Rücken, d Stapelrichtung); d_boden = Innenseite des Deckels, innen = +1/-1 Richtung Block.
        biegung (s, y) -> Auslenkung des Deckels (+d), wenn er biegsam ist: die Klappe liegt dann mit dem Deckel mit."""
        if self.klappen_breite() <= 0.0:                       # zu schmales Buch: keine Klappe möglich
            return None
        quelle, t = self.klappen_art()
        umschlag = quelle == "umschlag"
        mitte, unten, h, _ = self.klappen_hub()
        xb = s_edge if umschlag else s_rand + 0.0004
        xf = max(s_edge, xb + 0.0006)
        xi = xf - self.klappen_breite()
        zf = unten + h
        r = (zf - mitte) / 2
        pfad = []
        if xf - xb > 1e-6:
            pfad += [(xb + (xf - xb) * q / 5, mitte) for q in range(5)]
        pfad += [(xf + r * math.sin(math.pi * q / 10), mitte + r - r * math.cos(math.pi * q / 10)) for q in range(11)]
        nx = max(8, int(self.klappen_breite() / 0.004))
        pfad += [(xf - (xf - xi) * q / nx, zf) for q in range(1, nx + 1)]
        ys = [-y_halb, 0.0, y_halb] if biegung is None else [y_halb * (q / 4.0 - 1.0) for q in range(9)]   # Welle des Deckels braucht mehr Zeilen
        zeilen = [[frame(sx, d_boden + innen * lv + (biegung(sx, y) if biegung else 0.0), y) for sx, lv in pfad] for y in ys]
        return self.klappen_band(name, zeilen, h, self.mat_cover if umschlag else self.mat_stack)


    def klappe_hoehe(self, sign, x, y, rand=0.0075):
        """Höhe der Klappenoberseite bei (|x|, y) auf der Seite `sign`; None, wo keine Klappe liegt. Bis `rand` neben der
        Klappe gilt der Randwert weiter: ein grob vernetztes Blatt (Einleger) hebt sich schon vor der Kante über sie."""
        if sign not in self.KLAPPE_OBEN:
            return None
        xs, ys, z = self.KLAPPE_OBEN[sign]
        if xs[-1] <= xs[0] or max(xs[0] - x, x - xs[-1], ys[0] - y, y - ys[-1]) > rand:
            return None
        x, y = min(max(x, xs[0]), xs[-1]), min(max(y, ys[0]), ys[-1])
        i = min(len(xs) - 2, max(0, int((x - xs[0]) / (xs[-1] - xs[0]) * (len(xs) - 1))))
        j = min(len(ys) - 2, max(0, next((q for q in range(len(ys) - 1) if ys[q + 1] >= y), len(ys) - 2)))
        return max(z[j][i], z[j][i + 1], z[j + 1][i], z[j + 1][i + 1])


    def turn_profil(self, sign, amount, v, zeile):
        """Querschnitt des Umblätter-Blatts bei v (0..1 über die Höhe); liegt über allen Blättern und Lagen darunter,
        über die es läuft (Zeile `zeile` des Netzes), auch über die Gegenhälfte, sobald es kippt."""
        prof_top = self.prof_rechts if sign > 0 else self.prof_links
        z0 = hoehe_bei(prof_top, 0.0) + 0.0003
        a_v = min(1.0, max(0.0, amount + 0.08 * (v - 0.5)))  # obere Ecke eilt voraus
        unterlage = stapel_unterlage([f[zeile] for f in self.FLAECHEN[sign]], [f[zeile] for f in self.FLAECHEN[-sign]], self.COVER_T)
        return umblaetterprofil(self.W, a_v, z0=z0, nx=NX, unterlage=unterlage)


    def turning_sheet(self, sign, front_png, back_png, amount):
        """Blatt mitten im Umblättern (nur Fläche, glatt). sign = +1: rechtes Blatt wandert nach links."""
        verts, uvs = [], []
        for j in range(NY + 1):
            v = j / NY
            y = (v - 0.5) * self.D
            prof = self.turn_profil(sign, amount, v, j)
            for x, z, u in prof:
                verts.append((sign * x, y, z))
                uvs.append((u if sign > 0 else 1.0 - u, v))
            if j in (0, NY):
                self.EXTRA_ECKEN.append((sign * prof[-1][0], y, prof[-1][1]))
                self.EXTRA_ECKEN.append((sign * max(prof, key=lambda p: p[1])[0], y, max(p[1] for p in prof)))
        faces = []
        for j in range(NY):
            for i in range(NX):
                a = j * (NX + 1) + i
                quad = (a, a + 1, a + NX + 2, a + NX + 1)
                faces.append(quad if sign > 0 else quad[::-1])
        mesh = bpy.data.meshes.new(self.p + "Umblattblatt")
        mesh.from_pydata(verts, [], faces)
        mesh.polygons.foreach_set("use_smooth", [True] * len(faces))
        layer = mesh.uv_layers.new(name="UVMap")
        for loop in mesh.loops:
            layer.data[loop.index].uv = uvs[loop.vertex_index]
        mesh.materials.append(self.page_material("Druck_Umblatt", front_png, back_png))
        self.add(bpy.data.objects.new(self.p + "Umblattblatt", mesh))


    def hand_at_sheet(self, sign, amount):
        """Hand (assets/hand.blend) greift die freie Kante des Umblätter-Blatts: Daumen auf der bedruckten
        Vorderseite, Zeigefinger dahinter. Die Pinch-Achse (Daumen -> Zeigefinger) steht senkrecht zum
        Blatt, der Unterarm kommt so weit wie möglich von der Seite (hand_yaw) und steigt an (hand_pitch)."""
        hand_blend = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "hand.blend")
        if not os.path.exists(hand_blend):
            raise RuntimeError("Hand-Modell fehlt: assets/hand.blend")
        v = min(1.0, max(0.0, self.spec.get("hand_v", 0.18)))
        prof = self.turn_profil(sign, amount, v, round(v * NY))
        (x1, z1, _), (x2, z2, _) = prof[-2], prof[-1]
        tl = math.hypot(x2 - x1, z2 - z1)
        tx, tz = ((x2 - x1) / tl, (z2 - z1) / tl) if tl > 1e-9 else (1.0, 0.0)        # entartete Kante: flach nach außen
        t3 = Vector((sign * tx, 0.0, tz))                  # Blattrichtung zur freien Kante
        n = Vector((-sign * tz, 0.0, tx))                  # Normale der Vorderseite
        greif = Vector((sign * x2, (v - 0.5) * self.D, z2)) - t3 * 0.006   # 6 mm hinter der Kante
        with bpy.data.libraries.load(hand_blend) as (src, dst):
            dst.objects = ["Hand"]
        ob = dst.objects[0]
        if self.p:
            ob.name = self.p + "Hand"
        S = Matrix.Diagonal((sign, 1.0, 1.0, 1.0))        # linke Hand fürs linke Blatt
        f_h = (S.to_3x3() @ Vector(ob["arm_f"])).normalized()
        u_h = (S.to_3x3() @ Vector(ob["pinch_u"])).normalized()
        f_h = (f_h - u_h * f_h.dot(u_h)).normalized()
        B_h = Matrix((f_h, u_h, f_h.cross(u_h))).transposed()
        self.add(ob)
        prof_arm = self.prof_rechts if sign > 0 else self.prof_links
        yaw = math.radians(self.spec.get("hand_yaw", 25.0))
        pitch = self.spec.get("hand_pitch", 20.0)

        def setze(pitch_deg, anheben=0.0):
            p = math.radians(pitch_deg)
            d = Vector((sign * math.cos(yaw) * math.cos(p), -math.sin(yaw) * math.cos(p), math.sin(p)))
            f_t = d - n * d.dot(n)                         # Arm senkrecht zur Pinch-Achse
            f_t = f_t.normalized() if f_t.length > 1e-9 else Vector((0.0, 1.0, 0.0))     # Arm parallel zur Normale: quer zum Blatt (steht immer senkrecht auf n)
            u_t = -n                                       # Daumen vorn, Zeigefinger hinten
            B_t = Matrix((f_t, u_t, f_t.cross(u_t))).transposed()
            R = (B_t @ B_h.inverted()).to_4x4()
            ob.matrix_basis = Matrix.Translation(greif + Vector((0, 0, anheben))) @ R @ S      # buchlokal, unabhängig von Lage des Buchs

        def freiraum():
            pts = [ob.matrix_basis @ vtx.co for vtx in ob.data.vertices]
            def stapel(q):
                s_q = 1 if q.x >= 0 else -1                # liegt der Punkt über der anderen Buchhälfte, zählt deren Höhe
                prof_q = getattr(self, "prof_rechts" if s_q > 0 else "prof_links", None) or prof_arm
                z0 = hoehe_bei(prof_q, abs(q.x)) if abs(q.x) <= self.W + self.OVERHANG else 0.0
                fk = self.klappe_hoehe(s_q, abs(q.x), q.y)
                return z0 if fk is None else max(z0, fk)
            return min(q.z - stapel(q) for q in pts)

        while True:
            setze(pitch)
            luft = freiraum()
            if luft >= 0.005 or pitch >= 40.0:
                break
            pitch += 2.0
        if luft < 0.005:  # Neigung reicht nicht: ganze Hand um die fehlende Höhe anheben (Greifpunkt wandert mit)
            setze(pitch, 0.005 - luft)
            if freiraum() < 0.005 - 1e-4:
                raise RuntimeError("Hand durchdringt den Buchblock")
        for m in ob.data.materials:
            m.diffuse_color = (1, 1, 1, 1)


    def insert_sheet(self, sign, prof, prof_gegen=None):
        """Einlegeblatt, leicht verrutscht auf der Seite sign; folgt der Höhe der obersten Seite (über dem Falz hinweg
        der der Gegenseite, prof_gegen)."""
        w, h = self.spec["insert_w_mm"] * MM, self.spec["insert_h_mm"] * MM
        rng = random.Random(self.spec["seed"] + 2000)  # eigene Folge: Repro-Zufall bleibt unberührt
        ang = math.radians(rng.uniform(4, 9) * rng.choice((-1, 1)))
        cx, cy = sign * 0.55 * self.W, self.D / 2 - h / 2 + 0.025  # ragt 25 mm über die Oberkante
        n = 24
        verts, uvs = [], []
        for j in range(n + 1):
            for i in range(n + 1):
                lx, ly = (i / n - 0.5) * w, (j / n - 0.5) * h
                x = cx + lx * math.cos(ang) - ly * math.sin(ang)
                y = cy + lx * math.sin(ang) + ly * math.cos(ang)
                s_x = 1 if x >= 0 else -1
                z0 = hoehe_bei(prof if s_x == sign or prof_gegen is None else prof_gegen, abs(x))
                fk = self.klappe_hoehe(s_x, abs(x), y)
                verts.append((x, y, (z0 if fk is None else max(z0, fk)) + 0.0007))
                if i in (0, n) and j in (0, n):
                    self.EINLEGER_ECKEN.append(verts[-1])
                uvs.append((i / n, j / n))
        faces = [(j * (n + 1) + i, j * (n + 1) + i + 1, (j + 1) * (n + 1) + i + 1, (j + 1) * (n + 1) + i)
                 for j in range(n) for i in range(n)]
        mesh = bpy.data.meshes.new(self.p + "Einleger")
        mesh.from_pydata(verts, [], faces)
        mesh.polygons.foreach_set("use_smooth", [True] * len(faces))
        layer = mesh.uv_layers.new(name="UVMap")
        for loop in mesh.loops:
            layer.data[loop.index].uv = uvs[loop.vertex_index]
        if self.spec.get("insert_png"):
            mat = self.page_material("Einleger", self.spec["insert_png"])
        else:
            mat, nt, bsdf = self.new_material("Einleger")
            self.paper_surface(nt, bsdf)
            bsdf.inputs["Base Color"].default_value = (*self.spec.get("insert_color", [0.86, 0.855, 0.83]), 1.0)
        mesh.materials.append(mat)
        self.add(bpy.data.objects.new(self.p + "Einleger", mesh))



def baue_buch(spec, ursprung=(0.0, 0.0), drehung_grad=0.0, praefix=""):
    """Baut ein Buch aus `spec` (buchbezogene Job-Schlüssel) in die Szene. `ursprung` (x, y) in Metern: Lage des Rückens,
    `drehung_grad`: Drehung um die Hochachse, `praefix`: Namenspräfix aller Objekte, Meshes und Materialien.
    Rückgabe: wurzel (Empty, Elternobjekt aller Buchobjekte), ecken (Weltpunkte für den Bildausschnitt), seiten_objekte
    ({"left", "right"}: oberste bedruckte Blätter; None bei Cover-Modi), ztop (Höhe des höchsten Punkts, m) und kontext
    (das Buch mit Maßen und Modus für Kamera und Licht)."""
    buch = Buch(spec, ursprung, drehung_grad, praefix)
    buch.bauen()
    return {"wurzel": buch.wurzel, "ecken": buch.ecken_welt(), "seiten_objekte": buch.seiten_objekte,
            "ztop": buch.ZTOP, "kontext": buch}


def baue_buecher(job):
    """Einzelbuch: das Buch aus `job` bei (0, 0). Anordnung (`job["buecher"]`, Einträge mit "ursprung_mm" und
    "drehung_grad", dazu die buchbezogenen Schlüssel): je Eintrag ein Buch mit Präfix B01_, B02_, ... Der Seed je Buch
    ist globaler Seed + Index, damit die Bücher nicht identisch wirken."""
    if not job.get("buecher"):
        return [baue_buch(job)]
    liste = []
    for n, eintrag in enumerate(job["buecher"]):
        spec = {**{k: v for k, v in job.items() if k != "buecher"}, **eintrag}
        spec["seed"] = job["seed"] + n
        spec["ecken_eng"] = True
        if spec.get("cover") == "stand":
            raise RuntimeError("Stehend gibt es nur für ein einzelnes Buch, nicht in einer Anordnung.")
        x, y = eintrag["ursprung_mm"]
        liste.append(baue_buch(spec, (x * MM, y * MM), eintrag.get("drehung_grad", 0.0), f"B{n + 1:02d}_"))
    return liste



def softbox(name, location, size_x, size_y, power, ziel=(0.0, 0.0, 0.0), oben="Y"):
    """Flächenlicht size_x × size_y, auf `ziel` gerichtet. oben: lokale Achse, die nach oben zeigt ("Y": size_y steigt
    zur Decke an; "X": size_y liegt waagerecht, parallel zur Welt-Y-Achse)."""
    data = bpy.data.lights.new(name, "AREA")
    data.shape = "RECTANGLE"
    data.size = size_x
    data.size_y = size_y
    data.energy = power
    obj = bpy.data.objects.new(name, data)
    obj.location = location
    # auf Buchmitte ausrichten
    obj.rotation_euler = (Vector(ziel) - Vector(location)).to_track_quat("-Z", oben).to_euler()
    scene.collection.objects.link(obj)
    return obj


def seitenzuordnung(pfad, seiten_objekte, n=41):
    """Schreibt, wo jeder Punkt (u, v) der beiden sichtbaren Seiten im fertigen Bild liegt (für die PDF-Textebene).
    u rechts, v unten wie im PDF; x, y in Pixeln (y nach unten); sichtbar = Kamerastrahl trifft genau dort diese Seite.
    seiten_objekte: {"left": Objekt|None, "right": Objekt|None}, die obersten bedruckten Blätter des Buchs (Buch.seiten_objekte):
    nur sie, nicht etwa das Umblätter-Blatt (auch ein „Druck_“-Material), das die rechte Seite sonst überschreiben würde.
    Die Blätter sind Gitternetze (NX × NY, Zeile für Zeile): die Zelle zu (u, v) liegt aus den UV-Spalten und -Zeilen fest,
    es werden nur die zwei Dreiecke dieser Zelle geprüft (nicht alle ~3000)."""
    import numpy as np
    from bpy_extras.object_utils import world_to_camera_view
    dg = bpy.context.evaluated_depsgraph_get()
    rx, ry = scene.render.resolution_x, scene.render.resolution_y
    seiten = {"left": [], "right": []}
    cam_pos = cam.matrix_world.translation

    def zelle(werte, x):
        """Index der Gitterzelle, in die x fällt (werte monoton auf- oder absteigend)."""
        auf = werte[0] <= werte[-1]
        k = min(max(int(np.searchsorted(werte if auf else werte[::-1], x, side="right")) - 1, 0), len(werte) - 2)
        return k if auf else len(werte) - 2 - k

    for key, obj in seiten_objekte.items():
        if obj is None:
            continue
        ev = obj.evaluated_get(dg)
        me = ev.to_mesh()
        me.calc_loop_triangles()
        uvl = me.uv_layers.active.data
        tris = me.loop_triangles
        uv = np.array([[uvl[l].uv.x, uvl[l].uv.y] for t in tris for l in t.loops]).reshape(-1, 3, 2)
        pos = np.array([[me.vertices[i].co[:] for i in t.vertices] for t in tris]).reshape(-1, 3, 3)
        mw = ev.matrix_world
        a, b, c = uv[:, 0], uv[:, 1], uv[:, 2]
        d00, d01, d11 = ((b - a) ** 2).sum(1), ((b - a) * (c - a)).sum(1), ((c - a) ** 2).sum(1)
        det = d00 * d11 - d01 * d01
        gitter_netz = len(me.polygons) == NX * NY and len(me.vertices) == (NX + 1) * (NY + 1)
        if gitter_netz:
            uv_pro_punkt = np.zeros((len(me.vertices), 2))
            for l in me.loops:
                uv_pro_punkt[l.vertex_index] = uvl[l.index].uv
            spalten_u, zeilen_v = uv_pro_punkt[:NX + 1, 0], uv_pro_punkt[::NX + 1, 1]
            tri_zelle = np.array([t.polygon_index for t in tris])
        gitter = []
        for j in range(n):
            for i in range(n):
                u, v = i / (n - 1), j / (n - 1)
                p = np.array([u, 1.0 - v])                      # Textur-V zeigt nach oben, PDF-v nach unten
                kand = np.where(tri_zelle == zelle(zeilen_v, p[1]) * NX + zelle(spalten_u, p[0]))[0] if gitter_netz else np.arange(len(tris))
                w = p - a[kand]
                d20, d21 = (w * (b[kand] - a[kand])).sum(1), (w * (c[kand] - a[kand])).sum(1)
                with np.errstate(divide="ignore", invalid="ignore"):
                    bv = (d11[kand] * d20 - d01[kand] * d21) / det[kand]
                    bw = (d00[kand] * d21 - d01[kand] * d20) / det[kand]
                bu = 1.0 - bv - bw
                ok = np.where((bu >= -1e-6) & (bv >= -1e-6) & (bw >= -1e-6))[0]
                if not len(ok):
                    gitter.append([u, v, 0.0, 0.0, 0])
                    continue
                k = kand[ok[0]]
                local = bu[ok[0]] * pos[k, 0] + bv[ok[0]] * pos[k, 1] + bw[ok[0]] * pos[k, 2]
                wp = mw @ Vector(local)
                cv = world_to_camera_view(scene, cam, wp)
                sicht = 0 <= cv.x <= 1 and 0 <= cv.y <= 1 and cv.z > 0
                if sicht:
                    hit, loc, _, _, ho, _ = scene.ray_cast(dg, cam_pos, (wp - cam_pos).normalized())
                    sicht = bool(hit and ho.name == obj.name and (loc - wp).length < 0.0005)
                gitter.append([u, v, cv.x * rx, (1.0 - cv.y) * ry, int(sicht)])
        ev.to_mesh_clear()
        seiten[key] = gitter
    with open(pfad, "w", encoding="utf-8") as f:
        json.dump({"res": [rx, ry], "pages": seiten}, f)


def szene_fertigstellen(buecher, rendern=True):
    """Studio (Boden, Welt, Licht) und Kamera für die gebauten `buecher`, Seitenzuordnung für die PDF-Textebene,
    dann (mit `rendern`) das Bild nach `job["out_png"]`. Setzt `cam` und `ALLE_ECKEN`."""
    global cam, ALLE_ECKEN
    buch = buecher[0]
    K = buch["kontext"]
    MEHR = bool(job.get("buecher"))      # Anordnung: Kamera und Licht richten sich nach allen Büchern
    if MEHR:
        random.seed(job["seed"])         # Kamera-Roll vom globalen Seed, nicht vom zuletzt gebauten Buch
        _xs = [e[0] for b in buecher for e in b["ecken"]]
        _ys = [e[1] for b in buecher for e in b["ecken"]]
        CX, CY = (min(_xs) + max(_xs)) / 2, (min(_ys) + max(_ys)) / 2     # Mitte der Gesamtbox
        HX, HY = (max(_xs) - min(_xs)) / 2, (max(_ys) - min(_ys)) / 2     # halbe Ausdehnung
        # Licht wächst mit der Anordnung: Abstand und Größe mal S, Leistung mal S² (gleiche Helligkeit auf dem Tisch).
        # Referenz = das größte einzelne Buch; ein Einzelbuch bleibt bei S = 1.
        LICHT_S = max(1.0, HX / max(b["kontext"].XEXT for b in buecher),
                      HY / max(b["kontext"].D / 2 + b["kontext"].OVERHANG for b in buecher))
        T_REF = max(b["kontext"].T for b in buecher)
        ZMID_REF = max(b["kontext"].ZMID for b in buecher)
    else:
        CX = CY = 0.0
        HX, HY = K.XEXT, K.D / 2 + K.OVERHANG
        LICHT_S = 1.0
        T_REF, ZMID_REF = K.T, K.ZMID
    ALLE_ECKEN = [e for b in buecher for e in b["ecken"]]



    # ------------------------------------------------------------------ Studio
    _h = max(20.0, 8.0 * max(HX, HY)) / 2          # Boden: vier Punkte direkt (kein bpy.ops, das den Kontext braucht)
    _boden = bpy.data.meshes.new("Untergrund")
    _boden.from_pydata([(CX - _h, CY - _h, 0.0), (CX + _h, CY - _h, 0.0), (CX + _h, CY + _h, 0.0), (CX - _h, CY + _h, 0.0)], [], [(0, 1, 2, 3)])
    floor = bpy.data.objects.new("Untergrund", _boden)
    scene.collection.objects.link(floor)
    floor.data.materials.append(
        plain_material("Untergrund", (0.0015,) * 3, roughness=1.0, specular=0.0) if BLACK
        else plain_material("Untergrund", (job.get("floor_albedo", 0.93),) * 3, roughness=0.95, specular=0.05))

    if job.get("shadow_catcher"):
        # Stehend auf Weiß: Boden fängt nur den Schatten, Hintergrund wird später flach neutral gesetzt
        # (kein Helligkeitsverlauf durch Lichtabfall auf dem Boden).
        scene.render.film_transparent = True
        scene.render.image_settings.color_mode = "RGBA"
        floor.is_shadow_catcher = True

    world = bpy.data.worlds.new("Studio")
    scene.world = world
    if not world.node_tree:
        world.use_nodes = True
    bg = world.node_tree.nodes["Background"]
    bg.inputs["Color"].default_value = (1, 1, 1, 1)
    bg.inputs["Strength"].default_value = 0.06 if HAPTISCH else 0.20  # diffuser Raumanteil, hellt Schatten auf




    if K.COVER == "stand":
        # Lichter aus dem Job (Kugelkoordinaten um die Buchmitte). Das Gegenlicht leuchtet nur das Buch an
        # (Light Linking), der Boden dahinter bleibt unberührt.
        STAND_ZIEL = (0.0, K.YBACK / 2, K.ZMID)
        for L in job["stand_lights"]:
            if not L.get("on", True):
                continue
            ob = softbox(L["name"], kugel_zu_welt(L["az"], L["el"], L["dist"], STAND_ZIEL), L["size"], L["size"] * 0.75,
                         L["power"], STAND_ZIEL)
            if L["name"] == "Gegenlicht":
                recv = bpy.data.collections.new("Buchempfaenger")
                for o in K.objekte_mit("Falz_", "Heftung_", "Deckel_", "Klappe_"):
                    recv.objects.link(o)
                ob.light_linking.receiver_collection = recv
    elif HAPTISCH:
        # Hauptlicht: Streiflicht aus +-X, leicht zur kamerafernen Seite gedreht; lange Seite parallel
        # zum Buchrücken. Leistung ~ 1/sin(Höhe), damit die Papierhelligkeit über den Regler gleich bleibt.
        # P0 eingemessen (Schwarz, senkrecht): gleiche Papierhelligkeit bei Höhe 30, 12 und 60 Grad (damals ~210 nach dem
        # Film-Finish; dessen Anhebung ist jetzt höher, siehe buchgeometrie.FILM_PROFILE). Exponent 0.85 statt 1:
        # flaches Licht streift heller als gedacht.
        P0 = 12.9
        el = math.radians(job.get("light_height", 30.0))
        sx = -1.0 if job.get("light_side", "left") == "left" else 1.0
        main_power = P0 / max(math.sin(el), 0.25) ** 0.85
        az = math.radians(job.get("light_az", 15.0))
        S2 = LICHT_S ** 2
        ZIEL_BODEN = (CX, CY, 0.0)
        softbox("Hauptlicht", (CX + LICHT_S * sx * 1.3 * math.cos(el) * math.cos(az), CY + LICHT_S * 1.3 * math.cos(el) * math.sin(az),
                               LICHT_S * 1.3 * math.sin(el)), 1.6 * LICHT_S, 1.0 * LICHT_S, main_power * S2, ZIEL_BODEN)
        el2 = math.radians(55.0)
        softbox("Aufhellung", (CX - LICHT_S * sx * 1.5 * math.cos(el2), CY, LICHT_S * 1.5 * math.sin(el2)), 1.8 * LICHT_S,
                1.8 * LICHT_S, job.get("fill", 0.25) * main_power * S2, ZIEL_BODEN)
    else:
        # Zwei lange Striplights links und rechts, parallel zum Buchrücken: kein
        # Helligkeitsverlauf von oben nach unten, Kopf- und Fußschnitt gleich hell.
        # Links stärker: modelliert Falz und Blattkanten.
        # oben="X": die lange Seite liegt waagerecht entlang des Rückens. Mit "Y" stieg sie quer zum Rücken bis über die
        # Buchmitte (Oberkante ~2 m hoch bei x ≈ ±0,2): Glanzpapier spiegelte das Licht flächig, Druckschwarz wurde milchig
        # (seidenmatt 58/255, glänzend 101 statt ~27 bei matt).
        S2 = LICHT_S ** 2
        ZIEL_BODEN = (CX, CY, 0.0)
        softbox("Hauptlicht", (CX - 0.90 * LICHT_S, CY, 1.00 * LICHT_S), 0.9 * LICHT_S, 3.0 * LICHT_S, 22.0 * S2, ZIEL_BODEN, oben="X")
        softbox("Aufhellung", (CX + 0.90 * LICHT_S, CY, 1.20 * LICHT_S), 1.2 * LICHT_S, 3.0 * LICHT_S, 10.0 * S2, ZIEL_BODEN, oben="X")

    # ------------------------------------------------------------------ Kamera
    cam_data = bpy.data.cameras.new("Kamera")
    cam_data.sensor_width = 36.0
    cam_data.sensor_fit = "HORIZONTAL"   # kamera_abstand und der Repro-Ausschnitt rechnen mit 36 mm über die Bildbreite; AUTO bindet sie bei Hochformat an die Höhe
    cam = bpy.data.objects.new("Kamera", cam_data)
    scene.collection.objects.link(cam)
    scene.camera = cam
    aspect = job["res_x"] / job["res_y"]
    if HAPTISCH or K.COVER == "stand":
        cam_data.lens = job["stand_cam"]["lens"] if K.COVER == "stand" else 70.0
        ziel = (CX, CY + K.YBACK / 2, ZMID_REF)
        ex, ey = HX, HY
        ecken = ALLE_ECKEN
        if K.COVER == "stand":
            cam_neigung, cam_drehung = job["stand_cam"]["el"], job["stand_cam"]["az"]
        else:
            cam_neigung, cam_drehung = job.get("cam_tilt", 55.0), job.get("cam_turn", 0.0)
        richtung = kamera_richtung(cam_neigung, cam_drehung)
        roll_grad = random.uniform(-0.4, 0.4) * K.IMP          # vor dem Abstand: bei 100 % ragt sonst eine Ecke hinaus
        dist = kamera_abstand(ecken, richtung, ziel, brennweite_mm=cam_data.lens,
                              sensor_mm=cam_data.sensor_width, seitenverhaeltnis=aspect,
                              anteil=1.0 / job["margin"], drehung_grad=cam_drehung, roll_grad=roll_grad)
        if K.COVER == "stand" and job["stand_cam"].get("dist"):
            dist = job["stand_cam"]["dist"]
        cam.location = tuple(ziel[i] + dist * richtung[i] for i in range(3))
        rechts, hoch = kamera_basis(richtung, cam_drehung)
        basis = Matrix(((rechts[0], hoch[0], richtung[0]),
                        (rechts[1], hoch[1], richtung[1]),
                        (rechts[2], hoch[2], richtung[2])))
        roll = math.radians(roll_grad)
        cam.rotation_euler = (basis.to_quaternion() @ Matrix.Rotation(roll, 3, "Z").to_quaternion()).to_euler()
        fstop = job.get("fstop", 8)
        if fstop and fstop > 0:
            # Fokus: 40 % von der kameranahen Buchkante zur Mitte, auf der Tischebene
            hx, hy = richtung[0], richtung[1]
            hn = math.hypot(hx, hy)
            if K.COVER == "stand":
                fokus = Vector((0.0, 0.0, 0.8 * K.ZTOP))       # oberer Rücken / Titel
            elif hn > 1e-6:
                hx, hy = hx / hn, hy / hn
                ext = abs(hx) * ex + abs(hy) * ey
                fokus = Vector((CX + 0.6 * ext * hx, CY + 0.6 * ext * hy, 0.0))
            else:
                fokus = Vector((CX, CY, 0.0))
            vorwaerts = -Vector(richtung)
            cam_data.dof.use_dof = True
            cam_data.dof.aperture_fstop = float(fstop)
            cam_data.dof.focus_distance = max(0.1, (fokus - Vector(cam.location)).dot(vorwaerts))
    else:
        cam_data.lens = 200.0  # lange Brennweite: kaum Blick auf die Blockflanken
        roll_grad = random.uniform(-0.4, 0.4) * K.IMP
        c, s_ = math.cos(math.radians(roll_grad)), math.sin(math.radians(roll_grad))
        # Buchgröße: das Buch füllt 1/margin der Bildbreite oder -höhe, je nachdem, was zuerst anstößt (100 %: es berührt
        # den Rand). Anordnung: Gesamtbox aller Weltecken; sonst das aufgeschlagene Buch. Gedreht um den Rollwinkel.
        bw, bh = (2 * HX, 2 * HY) if MEHR else (2 * K.XEXT, K.D + 2 * K.OVERHANG)
        bw, bh = bw * abs(c) + bh * abs(s_), bw * abs(s_) + bh * abs(c)
        frame_w = max(bw, bh * aspect) * job["margin"]
        zusatz = [b["kontext"].zu_welt(p) for b in buecher for p in b["kontext"].EXTRA_ECKEN + b["kontext"].EINLEGER_ECKEN]
        if zusatz:  # nur mit Zusatzgeometrie: ohne bleibt der Ausschnitt bildgleich
            # Punkt auf Höhe z liegt näher an der Kamera und erscheint größer: fw ≥ 2·|x|·Rand + (z − T/2)/k. Der Rand
            # ist 1,08, höchstens 1/Buchgröße (bei 100 % berührt auch Abstehendes den Rand)
            k = cam_data.lens / cam_data.sensor_width
            rand = min(1.08, job["margin"])
            bx = [(p[0] - CX) * c + (p[1] - CY) * s_ for p in zusatz]          # Bildachsen der gerollten Kamera
            by = [-(p[0] - CX) * s_ + (p[1] - CY) * c for p in zusatz]
            frame_w = max(frame_w, *(2 * abs(x) * rand + (p[2] - T_REF / 2) / k for x, p in zip(bx, zusatz)),
                          *(aspect * 2 * abs(y) * rand + (p[2] - T_REF / 2) / k for y, p in zip(by, zusatz)))
        dist = frame_w * cam_data.lens / cam_data.sensor_width
        cam.location = (CX, CY, dist + T_REF / 2)
        cam.rotation_euler = (0.0, 0.0, math.radians(roll_grad))
    cam_data.clip_start = 0.05
    cam_data.clip_end = max(100.0, dist * 10)     # der 20-m-Boden soll bei flacher Kamera nicht abgeschnitten werden





    if job.get("page_map_json") and K.COVER == "none" and not MEHR:
        seitenzuordnung(job["page_map_json"], K.seiten_objekte, n=41)

    if rendern:
        scene.render.filepath = job["out_png"]
        bpy.ops.render.render(write_still=True)


def main(job_path):
    einrichten(job_path)
    szene_fertigstellen(baue_buecher(job))


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1])
