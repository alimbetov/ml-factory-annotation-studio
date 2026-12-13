# R3D proposed canonical identity allocation — review required

Status: PROPOSED, not an approved extension to the 26-operation OpenAPI draft.
The existing exchange contract requires an authoritative source ID, canonical
image identity and annotation revision, but currently has no pre-package
canonical identity allocation route. A local UUID, MOCK receipt, or content
hash is not server authorization.

## Ownership and proposed route

In separate ml-factory-data-server, Spring Boot owns assignment, tenant,
source/group, taxonomy, canonical identity and annotation revision allocation.
Propose POST /v1/assets/{assetId}/canonical-reservations with Idempotency-Key
and If-Match task/lease ETag. This is a proposed 27th operation, not currently
added to OpenAPI or callable by Desktop.

Request must bind contextVersion, sourceVersion, sourceSha256, taskId, expected
task revision, active lease, sourceOrigin, canonical SHA256/size/dimensions,
preparation profile/version/hash and replay lineage, exact taxonomy identity,
client canonical correlation ID, expected annotation revision. For video also
bind stream index, verified PTS/time base, decoded frame index/hash and
extraction profile. Local origins first require authorized source-registration
receipt or explicitly supported reference-only policy; do not invent a source.

Response must echo exact request scope and immutable identity, allocate
canonical imageId/imageVersion, annotationId and reserved annotationRevision,
bind groupId and allocation ID. Reservation is not a registered image,
approved annotation or training admission. Server rejects conflicts, revoked
capabilities, expired lease, context drift and repeated key with different
payload. Same key and same intent returns same allocation.

## Persistence and packaging

Store mapping between local asset/revision and server allocated identities in
same local transaction as immutable binding, then validate again before
freezing package. Stage canonical PNG, annotation JSON, COCO, metadata,
taxonomy, QC, manifest and checksums, using server IDs, immutable byte hashes
and UNASSIGNED split. Reconcile receipt after complete; no client-side
promotion to APPROVED. Independent server validates geometry, lineage,
permissions, package hashes and exact reserved identities. Local preflight is
not independent reviewer approval.

Current Studio initializes a demo asset and has MOCK-specific taxonomy binding,
QC and submission paths. A clean LIVE initialization mode, mode-bound database
metadata, explicit live taxonomy admission and negative tests against legacy
launch/reopen are required before opening Studio on a LIVE directory. Do not
remove the demo seed or relax MOCK checks globally.

## Reference server acceptance

Separate engineering reference server: Spring Boot + Spring Security resource
server, PostgreSQL/Flyway, RustFS signed URL adapter, Keycloak public client
with loopback PKCE. Use synthetic data and isolated test credentials; actual
TLS/JWT, CAS, idempotency, storage integrity and review/reconciliation.
Do not claim server qualification from a Python fixture. Freeze proposed
canonical allocation semantics with server owner before generating client/server
code. Four-origin E2E: SERVER_IMAGE, SERVER_VIDEO, LOCAL_IMAGE, LOCAL_VIDEO;
include invalid scope, lease expiry, stale taxonomy, unknown complete,
retry and duplicate receipt tests. Production credentials and deployment are
outside this reference contract.
