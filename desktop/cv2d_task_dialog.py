"""Explicit multi-policy facts editor, no automatic assertions or inherited evidence."""
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QFormLayout,QLabel,QComboBox,QCheckBox,
                               QScrollArea,QWidget,QDialogButtonBox,QLineEdit,QPlainTextEdit,QPushButton,QMessageBox)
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


class TaskPolicyAdminDialog(QDialog):
    """Configure existing candidate policies; publication stays in the MOCK taxonomy authority."""
    def __init__(self,authority,administrator,parent=None):
        super().__init__(parent)
        from backend.studio.cv2d_policy_authority import admin_inventory
        from backend.studio.cv2d_task_policy import PROFILES
        from backend.studio.training_class_mapping import json_object
        self.authority,self.administrator=authority,administrator
        self.descriptor,self.taxonomy,self.inventory=admin_inventory(authority,administrator)
        self.snapshot=json_object(self.taxonomy)
        self.setWindowTitle("MOCK · Настройки ML Task Policy")
        self.resize(750,650)
        layout=QVBoxLayout(self)
        note=QLabel("Проект: "+self.descriptor.project_id+" · mlH915 "+self.descriptor.version+
                    ". Публикация новой версии не изменяет сохранённые ревизии; допуск к обучению отдельно.")
        note.setWordWrap(True);layout.addWidget(note)
        form=QFormLayout();layout.addLayout(form)
        self.existing=QComboBox()
        self.existing.addItem("Новая политика",None)
        for sha,policy in self.inventory:
            label=policy["taskProfile"]+" · "+policy["domain"]
            if policy["taxonomySha256"]!=self.descriptor.sha256:label+=" (устаревшая таксономия)"
            self.existing.addItem(label,sha)
        form.addRow("Политика",self.existing)
        self.profile=QComboBox();self.profile.addItems(PROFILES);self.profile.setCurrentText("SEMANTIC_SEGMENTATION")
        form.addRow("ML-профиль",self.profile)
        self.domain=QLineEdit("default");form.addRow("Домен (ID)",self.domain)
        self.scope=QComboBox();self.scope.addItems(["ALL","EXACT","SUBTREE","NONE"]);form.addRow("Область классов",self.scope)
        self.root=QComboBox()
        for c in self.snapshot["categories"]:
            if c["active"]:self.root.addItem(c["code"]+" · "+c["name"],c["code"])
        form.addRow("Корень области",self.root)
        self.mode=QComboBox();self.mode.addItems(["SINGLE_LABEL","MULTI_LABEL"]);form.addRow("Режим классификации",self.mode)
        self.projection=QComboBox();self.projection.addItems(["STRICT","PRESERVE_OUTSIDE_SCOPE"]);form.addRow("Проекция классификации",self.projection)
        self.version=QLineEdit("1");form.addRow("Версия инструкции",self.version)
        self.guideline=QPlainTextEdit();self.guideline.setPlaceholderText("Опишите критерии разметки и проверки для этого проекта.")
        form.addRow("Инструкция",self.guideline)
        self.preview=QPlainTextEdit();self.preview.setReadOnly(True);layout.addWidget(self.preview,1)
        self.preview_button=QPushButton("Проверить / Preview");self.preview_button.clicked.connect(self.prepare);layout.addWidget(self.preview_button)
        self.publish_button=QPushButton("Опубликовать проверенную политику")
        self.publish_button.setEnabled(False);self.publish_button.clicked.connect(self.commit);layout.addWidget(self.publish_button)
        self.pending=None
        self.existing.currentIndexChanged.connect(self.load_existing)
        for field in (self.profile,self.scope,self.root,self.mode,self.projection):
            field.currentIndexChanged.connect(self.invalidate)
        for field in (self.domain,self.version,self.guideline):field.textChanged.connect(self.invalidate)
        self.invalidate()

    def invalidate(self,*_):
        classification=self.profile.currentText()=="CLASSIFICATION"
        self.mode.setEnabled(classification);self.projection.setEnabled(classification)
        self.root.setEnabled(self.scope.currentText() in ("EXACT","SUBTREE"))
        self.pending=None;self.publish_button.setEnabled(False);self.preview.clear()

    def load_existing(self,*_):
        sha=self.existing.currentData()
        if sha is None:
            self.profile.setCurrentText("SEMANTIC_SEGMENTATION")
            self.domain.setText("default");self.scope.setCurrentText("ALL")
            self.version.setText("1");self.guideline.clear()
            self.invalidate()
            return
        policy=next(p for key,p in self.inventory if key==sha)
        self.profile.setCurrentText(policy["taskProfile"])
        self.domain.setText(policy["domain"]);self.scope.setCurrentText(policy["selectionMode"])
        self.root.setCurrentIndex(self.root.findData(policy["scopeCategoryCode"]))
        if policy["classificationMode"]:self.mode.setCurrentText(policy["classificationMode"])
        self.projection.setCurrentText(policy["classificationProjection"])
        self.version.setText(policy["guidelineVersion"]);self.guideline.setPlainText(policy["guidelineText"])
        self.invalidate()

    def prepare(self):
        from backend.studio.cv2d_task_policy import build_policy
        from backend.studio.training_class_mapping import digest,json_object
        import json
        self.invalidate()
        try:
            profile=self.profile.currentText();scope=self.scope.currentText()
            raw=build_policy(self.descriptor,self.taxonomy,profile,domain=self.domain.text().strip(),
                selection_mode=scope,category_code=self.root.currentData() if scope in ("EXACT","SUBTREE") else None,
                classification_mode=self.mode.currentText() if profile=="CLASSIFICATION" else None,
                classification_projection=self.projection.currentText() if profile=="CLASSIFICATION" else "STRICT",
                guideline_version=self.version.text().strip(),guideline_text=self.guideline.toPlainText())
            data=json_object(raw)
            previous=next((sha for sha,p in self.inventory
                if (p["taskProfile"],p["domain"])==(data["taskProfile"],data["domain"])),None)
            self.pending=(raw,previous)
            self.preview.setPlainText(json.dumps({"sha256":digest(raw),"previousSha256":previous,"policy":data},ensure_ascii=False,indent=2))
            self.publish_button.setEnabled(True)
        except Exception as exc:
            self.preview.setPlainText("Не удалось создать политику: "+str(exc))

    def commit(self):
        from backend.studio.cv2d_policy_authority import publish
        if self.pending is None:return
        raw,previous=self.pending
        if QMessageBox.question(self,"ML Task Policy","Опубликовать проверенную политику для проекта?")!=QMessageBox.StandardButton.Yes:return
        if self.pending!=(raw,previous):return
        try:
            publish(self.authority,self.administrator,raw,expected_sha=previous)
            self.accept()
        except Exception as exc:
            self.invalidate()
            self.preview.setPlainText("Публикация отклонена: "+str(exc)+". Откройте настройки повторно.")
