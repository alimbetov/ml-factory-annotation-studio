# ISTE R1 kernel laboratory — behavior review

Baseline: MLF-AS-ISTE-TZ-R1 v1.3, 4fb4e8f59e0eaa9112dcdace648d7f6d5ad70ec4. Experimental branch only; not an admission to current Geometry ENG.RQ or an approved policy/schema extension.

## Actual local checks

Run from repository root: python -m pytest -q experiments/iste_r1/test_iste_geometry.py

Standalone files executed locally with Python 3.13 and pytest: 15 passed, including all 262144 ordered 3×3 binary mask pairs (786432 union/intersection/difference comparisons with integer bitset oracle), codec examples and random roundtrip, malformed inputs, multi-donor, locks, nested transfer, same-class overlap, no-op, budget and cancellation. Native COCO interoperability and large image RSS/latency are NOT qualified. Repository CI has not executed this lab. Experimental work/character quotas are not measured RSS or approved production limits. Pairwise validation is quadratic in object count; optimize only after equivalent independent verification.

## Proposed operator behavior

| Situation | Default Protect | Explicit Transfer | Other options / disposition |
|---|---|---|---|
| New region crosses foreign class | Clip only candidate; old objects unchanged | Subtract from all unlocked foreign donors and add to target | Strict reject as an optional policy, not implemented |
| Existing target edited | Replace its support with clipped proposal; empty clip is no-op | Union old support and allowed candidate; never silently replace | Brush addition must explicitly construct old union stroke; preview before commit |
| Fully contained candidate | No new object | Inner region and exact hole in outer donor | Specialized Nested eligibility/topology still open; test covers set difference only |
| Protected donor | No cross-class overlap | Exclude locked pixels, preserve donor | Explicit strict reject for any protected intersection could be policy option; no forced unlock |
| Complete donor consumption | New object clipped | Deny entire plan pending deletion/identity/reference contract | Future explicit deletion confirmation, not implemented |
| Same-class overlap | Allowed; preserve separate IDs | No implicit merge; protected pixels excluded | Merge only as separate admitted action |
| Multiple foreign objects or same-class duplicate donors | Clip all foreign support | Subtract from every affected donor, not just first | Exact final global overlap validation |
| Old cross-class conflict | Deny ordinary mutation | Deny ordinary mutation | Explicit legacy repair route remains separate, not implemented |
| Shared boundary | Not a Protect/Transfer switch | Local partition of fixed union | R2, anchor/third-class checks, not implemented |
| Ambiguous boundary or gap | No automatic fill | No automatic winner | R3/R5 proposals or IGNORE per coverage authority |
| AI positive point removed by clip | Reject final candidate | New explicit proposal and confirmation if eligible | Post-constraint prompt gate not implemented in lab |
| Stale/invalid/budget/canceled | No mutation | No mutation | Caller must supply context/authority, confirmation, history and durable transaction |

Recommendation: default Protect, explicit Transfer, no automatic priority by class code or inference score. Show affected pixels and object IDs; exact preview before confirmation, no automatic deletion. Keep diagnostic Semantic Map read-only. All choices remain subordinate to DEC.01–06 and the existing 16 function/12 AI requirement scope.

The lab Region is a minimal immutable computational fixture, not a persisted object or new product entity. The plan function does not validate actual taxonomy, Geometry Intent, session, revisions, locks from trusted authority, user confirmation, attributes, provenance or consumer contracts. No GUI, writer or AI integration. No release or development flags changed. Do not merge into main or Geometry feature branch before approved admission.


## Territory Behavior Laboratory — increment 2 (17 December 2026)

Actual local Python 3.13.5 Linux execution: `python -m pytest -q test_iste_geometry.py test_iste_spatial.py` from the lab directory: **26 passed, 1 skipped in 12.85s**. Native pycocotools is not installed; pip could not resolve the package in this environment. No native COCO PASS. The three new Python blobs were checked against locally computed Git blob hashes (11b8ebb59c85439d9c77c27c0e3940b6e7ff5416, 496097ad9d0a5ac4793f54135a211e456594c28e, 8315056bddc29bd467cc2e397baf563e493adff5).

| Package | Implemented / exercised | Not qualified |
|---|---|---|
| RLE | Existing exhaustive 786432 exact comparisons; native COCO test covers 100 random pairs and 300 native output comparisons if installed | Native codec execution local SKIP; CI required |
| Protect/Transfer | Existing-target and locked/multi-donor/no-op checks retained | Full combinatorial policy/identity/evidence matrix |
| Nested | OpenCV FG8/BG4 checks: 7×7 outer minus 3×3 inner yields 40 px, one component, one hole; column-boundary adjacency check | Independent topology oracle beyond fixtures, specialized nested eligibility |
| Shared | Explicit unit grid-edge chain, fixed A/B anchors, bounded int32 queue, exact two-pixel reassignment in 8×6 fixture; deny locked/third/invalid endpoint/jump/outside support | General arc extraction, ambiguous/disconnected and diagonal topology matrix, GUI/ROI mapping |
| Magnetic | Nearest grid edge, enter/exit hysteresis, hard image cap, equal-distance ambiguity stays unsnapped | Actual logical-pixel zoom/DPR mapping, edge discovery, UI |
| Brush | Integer swept capsule, horizontal/diagonal/single stamp, Protect clips foreign support; uses existing plan for Transfer | Actual Transfer/Eraser gesture matrix, continuous subpixel pointer path, GUI |
| Resources | Sparse interval operations 1/10/25/60 MP; high-run generator safely denied on quota | Dense supported workload, 200 objects, actual spatial large ROI, physical UI, process RSS limits |
| Integration | Design mapping below, no application imports of lab | Actual Canvas/AI/History/Persistence and authority |

### Local resource data

Each fresh child process generated two overlapping low-run rectangle masks and measured 10 batches of Union/Intersection/Difference including exact area verification (30 checks/size). Transfer measured once. Nearest-rank p95 of ten batch samples equals their maximum. Adversarial alternating-run generator deliberately denied on work/encoded-character quota; not a successful dense mask processing case.

| MP | Shape H×W | Input RLE chars | Set batch p95 ms | Transfer ms | Process high-water before/after MiB | High-run denial |
|---:|---|---:|---:|---:|---|---|
| 1 | 1000×1000 | 2015 | 7.846 | 8.545 | 93.758 / 93.758 | PASS |
| 10 | 2500×4000 | 8022 | 31.335 | 33.515 | 93.629 / 93.754 | PASS |
| 25 | 5000×5000 | 10022 | 48.094 | 44.615 | 93.633 / 93.758 | PASS |
| 60 | 6000×10000 | 20023 | 79.300 | 88.144 | 93.758 / 93.758 | PASS |

The difference of high-water marks can be zero even when allocations occur; these values are not instantaneous or incremental allocation measurements. No UI or AI SLA claim. The planner's pairwise validation remains O(n²) in object count; interval processing work depends on run count and repeated validations, not just image pixels. Spatial lab uses a full bounded canvas ≤2 MP, not canonical tiled ROI on 60 MP. Queue is int32 with at most one entry per pixel; native allocations, NumPy temporaries and Python overhead still need measured accounting. Snap uses canonical distances in lab: default 6/9 with hard cap 8, effective exit ≤8; no physical-screen threshold claim.

### Existing Canvas & AI compatibility (design only)

| Lab interface | Existing integration target | Admission guard |
|---|---|---|
| Mask, combine, area | backend/studio/geometry.py checked_rle/coco_stats and cv2d_geometry.py | prove native codec and canonical validation parity before replacing any existing decoder |
| plan / shared / brush | desktop/app.py Canvas._commit_draft and existing StudioJob | validated snapshot/context + exact preview; lab Region has no trusted lock/role/intent/attributes |
| snap | existing canvas coordinate transform and pointer/vertex handling | use actual logical pixels, DPI/zoom and existing geometry tool semantics; no hidden mutation |
| AI raw proposal | segmentation.Proposal and roi_inference.restore_proposal, existing SamProcess | immutable raw identity; post-constraint prompt consistency; reject stale, unsupported, out-of-budget proposals |
| Pending operation | existing unified history | current history tuple lacks pending AI/coverage; DEC.02/.03 unresolved |
| Durable save | cv2d_revision_draft versioned transaction | current AI evidence PK(asset_id,revision), ordinary save zero AI events; approved versioned revision evidence and authority needed, not solved in lab |

New experimental workflow .github/workflows/iste-territory-lab.yml runs only on the lab branch; requires native imports and zero skipped tests across Linux/macOS/Windows. Linux/macOS resource runs separate; Windows resource probe not supported by resource module. Workflow dependency pins are lab-only (NumPy/COCO aligned to backend pins, selected OpenCV headless pin). No production dependency or release flag changed. Actual GitHub workflow result must be checked at final candidate SHA. Geometry and main branches remain unchanged. Do not merge or activate before specification/architecture decision and foundation admissions.


## Advanced Territory Intelligence Laboratory — increment 3 (17 December 2026)

Actual local Linux Python 3.13.5, NumPy 2.3.5, OpenCV 4.13.0: final `python -m pytest -q test_iste_geometry.py test_iste_spatial.py test_iste_advanced.py`: **41 passed, 1 skipped in 13.70s**. Native COCO remains unavailable; previous exact SHA 82c0b31 workflow 50061959773 was queued at initial review. CI now requires 42 collected, zero skipped/errors/failures on each of three OS; actual results not inferred. New/changed source and tests verified by matching local Git blob hashes.

| Scope | Disposition |
|---|---|
| .01–.04 | existing interval ownership/Protect/Transfer/nested set operations; additional 120 deterministic random multiclass scenarios (including deny), locked donor preservation |
| .05 | two exact anchored partition fixtures, including winding grid-edge path; disconnected corridor denied, existing negative tests retained |
| .06 | existing canonical snap candidate only |
| .07 | actual pure Transfer stroke and selected-object Eraser; no implicit background, locked/empty target denied |
| .08 | explicit unowned connected gap proposal, bounded area and Manhattan thickness proxy, two distance maps, ties remain unresolved; not automatic gap detection or commit; actual coverage/closure authority still required |
| .09 | exact complement candidate in fixed corridor, third support denied; no model inference, anchor/topology acceptance or prompt lifecycle qualified |
| .10 | removal primitive via Eraser; Uncertainty Zone with local IGNORE evidence remains HOLD |
| .11 | OpenCV Watershed proposal with explicit unresolved support; class seed ownership and union check; no automatic ridge assignment |
| .12 | bounded connected-component fill within explicit allowed mask; reject border escape; no inferred image barriers or class |
| .13/.14 | exact union with explicit survivor, selector partition with explicit new ID/class; product identity/reference/attribute/lineage authorization still OPEN |
| .15/.16 | disk dilation/erosion, exact writable ROI, Protect/Transfer expand, Shrink only Protect; current full bounded canvas ≤2MP, no tiled mapping |
 
Additional binary-mask validation rejects nonbinary values, floating dtype and non-2D arrays. Shared requires one 4-connected corridor. None of these lab functions writes a canonical annotation, AI acceptance event, taxonomy or policy.

### Measured workloads

Fresh local child processes, one end-to-end sample each (including generation and validation), no percentile or GUI SLA claim.

| Case | Workload | Elapsed ms | RSS high-water before / after MiB | Result |
|---|---|---:|---|---|
| objects | 60MP, 200 disjoint 50-pixel intervals, 4 classes, Protect no-op and validation | 540.235 | 93.766 / 93.891 | Exact no-op and identity PASS |
| dense | 1MP, 2 complementary alternating masks, 500000 foreground intervals per mask, 2000001 encoded chars total, three set operations | 5906.766 | 93.637 / 97.387 | Expected areas 1000000/0/500000; difference equals input bytes |

Work/char accounting for operations respectively 1295662/1175058 and 11000030/8000027; setup has separate quotas, not included. Resource probes are not equivalent to production allocation accounting. Dense mask cost and quadratic validation are actual optimization targets, not PASS against UI p95. No combined dense 60MP/200 objects, no 60MP tiled spatial operation. Windows resource experiment remains unavailable with resource module. No new production dependencies/schema, no GUI integration. Experimental algorithm coverage is not ISTE functional acceptance; DEC.01–06, native COCO CI, exact-SHA, policy, lifecycle/evidence, resources and human pilot remain open.

Do not merge experimental branch or bypass Geometry Portfolio admission. Next work should focus on measured run-count and validation bottlenecks, then complete topology/prompt/authority contracts rather than add new features.
