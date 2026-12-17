"""Explicit multi-policy facts editor, no automatic assertions or inherited evidence."""
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QFormLayout,QLabel,QComboBox,QCheckBox,
                               QScrollArea,QWidget,QDialogButtonBox)
from PySide6.QtCore import Qt
from backend.studio.training_class_mapping import canonical
from backend.studio.cv2d_task_policy import MAX_POLICIES


class TaskFactsDialog(QDialog):
    def __init__(self,policies,parent=None):
        super().__init__(parent);self.setWindowTitle("Universal2D · Task Evidence (MOCK)")
        if not policies or len({sha for sha,_ in policies})!=len(policies):raise ValueError("Invalid policy inventory")
        self.policies=policies
        self._facts={};self._selected={policies[0][0]};self._active=None
        layout=QVBoxLayout(self)
        self.geometry_intent_option=QCheckBox("Geometry Intent · явно перейти на SQLite v8 (локальный черновик)")
        self.geometry_intent_option.setObjectName("cv2d_geometry_intent_v8")
        self.geometry_intent_option.setToolTip("Старые версии с Version Fence не откроют v8. Исторический Intent не угадывается; публикация v3/v3.1 запрещена.")
        self.geometry_intent_option.hide()
        layout.addWidget(self.geometry_intent_option)
        note=QLabel("Выберите опубликованную политику. Подтвердите факты вручную. "
                    "Включайте только проверенные политики. Preview не является независимым одобрением. Новый набор Evidence заменяет предыдущий целиком.")
        note.setWordWrap(True);layout.addWidget(note)
        self.selector=QComboBox()
        for sha,p in policies:self.selector.addItem(p["taskProfile"]+" · "+p["domain"],sha)
        layout.addWidget(self.selector)
        self.include=QCheckBox("Включить текущую политику в набор Evidence")
        self.include.setObjectName("cv2d_include_policy");layout.addWidget(self.include)
        self.selection_summary=QLabel();self.selection_summary.setWordWrap(True);layout.addWidget(self.selection_summary)
        self.guide=QLabel();self.guide.setWordWrap(True);self.guide.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.guide)
        self.scroll=QScrollArea();self.scroll.setWidgetResizable(True);layout.addWidget(self.scroll)
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel)
        self.ok=buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.ok.setText("QC / Preview")
        buttons.accepted.connect(self.accept);buttons.rejected.connect(self.reject);layout.addWidget(buttons)
        self.selector.currentIndexChanged.connect(self.rebuild)
        self.include.toggled.connect(self.toggle_policy)
        self.resize(560,540);self.rebuild()

    def rebuild(self,*_):
        self.remember()
        sha,policy=self.policies[self.selector.currentIndex()]
        self._active=sha
        self.guide.setText(policy["taskProfile"]+" · "+str(policy["classificationMode"] or policy["selectionMode"])+"\n"+policy["guidelineVersion"]+" · "+policy["guidelineText"])
        body=QWidget();form=QFormLayout(body);self.fields={};self.classes={}
        def combo(key,label,values):
            field=QComboBox();field.addItems(values);form.addRow(label,field);self.fields[key]=field
            return field
        def check(key,label):
            field=QCheckBox();form.addRow(label,field);self.fields[key]=field
        profile=policy["taskProfile"]
        if profile=="CLASSIFICATION":
            for c in policy["classes"]:
                field=QComboBox();field.addItems(["UNKNOWN","POSITIVE","NEGATIVE"])
                label=QLabel(c["category_code"]+" · "+c["category_title"])
                label.setWordWrap(True);label.setTextFormat(Qt.TextFormat.PlainText)
                form.addRow(label,field);self.classes[c["category_code"]]=field
            check("domainComplete","Область полностью проверена")
        elif profile in ("OBJECT_DETECTION","INSTANCE_SEGMENTATION","ORIENTED_BOUNDING_BOX"):
            combo("objectCoverage","Покрытие объектов",["UNKNOWN","PARTIAL","COMPLETE"])
            check("negativeConfirmed","Подтверждено отсутствие целевых объектов")
        elif profile=="SEMANTIC_SEGMENTATION":
            combo("pixelCoverage","Покрытие пикселей",["UNKNOWN","FOREGROUND_ONLY","WHOLE_DOMAIN"])
        else:
            combo("conditionStatus","Состояние",["UNKNOWN","NORMAL","ANOMALOUS"])
            combo("pixelTruth","Пиксельная разметка",["NOT_PROVIDED","VERIFIED_EMPTY","VERIFIED_PARTIAL_MASK","VERIFIED_COMPLETE_MASK"])
        self.scroll.setWidget(body)
        previous=self._facts.get(sha,{})
        for key,field in self.fields.items():
            if key in previous:
                if isinstance(field,QCheckBox):field.setChecked(previous[key])
                else:field.setCurrentText(previous[key])
        for key,field in self.classes.items():
            if key in previous.get("classStates",{}):field.setCurrentText(previous["classStates"][key])
        self.include.blockSignals(True)
        try:self.include.setChecked(sha in self._selected)
        finally:self.include.blockSignals(False)
        self.update_selection()

    def current_facts(self):
        facts={key:(field.isChecked() if isinstance(field,QCheckBox) else field.currentText())
               for key,field in self.fields.items()}
        if self.classes:
            facts["classStates"]={key:field.currentText() for key,field in self.classes.items()}
        return facts

    def remember(self):
        if self._active is not None:self._facts[self._active]=self.current_facts()

    def toggle_policy(self,checked):
        if self._active is None:return
        if checked:self._selected.add(self._active)
        else:self._selected.discard(self._active)
        self.update_selection()

    def update_selection(self):
        names=[p["taskProfile"]+" · "+p["domain"] for sha,p in self.policies if sha in self._selected]
        visible=", ".join(names[:3])+(" …" if len(names)>3 else "")
        self.selection_summary.setText(f"Выбрано {len(names)} / {MAX_POLICIES}: "+visible)
        self.selection_summary.setToolTip("\n".join(names))
        self.ok.setEnabled(1<=len(names)<=MAX_POLICIES)

    def claims(self):
        self.remember()
        if not 1<=len(self._selected)<=MAX_POLICIES:raise ValueError("Invalid selected policy count")
        return [(canonical(p),sha,self._facts[sha]) for sha,p in self.policies if sha in self._selected]

    def accept(self):
        if self.ok.isEnabled():
            self.claims()
            super().accept()
