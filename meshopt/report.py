"""Report-Ausgabe: JSON schreiben und eine Zusammenfassung drucken."""
import json
import os


def write_report(report: dict, path: str) -> None:
    """Report als JSON (UTF-8, Einrueckung 2) speichern."""
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=2, ensure_ascii=False)


def print_summary(report: dict) -> None:
    """Tabelle vorher / nach Cleanup / final auf der Konsole ausgeben."""
    keys = ["tris", "verts", "islands", "non_manifold_edges", "boundary_edges",
            "flipped_edges", "duplicate_verts", "loose_verts", "watertight"]
    b, c, f = report["before"], report["after_cleanup"], report["final"]
    print("\n" + "=" * 66)
    print(f" {os.path.basename(report['input'])}  ->  {os.path.basename(report['output'])}"
          f"   [{report['profile']}]")
    print("-" * 66)
    print(f" {'Metrik':<22}{'vorher':>14}{'nach Cleanup':>15}{'final':>14}")
    for k in keys:
        print(f" {k:<22}{str(b[k]):>14}{str(c[k]):>15}{str(f[k]):>14}")
    print("-" * 66)
    print(f" Datei: {report['input_kb']} KB -> {f['file_kb']} KB  (Ziel {report['target_kb']} KB, "
          f"{'OK' if f['under_target'] else 'UEBER ZIEL'})")
    print(f" Textur: {report['texture_mode']} {f['texture_px']}px | "
          f"Remesh: {report['remesh_used']} | {report['seconds']} s")
    print("=" * 66 + "\n")
