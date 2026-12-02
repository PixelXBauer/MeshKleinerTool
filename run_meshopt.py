"""Einstieg fuer Blender:  blender -b --factory-startup -P run_meshopt.py -- <args>"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from meshopt import __version__
from meshopt.util import log

try:
    from meshopt.pipeline import main
except ImportError:
    log(f"Geruest ok, Version {__version__}")
else:
    main()
