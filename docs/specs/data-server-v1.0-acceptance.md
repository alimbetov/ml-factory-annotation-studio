# Data Server v1.0 — FAS / GAZ qualification and implementation plan

Status: design acceptance plan, all actual server gates OPEN. Baseline df9c72efdfc13ba8949b2ee20e3be2d073d438bf. [Specification](data-server-v1.0.md), [Desktop alignment](annotation-studio-v1.8-data-server-alignment.md), [API inventory](../contracts/data-server-v1.0-api-design.md), [Domain model](data-server-v1.0-domain-model.md).

## 1. Per-operation FAS

Each frozen operationId is entered in a machine-readable acceptance registry with owner module, phase, contract version, method/path, positive/negative scenarios, evidence refs, exact Data Server (backend + Vaadin) and Desktop SHA, run/attempt/job/artifact IDs, skip reason if applicable. Every control PASS or explicitly justified N/A (not silently omitted); missing evidence OPEN. No percentage inferred from authored tests.
| ID | Required proof |
|---|---|
| FAS-01 | Desktop OpenAPI + Java/Jackson/Python DTO parity or typed Vaadin application-command parity including nullability, unknown fields, strict JSON, errors |
| FAS-02 | Actual Spring MVC runtime/controller routing |
| FAS-03 | Actual login/session/cookie/bearer, expiry/revoke, wrong credentials |
| FAS-04 | Effective permission allow/deny and lifecycle predicates |
| FAS-05 | Cross-tenant/project/resource isolation, forged IDs, hidden foreign existence |
| FAS-06 | DTO/size/path/media validation; invalid inputs fail closed |
| FAS-07 | Allowed state transitions and forbidden/stale transitions |
| FAS-08 | Actual PostgreSQL FK/unique/transaction/rollback, migration |
| FAS-09 | Idempotency same intent/different intent, ETag/CAS |
| FAS-10 | Concurrent competing requests, race winner, no duplicate |
| FAS-11 | Actual RustFS grants/bytes/immutability/reconciliation where relevant |
| FAS-12 | Audit identity/correlation/provenance, no secret logs |
| FAS-13 | Desktop real consumer or Vaadin Playwright actual application services, as applicable |
| FAS-14 | Fresh exact-SHA evidence, deterministic provenance, required jobs noncancelled; explicit attempt history |

## 2. Cross-domain actual GAZ scenarios

| ID | Acceptance | Phase |
|---|---|---|
| DS-G01 | Fresh compose + migrations + bootstrap without default passwords; actual HTTPS and health | A |
| DS-G02 | Desktop login, wrong password, expiry, re-login, logout/revoke, blocked user/password change, no credential logs | A |
| DS-G03 | Vaadin native same-origin login with CSRF, cookie flags, fixation protection, cross-site rejection, cookie rejected by Desktop REST, Playwright login/logout | A |
| DS-G04 | Tenant/project isolation across session, catalog, tasks, source, grants, receipts, review | A |
| DS-G05 | Taxonomy/profile publish, stale context, typed attributes and stable category IDs, re-review | A |
| DS-G06 | Concurrent claim/renew/release, stale ETag, expiry and revoked membership at complete | A |
| DS-G07 | SERVER_IMAGE end-to-end real Desktop → server → RustFS → PostgreSQL → reviewer | A |
| DS-G08 | SERVER_VIDEO end-to-end bounded video, verified PTS/frame identity | A |
| DS-G09 | LOCAL_IMAGE end-to-end with authorised intake and source receipt; REQUIRED/OPTIONAL/DERIVED_ONLY branches | A |
| DS-G10 | LOCAL_VIDEO end-to-end bounded video and frame lineage | A |
| DS-G11 | Wrong size/hash/media, untrusted URL, expired grant, traversal, symlink, duplicate JSON/path, rehashed semantic tamper | A |
| DS-G12 | Canonical reservation duplicate/conflict/expiry, wrong source/lease/context, two clients revision race | A |
| DS-G13 | Lost response before/after object copy/DB commit, same key same receipt, different digest 409, crash/restart, orphan cleanup | A |
| DS-G14 | COCO independent consumer RLE/holes/components/polygons/bbox/area/category and exact file/manifest SHA; no false receipt | A |
| DS-G15 | AI proposal DRAFT cannot export; local approval not server approval; reviewer cannot self-review, rework new revision, old immutable | A |
| DS-G16 | Real Web admin/catalog/tasks/review overlay/decision, permissions, negative and stale UI states | A |
| DS-G17 | Bounded resource limits, backup/restore exact refs, health/audit/monitoring, secret redaction | A |
| DS-G18 | Multipart large video/Range resume/abort, expired grant, verified parts, bounded heap | B |
| DS-G19 | SARA fixed dimensions, original provenance/replay, topology/object preservation, coverage review, approved parent + TRAIN only; four origins | B |
| DS-G20 | Dataset group transitive isolation, exact approved snapshots, split/duplicate leakage, independent consumer; quarantine/revoke eligibility | B |
| DS-G21 | Actual Desktop SARA and Web dataset flow; no unapproved training material; fresh compatibility matrix | B |
| DS-G22 | Training adapter actual materialization/metrics/model artifact hash and independent holdout, job idempotency | P1 |

Server integration is not a substitute for Desktop standalone 432 visual checks, physical UAT and 100-image pilot. Keep negative autonomous ML Quality Gate visible. Distinguish synthetic fixture, actual runtime, physical and production data. Production HOLD until applicable A/B evidence + physical/pilot + deployment/security/rights decision.

## 3. Increment roadmap

| Increment | Deliverable | Status |
|---|---|---|
| R0.1 | Revised TZ | AUTHORED |
| R0.2–R0.3 | Legacy static reuse matrix | AUTHORED / full license & qualification OPEN |
| R0.4–R0.5 | Built-in IAM/session contract | DESIGN |
| R0.6 | 27 current API reconciliation + proposed inventory | AUTHORED |
| R0.7 | Logical PostgreSQL model/ERD | DESIGN |
| R0.8 | 20 Web page groups | DESIGN |
| R0.9 | RustFS/storage contract | DESIGN |
| R0.10 | Domain state machines | DESIGN |
| R0.11 | FAS/GAZ matrix | AUTHORED |
| R0-FINAL | Owner review, formal versioned OpenAPI/metadata schema, DDL, exact dependency pins/license/limits, consumer fixture baseline | OPEN |
| R1 | New repo, Java/Vaadin/Compose CI foundation | NEXT after R0-FINAL |
| R2 | Built-in IAM + Project/Taxonomy/Profile | A |
| R3 | Source/Task/RustFS | A |
| R4 | Canonical identity + LIVE initialization | A |
| R5 | Submission/Validation/Receipt | A |
| R6 | Independent Review/Rework + Vaadin administrative flows | A |
| R6-RQ | Four-origin actual Base Exchange and A qualification | A |
| R7 | Group/SARA/Dataset + large video | B |
| R8 | Actual cross-repo LIVE qualification, physical UAT and pilot | B |
| R9 | Training Factory integration | P1 |

Release evidence: immutable commit SHA, workflow run/attempt/job IDs, artifact digest, exact required suite inventory and expected counts, actual PG/RustFS/HTTPS configuration with redacted version fingerprints, no hidden skipped/cancelled required jobs. For rerun preserve attempt provenance; no mixing SHA. Contract changes require coordinated version + cross-repo admission, not blanket green from mocks. R0 documents do not mark server code, tests, installer, or runtime delivered.

## 4. R0.1 additional negative/consistency controls (refinement of existing scope)

| ID | Required evidence | Phase |
|---|---|---|
| DS-G23 | Platform bootstrap, tenant admin assignment/revoke, last-admin invariant, project role delegation, no self-escalation, scoped session revoke and effective permission preview | A |
| DS-G24 | Version header missing/unsupported, strict DTO parity, no legacy auto fallback, explicit tenant login, CSRF pre/post-auth and channel mismatch | A |
| DS-G25 | Same lease generation renewed during validation, assignment/revoke/cancel/expiry race, one durable job, 202 VERIFYING not receipt, final session checks | A |
| DS-G26 | Local authorised intake with no preexisting source, reference-only zero-byte receipt, updated task revision, unavailable original clearly marked; deny replay-required eligibility | A |
| DS-G27 | Manager inbox vs own history, immutable review revoke, source quarantine, prior grant expiry caveat, no new grants/commit after revoke | A |
| DS-G28 | Review/source revoke vs READY and new dataset grants, transitive dependent quarantine, no immutable manifest change | B |

These six cases refine already-required IAM/transfer/review/dataset behavior; no new product area. Total 28 GAZ: A 22, B 5, P1 1. Every API row in traceability JSON links at least one DS-F, DS-G and permission policy; all 16 requirements (P1 training explicitly deferred from API inventory) and WEB groups traced. Static checks do not prove actual behavior; use per-operation FAS 14 controls and explicit N/A rationale.

## 5. R0-FINAL readiness gates

| Gate | Exit evidence | Status |
|---|---|---|
| DF-01 | Owner decisions incl A/B scope, fixed role templates, local session, limits and retention | OPEN |
| DF-02 | Exact operation inventory and permissions/lifecycle/channel matrix, no orphan Web action | DESIGN REVIEWED |
| DF-03 | Formal versioned OpenAPI and strict metadata/receipt/auth/error DTO, generated contract fixtures | OPEN |
| DF-04 | Physical PostgreSQL DDL/Liquibase, FK/unique/index/state and transaction design | OPEN |
| DF-05 | Golden Java/Python Desktop wire and COCO vectors + Vaadin Java command parity, negative fixtures | OPEN |
| DF-06 | Selected dependency/runtime versions, licenses, supported security baseline, reproducible Compose design | OPEN |
| DF-07 | RustFS staging/protected publication and validator isolation protocol, resource limits and recovery design | OPEN |
| DF-08 | Legacy reuse provenance/qualification plan; full candidate review before code transfer | OPEN |
| DF-09 | Static requirement/API/page/GAZ trace coverage, no duplicate method+path/ID; explicit deferred P1 | DESIGN CHECKED |
| DF-10 | Owner review of residual risk and freeze commit; no runtime PASS claim | OPEN |

R0.1 consistency revision is not R0-FINAL. No formal OpenAPI/DDL implementation yet. Quality rules prohibit claiming FAS accepted from authored documentation or fixture-only test. Actual CI at this docs-only SHA may rerun existing Desktop jobs; old PASS pertains to old SHA. Do not use known autonomous ML FAIL as technical server blocker, nor suppress it.

R0.1 post-commit reconciliation: candidate role-to-permission matrix added, all operation permission identifiers resolve, Web pages link only WEB/BOTH channels and no A page depends on B operation. This does not qualify actual role enforcement; DF-02 remains DESIGN REVIEWED and DF-03/04/05 remain OPEN.

## R0.2 ML audit refinements (existing scenario IDs)

DS-G06/25: Web manager claim/renew/release SOURCE_IMPORT only; reject manager annotation claim and Desktop server-import claim. One task has one source version and one accepted canonical submission per review cycle; multiple frames require distinct tasks; rework new revision. DS-G07/08: actual Web server original ingest with verified bytes and completed import task before Desktop retrieval. DS-G09/10/26: local intake remains open after source receipt; reference-only zero files; original source never falsely marked verified. DS-G13/25: historical status and duplicate committed result after lease expiry, current scope required; job actor bound to submission and session. DS-G15: PENDING_REVIEW version zero, decision versions positive. DS-G04/23: admin without project role can obtain empty authorized list, never project context. All actual tests OPEN.

## Vaadin qualification amendment

FAS/GAZ cover all 79 retained platform REST candidates and 70 Vaadin actions. 31 Desktop routes require exact Desktop consumer qualification; remaining 48 require consumer mapping, auth and contract tests before admission or explicitly approved disposition. Vaadin native security actions are tested independently; no automatic deletion of API-29/30. Consumer parity is language-specific, not limited to Java/Python if an actual consumer uses another stack. DS-G03/24 qualify channel isolation, session fixation, CSRF, expiry/revoke; DS-G16/27 actual Vaadin workflows and streaming/overlay. DF-03/05/06 OPEN. Consumer mapping added as explicit freeze gate, unknown consumers block route retirement. No actual tests claimed.

## Annotation Studio consumer baseline R0.3 (2026-12-15)

[Exact consumer lock](../contracts/annotation-studio-consumer-baseline-r0.3.json) and [audit](../reviews/data-server-v1.0-annotation-consumer-r0.3.md) pin actual 27 adapter operations / 42 schemas at f64feb2e0125126e25a52f28391f5597f451ecc2. The 31-operation / 68-schema target has 22 shared operations, 5 existing operations outside subset (retained in 79 platform candidates) and 9 new candidate operations. No silent removal or claim of compatibility. CC-01..16 must be resolved before target LIVE freeze; explicit per-operation consumer disposition, one canonical platform contract + generated channel projection, Java/Jackson/Python paired fixtures and actual wire evidence. Current fixture OpenAPI, Python runtime and package schemas unchanged.

## R0.3-TAX — Project Classifier Management

[Normative classifier candidate](../specs/data-server-v1.0-project-classifier-r0.3.md) and [consumer snapshot schema](../contracts/project-taxonomy-snapshot-1.schema.json) supersede earlier simplified Category/AttributeDefinition/TaxonomyDraft designs. One effective project taxonomy, exact v1 snapshot, MATERIAL/INSTANCE/BOTH, nullable COCO, typed attributes ENUM/BOOL/INT/DECIMAL/TEXT, material rules and guidelines. Existing 79 platform / 31 Desktop operations and 53-table candidate retained. API-03/50/51/52 and WEB-09 use this contract; DS-G05 expanded. Metadata wire classification and actual Java/Python/PostgreSQL/Vaadin qualification OPEN. No Desktop runtime or fixture change.

## Category code consumer decision (R0.3-MAT-CODE)

[Category code contract](data-server-v1.0-category-code-contract.md) defines stable technical `category_code` as the target Studio annotation wire identifier, scoped to the exact project taxonomy; COCO `category_id` remains numeric. Existing v1 taxonomy snapshot, annotation schema, pinned consumer and runtime remain unchanged until explicit versioned migration. MAT must qualify materialCategoryCodes, instance code resolution, typed attributes and independent COCO parity. No new API or table.


## R0.6 — ML Data Factory v1.1 workflow baseline (2026-12-15)

[Consolidated R0.6 specification](data-factory-v1.1-r0.6.md) refines work identity/cycles/attempts, independent claim/decision, status projection, mlH915, Java/Vaadin/PostgreSQL and business acceptance. Candidate pending owner/DF-03/DF-04 freeze; historical r0.4 OpenAPI/DDL and desktop runtime unchanged.

Additional planned DS-G29..42: [R0.6 business acceptance vectors](../contracts/examples/data-factory-r06-business-acceptance.json). Do not count as runtime PASS.
