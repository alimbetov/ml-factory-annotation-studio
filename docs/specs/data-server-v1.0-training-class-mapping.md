# MLF-DS-GAZ-TRAINING-CLASS-MAPPING — P1 reference contract

Owner-approved decision: preserve full technical category_code as string, including nine ASCII digits and leading zeros for new numeric taxonomy. Never truncate to 1001 or use it as a tensor index. Historical v1 alphanumeric codes remain intact. Stable internal categoryId and canonical cocoId are unchanged.

## Identity and scope

Authority supplies project/tenant context, exact taxonomy ID/version/hash and READY dataset version/manifest hash. This reference operates on one project/taxonomy and requires complete canonical active assignable instance/BOTH COCO class inventory (including titles and parent names). MATERIAL-only classes do not become object classes. ALL/EXACT/SUBTREE use stable category code plus actual parent links, not arithmetic prefixes. Subset selection does not filter images or objects: reject any outside-scope annotation until a new server-approved dataset projection is supplied. No silent negative conversion or split reassignment. Same mapping for TRAIN/VAL/TEST and all derived views. Future P1 must qualify TRAIN class coverage, projection rules, independent archive integrity, rights, leakage, revocation and eligibility before job start; no new P0 API or table.

## Mapping artifact

Reference implementation produces canonical UTF-8 sorted-key compact JSON with schema_version, project_id, taxonomy_id, classifier_version, taxonomy_sha256, dataset_id/version/manifest digest, model_adapter, selection_mode/scope_category_code, num_classes (foreground), num_model_outputs, background_index and ordered classes (category_code, category_title, coco_category_id, training_class_index). COCO IDs sorted ascending for existing TorchVision compatibility, then contiguous indices. YOLO detection/segmentation and Detectron2 instance segmentation use 0..N-1, TorchVision Faster/Mask R-CNN use 1..N, background 0. No claimed runtime adapters except existing TorchVision smoke. Semantic segmentation, image classification, multilabel and SAM fine-tuning need separate task profiles; do not infer background conventions.

Store exact bytes and SHA-256 with job and model version; bind via authenticated registry/authority, not client-supplied hashes alone. New dataset/adapter/scope creates new artifact. Inference loads only the model-pinned verified mapping and reverse-resolves index to code/title/COCO ID, rejects unknown/background. Old models retain old titles; never resolve via latest taxonomy. Immutable publication, permissions and model registry remain P1 OPEN. Reference verification recomputes bytes and validates digest. Smoke evidence writes class_mapping.json outside immutable dataset archive.

## Qualification

R1 canonical identity, R2 hierarchical scope, R3 deterministic mapping, R4 label index and reverse lookup reference implemented; R5 reviewed MOCK TorchVision consumer wired, actual CI pending; R6 authority/model storage, R7 deployed inference and R8 actual training/inference across target models OPEN. No production or LIVE admission. Existing Studio UI, annotation/COCO contracts and P0 server inventory unchanged.


## mlH915 — owner-approved identity design (2026-12-15)

Normative decision: [mlH915](mlH915.md). New explicitly negotiated H9_333_V1 classifiers derive positive COCO IDs from the full nine-digit code, and class_rank from ascending full codes in the pinned training scope. H9_2223_V1, H12_3333_V1 and H15_33333_V1 are reserved, not admitted. Earlier assigned-COCO-ID examples and existing runtime rules remain historical only; the new decision supersedes them for new mlH915 profiles. No silent recoding of existing snapshots/packages, no API/schema/runtime change or LIVE admission in this documentation revision. Qualification OPEN.
