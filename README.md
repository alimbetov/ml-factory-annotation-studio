# ML Factory Annotation Studio

Настольное приложение на **Python + PySide6** для подготовки разметки изображений. Браузер, React, Node.js и сервер для локальной работы не нужны.

Текущий **локальный Mock pilot** включает PNG/JPEG, интервальное извлечение кадров из локального видео, подготовку изображения с CropMaster, ручной Polygon/Mask editor, append-only категории, опциональный SAM 2.1 Tiny/Small CPU, локальные ревизии, 13 операций аугментации и COCO export. Статус фактической квалификации см. в Actions; это не полный P0 релиз.

## Рекомендуемый ONNX Standalone Pilot

Текущий приоритет — автономный Desktop без PyTorch. Используйте Python 3.12,
отдельное окружение и проверенные локальные model packs. FFmpeg/FFprobe нужны
для видео и устанавливаются отдельно. LIVE не открыт.

```bash
python3.12 scripts/desktop_pilot.py --setup --onnx --efficient
python3.12 scripts/desktop_pilot.py --launch --onnx --client-workspace ~/MLF_ONNX_Pilot
```

Windows: заменить python3.12 на py -3.12. Для SAM Tiny/Small импортировать
локальные проверенные ONNX pack directories через AI inspector, либо указать
--onnx-pack-root при setup. Без моделей доступна ручная разметка и GrabCut
при установленном OpenCV. Нативные ZIP из Actions — unsigned engineering
artifacts, без весов и FFmpeg. См. [актуальный runbook](docs/runbooks/desktop-pilot.md).
Полная приёмка, physical UAT и security gates остаются отдельными.

## Запуск из исходного кода

Нужен Python 3.11 или 3.12, доступ в интернет для первоначальной установки и графическая среда рабочего стола. Для закреплённого Qt 6.12 требуется macOS 14.4 или новее. Следующие команды запускаются в корне репозитория. Автотесты Qt запускаются без экрана; полноценные интерактивные испытания и установщики для macOS и Windows пока отдельно не квалифицированы.

### macOS / Linux

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r backend/requirements.txt
python -m desktop.client_shell
```

В минимальной системе Ubuntu до запуска могут понадобиться системные библиотеки Qt: `sudo apt-get install libegl1 libgl1 libxkbcommon0 libfontconfig1`.

### Windows PowerShell

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r backend/requirements.txt
python -m desktop.client_shell
```

Если политика PowerShell не разрешает активацию виртуальной среды, команды можно выполнить без неё:

```powershell
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
.\.venv\Scripts\python.exe -m desktop.client_shell
```

По умолчанию запускается Client Shell: вход MOCK и настройки подключения. Данные клиента хранятся в `~/MLF_Client_Mock_R1` (переопределение: `MLF_CLIENT_WORKSPACE`). Для диагностики старого редактора используйте `python -m desktop.app` или `scripts/desktop_pilot.py --launch --legacy-editor`; его отдельная папка задаётся `MLF_WORKSPACE`. В ней содержатся изображения, локальная база и история ревизий; она не удаляется при удалении исходного кода. Второе окно не открывает ту же рабочую папку одновременно.

## Пробный сценарий legacy editor (отдельный диагностический режим)

Для следующих шагов запустите `python -m desktop.app`. Для основного Client Shell используйте сценарий ниже в разделе Client Shell.

1. Откройте демо или импортируйте изображение. Левыми щелчками поставьте не менее трёх вершин и нажмите «Завершить полигон»; повторите для другого объекта.
2. Сохраните черновик и нажмите «Подтвердить локально». Это **Mock**, а не решение независимого reviewer или сервера.
3. Выберите отражение или поворот и создайте вариант. Оригинал и его ревизии остаются неизменными. Проверьте и подтвердите производный вариант.
4. Экспортируйте архив COCO или имитируйте отправку. В архив входят только локально подтверждённые изображения; черновики исключаются с предупреждением. Все изображения помечаются `TRAIN`: это тестовый набор подготовки, не оценка модели.

Если растрирование наклонного полигона библиотекой COCO после преобразования меняет граничные пиксели, приложение хранит преобразованный контур и экспортирует точную маску COCO RLE с `iscrowd=0`. Это проверено с `pycocotools`; другие потребители, включая CVAT, ещё не квалифицированы. Контур и маску пока нельзя редактировать по вершинам: удалите объект и создайте новый, если требуется другая форма.

## Границы реализации

Это source-based pilot, не подписанный DMG/MSI. LIVE, полноценный Video Studio, полная поддержка форматов, независимый review, split train/val/test, окончательный CAS cutover и полный PRE-01–18 остаются открытыми. Подготовка разрешена только до первой ревизии; preview и часть операций Canvas синхронны. 13 аугментаций доступны по отдельности, общий batch пока для 5 ортогональных операций. DICOM и клиническая валидация не входят в pilot. Не используйте конфиденциальные данные в публичном CI. Лицензии и SBOM должны быть проверены перед распространением сборок.

## Проверка разработчиком

```bash
python -m pip install -r backend/requirements-dev.txt
QT_QPA_PLATFORM=offscreen python -m pytest -q tests/contracts tests/simulations tests/desktop
```

На Windows переменную окружения можно задать командой `$env:QT_QPA_PLATFORM="offscreen"` перед `python -m pytest ...`.

- [ТЗ v1.6 — актуальная проектная редакция](docs/specs/annotation-studio-v1.6.md)
- [LIVE exchange contract v1.6](docs/contracts/live-exchange-contract-v1.6.md)
- [ТЗ v1.5 — историческая редакция](docs/specs/annotation-studio-v1.5.md)
- [Контракт геометрии аугментаций](docs/contracts/augmentation-geometry-contract-v1.5.md)
- [Контракт пакета и контроль целостности](docs/contracts/package-semantic-contract-v2.md)
- [Сквозная симуляция процесса](docs/simulations/process-simulation-v1.4.md)

### Надёжность workspace (R1.1)

Повтор Mock submission неизменённого снимка через UI возвращает тот же receipt. Повторный импорт идентичных исходных байтов наследует группу (полная политика split ещё не реализована). Экспорт и резервная копия не могут записываться внутри служебного workspace. Кнопка резервного копирования сохраняет согласованный SQLite snapshot, включая BLOB и подтверждённые транзакции WAL; несохранённые изменения Canvas в него не входят. Для ручного восстановления при закрытом приложении используйте новую пустую папку, скопируйте backup как studio.sqlite3 и запустите с MLF_WORKSPACE, указывающим на эту папку. Не заменяйте активную базу. Автоматическое recovery и power-loss qualification ещё впереди.

### Редактор R1.4–R1.5 (частичный срез)

Колесо мыши масштабирует Canvas относительно курсора (до 16× от fit), средняя кнопка перемещает изображение, кнопка «По размеру окна» сбрасывает вид. Отмена/повтор до 50 операций добавления/удаления объектов действует в текущем несохранённом сеансе. Сохранение и смена изображения сбрасывают историю. Режим «Маска выбранного объекта» отображает пиксели COCO (в том числе RLE), «Контуры + выбранная маска» сочетает её с контурами. Маска выделяется для одного выбранного объекта, не для всех сразу. Редактирование вершин, bbox, кисть маски, holes/multipart, фоновые задачи и полный R1.5 ещё не реализованы.

### R1.2: фоновые операции

Импорт, экспорт, аугментация, Mock submission и backup выполняются одним Qt worker-потоком; рабочая область заблокирована на время задания, закрытие окна не прерывает запись. Индикатор неопределённого прогресса и сообщения фаз не обещают процент завершения. Импорт/экспорт можно отменить до границы публикации; декодирование/сжатие не прерываются посередине. Аугментация, отправка и backup пока не отменяются после старта. Ошибка возвращает управление UI, повтор запускается вручную. Это не durable job scheduler и не process-isolation; сохранение/подтверждение, загрузка Canvas и preview маски пока синхронные.

### R1.4B–D / R1.5D: геометрические инструменты

Выберите объект в списке. В режиме перемещения щёлкните по вершине, затем по её новой позиции; вставка — щелчок рядом с ребром, удаление — щелчок по вершине. Проверка геометрии происходит до изменения; Undo/Redo сохраняет предыдущие состояния. RLE-объекты защищены от изменения контуров до появления отдельного mask editor. Прямоугольник строится по двум противоположным углам и сохраняется как четырёхвершинный полигон (не отдельный bbox-only тип). Режим различий показывает только XOR фактической маски и растеризации контура: красный — только полигон, голубой — только RLE. Пока это selected-instance view, без квалификации CVAT и независимого визуального теста на физическом дисплее.

### R1.3: журнал и версия workspace

SQLite user_version=1 вводит таблицу desktop_jobs без удаления прежних данных. При новом запуске оставшиеся RUNNING помечаются INTERRUPTED_UNVERIFIED; приложение сообщает о необходимости проверить результат перед повтором, автоматического replay нет. Статус не доказывает, была ли публикация до падения. ContentStore — отдельно тестируемый SHA-256 файловый примитив с проверкой чтения и атомарной публикацией. Он ещё не заменяет активное BLOB-хранилище: миграция файлов, ссылки в БД, backup нового формата, garbage collection и crash/power-loss tests остаются открытыми.

### R1.5 — canonical raster masks

A MASK instance uses geometryType=MASK plus binary COCO RLE, no required polygon. Existing polygon/RLE fallback objects remain supported. Select an object and use brush/eraser (one click = one undoable disk, radius in canonical pixels). Painting explicitly converts the selected geometry to raster authority; an empty instance is rejected. Pure raster masks may contain holes and disconnected components. Only the selected raster instance is previewed; this is not yet a full continuous brush or multi-mask overlay. Diff is meaningful only for polygon-backed objects. SAM is not integrated yet; mask_from_array is the common ingestion contract. New schema and CVAT consumer qualification remain open.

### SAM 2.1 CPU adapter (R3.0)

Optional official Meta runtime, not imported by the manual editor. Models Tiny/Small use the same adapter and pinned checkpoint hashes; explicit setup downloads only via scripts.download_sam_weights. CPU-only inference, no CUDA, no automatic network calls during inference. A Proposal binds the binary mask to canonical image SHA, dimensions and revision; accept_proposal creates a draft only after transactional validation. No SAM buttons in GUI yet. Install and qualification instructions in docs/audits/sam-cpu-r3.md (next increment). Actual inference evidence is separate from synthetic contract tests.

### R1.5B.2/C.2: непрерывная кисть и общий overlay

Удерживайте левую кнопку и проведите кистью или ластиком. Между событиями мыши восстанавливается непрерывная цепочка дисков в canonical pixels; один stroke = одна операция Undo. Esc отменяет незавершённый stroke. Режим «Все маски» рисует растровые маски всех объектов, включая polygon-derived COCO masks, с прозрачностью по классу. Для ограничения памяти установлен предварительный лимит 12 Мп и 120 млн instance-pixels; при превышении используйте отдельную выбранную маску. Это пока синхронный preview, не tiled background rendering. Геометрия сохраняется только при завершении stroke.

### R1.3A.2–D: безопасная публикация файловых копий

Кнопка «Проверить / восстановить копии объектов» создаёт SHA-256 адресуемые копии raw/canonical BLOB в workspace/objects, по одному объекту. SQLite user_version=2 добавляет content_publications с INTENT → WRITTEN → PUBLISHED → COMMITTED. Повтор команды после прерывания проверяет и допубликовывает копии. Существующий повреждённый объект не перезаписывается автоматически; сохранённый BLOB остаётся доступным для отдельного контролируемого восстановления. get_image проверяет опубликованную копию, если она существует. SQLite backup остаётся самодостаточным. Эта обратимая mirror-миграция ещё не освобождает BLOB, не переносит ZIP archives и не реализует автоматический GC/очистку orphan temp после hard crash. Не удаляйте BLOB вручную. Fault injection проверяет границы вызовов, но не эквивалентен физической потере питания.

### Image Preparation (legacy-inspired)

Before the first annotation revision, choose «Подготовить изображение». Enter rotation, crop coordinates/preset 256/512/1024, enhancement and optional contain/letterbox output; preview must be regenerated after every change. Commit creates an independent canonical child with immutable recipe metadata and inherited group, without modifying source. Preview rendering is synchronous and crop is numeric, not yet a draggable rectangle. SQLite v3 stores recipes; COCO provenance includes recipe. The 18 PRE operations and profile registry are not yet complete.

### Native SAM panel

Install optional CPU runtime and verified checkpoints as documented in docs/audits/sam-cpu-r3.md; set MLF_MODELS to their folder (default ~/MLF_Models). Choose Tiny or Small, select SAM +/− points or two box corners in Canvas, then request/refine a proposal. Blue overlay is not persisted. Accept creates DRAFT only; reset discards it. Save manual changes before prediction. A spawned local subprocess holds the model/embedding and is terminated on cancel/error/close; no network requests in inference. The UI test uses a synthetic proposal; real subprocess and physical desktop qualification still required.

Batch augmentation: all five existing orthogonal operations run in one transaction, with cancellation checkpoints before final commit. Every child remains DRAFT and inherits the source group. XY toggles vertex coordinates in vertex editing modes. Dynamic taxonomy and legacy JSON import remain open.

## Desktop Pilot — запуск и установка

См. [инструкцию пилота](docs/runbooks/desktop-pilot.md). Скрипт `scripts/desktop_pilot.py` подготавливает отдельное venv из Python 3.12, при явном флаге `--sam` устанавливает CPU runtime и оба проверяемых checkpoint. Скрипт `--launch` запускает существующее venv без установки и без сети. SQLite v6 поддерживает append-only taxonomy, parameterized augmentation recipes и источники видео с кадрами. В CropMaster используйте мышь, обновляйте rotated view после смены угла; затем Preview и Commit. Дополнительные операции AUG вводятся через JSON-параметры, ещё не полноценные формы. Не заменяйте production workspace этим пилотом.


### Локальное видео — первый срез

Установите **FFmpeg и ffprobe одной версии** и убедитесь, что обе команды доступны в `PATH`. На macOS с Homebrew: `brew install ffmpeg`; на Ubuntu: `sudo apt-get install ffmpeg`. При распространении приложение не содержит эти утилиты. Лицензирование конкретной сборки FFmpeg должно быть проверено отдельно.

Кнопка «Импортировать видео» выбирает первый видеопоток, запрашивает интервал в секундах и в фоне импортирует кадры. Поддерживаемые варианты: MP4/MOV с H.264 и AVI с MJPEG; другие кодеки явно отклоняются. В текущем пилоте: исходник до 256 МиБ, до 10 минут, кадр до 12 Мп, не более 18 000 декодированных и 300 выбранных кадров, квадратные пиксели, интервал 1–600 секунд. Некорректные, пропущенные или несогласованные PTS блокируют импорт. Ограничения и сообщение об ошибке видны пользователю.

Исходные байты видео, кадры и их происхождение сохраняются в SQLite workspace и входят в его backup. Кадры одного исходника и производные остаются в одной группе. Для каждого кадра сохраняются исходный PTS, time base, номер кадра и время; извлечение проверяет совпадение PTS между ffprobe и FFmpeg. При экспорте COCO provenance содержит ссылку на видео и проверенные временные метки. Разметка и аугментация работают с импортированным canonical-кадром.

Это ещё не полный Video Studio из v1.6: выбор другого потока, проигрывание и ручной выбор кадра, интервалы меньше секунды, расширенные кодеки, фоновые очереди с восстановлением после аварии и проверка оборудования пользователя остаются открыты. Автотесты с настоящим FFmpeg не заменяют проверку пользовательских видео и лицензии конкретной сборки.

## Client Shell R1A (default MOCK, specification v1.7)

```bash
python3.12 scripts/desktop_pilot.py --setup
python3.12 scripts/desktop_pilot.py --launch --client-shell
```

Windows: replace python3.12 with py -3.12. The client shell is the default launch; the legacy editor requires --legacy-editor. Client shell uses ~/MLF_Client_Mock_R1 (override MLF_CLIENT_WORKSPACE); --client-workspace controls this shell; --workspace requires --legacy-editor. Demo entry opens one synthetic project, incoming page imports one generated PNG fixture or local photo/video via the existing editor, outgoing page previews the approved legacy dataset and registers a real local MOCK receipt, history reads SQLite receipts. No real sign-in, server catalog, LIVE upload, independent reviewer, durable outbox or per-image submission v2 yet. See [ML Factory Annotation Studio — ТЗ v1.7](docs/specs/annotation-studio-v1.7.md), the implementation specification supplementing v1.6. The [earlier draft](docs/specs/desktop-client-shell-v1.7-draft.md) is retained for history. CI/physical UAT required.

### Client Foundation R1B.1 / R1B.2 / partial R1B.3

The client entry now chooses a synthetic annotator and one permitted project. Each user/project has a separate SQLite workspace under `MLF_CLIENT_WORKSPACE/scopes/<sha256>`; the prior unscoped R1A workspace is not migrated or deleted. The legacy editor's internal demo-project ID and legacy batch receipt are not real server IDs. Two synthetic image entries per project can be filtered by name/ID/task or media kind. Claim a task before downloading; lease claim/renew/release uses persisted revision CAS in the shared local mock authority DB. The image's source version, declared SHA/size and lease are checked before import. Source mapping and image import commit together; re-download of the same source version reopens the mapped image. Logout closes the scoped window; restart to choose another user/project. No passwords or network calls are involved.

Limitations: synthetic identity only, no real OIDC, no reviewer identity/context policy yet, no server video fixture, multi-selection, streaming resume, full UI pagination, raw registration, lease-gated submission or per-image v2 outbox. Local photo/video use the existing editor. Legacy batch export is TRAIN/MOCK, not an authoritative project dataset. Scope-specific storage does not imply local encryption. Existing R1A data remains in its original location. CI and physical Desktop UAT required.

### Project classification — semantic pilot (TAX-R2/R3 partial)

In the client shell, open **Классификатор**, download the current MOCK snapshot (or reopen the exact verified cache), then open **Рабочая область**, select an unannotated original/frame and choose **Привязать классификатор / изменить метки материала**. Select whole-material labels and confirm. The editor palette now comes from the pinned snapshot, not the legacy default classes. Select a class before drawing; to change an existing object select that object, choose the class and press **Применить выбранный класс к объекту**. Save and locally approve. QC checks the pinned taxonomy and the saved revision. In **Исходящие**, select the approved BOUND revision and choose the separate local semantic COCO export (ZIP with image, instances.json, metadata.json, exact taxonomy.json, QC preflight and checksums). This ZIP is a local preview, not ANNOTATION_SUBMISSION v2, not a server receipt and not an approved training dataset. It carries UNASSIGNED split. Legacy batch export refuses project-bound approved annotations instead of guessing class mappings.

SQLite migration v7 is additive. Existing legacy revisions are unchanged; no automatic class adoption. Bind before preparing or annotating; derivatives inherit taxonomy, instance classes survive augmentation, whole-material labels on derived assets are cleared pending explicit classification. Changing material labels after a saved annotation creates a new DRAFT revision; the historical revision retains its previous labels. Legacy donor JSON import remains preview-only. Current binding supports the authorised fixed MOCK snapshot and manual labels; typed attributes, material cardinality policies, taxonomy upgrade/rebinding, source-level automatic binding, final package v2/outbox, reviewer and LIVE remain open. Existing legacy editor remains usable; no claim of complete v1.7.1 acceptance. Exact-SHA CI and physical desktop qualification required.


## Current release scope — Desktop Exchange MVP v1.8
[Scope and release gates](docs/specs/annotation-studio-v1.8.md). Base per-image annotation submission does not require TRAIN/VAL/TEST assignment. Dataset Manager/export remain optional MOCK tools (P2). Four-origin MOCK is previously CI-qualified; LIVE is not enabled. Current work: authenticated transfer, raw registration, canonical/COCO upload, durable receipt reconciliation. Actual server OpenAPI/OIDC/storage contract required.


### Four-model local pilot setup
From the repository root: `python3.12 scripts/desktop_pilot.py --setup --sam --efficient` (Windows: `py -3.12`). Then `python3.12 scripts/desktop_pilot.py --launch --client-workspace ~/MLF_AI_Pilot`. Explicit setup requires internet; launch remains offline. Physical installation and user acceptance are not implied by launcher routing tests. See [pilot acceptance](docs/runbooks/desktop-pilot.md).
