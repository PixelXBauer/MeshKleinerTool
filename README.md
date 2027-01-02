# MeshKleinerTool  (`meshopt`)

Headless-Blender-Tool, das **KI-Rohmeshes** (GLB/GLTF/OBJ/PLY/STL) bereinigt,
reduziert und **unter ein Groessenbudget** exportiert (Ziel in KB). Typischer
Einsatz: aus einem dicken Hunyuan-3D-Rohmesh (20 MB) ein spiel-taugliches,
kleines GLB (~180 KB) machen -- inkl. optionaler LODs, Textur-Bake und FBX.

## Schnellstart

1. **Blender 5.1** installieren (headless wird mitbenutzt).
2. Auf Windows: **`START.bat`** doppelklicken. Nach Ordner, Profil und Zielgroesse
   fragt es Schritt fuer Schritt. (Blender-Pfad in der `START.bat` ggf. anpassen.)
3. Alternativ per Kommandozeile:

   ```powershell
   py meshopt_ordner.py "<ORDNER>" --profil humanoid --zielkb 180 --lods 2 --preview
   ```

Ergebnis je Datei: ein Unterordner benannt wie die Datei (`Mann.glb\`) mit der
kleinen Version, `<name>.report.json` und `original\` (unveraendertes Original).
Nichts wird geloescht.

Profil waehlen: `humanoid` (Figuren) · `weapon` (Waffen) · `armor` (Ruestung) ·
`humanoid_armor` (Figur + Ruestung in einer Datei).

## Was macht es?

1. **Import**: GLB/GLTF/OBJ/PLY/STL laden, joinen, auf "laengste Kante = 2.0"
   normalisieren (dieselben Schwellwerte fuer jedes Asset).
2. **Cleanup**: lose Elemente, doppelte Vertices (UV-Naht-Splits), degenerierte
   Flaechen, Kanten mit >2 Flaechen, Mini-Inseln, verdeckte innere Schalen,
   Loecher schliessen.
3. **Remesh** (optional, profilabhaengig): Voxel-Remesh gegen ueberlappende/brockene
   KI-Geometrie -- mit Anti-Verklumpungs-Check **und Sicherheitsnetz** (kollabiert
   der Remesh, wird er verworfen und das Original behalten).
4. **Reduktion**: kollabierende Dezimierung mit Kanten-/Randschutz, optionalem
   Symmetrie-Erhalt, Planar-Dissolve -- sucht iterativ die groesste Aufloesung,
   die noch ins Byte-Budget passt.
5. **Textur** (optional): Base-Color behalten/baken, Vertex-Color-Bake,
   Normal-Map-Bake.
6. **Export**: GLB (Budget-Grenze), optional LOD-Kette und FBX.

**Profile** (in `meshopt/config.py`): `humanoid` (Voxel-Remesh, Symmetrie,
Kopf-/Handschutz), `weapon` (kein Remesh, Klingen-/Kantenschutz),
`armor` (Schalen bewahren, offene Raender schuetzen, Remesh nur bei Bedarf),
`humanoid_armor` (Humanoid MIT Ruestung/Accessoires in einer Datei).

### Rundung (Block 7)
`--rundung original|leicht|mittel` legt eine optionale Rundung NACH der Reduktion drauf
(Default `original` = **byte-identisches** Altverhalten). Feinsteuerung per `--set`:
- **Weighted Normals** (`normal_mode=weighted`, `wn_weight` 1..100): aendert NUR die
  Shading-Normalen -- Geometrie, Dreiecks- und Vertexzahl bleiben gleich. Aus dem
  Lab-Vergleich der klare Gewinner (Shading-Fehler 6.02° -> 5.29° bei 0 Mehrbytes).
- **Taubin-Glaettung** (`post_smooth_iters` >0, `post_smooth_lambda/mu`): glaettet die
  Geometrie, schrumpft kaum. Die Schutzgruppe `protect` der Reduktionsbasis (Kopf,
  Haende, Kanten, Kleinteile) bremst sie; Verschiebung je Vertex bleibt unter
  `post_smooth_max_disp` (Default 0.006, normiert). Messwerte: verschlechtert den
  Flaechen-Abstand -> sparsam dosieren.
Check: `tests/check_32.py` (Default = No-Op, WN byte-neutral, Taubin im Limit und
schont `protect`).

### Kleine Teile, duenne Platten, Pixelschnee (Block 6)
`weapon`, `armor` und `humanoid_armor` nutzen zusaetzlich (humanoid bleibt
unveraendert, alle Schalter per `--set` einzeln steuerbar):
- **Cleanup**: Kleinteile mit >= `keep_island_faces` Faces sind keine Floater;
  innere Schalen nur, wenn **beide** Seiten verdeckt (`internal_test=both`);
  Normalen **pro Insel** (`orient_mode=island`); Bake-Quelle wird mitbereinigt.
- **Remesh** `remesh_scope=safe`: nur Hauptinsel + dicke, geschlossene Inseln,
  jede einzeln -- Platten verschmelzen nicht mehr mit dem Koerper.
- **Reduktion**: Inseln < `small_part_rel` der Asset-Diagonale werden geschuetzt
  und nicht vorgeglaettet.
- **UV**: Padding in Pixeln der Zieltextur (`uv_padding_px`), Mindest-Texelanteil
  fuer kleine Teile (`uv_min_part_share`).
- **Bake**: Explode (jedes Teil sieht nur sein Original), adaptiver Cage pro
  Vertex (`bake_cage=adaptive`), 4 Samples + 2x Supersampling, Fehltreffer und
  Hintergrund werden mit Nachbarfarben gefuellt (`bake_fill=dilate`).
- **LOD-Bugfix**: LODs im Bake-Modus werden jetzt gebacken (vorher Original-Textur
  auf neuen UVs = verwuerfelt).
- Checks: `py tests/check_29.py` (ohne Blender), `tests/check_30.py` (Bake alt vs.
  neu), `tests/check_31.py` (Platte/Niete ueberleben Cleanup + Remesh).

## Textur-Mesh kleiner (`texopt`) -- bereits TEXTURIERTE GLB verkleinern

Eigenstaendiges Zusatzmodul (importiert nichts aus `meshopt`, aendert dessen Ablauf
nicht). Fuer den LETZTEN Schritt: das Mesh wurde schon verkleinert und danach
texturiert, die GLB ist durch 4K-Texturen wieder gross geworden. Laeuft mit normalem
Python 3.10+ (+ Pillow, optional trimesh); Blender nur fuer Geometrie/Re-Import-Pruefung.

```powershell
py texopt_datei.py analyse    "<datei.glb>"            # Groesse, Dreiecke, Texturen, Pruefung
py texopt_datei.py pruefen    "<datei.glb>"            # Diagnose: warum oeffnet sich eine GLB nicht?
py texopt_datei.py optimieren "<datei.glb>" --stufe balanced [--geometrie] [--vorschau]
py texopt_datei.py alle       "<ordner>"   --stufe balanced
```

- Stufen: `high` (Aufloesung bleibt bis 4096, nur bessere Kompression), `balanced`
  (Farbe/Normal 2048, ORM 1024), `game` (1024 / 512). Alpha nur, wo das Material ihn braucht.
- Texturstufe = reines Python + Pillow; der BIN-Chunk wird komplett neu aufgebaut
  (Offsets, 4-Byte-Ausrichtung, Laengen, mimeType). UVs, Materialien, Accessoren,
  Animationen und Erweiterungen bleiben unangetastet.
- `--geometrie` (Blender): doppelte Vertices zusammenfuehren, optional Collapse-Decimate
  (`--ziel-tris N` oder `--ratio`).
- Jede Stufe wird geprueft (Struktur, 4-Byte-Ausrichtung, Vorher/Nachher, Blender-Re-Import,
  optional Khronos-Validator, optional trimesh). Fehler -> Stufe verworfen, letzte gueltige bleibt.
- Ergebnis: `<name>_textur_klein\<name>_<stufe>.glb` + `.texopt.json` (+ Vorschau-PNGs).
  Das Original wird nie veraendert.
- Checks: `py tests/check_texopt.py` (ohne Blender), `py tests/check_texopt_blender.py`,
  `py tests/check_texopt_optionen.py`.

### Godot / Hero-Meshes (texopt 1.1)

```powershell
py texopt_datei.py optimieren "<held.glb>" --stufe godot --dry-run          # nur Bericht, nichts schreiben
py texopt_datei.py optimieren "<held.glb>" --stufe godot --ziel-tris 150000 # 575k -> 150k Dreiecke
py texopt_datei.py alle "<ordner>" --config texopt_godot_held.json --nur-groessere
```

- Gruppen: **Farbe** (Albedo, Emissive) `--farbe-format jpeg|png|original --farbe-qualitaet --farbe-max`,
  **Daten** (Normal, ORM) `--daten-format png|jpeg|original --daten-qualitaet --daten-max`. Preset `godot`:
  Albedo JPEG q90, Normal/ORM verlustfrei PNG, 2048. `--max-px` setzt alle. Hochskaliert wird nie.
- `--nur-groessere`: Texturen bis zur Zielgroesse bleiben byte-gleich.
- Config: `--config datei.json`, Schluessel = Optionen mit `_` (Beispiel `texopt_godot_held.json`).

## Projektstruktur

```
meshopt_project/
  run_meshopt.py        Einstieg fuer EINE Datei (Blender -P)
  batch.py              Batch ueber einen ganzen Ordner (summary.csv)
  meshopt_ordner.py     Ordner-Tool mit Pro-Datei-Unterordnern (Web-Knopf nutzt das)
  kurzpfad.py           Hilft bei langen/leeren Pfaden (Windows)
  make_test_assets.py   erzeugt absichtlich "kaputte" KI-artige Testmeshes
  hunyuan_optimizer.py  Referenz-Vorlage (Herkunft der Ideen)
  UEBERGABE-WEB.md      Doku zum Web-Zugang ("Mesh kleiner"-Knopf)
  meshopt/              das Paket (reines Python)
    config.py     Profile + Basisparameter
    cli.py        Argumente
    scene_io.py   Import/Export-Szene, Normalisierung, Modifier anwenden
    cleanup.py    Grundsaueberung (bmesh)
    remesh.py     Voxel-Remesh + Anti-Verklumpung + Sicherheitsnetz
    features.py   Schutzgruppen, Vorsmooth, Planar-Dissolve
    reduce.py     kollabierende Dezimierung + Budgetsuche
    health.py     Mesh-Diagnose (Inseln, Manifold, Volumen ...)
    texture.py    Base-Color/Normal/Vertex-Bake
    lod.py        LOD-Kette
    export.py     GLB-/FBX-Export
    preview.py    Vorschau-PNGs (Workbench/Cycles; front/side/top, B1)
    report.py     report.json + Konsolen-Zusammenfassung
    pipeline.py   Orchestrierung
  texopt_datei.py       Textur-Mesh kleiner -- Einstieg (normales Python, GLB nachtraeglich verkleinern)
  texopt_godot_held.json  Beispiel-Config (--config) fuer Godot-/Hero-Meshes
  texopt/              das Paket (importiert nichts aus meshopt)
    glb.py        GLB lesen/schreiben (Chunks, Padding, Buffer-Neuaufbau)
    pruefen.py    Strukturpruefung (Header, Chunks, Offsets, Alignment, Bilder)
    analyse.py    Kennzahlen (Groesse, Texturen, Dreiecke, Materialien)
    stufen.py     Optimierungsstufen High/Balanced/Game/Godot
    textur.py     Texturstufe (Pillow): verkleinern, Alpha weg, neu kodieren
    vergleich.py  Vorher/Nachher-Vergleich (Materialien, UVs, Bounding-Box)
    trimesh_pruefung.py  optionale Gegenpruefung mit trimesh
    blender_lauf.py      startet Blender-Skripte als Kindprozess
    bl_geometrie.py  (laeuft IN Blender) Doppel-Vertices, optionale Reduktion
    bl_pruefen.py    (laeuft IN Blender) Re-Import-Pruefung
    bl_vorschau.py   (laeuft IN Blender) Vorschau-PNG
    khronos.js       optionaler Khronos-gltf-Validator-Wrapper
  tests/                check_02.py .. check_34.py (je Funktion ein Check)
                        zusaetzlich check_texopt*.py + texopt_testassets.py
```

### Mesh-Vorschau aus drei Perspektiven (B1)
`run_vorschau.py` rendert zu einer vorhandenen Mesh-Datei **drei** PNGs
(`front`/`side`/`top`). Die Eingabe wird nur gelesen, nie verändert.
```powershell
blender.exe -b --factory-startup -P run_vorschau.py -- ^
    --input "mesh.glb" --ausgabe-basis "vorschau\mesh" --groesse 1024 [--textur]
# -> vorschau\mesh_front.png  mesh_side.png  mesh_top.png
```
Nur die technische Erzeugung der Bilder (keine Bewertung/Freigabe). Checks:
`tests/check_33.py` (3 Ansichten, Perspektiv-Unterschied, vollständig im Bild,
Textur sichtbar, Eingabe unverändert, Alt-Verhalten) und `tests/check_34.py`
(CLI-Vertrag + Fehlerbehandlung, ohne Blender). Die bestehende `--preview`
(`render_preview`, vorne+seitlich) bleibt unverändert.

## Aufruf

```powershell
# eine Datei
blender.exe -b --factory-startup -P run_meshopt.py -- ^
    --input "input\Mann BASIS.glb" --output "output\Mann BASIS.glb" --profile humanoid

# Mesh-Vorschau aus drei Perspektiven (B1; Eingabe bleibt unveraendert)
blender.exe -b --factory-startup -P run_vorschau.py -- ^
    --input "mesh.glb" --ausgabe-basis "vorschau\mesh" --groesse 1024 [--textur]

# ganzer Ordner (Pro-Datei-Unterordner, Original bleibt erhalten)
py meshopt_ordner.py "<ORDNER>" --profil humanoid --zielkb 180 --lods 3 --preview --fbx

# Batch + Qualitaets-Gate
py batch.py --blender "<blender.exe>" --in raw_test --out opt_test --jobs 2
py tests/check_21.py opt_test/summary.csv
```

Wichtige Optionen: `--profile {humanoid,weapon,armor}`, `--target-kb` / `--zielkb`,
`--lods N`, `--preview`, `--fbx`, `--texture {auto,keep,bake,vertex,none}`,
`--normal-map`, `--rundung {original,leicht,mittel}`, `--trocken`. Details in `UEBERGABE-WEB.md`.

## Stand / Nachweis

- Alle 21 Bauplan-Schritte + Erweiterungen **E1..E6** umgesetzt, jeder mit eigenem
  Check (`tests/check_*.py`), Batch + Qualitaets-Gate laufen gruen.
- Echter Nutzer-GLB `Mann BASIS.glb`: **19460 KB -> 171.6 KB** (Ziel 180 KB).
- Bugfix (Block 5): sehr duenne, einschalige Ruestungsteile konnten zu einem
  **leeren GLB** werden (Voxel-Remesh loeschte sie aus) -> Sicherheitsnetz in
  `remesh.py`, Check 28.

## Umgebung

- Blender 5.1 (headless, `-b --factory-startup`).
- Nur Python-Standardlib + `bpy`/`bmesh`/`mathutils`.
- Windows/PowerShell; Python-Aufrufe via `py`.
