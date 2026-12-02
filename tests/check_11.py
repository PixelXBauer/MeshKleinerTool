import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from meshopt import scene_io
from meshopt.config import build_profile
from meshopt.cleanup import cleanup
from meshopt.health import mesh_health
for name in ("humanoid", "weapon", "armor"):
    scene_io.reset_scene(); scene_io.import_any(f"test_assets/raw_{name}.glb")
    obj = scene_io.join_meshes(); scene_io.normalize(obj); scene_io.strip_mesh_data(obj)
    cleanup(obj, build_profile(name)); h = mesh_health(obj)
    assert h["watertight"] and h["flipped_edges"] == 0, (name, h)
    print(name, "Inseln", h["islands"], "Tris", h["tris"])
print("CHECK 11 OK")
