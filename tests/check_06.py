import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from meshopt import scene_io
from meshopt.export import export_glb
from meshopt.config import build_profile
scene_io.reset_scene(); scene_io.import_any("test_assets/raw_weapon.glb")
obj = scene_io.join_meshes(); prof = build_profile("weapon")
a = export_glb(obj, "tests/_06_a.glb", prof, with_materials=True)
b = export_glb(obj, "tests/_06_b.glb", prof, with_materials=False)
assert b < a, (a, b)
print(f"CHECK 06 OK mit Material {a/1024:.0f} KB, ohne {b/1024:.0f} KB")
