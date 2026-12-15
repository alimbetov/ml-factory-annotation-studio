# ML Factory Data Server — Техническое задание v1.0 Revised

Дата: 2026-12-14. Пакет MLF-DS-GAZ-DESIGN-R0. Статус: DESIGN BASELINE R0.1 / IMPLEMENTATION OPEN. Ревизия согласованности: 2026-12-15.
Исходная ревизия Annotation Studio: df9c72efdfc13ba8949b2ee20e3be2d073d438bf.
Владелец выбрал: новый сервер с выборочным использованием двух Java-доноров, Vaadin Flow вместо React + TypeScript (решение владельца 2026-12-15), без Keycloak и OAuth2 Resource Server на первом этапе. Остальные параметры этого ТЗ — проектные решения для согласования R0-FINAL, не свидетельство выполненной реализации.

## 1. Назначение и границы

Цель: независимая серверная authority для управления подготовкой материала, от исходного фото/видео до неизменяемого проверенного набора обучения. Desktop остаётся универсальным клиентом подготовки/аннотирования; Web управляет проектами, назначениями, приёмкой и датасетами. Сервер не запускает SAM на каждый пользовательский клик. ML Training Factory отдельный P1, без исполнения произвольного кода из Desktop.

Репозиторий реализации: предлагаемый alimbetov/ml-factory-data-server (backend/ с Vaadin UI + contracts/ + deployment/ + docs/). На момент аудита он недоступен через GitHub API; настоящий комплект хранится в main Annotation Studio как межпроектный baseline. Старые репозитории не модифицируются.

Нормативные ссылки:
- [Согласование Desktop](annotation-studio-v1.8-data-server-alignment.md).
- [Инвентарь API и контракт проектирования](../contracts/data-server-v1.0-api-design.md).
- [Логическая модель и lifecycle](data-server-v1.0-domain-model.md).
- [Матрица доноров](../reviews/data-server-v1.0-legacy-reuse.md).
- [FAS/GAZ и этапы приёмки](data-server-v1.0-acceptance.md).
- [Сквозная матрица API, permissions и acceptance](../contracts/data-server-v1.0-traceability.json), [отчёт ревизии R0.1](../reviews/data-server-v1.0-consistency-r0.1.md).
- [Desktop v1.8](annotation-studio-v1.8.md), [LIVE exchange v1.6](../contracts/live-exchange-contract-v1.6.md), [package semantics v2](../contracts/package-semantic-contract-v2.md), [SARA admission](../contracts/live-sara-admission-proposal.md), [Assisted Seal](../reviews/final-assisted-seal.md).

Приоритет: для будущего Data Server v1.0 и согласования Desktop LIVE обязательный OIDC заменяется явной built-in session auth. Все прочие инварианты v1.6/v1.8 и пакетов 1.0.0/2.0.0 действуют, если здесь явно не уточнены. Исторические OIDC/PKCE документы и тесты остаются доказательством прежнего эксперимента, но не требованием v1.0. Никакой автоматический fallback OIDC → пароль. Не изменять утверждённый Desktop runtime, модель SAM, SARA-only или исходный красный Quality Gate.

## 2. Этапность MVP

- P0-A (Base Exchange): IAM, projects/members, taxonomy/profile, source registry, tasks/lease, canonical identity, upload/validation/receipt, независимый review/rework, Vaadin administrative/reviewer workflow, actual four-origin E2E. Временный bounded transport: не более 512 MiB на файл и пакет, до 32 файлов, JSON не более 4 MiB для текущего package reader; только negotiated smaller caps. Фото/видео сверх negotiated limit явно отклонять до staging, без скрытой потери. Multipart/Range отдельный P0-B до заявления поддержки больших видео.
- P0-B (Dataset & SARA): server group assignment, source-aware augmentation admission, immutable dataset version, independent consumer, multipart/resume for large video, quarantine/revocation. P0-A не разрешает отправку SARA/создание готового training dataset без этих gates. Полный Data Server MVP требует P0-A и P0-B; возможен ограниченный base-exchange pilot после P0-A, без production claim.
- P1: training jobs, adapters, artifact registry, monitoring обучения, optional OIDC/MFA. Не расширять Desktop во время текущей квалификации; изменения интеграции отдельным согласованным инкрементом.

## 3. Архитектура и стек

Java 21, поддерживаемая и совместимая версия Spring Boot (пин в R0-FINAL), Spring MVC, Spring Security Core/Web, Jakarta Validation, JPA/Hibernate, PostgreSQL, Liquibase, MapStruct по необходимости, Actuator/Micrometer, MinIO Java SDK либо другой проверенный S3-compatible adapter к RustFS. Точные версии и базовая проверка совместимости/лицензий обязательны до R1; SBOM и vulnerability gate обязательны для каждого релизного кандидата; не копировать устаревшие версии доноров. Modular Monolith с явными domain/application/infrastructure/web границами, без циклических межмодульных зависимостей (ArchUnit). REST Controllers только DTO/validation/authz delegation; транзакции в application services; entity не сериализуется в API.

Vaadin Flow, Java server-side Views, AppLayout, Grid, Binder, Upload, Spring Security, Maven Vaadin BOM/plugin, Playwright actual browser tests. Java application services используются напрямую из Views и REST Controllers, без отдельного React frontend и внутреннего HTTP loopback. Web и REST через один HTTPS origin (Nginx), PostgreSQL во внутренней сети. RustFS signed URL только по заранее разрешённому HTTPS origin, без forwarding bearer/cookie. В MVP нет React/Hilla frontend, Keycloak, OAuth2 Resource Server, JWT signer, Redis, Kafka, Eureka, Kubernetes. Docker Compose: app (Vaadin + REST), postgres, rustfs, bounded validator, HTTPS reverse proxy при необходимости. Framework-managed frontend build tooling необходим для Vaadin, но отдельного Node runtime нет. Версии и лицензии — DF-06.

Java authority проверяет schema/identity/authorization/state и хранение; сложное COCO/RLE, FFmpeg/PTS и SARA replay квалифицируются независимым Python consumer (pycocotools-compatible) с версией/хешем, sandbox/ограничением CPU, памяти, диска, времени, без сети и credentials. Предпочтение изолированному процессу или worker внутри deployment, не публичному API и не копированию доверия к Desktop. Java не считает успешный exit code достаточным: проверяет связанный input digest, structured report, version и статус. Техническая ошибка/timeout блокирует публикацию. Выбор точного механизма изоляции R0-FINAL.

## 4. Функциональные требования

| ID | Модуль | Требование |
|---|---|---|
| DS-F01 | IAM | Admin provisioning, tenant/project membership, статические шаблоны ролей/permissions, session lifecycle, запрет self-registration |
| DS-F02 | Project | Создание, настройка, закрытие без удаления истории; versioned context |
| DS-F03 | Taxonomy | Стабильные categoryId/cocoId, instance/material classes, typed attributes, version publish/diff; без silent relabel |
| DS-F04 | Profiles | Immutable preparation, video, SARA, QC, raw/offline/group/split policies; версии и SHA |
| DS-F05 | Source | Четыре origin, verified bytes / client-declared reference, rights, group, неизменяемые версии |
| DS-F06 | Task | Assignment, authorised intake, claim/renew/release CAS, expiry, rework |
| DS-F07 | Storage | Scoped signed grants, stage/verify/publish, bounded streaming, quarantine/cleanup, multipart P0-B |
| DS-F08 | Canonical | Серверное резервирование image/version/annotation revision, проверка parent, dimensions, profile, frame lineage |
| DS-F09 | Submission | Per-image immutable byte snapshot, reserve/upload/status/complete, stable idempotency, durable receipt |
| DS-F10 | Validation | Независимые SHA/COCO/geometry/taxonomy/QC/PTS/rights проверки, отрицательные сценарии |
| DS-F11 | Review | Независимый Reviewer, approve/change/reject, reason, exact receipt/revision, rework/new draft |
| DS-F12 | SARA | Source-backed fixed W×H, replay, complete object preservation, human coverage, TRAIN-only, P0-B |
| DS-F13 | Dataset | Versioned approved snapshot, group split, leakage checks, READY/quarantine, P0-B |
| DS-F14 | Audit | Actor, scope, action, correlation, exact object/version, result, server timestamp; append-only |
| DS-F15 | Web | Admin/manager/reviewer/ML engineer Vaadin UI с effective permissions и actual application services |
| DS-F16 | Training | P1: whitelist adapter + immutable dataset/version/digest + job + metrics/artifact |

## 5. IAM / Security

Built-in IAM. Spring Security AuthenticationManager + DaoAuthenticationProvider/UserDetailsService + PasswordEncoder BCrypt (cost измерить на целевом сервере; ограничение BCrypt 72 UTF-8 байта, без тихой обрезки; policy и rate limit). Пароли никогда не логировать; никаких встроенных/default паролей. Первый Admin через одноразовую защищённую bootstrap процедуру, не публичный register. Reset пароля через admin-authorised workflow с forced change и отзывом сессий. Уникальный нормализованный login и tenant membership; tenantCode обязателен для входа; Desktop может сохранять несекретный код последнего tenant, Web вводит его явно. Не выдавать список membership до проверки credentials. PLATFORM_ADMIN использует выделенный служебный tenant без доступа к материалам по умолчанию. Сессия привязана к user/tenant/clientType/serverInstanceId, project — проверяется на каждом запросе.

Opaque Session Token: 32 случайных байта SecureRandom, base64url без padding; хранить только lowercase SHA-256 токена, уникальный индекс, server timestamps issued/lastSeen/idleExpires/absoluteExpires/revokedAt. Не возвращать токен в истории сессий. Проверка active user/tenant/session и актуальных effective permissions при каждом запросе; revoke/password change/block немедленно после commit для новых запросов; повторная проверка в транзакции на критическом complete/review/claim. Idle 30 мин, absolute 12 ч (предлагаемые конфигурируемые defaults), без refresh token в v1.0. Re-login сохраняет outbox и требует проверки scope. При logout без сети очистить локальный credential, не утверждать remote revoke; revoke через повторный вход или администратор. Session list содержит только безопасный id, clientType, времена, revoke status. Rate limit по login/IP + общие лимиты, одинаковая ошибка для неверного пароля/неизвестного пользователя, аудит попыток без секретов.

Desktop: отдельный unauthenticated HTTPS JSON login transport только на заранее настроенный origin; после login Bearer, пароль не сохраняется, token memory by default; OS Keychain opt-in только после native qualification, без plaintext fallback. Нет cookie, нет автоматической передачи токена storage/redirect. Web: native Vaadin Flow login + Spring Security HttpSession, Secure HttpOnly SameSite cookie, session fixation protection, framework CSRF и стандартная защита unsafe servlet endpoints. Серверная сессия связана с WEB записью iam_session через внутренний случайный credential (только hash в БД). Browser не получает Bearer. Две отдельные SecurityFilterChain: Desktop REST adapter strictly Bearer, UI stateful Vaadin; additional consumer REST adapters require explicit authentication and route policy; cookie не авторизует REST, bearer не авторизует Vaadin. Никакого global csrf.disable(). CORS закрыт по умолчанию, TLS hostname/system trust, no downgrade. Auth secrets из protected env/secret mount, не в Git. OIDC сохранён как будущий adapter, не обязателен.

Роли: PLATFORM_ADMIN (создание tenant и назначение первоначального TENANT_ADMIN, без неявного доступа к материалам), TENANT_ADMIN (users/members/roles), PROJECT_MANAGER (project/taxonomy/profile/source/task/group/dataset), ANNOTATOR (assigned source, claim, local registration if granted, submit), REVIEWER (authorised queue/decision), ML_ENGINEER (read approved/snapshot, create/validate when granted, training P1). Роль — набор атомарных permissions, scoped membership; администратор не автоматически reviewer. Effective permissions = active user/session + tenant membership + project role/permission + resource scope + lifecycle predicate. Author cannot review own revision даже при совмещении ролей; overrides только отдельной утверждённой policy, отсутствуют в v1.0. Audit/security events append-only; UI visibility не заменяет authorization.

## 6. Взаимодействие Desktop / Web / Server

1. Desktop login → session → projects → exact context/taxonomy/profile.
2. Claim assigned task; local origins получают authorised intake task. SERVER_IMAGE/VIDEO: source metadata + signed GET, проверка bytes. LOCAL_IMAGE/VIDEO: raw policy, staging + register/complete/receipt; REQUIRED требует bytes, OPTIONAL требует явного выбора, DERIVED_ONLY запрещает raw upload и помечает CLIENT_DECLARED_REFERENCE; не подменять отсутствие raw verified status.
3. Desktop preparation (video FFmpeg original PTS) → manual/SAM proposal → explicit human accept to DRAFT → correction → explicit local approval/QC; Assisted Only не меняется.
4. Reserve canonical server identity с task/lease, source version/hash, pinned context, dimensions, profile, lineage, annotation expected revision. ID/hash клиента не authority.
5. Freeze per-image package; reserve submission, signed PUT, status, complete, verify exact final receipt. Batch = множество независимых операций. Технический ACCEPTED ≠ APPROVED. Web Reviewer проверяет original/canonical/overlay/attributes/QC, решение привязано к exact receipt/revision. CHANGES_REQUESTED создаёт новую разрешённую ревизию, старые байты неизменяемы.
6. P0-B: group split server-owned, approved parent + TRAIN required для SARA, exact source replay + coverage; dataset snapshot approved exact versions. READY только после independent validation, no split leakage, no missing rights/lineage. P1: Training Worker получает immutable manifest и scoped read grants, model adapter/config/seed и возвращает metrics/artifacts.

## 7. Vaadin business page inventory

| ID | Страница | Роль / действие | Этап |
|---|---|---|---|
| WEB-01 | Login | user sign-in / errors | A |
| WEB-02 | Account / Password | user change / logout | A |
| WEB-03 | Sessions | user revoke own / admin revoke permitted | A |
| WEB-04 | Dashboard | scoped counters, no invented completeness | A |
| WEB-05 | Tenants / Users | admin provision, block/reset | A |
| WEB-06 | Roles / Permissions | fixed templates, scoped admin/manager assignment, effective preview | A |
| WEB-07 | Projects list/detail | tenant admin create; assigned manager configure/archive | A |
| WEB-08 | Project members | manager permitted membership changes | A |
| WEB-09 | Taxonomy editor/version history | manager draft/publish/diff | A |
| WEB-10 | Profiles / policies | manager versioned draft/publish | A |
| WEB-11 | Source catalog/detail | manager/annotator scoped read/upload | A |
| WEB-12 | Task queue/detail | manager create/assign, status/lease | A |
| WEB-13 | Submission inbox/detail | scoped history, receipt/validation | A |
| WEB-14 | Review queue | reviewer scoped pending | A |
| WEB-15 | Review workspace | original/canonical, mask/polygon overlay, metadata/QC, approve/rework/reject | A |
| WEB-16 | Audit log | scoped authorised read/filter | A |
| WEB-17 | Group / Split management | manager assignment/impact preview | B |
| WEB-18 | Dataset registry/version | engineer/manager create/validate/export | B |
| WEB-19 | SARA admission / quarantine | reviewer/manager inspect provenance | B |
| WEB-20 | Training / Model Registry | engineer jobs/artifacts | P1 |

No full Web polygon editor in v1.0; Viewer must preserve output coordinates/aspect ratio, actual masks/holes/components. Vaadin Binder forms backed by application services, error/loading/empty/conflict states, responsive admin layout, accessible keyboard controls. Never infer permissions from role label only. Desktop OpenAPI generation and actual Vaadin browser/Java application-service qualification required.

## 8. NFR / deployment

One configured root HTTPS origin for REST; storage origins explicitly negotiated and independently allowlisted. Dev compose uses isolated credentials; production TLS, secret injection, private DB/storage control ports, least privilege storage grants and separate stage/published zones. No hardcoded endpoint/bucket IDs. Streaming bounded by configured quotas/concurrency/timeouts; never load multi-GB video into Java heap. P0-A caps above; P0-B multipart limits defined/tested before enablement. Proposed benchmark target for metadata reads p95 <= 200 ms under declared reference workload (excluding binary transfer and independent validation; hardware, concurrency, data sizes and percentile method recorded; not measured). Expensive validations asynchronous with bounded worker/queue; P0-A legacy DTO bridge must not falsely return ACCEPTED before commit; new status negotiation required.

DB migrations forward reproducible on empty and upgrade DB; backup/restore includes PostgreSQL and exact RustFS references/version consistency, restore verification, no secrets/media in Git. Health/readiness, correlation ID, queue age, failure rate, orphan count, latency, storage capacity and audit. Logs redact secrets/signed URL/raw paths and personal identifiers as policy. Retention and rights, quotas, audit TTL, deletion/quarantine and backup RPO/RTO agreed before real production data. No claim of regulatory compliance; medical/sensitive data requires separate rights/privacy review before pilot.

## 9. Deliverables and acceptance

R0 design artifacts are the linked specification, API/domain/desktop/reuse/acceptance documents and traceability registry; consistency audit R0.1 records the current design checks. R0-FINAL requires review of proposed choices (session defaults, roles, caps, profile formats, DTO versioning, storage/validator runtime, dependency versions, group policy, retention), formal OpenAPI + metadata schema + DDL + fixtures and cross-consumer parity. No code generation before wire freeze. Existing OpenAPI v0.1.0-draft and JSON schemas not changed by this specification. R1 implementation only after R0-FINAL decision. All LIVE gates remain HOLD; no claims of server execution from mocks. Acceptance matrix defines actual evidence. Desktop standalone UAT/pilot remains independent and may proceed without server under LOCAL/MOCK labels.

## 10. R0.1 — согласованные правила качества и ограничения

### 10.1. Бизнес-инварианты (обязательные, идентификаторы стабильны)

| ID | Правило |
|---|---|
| INV-01 | Каждый доступ scoped по actor, tenant, project и ресурсу; запрос по ID не является полномочием. |
| INV-02 | Сервер владеет source/canonical/annotation ID, version, task lease, review, split и eligibility; клиентские UUID/hash/roles не authority. |
| INV-03 | Accepted bytes и receipt immutable; workflow/review/eligibility отдельно, любое редактирование — новая ревизия. |
| INV-04 | Один активный lease generation на task; renewal того же lease не инвалидирует reservation; reassignment/release/expiry инвалидирует право нового commit. |
| INV-05 | Same key + same immutable intent = same operation/result; same key + different intent = conflict; ambiguous response не является rollback. |
| INV-06 | ACCEPTED не равно APPROVED; author не reviewer; REVOKED approval сохраняет историю и снимает eligibility. |
| INV-07 | Фактические SHA-256, size, media, canonical dimensions и geometry проверяются независимо; незавершённый validator не PASS. |
| INV-08 | Только SARA, оригинал + fixed dimensions + preservation + human coverage; approved parent и TRAIN; никакого VAL/TEST augmentation. |
| INV-09 | Group lineage транзитивна, split только server-owned; dataset snapshot immutable, READY требует independent validation. |
| INV-10 | LOCAL/MOCK/LIVE разделены; offline draft не даёт право publish; reauth и context drift не удаляют материал. |
| INV-11 | Bearer Desktop и cookie Web разделены; CSRF, session expiry, revoke, no plaintext credentials; нет automatic OIDC downgrade. |
| INV-12 | Production/standalone/ML/technical qualification разные gates; negative autonomous benchmark не скрывается. |

### 10.2. Граница продукта и действия Web

P0-A включает все 16 групп WEB-01–16, но WEB-06 показывает фиксированные шаблоны ролей и позволяет их назначать через membership, без редактора произвольных permission sets. WEB-07 archive — явное CAS изменение project status через settings; archived project read-only по правам, без новых task/upload/commit. WEB-09/10 edit создаёт новый draft с новым идентификатором версии, publish связывает immutable exact bytes; просмотр diff на клиенте из двух разрешённых версий. WEB-11 source quarantine, WEB-12 cancel, WEB-13 manager inbox отдельно от own history; WEB-03 admin sessions только в своём tenant; WEB-15 отзыв approval доступен уполномоченному reviewer с обязательной причиной и без изменения принятого пакета. P0-B включает WEB-17–19. WEB-20 остаётся P1. Нет нового функционального направления.

Управление tenant membership только PLATFORM_ADMIN при первоначальном назначении tenant admin либо TENANT_ADMIN в собственном tenant в пределах делегируемых ролей; нельзя назначать PLATFORM_ADMIN, создавать произвольные права, изменять собственные полномочия или лишать последнего активного tenant admin без безопасного replacement. PROJECT_MANAGER назначает только допустимые project roles внутри текущего проекта и существующей tenant membership, без самоэскалации. Отзыв membership закрывает доступ и lease; для multi-tenant user блокировка tenant membership не равна глобальному user block. Глобальный user block/reset credentials — PLATFORM_ADMIN или ограниченная админ-политика для аккаунта, принадлежащего ровно одному tenant; прочие случаи блокируются или направляются platform admin. Встроенный bootstrap — единственный способ создания первого PLATFORM_ADMIN; в P0 нет API назначения этой роли.

### 10.3. Версионирование, операционные параметры и критерии

Выбран проектный контракт: /v1 + обязательный X-MLF-Contract-Version: 1.0 для будущего LIVE. Исторический fixture API не deployed; сохраняется отдельным baseline, не обещается совместимость старого клиента без обновления. Строгое согласование DTO до включения LIVE. Подробности в API-design. Не создавать второй источник истины по enum/permission: traceability registry — проектный инвентарь, formal OpenAPI и миграции должны быть сгенерированы/сверены после R0-FINAL.

Предлагаемые измеримые defaults для R0-FINAL: signed grant 10 min, lease 15 min renewable, reservation 60 min max без автоматического продления, idempotency/receipt lookup минимум 7 days (offline drafts не более 7 days по policy; receipts сохраняются по lifecycle, а ключи не переиспользуются после expiry — tombstone/expired state), stage cleanup grace 24 h после terminal expiry и отсутствия активного worker/ref, max 100 items/page, A cap 512 MiB total, JSON 4 MiB package document; отдельно согласовать API body limit с текущим transport. Не трактовать эти значения как проверенную производительность. Validation queue bounded; complete returns accepted-for-processing status, no final receipt until DB commit. Завершение A требует реально утверждённых 4 origin flows (не только registration), B — SARA и dataset independent proof, включая реальное large-video multipart. No production claim from A.

Performance baseline предложен для проверки: 10 simultaneous authenticated users, 10k source records/project, 1k pending tasks, 100-item page, 1k measured requests after warmup; p95 <=200ms для metadata reads (no upload/validation). Record hardware/storage/DB versions, actual latency/errors/throughput; 0 unexpected errors. RPO/RTO, legal retention, raw rights, validation sandbox runtime, B file sizes and workload remain explicit owner decisions at freeze; default no use of real sensitive data before sign-off.

### 10.4. Effective Permissions Matrix

Candidate role-to-permission matrix (six roles) and resource predicates are defined in the traceability registry `rolePolicy`. Permission is not equivalent to an unconditional endpoint grant. PLATFORM_ADMIN has platform provisioning/account support only; TENANT_ADMIN has tenant membership and project creation/management membership operations, but neither has implicit access to material. PROJECT_MANAGER operates assigned projects, ANNOTATOR assigned tasks, REVIEWER independent decisions, ML_ENGINEER approved datasets. A user without project membership may authenticate and receive an empty projects list; exact context requires active project membership. For cross-role users evaluate all predicates for the requested action, not a global union bypass. Formal Spring authorization implementation and FAS negative tests remain OPEN.

## 11. ML domain scope and task granularity — R0.2 audit

Only MLOps / ML Factory: source ingestion, preparation, annotation, review, dataset quality and future training. No commercial/CRM domain requirements. Keep separate immutable raw, canonical, annotation and dataset versions. No target table count is a requirement; the 53-table candidate is subject to dependency-driven phase review, not arbitrary reduction. SOURCE_IMPORT is a Web manager-owned task subtype to upload one SERVER_IMAGE/VIDEO verified original; task closes with source registration and no annotation. INTAKE is Desktop annotator-owned local source registration followed by one canonical submission. ANNOTATION/SARA task references exactly one source version and accepts at most one canonical image per review cycle; multiple video frames require explicit separately authorized tasks, no silent multi-frame completion. One immutable source may support many tasks/images. API-06/07/08 support Web manager SOURCE_IMPORT only and Desktop annotator other kinds. No additional operation or role. Historical status access remains read-only and subject to current scope.

## 12. Vaadin architecture amendment — owner decision 2026-12-15

[Normative architecture decision](data-server-v1.0-vaadin-architecture.md) and [consumer preservation](data-server-v1.0-consumer-preservation.md) supersede earlier SPA assumptions and any reduction of API scope. 79 platform REST candidates retained; 31 is the Desktop subset (27 A / 4 B). 48 additional candidates require explicit consumer mapping and security design before admission; no removal due to Vaadin. 70 Vaadin actions, 20 page groups, 53-table candidate and Desktop fixture/runtime unchanged. Consumer-specific wire parity and Vaadin service/browser qualification required. Exact versions and runtime security OPEN.

## Annotation Studio consumer baseline R0.3 (2026-12-15)

[Exact consumer lock](../contracts/annotation-studio-consumer-baseline-r0.3.json) and [audit](../reviews/data-server-v1.0-annotation-consumer-r0.3.md) pin actual 27 adapter operations / 42 schemas at f64feb2e0125126e25a52f28391f5597f451ecc2. The 31-operation / 68-schema target has 22 shared operations, 5 existing operations outside subset (retained in 79 platform candidates) and 9 new candidate operations. No silent removal or claim of compatibility. CC-01..16 must be resolved before target LIVE freeze; explicit per-operation consumer disposition, one canonical platform contract + generated channel projection, Java/Jackson/Python paired fixtures and actual wire evidence. Current fixture OpenAPI, Python runtime and package schemas unchanged.

## R0.3-TAX — Project Classifier Management

[Normative classifier candidate](../specs/data-server-v1.0-project-classifier-r0.3.md) and [consumer snapshot schema](../contracts/project-taxonomy-snapshot-1.schema.json) supersede earlier simplified Category/AttributeDefinition/TaxonomyDraft designs. One effective project taxonomy, exact v1 snapshot, MATERIAL/INSTANCE/BOTH, nullable COCO, typed attributes ENUM/BOOL/INT/DECIMAL/TEXT, material rules and guidelines. Existing 79 platform / 31 Desktop operations and 53-table candidate retained. API-03/50/51/52 and WEB-09 use this contract; DS-G05 expanded. Metadata wire classification and actual Java/Python/PostgreSQL/Vaadin qualification OPEN. No Desktop runtime or fixture change.

## Category code consumer decision (R0.3-MAT-CODE)

[Category code contract](data-server-v1.0-category-code-contract.md) defines stable technical `category_code` as the target Studio annotation wire identifier, scoped to the exact project taxonomy; COCO `category_id` remains numeric. Existing v1 taxonomy snapshot, annotation schema, pinned consumer and runtime remain unchanged until explicit versioned migration. MAT must qualify materialCategoryCodes, instance code resolution, typed attributes and independent COCO parity. No new API or table.

## Numeric category code/title amendment

[Category Code Contract](data-server-v1.0-category-code-contract.md) fixes new nine-digit codes (3+3+3), exact parent prefix and required category_title in target Studio v2. Existing v1 code/name and COCO integer IDs remain unchanged. Full v2 and runtime qualification OPEN.


## P1 — Training class mapping

See [Training class mapping reference contract](data-server-v1.0-training-class-mapping.md). Full category codes remain semantic identities; model-specific contiguous indices are sealed with exact dataset/taxonomy/model context. This is P1, not a new P0 server operation or table. Reference and reviewed MOCK smoke only; actual server authority and production model registry OPEN.


## mlH915 — owner-approved identity design (2026-12-15)

Normative decision: [mlH915](mlH915.md). New explicitly negotiated H9_333_V1 classifiers derive positive COCO IDs from the full nine-digit code, and class_rank from ascending full codes in the pinned training scope. H9_2223_V1, H12_3333_V1 and H15_33333_V1 are reserved, not admitted. Earlier assigned-COCO-ID examples and existing runtime rules remain historical only; the new decision supersedes them for new mlH915 profiles. No silent recoding of existing snapshots/packages, no API/schema/runtime change or LIVE admission in this documentation revision. Qualification OPEN.


## Project Work Registry & mlH915 bootstrap R0.5 (2026-12-15)

See [Data Server R0.5 normative supplement](data-server-v1.0-work-registry-r0.5.md): Java 21 / Spring Boot / Vaadin / PostgreSQL / Liquibase, scoped IAM and demo seed, project classifier H9, file/work status projection, independent review and versioned LIVE admission. Existing runtime and r0.4 strict DTOs unchanged. DESIGN CANDIDATE, implementation and migration OPEN.


## R0.6 — ML Data Factory v1.1 workflow baseline (2026-12-15)

[Consolidated R0.6 specification](data-factory-v1.1-r0.6.md) refines work identity/cycles/attempts, independent claim/decision, status projection, mlH915, Java/Vaadin/PostgreSQL and business acceptance. Candidate pending owner/DF-03/DF-04 freeze; historical r0.4 OpenAPI/DDL and desktop runtime unchanged.
