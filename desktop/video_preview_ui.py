"""Opt-in candidate route in existing ClientWindow; no separate annotation editor."""
import os
import sys
from pathlib import Path
import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage,QColor,QPixmap,QPainter
from PySide6.QtWidgets import QDialog,QVBoxLayout,QLabel,QComboBox,QPushButton,QInputDialog,QMessageBox,QHBoxLayout,QSlider
from pycocotools import mask as cm
from backend.studio.segmentation import Prompts
from backend.studio.geometry import coco_stats
from backend.studio.cv2d_video_preview import forward_ids,read_frame,accept_frame

def enabled():
    return not getattr(sys,"frozen",False) and os.environ.get("MLF_VIDEO_DEV")=="1"

def pack_config():
    if not enabled():raise PermissionError("Video candidate disabled")
    pack=os.environ.get("MLF_VIDEO_PACK");params=os.environ.get("MLF_VIDEO_PARAMETERS")
    if not pack or not params:raise ValueError("Set MLF_VIDEO_PACK and MLF_VIDEO_PARAMETERS to verified local files")
    return Path(pack),Path(params)

def idle(window):
    return (window.asset is not None and window._job is None and not window.dirty
            and not window.canvas.has_unfinished_geometry()
            and window.canvas.ai_corner is None and not window.canvas.edit_block_reason)

class ReviewDialog(QDialog):
    def __init__(self,window,results):
        super().__init__(window);self.window=window;self.results=results
        self.setWindowTitle("Universal2D · Video AI Preview (candidate)")
        layout=QVBoxLayout(self)
        note=QLabel("Маски — предложения AI. Выберите один кадр для сохранения в DRAFT. Потерянный объект не восстанавливается автоматически.")
        note.setWordWrap(True);layout.addWidget(note)
        self.frames=QComboBox();self.image=QLabel();self.image.setAlignment(Qt.AlignmentFlag.AlignCenter)
        for i,(frame,tracks) in enumerate(results):
            self.frames.addItem(f"Кадр {frame.decoded_index} · "+("LOST" if tracks["track1"] is None else "AI proposal"),i)
        layout.addWidget(self.frames)
        navigation=QHBoxLayout()
        self.previous_btn=QPushButton("←");self.previous_btn.setAccessibleName("Предыдущий кадр")
        self.next_btn=QPushButton("→");self.next_btn.setAccessibleName("Следующий кадр")
        self.timeline=QSlider(Qt.Orientation.Horizontal);self.timeline.setObjectName("video_frame_timeline")
        self.timeline.setRange(0,len(results)-1);self.timeline.setAccessibleName("Позиция кадра")
        self.frame_info=QLabel();self.frame_info.setWordWrap(True)
        navigation.addWidget(self.previous_btn);navigation.addWidget(self.timeline,1);navigation.addWidget(self.next_btn)
        layout.addLayout(navigation);layout.addWidget(self.frame_info);layout.addWidget(self.image,1)
        self.previous_btn.clicked.connect(lambda:self.frames.setCurrentIndex(max(0,self.frames.currentIndex()-1)))
        self.next_btn.clicked.connect(lambda:self.frames.setCurrentIndex(min(self.frames.count()-1,self.frames.currentIndex()+1)))
        self.timeline.valueChanged.connect(self.frames.setCurrentIndex)
        self.accept_btn=QPushButton("Сохранить выбранную маску как DRAFT")
        self.accept_btn.clicked.connect(self.accept);layout.addWidget(self.accept_btn)
        cancel=QPushButton("Закрыть без изменений");cancel.clicked.connect(self.reject);layout.addWidget(cancel)
        self.frames.currentIndexChanged.connect(self.refresh);self.resize(780,620);self.refresh()
    def selected(self):
        frame,tracks=self.results[self.frames.currentData()]
        return frame,tracks["track1"]
    def refresh(self,*_):
        frame,proposal=self.selected()
        i=self.frames.currentIndex()
        self.timeline.blockSignals(True)
        try:self.timeline.setValue(i)
        finally:self.timeline.blockSignals(False)
        self.previous_btn.setEnabled(i>0);self.next_btn.setEnabled(i+1<self.frames.count())
        self.frame_info.setText(f"{i+1}/{self.frames.count()} · Frame {frame.decoded_index} · PTS {frame.pts} · "+("LOST" if proposal is None else "AI proposal"))
        raw=self.window.studio.get_image(frame.identity.asset_id)
        import hashlib
        if hashlib.sha256(raw).hexdigest()!=frame.identity.sha256:
            self.image.setText("Исходный кадр изменился");self.accept_btn.setEnabled(False);return
        image=QImage.fromData(raw,"PNG")
        if proposal is not None:
            w,h=frame.identity.width,frame.identity.height
            pixels=np.ascontiguousarray(cm.decode(coco_stats(proposal.object(),w,h)["rle"]),dtype=np.uint8)
            overlay=QImage(pixels.data,w,h,pixels.strides[0],QImage.Format.Format_Indexed8).copy()
            overlay.setColorTable([QColor(0,0,0,0).rgba(),QColor(80,160,255,145).rgba()])
            image=image.convertToFormat(QImage.Format.Format_ARGB32)
            painter=QPainter(image);painter.drawImage(0,0,overlay);painter.end()
        self.image.setPixmap(QPixmap.fromImage(image).scaled(720,440,Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.SmoothTransformation))
        self.accept_btn.setEnabled(proposal is not None)

def run(window):
    if not enabled() or not idle(window):return
    try:
        window._ai_timer.stop()
        pack,parameters=pack_config()
        identifier=window.asset["id"];revision=window.asset["revision"]
        category=window.category.currentData()
        prompt=Prompts(tuple(window.canvas.ai_points),window.canvas.ai_box)
        studio,session,authority,sam=window.studio,window.session,window.authority,window.sam
        taxonomy=window.taxonomy_descriptor
        epoch=window._ai_epoch

        def current_context():
            return (enabled() and idle(window) and window.studio is studio
                    and window.session==session and window.authority is authority
                    and window.taxonomy_descriptor==taxonomy and window._ai_epoch==epoch
                    and (window.asset["id"],window.asset["revision"])==(identifier,revision)
                    and window.category.currentData()==category and not window.ai_roi.isChecked()
                    and Prompts(tuple(window.canvas.ai_points),window.canvas.ai_box)==prompt)

        def context_or_discard():
            if current_context():return True
            window.status.setText("Устаревшее Video AI-предложение отброшено")
            return False

        # Whole canonical frame only, not ROI inference or modified source pixels.
        if window.ai_roi.isChecked():raise ValueError("Отключите локальный AI ROI для видеотрекинга")
        prompt.arrays(studio.segmentation_input(identifier)[0])
        count,ok=QInputDialog.getInt(window,"SAM 2.1 Video","Число кадров, включая ключевой (2–16):",4,2,16)
        if not ok or not context_or_discard():return
        def operation(control):
            ids=forward_ids(studio,identifier,count)
            return sam.preview_video(studio,session,authority,pack,parameters,ids,{"track1":(category,prompt)},control)
        def success(results):
            if not context_or_discard():return
            dialog=ReviewDialog(window,results)
            if dialog.exec()!=QDialog.DialogCode.Accepted or not context_or_discard():return
            frame,proposal=dialog.selected()
            if proposal is None or proposal.category!=category:return
            if QMessageBox.question(window,"Video AI","Сохранить только выбранную маску как новый черновик?")!=QMessageBox.StandardButton.Yes:return
            if not context_or_discard():return
            def persist(control):
                control.checkpoint()
                # Existing publication boundary disables cancellation before draft write.
                control.publish()
                return accept_frame(studio,session,authority,frame,proposal,confirmed=True)
            def saved(asset):
                window.open_page(window.editor_page);window.load_asset(asset["id"])
                window.overlay.setCurrentIndex(window.overlay.findData("ALL_MASKS"))
                window.status.setText("Video AI: DRAFT сохранён. Требуется ручная проверка и QC.")
            window.start_job("Video AI · DRAFT…",persist,saved,cancellable=False)
        window.start_job("SAM 2.1 Video CPU…",operation,success)
    except Exception as exc:window.show_error(exc)
