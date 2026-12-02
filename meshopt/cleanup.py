"""Cleanup in bmesh: lose Elemente, Duplikate, degenerierte Flaechen.

Die Funktion cleanup() wird in den Schritten 9-11 um weitere Aufraeumschritte
ergaenzt. Jeder Schritt sammelt seine Zahlen in `stats`.
"""
import math

import bmesh
from mathutils.bvhtree import BVHTree


def remove_loose(bm) -> int:
    """Kanten ohne Faces, dann Vertices ohne Kanten loeschen. Gibt Anzahl zurueck."""
    loose_e = [e for e in bm.edges if not e.link_faces]
    bmesh.ops.delete(bm, geom=loose_e, context="EDGES")
    loose_v = [v for v in bm.verts if not v.link_edges]
    bmesh.ops.delete(bm, geom=loose_v, context="VERTS")
    return len(loose_e) + len(loose_v)


def merge_doubles(bm, dist: float) -> int:
    """Doppelte Vertices zusammenfuehren. Gibt Anzahl gemergter Vertices zurueck."""
    n0 = len(bm.verts)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=dist)
    return n0 - len(bm.verts)


def remove_degenerate(bm, dist: float) -> None:
    """Degenerierte Flaechen und Kanten aufloesen."""
    bmesh.ops.dissolve_degenerate(bm, dist=dist, edges=bm.edges)


def fix_multi_face_edges(bm) -> int:
    """Kanten mit > 2 Faces: kleinste Flaechen loeschen, bis 2 uebrig bleiben."""
    doomed = set()
    for e in bm.edges:
        if len(e.link_faces) > 2:
            fs = sorted(e.link_faces, key=lambda f: f.calc_area())
            doomed.update(fs[: len(fs) - 2])
    if doomed:
        bmesh.ops.delete(bm, geom=list(doomed), context="FACES")
    return len(doomed)


def island_area(faces) -> float:
    """Gesamtflaeche einer Face-Liste."""
    return sum(f.calc_area() for f in faces)


def remove_small_islands(bm, min_rel_area: float) -> int:
    """Inseln mit Flaechenanteil < min_rel_area loeschen. Gibt Anzahl Faces zurueck."""
    bm.faces.index_update()
    from .health import islands
    isl = islands(bm)
    total = sum(island_area(c) for c in isl) or 1.0
    small = [f for c in isl if island_area(c) / total < min_rel_area for f in c]
    if small:
        bmesh.ops.delete(bm, geom=small, context="FACES")
    return len(small)


def remove_internal_islands(bm, n_rays: int) -> int:
    """Inseln loeschen, deren Flaechen von aussen nicht sichtbar sind (Strahlentest).

    Die groesste Insel bleibt immer. Von jeder Insel werden bis zu 24 Faces
    geprueft: treffen ALLE Strahlen (Normale + gekippte Richtungen) etwas, gilt
    die Insel als verdeckt und wird entfernt.
    """
    from .health import islands
    isl = islands(bm)
    if len(isl) < 2:
        return 0
    tree = BVHTree.FromBMesh(bm)
    largest = max(isl, key=island_area)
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
    doomed = list(set(doomed))
    if doomed:
        bmesh.ops.delete(bm, geom=doomed, context="FACES")
    return len(doomed)


def cleanup(obj, prof: dict) -> dict:
    """Grundsaueberung des Meshes. Gibt ein Dict mit Zaehlern zurueck."""
    stats = {}
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    # 1) lose Elemente
    stats["loose_removed"] = remove_loose(bm)
    # 2) doppelte Vertices (UV-Naht-Splits aus GLB!) zusammenfuehren
    stats["verts_merged"] = merge_doubles(bm, prof["merge_dist"])
    # 3) degenerierte Flaechen/Kanten
    remove_degenerate(bm, prof["merge_dist"] * 0.5)
    # 4) Kanten mit > 2 Flaechen
    stats["nonmanifold_faces_removed"] = fix_multi_face_edges(bm)
    # 5) Floater / Mini-Inseln
    stats["small_island_faces_removed"] = remove_small_islands(bm, prof["min_island_area"])
    # 6) Normalen konsistent nach aussen
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    # 7) innere Schalen (nur wenn erwuenscht; Raycast braucht gueltige Face-Indizes)
    if prof["remove_internal"]:
        bm.faces.index_update()
        stats["internal_faces_removed"] = remove_internal_islands(bm, prof["internal_rays"])
    # 8) Loecher schliessen
    stats["holes_filled"] = fill_holes(bm, prof["fill_holes_sides"])
    # 9) Normalen ausrichten + lose Vertices entfernen
    orient_normals(bm)
    loose_v = [v for v in bm.verts if not v.link_faces]
    bmesh.ops.delete(bm, geom=loose_v, context="VERTS")
    bm.to_mesh(obj.data)
    bm.free()
    obj.data.validate()
    obj.data.update()
    return stats


def fill_holes(bm, max_sides: int) -> int:
    """Randkanten sammeln und Loecher bis max_sides Kanten schliessen.

    Neu entstandene Flaechen werden trianguliert. max_sides <= 0 tut nichts.
    """
    if max_sides <= 0:
        return 0
    bnd = [e for e in bm.edges if e.is_boundary]
    if not bnd:
        return 0
    res = bmesh.ops.holes_fill(bm, edges=bnd, sides=max_sides)
    if res["faces"]:
        bmesh.ops.triangulate(bm, faces=res["faces"])
    return len(res["faces"])


def orient_normals(bm) -> None:
    """Normalen konsistent nach aussen richten (Volumen-Vorzeichen pruefen)."""
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    if bm.calc_volume(signed=True) < 0:
        bmesh.ops.reverse_faces(bm, faces=bm.faces)
