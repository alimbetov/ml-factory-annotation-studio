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

Existing wire schema and generated DTO remain unchanged. Strict additionalProperties:false means even additive fields can break consumer; introduce negotiated API contract version (explicit versioned path or media type; final choice R0-FINAL), bootstrap version agreement before strict parsing; no silent response extension. Old routes/operationId retained where compatible. No live server currently. Freeze formal OpenAPI + semantic metadata schema + error/state DTO + examples + actual Java/Jackson/Python/TypeScript parity before implementation. Existing fixture-only v1 must not be advertised as production.

## 2. Proposed additional API inventory

43 proposed operations; 70 total candidate inventory (not frozen final count, no implementation). A = Base Exchange, B = Dataset/SARA/Large Video. P1 training not in this inventory. Web management commands use authenticated JSON POST for state transitions; DELETE sessions Web only. Tenant/platform administration scope and management query fields require formal DTO review. Static role templates initially; custom role editing not required in A. Profile/taxonomy drafts immutable per revision; new edit creates new draft, publish CAS. Dashboard counters scoped, no aggregate leakage.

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

Multipart B extension also negotiates part-number descriptors, signed URLs and verified progress in existing asset upload-urls/status operations. Range only on supported exact source versions; verify prefix/identity, otherwise restart. No multipart support claim until actual qualification. No Web direct annotation write endpoint; Desktop performs editing.

## 3. Authentication contract (proposed DTOs)

POST /v1/auth/login: {login,password,tenantCode?}; desktop clientType determined by endpoint, not trusted input. Only configured HTTPS exact path, no bearer required; reject ambient cookie. Success JSON {token,tokenType:"Bearer",sessionId,expiresAt,idleExpiresAt,identity:{serverInstanceId,tenantId,userId},contractVersion}. Dates UTC ISO-8601, no token in URL/logs, Cache-Control:no-store. Invalid account/password/tenant returns generic AUTH_FAILED; ambiguous tenant handled only after credentials validated, no unauthorised tenant disclosure. No password persistence, no business idempotency secret replay; fresh login bounded/rate-limited. Session token random, server-side hashed. GET /v1/session existing exact shape preserved for legacy-compatible version, new context fields negotiated. Desktop logout POST JSON (stable key for business adapter if required; repeated revoke safe), clears local credential, server status distinguishes already revoked vs failed. Authenticated requests never derive user/tenant from request body.

Web GET csrf issues CSRF credential before login, POST web/login requires it, returns only safe identity/session metadata and HttpOnly cookie; rotate session and CSRF on login, CSRF checks for unsafe cookie methods. Separate channel policy; reject both bearer+cookie. Password change verifies current password (forced reset flow exception with restricted session), revoke other/all sessions as policy, return reauth requirement; no token retained in localStorage. DELETE own session only Web; desktop only logout/self scope. Admin block/reset revokes all affected sessions. Error code and HTTP 401/403 distinguish auth vs authz without leaking identities.

## 4. Canonical reservation DTO

POST /v1/assets/{assetId}/canonical-reservations (A), Idempotency-Key + If-Match strong task lease ETag. Request: contextVersion, taskId, expectedTaskRevision, lease binding/token, sourceVersion/sourceSha256, sourceOrigin, clientCanonicalCorrelationId, canonicalSha256/sizeBytes/width/height, preparationProfile id/version/hash, ordered replay lineage, taxonomy id/version/hash, expectedAnnotationRevision (0 for new), optional existing canonical identity for rework, video frame identity with stream index/decoded index/PTS decimal strings/timebase/frame hash/extraction profile. Raw registration receipt or authorised existing source mandatory. Response: reservationId, exact scope and input digest, source version/group, imageId/imageVersion, annotationId/reservedRevision, lease/revision context, expiresAt; reservation is not published image or approval. Same key+intent returns same allocation, changed payload 409; server uniqueness + transactional CAS, never allocate revision by client counter. Expired/uncommitted allocation can be closed, no reuse of published revision. Rework references previous receipt and requires new expected revision; old approved immutable.

## 5. Context / Source / Task / Submission gaps

Context pinned to exact versions and hashes: serverInstanceId, tenantId, userId, projectId, contextVersion/ETag, effective capabilities, taxonomy bytes/descriptor, preparation/video/SARA/QC/raw/offline/cache/group/split policies, supported package/metadata/contract versions, limits, approved storage origins, allowed engine manifests. Current Context DTO lacks most policy fields; new version explicitly negotiated.

Source registration requires authorised intake task/lease, origin, immutable declared size/hash/media, group/rights, rawDisposition. REQUIRED uploaded verified bytes; OPTIONAL explicit UPLOADED or REFERENCE_ONLY; DERIVED_ONLY reference only with client-declared hash/size, not verified. Reference receipt distinct from verified-byte receipt; reference-only SARA blocked without exact replayable raw. Server issues sourceId/version/group and verification state. Legacy AssetReceipt remoteId alone insufficient; no inferred mapping. Server sources not uploaded again.

Task CAS: taskId, source references incl versions, assignment, expected revision, leaseId/token or explicit server binding, expiry server clock, exact policy/context. One winner on concurrent claim, reject expired lease or revoked user at mutation and complete. No client-controlled clock. Review queue independent from own submission history; reviewer authority checked for exact revision, author cannot approve own submission.

ReserveSubmission: task/lease/context + reservationId + exact source/image/annotation versions + operationId + manifestDigest + immutable file descriptors (path,sizeBytes,sha256,contentType). Validate authoritative reservation before staging. Base package current eight-file allowlist (alignment doc); new metadata/provenance typed schema version required. Upload/status/grants bind same scope/operation/remoteId and exact descriptors. Status distinguishes STAGED/VERIFYING/ACCEPTED/REJECTED/CONFLICT/EXPIRED; receipt fields include authoritative annotation identity/revision, manifestDigest, verified files, reviewer status distinct, receiptId, actor/time; legacy strict DTO cannot assume new fields. Design choice: async verification negotiated with client polling; no ACCEPTED until logical commit. Legacy adapter may remain synchronous only within bounded timeout; ambiguous timeout always reconcile, no new key. Staging is private, published references immutable. Current receipt shape alone not sufficient.

Review: exact receiptId/annotationId/revision/digest, expected review version/ETag, decision APPROVED/CHANGES_REQUESTED/REJECTED, required reason for non-approval, actor derived server-side. New review revision CAS, same decision idempotent, different stale 409. Review doesn't change original package bytes.

## 6. Wire conventions / errors

Relative canonical /v1 routes, JSON UTF-8 strict duplicate-key/nonfinite rejection, PTS signed int64 as decimal strings, safe integer boundaries for numeric DTOs, SHA-256 lowercase hex 64, opaque IDs, UTC times, strong ETags. Existing client requires 2xx application/json object (including logout when used by desktop); do not send 204 on those paths. X-Request-ID/correlation from server validated/sanitized; every business POST with stable Idempotency-Key, actor+tenant+project+operation scope, request fingerprint including frozen content, unique key+digest; same intent returns same receipt while authorized, different intent 409. Login not ordinary mutation replay. Cursor stable ordering and scope, bounded limit <=100 by default. Idempotency retention covers offline horizon; historical status retrieval only when current rights allow, stale context blocks new mutation but never destroys immutable old receipt. 400 INVALID_REQUEST; 401 AUTH_REQUIRED/AUTH_FAILED; 403 FORBIDDEN; 404 scoped NOT_FOUND; 409 LEASE_EXPIRED/CONTEXT_CHANGED/REVISION_CONFLICT/IDEMPOTENCY_CONFLICT; 413 LIMIT_EXCEEDED; 422 HASH_MISMATCH/SCHEMA_INVALID/GEOMETRY_INVALID/POLICY_BLOCKED; 429 RATE_LIMITED; 5xx RETRYABLE or unknown commit with correlation. If HTTP precondition failure 412 selected, coordinate client mapping with 409 policy before freeze. No secret/raw URL/foreign scope in response. Auth errors not auto retried; bounded jitter retry only appropriate transient conditions, respect Retry-After; on timeout complete reconcile status with same operation. No implicit downgrade to fixture or MOCK.

## 7. Storage and compatibility

Signed GET/PUT scoped method/key/version/size/checksum where supported, short expiry (proposed 5–15 min configurable), server validates bytes itself; never forward API auth to storage. Signed grants only approved HTTPS origins; no redirects, no persistent URL logs. Staging key server generated; immutable protected copy/version before DB commit with exact verified content, service-only permissions; no overwrite by client. Multipart A unsupported; B separate bounded parts, verified progress, lost response/abort/resume actual tests. Do not trust ETag as SHA. Exact wire fixtures, malicious packages, Java/Python/TS consumer parity, actual PostgreSQL/RustFS integration and review tests required; formal OpenAPI and metadata schema remain R0-FINAL deliverables.
