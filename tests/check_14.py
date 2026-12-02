import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from meshopt import scene_io
from meshopt.config import build_profile
from meshopt.cleanup import cleanup
from meshopt.features import build_protect_group
p = build_profile("weapon")
scene_io.reset_scene(); scene_io.import_any("test_assets/raw_weapon.glb")
obj = scene_io.join_meshes(); scene_io.normalize(obj); scene_io.strip_mesh_data(obj)
cleanup(obj, p); name, n = build_protect_group(obj, p)
frac = n / len(obj.data.vertices)
ws = [g.weight for v in obj.data.vertices for g in v.groups]
assert name in obj.vertex_groups and 0.01 < frac < 0.7 and max(ws) <= 0.95
print(f"CHECK 14 OK geschützt: {n} Vertices ({frac:.0%})")
