# Desktop Pilot — source-based local installation

This is a pilot, not a signed native installer or production acceptance. Use the feature branch only; back up existing data before workspace updates (current SQLite schema v7). The default launcher opens the Client Shell in ~/MLF_Client_Mock_R1 (override with --client-workspace or MLF_CLIENT_WORKSPACE). The legacy diagnostic editor is separate (launch with --legacy-editor; default ~/MLF_Annotation_Pilot). The models are stored in ~/MLF_Models. No server is needed. SQLite backups remain self-contained.

## macOS 14.4+ / Linux
Install Python 3.12 and Git. On Ubuntu: sudo apt-get install libegl1 libgl1 libxkbcommon0 libfontconfig1.
From repo root:
    python3.12 scripts/desktop_pilot.py --setup
    python3.12 scripts/desktop_pilot.py --launch

For both local models:
    python3.12 scripts/desktop_pilot.py --setup --sam
    python3.12 scripts/desktop_pilot.py --launch

## Windows PowerShell
Install Python 3.12 and Git. Candidate setup, not Windows-qualified:
    py -3.12 scripts/desktop_pilot.py --setup --sam
    py -3.12 scripts/desktop_pilot.py --launch

Initial installation needs internet and substantial disk space for PyTorch and weights. Manual-only setup does not install torch or download weights. Offline launch never installs dependencies or downloads checkpoints. If setup fails, preserve the error and do not disable checksum validation. Inference is local.

## Local video prerequisites

Install matching `ffmpeg` and `ffprobe` binaries and put them on PATH (`brew install ffmpeg` on macOS; `sudo apt-get install ffmpeg` on Ubuntu). They are not bundled with the pilot; inspect the licenses of the build before distribution. Use «Импортировать видео», choose a file and a whole-second interval. The pilot handles MP4/MOV H.264 and AVI MJPEG, up to 256 MiB and 10 minutes, at most 12 MP, 18,000 scanned frames and 300 selected frames; the first stream and SAR 1:1 are required. Original video and PTS lineage are stored in the workspace backup. Missing/nonmonotonic/mismatched PTS fail closed. The full video player, stream selector, other codecs and crash recovery remain open.

## Client Shell acceptance
Open the login screen, Connection Settings and select a synthetic MOCK user/project. LIVE login remains unavailable. Keep workspaces separate; no automatic migration of legacy data.

## Legacy diagnostic acceptance
For the following standalone editor steps use `python3.12 scripts/desktop_pilot.py --launch --legacy-editor` (Windows: `py -3.12`).
1. Use the demo or public Smoke Dataset, not private production images.
2. Import PNG/JPEG, prepare with draggable crop and preview, commit child.
3. Add class name and supercategory. Categories are append-only with stable IDs.
4. Select Tiny/Small, point +/− or box, predict/refine, accept draft, edit and save.
5. Approve locally. Batch generates five orthogonal variants; additional eight operations are individually available in parameter dialog. Resize conservatively rejects any non-reversible raster result; crop rejects visible fragments below explicit threshold and empty output; color/noise keep geometry unchanged. 
6. Review each derived image, export COCO and inspect archive. Local Mock is not LIVE.
7. Backup via UI, restore to fresh workspace when needed. Do not delete BLOBs.

Open: real Qt workflow acceptance, physical Mac/Windows pilot, installer/SBOM/signing, full PRE profiles, full Video Studio/LIVE, downstream CVAT, full CAS cutover. No claim of actual installation on user's computer.


## Release pilot — mandatory user acceptance
Use an isolated workspace: `python3.12 scripts/desktop_pilot.py --launch --client-workspace ~/MLF_AI_Pilot`.
Install all four main models explicitly with `python3.12 scripts/desktop_pilot.py --setup --sam --efficient` (Windows: `py -3.12`). Optional profiles: `--sam` only, `--efficient` only, or neither for manual-only setup. The downloader verifies existing or new weights; launch does not install or fetch anything. No production files or secrets in Git.
1. In MOCK select user/project, bind taxonomy, import five permitted own PNG/JPEG files and one short supported video.
2. Prepare images, compare manual polygon and Smart Click, correct mask, accept DRAFT, reopen, verify revisions, and compare COCO RLE with displayed mask. Record model, cold/warm latency, corrective clicks and accepted/rejected count; scores are not accuracy.
3. Register local original explicitly, obtain MOCK task/lease, run QC, send base submission, confirm MOCK receipt and reviewer preview. Do not create a dataset or choose TRAIN/VAL/TEST.
4. Restart and verify history; test missing weights, wrong format, cancellation and failed submission. Save screenshots and local observations outside repository.
5. Verify backup/restore in a separate directory. No destructive cleanup or migration of existing user workspaces.
Release decision: source-based MOCK pilot only until physical UAT passes; LIVE blocked until actual server URL, OpenAPI, OIDC issuer/public client/callback, trusted storage origins and test account are supplied. No dataset/AI automation expansion.

## ONNX-only source pilot candidate
Separate environment .venv-pilot-onnx; no migration of the existing torch environment. Python 3.12 required. Setup installs ONNX Runtime and OpenCV; optional --efficient explicitly downloads the verified EfficientSAM weights. No torch or torchvision, no implicit SAM ONNX downloads. Provision pinned SAM packs through local directory import (UI) or --onnx-pack-root containing sam21-tiny-onnx-fp32 and sam21-small-onnx-fp32, each with the three pinned files. The exact manifest SHA must match the registry, not a user-supplied trust value.
macOS: python3.12 scripts/desktop_pilot.py --setup --onnx --efficient
then: python3.12 scripts/desktop_pilot.py --launch --onnx --client-workspace ~/MLF_ONNX_Pilot
Windows: use py -3.12 in place of python3.12. For local pack import during setup add --onnx-pack-root /path/to/packs (quoted path on Windows). Existing setup/launch without --onnx remains unchanged. Do not bypass hash checks or use arbitrary graphs. FFmpeg external prerequisite unchanged. No production release.

Native engineering validation using approved input directory (models/, dataset/, baseline/{tiny,small}/, same-run Linux report and masks):
    python -m scripts.qualify_native_onnx /path/to/input EXACT_SHA native-source.json
    python -m scripts.build_desktop_bundle bundle-evidence --onnx --qualification-input /path/to/input
Run from clean checkout at EXACT_SHA, native Python venv with requirements-onnx, OpenCV and PyInstaller. Both models and 16 predictions per native process; frozen executable invokes the real multiprocessing worker. Requires exact canonical identity and IoU min .98 / median .99 against Linux smoke, not independent references or physical UAT. The ONNX workflow manual input native_model_artifacts_approved is FALSE by default; enable only after documented owner/license/security approval for public repository CI artifacts (including models and public fixture redistribution); no graph upload on ordinary pushes. Native binary archives remain unsigned engineering artifacts; do not call them production installers.


## Standalone pilot recovery (AUD-R4)

Feature freeze: no Data Server or Training Factory development. Current release is
unsigned engineering pilot, not signed installer. Download archives from the
exact-SHA Competitive PRO Actions run, compare inner ZIP SHA256SUMS to report.json,
then extract to a new directory. macOS ARM64 and Windows x86-64 only; do not
disable Gatekeeper/Defender or install untrusted binaries. If OS blocks execution,
use the source-based ONNX profile above. FFmpeg is an explicit external dependency.

Model packs: source exporter recipe is scripts/export_sam21_onnx.py (isolated
PyTorch 2.6.0 / torchvision 0.21.0 CPU, onnx 1.17.0, pinned SAM code/checkpoints).
Follow the exact Linux SAM ONNX workflow for reproducible artifacts. Verify
registry manifest pins before installing local directories. No implicit downloads
or public model redistribution; check licenses and permissions separately.
Torch is never required in the annotation runtime. GrabCut can run without weights
with OpenCV installed.

Workspace scale and real process crash evidence (new disposable path, install
psutil==7.0.0 in engineering environment):
    python -m scripts.qualify_workspace_scale qualification-scale --counts 100 1000 10000
Measures actual imports, revisions, listing, lookup, backup and a killed child
with an open SQL transaction. Small synthetic images; not a multi-GB workload.

Run actual Qt engineering shift and soak with a previously verified installed
model pack (set MLF_ONNX_ONLY=1 and MLF_MODELS explicitly):
    python -m scripts.qualify_professional_workspace qualification-shift --assets 20 --cycles 100 --duration-seconds 28800 --interval-seconds 10 --model sam21-tiny-onnx-fp32
    python -m scripts.qualify_professional_workspace qualification-soak --assets 20 --cycles 100 --duration-seconds 86400 --interval-seconds 10 --model sam21-tiny-onnx-fp32
Run locally on dedicated machine, use fresh evidence dirs; no real data.
A completed process, exact SHA, elapsed duration, saved/reopened fingerprints,
memory samples and zero errors are required. Offscreen != physical UAT. These
commands do not certify 8h/24h until actually run to completion.

Clean-machine acceptance: on fresh OS account/machine, verify archive, unpack,
open MOCK, install verified models, test actual AI without network, import
supported photo/video (FFmpeg available), save, QC, submit MOCK, restore backup
in separate path. Capture exact OS/architecture, SHA, duration, errors, model
manifest hashes, screenshots and outcome; no secrets/private media in Git.

### R4C local model pack and distribution checks

The Client Shell opens the inspector collapsed in Normal Mode; use the
Инспектор button to open it. F11 hides both sides. Full operation status is
available in the status label tooltip. The exact visual thresholds remain 60/90.

To test a provisioned registry-pinned local model pack without modifying the
operator model directory, use a new disposable output path:
    python -m scripts.qualify_model_pack sam21-tiny-onnx-fp32 /path/to/tiny-pack qualification-pack-tiny
The test deliberately corrupts a disposable installed copy, verifies rejection,
then restores that copy, removes and reinstalls. It never uploads model bytes.

PyInstaller uses a dedicated writable cache inside the new build output. The
native build smoke now also launches the extracted ZIP in a directory with
spaces. This is same-runner startup, not a clean physical machine. For actual
frozen AI provide the previously approved qualification-input tree.

Supply chain workflow inventories installed Python build dependencies in
CycloneDX JSON and runs pip-audit against that environment. It excludes
unbundled models, FFmpeg, non-Python native libraries and optional OIDC
dependencies. License metadata is not legal clearance, and a clean audit is not
a complete security assessment. Meta SAM2 code/checkpoints are Apache-2.0
(https://github.com/facebookresearch/sam2); separately review redistributed
derived graphs, notices, fixtures, and Qt LGPL/commercial distribution duties.
No public model redistribution enabled.


### Standard MOCK category profile

New Client Shell workspace roots automatically seed both project taxonomies with mlH915 H9_333_V1; no environment flag is needed. A pre-existing authority database or scoped workspace is reopened without recoding. To see the new default while preserving old annotations, launch with a new --client-workspace path. MLF_MLH915_MOCK=1 remains an explicit compatibility opt-in; MLF_NUMERIC_MOCK=1 and MLF_LEGACY_MOCK=1 are diagnostic historic modes, mutually exclusive. The explicit legacy flag requires a fresh root. Unset diagnostic flags for normal startup. Existing projects, category counts and algorithms are unchanged. LIVE remains unavailable.


### Compact icon controls

The navigation and editing rails use local vector icons (44 px navigation, 34 px tools; 28 px Focus Mode). Hover for the original action label and keyboard shortcut. Checked buttons show the actual selected page/tool, disabled controls remain disabled. Save/undo/redo/import and other compact actions use accessible icon buttons. AI acceptance, local approval, SARA, export/send and other workflow decisions retain explicit text. Both themes supported; no remote icon/font assets. Physical visual UAT still required.
