"""Reviewer-only MOCK dataset management; no training or LIVE claims."""
from __future__ import annotations

import io
import json
import zipfile

from PySide6.QtCore import Qt, Slot
from PySide6.QtWidgets import (QDialog,QLabel,QLineEdit,QSpinBox,QPushButton,QVBoxLayout,
    QHBoxLayout,QListWidget,QListWidgetItem,QComboBox,QPlainTextEdit,QFileDialog,QMessageBox,
    QAbstractItemView)
from backend.studio.mock_dataset import MockDatasetRegistry, MAX_ITEMS, FORMATS
from backend.studio.mock_dataset_export import write
from backend.studio.mock_submission import strict_json
from desktop.jobs import StudioJob


class DatasetManagerDialog(QDialog):
    def __init__(self, authority, reviewer, parent=None):
        super().__init__(parent)
        self.registry = MockDatasetRegistry(authority)
        self.reviewer = reviewer
        from backend.studio.mock_dataset_delivery import MockDatasetDelivery
        self.delivery=MockDatasetDelivery(self.registry,reviewer)
        self.job = None
        self._success = None
        self.setWindowTitle("Dataset Manager · MOCK")
        self.resize(920,680)
        layout = QVBoxLayout(self)
        note = QLabel("Только независимо утверждённые ревизии. Split назначается целой группе. "
                      "PREPARATION_ONLY — обучение не разрешено. Исторические форматы исключены.")
        note.setWordWrap(True)
        layout.addWidget(note)
        row = QHBoxLayout()
        self.dataset_id = QLineEdit("dataset")
        self.version = QSpinBox()
        self.version.setRange(0,1_000_000)
        row.addWidget(QLabel("Dataset ID"))
        row.addWidget(self.dataset_id)
        row.addWidget(QLabel("Текущая / ожидаемая версия (0 — новая)"))
        row.addWidget(self.version)
        layout.addLayout(row)
        self.receipts = QListWidget()
        self.receipts.setSelectionMode(QAbstractItemView.SelectionMode.MultiSelection)
        layout.addWidget(QLabel("Выберите утверждённые пакеты"))
        layout.addWidget(self.receipts)
        self.groups = QListWidget()
        layout.addWidget(QLabel("Назначьте TRAIN / VAL / TEST каждой выбранной группе"))
        layout.addWidget(self.groups)
        self.group_controls = {}
        self.detail = QPlainTextEdit()
        self.detail.setReadOnly(True)
        layout.addWidget(self.detail)
        self.status = QLabel("")
        layout.addWidget(self.status)
        self.controls = [self.dataset_id,self.version,self.receipts,self.groups]
        for title,action in (("Загрузить утверждённые пакеты",self.load_receipts),
                ("Выбрать все утверждённые из группы текущей строки",self.select_source_group),
                ("Создать следующую версию",self.create_version),
                ("Показать выбранную версию",self.load_version),
                ("Экспортировать версию в ZIP",self.export_version),
                ("Подготовить / просмотреть два файла",self.preview_delivery),
                ("Сохранить два файла",self.save_delivery),
                ("Отправить два файла · MOCK",self.send_delivery)):
            button = QPushButton(title)
            button.clicked.connect(action)
            layout.addWidget(button)
            self.controls.append(button)
        self.receipts.itemSelectionChanged.connect(self.refresh_groups)
        self.load_receipts()

    def run_task(self, operation, success):
        if self.job is not None:
            return
        for control in self.controls:
            control.setEnabled(False)
        self.status.setText("Выполняется…")
        job = StudioJob(operation,self)
        self.job = job
        self._success = success
        job.progress.connect(self.status.setText,Qt.ConnectionType.QueuedConnection)
        job.finished.connect(self._finish_task,Qt.ConnectionType.QueuedConnection)
        job.start()

    @Slot()
    def _finish_task(self):
        job = self.job
        if job is None:
            return
        job.wait()
        success = self._success
        self._success = None
        self.job = None
        try:
            for control in self.controls:
                control.setEnabled(True)
            if job.error:
                self.status.setText("Ошибка")
                QMessageBox.warning(self,"Dataset Manager",job.error)
            else:
                self.status.setText("Готово")
                success(job.result)
        finally:
            job.deleteLater()

    def load_receipts(self):
        def operation(control):
            result = []
            rows = [r for r in self.registry.review.queue(self.reviewer) if r["decision"] == "APPROVED"]
            # A bounded pilot, not silent truncation.
            if len(rows) > MAX_ITEMS:
                raise ValueError("Pilot list exceeds 100 approved receipts")
            for row in rows:
                control.progress("Проверка утверждённых пакетов…")
                try:
                    if self.registry.review.package_is_cv2d(self.reviewer,row["userId"],row["operationId"]):
                        result.append((row,None,"CV2D · snapshot/export authority not admitted; use existing independent review only"))
                        continue
                    receipt,raw = self.registry.review.preview(self.reviewer,row["userId"],row["operationId"])
                    with zipfile.ZipFile(io.BytesIO(raw)) as z:
                        meta = strict_json(z.read("metadata.json"))
                    if meta["format"] not in FORMATS:
                        result.append((row,None,"Историческая группировка"))
                    else:
                        result.append((row,meta,None))
                except Exception as exc:
                    result.append((row,None,str(exc)))
            return result
        def success(result):
            self.receipts.clear()
            for row,meta,error in result:
                receipt = row["receipt"]
                if error:
                    item = QListWidgetItem(f"BLOCKED | {receipt['receiptId']} | {error}")
                    item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsSelectable & ~Qt.ItemFlag.ItemIsEnabled)
                else:
                    item = QListWidgetItem(f"{meta['sourceOrigin']} | {row['userId']} | rev {receipt['revision']} | {meta['groupId']}")
                    item.setData(Qt.ItemDataRole.UserRole,(row["userId"],row["operationId"],meta["groupId"]))
                self.receipts.addItem(item)
            self.refresh_groups()
        self.run_task(operation,success)

    def select_source_group(self):
        current=self.receipts.currentItem()
        ref=current.data(Qt.ItemDataRole.UserRole) if current else None
        if not ref:return
        self.receipts.blockSignals(True)
        try:
            for i in range(self.receipts.count()):
                item=self.receipts.item(i)
                data=item.data(Qt.ItemDataRole.UserRole)
                item.setSelected(bool(data and data[2]==ref[2]))
        finally:self.receipts.blockSignals(False)
        self.refresh_groups()

    def refresh_groups(self):
        previous = {g:c.currentText() for g,c in self.group_controls.items()}
        selected = [i.data(Qt.ItemDataRole.UserRole) for i in self.receipts.selectedItems()]
        self.groups.clear()
        self.group_controls = {}
        for group in sorted({x[2] for x in selected if x}):
            item = QListWidgetItem()
            self.groups.addItem(item)
            from PySide6.QtWidgets import QWidget
            widget = QWidget()
            row = QHBoxLayout(widget)
            row.addWidget(QLabel(group))
            combo = QComboBox()
            combo.addItems(["UNASSIGNED","TRAIN","VAL","TEST"])
            combo.setCurrentText(previous.get(group,"UNASSIGNED"))
            row.addWidget(combo)
            item.setSizeHint(widget.sizeHint())
            self.groups.setItemWidget(item,widget)
            self.group_controls[group] = combo

    def show_snapshot(self,result):
        self.version.setValue(result["manifest"]["version"])
        self.detail.setPlainText(json.dumps(result,ensure_ascii=False,indent=2))

    def create_version(self):
        dataset,version = self.dataset_id.text().strip(),self.version.value()
        selected = [i.data(Qt.ItemDataRole.UserRole) for i in self.receipts.selectedItems()]
        refs = [(x[0],x[1]) for x in selected if x]
        splits = {g:c.currentText() for g,c in self.group_controls.items()}
        if not refs or "UNASSIGNED" in splits.values():
            QMessageBox.warning(self,"Dataset Manager","Выберите пакеты и назначьте все группы.")
            return
        if QMessageBox.question(self,"Dataset Manager","Зафиксировать новую версию и неизменяемые split?") != QMessageBox.StandardButton.Yes:
            return
        def operation(control):
            control.publish()
            return self.registry.create(self.reviewer,dataset,version,refs,splits)
        self.run_task(operation,self.show_snapshot)

    def load_version(self):
        dataset,version = self.dataset_id.text().strip(),self.version.value()
        self.run_task(lambda control:self.registry.get(self.reviewer,dataset,version),self.show_snapshot)

    def export_version(self):
        dataset,version = self.dataset_id.text().strip(),self.version.value()
        destination,_ = QFileDialog.getSaveFileName(self,"Физический COCO dataset","dataset.zip","ZIP (*.zip)")
        if not destination:
            return
        def operation(control):
            control.publish()
            return write(self.registry,self.reviewer,dataset,version,destination)
        self.run_task(operation,lambda result:self.detail.setPlainText(json.dumps(result,ensure_ascii=False,indent=2)))

    def preview_delivery(self):
        dataset,version=self.dataset_id.text().strip(),self.version.value()
        self.run_task(lambda control:self.delivery.stage(dataset,version),
            lambda result:self.detail.setPlainText(json.dumps(result,ensure_ascii=False,indent=2)))

    def save_delivery(self):
        directory=QFileDialog.getExistingDirectory(self,"Сохранить dataset.zip и dataset-summary.json")
        if not directory:return
        dataset,version=self.dataset_id.text().strip(),self.version.value()
        def operation(control):
            control.publish()
            package=self.delivery.stage(dataset,version)
            return self.delivery.save_files(package["packageId"],directory)
        self.run_task(operation,lambda result:self.detail.setPlainText(json.dumps(result,ensure_ascii=False,indent=2)))

    def send_delivery(self):
        dataset,version=self.dataset_id.text().strip(),self.version.value()
        if QMessageBox.question(self,"MOCK · два файла",
            "Отправить точную утверждённую версию датасета и статистический паспорт? Это локальная MOCK-приёмка, не сеть.",
            QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,QMessageBox.StandardButton.No)!=QMessageBox.StandardButton.Yes:return
        def operation(control):
            control.publish()
            package=self.delivery.stage(dataset,version)
            return self.delivery.send(package["packageId"])
        self.run_task(operation,lambda result:self.detail.setPlainText(json.dumps(result,ensure_ascii=False,indent=2)))

    def reject(self):
        if self.job is None:
            super().reject()

    def closeEvent(self,event):
        if self.job is not None:
            event.ignore()
        else:
            super().closeEvent(event)
