# SARA feature freeze — regression admission
Owner agreement: 2026-12-14. Source-aware fixed ROI with immutable target dimensions. A/B must generate correctly; C/D must fail closed. Output-local annotation geometry, no source-coordinate leakage. No automatic center shift, scale adjustment or synthetic fill. Do not weaken negative checks or change expected outcomes merely to achieve green CI.
| Contract | Mandatory executable coverage |
|---|---|
| A/B/C/D | tests/desktop/test_sara.py |
| immutable dimensions, source identity, inherited instance review | tests/desktop/test_sara_contract.py |
| 35 angles, boundary matrix, independent COCO, tamper, cancellation, stale lineage, dedup, tiny object | tests/desktop/test_sara_final_rq.py |
| exact geometry and photometry dedup | tests/desktop/test_augmentation_dedup.py |
| topology and protected components/holes | tests/desktop/test_rotation_augmentation_pro.py |
| visibility, preflight, replay | tests/desktop/test_material_firewall.py |
| pinned real photo, Qt offscreen | scripts/qualify_sara_real_photo.py |
All four current workflow lanes must pass on the exact candidate revision before engineering seal. Physical acceptance, real domain label validation and server authority remain separate. Global dataset balance remains server-owned. This file documents admission policy; it does not configure GitHub branch protection or merge anything.
