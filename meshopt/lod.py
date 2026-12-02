"""E2: LOD-Kette -- mehrere Detailstufen (LOD0..N-1) mit gestaffeltem Groessenbudget.

Jede Stufe wird unabhaengig aus derselben Reduktionsbasis erzeugt (kein Kaskaden-
Fehler) und als eigene GLB neben die Hauptdatei geschrieben: `<name>_LOD1.glb` usw.
LOD0 ist der bereits exportierte Haupt-Output. Budgets: 100 / 50 / 25 % (danach /2).
"""
import os

from . import scene_io, util
from .export import export_glb
from .reduce import search_ratio, tri_count
from .texture import bake_basecolor, bake_vertex_colors


def _suffix(path: str, level: int) -> str:
    """Pfad der Stufe: haupt.glb -> haupt_LOD1.glb (LOD0 bleibt der Haupt-Output)."""
    root, ext = os.path.splitext(path)
    return f"{root}_LOD{level}{ext}"


def default_budgets(levels: int, base_target: int) -> list[int]:
    """Groessenbudgets je Stufe. Stufe 0 = voll (base_target), danach je halbiert.

    Mindestbudget 8 KB, damit winzige Meshes nicht ins Leere laufen.
    """
    out = []
    for i in range(levels):
        out.append(max(8 * 1024, int(base_target / (2 ** i))))
    return out


def build_lods(base, prof: dict, out_path: str, levels: int, target: int,
               tmpdir: str, tex_mode: str, rescale: float, high=None,
               tex_size: int | None = None):
    """Baut alle LOD-Stufen (1..levels-1) und exportiert sie neben `out_path`.

    Rueckgabe: Liste von Dicts {level, tris, file_kb, under_target, path}.
    LOD0 = 100 % Budget = entspricht dem Haupt-Export und wird mitgefuehrt.

    Bugfix: im Modus "bake" bekamen die LODs neue Smart-UVs, aber KEINEN neuen
    Bake -- exportiert wurde das Original-Material (Hunyuan-Textur) auf den neuen
    UVs = voellig verwuerfelte Textur ("Pixelbrei"). Jetzt wird jede Stufe aus
    `high` gebackt (Texturgroesse je Stufe halbiert, min. tex_min_size).
    """
    budgets = default_budgets(levels, target)
    uv_mode = tex_mode if tex_mode in ("keep", "bake") else "none"
    vcol = tex_mode == "vertex"
    src = high if high is not None else base
    post = (lambda c: bake_vertex_colors(src, c, tmpdir, prof)) if vcol else None
    if tex_mode == "bake" and high is None:
        util.log("  WARNUNG: LOD-Bake ohne Bake-Quelle -> LODs ohne Textur")
        uv_mode = "none"
    results = [dict(level=0, tris=tri_count(base), path=os.path.abspath(out_path),
                    budget_kb=round(budgets[0] / 1024, 1), file_kb=None)]
    for level in range(1, levels):
        budget = budgets[level]
        util.log(f"LOD {level}: Budget {budget / 1024:.1f} KB "
                 f"({int(100 / (2 ** level))} %) von {tri_count(base)} Tris")
        path = _suffix(out_path, level)
        lod_tex = max(prof["tex_min_size"], (tex_size or prof["tex_size"]) >> level)
        geo_budget = budget
        if uv_mode == "bake":
            geo_budget = max(8 * 1024, budget - int(lod_tex * lod_tex * 0.3) - 2048)
        cand, _size, _hist = search_ratio(base, prof, geo_budget, tmpdir, uv_mode,
                                          post=post, vertex_colors=vcol, tex_size=lod_tex)
        if uv_mode == "bake":
            bake_basecolor(high, cand, lod_tex, tmpdir, prof)
        use_mats = tex_mode not in ("none", "vertex") and uv_mode != "none"
        size = export_glb(cand, path, prof, with_materials=use_mats,
                          scale=rescale, vertex_colors=vcol)
        util.log(f"  LOD {level}: {tri_count(cand)} Tris -> {size / 1024:.1f} KB "
                 f"({'OK' if size <= budget else 'UEBER Budget'})")
        results.append(dict(level=level, tris=tri_count(cand),
                            path=os.path.abspath(path),
                            budget_kb=round(budgets[level] / 1024, 1),
                            file_kb=round(size / 1024, 1),
                            under_target=size <= budgets[level]))
        scene_io.delete_obj(cand)
    return results
