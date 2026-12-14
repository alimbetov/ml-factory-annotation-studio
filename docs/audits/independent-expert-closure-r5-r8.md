# R5–R8 qualification (engineering vs domain)
Reuse the existing 50-case GOLDEN_REAL_PHOTO_1 contract and four-model suite.
No supplied independent human reference cases; do not replace with synthetic or
public derived masks. Historical V3 actual public benchmark: 184/200 complete,
1153/1200 scored stages, quality 0/4; preserve this negative result (09cb943).
Future runs record common prompt adherence per scored stage; no change to engine
candidate selection or retroactive PASS. Separate genuine reviewed reference
and human annotation agreement are external prerequisites.
R7/R8 engineering: reuse physical MOCK export, pycocotools and TorchVision
Mask R-CNN. Strict RGB, actual framework 96x96 mask/box transform checks.
Four synthetic sources, 2 derived SARA only TRAIN, 4 TRAIN/1 VAL/1 TEST.
Strict declared observation grouping is synthetic only; unresolved perceptual
duplicates remain warnings, not authorization. Two paired optimizer steps,
same complete initialization and equal budget, one step substitutes a SARA
sample. VAL inference recorded, TEST untouched. No scientific efficacy
conclusion. Actual fresh CI required.
A real ablation needs reviewed observation groups, held-out TEST, fixed split,
model/config/seeds, family-balanced sampler and equal optimization budget;
evaluate multiple seeds on VAL before final held-out TEST once. Require actual
model adapter-specific input scale and small-object checks. No feature expansion.

## R5B paired annotation agreement
Private second-mask directory uses manifest schema PAIRED_HUMAN_MASKS_1,
goldenManifestSha256 and items with id, canonicalSha256, target, mask,
maskSha256, author, independentBlindDeclaration. Exactly all 50 original
golden case IDs, same target/canonical dimensions, distinct declared author.
Missing target receives zero IoU/Dice/boundary F1, not excluded.
Run:
    python -m scripts.audit_annotation_agreement GOLDEN PAIRED agreement.json
This measures one declared binary target per case, not full instance matching,
category agreement, severity or human independence itself. Real annotations
and domain acceptance criteria remain external. No reference data fabricated.
