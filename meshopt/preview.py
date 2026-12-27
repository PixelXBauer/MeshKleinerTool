"""Vorschau-PNGs rendern (vorne + seitlich; optional Draufsicht, E1/B1).

Workbench ist schnell, braucht aber ein OpenGL/EGL-Kontext (auf reinen
Servern ohne GPU nicht verfuegbar). Faellt das aus, wird automatisch auf
Cycles mit wenigen Samples umgeschaltet (langsam, aber CPU-tauglich).
"""
import os

import bpy
from mathutils import Vector

from . import util
from .scene_io import bbox


def _look_at(cam, target: Vector) -> None:
    """Kamera so drehen, dass sie auf `target` schaut."""
    direction = target - cam.location
    cam.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()


def _place_camera(obj, cam, direction: int) -> None:
    """Orthografische Kamera vor das Objekt setzen und einpassen.

    direction: 0 = vorne (-Y), 1 = seitlich (+X), 2 = oben (+Z, Draufsicht).
    Das Objekt ist nach normalize() auf NORM_SIZE (2 m) normalisiert, daher
    feste Distanzen. Die Draufsicht blickt senkrecht von oben auf -Z; die
    Kamera steht gerade, dadurch liegt +X rechts und +Y oben.
    """
    mn, mx = bbox(obj)
    center = (mn + mx) / 2
    size = max((mx - mn).x, (mx - mn).y, (mx - mn).z)
    dist = size * 3.0
    if direction == 0:      # vorne: von -Y
        cam.location = center + Vector((0.0, -dist, 0.0))
    elif direction == 1:    # seitlich: von +X
        cam.location = center + Vector((dist, 0.0, 0.0))
    else:                   # von oben: entlang der Z-Achse
        cam.location = center + Vector((0.0, 0.0, dist))
    cam.data.type = "ORTHO"
    cam.data.ortho_scale = size * 1.15
    if direction == 2:
        cam.rotation_euler = (0.0, 0.0, 0.0)
    else:
        _look_at(cam, center)


def _setup_camera_light(obj):
    """Kamera, Sonne und Weltlicht anlegen. Gibt (camera, hinzugefuegte_objekte)."""
    added = []
    cam_data = bpy.data.cameras.new("prev_cam")
    cam = bpy.data.objects.new("prev_cam", cam_data)
    bpy.context.scene.collection.objects.link(cam)
    bpy.context.scene.camera = cam
    added.append(cam)

    light_data = bpy.data.lights.new("prev_sun", type="SUN")
    light_data.energy = 3.0
    light = bpy.data.objects.new("prev_sun", light_data)
    light.rotation_euler = (0.9, 0.2, 0.6)
    bpy.context.scene.collection.objects.link(light)
    added.append(light)

    world = bpy.context.scene.world
    if world is None:
        world = bpy.data.worlds.new("prev_world")
        bpy.context.scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg is not None:
        bg.inputs[0].default_value = (0.05, 0.05, 0.06, 1.0)
        bg.inputs[1].default_value = 1.0
    return cam, added


def _configure_render(size: int) -> None:
    """Rendergroesse und Ausgabeformat setzen (PNG, RGBA)."""
    sc = bpy.context.scene
    sc.render.resolution_x = size
    sc.render.resolution_y = size
    sc.render.resolution_percentage = 100
    sc.render.image_settings.file_format = "PNG"
    sc.render.image_settings.color_mode = "RGBA"
    sc.render.film_transparent = True


def _render_try_workbench(path: str, textured: bool = False) -> bool:
    """Workbench-Render versuchen. True bei Erfolg, sonst False.

    textured=False: MATERIAL (matte Grundfarbe, altes Verhalten).
    textured=True:  TEXTURE mit Studio-Licht -- zeigt vorhandene Bild-Texturen.
    """
    sc = bpy.context.scene
    try:
        sc.render.engine = "BLENDER_WORKBENCH"
        shading = sc.display.shading
        shading.light = "STUDIO"
        shading.color_type = "TEXTURE" if textured else "MATERIAL"
        sc.render.filepath = path
        bpy.ops.render.render(write_still=True)
        return os.path.exists(path)
    except Exception as exc:  # kein GL-Kontext o.ae.
        util.log(f"  Workbench nicht verfuegbar ({exc}) -> Cycles")
        return False


def _render_try_cycles(path: str, samples: int, textured: bool = False) -> bool:
    """Cycles-Render mit wenigen Samples (CPU-tauglicher Fallback).

    textured bleibt fuer Cycles ohne Wirkung: Cycles zeigt Materialien und
    ihre Bild-Texturen ohnehin (MATERIAL/TEXTURE sind Workbench-Modi).
    """
    sc = bpy.context.scene
    try:
        sc.render.engine = "CYCLES"
        sc.cycles.samples = samples
        sc.cycles.use_denoising = False
        sc.render.filepath = path
        bpy.ops.render.render(write_still=True)
        return os.path.exists(path)
    except Exception as exc:
        util.log(f"  Cycles nicht verfuegbar ({exc})")
        return False


def _cleanup_camera_light(added) -> None:
    """Angelegte Kamera-/Licht-Objekte und ihre Daten wieder entfernen."""
    for o in added:
        data = o.data
        bpy.data.objects.remove(o, do_unlink=True)
        if data and data.users == 0:
            if isinstance(data, bpy.types.Camera):
                bpy.data.cameras.remove(data)
            elif isinstance(data, bpy.types.Light):
                bpy.data.lights.remove(data)


def render_preview(obj, out_glb: str, size: int = 320, samples: int = 4,
                   engine: str = "auto", textured: bool = False) -> list[str]:
    """Vorschau-PNGs (vorne + seitlich) neben dem GLB rendern.

    Gibt die Liste der geschriebenen Pfade zurueck (leer, wenn nichts klappt).
    engine: "auto" (Workbench, sonst Cycles) | "workbench" | "cycles".
    textured: vorhandene Bild-Texturen mit darstellen (Default = altes Verhalten).
    """
    _configure_render(size)
    cam, added = _setup_camera_light(obj)
    base = os.path.splitext(os.path.abspath(out_glb))[0]
    written: list[str] = []
    try:
        for direction, suffix in ((0, "_preview_front"), (1, "_preview_side")):
            _place_camera(obj, cam, direction)
            path = base + suffix + ".png"
            ok = False
            if engine in ("auto", "workbench"):
                ok = _render_try_workbench(path, textured)
            if not ok and engine in ("auto", "cycles"):
                ok = _render_try_cycles(path, samples, textured)
            if ok:
                written.append(path)
                util.log(f"  Vorschau: {os.path.basename(path)}")
    finally:
        _cleanup_camera_light(added)
    return written


def render_preview_views(obj, out_base: str, size: int = 1024, samples: int = 4,
                         engine: str = "auto", textured: bool = False,
                         views: tuple = (("front", 0), ("side", 1), ("top", 2))
                         ) -> list[str]:
    """Vorschau-PNGs aus mehreren Perspektiven rendern.

    B1: drei Ansichten fuer die Mesh-Qualitaetskontrolle (front/side/top).
    Die Ausgabepfade sind ``<out_base>_<name>.png`` (z. B. ``..._front.png``).
    Es wird KEINE Datei des Eingabe-GLBs angefasst (Render, kein Export).

    Gibt die Liste der tatsaechlich geschriebenen Pfade zurueck.
    engine/textured wie in render_preview().
    """
    _configure_render(size)
    cam, added = _setup_camera_light(obj)
    base = os.path.splitext(os.path.abspath(out_base))[0]
    written: list[str] = []
    try:
        for name, direction in views:
            _place_camera(obj, cam, direction)
            path = f"{base}_{name}.png"
            ok = False
            if engine in ("auto", "workbench"):
                ok = _render_try_workbench(path, textured)
            if not ok and engine in ("auto", "cycles"):
                ok = _render_try_cycles(path, samples, textured)
            if ok:
                written.append(path)
                util.log(f"  Vorschau {name}: {os.path.basename(path)}")
    finally:
        _cleanup_camera_light(added)
    return written
