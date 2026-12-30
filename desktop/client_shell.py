"""Opt-in native client shell R1A. MOCK only; no HTTP or authentication claims."""
from __future__ import annotations

import copy
import json
import io
import zipfile
import os
import time
from pathlib import Path
import sys

from PySide6.QtWidgets import (
    QApplication, QDialog, QLabel, QListWidget, QMessageBox, QPushButton, QCheckBox,
    QHBoxLayout, QVBoxLayout, QWidget, QStackedWidget, QComboBox, QLineEdit, QListWidgetItem, QAbstractItemView, QFileDialog, QSpinBox, QTreeWidget, QTreeWidgetItem, QTabWidget, QPlainTextEdit, QScrollArea, QInputDialog, QFormLayout,
)

from PySide6.QtCore import Qt, QSize, QSignalBlocker, QStandardPaths
from PySide6.QtGui import QPixmap, QIcon, QImage, QColor
from backend.studio.db import ARCHIVE_SCHEMA_FAMILIES, workspace_schema_family, PROJECT_ID, transaction
from desktop.studio_icons import icon_button
from backend.studio.mock_catalog import (MockSession, MockCatalog, open_mock_catalog, MEMBERS, PROJECTS, projects_for,
    workspace_for)
from backend.studio.mock_intake import MockIntake
from backend.studio.mock_qc import inspect_revision
from backend.studio.curation import measure, suggest_frames
from backend.studio import typed_attributes
from backend.studio.semantic_export import export_semantic_revision
from backend.studio.mock_outbox import MockOutbox
from backend.studio.source_local import register as register_local_image
from backend.studio.source_local_video import register as register_local_video
from backend.studio.mock_review import MockReview, REVIEWERS
from backend.studio import review_workflow
from backend.studio.project_taxonomy import (TaxonomyCache, TaxonomyAuthority, TAXONOMY_ADMINS, descriptor_from_bytes, category_diff,
    preview_legacy_categories, MAX_BYTES as TAXONOMY_MAX_BYTES)
from backend.studio.service import DesktopStudio
from desktop.app import StudioWindow, Canvas
from desktop.smart_contour_ui import editor_context
from desktop.taxonomy_picker import category_label, category_status, visible_categories
from desktop.connection_profile import ConnectionProfile, load_profile
from desktop.connection_dialog import ConnectionDialog
from desktop.task_repository import MockTaskRepository
from desktop.exchange_repositories import MockTaxonomyRepository, MockProjectRepository
from desktop.dataset_manager import DatasetManagerDialog
from desktop.workspace_history import mock_history
from desktop.history_paging import history_page,status_counts
from backend.studio.mock_submission import geometry_local


def mock_receipts(studio):
    """Read existing committed legacy Mock receipts, not server review records."""
    with transaction(studio.db_path) as db:
        digest_column=("archive_sha" if db.execute("PRAGMA user_version").fetchone()[0] in ARCHIVE_SCHEMA_FAMILIES else "NULL")
        return [dict(json.loads(row["receipt"]),archiveDigestStatus=(
                    "SHA-256 RECORDED / NOT RECHECKED" if row["archive_sha"] is not None
                    else "HISTORICAL SHA-256 UNVERIFIED")) for row in db.execute(
            f"SELECT receipt,{digest_column} AS archive_sha FROM mock_submissions WHERE project_id=? ORDER BY created_at DESC",
            (PROJECT_ID,),
        )]


class DemoEntry(QDialog):
    def __init__(self, profile=None, settings_path=None, authority=None):
        super().__init__()
        self.profile = profile if profile is not None else ConnectionProfile()
        self.settings_path = settings_path
        self.authority=authority
        self.setWindowTitle("ML Factory — вход")
        self.review_mode = False
        self.taxonomy_admin_mode = False
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("ML Factory Annotation Studio"))
        self.mode_notice = QLabel()
        self.mode_notice.setWordWrap(True)
        self.mode_notice.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.mode_notice)
        settings = QPushButton("Настройки подключения")
        settings.clicked.connect(self.open_connection_settings)
        layout.addWidget(settings)
        layout.addWidget(QLabel("Демо-пользователь (не реальная авторизация)"))
        self.user = QComboBox()
        self.user.addItems(list(MEMBERS))
        layout.addWidget(self.user)
        layout.addWidget(QLabel("Проект"))
        self.project = QComboBox()
        layout.addWidget(self.project)
        self.user.currentTextChanged.connect(self.refresh_projects)
        self.refresh_projects()
        self.enter = QPushButton("Войти в MOCK и открыть проект")
        self.enter.clicked.connect(self.enter_mock)
        layout.addWidget(self.enter)
        self.review_button = QPushButton("MOCK · Team Lead / Reviewer")
        self.review_button.clicked.connect(self.enter_review)
        layout.addWidget(self.review_button)
        self.admin_button = QPushButton("MOCK · отдельный вход администратора классификатора")
        self.admin_button.clicked.connect(self.enter_taxonomy_admin)
        layout.addWidget(self.admin_button)
        self.live_button = QPushButton("LIVE — проверка API (авторизация ещё не реализована)")
        self.live_button.clicked.connect(self.open_live_probe)
        layout.addWidget(self.live_button)
        local = QPushButton("LOCAL — отдельный режим (не реализовано)")
        local.setEnabled(False)
        layout.addWidget(local)
        cancel = QPushButton("Выход")
        cancel.clicked.connect(self.reject)
        layout.addWidget(cancel)
        self.update_connection_mode()

    def update_connection_mode(self):
        mock = self.profile.mode == "MOCK"
        self.mode_notice.setText("MOCK · автономная демонстрация · без сети" if mock else
                                 "LIVE · " + self.profile.server_origin + " · вход недоступен до реализации OIDC и контракта API")
        for widget in (self.user,self.project,self.review_button,self.admin_button):
            widget.setEnabled(mock)
        self.enter.setEnabled(mock and self.project.count()>0)
        self.live_button.setEnabled(not mock)

    def open_connection_settings(self):
        dialog = ConnectionDialog(self.profile,self.settings_path,self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.profile = dialog.profile
            self.update_connection_mode()

    def open_live_probe(self):
        if self.profile.mode == "LIVE":
            ConnectionDialog(self.profile,self.settings_path,self,editable=False).exec()

    def enter_mock(self):
        if self.profile.mode == "MOCK":
            self.accept()

    def enter_review(self):
        if self.profile.mode != "MOCK":
            return
        self.review_mode = True
        self.accept()

    def enter_taxonomy_admin(self):
        if self.profile.mode != "MOCK":
            return
        self.taxonomy_admin_mode = True
        self.accept()

    def refresh_projects(self, *_):
        self.project.clear()
        rows=self.authority.projects_for(self.user.currentText()) if self.authority else projects_for(self.user.currentText())
        for identifier,label in rows:self.project.addItem(label,identifier)
        if hasattr(self,"enter"):self.enter.setEnabled(self.profile.mode=="MOCK" and self.project.count()>0)

    def session(self):
        if self.profile.mode != "MOCK":
            raise PermissionError("LIVE admission is not implemented; MOCK session forbidden")
        return self.authority.session(self.user.currentText(),self.project.currentData()) if self.authority else MockSession(self.user.currentText(), self.project.currentData())


class ClientWindow(StudioWindow):
    """Reuse the actual editor and its single-worker job lifecycle."""

    def __init__(self, studio, session, authority, profile=None):
        self.connection_profile = profile if profile is not None else ConnectionProfile()
        if self.connection_profile.mode != "MOCK":
            raise PermissionError("LIVE cannot open MOCK workspace")
        if studio.workspace != workspace_for(authority.root, session):
            raise PermissionError("MOCK: workspace scope mismatch")
        self.session = session
        self.next_session = None
        self.logout_requested = False
        self.authority = authority
        studio.protected_roots.add(authority.root)
        studio.protected_roots.add(authority.root.parent/(authority.root.name+"-keypoints"))
        self.task_repository = MockTaskRepository(authority,session)
        self.taxonomy_repository = MockTaxonomyRepository(authority,session)
        self.intake = MockIntake(studio, session, authority)
        self.taxonomy_cache = TaxonomyCache(studio, session, authority)
        self.outbox = MockOutbox(studio, session, authority)
        from backend.studio.source_family_submission import SourceFamilySubmission
        self.source_family=SourceFamilySubmission(self.outbox)
        self.review = MockReview(authority)
        self.project_taxonomy = None
        self.taxonomy_descriptor = None
        super().__init__(studio)

    def _build_ui(self):
        super()._build_ui()
        self.family_editor_btn=QPushButton("На отправку · группа")
        self.family_editor_btn.setObjectName("source_family_editor")
        self.family_editor_btn.setToolTip("Оригинал, ROI и SARA: отметить ревизии и отправить группу")
        self.family_editor_btn.clicked.connect(self.open_editor_family)
        self.discard_derivative_btn.parentWidget().layout().addWidget(self.family_editor_btn)
        self.coco_preview_btn=QPushButton("Предпросмотр COCO")
        self.coco_preview_btn.setObjectName("coco_preview")
        self.coco_preview_btn.clicked.connect(self.open_coco_preview)
        icon_button(self.coco_preview_btn,"verify")
        self.edit_actions.addWidget(self.coco_preview_btn)
        # The normal MOCK editor starts with the material list and full
        # drawing surface; the existing inspector toggle opens properties.
        # Keypoints admission explicitly opens its own inspector.
        self.inspector_btn.setChecked(False)
        self.editor_task_btn=QPushButton("Задачи · Task Evidence")
        self.editor_task_btn.setObjectName("editor_task_evidence")
        self.editor_task_btn.setToolTip("Шесть CV2D-профилей по опубликованным политикам проекта; сохранение точной ревизии")
        self.editor_task_btn.clicked.connect(self.open_editor_task)
        self.discard_derivative_btn.parentWidget().layout().addWidget(self.editor_task_btn)
        self.iste_btn=QPushButton("ISTE · контур / AI Preview")
        self.iste_btn.setObjectName("iste_region_candidate")
        self.iste_btn.setToolTip("Protect/Transfer для текущей Semantic Policy; AI подтверждение в активном Protect без ROI, иначе Preview")
        self.iste_btn.clicked.connect(self.open_iste_candidate)
        self.discard_derivative_btn.parentWidget().layout().addWidget(self.iste_btn)
        self.iste_protect_btn=QPushButton("ISTE · Protect")
        self.iste_protect_btn.setObjectName("iste_protect_mode")
        self.iste_protect_btn.setCheckable(True)
        self.iste_protect_btn.setToolTip("Текущая ревизия: автоматически ограничивать Polygon / Lasso / Brush и редактирование вершин чужими территориями; точный Polygon или RLE при обрезании. Shift при отпускании вершины: Magnetic Boundary. Остальные несовместимые мутации отклоняются.")
        self.iste_protect_btn.clicked.connect(self.toggle_iste_protect)
        self.discard_derivative_btn.parentWidget().layout().addWidget(self.iste_protect_btn)
        from desktop import video_preview_ui
        self.video_preview_btn=QPushButton("Video AI · Preview (candidate)")
        self.video_preview_btn.setObjectName("video_ai_preview")
        self.video_preview_btn.setVisible(video_preview_ui.enabled())
        self.video_preview_btn.clicked.connect(lambda:video_preview_ui.run(self))
        ai_panel=self.ai_info.parentWidget().layout()
        self.video_ai_state=QLabel("Video AI · SAM 2.1 Tiny ONNX · "+("инженерный режим" if video_preview_ui.enabled() else "квалификация не завершена"))
        self.video_ai_state.setWordWrap(True);self.video_ai_state.setTextFormat(Qt.TextFormat.PlainText)
        ai_panel.insertWidget(ai_panel.count()-1,self.video_ai_state)
        ai_panel.insertWidget(ai_panel.count()-1,self.video_preview_btn)
        editor = self.takeCentralWidget()
        root = QWidget()
        layout = QVBoxLayout(root)
        layout.setContentsMargins(5,5,5,5)
        layout.setSpacing(4)
        top=QHBoxLayout()
        self.nav_toggle=QPushButton("Разделы")
        self.nav_toggle.setCheckable(True);self.nav_toggle.setChecked(True)
        icon_button(self.nav_toggle,"menu")
        top.addWidget(self.nav_toggle)
        self.account_label=QLabel(f"ML Factory · MOCK | {self.session.user_id} | ANNOTATOR")
        self.account_label.setObjectName("workspace_account")
        self.account_label.setTextFormat(Qt.TextFormat.PlainText)
        self.account_label.setToolTip("Демо-учётная запись; не серверная авторизация")
        self.account_label.setAccessibleName("Текущая учётная запись")
        top.addWidget(self.account_label,1)
        self.connection_notice=QLabel("MOCK · без сети")
        self.connection_notice.setObjectName("connection_state")
        self.connection_notice.setTextFormat(Qt.TextFormat.PlainText)
        self.connection_notice.setToolTip("Серверный обмен отключён. LIVE не допущен.")
        top.addWidget(self.connection_notice)
        top.addWidget(QLabel("Активный проект"))
        self.project_selector=QComboBox()
        self.project_selector.setObjectName("active_project")
        self.project_selector.setAccessibleName("Активный проект")
        self.reload_project_selector()
        top.addWidget(self.project_selector)
        self.project_selector.activated.connect(self.request_project_switch)
        layout.addLayout(top)
        self.navigation = QWidget()
        self.navigation.setFixedWidth(44)
        nav = QVBoxLayout(self.navigation)
        nav.setContentsMargins(3,3,3,3)
        nav.setSpacing(4)
        self.nav_buttons={}
        self.pages = QStackedWidget()
        self.incoming = QWidget()
        self.workspace_page = QWidget()
        self.taxonomy_page = QWidget()
        self.transfers_page = QWidget()
        self.qc_page = QWidget()
        self.outgoing = QWidget()
        self.history = QWidget()
        self.outbox_page = QWidget()
        for label, page, glyph in (
            ("Входящие", self.incoming,"incoming"), ("Классификатор", self.taxonomy_page,"taxonomy"),
            ("Рабочая область", self.workspace_page,"workspace"), ("Редактор", editor,"editor"),
            ("Загрузки", self.transfers_page,"import"), ("QC · preflight", self.qc_page,"qc"),
            ("Исходящие", self.outgoing,"outgoing"), ("Очередь отправки", self.outbox_page,"queue"), ("История", self.history,"history"),
        ):
            self.pages.addWidget(page)
            button = QPushButton(label)
            button.setCheckable(True)
            icon_button(button,glyph)
            self.nav_buttons[page]=button
            button.clicked.connect(lambda checked=False, p=page: self.select_navigation(p))
            nav.addWidget(button)
        self.editor_page = editor
        settings = QPushButton("Настройки подключения")
        settings.clicked.connect(lambda: ConnectionDialog(self.connection_profile,None,self,editable=False).exec())
        icon_button(settings,"settings")
        nav.addWidget(settings)
        storage = QPushButton("Хранилище · Retention")
        storage.setObjectName("storage_retention")
        storage.clicked.connect(self.storage_report)
        icon_button(storage,"storage")
        nav.addWidget(storage)
        logout = QPushButton("Выйти из учётной записи")
        logout.setObjectName("workspace_logout")
        logout.clicked.connect(self.request_logout)
        icon_button(logout,"logout")
        nav.addWidget(logout)
        nav.addStretch()
        body = QHBoxLayout()
        body.addWidget(self.navigation)
        body.addWidget(self.pages, 1)
        layout.addLayout(body, 1)
        self.setCentralWidget(root)
        self._build_incoming()
        self._build_taxonomy()
        self._build_workspace()
        self._build_transfers()
        self._build_qc()
        self._build_outgoing()
        self._build_history()
        self._build_outbox()
        aug_layout=self.augment_btn.parentWidget().layout()
        self.team_review_status=QLabel("Проверка тимлидом: выберите базовую ROI")
        self.team_review_status.setWordWrap(True)
        self.team_review_status.setTextFormat(Qt.TextFormat.PlainText)
        aug_layout.insertWidget(2,self.team_review_status)
        refresh_review=QPushButton("Обновить статус тимлида")
        refresh_review.clicked.connect(self.update_state)
        aug_layout.insertWidget(3,refresh_review)
        self.local_sara_toggle=QCheckBox("Локальный SARA · без тимлида")
        self.local_sara_toggle.setObjectName("mock_local_sara_generation")
        self.local_sara_toggle.setToolTip("Только создание локальных черновиков MOCK. Отправка и включение в датасет требуют прежнего допуска.")
        self.local_sara_toggle.toggled.connect(self.set_local_sara_generation)
        aug_layout.insertWidget(1,self.local_sara_toggle)
        self.nav_toggle.toggled.connect(self.navigation.setVisible)
        self.pages.currentChanged.connect(lambda _:self.nav_toggle.setChecked(self.pages.currentWidget() is not self.editor_page))
        self.pages.currentChanged.connect(self.sync_navigation)
        self.pages.setCurrentWidget(self.incoming)
        self.sync_navigation()
        self.apply_theme(persist=False)

    def sync_navigation(self,*_):
        for page,button in self.nav_buttons.items():
            button.setChecked(page is self.pages.currentWidget())

    def select_navigation(self,page):
        self.open_page(page)
        self.sync_navigation()

    def reload_project_selector(self):
        self.project_selector.blockSignals(True)
        try:
            self.project_selector.clear()
            for project_id,project_name in self.authority.projects_for(self.session.user_id):
                self.project_selector.addItem(project_name,project_id)
            self.project_selector.setCurrentIndex(self.project_selector.findData(self.session.project_id))
            self.project_selector.setToolTip("Текущий проект: "+self.session.project_id)
        finally:
            self.project_selector.blockSignals(False)

    def show_error(self,error):
        from desktop.rest_transport import ApiError
        from desktop.connection_recovery import failure,message
        if isinstance(error,ApiError):error=message(failure(error))
        super().show_error(error)

    def request_logout(self):
        if self._job is not None:return
        try:
            if not self.resolve_workspace_edits():return
        except Exception as exc:
            self.show_error(exc);return
        self.logout_requested=True
        if not self.close():self.logout_requested=False

    def resolve_workspace_edits(self):
        """Explicit decision; save is unavailable for unfinished geometry."""
        # Match the existing editor close/material-switch guard. A live drag
        # is not a saved or disposable clean draft; don't open a modal that
        # could implicitly cancel it through focus loss.
        if self.canvas.pointer_capture_active():
            self.status.setText("Завершите или отмените текущий жест (Esc).")
            return False
        changed=self.dirty or self.draft_changed()
        if not changed and not self.canvas.has_unfinished_geometry():
            return True
        buttons=QMessageBox.StandardButton.Discard|QMessageBox.StandardButton.Cancel
        if changed and not self.canvas.has_unfinished_geometry():
            buttons|=QMessageBox.StandardButton.Save
        result=QMessageBox.question(self,"Несохранённая разметка",
            "Сохранить завершённую разметку, отказаться от изменений или остаться в проекте?",
            buttons,QMessageBox.StandardButton.Cancel)
        if result==QMessageBox.StandardButton.Save and buttons & QMessageBox.StandardButton.Save:
            self.save()
            return not self.dirty and not self.draft_changed() and not self.canvas.has_unfinished_geometry()
        if result==QMessageBox.StandardButton.Discard:
            if self.asset is not None:self.load_asset(self.asset["id"])
            else:self.canvas.cancel_pending()
            return not self.dirty and not self.canvas.has_unfinished_geometry()
        return False

    def request_project_switch(self,index):
        target=self.project_selector.itemData(index)
        # The active indicator must remain bound to the current workspace until it closes.
        self.reload_project_selector()
        if target==self.session.project_id or target is None:return
        if self._job is not None:return
        if target not in {p for p,_ in self.authority.projects_for(self.session.user_id)}:
            self.show_error(PermissionError("MOCK: проект недоступен"));return
        candidate=self.authority.session(self.session.user_id,target)
        try:
            workspace_for(self.authority.root,candidate)
            if QMessageBox.question(self,"Смена проекта",
                "Открыть другой проект? Черновики и очередь останутся в текущем проекте.")!=QMessageBox.StandardButton.Yes:
                return
            if not self.resolve_workspace_edits():return
            self.next_session=candidate
            if not self.close():self.next_session=None
        except Exception as exc:
            self.next_session=None
            self.show_error(exc)

    def storage_report(self):
        if self._job is not None:return
        from backend.studio.retention import WorkspaceRetention,RetentionPolicy,MAINTENANCE_JOB_LABEL
        from backend.studio.storage_inventory import authority_inventory
        def operation(control):
            result=WorkspaceRetention(self.studio).report(checkpoint=control.checkpoint)
            result["mockAuthority"]=authority_inventory(self.authority,checkpoint=control.checkpoint)
            return result
        def success(result):
            dialog=QDialog(self)
            dialog.setObjectName("retention_dialog")
            dialog.setWindowTitle("Хранилище · анализ без удаления")
            dialog.resize(760,580)
            layout=QVBoxLayout(dialog)
            label=QLabel("MOCK: удаление материалов заблокировано. Общая authority показана отдельно, только агрегаты.")
            label.setWordWrap(True)
            layout.addWidget(label)
            body=QPlainTextEdit()
            body.setReadOnly(True)
            body.setPlainText(json.dumps(result,ensure_ascii=False,indent=2))
            layout.addWidget(body)
            disk=result["disk"]
            pressure=QLabel(f"Диск: {disk['usedPercent']:.1f}% · {disk['level']} · свободно {disk['freeBytes']/1024**3:.2f} ГиБ")
            layout.addWidget(pressure)
            form=QFormLayout()
            fields={}
            for key,title,minimum in (("material_days","Хранение материалов (дней, будущий LIVE)",1),
                                      ("temporary_days","Временные дубликаты (дней)",1),
                                      ("quarantine_days","Карантин (дней)",7)):
                spin=QSpinBox();spin.setRange(minimum,3650);spin.setValue(result["policy"][key])
                spin.setObjectName("retention_"+key)
                fields[key]=spin;form.addRow(title,spin)
            layout.addLayout(form)
            actions=QHBoxLayout()
            save=QPushButton("Сохранить политику");save.setObjectName("retention_save");save.clicked.connect(dialog.accept)
            close=QPushButton("Закрыть без изменений");close.clicked.connect(dialog.reject)
            actions.addWidget(save);actions.addWidget(close);layout.addLayout(actions)
            # Individual verified scratch actions only. No bulk or material purge.
            choices=QComboBox()
            choices.setObjectName("retention_choices")
            for row in result["scratchCandidates"]:
                choices.addItem("Карантин: "+row["path"],("quarantine",row["path"]))
            for row in result["quarantineRecords"]:
                if row["state"]=="QUARANTINED":
                    choices.addItem("Восстановить: "+row["id"],("restore",row["id"]))
                    if row["purge_after"]<=time.time():
                        choices.addItem("Удалить после срока: "+row["id"],("purge",row["id"]))
                elif row["state"] in ("MOVE_INTENT","RESTORE_INTENT","PURGE_INTENT"):
                    choices.addItem("Восстановить операцию: "+row["id"],("recover",row["id"]))
            layout.addWidget(choices)
            apply=QPushButton("Выполнить выбранную операцию")
            apply.setObjectName("retention_apply")
            apply.setEnabled(choices.count()>0)
            selected=[]
            def choose():
                data=choices.currentData()
                if data is not None and QMessageBox.question(dialog,"Retention","Выполнить только выбранную операцию? Будет проведена повторная проверка.")==QMessageBox.StandardButton.Yes:
                    selected.append(data);dialog.reject()
            apply.clicked.connect(choose);layout.addWidget(apply)
            outcome=dialog.exec()
            if selected:
                action,identifier=selected[0]
                def work(control):
                    retention=WorkspaceRetention(self.studio,job_id=control.job_id,
                        checkpoint=control.checkpoint,before_publish=control.publish)
                    return getattr(retention,action)(identifier)
                def completed(value):
                    QMessageBox.information(self,"Retention",str(value))
                    self.status.setText("Операция завершена. Обновите отчёт хранилища.")
                self.start_job(MAINTENANCE_JOB_LABEL,work,completed)
            elif outcome==QDialog.DialogCode.Accepted:
                policy=RetentionPolicy(**{k:w.value() for k,w in fields.items()})
                def save_policy(control):
                    WorkspaceRetention(self.studio,job_id=control.job_id,checkpoint=control.checkpoint,
                                       before_publish=control.publish).set_policy(policy)
                self.start_job(MAINTENANCE_JOB_LABEL,save_policy,
                               lambda _:self.status.setText("Политика хранения сохранена. Удаление материалов запрещено."))
        self.start_job("Анализ хранилища",operation,success)

    def set_local_sara_generation(self, enabled):
        if self._job is not None:
            self.local_sara_toggle.blockSignals(True)
            self.local_sara_toggle.setChecked(self.outbox.local_sara_generation)
            self.local_sara_toggle.blockSignals(False)
            return
        self.outbox.local_sara_generation=bool(enabled)
        self.update_state()

    def _managed_keypoint_legacy_reason(self,identifier):
        # The managed copy is bound to the exact original revision. Ordinary
        # Geometry must not write a competing successor after bootstrap.
        from backend.studio.cv2d_keypoint_bootstrap import managed_root
        parent=self.authority.root.parent/(self.authority.root.name+"-keypoints")
        if not os.path.lexists(parent):return ""
        try:
            exists=managed_root(self.authority,self.session,identifier).exists()
        except (OSError,ValueError):
            return "Keypoints: невозможно безопасно проверить сохранённую разметку. Geometry доступна только для просмотра."
        if exists:
            return ("Keypoints: Geometry доступна только для просмотра. "
                    "Откройте Keypoints для совместного редактирования области и точек.")
        return ""

    def update_state(self):
        if not hasattr(self, "export_btn"):
            return
        unbound = self.asset is not None and self.studio.material_binding(self.asset["id"]) is None
        reason = ("Материал не привязан к классификатору проекта. "
                  "В рабочем пространстве выполните классификацию материала." if unbound else "")
        if self.canvas.saved_intent_present and not self.canvas.intent_enabled:
            reason=reason or self.canvas.shape_reason
        elif self.canvas.iste_chain_required and self.canvas.iste_guard is None:
            reason=reason or "ISTE: включите Protect для редактирования v9"
        managed_reason=self._managed_keypoint_legacy_reason(self.asset["id"]) if self.asset else ""
        reason=managed_reason or reason
        self.canvas.edit_block_reason = reason
        self.canvas.setToolTip(reason or "Щёлкайте мышью по изображению, затем нажмите «Завершить полигон».")
        self.finish.setToolTip(reason or "Завершить полигон")
        super().update_state()
        if self.keypoint_panel is not None:
            return  # R9 mode must not re-enable subclass Geometry actions
        self.keypoints_toggle.setText("Открыть Keypoints" if managed_reason else "Keypoints…")
        self.keypoints_toggle.setToolTip(managed_reason or "Выбрать схему Keypoints или открыть сохранённую разметку")
        if managed_reason:
            # Existing Canvas guards cover tools/gestures, Save, AI acceptance
            # and item mutations. Also fence actions with independent enablement.
            for widget in (self.discard_derivative_btn,self.negative_btn,self.ai_run):
                widget.setEnabled(False)
                widget.setToolTip(managed_reason)
            self.image_meta.setText(self.image_meta.text()+" · Geometry: просмотр")
            self.image_meta.setToolTip(self.image_meta.text()+"\n"+managed_reason)
        else:
            self.ai_run.setToolTip("Предложить / уточнить AI-маску")
            self.negative_btn.setToolTip("Явное подтверждение отрицательного примера; требуется дополнительная проверка")
            self.image_meta.setToolTip(self.image_meta.text())
        if hasattr(self,"editor_task_btn"):
            self.editor_task_btn.setEnabled(bool(self.asset and self.asset["status"]=="DRAFT" and self.asset["revision"]>0
                and self.asset["kind"]=="CANONICAL_IMAGE" and not unbound and not managed_reason
                and self._job is None and not self.dirty and not self.canvas.has_unfinished_geometry()))
            self.editor_task_btn.setToolTip(managed_reason or "Шесть CV2D-профилей по опубликованным политикам проекта; сохранение точной ревизии")
        if hasattr(self,"iste_protect_btn"):
            active=self.canvas.iste_guard is not None
            self.iste_protect_btn.setChecked(active)
            label="ISTE · AI Preview / подтверждение в черновик (без ROI)" if active else "Принять AI-маску в черновик"
            self.ai_accept.setToolTip(label)
            self.ai_accept.setAccessibleName(label)
            self.iste_protect_btn.setEnabled(bool(self.asset and self.canvas.intent_enabled and self.canvas.saved_intent_present
                and self._job is None and (not self.canvas.edit_block_reason or (
                    self.canvas.iste_chain_required and self.canvas.edit_block_reason=="ISTE: включите Protect для редактирования v9"))
                and (active or (not self.dirty and not self.canvas.has_unfinished_geometry()
                    and not self.canvas._undo and not self.canvas._redo
                    and self.asset["width"]*self.asset["height"]<=60_000_000))))
            if not self.iste_protect_btn.isEnabled():
                why=("Выберите сохранённый черновик." if not self.asset else
                     self.canvas.shape_reason if not self.canvas.intent_enabled else
                     "Сохраните Geometry Intent через «Задачи · Task Evidence»." if not self.canvas.saved_intent_present else
                     "Дождитесь завершения операции." if self._job is not None else
                     self.canvas.edit_block_reason or
                     "Сохраните или отмените черновик и историю перед активацией Protect (до 60 Мп).")
                self.iste_protect_btn.setProperty("exchangeBlockReason",why)
                self.iste_protect_btn.setToolTip(why)
            else:
                self.iste_protect_btn.setProperty("exchangeBlockReason","")
                self.iste_protect_btn.setToolTip("Защита территорий текущей ревизии. Shift при отпускании вершины — Magnetic Boundary.")
        if hasattr(self,"iste_btn"):
            from desktop.iste_ui import can_recover,can_shared
            recover=can_recover(self)
            shared=can_shared(self)
            caption="ISTE · Shared / контур" if shared else "ISTE · Polygon" if recover and not self.can_accept_ai() else "ISTE · контур / AI Preview"
            if self._compact_action_caption(self.iste_btn)!=caption:
                self.iste_btn.setText(caption)
                self._compact_text_action(self.iste_btn)
            self.iste_btn.setToolTip("Shared: открытая линия с двумя опорами; General Trace поддерживает диагональные сегменты. Не замыкайте контур" if shared else "Восстановить точный редактируемый Polygon без изменения пикселей" if recover and not self.can_accept_ai() else "Protect/Transfer для текущей Semantic Policy; AI подтверждение в активном Protect без ROI, иначе Preview")
            self.iste_btn.setEnabled(bool(self.asset and self.canvas.intent_enabled and self._job is None
                and not self.canvas.edit_block_reason
                and ((self.canvas.tool_mode=="DRAW" and len(self.canvas.pending)>=3
                      and not self.canvas.pointer_capture_active()
                      and (self.asset["width"]*self.asset["height"]<=2_000_000 or active))
                     or ((self.asset["width"]*self.asset["height"]<=2_000_000 or active)
                         and (self.can_accept_ai() or shared))
                     or recover)))
            if not self.iste_btn.isEnabled():
                why=("Выберите сохранённый черновик." if not self.asset else
                     self.canvas.shape_reason if not self.canvas.intent_enabled else
                     "Дождитесь завершения операции." if self._job is not None else
                     self.canvas.edit_block_reason or
                     "Нарисуйте контур, подготовьте AI-маску или включите Protect и задайте общую границу.")
                self.iste_btn.setProperty("exchangeBlockReason",why)
                self.iste_btn.setToolTip(why)
            else:self.iste_btn.setProperty("exchangeBlockReason","")
        if hasattr(self,"video_preview_btn"):
            from desktop import video_preview_ui
            self.video_preview_btn.setEnabled(video_preview_ui.enabled() and video_preview_ui.idle(self))
        self.export_btn.setEnabled(False)
        self.submit_btn.setEnabled(False)
        if unbound:
            for widget in (self.save_btn, self.approve_btn, self.ai_run, self.ai_accept,
                           self.finish, self.prepare_btn, self.tiles_btn, self.postprocess_btn, self.separate_btn, self.coco_import_btn, self.augment_btn):
                widget.setEnabled(False)
            self.image_meta.setText(self.image_meta.text() + " · Требуется классификация материала")
            self.image_meta.setToolTip(self.image_meta.text()+"\n"+reason)
        if hasattr(self,"team_review_status"):
            local=self.outbox.local_sara_generation
            self.team_review_status.setText(("Локальный MOCK: выберите подтверждённую ROI" if local else
                                             "Проверка тимлидом: выберите локально подтверждённую ROI"))
            if self.augment_btn.isEnabled():
                try:
                    with transaction(self.studio.db_path) as db:
                        result=self.outbox.require_sara_generation(db,self.asset["id"],self.asset["revision"])
                    if local:
                        self.team_review_status.setText("Локальный MOCK: генерация доступна. Для отправки нужен допуск тимлида.")
                        self.augment_btn.setToolTip("Создать локальные черновики SARA; не допуск в датасет")
                    else:
                        self.team_review_status.setText("APPROVED · "+result["workId"] if result else "Исторический профиль · прежний контракт")
                except Exception as exc:
                    self.augment_btn.setEnabled(False)
                    self.augment_btn.setToolTip(str(exc))
                    self.team_review_status.setText(str(exc))

    def _build_incoming(self):
        layout = QVBoxLayout(self.incoming)
        layout.addWidget(self._heading("Входящие материалы / задания"))
        layout.addWidget(QLabel("MOCK · допущенные общие исходники / назначенные задания"))
        refresh_catalog=QPushButton("Обновить материалы")
        refresh_catalog.clicked.connect(self.refresh_catalog)
        layout.addWidget(refresh_catalog)
        self.query = QLineEdit()
        self.query.setPlaceholderText("Поиск по имени, ID, заданию")
        layout.addWidget(self.query)
        self.media = QComboBox()
        for label, value in (("Все", "ALL"), ("Фото", "IMAGE"), ("Видео", "VIDEO")):
            self.media.addItem(label, value)
        layout.addWidget(self.media)
        self.catalog = QListWidget()
        self.catalog.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        layout.addWidget(self.catalog)
        self.query.textChanged.connect(self.refresh_catalog)
        self.media.currentIndexChanged.connect(self.refresh_catalog)
        self.lease_label = QLabel()
        self.lease_label.setWordWrap(True)
        layout.addWidget(self.lease_label)
        self.catalog.currentItemChanged.connect(self.refresh_lease)
        for label, action in (("Взять задание", "claim"), ("Продлить lease", "renew"), ("Освободить", "release")):
            button = QPushButton(label)
            button.clicked.connect(lambda checked=False, a=action: self.change_lease(a))
            layout.addWidget(button)
        self.interval = QSpinBox()
        self.interval.setRange(1, 600)
        self.interval.setValue(1)
        self.interval.setSuffix(" с")
        layout.addWidget(QLabel("Интервал извлечения кадров"))
        layout.addWidget(self.interval)
        button = QPushButton("Получить выбранные MOCK-файлы")
        button.clicked.connect(self.import_fixture)
        layout.addWidget(button)
        local = QPushButton("Импортировать локальные фото / видео (пакет)")
        local.clicked.connect(self.import_local_batch)
        layout.addWidget(local)
        video = QPushButton("Импортировать локальное видео / извлечь кадры")
        video.clicked.connect(lambda: self._local_intake(self.video_dialog))
        layout.addWidget(video)
        layout.addWidget(QLabel("Локальный импорт и legacy export не являются серверной регистрацией."))
        self.refresh_catalog()

    def selected_source(self):
        item = self.catalog.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def refresh_catalog(self, *_):
        selected = self.selected_source()
        self.catalog.clear()
        try:
            sources=[]
            for offset in range(0,10000,100):
                page=self.authority.list_sources(self.session,self.query.text(),self.media.currentData(),offset=offset,limit=100)
                sources.extend(page)
                if len(page)<100:break
        except (ValueError,PermissionError) as exc:
            self.lease_label.setText(str(exc));self.selected_lease=None;return
        selected_row = 0
        for i, source in enumerate(sources):
            item = QListWidgetItem(f"{source.name} | {source.media_type} | {source.size} bytes | "
                                   f"v{source.version} | {source.task_id} | SHA-256 {source.sha256}")
            item.setData(Qt.ItemDataRole.UserRole, source)
            self.catalog.addItem(item)
            if selected and source.id == selected.id and source.version == selected.version:
                selected_row = i
        if sources:
            self.catalog.setCurrentRow(selected_row)
        self.refresh_lease()

    def refresh_lease(self, *_):
        source = self.selected_source()
        if not source:
            self.lease_label.setText("Нет выбранного задания")
            self.selected_lease = None
            return
        try:current = self.task_repository.lease(source.task_id)
        except (ValueError,PermissionError) as exc:
            self.lease_label.setText(str(exc));self.selected_lease=None;return
        self.selected_lease = {"owner":current.owner,"revision":current.revision,"expires":current.expires}
        lease = self.selected_lease
        active = lease["owner"] and lease["expires"] > self.authority.clock()
        owner = lease["owner"] if active else "свободно / истекло"
        self.lease_label.setText(f"Задание: {source.task_id} | lease: {owner} | revision {lease['revision']}")

    def change_lease(self, action):
        source = self.selected_source()
        if self._job is not None:
            self.lease_label.setText("Дождитесь завершения текущей операции или отмените её.")
            return
        if source is None:
            self.lease_label.setText("Выберите задание во входящих материалах.")
            return
        if self.selected_lease is None:
            self.lease_label.setText("Сведения о задании недоступны. Обновите материалы и выберите задание повторно.")
            return
        try:
            self.task_repository.change_lease(source.task_id,self.selected_lease["revision"],action)
        except (ValueError, PermissionError) as exc:
            QMessageBox.warning(self, "MOCK lease", str(exc))
        finally:
            self.refresh_lease()

    def _build_outgoing(self):
        layout = QVBoxLayout(self.outgoing)
        layout.addWidget(self._heading("Исходящие · проектный MOCK"))
        note = QLabel("Только проектная разметка. Старый пакетный экспорт отключён; "
                      "локальное подтверждение не заменяет независимый Reviewer.")
        note.setWordWrap(True)
        layout.addWidget(note)
        self.outgoing_counts = QLabel()
        layout.addWidget(self.outgoing_counts)
        self.outgoing_mode=QComboBox()
        self.outgoing_mode.setObjectName("outgoing_contract")
        self.outgoing_mode.addItem("v2 · Подтверждённые ROI / SARA","V2")
        self.outgoing_mode.addItem("Universal2D · Task Evidence / v3.1","CV2D")
        layout.addWidget(self.outgoing_mode)
        self.outgoing_items = QListWidget()
        layout.addWidget(self.outgoing_items)
        family=QPushButton("На отправку · оригинал и производные")
        family.setObjectName("source_family_outgoing")
        family.clicked.connect(self.open_outgoing_family)
        layout.addWidget(family)
        self.export_action = QPushButton("Экспортировать COCO ZIP")
        self.export_action.clicked.connect(self.export_from_page)
        layout.addWidget(self.export_action)
        self.send_action = QPushButton("Сформировать и зарегистрировать MOCK receipt")
        self.send_action.clicked.connect(self.send_from_page)
        layout.addWidget(self.send_action)
        self.export_action.hide()
        self.send_action.hide()
        self.semantic_export_action = QPushButton("COCO + метаданные выбранной проектной ревизии (локально)")
        self.semantic_export_action.clicked.connect(self.export_semantic_from_page)
        layout.addWidget(self.semantic_export_action)
        register = QPushButton("Зарегистрировать оригинал LOCAL_IMAGE и взять MOCK-задание")
        register.clicked.connect(lambda: self.register_local_from_page())
        layout.addWidget(register)
        register_video = QPushButton("Зарегистрировать оригинал LOCAL_VIDEO и взять MOCK-задание")
        register_video.clicked.connect(lambda: self.register_local_from_page(video=True))
        layout.addWidget(register_video)
        self.outgoing_stage=QPushButton("Подготовить пакет v2 · MOCK Image / Video")
        self.outgoing_stage.setObjectName("outgoing_stage")
        self.outgoing_stage.clicked.connect(self.stage_submission)
        layout.addWidget(self.outgoing_stage)
        self.outgoing_family=family
        self.outgoing_register_image=register
        self.outgoing_register_video=register_video
        self.outgoing_mode.currentIndexChanged.connect(self.refresh_outgoing)
        self.outgoing_items.currentItemChanged.connect(self.update_outgoing_actions)

    def _build_history(self):
        layout = QVBoxLayout(self.history)
        layout.addWidget(self._heading("Реестр работ и отправок · MOCK authority"))
        note=QLabel("Статус отправки, проверки и допуска SARA независимы. Неотправленные пакеты также видны здесь.")
        note.setWordWrap(True);layout.addWidget(note)
        self.work_search=QLineEdit()
        self.work_search.setPlaceholderText("Work ID / File ID / Operation ID / Receipt ID")
        layout.addWidget(self.work_search)
        self.history_rows=[]
        self.history_page_number=1
        counters=QHBoxLayout()
        self.history_counters={}
        for title,code in (("Не отправлено","NOT_SUBMITTED"),("Ожидают","PENDING_REVIEW"),("В проверке","IN_REVIEW"),("Доработка","CHANGES_REQUESTED"),("Утверждено","APPROVED")):
            button=QPushButton(title+" —")
            button.setCheckable(True)
            button.setProperty("caption",title)
            button.setToolTip("Фильтр записей: "+title)
            button.clicked.connect(lambda checked=False,c=code:self.select_history_status(c,checked))
            self.history_counters[code]=button
            counters.addWidget(button)
        layout.addLayout(counters)
        self.history_review_filter=QComboBox()
        self.history_review_filter.setAccessibleName("Статус проверки")
        for label,code in (("Все проверки","ALL"),("Не отправлено","NOT_SUBMITTED"),("На проверке","PENDING_REVIEW"),("Принято к проверке","IN_REVIEW"),
                           ("На доработке","CHANGES_REQUESTED"),("Утверждено","APPROVED"),
                           ("Заменённые ревизии","SUPERSEDED"),("Исторические","LEGACY")):
            self.history_review_filter.addItem(label,code)
        self.history_local_filter=QComboBox()
        self.history_local_filter.setAccessibleName("Локальный статус отправки")
        for label,code in (("Все отправки","ALL"),("Принято","ACCEPTED"),("Требует сверки","COMMIT_UNKNOWN"),
                           ("Подготовлено","STAGED"),("Отменено","CANCELLED"),
                           ("Нет локальной копии","NO_LOCAL_COPY"),("Исторические","LEGACY")):
            self.history_local_filter.addItem(label,code)
        self.history_sort=QComboBox()
        self.history_sort.setAccessibleName("Сортировка истории")
        for label,code in (("Сначала новые","NEWEST"),("Сначала старые","OLDEST"),
                           ("Имя А–Я","NAME_ASC"),("Имя Я–А","NAME_DESC"),
                           ("Ревизия по убыванию","REVISION_DESC"),("Доработки сначала","REVIEW_PRIORITY")):
            self.history_sort.addItem(label,code)
        self.history_aug_filter=QComboBox()
        self.history_aug_filter.setAccessibleName("Допуск SARA")
        for label,code in (("Все SARA","ALL"),("Заблокировано","BLOCKED"),("Допуск получен","READY"),("Есть производные","GENERATED"),("Не применимо","NOT_APPLICABLE")):
            self.history_aug_filter.addItem(label,code)
        filters=QHBoxLayout()
        for control in (self.history_review_filter,self.history_local_filter,self.history_aug_filter,self.history_sort):
            filters.addWidget(control)
        layout.addLayout(filters)
        self.receipt_list = QListWidget()
        self.receipt_list.setAccessibleName("История материалов")
        layout.addWidget(self.receipt_list,2)
        pager=QHBoxLayout()
        self.history_prev=QPushButton("Назад")
        self.history_next=QPushButton("Далее")
        self.history_prev.setAccessibleName("Предыдущая страница истории")
        self.history_next.setAccessibleName("Следующая страница истории")
        self.history_page_label=QLabel("0 из 0")
        self.history_page_size=QComboBox()
        self.history_page_size.setAccessibleName("Записей на странице")
        for size in (20,50,100):self.history_page_size.addItem(str(size),size)
        self.history_prev.setEnabled(False)
        self.history_next.setEnabled(False)
        pager.addWidget(self.history_prev)
        pager.addWidget(self.history_page_label,1)
        pager.addWidget(QLabel("На странице"))
        pager.addWidget(self.history_page_size)
        pager.addWidget(self.history_next)
        layout.addLayout(pager)
        self.history_detail=QPlainTextEdit();self.history_detail.setReadOnly(True)
        self.history_detail.setMaximumHeight(155)
        self.history_detail.setAccessibleName("Детали выбранной отправки")
        layout.addWidget(self.history_detail)
        actions=QHBoxLayout()
        self.history_refresh=QPushButton("Обновить статусы")
        self.history_refresh.clicked.connect(self.refresh_receipts)
        actions.addWidget(self.history_refresh)
        self.work_lookup_action=QPushButton("Состояние по Work ID")
        self.work_lookup_action.clicked.connect(self.lookup_work)
        actions.addWidget(self.work_lookup_action)
        self.history_reset=QPushButton("Сбросить фильтры")
        self.history_reset.clicked.connect(self.reset_history_filters)
        actions.addWidget(self.history_reset)
        self.history_reconcile=QPushButton("Сверить квитанцию")
        self.history_reconcile.setEnabled(False)
        self.history_reconcile.clicked.connect(self.reconcile_history_receipt)
        actions.addWidget(self.history_reconcile)
        layout.addLayout(actions)
        self.history_notice=QLabel("История ещё не обновлена")
        self.history_notice.setWordWrap(True)
        self.history_notice.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.history_notice)
        self.history_fresh=False
        self.rework_action = QPushButton("Открыть возвращённую ревизию на доработку")
        self.rework_action.setEnabled(False)
        self.rework_action.clicked.connect(self.open_rework)
        row_actions=QHBoxLayout()
        row_actions.addWidget(self.rework_action)
        self.history_open_approved=QPushButton("Открыть утверждённую ROI")
        self.history_open_approved.setEnabled(False)
        self.history_open_approved.clicked.connect(self.open_approved_roi)
        row_actions.addWidget(self.history_open_approved)
        layout.addLayout(row_actions)
        self.receipt_list.currentItemChanged.connect(self.update_history_actions)
        self.work_search.textChanged.connect(self.filter_work_history)
        for control in (self.history_review_filter,self.history_local_filter,self.history_aug_filter,self.history_sort,self.history_page_size):
            control.currentIndexChanged.connect(self.filter_work_history)
        self.history_prev.clicked.connect(lambda:self.step_history(-1))
        self.history_next.clicked.connect(lambda:self.step_history(1))

    def select_history_status(self,code,checked):
        self.history_review_filter.setCurrentIndex(self.history_review_filter.findData(code if checked else "ALL"))

    def reset_history_filters(self):
        self.work_search.clear()
        for control in (self.history_review_filter,self.history_local_filter,self.history_aug_filter,self.history_sort):
            control.setCurrentIndex(0)
        self.filter_work_history()

    def filter_work_history(self,*_):
        self.history_page_number=1
        self.render_history_page()

    def step_history(self,delta):
        self.history_page_number+=delta
        self.render_history_page()

    def render_history_page(self):
        for code,button in self.history_counters.items():
            button.setChecked(self.history_review_filter.currentData()==code)
        if not self.history_fresh:return
        counts=status_counts(self.history_rows)
        for code,button in self.history_counters.items():
            button.setText(f"{button.property('caption')} {counts[code]}")
        page=history_page(self.history_rows,query=self.work_search.text(),
            review=self.history_review_filter.currentData(),local=self.history_local_filter.currentData(),
            augmentation=self.history_aug_filter.currentData(),sort=self.history_sort.currentData(),page=self.history_page_number,size=self.history_page_size.currentData())
        self.history_page_number=page.page
        self.receipt_list.clear()
        for row in page.items:
            item=QListWidgetItem(row["text"])
            item.setData(Qt.ItemDataRole.UserRole+1,row["detail"])
            item.setData(Qt.ItemDataRole.UserRole,row.get("rework"))
            item.setData(Qt.ItemDataRole.UserRole+2,row.get("approved_roi"))
            item.setData(Qt.ItemDataRole.UserRole+3,row.get("work_id"))
            item.setData(Qt.ItemDataRole.UserRole+4,row.get("reconcile"))
            colors={"APPROVED":"#25846a","CHANGES_REQUESTED":"#c44242","PENDING_REVIEW":"#ac791d","IN_REVIEW":"#4389c7"}
            if row["review"] in colors:item.setForeground(QColor(colors[row["review"]]))
            self.receipt_list.addItem(item)
        self.history_prev.setEnabled(page.page>1)
        self.history_next.setEnabled(page.page<page.pages)
        self.history_page_label.setText(f"{page.first}–{page.last} из {page.total} · стр. {page.page}/{page.pages}")
        self.update_history_actions()

    def lookup_work(self):
        if self._job is not None:return
        try:
            item=self.receipt_list.currentItem()
            identifier=self.work_search.text().strip() or (item.data(Qt.ItemDataRole.UserRole+3) if item else None)
            if not identifier:raise ValueError("Выберите работу или введите Work ID")
            status=self.outbox.work_status(identifier)
            self.history_detail.setPlainText(json.dumps(status,ensure_ascii=False,indent=2))
        except Exception as exc:
            self.history_detail.clear()
            self.show_error(exc)

    def reconcile_history_receipt(self):
        item=self.receipt_list.currentItem()
        if not self.history_fresh or item is None or self._job is not None:return
        operation=item.data(Qt.ItemDataRole.UserRole+4)
        if not operation:return
        try:
            receipt=self.outbox.reconcile_receipt(operation)
            self.refresh_receipts()
            if receipt is None:self.history_notice.setText("Квитанция не найдена. Повторная отправка только через Outbox.")
        except Exception as exc:
            self.show_error(exc)
            self.refresh_receipts()

    def open_approved_roi(self):
        item=self.receipt_list.currentItem()
        if not self.history_fresh or item is None or self._job is not None:return
        target=item.data(Qt.ItemDataRole.UserRole+2)
        if not target or not self.confirm_discard():return
        try:
            with transaction(self.studio.db_path) as db:
                self.outbox.require_sara_approval(db,target[0],target[1])
            self.open_page(self.editor_page)
            self.load_asset(target[0])
        except Exception as exc:
            self.show_error(exc)
            self.refresh_receipts()

    def open_rework(self):
        item = self.receipt_list.currentItem()
        if not self.history_fresh or item is None or self._job is not None or not self.confirm_discard():
            return
        operation = item.data(Qt.ItemDataRole.UserRole)
        if not operation:
            return
        try:
            cv2d=self.review.own_package_is_cv2d(self.session,operation)
            asset = self.review.rework(self.studio, self.session, operation,cv2d=cv2d)
            self.open_page(self.editor_page)
            self.reload_published_asset(asset)
        except Exception as exc:
            self.show_error(exc)

    def refresh_assets(self,selected_id=None):
        super().refresh_assets(selected_id)
        marks=self.source_family.marks()
        if not marks:return
        for i in range(self.asset_list.count()):
            row=self.asset_list.item(i)
            key=row.data(Qt.ItemDataRole.UserRole)
            if key in marks:
                asset=self.studio.get_asset(key)
                prefix="[На отправку] " if marks[key]==asset["revision"] else "[Старая отметка] "
                row.setText(prefix+row.text())

    def open_editor_family(self):
        if self.asset is not None:self.open_source_family(self.asset["id"])

    def open_outgoing_family(self):
        item=self.outgoing_items.currentItem()
        if item is not None and self.outgoing_mode.currentData()=="V2":self.open_source_family(item.data(Qt.ItemDataRole.UserRole)[0])

    def open_source_family(self,identifier):
        if self._job is not None or self.dirty or self.canvas.has_unfinished_geometry():
            return
        from desktop.source_family_dialog import SourceFamilyDialog
        try:
            dialog=SourceFamilyDialog(self.source_family,identifier,self)
            if dialog.exec()!=QDialog.DialogCode.Accepted:return
            self.refresh_assets()
            self.refresh_outgoing()
            if dialog.send_requested:
                root=dialog.root;selection=dict(dialog.selection)
                def operation(control):
                    control.publish()
                    return self.source_family.send_marked(root,selection,progress=control.progress)
                def success(results):
                    self.refresh_assets()
                    self.open_page(self.outgoing)
                    QMessageBox.information(self,"Source Family · MOCK",
                        "\n".join(f"{row['status']} | {row['name']} | {row.get('reason',row.get('receiptId',''))}" for row in results))
                self.start_job("Source family MOCK…",operation,success,cancellable=False)
        except Exception as exc:self.show_error(exc)

    def refresh_outgoing(self,*_):
        approved,drafts=self.studio.export_counts()
        mode=self.outgoing_mode.currentData()
        self.outgoing_items.clear()
        marks=self.source_family.marks() if mode=="V2" else {}
        evidence=set()
        cv2d_blocked=False
        if mode=="CV2D":
            # Inventory only; full policy/source replay is the existing stage gate.
            with transaction(self.studio.db_path) as db:
                cv2d_blocked=workspace_schema_family(db)!=7
                if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='cv2d_revision_drafts'").fetchone():
                    evidence={(r["asset_id"],r["revision"]) for r in db.execute("SELECT asset_id,revision FROM cv2d_revision_drafts")}
        count=0
        for item in self.studio.list_asset_metadata():
            if item["status"]!=("DRAFT" if mode=="CV2D" else "APPROVED"):continue
            if self.studio.material_binding(item["id"]) is None:continue
            if mode=="CV2D" and (item["kind"]!="CANONICAL_IMAGE" or item["operation"] not in (None,"PREPARE")):continue
            identity=(item["id"],item["revision"])
            has=identity in evidence
            if mode=="CV2D":
                prefix=("CV2D · v8: только локальный черновик" if cv2d_blocked else
                        "CV2D · Evidence сохранён" if has else "CV2D · Нужен Task Evidence")
            else:prefix="[На отправку]" if marks.get(item["id"])==item["revision"] else "PROJECT BOUND"
            row=QListWidgetItem(f"{prefix} | {item['name']} | revision {item['revision']}")
            row.setData(Qt.ItemDataRole.UserRole,identity)
            row.setData(Qt.ItemDataRole.UserRole+1,has and not cv2d_blocked)
            if cv2d_blocked:
                row.setToolTip("Geometry Intent v8: формат v3/v3.1 не поддерживает этот Evidence. Подготовка пакета запрещена.")
            self.outgoing_items.addItem(row);count+=1
        self.outgoing_counts.setText(f"{'CV2D DRAFT' if mode=='CV2D' else 'Project bound'}: {count} | Всего локально: APPROVED {approved}, DRAFT {drafts}")
        self.send_action.setEnabled(False)
        self.export_action.setEnabled(False)
        self.update_outgoing_actions()

    def update_outgoing_actions(self,*_):
        item=self.outgoing_items.currentItem()
        cv2d=self.outgoing_mode.currentData()=="CV2D"
        idle=self._job is None
        self.outgoing_stage.setText("Подготовить точный CV2D-пакет v3/v3.1" if cv2d else "Подготовить пакет v2 · MOCK Image / Video")
        self.outgoing_stage.setEnabled(bool(idle and item is not None and (not cv2d or item.data(Qt.ItemDataRole.UserRole+1))))
        self.outgoing_family.setEnabled(not cv2d and idle)
        self.semantic_export_action.setEnabled(not cv2d and idle and self.outgoing_items.count()>0)
        self.outgoing_register_image.setEnabled(idle and item is not None)
        self.outgoing_register_video.setEnabled(idle and item is not None)

    def refresh_receipts(self):
        self.history_fresh=False
        self.rework_action.setEnabled(False)
        self.history_open_approved.setEnabled(False)
        self.history_reconcile.setEnabled(False)
        self.history_detail.clear()
        try:
            items=self._history_items()
            # Validate the complete read snapshot before exposing actionable rows.
            history_page(items)
        except Exception:
            # Do not confuse a failed read with an empty history, or keep actionable stale rows.
            self.history_rows=[]
            for button in self.history_counters.values():button.setText(button.property("caption")+" —")
            self.receipt_list.clear()
            self.history_prev.setEnabled(False)
            self.history_next.setEnabled(False)
            self.history_page_label.setText("Недоступно")
            self.history_notice.setText("История недоступна. Локальные материалы и очередь сохранены. Повторите обновление.")
            return
        self.history_rows=items
        self.history_fresh=True
        self.render_history_page()
        self.history_notice.setText("MOCK authority: актуальная история · "+str(len(items))+" записей · "+time.strftime("%H:%M:%S"))
        self.update_state()

    def set_exchange_action_state(self, button, enabled, reason):
        """Keep action admission and the explanation in the same UI update."""
        button.setEnabled(enabled)
        button.setProperty("exchangeBlockReason", "" if enabled else reason)
        button.setToolTip(button.text() if enabled else reason)

    def disabled_action_hint(self, button):
        reason = button.property("exchangeBlockReason")
        if reason:
            return reason
        return super().disabled_action_hint(button)

    def update_history_actions(self,*_):
        item=self.receipt_list.currentItem()
        active=self.history_fresh and self._job is None and item is not None
        common = ("Дождитесь завершения текущей операции или отмените её." if self._job is not None
                  else "Обновите статусы в истории." if not self.history_fresh
                  else "Выберите запись в истории." if item is None else "")
        for button, offset, reason in (
                (self.rework_action, 0, "Выберите возвращённую на доработку ревизию."),
                (self.history_open_approved, 2, "Выберите утверждённую ROI."),
                (self.history_reconcile, 4, "Выберите запись, для которой доступна сверка квитанции.")):
            self.set_exchange_action_state(button, bool(active and item.data(Qt.ItemDataRole.UserRole+offset)),
                                           common or reason)
        detail=item.data(Qt.ItemDataRole.UserRole+1) if active else None
        self.history_detail.setPlainText(detail or "")

    def _history_items(self):
        items=[]
        rows=mock_history(self.authority,self.session)
        jobs={j["id"]:j for j in self.outbox.jobs()}
        # Metadata only: do not load polygons or images during refresh.
        with transaction(self.studio.db_path) as db:
            assets={a["id"]:dict(a) for a in db.execute("""SELECT a.id,a.name,a.kind,a.operation,a.parent_id,a.parent_revision,
                COALESCE(r.revision,0) AS revision,COALESCE(r.status,\'DRAFT\') AS status,
                b.taxonomy_id FROM assets a LEFT JOIN annotation_revisions r ON r.asset_id=a.id
                AND r.revision=(SELECT MAX(q.revision) FROM annotation_revisions q WHERE q.asset_id=a.id)
                LEFT JOIN semantic_revision_bindings b ON b.asset_id=a.id AND b.revision=r.revision
                WHERE a.project_id=?""",(PROJECT_ID,))}
            cv2d_revisions=set()
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='cv2d_revision_drafts'").fetchone():
                cv2d_revisions={(r["asset_id"],r["revision"]) for r in db.execute("SELECT asset_id,revision FROM cv2d_revision_drafts")}
            negative=set()
            if db.execute("SELECT 1 FROM sqlite_master WHERE type=\'table\' AND name=\'revision_dispositions\'").fetchone():
                negative={(r["asset_id"],r["revision"]) for r in db.execute("SELECT asset_id,revision FROM revision_dispositions")}
        from backend.studio.mlh915 import mock_profile
        children={}
        for asset in assets.values():
            if asset["kind"]=="AUGMENTED_IMAGE":
                key=(asset["parent_id"],asset["parent_revision"])
                children[key]=children.get(key,0)+1
        received_operations={r["operationId"] for r in rows}
        latest={}
        for receipt in rows:
            key=receipt["assetId"]
            latest[key]=max(latest.get(key,0),receipt["revision"])
        for receipt in rows:
            operation=receipt["operationId"]
            decision=receipt["reviewStatus"]
            superseded=receipt["revision"]<latest[receipt["assetId"]]
            state="SUPERSEDED" if superseded else decision
            detail=f" | {receipt['reviewer']}: {receipt['reviewComment'] or ''}" if receipt["reviewer"] else ""
            job=jobs.get(operation)
            if job is not None:
                if (job["asset_id"],job["revision"],job["manifest_sha"],job["archive_sha"])!=(receipt["assetId"],receipt["revision"],receipt["manifestDigest"],receipt["archiveSha256"]):
                    raise ValueError("MOCK history/outbox conflict")
                if job["receipt"]:
                    local=json.loads(job["receipt"])
                    if any(local.get(k)!=receipt[k] for k in ("receiptId","operationId","projectId","userId","assetId","revision","manifestDigest","archiveSha256","status")):
                        raise ValueError("MOCK history receipt conflict")
            local_state=job["state"] if job else "NO_LOCAL_COPY"
            asset=assets.get(receipt["assetId"])
            name=asset["name"] if asset else receipt["assetId"]
            text=f"{name} · rev {receipt['revision']}\n{receipt['createdAt']} · {receipt['status']} · {state} · {local_state}"
            details=(f"Материал: {name}\nWork ID: {review_workflow.work_id(self.session,receipt['assetId'])}"
                f"\nFile ID: {receipt['assetId']}\nПринятие: {receipt['status']}\nПроверка: {decision}"
                f"\nReceipt: {receipt['receiptId']}\nOperation: {operation}\nЛокальное состояние: {local_state}"+detail)
            if superseded:details+="\nSUPERSEDED: есть более новая принятая ревизия"
            if asset and asset["revision"]!=receipt["revision"]:
                details+=f"\nТекущая локальная ревизия: {asset['revision']}"
            cv2d=(receipt["assetId"],receipt["revision"]) in cv2d_revisions
            if cv2d:
                text+=" · CV2D";details+="\nКонтракт: CV2D · локальный DRAFT не является одобрением"
            rework=operation if (job and job["state"]=="ACCEPTED" and state=="CHANGES_REQUESTED"
                and asset and asset["revision"]==receipt["revision"] and asset["status"]==("DRAFT" if cv2d else "APPROVED")) else None
            is_base=bool(asset and asset["kind"]=="CANONICAL_IMAGE" and asset["operation"]=="PREPARE")
            modern=bool(is_base and mock_profile(self.session.project_id,asset["taxonomy_id"]))
            eligible=bool(not cv2d and modern and state=="APPROVED" and job and local_state=="ACCEPTED"
                and asset["revision"]==receipt["revision"] and asset["status"]=="APPROVED"
                and (receipt["assetId"],receipt["revision"]) not in negative)
            count=children.get((receipt["assetId"],receipt["revision"]),0)
            augmentation=("GENERATED" if count else "READY") if eligible else ("BLOCKED" if modern else "NOT_APPLICABLE")
            details+=f"\nДопуск SARA: {augmentation} · производных для ревизии: {count}"
            text+=f" · SARA: {augmentation}"
            items.append(dict(key=receipt["receiptId"],name=name,date=receipt["createdAt"],
                revision=receipt["revision"],review=state,local=local_state,text=text,detail=details,
                search=text+" "+details,rework=rework,augmentation=augmentation,
                approved_roi=[receipt["assetId"],receipt["revision"]] if eligible else None,
                reconcile=operation if local_state=="COMMIT_UNKNOWN" else None,
                work_id=review_workflow.work_id(self.session,receipt["assetId"])))
        for operation,job in jobs.items():
            if operation in received_operations:continue
            if job["state"]=="ACCEPTED":raise ValueError("Accepted local operation lacks authority receipt")
            asset=assets.get(job["asset_id"])
            name=asset["name"] if asset else job["asset_id"]
            work=review_workflow.work_id(self.session,job["asset_id"])
            text=f"{name} · rev {job['revision']}\n{job['created_at']} · NOT_SUBMITTED · {job['state']}"
            details=f"Work ID: {work}\nFile ID: {job['asset_id']}\nOperation: {operation}\nОтправка: {job['state']}\nСерверная квитанция отсутствует"
            items.append(dict(key="local:"+operation,name=name,date=job["created_at"],revision=job["revision"],
                review="NOT_SUBMITTED",local=job["state"],text=text,detail=details,search=text+" "+details,
                work_id=work,reconcile=operation if job["state"]=="COMMIT_UNKNOWN" else None,
                augmentation="BLOCKED" if asset and asset["operation"]=="PREPARE" else "NOT_APPLICABLE"))
        for receipt in mock_receipts(self.studio):
            text=(f"LEGACY LOCAL MOCK | {receipt['status']} | {receipt['createdAt']} | "
                  f"images={receipt['includedImages']} | {receipt['receiptId']} | {receipt['archiveDigestStatus']}")
            items.append(dict(key="legacy:"+receipt["receiptId"],name="LEGACY LOCAL MOCK",date=receipt["createdAt"],
                revision=0,review="LEGACY",local="LEGACY",text=text,detail=text,search=text))
        return items

    def open_page(self, page):
        if self._job is not None or getattr(self,"_keypoint_bootstrap_active",False):
            return
        if self.keypoint_panel is not None and page is not self.editor_page:
            if not self.leave_keypoints():return
        try:
            if page is self.incoming:
                self.refresh_catalog()
            elif page is self.taxonomy_page:
                self.refresh_taxonomy_view()
            elif page is self.workspace_page:
                self.refresh_workspace()
            elif page is self.transfers_page:
                self.refresh_transfers()
            elif page is self.qc_page:
                self.refresh_qc()
            elif page is self.outgoing:
                self.refresh_outgoing()
            elif page is self.outbox_page:
                self.refresh_outbox()
            elif page is self.history:
                self.refresh_receipts()
            self.pages.setCurrentWidget(page)
        except Exception as exc:
            self.show_error(exc)

    def _local_intake(self, action):
        self.open_page(self.editor_page)
        action()

    def _build_taxonomy(self):
        layout = QVBoxLayout(self.taxonomy_page)
        layout.addWidget(self._heading("Классификатор проекта"))
        self.taxonomy_notice = QLabel("MOCK · загрузите справочник, затем привяжите его к материалу в рабочей области. Legacy preview не активирует справочник.")
        self.taxonomy_notice.setWordWrap(True)
        layout.addWidget(self.taxonomy_notice)
        self.taxonomy_state = QLabel("Снимок не загружен")
        self.taxonomy_state.setWordWrap(True)
        layout.addWidget(self.taxonomy_state)
        self.taxonomy_search = QLineEdit()
        self.taxonomy_search.setPlaceholderText("Поиск по коду или названию")
        layout.addWidget(self.taxonomy_search)
        self.taxonomy_tree = QTreeWidget()
        self.taxonomy_tree.setHeaderLabels(["Класс", "Код", "Назначение", "COCO ID", "Доступность"])
        layout.addWidget(self.taxonomy_tree)
        self.taxonomy_detail = QLabel("")
        self.taxonomy_detail.setWordWrap(True)
        layout.addWidget(self.taxonomy_detail)
        self.taxonomy_tree.currentItemChanged.connect(self.show_taxonomy_detail)
        self.taxonomy_search.textChanged.connect(self.refresh_taxonomy_view)
        button = QPushButton("Получить и проверить классификатор MOCK")
        button.clicked.connect(self.download_taxonomy)
        layout.addWidget(button)
        cached = QPushButton("Открыть проверенный локальный снимок")
        cached.clicked.connect(self.open_cached_taxonomy)
        layout.addWidget(cached)
        legacy = QPushButton("Просмотреть старый categories.json (без активации)")
        legacy.clicked.connect(self.preview_donor_taxonomy)
        layout.addWidget(legacy)

    def preview_donor_taxonomy(self):
        if self._job is not None:
            return
        filename, _ = QFileDialog.getOpenFileName(self, "Справочник донора", "", "JSON (*.json)")
        if not filename:
            return
        try:
            with open(filename, "rb") as stream:
                raw = stream.read(TAXONOMY_MAX_BYTES + 1)
            descriptor, snapshot = preview_legacy_categories(self.session, raw)
            classes = [c for c in snapshot["categories"] if c["assignable"]]
            details = "\n".join(f"{c['code']} | {c['name']} | COCO: {c['cocoId']}" for c in classes[:30])
            QMessageBox.information(self, "Legacy preview — не активировано",
                f"Кандидат для проекта {descriptor.project_id}. Классов: {len(classes)}.\n"
                "Старые аннотации и активный классификатор не изменены.\n" + details)
        except Exception as exc:
            self.show_error(exc)

    def _accept_taxonomy(self, descriptor, snapshot):
        self.taxonomy_descriptor = descriptor
        self.project_taxonomy = snapshot
        from backend.studio.mlh915 import mock_profile
        code_profile = mock_profile(descriptor.project_id,descriptor.taxonomy_id)
        profile_label = f"mlH915 / {code_profile}" if code_profile else "Исторический профиль"
        self.taxonomy_state.setText(
            f"Проект: {descriptor.project_id} | {snapshot['displayName']} | {profile_label} | v{descriptor.version} | SHA-256 {descriptor.sha256}")
        self.refresh_taxonomy_view()

    def download_taxonomy(self):
        if self._job is not None:
            return
        def operation(control):
            control.progress("Получение и проверка классификатора MOCK…")
            descriptor, data = self.taxonomy_repository.current()
            control.publish()
            return descriptor, self.taxonomy_cache.store(descriptor, data)
        def success(result):
            self._accept_taxonomy(*result)
            self.open_page(self.taxonomy_page)
        self.start_job("MOCK taxonomy…", operation, success, cancellable=False)

    def open_cached_taxonomy(self):
        if self._job is not None:
            return
        try:
            descriptor, _ = self.taxonomy_repository.current()
            self._accept_taxonomy(descriptor, self.taxonomy_cache.load(descriptor))
        except Exception as exc:
            self.project_taxonomy = None
            self.taxonomy_descriptor = None
            self.taxonomy_state.setText("Снимок недоступен / не прошёл проверку")
            self.refresh_taxonomy_view()
            self.show_error(exc)

    def refresh_taxonomy_view(self, *_):
        self.taxonomy_tree.clear()
        self.taxonomy_detail.clear()
        if self.project_taxonomy is None:
            return
        categories = visible_categories(self.project_taxonomy, self.taxonomy_search.text())
        by_id = {c["categoryId"]: c for c in categories}
        items = {}
        for c in categories:
            item = QTreeWidgetItem([c["name"], c["code"], c["scope"],
                                    str(c["cocoId"]) if c["cocoId"] is not None else "—",
                                    category_status(c)])
            item.setData(0, Qt.ItemDataRole.UserRole, c)
            items[c["categoryId"]] = item
        for identifier, item in items.items():
            parent = by_id[identifier]["parentId"]
            if parent is None:
                self.taxonomy_tree.addTopLevelItem(item)
            else:
                items[parent].addChild(item)
        self.taxonomy_tree.expandAll()

    def show_taxonomy_detail(self, current, previous):
        if current is None:
            self.taxonomy_detail.clear()
            return
        category = current.data(0, Qt.ItemDataRole.UserRole)
        key = category["categoryId"]
        guide = self.project_taxonomy.get("annotationGuidelines",{}).get(key)
        attrs = [d for d in self.project_taxonomy["attributeDefinitions"] if key in d["categoryIds"]]
        detail = f"{category_label(category)} | {category_status(category)} | {category['description'] or 'Описание не задано'}"
        if guide:
            detail += "\\n" + "\\n".join(f"{k}: {v}" for k,v in guide.items())
        if attrs:
            detail += "\\nАтрибуты: " + ", ".join(d["name"] + (" *" if d["required"] else "") for d in attrs)
        self.taxonomy_detail.setText(detail.replace("\\n","\n"))

    def _build_workspace(self):
        layout = QVBoxLayout(self.workspace_page)
        layout.addWidget(self._heading("Локальные материалы"))
        self.workspace_query = QLineEdit()
        self.workspace_query.setPlaceholderText("Имя, ID, группа или статус")
        layout.addWidget(self.workspace_query)
        self.workspace_filter = QComboBox()
        for name, code in (("Все материалы","ALL"),("Черновики","DRAFT"),("Подтверждено локально","APPROVED"),
                           ("Без классификатора","UNBOUND"),("Требуют миграции","STALE")):
            self.workspace_filter.addItem(name,code)
        layout.addWidget(self.workspace_filter)
        self.workspace_items = QListWidget()
        self.workspace_items.setIconSize(QSize(100,72))
        self.workspace_items.setWordWrap(True)
        self.workspace_items.itemDoubleClicked.connect(self.open_workspace_item)
        layout.addWidget(self.workspace_items)
        button = QPushButton("Открыть выбранную ревизию в редакторе")
        button.clicked.connect(lambda: self.open_workspace_item(self.workspace_items.currentItem()))
        layout.addWidget(button)
        bind = QPushButton("Привязать классификатор / изменить метки материала")
        bind.clicked.connect(self.bind_workspace_material)
        layout.addWidget(bind)
        attributes = QPushButton("Атрибуты материала / объектов · сохранённая ревизия")
        attributes.clicked.connect(self.workspace_attributes)
        layout.addWidget(attributes)
        quality = QPushButton("Оценить качество выбранного изображения")
        quality.clicked.connect(self.workspace_quality)
        layout.addWidget(quality)
        frames = QPushButton("Оценить кандидатов кадров выбранного видео")
        frames.clicked.connect(self.workspace_video_curation)
        layout.addWidget(frames)
        navigation = QHBoxLayout()
        previous = QPushButton("Назад")
        previous.clicked.connect(lambda: self.workspace_move(-1))
        following = QPushButton("Далее")
        following.clicked.connect(lambda: self.workspace_move(1))
        self.workspace_count = QLabel()
        navigation.addWidget(previous)
        navigation.addWidget(self.workspace_count,1)
        navigation.addWidget(following)
        layout.addLayout(navigation)
        self.workspace_offset = 0
        self.workspace_query.textChanged.connect(self.workspace_reset)
        self.workspace_filter.currentIndexChanged.connect(self.workspace_reset)

    def saved_target_current(self,context,target):
        """Validate a saved target without requiring it to be the active editor asset."""
        from desktop.smart_contour_ui import editor_context
        reason=self._managed_keypoint_legacy_reason(target["id"])
        if reason:
            self.status.setText(reason)
            return False
        if (editor_context(self)!=context[0] or self.asset!=context[1]
                or self._job is not None or self.dirty or self.canvas.has_unfinished_geometry()
                or self.draft_changed()
                or self.studio.get_asset(target["id"])!=target):
            self.status.setText("Контекст подтверждения изменился. Операция отменена.")
            return False
        return True

    def workspace_attributes(self):
        item = self.workspace_items.currentItem()
        if item is None or self._job is not None:
            return
        if self.dirty or self.canvas.has_unfinished_geometry():
            QMessageBox.warning(self,"Атрибуты","Сохраните или отмените изменения в редакторе.")
            return
        identifier = item.data(Qt.ItemDataRole.UserRole)
        try:
            reason=self._managed_keypoint_legacy_reason(identifier)
            if reason:raise ValueError(reason)
            studio=self.studio
            context=self.saved_modal_context()
            target=studio.get_asset(identifier)
            from backend.studio.cv2d_revision_draft import runtime_geometry_state
            _,_,present=runtime_geometry_state(studio,self.session,self.authority,
                                               identifier,target["revision"],include_presence=True)
            data = studio.semantic_attributes(identifier)
            if data["revision"]!=target["revision"]:
                raise ValueError("Ревизия материала изменилась")
            snapshot = data["snapshot"]
            active,_ = self.taxonomy_repository.current()
            bound = studio.material_binding(identifier)
            def current():
                if not self.saved_target_current(context,target):return False
                selected=self.workspace_items.currentItem()
                if (selected is None or selected.data(Qt.ItemDataRole.UserRole)!=identifier
                        or self.taxonomy_repository.current()[0]!=active
                        or studio.material_binding(identifier)!=bound
                        or studio.semantic_attributes(identifier)!=data):
                    self.status.setText("Контекст атрибутов изменился. Операция отменена.")
                    return False
                return True
            if bound is None or bound["sha"] != active.sha256:
                raise ValueError("TAXONOMY_VERSION_CONFLICT: сначала выполните миграцию")
            targets = [("MATERIAL",None,data["labels"],"Материал целиком")]
            classes = {c["categoryId"]: c for c in snapshot["categories"]}
            targets += [("INSTANCE",o["id"],[o["categoryId"]],f"Объект {o['id']} · {category_label(classes[o['categoryId']])}") for o in data["objects"]]
            targets = [t for t in targets if typed_attributes.applicable(snapshot,t[0],t[2])]
            if not targets:
                raise ValueError("Нет применимых атрибутов в сохранённой ревизии")
            choice,ok = QInputDialog.getItem(self,"Атрибуты","Выберите материал или объект",
                                            [t[3] for t in targets],0,False)
            if not ok or not current():
                return
            scope,key,categories,_ = next(t for t in targets if t[3]==choice)
            # The saved snapshot must remain unchanged for the final context check.
            import copy
            payload = copy.deepcopy(data["values"])
            values = payload["material"] if scope=="MATERIAL" else payload["instances"].get(key,{})
            dialog = QDialog(self)
            dialog.setWindowTitle(f"Атрибуты · rev {data['revision']} · {choice}")
            layout = QVBoxLayout(dialog)
            note = QLabel("Сохранение создаёт новую ревизию DRAFT. Пустое поле = не указано; обязательные поля проверяются QC. После изменения геометрии значения объекта требуют повторного ввода.")
            note.setWordWrap(True)
            layout.addWidget(note)
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            body = QWidget()
            form = QFormLayout(body)
            fields = []
            for d in typed_attributes.applicable(snapshot,scope,categories):
                attr = d["attributeId"]
                kind = d["type"]
                old = values.get(attr)
                if kind in ("ENUM","BOOL"):
                    field = QComboBox()
                    field.addItem("— не указано —",None)
                    options = d["constraints"]["options"] if kind=="ENUM" else [True,False]
                    for option in options:
                        field.addItem(str(option) if kind=="ENUM" else ("Да" if option else "Нет"),option)
                    field.setCurrentIndex(next((i for i in range(field.count()) if type(field.itemData(i)) is type(old) and field.itemData(i)==old),0))
                else:
                    field = QLineEdit("" if old is None else str(old))
                    field.setMaxLength(d["constraints"].get("maxLength",64))
                    if kind in ("INT","DECIMAL"):
                        field.setPlaceholderText(f"{d['constraints']['min']} … {d['constraints']['max']}")
                form.addRow(d["name"] + (" *" if d["required"] else ""),field)
                fields.append((d,field))
            scroll.setWidget(body)
            layout.addWidget(scroll)
            save = QPushButton("Сохранить новую ревизию")
            save.clicked.connect(dialog.accept)
            layout.addWidget(save)
            cancel = QPushButton("Отмена")
            cancel.clicked.connect(dialog.reject)
            layout.addWidget(cancel)
            dialog.resize(680,520)
            if dialog.exec()!=QDialog.DialogCode.Accepted or not current():
                return
            result = {}
            for d,field in fields:
                kind = d["type"]
                value = field.currentData() if kind in ("ENUM","BOOL") else field.text().strip()
                if value is None or (isinstance(value,str) and not value):
                    continue
                if kind=="INT": value = int(value)
                if kind=="DECIMAL": value = float(value)
                result[d["attributeId"]] = value
            if scope=="MATERIAL":
                payload["material"] = result
            else:
                payload["instances"][key] = result
            if present:
                self._versioned_saved_mutation(target,current,("ATTRIBUTES",payload),"Атрибуты")
                return
            saved=studio.set_semantic_attributes(identifier,data["revision"],payload)
            if self.asset and self.asset["id"]==identifier:
                if not self.reload_published_asset(saved):return
            try:
                self.refresh_workspace()
            except Exception as exc:
                self.show_error(f"Запись завершена (ревизия {saved['revision']}), но обновление workspace не удалось: {exc}")
                return
            self.status.setText(f"Атрибуты сохранены (ревизия {saved['revision']}).")
        except Exception as exc:
            self.show_error(exc)

    def workspace_quality(self):
        item = self.workspace_items.currentItem()
        if item is None or self._job is not None:
            return
        identifier = item.data(Qt.ItemDataRole.UserRole)
        def operation(control):
            control.progress("Оценка качества исходника…")
            return measure(self.studio.get_image(identifier))
        def success(report):
            self.show_curation_report("Качество изображения · рекомендации", report)
        self.start_job("Image quality…",operation,success)

    def workspace_video_curation(self):
        item = self.workspace_items.currentItem()
        if item is None or self._job is not None:
            return
        identifier = item.data(Qt.ItemDataRole.UserRole)
        def operation(control):
            with transaction(self.studio.db_path) as db:
                rows = db.execute("""SELECT f.asset_id,f.decoded_index,f.metadata_json
                    FROM video_frames f JOIN video_sources v ON v.id=f.video_id
                    WHERE v.project_id=? AND f.video_id=(SELECT video_id FROM video_frames WHERE asset_id=?)
                    ORDER BY f.decoded_index""",(PROJECT_ID,identifier)).fetchall()
            if not rows:
                raise ValueError("Выберите исходный кадр видео, не производное изображение")
            items = []
            for i,row in enumerate(rows,1):
                control.checkpoint()
                control.progress(f"Кадр {i}/{len(rows)}")
                items.append((row["asset_id"],measure(self.studio.get_image(row["asset_id"]))))
            results = suggest_frames(items)
            for result,row in zip(results,rows):
                result["decodedIndex"] = row["decoded_index"]
                result["frameProvenance"] = json.loads(row["metadata_json"])
            return results
        def success(report):
            self.show_curation_report("Video curation · рекомендации", report)
        self.start_job("Video curation…",operation,success)

    def show_curation_report(self, title, report):
        dialog = QDialog(self)
        dialog.setWindowTitle(title)
        layout = QVBoxLayout(dialog)
        note = QLabel("Эвристики, не экспертный QC. Ничего не удаляется и не исключается из датасета автоматически.")
        note.setWordWrap(True)
        layout.addWidget(note)
        view = QPlainTextEdit()
        view.setReadOnly(True)
        view.setPlainText(json.dumps(report,ensure_ascii=False,indent=2))
        layout.addWidget(view)
        dialog.resize(880,650)
        dialog.exec()

    def workspace_reset(self, *_):
        self.workspace_offset = 0
        self.refresh_workspace()

    def workspace_move(self, delta):
        self.workspace_offset = max(0,self.workspace_offset + delta*24)
        self.refresh_workspace()

    def refresh_workspace(self):
        active, _ = self.taxonomy_repository.current()
        selected = self.workspace_items.currentItem()
        selected_id = selected.data(Qt.ItemDataRole.UserRole) if selected else None
        query = self.workspace_query.text().strip().casefold()
        mode = self.workspace_filter.currentData()
        matches = []
        for asset in self.studio.list_asset_metadata():
            bound = self.studio.material_binding(asset["id"])
            state = ("BOUND" if bound["sha"] == active.sha256 else "STALE") if bound else "UNBOUND"
            if mode not in ("ALL",state,asset["status"]):
                continue
            label = f"{asset['name']} | {asset['width']}×{asset['height']} | {asset['status']} | rev {asset['revision']} | {state}"
            if bound:
                label += f" {bound['taxonomy_id']} v{bound['version']}"
            if query not in (label + " " + asset["id"] + " " + asset["groupId"]).casefold():
                continue
            matches.append((asset,label))
        self.workspace_offset = min(self.workspace_offset, max(0,(len(matches)-1)//24*24))
        self.workspace_items.clear()
        for asset,label in matches[self.workspace_offset:self.workspace_offset+24]:
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole,asset["id"])
            try:
                from PIL import Image
                with Image.open(io.BytesIO(self.studio.get_image(asset["id"]))) as source:
                    source.thumbnail((100,72))
                    rgba = source.convert("RGBA")
                    preview = QImage(rgba.tobytes(),rgba.width,rgba.height,rgba.width*4,
                                     QImage.Format.Format_RGBA8888).copy()
                    item.setIcon(QIcon(QPixmap.fromImage(preview)))
            except Exception as exc:
                item.setText(label + " | PREVIEW ERROR")
                item.setToolTip(str(exc))
            self.workspace_items.addItem(item)
            if asset["id"] == selected_id:
                self.workspace_items.setCurrentItem(item)
        self.workspace_count.setText(f"{self.workspace_offset+1 if matches else 0}–{min(self.workspace_offset+24,len(matches))} / {len(matches)}")

    def bind_workspace_material(self):
        item = self.workspace_items.currentItem()
        if item is None or self._job is not None:
            return
        if self.dirty or self.canvas.has_unfinished_geometry():
            QMessageBox.warning(self,"Классификатор","Сохраните или отмените изменения в редакторе.")
            return
        if self.project_taxonomy is None or self.taxonomy_descriptor is None:
            QMessageBox.warning(self, "Классификатор", "Сначала загрузите проверенный классификатор проекта.")
            return
        identifier = item.data(Qt.ItemDataRole.UserRole)
        try:
            reason=self._managed_keypoint_legacy_reason(identifier)
            if reason:raise ValueError(reason)
            studio,cache,descriptor=self.studio,self.taxonomy_cache,self.taxonomy_descriptor
            context=self.saved_modal_context()
            current, _ = self.taxonomy_repository.current()
            if descriptor != current:
                raise ValueError("TAXONOMY_VERSION_CONFLICT: обновите классификатор проекта")
            asset = studio.get_asset(identifier)
            bound = studio.material_binding(identifier)
            migration = bool(bound and bound["sha"] != descriptor.sha256)
            from backend.studio.db import transaction,has_geometry_intent
            with transaction(studio.db_path) as db:
                intent_present=has_geometry_intent(db,identifier)
            if intent_present:
                from backend.studio.cv2d_revision_draft import runtime_geometry_state
                runtime_geometry_state(studio,self.session,self.authority,identifier,
                                       asset["revision"],include_presence=True)
            existing = set(json.loads(bound["material_json"])) if bound and not migration else set()
            dialog = QDialog(self)
            dialog.setWindowTitle("Классификация материала")
            layout = QVBoxLayout(dialog)
            layout.addWidget(QLabel("Выберите метки всего материала; классы отдельных объектов независимы."))
            search = QLineEdit()
            search.setPlaceholderText("Поиск по коду или названию")
            layout.addWidget(search)
            choices = QListWidget()
            for category in self.project_taxonomy["categories"]:
                if category["active"] and category["assignable"] and category["scope"] in ("MATERIAL", "BOTH"):
                    row = QListWidgetItem(category_label(category))
                    row.setData(Qt.ItemDataRole.UserRole, category["categoryId"])
                    row.setFlags(row.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                    row.setCheckState(Qt.CheckState.Checked if category["categoryId"] in existing else Qt.CheckState.Unchecked)
                    choices.addItem(row)
            layout.addWidget(choices)
            def filter_choices(query):
                for index in range(choices.count()):
                    row = choices.item(index)
                    row.setHidden(query.strip().casefold() not in row.text().casefold())
            search.textChanged.connect(filter_choices)
            selectors = {}
            if migration:
                layout.addWidget(QLabel("Конфликт версии: явно сопоставьте каждый используемый класс. Будет создан новый черновик."))
                old_snapshot = self.studio.pinned_taxonomy_for(identifier)
                old_categories = {c["categoryId"]: c for c in old_snapshot["categories"]}
                for old_id in sorted({o["categoryId"] for o in asset["objects"]}):
                    layout.addWidget(QLabel("Старый класс: " + category_label(old_categories[old_id])))
                    selector = QComboBox()
                    selector.addItem("Выберите новый класс", None)
                    for category in self.project_taxonomy["categories"]:
                        if category["active"] and category["assignable"] and category["scope"] in ("INSTANCE", "BOTH"):
                            selector.addItem(category_label(category), category["categoryId"])
                    layout.addWidget(selector)
                    selectors[old_id] = selector
            apply = QPushButton("Подтвердить (пустой выбор = не классифицирован)")
            apply.clicked.connect(dialog.accept)
            layout.addWidget(apply)
            cancel = QPushButton("Отмена")
            cancel.clicked.connect(dialog.reject)
            layout.addWidget(cancel)
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return
            if not self.saved_target_current(context,asset):return
            selected=self.workspace_items.currentItem()
            if (selected is None or selected.data(Qt.ItemDataRole.UserRole)!=identifier
                    or self.taxonomy_cache is not cache or self.taxonomy_repository.current()[0]!=descriptor
                    or studio.material_binding(identifier)!=bound):
                self.status.setText("Контекст классификации изменился. Операция отменена.")
                return
            labels = [choices.item(i).data(Qt.ItemDataRole.UserRole) for i in range(choices.count())
                      if choices.item(i).checkState() == Qt.CheckState.Checked]
            if intent_present:
                if not migration and labels==json.loads(bound["material_json"]):
                    self.status.setText("Классификация не изменилась.")
                    return
                mapping={key:selector.currentData() for key,selector in selectors.items()}
                def still_current():
                    selected=self.workspace_items.currentItem()
                    return (self.saved_target_current(context,asset)
                            and selected is not None and selected.data(Qt.ItemDataRole.UserRole)==identifier
                            and self.taxonomy_cache is cache and self.taxonomy_repository.current()[0]==descriptor
                            and studio.material_binding(identifier)==bound)
                mutation=("REBIND",(labels,mapping)) if migration else ("CLASSIFICATION",labels)
                self._versioned_saved_mutation(asset,still_current,mutation,"Классификация материала",
                                               taxonomy_cache=cache)
                return
            if migration:
                mapping = {key: selector.currentData() for key, selector in selectors.items()}
                studio.rebind_project_taxonomy(cache,descriptor,identifier,asset["revision"],labels,mapping)
            elif bound:
                studio.set_material_categories(cache,identifier,asset["revision"],labels)
            else:
                studio.bind_project_taxonomy(cache,descriptor,identifier,labels)
            # The initial binding returns a binding record, not an asset/revision.
            # All three branches have committed when control reaches this point.
            try:
                self.load_asset(identifier)
            except Exception as exc:
                self.recover_published_asset("классификация материала",exc)
                return
            self.open_page(self.editor_page)
            self.status.setText("Классификация материала сохранена.")
        except Exception as exc:
            self.show_error(exc)

    def open_workspace_item(self, item):
        if item is None or self._job is not None or not self.confirm_discard():
            return
        self.open_page(self.editor_page)
        self.load_asset(item.data(Qt.ItemDataRole.UserRole))

    def _build_qc(self):
        layout = QVBoxLayout(self.qc_page)
        layout.addWidget(self._heading("QC · предварительная проверка сохранённой ревизии"))
        note = QLabel("Проверка canonical, COCO-геометрии и происхождения. Не полная серверная приёмка.")
        note.setWordWrap(True)
        layout.addWidget(note)
        self.qc_items = QListWidget()
        layout.addWidget(self.qc_items)
        self.qc_checks = QListWidget()
        layout.addWidget(self.qc_checks)
        button = QPushButton("Проверить выбранную сохранённую ревизию")
        button.clicked.connect(self.run_qc)
        layout.addWidget(button)
        task=QPushButton("Universal2D · задача и Preview")
        task.setObjectName("cv2d_task_preview")
        task.clicked.connect(self.open_cv2d_task)
        layout.addWidget(task)
        self.qc_items.currentItemChanged.connect(lambda *_: self.qc_checks.clear())

    def open_editor_task(self):
        if self.asset is not None and self.editor_task_btn.isEnabled():
            self.open_task_evidence(self.asset["id"],self.asset["revision"])

    def open_cv2d_task(self):
        item=self.qc_items.currentItem()
        if item is None or self._job is not None:return
        self.open_task_evidence(*item.data(Qt.ItemDataRole.UserRole))

    def toggle_iste_protect(self,checked):
        from desktop.iste_ui import enable_protect
        try:
            if checked:
                if enable_protect(self) is not None:
                    self.status.setText("ISTE Protect включён для текущей ревизии. Новые контуры и кисть автоматически ограничиваются чужими территориями.")
            elif self.canvas.iste_guard is not None:
                if self.dirty or self.canvas.has_unfinished_geometry():
                    raise ValueError("ISTE: сохраните или отмените черновик перед отключением режима")
                self.canvas.iste_guard=None
                self.status.setText("ISTE Protect выключен")
        except Exception as exc:self.show_error(exc)
        finally:self.update_state()

    def open_iste_candidate(self):
        from desktop import iste_ui
        iste_ui.run(self)

    def _read_geometry_state(self,asset):
        from backend.studio.cv2d_revision_draft import runtime_geometry_state
        version,claims,present=runtime_geometry_state(self.studio,self.session,self.authority,
                                              asset["id"],asset["revision"],include_presence=True)
        # Re-edit is candidate-only and requires explicit Protect for v9.
        # UNKNOWN identity outputs and unsupported materials remain read-only.
        required=version==9 and present
        reason=""
        if asset["status"]!="DRAFT":
            reason="Для редактирования нужен черновик. Статус материала — "+asset["status"]
        elif asset["kind"]!="CANONICAL_IMAGE" or asset["operation"] not in (None,"PREPARE"):
            reason="Выберите исходное или подготовленное изображение."
        elif version not in (8,9):
            reason=f"SQLite v{version} не поддерживает версионный Geometry Intent."
        elif asset["revision"]<=0:
            reason="Сначала сохраните первую ревизию черновика."
        elif not self._intent_source_eligible(asset):
            reason="Выберите исходный PNG, JPEG или видеокадр без родительской ревизии."
        elif required and any(claims.get(o["id"],{}).get("intent")!="REGION_CONTOUR"
                              for o in asset["objects"]):
            reason="Для ISTE v9 нужны подтверждённые контуры REGION_CONTOUR у всех объектов."
        return not reason,claims,present,required,version,reason

    def _intent_source_eligible(self,asset):
        from backend.studio.db import transaction
        with transaction(self.studio.db_path) as db:
            source=self.studio._asset(db,asset["id"])
            self.studio._expect(db,source,asset["revision"])
            return (source["parent_revision"] is None and
                    source["source_format"] in ("PNG","JPEG","VIDEO_FRAME"))

    @staticmethod
    def _complete_intent_claims(objects,claims):
        # Unknown is explicit absence of a known origin, not shape inference.
        return {o["id"]:copy.deepcopy(claims.get(o["id"],
                {"intent":"UNKNOWN","sourceTool":"UNKNOWN"})) for o in objects}

    def _versioned_semantic_available(self):
        return self.canvas.intent_enabled

    def _versioned_saved_mutation(self,target,current,mutation,label,*,taxonomy_cache=None):
        if self.canvas.iste_guard is not None or self.canvas.iste_chain_required:
            raise ValueError("ISTE: отдельная сохранённая мутация недоступна в режиме Protect / v9")
        from backend.studio.cv2d_policy_authority import list_current
        from backend.studio.cv2d_revision_draft import save_runtime_semantic_draft
        from desktop.cv2d_task_dialog import TaskFactsDialog
        studio,session,authority=self.studio,self.session,self.authority
        if not current():return
        policies=list_current(authority,session)
        if not policies:raise ValueError("Нет опубликованных Task Policies")
        dialog=TaskFactsDialog(policies,self)
        dialog.geometry_intent_option.hide()
        dialog.ok.setText("Сохранить новую ревизию")
        if dialog.exec()!=QDialog.DialogCode.Accepted:return
        claims=dialog.claims()
        if not current():return
        frozen=copy.deepcopy(mutation)
        def persist(control):
            return save_runtime_semantic_draft(studio,session,authority,target["id"],target["revision"],
                claims,mutation=frozen,checkpoint=control.checkpoint,before_commit=control.publish,
                taxonomy_cache=taxonomy_cache)
        def saved(result):
            asset=result["asset"]
            if self.asset and self.asset["id"]==asset["id"]:
                if not self.reload_published_asset(asset):return
            try:self.refresh_workspace()
            except Exception as exc:
                self.show_error(f"Запись завершена (ревизия {asset['revision']}), но обновление workspace не удалось: {exc}")
                return
            self.status.setText(f"{label}: новая ревизия {asset['revision']} сохранена. Не допущено к отправке.")
        self.start_job("Universal2D · "+label+"…",persist,saved)

    def accept_ai(self):
        if self.canvas.iste_guard is not None:
            return self.open_iste_candidate()
        if not self.canvas.saved_intent_present:return super().accept_ai()
        if not self.can_accept_ai() or not self.ai_accept.isEnabled():return
        from backend.studio.segmentation import Prompts
        try:
            target=copy.deepcopy(self.asset)
            context=self.saved_modal_context()
            proposal=self.ai_proposal
            request=self.ai_request_context()
            roi=copy.deepcopy(self.ai_roi_evidence)
            prompts=Prompts(tuple(self.canvas.ai_points),self.canvas.ai_box)
            source=self.sc_source
            def current():
                return (self.saved_modal_current(context) and self.can_accept_ai()
                        and self.ai_proposal==proposal and self.ai_request_context()==request
                        and self.ai_roi_evidence==roi)
            self._versioned_saved_mutation(target,current,("AI",(proposal,prompts,roi,source)),"AI Acceptance")
        except Exception as exc:self.show_error(exc)

    def mark_negative(self):
        if self.canvas.iste_guard is not None:
            self.show_error("ISTE: отрицательная ревизия требует выхода из режима Protect")
            return
        if not self.canvas.saved_intent_present:return super().mark_negative()
        if (not self.negative_btn.isEnabled() or self.asset is None or self._job is not None
                or self.canvas.objects or self.draft_changed() or self.canvas.has_unfinished_geometry()):return
        context=self.saved_modal_context()
        try:
            if QMessageBox.question(self,"Отрицательный пример","Подтверждаете отсутствие всех целевых объектов проекта?")!=QMessageBox.StandardButton.Yes:return
            self._versioned_saved_mutation(context[1],lambda:self.saved_modal_current(context) and not self.canvas.objects,
                                           ("NEGATIVE",None),"Negative")
        except Exception as exc:self.show_error(exc)

    def save(self):
        if self.keypoint_panel is None and self.asset is not None:
            reason=self._managed_keypoint_legacy_reason(self.asset["id"])
            if reason:
                self.status.setText(reason)
                return
        if self.keypoint_panel is not None or not self.canvas.intent_enabled:
            return super().save()
        if self.asset is None or self._job is not None or self.canvas.edit_block_reason or self.canvas.has_unfinished_geometry():
            return
        try:
            from backend.studio.cv2d_policy_authority import list_current
            from backend.studio.cv2d_revision_draft import save_runtime_geometry_draft
            from desktop.cv2d_task_dialog import TaskFactsDialog
            studio,session,authority=self.studio,self.session,self.authority
            target=copy.deepcopy(self.asset)
            context=editor_context(self)
            objects,mask,intent=copy.deepcopy(self.canvas._history_state())
            pending_ai=copy.deepcopy(self.canvas.iste_pending_ai)
            iste_guard=self.canvas.iste_guard
            iste_sha=None
            if self.canvas.iste_chain_required and (iste_guard is None or pending_ai is None
                    or pending_ai.get("schemaVersion")!="ISTE_OPERATION_CHAIN_CANDIDATE_1"):
                raise ValueError("ISTE_CHAIN_VERSIONED_SAVE_REQUIRED")
            if iste_guard is not None:
                iste_guard(objects,None,"SAVE")
                iste_sha=iste_guard.policy_sha
            policies=list_current(authority,session)
            if iste_sha is not None:
                # The selected Semantic Policy is the sole policy in an ISTE
                # revision's existing replay contract; unrelated profiles remain published.
                policies=[(sha,p) for sha,p in policies if sha==iste_sha]
            if not policies:raise ValueError("Нет актуальной Task Policy: откройте настройки ML Task Policy администратора классификатора.")
            dialog=TaskFactsDialog(policies,self)
            dialog.geometry_intent_option.hide()
            dialog.ok.setText("Сохранить Geometry + Intent")
            if dialog.exec()!=QDialog.DialogCode.Accepted:return
            claims=dialog.claims()
            if (self._job is not None or self.asset!=target or editor_context(self)!=context
                    or self.canvas.edit_block_reason or self.canvas.has_unfinished_geometry()
                    or self.canvas._history_state()!=(objects,mask,intent)
                    or self.canvas.iste_pending_ai!=pending_ai
                    or studio.get_asset(target["id"])!=target):
                raise ValueError("Контекст черновика изменился; сохранение отменено")
            if self.canvas.iste_guard is not iste_guard or (pending_ai is not None and iste_guard is None):
                raise ValueError("ISTE: изменился режим сохранения")
            if iste_guard is not None:
                iste_guard(objects,None,"SAVE")
                if len(claims)!=1 or claims[0][1]!=iste_sha:
                    raise ValueError("ISTE: сохранение требует текущую Semantic Policy")
            intent=self._complete_intent_claims(objects,intent)
            iste_kwargs={}
            if iste_sha is not None:
                iste_kwargs["iste_policy_sha"]=iste_sha
                if pending_ai is not None and pending_ai.get("schemaVersion")=="ISTE_OPERATION_CHAIN_CANDIDATE_1":
                    from backend.studio.training_class_mapping import canonical,digest
                    iste_guard.verify_chain(pending_ai,objects,intent)
                    raw=canonical(pending_ai)
                    iste_kwargs["iste_chain"]=(raw,digest(raw))
                else:
                    iste_kwargs["iste_pending"]=pending_ai
            def persist(control):
                return save_runtime_geometry_draft(studio,session,authority,target["id"],target["revision"],
                    objects,claims,intent,mask_operation=mask,
                    checkpoint=control.checkpoint,before_commit=control.publish,**iste_kwargs)
            def saved(result):
                if self.reload_published_asset(result["asset"]):
                    self.status.setText("Geometry + Intent + Task Evidence сохранены. Не допущено к отправке.")
            self.start_job("Universal2D · Geometry Intent Save…",persist,saved)
        except Exception as exc:
            self.show_error(exc)

    def augmentation_entry(self):
        if self.keypoint_panel is None and self.asset is not None and self._job is None:
            if self._managed_keypoint_legacy_reason(self.asset["id"]):
                return "OPEN_KEYPOINTS", "Открыть Keypoints и выполнить аугментацию с сохранением точек."
        return super().augmentation_entry()

    def open_augmentation(self):
        if self.augmentation_entry()[0]=="OPEN_KEYPOINTS":
            self.toggle_keypoints()
            if self.keypoint_panel is None:return
        super().open_augmentation()

    def open_coco_preview(self):
        if self.keypoint_panel is None and self.asset is not None and self._job is None:
            if self._managed_keypoint_legacy_reason(self.asset["id"]):
                self.toggle_keypoints()
                if self.keypoint_panel is None:return
        if self.keypoint_panel is not None:
            button=self.keypoint_panel.coco_preview
            if self._job is None and button.isEnabled():button.click()
            return
        from backend.studio.db import preview_readonly_scope
        with preview_readonly_scope():
            self._open_coco_preview_readonly()

    def _open_coco_preview_readonly(self):
        """Read-only local fragment; never claim dataset-wide export parity."""
        try:
            from backend.studio.coco_export_preview import preview_image
            from backend.studio.taxonomy import catalog
            from contextlib import contextmanager
            from pathlib import Path
            import sqlite3
            from backend.studio.db import _check_runtime_schema
            from desktop.smart_contour_ui import editor_context

            @contextmanager
            def readonly(path):
                path = Path(path)
                db = sqlite3.connect(path.absolute().as_uri() + "?mode=ro",
                                     uri=True, timeout=10, isolation_level=None)
                try:
                    db.row_factory = sqlite3.Row
                    db.execute("PRAGMA query_only=ON")
                    db.execute("BEGIN")
                    _check_runtime_schema(db, path.name)
                    yield db
                finally:
                    db.close()
            if self.asset is None:
                raise ValueError("Выберите изображение.")
            if self._job is not None or self.canvas.has_unfinished_geometry():
                raise ValueError("Завершите текущую операцию редактора.")
            if self.canvas.edit_block_reason:
                raise ValueError(self.canvas.edit_block_reason)
            from backend.studio.semantic_binding import binding, snapshot_for, instance_rows
            from backend.studio.cv2d_policy_authority import verify_policy
            from backend.studio.project_taxonomy import TaxonomyAuthority

            def list_current(authority,session):
                """Only current, authorized policies for the current project taxonomy."""
                with readonly(authority.db) as db:
                    authority.check_member(session,db)
                    active=TaxonomyAuthority.current_row(db,session.project_id)
                    d,t=TaxonomyAuthority._verified(db,session.project_id,active["sha"])
                    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='cv2d_policy_current'").fetchone() is None:
                        return []
                    rows=db.execute("""SELECT v.sha,v.payload FROM cv2d_policy_current c
                        JOIN cv2d_policy_versions v ON v.project=c.project AND v.sha=c.sha
                        WHERE c.project=? AND v.taxonomy_sha=? ORDER BY c.profile,c.domain""",
                        (session.project_id,d.sha256)).fetchall()
                    return [(row["sha"],verify_policy(row["payload"],row["sha"],d,t)) for row in rows]

            def current_taxonomy():
                with readonly(self.authority.db) as db:
                    self.authority.check_member(self.session, db)
                    row = TaxonomyAuthority.current_row(db, self.session.project_id)
                    return TaxonomyAuthority._verified(db, self.session.project_id, row['sha'])
            asset = {key: self.asset[key] for key in ("id", "width", "height")}
            objects = copy.deepcopy(self.canvas.objects)
            with readonly(self.studio.db_path) as db:
                bound = binding(db, asset["id"])
                categories = catalog(db) if bound is None else instance_rows(snapshot_for(db, bound))
            target = copy.deepcopy(self.asset)
            context = editor_context(self)
            dirty = self.dirty
            # Stream history fingerprints instead of duplicating the undo/redo
            # stacks. JSON chunks are consumed immediately, not joined.
            import hashlib
            def history_fingerprint(stack):
                digest = hashlib.sha256()
                encoder = json.JSONEncoder(sort_keys=True, ensure_ascii=True,
                                           allow_nan=False, separators=(",", ":"))
                for entry in stack:
                    for chunk in encoder.iterencode(entry):
                        digest.update(chunk.encode("ascii"))
                    digest.update(b"\x00")
                return len(stack), digest.digest()
            undo = history_fingerprint(self.canvas._undo)
            redo = history_fingerprint(self.canvas._redo)
            history = copy.deepcopy(self.canvas._history_state())
            pending = copy.deepcopy(self.canvas.iste_pending_ai)
            chain_required = self.canvas.iste_chain_required
            guard = self.canvas.iste_guard
            policies = list_current(self.authority, self.session) if bound is not None else []
            if guard is not None:
                guard(objects, None, "SAVE")
                policies = [(sha, policy) for sha, policy in policies if sha == guard.policy_sha]
                if not policies:
                    raise ValueError("ISTE: текущая Semantic Policy недоступна.")
            policy_note = "Политика не выбрана; только геометрический фрагмент."
            if policies:
                labels = [f"{p['taskProfile']} · {p['domain']} · {sha[:12]}" for sha, p in policies]
                selected, accepted = QInputDialog.getItem(
                    self, "ML Task Policy", "Выберите профиль предпросмотра:",
                    labels, 0, False)
                if not accepted:
                    return
                sha, policy = policies[labels.index(selected)]
                profile = policy["taskProfile"]
                if profile in ("OBJECT_DETECTION", "INSTANCE_SEGMENTATION"):
                    limitation = "Геометрический COCO-фрагмент; профильные факты и допуск не проверены."
                else:
                    limitation = "Стандартный COCO не представляет полный контракт этого профиля; показана только исходная геометрия."
                policy_note = f"{profile} · {policy['domain']} · {sha}\\n{limitation}"
                if self.asset is None or self.asset["id"] != asset["id"] or self.canvas.objects != objects:
                    raise ValueError("Контекст редактора изменился; повторите предпросмотр.")
                if (sha, policy) not in list_current(self.authority, self.session):
                    raise ValueError("Task Policy изменилась; повторите предпросмотр.")

            def prospective_context(studio,db,session,authority,identifier,expected,descriptor,taxonomy,objects):
                from backend.studio.geometry import validate_objects
                from backend.studio.images import digest, import_image
                from backend.studio.source_local import resolve, raw_bytes
                from backend.studio.source_groups import group_for
                from backend.studio.training_class_mapping import canonical, require
                from backend.studio.cv2d_revision_draft import _saved_fields
                scope=studio.project_scope(db)
                require(scope is not None and (scope["project_id"],scope["user_id"])==(session.project_id,session.user_id),"CV2D_WORKSPACE_SCOPE")
                asset=studio._asset(db,identifier)
                rev=studio._expect(db,asset,expected)
                require(rev is None or rev["status"]=="DRAFT","CV2D_CURRENT_DRAFT_REQUIRED")
                require(asset["kind"]=="CANONICAL_IMAGE" and asset["parent_revision"] is None and asset["operation"] in (None,"PREPARE") and asset["source_format"] in ("PNG","JPEG","VIDEO_FRAME"),"CV2D_UNSUPPORTED_SOURCE_LINEAGE")
                source=resolve(db,asset,session) if asset["parent_id"] is None and asset["source_format"]!="VIDEO_FRAME" else None
                if source is not None:
                    require(source is not None,"CV2D_REGISTERED_LOCAL_SOURCE_REQUIRED")
                    remote=authority._source(session,source["source_id"],source["version"])
                    original=raw_bytes(authority,session,remote)
                    require(original==asset["source_blob"] and digest(original)==asset["source_sha"]==
                            remote.sha256,"CV2D_SOURCE_BYTES_MISMATCH")
                    decoded=import_image(original)
                    require(decoded["sourceFormat"]==asset["source_format"],"CV2D_SOURCE_FORMAT_MISMATCH")
                    require(digest(asset["canonical_blob"])==asset["canonical_sha"]==
                            decoded["canonicalSha256"] and asset["canonical_blob"]==decoded["canonical"]
                            and (asset["width"],asset["height"])==(decoded["width"],decoded["height"]),
                            "CV2D_CANONICAL_BYTES_MISMATCH")
                    group=group_for(authority,session,remote)
                    provenance=canonical({"schemaVersion":"CV2D_LOCAL_ROOT_PROVENANCE_1",
                        "projectId":session.project_id,"userId":session.user_id,
                        "imageId":identifier,"sourceId":remote.id,"sourceVersion":remote.version,
                        "sourceOrigin":"LOCAL_IMAGE","sourceSha256":remote.sha256,
                        "imageSha256":asset["canonical_sha"],"groupId":group})
                else:
                    from backend.studio.cv2d_source_provenance import collect_extended
                    remote,source=collect_extended(db,asset,session,authority)
                    group=source["groupId"]
                    provenance=canonical(source)
                pinned=binding(db,identifier)
                require(pinned is not None,"CV2D_CURRENT_TAXONOMY_REQUIRED")
                labels=json.loads(pinned["material_json"])
                objects=validate_objects(objects,asset["width"],asset["height"],{row["id"] for row in instance_rows(snapshot_for(db,pinned))})
                attributes={"material":{},"instances":{}}
                disposition="ANNOTATED" if objects else "UNLABELED"
                if rev is not None:
                    old_pin,old_objects,old_labels,old_attrs,old_disposition=_saved_fields(db,identifier,rev)
                    if old_pin["sha"]==pinned["sha"]:
                        if old_labels==labels:
                            attributes["material"]=old_attrs["material"]
                        by_id={obj["id"]:obj for obj in old_objects}
                        attributes["instances"]={obj["id"]:old_attrs["instances"][obj["id"]] for obj in objects if by_id.get(obj["id"])==obj and obj["id"] in old_attrs["instances"]}
                        if objects==old_objects and self.canvas.intent_enabled:
                            disposition=old_disposition
                require((pinned["project_id"],pinned["taxonomy_id"],pinned["version"],pinned["sha"])==
                        (descriptor.project_id,descriptor.taxonomy_id,descriptor.version,descriptor.sha256),
                        "CV2D_CURRENT_TAXONOMY_REQUIRED")
                cached=db.execute("""SELECT payload FROM project_taxonomy_snapshots
                    WHERE project_id=? AND taxonomy_id=? AND version=?""",
                    (descriptor.project_id,descriptor.taxonomy_id,descriptor.version)).fetchone()
                require(cached is not None and cached[0]==taxonomy,"CV2D_TAXONOMY_BYTES_MISMATCH")
                revision={"projectId":session.project_id,"userId":session.user_id,"imageId":identifier,
                    "annotationRevision":expected+1,"imageSha256":asset["canonical_sha"],
                    "taxonomySha256":descriptor.sha256,"width":asset["width"],"height":asset["height"],
                    "materialCategoryIds":labels,"objects":objects,"attributes":attributes,
                    "imageDisposition":disposition,
                    "sourceSha256":remote.sha256,"groupId":group,"provenanceSha256":digest(provenance),
                    "saraProvenanceSha256":None}
                return asset,revision,provenance

            projection = None
            evidence_note = "Task Evidence: политика не выбрана."
            if bound is not None and policies:
                from desktop.cv2d_task_dialog import TaskFactsDialog
                from backend.studio.cv2d_revision_draft import _context, _scope, _policy_bundle
                from backend.studio.cv2d_policy_authority import verify_pins
                from backend.studio.cv2d_task_policy import build_evidence_set
                from backend.studio.project_taxonomy import TaxonomyAuthority
                facts_dialog = TaskFactsDialog([(sha, policy)], self)
                facts_dialog.geometry_intent_option.hide()
                facts_dialog.ok.setText("Проверить Task Evidence")
                if facts_dialog.exec() != QDialog.DialogCode.Accepted:
                    return
                claims = facts_dialog.claims()
                if self.asset is None or self.asset["id"] != asset["id"] or self.canvas.objects != objects:
                    raise ValueError("Контекст редактора изменился.")
                _scope(self.studio, self.session, self.authority)
                descriptor, taxonomy = current_taxonomy()
                bundle, frozen = _policy_bundle(claims)
                with readonly(self.authority.db) as db:
                    verify_pins(db, self.session.project_id, descriptor.sha256, bundle, current=True)
                with readonly(self.studio.db_path) as db:
                    _, revision, _ = prospective_context(self.studio, db, self.session, self.authority,
                                               asset["id"], self.asset["revision"], descriptor, taxonomy, objects)
                _, results = build_evidence_set(descriptor, taxonomy, revision, frozen)
                with readonly(self.authority.db) as db:
                    verify_pins(db, self.session.project_id, descriptor.sha256, bundle, current=True)
                if current_taxonomy() != (descriptor, taxonomy):
                    raise ValueError("Таксономия изменилась.")
                facts = frozen[0][2]
                outcome = results[sha]
                projection = {
                    "taskProfile": profile, "policySha256": sha,
                    "facts": facts, "validation": outcome,
                    "reviewVerified": False, "trainingEligible": False,
                    "prospectiveRevision": revision["annotationRevision"], "persisted": False,
                }
                if profile == "CLASSIFICATION":
                    projection["representation"] = "CLASS_STATES"
                    projection["limitation"] = "COCO instances не содержит полного контракта классификации."
                elif profile == "OBJECT_DETECTION":
                    projection["representation"] = "COCO_BBOX"
                elif profile == "INSTANCE_SEGMENTATION":
                    projection["representation"] = "COCO_POLYGON_OR_RLE"
                elif profile == "SEMANTIC_SEGMENTATION":
                    projection["representation"] = "SEMANTIC_COVERAGE_DIAGNOSTICS"
                    projection["limitation"] = "COCO instances не является semantic label map; background/ignore не кодируются."
                elif profile == "ANOMALY_DETECTION":
                    projection["representation"] = "ANOMALY_CONDITION_AND_PIXEL_TRUTH"
                    projection["limitation"] = "COCO instances не кодирует condition status и pixel truth."
                elif profile == "ORIENTED_BOUNDING_BOX":
                    projection["representation"] = "ORIENTED_BOX_DIAGNOSTICS"
                    projection["limitation"] = "Стандартный COCO bbox является AABB, а не OBB."
                    if outcome["status"] == "CANDIDATE_READY":
                        from backend.studio.cv2d_geometry import oriented_box
                        indices = {row["id"]: row["coco_id"] for row in categories}
                        projection["boxes"] = [
                            {"objectId": obj["id"], "geometry": oriented_box(
                                obj, asset["width"], asset["height"], indices)}
                            for obj in objects]
                else:
                    raise ValueError("Unsupported ML Task Profile: " + profile)
                evidence_note = "Prospective Task Evidence (не сохранён, не допущен): " + json.dumps(
                    projection, ensure_ascii=False, default=str, indent=2)
            if (editor_context(self) != context or self.dirty != dirty
                    or history_fingerprint(self.canvas._undo) != undo or history_fingerprint(self.canvas._redo) != redo
                    or self.asset != target or self.canvas._history_state() != history
                    or self.canvas.iste_pending_ai != pending
                    or self.canvas.iste_guard is not guard
                    or self.canvas.iste_chain_required != chain_required
                    or self._job is not None or self.canvas.has_unfinished_geometry()
                    or self.canvas.edit_block_reason):
                raise ValueError("ISTE: контекст предпросмотра изменился.")
            if pending is not None and guard is None:
                raise ValueError("ISTE: отсутствует Semantic Policy.")
            if guard is not None:
                from backend.studio.training_class_mapping import canonical, digest
                if not policies or sha != guard.policy_sha or (sha, policy) not in list_current(self.authority, self.session):
                    raise ValueError("ISTE: Semantic Policy изменилась.")
                guard(objects, None, "SAVE")
                if pending is not None and pending.get("schemaVersion") == "ISTE_OPERATION_CHAIN_CANDIDATE_1":
                    intent = self._complete_intent_claims(copy.deepcopy(objects), copy.deepcopy(history[2]))
                    guard.verify_chain(copy.deepcopy(pending), copy.deepcopy(objects), intent)
                    evidence_note += "\nISTE: кандидатная цепочка проверена; SHA256=" + digest(canonical(pending))
                elif chain_required:
                    raise ValueError("ISTE_CHAIN_VERSIONED_SAVE_REQUIRED")
                elif pending is not None:
                    evidence_note += "\nISTE: legacy evidence не квалифицировано."
                else:
                    evidence_note += "\nISTE: геометрический guard пройден; цепочка не подтверждена."
            elif chain_required:
                raise ValueError("ISTE_CHAIN_VERSIONED_SAVE_REQUIRED")
            else:
                evidence_note += "\nISTE: не активирован."
            with readonly(self.studio.db_path) as db:
                current_bound = binding(db, asset["id"])
                current_categories = (catalog(db) if current_bound is None
                                      else instance_rows(snapshot_for(db, current_bound)))
                if current_categories != categories or current_bound != bound:
                    raise ValueError("Таксономия изменилась; повторите предпросмотр.")
            if (editor_context(self) != context or self.dirty != dirty
                    or history_fingerprint(self.canvas._undo) != undo or history_fingerprint(self.canvas._redo) != redo
                    or self.asset != target or self.canvas._history_state() != history
                    or self.canvas.iste_pending_ai != pending):
                raise ValueError("Контекст редактора изменился; повторите предпросмотр.")
            result = preview_image(asset, objects, categories, image_id=1,
                                   first_annotation_id=1,
                                   image_path=f"images/{asset['id']}.png")
            if projection is not None and projection["taskProfile"] == "OBJECT_DETECTION":
                policy_note += "\nDetection: bbox; исходные COCO поля сохранены без преобразований."
            elif projection is not None and projection["taskProfile"] not in (
                    "OBJECT_DETECTION", "INSTANCE_SEGMENTATION"):
                policy_note += "\n" + projection["limitation"] + " JSON ниже — исходный геометрический фрагмент."
            policy_note += "\nРавенство ограничено одинаковым снимком, mapping, ID и путём; полный датасет не проверен."
            dialog = QDialog(self)
            dialog.setWindowTitle("Предпросмотр COCO")
            dialog.resize(800, 600)
            layout = QVBoxLayout(dialog)
            note = QLabel("MOCK-фрагмент текущей геометрии. ID локальны; не являются ID полного датасета. Не подтверждает Task Policy, ISTE Evidence или допуск к экспорту. Несохранённые изменения включены; неподтверждённые AI-предложения не включаются.")
            note.setText(note.text() + "\\nВыбранный контекст: " + policy_note + "\\nТаксономия: " + ("проектная" if bound is not None else "локальная"))
            note.setWordWrap(True)
            layout.addWidget(note)
            layout.addWidget(QLabel(f"Объектов: {result['statistics']['annotations']}"))
            view = QPlainTextEdit()
            view.setObjectName("coco_preview_json")
            view.setReadOnly(True)
            view.setPlainText(result["json"])
            layout.addWidget(view)
            evidence_view = QPlainTextEdit()
            evidence_view.setReadOnly(True)
            evidence_view.setObjectName("coco_preview_evidence")
            evidence_view.setPlainText(evidence_note)
            evidence_view.setMaximumHeight(140)
            layout.addWidget(evidence_view)
            copy_btn = QPushButton("Копировать JSON")
            copy_btn.clicked.connect(lambda: QApplication.clipboard().setText(result["json"]))
            layout.addWidget(copy_btn)
            close_btn = QPushButton("Закрыть")
            close_btn.clicked.connect(dialog.accept)
            layout.addWidget(close_btn)
            dialog.exec()
        except Exception as exc:
            self.show_error(exc)

    def open_task_evidence(self,identifier,revision):
        if self._job is not None:return
        if self.dirty or self.canvas.has_unfinished_geometry():
            QMessageBox.warning(self,"Universal2D","Сначала сохраните или завершите текущую операцию редактора.")
            return
        try:
            reason=self._managed_keypoint_legacy_reason(identifier)
            if reason:raise ValueError(reason)
            from backend.studio.cv2d_policy_authority import list_current
            from backend.studio.cv2d_preview import preview_tasks
            from backend.studio.cv2d_revision_draft import save_task_draft,save_runtime_geometry_draft,runtime_geometry_state
            from desktop.cv2d_task_dialog import TaskFactsDialog
            studio,session,authority=self.studio,self.session,self.authority
            context=self.saved_modal_context()
            target=studio.get_asset(identifier)
            if target["revision"]!=revision:raise ValueError("Ревизия материала изменилась")
            def current():
                return self.saved_target_current(context,target)
            policies=list_current(authority,session)
            if not policies:
                QMessageBox.information(self,"Universal2D","Нет опубликованных политик для текущего классификатора. Войдите в MOCK · администратор классификатора и откройте «Настройки ML Task Policy».")
                return
            version,prior_intent=runtime_geometry_state(studio,session,authority,identifier,revision)
            dialog=TaskFactsDialog(policies,self)
            option=getattr(dialog,"geometry_intent_option",None)
            if option is not None:option.setVisible(version==7)
            if dialog.exec()!=QDialog.DialogCode.Accepted:return
            claims=dialog.claims()
            use_intent=version in (8,9) or (option is not None and option.isChecked())
            if not current():return
            def operation(control):
                control.progress("Universal2D · проверка сохранённой ревизии…")
                return preview_tasks(studio,session,authority,identifier,revision,claims,
                                    checkpoint=control.checkpoint,
                                    **({"preview_intent":True} if use_intent else {}))
            def success(reports):
                if not current():return
                preview=QDialog(self);preview.setWindowTitle("Universal2D · Candidate QC")
                preview.setObjectName("cv2d_multi_policy_preview")
                layout=QVBoxLayout(preview)
                tabs=QTabWidget();layout.addWidget(tabs,1)
                for report in reports:
                    page=QWidget();column=QVBoxLayout(page)
                    image=QLabel();image.setAlignment(Qt.AlignmentFlag.AlignCenter)
                    pixmap=QPixmap()
                    if not pixmap.loadFromData(report["image"],"PNG"):raise ValueError("Invalid preview PNG")
                    image.setPixmap(pixmap.scaled(640,360,Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.SmoothTransformation))
                    column.addWidget(image)
                    detail=QPlainTextEdit();detail.setReadOnly(True)
                    detail.setPlainText(json.dumps({k:v for k,v in report.items() if k!="image"},ensure_ascii=False,indent=2))
                    column.addWidget(detail,1)
                    tabs.addTab(page,report["taskProfile"]+" · "+report["domain"])
                ready=all(r["result"]["status"]=="CANDIDATE_READY" for r in reports)
                if use_intent:
                    blocked=not ready or any(r["geometryIntentCheck"]["status"]=="BLOCKED" for r in reports)
                    summary=("BLOCKED" if blocked else "REVIEW_REQUIRED")
                    note=QLabel(f"Политик: {len(reports)} · {summary} · v8: отправка и обучение не допущены")
                else:
                    note=QLabel(f"Политик: {len(reports)} · "+("CANDIDATE_READY" if ready else "BLOCKED — отправка невозможна до устранения замечаний"))
                note.setWordWrap(True);layout.addWidget(note)
                save=QPushButton("Сохранить новый черновик Task Evidence")
                save.clicked.connect(preview.accept);layout.addWidget(save)
                close=QPushButton("Закрыть без сохранения")
                close.clicked.connect(preview.reject);layout.addWidget(close)
                preview.resize(820,650)
                if preview.exec()!=QDialog.DialogCode.Accepted:return
                warning=(" Переход workspace на v8 необратим для v7-бинарников; "
                         "используйте предварительную резервную копию. Отправка v3/v3.1 из v8 не допущена."
                         if use_intent and version==7 else "")
                if QMessageBox.question(self,"Universal2D",f"Создать новую ревизию с {len(reports)} выбранными политиками? "
                    "Предыдущий набор Evidence не переносится."+warning)!=QMessageBox.StandardButton.Yes:return
                if not current():return
                def persist(control):
                    if use_intent:
                        return save_runtime_geometry_draft(studio,session,authority,identifier,revision,
                            target["objects"],claims,self._complete_intent_claims(target["objects"],prior_intent),
                            migrate=version==7,checkpoint=control.checkpoint,before_commit=control.publish)
                    return save_task_draft(studio,session,authority,identifier,revision,claims,
                                           checkpoint=control.checkpoint,before_commit=control.publish)
                def saved(result):
                    if not self.reload_published_asset(result["asset"]):return
                    if use_intent:
                        self.status.setText("Geometry Intent v8 сохранён. Не допущено к отправке.")
                        return
                    self.outgoing_mode.setCurrentIndex(self.outgoing_mode.findData("CV2D"))
                    self.open_page(self.outgoing)
                    for index in range(self.outgoing_items.count()):
                        item=self.outgoing_items.item(index)
                        if tuple(item.data(Qt.ItemDataRole.UserRole))==(result["asset"]["id"],result["asset"]["revision"]):
                            self.outgoing_items.setCurrentRow(index);break
                    self.status.setText("Task Evidence сохранён как черновик. Не отправлен и не одобрен.")
                self.start_job("Universal2D · сохранение…",persist,saved)
            self.start_job("Universal2D · QC…",operation,success)
        except Exception as exc:
            self.show_error(exc)

    def refresh_qc(self):
        self.qc_items.clear()
        self.qc_checks.clear()
        for asset in self.studio.list_asset_metadata():
            item = QListWidgetItem(f"{asset['name']} | rev {asset['revision']} | {asset['status']}")
            item.setData(Qt.ItemDataRole.UserRole, (asset["id"], asset["revision"]))
            self.qc_items.addItem(item)

    def run_qc(self):
        item = self.qc_items.currentItem()
        if item is None or self._job is not None:
            return
        identifier, revision = item.data(Qt.ItemDataRole.UserRole)
        def operation(control):
            control.progress("QC: проверка сохранённой ревизии…")
            return inspect_revision(self.studio, identifier, revision)
        def success(report):
            self.open_page(self.qc_page)
            self.qc_checks.addItem(f"Ревизия {report['assetId']} / {report['revision']}")
            for name, status, detail in report["checks"]:
                self.qc_checks.addItem(f"{status} | {name} | {detail}")
            self.qc_checks.addItem("Полный QC: NOT QUALIFIED")
        self.start_job("QC preflight…", operation, success)

    def _build_transfers(self):
        layout = QVBoxLayout(self.transfers_page)
        layout.addWidget(self._heading("Загрузки MOCK"))
        layout.addWidget(QLabel("Восстановление: повтор точного источника, не HTTP Range."))
        self.batch_summary = QLabel("Нет результата текущего сеанса")
        self.batch_summary.setWordWrap(True)
        layout.addWidget(self.batch_summary)
        self.transfer_items = QListWidget()
        layout.addWidget(self.transfer_items)
        retry = QPushButton("Повторить выбранную неудачную / прерванную загрузку")
        retry.clicked.connect(self.retry_intake)
        layout.addWidget(retry)

    def refresh_transfers(self):
        self.transfer_items.clear()
        for row in self.intake.jobs():
            item = QListWidgetItem(f"{row['source_id']} v{row['version']} | {row['state']} | {row['detail']}")
            item.setData(Qt.ItemDataRole.UserRole, row)
            self.transfer_items.addItem(item)

    def retry_intake(self):
        item = self.transfer_items.currentItem()
        if item is None or self._job is not None or not self.confirm_discard():
            return
        row = item.data(Qt.ItemDataRole.UserRole)
        if row["state"] not in ("FAILED", "INTERRUPTED"):
            return
        self.open_page(self.editor_page)
        def operation(control):
            return self.intake.retry(row, progress=control.progress)
        self.start_job("MOCK retry…", operation, lambda assets: self._show_batch(assets, []), cancellable=False)

    def _show_batch(self, assets, errors):
        summary = f"Импортировано/открыто: {len(assets)} | Ошибок: {len(errors)}"
        # Report durable results independently of editor reload. Preserve the
        # recovery message and fail-closed editor if a committed asset cannot open.
        self.batch_summary.setText(summary)
        reopened = not assets or self.reload_published_asset(assets[-1])
        if not reopened:
            self.batch_summary.setText(summary + " | Требуется повторное открытие")
        else:
            self.status.setText(summary)
        if errors:
            QMessageBox.warning(self, "Результат импорта", "\n".join(errors))
        if reopened:
            self.open_page(self.transfers_page)

    def import_fixture(self):
        sources = [item.data(Qt.ItemDataRole.UserRole) for item in self.catalog.selectedItems()]
        if self._job is not None:
            self.lease_label.setText("Дождитесь завершения текущей операции или отмените её.")
            return
        if not sources:
            self.lease_label.setText("Выберите один или несколько материалов для загрузки.")
            return
        context=editor_context(self)
        intake=self.intake
        interval=self.interval.value()
        if not self.confirm_discard() or not self.import_context_current(context):
            return
        if (self.intake is not intake or self.interval.value()!=interval
                or [item.data(Qt.ItemDataRole.UserRole) for item in self.catalog.selectedItems()]!=sources):
            self.status.setText("Контекст импорта изменился. Операция отменена.")
            return
        self.open_page(self.editor_page)

        def operation(control):
            assets, errors = [], []
            intake.enqueue(sources, interval)
            for source in sources:
                try:
                    assets.extend(intake.receive(source, interval, progress=control.progress))
                except Exception as exc:
                    errors.append(f"{source.name}: {exc}")
            return assets, errors

        self.start_job("MOCK batch intake…", operation,
                       lambda result: self._show_batch(*result), cancellable=False)

    def import_local_batch(self):
        if self._job is not None or self.canvas.pointer_capture_active():
            return
        context=editor_context(self)
        paths, _ = QFileDialog.getOpenFileNames(self, "Импорт материалов", "",
                                               "Материалы (*.png *.jpg *.jpeg *.mp4 *.mov *.avi)")
        if not paths or not self.import_context_current(context):
            return
        if not self.confirm_discard() or not self.import_context_current(context):
            return
        studio=self.studio
        interval = self.interval.value()
        self.open_page(self.editor_page)

        def operation(control):
            assets, errors = [], []
            for filename in paths:
                path = Path(filename)
                try:
                    control.progress(path.name)
                    if path.suffix.lower() in (".mp4", ".mov", ".avi"):
                        assets.extend(studio.import_video(path, interval, progress=control.progress))
                    else:
                        assets.append(studio.import_file(path))
                except Exception as exc:
                    errors.append(f"{path.name}: {exc}")
            return assets, errors

        self.start_job("Локальный пакет…", operation,
                       lambda result: self._show_batch(*result), cancellable=False)

    def _saved_exchange_context(self):
        if self.dirty or self.canvas.has_unfinished_geometry():
            QMessageBox.warning(self, "Черновик",
                                "Вернитесь в редактор, завершите и сохраните изменения.")
            return False
        return True

    def _ready_to_submit(self,*,cv2d=False):
        if not self._saved_exchange_context():return False
        if cv2d:
            from backend.studio.cv2d_submission import require_submission_schema
            try:
                with transaction(self.studio.db_path) as db:
                    require_submission_schema(db)
            except ValueError as exc:
                self.status.setText(str(exc)+": v8 — только локальная разметка.")
                return False
            return True
        return self.studio.export_counts()[0] > 0

    def _build_outbox(self):
        layout = QVBoxLayout(self.outbox_page)
        layout.addWidget(self._heading("Исходящая очередь · MOCK v2 / CV2D v3"))
        note = QLabel("SERVER_IMAGE / SERVER_VIDEO / зарегистрированные LOCAL_IMAGE / LOCAL_VIDEO: оригинал, кадр, проверенная PREPARE-цепочка или SARA (сначала отправьте базовую ROI). Пакет фиксируется до отправки. "
                      "При неопределённом commit повтор сверяет тот же ключ. Не LIVE.")
        note.setWordWrap(True)
        layout.addWidget(note)
        self.outbox_items = QListWidget()
        self.outbox_items.setAccessibleName("Очередь отправки")
        layout.addWidget(self.outbox_items,2)
        self.outbox_detail=QPlainTextEdit();self.outbox_detail.setReadOnly(True)
        self.outbox_detail.setMaximumHeight(155)
        self.outbox_detail.setAccessibleName("Детали выбранного пакета")
        layout.addWidget(self.outbox_detail)
        self.outbox_actions={}
        for name, action in (("Просмотреть точный сохранённый пакет", self.preview_staged),
                             ("Отправить / сверить квитанцию", self.send_staged),
                             ("Отменить подготовленный пакет", self.cancel_staged),
                             ("Восстановить отменённый пакет", self.reopen_staged)):
            button = QPushButton(name)
            button.clicked.connect(action)
            button.setEnabled(False)
            self.outbox_actions[action.__name__]=button
            layout.addWidget(button)
        self.outbox_items.currentItemChanged.connect(self.update_outbox_actions)

    def refresh_outbox(self):
        self.outbox_items.clear()
        names={a["id"]:a["name"] for a in self.studio.list_asset_metadata()}
        for job in self.outbox.jobs():
            name=names.get(job["asset_id"],job["asset_id"])
            row = QListWidgetItem(f"{name} · rev {job['revision']}\n{job['state']} · {job['size_bytes']} bytes · {job['error_code'] or '—'}")
            row.setData(Qt.ItemDataRole.UserRole, job["id"])
            row.setData(Qt.ItemDataRole.UserRole+1,job["state"])
            row.setData(Qt.ItemDataRole.UserRole+2,f"Operation: {job['id']}\nМатериал: {name}\nОбновлено: {job['updated_at']}\nManifest SHA-256: {job['manifest_sha']}\nArchive SHA-256: {job['archive_sha']}")
            self.outbox_items.addItem(row)
        self.update_outbox_actions()

    def update_outbox_actions(self,*_):
        item=self.outbox_items.currentItem()
        state=item.data(Qt.ItemDataRole.UserRole+1) if item is not None and self._job is None else None
        allowed={"preview_staged":{"STAGED","COMMIT_UNKNOWN","ACCEPTED","CANCELLED"},
                 "send_staged":{"STAGED","COMMIT_UNKNOWN"}, "cancel_staged":{"STAGED"}, "reopen_staged":{"CANCELLED"}}
        reasons = {
            "preview_staged": "Выберите сохранённый пакет с доступным предпросмотром.",
            "send_staged": "Выберите подготовленный пакет или пакет с неизвестным результатом отправки.",
            "cancel_staged": "Отменить можно только подготовленный, ещё не отправленный пакет.",
            "reopen_staged": "Для восстановления выберите отменённый пакет.",
        }
        common = ("Дождитесь завершения текущей операции или отмените её." if self._job is not None
                  else "Выберите пакет в очереди отправки." if item is None else "")
        for name,button in self.outbox_actions.items():
            self.set_exchange_action_state(button, state in allowed[name], common or reasons[name])
        self.outbox_detail.setPlainText((item.data(Qt.ItemDataRole.UserRole+2) or "") if state else "")

    def register_local_from_page(self, *, video=False):
        item = self.outgoing_items.currentItem()
        if item is None or self._job is not None or not self._saved_exchange_context():
            return
        # Source registration is an explicit MOCK provenance prerequisite,
        # not publication of the CV2D annotation package. It must remain
        # available in v8 while v3/v3.1 stage/send stay fenced.
        if self.outgoing_mode.currentData()!="CV2D" and self.studio.export_counts()[0]<=0:
            return
        identifier, _ = item.data(Qt.ItemDataRole.UserRole)
        if QMessageBox.question(self, "MOCK · регистрация оригинала",
                ("Сохранить точные исходные байты локального видео в общей локальной MOCK authority и взять задание? " if video else
                 "Сохранить точные исходные байты локального фото в общей локальной MOCK authority и взять задание? ") +
                "Это не сетевой upload. Не используйте конфиденциальные материалы.") != QMessageBox.StandardButton.Yes:
            return
        def operation(control):
            control.progress("Регистрация оригинала LOCAL_VIDEO…" if video else "Регистрация оригинала LOCAL_IMAGE…")
            control.publish()
            register = register_local_video if video else register_local_image
            source = register(self.studio, self.session, self.authority, identifier, confirmed=True)
            lease = self.authority.lease(self.session, source.task_id)
            self.authority.change_lease(self.session, source.task_id, lease["revision"], "claim")
            return source
        self.start_job("MOCK local registration…", operation,
                       lambda source: QMessageBox.information(self, "MOCK", "Оригинал зарегистрирован; задание: " + source.task_id),
                       cancellable=False)

    def stage_submission(self):
        item = self.outgoing_items.currentItem()
        cv2d=self.outgoing_mode.currentData()=="CV2D"
        if item is None or self._job is not None or not self._ready_to_submit(cv2d=cv2d):
            return
        if cv2d and not item.data(Qt.ItemDataRole.UserRole+1):return
        identifier, revision = item.data(Qt.ItemDataRole.UserRole)
        def operation(control):
            control.progress("QC и фиксация CV2D-пакета…" if cv2d else "QC и фиксация пакета v2…")
            control.publish()
            return (self.outbox.stage_cv2d if cv2d else self.outbox.stage)(identifier, revision)
        self.start_job("Stage MOCK submission…", operation,
                       lambda _: self.open_page(self.outbox_page), cancellable=False)

    def preview_staged(self):
        item = self.outbox_items.currentItem()
        if item is None or self._job is not None:
            return
        operation_id = item.data(Qt.ItemDataRole.UserRole)
        def operation(control):
            control.progress("Проверка сохранённых байтов…")
            return self.outbox.preview(operation_id)
        def success(preview):
            self.open_page(self.outbox_page)
            dialog = QDialog(self)
            dialog.setWindowTitle("Frozen package — MOCK · " + preview["archiveSha256"])
            layout = QVBoxLayout(dialog)
            tabs = QTabWidget()
            layout.addWidget(tabs)
            pixmap = QPixmap()
            if not pixmap.loadFromData(preview["image"]):
                raise ValueError("Cannot display verified PNG")
            image = QLabel()
            image.setPixmap(pixmap.scaled(1100, 700, Qt.AspectRatioMode.KeepAspectRatio,
                                         Qt.TransformationMode.SmoothTransformation))
            scroll = QScrollArea()
            scroll.setWidget(image)
            tabs.addTab(scroll, "Canonical PNG")
            for name, document in preview["documents"].items():
                view = QPlainTextEdit()
                view.setReadOnly(True)
                view.setPlainText(json.dumps(document, indent=2, ensure_ascii=False))
                tabs.addTab(view, name)
            checks = QPlainTextEdit()
            checks.setReadOnly(True)
            checks.setPlainText(preview["checksums"])
            tabs.addTab(checks, "checksums.sha256")
            dialog.resize(1100, 750)
            dialog.exec()
        self.start_job("Frozen package preview…", operation, success)

    def reopen_staged(self):
        item = self.outbox_items.currentItem()
        if item is None or self._job is not None:
            return
        if QMessageBox.question(self, "MOCK", "Восстановить тот же пакет и тот же ключ?") != QMessageBox.StandardButton.Yes:
            return
        try:
            self.outbox.reopen(item.data(Qt.ItemDataRole.UserRole))
            self.refresh_outbox()
        except Exception as exc:
            self.show_error(exc)

    def send_staged(self):
        item = self.outbox_items.currentItem()
        if item is None or self._job is not None:
            return
        if QMessageBox.question(self, "MOCK", "Отправить точный сохранённый пакет в локальную MOCK authority?") != QMessageBox.StandardButton.Yes:
            return
        operation_id = item.data(Qt.ItemDataRole.UserRole)
        def operation(control):
            control.progress("Проверка пакета и MOCK commit…")
            control.publish()
            from backend.studio.mock_outbox import CommitBlocked
            try:
                return self.outbox.send(operation_id), None
            except CommitBlocked as exc:
                return None, str(exc)
        def success(result):
            receipt, error = result
            if error:
                self.open_page(self.outbox_page)
                self.show_error(error)
            else:
                self.open_page(self.history)
        self.start_job("MOCK submission commit…", operation, success, cancellable=False)

    def cancel_staged(self):
        item = self.outbox_items.currentItem()
        if item is None or self._job is not None:
            return
        try:
            self.outbox.cancel(item.data(Qt.ItemDataRole.UserRole))
            self.refresh_outbox()
        except Exception as exc:
            self.show_error(exc)

    def export_semantic_from_page(self):
        item = self.outgoing_items.currentItem()
        if item is None or self._job is not None or self.outgoing_mode.currentData()!="V2" or not self._ready_to_submit():
            return
        identifier, revision = item.data(Qt.ItemDataRole.UserRole)
        if self.studio.material_binding(identifier) is None:
            self.show_error("Выберите проектную BOUND ревизию")
            return
        filename, _ = QFileDialog.getSaveFileName(self, "Локальный semantic COCO", "", "ZIP (*.zip)")
        if not filename:
            return
        destination = Path(filename)
        def operation(control):
            control.progress("Проверка и построение semantic COCO…")
            archive = export_semantic_revision(self.studio, identifier, revision)
            self.studio.write_export(destination, archive, before_commit=control.publish)
            return destination
        def success(result):
            self.status.setText("Локальный semantic COCO сохранён: " + str(result))
            self.open_page(self.outgoing)
        self.start_job("Semantic COCO preview…", operation, success)

    def export_from_page(self):
        if self._ready_to_submit():
            self.open_page(self.editor_page)
            self.export()

    def send_from_page(self):
        if not self._ready_to_submit() or not self.confirm_export():
            return
        self.open_page(self.editor_page)

        def operation(control):
            control.publish()
            return self.studio.mock_submit()

        def success(receipt):
            self.status.setText("MOCK: " + receipt["receiptId"])
            self.open_page(self.history)

        self.start_job("MOCK dataset registration…", operation, success, cancellable=False)

    def start_job(self, label, operation, on_success, *, cancellable=True):
        if self._job is not None:
            return
        self.navigation.setEnabled(False)
        self.project_selector.setEnabled(False)
        self.pages.setCurrentWidget(self.editor_page)
        try:
            super().start_job(label, operation, on_success, cancellable=cancellable)
        finally:
            self.navigation.setEnabled(self._job is None)
            self.project_selector.setEnabled(self._job is None)
            self.update_history_actions()
            self.update_outbox_actions()
            self.update_outgoing_actions()

    def finish_job(self):
        try:
            super().finish_job()
        finally:
            self.navigation.setEnabled(self._job is None)
            self.project_selector.setEnabled(self._job is None)
            self.update_history_actions()
            self.update_outbox_actions()
            self.update_outgoing_actions()


class TaxonomyAdminDialog(QDialog):
    """Explicit MOCK admin, distinct from an annotator. No live authentication."""
    def __init__(self, authority):
        super().__init__()
        self.registry = TaxonomyAuthority(authority)
        self.setWindowTitle("MOCK · администратор классификатора")
        self.resize(900, 700)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Демонстрационная роль. Импорт native JSON schema v1, без автоматической миграции материалов."))
        self.identity = QComboBox()
        self.identity.addItems(list(TAXONOMY_ADMINS))
        layout.addWidget(self.identity)
        self.current = QPlainTextEdit()
        self.current.setReadOnly(True)
        layout.addWidget(self.current)
        self.candidate = QPlainTextEdit()
        self.candidate.setReadOnly(True)
        layout.addWidget(self.candidate)
        for title, callback in (("Обновить", self.refresh), ("Открыть JSON и проверить изменения", self.import_candidate),
                                ("Сохранить текущий JSON как шаблон", self.export_current)):
            button = QPushButton(title)
            button.clicked.connect(callback)
            layout.addWidget(button)
        self.activate = QPushButton("Активировать новую версию")
        self.activate.clicked.connect(self.commit)
        layout.addWidget(self.activate)
        self.policy_settings=QPushButton("Настройки ML Task Policy…")
        self.policy_settings.clicked.connect(self.configure_task_policy)
        layout.addWidget(self.policy_settings)
        keypoints=QPushButton("Схемы Keypoints…")
        keypoints.clicked.connect(self.configure_keypoints)
        layout.addWidget(keypoints)
        self.identity.currentTextChanged.connect(self.refresh)
        self.refresh()

    def configure_keypoints(self):
        from desktop.keypoint_managed_review import ManagedKeypointsDialog
        ManagedKeypointsDialog(self.registry.authority,self.identity.currentText(),admin=True,parent=self).exec()

    def configure_task_policy(self):
        from desktop.cv2d_task_dialog import TaskPolicyAdminDialog
        try:
            dialog=TaskPolicyAdminDialog(self.registry.authority,self.identity.currentText(),self)
            try:dialog.exec()
            finally:dialog.deleteLater()
        except Exception as exc:
            QMessageBox.warning(self,"ML Task Policy",str(exc))

    def refresh(self, *_):
        self.activate.setEnabled(False)
        self.pending = None
        self.candidate.clear()
        try:
            self.row, (descriptor, self.raw) = self.registry.admin_current(self.identity.currentText())
            self.current.setPlainText(json.dumps({"generation": self.row["generation"],
                "sha256": descriptor.sha256, "snapshot": json.loads(self.raw)}, ensure_ascii=False, indent=2))
        except Exception as exc:
            self.current.clear()
            QMessageBox.warning(self, "MOCK taxonomy admin", str(exc))

    def import_candidate(self):
        self.pending = None
        self.activate.setEnabled(False)
        self.candidate.clear()
        filename, _ = QFileDialog.getOpenFileName(self, "Native project taxonomy", "", "JSON (*.json)")
        if not filename:
            return
        try:
            with open(filename,"rb") as stream:
                raw = stream.read(TAXONOMY_MAX_BYTES+1)
            d, candidate = descriptor_from_bytes(raw)
            if d.project_id != self.row["project"] or d.taxonomy_id != self.row["taxonomy_id"]:
                raise ValueError("Несовместимый проект или семейство справочника")
            if d.version == self.row["version"] or d.sha256 == self.row["sha"]:
                raise ValueError("Требуется новая версия")
            self.candidate.setPlainText(json.dumps({"diff": category_diff(json.loads(self.raw),candidate),
                "sha256":d.sha256, "snapshot":candidate},ensure_ascii=False,indent=2))
            self.pending = (self.identity.currentText(), self.row["generation"],raw)
            self.activate.setEnabled(True)
        except Exception as exc:
            QMessageBox.warning(self, "MOCK taxonomy admin", str(exc))

    def export_current(self):
        if not hasattr(self, "raw"):
            return
        filename, _ = QFileDialog.getSaveFileName(self, "Сохранить шаблон", "", "JSON (*.json)")
        if filename:
            try:
                # Never overwrite existing files, particularly authority/workspace databases.
                with open(filename, "xb") as stream:
                    stream.write(self.raw)
            except Exception as exc:
                QMessageBox.warning(self, "MOCK taxonomy admin", str(exc))

    def commit(self):
        if not self.pending or self.pending[0] != self.identity.currentText():
            return
        if QMessageBox.question(self,"MOCK","Активировать новую версию? Старые привязки останутся неизменными.") != QMessageBox.StandardButton.Yes:
            return
        try:
            self.registry.activate(*self.pending)
            self.refresh()
        except Exception as exc:
            QMessageBox.warning(self, "MOCK taxonomy admin", str(exc))


class ReviewCanvas(Canvas):
    """Read-only reuse of native geometry renderer: zoom/pan, never edit."""
    def mousePressEvent(self,event):
        if event.button() == Qt.MouseButton.MiddleButton:
            super().mousePressEvent(event)
        else:
            event.accept()

    def mouseDoubleClickEvent(self,event):
        event.accept()


class ReviewDialog(QDialog):
    """Separate synthetic identity and read-only authority queue; no local editor access."""
    def __init__(self, authority):
        super().__init__()
        self.service = MockReview(authority)
        self.setWindowTitle("MOCK Reviewer — независимый демонстрационный сеанс")
        self.resize(1050, 720)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8,6,8,6)
        layout.setSpacing(4)
        note=QLabel("Выберите отдельную демонстрационную роль. Это не реальная аутентификация.")
        note.setWordWrap(True)
        layout.addWidget(note)
        self.identity = QComboBox()
        self.identity.addItems(list(REVIEWERS))
        layout.addWidget(self.identity)
        # Keep both scrollable panes visible without stacking their minimum heights.
        summary=QHBoxLayout()
        self.queue = QListWidget()
        self.queue.setAccessibleName("Очередь проверки")
        summary.addWidget(self.queue,1)
        self.detail = QPlainTextEdit()
        self.detail.setReadOnly(True)
        self.detail.setAccessibleName("Детали проверяемого пакета")
        summary.addWidget(self.detail,1)
        layout.addLayout(summary,1)
        self.image = ReviewCanvas()
        self.image.setToolTip("Только просмотр: колесо — масштаб, средняя кнопка — перемещение")
        layout.addWidget(self.image, 2)
        category_row=QHBoxLayout()
        category_row.addWidget(QLabel("Название категории:"))
        self.review_category_title=QLabel("—")
        self.review_category_title.setAccessibleName("Название категории · category_title")
        self.review_category_title.setTextFormat(Qt.TextFormat.PlainText)
        self.review_category_title.setWordWrap(True)
        self.review_category_title.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        category_row.addWidget(self.review_category_title,1)
        category_row.addWidget(QLabel("Код:"))
        self.review_category_code=QLabel("—")
        self.review_category_code.setAccessibleName("Код категории · category_code")
        self.review_category_code.setTextFormat(Qt.TextFormat.PlainText)
        self.review_category_code.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        category_row.addWidget(self.review_category_code)
        layout.addLayout(category_row)
        self.review_objects = QListWidget()
        self.review_objects.setMaximumHeight(100)
        layout.addWidget(self.review_objects)
        self.review_overlay = QComboBox()
        for label, mode in (("Все маски","ALL_MASKS"),("Контуры + выбранная маска","COMBINED"),
                            ("Маска выбранного объекта","MASK")):
            self.review_overlay.addItem(label,mode)
        self.review_overlay.currentIndexChanged.connect(self.update_overlay)
        self.review_objects.currentRowChanged.connect(self.update_overlay)
        layout.addWidget(self.review_overlay)
        self.comment = QLineEdit()
        self.comment.setMaxLength(2000)
        self.comment.setPlaceholderText("Комментарий (обязателен при возврате)")
        layout.addWidget(self.comment)
        self.verified = None
        self.verified_cv2d=False
        self.buttons = []
        decisions=QHBoxLayout()
        # Keep the review lifecycle together; five navigation/review buttons
        # in one row exceed the compact window under wider native font metrics.
        self.claim_button=QPushButton("Принять к проверке")
        self.claim_button.clicked.connect(self.claim_review)
        decisions.addWidget(self.claim_button)
        for title, decision in (("Утвердить MOCK", "APPROVED"), ("Вернуть на доработку", "CHANGES_REQUESTED")):
            button = QPushButton(title)
            button.clicked.connect(lambda checked=False, d=decision: self.decide(d))
            decisions.addWidget(button)
            self.buttons.append(button)
        layout.addLayout(decisions)
        tools=QHBoxLayout()
        keypoints=QPushButton("Проверка Keypoints…")
        keypoints.clicked.connect(self.open_keypoints_review)
        tools.addWidget(keypoints)
        refresh = QPushButton("Обновить очередь")
        refresh.clicked.connect(self.reload)
        tools.addWidget(refresh)
        dataset = QPushButton("Dataset Manager · MOCK")
        dataset.clicked.connect(self.open_dataset_manager)
        tools.addWidget(dataset)
        lead=QPushButton("Управление проектом")
        lead.clicked.connect(self.open_team_lead)
        tools.addWidget(lead)
        layout.addLayout(tools)
        self.identity.currentTextChanged.connect(self.reload)
        self.queue.currentItemChanged.connect(self.inspect)
        self.reload()

    def open_keypoints_review(self):
        from desktop.keypoint_managed_review import ManagedKeypointsDialog
        ManagedKeypointsDialog(self.service.authority,self.identity.currentText(),parent=self).exec()

    def open_team_lead(self):
        from desktop.team_lead_dialog import TeamLeadDialog
        TeamLeadDialog(self.service.authority,self.identity.currentText(),self).exec()
        self.reload()

    def open_dataset_manager(self):
        DatasetManagerDialog(self.service.authority, self.identity.currentText(), self).exec()

    def reset_preview(self):
        self.verified = None
        self.verified_cv2d=False
        self.detail.clear()
        self.review_objects.blockSignals(True)
        self.review_objects.clear()
        self.review_objects.blockSignals(False)
        self.review_category_title.setText("—")
        self.review_category_code.setText("—")
        self.image.image = QImage()
        self.image.objects = []
        self.image.mask_preview = QImage()
        self.image.update()
        self.comment.clear()
        for b in self.buttons:
            b.setEnabled(False)
        self.claim_button.setEnabled(False)

    def reload(self, *_):
        # Clearing a selected row emits currentItemChanged. Do not inspect it
        # under a newly selected reviewer identity while the queue reloads.
        with QSignalBlocker(self.queue):
            self.queue.clear()
        self.reset_preview()
        try:
            for row in self.service.queue(self.identity.currentText()):
                receipt = row["receipt"]
                item = QListWidgetItem(f"{row['decision']} | {row['userId']} | rev {receipt['revision']} | {receipt['receiptId']}")
                item.setData(Qt.ItemDataRole.UserRole, row)
                self.queue.addItem(item)
        except Exception as exc:
            QMessageBox.warning(self, "MOCK Reviewer", str(exc))

    def inspect(self, current, previous):
        self.reset_preview()
        if current is None:
            return
        row = current.data(Qt.ItemDataRole.UserRole)
        try:
            identity = self.identity.currentText()
            cv2d=self.service.package_is_cv2d(identity,row["userId"],row["operationId"])
            receipt, raw = self.service.preview(identity, row["userId"], row["operationId"],cv2d=cv2d)
            with zipfile.ZipFile(io.BytesIO(raw)) as z:
                annotation = json.loads(z.read("annotation.json"))
                taxonomy_raw = z.read("taxonomy.json")
                descriptor, taxonomy = descriptor_from_bytes(taxonomy_raw)
                from backend.studio.category_wire import decode_package
                if not cv2d:
                    annotation, _ = decode_package(descriptor,taxonomy_raw,annotation,json.loads(z.read("metadata.json")))
                classes = {c["categoryId"]:c for c in taxonomy["categories"] if c["cocoId"] is not None}
                objects = annotation["objects"] if cv2d else [geometry_local(o) for o in annotation["instances"]]
                self.image.categories = {key:c["name"] for key,c in classes.items()}
                self.image.colors = {key:QColor.fromHsv((c["cocoId"]*137)%360,180,225) for key,c in classes.items()}
                self.image.set_asset(z.read("images/canonical.png"),objects)
                self.review_objects.blockSignals(True)
                for obj in objects:
                    category=classes[obj["categoryId"]]
                    row_item = QListWidgetItem(f"{category_label(category)} | {obj['id']}")
                    row_item.setData(Qt.ItemDataRole.UserRole,(category["code"],category["name"]))
                    row_item.setToolTip(category_label(category))
                    row_item.setForeground(self.image.colors[obj["categoryId"]])
                    self.review_objects.addItem(row_item)
                self.review_objects.setCurrentRow(0)
                self.review_objects.blockSignals(False)
                try:
                    self.update_overlay(raise_error=True)
                except ValueError:
                    # Large sets can be inspected one object at a time, never silently skip masks.
                    self.review_overlay.setCurrentIndex(self.review_overlay.findData("MASK"))
                    self.update_overlay(raise_error=True)
                detail={"receipt":receipt,"review":row,"annotation":json.loads(z.read("annotation.json")),
                        "metadata":json.loads(z.read("metadata.json"))}
                if cv2d:
                    detail["contract"]="CV2D · Independent Review"
                    detail["taskPolicies"]=json.loads(z.read("task-policies.json"))
                    detail["taskEvidence"]=json.loads(z.read("task-evidence.json"))
                    detail["trainingEligible"]=False
                self.detail.setPlainText(json.dumps(detail,ensure_ascii=False,indent=2))
            self.verified = (identity,row["userId"],row["operationId"],receipt["receiptId"])
            self.verified_cv2d=cv2d
            for b in self.buttons:
                b.setEnabled((row["decision"]=="IN_REVIEW" and row["reviewer"]==identity) if cv2d else row["decision"] in ("PENDING_REVIEW","IN_REVIEW"))
            self.claim_button.setEnabled(row["decision"]=="PENDING_REVIEW")
        except Exception as exc:
            self.reset_preview()
            QMessageBox.warning(self, "MOCK Reviewer", str(exc))

    def update_overlay(self, *_ , raise_error=False):
        item=self.review_objects.currentItem()
        category=item.data(Qt.ItemDataRole.UserRole) if item is not None else None
        self.review_category_code.setText(category[0] if category else "—")
        self.review_category_title.setText(category[1] if category else "—")
        if self.image.image.isNull():
            return
        try:
            self.image.set_overlay(self.review_overlay.currentData(),self.review_objects.currentRow())
        except Exception as exc:
            if raise_error:
                raise
            QMessageBox.warning(self,"MOCK Reviewer",str(exc))

    def claim_review(self):
        if self.verified is None or self.verified[0]!=self.identity.currentText():return
        try:
            self.service.claim(*self.verified,cv2d=self.verified_cv2d)
            self.reload()
        except Exception as exc:
            QMessageBox.warning(self,"MOCK Reviewer",str(exc))

    def decide(self, decision):
        if self.verified is None or self.verified[0] != self.identity.currentText():
            return
        if QMessageBox.question(self, "MOCK Reviewer", "Зафиксировать неизменяемое решение?") != QMessageBox.StandardButton.Yes:
            return
        try:
            self.service.decide(*self.verified, decision, self.comment.text(),cv2d=self.verified_cv2d)
            self.reload()
        except Exception as exc:
            QMessageBox.warning(self, "MOCK Reviewer", str(exc))


RETURN_TO_LOGIN=42


def run_mock_workspaces(app,root,session,authority,profile,*,studio_factory=DesktopStudio,window_factory=ClientWindow):
    """Reopen each scope separately; recover the prior scope on target-open failure."""
    previous=None
    while True:
        studio=None
        try:
            studio=studio_factory(workspace_for(root,session))
            window=window_factory(studio,session,authority,profile)
        except Exception:
            if studio is not None:studio.close()
            if previous is None:raise
            QMessageBox.warning(None,"Смена проекта","Не удалось открыть выбранный проект. Возвращаемся к прежнему рабочему пространству.")
            session,previous=previous,None
            continue
        previous=None
        try:
            window.show()
            code=app.exec()
            target=window.next_session
            logout=window.logout_requested
        finally:
            studio.close()
            window.deleteLater()
        if logout:return RETURN_TO_LOGIN
        if target is None:return code
        previous,session=session,target


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("ML Factory Client Shell")
    settings_path = Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppConfigLocation)) / "connection.json"
    try:
        profile = load_profile(settings_path)
    except (OSError,ValueError) as exc:
        QMessageBox.warning(None,"Настройки повреждены","Требуется явное сохранение исправленных настроек. Автоматический переход в MOCK запрещён.")
        recovery = ConnectionDialog(ConnectionProfile(),settings_path)
        if recovery.exec() != QDialog.DialogCode.Accepted:
            return 1
        profile = recovery.profile
    root = Path(os.environ.get("MLF_CLIENT_WORKSPACE",str(Path.home() / "MLF_Client_Mock_R1")))
    authority=None
    while True:
        try:
            if profile.mode=="MOCK" and authority is None and (root/"mock-authority.sqlite3").exists():
                authority=open_mock_catalog(root)
        except Exception as exc:
            QMessageBox.critical(None,"Ошибка запуска",str(exc));return 1
        entry=DemoEntry(profile,settings_path,authority if profile.mode=="MOCK" else None)
        if entry.exec()!=QDialog.DialogCode.Accepted:return 0
        profile=entry.profile
        if profile.mode!="MOCK":
            QMessageBox.warning(None,"LIVE","Серверный вход пока не реализован. MOCK не запущен.")
            return 1
        try:
            if authority is None:authority=open_mock_catalog(root)
            entry.authority=authority
            if entry.review_mode:
                ReviewDialog(authority).exec()
                continue
            if entry.taxonomy_admin_mode:
                TaxonomyAdminDialog(authority).exec()
                continue
            code=run_mock_workspaces(app,root,entry.session(),authority,profile)
            if code!=RETURN_TO_LOGIN:return code
        except Exception as exc:
            QMessageBox.critical(None,"Ошибка запуска",str(exc))
            return 1


if __name__ == "__main__":
    sys.exit(main())
