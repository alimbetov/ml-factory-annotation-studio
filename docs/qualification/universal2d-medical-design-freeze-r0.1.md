# MLF-AS-GAZ-UNIVERSAL2D-MEDICAL-DESIGN-FREEZE — MED.R2 preparation R0.1
Date: 2026-12-16. Branch: main. Inspected baseline: 90ee5175ef927d58c0ca7a4781aa46d91c2f0d39.
Status: DESIGN PREPARATION / NOT ARCHITECTURE FROZEN / IMPLEMENTATION HOLD.
Owner requests implementation according to [Final Direction v1.3](../specs/annotation-studio-universal2d-product-direction-v1.3.md), [medical v1.2](../specs/annotation-studio-universal2d-medical-v1.2.md), applicable [v1.1](../specs/annotation-studio-universal2d-medical-v1.1.md) and [ROI supplement](../specs/annotation-studio-universal2d-litemedsam-roi-v1.0.md). This record advances design preparation only while MED.R1/TR.R0 remains OPEN. It does not bypass the approved sequence, authorize runtime changes, declare independent review or change Feature Freeze/Data Factory priority. No scope expansion, heavy formats or visual retrieval.

## DF.01 — observed baseline and blockers
At inspection 14 push workflow runs on the exact baseline: 10 successful, 4 in progress, 0 failed. Running: active ONNX assisted qualification (49742165487), SAM 2.1 actual CPU smoke (49742165573), SAM 2.1 ONNX split export and paired smoke (49742165621), Desktop Mock tests (49742165383). Successful workflows include Work Registry, candidate kernels, supply chain, native bundle/external consumer, connection, SARA, classical, multi-model, hygiene and ML external training smoke. Workflow counts are not job/test counts or final admission.
[Quality governance](universal2d-quality-governance.md) records historical autonomous COCO 216/216 technical completeness with autonomous quality FAIL, and new assisted-only active engineering gate. No threshold waiver or human quality inference. Verify actual mandatory jobs and required-check configuration, native/physical UAT, independent 100-material human pilot and applicable release gates before MED.R1 admission. No physical evidence reviewed in this record; no claim that these gates passed. New documentation SHA requires its own evidence as applicable. Do not run the historical autonomous experiment as a substitute for actual assisted qualification.

## DF.02 — implementation inventory and minimal change map
| Existing area | Verified baseline fact | Required design action |
|---|---|---|
| images.py | PNG/JPEG, 50 MiB encoded, 60M pixels, RGB/RGBA PNG canonical | preserve legacy importer unchanged; explicit native 2D dispatch after admission |
| db.py / service.py | assets source_blob/canonical_blob; canonical required; current import reserves 3x encoded size; separate video source streaming path | retain historical bytes; measure native plane footprint and transactional recovery; no volume duplication |
| content_store.py | hash-addressed bounded read; put accepts bytes | reuse only if measured need; no assumption of streaming put or new store |
| source_local.py / source_preparation.py / cv2d_source_provenance.py | legacy source/lineage contract must remain replayable | inventory all consumers before implementing native lineage; separate prepared derivative evidence |
| standardization.py / sara.py | strict RGB/RGBA PNG and source re-verification | qualify lossless native source crop without changing historical behavior |
| roi_inference.py / service.py | USER_BOX_ROI_1, PNG crop, 12 MP cap; service replays expected ROI | extend existing policy only after TR.R7; no replacement engine |
| cv2d_submission_schema.py | strict v3.0/v3.1 canonical.png, fixed member inventory; MOCK trainingEligible=false | no silent field/member changes; negotiate separate explicit native exchange version |
| export.py | images/{id}.png, streaming BLOB export | retain old writer; qualify native representation and consumer independently |
| source_groups.py | project/source_sha mapping | do not assert patient/specimen leakage protection from file hash alone; reuse authority group semantics after design |
Remaining inventory: complete call-site graph, UI rendering, task evidence, annotation/mask, DB migration/version dispatch, backup/restore, DTO/consumer contracts, security/privacy staging and current test fixtures. No physical classes/tables approved.

## DF.03 — candidate Native Pixel Contract (logical, not API or schema)
One authoritative 2D plane, geometry and annotation revision; representations are not independent editable images.
- SOURCE: admitted immutable bytes, digest, format, decoder/version and source origin. Prepared external planes require authority parent reference and verified lineage, not fake local parent replay.
- STORED_PLANE: lossless native samples; H/W/C, dtype, channel order, frame/page selection, pixel layout, validity/padding semantics, native digest. Candidate deterministic digest binds versioned unambiguous header (shape/dtype/order/selection) and little-endian C-contiguous native sample bytes; preserve original raw bytes and source byte hash independently. No numeric reinterpretation, silent clipping or RGB8 coercion. Exact encoding/hash framing and float/NaN policy still open.
- QUANTITATIVE: explicit transformation/version, physical intensity unit and validity mask where meaningful; no invented units or calibration. DICOM per-frame modality rescale/LUT and pixel padding before applicable display mapping. Preserve stored samples even where display excludes them.
- DISPLAY: derived non-destructive projection, window/level/inversion/channel selection. Does not alter plane identity, annotation geometry or reviewed masks; if model input uses display settings, bind those settings to proposal/cache identity.
- AI_INPUT / TRAINING_PROJECTION: independently pinned preprocessing, spatial transform, input identity, range, channel and normalization; fit data-dependent training preprocessing on TRAIN only; explicit target/ignore and nearest-neighbor mask transforms. AI resize/padding never changes source or SARA.
- MASK: output-local canonical pixel grid, RLE lossless and independent instances. Pixel-edge coordinates [0,W] x [0,H]; center (x+0.5,y+0.5). Calibration only if valid in declared frame/coordinate space; row/column spacing and orientation explicitly mapped, anisotropy supported; else pixel-only. No resampling to repair SEG mismatches.
Versioned plane identity must bind exact source reference, selected plane, decoded samples, geometry and decoder/transform policy, independently of display. Annotation acceptance continues to bind exact revision, policy and authority; changing plane creates a new draft/identity under existing lifecycle, not a mutable revision overwrite. Candidate only; formal byte encoding, physical representation, independent oracle and class reuse require approval.

## DF.04 — storage and resource decision candidates
Retain SQLite and source_blob/canonical_blob historical contract. New bounded native plane representation requires comparison of reuse of existing BLOB layout versus narrowly scoped versioned representation; do not overload existing RGB PNG interpretation. No migration until old-reader behavior, schema/version dispatch, transactional rollback, backup/restore and integrity verified. For rejected/cancelled imports no committed orphan, partial asset or unbounded cache; no parent-volume bytes copied into plane rows. Future heavy sources remain deferred.
Current 50 MiB encoded / 60M pixel legacy and 12 MP ROI caps are not new-format qualification. Proposed synthetic engineering trial envelope for new native paths: up to 50 MiB encoded, 4096 x 4096 bounding dimensions, 16,777,216 pixels, 64 MiB decoded stored sample bytes per plane, 512 MiB incremental worker peak RSS target; one active decode per worker. These numbers are provisional starting measurements, NOT release limits or approved defaults. Channels, dtype, compression, frame counts, temporary disk, total cache, cancellation latency and platform budgets require measured approval. A 4096-square uint16 scalar plane is 32 MiB, RGB uint16 is 96 MiB and exceeds proposed byte cap. Compute checked width*height*channels*itemsize before allocation; include quantitative/display/AI/mask copies, decoder overhead and SQLite/WAL/temp duplication. Do not silently lower precision or accept oversized sources. No claim that compressed header check guarantees decoder bounds; qualify actual resource control and safe cancellation.
Candidate incremental decoder matrix: start synthetic uint8/uint16/int16 scalar arrays; TIFF uncompressed grayscale first then qualified RGB, LZW/Deflate and bounded multipage; DICOM single-frame native little-endian mono before expanding qualified SOP/syntax combinations; binary SEG exact grid; bounded multiframe and OME P1 later. This is sequence, not reduction of agreed P0/P1 scope; final exact combinations and licensed dependencies need approval. Reject all unqualified combinations. No BigTIFF/SVS/NIfTI/NRRD decoder admission. No install or pin of new dependencies here.

## DF.05 — medical exchange design boundary
Keep historical v2/v3.0/v3.1 exact schema/member semantics and two-file dataset delivery. New version must independently validate native plane bytes and manifest, dtype/shape, source/plane identity, transform/units/validity, exact mask and taxonomy code/title, policy/coverage, receipt/revision, group and authority. Manifest representation and filenames, DTO version, authority verification and storage migration remain OPEN. Unknown/partial annotation is not negative; local technical success or DICOM SEG import is not review. Imported SEG remains draft; export only independently approved compatible grid, exact source/frame, separate segments and overlaps, versioned mlH915 mapping. No new LIVE route or Java backend schema implied. Unknown grouping blocks affected leakage/training claims; MOCK trainingEligible=false. Require independent native tensor/target loader and SEG reader, tamper/mismatch rejection, old version regression and prepared derivative authority verification. No new public DTO in this record.

## DF.06 — consolidated acceptance applicability (candidate inventory, not test results)
All 50 historical AT IDs accounted for below, with 7 wholly deferred (AT.14/37–42), 43 retained or narrowed/conditional; not a new pass count. AT.50 remains active for bounded 2D and rejection of excluded inputs. Owner must approve exact subcases at MED.R2.
| IDs | Applicability | Gate |
|---|---|---|
| AT.01 | retained historical raster/video regression | TR.R1/R7 |
| AT.02–03 | TIFF exact 8/16-bit native pixels within admitted matrix | MED.R3 |
| AT.04 | bounded multipage TIFF; BigTIFF deferred | MED.R3 |
| AT.05–06 | admitted DICOM single-frame SOP/syntax; multiframe combinations P1 | MED.R4/R10 |
| AT.07 | bounded multiframe frame/cache isolation P1; single-plane stale identity retained | MED.R4/R10 |
| AT.08 | non-destructive display/window level | MED.R5 |
| AT.09–11 | binary SEG exact grid/source/consumer | MED.R6 |
| AT.12 | taxonomy mapping rejection | MED.R6 |
| AT.13 | bounded OME 2D plane selection, no multi-file/volume | MED.R10 |
| AT.14 | SVS native ROI deferred | DEFERRED |
| AT.15–16 | calibrated measurement and pixel-only fallback | MED.R5 |
| AT.17 | privacy admission adversarial; boundary from first import | MED.R7 |
| AT.18–19 | AI provenance/assisted workflow for admitted models; LiteMedSAM conditional | MED.R8/MAI |
| AT.20 | independent reviewer and authority negatives | TR.R6/MED.R8 |
| AT.21 | native source SARA, approval and split | TR.R5/MED.R9 |
| AT.22–24 | verified patient/specimen/source grouping and deterministic recipe | MED.R9 |
| AT.25 | independent tensor/target consumer, old package replay | TR.R6/MED.R9 |
| AT.26–28 | cancellation, recovery and corrupt/oversized rejection | TR.R7/MED.R12 |
| AT.29 | migration/restore if changed; historical replay always | TR.R4/R7 |
| AT.30–33 | Qt 3 OS and packaged smoke | TR.R7/MED.R12 |
| AT.34–36 | six-profile regression, exact SHA and physical UAT | MED.R12 |
| AT.37–42 | native NIfTI/NRRD/paired volume cases deferred; retained general identity/grouping covered elsewhere | DEFERRED |
| AT.43 | bounded quantitative/geometry/training representation | TR.R2/R3/R6 |
| AT.44 | SEG distinct same-class masks/overlap | MED.R6 |
| AT.45–46 | coverage/ref evidence, independent scientific and assisted benchmark | MED.R8 |
| AT.47–48 | modality IQA/preprocessing, grouping/card/limitations | MED.R8/R9 |
| AT.49 | bounded OME channels retained; SVS scale portion deferred | MED.R10 |
| AT.50 | bounded 2D E2E, excluded heavy source rejection, no 3D; native heavy extraction deferred | MED.R12 |

Transition supplement: independently prove exact native pixel and dtype oracle, deterministic identity framing, source/display separation, negative authority and stale cache, bounded resource failures, exact crop/mask mapping, migration rollback, no whole-parent duplication, independent exchange version dispatch, and historical immutable bytes/replay (do not require regenerated nondeterministic ZIP metadata byte equality). Map to PQ.01–08 and ML.R01–15 before owner freeze. ROI.R1–R8 feed MAI, conditional on model admission; never required for manual medical 2D release. Freeze scientific protocol and thresholds prior to test; no arbitrary universal medical threshold or claimed patient leakage proof without verified grouping. All new gates OPEN.

## DF.07–08 — admission decision
DF.01 OPEN; DF.02–06 preparation candidate recorded, independent completeness and exact contracts OPEN; DF.07 independent architecture review OPEN; DF.08 owner architecture freeze OPEN. No runtime coding yet. Next permitted activities: close current final seal evidence and refine/independently review the bounded candidate contracts and resource budget. Only after MED.R1, MED.R2 owner architecture freeze and explicit implementation admission implement TR.R1–R7 in order, then qualified MED.R3–R10, MED.R12. No new model, storage subsystem, public DTO or dependency until admitted. No medical or LIVE production admission. LiteMedSAM remains research-only; EfficientSAM INT8 retired, visual retrieval and 3D out of current scope. No CI, physical UAT, benchmark, or test execution claimed by this document.
