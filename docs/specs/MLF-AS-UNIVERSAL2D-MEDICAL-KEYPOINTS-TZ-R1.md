# MLF-AS-UNIVERSAL2D-MEDICAL-KEYPOINTS — Техническое задание v1.4
## Единая Universal2D платформа: Native Pixels, DICOM SEG, Scientific Measurements и последующее Anatomy Keypoints

| Атрибут | Значение |
|---|---|
| Продукт | ML Factory Annotation Studio Universal2D |
| Редакция | v1.4 · 18.12.2026 |
| Репозиторий | alimbetov/ml-factory-annotation-studio |
| Ветка проектирования | docs/universal2d-medical-scientific |
| Исходный baseline main | 7574a78b6357734d5e4147c84e3db78a3f08396a |
| Статус | FUTURE DIRECTION / DESIGN CANDIDATE / IMPLEMENTATION HOLD |
| Решение владельца | Согласована единая платформа 2D-аннотации для промышленности, Computer Vision, медицины и науки; DICOM Native + DICOM SEG первыми, научные измерения и применимые семантические политики ISTE на существующем ядре, затем самостоятельное Anatomy Keypoints |
| Назначение | Research Use Only; Assisted Only; IMAGE_2D |
| Допуск | Только документация; отдельное решение владельца после существующей квалификации |

## 1. Цель и нормативная связь

Подготовить профессиональное расширение Universal2D для медицинского, научного и промышленного Computer Vision: точные двумерные медицинские пиксели, разметка регионов, воспроизводимый обмен бинарными сегментациями и, следующим самостоятельным расширением, универсальные именованные точки/анатомические ориентиры.

В v1.1 развитие определяется не количеством новых форматов, а четырьмя доказуемыми возможностями: Native/Quantitative Pixels, Spatial Geometry & Scientific Measurements, Medical Privacy & Semantic Authority (включая ISTE), Scientific Quality & Interoperable Dataset Exchange. Переиспользовать уже согласованные NP/SG/MP/SQ и MR requirements. Приоритет — измеряемые пользовательские сценарии и научная воспроизводимость, а не новый медицинский редактор. COCO остаётся основным внешним ML-форматом; DICOM SEG — специализированный дополнительный обмен масками, а не замена COCO.

Не создавать отдельный продукт, новый Canvas, отдельный классификатор, хранилище, набор сервисов или дублирующий workflow. Сохраняются Python 3.12/PySide6, modular monolith, SQLite и действующие контракты; CAS и ML Data Factory только после ранее установленного допуска. KISS/YAGNI/DRY/SOLID. Инвентаризация и reuse до расширения.

Нормативные предшественники (сохраняются без изменений):
- [Medical Scientific v1.4 — NP/SG/MP/SQ, MR remediation](annotation-studio-universal2d-medical-scientific-v1.4.md), специализированные требования к native, geometry, privacy, scientific quality; их открытые gates не отменяются.
- [Medical v1.2 — bounded 2D and transition TR.R0–R7](annotation-studio-universal2d-medical-v1.2.md)
- [Medical v1.1 — MED.R1–R12, AT.01–50, ML.R01–15](annotation-studio-universal2d-medical-v1.1.md), только применимые требования с ограничениями v1.2.
- [Product Direction v1.3 — PQ.01–08](annotation-studio-universal2d-product-direction-v1.3.md)
- [Foundation v2.0 — FC.01–10](annotation-studio-universal2d-foundation-final-v2.0.md)
- [Geometry Portfolio v1.6](MLF-AS-GEO-PORTFOLIO-TZ-R1.md), COCO.12 / GEO.R9 остаются FUTURE для текущего продукта; Polyline R8 не является обязательной зависимостью Keypoints без доказанного общего контракта.
- [mlH915](mlH915.md); действующие source/revision/task/authority, Dataset Recipe, SARA и release gates.

Настоящее ТЗ консолидирует порядок будущего направления, а не отменяет требования перечисленных документов. В конфликте по medical scope применяется v1.2 и Product Direction v1.3; любые изменения критериев — явное согласование. Исключение из прежнего main-only правила касается только этой отдельной документационной ветки, не разработки runtime. Feature Freeze остаётся ACTIVE; Geometry/ISTE продолжаются в своих согласованных границах. Исторические v1.0/v1.1/v1.2, main и существующая feature-ветка не переписываются. Перед реализацией повторно сверить это ТЗ с принятым актуальным baseline (включая ISTE, если он принят), а не переносить исторические PASS.

## 2. Scope и приоритеты

| Направление | Состав первого целевого медицинского поднабора | Приоритет / статус |
|---|---|---|
| Legacy IMAGE_2D | JPEG/PNG, существующее видео/ROI/AI/COCO, все шесть Task Profiles | RETAIN |
| Native Pixel Contract | Сохранённые значения, количественное представление, display, AI input, training projection | P0 / OPEN |
| TIFF | Ограниченные 8/16-bit 2D plane/page; без BigTIFF и неограниченных страниц | P0 / OPEN, prerequisite |
| DICOM Native | Поддерживаемые single-frame 2D; начальная матрица grayscale, 8/16-bit signed/unsigned по SOP/transfer syntax | P0 / OPEN |
| DICOM SEG | BINARY, независимые сегменты, exact source/frame/grid; импорт и экспорт | P0 / OPEN |
| DICOM multiframe / OME-TIFF | Ограниченный выбор 2D кадра/plane, только после отдельной квалификации согласно MED.R10 | P1 / LATER; не отменяет применимые критерии MED.R12 |
| Scientific Measurements | Дистанция, площадь, периметр, угол, Feret, центроид и статистика интенсивности на существующем Canvas, согласно SG.03–04/06/09 и SQ; только подтверждённая калибровка для физических единиц | P0 базовая калибровка; расширенные метрики candidate / OPEN, после native и SEG foundation, approval MED.R2 |
| Medical ISTE Policies | Явная совместимость existing region operations с exclusive, overlapping, nested, protected и ignored territory; никаких скрытых split/union | P0 для корректности region/SEG; optional editing расширения только при доказанной необходимости и отдельном допуске |
| Universal Keypoints | Именованные точки, visibility, instance identity, optional skeleton | FUTURE R9 / после medical qualification и отдельного допуска |
| Anatomy Keypoints | Доменные шаблоны и валидированные 2D измерения поверх Universal Keypoints | FUTURE / после Universal Keypoints |
| Heavy sources / 3D | NIfTI, NRRD, SVS, BigTIFF native, volumes, 3D reconstruction; external Slicer strategy §7.1 does not admit native volumetric geometry | DEFERRED / HOLD |
| External medical visualization | External 3D Slicer; first candidate bridge limited to qualified 2D DICOM/BINARY SEG subset; §7.1 | FUTURE / HOLD; independent MED.R6 interoperability remains required |
| Acoustic graphical interpretation | PyQtGraph and VTK/PyVista candidates for separate future audio research, §7.1 | FUTURE RESEARCH / HOLD; no audio runtime in IMAGE_2D |
| Остальное | PACS/EHR, DICOM networking, clinical diagnosis, automatic review, Panoptic, SR/RTSTRUCT export, new AI stack | OUT OF SCOPE |

CT/MR разрешены только как отдельные поддерживаемые 2D плоскости, без сборки объёма. US/CR/DX/Secondary Capture — кандидаты по утверждённой матрице, не обещание поддержки всех SOP Classes. Prepared external plane может быть admitted только с проверенной authority lineage; не выдавать PNG за native DICOM. Отдельная медицинская AI модель не является обязательным условием. Существующая MAI.R1–R8 LiteMedSAM research остаётся независимой и HOLD; активный AI portfolio не менять.

## 3. Единая архитектура и инварианты (FC.01–10, TR.R1–R7)

MATERIAL → Privacy/Admission → Native IMAGE_2D → Display/AI projection → Canonical geometry → Draft / Evidence / Review → Dataset Recipe / qualified exchange.

- Одна неизменяемая идентичность source и plane: SHA-256 admitted source, SOP Class/Instance UID и frame reference (псевдонимизированные при необходимости), decoded shape/dtype, pixel digest, spatial/calibration metadata и versioned decoder/projection/transform. Source bytes относятся к разрешённому источнику после privacy admission; de-identification, меняющая bytes, создаёт явно связанный производный источник, не фальсифицирует исходный hash.
- Native pixel values, quantitative values/units/validity, display pixels, model input и training projection — разные представления одного material identity. Display не является ground truth и не переписывает stored/quantitative arrays.
- Polygon/RLE остаются единственной канонической region geometry. RLE приоритетен при двойном представлении. DICOM SEG — внешний адаптер, не второй источник истины. Keypoints потребует отдельно утверждённого versioned geometry extension; запрещено подменять точки вершинами Polygon, bbox, RLE или искусственными кругами.
- Вся координатная математика наследует Universal2D pixel-edge convention; DICOM patient mapping использует pixel-center convention и явный перевод между ними. Масштабирование UI/HiDPI/windowing не меняет координаты. Только доказанная калибровка разрешает физические измерения; иначе px или N/A.
- Единственный mlH915 authority (category_code/title), immutable revision, task-specific evidence, one logical mutation/undo, explicit AI acceptance, independent review. Territorial ISTE operations with exclusive ownership допустимы лишь при принятом runtime и явно применимой exclusive semantic policy; overlapping anatomical instances и SEG masks нельзя принудительно разделять. Остальные допустимые region edits и constraints — согласно §6.2, без смены authority.
- Existing SQLite source/canonical semantics, historical reads, wire v2/v3.0/v3.1, COCO mapping и two-file dataset package не меняются скрыто. Не дублировать полный медицинский источник в каждом ROI/frame. Любой минимальный schema/DTO/versioned exchange change — отдельный review, version fence before mutable open, rollback/restore, old binary denial и independent consumer доказательства.
- No automatic LIVE, trainingEligible, medical approval or clinical use. MOCK не доказывает серверную authority.

### 3.1 Native Material: пять представлений и границы ответственности (NP.01–10, SG.01–09, TR.R1–R6)

Это уточнение действующего Native Plane Manifest / MR.R5 и Spatial Geometry / MR.R7 из Medical Scientific v1.4, не новый storage или самостоятельная сущность Universal Native Material. Для одного admitted material/plane существует одна authority identity. Любое представление, которое может отличаться по bytes, dtype, shape или grid, связано с этой identity и проверяемым преобразованием. Не требуется сохранять пять физических копий.

| Представление | Authority / разрешённое использование | Обязательная проверка |
|---|---|---|
| Original Source | Admitted immutable source bytes, SHA-256 и size; selection/provenance отдельно. De-identification changes produce explicitly linked admitted derivative; unauthorized original never published in normal workspace | Independent source digest; altered/unknown parent, unauthorized input and stale reference rejected |
| Native Pixels | Точные decoded stored samples выбранной 2D плоскости, dtype/shape/channel order, validity отдельно; approved native encoding/manifest per MR.R5; ground truth для native pixel slice | Native sample/digest oracle independent of production decoder; exact ROI/reopen/restore; no hidden RGB8 conversion |
| Quantitative Pixels | Явное применимое modality/calibration/units/validity transformation; вычисляется по approved version/params, may be derived on demand | Reference values including signed extrema/padding/unknown units; invalid not replaced with zero; missing calibration disables physical units |
| Display Image | Window/level, LUT, tint, contrast, inversion, zoom/pan/DPR are non-authoritative presentation; existing Canvas and cache | Repeat display changes without native/geometry/measurement changes; exact view inverse mapping; stale cache rejected/invalidated |
| AI / Training Projection | Explicit separate model/inference and training recipe projections; approved normalization, dtype/channel/order, coordinate transform, inverse/target mapping and validity/ignore semantics | Actual independent consumer, source→projection→target mapping; no reuse of display as undocumented input; unsupported projection denied |

Identity and manifest grammar, NPY candidate, canonical encoding, storage roles and version fences remain governed by Medical Scientific v1.4 §§3.1–3.5, 7.1–7.2 and existing shared storage gates. Derived display/quantitative/model buffers are disposable/cacheable only within approved limits; persist only a demonstrated necessary existing-contract artifact or minimal approved delta. No new physical source/plane tables, services, classes, schema version or API inferred from logical layers. Crop and prepared source lineage use authoritative original-grid coordinates; no hidden interpolation, padding, normalization, mirroring or synthetic pixels for native ROI/SARA. Exact source identity + projection/calibration versions bind annotations, scientific evidence and approved revisions; stale worker results cannot mutate another plane/revision. User-supplied physical scale, if ever admitted, requires an explicit reviewed calibration provenance and applicable region, not automatic proof from file extension.

### 3.2 MED.R2 architecture freeze — minimal change decisions

The following decisions extend the existing MED.R2/MR.R5–R10/TZ.RQ.1–9 review checklist; they do not start TR.R1, add a backlog or waive prior gates.

| Contract | What must be frozen before the affected implementation | Authority / evidence |
|---|---|---|
| Format admission | Exact TIFF photometric/codec/dtype/page limits and DICOM SOP+syntax+encoding allowlist, deterministic unsupported paths, known fixture inventory | MR.R5, MED.R2; default deny; first two business slices §4.1 are narrow, not full format claims |
| Native storage & identity | Exact manifest grammar, physical encoding, source/plane/selection/ROI hashes, role-aware shared storage plan and historical consumer disposition | MR.R5/R6/R9; independent Java/Python/native byte-value oracles, no parallel pixel master |
| Coordinates & measurements | Pixel-edge/native/ROI/viewport/physical mapping, calibration validity, units, metric definitions, precision and explicit unavailable outcomes | MR.R7, SG, §6.1; independent numeric reference, signed/anisotropic/uncalibrated fixtures |
| Medical ISTE policy | Applicable project/category/coverage policy, protected/ignore authority, safe rejection or exact permitted mutation including overlapping instances | MR.R7/R10, SG.05/08, §6.2; native existing toolkit reuse, independent masks/history oracle |
| Privacy & authority | Rights, deidentification evidence, trust boundaries/cache/log/CI/export, authority-supplied group/aliases, independent reviewer roles | MR.R8, MP, MED.R7; synthetic adversarial sentinels; no real-data admission from schema |
| Exchange & recipe | Label/terminology version, distinct instance identity, exact SEG reference/bit/grid semantics; authoritative approved TRAIN cohort, leakage and task coverage, independent consumer projections | TR.R5–R7, MED.R6/R9, MP/SQ; no inferred negatives or training eligibility from import/SEG |
| AI contract | Retain existing admitted portfolio; per-model input/version/coordinate inverse mapping, validity, provenance, stale result denial, explicit assisted acceptance | NP.07/09, SQ.02/05/08, MED.R5/R8; manual route remains independently usable |
| Native resource / recovery | Source/decoded/temp/RSS/disk, max page/frame/segment/history, render/input and cancellation budgets, failure/reopen on all 3 OS, storage schema fences | MR.R9/R10, TR.R4/R7, retained ENG gates; approval based on new exact-SHA native pipeline results |
| Scientific quality | Domain protocol, independent qualified reference, cohort and split, eligibility, uncertainty, metrics/units/thresholds/sample size predeclared, manual vs assisted | MR.R8, MED.R8/R9, SQ.01–10; no claim of scientific superiority from CI |
| Keypoints | Stable template/visibility/source representation only as independently admitted R9 after applicable medical seal | Existing R9/COCO.12 remains FUTURE; no seventh active profile or fake region-based point truth |

Owner has agreed the design direction and priority of these contract decisions. Their detailed physical schema, dependencies/versions, numeric limits, domain protocols, approved fixtures and actual implementation remain OPEN until MED.R2/MR review. Before implementation, refresh the baseline against the then-current approved Geometry/ISTE/Canvas and Foundation; lab/feature timings are not qualification of native medical decoding, measurements or storage.

### 3.3 Universal Taxonomy & Scientific Ontology Interoperability (MED.R2 / MED.R6 / MED.R9)

Решение владельца от 18.12.2026: сохранить [mlH915](mlH915.md) единым стандартом внутренней идентификации категорий ML Factory для Computer Vision, Medical Imaging, Scientific Imaging и перспективного Audio ML. Внешние научные онтологии дополняют семантику, но не заменяют внутреннюю authority. Это уточнение MED.R2, MED.R6 и MED.R9, не изменение mlH915 и не новый этап.

**Identity invariants.** H9_333_V1 — активный design profile; H9_2223_V1, H12_3333_V1, H15_33333_V1 остаются RESERVED. Сохранять фиксированные widths, ведущие нули, parent rules, scope/assignable/active, category_code + category_title из pinned snapshot, неизменяемую опубликованную identity и deterministic COCO ID. Полная identity: projectId + taxonomyId + profileCode + category_code, с tenant scope при серверной authority. Один профиль на семейство; смена профиля только по действующему контракту. Не считать совпадающие локальные коды разных таксономий одной категорией. Training Class Compiler, class_rank, model-specific indices и pinned class_mapping не меняются. Текущие документированные лимиты 2000 категорий, 1 MiB snapshot, COCO INT32 не увеличиваются автоматически; фактический актуальный runtime сверить при MED.R2. Числовая ёмкость не доказывает масштабируемость UI, storage, wire и независимых consumers.

**External Semantic Mapping — logical contract candidate.** Сопоставление относится к категории и версии утверждённой taxonomy, а не дублируется в каждой аннотации. Минимальные логические поля: scoped local category identity, local taxonomy version/digest, external system/namespace (and edition where applicable), external concept identifier as string, terminology release/version, authoritative display/definition reference, directed relation, intended domain/exchange role, mapping review/approval and immutable mapping revision/digest. Учитывать licensing and permitted redistribution of external terminology. Не требовать полного импорта онтологии или обращения в сеть при каждом экспорте. Физический формат, место хранения и API остаются OPEN; reuse existing authority/metadata, не расширять строгие legacy DTO неизвестными полями.

| Relation (local → external) | Meaning / use |
|---|---|
| EXACT | Эквивалентность понятия в утверждённом scope; допускается только в квалифицированной проекции, при выполнении всех остальных условий обмена |
| BROADER | Внешнее понятие шире локального; не эквивалентность |
| NARROWER | Внешнее понятие уже локального; не эквивалентность |
| RELATED | Семантическая связь без эквивалентности |
| UNMAPPED | Отсутствие установленного соответствия; отсутствие записи допустимо для локальной разметки, если политика не требует mapping |

Один локальный класс может иметь несколько внешних связей по системе/роли/версии; для конкретного export slot необходим однозначный approved mapping. Не выводить EXACT из совпадения названий, parent links или похожести текста. Внешняя полииерархия/граф отношений не переписывает дерево mlH915. Не выполнять автоматические category merge, ancestor propagation, reclassification, training remap, fallback или миграцию старых labels. Неоднозначное, отозванное, неподтверждённое или несовместимое сопоставление блокирует затронутый обмен, а не локальную работу, где внешнее кодирование не требуется. Неполное соответствие не становится EXACT автоматически; отдельная явно утверждённая lossy projection, если когда-либо нужна, не изменяет исходную truth и требует собственного допустимого контракта. Новый mapping release не переписывает historical snapshot, dataset, revision или model. Экспорт/recipe закрепляет точные версии и digest применённых mapping и taxonomy, сохраняет provenance и проверяемый результат.

| Domain | First use / boundary |
|---|---|
| Medical Imaging | SNOMED CT и применимые DICOM coded concepts: отдельные утверждённые значения для Segmented Property Category, Segmented Property Type, Anatomic Region и modifiers/laterality, где требуются или применимы. Проверить Code Value, Coding Scheme Designator/Version (when applicable), Code Meaning, контекст и допустимость комбинации по pinned DICOM edition. Одна ссылка на орган не является полным SEG semantic contract. |
| Scientific Imaging | NCBI Taxonomy, Uberon, Cell Ontology — кандидаты для selected taxa/anatomy/cell types. Локальный класс допустим без внешнего аналога; не копировать всю внешнюю иерархию в mlH915. |
| Audio & Bioacoustics | AudioSet и применимые биологические справочники — future candidates только для semantic interoperability. Species, vocalization/event, context, instance/individual identity и time/frequency coordinates имеют разные роли. Никакого audio runtime, нового task profile или расширения IMAGE_2D scope этим ТЗ. |

**Multi-dimensional semantics.** Независимые признаки связывать по утверждённому task/attribute/evidence contract, а не создавать произведение всех комбинаций в одном category_code. Пример: region category «орган», laterality и physical area; либо future acoustic event, species, time interval, observer confidence и review. Категориальные признаки используют scoped mlH915 identity там, где это требуется, измерения — числа с единицами, validity и provenance, instance identity не является category. Не добавлять второй primary class, multi-label task или новые поля аннотации без отдельного согласования. У существующего COCO instance сохраняется одна primary category_id по текущему контракту; дополнительные факты не превращаются автоматически в training targets.

**Acceptance within existing MED.R2/R6/R9 gates.** Зафиксировать минимальный approved subset и независимую expert terminology review; проверить scoped identity collision, exact/narrower/broader/related direction, missing/ambiguous mapping, unsupported external release, retired concept, malformed codes, role/laterality mismatch, tampered mapping digest, stale/revoked authority, historical export reproducibility и независимый DICOM validator/consumer. Unchanged COCO/category identity/class mapping, prior snapshot bytes and legacy imports remain exact; unsupported export denied without partial publication. Для first scientific TIFF route external mapping optional unless the approved domain policy requires it. Для DICOM SEG обязательны применимые подтверждённые coded attributes. Не вводить новый Ontology Engine, graph database, microservice, full ontology sync или самостоятельный gate. Все runtime predicates OPEN; Feature Freeze / implementation HOLD сохраняются.

## 4. MED.R2 / TR — инвентаризация и Native Pixel Foundation

До реализации: инвентаризация действующих images.py, source_local.py, standardization.py, sara.py, storage/backup/restore, Qt Canvas/preview/worker, source provenance, revision/task/evidence, import/export, dataset consumer, wire schemas. Указанные имена — исходные anchors, сверить на новом SHA. Классифицировать все touchpoints reader/writer/authority/projection, не принимать grep за semantic closure. Зафиксировать минимальный design diff и матрицу разрешённых форматов.

| Existing gate | Обязательный критерий |
|---|---|
| TR.R0 / MED.R1 | Current Universal2D Final Seal, применимые Geometry/ISTE и Foundation P0, owner admission; никакого обхода существующих release gates |
| TR.R1 | Legacy raster byte parity, существующий JPEG/PNG/video/ROI workflow и historical golden replay |
| TR.R2 | Typed stored/quantitative/display/model/training representation, explicit dtype/units/validity, independent native-pixel oracle |
| TR.R3 | Exact source/plane/grid identity, calibrated or pixel-only coordinates, provenance tamper denial |
| TR.R4 | Bounded storage, minimal approved persistence, old binaries/version fence/rollback/backup/restore; no parent duplication |
| TR.R5 | Exact native ROI/SARA, no hidden interpolation/resizing/padding/intensity; approved TRAIN-only lineage |
| TR.R6 | Versioned exchange design, independent consumers, unchanged legacy schemas; no automatic LIVE |
| TR.R7 | Exact-SHA transition seal on macOS/Windows/Ubuntu, native bundles, resource/cancel/recovery and historical regression |

Переход сначала на synthetic arrays; native medical activation только после TR.R7 и необходимых MED gates. MED.R2 включает выбор зависимостей, numeric limits, risk/acceptance inventory и owner architecture freeze. Не создавать новые API/таблицы или компоненты без доказанной необходимости. TR.R5/R6 на synthetic/admitted fixtures не являются фактической квалификацией DICOM/SEG.

### 4.1 First two vertical business scenarios (reuse MS.03–09 / AT / ML; not new stages)

These are the first practical cross-contract acceptance routes within the already ordered MED/TR gates. Synthetic fixtures before transition admission; authorized independently verified deidentified scientific/medical references only after the privacy boundary is qualified. The routes complement, not replace, the applicable full MED.R12 criteria or existing six-profile recipe admission. Partial scope qualification must be explicitly labelled.

| Contract / observable step | Scenario A — bounded scientific TIFF | Scenario B — single-frame DICOM |
|---|---|---|
| Material intake | Bounded admitted 16-bit 2D microscopy plane/page, explicit selection; verified calibration when provided by admitted source/authority; reject unsupported codec/layout/size before unsafe allocation | Authorized verified deidentified single-frame grayscale source in approved SOP/syntax/dtype matrix; UID/reference consistency; no normal cache/log/workspace before privacy admission |
| Native projection | Exact source digest, typed decoded values, valid ROI; display contrast separated from native samples; no hidden conversion | Independent stored/quantitative/VOI/display oracle, signed/unsigned and padding cases; unknown units marked; no automatic modality/clinical inference |
| Annotation | Existing Canvas, Polygon/RLE and applicable ISTE policy; optional approved assisted projection; full original-grid mapping and exact native ROI | Existing Canvas, independently overlapping/nested masks when permitted, approved terminology map, no exclusive forcing, no automatic AI/review; full exact source grid for first SEG export |
| Measurement | Candidate distance/area with verified scale; otherwise px/px² or N/A; immutable measurement context, further metrics only if approved §6.1 | Verified applicable calibration with row/column and orientation oracle; physical measurements only in admitted region/space; missing calibration falls back to pixels/N/A |
| Revision and review | Save/undo/redo/reopen exact geometry/native identity; independent reviewer returns/approves immutable revision; no acceptance on import | Same authority, revision/review and audit contract; source/frame/grid and distinct instance identity verified from draft to approved revision |
| ML/export | Approved material enters deterministic eligible Recipe only after existing admission; TRAIN/VAL/TEST grouped; TRAIN-only exact SARA; COCO targets on declared projection grid + independent actual ML consumer with input tensor/target/manifest checks; COCO alone is not native quantitative data | BINARY exact-grid SEG from approved revision/qualified policy; independent decoder/validator resolves original admitted source/frame/segments and mask XOR=0; overlap/instance preserved. Native DICOM/SEG does not imply approved training export |
| Negative/recovery | Corrupt/truncated/unsupported TIFF, wrong page, invalid calibration, wrong ROI, stale worker, unknown group, full disk/cancel/crash; no partial material/revision/export | Privacy failure, wrong source/frame/UID/grid, unsigned/signed mismatch, unsupported syntax/SEG packing, scope/reviewer failures, missing group, full disk/cancel/crash; no partial publication |
| Evidence | MS.03, MS.04 measurement predicates where applicable, MS.07–09; NP/SG/MP/SQ with exact fixture/command/artifact/SHA and owner-approved independent reference | MS.04–09, NP/SG/MP/SQ with independent pixel and SEG oracles, real authorized reference and actual qualified consumer; mask/UID/policy evidence |

Scenario A prioritizes a reproducible manual scientific workflow even if optional assisted models are not admitted. For first projection, choose no resize or other non-native change unless explicit, reversible where required, and independently verified; preserve training projection manifest and annotation coverage. Scenario B prioritizes medical research interoperability, not clinical use. For both, reviewer must evaluate the actual admitted material representation and annotation guideline; a measurement result or AI confidence is not an approval decision. Patient/specimen/session/experiment group relationships and verified duplicate/near-duplicate dependencies are authority-owned and must remain connected across derivatives; absent/ambiguous grouping blocks affected TRAIN/VAL/TEST admission.

Qualification artifacts use the existing MS/AT/ML and RTM evidence: approved fixture rights/protocol, exact source and plane identities, native value oracle, geometry/measurement oracle, unchanged evidence across rejected operations, independent reviewer/consumer, manifest/checksums, JUnit/artifact identities and exact candidate SHA. Include legacy regression MS.01 and failure/recovery MS.09. No new registry, case-number family, or mandatory CI workflow solely for these routes; actual test commands and applicable fixtures determined at MED.R2. Successful parsing, synthetic-only execution or isolated export never constitutes complete medical/scientific admission.

## 5. MED.R3 — TIFF Native

Ограниченная 2D страница grayscale/RGB 8/16-bit; точные dtype, orientation, channels, dimensions, approved photometric/codec matrix; explicit page selection, reference page digest, bounded decode. Uncompressed как начальный кандидат; остальные codecs только после независимой проверки. Reject unsupported pages/layouts/BigTIFF и malformed/oversized inputs до опасной allocation. Проверить native import→ROI→annotation→reopen→export, сохранять пиксели и калибровку без подмены RGB8. Не утверждать полноту TIFF support по одному Pillow decode.

## 6. MED.R4–R5 — DICOM Native 2D

| Область | Требование / критерий приёмки |
|---|---|
| Admission | Явная allowlist SOP Class + Transfer Syntax + pixel encoding, preflight encoded/decoded/temporary/RSS limits; reject unsupported combination, missing required data, malformed lengths и декомпрессионные бомбы |
| First slice | Candidate MONOCHROME1/2 single-frame, BitsAllocated/Stored/HighBit, PixelRepresentation, native Implicit/Explicit VR Little Endian; другие codecs, color, multiframe — только после квалификации |
| Pixel integrity | Сохранить точный decoded stored integer array; test signed extrema, padding, bit depth, endian, shape against independent oracle, source SHA; не silently clip/rescale |
| Quantitative | Modality LUT/rescale and applicable real-world mapping; units only when verified; no automatic HU for non-CT; invalid/padding excluded from applicable calculations |
| Display | Non-destructive modality→VOI/window→presentation/inversion per admitted SOP; presets/reset; independent reference display fixtures; UI contrast не изменяет native bytes/mask |
| Grid | Rows/Columns, Pixel Spacing (row/column order), Image Orientation/Position Patient and FrameOfReferenceUID where applicable; exact source/frame mapping; pixel-only fallback for uncalibrated cases |
| Editor | Existing Canvas, Polygon/RLE, zoom/pan, review, undo/save/reopen, AI through deterministic approved model input and inverse coordinate mapping; no automatic clinical inference |
| Negative paths | Incorrect UID/frame/grid, unsupported syntax, invalid metadata, stale workers, cancel, out-of-memory prevention, disk threshold; no published partial asset/draft |

Кандидаты для анализа в MED.R2: pydicom для parsing/pixel pipeline; decoder plugins только для approved syntax; независимый GDCM/DCMTK/reference fixtures. Не фиксировать зависимости/версии без license, security, wheels/packaging и exact-SHA review. Реальные медицинские файлы только по MED.R7 privacy boundary.

### 6.1 Spatial & Scientific Measurements (SG.01–04/06/09; MR.R7, MED.R2/R4–R5)

Один native grid и существующий Canvas/Inspector; ничего не хранить в viewport coordinates. Использовать существующий Spatial Geometry contract; формулы и виды измерений ниже — критерии проектирования и независимого oracle, не клинические допуски. Физические единицы только при VERIFIED применимой калибровке; UNKNOWN/UNSUPPORTED или конфликт — px/px² либо N/A с причиной, без универсального предположения о масштабе. Не переносить одну калибровку на несовместимый frame/region/derived image.

| Измерение | Определение и критерий |
|---|---|
| Distance | Расстояние между двумя точками в native grid; для подтверждённого пространственного преобразования — евклидова длина в применимом физическом пространстве. Анизотропия учитывается по обеим осям. |
| Area | Для RLE — число foreground pixels × применимая площадь пикселя; continuous polygon area — отдельный явно обозначенный метод, не выдавать за raster area. Holes/components учитываются. |
| Perimeter | Явно выбрать и версионировать способ определения границы, raster estimator или continuous contour; калибровка по осям, holes/components и диагональные случаи; разные estimators не считать эквивалентными. |
| Angle | Угол между двумя ненулевыми векторами в заявленном пространстве; единицы degrees, anisotropy-aware; вырожденная геометрия N/A. |
| Feret Diameter | Максимальное/минимальное расстояние между параллельными опорными прямыми области, явно обозначать вид, метод boundary и единицы; независимый oracle на несимметричных и анизотропных фигурах. |
| Centroid | Геометрический (не intensity-weighted) центр принятой region representation; явно различать raster pixel-center и continuous polygon estimator; координатная система указана. |
| Intensity statistics | Count valid, min/max, mean, median, standard deviation по версии утверждённого определения; native stored или admitted quantitative representation явно маркировано; padding/invalid/unknown исключаются из статистики, но не изменяют geometry. Пустая valid область N/A, не ноль. |

При native pixel-edge coordinate convention для row r, column c центр (c+0.5,r+0.5). Для применимой verified DICOM patient plane mapping candidate: P(x,y) = IPP + (x−0.5)·columnSpacing·rowDirection + (y−0.5)·rowSpacing·columnDirection (rowDirection = first IOP triplet, columnDirection = second). DICOM mapping проверяется в SG/MR.R7 по утверждённому PS3.3 и independent oracle, включая Pixel Spacing row/column order, anisotropy, orientation и half-pixel translation. Никакой привязки к viewport/DPR/window-level. Synthetic oracle: при spacing 2 mm на строку, 0.5 mm на столбец, применимой orthonormal calibration, смещение (4 columns, 3 rows) даёт sqrt(40) mm, а 10 mask pixels — 10 mm². Это математический пример, не медицинский tolerance.

Воспроизводимость: результат связан с source/plane/grid identity, geometry revision/digest, calibration/quantitative transform version, методикой измерения и её параметрами, единицами, validity, точностью/округлением. При изменении любого authority input старый результат не используется как текущий; вычислять заново либо явно показывать stale evidence. Признание результата независимым review не вытекает из измерения. Переиспользовать существующие metadata/evidence/Inspector, не вводить новую таблицу, формат, отдельный Canvas или новый вид canonical geometry без отдельного согласования.

Приёмка: независимая математическая реализация и golden fixtures (anisotropic, oblique, empty, holes, disconnected, negative/invalid intensities, missing calibration, ROI/native transform, save/reopen, zoom/HiDPI); заранее утверждённые absolute/relative tolerances по метрике и единицам. Не объявлять клиническую точность, не менять existing geometry thresholds. Extended measurement tools остаются OPEN до MED.R2 approval и applicable qualification; базовое пространственное отображение и length/area requirements SG сохраняются.

### 6.2 Medical/scientific ISTE policy compatibility (SG.05/08, SQ.01, MED.R5/R6)

Сохранить existing ISTE kernel, RLE interval algebra, Polygon/RLE, atomic evidence/history и explicit AI acceptance. Ни изменение алгоритма, ни отдельный medical ISTE engine не требуются только из-за появления медицинских форматов. Следующие имена — логические кандидаты для согласования на базе имеющегося semantic/task/authority contract, не новые enum/DTO/DB по умолчанию.

| Политика | Семантика / критерий |
|---|---|
| EXCLUSIVE | В пределах явно заданного semantic domain допускается exclusive pixel ownership; existing admitted ISTE операции сохраняют partition, при конфликте применяют только утверждённый выбор пользователя. |
| OVERLAP_ALLOWED | Независимые instance masks могут пересекаться; no implicit subtraction, union, reassignment или loss of instance identity при import/AI/edit/export. |
| NESTED_ALLOWED | Разрешённые containment/overlap отношения сохраняются; region органа и вложенной области не превращаются автоматически в непересекающиеся маски. |
| PROTECTED | Защищённый объект/территория не изменяется без явно допустимого действия и полномочия; конфликт reject/explicit resolution, без частичного commit. |
| IGNORE | Неизвестная/исключённая область по утверждённому task contract не считается background, verified negative или foreground instance по умолчанию; export policy fail closed если представление не сохраняет семантику. |

Exclusive/overlap/nested определяют допустимость отношений в конкретном domain; protected/ignore — дополнительные ограничения authority/coverage, не пять взаимоисключающих глобальных режимов. При неоднозначной или отсутствующей policy запрещено выполнять destructive territorial operations. Не навязывать exclusive policy стандартным independent instance segmentation/SEG. Existing Merge/Split, Brush/Eraser, boundary tools, AI acceptance и undo/redo допускаются только для proven applicable operations; неподдерживаемый инструмент блокируется, а не имитирует результат. No hidden conversion, no auto-review.

Приёмка: adversarial overlap, same-class distinct instances, nested masks, protected and ignore interactions, multiple-object atomic mutation/undo/redo, save/reopen/recovery, stale AI acceptance, independent per-instance mask comparison and SEG round trip. Для разрешённого overlap/nesting неизменённые masks bit-exact; для rejected operation — draft/revision/evidence unchanged; для eligible exclusive edits — approved ownership invariant. Existing ISTE exact-SHA admission prerequisite, no transfer of historical PASS. Никакого расширения toolkit или нового физического policy schema без review MED.R2.

## 7. MED.R6 — DICOM SEG BINARY 2D Exchange

Scope: отдельная исходная 2D grid, 1..N независимых бинарных segments (SEG object может содержать несколько frames для segments одной плоскости), точные masks. FRACTIONAL/LABELMAP, cross-grid resampling, cross-plane propagation и volumetric SEG — deferred. DICOM стандарт допускает иные grids при применимых условиях; данное ТЗ сознательно ограничивает реализацию exact-grid subset.

| Область | Критерий |
|---|---|
| Source resolve | Проверить referenced SOP Instance UID/class, frame number when applicable, source digest and authoritative identity, same plane/orientation/position/spacing where applicable; exact Rows/Columns; wrong/missing source rejects |
| Import | Decode bit-packed BINARY correctly incl. non-byte-aligned dimensions; valid Segment Sequence/frame references; preserve distinct segment identity, instance multiplicity, empty-mask policy и overlaps; ambiguous mapping or unsupported empty/missing frame semantics deny |
| Taxonomy | Approved versioned scoped mlH915 external mapping per §3.3 to applicable DICOM coded property category/type, anatomy terminology and laterality; no fabricated codes, free-text equivalence or implicit fallback; retain source segment mapping and identity |
| Edit | Imported masks DRAFT, exact RLE; ordinary overlapping instances legal; ISTE only explicitly eligible exclusive semantic domain; current revision/task/review invalidation on mutations |
| Export | Exact approved revision and qualified policy/coverage; generated SEG SOP Instance UID, correct source/frame references, segment numbers/labels/coded attributes, algorithm type/name/identification reflecting actual workflow, derivation/provenance; separate SEG from source image bytes |
| ROI | Crop/SARA region cannot be falsely exported as full original image. First subset: full exact source grid only, unless separately approved and independently proved placement/coverage or derived-image reference contract; unannotated outside ROI not assumed negative |
| Independent round trip | source→import/edit→export→independent decoder→reopen: XOR=0 per representable mask, shape/grid/frame/UID/class/instance parity, overlap preserved, no false BACKGROUND/IGNORE; missing or mismatched evidence fails closed |
| Recovery | Invalid object/reference/metadata or canceled writer leaves no published partial artifact; exact revision/export checksums; backup/restore and historical compatibility |

Bit packing and consumer gate: test non-byte-aligned image sizes and multiple segment frames with reference vectors from the approved DICOM edition; verify frame order/packing and permitted final value padding against an independent decoder, not a frame-by-frame padding assumption. Verify declared overlap metadata against decoded masks; COCO crowd semantics never inferred from overlap or segment identity. Preserve separate instances sharing a category. No implicit fill of unobserved pixels.

Independent interoperability: evaluate highdicom as candidate SEG writer/reader, separate DCMTK/dicom3tools validator and 3D Slicer + QuantitativeReporting or independently qualified reader. Same-library round trip alone insufficient. Pin versions/editions/fixtures and actual import/export behavior; no requirement to embed Slicer or implement 3D. SEG does not itself encode the full internal IGNORE/task/review/evidence contract: preserve in approved metadata/package, do not promise recovery from bare SEG. Clinical interoperability is not clinical certification.

### 7.1 External 3D & Acoustic Visualization Strategy — owner decision 18.12.2026

**Owner-approved direction:** do not spend engineering effort developing a proprietary medical 3D engine where external 3D Slicer is sufficient. Use 3D Slicer as preferred external specialist medical visualization/segmentation tool; investigate PyQtGraph and VTK for a future acoustic graphical interpreter. This is an architecture decision, not dependency or implementation admission.

#### Medical — External Slicer Bridge

- Universal2D remains authoritative for supported 2D annotation, mlH915, approved revisions/evidence and dataset preparation. Slicer is separately installed, not embedded or forked. No proprietary volume engine, second Canvas or bundled Slicer runtime by default.
- First candidate bridge follows qualified DICOM Native and exact-grid BINARY DICOM SEG (MED.R4–R6). Prefer controlled file-based handoff of admitted source, SEG and minimal versioned manifest/provenance; manual exchange suffices initially. CLI, IPC or extension only on demonstrated need and separate admission. Reuse existing staging/export contracts; physical package and adapter design remain OPEN.
- Slicer can perform volume rendering, multiplanar visualization, segmentation and reconstruction externally on separately admitted data. This does not admit native Universal2D volume assembly, volumetric SEG, NIfTI/NRRD, registration, mesh or cross-grid resampling. First return path accepts only the qualified exact source/frame/grid 2D subset; unsupported output stays external or is rejected. No implicit slice extraction, interpolation or conversion to PNG.
- External results are untrusted DRAFT candidates under existing validation and independent review; no automatic approval or training eligibility. Preserve source identity/digest, UID/frame, grid/orientation/spacing, segment identity, scoped mlH915 mapping, mask bits and available tool/version/operation provenance. Never fabricate provenance. Unchanged representable masks require independent XOR=0; deliberate edits require exact candidate import and review. Retain overlapping instances.
- MED.R7 privacy and authorized deidentified data apply before handoff, including external caches/temp files/logs/extensions and cleanup. Evaluate licenses, redistribution, versions and actual interoperability across macOS/Windows/Ubuntu. Slicer with compatible extension is a candidate independent consumer, not sole oracle; MED.R6 independent validation remains required. No clinical certification claim.
- Bridge implementation HOLD until current Universal2D seal, MED.R4–R6 qualification and separate owner admission. Not a new mandatory MED.R12 gate or Keypoints prerequisite; heavy-source/3D deferrals remain unchanged.

#### Audio — separate future research

Native audio samples and provenance remain prospective authority; graphical views are derived projections. Investigate PyQtGraph (Qt waveform/spectrogram and OpenGL surface) as lightweight first prototype candidate and VTK (optional PyVista/PyVistaQt adapters) for richer scientific surfaces and interaction. Do not commit to both stacks or install dependencies now. Slicer is not the default audio renderer.

Target concept: synchronized waveform (time), 2D spectrogram (time/frequency), and interactive 3D energy surface (time/frequency/magnitude or power). Selection and measurement bind to source sample intervals and versioned DSP/grid parameters, not rendered pixels. A scalar spectrogram surface is 2.5D, not spatial localization; true spatial interpretation requires qualified multichannel measurements and calibration. Retain complex/phase and channel information where required; changing FFT grids requires explicit qualified projection. Overlapping events must not be forcibly separated by ISTE. Shared mlH915 and Revision & Evidence principles remain; no new audio geometry or task profile under this medical TZ.

Future research criteria: PySide6 integration, licenses/redistribution, actual macOS/Windows/Ubuntu packaging and GPU/backend support, bounded memory for long signals, LOD/tiling without changing source authority, responsive rotation/zoom/picking, deterministic sample/grid selection mapping, independent DSP oracle and recovery. Compare candidates using the same minimal signal prototype after separate research admission; select the simplest adequate stack. No new audio SLA, implementation phase, delivery estimate or acceptance claim. Feature Freeze and all current gates remain unchanged.

## 8. MED.R7–R9 — Privacy, human quality and dataset engineering

Privacy applies before initial import into normal workspace/cache/outbox and before logging/CI. First fixtures synthetic or independently verified authorized deidentified material. Apply approved PS3.15 confidentiality profile/options, inspect private tags, nested sequences, UIDs, overlays, burned-in identifiers and recognizable features; reject/quarantine uncertainty without storing PHI in ordinary workspace. UID remapping consistent across sources and SEG references. No claim that removal of name or BurnedInAnnotation=NO proves deidentification. No patient identifiers in filenames, debug logs, screenshots, public test artifacts, manifests or Git. Rights and access policy separate from technical parsing. Privacy gate includes malicious/malformed metadata, tampered provenance and cleanup after failure.

ML quality: prespecify modality/task-specific annotation guideline and domain reference, blinded independent reviewers and adjudication; separate raw AI, manual and corrected assisted output. IoU/Dice, boundary error and instance matching where appropriate, uncertainty, per-stratum quality, reproducible time metrics, calibrated physical metrics only with valid geometry. No diagnostic claims or scientific superiority based on synthetic parity. Existing Human Quality protocol may be reused only where applicable; sample size, floors, acceptance CI and clinical/domain rights require approval before experiment.

Dataset: reuse existing Recipe and review authority. Patient/specimen/session/source lineage groups, duplicate/near-duplicate review, all derivatives inherit same group, split before augmentation, SARA only approved TRAIN, exact source-aware ROI; no unapproved intensity mutation, flip/rotation or synthetic pixels. Dataset freeze pins source/revision/policy/taxonomy/projection/decoder versions, manifest checksums; no leakage or inferred negatives. External ML consumer reads actual targets/tensors; separately qualify training eligibility. Medical SEG exchange does not by itself qualify six-profile export.

Scientific measurement records, if admitted, may supplement existing dataset provenance/quality evidence; they are not automatically training targets, class labels or DICOM SEG payload. Grouping includes patient/specimen/session/experiment as applicable, including multi-source and transitive duplicate dependencies under existing MP.06–08; unresolved group identity blocks affected recipe admission. Do not claim clinical or training readiness from native decoding, measurement correctness or SEG interoperability alone.

## 9. FUTURE R9 — Universal Keypoints, затем Anatomy Keypoints

Самостоятельное расширение после применимой medical qualification and separate owner decision. MED.R12 не зависит от Keypoints. Existing COCO.12/GEO.R9 remains FUTURE for current R1–R7; no seventh active profile until separately admitted. Region geometry remains unchanged.

| Требование будущего R9 | Критерий кандидата |
|---|---|
| Universal landmark schema | One ordered versioned template per applicable class/policy; stable names/IDs, pinned taxonomy, optional skeleton edges and explicit left/right flip permutation; no second taxonomy |
| Geometry | Explicit object/instance association, canonical subpixel 2D coordinates, exact source/plane binding; visibility 0=not labeled, 1=labeled not visible, 2=labeled visible under COCO projection; no guessed occluded point |
| UI | Add/move/delete/mark invisible/unknown named points, optional skeleton overlay, validation of completeness and duplicate identity, undo/redo, read-only review, save/reopen; reuse Canvas/Inspector/history, no separate editor |
| Transform | Crop/flip/rotation only if qualified: exact point mapping and visibility/left-right semantics; outside point handling explicit, no clamping or guessed label; coordinate parity under zoom/DPR |
| Admission | Separate versioned Keypoint/Pose Task Profile proposal, coverage/completeness and negative policy, immutable revision/evidence, no automatic segmentation or inference from region vertices |
| Export | COCO Keypoints and separately qualified YOLO Pose projection; category/template mapping, num_keypoints consistency, visibility, skeleton, bbox/area semantics approved, actual consumer decode and round-trip; reject unrepresentable conversions |
| Anatomy | Domain-specific templates (e.g. cephalometric landmarks, joint landmarks) only after expert-defined names, laterality, landmarks, uncertainty/adjudication; distance/angle in mm/degrees only on validated calibrated geometry; otherwise px or N/A |
| Scientific validation | Independent per-template reference, PCK/normalized or physical landmark error where appropriate, inter-reader agreement, missing/occluded points and group-aware dataset split; freeze thresholds before test |
| Exclusions | DICOM SEG cannot carry landmark truth; DICOM SR/GSPS medical measurement/point exchange separate future decision, no automatic SR integration, diagnosis or 3D landmarks |

Universal Keypoints may later serve industrial landmarks and biomechanics as well as anatomy. Anatomy templates are policy/taxonomy configuration where existing compatible mechanisms suffice, not another application. Detailed physical geometry version, wire compatibility, template schema, independent references and numeric tolerances remain OPEN for R9; no implementation now.

## 10. Единая дорожная карта (existing gates, no duplicate phases)

| Очередность | Existing package | Exit evidence | Status |
|---|---|---|---|
| 0 | Existing Universal2D release / MED.R1 = TR.R0 | Final Seal, applicable Geometry/ISTE & Foundation, owner admission | HOLD |
| 1 | MED.R2 | Reconcile inventory + existing AT/ML/TR/PQ, minimal approved architecture, resource/privacy/format protocol | OPEN |
| 2 | TR.R1–R7 | Native pixel foundation, synthetic fixtures, legacy compatibility and transition seal | OPEN |
| 3 | MED.R3 | Bounded TIFF native exact pixel proof | OPEN |
| 4 | MED.R4–R5 | Single-frame DICOM Native + display/calibration | OPEN |
| 5 | MED.R6 | Binary exact-grid DICOM SEG independent interchange | OPEN |
| throughout / before real admission | MED.R7 | Privacy admission from first import, actual controls verified | OPEN |
| 6 | MED.R5–R6 / MED.R8–R9 (within existing gates) | Qualified scientific measurement extension and applicable medical/scientific ISTE editing, domain benchmark, approved SARA/data recipe, leakage and independent consumer evidence | OPEN; no new numbered phase |
| 7 | MED.R10 P1 | Bounded multiframe/OME only as separately approved; retain applicable MED.R12 criteria, no waiver from first-subset prioritization | LATER |
| 8 | MED.R12 / PQ.01–08 | Final approved medical 2D scope and full applicable exact-SHA qualification, physical UAT, owner seal | OPEN |
| 9 | GEO.R9 / COCO.12 | Universal Keypoints design/admission and qualification after separate owner approval | FUTURE |
| 10 | Anatomy specialization of R9 | Domain templates and independent landmark qualification | FUTURE |

Product sequencing: prioritize bounded TIFF/native pixels → DICOM Native + spatial calibration → exact-grid SEG → additional qualified scientific measurements/applicable ISTE policies → independently admitted Keypoints → optional expanded microscopy/OME. MED.R10 remains conditional on applicable governing MED.R12 criteria: if required for full medical seal, qualify it before R9; no silent waiver or acceleration of Keypoints. The above priorities do not change dependency gates or add implementation phases.

MED.R11/R11A/R11B deferred as in Medical v1.2. First medical P0 subset may have separately reported qualification; cannot be labelled full MED.R12 PASS if remaining applicable criteria open. No automatic phase admission. Data Factory priority remains subject to existing owner decision; no server implementation inferred. Stop on compatibility, privacy, integrity, authority, resource or evidence failures.

## 11. Acceptance and evidence

Use existing requirement IDs MED, TR, AT, ML, PQ, FC and R9/COCO.12; this is a requirements consolidation, not an extra parallel backlog. MED.R2 must establish one existing-execution RTM extension mapping each applicable ID to exact acceptance predicate, format/profile, source/handler, fixture hash, independent oracle, OS/config, actual test command, expected/actual output, JUnit/artifact hash, implementation/candidate SHA, reviewer and blocker. Preserve deferred IDs and reasons; no silent N/A, no additive count of grouped tests. Implementation, qualification and DONE are separate. All new requirements OPEN until actual evidence.

Mandatory acceptance families (mapped to existing requirements):
- PQ.01/07, TR.R1/R4/R7: legacy exact replay, unsupported input rejection, failure injection, crash/restore, 3 OS, native UI/packaging, actual peak RSS and p95.
- PQ.02/03, MED.R3–R6: independent native stored/quantitative/display pixel oracle, signed/unsigned fixtures, non-square/aniso grid, source/frame/UID mismatch, padding/inversion, exact ROI, multiple SEG segments/overlap/non-byte-aligned mask, XOR=0, independent validator/reader.
- SG.01–09 / MR.R7 / MED.R5–R6: calibrated and pixel-only measurement oracles (including method/units/validity and stale evidence), policy-safe overlapping/nested/protected/ignore and exclusive cases, multi-object atomicity, exact independent mask comparison. Map these predicates into existing RTM; no new parallel ID family.
- PQ.04, MED.R7: privacy/admission, wrong role/project/revision, explicit reviewer, PHI and UID-chain tests, no approval on import.
- PQ.05, MED.R9: patient/group split, near duplicates, exact lineage, TRAIN-only SARA, actual independent ML consumer, no implicit background.
- PQ.06, MED.R8: real authorized domain data, reference/uncertainty/quality/time results and limitations.
- PQ.08, MED.R12: no open applicable P0/P1, required exact-SHA CI, packaged macOS/Windows/Ubuntu, physical UAT and retained pilot/release gates; independent review + owner admission.
- R9/COCO.12 (future): named-point/template/visibility/source integrity, exact transforms, legacy denial, complete draft/history/review, independent COCO/YOLO Pose consumer and domain landmark benchmark.

Budget protocol MED.R2: freeze allowed bytes/pixels/pages/frames, decoded/scratch/RSS/temp disk, max segments, cancellation/timeout, history/cache and responsive UI before exposure. Existing ceilings not automatically increased; resource figures from Geometry/ISTE not transferred to native medical pipelines. Measure cold/warm, 3 OS, typical and worst admitted combinations. Missing dependency, skip, queued CI, historical PASS or successful parsing is not actual acceptance.

## 12. Owner decision register (existing MED.R2 and future R9)

| Decision | Recommendation / open question |
|---|---|
| Scope / sequence | Owner agreed 18.12.2026: unified industrial/medical/scientific 2D platform; native pixels/TIFF, DICOM Native + spatial calibration + SEG first, scientific measurements and applicable ISTE semantics on existing core, then independently admitted Keypoints; v1.2 contract decisions §3.1–3.2 and first two practical scenarios §4.1 approved as design priorities; docs-only branch authorized, coding HOLD |
| Vertical business routes | Scenario A: bounded TIFF microscopy → native ROI/annotation → verified measurements → independent review → admitted COCO Recipe/consumer. Scenario B: admitted single-frame DICOM → display/calibration → independent masks/review → exact-grid binary SEG/independent validator; precise fixture/reference/protocol and actual implementation OPEN. No new stage or automatic MED.R12 PASS |
| Scientific measurement scope | Logical tool candidates in §6.1; exact methods, units, tolerances, physical persistence and UI exposure still OPEN for MED.R2; no clinical use |
| Medical ISTE policies | Logical compatibility rules §6.2; reuse existing authority, no default new schema, exact mapping and runtime qualification still OPEN |
| Pixel/format allowlist | Approve specific SOP/syntax/dtype, TIFF codecs, actual reference fixtures; open |
| Storage / wire / migration | Minimal existing-contract extension if necessary; approve exact version/fence/restore/consumers; open |
| Calibration / metadata | Approved interpretation and display oracle, exact grid & ROI export rules; open |
| Privacy | Authorized deidentified source policy, confidentiality options, UID mapping, logging and data rights; open |
| Resources / dependencies | Numeric bounds, reference hardware, licensing/pinned decoder/writer and native bundles; open |
| Universal Taxonomy & Scientific Ontology Interoperability | Owner agreed 18.12.2026: retain mlH915 identity/profile/COCO/compiler unchanged; approved versioned external mappings per §3.3, DICOM first, other scientific and audio candidates only when needed. Exact physical representation, terminology release/license, mapping subset, authority and acceptance evidence OPEN for MED.R2/R6/R9; audio implementation HOLD |
| Scientific reference | Modality-specific floors, sampling, metrics and adjudication; open |
| R9 admission | Separate geometry/task/template/exchange design and owner approval after medical scope; future |

No new release gate from documentation alone. Freeze approved contracts before runtime. Each defect maps to existing ID, fixes qualified on actual SHA, no new phase per defect. Before merging this documentation back, reconcile against then-current approved baseline and owner decisions. No feature branch merge, CI bypass, runtime modification or clinical claim.

| External visualization strategy | Owner agreed 18.12.2026: external 3D Slicer for medical research, PyQtGraph and VTK investigation for audio (§7.1); no proprietary medical 3D engine by default. Bridge implementation and audio research remain HOLD; license/version/adapter/qualification OPEN. |

## 13. External normative references and candidates

- [DICOM PS3.3 A.51 — Segmentation IOD](https://dicom.nema.org/medical/dicom/current/output/chtml/part03/sect_A.51.html) — segmentation SOP classes and spatial relationship; exact grid here is narrower than standard.
- [DICOM PS3.3 C.7.6.2 — Image Plane Module](https://dicom.nema.org/medical/dicom/current/output/chtml/part03/sect_C.7.6.2.html), [C.11 — LUT modules](https://dicom.nema.org/medical/dicom/current/output/chtml/part03/sect_C.11.html) — spatial and display conventions.
- [DICOM PS3.3 C.8.20.2 — Segmentation Image Module](https://dicom.nema.org/medical/dicom/current/output/chtml/part03/sect_C.8.20.2.html), [PS3.5 chapter 8 — Pixel Data Encoding](https://dicom.nema.org/medical/dicom/current/output/chtml/part05/chapter_8.html) — sources for SEG encoding and independent frame/padding tests.
- [DICOM PS3.15 E.2](https://dicom.nema.org/medical/dicom/current/output/chtml/part15/sect_E.2.html) and [E.3](https://dicom.nema.org/medical/dicom/current/output/chtml/part15/sect_E.3.html) — confidentiality profile and options, including pixel/recognizable feature concerns.
- [pydicom](https://pydicom.github.io/pydicom/), [highdicom](https://highdicom.readthedocs.io/), [3D Slicer documentation](https://slicer.readthedocs.io/) — candidates for investigation, not admitted dependencies or proven consumers.
- [COCO data format](https://cocodataset.org/#format-data), [Ultralytics Pose dataset](https://docs.ultralytics.com/datasets/pose/) — future R9 reference formats; pin exact versions and verify actual consumers.

Pin standard editions and library versions at MED.R2/R9; references alone do not establish conformance. This v1.4 specification captures the owner-approved product direction and prioritizes the two existing-contract vertical business routes and owner-approved mlH915 ontology interoperability (§3.3) and external visualization strategy (§7.1), but technical candidates and implementation admission remain OPEN/HOLD as stated. It is a document-only design candidate. No code, tests, model weights, schema, dependencies or runtime admission have been changed by its publication.
