"""Mesh-Diagnose: Inseln und Health-Kennzahlen."""
from collections import deque

import bmesh


def islands(bm) -> list[list]:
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


def mesh_health(obj, merge_dist: float = 2e-5) -> dict:
    """Kennzahlen des Meshes (Manifold, Loecher, normalen, Inseln, Volumen ...)."""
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
