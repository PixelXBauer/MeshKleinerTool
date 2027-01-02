"""GLB lesen und schreiben -- streng nach glTF-2.0-Spezifikation.

Die Regeln, gegen die fremde Skripte typischerweise verstossen:
  * Header 12 Byte: Magic b"glTF", Version 2, Gesamtlaenge == Dateigroesse.
  * Chunk 0 = JSON (Typ 0x4E4F534A), mit LEERZEICHEN (0x20) auf 4 Byte aufgefuellt.
  * Chunk 1 = BIN  (Typ 0x004E4942), mit NULL-Bytes auf 4 Byte aufgefuellt.
  * buffers[0].byteLength = echte Datenlaenge (ohne Auffuellung), <= BIN-Chunk-Laenge.
  * Jede bufferView liegt komplett im Buffer; Accessoren sind auf ihre
    Komponentengroesse ausgerichtet (darum beginnt hier JEDE bufferView auf 4 Byte).

`baue_bin_neu` baut den BIN-Chunk komplett neu auf, statt Offsets zu flicken:
jede bufferView wird (ggf. mit neuem Inhalt) hintereinander kopiert, byteOffset
und byteLength werden neu gesetzt, buffers[0].byteLength am Ende. Accessoren
bleiben unveraendert, weil sie relativ zu ihrer bufferView adressieren.
"""
import copy
import json
import struct

MAGIC = b"glTF"
CHUNK_JSON = 0x4E4F534A
CHUNK_BIN = 0x004E4942


class GlbFehler(Exception):
    """Datei ist kein lesbares GLB (Text = Ursache auf Deutsch)."""


def _pad(n, a=4):
    return (a - (n % a)) % a


def lies_glb(daten):
    """bytes -> (gltf_dict, bin_bytes_oder_None). Wirft GlbFehler mit Ursache."""
    if len(daten) < 20:
        raise GlbFehler("Datei zu kurz fuer ein GLB (%d Byte)." % len(daten))
    magic, version, laenge = struct.unpack_from("<4sII", daten, 0)
    if magic != MAGIC:
        raise GlbFehler("Kein GLB: Magic ist %r statt b'glTF'." % magic)
    if version != 2:
        raise GlbFehler("GLB-Version %d (erwartet 2)." % version)
    if laenge != len(daten):
        raise GlbFehler("Header-Laenge %d passt nicht zur Dateigroesse %d (Datei abgeschnitten "
                        "oder Header nach Aenderung nicht neu berechnet)." % (laenge, len(daten)))
    pos = 12
    gltf = None
    binteil = None
    nr = 0
    while pos < len(daten):
        if pos + 8 > len(daten):
            raise GlbFehler("Chunk-Kopf %d unvollstaendig bei Byte %d." % (nr, pos))
        clen, ctyp = struct.unpack_from("<II", daten, pos)
        start = pos + 8
        ende = start + clen
        if ende > len(daten):
            raise GlbFehler("Chunk %d (Laenge %d) ragt ueber das Dateiende hinaus." % (nr, clen))
        if clen % 4:
            raise GlbFehler("Chunk %d hat Laenge %d (nicht durch 4 teilbar -- Auffuellung fehlt)."
                            % (nr, clen))
        roh = daten[start:ende]
        if nr == 0:
            if ctyp != CHUNK_JSON:
                raise GlbFehler("Erster Chunk ist nicht JSON (Typ 0x%08X)." % ctyp)
            try:
                text = roh.decode("utf-8")
            except UnicodeDecodeError as e:
                raise GlbFehler("JSON-Chunk ist kein gueltiges UTF-8: %s" % e)
            rest = text.rstrip(" ")
            if rest != rest.rstrip("\x00"):
                raise GlbFehler("JSON-Chunk mit NULL-Bytes statt Leerzeichen aufgefuellt "
                                "(viele Importer brechen hier ab).")
            try:
                gltf = json.loads(rest)
            except ValueError as e:
                raise GlbFehler("JSON-Chunk nicht lesbar: %s" % e)
        elif nr == 1 and ctyp == CHUNK_BIN:
            binteil = bytes(roh)
        elif ctyp == CHUNK_BIN:
            raise GlbFehler("Mehr als ein BIN-Chunk (Chunk %d)." % nr)
        # unbekannte Chunks werden laut Spezifikation ignoriert
        pos = ende
        nr += 1
    if gltf is None:
        raise GlbFehler("Kein JSON-Chunk gefunden.")
    return gltf, binteil


def schreibe_glb(gltf, binteil):
    """(gltf_dict, bin_bytes_oder_None) -> GLB-Bytes, spezifikationskonform aufgefuellt."""
    js = json.dumps(gltf, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")
    js += b" " * _pad(len(js))
    teile = [struct.pack("<II", len(js), CHUNK_JSON), js]
    if binteil is not None and len(binteil) > 0:
        b = bytes(binteil) + b"\x00" * _pad(len(binteil))
        teile += [struct.pack("<II", len(b), CHUNK_BIN), b]
    koerper = b"".join(teile)
    return struct.pack("<4sII", MAGIC, 2, 12 + len(koerper)) + koerper


def view_bytes(gltf, binteil, view_index):
    """Rohbytes einer bufferView (nur Buffer 0 = BIN-Chunk)."""
    bv = gltf["bufferViews"][view_index]
    if bv.get("buffer", 0) != 0:
        raise GlbFehler("bufferView %d zeigt auf Buffer %d (nur der BIN-Chunk wird unterstuetzt)."
                        % (view_index, bv.get("buffer")))
    off = bv.get("byteOffset", 0)
    return binteil[off:off + bv["byteLength"]]


def baue_bin_neu(gltf, binteil, ersatz=None):
    """Baut gltf + BIN neu auf. `ersatz` = {view_index: neue_bytes}.

    Gibt (neues_gltf, neuer_bin) zurueck. Das Eingabe-gltf wird nicht veraendert.
    Nur Buffer 0 (BIN-Chunk) wird unterstuetzt; andere Buffer -> GlbFehler.
    """
    ersatz = ersatz or {}
    neu = copy.deepcopy(gltf)
    buffers = neu.get("buffers", [])
    if len(buffers) > 1 or (buffers and "uri" in buffers[0]):
        raise GlbFehler("Datei nutzt externe oder mehrere Buffer -- nur eingebettete GLB "
                        "(ein BIN-Chunk) werden unterstuetzt.")
    teile = []
    pos = 0
    for i, bv in enumerate(neu.get("bufferViews", [])):
        inhalt = ersatz[i] if i in ersatz else view_bytes(gltf, binteil, i)
        luecke = _pad(pos)
        if luecke:
            teile.append(b"\x00" * luecke)
            pos += luecke
        bv["buffer"] = 0
        bv["byteOffset"] = pos
        bv["byteLength"] = len(inhalt)
        teile.append(bytes(inhalt))
        pos += len(inhalt)
    neuer_bin = b"".join(teile)
    if neu.get("bufferViews"):
        if not buffers:
            neu["buffers"] = [{}]
        neu["buffers"][0]["byteLength"] = len(neuer_bin)
    return neu, neuer_bin


def neue_view(gltf, binteil, inhalt):
    """Haengt eine neue bufferView mit `inhalt` an (z. B. zum Einbetten einer
    externen Textur). Gibt (gltf, bin, view_index) zurueck -- aufgeraeumt ueber
    baue_bin_neu, also wieder korrekt ausgerichtet."""
    neu = copy.deepcopy(gltf)
    neu.setdefault("bufferViews", []).append({"buffer": 0, "byteOffset": 0, "byteLength": 0})
    idx = len(neu["bufferViews"]) - 1
    if not neu.get("buffers"):
        neu["buffers"] = [{"byteLength": 0}]
    altbin = binteil or b""
    # Platzhalter-View zeigt auf nichts; Ersatz liefert den Inhalt.
    neu2, bin2 = baue_bin_neu(neu, altbin, {idx: inhalt})
    return neu2, bin2, idx
