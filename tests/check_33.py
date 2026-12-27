"""CHECK 33: B1 -- Mesh-Vorschau aus drei Perspektiven.

Prueft die neue Funktion render_preview_views() an einem einfachen,
ABSICHTLICH ASYMMETRISCHEN Testmesh (Quader mit Ausleger nach +X und
Aufsatz nach +Z) in einem temporaeren Ordner:

  * front/side/top werden geschrieben und sind nicht leer,
  * die drei Ansichten unterscheiden sich (Perspektiven wirken),
  * das Mesh ist vollstaendig im Bild (nicht am Rand abgeschnitten),
  * mit --textur wird die vorhandene Textur sichtbar (Farbe statt Grau),
  * die Eingabe-GLB bleibt unveraendert (Render aendert nichts),
  * die ALTEN Vorschaufunktionen (render_preview, front+side) sind unveraendert.

Aufruf: blender -b --factory-startup -P tests/check_33.py
"""
import hashlib
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import bmesh  # noqa: E402
import bpy  # noqa: E402

from meshopt import scene_io  # noqa: E402
from meshopt.preview import render_preview, render_preview_views  # noqa: E402


def _sha1(path: str) -> str:
    h = hashlib.sha1()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _build_asymmetric():
    """Asymmetrisches Testmesh: Koerper + Ausleger (+X) + Aufsatz (+Z) + Grundplatte."""
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)                       # Koerper
    res = bmesh.ops.create_cube(bm, size=1.0)                 # Ausleger nach +X
    for v in res["verts"]:
        v.co.x = v.co.x * 0.5 + 0.9
        v.co.z = v.co.z * 0.3
    res = bmesh.ops.create_cube(bm, size=1.0)                 # Aufsatz nach +Z
    for v in res["verts"]:
        v.co.z = v.co.z * 0.5 + 0.9
        v.co.x = v.co.x * 0.4
    # Textur (kraeftige Farbe), damit --textur pruefbar ist.
    me = bpy.data.meshes.new("asym")
    bm.to_mesh(me)
    bm.free()
    obj = bpy.data.objects.new("asym", me)
    bpy.context.scene.collection.objects.link(obj)
    scene_io.select_only([obj])
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.smart_project(angle_limit=1.15, island_margin=0.02)
    bpy.ops.object.mode_set(mode="OBJECT")
    img = bpy.data.images.new("T_asym", 64, 64)
    img.generated_color = (0.9, 0.15, 0.15, 1.0)             # rot -> klar von Grau unterscheidbar
    img.pack()
    mat = bpy.data.materials.new("M_asym")
    mat.use_nodes = True
    nt = mat.node_tree
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = img
    nt.links.new(tex.outputs["Color"], nt.nodes["Principled BSDF"].inputs["Base Color"])
    me.materials.append(mat)
    return obj


def _png_stats(path: str):
    """(nicht_leer, mittlere_Helligkeit, farbanteil) eines PNG ueber Blender-Image.

    Gibt (has_pixels, mean, colorful) zurueck. colorful = Anteil Pixel mit
    deutlich unterschiedlichen R/G/B-Kanaelen (Textur statt Grau).
    """
    img = bpy.data.images.load(path)
    try:
        w, h = img.size
        px = list(img.pixels)
        n = w * h
        assert n > 0
        opaque = colorful = 0
        tot = 0.0
        for i in range(n):
            r, g, b, a = px[4 * i], px[4 * i + 1], px[4 * i + 2], px[4 * i + 3]
            if a > 0.5:
                opaque += 1
                tot += (r + g + b) / 3.0
                if max(r, g, b) - min(r, g, b) > 0.15:
                    colorful += 1
        return opaque / n, (tot / opaque if opaque else 0.0), (colorful / opaque if opaque else 0.0)
    finally:
        bpy.data.images.remove(img)


def _bbox_mask(path: str):
    """(xmin,ymin,xmax,ymax) des nicht-transparenten Bereichs (0..1), oder None."""
    img = bpy.data.images.load(path)
    try:
        w, h = img.size
        px = list(img.pixels)
        xs, ys = [], []
        for y in range(h):
            for x in range(w):
                if px[4 * (y * w + x) + 3] > 0.5:
                    xs.append(x)
                    ys.append(y)
        if not xs:
            return None
        return (min(xs) / w, min(ys) / h, max(xs) / w, max(ys) / h)
    finally:
        bpy.data.images.remove(img)


def main():
    tmp = tempfile.mkdtemp(prefix="vorschau_chk_")
    glb = os.path.join(tmp, "asym.glb")

    # Testmesh aufbauen, exportieren (das ist die "Eingabe-GLB").
    scene_io.reset_scene()
    _build_asymmetric()
    obj = scene_io.join_meshes()
    scene_io.normalize(obj)
    scene_io.select_only([obj])
    bpy.ops.export_scene.gltf(filepath=glb, export_format="GLB", use_selection=True)
    assert os.path.getsize(glb) > 0
    glb_sha = _sha1(glb)
    glb_mtime = os.path.getmtime(glb)

    basis = os.path.join(tmp, "vorschau")

    # --- B1: drei Ansichten ---
    scene_io.reset_scene()
    scene_io.import_any(glb)
    obj = scene_io.join_meshes()
    scene_io.normalize(obj)
    written = render_preview_views(obj, basis, size=256, engine="auto")
    erwartet = [basis + s for s in ("_front.png", "_side.png", "_top.png")]
    assert written == erwartet, written
    for p in erwartet:
        assert os.path.exists(p) and os.path.getsize(p) > 0, p

    # Vollstaendig im Bild: nichts beruehrt den Rand (kleine Toleranz).
    for p in erwartet:
        bb = _bbox_mask(p)
        assert bb is not None, "leeres Bild: %s" % p
        x0, y0, x1, y1 = bb
        assert x0 > 0.01 and y0 > 0.01 and x1 < 0.99 and y1 < 0.99, (p, bb)

    # Perspektiven unterscheiden sich (verschiedene Silhouetten).
    masks = [_bbox_mask(p) for p in erwartet]
    assert masks[0] != masks[1], "front == side: %s" % (masks,)
    assert masks[0] != masks[2], "front == top: %s" % (masks,)
    assert masks[1] != masks[2], "side == top: %s" % (masks,)

    # --- Textur sichtbar (--textur) ---
    _, _, std_color = _png_stats(erwartet[0])
    scene_io.reset_scene()
    scene_io.import_any(glb)
    obj = scene_io.join_meshes()
    scene_io.normalize(obj)
    render_preview_views(obj, os.path.join(tmp, "tex"), size=128, engine="auto", textured=True)
    _, _, tex_color = _png_stats(os.path.join(tmp, "tex_front.png"))
    assert tex_color > 0.4, "Textur nicht sichtbar (farbanteil %.3f)" % tex_color

    # --- Alt: render_preview unveraendert (genau zwei Ansichten, feste Suffixe) ---
    scene_io.reset_scene()
    scene_io.import_any(glb)
    obj = scene_io.join_meshes()
    scene_io.normalize(obj)
    alt_glb = os.path.join(tmp, "alt.glb")
    with open(alt_glb, "wb") as fh:      # Platzhalter-Ziel fuer die Suffix-Ableitung
        fh.write(b"\0")
    alt = render_preview(obj, alt_glb, size=128, engine="auto")
    assert len(alt) == 2, alt
    assert alt[0].endswith("_preview_front.png") and alt[1].endswith("_preview_side.png"), alt

    # --- Eingabe-GLB unveraendert ---
    assert _sha1(glb) == glb_sha, "Eingabe-GLB wurde veraendert!"
    assert os.path.getmtime(glb) == glb_mtime, "Eingabe-GLB mtime geaendert!"

    print("CHECK 33 OK")
    print("  drei Ansichten:", [os.path.basename(p) for p in erwartet])
    print("  Silhouetten:", masks)
    print("  Farbanteil Standard %.3f / Textur %.3f" % (std_color, tex_color))
    print("  Eingabe-GLB-SHA1 stabil:", glb_sha[:12])


if __name__ == "__main__":
    main()
