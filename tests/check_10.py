import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from meshopt import scene_io
from meshopt.config import build_profile
from meshopt.cleanup import cleanup
scene_io.reset_scene(); scene_io.import_any("test_assets/raw_weapon.glb")
obj = scene_io.join_meshes(); scene_io.normalize(obj); scene_io.strip_mesh_data(obj)
st = cleanup(obj, build_profile("weapon"))
assert st["internal_faces_removed"] > 0, st
print("CHECK 10 OK innere Faces entfernt:", st["internal_faces_removed"])
