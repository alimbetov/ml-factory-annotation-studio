# Project Classification & Taxonomy — нормативное дополнение v1.7.1
Дата: 13.12.2026. Статус: REQUIREMENTS BASELINE; не отчёт об исполнении. Дополняет [ТЗ v1.7](annotation-studio-v1.7.md), [v1.6](annotation-studio-v1.6.md), [LIVE Exchange v1.6](../contracts/live-exchange-contract-v1.6.md) и Package v2. Не изменяет существующие wire schemas без отдельной версии. Согласовано направление владельцем: загружать классификатор согласно проекту и привязывать к материалу при аннотировании. Структура, форматы и приоритеты ниже — инженерное предложение.

## 1. Разделение понятий и приоритеты
**Project Taxonomy / Classifier Dictionary (P0)** — авторитетный справочник понятий, иерархия, стабильные ID, допустимые значения/атрибуты, правила применения, версии и mapping в COCO. Не является ML-моделью. Доступен при выборе проекта и до начала аннотирования.
**Classification Model (P1, optional)** — подключаемая inference-модель проекта (image-level или ROI/mask-level), предлагает классы из строго заданной версии справочника. Не является источником taxonomy, не заменяет SAM и ручное решение. Не блокирует P0, если справочник и ручная классификация полностью работают. Accuracy требует отдельной квалификации по размеченному независимому набору, не обещать точность по наличию модели.
SAM/GrabCut/EfficientSAM/MobileSAM отвечают за геометрию; аннотатор определяет семантику, classifier model может предложить Top-K, человек подтверждает.

## 2. Режимы получения
LIVE: авторизованный Project Context содержит taxonomy ID/version/digest, разрешённые versions и reference; получить immutable snapshot через согласованный API. Использовать existing /v1/projects/{projectId}/context; отдельная version-specific read операция лишь при согласовании OpenAPI, не объявлять существующим endpoint. Сервер — authority; локальный JSON не замещает LIVE taxonomy. Импорт внешнего справочника — роль PROJECT_ADMIN через согласованный server intake, не обход GUI.
MOCK: project-specific fixtures с различающимися ID и версиями, реальный download/parse/validate/cache adapter; можно тестировать version conflict и invalid checksum. Отдельные демонстрационные проекты. MOCK не выдавать за LIVE.
LOCAL: пользователь создаёт/импортирует справочник из JSON (P0) либо CSV (P1, строгий mapping hierarchy/attributes); preview diff и validate before activate. Локальное редактирование создаёт новую версию, не изменяет старую. Adoption в LIVE через явное согласование ID и повторную валидацию. Не использовать произвольный COCO category_id как глобальную identity.
Pinned snapshot хранится локально для offline policy; refresh лишь загружает новую версию, не меняет существующие привязки.

## 3. Формат справочника (логический contract, schema separate)
TaxonomySnapshot: schemaVersion, projectId, taxonomyId, taxonomyVersion, displayName, locale, categories, attributeDefinitions, materialRules, modelCompatibility (optional), declared digest via authoritative context.
Category: categoryId (stable within taxonomy), code, name, parentId (nullable), cocoId (positive integer unique within version, nullable only for non-exportable grouping nodes), scope (MATERIAL / INSTANCE / BOTH), assignable, active, synonyms, description, example references, required attribute references. Retired IDs not reused or silently renamed; display label changes versioned.
AttributeDefinition: attributeId, name, applicable class/scope, type (enum/bool/int/decimal/text with constraints), required, allowed stable option IDs, range, cardinality. Unknown values distinct from not applicable. Optional locale aliases do not alter identity.
MaterialRules: permitted classification schemes per task/media, material cardinality, allowed instance class predicates, negative-image policy, inheritance policy; no assumption every image has exactly one class.
Validation: supported schema, scope identity, expected size/hash of exact bytes, bounded JSON/UTF-8, duplicate keys forbidden, unique IDs/codes/COCO mappings, no dangling/cyclic hierarchy, valid assignability/attributes/cardinality, no ambiguous label-based auto-match. Cache only after validation. Missing/tampered/incompatible taxonomy blocks new bound annotation and outgoing freeze; earlier revisions remain read-only/available subject to permissions.

## 4. Binding and domain invariants
MaterialContextBinding: mode + server/tenant/project/user scope, source ID/version/SHA (or local ID), task ID/contextVersion, taxonomyId/version/digest, bindingId, actor/time. Source-level binding assigned when downloaded/imported into project or explicitly selected from allowed task taxonomies; no implicit default across projects. Canonical binding pins exact image ID/version/hash; derives from source/video frame and can differ only by explicit rebind/review. Frames inherit context; derived canonical and augmentation inherit taxonomy and material classification only where semantically valid; transform does not infer changed labels.
MaterialClassificationRevision: immutable classification of whole material/image/frame, bound to exact image/version/hash + taxonomy binding; may contain multiple allowed category IDs, typed attribute values, classification status, actor, evidence. For video, source-level metadata may be inherited by frames with explicit provenance; frame-level disease/defect is not assumed from source-level label. Negative images only if allowed by project policy and explicitly confirmed.
AnnotationInstance: stable instanceId, exact geometry, categoryId from pinned snapshot, attributes, optional suggestion provenance. Instance has one COCO-exportable semantic category when project is instance segmentation; other semantic tags/attributes in metadata. Geometry and category are distinct; selecting a category for a new polygon does not relabel an existing object. Explicit reclassify selected object creates edit/revision and invalidates QC/outbox eligibility as appropriate. Same revision cannot contain foreign category IDs. Material-level category is not automatically copied to every object.
AnnotationRevision: exact image hash, immutable taxonomyId/version/digest + bindingId + exact MaterialClassificationRevision (if required), instance IDs/classes/attributes, actor/revision. Existing legacy unbound annotations remain unbound until explicit mapping/review. Do not map class-1/class-2 by name or numeric ID. Old revision, package and receipt unchanged after taxonomy refresh, reclassify or rebinding.
If project/task restricts classes, validate material and instance assignment against rules. Unknown/uncertain requires explicit unresolved status or an allowed UNKNOWN category with project-defined semantics; unresolved required classification blocks QC/freeze. Background is not a disease/defect class unless policy defines it.

## 5. User interface
CUI-02 Projects: display current taxonomy name/version/status, allowed snapshots, download/refresh and hash verification. Cannot use incompatible project context.
CUI-18 Classifier Manager (new P0 route): tree/search/filter, class code/name, description, positive/negative examples if authorized, material/instance scope, required attributes, version diff, import preview (LOCAL), download status, cache, read-only LIVE. Do not silently remove active binding.
CUI-04/05 Incoming/Intake: taxonomy required by task, material assignment controls (if policy allows), display binding state UNBOUND / BOUND / STALE / CONFLICT. Batch binding only exact same permitted context; per-item result. 
CUI-06 Workspace: columns material label/status, taxonomy version, binding, review status; explicit Change binding opens conflict/diff screen.
CUI-09 Annotation: left source/frame, center Canvas, right project Class Palette (tree/search/recent), Material Classification panel (image-level tags/attributes), Instance Classification panel (selected object, class and attributes), explicit Apply class/reclassify, display version and unresolved labels; optional AI Class Suggestions (P1). Class assignment and geometry edits save atomically in revision. Selected class must match exact object in list/canvas; unknown/invalid selection visibly blocked.
CUI-11 QC: per-item taxonomy hash, binding/context, material cardinality, instance class, typed attributes, hierarchy rules, required fields, category mapping, model suggestion provenance. Blocking issues and exact field errors.
CUI-12 Outgoing: show taxonomy ID/version/hash, material classification and class counts, COCO category mapping, preview metadata; no publish for unresolved/foreign category. CUI-15 conflict: version diff by stable IDs, retired/missing classes, explicit mapping and reviewer reapproval. No automatic migration by label.
Class examples in this document are illustrative only, not a clinically validated plant disease taxonomy.

## 6. ML classifier model (optional P1)
Project model registry descriptor: modelId/version, artifact digest, runtime/engine version, input spec (RGB/size/normalization/ROI or mask crop, padding), output class-index mapping to exact taxonomy version/digest, supported scope, license, evaluation provenance, manifest signature/trust policy. Download through authorized gateway, verify size/hash and supported safe format before activation. Prefer ONNX Runtime CPU, approved artifact type and bounded subprocess; no arbitrary scripts/pickle or untrusted code. Weights separate; no automatic network or user data transmission during inference.
Inference result includes top-K class IDs, scores with documented semantics, model version/hash, exact image SHA/ROI/mask digest, preprocessing version and prediction ID. Scores not calibrated confidence unless validated. Reject stale geometry/image/taxonomy, missing model mapping, out-of-range class index, failed runtime. Manual annotation always available. Human accepts/rejects/changes suggestion explicitly; save accepted category + original proposal and actor. No automatic class assignment or review. Thresholds/top-K/calibration/class accuracy subject to project-specific validation. Evaluate per-class precision/recall/F1, confusion matrix, unknown/abstention and latency on held-out groups; separate from SAM geometry accuracy.
Model mapping not inferred from class labels or output order. Model update cannot alter prior decisions. No automatic model training in client.

## 7. Data exchange
COCO categories: use stable snapshot mapping to integer category_id, name/supercategory. Instances reference mapped category_id. Material-level classification, hierarchy, typed attributes, taxonomy snapshot identity, binding, classification revision and suggestion provenance go in versioned metadata/annotation semantic overlay; do not encode material tags as fake bboxes or segmentation instances. Multi-label image classification training adapters consume material classification separately, not ambiguous COCO tags. Exact snapshot or authorized immutable ref must be available to server; validate mapping and digest server-side. Existing v2 package schema cannot silently change; new metadata schema and consumer qualification before LIVE. Rebinding or reclassifying after freeze creates new revision/key/package, old receipt immutable. Server receives authoritative context and validates all class IDs and attributes, not trusting client approval.
LIVE API contract extension: Project Context exposes permitted taxonomy descriptors + compatibility and rules; optional versioned taxonomy read/model manifest operations subject to D5 formal OpenAPI. No invented deployed URL.

## 8. Implementation order
| Increment | Scope | Priority |
|---|---|---|
| TAX-R1A | Snapshot schema/parser, immutable cache, distinct MOCK project taxonomies, invalid hash/schema/scope tests | P0 |
| TAX-R1B | Classifier Manager, project download/import and version preview | P0 |
| TAX-R2A | Material/source/canonical binding, revisioned whole-image labels and typed attributes | P0 |
| TAX-R2B | Integrate editor palette, instance classification, explicit reclassify, geometry save parity | P0 |
| TAX-R3 | QC + per-image v2 package mapping + version conflicts, legacy migration/adoption | P0 |
| TAX-RQ | Actual GUI/negative tests and server contract qualification with previous CUA/AC | P0 |
| CLS-R1 | Optional approved model descriptor/download/local CPU Top-K and human acceptance | P1 |
| CLS-RQ | Real inference + independent quality/latency/model mapping qualification | P1 |

Place TAX-R1A/R1B before final CLIENT-R1B.4, TAX-R2A/R2B before completion of R1C.1, TAX-R3 before R1C.2 admission. Do not declare full P0 if taxonomy binding is missing. Existing R1A/R1B/R1C partial code remains subject to qualification.

## 9. Acceptance (new 15 gates; PLANNED, additive)
| ID | Evidence |
|---|---|
| TAX-AC01 | Two projects load distinct authorised taxonomy snapshots; cross-project selection rejected |
| TAX-AC02 | Tampered hash/size, malformed JSON, duplicate keys/IDs, cycle and invalid COCO mapping blocked |
| TAX-AC03 | LOCAL import preview creates new version, no historical mutation; LIVE unauthorized import rejected |
| TAX-AC04 | Restart/offline loads exact pinned snapshot only per policy; missing snapshot blocks new annotation |
| TAX-AC05 | All four origins bind permitted taxonomy to exact source/canonical version/hash, preserve video and derivative lineage |
| TAX-AC06 | Material-level single/multi-label and typed required attributes validated under policy |
| TAX-AC07 | Multiple objects on one image have independent permitted classes; reclassify creates revision |
| TAX-AC08 | Foreign/retired/unassignable class, missing field and invalid value block QC/freeze |
| TAX-AC09 | Refresh v2 leaves v1 binding/revision untouched; explicit mapping and re-review only |
| TAX-AC10 | Legacy class-1/class-2 not silently mapped; preserve old data and force explicit adoption |
| TAX-AC11 | COCO category mapping exact; material labels and attributes in metadata, not fake geometry |
| TAX-AC12 | Frozen package and receipt unchanged after reclassify; new revision requires new package |
| TAX-AC13 | Actual physical UI flow, selection/object palette/QC errors, keyboard, no stale result |
| CLS-AC01 | Optional actual CPU inference, model/checkpoint/taxonomy/output mapping checks, stale ROI rejection, human decision provenance |
| CLS-AC02 | Optional independent group-held-out classification quality report and measured latency; no accuracy claim from smoke |

13 TAX P0 gates plus 2 CLS P1 gates. Existing AC-01–76 and CUA-01–30 remain. P0 now includes new CUI-18 route (17 mandatory + Dashboard optional = 18 routes total). No gate PASS by authoring.
Open decisions: actual project taxonomy schemas, domain-specific class definitions/cardinality/attributes, allowed taxonomy assignment rules, authorized model artifact format/registry and accuracy thresholds, formal metadata schema and server API. Examples not approved domain labels. Implement mock using synthetic classes first; no clinical claims.


## mlH915 — owner-approved identity design (2026-12-15)

Normative decision: [mlH915](mlH915.md). New explicitly negotiated H9_333_V1 classifiers derive positive COCO IDs from the full nine-digit code, and class_rank from ascending full codes in the pinned training scope. H9_2223_V1, H12_3333_V1 and H15_33333_V1 are reserved, not admitted. Earlier assigned-COCO-ID examples and existing runtime rules remain historical only; the new decision supersedes them for new mlH915 profiles. No silent recoding of existing snapshots/packages, no API/schema/runtime change or LIVE admission in this documentation revision. Qualification OPEN.
