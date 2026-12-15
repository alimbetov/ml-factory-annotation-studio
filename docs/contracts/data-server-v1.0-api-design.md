# Data Server v1.0 — API inventory and contract design

Status: DESIGN DRAFT, not a published OpenAPI or deployed endpoint. Source df9c72efdfc13ba8949b2ee20e3be2d073d438bf: [openapi-v1.json](openapi-v1.json), [live_exchange](live-exchange-contract-v1.6.md). Existing baseline 27 operations / 24 paths / 42 schemas; 14 FIXTURE, 13 PROPOSED. 14 GET / 13 POST. All unqualified against actual Data Server. Previous 26-operation narrative predates Submission History. Canonical reservation is the proposed 28th exchange operation (before new auth/admin operations).

## 1. Current operations — exact source inventory

| # | Method | Path | operationId | Baseline | Design reconciliation |
|---:|---|---|---|---|---|
| 1 | GET | `/v1/session` | session | FIXTURE | Preserve identity; bind actual auth |
| 2 | GET | `/v1/projects` | projects | FIXTURE | Scoped membership and cursor |
| 3 | GET | `/v1/projects/{projectId}/context` | context | FIXTURE | Version/profile/QC/offline/capability overlay |
| 4 | GET | `/v1/projects/{projectId}/tasks` | tasks | PROPOSED | Scope + cursor + task policy |
| 5 | GET | `/v1/tasks/{taskId}` | task | PROPOSED | Source versions + lease |
| 6 | POST | `/v1/tasks/{taskId}/claim` | claim | PROPOSED | Lease CAS; owner/server clock |
| 7 | POST | `/v1/tasks/{taskId}/renew` | renew | PROPOSED | Active lease CAS |
| 8 | POST | `/v1/tasks/{taskId}/release` | release | PROPOSED | Release CAS; no self-approval |
| 9 | GET | `/v1/projects/{projectId}/assets` | assets | PROPOSED | Authorised source catalog |
| 10 | POST | `/v1/projects/{projectId}/assets` | registerAsset | FIXTURE | Task/intake + raw policy incl reference-only |
| 11 | GET | `/v1/assets/{assetId}` | asset | FIXTURE | Exact immutable version |
| 12 | POST | `/v1/assets/{assetId}/download-url` | downloadUrl | FIXTURE | Exact source/version grant |
| 13 | POST | `/v1/assets/{assetId}/upload-urls` | assetUploadUrls | FIXTURE | Scoped missing parts/grants |
| 14 | GET | `/v1/assets/{assetId}/upload-status` | assetUploadStatus | FIXTURE | Verified bytes; historical receipt |
| 15 | POST | `/v1/assets/{assetId}/complete` | completeAsset | FIXTURE | Atomic registration receipt |
| 16 | GET | `/v1/images/{imageId}/annotations` | annotations | PROPOSED | Exact authorised history |
| 17 | POST | `/v1/projects/{projectId}/submissions` | reserveSubmission | FIXTURE | Bind task/lease/allocation/digest |
| 18 | GET | `/v1/projects/{projectId}/submissions` | submissionHistory | PROPOSED | Own history; reviewer separate queue |
| 19 | POST | `/v1/submissions/{submissionId}/upload-urls` | submissionUploadUrls | FIXTURE | Scoped frozen file descriptors |
| 20 | GET | `/v1/submissions/{submissionId}/upload-status` | submissionUploadStatus | FIXTURE | Verified progress/status |
| 21 | POST | `/v1/submissions/{submissionId}/complete` | completeSubmission | FIXTURE | Independent validation + logical commit |
| 22 | GET | `/v1/submissions/{submissionId}` | submission | FIXTURE | Exact receipt/status + review separation |
| 23 | POST | `/v1/submissions/{submissionId}/review` | review | PROPOSED | Reviewer CAS + no self review |
| 24 | GET | `/v1/projects/{projectId}/datasets` | datasets | PROPOSED | Scoped registry (B) |
| 25 | POST | `/v1/projects/{projectId}/datasets` | createDataset | PROPOSED | Approved exact snapshot (B) |
| 26 | GET | `/v1/datasets/{datasetId}/versions/{version}` | datasetVersion | PROPOSED | Immutable manifest/status (B) |
| 27 | POST | `/v1/datasets/{datasetId}/validate` | validateDataset | PROPOSED | Independent quality/leakage (B) |

Existing wire schema and generated DTO remain unchanged. Strict additionalProperties:false means even additive fields can break consumer; use proposed explicit X-MLF-Contract-Version: 1.0 on /v1 including login, response echoes same version; reject missing/unsupported version with 406 CONTRACT_VERSION_UNSUPPORTED before strict DTO parsing (public safe error envelope); freeze header/schema behavior at R0-FINAL; no silent response extension. Old routes/operationId retained where compatible. No live server currently. Freeze formal OpenAPI + semantic metadata schema + error/state DTO + examples + actual Java/Jackson/Python Desktop wire parity before implementation. Existing fixture-only v1 must not be advertised as production.

## 2. Proposed additional API inventory

52 proposed operations; 79 total candidate inventory (not frozen final count, no implementation). A = Base Exchange, B = Dataset/SARA/Large Video. P1 training not in this inventory. Historical Web route design retained for action traceability; Vaadin application services implement state transitions, not mandatory browser REST. Tenant/platform administration scope and management query fields require formal DTO review. Static role templates initially; custom role editing not required in A. Profile/taxonomy drafts immutable per revision; new edit creates new draft, publish CAS. Dashboard counters scoped, no aggregate leakage.

| # | Method | Path | Purpose |
|---:|---|---|---|
| 28 | POST | `/v1/auth/login` | Desktop unauthenticated login (A) |
| 29 | GET | `/v1/auth/web/csrf` | Web pre-login and post-login CSRF bootstrap (A) |
| 30 | POST | `/v1/auth/web/login` | Web cookie login with CSRF (A) |
| 31 | POST | `/v1/auth/logout` | Channel-specific revoke, JSON result (A) |
| 32 | POST | `/v1/auth/password/change` | Password change + revoke sessions (A) |
| 33 | GET | `/v1/auth/sessions` | Own sessions safe metadata (A) |
| 34 | DELETE | `/v1/auth/sessions/{sessionId}` | Web revoke own session (A) |
| 35 | POST | `/v1/assets/{assetId}/canonical-reservations` | Authoritative canonical allocation (A) |
| 36 | GET | `/v1/admin/tenants` | Scoped tenants (A) |
| 37 | POST | `/v1/admin/tenants` | Provision tenant (A, platform authority) |
| 38 | GET | `/v1/admin/users` | Scoped user catalog (A) |
| 39 | POST | `/v1/admin/users` | Provision membership/account (A) |
| 40 | POST | `/v1/admin/users/{userId}/status` | Block/reactivate CAS (A) |
| 41 | POST | `/v1/admin/users/{userId}/password-reset` | Admin reset; no password in audit (A) |
| 42 | GET | `/v1/admin/roles` | Role/permission catalog (A) |
| 43 | GET | `/v1/admin/permissions` | Atomic permission catalog (A) |
| 44 | POST | `/v1/projects` | Create project (A) |
| 45 | GET | `/v1/projects/{projectId}` | Project detail (A) |
| 46 | POST | `/v1/projects/{projectId}/settings` | Update versioned settings CAS (A) |
| 47 | GET | `/v1/projects/{projectId}/members` | Member/role list (A) |
| 48 | POST | `/v1/projects/{projectId}/members` | Add/update membership CAS (A) |
| 49 | POST | `/v1/projects/{projectId}/members/{memberId}/revoke` | Revoke membership CAS (A) |
| 50 | GET | `/v1/projects/{projectId}/taxonomies` | Taxonomy versions (A) |
| 51 | POST | `/v1/projects/{projectId}/taxonomies` | Create draft version (A) |
| 52 | POST | `/v1/projects/{projectId}/taxonomies/{version}/publish` | Publish exact draft CAS (A) |
| 53 | GET | `/v1/projects/{projectId}/profiles` | Profile versions (A) |
| 54 | POST | `/v1/projects/{projectId}/profiles` | Create immutable profile draft (A) |
| 55 | POST | `/v1/projects/{projectId}/profiles/{version}/publish` | Publish exact draft CAS (A) |
| 56 | POST | `/v1/projects/{projectId}/tasks` | Create/authorise intake task (A) |
| 57 | POST | `/v1/tasks/{taskId}/assignment` | Assign/reassign CAS (A) |
| 58 | GET | `/v1/projects/{projectId}/review-queue` | Independent reviewer queue (A) |
| 59 | GET | `/v1/submissions/{submissionId}/review-material` | Scoped original/canonical/overlay grants, exact revision (A) |
| 60 | GET | `/v1/projects/{projectId}/audit-events` | Scoped audit page (A) |
| 61 | GET | `/v1/projects/{projectId}/summary` | Dashboard authoritative counts (A) |
| 62 | POST | `/v1/projects/{projectId}/groups/{groupId}/split` | Assign split CAS (B) |
| 63 | GET | `/v1/projects/{projectId}/groups` | Group inventory (B) |
| 64 | POST | `/v1/assets/{assetId}/sara-reservations` | TRAIN parent/source-backed derivative reservation (B) |
| 65 | POST | `/v1/datasets/{datasetId}/versions` | New immutable version request (B) |
| 66 | POST | `/v1/datasets/{datasetId}/versions/{version}/download-url` | Authorised snapshot download (B) |
| 67 | POST | `/v1/datasets/{datasetId}/versions/{version}/quarantine` | Revoke eligibility; retain manifest (B) |
| 68 | POST | `/v1/assets/{assetId}/multipart/start` | Scoped multipart initiation (B; protocol proposal) |
| 69 | POST | `/v1/assets/{assetId}/multipart/complete` | Complete verified parts (B; protocol proposal) |
| 70 | POST | `/v1/assets/{assetId}/multipart/abort` | Abort incomplete parts (B; protocol proposal) |
| 71 | POST | `/v1/admin/tenants/{tenantId}/members` | Tenant membership / assign fixed role templates (A) |
| 72 | POST | `/v1/admin/tenants/{tenantId}/members/{memberId}/revoke` | Revoke tenant membership (A) |
| 73 | GET | `/v1/admin/users/{userId}/sessions` | Scoped safe session inventory (A) |
| 74 | POST | `/v1/admin/users/{userId}/sessions/{sessionId}/revoke` | Scoped session revoke (A) |
| 75 | GET | `/v1/projects/{projectId}/members/{memberId}/effective-permissions` | Effective permission preview (A) |
| 76 | GET | `/v1/projects/{projectId}/submission-inbox` | Manager/reviewer scoped inbox (A) |
| 77 | POST | `/v1/tasks/{taskId}/cancel` | Cancel uncommitted task CAS (A) |
| 78 | POST | `/v1/assets/{assetId}/quarantine` | Source version quarantine/rights block CAS (A) |
| 79 | POST | `/v1/submissions/{submissionId}/review/revoke` | Revoke approval with reason, exact review CAS (A) |

Multipart B extension also negotiates part-number descriptors, signed URLs and verified progress in existing asset upload-urls/status operations. Range only on supported exact source versions; verify prefix/identity, otherwise restart. No multipart support claim until actual qualification. No Web direct annotation write endpoint; Desktop performs editing.

## 3. Authentication contract (proposed DTOs)

POST /v1/auth/login: {login,password,tenantCode}; desktop clientType determined by endpoint, not trusted input. Only configured HTTPS exact path, no bearer required; reject ambient cookie. Success JSON {token,tokenType:"Bearer",sessionId,expiresAt,idleExpiresAt,identity:{serverInstanceId,tenantId,userId},contractVersion}. Dates UTC ISO-8601, no token in URL/logs, Cache-Control:no-store. Invalid account/password/tenant returns generic AUTH_FAILED; explicit tenantCode required, no membership discovery before credentials validated. No password persistence, no business idempotency secret replay; fresh login bounded/rate-limited. Session token random, server-side hashed. GET /v1/session returns the strict negotiated v1.0 shape; existing fixture remains historical only. Desktop logout POST JSON with valid active session revokes it and clears local credential; subsequent revoked/expired credential returns 401 AUTH_REQUIRED, not a successful remote revocation claim. Authenticated requests never derive user/tenant from request body.

Web GET csrf issues CSRF credential before login, POST web/login requires it, returns only safe identity/session metadata and HttpOnly cookie; rotate session and CSRF on login, CSRF checks for unsafe cookie methods. Separate channel policy; reject both bearer+cookie. Password change verifies current password (forced reset flow exception with restricted session), revoke all sessions including current, return reauth requirement; no token retained in localStorage. DELETE own session only Web; desktop only logout/self scope. Admin block/reset revokes all affected sessions. Error code and HTTP 401/403 distinguish auth vs authz without leaking identities.

## 4. Canonical reservation DTO

POST /v1/assets/{assetId}/canonical-reservations (A), Idempotency-Key + If-Match strong task lease ETag. Request: contextVersion, taskId, expectedTaskRevision (assignment/lifecycle revision), leaseId and expectedLeaseRevision at reserve, sourceVersion/sourceSha256, sourceOrigin, clientCanonicalCorrelationId, canonicalSha256/sizeBytes/width/height, preparationProfile id/version/hash, ordered replay lineage, taxonomy id/version/hash, expectedAnnotationRevision (0 for new), optional existing canonical identity for rework, video frame identity with stream index/decoded index/PTS decimal strings/timebase/frame hash/extraction profile. Raw registration receipt or authorised existing source mandatory. Response: reservationId, exact scope and input digest, source version/group, imageId/imageVersion, annotationId/reservedRevision, leaseId/generation and task revision context, expiresAt; reservation is not published image or approval. Same key+intent returns same allocation, changed payload 409; server uniqueness + transactional CAS, never allocate revision by client counter. Expired/uncommitted allocation can be closed, no reuse of published revision. Rework references previous receipt and requires new expected revision; old approved immutable.

## 5. Context / Source / Task / Submission gaps

Context pinned to exact versions and hashes: serverInstanceId, tenantId, userId, projectId, contextVersion/ETag, effective capabilities, taxonomy bytes/descriptor, preparation/video/SARA/QC/raw/offline/cache/group/split policies, supported package/metadata/contract versions, limits, approved storage origins, allowed engine manifests. Current Context DTO lacks most policy fields; new version explicitly negotiated.

Source registration requires authorised intake task/lease, origin, immutable declared size/hash/media, group/rights, rawDisposition. REQUIRED uploaded verified bytes; OPTIONAL explicit UPLOADED or REFERENCE_ONLY; DERIVED_ONLY reference only with client-declared hash/size, not verified. Reference receipt distinct from verified-byte receipt; reference-only SARA blocked without exact replayable raw. Server issues sourceId/version/group and verification state. Legacy AssetReceipt remoteId alone insufficient; no inferred mapping. Server sources not uploaded again.

Task CAS: taskId, source references incl versions, assignment, expected revision, server-issued leaseId (opaque identifier, not auth secret), leaseRevision CAS and separate task assignment revision, expiry server clock, exact policy/context. One winner on concurrent claim, reject expired lease or revoked user at mutation and complete. No client-controlled clock. Review queue independent from own submission history; reviewer authority checked for exact revision, author cannot approve own submission.

ReserveSubmission: task/lease/context + reservationId + exact source/image/annotation versions + operationId + manifestDigest + immutable file descriptors (path,sizeBytes,sha256,contentType). Validate authoritative reservation before staging. Base package current eight-file allowlist (alignment doc); new metadata/provenance typed schema version required. Upload/status/grants bind same scope/operation/remoteId and exact descriptors. Status distinguishes STAGED/VERIFYING/ACCEPTED/REJECTED/CONFLICT/EXPIRED, plus retryable validation condition on VERIFYING; receipt fields include authoritative annotation identity/revision, manifestDigest, verified files, reviewer status distinct, receiptId, actor/time; legacy strict DTO cannot assume new fields. Design choice: mandatory async verification for new contract, complete returns 202 JSON VERIFYING and status polling; no ACCEPTED until logical commit. Existing fixture adapter is not admitted as LIVE; ambiguous timeout always reconcile, no new key. Staging is private, published references immutable. Current receipt shape alone not sufficient.

Review: exact receiptId/annotationId/revision/digest, expected review version/ETag, decision APPROVED/CHANGES_REQUESTED/REJECTED, required reason for non-approval, actor derived server-side. New review revision CAS, same decision idempotent, different stale 409. Review doesn't change original package bytes.

## 6. Wire conventions / errors

Relative canonical /v1 routes, JSON UTF-8 strict duplicate-key/nonfinite rejection, PTS signed int64 as decimal strings, safe integer boundaries for numeric DTOs, SHA-256 lowercase hex 64, opaque IDs, UTC times, strong ETags. Existing client requires 2xx application/json object (including logout when used by desktop); do not send 204 on those paths. X-Request-ID/correlation from server validated/sanitized; every business POST with stable Idempotency-Key, actor+tenant+project+operation scope, request fingerprint including frozen content, unique key+digest; same intent returns same receipt while authorized, different intent 409. Login not ordinary mutation replay. Cursor stable ordering and scope, bounded limit <=100 by default. Idempotency retention covers offline horizon; historical status retrieval only when current rights allow, stale context blocks new mutation but never destroys immutable old receipt. 400 INVALID_REQUEST; 401 AUTH_REQUIRED/AUTH_FAILED; 403 FORBIDDEN; 404 scoped NOT_FOUND; 409 LEASE_EXPIRED/CONTEXT_CHANGED/REVISION_CONFLICT/IDEMPOTENCY_CONFLICT; 413 LIMIT_EXCEEDED; 422 HASH_MISMATCH/SCHEMA_INVALID/GEOMETRY_INVALID/POLICY_BLOCKED; 429 RATE_LIMITED; 5xx RETRYABLE or unknown commit with correlation. Use 409 for stale CAS; no 412 variant in v1.0. No secret/raw URL/foreign scope in response. Auth errors not auto retried; bounded jitter retry only appropriate transient conditions, respect Retry-After; on timeout complete reconcile status with same operation. No implicit downgrade to fixture or MOCK.

## 7. Storage and compatibility

Signed GET/PUT scoped method/key/version/size/checksum where supported, short expiry (proposed 5–15 min configurable), server validates bytes itself; never forward API auth to storage. Signed grants only approved HTTPS origins; no redirects, no persistent URL logs. Staging key server generated; immutable protected copy/version before DB commit with exact verified content, service-only permissions; no overwrite by client. Multipart A unsupported; B separate bounded parts, verified progress, lost response/abort/resume actual tests. Do not trust ETag as SHA. Exact wire fixtures, malicious packages, Java/Python/TS consumer parity, actual PostgreSQL/RustFS integration and review tests required; formal OpenAPI and metadata schema remain R0-FINAL deliverables.

## 8. Normative reconciliation rules R0.1 (proposed for freeze)

- Version: all new contract requests carry X-MLF-Contract-Version: 1.0 (including auth/bootstrap); server echoes version on success/error, client validates it. 406 for missing/unsupported version, no fallback. Fixed bootstrap error JSON {code,requestId,supportedVersions}; authenticated API normal Error envelope. Existing generated DTO and transport intentionally unchanged until new version generation. /v1/session from new contract returns strict schema for version 1.0, not ambiguous dual shape. API error fields and ETag rules frozen together. Use 409 for stale CAS across A, no mixed 412 behavior.
- Channel: auth/login Desktop-only, auth/web/* Web-only; common business routes accept exactly one declared credential channel. Admin/manager Web operations may use cookie only in A; server denies other channel explicitly, regardless of role. Desktop login has no cookie/CSRF and no automatic redirects; browser login CSRF token in header tied to pre-auth session, rotate at login; same-origin unsafe request origin check. POST logout returns JSON after valid session revocation, repeated call with revoked/expired credential yields 401 AUTH_REQUIRED (client clears locally, no false remote success). No authentication idempotency cache containing secret or token. Session metadata never exposes token/hash. Admin revoke matches tenant membership and target session tenant.
- Permissions: stable role templates from server, no arbitrary permission CRUD in A; permission names and per-operation policy in traceability registry. Resource ownership, active membership, task/lifecycle predicate and channel mandatory even if permission granted. Actor and tenant resolved from session; body fields only echoed/compared, never authority. Platform-only tenant create; tenant role assignment and last-admin protection; project manager no self-escalation. Source quarantine and review revoke require explicit reason and CAS.
- Source registration for LOCAL requires authorised intake task (may initially have zero source refs); reserve binds task/lease and clientSourceId; complete atomically registers source version and links it to task without reassigning lease. SERVER origins reference existing authorised source, no repeat upload. REFERENCE_ONLY zero file descriptors, no signed PUT, complete returns declared receipt with verification=CLIENT_DECLARED_REFERENCE; policy requires byte replay => block SARA and training eligibility. Reviewer UI clearly labels missing original; if policy requires original, review blocked, not synthetic original preview.
- Lease: claim creates new generation leaseId; renew same leaseId and increments leaseRevision/expiry, does not change task assignment revision. Reservation binds generation + task assignment revision + source/context; if-match on creation/renew/release uses agreed revision for that operation; worker rechecks current same generation, active owner, assignment revision and current context at final commit, not original renewal counter. Source link/review status changes have explicit lifecycle CAS; authorised local intake source linking must return updated task revision before canonical reservation. Expiry/release/reassignment/cancel means no final commit. Task SUBMITTED only on technical receipt, lease consumed in same DB transaction; review changes requested reopens task for explicit assignment/claim and new annotation revision.
- Async complete: validates intent and creates one durable validation job in same transaction with submission VERIFYING. Response 202 JSON includes operation/remote ID and state, no receipt. Job references initiating session ID, never raw token. Worker checks same scope, session active, credential version, membership, current policy and lease generation at final publication; if expired/revoked/drifted, no receipt and terminal CONFLICT (or EXPIRED for timeout), keep client bytes. Transient worker/storage errors remain VERIFYING with bounded retry metadata; terminal schema/hash/semantic error REJECTED. Job deadline <= reservation expiry; clients renew active lease while verifying. Reauth may query historical status with same scope, not silently adopt prior session's incomplete commit; terminal operation needs explicit new authorisation/reservation and newly frozen package if identity/revision changes. Lost-response retry after successful commit returns same receipt under current authorised actor even if old session/lease expired. No duplicate job, no false APPROVED.
- Revocation: source quarantine immediately blocks new grants/commits and eligibility of dependent revisions/datasets; previously issued signed URLs may remain usable until expiry, do not promise instantaneous revocation of already granted bytes. Review revoke changes separate approval/eligibility state to REVOKED and quarantines dependent READY snapshots in the same logical transaction (or fail-closed eligibility guard until reconciliation); no changes to immutable receipt/manifest. Re-review new decision on authorised new revision only; no automatic restore READY.
- Web closure: project archive through settings CAS; taxonomy/profile edit creates draft with predecessor, publish exact draft and context in one transaction. List/detail filters for exact version and immutable bytes required on existing taxonomy/profile GET collections (bounded pagination, query by id/version); no extra CRUD routes necessary. Manager inbox separate from annotator own history; exact detail via GET inbox query submissionId (scope checked), reviewer material via review-material. Group preview in existing group GET (scope + impact/affected dataset versions), no hidden split mutation. API inventory is proposed, not executable OpenAPI; formal per-operation schemas required before R1.

## 9. Role-to-permission matrix

The machine-readable `rolePolicy` in [traceability registry](data-server-v1.0-traceability.json) defines candidate role grants and mandatory per-permission resource/lifecycle predicates. Project creation tenant-admin only; project manager needs assigned project. Platform admin has no implicit access to project material. Public login/CSRF have no authenticated role grant. All 79 operations map to exactly one policy identifier; shared policy still requires method-specific intent validation (e.g. own session vs password change). Web page mappings exclude Desktop-only routes. This is design evidence; actual Spring Security rules and formal OpenAPI remain OPEN.

## 10. R0.2 ML workflow reconciliation

API-06/07/08: BOTH channels, Web PROJECT_MANAGER only for assigned SOURCE_IMPORT, Desktop ANNOTATOR for assigned INTAKE/ANNOTATION/SARA. Cookie CSRF mandatory. API-10 validates task kind/channel/sourceOrigin: Web SOURCE_IMPORT SERVER_* and UPLOADED only; Desktop INTAKE LOCAL_* per raw policy. SOURCE_IMPORT begins source-free and completes with verified source receipt, consumes lease; INTAKE begins source-free and links exactly one source, updates assignmentRevision, keeps active lease. Other tasks reference one immutable source version; one accepted canonical submission per review cycle, rework explicitly new revision. Many frames from one source video require multiple authorized tasks; no hidden batch state. API-14 status read allowed for own registration under current scope after old lease expires; API-20 uses SUBMISSION_READ_OWN like API-22. API-21 identical committed intent can return historical receipt after current read authorization, but new work needs current lease. API-02 active authenticated user can list empty authorized projects; API-03 requires project role/membership. PENDING_REVIEW revision zero, actual review decisions >=1. Asset receipt verified/raw files count exact; no fake source verification. No new API paths.

## 11. Vaadin amendment — normative for current design

All 79 REST candidates retained under [consumer preservation](../specs/data-server-v1.0-consumer-preservation.md). [Desktop OpenAPI](data-server-v1.0-desktop-openapi-r0.2.json) is a 31-operation subset. Vaadin uses typed Java services and native security; does not require browser JSON calls. API-29/30 remain historical REST candidates for consumer review, not automatically deployed or removed. Original WEB/BOTH/DESKTOP labels and auth schemes require review for other REST consumers; no implicit new role grants, no exposure before qualification. Full API candidate and DTO inventory maintained; consumer-specific authentication, scope, compatibility and tests OPEN. Desktop registerAsset only LOCAL_*; manager SERVER_* import through Vaadin or explicitly qualified consumer adapter.

## R0.3-TAX — Project Classifier Management

[Normative classifier candidate](../specs/data-server-v1.0-project-classifier-r0.3.md) and [consumer snapshot schema](../contracts/project-taxonomy-snapshot-1.schema.json) supersede earlier simplified Category/AttributeDefinition/TaxonomyDraft designs. One effective project taxonomy, exact v1 snapshot, MATERIAL/INSTANCE/BOTH, nullable COCO, typed attributes ENUM/BOOL/INT/DECIMAL/TEXT, material rules and guidelines. Existing 79 platform / 31 Desktop operations and 53-table candidate retained. API-03/50/51/52 and WEB-09 use this contract; DS-G05 expanded. Metadata wire classification and actual Java/Python/PostgreSQL/Vaadin qualification OPEN. No Desktop runtime or fixture change.
