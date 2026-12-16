# MLF-AS-GAZ-UNIVERSAL2D-MEDICAL — Medical & Scientific Image Format Extension v1.1
Date: 2026-12-16. Branch: main. Reviewed baseline: ad4a89e82332d71036e62cba9d28389aceb2e1c5. Supersedes [medical v1.0](annotation-studio-universal2d-medical-v1.0.md) for future extension design only; historical v1.0 unchanged.
Status: OWNER-AGREED EIGHT-FORMAT SCOPE / ML REVIEW REMEDIATION CANDIDATE / IMPLEMENTATION HOLD. Research Use Only; Assisted Only. This specification records the scope agreed in the project discussion, not runtime admission, clinical validation or an authorization to lift Feature Freeze.

## 1. Normative relationship and release governance
This is an additive next-stage supplement to [Universal2D R0.3](annotation-studio-universal2d-r0-r12.md), [v1.8](annotation-studio-v1.8.md), [mlH915](mlH915.md) and [D0 authority](../contracts/universal2d-d0-authority-r0.3.md). The existing IMAGE_2D-only release explicitly excludes DICOM; that exclusion remains effective for the current release. This supplement defines a future, separately admitted medical/scientific 2D increment. No retroactive change to current acceptance, historical bytes, strict public schemas, authority, or release criteria. Current Feature Freeze and Data Factory priority remain active; implementation requires owner admission following Universal2D Final Seal and MED.R2 architecture approval. All gates are OPEN until evidence. No new branch is required; Universal2D is the product name, not an active separate branch.
Python 3.12 / PySide6 / SQLite / existing ONNX CPU runtime; modular monolith; KISS/YAGNI/DRY/SOLID. Inventory before changes, reuse before extension, no duplicate entity/store/editor/review workflow. No Java server, API, storage or dependency changes in this documentation commit. Any future medical LIVE exchange is separately negotiated with Data Factory and independent consumer tests. MOCK is not LIVE or production training admission.

## 2. Scope and exclusions
| ID | Format | Target support | Priority |
|---|---|---|---|
| FMT.01 | JPEG / PNG | existing raster workflow | RETAIN |
| FMT.02 | TIFF / TIF | qualified 8/16-bit, pages, BigTIFF subset | P0 |
| FMT.03 | DICOM | qualified 2D images and selected frames | P0 |
| FMT.04 | DICOM SEG | binary mask import/export referencing exact source/frame | P0 |
| FMT.05 | OME-TIFF | qualified single-file C/Z/T/series plane selection | P1 |
| FMT.06 | Aperio SVS | read-only slide preview and source-backed ROI | P1 |
| FMT.07 | NIfTI (.nii, .nii.gz) | native-grid 2D plane and paired mask extraction | P1 — 2D Only |
| FMT.08 | NRRD (.nrrd, .nhdr) | native-grid 2D plane and paired mask extraction | P1 — 2D Only |

Eight format groups; DICOM SEG is an exchange object, not a generic source image. Existing BMP/WebP and video compatibility is preserved wherever currently supported. NIfTI and NRRD are owner-agreed P1, 2D Slice Extraction Only. Reading multidimensional raster sources does not authorize a 3D viewer, volumetric annotation, arbitrary multiplanar resampling or 3D export. EDF/WFDB, ECG/EEG, 3D viewer, volumetric reconstruction/segmentation, PACS, EHR, clinical diagnosis, new user/registry systems, in-Desktop training, required GPU, PyTorch expansion and new AI model activation excluded. No full-slide annotation engine. Medical use cases: dermatology, ophthalmology, radiography, ultrasound, separate CT/MR slices, histology, cytology, microscopy and scientific raster data. No claim of suitability for clinical care.

## 3. Architecture and canonical image contract (MED.R2)
Source -> validated format adapter -> admission -> existing canonical preparation -> existing annotation core -> QC -> independent review -> approved revision -> authority-bound split -> permitted SARA -> qualified export. Adapter names are logical roles, not mandatory new classes. Inventory source decoding, media type detection, pixel buffers, canonical image identity, SQLite migrations, profiles, geometry, UI, outbox, export and existing test coverage first. Maintain one canonical 2D image and authoritative revision, six existing Universal2D task profiles, existing material/instance taxonomy semantics, derived AABB/OBB and task-specific semantic projections. Medical format does not introduce a seventh ML task profile.
Logical metadata: source identity and SHA-256, format, dimensions, original dtype/bit depth/channels, selected frame/page/series/C/Z/T, spatial calibration X/Y/unit and validity, source references and transform provenance, pseudonymized patient/study group where justified. Use existing identity names and storage when sufficient; new fields are not public DTOs or schema additions. Unknown is explicit, never fabricated zero. Selected plane identity binds exact immutable source bytes, decoding version and selection coordinates. Distinguish raw bytes, decoded source pixels, canonical working plane, display pixels, AI input pixels and output-local masks; preserve original precision, orientation and exact provenance. No silent narrowing to 8 bit, resampling, reorientation, lossy conversion or mutation. Display changes cannot change canonical identity or mask coordinates; any actual canonical pixel change requires new revision/review. Preserve existing pixel-edge domain, RLE authority, holes, disconnected components, overlap, topology and bbox/area conventions. Fail closed for unsupported inputs.

## 4. TIFF (MED.R3)
Qualified grayscale/RGB 8 and 16-bit, multipage and BigTIFF subset; uncompressed, LZW, Deflate and individually qualified codecs. Select page explicitly; annotation and cache keys bind exact page. Preserve decoded dtype, channel order, orientation, metadata and calibration when valid. Lossless 8/16-bit export of supported images and masks. Unsupported photometric or dtype combinations reject rather than silently convert. Decode limits and cancellation required. Existing TIFF support must be inventoried; no parallel implementation.

## 5. DICOM (MED.R4–R5)
Qualified SOP Class / Transfer Syntax / pixel representation matrix for CR/DX/CT/MR/US/Secondary Capture; single-frame and selected multiframe objects only. CT/MR slices are independent 2D planes, not volumes. Qualify signed/unsigned integer, Bits Allocated/Stored/High Bit, MONOCHROME1/2, supported RGB/YBR. Native Implicit/Explicit VR Little Endian, RLE Lossless, JPEG Baseline/Lossless, JPEG-LS and JPEG 2000 are candidate syntaxes; each claimed combination needs actual fixtures on all supported OS. Reject unqualified combinations, unsupported layouts and malformed data with diagnostics.
Preserve allowed technical metadata: modality, rows/columns, pixel encoding, spacing, orientation/position, modality/VOI transformations, transfer syntax, pseudonymized Study/Series/SOP Instance UIDs and frame references. Frame index convention explicitly maps local zero-based index to DICOM one-based frame number when applicable. Window Width/Center, modality LUT/rescale, VOI LUT, MONOCHROME inversion/reset and applicable display presets are non-destructive and frame-aware. Correct order and pixel padding handling are qualified against reference decoding. Never assume CT HU or physical scale for arbitrary modalities. Switching frames cannot carry masks or stale AI proposals to other frames.

## 6. DICOM SEG (MED.R6)
Binary SEG, multiple segments and overlapping masks, only exact supported 2D geometry. Import requires resolved source SOP Instance UID/frame, valid geometry/position/orientation/spacing as applicable, dimensions and approved class mapping. Missing source or incompatible grid rejects; no automatic resampling, inferred diagnosis, fabricated coded terms or silent flattening of overlap. Imported masks are drafts, not approved. Export from exact independently approved revision; preserve source and frame references, segment number/label, coded property category/type, algorithm type and provenance consistent with actual workflow. Use versioned mlH915 category_code/category_title mapping to agreed terminology; no new internal category_id. COCO category_id remains format-specific. Pixel equality, shape, overlap, segment mapping and referenced-frame equality after round trip; independent consumer (not merely same library) verifies. Fractional/labelmap SEG deferred. Derived ROI cannot be falsely referenced as original full-frame grid; only proven compatible geometry may be exported, otherwise block pending separate derived-image design.

## 7. OME-TIFF (MED.R10)
Qualified single-file OME-TIFF/OME-XML. Select Series/C/Z/T and X/Y plane; preserve dimension order, physical sizes and units, channel names and selection provenance. Separate masks per selected plane/channel or explicitly approved composite (no implicit cross-channel copying). No 3D reconstruction or arbitrary multidimensional compositing, multi-file OME deferred. Validate OME metadata/plane mapping against actual TIFF pages; malformed or ambiguous selections reject. Preserve raw dtype and correct per-plane coordinates.

## 8. SVS (MED.R11)
Read-only Aperio SVS; thumbnail/preview for navigation only. Use existing CropMaster and source region reads to prepare ROI, not pixel crops from downsampled preview. Record source SHA, level-0 coordinates, pyramid level, downsample, ROI dimensions, microns per pixel and objective power if valid, ICC/color provenance. Explicit selected source level and calibration; never claim 1:1 at level 0 for a reduced-resolution level. Fixed square sizes 256/512/1024/2048 and custom are candidates within current approved preparation sizes/policy; unsupported sizes require approval. Out-of-bounds rejects (no synthetic transparent fill); bounded cache, background IO, cancel, no full-slide RAM requirement. Annotate only prepared 2D ROI with existing core. Labels/macro/associated images may contain identifiers and are not admitted automatically.

## 9. UI, measurements and AI
Extend existing import dialog with content-based detection and actionable errors, capability-aware compact icon toolbar with tooltips and active highlight: Window/Level, Invert, Reset, Frame/Page/Channel/Plane/Level selector, Distance, Area, Metadata/Source Information. Preserve zoom/pan, shortcuts, undo/redo, theme, project selection, status, reviewer comments, 1280x800/1440x900/Retina layouts. Keep polygon vertex editing, brush/eraser, bbox derived as current profile requires, positive/negative prompts, Smart Click, mask refinement, morphology, watershed, instance separation, ROI. No independent geometry editor or loss of profile semantics.
Distances, perimeter, area and angle in 2D; px/px² fallback when physical calibration is missing or invalid; mm/µm and squared units only with valid source calibration in correct coordinate system, anisotropic spacing accounted for. No volume. Medical measurements are research aids, not diagnostic certification.
Reuse only the active and qualified model registry at the admitted baseline, including currently admitted SAM/ONNX and classical adapters where applicable. EfficientSAM INT8 retired from active desktop product at reviewed baseline; no reactivation by this supplement. No automatic admission of any currently held or retired adapter. Reproducible per-model input normalization records model/version/hash, source plane, preprocessing/display settings if used, prompt and transform; no mutation of original. AI proposals require human confirmation and independent review. MedSAM, Cellpose, StarDist and any other model deferred to separate evidence-driven decision. Manual operation remains available on inference failure.

## 10. Privacy, taxonomy and source admission (MED.R7)
Only synthetic or independently pre-verified deidentified fixtures before privacy gate. Default deny for unverified materials; no real identifiable patient data in normal workspace, Outbox, logs, export or GitHub. Admission addresses file names, DICOM public/private tags, overlays and burned-in text, EXIF/TIFF/OME metadata, SVS associated images and visual identifiers. Automated tag removal or OCR absence does not prove deidentification. Reject unresolved privacy risk; no unsupported blanket privacy guarantee. If transformation is needed, use separately controlled process, never overwrite input; preserve consistent pseudonymized source/SEG UID mapping and approved derivative provenance. Do not persist raw identifiers in pseudonym keys or logs; approved grouping namespace and collision checks required. Real data access, jurisdiction, ethics/consent and governance separately approved; Research Use Only is not a legal exemption.
Project classifier remains mlH915 with category_code and category_title. Anatomy, visual finding, morphology and verified diagnosis are distinct semantics; do not infer diagnosis from mask or category. Only approved versioned mapping to external medical codes where required, with explicit unknown/unmapped rejection for SEG export.

## 11. Workflow and authority
Reuse project membership, role mapping, work identity, submission, durable outbox, independent claim/decision, current revision and exact receipt. Annotator prepares/annotates/submits; reviewer with verified relevant domain competence independently decides approval or rework; Team Lead coordinates where current role permits. No self-approval, stale/wrong project decisions, conflicting decisions or revoked access; no client approval flags. Preserve exact historical revisions. MOCK receipt/approval remains explicitly simulated; trainingEligible=false. Technical receipt does not equal review. Existing LOCAL/MOCK/LIVE distinctions preserved. Data Factory owns authoritative group, split, dataset version, quality and training admission; Desktop does not assign TRAIN itself in LIVE. Medical LIVE contracts, changes to public wire, database, role model or server authority require separate consumer-aware approval. Old strict v1 annotation, v2 submission and summary formats remain unchanged; new metadata/evidence requires explicit versioned contract and reader dispatch, not silent extra fields.

## 12. Medical SARA and dataset recipe (MED.R9)
SARA remains sole user-facing augmentation; obey v1.8 fixed-size direct source-backed affine, object completeness, interpolation support, no synthetic fill, no hidden resize/padding, fixed center and scale rules, output-local geometry and replay. Preparation of new sizes/planes/levels occurs before annotation, not as SARA. Preserve bit depth, physical scale, orientation, calibration and full provenance. Medical default only approved exact source ROI; no arbitrary rotation, flip, elastic or photometric transforms. Any relaxation requires explicit project policy, medical qualification and separate owner approval; no standalone augmentation actions. New surrounding content remains unknown until reviewed. Publication only approved parent + current authority-issued TRAIN; draft not training material. Do not augment VAL/TEST.
Reuse deterministic group-based split and dataset registry/recipe: all studies, series, frames, pages, ROIs and derivatives belonging to one patient stay within one split in qualified cohort; sources and derived groups cannot leak. Group assignments before augmentation, inherited unchanged. Missing patient identity => NOT_EVALUATED/BLOCKED according to approved policy, no assertion of zero patient leakage; cross-dataset/global leakage prevention not claimed. Exact duplicates, qualified near-duplicate detection and group constraints; report coverage and exclusions. Same frozen inventory, recipe/version/seed reproduces split. Do not move patients to manufacture class coverage.
Export existing qualified COCO/YOLO projections (only representable topology), lossless PNG masks, TIFF, DICOM SEG and provenance metadata as separately versioned/approved outputs. Preserve existing two-file dataset ZIP + byte-identical summary contract and exact submission inventories; no additional mandatory files in legacy packages. New output artifacts only in qualified versioned projection/export; independent reader verifies pixels, mapping, geometry, hashes and authority. No silent loss of bit depth/classes/overlap; reject unsupported export.

## 13. Dependency and non-functional qualification
Candidates: tifffile, imagecodecs, pydicom, highdicom, pylibjpeg plus necessary codecs, openslide-python/native OpenSlide, NiBabel, pynrrd. Inventory before adoption; pin Python 3.12 compatible versions, hashes, license, vulnerabilities, platform binaries, package size and installation reproducibility. No mandatory Torch/VTK/GPU or new service. CPU/offline after provisioning, native macOS/Windows/Ubuntu, nonblocking Qt workers, progress/cancel, bounded decode resources, corrupt-file and malicious-size rejection, atomic staging/persistence, crash recovery, backup/migration and backward compatibility. Establish measured per-format limits and performance baseline before claiming SLA. Physical and packaged smoke are independent gates.

## 14. Reference benchmark (MED.R8)
Candidates: ISIC, IDRiD, BUSI, deidentified DICOM/SEG, synthetic TIFF/OME, CAMELYON/OpenSlide samples (verify actual formats, licenses, access, grouping and ground truth). No patient data in repo. Test real decoded bytes and exact known oracle fixtures; measure Dice/IoU, boundary accuracy, HD95/surface Dice when calibrated and applicable, FP/FN and human correction time. Per-modality/task thresholds and evaluation protocol approved before benchmark; no universal clinical threshold. Distinguish raw AI proposal from human-assisted result, engineering fixture from scientific evidence, and mask quality from diagnosis. Poor AI result blocks the corresponding quality claim, not manual workflow proof. No autonomous quality waiver.

## 15. Acceptance matrix (all OPEN, minimum groups)
| ID | Evidence required |
|---|---|
| AT.01 | Existing JPEG/PNG and raster/video regression |
| AT.02–03 | TIFF 8/16-bit exact decoded pixel equality |
| AT.04 | TIFF multipage isolation |
| AT.05–06 | Native DICOM decode and all declared SOP/syntax combinations |
| AT.07 | DICOM frame isolation; stale prompt/cache invalidation |
| AT.08 | Window/Level immutable source and canonical pixels/geometry |
| AT.09–11 | SEG binary mask equality, source/frame references and independent consumer |
| AT.12 | mlH915 mapping/version rejection |
| AT.13 | OME C/Z/T/series exact selection |
| AT.14 | SVS source ROI coordinate/level oracle |
| AT.15–16 | Physical measurement oracle and missing calibration fallback |
| AT.17 | Privacy adversarial fixtures and fail-closed admission |
| AT.18–19 | AI input provenance and assisted-only full annotation workflow |
| AT.20 | Independent reviewer approval/rework and negative authority scenarios |
| AT.21 | Medical SARA source/size/geometry/approval/split gates |
| AT.22–24 | Zero patient leakage in verified cohort, zero source leakage, deterministic recipe |
| AT.25 | Independent dataset consumer, old package byte compatibility |
| AT.26–28 | Cancellation, crash recovery, corrupt/oversized inputs |
| AT.29 | SQLite migration and historical replay (if schema changes) |
| AT.30–32 | Desktop Qt macOS/Windows/Ubuntu |
| AT.33 | Packaged desktop smoke 3/3 |
| AT.34 | Full Universal2D six-profile and historical regression |
| AT.35 | Fresh final exact-SHA mandatory CI GREEN |
| AT.36 | Physical UAT ACCEPTED, separate release/pilot gates retained |
| AT.37 | NIfTI native slice exact stored-value and scaled-value oracles, signed/float dtype, endian/gzip |
| AT.38 | NIfTI affine/qform/sform/units and orientation ambiguity rejection or uncalibrated mode |
| AT.39 | NRRD native slice exact array/header axis and world-coordinate oracle |
| AT.40 | NRRD detached payload manifest, safe path resolution, bounded decode and adversarial fixtures |
| AT.41 | Paired image/mask grid, label/instance mapping, axis permutation and slice identity |
| AT.42 | Native plane source grouping, cache/reopen and image-mask reference integrity |
| AT.43 | Quantitative representation, calibrated coordinate and training loader contract |
| AT.44 | SEG distinct same-class instances, overlaps and stable mapping |
| AT.45 | Task coverage/unknown/negative/ignore and reference evidence authority |
| AT.46 | Independent benchmark protocol, metrics edge cases and human-assisted evidence |
| AT.47 | Modality-aware IQA and medical training preprocessing isolation |
| AT.48 | Grouping, distribution, external-test limitations and dataset card |
| AT.49 | OME channel semantics and SVS scale-specific training projection |
| AT.50 | Cross-format 2D extraction E2E, independent consumer, no volumetric workflow |

Each group requires appropriate positive, negative, integration and independent oracle/consumer evidence. N/A only with documented scope decision, never treated as PASS. Existing release gates and seven-day pilot remain unmodified.

## 16. Execution roadmap
| Increment | Output | Priority |
|---|---|---|
| MED.R1 | Universal2D Final Seal, fresh exact-SHA; owner admission of next stage | P0 |
| MED.R2 | Existing import/pixel/storage/DTO inventory, canonical/adapter design, dependency and acceptance matrix, owner architecture freeze | P0 |
| MED.R3 | TIFF 8/16-bit qualification | P0 |
| MED.R4 | DICOM single/multiframe admission | P0 |
| MED.R5 | Display/calibration and metadata qualification | P0 |
| MED.R6 | DICOM SEG exchange | P0 |
| MED.R7 | Privacy admission qualification | P0 |
| MED.R8 | Reference benchmark / assisted quality | P0 |
| MED.R9 | Medical SARA and patient-aware recipe | P0 |
| MED.R10 | OME-TIFF 2D qualification | P1 |
| MED.R11 | SVS ROI qualification | P1 |
| MED.R11A | NIfTI native 2D slice and paired mask qualification | P1 |
| MED.R11B | NRRD native 2D slice and paired mask qualification | P1 |
| MED.R12 | Final exact-SHA cross-platform and physical qualification (after R11A/R11B) | P0 |

MED.R2 must additionally resolve MRQ.1–MRQ.10 and the logical contracts in §§19–22; independent repeat review and owner architecture freeze remain mandatory. Fourteen execution increments (R1–R12 plus R11A/R11B), fifty acceptance groups; counts are design inventory, not passed tests. Each increment: inventory, justified minimal scope, implementation only after admission, unit/integration/negative/regression tests, acceptance evidence pinned to SHA. P1 formats belong to target extension; may ship later only via explicit owner scope change. No activation of MED.R3+ before MED.R1 and MED.R2 admission. Until MED.R7 only synthetic/preverified deidentified fixtures. No production LIVE/training/clinical admission.

## 17. Definition of Done
All declared formats and mandatory controls evidenced; exact source/coordinate/bit-depth integrity and privacy admission verified in stated bounds; independent SEG and dataset consumer; deterministic patient/source split in verified cohort; approved-only SARA and immutable revisions; no open P0/P1 defects in approved scope; three OS Qt and packaged smoke, physical UAT, required fresh exact-SHA CI, updated docs and actual evidence manifest. Current release qualification remains separate; future research-only medical qualification does not certify clinical accuracy. No actual implementation or acceptance evidence is claimed by this document.

## 18. Technical references
[DICOM PS3.15 confidentiality](https://dicom.nema.org/medical/dicom/current/output/chtml/part15/sect_E.3.html); [pydicom](https://pydicom.github.io/pydicom/stable/); [highdicom SEG](https://highdicom.readthedocs.io/en/stable/seg.html); [tifffile](https://github.com/cgohlke/tifffile); [OME-TIFF specification](https://ome-model.readthedocs.io/en/latest/ome-tiff/specification.html); [OpenSlide](https://openslide.org/api/python/). These are design references, not evidence of qualified library versions.

## 19. NIfTI and NRRD — 2D Slice Extraction Only (owner-agreed scope, MED.R11A/R11B)

### 19.1 Common native-grid contract
A multidimensional raster is a source container, never a new annotation geometry. Admit scalar 2D/3D arrays; choose one of three native spatial axes and one zero-based slice index (or one full 2D plane). Explicit permutation/flip allowed only as a lossless index mapping with recorded inverse. Oblique native slices may be displayed with correct orientation metadata; do not call them axial/coronal/sagittal unless established by actual orientation. No resampling, arbitrary oblique reconstruction, interpolation between slices, volume rendering, 3D editing, cross-slice propagation or 3D mask assembly/export. Temporal/vector/tensor/complex/higher-dimensional inputs deferred, fail closed; no silent first-channel/timepoint selection. Selected image becomes existing IMAGE_2D; batch native slice extraction may reuse current bounded import/worker with per-item outcome, cancellation, resume and no duplicate identifiers. No need to import every slice or materialize entire volume. Decoder working-set and expanded-byte quotas apply even if a library cannot stream; stage within quota or reject. Read-only original; stable selection identity includes source manifest hash, decoder/config version, axis/index, exact permutation, dtype, dimensions and geometry digest. Separate per-plane annotation and AI cache, no automatic mask copy on navigation.

### 19.2 NIfTI (FMT.07)
Candidate NiBabel; NIfTI-1 single-file .nii/.nii.gz scalar integer/float (qualified dtype/endianness matrix), NIfTI-2 only if independently qualified, paired Analyze/NIfTI header/image excluded initially. Preserve stored dtype, raw values and separate scaled values using scl_slope/scl_inter according to format semantics; document undefined/identity scaling and reject unsafe conversion; handle nonfinite data via explicit invalid mask/policy, never map to normal background silently. Store both qform/sform, codes, pixdim, spatial units and selected coordinate-space authority. Do not silently assume identity or trust library fallback as patient calibration. Different declared spaces may legitimately have different transforms; select only approved explicit space, flag unresolved same-space conflicts, invalid/singular/nonfinite transforms or unknown units. Pixel-only research annotation may be admitted under explicit policy, but physical measurements and spatially paired mask imports require verified grid. Record exact native plane-to-voxel mapping and selected voxel-center-to-world affine; preserve handedness and orientation. Canonical pixel edge (x+0.5,y+0.5) maps to integer source voxel center via recorded offset/permutation, not an off-by-half convention. No claim all native planes are anatomical axial/coronal/sagittal.

### 19.3 NRRD (FMT.08)
Candidate pynrrd. Single-file .nrrd and .nhdr with exactly one explicitly admitted local detached payload in controlled staging; initially raw/gzip, scalar 2D/3D, qualified endian/dtype. Reject remote URLs, absolute paths, traversal, symlink escapes, LIST/pattern/multiple payloads and unsupported skip/encoding/axis semantics. Hash header and payload separately and bind both in a deterministic composite source manifest, preserving filename-independent identity and ordered roles. Parse dimension/sizes, kinds, space, space directions, space origin, space units, centers, endian and encoding; distinguish spatial vs non-spatial axes and node/cell semantics; use explicit F/C array index order and verify correspondence to header. NRRD direction vectors include spacing; do not infer axis order from RAS/LPS labels. For unverified geometry allow pixel-only annotation under explicit policy; physical/paired-mask gate requires matching known coordinate space and grid. No generic support for Slicer .seg.nrrd layered segmentation or vector data: separate qualification required.

### 19.4 Paired masks and export
Allow explicitly linked scalar binary or integer labelmap source masks in matching NIfTI/NRRD grid. Require image and mask source manifests, exact axis/index correspondence, compatible shape, grid orientation, coordinate space, affine/directions/origin/units with documented numerical tolerance and independent oracle. No resampling or registration; shape equality alone insufficient. Match source label values to pinned mlH915 category_code; background/ignore explicit, reject unmapped/ambiguous values, nonintegral labels or unsafe label scaling. Category labelmap is semantic evidence, not automatically instance truth; no automatic connected-component instance identity unless separately approved and reviewed. Distinct binary instance masks supported only with explicit identity mapping and overlap preservation. Imported masks are draft; missing slices/labels never verified negatives. Output 2D approved projections through existing qualified consumers (lossless masks, COCO/YOLO where compatible, TIFF/manifest); do not export edited 3D NIfTI/NRRD volumes. Retain native source/plane references and patient/specimen/source grouping across every derived plane and ROI. DICOM SEG only for independently compatible DICOM references, never invent a DICOM reference for a NIfTI/NRRD slice.

## 20. ML expert review remediation — logical requirements, not physical schema

### ML.R01–R03: pixel, spatial and instance contracts (P0)
Extend §3 distinction with stored decoded values, modality/quantitative values and units (DICOM modality LUT/rescale/real-world mapping when qualified, NIfTI scaling), validity/padding/nonfinite masks, display, AI and training representations. Raw-byte equality and decoded numeric equality are distinct; record precision, dtype/range, units and transform identity. Never claim arbitrary MR intensity is HU or quantitative. Training representation may differ from display and proposal preprocessing. No display window affects stored source or canonical masks.
Coordinate contract: source pixel centers and edges, output-local geometry, detector/patient/slide/world coordinate spaces, frame/plane/ROI transform and viewport distinguished. Physical measurements require valid calibration for the specific region/space; projection magnification, unknown or varying ultrasound calibration and nonspatial units prevent unsupported physical claims. Record X/Y direction vectors and units; area from their cross product and distances from mapped displacement, or qualified orthogonal spacing; pixel-only fallback. NIfTI/NRRD coordinate contract in §19.
SEG instance mapping pins unique Universal2D instance identity to segment number and tracking ID/UID when supported, source frame, category/version and algorithm provenance. Preserve distinct same-class instances, disconnected components and overlaps; class union only explicit semantic projection. Import with absent identity cannot manufacture instance truth. No duplicate registry.

### ML.R04–R05: task completeness and reference standard (P0)
Reuse R0.3 TaskPolicy/TaskEvidenceSet and authority review. Explicit target-domain coverage (complete, partial, verified negative, uncertain, not evaluated as logical evidence, not new registry statuses). Absence of annotation is not pathology absence. Ordinary detection/instance/OBB blocks partial coverage; semantic unverified region IGNORE under qualified consumer; classification unknown supervision masked; anomaly normal/negative requires explicit reviewed task evidence. Keep canonical geometry and task truth separate. Record guideline version, target extent, ambiguity, reviewer qualification and exact revision. Technical validity, independent medical review and scientific reference standard are distinct. Reference benchmark must pin reference origin, protocol, annotator qualifications, known limitations and uncertainty; independent repeat reading on prespecified subset by two qualified experts, agreement metrics and adjudication for disagreement; if unavailable scientific gate remains OPEN. No assumption expert approval equals absolute ground truth. Existing public dataset reference evidence may be used when documented, not silently promoted to new expert assessment.

### ML.R06: training input (P0)
Per-task/consumer versioned logical projection declares source representation/units, dtype, channel identity/order, normalization, validity, resize/interpolation, target mapping and ignore semantics, preprocessing version/hash, source/annotation identities. Preserve quantitative grayscale/signed/float values where required; no universal RGB8 conversion. Image resize only explicit qualified training projection external to SARA; nearest neighbor for categorical masks, preserve ignore and topology or reject measured loss under policy. Fit data-dependent normalization on TRAIN only, freeze parameters for VAL/TEST; no information leakage via statistics. Independently load actual exported bytes and compare tensor dtype/shape/channel/range/values, target mapping and geometry to oracle; retain existing two-file package and strict legacy schemas, new contract admission separately. Training Factory owns training; independent consumer smoke does not imply production training eligibility.

### ML.R07: grouping (P0)
Extend existing group recipe with patient/study/series/frame/ROI hierarchy; patient/specimen/slide/tile/ROI for pathology; experiment/specimen/series/channel/plane for microscopy. Group at highest relevant verified dependency (patient or specimen/experiment as appropriate), connected duplicate/source/derivative relationships cannot cross splits; namespace and cross-source aliases approved, unknown groups reported/block patient-level claim. Retain external published splits only if compatible with leakage rules; report conflicts, never move individual slices to improve balance. Immutable cohort and seed; split before SARA and normalization fitting. No global cross-dataset guarantee.

### ML.R08–R09: scientific metrics and human-assisted benchmark (P0)
Select metrics according to task and target properties before inspecting test results; prespecify acceptance thresholds, sample size rationale, reference provenance, matching rules, aggregation, empty/absent/unknown cases, unit of analysis and confidence intervals clustered at patient/specimen where appropriate. Candidate metrics:
| Profile | Candidate metrics, select applicable subset |
|---|---|
| Classification | AUROC/AUPRC, sensitivity/specificity, macro F1, per-class support |
| Object Detection | mAP, lesion-level recall, FROC |
| Instance Segmentation | Mask AP, instance precision/recall/F1, counting error where relevant |
| Semantic Segmentation | Dice, mIoU, HD95/surface Dice with valid spacing, clDice for thin structures |
| Anomaly Detection | AUROC/AUPRC, FPR/recall at VAL-selected threshold |
| OBB | Rotated IoU/mAP for explicitly applicable task |
Ignore and partial labels excluded or blocked per profile; absent-class/empty-mask handling explicit, no misleading perfect scores. Report small-object strata, physical scale and failure cases. No universal threshold or requirement to force all six profiles on every modality. Benchmark raw proposal vs manual baseline vs corrected assisted output using frozen representative cohort, paired/randomized or counterbalanced cases where feasible, same rubric and independent/blinded assessment, record correction time, interactions, rejection/failure rate, quality and time difference. Freeze prompt protocol, model/hash and preprocessing before test; disclose possible model pretraining overlap, do not tune on TEST. No autonomous approval; compare assistance benefit without selecting only successful proposals. Poor result blocks specific AI claim, not manual workflow. Missing qualified experts/data -> scientific gate OPEN.

### ML.R10: medical IQA (P0)
Reuse QC with versioned modality/task policy. Hard reject technical corruption, invalid geometry/encoding, privacy and authority failures. Blur/contrast/noise/clipping/artifacts/stain/resolution are modality-specific advisory metrics with calibrated thresholds, missing => NOT_EVALUATED, no automatic enhancement/deletion or disease-associated selection bias. Distinguish stored and display clipping and physical vs pixel resolution. Expert exception only per policy with recorded reason; no override of hard integrity/privacy gates.

### ML.R11–R15: distribution, channels, scale, external testing, card (P1)
Report patient/specimen counts, class and object size/physical scale distributions, negative/unknown/partial cases, modalities, split/coverage/exclusion, original vs derived counts and imbalance. OME channel identities, order, units and transforms explicit; no silent channel merge or normalization. SVS extraction records actual level spacing, magnification as metadata, physical FOV and pixel resolution; inconsistent scale not silently pooled, qualified training projection explicit. When metadata supports, group acquisition institution/scanner/protocol/stain and assess domain shift with separate external holdout; missing information/external data disclosed, no external generalization claim. Dataset Card reuses versioned summary/manifest (not a third required file): provenance, licensing/usage constraints, cohort and split, taxonomy/policy/reference version, annotator/review protocol, uncertainty, preprocessing, metrics, exclusions, leakage checks and limitations. No PHI.

## 21. Review closure traceability
All ML.R01–R15 have proposed requirements in §20; not independently accepted or runtime qualified.
| Review package | Requirements | Gate / evidence |
|---|---|---|
| MRQ.1 | R01 | MED.R2/R3–5, AT.02–08/43 |
| MRQ.2 | R02 | MED.R2/R5/R11A–B, AT.15–16/38–39/43 |
| MRQ.3 | R03 | MED.R6, AT.09–12/44 |
| MRQ.4 | R04/R05 | MED.R2/R8, AT.19–20/45–46 |
| MRQ.5 | R06 | MED.R2/R9, AT.25/43/47 |
| MRQ.6 | R07 | MED.R9/R11A–B, AT.22–24/42/48 |
| MRQ.7 | R08 | MED.R8, AT.46 |
| MRQ.8 | R09 | MED.R8, AT.46 |
| MRQ.9 | R10–R15 | MED.R7–11, AT.47–49 |
| MRQ.10 | consolidated v1.1 | repeat independent design review and owner freeze; OPEN |
All 50 acceptance groups OPEN. AT.37–42/50 cover newly agreed slice formats. No claim of formal compliance with scientific reporting guidelines; these support design.

## 22. Additional design references
[NiBabel NIfTI](https://nipy.org/nibabel/nifti_images.html); [NIfTI qform/sform usage](https://nifti.nimh.nih.gov/nifti-1/documentation/nifti1fields/nifti1fields_pages/qsform_brief_usage/view.html); [pynrrd index ordering](https://pynrrd.readthedocs.io/en/stable/background/index-ordering.html); [pynrrd reading](https://pynrrd.readthedocs.io/en/stable/reference/reading.html); [NRRD specification](https://teem.sourceforge.net/nrrd/format.html); [CLAIM 2024](https://pmc.ncbi.nlm.nih.gov/articles/PMC11304031/); [Metrics Reloaded](https://www.nature.com/articles/s41592-023-02151-z).
