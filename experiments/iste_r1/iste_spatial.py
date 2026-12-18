"""Laboratory compatibility import; implementation is shared with backend."""
import sys
from pathlib import Path
root=str(Path(__file__).resolve().parents[2])
if root not in sys.path:
    sys.path.insert(0,root)
from backend.studio.iste_spatial import MAX_PIXELS, dense, encoded, topology, shared, snap, brush
