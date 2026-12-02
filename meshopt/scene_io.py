"""Szenen-Aufbau: zuruecksetzen, importieren, Objekte waehlen, Meshes zusammenfuegen."""
import os

import bpy
from mathutils import Matrix, Vector


def reset_scene() -> None:
    """Leere Szene (factory settings ohne Standardobjekte)."""
    bpy.ops.wm.read_factory_settings(use_empty=True)


def import_any(path: str) -> None:
    """Importiert eine Datei anhand ihrer Endung."""
    ext = os.path.splitext(path)[1].lower()
    if ext in (".glb", ".gltf"):
        bpy.ops.import_scene.gltf(filepath=path)
    elif ext == ".obj":
        bpy.ops.wm.obj_import(filepath=path)
    elif ext == ".fbx":
        bpy.ops.import_scene.fbx(filepath=path)
    elif ext == ".ply":
        bpy.ops.wm.ply_import(filepath=path)
    elif ext == ".stl":
        bpy.ops.wm.stl_import(filepath=path)
    else:
        raise SystemExit(f"Format nicht unterstuetzt: {ext}")


def select_only(objs: list, active=None) -> None:
    """Waehlt genau die Objekte in `objs` aus; setzt das aktive Objekt."""
    bpy.context.view_layer.update()
    for o in bpy.context.scene.objects:
        if o is not None and o not in objs:
            o.select_set(False)
    for o in objs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = active or (objs[0] if objs else None)


def join_meshes():
    """Alle Mesh-Objekte zu einem Objekt "asset" zusammenfuegen.

    Weltmatrizen werden in die Meshdaten eingebacken, Nicht-Mesh-Objekte
    geloescht, Modifier/Shape-Keys/Vertex-Gruppen entfernt.
    """
    meshes = [o for o in bpy.context.scene.objects if o.type == "MESH"]
    if not meshes:
        raise SystemExit("Keine Meshes in der Datei gefunden.")
    for o in meshes:
        if o.data.users > 1:
            o.data = o.data.copy()
        mw = o.matrix_world.copy()
        o.parent = None
        o.data.transform(mw)
        o.matrix_world = Matrix.Identity(4)
    for o in [o for o in bpy.context.scene.objects if o.type != "MESH"]:
        bpy.data.objects.remove(o, do_unlink=True)
    select_only(meshes, meshes[0])
    if len(meshes) > 1:
        bpy.ops.object.join()
    obj = bpy.context.view_layer.objects.active
    obj.name = "asset"
    obj.modifiers.clear()
    if obj.data.shape_keys:
        obj.shape_key_clear()
    obj.vertex_groups.clear()
    return obj


def strip_mesh_data(obj) -> None:
    """Vertex-Farben, Custom-Normals und Fremd-Attribute entfernen (Dateigroesse!)."""
    me = obj.data
    for ca in list(me.color_attributes):
        me.color_attributes.remove(ca)
    keep = {"position", "material_index", "sharp_face", "sharp_edge", ".edge_verts",
            ".corner_vert", ".corner_edge", ".select_vert", ".select_edge", ".select_poly"}
    keep |= {uv.name for uv in me.uv_layers}
    for attr in list(me.attributes):
        if attr.name not in keep and not attr.name.startswith("."):
            try:
                me.attributes.remove(attr)
            except RuntimeError:
                pass
    if hasattr(me, "has_custom_normals") and me.has_custom_normals:
        select_only([obj])
        bpy.ops.mesh.customdata_custom_splitnormals_clear()


def bbox(obj) -> tuple[Vector, Vector]:
    """Bounding-Box (min, max) in lokalen Koordinaten."""
    xs = [v.co for v in obj.data.vertices]
    mn = Vector((min(c.x for c in xs), min(c.y for c in xs), min(c.z for c in xs)))
    mx = Vector((max(c.x for c in xs), max(c.y for c in xs), max(c.z for c in xs)))
    return mn, mx


def normalize(obj) -> float:
    """Zentrieren + auf laengste Kante NORM_SIZE skalieren. Gibt Rueckskalierung zurueck."""
    from .config import NORM_SIZE
    mn, mx = bbox(obj)
    size = max(mx - mn)
    center = (mn + mx) / 2
    obj.data.transform(Matrix.Scale(NORM_SIZE / size, 4) @ Matrix.Translation(-center))
    return size / NORM_SIZE


def origin_offset(obj, mode: str) -> Vector:
    """Verschiebungsvektor zum Ursprung: "bottom" -> Mitte X/Y, min Z; sonst BBox-Mitte."""
    mn, mx = bbox(obj)
    if mode == "bottom":
        return Vector(((mn.x + mx.x) / 2, (mn.y + mx.y) / 2, mn.z))
    return Vector(((mn.x + mx.x) / 2, (mn.y + mx.y) / 2, (mn.z + mx.z) / 2))


def duplicate(obj, name: str):
    """Kopie des Objekts mit eigener Meshkopie, in der Szene verlinkt."""
    new = obj.copy()
    new.data = obj.data.copy()
    new.name = name
    bpy.context.scene.collection.objects.link(new)
    return new


def delete_obj(obj) -> None:
    """Objekt und ungenutzte Meshdaten loeschen."""
    me = obj.data
    bpy.data.objects.remove(obj, do_unlink=True)
    if me and me.users == 0:
        bpy.data.meshes.remove(me)


def apply_modifiers(obj) -> None:
    """Modifier ohne bpy.ops anwenden (robust im Background-Modus)."""
    dg = bpy.context.evaluated_depsgraph_get()
    me = bpy.data.meshes.new_from_object(obj.evaluated_get(dg),
                                         preserve_all_data_layers=True, depsgraph=dg)
    old = obj.data
    obj.modifiers.clear()
    obj.data = me
    if old.users == 0:
        bpy.data.meshes.remove(old)
