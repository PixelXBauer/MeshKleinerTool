import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from meshopt import scene_io
from meshopt.config import build_profile
from meshopt.features import build_protect_group

scene_io.reset_scene()
scene_io.import_any("test_assets/raw_humanoid.glb")
obj = scene_io.join_meshes()
scene_io.normalize(obj)
scene_io.strip_mesh_data(obj)

# ohne Hand-Region (andere Schutzquellen aus, um den E5-Effekt zu isolieren)
p_off = build_profile("humanoid")
p_off["hand_region"] = None
p_off["boundary_weight"] = 0.0
p_off["sharp_weight"] = 0.0
p_off["protect_regions"] = []
name_off, n_off = build_protect_group(obj, p_off)

# mit Hand-Region (gleiche Basis, nur Hand an)
p_on = build_profile("humanoid")
p_on["boundary_weight"] = 0.0
p_on["sharp_weight"] = 0.0
p_on["protect_regions"] = []
assert p_on["hand_region"], "Profil humanoid hat keine hand_region"
name_on, n_on = build_protect_group(obj, p_on)

# X-Extremwerte muessen jetzt geschuetzt sein (Gewicht >= 0.9).
mn, mx = scene_io.bbox(obj)
span = mx.x - mn.x
edge_k = 0.04 * span         # die aeussersten 4 % je Seite
vg = obj.vertex_groups["protect"]
edge_w = [g.weight for v in obj.data.vertices
          if v.co.x <= mn.x + edge_k or v.co.x >= mx.x - edge_k
          for g in v.groups if g.group == vg.index]
assert edge_w, "keine Rand-Vertices gefunden"
assert min(edge_w) >= 0.9 - 1e-5, (min(edge_w), max(edge_w))
assert n_on > n_off, (n_on, n_off)
print(f"CHECK 26 OK  Hand-Region schuetzt {n_on - n_off} Vertices mehr",
      f"(min Randgewicht {min(edge_w)})")
