"""Feature-Linien, Vorglaettung, Planar-Dissolve und Schutz-Vertex-Gruppe."""
import math

import bmesh

from . import scene_io


def sharp_vert_set(bm, angle_deg: float) -> set[int]:
    """Indizes der Vertices an manifold-Kanten mit Winkel > angle_deg."""
    lim = math.radians(angle_deg)
    sharp = set()
    for e in bm.edges:
        if e.is_manifold and e.calc_face_angle(0.0) > lim:
            sharp.add(e.verts[0].index)
            sharp.add(e.verts[1].index)
    return sharp


def small_part_verts(bm, rel: float) -> set[int]:
    """Indizes aller Vertices in Inseln, deren BBox-Diagonale < rel * Asset-Diagonale.

    Hintergrund: Collapse-Decimate bewertet Kollapse mit ABSOLUTEN Quadrik-Fehlern.
    Ein 15-cm-Emblem neben einem 1.80-m-Koerper erzeugt winzige Fehler und wird
    deshalb zuerst und am staerksten reduziert -- bis es zerfaellt. Schutzgewicht
    auf solchen Inseln gleicht das aus.
    """
    if rel <= 0:
        return set()
    from .health import island_diag, island_verts, islands
    bm.faces.index_update()
    isl = islands(bm)
    if len(isl) < 2:
        return set()
    xs = [v.co for v in bm.verts]
    if not xs:
        return set()
    lo = [min(c[i] for c in xs) for i in range(3)]
    hi = [max(c[i] for c in xs) for i in range(3)]
    asset = sum((hi[i] - lo[i]) ** 2 for i in range(3)) ** 0.5
    out = set()
    for comp in isl:
        if island_diag(comp) < rel * asset:
            out.update(v.index for v in island_verts(comp))
    return out


def pre_smooth(obj, prof: dict) -> None:
    """Nicht-scharfe, innere Vertices vorsichtig glaetten (entrauschen).

    Kleine Inseln (small_part_rel) werden NICHT geglaettet: Laplace-Glaettung
    schrumpft gekruemmte Bereiche proportional zur Kruemmung -- bei Nieten,
    Reliefs und kleinen Ornamenten ist das sofort sichtbarer Detailverlust.
    """
    if prof["pre_smooth_iters"] <= 0:
        return
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bm.verts.index_update()
    bm.normal_update()
    sharp = sharp_vert_set(bm, prof["sharp_angle"])
    sharp |= small_part_verts(bm, prof.get("small_part_rel", 0.0))
    verts = [v for v in bm.verts if v.index not in sharp and not v.is_boundary]
    for _ in range(prof["pre_smooth_iters"]):
        bmesh.ops.smooth_vert(bm, verts=verts, factor=prof["pre_smooth_factor"],
                              use_axis_x=True, use_axis_y=True, use_axis_z=True)
    bm.to_mesh(obj.data)
    bm.free()
    obj.data.validate()


def _tri_count(obj) -> int:
    """Dreieckszahl eines Objekts (lokal, um keine reduce-Abhaengigkeit zu erzeugen)."""
    return sum(len(p.vertices) - 2 for p in obj.data.polygons)


def feature_lines(obj, prof: dict):
    """Scharfe Kanten auf einem entrauschten Proxy finden; Punkte in einen KDTree.

    KI-Meshes sind verrauscht: auf dem Rohmesh waeren tausende Mini-Kanten "scharf".
    Ein unbeschuetzt dezimierter Proxy (~6k Tris) glaettet das Rauschen weg, echte
    Features (Schneide, Plattenkante, Kinn) bleiben als scharfe Kanten uebrig.
    Rueckgabe: (KDTree, Anzahl Punkte).
    """
    from mathutils.kdtree import KDTree
    proxy = scene_io.duplicate(obj, "feature_proxy")
    ratio = min(1.0, prof["feature_proxy_tris"] / max(1, _tri_count(obj)))
    if ratio < 1.0:
        m = proxy.modifiers.new("dec", "DECIMATE")
        m.ratio = ratio
        scene_io.apply_modifiers(proxy)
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
    scene_io.delete_obj(proxy)
    kd = KDTree(max(1, len(pts)))
    for i, p in enumerate(pts):
        kd.insert(p, i)
    kd.balance()
    return kd, len(pts)


def build_protect_group(obj, prof: dict) -> tuple[str, int]:
    """Vertex-Gruppe 'protect' anlegen (1 = schuetzen). Decimate nutzt sie invertiert.

    Achtung: Gewicht 1.0 bedeutet im Decimate eine HARTE Sperre (Kante kollabiert nie).
    Deshalb alle Gewichte auf <= 0.95 klemmen = starker, aber weicher Schutz.
    Rueckgabe: (Gruppenname, Anzahl geschuetzter Vertices).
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
        mn, mx = scene_io.bbox(obj)
        for reg in prof["protect_regions"]:
            ax = "XYZ".index(reg["axis"].upper())
            lo = mn[ax] + (mx[ax] - mn[ax]) * reg["from"]
            hi = mn[ax] + (mx[ax] - mn[ax]) * reg["to"]
            for v in bm.verts:
                if lo <= v.co[ax] <= hi:
                    w[v.index] = max(w[v.index], reg["weight"])
    if prof["hand_region"]:
        # E5: A-Pose-Haende sitzen an den X-Extremwerten (symmetrisch links/rechts).
        hr = prof["hand_region"]
        mn, mx = scene_io.bbox(obj)
        span = mx.x - mn.x
        if span > 0:
            lo = mn.x + span * hr["fraction"]
            hi = mx.x - span * hr["fraction"]
            for v in bm.verts:
                if v.co.x <= lo or v.co.x >= hi:
                    w[v.index] = max(w[v.index], hr["weight"])
    sp_w = prof.get("small_part_weight", 0.9)
    for i in small_part_verts(bm, prof.get("small_part_rel", 0.0)):
        w[i] = max(w[i], sp_w)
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


def limited_dissolve(obj, angle_deg: float) -> None:
    """Planare Flaechen zusammenfassen, danach triangulieren. angle_deg <= 0: nichts."""
    if angle_deg <= 0:
        return
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    delimit = ({"SEAM", "SHARP", "MATERIAL", "UV"} if obj.data.uv_layers
               else {"SHARP", "MATERIAL"})
    bmesh.ops.dissolve_limit(bm, angle_limit=math.radians(angle_deg),
                             use_dissolve_boundaries=False,
                             verts=bm.verts, edges=bm.edges, delimit=delimit)
    bmesh.ops.triangulate(bm, faces=bm.faces, quad_method="BEAUTY", ngon_method="BEAUTY")
    bm.to_mesh(obj.data)
    bm.free()
    obj.data.validate()
