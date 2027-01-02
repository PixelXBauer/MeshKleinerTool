#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
texopt_datei.py -- Textured Mesh Optimizer (Reiter "Textur-Mesh kleiner").

Verkleinert BEREITS TEXTURIERTE GLB, ohne die Original-Datei anzufassen.
Laeuft mit normalem Python 3.10+ (+ Pillow, optional trimesh). Blender wird nur
fuer Geometrie, Re-Import-Pruefung und Vorschau gestartet.

Befehle:
  py texopt_datei.py analyse    <datei.glb>
  py texopt_datei.py pruefen    <datei.glb>                 Diagnose kaputter Dateien
  py texopt_datei.py optimieren <datei.glb>  [Optionen]     eine Datei
  py texopt_datei.py alle       <ordner>     [Optionen]     alle .glb eines Ordners

Optionen (optimieren/alle) -- Reihenfolge: Stufe < --config JSON < CLI:
  --stufe high|balanced|game|godot   Preset (godot = Albedo JPEG, Normal/ORM verlustfrei PNG, 2048)
  --config DATEI.json                dieselben Schluessel wie die Optionen (z. B. "farbe_qualitaet": 88)
  Texturen:
    --max-px N                       max. Kantenlaenge fuer ALLE Texturen (512/1024/2048/4096 ...)
    --farbe-max N / --daten-max N    getrennt fuer Albedo+Emissive bzw. Normal+ORM
    --farbe-format jpeg|png|original --farbe-qualitaet 1..100
    --daten-format png|jpeg|original --daten-qualitaet 1..100
    --nur-groessere                  nur Texturen anfassen, die GROESSER als das Ziel sind
                                     (alle anderen bleiben byte-gleich). Hochskaliert wird nie.
    --keine-textur                   Texturen gar nicht anfassen
  Geometrie (Blender):
    --geometrie                      doppelte Vertices + Reduktion nach Stufe
    --ziel-tris N                    Ziel-Dreieckszahl (schaltet Geometrie ein; Vorrang vor --ratio)
    --ratio 0.01..1                  Anteil Dreiecke, der bleibt (schaltet Geometrie ein)
  Pruefung / Ausgabe:
    --trimesh auto|an|aus            Gegenpruefung mit trimesh (auto = wenn installiert)
    --dry-run                        alles berechnen + Bericht, aber NICHTS schreiben
    --vorschau                       Vorher/Nachher-PNG (Blender)
    --aus ORDNER                     Ausgabeordner (Standard: <name>_textur_klein neben der Datei)
    --rekursiv                       (nur "alle") Unterordner mit durchsuchen

Je Kandidat wird geprueft: GLB-Struktur inkl. 4-Byte-Ausrichtung, Vorher/Nachher,
trimesh (Faces/Bounds), Blender-Re-Import, Khronos-Validator (falls installiert).
Fehler -> Stufe verworfen, letzter gueltiger Stand bleibt.
Letzte Ausgabezeile:  ERGEBNIS_JSON {...}
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from texopt import __version__  # noqa: E402
from texopt import analyse as ana  # noqa: E402
from texopt import blender_lauf, glb, pruefen, stufen, trimesh_pruefung, vergleich  # noqa: E402

MARKE = "ERGEBNIS_JSON "
# Nur fuer tests/check_texopt_blender.py: erzwingt einen kaputten Kandidaten,
# damit der automatische Rueckfall geprueft werden kann. Im Betrieb nie gesetzt.
SABOTAGE = os.environ.get("TEXOPT_TEST_SABOTAGE", "")
AUSGABE_MARKEN = ("_textur_klein", "_arbeit_")


class Abbruch(Exception):
    """Fehler, der den ganzen Auftrag (eine Datei) beendet -- Text fuer den Nutzer."""


def log(text):
    print("[texopt] " + text, flush=True)


def ende(d, code=0):
    print(MARKE + json.dumps(d, ensure_ascii=False), flush=True)
    sys.exit(code)


def lies(pfad):
    with open(pfad, "rb") as fh:
        return fh.read()


def freier_name(ziel):
    if not os.path.exists(ziel):
        return ziel
    stamm, ext = os.path.splitext(ziel)
    i = 2
    while os.path.exists("%s_%d%s" % (stamm, i, ext)):
        i += 1
    return "%s_%d%s" % (stamm, i, ext)


def schreibe_atomar(pfad, daten):
    tmp = pfad + ".tmp"
    with open(tmp, "wb") as fh:
        fh.write(daten)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, pfad)


def kb(n):
    return "%.2f MB" % (n / 1048576.0) if n >= 1048576 else "%.1f KB" % (n / 1024.0)


def zahl(n):
    return "{:,}".format(int(n)).replace(",", ".")


# ------------------------------------------------------------------ Pruefung
def khronos(pfad):
    """Optionaler offizieller Validator. -> (ok, text) oder (None, Grund)."""
    node = shutil.which("node")
    js = os.path.join(os.path.dirname(os.path.abspath(__file__)), "texopt", "khronos.js")
    if not node or not os.path.isfile(js):
        return None, "node nicht gefunden"
    try:
        r = subprocess.run([node, js, pfad], capture_output=True, text=True, timeout=600)
        d = json.loads((r.stdout or "").strip().splitlines()[-1])
    except Exception as e:  # noqa: BLE001
        return None, "Khronos-Pruefung nicht moeglich: %s" % e
    if d.get("fehlt"):
        return None, "gltf-validator nicht installiert (optional)"
    return bool(d.get("ok")), "; ".join(d.get("fehler", [])[:5]) or ("%s Warnungen" % d.get("warnungen", 0))


def pruefe_kandidat(original, kandidat, geo, blender, arbeit, name, tm=None):
    """Volle Pruefung eines Zwischenergebnisses. -> (ok, gruende_liste, details).

    tm = {"aktiv": bool, "original": pruefe()-Werte des Originals} fuer die trimesh-Gegenpruefung.
    """
    gruende = []
    det = {}
    st = pruefen.pruefe_bytes(kandidat)
    det["struktur"] = st
    if not st["ok"]:
        gruende += ["Struktur: [%s] %s" % (f["code"], f["text"]) for f in st["fehler"][:6]]
        return False, gruende, det
    au = pruefen.ausrichtung(kandidat)
    det["ausrichtung"] = au
    if not au.get("ok"):
        gruende.append("4-Byte-Ausrichtung verletzt: %s" % json.dumps(au, ensure_ascii=False))
        return False, gruende, det
    vg = vergleich.vergleiche(original, kandidat, geo)
    det["vergleich"] = vg
    if not vg["ok"]:
        gruende += ["Vergleich: " + t for t in vg["fehler"]]
        return False, gruende, det
    if tm and tm.get("aktiv"):
        t = trimesh_pruefung.pruefe(kandidat)
        det["trimesh"] = t
        if not t["ok"]:
            gruende += t["fehler"]
            return False, gruende, det
        ab = trimesh_pruefung.vergleiche_bounds(tm.get("original") or {}, t["werte"])
        if ab and (ab["groesse"] > 0.02 or ab["versatz"] > 0.02):
            gruende.append("trimesh: Bounds weichen ab (Groesse %.1f %%, Versatz %.1f %%)."
                           % (ab["groesse"] * 100, ab["versatz"] * 100))
            return False, gruende, det
    pfad = os.path.join(arbeit, name + "_pruef.glb")
    with open(pfad, "wb") as fh:
        fh.write(kandidat)
    if blender:
        ok, bl, _txt = blender_lauf.starte(blender, "bl_pruefen.py", ["--input", pfad], timeout=1800)
        det["blender"] = bl
        if not ok:
            f = bl.get("fehler")
            gruende += ["Blender: " + t for t in (f if isinstance(f, list) else [str(f)])]
            return False, gruende, det
    kh_ok, kh_text = khronos(pfad)
    det["khronos"] = {"ok": kh_ok, "text": kh_text}
    if kh_ok is False:
        gruende.append("Khronos-Validator: " + kh_text)
        return False, gruende, det
    log("  Pruefung OK: Struktur + 4-Byte, Vergleich (Groesse %s %%), trimesh %s, Blender-Import %s, Khronos %s" % (
        round(100 * vg["werte"].get("bbox_groesse_abw", 0), 2),
        "OK" if det.get("trimesh") else "aus",
        ("OK, %s Dreiecke" % det["blender"].get("dreiecke")) if blender else "nicht verfuegbar",
        "OK" if kh_ok else "(" + kh_text + ")"))
    return True, [], det


def kurz(det):
    """Pruefdetails knapp fuer den Bericht."""
    return {
        "struktur_ok": det.get("struktur", {}).get("ok"),
        "warnungen": [w["code"] for w in det.get("struktur", {}).get("warnungen", [])],
        "ausrichtung_ok": (det.get("ausrichtung") or {}).get("ok"),
        "vergleich": det.get("vergleich", {}).get("werte"),
        "trimesh_ok": (det.get("trimesh") or {}).get("ok"),
        "blender_ok": (det.get("blender") or {}).get("ok"),
        "khronos": det.get("khronos"),
    }


# ------------------------------------------------------------------ Bericht
def bericht_drucken(name, vorher, nachher, au, tmw, texturen, dry):
    log("BERICHT %s%s" % (name, "  (DRY-RUN, nichts geschrieben)" if dry else ""))
    e = 100.0 * (1 - nachher["datei_bytes"] / float(max(1, vorher["datei_bytes"])))
    log("  Datei         %s -> %s  (-%.1f %%)" % (kb(vorher["datei_bytes"]), kb(nachher["datei_bytes"]), e))
    log("  Dreiecke      %s -> %s" % (zahl(vorher["dreiecke"]), zahl(nachher["dreiecke"])))
    log("  Vertices      %s -> %s" % (zahl(vorher["vertices"]), zahl(nachher["vertices"])))
    log("  Texturdaten   %s -> %s   Geometrie %s -> %s" % (
        kb(vorher["bild_bytes"]), kb(nachher["bild_bytes"]), kb(vorher["geometrie_bytes"]), kb(nachher["geometrie_bytes"])))
    if au:
        log("  BIN 4-Byte    %s (BIN %s, %d bufferViews, schief: Views %s, Accessoren %s)" % (
            "OK" if au.get("ok") else "FEHLER", kb(au.get("bin_laenge", 0)), au.get("views", 0),
            au.get("views_schief") or "-", au.get("accessoren_schief") or "-"))
    if tmw:
        log("  trimesh       %s (%s Dreiecke, Bounds %s)" % (
            "OK" if tmw.get("ok") else "FEHLER", zahl(tmw["werte"].get("dreiecke", 0)),
            "ok" if tmw["werte"].get("bounds") else "fehlen"))
    nb = {b["index"]: b for b in nachher["bilder"]}
    log("  Texturen (Name | Rolle | vorher -> nachher):")
    for b in vorher["bilder"]:
        n = nb.get(b["index"], {})
        log("    %-22s %-10s %s %-10s %9s  ->  %s %-10s %9s" % (
            str(b["name"])[:22], ",".join(b["rollen"])[:10],
            "%dx%d" % (b.get("breite") or 0, b.get("hoehe") or 0), b.get("mime") or "?", kb(b["bytes"]),
            "%dx%d" % (n.get("breite") or 0, n.get("hoehe") or 0), n.get("mime") or "?", kb(n.get("bytes", 0))))
    for t in texturen or []:
        if str(t.get("aktion", "")).startswith("unveraendert"):
            log("    = %s: %s" % (t.get("bild"), t.get("aktion")))


# ------------------------------------------------------------------ Kern: eine Datei
def optimiere_datei(quelle, o):
    """Eine Datei verarbeiten. o = dict der Optionen. -> Ergebnis-dict (schreibt NICHT ins Original)."""
    t0 = time.time()
    quelle = os.path.abspath(quelle)
    if not os.path.isfile(quelle):
        raise Abbruch("Datei nicht gefunden: " + quelle)
    if not quelle.lower().endswith(".glb"):
        raise Abbruch("Nur .glb wird unterstuetzt.")
    st = stufen.baue(o.get("stufe") or "balanced", o)
    geometrie = bool(o.get("geometrie")) or bool(o.get("ziel_tris")) or o.get("ratio") is not None
    textur_an = not o.get("keine_textur")
    if not textur_an and not geometrie:
        raise Abbruch("Weder Textur- noch Geometrie-Optimierung gewaehlt.")
    dry = bool(o.get("dry_run"))

    log("texopt %s -- Stufe %s%s" % (__version__, st["name"], " -- DRY-RUN" if dry else ""))
    log("  Einstellungen: " + stufen.beschreibung(st))
    log("SCHRITT 1/4 Original lesen und pruefen: %s" % quelle)
    original = lies(quelle)
    pr0 = pruefen.pruefe_bytes(original)
    if any(f["code"] == "GLB_CONTAINER" for f in pr0["fehler"]):
        raise Abbruch("Original ist kein lesbares GLB: " + pr0["fehler"][0]["text"])
    for f in pr0["fehler"]:
        log("  Hinweis Original: [%s] %s" % (f["code"], f["text"]))
    vorher = ana.analysiere(original)
    log("  %s, %s Dreiecke, %d Bilder (%s Bilddaten)" % (
        kb(vorher["datei_bytes"]), zahl(vorher["dreiecke"]), len(vorher["bilder"]), kb(vorher["bild_bytes"])))

    tm_modus = str(o.get("trimesh") or "auto").lower()
    tm_da = trimesh_pruefung.verfuegbar()
    if tm_modus == "an" and not tm_da:
        raise Abbruch("--trimesh an, aber trimesh ist nicht installiert:  py -3.10 -m pip install trimesh")
    tm = {"aktiv": tm_da and tm_modus != "aus"}
    if tm["aktiv"]:
        tm["original"] = trimesh_pruefung.pruefe(original)["werte"]
    elif tm_modus == "auto":
        log("  trimesh nicht installiert -- Gegenpruefung entfaellt (optional: pip install trimesh).")

    blender = blender_lauf.finde_blender(o.get("blender"))
    if not blender:
        log("  Blender nicht gefunden -- Geometriestufe, Blender-Pruefung und Vorschau entfallen.")
    stamm = os.path.splitext(os.path.basename(quelle))[0]
    aus_ordner = os.path.abspath(o["aus"]) if o.get("aus") else os.path.join(os.path.dirname(quelle), stamm + "_textur_klein")
    os.makedirs(aus_ordner, exist_ok=True)
    arbeit = os.path.join(aus_ordner, "_arbeit_%d" % os.getpid())
    os.makedirs(arbeit, exist_ok=True)

    stand_name, stand = "original", original
    verlauf = []
    geo_geaendert = False
    textur_bericht = []
    try:
        # ---------------- Geometrie
        if geometrie:
            ratio = st["geo_ratio"]
            if st["geo_ziel_tris"]:
                ratio = min(1.0, st["geo_ziel_tris"] / float(max(1, vorher["dreiecke"])))
                log("SCHRITT 2/4 Geometrie: Ziel %s Dreiecke (von %s -> Ratio %.3f)" % (
                    zahl(st["geo_ziel_tris"]), zahl(vorher["dreiecke"]), ratio))
            else:
                log("SCHRITT 2/4 Geometrie (doppelte Vertices%s)" % (
                    ", Reduktion auf %d %%" % round(ratio * 100) if ratio < 0.999 else ""))
            if not blender:
                verlauf.append({"stufe": "geometrie", "ok": False, "grund": "Blender fehlt"})
                log("  uebersprungen: Blender fehlt.")
            else:
                ein = os.path.join(arbeit, "ein.glb")
                aus = os.path.join(arbeit, "geo.glb")
                shutil.copyfile(quelle, ein)
                tang = "1" if any("TANGENT" in p.get("attributes", {})
                                  for m in glb.lies_glb(original)[0].get("meshes", [])
                                  for p in m.get("primitives", [])) else "0"
                ok, info, _txt = blender_lauf.starte(blender, "bl_geometrie.py", [
                    "--input", ein, "--output", aus, "--merge", "1",
                    "--ratio", "%.5f" % ratio, "--tangenten", tang], timeout=3600)
                if ok and os.path.isfile(aus):
                    kand = lies(aus)
                    if SABOTAGE == "geometrie":  # nur fuer Tests: Rueckfall erzwingen
                        kand = kand[:-100]
                    gut, gruende, det = pruefe_kandidat(original, kand, True, blender, arbeit, "geo", tm)
                    if gut:
                        stand_name, stand, geo_geaendert = "geometrie", kand, True
                        log("  OK: %s -> %s Dreiecke, %s Vertices zusammengefuehrt." % (
                            zahl(info.get("tris_vorher", 0)), zahl(info.get("tris_nachher", 0)),
                            zahl(info.get("verts_zusammengefuehrt", 0))))
                    else:
                        log("  VERWORFEN (Rueckfall auf Original): " + " | ".join(gruende))
                    verlauf.append({"stufe": "geometrie", "ok": gut, "gruende": gruende, "blender": info,
                                    "ratio": round(ratio, 5), "pruefung": kurz(det)})
                else:
                    log("  VERWORFEN: " + str(info.get("fehler")))
                    verlauf.append({"stufe": "geometrie", "ok": False, "grund": info.get("fehler")})
        # ---------------- Texturen
        if textur_an:
            log("SCHRITT 3/4 Texturen (%s)" % st["name"])
            from texopt import textur
            for sicher in (False, True):
                try:
                    kand, textur_bericht = textur.optimiere_texturen(
                        stand, st, basis_ordner=os.path.dirname(quelle), nur_skalieren=sicher, log=log)
                except Exception as e:  # noqa: BLE001
                    log("  Texturstufe abgebrochen: %s" % e)
                    verlauf.append({"stufe": "textur", "sicher": sicher, "ok": False, "grund": str(e)})
                    if "Pillow" in str(e):
                        break
                    continue
                if SABOTAGE == "textur" and not sicher:  # nur fuer Tests: Rueckfall erzwingen
                    g_s, b_s = glb.lies_glb(kand)
                    g_s["images"][0]["mimeType"] = "image/png" if g_s["images"][0].get("mimeType") == "image/jpeg" else "image/jpeg"
                    kand = glb.schreibe_glb(g_s, b_s)
                if kand == stand:
                    log("  Keine Textur geaendert.")
                    verlauf.append({"stufe": "textur", "sicher": sicher, "ok": True, "gruende": [],
                                    "hinweis": "keine Aenderung"})
                    break
                gut, gruende, det = pruefe_kandidat(original, kand, geo_geaendert, blender, arbeit, "tex", tm)
                verlauf.append({"stufe": "textur", "sicher": sicher, "ok": gut, "gruende": gruende,
                                "pruefung": kurz(det)})
                if gut:
                    tx = "textur_sicher" if sicher else "textur"
                    stand_name, stand = (("geometrie+" + tx) if geo_geaendert else tx), kand
                    break
                log("  VERWORFEN: " + " | ".join(gruende))
                if not sicher:
                    log("  Zweiter Versuch im sicheren Modus (Format bleibt, nur verkleinern).")
        # ---------------- Bericht + Ergebnis
        log("SCHRITT 4/4 Bericht%s" % ("" if dry else " und Ergebnis schreiben"))
        nachher = ana.analysiere(stand)
        au = pruefen.ausrichtung(stand)
        tmw = trimesh_pruefung.pruefe(stand) if tm["aktiv"] else None
        bericht_drucken(os.path.basename(quelle), vorher, nachher, au, tmw, textur_bericht, dry)
        basis = {"quelle": quelle, "stufe": st["stufe_id"], "stufe_name": st["name"],
                 "einstellungen": {k: st[k] for k in ("max_px", "jpeg", "format", "nur_groessere",
                                                      "geo_ratio", "geo_ziel_tris")},
                 "vorher": vorher, "nachher": nachher, "ausrichtung": au,
                 "trimesh": tmw, "texturen": textur_bericht, "verlauf": verlauf,
                 "ergebnis_aus": stand_name, "dry_run": dry, "blender": blender or ""}
        ersparnis = 100.0 * (1 - len(stand) / float(len(original)))
        basis["ersparnis_prozent"] = round(ersparnis, 1)
        if stand_name == "original" or len(stand) >= len(original):
            log("  Keine gueltige Verkleinerung erreicht -- es wird NICHTS geschrieben, Original bleibt.")
            basis.update(ok=False, fehler="Keine gueltige Verkleinerung erreicht (siehe Verlauf).",
                         sekunden=round(time.time() - t0, 1))
            return basis
        ziel = freier_name(os.path.join(aus_ordner, "%s_%s.glb" % (stamm, st["stufe_id"])))
        if dry:
            basis.update(ok=True, ziel_waere=ziel, sekunden=round(time.time() - t0, 1))
            log("DRY-RUN: wuerde schreiben %s (%s, -%.1f %%). Nichts geschrieben." % (ziel, kb(len(stand)), ersparnis))
            return basis
        if os.path.normcase(os.path.abspath(ziel)) == os.path.normcase(quelle):
            raise Abbruch("Ziel waere das Original -- abgebrochen.")
        schreibe_atomar(ziel, stand)
        if lies(ziel) != stand or not pruefen.pruefe_bytes(lies(ziel))["ok"]:
            os.remove(ziel)
            raise Abbruch("Geschriebene Datei weicht ab -- verworfen.")
        vorschau = {}
        if o.get("vorschau") and blender:
            pv, pn = os.path.splitext(ziel)[0] + "_vorher.png", os.path.splitext(ziel)[0] + "_nachher.png"
            ok, info, _ = blender_lauf.starte(blender, "bl_vorschau.py",
                                              ["--paar", quelle, pv, "--paar", ziel, pn, "--px", "384"], timeout=1800)
            if ok:
                vorschau = {"vorher": pv, "nachher": pn}
            else:
                log("  Vorschau nicht moeglich: %s" % info.get("fehler"))
        basis.update(ok=True, version=__version__, ziel=ziel, vorschau=vorschau,
                     sekunden=round(time.time() - t0, 1))
        with open(os.path.splitext(ziel)[0] + ".texopt.json", "w", encoding="utf-8") as fh:
            json.dump(basis, fh, ensure_ascii=False, indent=2)
        log("FERTIG: %s -> %s (-%.1f %%), Ergebnis aus Stufe '%s'." % (
            kb(vorher["datei_bytes"]), kb(nachher["datei_bytes"]), ersparnis, stand_name))
        log("  Datei: %s" % ziel)
        return basis
    finally:
        shutil.rmtree(arbeit, ignore_errors=True)
        try:
            if not os.listdir(aus_ordner):
                os.rmdir(aus_ordner)  # Dry-Run/kein Ergebnis: keinen leeren Ordner zuruecklassen
        except OSError:
            pass


# ------------------------------------------------------------------ Befehle
def befehl_analyse(a):
    roh = lies(a.datei)
    try:
        d = ana.analysiere(roh)
    except glb.GlbFehler as e:
        ende({"ok": False, "fehler": "Datei nicht lesbar: %s" % e,
              "pruefung": pruefen.pruefe_bytes(roh)}, 1)
    d["pruefung"] = pruefen.pruefe_bytes(roh)
    d["ausrichtung"] = pruefen.ausrichtung(roh)
    d["blender"] = blender_lauf.finde_blender(a.blender)
    ende(dict(ok=True, datei=os.path.abspath(a.datei), **d))


def befehl_pruefen(a):
    roh = lies(a.datei)
    pr = pruefen.pruefe_bytes(roh)
    for f in pr["fehler"]:
        log("FEHLER  [%s] %s" % (f["code"], f["text"]))
    for w in pr["warnungen"]:
        log("WARNUNG [%s] %s" % (w["code"], w["text"]))
    erg = {"ok": pr["ok"], "datei": os.path.abspath(a.datei), "pruefung": pr}
    if pr["ok"]:
        au = pruefen.ausrichtung(roh)
        erg["ausrichtung"] = au
        log("BIN 4-Byte-Ausrichtung: %s" % ("OK" if au.get("ok") else "FEHLER " + json.dumps(au)))
    if trimesh_pruefung.verfuegbar():
        t = trimesh_pruefung.pruefe(roh)
        erg["trimesh"] = t
        log("trimesh: %s %s" % ("OK" if t["ok"] else "FEHLER", "; ".join(t["fehler"] + t["warnungen"])))
        erg["ok"] = erg["ok"] and t["ok"]
    blender = blender_lauf.finde_blender(a.blender)
    if blender and not a.ohne_blender:
        ok, bl, _ = blender_lauf.starte(blender, "bl_pruefen.py", ["--input", os.path.abspath(a.datei)], timeout=1800)
        erg["blender"] = bl
        log("Blender-Import: %s" % ("OK" if ok else "FEHLER " + json.dumps(bl.get("fehler"), ensure_ascii=False)))
        erg["ok"] = erg["ok"] and ok
    kh_ok, kh_text = khronos(os.path.abspath(a.datei))
    erg["khronos"] = {"ok": kh_ok, "text": kh_text}
    if kh_ok is not None:
        log("Khronos-Validator: %s %s" % ("OK" if kh_ok else "FEHLER", kh_text))
        erg["ok"] = erg["ok"] and kh_ok
    log("ERGEBNIS: %s" % ("Datei ist in Ordnung." if erg["ok"] else "Datei ist FEHLERHAFT."))
    ende(erg, 0)


def optionen(a):
    """Stufe < Config-Datei < CLI. Gibt dict zurueck."""
    o = {}
    if a.config:
        o.update(stufen.lies_config(a.config))
    cli = {
        "stufe": a.stufe, "max_px": a.max_px, "farbe_max": a.farbe_max, "daten_max": a.daten_max,
        "farbe_format": a.farbe_format, "farbe_qualitaet": a.farbe_qualitaet,
        "daten_format": a.daten_format, "daten_qualitaet": a.daten_qualitaet,
        "ratio": a.ratio, "ziel_tris": a.ziel_tris, "trimesh": a.trimesh, "blender": a.blender, "aus": a.aus,
    }
    o.update({k: v for k, v in cli.items() if v is not None})
    for schalter in ("nur_groessere", "geometrie", "keine_textur", "vorschau", "dry_run", "rekursiv"):
        if getattr(a, schalter, False):
            o[schalter] = True
    o.setdefault("stufe", "balanced")
    stufen.baue(o["stufe"], o)  # frueh validieren -> klare Fehlermeldung vor jeder Arbeit
    return o


def befehl_optimieren(a):
    try:
        o = optionen(a)
        erg = optimiere_datei(a.datei, o)
    except (Abbruch, ValueError) as e:
        ende({"ok": False, "fehler": str(e)}, 1)
    ende(erg, 0)


def finde_glb(ordner, rekursiv):
    treffer = []
    for wurzel, dirs, dateien in os.walk(ordner):
        dirs[:] = sorted(d for d in dirs if not any(m in d for m in AUSGABE_MARKEN))
        for n in sorted(dateien):
            if n.lower().endswith(".glb"):
                treffer.append(os.path.join(wurzel, n))
        if not rekursiv:
            break
    return treffer


def befehl_alle(a):
    try:
        o = optionen(a)
    except ValueError as e:
        ende({"ok": False, "fehler": str(e)}, 1)
    ordner = os.path.abspath(a.datei)
    if not os.path.isdir(ordner):
        ende({"ok": False, "fehler": "Ordner nicht gefunden: " + ordner}, 1)
    dateien = finde_glb(ordner, o.get("rekursiv"))
    log("ALLE: %d GLB-Datei(en) in %s%s" % (len(dateien), ordner, " (rekursiv)" if o.get("rekursiv") else ""))
    liste = []
    t0 = time.time()
    for i, d in enumerate(dateien, 1):
        log("=" * 70)
        log("DATEI %d/%d: %s" % (i, len(dateien), d))
        try:
            e = optimiere_datei(d, o)
        except (Abbruch, ValueError) as ex:
            e = {"ok": False, "quelle": d, "fehler": str(ex)}
        except Exception as ex:  # noqa: BLE001 -- eine kaputte Datei darf den Lauf nicht stoppen
            e = {"ok": False, "quelle": d, "fehler": "%s: %s" % (type(ex).__name__, ex)}
        liste.append({k: e.get(k) for k in ("ok", "quelle", "ziel", "ziel_waere", "fehler", "ersparnis_prozent",
                                              "ergebnis_aus")} | {
            "vorher_bytes": (e.get("vorher") or {}).get("datei_bytes"),
            "nachher_bytes": (e.get("nachher") or {}).get("datei_bytes"),
            "dreiecke_vorher": (e.get("vorher") or {}).get("dreiecke"),
            "dreiecke_nachher": (e.get("nachher") or {}).get("dreiecke")})
    log("=" * 70)
    log("ZUSAMMENFASSUNG (%s)" % ("DRY-RUN" if o.get("dry_run") else "geschrieben"))
    summe_v = summe_n = 0
    for z in liste:
        if z["ok"]:
            summe_v += z["vorher_bytes"] or 0
            summe_n += z["nachher_bytes"] or 0
            log("  OK     %-40s %s -> %s (-%s %%)  Dreiecke %s -> %s" % (
                os.path.basename(z["quelle"])[:40], kb(z["vorher_bytes"]), kb(z["nachher_bytes"]),
                z["ersparnis_prozent"], zahl(z["dreiecke_vorher"] or 0), zahl(z["dreiecke_nachher"] or 0)))
        else:
            log("  NICHT  %-40s %s" % (os.path.basename(z["quelle"])[:40], z["fehler"]))
    ok_n = sum(1 for z in liste if z["ok"])
    log("  %d/%d verkleinert, gesamt %s -> %s, %.0f s" % (ok_n, len(liste), kb(summe_v), kb(summe_n), time.time() - t0))
    ende({"ok": True, "ordner": ordner, "dateien": liste, "anzahl": len(liste), "verkleinert": ok_n,
          "summe_vorher": summe_v, "summe_nachher": summe_n, "dry_run": bool(o.get("dry_run"))}, 0)


def main():
    p = argparse.ArgumentParser(description="Textured Mesh Optimizer (GLB)",
                                formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    sub = p.add_subparsers(dest="befehl", required=True)
    for n in ("analyse", "pruefen", "optimieren", "alle"):
        s = sub.add_parser(n)
        s.add_argument("datei", help="Ordner bei 'alle', sonst .glb-Datei")
        s.add_argument("--blender", default=None, help="Pfad zu blender.exe (sonst Standardpfad)")
        if n == "pruefen":
            s.add_argument("--ohne-blender", action="store_true")
        if n in ("optimieren", "alle"):
            s.add_argument("--stufe", default=None, choices=sorted(stufen.STUFEN))
            s.add_argument("--config", default=None, help="JSON mit Optionen (Schluessel wie die Optionen, _ statt -)")
            s.add_argument("--max-px", dest="max_px", type=int, default=None)
            s.add_argument("--farbe-max", dest="farbe_max", type=int, default=None)
            s.add_argument("--daten-max", dest="daten_max", type=int, default=None)
            s.add_argument("--farbe-format", dest="farbe_format", choices=stufen.FORMATE_FARBE, default=None)
            s.add_argument("--farbe-qualitaet", dest="farbe_qualitaet", type=int, default=None)
            s.add_argument("--daten-format", dest="daten_format", choices=stufen.FORMATE_DATEN, default=None)
            s.add_argument("--daten-qualitaet", dest="daten_qualitaet", type=int, default=None)
            s.add_argument("--nur-groessere", dest="nur_groessere", action="store_true")
            s.add_argument("--keine-textur", dest="keine_textur", action="store_true")
            s.add_argument("--geometrie", action="store_true")
            s.add_argument("--ziel-tris", dest="ziel_tris", type=int, default=None)
            s.add_argument("--ratio", type=float, default=None)
            s.add_argument("--trimesh", choices=("auto", "an", "aus"), default=None)
            s.add_argument("--dry-run", dest="dry_run", action="store_true")
            s.add_argument("--vorschau", action="store_true")
            s.add_argument("--aus", default=None, help="Ausgabeordner")
            if n == "alle":
                s.add_argument("--rekursiv", action="store_true")
    a = p.parse_args()
    {"analyse": befehl_analyse, "pruefen": befehl_pruefen, "optimieren": befehl_optimieren,
     "alle": befehl_alle}[a.befehl](a)


if __name__ == "__main__":
    main()
