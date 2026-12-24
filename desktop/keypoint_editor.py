"""Restricted Keypoints inspector/controller hosted by the existing StudioWindow."""
from pathlib import Path
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QKeySequence, QShortcut
from PySide6.QtWidgets import (QCheckBox,QComboBox,QHBoxLayout,QLabel,QLineEdit,
                               QMessageBox,QPushButton,QScrollArea,QVBoxLayout,QWidget)
from backend.studio.cv2d_keypoints import LABELED, UNLOCATED, normalize_content
from backend.studio.cv2d_keypoint_storage import read_keypoint_editor,save_keypoint_revision
from backend.studio.mock_catalog import MockSession
from desktop.studio_icons import icon_button


class KeypointPanel(QWidget):
    def __init__(self,host,root,session,identifier,revision,evidence_sha):
        super().__init__(host)
        from desktop.app import Canvas
        self.host=host
        self.root,self.session,self.identifier=Path(root),session,identifier
        self.revision,self.evidence_sha=revision,evidence_sha
        self.canvas=Canvas()
        self.instance,self.slot,self.visibility=QComboBox(),QComboBox(),QComboBox()
        for combo in (self.instance,self.slot):
            combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            combo.setMinimumContentsLength(12)
        self.filter=QLineEdit();self.filter.setPlaceholderText("Имя или ID точки")
        self.schema=QLabel();self.schema.setWordWrap(True)
        self.progress=QLabel();self.progress.setWordWrap(True)
        for state in LABELED+UNLOCATED:self.visibility.addItem(state,state)
        self.x,self.y=QLineEdit(),QLineEdit()
        self.show_points,self.show_edges,self.show_labels=QCheckBox("Точки"),QCheckBox("Связи"),QCheckBox("Метки")
        self.show_points.setChecked(True);self.show_edges.setChecked(True)
        self.add,self.move,self.reset=(QPushButton(t) for t in ("Добавить точку","Переместить точку","Сброс точки"))
        self.apply,self.undo,self.redo,self.save=(QPushButton(t) for t in ("Применить","Отменить","Повторить","Сохранить"))
        self.previous_missing,self.next_missing=(QPushButton(t) for t in ("Предыдущая пропущенная","Следующая пропущенная"))
        self.validate=QPushButton("Проверить точки")
        self.issues=QComboBox();self.issues.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.issues.setMinimumContentsLength(12)
        self.status=QLabel();self.status.setWordWrap(True)
        self.add.setCheckable(True);self.move.setCheckable(True)
        for button,code in ((self.add,"INSERT"),(self.move,"MOVE"),(self.reset,"reset"),
                            (self.undo,"undo"),(self.redo,"redo"),(self.save,"save"),
                            (self.apply,"finish"),(self.validate,"qc")):
            icon_button(button,code)
        body=QHBoxLayout(self);body.addWidget(self.canvas,1)
        panel=QWidget();side=QVBoxLayout(panel)
        tools=QHBoxLayout()
        for widget in (self.add,self.move,self.reset,self.undo,self.redo,self.save):tools.addWidget(widget)
        side.addLayout(tools)
        for label,widget in (("Экземпляр",self.instance),("Поиск точки",self.filter),("Точка",self.slot),
                             ("Видимость",self.visibility),("Координата X",self.x),("Координата Y",self.y)):
            title=QLabel(label);title.setBuddy(widget);widget.setAccessibleName(label)
            side.addWidget(title);side.addWidget(widget)
            if widget is self.instance:
                side.addWidget(self.schema);side.addWidget(self.progress)
        for widget in (self.previous_missing,self.next_missing,self.apply,self.show_points,self.show_edges,
                       self.show_labels,self.validate,self.issues,self.status):side.addWidget(widget)
        side.addStretch()
        scroll=QScrollArea();scroll.setWidgetResizable(True);scroll.setWidget(panel);scroll.setMaximumWidth(340)
        scroll.setMinimumWidth(290);body.addWidget(scroll)
        self.instance.currentIndexChanged.connect(self._instance_changed)
        self.slot.currentIndexChanged.connect(self._slot_changed)
        self.filter.textChanged.connect(self._filter_changed)
        self.add.clicked.connect(lambda:self._tool_changed("KP_ADD"))
        self.move.clicked.connect(lambda:self._tool_changed("KP_MOVE"))
        self.reset.clicked.connect(self._reset_slot)
        self.previous_missing.clicked.connect(lambda:self._navigate_missing(-1))
        self.next_missing.clicked.connect(lambda:self._navigate_missing(1))
        self.validate.clicked.connect(self._validate)
        self.issues.activated.connect(self._jump_issue)
        self.apply.clicked.connect(self._apply)
        self.undo.clicked.connect(lambda:host.history_action(self.canvas.undo))
        self.redo.clicked.connect(lambda:host.history_action(self.canvas.redo))
        self.save.clicked.connect(self._save)
        for toggle in (self.show_points,self.show_edges,self.show_labels):toggle.toggled.connect(self._overlay_changed)
        self.canvas.keypointSelected.connect(self._selected)
        self.canvas.changed.connect(self._changed);self.canvas.pendingChanged.connect(self._sync)
        self.canvas.editBlocked.connect(self.status.setText)
        self._shortcuts=[]
        for key,handler in ((QKeySequence.StandardKey.Undo,lambda:host.history_action(self.canvas.undo)),
                            (QKeySequence.StandardKey.Redo,lambda:host.history_action(self.canvas.redo)),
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
        objects={o["id"]:o for o in view["objects"]}
        for row in self.canvas.keypoint_rows():
            definition=self.canvas._keypoint_definitions[row["definitionSha256"]]
            identifier=row["instanceId"]
            self.instance.addItem(f'{objects[identifier]["categoryId"]} · {definition["definitionId"]} · {identifier}',identifier)
        self.instance.blockSignals(False)
        self._instance_changed();self._overlay_changed();self._changed()
        self.status.setText(f"Ревизия {self.revision} · Черновик, не допущен к обучению")

    def _definition(self,identifier):
        return self.canvas._keypoint_definitions[self.canvas._keypoint_row(identifier)["definitionSha256"]]

    def _instance_changed(self,*_):
        self.filter.blockSignals(True);self.filter.clear();self.filter.blockSignals(False)
        self._populate_slots()
        self._slot_changed()

    def _populate_slots(self,selected=None):
        identifier=self.instance.currentData()
        query=self.filter.text().strip().casefold()
        self.slot.blockSignals(True);self.slot.clear()
        if identifier:
            for slot in self._definition(identifier)["slots"]:
                sid=slot["id"]
                if sid==selected or not query or query in sid.casefold() or query in slot["name"].casefold():
                    self.slot.addItem(f'{slot["name"]} · {sid}',sid)
            if selected is not None:self.slot.setCurrentIndex(self.slot.findData(selected))
        self.slot.blockSignals(False)

    def _filter_changed(self,*_):
        # Search is view-only: pin the current selection even when it does not match.
        selection=self.canvas.keypoint_selection
        self._populate_slots(selection[1] if selection and selection[0]==self.instance.currentData() else None)
        self._sync()

    def _slot_changed(self,*_):
        if self.instance.currentData() is not None and self.slot.currentData() is not None:
            self.canvas.select_keypoint(self.instance.currentData(),self.slot.currentData())
        self._sync()

    def _selected(self,identifier,slot):
        if self.instance.currentData()!=identifier:
            self.instance.blockSignals(True);self.instance.setCurrentIndex(self.instance.findData(identifier));self.instance.blockSignals(False)
            self.filter.blockSignals(True);self.filter.clear();self.filter.blockSignals(False)
            self._populate_slots(slot)
        index=self.slot.findData(slot)
        if index<0 or self.filter.text():self._populate_slots(slot)
        else:
            self.slot.blockSignals(True);self.slot.setCurrentIndex(index);self.slot.blockSignals(False)
        self._refresh()

    def _refresh(self):
        if self.canvas.keypoint_selection:
            identifier,slot=self.canvas.keypoint_selection
            row=self.canvas._keypoint_row(identifier);definition=self._definition(identifier)
            point=self.canvas._keypoint_slot(identifier,slot)
            labeled=sum(p["state"] in LABELED for p in row["points"])
            required_missing=sum(s["required"] and p["state"] in ("NOT_LABELED","UNKNOWN")
                                 for s,p in zip(definition["slots"],row["points"]))
            unknown=sum(p["state"]=="UNKNOWN" for p in row["points"])
            self.schema.setText(f'{definition["definitionId"]} · v{definition["version"]} · {len(row["points"])} точек')
            self.schema.setToolTip(row["definitionSha256"])
            self.progress.setText(f"Размечено {labeled}/{len(row['points'])} · обязательных пропущено {required_missing} · UNKNOWN {unknown}")
            self.visibility.setCurrentIndex(self.visibility.findData(point["state"]))
            allow_na=next(s["allowNA"] for s in definition["slots"] if s["id"]==slot)
            self.visibility.model().item(self.visibility.findData("NOT_APPLICABLE")).setEnabled(allow_na)
            for edit,coordinate in zip((self.x,self.y),point["xy"] or (None,None)):
                edit.setText("" if coordinate is None else str(coordinate))
        else:
            self.schema.clear();self.progress.clear()
        self._sync()

    def _changed(self):
        self.issues.clear()
        self._refresh()

    def _sync(self):
        active=self.canvas.has_unfinished_geometry()
        selection=self.canvas.keypoint_selection
        idle=not active and not self.canvas.edit_block_reason
        editable=bool(selection and idle and self.canvas.overlays_visible and self.canvas.keypoint_show_points
                      and selection[0] not in self.canvas.hidden_objects|self.canvas.locked_objects)
        for widget in (self.instance,self.filter,self.slot,self.previous_missing,self.next_missing,self.validate):widget.setEnabled(bool(selection and idle))
        for widget in (self.add,self.move,self.reset,self.visibility,self.x,self.y,self.apply):widget.setEnabled(editable)
        self.add.setChecked(self.canvas.tool_mode=="KP_ADD");self.move.setChecked(self.canvas.tool_mode=="KP_MOVE")
        self.issues.setEnabled(idle and self.issues.count()>0)
        self.undo.setEnabled(self.canvas.can_undo());self.redo.setEnabled(self.canvas.can_redo())
        self.save.setEnabled(idle and self.canvas.landmarks!=self.canvas.saved_landmarks)

    def _tool_changed(self,mode):
        try:self.canvas.set_tool(mode);self.canvas.setFocus()
        except ValueError as exc:self.status.setText(str(exc))
        self._sync()

    def _overlay_changed(self,*_):
        self.canvas.cancel_geometry_gesture()
        self.canvas.keypoint_show_points=self.show_points.isChecked()
        self.canvas.keypoint_show_edges=self.show_edges.isChecked()
        self.canvas.keypoint_show_labels=self.show_labels.isChecked()
        self.canvas.update();self._sync()

    def _navigate_missing(self,direction):
        selection=self.canvas.keypoint_selection
        if selection is None:return
        identifier,slot=selection
        points=self.canvas._keypoint_row(identifier)["points"]
        index=next(i for i,p in enumerate(points) if p["id"]==slot)
        for offset in range(1,len(points)+1):
            point=points[(index+direction*offset)%len(points)]
            if point["state"] in ("UNKNOWN","NOT_LABELED"):
                self.canvas.select_keypoint(identifier,point["id"]);return
        self.status.setText("Нет пропущенных точек в выбранном экземпляре.")

    def _validate(self):
        self.issues.clear()
        try:
            normalize_content(self.canvas.landmarks,**self.canvas.keypoint_context,check_supervision=True)
        except ValueError as exc:
            # Ordered inspection hints, not a second admission validator.
            for row in self.canvas.keypoint_rows():
                identifier=row["instanceId"];definition=self._definition(identifier)
                x,y,w,h=self.canvas.keypoint_context["bindings"][identifier].bbox
                for point,slot in zip(row["points"],definition["slots"]):
                    xy=point["xy"]
                    if point["state"]=="UNKNOWN" or (point["state"]=="NOT_LABELED" and slot["required"]):
                        reason="Не размечено"
                    elif xy is not None and not (x<=xy[0]<x+w and y<=xy[1]<y+h):reason="Вне опорной области"
                    else:continue
                    self.issues.addItem(f'{identifier} / {slot["id"]}: {reason}',(identifier,slot["id"]))
                if sum(p["state"] in LABELED for p in row["points"])<definition["minSupervised"]:
                    self.issues.addItem(f"{identifier}: недостаточно размеченных точек",(identifier,row["points"][0]["id"]))
            self.status.setText(str(exc));self._sync()
            if self.issues.count():self._jump_issue(0)
        else:self.status.setText("Техническая проверка точек пройдена. Независимое ревью требуется.")
        self._sync()

    def _jump_issue(self,index):
        target=self.issues.itemData(index)
        if target is not None:self.canvas.select_keypoint(*target)

    def _reset_slot(self):
        self.visibility.setCurrentIndex(self.visibility.findData("NOT_LABELED"))
        self._apply()

    def _apply(self):
        try:
            selection=self.canvas.keypoint_selection
            if selection is None:raise ValueError("Выберите точку")
            state=self.visibility.currentData();old=self.canvas._keypoint_slot(*selection)
            generation=self.canvas.landmarks
            if state in LABELED:xy=[float(self.x.text()),float(self.y.text())]
            else:
                xy=None
                if old["xy"] is not None and QMessageBox.question(self,"Сброс координат",
                        "Удалить координаты выбранной точки?")!=QMessageBox.StandardButton.Yes:
                    self._refresh();return
            if generation is not self.canvas.landmarks or selection!=self.canvas.keypoint_selection:
                raise ValueError("KEYPOINT_EDIT_CONTEXT")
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

    def confirm_close(self):
        if self.canvas.landmarks!=self.canvas.saved_landmarks and QMessageBox.question(self,"Несохранённые изменения",
                "Закрыть без сохранения?")!=QMessageBox.StandardButton.Yes:
            return False
        self.canvas.cancel_geometry_gesture();return True


def open_keypoint_editor(argv,window_factory):
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--keypoint",required=True,metavar="R9_ROOT")
    parser.add_argument("--user",required=True);parser.add_argument("--project",required=True)
    parser.add_argument("--asset",required=True);parser.add_argument("--revision",required=True,type=int)
    parser.add_argument("--evidence-sha256",required=True)
    args=parser.parse_args(argv)
    return window_factory(keypoint=(args.keypoint,MockSession(args.user,args.project),args.asset,args.revision,args.evidence_sha256))
