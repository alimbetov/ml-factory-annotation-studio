"""Explicit isolated R9 native shell; the existing Canvas owns editing/history."""
from pathlib import Path
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QKeySequence, QShortcut
from PySide6.QtWidgets import (QCheckBox,QComboBox,QHBoxLayout,QLabel,QLineEdit,QMainWindow,
                               QMessageBox,QPushButton,QVBoxLayout,QWidget)
from backend.studio.cv2d_keypoints import LABELED, UNLOCATED
from backend.studio.cv2d_keypoint_storage import read_keypoint_editor,save_keypoint_revision
from backend.studio.mock_catalog import MockSession


class KeypointEditor(QMainWindow):
    def __init__(self,root,session,identifier,revision,evidence_sha):
        super().__init__()
        from desktop.app import Canvas
        self.root,self.session,self.identifier=Path(root),session,identifier
        self.revision,self.evidence_sha=revision,evidence_sha
        self.setWindowTitle("Universal2D — Keypoints (изолированный R9)")
        self.resize(1100,760)
        self.canvas=Canvas()
        self.instance,self.slot,self.tool,self.visibility=QComboBox(),QComboBox(),QComboBox(),QComboBox()
        self.tool.addItem("Добавить точку","KP_ADD")
        self.tool.addItem("Переместить точку","KP_MOVE")
        for state in LABELED+UNLOCATED:self.visibility.addItem(state,state)
        self.x,self.y=QLineEdit(),QLineEdit()
        self.show_points,self.show_edges,self.show_labels=QCheckBox("Точки"),QCheckBox("Связи"),QCheckBox("Метки")
        self.show_points.setChecked(True);self.show_edges.setChecked(True)
        self.apply,self.undo,self.redo,self.save=(QPushButton(text) for text in ("Применить","Отменить","Повторить","Сохранить"))
        self.status=QLabel();self.status.setWordWrap(True)
        body=QWidget();row=QHBoxLayout(body);row.addWidget(self.canvas,1)
        panel=QWidget();panel.setMaximumWidth(310);side=QVBoxLayout(panel)
        for label,widget in (("Экземпляр",self.instance),("Точка",self.slot),("Инструмент",self.tool),
                             ("Видимость",self.visibility),("Координата X",self.x),("Координата Y",self.y)):
            side.addWidget(QLabel(label));side.addWidget(widget)
        for widget in (self.apply,self.show_points,self.show_edges,self.show_labels,self.undo,self.redo,self.save,self.status):
            side.addWidget(widget)
        side.addStretch();row.addWidget(panel);self.setCentralWidget(body)
        self.instance.currentIndexChanged.connect(self._instance_changed)
        self.slot.currentIndexChanged.connect(self._slot_changed)
        self.tool.currentIndexChanged.connect(self._tool_changed)
        self.apply.clicked.connect(self._apply);self.undo.clicked.connect(self.canvas.undo)
        self.redo.clicked.connect(self.canvas.redo);self.save.clicked.connect(self._save)
        for toggle in (self.show_points,self.show_edges,self.show_labels):toggle.toggled.connect(self._overlay_changed)
        self.canvas.keypointSelected.connect(self._selected)
        self.canvas.changed.connect(self._refresh);self.canvas.pendingChanged.connect(self._sync)
        self.canvas.editBlocked.connect(self.status.setText)
        self._shortcuts=[]
        for key,handler in ((QKeySequence.StandardKey.Undo,self.canvas.undo),
                            (QKeySequence.StandardKey.Redo,self.canvas.redo),
                            (QKeySequence.StandardKey.Save,self._save)):
            shortcut=QShortcut(QKeySequence(key),self.canvas)
            shortcut.setContext(Qt.ShortcutContext.WidgetShortcut);shortcut.activated.connect(handler)
            self._shortcuts.append(shortcut)
        self._load()

    def _load(self):
        view=read_keypoint_editor(self.root,self.session,self.identifier,self.revision,self.evidence_sha)
        self.canvas.categories={o["categoryId"]:o["categoryId"] for o in view["objects"]}
        self.canvas.colors={k:QColor("#65ae91") for k in self.canvas.categories}
        self.canvas.set_asset(view["image"],view["objects"])
        self.canvas.edit_block_reason=""
        self.canvas.install_keypoints(view["landmarks"],view["editorContext"])
        self.instance.blockSignals(True);self.instance.clear()
        for row in self.canvas.keypoint_rows():
            definition=self.canvas._keypoint_definitions[row["definitionSha256"]]
            self.instance.addItem(f'{definition["definitionId"]} · {row["instanceId"]}',row["instanceId"])
        self.instance.blockSignals(False)
        self.tool.blockSignals(True);self.tool.setCurrentIndex(1);self.tool.blockSignals(False)
        self._instance_changed();self._overlay_changed();self._refresh()
        self.status.setText(f"Ревизия {self.revision} · Черновик, не допущен к обучению")

    def _instance_changed(self,*_):
        identifier=self.instance.currentData()
        self.slot.blockSignals(True);self.slot.clear()
        if identifier:
            row=self.canvas._keypoint_row(identifier)
            for slot in self.canvas._keypoint_definitions[row["definitionSha256"]]["slots"]:
                self.slot.addItem(slot["name"],slot["id"])
        self.slot.blockSignals(False);self._slot_changed()

    def _slot_changed(self,*_):
        if self.instance.currentData() is not None and self.slot.currentData() is not None:
            self.canvas.select_keypoint(self.instance.currentData(),self.slot.currentData())
        self._sync()

    def _selected(self,identifier,slot):
        if self.instance.currentData()==identifier:
            self.slot.blockSignals(True);self.slot.setCurrentIndex(self.slot.findData(slot));self.slot.blockSignals(False)
        self._refresh()

    def _refresh(self):
        if self.canvas.keypoint_selection:
            point=self.canvas._keypoint_slot(*self.canvas.keypoint_selection)
            self.visibility.setCurrentIndex(self.visibility.findData(point["state"]))
            for edit,coordinate in zip((self.x,self.y),point["xy"] or (None,None)):
                edit.setText("" if coordinate is None else str(coordinate))
        self._sync()

    def _sync(self):
        active=self.canvas.has_unfinished_geometry()
        editable=bool(self.canvas.keypoint_selection and not self.canvas.edit_block_reason and not active
                      and self.canvas.overlays_visible)
        for widget in (self.instance,self.slot,self.tool,self.visibility,self.x,self.y,self.apply):widget.setEnabled(editable)
        self.undo.setEnabled(self.canvas.can_undo());self.redo.setEnabled(self.canvas.can_redo())
        self.save.setEnabled(not active and not self.canvas.edit_block_reason
                             and self.canvas.landmarks!=self.canvas.saved_landmarks)

    def _tool_changed(self,*_):
        try:self.canvas.set_tool(self.tool.currentData())
        except ValueError as exc:self.status.setText(str(exc))

    def _overlay_changed(self,*_):
        self.canvas.cancel_geometry_gesture()
        self.canvas.overlays_visible=self.show_points.isChecked()
        self.canvas.keypoint_show_edges=self.show_edges.isChecked()
        self.canvas.keypoint_show_labels=self.show_labels.isChecked()
        self.canvas.update();self._sync()

    def _apply(self):
        try:
            selection=self.canvas.keypoint_selection
            if selection is None:raise ValueError("Выберите точку")
            state=self.visibility.currentData();old=self.canvas._keypoint_slot(*selection)
            if state in LABELED:xy=[float(self.x.text()),float(self.y.text())]
            else:
                xy=None
                if old["xy"] is not None and QMessageBox.question(self,"Сброс координат",
                        "Удалить координаты выбранной точки?")!=QMessageBox.StandardButton.Yes:
                    self._refresh();return
            self.canvas.edit_keypoint(*selection,state,xy)
        except (ValueError,MemoryError) as exc:self.status.setText(str(exc))

    def _save(self):
        if not self.save.isEnabled():return
        try:result=save_keypoint_revision(self.root,self.session,self.identifier,self.revision,
                                          self.evidence_sha,self.canvas.landmarks)
        except Exception as exc:
            self.status.setText(str(exc));return
        self.revision,self.evidence_sha=result["revision"],result["evidenceSha256"]
        try:self._load()
        except Exception as exc:
            self.canvas.edit_block_reason="Ревизия сохранена, повторное открытие не удалось"
            self.status.setText(f"{self.canvas.edit_block_reason}: {exc}");self._sync()

    def closeEvent(self,event):
        if self.canvas.landmarks!=self.canvas.saved_landmarks and QMessageBox.question(self,"Несохранённые изменения",
                "Закрыть без сохранения?")!=QMessageBox.StandardButton.Yes:
            event.ignore();return
        self.canvas.cancel_geometry_gesture();event.accept()


def open_keypoint_editor(argv):
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--keypoint",required=True,metavar="R9_ROOT")
    parser.add_argument("--user",required=True);parser.add_argument("--project",required=True)
    parser.add_argument("--asset",required=True);parser.add_argument("--revision",required=True,type=int)
    parser.add_argument("--evidence-sha256",required=True)
    args=parser.parse_args(argv)
    return KeypointEditor(args.keypoint,MockSession(args.user,args.project),args.asset,args.revision,args.evidence_sha256)
