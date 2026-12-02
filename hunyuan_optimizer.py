#!/usr/bin/env python3
"""
hunyuan_optimizer.py - Headless-Blender-Pipeline fuer KI-Meshes (Hunyuan 3D v2.1)

Import -> Diagnose -> Cleanup -> (Voxel-Remesh) -> Schutz-Gewichte -> gezieltes
Decimate mit Groessen-Suche -> UV/Textur (keep | bake | none) -> GLB-Export -> Report

Aufruf (Blender >= 4.2, getestet mit 4.2 LTS und 5.1):
  blender --background --factory-startup --python hunyuan_optimizer.py -- \
      --input raw.glb --output clean.glb --profile weapon --target-kb 180

Alternativ mit dem pip-Modul "bpy":  python hunyuan_optimizer.py --input ... (gleiche Argumente)

Alle Profilwerte lassen sich ueberschreiben:  --set sharp_angle=35 --set voxel_res=220
"""
import argparse
import json
import math
import os
import sys
import tempfile
import time
from collections import deque

import bpy
import bmesh
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

# =============================================================================
# 1) PROFILE
# =============================================================================
# Alle Distanzen sind relativ: das Mesh wird intern auf "laengste Kante = 2.0"
# normalisiert und beim Export wieder zurueckskaliert. Dadurch gelten dieselben
# Schwellwerte fuer jedes Asset, egal in welcher Groesse Hunyuan es ausgibt.
BASE_PROFILE = dict(
    # --- Cleanup ---
    merge_dist=2e-5,          # Merge by Distance (UV-Naht-Duplikate). Klein halten: duenne Klingen!
    min_island_area=0.002,    # Inseln < 0.2 % der Gesamtflaeche = Floater -> loeschen
    remove_internal=True,     # komplett verdeckte Inseln (innere Schalen) loeschen
    internal_rays=7,          # Strahlen pro Testflaeche
    fill_holes_sides=32,      # Loecher bis N Kanten schliessen (0 = aus)
    # --- Remesh ---
    remesh="none",            # none | voxel | auto (voxel, wenn nach Cleanup nicht wasserdicht)
    voxel_res=180,            # Voxel entlang der laengsten Achse
    remesh_volume_tol=0.05,   # Volumenzuwachs > 5 % => Teile verschmolzen -> feiner remeshen
    # --- Vorglaettung (nur nicht-scharfe Vertices) ---
    pre_smooth_iters=2,
    pre_smooth_factor=0.5,
    # --- Kantenschutz ---
    sharp_angle=40.0,         # Diederwinkel ab dem eine Kante als "scharf" gilt
    feature_proxy_tris=6000,  # scharfe Kanten auf entrauschtem Proxy dieser Groesse suchen
    feature_radius=0.012,     # Vertices in diesem Abstand zu einer Feature-Linie schuetzen
    sharp_weight=0.8,         # Schutzgewicht 0..1 (1.0 = harte Sperre -> Budget evtl. unerreichbar!)
    boundary_weight=0.9,      # Schutz fuer offene Raender (Schalen, Rand von Platten)
    protect_regions=[],       # [{"axis":"Z","from":0.86,"to":1.0,"weight":0.7}]  (0..1 der BBox)
    protect_factor=1.0,       # Decimate.vertex_group_factor
    # --- Reduktion ---
    planar_angle=0.0,         # Limited Dissolve VOR dem Collapse (Grad, 0 = aus)
    post_planar_angle=1.0,    # Limited Dissolve NACH dem Collapse (kollineare Punkte weg)
    symmetry="",              # "" | "X" | "Y" | "Z"
    min_tris=300,
    max_tris=20000,
    # --- Shading / Export ---
    shade="auto",             # auto (smooth by angle) | flat | smooth
    shade_angle=40.0,
    origin="center",          # center | bottom
    texture="auto",           # auto (=bake wenn Textur vorhanden) | keep | bake | none
    tex_size=256,
    tex_min_size=64,
    image_format="JPEG",      # JPEG | WEBP | PNG
    image_quality=80,
    export_normals=True,
    draco=False,
    max_iter=8,
)

PROFILES = {
    # Humanoide: Voxel-Remesh repariert ueberlappende Koerperteile/innere Flaechen,
    # Kopf-Region wird staerker geschuetzt, Symmetrie verhindert schiefe Gesichter.
    "humanoid": dict(
        remesh="voxel", voxel_res=200, remesh_volume_tol=0.04,
        pre_smooth_iters=1,
        sharp_angle=55.0, sharp_weight=0.6,
        protect_regions=[{"axis": "Z", "from": 0.86, "to": 1.0, "weight": 0.7},   # Kopf
                         {"axis": "Z", "from": 0.0, "to": 0.06, "weight": 0.4}],   # Fuesse
        symmetry="X", origin="bottom",
        min_tris=1500, max_tris=12000, shade="auto", shade_angle=45.0,
    ),
    # Waffen: KEIN Voxel-Remesh (duenne Klinge wuerde zerfallen), starke Planar-
    # Reduktion auf Klingenflaechen, hoher Schutz fuer Schneiden/Kanten.
    "weapon": dict(
        remesh="none", min_island_area=0.0003, fill_holes_sides=64,
        pre_smooth_iters=2,
        planar_angle=4.0, post_planar_angle=2.0,
        sharp_angle=30.0, sharp_weight=0.9, protect_factor=2.0, feature_radius=0.008,
        min_tris=200, max_tris=6000, shade="auto", shade_angle=30.0,
    ),
    # Ruestung: Schalen/Platten bewahren, offene Raender schuetzen, Remesh nur
    # wenn das Mesh danach immer noch nicht wasserdicht ist.
    "armor": dict(
        remesh="auto", voxel_res=220, fill_holes_sides=12,
        pre_smooth_iters=2,
        planar_angle=3.0, post_planar_angle=1.5,
        sharp_angle=35.0, sharp_weight=0.85, boundary_weight=0.9, protect_factor=1.5,
        min_tris=300, max_tris=8000, shade="auto", shade_angle=35.0,
    ),
}

NORM_SIZE = 2.0  # interne Normalisierung: laengste BBox-Kante


def build_profile(name, profile_file=None, overrides=()):
    prof = dict(BASE_PROFILE)
    prof.update(PROFILES[name])
    if profile_file:
        with open(profile_file, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        prof.update(data.get(name, data))
    for item in overrides:
        key, _, raw = item.partition("=")
        if key not in BASE_PROFILE:
            raise SystemExit(f"Unbekannter Profil-Schluessel: {key}")
        try:
            prof[key] = json.loads(raw)
        except json.JSONDecodeError:
            prof[key] = raw
    return prof


# =============================================================================
# 2) CLI
# =============================================================================
def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    ap = argparse.ArgumentParser(description="KI-Mesh Cleanup + Low-Poly + Groessenbudget")
    ap.add_argument("--input", required=True, help=".glb/.gltf/.obj/.fbx/.ply/.stl")
    ap.add_argument("--output", required=True, help="Ziel .glb")
    ap.add_argument("--profile", choices=sorted(PROFILES), default="humanoid")
    ap.add_argument("--target-kb", type=float, default=180.0)
    ap.add_argument("--profile-file", help="JSON mit Profil-Overrides")
    ap.add_argument("--set", action="append", default=[], metavar="KEY=VALUE",
                    help="einzelnen Profilwert ueberschreiben (JSON-Wert)")
    ap.add_argument("--texture", choices=["auto", "keep", "bake", "none"])
    ap.add_argument("--tex-size", type=int)
    ap.add_argument("--remesh", choices=["none", "voxel", "auto"])
    ap.add_argument("--draco", action="store_true", help="Draco-Kompression (Engine braucht Decoder!)")
    ap.add_argument("--height", type=float, help="Endgroesse (laengste Kante) in Metern")
    ap.add_argument("--report", help="Pfad fuer JSON-Report (Default: <output>.report.json)")
    ap.add_argument("--keep-temp", action="store_true")
    a = ap.parse_args(argv)
    overrides = list(a.set)
    for key, val in (("texture", a.texture), ("tex_size", a.tex_size), ("remesh", a.remesh)):
        if val is not None:
            overrides.append(f"{key}={json.dumps(val)}")
    if a.draco:
        overrides.append("draco=true")
    a.prof = build_profile(a.profile, a.profile_file, overrides)
    return a


def log(msg):
    print(f"[optimizer] {msg}", flush=True)


# =============================================================================
# 3) SZENE / IMPORT / EXPORT
# =============================================================================
def reset_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def import_any(path):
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


def select_only(objs, active=None):
    bpy.context.view_layer.update()
    for o in bpy.context.scene.objects:
        if o is not None and o not in objs:
            o.select_set(False)
    for o in objs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = active or (objs[0] if objs else None)


def join_meshes():
    """Alle Mesh-Objekte zu einem Objekt, Transformationen angewendet, Rest geloescht."""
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


def strip_mesh_data(obj):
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


def bbox(obj):
    xs = [v.co for v in obj.data.vertices]
    mn = Vector((min(c.x for c in xs), min(c.y for c in xs), min(c.z for c in xs)))
    mx = Vector((max(c.x for c in xs), max(c.y for c in xs), max(c.z for c in xs)))
    return mn, mx


def normalize(obj):
    """Mitte/Boden auf Ursprung, laengste Kante = NORM_SIZE. Gibt Rueckskalierung zurueck."""
    mn, mx = bbox(obj)
    size = max(mx - mn)
    center = (mn + mx) / 2
    obj.data.transform(Matrix.Scale(NORM_SIZE / size, 4) @ Matrix.Translation(-center))
    return size / NORM_SIZE


def origin_offset(obj, mode):
    mn, mx = bbox(obj)
    return Vector(((mn.x + mx.x) / 2, (mn.y + mx.y) / 2, mn.z if mode == "bottom" else (mn.z + mx.z) / 2))


def duplicate(obj, name):
    new = obj.copy()
    new.data = obj.data.copy()
    new.name = name
    bpy.context.scene.collection.objects.link(new)
    return new


def delete_obj(obj):
    me = obj.data
    bpy.data.objects.remove(obj, do_unlink=True)
    if me and me.users == 0:
        bpy.data.meshes.remove(me)


def apply_modifiers(obj):
    """Modifier ohne bpy.ops anwenden (robust im Background-Modus)."""
    dg = bpy.context.evaluated_depsgraph_get()
    me = bpy.data.meshes.new_from_object(obj.evaluated_get(dg), preserve_all_data_layers=True, depsgraph=dg)
    old = obj.data
    obj.modifiers.clear()
    obj.data = me
    if old.users == 0:
        bpy.data.meshes.remove(old)


_GLTF_PROPS = None


def export_glb(obj, path, prof, with_materials, scale=1.0):
    """Exportiert nur `obj` als GLB und gibt die Dateigroesse in Bytes zurueck."""
    global _GLTF_PROPS
    if _GLTF_PROPS is None:
        _GLTF_PROPS = {p.identifier for p in bpy.ops.export_scene.gltf.get_rna_type().properties}
    tmp = duplicate(obj, obj.name + "_exp")
    tmp.name = obj.name  # Duplikat bekommt ".001", unkritisch
    if scale != 1.0:
        tmp.data.transform(Matrix.Scale(scale, 4))
    has_uv = len(tmp.data.uv_layers) > 0
    kw = dict(
        filepath=path, export_format="GLB", use_selection=True, export_apply=True,
        export_yup=True, export_texcoords=with_materials and has_uv,
        export_normals=prof["export_normals"], export_tangents=False,
        export_materials="EXPORT" if with_materials else "NONE",
        export_vertex_color="NONE", export_colors=False, export_attributes=False,
        export_animations=False, export_skins=False, export_morph=False,
        export_cameras=False, export_lights=False, export_extras=False,
        export_image_format=prof["image_format"] if prof["image_format"] != "PNG" else "AUTO",
        export_image_quality=prof["image_quality"], export_jpeg_quality=prof["image_quality"],
        export_unused_images=False,
        export_draco_mesh_compression_enable=bool(prof["draco"]),
        export_draco_mesh_compression_level=6,
        export_draco_position_quantization=12,
        export_draco_normal_quantization=8,
        export_draco_texcoord_quantization=10,
    )
    kw = {k: v for k, v in kw.items() if k == "filepath" or k in _GLTF_PROPS}
    select_only([tmp])
    bpy.ops.export_scene.gltf(**kw)
    delete_obj(tmp)
    return os.path.getsize(path)


# =============================================================================
# 4) DIAGNOSE (Mesh-Health)
# =============================================================================
def islands(bm):
    """Liste von Face-Listen (verbunden ueber gemeinsame Kanten)."""
    bm.faces.ensure_lookup_table()
    seen = set()
    result = []
    for f in bm.faces:
        if f.index in seen:
            continue
        comp, q = [], deque([f])
        seen.add(f.index)
        while q:
            cur = q.popleft()
            comp.append(cur)
            for e in cur.edges:
                for nb in e.link_faces:
                    if nb.index not in seen:
                        seen.add(nb.index)
                        q.append(nb)
        result.append(comp)
    return result


def mesh_health(obj, merge_dist=2e-4):
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bm.faces.index_update()
    me = obj.data
    multi = boundary = wire = flipped = 0
    for e in bm.edges:
        n = len(e.link_faces)
        if n == 0:
            wire += 1
        elif n == 1:
            boundary += 1
        elif n > 2:
            multi += 1
        else:
            l1, l2 = e.link_loops
            if l1.vert == l2.vert:  # gleiche Laufrichtung => Normalen inkonsistent
                flipped += 1
    dupes = len(bmesh.ops.find_doubles(bm, verts=bm.verts, dist=merge_dist)["targetmap"])
    isl = islands(bm)
    imgs = {}
    for mat in me.materials:
        if mat and mat.node_tree:
            for n in mat.node_tree.nodes:
                if n.type == "TEX_IMAGE" and n.image:
                    imgs[n.image.name] = list(n.image.size)
    h = dict(
        verts=len(bm.verts), faces=len(bm.faces), tris=sum(len(f.verts) - 2 for f in bm.faces),
        non_manifold_edges=multi, boundary_edges=boundary, wire_edges=wire,
        loose_verts=sum(1 for v in bm.verts if not v.link_edges),
        flipped_edges=flipped, duplicate_verts=dupes,
        degenerate_faces=sum(1 for f in bm.faces if f.calc_area() < 1e-12),
        islands=len(isl), watertight=(multi == 0 and boundary == 0 and wire == 0),
        volume=round(abs(bm.calc_volume(signed=True)), 6),
        uv_layers=len(me.uv_layers), color_attributes=len(me.color_attributes),
        materials=len(me.materials), images=imgs,
    )
    bm.free()
    return h


# =============================================================================
# 5) CLEANUP (bmesh)
# =============================================================================
def _island_area(faces):
    return sum(f.calc_area() for f in faces)


def remove_internal_islands(bm, n_rays, stats):
    """Inseln, deren Flaechen von aussen nicht sichtbar sind (alle Strahlen treffen), loeschen."""
    isl = islands(bm)
    if len(isl) < 2:
        return
    tree = BVHTree.FromBMesh(bm)
    largest = max(isl, key=_island_area)
    eps = 1e-4
    doomed = []
    for comp in isl:
        if comp is largest:
            continue
        sample = comp[:: max(1, len(comp) // 24)][:24]
        occluded = 0
        for f in sample:
            n = f.normal
            if n.length < 0.5:
                continue
            t = n.orthogonal().normalized()
            b = n.cross(t)
            dirs = [n]
            for k in range(n_rays - 1):
                a = 2 * math.pi * k / (n_rays - 1)
                dirs.append((n + 0.9 * (math.cos(a) * t + math.sin(a) * b)).normalized())
            origin = f.calc_center_median() + n * eps
            if all(tree.ray_cast(origin, d, 10.0)[0] is not None for d in dirs):
                occluded += 1
        if sample and occluded / len(sample) >= 0.9:
            doomed.extend(comp)
    if doomed:
        bmesh.ops.delete(bm, geom=list(set(doomed)), context="FACES")
    stats["internal_faces_removed"] = len(set(doomed))


def cleanup(obj, prof):
    stats = {}
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    # 1) lose Elemente
    loose_e = [e for e in bm.edges if not e.link_faces]
    bmesh.ops.delete(bm, geom=loose_e, context="EDGES")
    loose_v = [v for v in bm.verts if not v.link_edges]
    bmesh.ops.delete(bm, geom=loose_v, context="VERTS")
    stats["loose_removed"] = len(loose_e) + len(loose_v)
    # 2) Doppelte Vertices (UV-Naht-Splits aus GLB!) zusammenfuehren
    n0 = len(bm.verts)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=prof["merge_dist"])
    stats["verts_merged"] = n0 - len(bm.verts)
    # 3) degenerierte Flaechen/Kanten
    bmesh.ops.dissolve_degenerate(bm, dist=prof["merge_dist"] * 0.5, edges=bm.edges)
    # 4) Kanten mit >2 Flaechen: kleinste Flaechen entfernen
    doomed = set()
    for e in bm.edges:
        if len(e.link_faces) > 2:
            fs = sorted(e.link_faces, key=lambda f: f.calc_area())
            doomed.update(fs[: len(fs) - 2])
    if doomed:
        bmesh.ops.delete(bm, geom=list(doomed), context="FACES")
    stats["nonmanifold_faces_removed"] = len(doomed)
    # 5) Floater / Mini-Inseln
    bm.faces.index_update()
    isl = islands(bm)
    total = sum(_island_area(c) for c in isl) or 1.0
    small = [f for c in isl if _island_area(c) / total < prof["min_island_area"] for f in c]
    if small:
        bmesh.ops.delete(bm, geom=small, context="FACES")
    stats["small_island_faces_removed"] = len(small)
    # 6) Normalen konsistent nach aussen
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    # 7) innere Schalen
    if prof["remove_internal"]:
        bm.faces.index_update()
        remove_internal_islands(bm, prof["internal_rays"], stats)
    # 8) Loecher schliessen
    if prof["fill_holes_sides"] > 0:
        bnd = [e for e in bm.edges if e.is_boundary]
        res = bmesh.ops.holes_fill(bm, edges=bnd, sides=prof["fill_holes_sides"])
        if res["faces"]:
            bmesh.ops.triangulate(bm, faces=res["faces"])
        stats["holes_filled"] = len(res["faces"])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    loose_v = [v for v in bm.verts if not v.link_faces]
    bmesh.ops.delete(bm, geom=loose_v, context="VERTS")
    if bm.calc_volume(signed=True) < 0:
        bmesh.ops.reverse_faces(bm, faces=bm.faces)
    bm.to_mesh(obj.data)
    bm.free()
    obj.data.validate()
    obj.data.update()
    return stats


# =============================================================================
# 6) VOXEL-REMESH mit Anti-Verklumpungs-Check
# =============================================================================
def voxel_remesh(obj, prof):
    vol0 = abs(_volume(obj))
    vs = NORM_SIZE / prof["voxel_res"]
    info = {}
    for attempt in range(3):
        test = duplicate(obj, "remesh_try")
        m = test.modifiers.new("remesh", "REMESH")
        m.mode = "VOXEL"
        m.voxel_size = vs
        m.adaptivity = 0.0
        apply_modifiers(test)
        vol1 = abs(_volume(test))
        growth = (vol1 - vol0) / vol0 if vol0 > 1e-9 else 0.0
        info = dict(voxel_size=round(vs, 5), volume_growth=round(growth, 4), attempts=attempt + 1)
        if growth <= prof["remesh_volume_tol"] or attempt == 2:
            break
        log(f"  Remesh: Volumen +{growth:.1%} (Teile verschmolzen?) -> feinere Voxel")
        delete_obj(test)
        vs *= 0.7
    mats = list(obj.data.materials)
    old = obj.data
    obj.data = test.data
    for mt in mats:
        if mt and mt.name not in obj.data.materials:
            obj.data.materials.append(mt)
    bpy.data.objects.remove(test, do_unlink=True)
    bpy.data.meshes.remove(old)
    return info


def _volume(obj):
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    v = bm.calc_volume(signed=True)
    bm.free()
    return v


# =============================================================================
# 7) SCHARFE KANTEN, VORGLAETTUNG, SCHUTZ-GEWICHTE
# =============================================================================
def sharp_vert_set(bm, angle_deg):
    lim = math.radians(angle_deg)
    sharp = set()
    for e in bm.edges:
        if e.is_manifold and e.calc_face_angle(0.0) > lim:
            sharp.add(e.verts[0].index)
            sharp.add(e.verts[1].index)
    return sharp


def pre_smooth(obj, prof):
    if prof["pre_smooth_iters"] <= 0:
        return
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bm.verts.index_update()
    bm.normal_update()
    sharp = sharp_vert_set(bm, prof["sharp_angle"])
    verts = [v for v in bm.verts if v.index not in sharp and not v.is_boundary]
    for _ in range(prof["pre_smooth_iters"]):
        bmesh.ops.smooth_vert(bm, verts=verts, factor=prof["pre_smooth_factor"],
                              use_axis_x=True, use_axis_y=True, use_axis_z=True)
    bm.to_mesh(obj.data)
    bm.free()
    obj.data.validate()


def feature_lines(obj, prof):
    """Scharfe Kanten auf einem entrauschten Proxy finden.

    KI-Meshes sind verrauscht: auf dem Rohmesh waeren tausende Mini-Kanten "scharf".
    Ein unbeschuetzt dezimierter Proxy (~6k Tris) glaettet das Rauschen weg, echte
    Features (Schneide, Plattenkante, Kinn) bleiben als scharfe Kanten uebrig.
    Rueckgabe: KDTree mit Punkten entlang dieser Feature-Linien.
    """
    from mathutils.kdtree import KDTree
    proxy = duplicate(obj, "feature_proxy")
    ratio = min(1.0, prof["feature_proxy_tris"] / max(1, tri_count(obj)))
    if ratio < 1.0:
        m = proxy.modifiers.new("dec", "DECIMATE")
        m.ratio = ratio
        apply_modifiers(proxy)
    bm = bmesh.new()
    bm.from_mesh(proxy.data)
    bm.normal_update()
    lim = math.radians(prof["sharp_angle"])
    step = prof["feature_radius"] * 0.5
    pts = []
    for e in bm.edges:
        if e.is_manifold and e.calc_face_angle(0.0) > lim:
            a, b = e.verts[0].co, e.verts[1].co
            n = max(1, int((b - a).length / step))
            pts += [a.lerp(b, k / n) for k in range(n + 1)]
    bm.free()
    delete_obj(proxy)
    kd = KDTree(max(1, len(pts)))
    for i, p in enumerate(pts):
        kd.insert(p, i)
    kd.balance()
    return kd, len(pts)


def build_protect_group(obj, prof):
    """Vertex-Gruppe 'protect' (1 = schuetzen). Decimate nutzt sie invertiert.

    Achtung: Gewicht 1.0 bedeutet im Decimate eine HARTE Sperre (Kante kollabiert nie).
    Deshalb alle Gewichte auf <= 0.95 klemmen = starker, aber weicher Schutz.
    """
    kd, n_pts = feature_lines(obj, prof)
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bm.verts.index_update()
    w = [0.0] * len(bm.verts)
    if n_pts:
        r = prof["feature_radius"]
        for v in bm.verts:
            if kd.find(v.co)[2] <= r:
                w[v.index] = prof["sharp_weight"]
    for v in bm.verts:
        if v.is_boundary:
            w[v.index] = max(w[v.index], prof["boundary_weight"])
    if prof["protect_regions"]:
        mn, mx = bbox(obj)
        for reg in prof["protect_regions"]:
            ax = "XYZ".index(reg["axis"].upper())
            lo = mn[ax] + (mx[ax] - mn[ax]) * reg["from"]
            hi = mn[ax] + (mx[ax] - mn[ax]) * reg["to"]
            for v in bm.verts:
                if lo <= v.co[ax] <= hi:
                    w[v.index] = max(w[v.index], reg["weight"])
    bm.free()
    obj.vertex_groups.clear()
    vg = obj.vertex_groups.new(name="protect")
    buckets = {}
    for i, wi in enumerate(w):
        wi = min(wi, 0.95)
        if wi > 0:
            buckets.setdefault(round(wi, 2), []).append(i)
    for wi, idx in buckets.items():
        vg.add(idx, wi, "REPLACE")
    return vg.name, sum(1 for x in w if x > 0)


def limited_dissolve(obj, angle_deg):
    if angle_deg <= 0:
        return
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bmesh.ops.dissolve_limit(bm, angle_limit=math.radians(angle_deg), use_dissolve_boundaries=False,
                             verts=bm.verts, edges=bm.edges, delimit={"SEAM", "SHARP", "MATERIAL", "UV"} if obj.data.uv_layers else {"SHARP", "MATERIAL"})
    bmesh.ops.triangulate(bm, faces=bm.faces, quad_method="BEAUTY", ngon_method="BEAUTY")
    bm.to_mesh(obj.data)
    bm.free()
    obj.data.validate()


# =============================================================================
# 8) REDUKTION + GROESSEN-SUCHE
# =============================================================================
def tri_count(obj):
    return sum(len(p.vertices) - 2 for p in obj.data.polygons)


def repair_small_defects(obj, prof, hole_sides=8):
    """Nach dem Decimate: Rest-Non-Manifold-Kanten entfernen, kleine Loecher schliessen."""
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=prof["merge_dist"] * 0.5)
    bmesh.ops.dissolve_degenerate(bm, dist=prof["merge_dist"] * 0.5, edges=bm.edges)
    doomed = set()
    for e in bm.edges:
        if len(e.link_faces) > 2:
            fs = sorted(e.link_faces, key=lambda f: f.calc_area())
            doomed.update(fs[: len(fs) - 2])
    if doomed:
        bmesh.ops.delete(bm, geom=list(doomed), context="FACES")
    bnd = [e for e in bm.edges if e.is_boundary]
    if bnd:
        res = bmesh.ops.holes_fill(bm, edges=bnd, sides=hole_sides)
        if res["faces"]:
            bmesh.ops.triangulate(bm, faces=res["faces"])
    loose = [v for v in bm.verts if not v.link_faces]
    bmesh.ops.delete(bm, geom=loose, context="VERTS")
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(obj.data)
    bm.free()
    obj.data.validate()


def post_fix(obj, prof):
    repair_small_defects(obj, prof)
    limited_dissolve(obj, prof["post_planar_angle"])
    repair_small_defects(obj, prof)


def apply_shading(obj, prof):
    me = obj.data
    flat = prof["shade"] == "flat"
    me.polygons.foreach_set("use_smooth", [not flat] * len(me.polygons))
    if prof["shade"] == "auto":
        if hasattr(me, "set_sharp_from_angle"):          # Blender >= 4.1
            me.set_sharp_from_angle(angle=math.radians(prof["shade_angle"]))
        elif hasattr(me, "use_auto_smooth"):             # aeltere Versionen
            me.use_auto_smooth = True
            me.auto_smooth_angle = math.radians(prof["shade_angle"])
    me.update()


def make_candidate(base, ratio, prof, group):
    obj = duplicate(base, "candidate")
    m = obj.modifiers.new("decimate", "DECIMATE")
    m.decimate_type = "COLLAPSE"
    m.ratio = ratio
    m.use_collapse_triangulate = True
    if group:
        m.vertex_group = group
        m.invert_vertex_group = True       # Gewicht 1 => hohe Kollaps-Kosten => bleibt
        m.vertex_group_factor = prof["protect_factor"]
    if prof["symmetry"]:
        m.use_symmetry = True
        m.symmetry_axis = prof["symmetry"]
    apply_modifiers(obj)
    obj.vertex_groups.clear()
    post_fix(obj, prof)
    apply_shading(obj, prof)
    return obj


def measure_geometry(obj, path, prof, uv_mode):
    """GLB-Groesse der reinen Geometrie (+UVs, falls spaeter texturiert), ohne Bilder."""
    if uv_mode == "none":
        return export_glb(obj, path, prof, with_materials=False)
    return export_glb(obj, path, dict(prof, image_format="NONE"), with_materials=True)


def search_ratio(base, prof, budget, tmpdir, uv_mode):
    """Sekanten-Suche auf dem Decimate-Ratio, bis die Geometrie-GLB knapp unter `budget` liegt.

    uv_mode: none | keep (UVs bleiben aus dem Original) | bake (neue Smart-UVs pro Kandidat,
    denn UV-Naehte splitten Vertices und kosten real 30-50 % mehr Bytes).
    """
    base_tris = tri_count(base)
    lo_r = min(1.0, prof["min_tris"] / base_tris)
    hi_r = min(1.0, prof["max_tris"] / base_tris)
    bpt = (14 if prof["draco"] else 40) + (0 if uv_mode == "none" else 12)  # Bytes/Tri-Startschaetzung
    r = max(lo_r, min(hi_r, budget / (bpt * base_tris)))
    best, best_size, hist = None, 0, []
    path = os.path.join(tmpdir, "probe.glb")

    def build(ratio):
        c = make_candidate(base, ratio, prof, "protect")
        if uv_mode == "bake":
            uv_unwrap(c)
        return c, measure_geometry(c, path, prof, uv_mode)

    for it in range(prof["max_iter"]):
        cand, size = build(r)
        tris = tri_count(cand)
        hist.append(dict(iter=it + 1, ratio=round(r, 5), tris=tris, kb=round(size / 1024, 1)))
        log(f"  iter {it + 1}: ratio={r:.4f} tris={tris} -> {size / 1024:.1f} KB (Budget {budget / 1024:.1f} KB)")
        if size <= budget and size > best_size:
            if best:
                delete_obj(best)
            best, best_size = cand, size
        else:
            delete_obj(cand)
        if size <= budget and (size >= budget * 0.93 or r >= hi_r):
            break                                   # nah genug am Budget oder max_tris erreicht
        if r <= lo_r and size > budget:
            break                                   # min_tris erreicht, kleiner geht nicht
        new_r = max(lo_r, min(hi_r, r * (budget * 0.97 / size)))
        if abs(new_r - r) / r < 0.01:
            break
        r = new_r
    if best is None:
        log("  WARNUNG: Budget mit min_tris nicht erreichbar, nehme Minimum.")
        best, best_size = build(lo_r)
    return best, best_size, hist


# =============================================================================
# 9) TEXTUR: keep | bake | none
# =============================================================================
def material_images(obj):
    out = []
    for mat in obj.data.materials:
        if mat and mat.node_tree:
            out += [n.image for n in mat.node_tree.nodes if n.type == "TEX_IMAGE" and n.image]
    return out


def strip_to_basecolor(obj):
    """Nur Base-Color-Textur behalten (Normal/ORM von Hunyuan kosten viel Platz)."""
    for mat in obj.data.materials:
        if not (mat and mat.node_tree):
            continue
        nt = mat.node_tree
        bsdf = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
        keep = set()
        if bsdf and bsdf.inputs["Base Color"].is_linked:
            src = bsdf.inputs["Base Color"].links[0].from_node
            if src.type == "TEX_IMAGE":
                keep.add(src.name)
        for n in list(nt.nodes):
            if n.type in ("TEX_IMAGE", "NORMAL_MAP", "SEPARATE_COLOR", "SEPRGB") and n.name not in keep:
                nt.nodes.remove(n)
        if bsdf:
            for name, val in (("Metallic", 0.0), ("Roughness", 0.8)):
                if not bsdf.inputs[name].is_linked:
                    bsdf.inputs[name].default_value = val


def remove_all_images(obj):
    for mat in obj.data.materials:
        if mat and mat.node_tree:
            for n in [n for n in mat.node_tree.nodes if n.type == "TEX_IMAGE"]:
                mat.node_tree.nodes.remove(n)


def resize_images(images, size, tmpdir):
    for img in images:
        if img.size[0] > size or img.size[1] > size:
            img.scale(size, size)
        p = os.path.join(tmpdir, f"{bpy.path.clean_name(img.name)}.png")
        img.filepath_raw = p
        img.file_format = "PNG"
        img.save()


def uv_unwrap(obj):
    me = obj.data
    while me.uv_layers:
        me.uv_layers.remove(me.uv_layers[0])
    me.uv_layers.new(name="UVMap")
    select_only([obj])
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.smart_project(angle_limit=math.radians(60), island_margin=0.02)
    bpy.ops.object.mode_set(mode="OBJECT")


def bake_basecolor(high, low, size, tmpdir):
    """Base-Color vom Original (high) auf das Low-Poly (low, hat bereits Smart-UVs) backen."""
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 1
    if not low.data.uv_layers:
        uv_unwrap(low)
    img = bpy.data.images.new("T_" + low.name, size, size, alpha=False)
    mat = bpy.data.materials.new("M_lowpoly")
    try:
        mat.use_nodes = True
    except AttributeError:
        pass
    nt = mat.node_tree
    bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = img
    nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    bsdf.inputs["Metallic"].default_value = 0.0
    bsdf.inputs["Roughness"].default_value = 0.8
    nt.nodes.active = tex
    low.data.materials.clear()
    low.data.materials.append(mat)
    high.hide_render = False
    select_only([high, low], active=low)
    bpy.ops.object.bake(type="DIFFUSE", pass_filter={"COLOR"}, use_selected_to_active=True,
                        cage_extrusion=0.02, max_ray_distance=0.1, margin=4, use_clear=True)
    p = os.path.join(tmpdir, img.name + ".png")
    img.filepath_raw = p
    img.file_format = "PNG"
    img.save()
    return img


# =============================================================================
# 10) MAIN
# =============================================================================
def main():
    t0 = time.time()
    a = parse_args()
    prof = a.prof
    target = a.target_kb * 1024
    tmpdir = tempfile.mkdtemp(prefix="hy3d_opt_")
    report = dict(input=os.path.abspath(a.input), output=os.path.abspath(a.output),
                  profile=a.profile, target_kb=a.target_kb, settings=prof,
                  blender=bpy.app.version_string)

    # --- Stufe 1: Import -------------------------------------------------------
    reset_scene()
    import_any(a.input)
    obj = join_meshes()
    report["input_kb"] = round(os.path.getsize(a.input) / 1024, 1)
    rescale = normalize(obj)
    if a.height:
        rescale = a.height / NORM_SIZE
    had_images = bool(material_images(obj))
    report["before"] = mesh_health(obj, prof["merge_dist"])
    log(f"Import: {report['before']['tris']} Tris, {report['before']['islands']} Inseln, "
        f"{report['before']['non_manifold_edges']} non-manifold, {report['before']['duplicate_verts']} Duplikate")

    tex_mode = prof["texture"]
    remesh = prof["remesh"]
    high = None
    if tex_mode == "auto":
        # Bake ist der robuste Default: Collapse-Decimate verzerrt Original-UVs an Naehten.
        tex_mode = "bake" if had_images else "none"
    if tex_mode in ("keep", "bake") and not had_images:
        tex_mode = "none"
    if tex_mode in ("keep", "bake"):  # Bake-Quelle sichern (wird auch noetig, falls Remesh UVs zerstoert)
        high = duplicate(obj, "highpoly_bake_source")

    # --- Stufe 2: Cleanup ------------------------------------------------------
    strip_mesh_data(obj)
    report["cleanup"] = cleanup(obj, prof)
    health = mesh_health(obj, prof["merge_dist"])
    report["after_cleanup"] = health
    log(f"Cleanup: {report['cleanup']}")

    # --- Stufe 3: Remesh (optional) -------------------------------------------
    if remesh == "auto":
        bad = health["non_manifold_edges"] + health["boundary_edges"]
        remesh = "voxel" if bad > 0.002 * max(1, health["faces"]) else "none"
    if remesh == "voxel":
        log("Voxel-Remesh ...")
        report["remesh"] = voxel_remesh(obj, prof)
        if tex_mode == "keep":  # UVs sind nach Remesh weg -> Bake noetig
            tex_mode = "bake"
        report["after_remesh"] = dict(tris=tri_count(obj))
    if tex_mode != "bake" and high is not None:
        delete_obj(high)
        high = None
    report["texture_mode"] = tex_mode
    report["remesh_used"] = remesh

    # --- Stufe 4: Vorbereitung der Reduktion ----------------------------------
    off = Matrix.Translation(-origin_offset(obj, prof["origin"]))
    for o in (obj, high):
        if o is not None:
            o.data.transform(off)
    pre_smooth(obj, prof)
    limited_dissolve(obj, prof["planar_angle"])
    group, n_prot = build_protect_group(obj, prof)
    report["protected_verts"] = n_prot
    log(f"Reduktionsbasis: {tri_count(obj)} Tris, {n_prot} geschuetzte Vertices")

    if tex_mode == "keep":
        strip_to_basecolor(obj)
        imgs = material_images(obj)
    elif tex_mode == "none":
        remove_all_images(obj)
        imgs = []

    # --- Stufe 5: Groessen-Schleife -------------------------------------------
    # Budget = Ziel - Textur-Reserve. Die Reserve startet als Schaetzung und wird nach
    # jedem Durchlauf durch den GEMESSENEN Bildanteil ersetzt.
    tex_size = prof["tex_size"]
    tex_reserve = int(tex_size * tex_size * 0.3) + 2048 if tex_mode != "none" else 0  # ~JPEG q80
    final, final_size, history = None, 0, []
    for outer in range(4):
        geo_budget = max(8 * 1024, target - tex_reserve - 1024)
        log(f"Durchlauf {outer + 1}: Geometrie-Budget {geo_budget / 1024:.1f} KB, Textur {tex_size}px")
        cand, geo_size, hist = search_ratio(obj, prof, geo_budget, tmpdir, tex_mode)
        history.append(dict(tex_size=tex_size, geo_kb=round(geo_size / 1024, 1), iterations=hist))
        if tex_mode == "keep":
            resize_images(imgs, tex_size, tmpdir)
        elif tex_mode == "bake":
            log("  Bake Base-Color ...")
            bake_basecolor(high, cand, tex_size, tmpdir)
        size = export_glb(cand, a.output, prof, with_materials=(tex_mode != "none"), scale=rescale)
        img_bytes = max(0, size - geo_size)
        log(f"  Export: {size / 1024:.1f} KB (davon Bild ~{img_bytes / 1024:.1f} KB)")
        if final:
            delete_obj(final)
        final, final_size = cand, size
        if size <= target:
            break
        if tex_mode != "none" and tex_size > prof["tex_min_size"] and img_bytes > 0.25 * size:
            tex_size //= 2                          # Bild dominiert -> Aufloesung halbieren
            tex_reserve = img_bytes // 4 + 1024
        else:
            tex_reserve = img_bytes + (size - target) + 1024   # Geometrie muss schrumpfen

    # --- Stufe 6: Report -------------------------------------------------------
    report["final"] = mesh_health(final, prof["merge_dist"] * 0.5)
    report["final"]["file_kb"] = round(final_size / 1024, 1)
    report["final"]["under_target"] = final_size <= target
    report["final"]["texture_px"] = tex_size if tex_mode != "none" else 0
    report["size_search"] = history
    report["seconds"] = round(time.time() - t0, 1)
    rpath = a.report or os.path.splitext(a.output)[0] + ".report.json"
    with open(rpath, "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=2, ensure_ascii=False)
    print_summary(report)
    if not a.keep_temp:
        import shutil
        shutil.rmtree(tmpdir, ignore_errors=True)


def print_summary(r):
    keys = ["tris", "verts", "islands", "non_manifold_edges", "boundary_edges",
            "flipped_edges", "duplicate_verts", "loose_verts", "watertight"]
    b, c, f = r["before"], r["after_cleanup"], r["final"]
    print("\n" + "=" * 66)
    print(f" {os.path.basename(r['input'])}  ->  {os.path.basename(r['output'])}   [{r['profile']}]")
    print("-" * 66)
    print(f" {'Metrik':<22}{'vorher':>14}{'nach Cleanup':>15}{'final':>14}")
    for k in keys:
        print(f" {k:<22}{str(b[k]):>14}{str(c[k]):>15}{str(f[k]):>14}")
    print("-" * 66)
    print(f" Datei: {r['input_kb']} KB -> {f['file_kb']} KB  (Ziel {r['target_kb']} KB, "
          f"{'OK' if f['under_target'] else 'UEBER ZIEL'})")
    print(f" Textur: {r['texture_mode']} {f['texture_px']}px | Remesh: {r['remesh_used']} | {r['seconds']} s")
    print("=" * 66 + "\n")


if __name__ == "__main__":
    main()
