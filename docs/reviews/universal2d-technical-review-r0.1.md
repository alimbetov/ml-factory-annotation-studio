# Universal2D technical review R0.1 and batch A
Reviewed SHA: 86d5089ca252595a7ac5a5d8e9460f74d300e5be. Scope IMAGE_2D only. Design candidates are not authority or wire schema changes.
| ID | Finding | Disposition |
|---|---|---|
| TR.01 | semantic_binding.bind_material rejects no assignable instance classes; classification-only and normal-only workflows blocked | B: task-aware binding and review path, do not simply remove guard |
| TR.02 | materialRules min/max and positive labels do not encode per-class negative/unknown | B: explicit scope/completeness revision evidence |
| TR.03 | SARA local coverage and object completeness not proof of dense semantic background | B: explicit reviewed pixel coverage; default ignore |
| TR.04 | imageDisposition NEGATIVE is object absence, not normal condition | B: separate task-scoped condition |
| TR.05 | typed_attributes applicability requires selected category; MATERIAL attributes REVIEW only | B: evaluate reuse, no generic automatic normal attribute |
| TR.06 | OBB orientation and outside-image corners ambiguous; square not heading | A: candidate policy and reject invalid target projection |
| TR.07 | existing class compiler validates instance COCO and five adapters | C: extend with task-specific label spaces, preserve exact historic bytes |
| TR.08 | dataset-summary v1 schema additionalProperties=false | D: explicit version, independently recompute, backward compatibility |
| TR.09 | hash and boolean cannot prove authority/review | B/D: independently approved evidence pinned to revision, policy and manifest |
| TR.10 | smoke != quality | E/F: separate engineering and actual reviewed photo evidence |

## Batch sequence
A geometry kernels + targeted tests; B task semantics + evidence; C class compiler; D desktop preview/registry and package version; E external six consumers; F SARA, exact SHA, human UAT and merge. CV.0 pending full Desktop on reviewed SHA: hygiene, external training, classical CPU success; Desktop and Competitive PRO queued at inspection. Do not activate new user profiles while CV.0 open. Candidate computation can be developed independently without changing runtime behavior.

## Batch A implementation
cv2d_geometry.py uses existing validation, coco_stats and NumPy/Shapely; no new dependency. AABB raster XYWH/XYXY/normalized CXCYWH and separate continuous diagnostic; semantic map same-class union, cross-class reject, default IGNORE, UINT8/UINT16 and pixel counts; OBB minimum rectangle from polygon or exact RLE occupied cells, clockwise image-coordinate corners, axis angle (not heading), deterministic equal-area tie and reject outside image for target normalized export. The semantic bool is only a computation argument, not approved coverage. All-ignore preview allowed, training admission must reject; zero-background preview is not training authorization. No pixel-mask PNG, mapping compiler, UI, DB, delivery or training adapter activation. Candidate OBB axis width/height not long-edge heading; numerical tolerance and deterministic tie reviewed before public schema. Candidate tests verify literal rotated rectangle, independent Shapely rectangle area/enclosure, raster holes, one pixel, overlap, mapping guards, dtype and bounds. Runtime pending. Scope no 3D, new AI model, Java or historical exchange change.

Batch A memory hardening: semantic histogram uses bounded chunks; RLE hull scans the smaller axis and avoids full occupied-index lists. Added tall/thin geometry and multi-chunk histogram regression. This bounds those intermediate allocations only; full image memory/time profiling and large-workspace admission remain open.
