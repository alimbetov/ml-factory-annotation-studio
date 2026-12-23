# Техническое задание — Universal2D Keypoints & Landmark Engineering

**ID:** MLF-AS-UNIVERSAL2D-KEYPOINTS-R1 (Geometry R9)  
**Версия:** 1.0 — DESIGN CANDIDATE / OWNER APPROVAL OPEN · 23.12.2026  
**Репозиторий:** alimbetov/ml-factory-annotation-studio; единственная ветка main.  
**Статический design baseline:** 3def3cc773e436f6009bfabd17c094efa822394f; tree 04a3fe3b3b7e75f5edcbadff5d983a7fc23ed7e2.  
**Статус:** функциональное направление предложено владельцем; конкретные архитектурные решения §10 требуют согласования. IMPLEMENTATION HOLD до их утверждения и G0. Никакого автоматического расширения runtime/Feature Freeze, новых публичных API, миграций или admission. Ни один существующий профиль не считается квалифицированным из этого документа.

## 1. Цель и бизнес-результат

В рамках IMAGE_2D обеспечить профессиональную ручную разметку именованных landmarks, опциональных скелетных связей и видимости на экземплярах объектов. Пользователь выбирает схему, размечает и редактирует точки, сохраняет и независимо проверяет ревизию, формирует пригодный для обучения COCO Keypoints датасет. Применение: люди, руки, животные, технические изделия, научные landmarks без предположения, что все объекты имеют человеческий скелет. Седьмой целевой профиль KEYPOINT_DETECTION; pose — частный случай.

Не входят: 3D, DICOM Native/SEG, clinical use, panoptic, отдельный Polyline R8, OCR, video tracking, автоматическое распознавание поз, новые AI-модели, Java/Data Factory API/schema и LIVE admission, обучение внутри Studio, YOLO Pose (отложенный адаптер, не обязательный экспорт R1). Не обещать диагностику или клиническую пригодность.

## 2. Согласование с существующим продуктом и статический аудит

Ссылки относятся к исходному SHA; перед реализацией повторить инвентаризацию и зафиксировать актуальный exact-main SHA. Наблюдения не являются runtime-тестом.

| Источник | Наблюдение / реализация R1 |
|---|---|
| [Foundation v2.0](annotation-studio-universal2d-foundation-final-v2.0.md) §FC.02–FC.10 | Keypoints явно FUTURE, отдельные typed landmark evidence, schema, transform, supervision и owner decision; R1 — предложение узкого изменения scope, не замена foundation. |
| [Universal2D R0–R12](annotation-studio-universal2d-r0-r12.md) | Действующие шесть профилей и исключение Keypoints остаются нормативными до owner freeze R1. |
| [Geometry portfolio](MLF-AS-GEO-PORTFOLIO-TZ-R1.md), [ENG RTM](MLF-AS-GEO-PORTFOLIO-ENG-R1-R2.md) COCO.12 | R9 отдельный контракт, FUTURE; после утверждения связать с этим ТЗ, не открывать заново R1–R7 и не дублировать RTM. |
| [cv2d_task_policy.py](../../backend/studio/cv2d_task_policy.py) PROFILES/build_policy/_revision | Ровно 6 профилей, строгое поле ревизии. Нужен отдельный version-dispatched профильный контракт, прежние значения/байты без изменений. |
| [geometry.py](../../backend/studio/geometry.py) validate_objects/transform_objects | Polygon/MASK и нормализация, отбрасывающая неизвестные поля. Добавить точки как отдельное typed evidence, не как вершины контура и не как произвольный ключ старого объекта. |
| [cv2d-annotation-3.1.0](../contracts/cv2d-annotation-3.1.0.schema.json) | additionalProperties=false; не добавлять поля в историческую схему. |
| [desktop/app.py](../../desktop/app.py), [cv2d_task_dialog.py](../../desktop/cv2d_task_dialog.py) | Existing Canvas/Inspector/Task Policy; статическая проверка app.py не обнаружила режима keypoint. Переиспользовать, не создавать второй редактор. |
| [cv2d_revision_draft.py](../../backend/studio/cv2d_revision_draft.py), [cv2d_policy_authority.py](../../backend/studio/cv2d_policy_authority.py), [db.py](../../backend/studio/db.py) | Existing draft/pinned policy/atomic revision lifecycle; отдельная authority не нужна. Физическая схема требует G0. |
| [coco_import_preview.py](../../backend/studio/coco_import_preview.py) preview | Явно запрещает keypoints/num_keypoints; исторический segmentation preview сохраняет этот отказ. Добавить отдельный профильный dispatch. |
| [export.py](../../backend/studio/export.py), [coco_export_preview.py](../../backend/studio/coco_export_preview.py), [cv2d_dataset_recipe.py](../../backend/studio/cv2d_dataset_recipe.py) | Existing snapshot/recipe/COCO preview, использовать как entry points; покрыть новый профиль без изменения старого экспорта. |
| [review_workflow.py](../../backend/studio/review_workflow.py) | Existing approval/receipt authority; обязать проверку точного digest без обхода SARA. |

Рекурсивное дерево (849 entries, non-truncated) не содержит отдельного файла keypoint/skeleton. Проверены указанные ключевые потребители, не выполнена полная AST-инвентаризация. **Активная end-to-end реализация Keypoints на baseline не подтверждена; существование FUTURE не является дефектом.** G0 инвентаризирует также recovery, copy/clone, transforms, package, review outbox, CAS, consumers и тестовые fixtures.

## 3. Логическая модель и согласуемая архитектура

Существующая геометрическая истина Polygon/RLE неизменна; landmarks — самостоятельная точечная истина, а skeleton — производная визуализация по схеме. Запрещено конвертировать вершины полигона, centroid, угол OBB или AI mask в истинные landmarks. Один instanceId, один существующий класс и ревизия; без второго справочника объектов/пользователей.

Предлагаемая модель (логические поля, не утверждение DTO/DDL):
- **Landmark Definition**: стабильный ID и отображаемое имя; ordered list на category_code + pinned taxonomy; версия и SHA-256 всей схемы; max counts и обязательность по задаче. Имена/ID уникальны, порядок неизменен при той же версии. Скелет необязателен; ребро ссылается на два разных ID, без дубликатов; граф может иметь циклы. Опциональная двусторонняя перестановка для HFLIP — биекция и инволюция, непарные точки отображаются на себя. Отдельная версия при изменении состава/порядка/семантики/ребер/flip/правил.
- **Landmark evidence**: точный instanceId, schema digest, слот каждого ID, состояние и координаты. Пять внутренних состояний: VISIBLE, OCCLUDED_LABELED, NOT_LABELED, UNKNOWN, NOT_APPLICABLE. Координаты обязательны только для двух размеченных состояний, конечные и без NaN/Inf; в остальных null. UNKNOWN — не завершённая аннотация; NOT_APPLICABLE только при явно разрешённом правилом схемы; не эквивалентно отрицательному примеру. Неразмеченные точки не получают координаты (0,0) внутри системы. Supervision считается из состояния и policy, не из наличия overlay. Одна точка на слот; совпадение координат разных ID допустимо только если семантика допускает.
- **Опорная область экземпляра**: обязательны явный ненулевой регион и класс для object-localized COCO R1. Переиспользовать existing geometry intent/region; допустима настоящая Polygon/RLE segmentation либо явно размеченный bbox, но последний никогда не объявляется маской. Point-only без области — не R1. Bbox не синтезировать из min/max landmarks. Точки внутри изображения; принадлежность к объекту проверяется по guidelines, не принудительным попаданием в маску (occluded landmarks могут выходить за видимый контур).
- Координаты — непрерывные исходного канонического изображения, origin top-left, для landmark 0 ≤ x < W, 0 ≤ y < H. Предлагаемый G0 oracle: COCO получает исходные значения без скрытой нормализации/округления. Pixel-center/Euler transform семантика должна быть доказана на fixtures, отличать существующие polygon boundary W-x от индексов пикселя W-1-x. Утвердить единую формулу перед кодом; не применять polygon helper вслепую; запрещены молчаливые clamp/guess.
- Policy pin включает version/digest landmark definition, pinned taxonomy, domain, category scope, required states, supervision rules и допустимые преобразования. Применять existing policy authority/permissions; изменение схемы не переписывает сохранённые ревизии, импорт не публикует taxonomy/policy.
- Переиспользовать immutable revision content/evidence storage + recovery/version fence и существующий audit/receipt. G0 доказывает границу хранения/полный round-trip и выбирает минимальную versioned representation; новая таблица, физический DDL либо public wire только при доказанной необходимости и явном согласовании. Старый reader либо читает свои байты, либо безопасно отказывает до mutable open. Никакого скрытого удаления неизвестных evidence.

## 4. UI и рабочие сценарии

Один Canvas и Inspector, существующая панель инструментов; в профильной задаче доступна кнопка Keypoints с понятной причиной блокировки. Выбрать instance/класс → закреплённую схему → текущий слот → поставить/переместить точку → visibility/unknown/NA → продолжить. Клавиатурный переход по слотам, выбрать по списку или canvas; обозначать видимость и имя не только цветом. Скелет read-only derived edges, show/hide независимо от draft. Zoom/Pan/HiDPI не меняют координат. Несколько экземпляров одного класса изолированы; область/слот выделенного объекта однозначны; удаление instance атомарно удаляет его draft-landmarks. Reclassify с несовместимой schema блокируется или проходит явно согласованную миграцию с подтверждением и одним Undo; не сопоставлять по индексу или похожему имени.

Drag preview → validate → commit (одна команда Undo) либо cancel (без изменения байтов); Escape, смена материала, инструмента, фокуса и потеря mouse capture не оставляют незавершённого состояния. Locked/Hidden/Approved и неавторизованный reviewer не изменяют данные. Undo/Redo восстанавливает точки, состояния, schema pin и associated geometry строго согласованно. Save/close/reopen/rollback/crash restore возвращают ту же ревизию и хэш. При конфликте expected revision — отказ без overwrite. Поддержать текущие light/dark, 1280×800, 1440×900, HiDPI; не создавать второй редактор схем или панель без обоснования.

## 5. Трансформации, provenance, quality и review

- Реестр всех material transforms (resize, crop/tiling/CropMaster, 90/180/270, flip, произвольная rotation если текущий путь поддержан, image normalization, copy/clone, merge/split, augmentation replay). Каждая операция либо меняет точки и опорную область вместе с исходным affine/provenance, либо заблокирована с причиной. Crop за пределами поля: исключённые точки теряют supervision и координаты в дочернем материале с сохранением source linkage; не заменять на край изображения. Нет неявной замены UNKNOWN/NA. HFLIP применяет утверждённую permutation; без неё зеркалирование не допускается там, где меняется semantic identity. Vertical flip и rotation требуют policy; двойной flip и обратимый rotate возвращают исходные ID/state/coordinates в согласованном допуске.
- Перед Submit валидировать все слоты, scope, identity, schema pin, approved guideline, допустимость региона, min supervised count и отсутствие UNKNOWN/несогласованного NA. Проверка может возвращать точный ID экземпляра/слота и причину; никаких silent repair. NEGATIVE только по existing policy и явному review, отсутствие точек не значит отсутствие объекта. Zero-supervision instance не входит в positive training R1. Crowd R1 unsupported.
- Independent human reviewer по той же схеме сверяет landmarks и visibility, имеет визуальные причины approve/reject, исправление только новой draft revision. Existing role/claim/concurrency/revocation/SARA immutable receipt связывает canonical asset SHA, schema & policy SHA, point evidence/digest, operator, exact revision, provenance. Старое approval после изменений не переносится; revoke блокирует training admission. AI отсутствует в R1; прежние SAM mask proposals не создают точки.
- Dataset Recipe: approved-only, детерминированная группа источника/дублей против leakage TRAIN/VAL/TEST; фиксированная schema по class в frozen version, никаких смешанных несовместимых порядков; не менять legacy mappings. QC отчёт показывает supervised/occluded/unlabeled/NA counts по классу и сплиту, исключения с причинами. Выбор независимого reviewer обязателен для pilot; не подменяется computed consistency.

## 6. COCO-first обмен и preview

Стандарт: [COCO data format](https://github.com/cocodataset/cocodataset.github.io/blob/master/dataset/format-data.htm), [COCO evaluation](https://github.com/cocodataset/cocodataset.github.io/blob/master/dataset/keypoints-eval.htm), [pycocotools evaluator](https://github.com/cocodataset/cocoapi/blob/master/PythonAPI/pycocotools/cocoeval.py). Версии независимых consumers фиксируются при G0. Собственное расширение не выдавать за стандарт.

- COCO categories: существующий mlH915 COCO id / name; `keypoints` ordered names K; `skeleton` 1-based edges, [] если схема без связей. `annotations.keypoints` flat 3K; visible → v=2, occluded labeled → v=1, NOT_LABELED → v=0 and [0,0]; разрешённый NOT_APPLICABLE может проецироваться в v=0 только с документированным loss и сохранением внутреннего состояния в versioned provenance; UNKNOWN блокирует export. `num_keypoints` = count(v>0). `iscrowd=0`. Не подменять координаты/класс. Сохранять actual segmentation если она независимо пригодна; bbox-only — явно без segmentation truth (segmentation=[]); area bbox-only = bbox area в данной профильной проекции, genuine mask — existing coco_stats. Не принимать bbox-only projection за instance/semantic target. Bbox x,y,w,h finite и положительные размеры, соответствуют выбранной области.
- Import: существующий read-only selected-image COCO Preview, bounded bytes/path safety, exact canonical image dims/hash и явное category+schema mapping, validate K, unique IDs/endpoints, visibility, count, bbox/area, iscrowd, nonfinite/out-of-bounds, reject unsupported mixed schema или unknown mappings. COCO v0 восстанавливается NOT_LABELED, не угадывает UNKNOWN/NA. Preview не мутирует draft; открытие/commit отдельный явный transactional action, ни import ни preview не утверждают annotation. Различия/потери видны до commit; strict segmentation legacy rejection не ослаблять.
- Export: existing frozen dataset.zip, TRAIN/VAL/TEST и profile-specific COCO projections, manifest/checksums/taxonomy/dataset version/QC/provenance. Названия/placement согласовать с существующим Dataset Recipe contract на G0, не менять archive shape шести профилей. Read-only preview фактически сериализованного artifact и независимый viewer parse; summary derived из тех же точных bytes; export cancel, invalid policy, revocation, tamper, partial write → отказ/atomic cleanup. COCO representation round trip проверяется отдельно от полного внутреннего state/digest; lossy states не маскировать.
- Independent ML consumer: pinned pycocotools parse + тренировочный smoke (finite loss, backward/optimizer step, valid prediction shapes) на совместимой модели во внешнем test environment. R1 consumer допускает custom K при однородной схеме на выбранном training set; mixed-K — отдельные совместимые recipes или явный отказ, не padding без контракта. COCO OKS использовать только с утверждёнными per-landmark sigmas правильного K; human 17-point defaults не переносить на hand/industrial/anatomy. Без согласованных sigmas обязательны positional error, visibility/count/mapping checks и consumer smoke, OKS=NOT_APPLICABLE (не PASS). Human accuracy metrics и release thresholds утверждаются по домену, не выдумываются.

## 7. Единая матрица требований и критериев приёмки

KP.01–KP.13 — один пакет R9, не 13 независимых roadmap-стадий. До owner freeze всё OPEN / IMPLEMENTATION HOLD; текущий baseline статический. По каждой строке после G0 фиксировать точные file/symbol/test, implementation predicate и exact candidate SHA evidence в этой матрице; дефекты/реальные риски — существующий [defect register](../reviews/defect-register.md) с регрессионным тестом, без второго defect system.

| ID | Реализация / обязательный критерий |
|---|---|
| KP.01 | G0 inventory всех readers/writers, policy/profile, schema, archive, GUI/QC/review/transform consumers; существующие 6 профилей golden baseline; подписанный design diff + решения §10. |
| KP.02 | Actual Qt add/select/move/delete/slot state, multiple instances, preview/cancel, no state changes on error, accessibility/disabled reason; без fake GUI. |
| KP.03 | Versioned category-specific definition/ordered IDs, optional graph, duplicate/dangling edge/invalid permutation rejection; old schema pin immutable, cross-project isolation. |
| KP.04 | Visibility/occlusion/unknown/NA/supervision distinct; required slot rules, nonfinite/negative/out-of-frame and real (0,0) goldens; positive/negative semantics independently verified. |
| KP.05 | Instance association/region, Polygon/RLE truth preserved, no bogus segmentation; transform inventory, flip ID permutation, crop exclusion/replay oracle, actual coordinate fidelity. |
| KP.06 | One gesture/undo, redo after cancel, focus switch, reclassify, remove instance; exact state before/after; Locked/Hidden/Approved guards. |
| KP.07 | Version fence before write, atomic content+point evidence+policy pins, interrupted save/reopen/backup/restore/corruption/concurrent edit; legacy bytes unchanged; no loss through normalizer. |
| KP.08 | Existing taxonomy, policy authority, SARA/independent review and revocation; altered point/state/schema invalidates approval, wrong project rejected. |
| KP.09 | COCO independent reader, valid v=0/1/2 and custom K, skeleton 1-based, num_keypoints, bbox/area, region semantics; strict negative imports, transactional rollback and documented projection loss. |
| KP.10 | Actual preview opens serialized COCO, shows named points and edges/visibility with image, frozen summary/checksum; preview no mutation, cancellation and invalid input safe. |
| KP.11 | New profile KEYPOINT_DETECTION only after activation, multiple policy pins, recipe group/no leakage, per-schema compatibility, golden regression six legacy profiles + classification two modes. |
| KP.12 | Independent reader and actual external ML consumer smoke, real annotated fixtures with reviewed licenses and independent ground truth, custom schema accuracy/visibility metrics; no placeholder training or synthetic-only qualification. |
| KP.13 | Current Desktop Mock/geometry/COCO/recovery/recipe gates on Ubuntu/Windows/macOS exact SHA, physical UAT, resource trial, security & owner release decision; no cancelled-as-PASS, no historic evidence transfer. |

## 8. Non-functional / test strategy

Retain existing limits by reference, not relaxed: image ≤60M pixels and existing instance bound (200); history ≤256 MiB, overlay ≤512 MiB, incremental RSS ≤768 MiB on 16 GiB host; paint p95 ≤33 ms and input p95 ≤100 ms where these governing gates apply. Candidate resource caps: K≤256 per schema and bounded image-wide point/graph count (G0 chooses exact max and validates metadata/archive limits; no silently truncating). Sparse point/edge overlay no extra full-image mask or full workspace load. Cancellation, large images, rapid selection, Qt native stability, project switching, damaged input, version mismatch, undo budget and backup integrity. Confirm exact governing resource protocol before test (do not silently change SLA); independent metrics/fixture inventory recorded.

Positive fixtures: human 17 slots, hand 21, industrial arbitrary non-skeletal slots; matched named slots, partial occlusion, two same-class instances, no-skeleton schema, valid origin, non-square flip/crop/rotation, reviewed real images with known licenses. Negative fixtures: duplicate IDs, schema drift, wrong point count, wrong skeleton index, missing v, invalid float, unknown project, all v0, incompatible transform, stale/locked/revoked revision, altered hash, invalid export target, out-of-bounds crop, unsupported crowd and mixed-K. Unit/contract → SQLite atomic regression → Qt actual → independent COCO and ML consumer → cross-OS and physical UAT. Reuse tests/desktop/test_geometry_tools_r14.py, test_editor_controls_actual.py, test_cv2d_multi_policy_gui.py, test_coco_import_preview.py, test_coco_import_transaction.py, test_cv2d_dataset_recipe.py, existing contract/recovery suites; focused new tests only where gap requires. No production inference dependencies.

## 9. Порядок исполнения и admission

G0 DESIGN: current exact-main inventory/consumer matrix, all §10 decisions, retained regressions baseline (known accepted external-risk status documented separately, no disable of gate). Stop on branch/SHA mismatch.  
G1 CORE: KP.02–08 model+validation → persistence/authority → actual UI/history/QC; profile remains blocked for training until G2.  
G2 EXCHANGE & DATASET: KP.09–12 transactional COCO/preview/profile/recipe + independent consumer, no change to existing strict wire or exports.  
G3 RQ: KP.13 actual cross-platform exact SHA, human UAT, audit, independent review and owner release decision. All KP predicates and applicable gates required for DONE; owner may document a separate bounded security exception, never relabel FAIL as PASS or claim full strict release. Status vocabulary AGENTS.md. No new mandatory workflow by default. All implementation commits only main, non-force expected SHA lease. Change control only via owner; implementation not initiated by publication of this candidate.

## 10. Решения на согласование владельцем (OWNER APPROVAL OPEN)

| ID | Рекомендуемый выбор | Альтернатива / граница |
|---|---|---|
| KD.01 | Узкое исключение Feature Freeze: seventh target KEYPOINT_DETECTION, ручной IMAGE_2D, R9 | Только design HOLD; последующая активизация отдельно. |
| KD.02 | Универсальные category-specific ordered landmarks, optional skeleton, visibility states и explicit supervision; per-instance region обязателен для R1 | Point-only без region — будущий отдельный contract; не forced human skeleton. |
| KD.03 | COCO-first, existing authority + separate versioned point evidence bound to immutable revision; no legacy schema change | G0 утверждает exact logical/physical diff; новый DDL/wire/API только отдельным решением. |
| KD.04 | Manual-only, existing Canvas/Inspector, shared Undo/Redo, taxonomy/SARA and storage | AI pose adapter, separate editor, clinical/native medical — out of scope. |
| KD.05 | COCO Keypoints Import/Export + actual Preview + independent smoke, bbox-only not segmentation; YOLO Pose HOLD | Дополнительный exporter — change control. |
| KD.06 | Geometry transforms with explicit schema permutation/affine oracle, unknown/NA semantics, approved-only group split | G0 approves coordinate convention, quantitative tolerances/point budget and evaluation sigmas or NOT_APPLICABLE before implementation. |

**Для утверждения:** владелец подтверждает KD.01–KD.06 (или указывает корректировки); после этого фиксируется design freeze новой версии с точными решениями G0. Согласование этого текста не является реализацией, подтверждением существующего Keypoints или разрешением расширять остальные функции.
