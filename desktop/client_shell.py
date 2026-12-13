"""Opt-in native client shell R1A. MOCK only; no HTTP or authentication claims."""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import tempfile

from PySide6.QtWidgets import (
    QApplication, QDialog, QLabel, QListWidget, QMessageBox, QPushButton,
    QHBoxLayout, QVBoxLayout, QWidget, QStackedWidget, QComboBox, QLineEdit, QListWidgetItem,
)

from PySide6.QtCore import Qt
from backend.studio.db import PROJECT_ID, transaction
from backend.studio.mock_catalog import (MockSession, MockCatalog, MEMBERS, PROJECTS, projects_for,
    workspace_for, ensure_mapping, mapped_asset, mapping_hook, verify_bytes)
from backend.studio.service import Studio
from desktop.app import StudioWindow


def mock_receipts(studio):
    """Read existing committed legacy Mock receipts, not server review records."""
    with transaction(studio.db_path) as db:
        return [json.loads(row["receipt"]) for row in db.execute(
            "SELECT receipt FROM mock_submissions WHERE project_id=? ORDER BY created_at DESC",
            (PROJECT_ID,),
        )]


class DemoEntry(QDialog):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("ML Factory — вход")
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("ML Factory Annotation Studio"))
        layout.addWidget(QLabel("MOCK · автономная демонстрация · без сети"))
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
        self.enter.clicked.connect(self.accept)
        layout.addWidget(self.enter)
        live = QPushButton("LIVE — подключение к серверу (не реализовано)")
        live.setEnabled(False)
        layout.addWidget(live)
        local = QPushButton("LOCAL — отдельный режим (не реализовано)")
        local.setEnabled(False)
        layout.addWidget(local)
        cancel = QPushButton("Выход")
        cancel.clicked.connect(self.reject)
        layout.addWidget(cancel)

    def refresh_projects(self, *_):
        self.project.clear()
        for identifier, label in projects_for(self.user.currentText()):
            self.project.addItem(label, identifier)

    def session(self):
        return MockSession(self.user.currentText(), self.project.currentData())


class ClientWindow(StudioWindow):
    """Reuse the actual editor and its single-worker job lifecycle."""

    def __init__(self, studio, session, authority):
        if studio.workspace != workspace_for(authority.root, session):
            raise PermissionError("MOCK: workspace scope mismatch")
        self.session = session
        self.authority = authority
        ensure_mapping(studio)
        super().__init__(studio)

    def _build_ui(self):
        super()._build_ui()
        editor = self.takeCentralWidget()
        root = QWidget()
        layout = QVBoxLayout(root)
        layout.addWidget(QLabel(f"ML Factory · MOCK | {self.session.user_id} | {PROJECTS[self.session.project_id]}"))
        self.navigation = QWidget()
        nav = QHBoxLayout(self.navigation)
        self.pages = QStackedWidget()
        self.incoming = QWidget()
        self.outgoing = QWidget()
        self.history = QWidget()
        for label, page in (
            ("Входящие", self.incoming), ("Редактор", editor),
            ("Исходящие", self.outgoing), ("История", self.history),
        ):
            self.pages.addWidget(page)
            button = QPushButton(label)
            button.clicked.connect(lambda checked=False, p=page: self.open_page(p))
            nav.addWidget(button)
        self.editor_page = editor
        logout = QPushButton("Выйти")
        logout.clicked.connect(self.close)
        nav.addWidget(logout)
        layout.addWidget(self.navigation)
        layout.addWidget(self.pages, 1)
        self.setCentralWidget(root)
        self._build_incoming()
        self._build_outgoing()
        self._build_history()
        self.pages.setCurrentWidget(self.incoming)

    def _build_incoming(self):
        layout = QVBoxLayout(self.incoming)
        layout.addWidget(self._heading("Входящие материалы / задания"))
        layout.addWidget(QLabel("MOCK · синтетический каталог PNG/JPEG · серверное видео пока недоступно"))
        self.query = QLineEdit()
        self.query.setPlaceholderText("Поиск по имени, ID, заданию")
        layout.addWidget(self.query)
        self.media = QComboBox()
        for label, value in (("Все", "ALL"), ("Фото", "IMAGE"), ("Видео (пока нет)", "VIDEO")):
            self.media.addItem(label, value)
        layout.addWidget(self.media)
        self.catalog = QListWidget()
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
        button = QPushButton("Получить выбранный MOCK-файл в редактор")
        button.clicked.connect(self.import_fixture)
        layout.addWidget(button)
        local = QPushButton("Импортировать локальное фото")
        local.clicked.connect(lambda: self._local_intake(self.import_dialog))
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
        sources = self.authority.list_sources(self.session, self.query.text(), self.media.currentData())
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
        self.selected_lease = self.authority.lease(self.session, source.task_id)
        lease = self.selected_lease
        active = lease["owner"] and lease["expires"] > self.authority.clock()
        owner = lease["owner"] if active else "свободно / истекло"
        self.lease_label.setText(f"Задание: {source.task_id} | lease: {owner} | revision {lease['revision']}")

    def change_lease(self, action):
        source = self.selected_source()
        if source is None or self.selected_lease is None or self._job is not None:
            return
        try:
            self.authority.change_lease(self.session, source.task_id, self.selected_lease["revision"], action)
        except (ValueError, PermissionError) as exc:
            QMessageBox.warning(self, "MOCK lease", str(exc))
        finally:
            self.refresh_lease()

    def _build_outgoing(self):
        layout = QVBoxLayout(self.outgoing)
        layout.addWidget(self._heading("Исходящие · локальный MOCK dataset"))
        note = QLabel("Legacy batch export: только сохранённые подтверждённые изображения. "
                      "TRAIN/MOCK. Не ANNOTATION_SUBMISSION v2 и не серверная отправка.")
        note.setWordWrap(True)
        layout.addWidget(note)
        self.outgoing_counts = QLabel()
        layout.addWidget(self.outgoing_counts)
        self.outgoing_items = QListWidget()
        layout.addWidget(self.outgoing_items)
        self.export_action = QPushButton("Экспортировать COCO ZIP")
        self.export_action.clicked.connect(self.export_from_page)
        layout.addWidget(self.export_action)
        self.send_action = QPushButton("Сформировать и зарегистрировать MOCK receipt")
        self.send_action.clicked.connect(self.send_from_page)
        layout.addWidget(self.send_action)

    def _build_history(self):
        layout = QVBoxLayout(self.history)
        layout.addWidget(self._heading("История локальных MOCK receipts"))
        layout.addWidget(QLabel("MOCK_ACCEPTED ≠ серверное APPROVED."))
        self.receipt_list = QListWidget()
        layout.addWidget(self.receipt_list)
        refresh = QPushButton("Обновить историю")
        refresh.clicked.connect(self.refresh_receipts)
        layout.addWidget(refresh)

    def refresh_outgoing(self):
        approved, drafts = self.studio.export_counts()
        self.outgoing_counts.setText(f"В наборе: {approved} | Исключено черновиков: {drafts}")
        self.outgoing_items.clear()
        for item in self.studio.list_assets():
            if item["status"] == "APPROVED":
                self.outgoing_items.addItem(f"{item['name']} | revision {item['revision']} | {item['id']}")
        self.send_action.setEnabled(approved > 0)
        self.export_action.setEnabled(approved > 0)

    def refresh_receipts(self):
        self.receipt_list.clear()
        for receipt in mock_receipts(self.studio):
            self.receipt_list.addItem(
                f"{receipt['status']} | {receipt['createdAt']} | "
                f"images={receipt['includedImages']} | {receipt['receiptId']}"
            )

    def open_page(self, page):
        if self._job is not None:
            return
        try:
            if page is self.incoming:
                self.refresh_catalog()
            elif page is self.outgoing:
                self.refresh_outgoing()
            elif page is self.history:
                self.refresh_receipts()
            self.pages.setCurrentWidget(page)
        except Exception as exc:
            self.show_error(exc)

    def _local_intake(self, action):
        self.open_page(self.editor_page)
        action()

    def import_fixture(self):
        source = self.selected_source()
        if source is None or self._job is not None or not self.confirm_discard():
            return
        self.open_page(self.editor_page)

        def operation(control):
            control.progress("Проверка MOCK lease, версии и SHA-256…")
            data = self.authority.download(self.session, source)
            verify_bytes(source, data)
            control.checkpoint()
            existing = mapped_asset(self.studio, self.session, source)
            if existing:
                return self.studio.get_asset(existing)
            with tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / source.name
                path.write_bytes(data)
                return self.studio.import_file(path, before_commit=control.publish,
                                               on_import=mapping_hook(self.session, source))

        self.start_job("MOCK import…", operation,
                       lambda asset: self.load_asset(asset["id"]))

    def _ready_to_submit(self):
        if self.dirty or self.canvas.pending or self.canvas.stroke:
            QMessageBox.warning(self, "Черновик",
                                "Вернитесь в редактор, завершите и сохраните изменения.")
            return False
        return self.studio.export_counts()[0] > 0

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
        self.pages.setCurrentWidget(self.editor_page)
        try:
            super().start_job(label, operation, on_success, cancellable=cancellable)
        except Exception:
            self.navigation.setEnabled(True)
            raise

    def finish_job(self):
        try:
            super().finish_job()
        finally:
            self.navigation.setEnabled(True)


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("ML Factory Client Shell")
    entry = DemoEntry()
    if entry.exec() != QDialog.DialogCode.Accepted:
        return 0
    session = entry.session()
    # Isolate the pilot shell from an existing editor workspace by default.
    root = Path(os.environ.get("MLF_CLIENT_WORKSPACE",
                                    str(Path.home() / "MLF_Client_Mock_R1")))
    studio = None
    try:
        authority = MockCatalog(root)
        studio = Studio(workspace_for(root, session))
        window = ClientWindow(studio, session, authority)
        window.show()
        return app.exec()
    except Exception as exc:
        QMessageBox.critical(None, "Ошибка запуска", str(exc))
        if studio is not None:
            studio.close()
        return 1


if __name__ == "__main__":
    sys.exit(main())
