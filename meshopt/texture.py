"""Textur-Verarbeitung: Materialien entschlacken, Bilder verkleinern, UV/Bake.

Teil 1: material_images, strip_to_basecolor, remove_all_images, resize_images.
Teil 2 (dieser Schritt): uv_unwrap, bake_basecolor.
"""
import math
import os

import bpy

from . import scene_io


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


def uv_unwrap(obj) -> None:
    """Alle UV-Layer loeschen und per Smart-Project neu legen."""
    me = obj.data
    while me.uv_layers:
        me.uv_layers.remove(me.uv_layers[0])
    me.uv_layers.new(name="UVMap")
    scene_io.select_only([obj])
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.smart_project(angle_limit=math.radians(60), island_margin=0.02)
    bpy.ops.object.mode_set(mode="OBJECT")


def bake_basecolor(high, low, size: int, tmpdir: str):
    """Base-Color vom Original (high) auf das Low-Poly (low, mit Smart-UVs) backen."""
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 1
    if not low.data.uv_layers:
        uv_unwrap(low)
    img = bpy.data.images.new("T_" + low.name, size, size, alpha=False)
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
    high.hide_render = False
    scene_io.select_only([high, low], active=low)
    bpy.ops.object.bake(type="DIFFUSE", pass_filter={"COLOR"}, use_selected_to_active=True,
                        cage_extrusion=0.02, max_ray_distance=0.1, margin=4, use_clear=True)
    p = os.path.join(tmpdir, img.name + ".png")
    img.filepath_raw = p
    img.file_format = "PNG"
    img.save()
    return img


def bake_vertex_colors(high, low, tmpdir: str):
    """E4: Base-Color vom Original (high) pro Vertex auf das Low backen (Vertex-Color-Modus).

    Kein UV/Textur noetig -> Datei kleiner. Legt eine Color-Attribut-Schicht "Col" an,
    backt DIFFUSE/COLOR direkt in die Vertex-Farben und entfernt danach alle Texturen
    des Low. Gibt den Namen der Farb-Schicht zurueck.
    """
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 1
    me = low.data
    attr = me.color_attributes.get("Col") or me.color_attributes.new(
        name="Col", type="FLOAT_COLOR", domain="CORNER")
    me.color_attributes.active_color = attr
    me.attributes.active_color = attr
    # Zielmaterial mit aktivem (aber leeren) Image-Node: Bake-Ziel fuer Vertex-Farben.
    mat = low.data.materials[0] if low.data.materials else None
    if mat is None or not mat.node_tree:
        mat = bpy.data.materials.new("M_vcol")
        try:
            mat.use_nodes = True
        except AttributeError:
            pass
        low.data.materials.clear()
        low.data.materials.append(mat)
    img = bpy.data.images.new("tmp_vcol", 4, 4, alpha=False)
    nt = mat.node_tree
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = img
    nt.nodes.active = tex
    high.hide_render = False
    scene_io.select_only([high, low], active=low)
    bpy.ops.object.bake(type="DIFFUSE", pass_filter={"COLOR"}, use_selected_to_active=True,
                        cage_extrusion=0.02, max_ray_distance=0.1, margin=4,
                        use_clear=True, target="VERTEX_COLORS")
    nt.nodes.remove(tex)
    bpy.data.images.remove(img)
    remove_all_images(low)
    return attr.name


def bake_normal(high, low, size: int, tmpdir: str):
    """E3: Normal-Map (Tangent Space) vom Original (high) auf das Low (low) backen.

    Nutzt dieselbe Bake-Technik wie bake_basecolor (Cycles, 1 Sample, selected-to-active).
    Schreibt das Ergebnis als PNG nach tmpdir und haengt es als Normal-Map-Textur an das
    bestehende Material des Low-Poly (<-> Base-Color / NormalMap-Node). Gibt das Bild zurueck.
    """
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 1
    if not low.data.uv_layers:
        uv_unwrap(low)
    img = bpy.data.images.new("N_" + low.name, size, size, alpha=False)
    img.colorspace_settings.name = "Non-Color"
    # Zielmaterial: erstes Material des Low, sonst neu anlegen (mit Principled BSDF).
    mat = low.data.materials[0] if low.data.materials else None
    if mat is None or not mat.node_tree:
        mat = bpy.data.materials.new("M_lowpoly_normal")
        try:
            mat.use_nodes = True
        except AttributeError:
            pass
        low.data.materials.clear()
        low.data.materials.append(mat)
    nt = mat.node_tree
    bsdf = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = img
    nrm = nt.nodes.new("ShaderNodeNormalMap")
    nt.links.new(tex.outputs["Color"], nrm.inputs["Color"])
    if bsdf:
        nt.links.new(nrm.outputs["Normal"], bsdf.inputs["Normal"])
    nt.nodes.active = tex
    high.hide_render = False
    scene_io.select_only([high, low], active=low)
    bpy.ops.object.bake(type="NORMAL", use_selected_to_active=True,
                        cage_extrusion=0.02, max_ray_distance=0.1, margin=4, use_clear=True)
    p = os.path.join(tmpdir, img.name + ".png")
    img.filepath_raw = p
    img.file_format = "PNG"
    img.save()
    return img
