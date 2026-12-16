# Техническое задание
## Professional Geometry Toolkit & mlH915 Integration

**ID:** MLF-AS-GAZ-UNIVERSAL2D-GEOMETRY-PORTFOLIO-R1–R7  
**Версия:** 1.2 / ML expert audit revision — проект для согласования · 16.12.2026  
**Область:** Annotation Studio, alimbetov/ml-factory-annotation-studio, main.  
**Базовый SHA:** 7b2d5dc5bc1e348999ef06a9b7dfe37b2c587047.

### 1. Цель и границы пакета
Расширить средства ручной разметки и контроля производной геометрии без дублирования ядра, классификатора, истории или системы хранения. Обеспечить единый жизненный цикл от выбора класса до проверенного экспорта. Разработка только после закрытия действующих P0 и явного согласования исключения из Feature Freeze.

| В пакете | За пределами пакета |
|---|---|
| R1: квалификация 13 существующих операций | Polyline / Keypoints (R8–R9): отдельный контракт |
| R2–R4: AABB, OBB, Semantic Map | Новые ML-модели, обучение и inference |
| R5–R7: Lasso, Ellipse/Circle, Manual OBB | Новый классификатор, LIVE admission, новые API без согласования |
| RQ: интеграция, регрессия, Actual Qt, UAT | Миграция исторических данных без отдельного решения |

### 2. Архитектурные инварианты
- Polygon и Mask/RLE остаются единственными каноническими геометриями. RLE имеет приоритет при двойном представлении. AABB, OBB и Semantic Map — вычисляемые представления, не источники истины.
- Использовать geometry.py, cv2d_geometry.py, Canvas и текущую историю. Общий жизненный цикл жеста: preview → validate → commit или cancel. Не создавать отдельные таблицы/сервисы для инструментов без доказанной необходимости.
- Любое изменение выполняется только в доступном черновике; Locked/Hidden и Approved защищены. Одна завершённая операция = одна запись Undo; отмена/ошибка не изменяют ревизию и историю.
- AI Assisted Only: предложение не является разметкой или одобрением; требуется явное принятие в черновик и существующий review gate.
- Не считать охватывающую или приблизительную фигуру точной сегментацией. Происхождение и пригодность геометрии должны сохраняться при повторном открытии, редактировании и аугментации. При отсутствии доказательства — запрет соответствующего экспорта, не угадывание.
- KISS, DRY, YAGNI, SOLID; никаких изменений соседних проектов. Перед каждым слоем — инвентаризация, проверка дублей, минимальный состав и согласование несовместимых изменений.

<!-- PAGE -->
## 3. Функциональные требования: существующее ядро и представления

| ID | Обязательное требование и критерий |
|---|---|
| R1.01 | Инвентаризировать 10 режимов и 3 действия: DRAW, BOX, MOVE, INSERT, DELETE, BRUSH, ERASER, AI_POS, AI_NEG, AI_BOX, Midpoints, AI Contour, Contrast Contour. Все 13 имеют трассировку UI → handler → test. |
| R1.02 | Проверить mouse events, Escape, Undo/Redo, блокировки, изоляцию объектов, Zoom/Pan, HiDPI, сохранение и повторное открытие. Результат исходной регрессии зафиксирован на SHA. |
| R2.01 | Расширить Rectangle: два угла и drag, 8 resize handles, перенос целиком, размеры и площадь в Inspector. Прямоугольник — Polygon из 4 вершин. |
| R2.02 | AABB overlay для любой валидной геометрии. Производный box только для чтения; не масштабировать исходную маску или произвольный Polygon. Повторное редактирование ручной фигуры разрешено лишь при доказанной форме и происхождении. |
| R2.03 | Проверить COCO XYWH, TorchVision XYXY, YOLO normalized CXCYWH по независимому oracle; не путать непрерывные вершины и занятые пиксели. |
| R3.01 | OBB overlay из oriented_box(), для Polygon и RLE. Четыре угла, размеры, площадь и угол оси; переключение AABB/OBB и совместный просмотр. |
| R3.02 | Детерминированность, ties, вырожденность, выход углов за границы; недопустимый OBB не экспортируется. Не считать угол оси направлением объекта. |
| R4.01 | Semantic Map из semantic_mask(): legend по code/title, прозрачность, IGNORE, подтверждённый Background, статистика пикселей, uint8/uint16. |
| R4.02 | Одноклассовые пересечения — union; разные классы — fail closed с диагностикой конфликтующей пары и переходом к объектам. Неразмеченное — IGNORE, пока нет подтверждения фона, связанного с ревизией. |
| R4.03 | Пересчёт после изменения геометрии/класса/ревизии; отмена устаревшего фонового вычисления. Overlay не изменяет данные или статус ревизии. |

### UI и рабочее пространство
Иконки без постоянных надписей, подсветка активного инструмента, tooltip и доступное имя, уникальные shortcuts (существующие сохранить), единый Inspector. Недоступные действия блокировать с причиной. Light/Dark, 1280×800, 1440×900, Retina/HiDPI. Не создавать вторую панель выбора инструмента.

<!-- PAGE -->
## 4. Функциональные требования: новые инструменты

| ID | Обязательное требование и критерий |
|---|---|
| R5.01 | Freehand/Lasso: захват траектории ЛКМ, preview, замыкание, отмена. Контроль минимальной площади, самопересечения и границ. |
| R5.02 | Детерминированное упрощение с согласованным допуском в координатах изображения; проверка отклонения и растрового различия. При превышении допуска — исходный контур, явный RLE-вариант или отказ. Не исправлять скрыто. |
| R5.03 | Polygon или RLE по явному выбору, валидный результат; один Undo. Zoom/Pan не меняет координаты. Ограничить память/число вершин существующими лимитами. |
| R6.01 | Ellipse/Circle: drag по области, Shift для окружности, центр, радиусы, preview и размеры. Нулевая/выходящая за границы фигура отклоняется. |
| R6.02 | До commit — параметрическое редактирование; после commit — стандартный Polygon/RLE editor. Не обещать точное восстановление параметров эллипса из растровой маски. |
| R6.03 | Адаптивная аппроксимация по согласованному допуску; детерминированный растр. При невозможности соблюсти допуск — предложить RLE или отказ. Профильная пригодность подтверждается отдельно. |
| R7.01 | Manual OBB: создать, перенести, resize по локальным осям, повернуть вокруг центра, угол в Inspector, Shift — согласованный шаг. |
| R7.02 | Preview и commit 4 вершин Polygon; проверить прямоугольность, площадь, допустимость координат. Для повторного параметрического редактирования проверять форму и происхождение; произвольный контур не изменять. |
| R7.03 | Независимая проверка углов, нормализации YOLO OBB и трансформаций. После аугментации не восстанавливать форму, если она уже не прямоугольная; применять существующий контракт. |

### Общие сценарии и отказоустойчивость
- Выбор класса до начала, preview без изменения ревизии, commit после проверки, Undo/Redo, Save/Reopen, повторное редактирование, классификация, Submit, Review, Approved, Dataset Recipe.
- Смена класса/материала/проекта во время жеста: завершение или отмена по существующему правилу; недопустим перенос незавершённого состояния между объектами.
- Некорректная геометрия, отсутствие класса, отключённый класс, ошибка хранения, отмена worker: понятная ошибка, атомарный rollback, сохранение предыдущего валидного состояния.

<!-- PAGE -->
## 5. Согласование с mlH915

Классификатор отвечает на вопрос «что размечается», инструмент — «как», Task Policy — «для чего допустим результат». Новые фигуры не являются новыми классами. Использовать действующую authority проекта и закреплённый snapshot; не вводить второй справочник или hardcoded список классов.

| ID | Обязательное требование |
|---|---|
| TAX.01 | Выбор только active=true, assignable=true и INSTANCE/BOTH для фигур; MATERIAL/BOTH для классификации материала. Глубина кода не определяет assignable. |
| TAX.02 | На UI показывать полный category_code + category_title из snapshot, включая ведущие нули. H9_333_V1 — активный целевой профиль; зарезервированные профили не активировать. |
| TAX.03 | Привязка к projectId, taxonomyId, profileCode, версии и SHA-256 snapshot. Смена taxonomy не переписывает историческую ревизию; миграция только явно. |
| TAX.04 | Существующие внутренние categoryId и legacy payload не менять; на новом согласованном wire использовать code/title. Не добавлять поля в строгий v1. |
| TAX.05 | Для назначаемых instance-классов нового mlH915 COCO ID = integer полного кода. Например, 002001003 → 2001003. Исторические mappings неизменны. |
| TAX.06 | Использовать текущий Training Class Compiler: rank по ASCII-сортировке полного кода выбранного набора; общий mapping TRAIN/VAL/TEST. YOLO/Detectron2 rank, TorchVision rank+1; semantic отдельный mapping с background/ignore. Не использовать COCO ID как индекс модели. |
| TAX.07 | Обязательные атрибуты и annotation guidelines из snapshot применяются одинаково для всех инструментов. Reclassify валидирует новый класс и атрибуты. |
| TAX.08 | Проверить изоляцию проектов, одинаковые коды в разных taxonomy, неизвестный код, неактивные/неназначаемые узлы, смену title, offline/reopen, SARA и review. |

### Политика инструментов (предлагаемое решение)
На первом этапе ограничения задаются существующей Task Policy проекта, без изменения mlH915. Если бизнесу необходимы ограничения по конкретному классу, согласовать отдельный versioned policy по category_code + pinned taxonomy, с проверкой на стороне authority; не изменять иерархию кодов. В отсутствие правил не допускать неподтверждённую геометрию к training. Наличие инструмента в UI не означает разрешение экспорта.

<!-- PAGE -->
## 6. Admission и правила качества

| Геометрия | Detection | Instance/Semantic | Oriented Detection |
|---|---|---|---|
| Polygon, точная RLE, Freehand | При проверке | При подтверждении границ | Производный OBB при проверке |
| AI proposal | Нет до ручного принятия и review | Нет до ручного принятия и review | Нет до ручного принятия и review |
| Rectangle / Ellipse / Manual OBB | При проверке | Только явное подтверждение точности границ | При проверке OBB и политики |
| Derived AABB / OBB / Map | Только по профильному контракту | Не заменяют авторитетную геометрию | Только по профильному контракту |

Требуется инвентаризация действующего Task Policy, provenance и revision evidence: где сохраняется различие между охватывающим боксом, приближением и точным контуром; где применяется admission. Если доказательство не сохраняется, нельзя включать экспорт затронутого профиля. Минимальное расширение контракта, если нужно, согласовать до кода. Отсутствие данных в legacy не считать автоматически подтверждением или отказом от ранее утверждённой политики: проверить исторический контракт, не менять старые пакеты.

### 7. Этапы пакетной реализации

Раздел 12 (ML Expert Audit) является обязательным сквозным дополнением с уточнёнными гейтами A0–D3. Контракт COCO.01–13 (раздел 11) является частью пакета: обязательные COCO.01–11 распределены по этапам A–D, COCO.12–13 — отдельный FUTURE backlog.

| Этап | Состав и выходной гейт | Приоритет |
|---|---|---|
| A — Foundation | R1 + TAX.01–08 inventory; baseline CI, карта handlers/consumers, согласованный admission и допуски. Закрыть текущие P0 до новых инструментов. | P0 |
| B — Derived Views | R2–R4: Rectangle enhancement, AABB, OBB, Semantic Map; independent oracles, Qt tests, read-only overlays. | P1 |
| C — New Tools | R5–R7: Lasso, Ellipse, OBB; общий gesture lifecycle, taxonomy binding, provenance и policy regression; поинкрементные тесты. | P1 |
| D — Final RQ | Consolidated regression, exact SHA, review/admission, SARA, CAS, dataset recipe, physical UAT. Решение о допуске владельцем. | P0 |

Один пакет, одна ветка main; небольшие логические коммиты с квалификацией каждого инкремента. Не начинать следующий зависимый этап при FAIL предыдущего. Не обходить required checks или legacy export guard; действующий запрет снимается только отдельным доказанным решением. Нет автоматического production/LIVE admission.

<!-- PAGE -->
## 8. Нефункциональные требования и тестовая матрица

| Метрика (предварительные цели) | Порог p95 |
|---|---:|
| Переключение инструмента | ≤ 50 мс |
| Canvas preview движения | ≤ 33 мс |
| Валидация 5000 вершин | ≤ 500 мс |
| AABB / OBB из Polygon | ≤ 20 / 100 мс |
| Semantic Map 1024² / 2048² | ≤ 500 / 2000 мс |

Пороговые значения согласовать на этапе A: CPU, RAM, ОС, число объектов, warm/cold, набор тестов, число измерений и raw results. Отдельно измерить человеческое время разметки и качество на реальных изображениях (парный baseline/new, одинаковые сценарии, независимый review); критерии согласовать до эксперимента. Точные обратимые растровые операции — 0 изменённых пикселей; arbitrary rotation — действующий контракт аугментации.

Матрица: 256, 384, 512, 640, 768, 1024, 2048; неквадратные и предельные размеры; пустые/вырожденные, holes, multipart, край изображения, пересечения классов, 5000 вершин. Геометрические unit tests + независимый oracle + actual mouse Qt tests + сохранение/reopen + негативные тесты + независимый consumer. Покрыть macOS, Windows, Ubuntu, отдельно physical UAT с масштабированием и реальным устройством ввода.

### 9. Финальные гейты GEO.RQ
| Gate | Требуемый результат |
|---|---|
| Toolkit | 13/13 существующих, 3/3 новых, Rectangle enhancement и 3/3 overlays PASS |
| Geometry | Canonical integrity, history, raster parity, independent OBB/Semantic oracles PASS |
| mlH915 | TAX.01–08 PASS, code/title, mapping, legacy compatibility, project isolation |
| COCO | COCO.01–11: 11/11 PASS, независимые профильные consumers, fidelity, round trip и historical compatibility; COCO.12–13 FUTURE |
| ML Quality | ML.G/F/P/Q/D: 18/18 groups PASS, separate toolkit and integrated profile gates, real-image quality, profile-specific evidence, leakage closure |
| Workflow | Review, SARA, storage/CAS, dataset recipe, profile admission PASS |
| Evidence | Actual Qt 3/3 OS, required CI exact SHA GREEN, physical UAT 3/3, отчёт human quality |
| Release | 0 открытых P0, 0 несогласованных изменений схемы/API; владелец утверждает допуск |

PASS только по фактическим результатам, с SHA, командами, конфигурацией, JUnit/артефактами, отчётом UAT и независимой проверкой. Все гейты в момент составления ТЗ — OPEN, не отчёт о реализации.

### 10. Основания и решения для согласования
На базовом SHA: desktop/app.py, backend/studio/geometry.py, backend/studio/cv2d_geometry.py, backend/studio/cv2d_dataset_recipe.py, docs/specs/mlH915.md, docs/contracts/project-taxonomy-mlh915-2.schema.json (design candidate). Открыты: допуски аппроксимации, профильный provenance, параметры benchmark, возможные ограничения инструментов по классу. ТЗ изменяет только документацию репозитория, не БД, исходный код или действующие контракты; R8–R9 — только отдельный backlog.

<!-- PAGE -->
## 11. COCO Compatibility & Geometry Fidelity Contract

COCO — основной формат обмена объектными аннотациями, а не формат хранения жестов редактора. В текущем пакете каноническая геометрия остаётся Polygon / Mask(RLE). Поддержка инструмента, выразимость результата в COCO, пригодность для ML-задачи и квалификация конкретного потребителя — четыре независимых условия. Ни одна строка этой матрицы не означает фактический PASS экспорта или training admission.

### 11.1. Матрица совместимости всех 18 инструментов

| Инструмент / операция | Контракт результата COCO | Ограничение / этап |
|---|---|---|
| Polygon | segmentation: polygon; bbox, area | R1; проверка растеризации |
| Rectangle | bbox XYWH; polygon только для подтверждённой сегментации | R1/R2; bounding-only не считать маской |
| Mask Brush | segmentation: RLE | R1; lossless pixel equality |
| Mask Eraser | segmentation: RLE | R1; holes, multipart, empty rejection |
| AI Positive | Принятая маска: RLE или проверенный Polygon | R1; prompt не ground truth |
| AI Negative | Принятая маска: RLE или проверенный Polygon | R1; prompt не ground truth |
| AI Box | Принятая маска: RLE или проверенный Polygon | R1; prompt box не ground truth |
| Move Vertex | Изменённый Polygon | R1; пересчёт bbox/area |
| Insert Vertex | Изменённый Polygon | R1; пересчёт bbox/area |
| Delete Vertex | Изменённый Polygon | R1; пересчёт bbox/area |
| Midpoints | Изменённый Polygon | R1; геометрическая и растровая эквивалентность при точной вставке |
| AI Contour | Подтверждённый Polygon / RLE по фактическому результату | R1; ручное принятие, review |
| Contrast Contour | Подтверждённый Polygon | R1; валидация новой границы |
| Ellipse / Circle | Polygon или RLE | R6; аппроксимация, потеря параметрической формы допустима по контракту |
| Freehand / Lasso | Polygon или RLE | R5; замыкание, контролируемое упрощение |
| Manual Oriented Box | Четыре угла во внутреннем Polygon; COCO bbox — AABB; segmentation только при подтверждённой семантике | R7; COCO не имеет нативного rotated bbox; YOLO OBB — отдельный профиль |
| Polyline | При согласованной толщине — RLE/Polygon области | FUTURE R8; центральная линия не имеет нативного COCO-представления |
| Keypoints | keypoints, num_keypoints; categories.keypoints и skeleton | FUTURE R9; отдельный COCO Keypoints контракт |

AABB Overlay, Derived OBB и Semantic Map — режимы просмотра, не самостоятельные инструменты создания ground truth. COCO Instances не является универсальным представлением семантической или panoptic карты; такие задачи используют собственные согласованные профили. Polyline/Keypoints не входят в R1–R7.

### 11.2. Обязательные требования

| ID | Требование и проверяемый результат | Этап / приоритет |
|---|---|---|
| COCO.01 | Polygon: корректные пары координат, замкнутый смысл области без обязательного дублирования первой вершины, валидность, bbox/area из согласованного растрового контракта. Независимый decode и сравнение с ожидаемой маской. | A/B/C · P0 |
| COCO.02 | RLE: size=[height,width], корректная counts, без потери пикселей при encode/decode/save/reopen; holes, multipart, край изображения, однопиксельный объект. Не заменять точный RLE приближённым полигоном. iscrowd отражает смысл crowd, а не способ кодирования. RLE+iscrowd=0 квалифицировать отдельно по каждому потребителю; при несовместимости блокировать профиль, не менять iscrowd. | A/C/D · P0 |
| COCO.03 | AABB: стандартный bbox=[x,y,width,height] в пикселях, положительные размеры, согласованные границы и площадь; независимый occupied-cell oracle для сегментации, отдельно проверяемый box-only контракт для detection. Не подменять bbox нормализованными YOLO-координатами или углом OBB. | B/D · P0 |
| COCO.04 | Ellipse/Circle: детерминированный Polygon/RLE; независимый эталон фигуры, максимальное отклонение границы и raster difference/IoU в согласованном допуске. Выход за допуск — явный RLE-вариант или отказ. Не заявлять lossless восстановление параметрического эллипса. | C · P0 |
| COCO.05 | Freehand/Lasso: исходная траектория → валидный замкнутый контур; контролируемое упрощение с проверкой отклонения, площади и растра. При нарушении допуска — исходная детализация в пределах лимитов, явный RLE-вариант или отказ. | C · P0 |
| COCO.06 | OBB: сохранить четыре вершины канонического ручного Polygon, доказать порядок углов, прямоугольность и нормализацию отдельного OBB-адаптера; COCO bbox остаётся AABB. COCO polygon может представить четыре угла только в допустимом сегментационном контексте. COCO bbox-only не сохраняет ориентацию. Не требовать восстановления угла из AABB или точного восстановления OBB из растеризованной маски. | B/C/D · P0 |
| COCO.07 | mlH915: для нового H9_333_V1 назначаемого INSTANCE/BOTH класса category_id — integer полного category_code, согласованный с categories[].id; точный title и ведущие нули сохраняются в закреплённом snapshot/metadata. Проверить уникальность ID внутри датасета и отсутствие dangling references. Legacy mapping неизменяем; training ranks не равны COCO ID. | A/D · P0 |
| COCO.08 | Geometry Intent & Task Admission: хранить и проверять назначение геометрии и provenance через существующий или предварительно согласованный минимальный контракт. Bbox-only и приблизительный контур не допускаются как точная segmentation; не подставлять искусственную маску или площадь объекта. Для detection-only применять отдельный согласованный bbox-контракт и проверять его потребителя. AI — только ручное принятие + exact-revision review. Не обходить legacy guard. | A/C/D · P0 |
| COCO.09 | Independent Consumer: actual pycocotools load, annToMask/decode, bbox/area checks и проверка связности IDs; отдельно фактический loader каждого заявленного экспортного профиля, включая RLE+iscrowd=0. Зафиксировать версии, fixtures, raw results и SHA. Успех JSON Schema или pycocotools не доказывает совместимость всех ML-loader'ов. | D · P0 |
| COCO.10 | Export/Import Round Trip: для поддерживаемого профиля export → независимый consumer → Studio import → повторная проверка геометрии и идентичности класса. RLE — ноль отличающихся пикселей; Polygon — согласованные координаты/растр; bbox — согласованная XYWH; IDs могут перенумеровываться только по явному mapping. Метаданные, отсутствующие в стандартном COCO, сохранять и проверять через действующий package/snapshot contract, не обещать их восстановление из bare COCO JSON. Неподдерживаемые типы отклонять явно. | D · P0 |
| COCO.11 | Historical Compatibility: существующие workspace, v1/legacy packages, category mapping и approved revisions неизменны; проверить исторические golden fixtures, отсутствие скрытой миграции и сохранение действующих ограничений импорта/экспорта. | A/D · P0 |
| COCO.12 | Keypoints: отдельное ТЗ на именованные точки, порядок, visibility 0/1/2, num_keypoints, skeleton, bbox/area, flip-семантику, привязку шаблона к pinned taxonomy и независимый consumer. Не подменять ключевые точки вершинами Polygon. | R9 · FUTURE |
| COCO.13 | Polyline: отдельный контракт на незамкнутую линию, центральную ось, длину, толщину, трансформации, экспорт и сохранение исходной геометрии. RLE области не эквивалентен исходной линии. | R8 · FUTURE |

### 11.3. Профили и границы применимости

| ML-задача | Представление | Правило допуска |
|---|---|---|
| Object Detection | COCO bbox / профиль YOLO Detection | Проверенная область/box, профильный loader |
| Instance Segmentation | COCO Polygon / RLE | Подтверждённая точная область; независимый mask oracle |
| Semantic Segmentation | Indexed mask / отдельно согласованный COCO Stuff adapter | Class mapping, background/IGNORE и конфликтная политика |
| Oriented Object Detection | YOLO OBB или иной отдельно согласованный формат | COCO Instances не имеет нативного rotated bbox |
| Image Classification | Classification manifest | MATERIAL/BOTH; не выводить ground truth из наличия фигуры |
| Anomaly Detection | Согласованный anomaly profile | Действующая Task Policy и проверка normal/anomaly semantics |
| Panoptic Segmentation | COCO Panoptic | Не входит в данный пакет; отдельный контракт |
| Pose / Landmark Detection | COCO Keypoints | FUTURE R9 |
| Line / Crack centerline | Polyline-specific format | FUTURE R8 |

Таблица описывает целевые представления, не расширяет автоматически перечень активных экспортных профилей. Не включать новые форматы, training/inference или LIVE без отдельного допуска. Использовать действующие профили Dataset Recipe и сохранять их ограничения.

### 11.4. Evidence и финальный COCO Gate

- На этапе A: инвентаризация geometry/export/import/task-policy consumers, поддерживаемых профилей, existing legacy guards, provenance, исторических fixtures; согласовать числовые допуски аппроксимации и профильный контракт bbox-only до реализации.
- На этапе B: независимые AABB/OBB и semantic oracles; derived views не изменяют canonical bytes, revision или admission.
- На этапе C: реальные Qt gestures новых инструментов и fidelity evidence по каждому типу; границы, отверстия, multipart, отмена, edit/reopen, аугментация, запрещённый экспорт приблизительных фигур. Профильные ограничения сохраняются при reclassify и SARA.
- На этапе D: exact-SHA evidence для COCO.01–COCO.11 (11/11 PASS), матрица всех 16 операций текущего пакета, независимые потребители, round trip для поддерживаемых профилей, negative admission и historical regression. COCO.12–13 остаются FUTURE, не являются PASS или обязательным допуском текущего пакета.

Приёмка блокируется при любом нарушении канонической геометрии, ошибке идентичности класса, несанкционированном профильном экспорте или неподтверждённой совместимости заявленного потребителя. Неподдерживаемый профиль остаётся заблокированным; нельзя заменять тест результата декларацией или скрытым обходом guard.

Нормативные внешние ориентиры: [COCO Data Format](https://cocodataset.org/#format-data), [COCO API / pycocotools](https://github.com/cocodataset/cocoapi). Локальные authority: действующая спецификация mlH915, geometry.py, cv2d_geometry.py, Task Policy, Dataset Recipe, package и review contracts. Внешняя поддержка формата не означает admission в Studio.

**Статус добавления (v1.1, сохранён в v1.2):** требования COCO.01–11 — OPEN; COCO.12–13 — FUTURE. Дополнение ТЗ не является отчётом о реализации. Feature Freeze, границы R1–R7 и действующие P0-блокеры сохраняются.

<!-- PAGE -->
## 12. ML Expert Audit & Acceptance Addendum (v1.2)

Audit baseline: 8c7f63561b50243c2820f77a49fcf3044d0480f0. Static source and contract review, not runtime test evidence. This section is normative for R1–R7 and takes precedence over less specific wording in sections 1–11. It does not authorize R8/R9, schema migrations, new training adapters, LIVE, or bypass of the current Feature Freeze.

### 12.1. Findings and disposition

| ID | Severity | Evidence / gap | Required disposition |
|---|---|---|---|
| ML.A01 | P0 | geometry.py validate_objects reconstructs a fixed object shape; cv2d_task_policy.py _revision requires canonical object equality; _facts OBJECT_PROFILES checks coverage but not per-object geometry intent. | Explicit intent bound to revision and policy; inventory all serializers before changing contract. |
| ML.A02 | P0 | R5/R6 approximation tolerance left undefined. | Quantitative conversion fidelity and independent fixtures; thresholds frozen before test. |
| ML.A03 | P0 | Human quality benchmark lacks sampling, reference truth, agreement, metrics, statistics. | Paired independent real-image protocol, class/size strata and reviewer adjudication. |
| ML.A04 | P0 | AI parity is not human-assisted quality or productivity. | Evaluate raw proposals and final reviewed geometry separately. |
| ML.A05 | P0 | Six current profiles exist in cv2d_task_policy.py; mock_dataset_export.py explicitly admits only MOCK_DATASET_SNAPSHOT_1, not CV2D recipe. | No six-profile export claim until guard remediation and actual profile-specific consumer proof. |
| ML.A06 | P0 | COCO RLE can encode holes/multipart; standard YOLO segmentation rows are polygon vertices, not lossless RLE. | Reject unrepresentable conversions or separately qualify loss-bounded adapter; never bridge components or fill holes silently. |
| ML.A07 | P0 | Tiny/thin/truncated/occluded objects and partial annotations lack explicit rules. | Guideline + edge-case fixtures + scoped completeness. |
| ML.A08 | P0 | semantic_mask rejects cross-class overlap and reports first conflicting pair; foreground-only is not whole-domain supervision. | Preserve IGNORE, authoritative coverage, conflict closure; never silently overwrite. |
| ML.A09 | P0 | Recipe allocate merges exact image/source hashes in ordinary split branch; near-duplicate candidates and group/lock consistency must be verified. All-TRAIN shortcut returns before trainAllowed/lock checks. | Prove guards at authoritative freeze boundary incl. all-TRAIN, anomaly fit restrictions, transitive source/duplicate isolation. |
| ML.A10 | P0 | Intent, quality and coverage can become stale after edit/reclassify/augmentation. | Exact-content binding and fail-closed invalidation, including alternate mutation paths. |
| ML.A11 | P0 | Same geometry implementation used as oracle can conceal systematic raster/angle errors. | Independent expected fixtures and alternate analytic/raster oracles. |
| ML.A12 | P0 | Candidate ready, reviewed, frozen, export-compatible and training eligible are distinct; recipe freeze is PREPARATION_ONLY, trainingEligible=false. | Separate release levels; no inferred eligibility or production readiness. |

Source anchors: backend/studio/geometry.py:75–160; cv2d_task_policy.py:17–26,127–290; cv2d_geometry.py:27–206; cv2d_dataset_recipe.py:75–155,202–230; mock_dataset_export.py:_write_archive. Revalidate against implementation SHA during Foundation; these are static findings, not a complete repository audit.

### 12.2. Geometry Intent and Quality Evidence

The source tool is provenance, not an automatic quality class. A rectangle may represent an exact rectangular object or only an enclosing box. A polygon may be inaccurate. A review decision must be scoped to explicit task and actual ground truth.

| Proposed semantic intent (conceptual, not approved wire fields) | Meaning | Default profile rule |
|---|---|---|
| REGION_CONTOUR | Claimed object region; exact boundary must be verified per guideline | Region tasks only after review, fidelity and coverage checks; boxes may be derived. |
| AXIS_ALIGNED_BOUND | Enclosing rectangle, not a mask | Detection only after profile-specific review; no segmentation export. |
| ORIENTED_BOUND | Enclosing rotated rectangle, not a mask | OBB/detection only after review; no segmentation export. |
| APPROXIMATE_REGION | Coarse or weak label | No supervised exact-mask or pixel-evaluation admission; other uses only by explicit qualified policy. |
| UNKNOWN | Unproven intent | New revisions fail closed for affected profiles; historical packages unchanged. |

ML.G01: bind evidence to project, pinned taxonomy/policy/guideline version and digest, image digest, exact revision content digest, object identity and actual geometry digest; separate intent, source tool, boundary/coverage decision, reviewer authority, and reason. Source tool alone cannot imply intent. Existing evidence registry preferred; no new table or field authorized until inventory of validators, revision hash, drafts, import/export, review, submission schemas, CAS, SARA and recovery. Strict legacy formats unchanged.

ML.G02: intent and review are atomic with geometry lifecycle. Edit, reclassify, deletion, import, brush, AI accept, transforms and derived asset creation invalidate affected evidence unless an existing approved exact-transform contract explicitly proves preservation. New revision requires applicable review; undo may restore draft geometry but must not resurrect approval by itself. Reopen must resolve exact revision and authority, not mutable latest values. Stale worker results discarded by revision/generation token. Verify tampered or missing evidence, mismatched policy, hidden/locked objects, alternate mutation paths and interrupted writes.

ML.G03: guideline version defines visible vs amodal region, partial/occluded/truncated object, minimum supported feature, separate touching instances, holes, inclusion/exclusion at boundaries, ambiguity and negative examples. Current default for region is visible extent unless project explicitly specifies another validated policy; no extrapolated hidden anatomy. Do not drop tiny or thin objects merely to pass metrics. Unsupported/ambiguous samples go to review/exclusion with reason, not negative/background. Calibration/physical units only if source provides verified scale; otherwise px and px².

### 12.3. Geometry fidelity protocol

ML.F01 — Coordinate contract: canonical image pixel edges [0,W] × [0,H], x right/y down, raster sample policy explicit; distinguish analytic area, occupied-pixel area, and bounding rectangle area. No premature integer rounding. RLE authoritative when present. Existing COCO raster semantics unchanged; preview, commit and export must agree with declared contract. Round trip through zoom/pan/HiDPI, fractional coordinates, EXIF-normalized source, crop, tiling and inverse transforms. No silent clamp or repair.

ML.F02 — Exact tier: RLE encode/decode, save/reopen and lossless flips/90-degree transforms: XOR=0 pixels, correct dimensions, independently calculated bbox and area; polygon-only transforms that change raster ties retain exact RLE under existing geometry contract. Invalid empty, NaN/Inf, repeated, self-intersecting or out-of-range geometries rejected atomically. Existing 200 object / 5000 vertex and applicable resource limits retained unless separately qualified.

ML.F03 — Approximation tier (proposed engineering acceptance targets, not measured): compare Ellipse against independent analytic ellipse raster reference under declared pixel convention; Lasso against unsimplified valid closed trace and its independently defined raster reference. Deterministic symmetric Hausdorff boundary error <=0.5 px; for reference masks with >=100 foreground pixels, mask IoU >=0.98 and absolute foreground area error <=2%; for smaller or thin/fragile regions require exact raster equality or explicit reference-preserving RLE fallback. Preserve connected-component and hole counts for representable reference regions. Any failed fidelity threshold, collapse or invalid topology => retain original valid detail, offer exact reference RLE if representable or reject; no silent approximation. For Lasso with no valid reference (self-intersection etc.) reject, not invent truth. Stage A must approve fixture semantics, thin-region definition, tolerances and version before execution; changes require owner approval and full rerun. These thresholds concern conversion, not real-world annotation accuracy.

ML.F04 — Independent oracles: analytic rectangles/ellipses, independent expected bit arrays (including 1-pixel and thin shapes), separately implemented geometry reference for minimum-area box, exhaustive simple fixture corner orientations, independent indexed-mask construction. For OBB compare minimum area, enclosure and corner correspondence up to cyclic permutation and symmetry, not raw angle equality for squares. For manual OBB prove orthogonality and corners within bounds; derived OBB outside image can be previewed with warning but not exported through an adapter requiring in-image corners. Do not conflate long-axis orientation with object heading. Canonical hand-drawn corners retained internally; do not substitute fitted raster hull as exact manual box without qualified profile contract.

ML.F05 — Conversion loss matrix: COCO Polygon → RLE is raster representation, not exact inverse; RLE → Polygon cannot generally preserve arbitrary topology; COCO bbox loses orientation; bare COCO cannot reconstruct editor provenance, intent, taxonomy snapshot or SARA. Only declare round-trip fidelity for explicitly representable fields. For YOLO polygon segmentation, reject holes/multipart if no independently qualified representation preserving agreed semantics. No fake iscrowd, connected bridges, discarded components or auto-filled holes. Use pinned external loader and actual decoded tensors/masks; no model training required here.

### 12.4. Six-profile admission contract

| Current Task Policy profile | Minimum evidence before profile admission |
|---|---|
| CLASSIFICATION | MATERIAL/BOTH; selected class states POSITIVE/NEGATIVE/UNKNOWN, mode and completeness; multilabel UNKNOWN excluded from supervision, no inference from missing shapes. |
| OBJECT_DETECTION | INSTANCE/BOTH; verified boxes or derived valid region bounds; complete scoped object coverage; explicit negative when permitted. Partial image excluded unless distinct qualified ignore-region contract exists. |
| INSTANCE_SEGMENTATION | Complete scoped instances; verified REGION_CONTOUR, separate instance IDs, topology, no bounding-only/approximate masks, profile loader and RLE semantics checked. |
| SEMANTIC_SEGMENTATION | Verified region labels; frozen class map; background only with exact-revision WHOLE_DOMAIN evidence, FOREGROUND_ONLY outside pixels IGNORE. Same-class union; cross-class overlaps block, conflict diagnostic and resolution. All IGNORE not admitted. |
| ANOMALY_DETECTION | Explicit NORMAL/ANOMALOUS/UNKNOWN; normal-only fit, no anomalous item in TRAIN fit; verified complete mask or verified empty only for pixel evaluation, partial mask not complete truth. Independent image-level and pixel-level coverage. |
| ORIENTED_BOUNDING_BOX | Verified oriented extent or qualified derived box, complete scoped object coverage; corner order, normalized bounds and profile adapter; no directed heading claim. |

ML.P01: one revision may be valid for detection but blocked for segmentation. Policy evaluation and exports must not silently promote geometry intent across profiles. Check policy SHA membership, review decision and exact content for each use, not merely generic APPROVED. Negative must be explicitly confirmed and permitted; excluded/out-of-scope regions cannot become background. Existing classification projection behavior preserved.

ML.P02: freeze mappings per taxonomy, policy, dataset version and adapter version. Semantic indexes 1..N and background 0; reserve noncolliding IGNORE (255 for <=254 classes; 65535 for larger allowed class sets), dtype preserved through actual PNG/loader path. Never use raw mlH915/COCO ID as model tensor index; verify class rank and reverse mapping. Test code collisions across project/taxonomy, title change, unknown category and missing mappings.

ML.P03: current legacy exporter guard is real: mock_dataset_export.py accepts only MOCK_DATASET_SNAPSHOT_1; CV2D Recipe freeze currently states PREPARATION_ONLY and trainingEligible=false. Do not remove guard solely for geometry delivery. Before claiming integrated RQ, link separately qualified six-profile exporter remediation and actual consumers, or mark integrated RQ BLOCKED while allowing only independently qualified tool-level results. No new training stack or production adapter authorized by this addendum.

### 12.5. Real-image Human Quality Qualification

ML.Q01 — Pre-register dataset/source hashes, permissions, project taxonomy, guideline, sampling, reference generation, tool versions and hardware before benchmark. Provisional minimum pilot: 120 distinct real images (40 per existing medical, industrial and agricultural reference scenario where lawful and available), 2 independent annotators plus 1 independent qualified adjudicator; include small/tiny, thin, low contrast, irregular, occluded/truncated, touching, holes/multipart and true negatives as applicable. Report exact counts per class, size and difficulty; avoid claims for unrepresented strata. Medical samples require appropriate domain-qualified adjudication and authorized/de-identified data. Do not use pilot as clinical validation or a universal quality guarantee.

ML.Q02 — Produce blinded independent reference annotations and adjudicate discrepancies before scoring. Report inter-annotator agreement before adjudication (mask/box agreement and categorical disagreement), adjudication reasons and missing/uncertain labels. Use reference sets separate from model tuning; keep holdout fixed. Synthetic shape tests qualify conversion only, not human ground truth. If reference quality or access is insufficient, report NOT QUALIFIED for that domain.

ML.Q03 — Paired counterbalanced comparison: existing manual workflow vs new-tool assisted workflow on same image/task strata, randomized order or matched disjoint annotator assignments to control learning/carryover; define washout or avoid repeat exposure. Include every attempted task and failures; report creation, correction, review/rework, elapsed active operator time and total time separately. Compare raw AI proposal vs accepted edited result separately; proposal runtime is not annotation time. Do not force AI where manual tools are appropriate.

ML.Q04 — Metrics per task: instance mask IoU/Dice plus boundary F1 with stated pixel tolerance, instance matching one-to-one by class, missed/extra objects, count error, per-class coverage and topology errors; detection/OBB IoU plus matched instance recall/precision; semantic per-class IoU/mIoU excluding IGNORE and report supervised coverage; classification label precision/recall/F1 or exact match as applicable; anomaly normal/anomaly label agreement and pixel metrics only on verified pixel truth. Report macro and per-stratum metrics, failures and abstentions, not only aggregate pixel scores. Zero-denominator handling and matching threshold fixed before measurement; no use of model AP as sole annotation quality metric.

ML.Q05 — Proposed pilot decision thresholds (owner/domain approval required before data collection): 0 critical semantic errors in accepted evaluated set (wrong class/project, false negative, missing required object, invented ground truth, invalid intent); no conversion invariant failures; final assisted-vs-baseline quality non-inferiority margin 0.02 absolute IoU/Dice or applicable preselected primary quality metric, and >=15% median active operator-time reduction for the new-tool scenarios targeted for acceleration. Use paired group/subject bootstrap 95% CIs, report sample size and uncertainty, require lower CI for quality difference >= -margin; time reduction claim requires positive lower CI and point target met. Domain absolute quality floors and primary metrics must be approved before experiment; if sample insufficient, inconclusive is OPEN, not PASS. No pooling that hides critical strata. Time target is improvement evidence, not license to reduce quality. Report non-improving tools separately; do not claim universal speedup.

### 12.6. Dataset integrity and reproducibility

ML.D01 — Use existing Dataset Recipe, no parallel split engine. Split at connected-component level combining source lineage, patient/specimen/capture-session identifiers if authorized and available, frame sequence, tile/crop, augmentation parentage and exact image/source digests. Review near-duplicate candidates using existing mechanism; unresolved candidates that could cross splits quarantine affected dataset. Group identity and cross-version locks are authoritative. Validate all branches including 100% TRAIN, impossible ratios, all-negative, rare class, anomaly fit eligibility; fail closed on incompatible locks. No automatic conversion of excluded items to negative.

ML.D02 — Split original source groups before augmentation; training derivatives inherit TRAIN lineage and split, never cross into validation/test. Evaluation sets remain unaugmented by default; separately versioned evaluation transform protocol only if explicitly approved. No fit/tuning on held-out test. Stratify by applicable class/group, object counts or pixel distribution; report actual vs target ratios, rare class and insufficient-group warnings; do not break grouping to hit ratios. Dataset freeze pins approved revision, receipt, taxonomy/policy/mapping, source/group, split seed, recipe, converter versions, manifest and content digests. Same inputs produce equivalent split/mapping/payload content; separate time-dependent provenance fields explicitly. Verify manifest tampering, missing objects, revocation, crash/recovery and cross-project isolation using current CAS/review lifecycle.

### 12.7. Execution sequence and stop rules

| Gate | Required deliverable | Dependency / priority |
|---|---|---|
| A0 | Current P0 audit remediation, Feature Freeze exception approved; exact-SHA baseline and external profile guard inventory | Before tool development / P0 |
| A1 | R1 + TAX + ML.G intent/authority inventory, existing consumer matrix, agreed minimal versioned contract or evidence that no change needed | A0 / P0 |
| A2 | ML.F independent fixtures + frozen tolerances, ML.Q preregistered benchmark, ML.P admission matrix, ML.D split tests plan | A1 / P0 |
| B | R2–R4 derived views and Rectangle; independent geometry/semantic oracle; read-only overlays; per-profile negative tests | A2 / P1 |
| C | R5–R7, actual Qt gestures, per-tool provenance/fidelity, review invalidation, undo/reopen and augmentation | B / P1 |
| D1 | Toolkit qualification: 16/16 operations, Rectangle enhancement, 3/3 new overlay modes, TAX 8/8, applicable geometry tests, desktop actual Qt 3 OS and human pilot evidence | C / P0 |
| D2 | Integrated Dataset/COCO RQ: COCO.01–11, six-profile admission matrix, separately qualified exporter guard remediation, independent profile consumers, leakage/recovery and legacy regression | D1 + external remediation / P0 |
| D3 | Final exact-SHA CI, physical UAT 3 OS, owner sign-off on package and limitations | D1+D2 / P0 |

No parallel development branch or new infrastructure. D1 may be reported separately but does not imply D2 or final package PASS. If D2 requires incompatible contracts, stop for explicit agreement; keep the existing guard. A successful format loader does not qualify model training, inference or production. Final acceptance evidence manifest: exact SHA, tool/profile/scenario IDs, input fixture hashes, test commands, expected/actual values, versions, platform, JUnit/raw measurements, exclusions with reasons, reviewer and result (PASS/FAIL/OPEN/BLOCKED; N/A only explicitly justified before test). No skip counted as PASS. Missing external profile consumer or physical UAT remains OPEN/BLOCKED.

### 12.8. External reference and decisions

Reference semantics: [COCO API mask](https://github.com/cocodataset/cocoapi/blob/master/PythonAPI/pycocotools/mask.py), [COCO API](https://github.com/cocodataset/cocoapi/blob/master/PythonAPI/pycocotools/coco.py), [COCO evaluation](https://github.com/cocodataset/cocoapi/blob/master/PythonAPI/pycocotools/cocoeval.py), [Ultralytics segmentation](https://docs.ultralytics.com/datasets/segment), [Ultralytics OBB](https://docs.ultralytics.com/datasets/obb). Pin actual consumer versions at execution; reference documents are not runtime compatibility evidence.

Audit fixes are requirements only. ML.G01–03, ML.F01–05, ML.P01–03, ML.Q01–05, ML.D01–02 = 18 mandatory requirement groups, all OPEN at v1.2. ML.A01–12 are static audit findings addressed in this specification, not runtime closure. Proposed intent names, numeric fidelity/benchmark targets, pilot population and release subgates require Foundation approval; do not create schema or imply medical/production qualification. Polyline/Keypoints remain FUTURE.
