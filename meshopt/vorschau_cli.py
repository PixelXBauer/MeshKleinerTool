"""B1: Argumente + Eingabepruefung fuer run_vorschau.py (ohne Blender importierbar).

Dieses Modul haengt NICHT von bpy ab, damit die Fehlerbehandlung der
Kommandozeile auch ohne laufendes Blender geprueft werden kann. Das eigentliche
Rendern macht run_vorschau.py zusammen mit meshopt.preview.
"""
import argparse
import os

# Von scene_io.import_any unterstuetzte Formate.
GUELTIGE_ENDUNGEN = (".glb", ".gltf", ".obj", ".fbx", ".ply", ".stl")

# Feste Zuordnung Ansichtsname -> Datei-Suffix (B1: drei Ansichten).
ANSICHTEN = (("front", 0), ("side", 1), ("top", 2))


def parse_args(argv: list[str]) -> argparse.Namespace:
    """Parst die Argumente der Vorschau-CLI."""
    ap = argparse.ArgumentParser(
        prog="run_vorschau.py",
        description="Mesh-Vorschau aus drei Perspektiven (front/side/top) rendern.")
    ap.add_argument("--input", required=True, help="Eingabe-Mesh (.glb/.gltf/.obj/.fbx/.ply/.stl)")
    ap.add_argument("--ausgabe-basis", required=True, dest="ausgabe_basis",
                    help="Basis-Pfad der Ausgabe (-> <basis>_front.png/_side.png/_top.png)")
    ap.add_argument("--groesse", type=int, default=1024,
                    help="Kantenlaenge der PNGs in px (Default 1024)")
    ap.add_argument("--textur", action="store_true",
                    help="vorhandene Texturen mit darstellen (Default: ohne)")
    ap.add_argument("--engine", choices=["auto", "workbench", "cycles"], default="auto",
                    help="Renderer (Default auto: Workbench, sonst Cycles)")
    ap.add_argument("--samples", type=int, default=4,
                    help="Cycles-Samples beim Fallback (Default 4)")
    return ap.parse_args(argv)


def erwartete_pfade(ausgabe_basis: str) -> list[str]:
    """Die drei erwarteten PNG-Pfade zu einer Ausgabe-Basis."""
    return ["%s_%s.png" % (ausgabe_basis, name) for name, _ in ANSICHTEN]


def pruefe_eingabe(pfad: str) -> None:
    """Eingabedatei pruefen. Bei Fehlern: verstaendliche Meldung + SystemExit(1)."""
    if not pfad:
        raise SystemExit("FEHLER: --input fehlt.")
    if not os.path.isfile(pfad):
        raise SystemExit("FEHLER: Eingabedatei nicht gefunden: %s" % pfad)
    ext = os.path.splitext(pfad)[1].lower()
    if ext not in GUELTIGE_ENDUNGEN:
        raise SystemExit(
            "FEHLER: Format nicht unterstuetzt: %s (erlaubt: %s)"
            % (ext or "(keine Endung)", ", ".join(GUELTIGE_ENDUNGEN)))
    if os.path.getsize(pfad) == 0:
        raise SystemExit("FEHLER: Eingabedatei ist leer: %s" % pfad)


def pruefe_groesse(groesse: int) -> None:
    """Groesse validieren. Bei Fehlern: verstaendliche Meldung + SystemExit(1)."""
    if groesse <= 0:
        raise SystemExit("FEHLER: --groesse muss groesser als 0 sein (war %s)." % groesse)
