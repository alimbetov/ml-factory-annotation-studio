"""Explicit, read-only COCO import preview followed by a draft-only commit."""
import re
from pathlib import Path

from PySide6.QtWidgets import (QDialog, QFileDialog, QFormLayout, QHBoxLayout, QLabel,
    QLineEdit, QMessageBox, QPushButton, QTextEdit, QVBoxLayout)
from backend.studio.coco_import_preview import MAX_JSON, positive_id
from backend.studio.images import MAX_BYTES
from backend.studio.training_class_mapping import digest, json_object, require
from backend.studio.cv2d_keypoint_import import read_keypoint_import_preview, apply_keypoint_import


def _read_file(path,limit):
    with Path(path).open("rb") as f:
        raw=f.read(limit+1)
    require(0<len(raw)<=limit,"KEYPOINT_IMPORT_FILE_SIZE")
    return raw


def _id_map(value):
    require(type(value) is dict and all(re.fullmatch(r"[1-9][0-9]{0,15}",k) for k in value),
            "KEYPOINT_IMPORT_MAPPING_IDS")
    return {positive_id(int(k)):v for k,v in value.items()}


class KeypointsImportDialog(QDialog):
    def __init__(self,parent,context):
        super().__init__(parent)
        self.context=context
        self.result=None
        self._prepared=None
        self.setWindowTitle("Импорт COCO Keypoints в черновик")
        self.resize(720,520)
        layout=QVBoxLayout(self)
        note=QLabel("Выберите COCO, точный канонический PNG и JSON сопоставления. "
                    "Геометрия и политика существующей ревизии сохраняются.")
        note.setWordWrap(True);layout.addWidget(note)
        form=QFormLayout()
        self.paths=[]
        for title,pattern in (("COCO JSON","JSON (*.json)"),("Канонический PNG","PNG (*.png)"),
                              ("Сопоставление","JSON (*.json)")):
            row=QHBoxLayout();field=QLineEdit();browse=QPushButton("Выбрать…")
            row.addWidget(field,1);row.addWidget(browse);form.addRow(title,row)
            self.paths.append(field)
            def choose(_=False,field=field,pattern=pattern):
                path,_=QFileDialog.getOpenFileName(self,"Выбрать файл",field.text(),pattern)
                if path:field.setText(path)
            browse.clicked.connect(choose)
            field.textChanged.connect(self._invalidate)
        layout.addLayout(form)
        self.summary=QLabel("Предварительный просмотр не выполнен.")
        self.summary.setWordWrap(True);layout.addWidget(self.summary)
        self.document=QTextEdit();self.document.setReadOnly(True);layout.addWidget(self.document,1)
        actions=QHBoxLayout()
        self.preview=QPushButton("Проверить и открыть JSON")
        self.commit=QPushButton("Создать черновик")
        self.commit.setEnabled(False)
        cancel=QPushButton("Отмена")
        for button in (self.preview,self.commit,cancel):actions.addWidget(button)
        layout.addLayout(actions)
        self.preview.clicked.connect(self._preview)
        self.commit.clicked.connect(self._commit)
        cancel.clicked.connect(self.reject)

    def _invalidate(self,*_):
        self._prepared=None
        if hasattr(self,"commit"):self.commit.setEnabled(False)

    def _preview(self):
        self._invalidate()
        self.document.clear()
        try:
            raw=_read_file(self.paths[0].text(),MAX_JSON)
            png=_read_file(self.paths[1].text(),MAX_BYTES)
            config_raw=_read_file(self.paths[2].text(),MAX_JSON)
            config=json_object(config_raw)
            require(set(config)=={"imageId","policySha256","categoryMap","instanceMap","sourceDefinitions"},
                    "KEYPOINT_IMPORT_MAPPING_FIELDS")
            request={"raw":raw,"reference_png":png,"image_id":positive_id(config["imageId"]),
                "policy_sha":config["policySha256"],"category_map":_id_map(config["categoryMap"]),
                "instance_map":_id_map(config["instanceMap"]),
                "source_definitions":_id_map(config["sourceDefinitions"])}
            preview=read_keypoint_import_preview(*self.context,request)
            self.document.setPlainText(raw.decode("utf-8"))
            self.summary.setText(f"Проверено. COCO SHA-256: {digest(raw)}. "
                                 f"Предпросмотр: {preview['previewSha256']}. "
                                 "v0 импортируется как NOT_LABELED.")
            self._prepared=(request,preview["previewSha256"],(digest(raw),digest(png),digest(config_raw)))
            self.commit.setEnabled(True)
        except Exception as exc:
            self.summary.setText(str(exc))

    def _commit(self):
        if self._prepared is None:return
        if QMessageBox.question(self,"Импорт Keypoints","Создать новую ревизию черновика?")!=QMessageBox.StandardButton.Yes:
            return
        request,sha,files=self._prepared
        try:
            current=(digest(_read_file(self.paths[0].text(),MAX_JSON)),
                     digest(_read_file(self.paths[1].text(),MAX_BYTES)),
                     digest(_read_file(self.paths[2].text(),MAX_JSON)))
            require(current==files,"KEYPOINT_IMPORT_FILES_CHANGED")
            self.result=apply_keypoint_import(*self.context,request,sha,confirmed=True)
        except Exception as exc:
            self._invalidate();self.summary.setText(str(exc));return
        self.accept()
