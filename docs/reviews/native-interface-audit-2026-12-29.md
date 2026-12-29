# Native macOS interface audit — 2026-12-29

## Scope and identity

- Repository: `alimbetov/ml-factory-annotation-studio`, fresh clone of `main`.
- **Tested source SHA:** `e4ec9d4c2449bf317bae49364806d601fc3a0a32`. Remote `origin/main` matched this SHA immediately before this report was written.
- macOS 15.6 (24G84), Python 3.12.7, PySide6/Qt 6.12.1, `QT_QPA_PLATFORM=cocoa`, native Retina display. Isolated MOCK workspace; no production data or LIVE connection.
- Actual native Qt windows were shown and exercised with Qt mouse clicks and widget actions. This is a selected local interface audit, not a packaged `.app`, four-engine AI, complete UAT, or release admission.

## Executed

| Route | Result | Evidence |
|---|---|---|
| Native launch, MOCK login, navigation through all nine sections | **PASS 9/9**; each selected page was visible | [navigation result](evidence/native-interface-2026-12-29/navigation.json), [screenshots](evidence/native-interface-2026-12-29/01-page.png) through `09-page.png` |
| Native layout, dark/light, normal/focus, requested 1280×800 and 1440×900 | **FAIL**: two visual findings below | [measurements](evidence/native-interface-2026-12-29/layout.json), [normal editor](evidence/native-interface-2026-12-29/1280-dark-normal.png), [focus editor](evidence/native-interface-2026-12-29/1280-dark-focus.png) |
| Compact navigation, MOCK entry, shell catalog/editor | **PASS 3/3** | [native Qt JUnit](evidence/native-interface-2026-12-29/native-qt-junit.xml) |
| Polygon controls/editing, photo removal/history, zoom | **PASS 8/8** | [workflow JUnit](evidence/native-interface-2026-12-29/native-workflow-junit.xml) |
| Native GUI video import, ROI, SARA, COCO, backup and reopen | **PASS 1/1** with existing test fixture | [workflow JUnit](evidence/native-interface-2026-12-29/native-workflow-junit.xml) |
| MOCK two-role submission, rework, approval | **FAIL 1/1** on an unintended warning during reviewer identity change; final approval and receipt checks completed | [workflow JUnit](evidence/native-interface-2026-12-29/native-workflow-junit.xml), [warning stack](evidence/native-interface-2026-12-29/reviewer-warning.txt) |
| Inspector tabs reachability, two parameters | **INCONCLUSIVE 2/2**: test demanded exact 1440×900 but native macOS restricted window height to 826; assertions stopped before reachability checks | [native Qt JUnit](evidence/native-interface-2026-12-29/native-qt-junit.xml) |

The two selected pytest invocations produced 12 passes and 4 failures in total. One failure is the Canvas area criterion, one is the reviewer warning, and two are the window-size test oracle on this physical display. Navigation and layout probes are additional to those pytest cases. The 1440×900 layout probe received 1440×824; the inspector test received 1440×826.

## Reproduced product findings

### AS-DEF-087 — Focus Canvas area below existing gate (REOPENED)

Open the editor at 1280×800, activate Focus Mode on macOS. The existing `test_professional_workspace_canvas_and_retained_actions` requires Canvas area at least 90% of editor area. Actual native ratio is **0.8807076** (Canvas 1214×691, editor 1270×750); the independently measured light theme is 0.8807. At requested 1440×900, physically clamped to 1440×824, measured ratio is 0.8876 in both themes. Normal mode meets its 60% threshold (0.6275 at 1280×800). Expected: existing 90% Focus threshold on supported viewport. Impact: less workspace for annotation; native visual gate fails. Suspected cause: retained editor chrome/spacing on the physical macOS viewport. Fix SHA: none; no product code changed. Existing regression: `tests/desktop/test_ui_final.py::test_professional_workspace_canvas_and_retained_actions`.

### AS-DEF-105 — Editor material status is clipped (OPEN, P2)

Open the editor in normal mode at 1280×800 or the physically available 1440×824. The metadata label contains `960 × 600 px · Черновик · UNLABELED · ревизия 0 · Требуется классификация материала`, but its text needs **522 logical px** while only **425 / 489 px** are available. The screenshot cuts the final instruction at `Требуется классифи…`; this repeats in dark and light themes. The tooltip gives a reason/action but does not display the complete metadata line. Expected: full state available visibly or through an accessible full-text presentation. Impact: a required next action is partially concealed. Suspected cause: a single unwrapped label shares a row with the title and status without eliding/full-text fallback. Fix SHA: none. Suggested regression: assert visible or accessible full text at both actual native widths and themes.

### AS-DEF-106 — Reviewer shows a false warning on identity switch (OPEN, P2)

In a MOCK two-role flow, open the reviewer queue, select an accepted `plants` submission, claim it and return it for rework. Submit the corrected revision and start the second review. On changing reviewer identity to `reviewer-industrial`, the dialog shows **`Unknown accepted submission`** although no industrial package was selected. The same action continues and the later `reviewer-plants` approval and archive/receipt checks succeed. Native `test_two_role_review_smoke` fails because it records this warning. The diagnostic stack shows `identity.setCurrentText → reload → queue.clear → inspect → service.package_is_cv2d`, which tries to inspect a stale selected `plants` row under the new identity. Expected: identity switch clears the old selection without an error, then loads only the new queue. Impact: false error during legitimate review and a failed retained regression. Backend admission remains intact; no unauthorized decision was observed. Fix SHA: none. Regression: `tests/desktop/test_two_role_review_smoke.py::test_two_role_review_smoke`.

## Test-environment finding

`test_inspector_tabs_full_reachability[False/True]` asserts exact 1440×900 window size before checking tabs. The actual physical desktop only granted 1440×826 in that test. This is a macOS window-size/test-oracle mismatch on this machine; tab reachability is **unverified**, not a proven product failure. A future run should use a display that grants 900 logical px or make the test's viewport precondition explicit without weakening its reachability check.

## Limits and next step

No product fixes were made in this batch. This audit did not validate LIVE services, real model inference, packaged Desktop, or all available buttons. Fix the three registered interface findings in a separate increment, then repeat affected native tests and exact-SHA CI. Do not infer a release PASS from the selected passes here.
