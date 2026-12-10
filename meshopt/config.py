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
    # -------------------------------------------------------------------------
    # Kleine Teile / duenne Strukturen / Baking.
    # ALLE Defaults hier = bisheriges Verhalten (Legacy). Die neuen Verfahren
    # werden nur in den Profilen weapon / armor / humanoid_armor eingeschaltet,
    # damit das bewaehrte humanoid-Ergebnis unveraendert bleibt.
    # -------------------------------------------------------------------------
    # --- Cleanup ---
    keep_island_faces=0,      # Insel mit >= N Faces nie als "Floater" loeschen (0 = aus)
    internal_test="front",    # front (nur Normalenseite) | both (verdeckt nur, wenn BEIDE Seiten zu)
    orient_mode="global",     # global (Gesamtvolumen) | island (pro Insel: Volumen bzw. Sichtbarkeit)
    clean_bake_source=False,  # High-Poly (Bake-Quelle) ebenfalls bereinigen (innere Schalen, Normalen)
    # --- Remesh ---
    remesh_scope="all",       # all | main (nur groesste Insel) | safe (nur dicke, geschlossene Inseln + Hauptinsel)
    # --- Kleinteil-Schutz bei der Reduktion ---
    small_part_rel=0.0,       # Inseln mit BBox-Diagonale < x * Asset-Diagonale schuetzen (0 = aus)
    small_part_weight=0.9,    # Schutzgewicht dieser Inseln
    # --- UV ---
    uv_angle=60.0,            # Smart-Project-Winkel
    uv_padding_px=0,          # Insel-Padding in Pixeln der Zieltextur (0 = alt: island_margin 0.02)
    uv_min_part_share=0.0,    # Mindest-UV-Flaechenanteil je Mesh-Insel (0 = aus, 0.02 = 2 %)
    uv_max_boost=4.0,         # maximaler UV-Skalierfaktor (linear) fuer kleine Teile
    # --- Bake ---
    bake_cage="fixed",        # fixed (cage_extrusion/max_ray fest) | adaptive (Cage pro Vertex)
    bake_extrusion=0.02,      # nur fixed (normierte Einheiten, Asset = 2.0)
    bake_ray_dist=0.1,        # nur fixed
    bake_cage_rel=0.008,      # adaptive: Grund-Extrusion relativ zur INSEL-Diagonale
    bake_cage_min=0.0005,     # adaptive: Untergrenze (normiert)
    bake_cage_max=0.03,       # adaptive: Obergrenze (normiert)
    bake_explode=False,       # Low-Inseln + zugehoerige High-Teile beim Baken auseinanderziehen
    bake_samples=1,           # Cycles-Samples beim Bake (>1 = Kantenglaettung)
    bake_supersample=1,       # in N-facher Aufloesung backen, danach herunterskalieren
    bake_fill="none",         # none | dilate (Fehltreffer + Hintergrund mit Nachbarfarben fuellen)
    bake_margin=4,            # Bake-Margin in px (wenn uv_padding_px = 0)
    # --- Optionale Rundung (Block 7; Default = aus = bisheriges Ergebnis, byte-identisch) ---
    normal_mode="off",        # off | weighted (Weighted Normals; Geometrie + Bytes unveraendert)
    wn_weight=50,             # Staerke 1..100 (50 = Blender-Standard)
    post_smooth_iters=0,      # Taubin-Glaettung nach der Reduktion (0 = aus)
    post_smooth_lambda=0.5,
    post_smooth_mu=-0.53,
    post_smooth_mask=1.0,     # 1.0 = Schutzgruppe voll beachten, 0.0 = ignorieren
    post_smooth_max_disp=0.006,  # max. Verschiebung je Vertex (normiert, Asset = 2.0)
)

# Rundungs-Stufen (--rundung). "original" = keine Aenderung (Legacy).
RUNDUNG_PRESETS = {
    "original": {},
    "leicht": {"normal_mode": "weighted"},
    "mittel": {"normal_mode": "weighted", "post_smooth_iters": 2},
}

# Gemeinsame Einstellungen fuer alles, was KEIN reiner Humanoid ist.
_SMALL_PARTS = dict(
    keep_island_faces=24, internal_test="both", orient_mode="island",
    clean_bake_source=True, small_part_rel=0.15, small_part_weight=0.9,
    uv_angle=66.0, uv_padding_px=4, uv_min_part_share=0.02, uv_max_boost=4.0,
    bake_cage="adaptive", bake_explode=True, bake_samples=4, bake_supersample=2,
    bake_fill="dilate",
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
        **_SMALL_PARTS,
        remesh="none", min_island_area=0.0003, fill_holes_sides=64,
        pre_smooth_iters=2,
        planar_angle=4.0, post_planar_angle=2.0,
        sharp_angle=30.0, sharp_weight=0.9, protect_factor=2.0, feature_radius=0.008,
        min_tris=200, max_tris=6000, shade="auto", shade_angle=30.0,
    ),
    # Ruestung: Schalen/Platten bewahren, offene Raender schuetzen, Remesh nur
    # wenn das Mesh danach immer noch nicht wasserdicht ist.
    "armor": dict(
        **_SMALL_PARTS,
        remesh="auto", remesh_scope="safe", voxel_res=220, fill_holes_sides=12,
        pre_smooth_iters=2,
        planar_angle=3.0, post_planar_angle=1.5,
        sharp_angle=35.0, sharp_weight=0.85, boundary_weight=0.9, protect_factor=1.5,
        min_tris=300, max_tris=8000, shade="auto", shade_angle=35.0,
    ),
    # Humanoid MIT Ruestung/Accessoires in einer Datei: Koerper wird wie bei
    # "humanoid" behandelt, aber nur die Koerper-Insel (und andere dicke, geschlossene
    # Inseln) wird voxel-remesht -- duenne Platten bleiben unangetastet und
    # verschmelzen nicht mit dem Koerper. Baking getrennt pro Teil (Explode).
    "humanoid_armor": dict(
        **_SMALL_PARTS,
        remesh="voxel", remesh_scope="safe", voxel_res=200, remesh_volume_tol=0.04,
        pre_smooth_iters=1,
        sharp_angle=45.0, sharp_weight=0.7, boundary_weight=0.9, protect_factor=1.3,
        protect_regions=[{"axis": "Z", "from": 0.86, "to": 1.0, "weight": 0.7},
                         {"axis": "Z", "from": 0.0, "to": 0.06, "weight": 0.4}],
        hand_region={"fraction": 0.12, "weight": 0.9},
        symmetry="X", origin="bottom", fill_holes_sides=12,
        min_tris=2000, max_tris=16000, shade="auto", shade_angle=40.0,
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
