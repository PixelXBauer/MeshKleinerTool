import os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from meshopt import scene_io
from meshopt.texture import bake_vertex_colors

scene_io.reset_scene()
scene_io.import_any("test_assets/raw_armor.glb")
obj = scene_io.join_meshes()
scene_io.normalize(obj)

high = scene_io.duplicate(obj, "high")
low = scene_io.duplicate(obj, "low")

tmp = tempfile.mkdtemp(prefix="vcol_chk_")
name = bake_vertex_colors(high, low, tmp)
assert name in [a.name for a in low.data.color_attributes], name
attr = low.data.color_attributes[name]
vals = [c for col in attr.data for c in col.color[:3]]
assert len(vals) > 0, "keine Farbwerte"
spread = max(vals) - min(vals)
assert spread > 0.05, f"Vertex-Farben einfarbig (spread={spread:.3f}) -> Bake fehlgeschlagen"
# Keine Bilder mehr am Low.
from meshopt.texture import material_images
assert material_images(low) == [], "Texturen wurden nicht entfernt"
print("CHECK 25 OK", name, "spread", round(spread, 3), "verts", len(low.data.vertices))
