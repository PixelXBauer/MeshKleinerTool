import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import bpy
from meshopt import scene_io
scene_io.reset_scene()
scene_io.import_any("test_assets/raw_weapon.glb")
obj = scene_io.join_meshes()
meshes = [o for o in bpy.context.scene.objects if o.type == "MESH"]
assert len(meshes) == 1 and obj.name == "asset"
print("CHECK 04 OK", len(obj.data.polygons), "Faces")
