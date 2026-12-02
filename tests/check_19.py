import json, sys
for name in ("humanoid", "weapon", "armor"):
    r = json.load(open(f"tests/_19_{name}.report.json", encoding="utf-8"))
    f = r["final"]
    assert f["under_target"] and f["non_manifold_edges"] == 0, (name, f)
    print(name, f["file_kb"], "KB", f["tris"], "Tris", "wasserdicht:", f["watertight"])
print("CHECK 19 OK")
