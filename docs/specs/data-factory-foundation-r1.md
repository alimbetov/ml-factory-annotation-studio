# ML Data Factory R1 — single-installation foundation
Scope: seven entities accepted for first increment 2026-12-15; no new business features.
Status: physical model and Liquibase candidate implemented; H2/PostgreSQL qualification OPEN; JPA gate LOCKED.
Baseline: cb2948dc0f5d8659a199c1e4a268a4b48232438f. Historical R0.2–R0.6 contracts and SQL are retained, not executed by this module.
No tenant hierarchy, tenant columns or tenant role. Old LIVE DTOs containing tenant identity are NOT silently changed; consumer alignment is a later design gate.
 
| Entity | Table | Business need |
| --- | --- | --- |
| User | iam_user | Actor, login, lifecycle |
| Role | iam_role | Project-scoped authorization role |
| Project | project | ML material workspace |
| ProjectMember | project_member | Explicit project/user/role assignment, supports independent dual roles |
| TaxonomyVersion | taxonomy_version | Versioned taxonomy and immutable published snapshot candidate |
| TaxonomyCategory | taxonomy_category | mlH915 category code/title/tree |
| TaxonomyAttribute | taxonomy_attribute | Typed definitions for categories |
 
UUID identifiers except Role natural string key; no external identity dependencies. ProjectMember is one role assignment per project and user; multiple assignments do not imply global permission. Platform administration represented by a boolean on User rather than extra role tables; no default admin or credential seed. Four project role templates only. Authentication, password hash format, revocation and no-self-review are NOT implemented by DDL.
Project current taxonomy is a nullable scoped FK, not another table. Only application publication can set current version to a valid PUBLISHED snapshot; draft editing and atomic publication/retirement require later service checks. Category parent_code is the exact derived mlH915 code within the same version, no extra parent entity; Desktop parentId is derived from parent's stable_category_id. Stable identity/non-reuse across versions, publication immutability, checksum verification, exact snapshot parity, negativeAllowed, guideline/augmentation rules, typed attribute validation and 2000/64 count caps require the domain/service gate; schema alone does not claim them. Snapshot stores exact UTF-8 bytes; attributes store contract JSON strings (validated before persistence by future services), not extra join tables. COCO decimal code is numeric, category code preserves leading zero. No source, task, annotation, review, dataset tables in this increment.
 
Liquibase uses common PostgreSQL/H2 SQL with H2 PostgreSQL compatibility mode; H2 is DEV only. Production requires external PostgreSQL credentials. PostgreSQL test uses fresh disposable DB, not production. Schema must be qualified on both engines with exact inventory, constraints, role seed and second startup. JPA next only after gate, with Hibernate validate (never update/create). Dependency baseline Spring Boot 4.1.3/Java 21; Vaadin not included at persistence stage, dependency/license acceptance remains open. No existing Desktop/REST contract modified.
