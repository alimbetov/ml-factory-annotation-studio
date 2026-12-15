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
        self.hover_bounds=None
        self.setMouseTracking(True)

    def set_image(self,data):
        pix=QPixmap()
        if not pix.loadFromData(data): raise ValueError("Crop preview decode failed")
        self.pix=pix
        self.start=self.current=None
        self.hover_bounds=None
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
        def outline(bounds, color, style):
            if not bounds:return
            x,y,w,h=bounds
            sx,sy=r.width()/self.pix.width(),r.height()/self.pix.height()
            painter.setPen(QPen(QColor(color),2,style))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(QRectF(r.x()+x*sx,r.y()+y*sy,w*sx,h*sy))
        outline(self.bounds,"#56d5a0",Qt.PenStyle.SolidLine)
        tentative=self.selection(self.start,self.current) if self.start is not None else self.hover_bounds
        if tentative!=self.bounds:
            outline(tentative,"#ff6565",Qt.PenStyle.DashLine)

    def mousePressEvent(self,event):
        if event.button()==Qt.MouseButton.LeftButton and self.image_rect().contains(event.position()):
            self.start=self.current=self.pixel(event.position())
            self.update()

    def mouseMoveEvent(self,event):
        if self.start is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.current=self.pixel(event.position())
        elif self.fixed is not None and self.image_rect().contains(event.position()):
            p=self.pixel(event.position())
            self.hover_bounds=self.selection(p,p)
        else:
            self.hover_bounds=None
        self.update()

    def leaveEvent(self,event):
        self.hover_bounds=None
        self.update()
        super().leaveEvent(event)

    def mouseReleaseEvent(self,event):
        if self.start is not None and event.button()==Qt.MouseButton.LeftButton:
            bounds=self.selection(self.start,self.pixel(event.position()))
            self.start=self.current=None
            self.hover_bounds=None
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
        self.setWindowTitle("CropMaster — подготовка ROI 1:1" if strict else "Подготовка изображения")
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
        allowed=[name for name,size in PROFILES.items() if self.target_sizes is None or size in self.target_sizes]
        self.preset=QComboBox();self.preset.addItems(["Custom",*(allowed if strict else PROFILES)]);form.addRow("Crop preset",self.preset)
        self.preset.currentTextChanged.connect(self.apply_preset)
        self.brightness=factor("Яркость");self.contrast=factor("Контраст");self.gamma=factor("Gamma")
        self.resize_enabled=QCheckBox("Изменить размер");form.addRow(self.resize_enabled);self.resize_enabled.toggled.connect(self.invalidate)
        self.ow=integer("Output width",1,8192,512);self.oh=integer("Output height",1,8192,512)
        self.fit=QComboBox();self.fit.addItems(["CONTAIN","LETTERBOX"]);form.addRow("Fit",self.fit);self.fit.currentIndexChanged.connect(self.invalidate)
        self.output_profile=QComboBox();self.output_profile.addItems(["Custom",*allowed]);form.addRow("Целевой размер ROI (px)" if strict else "Output profile v1 (Letterbox)",self.output_profile)
        self.output_profile.currentTextChanged.connect(self.apply_output_profile)
        self.crop_canvas=CropCanvas();layout.addWidget(self.crop_canvas)
        self.crop_canvas.selected.connect(self.commit_selection)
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
            for widget in (self.rotation,self.brightness,self.contrast,self.gamma,self.resize_enabled,self.ow,self.oh,self.fit,self.crop,self.preset):
                widget.setEnabled(False)
                widget.hide()
                label=form.labelForField(widget)
                if label is not None:label.hide()
            refresh_crop.hide()
            row=form.takeRow(self.output_profile)
            if row.labelItem is not None:
                row.labelItem.widget().hide()
                row.labelItem.widget().deleteLater()
            form.insertRow(0,"Целевой размер ROI (px)",self.output_profile)
            self.info.setWordWrap(True)
            self.buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Создать ROI и аннотировать")
        self.refresh_crop()
        if strict and not self.crop_canvas.pix.isNull():
            fitting=[name for name in allowed if PROFILES[name][0]<=self.crop_canvas.pix.width()
                     and PROFILES[name][1]<=self.crop_canvas.pix.height()]
            if fitting:
                self.output_profile.setCurrentText("512" if "512" in fitting else fitting[0])
            elif self.target_sizes:
                possible=sorted(s for s in self.target_sizes if s[0]<=self.crop_canvas.pix.width() and s[1]<=self.crop_canvas.pix.height())
                if possible:self.w.setValue(possible[0][0]);self.h.setValue(possible[0][1])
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
            self.crop_canvas.fixed=(self.w.value(),self.h.value()) if self.strict else (None if preset=="Custom" else (int(preset),int(preset)))
            self.crop_canvas.hover_bounds=None
            bounds=(self.x.value(),self.y.value(),self.w.value(),self.h.value()) if self.crop.isChecked() else None
            self.crop_canvas.bounds=bounds
            self.crop_canvas.update()
            if self.strict:
                custom=self.output_profile.currentText()=="Custom"
                # Numeric fields remain editable for custom dimensions only.
                self.w.setEnabled(custom);self.h.setEnabled(custom)

    def select_crop(self,x,y,w,h):
        if self.strict and self.output_profile.currentText() in PROFILES and PROFILES[self.output_profile.currentText()]!=(w,h):
            self.output_profile.setCurrentText("Custom")
        self.x.setValue(x);self.y.setValue(y);self.w.setValue(w);self.h.setValue(h);self.crop.setChecked(True)
        self.invalidate()

    def commit_selection(self,x,y,w,h):
        self.select_crop(x,y,w,h)
        if self.strict:self.render_preview()

    def invalidate(self,*_):
        self.recipe=None;self.preview_sha=None
        self.sync_crop()
        if hasattr(self,"buttons"):
            self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(False)
            self.preview.clear()
            if self.strict:
                self.info.setText("Выберите размер, наведите рамку и щёлкните по оригиналу. Зелёная рамка — выбранная ROI. Масштаб 1:1.")
                pix=self.crop_canvas.pix
                if not pix.isNull() and (self.w.value()>pix.width() or self.h.value()>pix.height()):
                    self.info.setText("Выбранный размер больше оригинала. Выберите меньший размер; увеличение запрещено.")
            else:self.info.setText("Параметры изменены — обновите предпросмотр.")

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
                if not self.crop_canvas.pix.isNull():
                    self.x.setValue(min(self.x.value(),max(0,self.crop_canvas.pix.width()-w)))
                    self.y.setValue(min(self.y.value(),max(0,self.crop_canvas.pix.height()-h)))
            else:
                self.resize_enabled.setChecked(True);self.ow.setValue(w);self.oh.setValue(h);self.fit.setCurrentText("LETTERBOX")
        elif self.strict:
            self.preset.setCurrentText("Custom")
        self.invalidate()

    def render_preview(self):
        self.invalidate()
        try:
            recipe=Recipe(self.rotation.value(),(self.x.value(),self.y.value(),self.w.value(),self.h.value()) if self.crop.isChecked() else None,
                          self.brightness.value(),self.contrast.value(),self.gamma.value(),
                          (self.ow.value(),self.oh.value()) if self.resize_enabled.isChecked() else None,self.fit.currentText())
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
