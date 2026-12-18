# MLF-AS-COCO-PREVIEW-R1 — Native COCO Preview & Validation

Status: SPECIFIED — implementation and qualification pending.
Target: main. Feature freeze exception limited to transparency of existing functionality.

## Scope
Add a native desktop «Предпросмотр COCO / COCO Preview» action adjacent to Save. Show the prospective COCO representation of the current material including unsaved edits, using the existing export serializer and explicit export/task context. Preview is read-only: no revision, SQLite/CAS writes, publication or export side effects. Do not add a geometry kernel, schema migration, dependencies or parallel serializer.

| ID | Requirement | Priority |
|---|---|---|
| CP.01 | Native preview before save | P0 |
| CP.02 | Include unsaved edits and pending accepted geometry; distinguish unaccepted AI proposals | P0 |
| CP.03 | Existing Polygon/RLE serialization including holes and components | P0 |
| CP.04 | Actual deterministic mlH915 category mapping in selected export context | P0 |
| CP.05 | Reflect ISTE geometry and selected policy; do not mutate ownership | P0 |
| CP.06 | Existing validation with actionable errors; no false PASS | P0 |
| CP.07 | Copy JSON | P0 |
| CP.08 | Respect existing six task profiles; explicitly explain unsupported COCO projections | P0 |
| CP.09 | Compare saved and current COCO | P1, deferred |
| CP.10 | Preview/export equivalence for identical snapshot and export context | P0 |

## Implementation
Inventory existing save, export, task-policy and serializer consumers first. Reuse the existing pure projection or extract it without changing export semantics. Capture an immutable in-memory snapshot; distinguish prospective JSON from persisted revision. Display JSON, validation and statistics in a native Qt dialog. Explain disabled or invalid states. Never fabricate dataset-wide IDs or split assignment: use actual export context or explicitly mark unavailable context. Do not claim exact final export when context is missing. Preserve existing resource budgets; avoid unnecessary image decoding or large copies.

## Acceptance
Native Qt tests for action, unsaved edits, copy, errors, empty annotations, polygon/RLE, taxonomy mapping, ISTE multi-object operations, task profiles and unchanged dirty/history state. Assert no SQLite/CAS/revision mutations on preview. Compare actual exported COCO with preview under identical snapshot, mapping and recipe; normalize only explicitly documented volatile metadata. Run existing regression and exact-SHA CI; verify packaged desktop on Windows/macOS/Linux. Report actual evidence and blockers; no PASS based on mocks alone. Keep main as target, no new branch, no unrelated refactoring. Implementation is not complete until P0 evidence is recorded.
