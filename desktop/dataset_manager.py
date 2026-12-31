"""Reviewer-only MOCK dataset management; no training or LIVE claims."""
from __future__ import annotations

import io
import json
import zipfile

from PySide6.QtCore import Qt, Slot
from PySide6.QtWidgets import (QDialog,QLabel,QLineEdit,QSpinBox,QPushButton,QVBoxLayout,
    QHBoxLayout,QListWidget,QListWidgetItem,QComboBox,QPlainTextEdit,QFileDialog,QMessageBox,
    QAbstractItemView,QDialogButtonBox,QFormLayout,QGridLayout,QSizePolicy)
from backend.studio.mock_dataset import MockDatasetRegistry, MAX_ITEMS, FORMATS
from backend.studio.mock_dataset_export import write
from backend.studio.mock_submission import strict_json
from desktop.jobs import StudioJob


_COMPACT_WIDTH=920


def _fit_action_caption(button,captions,budget):
    """Keep the longest semantic caption that fits the actual native button."""
    for caption in captions:
        button.setText(caption)
        if max(button.sizeHint().width(),button.minimumSizeHint().width())<=budget:
            return
    # Last-resort explicit ellipsis, not clipped painting: verify the actual
    # native button hint, including style chrome and absolute letter tracking.
    # The complete original operation remains the tooltip and accessible name.
    for length in range(len(captions[-1])-1,0,-1):
        button.setText(captions[-1][:length]+"…")
        if max(button.sizeHint().width(),button.minimumSizeHint().width())<=budget:
            return


def _group_caption(group):
    # Keep the exact group identifier in the model and tooltip; long hashes
    # must not displace the split selector from the visible list viewport.
    return group if len(group)<=16 else group[:8]+"…"+group[-6:]


class _GroupLabel(QLabel):
    """Display a compact group ID without imposing a list-row width."""
    def __init__(self,group):
        super().__init__()
        self.caption=_group_caption(group)
        self.setToolTip(group)
        self.setAccessibleName(group)
        self.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Preferred)
        self.setText(self.caption)

    def resizeEvent(self,event):
        super().resizeEvent(event)
        metrics=self.fontMetrics()
        width=self.contentsRect().width()
        # Qt's elidedText can exceed the requested width when absolute
        # tracking is in use. Verify the final text against the same metrics.
        caption=self.caption
        if metrics.horizontalAdvance(caption)>width:
            raw=self.toolTip()
            for count in range(min(14,len(raw)-1),-1,-1):
                left=(count+1)//2
                right=count//2
                caption=raw[:left]+"…"+(raw[-right:] if right else "")
                if metrics.horizontalAdvance(caption)<=width:
                    break
            else:
                caption=""
        self.setText(caption)


class DatasetManagerDialog(QDialog):
    def __init__(self, authority, reviewer, parent=None):
        super().__init__(parent)
        self.registry = MockDatasetRegistry(authority)
        self.reviewer = reviewer
        from backend.studio.mock_dataset_delivery import MockDatasetDelivery
        self.delivery=MockDatasetDelivery(self.registry,reviewer)
        self.job = None
        self._success = None
        self.recipe_plan=None
        self.setWindowTitle("Dataset Manager · MOCK")
        self.resize(_COMPACT_WIDTH,680)
        layout = QVBoxLayout(self)
        # Compact chrome, not smaller controls: retain native font and hit
        # targets while reserving frame allowance on all three platforms.
        layout.setContentsMargins(8,6,8,6)
        layout.setSpacing(3)
        margins=layout.contentsMargins()
        compact_width=_COMPACT_WIDTH-margins.left()-margins.right()
        note = QLabel("Только независимо утверждённые ревизии. Split назначается целой группе. "
                      "PREPARATION_ONLY — обучение не разрешено. Исторические форматы исключены.")
        note.setWordWrap(True)
        note.setToolTip(note.text())
        note.setAccessibleName(note.text())
        layout.addWidget(note)
        note.ensurePolished()
        # Wrapped text also consumes vertical space; keep the entire warning
        # readable in the compact dialog and preserve the full explanation.
        for caption in (note.text(),
                        "Только утверждённые ревизии. Split по группам. Без обучения и legacy.",
                        "Ревью OK. Split группой. Без обучения. Без legacy.",
                        "Только подготовка. Без обучения."):
            note.setText(caption)
            if note.heightForWidth(compact_width)<=100:
                break
        # A word-wrapped QLabel's minimumSizeHint is only one line on some
        # native styles. Reserve its actual wrapped height at the target
        # width, including the final compact caption.
        note.setMinimumHeight(note.heightForWidth(compact_width))
        row = QGridLayout()
        row.setSpacing(4)
        self.dataset_id = QLineEdit("dataset")
        self.version = QSpinBox()
        self.version.setRange(0,1_000_000)
        id_label=QLabel("Dataset ID")
        id_label.setToolTip(id_label.text())
        id_label.setAccessibleName(id_label.text())
        self.dataset_id.setAccessibleName(id_label.text())
        row.addWidget(id_label,0,0)
        row.addWidget(self.dataset_id,0,1)
        row.setColumnStretch(1,1)
        version_label=QLabel("Версия (0 — новая)")
        version_label.setToolTip("Текущая / ожидаемая версия (0 — новая)")
        version_label.setAccessibleName(version_label.toolTip())
        self.version.setAccessibleName(version_label.toolTip())
        self.version.setToolTip(version_label.toolTip())
        row.addWidget(version_label,0,2)
        row.addWidget(self.version,0,3)
        layout.addLayout(row)
        # The header has its own native width requirement independently of
        # the button grid. Keep the full label if the measured row fits.
        # Polish every header widget before measuring; invalidate the
        # layout after changing a caption so its cached minimum cannot win.
        for field in (id_label,self.dataset_id,version_label,self.version):
            field.ensurePolished()
        if row.minimumSize().width()>compact_width:
            version_label.setText("Версия")
            row.invalidate()
        if row.minimumSize().width()>compact_width:
            id_label.setText("ID")
            row.invalidate()
        if row.minimumSize().width()>compact_width:
            version_label.setText("Вер.")
            row.invalidate()
        if row.minimumSize().width()>compact_width:
            version_label.setText("v.")
            row.invalidate()
        # A wide native spinbox and the two labels can still exceed one row.
        # Reflow the same fields; do not force or clip their native size hints.
        if row.minimumSize().width()>compact_width:
            row.removeWidget(version_label)
            row.removeWidget(self.version)
            row.addWidget(version_label,1,0)
            row.addWidget(self.version,1,1)
            row.invalidate()
        self.receipts = QListWidget()
        self.receipts.setSelectionMode(QAbstractItemView.SelectionMode.MultiSelection)
        receipts_label=QLabel("Выберите утверждённые пакеты")
        receipts_label.setWordWrap(True)
        receipts_label.setAccessibleName(receipts_label.text())
        receipts_label.setToolTip(receipts_label.text())
        layout.addWidget(receipts_label)
        receipts_label.ensurePolished()
        if receipts_label.fontMetrics().horizontalAdvance(receipts_label.text())>compact_width:
            receipts_label.setText("Пакеты")
        layout.addWidget(self.receipts)
        self.groups = QListWidget()
        split_label=QLabel("TRAIN / VAL / TEST для каждой группы")
        split_label.setToolTip("Назначьте TRAIN / VAL / TEST каждой выбранной группе")
        split_label.setAccessibleName(split_label.toolTip())
        split_label.setWordWrap(True)
        layout.addWidget(split_label)
        split_label.ensurePolished()
        if split_label.fontMetrics().horizontalAdvance(split_label.text())>compact_width:
            split_label.setText("Split")
        layout.addWidget(self.groups)
        self.group_controls = {}
        self.detail = QPlainTextEdit()
        self.detail.setReadOnly(True)
        layout.addWidget(self.detail)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.controls = [self.dataset_id,self.version,self.receipts,self.groups]
        # The former one-column button stack exceeded the compact viewport
        # under native font metrics. Preserve all actions in two columns.
        actions=QGridLayout()
        actions.setHorizontalSpacing(6)
        actions.setVerticalSpacing(3)
        button_budget=(compact_width-actions.horizontalSpacing())//2
        actions.setColumnStretch(0,1)
        actions.setColumnStretch(1,1)
        # Native font advances can make the full two-column captions exceed
        # even 1280px. Select a concise, semantic caption using the actual
        # polished native size hint; never shrink the font or cut off text.
        # Keep the complete action name available to accessibility and hover.
        for index,(captions,action) in enumerate((
                (("Загрузить утверждённые пакеты","Загрузить пакеты","Пакеты"),self.load_receipts),
                (("Выбрать все из текущей группы","Вся группа","Группа"),self.select_source_group),
                (("Создать следующую версию","Новая версия","Создать"),self.create_version),
                (("Keypoints · датасеты проекта…","Keypoints · датасеты","Keypoints","Точки"),self.open_keypoints),
                (("CV2D · TRAIN Pool / Split Recipe","CV2D · Split Recipe","CV2D · Split","Split"),self.configure_recipe),
                (("CV2D · Freeze проверенный рецепт","CV2D · Freeze","Freeze"),self.freeze_recipe),
                (("Показать выбранную версию","Показать версию","Просмотр","Версии"),self.load_version),
                (("Экспортировать версию в ZIP","Экспортировать ZIP","Экспорт ZIP","ZIP"),self.export_version),
                (("Подготовить / просмотреть два файла","Два файла · Preview","Preview файлов","Preview"),self.preview_delivery),
                (("Сохранить два файла","Сохранить файлы","Сохранить","Запись"),self.save_delivery),
                (("Отправить два файла · MOCK","Отправить · MOCK","Отправить","Послать"),self.send_delivery))):
            title=captions[0]
            button = QPushButton(title,self)
            button.setAccessibleName(title)
            button.setToolTip(title if action!=self.select_source_group else
                              "Выбрать все утверждённые пакеты из группы текущей строки")
            button.ensurePolished()
            actions.addWidget(button,index//2,index%2)
            # Evaluate every semantic caption after parenting/polishing.
            # Even the old "short" captions can exceed the column budget.
            _fit_action_caption(button,captions,button_budget)
            button.clicked.connect(action)
            self.controls.append(button)
        layout.addLayout(actions)
        # Share a row under vertical pressure. Keep the split controls at
        # full width and preserve native minima for both scrolling views.
        # Include the status line before the worker populates its label.
        self.status.setMinimumHeight(self.status.fontMetrics().height())
        if layout.minimumSize().height()+self.status.fontMetrics().lineSpacing()>720:
            index=layout.indexOf(self.receipts)
            layout.removeWidget(self.receipts)
            layout.removeWidget(self.detail)
            views=QHBoxLayout()
            views.setSpacing(layout.spacing())
            views.addWidget(self.receipts,3)
            views.addWidget(self.detail,2)
            layout.insertLayout(index,views)
        self.detail.setAccessibleName("Сведения о датасете")
        self.receipts.itemSelectionChanged.connect(self.refresh_groups)
        self.load_receipts()

    def open_keypoints(self):
        from desktop.keypoint_dataset_manager import KeypointDatasetManagerDialog
        from backend.studio.mock_review import REVIEWERS
        KeypointDatasetManagerDialog(self.registry.authority,REVIEWERS[self.reviewer],
                                     self,reviewer=self.reviewer).exec()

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
                        result.append((row,None,"CV2D · Split Recipe → Freeze → экспорт версии в ZIP (не legacy)"))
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
                    group=meta["groupId"]
                    caption=f"{meta['sourceOrigin']} | {row['userId']} | rev {receipt['revision']} | "
                    item = QListWidgetItem(caption+_group_caption(group))
                    item.setToolTip(caption+group)
                    item.setData(Qt.ItemDataRole.UserRole,(row["userId"],row["operationId"],group))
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
            label=_GroupLabel(group)
            row.addWidget(label,1)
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

    def configure_recipe(self):
        self.recipe_plan=None
        dataset=self.dataset_id.text().strip()
        def choose(policies):
            if not policies:
                QMessageBox.information(self,"CV2D Recipe","Нет опубликованных политик проекта.");return
            dialog=QDialog(self);dialog.setWindowTitle("CV2D · Dataset Split Recipe")
            form=QFormLayout(dialog);selector=QComboBox()
            for sha,p in policies:selector.addItem(p["taskProfile"]+" · "+p["domain"],sha)
            form.addRow("Task Policy",selector)
            train=QSpinBox();train.setRange(1,100);train.setValue(100)
            val=QSpinBox();val.setRange(0,99);test=QSpinBox();test.setRange(0,99)
            seed=QSpinBox();seed.setRange(0,2147483647);seed.setValue(42)
            for label,field in (("TRAIN %",train),("VAL %",val),("TEST %",test),("Seed",seed)):form.addRow(label,field)
            note=QLabel("100/0/0 — только исходный пул, без фиксации split. Для Freeze задайте рецепт с VAL или TEST. Группы источников и точные дубликаты неделимы. Межвыборочные dHash-кандидаты блокируют Freeze до разрешения риска.")
            note.setWordWrap(True);form.addRow(note)
            buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel)
            buttons.accepted.connect(dialog.accept);buttons.rejected.connect(dialog.reject);form.addRow(buttons)
            if dialog.exec()!=QDialog.DialogCode.Accepted:return
            from backend.studio.cv2d_dataset_recipe import recipe
            try:value=recipe(train.value(),val.value(),test.value(),seed.value())
            except ValueError as exc:QMessageBox.warning(self,"CV2D Recipe",str(exc));return
            policy_sha=selector.currentData()
            def success(plan):
                self.recipe_plan=(dataset,value,policy_sha,plan)
                self.detail.setPlainText(json.dumps(plan,ensure_ascii=False,indent=2))
                self.status.setText(f"TRAIN Pool: {plan['poolCount']} · "+str(plan["counts"]))
            self.run_task(lambda control:self.registry.preview_recipe(self.reviewer,dataset,value,policy_sha,checkpoint=control.checkpoint),success)
        self.run_task(lambda control:self.registry.recipe_policies(self.reviewer),choose)

    def freeze_recipe(self):
        if self.recipe_plan is None:
            QMessageBox.warning(self,"CV2D Recipe","Сначала выполните Preview рецепта.");return
        dataset,value,policy_sha,plan=self.recipe_plan
        if any(w.startswith("NEAR_DUPLICATE_REVIEW_REQUIRED:") for w in plan["warnings"]):
            QMessageBox.warning(self,"CV2D Recipe","Freeze заблокирован: найдены возможные дубликаты между выборками. Проверьте кандидатов в Preview; автоматического допуска нет.");return
        if dataset!=self.dataset_id.text().strip() or plan["expectedVersion"]!=self.version.value() or plan["collectionOnly"] or not plan["items"] or plan["warnings"]:
            QMessageBox.warning(self,"CV2D Recipe","Проверьте ID, версию и непустые выборки. Collection Only не фиксируется.");return
        if QMessageBox.question(self,"CV2D Recipe","Зафиксировать точный план? Split групп неизменяем в следующих версиях.")!=QMessageBox.StandardButton.Yes:return
        def operation(control):
            return self.registry.freeze_recipe(self.reviewer,dataset,value,policy_sha,plan["planSha256"],checkpoint=control.checkpoint,before_commit=control.publish)
        def success(result):
            self.recipe_plan=None;self.show_snapshot(result)
        self.run_task(operation,success)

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
