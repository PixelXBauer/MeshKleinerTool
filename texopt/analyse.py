"""Kennzahlen einer GLB-Datei -- fuer die Anzeige im Reiter und fuer Vergleiche.

`analysiere(daten)` -> dict mit Dateigroesse, Dreiecken, Vertices, Materialien,
Texturen (Aufloesung, Format, Alpha, Rolle, Bytes) und Byte-Aufteilung
(Geometrie vs. Bilder). Braucht Pillow nur fuer Aufloesung/Alpha der Bilder.
"""
import io

from . import glb as glbmod
from .pruefen import _textur_slots, bild_art

ROLLE_VON_SLOT = {
    "baseColorTexture": "basecolor",
    "normalTexture": "normal",
    "metallicRoughnessTexture": "orm",
    "occlusionTexture": "orm",
    "emissiveTexture": "emissive",
}


def bild_rollen(g):
    """{image_index: {"rollen": set, "alpha_noetig": bool}} aus den Materialien."""
    textures = g.get("textures", [])
    erg = {}

    def quelle(ti):
        if not (isinstance(ti, int) and 0 <= ti < len(textures)):
            return []
        t = textures[ti]
        q = [t["source"]] if "source" in t else []
        for v in (t.get("extensions") or {}).values():
            if isinstance(v, dict) and "source" in v:
                q.append(v["source"])
        return q

    for m in g.get("materials", []):
        alpha_modus = m.get("alphaMode", "OPAQUE")
        for slot, info in _textur_slots(m):
            rolle = ROLLE_VON_SLOT.get(slot, "andere")
            for ii in quelle(info.get("index")):
                e = erg.setdefault(ii, {"rollen": set(), "alpha_noetig": False})
                e["rollen"].add(rolle)
                if rolle == "basecolor" and alpha_modus in ("MASK", "BLEND"):
                    e["alpha_noetig"] = True
                if rolle == "andere":
                    e["alpha_noetig"] = True  # unbekannte Nutzung: Alpha sicherheitshalber behalten
    return erg


def _bildinfo(roh):
    info = {"breite": None, "hoehe": None, "modus": None, "alpha_kanal": False, "alpha_genutzt": None}
    try:
        from PIL import Image
    except ImportError:
        return info
    try:
        with Image.open(io.BytesIO(roh)) as im:
            info["breite"], info["hoehe"] = im.size
            info["modus"] = im.mode
            hat_alpha = im.mode in ("RGBA", "LA", "PA") or (im.mode == "P" and "transparency" in im.info)
            info["alpha_kanal"] = bool(hat_alpha)
            if hat_alpha:
                a = im.convert("RGBA").getchannel("A")
                lo, _hi = a.getextrema()
                info["alpha_genutzt"] = lo < 255
    except Exception:  # noqa: BLE001
        pass
    return info


def _dreiecke(g):
    accs = g.get("accessors", [])
    meshes = g.get("meshes", [])
    nutzung = [0] * len(meshes)
    for n in g.get("nodes", []):
        if isinstance(n.get("mesh"), int) and 0 <= n["mesh"] < len(meshes):
            nutzung[n["mesh"]] += 1
    tris = 0
    verts = 0
    for mi, me in enumerate(meshes):
        faktor = max(1, nutzung[mi])
        for p in me.get("primitives", []):
            mode = p.get("mode", 4)
            pos = p.get("attributes", {}).get("POSITION")
            vc = accs[pos]["count"] if isinstance(pos, int) and pos < len(accs) else 0
            ic = accs[p["indices"]]["count"] if isinstance(p.get("indices"), int) and p["indices"] < len(accs) else vc
            if mode == 4:
                t = ic // 3
            elif mode in (5, 6):
                t = max(0, ic - 2)
            else:
                t = 0
            tris += t * faktor
            verts += vc * faktor
    return tris, verts


def analysiere(daten, mit_bildinfo=True):
    gltf, binteil = glbmod.lies_glb(daten)
    rollen = bild_rollen(gltf)
    bilder = []
    bild_bytes = 0
    for i, im in enumerate(gltf.get("images", [])):
        eintrag = {"index": i, "name": im.get("name") or ("Bild %d" % i), "mime": im.get("mimeType"),
                   "bytes": 0, "eingebettet": "bufferView" in im,
                   "rollen": sorted(rollen.get(i, {}).get("rollen", [])) or ["ungenutzt"],
                   "alpha_noetig": bool(rollen.get(i, {}).get("alpha_noetig"))}
        roh = None
        if "bufferView" in im and binteil is not None:
            try:
                roh = glbmod.view_bytes(gltf, binteil, im["bufferView"])
            except Exception:  # noqa: BLE001
                roh = None
        if roh is not None:
            eintrag["bytes"] = len(roh)
            eintrag["format"] = bild_art(roh)
            bild_bytes += len(roh)
            if mit_bildinfo:
                eintrag.update(_bildinfo(roh))
        bilder.append(eintrag)
    tris, verts = _dreiecke(gltf)
    prims = sum(len(m.get("primitives", [])) for m in gltf.get("meshes", []))
    uv_sets = set()
    for m in gltf.get("meshes", []):
        for p in m.get("primitives", []):
            uv_sets |= {k for k in p.get("attributes", {}) if k.startswith("TEXCOORD_")}
    return {
        "datei_bytes": len(daten),
        "datei_kb": round(len(daten) / 1024.0, 1),
        "bild_bytes": bild_bytes,
        "geometrie_bytes": max(0, len(binteil or b"") - bild_bytes),
        "dreiecke": tris,
        "vertices": verts,
        "meshes": len(gltf.get("meshes", [])),
        "primitive": prims,
        "materialien": len(gltf.get("materials", [])),
        "texturen": len(gltf.get("textures", [])),
        "bilder": bilder,
        "uv_sets": sorted(uv_sets),
        "animationen": len(gltf.get("animations", [])),
        "skins": len(gltf.get("skins", [])),
        "erweiterungen": sorted(gltf.get("extensionsUsed", [])),
        "generator": (gltf.get("asset") or {}).get("generator", ""),
    }
