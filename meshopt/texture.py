"""Textur-Verarbeitung: Materialien entschlacken, Bilder verkleinern, UV/Bake.

Teil 1: material_images, strip_to_basecolor, remove_all_images, resize_images.
Teil 2 (dieser Schritt): uv_unwrap, bake_basecolor.
"""
import math
import os

import bmesh
import bpy
import numpy as np

from . import scene_io
from .bake import bake_margin_px, finish_bake_image, new_bake_image, run_bake
from .config import BASE_PROFILE
from .util import log

# Statistik des letzten Bakes je Kanal (fuer den Report).
LAST_STATS = {}


def _full(prof) -> dict:
    """Profil mit Basis-Defaults auffuellen. prof=None -> exakt altes Verhalten."""
    return dict(BASE_PROFILE, **(prof or {}))


def _op_props(op) -> set:
    return {p.identifier for p in op.get_rna_type().properties}


def material_images(obj) -> list:
    """Alle Bilder aus TEX_IMAGE-Nodes der Materialien des Objekts."""
    out = []
    for mat in obj.data.materials:
        if mat and mat.node_tree:
            out += [n.image for n in mat.node_tree.nodes if n.type == "TEX_IMAGE" and n.image]
    return out


def strip_to_basecolor(obj) -> None:
    """Nur die Base-Color-Textur behalten (Normal/ORM kosten viel Platz)."""
    for mat in obj.data.materials:
        if not (mat and mat.node_tree):
            continue
        nt = mat.node_tree
        bsdf = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
        keep = set()
        if bsdf and bsdf.inputs["Base Color"].is_linked:
            src = bsdf.inputs["Base Color"].links[0].from_node
            if src.type == "TEX_IMAGE":
                keep.add(src.name)
        for n in list(nt.nodes):
            if n.type in ("TEX_IMAGE", "NORMAL_MAP", "SEPARATE_COLOR", "SEPRGB") and n.name not in keep:
                nt.nodes.remove(n)
        if bsdf:
            for name, val in (("Metallic", 0.0), ("Roughness", 0.8)):
                if not bsdf.inputs[name].is_linked:
                    bsdf.inputs[name].default_value = val


def remove_all_images(obj) -> None:
    """Alle TEX_IMAGE-Nodes entfernen (keine Textur im Export)."""
    for mat in obj.data.materials:
        if mat and mat.node_tree:
            for n in [n for n in mat.node_tree.nodes if n.type == "TEX_IMAGE"]:
                mat.node_tree.nodes.remove(n)


def resize_images(images, size: int, tmpdir: str) -> None:
    """Bilder groesser als `size` verkleinern und als PNG nach tmpdir speichern.

    Die JPEG/WebP-Kodierung uebernimmt anschliessend der glTF-Exporter.
    """
    for img in images:
        if img.size[0] > size or img.size[1] > size:
            img.scale(size, size)
        p = os.path.join(tmpdir, f"{bpy.path.clean_name(img.name)}.png")
        img.filepath_raw = p
        img.file_format = "PNG"
        img.save()


def uv_margin_fraction(prof: dict, tex_size) -> float | None:
    """Insel-Abstand als Bruchteil der UV-Flaeche aus Pixel-Padding.

    Alt: island_margin=0.02 fest. Bei 256 px sind das ~5 px, bei 64 px nur 1.3 px
    -- weniger als der Bake-Margin (4 px) und viel zu wenig fuer Mipmaps.
    Neu: Abstand = 2 * uv_padding_px Pixel der ZIELTEXTUR (jede Insel bekommt
    ihr eigenes Padding), Obergrenze 25 %.
    """
    pad = prof.get("uv_padding_px", 0)
    if not pad or not tex_size:
        return None
    return min(0.25, 2.0 * pad / float(tex_size))


def _boost_small_parts(obj, min_share: float, max_boost: float) -> bool:
    """UVs kleiner Mesh-Inseln vergroessern (vor dem Neu-Packen).

    Smart-Project packt alle Inseln mit EINHEITLICHER Texeldichte. Ein Emblem mit
    0.3 % der Oberflaeche bekommt so auch nur 0.3 % der Textur -- bei 256 px
    sind das ~14x14 Texel inkl. Padding. Hier bekommt jede Mesh-Insel mindestens
    `min_share` der UV-Flaeche (lineare Skalierung max. `max_boost`).
    Bei nur einer Mesh-Insel (normaler Humanoid) passiert nichts.
    """
    from .cleanup import island_area
    from .health import islands
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    uv = bm.loops.layers.uv.active
    if uv is None:
        bm.free()
        return False
    bm.faces.index_update()
    isl = islands(bm)
    if len(isl) < 2:
        bm.free()
        return False
    areas = [island_area(c) for c in isl]
    total = sum(areas) or 1.0
    changed = False
    for comp, a in zip(isl, areas):
        share = a / total
        if share <= 0 or share >= min_share:
            continue
        f = min(max_boost, (min_share / share) ** 0.5)
        if f <= 1.01:
            continue
        loops = [lp for fa in comp for lp in fa.loops]
        cu = sum(lp[uv].uv.x for lp in loops) / len(loops)
        cv = sum(lp[uv].uv.y for lp in loops) / len(loops)
        for lp in loops:
            u, v = lp[uv].uv
            lp[uv].uv = ((u - cu) * f + cu, (v - cv) * f + cv)
        changed = True
    if changed:
        bm.to_mesh(obj.data)
    bm.free()
    return changed


def _repack(obj, frac) -> None:
    """Alle UV-Inseln neu packen (Sync-Select, damit im Hintergrund alles gewaehlt ist)."""
    ts = bpy.context.scene.tool_settings
    old_sync = ts.use_uv_select_sync
    ts.use_uv_select_sync = True
    try:
        scene_io.select_only([obj])
        bpy.ops.object.mode_set(mode="EDIT")
        bpy.ops.mesh.select_all(action="SELECT")
        props = _op_props(bpy.ops.uv.pack_islands)
        kw = dict(rotate=True, margin=frac if frac is not None else 0.02)
        if frac is not None:
            kw["margin_method"] = "FRACTION"
        bpy.ops.uv.pack_islands(**{k: v for k, v in kw.items() if k in props})
    finally:
        if bpy.context.object and bpy.context.object.mode != "OBJECT":
            bpy.ops.object.mode_set(mode="OBJECT")
        ts.use_uv_select_sync = old_sync


def uv_unwrap(obj, prof: dict | None = None, tex_size: int | None = None) -> None:
    """Alle UV-Layer loeschen und per Smart-Project neu legen.

    Ohne prof/tex_size: exakt wie bisher (60 Grad, island_margin 0.02).
    Mit Profil: Padding in Pixeln der Zieltextur + Texeldichte-Ausgleich fuer
    kleine Teile (uv_min_part_share).
    """
    prof = prof or {}
    me = obj.data
    while me.uv_layers:
        me.uv_layers.remove(me.uv_layers[0])
    me.uv_layers.new(name="UVMap")
    frac = uv_margin_fraction(prof, tex_size)
    kw = dict(angle_limit=math.radians(prof.get("uv_angle", 60.0)), island_margin=0.02)
    props = _op_props(bpy.ops.uv.smart_project)
    if frac is not None and "margin_method" in props:
        kw.update(island_margin=frac, margin_method="FRACTION")
    scene_io.select_only([obj])
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.smart_project(**{k: v for k, v in kw.items() if k in props})
    bpy.ops.object.mode_set(mode="OBJECT")

    min_share = prof.get("uv_min_part_share", 0.0)
    if min_share > 0:
        layer = me.uv_layers.active
        backup = np.empty(len(layer.data) * 2, np.float32)
        layer.data.foreach_get("uv", backup)
        if _boost_small_parts(obj, min_share, prof.get("uv_max_boost", 4.0)):
            try:
                _repack(obj, frac)
            except RuntimeError as exc:      # Packen fehlgeschlagen -> Ueberlappung vermeiden
                log(f"  UV-Repack fehlgeschlagen ({exc}) -> Kleinteil-Boost verworfen")
                me.uv_layers.active.data.foreach_set("uv", backup)
                me.update()


def _target_material(low, name: str):
    """Erstes Material des Low (oder neues mit Principled BSDF)."""
    mat = low.data.materials[0] if low.data.materials else None
    if mat is None or not mat.node_tree:
        mat = bpy.data.materials.new(name)
        try:
            mat.use_nodes = True
        except AttributeError:
            pass
        low.data.materials.clear()
        low.data.materials.append(mat)
    return mat


def bake_basecolor(high, low, size: int, tmpdir: str, prof: dict | None = None):
    """Base-Color vom Original (high) auf das Low-Poly (low, mit Smart-UVs) backen.

    prof=None -> altes Verhalten (fester Cage, 1 Sample, kein Fuellen).
    """
    p = _full(prof)
    if not low.data.uv_layers:
        uv_unwrap(low, p, size)
    img = new_bake_image("T_" + low.name, size, p)
    mat = bpy.data.materials.new("M_lowpoly")
    try:
        mat.use_nodes = True
    except AttributeError:
        pass
    nt = mat.node_tree
    bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = img
    nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    bsdf.inputs["Metallic"].default_value = 0.0
    bsdf.inputs["Roughness"].default_value = 0.8
    nt.nodes.active = tex
    low.data.materials.clear()
    low.data.materials.append(mat)
    stats = run_bake(high, low, p, "DIFFUSE", pass_filter={"COLOR"},
                     margin=bake_margin_px(p), use_clear=p["bake_fill"] != "dilate")
    stats.update(finish_bake_image(img, size, p))
    LAST_STATS["basecolor"] = stats
    path = os.path.join(tmpdir, img.name + ".png")
    img.filepath_raw = path
    img.file_format = "PNG"
    img.save()
    return img


def bake_vertex_colors(high, low, tmpdir: str, prof: dict | None = None):
    """E4: Base-Color vom Original (high) pro Vertex auf das Low backen (Vertex-Color-Modus).

    Kein UV/Textur noetig -> Datei kleiner. Legt eine Color-Attribut-Schicht "Col" an,
    backt DIFFUSE/COLOR direkt in die Vertex-Farben und entfernt danach alle Texturen
    des Low. Gibt den Namen der Farb-Schicht zurueck.
    """
    p = _full(prof)
    me = low.data
    attr = me.color_attributes.get("Col") or me.color_attributes.new(
        name="Col", type="FLOAT_COLOR", domain="CORNER")
    me.color_attributes.active_color = attr
    me.attributes.active_color = attr
    # Zielmaterial mit aktivem (aber leeren) Image-Node: Bake-Ziel fuer Vertex-Farben.
    mat = _target_material(low, "M_vcol")
    img = bpy.data.images.new("tmp_vcol", 4, 4, alpha=False)
    nt = mat.node_tree
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = img
    nt.nodes.active = tex
    LAST_STATS["vertex"] = run_bake(high, low, p, "DIFFUSE", pass_filter={"COLOR"},
                                    margin=4, use_clear=True, target="VERTEX_COLORS")
    nt.nodes.remove(tex)
    bpy.data.images.remove(img)
    remove_all_images(low)
    return attr.name


def bake_normal(high, low, size: int, tmpdir: str, prof: dict | None = None):
    """E3: Normal-Map (Tangent Space) vom Original (high) auf das Low (low) backen.

    Haengt das Ergebnis als Normal-Map an das bestehende Material des Low.
    Hinweis: Tangent-Space-Normalen sind nur so gut wie die Normalen der Quelle --
    deshalb clean_bake_source (konsistente Normalen pro Insel) vor dem Bake.
    """
    p = _full(prof)
    if not low.data.uv_layers:
        uv_unwrap(low, p, size)
    img = new_bake_image("N_" + low.name, size, p, non_color=True)
    mat = _target_material(low, "M_lowpoly_normal")
    nt = mat.node_tree
    bsdf = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = img
    nrm = nt.nodes.new("ShaderNodeNormalMap")
    nt.links.new(tex.outputs["Color"], nrm.inputs["Color"])
    if bsdf:
        nt.links.new(nrm.outputs["Normal"], bsdf.inputs["Normal"])
    nt.nodes.active = tex
    stats = run_bake(high, low, p, "NORMAL", normal_space="TANGENT",
                     margin=bake_margin_px(p), use_clear=p["bake_fill"] != "dilate")
    stats.update(finish_bake_image(img, size, p, normal_map=True))
    LAST_STATS["normal"] = stats
    path = os.path.join(tmpdir, img.name + ".png")
    img.filepath_raw = path
    img.file_format = "PNG"
    img.save()
    return img
