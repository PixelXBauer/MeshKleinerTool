"""Konfiguration, Basisprofil und Asset-Profile.

Alle Distanzen sind relativ: das Mesh wird intern auf "laengste Kante = NORM_SIZE"
normalisiert und beim Export wieder zurueckskaliert. Dadurch gelten dieselben
Schwellwerte fuer jedes Asset, egal in welcher Groesse es erzeugt wurde.
"""
import json

NORM_SIZE = 2.0  # interne Normalisierung: laengste BBox-Kante

BASE_PROFILE = dict(
    # --- Cleanup ---
    merge_dist=2e-5,          # Merge by Distance (UV-Naht-Duplikate). Klein halten: duenne Klingen!
    min_island_area=0.002,    # Inseln < 0.2 % der Gesamtflaeche = Floater -> loeschen
    remove_internal=True,     # komplett verdeckte Inseln (innere Schalen) loeschen
    internal_rays=7,          # Strahlen pro Testflaeche
    fill_holes_sides=32,      # Loecher bis N Kanten schliessen (0 = aus)
    # --- Remesh ---
    remesh="none",            # none | voxel | auto (voxel, wenn nach Cleanup nicht wasserdicht)
    voxel_res=180,            # Voxel entlang der laengsten Achse
    remesh_volume_tol=0.05,   # Volumenzuwachs > 5 % => Teile verschmolzen -> feiner remeshen
    # --- Vorglaettung (nur nicht-scharfe Vertices) ---
    pre_smooth_iters=2,
    pre_smooth_factor=0.5,
    # --- Kantenschutz ---
    sharp_angle=40.0,         # Diederwinkel ab dem eine Kante als "scharf" gilt
    feature_proxy_tris=6000,  # scharfe Kanten auf entrauschtem Proxy dieser Groesse suchen
    feature_radius=0.012,     # Vertices in diesem Abstand zu einer Feature-Linie schuetzen
    sharp_weight=0.8,         # Schutzgewicht 0..1 (1.0 = harte Sperre -> Budget evtl. unerreichbar!)
    boundary_weight=0.9,      # Schutz fuer offene Raender (Schalen, Rand von Platten)
    protect_regions=[],       # [{"axis":"Z","from":0.86,"to":1.0,"weight":0.7}]  (0..1 der BBox)
    hand_region=None,         # E5: X-Extremwerte schuetzen (A-Pose Haende): {"fraction":0.12,"weight":0.9}
    protect_factor=1.0,       # Decimate.vertex_group_factor
    # --- Reduktion ---
    planar_angle=0.0,         # Limited Dissolve VOR dem Collapse (Grad, 0 = aus)
    post_planar_angle=1.0,    # Limited Dissolve NACH dem Collapse (kollineare Punkte weg)
    symmetry="",              # "" | "X" | "Y" | "Z"
    min_tris=300,
    max_tris=20000,
    # --- Shading / Export ---
    shade="auto",             # auto (smooth by angle) | flat | smooth
    shade_angle=40.0,
    origin="center",          # center | bottom
    texture="auto",           # auto (=bake wenn Textur vorhanden) | keep | bake | none
    tex_size=256,
    tex_min_size=64,
    image_format="JPEG",      # JPEG | WEBP | PNG
    image_quality=80,
    export_normals=True,
    draco=False,
    max_iter=8,
)

PROFILES = {
    # Humanoide: Voxel-Remesh repariert ueberlappende Koerperteile/innere Flaechen,
    # Kopf-Region wird staerker geschuetzt, Symmetrie verhindert schiefe Gesichter.
    "humanoid": dict(
        remesh="voxel", voxel_res=200, remesh_volume_tol=0.04,
        pre_smooth_iters=1,
        sharp_angle=55.0, sharp_weight=0.6,
        protect_regions=[{"axis": "Z", "from": 0.86, "to": 1.0, "weight": 0.7},   # Kopf
                         {"axis": "Z", "from": 0.0, "to": 0.06, "weight": 0.4}],   # Fuesse
        hand_region={"fraction": 0.12, "weight": 0.9},   # E5: Haende an den X-Enden (A-Pose)
        symmetry="X", origin="bottom",
        min_tris=1500, max_tris=12000, shade="auto", shade_angle=45.0,
    ),
    # Waffen: KEIN Voxel-Remesh (duenne Klinge wuerde zerfallen), starke Planar-
    # Reduktion auf Klingenflaechen, hoher Schutz fuer Schneiden/Kanten.
    "weapon": dict(
        remesh="none", min_island_area=0.0003, fill_holes_sides=64,
        pre_smooth_iters=2,
        planar_angle=4.0, post_planar_angle=2.0,
        sharp_angle=30.0, sharp_weight=0.9, protect_factor=2.0, feature_radius=0.008,
        min_tris=200, max_tris=6000, shade="auto", shade_angle=30.0,
    ),
    # Ruestung: Schalen/Platten bewahren, offene Raender schuetzen, Remesh nur
    # wenn das Mesh danach immer noch nicht wasserdicht ist.
    "armor": dict(
        remesh="auto", voxel_res=220, fill_holes_sides=12,
        pre_smooth_iters=2,
        planar_angle=3.0, post_planar_angle=1.5,
        sharp_angle=35.0, sharp_weight=0.85, boundary_weight=0.9, protect_factor=1.5,
        min_tris=300, max_tris=8000, shade="auto", shade_angle=35.0,
    ),
}


def build_profile(name: str, profile_file: str | None = None,
                  overrides: list[str] = ()) -> dict:
    """Baut ein fertiges Profil-Dict aus Basis, Profil, Datei und Overrides.

    1) Kopie von BASE_PROFILE, 2) PROFILES[name] drueberlegen,
    3) optionale JSON-Datei (data.get(name, data)) drueberlegen,
    4) jedes "key=value" aus overrides per json.loads; unbekannter key -> SystemExit.
    """
    prof = dict(BASE_PROFILE)
    prof.update(PROFILES[name])
    if profile_file:
        with open(profile_file, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        prof.update(data.get(name, data))
    for item in overrides:
        key, _, raw = item.partition("=")
        if key not in BASE_PROFILE:
            raise SystemExit(f"Unbekannter Profil-Schluessel: {key}")
        try:
            prof[key] = json.loads(raw)
        except json.JSONDecodeError:
            prof[key] = raw
    return prof
