# MLF-DS-GAZ-DESIGN-R0.1 — Specification consistency review

Date 2026-12-15. Parent 646efbe964767cf207c12df8dd9202052302fa46. Scope seven existing design docs; no runtime/OpenAPI/schema change. Status DOCUMENTATION RECONCILED / DESIGN FREEZE OPEN. Findings are static design defects, not actual production bugs.

| ID | Finding | Correction |
|---|---|---|
| C01 | Tenant creation authority absent and global user vs membership unclear | explicit platform bootstrap, tenant-scoped admin, last-admin/self-escalation constraints |
| C02 | Web user/session/role actions missing routes | tenant membership 2, admin sessions 2, permission preview 1 |
| C03 | Manager inbox conflated with own submission history | separate scoped inbox |
| C04 | Task cancellation and revocation actions unspecified | cancel, source quarantine, approval revoke |
| C05 | API version strategy undecided despite strict DTO | explicit proposed contract header, 406 and no downgrade |
| C06 | Optional tenant ambiguous login; password-change revoke inconsistent | explicit tenantCode; all sessions revoked; channel/CSRF rules |
| C07 | Lease renewal counter could invalidate canonical reservation | separate lease generation, lease revision and assignment revision |
| C08 | Async complete and final commit authority underspecified | durable unique validation job, 202 VERIFYING, final session/lease/context check, historical receipt reconciliation |
| C09 | Local intake source/task circular dependency and reference-only behavior unclear | source-free intake task, atomic source link, declared receipt, no fake raw |
| C10 | READY/review revocation lifecycle ambiguous | immutable receipt, approval REVOKED, dependent eligibility fail-closed, READY→QUARANTINED |
| C11 | Signed grant revocation overclaimed | block new grants; already signed URL valid until expiry unless storage invalidates |
| C12 | Web/requirement/operation/test traceability missing | structured 79-operation registry + 20 page groups + 16 requirements + 28 GAZ |
| C13 | Operational criteria too broad | proposed session/lease/grant/reservation/retry/retention and reference performance workload |
| C14 | Freeze and actual execution conflated | 10 explicit freeze gates, actual tests OPEN, standalone unchanged |

API baseline: 27 existing operations unchanged, 43 original proposed + 9 reconciliation actions = 52 proposed, 79 total candidate operations (66 A / 13 B). Existing OpenAPI is still 27 operations, not 79. No new product domain or P1 training routes. 6 added GAZ scenarios refine earlier coverage. Explicit current A/B boundary and static role templates, no Keycloak/Vaadin.

Static precommit verification performed against exact authored content: 79 unique numbers and method/path pairs, 79 unique candidate operation IDs, each operation exactly one module/channel/phase/permission mapping with requirement and GAZ links; all 15 in-scope DS-F have operation links (P1 DS-F16 deferred), all 19 in-scope Web page groups have direct route links (WEB-20 deferred), 27 in-scope GAZ have operation links (DS-G22 deferred). This checks referential inventory coverage, not semantic sufficiency or actual FAS. Formal role-to-permission assignment, path parameters/request-response schemas, full physical DDL, precise validator sandbox, runtime/dependency pins, licenses, evidence fixtures and owner sign-off OPEN. No claim to final freeze.

Proposed defaults and design decisions for review: mandatory tenantCode, version header, fixed role templates, 202 async commit, lease generation, bounded time limits, scope-specific admin actions and quarantine/revoke. Earlier session defaults and A/B remain. Verify actual legacy donors before copy. Production HOLD, LIVE HOLD; no experimental SAM reopening. New repo not created.

Post-commit verification correction: WEB-01 incorrectly referenced Desktop-only login API-28; removed that reference, preserving WEB CSRF and cookie login. Normalized stale CAS to 409 and logout to 401 on revoked/expired credential, explicit tenantCode and tenant-admin project creation. Added candidate role-to-permission matrix for six roles and 44 policy identifiers, each with resource/lifecycle predicate; all 79 routes resolve and all 19 in-scope Web groups use WEB/BOTH channels without A→B dependency. Static checks only; no actual permission qualification.
