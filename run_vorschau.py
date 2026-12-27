"""B1: Mesh-Vorschau aus drei Perspektiven.

Einstieg fuer Blender:  blender -b --factory-startup -P run_vorschau.py -- <args>

Liest eine vorhandene GLB-/GLTF-/OBJ-...-Datei und rendert drei PNGs:
  <ausgabe-basis>_front.png   Vorderansicht (-Y)
  <ausgabe-basis>_side.png    Seitenansicht (+X)
  <ausgabe-basis>_top.png     Draufsicht (entlang der Z-Achse)

Die Eingabedatei wird NUR gelesen, nie veraendert oder geschrieben.
Wiederverwendet werden die vorhandenen Import- (scene_io), Kamera- und
Renderfunktionen (preview.render_preview_views). Fehlende/ungueltige Eingaben
werden mit verstaendlicher Meldung und Exitcode 1 behandelt.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from meshopt import scene_io, util  # noqa: E402
from meshopt.preview import render_preview_views  # noqa: E402
from meshopt.vorschau_cli import (erwartete_pfade, parse_args, pruefe_eingabe,  # noqa: E402
                                  pruefe_groesse)


def main() -> int:
    """Argumente lesen, pruefen, Szene aufbauen und die drei Ansichten rendern."""
    a = parse_args(util.script_args())
    pruefe_eingabe(a.input)
    pruefe_groesse(a.groesse)

    eingabe = os.path.abspath(a.input)
    basis = os.path.abspath(a.ausgabe_basis)
    ausgabe_ordner = os.path.dirname(basis)
    if ausgabe_ordner:
        os.makedirs(ausgabe_ordner, exist_ok=True)

    util.log(f"Vorschau-Basis: {basis}  (Groesse {a.groesse}px, engine {a.engine})")
    util.log(f"Eingabe (nur lesend): {eingabe}")

    # Import + Normalisierung wie in der Pipeline/den Checks (kein Export!).
    scene_io.reset_scene()
    scene_io.import_any(eingabe)
    obj = scene_io.join_meshes()
    scene_io.normalize(obj)

    written = render_preview_views(obj, basis, size=a.groesse, samples=a.samples,
                                   engine=a.engine, textured=a.textur)

    erwartet = erwartete_pfade(basis)
    fehlend = [os.path.basename(p) for p in erwartet
               if not (os.path.exists(p) and os.path.getsize(p) > 0)]
    if fehlend:
        util.log(f"FEHLER: Diese Vorschauen fehlen/leer: {', '.join(fehlend)}")
        return 1
    util.log("Vorschauen geschrieben: " + ", ".join(os.path.basename(p) for p in erwartet))
    return 0


if __name__ == "__main__":
    sys.exit(main())
