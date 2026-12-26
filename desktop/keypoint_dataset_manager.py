"""Shared native MOCK Keypoints Dataset Manager for editor and reviewer."""
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QFormLayout,QLabel,QComboBox,QLineEdit,
    QScrollArea,QWidget,QPushButton,QMessageBox,QSpinBox,QFileDialog)
from backend.studio.mock_review import REVIEWERS
from backend.studio.cv2d_keypoint_managed_dataset import (managed_approved_entries,
    managed_dataset_version,publish_managed_keypoint_dataset,export_managed_dataset_zip)
from desktop.keypoint_augmentation import KeypointAugmentationDialog


class KeypointDatasetManagerDialog(QDialog):
    def __init__(self,authority,project,parent=None,*,reviewer=None,selected_asset=None):
        super().__init__(parent)
        self.authority,self.project=authority,project
        self.selected_asset=selected_asset
        self.setWindowTitle("Dataset Manager · Keypoints · MOCK")
        self.resize(720,560)
        layout=QVBoxLayout(self)
        note=QLabel("Утверждённые материалы проекта, включая разные изображения. "
                    "Назначьте TRAIN / VAL / TEST; производные только TRAIN. "
                    "Требуется одна совместимая схема. Версии сохраняются автоматически. PREPARATION_ONLY.")
        note.setWordWrap(True);layout.addWidget(note)
        form=QFormLayout()
        self.reviewer=QComboBox()
        self.reviewer.addItems([r for r,p in REVIEWERS.items() if p==project])
        if reviewer is not None:
            if REVIEWERS.get(reviewer)!=project:raise PermissionError("Independent MOCK reviewer required")
            self.reviewer.setCurrentText(reviewer);self.reviewer.setEnabled(False)
        form.addRow("MOCK reviewer",self.reviewer)
        self.dataset_id=QLineEdit("keypoints-dataset");form.addRow("Датасет",self.dataset_id)
        self.version=QSpinBox();self.version.setRange(0,0);form.addRow("Версия для экспорта",self.version)
        self.current=QLabel("—");form.addRow("Последняя версия",self.current)
        layout.addLayout(form)
        self.scroll=QScrollArea();self.scroll.setWidgetResizable(True);layout.addWidget(self.scroll,1)
        self.status=QLabel();self.status.setWordWrap(True);layout.addWidget(self.status)
        self.refresh=QPushButton("Обновить материалы");self.create=QPushButton("Зафиксировать следующую версию")
        self.export=QPushButton("Сохранить dataset.zip…")
        for button,callback in ((self.refresh,self.reload),(self.create,self.create_version),(self.export,self.export_zip)):
            layout.addWidget(button);button.clicked.connect(callback)
        self.reviewer.currentTextChanged.connect(self.reload)
        self.dataset_id.editingFinished.connect(self.refresh_version)
        self.rows=[];self.expected=None;self.version_id=None
        self.reload()

    def run_operation(self,operation,label):
        dialog=KeypointAugmentationDialog(self,operation,title="Keypoints · датасет",label=label)
        dialog.exec()
        if dialog.job.error:
            self.status.setText(str(dialog.job.error));return None
        return dialog.job.result

    def refresh_version(self):
        self.expected=None;self.version_id=None
        self.create.setEnabled(False);self.export.setEnabled(False)
        try:
            self.expected=managed_dataset_version(self.authority,self.reviewer.currentText(),self.dataset_id.text())
            self.version_id=self.dataset_id.text()
            self.current.setText(str(self.expected))
            self.version.setRange(1 if self.expected else 0,self.expected)
            self.version.setValue(self.expected)
            self.create.setEnabled(bool(self.rows))
            self.export.setEnabled(bool(self.expected))
        except Exception as exc:self.status.setText(str(exc))

    def reload(self,*_):
        self.rows=[]
        panel=QWidget();form=QFormLayout(panel)
        self.scroll.setWidget(panel)
        reviewer=self.reviewer.currentText()
        result=self.run_operation(lambda control:managed_approved_entries(self.authority,reviewer,checkpoint=control.checkpoint,include_unavailable=True),
                                  "Keypoints approved materials")
        if result is not None:
            for entry in result:
                combo=QComboBox()
                combo.addItems(["Не включать","TRAIN","VAL","TEST"])
                label=f'{entry["name"]} · r{entry["revision"]} · {entry["session"].user_id}'
                if entry.get("unavailable"):
                    reason=QLabel("Недоступно: "+entry["unavailable"]);reason.setWordWrap(True)
                    form.addRow(label,reason);continue
                if entry["identifier"]==self.selected_asset:combo.setCurrentIndex(1)
                form.addRow(label,combo)
                self.rows.append((entry,combo))
            self.status.setText(f"Доступно утверждённых материалов: {len(self.rows)}")
        self.refresh_version()

    def create_version(self):
        if not self.create.isEnabled():return
        if self.dataset_id.text()!=self.version_id:
            self.refresh_version();return
        reviewer,dataset_id,expected=self.reviewer.currentText(),self.dataset_id.text(),self.expected
        selections=[(entry["session"].user_id,entry["receipt"]["operationId"],entry["receipt"]["receiptId"],combo.currentText())
                    for entry,combo in self.rows if combo.currentIndex()>0]
        if not selections:self.status.setText("Выберите материалы и выборки.");return
        if QMessageBox.question(self,"Keypoints","Зафиксировать новую версию от имени выбранного MOCK reviewer? "
                "Другие MOCK-клиенты остановлены.")!=QMessageBox.StandardButton.Yes:return
        result=self.run_operation(lambda control:publish_managed_keypoint_dataset(self.authority,reviewer=reviewer,
            dataset_id=dataset_id,expected_version=expected,selections=selections,
            checkpoint=control.checkpoint,before_publish=control.publish),"Keypoints dataset freeze")
        if result:
            self.status.setText(f'Версия {result["version"]} сохранена · материалов: {result["items"]}.')
            self.refresh_version()

    def export_zip(self):
        if not self.export.isEnabled():return
        if self.dataset_id.text()!=self.version_id:
            self.refresh_version();return
        reviewer,dataset_id,version=self.reviewer.currentText(),self.dataset_id.text(),self.version.value()
        path,_=QFileDialog.getSaveFileName(self,"Сохранить датасет COCO","dataset.zip","ZIP (*.zip)")
        if not path:return
        result=self.run_operation(lambda control:export_managed_dataset_zip(self.authority,reviewer,dataset_id,
            version,path,checkpoint=control.checkpoint,before_publish=control.publish),"Keypoints dataset ZIP")
        if result:self.status.setText(f"Датасет сохранён · {result}")
