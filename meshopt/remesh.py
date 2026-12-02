"""Voxel-Remesh mit Anti-Verklumpungs-Check.

Voxel-Remesh schmilzt überlappende Körperteile zusammen. Wächst das Volumen
dabei zu stark, kleben Teile aneinander (Arm am Torso) -> feinere Voxel testen.
"""
import bmesh

from . import scene_io
from .config import NORM_SIZE
from .util import log


def mesh_volume(obj) -> float:
    """Signiertes Volumen des Meshes (bmesh)."""
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    v = bm.calc_volume(signed=True)
    bm.free()
    return v


def voxel_remesh(obj, prof: dict) -> dict:
    """Voxel-Remesh bis zu 3-mal, bis der Volumenzuwachs im Toleranzbereich liegt.

    Sicherheitsnetz: Falls der Remesh das Mesh fast ausloescht (Volumen kollabiert
    oder kaum noch Faces -- typisch fuer SEHR DUENNE, einschalige Ruestungsteile,
    die feiner sind als eine Voxelzelle), wird der Remesh VERWORFEN und das
    Original-Mesh unveraendert behalten. Sonst kam bisher ein leeres/kaputtes GLB
    heraus ("Unsinn").
    """
    vol0 = abs(mesh_volume(obj))
    n0 = len(obj.data.polygons)
    vs = NORM_SIZE / prof["voxel_res"]
    info = {}
    test = None
    for attempt in range(3):
        if test is not None:
            scene_io.delete_obj(test)
        test = scene_io.duplicate(obj, "remesh_try")
        m = test.modifiers.new("remesh", "REMESH")
        m.mode = "VOXEL"
        m.voxel_size = vs
        m.adaptivity = 0.0
        scene_io.apply_modifiers(test)
        vol1 = abs(mesh_volume(test))
        n1 = len(test.data.polygons)
        growth = (vol1 - vol0) / vol0 if vol0 > 1e-9 else 0.0
        info = dict(voxel_size=round(vs, 5), volume_growth=round(growth, 4), attempts=attempt + 1)
        # --- Sicherheitsnetz: Remesh hat das Mesh zerstoert? -> verwerfen ---
        collapsed = (n0 >= 8 and n1 < 0.05 * n0) or (vol0 > 1e-9 and vol1 < 0.2 * vol0)
        if collapsed:
            info.update(aborted=True, faces_before=n0, faces_after=n1,
                        volume_kept=round(vol1 / vol0, 4) if vol0 > 1e-9 else 0.0)
            log(f"  Remesh: Mesh kollabiert ({n0} -> {n1} Faces, "
                f"Volumen {info['volume_kept']:.0%}) -> Remesh verworfen, Original behalten")
            scene_io.delete_obj(test)
            return info
        if growth <= prof["remesh_volume_tol"] or attempt == 2:
            break
        log(f"  Remesh: Volumen +{growth:.1%} (Teile verschmolzen?) -> feinere Voxel")
        vs *= 0.7
    mats = list(obj.data.materials)
    old = obj.data
    obj.data = test.data
    for mt in mats:
        if mt and mt.name not in obj.data.materials:
            obj.data.materials.append(mt)
    _remove_object_keep_mesh(test)
    import bpy
    if old.users == 0:
        bpy.data.meshes.remove(old)
    return info


def _remove_object_keep_mesh(obj) -> None:
    """Objekt loeschen, Meshdaten behalten (werden ins Original uebernommen)."""
    import bpy
    bpy.data.objects.remove(obj, do_unlink=True)
