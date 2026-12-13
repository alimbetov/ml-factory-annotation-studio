# AI-R4 — incremental admission

Initial scope: registry and protocol compatible with existing SAM 2.1 adapter; optional
OpenCV CPU GrabCut and explicit nonmutating morphology helpers. No GUI or release claim.
The current Proposal uses a numeric score; GrabCut's 0 is a placeholder, not confidence.
Its model_sha256 field identifies an algorithm/version fingerprint, not a checkpoint.
Persisting complete provenance and typed score semantics is still required.

## Candidate ledger
- SAM 2.1 tiny/small: existing pinned official checkpoint hashes; Apache-2.0.
- OpenCV: Apache-2.0 code; candidate headless wheel 4.11.0.86. Bundled third-party
  licenses and security review pending. Do not interpret source license as wheel SBOM.
- EfficientSAM FP32/INT8: OpenCV Model Zoo model card explicitly licenses all files
  Apache-2.0 and publishes hashes recorded in registry:
  https://huggingface.co/opencv/image_segmentation_efficientsam
  Runtime implementation pending; CPU ONNX graph input/output qualification required.
  Six prompt slots include box corners; model-specific label mapping must be validated.
- MobileSAM: upstream Apache-2.0 (https://github.com/ChaoningZhang/MobileSAM);
  exact checkpoint and upstream commit, dependencies and actual CPU inference pending.
- ONNX Runtime MIT, PyTorch BSD-style and PySide6 LGPL/GPL/commercial require their
  own dependency and distribution review.

## Status
R4.1/2 protocol and registry implemented; R4.3 classical adapter and R4.4 morphology
helpers implemented, pending CI. Watershed and review UI open. R4.5/6 candidate
metadata only. R4.7/8/9/10/11 open (license ledger is not a complete SBOM; synthetic
RLE regression is not downstream parity). No performance or production claim.

Run: python -m pip install -r backend/requirements-dev.txt -r backend/requirements-opencv.txt
Then python -m pytest -q tests/desktop/test_segmentation_registry_r4.py tests/desktop/test_segmentation_contract.py

Benchmark plan: 200 independently annotated representative images, identical prompts,
hardware and runtime versions; report NoC@90, IoU, Dice, Boundary IoU, cold load,
image preparation, full warm prompt latency, peak RSS, failed/empty proposals and
total human annotation time. No device-independent speed claim. Actual COCO export,
transforms, holes/multipart, stale proposal rejection and independent consumer
parity required for every engine. Existing workflows remain unchanged.
