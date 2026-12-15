"""Source-family marking and preview; no independent transfer implementation."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QLabel,QTreeWidget,QTreeWidgetItem,
                              QPushButton,QMessageBox,QAbstractItemView)

class SourceFamilyDialog(QDialog):
    def __init__(self,service,identifier,parent=None):
        super().__init__(parent)
        self.service=service
        self.root,rows=service.inventory(identifier)
        self.selection={}
        self.send_requested=False
        self.setWindowTitle("На отправку · исходная фотография и производные")
        self.resize(1050,620)
        layout=QVBoxLayout(self)
        note=QLabel("Отметьте точные локально подтверждённые ревизии. Черновики видны, но не отправляются. "
                    "Сначала Reviewer утверждает базовую ROI, затем её SARA. dataset.zip формируется Reviewer после приёмки.")
        note.setWordWrap(True);layout.addWidget(note)
        self.tree=QTreeWidget()
        self.tree.setObjectName("source_family_tree")
        self.tree.setHeaderLabels(["На отправку / материал","Размер","Ревизия","Локально","Отправка","Тимлид"])
        self.tree.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        layout.addWidget(self.tree)
        self.nodes={}
        self.rows=rows
        for a in rows:
            label=("Оригинал · " if a["depth"]==0 else ("SARA · " if a["kind"]=="AUGMENTED_IMAGE" else "ROI / кадр · "))+a["name"]
            if a["staleMark"]:label+=" · старая отметка"
            node=QTreeWidgetItem([label,f"{a['width']} × {a['height']}",str(a["revision"]),a["status"],a["transfer"],a["review"]])
            if a["parentId"] is None:self.tree.addTopLevelItem(node)
            else:self.nodes[a["parentId"]].addChild(node)
            self.nodes[a["id"]]=node
            if a["lastError"]:node.setToolTip(4,a["lastError"])
            node.setData(0,Qt.ItemDataRole.UserRole,a["id"])
            if a["eligible"]:
                node.setFlags(node.flags()|Qt.ItemFlag.ItemIsUserCheckable)
                node.setCheckState(0,Qt.CheckState.Checked if a["marked"] else Qt.CheckState.Unchecked)
            else:node.setToolTip(0,"Требуется локальное подтверждение и привязка классификатора.")
        self.tree.expandAll()
        for col in range(1,6):self.tree.resizeColumnToContents(col)
        self.tree.setColumnWidth(0,470)
        self.count=QLabel();layout.addWidget(self.count)
        actions=QHBoxLayout();layout.addLayout(actions)
        for title,action in (("Отметить все готовые",lambda:self.select_all(True)),
                             ("Снять отметки",lambda:self.select_all(False)),
                             ("Сохранить отметки",lambda:self.commit(False)),
                             ("Отправить отмеченные · MOCK",lambda:self.commit(True)),
                             ("Закрыть",self.reject)):
            button=QPushButton(title);button.clicked.connect(action);actions.addWidget(button)
        self.tree.itemChanged.connect(self.refresh_count)
        self.refresh_count()

    def selected(self):
        return {a["id"]:a["revision"] for a in self.rows if a["eligible"] and
                self.nodes[a["id"]].checkState(0)==Qt.CheckState.Checked}

    def refresh_count(self,*_):
        selected=self.selected()
        self.count.setText(f"На отправку: {len(selected)} из {len(self.rows)} · "
            "включая SARA: "+str(sum(a["id"] in selected and a["kind"]=="AUGMENTED_IMAGE" for a in self.rows)))

    def select_all(self,enabled):
        for a in self.rows:
            if a["eligible"]:
                self.nodes[a["id"]].setCheckState(0,Qt.CheckState.Checked if enabled else Qt.CheckState.Unchecked)

    def commit(self,send):
        selected=self.selected()
        if send:
            if not selected:return
            if QMessageBox.question(self,"MOCK · групповая отправка",
                f"Отправить {len(selected)} отмеченных ревизий? Оригинал должен быть зарегистрирован, lease активен. "
                "SARA без утверждённой базовой ROI останется заблокированной.",
                QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No)!=QMessageBox.StandardButton.Yes:return
        try:self.service.replace_marks(self.root,selected)
        except Exception as exc:
            QMessageBox.warning(self,"Source Family",str(exc));return
        self.selection=selected
        self.send_requested=send
        self.accept()
