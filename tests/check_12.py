import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from meshopt import scene_io
from meshopt.config import build_profile
from meshopt.cleanup import cleanup
from meshopt.remesh import voxel_remesh
from meshopt.health import mesh_health
p = build_profile("humanoid")
scene_io.reset_scene(); scene_io.import_any("test_assets/raw_humanoid.glb")
obj = scene_io.join_meshes(); scene_io.normalize(obj); scene_io.strip_mesh_data(obj)
cleanup(obj, p); info = voxel_remesh(obj, p); h = mesh_health(obj)
assert h["watertight"] and info["attempts"] >= 1
print("CHECK 12 OK", info, "Tris", h["tris"])
