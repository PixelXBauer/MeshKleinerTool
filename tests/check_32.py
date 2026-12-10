"""CHECK 32: Rundung (Block 7).

Default aendert nichts, Weighted Normals sind byte-neutral,
Taubin bleibt im Verschiebungs-Limit, aendert die Topologie nicht und schont 'protect'.

Aufruf: blender -b --factory-startup -P tests/check_32.py
"""
import os
import random
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import bpy  # noqa: E402
import bmesh  # noqa: E402

from meshopt import rundung, scene_io  # noqa: E402
from meshopt.config import RUNDUNG_PRESETS, build_profile  # noqa: E402
from meshopt.export import export_glb  # noqa: E402
from meshopt.reduce import apply_shading  # noqa: E402

scene_io.reset_scene()
me = bpy.data.meshes.new("s")
bm = bmesh.new()
bmesh.ops.create_icosphere(bm, subdivisions=3, radius=1.0)
rnd = random.Random(1)
for v in bm.verts:
    v.co *= 1.0 + rnd.uniform(-0.01, 0.01)        # leichtes "KI-Rauschen"
bm.to_mesh(me)
bm.free()
base = bpy.data.objects.new("asset", me)
bpy.context.scene.collection.objects.link(base)
top = [v.index for v in me.vertices if v.co.z > 0.5]
base.vertex_groups.new(name="protect").add(top, 0.95, "REPLACE")
tmp = tempfile.mkdtemp(prefix="chk32_")


def build(**ov):
    prof = build_profile("humanoid")
    prof.update(ov)
    c = scene_io.duplicate(base, "cand")
    c.vertex_groups.clear()
    st = rundung.post_smooth(c, base, prof)
    apply_shading(c, prof)
    rundung.apply_normal_mode(c, prof)
    size = export_glb(c, os.path.join(tmp, "c.glb"), prof, with_materials=False)
    co = [tuple(v.co) for v in c.data.vertices]
    custom = bool(getattr(c.data, "has_custom_normals", False))
    scene_io.delete_obj(c)
    return size, co, custom, st


# Presets muessen existieren und "original" = leer (Legacy).
assert set(RUNDUNG_PRESETS) >= {"original", "leicht", "mittel"}, RUNDUNG_PRESETS
assert RUNDUNG_PRESETS["original"] == {}, "original muss leer = Legacy sein"

s0, co0, cu0, st0 = build()
assert st0 == {} and not cu0, "Default muss ein No-Op sein"
s1, co1, cu1, _ = build(normal_mode="weighted")
assert cu1, "Weighted Normals nicht angewendet"
assert s1 == s0 and co1 == co0, f"WN nicht byte-neutral ({s0} -> {s1})"
s2, co2, _, st = build(post_smooth_iters=4)
assert len(co2) == len(co0), "Taubin hat die Topologie veraendert"
assert 0 < st["max_disp"] <= 0.006 + 1e-9, st
moved = [sum((a - b) ** 2 for a, b in zip(p, q)) ** 0.5 for p, q in zip(co2, co0)]
top_set = set(top)
m_top = sum(moved[i] for i in top_set) / len(top_set)
m_rest = sum(m for i, m in enumerate(moved) if i not in top_set) / (len(moved) - len(top_set))
assert m_top < 0.25 * m_rest, f"Schutzgruppe wirkt nicht ({m_top:.5f} vs {m_rest:.5f})"
print(f"CHECK 32 OK  glb {s0} B (WN {s1} B)  Taubin max {st['max_disp']:.4f}  "
      f"geschuetzt {m_top:.5f} / frei {m_rest:.5f}")
