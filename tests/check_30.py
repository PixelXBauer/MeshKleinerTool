"""CHECK 30: Bake "Platte ueber Koerper" -- alt vs. neu (misst Pixelschnee).

Szene in normierten Einheiten (Asset ~2.0 = 1.80 m):
  Koerper = rote Kugel r=0.90, Ruestung = blaue, einschalige Kappe r=0.91
  -> 1 cm Luft zwischen Haut und Platte (typisch fuer KI-Ruestung).
Fuer jede Low-Face wird das Texel am UV-Schwerpunkt gelesen und mit der
erwarteten Farbe verglichen (Platte = blau, Koerper = rot).

Alt (fester Cage 0.02 = 1.8 cm > 1 cm Luft): Koerper-Faces unter der Platte
bekommen Blau, Platten-Faces teils Rot -> "Schnee".
Neu (Explode + adaptiver Cage): < 2 % falsche Faces und deutlich besser als alt.

Aufruf: blender -b --factory-startup -P tests/check_30.py
"""
import math
import os
import sys
import tempfile

import bmesh
import bpy

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from meshopt import scene_io  # noqa: E402
from meshopt.config import build_profile  # noqa: E402
from meshopt.reduce import make_candidate  # noqa: E402
from meshopt.texture import LAST_STATS, bake_basecolor, uv_unwrap  # noqa: E402

R_BODY, R_PLATE, SIZE = 0.90, 0.91, 128


def _mat(name, rgb):
    m = bpy.data.materials.new(name)
    try:
        m.use_nodes = True
    except AttributeError:
        pass
    bsdf = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    bsdf.inputs["Base Color"].default_value = (*rgb, 1.0)
    return m


def _scene():
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=64, v_segments=32, radius=R_BODY)
    for f in bm.faces:
        f.material_index = 0
    segs, rings = 64, 10
    vd = {}
    for i in range(rings + 1):
        t = math.radians(55.0 * i / rings)
        for j in range(segs):
            a = 2 * math.pi * j / segs
            vd[(i, j)] = bm.verts.new((R_PLATE * math.sin(t) * math.cos(a),
                                       R_PLATE * math.sin(t) * math.sin(a),
                                       R_PLATE * math.cos(t)))
    for i in range(rings):
        for j in range(segs):
            f = bm.faces.new([vd[(i, j)], vd[(i + 1, j)], vd[(i + 1, (j + 1) % segs)],
                              vd[(i, (j + 1) % segs)]])
            f.material_index = 1
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-6)   # Pol der Kappe
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new("high")
    bm.to_mesh(me)
    bm.free()
    me.materials.append(_mat("rot", (0.8, 0.05, 0.05)))
    me.materials.append(_mat("blau", (0.05, 0.05, 0.8)))
    for p in me.polygons:
        p.use_smooth = True
    obj = bpy.data.objects.new("high", me)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def _wrong_faces(low, img):
    w, h = img.size
    px = list(img.pixels)
    uv = low.data.uv_layers.active.data
    wrong = total = 0
    for poly in low.data.polygons:
        c = sum((low.data.vertices[i].co for i in poly.vertices),
                low.data.vertices[poly.vertices[0]].co * 0.0) / len(poly.vertices)
        plate = c.length > (R_BODY + R_PLATE) / 2
        u = sum(uv[li].uv.x for li in poly.loop_indices) / poly.loop_total
        v = sum(uv[li].uv.y for li in poly.loop_indices) / poly.loop_total
        x, y = min(w - 1, int(u * w)), min(h - 1, int(v * h))
        r, _g, b = px[(y * w + x) * 4: (y * w + x) * 4 + 3]
        is_blue = b > r
        total += 1
        wrong += int(is_blue != plate)
    return wrong / max(1, total)


scene_io.reset_scene()
high = _scene()
geo = build_profile("armor")
tmp = tempfile.mkdtemp()
res = {}
for label, prof in (("alt", None), ("neu", build_profile("armor"))):
    low = make_candidate(high, 0.5, geo, None)
    uv_unwrap(low, prof, SIZE)
    img = bake_basecolor(high, low, SIZE, tmp, prof)
    res[label] = _wrong_faces(low, img)
    print(f"  {label}: falsche Faces {res[label]:.2%}  {LAST_STATS.get('basecolor')}")
    scene_io.delete_obj(low)

assert res["neu"] < 0.02, res
assert res["neu"] <= res["alt"], res
print(f"CHECK 30 OK  falsche Faces alt {res['alt']:.2%} -> neu {res['neu']:.2%}")
