#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
meshopt_ordner.py -- bearbeitet ALLE Meshes eines Ordners mit der meshopt-Pipeline.

Zweck (fuer das Web-Fenster "Mesh kleiner", aber auch einzeln nutzbar):
  1. Du gibst EINEN ORDNERPFAD an (dort liegen die Meshes).
  2. Alle Mesh-Dateien (.glb/.gltf/.obj/.fbx/.ply/.stl) werden eingesammelt
     (nur direkt im Ordner, keine Unterordner).
  3. JE DATEI wird ein eigener Unterordner angelegt, benannt WIE DIE DATEI
     INKL. ENDUNG (z. B. <ordner>\\Mann.glb\\). Darin:
       - die neue, kleine Datei (gleicher Name, z. B. Mann.glb)
       - <name>_report.json (meshopt-Report der Pipeline)
       - optional LOD1/LOD2, Preview-PNGs, FBX
       - Unterordner "original" mit dem unveraenderten Original (nichts geloescht,
         Kollision -> name_2, name_3 ...)
     Gilt IMMER -- auch wenn nur EINE Datei im Ordner liegt.

Profil wird IMMER vom Nutzer vorgegeben (humanoid/weapon/armor) -- kein Raten.
Qualitaet = Zielgroesse in KB (Vorgabe 180). Optional LODs/Preview/FBX.

Nutzung:
  py meshopt_ordner.py "C:\\...\\Elyra" --profil weapon
  py meshopt_ordner.py "C:\\...\\Elyra" --profil humanoid --zielkb 150 --lods 3
  py meshopt_ordner.py "C:\\...\\Elyra" --profil armor --preview --trocken

Ausgabe: eine Abschluss-JSON-Zeile  {"ok":true,"ergebnisse":[...]}
(das Web-Fenster liest diese Zeile aus).
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import time

# Kurzpfad-Hilfe (Windows MAX_PATH 260) -- liegt im selben Ordner.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kurzpfad

# --- Feste Pfade ------------------------------------------------------------
BLENDER = r"C:\Program Files\Blender Foundation\Blender 5.1\blender.exe"
EINSTIEG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "run_meshopt.py")

MESH_ENDUNGEN = (".glb", ".gltf", ".obj", ".fbx", ".ply", ".stl")
ORIG_UNTERORDNER = "original"
GUELTIGE_PROFILE = ("humanoid", "weapon", "armor", "humanoid_armor")


def fehler(msg):
    """Meldet einen Fehler als JSON und beendet mit Code 1."""
    print(json.dumps({"ok": False, "fehler": msg}, ensure_ascii=False))
    sys.exit(1)


def hole_meshes(ordner):
    """Alle Mesh-Dateien direkt im Ordner (nicht in Unterordnern)."""
    treffer = []
    for name in sorted(os.listdir(ordner)):
        voll = os.path.join(ordner, name)
        if os.path.isfile(voll) and name.lower().endswith(MESH_ENDUNGEN):
            treffer.append(voll)
    return treffer


def freier_name(ziel):
    """Wenn ziel existiert: name_2.ext, name_3.ext ... bis frei."""
    if not os.path.exists(ziel):
        return ziel
    stamm, ext = os.path.splitext(ziel)
    i = 2
    while True:
        kandidat = "%s_%d%s" % (stamm, i, ext)
        if not os.path.exists(kandidat):
            return kandidat
        i += 1


def _datei_kb(pfad):
    try:
        return round(os.path.getsize(pfad) / 1024.0, 1)
    except OSError:
        return None


def _report_lesen(pfad):
    """Kurzinfo aus dem meshopt-Report (finale Tris / Groesse)."""
    try:
        with open(pfad, "r", encoding="utf-8") as fh:
            rep = json.load(fh)
    except Exception:  # noqa: BLE001
        return {}
    final = rep.get("final", {}) if isinstance(rep, dict) else {}
    return {
        "tris": final.get("tris"),
        "out_kb": final.get("file_kb"),
        "under_target": final.get("under_target"),
        "watertight": final.get("watertight"),
    }


def kleiner_machen(quelle, ziel, profil, zielkb, trocken, lods, preview, fbx, rundung="original"):
    """Ruft Blender + run_meshopt.py auf. Rueckgabe: (ok, text, info-dict)."""
    if trocken:
        return True, "TROCKENLAUF (nichts geschrieben)", {}
    # Windows MAX_PATH: lange Pfade erst kurz zwischenlagern.
    with kurzpfad.KurzArbeit() as ka:
        q = ka.rein(quelle)
        z = ka.raus_platz(ziel)
        befehl = [
            BLENDER, "--background", "--factory-startup",
            "--python", EINSTIEG, "--",
            "--input", q, "--output", z, "--profile", profil,
            "--target-kb", str(zielkb),
        ]
        if rundung and rundung != "original":
            befehl += ["--rundung", rundung]
        if lods and lods >= 2:
            befehl += ["--lods", str(lods)]
        if preview:
            befehl += ["--preview"]
        if fbx:
            befehl += ["--fbx"]
        try:
            r = subprocess.run(befehl, capture_output=True, text=True, timeout=3600)
        except Exception as e:  # noqa: BLE001
            return False, "Blender-Start fehlgeschlagen: %s" % e, {}
        ka.zurueck(z, ziel)
    if r.returncode != 0 or not os.path.exists(ziel):
        return False, ((r.stdout or "")[-1500:] + "\n" + (r.stderr or "")[-500:]), {}
    rj = os.path.splitext(ziel)[0] + ".report.json"
    info = _report_lesen(rj)
    text = "Tris %s | %s KB | Ziel %s" % (
        info.get("tris"), _datei_kb(ziel), "OK" if info.get("under_target") else "ueber")
    return True, text, info


def main():
    p = argparse.ArgumentParser(description="Alle Meshes eines Ordners mit meshopt bearbeiten.")
    p.add_argument("ordner", help="Ordner mit den Mesh-Dateien")
    p.add_argument("--profil", required=True, choices=GUELTIGE_PROFILE,
                   help="Asset-Profil (humanoid/weapon/armor/humanoid_armor)")
    p.add_argument("--zielkb", type=float, default=180.0, help="Zielgroesse in KB (Default 180)")
    p.add_argument("--lods", type=int, default=0, help="LOD-Kette (>=2) zusaetzlich")
    p.add_argument("--preview", action="store_true", help="Vorschau-PNGs erzeugen")
    p.add_argument("--fbx", action="store_true", help="zusaetzlich FBX schreiben")
    p.add_argument("--rundung", choices=["original", "leicht", "mittel"], default="original",
                   help="optionale Rundung: original (bisher) | leicht | mittel")
    p.add_argument("--trocken", action="store_true", help="nur zeigen, nichts aendern")
    args = p.parse_args()

    ordner = os.path.abspath(args.ordner.strip().strip('"'))
    if not os.path.isdir(ordner):
        fehler("Ordner nicht gefunden: " + ordner)
    if not args.trocken and not os.path.isfile(BLENDER):
        fehler("Blender nicht gefunden: " + BLENDER)
    if not os.path.isfile(EINSTIEG):
        fehler("Einstieg run_meshopt.py nicht gefunden: " + EINSTIEG)

    meshes = hole_meshes(ordner)
    if not meshes:
        fehler("Keine Mesh-Dateien im Ordner gefunden (%s)." % ", ".join(MESH_ENDUNGEN))

    ergebnisse = []
    gut = 0
    for i, quelle in enumerate(meshes, 1):
        name = os.path.basename(quelle)
        # Pro Datei ein eigener Unterordner, benannt WIE DIE DATEI INKL. ENDUNG
        # (Nutzerwunsch), z. B. Ordner "Mann.glb". Darin: neue Datei + Report +
        # (LODs/Preview/FBX) und ein Unterordner "original" mit dem Original.
        datei_ordner = os.path.join(ordner, name)
        ziel = os.path.join(datei_ordner, name)
        orig_dir = os.path.join(datei_ordner, ORIG_UNTERORDNER)
        ziel_orig = freier_name(os.path.join(orig_dir, name))
        ok, text, info, sek = False, "", {}, 0.0

        try:
            if not args.trocken:
                # Wichtig (Windows): Datei und Ordner gleichen Namens koennen NICHT
                # nebeneinander liegen. Deshalb ZUERST das Original in Sicherheit
                # bringen, DANN den Ordner anlegen. Zwischenlager: <ordner>\_orig_tmp\.
                tmp_dir = os.path.join(ordner, ORIG_UNTERORDNER + "_tmp")
                os.makedirs(tmp_dir, exist_ok=True)
                zwischen = freier_name(os.path.join(tmp_dir, name))
                shutil.move(quelle, zwischen)          # Datei weg -> Name frei
                os.makedirs(orig_dir, exist_ok=True)    # jetzt geht <name>\original
                shutil.move(zwischen, ziel_orig)        # Original nach <name>\original\
                try:
                    os.rmdir(tmp_dir)                   # leeres Zwischenlager weg
                except OSError:
                    pass
            t0 = time.time()
            ok, text, info = kleiner_machen(
                ziel_orig, ziel, args.profil, args.zielkb,
                args.trocken, args.lods, args.preview, args.fbx, args.rundung)
            sek = round(time.time() - t0, 1)
        except Exception as e:  # noqa: BLE001 -- eine kaputte Datei stoppt nicht alle
            ok, text, info = False, "Fehler: %s" % e, {}

        if ok:
            gut += 1
        else:
            # Original zurueckholen, damit nichts verloren geht.
            try:
                if not args.trocken and not os.path.exists(quelle) and os.path.exists(ziel_orig):
                    shutil.move(ziel_orig, quelle)
            except OSError:
                pass
        ergebnisse.append({
            "datei": name, "ok": ok, "sekunden": sek,
            "out_kb": info.get("out_kb") if ok else None,
            "tris": info.get("tris") if ok else None,
            "under_target": info.get("under_target") if ok else None,
            "watertight": info.get("watertight") if ok else None,
            "text": text if ok else text[-800:],
        })

    print(json.dumps({
        "ok": True, "ordner": ordner, "profil": args.profil,
        "zielkb": args.zielkb, "rundung": args.rundung, "anzahl": len(meshes), "gut": gut,
        "ergebnisse": ergebnisse,
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
