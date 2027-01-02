"""Laeuft IN Blender:  blender -b --factory-startup -P bl_vorschau.py -- --paar IN.glb OUT.png [--paar ...] [--px 384]

Rendert je GLB ein Vorschau-PNG mit GLEICHER Kamera (Vorher/Nachher vergleichbar).
Kamera: schraeg von vorne, an der Bounding-Box des ERSTEN Modells ausgerichtet.
Workbench mit Texturfarben; ohne OpenGL-Kontext automatisch Cycles (wenig Samples).
Letzte Zeile: TEXOPT_JSON {"ok":..., "bilder":[...]}
"""
import json
import math
import os
import sys

import bpy
from mathutils import Vector


def antwort(d):
    print("TEXOPT_JSON " + json.dumps(d, ensure_ascii=False), flush=True)


def szene_bbox():
    lo = Vector((1e18, 1e18, 1e18))
    hi = Vector((-1e18, -1e18, -1e18))
    dg = bpy.context.evaluated_depsgraph_get()
    for o in bpy.context.scene.objects:
        if o.type != "MESH":
            continue
        oe = o.evaluated_get(dg)
        for c in oe.bound_box:
            w = oe.matrix_world @ Vector(c)
            lo = Vector(map(min, lo, w))
            hi = Vector(map(max, hi, w))
    return lo, hi


def kamera(lo, hi):
    mitte = (lo + hi) / 2
    groesse = max((hi - lo).length, 1e-3)
    cd = bpy.data.cameras.new("tx_cam")
    cd.type = "ORTHO"
    cd.ortho_scale = groesse * 0.95
    cam = bpy.data.objects.new("tx_cam", cd)
    bpy.context.scene.collection.objects.link(cam)
    richtung = Vector((math.sin(math.radians(30)), -math.cos(math.radians(30)), 0.35)).normalized()
    cam.location = mitte + richtung * groesse * 3
    cam.rotation_euler = (mitte - cam.location).to_track_quat("-Z", "Y").to_euler()
    cd.clip_end = groesse * 10
    bpy.context.scene.camera = cam
    bpy.context.view_layer.update()  # sonst ist matrix_world noch nicht berechnet
    return cam.matrix_world.copy(), cd.ortho_scale


def render(pfad, px):
    sc = bpy.context.scene
    sc.render.resolution_x = px
    sc.render.resolution_y = px
    sc.render.resolution_percentage = 100
    sc.render.image_settings.file_format = "PNG"
    sc.render.film_transparent = True
    sc.render.filepath = pfad
    try:
        sc.render.engine = "BLENDER_WORKBENCH"
        sh = sc.display.shading
        sh.light = "STUDIO"
        sh.color_type = "TEXTURE"
        bpy.ops.render.render(write_still=True)
        if os.path.exists(pfad):
            return "workbench"
    except Exception:  # noqa: BLE001
        pass
    sc.render.engine = "CYCLES"
    sc.cycles.samples = 8
    sc.cycles.use_denoising = False
    if sc.world is None:
        sc.world = bpy.data.worlds.new("tx_welt")
    sc.world.use_nodes = True
    bg = sc.world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[1].default_value = 1.5
    bpy.ops.render.render(write_still=True)
    return "cycles" if os.path.exists(pfad) else None


def main():
    a = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    paare = []
    px = 384
    i = 0
    while i < len(a):
        if a[i] == "--paar":
            paare.append((a[i + 1], a[i + 2]))
            i += 3
        elif a[i] == "--px":
            px = int(a[i + 1])
            i += 2
        else:
            i += 1
    erg = []
    cam_m = None
    ortho = None
    for glb, png in paare:
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.ops.import_scene.gltf(filepath=glb)
        if cam_m is None:
            cam_m, ortho = kamera(*szene_bbox())
        else:
            cd = bpy.data.cameras.new("tx_cam")
            cd.type = "ORTHO"
            cd.ortho_scale = ortho
            cd.clip_end = ortho * 20
            cam = bpy.data.objects.new("tx_cam", cd)
            bpy.context.scene.collection.objects.link(cam)
            cam.matrix_world = cam_m
            bpy.context.scene.camera = cam
        sun = bpy.data.objects.new("tx_sonne", bpy.data.lights.new("tx_sonne", "SUN"))
        sun.rotation_euler = (0.8, 0.2, 0.6)
        bpy.context.scene.collection.objects.link(sun)
        art = render(png, px)
        erg.append({"glb": glb, "png": png, "engine": art})
    antwort({"ok": all(e["engine"] for e in erg), "bilder": erg})


try:
    main()
except Exception as ex:  # noqa: BLE001
    antwort({"ok": False, "fehler": "%s: %s" % (type(ex).__name__, ex)})
