"""
make_test_assets.py - erzeugt absichtlich "kaputte" KI-artige Testmeshes.

Simuliert typische Hunyuan-3D-Probleme:
  * sehr hohe Dichte (100k-300k Tris), Rauschen auf der Oberflaeche
  * ueberlappende Schalen (interne Flaechen), innere Muell-Inseln, Floater
  * geflippte Normalen, doppelte Vertices an UV-Naehten (GLB-Export)
  * eingebettete 1024px-Textur

Aufruf:
  blender --background --factory-startup --python make_test_assets.py -- --out test_assets
"""
import argparse
import math
import os
import random
import sys

import bpy
import bmesh
from mathutils import Matrix, Vector


def _argv():
    return sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]


def reset():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def add_shape(bm, kind, mat, segs=48, **kw):
    """Fuegt eine Grundform in bm ein und transformiert sie mit mat."""
    if kind == "sphere":
        res = bmesh.ops.create_uvsphere(bm, u_segments=segs, v_segments=segs // 2, radius=1.0)
    elif kind == "cyl":
        res = bmesh.ops.create_cone(bm, cap_ends=True, segments=segs, radius1=1.0, radius2=kw.get("r2", 1.0), depth=2.0)
    else:
        res = bmesh.ops.create_cube(bm, size=2.0)
    bmesh.ops.transform(bm, matrix=mat, verts=res["verts"])
    return res["verts"]


def T(loc=(0, 0, 0), scale=(1, 1, 1), rot=None):
    m = Matrix.Translation(Vector(loc)) @ Matrix.Diagonal(Vector(scale)).to_4x4()
    if rot:
        m = m @ Matrix.Rotation(math.radians(rot[1]), 4, rot[0])
    return m


def densify_and_noise(bm, max_len, amp, seed):
    random.seed(seed)
    for _ in range(10):
        long_edges = [e for e in bm.edges if e.calc_length() > max_len]
        if not long_edges:
            break
        bmesh.ops.subdivide_edges(bm, edges=long_edges, cuts=1, use_grid_fill=True)
        bmesh.ops.triangulate(bm, faces=[f for f in bm.faces if len(f.verts) > 4])
    bm.normal_update()
    for v in bm.verts:
        v.co += v.normal * random.uniform(-amp, amp)
    # einige Normalen flippen
    faces = list(bm.faces)
    for f in random.sample(faces, max(1, len(faces) // 50)):
        f.normal_flip()


def add_junk(bm, inside_pt, scale, seed):
    random.seed(seed)
    add_shape(bm, "sphere", T(inside_pt, (scale,) * 3), segs=12)        # interne Insel
    for _ in range(6):                                                  # Floater
        p = Vector((random.uniform(-1, 1), random.uniform(-1, 1), random.uniform(0, 2)))
        add_shape(bm, "cube", T(p, (scale * 0.05,) * 3))


def finish(bm, name, img_name):
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    obj = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(obj)
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    # UVs + Textur
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.smart_project(angle_limit=math.radians(66), island_margin=0.01)
    bpy.ops.object.mode_set(mode="OBJECT")
    size = 1024
    img = bpy.data.images.new(img_name, size, size)
    px = []
    for y in range(size):
        for x in range(size):
            c = ((x // 64) + (y // 64)) % 2
            px += [0.25 + 0.5 * x / size, 0.3 + 0.4 * c, 0.6 - 0.4 * y / size, 1.0]
    img.pixels.foreach_set(px)
    img.pack()
    mat = bpy.data.materials.new("M_" + name)
    mat.use_nodes = True
    nt = mat.node_tree
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = img
    nt.links.new(tex.outputs["Color"], nt.nodes["Principled BSDF"].inputs["Base Color"])
    me.materials.append(mat)
    return obj


def humanoid():
    bm = bmesh.new()
    add_shape(bm, "sphere", T((0, 0, 1.62), (0.11, 0.12, 0.13)))            # Kopf
    add_shape(bm, "cyl", T((0, 0, 1.47), (0.05, 0.05, 0.06)))               # Hals
    add_shape(bm, "cyl", T((0, 0, 1.2), (0.17, 0.11, 0.25), ), r2=1.25)      # Torso
    add_shape(bm, "sphere", T((0, 0, 0.92), (0.16, 0.11, 0.1)))             # Becken
    for s in (-1, 1):
        add_shape(bm, "cyl", T((s * 0.3, 0, 1.33), (0.045, 0.045, 0.16), ("Y", 70 * s)))   # Oberarm (A-Pose)
        add_shape(bm, "cyl", T((s * 0.5, 0, 1.18), (0.04, 0.04, 0.14), ("Y", 60 * s)))     # Unterarm
        add_shape(bm, "sphere", T((s * 0.62, 0, 1.06), (0.045, 0.025, 0.06)))             # Hand
        add_shape(bm, "cyl", T((s * 0.09, 0, 0.62), (0.07, 0.07, 0.3)))                    # Bein
        add_shape(bm, "cube", T((s * 0.09, 0.05, 0.04), (0.05, 0.11, 0.04)))               # Fuss
    add_junk(bm, (0, 0, 1.2), 0.06, 1)
    densify_and_noise(bm, 0.012, 0.0015, 2)
    return finish(bm, "raw_humanoid", "T_humanoid")


def weapon():
    bm = bmesh.new()
    v = add_shape(bm, "cube", T((0, 0, 0.75), (0.045, 0.008, 0.55)))        # Klinge
    for vert in v:                                                         # Spitze + Schneide
        if vert.co.z > 1.2:
            vert.co.x *= 0.05
        vert.co.y *= 0.2 if abs(vert.co.x) > 0.03 else 1.0
    add_shape(bm, "cube", T((0, 0, 0.19), (0.16, 0.025, 0.02)))             # Parierstange
    add_shape(bm, "cyl", T((0, 0, 0.05), (0.018, 0.018, 0.12)))             # Griff
    add_shape(bm, "sphere", T((0, 0, -0.09), (0.03, 0.03, 0.03)))           # Knauf
    add_junk(bm, (0, 0, 0.05), 0.008, 3)
    densify_and_noise(bm, 0.003, 0.0003, 4)
    return finish(bm, "raw_weapon", "T_weapon")


def armor():
    bm = bmesh.new()
    outer = bmesh.ops.create_uvsphere(bm, u_segments=64, v_segments=32, radius=1.0)["verts"]
    bmesh.ops.delete(bm, geom=[v for v in outer if v.co.z < -0.1], context="VERTS")
    bmesh.ops.solidify(bm, geom=list(bm.faces), thickness=0.06)
    bmesh.ops.transform(bm, matrix=T((0, 0, 0), (0.22, 0.18, 0.14)), verts=list(bm.verts))
    add_shape(bm, "cyl", T((0, 0, 0.0), (0.235, 0.195, 0.012)))             # Randwulst
    for i in range(3):                                                    # Lamellen
        add_shape(bm, "cube", T((0.12 + i * 0.03, 0, -0.03 - i * 0.04), (0.04, 0.17, 0.02), ("Y", 25)))
    add_junk(bm, (0, 0, 0.05), 0.02, 5)
    densify_and_noise(bm, 0.006, 0.0006, 6)
    return finish(bm, "raw_armor", "T_armor")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="test_assets")
    a = ap.parse_args(_argv())
    os.makedirs(a.out, exist_ok=True)
    for fn in (humanoid, weapon, armor):
        reset()
        obj = fn()
        path = os.path.abspath(os.path.join(a.out, obj.name + ".glb"))
        bpy.ops.export_scene.gltf(filepath=path, export_format="GLB", use_selection=True)
        print(f"[make_test_assets] {path}  tris={sum(len(p.vertices) - 2 for p in obj.data.polygons)}"
              f"  {os.path.getsize(path) / 1024:.0f} KB")


if __name__ == "__main__":
    main()
