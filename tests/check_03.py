import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from meshopt.cli import parse_args
a = parse_args(["--input", "a.glb", "--output", "b.glb", "--profile", "armor",
                "--tex-size", "128", "--draco", "--set", "min_tris=500"])
assert a.prof["tex_size"] == 128 and a.prof["draco"] is True and a.prof["min_tris"] == 500
assert a.target_kb == 180.0
print("CHECK 03 OK")
