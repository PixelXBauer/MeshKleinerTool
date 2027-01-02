"""Optimierungsstufen + Einstellungen (Preset -> Config-Datei -> CLI, in dieser Reihenfolge).

Texturen sind in zwei GRUPPEN eingeteilt:
  farbe = basecolor (Albedo) + emissive   -> verlustbehaftet ok (JPEG)
  daten = normal + orm (Occlusion/Roughness/Metallic) -> JPEG-Artefakte stoeren
          Licht/Rauheit sichtbar -> fuer Godot verlustfrei (PNG) oder unangetastet
  andere = Texturen aus Erweiterungen (Clearcoat, Sheen ...) -> Format bleibt immer

Je Stufe:
  max_px       groesste Kantenlaenge je Rolle. NIE hochskalieren (immer aktiv).
  jpeg         JPEG-Qualitaet je Rolle
  subsampling  0 = 4:4:4 (scharf), 2 = 4:2:0 (kleiner, nur fuer Farbe sinnvoll)
  format       {"farbe": jpeg|png|original, "daten": png|jpeg|original}
               original = Format bleibt; Bild wird nur angefasst, wenn es verkleinert werden muss
  nur_groessere  True = Bilder <= max_px bleiben BYTE-GLEICH (kein Neukodieren)
  geo_ratio    Anteil Dreiecke, der bleibt (nur mit Geometrie-Schalter)
  geo_ziel_tris  feste Ziel-Dreieckszahl (hat Vorrang vor geo_ratio), 0 = aus
"""
import copy
import json

FARBE = ("basecolor", "emissive")
DATEN = ("normal", "orm")
ROLLEN = ("basecolor", "emissive", "normal", "orm", "andere")
FORMATE_FARBE = ("jpeg", "png", "original")
FORMATE_DATEN = ("png", "jpeg", "original")

STUFEN = {
    "high": {
        "name": "High Quality",
        "max_px": {"basecolor": 4096, "normal": 4096, "orm": 2048, "emissive": 2048, "andere": 4096},
        "jpeg": {"basecolor": 92, "normal": 95, "orm": 92, "emissive": 92},
        "subsampling": {"basecolor": 0, "normal": 0, "orm": 0, "emissive": 0},
        "format": {"farbe": "jpeg", "daten": "png"},
        "nur_groessere": False,
        "geo_ratio": 1.0,
        "geo_ziel_tris": 0,
    },
    "balanced": {
        "name": "Balanced",
        "max_px": {"basecolor": 2048, "normal": 2048, "orm": 1024, "emissive": 1024, "andere": 2048},
        "jpeg": {"basecolor": 88, "normal": 92, "orm": 88, "emissive": 88},
        "subsampling": {"basecolor": 2, "normal": 0, "orm": 0, "emissive": 2},
        "format": {"farbe": "jpeg", "daten": "jpeg"},
        "nur_groessere": False,
        "geo_ratio": 0.6,
        "geo_ziel_tris": 0,
    },
    "game": {
        "name": "Game Ready",
        "max_px": {"basecolor": 1024, "normal": 1024, "orm": 512, "emissive": 512, "andere": 1024},
        "jpeg": {"basecolor": 84, "normal": 90, "orm": 85, "emissive": 85},
        "subsampling": {"basecolor": 2, "normal": 0, "orm": 0, "emissive": 2},
        "format": {"farbe": "jpeg", "daten": "jpeg"},
        "nur_groessere": False,
        "geo_ratio": 0.35,
        "geo_ziel_tris": 0,
    },
    # Godot-Held: Albedo JPEG, Normal/ORM VERLUSTFREI, 2048 Kante, Geometrie nur mit --ziel-tris/--ratio.
    "godot": {
        "name": "Godot Hero",
        "max_px": {"basecolor": 2048, "normal": 2048, "orm": 2048, "emissive": 1024, "andere": 2048},
        "jpeg": {"basecolor": 90, "normal": 95, "orm": 92, "emissive": 90},
        "subsampling": {"basecolor": 2, "normal": 0, "orm": 0, "emissive": 2},
        "format": {"farbe": "jpeg", "daten": "png"},
        "nur_groessere": False,
        "geo_ratio": 1.0,
        "geo_ziel_tris": 0,
    },
}

# Reihenfolge, falls eine Bildrolle mehrfach genutzt wird: die anspruchsvollste gewinnt.
ROLLEN_RANG = ["andere", "normal", "orm", "basecolor", "emissive"]

# Schluessel, die eine Config-Datei (JSON) setzen darf -- gleiche Namen wie die CLI-Optionen.
CONFIG_SCHLUESSEL = {
    "stufe", "max_px", "farbe_max", "daten_max", "farbe_format", "farbe_qualitaet",
    "daten_format", "daten_qualitaet", "nur_groessere", "geometrie", "ratio", "ziel_tris",
    "keine_textur", "vorschau", "trimesh", "blender", "aus", "rekursiv",
}


def stufe(name):
    s = STUFEN.get(str(name or "").lower())
    if s is None:
        raise ValueError("Unbekannte Stufe %r (erlaubt: %s)" % (name, ", ".join(STUFEN)))
    return s


def gruppe(rolle):
    if rolle in FARBE:
        return "farbe"
    if rolle in DATEN:
        return "daten"
    return "andere"


def _px(wert, name):
    try:
        v = int(wert)
    except (TypeError, ValueError):
        raise ValueError("%s muss eine Zahl sein (z. B. 512, 1024, 2048, 4096), nicht %r" % (name, wert))
    if v < 16 or v > 16384:
        raise ValueError("%s=%d ausserhalb 16..16384" % (name, v))
    return v


def _q(wert, name):
    try:
        v = int(wert)
    except (TypeError, ValueError):
        raise ValueError("%s muss 1..100 sein, nicht %r" % (name, wert))
    if not 1 <= v <= 100:
        raise ValueError("%s=%d ausserhalb 1..100" % (name, v))
    return v


def baue(name, o=None):
    """Preset `name` + Ueberschreibungen `o` (dict, CLI/Config) -> fertige Einstellungen.

    o-Schluessel (alle optional): max_px, farbe_max, daten_max, farbe_format, farbe_qualitaet,
    daten_format, daten_qualitaet, nur_groessere, ratio, ziel_tris.
    """
    o = {k: v for k, v in (o or {}).items() if v is not None}
    st = copy.deepcopy(stufe(name))
    if "max_px" in o:
        m = _px(o["max_px"], "max_px")
        st["max_px"] = {r: m for r in ROLLEN}
    if "farbe_max" in o:
        m = _px(o["farbe_max"], "farbe_max")
        for r in FARBE:
            st["max_px"][r] = m
    if "daten_max" in o:
        m = _px(o["daten_max"], "daten_max")
        for r in DATEN:
            st["max_px"][r] = m
    if "farbe_format" in o:
        f = str(o["farbe_format"]).lower()
        if f not in FORMATE_FARBE:
            raise ValueError("farbe_format %r (erlaubt: %s)" % (f, ", ".join(FORMATE_FARBE)))
        st["format"]["farbe"] = f
    if "daten_format" in o:
        f = str(o["daten_format"]).lower()
        if f not in FORMATE_DATEN:
            raise ValueError("daten_format %r (erlaubt: %s)" % (f, ", ".join(FORMATE_DATEN)))
        st["format"]["daten"] = f
    if "farbe_qualitaet" in o:
        q = _q(o["farbe_qualitaet"], "farbe_qualitaet")
        for r in FARBE:
            st["jpeg"][r] = q
    if "daten_qualitaet" in o:
        q = _q(o["daten_qualitaet"], "daten_qualitaet")
        for r in DATEN:
            st["jpeg"][r] = q
    if "nur_groessere" in o:
        st["nur_groessere"] = bool(o["nur_groessere"])
    if "ratio" in o:
        st["geo_ratio"] = max(0.01, min(1.0, float(o["ratio"])))
    if "ziel_tris" in o:
        z = int(o["ziel_tris"])
        if z < 0:
            raise ValueError("ziel_tris darf nicht negativ sein")
        st["geo_ziel_tris"] = z
    st["stufe_id"] = str(name).lower()
    return st


def lies_config(pfad):
    """JSON-Config lesen. Unbekannte Schluessel -> Fehler (Tippfehler sollen auffallen)."""
    with open(pfad, "r", encoding="utf-8-sig") as fh:
        d = json.load(fh)
    if not isinstance(d, dict):
        raise ValueError("Config muss ein JSON-Objekt sein.")
    d = {k: v for k, v in d.items() if not str(k).startswith("_")}
    falsch = sorted(set(d) - CONFIG_SCHLUESSEL)
    if falsch:
        raise ValueError("Unbekannte Config-Schluessel: %s (erlaubt: %s)"
                         % (", ".join(falsch), ", ".join(sorted(CONFIG_SCHLUESSEL))))
    return d


def beschreibung(st):
    """Kurztext der wirksamen Einstellungen (fuer Log/Bericht)."""
    mp = st["max_px"]
    return ("Farbe %s q%d max %d | Daten %s max %d/%d | nur groessere: %s" % (
        st["format"]["farbe"], st["jpeg"]["basecolor"], mp["basecolor"],
        st["format"]["daten"], mp["normal"], mp["orm"], "ja" if st["nur_groessere"] else "nein"))


def haupt_rolle(rollen):
    """Aus mehreren Rollen die strengste waehlen (z. B. basecolor+orm -> orm = Daten)."""
    for r in ROLLEN_RANG:
        if r in rollen:
            return r
    return "andere"
