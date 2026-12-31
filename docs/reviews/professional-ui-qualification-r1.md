# Universal2D professional UI qualification R1

Status: **IN QUALIFICATION; Release Candidate admission OPEN**. Source: `2743e319ee298d8ad60cb160632814563e9d3075`, main. Initial UI correction: `b4d9c12dafa267b16b6917d36e1542887e3b520a` (pushed). This report records actual execution, not complete physical UAT.

## Corrections

| Defect | Reproduction | Correction and retained regression |
| --- | --- | --- |
| AS-DEF-089 / 105 | Wrapped dirty/saved metadata changes Canvas coordinates after drawing a rectangle; Windows 60 failures and Linux 59 failures in editor controls on source SHA. | Reserve two native text lines; full tooltip/accessibility text. Retain actual rectangle geometry assertions and add unchanged viewport assertions across dirty/saved state. |
| AS-DEF-102 | Native large-font Dataset Manager reaches 727 px against existing 720 px allowance. | Reduce empty layout spacing; preserve fonts, all eleven actions and populated split selector checks. |
| AS-DEF-100 | macOS QMessageBox ignores window title, leaving mask-history scope absent. | Include scope in visible dialog content; inspect visible heading and retain revision/evidence/error assertions. |
| AS-DEF-108 | Native reviewer requested 1366×768 becomes 1366×773 in both themes. | Reduce empty outer spacing; extend compact geometry regressions to 1366×768, including wide native action hints. |

The existing Qt theme, 36 px controls/20 px icons, splitters, guards, storage and annotation contracts remain authoritative. No new engine or experimental admission.

## Actual evidence

Host: macOS 15.6 arm64, 16 GiB RAM, Python 3.12.7, PySide6 6.12.1, native cocoa Retina DPR2. `pip check` passed; project NumPy pin 1.26.4 retained.

All evidence in this section was collected on the **uncommitted correction candidate**. Embedded runner `sha` fields identify its base, not a clean tested commit. [Source/evidence hashes](evidence/professional-ui-qualification-r1/candidate-provenance.json) bind the actual files. Exact-SHA CI must be evaluated separately.

| Execution | Result | Evidence / limits |
| --- | --- | --- |
| Polygon/editor controls/refinements, Dataset Manager, professional workspace, UI-final | **264 PASS**, 115.85 s | [JUnit](evidence/professional-ui-qualification-r1/editor-controls-after.xml); offscreen Qt |
| Native selected user routes | **17 PASS, 1 FAIL**, 25.43 s | [JUnit](evidence/professional-ui-qualification-r1/native-selected.xml); failing schema-selector test requires 1440×900, physical screen granted 1440×824. Later assertions of that test are not qualified. |
| Native 22 windows × Light/Dark × 1280×800/1366×768 | **88/88 PASS**, previously 86/88 | [Before](evidence/professional-ui-qualification-r1/native-layout-before.json), [after](evidence/professional-ui-qualification-r1/native-layout-after.json); actual Qt screenshots/geometry, visual fixtures are not business acceptance |
| SAM 2.1 Tiny actual CPU worker | **15/15 PASS** | [Result](evidence/professional-ui-qualification-r1/ai-tiny.json); real public coffee/chelsea fixtures, pinned local weights |
| SAM 2.1 Small actual CPU worker | **15/15 PASS** | [Result](evidence/professional-ui-qualification-r1/ai-small.json); positive/negative prompts, accept, brush/eraser, Undo/Redo, Save, asset switch, reopen, exact COCO mask pixels, box, cancellation/recovery |
| Keypoints, 60 MP, 4096 slots / 4096 edges, DPR2 | Within existing thresholds | [Result](evidence/professional-ui-qualification-r1/keypoints-slots.json): pan p95 7.583 ms, paint 8.544 ms, full gesture 29.624 ms, history 4,716,436 bytes, incremental peak RSS 30.83 MiB |
| Keypoints, 60 MP, 4096 slots / 8192 edges, DPR2 | Within existing thresholds | [Result](evidence/professional-ui-qualification-r1/keypoints-edges.json): pan p95 7.743 ms, paint 8.792 ms, full gesture 32.042 ms, history 4,741,036 bytes, incremental peak RSS 31.81 MiB |

Native selected passes include normal actual move/insert/delete, populated manager, mask history, joint bbox/points save/history/recovery, managed Keypoints review, six independently read dataset profiles, and two-role return/resubmit/approval. These are native QTest interactions with an isolated MOCK authority; they do not establish production authentication or independent human acceptance.

## Before / after

Reviewer 1366×768, native Retina, Dark. Before the requested height was exceeded; after all actions fit at the exact size.

![Before](evidence/professional-ui-qualification-r1/reviewer-before.png)
![After](evidence/professional-ui-qualification-r1/reviewer-after.png)

Earlier material-header and Focus evidence remains in [the native interface audit](native-interface-audit-2026-12-29.md); its old-SHA results are not transferred to this candidate.

## Remaining qualification predicates

| Scope | Executed / remaining |
| --- | --- |
| U1 inventory | [29 classes, 984 construction/handler/availability/shortcut records](evidence/professional-ui-qualification-r1/ui-source-inventory.json). Static inventory does not prove execution of every element. Current layout uses QSplitter, not QDockWidget. |
| U2–U3 design/workspace | Existing shared theme retained; targeted layout and Focus regressions pass. All physical resolution/font combinations still require evidence. |
| U4 tools / U12 functional | Retained actual editor regression routes run; complete per-tool lifecycle matrix and physical human acceptance remain open. |
| U5 Keypoints | Native joint history/recovery and dense resource runs completed. Larger physical schema-selector layout precondition not met on this display. |
| U6 AI | Real Tiny/Small completed; not all admitted engines, packaged application, or accuracy qualification. |
| U7 image/video/scientific | Scientific TIFF/DICOM native admission remains HOLD under current contracts; no importer enabled. Remaining actual video/large-image routes must be recorded. |
| U8–U9 workflow/export | Native MOCK two-role and all six retained recipe profiles pass; production authentication and independent human review remain open. |
| U10 platforms | Native cocoa 1280×800 and 1366×768/DPR2 completed. Other sizes/scales and Windows/Linux physical qualification not claimed. `qualify_ui_final --sizes` adds explicit requested-size coverage; native DPR compared to actual widget DPR, offscreen scale gate unchanged. |
| U11 resources | Keypoints thresholds observed; initial geometry stress reproduced complex-polygon paint p95 84.793 ms >33 ms (AS-DEF-109). Corrected candidate results below; long-duration soak and physical reference-host matrix remain open. |

SLA retained from existing Geometry/Keypoints contracts: paint ≤33 ms, input ≤100 ms, history ≤256 MiB, overlay ≤512 MiB, incremental RSS ≤768 MiB. No threshold relaxed.

Baseline CI: [Desktop run 52564334887](https://github.com/alimbetov/ml-factory-annotation-studio/actions/runs/52564334887), exact source SHA above; Windows/Linux editor failures reproduced locally. Cancelled macOS execution is incomplete evidence. No candidate CI PASS is implied before an exact-SHA run finishes.

## Dense polygon correction — AS-DEF-109

Base: `b4d9c12dafa267b16b6917d36e1542887e3b520a`; fix: introducing commit. [Source/evidence provenance](evidence/professional-ui-qualification-r1/cache-candidate-provenance.json). Initial correction CI is [Desktop 52796042988](https://github.com/alimbetov/ml-factory-annotation-studio/actions/runs/52796042988); three jobs were queued when inspected, not qualified.

Confirmed root cause: source and vertex full-viewport rasters together exceed the existing 32 MiB display-cache subdivision on Retina. The fallback redraws 5000 handles every frame. Cache the visible handle bounding rectangle at exact physical-pixel alignment; coordinate labels retain their existing path. Shared32 MiB/512 MiB limits, all vertices, hit targets, authoritative geometry, Undo/Redo and output bytes remain unchanged. No sampling or simplification.

| Measurement | Before | After |
| --- | --- | --- |
| Complex polygon paint p95 | 84.793 ms | **15.320 ms** |
| Overall paint p95 | 84.793 ms | **14.101 ms** |
| Direct mutation→paint p95 | 46.742 ms | 46.788 ms |
| Qt vertex release→paint p95 | 52.925 ms | 53.166 ms |
| Retained history | 58,235,365 bytes | 58,235,365 bytes |
| Incremental native peak RSS | 174.031 MiB | 204.563 MiB |

[Before JSON](evidence/professional-ui-qualification-r1/geometry-resources-before.json), [after JSON](evidence/professional-ui-qualification-r1/geometry-resources-after.json). Both are isolated native cocoa DPR2 runs on the same 16 GiB Mac. The old runner incorrectly called native execution offscreen and recorded requested viewport as actual; the updated runner records actual platform and viewport1440×822 separately from requested1440×900. Before actual viewport was not recorded; no full-resolution physical qualification is inferred. After all existing resource predicates passed; synchronous completed-paint timing is not physical event-to-display latency.

Regression evidence: new bounded-cache test fails before at DPR2 (`KeyError: vertices`, allocation rejected), passes after. Full professional polygon suite: [94 PASS at100%](evidence/professional-ui-qualification-r1/polygon-100.xml), [94 PASS at200%](evidence/professional-ui-qualification-r1/polygon-retina.xml). [11 native cache/Keypoints sibling cases PASS](evidence/professional-ui-qualification-r1/cache-native.xml). Pixel equality checks compare bounded raster with the retained full-viewport raster at neutral/fractional/clipped pan and first/last selected handles; zero additional changed pixels. Existing premultiplied-raster versus direct RGB32 rounding (maximum4 channel units in diagnostic) is not caused by this correction. Retained mutation, Undo, content invalidation and budget-fallback checks pass. All results in this paragraph are candidate-tree evidence, not clean exact-SHA CI or independent admission.
