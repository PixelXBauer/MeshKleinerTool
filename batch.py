"""Batch-Verarbeitung ganzer Ordner.

Reines Python: startet Blender als Unterprozess pro Datei, parallelisiert mit
Threads und fasst die Reports in optimized/summary.csv zusammen.

Aufruf:
  py batch.py --blender PFAD --in raw/ --out optimized/ [--profile NAME]
              [--target-kb 180] [--jobs 2] [--extra "--set a=b ..."]
"""
import argparse
import concurrent.futures
import csv
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
RUNNER = os.path.join(HERE, "run_meshopt.py")
EXTS = (".glb", ".gltf", ".obj", ".fbx")
SUM_FIELDS = ["datei", "profil", "input_kb", "output_kb", "tris", "watertight",
              "under_target", "sekunden", "status"]


def find_inputs(root: str) -> list[str]:
    """Alle Mesh-Dateien rekursiv unter root."""
    out = []
    for dirpath, _dirs, files in os.walk(root):
        for fn in files:
            if os.path.splitext(fn)[1].lower() in EXTS:
                out.append(os.path.join(dirpath, fn))
    return sorted(out)


def guess_profile(path: str, root: str) -> str | None:
    """Profil aus dem Namen des ersten Unterordners raten (raw/weapon/x.glb -> weapon)."""
    rel = os.path.relpath(path, root)
    parts = rel.split(os.sep)
    return parts[0] if len(parts) > 1 else None


def run_one(blender: str, in_path: str, out_path: str, profile: str, target_kb: float,
            extra: list[str]) -> dict:
    """Eine Datei verarbeiten. Gibt eine Summary-Zeile zurueck."""
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    cmd = [blender, "-b", "--factory-startup", "-P", RUNNER, "--",
           "--input", in_path, "--output", out_path, "--profile", profile,
           "--target-kb", str(target_kb)] + list(extra)
    row = {k: "" for k in SUM_FIELDS}
    row["datei"] = os.path.relpath(out_path, os.path.dirname(out_path.rstrip(os.sep)) or ".")
    row["profil"] = profile
    row["datei"] = os.path.basename(out_path)
    t0 = __import__("time").time()
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
    row["sekunden"] = round(__import__("time").time() - t0, 1)
    rep_path = os.path.splitext(out_path)[0] + ".report.json"
    if proc.returncode != 0 or not os.path.exists(rep_path):
        row["status"] = "FEHLER"
        log_path = os.path.splitext(out_path)[0] + ".log"
        with open(log_path, "w", encoding="utf-8") as fh:
            fh.write("".join((proc.stdout or "").splitlines(True)[-20:]))
            fh.write("\n--- STDERR ---\n")
            fh.write("".join((proc.stderr or "").splitlines(True)[-20:]))
        return row
    with open(rep_path, "r", encoding="utf-8") as fh:
        rep = json.load(fh)
    fin = rep["final"]
    row["input_kb"] = rep.get("input_kb", "")
    row["output_kb"] = fin["file_kb"]
    row["tris"] = fin["tris"]
    row["watertight"] = fin["watertight"]
    row["under_target"] = fin["under_target"]
    row["status"] = "OK"
    return row


def main() -> None:
    ap = argparse.ArgumentParser(description="Meshopt-Batch ueber einen Ordner")
    ap.add_argument("--blender", required=True, help="Pfad zu blender.exe")
    ap.add_argument("--in", dest="indir", required=True)
    ap.add_argument("--out", dest="outdir", required=True)
    ap.add_argument("--profile", help="erzwingt ein Profil fuer alle Dateien")
    ap.add_argument("--target-kb", type=float, default=180.0)
    ap.add_argument("--jobs", type=int, default=1)
    ap.add_argument("--extra", default="", help="zusaetzliche Argumente (ein String)")
    a = ap.parse_args()

    extra = a.extra.split() if a.extra else []
    inputs = find_inputs(a.indir)
    if not inputs:
        print(f"Keine Meshes in {a.indir} gefunden.")
        return

    tasks = []
    for in_path in inputs:
        prof = a.profile or guess_profile(in_path, a.indir)
        if prof not in ("humanoid", "weapon", "armor"):
            print(f"WARNUNG: kein Profil fuer {in_path} -> uebersprungen")
            continue
        rel = os.path.relpath(in_path, a.indir)
        out_path = os.path.join(a.outdir, rel)
        tasks.append((in_path, out_path, prof))

    rows = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, a.jobs)) as ex:
        futs = [ex.submit(run_one, a.blender, i, o, p, a.target_kb, extra)
                for (i, o, p) in tasks]
        for fut in concurrent.futures.as_completed(futs):
            row = fut.result()
            print(f"  {row['datei']:<28} {row['profil']:<9} {row['status']}")
            rows.append(row)

    rows.sort(key=lambda r: r["datei"])
    os.makedirs(a.outdir, exist_ok=True)
    csv_path = os.path.join(a.outdir, "summary.csv")
    with open(csv_path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=SUM_FIELDS)
        w.writeheader()
        w.writerows(rows)
    print(f"Fertig: {len(rows)} Dateien, Summary: {csv_path}")


if __name__ == "__main__":
    main()
