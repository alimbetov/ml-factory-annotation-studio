# ML Data Factory v1.0 — Project Work Registry & mlH915 bootstrap R0.5

Дата: 2026-12-15. Статус: DESIGN CANDIDATE / IMPLEMENTATION OPEN. Owner direction: Java + Vaadin + PostgreSQL; users, roles, projects, classifier and file work status.
Baseline: 108c9470080cb88cdef253b776ad5acdb53ffbc4. Applies to Data Server and Annotation Studio integration; no Desktop runtime or historic contract mutation.

## 1. Stack and authority

Java 21, Spring Boot, Vaadin Flow, Spring MVC/Security, PostgreSQL, Liquibase, RustFS/S3, Docker Compose. Exact dependency versions remain R0-FINAL. Server is sole authority for IAM, project context, files, tasks, receipt, review and dataset admission. Vaadin and REST reuse application services, no internal HTTP loopback. Desktop uses only scoped HTTPS REST, local SQLite/outbox and local AI. No direct DB access. Built-in opaque session auth remains canonical, no new OIDC requirement.

## 2. IAM, project and classifier seed

Reuse six existing roles: PLATFORM_ADMIN (service tenant only), TENANT_ADMIN, PROJECT_MANAGER (Team Lead management), ANNOTATOR, REVIEWER, ML_ENGINEER. Team Lead is a UI title, not a seventh role; if the same employee must review, explicitly grant REVIEWER in that project, never own revision. Tenant/project memberships, revocation, independent review and resource predicates follow existing rolePolicy. No password defaults or credential hashes in fixtures. First administrator via secure bootstrap, then admin-provisioned accounts with forced credential change. Demo fixture only under explicit dev/test profile, transactional idempotent import by natural key; conflict with existing content fails, no overwrite. Never execute in production.

[Demo seed](../contracts/examples/data-factory-r05-demo-seed.json): eight user descriptors, six role templates, two projects, ten categories copied from the current default mlH915 MOCK content. Server assigns UUIDs and adds actual projectId to each v2 snapshot at provisioning; codeProfile must match registry. Same code in different projects is distinct. Seed taxonomy is illustrative, not expert diagnosis. Publish only via taxonomy service, exact bytes/digest; immutable historical versions. H9_333_V1 only; H9_2223/H12/H15 reserved. Business wire category_code string, category_title exact snapshot name; COCO category_id integer derived from code for assignable INSTANCE/BOTH. Internal category IDs remain stable, not business wire keys. Retired classes retain published identity; cannot silently change scope/assignability to destroy existing ID.

## 3. File and work status registry

No giant mutable metadata table, no duplicate lifecycle authority. Reuse source_asset/source_version/stored_object, task/task_source/task_lease, canonical_reservation/canonical_image/canonical_version, annotation/annotation_revision/annotation_instance, submission/submission_receipt, review_decision, augmentation_run, dataset_item, audit_event. File registry is one source version per row; work registry is one stable server work per task (taskId as proposed server-side stable workId within serverInstanceId+tenantId+projectId). Each prepared canonical image or SARA output has its own task/work identity; one source may yield many tasks (video frames and ROIs), rework remains same logical work, new annotation revision/submission/receipt. Task with no source yet is visible with null file fields. Source with no task visible in file registry, not fabricated work. Current MOCK UUIDv5(project,user,file) stays historic; LIVE explicit mapping returned by server, independent of annotator reassignment. Source filename/hash never identity.

Read-only projection candidate: [work status vocabulary](../contracts/examples/data-factory-r05-work-status.json). Query joins scoped composite keys; latest submission per task by server commit sequence/revision (define deterministic order; no wall-clock alone), exact receipt and latest review event. Preserve all historical revisions in drill-down. Current material eligibility computed from receipt, review, quarantine, rights, parent approval, group/split and dataset policy, not solely APPROVED. If multiple tasks use one source, aggregate counts per file rather than overwriting status.

Columns: tenantId, projectId, workId/taskId, sourceId, sourceVersion, sourceName, origin/mediaType, sizeBytes, sourceSha256, groupId, assigneeId, assignmentRevision, leaseOwner/expiry, contextVersion, taxonomyId/version/sha256/profileCode, canonicalImageId/version/sha256/width/height, annotationId/revision, submissionId/operationId/manifestSha256, receiptId/acceptedAt, reviewStatus/reviewRevision/reviewerId/reason/decidedAt, parentWorkId/baseRevision/SARA run, split, datasetEligibility, derived displayStatus, createdAt/updatedAt. Missing data stays null. File grants only via authorised endpoint, never expose object keys or credentials. Store typed status source rows, JSONB only for validated typed metadata and policy, immutable media bytes in RustFS. Optional local desktop progress is separately named lastReportedLocalStatus/observedAt, not trusted or required by P0; no invented server knowledge of local drafts.

## 4. Lifecycle and commands

Source registered -> task created -> assigned -> claimed -> submission staged/verifying -> accepted receipt -> pending review -> approved or changes requested/rejected. Accepted is transport validation, not approval. Rework preserves old receipt and creates next revision. Claim and decision CAS with independent reviewer; one winner, same-request replay idempotent, conflicting decision rejected. Revoke membership atomically invalidates leases/returns tasks, recheck scope in commit. Post-approval revoke/quarantine is new audit decision, old bytes immutable, exclude affected future datasets and flag existing dependent versions. Approved base only admits SARA with verified raw, TRAIN split, exact review/receipt and geometry; each derived output independently reviewed. Negative images explicitly confirmed, never infer from empty annotation. Group family split enforced server-side.

IN_REVIEW is present in MOCK but absent from current r0.4 LIVE review enum/claim operation; new versioned contract and persistence proposal required before implementation. Do not inject fields into strict existing DTOs. Work registry query/read by stable ID proposed for r0.5; current 79 platform/31 Desktop operations unchanged until versioned contract and consumer approval. Existing tasks/assets/submission history/review-material/decision endpoints remain; map before adding endpoints. Desktop local progress cannot be assumed without explicit reporting. No manual status PATCH.

## 5. Vaadin screens P0

IAM users/roles/memberships (tenant scoped), projects/context, taxonomy tree/version/diff/publish with code/title/COCO ID preview, source registry, Work Registry Grid with project/status/annotator/reviewer/file/type/period filters and cursor paging, assignment and review queue, receipt detail with image/COCO/metadata and immutable history, audit. Role/permission predicates enforced server-side, no UI-only authorization. Reviewer sees exact bytes/pinned taxonomy, own revision cannot be decided. ML engineer approved dataset only; no training jobs in P0.

## 6. Acceptance gates

R05.1 recover and independently execute PostgreSQL/Liquibase baseline; inspect duplicated DDL and malformed taxonomy_version CHECK in r0.4 candidate. No deploy until clean fresh install + integrity/migration tests.
R05.2 secure IAM bootstrap, fixed role seed and negative tenant/project/role tests.
R05.3 demo project/classifier seed, canonical H9 parser parity Java/Python/PostgreSQL, exact v2 hash, leading zeros, parent, retired identity.
R05.4 file/work read projection, null/one-to-many, stable IDs across reassign/rework, immutable history and filters.
R05.5 versioned OpenAPI/DTO and contract comparison including review claim and IN_REVIEW, no breaking r0.4.
R05.6 Vaadin actual browser acceptance of users/roles/projects/classifier/file/work/review.
R05.7 LIVE four origins and two-role review return/resubmit/approve with actual RustFS, PostgreSQL and Studio.
R05.8 concurrent claim/decide/revoke/submit, SARA exact-revision gate, quarantine/leakage.
R05.9 exact-SHA evidence and physical UAT; no production admission before gates.

## 7. Limitations

No Data Server implementation repository found in current accessible GitHub search. This increment creates normative design and demo seed assets only; no deployed users, PostgreSQL migrations, Vaadin app, LIVE endpoints or actual E2E. Existing SQL baseline is not executed. No change to desktop ML benchmarks, runtime, CI gate or feature freeze.


## R0.6 — ML Data Factory v1.1 workflow baseline (2026-12-15)

[Consolidated R0.6 specification](data-factory-v1.1-r0.6.md) refines work identity/cycles/attempts, independent claim/decision, status projection, mlH915, Java/Vaadin/PostgreSQL and business acceptance. Candidate pending owner/DF-03/DF-04 freeze; historical r0.4 OpenAPI/DDL and desktop runtime unchanged.
