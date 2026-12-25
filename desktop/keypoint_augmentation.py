"""Modal progress and cancellation for an isolated R9 augmentation."""
from PySide6.QtWidgets import QDialog,QLabel,QProgressBar,QPushButton,QVBoxLayout

from desktop.jobs import StudioJob


class KeypointAugmentationDialog(QDialog):
    def __init__(self,parent,operation,*,title="Keypoints · аугментация",label="Keypoints HFLIP"):
        super().__init__(parent)
        self.setWindowTitle(title)
        layout=QVBoxLayout(self)
        self.message=QLabel("Подготовка…");self.message.setWordWrap(True)
        layout.addWidget(self.message)
        bar=QProgressBar();bar.setRange(0,0);layout.addWidget(bar)
        self.cancel=QPushButton("Отменить");layout.addWidget(self.cancel)
        self.job=StudioJob(operation,self,label=label)
        self.job.progress.connect(self.message.setText)
        self.job.finished.connect(self.accept)
        self.cancel.clicked.connect(self.reject)

    def exec(self):
        self.job.start()
        result=super().exec()
        self.job.wait()
        return result

    def reject(self):
        if self.job.isRunning():
            if self.job.control.cancel():
                self.message.setText("Отмена до публикации…")
            else:self.message.setText("Завершение атомарной публикации…")
            self.cancel.setEnabled(False)
        else:super().reject()

    def closeEvent(self,event):
        if self.job.isRunning():
            self.reject();event.ignore()
        else:super().closeEvent(event)
