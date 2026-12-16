# Medical / Scientific IMAGE_2D readiness audit — IA R0.5

Date: 2026-12-16. Baseline: e345ec65766cbedb480fbf018e941164370c9549. Status: SYNTHETIC STORAGE DESIGN QUALIFICATION EXTENDED / ACTUAL MATRIX OPEN / MEDICAL IMPLEMENTATION HOLD.

## Evidence and scope

Owner request to improve transition readiness; preserve [Product Direction v1.3](../specs/annotation-studio-universal2d-product-direction-v1.3.md), [Medical v1.2](../specs/annotation-studio-universal2d-medical-v1.2.md), [IA R0.4](universal2d-medical-implementation-admission-r0.4.md), [Storage R1.3](../specs/universal2d-storage-architecture-r1-r12.md). No new runtime decoder, dependencies in product, database schema, medical model, LIVE contract, new profile or clinical admission. Synthetic-only design evidence, not a waiver of TR.R0/MED.R1. Same existing probe and workflow extended.

- At baseline CI status observation: repository hygiene, SARA real photo, Multi-model R4 actual CPU/Qt, external training smoke, SAM2.1 actual CPU and active ONNX assisted workflow success; competitive native bundle and classical CPU queued. These are workflow observations, not complete release seal. Prior active ONNX technical 162/162, autonomous quality FAIL, human OPEN (2fde222); no cross-SHA transfer.
- [macOS smoke report](../reviews/storage-final-smoke-rq-macos.md) tested e6dfca3: 32 streaming + 2 workspace tests pass, imports/review/backup blocked by 91.93% disk pressure. No native GUI observation. Guard unchanged.
- BLOB-authoritative workspace persists. ST.R3/R4/architecture closure and ST.R5+ migration/recovery remain unadmitted. Data Factory foundation H2/PG and JPA gates open/locked; no medical LIVE claim.

## Transition blockers

| ID | Static finding / open gate | Required action |
|---|---|---|
| MED-A01 | images.py accepts JPEG/PNG and builds canonical RGB/RGBA PNG using Pillow, EXIF and ICC; not a native quantitative representation | Preserve historical exact bytes; TR.R1 legacy adapter, explicit native admission; do not send future native data to legacy PNG decoder |
| MED-A02 | Existing IA.03 memory-only probe and small Storage R3 arrays do not prove large native CAS parity | Extended isolated probe below |
| MED-A03 | Candidate native manifest field groups and normalized decimals lack approved exact grammar/cross-language oracle | IA.04 independent schema and semantic validator review before code, bind source, selection, sample dtype/grid/calibration/units |
| MED-A04 | Legacy consumers, archive/export and SARA depend on PNG and source BLOB | Complete existing ST.R1 semantic inventory; map TR.R1–R6 per consumer before schema change |
| MED-A05 | Source/group authority, immutable patient/specimen grouping, external prepared plane provenance and privacy not qualified | Authority-owned group and permitted source contract; no PHI in normal store/logs/evidence; synthetic or verified deidentified only |
| MED-A06 | CAS Primary, atomic business commit and backup/restore not admitted | Close storage gates; one migration plan shared by MED/TR; no second BLOB migration |
| MED-A07 | Six-profile recipe export and actual independent native consumer not admitted | Versioned native exchange; exact historical v2/v3.0/v3.1 + dual-file preservation; independent mask/tensor/SEG consumer |
| MED-A08 | Independent human and domain reference, physical UAT, release gates OPEN | Current assisted 100-material pilot and physical UAT; future independent domain-specific reference and qualified reviewer; no diagnostic claims |

## IA.03+ executable native CAS proof

Existing qualify_native_npy.py: preserve 3 positives, 24 malformed negatives and the 4096x4096 uint16 memory proof. New optional --storage-probe uses actual existing ContentStore.put_stream/verify/copy_verified with 12 deterministic scalar NPY 1.0 cases: 512,1024,2048,4096 square x |u1/<u2/<i2. Verify independent SHA, exact encoded bytes, dtype/shape/value equality, seven independent struct sample checks and duplicate inode/mtime preservation. Three additional negative checks distinguish opaque storage from format admission and reject corrupt CAS copy and duplicate. No real patients or domain inference. Max tested scalar payload 32 MiB (4096² x 2); provisional 64 MiB ceiling not itself attained under these shape/dtype limits. Not RSS/throughput qualification, not native decoder production code.

Target Python 3.12 / NumPy 1.26.4 / existing filelock pin, Linux/macOS/Windows. Existing medical workflow adds aggregate verification of exact SHA, three distinct OS, full case identities/counts, no missing negatives, identical native encoding digests and original probe results across OS. Target 36 storage positive executions and 9 storage negative executions, plus existing 3x(3 positive +24 negative +1 large) memory probe cases. These are planned until actual CI artifacts. Local git clone unavailable (DNS); local environment Python 3.13.5/NumPy 2.3.5 not target. No actual matrix PASS at authoring.

## Gate decision

IA.03 storage proof extended, exact-SHA CI OPEN. IA.04/05 candidate, IA.06 independent review OPEN, IA.07 owner architecture admission OPEN. TR.R1 and real TIFF/DICOM/SEG implementation HOLD. Next: finish existing storage and assisted baseline admission, inspect cross-platform evidence, agree minimal native manifest + consumer transition (one canonical master, derived display/AI, group authority/privacy, explicit encoding dispatch), independently review. Only then admit TR.R1–R7 and bounded MED.R3–R10. Keep LiteMedSAM research-only, MED.R11 heavy formats deferred; no 3D or clinical support.
