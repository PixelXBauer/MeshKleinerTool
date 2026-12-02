import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from meshopt.config import build_profile
p = build_profile("weapon", overrides=["sharp_angle=25", "shade=\"flat\""])
assert p["remesh"] == "none" and p["sharp_angle"] == 25 and p["shade"] == "flat"
assert build_profile("humanoid")["symmetry"] == "X"
try:
    build_profile("armor", overrides=["gibtsnicht=1"]); print("FEHLER: kein Abbruch")
except SystemExit:
    print("CHECK 02 OK")
