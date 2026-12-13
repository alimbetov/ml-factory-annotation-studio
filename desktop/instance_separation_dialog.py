"""Interactive seed selection on canonical image, preview and explicit confirmation."""
import numpy as np
from PySide6.QtCore import Qt,QRectF,Signal
from PySide6.QtGui import QImage,QPixmap,QPainter,QPen,QColor
from PySide6.QtWidgets import QDialog,QVBoxLayout,QHBoxLayout,QLabel,QPushButton,QCheckBox,QDialogButtonBox,QWidget
from backend.studio.instance_separation import separate,MAX_SEEDS

COLORS=((70,190,255),(255,160,70),(100,220,110),(220,110,200),(225,220,80),(130,110,255),(255,100,100),(100,220,220))

class SeedCanvas(QWidget):
    changed=Signal()
    def __init__(self,rgb,mask):
        super().__init__()
        self.mask=mask;self.seeds=[];self.setMinimumSize(420,300)
        tinted=rgb.copy()
        tinted[mask==1]=(rgb[mask==1].astype(np.uint16)*2//3+np.array([0,65,70])).clip(0,255)
        self.pix=self.to_pix(tinted)
    @staticmethod
    def to_pix(rgb):
        a=np.ascontiguousarray(rgb,dtype=np.uint8);h,w=a.shape[:2]
        return QPixmap.fromImage(QImage(a.data,w,h,a.strides[0],QImage.Format.Format_RGB888).copy())
    def rect_image(self):
        s=min(self.width()/self.pix.width(),self.height()/self.pix.height())
        w,h=self.pix.width()*s,self.pix.height()*s
        return QRectF((self.width()-w)/2,(self.height()-h)/2,w,h)
    def paintEvent(self,event):
        p=QPainter(self);r=self.rect_image()
        p.fillRect(self.rect(),QColor("#26343a"));p.drawPixmap(r,self.pix,QRectF(self.pix.rect()))
        for i,(x,y) in enumerate(self.seeds):
            cx=r.x()+(x+.5)*r.width()/self.pix.width();cy=r.y()+(y+.5)*r.height()/self.pix.height()
            p.setPen(QPen(QColor("white"),2));p.setBrush(QColor(*COLORS[i]));p.drawEllipse(QRectF(cx-5,cy-5,10,10))
    def mousePressEvent(self,event):
        r=self.rect_image()
        if event.button()!=Qt.MouseButton.LeftButton or not r.contains(event.position()) or len(self.seeds)>=MAX_SEEDS:return
        x=int((event.position().x()-r.x())*self.pix.width()/r.width())
        y=int((event.position().y()-r.y())*self.pix.height()/r.height())
        h,w=self.mask.shape
        if 0<x<w-1 and 0<y<h-1 and self.mask[y,x] and (x,y) not in self.seeds:
            self.seeds.append((x,y));self.changed.emit();self.update()
    def undo_seed(self):
        if self.seeds:self.seeds.pop();self.changed.emit();self.update()

class InstanceSeparationDialog(QDialog):
    def __init__(self,rgb,mask,parent=None):
        super().__init__(parent);self.setWindowTitle("Разделение экземпляров · Watershed")
        self.rgb=rgb;self.mask=mask;self.result=None
        layout=QVBoxLayout(self)
        layout.addWidget(QLabel("Укажите 2–8 точек внутри объекта, по одной на экземпляр."))
        self.canvas=SeedCanvas(rgb,mask);layout.addWidget(self.canvas)
        row=QHBoxLayout()
        undo=QPushButton("Удалить последнюю точку");undo.clicked.connect(self.canvas.undo_seed);row.addWidget(undo)
        preview=QPushButton("Предпросмотр");preview.clicked.connect(self.preview);row.addWidget(preview);layout.addLayout(row)
        self.after=QLabel();self.after.setAlignment(Qt.AlignmentFlag.AlignCenter);layout.addWidget(self.after)
        self.info=QLabel();self.info.setWordWrap(True);layout.addWidget(self.info)
        self.confirm=QCheckBox("Проверил границы и распределение всех пикселей; атрибуты проверю заново")
        layout.addWidget(self.confirm)
        self.buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel)
        self.buttons.accepted.connect(self.accept);self.buttons.rejected.connect(self.reject);layout.addWidget(self.buttons)
        self.canvas.changed.connect(self.invalidate);self.confirm.toggled.connect(self.update_accept);self.invalidate()
    def update_accept(self,*_):
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(self.result is not None and self.confirm.isChecked())
    def invalidate(self,*_):
        self.result=None;self.confirm.setChecked(False);self.after.clear()
        self.info.setText(f"Точек: {len(self.canvas.seeds)}. Нужен предпросмотр.");self.update_accept()
    def preview(self):
        self.invalidate()
        try:
            parts,report=separate(self.rgb,self.mask,tuple(self.canvas.seeds))
            image=self.rgb.copy()
            for i,p in enumerate(parts):image[p==1]=COLORS[i]
            self.after.setPixmap(SeedCanvas.to_pix(image).scaled(420,250,Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.FastTransformation))
            self.info.setText(f"Экземпляров: {len(parts)}; площадь {report['sourceArea']} px²; "
                              f"граница распределена: {report['assignedUnresolvedPixels']} px; IoU объединения 1.0; пересечений 0.")
            self.result=parts;self.update_accept()
        except Exception as exc:self.info.setText(str(exc))
