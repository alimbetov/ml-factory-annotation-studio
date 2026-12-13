"""Opt-in native client shell R1A. MOCK only; no HTTP or authentication claims."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile

from PySide6.QtWidgets import (
    QApplication, QDialog, QLabel, QListWidget, QMessageBox, QPushButton,
    QHBoxLayout, QVBoxLayout, QWidget, QStackedWidget,
)

from backend.studio.db import PROJECT_ID, demo_png, transaction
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
        layout.addWidget(QLabel("Демо-пользователь / Демонстрационный проект"))
        self.enter = QPushButton("Войти в MOCK и открыть демо-проект")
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


class ClientWindow(StudioWindow):
    """Reuse the actual editor and its single-worker job lifecycle."""

    def _build_ui(self):
        super()._build_ui()
        editor = self.takeCentralWidget()
        root = QWidget()
        layout = QVBoxLayout(root)
        layout.addWidget(QLabel("ML Factory · MOCK | Демо-пользователь | Демонстрационный проект"))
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
        layout.addWidget(self._heading("Входящие материалы"))
        layout.addWidget(QLabel("Демо-каталог: синтетический PNG, не реальный сервер."))
        data = demo_png()
        self.fixture_sha = hashlib.sha256(data).hexdigest()
        self.catalog = QListWidget()
        self.catalog.addItem(f"demo-server.png | PNG | {len(data)} bytes | SHA-256 {self.fixture_sha}")
        self.catalog.setCurrentRow(0)
        layout.addWidget(self.catalog)
        button = QPushButton("Получить выбранный MOCK-файл в редактор")
        button.clicked.connect(self.import_fixture)
        layout.addWidget(button)
        local = QPushButton("Импортировать локальное фото")
        local.clicked.connect(lambda: self._local_intake(self.import_dialog))
        layout.addWidget(local)
        video = QPushButton("Импортировать локальное видео / извлечь кадры")
        video.clicked.connect(lambda: self._local_intake(self.video_dialog))
        layout.addWidget(video)
        layout.addWidget(QLabel("Выборка/lease, серверные ID и durable download mapping: следующий этап."))
        layout.addStretch()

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
            if page is self.outgoing:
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
        if self._job is not None or not self.confirm_discard():
            return
        data = demo_png()
        if hashlib.sha256(data).hexdigest() != self.fixture_sha:
            self.show_error("MOCK SHA-256 mismatch")
            return
        self.open_page(self.editor_page)

        def operation(control):
            control.progress("Проверка и импорт MOCK PNG…")
            with tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / "demo-server.png"
                path.write_bytes(data)
                return self.studio.import_file(path, before_commit=control.publish)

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
    if DemoEntry().exec() != QDialog.DialogCode.Accepted:
        return 0
    # Isolate the pilot shell from an existing editor workspace by default.
    workspace = Path(os.environ.get("MLF_CLIENT_WORKSPACE",
                                    str(Path.home() / "MLF_Client_Mock_R1")))
    studio = None
    try:
        studio = Studio(workspace)
        window = ClientWindow(studio)
        window.show()
        return app.exec()
    except Exception as exc:
        QMessageBox.critical(None, "Ошибка запуска", str(exc))
        if studio is not None:
            studio.close()
        return 1


if __name__ == "__main__":
    sys.exit(main())
