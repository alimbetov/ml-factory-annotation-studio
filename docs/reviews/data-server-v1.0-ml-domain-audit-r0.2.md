# MLF-DS-GAZ-DESIGN-R0.2 — ML domain boundary audit

Date: 2026-12-15. Audited exact parent 65e61aa3435353458a4c30e1079ed542b8a2926c. Scope: 12 existing design artifacts including SQL, schema inventory, OpenAPI, traceability and specifications. Literal scan for unrelated CRM/RM/commerce/sales/customer/invoice/warehouse/subscription/marketing terms yielded zero matches in inspected documents. This is a bounded static review, not proof of semantic completeness or whole-repository scanning. Only ML Data Factory is in scope.

## Corrections

| ID | Finding | Resolution |
|---|---|---|
| ML-A01 | Manager could register server source but could not claim lease | SOURCE_IMPORT subtype, Web-only manager predicate and BOTH transport for lease endpoints |
| ML-A02 | Per-image submission closed a potentially multi-source task | One source/version per task, one canonical accepted submission per review cycle, explicit multi-frame tasks |
| ML-A03 | Status polling tied to write permission/lease | API-20 SUBMISSION_READ_OWN; API-14 scoped historical read; committed replay distinct from mutation |
| ML-A04 | Empty projects list conflicted with role predicate | API-02 available to active users, scoped list only; API-03 project role required |
| ML-A05 | Pending review required positive revision before any decision | PENDING_REVIEW=0, decisions >=1 |
| ML-A06 | Source registration receipt and declared metadata missing in DDL | Persist metadata, receipt id/time/revision; exact verified/raw file count and server origin uploaded only |
| ML-A07 | Validation job could reference another user's session in same tenant | Composite actor/session/submission FK |

## Table classification (actual 53-table candidate)

| Domain | Tables | Count |
|---|---|---:|
| IAM | iam_tenant, iam_user, iam_role, iam_permission, iam_role_permission, iam_tenant_member, iam_tenant_member_role, iam_platform_admin, iam_session, iam_login_attempt, iam_project_member, iam_project_member_role | 12 |
| Project / configuration | project, taxonomy_version, taxonomy_category, taxonomy_attribute, profile_version, project_context_version, project_context_profile, project_current_context | 8 |
| Source / grouping | source_asset, source_version, source_registration, observation_group, group_assignment | 5 |
| Task | task, task_source, task_lease | 3 |
| Preparation / canonical | video_frame, preparation_run, canonical_image, canonical_version, canonical_reservation | 5 |
| Annotation | annotation, annotation_revision, annotation_instance | 3 |
| Storage / upload | stored_object, upload_session, upload_file, upload_part | 4 |
| Submission / review | submission, submission_receipt, review_decision | 3 |
| Validation | validation_report, validation_job | 2 |
| SARA / datasets | augmentation_run, dataset, dataset_version, dataset_item, dataset_quality | 5 |
| Infrastructure | idempotency_record, audit_event, reconciliation_job | 3 |
| Total | | 53 |

No arbitrary 32/40-table target. Candidates strictly needed only for B (upload_part, group_assignment, augmentation_run, dataset, dataset_version, dataset_item, dataset_quality) should be evaluated for phased migrations rather than deployed automatically in A. Source grouping observation_group already required for lineage in A. Static role seed tables and exact version/receipt tables are deliberate; evaluate their simplification only against audit/consistency/security guarantees. No donor DB copy or production migration.

## Remaining blockers

Design freeze remains OPEN: R0.2C semantic metadata schema, golden Java/Python/TS fixtures, independent COCO/SARA validation protocol, official OpenAPI validator, PostgreSQL/Liquibase execution and concurrency, dependency/license pins, tenant bootstrap/initial admin workflow, exact SARA and multipart semantics, physical phased migration and immutable state guards. No actual runtime qualification, no changes to existing Desktop contract, code, algorithms, or production approval. Proposed task granularity and SOURCE_IMPORT subtype need owner review at freeze. Scope not expanded outside ML.
