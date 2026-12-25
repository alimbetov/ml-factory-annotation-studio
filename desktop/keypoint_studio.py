"""Explicit R9 context admission from the regular StudioWindow.

This dialog does not migrate, convert or share the mutable legacy workspace.
The verified R9 read/save functions remain the only data authority.
"""
import os
import re
from pathlib import Path

from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QHBoxLayout,
    QLabel, QLineEdit, QMessageBox, QPushButton, QSpinBox, QVBoxLayout, QWidget,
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
