"""Original vector toolbar icons, drawn locally using Qt; no font or asset dependency."""
from PySide6.QtCore import QEvent, QObject, QPointF, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QIcon, QMouseEvent, QPainter, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import QAbstractButton, QToolTip, QWidget
from shiboken6 import isValid

BUTTON_SIZE = 36
ICON_SIZE = 20

# 24-unit line drawings. Each entry: polylines, rectangles, circles.
SHAPES = {
    "DRAW": ([[(4,7),(13,3),(21,11),(17,21),(5,19),(4,7)]],[],[(4,7,1.4),(13,3,1.4),(21,11,1.4),(17,21,1.4),(5,19,1.4)]),
    "BOX": ([],[(4,4,16,16)],[(4,4,1.2),(20,20,1.2)]),
    "OBB": ([[(3,13),(9,4),(21,11),(15,20),(3,13)],[(15,7.5),(18,3)]],[],[(18,3,1.3),(3,13,1.1),(21,11,1.1)]),
    "ELLIPSE": ([[(3,12),(4,8),(8,5),(12,4),(16,5),(20,8),(21,12),(20,16),(16,19),(12,20),(8,19),(4,16),(3,12)]],[],[(12,12,1.2)]),
    "FREEHAND": ([[(5,17),(3,12),(6,6),(12,3),(19,6),(21,12),(17,17),(11,18),(5,17)],
                   [(5,17),(3,21),(8,20)]],[],[]),
    "MOVE": ([[(12,2),(12,22)],[(2,12),(22,12)],[(8,6),(12,2),(16,6)],[(8,18),(12,22),(16,18)],[(6,8),(2,12),(6,16)],[(18,8),(22,12),(18,16)]],[],[]),
    "INSERT": ([[(3,18),(9,7),(21,18)],[(12,3),(12,11)],[(8,7),(16,7)]],[],[(9,7,1.4)]),
    "MIDPOINTS": ([[(4,5),(20,5),(20,19),(4,19),(4,5)]],[],[(4,5,1.1),(20,5,1.1),(20,19,1.1),(4,19,1.1),(12,5,2.2),(20,12,2.2),(12,19,2.2),(4,12,2.2)]),
    "radial-inward": ([[(3,3),(9,9)],[(5,9),(9,9),(9,5)],[(21,3),(15,9)],[(15,5),(15,9),(19,9)],
                       [(3,21),(9,15)],[(5,15),(9,15),(9,19)],[(21,21),(15,15)],[(19,15),(15,15),(15,19)]],[],[]),
    "radial-outward": ([[(9,9),(3,3)],[(3,8),(3,3),(8,3)],[(15,9),(21,3)],[(16,3),(21,3),(21,8)],
                        [(9,15),(3,21)],[(3,16),(3,21),(8,21)],[(15,15),(21,21)],[(16,21),(21,21),(21,16)]],[],[]),
    "radial-both": ([[(3,6),(21,6)],[(7,2),(3,6),(7,10)],[(17,2),(21,6),(17,10)],
                     [(3,18),(9,18)],[(5,14),(9,18),(5,22)],[(21,18),(15,18)],[(19,14),(15,18),(19,22)]],[],[]),
    "RADIAL": ([[(12,12),(12,3)],[(12,12),(21,12)],[(12,12),(12,21)],[(12,12),(3,12)]],[],[(12,12,8),(12,12,1.4)]),
    "DELETE": ([[(3,18),(9,7),(21,18)],[(13,4),(21,4)]],[],[(9,7,1.4)]),
    "BRUSH": ([[(5,16),(15,3),(21,8),(10,19),(5,16)],[(5,16),(3,21),(10,19)]],[],[]),
    "ERASER": ([[(3,15),(13,3),(21,10),(11,21),(3,15)],[(8,9),(16,16)],[(11,21),(22,21)]],[],[]),
    "AI_POS": ([[(12,8),(12,16)],[(8,12),(16,12)]],[],[(12,12,9)]),
    "AI_NEG": ([[(8,12),(16,12)]],[],[(12,12,9)]),
    "AI_BOX": ([[(4,9),(4,4),(9,4)],[(15,4),(20,4),(20,9)],[(20,15),(20,20),(15,20)],[(9,20),(4,20),(4,15)],[(12,7),(13,11),(17,12),(13,13),(12,17),(11,13),(7,12),(11,11),(12,7)]],[],[]),
    "materials": ([[(3,5),(9,5),(12,8),(21,8),(21,20),(3,20),(3,5)]],[],[]),
    "inspector": ([[(14,4),(14,20)],[(16,8),(20,8)],[(16,12),(20,12)]],[(3,4,18,16)],[]),
    "focus": ([[(3,9),(3,3),(9,3)],[(15,3),(21,3),(21,9)],[(21,15),(21,21),(15,21)],[(9,21),(3,21),(3,15)]],[],[]),
    "photo": ([[(3,17),(8,12),(12,16),(17,10),(21,15)]],[(3,4,18,16)],[(8,8,1.5)]),
    "video": ([[(10,8),(16,12),(10,16),(10,8)]],[(3,4,18,16)],[]),
    "crop": ([[(6,2),(6,18),(22,18)],[(2,6),(18,6),(18,22)]],[],[]),
    "tiles": ([[(12,3),(12,21)],[(3,12),(21,12)]],[(3,3,18,18)],[]),
    "import": ([[(12,2),(12,15)],[(7,10),(12,15),(17,10)],[(4,14),(4,21),(20,21),(20,14)]],[],[]),
    "zoom-in": ([[(15,15),(22,22)],[(10,6),(10,14)],[(6,10),(14,10)]],[],[(10,10,7)]),
    "zoom-out": ([[(15,15),(22,22)],[(6,10),(14,10)]],[],[(10,10,7)]),
    "fit": ([[(3,9),(3,3),(9,3)],[(15,3),(21,3),(21,9)],[(21,15),(21,21),(15,21)],[(9,21),(3,21),(3,15)]],[(8,8,8,8)],[]),
    "xy": ([[(4,3),(4,20),(21,20)],[(1,6),(4,3),(7,6)],[(18,17),(21,20),(18,23)]],[],[]),
    "finish": ([[(4,12),(9,18),(20,5)]],[],[]),
    "undo": ([[(9,4),(3,10),(9,16)],[(3,10),(15,10),(20,13),(20,19)]],[],[]),
    "redo": ([[(15,4),(21,10),(15,16)],[(21,10),(9,10),(4,13),(4,19)]],[],[]),
    "save": ([[(4,3),(17,3),(21,7),(21,21),(3,21),(3,3),(4,3)],[(7,3),(7,9),(16,9),(16,3)]],[(7,14,10,7)],[]),
    "ai": ([[(12,2),(14,9),(21,12),(14,14),(12,22),(10,14),(3,12),(10,9),(12,2)]],[],[]),
    "reset": ([[(5,5),(19,19)],[(19,5),(5,19)]],[],[]),
    "menu": ([[(4,6),(20,6)],[(4,12),(20,12)],[(4,18),(20,18)]],[],[]),
    "incoming": ([[(12,2),(12,13)],[(7,8),(12,13),(17,8)],[(3,14),(3,21),(21,21),(21,14)]],[],[]),
    "taxonomy": ([[(12,7),(12,12),(5,12),(5,17)],[(12,12),(19,12),(19,17)]],[(9,3,6,4),(2,17,6,4),(16,17,6,4)],[]),
    "workspace": ([],[(3,4,8,7),(13,4,8,7),(3,13,8,7),(13,13,8,7)],[]),
    "editor": ([[(4,16),(16,4),(20,8),(8,20),(4,20),(4,16)],[(13,7),(17,11)]],[],[]),
    "qc": ([[(7,12),(11,16),(18,8)]],[],[(12,12,9)]),
    "outgoing": ([[(12,15),(12,2)],[(7,7),(12,2),(17,7)],[(3,14),(3,21),(21,21),(21,14)]],[],[]),
    "queue": ([[(8,5),(21,5)],[(8,12),(21,12)],[(8,19),(21,19)]],[],[(3,5,1),(3,12,1),(3,19,1)]),
    "history": ([[(12,6),(12,12),(17,15)]],[],[(12,12,9)]),
    "settings": ([[(4,6),(20,6)],[(4,12),(20,12)],[(4,18),(20,18)]],[],[(8,6,2),(16,12,2),(10,18,2)]),
    "storage": ([[(3,11),(21,11)],[(3,16),(21,16)]],[(3,4,18,16)],[(17,7,1)]),
    "verify": ([[(7,12),(10,15),(17,8)]],[],[(12,12,9)]),
    "download": ([[(12,3),(12,16)],[(7,11),(12,16),(17,11)],[(4,18),(4,21),(20,21),(20,18)]],[],[]),
    "trash": ([[(3,6),(21,6)],[(6,6),(7,21),(17,21),(18,6)],[(9,6),(9,3),(15,3),(15,6)],[(10,9),(10,17)],[(14,9),(14,17)]],[],[]),
    "contour": ([[(3,17),(5,8),(11,4),(18,6),(21,15),(16,20),(8,21),(3,17)]],[],[(5,8,1.2),(18,6,1.2),(16,20,1.2)]),
    "mask-accept": ([[(9,12),(13,16),(21,7)]],[(3,4,15,16)],[]),
    "split": ([[(12,3),(12,21)],[(7,8),(3,12),(7,16)],[(17,8),(21,12),(17,16)]],[],[]),
    "tag": ([[(3,3),(12,3),(21,12),(12,21),(3,12),(3,3)]],[],[(8,8,1.5)]),
    "logout": ([[(10,3),(3,3),(3,21),(10,21)],[(8,12),(22,12)],[(17,7),(22,12),(17,17)]],[],[]),
}

def _pixmap(name, color):
    pixmap=QPixmap(48,48)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter=QPainter(pixmap)
    try:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.scale(2,2)
        painter.setPen(QPen(QColor(color),1.65,Qt.PenStyle.SolidLine,
                            Qt.PenCapStyle.RoundCap,Qt.PenJoinStyle.RoundJoin))
        lines,rects,circles=SHAPES[name]
        for line in lines:
            painter.drawPolyline(QPolygonF([QPointF(x,y) for x,y in line]))
        for x,y,w,h in rects:
            painter.drawRect(QRectF(x,y,w,h))
        for x,y,r in circles:
            painter.drawEllipse(QPointF(x,y),r,r)
    finally:
        painter.end()
    pixmap.setDevicePixelRatio(2)
    return pixmap

def vector_icon(name, theme, *, primary=False):
    fg="#e3e7ec" if theme=="dark" else "#20303b"
    muted="#78838f" if theme=="dark" else "#87939f"
    active="#b8f4df" if theme=="dark" else "#105d47"
    icon=QIcon()
    for mode in (QIcon.Mode.Normal,QIcon.Mode.Active,QIcon.Mode.Selected,QIcon.Mode.Disabled):
        for state in (QIcon.State.Off,QIcon.State.On):
            color=muted if mode==QIcon.Mode.Disabled else ("#ffffff" if primary else (active if state==QIcon.State.On else fg))
            icon.addPixmap(_pixmap(name,color),mode,state)
    return icon

def icon_button(button, name, *, label=None, keep_text=False, primary=False):
    """Preserve widget identity, signal wiring, accessibility and existing tooltip."""
    label=label or button.text()
    button.setAccessibleName(label)
    if not button.toolTip():
        button.setToolTip(label)
    button.setProperty("studioIcon",name)
    button.setProperty("studioIconPrimary",primary)
    button.setProperty("iconOnly",not keep_text)
    button.setIconSize(QSize(ICON_SIZE,ICON_SIZE))
    if not keep_text:
        button.setText("")
        button.setFixedSize(BUTTON_SIZE,BUTTON_SIZE)
    return button

def refresh_icons(root, theme):
    for button in root.findChildren(QAbstractButton):
        name=button.property("studioIcon")
        if name:
            button.setIcon(vector_icon(name,theme,primary=bool(button.property("studioIconPrimary"))))


class DisabledActionFeedback(QObject):
    """Explain an unavailable editor action without enabling or invoking it."""
    def __init__(self, root, reason, status):
        super().__init__(root)
        self.root, self.reason, self.status = root, reason, status
        self._handling = False
        self._pending = None
        self._feedback_timer = QTimer(self)
        self._feedback_timer.setSingleShot(True)
        self._feedback_timer.timeout.connect(self._show_feedback)
        self.watch_controls()

    def watch_controls(self):
        """Watch only this window's buttons and their mouse-delivery ancestors.

        Disabled buttons may deliver the click to their enabled parent.
        Re-register after the editor is embedded or its toolbar is moved.
        Qt owns these local filter connections and removes them on destruction;
        no QApplication-wide callback or Python collection of old widgets.
        """
        root=self.root
        if not isValid(self) or not isValid(root):
            return
        surfaces={root}
        for button in root.findChildren(QAbstractButton):
            if not isValid(button) or button.window() is not root:
                continue
            widget=button
            while widget is not None and widget not in surfaces:
                surfaces.add(widget)
                widget=widget.parentWidget()
        for widget in surfaces:
            if isValid(widget):
                # Installing the same filter again is idempotent in Qt.
                widget.installEventFilter(self)

    def eventFilter(self, watched, event):
        # Do not ask PySide to convert a non-mouse event's enum during native
        # style polish, layout changes or widget teardown.
        if self._handling or not isinstance(event,QMouseEvent) or event.type()!=QEvent.Type.MouseButtonPress:
            return False
        if (not isinstance(watched, QWidget)
                or not isValid(watched)
                or not isValid(self)
                or not isValid(self.root)
                or event.button() != Qt.MouseButton.LeftButton
                or not self.root.isVisible()):
            return False
        self._handling = True
        try:
            if watched.window() is not self.root:
                return False
            if isinstance(watched, QAbstractButton) and watched.isEnabled():
                return False
            pos = event.globalPosition().toPoint()
            button = self.root.childAt(self.root.mapFromGlobal(pos))
            if (not isinstance(button, QAbstractButton) or not isValid(button)
                    or button.isEnabled() or not button.isVisible()):
                return False
            if watched is not button and not watched.isAncestorOf(button):
                return False
            message = self.reason(button)
            if not message:
                return False
            # Preserve synchronous status feedback; defer tooltip creation.
            if not isValid(self.status):
                return False
            self.status.setText(message)
            if not isValid(self) or not isValid(button) or not isValid(self.root):
                return True
            self._pending = (button, pos, message)
            self._feedback_timer.start(0)
            return True
        finally:
            self._handling = False

    def _show_feedback(self):
        pending, self._pending = self._pending, None
        if pending is None or not isValid(self.root) or not isValid(self.status):
            return
        button, pos, message = pending
        if (not self.root.isVisible() or not isValid(button)
                or not button.isVisible() or button.isEnabled()
                or button.window() is not self.root):
            return
        self._handling = True
        try:
            if isValid(button) and isValid(self.root) and self.root.isVisible():
                QToolTip.showText(pos, message, button)
        finally:
            self._handling = False
