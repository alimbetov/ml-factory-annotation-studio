# ML Factory Annotation Studio — v1.8 / Data Server v1.0 Alignment

Date: 2026-12-14. Status: normative design supplement, NOT implemented. Baseline df9c72efdfc13ba8949b2ee20e3be2d073d438bf.
Companion: [Data Server v1.0 Revised](data-server-v1.0.md), [API design](../contracts/data-server-v1.0-api-design.md), [acceptance](data-server-v1.0-acceptance.md).

## 1. Scope and precedence

Owner decision: remove mandatory Keycloak/OIDC/OAuth2 Resource Server dependency for initial LIVE integration, retain Spring Security on Java server. Built-in login + opaque server session is target v1.0. This changes only future LIVE authentication gate in Desktop v1.8, LIVE Exchange v1.6 §3/§10 and related OIDC wording in canonical/SARA proposals. Existing protocol research remains historical; no silent downgrade or automatic fallback. No runtime or generated DTO change in this package. LOCAL/MOCK remain network-isolated and cannot claim server approval. Physical UAT and standalone pilot are independent; actual LIVE still HOLD.

Assisted Seal unchanged: manual/SAM proposal accepted explicitly to DRAFT, edit and local approval separate, no auto-approval; server technical receipt distinct from independent reviewer approval. Original COCO ML Quality Gate stays FAIL until actually met; technical PASS not autonomous admission. SARA remains only user-facing augmentation, fixed source-backed W×H, output-local geometry and preservation checks. Do not reopen algorithmic research.

## 2. Client integration matrix

| Existing module | Target change (future approved increment) |
|---|---|
| connection_profile.py / connection_dialog.py | Explicit LOCAL_SESSION auth mode, origin, login, password and mandatory tenantCode; TLS and no default deployment |
| rest_transport.py | Retain strict authenticated GET/POST Bearer JSON, idempotency/ETag; separate exact-path unauthenticated login transport (current transport rejects missing token); no ambient cookie or redirect |
| live_api.py | Preserve 27 operation identifiers/routes where compatible; add login/logout and canonical reservation after freeze, explicit X-MLF-Contract-Version: 1.0; GET/POST JSON responses, no empty 204 for existing parser |
| session_coordinator.py | New LocalSessionAuthProvider distinct from VerifiedGrant/OIDC; server expiry/re-auth; never parse opaque as JWT; local logout vs confirmed remote revoke |
| oidc_login.py / pkce.py / oidc_foundation.py | Preserve historical/future adapter; not active/default in v1.0 |
| native_refresh_store.py | Adapt only after native keychain opt-in qualification; memory-only fallback (never plaintext); store token by origin/server/tenant/user/client scope; clear on logout |
| exchange_context.py / api_contract.py | Explicit negotiated version, strict DTO parity, pinned taxonomy/profile/QC/raw/offline policy, current capabilities; generated schema updates coordinated with server |
| task_repository.py | Server-issued leaseId generation, independent leaseRevision and task assignment revision, ETag CAS, no silent claim after expiry |
| exchange_download.py / signed_storage.py | Keep byte verification, allowed origins, no Authorization forwarding; base caps 512 MiB and no Range/multipart today; new negotiated P0-B support only after tests |
| live_workspace.py / live_intake.py | Currently reservation/verified staging only; clean LIVE Studio initialization, durable source and canonical mapping, mode-bound database; no demo seed or legacy MOCK admission |
| exchange_outbox.py | Keep frozen bytes/operation, status reconciliation; add explicit task/lease/canonical reservation, context migration, 202 VERIFYING polling and terminal conflict/error states; current base-only allowlist and refusal of SARA remain until approved new contract |
| exchange_repositories.py / client_shell.py | Actual LIVE catalog/queue/receipt/review UI after server qualification; no MOCK receipt substitution |
| backend/studio/service.py | Preserve local approval rules; local approval never copied as authoritative server approval |
| SARA | Negotiate P0-B server authority, approved parent and TRAIN; keep derivative publication blocked until real E2E |

Current transport is not general REST: only GET/POST, authenticated JSON object responses and explicit idempotency key for POST. DELETE sessions is a historical Web route, not required external REST; Vaadin service revokes sessions, Desktop uses POST logout. Auth login deliberately separate from business mutation idempotency, never store/replay secret to simulate duplicate response. Old DTO schemas use additionalProperties:false; cannot extend response fields silently. Formal negotiated contract/version, generated Python/Java Desktop contract DTOs and compatibility matrix required before enablement. Unsupported server contract => explicit block, preserve drafts.

## 3. Four-origin exchange acceptance

SERVER_IMAGE: claim task → download source version/hash → verify local bytes → prepare/annotate → canonical reserve → submission/receipt/review.
SERVER_VIDEO: same + verified frame source PTS/timebase and frame hash, no FPS guess.
LOCAL_IMAGE: authorised intake → raw policy → source registration receipt or reference-only receipt → canonical reserve → submission/receipt/review.
LOCAL_VIDEO: same + stream/frame lineage; P0-A bounded video, P0-B actual multipart/Range/large video.
All four require real auth, scoped task, independent server storage and validation, durable mapping, exact source/annotation identities and no false receipt. Local offline drafts remain accessible subject to policy; after re-login same scope check, expired lease/context conflict shown, reconcile old operation with current access and historical digest; never silently mint new idempotency key or relabel. Different user/tenant/server/project cannot recover previous scope.

## 4. Package contract

Existing annotation revision schema 1.0.0 and manifest 2.0.0 unchanged. Current outbox exact allowlist: annotation.json, instances.coco.json, metadata.json, taxonomy.json, qc-report.json, images/canonical.png, manifest.json, checksums.sha256. Current base is EMBEDDED single canonical image, UNASSIGNED split. No REMOTE_AUTHORIZED or SARA publication until independently negotiated. Local raw separately registered, never inserted as OTHER. Exact checksums and manifest bytes retained. New metadata schema/version, optional provenance paths and server receipt fields require coordinated schema/consumer acceptance; never reuse MOCK format as LIVE or interpret local APPROVED as server approval.

## 5. Gate replacement

CONNECTION-R3A (future v1.0): real HTTPS built-in login, server session issuance/revoke/expiry, credentials channel isolation, native keychain opt-in; replaces mandatory IdP registration/PKCE gate only for explicitly selected local-session mode. R3B/R3C and TRANSFER-R1–R8 invariants unchanged. R3D canonical reservation gap is P0. Server inputs: actual HTTPS origin, negotiated OpenAPI/version, Desktop bearer auth contract, trusted signed storage origin/header policy and scoped test account, no Keycloak credentials. FINAL-RQ = actual four-origin Base Exchange, negative cases, independent server, fresh exact SHA both repos, physical UAT, then P0-B SARA/dataset separate. Existing UI remains disabled until these gates; no new development or acceptance claim by this documentation commit.

## 6. R0.1 compatibility invariants

Desktop new LOGIN explicitly sends tenantCode, login and password over configured HTTPS with X-MLF-Contract-Version: 1.0. Store nonsecret tenant code only; session token memory by default. Current RestTransport cannot perform unauthenticated login or version header; add dedicated bootstrap and negotiated header only in future integration increment. New version accepts 202 JSON VERIFYING, polls exact status with stable operation key and bounded backoff; no final receipt inferred from HTTP status. Explicit same-generation lease renewal while validation runs, no silent claim. A source registration reference-only receipt has no uploaded file and is visibly unverified; local originals do not become server bytes by implication. Server returns updated task revision after source link; canonical allocation uses exact revision. If final authorization expires, terminal conflict/expiry and explicit new reservation/repack as required, preserve draft. After already committed response loss, read same historical receipt after authorized re-login; no new submission.

Current outbox strict schema and eight-file allowlist remain. To support new version metadata, async states, actual canonical IDs and reference-only local sources, formal versioned DTO generation and paired consumer tests are required. Large video B and SARA publication remain disabled until server negotiation and evidence. Administrative actions are Vaadin server-side services; REST candidates retained for other consumer review, no Desktop implementation obligation. All proposed route permissions and requirement links are in [traceability registry](../contracts/data-server-v1.0-traceability.json).

## 7. R0.2 ML exchange scope

Desktop does not manage SERVER_* imports: manager Web SOURCE_IMPORT registers verified server originals. Desktop SERVER_IMAGE/VIDEO receives existing source and claims ANNOTATION task. Desktop LOCAL_IMAGE/VIDEO uses INTAKE; after source receipt, same active lease continues with updated task revision. One task/one canonical submission per review cycle; multiple extracted frames require distinct authorized tasks, local batch is not one server commit. Poll own operation after lease expiry under current scope, never infer new publication. Review revision 0 means PENDING_REVIEW; technical receipt is not human decision. Existing Desktop code/fixtures remain unchanged until paired contract qualification.

## 8. Vaadin alignment

Vaadin replaces React per owner decision. External Desktop REST candidate [31 operations](../contracts/data-server-v1.0-desktop-openapi-r0.2.json), 27 A and 4 B, is a subset of the retained 79-operation platform contract. Desktop REST adapter accepts Desktop Bearer only except public login. Other consumers require separate contract and authorization mapping. Vaadin manager source imports through Java services; same source/lease/receipt authority. Existing Desktop UI, transport, fixture OpenAPI and package schemas unchanged. Java/Python wire parity and actual Vaadin E2E; other client parity determined by actual inventory.

## Annotation Studio consumer baseline R0.3 (2026-12-15)

[Exact consumer lock](../contracts/annotation-studio-consumer-baseline-r0.3.json) and [audit](../reviews/data-server-v1.0-annotation-consumer-r0.3.md) pin actual 27 adapter operations / 42 schemas at f64feb2e0125126e25a52f28391f5597f451ecc2. The 31-operation / 68-schema target has 22 shared operations, 5 existing operations outside subset (retained in 79 platform candidates) and 9 new candidate operations. No silent removal or claim of compatibility. CC-01..16 must be resolved before target LIVE freeze; explicit per-operation consumer disposition, one canonical platform contract + generated channel projection, Java/Jackson/Python paired fixtures and actual wire evidence. Current fixture OpenAPI, Python runtime and package schemas unchanged.

## R0.3-TAX — Project Classifier Management

[Normative classifier candidate](../specs/data-server-v1.0-project-classifier-r0.3.md) and [consumer snapshot schema](../contracts/project-taxonomy-snapshot-1.schema.json) supersede earlier simplified Category/AttributeDefinition/TaxonomyDraft designs. One effective project taxonomy, exact v1 snapshot, MATERIAL/INSTANCE/BOTH, nullable COCO, typed attributes ENUM/BOOL/INT/DECIMAL/TEXT, material rules and guidelines. Existing 79 platform / 31 Desktop operations and 53-table candidate retained. API-03/50/51/52 and WEB-09 use this contract; DS-G05 expanded. Metadata wire classification and actual Java/Python/PostgreSQL/Vaadin qualification OPEN. No Desktop runtime or fixture change.

## Category code consumer decision (R0.3-MAT-CODE)

[Category code contract](data-server-v1.0-category-code-contract.md) defines stable technical `category_code` as the target Studio annotation wire identifier, scoped to the exact project taxonomy; COCO `category_id` remains numeric. Existing v1 taxonomy snapshot, annotation schema, pinned consumer and runtime remain unchanged until explicit versioned migration. MAT must qualify materialCategoryCodes, instance code resolution, typed attributes and independent COCO parity. No new API or table.
