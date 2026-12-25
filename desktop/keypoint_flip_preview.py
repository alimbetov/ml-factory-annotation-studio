"""Visualize a verified, non-persistent Keypoints mirror candidate."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QBrush, QPen, QPixmap
from PySide6.QtWidgets import QDialog, QGraphicsScene, QLabel, QVBoxLayout

from backend.studio.training_class_mapping import digest, require
from desktop.keypoint_coco_preview import _FitView


class KeypointFlipPreviewDialog(QDialog):
    def __init__(self, parent, candidate, definitions):
        super().__init__(parent)
        require(digest(candidate["image"]) == candidate["imageSha256"], "KEYPOINT_HFLIP_IMAGE")
        image = QPixmap()
        require(image.loadFromData(candidate["image"], "PNG"), "KEYPOINT_HFLIP_IMAGE")
        self.setWindowTitle("Keypoints · предварительный просмотр отражения")
        self.resize(850, 620)
        layout = QVBoxLayout(self)
        note = QLabel("Предварительный просмотр сохранённой ревизии. Производное изображение пока не сохраняется.")
        note.setWordWrap(True)
        layout.addWidget(note)
        self.scene = QGraphicsScene(self)
        self.scene.addPixmap(image)
        self.scene.setSceneRect(0, 0, image.width(), image.height())
        self.point_items = []
        for row in candidate["landmarks"]["instances"]:
            schema = definitions[row["definitionSha256"]]
            points = {p["id"]: p for p in row["points"]}
            pen = QPen(QColor("#6fd3aa"), 1.5)
            pen.setCosmetic(True)
            for a, b in schema["edges"]:
                p, q = points[a], points[b]
                if p["xy"] is not None and q["xy"] is not None:
                    self.scene.addLine(p["xy"][0]+.5, p["xy"][1]+.5,
                                       q["xy"][0]+.5, q["xy"][1]+.5, pen)
            for point in row["points"]:
                if point["xy"] is None:
                    continue
                x, y = point["xy"]
                color = QColor("#6fd3aa" if point["state"] == "VISIBLE" else "#ffb45e")
                outline = QPen(color, 1.5)
                outline.setCosmetic(True)
                item = self.scene.addEllipse(x-2, y-2, 5, 5, outline, QBrush(color))
                item.setToolTip(point["id"])
                self.point_items.append(item)
        self.view = _FitView(self.scene, self)
        layout.addWidget(self.view, 1)
