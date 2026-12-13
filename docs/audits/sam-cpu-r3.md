# SAM R3.0–R3.2 qualification

Official code pinned to [2b90b9f](https://github.com/facebookresearch/sam2/tree/2b90b9f5ceec907a1c18123530e92e794ad901a4). Official Meta checkpoint references and SHA-256 in backend/studio/sam_cpu.py. Optional Python 3.12 CPU runtime; no CUDA build; pinned torch 2.6.0 / torchvision 0.21.0 candidate combination. The Linux CI workflow installs the actual runtime and verifies model bytes before inference. No model weights committed.

## Scope
The shared adapter uses real SAM2ImagePredictor, RGB canonical bytes, pixel prompts, image-bound embedding, candidate score and model-private refinement logits. Explicit accept_proposal is a transaction: wrong image hash/dimensions/revision or replay fails; success creates DRAFT only. The Qt AI panel, proposal visual preview, persistent model/prompt provenance, sandboxed worker process and cancellation remain OPEN. The caller must prevent unsaved GUI edits before using acceptance.

## Smoke workflow
Two independent Linux CPU jobs, ten pinned source files each. Per image: actual first prompt and refined prediction, atomic accept, stale replay rejection, raster edit via service, five transforms, archive pixel/area/bbox checks and reopen. The report records actual timings and process peak RSS, and environment artifact records exact SHA/CPU/dependencies. Candidate prompts are not reviewed reference annotations. Grass/Hubble are exploratory inference, not negative/accuracy acceptance. Box prompt validation is unit-covered, actual box inference and GUI mouse/brush E2E remain open. No clinical or training accuracy claim.

## Local invocation
Use a separate Python 3.12 environment, install project requirements, CPU torch/torchvision from official PyTorch index (macOS uses normal wheel index), then:
    SAM2_BUILD_CUDA=0 python -m pip install --no-build-isolation 'git+https://github.com/facebookresearch/sam2.git@2b90b9f5ceec907a1c18123530e92e794ad901a4'
    python -m scripts.download_sam_weights tiny ./models
    python -m scripts.qualify_sam_cpu tiny ./smoke_dataset ./models/sam2.1_hiera_tiny.pt ./report-tiny
Repeat for small. Prepare smoke_dataset with separate scikit-image environment as documented. Only the setup step uses network. Never run on confidential images in public CI. No actual pass until run evidence is available. Full dependency lock, SBOM, macOS/Windows benchmarks remain open.
