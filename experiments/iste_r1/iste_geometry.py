"""Compatibility import for the isolated lab: one backend kernel implementation."""
import sys
from pathlib import Path
root=str(Path(__file__).resolve().parents[2])
if root not in sys.path:
    sys.path.insert(0,root)
from backend.studio.iste_geometry import Mask, Budget, Region, intervals, encode, area, combine, plan
from backend.studio.iste_geometry import _check, _size, DENSE_PIXELS
