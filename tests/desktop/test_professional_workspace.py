"""Qt offscreen ergonomic and persistence regression; not physical visual UAT."""
import copy
import pytest
from PIL import Image
from PySide6.QtCore import QPointF, QSettings, Qt, QCoreApplication, QEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLineEdit, QMessageBox

from backend.studio.service import Studio
from desktop.app import StudioWindow
from desktop.studio_icons import BUTTON_SIZE, ICON_SIZE
from desktop import app as editor_module
from backend.studio.db import transaction


@pytest.fixture
def editor(tmp_path,monkeypatch):
    app=QApplication.instance() or QApplication([])
    settings_path=tmp_path/"preferences.ini"
    monkeypatch.setattr(editor_module,"QSettings",lambda *_:QSettings(str(settings_path),QSettings.Format.IniFormat))
    studio=Studio(tmp_path/"workspace")
    path=tmp_path/"photo.png"
    Image.new("RGB",(120,80),(100,120,140)).save(path)
    asset=studio.import_file(path)
    studio.save(asset["id"],0,[{"id":"first","categoryId":"class-1","points":[[10,10],[40,10],[40,40],[10,40]]},
                               {"id":"second","categoryId":"class-2","points":[[60,10],[90,10],[90,40],[60,40]]}])
    window=StudioWindow(studio)
    window.resize(1280,800)
    window.show()
    window.activateWindow()
    window.load_asset(asset["id"])
    app.processEvents()
    try:
        yield window
    finally:
        window.dirty=False
        window.canvas.cancel_pending()
        window.close()
        window.deleteLater()
        QCoreApplication.sendPostedEvents(None,QEvent.Type.DeferredDelete)
        app.processEvents()


def test_theme_focus_and_overlay_are_display_only(editor):
    window=editor
    original=copy.deepcopy(window.canvas.objects)
    image=window.studio.get_image(window.asset["id"])
    assert window.theme_choice.currentData()=="dark"
    dark=window.styleSheet()
    window.theme_choice.setCurrentIndex(window.theme_choice.findData("light"))
    assert window.styleSheet()!=dark
    assert window._ui_settings.value("editor/theme")=="light"
    before=window.canvas.width()
    window.focus_btn.click()
    QTest.qWait(50)
    assert not window.left_panel.isVisible() and not window.right_panel.isVisible()
    assert window.category.isVisible() and window.ai_model.isVisible() and window.ai_smart_click.isVisible()
    assert window.canvas.width()>before and window.save_btn.isVisible() and window.ai_accept.isVisible()
    def rendered_color():
        pixmap=window.canvas.grab()
        point=window.canvas.map_point([20,20])*pixmap.devicePixelRatio()
        return pixmap.toImage().pixelColor(point.toPoint()).getRgb()[:3]
    assert rendered_color()!=(100,120,140)
    window.show_overlays.setChecked(False)
    assert rendered_color()==(100,120,140)
    window.mask_strength.setValue(20)
    assert not window.canvas.overlays_visible and window.canvas.overlay_strength==20
    window.focus_btn.click()
    assert window.left_panel.isVisible() and window.right_panel.isVisible()
    assert window.canvas.objects==original and window.studio.get_image(window.asset["id"])==image
    assert window.asset["revision"]==1 and not window.dirty


def test_tool_rail_keyboard_and_save_preserve_context(editor):
    window=editor
    QTest.mouseClick(window.tool_buttons["AI_POS"],Qt.MouseButton.LeftButton)
    assert window.tool.currentData()=="AI_POS" and window.tool_buttons["AI_POS"].isChecked()
    window.canvas.setFocus()
    QTest.keyClick(window.canvas,Qt.Key.Key_P)
    assert window.tool.currentData()=="DRAW" and window.tool_buttons["DRAW"].isChecked()
    window.canvas.zoom=2.5
    window.canvas.pan=QPointF(12,-15)
    window.object_list.setCurrentRow(1)
    window.canvas.setFocus()
    # Create through the existing editor, not a parallel shortcut implementation.
    for p in ([48,34],[63,34],[63,44],[48,44]):
        point=window.canvas.map_point(p).toPoint()
        assert window.canvas.rect().contains(point)
        QTest.mouseClick(window.canvas,Qt.MouseButton.LeftButton,pos=point)
    assert len(window.canvas.pending)==4 and window.finish.isEnabled()
    QTest.keyClick(window.canvas,Qt.Key.Key_Return)
    assert len(window.canvas.objects)==3 and window.dirty
    assert window.save_btn.isEnabled()
    window.save_btn.click()
    assert window.asset["revision"]==2 and not window.dirty
    assert window.canvas.zoom==2.5 and window.canvas.pan==QPointF(12,-15)
    assert window.canvas.objects[window.object_list.currentRow()]["id"]=="second"
    window.load_asset("demo-image")
    assert window.canvas.zoom==1 and window.canvas.pan==QPointF()


def test_space_pan_does_not_create_geometry(editor):
    window=editor
    window.select_tool("DRAW")
    window.canvas.setFocus()
    before=copy.deepcopy(window.canvas.objects)
    center=window.canvas.map_point([50,40]).toPoint()
    QTest.keyPress(window.canvas,Qt.Key.Key_Space)
    QTest.mousePress(window.canvas,Qt.MouseButton.LeftButton,pos=center)
    QTest.mouseMove(window.canvas,center+QPointF(18,10).toPoint())
    QTest.mouseRelease(window.canvas,Qt.MouseButton.LeftButton,pos=center+QPointF(18,10).toPoint())
    QTest.keyRelease(window.canvas,Qt.Key.Key_Space)
    assert window.canvas.pan!=QPointF()
    assert not window.canvas.pending and window.canvas.objects==before and not window.dirty


def test_asset_switch_refusal_preserves_work(editor,monkeypatch):
    window=editor
    window.select_tool("DRAW")
    QTest.mouseClick(window.canvas,Qt.MouseButton.LeftButton,pos=window.canvas.map_point([20,20]).toPoint())
    original=window.asset["id"]
    monkeypatch.setattr(QMessageBox,"question",lambda *_:QMessageBox.StandardButton.No)
    delta=-1 if window.asset_list.currentRow()>0 else 1
    window.step_asset(delta)
    assert window.asset["id"]==original and len(window.canvas.pending)==1
    window.cancel_editor_action()


def test_repeated_view_changes_do_not_change_data(editor):
    window=editor
    initial=copy.deepcopy(window.asset)
    # Bounded widget churn only; not the 8-hour/24-hour soak.
    for i in range(50):
        window.theme_choice.setCurrentIndex(i%2)
        window.focus_btn.setChecked(i%2==0)
        window.mask_strength.setValue(i*2)
        window.show_overlays.setChecked(i%2==0)
        window.load_asset(initial["id"])
    window.focus_btn.setChecked(False)
    assert window.studio.get_asset(initial["id"])==initial
    assert not window.dirty

def test_compact_focus_keeps_critical_controls_and_restores_chrome(editor):
    window=editor
    QTest.qWait(30)
    before=window.canvas.width()*window.canvas.height()
    initial=copy.deepcopy(window.asset)
    window.canvas.setFocus()
    QTest.keyClick(window.canvas,Qt.Key.Key_F11)
    QTest.qWait(50)
    assert window.focus_btn.isChecked()
    assert not window.editor_header.isVisible()
    assert not window.image_title.isVisible() and not window.image_meta.isVisible()
    assert window.canvas.width()*window.canvas.height()>before
    for widget in (window.focus_btn,window.category,window.ai_model,window.ai_smart_click,
                   window.save_btn,window.ai_accept,window.ai_run,window.overlay,
                   *window.tool_buttons.values()):
        assert widget.isVisible()
    assert window.tool_buttons["DRAW"].text()==""
    assert not window.tool_buttons["DRAW"].icon().isNull()
    assert "(P)" in window.tool_buttons["DRAW"].toolTip()
    QTest.keyClick(window.canvas,Qt.Key.Key_F11)
    QTest.qWait(50)
    assert not window.focus_btn.isChecked()
    assert window.editor_header.isVisible() and window.image_title.isVisible()
    assert window.tool_buttons["DRAW"].text()==""
    assert window.tool_buttons["DRAW"].accessibleName()=="Новый полигон"
    assert window.tool_rail.width()==BUTTON_SIZE
    assert window.asset==initial and not window.dirty

def test_inspector_toggle_and_focus_restore(editor):
    window=editor
    initial=copy.deepcopy(window.asset)
    separator=window.editor_view_layout.itemAt(window.editor_view_layout.indexOf(window.show_overlays)+1)
    assert separator.spacerItem() is not None and separator.spacerItem().sizeHint().width()>=8
    window.inspector_btn.setChecked(False)
    assert not window.right_panel.isVisible()
    window.focus_btn.setChecked(True)
    QTest.qWait(20)
    assert window.editor_status_layout.indexOf(window.status)>=0
    assert window.tool_rail.width()==BUTTON_SIZE
    window.focus_btn.setChecked(False)
    assert window.editor_status_layout.indexOf(window.status)>=0
    window.status.setText("Full operation message")
    assert window.status.toolTip()=="Full operation message"
    assert not window.right_panel.isVisible()
    window.inspector_btn.setChecked(True)
    assert window.right_panel.isVisible()
    assert window.asset==initial and not window.dirty


def test_remove_uploaded_photo_from_workspace_preserves_history(editor,monkeypatch):
    window=editor
    identifier=window.asset["id"]
    revision=window.asset["revision"]
    source=window.studio.get_image(identifier)
    assert window.discard_derivative_btn.isEnabled()
    assert " ".join(window.discard_derivative_btn.text().split())=="Убрать фото из списка"
    assert window.discard_derivative_btn.accessibleName()=="Убрать выбранное фото из рабочего списка"
    questions=[]
    def confirm(*args):
        questions.append(args[2])
        return QMessageBox.StandardButton.No
    monkeypatch.setattr(QMessageBox,"question",confirm)
    window.discard_derivative_btn.click()
    assert window.asset["id"]==identifier and window.studio.get_image(identifier)==source
    assert "байты" in questions[0] and "место на диске не освободится" in questions[0]
    monkeypatch.setattr(QMessageBox,"question",lambda *args:QMessageBox.StandardButton.Yes)
    window.discard_derivative_btn.click()
    assert window.asset["id"]=="demo-image" and not window.canvas.image.isNull()
    assert identifier not in {row["id"] for row in window.studio.list_assets()}
    with pytest.raises(ValueError,match="убран из рабочего списка"):
        window.studio.get_asset(identifier)
    with transaction(window.studio.db_path) as db:
        row=db.execute("SELECT revision FROM discarded_assets WHERE asset_id=?",(identifier,)).fetchone()
        retained=db.execute("SELECT length(canonical_blob),length(source_blob) FROM assets WHERE id=?",(identifier,)).fetchone()
    assert row["revision"]==revision and min(retained)>0
    with pytest.raises(ValueError,match="убран из рабочего списка"):
        window.studio.save(identifier,revision,[])


def test_compact_vector_icons_and_active_tool(editor):
    window=editor
    from PySide6.QtGui import QIcon
    from PySide6.QtCore import QSize
    for theme in ("dark","light"):
        window.theme_choice.setCurrentIndex(window.theme_choice.findData(theme))
        for code,button in window.tool_buttons.items():
            assert button.text()=="" and button.accessibleName() and button.toolTip()
            assert not button.icon().pixmap(QSize(18,18),QIcon.Mode.Normal,QIcon.State.On).isNull()
            assert not button.icon().pixmap(QSize(18,18),QIcon.Mode.Disabled,QIcon.State.Off).isNull()
            window.select_tool(code)
            assert [k for k,b in window.tool_buttons.items() if b.isChecked()]==[code]
        for button in (window.focus_btn,window.materials_btn,window.inspector_btn,window.save_btn,window.undo_btn,window.redo_btn):
            assert button.text()=="" and not button.icon().isNull() and button.accessibleName()
        assert window.ai_accept.text()=="" and window.ai_accept.accessibleName()
        assert window._compact_action_caption(window.approve_btn)=="Подтвердить локально"
        assert "".join(window.approve_btn.text().split())=="Подтвердитьлокально"


@pytest.mark.parametrize("theme", ["dark", "light"])
@pytest.mark.parametrize("focus", [False, True])
def test_standard_icon_buttons_and_blocked_click(editor, theme, focus):
    window=editor
    window.theme_choice.setCurrentIndex(window.theme_choice.findData(theme))
    window.focus_btn.setChecked(focus)
    QTest.qWait(30)
    buttons=(*window.tool_buttons.values(), window.midpoints_btn, window.contour_ai_btn,
             window.contour_contrast_btn, window.save_btn, window.finish, window.undo_btn,
             window.redo_btn, window.ai_run, window.ai_accept, window.ai_reject, window.sc_toolbar,
             window.ai_weights, window.ai_import, window.ai_install, window.ai_remove,
             window.remove_btn, window.reclassify_btn, window.postprocess_btn, window.separate_btn)
    for button in buttons:
        assert (button.width(),button.height())==(BUTTON_SIZE,BUTTON_SIZE)
        assert (button.iconSize().width(),button.iconSize().height())==(ICON_SIZE,ICON_SIZE)
        assert button.text()=="" and button.toolTip() and button.accessibleName()
        assert not button.icon().isNull()
        if button.isVisible():
            assert window.rect().contains(button.mapTo(window, button.rect().bottomRight()))
    assert not window.ai_accept.isEnabled()
    previous=copy.deepcopy(window.asset)
    calls=[]
    window.ai_accept.clicked.connect(lambda: calls.append(True))
    # Deliver an attempted click to the window at the disabled control's actual position.
    # The action must remain disabled, while the user receives guidance.
    QTest.mouseClick(window, Qt.MouseButton.LeftButton,
                     pos=window.ai_accept.mapTo(window, window.ai_accept.rect().center()))
    assert "Сначала запустите AI" in window.status.text()
    assert not calls and not window.ai_accept.isEnabled() and window.asset==previous


def test_object_actions_stay_disabled_without_selection(editor):
    window=editor
    buttons=(window.remove_btn,window.reclassify_btn,window.postprocess_btn,window.separate_btn)
    previous=copy.deepcopy(window.asset)
    window.object_list.setCurrentRow(-1)
    assert not any(button.isEnabled() for button in buttons)
    # General refresh used to re-enable these commands with no target.
    window.update_state()
    assert not any(button.isEnabled() for button in buttons)
    assert "Выберите объект" in window.disabled_action_hint(window.remove_btn)
    window.object_list.setCurrentRow(0)
    window.category.setCurrentIndex(window.category.findData("class-2"))
    window.update_state()
    assert all(button.isEnabled() for button in buttons)
    window.category.setCurrentIndex(window.category.findData("class-1"))
    assert not window.reclassify_btn.isEnabled()
    assert "другую" in window.disabled_action_hint(window.reclassify_btn)
    window.canvas.locked_objects.add(window.canvas.objects[0]["id"])
    window.update_state()
    assert not any(button.isEnabled() for button in buttons)
    assert window.asset==previous and not window.dirty


def test_ai_prompt_feedback_matches_readiness(editor):
    window=editor
    window.ai_model.setCurrentIndex(window.ai_model.findData("grabcut"))
    window.ai_roi.setChecked(False)
    window.canvas.ai_points=[(20,20,1)]
    window.update_state()
    assert not window.ai_run.isEnabled()
    assert "отрицательную" in window.disabled_action_hint(window.ai_run)
    window.canvas.ai_points.append((50,50,0))
    window.update_state()
    assert window.ai_run.isEnabled()
    window.canvas.ai_corner=(10,10)
    window.update_state()
    assert not window.ai_run.isEnabled()
    assert "второй угол" in window.disabled_action_hint(window.ai_run)
    window.clear_ai()


def test_canvas_explains_vertex_edit_block(editor):
    window=editor
    window.object_list.setCurrentRow(0)
    window.select_tool("MOVE")
    window.canvas.list_polygon_edit=False
    before=copy.deepcopy(window.canvas.objects)
    QTest.mouseClick(window.canvas,Qt.MouseButton.LeftButton,
                     pos=window.canvas.map_point([20,20]).toPoint())
    assert "Дважды" in window.status.text()
    assert window.canvas.objects==before
    window.select_tool("MOVE")
    window.show_overlays.setChecked(False)
    QTest.mouseClick(window.canvas,Qt.MouseButton.LeftButton,
                     pos=window.canvas.map_point([20,20]).toPoint())
    assert "Включите разметку" in window.status.text()
    assert window.canvas.objects==before


@pytest.mark.parametrize("focus", [False, True])
def test_view_zoom_buttons_and_wheel_preserve_annotations(editor, focus):
    from PySide6.QtCore import QPoint
    from PySide6.QtGui import QWheelEvent
    window=editor
    window.focus_btn.setChecked(focus)
    QTest.qWait(30)
    canvas=window.canvas
    before=copy.deepcopy(window.asset)
    objects=copy.deepcopy(canvas.objects)
    source=window.studio.get_image(before["id"])
    for button in (window.zoom_out_btn,window.zoom_in_btn,window.fit_view_btn):
        assert button.isVisible() and button.isEnabled()
        assert (button.width(),button.height())==(BUTTON_SIZE,BUTTON_SIZE)
        assert button.text()=="" and button.toolTip() and not button.icon().isNull()
    QTest.mouseClick(window.zoom_in_btn,Qt.MouseButton.LeftButton)
    assert canvas.zoom>1
    QTest.mouseClick(window.zoom_out_btn,Qt.MouseButton.LeftButton)
    assert canvas.zoom==pytest.approx(1)
    QTest.mouseClick(window.zoom_out_btn,Qt.MouseButton.LeftButton)
    assert "Минимальный масштаб" in window.status.text()
    anchor=canvas.map_point([35,25])
    event=QWheelEvent(anchor,QPointF(canvas.mapToGlobal(anchor.toPoint())),QPoint(),QPoint(0,120),
                      Qt.MouseButton.NoButton,Qt.KeyboardModifier.NoModifier,Qt.ScrollPhase.NoScrollPhase,False)
    QCoreApplication.sendEvent(canvas,event)
    assert canvas.zoom>1 and event.isAccepted()
    assert canvas.canonical_point(anchor)==pytest.approx([35,25])
    QTest.mouseClick(window.fit_view_btn,Qt.MouseButton.LeftButton)
    assert canvas.zoom==1 and canvas.pan==QPointF()
    assert canvas.objects==objects and window.asset==before and not window.dirty
    assert window.studio.get_image(before["id"])==source


def test_gui_admission_error_retains_diagnostic_and_guides_user(editor,monkeypatch):
    before=copy.deepcopy(editor.asset)
    seen=[]
    def inspect_dialog(dialog):
        seen.append((dialog.text(),dialog.detailedText()))
        return 0
    monkeypatch.setattr(QMessageBox,"exec",inspect_dialog)
    for code in ("KEYPOINT_SUPPORT_RECTANGLE","CV2D_CURRENT_DRAFT_REQUIRED","KEYPOINT_APPROVAL_REQUIRED"):
        editor.show_error(ValueError(code))
        assert code not in editor.status.text()
        assert editor.status.text()==seen[-1][0] and seen[-1][1]==code
    assert "прямоугольник" in seen[0][0]
    assert "черновая" in seen[1][0]
    assert "проверку" in seen[2][0]
    assert editor.studio.get_asset(before["id"])==before


def test_keypoint_preset_rejects_all_incompatible_objects_of_class(editor):
    from desktop.keypoint_studio import KeypointPresetDialog,legacy_support_issues
    # Real saved manual contour and box in the same category, another valid box.
    objects=copy.deepcopy(editor.asset["objects"])
    objects[0]["points"]=[[10,10],[40,11],[35,40],[10,40]]
    objects.append({"id":"third","categoryId":"class-1",
                    "points":[[45,5],[55,5],[55,15],[45,15]]})
    saved=editor.studio.save(editor.asset["id"],editor.asset["revision"],objects)
    editor.load_asset(saved["id"])
    blocked=legacy_support_issues(editor.asset["objects"])
    assert blocked=={"class-1":[1]}
    dialog=KeypointPresetDialog(editor,blocked_categories=blocked)
    try:
        assert not dialog.choices["class-1"].isEnabled()
        assert "№ 1" in dialog.choices["class-1"].toolTip()
        assert dialog.choices["class-2"].isEnabled()
        dialog.offline.setChecked(True)
        dialog.choices["class-1"].setCurrentIndex(1)
        assert not dialog.ok.isEnabled()
        dialog.choices["class-2"].setCurrentIndex(1)
        assert dialog.ok.isEnabled() and set(dialog.selection())=={"class-2"}
        assert editor.studio.get_asset(saved["id"])==saved
    finally:
        dialog.deleteLater()


def _read_mask_history(editor,monkeypatch):
    """Capture the real dialog; assert outside Qt's signal/modal dispatch.

    Unexpected errors must reach pytest, not open an unattended warning.
    The macOS CI stack showed mask_history blocked in show_error.
    An assertion inside a patched exec can trigger that same path.
    Retain the original exception even if the error is before exec.
    """
    seen=[]
    errors=[]
    def capture(dialog):
        seen.append((dialog.text().splitlines()[0],dialog.text(),
                     dialog.informativeText(),dialog.detailedText()))
        return int(QMessageBox.StandardButton.Ok)
    with monkeypatch.context() as capture_scope:
        capture_scope.setattr(QMessageBox,"exec",capture)
        capture_scope.setattr(editor,"show_error",errors.append)
        editor.mask_history_btn.click()
    if errors:
        raise errors[0]
    assert len(seen)==1,("Expected one history dialog",seen)
    return seen[0]


def test_mask_history_empty_is_not_revision_history_and_inspector_newlines(editor,monkeypatch):
    editor.object_list.setCurrentRow(0)
    editor.update_object_actions()
    assert "\n" in editor.object_context.text()
    assert r"\n" not in editor.object_context.text()
    before=copy.deepcopy(editor.asset)
    title,summary,info,details=_read_mask_history(editor,monkeypatch)
    assert title=="История обработки масок"
    assert f"Текущая ревизия: {before['revision']}" in summary
    assert "операций обработки масок: 0" in summary
    assert "сохранение ревизий" in info
    assert details==""
    assert editor.studio.get_asset(before["id"])==before


def test_aug_blocked_annotated_source_offers_nonmutating_navigation(editor,monkeypatch):
    before=copy.deepcopy(editor.asset)
    assert editor.augmentation_entry()[0]=="BLOCKED"
    seen=[]
    counts=[]
    errors=[]
    def select_source(dialog):
        buttons=[b for b in dialog.buttons() if b.text()=="Выбрать другой материал"]
        counts.append(len(buttons))
        seen.append(dialog.text())
        if len(buttons)==1:
            buttons[0].click()
        return 0
    with monkeypatch.context() as capture_scope:
        capture_scope.setattr(QMessageBox,"exec",select_source)
        capture_scope.setattr(editor,"show_error",errors.append)
        editor.open_augmentation()
    if errors:
        raise errors[0]
    assert counts==[1]
    assert seen and "вырезку" in seen[0]
    assert "Выберите исходное фото" in editor.status.text()
    assert editor.asset==before and editor.studio.get_asset(before["id"])==before


def test_mask_history_lists_verified_saved_operation(editor,monkeypatch):
    from backend.studio.geometry import coco_stats,mask_from_array
    from backend.studio.mask_postprocessing import propose
    from pycocotools import mask as cm
    import json
    before=copy.deepcopy(editor.asset)
    obj=before["objects"][0]
    w,h=before["width"],before["height"]
    mask,_=propose(cm.decode(coco_stats(obj,w,h)["rle"]),"DILATE",1)
    changed={"id":obj["id"],"categoryId":obj["categoryId"],"geometryType":"MASK",
             "maskRle":mask_from_array(mask,w,h)}
    records=editor.studio.save(before["id"],before["revision"],[changed,*before["objects"][1:]],
        mask_operation={"operation":"DILATE","parameters":{"value":1},"sourceId":obj["id"],"outputs":[changed]})
    editor.load_asset(records["id"])
    title,summary,info,details=_read_mask_history(editor,monkeypatch)
    assert title=="История обработки масок"
    assert f"Текущая ревизия: {records['revision']}" in summary
    assert "Расширение" in info
    assert f"Ревизия {before['revision']} → {records['revision']}" in info
    assert json.loads(details)==editor.studio.mask_operation_evidence(records["id"],records["revision"])
    assert editor.studio.get_asset(records["id"])==records


def test_mask_history_read_error_is_reported_without_mutation(editor,monkeypatch):
    # Exercise actual error handling and ensure the capture helper cannot
    # silently turn a failed history query into a passing GUI test.
    before=copy.deepcopy(editor.studio.get_asset(editor.asset["id"]))
    error=ValueError("history evidence read failed")
    def fail(*_):
        raise error
    monkeypatch.setattr(editor.studio,"mask_operation_evidence",fail)
    with pytest.raises(ValueError,match="history evidence read failed") as raised:
        _read_mask_history(editor,monkeypatch)
    assert raised.value is error
    warnings=[]
    def capture_warning(parent,title,message,*args,**kwargs):
        warnings.append((parent,title,message))
        return QMessageBox.StandardButton.Ok
    monkeypatch.setattr(QMessageBox,"warning",capture_warning)
    editor.mask_history_btn.click()
    assert warnings==[(editor,"Не удалось выполнить операцию",str(error))]
    assert editor.status.text()==str(error)
    assert editor.studio.get_asset(before["id"])==before


def test_disabled_action_feedback_is_window_scoped_and_lifecycle():
    """A retired editor must not filter unrelated windows or Qt events."""
    from PySide6.QtWidgets import QWidget, QPushButton, QVBoxLayout, QLabel
    from shiboken6 import isValid
    from desktop.studio_icons import DisabledActionFeedback

    app=QApplication.instance() or QApplication([])
    foreign=QWidget()
    foreign.setLayout(QVBoxLayout())
    foreign_button=QPushButton("other window",foreign)
    foreign.layout().addWidget(foreign_button)
    visits=[]

    class Probe(DisabledActionFeedback):
        def eventFilter(self,watched,event):
            if watched is foreign or watched is foreign_button:
                visits.append(event.type())
            return super().eventFilter(watched,event)

    roots=[]
    try:
        # Keep several closed editors alive, just as long full-suite runs
        # and application-owned hidden windows can do.
        for index in range(4):
            root=QWidget()
            root.setLayout(QVBoxLayout())
            container=QWidget(root)
            container.setLayout(QVBoxLayout())
            button=QPushButton("Blocked",container)
            button.setEnabled(False)
            container.layout().addWidget(button)
            root.layout().addWidget(container)
            status=QLabel("Ready",root)
            root.layout().addWidget(status)
            feedback=Probe(root,lambda b,expected=button:"Blocked reason" if b is expected else None,status)
            roots.append((root,feedback))
            root.resize(360,160);root.show();app.processEvents()
            if index<3:
                root.close()
                continue
            calls=[]
            button.clicked.connect(lambda:calls.append(True))
            # Root and actual child-container delivery must both preserve
            # synchronous guidance and never enable or invoke the action.
            for target in (root,container):
                status.setText("Ready")
                QTest.mouseClick(target,Qt.MouseButton.LeftButton,
                    pos=button.mapTo(target,button.rect().center()))
                assert status.text()=="Blocked reason"
                assert not calls and not button.isEnabled()
            QCoreApplication.sendPostedEvents(None,QEvent.Type.DeferredDelete)
            app.processEvents()
        foreign.show();app.processEvents()
        visits.clear()
        QCoreApplication.sendEvent(foreign,QEvent(QEvent.Type.User))
        QTest.mouseClick(foreign_button,Qt.MouseButton.LeftButton)
        assert not visits,"A window-owned feedback handler received foreign events"
        assert roots[-1][0].isVisible()
    finally:
        for root,feedback in roots:
            if isValid(root):
                root.close();root.deleteLater()
        foreign.close();foreign.deleteLater()
        QCoreApplication.sendPostedEvents(None,QEvent.Type.DeferredDelete)
        app.processEvents()
    assert all(not isValid(feedback) for _,feedback in roots)
