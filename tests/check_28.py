"""CHECK 28: Voxel-Remesh-Sicherheitsnetz.

Prueft, dass ein SEHR DUENNES, einschaliges Ruestungsteil (offene Kappe), das der
Voxel-Remesh sonst fast ausloescht, NICHT leer/winzig herauskommt: der Remesh muss
verworfen werden und das Original-Mesh erhalten bleiben.
"""
import math
import os
import sys

import bmesh
import bpy

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from meshopt import scene_io
from meshopt.cleanup import cleanup
from meshopt.config import build_profile
from meshopt.remesh import mesh_volume, voxel_remesh
from meshopt.reduce import tri_count


def _thin_cap(name: str):
    """Offene Halbkugel-Schale (einschalig, praktisch ohne Volumen) als Testobjekt."""
    bm = bmesh.new()
    segs, rings, r = 32, 8, 0.3
    vd = {}
    for i in range(rings + 1):
        t = math.radians(90.0 * i / rings)
        for j in range(segs + 1):
            a = math.radians(360.0 * j / segs)
            vd[(i, j)] = bm.verts.new((r * math.sin(t) * math.cos(a),
                                       r * math.sin(t) * math.sin(a),
                                       r * math.cos(t)))
    for i in range(rings):
        for j in range(segs):
            bm.faces.new([vd[(i, j)], vd[(i + 1, j)], vd[(i + 1, j + 1)], vd[(i, j + 1)]])
    bm.normal_update()
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    obj = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(obj)
    return obj


scene_io.reset_scene()
obj = _thin_cap("duenn_kappe_check")
scene_io.normalize(obj)
prof = build_profile("armor")

# Wie in der Pipeline: erst Cleanup, dann (auto-)Remesh.
scene_io.strip_mesh_data(obj)
cleanup(obj, prof)
before_faces = len(obj.data.polygons)
assert before_faces > 0, before_faces

info = voxel_remesh(obj, prof)
after_faces = len(obj.data.polygons)
after_tris = tri_count(obj)
vol = abs(mesh_volume(obj))

# Der Remesh muss verworfen worden sein und das Mesh darf NICHT verschwinden.
assert info.get("aborted") is True, info
assert after_faces >= 0.5 * before_faces, (before_faces, after_faces)
assert after_tris > 0, after_tris

print(f"CHECK 28 OK Remesh verworfen (Faces {before_faces} -> {after_faces}, "
      f"Tris {after_tris}, Volumen {vol:.6f})")
