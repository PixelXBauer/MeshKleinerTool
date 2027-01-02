"""texopt -- Textured Mesh Optimizer (Reiter "Textur-Mesh kleiner").

Verkleinert BEREITS TEXTURIERTE GLB-Dateien nachtraeglich. Eigenstaendig:
importiert NICHTS aus `meshopt` und aendert die bestehende Pipeline nicht.

Module:
  glb.py           GLB lesen / schreiben (Chunks, Padding, Buffer-Neuaufbau)
  pruefen.py       Strukturpruefung (Header, Chunks, Buffer, Offsets, Alignment, Bilder)
  analyse.py       Kennzahlen (Groesse, Texturen, Dreiecke, Materialien)
  stufen.py        Optimierungsstufen High Quality / Balanced / Game Ready
  textur.py        Texturstufe (Pillow): verkleinern, Alpha weg, neu kodieren
  vergleich.py     Vorher/Nachher-Vergleich (Materialien, UVs, Bounding-Box)
  trimesh_pruefung.py  optionale Gegenpruefung mit trimesh (Faces, Bounds)
  blender_lauf.py  startet Blender-Skripte als Kindprozess
  bl_geometrie.py  (laeuft IN Blender) Doppel-Vertices, optionale Reduktion
  bl_pruefen.py    (laeuft IN Blender) Re-Import-Pruefung
  bl_vorschau.py   (laeuft IN Blender) Vorschau-PNG

Reine Module (glb, pruefen, analyse, stufen, textur, vergleich) brauchen nur
Python 3.10+ und Pillow; trimesh_pruefung zusaetzlich trimesh (optional). Die bl_*.py-Skripte brauchen Blender.
"""
__version__ = "1.1.0"
