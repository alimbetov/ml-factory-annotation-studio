# Public PSNC reference V3 — actual CPU benchmark, 2026-12-13

## Immutable evidence

- Tested SHA: `09cb94396e29cd77279d9a6a0b9eff48a4493159`, not the documentation commit containing this report.
- [Run 49140443660, job 151163875177](https://github.com/alimbetov/ml-factory-annotation-studio/actions/runs/49140443660/job/151163875177): FAIL at the actual benchmark, not data preparation.
- [Artifact 16688281602](https://github.com/alimbetov/ml-factory-annotation-studio/actions/runs/49140443660/artifacts/16688281602), downloaded and inspected: ZIP SHA-256 `6c0450c0245066e451cc44db0e19f0814d07f5e4fd900b38fe19359572f6934a`.
- Source archive SHA-256 `92e80b1649a09dbdb11c7010bbfa36a93d04c2606a9202924967b060147bd7a8`; manifest SHA-256 `c0ecada143aca9023e2c05ea13c6b6754746c47ba9af4192b007382c9f6e301b`; suite SHA-256 `4b2248cbc2e0f8a0f2de4b852ffceef6d402c61c303096e8982c8a8bf6b5732a`.
- 20/20 adapter tests; 234/234 matched pairs; 52 eligible (34 LESION,18 LEAF); 50 selected (32 LESION,18 LEAF); 50/50 actual Studio structural preflight; verified four weight digests. Linux x86_64 Intel Xeon 6975P-C, 4 logical CPUs, four threads, Torch 2.6.0+cpu and ONNX Runtime 1.23.2.

## Results

IoU medians at click 6 with failed cases scored zero; latency p95 and RSS as reported. Latency computed over fully successful cases only by original runner; RSS sampled main process, not system or absolute peak.

| Model | Complete/50 | Scored stages/300 | LESION IoU | LEAF IoU | Overall IoU | Prepare p95 ms | First prompt p95 ms | Refinement p95 ms | RSS MiB | Quality criteria |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| SAM 2.1 Tiny | 50 | 300 | .3363 | .8021 | .4543 | 1268.5 | 62.0 | 59.9 | 1232 | FAIL |
| SAM 2.1 Small | 50 | 300 | .3186 | .8000 | .4336 | 1433.5 | 64.0 | 60.0 | 1293 | FAIL |
| EfficientSAM FP32 | 43 | 282 | .1588 | .7357 | .3504 | 40.7 | 991.0 | 1930.6 | 778 | FAIL |
| EfficientSAM INT8 | 41 | 271 | .0880 | .5333 | .1764 | 40.6 | 1398.8 | 2771.8 | 1466 | FAIL |

200 case records, 184 complete, 16 failed, 1153 scored prompt stages out of 1200; 16 failing prompt requests and 31 subsequent stages not executed by case-abort policy. These counts are from the four full report JSON files, not inferred from CI green/red. EfficientSAM internal retry graph calls are not counted as separate benchmark stages. All sixteen failures are exactly "No nonempty candidate consistent with point prompts". FP32: P003, P004, P008, P012, P017, P023, P024. INT8: P002, P004, P006, P008, P010, P011, P012, P017, P023. All failures LESION; LEAF 72/72 technically complete across four models. No lesion case reached IoU .85 within five clicks for any model among fully completed cases. The original runner excludes incomplete cases from reached-by-five numerator even when partial stages exist.

## Interpretation and bounded pilot decision

- No infrastructure or dataset adapter fix is needed on this evidence. EfficientSAM's explicit guard is doing its job; do not suppress it, return inconsistent masks, or convert failure into green qualification.
- Important protocol asymmetry: EfficientSAM selects only candidates matching every original prompt, including after its bounded second graph request; SAM 2.1 selects the highest-confidence nonempty mask and does not require all prompt points to match. Technical completion rates are therefore not equivalent prompt-consistency acceptance. Saved report does not contain per-stage predicted masks or point adherence for SAM; cannot retrospectively certify it. Future common point-adherence measurement and per-stage failure accounting should be separate benchmark revision, preserving V3.
- Tiny is provisional human-supervised local/MOCK pilot candidate only: higher final median IoU than Small in both cohorts, no observed technical case failures, low incremental p95. Small optional alternative. EfficientSAM FP32 experimental (lower sampled RSS, much slower interactive prediction); INT8 not justified as default in this run. Do not change desktop default automatically from this report.
- Leaf final IoU about .80 for SAM does not meet .90 criterion. Lesion medians .34 or less are insufficient for automated acceptance. All four proposedQualityCriteriaMet=false. No automatic clinical/agronomic diagnosis or annotation approval; manual polygon/brush and reviewer workflow remain required. User may pilot manual/assisted annotation subject to existing source/physical UAT limitations; no production release or LIVE admission.
- V3 uses public derived masks and fixed oracle prompts, selected 32/18 after V2 inventory before any inference. Not independent domain golden 50/50; no field-generalization, productivity, or downstream training accuracy claim. Fixed-click negative points may include other lesion components; inspect target definition, prompt protocol and image/mask alignment before attributing poor quality purely to model. No threshold changes or additional dataset selection in this report.
- Decision: preserve actual red benchmark. Data admission PASS, benchmark execution partial 184/200, scored stages 1153/1200, quality 0/4, final production/admission HOLD. No rerun just to obtain green; if further ML work is authorized, first compare a separate box-guided/close-up workflow with a common adherence metric on the same manifest, and then independently reviewed real examples and physical UAT.
