# Data Server v1.0 — Logical PostgreSQL model and state machines

Status: DESIGN, not DDL. Companion [TZ](data-server-v1.0.md), [API](../contracts/data-server-v1.0-api-design.md). Logical names below propose physical naming; R0-FINAL must freeze columns/FK/indexes, migration, policy and state DTOs. UUID/opaque IDs for public identity; timestamps UTC, numeric revision bigint constrained to safe wire integer range or negotiated decimal string; PTS signed int64 decimal strings in JSON. SHA-256 hex, exact byte references, no raw media in DB. Every project-owned table carries tenant_id/project_id (or validated composite FK to owner); composite FKs/unique keys prevent cross-scope references, authorization in service always required.

## 1. Entity inventory

| Table / aggregate | Core fields / identity | Invariant |
|---|---|---|
| iam_tenant | id, code, status, version | unique normalized code |
| iam_user | id, login_norm, password_hash, status, credential_version, must_change | unique login; no plaintext |
| iam_tenant_member | tenant_id,user_id,status,version | unique tenant/user |
| iam_role, iam_permission | code, scope, status | stable templates |
| iam_role_permission | role_id,permission_id | unique pair |
| iam_project_member | tenant/project/user,status,version | active tenant membership required |
| iam_project_member_role | member_id,role_id | unique, role scope checked |
| iam_tenant_member_role | member_id,role_id | tenant admin scoped |
| iam_session | id, token_sha256, tenant/user, client_type, issued/idle/absolute/revoked, credential_version | unique token hash; active/revoked index |
| iam_login_attempt | normalized login fingerprint, bounded IP key, time, result | retention/rate limit; no password |
| project | id,tenant,code,status,version,context_version | unique tenant/code |
| taxonomy_version | project,taxonomy_id,version,sha,exact immutable JSON object ref/status | unique taxonomy/version |
| taxonomy_category | taxonomy_version_id,stable_category_id,code,nullable coco_id,scope,parent_id,name,assignable,active,description | unique stable ID/cocoId per version |
| taxonomy_attribute | taxonomy_version_id,attribute_id,name,scope,category_ids,type,required,constraints,augmentation_policy | typed validation |
| profile_version | project,profile_id,type,version,sha,definition,status | immutable published; pinned context |
| project_context_version | project,version,taxonomy/profile refs,raw/offline/QC/group policy | immutable policy snapshot |
| observation_group | project,id,identity policy/status | transitive source/subject grouping |
| group_assignment | project,group_id,policy_version,split,revision | one active split per group |
| source_asset | project,id,origin,rights,group_id | observation identity distinct from content dedup |
| source_version | source_id,version,sha,size,media,verification,object_ref | immutable; VERIFIED_BYTES or CLIENT_DECLARED_REFERENCE |
| task | project,id,status,assignee,assignment_revision,context_version | CAS lifecycle; assignment revision separate from lease renewal |
| task_source | task_id,source_id,source_version | exact authorized references |
| task_lease | task_id,lease_id (generation),owner,lease_revision,expires_at,revoked_at | at most one active owner; renew same generation; server time |
| video_frame | source_version_id,stream,decoded_index,pts,time_base,frame_sha,status | exact source reference; no FPS approximation |
| canonical_image | project,id,source_version_id,group_id | stable authority ID |
| canonical_version | image_id,version,sha,w,h,size,object_ref,preparation_run_id | immutable bytes/dimensions |
| preparation_run | source/frame refs,profile_version,recipe,engine,hash | replayable lineage |
| canonical_reservation | scope,task/lease,source_version,canonical correlation,allocated image/version,annotation/revision,request_sha,expires,status | unique request intent; reservation not publication |
| annotation | project,id,image_id | stable identity |
| annotation_revision | annotation_id,revision,canonical_version,taxonomy_version,manifest_sha,status,author | immutable geometry/revision; review state separate |
| annotation_instance | revision_id,stable_instance_id,category_id,geometry_type,geometry_ref/JSON,attributes | unique instance per revision |
| augmentation_run | base revision,source_version,group assignment,recipe,dims,hash,coverage evidence,derived version | TRAIN + approved parent + replay |
| upload_session | scope,operation_id,kind,expected digest,status,expiry | staging lifecycle |
| upload_file/part | upload_id,path,part_no,size,sha,object_ref,verified | exact immutable descriptor |
| stored_object | id,scope,zone,key,version,sha,size,media,status | server-owned immutable published reference |
| idempotency_record | scope,operation,key,request_sha,result_ref,status,expires | unique scope/operation/key |
| submission | scope,id,task/lease,reservation,manifest_sha,status,author | exact per-image intent |
| submission_receipt | submission_id,receipt_id,annotation_revision_id,verified descriptor digest,accepted_at | unique immutable technical receipt |
| validation_report | scope,subject/version,input_sha,validator_version/status,report_ref | no fake PASS; independent evidence |
| review_decision | receipt_id,review_version,reviewer,decision,reason,created_at | no self-review, CAS immutable decision |
| dataset | project,id,name,status | logical dataset |
| dataset_version | dataset_id,version,manifest_sha,policy_version,status | immutable snapshot; quarantine separate state |
| dataset_item | dataset_version_id,canonical_version,annotation_revision,group,split,sha | exact approved versions; unique image/version as policy |
| dataset_quality | dataset_version_id,validation_report,eligibility,reason | authority-issued READY only |
| audit_event | id,scope,actor,action,entity/version,correlation,time,outcome | append-only, redaction |
| validation_job | submission_id,initiating_session_id,input_sha,deadline,attempt,state | unique submission, durable bounded retry; no raw credential |
| reconciliation_job | kind,object/operation,attempt,next_at,status | bounded retry and orphan cleanup |
| training_job/model_version | dataset_version,digest,adapter,recipe,seed,metrics/artifacts | P1 only |

Logical relationships (not physical cardinality DDL):
```mermaid
erDiagram
 TENANT ||--o{ PROJECT : owns
 TENANT ||--o{ TENANT_MEMBER : scopes
 USER ||--o{ TENANT_MEMBER : belongs
 USER ||--o{ SESSION : authenticates
 PROJECT ||--o{ PROJECT_MEMBER : authorizes
 PROJECT ||--o{ CONTEXT_VERSION : pins
 PROJECT ||--o{ OBSERVATION_GROUP : groups
 OBSERVATION_GROUP ||--o{ SOURCE_ASSET : contains
 SOURCE_ASSET ||--o{ SOURCE_VERSION : versions
 SOURCE_VERSION ||--o{ VIDEO_FRAME : yields
 SOURCE_VERSION ||--o{ CANONICAL_VERSION : derives
 CANONICAL_IMAGE ||--o{ CANONICAL_VERSION : versions
 PROJECT ||--o{ TASK : schedules
 TASK ||--o{ TASK_LEASE : history
 TASK ||--o{ CANONICAL_RESERVATION : allocates
 CANONICAL_VERSION ||--o{ ANNOTATION_REVISION : labels
 ANNOTATION_REVISION ||--o{ ANNOTATION_INSTANCE : contains
 ANNOTATION_REVISION ||--o{ AUGMENTATION_RUN : parent
 SUBMISSION ||--o| SUBMISSION_RECEIPT : commits
 ANNOTATION_REVISION ||--o| SUBMISSION_RECEIPT : binds
 SUBMISSION_RECEIPT ||--o{ REVIEW_DECISION : reviewed
 DATASET ||--o{ DATASET_VERSION : versions
 DATASET_VERSION ||--o{ DATASET_ITEM : includes
 ANNOTATION_REVISION ||--o{ DATASET_ITEM : exact
```

Indexes: scoped catalog (tenant/project/status/id), task assignment/lease expiry, source hash+version (not cross-tenant oracle), annotation/image/revision unique, receipt/submission unique, idempotency key unique, session hash unique, staging expiry, review queue and dataset group/split. JSONB for validated flexible metadata/geometry or immutable RustFS reference; exact manifest bytes not reserialized for hash. No direct UPDATE of immutable package bytes, source/canonical version, approved geometry or dataset membership. State/projection updates and new events separate from immutable payload. Concurrency use DB constraints + optimistic version/row lock where needed, no check-then-insert race.

## 2. State machines and transition authority

| Aggregate | States / transition | Authority / guard |
|---|---|---|
| User | ACTIVE → BLOCKED → ACTIVE; forced password change | Admin; revoke sessions on block/reset |
| Session | ACTIVE → EXPIRED or REVOKED | server clock/owner/admin; terminal, re-login creates new |
| Taxonomy/Profile | DRAFT → PUBLISHED → RETIRED | manager CAS; versions immutable, old references remain |
| Source | STAGED → VERIFIED/REGISTERED or REJECTED; reference-only REGISTERED_DECLARED | server actual bytes/rights, reference distinct |
| Task | CREATED → ASSIGNED → CLAIMED → SUBMITTED → COMPLETED; CHANGES_REQUESTED → ASSIGNED/CLAIMED; CANCELLED | manager/annotator/reviewer policy; expired lease returns availability via CAS; no silent reassign |
| Lease | ACTIVE → RELEASED/EXPIRED/REVOKED | owner/server clock/admin; renew revision CAS |
| Canonical reservation | RESERVED → CONSUMED or EXPIRED/CANCELLED | scope + exact intent; no publish on reserve |
| Upload | STAGED → UPLOADING → VERIFYING → VERIFIED / REJECTED / EXPIRED | scoped grants; actual checks |
| Submission | STAGED → VERIFYING → ACCEPTED or REJECTED/CONFLICT/EXPIRED | complete + independent checks + atomic receipt; client UNRESOLVED not server rejection |
| Review | PENDING_REVIEW → APPROVED / CHANGES_REQUESTED / REJECTED; APPROVED → REVOKED | independent reviewer exact receipt/revision; no self review; rework new revision; revoke reason and eligibility block |
| Group assignment | UNASSIGNED → TRAIN/VAL/TEST (new version on change) | manager policy and impact check; existing snapshot not silently mutated |
| SARA | LOCAL_DRAFT → RESERVED → TECH_ACCEPTED → REVIEW_APPROVED or REJECTED | B only; approved base + TRAIN + source replay + coverage, separate review |
| Dataset version | DRAFT → BUILDING → VALIDATING → READY or REJECTED; READY → QUARANTINED | exact reviewed refs, rights/quality/leakage; revoke eligibility without modifying manifest; rebuild new version |
| Training job (P1) | QUEUED → RUNNING → SUCCEEDED/FAILED/CANCELLED | approved immutable READY dataset & authorised adapter; no arbitrary code |

State names are logical design; freeze wire enums and mapping to existing ACCEPTED/REGISTERED/STAGED before generated clients. No implied auto transition between technical receipt, review and READY. Quarantine can make existing snapshot unavailable for future training while retaining immutable evidence; running job revocation policy P1.

## 3. PostgreSQL / RustFS atomicity

No distributed transaction assumption. Reserve in DB transaction (scope/lease/context/version/key). Issue restricted signed URLs to staging only. Verify actual bytes and independent report outside long DB writer lock. Copy to service-only immutable published key/version, verify exact final bytes (or protected version guarantee tested). Short final DB transaction rechecks rights, lease, current context, expected revision, object identity and key; commit canonical/annotation/submission/receipt/audit together. Client retry reads same result by operation id/key under current scope. If crash before DB commit, protected object is unreachable and reconciled as orphan after safe grace; if DB commit before response, receipt recovered. Never expose uncommitted objects via catalog. Cleanup only staged/unreferenced objects after transactional reachability check; no destructive deletion of approved/history objects. Explicit retention, legal hold/quarantine, backup consistency checks.

RustFS logical zones raw/frames/canonical/staging/annotations/augmented/datasets/reports (models P1). Server-generated keys tenant/project/id/version, no user path; separate staging write and published read permissions. Size, SHA, content type, object version checked server-side, ETag not hash. No raw bytes in logs.

## 4. SARA, dataset and semantic validation

SARA only original source-backed fixed output dimensions with scale/center contract A/B/C/D from Desktop v1.8. Reject source-outside interpolation support, clipped or incomplete edge objects, altered topology/small holes/components, synthetic fill, implicit shift/resize, duplicate recipe/geometry under policy. Verify exact original bytes and profile/engine version, base receipt+approved revision, current TRAIN group and source lineage, inverse transform, replay output/image/geometry, inherited instance ID/category, full coverage review, new object/corrected contour evidence. Source and output coordinate spaces never confused. Independent pycocotools consumer decodes RLE [H,W], polygon raster, area/bbox and image/category refs; reject semantic mismatch even if attacker recomputes checksums. Human review necessary; geometry checks not biological correctness. No SARA in VAL/TEST, no reference-only raw if exact replay unavailable. Group links transitive over source, video, subject/observation as policy; duplicate/near-duplicate candidates reviewed before READY. Split changes create new version or quarantine, no leakage via different client group IDs. Dataset materialization verifies every included file and exact approved revision; independent report includes counts, defects and eligibility. Training P1 consumes only authority-issued READY dataset + manifest digest, no Desktop split control.

## 5. Transaction and concurrency invariants R0.1

| Race | Required linearization / guard |
|---|---|
| Two claimers | task lock/CAS + unique active lease generation; one winner |
| Lease renew vs validation | same leaseId, current expiry checked; renewal counter not compared to frozen reservation at final commit |
| Reassign/cancel vs commit | task assignment revision and lease generation locked/rechecked; only one valid transition |
| Two canonical reservations/revisions | unique intent plus annotation revision allocation constraint, expected previous revision; no reuse of published ID |
| Two completes same key | unique validation_job(submission_id), idempotent state/read; no duplicate receipt |
| Same key different digest | reject before mutation; immutable intent |
| Session revoke vs complete/review | current session/credential version and scope rechecked under consistent transaction lock ordering; after revoke commit no new final publication |
| Approval revoke/source quarantine vs dataset READY | lock/version eligibility dependencies and final guard; deny READY/serve/training after revoke; immutable manifest unchanged |
| Cleanup vs publish | staging/published object reference and active job lock/reachability, grace; no delete of object used by in-flight commit |
| Lost response | historical receipt read with current authority independent of old lease/session; never infer rollback |

Define deterministic transaction lock order at R0-FINAL: tenant membership/account/session → project/context → task/lease → reservation/submission → image/annotation → review → group/dataset eligibility; no long storage IO under DB lock. Validate via actual PostgreSQL concurrent transactions. Session token hash lookup unique, idle update uses bounded monotonic server timestamps capped by absolute expiry, cannot revive expired/revoked session. Separate platform bootstrap assignment and tenant member revocation rules. Account global status differs from tenant membership status. No physical deletion of tenant/project or immutable references in A. Source quarantine status separate from byte verification, historical data retained by policy, no new grant. Review REVOKED invalidates eligibility of exact revision, not receipt. Dataset eligibility derived from current authoritative dependency state; stale cached READY never sufficient.

New validation job committed with VERIFYING status; worker rechecks initiator session, lease generation and task/context before final DB commit, deadline bounded by reservation; terminal conflict/expiry preserves original byte evidence, no new idempotency intent automatically. Distinct technical receipt and review tables are normative. Formal DDL must implement scoped composite foreign keys, unique constraints, check constraints/state transitions and migration/rollback strategy, not merely ORM annotations.

## 6. R0.2 ML-specific cardinality

SOURCE_IMPORT is a source-free manager task (Web) closed atomically at verified raw receipt, lease consumed; INTAKE is a source-free annotator task (Desktop) links one registered source, increments assignment revision and continues. task_source unique per task: one exact source version. A video may have many tasks (one canonical frame submission per task per review cycle); reservation binds frame PTS. Review rework creates new revision with explicit lease. No batch completion from a single frame. Source registration persists declared origin/display name/media/rights and stable receipt ID/time/revision; receipt immutable by service rules. Validation job actor composite FK to both submission and initiating session prevents binding job to different user's session. Historical reads require current scope but no active old lease. Runtime transactional enforcement remains open.

## 7. Vaadin session alignment

No new tables: iam_session client_type distinguishes WEB vs DESKTOP. WEB row binds native HttpSession to a random internal credential kept server-side; DB stores only hash, no external bearer. Desktop filter rejects WEB credentials. Native session revocation, expiry, credential-version/membership recheck and final commit authority required. Domain services share same constraints independent of adapter. See [Vaadin decision](data-server-v1.0-vaadin-architecture.md).

## R0.3-TAX — Project Classifier Management

[Normative classifier candidate](../specs/data-server-v1.0-project-classifier-r0.3.md) and [consumer snapshot schema](../contracts/project-taxonomy-snapshot-1.schema.json) supersede earlier simplified Category/AttributeDefinition/TaxonomyDraft designs. One effective project taxonomy, exact v1 snapshot, MATERIAL/INSTANCE/BOTH, nullable COCO, typed attributes ENUM/BOOL/INT/DECIMAL/TEXT, material rules and guidelines. Existing 79 platform / 31 Desktop operations and 53-table candidate retained. API-03/50/51/52 and WEB-09 use this contract; DS-G05 expanded. Metadata wire classification and actual Java/Python/PostgreSQL/Vaadin qualification OPEN. No Desktop runtime or fixture change.


## R0.6 — ML Data Factory v1.1 workflow baseline (2026-12-15)

[Consolidated R0.6 specification](data-factory-v1.1-r0.6.md) refines work identity/cycles/attempts, independent claim/decision, status projection, mlH915, Java/Vaadin/PostgreSQL and business acceptance. Candidate pending owner/DF-03/DF-04 freeze; historical r0.4 OpenAPI/DDL and desktop runtime unchanged.
