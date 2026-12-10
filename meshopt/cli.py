"""Kommandozeilen-Parser: baut aus argv ein Namespace inkl. fertigem Profil (.prof)."""
import argparse
import json

from .config import PROFILES, RUNDUNG_PRESETS, build_profile


def parse_args(argv: list[str]) -> argparse.Namespace:
    """Parst die Argumente und haengt das fertige Profil als .prof an."""
    ap = argparse.ArgumentParser(description="Mesh Cleanup + Low-Poly + Groessenbudget")
    ap.add_argument("--input", required=True, help=".glb/.gltf/.obj/.fbx/.ply/.stl")
    ap.add_argument("--output", required=True, help="Ziel .glb")
    ap.add_argument("--profile", choices=sorted(PROFILES), default="humanoid")
    ap.add_argument("--target-kb", type=float, default=180.0)
    ap.add_argument("--profile-file", help="JSON mit Profil-Overrides")
    ap.add_argument("--set", action="append", default=[], metavar="KEY=VALUE",
                    help="einzelnen Profilwert ueberschreiben (JSON-Wert)")
    ap.add_argument("--texture", choices=["auto", "keep", "bake", "none", "vertex"],
                    help="Texturmodus; 'vertex' = E4 Base-Color pro Vertex (keine UVs)")
    ap.add_argument("--tex-size", type=int)
    ap.add_argument("--remesh", choices=["none", "voxel", "auto"])
    ap.add_argument("--draco", action="store_true", help="Draco-Kompression (Engine braucht Decoder!)")
    ap.add_argument("--height", type=float, help="Endgroesse (laengste Kante) in Metern")
    ap.add_argument("--report", help="Pfad fuer JSON-Report (Default: <output>.report.json)")
    ap.add_argument("--lods", type=int, default=0,
                    help="E2: LOD-Kette (>=2). LOD0=100%%, dann 50/25%% als <name>_LOD*.glb")
    ap.add_argument("--normal-map", action="store_true",
                    help="E3: Normal-Map vom Original auf das Low-Poly backen (nur bei Bake-Textur)")
    ap.add_argument("--normal-size", type=int, default=128,
                    help="Kantenlaenge der gebackenen Normal-Map in px (Default 128)")
    ap.add_argument("--fbx", action="store_true",
                    help="E6: zusaetzlich eine FBX neben dem GLB schreiben (Groessen-Audit bleibt GLB)")
    ap.add_argument("--preview", action="store_true",
                    help="E1: Vorschau-PNGs (vorne + seitlich) neben dem GLB rendern")
    ap.add_argument("--preview-engine", choices=["auto", "workbench", "cycles"],
                    default="auto", help="Renderer fuer --preview (Default auto)")
    ap.add_argument("--preview-size", type=int, default=320,
                    help="Kantenlaenge der Vorschau-PNGs in px (Default 320)")
    ap.add_argument("--rundung", choices=list(RUNDUNG_PRESETS), default="original",
                    help="optionale Rundung: original (bisher) | leicht | mittel; Feinsteuerung per --set")
    ap.add_argument("--keep-temp", action="store_true")
    a = ap.parse_args(argv)
    overrides = [f"{k}={json.dumps(v)}" for k, v in RUNDUNG_PRESETS[a.rundung].items()]
    overrides += list(a.set)                     # --set gewinnt (= Benutzerdefiniert)
    for key, val in (("texture", a.texture), ("tex_size", a.tex_size), ("remesh", a.remesh)):
        if val is not None:
            overrides.append(f"{key}={json.dumps(val)}")
    if a.draco:
        overrides.append("draco=true")
    a.prof = build_profile(a.profile, a.profile_file, overrides)
    return a
