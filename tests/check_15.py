import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from meshopt import scene_io
from meshopt.config import build_profile
from meshopt.cleanup import cleanup
from meshopt.features import pre_smooth, limited_dissolve, build_protect_group
from meshopt.reduce import make_candidate, tri_count
from meshopt.health import mesh_health
p = build_profile("armor")
scene_io.reset_scene(); scene_io.import_any("test_assets/raw_armor.glb")
obj = scene_io.join_meshes(); scene_io.normalize(obj); scene_io.strip_mesh_data(obj)
cleanup(obj, p); pre_smooth(obj, p); limited_dissolve(obj, p["planar_angle"])
g, _ = build_protect_group(obj, p)
c = make_candidate(obj, 0.03, p, g); h = mesh_health(c)
assert tri_count(c) < tri_count(obj) * 0.06 and h["non_manifold_edges"] == 0
print("CHECK 15 OK", tri_count(obj), "->", tri_count(c), "Tris, wasserdicht:", h["watertight"])
