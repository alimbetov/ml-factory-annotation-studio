"""Laboratory compatibility import; implementation is shared with backend."""
import sys
from pathlib import Path
root=str(Path(__file__).resolve().parents[2])
if root not in sys.path:
    sys.path.insert(0,root)
from backend.studio.iste_runtime import crop, lift, patch, constrain_proposal, tiled_morphology
