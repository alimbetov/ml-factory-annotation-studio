# MLF-AS-UNIVERSAL2D-FOUNDATION-FINAL — Техническое задание v2.0

**Статус:** CONSOLIDATED FOUNDATION SPECIFICATION / OWNER REVIEW OPEN / IMPLEMENTATION GATES UNCHANGED.
**Ревизия:** v2.0, 2026-12-16. **Reviewed source baseline:** `94b1856c3e81b88de9360491ef2441dfd1973230`.
**Продукт:** ML Factory Annotation Studio Universal2D.
**Область:** единая архитектура инженерной подготовки обучающих данных для двумерного Computer Vision.

## 1. Цель, нормативность и границы

Цель — получать воспроизводимые, независимо проверенные, пригодные для явно квалифицированных ML-потребителей наборы данных, сохраняя единое ядро для промышленного, медицинского, научного и других применений IMAGE_2D. Не требуется реализовать все возможные задачи CV сейчас. Требуется не закладывать несовместимые с ними ограничения в базовые контракты и не обещать расширение без проверки.

Результат продукта — не отдельная маска, а проверяемый материал, точная версия аннотации, подтвержденная семантика задачи и, после отдельного допуска, неизменяемый обучающий dataset с lineage, split и target evidence.

Документ консолидирует инварианты и критерии допуска; не заменяет детальные wire/schema contracts, не вводит новую версию формата обмена, DDL, сущности, UI, модели или пакеты реализации. Авторизована подготовка документа; его нормативная редакция и будущие расширения подлежат явному утверждению владельцем. Наличие документа или зеленого CI не является таким утверждением.

- [AGENTS.md](../../AGENTS.md): только `alimbetov/ml-factory-annotation-studio`, `main`, exact SHA, non-force expected-SHA lease, Feature Freeze, запрет несогласованного расширения.
- [Universal2D R0–R12 / R0.3](annotation-studio-universal2d-r0-r12.md) — детальные требования шести профилей; [D0 authority](../contracts/universal2d-d0-authority-r0.3.md) и [MOCK v3/v3.1](../contracts/universal2d-submission-v3-mock.md) — существующая семантика политики, доказательства и обмена.
- [Product Direction v1.3](annotation-studio-universal2d-product-direction-v1.3.md) — утвержденное продуктовое направление. [Medical v1.2](annotation-studio-universal2d-medical-v1.2.md), [IA R0.4](../qualification/universal2d-medical-implementation-admission-r0.4.md), [Medical/Scientific v1.4](annotation-studio-universal2d-medical-scientific-v1.4.md) — отдельные условия допуска нативных материалов; v1.4 остается candidate.
- [Storage R1.3](universal2d-storage-architecture-r1-r12.md) — нормативный источник по миграции хранения; [Storage RQ](universal2d-storage-design-rq.md) — supporting design/evidence, не утвержденная физическая схема.
- [Dataset Recipe R1](../qualification/universal2d-dataset-recipe-r1.md), [Dataset dual-file R1](../contracts/dataset-dual-file-exchange-r1.md) — разделение legacy и candidate, immutable snapshot и delivery.
- [Quality Governance](../qualification/universal2d-quality-governance.md), [Model Rationalization](../qualification/universal2d-model-rationalization.md) — политика Assisted Only и активное портфолио.
- [LIVE v1.6](../contracts/live-exchange-contract-v1.6.md), [Data Factory foundation](data-factory-foundation-r1.md) — отдельный серверный контур, не разрешение на его реализацию или изменение из Studio.

При конфликте сохраняются утвержденные узкие контракты, исторические версии и все более строгие действующие gates. Владелец отдельно согласовывает конфликт; запрещено молча расширять scope или ослаблять ограничения. Этот документ не отменяет ни одного предыдущего acceptance gate.

### 1.1. Уровни расширения

| Уровень | Назначение | Политика |
|---|---|---|
| L1 Foundation | Material, Geometry, Taxonomy, Task Policy, Revision, Storage, AI, Review, Dataset, Exchange | Стабильное единое ядро; текущая инженерная квалификация |
| L2 Extension | Новые task profiles, форматы, проекции, модели | Согласованный минимальный extension contract; отдельный допуск |
| L3 Domain | Industrial, medical, scientific, agriculture, remote sensing, documents | Domain/task policy и квалифицированные форматы; не отдельные продукты |

Модульный монолит Python/PySide6/SQLite с существующими ONNX adapters. Не создавать второй редактор, отдельную БД, файловый движок, классификатор, Work Registry, систему review или Dataset Registry. Не вводить универсальный plugin framework, EAV/JSON-blob вместо строгих контрактов, новые зависимости, поля/таблицы или DTO без бизнес-сценария, инвентаризации и owner admission. Data Factory Java/Vaadin/PostgreSQL/RustFS — отдельно управляемый контур. Не реализовывать серверные функции в Desktop.

### 1.2. Статусы и доказательства

IN_SCOPE — утвержденный функциональный объем, не доказательство готовности; IMPLEMENTED — код существует; CANDIDATE — проектный или изолированный контракт; QUALIFIED — доказан ограниченный сценарий на точном SHA; ADMITTED — явное решение после применимых gates; FUTURE — не активируется; HOLD/LOCKED — запрет перехода. Не приравнивать draft, технический receipt, review approval, dataset freeze и training admission.

В текущем runtime authoritative SQLite BLOB v7 и отдельная MOCK authority; CAS Primary LOCKED. 6 существующих профилей (classification — два режима) имеют разную степень интеграции. Keypoints и Panoptic — FUTURE в этом проекте ТЗ; не расширяют текущие шесть профилей. Нативная medical/scientific плоскость — отдельный design/implementation HOLD. LIVE, human pilot, physical UAT и final release не считаются закрытыми по наличию кода.

## 2. Сквозной жизненный цикл и границы ответственности

```mermaid
flowchart TD
    S[Authorized source] --> M[Material admission and canonical preparation]
    M --> A[Manual or AI-assisted annotation]
    A --> Q[Task-aware QC and immutable revision]
    Q --> O[Outbox and technical receipt]
    O --> R[Independent review]
    R -->|rework| A
    R -->|approved| P[Approved pool]
    P --> D[Frozen recipe and group split]
    D --> T[TRAIN-only admitted SARA]
    D --> E[Task-specific projection]
    T --> E
    E --> X[Immutable ZIP and summary]
    X --> C[Independent ML consumer and training admission]
```

Reviewer проверяет именно полученную ревизию, не локальный текущий draft. SARA требует подтвержденного родителя, TRAIN eligibility и отдельной проверки потомка; схема не снимает существующий запрет SARA для новых CV2D recipe snapshots. Все операции сохраняют project/user/authority scope. SQLite workspace, shared MOCK authority и future LIVE authority — отдельные области владения; локальные байты и SHA не дают разрешения доступа.

## 3. Десять фундаментальных контрактов

Номера FC.01–FC.10 — идентификаторы требований и трассировки, не новые пакеты разработки, компоненты или таблицы. Для каждого: инварианты, extension boundary, evidence и stop conditions.

### FC.01 — Universal Material Contract

**Назначение:** неизменяемая идентичность двумерного материала независимо от формата и физического хранения.

- FC.01.1: исходные байты (Original), рабочее представление (Canonical) и результат преобразования (Derived) имеют различимые роли, размер/хеш, source/version и связь с родителем. Material/asset identity не равна SHA; одинаковые байты не объединяют разные задания или семантику. Для видео сохраняются точная идентичность исходника, frame selection и PTS; hash исходного видео не считается hash кадра.
- FC.01.2: фиксировать W/H, encoding, dtype, channels и точную ориентацию в соответствующем версионированном контракте. Legacy RGB/raster и его исторические байты не перекодировать; thumbnail, preview и AI tensor не заменяют canonical. Система координат задается FC.02.
- FC.01.3: для будущих native planes сохранять точные stored values, dtype, layout, spatial geometry, calibration/quantitative mapping, validity/invalid pixels, selection/decoder provenance, если применимо. Не придумывать spacing/units/calibration. Display window/normalization и inference preprocessing отделять от identity нативной плоскости.
- FC.01.4: проверять формат, размер/ресурсы, разрешение и privacy до допуска материала. Будущие TIFF/DICOM и другие источники — только по ограничениям Medical v1.2/v1.4 и IA/TR; не заявлять native support по PNG-производной. Prepared external plane не доказывает локальный replay отсутствующего parent. Multispectral, georeferenced, large/tiled and paired materials требуют отдельных требований; не активируются этим документом.
- FC.01.5: исходник, canonical и provenance доступны авторизованным потребителям через согласованный accessor; отсутствие обязательного содержимого блокирует последующую операцию.

**Переиспользование:** `material_contract.py`, `images.py`, `video.py`, `source_preparation.py`, `cv2d_source_provenance.py`, [Medical/Scientific](annotation-studio-universal2d-medical-scientific-v1.4.md).

**Приемка:** exact bytes/size/digest, valid dimensions, frame replay, lineage, negative cases swapped source/frame, invalid bounds, tamper. Будущие dtype/geometry/privacy/quantitative gates отдельны. Новый источник не требует нового Work Registry; возможность доказать только при квалификации конкретного источника.

### FC.02 — Universal Geometry Contract

**Назначение:** единая геометрическая семантика от канонического материала до обучения.

- FC.02.1: legacy pixel-edge domain [0,W] × [0,H], occupied cell [x,x+1) × [y,y+1), origin и оси согласованы с действующим R0.3. Для будущих точечных типов отдельно определить pixel-center/edge convention и преобразование; не смешивать их неявно. GUI zoom/pan и native physical coordinates не являются persisted pixel coordinates.
- FC.02.2: Polygon/RLE — существующая authoritative geometry; при наличии authoritative RLE она определяет raster truth. Сохранять holes, disconnected components, instance IDs, overlap и точные маски. AABB и OBB — вычисляемые проекции, а не второй редактируемый источник истины. Semantic class map — task-specific projection; ignore не равно background, порядок отрисовки не устанавливает precedence.
- FC.02.3: OBB сохраняет существующий minimum-area enclosure, четыре упорядоченные точки, [0,90) axis-angle modulo 90, детерминированные ties и правило near-square. Не выдавать minimum-area enclosure за направленный pose/heading. Никакого самостоятельного OBB editor без нового решения.
- FC.02.4: все crop/tile/rotate/flip операции используют согласованный transform и выходную размерность; не молча обрезать или переносить targets, не создавать синтетическое подтверждение новой области. Mask/label map interpolation — nearest-neighbor, если resize разрешен соответствующим target contract; не переинтерпретировать RLE.
- FC.02.5: расширять геометрию только версионированным strict typed contract; неизвестный тип не превращать в пустую/negative аннотацию. Legacy reader/consumer не должен молча принимать неподдерживаемую геометрию.

| Представление | Роль | Состояние |
|---|---|---|
| Polygon / Binary Mask / compressed RLE | Existing authoritative instance geometry | RETAIN |
| AABB / OBB | Derived from authoritative geometry | IN_SCOPE |
| Semantic index map | Derived per task | IN_SCOPE |
| Keypoint / landmark set | New explicit authoritative point evidence | FUTURE |
| Panoptic segment map | Derived only from sufficient reviewed thing/stuff evidence | FUTURE |

**Keypoints extension boundary (design only):** stable landmark identity and order, category-specific versioned definitions, per-instance association, coordinate convention, visibility/occlusion/unknown/not-labeled distinctions, supervision mask, optional skeleton graph and left/right flip permutation. Review source points explicitly; mask vertices or centroids cannot serve as true anatomical landmarks. Crop/transform must preserve or explicitly invalidate visibility and supervision. Future COCO/YOLO Pose visibility conversion separately specified; no forced skeleton for arbitrary landmarks.

**Panoptic extension boundary (design only):** policy-bound thing/stuff meaning, stable distinct thing instances and stuff regions, exactly one segment per supervised pixel, explicit void/ignore/crowd rules, deterministic segment IDs, class mapping and declared conflict resolution. Reuse existing masks and semantic logic only where sufficient; review uncovered regions and conflicts; never fabricate stuff or choose overlap winner by z-order. ID map and segments metadata must agree exactly. Distinguish source annotation from derived panoptic projection.

**Переиспользование:** `geometry.py`, `cv2d_geometry.py`, `cv2d_preview.py`; [R0.3 CV.2–CV.6](annotation-studio-universal2d-r0-r12.md).

**Приемка:** independent oracle на borders, holes, disconnected/single-pixel masks, overlaps, rotations, degenerate geometry, round-trip and transform replay. Для future — независимые point/visibility и panoptic map/segments oracles до admission.

### FC.03 — Universal Taxonomy Contract

**Назначение:** одна проектная версионируемая mlH915 taxonomy для всех совместимых задач.

- FC.03.1: сохранять `category_code` строкой с ведущими нулями, `category_title` из pinned taxonomy, действующие hierarchy/assignability, MATERIAL/INSTANCE/BOTH, cardinality и typed attributes. Не заменять code внешним compact index или DB surrogate; соблюдать действующий numeric code profile и schema.
- FC.03.2: revision и task policy pin exact taxonomy version/hash; изменения создают новую версию, не переименовывают историю. Перед admission проверять membership, scope, активность/допустимость и соответствие title; не исправлять ошибочный title эвристически.
- FC.03.3: ML class indices, COCO category_id и semantic background/ignore — versioned task projections. Старые mapping bytes и offsets не менять.
- FC.03.4: для Keypoints landmark definitions/order/skeleton, для Panoptic thing/stuff semantics задаются будущим явно согласованным policy/taxonomy extension, не второй taxonomy. Не добавлять поля в существующий strict wire до отдельного решения.

**Переиспользование:** `mlh915.py`, `project_taxonomy.py`, `typed_attributes.py`, `training_class_mapping.py`, [mlH915 schema](../contracts/project-taxonomy-mlh915-2.schema.json).

**Приемка:** leading zeros, unknown/foreign/unassignable code, title mismatch, old taxonomy replay, MATERIAL-only vs INSTANCE labels, deterministic class mapping, version pin negative tests.

### FC.04 — ML Task Profile Contract

**Назначение:** task profile определяет, что означает корректная разметка и достаточное обучающее доказательство, отдельно от domain и формата.

| Profile | Target | Особая семантика | Admission boundary |
|---|---|---|---|
| CLASSIFICATION | Single-label / Multi-label | Positive/negative/unknown, coverage and scope | IN_SCOPE |
| OBJECT_DETECTION | AABB | Complete object coverage or explicit reviewed negative | IN_SCOPE |
| INSTANCE_SEGMENTATION | Polygon/RLE masks | Distinct instance, topology, complete coverage | IN_SCOPE |
| SEMANTIC_SEGMENTATION | Indexed class map | union/reject/ignore, reviewed background | IN_SCOPE |
| ANOMALY_DETECTION | Condition / optional pixel truth | Normal-only fit, unknown excluded, scoped defect | IN_SCOPE |
| ORIENTED_BOUNDING_BOX | Minimum-area oriented rectangle | Deterministic derived OBB, not directed pose | IN_SCOPE |
| KEYPOINT_DETECTION | Named point targets | Visibility, correspondence, supervision | FUTURE |
| PANOPTIC_SEGMENTATION | Segment ID map and metadata | thing/stuff, unique pixel assignment, void | FUTURE |

- FC.04.1: использовать существующий authority-approved policy SHA, domain, guideline, class scope, facts, QC, exact evidence set. Не добавлять future profile в активный `PROFILES` или selector, schema enum, review, export.
- FC.04.2: одна immutable canonical revision может иметь несколько разных policy evidence entries, включая один и тот же profile с разным scope. Не копировать evidence из старой ревизии. Preview/candidate ready не равен review или training eligibility. Omitted policy = NOT_EVALUATED. Blocked intended policy не удалять молча; действующий atomic submitted evidence set сохраняется.
- FC.04.3: geometry N/A для task, где она не обязательна, не равна NEGATIVE. Partial/unknown/unreviewed не превращаются в background/negative. Для anomaly normality независима от наличия non-defect objects.
- FC.04.4: новый профиль требует явного task definition, допустимой geometry, typed target semantics, coverage rules, transform behavior, QC/review, split stratification, export/independent consumer, compatibility tests. Предварительно оценить минимальное изменение существующих контрактов, не обещать нулевую миграцию.

**Переиспользование:** `cv2d_task_policy.py`, `cv2d_policy_authority.py`, `cv2d_revision_draft.py`, `desktop/cv2d_task_dialog.py`; [D0](../contracts/universal2d-d0-authority-r0.3.md).

**Приемка:** шесть профилей и оба classification modes; negative/stale/policy mismatch/multi-policy checks; actual Qt → exact submission → independent MOCK review; затем отдельно FC.09/10 training admission. Future profile rejected until explicit activation.

### FC.05 — Revision & Provenance Contract

**Назначение:** воспроизводимая цепочка от источника до утвержденной аннотации и производных материалов.

- FC.05.1: immutable revision identity binds project/user, material, exact canonical bytes/hash, geometry/attributes, source lineage, taxonomy and policy evidence; сохранять различие exact serialized bytes и normalized semantic digest по D0. Не включать будущий receipt в pre-submission hash.
- FC.05.2: сохранение нового draft, rework и approval не переписывают прежний артефакт; review/receipt указывают точную отправленную ревизию, включая manifest/archive identity. AI provenance при применении содержит model/artifact identity, input binding and prompt/context в объеме действующего контракта.
- FC.05.3: Source-Aware ROI Augmentation (SARA) — единственная согласованная augmentation policy Studio. Legacy/исследовательские операции не получают новый допуск. Фиксированная output dimension, verified original/source/parent, exact ROI transform, полное соответствие targets, новое evidence при появлении контекста. TRAIN-only и independent approved parent/child; не распространять legacy admission на CV2D v3/v3.1/recipe.
- FC.05.4: экспорт и восстановление должны сохранять историческую идентичность, replay и отказ при tamper. Native decoder/quantitative manifest и future point/panoptic lineage — отдельные версионированные расширения.

**Переиспользование:** `cv2d_source_provenance.py`, `cv2d_revision_draft.py`, `sara.py`, `restore_provenance.py`, [MOCK submission v3/v3.1](../contracts/universal2d-submission-v3-mock.md), [SARA local MOCK](../qualification/sara-local-mock.md).

**Приемка:** historical exact byte replay, wrong parent/ROI, swapped revision, stale approval, invalid augmentation, SARA leakage and tamper denials. New context cannot inherit verified labels automatically.

### FC.06 — Universal Storage Contract

**Назначение:** разделение business metadata и тяжелых неизменяемых бинарных объектов без изменения пользовательской семантики.

- FC.06.1: сегодня SQLite BLOB authoritative; целевое после допуска — existing SQLite metadata + scoped Local CAS. Использовать существующие ContentStore/WorkspaceContent, no second engine. SHA-256 + verified size + role + authorized scope; no global cross-project dedup or hash-based authorization. Small structured immutable payloads могут оставаться в SQLite.
- FC.06.2: read/stream/materialize bounded, verified exact bytes; reject traversal/symlink/junction, wrong scope, tamper and missing required object. Не выносить все BLOB формально. No zeroblob sentinels; no absolute persisted CAS paths or public DTO changes.
- FC.06.3: полная инвентаризация всех readers/writers, BLOB roles, dynamic SQL, indirect access, GUI/jobs, authority/backup/retention. Каждому disposition RETAIN/ADAPT/BLOCK/DEFER или обоснованный non-consumer; exact blob/site, role, authority and regression. AST scan PASS ≠ semantic closure.
- FC.06.4: version fence перед mutable open; workspace v7 и MOCK authority v0 отдельно. Candidate root защищен от old binaries по отдельно квалифицированному контракту; application marker сам по себе не OS isolation. Legacy untouched until owner-approved cutover.
- FC.06.5: сначала полная проверенная object set, затем short metadata transaction, durable operation identity, idempotent recovery и reconciliation COMMIT_UNKNOWN. Existing per-digest journal не равен business commit; reuse jobs/intake/outbox/receipt/delivery identities до предложения новой структуры. No automatic GC and no deletion of uncertain orphan.
- FC.06.6: consistent DB snapshot + exact required object set + protected journals, scope-aware restore to fresh root; authority restore отдельно. Existing SQLite-only status не считать полным restore. Process-exit evidence не доказывает power-loss durability.
- FC.06.7: измерять identical workloads 1/10/25 GiB, 10k references, cold/warm p50/p95, peak RSS, physical bytes, backup/restore RTO, disk reserve. Existing 80/90% warning/critical, 512 MiB+estimate reserve не ослаблять; 256 MiB CAS object cap несовместим с частью допустимого диапазона 512 MiB archives — P0 design/qualification finding, не разрешение менять лимиты. Role-compatible bounds to be approved. Не придумывать SLA.
- FC.06.8: minimal schema delta only after complete inventory; no new registry/table without proof. R2-RQ.1–8 остаются единственным текущим storage qualification stage. PKG.03/ST.R5 LOCKED; migration and heavy BLOB retirement require separate owner gates G0–G5. No stale rollback after new authoritative writes.

**Переиспользование:** [Storage R1.3](universal2d-storage-architecture-r1-r12.md), [Storage RQ](universal2d-storage-design-rq.md), `content_store.py`, `workspace_restore.py`, `storage_inventory.py`.

**Приемка:** exact-tree and independent semantic closure, role coverage including existing `cv2d_policy_versions.payload`, version fence, business atomicity, three-OS filesystem/process recovery, byte parity, resource thresholds, physical schema and owner admission. P0 findings remain OPEN until evidence, no migration authorized.

### FC.07 — AI Assistance Contract

**Назначение:** AI — сменяемый поставщик предложений, не authority по разметке и не training admission.

- FC.07.1: Assisted Only: proposal → editable draft → human correction → independent review. No auto-approval, no silent fallback or automatic substitution. Inference error/refusal must not corrupt annotation.
- FC.07.2: reuse model manager/segmentation registry, pinned model/graph hashes, explicit capability and input/output bounds, supported prompts, preprocessing, geometry and model provenance. ONNX active portfolio per Quality Governance: SAM 2.1 Tiny/Small, EfficientSAM FP32; classical GrabCut separately qualified; existing SAM2.1 Tiny Video ONNX limited to approved route. MobileSAM hidden, INT8 retired, full SAM3 HOLD, EdgeTAM excluded; LiteMedSAM research-only. Existing historical revisions remain readable.
- FC.07.3: new model/domain or future keypoint/panoptic prediction requires separately approved adapter and task capability, artifact/license/security checks, parity, actual CPU/RAM/latency, safe failure, independent human-assisted quality. Do not force AI for manual task or equate mask model capability with arbitrary task support.
- FC.07.4: technical integrity and autonomous quality metrics separate; existing quality thresholds retained. Actual human pilot not replaced by synthetic or autonomous benchmark.

**Переиспользование:** `segmentation_registry.py`, `model_manager.py`, `ai_provenance.py`, [Quality Governance](../qualification/universal2d-quality-governance.md).

**Приемка:** exact graph and actual requests, input binding, point consistency, cancellation, no model fallback, correct provenance; independent assisted pilot and applicable physical UAT. No medical inference or new model admission here.

### FC.08 — Human Quality Governance

**Назначение:** единый Work Registry и независимая human review authority.

- FC.08.1: Team Lead assigns eligible material; Annotator annotates and submits exact revision; authority validates technical package; independent Reviewer claims and decides approve/rework. Team Lead may review only with proper independent authorization. No self-approval, stale/superseded revision, revoked role or cross-project access.
- FC.08.2: receipt ≠ independent review; review decision binds exact receipt/manifest/archive/revision and intended evidence set. Approval does not alone confer training eligibility. Rework creates new revision; old decisions and evidence remain historical. Concurrent claim/decision atomic; failed or uncertain transport reconciled.
- FC.08.3: QC checks identity, geometry, target class/policy, completeness, metadata, source and transformations. Explicit unknown/partial/negative/ignore. Future profile facts added under same lifecycle, not separate approval registry.
- FC.08.4: MOCK evidence is local workflow evidence, not LIVE access control. Real server authority must verify independently; no scope bypass via local hash.

**Переиспользование:** `mock_review.py`, `review_workflow.py`, `mock_outbox.py`, `team_lead.py`, [D0](../contracts/universal2d-d0-authority-r0.3.md).

**Приемка:** actual two-role approved/rework/resubmit route, self-review denial, stale/revoked membership, concurrent claim, tamper, exact receipt replay. Human pilot 100 materials and physical UAT per existing gates; no synthetic substitute.

### FC.09 — Dataset Formation Contract

**Назначение:** reproducible task-aware dataset from independently approved materials.

- FC.09.1: logical Approved TRAIN Pool — inventory projection of current approved eligible revisions, not fixed TRAIN assignment nor permission to fit. Preserve existing current taxonomy/policy, authority group, receipt and scope checks. Collection-only 100/0/0 does not freeze or lock.
- FC.09.2: freeze immutable recipe/snapshot with algorithm version, policy/taxonomy, exact receipt universe, exclusions, seed, ratios and actual achieved counts; same exact inputs reproduce split assignment. Ratios count materials; connected source/group/exact canonical SHA components indivisible. Report deviations; no silent truncation, empty required split, or lock conflict.
- FC.09.3: task-aware stratification by class/positive labels, object counts, supervised pixels, anomaly condition. Non-NORMAL excluded from normal-only TRAIN. Future keypoint/panoptic strata require explicit contracts; no invented labels. Group-aware split and reviewed quality are distinct.
- FC.09.4: no source/canonical/group leakage across TRAIN/VAL/TEST within declared scope. Preserve existing per-dataset group/image locks; split before admitted SARA, derived materials inherit group and TRAIN. Future patient/specimen/scene/time/site grouping requires verified authority identifiers and declared scope; missing critical group -> block/not evaluated according to policy. Exact-hash checks do not prove near-duplicate or cross-dataset isolation; report limits.
- FC.09.5: reuse existing registry/version/locks. Current candidate `MOCK_CV2D_RECIPE_SNAPSHOT_1`, 100-approved-receipt pilot bound, freeze/exclusions semantics in DS.R1–R8. New recipe snapshot explicitly blocked from legacy COCO/dual-file export and legacy SARA until qualified paths; do not bypass.
- FC.09.6: independent validator recomputes eligibility, plan, group/identity disjointness, lock and strata; preserve dataset history, no post-freeze mutations. New dataset/version created according to existing policy identity contract.

**Переиспользование:** `cv2d_dataset_recipe.py`, `cv2d_dataset_contract.py`, `mock_dataset.py`, [DS.R1–R8](../qualification/universal2d-dataset-recipe-r1.md).

**Приемка:** deterministic split, actual approved pool, stale/concurrent freeze denial, group/exact hash leakage negatives, exclusions and achieved ratios, immutable version, task profile eligibility, SARA negative gates. Positive six-profile physical export remains FC.10 OPEN.

### FC.10 — Training Exchange Contract

**Назначение:** независимость canonical annotations от конкретного ML framework и training target; не смешивать submission и dataset delivery.

- FC.10.1: сохранять legacy wire, exact bytes, schema version dispatch, manifest, checksums, category mapping, dataset/policy/receipt identity. Не добавлять новые fields в старую strict schema. Source truth сохраняется при производной проекции.
- FC.10.2: каждый task-specific adapter declares allowed semantic scope, exact mapping, target precision, shape/dtype, loss/ignore masks, exclusions and reasons, transform behavior. Reject unsupported topology/coverage or explicitly separately admit measured loss; no silent lossy fallback.
- FC.10.3: существующий dual-file dataset ZIP + summary JSON, UUIDv7 per project/dataset/version, byte-identical inner/outer summary, exact hashes/sizes, one immutable receipt, same bytes on retry, conflict on same ID/different bytes. No circular digest. Local two-file copy is not atomic business acceptance.
- FC.10.4: independent consumer uses actual reviewed exported dataset, not hand-built target fixture alone. Validate image/target decode, class mapping, loss/metrics with ignore and supervision; trainable models finite loss/gradients and parameter update, feature-bank algorithms fit/inference without fabricated gradient requirement. Evaluation and threshold selection separated by split. Summary reflects actual exported targets and exclusions; no trainingEligible from technical receipt.
- FC.10.5: new recipe snapshot requires approved explicit projection/summary version and independent reader. Current `mock_dataset_export.py` blocks it; removing guard without complete contract is prohibited. Retain legacy output and historical reader; no automatic promotion of candidates.

| Profile | Target contract examples (not current release PASS) |
|---|---|
| Classification | explicit manifest, single-label/masked multi-label; ResNet18 per R0.3 |
| Detection | COCO / TorchVision / YOLO Detect |
| Instance Segmentation | COCO RLE / Mask R-CNN / qualified YOLO Seg subset |
| Semantic Segmentation | indexed integer PNG / U-Net / SegFormer |
| Anomaly Detection | normal-only fit, supervised evaluation / PatchCore + agreed secondary |
| OBB | YOLO OBB corners / qualified rotated detector |
| Keypoints (FUTURE) | COCO Keypoints / YOLO Pose — independent mapping required |
| Panoptic (FUTURE) | COCO Panoptic map + segments_info — independent reader required |
| Native 2D (HOLD) | exact native encoding/manifest only per IA/TR gates |

**Переиспользование:** `training_class_mapping.py`, `mock_dataset_export.py`, `mock_dataset_delivery.py`, `dataset_summary.py`, [Dual-file contract](../contracts/dataset-dual-file-exchange-r1.md), [R0.3 CV.7–CV.11](annotation-studio-universal2d-r0-r12.md).

**Приемка:** byte parity, independent reader and real consumer per six existing profiles (both classification modes; required secondary adapters per existing scope); manifest/summary tamper, missing targets, duplicate package, wrong scope, leakage, ignore and historic golden replay. Keypoints/Panoptic and medical exports not admitted.

## 4. Future extension admission (без пакета реализации)

Keypoints и Panoptic остаются вне текущего scope R0.3/v1.3. В этом ТЗ они описаны как предлагаемое долгосрочное направление, а не седьмой/восьмой активный профиль. Активация требует отдельного owner decision, проверки конфликта с прежними scope decisions и минимального design diff. OBB уже входит в существующую программу; не считать его полноценным экспортом или самостоятельным редактором.

| Потребность | Reuse | Минимальный будущий extension candidate |
|---|---|---|
| Keypoint / landmark / pose | FC.01,03–10 и общая coordinate system | Typed landmark evidence, schema/transform/QC, explicit annotations, review and export |
| Panoptic | FC.01,03–10 и existing mask/semantic kernels | Thing/stuff policy, reviewed coverage, deterministic non-overlap segment map and export |
| New source encoding | Material/storage/review pipeline | Explicit decoder/encoding/geometry/privacy/limits and versioned provenance |
| New inference model | Existing model registry and proposal lifecycle | Capability adapter and independent qualification |
| New export framework | Existing reviewed snapshot and targets | Versioned projection, independent consumer, explicit exclusions |

Не вводить speculative columns/enum values, stub runtime, empty editor, schema placeholder, dependency или новый framework ради будущих задач. Для future profile сначала proof of semantics на изолированном fixture после design approval; затем compatibility and actual end-to-end evidence. Если необходима новая authoritative geometry, не пытаться искусственно вывести ее из старой маски. Возможное изменение физической схемы не исключено, но требует обоснованной минимальной совместимой миграции. Нулевой refactoring не обещается.

Другие задачи (OCR/layout, directed pose, temporal tracking identity, depth/flow, paired image-to-image/change detection, multispectral/large raster, 3D) не объявляются покрытыми восьмью профилями. Они могут потребовать новые отношения между материалами, supervision или targets; отдельное будущее исследование. Текущий SAM2.1 video route не равен tracking training profile. No 3D or clinical use admission.

### 4.1 OCR, ANPR, Document AI, Audio

**План от 28.12.2026 для релизов после 1.0. Статус реализации — OPEN.** Порядок ниже отражает зависимости. Сроки, номера версий, форматы обмена и выбор моделей остаются открытыми. План сохраняет Feature Freeze, критерии выпуска 1.0, [ТЗ Keypoints v1.4](MLF-AS-UNIVERSAL2D-KEYPOINTS-TZ-R1.md) и действующие профили. Названия задач ниже служат для планирования и не расширяют перечень допустимых значений в коде.

| Очерёдность | Направление | Первый проверяемый результат |
|---|---|---|
| 1 | OCR. Поиск и чтение текста | Разметчик выделяет строку, проверяет текст, сохраняет и передаёт ревизию на независимую проверку. Внешний загрузчик воспроизводит пары «изображение строки — текст» и области на исходном изображении. |
| 2 | ANPR. Государственные номера автомобилей Казахстана | Для каждого видимого знака на кадре получить область, четыре угла, текст либо явный отказ от чтения. Измерить качество полного номера от исходного кадра до результата. |
| 3 | Document AI. Структура документов | На примере накладной связать реквизиты с областями страницы, восстановить порядок чтения и строки таблицы. Проверить результат по полям и ячейкам. |
| 4 | Audio. Классификация звука и транскрипция | Открыть запись, воспроизвести фрагмент, сохранить класс или точную расшифровку, повторно открыть и экспортировать утверждённые интервалы. Внешний загрузчик воспроизводит те же фрагменты и метки. |

#### OCR и документы

- Использовать существующие области и координаты изображения. Для строки хранить дословную транскрипцию Unicode, язык (русский, казахский, английский, смешанный или неизвестный), направление чтения и читаемость. Отдельно учитывать непрочитанные и ещё не проверенные области. Нормализацию фиксировать как воспроизводимое преобразование исходного текста.
- Сначала проверить печатные строки, затем слова, символы и рукописный текст по отдельным выборкам. Включить казахские буквы Ә, Ғ, Қ, Ң, Ө, Ұ, Ү, Һ, І, смешанные алфавиты, цифры, пунктуацию и ведущие нули. Сравнить исходный текст с результатом сохранения, восстановления и экспорта.
- Раздельно оценивать поиск областей (precision/recall при заданном IoU), чтение на эталонных областях (CER, доля ошибок по символам) и совместный поиск с чтением на исходной странице. Нечитаемые области могут участвовать в поиске, но не дают текстовой цели обучения.
- Для Document AI предусмотреть страницы, блоки, связи «поле — значение», строки, столбцы и ячейки. При изменении области повторно проверять зависимые связи. Сверять номера, суммы и даты по точному совпадению согласно заранее зафиксированным правилам.

#### ANPR как применение OCR

- Связывать знак с областью кадра, упорядоченными углами, строками текста, страной, типом и регионом, когда они установлены. Учитывать однострочную и двухстрочную компоновку, блики, загрязнение, смаз и перекрытие. Минимальный повёрнутый прямоугольник сам по себе не задаёт перспективу.
- Для выравнивания сохранить исходные углы и преобразование. Отклонять вырожденные четырёхугольники. Проверять обратное отображение в исходный кадр. Не переносить чтение на зеркальную или обрезанную копию без проверки видимости и смысла текста.
- Формат страны использовать для проверки, не подставлять недостающие символы. При сомнении передавать результат на проверку. На независимых проездах отдельно измерять долю полностью верных номеров среди всех читаемых знаков, ошибочные уверенные ответы и отказы. Сравнивать день и ночь, разные углы съёмки и типы знаков. Управление шлагбаумом остаётся задачей внешней системы.

#### Audio как отдельный тип материала

- Начать с WAV и FLAC, проверить декодирование MP3 с учётом задержки кодека. Позднее рассмотреть OGG, M4A, AAC, Opus и звуковые дорожки видео. Сохранять оригинал, его контрольную сумму, параметры декодирования, частоту дискретизации, каналы и длину. Аудио имеет собственную шкалу времени вне IMAGE_2D.
- Показывать форму волны, масштаб и курсор, поддержать прослушивание выделения, повтор, смену скорости, разделение, объединение и отмену правок. Спектрограмма служит дополнительным представлением. Для длинной записи проверить навигацию и расход памяти.
- Привязывать интервал к каналу и целым индексам отсчётов декодированного оригинала `[start, end)`, где `0 ≤ start < end ≤ длина канала`. Конец одного интервала может совпадать с началом следующего. При смене частоты фиксировать отображение границ и правило округления. Проверить первый и последний отсчёты, стыки, перекрытия и повторное открытие.
- Для классификации указывать класс записи или интервала. Для распознавания речи указывать дословный текст фрагмента и язык. Различать тишину, шум, неразборчивую речь и отсутствие разметки. Автоматическая расшифровка остаётся предложением до проверки человеком.
- Следом рассмотреть звуковые события с началом и концом, разметку говорящих локальными метками внутри записи с поддержкой одновременной речи и поиск аномалий оборудования. Для обучения только на нормальных звуках выделить подтверждённые отклонения в проверочных выборках.
- Для речи измерять WER и CER отдельно по языкам и смешанной речи, для классификации — macro-F1 и ошибки по классам, для событий — F1 с заданным допуском времени, для разделения говорящих — DER с явными правилами перекрытий, для аномалий — полноту при согласованном числе ложных тревог в час.

#### Общие условия проверки будущих расширений

1. Использовать материалы с подтверждёнными правами на обработку и обучение. Ограничить доступ к оригиналам, номерам, голосам и расшифровкам. Задать сроки хранения и правила обезличивания. Исключить реальные персональные данные из публичных тестов, журналов и примеров.
2. Сохранить существующие принципы ревизий, происхождения, независимого Review и отзыва утверждения. Изменение текста, границы, угла или метки требует проверки новой ревизии. Проверить отказ в публикации устаревших и отозванных результатов.
3. Разделять TRAIN, VAL и TEST по источникам до нарезки и аугментации. Все страницы документа, кадры проезда, фрагменты одной записи и их производные остаются в группе исходника. Для оценки на новых машинах, дикторах или оборудовании исключать пересечение соответствующих групп между выборками.
4. Studio готовит и проверяет данные. Внешний потребитель сверяет экспорт с исходником и утверждённой ревизией, выполняет пробное обучение и предсказание на отложенном материале. До испытаний зафиксировать метрики, пороги и условия применения. Сравнить с исходной моделью. Успешная загрузка архива сама по себе не подтверждает качество модели.
5. Для каждого направления до реализации согласовать минимальные изменения контрактов и совместимость с действующими данными по §4. Для допуска проверить сохранение, восстановление, экспорт, отказ на повреждённых данных и регрессии существующих профилей на том же коммите.

## 5. Baseline traceability и открытые блокеры

Таблица основана на статическом review указанного SHA, не на полном повторном запуске тестов. Подтверждение конкретной функции не является blanket PASS всего FC.

| FC | Existing source evidence | Open qualification / reference |
|---|---|---|
| FC.01 | material, source, video, preparation and provenance modules | Native IA/TR/MED HOLD; legacy regression |
| FC.02 | polygon/RLE, AABB/OBB/semantic kernels, preview | Current profile consumers; future types DEFERRED |
| FC.03 | mlH915, taxonomy authority, typed attributes, mapping | Current-version and historical wire parity |
| FC.04 | six profiles, GUI multi-policy and MOCK review test | Both classification modes / full profile E2E / actual exact SHA |
| FC.05 | revision/provenance, SARA legacy policy | CV2D SARA HOLD; restore and replay integrity |
| FC.06 | ContentStore isolated candidate and SQLite authoritative | R2-RQ.1–8 OPEN; PKG.03 LOCKED |
| FC.07 | active ONNX portfolio, governance | Actual assisted human pilot, physical UAT |
| FC.08 | MOCK review/claim, outbox, roles | Independent acceptance and separate LIVE |
| FC.09 | recipe candidate, group locks | Fresh qualification and scope limits; no CV2D SARA |
| FC.10 | legacy dual-file export; recipe guard | Positive six-profile physical export and independent consumer OPEN |

Прямые места для проверки: [PROFILES](../../backend/studio/cv2d_task_policy.py), [OBB kernel](../../backend/studio/cv2d_geometry.py), [OBB preview](../../backend/studio/cv2d_preview.py), [mapping](../../backend/studio/training_class_mapping.py), [six-profile GUI/review test](../../tests/desktop/test_cv2d_multi_policy_gui.py), [recipe](../../backend/studio/cv2d_dataset_recipe.py), [legacy export guard](../../backend/studio/mock_dataset_export.py). Эти ссылки демонстрируют существующий код; фактические результаты требуются на exact SHA.

R2-RQ P0 findings carried forward (not fixed by documentation): incomplete semantic inventory including `cv2d_policy_versions.payload`; mutable DB open without complete version fence; CAS 256 MiB vs existing archive bound 512 MiB. No runtime change or new tests in this document.

## 6. Foundation Seal — критерии, а не новый пакет

Foundation Seal — проверка полноты доказательств по утвержденным FC и применимым существующим gates, не самостоятельный этап функциональной разработки и не новый CI workflow. Две области явно различаются: current release scope и future compatibility design. Для будущего профиля/формата требуется ясная граница extension, а не passing runtime test несуществующей функции.

| Gate | Минимальное доказательство | Decision |
|---|---|---|
| FS.01 Scope & traceability | FC.01–10 traced to existing contracts, no conflicting or implicit admission, owner decision | OPEN |
| FS.02 Core compatibility | Historical byte/schema/revision replay, six existing profiles, both classification modes, task-aware QC | OPEN |
| FS.03 Storage | R2-RQ.1–8 independent evidence, approved minimal schema/resources/version fence | OPEN; PKG.03 LOCKED |
| FS.04 Target storage | Approved migration, separate retirement authorization and post-migration integrity evidence per G0–G5, if included in target release | OPEN |
| FS.05 Dataset & exchange | Actual recipe freeze, six-profile physical output and required independent consumers; legacy guards retained until admission | OPEN |
| FS.06 Quality & security | Assisted Only, independent review, approved human pilot, negative scope/recovery evidence | OPEN |
| FS.07 Release | Applicable required exact-SHA CI on 3 OS, native bundles, physical UAT, existing seven-day pilot without P0/P1, owner release seal | OPEN |

Evidence manifest: exact commit, run/job/attempt, OS/dependencies, fixture and artifact digests, commands, actual counts/outcome, exclusions/reasons, applicable policy and independent reviewer/consumer evidence. No skipped/queued/stale/cancelled jobs as PASS; no synthetic substitution for physical or human acceptance. No retrospective transfer of earlier PASS to new SHA. Any release with smaller approved scope must state excluded functionality explicitly, not remove required gates silently.

## 7. Execution and change control

1. Continue existing **MLF-AS-GAZ-UNIVERSAL2D-COMPLETION-R2-RQ**: Actual AST Inventory, Complete Consumer Classification, Version Fence, Atomic Operation/Recovery, Backup/Restore, Resource Thresholds, Minimal Physical Schema, Architecture Admission. FC.06 is active; no scope expansion.
2. PKG.03 CAS Primary Migration remains LOCKED until independent R2-RQ closure and explicit owner architecture admission; legacy retirement separately approved. Do not create new remediation packages because of this specification.
3. Complete existing six-profile Dataset Recipe/Training Exchange acceptance (FC.09/10) within existing agreed programme; actual positive export is a release-scope gap, not a new ML profile. No premature schedule or admission.
4. Existing final regression, physical UAT, human-assisted pilot and release gates remain. Foundation Seal is consolidated assessment.
5. Keypoints/Panoptic and other extensions only after explicit future scope decision, with no mandatory implementation in this release; medical/native TR/MED/PQ and LIVE remain separate existing gates.

Any requested change: identify concrete business scenario and affected FC, inspect existing implementation/consumers, document minimal change and alternatives, review compatibility and storage/security/resource impact, obtain required owner approval before implementation, qualify exact SHA and update traceability. Preserve KISS/YAGNI/DRY/SOLID. Unknown need is not permission to add an abstraction or schema.

## 8. Decision record

- 10 foundational contracts proposed for final consolidation, 6 current task profiles (classification includes 2 modes), 2 future design extensions (Keypoints, Panoptic).
- One canonical material/revision, taxonomy, review and dataset lifecycle; scoped storage; task-specific evidence and exports. This is an architectural objective, not a claim that arbitrary future targets need no change.
- Current Feature Freeze and Assisted Only preserved. No new runtime, schema, model, branch, server component or work package authorized by this document.
- R2-RQ continues; PKG.03 remains LOCKED. Six-profile recipe export and relevant human/physical acceptance remain OPEN.
- Owner normative approval: OPEN. Independent architecture review: OPEN. Production release: NOT ADMITTED. Future profiles/native/LIVE: separate admission required.


## 9. Audit remediation disposition — 2026-12-16

Reviewed baseline `c4ae2f80abe719235cd2fac037ac8d7fd7163fb9`. Owner requested batch remediation of ML.01–ML.10 within existing Foundation requirements. These IDs are audit traceability only, not new implementation packages. No change to existing admission rules. Current batch status is implementation authored, exact-SHA verification pending; independent acceptance remains separate.

| Finding | Existing contract / action | Status after this batch |
|---|---|---|
| ML.01 | FC.09/10, DS.R7/R8 and CV.7–CV.11: positive six-profile projection, explicit summary/wire version, independent reader and actual consumers; keep recipe legacy export guard until approved | OPEN |
| ML.02 | FC.07/08, [existing assisted pilot](../runbooks/final-assisted-pilot.md): actual 100 distinct real materials, manual/assisted strata, correction time, refusals, final independent human review; report real outcomes, no synthetic substitute | HUMAN EVIDENCE OPEN |
| ML.03 | FC.06/R2-RQ.1–2: add four existing structured BLOB roles and six scanner role keys, regression coverage; all remaining call-site dispositions and independent review still required | PARTIAL / CI PENDING |
| ML.04 | FC.06/R2-RQ.3: exact pre-mutable-open version fence, separate workspace/authority and protected candidate root; old binary exclusion and interrupted migration qualification | DESIGN/ADMISSION OPEN |
| ML.05 | FC.06/R2-RQ.6: prove role-specific streaming bounds and resource budgets for valid >256 MiB archives through 512 MiB; no lowering current business bound or raising isolated candidate cap without qualification | DESIGN/ADMISSION OPEN |
| ML.06 | FC.06/R2-RQ.4–5: complete object-set atomicity, independent authority backup, crash/retry/reopen and recovery; SQLite-only restore cannot be promoted | OPEN; CAS PRIMARY LOCKED |
| ML.07 | FC.09/10: review cross-split dHash candidates using exact archive and snapshot digests; distinguish false-positive similarity from shared source/observation; real leakage requires corrected group assignment and new immutable version, then re-audit. Existing audit returns REVIEW_REQUIRED and trainingAuthorized=false; synthetic optimizer smoke is not admission | DATASET-SPECIFIC HUMAN REVIEW OPEN |
| ML.08 | Existing Desktop CI pins actual Linux runner to ubuntu-24.04; legacy matrix/check/artifact identifier ubuntu-latest retained to avoid silently renaming required contexts. All steps, apt signature checks, exact-SHA and three-OS gates unchanged | CI PENDING |
| ML.09 | Branch API protected=false; effective rulesets endpoint unavailable via current connector; owner/admin verifies branch and organization rules, required exact check names, deletion/force-push denial and sole-main workflow before change | ADMIN VERIFICATION OPEN |
| ML.10 | FC.01 and existing IA/TR/MED: native Medical/Scientific outside current implementation scope | DEFERRED/HOLD |

The previous ONNX technical 162/162 and SARA mechanical 35/35 are evidence at their measured SHA, not new-SHA results. Autonomous quality remains FAIL; human acceptance OPEN. No migration, training authorization, review override, new model, schema, branch or package. Foundation normative owner approval remains separate.

#### RC.01 checkpoint — FC.09/10 physical CV2D recipe route

The implementation brings the existing frozen six-profile recipe to an actual versioned physical ZIP and dual-file MOCK delivery, through the existing Dataset Manager. The former legacy refusal is preserved inside the legacy writer; new version dispatch, authority-backed current review/split checks, explicit adapter targets, actual independent ZIP/pixel reader and exact summary are described in [Dataset Recipe qualification](../qualification/universal2d-dataset-recipe-r1.md) and [exchange contract](../contracts/dataset-dual-file-exchange-r1.md). FC.10 physical route: IMPLEMENTED; FC.10 IN QUALIFICATION, not DONE; remaining applicability: exact-SHA CI, actual external ML-consumer/resource qualification, physical UAT and owner admission. No change of scope or training admission.
