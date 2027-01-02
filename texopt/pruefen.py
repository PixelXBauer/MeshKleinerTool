"""Strukturpruefung einer GLB-Datei (ohne Blender, nur Python + optional Pillow).

`pruefe_bytes(daten)` -> dict:
  { "ok": bool, "fehler": [befund...], "warnungen": [befund...] }
  befund = { "code": "KURZCODE", "text": "Erklaerung auf Deutsch" }

FEHLER  = die Datei ist kaputt oder wird von Blender/Godot wahrscheinlich abgelehnt.
WARNUNG = laedt vermutlich, ist aber unsauber (Qualitaet/Groesse/Kompatibilitaet).

Die Codes sind bewusst sprechend, damit man kaputte Dateien des alten Skripts
gezielt diagnostizieren kann (`py texopt_datei.py pruefen <datei.glb>`).
"""
import io

from . import glb as glbmod

KOMP_GROESSE = {5120: 1, 5121: 1, 5122: 2, 5123: 2, 5125: 4, 5126: 4}
TYP_ANZAHL = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT2": 4, "MAT3": 9, "MAT4": 16}
BEKANNTE_EXT = {
    "KHR_texture_transform", "KHR_materials_emissive_strength", "KHR_materials_unlit",
    "KHR_materials_ior", "KHR_materials_specular", "KHR_materials_transmission",
    "KHR_materials_volume", "KHR_materials_clearcoat", "KHR_materials_sheen",
    "KHR_mesh_quantization", "KHR_draco_mesh_compression", "KHR_lights_punctual",
    "KHR_materials_variants", "KHR_texture_basisu", "EXT_texture_webp",
    "EXT_meshopt_compression", "KHR_materials_anisotropy", "KHR_materials_iridescence",
    "KHR_materials_dispersion",
}
# Was Godot 4 beim Import NICHT kann, wenn es in extensionsRequired steht.
GODOT_PROBLEM_EXT = {"KHR_draco_mesh_compression", "EXT_meshopt_compression", "KHR_texture_basisu"}


def bild_art(daten):
    """Bildformat aus den ersten Bytes (unabhaengig vom mimeType im JSON)."""
    if daten[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if daten[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if daten[:4] == b"RIFF" and daten[8:12] == b"WEBP":
        return "image/webp"
    if daten[:12] == b"\xabKTX 20\xbb\r\n\x1a\n":
        return "image/ktx2"
    return "unbekannt"


class _Sammler:
    def __init__(self):
        self.fehler = []
        self.warnungen = []

    def f(self, code, text):
        self.fehler.append({"code": code, "text": text})

    def w(self, code, text):
        self.warnungen.append({"code": code, "text": text})


def _idx_ok(liste, i):
    return isinstance(i, int) and 0 <= i < len(liste)


def pruefe_bytes(daten, bilder_dekodieren=True):
    s = _Sammler()
    try:
        gltf, binteil = glbmod.lies_glb(daten)
    except glbmod.GlbFehler as e:
        s.f("GLB_CONTAINER", str(e))
        return _ergebnis(s)
    _pruefe_json(gltf, binteil, s, bilder_dekodieren)
    return _ergebnis(s)


def _ergebnis(s):
    return {"ok": not s.fehler, "fehler": s.fehler, "warnungen": s.warnungen}


def _pruefe_json(g, binteil, s, bilder_dekodieren):
    asset = g.get("asset") or {}
    if str(asset.get("version", "")) != "2.0":
        s.f("ASSET_VERSION", "asset.version ist %r (erwartet \"2.0\")." % asset.get("version"))

    used = set(g.get("extensionsUsed", []))
    req = set(g.get("extensionsRequired", []))
    for e in sorted(req - used):
        s.f("EXT_REQUIRED_NICHT_USED", "%s steht in extensionsRequired, aber nicht in extensionsUsed." % e)
    for e in sorted(req - BEKANNTE_EXT):
        s.f("EXT_UNBEKANNT", "Pflicht-Erweiterung %s ist unbekannt -- Importer lehnen die Datei ab." % e)
    for e in sorted(req & GODOT_PROBLEM_EXT):
        s.w("EXT_GODOT", "Pflicht-Erweiterung %s wird von Godot 4 nicht (oder nur eingeschraenkt) importiert." % e)

    buffers = g.get("buffers", [])
    views = g.get("bufferViews", [])
    accs = g.get("accessors", [])
    images = g.get("images", [])
    textures = g.get("textures", [])
    samplers = g.get("samplers", [])
    materials = g.get("materials", [])
    meshes = g.get("meshes", [])

    # ---- Buffer
    binlen = len(binteil) if binteil is not None else 0
    for i, b in enumerate(buffers):
        if "uri" in b:
            if str(b["uri"]).startswith("data:"):
                s.w("BUFFER_DATA_URI", "buffers[%d] ist eine base64-data-URI (gross und langsam)." % i)
            else:
                s.f("BUFFER_EXTERN", "buffers[%d] verweist auf externe Datei %r -- nicht eingebettet." % (i, b["uri"]))
            continue
        if i != 0:
            s.f("BUFFER_OHNE_URI", "buffers[%d] hat keine uri, nur buffers[0] darf den BIN-Chunk nutzen." % i)
            continue
        bl = b.get("byteLength")
        if not isinstance(bl, int) or bl < 1:
            s.f("BUFFER_LAENGE", "buffers[0].byteLength fehlt oder ist ungueltig (%r)." % bl)
        elif binteil is None:
            s.f("BIN_FEHLT", "buffers[0] ohne uri, aber die Datei hat keinen BIN-Chunk.")
        elif bl > binlen:
            s.f("BUFFER_ZU_LANG", "buffers[0].byteLength=%d ist groesser als der BIN-Chunk (%d Byte). "
                "Typisch: Bilder ersetzt, Laenge nicht neu berechnet." % (bl, binlen))
        elif binlen - bl > 3:
            s.f("BUFFER_ZU_KURZ", "BIN-Chunk (%d Byte) ist %d Byte laenger als buffers[0].byteLength (%d) "
                "-- erlaubt sind max. 3 Byte Auffuellung." % (binlen, binlen - bl, bl))

    # ---- bufferViews
    for i, bv in enumerate(views):
        bi = bv.get("buffer")
        if not _idx_ok(buffers, bi):
            s.f("VIEW_BUFFER", "bufferViews[%d].buffer=%r gibt es nicht." % (i, bi))
            continue
        off = bv.get("byteOffset", 0)
        ln = bv.get("byteLength")
        if not isinstance(ln, int) or ln < 1:
            s.f("VIEW_LAENGE", "bufferViews[%d].byteLength=%r ungueltig." % (i, ln))
            continue
        blen = buffers[bi].get("byteLength", 0)
        if off < 0 or off + ln > blen:
            s.f("VIEW_AUSSERHALB", "bufferViews[%d] (Offset %d + Laenge %d) ragt ueber buffers[%d] (%d Byte) "
                "hinaus. Typisch: Offsets nach dem Austausch eines Bildes nicht verschoben." % (i, off, ln, bi, blen))
        elif bi == 0 and binteil is not None and "uri" not in buffers[0] and off + ln > binlen:
            s.f("VIEW_AUSSERHALB", "bufferViews[%d] (Offset %d + Laenge %d) ragt ueber den BIN-Chunk (%d Byte) "
                "hinaus. Typisch: Bild ersetzt, nachfolgende Offsets nicht verschoben." % (i, off, ln, binlen))
        st = bv.get("byteStride")
        if st is not None and (st < 4 or st > 252 or st % 4):
            s.f("VIEW_STRIDE", "bufferViews[%d].byteStride=%r (muss 4..252 und durch 4 teilbar sein)." % (i, st))

    # ---- accessors
    for i, a in enumerate(accs):
        ct = a.get("componentType")
        typ = a.get("type")
        cnt = a.get("count")
        if ct not in KOMP_GROESSE or typ not in TYP_ANZAHL or not isinstance(cnt, int) or cnt < 1:
            s.f("ACC_DEF", "accessors[%d] ungueltig (componentType=%r type=%r count=%r)." % (i, ct, typ, cnt))
            continue
        if "bufferView" not in a:
            continue  # nur Nullen / sparse
        vi = a["bufferView"]
        if not _idx_ok(views, vi):
            s.f("ACC_VIEW", "accessors[%d].bufferView=%r gibt es nicht." % (i, vi))
            continue
        bv = views[vi]
        k = KOMP_GROESSE[ct]
        elem = k * TYP_ANZAHL[typ]
        if typ in ("MAT2", "MAT3") and k < 4:
            elem = {"MAT2": 8 if k == 1 else 8, "MAT3": 12 if k == 1 else 24}[typ]
        aoff = a.get("byteOffset", 0)
        stride = bv.get("byteStride") or elem
        bedarf = aoff + stride * (cnt - 1) + elem
        if bedarf > bv.get("byteLength", 0):
            s.f("ACC_AUSSERHALB", "accessors[%d] braucht %d Byte, bufferViews[%d] hat nur %d."
                % (i, bedarf, vi, bv.get("byteLength", 0)))
        if (aoff + bv.get("byteOffset", 0)) % k:
            s.f("ACC_ALIGN", "accessors[%d] ist nicht auf %d Byte ausgerichtet (Offset %d). "
                "Typisch: neue Daten ohne 4-Byte-Auffuellung eingefuegt." % (i, k, aoff + bv.get("byteOffset", 0)))

    # ---- images
    for i, im in enumerate(images):
        if "bufferView" in im:
            vi = im["bufferView"]
            if not _idx_ok(views, vi):
                s.f("BILD_VIEW", "images[%d].bufferView=%r gibt es nicht." % (i, vi))
                continue
            mt = im.get("mimeType")
            if not mt:
                s.f("BILD_MIME_FEHLT", "images[%d] hat bufferView aber keinen mimeType (Pflicht)." % i)
            if binteil is None:
                continue
            try:
                roh = glbmod.view_bytes(g, binteil, vi)
            except glbmod.GlbFehler as e:
                s.f("BILD_VIEW", "images[%d]: %s" % (i, e))
                continue
            art = bild_art(roh)
            if art == "unbekannt":
                s.f("BILD_KAPUTT", "images[%d]: Bytes sind weder PNG noch JPEG/WebP/KTX2 (abgeschnitten "
                    "oder falscher Offset)." % i)
            elif mt and art != mt:
                s.f("BILD_MIME_FALSCH", "images[%d]: mimeType %s, die Bytes sind aber %s. "
                    "Typisch: als JPEG gespeichert, mimeType nicht angepasst." % (i, mt, art))
            if art == "image/webp" and "EXT_texture_webp" not in used:
                s.f("BILD_WEBP_OHNE_EXT", "images[%d] ist WebP ohne EXT_texture_webp -- Kern-glTF erlaubt nur PNG/JPEG." % i)
            if bilder_dekodieren and art in ("image/png", "image/jpeg"):
                _dekodiere(roh, i, s)
        elif "uri" in im:
            u = str(im["uri"])
            if u.startswith("data:"):
                s.w("BILD_DATA_URI", "images[%d] ist eine base64-data-URI (wird beim Optimieren eingebettet)." % i)
            else:
                s.f("BILD_EXTERN", "images[%d] verweist auf externe Datei %r -- Textur ist NICHT eingebettet." % (i, u))
        else:
            s.f("BILD_LEER", "images[%d] hat weder bufferView noch uri." % i)

    # ---- Bild-Views duerfen keine anderen Daten ueberlappen
    bild_views = {im["bufferView"] for im in images if _idx_ok(views, im.get("bufferView"))}
    bereiche = []
    for i, bv in enumerate(views):
        if isinstance(bv.get("byteLength"), int):
            o = bv.get("byteOffset", 0)
            bereiche.append((o, o + bv["byteLength"], i, bv.get("buffer")))
    for vi in sorted(bild_views):
        o0, e0, _, b0 = next(x for x in bereiche if x[2] == vi)
        for o1, e1, j, b1 in bereiche:
            if j != vi and b1 == b0 and o1 < e0 and o0 < e1:
                s.f("VIEW_UEBERLAPPUNG", "Bilddaten (bufferViews[%d]) ueberlappen bufferViews[%d] -- "
                    "Geometrie und Bild teilen sich Bytes (Offsets falsch)." % (vi, j))
                break

    # ---- textures / samplers
    for i, t in enumerate(textures):
        src = t.get("source")
        ext = t.get("extensions") or {}
        alt_src = [v.get("source") for v in ext.values() if isinstance(v, dict) and "source" in v]
        if src is None and not alt_src:
            s.w("TEX_OHNE_BILD", "textures[%d] hat keine Bildquelle." % i)
        for q in ([src] if src is not None else []) + alt_src:
            if not _idx_ok(images, q):
                s.f("TEX_BILD", "textures[%d] verweist auf images[%r], das es nicht gibt." % (i, q))
        if "sampler" in t and not _idx_ok(samplers, t["sampler"]):
            s.f("TEX_SAMPLER", "textures[%d].sampler=%r gibt es nicht." % (i, t["sampler"]))

    # ---- materials: Textur-Indizes + benoetigte UV-Sets
    mat_uv = {}
    for mi, m in enumerate(materials):
        sets = set()
        for slot, info in _textur_slots(m):
            ti = info.get("index")
            if not _idx_ok(textures, ti):
                s.f("MAT_TEX", "materials[%d].%s verweist auf textures[%r], das es nicht gibt." % (mi, slot, ti))
            sets.add(int(info.get("texCoord", 0) or 0))
        mat_uv[mi] = sets

    # ---- meshes: Attribute, Material, UV vorhanden
    for mi, me in enumerate(meshes):
        for pi, p in enumerate(me.get("primitives", [])):
            attrs = p.get("attributes", {})
            if "POSITION" not in attrs:
                s.f("PRIM_POS", "meshes[%d].primitives[%d] ohne POSITION." % (mi, pi))
            for name, ai in attrs.items():
                if not _idx_ok(accs, ai):
                    s.f("PRIM_ACC", "meshes[%d].primitives[%d].%s -> accessors[%r] fehlt." % (mi, pi, name, ai))
            if "indices" in p and not _idx_ok(accs, p["indices"]):
                s.f("PRIM_IDX", "meshes[%d].primitives[%d].indices -> accessors[%r] fehlt." % (mi, pi, p["indices"]))
            if "indices" in p and _idx_ok(accs, p["indices"]) and "POSITION" in attrs and _idx_ok(accs, attrs["POSITION"]):
                ia = accs[p["indices"]]
                if ia.get("componentType") not in (5121, 5123, 5125):
                    s.f("PRIM_IDX_TYP", "meshes[%d].primitives[%d]: Index-Typ %r ungueltig." % (mi, pi, ia.get("componentType")))
                mx = ia.get("max")
                if isinstance(mx, list) and mx and mx[0] >= accs[attrs["POSITION"]].get("count", 0):
                    s.f("PRIM_IDX_BEREICH", "meshes[%d].primitives[%d]: Index %d >= Vertexanzahl %d."
                        % (mi, pi, mx[0], accs[attrs["POSITION"]].get("count", 0)))
            if "material" in p:
                ma = p["material"]
                if not _idx_ok(materials, ma):
                    s.f("PRIM_MAT", "meshes[%d].primitives[%d].material=%r gibt es nicht." % (mi, pi, ma))
                else:
                    for uv in sorted(mat_uv.get(ma, ())):
                        if "TEXCOORD_%d" % uv not in attrs:
                            s.f("PRIM_UV_FEHLT", "meshes[%d].primitives[%d]: Material %d braucht TEXCOORD_%d, "
                                "das Attribut fehlt (UVs verloren)." % (mi, pi, ma, uv))

    # ---- Szene / Knoten
    nodes = g.get("nodes", [])
    for i, n in enumerate(nodes):
        if "mesh" in n and not _idx_ok(meshes, n["mesh"]):
            s.f("NODE_MESH", "nodes[%d].mesh=%r gibt es nicht." % (i, n["mesh"]))
        for c in n.get("children", []):
            if not _idx_ok(nodes, c):
                s.f("NODE_KIND", "nodes[%d].children enthaelt %r (gibt es nicht)." % (i, c))
    for i, sc in enumerate(g.get("scenes", [])):
        for n in sc.get("nodes", []):
            if not _idx_ok(nodes, n):
                s.f("SZENE_NODE", "scenes[%d].nodes enthaelt %r (gibt es nicht)." % (i, n))
    if meshes and not g.get("scenes"):
        s.w("KEINE_SZENE", "Keine scenes -- manche Importer zeigen dann nichts an.")


def ausrichtung(daten):
    """Expliziter 4-Byte-Bericht fuer den BIN-Chunk (fuer Dry-Run/Bericht).

    -> {"ok", "bin_laenge", "bin_rest4", "views", "views_schief", "accessoren_schief"}
    bufferView-Starts muessen fuer Vertex-/Indexdaten auf 4 Byte liegen; jeder Accessor
    auf seiner Komponentengroesse; der BIN-Chunk selbst ist ein Vielfaches von 4.
    """
    try:
        g, binteil = glbmod.lies_glb(daten)
    except glbmod.GlbFehler as e:
        return {"ok": False, "fehler": str(e)}
    views = g.get("bufferViews", [])
    bild_views = {im.get("bufferView") for im in g.get("images", [])}
    schief_v = [i for i, v in enumerate(views) if i not in bild_views and v.get("byteOffset", 0) % 4]
    schief_a = []
    for i, a in enumerate(g.get("accessors", [])):
        vi = a.get("bufferView")
        k = KOMP_GROESSE.get(a.get("componentType"), 1)
        if isinstance(vi, int) and 0 <= vi < len(views):
            if (views[vi].get("byteOffset", 0) + a.get("byteOffset", 0)) % k:
                schief_a.append(i)
    bl = len(binteil or b"")  # Chunk-Laenge inkl. Auffuellung (lies_glb lehnt %4 != 0 schon ab)
    return {"ok": not schief_v and not schief_a and bl % 4 == 0, "bin_laenge": bl,
            "bin_rest4": bl % 4, "views": len(views), "views_schief": schief_v,
            "accessoren_schief": schief_a}


def _textur_slots(m):
    """(slotname, textureInfo) aller Texturen eines Materials, inkl. Erweiterungen."""
    pbr = m.get("pbrMetallicRoughness") or {}
    for slot in ("baseColorTexture", "metallicRoughnessTexture"):
        if isinstance(pbr.get(slot), dict):
            yield slot, pbr[slot]
    for slot in ("normalTexture", "occlusionTexture", "emissiveTexture"):
        if isinstance(m.get(slot), dict):
            yield slot, m[slot]
    for en, ev in (m.get("extensions") or {}).items():
        if isinstance(ev, dict):
            for k, v in ev.items():
                if k.endswith("Texture") and isinstance(v, dict) and "index" in v:
                    yield "%s.%s" % (en, k), v


def _dekodiere(roh, i, s):
    try:
        from PIL import Image
    except ImportError:
        return
    try:
        with Image.open(io.BytesIO(roh)) as im:
            im.load()
    except Exception as e:  # noqa: BLE001
        s.f("BILD_DEKODIEREN", "images[%d] laesst sich nicht dekodieren: %s" % (i, e))
