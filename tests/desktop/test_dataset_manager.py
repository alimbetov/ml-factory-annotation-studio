"""Native Qt dialog route and explicit group selection (offscreen)."""
import time
from PySide6.QtWidgets import QApplication, QPushButton
from PySide6.QtCore import QCoreApplication, QEvent
from PIL import Image
from backend.studio.mock_catalog import MockCatalog, MockSession, workspace_for
from backend.studio.mock_intake import MockIntake
from backend.studio.service import Studio
from desktop.dataset_manager import DatasetManagerDialog
from test_mock_dataset import submit, REVIEWER

def test_manager_group_selector(tmp_path):
    app = QApplication.instance() or QApplication([])
    authority = MockCatalog(tmp_path/"authority")
    session = MockSession("annotator-a","plants")
    path = tmp_path/"image.png"
    Image.new("RGB",(64,64),(50,100,200)).save(path)
    with Studio(workspace_for(authority.root,session)) as studio:
        MockIntake(studio,session,authority)
        _,group = submit(studio,authority,session,path)
    dialog = DatasetManagerDialog(authority,REVIEWER)
    deadline = time.monotonic()+30
    while dialog.job is not None and time.monotonic()<deadline:
        app.processEvents()
        time.sleep(.01)
    assert dialog.job is None
    assert dialog.receipts.count() == 1
    dialog.receipts.item(0).setSelected(True)
    assert set(dialog.group_controls) == {group}
    assert dialog.group_controls[group].currentText() == "UNASSIGNED"
    dialog.group_controls[group].setCurrentText("TRAIN")
    assert dialog.group_controls[group].currentText() == "TRAIN"
    assert any("Экспортировать" in b.text() for b in dialog.findChildren(QPushButton))
    dialog.close()
    dialog.deleteLater()
    QCoreApplication.sendPostedEvents(None,QEvent.Type.DeferredDelete)
    app.processEvents()


def test_dataset_receipt_heading_wraps_without_expanding_dialog(tmp_path):
    from PySide6.QtGui import QFont
    from PySide6.QtWidgets import QLabel
    app=QApplication.instance() or QApplication([])
    dialog=DatasetManagerDialog(MockCatalog(tmp_path/"authority"),REVIEWER)
    try:
        label=next(w for w in dialog.findChildren(QLabel) if w.text()=="Выберите утверждённые пакеты")
        font=QFont(label.font());font.setPixelSize(24)
        font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing,28)
        label.setFont(font)
        assert label.fontMetrics().horizontalAdvance(label.text())>920
        dialog.resize(920,720);dialog.show();app.processEvents()
        assert label.wordWrap() and dialog.width()==920
        assert label.height()>=label.heightForWidth(label.width())
    finally:
        if dialog.job:dialog.job.wait();app.processEvents()
        dialog.close();dialog.deleteLater()


def test_dataset_actions_fit_compact_native_font(tmp_path):
    """All existing actions fit the 1280x800 target with chrome allowance."""
    from PySide6.QtCore import QPoint, QRect, Qt
    from PySide6.QtGui import QFont
    from PySide6.QtWidgets import QLabel
    app = QApplication.instance() or QApplication([])
    original = app.font()
    authority = MockCatalog(tmp_path/"authority")
    session=MockSession("annotator-a","plants")
    path=tmp_path/"populated.png"
    Image.new("RGB",(64,64),(50,100,200)).save(path)
    with Studio(workspace_for(authority.root,session)) as studio:
        MockIntake(studio,session,authority)
        _,group=submit(studio,authority,session,path)
    assert len(group)>30
    try:
        for pixels,wide,minimum_tracking in ((19,False,0.0),(24,False,0.0),
                                             (24,True,0.0),(24,True,12.0),(24,True,20.0),
                                             (24,True,28.0),(24,True,36.0),
                                             (24,True,44.0),(24,True,52.0)):
            font=QFont(original)
            font.setPixelSize(pixels)  # logical pixels, independent of platform DPI
            if wide:
                # Windows measured a 1329px dialog from the uncompacted
                # native widgets. Real font tracking reproduces at least
                # that two-column minimum without mocking a sizeHint.
                probes=[QPushButton(title) for title in (
                    "Подготовить / просмотреть два файла",
                    "CV2D · Freeze проверенный рецепт")]
                try:
                    spacing=minimum_tracking
                    for _ in range(12):
                        font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing,spacing)
                        for probe in probes:probe.setFont(font)
                        measured=sum(probe.sizeHint().width() for probe in probes)
                        if measured>=1329:break
                        spacing+=max(1.0,(1329-measured)/sum(len(p.text()) for p in probes))
                    assert measured>=1329,(measured,spacing)
                finally:
                    for probe in probes:probe.deleteLater()
                    QCoreApplication.sendPostedEvents(None,QEvent.Type.DeferredDelete)
            app.setFont(font)
            dialog=DatasetManagerDialog(authority,REVIEWER)
            try:
                dialog.resize(1200,720)
                dialog.show()
                deadline=time.monotonic()+30
                while dialog.job is not None and time.monotonic()<deadline:
                    app.processEvents()
                    time.sleep(.01)
                app.processEvents()
                assert dialog.job is None and dialog.receipts.count()==1
                item=dialog.receipts.item(0)
                item.setSelected(True)
                assert item.data(Qt.ItemDataRole.UserRole)[2]==group
                assert group in item.toolTip()
                assert dialog.width()<=1200 and dialog.height()<=720,(
                    pixels,wide,minimum_tracking,dialog.minimumSizeHint().toTuple(),
                    [dialog.layout().itemAt(i).minimumSize().toTuple()
                     for i in range(dialog.layout().count())])
                buttons=dialog.findChildren(QPushButton)
                assert len(buttons)==11
                assert all(button.text() for button in buttons)
                assert len({button.text() for button in buttons})==11
                assert {button.accessibleName() for button in buttons}=={
                    "Загрузить утверждённые пакеты","Выбрать все из текущей группы",
                    "Создать следующую версию","Keypoints · датасеты проекта…",
                    "CV2D · TRAIN Pool / Split Recipe","CV2D · Freeze проверенный рецепт",
                    "Показать выбранную версию","Экспортировать версию в ZIP",
                    "Подготовить / просмотреть два файла","Сохранить два файла",
                    "Отправить два файла · MOCK"}
                for button in buttons:
                    assert button.toolTip(),button.text()
                    rect=QRect(button.mapTo(dialog,QPoint(0,0)),button.size())
                    assert button.isVisible() and dialog.rect().contains(rect),button.text()
                    assert button.width()>=button.sizeHint().width(),button.text()
                    assert button.height()>=button.sizeHint().height(),button.text()
                # Default dialog width, real long group ID and populated combo.
                dialog.resize(920,720)
                app.processEvents()
                assert dialog.size().toTuple()==(920,720),(
                    pixels,wide,minimum_tracking,dialog.minimumSizeHint().toTuple())
                for button in buttons:
                    rect=QRect(button.mapTo(dialog,QPoint(0,0)),button.size())
                    assert button.isVisible() and dialog.rect().contains(rect),button.text()
                    assert button.width()>=button.sizeHint().width(),button.text()
                    assert button.height()>=button.sizeHint().height(),button.text()
                warning=next(label for label in dialog.findChildren(QLabel)
                             if label.accessibleName().startswith("Только независимо утверждённые"))
                assert warning.toolTip()==warning.accessibleName()
                assert warning.height()>=warning.heightForWidth(warning.width())
                for heading_name in ("Выберите утверждённые пакеты",
                                     "Назначьте TRAIN / VAL / TEST каждой выбранной группе"):
                    heading=next(label for label in dialog.findChildren(QLabel)
                                 if label.accessibleName()==heading_name)
                    assert heading.toolTip()==heading_name
                    assert heading.height()>=heading.heightForWidth(heading.width())
                for field in (dialog.dataset_id,dialog.version):
                    rect=QRect(field.mapTo(dialog,QPoint(0,0)),field.size())
                    assert field.isVisible() and dialog.rect().contains(rect)
                    assert field.width()>=field.minimumSizeHint().width()
                combo=dialog.group_controls[group]
                viewport=dialog.groups.viewport()
                rect=QRect(combo.mapTo(viewport,QPoint(0,0)),combo.size())
                assert viewport.rect().contains(rect),(group,rect,viewport.rect())
                label=dialog.groups.itemWidget(dialog.groups.item(0)).findChild(QLabel)
                assert label.toolTip()==group and label.accessibleName()==group
                assert label.text() and label.fontMetrics().horizontalAdvance(label.text())<=label.contentsRect().width()
                assert viewport.rect().contains(QRect(label.mapTo(viewport,QPoint(0,0)),label.size()))
                combo.setCurrentText("TRAIN")
                assert dialog.group_controls[group].currentText()=="TRAIN"
                if minimum_tracking==36.0:
                    # Simulate the extra vertical cost of taller native controls
                    # after all unchanged native assertions have passed.
                    for button in buttons:
                        button.setMinimumHeight(max(44,button.minimumSizeHint().height()))
                    dialog.resize(920,720)
                    app.processEvents()
                    assert dialog.size().toTuple()==(920,720)
                    assert warning.height()>=warning.heightForWidth(warning.width())
                    assert dialog.detail.isVisible() and dialog.detail.viewport().height()>=dialog.detail.fontMetrics().height()
                    assert not dialog.receipts.geometry().intersects(dialog.detail.geometry())
                    assert viewport.rect().contains(QRect(combo.mapTo(viewport,QPoint(0,0)),combo.size()))
                    assert all(dialog.rect().contains(QRect(b.mapTo(dialog,QPoint(0,0)),b.size()))
                               for b in buttons)
            finally:
                dialog.close()
                dialog.deleteLater()
                QCoreApplication.sendPostedEvents(None,QEvent.Type.DeferredDelete)
                app.processEvents()
    finally:
        app.setFont(original)
