"""Vorher/Nachher-Vergleich: hat die Optimierung etwas Wichtiges zerstoert?

`vergleiche(alt_bytes, neu_bytes, geometrie_geaendert)` -> {"ok", "fehler", "warnungen", "werte"}
Geprueft wird, was fuer Spiel-Assets zaehlt:
  * jedes texturierte Material ist noch da und hat dieselben Textur-Slots
  * keine Textur ging verloren, Animationen/Skins sind noch da
  * Bounding-Box (Groesse/Lage) praktisch gleich
  * Dreiecke > 0, bei reiner Texturstufe exakt gleich
"""
import math

from . import glb as glbmod
from .analyse import analysiere
from .pruefen import _textur_slots


def _mat_signatur(g):
    """{materialname: sortierte Slotliste} fuer alle Materialien, die Primitiven nutzen."""
    mats = g.get("materials", [])
    genutzt = set()
    for m in g.get("meshes", []):
        for p in m.get("primitives", []):
            if isinstance(p.get("material"), int):
                genutzt.add(p["material"])
    sig = {}
    for i in sorted(genutzt):
        if i >= len(mats):
            continue
        m = mats[i]
        name = m.get("name") or ("Material %d" % i)
        sig[name] = sorted(slot for slot, _ in _textur_slots(m))
    return sig


def _mat_mul(a, b):
    return [sum(a[r * 4 + k] * b[k * 4 + c] for k in range(4)) for r in range(4) for c in range(4)]


def _lokal(n):
    if "matrix" in n:
        m = n["matrix"]  # spaltenweise
        return [m[c * 4 + r] for r in range(4) for c in range(4)]
    t = n.get("translation", [0, 0, 0])
    x, y, z, w = n.get("rotation", [0, 0, 0, 1])
    s = n.get("scale", [1, 1, 1])
    r = [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w),
         2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w),
         2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]
    return [r[0] * s[0], r[1] * s[1], r[2] * s[2], t[0],
            r[3] * s[0], r[4] * s[1], r[5] * s[2], t[1],
            r[6] * s[0], r[7] * s[1], r[8] * s[2], t[2],
            0, 0, 0, 1]


def bbox(g):
    """Welt-Bounding-Box aus POSITION-min/max und Knoten-Transformationen."""
    nodes = g.get("nodes", [])
    accs = g.get("accessors", [])
    meshes = g.get("meshes", [])
    lo = [math.inf] * 3
    hi = [-math.inf] * 3
    eltern = {}
    for i, n in enumerate(nodes):
        for c in n.get("children", []):
            eltern[c] = i

    def welt(i, tiefe=0):
        m = _lokal(nodes[i])
        if i in eltern and tiefe < 64:
            m = _mat_mul(welt(eltern[i], tiefe + 1), m)
        return m

    for i, n in enumerate(nodes):
        mi = n.get("mesh")
        if not (isinstance(mi, int) and mi < len(meshes)):
            continue
        w = welt(i)
        for p in meshes[mi].get("primitives", []):
            ai = p.get("attributes", {}).get("POSITION")
            if not (isinstance(ai, int) and ai < len(accs)):
                continue
            a = accs[ai]
            if "min" not in a or "max" not in a:
                continue
            for cx in (a["min"][0], a["max"][0]):
                for cy in (a["min"][1], a["max"][1]):
                    for cz in (a["min"][2], a["max"][2]):
                        v = [w[r * 4] * cx + w[r * 4 + 1] * cy + w[r * 4 + 2] * cz + w[r * 4 + 3] for r in range(3)]
                        for k in range(3):
                            lo[k] = min(lo[k], v[k])
                            hi[k] = max(hi[k], v[k])
    if lo[0] == math.inf:
        return None
    return lo, hi


def vergleiche(alt, neu, geometrie_geaendert):
    fehler, warn = [], []
    ga, _ = glbmod.lies_glb(alt)
    gn, _ = glbmod.lies_glb(neu)
    aa = analysiere(alt, mit_bildinfo=False)
    an = analysiere(neu, mit_bildinfo=False)

    sa, sn = _mat_signatur(ga), _mat_signatur(gn)
    for name, slots in sa.items():
        if not slots:
            continue
        if name not in sn:
            fehler.append("Material %r mit Texturen fehlt nach der Optimierung." % name)
        elif sn[name] != slots:
            fehler.append("Material %r: Textur-Slots vorher %s, nachher %s." % (name, slots, sn[name]))
    genutzt_a = sum(1 for b in aa["bilder"] if b["rollen"] != ["ungenutzt"])
    genutzt_n = sum(1 for b in an["bilder"] if b["rollen"] != ["ungenutzt"])
    if genutzt_n < genutzt_a:
        fehler.append("Genutzte Texturen: vorher %d, nachher %d." % (genutzt_a, genutzt_n))
    if an["animationen"] < aa["animationen"]:
        fehler.append("Animationen verloren (%d -> %d)." % (aa["animationen"], an["animationen"]))
    if an["skins"] < aa["skins"]:
        fehler.append("Skins/Rig verloren (%d -> %d)." % (aa["skins"], an["skins"]))
    if an["dreiecke"] <= 0:
        fehler.append("Keine Dreiecke mehr im Ergebnis.")
    if not geometrie_geaendert and an["dreiecke"] != aa["dreiecke"]:
        fehler.append("Texturstufe hat die Dreieckszahl veraendert (%d -> %d)." % (aa["dreiecke"], an["dreiecke"]))
    if set(an["uv_sets"]) != set(aa["uv_sets"]):
        (fehler if not set(aa["uv_sets"]) <= set(an["uv_sets"]) else warn).append(
            "UV-Sets vorher %s, nachher %s." % (aa["uv_sets"], an["uv_sets"]))

    ba, bn = bbox(ga), bbox(gn)
    werte = {"dreiecke_vorher": aa["dreiecke"], "dreiecke_nachher": an["dreiecke"]}
    if ba and bn:
        diag_a = math.dist(ba[0], ba[1])
        diag_n = math.dist(bn[0], bn[1])
        mitte_a = [(ba[0][k] + ba[1][k]) / 2 for k in range(3)]
        mitte_n = [(bn[0][k] + bn[1][k]) / 2 for k in range(3)]
        rel = abs(diag_n - diag_a) / max(diag_a, 1e-9)
        versatz = math.dist(mitte_a, mitte_n) / max(diag_a, 1e-9)
        werte.update({"bbox_groesse_abw": round(rel, 4), "bbox_versatz": round(versatz, 4)})
        if rel > 0.02 or versatz > 0.02:
            fehler.append("Groesse/Lage veraendert (Diagonale %.1f %%, Versatz %.1f %%)." % (rel * 100, versatz * 100))
    elif ba and not bn:
        fehler.append("Ergebnis hat keine messbare Geometrie.")
    return {"ok": not fehler, "fehler": fehler, "warnungen": warn, "werte": werte}
