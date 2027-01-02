"""Laeuft IN Blender:  blender -b --factory-startup -P bl_geometrie.py -- <args>

Geometriestufe fuer bereits texturierte GLB:
  --input X.glb --output Y.glb [--merge 1] [--ratio 0.6] [--tangenten 0]
1. GLB importieren (Materialien/Texturen/UVs/Rig bleiben im Blender-Material).
2. Doppelte Vertices zusammenfuehren (nur gleiche Position; UVs liegen pro Ecke
   und bleiben deshalb erhalten).
3. Optional: Collapse-Decimate (nicht bei Shape-Keys). Danach Shading neu:
   glatt + scharfe Kanten ab 60 Grad (Custom-Normals passen nicht mehr).
4. GLB-Export: Bilder im Originalformat (AUTO), Animation/Skin/Morph an,
   KEIN Draco (Godot kann es nicht).
Letzte Zeile: TEXOPT_JSON {...}
"""
import json
import math
import sys

import bpy  # zuerst bpy (pip-Modul braucht das fuer bmesh)
import bmesh  # noqa: E402


def args():
    a = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    d = {"merge": "1", "ratio": "1.0", "tangenten": "0"}
    i = 0
    while i < len(a):
        if a[i].startswith("--") and i + 1 < len(a):
            d[a[i][2:]] = a[i + 1]
            i += 2
        else:
            i += 1
    return d


def antwort(d):
    print("TEXOPT_JSON " + json.dumps(d, ensure_ascii=False), flush=True)


def tris(me):
    return sum(len(p.vertices) - 2 for p in me.polygons)


def apply_mod(obj, mod):
    dg = bpy.context.evaluated_depsgraph_get()
    neu = bpy.data.meshes.new_from_object(obj.evaluated_get(dg), preserve_all_data_layers=True, depsgraph=dg)
    obj.modifiers.remove(mod)
    alt = obj.data
    obj.data = neu
    if alt.users == 0:
        bpy.data.meshes.remove(alt)


def main():
    a = args()
    merge = a["merge"] == "1"
    ratio = float(a["ratio"])
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=a["input"])
    objs = [o for o in bpy.context.scene.objects if o.type == "MESH"]
    if not objs:
        antwort({"ok": False, "fehler": "Keine Meshes nach dem Import."})
        return
    info = {"ok": True, "objekte": [], "tris_vorher": 0, "tris_nachher": 0, "verts_zusammengefuehrt": 0}
    erledigt = set()
    for o in objs:
        me = o.data
        if me.name in erledigt:
            continue
        erledigt.add(me.name)
        t0 = tris(me)
        e = {"name": o.name, "tris_vorher": t0}
        if merge:
            bm = bmesh.new()
            bm.from_mesh(me)
            v0 = len(bm.verts)
            ausdehnung = max(o.dimensions) if max(o.dimensions) > 0 else 1.0
            bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=ausdehnung * 1e-6)
            e["verts_zusammengefuehrt"] = v0 - len(bm.verts)
            info["verts_zusammengefuehrt"] += v0 - len(bm.verts)
            bm.to_mesh(me)
            bm.free()
            me.update()
        if ratio < 0.999:
            if me.shape_keys:
                e["reduktion"] = "uebersprungen (Shape-Keys)"
            else:
                m = o.modifiers.new("texopt_dec", "DECIMATE")
                m.decimate_type = "COLLAPSE"
                m.ratio = ratio
                m.use_collapse_triangulate = True
                # Armature-Modifier darf nicht mit angewendet werden -> nach vorne nur Decimate.
                arm = [x for x in o.modifiers if x.type == "ARMATURE"]
                for x in arm:
                    x.show_viewport = False
                apply_mod(o, m)
                for x in arm:
                    x.show_viewport = True
                me = o.data
                try:
                    if getattr(me, "has_custom_normals", False):
                        with bpy.context.temp_override(object=o, active_object=o, selected_objects=[o]):
                            bpy.ops.mesh.customdata_custom_splitnormals_clear()
                except Exception:  # noqa: BLE001
                    pass
                try:
                    me.shade_smooth()
                    me.set_sharp_from_angle(angle=math.radians(60))
                except Exception:  # noqa: BLE001 -- aeltere Blender-Versionen
                    for p in me.polygons:
                        p.use_smooth = True
                e["reduktion"] = "ratio %.2f" % ratio
        e["tris_nachher"] = tris(o.data)
        info["tris_vorher"] += t0
        info["tris_nachher"] += e["tris_nachher"]
        info["objekte"].append(e)

    props = {p.identifier for p in bpy.ops.export_scene.gltf.get_rna_type().properties}
    kw = dict(
        filepath=a["output"], export_format="GLB", use_selection=False, export_apply=False,
        export_yup=True, export_texcoords=True, export_normals=True,
        export_tangents=a["tangenten"] == "1", export_materials="EXPORT",
        export_image_format="AUTO", export_unused_images=False, export_unused_textures=False,
        export_animations=True, export_skins=True, export_morph=True,
        export_cameras=False, export_lights=False, export_extras=False,
        export_draco_mesh_compression_enable=False,
    )
    kw = {k: v for k, v in kw.items() if k == "filepath" or k in props}
    bpy.ops.export_scene.gltf(**kw)
    antwort(info)


try:
    main()
except Exception as ex:  # noqa: BLE001
    antwort({"ok": False, "fehler": "%s: %s" % (type(ex).__name__, ex)})
