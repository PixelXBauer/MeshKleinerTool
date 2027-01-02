"""Erzeugt texturierte Test-GLBs fuer texopt (laeuft IN Blender).

  blender -b --factory-startup -P tests/texopt_testassets.py -- --out tex_test

figur_4k.glb      ~80k Dreiecke, 4096 Basisfarbe (RGBA, Alpha ueberall 255 = unnoetig),
                  4096 Normal-Map, 2048 ORM -- wie eine frisch texturierte KI-Figur
alpha_mix.glb     2 Objekte: Blatt mit ECHTER Alpha-Maske (MASK) + Kiste mit JPEG
rig_anim.glb      Mesh mit Armature, Gewichten und einer Animation + 2048-Textur
Mit --held NUR: held_575k.glb (~575k Dreiecke, 4K/4K/2K -- schwerer Godot-Held)
"""
import math
import os
import sys

import bpy
import numpy as np


def args():
    a = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    return a[a.index("--out") + 1] if "--out" in a else "tex_test"


def rauschen(n, seed, oktaven=5):
    rng = np.random.default_rng(seed)
    acc = np.zeros((n, n), np.float32)
    amp = 1.0
    for o in range(oktaven):
        k = 4 * 2 ** o
        g = rng.random((k + 1, k + 1)).astype(np.float32)
        idx = np.linspace(0, k, n, dtype=np.float32)
        i0 = np.floor(idx).astype(int).clip(0, k - 1)
        f = idx - i0
        f = f * f * (3 - 2 * f)
        a = g[i0][:, i0] * (1 - f)[None, :] + g[i0][:, i0 + 1] * f[None, :]
        b = g[i0 + 1][:, i0] * (1 - f)[None, :] + g[i0 + 1][:, i0 + 1] * f[None, :]
        acc += amp * (a * (1 - f)[:, None] + b * f[:, None])
        amp *= 0.5
    acc -= acc.min()
    return acc / max(acc.max(), 1e-6)


def bild(name, rgba, fmt="PNG", pfad=None):
    h, w = rgba.shape[:2]
    im = bpy.data.images.new(name, w, h, alpha=True)
    im.pixels.foreach_set(rgba.astype(np.float32).ravel())
    if fmt == "JPEG":
        im.filepath_raw = pfad
        im.file_format = "JPEG"
        im.save()
        bpy.data.images.remove(im)
        im = bpy.data.images.load(pfad)
        im.pack()
    else:
        im.file_format = "PNG"
        im.pack()
    return im


def farbtextur(n, seed, alpha=None):
    r = rauschen(n, seed)
    r2 = rauschen(n, seed + 1, 4)
    rgba = np.ones((n, n, 4), np.float32)
    rgba[..., 0] = 0.35 + 0.5 * r
    rgba[..., 1] = 0.25 + 0.4 * r2
    rgba[..., 2] = 0.2 + 0.3 * r * r2
    # ein paar "gemalte" Streifen
    y = np.linspace(0, 1, n)[:, None]
    rgba[..., 1] += 0.08 * (np.sin(y * 60) > 0.7)
    if alpha is not None:
        rgba[..., 3] = alpha
    return np.clip(rgba, 0, 1)


def normaltextur(n, seed):
    hgt = rauschen(n, seed, 6) * 6.0
    gy, gx = np.gradient(hgt)
    nx, ny, nz = -gx * n / 64, -gy * n / 64, np.ones_like(hgt)
    l = np.sqrt(nx * nx + ny * ny + nz * nz)
    rgba = np.ones((n, n, 4), np.float32)
    rgba[..., 0] = nx / l * 0.5 + 0.5
    rgba[..., 1] = ny / l * 0.5 + 0.5
    rgba[..., 2] = nz / l * 0.5 + 0.5
    return rgba


def material(name, basis, normal=None, orm=None, alpha_maske=False):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    t = nt.nodes.new("ShaderNodeTexImage")
    t.image = basis
    nt.links.new(t.outputs["Color"], bsdf.inputs["Base Color"])
    if alpha_maske:
        nt.links.new(t.outputs["Alpha"], bsdf.inputs["Alpha"])
        try:
            m.blend_method = "CLIP"
        except Exception:  # noqa: BLE001
            pass
        try:
            m.surface_render_method = "DITHERED"
        except Exception:  # noqa: BLE001
            pass
    if normal is not None:
        tn = nt.nodes.new("ShaderNodeTexImage")
        tn.image = normal
        normal.colorspace_settings.name = "Non-Color"
        nm = nt.nodes.new("ShaderNodeNormalMap")
        nt.links.new(tn.outputs["Color"], nm.inputs["Color"])
        nt.links.new(nm.outputs["Normal"], bsdf.inputs["Normal"])
    if orm is not None:
        to = nt.nodes.new("ShaderNodeTexImage")
        to.image = orm
        orm.colorspace_settings.name = "Non-Color"
        sep = nt.nodes.new("ShaderNodeSeparateColor")
        nt.links.new(to.outputs["Color"], sep.inputs["Color"])
        nt.links.new(sep.outputs["Green"], bsdf.inputs["Roughness"])
        nt.links.new(sep.outputs["Blue"], bsdf.inputs["Metallic"])
    return m


def smart_uv(o):
    bpy.context.view_layer.objects.active = o
    o.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.smart_project(angle_limit=math.radians(66), island_margin=0.01)
    bpy.ops.object.mode_set(mode="OBJECT")
    o.select_set(False)


def export(pfad):
    bpy.ops.export_scene.gltf(filepath=pfad, export_format="GLB", export_image_format="AUTO")
    print("geschrieben:", pfad, os.path.getsize(pfad) // 1024, "KB")


def figur(out):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.mesh.primitive_uv_sphere_add(segments=256, radius=1.0, ring_count=160)
    o = bpy.context.active_object
    o.name = "Figur"
    o.scale = (0.45, 0.35, 1.0)
    bpy.ops.object.transform_apply(scale=True)
    for v in o.data.vertices:
        v.co.z += 0.04 * math.sin(v.co.x * 23) * math.cos(v.co.y * 17)
    bpy.ops.object.shade_smooth()
    smart_uv(o)
    basis = bild("figur_basis", farbtextur(4096, 1, alpha=1.0))
    normal = bild("figur_normal", normaltextur(4096, 7))
    orm_px = np.ones((2048, 2048, 4), np.float32)
    orm_px[..., 1] = 0.4 + 0.5 * rauschen(2048, 3, 4)
    orm_px[..., 2] = 0.1 * rauschen(2048, 4, 3)
    orm = bild("figur_orm", orm_px)
    o.data.materials.append(material("Figur_Mat", basis, normal, orm))
    export(os.path.join(out, "figur_4k.glb"))


def alpha_mix(out):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(0, 0, 0.5))
    blatt = bpy.context.active_object
    blatt.name = "Blatt"
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.subdivide(number_cuts=40)
    bpy.ops.object.mode_set(mode="OBJECT")
    n = 2048
    yy, xx = np.mgrid[0:n, 0:n] / n
    maske = (((xx - 0.5) ** 2 / 0.16 + (yy - 0.5) ** 2 / 0.09) < 1).astype(np.float32)
    b1 = bild("blatt_basis", farbtextur(n, 11, alpha=maske))
    blatt.data.materials.append(material("Blatt_Mat", b1, alpha_maske=True))
    bpy.ops.mesh.primitive_cube_add(size=0.6, location=(1.2, 0, 0.3))
    kiste = bpy.context.active_object
    kiste.name = "Kiste"
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.subdivide(number_cuts=30)
    bpy.ops.object.mode_set(mode="OBJECT")
    smart_uv(kiste)
    b2 = bild("kiste_basis", farbtextur(2048, 21), fmt="JPEG", pfad=os.path.join(out, "_kiste.jpg"))
    kiste.data.materials.append(material("Kiste_Mat", b2))
    export(os.path.join(out, "alpha_mix.glb"))
    os.remove(os.path.join(out, "_kiste.jpg"))


def rig_anim(out):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.mesh.primitive_cylinder_add(vertices=48, depth=2.0, radius=0.3, location=(0, 0, 1))
    o = bpy.context.active_object
    o.name = "Arm"
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.loopcut_slide(MESH_OT_loopcut={"number_cuts": 30, "edge_index": 1})
    bpy.ops.object.mode_set(mode="OBJECT")
    smart_uv(o)
    o.data.materials.append(material("Arm_Mat", bild("arm_basis", farbtextur(2048, 31, alpha=1.0))))
    arm_d = bpy.data.armatures.new("Skelett")
    arm = bpy.data.objects.new("Skelett", arm_d)
    bpy.context.scene.collection.objects.link(arm)
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode="EDIT")
    b1 = arm_d.edit_bones.new("unten")
    b1.head, b1.tail = (0, 0, 0), (0, 0, 1)
    b2 = arm_d.edit_bones.new("oben")
    b2.head, b2.tail = (0, 0, 1), (0, 0, 2)
    b2.parent = b1
    bpy.ops.object.mode_set(mode="OBJECT")
    gu = o.vertex_groups.new(name="unten")
    go = o.vertex_groups.new(name="oben")
    for v in o.data.vertices:
        w = max(0.0, min(1.0, v.co.z - 0.5))
        gu.add([v.index], 1 - w, "REPLACE")
        go.add([v.index], w, "REPLACE")
    o.parent = arm
    mod = o.modifiers.new("Armature", "ARMATURE")
    mod.object = arm
    arm.animation_data_create()
    act = bpy.data.actions.new("Winken")
    arm.animation_data.action = act
    pb = arm.pose.bones["oben"]
    pb.rotation_mode = "XYZ"
    for f, wnk in ((1, 0), (12, 0.8), (24, 0)):
        pb.rotation_euler = (wnk, 0, 0)
        pb.keyframe_insert("rotation_euler", frame=f)
    export(os.path.join(out, "rig_anim.glb"))


def held(out):
    """Hero-Mesh ~575k Dreiecke (wie ein schwerer Godot-Held): 4K-Albedo, 4K-Normal, 2K-ORM.
    UVs kommen direkt aus der UV-Kugel (Smart-UV waere bei 575k Flaechen zu langsam)."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.mesh.primitive_uv_sphere_add(segments=640, ring_count=450, radius=1.0)
    o = bpy.context.active_object
    o.name = "Held"
    o.scale = (0.45, 0.35, 1.0)
    bpy.ops.object.transform_apply(scale=True)
    co = np.empty(len(o.data.vertices) * 3, np.float32)
    o.data.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3)
    co[:, 2] += 0.02 * np.sin(co[:, 0] * 31) * np.cos(co[:, 1] * 27)
    o.data.vertices.foreach_set("co", co.ravel())
    o.data.update()
    bpy.ops.object.shade_smooth()
    basis = bild("held_albedo", farbtextur(4096, 41, alpha=1.0))
    normal = bild("held_normal", normaltextur(4096, 47))
    orm_px = np.ones((2048, 2048, 4), np.float32)
    orm_px[..., 1] = 0.4 + 0.5 * rauschen(2048, 43, 4)
    orm_px[..., 2] = 0.1 * rauschen(2048, 44, 3)
    o.data.materials.append(material("Held_Mat", basis, normal, bild("held_orm", orm_px)))
    export(os.path.join(out, "held_575k.glb"))


def main():
    out = os.path.abspath(args())
    os.makedirs(out, exist_ok=True)
    if "--held" in sys.argv:
        held(out)
        return
    figur(out)
    alpha_mix(out)
    rig_anim(out)


main()
