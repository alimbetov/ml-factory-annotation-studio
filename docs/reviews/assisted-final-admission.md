# MLF-AS-GAZ-ASSISTED-FINAL — owner direction / technical evidence and pilot admission

Date: 2026-12-15. Owner direction: freeze functional development of Annotation Studio; prioritize ML Data Factory (Java/Vaadin/PostgreSQL).
Technical runtime baseline: b4139e666f841e20fb3015aded51fdf2f19e3d0f. This record is evidence of that SHA only, not a subsequent documentation commit or release tag.

## AF.1 — observed exact-SHA evidence

- Desktop regression run 49494354375: Windows job 152368504908, macOS 152368505277, Ubuntu 152368505350: completed success. All three passed mandatory Team Lead membership/assignment, independent two-role smoke, collaborative contract/authority race qualification and full regression. RQ.4–7 MOCK evidence PASS on this SHA; not LIVE.
- COCO run 49494354422, job 152368504709: completed failure; 216 expected/216 actual, technicalIntegrityMet=true, qualityCandidates=[], precision.executionComplete=true, status=FAIL. Separate assisted-technical-integrity job 152372424487 completed success. Original .85 median IoU, .80 median boundary F1, .75 per category thresholds unchanged. No autonomous admission.
- Native bundle run 49494354431: Ubuntu job 152368505352, macOS 152368505715, Windows 152368505716 completed success. External training smoke job 152368505826 success; not scientific training admission.
- GitHub workflow query returned 11 push workflows, 10 success and 1 failure; user's reported check summary 24 success and 1 failure is check-level, not workflow count. Do not infer all expected workflows ran from this snapshot.
- Artifacts observed unexpired at inspection: Windows 16857607271, Linux 16856652597, macOS 16855914606. GitHub archive digests below; verify archive and embedded package manifest/checksums on actual machine. No downloads, checksum recalculation or installation claimed here.

| OS | Artifact | GitHub archive SHA256 |
|---|---|---|
| Windows | [16857607271](https://github.com/alimbetov/ml-factory-annotation-studio/actions/runs/49494354431/artifacts/16857607271) | 423e204caad5b7000fbf555ac1725cbe23564647e677ae341a68e3dcf649e3d2 |
| Ubuntu 24.04 | [16856652597](https://github.com/alimbetov/ml-factory-annotation-studio/actions/runs/49494354431/artifacts/16856652597) | 27621914d673f7b03732b0f77f4fde140a6083b1c9fc85e99d6b1b0c4de19936 |
| macOS | [16855914606](https://github.com/alimbetov/ml-factory-annotation-studio/actions/runs/49494354431/artifacts/16855914606) | 1a6963ed18569af1a9dfa5628996a8bdcd2fada1e438f4b861ea6c8f8a8a8ec4 |

## AF.2–5 — actual human pilot (OPEN)

Use [pilot runbook](../runbooks/final-assisted-pilot.md). Preserve existing proposed target of 100 distinct real images (30 manual/40 SAM Small/30 SAM Tiny), one week, balanced predeclared source group/complexity/operator allocation, independent reviewer blinded to method where practical. This is a feasibility pilot, not proof of model generalization. Freeze acceptance checklist and reference subset before execution. Include difficult thin/overlapping/multi-object examples, negative examples explicitly labelled, and material from target business domains with verified rights; record refusal/fallback and all returns, do not discard failures. Operator and reviewer must be distinct authenticated people; MOCK and LIVE evidence cannot substitute for each other.

Primary outcome: independently accepted final annotation meeting project guideline, correct code/title, object completeness, contour/mask, attributes and negative disposition; verify exact receipt/revision, COCO geometry and bytes. Reviewer decision is not an oracle of biological correctness. If independent expert/reference masks exist, measure final IoU/boundary F1 on that predeclared subset and report denominator/limitations; never substitute human outcomes for autonomous COCO gate. Proposed minimum 100/100 final reviewed outcomes, valid COCO/sha for accepted exports, zero unapproved dataset admissions/auto-approvals, zero unresolved P0/P1; rejected/unusable items reported separately, never relabeled accepted. No speedup promised.

Record active operator time (preparation, inference waiting, correction, QC, rework), reviewer active time and wall-clock queue/transfer separately; count all cycles and fallbacks by original assigned method, not successful subsets. Report median/p95 by method and complexity, first-pass approval, final disposition, returns, defect types and total human labor per accepted image. Do not claim causal speed improvement without appropriate design. Pilot data, identities and photographs remain in restricted workspace, not Git. Template [human pilot evidence CSV](../runbooks/templates/assisted-final-human-pilot.csv) is header only, one row per actual work cycle; join by work_id/source_group, retain every attempt in separate evidence record referenced by row. Template [physical UAT CSV](../runbooks/templates/assisted-final-physical-uat.csv) is header only; actual operator records exact package hash, OS/hardware/screen and scenario evidence. Use existing per-OS checklist. No synthetic/offscreen result qualifies AF.2–5.

## AF.6 — Data Factory priority

[ML Data Factory v1.1 R0.6](../specs/data-factory-v1.1-r0.6.md) is the next design baseline. Proceed with physical PostgreSQL/Liquibase recovery (malformed/duplicated draft SQL), formal versioned REST/DTO parity, Vaadin business actions, dependency/license freeze and R0-FINAL. Then build independent Java server repo, actual PostgreSQL/RustFS/HTTP integration, four origins and independent two-user review. No Desktop feature growth; only scoped fixes to confirmed defects, security and negotiated transport compatibility under explicit acceptance. No new augmentation/model changes. Training Factory remains P1. No backend repo/deployment or LIVE result claimed by this record.

## AF.7 — release decision

HOLD. Owner instruction freezes scope and shifts investment, not production approval or exception to mandatory CI. Existing release requirements remain; autonomous quality remains FAIL. Assisted-only admission requires actual AF.2–5, appropriate AF.6 evidence for LIVE scope, fresh exact-SHA technical evidence, no open P0/P1 and explicit owner decision about the remaining autonomous gate and distribution scope. Standalone/MOCK pilot may proceed using clearly labelled candidate, never relabel as LIVE or production. No continue-on-error, disabled tests, threshold changes, tag or release created.

| Gate | State |
|---|---|
| AF.1 | VERIFIED on technical baseline b4139e666f841e20fb3015aded51fdf2f19e3d0f |
| AF.2 | PROTOCOL READY / actual OPEN |
| AF.3 | PROTOCOL READY / actual OPEN |
| AF.4 | PROTOCOL READY / actual OPEN |
| AF.5 | Native CI PASS / physical OPEN |
| AF.6 | DESIGN / implementation OPEN |
| AF.7 | HOLD |
