"""Hauptpipeline: Import -> Cleanup -> Remesh -> Reduktion -> Textur -> Export."""
import os
import shutil
import tempfile
import time

import bpy
from mathutils import Matrix

from . import cli, scene_io, util
from .config import NORM_SIZE
from .cleanup import clean_bake_source, cleanup
from .export import export_fbx, export_glb
from .features import build_protect_group, limited_dissolve, pre_smooth
from .health import mesh_health
from .lod import build_lods
from .reduce import search_ratio, tri_count
from .remesh import voxel_remesh_scoped
from .report import print_summary, write_report
from .preview import render_preview
from . import texture
from .texture import (bake_basecolor, bake_normal, bake_vertex_colors,
                      material_images, remove_all_images, resize_images,
                      strip_to_basecolor)


def _load_input(a):
    """Szene zuruecksetzen, importieren, joinen, normalisieren. Gibt (obj, rescale, had_images)."""
    scene_io.reset_scene()
    scene_io.import_any(a.input)
    obj = scene_io.join_meshes()
    rescale = scene_io.normalize(obj)
    if a.height:
        rescale = a.height / NORM_SIZE
    had_images = bool(material_images(obj))
    return obj, rescale, had_images


def _decide_texture(prof, had_images):
    """Texturmodus aufloesen: auto -> bake (wenn Bilder) sonst none; ohne Bilder none."""
    tex_mode = prof["texture"]
    if tex_mode == "auto":
        tex_mode = "bake" if had_images else "none"
    if tex_mode in ("keep", "bake", "vertex") and not had_images:
        tex_mode = "none"
    return tex_mode


def _decide_remesh(remesh, health):
    """Remesh aufloesen: auto -> voxel, wenn viele nicht-manifold/Rand-Kanten."""
    if remesh == "auto":
        bad = health["non_manifold_edges"] + health["boundary_edges"]
        remesh = "voxel" if bad > 0.002 * max(1, health["faces"]) else "none"
    return remesh


def _prepare_reduction(obj, high, prof):
    """Ursprung setzen, Vorglaettung, Planar-Dissolve, Schutz-Gruppe. Gibt (name, n)."""
    off = Matrix.Translation(-scene_io.origin_offset(obj, prof["origin"]))
    for o in (obj, high):
        if o is not None:
            o.data.transform(off)
    pre_smooth(obj, prof)
    limited_dissolve(obj, prof["planar_angle"])
    return build_protect_group(obj, prof)


def _apply_texture_mode(obj, tex_mode, prof):
    """keep: nur Base-Color behalten; none: alle Bilder weg."""
    if tex_mode == "keep":
        strip_to_basecolor(obj)
        return material_images(obj)
    if tex_mode == "none":
        remove_all_images(obj)
    return []


def _size_loop(obj, high, prof, tex_mode, target, tmpdir, out_path, rescale,
               bake_normal_map=False, normal_size=128):
    """Aeussere Schleife: Geometrie-Budget suchen, Textur anwenden, exportieren."""
    tex_size = prof["tex_size"]
    use_texture = tex_mode not in ("none", "vertex")
    tex_reserve = int(tex_size * tex_size * 0.3) + 2048 if use_texture else 0
    final, final_size, history = None, 0, []
    for outer in range(4):
        geo_budget = max(8 * 1024, target - tex_reserve - 1024)
        uv_mode = tex_mode if tex_mode in ("keep", "bake") else "none"
        util.log(f"Durchlauf {outer + 1}: Geometrie-Budget {geo_budget / 1024:.1f} KB, "
                 f"Textur {tex_size}px" if use_texture else
                 f"Durchlauf {outer + 1}: Geometrie-Budget {geo_budget / 1024:.1f} KB")
        cand, geo_size, hist = search_ratio(obj, prof, geo_budget, tmpdir, uv_mode,
                                            tex_size=tex_size)
        history.append(dict(tex_size=tex_size, geo_kb=round(geo_size / 1024, 1), iterations=hist))
        if tex_mode == "keep":
            resize_images(imgs_ref[0], tex_size, tmpdir)
        elif tex_mode == "bake":
            util.log("  Bake Base-Color ...")
            bake_basecolor(high, cand, tex_size, tmpdir, prof)
        elif tex_mode == "vertex":
            util.log("  Bake Vertex-Colors ...")
            bake_vertex_colors(high, cand, tmpdir, prof)
        if bake_normal_map and tex_mode == "bake" and high is not None:
            util.log(f"  Bake Normal-Map {normal_size}px ...")
            bake_normal(high, cand, normal_size, tmpdir, prof)
        size = export_glb(cand, out_path, prof, with_materials=use_texture, scale=rescale,
                          vertex_colors=(tex_mode == "vertex"))
        img_bytes = max(0, size - geo_size)
        util.log(f"  Export: {size / 1024:.1f} KB (davon Bild ~{img_bytes / 1024:.1f} KB)")
        if final:
            scene_io.delete_obj(final)
        final, final_size = cand, size
        if size <= target:
            break
        if use_texture and tex_size > prof["tex_min_size"] and img_bytes > 0.25 * size:
            tex_size //= 2
            tex_reserve = img_bytes // 4 + 1024
        else:
            tex_reserve = img_bytes + (size - target) + 1024
    return final, final_size, history, tex_size


# Bilder fuer "keep" im Modul gehalten (vom Aufrufer gesetzt).
imgs_ref = [None]


def main() -> None:
    """Vollstaendige Pipeline fuer eine Datei."""
    t0 = time.time()
    a = cli.parse_args(util.script_args())
    prof = a.prof
    target = a.target_kb * 1024
    tmpdir = tempfile.mkdtemp(prefix="meshopt_")
    report = dict(input=os.path.abspath(a.input), output=os.path.abspath(a.output),
                  profile=a.profile, target_kb=a.target_kb, settings=prof,
                  blender=bpy.app.version_string)

    # --- Stufe 1: Import ---
    obj, rescale, had_images = _load_input(a)
    report["input_kb"] = round(os.path.getsize(a.input) / 1024, 1)
    report["before"] = mesh_health(obj, prof["merge_dist"])
    util.log(f"Import: {report['before']['tris']} Tris, {report['before']['islands']} Inseln, "
             f"{report['before']['non_manifold_edges']} non-manifold, "
             f"{report['before']['duplicate_verts']} Duplikate")

    # --- Texturmodus + Bake-Quelle ---
    tex_mode = _decide_texture(prof, had_images)
    high = None
    if tex_mode in ("keep", "bake", "vertex"):
        high = scene_io.duplicate(obj, "highpoly_bake_source")
        if prof.get("clean_bake_source"):
            report["bake_source_cleanup"] = clean_bake_source(high, prof)
            util.log(f"Bake-Quelle bereinigt: {report['bake_source_cleanup']}")

    # --- Stufe 2: Cleanup ---
    scene_io.strip_mesh_data(obj)
    report["cleanup"] = cleanup(obj, prof)
    health = mesh_health(obj, prof["merge_dist"])
    report["after_cleanup"] = health
    util.log(f"Cleanup: {report['cleanup']}")

    # --- Stufe 3: Remesh (optional) ---
    remesh = _decide_remesh(prof["remesh"], health)
    if remesh == "voxel":
        util.log("Voxel-Remesh ...")
        report["remesh"] = voxel_remesh_scoped(obj, prof)
        if tex_mode == "keep":  # UVs sind nach Remesh weg -> Bake noetig
            tex_mode = "bake"
        report["after_remesh"] = dict(tris=tri_count(obj))
    if tex_mode not in ("bake", "vertex") and high is not None:
        scene_io.delete_obj(high)
        high = None
    report["texture_mode"] = tex_mode
    report["remesh_used"] = remesh

    # --- Stufe 4: Reduktionsbasis ---
    group, n_prot = _prepare_reduction(obj, high, prof)
    report["protected_verts"] = n_prot
    util.log(f"Reduktionsbasis: {tri_count(obj)} Tris, {n_prot} geschuetzte Vertices")
    imgs_ref[0] = _apply_texture_mode(obj, tex_mode, prof)

    # --- Stufe 5: Groessen-Schleife ---
    final, final_size, history, tex_size = _size_loop(
        obj, high, prof, tex_mode, target, tmpdir, a.output, rescale,
        bake_normal_map=a.normal_map, normal_size=a.normal_size)
    report["normal_map_px"] = a.normal_size if (a.normal_map and tex_mode == "bake") else 0

    # --- Stufe 5b: E2 LOD-Kette (optional, aus derselben Reduktionsbasis) ---
    if a.lods >= 2:
        util.log(f"LOD-Kette: {a.lods} Stufen ...")
        report["lods"] = build_lods(
            obj, prof, a.output, a.lods, target, tmpdir, tex_mode, rescale,
            high=high, tex_size=tex_size)

    # --- Stufe 5c: E6 FBX-Ausgabe (optional) ---
    if a.fbx:
        fbx_path = os.path.splitext(a.output)[0] + ".fbx"
        export_fbx(final, fbx_path, prof, scale=rescale, with_materials=(tex_mode != "none"))
        report["fbx"] = os.path.abspath(fbx_path)
        util.log(f"FBX: {os.path.basename(fbx_path)} "
                 f"({os.path.getsize(fbx_path) / 1024:.1f} KB)")

    # --- Stufe 6: Report ---
    if a.preview:
        util.log("Vorschau rendern ...")
        report["preview"] = render_preview(
            final, a.output, size=a.preview_size, engine=a.preview_engine)
    report["final"] = mesh_health(final, prof["merge_dist"] * 0.5)
    report["final"]["file_kb"] = round(final_size / 1024, 1)
    report["final"]["under_target"] = final_size <= target
    report["final"]["texture_px"] = tex_size if tex_mode not in ("none", "vertex") else 0
    report["final"]["vertex_colors"] = tex_mode == "vertex"
    report["size_search"] = history
    if texture.LAST_STATS:
        report["bake_stats"] = dict(texture.LAST_STATS)
    report["seconds"] = round(time.time() - t0, 1)
    rpath = a.report or os.path.splitext(a.output)[0] + ".report.json"
    write_report(report, rpath)
    print_summary(report)
    if not a.keep_temp:
        shutil.rmtree(tmpdir, ignore_errors=True)
