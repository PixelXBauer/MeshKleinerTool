"""Kleine Hilfsfunktionen: Logging und Kommandozeilen-Argumente."""
import sys


def log(msg: str) -> None:
    """Gibt eine einheitlich markierte Meldung aus (sofort gespuelt)."""
    print(f"[meshopt] {msg}", flush=True)


def script_args() -> list[str]:
    """Argumente nach '--'; ohne '--' werden sys.argv[1:] genommen.

    Der Fallback erlaubt den Aufruf ueber das pip-Modul 'bpy', bei dem
    die Trennung durch '--' nicht gesetzt ist.
    """
    if "--" in sys.argv:
        return sys.argv[sys.argv.index("--") + 1:]
    return sys.argv[1:]
