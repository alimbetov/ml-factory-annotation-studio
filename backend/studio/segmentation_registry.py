"""Local segmentation engine registry. Optional runtimes are loaded only on demand."""
from dataclasses import dataclass
from typing import Protocol
from pathlib import Path
import hashlib
from .segmentation import ImageIdentity, Prompts, Proposal
from .sam_cpu import MODELS

@dataclass(frozen=True)
class Capability:
    points: bool
    box: bool
    refinement: bool
    max_points: int

@dataclass(frozen=True)
class EngineSpec:
    id: str
    runtime: str
    capability: Capability
    source: str
    code_license: str
    weight_sha256: str | None = None
    weight_name: str | None = None
    weight_license: str | None = None
    implemented: bool = True

class SegmentationAdapter(Protocol):
    def set_image(self, identity: ImageIdentity, png: bytes) -> float: ...
    def predict(self, identity: ImageIdentity, category: str, prompts: Prompts,
                refine: str | None = None) -> Proposal: ...

EFFICIENT_SOURCE = "https://huggingface.co/opencv/image_segmentation_efficientsam"
ENGINES = {
    "grabcut": EngineSpec("grabcut", "opencv", Capability(True, True, False, 256),
                           "https://github.com/opencv/opencv", "Apache-2.0"),
    **{f"sam21-{m}": EngineSpec(f"sam21-{m}", "torch", Capability(True, True, True, 256),
        "https://github.com/facebookresearch/sam2", "Apache-2.0", v[2], v[1], "Apache-2.0")
        for m,v in MODELS.items()},
    "efficientsam-fp32": EngineSpec("efficientsam-fp32", "onnxruntime", Capability(True, True, False, 6),
        EFFICIENT_SOURCE, "Apache-2.0", "4eb496e0a7259d435b49b66faf1754aa45a5c382a34558ddda9a8c6fe5915d77",
        "image_segmentation_efficientsam_ti_2025april.onnx", "Apache-2.0"),
    "efficientsam-int8": EngineSpec("efficientsam-int8", "onnxruntime", Capability(True, True, False, 6),
        EFFICIENT_SOURCE, "Apache-2.0", "5ecc8d59a2802c32246e68553e1cf8ce74cf74ba707b84f206eb9181ff774b4e",
        "image_segmentation_efficientsam_ti_2025april_int8.onnx", "Apache-2.0"),
    "mobilesam": EngineSpec("mobilesam", "torch", Capability(True, True, True, 256),
        "https://github.com/ChaoningZhang/MobileSAM", "Apache-2.0",
        "6dbb90523a35330fedd7f1d3dfc66f995213d81b29a5ca8108dbcdd4e37d6c2f",
        "mobile_sam.pt", None),
}

def verify_weights(spec: EngineSpec, checkpoint):
    if not spec.weight_sha256 or not spec.weight_name or checkpoint is None:
        raise ValueError("No admitted checkpoint")
    path = Path(checkpoint)
    if path.is_symlink() or not path.is_file():
        raise ValueError("Missing checkpoint or symbolic link")
    with path.open("rb") as stream:
        actual = hashlib.file_digest(stream, "sha256").hexdigest()
    if actual != spec.weight_sha256:
        raise ValueError("Checkpoint SHA-256 mismatch")
    return path

def create_engine(engine_id: str, checkpoint=None, *, threads=4) -> SegmentationAdapter:
    if engine_id not in ENGINES:
        raise ValueError("Unknown segmentation engine")
    spec = ENGINES[engine_id]
    if not spec.implemented:
        raise ValueError("Engine not implemented")
    if not isinstance(threads, int) or isinstance(threads, bool) or not 1 <= threads <= 32:
        raise ValueError("Invalid CPU thread count")
    if engine_id == "grabcut":
        if checkpoint is not None:
            raise ValueError("GrabCut does not accept weights")
        from .opencv_cpu import GrabCutCpu
        return GrabCutCpu()
    path = verify_weights(spec, checkpoint)
    if engine_id.startswith("efficientsam-"):
        from .efficient_cpu import EfficientCpu
        return EfficientCpu(spec, path, threads=threads)
    if engine_id == "mobilesam":
        from .mobile_cpu import MobileCpu
        return MobileCpu(spec, path, threads=threads)
    from .sam_cpu import SamCpu
    return SamCpu(engine_id.removeprefix("sam21-"), path, threads=threads)
