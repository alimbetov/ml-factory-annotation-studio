# MLF-AS-GAZ-STORAGE-ARCHITECTURE-R1–R12

## SQLite Metadata + Local CAS — Cross-Platform Storage & Server Review Integration

- Product: Annotation Studio Universal2D
- Repository: alimbetov/ml-factory-annotation-studio
- Sole branch: main
- Date: 2026-12-16
- Specification revision: R1.3 — Storage Engineering & Implementation Readiness
- Inspected runtime baseline: a5fd747c9157c59b61c143ce397aa7f014e05cc5
- Previous specification: R1.2 / 2775b14969d920751cf2f0e6414ebe1983345672
- Engineering design consolidation baseline: 83a0debf7a715dfd18310a166d6d852167a8ab60
- Status: SPECIFICATION BASELINE / DESIGN QUALIFICATION REQUIRED / IMPLEMENTATION NOT ADMITTED
- Desktop: Python / PySide6 / SQLite / Local CAS
- Target Data Factory: Java 21 / Spring Boot / PostgreSQL / RustFS (S3-compatible)

## 1. Цель и область

Отделить хранение крупных бинарных объектов от транзакционных метаданных. Перевести существующее Local CAS из вспомогательного зеркала в основное хранилище бинарных объектов (CAS Primary). Сохранить автономную работу Desktop на Windows, macOS и Linux, точные байты источников, аннотации, исторические ревизии, классификаторы mlH915, CV2D, SARA, QC, Outbox и независимое ревью.

Полный бизнес-сценарий: Team Lead регистрирует и назначает материал; Annotator получает точную версию, размечает, сохраняет и отправляет; authority выполняет техническую приёмку; независимый Reviewer (в том числе Team Lead при наличии соответствующего полномочия) скачивает точную отправленную ревизию, проверяет и утверждает либо возвращает на доработку; Annotator исправляет замечания новой ревизией; после независимого утверждения материал может быть включён в Approved Pool согласно действующим ограничениям.

Сначала квалифицировать существующий MOCK, затем отдельно согласовать и проверить реальную LIVE-интеграцию с Data Factory. MOCK не является серверной авторизацией или доказательством LIVE. Реализация Java-сервера, новые модели AI, temporal tracking, медицинский runtime и новый six-profile physical dataset export не входят в этот пакет. R1.2 включает совместимость проектируемого хранилища с будущими медицинскими и научными IMAGE_2D материалами: проектирование native plane identity, privacy, пространственных и количественных метаданных, подготовленных authority planes и versioned exchange. Это требования к дизайну и изолированной синтетической квалификации, а не допуск новых медицинских форматов в Desktop.

## 2. Исходное состояние и архитектурные ограничения

На baseline SQLite schema v7 содержит authoritative BLOB: assets.source_blob, assets.canonical_blob, video_sources.source_blob, video_frames.frame_blob, пакеты обмена и снимки классификатора. Существующий CAS mirror не заменяет их. SQLite-only restore сохраняет прежнюю область гарантий, но не восстанавливает внешние файлы и shared MOCK authority.

Повторно использовать:

- [ContentStore](../../backend/studio/content_store.py) — SHA-256, проверяемые файлы, временная публикация, fsync, защита путей и идентичности файлов.
- [WorkspaceContent](../../backend/studio/workspace_content.py) — журнал content_publications, зеркалирование и replay.
- [Storage inventory](../../backend/studio/storage_inventory.py), retention, workspace_restore, storage_budget.
- Существующие intake, outbox, review, registry, source provenance и semantic exchange.

Обязательные ограничения: [AGENTS.md](../../AGENTS.md), только main, exact-SHA, non-force expected-SHA update; KISS/YAGNI/DRY/SOLID; модульный монолит; Feature Freeze с выделенным storage remediation scope; Assisted Only; никакого второго файлового движка или локального RustFS/Docker/PostgreSQL на рабочей станции. Существующие обязательные проверки не ослаблять. Не создавать новые таблицы/сущности/DTO без обоснованной необходимости и согласования минимального состава. Не менять существующие wire contracts, mlH915, CV2D, независимый review, SARA и допуск моделей. Не удалять legacy BLOB до отдельного разрешения по результатам квалификации.

Нормативные зависимости:
- [Desktop architecture](../v1/architecture.md)
- [Workspace mirror R13](../audits/workspace-mirror-r13.md)
- [Storage retention runbook](../runbooks/storage-retention.md)
- [LIVE exchange v1.6](../contracts/live-exchange-contract-v1.6.md) — нормативный проект, не готовый сервер; согласовать более поздние DTO и single-installation boundary до интеграции, не вводить старые tenant-сущности автоматически.
- [Dataset dual-file exchange](../contracts/dataset-dual-file-exchange-r1.md)
- [Dataset recipe candidate](../qualification/universal2d-dataset-recipe-r1.md)
- [Data Factory foundation](data-factory-foundation-r1.md)
- [Medical v1.2 — Desktop / Server Responsibility Separation](annotation-studio-universal2d-medical-v1.2.md)
- [Universal2D Product Direction v1.3](annotation-studio-universal2d-product-direction-v1.3.md)
- [Native NPY design freeze R0.3](../qualification/universal2d-medical-design-freeze-r0.3.md)
- [Medical implementation admission IA R0.4](../qualification/universal2d-medical-implementation-admission-r0.4.md)

### 2.1. Согласование прежних медицинских ограничений

Medical v1.2, Product Direction v1.3 и IA R0.4 сохраняют историческую BLOB-семантику, не допускают глобальную миграцию или medical runtime без отдельного решения. CAS Primary — отдельно предложенная storage remediation architecture. R1.2 проектирует её совместимость с медицинским направлением заранее, но не отменяет прежних implementation gates, не утверждает v8 DDL, не допускает медицинские источники в текущий релиз и не изменяет исторические документы. До утверждения ST.R1–R2 и соответствующего MED.R2/TR.R1–R4 сохраняются текущие runtime/storage ограничения. Не проектировать две конкурирующие миграции BLOB→CAS и legacy PNG→native plane: согласовать единый минимальный план версионирования и независимые gates, не перекодируя исторические raster bytes. MED.R1/TR.R0, IA.06/07 и последующие TR/MED gates остаются обязательными.

### 2.2. Уточнения R1.1 по фактической реализации

| Наблюдение в baseline | Требование к проектированию |
|---|---|
| ContentStore.put/read принимают/возвращают bytes; лимит 256 МиБ | Потоковый API в существующем классе; не заменять bounded read для inference без необходимости |
| WorkspaceContent.mirror обходит source/canonical assets; видео и архивы не входят в этот обход | Полная инвентаризация всех бинарных ролей, не считать текущий mirror завершённой миграцией |
| content_publications keyed by sha; COMMITTED сегодня означает завершённое зеркалирование | Разделить доказательство наличия объекта и завершение бизнес-операции; нельзя переинтерпретировать старые записи как подтверждение CAS-only |
| assets.canonical_blob NOT NULL; video_sources.source_blob и video_frames.frame_blob NOT NULL | Версионированная минимальная schema delta; никакого zeroblob как заменителя содержимого |
| VIDEO_FRAME assets.source_sha указывает на исходное видео, source_blob может быть NULL | Различать source video, raw frame и canonical frame; не выводить роль содержимого только из имени sha-поля |
| discarded_assets/discarded_derivatives скрывают записи, не удаляют байты и историю | Скрытые материалы и lineage входят в миграцию, backup и reference graph |
| workspace_restore проверяет v7 и BLOB непосредственно | Отдельный version-aware restore path с проверкой обязательных CAS-ссылок, без ослабления legacy проверки |
| semantic_outbox имеет STAGED/COMMIT_UNKNOWN/ACCEPTED/CANCELLED; review хранится отдельно | Сохранить persisted enum и разделение технической приёмки/ревью; дополнительные состояния только после согласования |

Это результаты анализа исходного кода, не измерения эксплуатации. ST.R1 обязан подтвердить полный список и проверить появившиеся с baseline изменения.

### 2.3. Единый нормативный документ и статус RQ

Данный документ — основной storage requirements baseline. [ST.R1–R2 design candidate](universal2d-storage-design-r1-r2.md) и [RQ design](universal2d-storage-design-rq.md) — supporting evidence/design proposals, не независимые конкурирующие ТЗ. При расхождении применять настоящий storage contract совместно с AGENTS.md, существующими утверждёнными бизнес-контрактами и MED/TR/PQ gates. Изменение последних требует отдельного owner decision.

Наблюдение на engineering baseline: подготовлен [exact-tree inventory / BLOB measurement script](../../scripts/qualify_storage_design.py) и [изолированный CI workflow](../../.github/workflows/storage-design-inventory.yml). Первый [run 49813655031](https://github.com/alimbetov/ml-factory-annotation-studio/actions/runs/49813655031) на SHA 83a0debf на момент проверки queued. Ни scan coverage, ни фактический объём BLOB не объявлены PASS. Первичная ручная карта потребителей неполная. R1.3 не отменяет открытые RQ.1–RQ.8, не утверждает физическую схему, не разрешает запуск ST.R3 без design gate.

## 3. Целевая архитектура и распределение ответственности

```mermaid
flowchart TD
  A["Annotator Desktop / Win · macOS · Linux"] --> M["SQLite metadata + immutable revisions"]
  A --> C["Local CAS: files"]
  A --> O["Outbox / Intake"]
  O <-->|"Authorised upload / download / receipt"| S["Authority API — MOCK first, LIVE separately"]
  S --> P["PostgreSQL metadata (LIVE)"]
  S --> R["RustFS / S3 objects (LIVE)"]
  S <-->|"Exact revision / claim / decision"| V["Independent Team Lead / Reviewer"]
  V --> VC["Reviewer-scoped SQLite + Local CAS"]
  S --> G["Approved Pool / Dataset Recipe admission"]
```

| Данные | Desktop | Data Factory (цель LIVE) |
|---|---|---|
| Проекты, задания, классификаторы | SQLite / локальный контекст | PostgreSQL / authority |
| Source / canonical identity, PTS, SHA-256, размеры | SQLite | PostgreSQL |
| Polygon, COCO RLE, атрибуты, ревизии, QC, provenance | SQLite | PostgreSQL / согласованный контракт |
| Оригинальные фото/видео, кадры, canonical, ROI/SARA | Local CAS | RustFS |
| Пакеты отправки и крупные архивы | Local CAS | RustFS |
| Outbox, Work ID, Receipt ID, решения review | SQLite / локальная проекция | PostgreSQL / authority |
| Dataset ZIP | Local CAS / Export | RustFS |

Небольшие неизменяемые снимки классификаторов и структурированные payload допустимо оставить в БД. Не выносить все BLOB ради формальной унификации.

```text
workspace/
  studio.sqlite3
  objects/
    ab/
      <full-sha256>
  staging/
  cache/
    thumbnails/
    previews/
  managed-v1/
```

Структура staging/cache является проектным предложением: сначала инвентаризировать и повторно использовать действующие каталоги, не создавать параллельные структуры. Путь CAS выводится из SHA-256; исходное имя — метаданные, не storage key. Пользовательские абсолютные пути не являются идентификаторами объектов. Изолировать CAS в действующих границах workspace, режима подключения, проекта и пользователя. Shared MOCK authority — отдельная область. Глобальная межпроектная дедупликация не допускается.

### 3.1. Объект, бизнес-ссылка и область доверия

Физическая идентичность объекта = SHA-256 точных байтов + проверенный размер в рамках разрешённого storage scope. Семантическая идентичность определяется существующей сущностью, ролью содержимого и версией. Не подменять assetId, sourceId, workId, groupId, annotation revision, receiptId или taxonomy version хешем. SHA-256 не даёт полномочий. Media type относится к проверенной интерпретации содержимого и контракту; не выводить его из расширения или произвольного имени. Исходные байты не перекодировать при миграции.

| Роль | Правило |
|---|---|
| Original photo | Точные импортированные байты; неизменяемый source identity |
| Original video | Точный поток исходника, отдельный video/source identity |
| Raw video frame | Точные байты извлечённого кадра; PTS и frame_sha сохраняются |
| Canonical image/frame | Точные canonical bytes и canonical_sha, dimensions не меняются |
| Prepared/SARA image | Собственные canonical bytes, обязательная source/parent/revision/recipe lineage |
| Submission archive | Замороженные bytes конкретной операции, не пересборка при retry |
| Dataset ZIP и sidecar | Две отдельные роли, если применим dual-file; обе обязательны для одной доставки |
| Taxonomy snapshot/structured JSON | Сохранять существующий authoritative byte contract; небольшие payload могут оставаться в SQLite |
| Thumbnail/preview | Воспроизводимый cache, не training image и не источник истины |

Если source и canonical или разные кадры имеют одинаковые байты, разрешено хранить один физический объект в одном scope, не сливая ссылки или аннотации. Запрещено dedup по имени, размеру, perceptual similarity или только declared hash без верификации. Near-duplicate/group split semantics остаются независимыми от CAS.

### 3.2. Storage access boundary

Все бизнес-потребители используют согласованный accessor существующего storage/service слоя: resolve exact business reference → validate scope/revision → checked read/stream/materialize. Не давать GUI прямой SQL к BLOB или доступ к произвольному CAS path. Новые абсолютные paths в persisted metadata и wire DTO запрещены. Обращения к bytes из legacy SQL должны быть учтены и переведены до cutover. Не создавать универсальный framework/плагинную систему хранения ради двух режимов; выбрать минимальные изменения существующих классов на ST.R2.

Байты на диске не являются секретными благодаря имени SHA. Сохранять права файлов workspace и изоляцию режима/сессии/проекта; запретить symlink/junction/traversal, передачу credentials, произвольные внешние пути и доступ другого пользователя по известному хешу. Локальный MOCK не является защитой от администратора ОС. Шифрование at rest, управляемые ключи, offline cache expiry и remote wipe не обещать: требования проекта согласовать отдельно, не вводить самодельное шифрование.

### 3.3. Medical / Scientific Native IMAGE_2D — compatibility contract

Одна Universal2D архитектура для промышленного, медицинского и научного CV; без отдельной БД, нового Work Registry, новой taxonomy, второго геометрического редактора или 3D engine. Research Use Only / Assisted Only. Никаких диагнозов, клинических рекомендаций, clinical admission, PACS/EHR или автоматического обучения.

#### 3.3.1. Матрица будущих форматов

| Формат | Предусмотреть в контракте хранения | Допуск |
|---|---|---|
| JPEG/PNG и поддерживаемое видео | Существующие exact bytes и legacy replay | RETAIN |
| TIFF 8/16-bit | Ограниченный native 2D plane/page, точный dtype и выбор страницы | Future P0 |
| DICOM single-frame | Ограниченное native 2D изображение, stored values, geometry/quantitative metadata | Future P0 |
| DICOM SEG | Бинарные 2D маски с точной source/frame/grid привязкой, instance/overlap | Future P0 |
| DICOM multiframe / OME-TIFF | Ограниченный выбор frame/plane, без загрузки всего объёма | Future P1 |
| BigTIFF, large TIFF/OME-TIFF, SVS | Только отдельно квалифицированные externally prepared 2D plane/ROI | DEFERRED |
| NIfTI / NRRD | Только future externally prepared 2D plane/mask | DEFERRED |
| Native 3D, volumetric segmentation/reconstruction | Не входит в Universal2D | HOLD |

P0/P1 относятся к будущему MED scope, не являются обязательством реализовать decoder в ST.R1–R12. Текущие неподдерживаемые форматы должны отклоняться явно. Не считать derived PNG доказательством native format support. Не вводить новые библиотеки DICOM/TIFF/WSI, PACS или сервис подготовки в рамках этого ТЗ.

#### 3.3.2. Единственный неизменяемый native plane

| Представление | Storage / authority |
|---|---|
| Допущенный исходный файл | Exact source bytes в scoped CAS; source_sha/source identity/version |
| Native canonical plane | Один точный canonical object в CAS, candidate restricted NPY; canonical_sha exact encoded bytes |
| Native plane manifest | Строгие versioned metadata, привязанные к source/plane/object identity; небольшой immutable payload может быть в SQLite |
| Stored samples / quantitative transform | Native integer samples + проверенные modality transform/units/validity; не создавать второй mutable pixel master |
| Display image | Временный buffer или rebuildable cache, зависит от window/level/LUT; не canonical или training input |
| AI model input | Derived transient representation с model/version/ROI/transform provenance |
| Annotation / mask | Существующие canonical 2D geometry и точный RLE; SEG отдельный versioned exchange object после admission |
| Training projection | Явно квалифицированная производная, policy/version/transform; не скрытая замена canonical |

Не конвертировать medical uint16/int16 в RGB8 ради хранения. Изменение window/level, contrast, LUT, zoom или model normalization не меняет native pixels, canonical_sha, geometry, annotation revision или medical plane identity. Не применять windowed/normalized pixels как авторитетные количественные данные. Результаты AI переводятся обратно в точную canonical grid по квалифицированному преобразованию; display cache и AI cache не являются источником истины.

Предпочтительный формат native canonical по IA R0.4: restricted NPY 1.0, scalar HWC (H,W,1), C-contiguous, allowlist |u1, <u2, <i2; W/H <=4096, decoded payload <=64 MiB, header <=1024 bytes. Это **provisional synthetic proof bounds**, не production decoder limits. Точный file length, checked dimension/product, supported descriptor и header grammar проверять до allocation; запрет pickle, object/structured/float dtype в данном proof, NPZ, extra/duplicate keys, trailing bytes и неподдерживаемых layouts. Raw source endian сохраняется в исходных bytes; normalized little-endian plane допустим только после доказанного value-preserving decode. RGB/другие dtype/codec combos — отдельная qualification. Повторно использовать pinned NumPy и существующий isolated qualify_native_npy.py; не вводить NP1 или второй runtime codec без основания. Actual target OS/NumPy and independent oracle evidence остаётся OPEN до проверки.

#### 3.3.3. Native plane identity и пространственные данные

Переиспользовать candidate NATIVE_PLANE_1 из IA R0.4. Это логический контракт для ST.R2/MED.R2, не утверждённая публичная версия, DDL или DTO. Обязательные группы:

- source: immutable ID/version, admitted source SHA-256, origin, format, authenticated authority reference для external preparation;
- selection: однозначная page/frame/plane/channel selection и индексная конвенция;
- samples: exact canonical NPY SHA-256, byte length, H/W/C, dtype, layout, channel semantics;
- decoding: decoder/version, transfer syntax/encoding если применимо, value-preserving selection/decode policy;
- geometry: pixel-edge convention, coordinate-space identity, grid, verified calibration/spacing/origin/directions и mapping к source;
- quantitative: stored-value semantics, transform identity, validity/padding, units только если подтверждены;
- binding: project/material/revision/policy/group/authority и exact manifest digest на существующей границе acceptance.

Manifest serialization сохраняет кандидат IA R0.4: deterministic UTF-8 JSON, strict field grammar, без duplicate/unknown keys, nonfinite, ambiguous representation; нормализованные конечные decimal strings для дробных значений и bounded integers. Exact canonical bytes хешируются без self-hash или поздней receipt. Окончательная grammar, decimal precision и cross-language oracle подлежат MED.R2/ST.R2 согласованию. Нельзя смешивать source SHA, encoded plane SHA и manifest identity. Смена source/selection/geometry/quantitative transform меняет identity и требует действующего re-review; изменение display исключено из identity. Одинаковый NPY SHA не объединяет разные калибровки, пациентов/образцы, source provenance или задания.

Измерения в мм, мм² и количественные единицы только при подтверждённой калибровке/transform; иначе pixel units либо NOT_EVALUATED/BLOCKED согласно policy. Не выдумывать spacing, origin, orientation или HU. RLE и будущий SEG должны соответствовать exact grid, frame/plane, orientation и source reference; запрет silent resampling или замены segmentation из соседнего кадра.

#### 3.3.4. Local / server source boundary

Для допущенного standalone 2D источника хранить его проверенные bytes один раз в workspace. Multipage/frame references могут указывать на один оригинал; не копировать целый study/slide/volume в каждую запись. При тяжёлом источнике серверная future preparation (отдельно согласованная) хранит оригинал один раз в RustFS, а Desktop получает только разрешённую ограниченную prepared plane/ROI с exact bytes/hash, parent identity/version/digest, plane selection, transform/grid, dtype/units, group и verified authority lineage.

Если родительский объём не получен, не записывать выдуманный local source path/blob и не заявлять raw/local replay verification. Различать VERIFIED_BYTES и CLIENT_DECLARED/authority-derived reference согласно согласованному контракту; missing authority блокирует соответствующий exchange/dataset claim. SARA допускает только точный source-backed ROI из доступной квалифицированной плоскости, fixed dimensions, без synthetic pixels, default medical no rotation/flip/intensity/elastic; если необходимы недоступные pixels — BLOCKED или отдельно квалифицированная preparation от authority. SARA остаётся approved TRAIN-only; никаких 3D/cross-slice operations.

#### 3.3.5. Privacy и clinical boundary

До normal workspace/cache/outbox допускаются только synthetic или независимо проверенные deidentified inputs. Privacy admission до записи в normal CAS, thumbnails, previews, backups и authority transfer; неподтверждённое содержимое не публикуется. Входной процесс для неизвестных источников требует отдельной квалификации контролируемой области и безопасного отказа; не обещать автоматическое полное обезличивание. Проверять metadata identifiers, private tags/embedded metadata, burned-in text/overlay и все производные/экспортируемые представления согласно будущей MED.R7 policy. Нельзя просто переименовать файл, убрать имя из GUI или использовать SHA как обезличивание.

Сохранять exact bytes **допущенного обезличенного источника**; не путать его с запрещённым оригиналом до обработки. Связь с исходным клиническим идентификатором, если необходима, регулируется отдельно authority, не хранится в обычном Desktop. Использовать непрозрачные project-scoped patient/specimen/study/source group identifiers, не PHI в именах файлов, путях, логах, UI diagnostic, evidence, telemetry, manifest и backups. UID/reference mappings только по согласованной deidentification policy; SEG и manifest сохраняют проверяемую ссылочную согласованность обезличенного набора. Ревьюер получает лишь разрешённую exact revision и необходимые native pixels/metadata, не полный patient study без прав. Local CAS hash не является контролем доступа или шифрованием. Требования к encryption at rest, legal retention/purge и медицинской privacy юрисдикции остаются отдельным gate; нельзя заявлять HIPAA/GDPR/clinical compliance на основании этой архитектуры.

Для medical/scientific datasets пациент/образец (при наличии), study/series/source lineage и group/split authority должны предотвращать leakage между TRAIN/VAL/TEST; отсутствие необходимой проверенной группировки блокирует claim. Не выводить patient identity из filename/hash, не подменять authority group обычной dedup. Не объединять/распределять разные материалы по пациенту на основании similarity. Existing Approved Pool, review, immutable versions, six task profiles и current recipe constraints сохраняются.

#### 3.3.6. Exchange compatibility

Legacy JPEG/PNG/video bytes, v2/v3.0/v3.1 и двухфайловый dataset contract остаются неизменными. Legacy consumer не получает NPY под именем PNG. Будущий medical exchange требует explicit encoding/version dispatch, строгого manifest/schema, exact native plane/annotation/geometry binding, независимого tensor/mask/SEG consumer и согласованного Java DTO/authority validation. Unknown version/encoding → fail closed. No new wire version or API assigned here. Server receipt ≠ независимое утверждение медицинского специалиста/квалифицированного reviewer ≠ training admission. Медицинские критерии качества и квалификация reviewer определяются отдельно MED/PQ, не автоматически из роли Team Lead.

### 3.4. Минимальный schema contract — кандидат A

Предпочтение: переиспользовать существующие бизнес-таблицы и digest fields. Не вводить Object Registry, новую domain entity, дополнительный storage service или глобальную dedup. Отдельный descriptor registry допустим только если exhaustive inventory докажет невозможность надёжного reference contract с вариантом A, с отдельным обоснованием и approval. Таблица ниже — логическая candidate delta, **не утверждённая DDL**.

| Scope / table | Heavy bytes | Existing binding | Candidate delta / правило |
|---|---|---|---|
| Desktop assets | source_blob | source_sha, source_id, source_format | source_size; явная семантика materialized source, не выводить из наличия SHA |
| Desktop assets | canonical_blob | canonical_sha, width, height | canonical_size; обязательный verified canonical |
| Desktop video_sources | source_blob | source_sha, size_bytes | Переиспользовать размер; один оригинал |
| Desktop video_frames | frame_blob | frame_sha, video_id, decoded_index | frame_size; exact frame/PTS binding |
| Desktop mock_submissions | archive | snapshot_hash, idempotency_key | archive_sha + archive_size; snapshot_hash не является digest ZIP |
| Desktop semantic_outbox | archive | archive_sha, manifest_sha, operation identity | archive_size; frozen bytes |
| Authority team_sources | raw | sha, size, project/source/task/revision | Reuse sha/size; Team Lead original, assignment and state remain separate |
| Authority mock_local_images / mock_local_videos | raw | sha, size, project/user/source | Переиспользовать sha/size; business registration остаётся отдельной |
| Authority semantic_mock_receipts | archive | archive_sha, manifest_sha, receipt identity | archive_size; accepted bytes immutable |
| Authority mock_dataset_delivery | archive, summary | archive_sha, summary_sha, packageId | archive_size; summary bounded structured exception или summary_size при переносе; один полный комплект |
| Authority mock_train_candidates | image | image_sha, metadata_sha | image_size; metadata сохранить exact bytes |
| Desktop project_taxonomy_snapshots / authority_taxonomy_versions | payload | sha, version, size где есть | Bounded structured exception после измерения |
| Authority mock_dataset_versions | manifest | manifest_sha, dataset/version | Bounded structured exception после измерения |
| Future native plane | canonical object + manifest | canonical_sha, source identity | Явный encoding/manifest binding только после MED/TR approval; legacy PNG unchanged |

Canonical/source/frame/archive sizes — exact positive byte counts для обязательных непустых media/archives, checked integer types. Нулевые BLOB запрещены как заглушки. Отсутствие локального source object допустимо только для действующей роли/lineage (например derived row или VIDEO_FRAME), не как fallback при missing object. VIDEO_FRAME source_sha — digest родительского видео; frame_sha — digest raw frame; canonical_sha — digest canonical bytes. Все три могут отличаться. Material IDs, source mapping, unique keys, foreign keys, triggers, history, discarded records, immutable receipts и original annotations сохранить. Для будущего external prepared source отсутствие локального raw parent описывается явной согласованной authority reference, не фиктивным BLOB.

Путь выводится из scoped root + validated SHA; source name, extension, MIME type, logical role и exact digest — разные понятия. Никаких абсолютных путей в бизнес-строках. Обязательный reference inventory включает row identity, role, object digest, exact size, scope и authority/retention semantics; физическое описание не заменяет бизнес-FK. Small structured exception register должен перечислить allowed columns, declared byte ceilings, validation, immutable identity и причину сохранения в БД; неизвестный крупный payload не получает exception автоматически. Schema version number, column names/types, constraints и table rebuild strategy утверждаются отдельно на ST.R2, а не в R1.3.

### 3.5. Authority roots и cross-scope access

Desktop LOCAL/MOCK/LIVE workspace boundaries остаются существующими. Для MOCK использовать существующий workspace_for и membership checks; annotator и reviewer имеют отдельные scoped roots. Authority-owned CAS — отдельная область, предлагаемое разделение по project scope; safe key выводится из существующей identity, не произвольного user path. Проверка полномочий на каждом registration/download/review/rework/export, даже если digest уже есть на диске. Отдельно квалифицировать authority backup/migration, включая принятые пакеты и TRAIN-кандидаты. Не путать inner legacy project ID с внешней authority project identity. Для LIVE сохранять действующие file-based exchange staging/cache и scope identity до отдельного согласованного DTO/transport решения; не создавать вторую копию без бизнес-необходимости. В R1.3 не утверждаются конкретные новые root paths или серверные таблицы.

## 4. Кроссплатформенный контракт

Использовать действующее определение workspace и QStandardPaths. Возможные стандартные корни: Windows — %LOCALAPPDATA%/MLFactoryStudio, macOS — ~/Library/Application Support/MLFactoryStudio, Linux — XDG_DATA_HOME или ~/.local/share/MLFactoryStudio. Эти примеры не являются предписанием сменить действующие пути. Пользователь может выбрать отдельный SSD; перенос данных — контролируемая операция с верификацией, не автоматическое перемещение.

Предпочтительные локальные файловые системы: NTFS, APFS, поддерживаемые локальные Linux FS. Не обещать сетевые FS, внешние носители или конкретную durability-гарантию без отдельной проверки. Atomic publication выполняется на том же томе; межтомовый перенос требует отдельного staging/copy/verify. Поддерживать Unicode, кириллицу, пробелы, длинные пути, чувствительность к регистру, блокировки Windows, symlink/junction/reparse-point protection, read-only, disk full, отключение внешнего диска. Не ослаблять существующую проверку файловых дескрипторов Windows.

## 5. Инкременты реализации

### ST.R1 — Binary Dependency Inventory (P0)

Полный реестр бинарных полей и потребителей, включая assets source/canonical, video_sources, video_frames, semantic_outbox, mock_submissions, shared MOCK authority, dataset versions/dual-file delivery, project_taxonomy_snapshots, managed backups, discarded_assets/discarded_derivatives, исторические ревизии.

Найти все SELECT/INSERT/UPDATE, length(blob), zeroblob, blobopen и прямые обращения к bytes, включая тесты и вспомогательные скрипты. Проверить import, preparation, augmentation, segmentation, QC, deduplication, export, review, retention, restore, signed transfer. Для каждого потребителя: путь, метод, тип объекта, read/write path, авторитетность, хеш/размер, область доступа, срок жизни и план миграции. Не ограничиваться get_image().

Deliverable: Storage Consumer Inventory, полный список зависимостей и карта рисков. Никакого runtime изменения на этом этапе.

#### ST.R1.1. Inventory closure, а не количество совпадений

1. Зафиксировать exact SHA/tree, clean checkout, source scope. Выполнить committed-tree scanner для всех Python/SQL; проверить другие применимые файлы, DDL/migrations, workflows, scripts, fixtures, dynamic SQL, SELECT *, implicit row reads, BLOB I/O и indirect call graph.
2. Сопоставить фактический schema inventory закрытой копии Desktop и отдельной копии MOCK authority с DDL и runtime initialization paths. Проверить также optional tables, старые schema versions и schema-without-initialize paths; не ограничиваться declared BLOB affinity.
3. Для каждого candidate consumer записать file/blob SHA/line/function, role, R/W/verify/metadata, scope, call path, disposition KEEP_STRUCTURED / MIGRATE / LEGACY_ONLY / UNRELATED / OPEN (это категории отчёта, не persisted enums), test IDs и reviewer. Неприменимые совпадения обосновать.
4. Сверить все binary roles §3.4, mandatory references, package readers, native PNG-only assumptions и storage maintenance. Доказать, что нет unresolved in-scope heavy-byte consumers. Полноту оценивать по coverage источников и закрытию зависимостей, а не числу grep hits.
5. Подготовить exact-SHA machine-readable inventory и independent review; scan PASS != semantic closure PASS. При ошибке чтения/парсинга или unresolved dynamic reader статус остаётся OPEN/FAIL.

Использовать существующий qualify_storage_design.py, не создавать конкурирующий scanner. Его текущий scope Python/SQL и lexical/AST candidates достаточен для первой инвентаризации, но не для автоматического заявления полноты. Actual runtime schema measurements, fixtures и authority coverage — отдельное evidence. Обязательный RQ.1/RQ.2 exit: все in-scope consumers имеют подтверждённую disposition и проверяемый migration/test plan.

### ST.R2 — Local CAS Primary Contract (P0)

Использовать существующий ContentStore. Объекты неизменяемы; ключ — полный SHA-256 точных байтов. Минимальный логический дескриптор: sha256, size_bytes, media_type, storage key только если не выводится из sha, время публикации только если требуется журналом. Переиспользовать существующие поля, не дублировать метаданные.

Определить для каждого вида объекта его владельца, scope, authoritative reference, правила чтения/записи, retention и проверку права доступа. Один физический объект может соответствовать нескольким разрешённым бизнес-сущностям; одинаковый хеш не объединяет задания, права или ревизии. Определить минимальную версионированную SQLite schema delta, migration/rollback и cross-platform contract. Решение о новых таблицах/колонках — отдельный design gate.

Deliverable: согласованный CAS Primary Design + Metadata Contract. ST.R3–R12 не начинать до утверждения ST.R1–R2.

#### ST.R2.1. Logical accessor operations / invariants

Не утверждать имена public methods/API до review. В существующих ContentStore/WorkspaceContent/service boundaries предусмотреть:
- ingest/put stream: explicit role/scope, budget, expected size/hash если известны, bounded staging, actual digest, verified immutable descriptor;
- resolve/read: authorization по business reference до доступа к CAS, expected digest/size, verified file handle и bounded read или streaming; не открывать произвольный путь из GUI;
- verify/copy: независимая сверка exact bytes и размера при копировании, backup, upload; no in-place mutation;
- publish/commit: verified objects before business metadata transaction; отдельная операция reconciliation;
- error: distinguish missing, corrupt, unsupported encoding, policy/scope denial, capacity, cancelled, busy, uncertain commit. Сохранить текущие machine codes где применимы; новые коды только с обоснованием. Не показывать ошибку как отсутствие материала/успешный fallback.

Выбор одного стабильного canonical encoding на admitted material. CAS transport/storage format-agnostic; decoder/geometry/privacy admission остаются в business layer. Legacy raster read path и native plane manifest dispatch сохраняют свои контракты; storage migration не переписывает exact bytes. No runtime model/decoder expansion.

### ST.R3 — Streaming Content Storage (P0)

Расширить существующий ContentStore потоковыми операциями записи, проверки, чтения/копирования; SHA-256 и size check без загрузки всего большого объекта в RAM; отмена, progress фактических байтов, ограничение ресурсов, переиспользование проверенного идентичного объекта, отказ при повреждении. Не заменять повреждённый объект незаметно.

Сохранить действующие лимиты до отдельной квалификации: на baseline MAX_OBJECT_BYTES=256 МиБ, MAX_SOURCE_BYTES видео=256 МиБ, MAX_OUTPUT_BYTES извлечения=512 МиБ. Потоковая запись сама по себе не разрешает увеличение лимитов. Для разных типов объектов сначала установить действующие бюджетные ограничения; inference может материализовать ограниченное изображение в RAM, а видео, архивы и backup должны обрабатываться потоково.

#### ST.R3.1. Resource limits и streaming acceptance

Baseline limits из source inspection: raster input 50 MiB / 60 MP; ContentStore object 256 MiB; video source 256 MiB / total extracted output 512 MiB; LIVE file_digest transfer check 512 MiB. Это разные существующие ограничения, не один общий cap. Canonical PNG после decode может быть больше input; archive или backup могут иметь иной budget. ST.R2 составляет per-role limit table (encoded bytes, decoded pixels/bytes, object/chunk, package member/count, total output, temp disk, peak RAM, timeouts), подтверждает текущие supported workloads и согласует несовпадения. Не повышать и не понижать действующий допустимый workload молча. Native NPY proof bounds §3.3.2 остаются provisional и отдельно gated.

Потоковый consumer должен ограничить чтение до budget, проверять короткую запись/ранний EOF/лишние bytes, cancel на границах chunks, expected size/hash и повторную верификацию после публикации. Не загружать весь video/archive/backup в RAM ради вычисления digest. Не передавать unverified object downstream; если streaming consumer делает необратимый side effect до финальной проверки, сначала использовать verified staging или другой доказанный fence. Проверка существующего объекта не должна перезаписывать повреждённый объект. Concurrent same-digest writers: доказать отсутствие подмены verified content и корректность recovery. Не обещать multi-writer support вне действующих locks. No unbounded decompression or decode.

### ST.R4 — Cross-Platform Filesystem Qualification (P0)

Квалифицировать контракт раздела 4 на Windows, macOS, Linux. Проверить одинаковую адресацию SHA, Unicode, длинные/перенесённые пути, регистрозависимость, атомарную публикацию на одном томе, файловые блокировки, подмену и ссылки, недостаток места, read-only, прерванную запись и отключение внешнего диска. Поддерживаемые OS/FS фиксировать по фактическим результатам. Симулированные сбои не считать физической проверкой power-loss.

#### ST.R4 acceptance matrix

| Среда | Обязательные доказательства |
|---|---|
| Windows / NTFS | QStandardPaths, Unicode, case-insensitive lookup, открытые handles/denied rename, junction/reparse protection, длинные пути в пределах поддерживаемой конфигурации |
| macOS / APFS | QStandardPaths, Unicode normalization без изменения hashes/IDs, read-only, file identity, case-sensitive/insensitive где доступны, .app вне каталога данных |
| Linux / local FS | XDG path, permissions, symlink, case-sensitive lookup, same-volume atomic publication |
| Все OS | restart, второй процесс, disk full, I/O failure, corrupted object, relocation в новый root, cancel/retry, independent restore |

Проверять фактическую FS и OS в evidence. Сетевые и removable FS не считать поддержанными по умолчанию; для отключения носителя проверить безопасный отказ, не обещать восстановление физически потерянных bytes. Runtime вне каталога .app/exe, пользовательские данные не удаляются переустановкой приложения. Workspace root и выбранный диск проверяются до write; перемещение только при закрытом workspace, с проверенной копией и явным переключением root.

### ST.R5 — Crash-Safe Publication (P0)

Переиспользовать журнал публикаций:

INTENT → WRITTEN → PUBLISHED → COMMITTED.

- INTENT: durable intent и ожидаемая идентичность/параметры операции.
- WRITTEN: временный файл, потоковая проверка размера и SHA-256.
- PUBLISHED: атомарная публикация на том же томе и доступные средства обеспечения долговечности, повторная проверка.
- COMMITTED: одна транзакция SQLite сохраняет бизнес-ссылки и завершение операции. Статус объекта сам по себе не означает, что все business references созданы.

Не создавать доступный материал до проверенной публикации необходимых объектов. Не обещать общую ACID-транзакцию между FS и SQLite. При сбое допускаются непривязанные объекты; не удалять автоматически. Recovery/replay должен быть идемпотентным, сверять фактические байты и ссылки, блокировать неоднозначность. Отсутствующий или повреждённый committed object — явный отказ, а не скрытая подмена.

#### ST.R5.1. Multi-object commit и recovery oracle

Единица публикации физического объекта и единица бизнес-коммита различны. Для фото source + canonical; для видео original + все выбранные frames/canonical; для submission/dual-file — полный неизменяемый комплект по контракту. Все обязательные объекты должны быть опубликованы и проверены до одной транзакции metadata publication. Нельзя показывать частичный видеоимпорт как завершённый или переводить receipt в принятое состояние, когда отсутствует один обязательный объект. Не держать транзакцию SQLite открытой на время сетевой передачи/долгой файловой записи. Существующий workspace lock и transactional compare-and-set остаются источником сериализации. ST.R2 определить, достаточно ли текущего operation/job journal и ссылок; новые журнал/таблица только при доказанной необходимости. Для неизвестного заранее SHA intent связывается с действующей operation identity и ожидаемыми параметрами, SHA вычисляется при staging и проверяется до publication.

| Fault boundary | Допустимое durable состояние после restart | Запрещено |
|---|---|---|
| До INTENT | Нет принятой операции | Новый видимый материал |
| Во время staging | Незавершённый временный файл/intent | Частичный файл как canonical |
| После WRITTEN до PUBLISHED | Проверяемый staged object или безопасный restart | Публикация без повторной проверки |
| После PUBLISHED до business commit | Verified orphan/операция на reconciliation, нет новой доступной ревизии | Автоматическая потеря старой ревизии, unverified reference |
| После business commit до UI response | Точный committed result, восстановимый по operation identity | Повторный материал/receipt при retry |
| Ошибка в любом элементе комплекта | Вся бизнес-операция не допущена; опубликованные объекты защищены | Частично принятый комплект |
| После commit объект отсутствует/повреждён | Блокировка потребителя, явная ошибка и квалифицированное восстановление | Silent fallback, подмена bytes, approval/export |

Проверить реальный process exit на доступных OS, injection на границах записи/flush/rename/SQL commit и повторный запуск. Проверить cancel до публикации и cancel после возможного commit, duplicate content и конкурентный доступ. Различать atomic visibility, process-crash recovery и гарантии внезапного отключения питания: последние требуют отдельной physical evidence. Полное хеширование и размер обязательны перед authoritative read/transfer; допустимая оптимизация повторной проверки только с доказанным identity fence, без ослабления безопасности.

### ST.R6 — Metadata Contract & Non-Destructive Migration (P0)

После design approval подготовить минимальную версионированную миграцию v7 (повторно проверить фактическую версию). Не переписывать историю миграций.

1. Закрыть конкурентную запись и проверить workspace lock.
2. Проверить capacity, включая временное сосуществование BLOB, CAS и backup.
3. Создать и проверить резервную копию.
4. Инвентаризировать все необходимые бинарные объекты.
5. Потоково опубликовать их в CAS.
6. Независимо проверить SHA-256, size, все обязательные ссылки и историю.
7. Сформировать migration manifest/report.
8. Проверить read parity через CAS.
9. Квалифицировать всех потребителей ST.R7–R11.
10. Выполнить контролируемый cutover только при выполнении условий admission.

До cutover BLOB защищены. Не использовать нулевые BLOB вместо содержимого. После cutover не скрывать повреждённый CAS fallback к старым bytes. Сохранить исходный workspace неизменяемым до подтверждения миграции. После создания новых ревизий возврат к старой копии не должен терять работу; необходима квалифицированная процедура восстановления/обратного переноса. Физическое удаление BLOB и VACUUM — отдельное решение после ST.R12.

#### ST.R6.1. Migration modes и необратимые границы

Это логические design states, не новые persisted enums. ST.R2 согласовать минимальный durable marker и совместимость версий. Не допускать смешанного режима, где разные потребители не знают authoritative backend.

| Gate | Source of truth | Условие выхода |
|---|---|---|
| G0 Inventory | Legacy BLOB | Полный реестр, проверенный baseline и план schema delta |
| G1 Verified copy | Legacy BLOB | Полный backup, CAS copy, independent hash/size/reference parity |
| G2 Shadow qualification | Legacy BLOB | Все обязательные потребители читают проверяемые CAS bytes в квалификационном режиме; no drift |
| G3 CAS cutover candidate | CAS primary; legacy copy защищена | Owner approval, vNext schema compatibility, migration + backup/restore + business gates; ни одной новой heavy BLOB-записи в целевом режиме |
| G4 BLOB retirement | CAS primary | Отдельный owner approval, проверенный recovery route, неизменяемый архив старой копии по политике; физическое удаление и компактизация только после этого |
| G5 Final admission | CAS primary | Повторная проверка actual post-retirement workspace, size и всех BSR; exact-SHA |

Уточнение: ST.R12 до G4 подтверждает CAS Primary candidate, а не финальную экономию диска. После G4 требуется отдельный фактический post-retirement PASS. Нельзя объявить финальный LOCAL_CAS_PRIMARY_TECHNICALLY_QUALIFIED, пока приложение в нормальном режиме продолжает писать authoritative media/archives как BLOB или legacy retirement/восстановление не квалифицированы.

Legacy v7 backups поддерживаются прежним строгим reader и отдельной migration path; новый schema version не открывается старым приложением, пока совместимость не доказана. Отказ должен быть до writes. Не модифицировать единственный исходный backup. План rollback указывает момент, когда простой возврат к v7 теряет новые ревизии: после этого допустим только проверенный перенос новых данных или восстановление актуального CAS snapshot; запрет silent downgrade.

Disk preflight учитывает живой DB/WAL, копию/backup, CAS unique objects, staging, migration scratch и возможную компактизацию с запасом, но не является резервированием диска. При ENOSPC сохранить исходную БД, старые bytes и состояние операции; новая версия не публикуется частично. Migration manifest должен включать exact SHA/size, роль, source row/version и target reference; независимый verifier проверяет все обязательные записи, включая скрытые/исторические. Сверять число business references отдельно от числа unique objects.

#### ST.R6.2. Version fence и независимые migration domains

Desktop workspace schema и shared MOCK authority schema — разные domains; inventory фиксирует каждый фактический schema/initialization path. Не считать PRAGMA user_version=7 универсальной версией всех DB. Для каждого domain утвердить compatibility matrix, migration ledger/marker (минимальный существующий или обоснованный extension), rollback/forward recovery, scope identity и проверку доступности новой версии. Старая программа может обходить initialize через connect/transaction: доказать отказ до записи во всех поддерживаемых entrypoints. Один новый version check в новом приложении не защищает от запуска старого бинарника. Предпочтителен отдельный candidate root, защищённый исходный workspace, явное переключение; конкретный механизм fence подлежит квалификации. Не заявлять абсолютную защиту от произвольного SQLite client/администратора ОС.

При миграции preserve schema constraints/indexes/triggers, row IDs и all immutable metadata; copy/verify не должен менять annotation history или server receipt. Старый и новый domains могут временно сосуществовать только при явной совместимости и поддерживаемых transport semantics. Нельзя выдать partial global admission, когда authority package bytes ещё не доступны Reviewer. Переход authority отдельно согласуется и квалифицируется; не мигрировать пользовательский и общий DB в одной неатомарной процедуре с обещанием общей rollback.

Механизм G3/G4 должен явно решить NOT NULL legacy columns: разрешено подготовить новую metadata schema/отдельную защищённую legacy копию при согласовании, но нельзя оставлять fake empty BLOB в новой authoritative схеме. Retirement означает вывод heavy BLOB из активного хранилища после отдельного допуска, а не обязательное уничтожение защищённой исторической резервной копии. G5 проверяет оба migration domains и фактическое состояние normal runtime.

### ST.R7 — Local Photo / Video / Annotation Parity (P0)

Сохранить существующие local photo/video intake, точные PTS, canonical image, CropMaster, Tiling, Polygon, Mask RLE, Undo/Redo, четыре активных AI-движка (SAM 2.1 Tiny/Small ONNX FP32, EfficientSAM FP32, GrabCut), Smart Contour, postprocessing, сохранение/открытие ревизии, IQA/QC, SARA, COCO export.

Сравнить исходные байты, SHA-256, native/canonical dimensions, геометрию, RLE, source/group identity, parent linkage, provenance и историю до/после. SARA читает проверенный оригинал и сохраняет fixed-dimension source-aware ROI, без скрытого Resize/Letterbox. Не менять правила допуска производных и TRAIN-only policy.

### ST.R8 — Server Download & Task Intake (P0)

MOCK first. Team Lead регистрирует исходник, назначает задачу. Annotator получает действующий context/lease, точную версию исходного файла, скачивает в ограниченный staging, проверяет размер/SHA-256/media, публикует в CAS, транзакционно фиксирует mapping и открывает редактор.

Повторное получение идентичного объекта разрешено только после проверки полномочий, scope и identity. Повреждение кеша — явное сообщение и повторная авторизованная загрузка. Не использовать наличие хеша как авторизацию. Offline draft не означает право отправки после expiry/revocation. Range/resume — только при подтверждённой поддержке и проверяемой immutable identity; иначе restart. LIVE следует действующему контракту и согласованным DTO, не активируется MOCK-тестом.

### ST.R9 — Outbox & Server Submission (P0)

Сохранить существующие submission v2, CV2D v3/v3.1 и semantic gates. Заморозить точные bytes из сохранённой ревизии; архивы в CAS, метаданные/состояния в SQLite. Использовать применимые project/task/work/revision/source/canonical/taxonomy/annotation/provenance/QC/package digest/idempotency/expected version из существующего контракта; не изобретать wire-поля.

Persist Outbox перед передачей, отправить разрешённые объекты, проверить ответ, получить technical receipt, зафиксировать статус. Серверные оригиналы не отправлять обратно без необходимости. Локальные оригиналы — только по rawPolicy REQUIRED/OPTIONAL/DERIVED_ONLY. Не передавать абсолютные пути, постоянные S3 credentials, tokens или signed URLs в логах. Сервер проверяет фактические байты, размер, geometry, rights, taxonomy, revision, lease, lineage и QC. S3 ETag не заменяет SHA-256.

Same operation + same bytes = same receipt; same identity + different bytes = conflict. COMMIT_UNKNOWN требует reconciliation, не нового idempotency key. После freeze редактирование создаёт новую ревизию. Сохранить отмену до commit boundary; после возможного commit не утверждать rollback. Batch означает отдельные submissions согласно контракту, не произвольный новый формат.

#### ST.R9.1. Transfer / review status separation

Не вводить общий enum для local revision, transfer и review. Использовать существующие контракты (точное mapping ST.R1–R2).

| Уровень | Текущие/согласованные состояния | Источник |
|---|---|---|
| Local annotation | DRAFT / APPROVED (локальное подтверждение) | SQLite revision; не server review |
| MOCK Outbox | STAGED / COMMIT_UNKNOWN / ACCEPTED / CANCELLED | semantic_outbox |
| Technical receipt | MOCK_ACCEPTED либо согласованный LIVE receipt | Authority |
| Independent review | PENDING_REVIEW / IN_REVIEW / APPROVED / CHANGES_REQUESTED | Authority review projection |
| Dataset eligibility | По Approved Pool, current revision, taxonomy/policy, SARA/split gates | Dataset authority |

Не менять enum для удобства GUI; network/worker retry/error — наблюдаемые условия существующего механизма, не approval. Сохранять attempt identity, package digest и exact bytes до подтверждения. Если клиент не получил ответ после commit, сверять authority по существующему operation/submission identity. Если receipt отсутствует и исход не доказан, блокировать повтор с новой identity. Retry с тем же idempotency key, payload и контекстом только по согласованной политике. 401/403 требуют reauth/rights, 409 — resolution, 422 — validation; 429/5xx — ограниченный retry согласно контракту. Нельзя автоматически переотправлять чужие, устаревшие или неподтверждённые версии. Staging URL scoped и временный; не сохранять его как permanent object identity.

Для LIVE сервер обязан верифицировать immutable объект до публикации receipt в PostgreSQL; RustFS и DB не образуют общей транзакции. Незавершённая публикация reconciled через существующий/proposed server contract. Dual-file dataset delivery: техническая приёмка только когда оба файла и sidecar/inner summary соответствуют manifest; не использовать legacy dataset export для нового recipe snapshot без его отдельного допуска.

### ST.R10 — Independent Team Lead / Reviewer Acceptance (P0)

Полный MOCK photo/video flow: очередь → claim → загрузка точной отправленной ревизии, изображения, аннотаций, метаданных и QC → собственный scoped CAS → верификация размера/хеша → read-only просмотр Polygon/Mask/category/attributes → решение и комментарий → authority.

APPROVED или CHANGES_REQUESTED привязаны к точной ревизии/материалу/проекту/identity, actor и действующим полномочиям. Team Lead имеет право решения только при соответствующей Reviewer capability. Сохранить separation/no self-review policy. Technical receipt не равен APPROVED. Reviewer не редактирует отправленные bytes. Concurrent decisions: одна авторитетная CAS/transaction, остальные conflict. Rework — новая ревизия, повторная отправка и независимое решение; старая история неизменяема. Локальная проекция статуса не является серверной властью. Approval не является автоматическим training authorization.

#### ST.R10.1. Acceptance protocol (MOCK first)

1. Создать независимые сессии Annotator A и Reviewer B в одном проекте; отдельно проверить Team Lead с/без разрешённого Reviewer capability и пользователя другого проекта.
2. A получает назначение, скачивает/импортирует исходник, размечает и фиксирует immutable submission S1 с exact hashes.
3. Authority принимает S1 технически. B получает только разрешённую точную ревизию и verified bytes, не читая private workspace A напрямую.
4. B выбирает claim, просматривает read-only аннотации/изображение, возвращает с непустым комментарием. Сохранить receipt, actor, decision, время и binding к S1.
5. A обновляет историю, видит комментарий и создаёт S2 как новую ревизию. Старые bytes, package и decision S1 неизменны.
6. B (или другой разрешённый независимый Reviewer) получает точную S2, повторно проверяет и утверждает. Повтор того же решения не создаёт дубликата; конкурирующее/устаревшее решение отклоняется согласно действующему контракту.
7. Approved Pool допускает только применимую текущую независимо утверждённую ревизию при выполнении policy gates; не включать superseded/rework/pending.
8. Повторить для видео: оригинал, exact PTS, выбранные кадры и соответствующие submissions. Не подменять кадр другим кадром того же видео.
9. Negative: revoked membership, expired/stale claim, self-review, wrong project/user, swapped canonical/annotation/package hash, missing object, stale taxonomy/lease, double decision, потерянный ответ и перезапуск.

MOCK выполняется существующими adapters/authority, без создания второго HTTP-сервера только для тестов. Для LIVE аналогичные BSR проходят через настоящий authenticated API и разрешённые storage endpoints с независимыми клиентскими workspaces. Нельзя считать прямой SQL/общий файловый доступ подтверждением реальной сетевой интеграции.

### ST.R11 — Complete Workspace Backup / Restore / Retention (P0)

После CAS Primary SQLite-only backup недостаточен. Согласованный snapshot под workspace lock/квалифицированным snapshot boundary: SQLite, все необходимые CAS objects, manifest references/size/SHA-256, schema/workspace identity, Outbox, provenance и исторические ревизии. Согласованность snapshot должна быть доказана; не копировать активные SQLite/WAL как независимые файлы без корректной процедуры.

Restore в новый каталог другой машины без исходных абсолютных путей и без доступа к исходному workspace. Независимо проверить manifest, DB integrity/FK, scope, ссылки и все необходимые объекты до допуска. Missing/tampered object блокирует restore. Не заявлять восстановление shared MOCK authority, если он не включён. Не путать rebuildable cache и authoritative content.

Retention: отчёт, verified scratch/quarantine по существующей политике; защищённые originals, historical revisions, discarded records, SARA lineage, outbox, backup references. Не внедрять автоматический GC материалов. Непривязанный объект не равнозначен безопасному кандидату на удаление. Права и правила cleanup требуют отдельного доказательства полного reference graph.

#### ST.R11.1. Backup consistency и восстановление

Согласованный backup — не копирование каталога в произвольный момент. Предлагаемая процедура: остановить writes/worker или использовать доказанный snapshot boundary; получить SQLite backup штатным API; получить полный reference inventory именно этой копии; защитить соответствующие immutable objects от cleanup; потоково скопировать unique objects и проверить каждый hash/size; сформировать manifest с schema version, scope, inventory, DB digest, object digests и размером; опубликовать backup как завершённый только после полного verify. Manifest format/encoding согласовать в ST.R2, не менять существующие wire schemas. Не включать секреты, токены или непроверяемые абсолютные пути; архив защищать согласно политике проекта.

Restore в новый каталог: проверить manifest и ограничения путей/размеров, извлечь безопасно, проверить SQLite schema/integrity/FK и все обязательные object references, проверить provenance/outbox/исторические записи, открыть workspace в offline режиме и сверить remote receipts при следующей авторизованной связи. Отсутствующий mandatory object — FAIL; missing rebuildable cache допускает rebuild. Не считать SHA manifest аутентификацией недоверенного backup; доверие к backup/expected digest определяется действующей процедурой. Не перезаписывать исходный каталог при ошибке restore. Backup на том же диске не является защитой от потери диска; независимый носитель/каталог — отдельная фактическая проверка.

Требовать negative tests: truncated backup, missing object, altered DB, wrong scope, wrong schema version, tampered manifest, duplicate/unsafe archive paths, disk full, отмена/сбой, старый v7 backup, восстановление на другой OS/root. Retention не удаляет бизнес-объекты, даже если материал скрыт, receipt отправлен или объект не виден в текущем списке. Истечение срока кеша не даёт права удалить authoritative source. Явный legal/privacy purge остаётся отдельным требованием и не реализуется в этом пакете.

### ST.R12 — Storage Admission & Legacy Retirement (P0)

Обязательные evidence: exact-SHA Desktop CI 3 OS, актуальная packaged сборка, physical native macOS и Windows (Linux native по целевой матрице), local photo/video E2E, MOCK photo/video intake, revision parity, actual active AI 4/4, SARA, upload/download, Outbox recovery, independent review, backup/restore, crash recovery, storage 1/10/25 GiB, 10 000 материалов, bounded RAM/disk, duplicate content, missing/corrupted object, cross-project isolation.

Benchmark BLOB baseline vs CAS candidate на одинаковых материалах, оборудовании и условиях: SQLite/WAL/CAS/общий disk size, import, p50/p95 opening, export, backup/restore, peak RAM. Учитывать временные файлы, retention и дедупликацию; не суммировать логический объём BLOB и физический размер БД как независимые данные. Не обещать performance improvement без измерений. Нагрузочный проход не заменяет бизнес или физическую приёмку.

После полной квалификации представить отдельный owner approval request на retirement legacy BLOB и controlled VACUUM (с проверкой capacity). Не выполнять автоматически.

### ST.R1–R12 — Medical compatibility traceability (R1.2)

| Инкремент | Дополнение к storage design / qualification |
|---|---|
| ST.R1 | Инвентаризация PNG-only assumptions, source/frame/canonical roles, native candidate consumers, privacy/cache/backup paths |
| ST.R2 | NPY/manifest design, byte/plane identity, calibration, storage scope, prepared reference contract и legacy fence; согласовать с MED.R2/TR.R1–R4 |
| ST.R3 | Bounded streaming; proof fixtures exact uint8/uint16/int16 values; отдельные decoded bytes, header, RAM, scratch limits |
| ST.R4 | Точный read/write/verify на трёх OS, endian/Unicode/path invariance; pinned NumPy target evidence |
| ST.R5 | All mandatory native object + manifest references before business commit; fault/cancel/hash swap negative cases |
| ST.R6 | Version fence для old readers, legacy PNG exact bytes; proof native workspace отдельно; не активировать medical migration автоматически |
| ST.R7 | Native grid / mask / quantitative value parity; display/AI transforms отделены; synthetic proof only до MED admission |
| ST.R8 | Prepared authority plane exact download и privacy boundary; no full study duplication; реальные server preparation/LIVE отдельно |
| ST.R9 | Versioned medical exchange design, no legacy NPY dispatch, privacy-safe immutable submission и receipt |
| ST.R10 | Exact plane/manifest/revision read-only review, no self-review; future medically qualified reviewer отдельно |
| ST.R11 | Backup/restore native object + manifest + references, privacy policy, missing external parent truthful semantics |
| ST.R12 | Legacy mandatory evidence + applicable synthetic medical compatibility proof; future real MED gate отдельно |

Сохранить 12 ST инкрементов. Не вводить параллельный медицинский storage subsystem. Точные MED applicability, independent evidence, runtime implementation и resource admission остаются по MED/TR/PQ.

## 6. Матрица бизнес-сценариев BSR

Все сценарии P0 в рамках соответствующего согласованного этапа. MOCK и LIVE evidence маркировать отдельно; для настоящего server download/upload/review нужен реальный API/storage, а не прямое чтение общего локального DB.

| ID | Сценарий |
|---|---|
| BSR.ST.01 | Импорт локального фото в CAS |
| BSR.ST.02 | Импорт локального видео в CAS |
| BSR.ST.03 | Team Lead назначает материал |
| BSR.ST.04 | Annotator получает фото с сервера |
| BSR.ST.05 | Annotator получает видео с сервера |
| BSR.ST.06 | Повторная загрузка без дублирования байтов |
| BSR.ST.07 | Offline Annotation |
| BSR.ST.08 | AI inference из CAS |
| BSR.ST.09 | Сохранение новой ревизии |
| BSR.ST.10 | Формирование immutable submission |
| BSR.ST.11 | Отправка пакета на сервер |
| BSR.ST.12 | Повторная отправка после обрыва |
| BSR.ST.13 | Получение receipt |
| BSR.ST.14 | Reviewer скачивает материал |
| BSR.ST.15 | Reviewer просматривает аннотации |
| BSR.ST.16 | Reviewer утверждает материал |
| BSR.ST.17 | Reviewer возвращает материал |
| BSR.ST.18 | Annotator исправляет замечания |
| BSR.ST.19 | Повторная отправка новой ревизии |
| BSR.ST.20 | Independent Final Approval |
| BSR.ST.21 | SARA с сохранением provenance |
| BSR.ST.22 | Допуск в Approved Pool |
| BSR.ST.23 | Перенос workspace |
| BSR.ST.24 | Полное резервное копирование |
| BSR.ST.25 | Полное восстановление |
| BSR.ST.26 | Восстановление после аварии |
| BSR.ST.27 | Повреждённый CAS Object |
| BSR.ST.28 | Изоляция проектов и пользователей |

Для каждого BSR определить предусловия, роли, GUI/business route, expected outcome, отрицательные проверки, точные hashes/IDs/revisions и фактическое evidence. Не использовать synthetic inference как actual AI PASS. Не переносить PASS между SHA.

### 6.1. Проверяемые результаты по группам BSR

| BSR | Acceptance oracle | Обязательный negative / recovery |
|---|---|---|
| 01–02 | exact original/canonical/frame bytes, PTS, одна полная metadata commit | disk full, bad hash, process exit в комплекте |
| 03–07 | правильный project/user/task, повторное использование только verified bytes, offline DRAFT | wrong scope, expired lease, revoked user, tampered download |
| 08–09 | actual AI по четырём движкам, pixel/geometry/revision parity | missing object, stale revision, cancel/error |
| 10–13 | immutable package, exact receipt, no duplicate on retry | network interruption, COMMIT_UNKNOWN, same key/different bytes |
| 14–20 | независимый reviewer exact S1/S2, read-only, комментарий и история | self-review, wrong project, stale/parallel decision, lost response |
| 21–22 | source-aware SARA lineage; current approved revision и split/policy gates | invalid parent/source, superseded/unreviewed revision |
| 23–26 | verified relocation/backup/restore/replay, одинаковые bytes и ссылки | missing/corrupt object, old schema, interrupted migration, no original workspace |
| 27–28 | fail closed и отсутствие доступа вне scope | symlink/junction/path traversal, same hash other project, wrong identity |

### 6.2. Evidence и fault-injection matrix

Для каждого BSR и отдельного negative case записать: case ID, requirement ID/ST.R, exact checkout SHA, dirty tree state, OS/version/FS, source fixture hash, actor/scope, operation/asset/revision/receipt identities (без чувствительных данных), expected outcome, actual outcome, PASS/FAIL/OPEN/N/A, artifact/test log и defect ID. N/A допускается только с обоснованием неприменимости; отсутствующий запуск — OPEN. Каждый P0 должен иметь positive и применимые negative/recovery evidence. Отдельно показать source GUI, packaged GUI, automated Qt/offscreen и physical UAT; не смешивать уровни.

Минимальные fault classes: process exit после durable intent, mid-stream, после flush, после rename, до/после SQL commit; ENOSPC/permission denied; corrupted existing object; повтор одного SHA; конкурентная запись/второй workspace process; missing element из multi-object комплекта; network failure до/после remote commit; stale context/lease/claim; scope violation; malformed package/backup. Не добавлять искусственные production hooks без необходимости — использовать действующие injection/test harness и disposable fixtures.

### 6.3. Medical storage compatibility acceptance supplement

Дополнительные design/proof cases M-ST.01–M-ST.12 трассируются к существующим BSR и MED/TR/PQ. Не заменяют 28 BSR, не входят в объявленный current medical runtime PASS. На ST.R1–R2 — design acceptance; после соответствующего approval — изолированные synthetic proof cases. Real DICOM/TIFF/SEG, privacy, clinical/domain quality, prepared server source и medical review требуют отдельных MED/LIVE evidence.

| ID | Связь | Expected / negative oracle |
|---|---|---|
| M-ST.01 | ST.R2/R3, TR.R2 | Exact uint8/uint16/int16 values и byte SHA после CAS roundtrip; reject malformed header/dtype/shape/trailing bytes |
| M-ST.02 | ST.R2/R7, TR.R3 | Native manifest binds source/selection/grid/quantitative semantics; swapped source/frame/calibration или rehashed inconsistent manifest → reject |
| M-ST.03 | ST.R7, PQ.02/03 | Display/AI settings не меняют native object, plane identity, mask/revision; no hidden RGB8 canonical |
| M-ST.04 | ST.R5/R8, BSR.ST.02/05 | Один разрешённый parent source, отдельные plane references; missing mandatory object/manifest → no partial commit |
| M-ST.05 | ST.R8, TR.R3 | External prepared plane verified authority lineage; отсутствующий local parent не выдаётся за replay; wrong authority/group → reject |
| M-ST.06 | ST.R7, TR.R5 | Exact native-grid RLE / source-aware ROI parity; missing calibration не выдаёт физические units; inaccessible ROI → BLOCKED |
| M-ST.07 | ST.R9, TR.R6 | Legacy PNG consumer rejects native encoding; proposed versioned reader only after approval; swapped plane/SEG reference → reject |
| M-ST.08 | ST.R8–R11, MED.R7/PQ.04 | Не допускать непроверенное/идентифицирующее содержимое в normal CAS/cache/outbox; synthetic privacy negatives; не заявлять полноценную deidentification по fixture |
| M-ST.09 | ST.R10, PQ.04/06 | Review exact native plane + manifest + revision; self-review/stale/wrong project denied; future medical reviewer qualification отдельно |
| M-ST.10 | ST.R10, PQ.05 | Patient/specimen/source group no-leakage по verified scope; missing required grouping → block, no hash-only grouping |
| M-ST.11 | ST.R6/R11, TR.R4/7 | Legacy unchanged и native object/manifest restore independent of old root; corrupted/missing object, wrong scope/encoding/version → fail closed |
| M-ST.12 | ST.R3/R4/R12, PQ.07 | Bounded bytes/pixels/RAM/disk, actual OS evidence; unadmitted heavy formats rejected, no volume duplication or 3D activation |

Не использовать реальные идентифицирующие медицинские данные для storage benchmark или CI. Не приписывать исходному NPY proof clinical correctness. Все cases OPEN до фактического evidence и соответствующего допуска.

### 6.4. Cross-scope end-to-end evidence

Обязательные маршруты используют реальные существующие business APIs и GUI, а не только прямое копирование объектов. BSR.ST.03–20 должны показать последовательность с distinct Annotator/Reviewer sessions, authority-owned storage и разными local roots. Для каждого полученного пакета сравнить source/canonical/annotation/package hashes с exact receipt и review binding; при rework сохранить S1 и S2 раздельно, комментарий и history. Reopen после перезапуска; повторное receipt/decision reconciliation; повторная загрузка не даёт чужих прав. Для видео evidence включает original SHA, frame identities и exact PTS. Для будущего medical M-ST те же принципы plus plane manifest/grid/quantitative metadata, privacy and domain review gates, но не требовать MED runtime для текущего raster/video admission.

## 7. GUI: существующий раздел Storage / Retention

Переиспользовать текущий раздел, не создавать новый модуль. Проектный интерфейс: фактические SQLite/WAL, CAS по типам материалов, cache, staging, Outbox, backup и свободное место; расположение workspace; проверка целостности; backup/restore; перенос workspace; storage report. Не выдавать оценочные показатели за измеренные. Сообщать конкретную причину блокировки и следующее действие. Долгие операции через существующий worker/progress/cancel. Кнопки и визуальный стандарт существующего Desktop сохранить. GUI-концепция не является новой реализацией и не расширяет Feature Freeze.

### 7.1. Operator-visible storage operations

В существующем Storage / Retention показать фактический mode (legacy / migration candidate / CAS primary согласно согласованному runtime marker), current workspace scope, verified health и измеренные размеры, не раскрывая секретные пути/данные в диагностике. Отдельно: physical DB/WAL, unique CAS object bytes, staging/cache/backup, logical media bytes, свободное место. Logical BLOB bytes не складывать повторно с DB size; shared objects считать физически один раз. На стадии миграции объяснять временное дублирование.

Не добавлять доступную кнопку cleanup authoritative objects. Verify, backup, restore, relocation используют существующие worker/cancel/progress; действия, требующие closed workspace, объясняют причину блокировки. При missing/corrupt content показывать конкретный материал/операцию, безопасный следующий шаг (verify/re-authorized download/restore), не загружать ложное preview и не разрешать approval/export. Cancel после possible commit ведёт к reconciliation, а не сообщению «отменено» без проверки. Retain current GUI standards и no hidden resize. Проверить через actual GUI normal/focus и роль Reviewer.

## 8. Acceptance Gate

- 100% обязательных объектов доступны и 100% SHA-256/size совпадают.
- 0 потерянных ревизий, источников и обязательных ссылок.
- 0 дублированных receipt при retry; 0 нарушений project/user isolation.
- 0 необъяснимых изменений canonical dimensions, геометрии, RLE и provenance.
- Полный restored workspace открывается независимо от исходной директории.
- Full MOCK Photo и Video Review Lifecycle проходят с независимым approve/rework.
- Existing mandatory tests не удалены/не ослаблены; GUI функциональность сохранена.
- Верифицированный backup до cutover, crash/recovery evidence и отчёт benchmark.
- Отдельное решение владельца о legacy BLOB retirement.

Целевой статус Desktop: LOCAL_CAS_PRIMARY_TECHNICALLY_QUALIFIED.

LIVE_CAS_RUSTFS_INTEGRATION_QUALIFIED — только после отдельной фактической интеграции с Data Factory; не выдаётся этим документом. Human pilot/production/clinical acceptance остаются отдельными gate.

### 8.1. Измеримые критерии и разделение допусков

| Метрика | Требование / способ проверки |
|---|---|
| Mandatory reference coverage | 100% ссылок, включая hidden/history, отдельно от unique objects |
| Byte parity | 100% обязательных точных SHA-256 и размеров до/после, независимый verifier |
| Geometry/PTS/revision parity | 0 расхождений на зафиксированном наборе |
| Duplicate content | Один verified physical object на одинаковый digest в одном scope при сохранении всех business references |
| Atomic business publication | 0 частично допущенных multi-object операций |
| Transfer/review consistency | 0 duplicate receipts/decisions, 0 cross-scope admissions, 0 silent changes |
| Recovery | 0 lost committed revisions при квалифицированных process-crash/restore сценариях; не обещать RPO=0 при физической потере диска |
| Heavy BLOB retirement | После G4/G5 ноль authoritative media/archives в legacy heavy BLOB; small structured exceptions перечислены и обоснованы |
| Resource budget | Потоковое копирование не масштабирует RAM линейно с полным размером видео/ZIP; измерить peak RSS, chunks, staging и disk high-water mark |
| Performance | BLOB vs CAS одинаковый fixture/OS/FS/hardware, cold/warm runs, counts/bytes, p50/p95; пороги latency/RAM/RTO согласовать после baseline в ST.R2, не придумывать PASS из отсутствующих измерений |

Нагрузочные профили 1/10/25 GiB означают суммарный объём, а не отдельный объект; соблюдаются действующие per-object/per-video лимиты. 10 000 материалов: отдельный read/ingest/reference inventory сценарий с явным числом unique vs duplicate, без скрытой замены фактических bytes фиктивными ссылками при заявлении storage throughput. Синтетические fixtures допустимы для fault/scale, но маркируются; реальное фото/видео и actual AI требуются отдельно.

Последовательность verdicts: DESIGN READY (ST.R1–R2 approved) → MIGRATION COPY QUALIFIED → CAS PRIMARY CANDIDATE QUALIFIED (pre-retirement, legacy copy защищена) → owner retirement approval → post-retirement exact-SHA evidence → LOCAL_CAS_PRIMARY_TECHNICALLY_QUALIFIED. LIVE gate отдельно, с согласованными OpenAPI/DTO и реальными authority/storage/permissions. Human pilot, commercial release, clinical use, auto-annotation не следуют из этих статусов.

### 8.2. Medical readiness — отдельные границы допуска

CAS design compatibility не равна medical ingestion или clinical qualification. Сначала ST.R1–R2 и current product gates; затем согласованные ST runtime remediation и synthetic native proof при выполнении соответствующих admission requirements. Сохранить MED.R1/TR.R0, MED.R2/TR.R1–R4, IA.06/07, TR.R5–R7, MED.R3–R10/R12 и applicable PQ.01–08. Не переносить isolated NPY exploratory PASS на новый SHA/OS или clinical use. LiteMedSAM ONNX FP32 остаётся единственным first-priority medical research candidate, не активируется, не является зависимостью Local CAS или manual medical 2D.

Storage admission для текущего raster/video продукта не требует реализации новых медицинских decoder/AI/clinical/3D. Future medical admission требует дополнительно native byte/value/geometry/manifest parity, privacy, exact SEG/frame association, independent scientific consumer, qualified domain review, patient/specimen grouping и explicit versioned contract. Любое несогласованное изменение medical schema/wire/dependency блокируется. Уровни: STORAGE_DESIGN_MEDICAL_COMPATIBILITY_CANDIDATE (проектный, не persisted enum) → отдельный owner/independent MED design admission → synthetic transition qualification → MED actual bounded 2D qualification. Все новые медицинские evidence OPEN/HOLD; никаких новых runtime статусов.

### 8.3. RQ.3 baseline protocol и numerical admission

Первый реальный baseline: `python -m scripts.qualify_storage_design --fixture --output storage-design-evidence.json` на clean exact checkout. Disposable Studio imports 32 synthetic 512×512 RGB photos, 16 unique inputs each repeated twice; закрытый SQLite backup измеряется read-only. Это initial photo BLOB measurement, не видео, не authority и не CAS throughput. `--db-copy` допустим только для явно разрешённой самостоятельной закрытой копии без WAL/SHM/journal; никогда не измерять live operator DB с immutable=1. Проверять unchanged bytes, integrity/FK, schema/page/freelist, role/table counts и logical bytes; не записывать пользовательские файлы/PHI/пути/DB в Git или CI. Отдельно получить authorized representative workspace/authority measurements либо явно обозначить их отсутствие и ограничения выборки.

Baseline follow-up: `--exchange-fixture` in existing qualification script measures separate disposable photo/video workspaces and authority DB snapshots through actual MOCK submission, Team Lead registration, review and dual-file delivery APIs. Require nonempty mandatory binary roles; no substitution by synthetic SQL inserts. TRAIN candidate, operator and scale measurements remain separate. RQ.F: photo/video, duplicate and unique workloads, staged/accepted package sizes, summary/manifest/candidate sizes, legacy backup, physical DB/WAL, total workspace bytes, peak RAM, I/O and timing. Record exact fixture IDs/hashes, input/object/reference counts, bytes, environment OS/FS/CPU/RAM/storage, Python/SQLite/dependency versions, repetitions and cold/warm protocol. Сравнение CAS выполняется на тех же наборах и условиях после реализации. Не использовать только highly compressible synthetic catalog как multi-GiB storage evidence. 1/10/25 GiB total и 10k materials отдельно; bounded per-role sizes and actual bytes. Для расчёта пикового диска учитывать одновременно старую БД/WAL, защищённую копию, unique CAS, staging/scratch, target DB, backup и compaction space, без двойного счёта. Preflight не является резервированием.

| Required metric | Admission rule |
|---|---|
| Integrity / scope / revision / receipt | Нулевые расхождения по §8.1, без послабления |
| Inventory semantic closure | Все обязательные roles/readers/writers классифицированы, no unresolved P0 consumer |
| Normal CAS-only writes | 0 новых authoritative heavy BLOB после G3, 0 legacy active heavy media/archive после G5 |
| Streaming resource behavior | Peak memory для raw file stream ограничена согласованным budget и не растёт пропорционально размеру всего объекта; отдельно decode/inference memory |
| Physical storage | DB, WAL, unique CAS, temp, backups отдельно; logical bytes not additive; dedup proof при identical digest within scope |
| Latency / throughput / RAM / RTO | Зафиксировать измеренный baseline, затем согласовать numerical budgets и regression thresholds до ST.R3; OPEN до фактических данных |
| Recovery / RPO | 0 lost committed revisions в tested process-crash/restore scope; физическая потеря носителя зависит от backup age, не promise RPO=0 |

Не придумывать target numbers и не переносить historical PASS. Отсутствующий benchmark → OPEN, а не N/A. RQ.3 считается закрытым только после проверяемого evidence и согласованного representative scope. CI synthetic fixture не заменяет операционную статистику.

## 9. Порядок исполнения и ближайший gate

| Инкремент | Deliverable | Приоритет |
|---|---|---|
| ST.R1.1 | Полная инвентаризация BLOB | P0 |
| ST.R1.2 | Storage Consumer Inventory | P0 |
| ST.R1.3 | Shared MOCK Authority Inventory | P0 |
| ST.R1.4 | Outbox / Review Inventory | P0 |
| ST.R2.1 | Минимальный CAS Object Contract | P0 |
| ST.R2.2 | SQLite Metadata Contract | P0 |
| ST.R2.3 | Cross-Platform Workspace Contract | P0 |
| ST.R2.4 | Migration & Rollback Design | P0 |
| ST.R2.5 | Architecture Approval | P0 |

Начать только с ST.R1–R2. Представить инвентаризацию, переиспользование компонентов, минимальный состав schema changes, risks, migration/rollback и acceptance matrix. После согласования — послойная реализация с проверкой каждого инкремента. Не начинать деструктивную миграцию, новые серверные сущности или LIVE activation на основании факта сохранения данного ТЗ.

### 9.1. Решения, обязательные перед реализацией

ST.R1–R2 должны представить на утверждение: полный consumer inventory; storage role/scope map; минимальную schema delta и schema-version compatibility; обязательные business commit sets; способ использования текущих publication/job journals; migration G0–G5 и актуальный rollback/recovery; backup format и restore contract; OS/FS support matrix; size/disk/RAM limits, benchmark protocol и измеримые thresholds; MOCK reviewer workspace boundary и LIVE DTO gap list. Отдельно указать, какие существующие компоненты переиспользуются и почему новое поле/таблица необходимы, если предложены.

Не фиксировать новые SQL tables, endpoint names, новый enum, permanent storage directory или новые Java entities до согласования. Existing BSR 28, ST.R1–R12, Feature Freeze и Assisted Only сохранены. R1.1 уточняет acceptance, sequencing и failure boundaries, а не расширяет функциональный объём.

### 9.2. R1.2 — дополнение к ST.R2 design approval

Представить единый storage design для legacy raster/video и future bounded native IMAGE_2D: mapping native manifest/encoding и exact object references; minimal schema/version compatibility и old-reader fence; privacy admission/storage classification; prepared parent reference и review binding; patient/specimen grouping traceability; budget и independent NPY oracle; legacy/native exchange dispatch; перечень M-ST cases, applicable MED/TR/PQ gates и deferred formats. Никакой новой physical schema, decoder, storage service, model или public wire version до соответствующего согласования. Не считать R1.2 автоматическим изменением утверждённого MED scope или lift Feature Freeze.

### 9.3. R1.3 — RQ-FINAL / implementation readiness decision

| Gate | Required deliverable | Текущий статус при R1.3 |
|---|---|---|
| RQ.F1 | Exact-SHA scan artifact, no scan failures, runtime/test/SQL inventory scope | OPEN — workflow registered, result not obtained |
| RQ.F2 | Semantic closure per consumer, independent review, full role/authority/reference inventory | PARTIAL |
| RQ.F3 | Actual BLOB baseline and representative measurement plan/results, resource thresholds proposal | OPEN |
| RQ.F4 | Minimal physical schema proposal, legacy role semantics, scope, version fence, constraints, exception register | CANDIDATE |
| RQ.F5 | Accessor, complete object set, publication/commit/reconciliation/lock design | CANDIDATE |
| RQ.F6 | Native plane storage compatibility with MED/TR gates; no active new runtime | CANDIDATE |
| RQ.F7 | G0–G5 migration, independent backup/restore, rollback, authority domains, OS/FS matrix and acceptance approval | OPEN |

Owner approval оформляет согласованный ST.R2 design на exact SHA, independent review, unresolved decisions/deferrals, measurable limits, candidate schema and migration/backup/restore protocol. Все in-scope P0 design blockers закрыты до ST.R3. Не использовать эту редакцию, регистрацию workflow или положительный isolated script результат как автоматический freeze. Допустимые deferrals (LIVE, future native medical decoders, heavy sources/3D, clinical/human admission) явно разделены; не переносить их в текущий storage runtime gate и не выдавать за PASS.

После ST.R2 approval: ST.R3 existing ContentStore streaming + targeted tests → ST.R4 three-OS qualification → ST.R5 business commit/recovery → ST.R6 isolated non-destructive migration candidate → ST.R7–R11 consumers, exchange/review/restore → ST.R12 pre-retirement evidence → отдельное owner G4 approval → actual G5 post-retirement qualification. Итерационная разработка допускает scoped tests на disposable workspace, но не operational cutover до соответствующего gate. Stop на mismatch SHA, integrity/scope/authority/privacy violation, unsupported schema, missing evidence, unresolved P0 regression. Не создавать новые задачи/документы вместо исполнения уже согласованного stage; этот файл — основной source of requirements, supporting artifacts фиксируют результаты.

R1.3 сохраняет 12 ST increments, 28 BSR, 12 M-ST supplementary design/proof cases, все обязательные historical business and medical restrictions. Документ фиксирует согласованное направление для дальнейшей проработки, не подтверждает runtime implementation, результаты тестирования, допуск миграции или release.
