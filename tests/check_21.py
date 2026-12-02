"""Qualitaets-Gate: prueft eine summary.csv gegen die Profil-Mindestwerte."""
import csv
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
try:
    from meshopt.config import PROFILES
    MIN_TRIS = {name: PROFILES[name].get("min_tris") for name in PROFILES}
except Exception:
    # config nicht importierbar (kein bpy-freier Import moeglich) -> hart kodieren
    MIN_TRIS = {"humanoid": 1500, "weapon": 200, "armor": 300, "humanoid_armor": 2000}


def truthy(val: str) -> bool:
    """CSV-"True"/"False" in bool wandeln."""
    return str(val).strip().lower() in ("true", "1", "yes")


def main() -> int:
    if len(sys.argv) < 2:
        print("Aufruf: py tests/check_21.py <summary.csv>")
        return 2
    path = sys.argv[1]
    failed = 0
    with open(path, "r", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            name = row.get("datei", "?")
            prof = row.get("profil", "")
            reasons = []
            if not truthy(row.get("under_target", "")):
                reasons.append("ueber Groessenziel")
            if not truthy(row.get("watertight", "")):
                reasons.append("nicht wasserdicht")
            mn = MIN_TRIS.get(prof)
            try:
                tris = int(row.get("tris") or 0)
            except ValueError:
                tris = 0
            if mn is not None and tris < mn:
                reasons.append(f"zu wenig Tris ({tris} < {mn})")
            if row.get("status", "").strip() != "OK":
                reasons.append(f"Status {row.get('status')}")
            if reasons:
                failed += 1
                print(f"{name:<28} FEHLER: {', '.join(reasons)}")
            else:
                print(f"{name:<28} OK")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
