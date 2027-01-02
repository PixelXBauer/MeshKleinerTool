"""Unabhaengige Gegenpruefung mit `trimesh` (optional: py -3.10 -m pip install trimesh).

trimesh ist ein ZWEITER, von Blender unabhaengiger GLB-Leser. Was er nicht laden kann,
ist mit hoher Wahrscheinlichkeit auch fuer andere Engines problematisch.

`pruefe(daten)` -> {"ok", "fehler", "warnungen", "werte"}:
  * Datei laedt als Szene, enthaelt >= 1 Mesh mit Dreiecken
  * jede Face zeigt auf gueltige Vertices (Index < Vertexanzahl), keine NaN/Inf-Vertices
  * Bounds endlich und mit Ausdehnung > 0
  * Anteil degenerierter Dreiecke (Flaeche 0) -> Warnung ab 1 %
`vergleiche_bounds(a, b)` -> Abweichung der Szenen-Bounds relativ zur Diagonale.
"""
import io
import math


def verfuegbar():
    try:
        import trimesh  # noqa: F401
        return True
    except Exception:  # noqa: BLE001 -- auch kaputte numpy-Installationen abfangen
        return False


def _szene(daten):
    import trimesh
    return trimesh.load(io.BytesIO(daten), file_type="glb", force="scene", process=False)


def pruefe(daten):
    fehler, warn = [], []
    werte = {}
    try:
        import numpy as np
        sz = _szene(daten)
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "fehler": ["trimesh kann die Datei nicht laden: %s" % e], "warnungen": [], "werte": {}}
    meshes = [g for g in sz.geometry.values() if hasattr(g, "faces")]
    faces = sum(len(m.faces) for m in meshes)
    werte["meshes"] = len(meshes)
    werte["dreiecke"] = int(faces)
    werte["vertices"] = int(sum(len(m.vertices) for m in meshes))
    if not meshes or faces == 0:
        fehler.append("trimesh: keine Dreiecke in der Datei.")
    degeneriert = 0
    for name, m in sz.geometry.items():
        if not hasattr(m, "faces") or len(m.faces) == 0:
            continue
        v = np.asarray(m.vertices)
        f = np.asarray(m.faces)
        if f.min() < 0 or f.max() >= len(v):
            fehler.append("trimesh: %r hat Face-Indizes ausserhalb der Vertices (max %d, Vertices %d)."
                          % (name, int(f.max()), len(v)))
            continue
        if not np.isfinite(v).all():
            fehler.append("trimesh: %r enthaelt NaN/Inf-Vertices." % name)
            continue
        flaeche = np.linalg.norm(np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]]), axis=1)
        degeneriert += int((flaeche <= 1e-14).sum())
    if faces:
        anteil = degeneriert / float(faces)
        werte["degeneriert_anteil"] = round(anteil, 5)
        if anteil > 0.01:
            warn.append("trimesh: %.1f %% degenerierte Dreiecke (Flaeche 0)." % (anteil * 100))
    try:
        b = sz.bounds
        ok_b = b is not None and np.isfinite(b).all() and float(np.linalg.norm(b[1] - b[0])) > 0
    except Exception:  # noqa: BLE001
        b, ok_b = None, False
    if not ok_b:
        fehler.append("trimesh: Bounds ungueltig oder leer.")
    else:
        werte["bounds"] = [[round(float(x), 5) for x in b[0]], [round(float(x), 5) for x in b[1]]]
    return {"ok": not fehler, "fehler": fehler, "warnungen": warn, "werte": werte}


def vergleiche_bounds(werte_a, werte_b):
    """Relative Abweichung (Groesse, Versatz) zweier pruefe()-Bounds; None wenn nicht vergleichbar."""
    a, b = werte_a.get("bounds"), werte_b.get("bounds")
    if not a or not b:
        return None
    da = math.dist(a[0], a[1])
    db = math.dist(b[0], b[1])
    ma = [(a[0][k] + a[1][k]) / 2 for k in range(3)]
    mb = [(b[0][k] + b[1][k]) / 2 for k in range(3)]
    return {"groesse": abs(db - da) / max(da, 1e-9), "versatz": math.dist(ma, mb) / max(da, 1e-9)}
