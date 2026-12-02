import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from meshopt import scene_io
from meshopt.preview import render_preview

scene_io.reset_scene()
scene_io.import_any("test_assets/raw_humanoid.glb")
obj = scene_io.join_meshes()
scene_io.normalize(obj)

out = "tests/_22_preview.glb"
written = render_preview(obj, out, size=128, engine="auto")
assert len(written) == 2, written
for p in written:
    assert os.path.exists(p) and os.path.getsize(p) > 0, p
assert written[0].endswith("_preview_front.png"), written[0]
assert written[1].endswith("_preview_side.png"), written[1]
for p in written:
    os.remove(p)
print("CHECK 22 OK", [os.path.basename(p) for p in written])
