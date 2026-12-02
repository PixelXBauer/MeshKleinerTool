"""Robustes Selected-to-Active-Baking fuer kleine, duenne und benachbarte Teile.

Warum das alte Baking bei Ruestung "Pixelschnee" erzeugt
---------------------------------------------------------
Alt: cage_extrusion=0.02, max_ray_distance=0.1 -- fest, in normierten Einheiten
(laengste Asset-Kante = 2.0). Bei einem 1.80-m-Humanoiden heisst das: jeder
Strahl startet 1.8 cm ueber der Low-Poly-Flaeche und sucht bis 9 cm weit.

* Liegt eine Platte 0.5-1.5 cm ueber der Haut, startet der Strahl der Haut
  bereits IN oder UEBER der Platte -> er trifft die Platten-Innenseite. Ob Haut
  oder Platte getroffen wird, kippt von Texel zu Texel -> Schnee.
* Ohne Cage-Objekt wird entlang der GETEILTEN Shading-Normalen extrudiert. Ruestung
  hat viele harte Kanten (shade_angle 30-35 Grad): an jeder harten Kante klafft der
  Cage auf -> Spalt mit Fehltreffern bzw. Doppeltreffern.
* Kleine Teile, deren Low-Poly nach dem Decimate staerker als 1.8 cm von der
  Oberflaeche abweicht (relativ zu ihrer Groesse viel), werden gar nicht oder auf
  der Rueckseite getroffen; Fehltreffer schreibt Cycles schwarz.

Neu
---
1) Explode: jede Low-Insel wird mit "ihren" High-Teilen (Zuordnung per naechster
   Flaeche) weit weg verschoben. Beim Bake sieht jede Insel nur noch ihr eigenes
   Original -- Koerper und Platte koennen sich nicht mehr gegenseitig treffen.
   Danach exakt zurueckgesetzt (Koordinaten-Kopie, kein Rundungsfehler).
2) Adaptiver Cage: eigenes Cage-Objekt, Extrusion PRO VERTEX entlang der GEMITTELTEN
   Normalen (kein Aufklaffen an harten Kanten):
     - Grundwert relativ zur Inselgroesse (nicht zur Asset-Groesse),
     - mindestens so weit, dass die High-Flaeche sicher unter dem Cage liegt,
     - hoechstens bis zur Haelfte des Abstands zur NAECHSTEN Flaeche darueber,
     - leicht geglaettet, damit der Cage nicht faltet.
   max_ray_distance wird daraus abgeleitet statt fest 0.1.
"""
from collections import Counter

import bmesh
import bpy
import numpy as np
from mathutils.bvhtree import BVHTree

from . import scene_io
from .config import NORM_SIZE
from .health import island_diag, island_verts, islands
from .pixfill import SENTINEL, fill_bake
from .util import log

_BAKE_PROPS = None


def _bake_kw(kw: dict) -> dict:
    """Bake-Parameter auf die in dieser Blender-Version vorhandenen Namen filtern."""
    global _BAKE_PROPS
    if _BAKE_PROPS is None:
        _BAKE_PROPS = {p.identifier for p in bpy.ops.object.bake.get_rna_type().properties}
    return {k: v for k, v in kw.items() if k in _BAKE_PROPS}


def _co_get(me) -> np.ndarray:
    arr = np.empty(len(me.vertices) * 3, np.float32)
    me.vertices.foreach_get("co", arr)
    return arr.reshape(-1, 3)


def _co_set(me, arr: np.ndarray) -> None:
    me.vertices.foreach_set("co", np.ascontiguousarray(arr, np.float32).ravel())
    me.update()


# -----------------------------------------------------------------------------
# 1) Explode
# -----------------------------------------------------------------------------
def explode(low, high, spacing: float = 4.0 * NORM_SIZE):
    """Low-Inseln und zugeordnete High-Teile auseinanderziehen.

    Rueckgabe: (restore-Funktion oder None, Anzahl Teile).
    Ein High-Teil (zusammenhaengende Flaechen) geht komplett an die Low-Insel,
    der die Mehrheit seiner Stichproben-Vertices am naechsten liegt.
    """
    bm = bmesh.new()
    bm.from_mesh(low.data)
    bm.verts.index_update()
    bm.faces.index_update()
    isl = islands(bm)
    if len(isl) < 2:
        bm.free()
        return None, 1
    face_isl = np.zeros(len(bm.faces), np.int32)
    vert_isl = np.zeros(len(bm.verts), np.int32)
    for k, comp in enumerate(isl):
        for f in comp:
            face_isl[f.index] = k
            for v in f.verts:
                vert_isl[v.index] = k
    tree = BVHTree.FromBMesh(bm)

    bh = bmesh.new()
    bh.from_mesh(high.data)
    bh.verts.index_update()
    bh.faces.index_update()
    hv_isl = np.zeros(len(bh.verts), np.int32)
    for comp in islands(bh):
        verts = island_verts(comp)
        votes = Counter()
        for v in verts[:: max(1, len(verts) // 48)]:
            hit = tree.find_nearest(v.co)
            if hit[2] is not None:
                votes[int(face_isl[hit[2]])] += 1
        k = votes.most_common(1)[0][0] if votes else 0
        for v in verts:
            hv_isl[v.index] = k
    bh.free()
    bm.free()

    offs = np.array([((k % 8) * spacing, (k // 8) * spacing, 0.0) for k in range(len(isl))],
                    np.float32)
    lo0, hi0 = _co_get(low.data), _co_get(high.data)
    _co_set(low.data, lo0 + offs[vert_isl])
    _co_set(high.data, hi0 + offs[hv_isl])

    def restore():
        _co_set(low.data, lo0)
        _co_set(high.data, hi0)

    return restore, len(isl)


# -----------------------------------------------------------------------------
# 2) Adaptiver Cage
# -----------------------------------------------------------------------------
def build_cage(low, high, prof: dict):
    """Cage-Objekt (gleiche Topologie wie low) mit Extrusion pro Vertex.

    Rueckgabe: (cage_obj, max_ray_distance, stats).
    """
    rel = prof.get("bake_cage_rel", 0.008)
    e_min = prof.get("bake_cage_min", 0.0005)
    e_max = prof.get("bake_cage_max", 0.03)
    tiny = 1e-5

    bh = bmesh.new()
    bh.from_mesh(high.data)
    tree_h = BVHTree.FromBMesh(bh)

    bm = bmesh.new()
    bm.from_mesh(low.data)
    bm.normal_update()                     # Vertex-Normale = gemittelt, ignoriert harte Kanten
    bm.verts.index_update()
    bm.faces.index_update()
    n = len(bm.verts)

    base = np.full(n, e_max, np.float64)
    for comp in islands(bm):
        b = min(e_max, max(e_min, rel * island_diag(comp)))
        for v in island_verts(comp):
            base[v.index] = b

    need = np.zeros(n)        # High liegt AUSSERHALB des Low -> Cage muss darueber
    inner = np.zeros(n)       # High liegt INNERHALB des Low  -> Strahl muss so weit hinein
    cap = np.full(n, np.inf)  # naechste fremde Flaeche ueber dem Treffer
    look = max(4.0 * e_max, 0.2)
    for v in bm.verts:
        nv = v.normal
        if nv.length < 0.5:
            continue
        loc, _nrm, _idx, _d = tree_h.find_nearest(v.co)
        if loc is None:
            continue
        s = (loc - v.co).dot(nv)
        i = v.index
        if s > 0:
            # an schraegen Stellen liegt die Flaeche ENTLANG der Normalen weiter weg
            # als der naechste Punkt -> den Strahl-Abstand nehmen (begrenzt, falls der
            # Strahl an der eigenen Flaeche vorbei auf etwas Fremdes trifft)
            h1 = tree_h.ray_cast(v.co, nv, look)
            if h1[0] is not None and h1[3] <= 3.0 * s + base[i]:
                s = max(s, h1[3])
        need[i] = max(0.0, s)
        inner[i] = max(0.0, -s)
        start = need[i] * 1.05 + tiny
        hit = tree_h.ray_cast(v.co + nv * start, nv, look)
        if hit[0] is not None:
            gap = start + hit[3]
            cap[i] = need[i] + 0.5 * (gap - need[i])

    floor = need * 1.02 + tiny
    e = np.maximum(base, need * 1.2 + tiny)
    e = np.maximum(np.minimum(e, cap), floor)
    nbrs = [[ed.other_vert(v).index for ed in v.link_edges] for v in bm.verts]
    for _ in range(2):
        avg = np.array([e[nb].mean() if nb else e[i] for i, nb in enumerate(nbrs)])
        e = np.maximum(np.minimum(0.5 * e + 0.5 * avg, cap), floor)

    for v in bm.verts:
        if v.normal.length >= 0.5:
            v.co = v.co + v.normal * float(e[v.index])
    cage = scene_io.duplicate(low, low.name + "_cage")
    bm.to_mesh(cage.data)
    bm.free()
    bh.free()
    cage.hide_render = True
    max_ray = float(np.max(e + inner)) * 1.25 + 1e-4 if n else 0.1
    stats = dict(cage_min=round(float(e.min()), 5) if n else 0.0,
                 cage_max=round(float(e.max()), 5) if n else 0.0,
                 cage_capped=int(np.sum(cap < base)),   # Vertices, bei denen ein Nachbar begrenzt
                 max_ray=round(max_ray, 5))
    return cage, max_ray, stats


# -----------------------------------------------------------------------------
# 3) Bake-Ausfuehrung
# -----------------------------------------------------------------------------
def setup_cycles(prof: dict) -> None:
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = max(1, int(prof.get("bake_samples", 1)))


def run_bake(high, low, prof: dict, bake_type: str, **extra) -> dict:
    """Selected-to-Active mit optional Explode + adaptivem Cage. Gibt Statistik zurueck."""
    setup_cycles(prof)
    restore, cage, stats = None, None, {}
    try:
        if prof.get("bake_explode"):
            restore, parts = explode(low, high)
            stats["bake_parts"] = parts
        kw = dict(type=bake_type, use_selected_to_active=True)
        if prof.get("bake_cage") == "adaptive":
            cage, max_ray, cst = build_cage(low, high, prof)
            stats.update(cst)
            kw.update(use_cage=True, cage_object=cage.name, cage_extrusion=0.0,
                      max_ray_distance=max_ray)
        else:
            kw.update(use_cage=False, cage_extrusion=prof.get("bake_extrusion", 0.02),
                      max_ray_distance=prof.get("bake_ray_dist", 0.1))
        kw.update(extra)
        high.hide_render = False
        scene_io.select_only([high, low], active=low)
        bpy.ops.object.bake(**_bake_kw(kw))
    finally:
        if restore is not None:
            restore()
        if cage is not None:
            scene_io.delete_obj(cage)
    return stats


def new_bake_image(name: str, size: int, prof: dict, non_color: bool = False):
    """Bake-Ziel in (Supersample-)Aufloesung; bei bake_fill mit Sentinel vorgefuellt."""
    ss = max(1, int(prof.get("bake_supersample", 1)))
    img = bpy.data.images.new(name, size * ss, size * ss, alpha=False)
    if non_color:
        img.colorspace_settings.name = "Non-Color"
    if prof.get("bake_fill") == "dilate":
        px = np.empty((size * ss * size * ss, 4), np.float32)
        px[:] = (*SENTINEL, 1.0)
        img.pixels.foreach_set(px.ravel())
    return img


def bake_margin_px(prof: dict) -> int:
    ss = max(1, int(prof.get("bake_supersample", 1)))
    return int(prof.get("uv_padding_px") or prof.get("bake_margin", 4)) * ss


def finish_bake_image(img, size: int, prof: dict, normal_map: bool = False) -> dict:
    """Loecher/Hintergrund fuellen (bake_fill) und auf Zielgroesse herunterskalieren."""
    stats = {}
    if prof.get("bake_fill") == "dilate":
        w, h = img.size
        px = np.empty(w * h * 4, np.float32)
        img.pixels.foreach_get(px)
        out, stats = fill_bake(px.reshape(h, w, 4), normal_map=normal_map)
        img.pixels.foreach_set(out.ravel())
        if stats["miss_ratio"] > 0.01:
            log(f"  Bake: {stats['miss_px']} Fehltreffer-Texel "
                f"({stats['miss_ratio']:.1%}) nachgefuellt -- Cage/Ray pruefen")
    if img.size[0] != size or img.size[1] != size:
        img.scale(size, size)
    return stats
