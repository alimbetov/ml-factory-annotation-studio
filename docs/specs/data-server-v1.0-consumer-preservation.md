# MLF-DS-GAZ-DESIGN-R0.2 — Consumer preservation decision

Date: 2026-12-15. Parent 4932cd372df999a40c53d8c7a3551d1128303696. Owner reminder: the platform has consumers; changing Web UI to Vaadin must not remove their contracts. This supersedes the previous proposed 79→31 mandatory platform REST reduction. Status: DESIGN / CONSUMER INVENTORY OPEN / NOT DEPLOYED.

## Scope

- All 79 platform REST candidates, 69 paths and 123 named schemas retained. No endpoint removed merely because Vaadin calls local Java services.
- Annotation Studio uses the 31-operation proposed subset (27 A, 4 B), distinct from existing 27-operation fixture.
- Vaadin uses shared application services (68 actions plus native login/CSRF actions), not mandatory browser loopback REST; all 20 page groups retained.
- Training Server and independent validation worker planned; their actual contracts and authentication still OPEN. No invented deployment or implementation. Other consumers exist according to owner reminder; exact identities, repositories, versions, routes and auth not supplied here, no assumption all 79 have verified consumers.
- 48 remaining REST candidates retained pending mapping, including API-29/30 historical Web auth candidate routes. Retention is not permission to expose a route, and not proof every candidate is needed. No automatic browser cookie auth or broader bearer privileges. Full OpenAPI auth schemes/adapter labels remain provisional until per-consumer review. No service-account implementation or new auth route added in this commit.

## Admission rule

Consumer inventory per operation: consumer ID/repository, exact commit/version, method/path, request/response/error schema, auth mode and credential lifecycle, scope/permissions, idempotency/lease/retry requirements, phase, evidence test, deprecation impact. Unknown status OPEN, never inferred unused. Any retirement/narrowing requires actual dependency review, compatibility/migration plan and explicit owner approval. Vaadin and REST share the same business service authority and invariants, no duplicated validation or direct DB bypass.

FAS/GAZ evidence per applicable consumer, exact producer/consumer SHA and actual wire tests. Independent validator protocol and training interface separately qualify. No assumption that worker uses public HTTP if it does not require it. No change to existing Desktop runtime/fixture, schema DDL, 44 policies or 28 GAZ. Design Freeze remains OPEN.

[Machine-readable consumer inventory](../contracts/data-server-v1.0-consumer-inventory.json) · [Full platform OpenAPI](../contracts/data-server-v1.0-openapi-r0.2.json) · [Desktop subset](../contracts/data-server-v1.0-desktop-openapi-r0.2.json).

## Annotation Studio consumer baseline R0.3 (2026-12-15)

[Exact consumer lock](../contracts/annotation-studio-consumer-baseline-r0.3.json) and [audit](../reviews/data-server-v1.0-annotation-consumer-r0.3.md) pin actual 27 adapter operations / 42 schemas at f64feb2e0125126e25a52f28391f5597f451ecc2. The 31-operation / 68-schema target has 22 shared operations, 5 existing operations outside subset (retained in 79 platform candidates) and 9 new candidate operations. No silent removal or claim of compatibility. CC-01..16 must be resolved before target LIVE freeze; explicit per-operation consumer disposition, one canonical platform contract + generated channel projection, Java/Jackson/Python paired fixtures and actual wire evidence. Current fixture OpenAPI, Python runtime and package schemas unchanged.
