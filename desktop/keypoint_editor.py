"""Restricted Keypoints inspector/controller hosted by the existing StudioWindow."""
import json
from collections import Counter
from contextlib import nullcontext
from pathlib import Path
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QKeySequence, QShortcut
from PySide6.QtWidgets import (QCheckBox,QComboBox,QDialog,QHBoxLayout,QLabel,QLineEdit,
                               QListWidget,QMessageBox,QPushButton,QScrollArea,QVBoxLayout,QWidget,QFileDialog,QInputDialog)
from backend.studio.cv2d_keypoints import LABELED, UNLOCATED, normalize_content
from backend.studio.typed_attributes import OBSERVATION_STATES, observation_definitions
from backend.studio.cv2d_keypoint_storage import (
    read_keypoint_editor,read_keypoint_history,read_keypoint_history_revision,save_keypoint_revision,restore_keypoint_revision,
)
from backend.studio.mock_catalog import MockSession
from desktop.studio_icons import icon_button

OBSERVATION_LABELS={ "PRESENT":"Наблюдается · PRESENT", "ABSENT":"Не наблюдается · ABSENT",
    "UNKNOWN":"Не определено · UNKNOWN", "NOT_ASSESSABLE":"Не поддаётся оценке · NOT_ASSESSABLE"}


class KeypointHistoryDialog(QDialog):
    """Browse verified R9 history. Selection alone never writes a revision."""
    def __init__(self,parent,root,session,identifier,revision,evidence_sha,*,page_size=10):
        super().__init__(parent)
        self.setWindowTitle("История Keypoints · R9")
        self.resize(520,380)
        self.context=(root,session,identifier,revision,evidence_sha)
        self.page_size=page_size
        self.cursors=[None]
        self.next_cursor=None
        self.target=None
        layout=QVBoxLayout(self)
        self.note=QLabel("Восстановление создаёт новый черновик. Старые ревизии сохраняются.")
        self.note.setWordWrap(True);layout.addWidget(self.note)
        self.rows=QListWidget();layout.addWidget(self.rows,1)
        self.summary=QLabel();self.summary.setWordWrap(True);layout.addWidget(self.summary)
        self.observations=QListWidget();self.observations.setAccessibleName("Наблюдения выбранной ревизии")
        layout.addWidget(self.observations,1);self.observations.hide()
        nav=QHBoxLayout()
        self.previous=QPushButton("Назад");self.next=QPushButton("Далее")
        nav.addWidget(self.previous);nav.addWidget(self.next);layout.addLayout(nav)
        actions=QHBoxLayout()
        self.restore=QPushButton("Восстановить выбранную…")
        self.close_button=QPushButton("Закрыть")
        actions.addWidget(self.restore);actions.addWidget(self.close_button);layout.addLayout(actions)
        self.previous.clicked.connect(self._previous)
        self.next.clicked.connect(self._next)
        self.rows.currentItemChanged.connect(self._selection_changed)
        self.restore.clicked.connect(self._accept_target)
        self.close_button.clicked.connect(self.reject)
        self._page()

    def _page(self):
        self.rows.clear()
        self.target=None;self.next_cursor=None
        self.restore.setEnabled(False);self.previous.setEnabled(False);self.next.setEnabled(False)
        try:
            page=read_keypoint_history(*self.context,before=self.cursors[-1],limit=self.page_size)
        except Exception as exc:
            self.note.setText(f"Не удалось проверить историю: {exc}")
            self.previous.setEnabled(len(self.cursors)>1)
            return
        self.note.setText("Восстановление создаёт новый черновик. Старые ревизии сохраняются."
                          if page["entries"] else "Сохранённых ревизий Keypoints нет.")
        for entry in page["entries"]:
            number=entry["revision"]
            label=f"Ревизия {number} · {entry['createdAt']}"
            if number==self.context[3]:label+=" · текущая"
            self.rows.addItem(label)
            item=self.rows.item(self.rows.count()-1)
            item.setData(Qt.ItemDataRole.UserRole,(number,entry["evidenceSha256"]))
            item.setToolTip(entry["evidenceSha256"])
        self.next_cursor=page["nextBefore"]
        self.previous.setEnabled(len(self.cursors)>1)
        self.next.setEnabled(self.next_cursor is not None)
        if self.rows.count():self.rows.setCurrentRow(0)

    def _selection_changed(self,current,previous):
        target=current.data(Qt.ItemDataRole.UserRole) if current else None
        self.target=None
        self.summary.clear();self.observations.clear();self.observations.hide()
        if target:
            try:
                proof=read_keypoint_history_revision(*self.context,target_revision=target[0],
                                                     target_evidence_sha=target[1],include_observations=True)
                content=json.loads(proof["evidence"])["landmarkContent"]
                rows=content["instances"]
                counts=Counter(p["state"] for row in rows for p in row["points"])
                detail=" · ".join(f"{state}: {count}" for state,count in sorted(counts.items()))
                self.summary.setText(f"Экземпляров: {len(rows)} · {detail}")
                for identifier,fields in sorted(proof["observations"].items()):
                    for name,state in sorted(fields.items()):
                        self.observations.addItem(f"{identifier} · {name}: {OBSERVATION_LABELS.get(state,'Не заполнено')}")
                self.observations.setVisible(self.observations.count()>0)
                if target[0]!=self.context[3]:self.target=target
            except Exception as exc:
                self.summary.setText(f"Ревизия не прошла проверку: {exc}")
        self.restore.setEnabled(self.target is not None)

    def _previous(self):
        if len(self.cursors)>1:
            self.cursors.pop();self._page()

    def _next(self):
        if self.next_cursor is not None:
            self.cursors.append(self.next_cursor);self._page()

    def _accept_target(self):
        if self.target is not None:self.accept()


class KeypointPanel(QWidget):
    def __init__(self,host,root,session,identifier,revision,evidence_sha):
        super().__init__(host)
        from desktop.app import Canvas
        self.host=host
        self.root,self.session,self.identifier=Path(root),session,identifier
        self.revision,self.evidence_sha=revision,evidence_sha
        self.managed_base=None
        authority=getattr(host,"authority",None)
        asset=getattr(host,"asset",None)
        if authority is not None and asset is not None:
            from backend.studio.cv2d_keypoint_bootstrap import managed_root
            from backend.studio.cv2d_keypoint_managed import latest
            base=managed_root(authority,session,asset["id"])
            if base.exists() and self.root.parent==base.parent and (self.root==base or self.root.name.startswith(base.name+".g")):
                if latest(base)[0]!=self.root:raise ValueError("Контекст Keypoints изменился: откройте материал повторно")
                self.managed_base=base
        self.canvas=Canvas()
        self.instance,self.slot,self.visibility=QComboBox(),QComboBox(),QComboBox()
        self.schema_choice=QComboBox()
        for combo in (self.schema_choice,self.instance,self.slot):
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
        self.history=QPushButton("История ревизий…")
        self.history.setToolTip("Просмотреть проверенную историю и восстановить черновик")
        self.validate=QPushButton("Проверить точки")
        self.coco_preview=QPushButton("Просмотр COCO…")
        self.region_edit=QPushButton("Редактировать область Polygon/RLE…")
        self.support_edit=QPushButton("Изменить опорный прямоугольник…")
        self.support_edit.setToolTip("Черновик: область, точки и атрибуты сохраняются штатной кнопкой Save")
        self.approved_export=QPushButton("Экспорт проверенной COCO-ревизии…")
        self.approved_export.setToolTip("Только текущая независимо одобренная MOCK-ревизия; без допуска к обучению")
        self.submit_revision=QPushButton("Отправить Keypoints на проверку…")
        self.submit_revision.setToolTip("Отправка текущей сохранённой ревизии в отдельную роль MOCK Reviewer")
        self.dataset_export=QPushButton("Экспорт датасета COCO…")
        self.dataset_export.setToolTip("Одобренные MOCK-ревизии, выбор TRAIN / VAL / TEST, dataset.zip")
        self.coco_import=QPushButton("Импорт COCO…")
        self.hflip_preview=QPushButton("Предпросмотр отражения…")
        self.hflip_preview.setToolTip("Показать отражение сохранённой ревизии без создания файла")
        self.augment=QPushButton("Аугментация · Отражение…")
        self.transform_menu=QPushButton("Операции аугментации…")
        self.augment.setToolTip("Создать производное изображение и черновик Keypoints в новой проверенной R9-копии")
        self.project_materials=QPushButton("Материалы проекта…")
        self.family=QPushButton("Исходное / производные…")
        self.coco_preview.setToolTip("Просмотр сохранённой ревизии без публикации")
        self.issues=QComboBox();self.issues.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.issues.setMinimumContentsLength(12)
        self.observation_title=QLabel("Facial Expression · наблюдаемые атрибуты / AU")
        self.observation_hint=QLabel();self.observation_hint.setWordWrap(True)
        self.observation_field,self.observation_state=QComboBox(),QComboBox()
        self.observation_field.setAccessibleName("Наблюдаемый атрибут экземпляра")
        self.observation_field.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.observation_field.setMinimumContentsLength(12)
        self.observation_state.setAccessibleName("Состояние наблюдаемого атрибута")
        self.observation_state.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.observation_state.setMinimumContentsLength(14)
        self.observation_apply=QPushButton("Применить атрибут")
        self.observation_editor=QPushButton("Редактор Facial Expression / AU…")
        self.status=QLabel();self.status.setWordWrap(True)
        self.add.setCheckable(True);self.move.setCheckable(True)
        for button,code in ((self.add,"INSERT"),(self.move,"MOVE"),(self.reset,"reset"),
                            (self.undo,"undo"),(self.redo,"redo"),(self.save,"save"),
                            (self.apply,"finish"),(self.validate,"qc")):
            icon_button(button,code)
        body=QHBoxLayout(self);body.addWidget(self.canvas,1)
        panel=QWidget();side=QVBoxLayout(panel)
        side.setContentsMargins(6,6,6,6);side.setSpacing(4)
        # Keep every action visible within the bounded inspector width.
        for widgets in ((self.add,self.move),(self.reset,self.save),(self.undo,self.redo)):
            tools=QHBoxLayout()
            for widget in widgets:tools.addWidget(widget)
            side.addLayout(tools)
        for label,widget in (("Схема Keypoints",self.schema_choice),("Экземпляр",self.instance),("Поиск точки",self.filter),("Точка",self.slot),
                             ("Видимость",self.visibility),("Координата X",self.x),("Координата Y",self.y)):
            title=QLabel(label);title.setBuddy(widget);widget.setAccessibleName(label)
            side.addWidget(title);side.addWidget(widget)
            if widget is self.instance:
                side.addWidget(self.schema);side.addWidget(self.progress)
        for widget in (self.previous_missing,self.next_missing,self.apply,self.history,self.show_points,self.show_edges,
                       self.show_labels,self.validate,self.support_edit,self.region_edit,self.coco_preview,self.submit_revision,self.approved_export,self.dataset_export,self.coco_import,self.hflip_preview,self.augment,self.transform_menu,self.family,self.project_materials,self.issues,self.observation_title,self.observation_hint,
                       self.observation_field,self.observation_state,self.observation_apply,self.observation_editor,self.status):side.addWidget(widget)
        side.addStretch()
        scroll=QScrollArea();scroll.setWidgetResizable(True);scroll.setWidget(panel);scroll.setMaximumWidth(340)
        scroll.setMinimumWidth(290);body.addWidget(scroll)
        self.inspector=scroll  # Reusable in the regular StudioWindow inspector.
        self.schema_choice.currentIndexChanged.connect(self._schema_changed)
        self.instance.currentIndexChanged.connect(self._instance_changed)
        self.slot.currentIndexChanged.connect(self._slot_changed)
        self.filter.textChanged.connect(self._filter_changed)
        self.add.clicked.connect(lambda:self._tool_changed("KP_ADD"))
        self.move.clicked.connect(lambda:self._tool_changed("KP_MOVE"))
        self.reset.clicked.connect(self._reset_slot)
        self.previous_missing.clicked.connect(lambda:self._navigate_missing(-1))
        self.next_missing.clicked.connect(lambda:self._navigate_missing(1))
        self.validate.clicked.connect(self._validate)
        self.coco_preview.clicked.connect(self._open_coco_preview)
        self.approved_export.clicked.connect(self._export_approved)
        self.submit_revision.clicked.connect(self._submit_managed)
        self.dataset_export.clicked.connect(self._export_dataset)
        self.support_edit.clicked.connect(self._edit_support)
        self.region_edit.clicked.connect(self._edit_region)
        self.coco_import.clicked.connect(self._open_coco_import)
        self.hflip_preview.clicked.connect(self._open_hflip_preview)
        self.augment.clicked.connect(lambda:self._augment())
        self.transform_menu.clicked.connect(self.open_augmentation_operations)
        self.family.clicked.connect(self._open_family)
        self.project_materials.clicked.connect(self._open_project_material)
        self.project_materials.setVisible(self.managed_base is not None)
        self.issues.activated.connect(self._jump_issue)
        self.apply.clicked.connect(self._apply)
        self.observation_field.currentIndexChanged.connect(self._observation_selected)
        self.observation_apply.clicked.connect(self._apply_observation)
        self.observation_editor.clicked.connect(self._edit_observations)
        self.undo.clicked.connect(lambda:host.history_action(self.canvas.undo))
        self.redo.clicked.connect(lambda:host.history_action(self.canvas.redo))
        self.save.clicked.connect(self._save)
        self.history.clicked.connect(self._open_history)
        for toggle in (self.show_points,self.show_edges,self.show_labels):toggle.toggled.connect(self._overlay_changed)
        self.canvas.keypointSelected.connect(self._selected)
        self.canvas.keypointResetRequested.connect(self._reset_slot)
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
        self.compact_inspector()

    def compact_inspector(self):
        # Reuse the normal StudioWindow scroll-width policy. The same
        # inspector is embedded in the main window or shown standalone.
        self.host._compact_scroll_inspector(self.inspector,290)

    def _load(self,selection=None,query=""):
        view=read_keypoint_editor(self.root,self.session,self.identifier,self.revision,self.evidence_sha)
        self.anchor_objects=view["anchorObjects"]
        self.support_correction=view["supportCorrection"]
        self.region_correction=view["regionCorrection"]
        self.iste_ancestor=view.get("isteAncestor") is not None
        self.transform_operations=set(view["transformOperations"])
        self.canvas.categories={o["categoryId"]:o["categoryId"] for o in view["objects"]}
        self.canvas.colors={k:QColor("#65ae91") for k in self.canvas.categories}
        self.canvas.set_asset(view["image"],view["objects"])
        self.canvas.edit_block_reason=""
        context=view["observationContext"]
        fields=observation_definitions(context["snapshot"],context["objects"],context["instance_ids"])
        enabled=any(fields.values())
        self.canvas.install_keypoints(view["landmarks"],view["editorContext"],
            attributes=view["attributes"] if enabled else None,observation_context=context if enabled else None,
            support_correction=self.support_correction,region_correction=self.region_correction)
        self.instance.blockSignals(True);self.instance.clear()
        self.schema_choice.blockSignals(True);self.schema_choice.clear()
        objects={o["id"]:o for o in view["objects"]}
        for row in self.canvas.keypoint_rows():
            definition=self.canvas._keypoint_definitions[row["definitionSha256"]]
            identifier=row["instanceId"]
            sha=row["definitionSha256"]
            if self.schema_choice.findData(sha)<0:
                self.schema_choice.addItem(f'{definition["definitionId"]} · v{definition["version"]} · {len(definition["slots"])}',sha)
            self.instance.addItem(f'{objects[identifier]["categoryId"]} · {definition["definitionId"]} · {identifier}',identifier)
        if selection is not None:self.instance.setCurrentIndex(self.instance.findData(selection[0]))
        self.instance.blockSignals(False);self.schema_choice.blockSignals(False)
        if selection is None:self._instance_changed()
        else:
            if self.instance.currentData()!=selection[0]:raise ValueError("KEYPOINT_REOPEN_SELECTION")
            self.filter.blockSignals(True);self.filter.setText(query);self.filter.blockSignals(False)
            self._populate_slots(selection[1])
            if self.slot.currentData()!=selection[1]:raise ValueError("KEYPOINT_REOPEN_SELECTION")
            self._slot_changed()
        self._overlay_changed();self._changed()
        self.status.setText(f"Ревизия {self.revision} · Черновик, не допущен к обучению")

    def _definition(self,identifier):
        return self.canvas._keypoint_definitions[self.canvas._keypoint_row(identifier)["definitionSha256"]]

    def _schema_changed(self,*_):
        sha=self.schema_choice.currentData()
        current=self.instance.currentData()
        if current and self.canvas._keypoint_row(current)["definitionSha256"]==sha:return
        for row in self.canvas.keypoint_rows():
            if row["definitionSha256"]==sha:
                self.instance.setCurrentIndex(self.instance.findData(row["instanceId"]))
                return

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
            self.schema_choice.blockSignals(True)
            self.schema_choice.setCurrentIndex(self.schema_choice.findData(row["definitionSha256"]))
            self.schema_choice.blockSignals(False)
            self.progress.setText(f"Размечено {labeled}/{len(row['points'])} · обязательных пропущено {required_missing} · UNKNOWN {unknown}")
            self.visibility.setCurrentIndex(self.visibility.findData(point["state"]))
            allow_na=next(s["allowNA"] for s in definition["slots"] if s["id"]==slot)
            self.visibility.model().item(self.visibility.findData("NOT_APPLICABLE")).setEnabled(allow_na)
            for edit,coordinate in zip((self.x,self.y),point["xy"] or (None,None)):
                edit.setText("" if coordinate is None else str(coordinate))
        else:
            self.schema.clear();self.progress.clear()
        self._refresh_observations()
        self._sync()

    def _refresh_observations(self):
        identifier=self.canvas.keypoint_selection[0] if self.canvas.keypoint_selection else None
        current=self.observation_field.currentData()
        fields=self.canvas.observation_fields(identifier)
        self.observation_field.blockSignals(True)
        self.observation_field.clear()
        for field in fields:
            self.observation_field.addItem(f'{field["name"]} · {field["attributeId"]}',field["attributeId"])
        index=self.observation_field.findData(current)
        if index>=0:self.observation_field.setCurrentIndex(index)
        self.observation_field.blockSignals(False)
        self.observation_hint.setText("Ручная разметка видимого действия. UNKNOWN и NOT_ASSESSABLE не означают ABSENT."
            if fields else ("Наблюдения защищены исходной ISTE-ревизией." if self.iste_ancestor
                            else "Нет допущенных атрибутов для выбранного экземпляра."))
        self._observation_selected()

    def _observation_selected(self,*_):
        identifier=self.canvas.keypoint_selection[0] if self.canvas.keypoint_selection else None
        field_id=self.observation_field.currentData()
        field=next((d for d in self.canvas.observation_fields(identifier) if d["attributeId"]==field_id),None)
        self.observation_state.clear()
        if field is not None:
            if not field["required"]:self.observation_state.addItem("Не задано",None)
            for state in OBSERVATION_STATES:self.observation_state.addItem(OBSERVATION_LABELS[state],state)
            value=self.canvas.observations["instances"].get(identifier,{}).get(field_id)
            self.observation_state.setCurrentIndex(self.observation_state.findData(value))

    def _apply_observation(self):
        if not self.observation_apply.isEnabled():return
        try:
            self.canvas.edit_observation(self.canvas.keypoint_selection[0],
                self.observation_field.currentData(),self.observation_state.currentData())
        except (ValueError,MemoryError) as exc:self.status.setText(str(exc))

    def _edit_observations(self):
        from PySide6.QtWidgets import QDialogButtonBox,QFormLayout
        if not self.observation_editor.isEnabled():return
        selection=self.canvas.keypoint_selection
        identifier=selection[0]
        before=self.canvas.observations
        fields=self.canvas.observation_fields(identifier)
        dialog=QDialog(self.host);dialog.setWindowTitle("Facial Expression / AU · "+identifier)
        dialog.resize(520,420)
        layout=QVBoxLayout(dialog)
        note=QLabel("Только видимые действия. Не задано, UNKNOWN и NOT_ASSESSABLE не означают ABSENT.")
        note.setWordWrap(True);layout.addWidget(note)
        body=QWidget();form=QFormLayout(body);choices={}
        for field in fields:
            key=field["attributeId"];combo=QComboBox()
            combo.setObjectName("keypoint_observation_"+key)
            if not field["required"]:combo.addItem("Не задано",None)
            for state in OBSERVATION_STATES:combo.addItem(OBSERVATION_LABELS[state],state)
            combo.setCurrentIndex(combo.findData(before["instances"].get(identifier,{}).get(key)))
            form.addRow(field["name"],combo);choices[key]=combo
        scroll=QScrollArea();scroll.setWidgetResizable(True);scroll.setWidget(body);layout.addWidget(scroll,1)
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept);buttons.rejected.connect(dialog.reject);layout.addWidget(buttons)
        if dialog.exec()!=QDialog.DialogCode.Accepted:return
        try:
            if (selection!=self.canvas.keypoint_selection or before is not self.canvas.observations
                    or not self.observation_editor.isEnabled()):
                raise ValueError("KEYPOINT_ATTRIBUTE_CONTEXT")
            self.canvas.edit_observations(identifier,{k:v.currentData() for k,v in choices.items()})
        except (ValueError,MemoryError) as exc:self.status.setText(str(exc))

    def _changed(self):
        self.issues.clear()
        self._refresh()

    def _sync(self):
        active=self.canvas.has_unfinished_geometry()
        selection=self.canvas.keypoint_selection
        idle=not active and not self.canvas.edit_block_reason
        editable=bool(selection and idle and self.canvas.overlays_visible and self.canvas.keypoint_show_points
                      and selection[0] not in self.canvas.hidden_objects|self.canvas.locked_objects)
        for widget in (self.schema_choice,self.instance,self.filter,self.slot,self.previous_missing,self.next_missing,self.validate):widget.setEnabled(bool(selection and idle))
        for widget in (self.add,self.move,self.reset,self.visibility,self.x,self.y,self.apply):widget.setEnabled(editable)
        self.add.setChecked(self.canvas.tool_mode=="KP_ADD");self.move.setChecked(self.canvas.tool_mode=="KP_MOVE")
        self.issues.setEnabled(idle and self.issues.count()>0)
        self.undo.setEnabled(self.canvas.can_undo());self.redo.setEnabled(self.canvas.can_redo())
        for widget in (self.observation_field,self.observation_state,self.observation_apply,self.observation_editor):
            widget.setEnabled(editable and self.observation_field.count()>0)
        self.save.setEnabled(idle and self.canvas.keypoint_dirty())
        self.history.setEnabled(idle and not self.canvas.keypoint_dirty())
        self.coco_preview.setEnabled(idle and not self.canvas.keypoint_dirty())
        self.approved_export.setEnabled(idle and not self.canvas.keypoint_dirty())
        self.submit_revision.setEnabled(self.managed_base is not None and idle and not self.canvas.keypoint_dirty())
        self.dataset_export.setEnabled(idle and not self.canvas.keypoint_dirty())
        self.project_materials.setEnabled(self.managed_base is not None and idle and not self.canvas.keypoint_dirty())
        self.region_edit.setEnabled(editable and self.region_correction)
        self.region_edit.setToolTip("Редактирование контура того же объекта; сохранение проверяет ISTE-историю и точки")
        self.support_edit.setEnabled(editable and self.support_correction)
        self.support_edit.setToolTip("Черновик: область, точки и атрибуты сохраняются штатной кнопкой Save"
            if self.support_correction else "Только BBOX_SUPPORT_ONLY исходного материала; Geometry Intent, ISTE и производные защищены")
        self.coco_import.setEnabled(idle and not self.canvas.keypoint_dirty())
        self.hflip_preview.setEnabled(idle and not self.canvas.keypoint_dirty())
        self.augment.setEnabled(idle and not self.canvas.keypoint_dirty())
        self.transform_menu.setEnabled(self.augment.isEnabled())
        self.family.setEnabled(idle and not self.canvas.keypoint_dirty())
        if getattr(self.host,"keypoint_panel",None) is self and hasattr(self.host,"save_btn"):
            self.host.save_btn.setEnabled(self.save.isEnabled() and self.host._job is None)
            asset=self.host.asset
            title=asset["name"] if asset is not None and asset["id"]==self.identifier else self.identifier
            self.host.image_title.setText(title)
            self.host.image_title.setToolTip(self.identifier)
            dirty=" · несохранённые изменения" if self.canvas.keypoint_dirty() else ""
            meta=f"{self.canvas.image.width()} × {self.canvas.image.height()} px · Keypoints R9 · ревизия {self.revision}{dirty}"
            self.host.image_meta.setText(meta);self.host.image_meta.setToolTip(f"{meta} · {self.evidence_sha}")
        if getattr(self.host,"keypoint_panel",None) is self and hasattr(self.host,"coco_preview_btn"):
            self.host.coco_preview_btn.setEnabled(self.coco_preview.isEnabled() and self.host._job is None)
        if getattr(self.host,"keypoint_panel",None) is self and hasattr(self.host,"mock_augmentation_btn"):
            self.host.mock_augmentation_btn.setEnabled(self.augment.isEnabled())
            self.host.mock_augmentation_btn.setToolTip(self.augment.toolTip())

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
        # Traverse the pinned instance/slot order, wrapping across instances.
        slots=[(row["instanceId"],point) for row in self.canvas.keypoint_rows()
               for point in row["points"]]
        index=next((i for i,(instance,point) in enumerate(slots)
                    if (instance,point["id"])==selection),None)
        if index is None or not slots:return
        for offset in range(1,len(slots)+1):
            instance,point=slots[(index+direction*offset)%len(slots)]
            if point["state"] in ("UNKNOWN","NOT_LABELED"):
                self.canvas.select_keypoint(instance,point["id"]);return
        self.status.setText("Нет пропущенных точек в текущей разметке.")

    def _open_hflip_preview(self):
        from backend.studio.cv2d_keypoint_transform_preview import read_keypoint_hflip_preview
        from desktop.keypoint_flip_preview import KeypointFlipPreviewDialog
        try:
            if self.canvas.has_unfinished_geometry() or self.canvas.keypoint_dirty():
                raise ValueError("Сначала сохраните черновик")
            args=(self.root,self.session,self.identifier,self.revision,self.evidence_sha)
            candidate=read_keypoint_hflip_preview(*args)
            KeypointFlipPreviewDialog(self,candidate,self.canvas._keypoint_definitions).exec()
        except (ValueError,PermissionError,OSError,KeyError) as exc:
            self.status.setText(f"Предпросмотр отражения недоступен: {exc}")

    def _switch_material(self, root, identifier, revision, evidence_sha):
        # Verify before replacing the active context or visible canvas.
        read_keypoint_editor(root,self.session,identifier,revision,evidence_sha)
        old=(self.root,self.identifier,self.revision,self.evidence_sha)
        self.root,self.identifier,self.revision,self.evidence_sha=Path(root),identifier,revision,evidence_sha
        try:self._load()
        except Exception:
            self.root,self.identifier,self.revision,self.evidence_sha=old
            self._load()
            raise

    def _open_project_material(self):
        if not self.project_materials.isEnabled():return
        host=self.host
        try:
            # Use the existing project-scoped material list, not storage paths.
            items=[a for a in host.studio.list_asset_metadata() if a["kind"]=="CANONICAL_IMAGE"
                   and a["revision"]>0 and a["status"]=="DRAFT" and a["objectCount"]>0 and a["id"]!=host.asset["id"]]
            if not items:
                self.status.setText("Нет других сохранённых материалов проекта.");return
            choices=[f'{a["name"]} · {a["width"]}×{a["height"]} · {i+1}' for i,a in enumerate(items)]
            choice,ok=QInputDialog.getItem(host,"Keypoints","Материал проекта",choices,0,False)
            if not ok or not self.project_materials.isEnabled():return
            identifier=items[choices.index(choice)]["id"]
            if not host.leave_keypoints():return
            host.load_asset(identifier)
            host.toggle_keypoints()
        except Exception as exc:host.show_error(exc)

    def _open_family(self):
        from backend.studio.cv2d_keypoint_augmentation import family_members
        if not self.family.isEnabled():return
        try:
            members=family_members(self.root,self.session,self.identifier)
            if not members:
                self.status.setText("В этой R9-копии нет других материалов семейства.");return
            choices=[f'{m["name"]} · r{m["revision"]} · {m["id"]}' for m in members]
            label,ok=QInputDialog.getItem(self.host,"Keypoints · семейство","Материал",choices,0,False)
            if not ok or not self.family.isEnabled():return
            chosen=members[choices.index(label)]
            self._switch_material(self.root,chosen["id"],chosen["revision"],chosen["evidence_sha"])
        except Exception as exc:self.status.setText(f"Не удалось открыть материал: {exc}")

    def open_augmentation_operations(self):
        """Select a specific operation from the pinned policy, then reverify approval."""
        if not self.augment.isEnabled():return
        approval_error=None
        try:
            from backend.studio.cv2d_keypoint_publication import resolve_approved_keypoint_receipt
            resolve_approved_keypoint_receipt(self.root,self.session,self.identifier,self.revision,self.evidence_sha)
        except Exception as exc:
            from desktop.app import operation_error_text
            approval_error=operation_error_text(exc)
            self.status.setText("Аугментация недоступна: "+approval_error)
            self.status.setToolTip(str(exc))
        else:
            self.status.setToolTip("")
        dialog=QDialog(self.host);dialog.setWindowTitle("Keypoints · Аугментация")
        dialog.setObjectName("keypoint_augmentation_operations")
        layout=QVBoxLayout(dialog);selected=[]
        if approval_error is not None:
            note=QLabel(approval_error);note.setWordWrap(True);layout.addWidget(note)
        def choose(op):
            selected.append(op);dialog.accept()
        for key,title,op in (
            ("HFLIP","HFLIP · Горизонтальное отражение","HFLIP"),
            ("VFLIP","VFLIP · Вертикальное отражение","VFLIP"),
            ("Rotation","Rotation · 90°","ROTATE_90_CW"),
            ("Rotation180","Rotation · 180°","ROTATE_180"),
            ("Rotation270","Rotation · 270°","ROTATE_270_CW"),
            ("Crop","Crop · Обрезка","CROP"),
        ):
            row=QPushButton(title);row.setObjectName("keypoint_augmentation_"+key)
            allowed=op=="HFLIP" or op in self.transform_operations
            enabled=approval_error is None and allowed
            row.setEnabled(enabled)
            reason=("При запуске повторно проверяется подтверждение и результат." if enabled else
                    ("Сначала получите подтверждение текущей ревизии." if approval_error else
                     "Нет закреплённой политики разрешения этой операции."))
            row.setToolTip(reason);layout.addWidget(row)
            label=QLabel(reason);label.setWordWrap(True);layout.addWidget(label)
            row.clicked.connect(lambda checked=False,o=op:choose(o))
        close=QPushButton("Закрыть");close.clicked.connect(dialog.reject);layout.addWidget(close)
        if (dialog.exec()!=QDialog.DialogCode.Accepted or not selected or approval_error is not None
                or not self.augment.isEnabled()):return
        op=selected[0];crop=None
        if op=="CROP":
            from PySide6.QtWidgets import QFormLayout,QDialogButtonBox,QSpinBox
            form=QDialog(self.host);form.setWindowTitle("Keypoints · Crop");form.setObjectName("keypoint_crop")
            outer=QVBoxLayout(form);fields=QFormLayout();outer.addLayout(fields)
            width,height=self.canvas.image.width(),self.canvas.image.height()
            edits=[]
            for title,maximum,minimum,value in (("X",width-1,0,0),("Y",height-1,0,0),
                    ("Ширина",width,1,width),("Высота",height,1,height)):
                field=QSpinBox();field.setRange(minimum,maximum);field.setValue(value);fields.addRow(title,field);edits.append(field)
            buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel)
            buttons.accepted.connect(form.accept);buttons.rejected.connect(form.reject);outer.addWidget(buttons)
            if form.exec()!=QDialog.DialogCode.Accepted:return
            crop=[field.value() for field in edits]
        self._augment(op,crop)

    def _augment(self,transform="HFLIP",crop=None):
        from backend.studio.cv2d_keypoint_augmentation import augment_keypoint_snapshot
        from desktop.keypoint_augmentation import KeypointAugmentationDialog
        if not self.augment.isEnabled():return
        head=(self.root,self.identifier,self.revision,self.evidence_sha)
        try:
            from backend.studio.cv2d_keypoint_publication import resolve_approved_keypoint_receipt
            from backend.studio.cv2d_keypoint_transform_preview import read_keypoint_hflip_preview
            resolve_approved_keypoint_receipt(self.root,self.session,self.identifier,self.revision,self.evidence_sha)
            read_keypoint_hflip_preview(self.root,self.session,self.identifier,self.revision,self.evidence_sha,for_augmentation=True,transform=transform,crop=crop)
        except Exception as exc:
            from desktop.app import operation_error_text
            self.status.setText("Аугментация недоступна: "+operation_error_text(exc))
            self.status.setToolTip(str(exc))
            return
        self.status.setToolTip("")
        base=self.managed_base
        if QMessageBox.question(self.host,"Keypoints · "+transform,
                "Создать новый черновик с преобразованными пикселями, контурами и точками? "
                "Подтвердите сохранение категорий материала и завершение других MOCK-сессий. "
                +("Исходная ревизия сохранится." if base is not None else "Исходная R9 authority останется неизменной; результат сохранится в новой папке."))!=QMessageBox.StandardButton.Yes:
            return
        dest=None
        if base is None:
            dest,_=QFileDialog.getSaveFileName(self.host,"Имя новой папки R9",
                                              str(self.root.parent/(self.root.name+"-"+transform.lower())))
        if (base is None and not dest) or not self.augment.isEnabled() or head!=(self.root,self.identifier,self.revision,self.evidence_sha):return
        root,identifier,number,sha=head
        session=self.session
        def operation(control):
            control.progress("Проверка родительской ревизии и создание R9-копии…")
            def apply(source,target):
                return augment_keypoint_snapshot(source,target,owner=session.user_id,offline=True,
                    session=session,identifier=identifier,number=number,evidence_sha=sha,confirmed=True,transform=transform,crop=crop,
                    checkpoint=lambda phase:control.checkpoint(),before_publish=control.publish)
            if base is not None:
                from backend.studio.cv2d_keypoint_managed import advance
                return advance(base,root,apply)
            return apply(root,dest)
        dialog=KeypointAugmentationDialog(self.host,operation)
        dialog.exec()
        if dialog.job.error:
            self.status.setText(f"Аугментация не выполнена: {dialog.job.error}");return
        result=dialog.job.result
        if result is None:return
        try:
            self._switch_material(result["destination"],result["assetId"],result["revision"],result["evidenceSha256"])
            self.status.setText("Создан производный черновик" if base is not None else f'Создан производный черновик · {result["destination"]}')
        except Exception as exc:
            self.status.setText(f'Результат сохранён в {result["destination"]}, но открыть его не удалось: {exc}')

    def _edit_region(self):
        from copy import deepcopy
        from PySide6.QtGui import QImage
        from PySide6.QtWidgets import QDialogButtonBox,QSpinBox
        from desktop.app import Canvas
        if not self.region_edit.isEnabled():return
        selection=self.canvas.keypoint_selection
        identifier=selection[0]
        head=(self.root,self.identifier,self.revision,self.evidence_sha)
        point_generation=self.canvas.landmarks
        original=next(o for o in self.canvas.objects if o["id"]==identifier)
        dialog=QDialog(self.host);dialog.setObjectName("keypoint_region_editor")
        dialog.setWindowTitle("Область объекта · Polygon/RLE");dialog.resize(780,620)
        layout=QVBoxLayout(dialog)
        editor=Canvas();editor.categories=dict(self.canvas.categories);editor.colors=dict(self.canvas.colors)
        editor.category=original["categoryId"]
        editor._install_asset_image(QImage(self.canvas.image),[deepcopy(original)])
        editor.set_overlay("POLYGON",0)
        tools=QHBoxLayout();layout.addLayout(tools)
        mask=original.get("geometryType")=="MASK"
        for title,mode in (("Кисть","BRUSH"),("Ластик","ERASER")) if mask else (("Вершины","MOVE"),("Вставить вершину","INSERT"),("Удалить вершину","DELETE")):
            button=QPushButton(title);button.clicked.connect(lambda checked=False,m=mode:editor.set_tool(m));tools.addWidget(button)
        editor.set_tool("BRUSH" if mask else "MOVE")
        if mask:
            radius=QSpinBox();radius.setRange(1,100);radius.setValue(5)
            editor.brush_radius=radius.value();radius.valueChanged.connect(lambda value:setattr(editor,"brush_radius",value))
            tools.addWidget(radius)
        for title,action in (("Отменить",editor.undo),("Повторить",editor.redo)):
            button=QPushButton(title);button.clicked.connect(action);tools.addWidget(button)
        layout.addWidget(editor,1)
        note=QLabel();note.setWordWrap(True);editor.editBlocked.connect(note.setText);layout.addWidget(note)
        confirm=QCheckBox("Контур того же объекта; тип и назначение не изменились")
        confirm.setObjectName("keypoint_region_confirm");layout.addWidget(confirm)
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel)
        ok=buttons.button(QDialogButtonBox.StandardButton.Ok);ok.setEnabled(False)
        confirm.toggled.connect(ok.setEnabled);buttons.accepted.connect(dialog.accept);buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        if dialog.exec()!=QDialog.DialogCode.Accepted:return
        try:
            if (not confirm.isChecked() or editor.has_unfinished_geometry() or len(editor.objects)!=1
                    or head!=(self.root,self.identifier,self.revision,self.evidence_sha)
                    or selection!=self.canvas.keypoint_selection or point_generation is not self.canvas.landmarks
                    or not self.region_edit.isEnabled()):
                raise ValueError("KEYPOINT_REGION_CONTEXT_CHANGED")
            self.canvas.edit_keypoint_region(identifier,editor.objects[0],confirmed=True)
        except Exception as exc:self.status.setText(str(exc))

    def _edit_support(self):
        from PySide6.QtWidgets import QDialogButtonBox,QFormLayout
        from backend.studio.cv2d_keypoint_policy import _rectangle
        if not self.support_edit.isEnabled():return
        selection=self.canvas.keypoint_selection
        identifier=selection[0]
        self.canvas._check_keypoint_edit(identifier)
        head=(self.root,self.identifier,self.revision,self.evidence_sha)
        point_generation=self.canvas.landmarks
        x,y,w,h=_rectangle(next(obj for obj in self.canvas.objects if obj["id"]==identifier))
        dialog=QDialog(self.host);dialog.setWindowTitle("Опорный прямоугольник · черновик")
        layout=QVBoxLayout(dialog)
        note=QLabel("Координаты границ в пикселях. Точки не перемещаются автоматически. "
                    "Изменения области, точек и атрибутов входят в общую историю Undo/Redo. "
                    "Для сохранения нажмите штатную кнопку Save.")
        note.setWordWrap(True);layout.addWidget(note)
        form=QFormLayout();fields=[]
        for key,label,value in zip(("left","top","right","bottom"),("Слева (X)","Сверху (Y)","Справа (X)","Снизу (Y)"),(x,y,x+w,y+h)):
            edit=QLineEdit(str(value));edit.setObjectName("support_"+key);fields.append(edit);form.addRow(label,edit)
        layout.addLayout(form)
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept);buttons.rejected.connect(dialog.reject);layout.addWidget(buttons)
        if dialog.exec()!=QDialog.DialogCode.Accepted:return
        try:
            if (head!=(self.root,self.identifier,self.revision,self.evidence_sha)
                    or selection!=self.canvas.keypoint_selection or point_generation is not self.canvas.landmarks
                    or not self.support_edit.isEnabled()):
                raise ValueError("KEYPOINT_SUPPORT_CONTEXT_CHANGED")
            box=[float(edit.text()) for edit in fields]
            self.canvas.edit_keypoint_support(identifier,box)
        except Exception as exc:self.status.setText(str(exc));return

    def _submit_managed(self):
        from backend.studio.cv2d_keypoint_managed import revision_status,submit_current
        from desktop.keypoint_augmentation import KeypointAugmentationDialog
        if not self.submit_revision.isEnabled():return
        root,identifier,number,sha=self.root,self.identifier,self.revision,self.evidence_sha
        try:
            status=revision_status(root,self.session,identifier,number,sha)
            if status["receipt"] is not None:
                raise ValueError("Ревизия уже отправлена: "+status["state"])
            policies=status["policies"]
            if not policies or any(p["current"]!=p["sha"] for p in policies):
                raise ValueError("Схема не утверждена. Откройте отдельную роль администратора классификатора → Keypoints.")
            choices=[p["domain"] for p in policies]
            selected=0
            if len(choices)>1:
                choice,ok=QInputDialog.getItem(self.host,"Keypoints","COCO-проекция",choices,0,False)
                if not ok:return
                selected=choices.index(choice)
        except Exception as exc:self.status.setText(str(exc));return
        if QMessageBox.question(self.host,"Keypoints","Отправить сохранённую ревизию на независимую проверку? Другие MOCK-клиенты остановлены.")!=QMessageBox.StandardButton.Yes:return
        if (root,identifier,number,sha)!=(self.root,self.identifier,self.revision,self.evidence_sha) or not self.submit_revision.isEnabled():return
        base,session,policy=self.managed_base,self.session,policies[selected]["sha"]
        def operation(control):
            return submit_current(base,root,session,identifier,number,sha,policy,
                checkpoint=control.checkpoint,before_publish=control.publish)
        dialog=KeypointAugmentationDialog(self.host,operation,title="Keypoints · отправка",label="Keypoints submit")
        dialog.exec()
        if dialog.job.error:self.status.setText(str(dialog.job.error));return
        if dialog.job.result:
            self._switch_material(dialog.job.result["destination"],identifier,number,sha)
            self.status.setText("Ревизия отправлена. Откройте отдельную роль MOCK Reviewer.")

    def _current_managed(self):
        from backend.studio.cv2d_keypoint_managed import current
        return current(self.managed_base,self.root) if self.managed_base else nullcontext()

    def _export_approved(self):
        from backend.studio.cv2d_keypoint_publication import resolve_approved_keypoint_receipt,publish_approved_revision
        from desktop.keypoint_augmentation import KeypointAugmentationDialog
        if not self.approved_export.isEnabled():return
        head=(self.root,self.identifier,self.revision,self.evidence_sha)
        try:
            pin=resolve_approved_keypoint_receipt(self.root,self.session,self.identifier,self.revision,self.evidence_sha)
        except Exception as exc:
            from desktop.app import operation_error_text
            self.status.setText("Экспорт недоступен: "+operation_error_text(exc))
            self.status.setToolTip(str(exc))
            return
        self.status.setToolTip("")
        all_policies=False
        if len(pin["projectionPolicies"])>1:
            choices=["Все схемы · производная COCO-проекция","Точная COCO-проекция проверенного wire"]
            selected,ok=QInputDialog.getItem(self.host,"Keypoints · экспорт","Проекция",choices,0,False)
            if not ok:return
            all_policies=selected==choices[0]
        if QMessageBox.question(self.host,"Keypoints · экспорт",
                "Экспортировать независимо одобренную MOCK-ревизию? "
                "Подтвердите завершение других MOCK-сессий. Это не допуск к обучению.")!=QMessageBox.StandardButton.Yes:return
        dest,_=QFileDialog.getSaveFileName(self.host,"Новая папка COCO",str(self.root.parent/(self.root.name+"-coco")))
        if not dest or not self.approved_export.isEnabled() or head!=(self.root,self.identifier,self.revision,self.evidence_sha):return
        root,session=self.root,self.session
        def operation(control):
            control.checkpoint()
            control.publish()
            with self._current_managed():
                return publish_approved_revision(root,dest,owner=session.user_id,offline=True,session=session,
                    operation_id=pin["operationId"],receipt_id=pin["receiptId"],all_policies=all_policies)
        progress=KeypointAugmentationDialog(self.host,operation,title="Keypoints · экспорт COCO",label="Keypoints COCO export")
        progress.exec()
        if progress.job.error:self.status.setText(f"Экспорт не выполнен: {progress.job.error}")
        elif progress.job.result:self.status.setText(f"COCO сохранён · {progress.job.result['destination']}")

    def _export_dataset(self):
        from PySide6.QtWidgets import QDialogButtonBox,QFormLayout
        from backend.studio.cv2d_keypoint_dataset import approved_selections,publish_keypoint_dataset
        from backend.studio.mock_review import REVIEWERS
        from desktop.keypoint_augmentation import KeypointAugmentationDialog
        if not self.dataset_export.isEnabled():return
        if self.managed_base is not None:
            from desktop.keypoint_dataset_manager import KeypointDatasetManagerDialog
            KeypointDatasetManagerDialog(self.host.authority,self.session.project_id,self.host,
                                         selected_asset=self.identifier).exec()
            return
        head=(self.root,self.identifier,self.revision,self.evidence_sha)
        root,session=self.root,self.session
        try:
            candidates=approved_selections(root,session)
            if not candidates:raise ValueError("Нет независимо одобренных ревизий в текущей MOCK-области")
        except Exception as exc:
            self.status.setText(str(exc));return
        dialog=QDialog(self.host);dialog.setWindowTitle("Keypoints · датасет COCO")
        layout=QVBoxLayout(dialog)
        note=QLabel("Выберите одобренные ревизии и явно назначьте выборки. "
                    "Изображения одной группы не могут попасть в разные выборки. "
                    "Производные включаются только в TRAIN. Требуется одна совместимая схема.")
        note.setWordWrap(True);layout.addWidget(note)
        form=QFormLayout()
        reviewer=QComboBox();reviewer.addItems([r for r,p in REVIEWERS.items()
                                                if p==session.project_id and r!=session.user_id])
        form.addRow("MOCK reviewer",reviewer)
        dataset_id=QLineEdit("keypoints-dataset");form.addRow("Идентификатор",dataset_id)
        from PySide6.QtWidgets import QSpinBox
        version=QSpinBox();version.setRange(0,2147483646);form.addRow("Текущая версия (0 = новая)",version)
        layout.addLayout(form)
        scroll=QScrollArea();scroll.setWidgetResizable(True)
        panel=QWidget();rows=QFormLayout(panel);choices=[]
        for item in candidates:
            combo=QComboBox();combo.addItems(["Не включать","TRAIN","VAL","TEST"])
            if item["assetId"]==self.identifier and item["revision"]==self.revision:combo.setCurrentIndex(1)
            rows.addRow(item["assetId"]+" · r"+str(item["revision"]),combo);choices.append((item,combo))
        scroll.setWidget(panel);layout.addWidget(scroll)
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept);buttons.rejected.connect(dialog.reject);layout.addWidget(buttons)
        dialog.resize(680,480)
        if dialog.exec()!=QDialog.DialogCode.Accepted:return
        selections=[(session.user_id,i["operationId"],i["receiptId"],c.currentText())
                    for i,c in choices if c.currentIndex()>0]
        if not selections:
            self.status.setText("Выберите хотя бы одну ревизию");return
        if QMessageBox.question(self.host,"Keypoints · экспорт датасета",
                "Подтвердите выбранную роль MOCK reviewer и завершение других MOCK-сессий. "
                "Экспорт не является допуском к обучению.")!=QMessageBox.StandardButton.Yes:return
        dest,_=QFileDialog.getSaveFileName(self.host,"Новая папка датасета",str(root.parent/(root.name+"-dataset")))
        if not dest or not self.dataset_export.isEnabled() or head!=(self.root,self.identifier,self.revision,self.evidence_sha):return
        # Read Qt widgets only on the UI thread; worker receives immutable values.
        selected_reviewer, selected_id, selected_version=reviewer.currentText(),dataset_id.text(),version.value()
        def operation(control):
            with self._current_managed():
                return publish_keypoint_dataset(root,dest,owner=session.user_id,offline=True,
                    reviewer=selected_reviewer,dataset_id=selected_id,expected_version=selected_version,
                    selections=selections,checkpoint=control.checkpoint,before_publish=control.publish)
        progress=KeypointAugmentationDialog(self.host,operation,title="Keypoints · датасет COCO",label="Keypoints dataset export")
        progress.exec()
        if progress.job.error:self.status.setText(f"Экспорт не выполнен: {progress.job.error}")
        elif progress.job.result:self.status.setText(f"Датасет сохранён · {progress.job.result['path']}")

    def _open_coco_import(self):
        from desktop.keypoint_coco_import import KeypointsImportDialog
        if self.canvas.keypoint_dirty() or self.canvas.has_unfinished_geometry():return
        selection,query=self.canvas.keypoint_selection,self.filter.text()
        context=(self.root,self.session,self.identifier,self.revision,self.evidence_sha)
        dialog=KeypointsImportDialog(self,context)
        try:
            with self._current_managed():
                if dialog.exec()==QDialog.DialogCode.Accepted and dialog.result is not None:
                    self._reload_saved(dialog.result,selection,query)
        except Exception as exc:self.status.setText(str(exc))

    def _open_coco_preview(self):
        from PySide6.QtWidgets import QInputDialog
        from backend.studio.cv2d_keypoint_import import read_keypoint_coco_preview
        from desktop.keypoint_coco_preview import KeypointsCocoPreviewDialog
        try:
            if self.canvas.has_unfinished_geometry() or self.canvas.keypoint_dirty():
                raise ValueError("Сначала сохраните черновик")
            args=(self.root,self.session,self.identifier,self.revision,self.evidence_sha)
            policies=read_keypoint_coco_preview(*args)["policies"]
            if not policies:
                raise ValueError("Нет политики Keypoints")
            policy=policies[0]
            if len(policies)>1:
                choices=["Все схемы (один COCO)",*policies]
                choice,ok=QInputDialog.getItem(self,"Экспорт Keypoints","Область экспорта",choices,0,False)
                if not ok:return
                policy=None if choice==choices[0] else choice
            preview=read_keypoint_coco_preview(*args,policy,all_policies=policy is None)
            KeypointsCocoPreviewDialog(self,preview).exec()
        except (ValueError,PermissionError,OSError) as exc:
            self.status.setText(str(exc))

    def _validate(self):
        self.issues.clear()
        try:
            normalize_content(self.canvas.landmarks,**self.canvas.keypoint_context_for(self.canvas.objects),check_supervision=True)
        except ValueError as exc:
            # Ordered inspection hints, not a second admission validator.
            for row in self.canvas.keypoint_rows():
                identifier=row["instanceId"];definition=self._definition(identifier)
                x,y,w,h=self.canvas.keypoint_context_for(self.canvas.objects)["bindings"][identifier].bbox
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
        if not self.reset.isEnabled():return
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
        selection,query=self.canvas.keypoint_selection,self.filter.text()
        try:
            from contextlib import nullcontext
            from backend.studio.cv2d_keypoint_managed import current
            with current(self.managed_base,self.root) if self.managed_base else nullcontext():
                result=save_keypoint_revision(self.root,self.session,self.identifier,self.revision,
                    self.evidence_sha,self.canvas.landmarks,attributes=self.canvas.observations,
                    support_boxes=self.canvas.keypoint_support_boxes(),region_objects=self.canvas.keypoint_region_objects(),
                    region_confirmed=self.region_correction)
        except Exception as exc:
            self.status.setText(str(exc));return
        self._reload_saved(result,selection,query)

    def _open_history(self):
        if not self.history.isEnabled() or self.canvas.keypoint_dirty() or self.canvas.has_unfinished_geometry():
            return
        head=(self.revision,self.evidence_sha)
        dialog=KeypointHistoryDialog(self.host,self.root,self.session,self.identifier,*head)
        if dialog.exec()!=QDialog.DialogCode.Accepted or dialog.target is None:return
        target=dialog.target
        if QMessageBox.question(self.host,"Восстановить ревизию",
                f"Создать новый черновик из ревизии {target[0]}?")!=QMessageBox.StandardButton.Yes:
            return
        if (head!=(self.revision,self.evidence_sha) or self.canvas.keypoint_dirty()
                or self.canvas.has_unfinished_geometry() or self.canvas.edit_block_reason):
            self.status.setText("Контекст изменился. Откройте историю повторно.");return
        selection,query=self.canvas.keypoint_selection,self.filter.text()
        try:
            from contextlib import nullcontext
            from backend.studio.cv2d_keypoint_managed import current
            with current(self.managed_base,self.root) if self.managed_base else nullcontext():
                result=restore_keypoint_revision(self.root,self.session,self.identifier,*head,
                    target_revision=target[0],target_evidence_sha=target[1])
        except Exception as exc:
            self.status.setText(str(exc));return
        self._reload_saved(result,selection,query)

    def _reload_saved(self,result,selection,query):
        self.revision,self.evidence_sha=result["revision"],result["evidenceSha256"]
        try:self._load(selection,query)
        except Exception as exc:
            self.canvas.edit_block_reason="Ревизия сохранена, повторное открытие не удалось"
            self.status.setText(f"{self.canvas.edit_block_reason}: {exc}");self._sync()

    def confirm_close(self):
        if self.canvas.keypoint_dirty() and QMessageBox.question(self,"Несохранённые изменения",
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
