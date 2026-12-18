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


## Adaptive Geometry Runtime — increment 4

Local execution on the same Linux environment: final full pytest **53 passed, 1 skipped in 13.93s** (54 collected; 12 new cases). The native COCO test remains skipped because pycocotools is absent. The four Python files changed/added in this increment match locally executed Git blobs:
- iste_geometry.py 4e0e217bb370c19705b4986f981d7d306e5076aa
- iste_runtime.py 24c503a1dc01b8305d7ce742923cd9bd5881e47e
- test_iste_runtime.py d84197d6c82224934a60892f7eb54ff3c5fb60ee
- qualify_advanced.py ad986699902ecc73343c2563c1499ce69317b88b

### Algorithms and limits

Adaptive dispatch selects a bounded NumPy flat raster only if the full operated mask has <=2,000,000 pixels and either encoded input contains >=4096 characters. Single-character signed COCO differential runs are vectorized and validated; mixed/multi-character decoding falls back to validated intervals; output uses vectorized transitions with a single-character fast path or the existing encoder. This is a heuristic, not an approved numerical policy or a proven globally optimal threshold. Large frames continue to use streaming interval operations, not a full-frame dense buffer. Tests compare decoded outputs and encoded bytes against independent NumPy masks and the original dense-to-RLE route, including mixed codecs and malformed/budget failure. Native COCO and all 3 OS are still mandatory.

Ownership broad phase validates all masks then sweeps sorted first/last foreground linear offsets; disjoint ranges cannot intersect. Overlapping cross-class ranges still require exact intersection; overlapping ranges need not actually overlap in 2D. Worst-case O(n²) remains. No cached mutable authority or bypass of validation. All existing Shared Boundary tests retained, including winding and disconnected denial; no additional general arc/topology qualification.

Canonical ROI crop/lift/patch operates on column-major intervals with explicit bounds, <=2MP local window, exact outside support and no full-frame decode. These are building blocks, not a complete tiled spatial executor. Halo-aware morphology, spatial operation mapping and efficient multi-tile scheduling are still open; current spatial functions remain limited to a 2MP full lab canvas.

Proposal constraint function takes the existing immutable Proposal-shaped interface, expected image identity, prompts, category, target and explicit mode, verifies raw and final point semantics including the clipped positive support, and rejects stale identity, unsupported engine/capability, empty/invalid result. Tests use local immutable fixture classes, not actual repository adapter instances or inference. Model fingerprint admission, authoritative context, explicit ROI restoration, complete prompt/capability matrix and atomic history/evidence remain outside the lab. No model score is modified or treated as class truth.

### Measured same-host comparison

Repeated baseline from parent 85fb99f source and changed kernel, one fresh-process end-to-end measurement each, including input creation and validation. Not p95.

| Case | Before ms | After ms | RSS high-water before / after (new run) MiB |
|---|---:|---:|---|
| 60MP / 200 sparse objects, Protect no-op | 562.201 | 6.185 | 93.652 / 93.652 |
| 1MP / two complementary 500000-run masks, three set ops | 5832.755 | 916.441 | 93.648 / 137.879 |
| Combined 60MP / 199 sparse + one 256x256 fragmented ROI with 32768 intervals | n/a | 653.475 | 93.766 / 94.141 |

Combined case validates the 200-object Protect no-op and separately extracts, patches and verifies the fragmented mask ROI; not a multi-object Transfer and not 200 dense overlapping masks. The dense case uses more high-water memory after optimization (~44.23 MiB difference); it still cannot be treated as UI event-time work. No actual RSS ceiling, input/paint SLA, or 60MP dense success claim. Work/character quotas are experimental and cumulative, not allocation guarantees. Sparse no-op sweep improvement is data dependent. CI now requires 54 executed tests without skips on Linux/macOS/Windows; combined benchmark on Linux/macOS. Parent CI was queued at review. Main/Geometry feature and normative TZ unchanged, no product imports or persisted changes.


## Runtime Stabilization & Native Integration Qualification — increment 5

Feature scope frozen: existing ISTE.01–16 and AI.01–12 only. Lab changes do not import into the product or alter policy, persisted formats, history, model portfolio, release flags, main or Geometry Portfolio.

Actual local Linux / Python 3.13.5 / NumPy 2.3.5 / OpenCV 4.13.0: **60 passed, 2 skipped in 14.25s** (62 collected). Seven added local passes: four independent halo morphology combinations, 60MP ROI and locked neighbor / budget denial, dense dispatch fallback, 200-object overlapping-span ownership and actual cross-class conflict denial. Native COCO and actual GrabCut integration tests skipped due to unavailable pycocotools. CI requires all 62, zero skips, across Linux/macOS/Windows. Actual three ONNX engines remain unexecuted by this lab.

### Runtime changes

- Global interval endpoint sweep replaces repeated pairwise exact intersection in ownership validation. One streaming decoder per region, heap of at most 200 next endpoints; equal positions processed together, so half-open touching ranges are not falsely overlapping. Active category multiplicity preserves same-class overlaps. Conflict-free input is fully consumed/validated; on conflict fail closed. Complexity O(E log n) time and O(n + active categories) cursor/heap memory for E endpoints and n regions, excluding encoded inputs, output and other operations. Planner may still scan donors repeatedly; no full planner worst-case complexity claim. No caching stale authority.
- Dense dispatch now checks an experimental conservative allocation estimate of 128 bytes per operated pixel plus eight times input encoded character lengths against a caller-supplied allocation_bytes (default 256 MiB). If not eligible, exact streaming path; existing work/encoded quotas still apply. This is a heuristic for selected array operations, not a global RSS or allocator bound. No proof of optimal dispatch.
- Tiled morphology uses an immutable canonical source, rectangular writable ROI, tile size 1..512, max 4096 tiles, clipped read-only halo equal to radius (1..16), zero outside image border, exact patch only in interior. All tiles computed before returning pure result; no partial draft mutation. Independent NumPy shift oracle tests tiles 3 and 7, expand/shrink, edge and hole; 60MP fixture uses a small 3x3 ROI, not a full 60MP dense workload. Repeated crop/patch can rescan entire RLE, work quota denial is valid; no universal tiling performance or other spatial-tool tiling claim. Tile allocation estimate checked before dense crop; no global native allocator tracking.
- Actual GrabCut test imports repository studio.opencv_cpu.GrabCutCpu, ImageIdentity, Prompts and Proposal, generates deterministic 64x64 RGB PNG, runs real predict, checks raw prompt consistency and exact constrained Protect/Transfer against independent dense oracle, model fingerprint. Test authored but not locally executed because native COCO import missing; no actual inference PASS claimed. CI adds only lab dependency pins Pillow/Shapely matching existing backend requirements. SAM Tiny/Small and EfficientSAM actual inference, model weight admission and ROI restoration remain open.
- Existing Shared Boundary winding, disconnected corridor, third object and invalid chain tests regress. Full adversarial topology matrix remains open (closed arcs, multiple components, diagonal junctions, ambiguous anchors, barrier redundancy, and general arc extraction). No new feature.

### Repeated local compute benchmark

One warmup then 20 sequential timed samples in a fresh process for each case. Inputs created before timing; nearest-rank p95 (19th of 20); elapsed includes validation within operation. RSS is process high-water sampled after warmup and after last run, not instantaneous or incremental allocation. No GUI/physical input, inference, or SLA claim.

| Case | p95 ms | High-water before / after MiB | Scope |
|---|---:|---|---|
| overlap | 7.871 | 93.891 / 93.891 | 60MP, 200 objects, each two disjoint pixels with overlapping linear envelopes, Protect no-op and full validation |
| dense | 52.380 | 137.867 / 137.871 | 1MP complementary masks, 500000 intervals each, three operations + area checks |

Raw overlap ms: 6.708,6.965,6.691,6.774,6.824,6.941,6.760,6.964,6.800,6.673,6.661,6.663,6.977,8.676,6.984,7.871,6.845,6.728,6.869,7.014.
Raw dense ms: 51.529,49.435,50.405,49.652,49.837,50.218,49.623,49.983,52.013,49.954,51.514,52.380,50.812,49.903,52.864,48.853,52.248,51.215,49.359,51.207.
A pre-sweep measurement under concurrent local processes was 748.527 ms for overlap p95; not directly comparable with the sequential final measurement. Do not infer a controlled speedup from these different conditions.

### Integration contract / remaining admission

Existing Canvas mutation authority, unified History, exact-revision Save, AI provenance and Task Policy remain authoritative. Lab functions return immutable proposal only, not a saved revision. To integrate: capture validated canonical context; compute outside GUI event thread; revalidate exact proposal/affected IDs before confirmation; atomically commit all modified objects and pending evidence with one history entry; durable transaction validates expected revision and policy; reload exact persisted bytes. Current history lacks pending AI/coverage state and current ai_acceptance_events has one event per (asset_id, revision), requiring DEC.02/.03 approved evidence/lifecycle contract before multi-operation save. Local IGNORE remains blocked by coverage representation. No schema or runtime activation authorized. No forced release admission.

Exact locally executed candidate Git blobs: iste_geometry.py 9e7fed515c20fb686075539a82c34b266018118e; iste_runtime.py ef8f31e01c17dcfe68e94d98248e68393e72a00b; test_iste_stabilization.py 97bfb01bd2992029f10b7e2a820738b44d9790b6; qualify_stabilization.py 1a2e7b461539d0731964fa1673ebe0426c17ec79. Parent workflow 50063723027 all three jobs queued at initial review. Final CI must be checked at its own SHA. Specification Freeze and product integration HOLD.


## Consolidation into Geometry Portfolio — owner direction, 17 December 2026

Owner explicitly authorized integration into feature/geometry-portfolio-r1-r7 without waiting for a separate laboratory qualification cycle. This supersedes prior lab-only branch isolation instructions in this README for development-branch consolidation only.

- Fast-forward from 4fb4e8f59e0eaa9112dcdace648d7f6d5ad70ec4 to lab candidate 9ec168c6127d39bca4cb12adbdb8a6413a2f2683: 28 commits, 14 added files, no divergent history. Main unchanged. Lab ref retained as reproducible pre-consolidation baseline.
- ISTE laboratory CI now runs on the combined development branch as well. Existing 62-test, native import and zero-skip checks unchanged; existing Geometry workflows not weakened. Separate lab GREEN is not a prerequisite for further integration work. Actual results still required before claiming qualification or release.
- Branch consolidation is complete; application integration is not. Existing experiment modules remain isolated. No production import, Canvas behavior, model registry, policy, persistence, schema, export or release flags changed. Prior local 60 PASS / 2 SKIP is historical candidate evidence, not new exact-SHA execution.
- Next development work: reuse one canonical kernel, connect existing Proposal and Canvas draft path under explicit eligible semantic context, implement atomic multi-object history/evidence and durable Save only with approved contracts. DEC.01–06, native/AI/GUI and resource evidence remain open. No auto activation, no merge to main, no false PASS or bypass of existing release gates.

All further ISTE development is directed to feature/geometry-portfolio-r1-r7; no new feature scope. This is an engineering integration decision, not a production admission or approval of all pending architectural choices.


## Unified Geometry & Semantic Territory Runtime Integration — first editor slice

Owner-directed development in feature/geometry-portfolio-r1-r7; no separate lab admission, no new functional scope or main merge.

- One shared interval/ownership kernel now lives in backend/studio/iste_geometry.py, exact bytes of lab kernel 9e7fed515c20fb686075539a82c34b266018118e. Lab import shim uses it; shared proposal constraint implementation likewise lives in backend/studio/iste_proposal.py. Spatial algorithms not yet moved into product routes.
- Existing backend/studio/cv2d_geometry.py converts validated canonical Polygon/RLE objects to the shared planner, preserves unchanged object bytes, emits exact RLE when changed, checks result with existing independent semantic raster consumer. Current editor preview explicitly limited to <=2MP because the existing validation and preview decode full masks; no 60MP GUI qualification.
- Existing ClientWindow exposes explicit ISTE contour / AI Preview action. Single current SEMANTIC_SEGMENTATION policy, current taxonomy pin, versioned DRAFT, known region intents, no pending mask operation, no typed attributes; other profiles and ordinary tools unchanged. Hidden and locked objects protected, donor deletion denied. This is a per-action development scope guard, NOT new durable exclusive policy authority; normal editing is not subject to global ISTE ownership enforcement.
- Manual DRAW candidate: choose Protect or Transfer, compute in existing worker, check unchanged context before and after exact before/after semantic map and per-object count confirmation, then one existing Canvas._commit_draft and one Undo/Redo. No new history owner. Changed donors lose prior intent; existing Save fills explicit UNKNOWN and asks user for fresh task facts. No fabricated ISTE-specific durable evidence or background approval. Existing v8 writer is unchanged. No automatic save, no submission/training admission.
- AI: existing actual immutable Proposal object can enter constrained preview, with current image identity and prompts; raw proposal unchanged. AI ROI route denied in this first slice. No AI draft mutation or save because current one-event revision provenance cannot express constrained multi-object operations. Existing ordinary AI acceptance unchanged outside this explicit action. No actual inference measured here.
- Added two actual Qt workspace scenarios (Protect and Transfer) with existing worker, generated preview pixmaps, scripted modal choices, Undo/Redo and ordinary v8 Save/Reopen, in tests/desktop/test_universal2d_revision_draft.py. They are authored, not locally executed: PySide6 and pycocotools unavailable. Existing CI runs this file.
- Local shared-kernel regression after moving implementation: 60 passed, 2 skipped in 13.94s; native COCO and actual GrabCut still skipped. Local Git blob hashes verified: core 9e7fed515c20fb686075539a82c34b266018118e; proposal bbc1b5fdf3d966210c7e47ccd61cf512dfbfbacd; lab shim aa9262620d0844e25e57490c23c49e3b57e9237f; lab runtime 9fbf1e18c4df752d87366cc2da3ac325d3d7fe2f. This is isolated regression, not full integrated Desktop PASS.

Remaining: DEC.01 durable exclusive authority and closed mutation surface, DEC.02/.03 pending evidence/coverage and exact multi-object AI acceptance, all other tool routes, complete inspector, resource protocol, actual native/Qt/AI CI. No new schema/format/registry or release gates changed. No claim that this first editor slice completes ISTE.R1 or product admission.


## Complete Native Runtime Integration — material-local Protect and writer guard

Owner directs all ongoing development to feature/geometry-portfolio-r1-r7. At the start of this change, the old laboratory branch 9ec168c was an ancestor of 8161b218 (11 commits ahead, 0 behind). Its history is safe to retain via the integrated branch. The lab ref is not deleted by this change; regression workflow now targets the integrated branch only.

- Shared spatial/advanced/runtime implementations moved to backend/studio (relative imports only); lab modules are compatibility shims. Local Git blob SHA equality of six transformed files verified. On the transformed isolated suite: **60 passed, 2 skipped in 14.52s**; native COCO and real GrabCut skipped due to missing pycocotools. No Qt or integrated writer execution locally; PySide6 is unavailable.
- New explicit material-local ISTE Protect toggle in existing ClientWindow, available on clean saved versioned DRAFT with saved Geometry Intent Evidence, single current semantic policy, current taxonomy, known region intents, no attributes, <=2 MP. Mode resets on load/reopen; not a new persisted policy field or global authority.
- Canvas._commit_draft and history transfer use the same guard while mode is active. Normal DRAW/FREEHAND and existing BRUSH/ERASER candidates run through exact Protect. Existing brush sampling is unchanged (not the laboratory continuous capsule gesture). New/modified supported region uses actual source tool; unchanged support preserves object bytes. Unknown/bounds/approximate intent is not promoted. Locked/hidden objects preserved; other geometry-creating/reclassification/mask-operation routes entering this guard denied rather than silently converted; history validates exact ownership before stack mutation. Explicit Transfer action remains available using current Preview. After a donor's intent is invalidated, subsequent ISTE operations may be blocked until a legitimate region claim is available; no automatic origin inference.
- On active mode Save, existing TaskFactsDialog must select the same single policy SHA; existing v8 writer receives optional iste_policy_sha, checks policy inventory/taxonomy/attributes/ownership inside transaction, rechecks current policy before publication. Fresh coverage facts only. No new table/schema/operation evidence and no claim of distributed atomicity across separate authority DB. This is a guarded writer path, not complete persisted exclusive policy for every writer. Ordinary non-ISTE routes retain behavior.
- Normal AI accept button in active mode opens constrained Preview instead of immediate legacy acceptance; tooltip/accessibility clarifies. No new AI evidence; actual acceptance still HOLD. Separate versioned saved mutations/negative are refused while mode active.
- Added AutoProtect Qt button scenario to existing parameterized history/save test, direct guarded writer conflict/stale-policy rollback, and native existing-region Brush/Eraser raster oracle. All three authored and unexecuted locally. Existing 62-case core CI thresholds unchanged.
- Remaining: actual Canvas wiring for Shared/Magnetic and other topology tools (kernel now shared), exact continuous Brush and Transfer/Eraser gesture qualification, large-frame preview/async guard and budgets, complete inspector, all AI engine proposals and pending evidence lifecycle, DEC.01–06 and versioned exclusive authority/evidence. The current synchronous guard is limited to <=2 MP; no input SLA claim. Main unchanged; no new branches or model portfolio changes.


## Complete Native Runtime Integration — closed Polygon lifecycle (17 December 2026)

Owner-approved continuation in the unified Geometry feature branch, without new feature IDs, experimental branches, schema changes or main merge.

- The canonical bridge now optionally reconstructs editable simple closed polygons after Protect/Transfer instead of always converting modified polygon-origin regions to RLE. Decode exact occupied pixels (existing <=2MP editor bound), build grid-edge rectangles from contiguous runs, union and remove redundant collinear vertices. Only one valid simple ring without holes, <=5000 vertices, within the native edge-work preflight is considered. Re-rasterize with the actual existing COCO consumer and accept only zero symmetric-difference area. No tolerance, approximate contour or artificial gap. Hole/multi-component/point-touching/invalid/complex/mismatched result remains exact RLE. Bound at 2048 run rectangles per attempt, <=8 attempts and <=8MP cumulative recovery raster input per planner operation; these are development heuristics, not measured native allocation/SLA limits.
- Existing Canvas.edit_vertices routes manual vertex move/insert/delete, closing-edge midpoints and whole-polygon translation through active Protect. One unlocked, existing region of the same category, validated simple contour and explicit existing REGION_CONTOUR claim required. Fully clipped result preserves the old object. Explicit valid vertex-only edit with unchanged pixel support is retained so adding a midpoint is not silently discarded. Changed contour may have different vertices or RLE; drag-release clears stale handle index. The original known sourceTool is retained as origin of an explicitly edited region, not new operation provenance or review approval. Ordinary inactive-mode behavior remains unchanged. AI/contrast contour refinement is deliberately denied in active Protect until its own constrained acceptance/evidence route exists; it cannot be misclassified as a manual edit.
- Existing ISTE action also offers explicit selected-mask recovery (active Protect, unlocked visible mask, known region intent, no unfinished gesture/mask operation). Compute in existing worker; retain exact source context and recheck before and after confirmation, commit through existing unified History. Preserve object ID/category/known origin. If exact simple polygon unavailable, retain RLE without new history. No durable AI event is invented. This is not full AI acceptance.
- Added six native test cases (five recovery topology cases and one intersection/containment/touching/same-class/self-intersection scenario). Extended existing AutoProtect Qt scenario with closing-edge insertion, translation, brush-to-RLE and explicit RLE-to-Polygon, independent COCO decode equality and Undo chain, existing Save/Reopen. New cases authored, NOT locally executed; PySide6 and pycocotools unavailable.
- Re-executed existing 62-case shared kernel suite locally: **60 passed, 2 skipped in 14.42s**. All 14 Python files of that suite and its shared dependencies verified by Git blob equality to current remote source. This is an actual unchanged-kernel regression, not execution of the newly changed canonical bridge or GUI. Native COCO/actual GrabCut still skipped.
- Remaining within same integration package: actual Qt and COCO results, Shared/Magnetic Canvas, topology/morphology GUI, exact continuous brush gesture, actual AI acceptance and pending evidence/coverage, durable authority, complete inspector and >2MP editor runtime. No production admission or specification freeze claimed.


## Complete Native Runtime Integration — spatial Canvas routes

- Shared Boundary uses the existing DRAW pending open trace and ISTE action, with two selected unlocked regions of different classes. The initial route rounds canonical points to integer grid vertices, requires orthogonal segments and horizontally or vertically aligned end anchors, derives a rectangular writable corridor with a two-pixel margin, expands the trace to unit grid edges, then delegates to the same anchored partition kernel. Third support, invalid anchors, ambiguous partition, empty territory and conflicts are rejected. Exact before/after preview and one existing Canvas history commit; unchanged object IDs/classes and unaffected bytes preserved. No arbitrary freehand diagonal path, closed boundary editing or live shared-boundary drag claim. No new persisted origin codes; explicitly confirmed edits retain existing known region origin.
- Magnetic Boundary: hold Shift on vertex-drag release in active Protect. Derives logical-screen scale from the Canvas image rectangle, uses 6 logical px entry and 8 canonical px displacement cap, discovers local grid interfaces of visible foreign class unions, rejects ambiguous nearest edges, then uses the same protected vertex commit. Existing core hysteresis remains available, but live drag hysteresis and physical DPR qualification are not implemented. Bounded canonical bridge still uses the existing COCO statistics/validation route (may decode full masks).
- Expand/Shrink: existing object context menu opens radius 1..16 and exact before/after confirmation. Calls existing tiled halo runtime over the object's occupied bounding box expanded by the radius, clipped to image. Expand uses Protect, Shrink frees support without background approval. One existing history mutation, origin retained on explicitly confirmed region edits; exact Polygon recovery when eligible, otherwise RLE.
- Active Protect Brush/Eraser now uses one shared capsule_stroke implementation for the entire quantized pointer path, existing editor radius 1..100, bounded row chunks and work budget. Lab brush wrapper retains radius 1..16 and now reuses the same footprint function. No subpixel or full-frame 60MP brush claim; synchronous commit still needs actual UI latency measurements.
- Preview now reports changed object area and, for spatial proposals, component/hole counts, plus exact class-union coverage, total assigned and unassigned pixels. This is not a persistent complete Territory Inspector.
- Actual local Linux core regression: **66 passed, 2 skipped in 14.35s** (68 collected). Six new executed cases: shared open trace and denials, local magnetic edge discovery and threshold, four capsule radii (1,8,25,100) against independent NumPy point-to-segment oracle and budget denial. Local modified blobs match remote: iste_spatial.py 4f86fdf2222ae07c063c49a6ba4d75af8a537780; test_iste_spatial.py f2daf5bc5a2e93c101f174939debd9578924f950. Native COCO and actual GrabCut remain skipped; no new inference PASS. Existing 3-OS regression gate now requires 68 tests, zero skips/errors/failures.
- Extended existing AutoProtect Qt scenario with actual open trace action, two-object area/union/history assertions, existing morphology callback and independent raster oracle. Added native magnetic scale/hidden-object case. These new integration tests are authored, not locally executed; PySide6 and pycocotools unavailable. No native GUI qualification claim.
- All changes in feature/geometry-portfolio-r1-r7; no new branch, schema, persistent policy flag or model portfolio change. Remaining: general shared/magnetic gestures and qualification; Merge/Split identity/lineage and actual GUI; AI atomic acceptance and pending evidence, complete durable semantic authority, full inspector, >2MP GUI and resource evidence. Existing AI preview-only restriction remains. Local manual operations use existing guarded Save, not a new versioned ISTE evidence format.


## Complete Native Runtime Integration — bounded pending AI evidence lifecycle

- Development remains in feature/geometry-portfolio-r1-r7; no new feature, branch, SQLite table or user_version. The existing one-event-per-revision AI table remains authoritative. New explicit record version LOCAL_AI_ACCEPTANCE_ISTE_1 carries ISTE_AI_PENDING_1, the original full COCO RLE Proposal, prompts, image identity, engine/fingerprint/score, Protect/Transfer mode, local protected IDs, policy digest and before/after ordered canonical-object-list SHA-256. Bound pending record to 16 MiB; outer record has additional 64 KiB allowance. No inference accuracy or independent weight attestation claim.
- Existing ClientWindow accepts confirmed constrained AI result into the active material-local Protect draft only on a clean saved v8 revision, with ordinary prompts, no ROI and no Smart Contour source. Other contexts remain preview-only or denied. One pending event per saved revision; subsequent geometry commits denied until Save or Undo. Existing History snapshots include pending evidence when present, count it in the existing byte budget, and restore/remove it atomically with geometry and intent. Undo then new edit clears Redo including abandoned evidence. No separate history, no automatic publication.
- Existing guarded v8 writer replays the exact raw proposal with current saved source, verified prior intent, policy, taxonomy, protected IDs and prompt contract; checks confirmed geometry and intent, records the event in the existing revision/task/intent savepoint, and verifies publication. Changed donor claims and ambiguous mixed prompt origin remain UNKNOWN, not invented. Explicit fresh Task Facts are still required. No training/review admission. Legacy AI acceptance remains on its original path.
- Historical AI reader and restore provenance consumer now recognize the distinct record version, verify canonical bytes and prior saved object/taxonomy/intent context, and replay the exact confirmed result. Restore still requires the existing independent backup SHA and v8 opt-in. This is development code; exact replay stability across native library releases, all other consumers, whole-chain deletion detection and version fence for older binaries remain open. No claim of a globally mandatory persisted ISTE policy.
- Added ten native cases: 2 modes x 4 outcomes (success/reopen/restore verification, altered preview digest, altered raw mask, injected publication failure), Canvas pending-history case, and actual ClientWindow action with real Proposal class fixture (not inference), preview, Undo/Redo and Save. These are authored, not executed locally: PySide6 and pycocotools unavailable.
- Actual local existing core suite: **66 passed, 2 skipped in 14.15s**. This suite does not cover the new AI persistence, Qt or restore code. Native COCO and actual GrabCut remain skipped. 68-case core gate unchanged.
- Remaining in this same package: actual native CI and all four engine inference qualification, multiple pending operations and full Merge/Split lineage, ROI/Smart Contour constrained acceptance, general Shared and live Magnetic, Gap/Fill, persistent inspector, >2MP editor, allocation/latency, mandatory semantic authority and complete consumer compatibility. The prior RLE-to-Polygon durable writer guard also needs explicit exact conversion proof. No new schema or release gates bypassed; production admission remains open.
