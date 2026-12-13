# Golden reference intake and ML qualification — R3/R4/R6
Date 2026-12-13. Baseline baaa2212353db6fc1fe65ef8baa7f4d4117d4438. No reference data supplied. Preserve the existing GOLDEN_REAL_PHOTO_1 protocol: 50 positive target images, five groups of ten (simple/overlap/small/complex/low-contrast); healthy/no-target samples are a separate negative workflow and must not be used as positive SAM prompt cases. One unique observation per photo; group IDs and rights independently reviewed outside public CI.
 
## Annotator protocol
Freeze target definition, taxonomy/guideline version, canonical image, source observation, reviewer and rights before inference. Label visible target pixels only according to domain-approved boundary rules; holes and disconnected regions according to the declared target; do not infer occluded tissue. Mark ambiguous/non-diagnostic samples for adjudication, do not guess disease from color alone. Independent author and reviewer must not see candidate model masks; adjudicate disagreement and record approval in a private ledger. Manifest declarations do not prove rights or review. Fixed six clicks start positive; both polarities, unique integer canonical indices; choose without testing any candidate model. No augmentation or duplicate observations in reference. Negative/no-target cases require a separate policy and metrics; do not score empty references as positive IoU.
 
## Execution
Existing manifest example: [protocol](../runbooks/ai-reference-qualification.md). The existing loader is strengthened with bounded reads, strict JSON, portable paths, duplicate canonical detection, case-insensitive author/reviewer/path checks. Use actual hashes, no dummy data as qualification. Run preflight first. After installing actual pinned model packs and psutil==7.0.0, run:
 
```bash
python -m scripts.qualify_ai_suite ~/MLF_GOLDEN ~/MLF_Models ~/MLF_SUITE --threads 4
```
 
Suite performs preflight, then sequential subprocesses for Tiny/Small/FP32/INT8, retains failures and exact SHA/manifest identity; reports sampled main-process RSS (50ms interval, not true OS peak or child tree), p95 embedding and failure-as-zero final IoU quantiles. A PASS is execution completeness, not quality or productivity certification. No actual model runs here.
 
## R6 independent consumer
scripts/inspect_coco_submission.py decodes real Studio per-image MOCK exports using pycocotools without importing Studio geometry/export functions. Checks bytes, image, taxonomy ID/name, disposition, independent polygon/RLE pixel reconstruction, area and bbox. Tests author actual app packages for polygon, RLE with hole/disconnected component, and explicit policy-enabled negative; resealed tampering must fail. It is a bounded producer profile, not arbitrary COCO, server authorization, independent scientific ground truth or complete semantic QC. R6C requires executed tests and real application package evidence; LIVE separate.
 
R1/R2 remain open pending exact-SHA CI and canonical admission. R3D 0/50 supplied, R4 actual 0/200 on independent reference, R5 and physical pilot external, R10 external contract. Feature freeze. No merge to canonical branch.
