"""CHECK 29 (ohne Blender lauffaehig): Profile + Pixel-Fill.

1) humanoid bleibt bit-genau beim alten Verhalten (alle neuen Schalter = Legacy).
2) armor / weapon / humanoid_armor haben die Kleinteil-/Bake-Verbesserungen aktiv.
3) fill_bake: Fehltreffer-Speckles (0,0,0) in einer Insel werden gefuellt, eine
   ECHTE schwarze Flaeche bleibt schwarz, der Hintergrund wird mit Inselfarben
   gefuellt (kein Schwarz mehr fuer Mipmaps), Normal-Map-Loecher werden gefuellt.

Aufruf:  py tests/check_29.py
"""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from meshopt.config import BASE_PROFILE, build_profile  # noqa: E402
from meshopt.pixfill import SENTINEL, fill_bake  # noqa: E402

# --- 1) Legacy fuer humanoid ---------------------------------------------------
h = build_profile("humanoid")
legacy = dict(keep_island_faces=0, internal_test="front", orient_mode="global",
              clean_bake_source=False, remesh_scope="all", small_part_rel=0.0,
              uv_angle=60.0, uv_padding_px=0, uv_min_part_share=0.0,
              bake_cage="fixed", bake_extrusion=0.02, bake_ray_dist=0.1,
              bake_explode=False, bake_samples=1, bake_supersample=1,
              bake_fill="none", bake_margin=4)
for k, v in legacy.items():
    assert h[k] == v, (k, h[k], v)
    assert BASE_PROFILE[k] == v, (k, BASE_PROFILE[k], v)

# --- 2) neue Profile -----------------------------------------------------------
for name in ("armor", "weapon", "humanoid_armor"):
    p = build_profile(name)
    assert p["bake_cage"] == "adaptive" and p["bake_explode"], name
    assert p["internal_test"] == "both" and p["orient_mode"] == "island", name
    assert p["uv_padding_px"] > 0 and p["bake_fill"] == "dilate", name
    assert p["small_part_rel"] > 0 and p["keep_island_faces"] > 0, name
assert build_profile("armor")["remesh_scope"] == "safe"
assert build_profile("humanoid_armor")["remesh_scope"] == "safe"
assert build_profile("humanoid_armor")["symmetry"] == "X"

# --- 3) Pixel-Fill -------------------------------------------------------------
H = W = 32
img = np.zeros((H, W, 4), np.float32)
img[...] = (*SENTINEL, 1.0)                      # alles "nicht beschrieben"
img[4:20, 4:20] = (0.6, 0.4, 0.2, 1.0)           # Insel A (braun)
img[8, 8] = img[12, 15] = (0.0, 0.0, 0.0, 1.0)   # zwei Fehltreffer-Speckles
img[22:30, 22:30] = (0.0, 0.0, 0.0, 1.0)         # Insel B: echt schwarz (z.B. Leder)
out, st = fill_bake(img)
assert st["miss_px"] == 2, st
assert np.allclose(out[8, 8, :3], (0.6, 0.4, 0.2), atol=1e-5), out[8, 8]
assert np.allclose(out[12, 15, :3], (0.6, 0.4, 0.2), atol=1e-5), out[12, 15]
assert np.allclose(out[25, 25, :3], 0.0), "echte schwarze Flaeche wurde verfaelscht"
assert not np.any(np.all(np.abs(out[..., :3] - SENTINEL) < 1e-3, axis=-1)), "Sentinel uebrig"
assert np.allclose(out[0, 0, :3], (0.6, 0.4, 0.2), atol=1e-5), out[0, 0]  # Hintergrund = Inselfarbe
assert np.all(out[..., 3] == 1.0)

nm = np.zeros((H, W, 4), np.float32)
nm[...] = (*SENTINEL, 1.0)
nm[2:30, 2:30] = (0.5, 0.5, 1.0, 1.0)
nm[10:12, 10:12] = 0.0                           # 2x2 Fehltreffer-Cluster
out_n, st_n = fill_bake(nm, normal_map=True)
assert st_n["miss_px"] == 4, st_n
assert np.allclose(out_n[10:12, 10:12, :3], (0.5, 0.5, 1.0), atol=1e-5)

print("CHECK 29 OK  humanoid=Legacy, neue Profile aktiv, Pixel-Fill:",
      f"{st['miss_px']}+{st_n['miss_px']} Fehltreffer gefuellt, Coverage {st['coverage']}")
