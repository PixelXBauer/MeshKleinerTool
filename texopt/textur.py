"""Texturstufe: eingebettete Bilder verkleinern und neu kodieren -- OHNE Blender.

Ablauf je Bild (nur PNG/JPEG; WebP/KTX2 bleiben unangetastet):
  1. Rolle bestimmen (basecolor/normal/orm/emissive/andere) und ob Alpha noetig ist
     (nur basecolor in Material mit alphaMode MASK/BLEND, oder unbekannte Nutzung).
  2. Dekodieren, ggf. auf max_px der Stufe verkleinern (nie vergroessern,
     Seitenverhaeltnis bleibt, Lanczos). Normal-Maps danach neu normalisieren.
  3. Alpha-Kanal entfernen, wenn nicht noetig oder ueberall 255.
  4. Kodieren: Alpha -> PNG, sonst JPEG (Qualitaet/Subsampling der Stufe).
  5. Nur uebernehmen, wenn das Ergebnis KLEINER ist als vorher.
Danach wird der BIN-Chunk komplett neu aufgebaut (glb.baue_bin_neu) und der
mimeType passend zu den NEUEN Bytes gesetzt. Alles andere (Accessoren,
Materialien, UVs, Animationen, Erweiterungen) bleibt byte-gleich.
"""
import base64
import io
import os

from . import glb as glbmod
from .analyse import bild_rollen
from .pruefen import bild_art
from .stufen import gruppe, haupt_rolle


def _pil():
    try:
        from PIL import Image
        return Image
    except ImportError:
        raise RuntimeError("Pillow fehlt. Einmalig installieren:  py -3.10 -m pip install pillow")


def _einbetten(gltf, binteil, basis_ordner, log):
    """data-URI- und externe Bilder (relativ zur Quelldatei) in den BIN-Chunk holen."""
    for i, im in enumerate(list(gltf.get("images", []))):
        if "bufferView" in im or "uri" not in im:
            continue
        uri = str(im["uri"])
        roh = None
        if uri.startswith("data:"):
            try:
                roh = base64.b64decode(uri.split(",", 1)[1])
            except Exception:  # noqa: BLE001
                roh = None
        elif basis_ordner:
            from urllib.parse import unquote
            pfad = os.path.join(basis_ordner, unquote(uri))
            if os.path.isfile(pfad):
                with open(pfad, "rb") as fh:
                    roh = fh.read()
        if not roh:
            log("  Bild %d: externe Quelle %r nicht lesbar -- bleibt wie es ist." % (i, uri[:60]))
            continue
        gltf, binteil, vi = glbmod.neue_view(gltf, binteil, roh)
        im2 = gltf["images"][i]
        im2.pop("uri", None)
        im2["bufferView"] = vi
        im2["mimeType"] = bild_art(roh) if bild_art(roh) != "unbekannt" else "image/png"
        log("  Bild %d: eingebettet (%d KB)." % (i, len(roh) // 1024))
    return gltf, binteil


def _normal_neu_normalisieren(im):
    """Nach dem Verkleinern sind Normalen kuerzer als 1 -> wieder auf Laenge 1 bringen."""
    try:
        import numpy as np
    except ImportError:
        return im
    Image = _pil()
    a = np.asarray(im.convert("RGB"), dtype=np.float32) / 127.5 - 1.0
    laenge = np.sqrt((a * a).sum(axis=2, keepdims=True))
    a = a / np.maximum(laenge, 1e-6)
    b = np.clip((a + 1.0) * 127.5 + 0.5, 0, 255).astype(np.uint8)
    return Image.fromarray(b, "RGB")


def _vorbereiten(im, alpha_behalten):
    """Bildmodus normalisieren: 8 Bit, RGB/RGBA/L/LA."""
    m = im.mode
    if m in ("I;16", "I;16B", "I;16L", "I"):
        im = im.point(lambda v: v * (1.0 / 256.0)).convert("L")
        m = "L"
    elif m == "F":
        im = im.convert("L")
        m = "L"
    elif m == "P":
        im = im.convert("RGBA" if "transparency" in im.info else "RGB")
        m = im.mode
    elif m in ("CMYK", "YCbCr", "LAB", "HSV", "1"):
        im = im.convert("RGB")
        m = "RGB"
    elif m == "PA":
        im = im.convert("RGBA")
        m = "RGBA"
    if not alpha_behalten:
        if m == "RGBA":
            im = im.convert("RGB")
        elif m == "LA":
            im = im.convert("L")
    return im


def _kodieren(im, als_png, q, subsampling):
    buf = io.BytesIO()
    if als_png:
        im.save(buf, format="PNG", compress_level=9)
        return buf.getvalue(), "image/png"
    if im.mode not in ("RGB", "L"):
        im = im.convert("RGB")
    kw = {"format": "JPEG", "quality": int(q), "optimize": True}
    if im.mode == "RGB":
        kw["subsampling"] = int(subsampling)
    im.save(buf, **kw)
    return buf.getvalue(), "image/jpeg"


def optimiere_bild(roh, rolle, alpha_noetig, st, nur_skalieren=False):
    """Ein Bild verarbeiten. Gibt (neue_bytes_oder_None, mime, info) zurueck.

    None = Bild bleibt BYTE-GLEICH (info["grund"] sagt warum).
    Formatwahl nach Gruppe (stufen.gruppe): farbe -> st["format"]["farbe"],
    daten -> st["format"]["daten"], andere -> Format bleibt.
      png      verlustfrei (Daten-Maps: keine JPEG-Artefakte auf Normal/Roughness)
      jpeg     verlustbehaftet mit st["jpeg"][rolle]
      original Format bleibt; nur angefasst, wenn verkleinert werden muss
    Ein JPEG wird nie zu PNG "aufgeblasen" (Artefakte sind schon drin): bleibt JPEG.
    nur_skalieren=True (sicherer Modus) erzwingt "original".
    Hochskalieren gibt es nie.
    """
    Image = _pil()
    alt_art = bild_art(roh)
    grp = gruppe(rolle)
    fmt = "original" if (nur_skalieren or grp == "andere") else st["format"][grp]
    grenze = int(st["max_px"].get(rolle, st["max_px"]["andere"]))
    with Image.open(io.BytesIO(roh)) as quelle:
        w, h = quelle.size
        info = {"vorher": [w, h], "nachher": [w, h], "alpha_entfernt": False, "gruppe": grp, "format": fmt}
        muss_kleiner = max(w, h) > grenze
        if not muss_kleiner and st.get("nur_groessere"):
            info["grund"] = "nicht groesser als Ziel (%d)" % grenze
            return None, alt_art, info
        if not muss_kleiner and fmt == "original":
            info["grund"] = "Format bleibt, nicht groesser als Ziel"
            return None, alt_art, info
        if not muss_kleiner and fmt == "png" and alt_art == "image/jpeg":
            info["grund"] = "JPEG bleibt (PNG brächte keine Qualitaet zurueck)"
            return None, alt_art, info
        quelle.load()
        hat_alpha = quelle.mode in ("RGBA", "LA", "PA") or (quelle.mode == "P" and "transparency" in quelle.info)
        alpha_genutzt = False
        if hat_alpha:
            lo, _ = quelle.convert("RGBA").getchannel("A").getextrema()
            alpha_genutzt = lo < 255
        alpha_behalten = hat_alpha and alpha_noetig and alpha_genutzt
        im = _vorbereiten(quelle.copy(), alpha_behalten)
    info["alpha_entfernt"] = bool(hat_alpha and not alpha_behalten)
    if muss_kleiner:
        f = grenze / float(max(w, h))
        nw, nh = max(1, int(round(w * f))), max(1, int(round(h * f)))
        if im.mode in ("RGBA", "LA"):
            # Farbe und Alpha GETRENNT skalieren: Pillow rechnet RGBA sonst vormultipliziert
            # und setzt die Farbe unter Alpha 0 auf Schwarz -> dunkle Raender an Masken.
            farbe = im.convert("RGB" if im.mode == "RGBA" else "L").resize((nw, nh), Image.LANCZOS)
            alpha = im.getchannel("A").resize((nw, nh), Image.LANCZOS)
            farbe.putalpha(alpha)
            im = farbe
        else:
            im = im.resize((nw, nh), Image.LANCZOS)
        if rolle == "normal" and im.mode in ("RGB", "RGBA"):
            im = _normal_neu_normalisieren(im)
    info["nachher"] = list(im.size)
    if alpha_behalten:
        als_png = True
    elif fmt == "png":
        als_png = alt_art == "image/png"   # JPEG-Quelle bleibt JPEG (s. o.)
    elif fmt == "jpeg":
        als_png = False
    else:
        als_png = alt_art == "image/png"
    q = st["jpeg"].get(rolle, 90)
    sub = st["subsampling"].get(rolle, 0)
    neu, mime = _kodieren(im, als_png, q, sub)
    return neu, mime, info


def optimiere_texturen(daten, st, basis_ordner=None, nur_skalieren=False, log=print):
    """GLB-Bytes -> (neue GLB-Bytes, Bericht-Liste). Wirft bei kaputter Eingabe."""
    _pil()  # ohne Pillow sofort mit klarer Meldung abbrechen
    gltf, binteil = glbmod.lies_glb(daten)
    gltf, binteil = _einbetten(gltf, binteil, basis_ordner, log)
    rollen = bild_rollen(gltf)
    ersatz = {}
    mime_neu = {}
    gesehen = {}
    bericht = []
    for i, im in enumerate(gltf.get("images", [])):
        name = im.get("name") or ("Bild %d" % i)
        if "bufferView" not in im:
            bericht.append({"bild": name, "aktion": "uebersprungen (nicht eingebettet)"})
            continue
        if im["bufferView"] in gesehen:
            erster = gesehen[im["bufferView"]]
            if erster in mime_neu:
                mime_neu[i] = mime_neu[erster]
            bericht.append({"bild": name, "aktion": "teilt Daten mit Bild %d (dort behandelt)" % erster})
            continue
        gesehen[im["bufferView"]] = i
        roh = glbmod.view_bytes(gltf, binteil, im["bufferView"])
        art = bild_art(roh)
        r = rollen.get(i)
        if r is None:
            bericht.append({"bild": name, "aktion": "uebersprungen (von keinem Material genutzt)", "bytes": len(roh)})
            continue
        if art not in ("image/png", "image/jpeg"):
            bericht.append({"bild": name, "aktion": "uebersprungen (%s)" % art, "bytes": len(roh)})
            continue
        rolle = haupt_rolle(r["rollen"])
        try:
            neu, mime, info = optimiere_bild(roh, rolle, r["alpha_noetig"], st, nur_skalieren)
        except Exception as e:  # noqa: BLE001 -- ein Bild darf nicht alles stoppen
            bericht.append({"bild": name, "aktion": "Fehler beim Dekodieren: %s -- Original bleibt" % e})
            continue
        eintrag = {"bild": name, "rolle": rolle, "gruppe": info.get("gruppe"), "format_regel": info.get("format"),
                   "vorher_px": info["vorher"], "nachher_px": info["nachher"],
                   "vorher_format": art, "vorher_bytes": len(roh)}
        if neu is not None and len(neu) < len(roh) and bild_art(neu) == mime:
            ersatz[im["bufferView"]] = neu
            mime_neu[i] = mime
            eintrag.update({"nachher_format": mime, "nachher_bytes": len(neu),
                            "alpha_entfernt": info["alpha_entfernt"], "aktion": "optimiert"})
            log("  %s [%s]: %dx%d %s %d KB -> %dx%d %s %d KB" % (
                name, rolle, info["vorher"][0], info["vorher"][1], art.split("/")[1], len(roh) // 1024,
                info["nachher"][0], info["nachher"][1], mime.split("/")[1], len(neu) // 1024))
        else:
            grund = info.get("grund") or "neu waere nicht kleiner"
            eintrag.update({"nachher_px": info["vorher"], "nachher_format": art, "nachher_bytes": len(roh),
                            "aktion": "unveraendert (%s)" % grund})
            log("  %s [%s]: unveraendert (%s)." % (name, rolle, grund))
        bericht.append(eintrag)
    # Mehrere Bilder koennen dieselbe bufferView teilen -> nur einheitlich ersetzen.
    neu_gltf, neu_bin = glbmod.baue_bin_neu(gltf, binteil, ersatz)
    for i, mime in mime_neu.items():
        neu_gltf["images"][i]["mimeType"] = mime
    return glbmod.schreibe_glb(neu_gltf, neu_bin), bericht
