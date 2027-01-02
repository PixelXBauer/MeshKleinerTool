"""Laeuft IN Blender:  blender -b --factory-startup -P bl_pruefen.py -- --input X.glb

Re-Import-Pruefung: Laesst sich die Datei in Blender oeffnen, und kommt alles an?
  * Import ohne Ausnahme
  * Meshes mit Dreiecken vorhanden
  * jedes Bild im Material hat Pixel (Groesse > 0, dekodierbar)
  * jedes texturierte Mesh hat eine UV-Map
Letzte Zeile: TEXOPT_JSON {"ok":..., "fehler":[...], ...}
"""
import json
import sys

import bpy


def antwort(d):
    print("TEXOPT_JSON " + json.dumps(d, ensure_ascii=False), flush=True)


def main():
    a = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    pfad = a[a.index("--input") + 1]
    bpy.ops.wm.read_factory_settings(use_empty=True)
    try:
        bpy.ops.import_scene.gltf(filepath=pfad)
    except Exception as ex:  # noqa: BLE001
        zeilen = [z.strip() for z in str(ex).splitlines() if z.strip() and not z.strip().startswith(("File ", "~", "^", "Location:"))]
        kern = zeilen[-1] if zeilen else str(ex)
        antwort({"ok": False, "fehler": ["Blender-Import fehlgeschlagen: %s" % kern[:300]]})
        return
    fehler = []
    objs = [o for o in bpy.context.scene.objects if o.type == "MESH"]
    tris = sum(sum(len(p.vertices) - 2 for p in o.data.polygons) for o in objs)
    if not objs or tris == 0:
        fehler.append("Keine Geometrie nach dem Import.")
    bilder = []
    for im in bpy.data.images:
        if im.type != "IMAGE":
            continue
        b = {"name": im.name, "groesse": list(im.size)}
        try:
            _ = im.pixels[0] if im.size[0] else None
            b["pixel"] = im.size[0] > 0 and im.size[1] > 0
        except Exception:  # noqa: BLE001
            b["pixel"] = False
        if not b["pixel"]:
            fehler.append("Bild %r hat in Blender keine Pixel (nicht dekodierbar/fehlt)." % im.name)
        bilder.append(b)
    for o in objs:
        textur = False
        for slot in o.material_slots:
            m = slot.material
            if m and m.use_nodes:
                for n in m.node_tree.nodes:
                    if n.type == "TEX_IMAGE":
                        if n.image is None:
                            fehler.append("Material %r: Bildknoten ohne Bild." % m.name)
                        textur = True
        if textur and len(o.data.uv_layers) == 0:
            fehler.append("Objekt %r hat Texturen, aber keine UV-Map." % o.name)
    antwort({"ok": not fehler, "fehler": fehler, "meshes": len(objs), "dreiecke": tris,
             "materialien": len([m for m in bpy.data.materials if m.users]), "bilder": bilder,
             "blender": bpy.app.version_string})


try:
    main()
except Exception as ex:  # noqa: BLE001
    antwort({"ok": False, "fehler": ["%s: %s" % (type(ex).__name__, ex)]})
