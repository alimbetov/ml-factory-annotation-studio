# Техническое задание — Universal2D Keypoints & Landmark Engineering

**ID:** MLF-AS-UNIVERSAL2D-KEYPOINTS-R1 (Geometry R9)  
**Версия:** 1.4 — FUNCTIONAL SCOPE FROZEN / KD.01–KD.06 + KGD.01–KGD.02 OWNER AGREED / G0 IN DEVELOPMENT · 24.12.2026
**Уточнение области 24.12.2026:** владелец согласовал проработку графических инструментов, Facial Landmarks / Face Mesh и ручной разметки наблюдаемых мимических движений; §13 является нормативной конкретизацией §4, KP.02–KP.05, KP.08–KP.13. Не отдельный профиль или этап. Профильные лимиты §13.4 заменяют только противоречащий предел K предыдущей редакции для проектной проверки; плотная топология сверх прежнего лимита — кандидат G0, не runtime approval.  
**Инженерное ревью v1.4:** §14 — нормативная конкретизация действующих KP.01–13 и G0–G3, при расхождении с предыдущими формулировками применять §14; исторические KD/KGD и результаты тестов сохранены. Ревью draft/runtime, хранения, authority, UI и COCO проведено на pinned SHA `d8c41bcecaf88919031783c10031e4b6f20483a8`; tree `7acadd60df6cdec028870b5ad4847b54ef16b3bc`. Новые ограничения ниже — консервативные проектные решения, подлежащие проверке G0, не утверждение runtime.

**Решение владельца 24.12.2026:** функциональный объём v1.4 зафиксирован, без расширения; завершить KP.01/G0 и последовательно приступить к G1 после подтверждения exit criteria. Это scope freeze, не подмена independent Architecture Admission; §14.8 фиксирует прогресс G0.

**Репозиторий:** alimbetov/ml-factory-annotation-studio; единственная ветка main.  
**Статический design baseline:** 3def3cc773e436f6009bfabd17c094efa822394f; tree 04a3fe3b3b7e75f5edcbadff5d983a7fc23ed7e2.  
**Статус:** 23.12.2026 владелец согласовал KD.01–KD.06 и KGD.01–KGD.02 (конкретизация version fence, внутреннего MOCK wire, координат и бюджетов); G0 IN DEVELOPMENT / exit BLOCKED (§12–13); G1 IMPLEMENTATION HOLD до прохождения G0. Нет согласования публичного API, новых таблиц или расширения продуктового scope. Никакого автоматического расширения runtime/Feature Freeze, новых публичных API, миграций или admission. Ни один существующий профиль не считается квалифицированным из этого документа.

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
- Координаты — непрерывные исходного канонического изображения, origin top-left, pixel-center, для landmark 0 ≤ x ≤ W−1, 0 ≤ y ≤ H−1 (W/H положительные целые). G0 oracle: COCO получает исходные значения без скрытой нормализации/округления. Pixel-center/Euler transform семантика должна быть доказана на fixtures, отличать существующие polygon boundary W-x от индексов пикселя W-1-x. Формула согласована в KGD.02; проверить согласованность Qt/COCO/transform по §14; не применять polygon helper вслепую; запрещены молчаливые clamp/guess.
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
- Independent ML consumer: pinned pycocotools parse + тренировочный smoke (finite loss, backward/optimizer step, valid prediction shapes) на совместимой модели во внешнем test environment. R1 consumer допускает custom K при однородной схеме на выбранном training set; mixed-K или несовместимые схемы с одинаковым K — отдельные совместимые recipes или явный отказ, не padding без контракта (§14.5). COCO OKS использовать только с утверждёнными per-landmark sigmas правильного K; human 17-point defaults не переносить на hand/industrial/anatomy. Без согласованных sigmas обязательны positional error, visibility/count/mapping checks и consumer smoke, OKS=NOT_APPLICABLE (не PASS). Human accuracy metrics и release thresholds утверждаются по домену, не выдумываются.

## 7. Единая матрица требований и критериев приёмки

KP.01–KP.13 — один пакет R9, не 13 независимых roadmap-стадий. KD.01–KD.06 согласованы в части scope; KP.01 IN DEVELOPMENT, KP.02–KP.13 OPEN / IMPLEMENTATION HOLD; текущий baseline статический. По каждой строке после G0 фиксировать точные file/symbol/test, implementation predicate и exact candidate SHA evidence в этой матрице; дефекты/реальные риски — существующий [defect register](../reviews/defect-register.md) с регрессионным тестом, без второго defect system.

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

Retain existing limits by reference, not relaxed: image ≤60M pixels and existing instance bound (200); history ≤256 MiB, overlay ≤512 MiB, incremental RSS ≤768 MiB on 16 GiB host; paint p95 ≤33 ms and input p95 ≤100 ms where these governing gates apply. Candidate resource caps: K≤512 per schema under v1.3 §13.4 (v1.2 historical cap 256); image-wide and byte limits unchanged; actual resource validation before activation; no silently truncating. Sparse point/edge overlay no extra full-image mask or full workspace load. Cancellation, large images, rapid selection, Qt native stability, project switching, damaged input, version mismatch, undo budget and backup integrity. Confirm exact governing resource protocol before test (do not silently change SLA); independent metrics/fixture inventory recorded.

Positive fixtures: human 17 slots, hand 21, industrial arbitrary non-skeletal slots; matched named slots, partial occlusion, two same-class instances, no-skeleton schema, valid origin, non-square flip/crop/rotation, reviewed real images with known licenses. Negative fixtures: duplicate IDs, schema drift, wrong point count, wrong skeleton index, missing v, invalid float, unknown project, all v0, incompatible transform, stale/locked/revoked revision, altered hash, invalid export target, out-of-bounds crop, unsupported crowd and mixed-K. Unit/contract → SQLite atomic regression → Qt actual → independent COCO and ML consumer → cross-OS and physical UAT. Reuse tests/desktop/test_geometry_tools_r14.py, test_editor_controls_actual.py, test_cv2d_multi_policy_gui.py, test_coco_import_preview.py, test_coco_import_transaction.py, test_cv2d_dataset_recipe.py, existing contract/recovery suites; focused new tests only where gap requires. No production inference dependencies.

## 9. Порядок исполнения и admission

G0 DESIGN: current exact-main inventory/consumer matrix, all §10 decisions, retained regressions baseline (known accepted external-risk status documented separately, no disable of gate). Stop on branch/SHA mismatch.  
G1 CORE: KP.02–08 model+validation → persistence/authority → actual UI/history/QC; profile remains blocked for training until G2.  
G2 EXCHANGE & DATASET: KP.09–12 transactional COCO/preview/profile/recipe + independent consumer, no change to existing strict wire or exports.  
G3 RQ: KP.13 actual cross-platform exact SHA, human UAT, audit, independent review and owner release decision. All KP predicates and applicable gates required for DONE; owner may document a separate bounded security exception, never relabel FAIL as PASS or claim full strict release. Status vocabulary AGENTS.md. No new mandatory workflow by default. All implementation commits only main, non-force expected SHA lease. Change control only via owner; implementation not initiated by publication of this candidate.

## 10. Решения владельца (KD.01–KD.06 OWNER AGREED, 23.12.2026)

| ID | Рекомендуемый выбор | Альтернатива / граница |
|---|---|---|
| KD.01 | Узкое исключение Feature Freeze: seventh target KEYPOINT_DETECTION, ручной IMAGE_2D, R9 | Только design HOLD; последующая активизация отдельно. |
| KD.02 | Универсальные category-specific ordered landmarks, optional skeleton, visibility states и explicit supervision; per-instance region обязателен для R1 | Point-only без region — будущий отдельный contract; не forced human skeleton. |
| KD.03 | COCO-first, existing authority + separate versioned point evidence bound to immutable revision; no legacy schema change | G0 утверждает exact logical/physical diff; новый DDL/wire/API только отдельным решением. |
| KD.04 | Manual-only, existing Canvas/Inspector, shared Undo/Redo, taxonomy/SARA and storage | AI pose adapter, separate editor, clinical/native medical — out of scope. |
| KD.05 | COCO Keypoints Import/Export + actual Preview + independent smoke, bbox-only not segmentation; YOLO Pose HOLD | Дополнительный exporter — change control. |
| KD.06 | Geometry transforms with explicit schema permutation/affine oracle, unknown/NA semantics, approved-only group split | G0 approves coordinate convention, quantitative tolerances/point budget and evaluation sigmas or NOT_APPLICABLE before implementation. |

**Решение владельца от 23.12.2026:** согласовать KD.01–KD.06, проработать и приступить к G0. Все шесть приняты как функциональные границы. Физический version fence, внутренний wire/mock exchange и количественные координатные решения согласованы в §12; публичный API, DDL и runtime не утверждены автоматически. Design freeze/переход к G1 только после G0 exit. Согласование не означает наличие реализованного Keypoints или расширение других функций.


## 11. G0 — Architecture Admission (рабочий baseline v1.1)

**Exact static baseline:** `dcf93ba599721f7a6a27af5c0380819c664532ac`, tree `168c990f7302b5fca9260fbc139dde3c4619c62f` (main). Прочитаны все 147 Python-файлов в backend/studio и desktop из полного рекурсивного дерева (850 entries, non-truncated); 0 ошибок получения. Это source/text inventory, не AST/call-graph и не выполнение. В этой области упоминание keypoint/landmark найдено только в запрете COCO import. Другие scripts/tests и schema consumers требуют закрытия транзитивного перечня перед G0 exit. Не считать исторические baseline новым PASS.

### 11.1. Инвентаризация потребителей

Ниже воспроизводимый индекс лексических совпадений по exact baseline (категории пересекаются; не утверждение полноты семантической инвентаризации). Шаблоны: geometry=validate_objects|transform_objects|coco_stats; revision=objects_json|_insert_revision|cv2d_revision_drafts; exchange=verify_evidence_set|require_submission_schema|trainingEligible|task-evidence.json; profile=PROFILES|OBJECT_PROFILES|ORIENTED_BOUNDING_BOX; mutation=geometry_intent_evidence|iste_revision_evidence|workspace_schema_family.

- **geometry (36):** `backend/studio/augmentation.py`, `backend/studio/augmentation_dedup.py`, `backend/studio/augmentation_replay.py`, `backend/studio/category_code_adapter.py`, `backend/studio/coco_export_preview.py`, `backend/studio/coco_import_preview.py`, `backend/studio/concept_segmentation.py`, `backend/studio/cv2d_geometry.py`, `backend/studio/cv2d_task_policy.py`, `backend/studio/data_quality.py`, `backend/studio/export.py`, `backend/studio/geometry.py`, `backend/studio/mask_operation_evidence.py`, `backend/studio/material_contract.py`, `backend/studio/material_visibility.py`, `backend/studio/mock_outbox.py`, `backend/studio/mock_qc.py`, `backend/studio/mock_submission.py`, `backend/studio/mock_train_augmentation.py`, `backend/studio/polygon_refinement.py`, `backend/studio/radial_refinement.py`, `backend/studio/roi_inference.py`, `backend/studio/rotation_augmentation.py`, `backend/studio/sara.py`, `backend/studio/sara_exchange.py`, `backend/studio/sara_review.py`, `backend/studio/segmentation.py`, `backend/studio/semantic_binding.py`, `backend/studio/semantic_export.py`, `backend/studio/service.py`, `backend/studio/smart_contour_geometry.py`, `desktop/app.py`, `desktop/client_shell.py`, `desktop/exchange_semantics.py`, `desktop/iste_ui.py`, `desktop/video_preview_ui.py`.
- **revision (23):** `backend/studio/ai_provenance.py`, `backend/studio/augmentation_dedup.py`, `backend/studio/augmentation_replay.py`, `backend/studio/coco_import_transaction.py`, `backend/studio/cv2d_revision_draft.py`, `backend/studio/db.py`, `backend/studio/export.py`, `backend/studio/mask_operation_evidence.py`, `backend/studio/material_contract.py`, `backend/studio/mock_outbox.py`, `backend/studio/mock_qc.py`, `backend/studio/mock_review.py`, `backend/studio/mock_submission.py`, `backend/studio/restore_provenance.py`, `backend/studio/sara_exchange.py`, `backend/studio/sara_review.py`, `backend/studio/semantic_binding.py`, `backend/studio/semantic_export.py`, `backend/studio/service.py`, `backend/studio/storage_inventory.py`, `backend/studio/typed_attributes.py`, `backend/studio/workspace_restore.py`, `desktop/client_shell.py`.
- **exchange (17):** `backend/studio/cv2d_dataset_contract.py`, `backend/studio/cv2d_dataset_recipe.py`, `backend/studio/cv2d_geometry.py`, `backend/studio/cv2d_preview.py`, `backend/studio/cv2d_revision_draft.py`, `backend/studio/cv2d_submission.py`, `backend/studio/cv2d_submission_schema.py`, `backend/studio/cv2d_task_policy.py`, `backend/studio/dataset_summary.py`, `backend/studio/mock_dataset.py`, `backend/studio/mock_dataset_delivery.py`, `backend/studio/mock_dataset_export.py`, `backend/studio/mock_outbox.py`, `backend/studio/mock_review.py`, `backend/studio/restore_provenance.py`, `backend/studio/training_class_mapping.py`, `desktop/client_shell.py`.
- **profile (12):** `backend/studio/cv2d_dataset_recipe.py`, `backend/studio/cv2d_preview.py`, `backend/studio/cv2d_task_policy.py`, `backend/studio/dimensionality.py`, `backend/studio/mlh915.py`, `backend/studio/rotation_augmentation.py`, `backend/studio/smart_contour.py`, `backend/studio/training_class_mapping.py`, `desktop/app.py`, `desktop/client_shell.py`, `desktop/cv2d_task_dialog.py`, `desktop/preparation_dialog.py`.
- **mutation (10):** `backend/studio/ai_provenance.py`, `backend/studio/cv2d_preview.py`, `backend/studio/cv2d_revision_draft.py`, `backend/studio/cv2d_submission.py`, `backend/studio/db.py`, `backend/studio/restore_provenance.py`, `backend/studio/service.py`, `backend/studio/workspace_restore.py`, `desktop/app.py`, `desktop/client_shell.py`.

| Владелец существующего инварианта | Точка интеграции и обязательная проверка |
|---|---|
| Geometry normalization | geometry.validate_objects перестраивает dict; неизвестные поля исчезают, POLYGON требует ≥3 точек, MASK не содержит polygon. Landmark не хранить в objects_json. geometry.coco_stats вычисляет raster area; запрет вычислять маску из support bbox как ground truth. |
| Draft transaction | cv2d_revision_draft._policy_bundle/_insert_task_evidence/_task_evidence_row, _context, save_runtime_geometry_draft, save_runtime_semantic_draft; service._insert_revision/_save_draft_in_transaction и overrides: сохранять один bounded immutable point content с revision, pin и digest; общие mutation/version guards до записи. |
| Policy authority | cv2d_task_policy.build_policy/verify_policy/_revision/build_evidence_set/verify_evidence_set, cv2d_policy_authority.publish/verify_pins/list_current; policy payload schema version dispatch, definitions embedded and hashed once, no duplicate catalog or writable definitions after publication. |
| Geometry Intent / ISTE | Existing intent / operation-chain evidence and families preserved; no point generation from mask; operations changing valid associated region—new proof or rejection. Multi-policy claims only when every policy independently valid; preserve legacy schema and no hidden projection. |
| Desktop | app.Canvas._commit_draft/_commit_shape, StudioWindow.save/approve/submit/reclassify_object, client_shell/exchange_semantics/workspace_history/cv2d_task_dialog: one draft controller, one undo command, guard all actual mutation actions and lifecycle events. |
| Review / submission | cv2d_submission.require_submission_schema currently requires effective family 7; 3.0.0/3.1.0 envelopes strict; mock_outbox, mock_review.preview/claim/decide, mock_submission, sara/sara_exchange/sara_review, review_workflow and receipt validation must use exact new content. Existing SARA boundary can reject unsupported profiles: prove exact linked source/receipt and independent review, not equivalence by naming. |
| Restore and archive | db._check_runtime_schema/connect/protect_cv2d_drafts, workspace_restore.verify_database, restore_provenance._verify_cv2d_drafts, authority_recovery and storage_inventory: verify cardinality/current references and exact evidence before publication; no old binary mutable access. Existing AS-DEF-009/010 OPEN; not closed by design. |
| Transforms / destructive actions | service.prepare_image/augment_parameterized/augment_rotation_profile/augment_batch, preparation/source_preparation, augmentation.apply, rotation_augmentation, augmentation_replay, dedup, source_family, deletion, rebind/reclassify, merge/split, retention: carry existing authoritative points+region together or deny. No silent drop on clone or class switch; actual source/child hash and replay fixtures. |
| COCO & dataset | coco_import_preview.preview rejects keypoints/num_keypoints; coco_import_transaction, coco_export_preview, export.project_coco_image, cv2d_preview, mock_dataset recipe/export/delivery and training_class_mapping: new dispatch and loss report; preserve six legacy profile golden bytes. Existing approval/recipe checks remain; candidate snapshot trainingEligible=false not overridden. |
| Resource/other | bounded package and metadata limits, worker cancellation, local/authority backup recovery, legacy/live transport reject unsupported capability; independent resource and consumer scripts need exact tests; no new AI/runtime dependency. |

### 11.2. Минимальная модель, версии и доказательство необходимости (KD.02/03; историческое предложение, принято в §12)

**Утверждён принцип:** один object ID/region, одна taxonomy authority, один policy/revision/receipt pipeline. Рекомендуемая конкретизация (G0 decision KGD.01, принято владельцем 23.12.2026; G0 exit required before code):

1. Policy: новая версия policy document только для KEYPOINT_DETECTION, same existing policy store (cv2d_policy_versions/current), schema definitions included by value in canonical pinned policy, ordered unique slot IDs, optional edges, per-class rules/flip map. Никакой отдельной таблицы schemas. Old policy bytes, digest, IDs and verify semantics unchanged.
2. Revision: use existing cv2d_revision_drafts.evidence BLOB + evidence_sha and existing policies/provenance BLOBs; proposed new evidence-set version with one authoritative bounded landmarks payload per revision (sorted by stable instance ID, each slot in pinned order; references schema/policy SHA, region role, explicit visibility/coordinates). Do not duplicate coordinates per policy. Canonical content digest binds original revision content and complete landmark payload; each policy evaluation references same digest. Recompute from committed bytes before review/export/restore. Existing old evidence-set version and strict legacy objects/annotation schema remain unchanged. The exact candidate JSON keys/types and cross-authority dispatch require golden/negative specification before G1; no permissive fallback.
3. Region: use existing Polygon/RLE or a manually asserted bbox represented through current rectangle path and explicit region role BBOX_SUPPORT_ONLY in typed evidence. True segmentation requires independent exact boundary/source proof. Legacy export paths unaware of role must reject the entire affected revision, not leak a rectangle as segmentation. For positive Keypoint R1 require ≥1 supervised slot and positive region; no crowd. Instance deletion/reclassification and geometry operations atomically validate all associated records.
4. Explicit workspace fence necessary: actual code accepts physical 0–12, maps 10→7, 11→8, 12→9; old software can mutate even if an unknown field is only inside a known BLOB. Candidate extend physical 13/14/15 for the corresponding 10/11/12 retained families (or minimal subset after compatibility proof), mark capability in version not a second mutable registry, preserve archive digest & intent/ISTE invariants, never migrate on open, one transaction explicit migration plus first typed revision. Old executable rejects before mutable open. No proposed new data table/column at this point; existing evidence table is reused, verify whether an authority/table migration is necessary separately. Existing MOCK authority currently supports physical version 0 only: candidate version 1 fence for new policy/archive capability, preserve old records/receipt digests, explicit isolated migration, older reader rejects; verify with actual old-reader startup, backup/restore and transaction interruption. New physical version IDs are reserved proposals, not implemented. Alternative storing raw points in old object JSON or silently extending old evidence schema rejected due to normalization/fence.
5. Internal MOCK exchange: candidate new explicitly versioned CV2D submission envelope (proposed 3.2.0) with same artifact filenames, full point content once in task-evidence.json, annotation context binds it by digest, profile COCO projection. v3/v3.1 exact byte/strict field semantics preserved. New dispatch must require Keypoints capability and cross-check typed payload, policy, review receipt, source and SARA chain; existing blanket family≠7 restriction must NOT be removed for old formats. New format only after independent review and schema decision; any unsupported SARA/receipt/authority branch fails closed. Public API/LIVE/Data Factory formats NOT changed. This is necessary because current submission rejects intent families and strict old envelope cannot transport points. If no safe integration proof, G2 remains BLOCKED rather than bypassing authority. No approval of new DDL/API/wire by publication.

### 11.3. Координаты, трансформации, бюджет (KD.06; KGD.02 принято владельцем; actual RQ pending)

Для G0 предложена конкретизация предыдущей границы [0,W) [0,H): **pixel-center index coordinates**, 0≤x≤W−1, 0≤y≤H−1, finite float, origin (0,0) — центр первого пикселя. Это более узкое поддерживаемое подмножество COCO для R1; допустимые внешние субпиксельные координаты между последним центром и краем изображения явно отклоняются до commit, не округляются. COCO projection прямой, без scale/shift автоматически. Geometry polygon helpers operate on continuous boundary W-x and are NOT reused unmodified. Предлагаемый inverse/round-trip tolerance 1e−9 px для чистых discrete transforms (design oracle); ≤1e−6 px affine computation tolerance, not human label accuracy or existing raster SLA.

| Операция | Oracle (W,H — исходные размеры) |
|---|---|
| HFLIP | (W−1−x,y) + утверждённая перестановка ID |
| VFLIP | (x,H−1−y), policy разрешение |
| 90 CW | (H−1−y,x), размер H×W |
| 180 | (W−1−x,H−1−y) |
| 270 CW | (y,W−1−x), размер H×W |
| Crop/Tile | (x−left,y−top); outside target center domain → без supervision с provenance; use reviewed existing region clipping |
| Resize | ((x+0.5)×W'/W−0.5,(y+0.5)×H'/H−0.5) only when exact image resampling convention verified; otherwise reject. If result outside target center domain for non-crop operation, block rather than clamp/drop. |
| Arbitrary angle/other | explicit actual renderer affine and region oracle required; disabled with reason until verified. |

Historical v1.2 G0 proposal (superseded only for K by §13.4): max K=256/class, ≤4096 slots/image across all instances, ≤512 undirected edges/schema, ≤8192 total canonical edges/image; ≤1 MiB canonical landmark payload; existing ≤4 MiB evidence-set/policy bundle, ≤2 MiB single policy, ≤32 policies, image ≤60M px, ≤200 instances, existing archive/metadata limits all remain enforced. Hard reject before allocation/commit, no truncation; sparse overlay, no dense mask for landmarks. Limit values are design choices to validate on actual native trial. Unknown/NA and visibility mapping per §3/6; UNKNOWN blocks approval, allowed NA not supervised, projected v=0 with loss provenance. OKS only with owner/domain-approved K sigmas; otherwise NOT_APPLICABLE, mandatory positional/visibility independent checks. Independent reference formula check (not application execution) on 5 fixtures incl. 1×1 and non-square fractional coordinates: 25/25 inverse round-trips for H/V/90/180/270. Add independent pixel orientation fixture, HFLIP label permutation, COCO edge/resize/crop and actual UI hit-testing before admission. Reference algebra does not prove Qt or augmentation parity.

### 11.4. Exact-SHA retained CI snapshot and risks

On source `dcf93ba599721f7a6a27af5c0380819c664532ac` queried push Actions runs (14, 32 jobs): 23 success, 1 failed, 3 cancelled, 2 in progress, 3 queued. This is an observed snapshot, not final count. [macOS geometry-kernels job](https://github.com/alimbetov/ml-factory-annotation-studio/actions/runs/51363690498/job/158690294501) 347 passed, 1 failed, 2 skipped; failure `test_offline_shared_authority_and_cas_isolated_recovery`, raises VideoError because FFmpeg/ffprobe unavailable in PATH; confirmed tool-environment missing, not Keypoints runtime regression. No gate weakened. Desktop Windows/Ubuntu ongoing, macOS queued; COCO/macOS and mlH915/macOS queued. Other cancelled macOS gates not PASS. Retained supply-chain AS-DEF-034 remains OPEN (Pillow release dependency); no strict PASS or covert waiver. Current code unchanged by this design revision. Preserve previously recorded AS-DEF-009/010; no new requirement considered verified from earlier SHA.

### 11.5. G0 remaining exit predicates and owner decisions

| Gate | State / evidence |
|---|---|
| KD.01–KD.06 business scope | OWNER AGREED (23.12.2026); manual 2D seventh target, COCO-first, unified authority. |
| KP.01 static runtime inventory | 147/147 Python modules read, textual consumer index and principal gaps documented; scripts/tests, actual call-graph/closure and fixtures still OPEN. |
| KGD.01 storage and exchange concrete version design | OWNER AGREED §11.2 / §12; no public API or arbitrary DDL; actual compatibility proof pending. |
| KGD.02 coordinate/budget design | OWNER AGREED §11.3 / §12; actual image/Qt transform oracle, real licensed fixture and domain review pending. |
| Retained regressions baseline | BLOCKED by macOS FFmpeg environment, incomplete/cancelled jobs and strict supply-chain issue; record exact evidence after remediation. |
| Existing review / recovery | BLOCKED for G1 exit until scope-specific independent design review and transitive compatibility proof; no reliance on SARA name or receipt alone. |
| **G0 overall** | **IN DEVELOPMENT; G0 exit BLOCKED** — design freeze not final; G1 HOLD. |

Next action within G0: KGD.01/KGD.02 agreed; close remaining exit predicates in §12. Do not add production feature code or mark KP.01 DONE until these exit predicates are evidenced. KP.02–KP.13 OPEN. Existing six profiles unchanged. 


## 12. G0 продолжение — решения владельца и contract design baseline v1.2 (23.12.2026)

Источник: `d16b709e0eee2e29dc508c01a881b7cc4d257df8`, tree `d39f11a7380ab199d898302a36891413679fb694`, main. Пользователь подтвердил KGD.01 и KGD.02 и направление G1 после выхода из G0. **OWNER AGREED** для обеих позиций, не для runtime admission. Никакой новой дорожной карты: это продолжение KP.01.

### 12.1. Зафиксированные решения

| Решение | Утверждённый design scope |
|---|---|
| KGD.01 | Existing revision-evidence BLOB + canonical digest; physical workspace 13/14/15 соответствуют 10/11/12 и сохраняют families 7/8/9 с отдельным capability fence; old reader before mutable open rejection; MOCK authority version 1; versioned internal submission 3.2.0 only; old 3.0/3.1 retain strict denial where applicable. No new table/column, public API, LIVE or Data Factory. Actual migration, exact wire schema and SARA admission proof remain required. |
| KGD.02 | Pixel-center coordinate domain §11.3; v1.2 historical hard caps 256 slots/class (v1.3 §13.4 proposes 512), 4096/image, 512 edges/schema, 8192/image, 1 MiB payload, existing caps; no rounding/cropping guess, no changed SLA. Actual native Qt/image/affine and reviewer qualification required. |

Предложенные номера версий считаются выделенными в рамках R9, не deployed. Prior workspace versions untouched until explicit transactional migration; capability based rejection before mutation also covers old authority version 0. Older readers that cannot prove support reject; no downgrade and no exception to old package guards. No approval of a separate schema registry or additional runtime dependencies.

### 12.2. Дополнение inventory scripts/tests

Прочитаны 244/244 Python-файлов scripts/tests на source SHA (74 scripts, 170 tests, 0 fetch errors). Use same lexical queries as §11.1; categories overlap; static text scan is not complete dynamic call graph or actual test proof. In combination with §11.1, 391 files read across these two pinned trees; runtime code identity between design-only commits is expected, verify exact tree diffs when starting G1. New landmark terms in existing scripts/tests: 0. Remaining dynamic dispatch, native handling, file schema contracts and independent golden replay must be traced per affected predicate.

- **geometry (31):** `scripts/qualify_ai_reference.py`, `scripts/qualify_cv2d_resources.py`, `scripts/qualify_sam_cpu.py`, `scripts/qualify_sam_qt.py`, `scripts/qualify_sara_real_photo.py`, `scripts/qualify_storage_design.py`, `tests/desktop/test_augmentation_dedup.py`, `tests/desktop/test_batch_augmentation.py`, `tests/desktop/test_continuous_masks.py`, `tests/desktop/test_cropmaster_donor_rq.py`, `tests/desktop/test_desktop_slice.py`, `tests/desktop/test_editor_controls_actual.py`, `tests/desktop/test_editor_r14_r15.py`, `tests/desktop/test_extended_augmentation.py`, `tests/desktop/test_geometry_tools_r14.py`, `tests/desktop/test_hybrid_vision_r0.py`, `tests/desktop/test_instance_separation.py`, `tests/desktop/test_mask_contract_r15.py`, `tests/desktop/test_professional_polygon_editor.py`, `tests/desktop/test_prompt_consistency_audit.py`, `tests/desktop/test_sara.py`, `tests/desktop/test_sara_contract.py`, `tests/desktop/test_sara_final_rq.py`, `tests/desktop/test_sara_manual_fixture.py`, `tests/desktop/test_smart_contour_native.py`, `tests/desktop/test_storage_consumer_inventory.py`, `tests/desktop/test_tile_boundary_audit.py`, `tests/desktop/test_universal2d_geometry_baseline.py`, `tests/desktop/test_universal2d_revision_draft.py`, `tests/desktop/test_universal2d_video_preview.py`, `tests/test_coco_preview_export_equality.py`.
- **revision (8):** `scripts/qualify_storage_design.py`, `tests/desktop/test_material_firewall.py`, `tests/desktop/test_restore_provenance.py`, `tests/desktop/test_semantic_binding.py`, `tests/desktop/test_storage_consumer_inventory.py`, `tests/desktop/test_taxonomy_activation.py`, `tests/desktop/test_universal2d_revision_draft.py`, `tests/desktop/test_workspace_publication.py`.
- **exchange (15):** `scripts/audit_dataset_leakage.py`, `scripts/qualify_sara_real_photo_pilot.py`, `scripts/qualify_storage_design.py`, `tests/contracts/test_universal2d_task_contracts.py`, `tests/desktop/test_cv2d_dataset_recipe.py`, `tests/desktop/test_cv2d_multi_policy_gui.py`, `tests/desktop/test_cv2d_native_exchange.py`, `tests/desktop/test_dataset_dual_delivery.py`, `tests/desktop/test_mock_dataset.py`, `tests/desktop/test_mock_dataset_export.py`, `tests/desktop/test_sara_four_origins.py`, `tests/desktop/test_source_family_submission.py`, `tests/desktop/test_universal2d_geometry_baseline.py`, `tests/desktop/test_universal2d_revision_draft.py`, `tests/desktop/test_universal2d_video_preview.py`.
- **profile (13):** `scripts/benchmark_onnx_profiles.py`, `scripts/qualify_ui_final.py`, `scripts/smart_contour.py`, `scripts/smart_contour_v2.py`, `tests/contracts/test_mlh915.py`, `tests/contracts/test_mlh915_golden.py`, `tests/contracts/test_universal2d_task_contracts.py`, `tests/desktop/test_cropmaster_donor_rq.py`, `tests/desktop/test_cv2d_multi_policy_gui.py`, `tests/desktop/test_data_preparation_final.py`, `tests/desktop/test_smart_contour.py`, `tests/desktop/test_smart_contour_v2.py`, `tests/desktop/test_universal2d_preview.py`.
- **mutation (4):** `scripts/qualify_storage_design.py`, `tests/desktop/test_universal2d_revision_draft.py`, `tests/desktop/test_workspace_r13.py`, `tests/desktop/test_workspace_schema_fence.py`.
- **landmark (0):** нет совпадений.

### 12.3. Versioned logical contract — design golden (not runtime wire/DDL)

1. New policy variant only KEYPOINT_DETECTION with independently verified canonical definitions: shape of definition `{schemaVersion,categoryCode,definitionId,version,slots,edges,hflip,minSupervised}`; policy pins full taxonomy/project/domain/guidelines. Slots ordered, named IDs, required/allowNA strictly boolean; slot IDs unique and bounded, max 64 ASCII characters `[A-Za-z0-9._:-]`; names bounded by 128 Unicode codepoints; definition version positive integer. Edges undirected, normalize endpoints by slot ordinal, sorted unique, no self edge; HFLIP null or exact ordered involutive permutation. Unknown keys rejected in new serializers; old policy serializers unchanged.
2. Canonical point content shape `{schemaVersion,baseRevisionContentSha256,instances}`; base digest refers to exact existing normalized revision content, NOT task-evidence itself. `instances` sorted unique by instance ID (existing canonical identifiers), exact associated object; each entry has `instanceId,definitionSha256,regionRole,points`. regionRole BBOX_SUPPORT_ONLY or TRUE_SEGMENTATION (latter requires independent actual geometry proof); points array exactly all slots in schema order, each `id,state,xy`, float normalized as Python float (normalize -0.0 to 0.0, reject bool/nonfinite; null for unlocated states). Multiple policies for same instance must resolve identical definition digest, region semantics and slot facts; incompatible requirements reject, no duplicate evidence. Policy hash itself pins the authorized definition; verify actual policy and contextual association, not just definition hash.
3. Existing canonical encoder uses json.dumps ensure_ascii=False, sort_keys=True, separators=(',',':'), allow_nan=False with UTF-8 and SHA-256. One point payload stored once inside new evidence-set version; digest is independently checked by contextual reader. Submission annotation context binds point digest, evidence-set contains both canonical payload and reference and policy results link to same digest. Receipt includes exact archive and revision evidence through existing authority without circular hash; old format never admits new evidence. Actual new envelope/receipt golden and schema validator dispatch before G1 exit / G2 activation as appropriate.
4. On draft editing UNKNOWN permitted; on Submit/approved positive training UNKNOWN forbidden, required slots cannot be NOT_LABELED, NOT_APPLICABLE allowed only by explicit schema, minimum supervised count enforced. Source outside crop becomes unlocated per crop provenance, not automatically valid required annotation. No-supervision/partial status not masquerading as negative. Recheck all consumers and avoid copying geometry region evidence as segmentation truth.

Small synthetic design vector (7x3 image, one bbox support instance, placeholder base-revision digest **not** an actual stored revision or authority approval); canonical hashes calculated with exact existing Python encoder convention:

Definition JSON:
```json
{
  "schemaVersion": "CV2D_LANDMARK_DEFINITION_1",
  "categoryCode": "001001001",
  "definitionId": "demo-three",
  "version": 1,
  "slots": [
    {
      "id": "left",
      "name": "Left",
      "required": true,
      "allowNA": false
    },
    {
      "id": "right",
      "name": "Right",
      "required": true,
      "allowNA": false
    },
    {
      "id": "center",
      "name": "Center",
      "required": false,
      "allowNA": true
    }
  ],
  "edges": [
    [
      "left",
      "right"
    ]
  ],
  "hflip": [
    "right",
    "left",
    "center"
  ],
  "minSupervised": 1
}
```
SHA-256: `c4ac60d6707a1ed4d61099b16644fe56aaebdf75e14136e15f3a1a5ed431ce81`.

Point content:
```json
{
  "schemaVersion": "CV2D_LANDMARK_CONTENT_1",
  "baseRevisionContentSha256": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
  "instances": [
    {
      "instanceId": "object-1",
      "definitionSha256": "c4ac60d6707a1ed4d61099b16644fe56aaebdf75e14136e15f3a1a5ed431ce81",
      "regionRole": "BBOX_SUPPORT_ONLY",
      "points": [
        {
          "id": "left",
          "state": "VISIBLE",
          "xy": [
            0.0,
            0.0
          ]
        },
        {
          "id": "right",
          "state": "OCCLUDED_LABELED",
          "xy": [
            6.0,
            2.0
          ]
        },
        {
          "id": "center",
          "state": "NOT_APPLICABLE",
          "xy": null
        }
      ]
    }
  ]
}
```
Coordinate numbers are canonicalized to Python float: [0.0,0.0], [6.0,2.0]. SHA-256: `7cea6442759afd499c288910cc00d1ad9dcdcf91777da058c2ed0615e03e5489`. COCO projection [0.0,0.0,2,6.0,2.0,1,0,0,0]; count 2, skeleton [[1,2]], NOT_APPLICABLE projects v=0 with internal provenance preserved. Local Python design oracle 1 accepted / 9 rejected (UNKNOWN, negative x, outside x, bool, NaN, duplicate/wrong slot, wrong schema digest, NA with coords, required NOT_LABELED). This oracle is limited synthetic reference calculation, not project validation, not adversarial or independent reviewer, no runtime or storage test; required golden replay with actual product bytes and old readers remains OPEN.

### 12.4. G2 independent consumer selected; fixture admission pending

Reuse existing external test-only environment from .github/workflows/ml-expert-training.yml (torch 2.6.0 / torchvision 0.21.0 CPU, not Desktop dependencies); select torchvision Keypoint R-CNN with weights=None and weights_backbone=None, explicit num_keypoints=K and class mapping including background index. Reference [TorchVision Keypoint R-CNN contract](https://docs.pytorch.org/vision/main/models/generated/torchvision.models.detection.keypointrcnn_resnet50_fpn.html). Inputs exact independently parsed frozen COCO, positive boxes XYXY, labels rank+1, points float[N,K,3], visibility and required semantics, no background targets. Use one compatible schema per training recipe, finite keypoint/all losses, actual backward/optimizer parameter delta and prediction shape; test-only deterministic CPU settings and no inference weight download. Independent pycocotools reads actual exported archive. Reuse existing external smoke workflow rather than add mandatory job; no runtime PyTorch. Library/versions recheck at actual G2 run. No use of default human sigmas on arbitrary K.

Real-fixture source candidate: official COCO 2017 person_keypoints val + image members, reuse source archive pin/license discipline from scripts/prepare_coco_photo_reference.py (existing fixture selections are segmentation categories, not Keypoints ground truth). Freeze image SHA, original annotation archive SHA, image license URL/attribution and permitted uses before import; use source-image groups; separate selected human/hand/industrial reviewed examples on explicit rights and independently checked point truth. Real fixtures not fetched/licensed/reviewed in this turn. Synthetic design vector above never substitutes for them. Domain thresholds and independent design reviewer remain OPEN.

### 12.5. Retained CI prerequisite remediation

Previous AS-DEF-036 confirmed source workflow .github/workflows/universal2d-kernels.yml installed video tools on Linux/Windows only and set MLF_REQUIRE_FFMPEG only on those runners. Correction: add conditional macOS Homebrew installation when either binary missing; Windows checks both commands; mandatory FFmpeg AND ffprobe executable/version preflight and MLF_REQUIRE_FFMPEG=1 on all 3 runners. Keep matrix, timeouts, pytest command and assertions unchanged. Local static validation: YAML parsed, matrix/timeout/pytest command unchanged, bash -n for macOS step, env check PASS. Actual macOS qualification pending; no test skip/xfail/relabel. Scope is existing qualification infrastructure, not runtime code.

Source Actions snapshot (32 jobs, 23 successes, 4 queued, 3 in progress, 2 cancelled; no finished failures in this particular snapshot, not PASS): Desktop Windows/Ubuntu and geometry macOS active; macOS Desktop/ISTE/classical/mlH915 queued; macOS COCO and native bundle cancelled. New candidate commit requires its own evidence. AS-DEF-034 upstream supply-chain still OPEN; accepted operational tolerance does not mean strict admission PASS.

### 12.6. Exit status and next actual work

| G0 predicate | Status |
|---|---|
| KD.01–06 + KGD.01–02 | OWNER AGREED |
| Runtime and scripts/tests source inventory | IMPL inventory read; remaining semantic/dynamic contract and schema closure OPEN |
| Canonical design vector | Reference computation 1 + 9 / 10 PASS; actual product bytes/old-reader proof OPEN |
| External ML consumer selection | DESIGN SELECTED; actual license-reviewed fixtures and independent real data admission OPEN |
| FFmpeg prerequisite | Correction authored, actual CI IN QUALIFICATION |
| Retained regressions/security/recovery | BLOCKED pending current exact-SHA gates, AS-DEF-009/010/034/036 still OPEN as applicable |
| Independent design reviewer | OPEN |
| **G0 exit / KP.01** | **BLOCKED** by remaining predicates; G1 HOLD, KP.02–13 OPEN |

No G1 feature implementation admitted from this design or infrastructure change. Once G0 predicates pass, sequential G1 model/validation → shared policy/revision + version fence/storage → actual Qt/HISTORY/quality integration. No need for further owner approval of KGD.01/02 unless a change to their chosen scope is required; no bypass of independent review or required qualification.


## 13. Native Keypoints Editor — детализация графического управления и Facial Landmarks (v1.3)

**Дата:** 24.12.2026. Source baseline `21addbb1aa2950dda87f32120f5bbbd6a49e5612`, tree `8224624dc8f4df208a2e1560181528412dcb0658`. Пользователь согласовал доработку ТЗ по ранее предложенному графическому управлению, Facial Landmarks, Face Mesh и Facial Action Units. Это owner-agreed функциональное уточнение в R9, не расширение за границы IMAGE_2D/Manual Only/COCO-first. Сохраняются KP.01–KP.13 и G0→G1→G2→G3. Новые KP.UI.xx — подпредикаты существующих строк, не параллельный roadmap/RTM. Реализация G1 HOLD до G0 exit; документ не утверждает готовность runtime.

### 13.1. Профессиональный рабочий интерфейс

Использовать **existing Qt Canvas / StudioWindow / Inspector / tool rail / icon registry / TaskPolicyAdminDialog**. Не создавать новое окно разметки, отдельное geometry kernel или отдельный store. Один доступный режим KEYPOINTS в профильной задаче; контекстные инструменты и действия внутри существующей панели. Icon-first, tooltip/accessibility name, active state; недоступность с конкретной причиной, прежние режимы/shortcuts неизменны. Все действия проходят существующие role/status/worker/gesture guards. Сохранить Light/Dark, 1280×800, 1440×900, HiDPI, keyboard-only coverage, не перекрывать canvas.

| ID / связь с KP | Действие | Сценарий и критерий приёмки |
|---|---|---|
| KP.UI.01 (KP.02,13) | Select / Select Instance | Выделение объекта и slot из canvas либо Inspector, однозначный instanceId. Перекрывающиеся лица: явный выбор объекта; tie-break по расстоянию, выбранному экземпляру и порядку слота, либо явный выбор из списка. Нельзя изменить соседний объект. |
| KP.UI.01 (KP.02) | Add Point | ЛКМ на исходном изображении устанавливает координаты только выбранного неразмеченного slot; после валидации один commit, перейти к следующему допустимому slot. Existing visible/occluded point не перезаписывать без явного Move/Replace. |
| KP.UI.02 (KP.02,05,06) | Move Point | Drag preview одной точки, mouse release validates; одна undo-команда, Escape/потеря capture/focus/material switch cancel без изменения. Вне bounds reject, no clamp/guess; поддержать числовой ввод X/Y в Inspector и точное позиционирование в pixel-center domain. |
| KP.UI.02 (KP.02,06) | Remove Point / Reset Slot | Убирает координаты, переводит в NOT_LABELED; определение и ID остаются в схеме. Для required slot допускается draft, Submit блокирован. Delete whole instance только existing action + confirmation; атомарно remove associated points/attributes. |
| KP.UI.05 (KP.04,08) | Visibility | VISIBLE / OCCLUDED_LABELED требуют coords; NOT_LABELED / UNKNOWN / allowed NOT_APPLICABLE требуют null. Changing to unlocated state explicitly clears coords in one history command; verify destructive transition cancel. Display state by glyph/label, not only color. Unlocated shown in list only, not origin ghost. |
| KP.UI.04 (KP.03,05) | Skeleton / Mesh Overlay | Show/hide points, edges, labels; contour vs dense eligible graph display; only edges with located valid endpoints; occluded edge dashed/marked, no fabricated points. Overlay toggle and zoom not draft mutating. Graph definition edits only in policy config. |
| KP.UI.08 (KP.13) | Validate | Existing QC entry produces ordered list of issues by instance and slot, select/jump to first issue; missing/invalid/schema/limit diagnostics. No auto-repair or automatic approval. |
| KP.UI.06 (KP.02,05,08) | Multi-instance | Each object has its own pinned definition, slot states and region; one current instance per edit; other overlays attenuated/read-only; no cross-face drift when switching selection, undo, review. |

Inspector: selected instance/class, schema name/version/digest (full accessible details), progress count labelled/required/unknown, searchable list of named points, state, X/Y editor, previous/next missing slot action, show/hide mesh and labels. For 468/478 slots virtualized/bounded list view or incremental rendering under existing budgets; no separate dense image raster, no second GUI data truth. View filtering by ID/name and selected region preset; optional contour/feature group maps are display-only derived from version-pinned verified preset; arbitrary custom schema remains fully searchable. Filter never changes slot order/export/supervision. Do not add canonical group fields or schema changes solely for a display feature.

Keyboard: reuse Escape, Enter/Return, standard Undo/Redo/Save, F (reset view), F11 (focus mode), Left/Right (asset navigation); existing use confirmed in desktop/app.py editor_shortcut (WidgetShortcut). New proposed canvas-only non-conflicting actions Delete (reset selected slot) and Tab/Shift+Tab only in explicit keyboard point-navigation context if focus traversal remains accessible; otherwise existing Inspector next/previous actions with distinct shortcuts chosen after inventory. Never intercept text-entry or modal keys, global selection, asset navigation, or job cancellation. Hover/selection/zoom/marker size in logical screen pixels with transform back to native coordinates. Acceptance: actual Qt mouse/keyboard events, overlapping face selection, multiple same-class instances, visibility changes, no-op/history counts, cancel during drag/focus/capture, locked/read-only/approved guards, repeated save/reopen, theme/HiDPI, no dangling editor references or native crash. Use existing desktop/app.py Canvas._commit_draft and StudioWindow.history_action/select_tool/sync_tools; studio_icons.py icon_button/refresh_icons/DisabledActionFeedback (no new icon framework). KP.UI.07 (KP.06,13) covers all history/shortcut regressions.

### 13.2. Настройка версионированных схем (KP.UI.03/04, KP.03/08)

Расширить existing Task Policy administration and pinned schema validation, do not create independent schema catalog. Administrator: choose class/scope and schema → add named landmark (stable ID), rename display label, order via explicit up/down, required/allowNA flags, optional min supervised count; connect two different landmark IDs, remove edge, define HFLIP pairs/self mappings; preview graph and validate; publish new immutable version. Duplicate names/IDs, unknown endpoints, self/duplicate undirected edges, illegal permutation/order, out-of-budget definitions rejected. Removing a definition slot in a new version cannot delete data in historical revisions. No editing existing published definitions; no implicit remap by index/name; explicit migration with preview, reversible association and review. Editing Skeleton in annotation mode is forbidden; overlay is derived. Default manual point placement one slot at a time; no auto-generated coordinates.

Preset catalog is **target schema compatibility**, not hardcoded model integration. Versions, ordered IDs, semantic names, topology, left/right permutation, source and licensing are verified before inclusion; no unreviewed copy of third-party topology assets or inferred mappings. Custom schema remains primary.

| Target preset | K | Scope |
|---|---:|---|
| Face Basic | 5 | Explicit chosen 5-point facial scheme; no implied standardized order |
| Facial Landmarks | 68 | Conventional contour/eyebrows/eyes/nose/lips; pin exact referenced indexing |
| Face Mesh | 468 | Dense 2D face slots; sparse contour overlay first, optional dense graph subject to §13.4 |
| Face Mesh + Iris | 478 | Alternative explicit 2D schema, extra iris slots; never auto-map 468↔478 |
| Human Pose | 17 | Named pose slots |
| Hand Landmarks | 21 | Named hand slots |
| Custom | 1–512 | Applicable to animals/technical/scientific points; graph optional |

[MediaPipe Face Landmarker documentation](https://developers.google.com/edge/mediapipe/solutions/vision/face_landmarker) describes a 478-point model with 3D coordinates and expression coefficients. It is a reference for compatibility only: **our R1 stores x,y in canonical IMAGE_2D, not z, 3D mesh triangles/surface, automatic landmarks, inference, blendshapes or video tracking**. 468 and 478 must have separately pinned definitions and reviewed transforms. If exact preset definition/rights unavailable, owner can author custom equivalent geometry but cannot claim standard compatibility until verified. No model/download dependency introduced.

### 13.3. Facial Action Units and observed facial expression (KP.UI.05, KP.04/08/11/12)

Manual facial motion annotations attached to **exact face instance**. Use existing taxonomy and typed instance attribute definitions/validation (`backend/studio/typed_attributes.py`: attributeDefinitions max 64, ENUM up to 100 values, INT/DECIMAL, required and scope checks; no new physical table, task profile or independent FACS store). Administrator configures applicable attributes per class in versioned taxonomy; same authority, same pinned taxonomy/revision, same SARA/independent review. Do not create or activate new taxonomy class IDs without owner-approved applicable snapshot. Facial attributes are optional per project/profile unless existing policy explicitly requires them. No hardcoded taxonomy changes. Use existing Inspector typed attributes renderer/entry points or a profile-specific view over those same fields. Multiple action units can coexist; do not represent as mutually exclusive emotion class.

Initial illustrative unit codes: AU1 inner brow raise, AU2 outer brow raise, AU4 brow lowering, AU6 cheek raise, AU12 lip corner pull, AU15 lip corner depress, AU25 lips part, AU26 jaw drop; AU45 blink is temporal and **not assessable as blink from a single image** (eye closure may be coded as separately defined visible attribute). Reference [IEEE Action Units overview](https://technav.ieee.org/topic/action-units/). These are design-level identifier examples, not reproduction of a proprietary coding manual or claim of certified FACS implementation. Each applicable unit uses categorical state PRESENT/ABSENT/UNKNOWN/NOT_ASSESSABLE; optional intensity only when an independently reviewed, rights-cleared versioned guideline defines its meaning and compatible constraints. Missing field/UNKNOWN/NOT_ASSESSABLE ≠ ABSENT; no training target for unknown/unassessable unit. If required by task policy, unresolved fields block or explicitly exclude affected target, not silently mark negative. If permitted by existing instance attribute rules, use augmentationPolicy REVIEW, never infer preservation of facial motions from transform/flip or derive AU from distance alone. All changes bind exact revision; approval resets/re-review according to existing authority. Do not conflate landmark visibility with unit observability.

Observed facial expression labels may be optional manually chosen instance attributes with explicit guidelines; they describe a depicted expression, not a person's internal emotion, health, intent, honesty, personality or identity. No biometric identification, face recognition, identity matching, sensitive inference, automatic emotion recognition, clinical claims, or temporal FACS coding. Use only authorized/licensed imagery, provenance and review; for identifiable real faces confirm appropriate permission, access and retention, no collecting unrelated identities. Prefer consented adults or properly licensed benchmark with documented allowed uses; avoid clinical/child imagery for initial fixture. No public/LIVE/Data Factory scope change.

COCO Keypoints export remains standard x/y/v + category definitions, skeleton and support region. Do not add nonstandard AU fields to standard COCO projection or silently discard them. COCO import does not infer AU values from points. Existing typed attributes stay in exact approved revision/provenance where admitted by new internal MOCK contract; separate expression/AU target export/training and new model/loss/evaluation are out of R1 unless separately agreed. In G2 manifest/QC report disclose that COCO keypoint projection does not contain AU training labels. Independent reviewer confirms observable labels, not hidden psychological states. Facial AU input is manual semantics, not ML profile #8.

### 13.4. Dense landmark resource design; G0 quantitative trial

v1.3 owner-approved design direction: raise per-schema K candidate from 256 to **512**, encompassing 468/478. Existing instance/image/byte ceilings unchanged: ≤200 instances, ≤4096 total slots/image, ≤1 MiB canonical point content, ≤4 MiB policy/evidence bundle, ≤2 MiB single policy, ≤32 policies, ≤60M image pixels, current archive constraints and SLA. With 478 slots a maximum of eight full faces fit the slot bound (8×478=3824, ninth rejected); all other slots count too. No truncation. If bytes/budget exceeded, fail closed before mutation/commit, report actual limiting count.

Existing KGD.02 **512 undirected edges/schema and 8192 total canonical edges/image** remain enforced for initial dense-point sparse-contour compatibility. Full dense wireframe/tessellation overlay may require more than 512 edges; candidate limit **1536 undirected edges/schema**, with 8192 image-wide edges unchanged, subject to exact licensed topology count, actual resource trial and explicit evidence-based G0 decision. Do not enable >512 edges by default or claim full dense graph compatibility until qualified; no silently reducing imported full graph or conflating sparse contour preset with full graph. If edge budget binds sooner than slots, report that distinct limit. Rendering show/hide/selected face filtering not a way to admit over-budget canonical graph. Deterministic topology normalization, no duplicate directed counting.

Local design byte calculation (synthetic Python canonical JSON, 8 instances ×512 slots, deliberately 64-char point IDs, 128-char instance IDs, OCCLUDED_LABELED + fractional coordinates): 4096 slots serialized point content **596280 bytes** versus 1048576 bound; headroom 452296. This is one reference calculation, not worst-case proof, not runtime or RSS evidence, not policy+archive measurement. Verify actual UTF-8/float serialization, multi-policy and combined evidence payload, near-limit history copies, Qt hit testing and sparse overlay on native 60MP images, stress 8 dense faces and rejection 9th, repeated zoom/pan/drag/switch/save/restore; no full-image copies for overlays. Keep governing SLA (paint p95 ≤33 ms, input p95 ≤100 ms, history ≤256 MiB, overlay ≤512 MiB, incremental RSS ≤768 MiB under existing protocol). If caps fail, G0 remains BLOCKED until an explicitly approved bounded design, no downgrade of existing gates.

### 13.5. Targeted acceptance extensions (single existing RTM)

| Existing requirement | Additional mandatory acceptance predicate |
|---|---|
| KP.02/06/13 | Actual Qt controls KP.UI.01–08: UI→handler→test trace, valid and canceled gestures, selected point vs region, keyboard focus, accessible labels, nonmutating overlay, single history record, restore same digest. |
| KP.03/04/05 | 5/68/468/478/17/21 and arbitrary compatible schema test vectors; actual reviewed ordered definitions, 512 edge/slot boundary and >limits rejection, 468 vs 478 incompatibility, correct subject left/right under HFLIP, unknown visibility, optional/required; real fixtures separate from synthetic. |
| KP.07/08 | Exact facial point and typed attribute revision persistence/restore, wrong face instance/taxonomy scope/unknown attribute reject, stale approved evidence invalidated, historical version immutable. Check SARA typed-attribute REVIEW/lineage and independent role authorization. |
| KP.09/10 | Actual exported point K/order/skeleton, v mapping and bbox truth independent pycocotools; preview dense points without mutation; no invented facial coding from COCO, no AU fields in standard projection; loss explicit. |
| KP.11/12 | Existing seven-target scope; training recipes one compatible schema, custom K external consumer finite losses, no automatic AU training or required extra model. Licensed real-face sample(s) and independent manual landmark/attribute review, preserve provenance; no claims from synthetic-only fixtures. |
| KP.13 | Three-OS Actual Qt 1280×800/1440×900/HiDPI regression + resource bounds + six legacy profiles, exact SHA. G0/13.4 trial and independent design review remain open. |

**Status update:** UI/face/FACS design refined, not implemented. Existing KGD.01 store/version/wire unchanged, KGD.02 coordinate domain and non-K guards unchanged. KP.01 IN DEVELOPMENT / G0 exit BLOCKED by transitive compatibility, real fixture/independent review and exact regression; G1 HOLD. No separate development track or new dependencies.


## 14. Инженерное ревью надёжности — v1.4 (24.12.2026)

Цель: довести контракт до однозначной реализации без новых сущностей, внешних API, моделей, пакетов разработки или изменения SLA. Статическая сверка текущего `main` выполнена по `cv2d_task_policy.py`, `cv2d_submission.py`, `cv2d_revision_draft.py`, `db.py`, `mock_review.py`, `review_workflow.py`, `typed_attributes.py`, `training_class_mapping.py`, `cv2d_dataset_recipe.py`, `geometry.py`, `desktop/app.py`, `desktop/cv2d_task_dialog.py`. Выявленные ниже риски — потенциальные дефекты интеграции R9, не доказанные сбои работающего Keypoints runtime. Все требования относятся к существующим KP, приоритет P0 для затронутого профиля.

### 14.1. Единый контракт состояния и атомарной ревизии (KP.02/03/04/07/08)

- Разделить структурно валидный редактируемый draft и submission-ready revision. Draft может содержать UNKNOWN/незаполненные обязательные точки и невалидную для обучения поддержку; всегда соблюдает схему, идентичность объекта, координатный домен, типы, лимиты. На submit/review/export применить полный policy check; не ослаблять действующую `_revision` / `check_payload(complete=True)`. Повторное открытие draft сохраняет все состояния, но не создаёт утверждённое доказательство.
- Единственный авторитетный объект — существующая revision + versioned point evidence, связанная с ней и политикой. Не заводить параллельный mutable store. Canonical bytes, нормализация -0.0, строгий тип чисел без bool/NaN/Inf, дубликатов ID, неизвестных полей; заполнять все ordered slots ровно один раз. Изменение геометрии, координат, visibility, schema/definition digest, значимых typed attributes или policy должно менять соответствующее canonical evidence/revision identity; no-op и overlay-only не меняют её. Никакой циклической digest-зависимости. Проверить детерминизм UTF-8, порядка и воспроизводимость после save/reopen/backup/restore.
- Определение схемы неизменно после публикации, редактирование создаёт новую версию с явным expected version/digest. Старые ревизии и схемы читаются по собственным pinned версиям. Любая явная remapping операция: preview, полный отчёт о потерях, подтверждение, новый draft и новая проверка (без автоматического перевода статуса APPROVED). Схема не наследуется по имени класса. Несовместимость нескольких policy на объекте блокирует мутацию. Контроль роли/таксономии на backend, не только disabled GUI.
- Existing SARA/approval authority остаётся источником истины. Изменение авторитетных фактов инвалидирует текущую готовность/approval; исторические receipt неизменяемы. Повторное submission с теми же байтами — только по существующему idempotency contract; stale revision/policy/receipt, отзыв, чужая роль, другой объект или altered bytes отклоняются. Не превращать candidate-ready в approved.

### 14.2. Workspace / MOCK authority / wire compatibility (KP.07/08/09/13)

- Факт: workspace physical 10/11/12 → family 7/8/9, текущий setter использует family+3; нельзя после появления 13/14/15 автоматически понижать physical version. Нормативный mapping: 10→13, 11→14, 12→15; обратные переходы запрещены. Повторная установка той же family сохраняет R9 fence; смена family разрешена только по существующему явному переходу с сохранением её R9 capability. Новые базы/копии/backup/restore не подменяют schema family. Для pre-10 исторических форматов сначала штатный legacy upgrade, без открытия R9 mutable в старом бинарнике.
- Старый поддерживаемый reader должен отклонять будущую physical version **до любого writable open, WAL/schema setup или изменения файлов**. Проверить реальными поддерживаемыми бинарниками, включая authority v1; более старые версии без доказанного guard не допускаются к R9 путям. Preflight/recheck не равно эксклюзивной миграции. Исключить одновременный запуск старых писателей; если нельзя доказать — изолированный путь и отказ от in-place upgrade. Не предполагать, что SQLite lock одного файла блокирует другой.
- Workspace и MOCK authority — разные SQLite базы; не обещать общую транзакцию. Явная offline migration: проверить версии/владельца/отсутствие writers, согласованную копию обоих DB+CAS с проверкой digest, локальной транзакцией поставить authority fence, затем workspace fence (и соответствующий local payload при необходимости), проверить согласованность пары и только тогда включить capability. Mixed/interrupted/unknown pair: блокировать R9 и записи, не понижать версии; idempotent resume после проверки либо восстановление согласованного комплекта в изолированном месте. Проверить fault injection до/после каждого durable шага, WAL/crash, повторный запуск, disk-full, backup/restore, конкурирующий процесс. Не добавлять таблицу/столбец без отдельного доказательства необходимости.
- Факт: действующий cv2d_submission строго проверяет family 7, v3/v3.1, требует saraProvenanceSha256=null и выбирает validate_any по текущему признаку v3. Для 3.2.0 требуется отдельный explicit version dispatcher; unknown, malformed и mixed envelope отклоняются, не попадают в legacy fallback. Не ослаблять v3/v3.1 и legacy family guard. Новый wire связывает canonical point evidence, base revision, policy, archive, точную authority receipt и при необходимости родительскую SARA lineage; доказать соответствие действующему authority contract, не подставлять null вместо обязательного доказательства. Если путь не доказан, G2 BLOCKED. Никакой публичный API/LIVE не меняется.
- Legacy output для действительно legacy материалов допустим только при доказанном отсутствии R9 evidence/ancestry и исходной применимости строгого старого контракта (включая effective family 7); старый формат никогда не используется для сокрытия R9. Неизменённые шесть профилей проверять byte equality там, где контракт детерминирован, и штатную semantic equivalence там, где известны изменяемые служебные поля. Не смешивать исторические digest и новые.

### 14.3. Native Qt editor и геометрическая надёжность (KP.02/04/05/06/07/13)

- Единственная координатная authority — каноническое изображение после уже применённой ориентации/декодирования. Pixel-center [0,W−1]×[0,H−1], fractional allowed. Если renderer отображает pixel boundaries в [0,W]×[0,H], центр (x,y) рисуется по (x+0.5,y+0.5); обратная конверсия через фактическую inverse viewport transform и −0.5. Конкретное соответствие renderer доказать на Actual Qt, EXIF, HiDPI, zoom/pan, 1×1, последнем пикселе и дробных значениях. Никакого молчаливого округления, clamp или polygon W−x helper. Выход за домен: отказ от коммита с причиной.
- HFLIP выполняет геометрическую трансформацию и явную subject-left/right биекцию и инволюцию утверждённой схемы; отсутствие нужного mapping блокирует augmentation. Crop, потерявший обязательную точку, не допускается в supervised target; не заменять координаты на v=0 без явного правила и lineage. TRUE_SEGMENTATION и BBOX_SUPPORT_ONLY сохраняют свой region role при редактировании. ISTE split/merge/copy/удаление объекта не дублируют и не оставляют orphan points; если нет доказанного сопоставления, блокировать конкретную опасную операцию с причиной, не нарушая legacy behavior.
- Gesture context: project/workspace, asset, expected revision/draft generation, policy/schema digest, instance, slot, gesture generation. Проверять перед commit/save и при async callbacks; при смене изображения, объекта, контекста, потере focus, Esc, удалении или cancellation старые mouse-release/worker callbacks ничего не мутируют. Один drag — одна history transaction; cancel/no-op — ноль. Undo/redo восстанавливает точные point facts и геометрию единым состоянием; визуальные переключатели/zoom не dirty. Не перехватывать Delete при focus в текстовом поле; explicit point vs instance deletion и доступные названия/tooltip.
- В UI показывать конкретную причину блокировки (schema mismatch, unknown visibility, slot/edge/byte limit, stale context, authorization etc.), не crash и не generic success. Скелет/точки/labels относятся к выбранному экземпляру, не ко всему изображению. Групповые операции atomic: все изменения либо none. Сохранение и восстановление проверяют digest, запрещают silent partial merge.

### 14.4. COCO, bbox и видимость — единая проверяемая проекция (KP.05/09/10/12)

- Различать support и segmentation truth. Для BBOX_SUPPORT_ONLY принять только доказанный axis-aligned rectangle с корректными continuous boundaries: x/y=min, w/h=max−min >0, area=w*h, segmentation=[]. Не rasterize его в фиктивную маску. Для TRUE_SEGMENTATION использовать действующий independently verified COCO mask/bbox/area pipeline; нельзя принимать polygon без подтверждённой raster semantics. Не переписывать старый COCO area/bbox contract.
- Для R1 выбрать консервативное требование supervised points внутри положительного support bbox: x≤px<x+w, y≤py<y+h; точка не обязана попадать в foreground mask (occlusion), но вне bbox блокирует submission/training/export. Draft допускает исправление: аннотатор явно меняет support/точку либо исключает изображение согласно §14.5. Никакого silent bbox expansion, скрытого v=0, ложной segmentation. Проверить 1×1, дробные coordinates, правую/нижнюю границу и origin независимо.
- COCO v — целое 0/1/2 (не bool); v0 строго (0,0), v1 occluded labeled с координатами, v2 visible; count точный, ordered K, 1-based skeleton, no crowd R1. UNKNOWN блокирует; NOT_APPLICABLE разрешён только политикой и сохраняется внутри evidence, его v0 projection отмечает loss. Import v0 → NOT_LABELED, не выводить NA/UNKNOWN из нулей; v1/v2 в origin валидны. Reject nonfinite, invalid IDs, duplicate edges, wrong count or order; no default OKS sigmas для custom schemas.
- Import: внешнее стандартное COCO не обязательно содержит hash изображения; не доверять filename или совпадению dimensions. Привязать явно выбранный actual canonical image (проверенные bytes/digest, dimensions/orientation) к source reference и авторитетному asset; ambiguity — отказ. Категории сопоставить явно по ID/name и ordered semantic definition, skeleton/flip semantics; preview фиксирует исходный digest, asset/draft revision, policy/schema, mapping и loss. Commit проверяет неизменность контекста и consumer digest, stale/replayed preview не меняет draft; transactional all-or-none. Preview показывает реальные serialized bytes, не альтернативную визуальную интерпретацию.

### 14.5. Training integrity, coverage и frozen dataset (KP.08/09/11/12)

- Одинаковый K **не означает совместимость**. В одном training recipe R1 требуется один pinned ordered semantic schema signature (slot IDs/definitions/order, visibility semantics и явно проверенное cross-class соответствие при применимости; сохранять версии/digests, mapping). 468 vs 478 и 68 vs другая 68 с перестановкой/иным смыслом несовместимы без явного доказанного идентичного mapping; отдельные recipes, никакого padding или implicit remap. Label mapping mlH915 остаётся canonical, legacy mapping не изменять.
- Coverage contract: для каждого изображения все in-scope экземпляры целевого класса учтены. Не допускается тихо удалить один проблемный/неразмеченный/crowd объект и оставить изображение как полностью размеченное: модель получит false negative. Неучтённый экземпляр, all-v0/insufficient supervision, UNKNOWN, unresolved coverage, недопустимый crowd — fail closed для всего изображения в данном recipe, если нет уже поддерживаемого независимого ignore contract (новый ignore формат не входит в R1). Negative only при явном reviewed absence; out-of-scope категория следует pinned policy, не выводится из отсутствия аннотации. Optional v0 по правилам схемы допустим только при полном required/minimum supervision. Coverage подтверждается человеком, а не заявлением алгоритма о полноте.
- Recheck exact approved revision, policy, receipt, coverage, CAS digest при freeze/serialization и перед publication с защитой от stale state. Revocation до публикации блокирует её; после freeze опубликованные исторические bytes неизменны, новый admission/reuse проверяет актуальную пригодность, не обещает отозвать внешние копии. Split сохраняет действующую group-based leakage prevention; для лиц использовать только разрешённые pseudonymous group identifiers, если предоставлены, без идентификации/распознавания; если нет надёжной subject grouping, не утверждать subject-disjoint качество. Утверждённые six-profile recipes unchanged.

### 14.6. Мимика и facial schema (KP.03/04/08/11/12)

- Ручные наблюдаемые facial actions — существующий typed attribute contract в scope конкретного face instance, taxonomy и revision; UNKNOWN/NOT_ASSESSABLE не являются ABSENT. Статические кадры не доказывают динамический blink (AU45) либо эмоциональное состояние; фиксировать только разрешённый наблюдаемый признак с ограничениями конкретного атрибутного определения. Независимое review по pinned schema, no auto inference, biometric identity, diagnosis or emotion classifier. Никаких AU в standard COCO Keypoints; loss/metadata только в existing versioned provenance, не создавать восьмой ML profile.
- 5/68/468/478/17/21/custom — целевые варианты, production preset лишь после проверки точного лицензированного ordered definition, названий, зеркальной семантики, допустимой topology и golden fixtures. Не подменять dense mesh упрощённым графом под тем же именем. Реальные изображения с разрешением на использование и независимой ручной reference-разметкой отдельно от synthetic. Набор тестов для каждой активируемой схемы включает видимые/окклюдированные/ненаблюдаемые точки, край изображения, >1 instance, left/right, ошибочные mappings. Human accuracy/annotation effort измеряется по заранее утверждённому domain protocol; без утверждённых порогов и real UAT нет заявления о human accuracy.

### 14.7. Один нормативный бюджет (KP.02/03/05/07/13)

| Ограничение | G0 design target |
|---|---|
| Slots/schema | ≤512 (supersedes 256 historical candidate; includes 468/478) |
| Slots/image across all objects | ≤4096 |
| Canonical undirected unique edges/schema | ≤512 |
| Total canonical edges/image, irrespective of overlay visibility | ≤8192 |
| Actual canonical point bytes (UTF-8) | ≤1048576 |
| Retained policy/evidence caps | bundle ≤4 MiB, policy ≤2 MiB, ≤32 policies |
| Retained material/object caps | ≤60M pixels, ≤200 instances; existing archive limits |
| Existing governing resource/SLA | 16 GiB host, history ≤256 MiB, overlay ≤512 MiB, incremental RSS ≤768 MiB, paint p95 ≤33 ms, input p95 ≤100 ms |

1536 edges/schema — **not approved**, separate candidate calculation inside G0 only; >512 rejected until an evidence-based amended decision. Render culling/visibility does not reduce canonical counts. Check before large allocation, bounded parse, per-operation and aggregate budget, actual serialized byte counters, no truncation. If UI trial fails, resolve within existing bounded design; do not weaken retained gates. Canonical bytes and memory estimates are distinct; actual measurements required.

### 14.8. Qualification — make failures observable; no extra stages (KP.01–13)

| Existing gate/KP | Mandatory independently checkable acceptance evidence |
|---|---|
| G0 / KP.01 | Pinned consumer/authority inventory, exact version and digest contracts, legacy baseline SHA with honest CI statuses, version transition/restore protocol and supported historical versions, design vectors incl. negative cases, schema definition sources/licenses & fixture manifest, agreed resource and human protocols, independent design review + owner admission; no circular requirement to have completed G1 runtime before G1 starts. Design trials mandated by §13.4 remain required; decide feasibility using actual relevant native path/probe, not a release claim. |
| G1 / KP.02–08 | Actual native click/drag, occlusion/NA/UNKNOWN, undo/redo exact state, focus/switch/delete race injection, atomic storage save/restore, old binaries/fence/partial migration/crash/role/SARA closure as applicable to core, invalid inputs and budget boundary +1 fail without side effects. Run retained legacy geometry/editor/history/recovery tests. |
| G2 / KP.09–12 | Exact wire dispatch/golden, actual authority-approved evidence, COCO precision/count/bbox/area/skeleton independent oracle, preview stale/tamper/atomic import, same-K incompatible recipes, image coverage/negative/revoked/stale cases, split/leakage and published artifact bytes. Pinned external consumer finite loss/backward/optimizer/prediction and real reviewed dataset; no training admission before all applicable tests pass. |
| G3 / KP.13 | All applicable required tests PASS on exact candidate SHA (Ubuntu/Windows/macOS), no substituted mocks or skipped mandatory case; native 1280×800/1440×900/HiDPI, near-cap RSS/history/overlay/SLA; actual legacy six profiles, storage/recovery, regression register; domain UAT/metrics, independent review, owner production decision. Known unrelated security/CI exceptions remain explicitly unqualified, not converted to PASS. |

Local v1.4 standalone Python reference check: 24/24 expected cases (COCO visibility and numeric types, pixel domain, bbox bounds, digest-change and slot ordering, image coverage, monotonic fence mapping). Not actual app, SQLite migration, Qt, authority or independent qualification; no gate closure.

For deterministic cases require 100% expected accept/reject, zero unauthorized/partial mutations, exact canonical digest replay and existing governing numeric tolerance only; no invented loosened tolerance or success percentage. Each test case maps to existing KP ID, fixture digest, exact source SHA, platform, observed vs expected, result and failure evidence. Negative tests must assert no DB/CAS/revision/history side effects, not only error text. Test names in defect register are planned scenarios, not claims of existing test files. G0/1/2/3 status remains as previously defined: KP.01 IN DEVELOPMENT, G0 exit BLOCKED; G1 HOLD. This revision is design remediation and does not change runtime or CI configuration.


**G0 checkpoint — functional scope freeze, 24.12.2026.** Owner confirmed v1.4, no new requirements or stages. Exact inspected main `df142dc8016b29abafb2b90fb87d05886cc3fcfc`, tree `b3d395cb0b3b06ac4fdf82b81d74a0b75f6e2f73`. Executed existing source modules in an isolated Linux Python/Pillow 13.0.0 / SQLite 3.55.0 environment; no edits to runtime or retained tests.

| Existing G0 predicate | Evidence and residual work |
|---|---|
| Workspace and MOCK authority fence baseline | 26/26 local actual calls to unchanged `db.connect`, `transaction(write=True)`, `preview_readonly_scope` with physical workspace 13/14/15 and MOCK authority 1, both committed DB and WAL scenarios (24 rejects before writable open, unchanged DB/WAL bytes; 2 positive version-0 reads). Existing `tests/desktop/test_workspace_schema_fence.py`: 5/5 unittest methods PASS (including version/table mismatch, WAL, archive extension/downgrade, missing/no-op triggers). Actual module source SHA-256 `3d300d5ce06aee7b7df059fa80451bbcbd516d6b2a3b93ae3a4b3e424d23a3fe`. Synthetic DB fixtures, not historical executable or R9 migration qualification. |
| Canonical image coordinate baseline | 39/39 local actual `images.import_image` / `transpose_png` cases PASS: synthetic 1×1, 3×2 and 2×5 exact distinct pixel fixtures, EXIF orientations 1–8, 5 H/V/90/180/270 transforms each. All actual output pixel positions checked against explicit reference mappings; canonical dimensions and import SHA verified. Source SHA-256 `b59353284bd5324a639b71ac1400132423dd6a1e8b94dae0c194df23d49adc91`. Not native Qt hit-testing or full semantic transformation. |
| Current CI | Snapshot on inspected SHA: 21 successful, 5 running, 6 queued (32 jobs across 14 runs); no failed at observation. Not a complete qualification; evidence cannot transfer as exact-SHA PASS to later commits. Standalone supply-chain admission not inferred from this snapshot. |
| Remaining design evidence | Exact consumer/authority dispatch and schema mapping closure, supported old reader/transition and restore protocol confirmation, reviewed licensed ordered schema definitions and real fixture manifest, actual native Qt/near-cap feasibility probe under governing limits and human protocol, independent design review. Local executor lacks PySide6/PyQt and full desktop dependencies; no real human/domain review performed. |
| Decision | OWNER SCOPE FROZEN; KP.01 IN DEVELOPMENT, G0 exit BLOCKED, G1 HOLD until applicable mandatory G0 predicates pass. Previously recorded design choices and budgets unchanged. Do not open new functional scope, new roadmap or implement production R9 before Architecture Admission. |

No defect register closure based on these probes. Repeat applicable retained cases on the eventual exact candidate SHA. Next work is evidence closure within KP.01, not further feature specification or a new approval cycle for already frozen scope.


**G0 native feasibility checkpoint (24.12.2026; unchanged v1.4 scope).** Source inspected and executed: `a5506440c18fe778e87a7d8f31c6d7fb4d91205a`, tree `95dbf05171564ec6d0d6a3219bad49726eaf12f9`. Actual sparse checkout of main and pinned PySide6-Essentials 6.12.1 + retained requirements installed in isolated temporary directories. Reproducible design-only script [qualify_keypoints_design.py](../../scripts/qualify_keypoints_design.py), SHA-256 `192191c9a368d33eb546670a9361c97cda0aeb46bd402ccb95b47e23e9b31e6f`; no production modifications or new workflow. Actual existing Canvas image/paint/viewport path, disposable synthetic sparse overlay, native QTest gesture and canonical serialized design history, not actual R9 editor, persisted authority or renderer admission. Linux offscreen host 10.45 GB RAM, not the governing 16 GiB cross-platform/UAT environment.

| Viewport/DPR | Slots / edges | Drag paint p95 ms | Pan paint p95 ms | Full gesture p95 ms | Observed targets |
|---|---:|---:|---:|---:|---|
| 1280×800 / 1 | 4096 / 4096 | 4.328 | 9.371 | 34.483 | PASS |
| 1440×900 / 1 | 4096 / 8192 | 7.312 | 14.236 | 49.982 | PASS |
| 1440×900 / 2 | 4096 / 4096 | 12.850 | 30.687 | 70.657 | PASS |
| 1440×900 / 2 | 4096 / 8192 | 13.135 | 36.850 | 63.969 | FAIL paint |
| 1440×900 / 2 repeat | 4096 / 8192 | 11.726 | 20.663 | 55.967 | PASS |

Each case: actual 60 MP source; 27 coordinate round-trip cases incl. 1×1/fractional/zoom/pan, 3 over-budget rejection cases (slot/instance limits), 50 completed gestures and exact canonical snapshot restore; 20 pan/zoom paint samples. 135 coordinate cases, 15 designed rejects and 250 gestures across 5 runs. Max observed point payload 472247 B, canonical history 23612625 B (not actual production history memory), actual retained Canvas display cache 20736000 B (not total overlay), whole-process high-water minus pre-overlay baseline ≤33628160 B (Linux process measurement; not complete combined runtime). R9 design path uses canonical point/line cache, world transform, cosmetic pens, incident-edge update and retained current canonical bytes rather than constructing per-edge Qt objects or reserializing on every event. Earlier uncached trial 41.536 ms drag paint and 111.789 ms full gesture; intermediate cached version still missed pan targets, one intermediate HiDPI repeat missed gesture at 101.753 ms. Final repeated HiDPI pan failure 36.85 >33 remains OPEN; do not select the passing repeat as full qualification. No SLA relaxation. AS-DEF-040 tracks the design risk. Probe exits nonzero when observed targets fail; no mandatory CI or R9 production activation added.

**Preset source checkpoint (KP.03/05)**: verified pinned upstream MediaPipe v0.10.21 (`cad7f3ab99ebf175947e40c5252c642612aae927`) source bytes and topological counts; [LICENSE](https://github.com/google-ai-edge/mediapipe/blob/cad7f3ab99ebf175947e40c5252c642612aae927/LICENSE) Apache-2.0, SHA-256 `8707eef0533987efc5b155d64761eeb6e20793f50b9bd1a68dad1cf4719d0ed8`; [face_mesh.py](https://github.com/google-ai-edge/mediapipe/blob/cad7f3ab99ebf175947e40c5252c642612aae927/mediapipe/python/solutions/face_mesh.py) SHA-256 `81473ff2c9f1f04359d8bd96eaa70c6d7839d3706f2867434393266855696187`; [face_mesh_connections.py](https://github.com/google-ai-edge/mediapipe/blob/cad7f3ab99ebf175947e40c5252c642612aae927/mediapipe/python/solutions/face_mesh_connections.py) SHA-256 `cc7171e44d0612db38720cb2fd2516c395992cdd7457efe341543be6f3c22d87`; [hands.py](https://github.com/google-ai-edge/mediapipe/blob/cad7f3ab99ebf175947e40c5252c642612aae927/mediapipe/python/solutions/hands.py) SHA-256 `4eea13e0f63eae5cf2dc21448ea78df38f4c90a2a36f43f1db8d8797f788b51a`; [hands_connections.py](https://github.com/google-ai-edge/mediapipe/blob/cad7f3ab99ebf175947e40c5252c642612aae927/mediapipe/python/solutions/hands_connections.py) SHA-256 `2874a1a5ee28492ca464624d46561280f3586eec9a2be809d800240551f63d3d`. Actual canonical undirected counts: face contour 124 edges (max endpoint 466), iris 8 (max 477), full tessellation 1322 (max 467), hand 21 (max 20). Contour/iris graph counts fit the frozen 512 cap; tessellation explicitly does not, stays unsupported without separately approved evidence under existing §13.4. This is provenance/topology source verification, not a complete reviewed slot definition, HFLIP semantic mapping, imported preset or license approval for model/data. No third-party source copied into runtime. COCO official [terms](https://cocodataset.org/dataset/termsofuse.htm) distinguish CC BY 4.0 annotations from individually licensed images; actual real image fixture manifest, rights, reviewed reference labels, and human protocol still OPEN. 5/68/custom and remaining ordered schema/mapping validation OPEN as applicable.

**Gate:** G0 IN DEVELOPMENT / exit BLOCKED; G1 HOLD. Native feasibility is demonstrated but not stable at all target workloads. Independent design review, semantic/authority closure, reviewed fixtures and full exact-SHA retained CI qualification still required. No scope expansion.
