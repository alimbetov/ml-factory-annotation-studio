"""Human-confirmed preview of a selected object's raster changes."""
import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage,QPixmap
from PySide6.QtWidgets import QDialog,QVBoxLayout,QHBoxLayout,QLabel,QComboBox,QSpinBox,QPushButton,QDialogButtonBox,QCheckBox
from backend.studio.mask_postprocessing import propose,OPERATIONS


class MaskPostprocessDialog(QDialog):
    def __init__(self,mask,parent=None):
        super().__init__(parent)
        self.setWindowTitle("Постобработка выбранной маски")
        self.original=np.asarray(mask).copy()
        self.result=None
        layout=QVBoxLayout(self)
        self.operation=QComboBox()
        for label,code in zip(("Opening","Closing","Erosion","Dilation","Удалить малые компоненты","Заполнить малые отверстия"),OPERATIONS):
            self.operation.addItem(label,code)
        layout.addWidget(self.operation)
        self.value=QSpinBox();self.value.setRange(1,15);self.value.setValue(1);self.value.setSuffix(" px")
        layout.addWidget(self.value)
        row=QHBoxLayout()
        self.before=QLabel();self.after=QLabel()
        for label,title in ((self.before,"До"),(self.after,"После / изменения")):
            col=QVBoxLayout();col.addWidget(QLabel(title));col.addWidget(label);row.addLayout(col)
        layout.addLayout(row)
        self.info=QLabel();self.info.setWordWrap(True);layout.addWidget(self.info)
        self.confirm=QCheckBox("Проверил изменения; не удалены значимые мелкие объекты")
        layout.addWidget(self.confirm)
        button=QPushButton("Предпросмотр");button.clicked.connect(self.preview);layout.addWidget(button)
        self.buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel)
        self.buttons.accepted.connect(self.accept);self.buttons.rejected.connect(self.reject);layout.addWidget(self.buttons)
        self.operation.currentIndexChanged.connect(self.operation_changed)
        self.value.valueChanged.connect(self.invalidate)
        self.confirm.toggled.connect(self.update_accept)
        self.before.setPixmap(self.pix(self.original*255))
        self.invalidate()

    @staticmethod
    def pix(a):
        a=np.ascontiguousarray(a,dtype=np.uint8)
        h,w=a.shape[:2]
        fmt=QImage.Format.Format_Grayscale8 if a.ndim==2 else QImage.Format.Format_RGB888
        im=QImage(a.data,w,h,a.strides[0],fmt).copy()
        return QPixmap.fromImage(im).scaled(280,220,Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.FastTransformation)

    def operation_changed(self,*_):
        area=self.operation.currentData() in ("REMOVE_SMALL","FILL_SMALL_HOLES")
        self.value.setRange(1,100000 if area else 15);self.value.setSuffix(" px²" if area else " px")
        self.value.setValue(1)
        self.invalidate()

    def update_accept(self,*_):
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(self.result is not None and self.confirm.isChecked())

    def invalidate(self,*_):
        self.result=None;self.confirm.setChecked(False);self.after.clear()
        self.info.setText("Нужен предпросмотр. Красный: удалено, зелёный: добавлено. Изменение только черновика.")
        self.update_accept()

    def preview(self):
        self.invalidate()
        try:
            changed,report=propose(self.original,self.operation.currentData(),self.value.value())
            rgb=np.repeat((changed*180)[:,:,None],3,axis=2)
            rgb[(self.original==1)&(changed==0)]=(230,70,70)
            rgb[(self.original==0)&(changed==1)]=(40,200,100)
            self.after.setPixmap(self.pix(rgb))
            b,a=report["before"],report["after"]
            self.info.setText(f"IoU: {report['iou']:.4f}; площадь {b['area']} → {a['area']} px²; "
                              f"+{report['addedPixels']} / −{report['removedPixels']}; "
                              f"компоненты {b['components']} → {a['components']}; отверстия {b['holes']} → {a['holes']}")
            self.result=changed
            self.update_accept()
        except Exception as exc:
            self.info.setText(str(exc))
