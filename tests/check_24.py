import os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from meshopt import scene_io
from meshopt.texture import bake_normal, uv_unwrap

scene_io.reset_scene()
scene_io.import_any("test_assets/raw_weapon.glb")
obj = scene_io.join_meshes()
scene_io.normalize(obj)

# high = Original, low = stark reduzierte Kopie mit eigenen UVs.
high = scene_io.duplicate(obj, "high")
low = scene_io.duplicate(obj, "low")
low.data.polygons.foreach_set("use_smooth", [True] * len(low.data.polygons))
uv_unwrap(low)

tmp = tempfile.mkdtemp(prefix="nrm_chk_")
img = bake_normal(high, low, 128, tmp)
assert img.size[0] == 128 and img.size[1] == 128, img.size
assert img.colorspace_settings.name == "Non-Color", img.colorspace_settings.name
assert os.path.exists(img.filepath_raw), img.filepath_raw
assert os.path.getsize(img.filepath_raw) > 0

# Material des Low hat einen NormalMap-Node mit genau diesem Bild.
mat = low.data.materials[0]
nmaps = [n for n in mat.node_tree.nodes if n.type == "NORMAL_MAP"]
assert len(nmaps) == 1, nmaps
src = nmaps[0].inputs["Color"].links[0].from_node
assert src.type == "TEX_IMAGE" and src.image is img, src
assert src.image.filepath_raw == img.filepath_raw
print("CHECK 24 OK", os.path.basename(img.filepath_raw), img.size[:])
