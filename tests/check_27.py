import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from meshopt import scene_io
from meshopt.config import build_profile
from meshopt.export import export_fbx

scene_io.reset_scene()
scene_io.import_any("test_assets/raw_weapon.glb")
obj = scene_io.join_meshes()
scene_io.normalize(obj)

prof = build_profile("weapon")
out = "tests/_27_weapon.fbx"
size = export_fbx(obj, out, prof, scale=0.5)
assert os.path.exists(out), out
assert size > 0 and size == os.path.getsize(out), (size, os.path.getsize(out))

# FBX muss sich wieder importieren lassen (mind. 1 Mesh).
scene_io.reset_scene()
scene_io.import_any(out)
o2 = scene_io.join_meshes()
tris = sum(len(p.vertices) - 2 for p in o2.data.polygons)
assert tris > 0, tris
print("CHECK 27 OK FBX", round(size / 1024, 1), "KB,", tris, "Tris")
os.remove(out)
