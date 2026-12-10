"""Reduktion: gewichteter Collapse-Decimate mit Reparatur und Shading."""
import math
import os

import bmesh

from . import rundung, scene_io
from .cleanup import remove_loose
from .export import export_glb
from .features import limited_dissolve
from .texture import uv_unwrap
from .util import log


def tri_count(obj) -> int:
    """Dreieckszahl eines Objekts."""
    return sum(len(p.vertices) - 2 for p in obj.data.polygons)


def repair_small_defects(obj, prof: dict, hole_sides: int = 8) -> None:
    """Nach dem Decimate: Rest-Non-Manifold-Kanten weg, kleine Loecher schliessen."""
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
    remove_loose(bm)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(obj.data)
    bm.free()
    obj.data.validate()


def post_fix(obj, prof: dict) -> None:
    """Reparatur -> Planar-Dissolve -> Reparatur."""
    repair_small_defects(obj, prof)
    limited_dissolve(obj, prof["post_planar_angle"])
    repair_small_defects(obj, prof)


def apply_shading(obj, prof: dict) -> None:
    """Shading setzen: flat -> hart, sonst smooth (bei auto nach Winkel scharf)."""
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


def make_candidate(base, ratio: float, prof: dict, group: str):
    """Decimate-Kandidat bauen: gewichteter Collapse + Reparatur + Shading."""
    obj = scene_io.duplicate(base, "candidate")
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
    scene_io.apply_modifiers(obj)
    obj.vertex_groups.clear()
    post_fix(obj, prof)
    rundung.post_smooth(obj, base, prof)      # Block 7: optional, Default aus
    apply_shading(obj, prof)
    rundung.apply_normal_mode(obj, prof)      # Block 7: optional, Default aus
    return obj


def measure_geometry(obj, path: str, prof: dict, uv_mode: str,
                     vertex_colors: bool = False) -> int:
    """GLB-Groesse der reinen Geometrie (+UVs, falls spaeter texturiert), ohne Bilder."""
    if vertex_colors:
        return export_glb(obj, path, prof, with_materials=False, vertex_colors=True)
    if uv_mode == "none":
        return export_glb(obj, path, prof, with_materials=False)
    return export_glb(obj, path, dict(prof, image_format="NONE"), with_materials=True)


def _uv_unwrap():
    """uv_unwrap aus texture (jetzt immer vorhanden)."""
    return uv_unwrap


def search_ratio(base, prof: dict, budget: int, tmpdir: str, uv_mode: str,
                 post=None, vertex_colors: bool = False, tex_size: int | None = None):
    """Sekanten-Suche auf dem Decimate-Ratio, bis die Geometrie-GLB knapp unter `budget`.

    uv_mode: none | keep (UVs bleiben aus dem Original) | bake (neue Smart-UVs pro
    Kandidat, denn UV-Naehte splitten Vertices und kosten real 30-50 % mehr Bytes).
    post: optionaler Callback(cand) vor dem Messen (z.B. Vertex-Farben backen).
    vertex_colors: Geometrie mit Vertex-Farben messen/exportieren.
    tex_size: Zieltextur in px -> UV-Padding in Pixeln (uv_padding_px) statt fest 0.02.
    Rueckgabe: (bestes Objekt, Groesse in Bytes, Historie).
    """
    base_tris = tri_count(base)
    lo_r = min(1.0, prof["min_tris"] / base_tris)
    hi_r = min(1.0, prof["max_tris"] / base_tris)
    bpt = (14 if prof["draco"] else 40) + (0 if uv_mode == "none" else 12)
    if vertex_colors:
        bpt += 16        # Vertex-Farben kosten real zusaetzliche Bytes pro Dreieck
    r = max(lo_r, min(hi_r, budget / (bpt * base_tris)))
    best, best_size, hist = None, 0, []
    path = os.path.join(tmpdir, "probe.glb")
    uv_unwrap = _uv_unwrap()

    def build(ratio):
        c = make_candidate(base, ratio, prof, "protect")
        if uv_mode == "bake" and uv_unwrap is not None:
            uv_unwrap(c, prof, tex_size)
        if post is not None:
            post(c)
        return c, measure_geometry(c, path, prof, uv_mode, vertex_colors)

    for it in range(prof["max_iter"]):
        cand, size = build(r)
        tris = tri_count(cand)
        hist.append(dict(iter=it + 1, ratio=round(r, 5), tris=tris, kb=round(size / 1024, 1)))
        log(f"  iter {it + 1}: ratio={r:.4f} tris={tris} -> {size / 1024:.1f} KB "
            f"(Budget {budget / 1024:.1f} KB)")
        if size <= budget and size > best_size:
            if best:
                scene_io.delete_obj(best)
            best, best_size = cand, size
        else:
            scene_io.delete_obj(cand)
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
