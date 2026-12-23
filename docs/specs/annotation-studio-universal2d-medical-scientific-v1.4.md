# MLF-AS-GAZ-UNIVERSAL2D-MEDICAL-SCIENTIFIC — Техническое задание v1.6
Дата исходной редакции: 2026-12-16. Актуализация v1.6: 2026-12-18. Текущий статус и приоритет требований: §15. Репозиторий: alimbetov/ml-factory-annotation-studio. Ветка: main. Reviewed baseline: 3b31d549a88ee35b466d6dcd594633044efa0c03.

**Исторический статус: v1.4 RQ-PREP.2 — TECHNICAL & SCIENTIFIC REMEDIATION CANDIDATE / OWNER & INDEPENDENT REVIEW REQUIRED / IMPLEMENTATION HOLD.**
RQ-PREP.2 reviewed baseline: c85b8c59c1dae97ef781f7ba5799952aa2e6940e. Incorporated TR.01–10 and ML-RV.01–08 findings below; see §10.2 traceability. Contract requirements refined, implementation/evidence not claimed. Preserve RQ-PREP.1 history via Git, no parallel specification.
Редакция RQ-PREP.1: 2026-12-16, проверен SHA 2d152a9ce7d00735469cf3639a297630fa97d73e. Исходная v1.4 сохранена историей Git; уточнения ниже встроены в единственное ТЗ, не отдельная конкурирующая спецификация. Численные примеры и предлагаемые ограничения контракта — кандидаты для согласования, не production limits.
Назначение: профессионально расширить существующее ядро IMAGE_2D по четырём направлениям — Native Pixels, Spatial Geometry, Medical Privacy, Scientific Quality. Research Use Only / Assisted Only. Не является допуском к диагностике, production, LIVE или обучению на медицинских данных.

## 1. Нормативная связь и границы

Документ конкретизирует [Product Direction v1.3](annotation-studio-universal2d-product-direction-v1.3.md) и [Medical v1.2](annotation-studio-universal2d-medical-v1.2.md), сохраняет применимые требования [Medical v1.1](annotation-studio-universal2d-medical-v1.1.md) AT.01–50 и ML.R01–15, использует [Storage R1.3](universal2d-storage-architecture-r1-r12.md) как единственный нормативный источник по миграции хранения. [IA R0.4](../qualification/universal2d-medical-implementation-admission-r0.4.md) и [IA R0.5](../qualification/universal2d-medical-readiness-audit-r0.5.md) — supporting design/evidence, не альтернативные архитектуры. После согласования v1.4 станет единым детальным ТЗ четырёх направлений; не отменяет прежние gates, существующий Universal2D release scope, mlH915, SARA и исторические wire contracts. При конфликте scope применяется v1.2/v1.3 до явного решения владельца.

### 1.1 Цель продукта
Единая настольная рабочая станция для промышленного, медицинского и научного CV: получение разрешённого 2D материала → техническая/приватностная проверка → нативная плоскость → ручная/assisted разметка → QC → неизменяемая отправка → независимое ревью → утверждённый snapshot → group split → допустимая SARA только TRAIN → task-specific projection → независимый ML consumer. Не создавать второй редактор, вторую БД, отдельный geometry engine, параллельный taxonomy/work registry, медицинский микросервис или новую ML task family. KISS/YAGNI/DRY/SOLID; модульный монолит. Python 3.12/PySide6/SQLite/существующие ONNX и NumPy; Data Factory Java/Vaadin/PostgreSQL/RustFS — отдельный согласованный контур. Без новых runtime dependencies до отдельного dependency admission.

### 1.2 Scope и форматы
| Формат/возможность | Приоритет/граница | Gate |
|---|---|---|
| JPEG/PNG и действующий Photo/Video | RETAIN, точное историческое воспроизведение | TR.R1/PQ.01 |
| Restricted NPY 1.0 scalar HWC | Внутренний кандидат native plane, не самостоятельный пользовательский формат | TR.R2 |
| TIFF 8/16-bit | P0: ограниченные 2D plane/page; allowlist codec/dtype/photometric отдельно | MED.R3 |
| DICOM Single Frame | P0: только явно квалифицированные SOP/Transfer Syntax/pixel layout | MED.R4 |
| Window/Level, calibration | P0: применительно к конкретной модальности | MED.R5 |
| DICOM SEG | P0: binary 2D, точная grid/source/frame/segment identity | MED.R6 |
| Bounded OME-TIFF и DICOM multiframe | P1: явная plane/channel/page/frame selection, без 3D | MED.R10 |
| BigTIFF/SVS/NIfTI/NRRD и большие контейнеры | DEFERRED: только отдельно допущенные prepared 2D derivatives | MED.R11/R11A/R11B |
| 3D, PACS/EHR, диагноз, clinical decision support, ECG/EEG | EXCLUDED / независимое исследование HOLD | Не MED.R12 |

Действующие шесть профилей: CLASSIFICATION, OBJECT_DETECTION, INSTANCE_SEGMENTATION, SEMANTIC_SEGMENTATION, ANOMALY_DETECTION, ORIENTED_BOUNDING_BOX. Не все профили применимы к каждой модальности. Отсутствие задачи не означает отрицательный пример. Никакой автодиагностики, автоматического принятия AI-предложения или clinical claim.

### 1.3 Текущий baseline (не финальный seal)
- Exact-SHA [Medical CI 49829621853](https://github.com/alimbetov/ml-factory-annotation-studio/actions/runs/49829621853/job/153539872527): Linux/Darwin/Windows, Python 3.12, NumPy 1.26.4, 36/36 native CAS cases, 9/9 storage negatives, 12/12 cross-platform byte parity; 72 malformed NPY rejections. Scope SYNTHETIC_NATIVE_CAS_MATRIX_ONLY. Ни TIFF/DICOM decode, ни clinical data, ни physical GUI этим не квалифицированы.
- [Desktop 49829621951](https://github.com/alimbetov/ml-factory-annotation-studio/actions/runs/49829621951): Linux/Windows success; macOS cancelled; workflow not green. Classical macOS rerun queued at observation. Active ONNX workflow success не означает autonomous quality acceptance; прежний quality FAIL и human OPEN сохраняются до новой фактической оценки.
- [macOS smoke](../reviews/storage-final-smoke-rq-macos.md): e6dfca3, APFS 91.93%, guard preserved, native GUI/импорт/ревью/backup HOLD. Storage R3 isolated proof не CAS Primary; semantic consumer closure, architecture approval, migration, human pilot, physical UAT, LIVE OPEN.
- MR.R2–R4 PASS только для указанного SHA и synthetic scope. MR.R1/R5–R10 OPEN. TR.R1 LOCKED. Новый документ не переносит PASS на новый SHA.

## 2. Архитектурные инварианты и переиспользование
Один immutable source identity; одна authoritative native plane identity на конкретную selection; существующая annotation revision и task policy. Пять представлений не являются пятью авторитетными копиями:
1. Stored native pixels (точные декодированные значения).
2. Quantitative values + validity + units (явное проверенное преобразование).
3. Display projection (временный буфер, Window/Level/LUT).
4. AI projection (версионированный preprocessing, обратное отображение prompt/mask).
5. Training projection (отдельно квалифицированный loader/target mapping).
Raw source bytes остаются отдельным immutable evidence, не заменяются производным изображением; для prepared plane удалённый parent не дублируется и не считается локально верифицированным.

| Existing component (backend/studio/) | Переиспользовать | Обязательное изменение после допуска |
|---|---|---|
| images.py, source_preparation.py, source_local.py | raster import/identity/registration | явная encoding dispatch, legacy adapter, native admission boundary |
| geometry.py, cv2d_geometry.py, cv2d_revision_draft.py | pixel-edge geometry, masks, revision | связать plane/grid identity; не переписывать 2D engine |
| standardization.py, sara.py, sara_exchange.py, sara_review.py | ROI, source-backed replay, review gate | dtype/geometry-preserving native ROI и inherited group |
| cv2d_source_provenance.py, source_groups.py | source/group lineage | typed selection, authority-verified prepared source, grouping gaps |
| content_store.py, workspace_content.py, db.py, storage_budget.py, storage_inventory.py, retention.py | existing storage + recovery | только общий Storage R1.3 transition, version fence, per-role budgets |
| cv2d_task_policy.py, cv2d_policy_authority.py, project taxonomy | существующая task/taxonomy authority | scoped modality guideline and coverage, category_code/title preserved |
| cv2d_submission.py, cv2d_submission_schema.py, mock_review.py, review_workflow.py | immutable receipt, claim, review | versioned native dispatch, verify exact plane/manifest, no self-review |
| cv2d_dataset_contract.py, cv2d_dataset_recipe.py, mock_dataset.py, dataset_summary.py | recipe, immutable snapshot/locks | patient/specimen grouping, qualified six-profile projection, card |
| export.py, semantic_export.py, mock_dataset_export.py, mock_dataset_delivery.py | historical export and two-file delivery | approved new version only; no PNG masquerade |
| data_quality.py, current Qt/AI/model manager | QC, editor, worker, existing portfolio | native display/inspector, modality-aware advisory QC, derived AI input |

Таблица — начальный design map, не исчерпывающий semantic inventory. MR.R6/RQ.F2 обязаны закрыть все реальные call sites, SQL, UI, jobs, tests, migration/backup/export/retention; у каждого disposition RETAIN/ADAPT/BLOCK/DEFER, input/output roles, tests, owner и exact-SHA evidence. Новые сущности/поля допустимы только после доказанной необходимости, отсутствия дубля и отдельного утверждения schema/contract. Никакой реализации по этому документу до согласования TR.R0/MED.R2.

### 2.1 Подтверждённые ограничения текущих компонентов и минимальный impact analysis

Static inspection at RQ-PREP.1 baseline; ссылки ниже относятся к существующему коду, не к ещё не реализованному медицинскому функционалу.

| Consumer / current contract | Disposition | Обязательный результат перед изменением |
|---|---|---|
| [images.py](../../backend/studio/images.py): JPEG/PNG → RGB/RGBA canonical PNG, EXIF/ICC | RETAIN + ADAPT dispatch | TR.R1 byte-exact legacy regression; native values не проходят raster converter |
| [standardization.py](../../backend/studio/standardization.py) render_strict / require_original: PNG RGB/RGBA, source_blob/canonical_blob | RETAIN; ADAPT native branch later | Native ROI exact slice and source/grid identity; legacy recipe replay |
| [sara.py](../../backend/studio/sara.py) context/apply_roi: PNG original replay, canonical comparison | RETAIN; BLOCK native until TR.R5 | Никакой подмены PNG, недоступный parent блокирует SARA; fixed ROI oracle |
| [cv2d_source_provenance.py](../../backend/studio/cv2d_source_provenance.py) collect_extended/replay_extended: existing source origins, PNG replay and BLOB | RETAIN; ADAPT versioned native lineage | Distinguish local exact parent replay vs external attested parent |
| [cv2d_submission_schema.py](../../backend/studio/cv2d_submission_schema.py): v3.0/v3.1 strict schema requires images/canonical.png | RETAIN exact; BLOCK native on old wire | New wire only after independent Desktop/Java contract agreement |
| [source_groups.py](../../backend/studio/source_groups.py): PK(project,source_sha), UNIQUE(project,group_id) | RETAIN historical source groups; ADAPT separately reviewed cohort grouping | Existing uniqueness does not represent many source digests per patient; prove multi-source groups without rewriting old group identity |
| [cv2d_dataset_recipe.py](../../backend/studio/cv2d_dataset_recipe.py) _check/allocate: exact source group authority; existing group/image locks | RETAIN; ADAPT dependency components | Freeze verified patient/specimen grouping and detect conflicting historical split locks; no new allocator by default |
| [db.py](../../backend/studio/db.py): schema v7, canonical_blob NOT NULL, connect() opens DB before initialize version check | ADAPT only in Storage R1.3 | Actual old executable denied before mutation, no fake BLOB, exact rollback/restore |
| [content_store.py](../../backend/studio/content_store.py): stream/verify/copy API, opaque bytes | REUSE | Hash-valid malformed native file must fail format admission; CAS is not decoder or authorization |
| Outbox/review/summary/export/UI/AI/backup/retention and direct SQL/scripts | INVENTORY OPEN | Enumerate every path including error/cancel/replay and read-only consumers; no claim of semantic closure from this table |

Mandatory inventory output (existing ST.R1/RQ.F2 artifact, not a new register): exact SHA, module + symbol/SQL/route + line, business scenario, input/output role, encoding assumption, source of authority, direct/indirect access, RETAIN/ADAPT/BLOCK/DEFER, proposed minimal change, regression case, reviewer and status. Include dynamically dispatched consumers, Qt thumbnails and native package launchers. Unknown disposition blocks TR.R1.

### 2.2 Минимальный логический состав (TZ.RQ.6)
| Existing owner / concept | Required responsibility | Decision |
|---|---|---|
| Source / assets / material | admitted original, one selected plane identity, exact lineage | extend existing contracts, not new Material registry |
| Native plane manifest | immutable bounded value document attached to material representation | candidate value object, not independent CRUD entity |
| Calibration / quantitative metadata | manifest values + validity state, no mutable master | embedded logical contract, no new calibration table by default |
| Annotation revision / objects / RLE | existing revision truth bound to grid and plane identity | reuse |
| Work Registry / task lease / review | existing access, workflow, immutable decisions | reuse |
| Project taxonomy / task policy | category_code/title, explicit coverage and guideline version | reuse |
| Source group authority / dataset locks | existing source groups plus reviewed multi-source cohort semantics | schema delta OPEN; preserve historical source group identity |
| Privacy attestation / scientific reference | versioned authority evidence and protocol references; no raw patient mapping | candidate bounded references; physical persistence OPEN |
| ContentStore / SQLite / delivery | shared ST storage plan and versioned exchange | reuse |

No new Patient, Study, Series, Specimen, Calibration, MedicalAnnotation, MedicalDataset or parallel Review entity approved. A source hierarchy is logical provenance, not a mandate for tables. Any proposed new entity or relation requires concrete BSR, invariant that cannot be expressed by existing model, alternative analysis, cardinality/lifecycle/authority/retention, schema migration and approval. Do not remove UNIQUE(project,group_id) merely to make tests pass: preserve existing source identity and explicitly qualify many-source cohort relation/alias semantics and old split locks first.

## 3. Направление A — Native Pixels (NP)

| ID | Нормативное требование | Приёмка |
|---|---|---|
| NP.01 | Хранить exact raw source SHA/size и immutable native encoded SHA/size раздельно; не путать raw endian/codec и normalized decoded values | independent digest и pixel oracle; replay historical PNG без изменения bytes |
| NP.02 | Явный encoding/version dispatch до чтения/декода; неизвестный формат блокировать, NPY не передавать legacy PNG parser | positive/negative route matrix; unknown/renamed/truncated отказ |
| NP.03 | Кандидат restricted NPY 1.0: scalar HWC, C-order, descriptors `\\|u1`, `<u2`, `<i2`; normalize endian только value-preserving | target matrix 3 OS; dtype/shape/value/byte oracle |
| NP.04 | Проверить encoded bytes, header, dimensions, checked multiplication, payload length и decoded budget до allocation; запрет pickle/object/structured/float в initial proof, NPZ, trailing bytes, unsupported layout, extra/duplicate header keys | malformed/bomb/overflow, unsupported source combinations, no partial publication |
| NP.05 | Native samples не меняются из-за display, AI, save, review или export; validity/padding отдельно, не заменять неизвестные значения нулями | before/after native SHA + маска/geometry equality; reopen/replay |
| NP.06 | Native source selection explicit: page/frame/plane/channel, zero-based internal index, source index mapping documented; не угадывать оси | asymmetric fixture, first/last/out-of-range/ambiguous selection |
| NP.07 | Derived display/projection cache keyed by exact plane + projection version/params; invalidate stale AI/prompt result on identity change | cross-plane/cache mismatch, cancel/restart, stale completion rejected |
| NP.08 | Native ROI/SARA — exact source-backed slice with fixed H/W, inherited lineage/group, no padding/resampling/hidden intensity change; rotation/flip disabled by medical default | source bounds, exact sample/mask oracle, inaccessible parent blocked, independent review, TRAIN-only |
| NP.09 | Training projection explicitly declares dtype/channel/order/range/units/validity/resize/target mapping; never infer from display; fit stats TRAIN only | independent actual bytes→tensor/target consumer with oracle |
| NP.10 | Preserve legacy JPEG/PNG/video and v2/v3.0/v3.1, two-file delivery; no mass conversion or fake empty BLOB | exact historical replay/export, upgrade rollback/reopen, 3 OS |

Примечание к NP.03: чтобы избежать неоднозначности таблицы, точные строковые дескрипторы: `|u1`, `<u2`, `<i2`. Proof bounds: H/W 1..4096, channel=1, header<=1024 B, payload<=64 MiB; максимально достижимый payload для текущего allowlist 32 MiB (4096² x 2). Это не production decoder budget; не расширяет существующие storage limits. RGB и другие TIFF/DICOM combinations допускаются отдельной матрицей, не автоматически. Не добавлять второй бинарный codec.

### 3.1 Native Plane Manifest — MR.R5 / IA.04 (logical candidate)
Нужен один неизменяемый canonical manifest, привязанный к native plane, не новый registry. Ниже logical field groups; точные JSON keys/limits/optional rules, public wire version, physical columns — утверждение MR.R5/IA.06/07 после independent Java/Python oracle. Идентификатор кандидата NATIVE_PLANE_1 внутренний, не public DTO version.

| Группа | Required semantics |
|---|---|
| encoding | явный manifest encoding ID/version |
| source | project-scoped sourceId/version, source SHA-256/size, admitted format/origin, verified authority reference for prepared derivative |
| selection | explicit page/frame/plane/channel selector, source index mapping, parent grid/ROI relation |
| samples | exact NPY SHA/size, H/W/C, dtype descriptor, C layout, channel semantics |
| decoding | decoder ID/version, approved decoding/value-preserving normalization policy |
| geometry | grid identity, coordinate convention, calibration state/space, origin, vectors/units when verified, source→plane transform |
| quantitative | units or UNKNOWN, validity/padding rules, exact transform ID/parameters or explicit not evaluated |

Canonical encoding candidate: UTF-8 strict, deterministic sorted keys and compact separators, explicit Unicode code-point policy (no implicit normalization; reject unpaired surrogates), no duplicate/unknown fields, nonfinite, implicit coercion or bool-as-int. Bounded exact integer counts/indices; fractional metadata as canonical decimal strings (no exponent, plus sign, signed zero, redundant leading/trailing zeros); lengths/ranges/rounding and vector tolerance require owner-approved schema and independent fixtures. Do not use arbitrary JSON serialization as accepted wire standard. SHA-256 covers exact manifest bytes, no self-hash, no subsequent approval/receipt inside identity. New source/selection/grid/calibration/transform/decoder-policy/pixel change creates new identity and review; display parameters do not. Authorization binds project/material/revision/policy/taxonomy/group/authority at existing submission/review boundary; a matching hash alone cannot authorize. Verify canonical serialization and actual referenced bytes separately. Reject stale/mismatched source/frame/dtype/shape/digest, swapped project, rehashed tamper, missing authority, altered calibration; prove display changes leave identity unchanged. Candidate approval requires full schema + golden UTF-8 vectors + independent Java/Python read/hash + semantic negatives; this document alone not MR.R5 PASS.

### 3.2 MR.R5: concrete internal serialization candidate for qualification
Proposed narrow initial grammar for synthetic scalar planes, subject to independent review. This is not a public API schema. One fixed root with required keys encoding/source/selection/samples/decoding/geometry/quantitative; no extension keys or optional ambiguous defaults. Each nested variant uses exact allowed fields; unsupported variants rejected, not ignored. Detailed field-by-field schema remains TZ.RQ.1 deliverable; no code based only on logical table.

| Item | Proposed initial contract / negative cases |
|---|---|
| Encoding identity | NATIVE_PLANE_1; unknown identifier rejected |
| Identifiers | existing opaque project/source references (ASCII token 1..128 chars candidate); no filenames, raw patient identifiers or free text |
| SHA-256 | exactly 64 lowercase hex characters; actual bytes and length independently checked |
| Integer | strict JSON integer token, not bool/float; nonnegative count/index as appropriate; cap <= 9007199254740991; stricter field bounds apply |
| Decimal | string matching -?(0 or nonzero digit followed by digits)(optional dot and digits ending nonzero); zero only "0"; no exponent, +, leading zero, trailing fractional zero, -0, NaN/Inf; proposed max 32 chars incl sign/dot and <=16 fractional digits, independent precision review OPEN |
| Serialization | fixed ASCII keys, lexicographic ASCII key order recursively; strict UTF-8 without BOM; compact separators, no trailing newline, duplicate keys rejected at parse time, exact re-encode equality; reject unpaired surrogates; canonical escaping for quote/backslash and control characters; no Unicode normalization |
| Manifest size/depth | proposed synthetic design cap 16 KiB UTF-8, depth <=8; bounded parse before allocation, explicit max counts per nested variant; not production budget |
| Selection | explicit zero-based indices for each admitted axis; single plane no implied frame selection; no ambiguous missing vs null; external source index map mandatory |
| Geometry/quantitative state | tagged verified/unknown/unsupported variants; unknown has no invented vectors, units or transform; reject conflicting state/payload |
| Authority | source/plane relation bound by trusted existing authority at use; self-recomputed hash not authorization; no credentials/PHI in manifest |

Canonicalization proof uses independent implementations, not Python output compared to itself. Provide exact byte golden vectors for sorted nested keys, ASCII escaping and rejected duplicate keys, numeric edge cases (1 vs 1.0, -0, decimal string variants), same data different property order/noncanonical raw bytes, stale digest, altered source/selection/dtype/grid/calibration/units and wrong project. Initial canonical manifest strings constrained to allowlisted ASCII tokens and decimal strings; any future free Unicode field requires explicit escaping/order vectors in both Java/Python. Full nested field grammar, exact optionality, size/depth/decimal bounds and key casing must be owner-approved; no use of these proposed numbers as medical precision requirements. Verify actual native file length, dtype, shape and exact SHA independently of manifest schema. A cryptographic digest over changed metadata only creates a new candidate identity; it must still fail if inconsistent with trusted parent/selection/authority. Do not hash UI display, receipt, mutable access status or mutable review outcome into plane identity. Verify authority and revision separately at every affected business commit.

### 3.3 Format admission and deterministic failure
For each decoder candidate enumerate exact format version, codec/transfer syntax, compression, photometric, samples/channels, endian, BitsAllocated/BitsStored/HighBit and signedness when applicable, source page/frame semantics, decoded dtype, max encoded/decoded bytes, peak worker memory, temporary disk, timeout/cancel, dependency license/SBOM and independently generated fixtures. Default deny unknown combinations. Never assume every DICOM/TIFF with a supported extension is safe. Distinguish unsupported but valid input from corrupt input, resource denial, privacy denial, unauthorized source and integrity mismatch using safe stable diagnostic reasons (logical categories, not new workflow statuses). No raw filenames, tags or pixel content in routine errors. In first proof use synthetic scalar arrays only; real scientific TIFF RGB/other layouts require separate qualification, no automatic support. All decoders remain locked until TR.R7 and relevant MED gate.

### 3.4 ER.01 — Identity and nested manifest contract (TR.01–02)
Define distinct identities without adding independent CRUD entities:
| Identity | Exact subject | Changes / does not change |
|---|---|---|
| source SHA | exact admitted file bytes and length, scoped source ID/version | change admitted bytes creates new source version; not proof of authorization |
| canonical SHA | exact restricted NPY bytes and length | equal samples/encoding can share SHA; not equivalent plane or patient identity |
| plane manifest SHA | exact canonical manifest bytes including source/selection/grid/decoding/quantitative identity | changes in bound scientific semantics create new plane; display/lease/review not included |
| annotation revision | existing project/material/revision plus plane manifest SHA, task/taxonomy and immutable annotation/receipt | stale plane or taxonomy rejected, no rebinding old approval |
| projection identity | scoped plane/manifest + projection policy/version/parameters and actual derived input/target digest; AI also model/preprocessing/prompt identity | display/AI/training projections distinct; new input cannot reuse stale result |

Minimal nested schema candidate for **synthetic scalar first proof**. Tables define exact required keys per variant; all others prohibited. No implicit null/default; tagged variants specify their required keys. JSON Schema Draft 2020-12 candidate with additionalProperties=false at every object, strict parser/canonicalization and semantic validator separately. This table is the field contract input to executable schema/golden vectors, not an implemented schema or public wire version.

| Object / variant | Exact candidate keys (type and meaning) |
|---|---|
| root | encoding (literal NATIVE_PLANE_1), source, selection, samples, decoding, geometry, quantitative |
| source local | origin=LOCAL, projectId, sourceId, sourceVersion, sha256, sizeBytes, format; admitted source bytes present and verified |
| source prepared | origin=PREPARED, projectId, sourceId, sourceVersion, sha256, sizeBytes, format, parentRef, parentVersion, parentSha256, authorityEvidenceRef; sha256/sizeBytes describe actual admitted derivative source; parent digest is attested not locally replayed |
| selection | axes (object of explicit axis indices; initial proof exactly plane and channel, both 0), parentGrid (height,width), roi (x,y,width,height); root full-grid ROI mandatory, derived selection must bind verified parent/transform |
| samples | encoding=NPY_1_0, sha256, sizeBytes, height,width,channels=1,dtype,layout=C,channelSemantics=SCALAR |
| decoding | decoderId, decoderVersion, policySha256; pinned deterministic decode/conversion, source layout/endianness/bit policy included in bound policy and source evidence |
| geometry unknown/unsupported | state=UNKNOWN or UNSUPPORTED; no physical coordinates/units; grid identity comes from source/selection/samples |
| geometry verified | state=VERIFIED, spaceId, unit, origin, columnVector,rowVector; vectors exactly 3 canonical decimal strings; source space/region authority and derivation bound in evidence |
| quantitative unknown/unsupported | state=UNKNOWN or UNSUPPORTED, validity; no invented units or transform |
| quantitative verified identity | state=VERIFIED, transform=IDENTITY, unit, validity |
| quantitative verified affine | state=VERIFIED, transform=AFFINE, unit,slope,intercept,validity |
| validity all-valid | kind=ALL_VALID; requires verified source semantics, never default for unknown |
| validity interval | kind=INVALID_STORED_INTERVAL, lower,upper (strict signed integers in stored dtype domain, inclusive) |
| validity unknown | kind=UNKNOWN; quantitative statistics/training admission blocked unless an explicitly approved consumer policy proves safe handling; never substitute all-valid |
| validity mask (future variant) | not admitted in first proof; if a rule cannot reproduce validity, require separately reviewed bit-exact aligned mask reference (SHA,size,grid and encoding) and object-set protection, otherwise block affected path |

IDs/versions use §3.2 bounded ASCII tokens or strict positive integer source versions, SHA fields exactly 64 lowercase hex, sizes positive bounded integers, height/width/ROI dimensions positive within approved limits, x/y nonnegative, checked bounds. Candidate axes only plane/channel for first synthetic proof, zero-based; page/frame/C/Z/T variants require separate exact grammar before corresponding format activation. Root ROI dimensions equal samples H/W, crop lies inside parent grid, no implicit resize/rotation; external prepared mapping validated by authority rather than fabricated local parent replay. A derived plane must bind immutable parent identity through existing lineage; exact wire field for that binding, format token/units/space allowlists and variant-specific semantic rules require TZ.RQ.1/2 approval. Unit is an approved token with declared semantics, not arbitrary string (no implied HU); synthetic fixtures use explicit synthetic token. VERIFIED quantitative requires known validity for qualified numeric use; zero affine slope denied in initial candidate unless separately justified. Decimal grammar and bounds §3.2 remain candidate pending precision review. No public schema version, table or decoder activation.

Golden vectors required: same pixel SHA different source/space/unit -> distinct plane identity; display-only change -> same plane identity; unknown/extra/duplicate field at any nesting, missing required field, wrong variant/null, noncanonical numeric syntax, wrong size/dtype/shape, rehashed forged parent and stale/wrong project all rejected by relevant layer. Validate parse bounds -> schema -> canonical bytes -> actual referenced bytes -> semantic/source/authority/revision bindings. Independent Java/Python byte/hash and semantic oracle; no library defaults assumed identical. All vectors must have fixed exact input/expected bytes/hash and result before implementation. No claim that prose alone is an executable schema or independent acceptance.

### 3.5 ER.02 — Stored bit interpretation and validity (TR.03–04)
Initial DICOM admission candidate: only explicitly qualified integer scalar MONOCHROME1/2 combinations, with BitsAllocated 8 or 16, 1 <= BitsStored <= BitsAllocated, HighBit=BitsStored-1, PixelRepresentation=0 or 1, exact selected frame/sample count, approved native transfer syntax and byte order. Other encodings/photometric/compression require separate admission. Do not apply a signed cast before interpreting the stored bits. For an independently read unsigned container word w and b=BitsStored, stored code u=w AND (2^b-1); unsigned S=u; signed S=u-2^b when u >= 2^(b-1), else u. Unused bits are not part of stored sample; any separate overlay/privacy semantics must be handled by qualified admission. Source bytes unchanged. No double sign-extension if qualified decoder already returns correctly interpreted values; independent oracle checks decoder output, not another pass over presumed normalized samples. Reject inconsistent bit fields, unsupported endian/packing and sample counts, not silently correct headers.

| Synthetic container / policy | Expected stored value |
|---|---|
| 0x07FF, signed 12-bit | 2047 |
| 0x0800, signed 12-bit | -2048 |
| 0x0FFF, signed 12-bit | -1 |
| 0xF800, signed 12-bit (unused bits ignored) | -2048 |
| 0x0FFF, unsigned 12-bit | 4095 |
| 0xFFFF, signed 16-bit | -1 |
| b=12, HighBit=15 in initial allowlist | REJECT |
| selected frame truncated / wrong sample count | REJECT |

Native dtype chosen to represent the exact allowed range (uint8/uint16/int16; signed 8 may be losslessly represented in int16 only by explicit policy). Pixel Padding Value and optional range mapped in stored-value space; verify signedness and inclusive interval, do not reinterpret padding as valid after rescale. Separate three concepts: physical sample validity V, annotation supervision/coverage S, and class/instance target Y. V=0 never becomes a valid quantitative value; S=0 never becomes verified negative; valid background is explicit supervised label, not inferred from V. Candidate deterministic rule ALL_VALID or INVALID_STORED_INTERVAL when reproducible from admitted source semantics, UNKNOWN otherwise; no mandatory second full mask if derivable. Derived ROI inherits exact cropped validity; any future stored validity mask must be aligned and verified in atomic object set/backup. Quantitative affine/LUT and display pipeline validated separately, no overwrite native samples; unsupported transform or units block quantitative claim. Scientific loader must explicitly declare treatment of V and S; no silent zero-fill as valid data.

## 4. Направление B — Spatial Geometry (SG)

| ID | Нормативное требование | Приёмка |
|---|---|---|
| SG.01 | Canonical annotations on native grid, x=column, y=row; pixel-edge [0,W]×[0,H], centers (x+0.5,y+0.5) for integer indices | asymmetric non-square fixtures, exact boundary/mask oracle |
| SG.02 | Separate source/native/ROI/output/viewport and physical coordinate space; explicit transform chain and inverse for allowed operations; no viewport coordinates persisted | zoom/pan/HiDPI invariance, forward/inverse landmarks, crop origin |
| SG.03 | Calibration explicit VERIFIED/UNKNOWN/UNSUPPORTED logical state, coordinate-space and units; validated finite origin and independent direction vectors, spacing/region | known anisotropy/orientation, missing/invalid/conflicting calibration → pixel-only or fail |
| SG.04 | Physical length/area computed only for verified applicable region/space; no unsupported projection magnification or ultrasound/global scale | independent metric oracle; missing units/region/oblique tests |
| SG.05 | Image/mask grid, frame/plane, instance identity and overlap preserved; RLE authoritative where applicable, polygon derived/edited explicitly | bit-exact mask, same-class distinct instances, disconnected/overlap fixtures |
| SG.06 | Quantitative transform and validity separate from display; only qualified affine/LUT/units; do not infer HU from MR or arbitrary grayscale | signed samples, fractional slope/intercept, padding, clipping and unknown units |
| SG.07 | Window/Level/LUT/display never mutate native pixels/masks; explicit supported photometric/presentation semantics; no silent inversion of stored values | repeated display change + save/reopen exact SHA; modality-specific display oracle |
| SG.08 | DICOM SEG binary 2D exchange only exact source/frame/grid correspondence, segment number, stable instance/track mapping where supported; no implicit resample/union | independent decoder equality, wrong source/frame/orientation rejected, overlap preservation |
| SG.09 | Reuse magnifier, mask opacity and editor; pixel inspector distinguishes stored/quantitative/display values, units, validity; measurements only where verified | native GUI and offscreen Qt separate; labels/scale correct across HiDPI |

### 4.1 Coordinate and quantitative oracle candidate
Use P0 as physical center of first pixel, U as physical vector per increasing column, V per increasing row, expressed in the same verified space/units. For canonical edge coordinates (x,y):
```text
P(x,y) = P0 + (x - 0.5) U + (y - 0.5) V
length(delta x,delta y) = norm(delta x * U + delta y * V)
pixel area = norm(U cross V)  [or absolute determinant in 2D]
ROI first-center origin = P0 + x0 U + y0 V
```
For candidate synthetic P0=(10,20,30) mm, U=(0.5,0,0) mm, V=(0,2,0) mm: displacement (4,3) → sqrt(40) mm ≈ 6.324555 mm; pixel area=1 mm²; ROI at (x0=4,y0=3) first center=(12,26,30) mm. Physical polygon/mask area rules and tolerances require explicit independent oracle for geometry representation; no unsupported patient depth/volume. For DICOM source coordinate convention explicitly map source row/column spacing and direction cosines to U/V, do not swap axes or invent origin; index base conversion to external frame references qualified separately. Verify known landmarks and missing/degenerate axes. No general resampling in first native SARA.

Quantitative candidate affine oracle: stored int16 values [-1024, -1, 0, 1000], slope=0.5, intercept=-10; result [-522,-10.5,-10,490] in synthetic declared units, **unless padding/validity excludes a sample**; e.g. if -1024 is padding mark invalid, not valid -522. No claim of HU for this fixture. Actual DICOM transform, LUT, window function, calibration and numerical precision require allowed modality-specific contracts before activation. Unsupported transform blocks quantitative use; display fallback must be explicitly qualified, never silently interprets invalid physical units.

### 4.2 Geometry oracle and failure contract (TZ.RQ.2)
Separate sample index (integer x/y), pixel-edge continuous coordinates, viewport, and physical coordinates. In a W×H grid an edge can lie on x=W or y=H; a sample index cannot. ROI integer bounds [x0,x0+w) × [y0,y0+h); preserve exact native dtype and validity subset. Reject noninteger, out-of-bounds or nonpositive ROI; no implicit clipping or padding. For raster mask area, count foreground pixels multiplied by calibrated pixel area only if the entire measured region has applicable constant calibration; continuous polygon area a distinct qualified metric, do not claim equality to raster mask area. Empty/unknown coverage distinct.

Additional candidate synthetic independent oracles:
| Case | Expected outcome |
|---|---|
| First center with P0=(10,20,30), U=(0.5,0,0), V=(0,2,0) | edge coordinates (0.5,0.5) -> (10,20,30) |
| Edge (0,0) in same fixture | (9.75,19,30), not first pixel center |
| Rotated grid U=(0,0.5,0), V=(-2,0,0), delta=(4,3) | displacement=(-6,2,0), length sqrt(40), area=1 |
| Nonorthogonal synthetic grid U=(1,0,0), V=(1,1,0), delta=(1,1) | displacement=(2,1,0), length sqrt(5), pixel area=1; only admit such source geometry if separately qualified |
| Equal/collinear vectors, zero vector, mixed units or conflicting frame | no VERIFIED calibration; block physical metrics; no automatic correction |
| Native grid H=3,W=5 with ROI x0=1,y0=1,w=3,h=2 | output H=2,W=3; center mapping exact; mask and values retain same selection |
| Padding -1024, signed affine example §4.1 | invalid first sample; no quantitative statistic including padding |
| Changed display params, zoom/pan, HiDPI | exact native SHA, geometry, revision and RLE unchanged |
| Wrong SEG source/frame/grid or unverified mapping | reject; no implicit resampling/union |

Numbers are synthetic mathematical oracles, not clinical measurement tolerances. Exact integer coordinate/index, dtype, mask and SHA comparisons required; for decimal/physical calculations compare against independent high-precision reference using prespecified absolute/relative tolerance, units and rounding for each supported source/measurement (OPEN approval). Actual DICOM orientation, row/column spacing, pixel-center mapping, per-frame references, signed stored values, modality vs VOI and photometric inversion must be mapped from the applicable approved standard and decoder version at MED.R4/R5, not inferred by extension or copied from display. Where calibration varies, is missing or not physically applicable to region, show pixel-only and reason; do not imply patient-space accuracy. Window/Level display test oracle to use declared supported function and edge behavior; no clinical presets declared verified here.

### 4.3 ER.03 — DICOM mapping and SEG/ROI contract (TR.05–06)
For admitted patient-plane DICOM Image Plane Module: Image Position (Patient) = center of first transmitted pixel P0; Image Orientation (Patient) first triplet R describes direction along a row (increasing column), second triplet C along a column (increasing row). Pixel Spacing is [rowSpacing,columnSpacing] in mm. Thus U=columnSpacing*R and V=rowSpacing*C. Validate finite coordinates, applicable Frame of Reference, unit norms and orthogonality within independently approved tolerance, positive applicable spacings and supported plane; no automatic normalization of invalid orientation. Missing/unverified geometry permits only explicitly qualified pixel-space workflow, not patient-space measures/SEG mapping. General nonorthogonal synthetic oracle in §4.2 is not an admitted DICOM geometry. External frame numbers and internal indices mapped explicitly, never guessed. Example R=(0,1,0), C=(-1,0,0), rowSpacing=2, columnSpacing=0.5, delta=(4,3) gives (-6,2,0) mm, length sqrt(40). Reject swapped spacing/axes, stale frame or conflicting coordinate space.

First SEG path binary 2D only, declared supported SOP/encoding and exact source reference (SOP class/instance and frame where applicable), frame-of-reference and segment↔stable instance/category mapping. No class union of distinct instances unless explicit separately qualified semantic projection; preserve overlaps and disconnected components. Initial ROI export choices: (a) exact full native grid with complete verified supervision, or (b) separately admitted spatially explicit ROI SEG whose source reference, origin, pixel spacing, orientation and integer ROI mapping are independently verified. Never pad outside annotated ROI with zeros and call unknown anatomy negative; embedding ROI in full grid permitted only when all outside-ROI values are independently established for the intended target or supported explicit coverage semantics are preserved by the consumer. Otherwise BLOCKED, not automatic full-grid SEG. No resampling or arbitrary rotation in this first contract. DICOM can describe SEG on a different grid; Universal2D intentionally restricts its initial accepted subset, not a claim about the full standard.

Required fixtures: asymmetric H/W and non-byte-aligned binary frame dimensions, exact bit packing and legal even-length final padding under approved transfer syntax, multiple segments/frames and order/reference mapping, same-class overlaps, wrong source UID/frame/spacing/origin, missing geometry, invalid segment reference, truncated/trailing/unsupported encoding, ROI outside parent and unknown outside ROI. Independent reader compares exact decoded mask, spatial references and segment identity, not same exporter roundtrip only. Pin relevant DICOM edition and conformance subset before MED.R4–6. References: DICOM [PS3.3 C.7.6.2 Image Plane](https://dicom.nema.org/Medical/dicom/2023e/output/chtml/part03/sect_C.7.6.2.html), [PS3.3 Segmentation modules](https://dicom.nema.org/Medical/Dicom/current/output/html/part03.html), [PS3.5 data structures/encoding](https://dicom.nema.org/medical/dicom/current/output/html/part05.html). These references guide qualification; no DICOM conformance claim here.

## 5. Направление C — Medical Privacy & Authority (MP)

| ID | Нормативное требование | Приёмка |
|---|---|---|
| MP.01 | Privacy admission before normal import/cache/thumbnail/outbox/log/AI; only synthetic or independently verified deidentified source until MED.R7 | denied input creates no normal material, temp/log/artifact inspection |
| MP.02 | Deidentification policy version + trusted attestation; pseudonymization not proof of anonymity; inspect metadata/private tags/EXIF and burned-in identifiers; unknown/unverified blocks | synthetic identifiers in metadata, pixels, filenames and archive entries; fail closed |
| MP.03 | No PHI or reversible identity mapping in normal workspace, receipts, routine logs, CI artifacts, exports; opaque approved references only; no raw PHI sent to external AI | log/export/crash/backup scan and egress test; restricted authorized source flow only |
| MP.04 | Prepared external plane: trusted authority binds admitted parent source/hash/version, exact selection/geometry/plane hash, deid state, allowed project/group; no fake parent replay | altered parent/selection, stale/wrong project, absent authority rejected |
| MP.05 | Reuse project membership, task lease, immutable receipt/review; no self-review, stale/foreign/revoked permission, no automatic approval | independent reviewer, concurrency/revocation/rework, immutable previous archive |
| MP.06 | Authority-owned opaque patient/specimen/experiment group; link all dependent studies/series/frames/ROIs/derived samples and verified aliases, namespaced by approved identity authority | grouping oracle, same group across different sources, alias conflicts, missing group blocked |
| MP.07 | Split connected components of verified group, source, exact content and approved duplicate relations; freeze cohort/seed, no group across TRAIN/VAL/TEST, no leakage via derived or normalization | adversarial shared patient, multi-source, transitive duplicate and conflicting existing split |
| MP.08 | Only reviewed eligible revisions enter recipe; superseded/unknown/invalid/unauthorized excluded; SARA only approved TRAIN, derived inherits group | leakage/negative/partial/rework fixtures, no trainingEligible from MOCK |
| MP.09 | Source retention, controlled backup/access, revocation and recovery governed by authority and applicable policy; no automatic deletion of original or unknown scratch; report limitations | restore/revocation/access proof, no stale permission, no PHI in evidence |

Privacy is a hard boundary, not a quality warning. For verified deidentified inputs, original preserved means exact admitted source bytes, not a mandate to copy identifiable pre-deidentification original into Desktop. Parent identifier mapping stays under separately authorized authority; no new PHI registry or raw patient fields introduced by this TZ. DICOM header anonymization alone insufficient (pixel overlays/private tags/burned-in text); no promise of fully automated detection. Any processing of unverified input outside normal storage requires separately approved bounded privacy workflow; otherwise reject. Unknown groups block patient-level scientific qualification; do not guess from filenames, raw UID strings or digest alone. Group identifiers are not proof of identity or anonymization. Cross-dataset/institution generalization not claimed without coverage and alias agreement. LOCAL/MOCK never LIVE authority, trainingEligible=false.

### 5.1 Threat model and trust boundaries (TZ.RQ.3)
Assets: admitted raw bytes, native plane/mask, manifest, taxonomy/task policy, receipt/review, group references, cache/staging/backup/delivery and evidence. Actors: untrusted input/decoder, annotator, independent reviewer, Team Lead, authority, local OS/process, export consumer. MOCK identity is simulation, not actual authentication or hostile-user sandbox. Trust boundary begins before ordinary import; no identifiable real data in qualification fixtures. Synthetic sentinel strings only.

| Threat ID / entry point | Control | Required evidence |
|---|---|---|
| TH.01 local file / import | admission attestation and scoped source identity before normal workspace writes | denied source leaves no asset/object/thumbnail/outbox; inspect temp/log |
| TH.02 metadata / filename / burned-in identifier | verified deidentification policy covers metadata/private tags, overlays/pixels, file paths and derived names; no automatic claim from tag removal | independent synthetic sentinel fixtures, reject unverifiable pixel/metadata |
| TH.03 malformed decoder / container | bounds before decode, strict allowlist, no pickle, unsafe path/extraction or unsupported compression; quarantine only separately approved | bomb/traversal/oversize/unknown encoding, cancellation and no partial publish |
| TH.04 spoofed prepared plane / replay | verify trusted parent/selection/hash/version/project/group/deid attestation; recheck authority at commit | rehashed tamper, stale grant, foreign project, absent parent evidence |
| TH.05 role misuse / revoked access | existing role/membership/lease, no self-review, atomic claim/decision; revalidate on submit/review/export/restore | foreign, revoked, stale, concurrent, immutable old receipts |
| TH.06 cross-scope CAS/cache/dedup | scope authorization separate from digest; no unauthorized hash-existence or content access; no cross-project cache reuse by default | same SHA across projects, unauthorized read/copy/preview denied |
| TH.07 logs / crash / evidence | safe diagnostic codes and opaque IDs, no raw tags/file paths/pixels/PHI, no unapproved external inference/telemetry | scan synthetic sentinel across logs/artifacts/crash/exports; egress negative |
| TH.08 backup / local access / retention | admitted scope, OS/ACL and recovery policy, verified restore in separate root; no unsupported encryption/privacy claim | access/restore/revocation/retention tests; actual encryption/key policy separately approved |
| TH.09 grouping / leakage / linkage | authority-owned opaque cohort group, reviewed alias links, connected components and immutable split locks | multiple sources same patient, transitive links, exact duplicate, unknown group, conflict and rework |
| TH.10 supply chain / external AI | pinned trusted decoder/model artifacts and licensing, no unsafe checkpoint loading, local qualified inference only | hashes/SBOM/license/adversarial artifact/egress checks |

Proposed sequence: source authorization + deid evidence -> bounded isolated validation (only synthetic/verified deidentified; any unverified-input handling needs separate approved boundary) -> validated plane and manifest -> scope-bound storage publication -> existing revision/outbox/review -> approved dataset/export. Denied source creates no normal persisted content; error evidence uses safe reason only. No promise that software can fully detect burned-in PHI, infer anonymity or guarantee legal compliance. Pseudonymized references may remain sensitive; access/retention and applicable jurisdiction/ethics/usage approvals are independent operational gates. Never put patient identifiers or reversible mapping in fixtures, Git, report or normal Desktop. Actual LIVE auth, encryption at rest/in transit/key recovery, incident response and retention/deletion obligations require separate authority/security design and evidence before real-data use. No change to original retention by this TZ.

### 5.2 Group identity and recipe oracle
Preserve existing source-group identity; cohort dependency is not identical to source SHA. The dependency graph includes all authorized known dependency evidence in the qualification scope: eligible and excluded materials, historical/superseded revisions, source/parent nodes, verified cohort/alias links and existing split locks. Compute connected components before filtering the eligible current reviewed revisions; excluded vertices can transmit links, but never become export items or authorize access. Use authority-provided opaque links only; no unauthorized data access or global cross-project matching. Edges: same verified patient/specimen/experiment group (highest approved dependency), same source lineage, derivative relation, exact canonical digest and explicitly adjudicated duplicate/alias evidence. All connected components indivisible. Scope and alias registry authority explicitly defined; no automatic identity linkage from raw UIDs/names. Unknown group cannot silently become unique independent patient. For patient-level qualification block or exclude per approved protocol with disclosed counts; do not relabel as negative. Existing published snapshot not rewritten. If a newly verified link joins two conflicting frozen splits, new freeze denied, quarantine conflict for owner review/versioned dataset decision; historical claims explicitly reassessed, not silently moved.
Synthetic example: A1/A2 share patient P, A2/B1 share exact canonical SHA, B1/B2 share patient Q. Even if A2 or B1 is excluded or superseded, the verified links still connect A1 and B2. All four form one component, even if source digests differ. If P TRAIN and Q TEST locked, freeze rejected. Source-based legacy group locks unchanged until separate approved transition. Train/VAL/TEST split before SARA and fitting any data-dependent normalization; derived material inherits group and cannot join VAL/TEST. Report scope of proof; zero verified cohort leakage does not mean global cross-dataset identity completeness.

### 5.3 ER.04 — Privacy attestation and local security boundary (TR.07–08)
Required logical attestation, via existing authority and separately agreed DTO/security contract: issuer/authorityRef, evidenceRef/version, exact admitted source SHA/size and source version, deidentification policy/version and applicable options, verification method/reviewer role, project/use scope, issue/expiry or explicitly approved validity policy, current revocation/grant state and parent/plane binding for prepared sources. Immutable evidence reference may be bound to provenance; mutable permission/expiry/revocation is verified separately at admission and each affected commit/use, not hashed into immutable pixel identity. Bare boolean deidentified=true, self-asserted hash, missing issuer, wrong project/usage, stale/expired/revoked attestation or changed bytes fail closed. Synthetic sources are explicitly labelled and separate from verified real deidentified evidence. No new Patient or PrivacyAttestation CRUD table approved. Attestation transport, signature/trusted service verification, replay/clock/offline policy and actual LIVE authority are OPEN.

| Responsibility | Candidate owner and admission evidence |
|---|---|
| application | scoped path/access checks, no self-review, no PHI logging, no unapproved external model calls; synthetic negative tests |
| managed OS/workspace | user/ACL separation, disk encryption policy, protected temp/cache, swap/crash dumps and backup access; verify configuration on target devices, do not claim app encryption |
| authority | permitted use, source deid evidence, identity mapping outside Desktop, membership/lease/revocation and allowed offline policy; real authentication qualification separate |
| operations/data custodian | key recovery/rotation, encrypted transfer/backup where required, retention/deletion, incident response and legal/ethics/license checks; approved runbook and restore/incident exercise |

Offline revocation cannot be proven current without trusted refresh: deny protected new use/submit/review/export/restore when grant freshness cannot be established under approved policy; preserve existing work safely, no automatic erasure. Define whether already-admitted local annotation may continue in approved offline interval, distinct from authoritative commit. No reliance on MOCK as security boundary. Revalidation at restore/export and revocation before publication must be tested. Deidentification covers identifiable metadata, private tags, graphics/overlays, pixels, recognizable features and derived filenames; no automatic guarantee based on tag stripping. See DICOM [PS3.15 E.3 confidentiality options](https://dicom.nema.org/medical/dicom/current/output/chtml/part15/sect_E.3.html). No real identifiable inputs in current scope.

### 5.4 ER.06 — Complete dependency graph and duplicate governance (ML-RV.01–02)
Compute components from full authorized dependency evidence before eligibility projection (§5.2). Include historical locks and excluded intermediates without exporting them. Example A eligible -> B excluded -> C eligible: A/C same component; locked TRAIN/TEST conflict rejects freeze. No inference that unknown groups are unique. Freeze evidence version/digest, component membership and eligible revision universe; recheck all at atomic snapshot commit; authority changes invalidate preview. Preserve historical snapshots and explicitly reassess affected scientific claim after newly discovered linkage.

Three duplicate layers: exact raw/canonical SHA (L1), verified source/derivative lineage (L2), near-duplicate candidates across recoding/crop/scale (L3). L3 only bounded, policy/versioned candidate generation + authority/expert adjudication; never identify patient from visual likeness, no automatic merge/deletion or arbitrary similarity threshold. Unresolved material dependency that may cross splits blocks affected scientific freeze or excludes the entire uncertain component per approved policy with report; absence of candidate does not prove global nonduplication. Record candidate search scope, algorithm/version, limitations, reviewed dispositions and exact evidence. Scientific split unit at highest verified dependency; unknown identity coverage reported, no cross-dataset guarantee. Tests: transitive excluded bridge, new alias links conflicting existing split, recoded duplicate adjudicated same/different, unresolved candidate, group evidence update during freeze, derived ROI and TRAIN-only normalization leakage.

## 6. Направление D — Scientific Quality (SQ)

| ID | Нормативное требование | Приёмка |
|---|---|---|
| SQ.01 | Explicit task coverage and guideline version: complete/partial/verified negative/unknown/ignore semantics per existing policy, no new workflow statuses by default | absent labels not negative, incomplete detection blocked, ignore-aware consumer |
| SQ.02 | Separate technical validity, human-assisted proposal, independent reviewer approval and scientific reference; no confidence-score acceptance | raw proposal/rework/approved revision traced; unauthorized auto-approval rejected |
| SQ.03 | Independent reference protocol: qualified annotators, frozen guideline/cohort, repeated reading by two experts on prespecified subset, agreement and adjudication, uncertainty | blinded/reference provenance, reproducible inclusion/exclusion, missing expertise → OPEN |
| SQ.04 | Metrics and thresholds preregistered by task/modality, sample size rationale, unit of analysis, matching/empty/ignore rules, clustered CI when applicable | independent metric oracle including empty/absent/partial cases; no post-test threshold tuning |
| SQ.05 | Human-assisted evaluation vs manual and raw proposal: same rubric, paired/counterbalanced cases, include all failures/refusals; report final quality and actual correction/interaction/time | representative frozen cohort and independent assessment; no productivity claims from synthetic tests |
| SQ.06 | Modality-specific IQA advisory blur/contrast/noise/clipping/artifacts/resolution; technical corruption/privacy/authority hard fail; no auto enhancement/deletion or disease-associated bias | hard/soft separation, missing metrics NOT_EVALUATED; expert rationale only for advisory |
| SQ.07 | Deterministic dataset snapshot, group split before augmentation and fitting normalization; exact taxonomy/policy/recipe/manifest/receipt identity | rerun same plan, stale/concurrent lock rejection, zero leakage in verified cohort |
| SQ.08 | Per-profile training projection from native representation, valid units, channel/order, dtype, normalization, interpolation/ignore/label mapping | independent actual tensor/mask/SEG consumer; preserve target geometry, nearest-neighbor categorical masks |
| SQ.09 | Dataset Card within existing two-file versioned contract; provenance/license/usage, group counts, distributions, exclusions, reference and preprocessing/metric versions, known limits | independent consumer, manifest/summary parity, no PHI, reproducible exact bytes |
| SQ.10 | External-test/domain shift and subgroup reporting where evidence supports; no unsupported external generalization | acquisition/site/scanner/protocol strata, sample count, external holdout or explicit limitation |

### 6.1 Profile-specific scientific acceptance
| Profile | Candidate metric family (choose before test) | Critical semantic case |
|---|---|---|
| CLASSIFICATION | AUROC/AUPRC, macro F1, sensitivity/specificity where applicable | unknown/multilabel supervision, absent class support |
| OBJECT_DETECTION | mAP, lesion/object recall, FROC if applicable | incomplete coverage blocks normal detection training |
| INSTANCE_SEGMENTATION | mask AP, instance precision/recall, count error | distinct same-class instances and overlap |
| SEMANTIC_SEGMENTATION | Dice/mIoU, surface Dice/HD95 with verified calibration, clDice if appropriate | ignore/unknown, absent class, thin structures |
| ANOMALY_DETECTION | AUROC/AP, FPR/recall at VAL-selected threshold | NORMAL requires verified reviewed evidence, no anomaly in normal TRAIN |
| ORIENTED_BOUNDING_BOX | rotated IoU/mAP | orientation/geometry symmetry and partial coverage |

No universal medical accuracy cutoff; each benchmark protocol defines metric, threshold, CI, sample size, modality, inclusion/exclusion, failure counting and reference before evaluation. Original autonomous COCO thresholds remain unchanged and quality FAIL separate from technical PASS; research only. Existing assisted 100-material pilot remains baseline gate, not scientific medical reference standard. LiteMedSAM ONNX FP32 sole research candidate; independent MAI.R1–R8 license/weights/export/CPU/quality/human gates, box-only initial scope, no activation here. Manual medical path not blocked solely by an unqualified optional AI model.

### 6.2 Scientific qualification protocol (TZ.RQ.4)
One versioned protocol per modality/task/target and intended research use, signed off by domain reviewer and dataset/ML owner before opening held-out results. No clinical claims or universal thresholds. Reuse existing policy/summary/manifest; protocol is evidence, not new workflow entity.

| Protocol field | Required decision before experiment |
|---|---|
| Population and scope | intended use, source/modality/site/device, cohort unit, inclusion/exclusion and usage/license/privacy |
| Reference standard | independent expert qualifications, guideline/version, complete vs partial/unknown coverage, repeated reading subset, agreement/adjudication, uncertainty |
| Split / leakage | frozen cohort manifest, patient/specimen components, seed/recipe and prior locks, pretraining overlap limitations, external holdout if available |
| Endpoint | primary metric, unit of analysis, object matching/threshold/ignore/empty rules, direction of improvement, meaningful acceptance threshold and sample-size rationale |
| Statistics | paired/cluster-aware analysis, confidence interval method/level, subgroup plan, missing/failure handling, no post hoc tuning on TEST |
| Assisted workflow | fixed model hash, projection/prompt protocol; manual vs corrected assisted, raw proposal separately; randomized/counterbalanced order where feasible, same rubric and independent blinded assessment |
| Efficiency | time from case start to accepted revision including correction, failed proposal and rework; interaction count, refusal and completion denominators |
| Consumer | actual frozen package bytes, independent loader dtype/channel/units/validity/target mapping, exact geometry oracle, TRAIN-only normalization fit |
| Reporting | cohort/material/group counts, per-class/support/scale, results and CI, failures and exclusions, domain shift, adverse cases, dataset card/limitations |

Technical integrity hard gates: exact native byte/value and reference identity, zero unauthorized/unknown-as-negative admission, zero cross-split verified dependency within admitted cohort, zero silent geometry/units mismatch, actual consumer acceptance. No averaged quality score can waive them. Scientific quality: threshold, confidence interval rule and sample count chosen in approved protocol; if no qualified experts/data, gate OPEN. For segmentation, define both-empty/one-empty and absent-class treatment before scoring; do not count ignored/unknown region as true negative, report denominators and failed requests. For calibrated HD95/surface Dice require valid physical scale; pixel-only metrics clearly labelled. For anomaly threshold select on VAL, not TEST. Report manual/assisted difference and uncertainty, no claim of AI benefit from technical success alone. Current 100-material human-assisted product pilot is a separate baseline requirement and does not itself define sufficient medical sample size.

### 6.3 ER.07 — Medical SARA scientific coverage (ML-RV.03)
SARA is sole user-facing augmentation; native integer fixed-size source ROI only, no new pixels, resize/padding/medical intensity transform or default rotation/flip. Original approval authorizes source revision, not completeness of newly visible area. Preserve exactly known geometry/objects/validity/coordinate mapping, then explicitly evaluate newly exposed regions, new targets, cut objects, negative/unknown/ignore coverage under applicable Task Policy. Never extrapolate known mask or assume unseen region background. Draft derived revision independently reviewed and approved before TRAIN admission; inherits full verified dependency component and source/manifest provenance. If parent context unavailable, reject local extraction or request separately qualified prepared derivative; no fake parent replay. Tests: exact sample/mask crop, new object in newly visible area, partially cut target, missing context, invalid padding, incomplete annotation blocked for detection, explicit semantic ignore accepted only by qualified consumer, pending/rework/superseded/VAL/TEST denied. SARA does not increase independent sample count; report originals vs derived and group count; no effectiveness claim without independent experiment.

### 6.4 ER.08 — Native training input/target projection (ML-RV.04–05)
One versioned projection contract per task/consumer, explicitly separate input, target, physical validity and supervision. Candidate logical fields:
| Input side | Target side |
|---|---|
| plane manifest SHA, native representation/units, dtype, shape/layout, channel order | exact annotation revision, taxonomy/task policy SHA, label/instance IDs, target dtype/shape/layout |
| validity V + explicit handling, quantitative transform, normalization fit reference | supervision S/coverage/ignore and target Y, valid background distinct from unknown |
| spatial mapping, resize/interpolation and output grid | corresponding target transform, categorical nearest-neighbor only when qualified, instance/overlap semantics |
| preprocessing implementation/version, frozen TRAIN statistics and digest | class mapping, loss/metric ignore rules, target bytes/digest and independent expected result |

Projection must be explicit, reversible in coordinate sense where required, not claimed lossless sample resize. SARA never uses training resize. Before acceptance compare object/class retention, instance count, small-object pixels, connectivity/topology, mask/ignore coverage and physical scale as appropriate; thresholds and exceptions prespecified by task. Nearest-neighbor does not guarantee small-object or thin-structure retention. If unacceptable loss, reject projection rather than change authoritative annotation, crop or tune TEST. Use actual package -> independent tensor/target reader, compare shape/dtype/channel/range/values and mapping against oracle. Freeze normalization fitted only on TRAIN with group/cohort/algorithm/parameters/digest; reuse unchanged on VAL/TEST. TEST labels not used for thresholds or preprocessing selection. Tests: tiny one-pixel target disappears, disconnected/overlapping instances, ignored region and invalid sample intersect, mixed units, target/image spatial offset, wrong taxonomy mapping, stale fit digest, VAL/TEST statistics leak. V and S never conflated.

### 6.5 ER.09 — Metric and reference qualification (ML-RV.06–07)
Extend §6.1–6.2 with metric applicability: large regions overlap plus boundary as relevant; small objects object-level recall/mask AP; thin structures connectivity/clDice and calibrated surface metrics if appropriate; cells/particles instance matching and count error; classification class support/AUROC/AUPRC. These are candidates, not a universal mandatory metric set. Require independent numeric oracle cases for perfect/misaligned/empty/one-empty/absent class, partial coverage/ignore, tiny object, disjoint components, overlap, duplicate detections, matching ties, anisotropic calibrated distances, failed proposal and excluded case. Define micro/macro/group aggregation, denominators, matching rules, surface sampling/unit/tolerance, zero denominators, missing values and failure treatment before held-out evaluation. No inflated perfect scores by treating unreviewed pixels/absent targets as verified negatives; no physical HD95 claim with unknown spacing. Report uncertainty and confidence interval at independent cohort unit, not treat correlated slices/ROI as independent.

Reference standard independent from evaluated model and annotator under study. Record domain qualification, guideline/version, reference creation and access/blinding, independent inter-rater agreement on prespecified subset, intra-rater repeat where relevant, adjudication of ambiguous/disagreeing cases, uncertainty/ignore and exclusions. No automatic promotion of model-assisted labels to independent ground truth; disclose model/pretraining/reference overlap and potential incorporation bias. Domain protocol sets sample size, clinically/scientifically meaningful endpoint and thresholds before test; no invented threshold here. Report cohort selection and missing reference coverage; no qualified expert/reference -> scientific gate OPEN.

### 6.6 ER.10 — Human-assisted scientific benchmark (ML-RV.08)
For each admitted task/modality, freeze reference cohort, paired manual vs corrected-assisted comparison and raw proposal diagnostic before evaluation. Same task policy, source representation, hardware/UI and stopping rubric; randomize/counterbalance case order and operator assignment to reduce recall/learning effects; prespecify washout or independent reader design if reuse threatens independence. Record all eligible assigned cases (including no proposal, refusal, abandonment, rework); time to independently accepted revision including correction/review loops or prespecified censored/failed completion handling, interactions, completion and quality. Raw proposal quality is not final annotation quality. Independent blinded assessment where feasible, no self-review. Prespecify acceptable quality difference (e.g. noninferiority margin where justified) and time/efficiency endpoint, paired/clustered CI analysis and rule for benefit claim; no fixed margin or sample count without domain approval. A speed improvement alone cannot waive quality, privacy or integrity. Poor assisted results block only the affected benefit/model claim; retain qualified manual workflow. LiteMedSAM remains research candidate until independent MAI gates; no automatic approval or model expansion. Baseline 100-material product pilot separate.

## 7. Source, storage and exchange (cross-cutting)

Reuse Storage R1.3 rather than create another migration. BLOB authoritative until authorized G3 candidate; G4 retirement separate approval; G5 post-retirement evidence. Existing metadata/revisions/legacy raw/canonical semantics preserved. Candidate explicit encoding discriminator + immutable manifest + role-specific references only after semantic closure and approved minimal schema delta; no DB version number fixed here, no fake empty BLOB. Bound per-role encoded/decoded/temp/cache/worker/package/backup budgets; preserve 50 MiB/60 MP raster, 256 MiB CAS object, separate video and LIVE bounds; native proof cap not production expansion. Respect disk admission guard (>=90% critical and estimated required space), no bypass. Measure actual decoder/Qt/AI/SQLite/CAS RSS separately with same fixture, p50/p95, cancellation latency, RTO; numerical budgets need baseline + owner approval. No automatic memory/disk scaling claim from storage proof.
Complete mandatory object set before metadata transaction; no partial published business material, preserve uncertain/orphan bytes for reconciliation, no distributed transaction. Validate hash/size/scope, exclusive publication, crash recovery, exact backup+restore SQLite and all protected CAS roles, old-client schema fence before mutation, concurrent workspace isolation, no destructive migration. Native prepared derivative must not duplicate inaccessible parent volume. Backup of admitted/deidentified scope only; retention governed existing policies.
Exchange: retain historical v2/v3.0/v3.1 byte behavior, existing two-file ZIP+summary. New native encoding/version/entry names/limits require consumer agreement; unknown version fails closed, no fallback to PNG, no implicit COCO integer ID as category_code; mlH915 code/title and version retained. Future SEG/native exchange independent decoder and source/plane/grid/instance checks. Java Data Factory foundation remains separately gated; no new endpoint/entity/table inferred; exact API/DTO compatibility and real HTTP authorization later. MOCK remains simulated, no LIVE/training admission.

### 7.1 Storage and contract admission crosswalk (TZ.RQ.7)
No parallel medical storage transition. Distinguish architecture plan admission (MR.R9/RQ.F1–7), candidate implementation (TR.R4/ST stages) and actual operational cutover (G3/G4/G5). A successful native CAS test is not migration evidence.

| Storage dependency | Medical consequence / evidence |
|---|---|
| RQ.F1/F2 full scan + semantic closure | classify every original/native/derived/manifest/mask/archive/backup role and actual consumer; legacy version dispatch |
| RQ.F3 measured resource baseline | separate encoded source, decoded native plane, validity, Qt display, AI/model worker, export and restore memory/disk/time; agree thresholds first |
| RQ.F4 minimal schema and version fence | no unapproved DB version/column; prove old client cannot mutate new workspace; explicit legacy exception |
| RQ.F5 object-set/business commit | all required native/source/manifest refs before metadata commit; crash/replay/stale authorization, protected orphans |
| RQ.F6 native compatibility | synthetic NPY matrix is supporting evidence; format/geometry/privacy/consumer still independent |
| RQ.F7 G0–G5 migration/recovery | one non-destructive plan, verified new-root restore, independent authority domain, actual owner approval; no hidden BLOB retirement |

Resource protocol: per-format/role test matrix actual encoded and decoded sizes, maximum supported dimensions, malformed/bomb rejection, peak RSS per process and concurrent-worker envelope, total workspace+WAL+staging+backup+protected legacy copy peak disk, cancel responsiveness, cold/warm p50/p95 and recovery time. Existing disk guard retained. Measure same fixture/OS/FS/hardware, record count and input hashes. Proposal budgets remain OPEN until owner approval; NPY synthetic max 32 MiB actual scalar payload is not proof of large medical runtime or sustained worker RSS. TR.R4 consumes approved storage plan; MED real format activation requires relevant runtime and recovery gates, not just documentation. G4 deletion/compaction separately authorized; no automatic deletion.

### 7.2 ER.05 — Operation-specific complete object set (TR.09–10)
Use existing ST.R1/RQ.F2 inventory and ST.R5 business commit design, not a second journal or registry. Define complete set per operation; verify only applicable refs, not require an annotation on initial import. Candidate role matrix:
| Operation | Required immutable object/reference set before business commit |
|---|---|
| local native import | admitted source bytes/ref+digest/size, native plane bytes, canonical manifest, validity evidence (rule in manifest or separately admitted mask), privacy/authority admission |
| prepared plane intake | actual received derivative bytes/ref, native plane, manifest + attested parent/version/selection and current project grant; no inaccessible raw parent copy |
| native ROI/SARA draft | parent/source/plane/manifest references, exact derived plane and manifest/ROI lineage, derived validity, draft annotation refs if generated; no automatic approval |
| save annotation revision | existing verified plane/manifest refs, exact geometry/mask/annotation and task/taxonomy/coverage refs; no rewriting native master |
| submit/outbox/retry | exact frozen revision, full versioned archive and digest/size, bound source/plane/manifest/mask/taxonomy/policy/validity evidence, current authority; same retry identity, no mutable payload |
| independent review | exact receipt/archive and referenced revision/plane evidence, current reviewer membership/lease, immutable decision; wrong/stale receipt denied |
| dataset freeze/delivery | frozen approved revision refs, dependency graph/evidence and split locks, recipe/projection/fit references, exact package+summary bytes when delivering; no training authorization from receipt alone |
| backup/restore | all protected referenced object roles and journals/metadata per Storage R1.3, verified scope and full snapshot manifest; restore to separate root; revalidate grants before protected use |

Preflight and verify authority/bytes -> stage and exclusively publish complete required bytes -> short atomic metadata/business commit rechecking scoped identity/authorization and expected revision -> durable acknowledgement/reconciliation. Cancellation before commit cannot expose admitted partial material; uncertain commit is reconciled from durable existing journal/metadata identity, not blindly repeated or deleted. Fault-injection per role before/after publication, before/after business commit and acknowledgement, missing/corrupt/mismatched object, full disk and stale grant, backup with protected orphan; no automatic GC or destructive migration. Complete reference/consumer inventory still OPEN; include read/preview/AI/geometry/export/SQL/cache/retention/backup error routes, approved legacy bytes and direct-open schema fence. No claim ER.05 closed operationally from role table. Existing storage design approval, resource measurements and independent review remain mandatory.

## 8. Business acceptance scenarios (logical; reuse existing Work Registry/BSR, not new statuses)
| BSR reference | End-to-end route | Observable acceptance |
|---|---|---|
| MS.01 | Legacy PNG/JPEG/video import→annotate→review→export/reopen | exact historical bytes/contracts, no regression |
| MS.02 | Synthetic native plane→store→copy→reopen | dtype/shape/value/hash preserved; malformed/corrupt denied |
| MS.03 | Bounded TIFF→native plane→ROI→annotation | exact 8/16-bit values + selection + mask grid |
| MS.04 | DICOM single-frame→display/inspector→calibrated measurement | stored/quantitative/display separate; unknown calibration pixel only |
| MS.05 | Native mask→binary SEG→independent reader | exact source/frame/grid and instance mapping |
| MS.06 | Unverified source/privacy or authority mismatch | no normal publication/cache/outbox; safe reason, no PHI |
| MS.07 | Team Lead assigns→annotator→reviewer returns→correct→approve | independent review, stable workId, new revision/receipt, old frozen bytes |
| MS.08 | Approved patient/specimen cohort→recipe→TRAIN-only SARA→delivery | verified zero group/source leakage; independent tensor/target loader |
| MS.09 | Cancel/crash/storage full→recover→backup→restore | no partial business state, original/annotation intact, no guard bypass |
| MS.10 | Bounded OME/frame selection→native review/export | explicit C/Z/T/page/frame, no heavy/3D path (P1) |
| MS.11 | Frozen domain cohort manual vs assisted | independent quality/time/reference evidence, no autonomous or clinical claim |

MS.* are traceability aliases, not new registry entities or replacement for ST BSR28 / AT.01–50 / ML.R01–15.

## 9. Acceptance traceability matrix

All requirements above P0 for the admitted initial medical scope except P1 bounded multiframe/OME, scientific distribution/scale/external test where marked in v1.1, and optional AI research; no gate waived. AT references retain historical numbering. Enumerate actual cases within each declared codec/modality/profile matrix before implementation.

| Existing AT | Acceptance disposition / mapping |
|---|---|
| 01 | RETAIN legacy exact replay NP.10 / MS.01 |
| 02–03 | P0 TIFF exact decoded pixel equality NP.01–04 |
| 04 | P0 only admitted bounded TIFF multipage/explicit selection; unadmitted heavy deferred |
| 05–06 | P0 DICOM single-frame declared SOP/syntax exact decode; unadmitted combinations reject |
| 07 | P1 bounded multiframe isolation/cache invalidation; native 3D deferred |
| 08 | P0 immutable Window/Level SG.07 |
| 09–11 | P0 SEG mask/source/frame/independent consumer SG.05/08 |
| 12 | RETAIN mlH915 exact mapping/version |
| 13 | P1 bounded OME explicit selection NP.06 |
| 14 | DEFERRED native SVS; external prepared derivative separate admission |
| 15–16 | P0 coordinate/measurement oracle and uncalibrated fallback SG.01–04 |
| 17 | P0 privacy adversarial MP.01–04 |
| 18–19 | P0 qualified AI projection + Assisted Only, optional MAI separate |
| 20 | P0 independent review/authority MP.05 |
| 21 | P0 SARA exact ROI/size/approval/TRAIN NP.08 |
| 22–24 | P0 verified group/source leakage and recipe MP.06–08/SQ.07 |
| 25 | P0 independent consumer and legacy byte parity NP.09/10/SQ.08 |
| 26–28 | P0 cancellation/crash/corrupt/bounds and recovery |
| 29 | P0 migration/version fence if changed; otherwise historical replay/backup |
| 30–32 | P0 actual Qt macOS/Windows/Linux |
| 33 | P0 packaged Desktop smoke 3/3 |
| 34 | P0 six-profile and historical regression |
| 35 | P0 fresh exact-SHA required CI; no missing/cancelled/waived as PASS |
| 36 | P0 native physical UAT and retained release/pilot gates |
| 37–40 | DEFERRED native NIfTI/NRRD and detached payload; not PASS |
| 41–42 | native volumetric portions DEFERRED; admitted 2D grid/identity/group/reopen remains mandatory SG.05/MP.06 |
| 43 | P0 admitted scalar 2D quantitative/geometry/training loader NP/SG/SQ; unadmitted dtype deferred |
| 44 | P0 SEG distinct instance/overlap SG.08 |
| 45 | P0 task coverage/authority SQ.01–03 |
| 46 | P0 metric/reference/human-assisted SQ.03–05 |
| 47 | P0 modality QC and TRAIN-only fit SQ.06–08 |
| 48 | P1 distribution/external limits/card; group integrity P0 |
| 49 | P1 bounded OME channel semantics; native SVS scale deferred |
| 50 | admitted bounded cross-format E2E+consumer and reject unsupported heavy inputs; native volumetric/large-slide deferred |

ML.R01–03 → NP.01–07/SG.01–08; ML.R04–05 → SQ.01–03/MP.05; ML.R06 → NP.09/SQ.08; ML.R07 → MP.06–08/SQ.07; ML.R08–09 → SQ.03–05; ML.R10 → SQ.06; ML.R11–15 → SQ.09–10 + explicit OME/scale/limitations where admitted. All scientific obligations preserved; missing domain evidence remains OPEN. PQ.01–08 from Product Direction v1.3 are final gate categories, not eight executed tests.

## 10. Ordered implementation roadmap (existing MED/TR/MR identifiers)

| Gate | Deliverable / dependency | Admission |
|---|---|---|
| MR.R1 / MED.R1 / TR.R0 | current exact-SHA baseline, native packages/physical UAT/human pilot and applicable release rules; recover cancelled/blocked checks | OPEN |
| MR.R2–R4 | native CAS matrix / negatives / byte parity, synthetic scope only | baseline PASS at 3b31d54; refresh when relevant |
| MR.R5 | exact manifest grammar, canonical serialization, golden vectors, semantic negatives, independent Java/Python oracle | candidate; approval OPEN |
| MR.R6 | full ST.R1 semantic consumer/role closure, per-consumer disposition and historical byte contract | OPEN |
| MR.R7 | spatial + quantitative exact logical contract, independent mathematical oracles and tolerances | candidate; approval OPEN |
| MR.R8 | privacy admission + group authority + threat/dataflow, deid and independent scientific protocols | candidate; approval OPEN |
| MR.R9 | shared Storage R1.3 approval/recovery/migration plan and resource thresholds; no cutover | OPEN |
| MR.R10 / MED.R2 / IA.06–07 | independent architecture review, owner accepts detailed minimal design, resolves active/deferred test cases, schema/API/dependency deltas separately | OPEN |
| TR.R1–R4 | legacy adapter then native pixel/manifest/storage candidate, isolated tests | LOCKED until preceding admission |
| TR.R5–R7 | native ROI/SARA, versioned exchange and independent consumer, transition seal | LOCKED |
| MED.R3 | bounded scientific TIFF 8/16-bit | LOCKED until TR.R7 |
| MED.R4–R6 | DICOM single-frame, display/calibration, SEG | LOCKED; privacy boundary before any import |
| MED.R7–R9 | privacy qualification, frozen reference, group dataset/SARA scientific evidence | LOCKED |
| MED.R10 | bounded OME and multiframe P1 separately qualified | LOCKED |
| MED.R11/R11A/R11B | heavy-source research | DEFERRED |
| MED.R12 | final professional medical/scientific 2D admission | LOCKED |

MR.R5–R8 design can proceed while CI/physical baseline is open; implementation cannot bypass TR.R0/MED.R2. MR.R9 design approval is not G3/G4/G5 execution. Storage G0–G5 proceeds only via its gates, with one transition plan; dependent native persistence/production paths remain blocked until applicable storage recovery/schema gates pass. MAI research separately approved; no optional model activation as prerequisite to manual 2D.

### 10.1 Specification qualification before architecture freeze (TZ.RQ.1–9)
Each deliverable below is evidence for existing MR/MED/TR gate, not another implementation stage. RQ-PREP.2 incorporates the technical/ML review into contract candidates and test obligations; does not close independent or owner review. Design-only work may proceed in parallel with baseline CI recovery; do not generate runtime classes/DDL/API until admitted.

| Gate | Mandatory deliverable / acceptance checklist | Current |
|---|---|---|
| TZ.RQ.1 / MR.R5 | exact native manifest schema/grammar/limits, format allowlist, canonical golden vectors + independent Java/Python oracle plan, semantic tamper cases, no second pixel master | CANDIDATE, independent schema/oracle OPEN |
| TZ.RQ.2 / MR.R7 | approved coordinate/units/validity and projection contract, independent asymmetric/rotated/invalid fixtures, tolerance/rounding policy, explicit unsupported cases | CANDIDATE, tolerances & external review OPEN |
| TZ.RQ.3 / MR.R8 | dataflow/trust boundaries and TH.01–10 controls, synthetic sentinel negative cases, authority group/alias/conflict semantics, privacy/retention/security responsibilities | CANDIDATE, independent security & authority review OPEN |
| TZ.RQ.4 / MR.R8 | actual domain/modality protocol with reference standard, ethics/usage, frozen split, metric/sample/threshold/CI and assisted comparison, independent consumer definition | TEMPLATE DEFINED, domain approval/data OPEN |
| TZ.RQ.5 / MR.R6 | exact SHA exhaustive existing ST consumer inventory incl direct SQL/UI/test/jobs, each disposition and regression plan, independent semantic review | PARTIAL verified anchors, full closure OPEN |
| TZ.RQ.6 / MR.R6/R10 | minimal logical inventory, proof of reuse, only necessary proposed physical/DTO delta with cardinality/constraints/lifecycle and no duplicate registry | CANDIDATE, physical approval OPEN |
| TZ.RQ.7 / MR.R9 | signed shared Storage R1.3 RQ.F1–7 plan, numerical budgets after actual baseline, G0–G5/restore/fence/security boundaries | CANDIDATE crosswalk, plan approval OPEN |
| TZ.RQ.8 / MR.R10 | independent architecture, security, domain/ML and consumer review with exact SHA, findings/severity/resolution, explicit ACCEPTED or CHANGES_REQUIRED | OPEN |
| TZ.RQ.9 / MR.R10 | owner accepts reviewed four-pillar scope, admitted cases/deferrals, approved minimal schema/wire/dependency and resource plan; baseline MR.R1 separately green | OPEN |
| TR.R1 | existing raster adapter, exact historical behavior; only after baseline and architecture admission | LOCKED |

Review record per gate: SHA, requirement/case IDs, exact file/symbol or artifact, finding/severity, proposed resolution, actual independent reviewer role and decision, owner decision/date; missing evidence OPEN, never self-review labelled independent. Rejected proposal returns to relevant RQ without scope expansion. Existing mandatory physical/human/release evidence not waived by design acceptance.

### 10.2 Technical & ML review remediation crosswalk (RQ-PREP.2)
All findings are P0 specification gaps, not confirmed runtime bugs. Status ADDRESSED IN REQUIREMENTS means the requirement and negative/acceptance obligations are written; independent executable/authority/domain evidence is still OPEN. ER aliases group the existing TZ.RQ.1–7 deliverables, not a new roadmap.
| ER | Findings | Section / existing gate | Remaining closure |
|---|---|---|---|
| ER.01 | TR.01–02 | §3.4 / TZ.RQ.1 | nested schema, exact golden bytes, independent Java/Python and authority oracle |
| ER.02 | TR.03–04 | §3.5 / TZ.RQ.1–2 | approved bit/codec and validity variants, decoder/consumer proof |
| ER.03 | TR.05–06 | §4.3 / TZ.RQ.2 | DICOM conformance subset, tolerances, independent SEG/ROI test |
| ER.04 | TR.07–08 | §5.3 / TZ.RQ.3 | actual trust/attestation/offline/security policies, independent review |
| ER.05 | TR.09–10 | §7.2, §2.1 / TZ.RQ.5–7 | exhaustive ST semantic inventory, shared storage plan and fault evidence |
| ER.06 | ML-RV.01–02 | §5.2/5.4 / TZ.RQ.3–4 | full authority dependency and adjudication proof, freeze regression |
| ER.07 | ML-RV.03 | §6.3 / TZ.RQ.4–5 | source ROI/coverage and independently reviewed native SARA |
| ER.08 | ML-RV.04–05 | §6.4 / TZ.RQ.4–5 | exact versioned projection schema, independent consumer, approved loss bounds |
| ER.09 | ML-RV.06–07 | §6.5 / TZ.RQ.4 | domain reference and metric protocol/independent oracles |
| ER.10 | ML-RV.08 | §6.6 / TZ.RQ.4 | preregistered human protocol and actual qualified cohort/results |

RQ-PREP.2 closes the written remediation pass only. TZ.RQ.8/9 remain OPEN; TR.R1 remains LOCKED; no synthetic CAS proof substitutes for medical decoder, scientific quality, privacy/security or full baseline seal. Current baseline at inspection c85b8c59: hygiene/SARA/external training/multi-model workflow success; Desktop/Classical queued, active ONNX and SAM CPU in progress. No new current CI PASS inferred. Historical native matrix 36/36 and 9/9 at 3b31d54 retained with original scope.

### 10.3 Initial executable qualification candidate (TZ.RQ.1–2)
Owner request to start implementation, scoped to isolated design proof; baseline ef37a70721e4d0bfe73247d3440fc2594823893c. Reuse existing NPY proof/Medical CI. Added [schema](../../scripts/fixtures/native-plane-synthetic.schema.json), [pinned golden](../../scripts/fixtures/native-plane-synthetic.golden.json), [Python probe](../../scripts/qualify_native_plane.py) and [independent Java 21 golden oracle](../../scripts/NativePlaneOracle.java). Initial admitted proof subset only: synthetic local full-grid scalar int16 LE, explicit plane/channel=0, no ROI derivative or prepared source, approved fixture unit tokens, restricted ASCII strings (no escape sequences), bounded JSON, tagged geometry/quantitative/validity variants. This is narrower than §3.4 candidate; rejected variants are deferred, not removed from target. No public wire version, runtime decoder, real DICOM/TIFF, schema migration or Data Factory Java module change. Existing NPY/CAS jobs unchanged.
Golden exact manifest 1072 bytes SHA 66a46caeeb85996557bce30103294da9bd443022c86591344a0c67aeb2ff2441; exact native NPY 140 bytes SHA c94923975104c028627e9129661141a7b7367869190d17d473509edb2bd7b67e. Source 12 raw bytes, synthetic struct oracle. Python parser/schema/semantic validation including trusted synthetic fixture binding, 3 accepted fixture variants including golden, 38 negative cases, spatial/quantitative/bit cases. Java constructs NPY and canonical JSON independently, verifies fixture bytes/digests and selected arithmetic; not a general Java validator, privacy authority or independent human approval. New existing-workflow Ubuntu job requires exact SHA, Python 3.12/NumPy 1.26.4, Java 21 and cross-language digests. Target counts not actual PASS until evidence. Local container Python 3.13.5/NumPy 2.3.5; golden manifest/source hashes independently computed, full new repo probe not run locally. MR.R1 baseline remains OPEN (active ONNX on baseline failed at apt Microsoft repository HTTP 403 before tests; no runtime defect proven). Full nested/derived/prepared contract, all target dtype variants, actual authority, complete consumer inventory and independent approval remain OPEN. TR.R1 LOCKED.

### 10.4 NC.R8 — scalar contract expansion before R1-RQ
Baseline 06a3f1787ea57ec98aa14eb3119ca77602ac9655. Existing local full-grid synthetic proof extended to all three allowed scalar dtypes, int16/uint8/uint16; source format, decoder ID/policy digest and stored validity bounds tied to dtype. Existing signed golden bytes unchanged. Two new fixed exact golden manifests and independent Java construction; all three manifest/native/source digest sets must agree in existing Medical CI. Expanded positive fixtures: 3 pinned goldens plus 2 original identity/unknown variants = 5; negatives: 38 original + 12 layer-specific dtype/padding/source/trust rejections = 50. Target counts, not PASS until actual CI. Existing geometry/quantitative/bit oracles and native CAS 36/9 matrix retained. Local independent fixture generation on Python 3.13.5/NumPy 2.3.5 reproduced original manifest/source/NPY digests and produced new golden values; not target environment or full repository execution. Java oracle remains golden construction, not general independent parser. Prepared, derived ROI, actual authority, decoder and medical runtime still HOLD. No new storage, API, DB, dependency or model admission. NC.R8 is partial: full manifest variants and independent semantic reader remain OPEN.

## 11. Definition of Done and evidence

For each increment: exact main SHA and clean tree, environment OS/FS/hardware/versions, pinned dependency/model/fixture hashes, command, case IDs and actual PASS/FAIL/SKIP/BLOCKED, raw JUnit/JSON/CI artifacts, measured resource results and approved limits, independent oracle/reference/reviewer/consumer, exclusion register, known defects and owner decision. Record native Qt, frozen package, clean-machine and physical UAT separately; offscreen automation not physical UAT. No PASS based on presence of code or cancelled/skipped/queued runs. No cross-SHA inheritance; doc-only change may explain historical relevance but not produce current evidence. Stop on scope/identity/authority/privacy/compatibility mismatch or unresolved in-scope P0/P1 defects. Keep mandatory release/pilot (including existing seven-day rule) and human-assisted 100-material gate separate.
MED.R12 requires PQ.01–08 actual accepted for declared active scope, independent scientific reference and qualified reviewer/consumer, full negative cases, backup/recovery/resource gates, reproducible dataset card, exact SHA, native UAT and explicit owner acceptance. Clinical/LIVE/training authorization separate; Research Use Only remains. Any unadmitted P1 scope explicitly recorded, not counted PASS.

## 12. Decisions for owner approval before implementation

1. Approve four-pillar scope, P0/P1/DEFERRED and single IMAGE_2D core; no new service/registry/profile.
2. Approve restricted scalar NPY candidate plus explicit native manifest grammar, dtype/codec admission matrix and quantitative/spatial representation; numerical limits/tolerances after independent oracle and measured baseline.
3. Approve minimal legacy-consumer transition, actual storage role map, schema/version fence and shared G0–G5 plan; no unapproved table/column/DTO/public version.
4. Approve deidentified/synthetic-only admission, authority/group semantics and reviewer qualification; privacy threat model, usage/licensing/retention rules before real data.
5. Approve scientific protocol per task/modality, reference cohort, thresholds, sample size, metrics and human-assisted plan before held-out results.
6. Independent reviewer records ACCEPTED/CHANGES_REQUIRED for MR.R5–R10; owner explicitly admits TR.R1 only after MR.R1 and all required architecture gates. This TZ is a candidate, not that decision.

**Final status: v1.4 RQ-PREP.2 — 18 REVIEW FINDINGS ADDRESSED IN REQUIREMENTS / EXECUTABLE & INDEPENDENT QUALIFICATION OPEN / TR.R1 LOCKED / MEDICAL RUNTIME HOLD.**


---

## 13. Актуализация процесса разработки — v1.5 DRAFT (2026-12-18)

**Статус:** DESIGN ONLY / OWNER REVIEW / IMPLEMENTATION HOLD. Данный раздел актуализирует последовательность работ по фактической архитектуре Universal2D, но не объявляет поддержку DICOM, DICOM SEG, clinical deployment или научную валидацию. Нормативные требования §§1–12 остаются действующими; при противоречии решение владельца обязательно. До утверждения раздела не расширять runtime и не менять main.

### 13.1 Фактическая исходная точка и зависимости

- Продукт — один Python 3.12 / PySide6 модульный монолит; действующие IMAGE_2D, Geometry Portfolio, ISTE, mlH915, revision/provenance, Work Registry, review, шесть ML task profiles и исторические COCO/ZIP контракты **переиспользуются**, а не реализуются заново.
- Geometry Portfolio / ISTE: feature freeze; запрещены новая геометрическая платформа, параллельная история/редактор, повторная разработка инструментов и перенос экспериментальных возможностей в medical без сценария.
- Хранение: существующие SQLite BLOB v7 и CAS-переход / streaming / crash recovery. CAS Primary и schema v8 нельзя считать квалифицированными по одному успешному unit test; использовать фактический exact-SHA storage gate. На 2026-12-18 отдельный PR #10 исправляет регрессии Desktop Mock/CAS; **не использовать его как medical baseline до полного CI и merge**.
- Экспорт шести профилей и SQLite/CAS optimization развиваются отдельно; medical consumer должен зависеть от **принятого** контракта экспорта, а не дублировать export pipeline. Medical/Scientific не блокирует стабилизацию текущего продукта.
- Baseline для нового этапа: зафиксировать main SHA, состояние CI, Storage R1.3, six-profile export, schema version, dependency lock, рабочие сценарии и негативные тесты. Все результаты ниже относятся только к проверенному SHA и scope.

### 13.2 Две архитектурные альтернативы для каждой цепочки

**Правило выбора:** вариант A — минимальный, обратимо внедряемый путь на существующем runtime; вариант B — более широкий путь при доказанной необходимости. Оба варианта обязаны проходить одинаковые privacy, authority, integrity и scientific gates. Решение «A» не означает автоматический допуск. Для каждой цепочки — design review, независимый oracle, негативные сценарии и явный rollback. Нельзя комбинировать A/B так, чтобы возникли две authoritative копии данных.

| Цепочка / dependency | Вариант A — минимальная интеграция | Вариант B — расширенная интеграция | Рекомендуемое решение / причина |
|---|---|---|---|
| 01. Source admission / import | Restricted TIFF 8/16-bit, затем DICOM single-frame через versioned adapter и строгий allowlist | Универсальный медицинский ingestion framework с multiframe/многими codec | **A**: ограниченный decoder surface, меньше риск неявной потери значений; B только после modality matrix |
| 02. Native pixel authority | Immutable raw source + typed Native Plane Manifest, CAS bytes и явная plane selection | Новый универсальный asset/plane registry с самостоятельным CRUD | **A**: сохраняет Material identity, source lineage, SQLite/CAS authority |
| 03. Native storage / migration | Existing Storage R1.3: metadata SQLite + scoped CAS, staged dual-read/fenced cutover после квалификации | Полная одномоментная миграция BLOB→CAS и новый storage abstraction | **A**: bounded streaming, crash replay, rollback; никакого нового engine |
| 04. Display / window-level | Отдельная derived display projection, не меняющая native values | Сохранение windowed PNG как authoritative canonical | **A**: B нарушает количественную точность; **B отклонён как недопустимый**, альтернативой при необходимости является versioned GPU display cache (только derived) |
| 05. Spatial geometry / registration | Existing pixel-edge Polygon/RLE + проверенный pixel↔physical affine, отказ при неизвестной геометрии | Отдельное медицинское geometry engine с собственными масками | **A**: один источник истины; B допустим только как isolated transform oracle, не production engine |
| 06. DICOM SEG | Single-frame binary SEG import/export по строгой source/grid/segment identity | Multiframe/multisegment SEG с frame references и sparse segmentation | **A** P0; B P1 после независимой квалификации и frame-selection |
| 07. Annotation / AI-assisted | Существующий Qt/ISTE editor; display→native inverse transform, AI только advisory, explicit acceptance | Новый medical canvas и самостоятельный AI runtime | **A**: нет второго editor; B допускается лишь как исследовательский UI prototype вне production |
| 08. Privacy / PHI | Local fail-closed metadata allowlist, de-identification/attestation before admission, no PHI in logs/export | Отдельный защищённый privacy gateway / enterprise service | **A** для локального research workflow; B только при реальной multi-site governance и отдельно утверждённом контуре |
| 09. Identity / cohort split | Existing source groups + versioned patient/specimen pseudonymous grouping and split lock | Новый patient/study/specimen registry в SQLite | **A**: минимальное расширение relations после cardinality review; B только при доказанном BSR |
| 10. Revision / review | Existing immutable revision, independent reviewer, exact plane/taxonomy/policy pin | Медицинский параллельный review lifecycle | **A**: сохраняет evidence chain и запрет self-review |
| 11. QC / scientific reference | Task/modality-specific QC + независимый pixel/geometry/metric oracle | Единый глобальный medical quality score | **A**: B невалиден как универсальная метрика; возможен B как отдельный протокол нескольких валидированных метрик, без агрегированного допуска |
| 12. SARA / augmentation | Только TRAIN, source-backed exact ROI, group inheritance, отдельный review потомка | Автоматическая medical augmentation с наследованием labels/approval | **A**; B запрещён без отдельного scientific/authority admission |
| 13. Dataset / six ML profiles | Existing approved recipe → frozen group split → versioned native training projection → existing export contract | Новый medical exporter с отдельными split/class mapping | **A**: единый export truth, без leakage и несовместимых ZIP |
| 14. Independent ML consumer | Reference Python/NumPy loader с byte→tensor/target oracle, без обучения по display PNG | Production training adapter для выбранного framework | **A** как обязательный gate; B после подтверждённого end-to-end consumer |
| 15. Packaging / deployment | Локальный research-only desktop, synthetic fixtures, 3-OS CI, physical UAT отдельно | PACS/EHR/LIVE/clinical integration | **A**; B вне текущего scope, отдельная программа |
| 16. Anatomy Keypoints | Следующее независимое расширение существующих geometry/task contracts, design only | Отдельный pose/landmark engine и task platform | **A** после MED RQ; B не допускать без отдельного бизнес-обоснования |

**Обязательная корректировка альтернатив:** в цепочках 04 и 11 вариант B в первоначальной «наивной» форме противоречит инвариантам. Его допустимая проектная форма — *derived GPU cache* и *versioned multi-metric protocol* соответственно; ни один вариант не может подменять authoritative native pixels или независимые метрики.

### 13.3 Процесс реализации: gates, входы, выходы, остановки

| Порядок | Этап / существующие ID | Вход | Минимальный проверяемый выход | Stop / rollback |
|---|---|---|---|---|
| G0 | TR.R0 / TZ.RQ.1–9 — architecture admission | Exact main SHA; закрытые blocking regressions; storage/export status | Owner-approved A/B decisions, consumer inventory, RTM, threat model, dependency/codec allowlist | Любой неразрешённый authority conflict, открытый P0 CAS crash/recovery |
| G1 | TR.R1 / MR.R1–R6 — legacy parity and storage | G0; baseline IMAGE_2D/COCO/SQLite | Byte-exact historical replay, version fence, crash/restore, resource budgets, 3-OS exact-SHA | Legacy export/backup/reopen изменён, native path обходит admission |
| G2 | TR.R2 / MED.R3 — native plane and TIFF | G1; synthetic pixel oracles | Typed manifest, restricted NPY proof, TIFF allowlist, deterministic rejection, no lossy conversion | Pixel/endianness/validity mismatch; unbounded decode |
| G3 | MED.R4–R5 — DICOM source and display | G2; SOP/TS/PHI matrix | Single-frame DICOM decode, explicit selection, window/level derived, calibration/affine with validity states | Unsupported TS, ambiguous grid, PHI leakage |
| G4 | MED.R6 — SEG / geometry / editor | G3; geometry and provenance baseline | Binary 2D SEG round-trip, source/grid/segment binding, Qt reviewable annotation | SEG mismatch, silent resampling, stale AI/plane context |
| G5 | MP / MED.R7–R9 — privacy, group and workflow | G4; trust boundaries, authorized source | Attestation, pseudonymous grouping, immutable revision, independent review, deny tests | Missing privacy authority, cross-patient split, self-review |
| G6 | SQ / MED.R9–R10 — scientific QC and delivery | G5; approved six-profile export contract | Frozen TRAIN/VAL/TEST by group, TRAIN-only SARA, qualified projections, data card, independent consumer oracle | Leakage, unknown→negative, PNG-as-native, missing provenance |
| G7 | MR.R7–R10 / RQ — qualification and pilot decision | G0–G6 evidence | Synthetic 3-OS exact-SHA, resource/fidelity, independent scientific protocol, physical GUI UAT; explicit owner sign-off | Any P0 FAIL, missing evidence, unreviewed clinical claims |

**Не начинать G2–G7, пока G0/G1 не приняты.** Не переносить synthetic PASS на реальные medical datasets. CI offscreen не является physical UAT. Клинические применения и медицинские данные требуют отдельного юридического, privacy и operational допуска.

### 13.4 Engineering workflow / branch governance

1. **Design branch only:** `feature/universal2d-medical-scientific-tz-v1-5` — текст ТЗ, decision log, RTM; никаких runtime/dependency/schema изменений. `main` неизменён.
2. **Architecture review:** владелец утверждает вариант A/B каждой цепочки, границы P0/P1, external dependency licensing/security, SOP/Transfer Syntax matrix, privacy data policy, бюджеты памяти/диска и критерии отказа.
3. **Implementation branch (после G0/G1):** отдельная ветка от актуального main SHA, небольшие вертикальные срезы, без параллельного engine. Один slice = decoder/authority + Qt + save/reopen + review + export + consumer + negative tests, если соответствующие части находятся в его scope.
4. **Quality gates:** unit + property/metamorphic + independent numeric oracle + malformed/PHI + migration/backup/restore + 3 OS + physical UAT; фиксировать actual SHA, test command, fixture hash, dependency versions, platform и evidence artifact.
5. **PR/merge:** обязательные checks PASS, независимое review и explicit admission; HOLD при красном CI. Разрешённый scope одного PR не расширяется из-за смежного будущего требования. При отказе — rollback/fence, не silent fallback.
6. **Release:** сначала Research Use Only / Assisted Only pilot на разрешённых данных, без диагностики и clinical claims. Feature freeze действующего Universal2D сохраняется до отдельного решения владельца.

### 13.5 Definition of Ready / Done для каждого вертикального среза

**Ready:** конкретный BSR, A/B decision, точная версия source/plane/schema/wire, privacy classification, approved sample/fixture, owner, consumer impact, migration strategy, stop conditions и независимый oracle.

**Done:** positive/negative acceptance, source→native→display/AI→annotation→review→dataset→consumer traceability в применимой части, byte-exact replay, no cross-group leakage, crash/cancel/reopen/restore, bounded memory, 3-OS CI на exact SHA, human review там, где требуется, и запись evidence. **«Реализовано» не равно «квалифицировано»**.

### 13.6 Открытые решения владельца

- Подтвердить вариант **A** для цепочек 01–16 с указанными допустимыми эволюциями B, без включения B в P0.
- Утвердить узкий TIFF/DICOM single-frame/SEG binary allowlist; OME/multiframe оставить P1, 3D/PACS/LIVE вне scope.
- Зафиксировать политику PHI/de-identification, доступ к реальным данным и критерии scientific reference/human benchmark.
- Подтвердить, что текущий экспорт шести профилей и CAS recovery должны быть квалифицированы **раньше** медицинской реализации.
- Отдельно согласовать Anatomy Keypoints после медицинского baseline; Panoptic и Universal3D не входят в этот пакет.


---

## 14. Detailed engineering review G0–G7 — v1.5 RQ-PREP.3 (2026-12-18)

**Classification:** DESIGN REVIEW / CANDIDATE / IMPLEMENTATION HOLD. Это детализация существующих MED/TR/MR/TZ.RQ, **не** восемь новых автономных программ и не разрешение писать runtime. Gate PASS фиксируется только на exact SHA с независимым evidence. Действующие §§1–13 и historical contracts сохраняются.

### 14.0 Cross-gate review: critical corrections

1. **Privacy shift-left:** de-identification, consent/authority, PHI screening and quarantine являются входными инвариантами G0/G2/G3; G5 квалифицирует end-to-end privacy и reviewer workflow. Ни один raw DICOM не допускается в обычную рабочую область до разрешения.
2. **CAS is not automatically primary:** G1 разделяет legacy regression, storage transition qualification и explicit primary cutover. До отдельного admission SQLite BLOB v7 остаётся authoritative там, где это соответствует текущему baseline. Отдельный PR #10 с Desktop Mock/CAS регрессиями — внешний блокер; статусы не наследовать между SHA.
3. **SEG reality:** даже single-source 2D SEG может иметь multi-frame organization; P0 определяется *одна source image plane + ограниченные binary segments + явная frame mapping*, а не обещанием, что DICOM SEG всегда содержит ровно один frame. Не создавать неверный «single-frame SEG» parser.
4. **Export training proof:** valid archive/JSON не доказывает usable ML dataset. G6 требует independent decoder + tensor/target oracle по каждому из шести применимых task profiles. Unsupported modality/profile combination = explicit NOT_SUPPORTED, а не молчаливый negative.
5. **No invented numerical clinical thresholds:** fidelity, human reference and privacy limits должны быть approved protocol-specific. Технические ресурсы задаются измеримыми budgets и documented fixtures, не подменяют научную валидность.
6. **Two real alternatives:** все B-варианты ниже сохраняют authority, integrity, privacy, exact provenance; заведомо некорректные архитектуры не предлагаются как допустимые варианты.

### G0 — Architecture Admission / TR.R0 / TZ.RQ.1–9

**Цель:** дать реализуемую, проверяемую архитектуру до первой строки медицинского runtime.

**Вход:** immutable main SHA; CI inventory; storage/export baseline; v1.4 requirements; existing consumer map; dependency lock; approved synthetic fixtures. Незакрытые P0 обозначаются явно, не скрываются за проектным PASS.

**Работы:** 
- Построить RTM `requirement → business scenario → existing module/symbol/SQL/UI/CLI/job → authority → change disposition → positive/negative test → owner → evidence`. Включить dynamic Qt dispatch, backup/restore, retention, old-reader, export/Java consumer и все direct SQLite opens.
- Зафиксировать immutable source/plane/revision/group/receipt identities и владельцев авторитетных данных; data-flow/trust-boundary диаграмму: filesystem/import quarantine, SQLite/CAS, Qt preview, ONNX, logs/crash dumps, export, MOCK review, optional external training.
- Утвердить allowlist TIFF/DICOM SOP Class / Transfer Syntax / Photometric Interpretation / BitsAllocated/Stored / SamplesPerPixel / PixelRepresentation; отдельные запрещённые комбинации, maximum decoded size, page/frame count и decompression budget.
- Разработать threat model: malicious TIFF/DICOM, decompression bomb, symlink, metadata PHI, UID re-identification, external prepared plane, stale source, unauthorized project/group, compromised export.
- Версионировать Native Plane Manifest, canonical decimal grammar, schema/wire transition, rollback/fence; ADR с владельцем и независимым reviewer.

**Две допустимые реализации:**
- **A (предпочтительно):** адаптеры в существующих `source_preparation/images/material_contract`, строго типизированный manifest/value object, расширение существующих authority contracts.
- **B:** отдельный *внутрипроцессный* bounded ingestion module с интерфейсом в существующий Material/Work Registry; без второго registry/DB. Выбирать только при доказанной невозможности поддерживать decoder isolation в A.

**Артефакты:** ADR matrix A/B, RTM со 100% identified consumers, codec/dependency bill of materials, data flow/threat model, source/plane/geometry manifest schemas, independent review report, resource budget, rollback plan.

**Acceptance:** ноль consumer с UNKNOWN disposition; для каждого требования один owner и тест; все P0 security/authority risks имеют fail-closed mitigation; decision record подписан. **BLOCK:** неразрешённая authoritative ambiguity, отсутствие codec/PHI policy, незакрытая критическая регрессия baseline.

### G1 — Storage & Legacy Compatibility / TR.R1 / Storage R1.3

**Цель:** гарантировать неизменность существующих данных и безопасную базу для native bytes.

**Вход:** G0 design approval; зафиксированные версии SQLite schema, CAS APIs, historic PNG/COCO/ZIP; storage incident log.

**Работы:** 
- Reproduce exact-SHA old workspace: create/save/reopen/undo/review/approved export/backup/restore/retention; проверить historical v2/v3.0/v3.1 и two-file delivery.
- Проверить BLOB-authoritative и candidate CAS paths раздельно; exact bytes/size/SHA, scoped authorization, refcount/reachability, duplicate/no overwrite, crash boundaries `WRITTEN → PUBLISHED → DB COMMITTED`, cancel/retry/replay.
- Migration fence: old executable must refuse unsupported new schema **before mutation**; fresh/new workspace, upgrade, old-reader deny, rollback, backup/restore, SQLite WAL/temp/disk-full and low-space, concurrent writer/read-only scenarios.
- Resource budget: 1/10/25 GiB and bounded stream trials as applicable, peak RSS, staging bytes, disk pressure, cleanup safety; test crash retention of `.pending-*` vs `.stream-pending-*` and orphan ownership.

**A:** сохранить текущую authoritative модель, использовать существующий ContentStore только в доказанно безопасных ролях до explicit CAS-primary admission. **B:** staged metadata+CAS cutover с verified copy, migration journal, version fence, restore rehearsal и owner admission. **Решение:** A для начала medical; B — отдельное storage decision, не implicit requirement G2.

**Acceptance:** legacy byte parity и все обязательные CI checks на 3 OS, 0 data loss, fail-closed old reader, crash/retry/restore exact replay, bounded resources; ни один FAIL не waived. **BLOCK:** Desktop Mock/CAS recovery red, schema drift, failed backup, silent fallback, unverified deletion.

### G2 — Native Pixels & TIFF / TR.R2 / MED.R3

**Цель:** immutable quantitative 2D samples без потерь от визуализации.

**Вход:** G1 baseline admitted; restricted NPY synthetic proof; reviewed native manifest and decoder allowlist.

**Работы:**
- Разделить raw encoded source, decoded plane, validity/padding, quantitative mapping, derived display, derived AI input; запретить «PNG canonical» для native data.
- Сначала restricted scalar NPY 1.0 proof как внутренний encoding; затем TIFF 8/16-bit, explicit page/channel, grayscale allowlist. Проверять endian, signedness, BitsPerSample, planar configuration, orientation, photometric interpretation, tiling/strips, codec, metadata bounds.
- Reject truncated/corrupt/ambiguous pages, multi-sample not admitted, unsupported codec, decompression bombs, over-budget shape, extra payload; no partial publication.
- Сравнить независимый pixel oracle (values, dtype, shape, orientation, digest) на asymmetric fixtures; immutable native save/reopen/backup/restore; Qt preview не меняет исходник.

**A:** narrow decoder adapter + typed plane manifest; **B:** bounded tile-wise decoder/reader с explicit tile index, но тем же manifest и CAS authority. **Решение:** A для P0; B только при обоснованной памяти/размере.

**Acceptance:** bit-exact samples for all admitted TIFF variants, 3 OS parity, explicit unsupported reject, budget/cancel/reopen evidence, no display-derived training. **BLOCK:** undocumented conversion, wrong endian, implicit first-page/channel, metadata leak.

### G3 — DICOM Native / MED.R4–R5

**Цель:** безопасная 2D DICOM plane selection, физическая геометрия и количественная интерпретация.

**Вход:** G2 accepted, approved SOP/Transfer Syntax/PHI matrix, independently reviewed spatial/quantitative contract.

**Работы:**
- Import quarantine and authority check **before** normal workspace publication; reject unsupported SOP/TS, encapsulation, transfer syntax, photometric layout, missing required pixel metadata, inconsistent pixel length.
- Explicit source instance/series/frame identity, Rows/Columns, BitsAllocated/Stored, HighBit, PixelRepresentation, SamplesPerPixel; check signedness and stored bit extraction, endian, padding/validity.
- Separate stored values from modality LUT/rescale and display VOI Window/Level; preserve units/unknown calibration, monotonicity assumptions only when documented. Cache keyed by source/plane/transform version, no changes to native hash from UI window.
- Physical coordinate mapping: ImageOrientationPatient/ImagePositionPatient/PixelSpacing only when verified, orthogonality/tolerance defined in reviewed protocol; coordinate system and LPS/pixel-center convention explicit; missing orientation = uncalibrated, never invented spacing.
- AI projection may be normalized only as derived input; prompt/mask inverse mapping checked; stale plane/VOI completion denied.

**A:** strict single-frame uncompressed allowlist with selected modality support; **B:** bounded, explicitly licensed compressed transfer syntax adapter for **same** 2D plane semantics. **Решение:** A; B after independent decoder/security matrix.

**Acceptance:** independent stored-value and quantitative oracles, correct physical round-trip for calibrated fixtures, correct fail-closed for missing calibration, no PHI in logs/exports, 3 OS. **BLOCK:** silent rescale, guessed units/spacing, unsupported TS fallback, UID confusion.

### G4 — DICOM SEG / MED.R6

**Цель:** воспроизводимая связка native image plane ↔ reviewed segmentation ↔ SEG, без второго редактора.

**Вход:** G3 source/geometry qualification, existing Polygon/RLE revision and review evidence.

**Работы:**
- Admission for Segmentation Storage SOP, binary segmentation only; validate segmentation type, segment sequence identity, per-frame functional groups, referenced source SOP Instance UID, Frame of Reference UID where applicable, source frame number, dimension index, pixel spacing/orientation/origin.
- P0 ограничить *одной выбранной исходной 2D plane*, но допускать предусмотренную DICOM структурой многокадровую организацию SEG с одним frame на segment; reject unsupported multiple source planes, fractional SEG, ambiguous references, inconsistent grid.
- Explicit bit-packed pixel decoding/encoding, segment number→category_code mapping, segment labels, overlapping segments policy; never infer missing segmentation as background; no implicit resampling.
- RLE/Polygon↔SEG exact raster oracle for holes, components, 1-pixel, boundaries, overlaps; round-trip metadata and masks, same approved revision, no label loss.
- GUI uses existing geometry/ISTE editor and inspector; save/reopen/review/rollback, stale source/revision denied.

**A:** restricted binary SEG importer/exporter via current RLE and revision lifecycle. **B:** multi-source/multiframe SEG with explicit frame graph and plane-by-plane admission, still one geometry engine. **Решение:** A P0; B P1 after A and frame graph oracle.

**Acceptance:** independent DICOM SEG reader/writer round-trip, exact masks and segment/source mapping, strict negative cases, cross-OS. **BLOCK:** lost segment, implicit z-order, silent interpolation, mismatch frame UID/grid.

### G5 — Privacy & Review / MP / MED.R7–R9

**Цель:** enforce privacy and independent decision authority throughout the pipeline.

**Вход:** G0 privacy policy active at G2/G3; G4 annotations and provenance, approved reviewer roles.

**Работы:**
- Threat boundary before import: permitted data basis, PHI classification, local quarantine, deterministic allowlist/de-id with residual PHI audit; handle burned-in annotations/overlays as **potential PHI**, not solved by metadata stripping; prohibit patient data in crash logs, filenames, screenshots, artifacts and telemetry.
- Re-identification linkage outside normal Studio workspace; pseudonymous group identity with secret/salt governance; same patient/specimen across source files and revisions assigned to same split, unknown grouping blocks export.
- Existing role/claim/review/reject/approve immutable receipt; no self-review, no approval of stale or modified plane/manifest; audit actor, policy SHA, source, revision and decision.
- Verify backup/restore/export/retention/privacy erase policy, permissions on disk, symlink, temp, archives, PHI scan; avoid false assertion of irreversible anonymization.

**A:** local offline research workflow with attestation, existing Work Registry and pseudonymous cohort relation. **B:** external approved de-identification/identity authority, Studio receives attested prepared plane only, without local raw PHI. **Решение:** B предпочтительнее при наличии реальных клинических источников; A допустим **только** для разрешённых deidentified/synthetic research materials после независимого privacy admission. Не объявлять A достаточным для raw clinical DICOM.

**Acceptance:** 0 PHI exposure in test surfaces, fail-closed unknown authority, cross-project deny, independent reviewer, no group leakage, restore preserves access boundaries. **BLOCK:** unapproved real PHI, burned-in text unassessed, split identity ambiguity, self-review.

### G6 — Scientific Dataset / SQ / MED.R9–R10

**Цель:** approved native medical annotations → reproducible ML-ready dataset, а не только ZIP.

**Вход:** G5 approved immutable revisions, qualified six-profile exporter, frozen recipe and source groups, versioned training projections.

**Работы:**
- Define task applicability matrix per modality; classification (single/multi-label), detection, instance, semantic, anomaly, OBB. Explicit unknown/unlabeled/negative/background/ignore and coverage; no invented class or normality.
- Freeze group-based TRAIN/VAL/TEST before any augmentation; no same patient/specimen/derived lineage across splits; detect near duplicates with separately reviewed thresholds. TRAIN-only fit stats and SARA, approved parent+child, no inherited approval.
- Versioned native tensor projection declares dtype, shape, channel order, stored→quantitative transform, units/validity, resize interpolation, label/ignore mapping; never use windowed display PNG as native training input.
- Existing COCO/ZIP historical formats unchanged; native exchange version only after Java/external consumer contract review. Produce manifest/checksums, taxonomy, recipe, QC report, dataset summary/card and immutable provenance where applicable.
- **Independent actual consumer** loads bytes and targets for each applicable profile, checks exact class mapping, masks, boxes, OBB, anomaly labels and group split; unsupported pair returns NOT_SUPPORTED.

**A:** extend existing six-profile recipe/export with versioned native plane payload + independent Python/NumPy reference consumer. **B:** dedicated training adapter for a selected framework that consumes the **same** frozen export; no second exporter. **Решение:** A mandatory; B optional after reference oracle.

**Acceptance:** six-profile applicable matrix with positive/negative actual consumers, deterministic export/reopen, zero split leakage, source/tensor/target oracle, historical archive byte parity. **BLOCK:** unknown→negative, partial→background, source group collision, display-derived training, unapproved schema.

### G7 — Qualification / MR.R7–R10 / RQ

**Цель:** доказанный research pilot decision на конкретной версии и разрешённом наборе данных.

**Вход:** G0–G6 evidence, independent scientific protocol, reproducible fixtures and dependency lock.

**Работы:**
- Evidence manifest per test: git SHA, dependency lock/decoder versions, OS/CPU, fixture and expected hash, exact command, observed result, artifacts, reviewer, scope and date.
- CI matrix Ubuntu/macOS/Windows: legacy regression, malformed/security, source pixel/SEG, storage/migration/crash/restore, privacy, review, export/consumer, bounded resource, concurrency and stale completion.
- Independent scientific reference: domain-approved adjudication, intra/inter-annotator disagreement, per-modality/per-task metrics, confidence intervals and error analysis; technical IoU is not clinical validation.
- Actual packaged desktop UAT (not offscreen): import→native view→annotate→review→export→independent consumer; supported display scaling, resource stress, cancellation, backup/restore.
- Decision board distinguishes SYNTHETIC QUALIFIED, RESEARCH PILOT ADMITTED, HOLD, CLINICAL EXCLUDED. Any release requires explicit sign-off; no implied LIVE/PACS/EHR.

**A:** synthetic-only technical qualification followed by controlled research pilot on separately admitted deidentified data. **B:** multi-site independent scientific evaluation under separate governance, using the same frozen software/evidence contracts. **Решение:** A first; B separate admission, not G7 shortcut.

**Acceptance:** all required checks green on exact SHA, zero unresolved P0, independent review, actual physical UAT, privacy authorization and protocol-specific human benchmark. **BLOCK:** skipped required gate, stale SHA, synthetic result described as clinical proof, missing external data authorization.

### 14.9 Cross-gate dependency and review register

| Gate | Depends on | Design deliverable | Owner decision | Evidence / status |
|---|---|---|---|---|
| G0 | baseline inventory | ADR/RTM/threat model/codec matrix | A/B per chain, privacy and schema admission | REVIEW REQUIRED |
| G1 | G0; storage CI | legacy parity, CAS/migration/recovery qualification | primary cutover separate | OPEN; PR #10 not evidence |
| G2 | G1 | manifest/NPY/TIFF exact oracle | TIFF allowlist and budgets | DESIGN ONLY |
| G3 | G2 + privacy policy from G0 | DICOM source/quantitative/spatial oracle | SOP/TS/PHI allowlist | DESIGN ONLY |
| G4 | G3 | SEG mapping, exact mask round-trip | segment/source scope | DESIGN ONLY |
| G5 | G0 privacy admission + G3/G4 | privacy/group/review evidence | deidentified-only local vs external authority | DESIGN ONLY |
| G6 | G5 + six-profile exporter | frozen dataset and actual ML consumer | native exchange version | DESIGN ONLY |
| G7 | G0–G6 | exact-SHA, physical UAT, scientific evidence | research pilot admission | HOLD |

**Parallelism:** G0 privacy policy and codec/security design start immediately; G1 legacy/CAS/export stabilization remains an independent product stream; G2 synthetic oracles can be *designed* while G1 is OPEN, but cannot be admitted or shipped. G5 privacy enforcement is prerequisite for G3 real source admission, though full G5 review qualification comes later. G6 consumer contract may be designed alongside G2–G4, but training admission follows review/split.

### 14.10 Required remediation before owner sign-off

- **RQ-01:** convert G0 consumer map into an actual symbol/SQL/UI inventory; no inferred 100% from this design document.
- **RQ-02:** attach exact-SHA CAS/legacy recovery qualification; specifically ensure the `.pending-*` retention contract is verified on all three OS.
- **RQ-03:** approve minimal TIFF and DICOM SOP/TS/pixel-layout matrix with explicit rejected cases.
- **RQ-04:** independently review Native Plane Manifest and decimal grammar, numeric/spatial oracles, version fences.
- **RQ-05:** approve DICOM SEG multi-frame-per-segment handling for one 2D source plane and reject unsupported dimensions.
- **RQ-06:** privacy owner decision for local deidentified-only vs externally attested prepared planes; no raw clinical source by default.
- **RQ-07:** qualify existing six-profile export and native independent consumer; preserve legacy contracts.
- **RQ-08:** independent review of scientific protocol, human benchmark, actual packaged GUI UAT and research-only release statement.

**Overall review verdict:** ARCHITECTURE CANDIDATE / IMPLEMENTATION HOLD. После owner approval G0 и закрытия G1 допускаются ограниченные вертикальные slices G2–G7, без изменения feature freeze текущего Universal2D до отдельного решения.


## 15. Consolidated implementation specification v1.6 — 2026-12-18

**Status: DESIGN CANDIDATE / G0 START / RUNTIME ADMISSION HOLD.** This section supersedes conflicting process descriptions in §§13–14; earlier observations remain historical evidence. Baseline main: `037d55c5d991743f1073a494ff1900ce68400296`. At observation 28/29 checks successful, zero failures, mlH915 macOS cancelled and rerun requested. Desktop Mock three OS, ISTE and geometry kernels passed. The journal watchdog change is not proof of root-cause SQLite latency remediation. COCO Preview merged (PR #14); RQ.01–07 closure remains unverified. Medical branch is 39 commits behind this baseline at review; synchronization and exact-SHA requalification are G0 tasks, not claimed complete. Existing v7/v8/v9 fences must be preserved; no automatic CAS-primary cutover. No new product scope.

### 15.1 Storage optimization disposition (OPT.01–11)

Consolidates the unique storage draft `MLF-AS-STORAGE-OPTIMIZATION-TZ-v1.0.md`; Storage R1.3 remains normative. No separate optimization project.

| ID | Required deliverable / gate | Acceptance |
|---|---|---|
| OPT.01 | G0 actual SQL/consumer inventory | Caller, query, scope, authority, transaction, bytes, plan, test; no UNKNOWN |
| OPT.02 | G1 inspect metadata projection | Exact latest revision/disposition/visibility/filter parity; no heavy BLOB/geometry decode for list unless justified |
| OPT.03 | G1 inspect pagination | Stable (created_at,id) keyset if needed; same-timestamp, empty/last page, concurrent refresh, no scope leak |
| OPT.04 | G1 conditional index tuning | EXPLAIN and measured before/after; preserve FK/unique; reject redundant indexes |
| OPT.05 | G1 transaction/WAL | FULL durability, FK ON, busy timeout 10s, short writer scopes, no blind retry ambiguous commit; instrument operation, commit and journal separately |
| OPT.06 | G1 resource preflight | Account for SQLite caches, Qt/ONNX, native arrays, history 256 MiB, overlay 512 MiB, CAS chunks and staging; 80/90% disk guard and existing reserve |
| OPT.07 | G1 CAS streaming | Exact SHA/size, bounded chunks, scoped roles, 1/10/25 GiB, 256/512 MiB role compatibility; no implicit limit change |
| OPT.08 | G1 history/recovery | Failed save preserves draft; confirmed commit + verified reload clears volatile history; ambiguous outcome reconciled before retry |
| OPT.09 | G1 diagnostics; tuning HOLD | DB/WAL/free pages/CAS/staging accounting; no automatic VACUUM/GC/purge; checkpoint only at safe measured boundary |
| OPT.10 | G1 backup/restore | Consistent DB snapshot and exact referenced CAS set where applicable; crash, cancel, ENOSPC, tamper, stale state; no loss of committed revisions |
| OPT.11 | G7 qualification | Identical baseline/candidate fixtures, three OS, actual GUI, resource and byte parity evidence |

Preserve the original storage draft in this branch as a historical reference before deleting its branch. No deletion of authoritative objects or historical revisions. Optional tuning requires measured bottleneck; do not block medical on speculative optimization. G1 test matrix includes 10k metadata rows, 100 repeated saves (proposed qualification workload), concurrent reader/writer, long reader WAL, interrupted journal finish, backup/restore and disk reserve. Larger synthetic metadata stress is optional, not evidence of actual media throughput.

### 15.2 G0 implementation admission checklist

| ID | Deliverable | Mandatory evidence |
|---|---|---|
| MS.01 | Synchronize feature branch with current main | merge base, conflict review, exact SHA, no lost main changes |
| MS.02 | Consumer RTM | actual symbol/SQL/UI/CLI/job inventory including dynamic Qt dispatch, direct SQLite opens, COCO Preview, export, restore, retention and Java consumer |
| MS.03 | Storage disposition | OPT.01–11 mapped above; current implementation vs missing evidence recorded |
| MS.04 | Reuse map | Geometry Intent, ISTE, Polygon/RLE, mlH915, history, policy and review owners; no parallel runtime |
| MS.05 | Native Plane Manifest | exact nested schema, canonical golden bytes, independent parser/oracle, strict negative matrix |
| MS.06 | Codec admission | exact TIFF/DICOM allowlist, dependency/license/SBOM, independent fixtures, explicit unsupported reasons |
| MS.07 | Schema compatibility | v7/v8/v9 read/write/restore fence matrix; new schema only by explicit ADR |
| MS.08 | RTM and acceptance | every P0 mapped to test, owner, evidence and gate; no UNKNOWN |
| MS.09 | Owner/independent review | signed ADR, privacy decision, scientific protocol, resource budgets |
| MS.10 | Storage branch retirement | original draft preserved, unique requirements traced, explicit deletion authorization |

### 15.3 Narrow P0 format admission candidate

These are proposed initial allowlists, not implementation claims or clinical validation. All unlisted combinations denied until independently qualified.

| Format | Initial candidate | Explicit exclusions |
|---|---|---|
| TIFF | classic TIFF, one explicitly selected scalar grayscale page, unsigned 8/16-bit, little/big endian, uncompressed strips, orientation 1 | BigTIFF, RGB, palette, tiled/compressed, other orientations, implicit page selection |
| DICOM | CT Image Storage (1.2.840.10008.5.1.4.1.1.2), single frame, Explicit VR Little Endian (1.2.840.10008.1.2.1), MONOCHROME2, SamplesPerPixel=1, BitsAllocated=16, valid BitsStored/HighBit, signed/unsigned | enhanced CT, compressed/encapsulated, multiframe, color, unsupported LUT or ambiguous pixel layout |
| DICOM SEG | Segmentation Storage (1.2.840.10008.5.1.4.1.1.66.4), Explicit VR Little Endian, BINARY, one admitted source plane, multiple segment frames allowed | fractional, labelmap, multiple source planes, implicit resampling, ambiguous references |

CT modality rescale must be explicitly validated; absent/unknown calibration cannot be represented as HU. TIFF other codecs/modalities require a separate admission matrix within existing gates, not new feature scope. Candidate limits: <=60 MP plane, encoded bytes and native object role limits from existing storage policy; checked multiplication before allocation; aggregate resource preflight mandatory. No raw clinical data admission. Privacy gate applies before any source publication.

### 15.4 Vertical implementation and acceptance contracts

| Gate | Minimal vertical slice | Positive oracle | Negative oracle / stop |
|---|---|---|---|
| G0 | ADR + RTM + exact baseline | all identified consumers classified | unknown authority/codec/PHI or unresolved critical baseline |
| G1 | legacy create/edit/save/reopen/export/backup/restore | exact historical bytes, revision and evidence; journal terminal state | stale revision, crash, disk full, unsupported schema, ambiguous commit |
| G2 | synthetic scalar NPY then TIFF import/view/reopen | independent sample dtype/shape/value/hash; display does not change native identity | malformed header, endian mismatch, unsupported page, budget overflow |
| G3 | admitted CT plane, Window/Level and calibration | stored values, quantitative transform, pixel-center LPS roundtrip | invalid stored bits, missing geometry, UID mismatch, PHI, stale worker |
| G4 | binary SEG import/edit/review/export | independent SEG reader; exact raster, segment/category/source identity, holes/components/overlap | wrong source/grid, fractional, missing segment, ambiguous frame |
| G5 | admitted research source and independent review | actor/receipt/revision/policy pins, same group across derivatives | self-review, stale receipt, unknown group, PHI leakage |
| G6 | approved native dataset + independent consumer | six-profile applicability matrix; exact tensors/targets, group split, legacy COCO parity | display-derived input, unknown as negative, leakage, unapproved revision |
| G7 | packaged desktop research UAT | exact SHA three OS, physical GUI, scientific protocol, independent sign-off | skipped gate, stale evidence, unresolved P0, clinical claim |

G2 depends on G1; G3 depends on G2; G4 depends on G3. G5 privacy design/enforcement starts in G0 and precedes source admission. G6 depends on approved six-profile export and G5; G7 depends on all prior gates. Synthetic oracle design may run in parallel; runtime admission remains sequential. Existing COCO Preview must remain read-only and use shared serializer; native projection is versioned separately and cannot silently change historical COCO/ZIP. No new geometry tools, second registry, second exporter, service, database or 3D.

### 15.5 Release and evidence rules

Each slice records exact SHA, dependency versions, fixture hashes, command, OS, observed metrics, positive/negative test counts, artifacts and reviewer. No skipped mandatory tests or inherited PASS across changed SHA. Existing resource SLA remains unchanged; distinguish CI watchdog from actual input/paint and save latency. G1 must record journal commit duration and distinguish operation success from journal finalization; no durability downgrade. Research pilot requires G0–G7, physical packaged UAT and independent scientific/privacy sign-off. Clinical production excluded. No implementation or owner approval is asserted by this document update.

### 15.6 G0 execution / owner decisions — 2026-12-23

**G0 IN DEVELOPMENT / G1–G7 BLOCKED by prior gate.** Owner selected main-only implementation (no feature-branch merge): transferred exactly the v1.6 specification blob `e9ab61f5d9cbd5b934678d36b975538b6ca58367` from `b5da162718ac5ad93d825df239f01202f3da6c19` to main in [cb80210](https://github.com/alimbetov/ml-factory-annotation-studio/commit/cb8021012ab8307b35e364701aa5fbbf6b554cba), parent `037d55c5d991743f1073a494ff1900ce68400296`. Comparison confirmed one document only, preserving all 39 newer main commits. MS.01 is satisfied by this owner-approved equivalent (exact spec transfer, not historical branch synchronization); main remains the sole implementation branch. No branch deletion authorized. Owner approved the narrow §15.3 P0 format contract: classic uncompressed scalar grayscale TIFF 8/16-bit, CT single-frame Explicit VR Little Endian with explicit stored-bit/geometry validation, binary 2D DICOM SEG; synthetic or verified deidentified data only, Research/Assisted Only, no clinical/LIVE, no new geometry tools and no legacy COCO changes. Dependency/license/SBOM, precise schema/authority, scientific protocol and independent review are not waived by this scope approval.

**Executed evidence on the transfer baseline:** [Storage inventory run 51277943135](https://github.com/alimbetov/ml-factory-annotation-studio/actions/runs/51277943135/job/158398258123) exact SHA `cb8021012ab8307b35e364701aa5fbbf6b554cba`: scan PASS (406 files, 308 candidate files, 3910 candidate lines); synthetic photo/video MOCK exchange and BLOB baseline PASS; report explicitly records `semanticClosure=OPEN`. This is syntactic scan coverage, not completed consumer classification. Exploratory local Linux Python 3.12.16 / NumPy 2.3.5 / Java 21.0.13: downloaded and verified Git blob hashes of all seven scripts/fixtures used (qualify_native_npy.py, qualify_native_plane.py, NativePlaneOracle.java, four native-plane-synthetic fixture files). Unmodified commands `python -m scripts.qualify_native_npy --exploratory --output native-npy-evidence.json`, `python -m scripts.qualify_native_plane --exploratory --output native-plane-python.json`, `java scripts/NativePlaneOracle.java scripts/fixtures/native-plane-synthetic.golden.json` completed 0; 3 NPY positive vectors, exact 4096x4096 uint16 roundtrip (33,554,560 encoded bytes; SHA-256 527c635cae1085e5699f80fdd6ac87b4e08aaf31e9c90f3240173682efafbe7f), 24 malformed NPY rejections, 3/3 Python/Java golden case parity, 50/50 manifest negatives, 6 stored-bit positives/3 negatives, five geometry and two quantitative oracle categories. Explicit exploratory mode: no target NumPy 1.26.4, no filelock installed (CAS storage probe not executed locally), no full checkout or physical GUI. This is only source-verified synthetic design evidence; exact-current-SHA target matrix remains OPEN, no runtime promotion. The existing medical design workflow is amended to trigger on this normative specification; existing COCO Preview push trigger also includes main (AS-DEF-033, see defect-register). Current CI qualification is required, including 3 OS, five equality and two native COCO cases/OS; no cross-SHA transfer.

| MS. ID | Current disposition and concrete next predicate |
|---|---|
| MS.01 | DONE — owner-approved file-only transfer, exact blob parity and parent preservation confirmed. No feature-branch changes. |
| MS.02 | IN DEVELOPMENT — exact inventory scan and initial grouped source map below; classify every SQL/access/dynamic UI/CLI/job/Java consumer, no unknown authority. |
| MS.03 | IN DEVELOPMENT — OPT disposition below; G1 actual recovery, budgets and measured baselines not sealed. |
| MS.04 | IN DEVELOPMENT — reviewed existing owners below; verify all actual direct and indirect consumer paths, no new runtime owner. |
| MS.05 | IN QUALIFICATION — existing synthetic NPY/native-manifest and independent Java oracle exercised; target matrix and authority-bound real codec manifest still OPEN. |
| MS.06 | OPEN — owner approved narrow candidate allowlist, but codec dependencies/license/SBOM and positive/negative independent real-format fixture qualification not yet approved. |
| MS.07 | IN DEVELOPMENT — current canonical DB checks v7/v8/v9; standalone backup verifies explicit versions; complete direct/old-executable fence and v7→v8→v9 restore/migration matrix. |
| MS.08 | IN DEVELOPMENT — existing §9 RTM and §15.4 preserved; actual exact-SHA mandatory checks and case-level evidence plus no unknown consumers. |
| MS.09 | OPEN — owner P0 scope approved; independent architecture review, privacy/authority ADR, scientific protocol, resource and codec admission remain required. |
| MS.10 | OPEN — no storage branch retirement/deletion consent; preserve original draft and trace all OPT requirements first. |

**G0 grouped consumer review** (source at `cb8021012ab8307b35e364701aa5fbbf6b554cba`; these are inspection anchors, not semantic closure of all 3910 candidate lines):

| Existing runtime boundary | Actual source anchors | G0 disposition / retained predicate |
|---|---|---|
| Legacy raster ingest and display | images.py:import_image; service.py:import_file/get_image; desktop/app.py:load_asset | RETAIN byte-identical JPEG/PNG RGB/RGBA; ADAPT explicit encoding dispatch later; unsupported native reject, no loss of original quantitative values. |
| Original/ROI/SARA | standardization.py:render_strict/require_original; sara.py:context/apply_roi; cv2d_source_provenance.py:collect_extended/replay_extended | RETAIN historical PNG source identity; ADAPT only approved native source/grid and slice replay, BLOCK native SARA pending evidence. |
| Material metadata/paging | service.py:list_assets_page/_asset_page (created_at,id, project scope, latest revision, discard exclusion); desktop/app.py:asset_selected/load_asset | RETAIN existing stable keyset and metadata projection; benchmark/qualify before any index or pagination change. |
| Geometry, Task Policy and ISTE save | cv2d_revision_draft.py:runtime_geometry_state/save_runtime_geometry_draft/save_runtime_semantic_draft/build_iste_operation_chain; desktop/client_shell.py:save | RETAIN v7/v8/v9, revision identity, existing intent/policy/chain and undo history ownership. Native plane binding requires separately approved schema/ADR. |
| Preview and historical serializer | desktop/client_shell.py:open_coco_preview/_open_coco_preview_readonly; coco_export_preview.py:preview_image; export.py:collect_snapshot/build_dataset; semantic_export.py | RETAIN read-only transactions, canonical geometry and exact same-context JSON; ADAPT separately versioned native projection only after admission. AS-DEF-033 CI gap addressed. |
| Primary storage/open authority | db.py:_check_runtime_schema/connect/transaction; workspace_content.py:WorkspaceContent._mirror_blob/mirror; content_store.py:ContentStore.put_stream/verify/copy_verified | BLOB remains authoritative; no automatic CAS-primary cutover, no new schema or path aliases. FULL durability, foreign keys, 10s busy timeout, bounded verified content. |
| Storage recovery and retention | service.py:backup_workspace; managed_files.py:verify_backup_structure/create_backup/create_export; workspace_restore.py:verify_database/restore_workspace; retention.py; scripts/restore_workspace.py/workspace_retention.py | RETAIN standalone snapshots with sidecar guard and checksum, existing explicit backup trust; ADAPT complete reference set after authority transition, never delete unknown or historical objects. |
| Source authority and grouping | source_local.py:resolve/raw_bytes; source_groups.py:group_for; cv2d_source_provenance.py | RETAIN source SHA/version/group identity; BLOCK patient/specimen admission until privacy/group authority and duplicate graph qualification. |
| Exchange and independent review | mock_outbox.py:stage_cv2d/send; mock_review.py:claim/decide; cv2d_submission.py; desktop/jobs.py | RETAIN exact immutable receipt, review separation, context and publication; no LIVE or medical admission from MOCK. |
| Recipe / delivery | cv2d_dataset_recipe.py:preview/freeze; mock_dataset_export.py:_write_archive; mock_dataset_delivery.py:validate_pair/stage/send | RETAIN current read-only preview and group locks; current guard rejects CV2D recipe export, so G6 BLOCKED until qualified task-specific projection; no guard removal as workaround. |

**OPT.01–11 disposition at G0:** OPT.01 scan PASS/semantic OPEN; OPT.02/03 existing metadata-only projection and exclusive keyset present, parity and 10k workload OPEN; OPT.04 measurement/dedup EXPLAIN decision OPEN, no speculative index; OPT.05 version precheck, FULL, FK and busy timeout present, operation/commit/journal duration and ambiguous outcome qualification OPEN; OPT.06 existing storage budgets and preflight present, combined native/Qt/AI/RSS budget OPEN; OPT.07 CAS stream/mirror present, primary authority and 256/512 MiB role compatibility, exact 1/10/25 GiB matrix OPEN; OPT.08 immutable v7/v8/v9 and editor history present, retained crash/reload/ambiguous save evidence OPEN for G1; OPT.09 storage report and guarded retention present, tuning/vacuum/GC HOLD; OPT.10 SQLite backup and verified restore present, complete referenced-CAS set/authority recovery OPEN; OPT.11 full three-OS + physical reference qualification OPEN. Existing P0 constraints (AS-DEF-009/010/012/014) remain tracked in defect register. G1 must execute existing legacy/storage regressions and review actual measurement and required gates before change; no runtime decoder, new dependencies, table, schema, geometry tool, or format activated by this increment.

### G0/G1 inherited storage correction — 2026-12-23

Source and evidence: exact main `2e4a8415e641baad41a26cd1825f46b084c77d80`, tree `0539b97761b1f0e4db4780cd4c5eaeae134ade4a`; [storage run 51278864930](https://github.com/alimbetov/ml-factory-annotation-studio/actions/runs/51278864930), artifact 17638124869. Inventory admission PASS (406 files, 308 candidate files, 3910 lexical candidate lines; 8228 syntactic access sites), design digest `2f98a3702007a210d27c76f029c4199e3bb4f2846cc5fe25f887bcf1e93da7a1`, exchange digest `e120bf380fc8408e47e990c934cb2248896404f439913cd39f56131b38ece1cc`, **semanticClosure OPEN**. Actual synthetic v7 photo snapshot: 50,733,056 database bytes, 50,451,828 logical BLOB bytes, integrity/read-only byte parity PASS; separate synthetic photo/video MOCK exchange, archive and receipt replay PASS. Neither proves CAS-primary restore or medical data readiness.

**Resolved access-site subset:** reviewed every DB_OPEN, BLOB_HANDLE and DB_BACKUP candidate in the non-test roots of this artifact, mapping AST locations to 27 verified source Git blobs. Counts include wrappers and non-storage signals, not independent connections or physical transactions.

| Kind / count | Actual roles and authority |
|---|---|
| 283 DB_OPEN: 266 Qt signals | 265 desktop and one qualification-script signal connections; not SQLite access. |
| 8 production raw SQLite opens | db.py: three opens (preview read-only, canonical read-only fence, runtime mutable); desktop/client_shell.py: one read-only preview with same schema guard; managed_files.py: closed standalone read-only verification and private backup destination; service.py: private backup destination; workspace_restore.py: private staged restore copy. |
| 3 wrapper calls | db.py transaction and initialize; retention.py maintenance. Existing guarded connect authority retained. |
| 6 qualification/simulation raw SQLite opens | qualify_storage_design.py: three closed-copy/snapshot opens; run_process_simulation.py: three simulation DB opens. Not production runtime authority. |
| 11 production BLOB handles | nine read-only: export.py (3), retention.py (1), source_local_video.py (3), workspace_content.py mirror (1), workspace_restore.py verify (1). Two write handles in service.py: video source ingest and MOCK submission archive. |
| 3 SQLite backup calls | managed_files.py and service.py: transactional source to private snapshot; qualify_storage_design.py: evidence-only copy. Restore source is always SHA-pinned standalone SQLite; existing sidecar rejection is retained. |

This classifies 297 concrete candidates (283 + 11 + 3) in the stated subset; 7931 other syntactic sites remain outside this specific classification, including test sites and indirect/dynamic consumers. Full per-site SQL, transaction/mutation, CAS/authority reference graph and Java/API consumer semantic closure (MS.02/04/08, OPT.01) is still OPEN. No new audit gate, false-positive suppression, schema or CAS cutover.

**MS.07 / AS-DEF-009 (P0) reproduced:** a canonical v8 workspace retaining committed Geometry Intent could be relabelled v7, enter the runtime write transaction and return false from `has_geometry_intent`. Restore already rejects that table/version mismatch, but the shared runtime guard did not. The same runtime guard now rejects a retained v8/v9 Geometry Intent table under any legacy version 0–7 before mutable open; the existing v9/ISTE fence remains intact. This applies to canonical workspace read/write transactions, initialization, and both read-only preview consumers. No change to geometry/ISTE evidence, DDL, serialization or migration paths. Prior canonical-only/old-executable limitations still apply; the fence is not protection from arbitrary external SQLite writers.

Actual local Linux CPython 3.12.16 / SQLite `3.55.0` regression against verified base sources and the same tests after the candidate fix: `python -m unittest discover -s tests/desktop -p test_workspace_schema_fence.py`. Before: 3 test methods, 50 failed subcases; after: 3/3 methods PASS (valid v7/v8/v9 bootstrap/reopen and interrupted job recovery; 10 physical downgrade combinations and 2 committed-WAL downgrade combinations across 5 open surfaces each; no mutable connection, unchanged DB and WAL bytes). Physical schema fixtures deliberately do not claim valid task-draft or ISTE-chain semantics. Existing actual v8/v9 restore tests strengthened to require refusal of a standalone downgraded copy even with its recomputed digest, no destination publication and unchanged source/backup. These integration tests and retained v7/v8/v9 migration/restore, COCO/SARA/ISTE and Desktop tests require CI at the new exact SHA. No local full pytest/Qt dependency environment; no independent review yet. Existing Desktop engineering run explicitly includes the new regression. Defect and G0/G1 statuses remain OPEN / IN DEVELOPMENT; G1 admission remains BLOCKED pending complete G0, exact-SHA recovery evidence and independent review. No clinical or medical-format activation.

### G0/G1 storage source-role recovery qualification — 2026-12-23

Base `0a92e3f23285bd4def17f53aa392b45870843c7e`, tree `b72db6ee0a1b7e38be4cfd0b1e71458a028010ef`. [Exact Desktop run 51281385952](https://github.com/alimbetov/ml-factory-annotation-studio/actions/runs/51281385952): artifacts 17642574511 (Ubuntu), 17643539472 (macOS), 17646162323 (Windows) contain expected/actual identical SHA and 346/346 engineering test cases each without skips/failures. Specifically selected 26 migration/fence/restore cases per OS (78/78; includes prior AS-DEF-009 shared schema fence, committed WAL, v8/v9 actual restored-byte/failure predicates and downgrade rejection). Full Desktop artifacts 17644965142, 17645058297, 17646095822: 1804 cases per OS, zero failures/errors, respectively 8/9/9 skips; 29/29 selected storage/recovery/mirror cases per OS, no selected skips. This qualifies that base's applicable cases; it does not certify aliases, historical executables, independent architecture/physical UAT or any subsequent commit. [Large workspace run 51281386025](https://github.com/alimbetov/ml-factory-annotation-studio/actions/runs/51281386025) artifacts 17640234996 and 17642481989: 10/25 GiB synthetic repeated-PNG export PASS with archive and independent consumer evidence. This is not complete CAS-primary recovery.

[Storage inventory run 51281386091](https://github.com/alimbetov/ml-factory-annotation-studio/actions/runs/51281386091) artifact 17640228690 exact base: 407 files, 309 candidate files, 3954 candidate lines, 8278 AST/access sites, admission PASS, semanticClosure OPEN. Design digest `b86b3ca442d3b8f4f3ef6ad4dcec9dbdc0b5b13d8ef07c139d4834e79ab737ee`; exchange digest `58e110505733a9cac54a794d6174d974206fd6584da9d2a921e5ce0d5b07c06f`. In the current increment, matched all 641 SQL candidates in 61 non-test Python source files to their exact AST call locations; classified the leading operation (not number of statements, including compound scripts). Manually resolved the 12 nonliteral/otherwise unclassified leading forms: two schema-statement loops in cv2d_revision_draft, seven reads in db/cv2d_revision_draft/service/workspace_content/qualify_storage_design, one PRAGMA prefix, one conditional BEGIN and one VACUUM. In total 358 read, 120 mutation, 65 DDL, 79 PRAGMA, 18 transaction control, 1 maintenance. Forty dynamically constructed forms were surfaced for bounded-parameter/identifier review; operation class does not attest receiver or transitive authority. Mapped 252 transaction calls (157 default-read / 95 explicit requested writes), and 32 explicit CAS sites (17 backend: ContentStore internal path resolution 8, Studio read/path 2, WorkspaceContent journalled mirror 7; 15 qualification-only in native NPY/content stream). These are disjoint kinds, plus the previously resolved 297 DB_OPEN/BLOB_HANDLE/DB_BACKUP sites, 1222 access candidates at operation level on this base. Source review used 145 exact blob-hash verified files including all 104 backend/studio Python modules. MS.02/04/08 remain IN DEVELOPMENT: test, indirect/dynamic/file/geometry consumer and role-aware transitive semantic closure, authority DB and Java/API qualification not proven. No primary CAS authority switch.

**AS-DEF-010 / OPT.10 P0 source role loss reproduced.** A standalone backup with an independently recomputed file SHA, missing original JPEG/PNG bytes, or a missing/mismatched video-frame/source link could be restored successfully. The non-NULL BLOB digest loop silently skipped absent photo originals; required video linkage was not checked in the shared restore verifier. A real Studio photo/video import/backup/restore regression covers two photo formats and five video damages (missing frame, source ID, source SHA, group, project). All seven failed on the unmodified base; candidate requires source-role presence and exact root video linkage, leaves optional original BLOBs on PREPARE/augmentation descendants unchanged, rejects before publication, uses existing verify_database for both restore and managed/standalone verification. Existing schema, COCO, Geometry Kernel, ISTE and SARA unchanged. Local isolated Linux environment with pinned application/test dependencies (Python 3.12.16, Pillow 13.0.0, NumPy 1.26.4, filelock 4.3.0, PySide6-Essentials 6.12.1, pytest 9.2.0, real FFmpeg/ffprobe): 61 retained restore/storage/schema tests + 75 subtests PASS; 25 actual v7/v8/v9 task-draft, migration, chain and backup/restore cases PASS, 86 total methods/cases. Current exact SHA CI and independent review pending; missing whole-chain and transitive reference closure, remote authority and complete CAS-primary recovery remain OPEN.

**MS.06/09 supply-chain admission BLOCKED — AS-DEF-034.** [Windows supply-chain job 158409677532](https://github.com/alimbetov/ml-factory-annotation-studio/actions/runs/51281386044/job/158409677532), artifact 17641595057, `vulnerabilities.json` SHA-256 `5ae6f639208270a41dfc288435a447817d88c6bbc9947e1e14275a3e9a4e830d`: pip-audit detected Pillow 13.0.0 / CVE-2026-137940 ([GHSA-rr9w-vmjp-9cg9](https://github.com/advisories/GHSA-rr9w-vmjp-9cg9)); no patched release listed as of 2026-12-23. This is a dependency release gate, not proof that application runtime exercises the affected operator. Reviewed backend runtime (all 104 modules) for ImageMath references, none found; explicit JPEG/PNG admission retained, no TIFF/DICOM activation. Do not waive audit, silently upgrade to an unqualified version, use an ad hoc vendor build or weaken the gate. Require upstream fixed release/approved mitigation, full license/SBOM and no known vulnerabilities, new exact-SHA matrix. Five unrelated macOS cancellations were resubmitted on the exact base using rerun-failed-jobs; not product failure evidence. G0/G1 remain OPEN / G1 BLOCKED pending full admission. Feature Freeze remains active; clinical use and medical decoders remain HOLD.


### G0/G1 historical source-family recovery correction — 2026-12-23

Exact base `6a5a2a3fd343cc40c6c040e29afd33fc56733fc1`, tree `9eb2952eaae018a1426b306c698dc73a73025229`. [Storage inventory run 51297872408](https://github.com/alimbetov/ml-factory-annotation-studio/actions/runs/51297872408), artifact 17647174563 verified exact base SHA; 407 scanned files, 8310 syntactic access candidates, design digest `bba02110a8f8a5981d026f36490d2a3d1938672e42f7fe004d2589b2a2860f82`, exchange digest `92203ff2f57ad6796e9fd3bb6328af791f353d364a273c6a228a245ba586cda9`. Inventory admission PASS, **semanticClosure OPEN**: this does not transfer earlier per-site classifications to a changed source or prove complete indirect consumer semantics.

**G1 / AS-DEF-010 / OPT.10:** real Studio PREPARE chain and augmentation from a historic approved parent could be restored after 12 distinct parent/source/revision/recipe corruptions despite clean integrity_check, foreign_key_check and recomputed backup SHA. Reuse the shared SQLite verifier to reject inconsistent same-source/project/group edges, unrooted cycles, incorrect PREPARE recipe parent and nonapproved/missing historical parent revision. Keep valid stale historical derivatives (current export/replay admission is a separate predicate). No DDL, new API/format, dependency, Geometry Kernel, ISTE, SARA or COCO change. Regression in the existing `tests/desktop/test_restore_provenance.py`: before 12 negative cases failed to reject, positive valid historical copy passed; fixed verifier rejects all 12 in restore and managed backup verification without destination publication or input alteration, and restores positive case byte-for-byte. Actual retained suite Linux pinned environment: 74 tests +75 subtests PASS; selected actual v7/v8/v9 migration/evidence/restore suite 25 PASS (99 total test cases plus 75 subtests); exact candidate CI pending. A separate 10,001-node synthetic metadata lineage passes and 10,000-node disconnected cycle is rejected; the recursive step uses existing `assets_augmentation_family_idx`. It is not full physical or CAS-primary backup qualification. Fix and detailed case identity recorded in AS-DEF-010.

**Admission decision:** owner approved waiting for the official patched Pillow release while preserving the strict supply-chain gate (AS-DEF-034 / CVE-2026-137940). No dependency or audit policy change. G0 implementation IN DEVELOPMENT (MS.02/04/08 full transitive semantic closure and independent review still OPEN), G0 admission BLOCKED (MS.06/09 supply chain plus remaining evidence); G1 targeted inherited storage remediation continues, G1 admission BLOCKED on G0 and complete recovery/legacy evidence. The legacy MOCK archive still lacks an independently stored archive digest; complete referenced-CAS set, authority recovery and physical/independent qualification are not proven. Exact fixed SHA Desktop/COCO/ISTE/storage and supply-chain qualification required; no claim of DONE. Feature Freeze remains ACTIVE. G2 TIFF, G3 DICOM Native and G4 DICOM SEG runtime activation HOLD, no clinical use.


### G0/G1 legacy MOCK archive recovery correction — 2026-12-23

Exact base `bb00b7df4d432ed9491c1861d50405395cc7303a`, tree `5543fb7f5e3340b8bcaa2c20369e3661dd8a279e`. [Storage inventory run 51299710790](https://github.com/alimbetov/ml-factory-annotation-studio/actions/runs/51299710790), artifact 17648201955: verified exact SHA, 407 scanned files, 8344 access candidates, admission PASS / **semanticClosure OPEN**. Design digest `70390983d16431690739fbf1c6d88f37e884ea4bfe32276e2f655d53a0385ece`, exchange digest `ce819ae81adcdd380c2a09049fdfd4f1943f1543307897384749a44e2f8d4947`. Direct consumer subset for legacy MOCK archive reviewed: service is sole writer/replay; backup producers and managed verifier reuse workspace_restore; retention and inventory use size/role metadata; the historical client receipt list is not a verified package or review/training authority. Static access inventory remains distinct from complete transitive authority closure.

**AS-DEF-010 / OPT.10:** actual corruption of a persisted archive before a fresh normal SQLite backup passed database and FK checks, restore and same-key receipt replay. Added the shared BLOB-streamed verifier of the existing ZIP manifest/checksums (same project, inventory, CRC, exact ledger and payload SHA/length). Require current v7+ archive table, validate during backup/restore, replay and new write before commit. Retain 512 MiB legacy archive size limit, current producer inventory and bounded directory/manifest/ledger reads (16 MiB), stream individual payloads at 1 MiB, no archive extraction, schema/receipt/COCO changes or historical regeneration. Tests: 14 fail-to-reject on exact base; fixed 14 reject; positive history and real >16 MiB archive stream/cancel checks PASS. Actual pinned Linux candidate 143 retained storage/recipe/reliability tests +75 subtests PASS including 16 new cases, 25 actual v7/v8/v9 migration/revision/restore cases PASS, one concurrent idempotency case PASS (169 +75 subtests). Independent archive SHA is still absent in the legacy schema; internal checksums cannot attest coherent whole-archive substitution/whole-row loss. Existing report remains explicit; full CAS-primary and authority restore, complete consumer RTM and independent review OPEN. Exact fixed-SHA Desktop/Storage/COCO/ISTE qualification remains required. On base, COCO and classical macOS jobs cancelled (Ubuntu/Windows successful), Windows supply chain failure remains the known Pillow advisory, not waived. Preserve Feature Freeze, G0 admission BLOCKED by supply chain and remaining evidence, G1 admission BLOCKED; TIFF/DICOM/SEG HOLD. No medical or clinical admission.

### G0/G1 — owner-approved AS-DEF-010 recovery increment (2026-12-23)

Baseline `c62ec60022f1d187a80f4ef8861d8136ebfb6635` / `003625dd7392c16a752b668be93b56e6cf32b471`. **Feature Freeze ACTIVE; G0 IN DEVELOPMENT / G1 IN QUALIFICATION, gates not admitted; G2–G7 BLOCKED.** The owner approved independent legacy MOCK archive digests through a minimal version-fenced migration and isolated shared MOCK authority backup/restore; no other format or feature scope approved. Retain legacy v7/v8/v9; physical v10/v11/v12 identify the same effective geometry contracts plus the archive digest extension. Old historical SHA-less entries stay unverified (not re-attested by reading present bytes), preserved exactly but not eligible for idempotent re-publication. New archive SHA stored/verified atomically; no ZIP/COCO change. Details and regression identities: [AS-DEF-010](../reviews/defect-register.md).

Offline engineering commands (from the repository with the existing pinned environment; paths are examples):

```bash
python -m backend.studio.authority_recovery backup /path/to/mock-root /path/to/new-backup --owner workshop-owner --offline
python -m backend.studio.authority_recovery restore /path/to/new-backup /path/to/new-isolated-root --owner workshop-owner --manifest-sha256 INDEPENDENTLY_RETAINED_SHA256
````

Stop all MOCK clients before backup. Select the complete existing authority root explicitly; the owner label is not authentication. Retain the emitted manifest SHA independently (not merely beside the bundle). Restore refuses an existing/inside-storage destination, verifies identity, inventory and exact whole-database SHA, validates declared authority BLOB roles and accepted receipt/review bindings, reconstructs and verifies the referenced scope image CAS from existing SQLite BLOB authority before exclusive directory publication. Missing local scope referenced by existing local sources or receipts and unknown root/scope inventory block backup; no automatic overwrite or deletion. Managed/external files, unreferenced CAS and retention scratch are not restored by this kit; they remain protected at source. Legacy standalone restore remains explicit SQLite-only followed by existing CAS mirror/reconciliation. No claim of clinical use, malicious host-level alteration resistance, power-loss or multi-process qualification. Current local focused evidence 105 PASS +105 subtests, separately four actual v7/v8/v9 and v10/v11/v12 migration/save/reopen/restore cases PASS on pinned Linux; exact-current-SHA 3-OS and independent operational recovery/admission still pending. Supply chain gate unchanged, no TIFF/DICOM Native/DICOM SEG activation. AS-DEF-010 remains OPEN (implemented predicates pending RQ and remaining operational/managed file closure).
