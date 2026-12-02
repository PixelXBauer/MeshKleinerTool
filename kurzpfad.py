#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
kurzpfad.py -- Hilft bei WINDOWS-LANGEN PFADEN (>260 Zeichen).

Problem (bewaehrt gefunden 2026-11-18):
  Blender (bzw. sein eingebautes Python) kann Dateien mit sehr langen Pfaden
  NICHT finden -- os.path.isfile() liefert dann False, obwohl die Datei da ist.
  Ursache: das alte Windows-Limit MAX_PATH = 260 Zeichen. Ab ~260 Zeichen
  scheitert Blender stillschweigend mit "FEHLER: nicht gefunden".

Loesung:
  Vor dem Blender-Lauf Quelle + Ziel in einen KURZEN Zwischenordner kopieren
  (z. B. C:\\_mz\\<kurz>\\in.glb bzw. out.glb), dort verarbeiten, danach das
  Ergebnis wieder an den eigentlichen (langen) Zielort zurueckkopieren.

Die Konstante GRENZE = 250 laesst etwas Luft unter 260 schon VOR dem Umweg
greifen -- so laeuft auch der "kurze" Weg nie ins Limit.
"""

import os
import shutil
import tempfile

# Ab dieser Laenge wird der Kurzpfad-Umweg genommen (Luft unter 260).
GRENZE = 250

# Kurzer Arbeitsordner (bewusst flach: C:\_mz\...).
KURZ_BASIS = os.path.join(os.environ.get("SystemDrive", "C:") + os.sep, "_mz")


def ist_zu_lang(pfad):
    """True, wenn der absolute Pfad den Umweg ueber kurze Pfade braucht."""
    return len(os.path.abspath(pfad)) >= GRENZE


def braucht_kurzweg(*pfade):
    """True, wenn IRGENDEIN Pfad zu lang ist."""
    return any(ist_zu_lang(p) for p in pfade if p)


class KurzArbeit:
    """Kontext: kopiert Quellen in einen kurzen Ordner und zurueck.

    Nutzung:
        with KurzArbeit() as ka:
            kurz_in  = ka.rein(langer_quelpfad)      # -> kurzer Pfad
            kurz_out = ka.raus_platz(langer_zielpfad) # -> kurzer Zielpfad
            ...blender(kurz_in, kurz_out)...
            ka.zurueck(kurz_out, langer_zielpfad)     # Ergebnis zurueckkopieren

    Ist kein Pfad zu lang, wird NICHTS kopiert (Direktweg) -- kein Ballast.
    """

    def __init__(self, erzwingen=False):
        self.erzwingen = erzwingen
        self._aktiv = erzwingen
        self._dir = None
        self._zurueck = []  # [(kurz_ziel, lang_ziel)]

    def __enter__(self):
        return self

    def _arbeitsordner(self):
        if self._dir is None:
            os.makedirs(KURZ_BASIS, exist_ok=True)
            self._dir = tempfile.mkdtemp(prefix="mz_", dir=KURZ_BASIS)
        return self._dir

    def _nummer(self):
        return len(self._zurueck) + 1

    def rein(self, quelle, endung=None, name=None):
        """Quelle in kurzen Ordner kopieren. Rueckgabe: kurzer Pfad.

        name: optionaler Dateiname IM kurzen Ordner (z. B. Originalname, wenn
        ein Folgeskript den Namen fuer Ausgabedateien braucht, z. B. Renders).
        """
        quelle = os.path.abspath(quelle)
        if not self.erzwingen and not ist_zu_lang(quelle):
            return quelle
        self._aktiv = True
        ext = endung or os.path.splitext(quelle)[1]
        dateiname = name or ("in_%d%s" % (self._nummer(), ext))
        ziel = os.path.join(self._arbeitsordner(), dateiname)
        shutil.copy2(quelle, ziel)
        return ziel

    def raus_platz(self, lang_ziel, endung=None):
        """Kurzen Ausgabe-Platz reservieren. Rueckgabe: kurzer Zielpfad."""
        lang_ziel = os.path.abspath(lang_ziel)
        if not self.erzwingen and not ist_zu_lang(lang_ziel):
            return lang_ziel
        self._aktiv = True
        ext = endung or os.path.splitext(lang_ziel)[1]
        kurz = os.path.join(self._arbeitsordner(), "out_%d%s" % (self._nummer(), ext))
        return kurz

    def kurz_ordner(self, unter=None):
        """Kurzen Unterordner anlegen und zurueckgeben (z. B. fuer Renders)."""
        self._aktiv = True
        ziel = self._arbeitsordner()
        if unter:
            ziel = os.path.join(ziel, unter)
        os.makedirs(ziel, exist_ok=True)
        return ziel

    def zurueck_alle(self, kurz_ordner, lang_ordner):
        """Alle Dateien aus einem kurzen Ordner in den langen Zielordner kopieren."""
        if not self._aktiv:
            return
        lang_ordner = os.path.abspath(lang_ordner)
        os.makedirs(lang_ordner, exist_ok=True)
        if not os.path.isdir(kurz_ordner):
            return
        for name in os.listdir(kurz_ordner):
            q = os.path.join(kurz_ordner, name)
            if os.path.isfile(q):
                shutil.copy2(q, os.path.join(lang_ordner, name))

    def zurueck(self, kurz_out, lang_ziel):
        """Ergebnis vom kurzen Pfad an den echten (langen) Zielort kopieren."""
        if not self._aktiv:
            return
        lang_ziel = os.path.abspath(lang_ziel)
        if os.path.abspath(kurz_out) == lang_ziel:
            return
        os.makedirs(os.path.dirname(lang_ziel), exist_ok=True)
        if os.path.exists(kurz_out):
            shutil.copy2(kurz_out, lang_ziel)
        # Begleit-Report (falls erzeugt) mitnehmen.
        kurz_rep = os.path.splitext(kurz_out)[0] + "_report.json"
        if os.path.exists(kurz_rep):
            shutil.copy2(kurz_rep, os.path.splitext(lang_ziel)[0] + "_report.json")
        self._zurueck.append((kurz_out, lang_ziel))

    def zurueck_json(self, kurz_json, lang_json):
        """Eine vom Blender-Skript erzeugte JSON-Datei zurueckkopieren."""
        if not self._aktiv:
            return
        lang_json = os.path.abspath(lang_json)
        if os.path.abspath(kurz_json) == lang_json:
            return
        os.makedirs(os.path.dirname(lang_json), exist_ok=True)
        if os.path.exists(kurz_json):
            shutil.copy2(kurz_json, lang_json)

    def gelesen(self, kurz_out, lang_ziel):
        """Kurzpfad -> echter Pfad fuer Report-Auswertung (falls umgeleitet)."""
        return lang_ziel if self._aktiv or kurz_out != lang_ziel else kurz_out

    def __exit__(self, *exc):
        if self._dir and os.path.isdir(self._dir):
            shutil.rmtree(self._dir, ignore_errors=True)
        return False
