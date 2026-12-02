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


def remove_small_islands(bm, min_rel_area: float, keep_faces: int = 0) -> int:
    """Inseln mit Flaechenanteil < min_rel_area loeschen. Gibt Anzahl Faces zurueck.

    keep_faces > 0: Inseln mit mindestens so vielen Faces bleiben IMMER erhalten.
    Grund: der Flaechenanteil ist relativ zum GESAMTEN Asset. Bei einem Humanoiden
    mit Ruestung ist eine Schnalle/Niete/ein Emblem < 0.2 % der Flaeche und wurde
    bisher als "Floater" geloescht. Echte KI-Floater sind fast immer winzige
    Fetzen mit sehr wenigen Faces; echte Kleinteile haben Dutzende/Hunderte.
    """
    bm.faces.index_update()
    from .health import islands
    isl = islands(bm)
    total = sum(island_area(c) for c in isl) or 1.0
    small = [f for c in isl
             if island_area(c) / total < min_rel_area
             and not (keep_faces > 0 and len(c) >= keep_faces)
             for f in c]
    if small:
        bmesh.ops.delete(bm, geom=small, context="FACES")
    return len(small)


def _cone_dirs(n, n_rays: int) -> list:
    """Normale + (n_rays-1) gekippte Richtungen im Kegel um n."""
    t = n.orthogonal().normalized()
    b = n.cross(t)
    dirs = [n]
    for k in range(n_rays - 1):
        a = 2 * math.pi * k / (n_rays - 1)
        dirs.append((n + 0.9 * (math.cos(a) * t + math.sin(a) * b)).normalized())
    return dirs


def remove_internal_islands(bm, n_rays: int, both_sides: bool = False) -> int:
    """Inseln loeschen, deren Flaechen von aussen nicht sichtbar sind (Strahlentest).

    Die groesste Insel bleibt immer. Von jeder Insel werden bis zu 24 Faces
    geprueft: treffen ALLE Strahlen (Normale + gekippte Richtungen) etwas, gilt
    die Insel als verdeckt und wird entfernt.

    both_sides=True: eine Face gilt nur als verdeckt, wenn auch die RUECKSEITE
    zu ist. Einschalige Ruestungsplatten haben nach recalc_face_normals oft eine
    zufaellige Orientierung (offene Schale = kein "innen"). Zeigt die Normale zum
    Koerper, trafen bisher alle Strahlen den Koerper -> Platte wurde geloescht.
    Echte innere Schalen sind von beiden Seiten verdeckt und fallen weiterhin weg.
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
            c = f.calc_center_median()
            front = all(tree.ray_cast(c + n * eps, d, 10.0)[0] is not None
                        for d in _cone_dirs(n, n_rays))
            if front and both_sides:
                front = all(tree.ray_cast(c - n * eps, d, 10.0)[0] is not None
                            for d in _cone_dirs(-n, n_rays))
            if front:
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
    stats["small_island_faces_removed"] = remove_small_islands(
        bm, prof["min_island_area"], prof.get("keep_island_faces", 0))
    # 6) Normalen konsistent nach aussen
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    # 7) innere Schalen (nur wenn erwuenscht; Raycast braucht gueltige Face-Indizes)
    if prof["remove_internal"]:
        bm.faces.index_update()
        stats["internal_faces_removed"] = remove_internal_islands(
            bm, prof["internal_rays"], prof.get("internal_test", "front") == "both")
    # 8) Loecher schliessen
    stats["holes_filled"] = fill_holes(bm, prof["fill_holes_sides"])
    # 9) Normalen ausrichten + lose Vertices entfernen
    orient_normals(bm, prof.get("orient_mode", "global"))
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


def orient_normals(bm, mode: str = "global") -> None:
    """Normalen konsistent nach aussen richten.

    global (alt): Vorzeichen des GESAMT-Volumens entscheidet fuer ALLE Faces.
      Problem bei mehreren Teilen: ist das Gesamtvolumen negativ, weil z.B. eine
      grosse offene Schale "falsch" liegt, werden auch korrekt orientierte Teile
      umgedreht. Fuer offene Schalen ist das Volumen ohnehin bedeutungslos.
    island: pro Insel. Geschlossene Inseln -> eigenes Volumen-Vorzeichen.
      Offene Inseln (Platten, Schalen) -> Sichtbarkeits-Abstimmung: die Seite,
      aus der mehr Strahlen ins Freie gehen, ist "aussen".
    """
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    if mode != "island":
        if bm.calc_volume(signed=True) < 0:
            bmesh.ops.reverse_faces(bm, faces=bm.faces)
        return
    from .health import island_boundary_ratio, island_signed_volume, islands
    bm.faces.index_update()
    bm.normal_update()
    isl = islands(bm)
    tree = BVHTree.FromBMesh(bm)
    eps = 1e-4
    flip = []
    for comp in isl:
        if island_boundary_ratio(comp) < 0.002:
            if island_signed_volume(comp) < 0:
                flip.extend(comp)
            continue
        sample = comp[:: max(1, len(comp) // 32)][:32]
        out_front = out_back = 0
        for f in sample:
            n = f.normal
            if n.length < 0.5:
                continue
            c = f.calc_center_median()
            out_front += sum(tree.ray_cast(c + n * eps, d, 10.0)[0] is None
                             for d in _cone_dirs(n, 5))
            out_back += sum(tree.ray_cast(c - n * eps, d, 10.0)[0] is None
                            for d in _cone_dirs(-n, 5))
        if out_back > out_front:
            flip.extend(comp)
    if flip:
        bmesh.ops.reverse_faces(bm, faces=flip)


def clean_bake_source(high, prof: dict) -> dict:
    """Bake-Quelle (High-Poly) fuer sauberes Raycasting vorbereiten.

    Bisher wurde das ROHE Import-Mesh als Bake-Quelle benutzt: innere Schalen,
    Floater-Fetzen und gekippte Normalen der KI blieben drin. Strahlen des Bakes
    treffen diese Geometrie -> falsche Farben/Normalen einzelner Pixel ("Schnee").
    Hier: lose Elemente, Duplikate (UVs bleiben pro Loop erhalten), degenerierte
    und >2-Face-Kanten, Floater (gleiche Regel wie am Low), innere Schalen,
    Normalen pro Insel. KEIN Loch-Fuellen -- Farbdetails sollen erhalten bleiben.
    """
    import bpy
    stats = {}
    bm = bmesh.new()
    bm.from_mesh(high.data)
    stats["loose_removed"] = remove_loose(bm)
    stats["verts_merged"] = merge_doubles(bm, prof["merge_dist"])
    remove_degenerate(bm, prof["merge_dist"] * 0.5)
    stats["nonmanifold_faces_removed"] = fix_multi_face_edges(bm)
    # gleiche Floater-Regel wie am Low-Poly: was dort fehlt, soll auch keine Strahlen fangen
    stats["small_island_faces_removed"] = remove_small_islands(
        bm, prof["min_island_area"], prof.get("keep_island_faces", 0))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.faces.index_update()
    stats["internal_faces_removed"] = remove_internal_islands(
        bm, prof["internal_rays"], both_sides=True)
    orient_normals(bm, "island")
    bm.to_mesh(high.data)
    bm.free()
    me = high.data
    if hasattr(me, "has_custom_normals") and me.has_custom_normals:
        from . import scene_io
        scene_io.select_only([high])
        bpy.ops.mesh.customdata_custom_splitnormals_clear()
    me.validate()
    me.update()
    return stats
