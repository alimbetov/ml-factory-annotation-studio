# AI-ASSURANCE-R1–R5 — independent real-photo benchmark protocol
Golden dataset is not yet supplied. Do not declare real-photo quality from smoke or generated masks. One independently reviewed visible target per unique observation, 10 in each of simple, overlap, small, complex, low-contrast. Negative/no-target examples need a separate human workflow (promptable SAM is not a classifier). Files must be authorized for use. No external download or upload by the evaluator.
Directory: manifest.json, images/<basename>, masks/<basename>. Mask PNG grayscale 0/255 in exact canonical coordinates, no resize. Reference independently drawn by a human and reviewed by a different human, without predictions under test. Manifest declarations are not proof of review; record independent approval offline before admission. Canonical SHA computed after actual Studio import; freeze image, mask, prompts and manifest hashes before comparison.
Example single record (illustrative, not valid dataset; actual manifest needs 50 records):
```json
{"version":"GOLDEN_REAL_PHOTO_1","purpose":"INDEPENDENT_REFERENCE_EVALUATION","images":[{"id":"G001","group":"simple","observationId":"obs001","target":"visible object","source":"owner photo","rights":"owner permission","referenceAuthor":"reviewed-annotator-A","referenceReviewer":"reviewer-B","referenceMethod":"INDEPENDENT_HUMAN","image":"G001.png","imageSha256":"actual SHA","canonicalSha256":"actual canonical SHA","mask":"G001.png","maskSha256":"actual SHA","points":[[10,10,1],[20,20,0],[11,11,1],[21,21,0],[12,12,1],[22,22,0]]}]}
```
Points fixed in canonical integer pixel indices, converted to pixel centers. Six unique prompts with both polarities and first positive. Do not optimize prompts for any one model. Fixed-prompt benchmark is not adaptive NoC; first threshold crossing only under supplied sequence. Separate box test deferred. Benchmark commands from repository root after installing existing models:
```bash
for model in sam21-tiny sam21-small efficientsam-fp32 efficientsam-int8; do
  .venv-pilot/bin/python -m scripts.qualify_ai_reference "$model" ~/MLF_GOLDEN ~/MLF_Models "$HOME/MLF_REF_$model"
done
```
Use a distinct new output path for each model. Single-model example:
```bash
.venv-pilot/bin/python -m scripts.qualify_ai_reference sam21-tiny ~/MLF_GOLDEN ~/MLF_Models ~/MLF_REF_TINY
```
Per-case mask, 6 stages, IoU/Dice, boundary F1 (2px Euclidean tolerance, four-neighbor inner boundary), FP/FN pixels, latency, first crossing and per-stratum summaries. 200 model/case pairs, 1200 predictions when actual dataset is present. Status PASS means all model/cases executed, separate proposedQualityCriteriaMet uses fixed provisional gates. Technical failures remain in denominators and gate fails. Latency excludes UI/human time; memory not measured by this runner. Must compare reports with same manifest SHA, hardware, thread count; do not infer human productivity.
R5: two operators, counterbalanced manual vs AI on same comparable task blocks, blinded reviewer, record elapsed including correction/fallback, actions, final IoU, completeness and review time. Compare time-to-approved, all failures, per-group and paired uncertainty; targets >=30% time saving and <=0.02 loss of average final IoU provisional. No actual R5/long session completed.

## Preflight before four-model execution (Competitive PRO-R3A)
Run from repo root, using authorized local data only:
```bash
.venv-pilot/bin/python -m scripts.preflight_golden_reference ~/MLF_GOLDEN ~/MLF_GOLDEN_PREFLIGHT.json
```
Use a new report path outside the dataset. Preflight validates all 50 records, exact original/canonical/mask hashes, six fixed prompts, binary reference pixels and five balanced groups in isolated temporary workspaces. It does not download models, generate reference masks, modify input data or certify independent human review. Owner/reviewer approval and a frozen manifest are separately required before inference. Missing input is BLOCKED, not PASS. Do not place real photos in public CI.

## Unified suite (ML-EXPERT-R4A)
See [intake and qualification guide](../reviews/ml-expert-golden-foundation.md). The existing 50-positive-target protocol remains unchanged; healthy/no-target images belong to a separate workflow. The suite uses actual model subprocesses and sampled RSS, not a guaranteed process-tree peak.
