# Real Photo Quality R1 — measured results, 2026-12-14

Evidence is from GitHub Actions job logs (JSON summaries), exact SHA 08dff4d7546add5b7986d8c6cfddd7532b9a9d32. Historical outcomes are immutable; no model accuracy claims beyond this public sample. Manifest c0ecada143aca9023e2c05ea13c6b6754746c47ba9af4192b007382c9f6e301b, identical to PSNC V3.

## Six fixed prompts: run 49284785613, job 151636513073

| Engine | Complete/50 | Scored/300 | All points matched | Lesion median IoU @6, failures zero | Leaf median IoU @6, failures zero | Overall |
|---|---:|---:|---:|---:|---:|---:|
| SAM Tiny | 49 | 294 | 294 | .3494 | .8021 | .4592 |
| SAM Small | 47 | 293 | 293 | .2846 | .8000 | .4301 |
| EfficientSAM FP32 | 43 | 282 | 282 | .1588 | .7357 | .3504 |
| EfficientSAM INT8 | 41 | 271 | 271 | .0880 | .5333 | .1764 |

180/200 complete, 1140/1200 scored stages, 1140/1140 returned masks adhere to prompts; 20 failed cases. The remaining 60 planned stages were not scored (case-abort protocol); not 60 individual runtime errors. All quality gates false. Do not infer improvement in accuracy from green smoke. No lesion reached .85 by five clicks in reported complete cases.

## Paired modes: run 49284785504, job 151636512688

600/600 requests attempted, 581 consistent, 19 no candidate, zero inconsistent, zero runtime errors. 103 consistent predictions reach IoU .85 (all leaf). Overall median IoU .5067, boundary F1 .1531. The aggregate status remains FAIL under the all-consistent criterion. Medians below count failures as zero.

| Engine | Lesion POINT4 | Lesion BOX_POINT4 | Lesion ROI_BOX_POINT4 | Leaf POINT4 | Leaf BOX_POINT4 | Leaf ROI_BOX_POINT4 |
|---|---:|---:|---:|---:|---:|---:|
| Tiny | .2930 | .5183 | .4585 | .7987 | .8697 | .8799 |
| Small | .2459 | .4707 | .4786 | .7711 | .8518 | .8790 |
| Efficient FP32 | .2406 | .4224 | .4786 | .7495 | .8551 | .8771 |
| Efficient INT8 | .0869 | .3992 | .5298 | .7137 | .7991 | .8202 |

Tiny BOX_POINT4: 32/32 consistent lesion requests, 18/18 leaf, median per-request time 75.8/76.1 ms in this sequential experiment (warm image embedding from preceding POINT4; not cold UI latency). Tiny ROI: 18/18 leaf, 13/18 IoU >=.85, median leaf boundary F1 .5108. Best lesion median .5298 (INT8 ROI), boundary F1 .1386; no lesion in any mode reaches .85. ROI does not universally improve Tiny over Box. Oracle box and ROI use ground truth, not actual human prompt quality. These are observations on the same development sample, not independent confirmation.

## COCO acquisition: run 49284786047, job 151636514417

Deterministic selection tests PASS. curl exit 60: certificate subject alternative name does not match images.cocodataset.org. No photo selection, no inference, no COCO quality result. Use HTTPS path-style S3 endpoint for both annotations and selected images, keep archive SHA-256 and image validation unchanged. Public documentation: https://rfdetr.roboflow.com/latest/cookbooks/train-coco2017/ and pinned archive mirror https://huggingface.co/datasets/pcuenq/coco-2017-mirror/blob/5200d2cffae8121713bec767b4693bdafc0eeb0b/annotations_trainval2017.zip. Do not disable TLS verification. Re-run only acquisition/COCO research; keep completed PSNC red evidence.

## Decision
Research remains separate from main. No automatic acceptance or change in desktop default. Next bounded study: evaluate user-drawn box/ROI with manual correction on independent real photos; compare final reviewed IoU and elapsed time, including refusal/rework. For plant lesions, collect independently reviewed domain masks before considering model fine-tuning. Avoid repeatedly optimizing the same 50 public images. Physical UAT and release remain separate.

## COCO recovery R3 — second infrastructure failure
Run 49295135151 / job 151672382182 on 2d52ed0: 3/3 selection tests PASS; S3 annotation download returned HTTP 503 on all four attempts (curl 22), no model execution. Replace both downloads with pinned Hugging Face mirror revision 5200d2cffae8121713bec767b4693bdafc0eeb0b. Published pointers: https://huggingface.co/datasets/pcuenq/coco-2017-mirror/commit/5200d2cffae8121713bec767b4693bdafc0eeb0b. Exact original archive sizes 252907541 and 815585330 bytes and independent SHA-256 checks before opening ZIP. Validation image inventory must match all 5000 annotation filenames; only selected 18 members read, no extraction to disk, no images or weights in artifacts. HTTPS-only redirects, no insecure transport, same selection seed/strata and quality gates. New archive reader unit tests cover corruption, missing inventory, traversal and duplicates. Actual download and benchmark remain pending; no claim of accuracy improvement.

## COCO R3.3–R3.8 — selection protocol V2
Run 49296659428 / job 151677759189 on f5cdb90: six regression tests passed, both mirror archives downloaded and SHA-256 verified; zero predictions. Absolute greedy selection failed at bottle/LARGE. The revised pre-model protocol uses actual published polygon raster areas (not annotation metadata alone), source image header checks, global area bounds [.005,.65), original categories and license restrictions. Full candidate inventory counts and exclusion counts are recorded. Deterministic maximum bipartite matching is first attempted on original absolute size bands. If no full matching exists, a clearly versioned CATEGORY_IMAGE_TERTILE_V2 protocol uses one hash-ranked representative per image/category, sorted by actual area fraction, then three rank tertiles per category; maximum matching across all 18 slots is required. Relative size is not absolute size. Both actual absolute band and relative group are retained, along with candidate ranges, matching cardinality, selected IDs, and selection SHA. No model predictions used in selection, no replacement after inference. The benchmark validates frozen identities and reports both size groupings; all original quality gates remain unchanged. No runtime or main changes. Actual full selection and 216 inference requests pending.

## COCO actual R3.9 and canonical branch decision — 2026-12-14

Run 49298790214 / job 151685203819, exact SHA 704e62fcb003a9dc93f02e899457103081a6449f: 216/216 requests completed; technicalIntegrityMet=true; qualityCandidates=[]; strict quality gate FAIL. Manifest SHA-256 7fb57107e0d71826d02f6416ad432ef9ec1e6a80205f1f5efc2e50ebc17fe716; selection SHA-256 7be7df071507d49740cabf8bf9b7eeda2783307ecb8d4c2ed638889df59c15b0. Artifact 16757197252. Do not interpret completion as accuracy acceptance. Existing thresholds remain unchanged (median IoU >= .85, median boundary F1 >= .80, category median IoU >= .75, at least 17 consistent per 18, zero errors/inconsistent).

The earlier separate-branch decision is superseded by the owner's single-main development direction: consolidate research tooling, tests and evidence into main without changing runtime defaults or relaxing quality gates. Main is a development trunk, not a release admission. Quality and release remain HOLD until new exact-SHA evidence passes. All three real-photo workflows run on main with their strict failure conditions intact. Cancelled macOS jobs require fresh successful evidence; no product-quality conclusion can be drawn from cancelled jobs. Do not delete historical branches until ancestry is verified and outstanding qualification is accounted for. Next: inspect per-case mask/prompt and geometry failures, make evidence-driven adapter/refinement changes, and validate on independent holdout photos without tuning to the frozen reference set.
