# MLF-DS-GAZ-DESIGN-R0.3-MAT-CODE — Consumer category code decision

Date: 2026-12-15. Parent fcdb8eb4304ffe9cdf642d9307204e41effbe634. Owner direction: use technical category_code instead of category_id for Annotation Studio. Status: TARGET DESIGN DECISION / VERSIONED WIRE MIGRATION OPEN. Not deployed. Applies only to ML Factory.

## Identity separation

- Semantic consumer identity: immutable, case-sensitive technical category code (existing snapshot v1 field code). New classifiers follow the numeric profile below; historical v1 codes retain original format. Unique within project taxonomy family; never recycled, renamed or reactivated after retirement. Do not use localized display names or case folding. Resolve with authenticated project, taxonomyId, taxonomyVersion and exact taxonomy SHA-256; never globally by code.
- Existing categoryId is the stable taxonomy identity (not necessarily a database UUID). Internal DB row UUID is distinct. Retain both in existing taxonomy snapshot v1 and historical revisions. Existing parser already verifies ID/code uniqueness and forbids historical code/COCO/scope changes; do not assume categoryId == code just because demonstration fixtures currently do.
- COCO category_id and categories[].id remain positive integer, exactly the assigned cocoId from pinned taxonomy. Never replace COCO category_id with a string or category_code. Dataset adapters maintain explicit code/COCO mapping.

## Target Studio package contract (to be authored in MAT)

Use exact field name category_code in the new version of annotation instance wire DTO, instead of categoryId. Use materialCategoryCodes for material classification and categoryCodes for any new consumer-facing attribute applicability projection if needed. Keep attributes.material and attributes.instances keyed by stable attribute and instance IDs, not category code. No dual category identifiers in new annotation instance; reject unknown fields and ambiguous aliases. New annotation schema requires incompatible version bump (proposed 2.0.0); corresponding metadata schema, negotiated package/profile capability and adapter migration to be defined together. Existing annotation-revision-1.0.0 schema, manifest v2, taxonomy snapshot v1, 27-operation fixture contract, Python runtime and pinned source baseline remain unchanged. No silent downgrade or mutation of historic package bytes.

Illustrative mapping, deliberately using distinct identifiers:
```json
{"categoryId":"internal-class-0042","code":"001001002","cocoId":1,"name":"Damage"}
```
New semantic annotation instance (partial, geometry omitted):
```json
{"instanceId":"obj-001","category_code":"001001002","category_title":"Damage","iscrowd":0}
```
Metadata classification excerpt:
```json
{"materialCategoryCodes":["001001001"],"attributes":{"material":{"material-quality":"GOOD"},"instances":{"obj-001":{"instance-visible":true}}}}
```
COCO annotation excerpt:
```json
{"id":1,"image_id":1,"category_id":1}
```

## Receive and submit

Studio receives exact existing v1 taxonomy bytes containing code, categoryId and nullable cocoId; UI selects/displays semantic class and stable code. Adapter can translate code to current internal categoryId for geometry/cache/typed attributes without changing the underlying engine. Parent/attribute category references in the v1 snapshot stay ID-based; resolve through the verified snapshot. A future code-only snapshot is not required by this decision. The target submission carries code, server resolves it against the exact pinned snapshot and stores stable internal category identity, independently verifies scope, assignable/active, material cardinality, required typed values and COCO equality. MATERIAL-only codes need not have COCO IDs; INSTANCE/BOTH assignable classes require COCO ID; grouping/retired categories prohibited for new assignment. Historic packages remain verified against historical snapshots. No cross-project fallback or automatic relabel; on stale context preserve draft and follow explicit migration/re-review policy. SARA retains pinned category identity and rechecks code/COCO correspondence and object preservation; no change to augmentation scope.

## Admission tests

MAT must include deliberately different categoryId/code/COCO values; same code in two project scopes; unknown, case-changed, foreign, inactive, nonassignable and wrong-scope code rejection; exact historical version lookup; no code reuse; mismatched COCO category_id; material code with null cocoId; multi-label classification and typed attribute applicability; SARA parent/child code and identity agreement; strict v1/v2 negotiation and rejection; complete eight-file golden package with real hashes, Java/Python wire and independent COCO qualification. No new API or table needed. All 79 platform API and 31 candidate Desktop subset retained. Actual tests and implementation OPEN.

## Numeric code and title — owner decision 2026-12-15

New Data Server classifiers: nine ASCII digits stored as string (Java String, Python str, JSON string, proposed PostgreSQL varchar(9)). RRR GGG CCC, three segments; RRR 001..999; GGG=000 only if CCC=000; root RRR000000 parent null; level 2 RRRGGG000 parent RRR000000; level 3 RRRGGGCCC parent RRRGGG000. 000 reserved for omitted levels, 000000000 and skipped levels forbidden. Scope and assignable orthogonal to level. Existing explicit parentId must match prefix; parent_code derived in future projection. Allocate under project lock, never reuse/renumber. Moving a published class to another prefix requires new identity/code and explicit mapping/re-review, not history rewrite. Existing 2000-category bound retained.

Target Studio annotation instance requires category_code and category_title. Title is exact pinned taxonomy name (Unicode, nonblank, 1..200 characters); it is not identity. Validate title against code in authenticated project/taxonomy version/hash; reject unknown/wrong scope/inactive/nonassignable code or mismatched title. Renaming only in new version, historical names preserved. Material classification likewise needs code/title references; final metadata envelope to be formalized in MAT. Existing materialCategoryCodes planned code list must agree exactly with any reference list; no independently editable title. COCO category_id remains integer cocoId and categories[].name is pinned title. No duplicate name column needed. Existing v1 parser receives code/name/categoryId/parentId; target adapter projects code/title/parent_code. No modification to historical v1 schema/fixture/runtime. No silent conversion of alphanumeric history.

Numeric profile: [schema](../contracts/project-taxonomy-numeric-code-profile-1.schema.json), [golden fixture](../contracts/examples/project-taxonomy-numeric-code-golden.json), [Studio code/title reference fragment](../contracts/studio-category-reference-2.schema.json). API-51 draft uses NumericCategory, snapshot profile NumericTaxonomySnapshot. Full annotation v2 and metadata schema, actual resolution, PostgreSQL constraints and Java/Python runtime remain OPEN. No new endpoint/table. Existing 79/31 candidate operations unchanged.


## mlH915 — owner-approved identity design (2026-12-15)

Normative decision: [mlH915](mlH915.md). New explicitly negotiated H9_333_V1 classifiers derive positive COCO IDs from the full nine-digit code, and class_rank from ascending full codes in the pinned training scope. H9_2223_V1, H12_3333_V1 and H15_33333_V1 are reserved, not admitted. Earlier assigned-COCO-ID examples and existing runtime rules remain historical only; the new decision supersedes them for new mlH915 profiles. No silent recoding of existing snapshots/packages, no API/schema/runtime change or LIVE admission in this documentation revision. Qualification OPEN.
