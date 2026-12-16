# Native AI UI Recovery RQ2 — Qualification Status

**Status: OPEN — packaged macOS actual AI inference has not been admitted.**

This report records the resumed qualification on exact repository revision
`f38193f9baae4fc96f6200bedb9920c135a77f2b` (`main`). The worktree remained clean;
no product code, pinned model hash, or model artifact was changed. Results from
other revisions are not used as evidence here.

## Exact-SHA CI

All nine latest GitHub Actions workflows below completed successfully on the
exact SHA above:

| Workflow | Result |
| --- | --- |
| [Desktop Mock tests](https://github.com/alimbetov/ml-factory-annotation-studio/actions/runs/49750696238) | Success, 32m25s |
| [Universal2D active ONNX assisted qualification](https://github.com/alimbetov/ml-factory-annotation-studio/actions/runs/49750696298) | Success, 7m31s |
| [SAM 2.1 actual CPU smoke](https://github.com/alimbetov/ml-factory-annotation-studio/actions/runs/49750696351) | Success, 4m03s |
| [Segmentation R4 classical CPU](https://github.com/alimbetov/ml-factory-annotation-studio/actions/runs/49750696565) | Success, 1m22s |
| [Multi-model R4 actual CPU and Qt](https://github.com/alimbetov/ml-factory-annotation-studio/actions/runs/49750696286) | Success, 2m16s |
| [Competitive PRO external consumer and native bundle](https://github.com/alimbetov/ml-factory-annotation-studio/actions/runs/49750696290) | Success, 2m35s |
| [SARA real photo qualification](https://github.com/alimbetov/ml-factory-annotation-studio/actions/runs/49750696425) | Success, 1m51s |
| [Repository hygiene](https://github.com/alimbetov/ml-factory-annotation-studio/actions/runs/49750696326) | Success, 8s |
| [ML expert external training smoke](https://github.com/alimbetov/ml-factory-annotation-studio/actions/runs/49750696397) | Success, 2m27s |

The CI runs report head SHA `f38193f9baae4fc96f6200bedb9920c135a77f2b`.

## Active portfolio evidence

The local evidence artifacts are under `../qualification/gui-main/` (outside
the repository and not published):

| Engine | Native Cocoa Qt evidence on this SHA | Result |
| --- | --- | --- |
| EfficientSAM FP32 | `ai-e2e-efficientsam-fp32-retry/report.json` | 15/15 PASS; real ONNX inference |
| SAM 2.1 Tiny ONNX FP32 | `native-e2e/tiny/report.json` | 15/15 PASS; pinned manifest `cff8c857f57de80d735454ee76a1c667d53d7a78b3ff81e3b717e1e1b4a1a7bd` |
| SAM 2.1 Small ONNX FP32 | `native-e2e/small/report.json` | 15/15 PASS; pinned manifest `64f2f669267e6f60c8be0879eba0f30f87d7583b13fbd8ba499185e333862302` |
| GrabCut CPU | `grabcut-native/report.json` | Native Qt PASS for the supported smart-click/box flow |

Tiny and Small report mean proposal/refinement latencies of approximately
6.34s/1.71s and 6.56s/1.67s respectively for their recorded measured stages.
These are CPU smoke measurements, not general latency guarantees or golden
accuracy claims. The paired public-fixture SAM reports show parity on their
matched positive masks; Tiny also has a recorded safe refusal for one
`coffee.png` box-plus-point case, so the positive-mask qualification remains
incomplete for that baseline.

Cross-model report `cross-model-native-r5/report.json` passes the native Qt
sequence EfficientSAM → Tiny → Small with ROI → GrabCut → EfficientSAM, then
changes image and exercises Tiny, ROI, and stale-result rejection. It records
accepted annotation preservation and no stale result application.

The public fixtures and pinned model packs were provisioned locally. No model
weights were added to Git or uploaded. Model export and parity evidence match
the pinned registry manifests; production Desktop Runtime remains Torch-free.

## Packaged macOS Desktop

An unsigned arm64 ONNX-only one-directory application was built and archived:

- Artifact: `../qualification/gui-main/native-bundle-r2/MLFactoryStudioONNX-macOS.zip`
- SHA-256: `c7d2828cc99cb141bd2d599b93ef0557b496190997ff3af0c246780c468bfb1f`
- Archive size: 113,871,910 bytes; expanded bundle: 304,882,933 bytes.
- Frozen and extracted startup smoke: PASS; ONNX CPU provider present; Torch
  and TorchVision absent; no model weights bundled.
- Native inference qualification: **NOT PASS** (`nativeInferenceQualified=false`).

I launched this built `.app` as a native Cocoa process, logged into the local
MOCK workspace, and observed the shell and navigation. The editor opened the
synthetic demo material in `UNLABELED` state, which correctly disables AI
annotation until the project taxonomy is bound to that material. Attempts to
classify the demo record in the packaged UI did not establish a persisted
classified material state; the UI continued to show `UNLABELED`. Thus packaged
photo import, SAM inference, mask acceptance, save/reopen, export, restart, and
actual model switching remain unverified. Startup smoke is not counted as
actual inference.

The repository's frozen native qualification gate additionally requires 16
positive Tiny/Small worker predictions against same-SHA Linux baseline masks.
The available Tiny baseline is `positiveMaskQualification=INCOMPLETE` because
of the safe refusal above. I did not weaken this gate or substitute mock
inference. Packaged runtime inference therefore remains an admission blocker.

## Extended regression

Full command:

```text
./.venv-pilot-onnx/bin/python -m pytest tests/desktop -vv -s --durations=20
```

The suite collected 972 cases and completed in 593.46s: 961 passed, 9 skipped,
2 failed. The slowest cases were SARA Qt seal at 48.70s, SARA Qt seal at 48.69s,
local video workflow at 33.99s, and SARA Qt seal at 33.27s. This confirms that
the earlier three-minute timeout was a duration threshold, not evidence of a
hang. No test was disabled or coverage reduced.

Both initial failures were sandbox socket restrictions (`PermissionError:
[Errno 1] Operation not permitted`) in `test_connection_r3c_login.py`. With
approval to rerun outside the sandbox, the entire file passed: 4/4 in 0.40s.
The failures are environmental and are not reproduced with loopback permitted.

## Defect registry and admission

| Item | Finding | Status |
| --- | --- | --- |
| Source Native Cocoa Qt model flows | Tiny, Small, EfficientSAM, GrabCut, and cross-model source Qt evidence passes on exact SHA | PASS |
| SAM Tiny safe refusal | One public fixture prompt yields a safe rejection; positive mask qualification is incomplete | OPEN; gate retained |
| Packaged editor AI flow | `.app` starts, but demo asset remains `UNLABELED`; no packaged GUI inference observed | OPEN |
| Packaged import / save / export / restart | Not completed in this pass | OPEN |
| Regression test suite | 961 passed, 9 skipped; two sandbox-only loopback failures pass on permitted rerun | PASS with environment note |

No reproducible product-code defect was isolated, so no source fix, commit, or
push was made. The exact-SHA CI is green. Do **not** set
`ACTIVE_AI_PORTFOLIO_NATIVE_MACOS_QUALIFIED`: the packaged AI GUI admission
criterion remains open.

Screenshots and the detailed machine-readable outputs remain in
`../qualification/gui-main/`, including `screenshots/`, `native-e2e/`,
`cross-model-native-r5/`, `grabcut-native/`, and `native-bundle-r2/`.

## RQ3 continuation — packaged user journey (2026-12-16)

Exact checkout remained `f38193f9baae4fc96f6200bedb9920c135a77f2b` on `main`.
Host: macOS 15.6 (24G84), arm64. No product source, model pack, or pinned
hash was changed. The packaged app was launched as `MLFactoryStudioONNX`.

### Reproduced lifecycle and UI gating

Using only the MOCK UI, I logged in as Team Lead, imported the public
`scikit-image` `coffee.png` fixture, marked it READY, assigned it to
`annotator-a`, then signed in as that annotator, fetched the assignment, and
claimed it. In the editor I fetched and verified the MOCK project taxonomy and
bound the material to it. The material remained `UNLABELED` at annotation
revision 0, as expected before saving its first accepted annotation. Its source
SHA-256 was
`cc02f8ca188b167c775a7101b5d767d1e71792cf762c33d6fa15a4599b5a8de7`.

The exact source distinguishes taxonomy binding from the `UNLABELED` display
state. `ClientWindow.update_state()` sets `canvas.edit_block_reason` only when
`studio.material_binding(asset_id) is None`; with a binding, that particular
block is empty. `StudioWindow.update_state()` separately enables the AI run
button only when an asset is active, the editor is idle and clean, a category
is selected, the AI box is complete, and `ai_prompt_ready()` is true. Thus the
AI action being disabled before a prompt is entered is expected. The
`UNLABELED` label alone is not the disabling condition. These checks are in
`desktop/client_shell.py` (`ClientWindow.update_state`) and
`desktop/app.py` (`StudioWindow.update_state` / `ai_prompt_ready`).

In the packaged UI, the BOUND coffee asset and category/model selectors were
visible, and the prompt controls were available; with no prompt yet, the AI
run and accept controls were disabled. Attempts to continue the canvas actions
did not yield a stable prompt or an AI proposal ID. A “Выберите объект” dialog
appeared during an editor action, but it was not tied to a verified AI runtime
call, so it is not treated as an inference result or a confirmed product
defect. The packaged GUI inference, mask acceptance, manual correction,
save/reopen, and assigned review lifecycle remain OPEN. No screenshot or
runtime trace with a proposal ID was persisted as an evidence artifact in this
pass.

### Skip inventory follow-up

The earlier 961-passed/9-skipped full-suite run did not retain per-test skip
reasons in `pytest.log`; the log file contains no test summary. I reran the
skip-bearing candidate modules on this same SHA with `pytest -q -rs`: 75 passed,
3 skipped. The three reproduced skips are:

| Test ID | Reason | Environment / platform | Required? | Impact |
| --- | --- | --- | --- | --- |
| `tests/desktop/test_connection_r3_tls.py::test_real_https_contract_and_trust` | Linux OpenSSL loopback qualification | Linux-only; macOS arm64 does not exercise this Linux OpenSSL fixture | Required on Linux CI; N/A on this host | No macOS packaged GUI impact; covered by exact-SHA CI workflow evidence |
| `tests/desktop/test_connection_r3d_reference_oidc.py::test_reference_oidc_code_refresh_and_local_logout` | Linux OpenSSL reference TLS fixture | Linux-only; macOS arm64 does not exercise this fixture | Required on Linux CI; N/A on this host | No macOS packaged GUI impact; covered by exact-SHA CI workflow evidence |
| `tests/desktop/test_smart_contour_native.py::test_actual_runtime_smart_contour` | Explicit actual model matrix only (`MLF_SC_ACTUAL_MODEL` unset) | Opt-in real-model environment variable not set | Optional in this general suite; model matrix is separately qualified | Does not prove packaged GUI inference; that remains OPEN |

Six skips from the earlier full-suite count cannot be mapped to exact test IDs
from the preserved evidence, and the targeted rerun did not reproduce them.
Potential conditional skips in video, link, and storage tests were not
observed in this rerun. Those six historical entries are therefore recorded
as **OPEN / unclassified**, rather than inventing IDs or calling them N/A.

### RQ3 admission

This pass confirms the expected taxonomy-binding and prompt-readiness gates,
but it did not complete actual packaged GUI inference. It also did not execute
the four-engine packaged runtime-switching sequence, save/reopen, independent
reviewer REWORK/APPROVED, or export/COCO consumer journey. There is no
reproducible code defect to fix based on the current evidence, so no source
change or commit was made. The native admission remains **OPEN**; do not label
this SHA `ACTIVE_AI_PORTFOLIO_NATIVE_MACOS_QUALIFIED`.
