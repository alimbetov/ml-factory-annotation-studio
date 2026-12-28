"""Explicit R9 context admission from the regular StudioWindow.

This dialog does not migrate, convert or share the mutable legacy workspace.
The verified R9 read/save functions remain the only data authority.
"""
import os
import re
from pathlib import Path

from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QHBoxLayout,
    QLabel, QLineEdit, QMessageBox, QPushButton, QScrollArea, QSpinBox, QVBoxLayout, QWidget,
)

from backend.studio.mock_catalog import MockSession
from backend.studio.db import transaction
from backend.studio.cv2d_keypoint_storage import resolve_keypoint_head


def studio_session(parent):
    studio=getattr(parent,"studio",None)
    if studio is None:return None
    active=getattr(parent,"session",None)
    with transaction(studio.db_path) as db:
        scope=studio.project_scope(db)
        if scope is None:
            if active is not None:raise ValueError("KEYPOINT_R9_SESSION_MISSING")
            return None
        session=MockSession(scope["user_id"],scope["project_id"])
    if active is not None and (active.user_id,active.project_id)!=(session.user_id,session.project_id):
        raise ValueError("KEYPOINT_R9_SESSION_MISMATCH")
    return session


class KeypointContextDialog(QDialog):
    def __init__(self, parent, identifier):
        super().__init__(parent)
        self.identifier=identifier
        self.session=studio_session(parent)
        self._accepted_context=None
        self.setWindowTitle("Keypoints · открыть проверенную R9-ревизию")
        self.setMinimumWidth(520)
        layout=QVBoxLayout(self)
        note=QLabel(
            "Keypoints работает только с отдельно восстановленной и проверенной "
            "R9 authority. Legacy workspace не модифицируется этим режимом."
        )
        note.setWordWrap(True)
        layout.addWidget(note)
        form=QFormLayout()
        root_row=QWidget()
        browse_layout=QHBoxLayout(root_row)
        browse_layout.setContentsMargins(0,0,0,0)
        remembered=getattr(parent,"_keypoint_roots",{})
        key=(self.session.user_id,self.session.project_id) if self.session else None
        self.root=QLineEdit(str(remembered.get(key,os.environ.get("MLF_KEYPOINT_ROOT",""))))
        self.root.setAccessibleName("Корень изолированной R9 authority")
        browse=QPushButton("Выбрать…")
        browse.clicked.connect(self._browse)
        browse_layout.addWidget(self.root,1)
        browse_layout.addWidget(browse)
        form.addRow("R9 root",root_row)
        self.user=QLineEdit(os.environ.get("MLF_KEYPOINT_USER",""))
        self.project=QLineEdit(os.environ.get("MLF_KEYPOINT_PROJECT",""))
        form.addRow("User",self.user)
        form.addRow("Project",self.project)
        asset=QLineEdit(identifier)
        asset.setReadOnly(True)
        asset.setAccessibleName("Идентификатор текущего материала")
        form.addRow("Asset ID",asset)
        self.revision=QSpinBox()
        self.revision.setRange(1,2147483647)
        self.revision.setValue(1)
        form.addRow("R9 revision",self.revision)
        self.evidence=QLineEdit()
        self.evidence.setPlaceholderText("64 символа SHA-256 из R9 evidence")
        self.evidence.setAccessibleName("SHA-256 доказательства ревизии")
        form.addRow("Evidence SHA-256",self.evidence)
        if self.session is not None:
            self.user.setText(self.session.user_id)
            self.project.setText(self.session.project_id)
            self.user.setReadOnly(True);self.project.setReadOnly(True)
            form.setRowVisible(self.revision,False)
            form.setRowVisible(self.evidence,False)
            note.setText("Контекст проекта определён автоматически. Выберите восстановленную R9 authority; "
                         "актуальная ревизия и Evidence SHA-256 проверяются автоматически. "
                         "Legacy workspace не модифицируется.")
        layout.addLayout(form)
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok |
                                 QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _browse(self):
        path=QFileDialog.getExistingDirectory(self,"Выбрать изолированную R9 authority",
                                              self.root.text() or str(Path.home()))
        if path:
            self.root.setText(path)

    def context(self):
        if self._accepted_context is not None:return self._accepted_context
        path=self.root.text().strip()
        root=Path(path).expanduser()
        if not path or not root.is_dir():
            raise ValueError("KEYPOINT_R9_ROOT: выберите существующий каталог R9.")
        if self.session is not None:
            number,sha=resolve_keypoint_head(root.resolve(),self.session,self.identifier)
            return root.resolve(),self.session,self.identifier,number,sha
        user=self.user.text().strip()
        project=self.project.text().strip()
        evidence=self.evidence.text().strip()
        if not user or not project:
            raise ValueError("KEYPOINT_R9_SESSION: укажите user и project.")
        if re.fullmatch(r"[0-9a-f]{64}",evidence) is None:
            raise ValueError("KEYPOINT_R9_EVIDENCE: нужен точный SHA-256 (64 строчных hex-символа).")
        return (root.resolve(),MockSession(user,project),self.identifier,
                self.revision.value(),evidence)

    def accept(self):
        try:
            self._accepted_context=self.context()
        except Exception as exc:
            QMessageBox.warning(self,"Keypoints: некорректный контекст",str(exc))
            return
        super().accept()


def legacy_support_issues(objects):
    """Presentation precheck of the exact existing bbox requirement.

    Only used without stored geometry intent; the backend independently
    verifies the current revision and intent again on bootstrap.
    """
    from backend.studio.cv2d_keypoint_policy import _rectangle
    failures={}
    for index,obj in enumerate(objects,1):
        try:
            _rectangle(obj)
        except ValueError as exc:
            if str(exc)!="KEYPOINT_SUPPORT_RECTANGLE":
                raise
            failures.setdefault(obj["categoryId"],[]).append(index)
    return failures


class KeypointPresetDialog(QDialog):
    """Choose exact candidate definitions for existing material categories."""
    def __init__(self,parent,*,registration_required=False,blocked_categories=None):
        super().__init__(parent)
        from backend.studio.cv2d_keypoint_bootstrap import PRESETS
        self.setWindowTitle("Keypoints · схема разметки")
        self.resize(570,420)
        layout=QVBoxLayout(self)
        note=QLabel("Выберите схему для каждого нужного класса сохранённых объектов. "
                    "Готовые исходные схемы предназначены для ручного MOCK-черновика, "
                    "не являются квалифицированным анатомическим стандартом. "
                    "Для Face 468/478 доступны контурные связи, не полная триангуляция.")
        note.setWordWrap(True);layout.addWidget(note)
        form=QFormLayout();body=QWidget();body.setLayout(form)
        self.choices={}
        blocked_categories=blocked_categories or {}
        for cid in sorted({obj["categoryId"] for obj in parent.asset["objects"]}):
            combo=QComboBox();combo.addItem("Без Keypoints",None)
            for key,label in PRESETS.items():combo.addItem(label,key)
            form.addRow(parent.canvas.categories.get(cid,cid),combo)
            if cid in blocked_categories:
                indices=", ".join(str(index) for index in blocked_categories[cid][:12])
                if len(blocked_categories[cid])>12:indices+="…"
                reason=QLabel(f"Объекты № {indices} не являются опорными прямоугольниками. "
                              "Для этого класса сначала подготовьте допустимые области.")
                reason.setWordWrap(True)
                combo.setEnabled(False)
                combo.setToolTip(reason.text())
                form.addRow(reason)
            self.choices[cid]=combo
        scroll=QScrollArea();scroll.setWidgetResizable(True);scroll.setWidget(body);layout.addWidget(scroll,1)
        self.coverage=QCheckBox("Подтверждаю полноту объектов выбранных классов (иначе UNKNOWN)")
        self.coverage.setToolTip("Это факт покрытия объектов, не подтверждение точек, анатомии или допуска к обучению. "
                                 "Выбранное значение фиксируется в этой цепочке черновика.")
        layout.addWidget(self.coverage)
        self.transforms=QCheckBox("Предложить VFLIP / Rotation / Crop для утверждения администратором")
        self.transforms.setToolTip("ID точек сохраняются при VFLIP/Rotation; Crop удаляет координаты только необязательных точек. "
            "Утверждение зависит от анатомической семантики выбранной схемы.")
        layout.addWidget(self.transforms)
        self.registration=QCheckBox("Зарегистрировать фото локально в MOCK (сохраняется при отмене)")
        self.registration.setToolTip("Не сетевой upload. Не используйте конфиденциальные материалы. "
                                     "Регистрация и взятие задания сохранятся даже при отмене подготовки Keypoints.")
        self.registration.setVisible(registration_required)
        self.registration_required=registration_required
        layout.addWidget(self.registration)
        self.offline=QCheckBox("Другие MOCK-клиенты остановлены; создать изолированную копию")
        layout.addWidget(self.offline)
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel)
        self.ok=buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.ok.setText("Создать черновик")
        buttons.accepted.connect(self.accept);buttons.rejected.connect(self.reject);layout.addWidget(buttons)
        for combo in self.choices.values():combo.currentIndexChanged.connect(self._sync)
        self.offline.toggled.connect(self._sync);self.registration.toggled.connect(self._sync);self._sync()

    def selection(self):
        return {cid:combo.currentData() for cid,combo in self.choices.items()
                if combo.isEnabled() and combo.currentData() is not None}

    def _sync(self,*_):
        self.ok.setEnabled(bool(self.selection()) and self.offline.isChecked()
                           and (not self.registration_required or self.registration.isChecked()))

    def accept(self):
        if self.ok.isEnabled():super().accept()


def managed_context(parent,session,identifier):
    """Normal scoped MOCK route, no external directory/identity/SHA input."""
    from backend.studio.cv2d_keypoint_bootstrap import (managed_root,initialize_mock_keypoints,
                                                       reopen_mock_keypoints,local_registration_required)
    from desktop.keypoint_augmentation import KeypointAugmentationDialog
    root=managed_root(parent.authority,session,identifier)
    expected=parent.asset["revision"]
    if root.exists():
        try:return reopen_mock_keypoints(parent.authority,session,identifier,expected)
        except ValueError as exc:
            if str(exc) in ("KEYPOINT_BOOTSTRAP_LEGACY_REVISION_CHANGED","KEYPOINT_BOOTSTRAP_TAXONOMY_CHANGED"):
                raise ValueError("Keypoints: текущая ревизия Geometry или классификатора изменена. "
                                 "Существующая копия сохранена; автоматическая замена запрещена. "
                                 + str(exc)) from exc
            raise
    if expected<1 or not parent.asset["objects"]:
        if parent.canvas.edit_block_reason or not parent.tool.isEnabled():
            raise ValueError(parent.canvas.edit_block_reason or
                "Сначала завершите текущую операцию и откройте материал для редактирования.")
        context=parent.saved_modal_context()
        dialog=QMessageBox(parent)
        dialog.setWindowTitle("Подготовка Keypoints")
        dialog.setText("Сначала обозначьте объект прямоугольником и сохраните черновик. "
                       "Затем снова откройте Keypoints.")
        action=dialog.addButton("Нарисовать прямоугольник",QMessageBox.ButtonRole.ActionRole)
        dialog.addButton(QMessageBox.StandardButton.Cancel).setText("Отмена")
        dialog.exec()
        if dialog.clickedButton() is action and parent.saved_modal_current(context):
            parent.select_tool("BOX")
            parent.status.setText("Обведите объект прямоугольником, сохраните черновик и откройте Keypoints.")
        return None
    registration=local_registration_required(parent.studio,session,parent.authority,identifier,expected)
    from backend.studio.db import has_geometry_intent,preview_readonly_scope
    with preview_readonly_scope(),transaction(parent.studio.db_path) as db:
        blocked={} if has_geometry_intent(db,identifier) else legacy_support_issues(parent.asset["objects"])
    dialog=KeypointPresetDialog(parent,registration_required=registration,blocked_categories=blocked)
    if dialog.exec()!=QDialog.DialogCode.Accepted:return None
    selected,coverage=dialog.selection(),dialog.coverage.isChecked()
    from backend.studio.cv2d_keypoint_policy import TRANSFORM_OPERATIONS
    transforms=sorted(TRANSFORM_OPERATIONS) if dialog.transforms.isChecked() else None
    confirmed=dialog.offline.isChecked()
    register_local=dialog.registration.isChecked()
    studio,authority=parent.studio,parent.authority
    def operation(control):
        control.progress("Проверка схем и создание изолированного черновика…")
        return initialize_mock_keypoints(studio,session,authority,identifier,expected,selected,coverage,
            confirmed=confirmed,register_local=register_local,transform_operations=transforms,
            checkpoint=control.checkpoint,before_publish=control.publish)
    progress=KeypointAugmentationDialog(parent,operation,title="Keypoints · подготовка",label="Keypoints bootstrap")
    parent._keypoint_bootstrap_active=True
    try:progress.exec()
    finally:parent._keypoint_bootstrap_active=False
    if progress.job.cancelled:
        parent.status.setText(progress.job.error);return None
    if progress.job.error:raise ValueError(progress.job.error)
    if progress.job.result is None:return None
    root,number,sha=progress.job.result
    return root,session,identifier,number,sha
