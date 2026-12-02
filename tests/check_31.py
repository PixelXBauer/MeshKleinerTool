"""CHECK 31: Cleanup + Remesh behalten duenne Platten und Kleinteile.

Szene: Koerper-Kugel r=0.9 + einschalige Platte 1 cm darueber, deren Normalen
NACH INNEN (zum Koerper) zeigen, + kleine geschlossene Niete (< 0.2 % Flaeche).
Erwartung mit Profil "humanoid_armor":
  - Platte wird NICHT als innere Schale geloescht (beidseitiger Sichttest),
  - Platten-Normalen zeigen danach nach aussen (Orientierung pro Insel),
  - Niete ueberlebt den Floater-Filter (keep_island_faces),
  - Voxel-Remesh (scope safe) remesht nur den Koerper, Platte + Niete bleiben
    getrennte Inseln.

Aufruf: blender -b --factory-startup -P tests/check_31.py
"""
import math
import os
import sys

import bmesh
import bpy

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from meshopt import scene_io  # noqa: E402
from meshopt.cleanup import cleanup  # noqa: E402
from meshopt.config import build_profile  # noqa: E402
from meshopt.health import islands  # noqa: E402
from meshopt.remesh import voxel_remesh_scoped  # noqa: E402

scene_io.reset_scene()
bm = bmesh.new()
bmesh.ops.create_uvsphere(bm, u_segments=48, v_segments=24, radius=0.9)
segs, rings, rp = 48, 8, 0.91
vd = {}
for i in range(rings + 1):
    t = math.radians(10 + 40.0 * i / rings)
    for j in range(segs):
        a = 2 * math.pi * j / segs
        vd[(i, j)] = bm.verts.new((rp * math.sin(t) * math.cos(a), rp * math.sin(t) * math.sin(a),
                                   rp * math.cos(t)))
for i in range(rings):
    for j in range(segs):
        # Windung so, dass die Normale zum Koerper zeigt
        bm.faces.new([vd[(i, j)], vd[(i, (j + 1) % segs)], vd[(i + 1, (j + 1) % segs)],
                      vd[(i + 1, j)]])
niete = bmesh.ops.create_icosphere(bm, subdivisions=2, radius=0.02)
bmesh.ops.translate(bm, vec=(0.0, 0.0, 0.94), verts=niete["verts"])
me = bpy.data.meshes.new("asset")
bm.to_mesh(me)
bm.free()
obj = bpy.data.objects.new("asset", me)
bpy.context.scene.collection.objects.link(obj)

prof = build_profile("humanoid_armor")
st = cleanup(obj, prof)
b = bmesh.new()
b.from_mesh(obj.data)
b.normal_update()
b.faces.index_update()
isl = islands(b)
plate = [f for f in b.faces if 0.905 < f.calc_center_median().length < 0.93
         and f.calc_center_median().z < 0.85]
assert plate, f"Platte geloescht! {st}"
out = sum(1 for f in plate if f.normal.dot(f.calc_center_median()) > 0) / len(plate)
assert out > 0.9, f"Platten-Normalen zeigen nicht nach aussen ({out:.0%})"
assert len(isl) >= 3, f"Niete/Platte verloren: {len(isl)} Inseln, {st}"
b.free()

info = voxel_remesh_scoped(obj, prof)
b = bmesh.new()
b.from_mesh(obj.data)
b.faces.index_update()
n_after = len(islands(b))
b.free()
assert info.get("remeshed_islands") == 1, info
assert n_after >= 3, (n_after, info)
print(f"CHECK 31 OK  Platte bleibt ({len(plate)} Faces, {out:.0%} aussen), "
      f"{n_after} Inseln nach Remesh, {info.get('reasons')}")
