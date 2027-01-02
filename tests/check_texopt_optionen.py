"""Check der Godot-/Hero-Optionen von texopt (OHNE Blender; trimesh optional):

  py tests/check_texopt_optionen.py      -> am Ende "CHECK TEXOPT OPTIONEN OK"

1. Einstellungen: Preset < Config < CLI, Validierung (Formate, Qualitaet, Pixel, Tippfehler).
2. Gruppen: Albedo -> JPEG mit gewaehlter Qualitaet, Normal/ORM -> verlustfrei PNG
   (Pixel exakt gleich, wenn nicht verkleinert werden muss), "original" laesst Bytes gleich.
3. Max-Aufloesung je Gruppe, nie hochskalieren, --nur-groessere laesst kleine Bilder byte-gleich.
4. 4-Byte-Bericht (pruefen.ausrichtung) + trimesh-Gegenpruefung (wenn installiert).
5. CLI: --dry-run schreibt nichts, Bericht steht im Log; "alle" verarbeitet einen Ordner.
"""
import io
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile

HIER = os.path.dirname(os.path.abspath(__file__))
WURZEL = os.path.dirname(HIER)
sys.path.insert(0, WURZEL)

from PIL import Image  # noqa: E402

from texopt import glb, pruefen, stufen, textur, trimesh_pruefung  # noqa: E402

FEHLER = []


def p(name, ok, info=""):
    print(("  [OK] " if ok else "  [X ] ") + name + ("" if ok else "  " + str(info)[:400]))
    if not ok:
        FEHLER.append(name)


def png(w, h, seed, modus="RGB"):
    rausch = Image.effect_noise((w, h), 30 + seed).convert("RGB")
    verlauf = Image.linear_gradient("L").resize((w, h)).convert("RGB")
    im = Image.blend(rausch, verlauf, 0.5).convert(modus)
    b = io.BytesIO()
    im.save(b, "PNG")
    return b.getvalue()


def glb_mit(bilder):
    """Quad + Material mit baseColor/normal/metallicRoughness aus `bilder` (Liste von PNG-Bytes, 3 Stueck)."""
    pos = struct.pack("<12f", 0, 0, 0, 1, 0, 0, 1, 1, 0, 0, 1, 0)
    nor = struct.pack("<12f", *([0, 0, 1] * 4))
    uv = struct.pack("<8f", 0, 1, 1, 1, 1, 0, 0, 0)
    idx = struct.pack("<6H", 0, 1, 2, 0, 2, 3)
    teile, views, off = [], [], 0
    for d in [pos, nor, uv, idx] + bilder:
        luecke = (4 - off % 4) % 4
        teile.append(b"\x00" * luecke)
        off += luecke
        views.append({"buffer": 0, "byteOffset": off, "byteLength": len(d)})
        teile.append(d)
        off += len(d)
    binteil = b"".join(teile)
    g = {
        "asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"mesh": 0}],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0, "NORMAL": 1, "TEXCOORD_0": 2}, "indices": 3, "material": 0}]}],
        "materials": [{"name": "M", "pbrMetallicRoughness": {"baseColorTexture": {"index": 0},
                                                             "metallicRoughnessTexture": {"index": 2}},
                       "normalTexture": {"index": 1}}],
        "textures": [{"source": 0}, {"source": 1}, {"source": 2}],
        "images": [{"bufferView": 4 + i, "mimeType": "image/png", "name": n} for i, n in enumerate(("albedo", "normal", "orm"))],
        "accessors": [
            {"bufferView": 0, "componentType": 5126, "count": 4, "type": "VEC3", "min": [0, 0, 0], "max": [1, 1, 0]},
            {"bufferView": 1, "componentType": 5126, "count": 4, "type": "VEC3"},
            {"bufferView": 2, "componentType": 5126, "count": 4, "type": "VEC2"},
            {"bufferView": 3, "componentType": 5123, "count": 6, "type": "SCALAR", "max": [3], "min": [0]}],
        "bufferViews": views, "buffers": [{"byteLength": len(binteil)}],
    }
    return glb.schreibe_glb(g, binteil)


def bild(daten, i):
    g, b = glb.lies_glb(daten)
    roh = glb.view_bytes(g, b, g["images"][i]["bufferView"])
    return roh, g["images"][i]["mimeType"]


def lauf(args):
    r = subprocess.run([sys.executable, os.path.join(WURZEL, "texopt_datei.py")] + args,
                       capture_output=True, text=True, encoding="utf-8", errors="replace",
                       env=dict(os.environ, TEXOPT_BLENDER=os.path.join(WURZEL, "gibt_es_nicht.exe")))
    for z in reversed(r.stdout.splitlines()):
        if z.startswith("ERGEBNIS_JSON "):
            return json.loads(z[len("ERGEBNIS_JSON "):]), r.stdout
    return {"ok": False, "fehler": "keine Antwort"}, r.stdout + r.stderr


def main():
    print("Check texopt Optionen")
    # ---- 1. Einstellungen
    st = stufen.baue("godot")
    p("Preset godot: Farbe jpeg q90, Daten png, 2048", st["format"] == {"farbe": "jpeg", "daten": "png"}
      and st["jpeg"]["basecolor"] == 90 and st["max_px"]["normal"] == 2048)
    st = stufen.baue("godot", {"max_px": 1024, "farbe_qualitaet": 80, "daten_format": "original", "daten_max": 512})
    p("CLI ueberschreibt Preset (max_px, Qualitaet, Daten-Format, Daten-Max)",
      st["max_px"]["basecolor"] == 1024 and st["max_px"]["normal"] == 512 and st["jpeg"]["emissive"] == 80
      and st["format"]["daten"] == "original")
    for falsch, wort in (({"farbe_format": "webp"}, "farbe_format"), ({"farbe_qualitaet": 0}, "1..100"),
                         ({"max_px": 5}, "16..16384"), ({"ziel_tris": -1}, "negativ")):
        try:
            stufen.baue("godot", falsch)
            p("ungueltig abgelehnt: %s" % falsch, False)
        except ValueError as e:
            p("ungueltig abgelehnt: %s" % falsch, wort in str(e), e)
    tmp = tempfile.mkdtemp(prefix="texopt_opt_")
    try:
        cfg = os.path.join(tmp, "c.json")
        with open(cfg, "w", encoding="utf-8") as fh:
            json.dump({"_kommentar": "x", "stufe": "godot", "farbe_qualitaet": 77, "max_pxx": 1}, fh)
        try:
            stufen.lies_config(cfg)
            p("Config mit Tippfehler abgelehnt", False)
        except ValueError as e:
            p("Config mit Tippfehler abgelehnt (max_pxx)", "max_pxx" in str(e), e)

        # ---- 2./3. Gruppen + Aufloesung
        orig = glb_mit([png(1024, 1024, 1), png(1024, 1024, 2), png(512, 512, 3)])
        st = stufen.baue("godot", {"max_px": 512, "farbe_qualitaet": 85})
        neu, ber = textur.optimiere_texturen(orig, st, log=lambda t: None)
        a_roh, a_mime = bild(neu, 0)
        n_roh, n_mime = bild(neu, 1)
        o_roh, o_mime = bild(neu, 2)
        p("Albedo -> image/jpeg 512x512", a_mime == "image/jpeg" and Image.open(io.BytesIO(a_roh)).size == (512, 512))
        p("Normal -> image/png 512x512 (verlustfrei)", n_mime == "image/png" and Image.open(io.BytesIO(n_roh)).size == (512, 512))
        o_alt, _ = bild(orig, 2)
        p("ORM 512 <= Ziel, PNG-Regel: bleibt PNG, Pixel identisch",
          o_mime == "image/png" and Image.open(io.BytesIO(o_roh)).convert("RGB").tobytes() == Image.open(io.BytesIO(o_alt)).convert("RGB").tobytes())
        p("Ergebnis gueltig (Struktur)", pruefen.pruefe_bytes(neu)["ok"], pruefen.pruefe_bytes(neu))
        # nie hochskalieren
        st = stufen.baue("godot", {"max_px": 4096})
        neu2, _ = textur.optimiere_texturen(orig, st, log=lambda t: None)
        p("max 4096 bei 1024er Bildern: nichts wird groesser", all(
            Image.open(io.BytesIO(bild(neu2, i)[0])).size[0] <= 1024 for i in range(3)))
        # nur groessere
        st = stufen.baue("godot", {"max_px": 1024, "nur_groessere": True})
        neu3, ber3 = textur.optimiere_texturen(orig, st, log=lambda t: None)
        p("--nur-groessere: alle Bilder <= Ziel bleiben byte-gleich",
          all(bild(neu3, i)[0] == bild(orig, i)[0] for i in range(3)), ber3)
        # original
        st = stufen.baue("godot", {"max_px": 512, "farbe_format": "original", "daten_format": "original"})
        neu4, _ = textur.optimiere_texturen(orig, st, log=lambda t: None)
        p("Format original: Albedo bleibt PNG (nur verkleinert)", bild(neu4, 0)[1] == "image/png"
          and Image.open(io.BytesIO(bild(neu4, 0)[0])).size == (512, 512))
        # Daten jpeg auf Wunsch
        st = stufen.baue("godot", {"max_px": 512, "daten_format": "jpeg", "daten_qualitaet": 95})
        neu5, _ = textur.optimiere_texturen(orig, st, log=lambda t: None)
        p("--daten-format jpeg: Normal wird JPEG", bild(neu5, 1)[1] == "image/jpeg")

        # ---- 4. Ausrichtung + trimesh
        au = pruefen.ausrichtung(neu)
        p("4-Byte-Bericht: OK, BIN %4 == 0", au["ok"] and au["bin_rest4"] == 0, au)
        g, b = glb.lies_glb(neu)
        g["bufferViews"][0]["byteOffset"] += 2  # absichtlich schief
        au2 = pruefen.ausrichtung(glb.schreibe_glb(g, b))
        p("4-Byte-Bericht erkennt schiefe View/Accessor", not au2["ok"] and 0 in au2["views_schief"], au2)
        if trimesh_pruefung.verfuegbar():
            t = trimesh_pruefung.pruefe(neu)
            p("trimesh: laedt, 2 Dreiecke, Bounds", t["ok"] and t["werte"]["dreiecke"] == 2 and t["werte"]["bounds"], t)
            t2 = trimesh_pruefung.pruefe(b"glTF kaputt")
            p("trimesh: Muell wird abgelehnt", not t2["ok"])
        else:
            print("  [--] trimesh nicht installiert -- 2 Pruefungen uebersprungen")

        # ---- 5. CLI dry-run + alle
        q = os.path.join(tmp, "held.glb")
        with open(q, "wb") as fh:
            fh.write(orig)
        d, log = lauf(["optimieren", q, "--stufe", "godot", "--max-px", "512", "--dry-run"])
        p("CLI --dry-run: ok, ziel_waere gesetzt, NICHTS geschrieben",
          d.get("ok") and d.get("dry_run") and d.get("ziel_waere") and not os.path.exists(os.path.join(tmp, "held_textur_klein")), d)
        p("CLI Bericht im Log: Datei/Dreiecke/4-Byte/Texturen mit mimeType",
          all(s in log for s in ("BERICHT held.glb", "Dreiecke", "BIN 4-Byte", "image/png", "image/jpeg")), log[-1500:])
        with open(cfg, "w", encoding="utf-8") as fh:
            json.dump({"stufe": "godot", "max_px": 512, "farbe_qualitaet": 80}, fh)
        shutil.copyfile(q, os.path.join(tmp, "held2.glb"))
        d, log = lauf(["alle", tmp, "--config", cfg])
        p("CLI alle + --config: 2 Dateien verkleinert", d.get("ok") and d.get("verkleinert") == 2, d)
        d2, _ = lauf(["alle", tmp, "--config", cfg, "--dry-run"])
        p("alle ignoriert *_textur_klein-Ordner (wieder 2 Dateien)", d2.get("anzahl") == 2, d2)
        d3, _ = lauf(["optimieren", q, "--farbe-qualitaet", "200"])
        p("CLI meldet ungueltige Qualitaet klar", d3.get("ok") is False and "1..100" in d3.get("fehler", ""), d3)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    if FEHLER:
        print("CHECK TEXOPT OPTIONEN FEHLER: %d" % len(FEHLER))
        sys.exit(1)
    print("CHECK TEXOPT OPTIONEN OK")


main()
