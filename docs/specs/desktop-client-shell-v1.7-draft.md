# Desktop Client Shell — дополнение к ТЗ v1.6 (проект v1.7)
Дата: 13.12.2026. Статус: DRAFT, требования к реализации, не LIVE acceptance.
Нормативные базовые документы: [ТЗ v1.6](annotation-studio-v1.6.md), [LIVE exchange v1.6](../contracts/live-exchange-contract-v1.6.md), package v2. Их ограничения не ослабляются. Native Python/PySide6, общий domain runtime; Training Factory вне Desktop.

## Целевой поток
Launch → выбор LOCAL/MOCK/LIVE → session → project/context → source catalog/task → download/import → preparation/video → annotation → QC → immutable outgoing item → transfer → technical receipt → review → rework or server-approved dataset. Server-owned split precedes publication of training augmentations. No automatic upload after local import.

## Экранный реестр
| ID | Экран | Обязательное поведение |
|---|---|---|
| CLI-01 | Connection / Sign in | Profile name, HTTPS base URL, connection check without secrets, OIDC system browser + PKCE; explicit MOCK demo and LOCAL; logout and session expiry; no password collection in desktop |
| CLI-02 | Projects | Only authorized project list, capabilities, context version, taxonomy/profile, switch guard for dirty drafts |
| CLI-03 | Incoming / Tasks | Assigned tasks and authorized source catalog; cursor pagination, search/filter by kind/status/task; filename, size, media type, SHA, source version, download state; thumbnails authorized separately; claim/renew/release CAS |
| CLI-04 | Intake | Select server images/videos or local files/directory, per-item staging/download/import, verified hashes, errors, local registration raw policy, duplicates and retry |
| CLI-05 | Workspace | Local material list with source→frame→canonical lineage, prepare/video/QC/annotation; reuse editor, no auto submission |
| CLI-06 | QC | Exact image/revision and taxonomy, geometry, mask/COCO equality, profile, source mapping, warnings/overrides; show blocking reasons, not just a status badge |
| CLI-07 | Outgoing | Explicit selection of exact revisions, package preview, size/digest, raw disposition, missing files; freeze v2 one-image submissions; batch UI is collection, not multi-image annotation package |
| CLI-08 | Transfers | Durable queue per-item/part, actual bytes, cancel/retry, expired URL/auth, offline, conflict, commit-unknown reconciliation; immutable bytes/key; never silently resend as new submission |
| CLI-09 | History / Review | Technical receipt distinct from approval; server reviewer decision, reasons and exact revision, return to workspace creates new draft; repeat status fetch on reconnect |
| CLI-10 | Settings | Server profile, mode, user, local cache policy, disk usage, model versions, backup, redacted diagnostics; explicit logout, no cross-context leakage |
| CLI-11 | Dataset / split | Server read-only assignment/version/status; augmentation submit only approved TRAIN; local export distinct from LIVE |
| CLI-12 | Dashboard | Counts derived from real task, workspace, outbox and receipt records; no synthetic success metrics |

## API bindings
Use the existing /v1 inventory; no incompatible endpoint invented by UI. CLI-01/02: GET /session, /projects, /projects/{projectId}/context; OIDC discovery/registration external. CLI-03: /projects/{projectId}/tasks and /assets, /tasks/{taskId}, claim/renew/release. CLI-04: /assets/{assetId}, download-url, source registration, upload-urls/status/complete. CLI-07/08: /projects/{projectId}/submissions, /submissions/{submissionId}/upload-urls, upload-status, complete, GET status. CLI-09: GET submission, review, /images/{imageId}/annotations. CLI-11: /projects/{projectId}/datasets and version/validate. Formal OpenAPI and actual target server/IdP are prerequisites for LIVE.
Catalog filters use only negotiated query contract; no assumption of remote pagination/filter semantics.
Client abstractions: SessionProvider, ProjectContextProvider, SourceGateway, TaskGateway, TransferGateway, SubmissionGateway, ReviewGateway; local adapters and mock adapters separate from LIVE. Never forward bearer to RustFS signed URLs. No hardcoded credentials; refresh token in OS keychain; isolate workspace by server/tenant/project/user/mode. Offline editing conditional on policy, upload requires fresh authorization and lease. No local APPROVED masquerading as server APPROVED.

## State/authority
Task: use server status and lease; stale lease/context requires explicit resolution.
Transfer: DRAFT/STAGED/UPLOADING/COMMITTING/ACCEPTED/REJECTED/CONFLICT plus OFFLINE/AUTH_REQUIRED/RETRYABLE; after ambiguous complete query server by persisted identity, not new key.
Review: separate NOT_SUBMITTED / PENDING_REVIEW / APPROVED / CHANGES_REQUESTED as server-reported view; local Mock receipt MOCK_ACCEPTED is never review.
Local pilot legacy DATASET_EXPORT is batch of approved images marked TRAIN/MOCK; must not be reused as LIVE v2 ANNOTATION_SUBMISSION.

## Implementation increments / admission
R1A: opt-in Native Mock shell, explicit demo entry/project, incoming source fixture and local photo/video intake, reuse existing editor, outgoing preview/counts and persisted legacy Mock receipt history. No LIVE claims, no source/lease mapping yet. No changes to existing workspace by default; separate client workspace. Existing editor launch remains available.
R1B: durable mock server catalog/task/lease and source mapping; search/filter and download/hash failure; local staging, per-item selection and restart recovery; no video fixture claim until tested.
R1C: exact revision QC, per-image package v2, schema/semantic validation, freeze/outbox/retry, simulated independent review/rework, no automatic publish; server-assigned group split in Mock.
R2: agree actual OpenAPI, server URL/IdP, capabilities, raw policy; implement LIVE session/context and authorized source read; transport negative tests; keychain and cache isolation.
R3: verified raw/source registration, multipart/resume, immutable v2 submission, reconciliation, server receipt and reviewer loop; E2E four paths. Server storage/backend is external dependency.
R4: physical Desktop Mac/Windows UAT, offline/restart/power-loss tests, exact SHA CI, installer; preserve prior editor qualification.

## Acceptance inventory (proposed; not PASS)
C01 demo mode never contacts server; LIVE disabled until configured and qualified.
C02 login cancel opens no project; invalid session blocks LIVE operations.
C03 project switch cannot mix data, tokens or revisions.
C04 catalog selection downloads exact version, SHA mismatch quarantines.
C05 local JPEG/PNG and video intake preserve originals and metadata; failed item does not discard others.
C06 editor opens selected local asset; dirty changes guarded on navigation and logout.
C07 preview counts exclude drafts; no submit when no eligible item.
C08 actual v2 single-image packages validate COCO/metadata/QC; batch per-item receipts.
C09 restart retains immutable outbox state and receipt; duplicate same digest returns same receipt.
C10 401/403/409/422/429/5xx, network drop, disk full, expired signed URL and lease; no false success.
C11 technical receipt is not approval; reviewer return creates new revision without deleting old one.
C12 split before training augmentation, no cross-group leakage; server dataset version authoritative.
C13 actual server image/video and local image/video paths; real server + RustFS + IdP, no Mock substitution.
C14 physical macOS and Windows user workflow, navigation, scaling, keyboard, progress/cancel, no GUI freeze.
C15 legacy editor workflow/regression and exact-SHA CI; no release PASS from design alone.

## Open decisions
Actual server repository/deployment/API base URL, OIDC issuer/client registration, raw retention and project policies, offline horizon, role rights, API version and metadata schemas, production data protection and signed installation. Do not invent infrastructure. v1.7 is an additive design proposal, not approved replacement of v1.6.
