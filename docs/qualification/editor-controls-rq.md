# MLF-AS-GAZ-EDITOR-CONTROLS-RQ
Baseline: 05ed037cf6f91b02af801734ae2984a327c65e93. Feature Freeze: bug fixes and qualification only.
Actual Qt offscreen tests run in existing Desktop Mock tests matrix on Windows, macOS and Linux.
Mandatory step executes test_polygon_controls_regression.py and test_editor_controls_actual.py before the wider suites.
The new suite has five scenarios parameterized for normal and Focus Mode (10 cases); existing polygon suite adds two cases. No tests deleted, skipped or weakened.

| Scenario | Evidence |
| --- | --- |
| Polygon / Finish / Undo / Redo | existing project-mode actual mouse tests |
| Rectangle | actual two corners, degenerate box rejection, draft and committed history |
| Move / Insert / Delete | tool button + canvas clicks, exact coordinates and history |
| Brush / Eraser | actual press/move/release, connected mask pixels, exact mask history |
| SAM positive / negative / box | actual tool clicks, prompt coordinates and labels, explicit acceptance gate and Escape |
| Save / Restore | native shortcut and database revision/readback |
| Focus Mode / shortcuts | both modes, platform key bindings, F11, Enter, Escape |

Fixes: clear stale selected vertex on committed Undo/Redo; lock category switching while unfinished geometry exists; require available class for Finish. No server or Data Factory changes.
Status: tests authored, runtime admission OPEN pending exact-SHA results. SAM prompt tests do not run actual SAM inference; existing model-specific qualification remains required. Offscreen Qt does not substitute for physical desktop UAT.
