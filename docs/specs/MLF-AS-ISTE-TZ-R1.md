# MLF-AS-ISTE-TZ-R1 — Intelligent Semantic Territory Editing
## Техническое задание v1.0

| Атрибут | Значение |
|---|---|
| Продукт | ML Factory Annotation Studio Universal2D |
| Документ | MLF-AS-ISTE-TZ-R1 |
| Версия / дата | 1.0 / 17.12.2026 |
| Статус | PROPOSED — концепция поддержана владельцем; детальные правила и гейты требуют утверждения |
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

## 3. Математические инварианты (нормативные кандидаты)

Координаты и растеризация наследуют согласованный Universal2D pixel-edge convention, размеры и порядок RLE. Независимый oracle фиксируется до измерений. Для каждой принятой операции:

1. A_c ⊆ D; для любых разных c,d в exclusive domain: A_c ∩ A_d = ∅. Проверка выполняется на каноническом растре, а не по bbox или экранному overlay.
2. Protect: кандидат N класса k становится N' = N ∖ union(A_c, c ≠ k); при редактировании исключить из препятствий собственный старый объект, но не другие объекты разных классов. Protected/locked geometry сохраняет bytes; для locked same-class объекта допустимо только добавление отдельной геометрии без изменения защищённого объекта, если policy допускает.
3. Transfer: T — явно подтверждённая область кандидата; P — union всех protected/locked и недоступных пикселей. T' = T ∖ P. Для каждого затронутого unlocked объекта чужого класса его поддержка M_i' = M_i ∖ T'. Новый/выбранный объект получает разрешённую часть T'. Для полностью поглощённого объекта требуется явно показанное удаление и подтверждение; иначе отклонить всю операцию. Same-class объекты не объединять без Merge.
4. Shared Boundary: выбрать пару или набор допустимых областей и локальный corridor R. Внутри ранее подтверждённого union S сохраняется S' = S; изменяется только назначение пикселей, пересечение 0; вне R bytes неизменны. Нельзя присваивать пиксели за пределами S без отдельного явного расширения. Triple junction — либо доказанная атомарная многоклассовая операция, либо deny.
5. Nested: внутренний регион передаёт только подтверждённые пиксели из внешнего; результат внешнего имеет hole или отдельные components; не сохранять перекрывающиеся полигоны как доказательство отверстия.
6. Для каждой semantic map A_c, B, I попарно не пересекаются; union покрывает D. B только с действующей exact-revision WHOLE_DOMAIN authority; FOREGROUND_ONLY/UNKNOWN — неподтверждённое остаётся IGNORE. При неполном/устаревшем evidence нельзя выводить BG из отсутствия объекта. Все IGNORE не допускается к training.
7. Shared/Transfer сохраняют union внутри соответствующей ранее размеченной области; Protect не обещает заполнение неизвестной территории. Искусственные щели запрещены только на подтверждённой общей границе; реальные gaps и IGNORE разрешены. Gap Repair не заполняет фон или неопределённость автоматически.
8. Для точных set operations обязательны XOR=0, area/count equality и отсутствие потерянных components/holes относительно независимого ожидаемого растра. Polygon разрешён только если обратная растеризация даёт тот же результат; иначе lossless RLE или reject. Не ослаблять fidelity ради скорости.
9. Не создавать пустой объект, не обрезать молча выход за D, не менять ID/category/attributes/provenance незатронутых объектов. Удаление и замена identity явно отображаются и соответствуют существующим правилам.
10. Conflict на входе (historical/imported): обычный ISTE commit блокируется, если затронутая exclusive область не удовлетворяет инвариантам. Разрешается только явный repair с Preview, который устраняет конфликт в рамках утверждённого scope; оставшиеся конфликты блокируют admission. Legacy detection сохранён.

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

Territory Inspector: точные counts/percent для каждого класса, union, confirmed BG, IGNORE, conflict count/first pair, coverage denominator W×H, supervised=(union+BG)/|D|. Пустая или invalid map показывает статус недоступности, не фальшивые 0 conflicts. Показывать 100% coverage только при фактическом подтверждённом покрытии. Proposed/committed статистика разделена. Проверка authority до отображения чувствительного результата и до принятия действия.

Основные user journeys: U01 рисование B поверх A → clip без изменения A; U02 явная передача → атомарное изменение A/B; U03 вложение → hole; U04 общая граница → union без gap; U05 magnetic snap → точный preview; U06 кисть/AI → те же guards; U07 legacy conflict → explicit repair/отказ; U08 отмена/locked/stale → no mutation; U09 Save→Close→Reopen→Re-edit; U10 export/review → exact revision и отказ при неподходящей policy; U11 unknown gap → сохранить IGNORE; U12 multi-class seed → предложить, подтвердить или отменить.

## 6. Инженерная архитектура и контракты

Существующий маршрут:
Manual/AI proposal → existing context guard → territory mask operation → canonical validation → exact pixel invariant → one Unified Draft mutation → one History entry → existing versioned Save → revision-bound evidence → read-only derived map/QC → existing Review/Export admission.

Предпочесть чистые операции в существующем backend/studio/cv2d_geometry.py и общую мутацию Canvas в desktop/app.py, существующий Qt worker и cancellation. Не создавать новый модуль/компонент без доказанного разделения ответственности; имена файлов — ориентиры для аудита, не предписание новой структуры.

Вход вычисления: материал/изображение digest, W/H, project/user, revision, draft epoch, selected target IDs, pinned taxonomy/policy digests, applicable profile, geometry/intent/evidence snapshot, protected flags, candidate, ROI, operation kind и параметры. Выход — transient validated proposal с exact affected IDs, before/after digest/counts, warnings и reason; не новый persisted DTO. Context revalidation перед preview publication и commit обязательна. Не хранить вторую ownership map как authority.

Raster plan: ограничить ROI по проверенным bbox и пересечению, декодировать/вычислять bounded tiles/region buffers с корректными координатами/halo, если это допускает lossless backend. Не предполагать, что RLE partial decode реализован. При отсутствии безопасного bounded algorithm отказать до allocation. Не кэшировать десятки full-resolution масок; отмена между tiles/chunks. Exact global postcondition для затронутых областей и всех потенциально пересекающихся объектов, включая hidden.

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

## 10. Qualification и независимые oracle

| Gate ID | Acceptance / evidence | Статус |
|---|---|---|
| Q.01 | 16/16 применимых functional IDs: expected result, deny, no-op, cancellation; для R1 отдельно 4/4 | OPEN |
| Q.02 | Independent pixel oracle: exact XOR=0 для set ops; cross-class overlap=0, union conservation при Shared/Transfer на фиксированной области, hole/components, borders, empty/full, thin, disconnected, nested, same-class, triple junction deny | OPEN |
| Q.03 | Actual Qt on macOS/Linux/Windows: manual & AI routes, preview/confirm, policy/lock/hidden/legacy/shortcut/focus, both layouts, light/dark, DPR2; physical UAT separately | OPEN |
| Q.04 | Exact persistence and recovery: create/edit/transfer/merge/split, one history, Undo/Redo, Save/Close/Reopen/Re-edit, failed transaction, stale authority, backup tamper, existing recovery gates | OPEN |
| Q.05 | Task policy/profile negative tests, no fabricated BG/region/negative; export independent consumer and legacy profile regression; no admission bypass | OPEN |
| Q.06 | Full resource ceilings + p95/RSS exact-SHA raw evidence, cold/warm and failure paths; approved hardware/protocol | OPEN |
| Q.07 | Human pilot with independent reference/adjudication, paired/counterbalanced workflows, authorized real images, blind quality and active time, group bootstrap CI; proposed 0 critical semantic errors, quality noninferiority margin 0.02, median active time reduction ≥15%; approve sample, endpoints and thresholds before collection; inconclusive not PASS | OPEN |
| Q.08 | Exact-tree semantic consumer dispositions, required checks, exact-SHA CI, reviewed artifacts, no open applicable P0, owner sign-off | OPEN |

Oracle: independent small-grid boolean reference (not production mask difference), direct per-pixel labels and counts; deterministic adversarial fixtures + seeded randomized cases, compare decoded canonical mask, not production helper output alone. For magnetic/AI approximation retain agreed Geometry TZ.03 fidelity protocol where applicable, distinguish algorithmic conversion fidelity from real-world class accuracy. AI proposal acceptance always human-confirmed; zero overlap alone not proof of correctness.

Minimal fixture families: 1-px touch vs overlap; full containment; complete clipping; holes/disconnected; border pixels; same-class double ownership; locked/hidden cross-class; partial transfer with 3 objects; class/policy supersession during worker; cancellation before publish; stale/foreign material; historical conflict; mixed-profile denial; exact RLE fallback; allocation pressure; reopened revision; corrupted backup; IGNORE/confirmed BG; no-op; all IGNORE; deterministic ties and uncertain seeds. Each case records IDs, exact SHA, source/dataset hashes, OS, versions, expected/actual, outcome, artifacts; no skip substitutes for required PASS.

## 11. Порядок реализации и admission

Единственная дорожная карта (не параллельные проекты):

| Этап | Объём | Exit / dependency |
|---|---|---|
| ISTE.A0 | Design/contract, existing C01–C44 impact, decisions DEC.01–06 | Owner approvals + Geometry ENG.RQ/D1 PASS + applicable foundation P0; scope exception explicit |
| ISTE.R1 | .01–.04 | A0 exit; Q.01 4/4, exact pixel, actual GUI, atomicity, resources/profile negatives for R1; independent review |
| ISTE.R2 | .05–.07 | R1 accepted; shared/snap/brush union and context qualification |
| ISTE.R3 | .08, .13–.16 | R2 accepted; gap/merge/split/morphology exactness, identity and attributes |
| ISTE.R4 | .09, .11–.12 | R3 accepted; existing-model/kernel proposals, human confirm, worker stale/cancel |
| ISTE.R5 | .10 + Territory Inspector/QC consolidation | R4 accepted; uncertainty and coverage authority, no fabricated BG; no duplicated QC engine |
| ISTE.RQ | Q.01–08 integrated | All 16 agreed and implemented, applicable gates PASS, physical UAT, exact SHA required checks, zero P0, independent review + owner sign-off |

First release candidate: only accepted R1 capabilities, if owner explicitly approves a staged release and all applicable existing release gates. Subsequent increments not silently included. Full ISTE acceptance requires 16/16; no percentage calculated from code existence. Feature flags, if needed during development, are temporary and cannot be release requirements; production exposure only via approved policy/eligibility after gate. No automatic merge into main; preserve existing repository governance.

## 12. Decision Register

| ID | Необходимо утвердить | Рекомендуемое решение | Состояние |
|---|---|---|---|
| DEC.01 | Exclusive domain, multi-profile compatibility | Только явная semantic policy, один набор взаимоисключающих region classes; deny смешанный сценарий без доказательства | OPEN |
| DEC.02 | Protect/Transfer, protected targets, identity/attributes | Protect default; explicit Transfer, preview affected IDs; no silent deletion/overwrite; merge/split inherit approved rules | OPEN |
| DEC.03 | Local IGNORE/WHOLE_DOMAIN and intent evidence | Reuse existing revision evidence; invalidation, no invented BG; minimal versioned change only if needed | OPEN |
| DEC.04 | Snap/corridor/gap/seed thresholds, topology convention | Предварительно согласованные units, connectivity, tie-breaks, candidate/reject; no arbitrary pixel threshold | OPEN |
| DEC.05 | Resource/fidelity/human protocol | Наследовать baseline, freeze hardware/metrics/oracle before measurement, all applicable P0 | OPEN |
| DEC.06 | Implementation authorization and recovery/export dependency | Finish Geometry ENG.RQ/D1, preserve A0-F/D2/D3 and independent trust boundary; explicit scoped freeze exception | OPEN |

Owner agreement with the ISTE concept is not approval of each decision. No change to Geometry TZ v1.6. Changes to this document after approval use versioned change control; no new functional IDs without owner approval. One implementation RTM may be created only when execution is authorized; it must map all ISTE.01–16 to Q gates and evidence without duplication of the existing Geometry RTM.

## 13. Definition of Done

- All agreed scope implemented, accessible in штатный GUI without developer flags for admitted workspace, under correct profile/policy; unrelated profiles unchanged.
- Every committed exclusive region mutation satisfies exact pixel ownership and applicable conservation; no false BG, hidden overwrite, stale worker or loss of geometry/evidence.
- Independent oracle, actual Qt, persistence/recovery, consumer/export, resource and human pilot evidence admitted at exact SHA; no applicable P0 or unexplained skip.
- Review/approved/export/training gates remain independent. User documentation covers operation modes, restrictions, undo, uncertainty, failure reasons and legacy conflicts.
- Owner sign-off and actual release qualification required. This v1.0 document is design, not a claim of implementation, certification or achieved SLA.

## 14. Traceability to existing baseline

Geometry TZ v1.6: GEO.R4/B (read-only Semantic Map), TZ.01/.02 (intent and mutation authority), TZ.03 (fidelity), TZ.04 (human pilot), TZ.05 (resource protocol), TZ.06 (coverage), TZ.07 (RTM), A0-G/A0-F/A1/A2/B/C/D1–D3. Existing canonical contracts and strict admission remain authoritative until explicit approved amendment.

Candidate source review anchors: backend/studio/cv2d_geometry.py (semantic_mask, semantic_draft_view, existing raster operations); backend/studio/cv2d_task_policy.py (pixelCoverage, intent evidence); backend/studio/cv2d_revision_draft.py (runtime versioned saves); desktop/app.py (Canvas/History/derived worker), desktop/client_shell.py (workspace scope), scripts/qualify_cv2d_resources.py (current workload), scripts/qualify_storage_design.py (exact-tree syntactic inventory). Actual SHA qualification is separate.

**Publication disposition:** documentation only. No code/schema/CI changes; no development authorization, no runtime PASS. Current candidate a672c22ec9af02913bf8ff84c23f639688a94c92 has four expected workflow families queued at review. Existing candidate results must not be transferred automatically to a documentation successor SHA.
