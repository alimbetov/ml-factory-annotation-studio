# SAM 2.1 smoke qualification plan

## Fixture provenance
Ten original published sample files from scikit-image 0.26.0. Manifest pins their byte hashes, dimensions, source statements, credits and candidate prompts. Binary files are not committed; scripts/prepare_sam_smoke.py copies them from a separately installed pinned package. The external ZIP prepared during the audit is equivalent in image hashes. License statements are source-reported; coins have no known restrictions, not a license guarantee. No actual ground truth masks or model results exist yet.

## Acceptance gate
1. Import all ten exact bytes; canonical dimensions and hashes recorded; grayscale converted to RGB for model input. No source mutation.
2. Define independent manual reference masks and explicit target identity for positive scenarios, and a reviewed class-specific negative (grass is a candidate only). Normalize point prompts to canonical pixels, verify them visually, record actual coordinates. No forced inference on negative.
3. For each model Tiny and Small, actual local CPU load with pinned code, weights hash, configuration and version; repeat point +/-, box, mask refinement. Test no-model/corrupt-model, stale results and worker failure.
4. Inference result is a binary HxW mask tied to asset ID, canonical SHA and requested revision; model score is metadata, not a quality verdict. Proposal is not approval; explicit user acceptance creates draft. Reject wrong size, empty, invalid and stale results.
5. Save, reopen, brush/eraser, transform all five existing operations; compare exact exported COCO masks, area and bbox. Independent synthetic holes/islands fixtures mandatory (not dependent on what SAM happens to predict). Verify CVAT and target training adapter; no lossy conversion.
6. Record cold/warm CPU latency, RAM and versions separately for Tiny/Small and each supported OS. Accuracy thresholds require an independently authored reference set; this small smoke set cannot establish model accuracy or clinical validity.
7. R1.5 raster core and discrete brush implementation are not actual SAM integration. Actual model adapter, model-bound proposal identity and stale result rejection remain open. Full annotation schema, continuous strokes, all-instance overlays, new workspace migration, and actual inference qualification remain open. No guarantee of zero future redesign.

Status: PLAN / fixture manifest verified against locally installed source bytes; runtime model tests NOT RUN.
