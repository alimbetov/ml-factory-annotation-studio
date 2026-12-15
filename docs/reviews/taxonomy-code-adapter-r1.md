# TAX-R1 — Candidate code/title adapter

Base: ce948f1dca41967577baf282765d09046a32332b. Implementation candidate only; not LIVE admission.

The existing v1 snapshot and historical packages remain byte-for-byte unchanged. The adapter accepts exact pinned numeric taxonomy bytes, enforces the nine-digit parent profile and maps code/title to stable internal IDs. COCO uses the assigned integer cocoId. A material classification fragment carries ordered codes and matching references. Attribute definitions and instance keys remain unchanged.

Annotation v2 is a candidate schema. The runtime adapter deliberately supports the current polygon/RLE single-instance wire subset only; no claims for BBOX, multiple polygon components or sourceInstanceId. It does not negotiate or emit an eight-file package, rewrite manifests, change upload routes, or migrate legacy taxonomy. Metadata fragment field name materialCategoryReferences is a proposal, pending server agreement. The semantic gate requires the caller's pinned project/taxonomy context and verifies typed attributes and existing COCO generation, not server authorization or independent geometry evidence.

Next: cross-project/version history tests, complete metadata/manifest/profile negotiation, real package build and verification, desktop integration (UI and outbox), ROI provenance and Java/Python LIVE acceptance. Existing transport stays v1 until explicit negotiation. No source-lock refresh or server deployment claimed.
