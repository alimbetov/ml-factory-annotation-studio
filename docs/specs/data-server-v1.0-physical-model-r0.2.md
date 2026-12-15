# R0.2D/E/F — Physical PostgreSQL model candidate

[Liquibase master](../contracts/data-server-r0.2/db/changelog-master.yaml), [SQL](../contracts/data-server-r0.2/db/001-schema.sql), [inventory](../contracts/data-server-r0.2/db/schema-inventory.json). 53 physical tables, 19 explicit indexes, 14 immutable-record triggers. No P1 training tables. PostgreSQL 15+ syntax candidate; actual version pin, Liquibase execution, migration rollback/recovery and concurrent PostgreSQL tests OPEN. This is design DDL, not installed schema.

## Physical boundaries

All project aggregates use composite PK (tenant_id,project_id,id), scoped FK to project, and compound FK to related objects where present. Tenant aggregate PK includes tenant_id, and IAM membership/session constraints bind tenant + user. Stable public IDs are generated server-side UUIDs (reserved identity rows predate published rows), not client-provided authority. Revision domain safe JSON integer, PTS bigint with decimal-string wire encoding, digest lowercase hex. exact_utf8 bytea preserves hashes; JSONB is parsed metadata, never source of exact manifest hash.

Partial unique active lease index guards one generation per task; expiry must be explicitly transitioned under lock before issuing new generation. Group active assignment unique. Idempotency separate tenant/project partial unique indexes avoid NULL uniqueness ambiguity; tombstones and receipt recovery application policy. Source verification and object presence consistent; review author != reviewer SQL check; accepted receipt unique per submission and exact annotation revision; dataset item pinned approval and group/split; SARA TRAIN-only constraint. These do not prove current eligibility or permission: final transaction checks latest review/source/group/session state and rights. Never rely on FK to historical APPROVED row as proof of current approval.

## Remaining DDL / service enforcement

- SQL is initial candidate, not complete state-machine enforcement: add tested guarded transitions, immutable columns on mixed payload/state rows, dataset membership freeze, profile/taxonomy draft immutability, source/canonical exact object digest/size checks, review revocation and current eligibility projection.
- Source registration reservation is physical table distinct from registered source version. Upload session links either source registration or submission. Verify actor consistency, exact reserved identities, source/group and task binding in transaction. Reservation UUID allocation and consumed state must be checked against published rows.
- Validation report subject is a polymorphic reference; enforce exact input digest and typed subject linkage in service or replace with typed FK relations at freeze. Dataset/review/quarantine races require actual lock ordering. No cross-tenant global user lookups through API.
- Large-video multipart details, dataset group transitive links/merges, SARA base/derived dimension equality and replay, storage protected object publication and rights must be qualified independently. Application service permissions and DB restricted runtime account still required; DDL does not implement RLS.
- Source registration and validator jobs need final exact mapping for source vs submission async execution, durable worker fencing and retries. Validation job uses unique submission and initiating session; actual atomic job claim/lease protocol remains pending.
- Liquibase baseline contains no destructive rollback. Test fresh installation and restoration of consistent DB+RustFS snapshot before approval. Do not apply to donor DB or production. No generated ORM entities, no secret/account seed.

## Physical ERD (core references)

```mermaid
erDiagram
 IAM_TENANT ||--o{ IAM_TENANT_MEMBER : scope
 IAM_USER ||--o{ IAM_TENANT_MEMBER : identity
 IAM_TENANT_MEMBER ||--o{ IAM_SESSION : authenticates
 IAM_TENANT ||--o{ PROJECT : owns
 PROJECT ||--o{ IAM_PROJECT_MEMBER : authorizes
 PROJECT ||--o{ PROJECT_CONTEXT_VERSION : versions
 PROJECT_CONTEXT_VERSION ||--o{ TASK : pins
 TASK ||--o{ TASK_LEASE : generation
 TASK_LEASE ||--o{ SOURCE_REGISTRATION : owns
 SOURCE_ASSET ||--o{ SOURCE_VERSION : immutable
 SOURCE_VERSION ||--o{ VIDEO_FRAME : extracts
 SOURCE_VERSION ||--o{ PREPARATION_RUN : derives
 SOURCE_ASSET ||--o{ CANONICAL_IMAGE : owns
 CANONICAL_IMAGE ||--o{ CANONICAL_VERSION : versions
 PREPARATION_RUN ||--o{ CANONICAL_VERSION : recipe
 TASK_LEASE ||--o{ CANONICAL_RESERVATION : owns
 CANONICAL_RESERVATION ||--o| SUBMISSION : freezes
 SUBMISSION ||--o| VALIDATION_JOB : verifies
 SUBMISSION ||--o| SUBMISSION_RECEIPT : commits
 CANONICAL_VERSION ||--o{ ANNOTATION_REVISION : geometry
 ANNOTATION_REVISION ||--o{ ANNOTATION_INSTANCE : contains
 SUBMISSION_RECEIPT ||--o{ REVIEW_DECISION : reviews
 OBSERVATION_GROUP ||--o{ GROUP_ASSIGNMENT : split
 DATASET ||--o{ DATASET_VERSION : snapshots
 DATASET_VERSION ||--o{ DATASET_ITEM : includes
 REVIEW_DECISION ||--o{ DATASET_ITEM : pins
 GROUP_ASSIGNMENT ||--o{ DATASET_ITEM : split
```

## R0.2 ML-domain audit correction

53 tables retained, no P1 training tables and no unrelated business domains. Task kind SOURCE_IMPORT is a specialized ML source intake subtype, not an additional aggregate; task_source now unique per task. Added stable source registration receipt fields and verified manager/server-origin guard. Validation job actor binds by composite FKs to same submission actor and session user; still requires active membership/session at commit. Historical receipt immutability, exact source linkage, one canonical commit per task review cycle and source import completion must be enforced in transaction. The initial SQL remains unapplied and unqualified; no table-count reduction assumed. P0-A/B dependency split remains a later migration design task.

## Vaadin session design

No schema/table reduction or expansion from Web technology change. Existing WEB/DESKTOP client_type in iam_session supports native WEB session registry with server-side binding credential hash; REST bearer filter only accepts DESKTOP. Framework session storage and lifecycle adapter must be qualified; no new mandatory session store, no Redis. See [architecture decision](data-server-v1.0-vaadin-architecture.md).

## R0.3-TAX — Project Classifier Management

[Normative classifier candidate](../specs/data-server-v1.0-project-classifier-r0.3.md) and [consumer snapshot schema](../contracts/project-taxonomy-snapshot-1.schema.json) supersede earlier simplified Category/AttributeDefinition/TaxonomyDraft designs. One effective project taxonomy, exact v1 snapshot, MATERIAL/INSTANCE/BOTH, nullable COCO, typed attributes ENUM/BOOL/INT/DECIMAL/TEXT, material rules and guidelines. Existing 79 platform / 31 Desktop operations and 53-table candidate retained. API-03/50/51/52 and WEB-09 use this contract; DS-G05 expanded. Metadata wire classification and actual Java/Python/PostgreSQL/Vaadin qualification OPEN. No Desktop runtime or fixture change.

## R0.3-TAX numeric classifier repair

Restored the SQL candidate from the pre-taxonomy fc621766 baseline and reapplied taxonomy changes using literal replacements. Prior generated SQL had malformed CHECK literals, duplicated fragments and missing projection columns. New code varchar(9), ASCII nine digits, reserved zero segments and root/parent check; publish trigger checks immediate parent prefix and preserves historical stable ID/code/COCO/scope and retirement. category_title maps to taxonomy_category.name; no duplicate column. Existing 53 tables, 125 FK clauses statically checked for source/target columns and target key presence. Full PostgreSQL/Liquibase execution, concurrency, service-level semantic validation and publish authority remain OPEN. Historical consumer snapshots unchanged. No database executed or deployed.
