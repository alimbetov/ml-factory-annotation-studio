# Техническое задание
## Professional Geometry Toolkit & mlH915 Integration

**ID:** MLF-AS-GAZ-UNIVERSAL2D-GEOMETRY-PORTFOLIO-R1–R7  
**Версия:** 1.6 / Final Execution Baseline — консолидированная редакция · 17.12.2026  
**Область:** Annotation Studio, alimbetov/ml-factory-annotation-studio, main.  
**Исходный design baseline SHA (v1.0):** 7b2d5dc5bc1e348999ef06a9b7dfe37b2c587047.  
**Последний SHA readiness review из приложенного заключения:** ff9e1074df35dcd3b7fe4a3bafadd01cf6dd883d.  
SHA в разделах 12–13 обозначают исторические статические снимки. A0-G должен зафиксировать текущий HEAD `main` как исполняемый baseline для Geometry Track и обновить привязанные к строкам ссылки; ни один исторический SHA сам по себе не является доказательством приёмки.

**Статус документа:** согласованный функциональный объём R1–R7 сохранён; регламент исполнения консолидирован. Отдельные решения TZ.01–TZ.06, отмеченные как требующие согласования, остаются открытыми; публикация v1.6 не является их утверждением, runtime PASS, A1/A2 exit или финальным Specification Freeze. После их утверждения фиксируется нормативный baseline без дальнейших изменений, кроме согласованного change control.

**Как пользоваться ТЗ:** раздел 7 — единственный нормативный порядок исполнения; R1–R7 (GEO) — идентификаторы функционального объёма, ENG.R0–R7 — инженерные пакеты, A0-G/A0-F/A1/A2/B/C0–C3/D1–D3 — контрольные гейты. Это три представления одного объёма, а не три независимые дорожные карты. Раздел 13.7 — решения и критерии закрытия TZ.01–TZ.07. Разделы 12–13 содержат исторические аудиторские наблюдения и действующие инварианты; статические находки перепроверяются, а не принимаются за актуальные ошибки или PASS. В случае расхождения порядка применяется §7 с сохранением всех критериев приёмки и согласованных ограничений §13.8–13.9.

**Состояние на исходном HEAD `59b7fb69fd45f2a77e74bbd353ac95d3d3e209ea` (информационный снимок, не приёмка):** A0-G OPEN, A1 ACTIVE DESIGN, A2 NOT ADMITTED. В [исполнительном документе и единственной RTM](MLF-AS-GEO-PORTFOLIO-ENG-R1-R2.md#5-unified-rtm-tz07--87-preserved-ids) — 87 строк, 85 обязательных OPEN и 2 FUTURE; фактическая доля реализации не установлена. В текущем ТЗ не ведётся параллельная динамическая матрица. Текущий статус, блокеры и результаты обновляются только в существующем исполнительном документе и [реестре дефектов](../reviews/defect-register.md).

### 1. Цель и границы пакета
Расширить средства ручной разметки и контроля производной геометрии без дублирования ядра, классификатора, истории или системы хранения. Обеспечить единый жизненный цикл от выбора класса до проверенного экспорта. Geometry Track и Foundation Track ведутся в одной ветке main согласно §7 и §13.8. Ограниченное исключение из Feature Freeze согласовано владельцем только для состава R1–R7 настоящего ТЗ; зависимые геометрические гейты обязательны. Все применимые P0 остаются обязательными для финального допуска. Не изменять замороженные контракты без отдельного согласования.

| В пакете | За пределами пакета |
|---|---|
| R1: квалификация 13 существующих операций | Polyline / Keypoints (R8–R9): отдельный контракт |
| R2–R4: Rectangle enhancement, AABB, OBB, Semantic Map | Новые ML-модели, обучение и inference |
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

### 7. Единый план исполнения и Definition of Done

Разделы 11–13 обязательны. COCO.01–11 входят в пакет, COCO.12–13 остаются FUTURE. В таблице ниже порядок v1.5 сохранён с устранением дублирующих и неоднозначных обозначений: B включает только производные представления, Rectangle enhancement выполняется в C0; Ellipse (GEO.R6) предшествует Lasso (GEO.R5) по инженерной зависимости. Буквенные этапы A/B/C/D в функциональных таблицах обозначают соответствующие группы гейтов, не отдельные работы.

| Гейт (единый ключ исполнения) | Инженерный пакет / функциональный объём | Вход и зависимости | Обязательный выход |
|---|---|---|---|
| A0-G | Existing Geometry baseline / GEO.R1 | Согласованное ограниченное исключение Feature Freeze; независимые исправления существующего поведения разрешены | Точный SHA, затронутые P0, source/contract pins, 13-tool regression на трёх ОС, geometry/taxonomy/consumer, Save/Reopen/Revision/Review; нет влияющего на геометрию незакрытого FAIL |
| A1 | ENG.R1 / GEO.R1, TAX, ML.G | Design/inventory может идти одновременно с A0-G; выход только после A0-G | Инвентаризация 13 операций, AST + semantic consumer map, 12/12 risk dispositions → tests, согласованные TZ.01/.02/.06, существующая RTM TZ.07 и выбранный минимальный контракт или доказательство отсутствия необходимости расширения |
| A2 | ENG.R2 / lifecycle foundation | A1 exit; до затронутой реализации/измерения утверждены соответствующие контракты и протоколы TZ.02–.05 | Common guard, explicit DRAW, transient context, atomic mutation/history/failure proof, existing behavior parity, независимые ML.F fixtures и frozen tolerances, ML.Q preregistration, ML.P admission matrix, ML.D split tests plan |
| B | ENG.R3 / ENG.B1–B3; GEO.R2.02–03, R3, R4 | A2 | AABB → OBB → Semantic Map, 3/3 read-only views, independent oracles, resource/cancel/stale checks, профильные negative tests; неизменные canonical bytes/history/revision |
| C0 | ENG.R4 / ENG.C0; GEO.R2.01 | B | Existing BOX: two-click + drag, 8 resize handles, translation, Inspector, provenance, guards, actual Qt, one Undo |
| C1 | ENG.R5 / ENG.C1; GEO.R6 | C0 | Ellipse/Circle, Shift, bounded preview, independent fidelity, topology, explicit RLE fallback/reject, actual gestures, save/reopen |
| C2 | ENG.R6 / ENG.C2; GEO.R5 | C1 | Lasso, bounded sampling, topology, deterministic simplification, fidelity/fallback, actual gestures/history/reopen |
| C3 | ENG.R7 / ENG.C3; GEO.R7 | C2 | Manual OBB, local resize/rotation/translation, 4 corners, provenance, profile distinction, actual gestures and save/reopen |
| D1 | ENG.RQ / Toolkit Qualification | C0–C3 и применимые Foundation dependencies | 16/16 toolkit operations, Rectangle enhancement, 3/3 overlays, TAX 8/8, actual Desktop Qt 3 OS, human pilot evidence и применимые COCO/ML/ENG проверки |
| D2 | ENG.RQ / Dataset & COCO Qualification | D1 + отдельно квалифицированная remediation legacy exporter guard и затронутые Foundation gates | COCO.01–11, six-profile admission, actual independent consumers, leakage/recovery, round trip и historical compatibility |
| A0-F (параллельный трек) | ENG.R0 / P0-F.01–10/RQ | Самостоятельная remediation по действующему Foundation plan; обязательна до допуска затронутой возможности и D3 | Storage, CAS qualification, Backup/Restore, Version Fence, dataset/near-duplicate, human quality, governance — все применимые P0 с фактической приёмкой |
| D3 | ENG.RQ / Integrated Final Admission | D1 + D2 + A0-F | Все §9, §11.4, §12 и §13 predicates, exact-SHA required CI GREEN, physical UAT 3/3, independent review, zero applicable open P0, owner sign-off; не автоматический LIVE/production/training admission |

P0: A0-G, A1, A2, A0-F, D1–D3; P1: B, C0–C3. Приоритет P1 не делает требования опциональными. Внутренние инкременты и ENG.B/C aliases являются детализацией этой таблицы. Они не меняют scope и не создают новые гейты.

**Правила входа/выхода и остановки.** Независимые исправления текущего baseline на обоих треках возможны по §13.8 без ожидания нерелевантного CI. Они не разрешают зависимую реализацию, активацию нового инструмента, изменение authority/формата или экспорт до применимого гейта. Не начинать следующий зависимый гейт при FAIL/OPEN/BLOCKED обязательного предшественника. A2 не является требованием завершить собственную реализацию до её начала: вход — A1 exit, применимые согласованные контракты/протоколы до соответствующей работы; выход — фактическая квалификация A2. Полный A0-F не блокирует независимую работу Geometry, но остаётся обязательным для затронутых контрактов и D3. D1 не означает D2/D3 PASS.

**Согласованное исключение порядка разработки (17.12.2026).** Временная ветка `feature/geometry-portfolio-r1-r7` того же репозитория допускает последовательную реализацию R1–R7 до завершения полного CI предшествующих гейтов. Это исключение относится к написанию кода и разработческим копиям, а не к выходу гейта, допуску рабочего workspace, публикации нового формата или release. Сохраняются функциональные зависимости, согласованные контракты, отдельное согласование физических изменений, все критерии A0-G/A1/A2/B/C/D и A0-F. Не считать незавершённые проверки PASS; полный CI и окончательную квалификацию проводить консолидированно, перед выпуском, на точном интегрированном SHA. `main` не менять до согласованного merge; R8/R9 и CAS-primary вне объёма. Это исключение имеет приоритет над ограничениями начала написания зависимого кода в §7 и §13.8, но не над требованиями допуска.

#### 7.1. Исполнение и измеримый прогресс (существующая RTM)

Один нормативный источник требований — это ТЗ. Единственная исполнительная RTM — раздел 5 существующего [ENG.R1–R2 документа](MLF-AS-GEO-PORTFOLIO-ENG-R1-R2.md). Не создавать вторую матрицу, новый этап для каждого дефекта или новый реестр. 87 исходных ID (85 обязательных, 2 FUTURE) сохраняются; audit IDs, test counts и группы не суммируются как дополнительные требования.

Каждая строка RTM должна содержать: исходный ID, точный acceptance predicate, scope/profile, ответственного или accountable touchpoint, путь/символ реализации (либо согласованную non-code disposition), статус реализации, отдельный статус квалификации, тест и независимый fixture, гейт, фактический expected/actual, command/platform/config, JUnit/raw artifact path/hash, implementation SHA и candidate SHA, reviewer/decision, blocker (если есть), следующий проверяемый шаг. Для неизвестного значения писать UNKNOWN/OPEN с причиной; не заменять его предполагаемым PASS или выдуманным процентом.

| Измерение | Допустимые состояния |
|---|---|
| Реализация | UNKNOWN (не сверено с кодом), OPEN (не начато), IN DEVELOPMENT (частично реализовано/проектируется), IMPLEMENTED (все критерии реализации выполнены), BLOCKED (названа зависимость), FUTURE (вне текущего объёма) |
| Квалификация | OPEN, IN QUALIFICATION, PASS, FAIL, BLOCKED; N/A только по заранее согласованной доказательной причине |
| Итог требования/гейта | DONE только при полном выполнении применимых acceptance predicates, actual evidence на candidate SHA и необходимых approvals; иначе OPEN/IN DEVELOPMENT/IN QUALIFICATION/BLOCKED. FUTURE не является DONE |

Факт authored tests, статический анализ, совпадение Git blob, historical PASS и queued/skipped CI не равны current actual PASS. Одно требование может быть IMPLEMENTED, но иметь qualification OPEN/FAIL. Для сравнения кандидатов сохранять исторические результаты, не переносить их как новый PASS. Указывать незавершённые decision gates отдельно от runtime.

**Обязательный первый шаг при возобновлении исполнения:** сверить 85/85 обязательных строк RTM с текущим кодом, тестами, открытыми решениями и defect register; сохранить 2 FUTURE; заполнить проверенные статусы и оставить UNKNOWN там, где проверки нет. Это сверка внутри A1/A0-G, а не новый пакет и не требование закрыть всё до начала разрешённых независимых исправлений. После каждого логического инкремента актуализировать затронутые строки и сводку.

Сводка исполнения в том же документе: candidate SHA, текущий гейт каждого трека, 85 обязательных / 2 FUTURE, количество IMPLEMENTED, PASS и DONE (независимые показатели с знаменателем 85), количество UNKNOWN/OPEN/BLOCKED/FAIL по соответствующим измерениям, конкретные ID и причины блокеров, оставшиеся обязательные шаги до выхода из текущего гейта, следующий гейт и его условия входа. Процент реализации = IMPLEMENTED/85, квалификации = PASS/85, приёмки = DONE/85; явно показывать неизвестные; это доля требований, не трудоёмкость и не процент готовности всего Universal2D. Нельзя считать тесты/коммиты/ревью единицей прогресса.

#### 7.2. Дефекты, change control и фиксация квалификационного SHA

Использовать существующий [defect register](../reviews/defect-register.md): стабильный defect ID → исходный requirement ID(s) → reproducer → ожидаемое/фактическое → затронутые sibling routes → fix SHA → regression → actual evidence. Новые существенные дефекты регистрируются и устраняются в применимом существующем гейте. Повторное ревью проверяет исправление и его затронутые зависимости; не инициирует произвольное перепроектирование и не добавляет функциональный объём. Нерелевантные улучшения — backlog, без блокирования независимой разработки; применимые P0 не откладываются для формального PASS. При обнаружении новой потребности, не покрытой согласованным scope, требуется отдельное решение владельца, а не расширение текущего ТЗ по инициативе разработчика.

В начале квалификации фиксировать candidate SHA, обязательную матрицу, команды и ожидаемые артефакты; не заменять candidate только ради нового аудита/документации. Во время контрольной точки не смешивать несвязанные изменения; при блокирующем дефекте записать причину смены SHA, квалифицировать исправление и затронутые зависимости, повторить обязательные exact-SHA проверки на новом кандидате. Один main, небольшие логические коммиты, non-force expected-SHA lease, required checks не обходить. Временная недоступность CI остаётся OPEN/BLOCKED с run/job причиной; не означает продуктовый FAIL или PASS. Не ослаблять пороги/утверждения после измерения. Приёмка — только candidate SHA с полной применимой матрицей.

Definition of Done гейта: входные зависимости DONE; все относящиеся к выходу предикаты и обязательные проверки выполнены, evidence сохранена и независимо проверена где требуется, применимые блокирующие дефекты закрыты, RTM актуализирована, согласования зафиксированы. Затем переходить к следующему зависимому гейту, не создавать повторную стадию без конкретной регрессии. Финальный D3 дополнительно требует §9 и owner sign-off. Изменения ТЗ/схемы/API/формата/критериев допуска — только явно утверждённый change control с mapping сохранённых ID, impact analysis и requalification.

<!-- PAGE -->
## 8. Нефункциональные требования и тестовая матрица

| Метрика (предварительные цели) | Порог p95 |
|---|---:|
| Переключение инструмента | ≤ 50 мс |
| Canvas preview движения | ≤ 33 мс |
| Валидация 5000 вершин | ≤ 500 мс |
| AABB / OBB из Polygon | ≤ 20 / 100 мс |
| Semantic Map 1024² / 2048² | ≤ 500 / 2000 мс |

Пороговые значения согласовать в A2 до соответствующих измерений: CPU, RAM, ОС, число объектов, warm/cold, набор тестов, число измерений и raw results. Отдельно измерить человеческое время разметки и качество на реальных изображениях (парный baseline/new, одинаковые сценарии, независимый review); критерии согласовать до эксперимента. Точные обратимые растровые операции — 0 изменённых пикселей; arbitrary rotation — действующий контракт аугментации.

Матрица: 256, 384, 512, 640, 768, 1024, 2048; неквадратные и предельные размеры; пустые/вырожденные, holes, multipart, край изображения, пересечения классов, 5000 вершин. Геометрические unit tests + независимый oracle + actual mouse Qt tests + сохранение/reopen + негативные тесты + независимый consumer. Покрыть macOS, Windows, Ubuntu, отдельно physical UAT с масштабированием и реальным устройством ввода.

### 9. Финальные гейты GEO.RQ
| Gate | Требуемый результат |
|---|---|
| Toolkit | 13/13 существующих, 3/3 новых, Rectangle enhancement и 3/3 overlays PASS |
| Geometry | Canonical integrity, history, raster parity, independent OBB/Semantic oracles PASS |
| mlH915 | TAX.01–08 PASS, code/title, mapping, legacy compatibility, project isolation |
| COCO | COCO.01–11: 11/11 PASS, независимые профильные consumers, fidelity, round trip и historical compatibility; COCO.12–13 FUTURE |
| ML Quality | ML.G/F/P/Q/D: 18/18 groups PASS, separate toolkit and integrated profile gates, real-image quality, profile-specific evidence, leakage closure |
| Safe Integration | ENG.01–12 risk dispositions 12/12; ENG.G/U/S 10/10 control groups; existing gesture parity, bounded preview, atomic history and revision, no unauthorized schema change |
| Workflow | Review, SARA, storage/CAS, dataset recipe, profile admission PASS |
| Evidence | Actual Qt 3/3 OS, required CI exact SHA GREEN, physical UAT 3/3, отчёт human quality |
| Release | 0 открытых P0, 0 несогласованных изменений схемы/API; владелец утверждает допуск |

PASS только по фактическим результатам, с SHA, командами, конфигурацией, JUnit/артефактами, отчётом UAT и независимой проверкой. Все гейты в момент составления ТЗ — OPEN, не отчёт о реализации.

### 10. Основания и решения для согласования
Источники для инвентаризации ENG.R1: desktop/app.py, backend/studio/geometry.py, backend/studio/cv2d_geometry.py, backend/studio/cv2d_dataset_recipe.py, docs/specs/mlH915.md и docs/contracts/project-taxonomy-mlh915-2.schema.json (design candidate). Открытые решения TZ.01–TZ.07 перечислены в разделе 13.7; они закрываются решением и evidence, а не текстовым статусом. Для persistence, atomicity, numeric fidelity, benchmark, resource bounds и Semantic Map coverage требуется owner/domain approval до соответствующего этапа. Любая class-specific policy остаётся отдельным versioned change, если бизнес докажет её необходимость. Эта редакция меняет только документацию репозитория, не БД, исходный код или действующие контракты; R8–R9 — отдельный backlog.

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

ML.F03 — Approximation tier (proposed engineering acceptance targets, not measured): compare Ellipse against independent analytic ellipse raster reference under declared pixel convention; Lasso against unsimplified valid closed trace and its independently defined raster reference. Deterministic symmetric Hausdorff boundary error <=0.5 px; for reference masks with >=100 foreground pixels, mask IoU >=0.98 and absolute foreground area error <=2%; for smaller or thin/fragile regions require exact raster equality or explicit reference-preserving RLE fallback. Preserve connected-component and hole counts for representable reference regions. Any failed fidelity threshold, collapse or invalid topology => retain original valid detail, offer exact reference RLE if representable or reject; no silent approximation. For Lasso with no valid reference (self-intersection etc.) reject, not invent truth. A2 must approve fixture semantics, thin-region definition, tolerances and version before execution; changes require owner approval and full rerun. These thresholds concern conversion, not real-world annotation accuracy.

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

Normative gate dependencies, entry/exit, separate D1/D2/D3 and stop rules are consolidated in §7. D1 does not waive D2 or final package admission. Preserve legacy export guard and separate approval of incompatible contracts. A successful loader is not proof of model training, inference or production readiness. Final acceptance manifest: exact SHA, tool/profile/scenario IDs, input fixture hashes, test commands, expected/actual values, versions, platform, JUnit/raw measurements, exclusions with reasons, reviewer and result (PASS/FAIL/OPEN/BLOCKED; N/A only explicitly justified before test). No skip counted as PASS. Missing external profile consumer or physical UAT remains OPEN/BLOCKED.

### 12.8. External reference and decisions

Reference semantics: [COCO API mask](https://github.com/cocodataset/cocoapi/blob/master/PythonAPI/pycocotools/mask.py), [COCO API](https://github.com/cocodataset/cocoapi/blob/master/PythonAPI/pycocotools/coco.py), [COCO evaluation](https://github.com/cocodataset/cocoapi/blob/master/PythonAPI/pycocotools/cocoeval.py), [Ultralytics segmentation](https://docs.ultralytics.com/datasets/segment), [Ultralytics OBB](https://docs.ultralytics.com/datasets/obb). Pin actual consumer versions at execution; reference documents are not runtime compatibility evidence.

Audit fixes are requirements only. ML.G01–03, ML.F01–05, ML.P01–03, ML.Q01–05, ML.D01–02 = 18 mandatory requirement groups, all OPEN at v1.2. ML.A01–12 are static audit findings addressed in this specification, not runtime closure. Proposed intent names, numeric fidelity/benchmark targets, pilot population and release subgates require Foundation approval; do not create schema or imply medical/production qualification. Polyline/Keypoints remain FUTURE.

<!-- PAGE -->
## 13. Safe Engineering Integration Plan — v1.3

Historical audit baseline: 785ebd97ac8d25719f4ae41862bdf91d629595e4. Static code audit of the existing Desktop and geometry/revision boundaries; no runtime PASS is implied. Sections 12 and 13 are mandatory refinements of R1–R7, not an authorization to implement before the applicable gate under §7 and §13.8. Keep main only, preserve the scoped Feature Freeze exception, actual P0 dependencies, canonical Polygon/RLE and mlH915. No broad Canvas rewrite, new editing framework, replacement database or duplicated exporter.

### 13.1. Engineering risk register

| ID | Static evidence / integration risk | Required mitigation |
|---|---|---|
| ENG.01 | Canvas pending, stroke, _vertex_drag, translation are separate state; update_state reconstructs them directly (app.py:104–202,2834–2906). | Single explicit pending-edit predicate, pointer-gesture predicate and capability checks; preserve legal pending Polygon undo. |
| ENG.02 | geometry_gesture_active checks only vertex drag and translation (190–200). | Extend only with new shape gesture; distinguish a pending multi-click draft from an active pointer capture. Inventory every caller before changes. |
| ENG.03 | set_tool allowlist and mousePressEvent dispatch are separate; final else draws Polygon (306–320,923–1043). | Explicit DRAW branch, fail closed on unknown mode; all registered mode codes have exactly one dispatch path and icon. |
| ENG.04 | _remember/undo/redo snapshot objects + mask_operation, 50-entry limit (510–559). | Preserve existing history; add evidence only if approved contract requires it; one commit/entry, no-op/cancel/fail = zero; byte-budget stress test. |
| ENG.05 | on_canvas_changed computes dirty from object equality (2179–2184); save forwards objects and mask_operation (2918–2927). | If independent evidence introduced, include it in dirty/history and atomic save; evidence-only mutation must not vanish on reopen. |
| ENG.06 | canonical_point clamps to image edges (580–586), whereas new tool policies require explicit invalid-coordinate rejection. | Reuse image_rect/map_point transform; provide unclamped mapping for new shape operations; do not change legacy brush/vertex semantics silently. |
| ENG.07 | set_overlay decodes/composites synchronously and has existing size guards (215–290). | Preserve legacy overlays; new derived views use bounded compute/cancellation and revision-aware publication; no full image work in paintEvent/mouseMove. |
| ENG.08 | Existing AI and asset switching use epochs/revision checks, but generic new preview needs explicit context binding (1752–1810,1872–1902,2443–2460). | Capture immutable context, reject stale results; existing job/resource mechanism preferred. No second persistent worker subsystem. |
| ENG.09 | validate_objects reconstructs known geometry fields; _revision strict canonical equality; cv2d_revision_draft persists exact evidence separately. | Do not add unknown per-object fields. Inventory all readers/writers and choose existing authority or minimal versioned evidence extension with approval before implementation. |
| ENG.10 | Four vertices alone do not prove Rectangle/OBB tool origin or exact boundary intent. | Only allow parameter re-edit of provable source-tool shape with valid current canonical geometry; no inference from shape or category alone. |
| ENG.11 | Buttons, shortcuts and direct action methods have different guard expressions (1650–1676,2443–2504,2752–2929). | Guard both UI and authoritative action path; negative tests invoking handlers directly. |
| ENG.12 | Existing polygon edit, right/left mouse, two-click BOX, Space/middle-button Pan, shortcuts and overlay rules are behavior-sensitive (773–1073,1736–1744). | Freeze existing behavior with actual Qt events; qualify new gestures independently; no shortcut collisions or hidden mode change. |

ENG.01–12 are required risk dispositions, not twelve confirmed runtime regressions.

### 13.2. Minimal extension boundary and ownership

| Layer / existing source | Allowed change | Must not change |
|---|---|---|
| desktop/app.py — Canvas + Window | Thin integration for explicit mode dispatch, common guard queries, transient gesture state, preview rendering, current selection and existing signals | Whole Canvas rewrite; second mutable object list, separate editor screen, duplicated history |
| desktop/studio_icons.py | 3 new icon definitions and overlay icons if needed, existing theme and accessible labels | Replace current icon/theme system; duplicate shortcut map |
| Pure shape computation | Small focused helper(s) only after inventory; new file only if useful to isolate testable coordinate/shape algorithms | Qt/DB/network dependency, duplicate validation/raster kernels, speculative base-class/plugin hierarchy |
| backend/studio/geometry.py, cv2d_geometry.py | Reuse existing validation, RLE, stats, aabb_views/oriented_box/semantic_mask; minimal extension only for proven missing primitives | Reinterpret historical raster semantics or accept extra unversioned fields |
| Studio save, revision drafts and review authority | Reuse existing revision boundary; versioned evidence only after approved consumer-impact map and recovery qualification | In-place Approved mutation, separate geometry database, implicit schema/wire expansion |
| Dataset Recipe / COCO | Regression and separately qualified profile integration | New parallel exporter, bypass of legacy guard, automatic training eligibility |

No particular new module name or class hierarchy is prescribed. Existing Canvas is still the interaction owner. At A1 inventory all tool/overlay allowlists, mode branches, QShortcut, selection/edit actions, callers of pending/stroke/geometry_gesture_active, dirty/save paths and relevant consumers using AST plus semantic inspection. Each entry must be classified as read, preview, mutate, persist, review or export, with file/function and linked test. Search completeness must not be inferred from grep alone. Include Smart Contour, concept UI, AI accept, mask postprocess/separation, import, augmentation, SARA, review and direct handler calls. Explicitly identify behavior deliberately left unchanged. New tools must not be visible or selectable before their own implementation gate; prefer existing capability mechanism or absence from registry rather than introducing a general feature-flag platform.

### 13.3. Gesture lifecycle and atomicity

Proposed internal lifecycle (not wire/DB states): IDLE → CAPTURE → PREVIEW → VALIDATE → COMMIT → IDLE; CANCEL/REJECT returns to IDLE without mutation. For multi-click legacy Polygon/BOX retain existing pending semantics and pending-vertex undo. Distinguish pointer capture, unfinished geometry, AI prompt/proposal and global job; they are not interchangeable states. Reuse one current Canvas selection and one active new gesture; no speculative generic command bus.

ENG.G01 — Context: capture asset ID, expected saved revision, local draft generation, object ID (not list index alone), selected class and pinned taxonomy context, mode and image dimensions at begin. At commit revalidate against current context, edit authorization, class scope, object existence/lock/visibility and valid mode. Context mismatch cancels, never applies to a different object or category. Reject unknown mode even if invoked outside UI.

ENG.G02 — Mutation boundary: preview is transient; do not append to objects/history, mark dirty, write SQLite, trigger AI acceptance or send submission until validated commit. For create/update use canonical candidate, validate against existing kernel and full object-list constraints, compare no-op, then exactly one _remember/atomic mutation and one coherent changed notification. If intent evidence is applicable, stage geometry+evidence as one draft mutation; validate all parts before history changes; rollback any failure. Keep existing _undo/_redo, pending-vertex undo and locked-history checks. No-op and invalid candidates leave geometry, evidence, dirty, revision and history unchanged. Do not force auto-save or auto-review.

ENG.G03 — Lifecycle table:

| Event | During new pointer gesture | Legacy interaction |
|---|---|---|
| Escape, focus lost, pointer capture lost, close request | Cancel preview; no mutation; clear cursor/capture and prevent late release commit | Preserve existing behavior; test separately |
| Mouse release outside image, degenerate candidate | Reject/cancel; no hidden clipping | Existing brush/vertex rules unchanged |
| Switch tool, class, selected object or overlay | Block while active or explicitly cancel before change; verify captured context at commit | Preserve legacy pending behavior |
| Switch material/project/session, reload | Cancel/invalidate before replacing context, existing unsaved-draft confirmation remains | No cross-material state |
| Zoom/Pan/resize/wheel | Block transform-changing event during new pointer capture (or cancel explicitly); no stale coordinate mapping | Existing qualified Pan/Zoom behavior retained |
| Undo/Redo, save, approve, submit, import, augment, postprocess, AI accept | Reject active new gesture at handler level, not merely disabled button | Existing legal actions outside new gesture retained |
| Job completion, stale preview, delayed click/release | Drop on generation/context mismatch; no publish/mutation after cancel or load | Existing AI epoch behavior retained |

Do not reuse the polygon pending list for transient ellipse/OBB control parameters. Tool-specific temporary values exist only in the current gesture. A failed invalid preview remains non-authoritative; no hidden correction or synthetic object. Any newly added parameter Inspector changes must route through the same lifecycle, not mutate via a separate handler.

### 13.4. Tool-by-tool implementation strategy

| Increment | Implementation boundary | Independent acceptance |
|---|---|---|
| ENG.B1 / GEO.R2 (AABB display) | First read-only selected-object AABB using aabb_views; view derived from current draft, no persisted cache. | Independent occupied-pixel oracle; selected/hidden/locked behavior, unchanged canonical bytes/history/revision. |
| ENG.B2 / GEO.R3 (OBB display) | Reuse oriented_box; initially selected object, no silent clipping or corner reorder beyond contract. Allow warning for derived out-of-image result; export remains guarded. AABB+OBB combined display via existing UI, no new editor. | Minimum area/enclosure and square symmetry tests; polygon/RLE cases; UI selection and stale-result tests. |
| ENG.B3 / GEO.R4 (Semantic view) | Reuse semantic_mask with pinned class index mapping; foreground-only preview unless authoritative coverage exists. Hidden is a visual flag, not exclusion from semantic truth. Display diagnostic/IGNORE rather than fabricating a complete mask when intent/coverage is insufficient. | Cross-class overlap fails closed; same-class union; hidden objects do not change underlying map; unknown/approximate/bbox-only geometry is excluded from supervised map with explicit diagnostic, not silently converted to background. |
| ENG.C0 / GEO.R2 (Rectangle editing) | Extend existing BOX, retain two-click behavior. Distinguish drag from click by agreed logical pointer threshold (proposed 4 logical px, not geometry precision). Use raw image-space coords, eight handles, stable opposite edge, no inversion; commit one four-vertex polygon. | Both creation paths; eight handles, crossing edge rejected, no-op, min-size/bounds, source intent and locked-object protection, Undo/Redo. |
| ENG.C1 / GEO.R6 (Ellipse/Circle) | First new mode: bounding drag, Shift constraint, center/radii preview before commit. Generate canonical Polygon or exact raster under agreed ML.F03, no ELLIPSE geometryType. Post-commit standard editor; no guessed ellipse reconstruction. | Analytic reference, reverse-direction drag, tiny/flat shapes, Shift behavior and out-of-bounds; fallback RLE, topology, save/reopen. |
| ENG.C2 / GEO.R5 (Freehand/Lasso) | Sample movement in canonical coordinates; deterministic bounded sampling/duplicate removal, close ring without duplicate endpoint, validate original trace then simplify. Use bounded preview path (render decimation cannot define ground truth). | Slow/fast drag, sparse events, tiny/thin shapes, self-crossings, maximum points/bytes, overflow explicit failure, independent boundary/raster fidelity. |
| ENG.C3 / GEO.R7 (Manual OBB) | Last: local-axis center/width/height/angle during preview; translate/resize/rotate in image coordinates. Use rotation handle and Inspector through same gesture lifecycle. Persist four canonical corners, only re-edit parametrically when origin and rectangularity proven; use standard polygon edit otherwise. | All quadrants, near-square/ties, rotation center and local handles, rejected out-of-image corner, Shift snap, inverse/corner parity, profile distinction manual bound vs region. |

Order is intentionally low-risk derived views → existing BOX extension → Ellipse → Freehand → OBB. GEO.R5/R6 numbering remains unchanged; C1/C2 implementation order is a deliberate dependency decision (shared shape drag precedes bounded freehand). No independent branch or simultaneous editor rewrite. Combined AABB/OBB is a composition of the two modes, not a fourth new primary overlay. R8/R9 are still FUTURE.

### 13.5. UI, resource and background work

ENG.U01 — Preserve the hidden QComboBox as the current mode selector and icon-only rail as its visible projection. Minimal centralized tool metadata if inventory proves duplication; no parallel selector. Keep existing mode IDs, objectNames and P/R/M/I/D/B/E/A/S/G shortcuts. Proposed new IDs ELLIPSE/FREEHAND/OBB and proposed shortcuts C/L/O only after complete conflict inventory (including global shortcuts, canvas, text inputs, modifiers and accessibility); collisions require alternative or no shortcut, never shadow legacy behavior. Tool state, tooltip, enabled reason and active highlight agree. Restore 1280×800/1440×900, light/dark, HiDPI/Retina, keyboard focus and accessible names. No new permanent panel or fixed-width expansion that displaces image area.

ENG.U02 — OBB/Semantic computation outside paintEvent and mouseMoveEvent; selected AABB may be synchronous only under measured bound. Use existing worker/cancellation infrastructure where suitable, immutable value snapshots (not QWidget in worker); publish QImage/render state on GUI thread with generation/key recheck (asset, image digest, revision/draft generation, taxonomy, policy/coverage, selected ID and mode). At most one current heavy overlay computation with coalescing or cancellation; bounded ephemeral cache if benchmark warrants, never persistent authority. Overlay changes must not block save indefinitely or produce business-side effects. Do not route previews into a persistent business-job journal without explicit need; if existing job is too disruptive, a small bounded Qt worker using same cancellation conventions is permitted after review, not a new subsystem.

ENG.U03 — Measure end-to-end preview/paint p95 <=33 ms and input-to-visible update, not only pure kernel time; target baseline non-regression on same host, image and fixture. Existing limits (200 objects, 5000 polygon vertices, image/resource bounds and 50 history entries) not enlarged. For Lasso pre-agree bounded raw samples, gesture duration, maximum candidate bytes and overflow behavior; never silently truncate and accept. For semantic map budget width×height×dtype + temporary decode + display, bound allocation before work. For history measure worst-case objects/RLE bytes and peak RSS with repeated undo/redo; preserve existing valid history behavior, introduce byte budget only after explicit contract approval. Test max legal image, 200 instances, dense masks, 5000 vertices, cancellation under pressure, repeated overlays and close/switch. Failure reports reason, clears stale visual state, keeps last valid draft. Exact benchmark hardware, limits and thresholds frozen at A2.

### 13.6. Persistence, compatibility and test-driven rollout

ENG.S01 — Stage A1 decision: source tool/intent/quality evidence must be persisted and bound to exact geometry + revision before new creation tool can be admitted. Existing CV2D draft evidence is separately versioned and currently built for saved DRAFT revisions; do not equate it with new per-object intent. Inspect save, _insert_revision, current draft, revision binding, task evidence, wire schemas, imports/exports, review/CAS/backup/restore and augment consumers. If current contracts cannot express the evidence, stop for explicit minimal versioned extension design, including atomic dirty/history/save, forward/backward compatibility, version fence before mutable DB open and recovery. No new schema/API/DTO authorized by this TZ alone. Old annotations remain byte-identical; no inference of intent from vertex count or legacy tool. Tool prototypes may run in isolated tests but cannot be exposed as qualified features before decision.

ENG.S02 — Test ladder per commit: (1) existing baseline targeted and full regression; (2) pure algorithms with independent fixtures ML.F; (3) Canvas action and QTest actual press/move/release/shortcut/focus; (4) complete gesture + save/reopen/undo/redo, mutation guards, exact content/revision evidence and taxonomy; (5) export/import contract, review/SARA/CAS and task profile negative paths where relevant; (6) actual Qt matrix on macOS/Windows/Ubuntu on commit SHA. D1/D2/D3 remain separate as section 12.7. Actual physical UAT includes mouse/trackpad and display scaling; synthetic/direct method invocation alone is insufficient.

Minimum regression inventory: tests/desktop/test_geometry_tools_r14.py, test_polygon_controls_regression.py, test_professional_polygon_editor.py, test_continuous_masks.py, test_mask_contract_r15.py, test_universal2d_geometry_baseline.py, test_universal2d_geometry_kernels.py, test_universal2d_revision_draft.py, test_cv2d_multi_policy_gui.py, test_cv2d_native_exchange.py, test_cv2d_dataset_recipe.py, test_mock_dataset_export.py, test_sara_review_integrity.py, test_smart_contour_native.py, test_coco_import_preview.py, test_coco_import_transaction.py, relevant storage and role-isolation suites. Inventory latest names/workflows on actual implementation SHA; no claim this list covers all consumers.

ENG.S03 — Matrix per affected tool: valid creation/edit, no-op, cancel, invalid bounds, degenerate, class missing/changed, wrong object, hidden/locked, stale revision, save failure, focus loss, lost release, mode switch, undo/redo with pending vertices, project/material switch, AI late callback, keyboard collision, zoom/pan/HiDPI, old file reopen, exact geometry oracle and review/admission. Assert canonical content digest, revision count, dirty state, history depth and correct signals before/after rejected operations. Separate overlay visibility from underlying ground truth. Each applicable matrix cell must have test ID, fixture, actual result and SHA; justified N/A only agreed before test, no skip as PASS.

ENG.S04 — Deployment/rollback: no force-push, no bypass of required checks. Use small commits in main, each runnable and regression-qualified before dependent increment. If a stage fails, fix in scope or revert its isolated commit(s) without touching historical data; if published format changes require recovery/version fence, use separately approved rollback plan, not destructive downgrade. Code-only revert is insufficient for incompatible storage. New tool controls remain absent/disabled until prerequisite gate, with no route to create unsupported metadata. Document exact-SHA baseline and report any failed/unavailable CI or human UAT honestly.

### 13.7. Consolidated work package and go/no-go

The sole execution table is §7 (including ENG.R0–R7/RQ aliases, A0-G/A0-F and D1–D3). The mandatory final acceptance groups remain §9; the following decision register controls A1/A2. Do not maintain a second roadmap or dynamic stage-status table in this specification.

### Foundation closure register — audit findings TZ.01–TZ.07

The following register makes the remaining audit findings executable as ENG.R1/R2 exit criteria. The proposed values in sections 12.3 and 12.5 remain proposals until the stated owner/domain approval. All rows remain OPEN until their evidence is produced; editing this specification does not mark any row PASS.

| ID | Decision or invariant to close | Required exit evidence | Gate |
|---|---|---|---|
| TZ.01 | Choose the existing evidence authority when it can bind intent to the exact project, material/image digest, revision, object and geometry digest. If it cannot, design the smallest versioned extension with owner approval. Identify writers/readers, serialization, version fence, backward compatibility, recovery and review/export consumers. Do not add unversioned fields to strict v1 objects or infer intent from shape/tool alone. | A1 decision record and consumer map; A2 save/reopen proof against the exact revision. If no compatible persistence contract is approved, new creation tools remain unavailable. | A1 decision / A2 proof |
| TZ.02 | Treat geometry, applicable intent/evidence, dirty state and history as one draft mutation. Specify rollback behavior for validation, storage, cancellation and crash; preserve one Undo entry per committed operation and zero mutation for cancel/no-op/failure. | A1 mutation/transaction boundary; A2 failure-injection evidence for create, edit, reclassify, delete, undo/redo, save/reopen and rejected partial writes; compare geometry/evidence/revision/history before and after. | A1 contract / A2 proof |
| TZ.03 | Freeze the coordinate/raster convention and numeric acceptance before measuring approximation. ML.F03 proposes symmetric Hausdorff ≤0.5 px, IoU ≥0.98 and area error ≤2% for reference masks with at least 100 foreground pixels; small/thin/fragile regions require exact raster equality or reference-preserving RLE fallback. Failure means fallback or reject, never silent relaxation. | Owner-approved, versioned tolerance protocol; independent fixtures and expected outputs; recorded fallback/reject cases. Any post-result threshold change requires a full rerun. | A2 before fidelity qualification |
| TZ.04 | Reconcile the proposed ML.Q01–05 protocol with the existing authorized pilot: reuse its images/reference truth when comparable, or document why a separate baseline is required. Pre-register sampling/strata, blind reference and adjudication, paired workflow, primary quality/time metrics, confidence intervals and decision thresholds. The 120-image / 2 annotator / 1 adjudicator design is provisional until approved. | Owner/domain-approved protocol and pilot manifest/hashes; comparable baseline or a documented limitation; report per-stratum results and uncertainty. No claim beyond represented domains; insufficient sample is OPEN/INCONCLUSIVE. | A2 before data collection |
| TZ.05 | Set hard budgets for Lasso duration/raw samples/candidate bytes, preview and Semantic Map allocations, concurrent work, temporary memory and history/RSS. Keep existing ceilings (200 objects, 5000 polygon vertices, 50 history entries) unless separately approved; never silently truncate or exceed an allocation. Define cancel, timeout and overflow behavior. | Approved resource table tied to supported image sizes and hardware; p95 and peak-RSS measurements plus pressure/cancellation tests. Budget failure preserves the last valid draft and reports a reason. | A2 before tool exposure |
| TZ.06 | Define revision-bound coverage intent: WHOLE_DOMAIN or FOREGROUND_ONLY. Unknown, partial or stale areas stay IGNORE; they are never inferred as Background. Geometry/class/image mutations must atomically revalidate coverage evidence or invalidate it; conflicting classes block map/export until resolved. | A1 semantic truth table and mutation invalidation rules; A2 tests for create/edit/reclassify/delete/import/transform, stale evidence, cross-class conflict, IGNORE/Background and profile export block. | A1 contract / A2 proof |
| TZ.07 | Maintain one versioned Requirements Traceability Matrix for GEO, COCO, TAX, ML, ENG and tests. Each row records requirement ID, acceptance predicate, scope/profile, implementation owner/touchpoint, test and fixture, gate, evidence path/hash, exact SHA and PASS/FAIL/OPEN/BLOCKED status; N/A requires prior justification. Test/group counts are not additive coverage. | RTM created at A1 and updated at every gate; every in-scope requirement links to implementation or an approved non-code disposition, test, and exact-SHA evidence. | A1 artifact / continuous |

**Пакет конкретных решений для A1/A2 (не новые требования и не автоматически утверждённые параметры).** Цель — снять неоднозначности одним согласованием, а не открывать очередные этапы. Решения фиксируются в существующем ENG.R1–R2 документе с owner/domain approval, выбранным вариантом и доказательствами.

| Решение | Рекомендованный вариант / необходимая развилка | Что блокирует до согласования |
|---|---|---|
| TZ.01 | COCO external; canonical Polygon/RLE. Existing CV2D task facts — только для доказуемых coverage/completeness/negative facts. Проверить существующие revision/evidence writers/readers и strict keys. Если точный per-object intent/origin/native parameters не представимы, остановить зависимый функционал, представить минимальный versioned extension + fence/recovery impact, не создавать таблицу без решения владельца. | A1 exit, зависимая персистентность intent, новые creation tools/profile admission |
| TZ.02 | Один существующий Canvas/history owner; draft mutation: validate all → one coherent commit/signal; cancel/no-op/validation failure не изменяют состояние; durable Save atomic. После committed write + reload failure блокировать старый редактор и восстановиться из сохранённой ревизии; не выдавать это за rollback committed write. Контракт dirty/evidence, Undo/Redo и crash recovery утверждается в A1 и доказывается в A2. | A1 contract и A2 proof |
| TZ.03 | Принять к отдельному согласованию ML.F01–05: exact XOR=0; для reference ≥100 px Hausdorff ≤0.5 px, IoU ≥0.98, area error ≤2%, topology preserved; small/thin/fragile — exact raster или reference-preserving RLE/reject. Candidate thin rule: компонент с пустой эрозией 3×3 либо изменением topology, foreground 8/background 4. Утвердить независимый raster/boundary oracle до измерений. | Affected fidelity evaluation / A2 |
| TZ.04 | Согласовать ML.Q01–05: существующий authorized pilot или обоснованный отдельный baseline, provisional 120 real images / 2 independent annotators / 1 adjudicator, representativeness + permissions, paired counterbalanced design, 0 critical semantic errors, proposed quality noninferiority margin 0.02, ≥15% median active time reduction in target scenarios, 95% group bootstrap CI. Domain floors/primary metrics/sample suitability approved before collection. | Human protocol before evaluation; actual evidence D1/D3 |
| TZ.05 | Согласовать численные budgets §8/ENG.U03 и candidate protocol ниже, с preflight/cancel/overflow и замерами на утверждённом host. Не расширять existing limits. | Affected resource measurement / A2 / tool exposure |
| TZ.06 | WHOLE_DOMAIN только exact-revision coverage authority; FOREGROUND_ONLY → outside IGNORE; same-class union; cross-class conflict blocks; invalidate/revalidate on mutation; no inferred background/negative. Утвердить truth table и invalidation/ownership matrix существующего Task Policy; тесты A2. | A1 semantic decision и A2 proof |
| TZ.07 | Единственная существующая RTM + статус реализации отдельно от qualification и DONE по §7.1; не создавать новый источник истины. | Актуальная 85-row reconciliation и A1 exit |

**TZ.05 candidate resource protocol (из существующего ENG.R1–R2, требует отдельного утверждения; не enforcement):** существующие 60,000,000 pixels / 200 objects / 5000 vertices per polygon / 50 history entries не расширяются. Proposed Lasso: 10,000 raw samples, 60 s, 5000 accepted polygon vertices, 256 KiB serialized candidate including metadata; RLE fallback only within applicable existing limits; reject overflow without mutation. Heavy overlay: ≤1 current worker, preflight output+decode+display+scratch, candidate 512 MiB incremental operation budget; no full image work in paint/move. History: candidate 256 MiB serialized geometry/evidence within 50 entries, approve overflow behavior before implementation, preserve valid undo/redo. Reference host candidate 16 GiB RAM; incremental geometry-only peak RSS ≤768 MiB (excluding AI), preview/paint p95 ≤33 ms, input-to-visible p95 ≤100 ms; retain all §8 targets, measure cold/warm baseline nonregression, actual CPU/OS/DPR/resolution. At 60MP uint16 output + uint8 support + RGBA display already ~400.54 MiB before copies/scratch; reject or bounded/viewport rendering when budget cannot be met. Record actual hardware, repetitions, sampling, allocation proof and raw results before qualification. These proposals do not change the current brush cap or actual storage/resource limits.

**Specification Freeze condition:** one owner decision record for remaining choices, domain approval where required, each decision mapped to original TZ ID and applicable entry/exit. No need for a new version per defect; after decisions are recorded, freeze the specification and carry out §7. Do not mark acceptance predicates PASS on document approval. This edition does not assert that the physical intent contract, numeric budgets or human protocol are already approved.

ENG.G01–03, ENG.U01–03 and ENG.S01–04 form 10 engineering control groups, all required where applicable; the 12 risk dispositions and 7 audit findings are independently traceable, not additive test counts. Gate D1 can be reported independently but cannot waive D2/D3. External CV2D exporter and other P0 remediation remain prerequisites for affected capabilities and final admission, not a blanket block on A1 design. No new feature or contract code in this document-only amendment.

**Approval decisions:** minimal common lifecycle helpers and separate selected-object preview computation are recommended design, not mandated file/class architecture; C/L/O shortcuts, 4 logical px drag threshold and new IDs are proposals pending inventory; exact sample/memory budgets, fidelity thresholds and intent persistence contract must be approved before feature exposure. No actual runtime tests, migrations or implementation were performed during this audit.

### 13.8. Owner-approved dependency-aware execution (v1.5, retained in v1.6)

Decision date: 17.12.2026. Historical source review baseline: `019932d26fbd7138920b0f8da1fbadfa0b6f0934` (not admission SHA). The owner accepted the two-track order and preservation of every final requirement; the normative sequence and controls are now consolidated in §7. This supersedes conflicting blanket A0/Feature Freeze sequencing statements, not safety, semantic, compatibility or release predicates.

Independent corrections on either track and A1 design/inventory are allowed now. A0-G exit remains prerequisite for A1 exit and dependent runtime work. TZ.01/.02/.06/.07 decisions and consumer inventory are required at A1; TZ.02–.05 proof/protocol/budget and parity are required at A2. Geometry may use existing storage/review only; any authority, schema, format, compatibility or operation-set recovery change requires corresponding Foundation gates and separate owner approval. Completed CAS cutover, full six-profile export, near-duplicate clearance and completed human pilot are not blanket prerequisites for independent geometry design/implementation; mandatory wherever affected and at D3. Human protocol approved before evaluation; actual human evidence at D1/D3. No automatic segmentation admission from approximate shapes, no tool exposure before its own gate, no export/training/LIVE/production admission from development alone.

One repo, main only, scoped commits and non-force lease. No new tables, API, DTO, model, schema version or dependencies authorized by this sequencing decision. R8/R9 and CAS-primary activation remain outside geometry scope. A0-F remains OPEN until actual Foundation closure. This is not independent technical qualification.

### 13.9. COCO-first geometry authority refinement
Owner direction 17.12.2026: COCO remains the external standard; existing Polygon/RLE remains the canonical local representation. Use existing CV2D revision-bound task facts for object completeness, semantic pixel coverage and task-specific negative/condition decisions. Do not create duplicate coverage authority or treat a tool type, polygon vertex count, RLE or task profile as proof of precise segmentation or origin. Bounding-only geometry cannot automatically be exported as ground-truth segmentation; standard COCO bbox remains axis-aligned XYWH; OBB is an explicit profile conversion. Existing strict COCO/CV2D, taxonomy, review and storage contracts remain unchanged. A new physical evidence table is not approved: inventory existing compatible mechanisms first; if a required per-object intent/origin or native parameter cannot be represented, document the minimal versioned extension and affected fence/recovery/readers/writers for separate approval. No hidden fields or silent semantic weakening. This refinement does not close TZ.01/.02/.06, ML.G01, ENG.09/.10, A0-G or A1/A2; existing capability corrections may proceed independently under §13.8. No new tool activation, format migration or training/export admission from this decision.
