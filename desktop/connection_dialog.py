"""Native connection settings, explicit unauthenticated reachability check only."""
from PySide6.QtCore import QUrl, QTimer, Qt
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkRequest, QNetworkReply
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QFormLayout,QLabel,QLineEdit,QCheckBox,
                               QPushButton,QMessageBox,QHBoxLayout)
from .connection_profile import ConnectionProfile, save_profile, probe_result


class ConnectionDialog(QDialog):
    def __init__(self,profile,path,parent=None,*,editable=True):
        super().__init__(parent)
        self.profile,self.path=profile,path
        self.editable=editable
        self.reply=None
        self.network=QNetworkAccessManager(self)
        self.timer=QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.timeout)
        self.setWindowTitle("ML Factory · Настройки подключения")
        self.resize(620,350)
        layout=QVBoxLayout(self)
        note=QLabel("Один HTTPS-домен для API. MOCK использует только локальные демонстрационные данные. LIVE требует согласованного API и OIDC.")
        note.setWordWrap(True)
        layout.addWidget(note)
        form=QFormLayout()
        self.mock=QCheckBox("Включить MOCK (без сети)")
        self.mock.setChecked(profile.mode=="MOCK")
        self.origin=QLineEdit(profile.server_origin)
        self.origin.setPlaceholderText("ml.example.org")
        self.origin.setMaxLength(512)
        form.addRow("Режим",self.mock)
        form.addRow("Домен сервера",self.origin)
        layout.addLayout(form)
        self.endpoint=QLabel()
        self.endpoint.setWordWrap(True)
        self.endpoint.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.endpoint)
        self.status=QLabel("Проверка соединения не выполнялась.")
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.status)
        self.test_button=QPushButton("Проверить HTTPS /v1/session")
        self.test_button.clicked.connect(self.probe)
        layout.addWidget(self.test_button)
        actions=QHBoxLayout()
        self.apply_button=QPushButton("Сохранить настройки")
        self.apply_button.clicked.connect(self.apply)
        actions.addWidget(self.apply_button)
        cancel=QPushButton("Закрыть" if not editable else "Отмена")
        cancel.clicked.connect(self.reject)
        actions.addWidget(cancel)
        layout.addLayout(actions)
        self.mock.toggled.connect(self.changed)
        self.origin.textChanged.connect(self.changed)
        self.mock.setEnabled(editable)
        self.origin.setReadOnly(not editable)
        self.apply_button.setVisible(editable)
        if not editable:
            layout.addWidget(QLabel("Для смены режима завершите текущий сеанс и откройте настройки на экране входа."))
        self.changed()

    def candidate(self):
        return ConnectionProfile("MOCK" if self.mock.isChecked() else "LIVE",self.origin.text().strip())

    def changed(self,*_):
        self.stop_probe()
        self.status.setText("Проверка соединения не выполнялась.")
        try:
            profile=self.candidate()
            self.endpoint.setText("MOCK: сетевой обмен отключён" if profile.mode=="MOCK" else "API: "+profile.server_origin+"/v1")
            self.apply_button.setEnabled(self.editable)
            self.test_button.setEnabled(profile.mode=="LIVE")
        except ValueError as exc:
            self.endpoint.setText(str(exc))
            self.apply_button.setEnabled(False)
            self.test_button.setEnabled(False)

    def apply(self):
        if not self.editable:
            return
        try:
            profile=self.candidate()
            if self.path is not None:
                save_profile(self.path,profile)
            self.profile=profile
            self.accept()
        except (ValueError,OSError) as exc:
            QMessageBox.warning(self,"Настройки",str(exc))

    def probe(self):
        try:
            profile=self.candidate()
            url=profile.session_url()
        except ValueError as exc:
            self.status.setText(str(exc))
            return
        self.stop_probe()
        request=QNetworkRequest(QUrl(url))
        request.setAttribute(QNetworkRequest.Attribute.RedirectPolicyAttribute,
                             QNetworkRequest.RedirectPolicy.ManualRedirectPolicy)
        request.setAttribute(QNetworkRequest.Attribute.CookieLoadControlAttribute,QNetworkRequest.LoadControl.Manual)
        request.setAttribute(QNetworkRequest.Attribute.CookieSaveControlAttribute,QNetworkRequest.LoadControl.Manual)
        request.setRawHeader(b"Accept",b"application/json")
        self.reply=self.network.get(request)
        reply=self.reply
        reply.setReadBufferSize(8192)
        reply.sslErrors.connect(lambda errors: self.tls_failed(reply))
        reply.metaDataChanged.connect(lambda: self.read_status(reply))
        reply.finished.connect(lambda: self.finished(reply))
        self.timer.start(8000)
        self.test_button.setEnabled(False)
        self.status.setText("Проверка HTTPS…")

    def read_status(self,reply):
        if reply is not self.reply:
            return
        status=reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
        if status is not None:
            _,message=probe_result(int(status))
            self.complete(message)

    def tls_failed(self,reply):
        if reply is self.reply:
            self.complete("TLS: сертификат сервера не подтверждён. Проверка остановлена.")

    def finished(self,reply):
        if reply is not self.reply:
            return
        status=reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
        if status is not None:
            _,message=probe_result(int(status))
        else:
            code=reply.error()
            errors=QNetworkReply.NetworkError
            message={errors.HostNotFoundError:"DNS: имя сервера не найдено.",
                     errors.ConnectionRefusedError:"Сервер отклонил соединение.",
                     errors.RemoteHostClosedError:"Сервер разорвал соединение.",
                     errors.TimeoutError:"Таймаут соединения.",
                     errors.SslHandshakeFailedError:"TLS: защищённое соединение не подтверждено."}.get(code,"Нет подтверждённого HTTP-ответа. Проверьте сеть и настройки сервера.")
        self.complete(message)

    def timeout(self):
        self.complete("Таймаут проверки HTTPS (8 секунд).")

    def complete(self,message):
        self.stop_probe()
        self.status.setText(message)
        try:
            self.test_button.setEnabled(self.candidate().mode=="LIVE")
        except ValueError:
            self.test_button.setEnabled(False)

    def stop_probe(self):
        self.timer.stop()
        reply,self.reply=self.reply,None
        if reply is not None:
            if not reply.isFinished():
                reply.abort()
            reply.deleteLater()

    def done(self,result):
        self.stop_probe()
        super().done(result)
