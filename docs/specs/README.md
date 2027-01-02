# Справочник ТЗ и архитектурных решений ML Factory

## ТЗ расширений Universal2D v2.1 · Document AI и Medical AI

[Основной документ и карта интеграции](universal2d-extensions-v2.1/README.md) · [OCR и документы](universal2d-extensions-v2.1/document-ai.md) · [TIFF, CT и DICOM SEG](universal2d-extensions-v2.1/medical-ai.md) · [Приёмка и трассировка](universal2d-extensions-v2.1/acceptance.md)

Проект от 02.01.2027 для согласования в `dev_branch`. Развивает §4.1 Foundation v2.0 и медицинское ТЗ v1.6 (историческое имя файла v1.4). Существующий релиз 1.0, Feature Freeze, форматы, код и условия допуска сохранены.

| Код решения | Наименование | Статус | Нормативный источник |
|---|---|---|---|
| **mlH915** | ML Factory Hierarchical Category Identity (H9–H15) | OWNER APPROVED / DESIGN FREEZE; runtime OPEN | [mlH915 v1.0](mlH915.md) |

Термин mlH915 применяется во всех новых ТЗ, API/DTO, FAS/GAZ и задачах интеграции, относящихся к иерархическому коду, детерминированному COCO ID и каноническому компилятору ML-индексов. Не является названием отдельной ML-модели или релиза.

Связанные ТЗ: [Annotation Studio v1.8](annotation-studio-v1.8.md), [Project Classification v1.7.1](project-classification-v1.7.1.md), [Data Server v1.0](data-server-v1.0.md), [Category Code Contract](data-server-v1.0-category-code-contract.md), [Training Class Mapping](data-server-v1.0-training-class-mapping.md).


[Data Server R0.5 — Project Work Registry & mlH915 bootstrap](data-server-v1.0-work-registry-r0.5.md) — design candidate; Java/Vaadin/PostgreSQL, demo seed, file/work status and review qualification.


## R0.6 — ML Data Factory v1.1 workflow baseline (2026-12-15)

[Consolidated R0.6 specification](data-factory-v1.1-r0.6.md) refines work identity/cycles/attempts, independent claim/decision, status projection, mlH915, Java/Vaadin/PostgreSQL and business acceptance. Candidate pending owner/DF-03/DF-04 freeze; historical r0.4 OpenAPI/DDL and desktop runtime unchanged.

## Universal2D — CV2D scope consolidation (2026-12-15)
[Universal2D R0–R12 consolidated specification](annotation-studio-universal2d-r0-r12.md) — owner-requested separate branch `Universal2D`; IMAGE_2D only. Preserves current v1.8, mlH915 and historical wire formats. Runtime gates remain OPEN until actual evidence. No merge into main before qualification.

Universal2D consolidated R0.2 (supersedes R0.1 draft): [specification](annotation-studio-universal2d-r0-r12.md) and [repeat technical review](../reviews/universal2d-technical-review-r0.2.md). Six IMAGE_2D profiles only; candidate contract decisions D01–D06 and A–F implementation gates; no automatic admission.

Universal2D R0.3 supersedes R0.2 and conflicting candidate semantics: [consolidated specification](annotation-studio-universal2d-r0-r12.md), [D0 logical authority contracts](../contracts/universal2d-d0-authority-r0.3.md). Final freeze conditional; no public wire/DB activation.

## Universal2D Medical & Scientific Extension v1.0 (2026-12-16)
[MLF-AS-GAZ-UNIVERSAL2D-MEDICAL — specification v1.0](annotation-studio-universal2d-medical-v1.0.md) — owner-requested next-stage scope, DESIGN CANDIDATE / IMPLEMENTATION HOLD; six format groups, IMAGE_2D only, Assisted Only / Research Use Only. Existing Universal2D R0.3, v1.8, mlH915, SARA-only, strict historical wire contracts, authority and Feature Freeze remain active. MED.R1–R2 require final baseline qualification and owner design admission before implementation. No current release expansion, LIVE or clinical admission.

## Universal2D Medical & Scientific Extension v1.1 (2026-12-16)
[Consolidated specification v1.1](annotation-studio-universal2d-medical-v1.1.md) supersedes medical v1.0 for future design only; owner-agreed eight format groups including NIfTI/NRRD P1 — native 2D Slice Extraction Only. ML.R01–R15 remediation requirements and AT.01–50; MED.R11A/R11B precede final MED.R12. DESIGN CANDIDATE / IMPLEMENTATION HOLD, repeat ML/architecture review and owner admission OPEN. Existing Feature Freeze, six IMAGE_2D ML profiles, SARA-only, Assisted Only, mlH915, strict wire schemas and Data Factory priority retained. No volumetric editing/export or clinical/LIVE admission.

## Universal2D Medical & Scientific Extension v1.2 (2026-12-16)
[Desktop / Server Responsibility Separation v1.2](annotation-studio-universal2d-medical-v1.2.md) — supersedes conflicting future scope in v1.1. Bounded native 2D Desktop only; heavy SVS/BigTIFF/NIfTI/NRRD processing deferred, future prepared planes/ROI subject to separate Data Factory admission; 3D research HOLD. TR.R0–R7 native pixel transition, LiteMedSAM sole RESEARCH_CANDIDATE, EfficientSAM INT8 RETIRED. Existing Feature Freeze and strict historical contracts unchanged. No runtime/server/DB/API activation.

## Universal2D — Final Product Direction v1.3 (2026-12-16)
[Final Product Direction & Professional Qualification v1.3](annotation-studio-universal2d-product-direction-v1.3.md) — OWNER-APPROVED PRODUCT DIRECTION: one professionally qualified IMAGE_2D platform for industrial, medical (Research Use Only) and scientific Computer Vision. Six profiles, one annotation/work/review pipeline, SARA-only, bounded native 2D formats, heavy sources DEFERRED, volumetric research HOLD, LiteMedSAM sole RESEARCH_CANDIDATE, EfficientSAM INT8 RETIRED. v1.2 scope and v1.1 applicable scientific requirements retained. Detailed architecture OPEN / implementation HOLD; current release, Feature Freeze and Data Factory priority unchanged.

## Universal2D — LiteMedSAM Adaptive ROI Research v1.0 (2026-12-16)
[Adaptive Source-Aware ROI Inference](annotation-studio-universal2d-litemedsam-roi-v1.0.md) — OWNER-AGREED research supplement to v1.3. Fixed 256 x 256 model input, reuse existing ROI engine, full-image vs adaptive native ROI qualification, ROI.R1–R8 OPEN. Multi-scale deferred; SARA-only, Assisted Only, Research Use Only, bounded IMAGE_2D and Feature Freeze unchanged. No product activation.

## Universal2D — MED.R2 design preparation R0.1 (2026-12-16)
[Design Freeze preparation](../qualification/universal2d-medical-design-freeze-r0.1.md) — baseline inventory, native pixel/storage/exchange candidate contracts, all 50 AT IDs reconciled (7 wholly deferred, 43 retained/narrowed/conditional), provisional resource trial limits. MED.R1, independent review and owner architecture freeze OPEN; no runtime admission or Feature Freeze waiver.

[MED.R2 Design Freeze RQ R0.2](../qualification/universal2d-medical-design-freeze-r0.2.md) — static architecture review, candidate native sample encoding with three SHA-256 reference vectors, SQLite/identity/version dispatch decisions, transition acceptance map. MED.R1 / independent review / owner freeze OPEN; no runtime admission.

[MED.R2 Design Freeze FINAL R0.3](../qualification/universal2d-medical-design-freeze-r0.3.md) — restricted standard NPY 1.0 preferred over custom NP1, actual isolated 3 vector / 14 negative / large plane smoke evidence; target environment, SQLite/exchange decisions, Final Seal, independent review and owner freeze OPEN. No runtime admission.

[Medical Implementation Admission R0.4](../qualification/universal2d-medical-implementation-admission-r0.4.md) — executable isolated NPY probe (3 positive / 24 negative / large plane local evidence), three-OS pinned target CI, logical native plane manifest and migration/exchange candidates. Final Seal, target results, independent acceptance and owner admission OPEN; no runtime change.

## Universal2D — Keypoints & Landmark Engineering R1 (2026-12-23)

[MLF-AS-UNIVERSAL2D-KEYPOINTS — ТЗ v1.4](MLF-AS-UNIVERSAL2D-KEYPOINTS-TZ-R1.md) — FUNCTIONAL SCOPE FROZEN (24.12.2026); KD.01–KD.06 + KGD.01–KGD.02 OWNER AGREED / G0 IN DEVELOPMENT (exit BLOCKED) / G1 HOLD; Geometry R9, seventh target profile KEYPOINT_DETECTION, six existing profiles and historical contracts unchanged. §14 engineering reliability review (version fence/migration, authority, native editing, dataset coverage and exact-SHA admission); §13 native editor, versioned facial landmark schemes (5/68/468/478), manual observable facial action attributes and dense-point budget trial; contract/semantic inventory, retained exact-SHA regression evidence, real reviewed fixture and independent design review required; no runtime admission.

## План расширения после Universal2D 1.0

[Общее ТЗ v2.0, §4.1 — OCR, ANPR, Document AI и Audio](annotation-studio-universal2d-foundation-final-v2.0.md#41-ocr-anpr-document-ai-audio). План от 28.12.2026 охватывает распознавание текста и госномеров Казахстана, структуру документов, разметку звука и речи. Реализация открыта для последующего согласования. Действующие критерии приёмки 1.0 сохранены.
