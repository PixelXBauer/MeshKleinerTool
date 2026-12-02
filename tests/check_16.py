import os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from meshopt import scene_io
from meshopt.config import build_profile
from meshopt.cleanup import cleanup
from meshopt.features import pre_smooth, limited_dissolve, build_protect_group
from meshopt.reduce import search_ratio
p = build_profile("weapon")
scene_io.reset_scene(); scene_io.import_any("test_assets/raw_weapon.glb")
obj = scene_io.join_meshes(); scene_io.normalize(obj); scene_io.strip_mesh_data(obj)
cleanup(obj, p); pre_smooth(obj, p); limited_dissolve(obj, p["planar_angle"]); build_protect_group(obj, p)
best, size, hist = search_ratio(obj, p, 120 * 1024, tempfile.mkdtemp(), "none")
assert size <= 120 * 1024 and size > 0.8 * 120 * 1024 and len(hist) <= p["max_iter"]
print(f"CHECK 16 OK {size/1024:.1f} KB nach {len(hist)} Iterationen")
