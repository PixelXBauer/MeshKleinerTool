import os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from meshopt import scene_io
from meshopt.texture import material_images, strip_to_basecolor, resize_images
scene_io.reset_scene(); scene_io.import_any("test_assets/raw_armor.glb")
obj = scene_io.join_meshes(); strip_to_basecolor(obj)
imgs = material_images(obj); resize_images(imgs, 128, tempfile.mkdtemp())
assert imgs and all(max(i.size) <= 128 for i in imgs)
print("CHECK 17 OK", [(i.name, tuple(i.size)) for i in imgs])
