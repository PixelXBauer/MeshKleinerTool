import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from meshopt import scene_io
from meshopt.config import build_profile
from meshopt.cleanup import cleanup
from meshopt.health import mesh_health
scene_io.reset_scene(); scene_io.import_any("test_assets/raw_weapon.glb")
obj = scene_io.join_meshes(); scene_io.normalize(obj); scene_io.strip_mesh_data(obj)
st = cleanup(obj, build_profile("weapon")); h = mesh_health(obj)
assert st["verts_merged"] > 1000 and h["duplicate_verts"] == 0 and h["islands"] < 50
print("CHECK 08 OK", st, "Inseln:", h["islands"])
