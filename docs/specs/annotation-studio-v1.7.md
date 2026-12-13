# ML Factory Annotation Studio — техническое задание v1.7
## Native Desktop Client for ML Data Factory

Дата: 13.12.2026. Статус: IMPLEMENTATION BASELINE — согласованная владельцем стратегия Desktop Client; конкретные открытые решения ниже требуют подтверждения. Это требования, не отчёт о реализации. Репозиторий alimbetov/ml-factory-annotation-studio. Ветка разработки feat/desktop-client-shell-r1. Исходная точка клиентского пилота e46f3b97f93f39d34a644be04903aaea5ac4c334.

**Нормативность:** v1.7 — уточняющий слой к [ТЗ v1.6](annotation-studio-v1.6.md), [LIVE Exchange v1.6](../contracts/live-exchange-contract-v1.6.md), [Package v2](../contracts/package-semantic-contract-v2.md), [геометрии v1.5](../contracts/augmentation-geometry-contract-v1.5.md). Все требования v1.6, включая AC-01–76, PRE-01–18, 13 аугментаций, матрицу форматов/ОС, безопасность и качество, сохраняются. При конфликте интерфейсных требований действует v1.7; более строгие инварианты безопасности/данных не отменяются. Изменение wire schema только отдельной версией. [Предварительный draft](desktop-client-shell-v1.7-draft.md) сохраняется исторически. Не расширять область до реализации Data Server/Training Factory в этом репозитории.

## 1. Назначение и критерий результата
Полноценный native thick client для получения серверных фото/видео и локальных источников, извлечения кадров, стандартизации, ручной/AI-разметки, QC, отправки COCO и метаданных, получения технической квитанции и независимого server review. Работает как автономный LOCAL, детерминированный MOCK без внешнего сервера и LIVE с согласованной платформой. Пользователь проходит весь цикл через GUI, без SQL, командной строки или прямого service API (кроме установки/диагностики разработчиком).
Первый рабочий рубеж — Desktop MOCK end-to-end с реальной обработкой и реальными артефактами. Полный P0 — все требования v1.6 + настоящие четыре маршрута LIVE, внешняя серверная приёмка и квалификация платформ. Эти рубежи не эквивалентны.

## 2. Граница трёх компонентов
| Компонент | Стек | Ответственность |
|---|---|---|
| MLF Annotation Studio (текущий) | Python 3.12, PySide6/Qt Widgets, OpenCV, Pillow, NumPy, SAM, PyTorch/ONNX по engine, FFmpeg/ffprobe, pycocotools, SQLite, SHA-256 store | Local processing, UX, acquisition, annotation, QC, packaging, transfer, offline workspace |
| MLF Data Server (внешний) | Spring Boot, PostgreSQL, RustFS S3, OIDC | Identity/roles, tasks/lease, taxonomy/profile, storage, validation, review, split, immutable dataset versions |
| MLF Training Factory (внешний) | Python/PyTorch, adapters, Prefect candidate | Materialization, training, evaluation, experiment/model registry |

Desktop не обучает целевые модели, не реализует server admin и не требует React/Node.js, web server или Docker для работы пользователя. Не хранит постоянные S3 credentials. Actual server/IdP/schema agreement — блокирующая зависимость LIVE, а не повод имитировать production.

## 3. Режимы, роли и навигация
- LOCAL: без входа/сети, пользовательский локальный проект, QC и DATASET_EXPORT, честная local authority. Не сериализовать LOCAL как MOCK/LIVE в старой annotation schema.
- MOCK: явный demo login, synthetic server projects/roles/tasks/catalog, локальный adapter и fixture store; реальные decode, hashes, transforms, geometry, COCO, package validation, journal; симуляция только внешней authority/transport. Receipt MOCK_ACCEPTED. Любой simulated review явно MOCK.
- LIVE: OIDC Authorization Code + PKCE (system browser), серверные эффективные права, project context и lease; разрешённое offline editing, никакой публикации без актуальной авторизации. Server decision authoritative.
- Роли ANNOTATOR, REVIEWER, PROJECT_ADMIN из v1.6; effective capabilities от сервера, не локальный switch. MOCK роли демонстрационные. REVIEWER имеет отдельную demo identity; не выдавать self-approval за независимую приёмку.
- Навигация: sign-in → projects → app shell. Sidebar: Dashboard, Incoming, Workspace, Video, Preparation, Annotation, Augmentation, QC, Outgoing, Transfers, History/Review, Dataset, Settings. Header: mode, connection, server/project, identity, sync state; bottom: job/progress/error. Маршруты по stable ID, без смешивания выбранных объектов/контекстов.
- Смена проекта, режима, logout и close: Save/Discard/Cancel для dirty draft; активный commit не прерывается произвольно, durable job/outbox сохраняются. При истечении сессии сохранять черновики и показывать AUTH_REQUIRED; не переносить их в другой scope. Навигация сохраняет zoom/selection для того же image revision, но не показывает stale result другого объекта.

## 4. Экранный реестр (17 маршрутов, 16 P0 + Dashboard P1)
Каждый экран — самостоятельный сценарий Qt, не обязательное отдельное окно. Стартовый shell не заменяет существующие Canvas/CropMaster/Video services.
| ID | Экран | Содержание / действия | Условие завершения |
|---|---|---|---|
| CUI-01 | Connection / Login (P0) | Profile, HTTPS URL, режим, status, Connect, sign-in system browser, cancel, offline policy | Только valid session открывает LIVE; MOCK/LOCAL не делают сетевых вызовов |
| CUI-02 | Projects (P0) | Authorized cards/list, role, context version, taxonomy/profile, select/switch | Immutable project context получен, cache scope проверен |
| CUI-03 | Dashboard (P1) | Counts assigned/downloaded/draft/ready/pending/failed, recent actions | Все числа из actual state, empty/error/loading distinct |
| CUI-04 | Incoming / Tasks (P0) | Tasks/Assets tabs, search, filters kind/status/date/task, cursor pages, multiselect, claim/release, details | Разрешённые версии источников выбраны; task lease виден |
| CUI-05 | Intake / Download (P0) | Server and local intake, progress bytes, per-file results, raw policy, duplicate, cancel/retry | Проверенные байты опубликованы в cache, source mapping durable |
| CUI-06 | Workspace (P0) | Local source/frame/canonical tree, status, dimensions, revisions, thumbnails, selection | Точная версия открыта в соответствующей studio; original read-only |
| CUI-07 | Video Studio (P0) | Preview/player, stream selector, timeline, range, interval/manual selection, frame QC, extraction progress | Frames linked to exact video SHA/version, PTS/timebase/group |
| CUI-08 | Preparation (P0) | Original vs preview, profile, PRE controls, CropMaster, rotate/resize, batch, QC | Preview hash matches committed canonical child, recipe/version retained |
| CUI-09 | Annotation (P0) | Canvas, toolbar, class palette, object list, vertex/mask/BBox, Undo/Redo, SAM prompt/weights, save | Exact geometry/revision/taxonomy; no stale AI proposal accepted |
| CUI-10 | Augmentation (P0) | Parent/revision, allowed recipes, seed, transform/overlay before/after, batch, split gate | Independent derived bytes and transformed mask; TRAIN policy enforced |
| CUI-11 | QC (P0) | Per-item geometry, dimensions, taxonomy, source/hash, provenance/profile, duplicate/split; blocking/warnings | Errors block freeze; authorized override records actor/reason |
| CUI-12 | Outgoing (P0) | Exact revision selection, summary, files, raw disposition, bytes/digest, manifest/COCO/QC preview, freeze/send | Explicit immutable per-image packages; no hidden drafts or unrelated assets |
| CUI-13 | Transfers (P0) | Incoming/outgoing jobs, stages/bytes/parts, cancel/retry/reconcile, actionable errors | Durable journal; restart recovers or marks unresolved; no false receipt |
| CUI-14 | History / Review (P0) | Receipt, submission status, reviewer, comments, exact image/revision, return to work | Technical acceptance != approval; rework creates new revision |
| CUI-15 | Conflict Resolution (P0) | Server/local diff, taxonomy mappings, lease/context refresh, discard/retain/rebase | No silent class remapping/overwrite, original draft remains |
| CUI-16 | Dataset Manager (P0) | Group/split, server versions, eligibility, create/validate request, LOCAL/MOCK export | Immutable exact snapshot; no leakage; server owns LIVE READY |
| CUI-17 | Settings / Diagnostics (P0) | Profiles, cache/disk, offline/retention, models/checkpoints, backup/restore, redacted errors, logout | Safe scoped settings; no secret disclosure or implicit deletion |

Общие состояния всех data pages: loading, ready, empty, filtered-empty, offline/cache age, forbidden, failed/retry. Disabled action shows reason. Строки таблиц: стабильный ID, name, MIME, bytes, dimensions/duration where known, source version/SHA, origin, task and status. Pagination only according to negotiated API, selection persists by ID/version, not row index. Keyboard navigation, scroll, resizing, high-DPI, RU labels with machine-readable error codes. EN localization P1; не заявлять полную локализацию без проверки.
CUI trace to v1.6 UI: 01→UI-01; 02/04→UI-02/03; 05/06→UI-03/11; 07→UI-04; 08/11→UI-05; 09→UI-06; 10→UI-07; 12/13→UI-08; 14/15→UI-09; 16→UI-10; 17→UI-11. Dashboard optional.

## 5. Four acquisition workflows
| Origin | Intake | Processing | Return |
|---|---|---|---|
| SERVER_IMAGE | Authorized task + exact source download, SHA/size/decode | prepare → annotation → QC | canonical if needed + per-image annotation submission; no raw reupload |
| SERVER_VIDEO | Authorized video download/probe; verified identity | stream/PTS frames → prepare → annotation/QC | per-frame canonical/annotation with video lineage; no raw reupload |
| LOCAL_IMAGE | User selects file(s)/folder, staging/hash, authorized intake task | same pipeline | raw registration per raw policy → canonical + submission |
| LOCAL_VIDEO | Local video staging/probe, authorized intake task | same frame pipeline | raw registration/resumable upload when required → per-frame submissions |

LOCAL export does not require task/registration. MOCK exercises equivalent intake/registration policy through adapter and synthetic fixtures. Source raw policy REQUIRED/OPTIONAL/DERIVED_ONLY per contract; unknown blocks LIVE publication. Source path outside workspace never transmitted. Original bytes immutable; dedup within scope only; related observations/group identity preserved. Source mapping persists server instance/tenant/project + local/source/version IDs + verified SHA. No cross-tenant dedup disclosure.
Video: comply with v1.6 PTS/timebase/grouping and P0 codec matrix; current interval-only pilot not full Video Studio. Include failed file, invalid PTS, unsupported codec, cancellation and disk-full tests. Multiple files independent results, no claim of batch atomicity across unrelated sources.

## 6. Domain architecture and reuse
UI → application use cases/controllers → domain ports → adapters. No HTTP/SQLite DTO manipulation in widgets. Suggested modules: desktop/shell, desktop/pages, desktop/viewmodels; application/session, intake, workspace, qc, submission, sync; backend/studio remains geometry/preparation/video/augmentation/export kernel. Ports: SessionProvider, ProjectContextProvider, TaskGateway, SourceGateway, TransferGateway, TaxonomyProvider, ProjectRepository, AssetRepository, JobRepository, SubmissionGateway, ReviewGateway, DatasetGateway, SyncOutbox, SecretStore.
Adapters: local file/SQLite; MockServer adapter with durable synthetic authority; LIVE HTTP/authorized storage; optional HTTP loopback fixture only for transport tests, not necessary for offline MOCK. UI parity across supported modes. No fork of processing kernel; refactor existing single demo PROJECT_ID and workspace assumptions before multi-project operation. Preserve original legacy launch until regression + shell admission; migration backup and recovery documented. Do not quietly merge independent feature branches.
Async: Qt worker for bounded IO; isolated subprocess for FFmpeg/AI/heavy jobs where needed, explicit resource limits, cancellation/checkpoints; worker results tagged with scope, image version, job/run ID. UI thread only renders. Separate query/page load cancellation from durable transfer cancellation; ignore stale callbacks. Actual progress bytes when known, indeterminate when not known.

## 7. Storage and identity
Scope = mode + serverInstanceId (LIVE only) + tenantId + projectId + userId. Stable opaque workspace directory key, no user-controlled path traversal. SQLite metadata and verified SHA-addressed immutable content; current BLOB/mirror migration not final CAS. Migration transactional/reversible, never drop existing BLOB before complete verified cutover and restore qualification. Workspace lock and single writer as appropriate.
Logical records: connection profile (no secrets), session metadata, ProjectContext snapshot, task/lease, SourceRef, LocalImport, AssetMapping, VideoFrame, CanonicalImage, PreparationRun, AnnotationRevision, QCReport, AugmentationRun, Job, OutboxItem/Part, Receipt, ReviewDecision, DatasetRef, AuditEvent. Versioned migrations and foreign keys. Outbox item points at immutable file bytes/digest, not current editable image.
Backup consistent SQLite + content manifest/objects after CAS cutover; restore to clean isolated path. No token/temporary signed URL in backups. Retention and quota per project policy; show pending uploads and prevent cleanup of referenced bytes. Offline access only permitted by cached policy, reconnect requires revocation/lease checks; no remote-wipe guarantee.

## 8. Authority and state machines
Separate source, processing, transfer and review axes; one status string cannot represent all.
- Intake: DISCOVERED → STAGING → VERIFIED → AVAILABLE; FAILED/QUARANTINED/CANCELLED explicit. Only verified bytes become available.
- Local preparation/annotation: source → canonical → DRAFT revision → LOCAL_QC_READY; new edits create new revision; legacy pilot APPROVED maps only to mock/local semantics. Do not rewrite stored old revisions.
- Submission: DRAFT → STAGED → UPLOADING → COMMITTING → ACCEPTED/REJECTED/CONFLICT. OFFLINE/AUTH_REQUIRED/RETRYABLE and COMMIT_UNKNOWN are transfer conditions; COMMIT_UNKNOWN reconciles GET status using same identity/key. Cancellation pre-commit recoverable; no claim of rollback after possible commit.
- Review: NOT_SUBMITTED → PENDING_REVIEW → APPROVED/CHANGES_REQUESTED (server authoritative in LIVE; simulated explicit in MOCK). Technical ACCEPTED not review. CHANGES_REQUESTED → new local draft with feedback/parent; old package retained.
- Split: UNASSIGNED → server-assigned TRAIN/VAL/TEST; assignment version required. Training augmentation publication allowed only approved parent + current TRAIN; children inherit group/split. Preview not publish. Dataset READY only server-owned in LIVE.
- Session: SIGNED_OUT → AUTHORIZING → AUTHENTICATED; AUTH_REQUIRED / OFFLINE_PERMITTED / FORBIDDEN. Refresh single-flight, no repeated authentication storm. No automatic workspace switch after login to different user.
Task status and lease follow server contract, claim/renew/release CAS, expiry/conflict blocks publish until resolved.

## 9. API integration — existing 26-operation inventory
Use existing LIVE exchange §7, not a parallel API. Formal OpenAPI + DTO/metadata schema + version negotiation required before LIVE coding/admission.
| Area | Existing operations |
|---|---|
| Identity/project | GET /v1/session; GET /v1/projects; GET /v1/projects/{projectId}/context |
| Tasks | GET /v1/projects/{projectId}/tasks; GET /v1/tasks/{taskId}; POST /v1/tasks/{taskId}/claim, /renew, /release |
| Sources | GET /v1/projects/{projectId}/assets; GET /v1/assets/{assetId}; POST /v1/assets/{assetId}/download-url; POST /v1/projects/{projectId}/assets; POST /v1/assets/{assetId}/upload-urls; GET /v1/assets/{assetId}/upload-status; POST /v1/assets/{assetId}/complete |
| Revisions | GET /v1/images/{imageId}/annotations |
| Submission | POST /v1/projects/{projectId}/submissions; POST /v1/submissions/{submissionId}/upload-urls; GET /v1/submissions/{submissionId}/upload-status; POST /v1/submissions/{submissionId}/complete; GET /v1/submissions/{submissionId}; POST /v1/submissions/{submissionId}/review |
| Dataset | GET and POST /v1/projects/{projectId}/datasets; GET /v1/datasets/{datasetId}/versions/{version}; POST /v1/datasets/{datasetId}/validate |

OIDC discovery/authorization/token endpoints belong to configured IdP, not invented /login password API. HTTPS origin/hostname validation, system trust, explicit approved storage hosts, no bearer to presigned storage, no cross-host redirects with secrets. OS keychain refresh token, access token memory, logout/revocation per provider. API capability, context version, stable correlation ID, idempotency key and CAS where applicable. Avoid storing credentials/URLs/raw content in logs.
HTTP error action: 401 reauth; 403 forbidden/refresh rights; 404 scoped missing; 409 conflict UI; 413 size limit; 422 per-field semantic/policy failure; 429 Retry-After; transient 5xx/network bounded backoff+jitter. Do not retry terminal validation/auth conflicts blindly. TLS failure blocks connection, no bypass. Resume download only after verified immutable identity/range/prefix; upload reconcile server part status and verify actual checksums; no treating S3 ETag as SHA-256.

## 10. Outgoing package, validation and transfer
Two distinct types: DATASET_EXPORT v2 (many images, local/mock dataset or authorized snapshot) and ANNOTATION_SUBMISSION v2 (exactly one image revision + one annotation revision). Batch GUI = collection of per-image submissions with separate result. Legacy MOCK batch receipt not used as LIVE v2 package. User selects exact revisions, sees raw disposition and byte estimate, validates, freezes, confirms explicit send.
Package according to v1.6 and v2: manifest.json, annotation.json, instances.coco.json, metadata.json, qc-report.json, checksums.sha256, canonical/augmented bytes when EMBEDDED; exact REMOTE_AUTHORIZED reference if already available and rights confirmed. Provenance via typed metadata/provenancePath; no arbitrary URLs; original upload separate registration. Hash manifest exact bytes, validate all payload hashes, sizes, paths, schema, geometry raster equality and references. Do not change schema field semantics. Reject path traversal/symlink/zip bomb/duplicate keys/invalid dimensions. COCO bbox/area/RLE based on authoritative geometry; no topology loss. AI provenance: engine/version/weights hash, prompt/prediction ID, score semantics and human edits.
Metadata includes context/scope, source mapping+origin/raw disposition/verification, canonical ref, taxonomy/profile version+hash, transforms/seed, image+annotation revision, QC, group/split, lineage. Immutable outgoing manifest digest and idempotency key persisted before network. Freeze not overwrite; changed draft = new revision/new operation explicitly. Same key+digest returns same receipt; differing digest 409. Before resuming query upload/status; on ambiguous complete reconcile known submissionId, do not silently mint new one. Technical receipt only after server validates bytes and logical commit; object publish/DB reconciliation server responsibility. Local audit stores safe code/time/actor/IDs, no tokens or raw paths.

## 11. MOCK Server simulator and smoke data
First qualify full client against deterministic in-process adapter without server setup; optional separate HTTP fixture for network contract tests later. Mock authority durable and separately scoped from local editor. Synthetic users annotator/reviewer, at least two distinct project contexts and roles, task/lease fixture, server catalog with PNG/JPEG and valid short video with known PTS, local image/video fixtures, taxonomy/profile and raw-policy cases. Fixtures generated or licensed with provenance, seeded deterministic; no private production photos in CI.
Mock fault injection (test/diagnostic only, visibly labelled): offline, expired auth/URL/lease, 403, stale context, checksum mismatch, interrupted transfer, duplicate complete, simulated rejection/changes requested, disk full, commit-unknown. Mock does not fake geometry, segmentation, FFmpeg, QC, COCO or archive creation; actual AI runs required for model-specific gates. Mock receipts and reviewer status never LIVE. Demo switches isolated from LIVE adapter. Reset explicitly confirms scope and does not delete unrelated workspace.
Smoke target: 4 origin flows, one review-rework cycle, one restart during download/upload, group split + TRAIN-only augmentation, export and backup/restore, negative rights/isolation tests. Deterministic synthetic images do not establish model accuracy.

## 12. Security, reliability, deployment
Per-tenant/project/user cache partition and role enforcement; local cache encryption/OS protection, retention and backup policies require D4 agreement. No claims of encrypted workspace until implemented. Unauthorized source should not appear in catalog or cache; server authZ at each operation. No persistent S3 credentials; model download explicit with approved manifest/license/hash. Resource quotas for file size, decoded pixels, duration, frames, memory/disk and concurrent jobs; reject safely and display limits. No UI freeze during heavy tasks, preserve earlier committed data on errors. Audit metadata redacted; no telemetry by default. SBOM/license review of Qt/PyTorch/SAM/FFmpeg/weights before redistribution.
Target Windows x64, macOS arm64, Linux x64; exact supported OS versions/SLA under D3. Source-based pilot not signed installer. Native DMG/MSI/Linux package must ship compatible runtime/required tools per platform; no mandatory system Python or Docker for declared installer. Offscreen Qt tests not physical display UAT. Performance gate v1.6 §18 with exact hardware/workload, cold/warm latency, peak RAM, sample sizes. Proposed UX targets measured separately: responsive navigation, progress and cancel; numeric SLA not approved until D3. Baseline no unsupported speed claims.

## 13. Acceptance matrix (30 client gates, all PLANNED / not PASS by document)
Each CUA gate maps to existing v1.6 acceptance where relevant; full AC-01–76 remain mandatory.
| Gate | Scenario / pass evidence | Trace |
|---|---|---|
| CUA-01 | Cancel entry leaves workspace closed; explicit MOCK entry no network | AC-59 |
| CUA-02 | Valid LIVE PKCE; invalid callback/expired session rejected | AC-59/60/74 |
| CUA-03 | Two project/user scopes cannot read or submit each other's content | AC-59/64 |
| CUA-04 | Effective capability blocks forbidden task/action, server rejects forged call | AC-64 |
| CUA-05 | Catalog pagination/filter and stable selected source version; no stale response after switch | AC-54/55/65 |
| CUA-06 | Claim/renew/release CAS; expiry blocks send and retains draft | AC-65 |
| CUA-07 | SERVER_IMAGE end-to-end, exact SHA and no raw reupload | AC-54 |
| CUA-08 | SERVER_VIDEO end-to-end, verified PTS/lineage and no raw reupload | AC-55 |
| CUA-09 | LOCAL_IMAGE end-to-end, source registration policy | AC-56 |
| CUA-10 | LOCAL_VIDEO end-to-end, resume registration and lineage | AC-57 |
| CUA-11 | Batch partial failure preserves successful items; wrong SHA quarantine | AC-61 |
| CUA-12 | REQUIRED/OPTIONAL/DERIVED_ONLY + unknown policy; no prohibited raw upload | AC-58 |
| CUA-13 | Video preview, stream/frame selection, extraction, reject invalid PTS | v1.6 §8/AC-55/76 |
| CUA-14 | Prepare preview/commit SHA, immutable source, profile/version | AC-76 |
| CUA-15 | Editor geometry, undo/redo, save/restart, AI actual run + provenance | AC-75/76 |
| CUA-16 | QC blocks invalid geometry/taxonomy/hash; authorized warning override audited | AC-64/76 |
| CUA-17 | Dirty draft save/discard/cancel on navigation/logout; no silent loss | AC-60 |
| CUA-18 | Per-image package v2 checks schema/semantic/COCO/metadata and exact selected revision | AC-68/76 |
| CUA-19 | Batch selected items, excludes unrelated/drafts, per-item receipt | AC-68 |
| CUA-20 | Durable queue restart during transfer, same ID/digest, verified resume | AC-61/62 |
| CUA-21 | Duplicate complete + conflict + ambiguous commit recovery | AC-63/73 |
| CUA-22 | 401/403/409/413/422/429/5xx, expired URL, network drop | AC-60/62/64/65 |
| CUA-23 | Context/taxonomy change diff/rebase, no silent relabel | AC-65 |
| CUA-24 | ACCEPTED distinct from APPROVED; reviewer returns exact revision; new draft | AC-69 |
| CUA-25 | Group split before training augmentation, VAL/TEST blocked | AC-70/71 |
| CUA-26 | Annotation-only update reuses authorized canonical; no cross-version binding | AC-66 |
| CUA-27 | Dataset version immutable and worker handoff; local adoption explicit | AC-67/71/72 |
| CUA-28 | Backup/restore, disk full/crash recovery and redacted diagnostics | AC-73/74 |
| CUA-29 | Native Mac/Windows/Linux declared platform visual workflow, resize/DPI/keyboard and worker responsiveness | v1.6 §17–20 |
| CUA-30 | Prior editor regression, Exact-SHA CI, install/launch, offline MOCK, mode truthfulness | AC-59/74, v1.6 §20 |

Evidence per gate: commit SHA, workflow/job ID, actual mode/runtime/OS, fixture hash, steps/results, logs/screenshots, package/receipt hashes where relevant, negative assertion and reviewer/date. Status PLANNED → IMPLEMENTED → RUNTIME_PASS → ACCEPTED (separate independent UAT), FAILED/BLOCKED/NOT_QUALIFIED explicit. Skipped tests do not count PASS. Model actual CPU tests and physical desktop qualification separate. No fabricated percentages, no release if mandatory gates fail or are unverified.

## 14. Implementation roadmap (after specification)
| Increment | Deliverable | Admission |
|---|---|---|
| CLIENT-R1A-RQ | Existing opt-in Mock shell audit and exact-SHA CI; fix regressions | green relevant CI, real GUI smoke; no LIVE |
| CLIENT-R1B.1 | Session/context ports, mock identities and isolated projects, login/project UX | CUA-01/03/04 scoped mock |
| CLIENT-R1B.2 | Durable task/catalog fixtures, search/filter/pagination, selection, lease | CUA-05/06 mock |
| CLIENT-R1B.3 | Source mapping, verified download manager, four intake paths, local batch import | CUA-07–13 mock, actual FFmpeg |
| CLIENT-R1B.4 | Native shell/workspace pages, existing PRE/annotation/augmentation integration | CUA-14/15/17 + prior AC coverage |
| CLIENT-R1C.1 | QC workspace and exact revision package v2 preview/validation | CUA-16/18/19 |
| CLIENT-R1C.2 | Durable immutable outbox, progress/retry/cancel/reconcile | CUA-20–23 mock, fault tests |
| CLIENT-R1C.3 | Mock reviewer feedback/rework, group split, dataset and export | CUA-24–27 mock |
| CLIENT-R1C-RQ | Whole offline MOCK pilot + LOCAL semantics, separate mode workspace, actual UI/backup | all applicable CUA, no false LIVE; four paths |
| CLIENT-R2A | Formal OpenAPI/security/IdP/schema review with actual Data Server owner | D5 resolved, contract parity, negative fixtures |
| CLIENT-R2B | LIVE OIDC/keychain/session/context/task/catalog | CUA-02–06/22/23 actual server |
| CLIENT-R3A | Verified storage/download and registration/resume | CUA-07–13 actual server/storage |
| CLIENT-R3B | LIVE per-image package transfer, receipt, independent review and dataset | CUA-18–27 actual server/storage |
| CLIENT-R4 | Physical platform qualification, installers/SBOM, full AC and CUA closure | Exact-SHA + independent UAT, release gate |

P0 retains full PRE, geometry, SAM Tiny/Small, video, 13 operations and other v1.6 requirements; no hidden cut to make shell look complete. Experimental models independently gated, not substitutes for mandatory models. R1C pilot does not certify LIVE/full P0. Parallel work only with scoped branches and integration regression, no force push/merge without review. Next execution package CLIENT-R1A-RQ / R1B.1–R1B.3, after spec review.

## 15. Definition of Done and release decision
- MOCK PILOT: native login/project/catalog/workspace/QC/outgoing/history flow, actual artifacts, all four mock paths, negative/restart/review tests, physical pilot qualification. No server claim.
- LOCAL PILOT: autonomous local project/authority and export with no network; no fake MOCK serialization.
- LIVE INTEGRATION: actual IdP + API + RustFS, four paths and real receipts/review, rights and isolation, immutable split/dataset, recovery; no substitution with mock.
- FULL P0: all mandatory v1.6 AC and v1.7 CUA requirements on supported platforms, exact SHA proof, agreed NFR, independent user acceptance, security/licensing/SBOM, installer and runbook. Any mandatory open/failure means HOLD.
- Implementation status report must list per-screen/contract/test evidence and remaining blockers. Separate code authoring vs executed test vs acceptance; CI green on different SHA is not admission.

## 16. Decisions register
Confirmed by owner 13.12.2026: three-component architecture; current scope Annotation Studio native Python/PySide6 with OpenCV/SAM/FFmpeg, complete Desktop Client including login, incoming catalog, outgoing and later server integration; specification first, implementation subsequently.
Engineering proposals: CUI inventory, sidebar+header, mock-first order, scope isolation, Python 3.12 target, keychain/OIDC choice inherited v1.6, exact acceptance evidence, opt-in pilot workspace. Owner may adjust UX without weakening contract.
Open: D2 exact augmentation policies; D3 hardware/OS/SLA/limits/installer targets; D4 data privacy/retention/raw/review permissions; D5 actual server repository, HTTPS API, issuer/client ID/redirect registration, OpenAPI/metadata/schema compatibility, consumers; D6 dataset group strategy/split minimums. Do not invent credentials, endpoints or SLA. LIVE blocked until relevant agreements and actual infrastructure.
This document adds requirements only. Existing R1A code, current CI and v1.6 implementation remain subject to actual verification.

## 17. Нормативное дополнение v1.7.1 — Project Classification & Taxonomy

[Project Classification & Taxonomy v1.7.1](project-classification-v1.7.1.md) является обязательным уточнением настоящего ТЗ. Добавляет CUI-18 Classifier Manager (P0), 13 обязательных TAX gates и 2 optional CLS gates; итоговый реестр 18 маршрутов (17 P0 + Dashboard P1). Предусматривает получение проектного классификатора, immutable version/digest cache, binding к source/canonical и annotation revision, отдельную material/instance classification, typed attributes, COCO mapping, QC и конфликт версий. Classification Model (P1) опциональна и не заменяет ручную классификацию. Приёмка R1B.4/R1C.1/R1C.2 зависит от TAX-R1–R3. Остальные требования v1.6/v1.7 не отменяются. Текущая плоская локальная taxonomy не считается реализацией этих требований.


## Release scope supplement v1.8
See [Desktop exchange scope v1.8](annotation-studio-v1.8.md): CUI-16 and autonomous dataset export are deferred from the Desktop Exchange MVP. Other invariants remain; full historical P0 and Exchange MVP acceptance are distinct.
