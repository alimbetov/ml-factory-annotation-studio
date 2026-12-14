# Desktop v1.0 — Release Acceptance

Scope: LOCAL files within MOCK Client Shell, SARA, manual/AI-assisted annotation, video, local/MOCK export, backup/restore and portable desktop. No LIVE server, no automatic diagnostic acceptance, no scientific training admission.

## Immutable engineering evidence (runtime candidate aa9f2cbca2ed4f05f4d69c89daf5f008e2fa5f88)

Snapshot at documentation authoring, not an assertion of current status. Open the runs and inspect jobs/artifacts. Five successful workflows and Desktop in progress at authoring. Mandatory defect regression and four-origin service passed on all three OS; full regression not yet completed at that observation.

| Workflow | Evidence |
|---|---|
| Repository hygiene | [49265496899](https://github.com/alimbetov/ml-factory-annotation-studio/actions/runs/49265496899) |
| Classical CPU | [49265497084](https://github.com/alimbetov/ml-factory-annotation-studio/actions/runs/49265497084) |
| SARA real photo | [49265496942](https://github.com/alimbetov/ml-factory-annotation-studio/actions/runs/49265496942) |
| Desktop regression | [49265496856](https://github.com/alimbetov/ml-factory-annotation-studio/actions/runs/49265496856) |
| Actual training | [49265497039](https://github.com/alimbetov/ml-factory-annotation-studio/actions/runs/49265497039) |
| Native bundle | [49265497032](https://github.com/alimbetov/ml-factory-annotation-studio/actions/runs/49265497032) |

Portable artifacts for this runtime SHA: [Windows](https://github.com/alimbetov/ml-factory-annotation-studio/actions/runs/49265497032/artifacts/16739338240), [macOS](https://github.com/alimbetov/ml-factory-annotation-studio/actions/runs/49265497032/artifacts/16738289993), [Ubuntu 24.04](https://github.com/alimbetov/ml-factory-annotation-studio/actions/runs/49265497032/artifacts/16739398201). CI artifacts expire; use run status and checksum. No production release from this document.

## Acceptance gates

- FINAL.1–4: RLE regression, immutable generation dedup, restore evidence completeness, local provenance parity. Mandatory tests pass on candidate; full-suite qualification required.
- FINAL.5: no known open P0/P1 in agreed scope, verified after full regression and physical pilot. Do not claim absence of all possible bugs.
- FINAL.6: all mandatory CI on exact release SHA GREEN; inspect visual criteria and any skips, separate actual training smoke. Evidence for aa9f2cb must not be relabelled for documentation commit.
- FINAL.7: native portable packages and extracted startup on target OS; signed MSI/DMG/DEB outside delivered candidate. Verify architecture and SHA.
- FINAL.8: physical UAT and seven-day practical pilot; no invented evidence.
- FINAL.9: owner release decision, immutable release reference and distribution scope only after admission. main integration is not a release tag or production authorization.

## Physical UAT form

Copy per target OS and operator. All entries start OPEN; document actual failures, skipped operations and evidence. Record runtime SHA, package hash, OS/version/architecture, RAM, disk, model hashes, operator/date, workspace path (redacted). Do not put private data into public artifacts.

| Scenario | Status | Evidence / comment |
|---|---|---|
| Download/checksum/extract/start | OPEN | |
| Local photo → ROI → annotation → COCO | OPEN | |
| Local video → frame → ROI → annotation | OPEN | |
| MOCK server photo and video flows | OPEN | |
| Taxonomy, manual polygon and MASK edit | OPEN | |
| Actual local AI proposal and correction | OPEN | |
| SARA fixed dimensions and full coverage | OPEN | |
| Substantial edit reason, duplicate reject | OPEN | |
| MOCK base and child submission / review | OPEN | |
| COCO metadata/provenance and consumer | OPEN | |
| Backup / restore into new workspace | OPEN | |
| Restart and error recovery | OPEN | |
| Physical UI, themes, shortcuts, display | OPEN | |
| Seven-day practical use without P0/P1 | OPEN | |

See [final admission](../audits/desktop-v1-final-admission.md), [local pilot](../runbooks/local-pilot-final.md) and [physical workspace UAT](../runbooks/professional-workspace-uat.md). Real AI quality, license/distribution of model weights, scientific dataset and LIVE integration remain explicitly separate.

## UI-FINAL R1–R7 (additional release gate)
Account/logout, active project save/discard/cancel, state-dependent Outbox and history actions require current SHA regression. Main screen capture gate covers 9 workspace pages and 5 existing dialogs, 1280x800 and 1440x900, dark/light, DPR1/2 (112 observations per OS; 336 total). This supplements 96 editor-focused observations; neither proves physical usability, non-clipped text inside every control, all populated states or modal workflows. Inspect actual PNGs and physical UAT. Add physical checks: logout/relogin different account; project A→B→A draft parity; save/discard/cancel, unavailable/locked target; frozen operation state buttons; history selection and details; domain persistence, offline/TLS messages. LIVE remains HOLD; no new functionality beyond UI polish. No release until current mandatory CI and physical pilot complete.
