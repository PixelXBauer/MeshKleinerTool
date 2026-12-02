import os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from meshopt import scene_io
from meshopt.config import build_profile
from meshopt.lod import build_lods, default_budgets

# Budgets: 100/50/25 % absteigend, nie unter 8 KB.
b = default_budgets(3, 180 * 1024)
assert b == [180 * 1024, 90 * 1024, 45 * 1024], b
b2 = default_budgets(4, 100 * 1024)
assert b2[3] == 100 * 1024 // 8, b2

scene_io.reset_scene()
scene_io.import_any("test_assets/raw_weapon.glb")
obj = scene_io.join_meshes()
scene_io.normalize(obj)

prof = build_profile("weapon")
tmp = tempfile.mkdtemp(prefix="lod_chk_")
out = "tests/_23_weapon.glb"
res = build_lods(obj, prof, out, 3, 40 * 1024, tmp, "none", 1.0)

assert len(res) == 3, res
assert res[0]["level"] == 0 and res[0]["file_kb"] is None, res[0]
for r in res[1:]:
    assert os.path.exists(r["path"]), r
    assert os.path.getsize(r["path"]) > 0, r
    assert r["path"].endswith(f"_LOD{r['level']}.glb"), r["path"]
# Stufen werden kleiner und dreiecksaermer.
assert res[1]["tris"] <= res[0]["tris"] and res[2]["tris"] <= res[1]["tris"], res
assert res[1]["file_kb"] >= res[2]["file_kb"], res
print("CHECK 23 OK", [(r["level"], r["tris"], r["file_kb"]) for r in res])
for r in res[1:]:
    os.remove(r["path"])
