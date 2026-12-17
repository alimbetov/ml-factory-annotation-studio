# ENG.R1–R2 — Consolidated Geometry Foundation
Version 0.3, 17.12.2026. **A1 ACTIVE DESIGN / A0-G OPEN / A2 NOT ADMITTED.**
Repository `alimbetov/ml-factory-annotation-studio`, main only. Normative TZ v1.5 §13.8 at `658c0b09c41c3531ee0e5f08cfe4d5d0f8728bd0`. Exact reviewed source tree `d4b16413a06413f7427889037a2e269a6870cdc7`. This document supersedes the local historical ENG.R1-FINAL preparation v0.2 (87 requirement IDs, source a1334b0f3f344cdf5fb96d9ae3f43c53248810d6); it is not a new requirement set. All approvals, runtime evidence and admission gates remain explicit.

## 1. Baseline reconciliation and A0-G
Both complete Git trees compared. 41 Desktop Python paths, 40 unchanged blobs, 1 changed (dataset_manager.py). No new/deleted Desktop paths. Core app.py, client_shell.py, smart_contour_ui.py, video_preview_ui.py, concept_ui.py, geometry.py, service.py, cv2d_revision_draft.py and cv2d_task_policy.py verified on current SHA. Prior all-Desktop lexical review carries source identity for unchanged files only; it is not current runtime PASS or complete AST/call graph. Changed backend boundaries db.py, workspace_restore.py, cv2d_dataset_recipe.py, mock_dataset.py and changed tests/docs require reconciliation. Consumer source lock comparison: 53/53 matching Git blobs (not a complete consumer verifier run). Exact-SHA Desktop and applicable CI not yet complete at inspection; prior SHA results historical. A0-G exit OPEN. Do not start dependent runtime changes until admitted.

| Existing P0 | Geometry dependency and disposition |
|---|---|
| ML.01 six-profile export | Preserve guard; required at affected export/D2, not independent geometry design |
| ML.02 human quality | Approve protocol at A2; real evidence D1/D3 |
| ML.03 storage consumers | Geometry-specific consumers at A1; full storage closure A0-F; no CAS switch |
| ML.04 version fence | Existing v7 kept; any schema/authority change requires corresponding fence |
| ML.05 capacity | Existing bounds unchanged; A2 geometry resource budget separate |
| ML.06 recovery | Retain existing storage/revision contract; affected evidence change requires atomic save/restore and fence |
| ML.07 leakage | Preserve current quarantine; no new export/training admission |
| ML.08 exact SHA | A0-G affected regressions, each dependent gate and final required CI |
| ML.09 governance | Non-force lease; effective required checks verification remains OPEN |

## 2. Consumer reconciliation (44 grouped touchpoints)
C01–C43 preserve previous inventory identities; C44 added for changed Dataset Manager. Role labels are draft semantic dispositions, not independent review of every access site. Source anchors identify functions, not all call paths. No change to approved geometry or wire bytes. Existing kernel/authority retained unless an approved contract proves a minimal change necessary.

| ID | Path / anchor | Symbol | Role | Disposition / invariant |
|---|---|---|---|---|
| C01 | desktop/app.py:104–202 | Canvas state, set_asset, gesture query/cancel | PREVIEW/MUTATE | Common state query; preserve separate pending polygon semantics |
| C02 | desktop/app.py:215–290 | set_overlay | READ/PREVIEW | Existing 5 modes; new read-only worker views after A2 |
| C03 | desktop/app.py:306–349 | set_tool, editable_object, edit_vertices | MUTATE | Explicit dispatch, protected geometry |
| C04 | desktop/app.py:470–509 | paint_stroke | MUTATE | Retain raster semantics; one history entry |
| C05 | desktop/app.py:510–559 | _remember, undo, redo | MUTATE | One history owner; pending undo separate; evidence conditional |
| C06 | desktop/app.py:560–586 | remove_object, image_rect, map_point, canonical_point | MUTATE/READ | Legacy clamp retained; new shape raw mapping |
| C07 | desktop/app.py:773–923 | key/focus/move/release, vertex selection | PREVIEW/MUTATE | Capture and cancellation, no stale release |
| C08 | desktop/app.py:923–1073 | mousePressEvent, finish_polygon, cancel_pending | MUTATE | DRAW explicit; unknown mode reject; preserve BOX two-click |
| C09 | desktop/app.py:1358–1438,1650–1678 | tool rail, shortcuts, selector | READ/MUTATE | One selector; no new controls before gate |
| C10 | desktop/app.py:1736–1746,1822,1872–1902 | cancel, confirm, discard, load_asset | MUTATE | Invalidate previews before context replacement |
| C11 | desktop/app.py:1908,1941,1959,1988 | discard derivative, prepare, tile, import | MUTATE/PERSIST | Common guard; preserve existing business contract |
| C12 | desktop/app.py:2149–2184 | category, finish, history, dirty | MUTATE | Objects-only dirty today; evidence-only change must not vanish |
| C13 | desktop/app.py:2186–2263 | object visibility, menu, selection | READ/MUTATE | Visibility not semantic exclusion; stable object identity |
| C14 | desktop/app.py:2275–2445 | AI prompts, run, accept | PREVIEW/MUTATE | Manual acceptance; epoch and saved-revision check |
| C15 | desktop/app.py:2464–2518 | change_tool, overlay, action capability | READ/MUTATE | Button and direct handler parity |
| C16 | desktop/app.py:2529–2646 | contrast/AI refine, insert_all_midpoints | PREVIEW/MUTATE | Stale preview, atomic topology |
| C17 | desktop/app.py:2652–2750 | reclassify, postprocess, separation, remove | MUTATE | Invalidate/revalidate affected evidence |
| C18 | desktop/app.py:2752–2927 | disabled_action_hint, update_state, save | READ/PERSIST | One guard query; save failure preserves durable revision |
| C19 | desktop/app.py:2928–3094 | negative, approval, augmentation, export, submit, close | REVIEW/EXPORT/PERSIST | No alternate handler bypass |
| C20 | desktop/client_shell.py:342–358 | resolve_workspace_edits | MUTATE | Clean draft with active translation currently not detected |
| C21 | desktop/client_shell.py:470–483,890–891 | update_state, open_source_family | READ/MUTATE | Unfinished edit/translation guard |
| C22 | desktop/client_shell.py:1292–1373 | workspace_attributes | PERSIST | No competing mutation; revision-bound attributes |
| C23 | desktop/client_shell.py:1588–1648 | open_task_evidence | PERSIST | No active gesture; stale revision denial |
| C24 | desktop/client_shell.py:1772–1779,1856 | _ready_to_submit, stage_submission | EXPORT | Reject unfinished edits; retain wire guard |
| C25 | desktop/smart_contour_ui.py:77–112 | allowed, detect | PREVIEW | Translation guard and stale job result |
| C26 | desktop/concept_ui.py:53,109 | allowed, accept | PREVIEW/MUTATE | Keep existing dev-only activation; no expansion |
| C27 | desktop/video_preview_ui.py:23–26,80–108 | idle, run | PREVIEW | Translation guard, reject stale context |
| C28 | backend/studio/geometry.py:75–126 | validate_objects | PERSIST | Canonical Polygon/RLE strict fields, no new geometryType |
| C29 | backend/studio/service.py:403–458 | _insert_revision, attributes, save | PERSIST | Single existing transaction; atomic geometry/evidence only approved extension |
| C30 | backend/studio/service.py:618–935,1120 | AI, negative, approve, augment, overrides | PERSIST/REVIEW | All revision writers require evidence invalidation analysis |
| C31 | backend/studio/coco_import_transaction.py | commit | PERSIST | No inferred shape origin from COCO |
| C32 | backend/studio/cv2d_revision_draft.py:125–193 | save_task_draft, read_current_task_draft | PERSIST | Separate DRAFT revision, immutable evidence, not generic intent |
| C33 | backend/studio/cv2d_task_policy.py:127–160,206–248 | _revision, _facts | REVIEW | Strict revision keys; coverage is not object intent |
| C34 | backend/studio/cv2d_submission.py | build, validate, assert_current | EXPORT/REVIEW | Existing v3/v3.1 strict payload and replay |
| C35 | backend/studio/mock_submission.py | geometry_wire, geometry_local, validate | EXPORT/REVIEW | Retain legacy mapping |
| C36 | backend/studio/mock_outbox.py | stage, send, reconciliation | EXPORT | Exact receipt/operation, no mutable package |
| C37 | backend/studio/mock_review.py; backend/studio/semantic_export.py | decide, export_semantic_revision | REVIEW/EXPORT | Independent exact-revision decision |
| C38 | backend/studio/mask_operation_evidence.py:15–68; backend/studio/ai_provenance.py | record, read | PERSIST | Existing operation-specific provenance, not general shape intent |
| C39 | backend/studio/sara_review.py | local_report, record | REVIEW | Keep strict SARA, no inferred child approval |
| C40 | backend/studio/workspace_restore.py; backend/studio/restore_provenance.py; backend/studio/db.py | verify, version guard | PERSIST | Structured draft BLOB integrity; full pre-open fence/recovery OPEN |
| C41 | backend/studio/cv2d_dataset_recipe.py; backend/studio/mock_dataset.py; backend/studio/mock_dataset_export.py | preview, freeze, historical locks, export | EXPORT/REVIEW | Preparation only; near-duplicate quarantine; legacy guard retained |
| C42 | desktop/exchange_semantics.py:28–49 | validate_semantics | EXPORT/REVIEW | Wire/local canonical validation retained |
| C43 | desktop/instance_separation_dialog.py:43–74 | seed canvas, preview | PREVIEW/MUTATE | Explicit confirm; invalidate on seed changes |
| C44 | desktop/dataset_manager.py:198–240 | configure_recipe, freeze_recipe | READ/EXPORT | Changed since prior baseline: near-duplicate warning and deny; no geometry writer |

All Desktop paths and blobs (exact baseline):
| Path | Git blob | Reconciliation |
|---|---|---|
| desktop/__init__.py | 9926d19b813b9ee7ea40006ea8a05c41207fc9e2 | UNCHANGED; earlier lexical candidate review |
| desktop/api_contract.py | 4fd24018483bbccc04c8a76a675ec987ad365d6c | UNCHANGED; earlier lexical candidate review |
| desktop/app.py | 5171e60bf577fac280a7df11b125bbd4d13c5d20 | UNCHANGED; earlier lexical candidate review |
| desktop/client_shell.py | 18949bb6f4a8b75b1f8a61190ac28975458fd9db | UNCHANGED; earlier lexical candidate review |
| desktop/concept_ui.py | ee5a69043eedf1756fff6b5ff15e9476dac9e3d8 | UNCHANGED; earlier lexical candidate review |
| desktop/connection_dialog.py | 41543d2f08743f73a07b3153f3b9bce5edb5ee19 | UNCHANGED; earlier lexical candidate review |
| desktop/connection_profile.py | 66a5d016954d4e7ca6ef066e0e440cb31787554e | UNCHANGED; earlier lexical candidate review |
| desktop/connection_recovery.py | ee1fac2b2c55109a1e1cd8ac207ccb1de14411f9 | UNCHANGED; earlier lexical candidate review |
| desktop/cv2d_task_dialog.py | 63f0dcfd47e6bee8f934cbfda538f5e511e18053 | UNCHANGED; earlier lexical candidate review |
| desktop/dataset_manager.py | 573414eab8a0d46f1a700bdac3773b8a014de36c | CHANGED; C44 |
| desktop/exchange_context.py | bb327b8122173915b172f0b0c019c0145f6e414f | UNCHANGED; earlier lexical candidate review |
| desktop/exchange_download.py | b624ec91c93c348637303220631c2f75a9626c9b | UNCHANGED; earlier lexical candidate review |
| desktop/exchange_outbox.py | 61c6523ec090ec7c7a0fe272d3b15a4e0c62160d | UNCHANGED; earlier lexical candidate review |
| desktop/exchange_repositories.py | ec7399637c4c9673f33e92f01251fa8fa20a899c | UNCHANGED; earlier lexical candidate review |
| desktop/exchange_semantics.py | a1b7f850ff79c152a92f972fc72f19146f690030 | UNCHANGED; earlier lexical candidate review |
| desktop/history_paging.py | f2a9a2a5843e333a7f80fba6aba3ec41676f1a8a | UNCHANGED; earlier lexical candidate review |
| desktop/instance_separation_dialog.py | f2d379189cc2a432289de832f08467378dfd81a8 | UNCHANGED; earlier lexical candidate review |
| desktop/jobs.py | a0f02512cdb73a3780e6e97ed33331fe004c5360 | UNCHANGED; earlier lexical candidate review |
| desktop/live_api.py | b3c9c700e303995e35be6f50d473ba691db39c8c | UNCHANGED; earlier lexical candidate review |
| desktop/live_intake.py | 15ac0e2d5a069f753fdc11b5f445499338871a3f | UNCHANGED; earlier lexical candidate review |
| desktop/live_workspace.py | ce2cb284a31e50c05b5180807433600191542a63 | UNCHANGED; earlier lexical candidate review |
| desktop/mask_postprocess_dialog.py | b0f448f3ece00804514a97db8211149545a11f8a | UNCHANGED; earlier lexical candidate review |
| desktop/native_refresh_store.py | 76ea63b438279ced8f29f8f49ba5183310bd17e3 | UNCHANGED; earlier lexical candidate review |
| desktop/oidc_foundation.py | 8c94e4757fac8a4f8a2dc0baaf03f0b543bbabdc | UNCHANGED; earlier lexical candidate review |
| desktop/oidc_login.py | 759f061019bd41493dae76d5a5498ec5fbe192fc | UNCHANGED; earlier lexical candidate review |
| desktop/pkce.py | dbd331429249fcd833dc09f56e2de317b66875bc | UNCHANGED; earlier lexical candidate review |
| desktop/preparation_dialog.py | b0eabf2076c94d8d0a8fa4e339a8b663e2f446f8 | UNCHANGED; earlier lexical candidate review |
| desktop/rest_transport.py | 5064e7a30829d61ded16d0078ac56b349f5584af | UNCHANGED; earlier lexical candidate review |
| desktop/rotation_preview_dialog.py | 02d927c1e3c2eac42c4954edd65d56325f67e742 | UNCHANGED; earlier lexical candidate review |
| desktop/sam_process.py | 7286663b97e4862f6e324840ce51d44e4c0d2ffc | UNCHANGED; earlier lexical candidate review |
| desktop/session_coordinator.py | 671fb519556c6015b77b053d473b9219909b6948 | UNCHANGED; earlier lexical candidate review |
| desktop/signed_storage.py | f3242f69553be54a05faf427f106a6fb6bc76d22 | UNCHANGED; earlier lexical candidate review |
| desktop/smart_contour_ui.py | e940ca51cd273cbb0b4db86c726c7c9cd750bcc4 | UNCHANGED; earlier lexical candidate review |
| desktop/source_family_dialog.py | a3363e968fb50a97e0e730f7ebb2c7cc983d9016 | UNCHANGED; earlier lexical candidate review |
| desktop/studio_icons.py | ab674d434d18fc4e401386a8b13446c8d9943ed2 | UNCHANGED; earlier lexical candidate review |
| desktop/studio_theme.py | 99d2a7446430c822c1c4da30568e20a2217ad94c | UNCHANGED; earlier lexical candidate review |
| desktop/task_repository.py | 816c7662aa1af2d63ae16900de4c9b9dbc16f7a2 | UNCHANGED; earlier lexical candidate review |
| desktop/taxonomy_picker.py | 0953b2d9e37f6042796556f38ea6b665d2b2f8a7 | UNCHANGED; earlier lexical candidate review |
| desktop/team_lead_dialog.py | 471e865ca6009547154b282d5c664ac1adad43d9 | UNCHANGED; earlier lexical candidate review |
| desktop/video_preview_ui.py | 29cf27a5b0ae1061380c1f819db0ce3d0ad86057 | UNCHANGED; earlier lexical candidate review |
| desktop/workspace_history.py | 5f45ae25216cb5c431ec8c436017cd4d7777ef6b | UNCHANGED; earlier lexical candidate review |
The unchanged blob is not proof of semantic non-consumer status. Remaining AST/indirect callbacks, test/scripts/schema/consumer coverage and independent review OPEN. No N/A without agreed proof.

## 3. Logical decisions for A1 (candidates for acceptance)
### TZ.01 — Geometry authority
RETAIN canonical Polygon/RLE, immutable annotation_revisions and existing project taxonomy. validate_objects reconstructs known fields; CV2D _revision requires exact keys and canonical object equality. Existing task draft saves a separate DRAFT and evidence in one transaction, but does not bind generalized per-object shape origin/intent in ordinary save. LOCAL_MASK_OPERATION_1 is specifically an operation replay record. Neither is a generic intent authority. Do not encode intent in typed business attributes, geometryType, vertex count, hidden flags or unversioned wire fields.

Logical binding needed: exact project + pinned taxonomy/policy/guideline digest + material/image digest + saved revision/content digest + object ID + canonical geometry digest + source tool/intent claim. Separate claims from independent review; no self-hashing envelope. Use existing evidence/revision authority if an approved compatible extension can express it, otherwise smallest versioned extension must be explicitly approved, with reader/writer, migration/version fence, recovery and review/export impact. This document does NOT approve table, column, DTO, wire or physical evidence format.

| Geometry intent candidate | Detection | Instance/semantic segmentation | OBB |
|---|---|---|---|
| Verified region contour | Derived extent subject to review | Candidate exact region only with evidence | Derived qualified extent |
| Axis-aligned bound | Candidate extent | DENY precise region | Candidate zero angle only with verified intent |
| Oriented bound | Derived AABB candidate | DENY precise region | Candidate verified orientation |
| Approximate region | Extent only if verified | DENY precision claim | Conditional qualified extent |
| Unknown/stale | Affected new profile blocked | No fabricated region | No inferred orientation |
Classification/anomaly retain current task-specific facts. Legacy annotations unchanged, not retrospectively relabelled. Every candidate remains subject to profile/independent review and current export guard.

### TZ.02 — Mutation authority
Canvas owns one object list and history. Proposed query separation: pending multi-click draft; active pointer capture (vertex/translation/stroke/future shape); AI prompt/proposal; global worker; dirty saved-state comparison. Preserve legal pending vertex undo, legacy Pan/Zoom and existing lock semantics. No second history, persistent gesture journal, new editing framework or new geometry type. Use existing geometry_gesture_active and thin common guard helpers after A1. Distinguish blocked from explicitly cancelled. Capture asset/revision/draft generation/object/class/taxonomy/mode/dimensions; validate context again at commit. No preview writes.
| Event | Proposed result |
|---|---|
| Valid create/edit | Canonical candidate, validate full affected list, one coherent mutation/history/signal |
| No-op/invalid/cancel | Zero changes to geometry/evidence/history/dirty/durable revision |
| Pointer focus/capture lost; context switch | Cancel/invalidate before replacement; late release cannot commit |
| Tool/overlay/class/selection switch | Reject or explicitly cancel active gesture; existing legacy pending behavior retained |
| Save/submit/approve/import/augment/postprocess/AI acceptance | Same guard in UI and direct handler; no active competing mutation |
| Undo/redo | Existing history owner; restore draft content only, never resurrect reviewer approval |
| Failed save | Previous durable revision unchanged, local valid draft retryable |
| Worker result | Accept only exact captured context; stale callback dropped |
Confirmed source risks: shell resolve_workspace_edits ignores translation; several shell/Smart Contour/video guards check pending/stroke/vertex drag but not translation; mousePressEvent final else implicitly draws; on_canvas_changed compares only objects; _remember snapshots objects/mask_operation. These are static findings, not a reproduced runtime failure count. A2 regression tests must preserve legacy behavior and verify direct handler parity.

### TZ.06 — Semantic coverage
| Exact revision claim | Inside eligible region | Outside | Affected new admission |
|---|---|---|---|
| WHOLE_DOMAIN with verified completeness/intent | Confirmed class | Background 0 | Candidate only |
| FOREGROUND_ONLY with verified eligible contour | Confirmed class | IGNORE | Qualified partial supervision only |
| UNKNOWN, absent or stale | Diagnostics only | IGNORE | Block |
| Bound-only/approximate/ambiguous | No invented region truth | IGNORE, or block if ambiguous overlap | Block affected precise-region profile |
| Cross-class conflict | Report conflict | No overwrite | Block |
| Same-class eligible overlap | Union | Per coverage claim | Candidate only |
All-IGNORE is not a training target. Hidden objects do not disappear from truth. Geometry/class/image/revision changes invalidate or revalidate exact claim atomically; no implicit carry-forward from augmentation/undo. No change to existing CV2D strict facts or historical evidence.

### Compatibility decision matrix
Legacy object/COCO, CV2D v3/v3.1, current task evidence v3/set v1, SARA and dataset snapshot: RETAIN strict existing contracts. New intent-dependent profile remains BLOCKED until approved versioned binding, save/reopen and actual consumer tests. CAS-primary excluded. AABB/OBB/Semantic previews must not persist derived data or mutate geometry/history. Unknown intent cannot create qualified semantic supervision.

## 4. Existing 13 operations regression inventory
These exact source test functions are candidates, not executed results. Paths are under tests/desktop. Reused modes and shortcuts, five existing overlays POLYGON/MASK/COMBINED/DIFF/ALL_MASKS. No new mode exposure.
| Operation | Mode / shortcut | Handler | Test candidate | Actual current result |
|---|---|---|---|---|
| Polygon | DRAW / P | mousePressEvent → finish_polygon | test_polygon_controls_regression.py::test_polygon_button_history_and_project_admission | OPEN |
| Rectangle | BOX / R | mousePressEvent → finish_polygon | test_editor_controls_actual.py::test_rectangle_undo_redo_and_invalid_corner | OPEN |
| Move | MOVE / M | select_vertex_for_drag / move_vertex / translation | test_professional_polygon_editor.py::test_actual_mouse_edge_delete_and_translation | OPEN |
| Insert vertex | INSERT / I | insert_edge_midpoint | test_editor_controls_actual.py::test_move_insert_delete_via_visible_tools | OPEN |
| Delete vertex | DELETE / D | delete_vertex | test_editor_controls_actual.py::test_move_insert_delete_via_visible_tools | OPEN |
| Brush | BRUSH / B | paint_stroke | test_editor_controls_actual.py::test_brush_eraser_connected_stroke_and_history | OPEN |
| Eraser | ERASER / E | paint_stroke | test_continuous_masks.py::test_stroke_continuity_and_one_undo | OPEN |
| AI Positive | AI_POS / A | prompt → run_ai → accept_ai | test_editor_controls_actual.py::test_sam_positive_negative_box_actual_prompt_routing | OPEN |
| AI Negative | AI_NEG / S | prompt → run_ai → accept_ai | test_editor_controls_actual.py::test_sam_positive_negative_box_actual_prompt_routing | OPEN |
| AI Box | AI_BOX / G | two corners → run_ai → accept_ai | test_editor_controls_actual.py::test_sam_positive_negative_box_actual_prompt_routing | OPEN |
| Midpoints | action | insert_all_midpoints | test_editor_controls_actual.py::test_all_edge_midpoints_button_and_history | OPEN |
| AI contour | action | refine_polygon_ai | test_editor_controls_actual.py::test_ai_polygon_preview_confirm_reject | OPEN |
| Contrast contour | action | refine_polygon_contrast | test_editor_controls_actual.py::test_contrast_button_no_model_preview_and_undo | OPEN |
Additional anchors: test_professional_polygon_editor.py::test_noop_and_gesture_mutation_guards, test_actual_invalid_drag_and_other_object_isolation, test_selection_identity_and_hidden_history, test_canonical_coordinate_matrix; test_geometry_tools_r14.py::test_edit_vertices_is_atomic_and_undoable; test_universal2d_geometry_kernels.py::test_obb_rotated_rectangle_literal_oracle_and_vertex_order, test_semantic_overlap_and_unknown_class_fail_closed. Include actual Qt mouse/shortcut/focus, save/reopen, CV2D independent review and historical fixtures. No test skip as PASS.

## 5. Unified RTM (TZ.07) — 87 preserved IDs
Scope: existing TZ v1.5, not new requirements. Candidate accountable implementation area/touchpoint and verification below; all rows use source baseline `658c0b09c41c3531ee0e5f08cfe4d5d0f8728bd0`. Actual implementation SHA, fixture hash, test command, raw evidence path/hash, reviewer and actual result are OPEN (not supplied) for every non-FUTURE row. Per-row evidence must be filled at each gate; no invented owner or result. 85 mandatory rows + 2 FUTURE, not additive coverage score.
| ID | Acceptance predicate | Touchpoint / candidate verification | Gate | Status |
|---|---|---|---|---|
| R1.01 | 13 operations UI/handler/test | C01–19; table 4 | A1/D1 | OPEN |
| R1.02 | Existing gestures, lock, history and zoom parity | C01–19; professional_polygon_editor, geometry_tools_r14 | A2/D1 | OPEN |
| R2.01 | Rectangle two-click, drag, 8 handles | C07–08; actual resize cases | C0/D1 | OPEN |
| R2.02 | Read-only AABB | C02; geometry_kernels::test_aabb_rectangular_border_and_normalization | B/D1 | OPEN |
| R2.03 | XYWH/XYXY/CXCYWH parity | cv2d_geometry; geometry_baseline | B/D2 | OPEN |
| R3.01 | OBB overlay and combination | C02; geometry_kernels | B/D1 | OPEN |
| R3.02 | Degenerate and deterministic ties | geometry_kernels::test_obb_square_and_rle_overrides_disagreeing_outline | B/D1 | OPEN |
| R4.01 | Semantic legend, index, dtype, IGNORE | C02/C33; geometry_kernels::test_semantic_dtype_and_mapping_guards | B/D1 | OPEN |
| R4.02 | Same-class union, cross-class denial | C33; geometry_kernels::test_semantic_overlap_and_unknown_class_fail_closed | B/D1 | OPEN |
| R4.03 | Stale map discarded, read only | C02/C10; new Qt generation cases | B/D1 | OPEN |
| R5.01 | Bounded valid freehand | C07/C08; new trace fixtures | C2/D1 | OPEN |
| R5.02 | Deterministic bounded simplification | ML.F03; independent raster oracle | C2/D1 | OPEN |
| R5.03 | Polygon/RLE, one undo, overflow fail | C05/C29; new lasso cases | C2/D1 | OPEN |
| R6.01 | Ellipse drag and Shift constraint | C07/C08; analytic and Qt fixtures | C1/D1 | OPEN |
| R6.02 | Transient parameters, canonical geometry | C08/C28; save/reopen | C1/D1 | OPEN |
| R6.03 | Approved fidelity or RLE/reject | ML.F03; independent ellipse oracle | C1/D1 | OPEN |
| R7.01 | OBB local axes, rotate/resize/translate | C07/C08; new actual Qt | C3/D1 | OPEN |
| R7.02 | Four valid corners, proven origin | C28/C32; shape intent | C3/D1 | OPEN |
| R7.03 | OBB transform and profile parity | cv2d_geometry; independent oracle | C3/D2 | OPEN |
| TAX.01 | Active assignable scope | C28/C33; taxonomy_picker | A1/D1 | OPEN |
| TAX.02 | Code/title exact and leading zeros | taxonomy_picker; mlh915 golden | A1/D1 | OPEN |
| TAX.03 | Pinned taxonomy/project | C29/C32; universal2d_revision_draft | A1/D1 | OPEN |
| TAX.04 | Historical ID and wire unchanged | C34/C35; cv2d_native_exchange | A1/D2 | OPEN |
| TAX.05 | COCO deterministic ID | category_wire; mlh915 golden | D2 | OPEN |
| TAX.06 | Frozen model ranks | training_class_mapping; independent loader | D2 | OPEN |
| TAX.07 | Attributes and guidelines | C22/C29; policy tests | A1/D1 | OPEN |
| TAX.08 | Project isolation | C23/C34; client_shell; two-role review | A1/D1 | OPEN |
| COCO.01 | Polygon decode/area/bbox | C28/C34; independent raster | A2/D2 | OPEN |
| COCO.02 | Lossless RLE, truthful iscrowd | C04/C28; mask_contract_r15; consumer | A2/D2 | OPEN |
| COCO.03 | AABB oracle, bbox-only contract | C02/C33; geometry_kernels | B/D2 | OPEN |
| COCO.04 | Ellipse fidelity | R6.03; analytic oracle | C1/D2 | OPEN |
| COCO.05 | Lasso fidelity | R5.02; trace oracle | C2/D2 | OPEN |
| COCO.06 | OBB corners; COCO AABB | R7.02/R7.03; external adapter | B/C3/D2 | OPEN |
| COCO.07 | Pinned mlH915 mapping | TAX.03/.05; golden metadata | D2 | OPEN |
| COCO.08 | Intent-specific admission | C32–34; negative profile cases | A1/A2/D2 | OPEN |
| COCO.09 | Actual independent consumer per profile | C34/C41; external loaders | D2 | OPEN |
| COCO.10 | Supported round trip only | C31/C34; coco_import_transaction | D2 | OPEN |
| COCO.11 | Historical compatibility | C34/C35/C40; legacy golden | D2 | OPEN |
| COCO.12 | Keypoints separate contract | Future R9 | FUTURE | FUTURE |
| COCO.13 | Polyline separate contract | Future R8 | FUTURE | FUTURE |
| ML.G01 | Exact intent and evidence identity | C29/C32–34; contract review | A1/A2 | OPEN |
| ML.G02 | Atomic mutation/invalidation | C05/C12/C17/C29; failure injection | A2/D1 | OPEN |
| ML.G03 | Guideline tiny/partial/occluded | Task Policy; real reference protocol | A2/D1 | OPEN |
| ML.F01 | Coordinate/raster convention | C06/C28; coordinate oracle | A2/D1 | OPEN |
| ML.F02 | Exact RLE and existing limits | C04/C28; continuous_masks | A2/D1 | OPEN |
| ML.F03 | Approved approximation threshold | R5.02/R6.03; independent fixtures | A2/C | OPEN |
| ML.F04 | Independent geometry oracle | cv2d_geometry; geometry_kernels | A2/B/C | OPEN |
| ML.F05 | Explicit conversion loss/rejection | C31/C34/C41; consumer | D2 | OPEN |
| ML.P01 | Six profiles verified intent | C33; cv2d_multi_policy_gui; negatives | A1/D2 | OPEN |
| ML.P02 | Pinned mapping and IGNORE | training_class_mapping; semantic_mask | B/D2 | OPEN |
| ML.P03 | Legacy exporter guard | C41; cv2d_dataset_recipe | A0-G/D2 | OPEN |
| ML.Q01 | Authorized preregistered sample | Human pilot manifest | A2/D1 | OPEN |
| ML.Q02 | Independent reference | Adjudication evidence | D1 | OPEN |
| ML.Q03 | Counterbalanced paired workflow | Raw human time/quality | D1 | OPEN |
| ML.Q04 | Per-task and stratum metrics | Human benchmark report | D1 | OPEN |
| ML.Q05 | Approved noninferiority/time | Human pilot CI and floors | A2/D1 | OPEN |
| ML.D01 | Group and near-duplicate closure | C41/C44; recipe/leakage tests | A0-F/D2 | OPEN |
| ML.D02 | TRAIN-only derivatives, frozen replay | C39/C41; sara_review_integrity | D2 | OPEN |
| ENG.01 | Unified unfinished edit query | C01/C18/C20–27; direct/Qt | A2 | OPEN |
| ENG.02 | Pending vs pointer gesture | C01/C05; history regression | A2 | OPEN |
| ENG.03 | Explicit DRAW and unknown reject | C03/C08; dispatch matrix | A2 | OPEN |
| ENG.04 | Atomic history, memory | C05; failure/stress | A2/D1 | OPEN |
| ENG.05 | Dirty/evidence save | C12/C18/C29; reopen | A2/D1 | OPEN |
| ENG.06 | Raw new-tool mapping; legacy clamp | C06; independent coordinate oracle | A2/C | OPEN |
| ENG.07 | Bounded read-only overlay | C02; RSS/latency/cancel | B | OPEN |
| ENG.08 | Immutable context; stale drop | C10/C14/C25–27; delayed results | A2/B/C | OPEN |
| ENG.09 | No unversioned intent fields | C28/C32/C34; strict negatives | A1/A2 | OPEN |
| ENG.10 | Proven shape origin | C08/C32; re-edit/reopen | A1/C | OPEN |
| ENG.11 | UI/direct guard parity | C15/C18–27; actual handler tests | A2 | OPEN |
| ENG.12 | Existing input behavior | C07–09; professional_polygon_editor | A2/D1 | OPEN |
| ENG.G01 | Capture and revalidate context | C01/C07; stale context Qt | A2 | OPEN |
| ENG.G02 | Transient preview and atomic commit | C05/C08/C29; no-op/fail | A2 | OPEN |
| ENG.G03 | Lifecycle event matrix | C07/C10/C20–27; focus/cancel/switch | A2/D1 | OPEN |
| ENG.U01 | Icon selector and shortcut parity | C09; editor_controls_actual | A2/C | OPEN |
| ENG.U02 | Bounded worker and stale publication | C02/C14; GUI/cancel | B | OPEN |
| ENG.U03 | Approved budgets and p95 | C02/C05/C07; pressure | A2/D1 | OPEN |
| ENG.S01 | Intent persistence/recovery decision | C29/C32/C34/C40; design review | A1/A2 | OPEN |
| ENG.S02 | Test ladder, 3 OS | desktop.yml; exact SHA jobs | A0-G/A2/D1 | OPEN |
| ENG.S03 | Gesture regression matrix | C01–27; case evidence | A2/D1 | OPEN |
| ENG.S04 | Non-force main; safe rollback | AGENTS.md; Git/CI; recovery | A0-G/D3 | OPEN |
| TZ.01 | Approved minimal authority | C28–34/C40; A1 decision and A2 proof | A1/A2 | OPEN |
| TZ.02 | Atomic geometry/evidence | C05/C12/C29; failure matrix | A1/A2 | OPEN |
| TZ.03 | Approved approximation tolerance | ML.F03; independent fixture | A2 | OPEN |
| TZ.04 | Reconciled benchmark protocol | ML.Q01–05; owner/domain | A2 | OPEN |
| TZ.05 | Approved hard resource bounds | ENG.U03; measured p95/RSS | A2 | OPEN |
| TZ.06 | Coverage truth table | C33; unknown/stale/conflict | A1/A2 | OPEN |
| TZ.07 | Versioned RTM | This register; exact evidence | A1/continuous | OPEN |

## 6. Consolidated ENG.R1–R2 exit
| Increment | Actual state |
|---|---|
| ENG.R1.1 inventory | 41/41 paths reconciled, 44 grouped touchpoints; full semantic/AST closure OPEN |
| ENG.R1.2 intent | Logical candidate and explicit physical-contract blocker |
| ENG.R1.3 mutation | Logical boundary, existing guard gap evidence and test candidates |
| ENG.R1.4 coverage | Logical truth table; approval and proof OPEN |
| A0-G | Source pins matched, current runtime evidence OPEN |
| ENG.R2.1–.4 | Dependent implementation BLOCKED pending A1 exit |
| ENG.R2.RQ | OPEN |
Independent A1 review/owner decision still required for intent persistence, atomic boundary, coverage and RTM. A2 requires agreed fidelity, benchmark protocol, hard resource budgets and proof per TZ.02–.05. No runtime, schema, wire, CI or application change in this document commit. Existing Foundation Track retains all open gates. Next runnable scope after A1: common guard and explicit DRAW dispatch, then history/gesture proof, no new tool controls. Verify new exact SHA on relevant workflow evidence before dependent implementation.

## 7. A1 follow-up — direct guard audit and executable baseline cases
Reviewed exact source `7db69533550f003ba851929f2a93abbef7a42803`, app.py blob 5171e60bf577fac280a7df11b125bbd4d13c5d20; client_shell.py 18949bb6f4a8b75b1f8a61190ac28975458fd9db. Existing safe Canvas guards are not replaced yet. Runtime work is dependent on A0-G/A1. The following is the focused semantic review of guard callers, not whole-project AST closure.

| Current boundary | Actual static behavior | Required regression / later action |
|---|---|---|
| app.py:190–215,306–348 | vertex/translation query and cancel; tool switch rejects pending/stroke/gesture | preserve both captures, cancellation, history and mode denial |
| app.py:510–569 | history blocks active capture and protected object changes | preserve legal pending undo and independent completed history |
| app.py:799–811,845–895 | focus loss cancels vertex/translation; release commits after identity check | late release after cancellation must not commit; one mutation and changed signal on valid release |
| app.py:923–1070 | implicit final else draws; finish_polygon lacks general capture check | explicit DRAW and direct-call guard at A2 |
| app.py:1908,1941,1959,1988 | derivative/preparation/tile/import guards omit some capture state | unify precondition without widening business permissions |
| app.py:2394,2431,2445 | AI start/callback/accept check pending/stroke but do not consistently use gesture query | guard direct actions and publication, preserve epoch/revision checks |
| app.py:2690,2717,2929,2960–2984 | postprocess/separate/negative/approve have incomplete direct-handler guards; approve relies on UI enablement | deny competing mutation before modal/service calls; retain SARA checks |
| client_shell.py:342–358,483,891,1296,1590,1773 | shell switch/evidence/submit paths use different pending predicates | consistent handler and UI deny/cancel policy; no implicit loss of draft |
| smart_contour_ui.py:77–80; video_preview_ui.py:23–25 | check vertex drag but omit translation | reject active capture; concept_ui.py:53 delegates to Smart Contour, no separate mechanism |
| app.py:3040–3095 | export/submit/backup operate on saved data and have different semantics | do not indiscriminately block all read-only/saved-data jobs; classify each actual business action |

Tests authored in existing test_professional_polygon_editor.py: test_geometry_capture_cancel_preserves_history (2 capture types × 3 cancellation paths = 6 cases), test_geometry_capture_commit_one_history_one_signal (2 capture types = 2 cases). Real Qt mouse press/move/release, explicit cancellation, delivered focus-out and overlay switch; compare objects, mask-operation state, both history stacks and pending redo, assert no changed signal after rejection, exactly one entry/signal on commit, late/duplicate release no mutation. Existing behavior characterization only; focus event is synthetic, not physical UAT. No tests that intentionally fail on known gaps are added to required baseline before the implementation is admitted. No new runtime code or contract. Actual execution on the fresh SHA OPEN; independent design approval and A0-G remain OPEN.

## 8. Independent existing-baseline corrections (A0-G remediation)
Reviewed base `1aa6b439b899bec4f4097fac184a78ee69376ab8`. Under TZ v1.5 §13.8 independent corrections clause, fix two existing guard defects without initiating the dependent R2 state machine: (1) unknown internal mouse tool mode no longer falls through to DRAW; (2) local approval uses one existing-state predicate for button and direct handler, including job/edit-block/unfinished gesture/dirty/draft checks. Existing SARA dialog, stale-derived check, backend CV2D denial, project QC, revision and independent review authority unchanged. No new mode, gesture state, schema, evidence format, API, dependency or tool activation. Existing direct handler now refuses before service access on invalid state. Existing stale-derived check also enforced at direct entry. Add actual Qt invalid internal mode regression and six direct approval state cases, each in normal/focus layouts (14 parametrized cases). Tests use actual saved DRAFT for approval and service-call sentinels; they do not simulate approval as independent review. Current baseline mandatory editor/ polygon/ CV2D/ two-role steps passed on Ubuntu and Windows at inspection, macOS queued; these results remain historical after this commit. A0-G and A1 exit still OPEN; dependent ENG.R2 lifecycle/intent implementation not admitted. Scope decision: treat these small corrections as remediation of existing behavior, not as authorization to bypass A1. Fresh CI and actual tests required.

## 9. Existing incomplete-edit guard reconciliation (A0-G remediation)
Reviewed base `a614045665a253856b38ba7ecf378eaf8d1689ec`. Independent existing-behavior correction under TZ v1.5 §13.8; not an A1 exit or implementation of the dependent shape lifecycle. Canvas.has_unfinished_geometry() is the union of existing pending contour, stroke and vertex/translation capture. It does not include AI prompt/proposal, pan, dirty or job state; these retain their separate existing semantics. Pending-vertex Undo/Redo, legacy coordinate behavior, history and mask evidence unchanged. Reuse this query in Canvas/StudioWindow, ClientWindow, Smart Contour (also Concept through existing delegation) and Video Preview where an unfinished edit must prevent another action. Shell resolve_workspace_edits denies active vertex/translation capture before opening a modal, matching existing confirm_discard; existing Save/Discard/Cancel remains for dirty/pending/stroke outside that capture. Direct shell evidence/source family/submit/attribute, AI start/callback/accept, postprocess/separation, discard/preparation/tiling/import, local negative, save and approval checks retain applicable existing business rules and gain missing active-capture denial. Preparation/negative also deny competing job; negative retains existing backend policy. No global guard added to saved-data jobs, no new state machine, no source/wire contract change, no new tools or schema.

Add test_live_capture_blocks_competing_editor_actions in existing project editor fixture (actual saved DRAFT, vertex/translation × normal/focus = 4 cases). Assert capture survives denied shell switch/submit/task evidence/source family, mask dialogs, AI start and save; service/job/modal sentinels and exact object/mask/history state; UI task button and AI capability queries recover after cancel/late release. Current results OPEN pending CI. The new helper is an existing-state predicate, not a substitute for approved intent/atomic evidence/coverage or full consumer inventory. A0-G/A1 and R2 admission remain OPEN.

## 10. Existing mask operation save boundary and no-op history (A0-G remediation)
Reviewed base `db02404174a93f60f1ca9fd294560794e501c4b1`. Existing backend LOCAL_MASK_OPERATION_1 replays and requires identical final output objects. Previously brush/erase, reclassify and deletion could invalidate the unsaved output while retaining evidence, making Save fail. Preserve the existing one-operation contract: an output must be saved or undone before further modification; unrelated objects and normal history retain their semantics. No new persistent flags or evidence schema. Output-specific guard in mouse stroke entry, brush kernel, deletion and reclassification; existing RLE vertex protection retained. UI removal/reclassification capability uses the same output predicate. Undo/Redo restores objects and operation together; dirty includes unsaved existing operation; precompute operation event before mutation. Identical canonical MASK brush/eraser result is a no-op and preserves redo. Backend deterministic replay, immutable evidence and transaction remain unchanged. Add actual project editor test with deterministic erosion and explicitly confirmed dialog preview, Undo/Redo, direct-call rejection, injected exception after actual evidence INSERT, unchanged saved revision and local draft, successful retry and reload (normal/focus). Add no-op mask stroke history regression. Actual CI OPEN. Independent existing-invariant corrections, not new Geometry Intent or A1/A2 admission. Physical contract, all mutation paths and full failure/resource qualification remain open.

## 11. Pointer cancellation remediation and consolidated closure ledger
Reviewed base `583b269bade604d518ba5b32af71e9088857c690`. Actual Desktop job steps for mandatory project editor and professional polygon tests SUCCESS on Ubuntu job 154016203497 and Windows job 154016204141 in run 49967135987; macOS job 154016204008 not started at inspection. Connection contract run 49967136048 Ubuntu 154016203344 and Windows 154016203791 completed SUCCESS; macOS 154016203654 queued. These are historical step/job observations, not full current matrix, exact case admission, or A0-G closure after the correction below.

AS-DEF-015 static finding: focus/resize/overlay invalidation cancelled vertex/translation but left raster stroke, permitting a late release against changed view/selection. Reuse existing Canvas cancellation, add computed pointer_capture_active (no persisted or separate gesture state), include stroke in cancellation on focus/resize/changed overlay or selected object, deny competing pointer press and view transform during capture. Preserve multi-click pending geometry, pending undo, existing brush interpolation, history, normal Pan/Zoom, no new mode. AS-DEF-016 static finding: direct finish_polygon could commit pending geometry under wrong mode or competing pointer capture. Deny before validation/history unless DRAW or legacy BOX and no active pointer. No change to legitimate two-click BOX. Tests: actual project Qt raster capture × focus/resize/overlay × BRUSH/ERASER × normal/focus = 12; wrong-context direct finish × 3 × normal/focus = 6. Focus and resize events delivered synthetically; no physical UAT. All fresh results OPEN. Existing independent corrections under TZ v1.5 §13.8; dependent new shape lifecycle remains blocked.

### Consolidated increment status (supersedes earlier summary status wording, not RTM predicates)
Use OPEN (not started), IN DEVELOPMENT (code/design incomplete), IMPLEMENTED (all implementation criteria met), IN QUALIFICATION (implementation complete, evidence pending), DONE (all admission criteria met), BLOCKED (name the dependency). Separate qualification status from implementation state; no ambiguous PARTIAL for roadmap increments. Keep individual RTM evidence states and defect-register vocabulary.

| Increment | Implementation state | Implemented / concrete remainder | Qualification and exit dependency |
|---|---|---|---|
| R1.1 | IN DEVELOPMENT | 44 groups and 41 paths; update changed paths, complete semantic indirect callers and all reader/writer dispositions | A0-G three OS baseline + independent inventory review |
| R1.2 | BLOCKED | Logical intent matrix; physical evidence authority needs owner decision (below) | TZ.01 approved versioned contract and A1 exit |
| R1.3 | IN DEVELOPMENT | Existing guards, one history, rollback protection; full affected evidence mutation/save/invalidation decision | TZ.02 A1 agreement, A2 proof |
| R1.4 | IN DEVELOPMENT | Coverage truth table; exact revision binding, invalidation and conflict rules need approval | TZ.06 A1 decision, A2 proof |
| R2.1 | IN DEVELOPMENT | Existing-state queries and guarded callers; complete caller reconciliation, UI/direct parity matrix | A1 exit and actual 13-tool regression |
| R2.2 | IN DEVELOPMENT | Explicit DRAW, legacy BOX, vertex/translation/stroke cancellation; common capture context, loss-of-capture and stale release proof incomplete | A1 exit + ENG.G01–03 |
| R2.3 | IN DEVELOPMENT | Mask output save/undo boundary, no-op, rollback test; full applicable intent/coverage history, failure and resource tests incomplete | TZ.01/.02, actual save/reopen and history evidence |
| R2.4 | IN DEVELOPMENT | Current AI epoch, revision and pointer guards; immutable capture and worker publication context, all stale cases incomplete | A1 exit + ENG.08 / ENG.G01 |
| R2.5 | BLOCKED | Proposed fidelity thresholds and existing counts only; hard byte/RSS/latency limits and human protocol require agreement | TZ.03–05 before measurement/activation |
| R2.6 | IN DEVELOPMENT | Existing tests plus retained regression additions; actual mandatory 13-operation case identities and three OS proof not complete | A0-G current SHA; A2 parity after implementation |
| R2.RQ | BLOCKED | No qualification claim from code presence | All applicable R1/A2 predicates and exact-SHA independent evidence |

### TZ.01 physical authority decision required
Exact existing db.py: annotation_revisions stores objects_json with six-column insert; semantic_revision_bindings pins taxonomy/material, not shape origin; ai_acceptance_events uniquely binds a proposal; mask_operation_events is a one-operation replay with strict operation semantics; cv2d_revision_drafts stores strict task evidence/policies/provenance in a separate DRAFT requiring a project session/authority. cv2d_task_policy strict evidence set and cv2d_submission exact member list do not accept arbitrary extra fields. Do not overload any of these or use typed taxonomy attributes as technical intent. Recommended minimum candidate: one versioned immutable revision-level geometry evidence record attached to the existing revision primary key, only if owner explicitly approves physical extension, version fence, recovery and compatibility plan. One record can bind all object claims and coverage; no per-tool tables or new service. Exact field contract and migration not approved by this document; alternatively retain existing contracts and restrict new intent-dependent tools to unavailable until decision. No schema/runtime intent or wire changes authorized here. This is an actual named dependency, not a request to close unrelated ENG.R0 work. No thresholds changed after results.

## 12. COCO-first authority reuse decision and existing Video Preview context remediation
Owner direction 17.12.2026: retain COCO as external annotation standard and existing Polygon/RLE canonical model; do not create a separate geometry table before necessity and explicit physical-contract approval. This narrows the design choice, not ML.G01, ENG.09/.10 or A1/A2 requirements. The table proposal in §11 is a deferred alternative, not a selected implementation.

Exact reviewed base `b616d2cf6193487940bab84b8bea72e4b03a0ea1`. cv2d_task_policy.py (blob 3acea0688f8641e46e001c1e6d6f6be69e5d2f04) verifies exact canonical revision and policy SHA; _facts object profiles already store objectCoverage COMPLETE/PARTIAL/UNKNOWN and negativeConfirmed; semantic uses pixelCoverage FOREGROUND_ONLY/WHOLE_DOMAIN/UNKNOWN and existing UNION_REJECT_IGNORE_V1; classification and anomaly have distinct facts. _evidence_for_revision binds project/user/image/taxonomy/policy/revision content digest and facts. Reuse those facts and existing independent review, no duplicate coverage field or policy engine. cv2d_revision_drafts atomically stores strict task evidence for a separate DRAFT. It does NOT record per-object source tool/intent/native parameters; objectCoverage is object completeness, not boundary fidelity, and pixelCoverage does not prove region truth. Do not infer shape origin from four vertices, RLE, category or policy profile; no fake segmentation for bbox-only intent. Existing legacy readers/writers unchanged; new affected intent-dependent shape editing/profile admission stays gated until proof of compatible minimal binding and approved invalidation/persistence/recovery. No new table, column, DTO, schema version, API or wire member admitted. Existing COCO bbox remains XYWH axis-aligned; OBB profile conversion separate, no invented standard COCO OBB field. A1 decisions on exact intent representation and full consumer review still OPEN; coverage reuse selected, qualification pending.

AS-DEF-017: existing opt-in Video Preview checked asset/revision and idle at callback but not captured category, prompt, epoch, session, taxonomy or ROI; no recheck after modal review/confirmation. Reuse existing _ai_epoch and immutable Prompts, capture existing studio/session/authority/sam and taxonomy descriptor; compare context before scheduling, callback, after dialog and after explicit confirmation. Stale results cannot open review or schedule write at the affected boundary. Backend accept_frame remains authoritative for actual frame source/revision/taxonomy/lease and explicit human confirmation; no new video engine or packaged activation. Add 18 deferred-callback cases (6 changes × 3 boundaries) plus current-context positive route, with controlled callbacks and modal returns; not inference, physical UAT or real-video evidence. Fresh execution OPEN. Prior baseline Windows mandatory editor and polygon steps successful (run 49969229525/job 154023085732); Ubuntu Connection Contract successful (49969229339/job 154023084923); other OS/matrix incomplete at inspection. Preserve dependent gates.

## 13. Shared existing AI context and exact-raster acceptance preparation
Reviewed source `77f1b3687c75e5cf155a166eb47dc275953a0244`. AS-DEF-018: normal image acceptance did not bind the displayed proposal to the full request at final handler entry; Smart Contour and Concept workers referenced mutable window studio, and some callback/selection checks lacked workspace/taxonomy context. Existing video already rechecks after dialog/confirmation. Reuse a small transient editor_context query in the existing Smart Contour UI (also used by Concept), capture the existing worker authorities, retain per-route prompt/model/options and backend checks. Manual/Smart Click/ROI acceptance binds the current proposal to the exact request context; no write if epoch/prompts/class/ROI/model/workspace/taxonomy/revision changed. Smart Contour candidate selection and Concept selection/acceptance recheck captured context. Concept options reset invalidates a pending concept epoch even if options revert. AI/contrast refinement callbacks and Video Preview reuse same common identity. No new AI service, engine, schema or wire change; no new tool activation. Existing manual acceptance and backend SHA/lease/revision/provenance checks remain authoritative. Six delayed-result/acceptance scenarios in existing actual StudioWindow test fixture, one pending Concept text change/revert and two Smart Contour stale callback/selection scenarios, injected results (not inference). Context queries include worker engine identity; visible candidate lists also invalidate on mismatch. No new persisted state; transient request keys cleared on load/clear/prompt changes. Broader stale gesture and all-route fault matrix remains OPEN.

### COCO fidelity: retain exact tier, add independent boundary fixtures
Existing test_universal2d_geometry_baseline.py covers integer rectangles across 256/384/512/640/768/1024/2048, 1px edge, holes, multipart, five flips/rotations and RLE precedence. Existing test_universal2d_geometry_kernels.py covers AABB normalized mapping, semantic IGNORE and OBB oracle; scripts/qualify_dataset_coordinates.py exercises seven sizes and independent consumers. Retain all. Add six non-square RLE fixtures (31×19, 513×257, 2048×1024; thin border and hole/multipart), verify independent NumPy occupancy, bbox/area and three exact transforms per fixture. No polygon raster rule change. Exact tier XOR=0 unchanged. No actual external model training or six-profile export admission from these tests. ML.F01 fractional tie semantics, real Qt coordinate matrix and ML.F03 approximation protocol remain open; do not redefine COCO's rasterization as a universal point-center rule.

### TZ.03/.05 candidate numerical protocol for owner agreement (not enforcement or measurement)
Retain existing 60,000,000 pixel / 200 object / 5000 vertices per polygon / 50 history entry ceilings. Existing scripts/qualify_cv2d_resources.py measures isolated Linux semantic 2048×2048 ×200, OBB 5000 and dense 60MP uint16 (120 s process timeout), not interactive end-to-end performance. Do not claim resource PASS from it. For reference raster with >=100 pixels retain proposed IoU >=0.98, area error <=2%, symmetric Hausdorff <=0.5 px, unchanged component/hole counts. Define thin/fragile for proposed tests as any valid reference region with nonempty foreground and empty one-pixel 3×3 erosion of a connected component, or any topology change under approximation; require exact XOR=0 or reference-preserving RLE/reject. Freeze connectivity (foreground 8/background 4), reference raster and boundary distance oracle before run. No thresholds relaxed after results. Candidate Lasso bounds: 10,000 raw samples, 60 s active gesture, 5000 accepted polygon vertices, 256 KiB serialized candidate (including metadata, RLE fallback only within applicable existing limits); overflow reject and keep draft, no silent truncation. These values proposed for review, not used to change existing brush limits. Candidate heavy-overlay admission: one active worker, preflight output+decode+display+scratch, 512 MiB incremental per operation cap; no UI-thread full-image rasterization. At 60MP, uint16 output ~114.44 MiB + uint8 support ~57.22 MiB + RGBA display ~228.88 MiB = 400.54 MiB minimum before copies/scratch; reject or use bounded/viewport rendering if estimated or measured bound exceeded. Candidate history byte budget 256 MiB serialized geometry/evidence, <=50 entries; do not silently drop redo or valid existing history; before implementing byte cap agree overflow policy, including reject of new mutation that cannot preserve required history. Candidate reference host 16 GiB RAM, record actual CPU/OS/DPR/resolution, incremental peak RSS <=768 MiB for geometry-only stress (AI engines excluded), preview/paint p95 <=33 ms, input-to-visible p95 <=100 ms; measure actual cold/warm and baseline nonregression, not only isolated kernel timing. No hardware measurements yet. All NEW numerical budgets and thin-region semantics require owner approval, domain protocol TZ.04 remains separate. No change to actual existing limits or mandatory gates.

### Current qualification and remaining work
At observation, previous SHA b616d2cf Windows mandatory editor/polygon/CV2D/two-role steps success (run 49969229525 job 154023085732), full suite running; other OS queued. Current source 77f1b368 Desktop run 49970330945 three OS queued at observation. No current exact-SHA full 13-tool regression or A0-G/A1 closure. New tests authored, not run here. Keep R2.1–.4 IN DEVELOPMENT, R2.5 BLOCKED pending numerical/benchmark approval, R2.6 IN DEVELOPMENT pending actual matrix, R2.RQ BLOCKED on named R1/A0-G/A2 requirements. Independent correction clause only; no new intent authority or dependent runtime feature.

## 14. Existing capture invalidation and 13-tool case mapping
Reviewed source `8447451e9a9788389048a43cfa0fb39984cfc26b`. AS-DEF-019 static finding: pointer capture had no UngrabMouse cancellation; programmatic class or brush radius changes could affect a live stroke before release; direct vertex/brush mutation checked only vertex/translation state and could bypass pending/stroke guards; direct new brush could create an unassignable category. Existing capture cancellation extended to UngrabMouse, class changes during pointer capture and radius changes during raster stroke; no new gesture data structure. Direct mutation rejects unfinished geometry; new brush validates category before allocation. Material/project discard entry uses existing pointer_capture_active query. Preserve pending multi-click polygon Undo, existing brush interpolation, release/commit and COCO contracts. Added 12 raster cancellation parameter instances, 2 polygon capture ungrab instances, 4 direct competing mutation instances, 2 invalid category instances = 20 additional cases (authored, not executed). Synthetic Qt ungrab event is not physical OS capture-loss UAT. Broader A1/A2 contract still OPEN.

### R2.6 existing mandatory case anchors (not PASS)
All paths under tests/desktop; E=test_editor_controls_actual.py, P=test_professional_polygon_editor.py, G=test_polygon_controls_regression.py, M=test_continuous_masks.py. Current desktop.yml runs E/G in Mandatory actual project editor controls, P/G in Mandatory professional polygon editor exact-SHA qualification, M in full suite. Do not count common cases as independent evidence per tool. Retain actual model and review gates.
| Existing operation | Actual test identity |
|---|---|
| DRAW | G::test_polygon_button_history_and_project_admission; G::test_close_on_first_vertex_and_right_drag |
| BOX | E::test_rectangle_undo_redo_and_invalid_corner |
| MOVE | E::test_left_drag_preview_and_undo; P::test_actual_mouse_edge_delete_and_translation; P::test_geometry_capture_commit_one_history_one_signal |
| INSERT | E::test_move_insert_delete_via_visible_tools |
| DELETE | E::test_move_insert_delete_via_visible_tools; P::test_actual_mouse_edge_delete_and_translation |
| BRUSH | E::test_brush_eraser_connected_stroke_and_history; E::test_raster_capture_cancel_preserves_saved_draft; M::test_stroke_continuity_and_one_undo |
| ERASER | E::test_brush_eraser_connected_stroke_and_history; E::test_raster_capture_cancel_preserves_saved_draft; M::test_noop_mask_stroke_preserves_redo_and_history |
| AI_POS | E::test_sam_positive_negative_box_actual_prompt_routing |
| AI_NEG | E::test_sam_positive_negative_box_actual_prompt_routing |
| AI_BOX | E::test_sam_positive_negative_box_actual_prompt_routing |
| All-edge midpoints | E::test_all_edge_midpoints_button_and_history |
| AI contour | E::test_ai_polygon_preview_confirm_reject |
| Contrast contour | E::test_contrast_button_no_model_preview_and_undo; E::test_contrast_direction_dialog_cancel |
Common context/history: E::test_direct_geometry_mutation_denies_incomplete_edit, E::test_live_capture_blocks_competing_editor_actions, E::test_mask_operation_save_boundary_and_rollback, P::test_geometry_capture_cancel_preserves_history, P::test_canonical_coordinate_matrix and retained protection/identity tests. Mapping 13/13 anchors verified by source inspection; no claim of complete ENG.S03 per-tool matrix, case execution, or actual 3-OS admission. A0-G previous HEAD 8447451e had 16 workflows queued at inspection, including Desktop 49970899643, Connection 49970899543, kernels 49970899654. Do not transfer earlier PASS. No numeric budget or physical intent persistence approval inferred from general continuation. Existing contract corrections only.

## 15. Consolidated review remediation (REV.01–10)
Source reviewed `474f157719c8f260d167af22a00d0d1e5c6ae3f4`. Preserve COCO-first and existing authority. REV.01: stage checked PNG/dimensions, object copy, taxonomy and SARA visibility before replacing editor; compare latest persisted snapshot; suppress intermediate Canvas signals; restore list selection on preflight error. REV.09: distinguish backend write failure from committed write + UI reload failure; clear active editor rather than allowing repeat save against old revision; reopen from durable state. Applied to existing Save, image/Concept/Video AI acceptance, Task Evidence save, negative and local approval routes. Pending Smart Contour context invalidation is scoped to that request. Full reload failure at remaining sibling write routes is not claimed closed. Full sibling publication and exceptional Qt commit-phase fault matrix remains open. REV.02/.03/.04: common saved_modal_context/current revalidates exact saved revision, workspace/session/taxonomy/epoch, clean state and selected object after postprocess, separation, negative and SARA confirmation; backend remains authoritative. REV.05: existing 10,000 brush sample ceiling rejects overflow (including distinct final release) and direct oversized stroke, no silent bridge; no new limits. REV.07: invalidate Smart Contour generation on option change even if restored; validate returned asset/revision. REV.08: synchronize selector and fallback mode on overlay failure. REV.06/.10 remain OPEN under AS-DEF-014 and TZ.05; new byte/RSS/latency limits and history overflow policy not approved, no UI-thread rearchitecture or limit relaxation. Tests in existing suites: load fault/read/decode/taxonomy, committed save with failed reopen, stale modal four routes, brush move/release/direct overflow, overlay fallback, Smart Contour pending options revert; authored not executed. No A0-G/A1/A2 exit, no new schema/API/feature.

## 16. Repeat review remediation within existing A0-G/A1/A2
RV2.01–05/.07: extend existing publication recovery and saved-context guards; clear editor authority on replacement-phase failure or last-material removal; preserve existing preflight behavior. Task Evidence is bound to the selected target and captured workspace/session/authority even when opened from QC. Add negative regression cases to the existing mandatory editor suite; no new workflow. No claim of full atomic rollback of unsaved state during an exceptional Qt commit phase (safe blocking/reopen is used after preflight). RV2.06/.08 and business E2E, approved resource protocol, shape intent, storage, leakage and Exact-SHA admission remain open. Tests authored, not run in this change environment. Feature Freeze and A0-G/A1/A2 gates unchanged.
