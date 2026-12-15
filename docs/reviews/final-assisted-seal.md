# FINAL ASSISTED SEAL — qualification decision

Decision: STOP_ALGORITHMIC_WORK_ASSISTED_ONLY. Feature freeze remains active.
Baseline main: 976250ccdeb60ca7692fd6207b8ad78087bd7b20. Research: 18709cc1a6383e95678b21434bd2bafca8e686b7, run 49347536312, job 151859423476, artifact 16789511275. Research closed by decision; retain ref and artifact history, do not merge experimental code or workflow.

Evidence: development 108 paired requests / 432 candidates; holdout 108 / 432. All 216 geometry checks PASS. Research selected 212 consistent masks and four safe refusals (holdout). 22 tests passed. Candidate quality 0/12. Primary Small BOX_POINT4 development IoU .826419 -> .827646, boundary F1 .576913 -> .566128; holdout IoU .831581 -> .809507, boundary F1 .625109 -> .600648. Both-heads score selection REJECTED. Public disjoint COCO cohorts, not independent of model training; no productivity claim. Original main COCO job 151796283302 FAIL, 216 technical requests, zero technical errors. Original thresholds unchanged (.85 IoU, .80 boundary F1, .75 each category). Research success means execution, not quality admission.

Assisted policy: AI generates proposals, not final training labels. Explicit user acceptance creates DRAFT; review and correction as needed, then explicit local approval; project semantic export requires exact approved revision and preflight. Independent MOCK reviewer decision is separate from LIVE authorization. Local preview/export is not a server-approved training dataset. No automatic approval based on score, no unattended segmentation admission. Retain current SAM runtime and manual fallback; Small recommended for pilot, Tiny alternative, other existing models not quality-qualified. Boundary Refinement research not deployed. Source-Aware ROI Augmentation preserved, no new augmentation scope.

Technical CI gate reports execution integrity separately; original quality job remains failing unless original criteria are met. No continue-on-error or threshold relaxation. Technical PASS alone cannot authorize production. Prior Desktop 432/432 and 2104 pytest PASS apply only to baseline SHA; fresh main evidence required. Physical UAT, actual pilot and LIVE integration evidence remain OPEN. Production HOLD. No claim to close MVP until actual human evidence and explicit decision on assisted-only admission.

Physical UAT: use runbook docs/runbooks/final-assisted-pilot.md; record exact SHA, installer checksum, hardware/OS, operator and outcome. Do not mark PASS from offscreen Qt.


## AF-FINAL — owner direction (2026-12-15)

Functional development frozen; prioritise Java/Vaadin/PostgreSQL ML Data Factory. [Exact-SHA technical evidence and assisted pilot admission](../reviews/assisted-final-admission.md). Autonomous COCO gate remains FAIL; actual human/physical/LIVE qualification OPEN and production HOLD. No release exception approved.
