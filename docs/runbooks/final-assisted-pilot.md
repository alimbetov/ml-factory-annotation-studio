# Assisted-only physical UAT and pilot

Status OPEN. Use exact accepted installer revision; record SHA, OS version, hardware, screen/DPR and package SHA256. Test each of macOS, Windows, Linux: launch; local image; remote image (MOCK and LIVE clearly separated); pre-processing; video frames; manual polygon; SAM proposal preview; reject/accept to DRAFT; correct/save; separate explicit local approval; source-aware ROI augmentation and whole-frame coverage review; COCO/metadata export; server submission and reviewer decision; restart/recovery. Record actual evidence paths, errors and reviewer identity. No actual LIVE success without real configured server and receipt. No production secrets in evidence.

Pilot target 100 distinct real images, one week, proposed allocation 30 manual, 40 Small, 30 Tiny. Allocate comparable complexity/source groups before timing, avoid duplicates and train/evaluation leakage. Do not use pilot as evidence of autonomous segmentation quality. Record per image: source group, asset ID, source/canonical hash, method, prompt count, inference and manual correction duration, total operator time, final revision, final review disposition, defect type, reviewer ID, COCO validation, export/receipt hash. Record any refusals and manual fallback; never silently exclude failures. For derived SARA outputs record parent revision, output dimension, coverage review and provenance. Keep data and personal details out of Git.

Proposed acceptance: 100/100 final human-reviewed results (rework recorded), no missing source/annotation, valid COCO and verified checksums for all exported items, no unapproved revisions in training dataset, no incorrect automatic approvals, no unresolved P0/P1 defects. Report manual vs assisted median and p95 time with complexity strata, refusals, review rejection rate, and correction cost; no speedup promised. Actual outcomes and decision signed by operator/reviewer. If speed benefit not demonstrated, retain manual workflow. No autonomous deployment even on pilot success.

Evidence table fields: exact SHA | OS | scenario | actual outcome | evidence | defect | reviewer.
Pilot CSV columns: asset_id,source_group,canonical_sha256,method,complexity,prompt_count,inference_ms,correction_ms,total_ms,revision,review_status,reviewer_id,coco_valid,export_sha256,receipt_id,defect.


## AF-FINAL — owner direction (2026-12-15)

Functional development frozen; prioritise Java/Vaadin/PostgreSQL ML Data Factory. [Exact-SHA technical evidence and assisted pilot admission](../reviews/assisted-final-admission.md). Autonomous COCO gate remains FAIL; actual human/physical/LIVE qualification OPEN and production HOLD. No release exception approved.
