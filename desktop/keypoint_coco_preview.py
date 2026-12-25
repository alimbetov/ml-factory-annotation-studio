"""Read-only visualization of the exact serialized Keypoints COCO preview."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPen, QBrush, QPixmap
from PySide6.QtWidgets import (QDialog, QGraphicsScene, QGraphicsView, QLabel,
                               QVBoxLayout, QCheckBox)
from backend.studio.training_class_mapping import digest, json_object, require


class _FitView(QGraphicsView):
    def resizeEvent(self,event):
        super().resizeEvent(event)
        if self.scene() is not None and not self.scene().sceneRect().isEmpty():
            self.fitInView(self.scene().sceneRect(),Qt.AspectRatioMode.KeepAspectRatio)


class KeypointsCocoPreviewDialog(QDialog):
    def __init__(self,parent,preview):
        super().__init__(parent)
        raw=preview["cocoBytes"]
        require(digest(raw)==preview["evidence"]["cocoSha256"],"KEYPOINT_PREVIEW_BYTES")
        coco=json_object(raw)
        image=QPixmap()
        require(image.loadFromData(preview["image"],"PNG"),"KEYPOINT_PREVIEW_IMAGE")
        require(len(coco["images"])==1 and
                (image.width(),image.height())==(coco["images"][0]["width"],coco["images"][0]["height"]),
                "KEYPOINT_PREVIEW_IMAGE")
        self.setWindowTitle("COCO Keypoints · сохранённая ревизия")
        self.resize(850,620)
        layout=QVBoxLayout(self)
        summary=QLabel(f"Ревизия {preview['revision']} · {len(coco['annotations'])} объектов\n"
                       f"COCO SHA-256: {digest(raw)}")
        summary.setWordWrap(True);summary.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(summary)
        self.labels=QCheckBox("Имена точек")
        layout.addWidget(self.labels)
        self.scene=QGraphicsScene(self)
        self.scene.addPixmap(image)
        self.scene.setSceneRect(0,0,image.width(),image.height())
        self.label_items=[]
        categories={c["id"]:c for c in coco["categories"]}
        for ann in coco["annotations"]:
            cat=categories[ann["category_id"]]
            values=ann["keypoints"]
            points=[values[i:i+3] for i in range(0,len(values),3)]
            pen=QPen(QColor("#6fd3aa"),1.5);pen.setCosmetic(True)
            for a,b in cat["skeleton"]:
                p,q=points[a-1],points[b-1]
                if p[2] and q[2]:
                    self.scene.addLine(p[0]+.5,p[1]+.5,q[0]+.5,q[1]+.5,pen)
            for i,(x,y,v) in enumerate(points):
                if not v: continue
                color=QColor("#6fd3aa" if v==2 else "#ffb45e")
                p=QPen(color,1.5);p.setCosmetic(True)
                self.scene.addEllipse(x-2,y-2,5,5,p,QBrush(color))
                label=self.scene.addText(cat["keypoints"][i])
                label.setDefaultTextColor(color);label.setPos(x+3,y+3)
                label.setFlag(label.GraphicsItemFlag.ItemIgnoresTransformations,True)
                label.setVisible(False);self.label_items.append(label)
        self.labels.toggled.connect(lambda visible:[item.setVisible(visible) for item in self.label_items])
        self.view=_FitView(self.scene,self);layout.addWidget(self.view,1)
