# Video native R1–R7 qualification

**Result: PARTIAL PASS / native video AI qualification remains OPEN.**

This report records an actual GUI run using the exact-source frozen macOS bundle built from commit `96158aea08ae1eded96d4b60534834a0d07b2061` on `main`. Startup smoke is recorded separately from the actual GUI import result. Model weights and test videos remain local and are not committed.

## Artifacts and source identity

- Source fix commit: [`96158aea08ae1eded96d4b60534834a0d07b2061`](https://github.com/alimbetov/ml-factory-annotation-studio/commit/96158aea08ae1eded96d4b60534834a0d07b2061), `Fix import for videos with implicit square pixels`.
- Native bundle: `native-bundle-r5`, built from the clean exact commit above; startup smoke passed. `nativeInferenceQualified` was false in the build report because model weights and ffmpeg are not bundled.
- macOS app ZIP SHA-256: `5ce65b7ae520a64066da6edf7f65b50bdbfe1d3993a029e44f884830534be64e`.
- The app itself was opened and exercised. The video files and model packs were not added to Git or embedded in the app.

## Actual packaged GUI results

### Local fixture import

- Input: `coffee-video-smoke.mp4`, 589,978 bytes, SHA-256 `c50fa5565482b0cdd6333709b0b9af950022dd5bbc0dfbb8951eed5e201ba031`.
- Input properties checked: H.264, 600×400, 25 fps, 150 frames, 6 seconds; the source has no explicit sample-aspect-ratio field. The importer now treats absent/N/A SAR as square pixels while continuing to reject an explicitly non-square SAR.
- The exact r5 packaged GUI imported the video successfully at a one-second interval and displayed six extracted image assets. UI navigation showed the first frame at 0.000 s and final selected frame at 5.000 s.
- Read-only inspection of the app's local MOCK SQLite database confirmed six rows with decoded indices `0, 25, 50, 75, 100, 125`, source PTS `0, 12800, 25600, 38400, 51200, 64000` at time base `1/12800`, and verified relative timestamps `0–5,000,000 µs`. All frame dimensions are 600×400 and each stored frame SHA matches its metadata SHA.
- This validates import, extraction, timestamps, and frame navigation in the packaged GUI. It does not validate video playback or a continuous timeline; the editor exposes extracted-frame selection.

### Lease-backed MOCK source import

- In MOCK account `annotator-b`, selected assigned job `plants-task-3` for `demo-video.mp4` (1,099 bytes; SHA-256 `e6acc21a96a6796e0f5ccf8ebd173432b6d83b9177b7bd0593f47c63666f164c`), acquired the job lease, and downloaded through the app's MOCK flow.
- Job `plants-video-3 v1` reached `AVAILABLE`, `assets=3`; UI reported `Импортировано/открыто: 3 | Ошибок: 0`. SQLite confirmed three 64×48 frames at 0, 1, and 2 seconds, with verified timestamps and per-frame hashes.
- A prior deliberate negative-path attempt to download without a lease returned the expected `сначала получите активный lease` error. The subsequent lease-backed download succeeded.

## Annotation and AI gates

- The active MOCK project selector contains only `Растения / Demo`. Its pinned classifier describes leaves and plant damage. The coffee video is not compatible with that taxonomy, so all annotation controls remain disabled with `Требуется классификация материала`. No inaccurate class was assigned to the fixture.
- Frozen apps intentionally disable the video AI candidate route: `desktop/video_preview_ui.py` requires `not sys.frozen` and `MLF_VIDEO_DEV=1`. This gate was not bypassed. Packaged positive-point, negative-refinement, box, box-plus-points, AI-mask acceptance, and video-tracking flows therefore remain **NOT RUN**.
- No annotation was saved for the video. This is not a persistence pass. The current result does not qualify packaged video AI or a complete R1–R7 user journey.
- A local SAM 2.1 Tiny Video ONNX graph-loading and encoder preflight ran against earlier base SHA `79acd97ebc3fb8c6d7458be72fd77248ff6951bd`, not this report's exact commit. Its pinned graph/constants and extracted-parameter hashes are preserved in the local qualification artifacts, but this result is not transferred to `96158ae`. In any case, graph loading and encoder smoke are not video tracking, mask parity, or native packaged inference.

## Regression tests and exact-SHA CI

- Targeted tests for the absent/N/A SAR fix: 4 passed, 12 deselected.
- `git diff --check` passed before the source-fix commit.
- Exact-SHA workflow results for `96158aea08ae1eded96d4b60534834a0d07b2061`:
  - [Multi-model R4 actual CPU and Qt](https://github.com/alimbetov/ml-factory-annotation-studio/actions/runs/49777962910): success.
  - [Repository hygiene](https://github.com/alimbetov/ml-factory-annotation-studio/actions/runs/49777962718): success.
  - [Competitive PRO external consumer and native bundle](https://github.com/alimbetov/ml-factory-annotation-studio/actions/runs/49777962796): success.
  - [SAM 2.1 ONNX split export and paired smoke](https://github.com/alimbetov/ml-factory-annotation-studio/actions/runs/49777962859): failed overall. The Small exporter/parity job passed. Tiny stopped at runner provisioning because `packages.microsoft.com` returned HTTP 403 during `apt-get update`; the required Python setup never ran and the qualification steps were skipped. The tiny failure is an external runner package-source failure, not a Tiny parity result.
  - Other exact-SHA runs returned success for work registry, SARA, ML expert smoke, connection contract, segmentation R4, and supply-chain qualification.

## Disposition

The absent-SAR import regression is fixed and the exact packaged macOS GUI successfully imported both a real user fixture and an assigned MOCK video source. Frame extraction and timestamps are verified. The requested complete native AI journey is still open because the only packaged project taxonomy is for plants and frozen video AI is intentionally disabled. No production feature gate, model hash, decoder output, or annotation semantics were changed to make the smoke appear to pass.

To complete the remaining UI journey, qualification needs a project-bound video-compatible classifier/work item and an admitted packaged video-AI capability. The current candidate must remain non-release until independent parity, actual frozen inference, annotation persistence, and its required release gates pass.
