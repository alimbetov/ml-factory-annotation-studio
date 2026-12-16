# Packaged AI UI Recovery RQ4 — Qualification

**First actual mask gate: PASS. Overall native portfolio admission: OPEN.**

## Exact revision and package

- Repository branch: `main`
- Repository HEAD throughout this qualification: `f38193f9baae4fc96f6200bedb9920c135a77f2b`
- Worktree contained no product-code changes.
- macOS 15.6 (24G84), Apple arm64.
- Existing ONNX-only app: `../qualification/gui-main/native-bundle-r2/dist/MLFactoryStudioONNX.app`
- Frozen executable: `../qualification/gui-main/native-bundle-r2/dist/MLFactoryStudioONNX.app/Contents/MacOS/MLFactoryStudioONNX` (`sys.frozen=true` per frozen package smoke; arm64).
- ONNX Runtime `CPUExecutionProvider` is present per package smoke report; Torch is absent.
- Package report SHA: `f38193f9baae4fc96f6200bedb9920c135a77f2b`
- Package archive SHA-256: `c7d2828cc99cb141bd2d599b93ef0557b496190997ff3af0c246780c468bfb1f`
- Package report confirms `frozen=true`, ONNX CPU provider available, Torch absent, no model weights bundled, and `nativeInferenceQualified=false` before this GUI run.

## Root cause and model provisioning

The Finder-style packaged launch had `HOME=/Users/ruslanalimbetov`, no `MLF_MODELS`, and no `MLF_ONNX_ONLY`. The resolver therefore looked in `/Users/ruslanalimbetov/MLF_Models`. EfficientSAM was initially only in the qualification model directory, so the model inspector correctly showed “веса отсутствуют.” This is **MODEL_PROVISIONING / ENVIRONMENT_CONFIGURATION**, not evidence of a frozen-worker or UI-state defect.

I used the app's **Import local weights** flow to install the approved local pinned artifact to the default model directory. Both files have SHA-256 `4eb496e0a7259d435b49b66faf1754aa45a5c382a34558ddda9a8c6fe5915d77`. The UI then displayed `SHA-256 OK: image_segmentation_efficientsam_ti_2025april.onnx`. No weights were added to the app bundle or Git.

The first actual inference was made in the same packaged app with explicit `MLF_MODELS=/Users/ruslanalimbetov/Documents/imano/qualification/gui-main/models` and `MLF_ONNX_ONLY=1`. The worker started as a frozen child process. A subsequent ordinary launch had no model environment override; after import, the default-path artifact was present and verified. The ordinary-launch path was not used for another inference after import, so D is provisioned but its post-import inference is not separately claimed.

## Category and prompt readiness

- MOCK `coffee.png` was bound to the `plants` project taxonomy. Taxonomy SHA-256: `13df324575f901096ace5ffe5ff12cefedfcbe3581973750121ad81f1e6ddf79`.
- The selected instance category was `PL-HEALTHY` / `002001000` (“Здоровая ткань”); the taxonomy also contains the active, assignable instance category `PL-DAMAGE` / `002002000`.
- Imported canonical image: 600×400, SHA-256 `bc7c679e93a04b35aef5c5d644f0293d6aac8df7ccbba06f1d5bdddc0285050b`. Original fixture SHA-256: `cc02f8ca188b167c775a7101b5d767d1e71792cf762c33d6fa15a4599b5a8de7`.
- EfficientSAM FP32 selected. Positive point entered through Canvas at approximately `(287.94, 115.60)`, corresponding to `(0.48 × 600, 0.29 × 400)`. ROI and Smart Click were off. AI Run became enabled after the prompt; the proposal came through the GUI action, not a direct worker invocation.

## First actual packaged mask

The packaged GUI displayed a real EfficientSAM proposal with score `0.6177518963813782` (UI rounded to `0.618`) and a visible overlay. The worker job was `814590d9-5766-43b9-a5e1-919fcfc84d73`, state `SUCCEEDED`, elapsed `1.694 s`. The frozen worker PID observed during the run was `58731` (resource tracker PID `58730`). The accepted proposal ID is `ee892a8c-9fbb-4955-b782-8d22291de809`.

The local acceptance record confirms engine `efficientsam-fp32`, model fingerprint equal to the pinned SHA above, `humanAccepted=true`, input revision 0, and accepted revision 1. The saved annotation is `DRAFT`, one `MASK` object, 600×400, non-empty RLE (407 foreground pixels). The app switched to another asset and reopened `coffee.png`; the UI still showed `ANNOTATED · revision 1 · точная маска COCO RLE` with the overlay. Screenshot evidence: [first packaged mask reopened](rq4-evidence/first-packaged-mask-reopen.png), SHA-256 `43efb346e70293a664177dcc82ef0862a69afa74c010cf627f912d1a89700aa5`.

This closes `PACKAGED_FIRST_ACTUAL_AI_MASK_PASS`. It establishes runtime and persistence, not independent mask-quality/IoU qualification. A later exploratory click on the unclassified demo asset produced the expected “Выберите объект” safe refusal; no taxonomy or category was bypassed.

## Differential and scope status

| Scenario | Result |
| --- | --- |
| A. Source `StudioWindow` + EfficientSAM | Same-SHA native Qt evidence in `../qualification/gui-main/ai-e2e-efficientsam-fp32-retry/report.json`: 15/15 PASS. |
| B. Source `ClientWindow` + EfficientSAM | Not rerun in this increment. |
| C. Packaged app + explicit `MLF_MODELS` | Actual GUI inference, manual accept, saved draft, and reopen PASS. |
| D. Ordinary packaged launch | Reproduced missing default-path model before import; local Model Manager import then showed pinned SHA OK. Post-import inference not separately repeated. |

The first observed divergence was model provisioning at the ordinary packaged launch. No product-code defect was reproduced, so no source change, regression test, commit, or push was warranted.

## Remaining qualification

- Packaged actual inference after default-path import, B source ClientWindow comparison, and SAM Tiny / Small / GrabCut packaged GUI runs remain open.
- A packaged UI switch to SAM Tiny succeeded and displayed the model as available (256 prompt slots), but a new prompt on the already accepted exact-RLE coffee annotation was safely rejected as protected from vertex edits. This is not counted as Tiny inference.
- Cross-model switching after the packaged mask, manual correction, MOCK submission/review cycle, and export integrity remain open.
- Native inference manifest remains `false`. I ran `scripts/qualify_native_onnx.py` against the same-SHA ONNX evidence root; the runner stopped at its explicit precondition because Tiny `positiveMaskQualification=INCOMPLETE` after a safe refusal. Evidence: [native runner result](rq4-evidence/native-rq4-corrected.json). No manifest flag was changed.
- The full command `./.venv-pilot-onnx/bin/python -m pytest tests/desktop -ra --durations=30 --junitxml=qualification/desktop-rq4.xml` completed in 577.65s: **961 passed, 9 skipped, 2 failed**. Both failures were OAuth loopback tests blocked by sandbox `PermissionError: [Errno 1] Operation not permitted` during localhost bind. Rerunning the entire affected file with loopback permitted passed **4/4** in 0.38s. Combined qualification result: **963 passed, 9 skipped, 0 reproduced failures**. Full output: [test log](rq4-evidence/desktop-rq4.log); [JUnit report](rq4-evidence/desktop-rq4.xml).

### Skip inventory

| Tests | Recorded skip reason | Qualification impact |
| --- | --- | --- |
| 3 in `test_connection_actual_faults.py` (lines 159, 167, 178) and 2 at line 197 | Optional OIDC crypto extra not installed; targeted connection CI installs it | Not exercised in this local environment. |
| `test_connection_r3_tls.py` | Linux OpenSSL loopback qualification | N/A on this macOS host; retained for Linux CI. |
| `test_connection_r3b_oidc.py` | `jwt` extra not installed | Not exercised in this local environment. |
| `test_connection_r3d_reference_oidc.py` | Linux OpenSSL reference TLS fixture | N/A on this macOS host; retained for Linux CI. |
| `test_smart_contour_native.py` | Explicit actual model matrix only | Optional model-specific matrix not enabled in this run. |

- Worker trace is corroborated by the frozen app child PID, successful `SAM CPU` job record, acceptance provenance, and saved RLE. The app-side job record does not retain child exit code, captured stderr/traceback, worker startup log, or a stale-result reason; those fields are not claimed as measured.
- Feature Freeze and Assisted Only remain active.
