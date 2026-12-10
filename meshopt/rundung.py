"""Optionale Rundung nach der Reduktion (Block 7).

Default (normal_mode="off", post_smooth_iters=0) = bisheriges Verhalten, byte-identisch.

normal_mode = "weighted": Weighted Normals (Flaechen-gewichtet). Aendert NUR die
    Shading-Normalen -- Geometrie, Dreiecks- und Vertexzahl bleiben gleich.
post_smooth_iters > 0: Taubin-Glaettung (lambda/mu, schrumpft kaum). Schutzgruppe
    "protect" der Reduktionsbasis (Kopf, Haende, Kanten, Kleinteile) bremst die
    Glaettung; Verschiebung je Vertex ist begrenzt (post_smooth_max_disp).
"""
import bmesh
import numpy as np
from mathutils.kdtree import KDTree

from . import scene_io

_KD_CACHE = {}


def apply_normal_mode(obj, prof: dict) -> None:
    """Weighted Normals anwenden (nur bei normal_mode == "weighted" und nicht flat)."""
    if prof.get("normal_mode", "off") != "weighted" or prof.get("shade") == "flat":
        return
    m = obj.modifiers.new("rundung_wn", "WEIGHTED_NORMAL")
    m.mode = "FACE_AREA"
    m.weight = int(prof.get("wn_weight", 50))
    m.keep_sharp = True
    scene_io.apply_modifiers(obj)


def _protect_weights(base, cand) -> np.ndarray:
    """Schutzgewicht je Kandidaten-Vertex = Gewicht des naechsten Basis-Vertex."""
    n_c = len(cand.data.vertices)
    vg = base.vertex_groups.get("protect") if base is not None else None
    if vg is None:
        return np.zeros(n_c)
    key = (base.data.as_pointer(), len(base.data.vertices))
    if key not in _KD_CACHE:
        _KD_CACHE.clear()
        n = len(base.data.vertices)
        w = np.zeros(n)
        kd = KDTree(n)
        for v in base.data.vertices:
            kd.insert(v.co, v.index)
            for g in v.groups:
                if g.group == vg.index:
                    w[v.index] = g.weight
        kd.balance()
        _KD_CACHE[key] = (kd, w)
    kd, w = _KD_CACHE[key]
    return np.array([w[kd.find(v.co)[1]] for v in cand.data.vertices])


def post_smooth(obj, base, prof: dict) -> dict:
    """Taubin-Glaettung des Kandidaten. Rueckgabe: kleine Statistik (fuer Tests)."""
    iters = int(prof.get("post_smooth_iters", 0))
    if iters <= 0:
        return {}
    me = obj.data
    n = len(me.vertices)
    if n == 0 or len(me.edges) == 0:
        return {}
    p0 = np.empty(n * 3)
    me.vertices.foreach_get("co", p0)
    p0 = p0.reshape(n, 3)
    e = np.empty(len(me.edges) * 2, np.int64)
    me.edges.foreach_get("vertices", e)
    e = e.reshape(-1, 2)
    deg = np.bincount(e.ravel(), minlength=n).astype(float)
    bm = bmesh.new()
    bm.from_mesh(me)
    fixed = np.array([v.is_boundary or not v.is_manifold for v in bm.verts])
    bm.free()
    wgt = np.clip(1.0 - prof.get("post_smooth_mask", 1.0) * _protect_weights(base, obj), 0.0, 1.0)
    wgt[fixed | (deg == 0)] = 0.0

    def lap(x):
        s = np.zeros_like(x)
        np.add.at(s, e[:, 0], x[e[:, 1]])
        np.add.at(s, e[:, 1], x[e[:, 0]])
        return s / np.maximum(deg, 1.0)[:, None] - x

    lam, mu = prof.get("post_smooth_lambda", 0.5), prof.get("post_smooth_mu", -0.53)
    p = p0.copy()
    for _ in range(iters):
        p = p + (lam * wgt)[:, None] * lap(p)
        p = p + (mu * wgt)[:, None] * lap(p)
    d = p - p0
    ln = np.linalg.norm(d, axis=1)
    lim = prof.get("post_smooth_max_disp", 0.006)
    p = p0 + d * np.minimum(1.0, lim / np.maximum(ln, 1e-12))[:, None]
    me.vertices.foreach_set("co", p.ravel())
    me.update()
    moved = np.linalg.norm(p - p0, axis=1)
    return dict(max_disp=float(moved.max()), mean_disp=float(moved.mean()))
