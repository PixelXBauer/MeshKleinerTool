"""Check texopt Ende-zu-Ende MIT Blender (normales Python starten, nicht in Blender):

  py tests/check_texopt_blender.py [--blender "C:\\...\\blender.exe"]   -> "CHECK TEXOPT BLENDER OK"

1. Erzeugt die Testmeshes (tests/texopt_testassets.py) in tex_test\\ (falls fehlend).
2. Je Testmesh: alle drei Stufen, Game Ready zusaetzlich mit Geometrie + Vorschau.
   Erwartet: ok, Datei kleiner, Bericht vorhanden, Original byte-gleich (MD5).
3. Rueckfall: kaputte Geometrie -> verworfen, Textur trotzdem OK;
   kaputter Textur-Kandidat -> sicherer Modus.
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys

HIER = os.path.dirname(os.path.abspath(__file__))
WURZEL = os.path.dirname(HIER)
sys.path.insert(0, WURZEL)
from texopt import blender_lauf  # noqa: E402

FEHLER = []


def p(name, ok, info=""):
    print(("  [OK] " if ok else "  [X ] ") + name + ("" if ok else "  " + str(info)[:400]))
    if not ok:
        FEHLER.append(name)


def md5(pfad):
    with open(pfad, "rb") as fh:
        return hashlib.md5(fh.read()).hexdigest()


def lauf(args, env=None):
    r = subprocess.run([sys.executable, os.path.join(WURZEL, "texopt_datei.py")] + args,
                       capture_output=True, text=True, encoding="utf-8", errors="replace",
                       env=dict(os.environ, **(env or {})))
    for z in reversed(r.stdout.splitlines()):
        if z.startswith("ERGEBNIS_JSON "):
            return json.loads(z[len("ERGEBNIS_JSON "):]), r.stdout
    return {"ok": False, "fehler": "keine Antwort"}, r.stdout + r.stderr


def main():
    wunsch = sys.argv[sys.argv.index("--blender") + 1] if "--blender" in sys.argv else None
    blender = blender_lauf.finde_blender(wunsch)
    if not blender:
        print("Blender nicht gefunden (--blender PFAD angeben).")
        sys.exit(1)
    os.environ["TEXOPT_BLENDER"] = blender
    test = os.path.join(WURZEL, "tex_test")
    namen = ["figur_4k.glb", "alpha_mix.glb", "rig_anim.glb"]
    if not all(os.path.isfile(os.path.join(test, n)) for n in namen):
        print("Erzeuge Testmeshes ...")
        cmd = blender_lauf.befehl(blender, os.path.join("..", "tests", "texopt_testassets.py"), ["--out", test])
        subprocess.run(cmd, capture_output=True)
    for n in namen:
        p("Testmesh vorhanden: " + n, os.path.isfile(os.path.join(test, n)))
    for n in namen:
        q = os.path.join(test, n)
        vorher = md5(q)
        aus = os.path.join(test, "_aus_" + os.path.splitext(n)[0])
        shutil.rmtree(aus, ignore_errors=True)
        for stufe in ("high", "balanced", "game"):
            extra = ["--geometrie", "--vorschau"] if stufe == "game" else []
            d, log = lauf(["optimieren", q, "--stufe", stufe, "--aus", aus] + extra)
            ok = d.get("ok") and os.path.isfile(d.get("ziel", "")) and \
                os.path.getsize(d["ziel"]) < os.path.getsize(q) and \
                os.path.isfile(os.path.splitext(d["ziel"])[0] + ".texopt.json")
            p("%s %s: ok, kleiner (%s %%), Bericht da" % (n, stufe, d.get("ersparnis_prozent")), ok, d.get("fehler") or log[-600:])
            if stufe == "game" and ok:
                p("%s game: Geometrie angenommen" % n, any(v["stufe"] == "geometrie" and v["ok"] for v in d["verlauf"]), d["verlauf"])
                p("%s game: Vorschau-PNGs da" % n, all(os.path.isfile(x) for x in d.get("vorschau", {}).values())
                  and len(d.get("vorschau", {})) == 2, d.get("vorschau"))
            if ok:
                pr, _ = lauf(["pruefen", d["ziel"]])
                p("%s %s: Ergebnis besteht 'pruefen' (Struktur + Blender-Import)" % (n, stufe), pr.get("ok"), pr)
        p("%s: Original unveraendert (MD5)" % n, md5(q) == vorher)

    q = os.path.join(test, "figur_4k.glb")
    aus = os.path.join(test, "_aus_rueckfall")
    shutil.rmtree(aus, ignore_errors=True)
    d, log = lauf(["optimieren", q, "--stufe", "balanced", "--geometrie", "--aus", aus],
                  {"TEXOPT_TEST_SABOTAGE": "geometrie"})
    geo = [v for v in d.get("verlauf", []) if v["stufe"] == "geometrie"]
    p("Rueckfall Geometrie: verworfen, Texturstufe auf Original OK",
      d.get("ok") and geo and not geo[0]["ok"] and d.get("ergebnis_aus") == "textur", d.get("verlauf"))
    d, log = lauf(["optimieren", q, "--stufe", "balanced", "--aus", aus], {"TEXOPT_TEST_SABOTAGE": "textur"})
    p("Rueckfall Textur: erster Kandidat verworfen, sicherer Modus angenommen",
      d.get("ok") and d.get("ergebnis_aus") == "textur_sicher", d.get("verlauf"))
    shutil.rmtree(aus, ignore_errors=True)
    if FEHLER:
        print("CHECK TEXOPT BLENDER FEHLER: %d" % len(FEHLER))
        sys.exit(1)
    print("CHECK TEXOPT BLENDER OK")


main()
