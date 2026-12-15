"""Native Team Lead workspace, offline MOCK."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QLabel,QPushButton,QListWidget,QListWidgetItem,QComboBox,QFileDialog,QMessageBox,QLineEdit,QTabWidget,QWidget,QCheckBox)
from backend.studio.team_lead import TeamLead

class TeamLeadDialog(QDialog):
    def __init__(self,authority,reviewer,parent=None):
        super().__init__(parent)
        self.service=TeamLead(authority,reviewer)
        self.setWindowTitle("Team Lead · MOCK · "+self.service.project);self.resize(950,650)
        layout=QVBoxLayout(self)
        layout.addWidget(QLabel("Управление исходниками и командой · локальная MOCK Authority"))
        tabs=QTabWidget();layout.addWidget(tabs)
        material=QWidget();tabs.addTab(material,"Материалы / задания")
        m=QVBoxLayout(material);actions=QHBoxLayout();m.addLayout(actions)
        self.upload=QPushButton("Загрузить фото / видео");self.upload.clicked.connect(self.register);actions.addWidget(self.upload)
        refresh=QPushButton("Обновить");refresh.clicked.connect(self.reload);actions.addWidget(refresh)
        self.query=QLineEdit();self.query.setPlaceholderText("Имя / Source ID / Task ID");m.addWidget(self.query)
        self.status_filter=QComboBox();self.status_filter.addItems(["ALL","REGISTERED","READY","QUARANTINED"]);m.addWidget(self.status_filter)
        self.rows=QListWidget();m.addWidget(self.rows)
        self.summary=QLabel();m.addWidget(self.summary)
        controls=QHBoxLayout();m.addLayout(controls)
        self.state=QComboBox();self.state.addItems(["REGISTERED","READY","QUARANTINED"]);controls.addWidget(self.state)
        self.assignee=QComboBox();controls.addWidget(self.assignee)
        self.apply=QPushButton("Применить допуск / назначение");self.apply.clicked.connect(self.change);controls.addWidget(self.apply)
        team=QWidget();tabs.addTab(team,"Команда проекта")
        t=QVBoxLayout(team);self.members=QListWidget();t.addWidget(self.members)
        self.member_active=QCheckBox("Доступ к проекту");t.addWidget(self.member_active)
        self.member_apply=QPushButton("Сохранить членство");self.member_apply.clicked.connect(self.change_member);t.addWidget(self.member_apply)
        self.members.currentItemChanged.connect(self.select_member);self.rows.currentItemChanged.connect(self.select_source)
        self.query.textChanged.connect(self.render);self.status_filter.currentTextChanged.connect(self.render)
        self.reload()

    def reload(self):
        self.snapshot=self.service.rows();self.member_snapshot=self.service.members()
        self.members.clear()
        for user,active in self.member_snapshot.items():
            item=QListWidgetItem(user+" · "+("ACTIVE" if active else "INACTIVE"));item.setData(Qt.ItemDataRole.UserRole,user);self.members.addItem(item)
        self.assignee.clear();self.assignee.addItem("Общая очередь",None)
        for u,a in self.member_snapshot.items():
            if a:self.assignee.addItem(u,u)
        self.render();self.select_member()

    def render(self,*_):
        self.rows.clear();q=self.query.text().strip().casefold();f=self.status_filter.currentText()
        for row in self.snapshot:
            s=row["source"]
            if (f!="ALL" and row["state"]!=f) or q not in (s.name+" "+s.id+" "+s.task_id).casefold():continue
            item=QListWidgetItem(f"{s.name} · {row['state']} · {row['assignee'] or 'общая очередь'} · lease: {row['leaseOwner'] or '—'}")
            item.setData(Qt.ItemDataRole.UserRole,row);self.rows.addItem(item)
        self.summary.setText(f"Исходников: {len(self.snapshot)} · допущено: {sum(r['state']=='READY' for r in self.snapshot)} · участников: {sum(self.member_snapshot.values())}")
        self.select_source()

    def select_source(self,*_):
        item=self.rows.currentItem();self.apply.setEnabled(item is not None)
        if item:
            row=item.data(Qt.ItemDataRole.UserRole);self.state.setCurrentText(row["state"])
            self.assignee.setCurrentIndex(max(0,self.assignee.findData(row["assignee"])))

    def select_member(self,*_):
        item=self.members.currentItem();self.member_apply.setEnabled(item is not None)
        if item:self.member_active.setChecked(self.member_snapshot[item.data(Qt.ItemDataRole.UserRole)])

    def register(self):
        paths,_=QFileDialog.getOpenFileNames(self,"Исходные материалы","","Фото / видео (*.png *.jpg *.jpeg *.mp4 *.mov *.avi)")
        failures=[]
        for path in paths:
            try:self.service.register(path)
            except Exception as exc:failures.append(str(exc))
        self.reload()
        if failures:QMessageBox.warning(self,"Импорт","\n".join(failures))

    def change(self):
        item=self.rows.currentItem()
        if item is None:return
        row=item.data(Qt.ItemDataRole.UserRole)
        try:self.service.change(row["source"].id,row["revision"],self.state.currentText(),self.assignee.currentData())
        except Exception as exc:QMessageBox.warning(self,"Назначение",str(exc))
        self.reload()

    def change_member(self):
        item=self.members.currentItem()
        if item is None:return
        try:self.service.set_member(item.data(Qt.ItemDataRole.UserRole),self.member_active.isChecked())
        except Exception as exc:QMessageBox.warning(self,"Членство",str(exc))
        self.reload()
