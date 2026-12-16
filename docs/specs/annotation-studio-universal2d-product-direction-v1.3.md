# MLF-AS-GAZ-UNIVERSAL2D — Final Product Direction & Professional Qualification v1.3
Date: 2026-12-16. Branch: main. Reviewed baseline: 5fb5557ba50c9cd61cb8012fc158a11a2ed95489.
Status: OWNER-APPROVED PRODUCT DIRECTION / DETAILED ARCHITECTURE OPEN / IMPLEMENTATION HOLD.
Product direction: **A professionally qualified Universal2D platform for industrial, medical and scientific Computer Vision.**
Russian: **Профессионально квалифицированная платформа Universal2D для медицинского, научного и промышленного Computer Vision.**
This is the normative product-direction decision for future design. It does not assert that future capabilities are implemented or qualified. It consolidates [Universal2D R0.3](annotation-studio-universal2d-r0-r12.md), [medical v1.1](annotation-studio-universal2d-medical-v1.1.md) scientific requirements and [medical v1.2](annotation-studio-universal2d-medical-v1.2.md) scope/transition limits. In any scope conflict, v1.2 and this decision prevail for the future medical increment; earlier releases, v1.8, mlH915, authority, historical wire bytes and current acceptance remain unchanged. v1.0–v1.2 are retained. No Feature Freeze waiver. Only main; Universal2D is a product name, not another branch.

## 1. Product mission and boundaries
Prepare reproducible, independently reviewed two-dimensional image datasets suitable for explicitly qualified Computer Vision tasks and independent ML consumers. Three application domains share the same annotation engine, canonical 2D geometry, taxonomy, work lifecycle, quality gates and export pipeline. Domain-specific behavior is scoped by existing task policy and project guidelines, not by separate products, databases, work registries, or ML task families. Professional qualification means evidenced correctness, reproducibility, operational reliability and domain-appropriate annotation quality; not a claim of universal model accuracy, clinical certification or current production readiness.

| Domain | Intended examples (subject to task and data qualification) |
|---|---|
| Industrial CV | surface defects, inspection, components, object localization, condition and anomaly evidence |
| Medical CV (Research Use Only) | dermatology, radiography, ultrasound, ophthalmology, prepared CT/MR 2D planes, anatomy and visible findings |
| Scientific CV | microscopy, biological samples, material structures, cells, particles, calibrated 2D measurements and prepared pathology ROIs |

No diagnostic inference from annotation; no clinical decision support, PACS/EHR, EDF/WFDB, 3D viewer/segmentation/reconstruction, cross-plane propagation, volumetric training/export or mandatory GPU. Full volumetric investigation is an independent future research direction on HOLD; separate requirements and owner admission necessary. No separate branch, server module or research implementation is created by this decision.

## 2. One canonical workflow and six task profiles
Qualified source -> admission/privacy -> canonical IMAGE_2D preparation -> manual/assisted annotation -> task-aware QC -> immutable submission -> independent review/rework -> authority-approved snapshot/group split -> approved TRAIN-only SARA where applicable -> qualified task projection/export -> independent ML consumer. A technical receipt or successful inference is not approval; approval is not automatic training eligibility. Preserve current work lifecycle, independent claim/decision, role/project boundaries and immutable revision history. Authority owns group/split/dataset/training admission; MOCK remains simulated, trainingEligible=false. Existing LOCAL/MOCK/LIVE distinctions retained; LIVE is a separately approved contract and qualification.

| Existing profile | Typical applicability | Qualification metric examples (not universal thresholds) |
|---|---|---|
| CLASSIFICATION (single/multilabel) | part/condition, research label, sample class | AUROC/AUPRC, macro F1, sensitivity/specificity when appropriate |
| OBJECT_DETECTION | defects, objects, lesions, particles | mAP, object recall, FROC where applicable |
| INSTANCE_SEGMENTATION | separate objects, cells, lesions | mask AP, instance recall/F1, count error |
| SEMANTIC_SEGMENTATION | material/tissue/structure regions | Dice/mIoU, surface Dice/HD95 with valid calibration, clDice where relevant |
| ANOMALY_DETECTION | task-defined condition/normality | AUROC/AP, FPR/recall at VAL-selected threshold |
| ORIENTED_BOUNDING_BOX | elongated/rotated objects | rotated IoU/mAP |

Not every domain or material supports all six profiles. No new seventh profile; evidence pinned to exact policy/revision/taxonomy. Unknown, partial, negative and ignored coverage follow existing R0.3 authority rules; no implicit absence of pathology/defects or fabricated background. RLE is authoritative where applicable, derived geometry and task projections are not independent annotation truths. Use mlH915 category_code/category_title; external mappings versioned, COCO category_id only as format projection. Retain existing independent consumer contracts and two-file dataset ZIP + summary interface; new exchange version only by explicit approval.

## 3. Bounded format scope
| Format | Future Desktop target | Priority |
|---|---|---|
| JPEG/PNG and already supported raster/video | unchanged current path | RETAIN |
| TIFF 8/16-bit | bounded qualified native 2D plane/page | P0 |
| DICOM single-frame | bounded qualified native 2D image | P0 |
| DICOM SEG | binary 2D mask exchange; exact source/frame/grid, distinct instance and overlap preservation | P0 |
| DICOM multiframe | bounded frame selection, no volume | P1 |
| OME-TIFF | bounded qualified 2D plane selection | P1 |
| BigTIFF, large TIFF/OME-TIFF, SVS | future independently prepared 2D ROI/plane | DEFERRED |
| NIfTI/NRRD | future independently prepared 2D plane/mask | DEFERRED |

P0/P1 apply to future medical/scientific extension, not current release. Current DICOM exclusion remains until separate admission. No unbounded source containers in Desktop, no mandatory NiBabel/pynrrd/OpenSlide or native heavy-format adapter. No claim of native support based on importing a derived PNG/TIFF. Exclude unsupported layout, dtype, encoding, dimensions and calibration claims; publish measured per-format bounds before activation. Do not silently truncate or convert medical/scientific pixels to RGB8. Physical measurement only when validated coordinate space and calibration support it; otherwise pixel units. Server-side preparation is future scope only, not MED.R12 dependency.

## 4. Architectural invariants and controlled transition
One modular monolith Desktop (Python 3.12 / PySide6 / SQLite / qualified ONNX CPU). Existing Data Factory direction Java/Vaadin/PostgreSQL/RustFS; no additional service, worker stack, database or infrastructure implied. KISS/YAGNI/DRY/SOLID; inspect existing components, identify exact gap and minimal change, approve design before implementation. No duplicate geometry engine, registry, category system, AI manager, storage abstraction or public DTO without demonstrated need.
Maintain historical source_blob/canonical_blob semantics and legacy JPEG/PNG/Video replay. Native stored values, quantitative values/units/validity, display, model-specific input and training projection are distinct representations bound to one immutable canonical material/plane identity, not multiple mutable masters. Preserve native precision, exact source digest, plane/page/frame, geometry, transform, decoder version and revision. Display changes never modify canonical pixels or masks; explicit lossless transforms only when qualified. For server-prepared derivatives require verified authority lineage, exact material/plane reference, grouping and calibration; do not claim local replay of inaccessible parent. Never duplicate whole studies/slides into Desktop rows; bounded bytes/pixels/RAM/cache/staging and fail-closed decoding. Future central source storage once in RustFS, separately approved preparation and exchange; no automatic server implementation. Review existing Content Store only if needed.
Retain SARA as sole user-facing augmentation. Exact source-backed fixed-size ROI, no hidden resizing/padding or new synthetic pixels; medical default no rotation/flip/intensity/elastic transformation. No inaccessible surrounding context or auto-approved coverage; review new material; authority-approved TRAIN only, never VAL/TEST. Training resize is a separately qualified projection, not SARA. Preserve original/source group and reviewed provenance.
TR.R0–R7 from v1.2 remain mandatory: baseline seal, legacy adapter, native pixel representation, source/plane identity, minimal storage/migration, native CropMaster/SARA, versioned exchange and transition seal. TR.R0 aligns MED.R1; MED.R2 designs TR.R1–R4 and remaining interfaces before implementation. TR.R7 required before admitting real new format workflows. No physical schema, class list, wire version or numeric budgets pre-approved by this direction.

## 5. AI portfolio policy
Only active qualified model capabilities from the actual Desktop registry. Retain Assisted Only, manual correction and independent review. EfficientSAM INT8 RETIRED from active product; preserve historical provenance; no reactivation. LiteMedSAM ONNX FP32 is the sole first-priority medical RESEARCH_CANDIDATE, not mandatory, active or an admission condition for manual 2D. No additional medical AI models or mandatory Torch/GPU dependencies.
MAI.R1–R8: trusted checkpoint/weight rights and pinned upstream; reproducible artifact manifest; actual encoder/decoder ONNX export; parity including worst-case/geometry; CPU/RAM/stability and supported OS; comparative per-modality benchmark against existing qualified models; human-assisted correction and independent admission. Code license alone is not weight rights. Initial box-only capability; no unsupported clicks/refinement, automatic approval or medical accuracy claim. Existing model manager reused if admitted. Scientific benchmark and resource thresholds prespecified; failure or missing evidence => hold candidate, not automatic replacement. Research on synthetic or verified deidentified bounded 2D data only, separate approval for resource execution; no clinical use.

Owner-agreed LiteMedSAM resolution mitigation: [Adaptive Source-Aware ROI Inference v1.0](annotation-studio-universal2d-litemedsam-roi-v1.0.md) is a normative research supplement. Fixed 256 x 256 model input; reuse existing ROI engine; FULL_IMAGE and ADAPTIVE_SOURCE_ROI comparison required, multi-scale optional/deferred. ROI.R1–R8 feed MAI.R6–R8 and professional gates; no new augmentation, native source mutation or runtime activation.

## 6. Professional qualification gates (all OPEN for future extension)
| Gate | Evidence requirement |
|---|---|
| PQ.01 Legacy compatibility | current baseline mandatory exact-SHA CI, historical bytes/replay, existing six profiles, backup/restore |
| PQ.02 Data integrity | admitted decoder/dtype matrix, immutable source, exact native pixels, units/validity, independent oracle and negative fixtures |
| PQ.03 Spatial/annotation integrity | canonical geometry, calibrated measurements or pixel fallback, RLE equality, exact frame/plane and SEG source references, instance/overlap semantics |
| PQ.04 Authority/privacy | review/rework, no self-approval/stale/foreign access, immutable receipt, deidentified inputs and privacy fail-closed before workspace/cache/outbox; no PHI routine logs |
| PQ.05 Dataset and ML readiness | explicit task coverage/ignore, versioned taxonomy/training projection, patient/specimen/source grouping and split before augmentation, duplicate/leakage checks, independent real tensor/target consumer, reproducible export and dataset card |
| PQ.06 Scientific/domain quality | prespecified task/modality reference standard, independent qualified review, uncertainty/adjudication, task-specific metrics and confidence intervals where appropriate; report AI proposal vs manual vs corrected assisted quality, no unsupported clinical/generalization claims |
| PQ.07 Operational reliability | bounded decode, responsiveness, cancel, crash recovery, storage/migration/restore, negative tests, exact-SHA Qt and native package macOS/Windows/Ubuntu |
| PQ.08 Release governance | applicable P0/P1 scope evidence, no unresolved in-scope P0/P1 defects, independent review, physical UAT and retained release/pilot rules; separate authority admission for LIVE/training |

These are traceability groupings, not eight executed tests or replacements for existing gates. Retain applicable ML.R01–R15 and v1.1 AT.01–50 under v1.2 reconciliation. Native heavy-format cases and deferred SVS scale cases explicitly DEFERRED, not PASS; enumerate exact active cases and owner-approved deferrals at MED.R2. Any external prepared derivative requires a separately qualified route. Patient/specimen leakage claim limited to verified cohort; missing grouping/coverage -> BLOCKED or NOT_EVALUATED as policy requires. Report domain distributions and missing external-test evidence; no universal scientific threshold. Technical fixtures are not medical reference truth. Until privacy gate only synthetic or independently verified deidentified inputs; real identifiable material and clinical use not authorized. Data-dependent normalization fit TRAIN only, frozen on VAL/TEST.
Evidence manifest pins exact SHA, dependencies/model hashes, dataset and policy versions, environment, command, actual result, negative cases, exclusions and independent reviewer/consumer evidence. No skipped or absent result treated as green. Keep current v1.0 release gate (mandatory green CI, native packages, physical UAT, seven-day pilot without P0/P1) separate; no retroactive change.

## 7. Execution order and stop conditions
1. Current Universal2D Final Seal / MED.R1 / TR.R0: qualify existing product, no new feature scope; retain existing Data Factory priority and Feature Freeze.
2. MED.R2: inventory current code, storage, authority, UI and DTO/consumer contracts; approve minimal bounded 2D pixel and transition design, resource limits and precise applicable acceptance inventory. Owner approval and independent architecture review required.
3. TR.R1–R7 only after explicit implementation admission: legacy preservation and native pixel transition using bounded synthetic 2D fixtures, versioned exchange qualified without activating unapproved LIVE, final regression seal.
4. MED.R3–R10: bounded TIFF, DICOM single frame, calibration/display, binary 2D SEG, privacy admission (privacy boundary applies from first import), scientific reference, SARA/dataset and P1 bounded OME-TIFF/multiframe in v1.2 order. MAI research separate, no runtime activation without explicit admission.
5. MED.R12: professional 2D qualification and independent evidence-based decision. MED.R11/R11A/R11B deferred (SVS/NIfTI/NRRD). 3D research HOLD.
A separate Data Factory implementation plan must not be inferred from this direction. No coding while current Feature Freeze is active; lift/admit future increment only by owner after applicable baseline/architecture gates. At each gate stop on integrity, authority, privacy, compatibility or evidence failures; no automatic scope expansion. Current product status remains LOCAL/MOCK candidate, not production/clinical release.

## 8. Final decision record
Owner agreed product mission and 2D boundary, deferred heavy-source native support and independent volumetric research, sole medical AI candidate and retention of current architecture. Detailed pixel/storage/wire contracts, resource budgets, reference protocols, dependency selection, model weight rights and actual runtime qualification remain open; no asserted architecture freeze or implementation completion. This documentation decision is the current top-level direction for future Universal2D work, not authorization to modify code or other repositories.
