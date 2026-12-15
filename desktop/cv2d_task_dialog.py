"""Explicit opt-in single-policy facts editor, no automatic assertions."""
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QFormLayout,QLabel,QComboBox,QCheckBox,
                               QScrollArea,QWidget,QDialogButtonBox)
from PySide6.QtCore import Qt
from backend.studio.training_class_mapping import canonical


class TaskFactsDialog(QDialog):
    def __init__(self,policies,parent=None):
        super().__init__(parent);self.setWindowTitle("Universal2D · Task Evidence (MOCK)")
        self.policies=policies
        layout=QVBoxLayout(self)
        note=QLabel("Выберите опубликованную политику. Подтвердите факты вручную. "
                    "Preview не является независимым одобрением. Сохраняется новый одно-политиковый черновик.")
        note.setWordWrap(True);layout.addWidget(note)
        self.selector=QComboBox()
        for sha,p in policies:self.selector.addItem(p["taskProfile"]+" · "+p["domain"],sha)
        layout.addWidget(self.selector)
        self.guide=QLabel();self.guide.setWordWrap(True);self.guide.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.guide)
        self.scroll=QScrollArea();self.scroll.setWidgetResizable(True);layout.addWidget(self.scroll)
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("QC / Preview")
        buttons.accepted.connect(self.accept);buttons.rejected.connect(self.reject);layout.addWidget(buttons)
        self.selector.currentIndexChanged.connect(self.rebuild)
        self.resize(560,540);self.rebuild()

    def rebuild(self,*_):
        _,policy=self.policies[self.selector.currentIndex()]
        self.guide.setText(policy["guidelineVersion"]+" · "+policy["guidelineText"])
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

    def claims(self):
        sha,p=self.policies[self.selector.currentIndex()]
        facts={key:(field.isChecked() if isinstance(field,QCheckBox) else field.currentText())
               for key,field in self.fields.items()}
        if p["taskProfile"]=="CLASSIFICATION":
            facts["classStates"]={key:field.currentText() for key,field in self.classes.items()}
        return [(canonical(p),sha,facts)]
