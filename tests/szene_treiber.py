"""Blender-Treiber für tests/test_szene_refactor.py (nicht direkt starten).

    Blender -b -P szene_treiber.py -- job.json probe AUSGABE.json
    Blender -b -P szene_treiber.py -- job.json render X_M Y_M GRAD
    Blender -b -P szene_treiber.py -- job.json abstand AUSGABE.json
    Blender -b -P szene_treiber.py -- job.json druck AUSGABE.json
    Blender -b -P szene_treiber.py -- job.json kamera AUSGABE.json
    Blender -b -P szene_treiber.py -- job.json geometrie AUSGABE.json
    Blender -b -P szene_treiber.py -- job.json flexuv AUSGABE.json

Importiert blender_szene.py und ruft nur `einrichten(job)` auf (Szene, Cycles, Gerät); danach baut jeder Modus selbst.
"probe" baut zwei Bücher (Ursprung, bzw. verschoben und gedreht, mit Präfix) und schreibt ihre Lage nach AUSGABE.json;
"render" baut ein Buch mit eigenem Ursprung und eigener Drehung und lässt Studio, Kamera und Render von
`szene_fertigstellen` laufen ("kamera": dasselbe ohne Render)."""
import json
import math
import os
import sys

import bpy
from mathutils import Vector

args = sys.argv[sys.argv.index("--") + 1:]
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import blender_szene as szene  # noqa: E402  (Import ohne Nebenwirkung: nichts läuft vor `einrichten`)

szene.einrichten(args[0])
job, baue_buch = szene.job, szene.baue_buch


def lage(b):
    bpy.context.view_layer.update()
    obj = {}
    for o in b["kontext"].objekte:
        if o.type in {"MESH", "CURVE"}:
            pts = [o.matrix_world @ Vector(c) for c in o.bound_box]
            mitte = [sum(p[i] for p in pts) / 8 for i in range(3)]
        else:                                                  # Licht
            mitte = list(o.matrix_world.translation)
        obj[o.name[len(b["kontext"].p):]] = mitte
    return {"ecken": [list(e) for e in b["ecken"]], "ztop": b["ztop"], "ort": list(b["wurzel"].location),
            "drehung": b["wurzel"].rotation_euler.z, "kinder": sorted(o.name for o in b["wurzel"].children),
            "objekte": obj, "namen": sorted(o.name for o in bpy.data.objects if o.parent is b["wurzel"]),
            "seiten": {k: (v.name if v else None) for k, v in b["seiten_objekte"].items()}}


# Objekte, die die Klappe berühren soll (Deckel, Block, Cover): zählen beim Abstandstest nicht
KLAPPE_ERLAUBT = ("Einband", "Deckel", "Titel", "Boden", "Block", "Rueckenblatt", "Klappe", "Hand", "Buch")


def _welt_mesh(o, dg):
    ev = o.evaluated_get(dg)
    me = ev.to_mesh()
    mw = ev.matrix_world
    v = [mw @ x.co for x in me.vertices]
    p = [tuple(pg.vertices) for pg in me.polygons]
    ev.to_mesh_clear()
    return v, p


def glatt_knick(o, dg):
    """Größter Winkel (Grad) zwischen den Normalen glatt schattierter Flächen an einem gemeinsamen Punkt des ausgewerteten
    Netzes. Ein Knick > 35° heißt: Glättung läuft über eine Kante (Rand eines Solidify-Blatts) und wirft einen falschen
    Helligkeitsverlauf auf die Fläche."""
    ev = o.evaluated_get(dg)
    me = ev.to_mesh()
    um = {}
    for pg in me.polygons:
        if pg.use_smooth:
            for v in pg.vertices:
                um.setdefault(v, []).append(pg.normal.copy())
    worst = 0.0
    for ns_ in um.values():
        for a in ns_:
            for c in ns_:
                worst = max(worst, math.degrees(a.angle(c)))
    ev.to_mesh_clear()
    return worst


def klappen_abstand(b):
    """Kleinster Abstand (m) der Klappe zu Seiten, Lagen, Umblätter-Blatt, Einleger und Faden: Netzpunkte beider Seiten
    gegen die Fläche der anderen (ausgewertete Netze mit Solidify, Wellen und abhebenden Kanten)."""
    from mathutils.bvhtree import BVHTree
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    k = b["kontext"]
    n = len(k.p)
    klappen = [o for o in k.objekte if o.name[n:].startswith("Klappe")]
    andere = [o for o in k.objekte if o.type in {"MESH", "CURVE"} and not o.name[n:].startswith(KLAPPE_ERLAUBT)]
    kv, kp = [], []
    for o in klappen:
        v, p = _welt_mesh(o, dg)
        kp += [tuple(i + len(kv) for i in q) for q in p]
        kv += v
    res = {"klappen": [o.name[n:] for o in klappen], "glatt_knick": max([glatt_knick(o, dg) for o in klappen] + [0.0]), "bbox": None, "min": None, "naechster": None, "pro_objekt": {}}
    if not klappen:
        return res
    res["bbox"] = [[min(p[i] for p in kv) for i in range(3)], [max(p[i] for p in kv) for i in range(3)]]
    bk = BVHTree.FromPolygons(kv, kp)
    lo, hi = res["bbox"]
    for o in andere:
        v, p = _welt_mesh(o, dg)
        if not v or not p:
            continue
        if any(min(q[i] for q in v) > hi[i] + 0.01 or max(q[i] for q in v) < lo[i] - 0.01 for i in range(3)):
            continue
        bo = BVHTree.FromPolygons(v, p)
        paare = [(t[3], tuple(q)) for q in kv for t in [bo.find_nearest(q)] if t[0] is not None]
        paare += [(t[3], tuple(t[0])) for q in v for t in [bk.find_nearest(q)] if t[0] is not None]
        if paare:
            d, ort = min(paare)
            res["pro_objekt"][o.name[n:]] = d
            res.setdefault("ort", {})[o.name[n:]] = list(ort)
    if res["pro_objekt"]:
        res["naechster"] = min(res["pro_objekt"], key=res["pro_objekt"].get)
        res["min"] = res["pro_objekt"][res["naechster"]]
    return res


if args[1] == "abstand":
    erg = [klappen_abstand(b) for b in szene.baue_buecher(job)]          # Einzelbuch: eine Messung; Anordnung: je Buch
    with open(args[2], "w", encoding="utf-8") as f:
        json.dump({**erg[0], "buecher": erg}, f)
elif args[1] == "druck":
    # je Klappe: Materialien und die Bilddateien ihrer Texturen (Dateiname), dazu die UV-Ausdehnung der bedruckten Flächen
    buch_ = baue_buch(job)
    erg = {}
    for o in bpy.data.objects:
        if o.name.startswith("Klappe_") and o.type == "MESH":
            mats = [m.name for m in o.data.materials]
            bilder = [os.path.basename(n.image.filepath) for m in o.data.materials for n in m.node_tree.nodes
                      if n.type == "TEX_IMAGE" and n.image]
            uv = [tuple(l.uv) for l in o.data.uv_layers.active.data] if o.data.uv_layers.active else []
            erg[o.name] = dict(materialien=mats, bilder=bilder, flaechen=[p.material_index for p in o.data.polygons],
                               uv=[min(u for u, _ in uv), max(u for u, _ in uv), min(v for _, v in uv), max(v for _, v in uv)] if uv else None)
    with open(args[2], "w", encoding="utf-8") as f:
        json.dump(erg, f)
elif args[1] == "kamera":
    # Szene mit Studio und Kamera, aber ohne Render: Sensoranpassung und die Lage der Buchecken im Bild (0..1)
    szene.szene_fertigstellen([baue_buch(job)], rendern=False)
    from bpy_extras.object_utils import world_to_camera_view
    cam = szene.cam
    bpy.context.view_layer.update()          # matrix_world der Kamera erst nach dem Update gültig
    pts = [world_to_camera_view(bpy.context.scene, cam, Vector(e)) for e in szene.ALLE_ECKEN]
    with open(args[2], "w", encoding="utf-8") as f:
        json.dump({"sensor_fit": cam.data.sensor_fit, "res": [job["res_x"], job["res_y"]], "clip_end": cam.data.clip_end,
                   "x": [p.x for p in pts], "y": [p.y for p in pts]}, f)
elif args[1] == "geometrie":
    # Mitte umgedreht: Ausdehnung jeder Buchhälfte und Höhe der flachen Lagen unter dem jeweiligen Deckel
    b = baue_buch(job)
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    erg = {}
    for tag, sign in (("R", 1), ("L", -1)):
        pts = []
        for o in b["kontext"].objekte:
            if o.type == "MESH" and o.name.startswith(f"Falz_{tag}"):
                v, _ = _welt_mesh(o, dg)
                pts += [tuple(q) for q in v]
        deckel = [o for o in b["kontext"].objekte if o.name == f"Deckel_{tag}"]
        dz = min(q[2] for q in _welt_mesh(deckel[0], dg)[0]) if deckel else None
        flach = [q for q in pts if sign * q[0] > 0.04]
        erg[tag] = {"anzahl": len(pts), "xmin": min((q[0] for q in pts), default=None), "xmax": max((q[0] for q in pts), default=None),
                    "flach_zmax": max((q[2] for q in flach), default=None), "deckel_zmin": dz}
    with open(args[2], "w", encoding="utf-8") as f:
        json.dump(erg, f)
elif args[1] == "flexuv":
    # Stehend mit biegsamem Umschlag: UV-Bereich der Bildseite jedes Deckels
    baue_buch(job)
    erg = {}
    for o in bpy.data.objects:
        if o.name.startswith("Deckel_") and o.type == "MESH" and o.data.uv_layers.active:
            ebene = o.data.uv_layers.active.data
            bild = {l.index for p in o.data.polygons if p.material_index == 1 for l in [o.data.loops[i] for i in p.loop_indices]}
            uv = [tuple(ebene[i].uv) for i in sorted(bild)]
            erg[o.name] = dict(u=[min(u for u, _ in uv), max(u for u, _ in uv)], v=[min(v for _, v in uv), max(v for _, v in uv)],
                               u_werte=sorted({round(u, 6) for u, _ in uv}), flaechen=sum(1 for p in o.data.polygons if p.material_index == 1))
    with open(args[2], "w", encoding="utf-8") as f:
        json.dump(erg, f)
elif args[1] == "probe":
    a = baue_buch(job, (0.0, 0.0), 0.0, "A_")
    b = baue_buch(job, (0.05, -0.03), 30.0, "B_")
    with open(args[2], "w", encoding="utf-8") as f:
        json.dump({"a": lage(a), "b": lage(b), "alle": sorted(o.name for o in bpy.data.objects)}, f)
else:
    szene.szene_fertigstellen([baue_buch(job, (float(args[2]), float(args[3])), float(args[4]))])
