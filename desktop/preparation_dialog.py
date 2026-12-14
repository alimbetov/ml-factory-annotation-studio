"""Native CropMaster-inspired preview; never mutates source."""
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QFormLayout,QLabel,QSpinBox,QDoubleSpinBox,
                               QCheckBox,QComboBox,QPushButton,QDialogButtonBox,QWidget)
from PySide6.QtGui import QPixmap,QPainter,QColor,QPen
from PySide6.QtCore import Qt,QRectF,Signal
from backend.studio.preparation import Recipe, render
from backend.studio.dimensionality import PROFILES, projected_size

class CropCanvas(QWidget):
    """Selection in rotated canonical pixels, independent of widget scale."""
    selected=Signal(int,int,int,int)

    def __init__(self,parent=None):
        super().__init__(parent)
        self.setMinimumSize(420,240)
        self.pix=QPixmap()
        self.bounds=None
        self.fixed=None
        self.start=None
        self.current=None

    def set_image(self,data):
        pix=QPixmap()
        if not pix.loadFromData(data): raise ValueError("Crop preview decode failed")
        self.pix=pix
        self.start=self.current=None
        self.update()

    def image_rect(self):
        if self.pix.isNull(): return QRectF()
        scale=min(self.width()/self.pix.width(),self.height()/self.pix.height())
        w,h=self.pix.width()*scale,self.pix.height()*scale
        return QRectF((self.width()-w)/2,(self.height()-h)/2,w,h)

    def pixel(self,point):
        r=self.image_rect()
        return (max(0,min(self.pix.width(),round((point.x()-r.x())*self.pix.width()/r.width()))),
                max(0,min(self.pix.height(),round((point.y()-r.y())*self.pix.height()/r.height()))))

    def selection(self,a,b):
        if self.fixed is not None:
            w,h=self.fixed
            if w>self.pix.width() or h>self.pix.height(): return None
            return (max(0,min(self.pix.width()-w,b[0]-w//2)),
                    max(0,min(self.pix.height()-h,b[1]-h//2)),w,h)
        x,y=min(a[0],b[0]),min(a[1],b[1])
        w,h=abs(a[0]-b[0]),abs(a[1]-b[1])
        return (x,y,w,h) if w and h else None

    def paintEvent(self,event):
        painter=QPainter(self)
        painter.fillRect(self.rect(),QColor("#22343d"))
        if self.pix.isNull(): return
        r=self.image_rect()
        painter.drawPixmap(r,self.pix,QRectF(self.pix.rect()))
        bounds=self.selection(self.start,self.current) if self.start is not None else self.bounds
        if bounds:
            x,y,w,h=bounds
            sx,sy=r.width()/self.pix.width(),r.height()/self.pix.height()
            painter.setPen(QPen(QColor("#ff6565"),2))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(QRectF(r.x()+x*sx,r.y()+y*sy,w*sx,h*sy))

    def mousePressEvent(self,event):
        if event.button()==Qt.MouseButton.LeftButton and self.image_rect().contains(event.position()):
            self.start=self.current=self.pixel(event.position())
            self.update()

    def mouseMoveEvent(self,event):
        if self.start is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.current=self.pixel(event.position())
            self.update()

    def mouseReleaseEvent(self,event):
        if self.start is not None and event.button()==Qt.MouseButton.LeftButton:
            bounds=self.selection(self.start,self.pixel(event.position()))
            self.start=self.current=None
            if bounds:
                self.bounds=bounds
                self.selected.emit(*bounds)
            self.update()


class PreparationDialog(QDialog):
    def __init__(self,png,parent=None,*,strict=False,target_sizes=None):
        super().__init__(parent)
        self.strict=strict
        self.target_sizes=None if target_sizes is None else {tuple(size) for size in target_sizes}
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
        self.preset=QComboBox();self.preset.addItems(["Custom","256","512","640","1024","2048"]);form.addRow("Crop preset",self.preset)
        self.preset.currentTextChanged.connect(self.apply_preset)
        self.brightness=factor("Яркость");self.contrast=factor("Контраст");self.gamma=factor("Gamma")
        self.resize=QCheckBox("Изменить размер");form.addRow(self.resize);self.resize.toggled.connect(self.invalidate)
        self.ow=integer("Output width",1,8192,512);self.oh=integer("Output height",1,8192,512)
        self.fit=QComboBox();self.fit.addItems(["CONTAIN","LETTERBOX"]);form.addRow("Fit",self.fit);self.fit.currentIndexChanged.connect(self.invalidate)
        self.output_profile=QComboBox();self.output_profile.addItems(["Custom",*[name for name,size in PROFILES.items() if self.target_sizes is None or size in self.target_sizes]]);form.addRow("ROI profile 1:1" if strict else "Output profile v1 (Letterbox)",self.output_profile)
        self.output_profile.currentTextChanged.connect(self.apply_output_profile)
        self.crop_canvas=CropCanvas();layout.addWidget(self.crop_canvas)
        self.crop_canvas.selected.connect(self.select_crop)
        refresh_crop=QPushButton("Обновить исходник / поворот для Crop");refresh_crop.clicked.connect(self.refresh_crop);layout.addWidget(refresh_crop)
        self.rotation.valueChanged.connect(self.clear_crop_view)
        self.preview=QLabel();self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter);layout.addWidget(self.preview)
        self.info=QLabel("Проверьте предпросмотр перед сохранением.");layout.addWidget(self.info)
        button=QPushButton("Предпросмотр");button.clicked.connect(self.render_preview);layout.addWidget(button)
        self.buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel)
        self.buttons.accepted.connect(self.accept);self.buttons.rejected.connect(self.reject);layout.addWidget(self.buttons)
        if strict:
            self.crop.setChecked(True)
            self.crop.setEnabled(False)
            for widget in (self.rotation,self.brightness,self.contrast,self.gamma,self.resize,self.ow,self.oh,self.fit):
                widget.setEnabled(False)
            self.info.setText("SARA: выберите прямую ROI из оригинала, масштаб 1:1.")
        self.refresh_crop()
        self.invalidate()

    def clear_crop_view(self,*_):
        self.crop_canvas.pix=QPixmap();self.crop_canvas.start=self.crop_canvas.current=None;self.crop_canvas.update()

    def refresh_crop(self):
        try:
            data,_,_=render(self.png,Recipe(rotation=self.rotation.value()))
            self.crop_canvas.set_image(data)
            self.sync_crop()
        except Exception as exc:
            self.clear_crop_view();self.info.setText(str(exc))

    def sync_crop(self):
        if hasattr(self,"crop_canvas"):
            preset=self.preset.currentText()
            self.crop_canvas.fixed=None if preset=="Custom" else (int(preset),int(preset))
            self.crop_canvas.bounds=(self.x.value(),self.y.value(),self.w.value(),self.h.value()) if self.crop.isChecked() else None
            self.crop_canvas.update()

    def select_crop(self,x,y,w,h):
        self.x.setValue(x);self.y.setValue(y);self.w.setValue(w);self.h.setValue(h);self.crop.setChecked(True)
        self.invalidate()

    def invalidate(self,*_):
        self.recipe=None;self.preview_sha=None
        self.sync_crop()
        if hasattr(self,"buttons"):
            self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(False)
            self.preview.clear();self.info.setText("Параметры изменены — обновите предпросмотр.")

    def apply_preset(self,value):
        if value!="Custom":
            self.w.setValue(int(value));self.h.setValue(int(value));self.crop.setChecked(True)
        self.invalidate()

    def apply_output_profile(self,value):
        if value in PROFILES:
            w,h=PROFILES[value]
            if self.strict:
                self.preset.setCurrentText(value)
                self.w.setValue(w);self.h.setValue(h);self.crop.setChecked(True)
            else:
                self.resize.setChecked(True);self.ow.setValue(w);self.oh.setValue(h);self.fit.setCurrentText("LETTERBOX")
        self.invalidate()

    def render_preview(self):
        self.invalidate()
        try:
            recipe=Recipe(self.rotation.value(),(self.x.value(),self.y.value(),self.w.value(),self.h.value()) if self.crop.isChecked() else None,
                          self.brightness.value(),self.contrast.value(),self.gamma.value(),
                          (self.ow.value(),self.oh.value()) if self.resize.isChecked() else None,self.fit.currentText())
            if self.strict:
                from backend.studio.standardization import render_strict
                data,size,meta=render_strict(self.png,recipe)
                if self.output_profile.currentText() in PROFILES and size!=PROFILES[self.output_profile.currentText()]:
                    raise ValueError("STANDARDIZATION_QUALITY_GATE: TARGET_DIMENSION_PROFILE_MISMATCH")
                if self.target_sizes is not None and size not in self.target_sizes:
                    raise ValueError("PROJECT_AUGMENTATION_POLICY: TARGET_SIZE_NOT_ALLOWED")
            else:
                data,size,meta=render(self.png,recipe)
            pix=QPixmap();pix.loadFromData(data)
            if pix.isNull(): raise ValueError("Preview decode failed")
            self.preview.setPixmap(pix.scaled(420,280,Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.SmoothTransformation))
            message=f"{size[0]} × {size[1]} px · новый независимый вариант"
            resize_step=next((s for s in meta["steps"] if s["operation"]=="RESIZE_CONTAIN"),None)
            if resize_step:
                risk=projected_size(*resize_step["inputSize"],*resize_step["outputSize"])
                if min(risk["scaleX"],risk["scaleY"])<1:
                    message+=f"\nДля ≥8 px после resize объект до resize должен быть ≥{risk['sourceMinWidthForTarget']} × {risk['sourceMinHeightForTarget']} px. Мелкие детали могут исчезнуть; рассмотрите Crop/ROI."
            self.info.setWordWrap(True);self.info.setText(message)
            self.recipe=recipe;self.preview_sha=meta["outputSha256"]
            self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(True)
        except Exception as exc:
            self.info.setText(str(exc))
