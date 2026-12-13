"""Native CropMaster-inspired preview; never mutates source."""
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QFormLayout,QLabel,QSpinBox,QDoubleSpinBox,
                               QCheckBox,QComboBox,QPushButton,QDialogButtonBox)
from PySide6.QtGui import QPixmap
from PySide6.QtCore import Qt
from backend.studio.preparation import Recipe, render

class PreparationDialog(QDialog):
    def __init__(self,png,parent=None):
        super().__init__(parent)
        self.png=png
        self.recipe=None
        self.preview_sha=None
        self.setWindowTitle("Подготовка изображения")
        layout=QVBoxLayout(self)
        form=QFormLayout()
        layout.addLayout(form)
        def integer(label,lo,hi,value):
            widget=QSpinBox();widget.setRange(lo,hi);widget.setValue(value)
            form.addRow(label,widget);widget.valueChanged.connect(self.invalidate)
            return widget
        def factor(label):
            widget=QDoubleSpinBox();widget.setRange(.5,2);widget.setSingleStep(.05);widget.setValue(1)
            form.addRow(label,widget);widget.valueChanged.connect(self.invalidate)
            return widget
        self.rotation=integer("Поворот против часовой (°)",0,359,0)
        self.crop=QCheckBox("Применить crop после поворота");form.addRow(self.crop)
        self.crop.toggled.connect(self.invalidate)
        self.x=integer("Crop X",0,60000,0);self.y=integer("Crop Y",0,60000,0)
        self.w=integer("Crop ширина",1,60000,256);self.h=integer("Crop высота",1,60000,256)
        self.preset=QComboBox();self.preset.addItems(["Custom","256","512","1024"]);form.addRow("Crop preset",self.preset)
        self.preset.currentTextChanged.connect(self.apply_preset)
        self.brightness=factor("Яркость");self.contrast=factor("Контраст");self.gamma=factor("Gamma")
        self.resize=QCheckBox("Изменить размер");form.addRow(self.resize);self.resize.toggled.connect(self.invalidate)
        self.ow=integer("Output width",1,8192,512);self.oh=integer("Output height",1,8192,512)
        self.fit=QComboBox();self.fit.addItems(["CONTAIN","LETTERBOX"]);form.addRow("Fit",self.fit);self.fit.currentIndexChanged.connect(self.invalidate)
        self.preview=QLabel();self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter);layout.addWidget(self.preview)
        self.info=QLabel("Проверьте предпросмотр перед сохранением.");layout.addWidget(self.info)
        button=QPushButton("Предпросмотр");button.clicked.connect(self.render_preview);layout.addWidget(button)
        self.buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel)
        self.buttons.accepted.connect(self.accept);self.buttons.rejected.connect(self.reject);layout.addWidget(self.buttons)
        self.invalidate()

    def invalidate(self,*_):
        self.recipe=None;self.preview_sha=None
        if hasattr(self,"buttons"):
            self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(False)
            self.preview.clear();self.info.setText("Параметры изменены — обновите предпросмотр.")

    def apply_preset(self,value):
        if value!="Custom":
            self.w.setValue(int(value));self.h.setValue(int(value));self.crop.setChecked(True)
        self.invalidate()

    def render_preview(self):
        self.invalidate()
        try:
            recipe=Recipe(self.rotation.value(),(self.x.value(),self.y.value(),self.w.value(),self.h.value()) if self.crop.isChecked() else None,
                          self.brightness.value(),self.contrast.value(),self.gamma.value(),
                          (self.ow.value(),self.oh.value()) if self.resize.isChecked() else None,self.fit.currentText())
            data,size,meta=render(self.png,recipe)
            pix=QPixmap();pix.loadFromData(data)
            if pix.isNull(): raise ValueError("Preview decode failed")
            self.preview.setPixmap(pix.scaled(420,280,Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.SmoothTransformation))
            self.info.setText(f"{size[0]} × {size[1]} px · новый независимый вариант")
            self.recipe=recipe;self.preview_sha=meta["outputSha256"]
            self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(True)
        except Exception as exc:
            self.info.setText(str(exc))
