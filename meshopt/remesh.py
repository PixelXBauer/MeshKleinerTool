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


def _select_targets(bm, prof: dict, scope: str) -> tuple[list, list]:
    """Inseln fuer den Remesh waehlen. Rueckgabe: (Ziel-Inseln, Begruendungen)."""
    from .cleanup import island_area
    from .health import island_boundary_ratio, island_diag, island_signed_volume, islands
    bm.faces.index_update()
    isl = islands(bm)
    if not isl:
        return [], []
    main = max(isl, key=island_area)
    if scope == "main":
        return [main], ["main"]
    # scope == "safe": Hauptinsel immer (wie bisher: repariert den Koerper),
    # andere nur, wenn geschlossen UND dick genug fuer das Voxelgitter.
    vs = NORM_SIZE / prof["voxel_res"]
    targets, why = [], []
    for comp in isl:
        if comp is main:
            targets.append(comp)
            why.append("main")
            continue
        area = island_area(comp)
        if area <= 0 or island_boundary_ratio(comp) > 0.005:
            continue                                  # offen = Schale/Platte -> nie remeshen
        thick = 2.0 * abs(island_signed_volume(comp)) / area
        if thick > 2.5 * vs and island_diag(comp) > 12 * vs:
            targets.append(comp)
            why.append(f"dick({thick:.4f})")
    return targets, why


def voxel_remesh_scoped(obj, prof: dict) -> dict:
    """Voxel-Remesh nur fuer ausgewaehlte Inseln (prof['remesh_scope']).

    all  -> bisheriges Verhalten (ganzes Mesh in einem Gitter).
    main -> nur die groesste Insel (Koerper); Ruestung/Accessoires bleiben wie sie sind.
    safe -> Hauptinsel + andere geschlossene Inseln, die > 2.5 Voxel dick sind.

    Jede Ziel-Insel wird EINZELN remesht: so koennen sich Koerper und anliegende
    Platten im Voxelgitter nicht mehr verbinden (das ergab bisher eine Mittelflaeche
    zwischen Haut und Platte, auf die beim Bake beide Oberflaechen gleichzeitig
    "passen" -> Pixelschnee). Das Sicherheitsnetz von voxel_remesh greift pro Insel.
    """
    scope = prof.get("remesh_scope", "all")
    if scope == "all":
        return voxel_remesh(obj, prof)
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    targets, why = _select_targets(bm, prof, scope)
    from .health import islands
    n_isl = len(islands(bm))
    if not targets:
        bm.free()
        return dict(scope=scope, remeshed_islands=0, kept_islands=n_isl)
    if len(targets) == n_isl == 1:
        bm.free()
        info = voxel_remesh(obj, prof)
        info.update(scope=scope, remeshed_islands=1, kept_islands=0)
        return info
    target_sets = [{f.index for f in comp} for comp in targets]
    all_t = set().union(*target_sets)
    parts, infos = [], []
    for tset in target_sets:
        part = scene_io.duplicate(obj, "remesh_part")
        bp = bmesh.new()
        bp.from_mesh(part.data)
        bp.faces.ensure_lookup_table()
        bmesh.ops.delete(bp, geom=[f for f in bp.faces if f.index not in tset], context="FACES")
        bmesh.ops.delete(bp, geom=[v for v in bp.verts if not v.link_faces], context="VERTS")
        bp.to_mesh(part.data)
        bp.free()
        infos.append(voxel_remesh(part, prof))
        parts.append(part)
    bm.faces.ensure_lookup_table()
    bmesh.ops.delete(bm, geom=[f for f in bm.faces if f.index in all_t], context="FACES")
    bmesh.ops.delete(bm, geom=[v for v in bm.verts if not v.link_faces], context="VERTS")
    for part in parts:
        bm.from_mesh(part.data)          # haengt die Geometrie an (bmesh-Join)
        scene_io.delete_obj(part)
    bm.to_mesh(obj.data)
    bm.free()
    obj.data.validate()
    obj.data.update()
    return dict(scope=scope, remeshed_islands=len(targets), kept_islands=n_isl - len(targets),
                reasons=why, parts=infos)
