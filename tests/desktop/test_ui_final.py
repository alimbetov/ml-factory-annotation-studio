import pytest
from PySide6.QtWidgets import QApplication,QMessageBox
from backend.studio.service import DesktopStudio
from backend.studio.mock_catalog import MockCatalog,MockSession,workspace_for
from desktop.client_shell import ClientWindow,run_mock_workspaces,RETURN_TO_LOGIN
from desktop.connection_profile import ConnectionProfile

# Measure the stress input on the actual widget after each font change.
# QFont.setStretch is only a request to the font engine; the Windows runner
# realized 104/156 px when the requested stretch should have yielded 260 px.
# Absolute tracking preserves native glyphs and line height, and does not
# depend on whether the installed font offers arbitrary horizontal stretch.
_LONG_WORD_PROFILE=(
    ("discard_derivative_btn","Убрать фото из списка",208),
    ("family_editor_btn","На отправку · группа",262),
    ("editor_task_btn","Задачи · Task Evidence",261),
    ("iste_btn","ISTE · контур / AI Preview",226),
    ("iste_protect_btn","ISTE · Protect",201),
)


def _native_advance(control,samples):
    metrics=control.fontMetrics()
    return max(metrics.horizontalAdvance(sample) for sample in samples)


def _calibrate_native_advance(control,samples,minimum):
    from PySide6.QtGui import QFont
    samples=tuple(samples)
    measured=_native_advance(control,samples)
    if measured>=minimum:
        return
    font=control.font()
    spacing=0.0
    # Calibrate from the actual advance, not a platform-specific stretch
    # estimate. Bounded, with a hard admission predicate (no reduced target).
    for _ in range(8):
        metrics=control.fontMetrics()
        sample=max(samples,key=metrics.horizontalAdvance)
        measured=metrics.horizontalAdvance(sample)
        if measured>=minimum:
            return
        spacing+=max(1.0,(minimum+3-measured)/max(1,len(sample)))
        font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing,spacing)
        control.setFont(font)
    measured=_native_advance(control,samples)
    assert measured>=minimum, (control.objectName(),samples,minimum,measured,spacing)


def _assert_long_word_profile(window):
    for name,caption,target in _LONG_WORD_PROFILE:
        control=getattr(window,name)
        measured=_native_advance(control,caption.split())
        assert measured>=target, (name,target,measured)


@pytest.fixture
def ui(tmp_path,monkeypatch,request):
    from PySide6.QtCore import QSettings
    from desktop import app as editor_module
    if getattr(request,"param",None)=="wide-native-text":
        # Reproduce the Windows runner's measured 338 px caption using
        # real Qt glyph metrics. On a runner already that wide, do not
        # double the native width again.
        from math import ceil
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QPushButton
        original=editor_module.StudioWindow._compact_material_controls
        targets={}
        def wide_font(window):
            if hasattr(window,"iste_btn"):
                baseline=window.iste_btn.fontMetrics().horizontalAdvance("ISTE · контур / AI Preview")
                if baseline<330 and not targets:
                    factor=338/max(baseline,1)
                    for control in window.left_panel.findChildren(QPushButton,options=Qt.FindChildOption.FindDirectChildrenOnly):
                        caption=window._compact_action_caption(control)
                        if caption:
                            targets[control]=(caption,ceil(control.fontMetrics().horizontalAdvance(caption)*factor))
                    targets[window.iste_btn]=("ISTE · контур / AI Preview",338)
                for control,(caption,target) in targets.items():
                    _calibrate_native_advance(control,(caption,),target)
            original(window)
        monkeypatch.setattr(editor_module.StudioWindow,"_compact_material_controls",wide_font)
    if getattr(request,"param",None)=="wide-native-long-words":
        # Match the macOS failure's independent long-token widths, not just
        # the total width of a different button's caption.
        original=editor_module.StudioWindow._compact_material_controls
        def wide_words(window):
            for name,caption,target in _LONG_WORD_PROFILE:
                control=getattr(window,name,None)
                if control is not None:
                    _calibrate_native_advance(control,caption.split(),target)
            original(window)
        monkeypatch.setattr(editor_module.StudioWindow,"_compact_material_controls",wide_words)
    if getattr(request,"param",None)=="wide-native-hints":
        # Reproduce a native style's overlarge minimum width without
        # substituting any action, content, widget signal or layout.
        from PySide6.QtWidgets import QPushButton
        from desktop import client_shell

        class WideHintButton(QPushButton):
            def sizeHint(self):
                hint=super().sizeHint()
                if self.objectName()=="iste_region_candidate":
                    hint.setWidth(max(hint.width(),348))
                return hint

            def minimumSizeHint(self):
                return self.sizeHint()

        monkeypatch.setattr(client_shell,"QPushButton",WideHintButton)
    monkeypatch.setattr(editor_module,"QSettings",
        lambda *_:QSettings(str(tmp_path/"editor.ini"),QSettings.Format.IniFormat))
    app=QApplication.instance() or QApplication([])
    authority=MockCatalog(tmp_path);session=MockSession("annotator-a","plants")
    with DesktopStudio(workspace_for(tmp_path,session)) as studio:
        w=ClientWindow(studio,session,authority)
        try:yield w
        finally:
            from PySide6.QtCore import QCoreApplication,QEvent
            w.dirty=False;w.canvas.cancel_pending()
            assert w.close()
            w.deleteLater()
            QCoreApplication.sendPostedEvents(None,QEvent.Type.DeferredDelete)
            app.processEvents()

@pytest.mark.parametrize("state,enabled",[
 ("STAGED",{"preview_staged","send_staged","cancel_staged"}),
 ("COMMIT_UNKNOWN",{"preview_staged","send_staged"}),
 ("ACCEPTED",{"preview_staged"}),("CANCELLED",{"preview_staged","reopen_staged"})])
def test_outbox_state_controls(ui,monkeypatch,state,enabled):
    assert not any(b.isEnabled() for b in ui.outbox_actions.values())
    job=dict(id="op",asset_id="asset",revision=1,state=state,size_bytes=10,error_code=None,
             updated_at="2026-12-14",manifest_sha="m",archive_sha="a")
    monkeypatch.setattr(ui.outbox,"jobs",lambda:[job])
    ui.refresh_outbox();ui.outbox_items.setCurrentRow(0)
    assert {k for k,b in ui.outbox_actions.items() if b.isEnabled()}==enabled
    assert "Operation: op" in ui.outbox_detail.toPlainText()
    for name,button in ui.outbox_actions.items():
        if name in enabled:
            assert not button.property("exchangeBlockReason")
        else:
            assert button.toolTip()==ui.disabled_action_hint(button)
            assert button.property("exchangeBlockReason")
    ui.outbox_items.clear()
    assert not any(b.isEnabled() for b in ui.outbox_actions.values())
    for button in ui.outbox_actions.values():
        assert "Выберите пакет" in ui.disabled_action_hint(button)

def test_history_no_selection_disables_rework(ui):
    ui.refresh_receipts()
    assert ui.history_fresh and not ui.rework_action.isEnabled()
    assert "Выберите запись" in ui.disabled_action_hint(ui.rework_action)
    ui.history_fresh=False
    ui.update_history_actions()
    assert "Обновите статусы" in ui.disabled_action_hint(ui.rework_action)
    assert not ui.rework_action.isEnabled()

def test_cancel_logout_leaves_workspace(ui,monkeypatch):
    ui.dirty=True
    monkeypatch.setattr(QMessageBox,"question",lambda *args:QMessageBox.StandardButton.Cancel)
    ui.request_logout()
    assert not ui.logout_requested and ui.dirty

def test_explicit_logout_returns_to_login(tmp_path):
    app=QApplication.instance() or QApplication([])
    authority=MockCatalog(tmp_path);session=MockSession("annotator-a","plants");windows=[]
    def factory(*args):
        w=ClientWindow(*args);windows.append(w);return w
    class Events:
        def exec(self):
            windows[-1].request_logout()
            return 0
    assert run_mock_workspaces(Events(),tmp_path,session,authority,ConnectionProfile(),window_factory=factory)==RETURN_TO_LOGIN
    with DesktopStudio(workspace_for(tmp_path,session)):pass


def test_unfinished_geometry_cannot_be_saved(ui,monkeypatch):
    ui.canvas.pending=[[1,1],[2,2]]
    def choose(*args):
        assert not (args[3] & QMessageBox.StandardButton.Save)
        return QMessageBox.StandardButton.Cancel
    monkeypatch.setattr(QMessageBox,"question",choose)
    assert not ui.resolve_workspace_edits()
    assert ui.canvas.pending==[[1,1],[2,2]]

def test_save_failure_prevents_project_transition(ui,monkeypatch):
    ui.dirty=True
    monkeypatch.setattr(QMessageBox,"question",lambda *args:QMessageBox.StandardButton.Save)
    monkeypatch.setattr(ui,"save",lambda:None)
    assert not ui.resolve_workspace_edits()
    assert ui.dirty and ui.next_session is None

def test_save_success_allows_transition(ui,monkeypatch):
    ui.dirty=True
    monkeypatch.setattr(QMessageBox,"question",lambda *args:QMessageBox.StandardButton.Save)
    def save():ui.dirty=False
    monkeypatch.setattr(ui,"save",save)
    assert ui.resolve_workspace_edits() and not ui.dirty


def _assert_reviewer_compact_layout(tmp_path,theme,*,wide_actions=False,size=(1280,800)):
    from desktop.client_shell import ReviewDialog
    from desktop.studio_theme import studio_style
    from PySide6.QtWidgets import QPushButton
    from PySide6.QtTest import QTest
    app=QApplication.instance() or QApplication([])
    authority=MockCatalog(tmp_path)
    reviewer=ReviewDialog(authority)
    try:
        reviewer.setStyleSheet(studio_style(theme))
        actions=reviewer.findChildren(QPushButton)
        assert {b.text() for b in actions} >= {
            "Принять к проверке","Проверка Keypoints…","Обновить очередь",
            "Dataset Manager · MOCK","Управление проектом","Утвердить MOCK","Вернуть на доработку"}
        if wide_actions:
            # Deterministic larger native button minima: five in one row
            # cannot fit 1280 pixels even on a different font/platform.
            for button in actions:
                button.setMinimumWidth(260)
        reviewer.resize(*size);reviewer.show();app.processEvents();QTest.qWait(30)
        assert (reviewer.width(),reviewer.height())==size
        for control in (reviewer.identity,reviewer.queue,reviewer.detail,reviewer.image,
                        reviewer.review_objects,reviewer.review_overlay,reviewer.comment,*actions):
            assert control.isVisibleTo(reviewer)
            assert reviewer.rect().contains(control.mapTo(reviewer,control.rect().topLeft()))
            assert reviewer.rect().contains(control.mapTo(reviewer,control.rect().bottomRight()))
        assert reviewer.image.height()>=320
        assert not any(b.isEnabled() for b in (*reviewer.buttons,reviewer.claim_button))
        assert all(b.isEnabled() for b in actions if b not in (*reviewer.buttons,reviewer.claim_button))
    finally:reviewer.close()


@pytest.mark.parametrize("theme",["dark","light"])
@pytest.mark.parametrize("size",[(1280,800),(1366,768)])
def test_reviewer_compact_layout(tmp_path,theme,size):
    _assert_reviewer_compact_layout(tmp_path,theme,size=size)


@pytest.mark.parametrize("theme",["dark","light"])
@pytest.mark.parametrize("size",[(1280,800),(1366,768)])
def test_reviewer_compact_layout_wide_actions(tmp_path,theme,size):
    _assert_reviewer_compact_layout(tmp_path,theme,wide_actions=True,size=size)


def test_empty_incoming_actions_explain_refusal(ui,monkeypatch):
    ui.catalog.clearSelection()
    ui.catalog.setCurrentRow(-1)
    monkeypatch.setattr(ui,"selected_source",lambda:None)
    def unexpected(*args,**kwargs):
        pytest.fail("Empty selection must not start a task or change a lease")
    monkeypatch.setattr(ui.task_repository,"change_lease",unexpected)
    monkeypatch.setattr(ui,"start_job",unexpected)
    for action in ("claim","renew","release"):
        ui.change_lease(action)
        assert "Выберите задание" in ui.lease_label.text()
    ui.import_fixture()
    assert "Выберите один или несколько" in ui.lease_label.text()



def test_shell_worker_startup_failure_restores_navigation(ui, monkeypatch):
    from desktop import app as editor_module

    errors = []
    monkeypatch.setattr(ui, "show_error", lambda error: errors.append(str(error)))

    def fail(*args, **kwargs):
        raise RuntimeError("injected startup failure")

    monkeypatch.setattr(editor_module.StudioJob, "start", fail)
    ui.start_job("startup failure", lambda control: None, lambda result: None)
    assert ui._job is None and ui._job_done is None
    assert ui.navigation.isEnabled() and ui.project_selector.isEnabled()
    assert ui.splitter.isEnabled() and ui.acceptDrops()
    assert errors == ["injected startup failure"]
    assert not any(button.isEnabled() for button in ui.outbox_actions.values())
    assert not ui.outgoing_stage.isEnabled()

def _assert_scroll_controls_reachable(window,scroll):
    """Every visible input/action fits the actual viewport, after vertical scrolling."""
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QWidget,QPushButton,QCheckBox,QComboBox,QLineEdit,QAbstractSpinBox
    content=scroll.widget()
    viewport=scroll.viewport()
    assert scroll.horizontalScrollBar().maximum()==0, (content.width(),viewport.width())
    position=scroll.verticalScrollBar().value()
    try:
        for control in content.findChildren(QWidget,options=Qt.FindChildOption.FindDirectChildrenOnly):
            if not control.isVisible() or not isinstance(control,(QPushButton,QCheckBox,QComboBox,QLineEdit,QAbstractSpinBox)):
                continue
            y=control.mapTo(content,control.rect().topLeft()).y()
            scroll.verticalScrollBar().setValue(y)
            QApplication.processEvents()
            assert viewport.rect().contains(control.mapTo(viewport,control.rect().topLeft())), (control.accessibleName(),control.geometry(),viewport.size())
            assert viewport.rect().contains(control.mapTo(viewport,control.rect().bottomRight())), (control.accessibleName(),control.geometry(),viewport.size())
            if isinstance(control,(QPushButton,QCheckBox)) and control.text():
                caption=window._compact_action_caption(control)
                assert "".join(control.text().split())=="".join(caption.split())
                assert control.accessibleName()
                lines=control.text().splitlines()
                assert control.width()>=max(control.fontMetrics().horizontalAdvance(line) for line in lines)+10
                assert control.height()>=control.fontMetrics().lineSpacing()*len(lines)+10
    finally:
        scroll.verticalScrollBar().setValue(position)


@pytest.mark.parametrize("wide",[False,True])
def test_inspector_tabs_full_reachability(ui,wide):
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QScrollArea
    ui.open_page(ui.editor_page)
    ui.resize(1280,800);ui.show();ui.inspector_btn.setChecked(True)
    QTest.qWait(30)
    original=ui.studio.get_asset(ui.asset["id"])
    if wide:
        for control,word in ((ui.augment_btn,"Augmentation"),(ui.sc_contrast,"Адаптивный")):
            _calibrate_native_advance(control,(word,),260)
            assert control.fontMetrics().horizontalAdvance(word)>=260
    for theme in ("dark","light"):
        ui.theme_choice.setCurrentIndex(ui.theme_choice.findData(theme))
        ui.apply_theme(persist=False)
        if wide:
            assert ui.augment_btn.fontMetrics().horizontalAdvance("Augmentation")>=260
            assert ui.sc_contrast.fontMetrics().horizontalAdvance("Адаптивный")>=260
        for dim in ((1280,800),(1440,900)):
            ui.resize(*dim)
            for index in range(ui.inspector_tabs.count()):
                ui.inspector_tabs.setCurrentIndex(index)
                QTest.qWait(30)
                assert ui.size().toTuple()==dim
                scroll=ui.inspector_tabs.currentWidget()
                assert isinstance(scroll,QScrollArea)
                _assert_scroll_controls_reachable(ui,scroll)
    assert ui.studio.get_asset(ui.asset["id"])==original and not ui.dirty


def _canvas_layout_evidence(ui):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QWidget
    return dict(canvas=ui.canvas.size().toTuple(),editor=ui.editor_page.size().toTuple(),
                splitter=ui.splitter.sizes(),materials=ui.left_panel.size().toTuple(),
                materialsMin=ui.left_panel.minimumSizeHint().toTuple(),
                children=[(w.objectName() or type(w).__name__,w.size().toTuple(),w.minimumSizeHint().toTuple(),w.minimumSize().toTuple())
                          for w in ui.left_panel.findChildren(QWidget,options=Qt.FindChildOption.FindDirectChildrenOnly)])


def test_professional_workspace_canvas_and_retained_actions(ui):
    _assert_professional_workspace(ui)


def test_editor_metadata_and_focus_controls_fit_native_1280(ui):
    from PySide6.QtCore import Qt

    ui.open_page(ui.editor_page)
    ui.resize(1280,800)
    ui.show()
    QApplication.processEvents()
    assert "Требуется классификация материала" in ui.image_meta.text()
    assert ui.image_meta.fontMetrics().horizontalAdvance(ui.image_meta.text()) > ui.image_meta.contentsRect().width()
    assert ui.image_meta.height() >= 2*ui.image_meta.fontMetrics().lineSpacing()
    assert ui.image_meta.text() in ui.image_meta.toolTip()
    # State messages must not move the image under the user's pointer.
    view=ui.canvas.image_rect()
    header_height=ui.image_meta.height()
    for dirty in (True,False):
        ui.dirty=dirty
        ui.update_state()
        QApplication.processEvents()
        assert ui.image_meta.height()==header_height
        assert ui.canvas.image_rect()==view
        assert ui.image_meta.accessibleDescription()==ui.image_meta.text()
    for theme in ("dark","light"):
        ui.theme_choice.setCurrentIndex(ui.theme_choice.findData(theme))
        ui.focus_btn.setChecked(True)
        QApplication.processEvents()
        ratio=ui.canvas.width()*ui.canvas.height()/(ui.editor_page.width()*ui.editor_page.height())
        assert ratio>=.90, (theme,ratio,_canvas_layout_evidence(ui))
        for control in (ui.focus_btn,ui.ai_run,ui.ai_accept,ui.finish,ui.save_btn,
                        ui.coco_preview_btn,ui.zoom_out_btn,ui.zoom_in_btn,ui.fit_view_btn,ui.status):
            assert ui.editor_common_bar.rect().contains(control.mapTo(ui.editor_common_bar,control.rect().topLeft()))
            assert ui.editor_common_bar.rect().contains(control.mapTo(ui.editor_common_bar,control.rect().bottomRight()))
        if ui.tool_rail_scroll is not None:
            assert ui.tool_rail_scroll.width()==36
            assert ui.tool_rail_scroll.verticalScrollBarPolicy()==Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        ui.focus_btn.setChecked(False)
        QApplication.processEvents()
        assert ui.image_meta.height() >= 2*ui.image_meta.fontMetrics().lineSpacing()
        assert ui.image_meta.text() in ui.image_meta.toolTip()
        if ui.tool_rail_scroll is not None:
            assert ui.tool_rail_scroll.verticalScrollBarPolicy()==Qt.ScrollBarPolicy.ScrollBarAlwaysOn


def test_focus_status_with_wide_native_selectors(ui):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    ui.open_page(ui.editor_page)
    ui.resize(1280,800);ui.show();QApplication.processEvents()
    for combo in (ui.category,ui.ai_model,ui.overlay):
        combo.setStyleSheet("font-size: 22px;")
    for theme in ("dark","light"):
        ui.theme_choice.setCurrentIndex(ui.theme_choice.findData(theme))
        QTest.mouseClick(ui.focus_btn,Qt.MouseButton.LeftButton)
        QApplication.processEvents()
        assert ui.focus_btn.isChecked()
        assert ui.size().toTuple()==(1280,800)
        assert ui.status.width()>=96
        assert ui.editor_common_bar.rect().contains(ui.status.mapTo(ui.editor_common_bar,ui.status.rect().bottomRight()))
        for combo in (ui.category,ui.ai_model,ui.overlay):
            assert combo.width()>=80
        assert ui.canvas.width()*ui.canvas.height()/(ui.editor_page.width()*ui.editor_page.height())>=.90
        QTest.mouseClick(ui.focus_btn,Qt.MouseButton.LeftButton)
        QApplication.processEvents()
        assert not ui.focus_btn.isChecked()


@pytest.mark.parametrize("ui",["wide-native-hints"],indirect=True)
def test_professional_workspace_wide_native_hints(ui):
    _assert_professional_workspace(ui)


@pytest.mark.parametrize("ui",["wide-native-text"],indirect=True)
def test_professional_workspace_wide_native_text(ui):
    _assert_professional_workspace(ui)


@pytest.mark.parametrize("ui",["wide-native-long-words"],indirect=True)
def test_professional_workspace_long_native_words(ui):
    _assert_long_word_profile(ui)
    _assert_professional_workspace(ui,wide_native_long_words=True)


def _assert_material_action_layout(ui):
    for control,caption in (
        (ui.discard_derivative_btn,"Убрать фото из списка"),
        (ui.family_editor_btn,"На отправку · группа"),
        (ui.editor_task_btn,"Задачи · Task Evidence"),
        (ui.iste_btn,"ISTE · контур / AI Preview"),
        (ui.iste_protect_btn,"ISTE · Protect"),
    ):
        assert control.isVisible()
        assert ui._compact_action_caption(control)==caption
        assert "".join(control.text().split())=="".join(caption.split())
        assert control.accessibleName()==("Убрать выбранное фото из рабочего списка" if control is ui.discard_derivative_btn else caption)
        lines=control.text().splitlines()
        assert control.width()>=max(control.fontMetrics().horizontalAdvance(line) for line in lines)+10
        assert control.height()>=control.fontMetrics().lineSpacing()*len(lines)+10
        assert ui.left_panel.rect().contains(control.geometry())


def _assert_professional_workspace(ui,*,wide_native_long_words=False):
    from PySide6.QtTest import QTest

    ui.open_page(ui.editor_page)
    ui.resize(1280,800)
    ui.show()
    QApplication.processEvents()
    original=ui.studio.get_asset(ui.asset["id"])
    assert ui.materials_btn.isChecked() and not ui.inspector_btn.isChecked()
    # Both inspector and material actions remain user-accessible in normal mode.
    ui.inspector_btn.click()
    assert ui.right_panel.isVisible()
    ui.focus_btn.click()
    assert not ui.right_panel.isVisible()
    assert ui.editor_actions_layout.parent() is ui.editor_common_layout
    assert ui.editor_view_layout.parent() is ui.editor_common_layout
    ui.focus_btn.click()
    assert ui.right_panel.isVisible()
    assert ui.editor_actions_layout.parent() is ui.editor_toolbar_layout
    assert ui.editor_view_layout.parent() is ui.editor_toolbar_layout
    assert ui.editor_status_layout.parent() is ui.editor_image_header_layout
    ui.inspector_btn.click()
    # Repeated theme/focus/resize transitions must not strand layouts or
    # hide the common save/COCO/zoom controls. Same thresholds as the CI gate.
    for width,height in ((1280,800),(1440,900),(1920,1080),(2560,1440)):
        ui.resize(width,height)
        for theme in ("dark","light"):
            ui.theme_choice.setCurrentIndex(ui.theme_choice.findData(theme))
            for focus in (False,True):
                ui.focus_btn.setChecked(focus)
                QTest.qWait(30)
                assert (ui.width(),ui.height())==(width,height)
                ratio=ui.canvas.width()*ui.canvas.height()/(ui.editor_page.width()*ui.editor_page.height())
                assert ratio >= (.90 if focus else .60), (width,height,theme,focus,ratio,_canvas_layout_evidence(ui))
                for control in (ui.category,ui.ai_model,ui.focus_btn,ui.save_btn,
                                ui.finish,ui.ai_accept,ui.ai_run,ui.coco_preview_btn,
                                ui.overlay,ui.mask_strength,ui.status):
                    assert control.isVisible()
                    assert ui.rect().contains(control.mapTo(ui,control.rect().topLeft()))
                    assert ui.rect().contains(control.mapTo(ui,control.rect().bottomRight()))
                assert ui.mask_strength.width()>=56
                if not focus:
                    if wide_native_long_words:
                        _assert_long_word_profile(ui)
                    _assert_material_action_layout(ui)
    ui.focus_btn.setChecked(False)
    QTest.qWait(30)
    assert ui.materials_btn.isChecked() and not ui.inspector_btn.isChecked()
    assert ui.coco_preview_btn.isVisible() and ui.keypoints_toggle.isVisible()
    assert ui.editor_toolbar.isVisible()
    assert ui.studio.get_asset(ui.asset["id"])==original
    assert not ui.dirty


def test_default_workspace_splitter_uses_visible_editor_width(ui):
    _assert_default_workspace_splitter(ui,wide_native_hints=False)


@pytest.mark.parametrize("ui",["wide-native-hints"],indirect=True)
def test_default_workspace_splitter_with_wide_native_hints(ui):
    _assert_default_workspace_splitter(ui,wide_native_hints=True)


@pytest.mark.parametrize("ui",["wide-native-text"],indirect=True)
def test_default_workspace_splitter_with_wide_native_text(ui):
    _assert_default_workspace_splitter(ui,wide_native_hints=False,wide_native_text=True)


@pytest.mark.parametrize("ui",["wide-native-long-words"],indirect=True)
def test_default_workspace_splitter_long_native_words(ui):
    assert max(ui.family_editor_btn.fontMetrics().horizontalAdvance(word) for word in ("На","отправку","группа"))>=260
    assert max(ui.editor_task_btn.fontMetrics().horizontalAdvance(word) for word in ("Задачи","Task","Evidence"))>=260
    _assert_long_word_profile(ui)
    _assert_default_workspace_splitter(ui,wide_native_hints=False,wide_native_long_words=True)


def _assert_default_workspace_splitter(ui,*,wide_native_hints,wide_native_text=False,wide_native_long_words=False):
    """Early platform-dependent splitter geometry must not become the default."""
    from PySide6.QtTest import QTest

    ui.open_page(ui.editor_page)
    ui.resize(1280,800)
    # QSplitter may have allocated a wide material pane before the editor is
    # polished/reparented. No user-adjusted settings exist in this fixture.
    ui.splitter.setSizes([360,980,240])
    ui.show()
    QTest.qWait(30)
    assert ui.materials_btn.isChecked() and not ui.inspector_btn.isChecked()
    width=ui.left_panel.width()
    assert width <= max(160,ui.left_panel.minimumSizeHint().width()) + 1, _canvas_layout_evidence(ui)
    ratio=ui.canvas.width()*ui.canvas.height()/(ui.editor_page.width()*ui.editor_page.height())
    assert ratio >= .60, _canvas_layout_evidence(ui)
    if wide_native_hints:
        assert ui.iste_btn.minimumSizeHint().width()>=348
    if wide_native_text:
        assert ui.iste_btn.fontMetrics().horizontalAdvance(ui._compact_action_caption(ui.iste_btn))>=300
    # Verify the actual controls, not merely the ratio or a capped panel.
    if wide_native_long_words:
        _assert_long_word_profile(ui)
    _assert_material_action_layout(ui)
    ui.inspector_btn.click()
    ui.focus_btn.click()
    ui.focus_btn.click()
    ui.inspector_btn.click()
    QTest.qWait(30)
    assert ui.left_panel.width()==width
    assert ui.canvas.width()*ui.canvas.height()/(ui.editor_page.width()*ui.editor_page.height()) >= .60, _canvas_layout_evidence(ui)
    # Do not reapply the default on later page/focus changes after an
    # intentional user adjustment with both panels visible.
    ui.inspector_btn.click()
    QTest.qWait(30)
    ui.splitter.setSizes([275,600,240])
    QTest.qWait(30)
    ui._remember_workspace_splitter()
    adjusted=ui.splitter.sizes()
    assert adjusted[0]>width
    setting="editor/workspace_splitter_sizes"
    ui._ui_settings.sync()
    assert list(map(int,ui._ui_settings.value(setting)))==adjusted
    assert not ui._workspace_default_sizes_pending
    # Native QSplitter can redistribute one logical pixel when shown again.
    # The stored user choice must stay exact; the realized widths must not
    # reset or drift, even over repeated round trips (compare to one baseline).
    for _ in range(3):
        ui.open_page(ui.incoming)
        assert ui.pages.currentWidget() is ui.incoming
        ui.open_page(ui.editor_page)
        QTest.qWait(30)
        assert ui.pages.currentWidget() is ui.editor_page
        assert ui.left_panel.isVisible() and ui.right_panel.isVisible()
        actual=ui.splitter.sizes()
        assert actual[0]>width
        assert all(abs(a-b)<=1 for a,b in zip(actual[::2],adjusted[::2])), (adjusted,actual,_canvas_layout_evidence(ui))
        assert list(map(int,ui._ui_settings.value(setting)))==adjusted
        assert not ui._workspace_default_sizes_pending
        if wide_native_long_words:
            _assert_long_word_profile(ui)
            _assert_material_action_layout(ui)


def test_keypoints_empty_material_guides_to_existing_box_tool(ui,tmp_path,monkeypatch):
    from PIL import Image
    path=tmp_path/"keypoint-empty.png"
    Image.new("RGB",(100,80),(80,100,120)).save(path)
    before=ui.studio.import_file(path)
    from backend.studio.project_taxonomy import TaxonomyAuthority
    descriptor,data=TaxonomyAuthority(ui.authority).current(ui.session)
    ui.taxonomy_cache.store(descriptor,data)
    ui.studio.bind_project_taxonomy(ui.taxonomy_cache,descriptor,before["id"],["PL-LEAF"])
    before=ui.studio.get_asset(before["id"])
    ui.refresh_assets(before["id"])
    ui.open_page(ui.editor_page)
    ui.load_asset(before["id"])
    assert ui.asset["revision"]==0 and not ui.canvas.objects
    seen=[]
    def select_box(dialog):
        action=[b for b in dialog.buttons() if b.text()=="Нарисовать прямоугольник"]
        assert len(action)==1
        seen.append(dialog.text())
        action[0].click()
        return 0
    monkeypatch.setattr(QMessageBox,"exec",select_box)
    ui.keypoints_toggle.click()
    assert seen and ui.keypoint_panel is None
    assert ui.tool.currentData()=="BOX", ui.status.text()
    assert "сохраните черновик" in ui.status.text()
    assert ui.studio.get_asset(before["id"])==before


def test_keypoints_incompatible_saved_contour_guides_before_registration(ui,tmp_path,monkeypatch):
    from PIL import Image
    from desktop.keypoint_studio import KeypointPresetDialog
    from backend.studio.project_taxonomy import TaxonomyAuthority
    from backend.studio.cv2d_keypoint_bootstrap import managed_root
    from backend.studio.db import transaction
    path=tmp_path/"keypoint-contour.png"
    Image.new("RGB",(100,80),(80,100,120)).save(path)
    asset=ui.studio.import_file(path)
    descriptor,data=TaxonomyAuthority(ui.authority).current(ui.session)
    ui.taxonomy_cache.store(descriptor,data)
    ui.studio.bind_project_taxonomy(ui.taxonomy_cache,descriptor,asset["id"],["PL-LEAF"])
    saved=ui.studio.save(asset["id"],0,[{"id":"contour","categoryId":"PL-DAMAGE",
        "points":[[5,5],[45,7],[40,33],[5,30]]}])
    ui.refresh_assets(saved["id"]);ui.open_page(ui.editor_page);ui.load_asset(saved["id"])
    with transaction(ui.studio.db_path) as db:
        before=tuple(db.iterdump())
    destination=managed_root(ui.authority,ui.session,saved["id"])
    seen=[]
    def inspect_dialog(dialog):
        combo=dialog.choices["PL-DAMAGE"]
        assert not combo.isEnabled() and "№ 1" in combo.toolTip()
        dialog.offline.setChecked(True);dialog.registration.setChecked(True)
        assert not dialog.ok.isEnabled()
        seen.append(True)
        return 0
    monkeypatch.setattr(KeypointPresetDialog,"exec",inspect_dialog)
    ui.keypoints_toggle.click()
    assert seen and ui.keypoint_panel is None and not destination.exists()
    with transaction(ui.studio.db_path) as db:
        assert tuple(db.iterdump())==before


def test_shell_disabled_feedback_after_editor_reparent(ui):
    """Late shell controls and their delivery parents retain guidance."""
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    ui.show()
    ui.open_page(ui.outbox_page)
    ui.outbox_items.clear()
    ui.update_outbox_actions()
    button=ui.outbox_actions["send_staged"]
    assert not button.isEnabled()
    calls=[]
    button.clicked.connect(lambda:calls.append(True))
    for theme in ("light","dark"):
        ui.theme_choice.setCurrentIndex(ui.theme_choice.findData(theme))
        QApplication.processEvents()
        assert button.isVisible()
        parent=button.parentWidget()
        ui.status.setText("Ready")
        QTest.mouseClick(parent,Qt.MouseButton.LeftButton,
                         pos=button.mapTo(parent,button.rect().center()))
        assert ui.status.text()==button.property("exchangeBlockReason")
        assert not calls and not button.isEnabled()
