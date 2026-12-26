"""Actual Qt widget interactions on a bound MOCK project. No physical OS or ML accuracy claim."""
from qt_worker_wait import worker_tick
import copy
import time

import numpy as np
import pytest
from PIL import Image
from pycocotools import mask as coco_mask
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QKeySequence
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialogButtonBox, QMessageBox

from backend.studio.geometry import coco_stats
from backend.studio.mock_catalog import MockCatalog, MockSession, workspace_for
from backend.studio.project_taxonomy import fixture_snapshot
from backend.studio.service import Studio
from desktop.client_shell import ClientWindow


@pytest.fixture(params=[False, True], ids=["normal", "focus"])
def editor(tmp_path, request, monkeypatch, close_test_editor):
    app = QApplication.instance() or QApplication([])
    authority = MockCatalog(tmp_path)
    session = MockSession("annotator-a", "plants")
    with Studio(workspace_for(tmp_path, session)) as studio:
        window = ClientWindow(studio, session, authority)
        errors = []
        monkeypatch.setattr(window, "show_error", lambda exc: errors.append(str(exc)))
        window.canvas.editFailed = lambda exc: errors.append(str(exc))
        try:
            descriptor, raw = fixture_snapshot(session)
            window._accept_taxonomy(descriptor, window.taxonomy_cache.store(descriptor, raw))
            studio.bind_project_taxonomy(window.taxonomy_cache, descriptor, "demo-image", ["PL-LEAF"])
            window.resize(1440, 900)
            window.show()
            window.open_page(window.editor_page)
            window.load_asset("demo-image")
            window.category.setCurrentIndex(window.category.findData("PL-HEALTHY"))
            window.ai_model.setCurrentIndex(window.ai_model.findData("tiny"))
            window.ai_smart_click.setChecked(False)
            window.ai_roi.setChecked(False)
            window.focus_btn.setChecked(request.param)
            window.activateWindow()
            app.processEvents()
            QTest.qWait(30)
            assert window.canvas.isVisible()
            assert window.category.currentData() == "PL-HEALTHY"
            yield window, errors
        finally:
            window._ai_timer.stop()
            if window._job is not None:
                window._job.control.cancel()
                window._job.wait(10000)
                app.processEvents()
            close_test_editor(window)


def press(button):
    assert button.isVisible() and button.isEnabled(), button.accessibleName()
    QTest.mouseClick(button, Qt.MouseButton.LeftButton)
    QApplication.processEvents()


def tool(window, code):
    press(window.tool_buttons[code])
    assert window.canvas.tool_mode == code
    assert [k for k, b in window.tool_buttons.items() if b.isChecked()] == [code]


def point(window, xy):
    pos = window.canvas.map_point(xy).toPoint()
    assert window.canvas.rect().contains(pos)
    return pos


def vertex(window, xy):
    pos = point(window, xy)
    QTest.mouseClick(window.canvas, Qt.MouseButton.LeftButton, pos=pos)
    QApplication.processEvents()
    return window.canvas.canonical_point(pos)


def rectangle(window):
    tool(window, "BOX")
    # Geometry creation must not resize the viewport as a side effect of
    # selecting the newly created shape. Preserve the event-to-pixel oracle.
    view=window.canvas.image_rect()
    first = vertex(window, (180, 180))
    assert len(window.canvas.pending) == 1
    assert not window.finish.isEnabled() and not window.save_btn.isEnabled()
    second = vertex(window, (420, 380))
    assert window.canvas.image_rect()==view
    assert not window.canvas.pending and len(window.canvas.objects) == 1
    assert np.allclose(window.canvas.objects[0]["points"],
                       [[first[0], first[1]], [second[0], first[1]],
                        [second[0], second[1]], [first[0], second[1]]])
    assert window.dirty and window.save_btn.isEnabled()


def test_rectangle_undo_redo_and_invalid_corner(editor):
    window, errors = editor
    tool(window, "BOX")
    vertex(window, (180, 180))
    vertex(window, (180, 180))
    assert errors and len(window.canvas.pending) == 1 and not window.canvas.objects
    errors.clear()
    press(window.undo_btn)
    assert not window.canvas.pending and window.redo_btn.isEnabled()
    press(window.redo_btn)
    assert len(window.canvas.pending) == 1
    vertex(window, (420, 380))
    assert len(window.canvas.objects) == 1 and not window.canvas.pending
    saved = copy.deepcopy(window.canvas.objects)
    press(window.undo_btn)
    assert not window.canvas.objects
    press(window.redo_btn)
    assert window.canvas.objects == saved and not errors


def test_move_insert_delete_via_visible_tools(editor):
    window, errors = editor
    rectangle(window)
    canvas = window.canvas
    original = copy.deepcopy(canvas.objects)
    assert window.object_list.currentRow() == 0
    tool(window, "MOVE")
    vertex(window, original[0]["points"][0])
    assert canvas.vertex_index == 0
    destination = vertex(window, (160, 160))
    assert np.allclose(canvas.objects[0]["points"][0], destination)
    moved = copy.deepcopy(canvas.objects)
    assert moved != original
    tool(window, "INSERT")
    p, q = moved[0]["points"][:2]
    midpoint = [(p[0]+q[0])/2, (p[1]+q[1])/2]
    # Click near one end: insertion must be at the exact midpoint, not at the cursor.
    vertex(window, (p[0]*.75+q[0]*.25, p[1]*.75+q[1]*.25))
    assert len(canvas.objects[0]["points"]) == 5
    assert canvas.objects[0]["points"][1] == midpoint
    five = copy.deepcopy(canvas.objects)
    tool(window, "DELETE")
    vertex(window, five[0]["points"][1])
    assert canvas.objects == moved
    press(window.undo_btn)
    assert canvas.objects == five and canvas.vertex_index == -1
    press(window.undo_btn)
    assert canvas.objects == moved
    press(window.undo_btn)
    assert canvas.objects == original
    press(window.redo_btn)
    assert canvas.objects == moved
    assert not errors


def test_brush_eraser_connected_stroke_and_history(editor):
    window, errors = editor
    canvas = window.canvas
    tool(window, "BRUSH")

    def stroke(start, end):
        QTest.mousePress(canvas, Qt.MouseButton.LeftButton, pos=point(window, start))
        assert canvas.stroke and not window.save_btn.isEnabled()
        QTest.mouseMove(canvas, point(window, end), 20)
        QTest.mouseRelease(canvas, Qt.MouseButton.LeftButton, pos=point(window, end))
        QApplication.processEvents()
        assert not canvas.stroke

    def raster():
        assert len(canvas.objects) == 1
        return coco_mask.decode(coco_stats(canvas.objects[0], canvas.image.width(), canvas.image.height())["rle"])

    stroke((200, 220), (380, 220))
    original = copy.deepcopy(canvas.objects)
    mask = raster()
    assert canvas.objects[0]["geometryType"] == "MASK"
    assert mask[220, 220:360].all()
    assert window.save_btn.isEnabled() and len(canvas._undo) == 1
    tool(window, "ERASER")
    stroke((275, 220), (305, 220))
    erased = raster()
    assert erased.sum() < mask.sum() and not erased[220, 280:300].any()
    changed = copy.deepcopy(canvas.objects)
    press(window.undo_btn)
    assert canvas.objects == original and np.array_equal(raster(), mask)
    press(window.redo_btn)
    assert canvas.objects == changed and np.array_equal(raster(), erased)
    assert not errors


def test_sam_positive_negative_box_actual_prompt_routing(editor):
    window, errors = editor
    canvas = window.canvas
    initial = copy.deepcopy(window.asset)
    assert "кликните по объекту" in window.tool_buttons["AI_POS"].toolTip()
    assert "нижние кнопки с лупой" in window.tool_buttons["AI_POS"].toolTip()
    assert "отрицательную AI-точку" in window.tool_buttons["AI_NEG"].toolTip()
    tool(window, "AI_POS")
    positive = vertex(window, (250, 250))
    assert len(canvas.ai_points) == 1 and canvas.ai_points[0][2] == 1
    assert np.allclose(canvas.ai_points[0][:2], positive)
    assert window.ai_run.isEnabled() and not window.ai_accept.isEnabled()
    tool(window, "AI_NEG")
    negative = vertex(window, (500, 400))
    assert len(canvas.ai_points) == 2 and canvas.ai_points[1][2] == 0
    assert np.allclose(canvas.ai_points[1][:2], negative)
    tool(window, "AI_BOX")
    first = vertex(window, (180, 180))
    assert canvas.ai_corner is not None and not window.ai_run.isEnabled()
    second = vertex(window, (420, 380))
    assert canvas.ai_corner is None and np.allclose(canvas.ai_box, (*first, *second))
    assert window.ai_run.isEnabled() and not window.ai_accept.isEnabled()
    canvas.setFocus()
    QTest.keyClick(canvas, Qt.Key.Key_Escape)
    QApplication.processEvents()
    assert not canvas.ai_points and canvas.ai_box is None and canvas.ai_corner is None
    assert not window.ai_run.isEnabled() and not window.ai_accept.isEnabled()
    assert window.studio.get_asset(initial["id"]) == initial and not window.dirty
    assert not errors


def standard_key(canvas, standard):
    bindings = QKeySequence.keyBindings(standard)
    assert bindings and bindings[0].count() == 1
    combo = bindings[0][0]
    canvas.setFocus()
    QTest.keyClick(canvas, combo.key(), combo.keyboardModifiers())
    QApplication.processEvents()


def test_shortcuts_and_persisted_draft(editor):
    window, errors = editor
    canvas = window.canvas
    initial_revision = window.asset["revision"]
    canvas.setFocus()
    QTest.keyClick(canvas, Qt.Key.Key_P)
    assert canvas.tool_mode == "DRAW"
    for p in ((180, 180), (420, 180), (420, 380)):
        vertex(window, p)
    assert not window.category.isEnabled()
    standard_key(canvas, QKeySequence.StandardKey.Undo)
    assert len(canvas.pending) == 2 and not window.finish.isEnabled()
    standard_key(canvas, QKeySequence.StandardKey.Redo)
    assert len(canvas.pending) == 3 and window.finish.isEnabled()
    canvas.setFocus()
    QTest.keyClick(canvas, Qt.Key.Key_Return)
    QApplication.processEvents()
    assert len(canvas.objects) == 1 and window.category.isEnabled()
    expected = copy.deepcopy(canvas.objects)
    standard_key(canvas, QKeySequence.StandardKey.Save)
    assert not window.dirty and window.asset["revision"] == initial_revision + 1
    assert window.studio.get_asset(window.asset["id"])["objects"] == expected
    assert canvas.objects == expected and not window.undo_btn.isEnabled()
    # Reload the saved database revision; not a new synthetic object.
    window.load_asset(window.asset["id"])
    assert canvas.objects == expected and not window.dirty
    before = window.focus_btn.isChecked()
    canvas.setFocus()
    QTest.keyClick(canvas, Qt.Key.Key_F11)
    QApplication.processEvents()
    assert window.focus_btn.isChecked() != before
    assert canvas.objects == expected and not window.dirty and not errors


def test_all_edge_midpoints_button_and_history(editor):
    window, errors = editor
    canvas = window.canvas
    assert not window.midpoints_btn.isEnabled()
    rectangle(window)
    original = copy.deepcopy(canvas.objects)
    before = coco_stats(original[0], canvas.image.width(), canvas.image.height())
    press(window.midpoints_btn)
    assert canvas.tool_mode == "MOVE" and not canvas.pending
    obj = canvas.objects[0]
    expected = []
    points = original[0]["points"]
    for i, p in enumerate(points):
        q = points[(i+1)%len(points)]
        expected.extend([p, [(p[0]+q[0])/2, (p[1]+q[1])/2]])
    assert obj["points"] == expected and len(expected) == 8
    assert obj["id"] == original[0]["id"] and obj["categoryId"] == original[0]["categoryId"]
    after = coco_stats(obj, canvas.image.width(), canvas.image.height())
    assert after["area"] == before["area"] and after["bbox"] == before["bbox"]
    np.testing.assert_array_equal(coco_mask.decode(after["rle"]), coco_mask.decode(before["rle"]))
    dense = copy.deepcopy(canvas.objects)
    press(window.undo_btn)
    assert canvas.objects == original
    press(window.redo_btn)
    assert canvas.objects == dense
    press(window.midpoints_btn)
    assert len(canvas.objects[0]["points"]) == 16
    press(window.undo_btn)
    assert canvas.objects == dense
    press(window.save_btn)
    assert window.studio.get_asset(window.asset["id"])["objects"] == dense
    tool(window, "DRAW")
    vertex(window, (650, 450))
    assert not window.midpoints_btn.isEnabled()
    window.cancel_editor_action()
    assert window.midpoints_btn.isEnabled()
    assert not errors


def test_left_drag_preview_and_undo(editor):
    window, errors = editor
    rectangle(window)
    tool(window, "MOVE")
    canvas=window.canvas
    original=copy.deepcopy(canvas.objects)
    start=point(window,original[0]["points"][0])
    end=point(window,(150,150))
    QTest.mousePress(canvas,Qt.MouseButton.LeftButton,pos=start)
    QTest.mouseMove(canvas,end,20)
    assert canvas.objects==original and not window.save_btn.isEnabled()
    QTest.mouseRelease(canvas,Qt.MouseButton.LeftButton,pos=end)
    QApplication.processEvents()
    assert np.allclose(canvas.objects[0]["points"][0],canvas.canonical_point(end))
    assert canvas.vertex_index==0 and len(canvas.objects)==1
    moved=copy.deepcopy(canvas.objects)
    press(window.undo_btn)
    assert canvas.objects==original
    press(window.redo_btn)
    assert canvas.objects==moved and not errors


def test_ai_polygon_preview_confirm_reject(editor,monkeypatch):
    from backend.studio.segmentation import Proposal
    from PySide6.QtWidgets import QMessageBox
    window, errors=editor
    rectangle(window)
    canvas=window.canvas
    original=copy.deepcopy(canvas.objects)
    window.ai_model.setCurrentIndex(window.ai_model.findData("grabcut"))
    calls=[]; answers=[QMessageBox.StandardButton.No,QMessageBox.StandardButton.Yes]
    def predict(model,checkpoint,identity,png,category,prompts,refine,control):
        calls.append(prompts)
        mask=np.zeros((identity.height,identity.width),np.uint8)
        mask[170:390,170:430]=1
        return Proposal.from_mask(identity,category,mask,model,"TEST_ONLY",.9)
    monkeypatch.setattr(window.sam,"predict",predict)
    def question(*args):
        assert canvas.objects==original and canvas.contour_preview is not None
        return answers.pop(0)
    monkeypatch.setattr(QMessageBox,"question",question)
    for _ in range(2):
        press(window.contour_ai_btn)
        for i in range(1000):
            if window._job is None:break
            worker_tick(10)
        assert window._job is None and not errors
        assert canvas.contour_preview is None
        if len(calls)==1: assert canvas.objects==original
    assert len(calls)==2 and canvas.objects!=original and len(canvas.objects[0]["points"])==4
    assert canvas.objects[0]["id"]==original[0]["id"]
    assert window.asset["revision"]==0
    press(window.undo_btn)
    assert canvas.objects==original


@pytest.mark.parametrize("mode,expand",[
    ("К центру (сжать)",False),("От центра (расширить)",True),("В обе стороны",True)])
def test_contrast_button_no_model_preview_and_undo(editor,monkeypatch,mode,expand):
    from PIL import Image
    import io
    from PySide6.QtWidgets import QMessageBox,QDialogButtonBox
    from desktop.app import RadialDirectionDialog
    window,errors=editor
    rectangle(window)
    canvas=window.canvas
    original=copy.deepcopy(canvas.objects)
    # Synthetic image aligned with a slightly larger rectangular boundary.
    identity, _=window.studio.segmentation_input(window.asset["id"])
    pixels=np.full((identity.height,identity.width,3),180,dtype=np.uint8)
    if expand:
        pixels[170:390,170:430]=[20,80,20]
    else:
        pixels[190:370,190:410]=[20,80,20]
    data=io.BytesIO()
    Image.fromarray(pixels).save(data,format="PNG")
    monkeypatch.setattr(window.studio,"segmentation_input",lambda _: (identity,data.getvalue()))
    def forbidden(*args):
        pytest.fail("Contrast refinement must not call a model")
    monkeypatch.setattr(window.sam,"predict",forbidden)
    def question(*args):
        assert canvas.objects==original and canvas.contour_preview is not None
        return QMessageBox.StandardButton.Yes
    monkeypatch.setattr(QMessageBox,"question",question)
    choices=[]
    def choose(dialog):
        choices.extend(b.toolTip() for b in dialog.direction_buttons.values())
        for button in dialog.direction_buttons.values():
            assert not button.text() and not button.icon().isNull()
            assert button.accessibleName()==button.toolTip()
            assert button.width()==36 and button.height()==36
        assert dialog.direction_buttons["INWARD"].isChecked()
        button=next(b for b in dialog.direction_buttons.values() if b.toolTip()==mode)
        button.click()
        assert [b for b in dialog.direction_buttons.values() if b.isChecked()]==[button]
        dialog.buttons.button(QDialogButtonBox.StandardButton.Ok).click()
        return dialog.result()
    monkeypatch.setattr(RadialDirectionDialog,"exec",choose)
    press(window.contour_contrast_btn)
    assert choices==["К центру (сжать)","От центра (расширить)","В обе стороны"]
    for _ in range(1000):
        if window._job is None:break
        worker_tick(10)
    assert window._job is None and not errors
    assert canvas.objects!=original and canvas.contour_preview is None
    assert len(canvas.objects[0]["points"])==4
    before=np.asarray(original[0]["points"])
    after=np.asarray(canvas.objects[0]["points"])
    center=before.mean(axis=0)
    dot=((after-before)*(before-center)).sum(axis=1)
    if mode=="К центру (сжать)":
        assert np.all(dot<=1e-8) and np.any(dot<0)
    elif mode=="От центра (расширить)":
        assert np.all(dot>=-1e-8) and np.any(dot>0)
    press(window.undo_btn)
    assert canvas.objects==original


def test_contrast_direction_dialog_cancel(editor,monkeypatch):
    from desktop.app import RadialDirectionDialog
    window,errors=editor
    rectangle(window)
    original=copy.deepcopy(window.canvas.objects)
    def cancel(dialog):
        dialog.reject()
        return dialog.result()
    monkeypatch.setattr(RadialDirectionDialog,"exec",cancel)
    press(window.contour_contrast_btn)
    assert window._job is None and window.canvas.objects==original and not errors


@pytest.mark.parametrize("theme",["dark","light"])
def test_radial_direction_icons_theme_and_exclusivity(theme):
    from desktop.app import RadialDirectionDialog
    app=QApplication.instance() or QApplication([])
    dialog=RadialDirectionDialog(None,theme)
    try:
        assert dialog.selection()==("INWARD","К центру (сжать)")
        for direction,button in dialog.direction_buttons.items():
            assert not button.icon().isNull() and not button.text()
            button.click()
            assert dialog.selection()[0]==direction
            assert sum(b.isChecked() for b in dialog.direction_buttons.values())==1
    finally:dialog.close()

def test_unknown_tool_does_not_start_polygon(editor):
    window,errors=editor
    canvas=window.canvas
    tool(window,"DRAW")
    before=copy.deepcopy((canvas.objects,canvas.pending,canvas.stroke,canvas.mask_operation,
                          canvas._undo,canvas._redo,canvas._pending_redo))
    blocked=[]
    canvas.editBlocked.connect(blocked.append)
    # Inject an invalid internal mode, bypassing the existing set_tool guard.
    canvas.tool_mode="UNKNOWN"
    try:
        vertex(window,(180,180))
        assert blocked==["Неизвестный инструмент"]
        assert (canvas.objects,canvas.pending,canvas.stroke,canvas.mask_operation,
                canvas._undo,canvas._redo,canvas._pending_redo)==before
        assert not window.dirty and not errors
    finally:
        canvas.set_tool("DRAW")


@pytest.mark.parametrize("state",["dirty","pending","stroke","translation","vertex_drag","unbound"])
def test_direct_local_approval_rejects_unfinished_editor(editor,monkeypatch,state):
    window,errors=editor
    rectangle(window)
    press(window.save_btn)
    assert window.asset["status"]=="DRAFT" and window.asset["revision"]>0
    assert window.approve_btn.isEnabled()
    canvas=window.canvas
    original=copy.deepcopy(window.asset)
    before=copy.deepcopy((canvas.objects,canvas.mask_operation,canvas._undo,canvas._redo))
    calls=[]
    def unexpected(*args,**kwargs):
        calls.append(True)
        raise AssertionError("Approval must not enter service or SARA review")
    monkeypatch.setattr(window.studio,"sara_coverage_required",unexpected)
    monkeypatch.setattr(window.studio,"approve_mock",unexpected)
    reason=canvas.edit_block_reason
    try:
        if state=="dirty":
            window.dirty=True
        elif state=="pending":
            canvas.pending=[[180.,180.]]
        elif state=="stroke":
            canvas.stroke=[[180.,180.]]
        elif state=="translation":
            canvas.translation=([250.,250.],canvas.objects[0]["id"],copy.deepcopy(canvas.objects[0]["points"]))
        elif state=="vertex_drag":
            from PySide6.QtCore import QPointF
            canvas._vertex_drag=(QPointF(),canvas.objects[0]["id"],0,Qt.MouseButton.LeftButton)
        else:
            canvas.edit_block_reason="Test project binding denial"
        # Do not rely on a refreshed widget: the direct handler must inspect
        # actual state even if its formerly enabled button is stale.
        assert not window.can_approve_current()
        window.approve()
        assert not calls and not errors
        assert window.asset==original
        assert (canvas.objects,canvas.mask_operation,canvas._undo,canvas._redo)==before
    finally:
        window.dirty=False
        canvas.edit_block_reason=reason
        canvas.cancel_pending()
    assert window.can_approve_current()

@pytest.mark.parametrize("gesture",["vertex","translation"])
def test_live_capture_blocks_competing_editor_actions(editor,monkeypatch,gesture):
    """Existing saved draft + actual Qt capture: no competing service/modal action."""
    from PySide6.QtWidgets import QMessageBox
    from desktop import smart_contour_ui,video_preview_ui,source_family_dialog
    from desktop import mask_postprocess_dialog,instance_separation_dialog

    window,errors=editor
    rectangle(window)
    press(window.save_btn)
    tool(window,"MOVE")
    canvas=window.canvas
    canvas.list_polygon_edit=True
    saved=copy.deepcopy(window.asset)
    before=copy.deepcopy((canvas.objects,canvas.mask_operation,canvas._undo,canvas._redo,canvas._pending_redo))
    p=canvas.objects[0]["points"]
    start=point(window,p[0] if gesture=="vertex" else [(p[0][0]+p[2][0])/2,(p[0][1]+p[2][1])/2])
    end=point(window,(150,150) if gesture=="vertex" else (330,300))
    assert not canvas.has_unfinished_geometry() and not window.dirty
    assert window.editor_task_btn.isEnabled()
    assert smart_contour_ui.allowed(window) and video_preview_ui.idle(window)
    QTest.mousePress(canvas,Qt.MouseButton.LeftButton,pos=start)
    QTest.mouseMove(canvas,end,20)
    try:
        assert canvas.geometry_gesture_active() and canvas.has_unfinished_geometry()
        assert (canvas._vertex_drag is not None)==(gesture=="vertex")
        assert (canvas.translation is not None)==(gesture=="translation")
        assert not window.dirty
        assert not window.editor_task_btn.isEnabled()
        assert not smart_contour_ui.allowed(window) and not video_preview_ui.idle(window)
        calls=[];warnings=[]
        def unexpected(*args,**kwargs):
            calls.append(True)
            raise AssertionError("Competing action must not start")
        with monkeypatch.context() as patch:
            patch.setattr(QMessageBox,"warning",lambda *args,**kwargs:warnings.append(args[1]))
            patch.setattr(QMessageBox,"question",unexpected)
            patch.setattr(window.studio,"save",unexpected)
            patch.setattr(window,"start_job",unexpected)
            patch.setattr(source_family_dialog,"SourceFamilyDialog",unexpected)
            patch.setattr(mask_postprocess_dialog,"MaskPostprocessDialog",unexpected)
            patch.setattr(instance_separation_dialog,"InstanceSeparationDialog",unexpected)
            assert window.resolve_workspace_edits() is False
            assert window._ready_to_submit(cv2d=True) is False
            window.open_task_evidence(saved["id"],saved["revision"])
            window.open_source_family(saved["id"])
            window.postprocess_mask()
            window.separate_instances()
            window.run_ai()
            window.save()
            assert not calls and len(warnings)==2 and not errors
        assert canvas.geometry_gesture_active() and window.asset==saved
        assert (canvas.objects,canvas.mask_operation,canvas._undo,canvas._redo,canvas._pending_redo)==before
    finally:
        canvas.cancel_geometry_gesture()
        QTest.mouseRelease(canvas,Qt.MouseButton.LeftButton,pos=end)
    assert not canvas.has_unfinished_geometry() and not window.dirty
    assert window.asset==saved and window.resolve_workspace_edits()
    assert window.editor_task_btn.isEnabled()
    assert smart_contour_ui.allowed(window) and video_preview_ui.idle(window)
    assert (canvas.objects,canvas.mask_operation,canvas._undo,canvas._redo,canvas._pending_redo)==before

def test_mask_operation_save_boundary_and_rollback(editor,monkeypatch):
    """Real saved project revision and deterministic replay; inject failure after evidence INSERT."""
    from desktop.mask_postprocess_dialog import MaskPostprocessDialog
    from backend.studio import mask_operation_evidence
    from PySide6.QtWidgets import QDialog

    window,errors=editor
    rectangle(window)
    press(window.save_btn)
    saved=copy.deepcopy(window.asset)
    canvas=window.canvas
    def confirmed_preview(dialog):
        dialog.operation.setCurrentIndex(dialog.operation.findData("ERODE"))
        dialog.value.setValue(2)
        dialog.preview()
        assert dialog.result is not None
        dialog.confirm.setChecked(True)
        return QDialog.DialogCode.Accepted
    monkeypatch.setattr(MaskPostprocessDialog,"exec",confirmed_preview)
    window.postprocess_mask()
    assert not errors and window.dirty and window.save_btn.isEnabled()
    assert canvas.mask_operation is not None and canvas.mask_output_awaits_save(0)
    assert len(canvas._undo)==1 and not canvas._redo
    original=copy.deepcopy(saved["objects"])
    output=copy.deepcopy(canvas.objects)
    event=copy.deepcopy(canvas.mask_operation)
    assert output!=original and event["outputs"]==output

    window.history_action(canvas.undo)
    assert canvas.objects==original and canvas.mask_operation is None and not window.dirty
    window.history_action(canvas.redo)
    assert canvas.objects==output and canvas.mask_operation==event and window.dirty
    before=copy.deepcopy((canvas.objects,canvas.mask_operation,canvas._undo,canvas._redo,canvas._pending_redo))
    assert not window.remove_btn.isEnabled()
    window.remove_object()
    with pytest.raises(ValueError,match="Сохраните результат"):
        canvas.paint_stroke([[240,240]])
    with pytest.raises(ValueError,match="Сохраните результат"):
        canvas.paint_stroke([[240,240]],erase=True)
    other=next(i for i in range(window.category.count())
               if window.category.itemData(i) in canvas.categories
               and window.category.itemData(i)!=output[0]["categoryId"])
    window.category.setCurrentIndex(other)
    assert not window.reclassify_btn.isEnabled()
    window.reclassify_object()
    assert (canvas.objects,canvas.mask_operation,canvas._undo,canvas._redo,canvas._pending_redo)==before

    record=mask_operation_evidence.record
    def fail_after_insert(*args,**kwargs):
        record(*args,**kwargs)
        raise RuntimeError("Injected mask evidence publication failure")
    with monkeypatch.context() as patch:
        patch.setattr(mask_operation_evidence,"record",fail_after_insert)
        window.save()
    assert errors==["Injected mask evidence publication failure"]
    errors.clear()
    assert window.asset==saved and window.studio.get_asset(saved["id"])==saved
    assert window.studio.mask_operation_evidence(saved["id"],saved["revision"]+1)==[]
    assert window.dirty and window.save_btn.isEnabled()
    assert (canvas.objects,canvas.mask_operation,canvas._undo,canvas._redo,canvas._pending_redo)==before

    window.save()
    assert not errors and not window.dirty
    assert window.asset["revision"]==saved["revision"]+1 and window.asset["objects"]==output
    assert canvas.mask_operation is None and not canvas.mask_output_awaits_save(0)
    evidence=window.studio.mask_operation_evidence(saved["id"],window.asset["revision"])
    assert len(evidence)==1 and evidence[0]["operation"]=="ERODE"
    assert evidence[0]["inputRevision"]==saved["revision"]
    window.load_asset(saved["id"])
    assert canvas.objects==output and not canvas._undo and not canvas._redo
    assert window.studio.mask_operation_evidence(saved["id"],window.asset["revision"])==evidence

@pytest.mark.parametrize("mode",["BRUSH","ERASER"])
@pytest.mark.parametrize("cancel",["focus","resize","overlay","ungrab","category","radius"])
def test_raster_capture_cancel_preserves_saved_draft(editor,mode,cancel):
    """Actual Qt raster press/move, cancellation event, and late release."""
    from PySide6.QtCore import QEvent,QSize
    from PySide6.QtGui import QFocusEvent,QResizeEvent
    window,errors=editor
    rectangle(window)
    press(window.save_btn)
    tool(window,mode)
    canvas=window.canvas
    saved=copy.deepcopy(window.asset)
    before=copy.deepcopy((canvas.objects,canvas.mask_operation,canvas._undo,canvas._redo,canvas._pending_redo))
    signals=[]
    canvas.changed.connect(lambda:signals.append(True))
    start=point(window,(140,140) if mode=="BRUSH" else (240,240))
    end=point(window,(160,160) if mode=="BRUSH" else (280,260))
    QTest.mousePress(canvas,Qt.MouseButton.LeftButton,pos=start)
    QTest.mouseMove(canvas,end,20)
    try:
        assert canvas.stroke and canvas.pointer_capture_active()
        assert canvas.has_unfinished_geometry() and not canvas.geometry_gesture_active()
        assert not window.save_btn.isEnabled()
        zoom=canvas.zoom
        canvas.zoom_by(2)
        assert canvas.zoom==zoom and canvas.stroke
        if cancel=="focus":
            QApplication.sendEvent(canvas,QFocusEvent(QEvent.Type.FocusOut))
        elif cancel=="resize":
            QApplication.sendEvent(canvas,QResizeEvent(canvas.size(),QSize(canvas.width()+1,canvas.height())))
        elif cancel=="overlay":
            mode_before=canvas.overlay_mode
            canvas.set_overlay("MASK" if mode_before!="MASK" else "POLYGON",canvas.selected_index)
        elif cancel=="ungrab":
            QApplication.sendEvent(canvas,QEvent(QEvent.Type.UngrabMouse))
        elif cancel=="category":
            other=next(i for i in range(window.category.count())
                       if window.category.itemData(i) in canvas.categories
                       and window.category.itemData(i)!=canvas.category)
            window.category.setCurrentIndex(other)
        else:
            window.brush_size.setValue(canvas.brush_radius+1)
        assert not canvas.pointer_capture_active() and not canvas.has_unfinished_geometry()
    finally:
        QTest.mouseRelease(canvas,Qt.MouseButton.LeftButton,pos=end)
    assert not canvas.has_unfinished_geometry()
    assert not window.dirty and window.asset==saved and window.studio.get_asset(saved["id"])==saved
    assert (canvas.objects,canvas.mask_operation,canvas._undo,canvas._redo,canvas._pending_redo)==before
    assert not signals and not errors


@pytest.mark.parametrize("invalid",["unknown","move","stroke"])
def test_direct_finish_polygon_denies_wrong_context(editor,invalid):
    window,errors=editor
    canvas=window.canvas
    tool(window,"DRAW")
    canvas.pending=[[180.,180.],[420.,180.],[420.,380.]]
    if invalid=="stroke":
        canvas.stroke=[[240.,240.]]
    else:
        canvas.tool_mode="UNKNOWN" if invalid=="unknown" else "MOVE"
    before=copy.deepcopy((canvas.objects,canvas.pending,canvas.stroke,canvas.mask_operation,
                          canvas._undo,canvas._redo,canvas._pending_redo))
    try:
        with pytest.raises(ValueError,match="Завершите текущий жест"):
            canvas.finish_polygon()
        assert (canvas.objects,canvas.pending,canvas.stroke,canvas.mask_operation,
                canvas._undo,canvas._redo,canvas._pending_redo)==before
        assert not window.dirty and not errors
    finally:
        canvas.cancel_pending()
        canvas.set_tool("DRAW")

@pytest.mark.parametrize("state",["pending","stroke"])
def test_direct_geometry_mutation_denies_incomplete_edit(editor,state):
    window,errors=editor
    rectangle(window)
    press(window.save_btn)
    canvas=window.canvas
    canvas.set_overlay("POLYGON",0)
    before=copy.deepcopy((canvas.objects,canvas.mask_operation,canvas._undo,canvas._redo,canvas._pending_redo))
    if state=="pending":
        canvas.pending=[[100.,100.]]
    else:
        canvas.stroke=[[240.,240.]]
    try:
        with pytest.raises(ValueError,match="Объект недоступен"):
            canvas.move_vertex(0,[170.,170.])
        with pytest.raises(ValueError,match="Объект недоступен"):
            canvas.paint_stroke([[240.,240.]])
        assert (canvas.objects,canvas.mask_operation,canvas._undo,canvas._redo,canvas._pending_redo)==before
        assert not window.dirty and not errors
    finally:
        canvas.cancel_pending()


def test_direct_new_brush_rejects_unassignable_class(editor):
    window,errors=editor
    canvas=window.canvas
    assert not canvas.objects
    original=canvas.category
    before=copy.deepcopy((canvas.objects,canvas.mask_operation,canvas._undo,canvas._redo,canvas._pending_redo))
    canvas.category="invalid-category"
    try:
        with pytest.raises(ValueError,match="Выберите доступный класс"):
            canvas.paint_stroke([[240.,240.]])
        assert (canvas.objects,canvas.mask_operation,canvas._undo,canvas._redo,canvas._pending_redo)==before
        assert not window.dirty and not errors
    finally:
        canvas.category=original

@pytest.mark.parametrize("failure",["read","decode","taxonomy"])
def test_material_load_preflight_failure_preserves_draft(editor,monkeypatch,failure):
    window,errors=editor
    rectangle(window)
    canvas=window.canvas
    saved=copy.deepcopy(window.asset)
    before=copy.deepcopy((canvas.objects,canvas._undo,canvas._redo,canvas.mask_operation,canvas.pending))
    image=canvas.image.cacheKey()
    category=canvas.category
    def fail(*args):raise ValueError("injected preflight failure")
    with monkeypatch.context() as patch:
        if failure=="read":patch.setattr(window.studio,"get_image",fail)
        elif failure=="decode":patch.setattr(window.studio,"get_image",lambda *args:b"invalid png")
        else:patch.setattr(window.studio,"taxonomy_for",fail)
        with pytest.raises(ValueError):
            window.load_asset(saved["id"])
    assert window.asset==saved and window.dirty and canvas.image.cacheKey()==image
    assert canvas.category==category
    assert (canvas.objects,canvas._undo,canvas._redo,canvas.mask_operation,canvas.pending)==before
    assert window.studio.get_asset(saved["id"])==saved and not errors


def test_committed_save_reload_failure_requires_reopen(editor,monkeypatch):
    window,errors=editor
    rectangle(window)
    identifier=window.asset["id"];revision=window.asset["revision"]
    objects=copy.deepcopy(window.canvas.objects)
    def fail(*args):raise ValueError("injected reload failure")
    with monkeypatch.context() as patch:
        patch.setattr(window.studio,"get_image",fail)
        window.save()
        assert window.asset is None and window.canvas.image.isNull() and not window.canvas.objects
        assert not window.dirty and not window.save_btn.isEnabled()
        assert len(errors)==1 and "Запись завершена" in errors[0]
        window.save()
    durable=window.studio.get_asset(identifier)
    assert durable["revision"]==revision+1 and durable["objects"]==objects
    window.load_asset(identifier)
    assert window.asset==durable and window.canvas.objects==objects and not window.dirty


@pytest.mark.parametrize("operation",["postprocess","separate","negative","approve"])
def test_modal_confirmation_rejects_changed_context(editor,monkeypatch,operation):
    from PySide6.QtWidgets import QMessageBox,QDialog
    from desktop.mask_postprocess_dialog import MaskPostprocessDialog
    from desktop.instance_separation_dialog import InstanceSeparationDialog
    window,errors=editor
    if operation!="negative":
        rectangle(window);press(window.save_btn)
    canvas=window.canvas
    saved=copy.deepcopy(window.asset)
    before=copy.deepcopy((canvas.objects,canvas._undo,canvas._redo,canvas.mask_operation))
    def changed(*args):
        window._ai_epoch+=1
        return QMessageBox.StandardButton.Yes
    def forbidden(*args,**kwargs):
        pytest.fail("Stale confirmation reached persistence")
    monkeypatch.setattr(window.studio,"mark_negative",forbidden)
    monkeypatch.setattr(window.studio,"approve_mock",forbidden)
    monkeypatch.setattr(QMessageBox,"question",changed)
    if operation=="approve":
        monkeypatch.setattr(window.studio,"sara_coverage_required",lambda *args:True)
        monkeypatch.setattr(window.studio,"sara_review_info",lambda *args:(np.zeros((canvas.image.height(),canvas.image.width()),np.uint8),{"changes":[]}))
        window.approve()
    elif operation=="negative":window.mark_negative()
    else:
        def accept(dialog):
            window._ai_epoch+=1
            dialog.result=np.ones((canvas.image.height(),canvas.image.width()),np.uint8)
            dialog.confirm.setChecked(True)
            return QDialog.DialogCode.Accepted
        if operation=="postprocess":
            monkeypatch.setattr(MaskPostprocessDialog,"exec",accept)
            window.postprocess_mask()
        else:
            monkeypatch.setattr(InstanceSeparationDialog,"exec",accept)
            window.separate_instances()
    assert not errors and not window.dirty and window.asset==saved
    assert window.studio.get_asset(saved["id"])==saved
    assert (canvas.objects,canvas._undo,canvas._redo,canvas.mask_operation)==before


@pytest.mark.parametrize("boundary",["move","release","direct"])
def test_brush_sample_overflow_preserves_history(editor,boundary):
    window,errors=editor
    rectangle(window);press(window.save_btn);tool(window,"BRUSH")
    canvas=window.canvas
    saved=copy.deepcopy(window.asset)
    before=copy.deepcopy((canvas.objects,canvas._undo,canvas._redo,canvas.mask_operation))
    points=[[240.,240.]]*10000
    if boundary=="direct":
        with pytest.raises(ValueError,match="10 000"):
            canvas.paint_stroke(points+[[280.,280.]])
    else:
        start=point(window,(240,240));end=point(window,(280,280))
        QTest.mousePress(canvas,Qt.MouseButton.LeftButton,pos=start)
        assert canvas.stroke
        canvas.stroke=points
        if boundary=="move":
            QTest.mouseMove(canvas,end,20)
        QTest.mouseRelease(canvas,Qt.MouseButton.LeftButton,pos=end)
        assert not canvas.pointer_capture_active()
    assert not errors and not window.dirty
    assert (canvas.objects,canvas._undo,canvas._redo,canvas.mask_operation)==before
    assert window.studio.get_asset(saved["id"])==saved


def test_overlay_error_synchronizes_selector(editor,monkeypatch):
    window,errors=editor
    rectangle(window);press(window.save_btn)
    def fail(*args):raise ValueError("injected overlay limit")
    with monkeypatch.context() as patch:
        patch.setattr(window.canvas,"set_overlay",fail)
        window.overlay.setCurrentIndex(window.overlay.findData("ALL_MASKS"))
    assert window.overlay.currentData()==window.canvas.overlay_mode=="POLYGON"
    assert window.canvas.mask_preview.isNull() and len(errors)==1
    assert window.canvas.objects==window.asset["objects"] and not window.dirty

def test_failed_material_switch_keeps_active_image_and_selection(editor,monkeypatch,tmp_path):
    from PIL import Image
    from PySide6.QtCore import Qt
    window,errors=editor
    rectangle(window)
    canvas=window.canvas
    original=copy.deepcopy(window.asset)
    before=copy.deepcopy((canvas.objects,canvas._undo,canvas._redo))
    image_key=canvas.image.cacheKey()
    path=tmp_path/"different-material.png"
    Image.new("RGB",(320,240),(40,80,120)).save(path)
    target=window.studio.import_file(path)
    window.refresh_assets(original["id"])
    row=next(i for i in range(window.asset_list.count())
             if window.asset_list.item(i).data(Qt.ItemDataRole.UserRole)==target["id"])
    monkeypatch.setattr(window,"confirm_discard",lambda:True)
    read=window.studio.get_image
    def fail(identifier):
        if identifier==target["id"]:raise ValueError("injected different-material read failure")
        return read(identifier)
    with monkeypatch.context() as patch:
        patch.setattr(window.studio,"get_image",fail)
        window.asset_list.setCurrentRow(row)
        # PR 13 defers selection until the native row signal has returned.
        assert window._asset_selection_timer.isActive()
        QApplication.processEvents()
        assert not window._asset_selection_timer.isActive()
        assert window.asset_list.currentItem().data(Qt.ItemDataRole.UserRole)==original["id"]
        assert window.asset==original and canvas.image.cacheKey()==image_key and window.dirty
        assert (canvas.objects,canvas._undo,canvas._redo)==before
        assert len(errors)==1 and "different-material" in errors[0]
    assert window.studio.get_asset(original["id"])==original
    assert window.studio.get_asset(target["id"])==target

def test_published_save_with_failed_list_refresh_stays_blocked(editor,monkeypatch):
    window,errors=editor
    rectangle(window)
    identifier=window.asset["id"];revision=window.asset["revision"]
    objects=copy.deepcopy(window.canvas.objects)
    def fail(*args):raise ValueError("injected storage list failure")
    with monkeypatch.context() as patch:
        patch.setattr(window.studio,"get_image",fail)
        patch.setattr(window.studio,"list_assets",fail)
        window.save()
        assert window.asset is None and window.canvas.image.isNull()
        assert not window.canvas.objects and not window.canvas.isEnabled()
        assert not window.dirty and not window.save_btn.isEnabled()
        assert len(errors)==1 and "Запись завершена" in errors[0] and "обновление редактора" in errors[0]
        window.save()
    durable=window.studio.get_asset(identifier)
    assert durable["revision"]==revision+1 and durable["objects"]==objects
    window.load_asset(identifier)
    assert window.canvas.isEnabled() and window.asset==durable


def test_material_install_failure_blocks_mixed_context(editor,monkeypatch):
    window,errors=editor
    rectangle(window);press(window.save_btn)
    identifier=window.asset["id"]
    apply=window._apply_category_state
    def fail(state):
        apply(state)
        raise ValueError("injected Qt commit failure")
    with monkeypatch.context() as patch:
        patch.setattr(window,"_apply_category_state",fail)
        with pytest.raises(ValueError,match="injected Qt commit"):
            window.load_asset(identifier)
        assert window.asset is None and window.canvas.image.isNull()
        assert not window.canvas.objects and not window.canvas.isEnabled()
        assert not window.save_btn.isEnabled() and not window.approve_btn.isEnabled()
    window.load_asset(identifier)
    assert window.asset==window.studio.get_asset(identifier) and window.canvas.isEnabled()
    assert not errors


def test_empty_material_reset_clears_transient_editor_state(editor):
    window,errors=editor
    rectangle(window)
    canvas=window.canvas
    assert canvas.objects and canvas._undo
    canvas.hidden_objects.add(canvas.objects[0]["id"])
    canvas.locked_objects.add(canvas.objects[0]["id"])
    canvas.ai_points=[(20.,20.,1)]
    window.reset_material_context("Рабочий список пуст.")
    assert window.asset is None and not window.dirty and not canvas.isEnabled()
    assert canvas.image.isNull() and not canvas.objects
    assert not canvas._undo and not canvas._redo and canvas.mask_operation is None
    assert not canvas.hidden_objects and not canvas.locked_objects
    assert not canvas.ai_points and not canvas.pending and not canvas.pointer_capture_active()
    assert window.object_list.count()==0 and not window.save_btn.isEnabled() and not errors
    window.load_asset("demo-image")
    assert canvas.isEnabled() and window.asset is not None


def test_preparation_modal_stale_context_cannot_schedule(editor,monkeypatch):
    from desktop import app as desktop_app
    window,errors=editor
    jobs=[]
    class Dialog:
        recipe={"unused":True}
        preview_sha="unused"
        def __init__(self,*args,**kwargs):pass
        def exec(self):
            window._ai_epoch+=1
            return True
    monkeypatch.setattr(window.studio,"preparation_policy",lambda *args:(False,None))
    monkeypatch.setattr(desktop_app,"PreparationDialog",Dialog)
    monkeypatch.setattr(window,"start_job",lambda *args,**kwargs:jobs.append(args))
    window.prepare_dialog()
    assert not jobs and not errors
    assert window.asset["revision"]==0

def test_asset_list_refresh_failure_releases_switch_guard(editor,monkeypatch):
    window,errors=editor
    active=copy.deepcopy(window.asset)
    def fail(*args):raise ValueError("injected list population failure")
    with monkeypatch.context() as patch:
        patch.setattr(window.asset_list,"addItem",fail)
        with pytest.raises(ValueError,match="injected list population"):
            window.refresh_assets()
        assert not window._switching
        assert window.asset==active
    window.refresh_assets()
    assert window.asset_list.currentItem().data(Qt.ItemDataRole.UserRole)==active["id"]
    assert not window._switching and not errors


def test_saved_target_context_supports_nonactive_material_and_rejects_stale(editor):
    window,errors=editor
    target=window.studio.get_asset(window.asset["id"])
    window.reset_material_context("Рабочий список пуст.")
    context=window.saved_modal_context()
    assert window.saved_target_current(context,target)
    window._ai_epoch+=1
    assert not window.saved_target_current(context,target)
    window.load_asset(target["id"])
    context=window.saved_modal_context()
    assert window.saved_target_current(context,target)
    rectangle(window)
    assert not window.saved_target_current(context,target)
    assert window.studio.get_asset(target["id"])==target and not errors


def test_saved_target_context_rejects_changed_revision(editor,monkeypatch):
    window,errors=editor
    target=window.studio.get_asset(window.asset["id"])
    context=window.saved_modal_context()
    assert window.saved_target_current(context,target)
    changed=copy.deepcopy(target)
    changed["revision"]+=1
    monkeypatch.setattr(window.studio,"get_asset",lambda identifier:changed)
    assert not window.saved_target_current(context,target)
    assert not window.dirty and not errors

@pytest.mark.parametrize("boundary",["epoch","selection","binding"])
def test_classification_modal_rejects_changed_context(editor,monkeypatch,boundary):
    from PySide6.QtWidgets import QDialog
    window,errors=editor
    window.open_page(window.workspace_page)
    window.workspace_items.setCurrentRow(0)
    identifier=window.workspace_items.currentItem().data(Qt.ItemDataRole.UserRole)
    before=window.studio.get_asset(identifier)
    bound=window.studio.material_binding(identifier)
    writes=[]
    monkeypatch.setattr(window.studio,"set_material_categories",lambda *args:writes.append(args))
    def accept(dialog):
        if boundary=="epoch":window._ai_epoch+=1
        elif boundary=="selection":window.workspace_items.setCurrentRow(-1)
        else:
            changed=dict(bound,material_json="[]")
            monkeypatch.setattr(window.studio,"material_binding",lambda *args:changed)
        return QDialog.DialogCode.Accepted
    monkeypatch.setattr(QDialog,"exec",accept)
    window.bind_workspace_material()
    assert not writes and not errors
    assert window.studio.get_asset(identifier)==before


def test_classification_commit_reload_failure_requires_reopen(editor,monkeypatch):
    from PySide6.QtWidgets import QDialog,QListWidget
    window,errors=editor
    rectangle(window)
    window.save()
    before=window.studio.get_asset(window.asset["id"])
    window.open_page(window.workspace_page)
    window.workspace_items.setCurrentRow(0)
    assert window.workspace_items.currentItem().data(Qt.ItemDataRole.UserRole)==before["id"]
    def accept(dialog):
        choices=dialog.findChild(QListWidget)
        for index in range(choices.count()):
            choices.item(index).setCheckState(Qt.CheckState.Unchecked)
        return QDialog.DialogCode.Accepted
    monkeypatch.setattr(QDialog,"exec",accept)
    with monkeypatch.context() as patch:
        def fail(*args):raise ValueError("injected classification reload failure")
        patch.setattr(window,"load_asset",fail)
        window.bind_workspace_material()
    after=window.studio.get_asset(before["id"])
    assert after["revision"]==before["revision"]+1
    assert after["objects"]==before["objects"]
    assert window.studio.material_binding(before["id"])["material_json"]=="[]"
    assert window.asset is None and not window.canvas.isEnabled()
    assert len(errors)==1 and "Запись завершена" in errors[0]
    window.load_asset(before["id"])
    assert window.asset==after


@pytest.mark.parametrize("route",["image-picker","video-picker","video-interval","image-confirm","video-confirm"])
def test_import_modal_changed_context_cannot_schedule(editor,monkeypatch,route):
    from pathlib import Path
    from desktop import app as desktop_app
    window,errors=editor
    jobs=[]
    monkeypatch.setattr(window,"start_job",lambda *args,**kwargs:jobs.append(args))
    def pick(*args,**kwargs):
        window._ai_epoch+=1
        return "fixture.png",""
    def interval(*args,**kwargs):
        window._ai_epoch+=1
        return 2,True
    def confirm():
        window._ai_epoch+=1
        return True
    if route.endswith("picker"):
        monkeypatch.setattr(desktop_app.QFileDialog,"getOpenFileName",pick)
        (window.import_dialog if route=="image-picker" else window.video_dialog)()
    elif route=="video-interval":
        monkeypatch.setattr(desktop_app.QInputDialog,"getInt",interval)
        window.video_options(Path("fixture.mp4"))
    else:
        monkeypatch.setattr(window,"confirm_discard",confirm)
        if route=="image-confirm":window.import_path(Path("fixture.png"))
        else:window.import_video_path(Path("fixture.mp4"),2)
    assert not jobs and not errors
    assert window.asset["revision"]==0

@pytest.mark.parametrize("change",["epoch","selection","locking","none"])
def test_object_menu_context_fence(editor,monkeypatch,change):
    from PySide6.QtWidgets import QMenu
    window,errors=editor
    rectangle(window)
    window.object_list.setCurrentRow(0)
    obj=copy.deepcopy(window.canvas.objects[0])
    key=obj["id"]
    position=window.object_list.visualItemRect(window.object_list.item(0)).center()
    def select(menu,*args):
        if change=="epoch":window._ai_epoch+=1
        elif change=="selection":window.object_list.setCurrentRow(-1)
        elif change=="locking":window.canvas.locked_objects.add(key)
        return menu.actions()[0]
    # Shiboken may resolve the native instance method despite a class patch.
    # Override on a Python subclass at the consumer binding instead.
    class SelectedMenu(QMenu):
        def exec(self, *args):
            return select(self, *args)
    monkeypatch.setattr("desktop.app.QMenu", SelectedMenu)
    window.object_menu(position)
    assert (key in window.canvas.hidden_objects)==(change=="none")
    assert (key in window.canvas.locked_objects)==(change=="locking")
    assert window.canvas.objects==[obj] and not errors

@pytest.mark.parametrize("stage",["picker","confirm","capture","unchanged"])
def test_local_batch_import_context_fence(editor,monkeypatch,stage):
    from PySide6.QtWidgets import QFileDialog
    window,errors=editor
    jobs=[]
    monkeypatch.setattr(window,"start_job",lambda *args,**kwargs:jobs.append(args))
    def pick(*args,**kwargs):
        if stage=="picker":window._ai_epoch+=1
        return ["fixture.png"],""
    def confirm():
        if stage=="confirm":window._ai_epoch+=1
        if stage=="capture":
            monkeypatch.setattr(window.canvas,"pointer_capture_active",lambda:True)
        return True
    monkeypatch.setattr(QFileDialog,"getOpenFileNames",pick)
    monkeypatch.setattr(window,"confirm_discard",confirm)
    window.import_local_batch()
    assert len(jobs)==(1 if stage=="unchanged" else 0)
    assert not errors
    # Reset synthetic capture for fixture teardown.
    if stage=="capture":
        monkeypatch.setattr(window.canvas,"pointer_capture_active",lambda:False)


def test_batch_reload_failure_preserves_other_errors(editor,monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    window,errors=editor
    asset=window.studio.get_asset(window.asset["id"])
    warnings=[]
    monkeypatch.setattr(QMessageBox,"warning",lambda *args: warnings.append(args[2]))
    def fail(*args):
        raise ValueError("injected batch reload failure")
    monkeypatch.setattr(window,"load_asset",fail)
    window._show_batch([asset],["second material failed"])
    assert "Импортировано/открыто: 1" in window.batch_summary.text()
    assert "Ошибок: 1" in window.batch_summary.text()
    assert "Требуется повторное открытие" in window.batch_summary.text()
    assert "Запись завершена" in window.status.text()
    assert window.asset is None and not window.canvas.isEnabled()
    assert warnings==["second material failed"]
    assert len(errors)==1 and "Запись завершена" in errors[0]
    assert window.studio.get_asset(asset["id"])==asset

def test_dirty_is_published_before_ai_action_refresh(editor,monkeypatch):
    window,errors=editor
    rectangle(window)
    window.save()
    original=copy.deepcopy(window.canvas.objects)
    seen=[]
    def observe():
        seen.append(window.dirty)
    with monkeypatch.context() as patch:
        patch.setattr(window,"clear_ai",observe)
        window.object_list.setCurrentRow(0)
        window.canvas.set_tool("MOVE")
        changed=copy.deepcopy(window.canvas.objects[0]["points"][0])
        changed[0]+=1
        window.canvas.move_vertex(0,changed)
        window.canvas.undo()
        assert window.canvas.objects==original
    assert seen==[True,False]
    assert not window.dirty and not errors


def test_pending_mask_evidence_is_not_a_clean_saved_context(editor,monkeypatch):
    """Synthetic evidence-only transient state; no claim of a valid operation."""
    from PySide6.QtWidgets import QMessageBox
    window,errors=editor
    rectangle(window)
    window.save()
    saved=copy.deepcopy(window.asset)
    context=window.saved_modal_context()
    assert window.can_approve_current()
    # Exercise a direct boundary before a queued changed notification updates
    # the cached dirty flag. Geometry itself remains identical.
    window.canvas.mask_operation={"operation":"TEST_ONLY","outputs":[]}
    try:
        assert not window.dirty and window.draft_changed()
        assert not window.can_approve_current()
        assert not window.saved_modal_current(context)
        assert not window.saved_target_current(context,saved)
        prompts=[]
        def cancel(*args,**kwargs):
            prompts.append(args[1])
            return QMessageBox.StandardButton.Cancel
        monkeypatch.setattr(QMessageBox,"question",cancel)
        assert not window.confirm_discard()
        assert not window.resolve_workspace_edits()
        assert len(prompts)==2
        assert window.studio.get_asset(saved["id"])==saved
        assert not errors
    finally:
        window.canvas.mask_operation=None
        window.on_canvas_changed()


def test_material_search_preserves_active_dirty_draft(editor):
    from PySide6.QtWidgets import QListWidgetItem
    window, errors = editor
    rectangle(window)
    original = copy.deepcopy(window.canvas.objects)
    active = window.asset_list.currentItem()
    assert active is not None
    other = QListWidgetItem("Searchable OTHER material")
    other.setData(Qt.ItemDataRole.UserRole, "search-test-only")
    window.asset_list.addItem(other)
    window.asset_search.setText("  other  ")
    assert not other.isHidden() and not active.isHidden()
    window.asset_search.setText("no-match-unique")
    assert other.isHidden() and not active.isHidden()
    assert window.asset_list.currentItem() == active
    assert window.asset["id"] == "demo-image"
    assert window.dirty and window.canvas.objects == original and not errors
    window.asset_search.clear()
    assert not other.isHidden()
    window.asset_list.takeItem(window.asset_list.row(other))


def test_context_inspector_tracks_selection_without_mutating_draft(editor):
    window, errors = editor
    rectangle(window)
    before = copy.deepcopy(window.canvas.objects)
    window.refresh_object_list()
    assert window.object_context.objectName() == "object_context_summary"
    assert "Polygon" in window.object_context.text()
    assert before == window.canvas.objects
    assert window.dirty and not errors
    if not window.focus_btn.isChecked():
        # The existing explicit inspector action still exposes draft properties.
        assert not window.inspector_btn.isChecked()
        window.inspector_btn.click()
        QApplication.processEvents()
        assert window.box_info.isVisible()
        assert window.canvas.objects==before and window.dirty
        window.inspector_btn.click()
        QApplication.processEvents()
        assert not window.right_panel.isVisible()
    window.object_list.setCurrentRow(-1)
    assert "Объект не выбран" in window.object_context.text()
    assert before == window.canvas.objects


def test_workspace_splitter_rejects_hidden_panel_sizes(editor):
    window, errors = editor
    window.focus_btn.setChecked(False)
    window.inspector_btn.setChecked(True)
    QApplication.processEvents()
    window.splitter.setSizes([180, 600, 240])
    window._remember_workspace_splitter()
    before = window._ui_settings.value("editor/workspace_splitter_sizes")
    assert before is not None
    window.focus_btn.setChecked(True)
    window._remember_workspace_splitter()
    assert window._ui_settings.value("editor/workspace_splitter_sizes") == before
    assert not errors


def test_initial_material_selection_is_stable_after_window_construction(editor):
    window, errors = editor
    assert window.asset is not None
    assert window.asset_list.currentItem() is not None
    assert window.asset_list.currentItem().data(Qt.ItemDataRole.UserRole) == window.asset["id"]
    assert not errors


@pytest.fixture
def review_dialogs(editor):
    """Drive the real preview dialogs without replacing the prediction worker."""
    from desktop.app import RadialDirectionDialog

    window, errors = editor
    timer = QTimer(window)

    def confirm():
        dialog = QApplication.activeModalWidget()
        if isinstance(dialog, RadialDirectionDialog):
            dialog.direction_buttons["INWARD"].click()
            dialog.buttons.button(QDialogButtonBox.StandardButton.Ok).click()
        elif isinstance(dialog, QMessageBox):
            yes = dialog.button(QMessageBox.StandardButton.Yes)
            if yes is None:
                errors.append(dialog.text())
                dialog.reject()
            else:
                yes.click()

    timer.timeout.connect(confirm)
    timer.start(20)
    try:
        yield
    finally:
        timer.stop()


def wait_for_editor_job(window, errors):
    deadline = time.monotonic() + 60
    while window._job is not None and time.monotonic() < deadline:
        worker_tick(10)
    assert window._job is None and not errors, (errors, window.status.text())


@pytest.mark.parametrize("mode", ["seeds", "box", "ai_contour", "contrast"])
def test_rv01_real_segmentation_and_contours(editor, tmp_path, review_dialogs, mode):
    window, errors = editor
    pixels = np.full((600, 960, 3), 180, dtype=np.uint8)
    pixels[190:370, 190:410] = [20, 80, 20]
    path = tmp_path / "target.png"
    Image.fromarray(pixels).save(path)
    asset = window.studio.import_file(path)
    descriptor, _ = fixture_snapshot(window.session)
    window.studio.bind_project_taxonomy(window.taxonomy_cache, descriptor, asset["id"], ["PL-LEAF"])
    window.load_asset(asset["id"])
    window.category.setCurrentIndex(window.category.findData("PL-HEALTHY"))
    window.ai_model.setCurrentIndex(window.ai_model.findData("grabcut"))
    window.ai_smart_click.setChecked(False)
    window.ai_roi.setChecked(False)
    QApplication.processEvents()
    canvas = window.canvas

    def predict():
        press(window.ai_run)
        wait_for_editor_job(window, errors)
        proposal = window.ai_proposal
        assert proposal is not None and proposal.model == "grabcut", window.status.text()
        mask = coco_mask.decode(coco_stats(proposal.object(), 960, 600)["rle"])
        assert mask[260, 280] and not mask[20, 20] and not canvas.ai_preview.isNull()
        return mask

    if mode in ("seeds", "box"):
        if mode == "seeds":
            tool(window, "AI_POS")
            vertex(window, (280, 260))
            tool(window, "AI_NEG")
            vertex(window, (80, 80))
        else:
            tool(window, "AI_BOX")
            vertex(window, (150, 140))
            vertex(window, (460, 420))
        mask = predict()
        assert mask[190:370, 190:410].sum() > 39000 and mask.sum() < 41000
        if mode == "box":
            # Preserve the positive anchor when comparing the two predictions.
            tool(window, "AI_POS")
            vertex(window, (280, 260))
            mask = predict()
            tool(window, "AI_NEG")
            vertex(window, (355, 310))
            x, y, label = canvas.ai_points[-1]
            updated = predict()
            assert label == 0 and mask[int(y), int(x)] and not updated[int(y), int(x)]
            assert updated.sum() < mask.sum()
            mask = updated
        press(window.ai_accept)
        wait_for_editor_job(window, errors)
        assert len(canvas.objects) == 1 and window.asset["revision"] == 1, window.status.text()
        np.testing.assert_array_equal(coco_mask.decode(coco_stats(canvas.objects[0], 960, 600)["rle"]), mask)
    else:
        rectangle(window)
        before = copy.deepcopy(canvas.objects)
        press(window.contour_ai_btn if mode == "ai_contour" else window.contour_contrast_btn)
        wait_for_editor_job(window, errors)
        assert canvas.objects != before and canvas.objects[0]["id"] == before[0]["id"]
        np.testing.assert_allclose(canvas.objects[0]["points"], [[190,190],[410,190],[410,370],[190,370]], atol=5)
        press(window.undo_btn)
        assert canvas.objects == before
        press(window.redo_btn)
        press(window.save_btn)
    assert not errors and not window.dirty
    assert window.studio.get_asset(asset["id"])["objects"] == canvas.objects


@pytest.mark.parametrize("operation", ["mask", "circle"])
def test_rv01_mask_and_circle_pixels(editor, review_dialogs, operation):
    window, errors = editor
    canvas = window.canvas

    def drag(start, end, modifier=Qt.KeyboardModifier.NoModifier):
        QTest.mousePress(canvas, Qt.MouseButton.LeftButton, modifier, point(window, start))
        QTest.mouseMove(canvas, point(window, end))
        QTest.mouseRelease(canvas, Qt.MouseButton.LeftButton, modifier, point(window, end))
        QApplication.processEvents()
        wait_for_editor_job(window, errors)

    def raster():
        assert len(canvas.objects) == 1
        return coco_mask.decode(coco_stats(canvas.objects[0], 960, 600)["rle"])

    if operation == "mask":
        tool(window, "BRUSH")
        drag((200, 200), (300, 200))
        original = raster()
        drag((290, 200), (370, 200))
        expanded = raster()
        assert np.all(expanded >= original) and expanded.sum() > original.sum()
        tool(window, "ERASER")
        drag((330, 200), (360, 200))
        final = raster()
        assert np.all(final <= expanded) and final.sum() < expanded.sum()
    else:
        tool(window, "ELLIPSE")
        drag((100, 100), (300, 250), Qt.KeyboardModifier.ShiftModifier)
        final = raster()
        y, x = np.where(final)
        assert abs(int(np.ptp(x)) - int(np.ptp(y))) <= 1
        assert 145 <= np.ptp(x) + 1 <= 155
    press(window.save_btn)
    assert not errors and not window.dirty
    np.testing.assert_array_equal(raster(), final)


def test_rv01_repeated_native_material_switch(editor, tmp_path):
    window, errors = editor
    window.focus_btn.setChecked(False)
    path = tmp_path / "switch.png"
    Image.new("RGB", (320, 240), (1, 2, 3)).save(path)
    other = window.studio.import_file(path)
    window.refresh_assets("demo-image")
    listing = window.asset_list
    for i in range(30):
        key = other["id"] if i % 2 == 0 else "demo-image"
        # Loading an asset rebuilds the list. Never cache native rows across clicks.
        row = next(j for j in range(listing.count())
                   if listing.item(j).data(Qt.ItemDataRole.UserRole) == key)
        listing.scrollToItem(listing.item(row))
        listing.setFocus()
        pos = listing.visualItemRect(listing.item(row)).center()
        QTest.mouseClick(listing.viewport(), Qt.MouseButton.LeftButton, pos=pos)
        QTest.qWait(10)
        assert window.asset["id"] == key, (i, window.status.text())
        for code in ("ELLIPSE", "FREEHAND", "OBB"):
            assert window.tool_buttons[code].isEnabled() == (key == "demo-image")
    assert not errors


def test_coco_preview_native_readonly(editor, tmp_path):
    """RQ.06: actual button, modal JSON, clipboard, unsaved geometry and history."""
    import hashlib
    import json
    import sqlite3
    from PySide6.QtWidgets import QDialog, QPlainTextEdit, QPushButton

    window, errors = editor
    rectangle(window)

    def persistent_state():
        databases = {}
        files = {}
        for path in sorted(tmp_path.rglob("*")):
            if not path.is_file():
                continue
            if path.suffix == ".sqlite3":
                with sqlite3.connect(path.absolute().as_uri() + "?mode=ro", uri=True) as db:
                    databases[str(path)] = tuple(db.iterdump())
            elif not path.name.endswith(("-wal", "-shm", "-journal", ".lock")):
                files[str(path)] = hashlib.sha256(path.read_bytes()).hexdigest()
        return databases, files

    def editor_state():
        return copy.deepcopy((window.asset, window.dirty,
                              window.canvas._history_state(),
                              window.canvas._undo, window.canvas._redo,
                              window.canvas.iste_pending_ai))

    before = editor_state()
    persisted = persistent_state()
    observed = []
    failures = []

    def inspect_modal():
        modal = QApplication.activeModalWidget()
        try:
            assert isinstance(modal, QDialog)
            view = modal.findChild(QPlainTextEdit, "coco_preview_json")
            assert view is not None and view.isReadOnly()
            raw = view.toPlainText()
            fragment = json.loads(raw)
            assert len(fragment["annotations"]) == 1
            assert fragment["annotations"][0]["segmentation"]
            copy_button = next(b for b in modal.findChildren(QPushButton)
                               if b.text() == "Копировать JSON")
            QTest.mouseClick(copy_button, Qt.MouseButton.LeftButton)
            assert QApplication.clipboard().text() == raw
            observed.append(fragment)
        except Exception as exc:
            failures.append(exc)
        finally:
            if isinstance(modal, QDialog):
                modal.reject()

    assert window.coco_preview_btn.isVisible()
    assert window.coco_preview_btn.isEnabled()
    QTimer.singleShot(100, inspect_modal)
    QTest.mouseClick(window.coco_preview_btn, Qt.MouseButton.LeftButton)
    QApplication.processEvents()
    assert not failures, failures
    assert not errors, errors
    assert len(observed) == 1
    assert editor_state() == before
    assert persistent_state() == persisted
    press(window.undo_btn)
    assert not window.canvas.objects
    press(window.redo_btn)
    assert window.canvas.objects == before[2][0]
