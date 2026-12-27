"""CHECK 34: B1 -- Vorschau-CLI Vertrag (ohne Blender lauffaehig).

Prueft Argumente, erwartete Ausgabepfade und die Fehlerbehandlung der
Vorschau-CLI (meshopt.vorschau_cli): fehlende/ungueltige/leere Eingaben und
ungueltige Groesse muessen einen verstaendlichen Fehler + Exitcode != 0 ergeben.
Zusaetzlich: run_vorschau.py importiert meshopt.vorschau_cli (kein bpy dort).

Aufruf: py tests/check_34.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from meshopt import vorschau_cli  # noqa: E402

TMP = os.path.join(os.environ.get("TEMP", "."), "vorschau_cli_chk")


def _expect_exit(fn, *a, **kw):
    try:
        fn(*a, **kw)
    except SystemExit as e:
        code = e.code
        assert code not in (0, None), "SystemExit ohne Fehler-Code"
        return str(e) or str(code)
    raise AssertionError("kein SystemExit fuer %r %r" % (fn, a))


def main():
    os.makedirs(TMP, exist_ok=True)

    # --- Argumente ---
    a = vorschau_cli.parse_args(["--input", "x.glb", "--ausgabe-basis", "out/v"])
    assert a.input == "x.glb" and a.ausgabe_basis == "out/v"
    assert a.groesse == 1024, a.groesse          # Default laut Auftrag
    assert a.textur is False and a.engine == "auto"
    a2 = vorschau_cli.parse_args(["--input", "x.glb", "--ausgabe-basis", "b", "--groesse", "256"])
    assert a2.groesse == 256

    # --- Erwartete Pfade (drei Ansichten) ---
    assert vorschau_cli.erwartete_pfade("out/v") == [
        "out/v_front.png", "out/v_side.png", "out/v_top.png"]

    # --- Fehlerfaelle: verstaendlich + Exit != 0 ---
    msg = _expect_exit(vorschau_cli.pruefe_eingabe, os.path.join(TMP, "gibtsnicht.glb"))
    assert "nicht gefunden" in msg, msg

    leer = os.path.join(TMP, "leer.glb")
    open(leer, "wb").close()
    msg = _expect_exit(vorschau_cli.pruefe_eingabe, leer)
    assert "leer" in msg, msg

    falsch = os.path.join(TMP, "bild.png")
    with open(falsch, "wb") as fh:
        fh.write(b"x")
    msg = _expect_exit(vorschau_cli.pruefe_eingabe, falsch)
    assert "nicht unterstuetzt" in msg and ".png" in msg, msg

    gueltig = os.path.join(TMP, "ok.glb")
    with open(gueltig, "wb") as fh:
        fh.write(b"\0\0\0")
    vorschau_cli.pruefe_eingabe(gueltig)          # darf nicht werfen

    msg = _expect_exit(vorschau_cli.pruefe_groesse, 0)
    assert "groesser als 0" in msg, msg
    vorschau_cli.pruefe_groesse(512)              # darf nicht werfen

    # --- run_vorschau.py bindet die pure CLI-Schicht ein (kein bpy dort) ---
    quelle = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                               "run_vorschau.py"), encoding="utf-8").read()
    assert "meshopt.vorschau_cli" in quelle, "run_vorschau.py nutzt vorschau_cli nicht"
    assert "render_preview_views" in quelle, "run_vorschau.py nutzt render_preview_views nicht"

    print("CHECK 34 OK  (CLI-Vertrag: Argumente, Pfade, Fehlerbehandlung)")


if __name__ == "__main__":
    main()
