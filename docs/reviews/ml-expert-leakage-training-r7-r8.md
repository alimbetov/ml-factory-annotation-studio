# ML expert — R7/R8A Actual Evidence and Leakage Assurance
2026-12-13. Isolated audit branch. R7 baseline 835c8273a0366829659321e9889e4c942387e4ac. Feature freeze, no server training admission.

## R7
Read-only audit of physical MOCK dataset ZIP (100 items, 512 MiB), inventory, SHA, frozen dataset identity, source and canonical hashes, source ID, group, scoped preparation ancestors, verified video SHA/frame hash, global/split COCO parity. Exact cross-split conflicts fail. dHash 64-bit candidates at Hamming distance <=5 are REVIEW_REQUIRED, not confirmed duplicates; threshold is provisional, false positives/negatives expected. Does not modify splits. No crop/rotation robustness, semantic observation identity or cross-version/cross-dataset near-duplicate audit. Augmentation publication is unsupported in current physical format, so reject rather than claim admission; existing authority candidate TRAIN guard remains. Domain grouping by plant/field/session needs server authority. PASS is bounded technical audit only. All results trainingAuthorized=false.

Run with a new report path:
```bash
python -m scripts.audit_dataset_leakage dataset.zip leakage.json --threshold 5
```
Exit 0 PASS, 1 FAIL, 2 REVIEW_REQUIRED. Actual application export test uses flat synthetic images and expects perceptual candidates without exact conflicts. Separate synthetic lineage tests cover group, source ID/hash, canonical/ancestor and video/frame cross-split conflicts, candidate review and unsupported augmentation.

## R8A
Existing historical external-training CI at dc41218 succeeded, but is not fresh evidence. New reviewed-fixture smoke builds four synthetic sources through actual Studio, independent MOCK review role and dataset registry, assigns two TRAIN/one VAL/one TEST and materializes actual physical export. Independently reads archive leakage report; only TRAIN IDs enter optimizer step. VAL/TEST IDs excluded, reported. Deliberately synthetic smoke can execute with unresolved perceptual candidates, never marks trainingAuthorized true. One actual CPU Mask R-CNN step, finite losses/gradient and changed weights; no accuracy, real subject labels or training admission. Dedicated audit-branch workflow with pinned torch/torchvision, no native packaging rerun.

## Remaining gates
R2-FINAL fresh exact SHA three OS and canonical admission; R3-RQ actual regression; R3D 0/50 real independent references supplied; R4B/C 0/200 and 0/1200; R4D comparative real metrics OPEN; R6-RQ current CI pending; R7/R8A authored, require fresh execution. R5 human benchmark and physical UAT external, R10 real server blocked. No main or canonical branch change.
