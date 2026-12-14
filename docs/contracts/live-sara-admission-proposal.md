# LIVE SARA admission — proposal / integration HOLD

Related: live-exchange-contract-v1.6.md, openapi-v1.json.
This document does not activate a new wire version or change deployed endpoints.

Repository discovery: the accessible legacy Java projects MlappApplication
and ml-managment have basic file/category/image/marker controllers. The
inspected main-branch routes (/files, /minio, /categories, /api/images,
 /api/classifier, /api/marker) do not establish the v1.6 authority contract.
No deployed target, scoped test identity or compatible authority was verified.
Do not modify those legacy repositories without choosing a target explicitly.

## Required server acceptance
1. Verify server/tenant/project/user, task/lease and exact context/taxonomy/profile.
2. Verify immutable original bytes (or reject when reproducibility is unavailable),
   source version and canonical base identity; for video verify frame PTS.
3. Require independently APPROVED base revision and authoritative TRAIN group
   assignment before derivative upload/publication, per v1.6 sections 6 and 9.
4. Negotiate explicit supported SARA contract and semantic metadata version.
   Do not reinterpret MOCK v8 or accept arbitrary client-asserted lineage.
5. Verify base receipt, source ROI, exact fixed dimensions, transformation recipe,
   generated image/mask replay, final reviewed geometry, COCO raster, semantic
   attributes, all object preservation and coverage-review evidence.
6. Persist immutable protected RustFS objects and atomically commit authoritative
   receipt/metadata in PostgreSQL with stable idempotency key and digest.
7. Separate technical receipt, reviewer approval, dataset snapshot and training
   eligibility. No VAL/TEST derivatives. No server-assigned split from client.
8. Demonstrate actual HTTPS/OIDC, scoped access, fresh context, mismatched hashes,
   foreign receipt, stale base, expired lease, lost response, retry, immutable
   object publication and four-origin E2E against the real deployment.

Client draft transport remains base-only and blocks known derivative/MOCK
markers both at stage and retry. Absence of a marker is not proof of provenance;
server-side enforcement is mandatory. LIVE integration status: OPEN.

## Domain pilot
Use authorized reviewed real observations, source rights, taxonomy and the
actual independent observation grouping manifest. Set dataset size/split and
evaluation criteria with domain owner; avoid fabricated ground truth or
cross-split source/subject leakage. Qualify the actual model adapter and report
per-class and per-observation metrics on untouched validation/test. The
single-source mechanical public-image pilot is explicitly not that evidence.
