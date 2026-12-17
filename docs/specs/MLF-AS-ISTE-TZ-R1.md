# MLF-AS-ISTE-TZ-R1 — Intelligent Semantic Territory Editing
## Техническое задание v1.2 — Consolidated Specification & Architecture Review

| Атрибут | Значение |
|---|---|
| Продукт | ML Factory Annotation Studio Universal2D |
| Документ | MLF-AS-ISTE-TZ-R1 |
| Версия / дата | 1.2 / 17.12.2026 |
| Предыдущая редакция | v1.1, 0af0391ba0fa8e5755383b20e83d50b6515fda78; v1.0 b21f896ce7b42f90242e8c166b94d8936a0a8b8f |
| Изменения v1.1 | §6.1–6.6: действующий AI portfolio, 12 подчинённых integration requirements, модель-neutral proposal/acceptance, fidelity, provenance, capability/resource gates; 16 функциональных IDs и порядок §11 неизменны |
| Изменения v1.2 | §2.1, уточнённые §3, §6.5/6.7, §7–12 и §15: формальная семантика, закрытие противоречий проекта, acceptance matrix, границы нерешённых контрактов |
| Статус | REVIEWED DRAFT / FREEZE CANDIDATE — DEC.01–06 OPEN; не implementation admission |
| Базовый контракт | [MLF-AS-GEO-PORTFOLIO-TZ-R1.md](MLF-AS-GEO-PORTFOLIO-TZ-R1.md), v1.6, main 450a2a14c6652be97528a99d82155ea946bf05a7 |
| Инженерный baseline | a672c22ec9af02913bf8ff84c23f639688a94c92; [ENG.R1–R2](MLF-AS-GEO-PORTFOLIO-ENG-R1-R2.md) |
| Область | 2D Semantic Segmentation, явная применимая exclusive policy |
| Допуск | DESIGN ONLY / IMPLEMENTATION HOLD; D1 Geometry не закрыт |

## 1. Цель и границы

ISTE — специализированное поведение существующего редактора, позволяющее создавать и изменять территории взаимоисключающих классов без двойной принадлежности пикселя, с точной общей границей, управляемой передачей территории и подтверждением полуавтоматических предложений.

Ценность: предотвращение ошибок вместо их поздней диагностики, сокращение повторной ручной работы, повышение качества целевых масок. Нулевая конфликтность — структурный инвариант, но не доказательство правильного класса или качества относительно изображения.

В scope: 16 возможностей ISTE.01–16, существующие инструменты Polygon, Brush/Eraser, Freehand, AI-assisted region creation/refinement, взаимодействие с mlH915, read-only Semantic Map, единый Draft/History/Save, Quality Control и проверка совместимости существующего экспорта.

Вне scope: Universal3D, panoptic, Keypoints, Polyline, новые ML-модели, автоматическое обучение, новый Canvas, отдельная база, новые сервисы, API/DTO/форматы без отдельного решения, глобальный запрет пересечений для всех ML profiles, редактирование Approved/locked объектов. Video frames не допускаются автоматически: отдельная оценка временной согласованности и существующих ограничений материала. Никакой LIVE/production/training admission из публикации ТЗ.

Текущий Geometry Feature Freeze не расширяется этим документом. До закрытия ENG.RQ и D1, применимых Foundation P0 и отдельного решения владельца разрешены проектирование и инвентаризация, не разработка ISTE runtime. Если D2/D3 ещё не допущены, ISTE не может их обходить или задерживать по умолчанию: решение о последовательности после D1 фиксирует владелец.

## 2. Термины, источники истины и активация

- Domain D — множество пикселей исходного канонического изображения в выбранной задаче, размеры W×H; ROI ограничивает операцию, но не меняет D или coverage.
- Territory — занятая региональной геометрией поддержка конкретного класса; не новая сущность хранения и не синоним object instance.
- A_c — объединение точных поддержек объектов класса c. Same-class overlap допустим; сам факт объединения карты не сливает объекты.
- U — union занятых региональных пикселей; B — подтверждённый background по существующей authority; I — IGNORE (неопределённость/отсутствие подтверждённого supervision). Conflict — отдельная диагностика, не третий обучающий класс и не автоматический IGNORE для обхода блокировки.
- Semantic Map — read-only производное представление. ISTE — явно выбранное поведение редактирования через существующие Canvas/Inspector/Task Policy. Вход в режим, смена overlay, просмотр или экспорт сами по себе никогда не изменяют объекты.
- Canonical authority: Polygon / Mask RLE, immutable revision, mlH915 category_code и pinned taxonomy, exact-revision CV2D Task Evidence и Geometry Intent. Карта индексов производна, class rank стабилен в рамках frozen mapping; display label/color не являются идентичностью.
- Geometry Intent не выводится из формы, инструмента, количества вершин или RLE. AXIS_ALIGNED_BOUND, ORIENTED_BOUND, APPROXIMATE_REGION, UNKNOWN не становятся REGION_CONTOUR после вычитания, snap или AI.
- Политика ISTE должна быть явно совместима с SEMANTIC_SEGMENTATION и взаимоисключающим набором категорий. В R1 предлагается один exclusive domain для всех допустимых region классов этой задачи; class-specific precedence/group hierarchy не вводить до отдельного согласования. Если один материал используется одновременно в instance/detection и semantic, нельзя тихо разрушать корректные instance-объекты: режим блокировать, пока не доказана совместимость общего canonical draft с обеими задачами.
- На момент проектирования отсутствует утверждённый ISTE policy field. Сначала проверить существующие policy/intent/evidence контракты. Если они недостаточны — представить минимальное versioned изменение, reader/writer inventory, migration/fence/restore/export impact для решения владельца. Не активировать через environment flag или неверсированный JSON.

| Профиль | Поведение ISTE |
|---|---|
| Classification | N/A |
| Object Detection | Без изменения допустимых пересечений |
| Instance Segmentation | Перекрытие instances допускается существующей политикой; ISTE не включается глобально |
| Semantic Segmentation | Только явная mutually exclusive policy |
| Anomaly Detection | Не включается в R1; отдельное решение |
| Oriented Bounding Box | Без запрета пересечения рамок |

### 2.1. Scope, authorization and semantic truth

Source review 0af0391ba0fa8e5755383b20e83d50b6515fda78: build_policy/verify_policy в backend/studio/cv2d_task_policy.py формируют и сверяют canonical policy, semanticPolicy=UNION_REJECT_IGNORE_V1; это правила вычисления карты, НЕ разрешение ISTE на перераспределение геометрии. Semantic facts принимают строго единственный pixelCoverage (FOREGROUND_ONLY/WHOLE_DOMAIN/UNKNOWN), не per-pixel IGNORE mask. Нельзя дописать произвольное поле к текущему canonical policy или интерпретировать текущий semanticPolicy как разрешение Transfer.

Рекомендуемый минимальный scope для DEC.01: ровно одна опубликованная current SEMANTIC_SEGMENTATION policy для редактируемой области, DRAFT, точная идентичность материала/таксономии/политики и все canonical objects в допустимом class scope. При одновременной другой geometry-dependent policy, нескольких semantic domains, out-of-scope object, unknown/approximate/bound-only object или непроверенной revision binding — отказ в обычной ISTE мутации; допускается read-only диагностика и существующее явно разрешённое уточнение исходных claims вне ISTE до достижения eligibility. Не превращать bounding geometry в region ради разрешения конфликта. Scope не определяется видимостью объектов, цветом, текущим выбранным классом или overlay. Материальная classification может сосуществовать только если её инварианты и evidence revalidation доказаны; иначе deny. Ни один существующий writer не получает исключения из этого правила.

Политика операции и её версия требуют решения владельца: переиспользование текущего контракта только после доказательства выразимости и авторизации; иначе предложить минимальную версионную модификацию с compatibility/fence. Пользовательский переключатель Protect/Transfer управляет поведением, но не является authority. Отзыв/смена policy, taxonomy, role или revision инвалидирует pending proposal. Не использовать глобальный запрет пересечений для других профилей.

## 3. Математические инварианты (нормативные кандидаты)

Координаты и растеризация наследуют согласованный Universal2D pixel-edge convention, размеры и порядок RLE. Независимый oracle фиксируется до измерений. Для каждой принятой операции:

1. A_c ⊆ D; для любых разных c,d в exclusive domain: A_c ∩ A_d = ∅. Проверка выполняется на каноническом растре, а не по bbox или экранному overlay.
2. Protect: кандидат N класса k становится N' = N ∖ union(A_c, c ≠ k); при редактировании исключить из препятствий собственный старый объект, но не другие объекты разных классов. Protected/locked geometry сохраняет bytes; для locked same-class объекта допустимо только добавление отдельной геометрии без изменения защищённого объекта, если policy допускает.
3. Transfer: T — явно подтверждённая добавляемая поддержка класса k; P — union защищённых/недоступных пикселей; T' = T ∖ P. Для каждого unlocked объекта чужого класса M_i' = M_i ∖ T'. При создании нового объекта его support T'; при передаче в существующий объект target support M_t' = M_t ∪ T' (target не заменяется T'). Все прочие объекты того же класса неизменны. Union после Transfer равен U' = U ∪ T'; чистое перераспределение требует T' ⊆ U, тогда U'=U. При уменьшении target использовать явный Shrink/Erase/Shared, не скрытую замену. Полностью поглощённый объект: Preview deletion, отдельное подтверждение и проверка ссылок/attributes; иначе deny всю операцию. Если T' пусто — no-op без изменения истории. Protected target всегда deny; protected donor bytes неизменны. Same-class объекты не объединять без Merge.
4. Shared Boundary: R2 — ровно два выбранных редактируемых объекта разных классов, локальный corridor R внутри подтверждённого union S. A'∪B'=S=A∪B, A'∩B'=∅, supports вне R неизменны (сериализация затронутого RLE может измениться); защищённые/незатронутые объекты byte-identical. Если в R есть третий класс или support невыбранного объекта, включая same-class, и нельзя доказать отсутствие воздействия на него, отказ; triple junction не входит в R2. Нельзя присваивать пиксели вне S, опустошать выбранный объект или создавать новую identity через Shared; отдельная явная операция.
5. Nested: внутренний регион передаёт только подтверждённые пиксели из внешнего; результат внешнего имеет hole или отдельные components; не сохранять перекрывающиеся полигоны как доказательство отверстия.
6. Для каждой успешно построенной conflict-free semantic map A_c, B, I попарно не пересекаются; union покрывает D. Если valid WHOLE_DOMAIN evidence и нет локальной неопределённости: B=D∖U, I=∅; FOREGROUND_ONLY: B=∅, I=D∖U; UNKNOWN/stale: B=∅, outside U=IGNORE, допустим только diagnostic preview, обучение блокируется. Для R1–R4 любая эффективная мутация снимает старое WHOLE_DOMAIN/negative/review подтверждение; сохраняем conservative draft, не переносим подтверждённый фон автоматически на новую ревизию. Новый WHOLE_DOMAIN только отдельным человеческим подтверждением после изменения и актуальной policy. Локальный IGNORE одновременно с WHOLE_DOMAIN не выражается текущими facts; R5 либо доказанная совместимая representation, либо минимальный versioned contract, либо HOLD. Не подменять локальный IGNORE фиктивным классом или скрытым маскированным полем. Все IGNORE и unresolved conflict не допускаются к training.
7. Shared/Transfer сохраняют union внутри соответствующей ранее размеченной области; Protect не обещает заполнение неизвестной территории. Искусственные щели запрещены только на подтверждённой общей границе; реальные gaps и IGNORE разрешены. Gap Repair не заполняет фон или неопределённость автоматически.
8. Для точных set operations обязательны XOR=0, area/count equality и отсутствие потерянных components/holes относительно независимого ожидаемого растра. Polygon разрешён только если обратная растеризация даёт тот же результат; иначе lossless RLE или reject. Не ослаблять fidelity ради скорости.
9. Не создавать пустой объект, не обрезать молча выход за D, не менять ID/category/attributes/provenance незатронутых объектов. Удаление и замена identity явно отображаются и соответствуют существующим правилам.
10. Conflict на входе (historical/imported): обычный ISTE commit блокируется, если весь exclusive domain не удовлетворяет инвариантам. R1 разрешает explicit repair через Protect/Transfer только если итоговый полный domain становится conflict-free; никаких промежуточных частично исправленных ISTE commits. Если конфликтов несколько и одна допустимая атомарная операция не может устранить их все, оставить диагностику и существующий отдельный согласованный legacy correction route, не активировать ISTE. Вход/открытие/экспорт никогда не чинят данные автоматически. FIRST_CONFLICTING_PAIR pixelCount — размер конкретной пары, не глобальный conflict count; для полной статистики нужен независимо квалифицированный bounded computation, иначе UI показывает только first pair.

### 3.1. Operation truth table (proposed for DEC.02/.04)

| Операция | Результат на pixel support | Identity / deny |
|---|---|---|
| Protect create / replace | N' = N ∖ foreign ownership; для replace также освобождается old target support вне N' | Create new ID; replace сохраняет ID; пустой результат no-op, не delete; freed pixels unknown |
| Transfer create / add | Donors subtract T', target create T' или add union T'; U'=U∪T' | Donor IDs unchanged, empty donor deletion only with explicit consent and reference check |
| Nested | Transfer inside selected donor; outside donor support deny in nested-only operation | Exact RLE for holes/disconnected; no implicit merge |
| Shared | Partition fixed S inside R; exact union and exclusivity | Two nonempty targets, no other object modifications |
| Magnetic | Candidate snap in approved corridor; then same Protect/Transfer rules | Snap alone never commits; no auto transfer |
| Merge | Union of selected same-class supports | Explicit survivor ID; attributes must be identical or existing approved resolution; references verified; else deny |
| Split | Nonempty pairwise disjoint parts covering old support; class assignments explicit | Existing approved identity/attributes rule; no ID remapping implicitly; otherwise deny |
| Expand / Shrink | Expand via bounded candidate then Protect/Transfer; Shrink support subset | Released pixels unknown; pure class reassignment via explicit Transfer |
| Gap repair / Fill / Partition | Explicit finite ROI and proposed target labels; no unexplained loss/growth of fixed support | Confirm; unresolved pixels follow supported IGNORE or deny; no background inference |

Exact zero-op is equality of geometry + intent + pending evidence + coverage state (not only equal area). For unchanged object preserve canonical bytes/ID/attributes; changing a class never preserves stale evidence by default. No automatic deletion on full clipping, no artificial gap on confirmed shared boundary, and no obligation to fill unknown areas. Candidate formulas use discrete canonical raster; numerical thresholds for snapping/edge matching remain DEC.04, not invented during implementation.

## 4. Функциональный реестр (16/16; единственные идентификаторы объёма)

P0 — минимальный функциональный допуск R1; P1 — расширение после R1; P2 — полуавтоматические предложения после соответствующих гейтов. Приоритет не отменяет обязательные критерии принятого этапа. Все строки OPEN.

| ID | Возможность | Поведение / ограничения | Приоритет | Этап |
|---|---|---|---|---|
| ISTE.01 | Exclusive Pixel Ownership | Политика, pixel-level preflight и postcondition, cross-class intersection=0, сохранение legacy conflict diagnostic | P0 | R1 |
| ISTE.02 | Protect Existing | Default; новая/изменяемая региональная маска ограничивается существующими классами, exact Preview; полный clip → no-op | P0 | R1 |
| ISTE.03 | Territory Transfer | Явный transfer, preview affected IDs/pixels, atomic multi-object update, protected/locked неизменны | P0 | R1 |
| ISTE.04 | Nested Territories | Вложение через Transfer/Mask Difference, hole и disconnected support сохраняются RLE | P0 | R1 |
| ISTE.05 | Shared Boundary | Локальное двустороннее перемещение границы; union preservation; без третьего класса и выхода за corridor | P1 | R2 |
| ISTE.06 | Magnetic Boundary | Временное snap-предложение к достоверной соседней границе; порог по утверждённому screen/image protocol, отмена/disable; не захватывать чужие пиксели без transfer | P1 | R2 |
| ISTE.07 | Smart Semantic Brush | Одна кисть/eraser, режимы Protect/Transfer, snap/edge-aware только после соответствующего гейта; release=one mutation; erase → unknown если не доказан BG | P1 | R2 |
| ISTE.08 | Boundary Gap Repair | Поиск узкого gap, предложение только в выбранной области; явно распределить или сохранить IGNORE; no auto fill | P1 | R3 |
| ISTE.09 | AI Boundary Refinement | Существующие AI/Contrast Contour, локальный corridor, фиксированные внешние границы, preview/confirm; CPU/ONNX только admitted portfolio | P1 | R4 |
| ISTE.10 | Uncertainty Zone | Явно освобождаемую область переводить в неподтверждённую/IGNORE по существующей authority; не создавать фиктивный класс; WHOLE_DOMAIN требует пересмотра; если контракт не выражает локальный IGNORE, функция HOLD | P1 | R5 |
| ISTE.11 | Seed-Based Partition | Маркеры классов и ROI, существующие Watershed/GrabCut или иной уже допущенный kernel; однозначные seeds, deterministic ties или IGNORE, proposal only | P2 | R4 |
| ISTE.12 | Smart Fill | Заполнение только ограниченной замкнутой/подтверждённой территории по seed; open boundary → reject или manual proposal; no automatic BG | P2 | R4 |
| ISTE.13 | Territory Merge | Выбранные объекты одного класса; exact union, совместимые attributes/intent, сохранение identity по существующей policy; иначе deny | P1 | R3 |
| ISTE.14 | Territory Split | Явный cut/region assignment; исходный union сохраняется; пустые части deny; новые IDs и attributes согласно действующему контракту | P1 | R3 |
| ISTE.15 | Smart Expand | Морфологическое предложение в заданном ROI/лимите, Protect либо явно Transfer; без принудительного полного покрытия | P1 | R3 |
| ISTE.16 | Smart Shrink | Сокращение в утверждённых пределах; freed pixels остаются unknown или явно передаются; не превращаются в BG по умолчанию | P1 | R3 |

## 5. GUI и пользовательские сценарии

Один существующий Canvas и toolbar, без отдельного редактора. В существующем Inspector/контекстном меню разместить компактный режим Territory behavior (Normal / Protect / Transfer; последующие возможности по допуску). Normal сохраняет действующее поведение вне exclusive policy; внутри активной exclusive policy нельзя отключить инвариант. Smart Brush не дублирует Brush/Eraser. Semantic Map read-only, выбор объекта может вернуть в Polygon/region edit. Иконки, tooltip, accessible name, существующие shortcuts, disabled feedback, Light/Dark, 1280×800, 1440×900, DPR2; новые shortcuts согласовать на отсутствие коллизий.

До Commit показать candidate, clipped/transfer pixels, исходную и итоговую поддержку, affected objects/classes и reason при отказе; для multi-object transfer/split/merge — явное подтверждение. Прозрачность overlay/hidden не изменяет семантику. Locked или Approved не обходятся через кисть, AI, скрытие, shortcut, прямой handler. Cancel/Esc, смена материала/класса/таксономии/zoom context и потеря focus/capture не публикуют stale результат; pan/zoom не изменяют канон.

Territory Inspector: точные counts/percent для каждого класса, union, confirmed BG, IGNORE, conflict first pair (global count только при независимом полном вычислении), coverage denominator W×H, supervised=(union+BG)/|D| только при валидной conflict-free map; при UNKNOWN отмечать diagnostic, не training-admitted coverage. Пустая или invalid map показывает статус недоступности, не фальшивые 0 conflicts. Показывать 100% coverage только при фактическом подтверждённом покрытии. Proposed/committed статистика разделена. Проверка authority до отображения чувствительного результата и до принятия действия.

Основные user journeys: U01 рисование B поверх A → clip без изменения A; U02 явная передача → атомарное изменение A/B; U03 вложение → hole; U04 общая граница → union без gap; U05 magnetic snap → точный preview; U06 кисть/AI → те же guards; U07 legacy conflict → explicit repair/отказ; U08 отмена/locked/stale → no mutation; U09 Save→Close→Reopen→Re-edit; U10 export/review → exact revision и отказ при неподходящей policy; U11 unknown gap → сохранить IGNORE; U12 multi-class seed → предложить, подтвердить или отменить.

### 5.1. R1 closed mutation surface

Для R1 применить общую policy guard на уровне существующей mutation authority и durable writer, не только кнопок. Existing DRAW/AI creation routes, edit/replace, reclassify, erase/delete, Brush, vertex, morphology, separation, import/rebind, augmentation, undo/redo, direct API/handler: каждый маршрут получает disposition SUPPORTED (exact contract + tests), READ_ONLY, или DENIED (UI + direct + persistence). Неподдерживаемые в R1 функции, включая обычный Brush/vertex route, если не доказан безопасный Protect, блокируются внутри активного ISTE scope до своего этапа; вне ISTE поведение прежнее. R1 не обещает новые режимы R2–R5. Disable ISTE не может позволить обход активной exclusive policy; выход из режима просмотра не меняет authority. Legacy non-ISTE workflows не получают новый глобальный запрет. Reopen/restore повторно валидируют policy и eligibility. Save не принимает незаявленные обходные изменения. C01–C44 + indirect inventory должен покрыть эту поверхность перед A0 exit.

## 6. Инженерная архитектура и контракты

Существующий маршрут:
Manual/AI proposal → existing context guard → territory mask operation → canonical validation → exact pixel invariant → one Unified Draft mutation → one History entry → existing versioned Save → revision-bound evidence → read-only derived map/QC → existing Review/Export admission.

Предпочесть чистые операции в существующем backend/studio/cv2d_geometry.py и общую мутацию Canvas в desktop/app.py, существующий Qt worker и cancellation. Не создавать новый модуль/компонент без доказанного разделения ответственности; имена файлов — ориентиры для аудита, не предписание новой структуры.

Вход вычисления: материал/изображение digest, W/H, project/user, revision, draft epoch, selected target IDs, pinned taxonomy/policy digests, applicable profile, geometry/intent/evidence snapshot, protected flags, candidate, ROI, operation kind и параметры. Выход — transient validated proposal с exact affected IDs, before/after digest/counts, warnings и reason; не новый persisted DTO. Context revalidation перед preview publication и commit обязательна. Не хранить вторую ownership map как authority.

Raster plan: ограничить ROI по проверенным bbox и пересечению, декодировать/вычислять bounded tiles/region buffers с корректными координатами/halo, если это допускает lossless backend. Не предполагать, что RLE partial decode реализован. При отсутствии безопасного bounded algorithm отказать до allocation. Не кэшировать десятки full-resolution масок; отмена между tiles/chunks. Exact global postcondition для затронутых областей и всех потенциально пересекающихся объектов, включая hidden.

### 6.1. Existing AI Portfolio — точный продуктовый allowlist

Сверено с backend/studio/segmentation_registry.py, segmentation.py, desktop/sam_process.py, desktop/app.py, desktop/client_shell.py, backend/studio/roi_inference.py и ai_provenance.py на b21f896ce7b42f90242e8c166b94d8936a0a8b8f. Это source review, не текущая фактическая квалификация ISTE. Источник допуска — активный registry, проверенная поставка и соответствующий exact-SHA gate, не факт наличия класса/весов в исходниках.

| Engine / kernel | Registry ID / маршрут | Capabilities baseline | ISTE integration |
|---|---|---|---|
| SAM 2.1 Tiny ONNX FP32 | sam21-tiny-onnx-fp32 | Point/box, refinement, ≤256 points | R1 Protect/Transfer proposal; R4 boundary refinement |
| SAM 2.1 Small ONNX FP32 | sam21-small-onnx-fp32 | Point/box, refinement, ≤256 points | R1 Protect/Transfer proposal; R4 boundary refinement |
| EfficientSAM FP32 ONNX | efficientsam-fp32 | Point/box, ≤6 points; native refinement=false | R1 Protect/Transfer proposal; повторный predict только по поддерживаемым prompts |
| GrabCut CPU | grabcut | Point/box, ≤256 points; native refinement=false; без weights | R1 Protect/Transfer proposal; R4 локальное уточнение при подходящем контракте |
| Watershed CPU | существующий classical kernel, не отдельная learned engine registry entry | Seed/region separation, квалифицировать multi-class semantics отдельно | R4 Seed-Based Partition / Smart Fill при применимости |
| Contrast Contour / morphology | существующие geometry/refinement routines, не AI-модели | Explicit ROI/corridor, proposal, bounded operation | R3 morphology; R4 boundary refinement |
| SAM 2.1 Tiny Video ONNX | sam21-tiny-video-onnx | Отдельный temporal contract | FUTURE, не входит в ISTE.R1–RQ v1.1 |

Текущие registry pins (reference snapshot): Tiny manifest cff8c857f57de80d735454ee76a1c667d53d7a78b3ff81e3b717e1e1b4a1a7bd; Small manifest 64f2f669267e6f60c8be0879eba0f30f87d7583b13fbd8ba499185e333862302; EfficientSAM weight 4eb496e0a7259d435b49b66faf1754aa45a5c382a34558ddda9a8c6fe5915d77. Веса не копировать в ТЗ как runtime authority: проверить существующий trusted registry/manifest, model variant и фактические bytes перед допуском. GrabCut/Watershed/Contrast — фиксировать существующую версию реализации/параметры и applicable runtime fingerprint, не выдумывать weight SHA.

EfficientSAM INT8 (retired, source-only reference), MobileSAM, legacy Torch reference tiny/small, SAM3 concept route, EdgeTAM и любые новые модели не входят в ISTE. Не удалять historical registry/provenance entries, не возвращать исключённые модели, не расширять model-manager downloads или зависимости. Отдельный video path не изменяется. Обычная AI-разметка вне ISTE сохраняет существующее поведение.

### 6.2. Подчинённые AI integration requirements

Эти 12 идентификаторов — детализация существующих ISTE.01–16, не дополнительные функции и не новая дорожная карта. Все OPEN. P0 для соответствующего этапа; P1 не разрешает отложить обязательную защиту любой уже доступной операции.

| ID | Требование | Parent / этап | Приёмка | Priority |
|---|---|---|---|---|
| ISTE.AI.01 | Existing Model Portfolio Integration | .01–.04 / R1 | Actual 4/4 engine paths из §6.1; registry/weight/capability deny; classical kernels только по своему этапу | P0 |
| ISTE.AI.02 | Unified AI Proposal Contract | .01–.04 / R1 | Reuse immutable Proposal/ImageIdentity/Prompts; transient ISTE context; no alternate writer | P0 |
| ISTE.AI.03 | AI Exclusive Ownership Enforcement | .01/.02 / R1 | Post-constraint exact mask, cross-class overlap=0; locked/hidden/legacy/mixed-profile tests | P0 |
| ISTE.AI.04 | AI Protect / Transfer | .02–.04 / R1 | Clip or explicit transfer; prompt validity after clipping; exact preview, atomic affected objects | P0 |
| ISTE.AI.05 | AI Shared Boundary Refinement | .05/.09 / R4 | Local corridor and union conservation, fixed protected boundaries, no third-class overwrite | P1 |
| ISTE.AI.06 | AI Multi-Class Partition | .11/.12 / R4 | Explicit class seeds, deterministic tie/IGNORE or deny, no auto BG, exact partition | P1 |
| ISTE.AI.07 | AI Uncertainty Diagnostics | .10 / R5 | No calibrated-class-confidence claim; explicit confirmation; existing coverage authority or HOLD | P1 |
| ISTE.AI.08 | Model Provenance & Revision Evidence | .01–.04 / R1; affected later | Exact input/raw/constrained/accepted identities; model fingerprint/prompts/ROI; approved evidence mapping; atomic save/recovery | P0 |
| ISTE.AI.09 | Independent AI Mask Fidelity | .01–.04 / R1; affected later | Independent postprocessing oracle, XOR=0 for exact set ops, model parity separately, no quality inference | P0 |
| ISTE.AI.10 | Actual CPU / ONNX Qualification | .01–.04 / R1; affected later | Actual engines, pinned model bytes, 3 OS, applicable prompt capabilities; no stub/fallback counted as model PASS | P0 |
| ISTE.AI.11 | Manual Fallback | .01–.04 / R1; affected later | Explicit user choice; existing manual tools retain policy; failure/cancel no publication | P0 |
| ISTE.AI.12 | AI Resource & Cancellation Governance | .01–.04 / R1; affected later | Existing serialized subprocess/worker, memory preflight, stale/cancel rejection, separate AI and geometry RSS/timings | P0 |

### 6.3. Model-neutral lifecycle and prompt semantics

Existing Model Manager → verified registry/adapters → SamProcess or existing classical worker → immutable raw Proposal → full canonical coordinates / ROI restoration → ISTE constraint calculation → exact final preview + affected object diff → explicit human confirmation → common validated draft mutation → existing atomic Save/Revision/Evidence → derived Semantic Map. No second AI adapter layer, no model-specific territory rules, no model-owned classes.

Reuse ImageIdentity(asset_id, sha256, revision, width, height), Prompts(points, box), Proposal(image, proposal_id, category, counts, model, model_sha256, score). Existing Proposal is raw inference authority only. Carry required ISTE operation context transiently via existing lifecycle: draft generation/identity, taxonomy/policy/mapping digests, selected category, target and affected IDs, protected state, operation mode, ROI, raw mask identity, constrained result identity. Do not mutate frozen Proposal or replace its mask/score while retaining its original inference identity. Do not invent persistent fields without approved versioned contract.

Raw mask must pass actual adapter identity, dimensions, canonical pixel mapping, nonempty RLE and existing require_consistent_proposal. Use existing roi_inference crop_input/restore_proposal and evidence; box prompt alone is not a guaranteed hard ROI boundary. Explicit ISTE operation ROI/corridor is a hard constraint after restoring canonical coordinates. Validate same identity and category, current scope and policy before displaying proposal and again before confirmation/publication, including after nested modal or worker completion.

| Prompt / operation | Required behavior |
|---|---|
| Positive click | Selected class assigned by human; resulting accepted mask must contain each positive point |
| Negative click | Accepted mask excludes each negative point |
| AI Box | Candidate region only; not a verified bounding-only annotation nor implicit full box fill; hard clip only by explicit ROI |
| Protect | Compute exact difference from other exclusive classes, include hidden; never change existing object; empty output deny/no-op with reason |
| Transfer | User explicitly selects Transfer and confirms exact affected objects/pixels, protected pixels untouched; no silently enabled transfer by AI |
| Post-constraint prompt conflict | If clip removes a positive point, or final result violates negative point, reject candidate; show reason and offer new prompts/manual/explicit permitted transfer; never silently drop point or promote score |
| Unsupported capabilities | Disable/refuse before worker, preserve draft; no seventh or later point accepted for EfficientSAM; no fake native refinement for unsupported engine |
| Model/worker failure | No mutation or revision; retain valid prior draft, manual route remains available where otherwise allowed; engine fallback only explicit, recompute and identify new proposal |

Geometry Intent: human-selected applicable region operation may create a candidate REGION_CONTOUR claim only through the existing approved intent vocabulary and review contract. A bound/approximate/unknown object is not promoted by clipping, model confidence, RLE conversion or automatic refinement. Existing accepted region truth is not certified by SAM.

### 6.4. Semantic Boundary Intelligence (reuse, not new models)

AI Protect and AI Transfer are R1 behavior of existing point/box tools. Shared Boundary Refinement is R4, consumes R2 shared boundary semantics: explicit corridor within fixed selected union; proposes assignment of pixels to existing classes, keeps outside and locked geometry unchanged; third class/triple junction deny unless already qualified. Compare exact before/after union; avoid independent contours that produce gaps. Contrast-based and model-based candidates are alternatives, not automatic winners. R4 Seed-Based Partition: existing Watershed/GrabCut only if demonstrated applicable to explicit multi-class seeds; map seed IDs to pinned categories, validate ROI, conflicting seeds deny, preserve protected pixels, tied/unknown pixels require explicit resolution or supported IGNORE. If local IGNORE cannot be represented under DEC.03, do not publish ambiguous partitions; no new model or automatic majority fill. Smart Fill uses bounded closed support, never full image flood based on uncertain boundary.

Uncertainty diagnostics (R5) may use differences between independently requested proposals or bounded boundary sensitivity as diagnostic indicators. No default multi-model ensemble, extra parallel inference, automatic class selection or score threshold that asserts pixel truth. Model-reported proposal score remains raw adapter metadata, not a calibrated semantic probability; clipping/transfer does not create a new model score. Display raw score only with correct label, constrained pixel counts separately; human explicitly confirms uncertainty or leaves it unresolved subject to existing coverage policy.

### 6.5. Atomic acceptance, provenance and compatibility decision

Source finding: desktop/app.py accept_ai currently calls Studio.accept_proposal (durable DRAFT), while desktop/client_shell.py overrides saved-intent acceptance using _versioned_saved_mutation(..., ("AI", (...))). save_runtime_semantic_draft and save_runtime_geometry_draft are existing versioned transaction routes. ai_provenance.record/read (LOCAL_AI_ACCEPTANCE_1) records original proposal identity, model fingerprint, raw score, prompts, ROI and accepted object hash for a single object, and checks that ID/hash in exact revision. It is not established that these routes express ISTE multi-object constrained acceptance with one undo entry and full evidence. Do not assume support from a function name.

For ISTE, require one logical draft commit covering every affected object, associated mask/intent/evidence and history; durable Save is one atomic revision. No immediate legacy save followed by a second repair save, no partial multi-object publication, no split history, no changing historical AI event. Reconcile existing immediate-save AI path with the draft/history contract before exposure. Non-ISTE paths remain byte/semantic compatible. If existing evidence cannot bind raw Proposal + constrained result + affected old/new IDs and hashes + operation/policy + user confirmation to exact revision, document the minimal versioned extension and owner decision under DEC.02/.03/.06, including migration, old-reader denial, rollback, restore and consumer impact. No new tables or schema authorized by this revision; deny affected AI operations until adequate evidence and atomic lifecycle are proven.

Required evidence mapping: original image/revision/digest and ROI transform; engine ID, verified artifact fingerprint and runtime version; exact original prompts/category; raw proposal identity/hash and score unchanged; final constrained result hash and affected object IDs/before-after support digests; approved protect/transfer mode and context/policy identity; confirmation, saved revision, geometry intent and applicable task evidence. Distinguish AI proposal origin, deterministic ISTE geometry modification and later human edit. No duplicate audit authority, no claims of model confidence/ground truth. Undo before Save removes candidate evidence coherently; redo restores it. On Save failure, previous durable revision intact; on committed write and reload failure use existing recovery rule. Actual verification of this mapping is mandatory; existing record/read is only the reuse candidate.

### 6.6. AI qualification and resource protocol

R1: four product engine IDs × actual supported point/box routes × Protect/Transfer (including nested, clipping/empty, locked/hidden, post-clip positive conflict, stale/cancel, manual fallback) across macOS/Linux/Windows. Before execution freeze applicability/case inventory, including supported ROI, refinement where actually available, and negative capability cases. No skip or mocked model output counted as actual inference evidence; fixture proposals are separate kernel oracle evidence. Record exact SHA, OS, actual engine/model digest, runtime/CPU, input hash, case IDs, original and accepted masks/digests, results and logs. No fixed case count invented before mapping capabilities; all applicable cases required. R4/R5 add applicable shared boundary/partition/fill/uncertainty matrices with actual classical kernels and human confirmation. Video excluded. Existing AI parity and non-ISTE regression remain required.

Independent oracle separates raw adapter output/fidelity (existing model qualification, pinned artifacts) from exact ISTE set-operation result. Given the actual returned mask as input, independent boolean reference must match constrained canonical raster with XOR=0, zero cross-class overlap, exact affected/unaffected pixel counts, hole/components retained and no unexpected mutation. This is postprocessing fidelity, not inference accuracy. Human quality/time pilot compares ordinary AI-assisted versus AI+ISTE in paired equivalent tasks with blind reference/adjudication under DEC.05 and §10; no quality claims from synthetic masks or overlap metric alone.

Reuse existing serialized cancellable subprocess, Model Manager, current weight validation and lifecycle. One active heavy job overall; no simultaneous loaded model ensemble. Preflight counts raw/restored/constrained masks, original proposals, protected masks/tiles, display/cache, retained history and native temporary allocations; avoid materializing multiple 60MP full-frame arrays by default. Keep existing §9 ceilings and separate AI-native process/child RSS, combined host memory peak, cold load/embedding, warm prediction, postprocessing, preview and event-to-visible latency. Geometry-only 768 MiB and UI p95 targets are not inference deadlines; freeze applicable existing model timeouts and end-to-end AI protocol before measurement. Do not invent new numerical inference thresholds or equate offscreen Qt event-to-paint with physical input-to-display. If budget unavailable or mask too large, reject/cancel safely or use approved bounded ROI/tile algorithm with parity, not lossy downsampling. Cancel/supersession clears stale proposals and prevents late publication; no silent fallback. Manual route remains usable, not an excuse to claim failed engine PASS.

### 6.7. State machine and evidence architecture — review disposition

Фактические блокеры исходного контракта: Canvas._history_state() содержит только objects/mask_operation/geometry_intent; _commit_draft переносит claims лишь byte-equivalent объектов и ограничивает историю. _save_geometry_intent_candidate в cv2d_revision_draft.py требует 0 AI events для ordinary save и ровно 1 при mutation AI. LOCAL_AI_ACCEPTANCE_1 read проверяет один proposal_id и acceptedObjectSha256 в точной ревизии. Следовательно существующие History/Save/AI Evidence НЕ доказаны совместимыми с несколькими принятыми AI/ISTE операциями до одного Save. Нельзя хранить raw evidence только в Qt widget, подменять proposal.counts, использовать mask_operation как generic envelope без доказательства, записывать события после commit или создавать фиктивный AI event для manual operation.

Предлагаемый logical lifecycle (не утверждение физического формата): IDLE → CAPTURED_CONTEXT → RAW_PROPOSAL (AI only) → CONSTRAINED_CANDIDATE → PREVIEW_READY → HUMAN_CONFIRMED → LOCAL_DRAFT_COMMITTED → DURABLE_SAVE → RELOADED. Cancel/stale/failure before local commit: previous draft/history untouched. Human confirmation binds exact constrained bytes and exact affected IDs, not a mutable preview; after context drift require new confirmation. No-op never appends AI evidence/history/revision. At local commit snapshot contains pending operation evidence and coverage as well as geometry, mask and intent; reuse one history owner. Undo/Redo transfers coherent pending state; multiple operations before save, branch-after-undo and delete of newly created object require explicit evidence disposition. Do not publish orphan accepted events or claim a removed draft object was saved. Durable Save verifies expected revision and current policy under transaction, applies all affected geometry/evidence/intent once; compare-and-swap or authority mechanism must close TOCTOU, not just UI polling. If external authority cannot be proven current at publication, deny/retry under approved existing consistency protocol. Post-commit reload failure follows §7.

Decision required in A0 (DEC.02/.03/.06): choose existing compatible format/transaction only with actual roundtrip and consumer proof, or propose smallest versioned extension of existing authority with exact serialization and domain-separated digest, size/count bounds, ordered operations, before/after object/geometry digests, raw/constrained/accepted identities, original sourceTool claim and explicit subsequent operation provenance, identity lineage, invalidation, pending state rollback, Save/Restore/review, old-reader and writer denial. Hash-only raw mask evidence proves identity if raw bytes are available, not independent replay; specify whether existing immutable artifact can be recovered, or versioned bounded retention is required. For exact replay qualification retain raw and constrained fixture artifacts under approved resource/storage limits. Multiple AI events per revision, modified/deleted candidate before Save, and multi-object acceptance are explicit contract questions. No new schema, event stream, generic journal or API approved by v1.2. If evidence cannot be represented, affected operations remain HOLD; do not claim design freeze.

## 7. History, Persistence, Recovery и provenance

- One successful operation = one coherent mutation of affected object list, mask operation evidence, intent, dirty state/history; Undo/Redo восстанавливает coherent before/after, включая удалённые/созданные IDs. No-op/cancel/overflow/stale/invalid = zero changes, no history.
- Geometry/Task Evidence/Intent сохраняются в существующем атомарном versioned save. Изменение geometry/class/coverage инвалидирует затронутую evidence; повторная проверка не может доказать человеческую правильность. Не продвигать UNKNOWN или APPROXIMATE в verified region автоматически. Новые operation origins требуют утверждённого mapping к существующей vocabulary либо минимального versioned extension с compatibility gate.
- История содержит draft state, не меняет исторические revisions или review state. После отказа Save — durable revision прежняя и local draft retryable; после успешной записи и failed reload — блокировать старый редактор, восстановить точную сохранённую ревизию, не объявлять rollback.
- Recovery: exact revision/geometry/evidence/hash equality при Save/Reopen/Backup/Restore, fault injection (before commit, publication, cancel, failed reopen), известные chain gaps fail closed. Независимый backup digest защищает только конкретный backup. Live completeness требует утверждённого trusted anchor; не дублировать recovery authority. ISTE не закрывает существующий Recovery P0.
- Reuse SQLite/CAS, v7/v8 fence и текущие admission guards. Не активировать новый schema, export или training через ISTE. Полный C01–C44 + indirect inventory дополняется фактическими затронутыми call sites с exact SHA и semantic disposition; AST не равен доказательству closure.

## 8. Совместимость, экспорт и качество

COCO Instances не является универсальной indexed semantic map. Использовать только уже согласованный semantic profile и frozen class mapping; не добавлять нестандартные COCO поля. Standard detection/instance/OBB adapters и datasets должны остаться byte/semantic compatible для незатронутых маршрутов. Export/Review проверяют точную approved revision, no cross-class conflict, authority, applicable intent, coverage, mapping, existing leakage/recipe/QC gates; наличие ISTE preview не даёт reviewVerified/trainingEligible.

Все импортированные данные неизменны до явной операции. Не исправлять историческую разметку при открытии. При legacy overlap сохранить возможность read-only диагностики; explicit resolution проходит существующий Draft/Review маршрут. No silent overwrite, no inferred negative/background, no model confidence as proof.

## 9. Resource & Performance Protocol

Числа наследуют действующие ограничения и кандидатные пороги Geometry TZ.05; не считать их утверждёнными или измеренными до отдельного protocol approval. Никакого расширения:
 
| Параметр | Предельное значение / цель |
|---|---|
| Canonical image | 60 000 000 px |
| Objects / polygon vertices | 200 / 5000 |
| History | 50 entries, 256 MiB serialized candidate budget |
| Overlay/operation | 512 MiB incremental candidate budget, включая output/retained/display/decode/scratch |
| Geometry-only incremental peak RSS | ≤768 MiB, AI отдельно |
| Paint/Preview p95 | ≤33 ms на reference host |
| Input-to-visible p95 | ≤100 ms; физическое input/display отдельно от offscreen Qt |
| Semantic Map 1024² / 2048² | ≤500 / 2000 ms; сохранить применимые цели baseline |
| Lasso | 10 000 raw samples / 60 s / 256 KiB candidate; existing cap, RLE только в пределах действующих лимитов |
| Worker | ≤1 текущий тяжёлый job; bounded cancellation, no stale publication |
| Reference hardware | proposed ≥16 GiB RAM; зафиксировать CPU/OS/DPR/resolution и baseline до замеров |

На 60MP один uint8 buffer ~57.22 MiB, uint16 ~114.44 MiB, RGBA ~228.88 MiB. Несколько input/output/temporary arrays и retained history могут превысить бюджет. Preflight измеряет план и учитывает нативные allocator peaks; не считать сумму размеров массива заменой RSS. Heavy operations не выполнять в paintEvent/mouseMove; для preview использовать bounded display proposal, явно отмеченный pending; Commit только exact candidate. SLA нельзя обеспечить понижением точности. Измерить cold/warm, press/move/release, cancel, repeated overlays/worker/Undo, 200 объектов/5000 vertices/dense masks, full 60MP с many classes и ROI/tiling. Если лимиты не выдержаны — отклонить или оптимизировать, не снижать пороги.

### 9.1. Allocation and admission boundary

At 60MP, uint16 owner map + uint8 raw + uint8 constrained + uint8 scratch + RGBA display already ≈514.98 MiB, above 512 MiB before retained buffers. A naïve full-image multi-mask pipeline is not admissible. Prefer existing encoded RLE intersection/difference primitives only after exact oracle parity and native memory measurements; bounded ROI/tile if available and proven. For unsupported decode/temporary allocation, preflight deny; no claim that every 60MP multi-object operation must succeed with all buffers retained. Distinguish supported workload success (required representative legal maximum fixture under approved protocol) from deterministic safe refusal of over-budget combinations (required adversarial test). Do not count resource-denied required supported fixture as PASS. Owner approves operation-specific capacity plan in DEC.05: max simultaneous buffers, encoded input/output/evidence bytes, retained history/live state, subprocess model native RSS + geometry RSS + host combined peak, cancellation checkpoints/timeout, viewport preview vs exact candidate. No unbounded retry or copy; reject before mutation. Model runtime and geometry quotas measured separately; no unsupported hard inference deadline inferred from UI SLA.

## 10. Qualification и независимые oracle

| Gate ID | Acceptance / evidence | Статус |
|---|---|---|
| Q.01 | 16/16 применимых functional IDs: expected result, deny, no-op, cancellation; для R1 отдельно 4/4; применимые ISTE.AI.01–12 §6.2 обязательны, не отдельный functional count | OPEN |
| Q.02 | Independent pixel oracle: exact XOR=0 для set ops; cross-class overlap=0, union conservation при Shared/Transfer на фиксированной области, hole/components, borders, empty/full, thin, disconnected, nested, same-class, triple junction deny | OPEN |
| Q.03 | Actual Qt on macOS/Linux/Windows: manual & AI routes, §6.6 actual 4/4 engine paths, preview/confirm, policy/lock/hidden/legacy/shortcut/focus, both layouts, light/dark, DPR2; physical UAT separately | OPEN |
| Q.04 | Exact persistence and recovery: create/edit/transfer/merge/split, one history, Undo/Redo, Save/Close/Reopen/Re-edit, failed transaction, stale authority, backup tamper, existing recovery gates | OPEN |
| Q.05 | Task policy/profile negative tests, no fabricated BG/region/negative; export independent consumer and legacy profile regression; no admission bypass | OPEN |
| Q.06 | Full resource ceilings + p95/RSS exact-SHA raw evidence, cold/warm and failure paths; approved hardware/protocol | OPEN |
| Q.07 | Human pilot with independent reference/adjudication, paired/counterbalanced workflows, authorized real images, blind quality and active time, group bootstrap CI; proposed 0 critical semantic errors, quality noninferiority margin 0.02, median active time reduction ≥15%; approve sample, endpoints and thresholds before collection; inconclusive not PASS | OPEN |
| Q.08 | Exact-tree semantic consumer dispositions, required checks, exact-SHA CI, reviewed artifacts, no open applicable P0, owner sign-off | OPEN |

Oracle: independent small-grid boolean reference (not production mask difference), direct per-pixel labels and counts; deterministic adversarial fixtures + seeded randomized cases, compare decoded canonical mask, not production helper output alone. For magnetic/AI approximation retain agreed Geometry TZ.03 fidelity protocol where applicable, distinguish algorithmic conversion fidelity from real-world class accuracy. AI proposal acceptance always human-confirmed; zero overlap alone not proof of correctness.

Minimal fixture families: 1-px touch vs overlap; full containment; complete clipping; holes/disconnected; border pixels; same-class double ownership; locked/hidden cross-class; partial transfer with 3 objects; class/policy supersession during worker; cancellation before publish; stale/foreign material; historical conflict; mixed-profile denial; exact RLE fallback; allocation pressure; reopened revision; corrupted backup; IGNORE/confirmed BG; no-op; all IGNORE; deterministic ties and uncertain seeds. Each case records IDs, exact SHA, source/dataset hashes, OS, versions, expected/actual, outcome, artifacts; no skip substitutes for required PASS.

### 10.1. Complete acceptance traceability (design matrix, not executed RTM)

Each row includes common Q.02 pixel oracle, Q.03 actual Qt, Q.04 persistence/history/recovery, Q.05 profile and authority, Q.06 resource, Q.08 exact-SHA; Q.07 human evidence across all admitted user journeys before full RQ. The table adds discriminating operation cases; no new functional IDs.

| Functional ID | Positive oracle / actual user journey | Mandatory adversarial / negative | Stage |
|---|---|---|---|
| .01 | Distinct-class raster intersection=0; same-class union | All direct writer bypasses, mixed policy, historical conflict, hidden | R1 |
| .02 | Exact N difference; unchanged donors | Full clip/no-op, locked, stale, post-clip prompt conflict | R1 |
| .03 | Multi-donor subtract + target union, one undo/save | Empty donor consent/refusal, protected donor, partial failure | R1 |
| .04 | Interior hole, disconnected exact RLE | Border escape, lossy polygon, empty donor | R1 |
| .05 | Two-object union equality, no gap | Third object, triple junction, outside corridor, protected | R2 |
| .06 | Snap threshold boundary and exact raster commit | Outside threshold, tie, cancel, zoom/DPR, no implicit transfer | R2 |
| .07 | Brush/erase stroke one mutation and valid coverage | Cross-class, lost capture, overflow, stale | R2 |
| .08 | Approved gap proposal, selected ROI | True IGNORE/background, open gap, reject unapproved fill | R3 |
| .09 | Local refined shared boundary and fixed union | Stale worker, protected, third class, prompt inconsistency | R4 |
| .10 | Supported unknown/IGNORE and exact coverage evidence | WHOLE_DOMAIN stale, fake BG, unsupported local mask, all IGNORE | R5 |
| .11 | Seed partition, deterministic tie/explicit uncertainty | Conflicting seeds, missing class, outside ROI, unsupported IGNORE | R4 |
| .12 | Bounded closed fill exact support | Open boundary, escape ROI, unconfirmed pixels | R4 |
| .13 | Same-class union and explicit survivor | Differing class/attrs, locked/reference conflict | R3 |
| .14 | Exact disjoint partition, explicit lineage | Empty part, lost pixels, invalid IDs/attributes | R3 |
| .15 | Bounded expand with exact Protect/Transfer | Overflow, cross-class, locked, limit exceeded | R3 |
| .16 | Subset shrink and conservative released pixels | Empty target, false BG, outside support | R3 |

| AI integration group | Discriminating proof |
|---|---|
| AI.01/.10 | Actual 4/4 allowlist × 3 OS; pinned bytes; capability-specific point/box/ROI cases |
| AI.02/.03/.04 | Immutable raw identity; exact constraints and post-clip prompts; Protect/Transfer deny and multi-object confirmation |
| AI.05/.06/.07 | Shared corridor conservation, seed partition/ties, uncertainty diagnostic vs semantic truth |
| AI.08 | Multiple proposals before Save; undo/redo, branch-after-undo, raw vs final hash mismatch, deleted target, atomic commit/restore and old reader |
| AI.09 | Raw model parity separately; independent exact constrained raster, no quality claim |
| AI.11/.12 | Explicit manual fallback, canceled/dead subprocess, stale context, budget failure, combined RSS/latency and no fake model PASS |

Before implementation freeze executable acceptance case IDs and applicability per row with expected fixture outcomes, test route and evidence destination in one RTM at A0; actual test execution belongs to R1–RQ, not specification freeze. Each row OPEN. N/A requires explicit rationale and owner approval; skip/queued/green syntax scan cannot substitute for applicable runtime evidence. Resource/human protocols freeze before their measurements; no post-hoc threshold changes.

## 11. Порядок реализации и admission

Единственная дорожная карта (не параллельные проекты):

| Этап | Объём | Exit / dependency |
|---|---|---|
| ISTE.A0 | Design/contract, existing C01–C44 impact, decisions DEC.01–06, executable acceptance mapping | Specification Freeze per §12.1 + Geometry ENG.RQ/D1 PASS + applicable foundation P0; physical evidence/policy contract approved, scope exception explicit |
| ISTE.R1 | .01–.04 | A0 exit; Q.01 4/4, exact pixel, actual GUI, atomicity, resources/profile negatives for R1; P0 AI subrequirements .01–.04/.08–.12 incl. actual 4-engine admission, no legacy bypass; independent review |
| ISTE.R2 | .05–.07 | R1 accepted; shared/snap/brush union and context qualification |
| ISTE.R3 | .08, .13–.16 | R2 accepted; gap/merge/split/morphology exactness, identity and attributes |
| ISTE.R4 | .09, .11–.12 | R3 accepted; §6 AI.05/.06, existing-model/kernel proposals, human confirm, worker stale/cancel and exact conservation |
| ISTE.R5 | .10 + Territory Inspector/QC consolidation | R4 accepted; §6 AI.07 uncertainty and coverage authority, no fabricated BG; no duplicated QC engine |
| ISTE.RQ | Q.01–08 integrated | All 16 agreed and implemented, applicable gates PASS, physical UAT, exact SHA required checks, zero P0, independent review + owner sign-off |

First release candidate: only accepted R1 capabilities, if owner explicitly approves a staged release and all applicable existing release gates. Subsequent increments not silently included. Full ISTE acceptance requires 16/16; no percentage calculated from code existence. Feature flags, if needed during development, are temporary and cannot be release requirements; production exposure only via approved policy/eligibility after gate. No automatic merge into main; preserve existing repository governance.

## 12. Decision Register

| ID | Необходимо утвердить | Рекомендуемое решение | Состояние |
|---|---|---|---|
| DEC.01 | Exclusive domain, multi-profile compatibility | Только явная semantic policy, один набор взаимоисключающих region classes; deny смешанный сценарий без доказательства | OPEN |
| DEC.02 | Protect/Transfer, protected targets, identity/attributes | Protect default; explicit Transfer, preview affected IDs; no silent deletion/overwrite; merge/split inherit approved rules | OPEN |
| DEC.03 | Local IGNORE/WHOLE_DOMAIN and intent/AI evidence | Reuse existing revision evidence; invalidation, no invented BG; prove raw/constrained/accepted mapping §6.5, minimal versioned change only if needed | OPEN |
| DEC.04 | Snap/corridor/gap/seed thresholds, topology convention | Предварительно согласованные units, connectivity, tie-breaks, candidate/reject; no arbitrary pixel threshold | OPEN |
| DEC.05 | Resource/fidelity/human protocol | Наследовать baseline, freeze hardware/metrics/oracle before measurement, all applicable P0 | OPEN |
| DEC.06 | Implementation authorization and recovery/export dependency | Finish Geometry ENG.RQ/D1, preserve A0-F/D2/D3 and independent trust boundary; explicit scoped freeze exception, approve existing AI acceptance integration and consumer impact §6.5 | OPEN |

Owner agreement with the ISTE concept is not approval of each decision. No change to Geometry TZ v1.6. Changes to this document after approval use versioned change control; no new functional IDs without owner approval. One implementation RTM may be created only when execution is authorized; it must map all ISTE.01–16 to Q gates and evidence without duplication of the existing Geometry RTM.

### 12.1. Specification Freeze checklist (design decision, separate from runtime acceptance)

Freeze only when DEC.01–06 each contain actual owner-approved choice, exact contract/protocol references, rationale, approver/date and disposition of all §15 P0 design blockers. Required:
- DEC.01: exclusive policy authority, single-domain eligibility, mixed-profile deny and mutation route matrix;
- DEC.02: exact operation semantics, survivor/split IDs, references/attributes/locks, empty/deletion/no-op behavior and common draft state/atomic history contract;
- DEC.03: coverage truth table, local IGNORE decision, actual raw/constrained/accepted evidence format or approved versioned extension, provenance lineage and reader/writer/fence/restore impact;
- DEC.04: raster connectivity (recommend foreground 8/background 4, consistent with Geometry TZ.03 candidate), snap distances and units, deterministic ties, corridor/gap/seed fixture semantics, boundary limits; define numerical values before approval, not infer from screenshots or choose post hoc;
- DEC.05: supported workload vs refusal matrix, memory/latency/timeouts and reference host, oracle protocol, paired human evaluation and domain floors;
- DEC.06: baseline dependencies, explicit Feature Freeze scope authorization, semantic consumer closure plan and release sequencing; distinguish contract approval from actual Geometry D1/runtime evidence.

A freeze candidate is not a frozen specification. Publication does not authorize any new persisted schema, sourceTool, policy field, release gate bypass, or runtime implementation. Implementation A0 exit additionally requires actual Geometry ENG.RQ/D1 and applicable Foundation P0 evidence. Owner can approve design decisions separately without starting code. No extra phase beyond §11; §15 findings are review IDs, not feature IDs or separate development tracks.

## 13. Definition of Done

- All agreed scope implemented, accessible in штатный GUI without developer flags for admitted workspace, under correct profile/policy; unrelated profiles unchanged.
- Every committed exclusive region mutation satisfies exact pixel ownership and applicable conservation; no false BG, hidden overwrite, stale worker or loss of geometry/evidence.
- Independent oracle, actual Qt, persistence/recovery, consumer/export, resource and human pilot evidence admitted at exact SHA; no applicable P0 or unexplained skip.
- Review/approved/export/training gates remain independent. User documentation covers operation modes, restrictions, undo, uncertainty, failure reasons and legacy conflicts.
- Owner sign-off and actual release qualification required. This v1.2 document is design, not a claim of implementation, certification or achieved SLA. All applicable §6 AI subrequirements must pass without increasing the 16 functional IDs.

## 14. Traceability to existing baseline

Geometry TZ v1.6: GEO.R4/B (read-only Semantic Map), TZ.01/.02 (intent and mutation authority), TZ.03 (fidelity), TZ.04 (human pilot), TZ.05 (resource protocol), TZ.06 (coverage), TZ.07 (RTM), A0-G/A0-F/A1/A2/B/C/D1–D3. Existing canonical contracts and strict admission remain authoritative until explicit approved amendment.

Candidate source review anchors: backend/studio/cv2d_geometry.py (semantic_mask, semantic_draft_view, existing raster operations); backend/studio/cv2d_task_policy.py (pixelCoverage, intent evidence); backend/studio/cv2d_revision_draft.py (runtime versioned saves); desktop/app.py (Canvas/History/derived worker), desktop/client_shell.py (workspace scope), scripts/qualify_cv2d_resources.py (current workload), scripts/qualify_storage_design.py (exact-tree syntactic inventory). Actual SHA qualification is separate.

## 15. Consolidated review register (v1.1 → v1.2)

Static review baseline 0af0391ba0fa8e5755383b20e83d50b6515fda78. Findings below are design gaps and confirmed source-contract limitations, not runtime failure counts. All P0 for applicable design/admission. REMEDIATED IN SPEC means ambiguity resolved in proposed text, not owner approval or implementation.

| Review ID | Finding | Disposition / trace |
|---|---|---|
| SR.01 | UNION_REJECT_IGNORE_V1 computes semantics but does not authorize ISTE edits | §2.1 proposed eligibility; actual policy version/authority OPEN DEC.01 |
| SR.02 | Transfer existing-target replacement could lose old support; union conservation ambiguous | §3/3.1 target union, U'=U∪T'; fixed-domain equality; REMEDIATED IN SPEC |
| SR.03 | Shared boundary outside-corridor byte wording and same-class hidden neighbors ambiguous | §3 pair-only, support invariant, other objects byte-identical; REMEDIATED IN SPEC |
| SR.04 | Local IGNORE not representable with existing pixelCoverage-only facts | §3 conservative invalidation, local representation HOLD DEC.03 |
| SR.05 | Legacy partial repair contradicts global overlap invariant; first pair not global count | §3/5 fail closed and exact diagnostics; REMEDIATED IN SPEC |
| SR.06 | Existing non-ISTE tools/direct handlers could bypass active scope before R2–R5 | §5.1 closed mutation surface; actual consumer dispositions OPEN DEC.01/.06 |
| SR.07 | AI current single-object immediate durable acceptance, ordinary save requires zero AI events | §6.5/6.7 unified pending evidence lifecycle; versioned contract OPEN DEC.02/.03/.06 |
| SR.08 | History snapshot lacks generic pending AI evidence/coverage; raw hash alone cannot replay | §6.7 logical state/evidence mapping, no physical authorization; OPEN DEC.02/.03 |
| SR.09 | Mutable policy/role between worker, modal and commit; prompt capability wording | §2.1/6.3/6.7 confirmation exactness, seventh point deny, atomic currentness proof; contract OPEN DEC.03/.06 |
| SR.10 | Full-frame raw/constrained/owner/display can exceed overlay budget | §9.1 bounded preflight and supported-vs-denied distinction; numerical capacity plan OPEN DEC.05 |
| SR.11 | Merge/Split identity, attributes, reference survival and snap/topology thresholds not fixed | §3.1 deny defaults; concrete identity and threshold protocol OPEN DEC.02/.04 |
| SR.12 | Acceptance lacked per-function discriminating positive/negative map and freeze criteria | §10.1/12.1 16 functional + 12 AI integration mapping; executable case inventory and protocols OPEN |

**Publication disposition v1.2:** documentation only. No source/schema/CI changes; no runtime PASS, no development authorization. Reviewed parent 0af0391ba0fa8e5755383b20e83d50b6515fda78 has all four expected workflow families queued at review. Existing exact-SHA evidence cannot transfer automatically. DEC.01–06 OPEN; Specification Freeze HOLD; ISTE implementation HOLD; Geometry ENG.RQ/D1 HOLD pending actual results. Main and Geometry TZ v1.6 unchanged.
