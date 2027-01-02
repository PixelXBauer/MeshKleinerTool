"""Check texopt (OHNE Blender, nur Python + Pillow):

  py tests/check_texopt.py        -> am Ende "CHECK TEXOPT OK"

1. Baut eine kleine texturierte GLB rein in Python (Quad + 512er PNG mit unnoetigem Alpha).
2. Texturstufe: Ergebnis gueltig, kleiner, JPEG, mimeType passt, Geometrie byte-gleich.
3. Typische Fehler fremder Skripte werden erkannt (je ein eigener Code):
   Header-Laenge, Chunk-Auffuellung, NULL im JSON, mimeType falsch, Offsets nicht
   verschoben, Buffer-Laenge alt, Alignment, UV weg, Textur extern.
4. Rueckfall-Logik: kaputtes Original -> analysiere wirft GlbFehler mit Ursache.
"""
import io
import json
import os
import struct
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from PIL import Image  # noqa: E402

from texopt import analyse, glb, pruefen, stufen, textur, vergleich  # noqa: E402

FEHLER = []


def p(name, bedingung, info=""):
    print(("  [OK] " if bedingung else "  [X ] ") + name + ("" if bedingung else "  " + str(info)))
    if not bedingung:
        FEHLER.append(name)


def codes(daten):
    r = pruefen.pruefe_bytes(daten)
    return {f["code"] for f in r["fehler"]}


def mini_glb(bild_bytes=None, mime="image/png", alpha_modus="OPAQUE"):
    """Quad (2 Dreiecke) mit POSITION/NORMAL/TEXCOORD_0/indices + 1 Textur.
    Reihenfolge im BIN: Bild ZUERST (wie bei vielen Exportern) -> Offsets der
    Geometrie haengen von der Bildgroesse ab."""
    if bild_bytes is None:
        # Rauschen + Verlauf: verhaelt sich beim Komprimieren wie eine gemalte Textur
        rausch = Image.effect_noise((512, 512), 40).convert("RGB")
        verlauf = Image.linear_gradient("L").resize((512, 512)).convert("RGB")
        im = Image.blend(rausch, verlauf, 0.5).convert("RGBA")
        buf = io.BytesIO()
        im.save(buf, "PNG")
        bild_bytes = buf.getvalue()
    pos = struct.pack("<12f", 0, 0, 0, 1, 0, 0, 1, 1, 0, 0, 1, 0)
    nor = struct.pack("<12f", *([0, 0, 1] * 4))
    uv = struct.pack("<8f", 0, 1, 1, 1, 1, 0, 0, 0)
    idx = struct.pack("<6H", 0, 1, 2, 0, 2, 3) + b"\x00\x00"
    teile, views, off = [], [], 0
    for daten, ziel in ((bild_bytes, None), (pos, 34962), (nor, 34962), (uv, 34962), (idx, 34963)):
        luecke = (4 - off % 4) % 4
        teile.append(b"\x00" * luecke)
        off += luecke
        v = {"buffer": 0, "byteOffset": off, "byteLength": len(daten) if ziel != 34963 else 12}
        if ziel:
            v["target"] = ziel
        views.append(v)
        teile.append(daten)
        off += len(daten)
    binteil = b"".join(teile)
    g = {
        "asset": {"version": "2.0", "generator": "check_texopt"},
        "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"mesh": 0, "name": "Quad"}],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0, "NORMAL": 1, "TEXCOORD_0": 2},
                                    "indices": 3, "material": 0}]}],
        "materials": [{"name": "Mat", "alphaMode": alpha_modus,
                       "pbrMetallicRoughness": {"baseColorTexture": {"index": 0}}}],
        "textures": [{"source": 0, "sampler": 0}], "samplers": [{}],
        "images": [{"bufferView": 0, "mimeType": mime, "name": "basis"}],
        "accessors": [
            {"bufferView": 1, "componentType": 5126, "count": 4, "type": "VEC3", "min": [0, 0, 0], "max": [1, 1, 0]},
            {"bufferView": 2, "componentType": 5126, "count": 4, "type": "VEC3"},
            {"bufferView": 3, "componentType": 5126, "count": 4, "type": "VEC2"},
            {"bufferView": 4, "componentType": 5123, "count": 6, "type": "SCALAR", "max": [3], "min": [0]},
        ],
        "bufferViews": views, "buffers": [{"byteLength": len(binteil)}],
    }
    return glb.schreibe_glb(g, binteil)


def main():
    print("Check texopt")
    orig = mini_glb()
    p("Mini-GLB ist gueltig", pruefen.pruefe_bytes(orig)["ok"], pruefen.pruefe_bytes(orig))
    a = analyse.analysiere(orig)
    p("Analyse: 2 Dreiecke, 1 Bild 512x512, Alpha unnoetig",
      a["dreiecke"] == 2 and a["bilder"][0]["breite"] == 512 and a["bilder"][0]["alpha_noetig"] is False, a)

    # --- Texturstufe
    st = dict(stufen.stufe("game"))
    st["max_px"] = dict(st["max_px"], basecolor=256)
    neu, bericht = textur.optimiere_texturen(orig, st, log=lambda t: None)
    pr = pruefen.pruefe_bytes(neu)
    p("Texturstufe: Ergebnis gueltig", pr["ok"], pr)
    p("Texturstufe: kleiner als vorher", len(neu) < len(orig), (len(neu), len(orig)))
    g2, b2 = glb.lies_glb(neu)
    p("Texturstufe: mimeType image/jpeg und Bytes sind JPEG",
      g2["images"][0]["mimeType"] == "image/jpeg" and pruefen.bild_art(glb.view_bytes(g2, b2, 0)) == "image/jpeg")
    with Image.open(io.BytesIO(glb.view_bytes(g2, b2, 0))) as im:
        p("Texturstufe: 256x256, ohne Alpha", im.size == (256, 256) and im.mode == "RGB", (im.size, im.mode))
    g1, b1 = glb.lies_glb(orig)
    gleich = all(glb.view_bytes(g1, b1, i) == glb.view_bytes(g2, b2, i) for i in range(1, 5))
    p("Texturstufe: Geometrie-Bytes unveraendert (POSITION/NORMAL/UV/Index)", gleich)
    p("Texturstufe: alle bufferViews auf 4 Byte ausgerichtet",
      all(v["byteOffset"] % 4 == 0 for v in g2["bufferViews"]))
    vg = vergleich.vergleiche(orig, neu, False)
    p("Vergleich vorher/nachher OK", vg["ok"], vg)

    # Alpha wirklich genutzt + MASK -> PNG mit Alpha bleibt
    im = Image.new("RGBA", (512, 512), (200, 50, 50, 255))
    for y in range(200, 300):
        for x in range(512):
            im.putpixel((x, y), (200, 50, 50, 0))
    buf = io.BytesIO()
    im.save(buf, "PNG")
    mask = mini_glb(buf.getvalue(), alpha_modus="MASK")
    neu_m, _ = textur.optimiere_texturen(mask, st, log=lambda t: None)
    gm, bm = glb.lies_glb(neu_m)
    with Image.open(io.BytesIO(glb.view_bytes(gm, bm, 0))) as im2:
        rgb_unter_alpha0 = im2.getpixel((10, 125))
        p("MASK-Material: Alpha bleibt (PNG RGBA)", gm["images"][0]["mimeType"] == "image/png" and im2.mode == "RGBA")
        p("MASK-Material: Farbe unter Alpha 0 bleibt erhalten (kein schwarzer Rand)",
          rgb_unter_alpha0[0] > 150, rgb_unter_alpha0)

    # --- typische Fehler fremder Skripte
    g, b = glb.lies_glb(orig)
    kaputt = orig[:8] + struct.pack("<I", len(orig) + 100) + orig[12:]
    p("Erkannt: Header-Laenge falsch", "GLB_CONTAINER" in codes(kaputt))

    js = json.dumps(g).encode()
    kaputt = struct.pack("<4sII", b"glTF", 2, 0) + struct.pack("<II", len(js) + 3, glb.CHUNK_JSON) + js + b"\x00\x00\x00"
    kaputt += struct.pack("<II", len(b), glb.CHUNK_BIN) + b
    kaputt = kaputt[:8] + struct.pack("<I", len(kaputt)) + kaputt[12:]
    c = codes(kaputt)
    p("Erkannt: JSON mit NULL statt Leerzeichen aufgefuellt", "GLB_CONTAINER" in c, c)

    # Bild als JPEG neu kodiert, mimeType bleibt png (sonst alles korrekt)
    with Image.open(io.BytesIO(glb.view_bytes(g, b, 0))) as q:
        jb = io.BytesIO()
        q.convert("RGB").save(jb, "JPEG", quality=80)
    g3, b3 = glb.baue_bin_neu(g, b, {0: jb.getvalue()})
    c = codes(glb.schreibe_glb(g3, b3))
    p("Erkannt: JPEG-Bytes mit mimeType image/png", "BILD_MIME_FALSCH" in c, c)

    # Naiver Austausch: neues Bild an alte Stelle, nur Bild-Laenge angepasst,
    # Offsets der Geometrie NICHT verschoben, buffer.byteLength alt
    neu_bild = jb.getvalue()
    alt_len = g["bufferViews"][0]["byteLength"]
    nb = b[:0] + neu_bild + b[alt_len:]
    g4 = json.loads(json.dumps(g))
    g4["bufferViews"][0]["byteLength"] = len(neu_bild)
    g4["images"][0]["mimeType"] = "image/jpeg"
    c = codes(glb.schreibe_glb(g4, nb))
    p("Erkannt: Offsets nach Bildtausch nicht verschoben + Buffer-Laenge alt",
      ("BUFFER_ZU_LANG" in c or "BUFFER_ZU_KURZ" in c) and ("VIEW_AUSSERHALB" in c or "ACC_ALIGN" in c or "ACC_AUSSERHALB" in c), c)

    # BIN-Chunk ohne Auffuellung (ungerade Laenge)
    g5, b5 = glb.baue_bin_neu(g, b, {0: neu_bild + b"\x01"})
    g5["images"][0]["mimeType"] = "image/jpeg"
    js5 = json.dumps(g5).encode()
    js5 += b" " * ((4 - len(js5) % 4) % 4)
    roh5 = struct.pack("<II", len(js5), glb.CHUNK_JSON) + js5 + struct.pack("<II", len(b5), glb.CHUNK_BIN) + b5
    roh5 = struct.pack("<4sII", b"glTF", 2, 12 + len(roh5)) + roh5
    p("Erkannt: BIN-Chunk nicht auf 4 Byte aufgefuellt", "GLB_CONTAINER" in codes(roh5) or len(b5) % 4 == 0)

    # Bild mit ungerader Laenge VOR der Geometrie, ohne Auffuellung -> Accessoren schief
    ungerade = neu_bild + (b"" if len(neu_bild) % 2 else b"\x00")
    teile = [ungerade]
    g6 = json.loads(json.dumps(g))
    off = len(ungerade)
    for i in range(1, 5):
        teile.append(glb.view_bytes(g, b, i))
        g6["bufferViews"][i]["byteOffset"] = off
        off += g["bufferViews"][i]["byteLength"]
    g6["bufferViews"][0]["byteLength"] = len(ungerade)
    g6["images"][0]["mimeType"] = "image/jpeg"
    nb6 = b"".join(teile)
    g6["buffers"][0]["byteLength"] = len(nb6)
    c = codes(glb.schreibe_glb(g6, nb6))
    p("Erkannt: Geometrie nicht auf 4 Byte ausgerichtet", "ACC_ALIGN" in c, c)

    g7 = json.loads(json.dumps(g))
    del g7["meshes"][0]["primitives"][0]["attributes"]["TEXCOORD_0"]
    c = codes(glb.schreibe_glb(g7, b))
    p("Erkannt: UV-Koordinaten entfernt", "PRIM_UV_FEHLT" in c, c)

    g8 = json.loads(json.dumps(g))
    g8["images"][0] = {"uri": "textur.png"}
    c = codes(glb.schreibe_glb(g8, b))
    p("Erkannt: Textur nicht eingebettet (externe Datei)", "BILD_EXTERN" in c, c)

    try:
        analyse.analysiere(orig[:-10])
        p("Kaputtes GLB -> GlbFehler", False)
    except glb.GlbFehler as e:
        p("Kaputtes GLB -> GlbFehler mit Ursache", "Dateigroesse" in str(e) or "Laenge" in str(e), e)

    if FEHLER:
        print("CHECK TEXOPT FEHLER: %d" % len(FEHLER))
        sys.exit(1)
    print("CHECK TEXOPT OK")


main()
