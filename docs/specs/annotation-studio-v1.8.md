# ML Factory Annotation Studio — v1.8: Desktop exchange scope
Date: 2026-12-13. Owner-approved execution priority: SCOPE-RESET-R1 / CONNECTION-R3 / TRANSFER-R1–R8.
This supplement changes release priorities in v1.6, v1.7 and v1.7.1 only as stated below; other requirements and safety invariants remain. It does not change the existing v2 wire schemas.

## P0 Desktop Exchange MVP
Native Desktop is a universal preparation and annotation client. It receives authorized server images/videos or local inputs, preserves source lineage, extracts frames, standardizes images, annotates manually/AI, classifies using exact project taxonomy, performs QC, prepares per-image immutable submission, transfers files and obtains authoritative receipt and review status. Root HTTPS origin is configurable. LIVE requires verified OIDC session, tenant/project/user isolation, context, lease and raw policy. No implicit adoption from LOCAL/MOCK. Batch is a set of independent per-image operations. Base image submission may carry UNASSIGNED split; no user split choice or dataset version creation is required for sending it.

## Authority boundary
Data Server owns registration, authoritative source/version/group identity, storage access, permissions, review, group split assignment, dataset versions, quality/READY and training admission. Training Factory owns materialization/model-specific adapters, training and evaluation. Neither is implemented as a production server in this Desktop repository.
Desktop retains augmentation draft tools and lineage. Publication of training augmentation requires an approved parent and current authority-issued TRAIN assignment; the desktop may not assign that itself. Pending publication, drafts are not qualified training data.

## Explicit scope deferral
CUI-16 Dataset Manager and LOCAL/MOCK physical DATASET_EXPORT are P2 for the Desktop Exchange MVP. Existing code and tests remain; do not delete historic packages or datasets. Dataset-specific portions of CUA-27 and v1.6 split/export acceptance are deferred to that optional increment or the external server project. Leakage, source identity, review integrity and split enforcement wherever applicable are not waived. Full historical v1.6/v1.7 P0 acceptance remains a separate broader baseline, not implied by the narrower Exchange MVP. No training or production claim.

## Transfer gates
CONNECTION-R3A verified OIDC with public client and registered callback; R3B session/project context; R3C remote taxonomy and binding.
TRANSFER-R1/R2 authenticated metadata + verified source bytes and cache mapping for image/video; R3 local raw registration according to explicit REQUIRED/OPTIONAL/DERIVED_ONLY policy; R4/R5 immutable canonical bytes, COCO and metadata via authorized staging; R6 durable outbox with stable operation keys, restart/status reconciliation and no false receipt; R7 native transfer queue and actual byte progress; R8 exact server receipt and review separation. FINAL-RQ real four-origin authenticated E2E and negative tests plus exact SHA CI, physical desktop UAT, security/licensing/installer gates. Do not invent deployed API details. Draft transport DTOs must be agreed with real OpenAPI before LIVE admission.
Server inputs still required: Root URL, OpenAPI, OIDC issuer/public client ID/redirect registration, signed storage origin/header contract and authenticated test account. Until supplied, only fixture qualification may be claimed.

## Competitive PRO supplement
Owner-approved staged programme: [Competitive PRO R1–R12](annotation-studio-v1.8-competitive-pro.md). PRO-R1–R6 are release qualification gates; P1/P2 differentiation is deferred. Existing authority boundary, scope deferrals, wire contracts and LIVE admission remain unchanged.
