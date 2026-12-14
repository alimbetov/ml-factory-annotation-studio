# Data Server v1.0 — FAS / GAZ qualification and implementation plan

Status: design acceptance plan, all actual server gates OPEN. Baseline df9c72efdfc13ba8949b2ee20e3be2d073d438bf. [Specification](data-server-v1.0.md), [Desktop alignment](annotation-studio-v1.8-data-server-alignment.md), [API inventory](../contracts/data-server-v1.0-api-design.md), [Domain model](data-server-v1.0-domain-model.md).

## 1. Per-operation FAS

Each frozen operationId is entered in a machine-readable acceptance registry with owner module, phase, contract version, method/path, positive/negative scenarios, evidence refs, exact backend+desktop+frontend SHA, run/attempt/job/artifact IDs, skip reason if applicable. Every control PASS or explicitly justified N/A (not silently omitted); missing evidence OPEN. No percentage inferred from authored tests.
| ID | Required proof |
|---|---|
| FAS-01 | Formal OpenAPI + Java/Jackson/Python/TypeScript DTO parity including nullability, unknown fields, strict JSON, errors |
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
| FAS-13 | Desktop real consumer or Web Playwright actual backend, as applicable |
| FAS-14 | Fresh exact-SHA evidence, deterministic provenance, required jobs noncancelled; explicit attempt history |

## 2. Cross-domain actual GAZ scenarios

| ID | Acceptance | Phase |
|---|---|---|
| DS-G01 | Fresh compose + migrations + bootstrap without default passwords; actual HTTPS and health | A |
| DS-G02 | Desktop login, wrong password, expiry, re-login, logout/revoke, blocked user/password change, no credential logs | A |
| DS-G03 | Web same-origin login with CSRF, cookie flags, cross-site rejection, mixed credentials rejected, Playwright login/logout | A |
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
| R1 | New repo, Java/React/Compose CI foundation | NEXT after R0-FINAL |
| R2 | Built-in IAM + Project/Taxonomy/Profile | A |
| R3 | Source/Task/RustFS | A |
| R4 | Canonical identity + LIVE initialization | A |
| R5 | Submission/Validation/Receipt | A |
| R6 | Independent Review/Rework + React administrative flows | A |
| R6-RQ | Four-origin actual Base Exchange and A qualification | A |
| R7 | Group/SARA/Dataset + large video | B |
| R8 | Actual cross-repo LIVE qualification, physical UAT and pilot | B |
| R9 | Training Factory integration | P1 |

Release evidence: immutable commit SHA, workflow run/attempt/job IDs, artifact digest, exact required suite inventory and expected counts, actual PG/RustFS/HTTPS configuration with redacted version fingerprints, no hidden skipped/cancelled required jobs. For rerun preserve attempt provenance; no mixing SHA. Contract changes require coordinated version + cross-repo admission, not blanket green from mocks. R0 documents do not mark server code, tests, installer, or runtime delivered.
