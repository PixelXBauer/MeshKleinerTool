# HINWEIS -- Herkunft & Integration (nicht Teil dieses Tools)

_Dieses Dokument beschreibt die **optionale Web-Einbindung** in das
"Cockpit/LLM-Gehirn" (anderes Projekt). Fuer das eigenstaendige
**MeshKleinerTool** ist nur die Kommandozeile (`meshopt_ordner.py`) bzw.
`START.bat` relevant. Hier steht nur, wie sich das Tool in ein Web-UI
einhaengen laesst -- hilfreich als Vorlage, aber ohne harte Abhaengigkeit._

## Was ist das?
`meshopt` ist ein headless-Blender-Tool, das KI-Rohmeshes (GLB/GLTF/OBJ/PLY/STL)
bereinigt, reduziert und unter ein Groessenbudget exportiert (Ziel in KB).
Dieses Dokument beschreibt den **Web-Zugang** ueber die Menueleiste des LLM-Gehirns
-- zusaetzlich zur Kommandozeile (`meshopt_ordner.py`) und zur Pipeline (`run_meshopt.py`).

## Wo ist der Knopf?
- Server starten: `START.bat` im LLM-Gehirn (Port **8971**).
- Web-UI oeffnen: **http://127.0.0.1:8971/**
- Oben in der Menueleiste: Knopf **🧊 Mesh kleiner** -> oeffnet den Dialog `#moSchirm`.

## Was macht der Dialog?
- **Ordner:** Ordnerpfad mit den Mesh-Dateien (oder aus der Bibliothek waehlen).
- **Profil (manuell):** `humanoid` / `weapon` / `armor`.
- **Zielgroesse (KB):** Budget, Standard 180.
- **Haken:** LODs, Preview, FBX, Trockenlauf.
- **Log + Fortschritt + Abbrechen.**

Nutzer-Fuehrung (Text im Dialog): Der Hilfetext im Dialog nennt seit 2026-12-02
ausdruecklich die **Pro-Datei-Unterordner-Struktur** (nicht mehr "GLB daneben"),
damit die Anzeige zur tatsaechlichen Ausgabe passt.

Ablauf je Datei: **pro Datei ein eigener Unterordner**, benannt wie die Datei inkl.
Endung (z. B. `Mann.glb\`). Darin: die neue, verkleinerte Datei (gleicher Name),
`<name>.report.json` (+ LODs/Preview/FBX falls gewaehlt) und ein Unterordner
`original\` mit dem unveraenderten Original (nichts wird geloescht). Gilt auch,
wenn nur EINE Datei im Ordner liegt.

Beispiel (Ordner `X` mit zwei Meshes):
```
X\Mann.glb\
   Mann.glb              (neu, klein)
   Mann.report.json
   original\Mann.glb     (Original)
X\Schwert.glb\
   Schwert.glb
   Schwert.report.json
   original\Schwert.glb
```

## Kommandozeile (ohne Web)
```
py meshopt_ordner.py "<ORDNER>" --profil humanoid --zielkb 180 --lods 3 --preview --fbx
py meshopt_ordner.py "<ORDNER>" --profil armor --preview --trocken     # nur zeigen
```
Optionen: `--profil {humanoid,weapon,armor}` (Pflicht), `--zielkb` (180),
`--lods` (0=aus, >=2 = Kette), `--preview`, `--fbx`, `--trocken`.

## Web-API (vom Web-UI benutzt)
- `POST /api/meshopt/start`  -- Koerper:
  `{ ordner, profil, zielkb, lods, preview, fbx, trocken }` -> `{ ok, lauf_id }`
- `GET  /api/meshopt/status?lauf_id=...` -> `{ ok, laeuft, fertig, fehler, ordner,
  profil, zielkb, zeilen:[...] }` (Log-Zeilen, letzte 400)
- `POST /api/meshopt/abbrechen` -- `{ lauf_id }` -> `{ ok }` (killt Blender-Kindprozess)

Laeufe werden pro `lauf_id` im Speicher gehalten (`MESHOPT_LAEUFE`). Nach einem
**Server-Neustart** sind alte `lauf_id`s weg ("Unbekannter lauf_id").

## Dateien (Zuordnung)
- Ordner-Tool:   `meshopt_project\meshopt_ordner.py` (ruft Blender headless auf)
- Pipeline:      `meshopt_project\meshopt\` + `run_meshopt.py` + `batch.py`
- Web-Knopf:     `web\index.html` (`.btn-meshopt`, `#moSchirm`)
- Web-Handler:   `web\assets\app.js` (`verdrahteMeshOpt()`)
- Server:        `app\server.js` (Block "Mesh kleiner (meshopt) Tool", ~Zeile 2096)
- Altes Tool:    `werkzeuge\meshzerkleinern\MeshZerkleinern.py` -> **VERALTET**
  (Kopf-Kommentar weist auf meshopt hin; hing am alten `mesh_reparatur.py`).

## Test-Nachweis (Block 3)
- End-to-End ueber die echte Web-API (Port 8971): Start -> Status -> "FERTIG.",
  `schwert.glb` 161.0 KB, Ziel OK.
- Web-Auslieferung geprueft: `/` enthaelt `btn-meshopt` + `moSchirm`;
  `/assets/app.js` enthaelt `verdrahteMeshOpt`; JS-Syntax `node --check` OK.
