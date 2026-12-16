# MLF-AS-GAZ-UNIVERSAL2D-MEDICAL — Medical & Scientific Image Format Extension v1.0
Date: 2026-12-16. Branch: main. Reviewed baseline: 444151da329c6d1c3755b1eb0087e6a0db77e114.
Status: OWNER-REQUESTED SCOPE / DESIGN CANDIDATE / IMPLEMENTATION HOLD. Research Use Only; Assisted Only. This specification records the scope agreed in the project discussion, not runtime admission, clinical validation or an authorization to lift Feature Freeze.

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

Six format groups; DICOM SEG is an exchange object, not a generic source image. Existing BMP/WebP and video compatibility is preserved wherever currently supported. NIfTI and NRRD deferred, potentially 2D extraction only under separate approval. EDF/WFDB, ECG/EEG, 3D viewer, volumetric reconstruction/segmentation, PACS, EHR, clinical diagnosis, new user/registry systems, in-Desktop training, required GPU, PyTorch expansion and new AI model activation excluded. No full-slide annotation engine. Medical use cases: dermatology, ophthalmology, radiography, ultrasound, separate CT/MR slices, histology, cytology, microscopy and scientific raster data. No claim of suitability for clinical care.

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
Reuse existing SAM 2.1 Tiny/Small ONNX, MobileSAM, EfficientSAM FP32/INT8, GrabCut/Watershed to extent actually qualified/admitted in current release. No automatic admission of any currently held adapter. Reproducible per-model input normalization records model/version/hash, source plane, preprocessing/display settings if used, prompt and transform; no mutation of original. AI proposals require human confirmation and independent review. MedSAM, Cellpose, StarDist and any other model deferred to separate evidence-driven decision. Manual operation remains available on inference failure.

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
Candidates: tifffile, imagecodecs, pydicom, highdicom, pylibjpeg plus necessary codecs, openslide-python/native OpenSlide. Inventory before adoption; pin Python 3.12 compatible versions, hashes, license, vulnerabilities, platform binaries, package size and installation reproducibility. No mandatory Torch/VTK/GPU or new service. CPU/offline after provisioning, native macOS/Windows/Ubuntu, nonblocking Qt workers, progress/cancel, bounded decode resources, corrupt-file and malicious-size rejection, atomic staging/persistence, crash recovery, backup/migration and backward compatibility. Establish measured per-format limits and performance baseline before claiming SLA. Physical and packaged smoke are independent gates.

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
| MED.R12 | Final exact-SHA cross-platform and physical qualification | P0 |

Each increment: inventory, justified minimal scope, implementation only after admission, unit/integration/negative/regression tests, acceptance evidence pinned to SHA. P1 formats belong to target extension; may ship later only via explicit owner scope change. No activation of MED.R3+ before MED.R1 and MED.R2 admission. Until MED.R7 only synthetic/preverified deidentified fixtures. No production LIVE/training/clinical admission.

## 17. Definition of Done
All declared formats and mandatory controls evidenced; exact source/coordinate/bit-depth integrity and privacy admission verified in stated bounds; independent SEG and dataset consumer; deterministic patient/source split in verified cohort; approved-only SARA and immutable revisions; no open P0/P1 defects in approved scope; three OS Qt and packaged smoke, physical UAT, required fresh exact-SHA CI, updated docs and actual evidence manifest. Current release qualification remains separate; future research-only medical qualification does not certify clinical accuracy. No actual implementation or acceptance evidence is claimed by this document.

## 18. Technical references
[DICOM PS3.15 confidentiality](https://dicom.nema.org/medical/dicom/current/output/chtml/part15/sect_E.3.html); [pydicom](https://pydicom.github.io/pydicom/stable/); [highdicom SEG](https://highdicom.readthedocs.io/en/stable/seg.html); [tifffile](https://github.com/cgohlke/tifffile); [OME-TIFF specification](https://ome-model.readthedocs.io/en/latest/ome-tiff/specification.html); [OpenSlide](https://openslide.org/api/python/). These are design references, not evidence of qualified library versions.
