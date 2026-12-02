"""GLB-Export mit Groessenmessung. Exporter-Parameter werden gegen die
tatsaechlich vorhandenen Namen gefiltert (Blender 4.2 vs. 5.x unterscheiden sich)."""
import os

import bpy
from mathutils import Matrix

from . import scene_io

_GLTF_PROPS = None


def export_glb(obj, path: str, prof: dict, with_materials: bool, scale: float = 1.0,
               vertex_colors: bool = False) -> int:
    """Exportiert nur `obj` als GLB und gibt die Dateigroesse in Bytes zurueck."""
    global _GLTF_PROPS
    if _GLTF_PROPS is None:
        _GLTF_PROPS = {p.identifier for p in bpy.ops.export_scene.gltf.get_rna_type().properties}
    tmp = scene_io.duplicate(obj, obj.name + "_exp")
    tmp.name = obj.name  # Duplikat bekommt ".001", unkritisch
    if scale != 1.0:
        tmp.data.transform(Matrix.Scale(scale, 4))
    has_uv = len(tmp.data.uv_layers) > 0
    has_col = len(tmp.data.color_attributes) > 0
    use_vcol = vertex_colors and has_col
    kw = dict(
        filepath=path, export_format="GLB", use_selection=True, export_apply=True,
        export_yup=True, export_texcoords=with_materials and has_uv,
        export_normals=prof["export_normals"], export_tangents=False,
        export_materials="EXPORT" if with_materials else "NONE",
        export_vertex_color="MATERIAL" if use_vcol else "NONE",
        export_colors=use_vcol, export_attributes=False,
        export_animations=False, export_skins=False, export_morph=False,
        export_cameras=False, export_lights=False, export_extras=False,
        export_image_format=prof["image_format"] if prof["image_format"] != "PNG" else "AUTO",
        export_image_quality=prof["image_quality"], export_jpeg_quality=prof["image_quality"],
        export_unused_images=False,
        export_draco_mesh_compression_enable=bool(prof["draco"]),
        export_draco_mesh_compression_level=6,
        export_draco_position_quantization=12,
        export_draco_normal_quantization=8,
        export_draco_texcoord_quantization=10,
    )
    kw = {k: v for k, v in kw.items() if k == "filepath" or k in _GLTF_PROPS}
    scene_io.select_only([tmp])
    bpy.ops.export_scene.gltf(**kw)
    scene_io.delete_obj(tmp)
    return os.path.getsize(path)


_FBX_PROPS = None


def export_fbx(obj, path: str, prof: dict, scale: float = 1.0,
               with_materials: bool = True) -> int:
    """E6: Zusaetzlicher FBX-Export fuer Engines ohne glTF-Import.

    Das Groessenbudget wird weiterhin am GLB gemessen -- FBX dient nur der Ausgabe.
    Rueckgabe: Dateigroesse in Bytes.
    """
    global _FBX_PROPS
    if _FBX_PROPS is None:
        _FBX_PROPS = {p.identifier for p in bpy.ops.export_scene.fbx.get_rna_type().properties}
    tmp = scene_io.duplicate(obj, obj.name + "_fbx")
    tmp.name = obj.name
    if scale != 1.0:
        tmp.data.transform(Matrix.Scale(scale, 4))
    kw = dict(
        filepath=path, use_selection=True, apply_scale_options="FBX_SCALE_ALL",
        axis_forward="-Z", axis_up="Y", use_mesh_edges=False, use_mesh_vertices=False,
        mesh_smooth_type="FACE", use_custom_props=False, bake_anim=False,
        path_mode="AUTO", embed_textures=False,
        use_materials=with_materials,
    )
    kw = {k: v for k, v in kw.items() if k == "filepath" or k in _FBX_PROPS}
    scene_io.select_only([tmp])
    bpy.ops.export_scene.fbx(**kw)
    scene_io.delete_obj(tmp)
    return os.path.getsize(path)
