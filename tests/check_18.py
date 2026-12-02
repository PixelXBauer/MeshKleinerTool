import os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from meshopt import scene_io
from meshopt.config import build_profile
from meshopt.cleanup import cleanup
from meshopt.features import build_protect_group
from meshopt.reduce import make_candidate
from meshopt.texture import bake_basecolor
p = build_profile("armor")
scene_io.reset_scene(); scene_io.import_any("test_assets/raw_armor.glb")
obj = scene_io.join_meshes(); scene_io.normalize(obj); scene_io.strip_mesh_data(obj)
high = scene_io.duplicate(obj, "high")
cleanup(obj, p); g, _ = build_protect_group(obj, p)
low = make_candidate(obj, 0.03, p, g)
img = bake_basecolor(high, low, 128, tempfile.mkdtemp())
px = list(img.pixels)[0::4]
assert max(px) - min(px) > 0.1, "Bild ist einfarbig -> Bake fehlgeschlagen"
print("CHECK 18 OK Bake", tuple(img.size), "Wertebereich", round(min(px), 2), round(max(px), 2))
