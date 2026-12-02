import os, sys, json
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from meshopt import scene_io
from meshopt.health import mesh_health
scene_io.reset_scene(); scene_io.import_any("test_assets/raw_weapon.glb")
obj = scene_io.join_meshes(); scene_io.normalize(obj)
h = mesh_health(obj)
assert h["duplicate_verts"] > 1000 and h["islands"] > 100 and not h["watertight"]
print("CHECK 07 OK", json.dumps({k: h[k] for k in ("tris", "islands", "duplicate_verts", "boundary_edges")}))
