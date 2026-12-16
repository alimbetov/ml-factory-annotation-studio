"""Local segmentation engine registry. Optional runtimes are loaded only on demand."""
from dataclasses import dataclass
from typing import Protocol
from pathlib import Path
import hashlib
import os
import sys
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

# Exact artifact digests observed in successful CI 49113729425, f9afd7c.
# Engineering candidate admission only; never accept a self-asserted manifest hash.
SAM_ONNX_MANIFESTS = {
    "tiny": "cff8c857f57de80d735454ee76a1c667d53d7a78b3ff81e3b717e1e1b4a1a7bd",
    "small": "64f2f669267e6f60c8be0879eba0f30f87d7583b13fbd8ba499185e333862302",
}

EFFICIENT_SOURCE = "https://huggingface.co/opencv/image_segmentation_efficientsam"
ENGINES = {
    "grabcut": EngineSpec("grabcut", "opencv", Capability(True, True, False, 256),
                           "https://github.com/opencv/opencv", "Apache-2.0"),
    **{f"sam21-{m}": EngineSpec(f"sam21-{m}", "torch", Capability(True, True, True, 256),
        "https://github.com/facebookresearch/sam2", "Apache-2.0", v[2], v[1], "Apache-2.0")
        for m,v in MODELS.items()},
    **{f"sam21-{m}-onnx-fp32": EngineSpec(f"sam21-{m}-onnx-fp32","onnxruntime",
        Capability(True,True,True,256),"https://github.com/facebookresearch/sam2",
        "Apache-2.0",sha,f"sam21-{m}-onnx-fp32","Apache-2.0")
        for m,sha in SAM_ONNX_MANIFESTS.items()},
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
    if spec.id in {f"sam21-{m}-onnx-fp32" for m in SAM_ONNX_MANIFESTS}:
        from .sam_onnx_cpu import load_bundle
        manifest=load_bundle(path,spec.weight_sha256)
        if spec.id!=f"sam21-{manifest['variant']}-onnx-fp32":
            raise ValueError("ONNX variant mismatch")
        return path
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
    if engine_id in {f"sam21-{m}-onnx-fp32" for m in SAM_ONNX_MANIFESTS}:
        from .sam_onnx_cpu import SamOnnxCpu
        return SamOnnxCpu(path,spec.weight_sha256,threads=threads)
    if engine_id.startswith("efficientsam-"):
        from .efficient_cpu import EfficientCpu
        return EfficientCpu(spec, path, threads=threads)
    if engine_id == "mobilesam":
        from .mobile_cpu import MobileCpu
        return MobileCpu(spec, path, threads=threads)
    from .sam_cpu import SamCpu
    return SamCpu(engine_id.removeprefix("sam21-"), path, threads=threads)


# Concept engines share the registry module but not the legacy single-mask
# create_engine contract or automatic model-manager downloads.
@dataclass(frozen=True)
class ConceptEngineSpec:
    id: str
    runtime: str
    code_revision: str
    license_url: str
    text: bool
    visual_box: bool
    multi_instance: bool
    commercial_admitted: bool = False

from .concept_segmentation import SAM3_MODEL,SAM3_CODE_REVISION
CONCEPT_ENGINES={SAM3_MODEL:ConceptEngineSpec(SAM3_MODEL,"torch-cuda",SAM3_CODE_REVISION,
    "https://github.com/facebookresearch/sam3/blob/"+SAM3_CODE_REVISION+"/LICENSE",True,True,True)}

def create_concept_engine(engine_id,*,source,checkpoint,expected_sha,license_ack):
    if engine_id not in CONCEPT_ENGINES:raise ValueError("Unknown concept engine")
    from .sam3_concept import Sam3Concept
    return Sam3Concept(source,checkpoint,expected_sha,license_ack)


# Product portfolio: INT8 retired from all normal desktop profiles. Keep the
# exact registry spec for historical provenance and independent research scripts.
RETIRED_DESKTOP_ENGINES=frozenset({"efficientsam-int8"})
DESKTOP_ONNX_ENGINES=("sam21-tiny-onnx-fp32","sam21-small-onnx-fp32","grabcut","efficientsam-fp32")
DESKTOP_LEGACY_REFERENCE_ENGINES=("tiny","small")
# Learned image-mask engines in the supported ONNX portfolio; GrabCut has its own actual CPU gate.
ACTIVE_COCO_MODELS=tuple(model for model in DESKTOP_ONNX_ENGINES if model!="grabcut")

def int8_reference_enabled():
    """Explicit source-only qualification, never a packaged product feature."""
    return not getattr(sys,"frozen",False) and os.environ.get("MLF_EFFICIENTSAM_INT8_REFERENCE")=="1"

def require_desktop_engine(model):
    if model in RETIRED_DESKTOP_ENGINES and not int8_reference_enabled():
        raise ValueError("EfficientSAM INT8 is retired from the desktop product profile")

def desktop_engine_ids(*,onnx_only=False):
    return DESKTOP_ONNX_ENGINES if onnx_only else DESKTOP_LEGACY_REFERENCE_ENGINES+DESKTOP_ONNX_ENGINES

# Sole video candidate, separate from the single-image prompt contract.
VIDEO_PRIMARY_CANDIDATE="sam21-tiny-video-onnx"
VIDEO_ENGINE_IDS=(VIDEO_PRIMARY_CANDIDATE,)
