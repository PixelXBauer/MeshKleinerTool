import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from meshopt import scene_io
from meshopt.config import NORM_SIZE
scene_io.reset_scene(); scene_io.import_any("test_assets/raw_weapon.glb")
obj = scene_io.join_meshes(); scene_io.strip_mesh_data(obj)
f = scene_io.normalize(obj); mn, mx = scene_io.bbox(obj)
assert abs(max(mx - mn) - NORM_SIZE) < 1e-4, max(mx - mn)
c = scene_io.duplicate(obj, "kopie"); m = c.modifiers.new("d", "DECIMATE"); m.ratio = 0.1
scene_io.apply_modifiers(c)
assert len(c.data.polygons) < len(obj.data.polygons) * 0.2 and not c.modifiers
scene_io.delete_obj(c)
print("CHECK 05 OK Rückskalierung", round(f, 4))
