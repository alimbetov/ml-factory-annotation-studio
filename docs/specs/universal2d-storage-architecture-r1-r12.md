# MLF-AS-GAZ-STORAGE-ARCHITECTURE-R1–R12

## SQLite Metadata + Local CAS — Cross-Platform Storage & Server Review Integration

- Product: Annotation Studio Universal2D
- Repository: alimbetov/ml-factory-annotation-studio
- Sole branch: main
- Date: 2026-12-16
- Specification revision: R1.1
- Inspected runtime baseline: a5fd747c9157c59b61c143ce397aa7f014e05cc5
- Previous specification: R1.0 / bdfa29af004d507ec86873f3815db356d2cc7c81
- Status: SPECIFICATION BASELINE / DESIGN QUALIFICATION REQUIRED / IMPLEMENTATION NOT ADMITTED
- Desktop: Python / PySide6 / SQLite / Local CAS
- Target Data Factory: Java 21 / Spring Boot / PostgreSQL / RustFS (S3-compatible)

## 1. Цель и область

Отделить хранение крупных бинарных объектов от транзакционных метаданных. Перевести существующее Local CAS из вспомогательного зеркала в основное хранилище бинарных объектов (CAS Primary). Сохранить автономную работу Desktop на Windows, macOS и Linux, точные байты источников, аннотации, исторические ревизии, классификаторы mlH915, CV2D, SARA, QC, Outbox и независимое ревью.

Полный бизнес-сценарий: Team Lead регистрирует и назначает материал; Annotator получает точную версию, размечает, сохраняет и отправляет; authority выполняет техническую приёмку; независимый Reviewer (в том числе Team Lead при наличии соответствующего полномочия) скачивает точную отправленную ревизию, проверяет и утверждает либо возвращает на доработку; Annotator исправляет замечания новой ревизией; после независимого утверждения материал может быть включён в Approved Pool согласно действующим ограничениям.

Сначала квалифицировать существующий MOCK, затем отдельно согласовать и проверить реальную LIVE-интеграцию с Data Factory. MOCK не является серверной авторизацией или доказательством LIVE. Реализация Java-сервера, новые модели AI, temporal tracking, медицинский runtime и новый six-profile physical dataset export не входят в этот пакет.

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

### 2.1. Уточнения R1.1 по фактической реализации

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

## 4. Кроссплатформенный контракт

Использовать действующее определение workspace и QStandardPaths. Возможные стандартные корни: Windows — %LOCALAPPDATA%/MLFactoryStudio, macOS — ~/Library/Application Support/MLFactoryStudio, Linux — XDG_DATA_HOME или ~/.local/share/MLFactoryStudio. Эти примеры не являются предписанием сменить действующие пути. Пользователь может выбрать отдельный SSD; перенос данных — контролируемая операция с верификацией, не автоматическое перемещение.

Предпочтительные локальные файловые системы: NTFS, APFS, поддерживаемые локальные Linux FS. Не обещать сетевые FS, внешние носители или конкретную durability-гарантию без отдельной проверки. Atomic publication выполняется на том же томе; межтомовый перенос требует отдельного staging/copy/verify. Поддерживать Unicode, кириллицу, пробелы, длинные пути, чувствительность к регистру, блокировки Windows, symlink/junction/reparse-point protection, read-only, disk full, отключение внешнего диска. Не ослаблять существующую проверку файловых дескрипторов Windows.

## 5. Инкременты реализации

### ST.R1 — Binary Dependency Inventory (P0)

Полный реестр бинарных полей и потребителей, включая assets source/canonical, video_sources, video_frames, semantic_outbox, mock_submissions, shared MOCK authority, dataset versions/dual-file delivery, project_taxonomy_snapshots, managed backups, discarded_assets/discarded_derivatives, исторические ревизии.

Найти все SELECT/INSERT/UPDATE, length(blob), zeroblob, blobopen и прямые обращения к bytes, включая тесты и вспомогательные скрипты. Проверить import, preparation, augmentation, segmentation, QC, deduplication, export, review, retention, restore, signed transfer. Для каждого потребителя: путь, метод, тип объекта, read/write path, авторитетность, хеш/размер, область доступа, срок жизни и план миграции. Не ограничиваться get_image().

Deliverable: Storage Consumer Inventory, полный список зависимостей и карта рисков. Никакого runtime изменения на этом этапе.

### ST.R2 — Local CAS Primary Contract (P0)

Использовать существующий ContentStore. Объекты неизменяемы; ключ — полный SHA-256 точных байтов. Минимальный логический дескриптор: sha256, size_bytes, media_type, storage key только если не выводится из sha, время публикации только если требуется журналом. Переиспользовать существующие поля, не дублировать метаданные.

Определить для каждого вида объекта его владельца, scope, authoritative reference, правила чтения/записи, retention и проверку права доступа. Один физический объект может соответствовать нескольким разрешённым бизнес-сущностям; одинаковый хеш не объединяет задания, права или ревизии. Определить минимальную версионированную SQLite schema delta, migration/rollback и cross-platform contract. Решение о новых таблицах/колонках — отдельный design gate.

Deliverable: согласованный CAS Primary Design + Metadata Contract. ST.R3–R12 не начинать до утверждения ST.R1–R2.

### ST.R3 — Streaming Content Storage (P0)

Расширить существующий ContentStore потоковыми операциями записи, проверки, чтения/копирования; SHA-256 и size check без загрузки всего большого объекта в RAM; отмена, progress фактических байтов, ограничение ресурсов, переиспользование проверенного идентичного объекта, отказ при повреждении. Не заменять повреждённый объект незаметно.

Сохранить действующие лимиты до отдельной квалификации: на baseline MAX_OBJECT_BYTES=256 МиБ, MAX_SOURCE_BYTES видео=256 МиБ, MAX_OUTPUT_BYTES извлечения=512 МиБ. Потоковая запись сама по себе не разрешает увеличение лимитов. Для разных типов объектов сначала установить действующие бюджетные ограничения; inference может материализовать ограниченное изображение в RAM, а видео, архивы и backup должны обрабатываться потоково.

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

## 7. GUI: существующий раздел Storage / Retention

Переиспользовать текущий раздел, не создавать новый модуль. Проектный интерфейс: фактические SQLite/WAL, CAS по типам материалов, cache, staging, Outbox, backup и свободное место; расположение workspace; проверка целостности; backup/restore; перенос workspace; storage report. Не выдавать оценочные показатели за измеренные. Сообщать конкретную причину блокировки и следующее действие. Долгие операции через существующий worker/progress/cancel. Кнопки и визуальный стандарт существующего Desktop сохранить. GUI-концепция не является новой реализацией и не расширяет Feature Freeze.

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

Документ фиксирует согласованное направление для дальнейшей проработки, не подтверждает runtime implementation, результаты тестирования, допуск миграции или release.
