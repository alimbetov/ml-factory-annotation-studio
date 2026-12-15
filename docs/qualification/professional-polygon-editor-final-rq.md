# Professional polygon editor FINAL-RQ

Scope: RQ.1–RQ.11, main only. Existing desktop CI remains authoritative; targeted JUnit and exact SHA provenance are uploaded on each OS. No result is accepted from source presence or a queued workflow.

| Gate | Evidence required |
|---|---|
| RQ.1 | All required current-head workflows succeed; no stale SHA |
| RQ.2 | Actual list double-click Qt test |
| RQ.3 | Zoom/Pan canonical matrix |
| RQ.4 | Active object isolation and invalid drag |
| RQ.5 | Hidden/locked mutation and history matrix |
| RQ.6 | Invalid drag rollback and no history entry |
| RQ.7 | Pixel-aligned magnifier grid and rendering |
| RQ.8 | COCO raster equality for insertion/deletion, translated raster and history |
| RQ.9 | 5000-vertex kernel timing in JUnit, provisional p95 < 500 ms; not full GUI latency |
| RQ.10 | Three independent OS jobs, same SHA |
| RQ.11 | Physical operator UAT, not inferred from offscreen Qt |

## Physical UAT (record per OS and display)
Record commit SHA, OS/version, screen resolution, scaling, mouse/trackpad, operator and date. Open a bound MOCK material, create two polygons. Verify single-click selection, double-click handles, drag and cancellation, edge insert/delete, object translation, hide/show, lock/unlock, undo/redo, focus, magnifier at 8x/16x, invalid geometry rollback, save/reopen and export. Repeat with 5000 vertices and HiDPI. Capture screenshots or recording and report defects. Record PASS only after actual observation. No physical result is claimed by this document.

Local visibility and locks are UI safeguards, not authorization. Existing RLE and server contracts unchanged.
