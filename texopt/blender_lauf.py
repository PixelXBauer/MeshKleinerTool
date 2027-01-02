"""Blender-Skripte (bl_*.py) als Kindprozess starten und ihre JSON-Antwort lesen.

Jedes bl_*.py schreibt als LETZTE Zeile:  TEXOPT_JSON {...}
So stoert Blenders eigene Konsolenausgabe das Auslesen nicht.
"""
import json
import os
import subprocess

STANDARD_BLENDER = r"C:\Program Files\Blender Foundation\Blender 5.1\blender.exe"
HIER = os.path.dirname(os.path.abspath(__file__))
MARKE = "TEXOPT_JSON "


def finde_blender(wunsch=None):
    for k in (wunsch, os.environ.get("TEXOPT_BLENDER"), STANDARD_BLENDER):
        if k and os.path.isfile(k):
            return k
    return None


def befehl(blender, skript, args):
    """Blender-Programm -> blender -b --factory-startup -P skript -- args.
    Alles andere (z. B. ein Python mit pip-Modul 'bpy', nur fuer Tests) -> python skript -- args."""
    pfad = os.path.join(HIER, skript)
    if "blender" in os.path.basename(blender).lower():
        return [blender, "-b", "--factory-startup", "-P", pfad, "--"] + list(args)
    return [blender, pfad, "--"] + list(args)


def starte(blender, skript, args, timeout=1800):
    """-> (ok, antwort_dict, log_text)."""
    try:
        r = subprocess.run(befehl(blender, skript, args), capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=timeout)
    except subprocess.TimeoutExpired:
        return False, {"fehler": "Blender-Zeitlimit (%d s) ueberschritten." % timeout}, ""
    except OSError as e:
        return False, {"fehler": "Blender-Start fehlgeschlagen: %s" % e}, ""
    text = (r.stdout or "") + "\n" + (r.stderr or "")
    antwort = None
    for zeile in reversed(text.splitlines()):
        if MARKE in zeile:
            try:
                antwort = json.loads(zeile[zeile.rindex(MARKE) + len(MARKE):])
            except ValueError:
                pass
            break
    if antwort is None:
        return False, {"fehler": "Blender lieferte keine Antwort (Code %s). Letzte Ausgabe: %s"
                       % (r.returncode, text.strip()[-600:])}, text
    return bool(antwort.get("ok")), antwort, text
