import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from meshopt import scene_io
from meshopt.config import build_profile
from meshopt.cleanup import cleanup
from meshopt.features import pre_smooth, limited_dissolve
p = build_profile("weapon")
scene_io.reset_scene(); scene_io.import_any("test_assets/raw_weapon.glb")
obj = scene_io.join_meshes(); scene_io.normalize(obj); scene_io.strip_mesh_data(obj)
cleanup(obj, p); n0 = len(obj.data.polygons)
pre_smooth(obj, p); limited_dissolve(obj, p["planar_angle"]); n1 = len(obj.data.polygons)
assert n1 < n0 * 0.8, (n0, n1)
print(f"CHECK 13 OK Planar-Dissolve {n0} -> {n1} Faces")
