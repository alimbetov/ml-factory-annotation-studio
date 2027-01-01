"""Native, offline Mock annotation workspace."""
from __future__ import annotations

import copy
import math
import os
import sys
import time
import uuid
from collections import OrderedDict
from pathlib import Path

import numpy as np
from pycocotools import mask as coco_mask

from PySide6.QtCore import QEvent, QPointF, QRectF, QSize, Qt, Signal, QTimer, QSettings
from PySide6.QtGui import QColor, QImage, QKeySequence, QPainter, QPen, QPolygonF, QShortcut, QTransform, QTextLayout, QTextOption
from PySide6.QtWidgets import (QApplication, QComboBox, QFileDialog, QFrame, QHBoxLayout, QLabel,
                               QListWidget, QListWidgetItem, QLineEdit, QMainWindow, QMessageBox, QPushButton,
                               QScrollArea, QSizePolicy, QStyle, QAbstractSpinBox, QSplitter, QVBoxLayout, QWidget, QProgressBar, QSpinBox, QInputDialog, QTabWidget, QCheckBox, QSlider, QToolButton, QDialog, QDialogButtonBox, QButtonGroup, QMenu)

from backend.studio.geometry import CATEGORIES, coco_stats, validate_objects, mask_from_array
from backend.studio.service import DesktopStudio, Studio
from desktop.jobs import StudioJob
from desktop.keypoint_canvas import KeypointCanvasMixin, KEYPOINT_TOOLS
from desktop.studio_theme import studio_style
from desktop.studio_icons import BUTTON_SIZE, DisabledActionFeedback, icon_button, refresh_icons
from desktop.taxonomy_picker import CategoryPicker, category_label
from desktop.preparation_dialog import PreparationDialog
from desktop.sam_process import SamProcess
from desktop import smart_contour_ui, concept_ui
from backend.studio.segmentation import Prompts
from backend.studio.sam_cpu import MODELS
from backend.studio.segmentation_registry import ENGINES, verify_weights, desktop_engine_ids, int8_reference_enabled
from backend.studio.model_manager import engine_spec, install_weights, remove_weights, is_model_pack, weights_present
import json

COLORS = {"class-1": QColor("#12b886"), "class-2": QColor("#ff9d43")}
DERIVED_OVERLAYS=frozenset(("AABB","OBB","AABB_OBB","SEMANTIC_MAP"))
POLYGON_SKIP_OVERLAYS=DERIVED_OVERLAYS | frozenset(("MASK","DIFF","ALL_MASKS"))
VERSIONED_TOOLS=frozenset(("ELLIPSE","FREEHAND","OBB"))

# Known admission failures: translate only their presentation; no change to
# backend exception identities or policy decisions. Unknown errors stay visible.
_OPERATION_HINTS = {
    "KEYPOINT_SUPPORT_RECTANGLE": (
        "Для точек нужен сохранённый опорный прямоугольник. "
        "В выбранном классе есть несовместимый контур. "
        "Проверьте все объекты этого класса или выберите другой класс."),
    "KEYPOINT_REGION_PROOF_REQUIRED": (
        "Для этой области не подтверждена совместимость с разметкой точек. "
        "Выберите допустимый сохранённый объект; исходный контур не изменён."),
    "CV2D_CURRENT_DRAFT_REQUIRED": (
        "Для этой операции нужна текущая сохранённая черновая ревизия, "
        "а не локально подтверждённая разметка. Выберите допустимый черновик."),
    "KEYPOINT_APPROVAL_REQUIRED": (
        "Для аугментации или публикации необходимо независимое подтверждение "
        "именно этой ревизии Keypoints. Отправьте её на проверку в MOCK."),
    "KEYPOINT_APPROVAL_STALE": (
        "Подтверждение относится к другой ревизии. Отправьте текущую ревизию на проверку."),
    "KEYPOINT_APPROVAL_REVOKED": (
        "Подтверждение ревизии отозвано. Проверьте статус и отправьте допустимую ревизию повторно."),
    "KEYPOINT_OUTSIDE_SUPPORT": (
        "Точка находится вне опорной области. Исправьте положение точки или допустимую область."),
}


def operation_error_text(error):
    return _OPERATION_HINTS.get(str(error), str(error))


RADIAL_DIRECTIONS = (
    ("INWARD", "К центру (сжать)", "radial-inward"),
    ("OUTWARD", "От центра (расширить)", "radial-outward"),
    ("BOTH", "В обе стороны", "radial-both"),
)


class RadialDirectionDialog(QDialog):
    """Icon-only exclusive selector; preserve explicit confirmation and Cancel."""
    def __init__(self, parent, theme):
        super().__init__(parent)
        self.setObjectName("radial_direction_dialog")
        self.setWindowTitle("Контрастный контур")
        self.setStyleSheet(studio_style(theme))
        layout=QVBoxLayout(self)
        layout.addWidget(QLabel("Направление поиска:"))
        row=QHBoxLayout()
        row.setSpacing(4)
        self.group=QButtonGroup(self)
        self.group.setExclusive(True)
        self.direction_buttons={}
        for index,(direction,label,shape) in enumerate(RADIAL_DIRECTIONS):
            button=QToolButton(self)
            button.setObjectName("radial_direction_"+direction.lower())
            button.setCheckable(True)
            button.setToolTip(label)
            icon_button(button,shape,label=label)
            button.setIconSize(QSize(24,24))
            button.setFixedSize(36,36)
            button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            self.group.addButton(button,index)
            self.direction_buttons[direction]=button
            row.addWidget(button)
        row.addStretch()
        layout.addLayout(row)
        self.direction_buttons["INWARD"].setChecked(True)
        self.buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)
        refresh_icons(self,theme)

    def selection(self):
        direction,label,_=RADIAL_DIRECTIONS[self.group.checkedId()]
        return direction,label


class AnnotationObjectList(QListWidget):
    """Resolve a double-click against the actual clicked row, not the previous press."""
    def mouseDoubleClickEvent(self, event):
        item = self.itemAt(event.position().toPoint())
        if event.button() == Qt.MouseButton.LeftButton and item is not None:
            self.setCurrentItem(item)
            self.itemDoubleClicked.emit(item)
            event.accept()
            return
        super().mouseDoubleClickEvent(event)


class PolygonRenderCache:
    """Disposable native/screen polygon pairs, keyed by exact coordinate values.

    Canonical geometry is never shared as mutable cache state. No painter
    transform/style is changed. Accounting is a conservative logical estimate,
    not the native allocator or an independent RSS allowance.
    """
    MAX_BYTES = 2 * 1024 * 1024
    MAX_ENTRIES = 256

    def __init__(self):
        self._entries = OrderedDict()
        self.size_bytes = 0

    def clear(self):
        self._entries.clear()
        self.size_bytes = 0

    def invalidate(self, object_id):
        entry = self._entries.pop(object_id, None)
        if entry is not None:
            self.size_bytes -= entry[4]

    def trim(self, budget):
        while self._entries and (self.size_bytes > budget or
                                 len(self._entries) > self.MAX_ENTRIES):
            self.invalidate(next(iter(self._entries)))

    def mapped(self, object_id, points, transform, budget):
        """Return None for the original exact drawing fallback.

        Includes owned coordinate snapshot, native and mapped polygon storage,
        and conservative per-entry overhead. Pixel and RSS gates remain separate.
        """
        if self.size_bytes > max(0,budget):
            self.trim(max(0,budget))
        if budget <= 0:
            return None
        entry = self._entries.get(object_id)
        # Exact nested-list equality also handles state copies and in-place
        # mutations, including a vertex not sampled by a partial fingerprint.
        if entry is not None and entry[0] == points:
            self._entries.move_to_end(object_id)
            if entry[2] != transform:
                entry = (entry[0], entry[1], transform,
                         QTransform(transform[2], 0., 0., transform[3],
                                    transform[0], transform[1]).map(entry[1]), entry[4])
                self._entries[object_id] = entry
            return entry[3]
        self.invalidate(object_id)
        estimated = 512 + 4 * len(object_id) + 192 * len(points)
        if estimated > budget:
            return None
        self.trim(budget - estimated)
        while len(self._entries) >= self.MAX_ENTRIES:
            self.invalidate(next(iter(self._entries)))
        snapshot = [list(point) for point in points]
        native = QPolygonF([QPointF(point[0], point[1]) for point in snapshot])
        mapped = QTransform(transform[2], 0., 0., transform[3],
                            transform[0], transform[1]).map(native)
        self._entries[object_id] = snapshot, native, transform, mapped, estimated
        self.size_bytes += estimated
        return mapped


class Canvas(KeypointCanvasMixin, QWidget):
    # TZ.05: serialized history only; process heap/RSS is a separate gate.
    HISTORY_BYTE_LIMIT = 256 * 1024 * 1024
    OVERLAY_BYTE_LIMIT = 512 * 1024 * 1024
    # Optional display-only acceleration, not an additional resource allowance.
    # At higher DPR/viewport sizes use the original uncached painting path.
    PAINT_CACHE_BYTES = 32 * 1024 * 1024
    changed = Signal()
    keypointSelected = Signal(str,str)
    keypointResetRequested = Signal()
    pendingChanged = Signal()
    promptChanged = Signal()
    editBlocked = Signal(str)
    polygonFinished = Signal()
    objectSelected = Signal(int)
    ellipseRequested = Signal(object)
    freehandRequested = Signal(object)

    def __init__(self):
        super().__init__()
        self.setObjectName("canvas")
        self.setMinimumSize(440, 320)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.image = QImage()
        self._paint_cache = {}
        self._polygon_render_cache = PolygonRenderCache()
        self._derived_view = None
        self.professional_box=os.environ.get("MLF_DEV_RECTANGLE","1")=="1"
        self.ellipse_enabled=os.environ.get("MLF_DEV_ELLIPSE","1")=="1"
        self.freehand_enabled=os.environ.get("MLF_DEV_FREEHAND","1")=="1"
        self.obb_enabled=os.environ.get("MLF_DEV_OBB","1")=="1"
        self._lasso_timer=QTimer(self)
        self._lasso_timer.setSingleShot(True)
        self._lasso_timer.timeout.connect(self._lasso_expired)
        self._box_gesture=None
        self._box_preview=None
        self.objects: list[dict] = []
        self.pending: list[list[float]] = []
        self._pending_redo: list[list[float]] = []
        self.edit_block_reason = ""
        self.category = "class-1"
        self.categories=dict(CATEGORIES)
        self.colors=dict(COLORS)
        self.zoom = 1.0
        self.pan = QPointF()
        self.overlay_strength=100
        self.overlays_visible=True
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self._space_down=False
        self._pan_button=None
        self._pan_start = None
        self.overlay_mode = "POLYGON"
        self.tool_mode = "DRAW"
        # None preserves explicit toolbar tools; False/True are list selection/edit.
        self.list_polygon_edit = None
        self.selected_object_id = None
        self.hidden_objects = set()
        self.locked_objects = set()
        self.edge_hint = None
        self.translation = None
        self.translation_preview = None
        self.preview_error = ""
        self.magnifier = 0
        self.cursor_point = None
        self.brush_radius = 8
        self.stroke = []
        self.ai_points=[]
        self.ai_box=None
        self.ai_corner=None
        self.ai_preview=QImage()
        self.show_coordinates=False
        self.vertex_index = -1
        self._vertex_drag = None
        self._magnetic_drag_context=None
        self._magnetic_drag_edge=None
        self._drag_preview = None
        self.contour_preview = None
        self.editFailed = None
        self.selected_index = -1
        self.mask_preview = QImage()
        self.sara_new_area = QImage()
        self.sara_area_visible = False
        self._undo = []
        self._redo = []
        self._reset_keypoints()
        self.mask_operation=None
        self.geometry_intent={}
        self.saved_geometry_intent={}
        self.saved_intent_present=False
        self.intent_enabled=False
        self.local_shapes=False
        self._local_handles={}
        self.shape_reason="Выберите доступный черновик (versioned Geometry Intent)."
        self.iste_guard=None
        self.iste_pending_ai=None
        self.iste_chain_required=False
        self.iste_seed_request=None
        self.setMouseTracking(True)
        self.setToolTip("Щёлкайте мышью по изображению, затем нажмите «Завершить полигон».")

    def set_asset(self, data: bytes, objects: list[dict]):
        image = QImage.fromData(data, "PNG")
        if image.isNull():
            raise ValueError("Не удалось показать изображение")
        self._install_asset_image(image,copy.deepcopy(objects))

    def _install_asset_image(self,image,objects):
        self._lasso_timer.stop()
        self._box_gesture=self._box_preview=None
        self._derived_view=None
        self._paint_cache.clear()
        self._polygon_render_cache.clear()
        self.image = image
        self.sara_new_area=QImage()
        self.sara_area_visible=False
        self.objects = objects
        self._space_down=False
        self._pan_start=self._pan_button=None
        self.unsetCursor()
        self.contour_preview = None
        self.pending = []
        self._pending_redo.clear()
        self.stroke = []
        self.clear_ai()
        self._undo.clear()
        self._redo.clear()
        self._reset_keypoints()
        self.mask_operation=None
        self.geometry_intent={}
        self.saved_geometry_intent={}
        self.saved_intent_present=False
        self.intent_enabled=False
        self.local_shapes=False
        self._local_handles={}
        self.shape_reason="Выберите доступный черновик (versioned Geometry Intent)."
        self.iste_guard=None
        self.iste_pending_ai=None
        self.iste_chain_required=False
        self.iste_seed_request=None
        self.list_polygon_edit = None
        self.hidden_objects.clear()
        self.locked_objects.clear()
        self.edge_hint = self.translation = self.translation_preview = None
        self.preview_error = ""
        self.cursor_point = None
        self.selected_index = -1
        self.selected_object_id = None
        self.vertex_index = -1
        self._vertex_drag = self._drag_preview = None
        self._magnetic_drag_context=self._magnetic_drag_edge=None
        self.mask_preview = QImage()
        self.reset_view()
        self.pendingChanged.emit()

    def geometry_gesture_active(self):
        return (self._vertex_drag is not None or self.translation is not None
                or self._box_gesture is not None or self._keypoint_gesture is not None)

    def pointer_capture_active(self):
        """Existing one-button vertex, translation or raster stroke capture."""
        return bool(self.stroke or self.geometry_gesture_active())

    def has_unfinished_geometry(self):
        """Existing pending contour or active pointer capture.

        AI prompts, pan, dirty saved-state comparison and background jobs
        are separate concerns. Pending-vertex undo remains legal.
        """
        return bool(self.pending or self.pointer_capture_active())

    def cancel_geometry_gesture(self):
        active = self.pointer_capture_active()
        self._lasso_timer.stop()
        self._box_gesture=self._box_preview=None
        self._keypoint_gesture=self._keypoint_preview=None
        self.stroke = []
        self._vertex_drag = self._drag_preview = None
        self._magnetic_drag_context=self._magnetic_drag_edge=None
        self.translation = self.translation_preview = self.edge_hint = None
        self.preview_error = ""
        if active:
            self.pendingChanged.emit()
        self.update()

    def resizeEvent(self, event):
        if self.pointer_capture_active():
            self.cancel_geometry_gesture()
        super().resizeEvent(event)

    def reset_view(self):
        if self.pointer_capture_active():
            self.editBlocked.emit("Завершите или отмените перемещение объекта (Esc), затем измените масштаб.")
            return
        self.zoom = 1.0
        self.pan = QPointF()
        self.update()

    def _overlay_preflight(self,mode,w,h,objects,*,replace="mask_preview"):
        """Bound explicit raster/display buffers before decoding.

        This does not measure native COCO/Qt allocator scratch or total RSS.
        Existing pixel/work limits remain authoritative.
        """
        # Display caches are disposable; release them before full-size
        # allocation so the existing overlay preflight is not understated.
        self._paint_cache.clear()
        self._polygon_render_cache.clear()
        if w<=0 or h<=0 or w*h>60_000_000:
            raise ValueError("Overlay: недопустимый размер изображения")
        pixels=w*h
        # Indexed8 QImage copy may pad each row to a four-byte boundary.
        indexed=((w+3)//4)*4*h
        encoded=max((len(obj.get("maskRle",{}).get("counts",""))
                     for obj in objects),default=0)
        if mode=="ALL_MASKS":
            # Composite plus previous/current layer, decode and contiguous
            # copies; one object processed at a time.
            planned=4*pixels+4*pixels+2*indexed+2*encoded
        elif mode=="DIFF":
            # Two source rasters, boolean expression intermediates and
            # contiguous output, including the final display copy.
            planned=8*pixels+indexed+encoded
        else:
            planned=3*pixels+indexed+encoded
        # Existing display images share one budget. Include a replaced
        # buffer if it is still alive while the next one is allocated.
        retained=sum(getattr(self,name).sizeInBytes() for name in
                     ("mask_preview","ai_preview","sara_new_area"))+self._derived_buffer_bytes()
        if planned+retained>self.OVERLAY_BYTE_LIMIT:
            if replace=="mask_preview":
                self.overlay_mode="POLYGON"
            self.update()
            raise ValueError("Overlay: превышен бюджет 512 MiB")

    def set_overlay(self, mode, selected_index):
        if mode not in {"POLYGON", "MASK", "COMBINED", "DIFF", "ALL_MASKS"}|DERIVED_OVERLAYS:
            raise ValueError("Неизвестный режим отображения")
        previous_mode = self.overlay_mode
        self.overlay_mode = mode
        identifier = self.objects[selected_index]["id"] if 0 <= selected_index < len(self.objects) else None
        if previous_mode != mode or self.selected_object_id != identifier:
            self.iste_seed_request=None
            self._derived_view=None
        if self.pointer_capture_active() and (previous_mode != mode or self.selected_object_id != identifier):
            self.cancel_geometry_gesture()
        if self.selected_index != selected_index or self.selected_object_id != identifier:
            if self.list_polygon_edit is not None:
                self.list_polygon_edit = False
            self.vertex_index = -1
            self._vertex_drag = self._drag_preview = None
            self._magnetic_drag_context=self._magnetic_drag_edge=None
            self.edge_hint = self.translation = self.translation_preview = None
            self.preview_error = ""
        self.selected_index = selected_index
        self.selected_object_id = identifier
        if mode in {"MASK", "DIFF", "ALL_MASKS"} and self.list_polygon_edit is True:
            self.list_polygon_edit = False
            self.vertex_index = -1
            self.edge_hint = self.translation = self.translation_preview = None
            self._vertex_drag = self._drag_preview = None
            self._magnetic_drag_context=self._magnetic_drag_edge=None
            self.preview_error = ""
        self.mask_preview = QImage()
        if mode in DERIVED_OVERLAYS:
            self.update()
            return
        if mode == "ALL_MASKS" and not self.image.isNull() and self.objects:
            w,h = self.image.width(),self.image.height()
            # Bound work before allocating the full-resolution composite.
            if w*h > 12_000_000 or w*h*len(self.objects) > 120_000_000:
                self.overlay_mode = "POLYGON"
                self.update()
                raise ValueError("Слишком большой набор для общего overlay; используйте выбранную маску")
            self._overlay_preflight(mode,w,h,
                [obj for obj in self.objects if obj["id"] not in self.hidden_objects])
            composite = QImage(w,h,QImage.Format.Format_ARGB32_Premultiplied)
            if composite.isNull():
                raise ValueError("Недостаточно памяти для общего overlay")
            composite.fill(Qt.GlobalColor.transparent)
            painter = QPainter(composite)
            try:
                for obj in self.objects:
                    if obj["id"] in self.hidden_objects:
                        continue
                    pixels = np.ascontiguousarray(coco_mask.decode(coco_stats(obj,w,h)["rle"]),dtype=np.uint8)
                    layer = QImage(pixels.data,w,h,pixels.strides[0],QImage.Format.Format_Indexed8).copy()
                    color = QColor(self.colors[obj["categoryId"]])
                    color.setAlpha(120)
                    layer.setColorTable([QColor(0,0,0,0).rgba(),color.rgba()])
                    painter.drawImage(0,0,layer)
            finally:
                painter.end()
            self.mask_preview = composite
            self.update()
            return
        if 0 <= selected_index < len(self.objects) and (
                mode != "POLYGON" or self.objects[selected_index].get("geometryType") == "MASK"):
            obj = self.objects[selected_index]
            if obj["id"] in self.hidden_objects:
                self.update()
                return
            if mode == "DIFF" and obj.get("geometryType") == "MASK":
                self.update()
                return
            self._overlay_preflight(mode,self.image.width(),self.image.height(),[obj])
            mask = coco_mask.decode(coco_stats(obj, self.image.width(), self.image.height())["rle"])
            # One selected instance only. Indexed8 limits preview storage to one byte per pixel.
            pixels = np.ascontiguousarray(mask, dtype=np.uint8)
            h, w = pixels.shape
            color = QColor(self.colors[obj["categoryId"]])
            color.setAlpha(120)
            palette = [QColor(0, 0, 0, 0).rgba(), color.rgba()]
            if mode == "DIFF":
                contour = {k: v for k, v in obj.items() if k != "maskRle"}
                polygon = coco_mask.decode(coco_stats(contour, w, h)["rle"])
                pixels = np.ascontiguousarray(2 * (pixels & (1 - polygon)) + (polygon & (1 - pixels)), dtype=np.uint8)
                palette = [QColor(0, 0, 0, 0).rgba(), QColor(255, 90, 60, 230).rgba(), QColor(40, 210, 255, 230).rgba()]
            preview = QImage(pixels.data, w, h, pixels.strides[0], QImage.Format.Format_Indexed8).copy()
            preview.setColorTable(palette)
            self.mask_preview = preview
        self.update()

    def clear_ai(self):
        self.ai_points=[];self.ai_box=None;self.ai_corner=None;self.ai_preview=QImage()
        self.update()

    def show_proposal(self,proposal):
        w,h=self.image.width(),self.image.height()
        if (w,h)!=(proposal.image.width,proposal.image.height):
            raise ValueError("Wrong AI preview dimensions")
        obj=proposal.object()
        self._overlay_preflight("MASK",w,h,[obj],replace="ai_preview")
        pixels=np.ascontiguousarray(coco_mask.decode(coco_stats(obj,w,h)["rle"]),dtype=np.uint8)
        preview=QImage(pixels.data,w,h,pixels.strides[0],QImage.Format.Format_Indexed8).copy()
        preview.setColorTable([QColor(0,0,0,0).rgba(),QColor(80,160,255,145).rgba()])
        if preview.isNull():
            raise ValueError("Недостаточно памяти для AI overlay")
        self.ai_preview=preview
        self.update()

    @property
    def shape_tools_enabled(self):
        return self.intent_enabled or (self.local_shapes and not self.saved_intent_present
                                       and not self.iste_chain_required and self.iste_guard is None)

    def _handle_claims(self):
        return self.geometry_intent if self.intent_enabled else self._local_handles

    def set_tool(self, mode):
        self.iste_seed_request=None
        if self.keypoint_context is not None and mode not in KEYPOINT_TOOLS:
            raise ValueError("KEYPOINT_GEOMETRY_FENCED")
        if mode in KEYPOINT_TOOLS and self.keypoint_context is None:
            raise ValueError("KEYPOINT_CANVAS_CONTEXT")
        if mode not in (KEYPOINT_TOOLS | {"DRAW", "MOVE", "INSERT", "DELETE", "BOX", "BRUSH", "ERASER", "AI_POS", "AI_NEG", "AI_BOX"}
                        | ({"ELLIPSE"} if self.ellipse_enabled else set())
                        | ({"FREEHAND"} if self.freehand_enabled else set())
                        | ({"OBB"} if self.obb_enabled else set())):
            raise ValueError("Неизвестный инструмент")
        if mode in VERSIONED_TOOLS and not self.shape_tools_enabled:
            raise ValueError(self.shape_reason)
        if self.has_unfinished_geometry():
            raise ValueError("Завершите или отмените текущую разметку")
        if self.tool_mode != mode:
            self._pending_redo.clear()
        self.tool_mode = mode
        self.list_polygon_edit = None
        self.edge_hint = self.translation = self.translation_preview = None
        self.preview_error = ""
        self.vertex_index = -1
        self._vertex_drag = self._drag_preview = None
        self._magnetic_drag_context=self._magnetic_drag_edge=None
        self.pendingChanged.emit()
        self.update()

    def object_protected(self, index):
        return (0 <= index < len(self.objects)
                and self.objects[index]["id"] in (self.hidden_objects | self.locked_objects))

    def mask_output_awaits_save(self, index):
        """Operation outputs must match the replay evidence until saved or undone."""
        return (self.mask_operation is not None and 0 <= index < len(self.objects)
                and any(o["id"] == self.objects[index]["id"] for o in self.mask_operation["outputs"]))

    def editable_object(self):
        if not 0 <= self.selected_index < len(self.objects):
            raise ValueError("Выберите объект")
        obj = self.objects[self.selected_index]
        if (self.edit_block_reason or self.object_protected(self.selected_index) or self.has_unfinished_geometry()
                or self.mask_output_awaits_save(self.selected_index)):
            raise ValueError("Объект недоступен для редактирования")
        if "maskRle" in obj or obj.get("geometryType") == "MASK":
            raise ValueError("Точная RLE-маска защищена от редактирования вершин")
        return obj

    def edit_vertices(self, points, *, iste_tool="POLYGON_EDIT"):
        obj = self.editable_object()
        updated = dict(obj, points=points)
        checked = validate_objects([updated], self.image.width(), self.image.height(),self.categories)[0]
        if checked == obj:
            return
        objects=list(self.objects)
        objects[self.selected_index]=checked
        if not self._commit_draft(objects,iste_tool=iste_tool):
            return
        self.edge_hint = None
        self.vertex_index = -1
        self.changed.emit()
        self.update()

    def move_vertex(self, index, point):
        source = self.editable_object()["points"]
        if not 0 <= index < len(source):
            raise ValueError("Некорректная вершина")
        # edit_vertices validates into independent normalized coordinate lists.
        points = source.copy()
        points[index] = point
        self.edit_vertices(points)

    def insert_vertex(self, after, point):
        source = self.editable_object()["points"]
        if not 0 <= after < len(source):
            raise ValueError("Некорректное ребро")
        # edit_vertices validates into independent normalized coordinate lists.
        points = source.copy()
        points.insert(after + 1, point)
        self.edit_vertices(points)

    def can_insert_midpoints(self, all_edges=False):
        if (self.edit_block_reason or self.has_unfinished_geometry()
                or not 0 <= self.selected_index < len(self.objects)):
            return False
        obj = self.objects[self.selected_index]
        if (self.object_protected(self.selected_index) or self.mask_output_awaits_save(self.selected_index)
                or "maskRle" in obj or obj.get("geometryType") == "MASK"):
            return False
        count = len(obj.get("points", []))
        return 3 <= count and (2*count if all_edges else count+1) <= 5000

    @staticmethod
    def edge_midpoint(a, b):
        return [(a[0]+b[0])/2, (a[1]+b[1])/2]

    def insert_edge_midpoint(self, after):
        if not self.can_insert_midpoints():
            raise ValueError("Вставка вершины недоступна для выбранного объекта")
        points = self.editable_object()["points"]
        self.insert_vertex(after, self.edge_midpoint(points[after], points[(after+1)%len(points)]))

    def insert_all_midpoints(self):
        if not self.can_insert_midpoints(all_edges=True):
            raise ValueError("Выберите завершённый полигон без RLE, не более 2500 вершин")
        original = self.editable_object()["points"]
        points = []
        for i, p in enumerate(original):
            points.extend((list(p), self.edge_midpoint(p, original[(i+1)%len(original)])))
        # One validated geometry edit and one history entry, including the closing edge.
        self.edit_vertices(points)

    def delete_vertex(self, index):
        source = self.editable_object()["points"]
        if not 0 <= index < len(source):
            raise ValueError("Некорректная вершина")
        # edit_vertices validates into independent normalized coordinate lists.
        points = source.copy()
        points.pop(index)
        self.edit_vertices(points)

    def nearest_vertex(self, point):
        vertices = [self.map_point(p) for p in self.editable_object()["points"]]
        distances = [(v.x() - point.x()) ** 2 + (v.y() - point.y()) ** 2 for v in vertices]
        index = min(range(len(distances)), key=distances.__getitem__)
        if distances[index] > 12 ** 2:
            raise ValueError("Выберите вершину на контуре")
        return index

    def nearest_edge(self, point):
        vertices = [self.map_point(p) for p in self.editable_object()["points"]]
        distances = []
        for index, a in enumerate(vertices):
            b = vertices[(index + 1) % len(vertices)]
            dx, dy = b.x() - a.x(), b.y() - a.y()
            t = max(0.0, min(1.0, ((point.x() - a.x()) * dx + (point.y() - a.y()) * dy) / (dx*dx + dy*dy)))
            distances.append((point.x()-a.x()-t*dx)**2 + (point.y()-a.y()-t*dy)**2)
        index = min(range(len(distances)), key=distances.__getitem__)
        if distances[index] > 12 ** 2:
            raise ValueError("Выберите точку рядом с ребром")
        return index

    def edge_projection(self, point):
        """Screen-space hit radius; projected canonical point stays on the original edge."""
        if not self.can_insert_midpoints():
            return None
        points = self.editable_object()["points"]
        if self.image.isNull():return None
        rect=self.image_rect()
        left,top,w,h=rect.left(),rect.top(),rect.width(),rect.height()
        iw,ih=self.image.width(),self.image.height()
        px,py=point.x(),point.y()
        # Map each vertex once; avoid constructing QRectF/QPointF per edge.
        mapped=[(left+x*w/iw,top+y*h/ih) for x,y in points]
        best = None
        for i, a in enumerate(points):
            j=(i+1)%len(points)
            b=points[j]
            ux,uy=mapped[i];vx,vy=mapped[j]
            dx,dy=vx-ux,vy-uy
            length = dx*dx+dy*dy
            if not length:
                continue
            t=((px-ux)*dx+(py-uy)*dy)/length
            if not 0 < t < 1 or min(t, 1-t)*math.sqrt(length) < 12:
                continue
            distance=(px-ux-t*dx)**2+(py-uy-t*dy)**2
            if distance <= 8**2 and (best is None or distance < best[0]):
                best = (distance, i, [a[0]+t*(b[0]-a[0]), a[1]+t*(b[1]-a[1])])
        return None if best is None else best[1:]

    def translated_points(self, origin, target, points):
        dx, dy = target[0]-origin[0], target[1]-origin[1]
        dx = max(-min(p[0] for p in points), min(dx, self.image.width()-max(p[0] for p in points)))
        dy = max(-min(p[1] for p in points), min(dy, self.image.height()-max(p[1] for p in points)))
        return [[x+dx, y+dy] for x,y in points]

    def focus_object(self):
        if self.pointer_capture_active() or not 0 <= self.selected_index < len(self.objects) or self.image.isNull():
            return
        x,y,w,h = coco_stats(self.objects[self.selected_index], self.image.width(), self.image.height())["bbox"]
        self.reset_view()
        rect = self.image_rect()
        scale = rect.width()/self.image.width()
        self.zoom = max(1., min(16., min((self.width()-50)/max(w*scale,1),
                                         (self.height()-50)/max(h*scale,1))))
        self.pan += QPointF(self.width()/2, self.height()/2)-self.map_point((x+w/2,y+h/2))
        self.update()

    def preview_geometry(self, points):
        from shapely.geometry import Polygon
        if len({tuple(p) for p in points}) != len(points):
            return "Повторяющиеся вершины"
        polygon = Polygon(points)
        return "" if polygon.is_valid and polygon.area > 0 else "Самопересечение или нулевая площадь"

    def paint_mask(self, point, erase=False):
        self.paint_stroke([point], erase)

    def paint_stroke(self, points, erase=False):
        """Interpolate a connected brush path and commit exactly one history entry."""
        if not points:
            return
        if len(points)>10000:
            raise ValueError("Максимум 10 000 точек мазка")
        w, h = self.image.width(), self.image.height()
        if not w or not h:
            raise ValueError("Откройте изображение")
        if w*h>60_000_000:
            raise ValueError("Размер изображения превышает допустимый предел маски")
        large_iste=self.iste_guard is not None and w*h>2_000_000
        selected = 0 <= self.selected_index < len(self.objects)
        if erase and not selected:
            raise ValueError("Выберите маску")
        if self.edit_block_reason or self.has_unfinished_geometry() or (selected and self.object_protected(self.selected_index)):
            raise ValueError("Объект недоступен для редактирования")
        if selected:
            if self.mask_output_awaits_save(self.selected_index):
                raise ValueError("Сохраните результат операции с маской или отмените его (Undo).")
            obj = self.objects[self.selected_index]
            if not large_iste:mask = coco_mask.decode(coco_stats(obj, w, h)["rle"]).copy()
        else:
            if self.category not in self.categories:
                raise ValueError("Выберите доступный класс объекта")
            if len(self.objects) >= 200:
                raise ValueError("Максимум 200 объектов на изображении")
            obj = {"id": str(uuid.uuid4()), "categoryId": self.category}
            if not large_iste:mask = np.zeros((h, w), dtype=np.uint8)
        r = self.brush_radius
        if large_iste:
            from backend.studio.iste_spatial import sparse_capsule_stroke
            from backend.studio.iste_geometry import Mask,Budget,encode,combine,area
            budget=Budget(50_000_000,50_000_000)
            trace=[(max(0,min(w-1,int(x))),max(0,min(h-1,int(y)))) for x,y in points]
            footprint=sparse_capsule_stroke(h,w,trace,r,budget)
            prior=Mask(h,w,coco_stats(obj,w,h,decode_mask=False)["rle"]["counts"].decode("ascii")) if selected else encode(h,w,[],budget)
            result=combine(prior,footprint,"difference" if erase else "union",budget)
            if result==prior:return
            if not area(result,budget):raise ValueError("ISTE_EMPTY_TARGET")
            updated={"id":obj["id"],"categoryId":obj["categoryId"],"geometryType":"MASK",
                     "maskRle":{"size":[h,w],"counts":result.counts}}
            objects=list(self.objects)
            if selected:objects[self.selected_index]=updated
            else:objects.append(updated)
            if self._commit_draft(objects,iste_tool="ERASER" if erase else "BRUSH"):
                self.changed.emit();self.update()
            return
        changed = False
        target = 0 if erase else 1
        def disk(point):
            nonlocal changed
            x,y = max(0,min(w-1,int(point[0]))),max(0,min(h-1,int(point[1])))
            x0,x1,y0,y1 = max(0,x-r),min(w,x+r+1),max(0,y-r),min(h,y+r+1)
            yy,xx = np.ogrid[y0:y1,x0:x1]
            region=mask[y0:y1,x0:x1]
            footprint=(xx-x)**2+(yy-y)**2 <= r*r
            # One stroke writes only a single binary value. If no footprint
            # pixel changes, preserve the original geometry representation,
            # evidence, dirty state and both history stacks.
            if not changed and np.any(region[footprint]!=target):
                changed=True
            region[footprint]=target
        if self.iste_guard is not None:
            from backend.studio.iste_spatial import capsule_stroke
            from backend.studio.iste_geometry import Budget
            trace=[(max(0,min(w-1,int(x))),max(0,min(h-1,int(y)))) for x,y in points]
            footprint=capsule_stroke(h,w,trace,r,Budget(50_000_000,50_000_000)).astype(bool)
            changed=bool(np.any(mask[footprint]!=target))
            mask[footprint]=target
        else:
            disk(points[0])
            for a,b in zip(points,points[1:]):
                steps=max(1,math.ceil(math.hypot(b[0]-a[0],b[1]-a[1])/max(1,r/2)))
                for i in range(1,steps+1):
                    t=i/steps
                    disk((a[0]+t*(b[0]-a[0]),a[1]+t*(b[1]-a[1])))
        if not changed:
            return
        updated = {"id": obj["id"], "categoryId": obj["categoryId"], "geometryType": "MASK",
                   "maskRle": mask_from_array(mask,w,h)}
        if selected and updated == obj:
            return
        objects=list(self.objects)
        if selected:
            objects[self.selected_index]=updated
        else:
            objects.append(updated)
        # Only the actual creation gesture supplies a new origin claim.
        # Editing existing geometry invalidates previous claims.
        intent={updated["id"]:{"intent":"REGION_CONTOUR","sourceTool":"BRUSH"}} if self.intent_enabled and not selected else None
        self._commit_draft(objects,intent_updates=intent,iste_tool="ERASER" if erase else "BRUSH")
        self.changed.emit()
        self.update()

    def _history_size(self, state, *, normalized_landmark_size=None):
        """Exact compact UTF-8 JSON size, bounded per geometry object."""
        encoder=json.JSONEncoder(ensure_ascii=False,separators=(",",":"),allow_nan=False)
        size=0
        def add(n):
            nonlocal size
            size+=n
            if size>self.HISTORY_BYTE_LIMIT:
                raise ValueError("История геометрии: превышен бюджет 256 MiB")
        def stream(value):
            for part in encoder.iterencode(value):
                add(len(part.encode("utf-8")))
        if type(state) not in (tuple,list) or not state or type(state[0]) is not list:
            stream(state)
            return size
        # Outer state and inner object array delimiters and separators.
        add(4+len(state)-1+max(0,len(state[0])-1))
        for obj in state[0]:
            # Fast native encoder for bounded canonical object fields.
            # Unusual or oversized evidence keeps the original streaming path.
            if (type(obj) is dict and set(obj)<={"id","categoryId","geometryType","points","maskRle"}
                    and all(type(obj.get(k,"")) is str and len(obj.get(k,""))<=4096
                            for k in ("id","categoryId","geometryType"))
                    and type(obj.get("points",[])) is list and len(obj.get("points",[]))<=5000
                    and type(obj.get("maskRle",{})) is dict
                    and set(obj.get("maskRle",{}))<={"size","counts"}
                    and type(obj.get("maskRle",{}).get("counts","")) is str
                    and len(obj.get("maskRle",{}).get("counts",""))<=2*1024**2):
                add(len(encoder.encode(obj).encode("utf-8")))
            else:
                stream(obj)
        for index,item in enumerate(state[1:],1):
            # Landmarks at index 5 are normalized, bounded to 1 MiB by
            # the shared value contract; use the same exact compact encoder.
            if index==5 and self.keypoint_context is not None:
                add(normalized_landmark_size if normalized_landmark_size is not None
                    else len(encoder.encode(item).encode("utf-8")))
            else:stream(item)
        return size

    def _history_state(self):
        return self.objects,self.mask_operation,self.geometry_intent

    def _history_payload(self):
        state=self._history_state()
        if self.landmarks is not None:
            payload=(*state,self.iste_pending_ai,self._local_handles,self.landmarks)
            return (*payload,self.observations) if self.observations is not None else payload
        if self._local_handles:return (*state,None,self._local_handles)
        return state if self.iste_pending_ai is None else (*state,self.iste_pending_ai)

    @staticmethod
    def _copy_geometry_state(state):
        """Single-pass numeric vertex copy, preserving deepcopy isolation.

        Partial fast-path copies remain valid memo entries on fallback.
        Only a fully validated points list is registered in the memo.
        """
        memo = {}
        state_items = state[0] if state else ()

        for obj in state_items:
            if type(obj) is not dict:
                continue

            points = obj.get("points")
            if type(points) is not list:
                continue

            pid = id(points)
            if pid in memo:
                continue

            copied = []
            for p in points:
                if type(p) is not list or len(p) != 2:
                    break
                x, y = p
                if type(x) is not int and type(x) is not float:
                    break
                if type(y) is not int and type(y) is not float:
                    break

                pt_id = id(p)
                cp = memo.get(pt_id)
                if cp is None:
                    cp = [x, y]
                    memo[pt_id] = cp
                copied.append(cp)
            else:
                memo[pid] = copied

        return copy.deepcopy(state, memo)

    def _history_snapshot(self,size,*,landmark_raw=None):
        """Snapshot a state without retaining a mutable dense point graph."""
        state=(*self._copy_geometry_state(self._history_state()),size)
        if self.landmarks is not None:
            from backend.studio.training_class_mapping import canonical
            raw=canonical(self.landmarks) if landmark_raw is None else landmark_raw
            snapshot=(*state,copy.deepcopy(self.iste_pending_ai),copy.deepcopy(self._local_handles),raw)
            return (*snapshot,copy.deepcopy(self.observations)) if self.observations is not None else snapshot
        if self._local_handles:return (*state,None,copy.deepcopy(self._local_handles))
        return state if self.iste_pending_ai is None else (*state,copy.deepcopy(self.iste_pending_ai))

    def _decode_history_landmarks(self,raw,objects=None):
        from backend.studio.cv2d_keypoints import read_content
        from backend.studio.training_class_mapping import digest
        if type(raw) is not bytes:raise ValueError("KEYPOINT_HISTORY_CONTEXT")
        return read_content(raw,digest(raw),**self.keypoint_context_for(self.objects if objects is None else objects))

    def _history_preflight(self,sizes,live_size):
        # Any reachable Undo/Redo position excludes exactly one live state.
        # Bound the largest possible retained history, not just today's stack.
        all_sizes=[*sizes,live_size]
        if sum(all_sizes)-min(all_sizes)>self.HISTORY_BYTE_LIMIT:
            raise ValueError("История геометрии: превышен бюджет 256 MiB")

    def _history_transfer(self,source,destination):
        # Allocate before touching either stack; failure preserves both.
        try:
            if self.iste_guard is not None:
                self.iste_guard(source[-1][0],None,"HISTORY")
            target_pending=source[-1][4] if len(source[-1])>4 else None
            target_landmarks=source[-1][6] if len(source[-1])>6 else None
            target_observations=source[-1][7] if len(source[-1])>7 else None
            if self.landmarks is not None:
                target_landmarks=self._decode_history_landmarks(target_landmarks,source[-1][0])
                if (source[-1][1:3]!=(self.mask_operation,self.geometry_intent)
                        or not self.history_preserves_locks(source,decoded_landmarks=target_landmarks)):
                    raise ValueError("KEYPOINT_HISTORY_CONTEXT")
                if (self.observations is None)!=(target_observations is None):
                    raise ValueError("KEYPOINT_HISTORY_CONTEXT")
                if target_observations is not None:
                    from backend.studio.typed_attributes import check_observation_transition
                    check_observation_transition(**self.observation_context,before=self.observations,after=target_observations)
            elif target_landmarks is not None:
                raise ValueError("KEYPOINT_HISTORY_CONTEXT")
            if self.iste_chain_required:
                verify_base=getattr(self.iste_guard,"verify_base",None)
                if not callable(verify_base) or source[-1][1] is not None:
                    raise ValueError("ISTE_CHAIN_HISTORY_CONTEXT")
                if target_pending is None:
                    verify_base(source[-1][0],source[-1][2])
                elif not isinstance(target_pending,dict) or target_pending.get("schemaVersion")!="ISTE_OPERATION_CHAIN_CANDIDATE_1":
                    raise ValueError("ISTE_CHAIN_HISTORY_CONTEXT")
            if target_pending is not None:
                from backend.studio.ai_provenance import encoded
                from backend.studio.images import digest
                if self.iste_guard is None or not isinstance(target_pending,dict) or target_pending.get("policySha256")!=self.iste_guard.policy_sha:
                    raise ValueError("ISTE_AI_HISTORY_CONTEXT")
                if target_pending.get("schemaVersion")=="ISTE_OPERATION_CHAIN_CANDIDATE_1":
                    self.iste_guard.verify_chain(target_pending,source[-1][0],source[-1][2])
                elif digest(encoded(source[-1][0]))!=target_pending["afterSha256"]:
                    raise ValueError("ISTE_AI_HISTORY_CONTEXT")
            from backend.studio.training_class_mapping import canonical
            raw=canonical(self.landmarks) if self.landmarks is not None else None
            size=self._history_size(self._history_payload(),normalized_landmark_size=None if raw is None else len(raw))
            sizes=[entry[3] for entry in self._undo+self._redo]
            if sum(sizes)-source[-1][3]+size>self.HISTORY_BYTE_LIMIT:
                raise ValueError("История геометрии: превышен бюджет 256 MiB")
            snapshot=self._history_snapshot(size,landmark_raw=raw)
        except (ValueError,MemoryError) as exc:
            self.editBlocked.emit(str(exc) or "Недостаточно памяти для истории")
            return False
        destination.append(snapshot)
        entry=source.pop()
        self.objects,self.mask_operation,self.geometry_intent=entry[:3]
        self._local_handles=entry[5] if len(entry)>5 else {}
        self.iste_seed_request=None
        self.iste_pending_ai=target_pending
        self.landmarks=target_landmarks
        self.observations=target_observations
        return True

    def _commit_shape(self,objects,*,intent_updates,iste_tool=None):
        if self.local_shapes and self.shape_tools_enabled and not self.intent_enabled:
            grips={k:v.copy() for k,v in (intent_updates or {}).items() if v["sourceTool"] in ("BOX","OBB")}
            return self._commit_draft(objects,local_grips=grips,iste_tool=iste_tool)
        return self._commit_draft(objects,intent_updates=intent_updates,iste_tool=iste_tool)

    def _commit_draft(self,objects,*,mask_operation=None,replace_mask=False,intent_updates=None,
                      iste_tool=None,iste_pending=None,local_grips=None,landmarks=None,observations=None,keypoint_support=False):
        """One draft mutation; keep intent only for byte-equivalent objects.

        Legacy v7 has no persisted intent route: do not fabricate origin or
        coverage from the selected tool. Existing intent, when present in a
        development snapshot, is invalidated on geometry/class/delete changes.
        """
        if self.keypoint_context is not None:
            from backend.studio.cv2d_keypoints import normalize_content_with_size
            if (landmarks is None or (objects!=self.objects and not keypoint_support) or replace_mask or mask_operation is not None
                    or intent_updates is not None or iste_tool is not None or iste_pending is not None
                    or local_grips is not None or self.edit_block_reason or self.has_unfinished_geometry()
                    or not self.overlays_visible or self.overlay_mode!="POLYGON"
                    or self.tool_mode not in KEYPOINT_TOOLS):
                raise ValueError("KEYPOINT_GEOMETRY_FENCED")
            if keypoint_support:
                from backend.studio.cv2d_keypoint_storage import _support_delta
                if self.saved_support_objects is None or landmarks!=self.landmarks or observations is not None:
                    raise ValueError("KEYPOINT_GEOMETRY_FENCED")
                if self.region_correction:
                    from backend.studio.cv2d_keypoint_storage import _region_delta
                    changed=_region_delta(self.objects,objects,set(self.keypoint_context["bindings"]),
                                          self.image.width(),self.image.height())
                    for identifier in changed:self._check_keypoint_edit(identifier)
                else:
                    changed=_support_delta(self.objects,objects,set(self.keypoint_context["bindings"]))
                    for identifier in changed:self._check_keypoint_edit(identifier)
                    # Reuse the authoritative support rectangle/located-point check.
                    from backend.studio.cv2d_keypoint_policy import _rectangle
                    from backend.studio.cv2d_keypoint_storage import _correct_support_boxes
                    boxes={}
                    for obj in objects:
                        if obj["id"] in changed:
                            x,y,w,h=_rectangle(obj);boxes[obj["id"]]=[x,y,x+w,y+h]
                    if boxes and _correct_support_boxes(dict(objects=self.objects,width=self.image.width(),
                            height=self.image.height()),landmarks,boxes)!=objects:
                        raise ValueError("KEYPOINT_SUPPORT_IDENTITY")
            normalized,normalized_size=normalize_content_with_size(landmarks,**self.keypoint_context_for(objects))
            before={r["instanceId"]:r for r in self.keypoint_rows()}
            for row in normalized["instances"]:
                identifier=row["instanceId"]
                if row!=before[identifier]:
                    self._check_keypoint_edit(identifier)
                    for old,new in zip(before[identifier]["points"],row["points"]):
                        if old!=new and self.keypoint_selection!=(identifier,new["id"]):
                            raise ValueError("KEYPOINT_EDIT_CONTEXT")
            next_observations=self.observations
            if observations is not None:
                from backend.studio.typed_attributes import check_observation_transition
                from backend.studio.training_class_mapping import canonical
                if self.observation_context is None:raise ValueError("KEYPOINT_ATTRIBUTE_CONTEXT")
                check_observation_transition(**self.observation_context,before=self.observations,after=observations)
                before_instances=self.observations["instances"];after_instances=observations["instances"]
                for identifier in before_instances.keys()|after_instances.keys():
                    if canonical(before_instances.get(identifier))!=canonical(after_instances.get(identifier)):
                        self._check_keypoint_edit(identifier)
                        if not self.keypoint_selection or self.keypoint_selection[0]!=identifier:
                            raise ValueError("KEYPOINT_ATTRIBUTE_CONTEXT")
                next_observations=copy.deepcopy(observations)
            if objects==self.objects and normalized==self.landmarks and next_observations==self.observations:return False
            return self._commit_history(objects,self.mask_operation,self.geometry_intent,
                                        self.iste_pending_ai,self._local_handles,normalized,next_observations,
                                        normalized_landmark_size=normalized_size)
        if landmarks is not None or observations is not None or keypoint_support:
            raise ValueError("KEYPOINT_CANVAS_CONTEXT")
        if self.iste_chain_required and self.iste_guard is None:
            raise ValueError("ISTE_CHAIN_VERSIONED_SAVE_REQUIRED")
        manual=getattr(self.iste_guard,"prepare_manual",None)
        if (self.iste_chain_required or self.iste_pending_ai is not None or getattr(self.iste_guard,"large_image",False)) and iste_pending is None and callable(manual) and iste_tool in (
                "DRAW","FREEHAND","BRUSH","ERASER","POLYGON_EDIT","DELETE"):
            objects,intent_updates,iste_pending=manual(objects,iste_tool)
            if objects==self.objects:return False
            iste_tool="ISTE_MANUAL"
        if (self.iste_chain_required or getattr(self.iste_guard,"large_image",False)) and iste_pending is None:
            raise ValueError("ISTE_CHAIN_EVIDENCE_REQUIRED")
        if self.iste_pending_ai is not None and (iste_pending is None or iste_tool not in ("ISTE_AI","ISTE_IDENTITY","ISTE_SPATIAL","ISTE_MANUAL")
                or not callable(getattr(self.iste_guard,"extend_chain",None))):
            raise ValueError("ISTE: сохраните AI Evidence или отмените операцию (Undo)")
        if iste_pending is not None:
            from backend.studio.ai_provenance import encoded
            from backend.studio.images import digest
            if (self.iste_guard is None or iste_tool not in ("ISTE_AI","ISTE_IDENTITY","ISTE_SPATIAL","ISTE_MANUAL") or replace_mask
                    or digest(encoded(self.objects))!=iste_pending["beforeSha256"]
                    or digest(encoded(objects))!=iste_pending["afterSha256"]):
                raise ValueError("ISTE_AI_HISTORY_CONTEXT")
            if iste_tool=="ISTE_AI" and iste_pending.get("policySha256")!=self.iste_guard.policy_sha:
                raise ValueError("ISTE_AI_HISTORY_CONTEXT")
            if iste_tool in ("ISTE_IDENTITY","ISTE_SPATIAL","ISTE_MANUAL") and not callable(getattr(self.iste_guard,"extend_chain",None)):
                raise ValueError("ISTE_IDENTITY_HISTORY_CONTEXT")
        elif iste_tool in ("ISTE_AI","ISTE_IDENTITY","ISTE_SPATIAL","ISTE_MANUAL"):
            raise ValueError("ISTE_AI_EVIDENCE_REQUIRED")
        if self.iste_guard is not None:
            if replace_mask or self.mask_operation is not None:
                raise ValueError("ISTE: сохраните или отмените операцию маски")
            objects,intent_updates=self.iste_guard(objects,intent_updates,iste_tool)
        before={o["id"]:o for o in self.objects}
        claims={o["id"]:self.geometry_intent[o["id"]] for o in objects
                if o["id"] in self.geometry_intent and before.get(o["id"])==o}
        # v7 keeps only transient rectangle grips in undo history. Nothing
        # here is evidence, and reopening never infers a tool from coordinates.
        handles={}
        if self.local_shapes and not self.intent_enabled and self.shape_tools_enabled:
            handles={o["id"]:self._local_handles[o["id"]] for o in objects
                     if o["id"] in self._local_handles and before.get(o["id"])==o}
        if local_grips:
            if not self.local_shapes or self.intent_enabled or not self.shape_tools_enabled:
                raise ValueError("GEOMETRY_INTENT_MUTATION_SCOPE")
            handles.update(local_grips)
        if intent_updates:
            if not self.intent_enabled or not set(intent_updates)<={o["id"] for o in objects}:
                raise ValueError("GEOMETRY_INTENT_MUTATION_SCOPE")
            claims.update(intent_updates)
        mask=mask_operation if replace_mask else self.mask_operation
        if iste_pending is not None and (self.iste_chain_required or getattr(self.iste_guard,"large_image",False) or self.iste_pending_ai is not None or iste_tool in ("ISTE_IDENTITY","ISTE_SPATIAL","ISTE_MANUAL")):
            kind="AI" if iste_tool=="ISTE_AI" else iste_pending["operation"].upper()
            iste_pending=self.iste_guard.extend_chain(self.iste_pending_ai,iste_pending,objects,claims,kind=kind)
        if (objects,mask,claims)==(self.objects,self.mask_operation,self.geometry_intent):
            return False
        return self._commit_history(objects,mask,claims,iste_pending,handles,None)

    def _commit_history(self,objects,mask,claims,iste_pending,handles,landmarks,observations=None,
                        *,normalized_landmark_size=None):
        # Keep existing 50-entry retention. Byte overflow rejects the new
        # operation instead of silently discarding additional valid history.
        # Check all reachable Undo/Redo positions before any deep copies.
        from backend.studio.training_class_mapping import canonical
        raw=canonical(self.landmarks) if self.landmarks is not None else None
        before_size=self._history_size(self._history_payload(),normalized_landmark_size=None if raw is None else len(raw))
        payload=(objects,mask,claims)
        if landmarks is not None:
            payload=(*payload,iste_pending,handles,landmarks)
            if observations is not None:payload=(*payload,observations)
        elif handles:payload=(*payload,None,handles)
        elif iste_pending is not None:payload=(*payload,iste_pending)
        next_size=self._history_size(payload,normalized_landmark_size=normalized_landmark_size)
        retained=self._undo[-49:]
        self._history_preflight([entry[3] for entry in retained]+[before_size],next_size)
        next_objects,next_mask,next_claims,next_pending=self._copy_geometry_state((objects,mask,claims,iste_pending))
        # Only _commit_draft passes landmarks, already freshly normalized.
        # No caller/previous history references survive normalization.
        next_landmarks=landmarks
        snapshot=self._history_snapshot(before_size,landmark_raw=raw)
        self._undo.append(snapshot)
        if len(self._undo)>50:
            self._undo.pop(0)
        self._redo.clear()
        self._pending_redo.clear()
        self.objects,self.mask_operation,self.geometry_intent=next_objects,next_mask,next_claims
        self.iste_seed_request=None
        self._local_handles=handles
        self.iste_pending_ai=next_pending
        self.landmarks=next_landmarks
        self.observations=observations
        return True

    def history_preserves_locks(self, history,*,decoded_landmarks=None):
        if not history:
            return True
        before = {o["id"]: o for o in self.objects if o["id"] in (self.locked_objects | self.hidden_objects)}
        after = {o["id"]: o for o in history[-1][0] if o["id"] in (self.locked_objects | self.hidden_objects)}
        if before!=after:return False
        if self.landmarks is not None:
            protected=self.locked_objects|self.hidden_objects
            target=history[-1][6] if len(history[-1])>6 else None
            if type(target) is not bytes:return False
            if protected:
                try:
                    decoded=self._decode_history_landmarks(target,history[-1][0]) if decoded_landmarks is None else decoded_landmarks
                except (ValueError,MemoryError):return False
                if ({r["instanceId"]:r for r in self.keypoint_rows() if r["instanceId"] in protected}
                    != {r["instanceId"]:r for r in decoded["instances"] if r["instanceId"] in protected}):return False
            attrs=history[-1][7] if len(history[-1])>7 else None
            if self.observations is not None:
                if attrs is None:return False
                return all(self.observations["instances"].get(i)==attrs["instances"].get(i) for i in protected)
            return attrs is None
        return True

    def can_undo(self):
        return (not self.edit_block_reason and not self.pointer_capture_active()
                and bool(self.pending or self._undo)
                and (bool(self.pending) or self.history_preserves_locks(self._undo)))

    def can_redo(self):
        return (not self.edit_block_reason and not self.pointer_capture_active()
                and bool(self._pending_redo or (not self.pending and self._redo and self.history_preserves_locks(self._redo))))

    def undo(self):
        if not self.can_undo():
            return
        if self.pending:
            self._pending_redo.append(self.pending.pop())
            self.pendingChanged.emit()
        else:
            if not self._history_transfer(self._undo,self._redo):
                return
            self._pending_redo.clear()
            self.vertex_index = -1
            self.changed.emit()
        self.update()

    def redo(self):
        if not self.can_redo():
            return
        if self._pending_redo:
            self.pending.append(self._pending_redo.pop())
            self.pendingChanged.emit()
        else:
            if not self._history_transfer(self._redo,self._undo):
                return
            self.vertex_index = -1
            self.changed.emit()
        self.update()

    def remove_object(self, index):
        if not self.edit_block_reason and not self.has_unfinished_geometry() and 0 <= index < len(self.objects) and not self.object_protected(index):
            if self.mask_output_awaits_save(index):
                self.editBlocked.emit("Сохраните результат операции с маской или отмените его (Undo).")
                return
            try:
                self._commit_draft(self.objects[:index]+self.objects[index+1:],iste_tool="DELETE")
            except (ValueError,MemoryError) as exc:
                self.editBlocked.emit(str(exc) or "Недостаточно памяти для истории")
                return
            self.changed.emit()
            self.update()

    def image_rect(self) -> QRectF:
        if self.image.isNull():
            return QRectF()
        available_w, available_h = max(self.width() - 30, 1), max(self.height() - 30, 1)
        scale = min(available_w / self.image.width(), available_h / self.image.height()) * self.zoom
        w, h = self.image.width() * scale, self.image.height() * scale
        return QRectF((self.width() - w) / 2 + self.pan.x(), (self.height() - h) / 2 + self.pan.y(), w, h)

    def map_point(self, point) -> QPointF:
        rect = self.image_rect()
        return QPointF(rect.left() + point[0] * rect.width() / self.image.width(),
                       rect.top() + point[1] * rect.height() / self.image.height())

    def canonical_point(self, point: QPointF) -> list[float]:
        rect = self.image_rect()
        if rect.isEmpty():
            raise ValueError("Изображение не открыто")
        return [min(float(self.image.width()), max(0.0, (point.x() - rect.left()) * self.image.width() / rect.width())),
                min(float(self.image.height()), max(0.0, (point.y() - rect.top()) * self.image.height() / rect.height()))]

    def raw_image_point(self,point):
        rect=self.image_rect()
        if rect.isEmpty():raise ValueError("Изображение не открыто")
        return [(point.x()-rect.left())*self.image.width()/rect.width(),
                (point.y()-rect.top())*self.image.height()/rect.height()]

    def selected_box_bounds(self):
        from backend.studio.cv2d_geometry import rectangle_bounds
        if (not self.professional_box or not self.shape_tools_enabled or self.image.isNull()
                or not 0<=self.selected_index<len(self.objects)):return None
        obj=self.objects[self.selected_index]
        return rectangle_bounds(obj,self._handle_claims().get(obj["id"]),self.image.width(),self.image.height())

    @staticmethod
    def box_handles(bounds):
        x,y,u,v=bounds;mx=(x+u)/2;my=(y+v)/2
        return {"NW":(x,y),"N":(mx,y),"NE":(u,y),"E":(u,my),
                "SE":(u,v),"S":(mx,v),"SW":(x,v),"W":(x,my)}

    def selected_obb_frame(self):
        from backend.studio.cv2d_geometry import manual_obb_frame
        if (not self.obb_enabled or not self.shape_tools_enabled or self.image.isNull()
                or not 0<=self.selected_index<len(self.objects)):return None
        obj=self.objects[self.selected_index]
        return manual_obb_frame(obj,self._handle_claims().get(obj["id"]),self.image.width(),self.image.height())

    def obb_screen_handles(self,frame):
        cx,cy,bw,bh,angle=frame
        c,t=math.cos(angle),math.sin(angle)
        handles={name:self.map_point((cx+x*c-y*t,cy+x*t+y*c))
                 for name,(x,y) in self.box_handles((-bw/2,-bh/2,bw/2,bh/2)).items()}
        center=self.map_point((cx,cy))
        delta=handles["N"]-center
        length=math.hypot(delta.x(),delta.y())
        if length>0:handles["ROTATE"]=handles["N"]+delta*(24/length)
        return handles

    def _obb_hit(self,frame,point):
        handles=self.obb_screen_handles(frame)
        hits=[]
        for name,xy in handles.items():
            delta=xy-point
            distance=delta.x()**2+delta.y()**2
            if distance<=8**2:hits.append((distance,name))
        if hits:return min(hits)[1]
        cx,cy,bw,bh,a=frame
        x,y=self.raw_image_point(point);dx,dy=x-cx,y-cy
        u,v=dx*math.cos(a)+dy*math.sin(a),-dx*math.sin(a)+dy*math.cos(a)
        return "MOVE" if abs(u)<=bw/2 and abs(v)<=bh/2 else None

    def _box_press(self,point):
        if not self.overlays_visible or self.overlay_mode not in ("POLYGON","COMBINED"):
            raise ValueError("BOX: включите режим контуров.")
        raw=self.raw_image_point(point)
        frame=self.selected_obb_frame() if self.tool_mode=="OBB" and not self.pending else None
        obb_handle=self._obb_hit(frame,point) if frame is not None else None
        if not (0<=raw[0]<=self.image.width() and 0<=raw[1]<=self.image.height()) and obb_handle!="ROTATE":
            raise ValueError("Точка вне изображения.")
        if self.tool_mode=="ELLIPSE" and (not self.ellipse_enabled or not self.shape_tools_enabled or self.pending):
            raise ValueError("Ellipse: требуется versioned Geometry Intent workspace.")
        if self.tool_mode=="FREEHAND" and (not self.freehand_enabled or not self.shape_tools_enabled or self.pending):
            raise ValueError("Lasso: требуется versioned Geometry Intent workspace.")
        if self.tool_mode=="OBB" and (not self.obb_enabled or not self.shape_tools_enabled or self.pending):
            raise ValueError("OBB: требуется versioned Geometry Intent workspace.")
        bounds=self.selected_box_bounds() if self.tool_mode=="BOX" and not self.pending else None
        handle=None;source=None
        if obb_handle:
            if self.object_protected(self.selected_index) or self.mask_output_awaits_save(self.selected_index):
                raise ValueError("OBB: объект скрыт, заблокирован или ожидает сохранения.")
            handle=obb_handle
            source=copy.deepcopy(self.objects[self.selected_index])
        if bounds is not None:
            hits=[]
            for name,xy in self.box_handles(bounds).items():
                delta=self.map_point(xy)-point
                distance=delta.x()**2+delta.y()**2
                if distance<=8**2:hits.append((distance,name))
            x,y,u,v=bounds
            handle=min(hits)[1] if hits else "MOVE" if x<=raw[0]<=u and y<=raw[1]<=v else None
            if handle:
                if self.object_protected(self.selected_index) or self.mask_output_awaits_save(self.selected_index):
                    raise ValueError("BOX: объект скрыт, заблокирован или ожидает сохранения.")
                source=copy.deepcopy(self.objects[self.selected_index])
        self._box_gesture={"screen":QPointF(point),"origin":raw,"anchor":copy.deepcopy(self.pending),
                           "handle":handle,"bounds":bounds,"frame":frame,"source":source,
                           "claim":copy.deepcopy(self._handle_claims().get(source["id"])) if source else None,
                           "category":self.category,"image":self.image.cacheKey(),"tool":self.tool_mode}
        if self.tool_mode=="FREEHAND":
            from backend.studio.cv2d_geometry import LASSO_DURATION_SECONDS
            self._box_gesture.update(trace=[raw],samples=1,started=time.monotonic())
            self._lasso_timer.start(int(LASSO_DURATION_SECONDS*1000))
        self._box_preview=None
        self.preview_error=""
        self.pendingChanged.emit()
        self.update()

    def _box_candidate(self,gesture,point,*,circle=False):
        from backend.studio.cv2d_geometry import rectangle_points,rectangle_edit,ellipse_bounds,manual_obb_edit,manual_obb_points
        target=self.raw_image_point(point)
        w,h=self.image.width(),self.image.height()
        if gesture["tool"]=="OBB":
            if gesture["handle"]:
                frame=manual_obb_edit(gesture["frame"],gesture["handle"],gesture["origin"],target,w,h,snap=circle)
                return manual_obb_points(frame,w,h)
            # Initial creation uses bounding drag; orientation is subsequently
            # set by the same local-axis rotation gesture.
            return rectangle_points(gesture["origin"],target,w,h)
        if gesture["tool"]=="ELLIPSE":
            return ellipse_bounds(gesture["origin"],target,w,h,circle=circle)
        if gesture["handle"]:
            return rectangle_edit(gesture["bounds"],gesture["handle"],gesture["origin"],target,w,h)
        origin=gesture["anchor"][0] if gesture["anchor"] else gesture["origin"]
        return rectangle_points(origin,target,w,h)

    def _lasso_expired(self):
        if self._box_gesture is not None and self._box_gesture["tool"]=="FREEHAND":
            self.cancel_geometry_gesture()
            self.editBlocked.emit("Lasso: превышено время жеста (60 секунд).")

    def _lasso_sample(self,point):
        from backend.studio.cv2d_geometry import LASSO_RAW_LIMIT,LASSO_DURATION_SECONDS
        gesture=self._box_gesture
        try:
            if time.monotonic()-gesture["started"]>=LASSO_DURATION_SECONDS:
                raise ValueError("Lasso: превышено время жеста (60 секунд).")
            raw=self.raw_image_point(point)
            if not (0<=raw[0]<=self.image.width() and 0<=raw[1]<=self.image.height()):
                raise ValueError("Lasso: траектория вышла за границы изображения.")
            gesture["samples"]+=1
            if gesture["samples"]>LASSO_RAW_LIMIT:
                raise ValueError("Lasso: превышено 10 000 исходных точек; жест отменён.")
            if gesture["trace"][-1]!=raw:gesture["trace"].append(raw)
            return True
        except ValueError as exc:
            self.cancel_geometry_gesture()
            self.editBlocked.emit(str(exc))
            return False

    def _box_move(self,point,*,circle=False):
        gesture=self._box_gesture
        if gesture["tool"]=="FREEHAND":
            if self._lasso_sample(point):self.update()
            return
        try:
            if (not gesture["handle"] and not gesture["anchor"]
                    and (point-gesture["screen"]).manhattanLength()<4):
                self._box_preview=None
                self.preview_error=""
            else:
                self._box_preview=self._box_candidate(gesture,point,circle=circle)
                self.preview_error=""
        except ValueError as exc:
            self._box_preview=None
            self.preview_error=str(exc)
        self.update()

    def _box_release(self,point,*,circle=False):
        gesture=self._box_gesture
        if gesture["tool"]=="FREEHAND" and not self._lasso_sample(point):return
        self._lasso_timer.stop()
        self._box_gesture=self._box_preview=None
        self.preview_error=""
        try:
            if (self.edit_block_reason or self.tool_mode!=gesture["tool"] or self.image.cacheKey()!=gesture["image"]
                    or self.pending!=gesture["anchor"] or self.category!=gesture["category"]
                    or not self.overlays_visible or self.overlay_mode not in ("POLYGON","COMBINED")):
                raise ValueError("BOX: контекст жеста изменился.")
            dragged=(point-gesture["screen"]).manhattanLength()>=4
            if gesture["tool"]=="FREEHAND":
                if not self.freehand_enabled or not self.shape_tools_enabled:
                    raise ValueError("Lasso: versioned Geometry Intent required.")
                self.freehandRequested.emit(gesture["trace"])
                return
            if gesture["tool"]=="ELLIPSE":
                if not dragged:return
                if not self.ellipse_enabled or not self.shape_tools_enabled:
                    raise ValueError("Ellipse: versioned Geometry Intent required.")
                bounds=self._box_candidate(gesture,point,circle=circle)
                self.ellipseRequested.emit(bounds)
                return
            if gesture["handle"]:
                source=gesture["source"]
                if (not 0<=self.selected_index<len(self.objects) or self.objects[self.selected_index]!=source
                        or self._handle_claims().get(source["id"])!=gesture["claim"]
                        or self.object_protected(self.selected_index) or self.mask_output_awaits_save(self.selected_index)):
                    raise ValueError("BOX: выбранный объект изменился.")
                if not dragged:return
                points=self._box_candidate(gesture,point,circle=circle)
                if gesture["tool"]=="OBB":
                    if not self.obb_enabled or not self.shape_tools_enabled:
                        raise ValueError("OBB: versioned Geometry Intent required.")
                    # A snapped angle/no-op must not create a new revision
                    # merely because of floating-point reconstruction.
                    if all(math.hypot(a[0]-b[0],a[1]-b[1])<=1e-9
                           for a,b in zip(points,source["points"])):
                        return
                checked=validate_objects([dict(source,points=points)],self.image.width(),
                                         self.image.height(),self.categories)[0]
                if checked==source:return
                objects=list(self.objects);objects[self.selected_index]=checked
                if self._commit_shape(objects,intent_updates={source["id"]:gesture["claim"]}):
                    self.changed.emit()
            elif gesture["tool"]=="OBB":
                if not dragged:return
                if not self.obb_enabled or not self.shape_tools_enabled:
                    raise ValueError("OBB: versioned Geometry Intent required.")
                if len(self.objects)>=200:raise ValueError("Максимум 200 объектов на изображении")
                identifier=str(uuid.uuid4())
                points=self._box_candidate(gesture,point,circle=circle)
                obj=validate_objects([{"id":identifier,"categoryId":self.category,"points":points}],
                                     self.image.width(),self.image.height(),self.categories)[0]
                if self._commit_shape(self.objects+[obj],intent_updates={
                        identifier:{"intent":"ORIENTED_BOUND","sourceTool":"OBB"}}):
                    self.changed.emit()
                    # Select newly created object for immediate rotation.
                    self.objectSelected.emit(len(self.objects)-1)
            elif not gesture["anchor"] and not dragged:
                raw=self.raw_image_point(point)
                if not (0<=raw[0]<=self.image.width() and 0<=raw[1]<=self.image.height()):
                    raise ValueError("BOX: точка вне изображения.")
                self._pending_redo.clear()
                self.pending=[gesture["origin"]]
            else:
                self.pending=self._box_candidate(gesture,point)
                try:self.finish_polygon()
                except Exception:
                    self.pending=gesture["anchor"]
                    raise
        except Exception as exc:
            self.editBlocked.emit(str(exc))
        finally:
            self.pendingChanged.emit()
            self.update()

    def _paint_cache_budget(self):
        # R9 may need source plus the two static groups around the active
        # instance. This is a subdivision of the existing overlay budget.
        return self.PAINT_CACHE_BYTES * (2 if self.keypoint_context is not None else 1)

    def _draw_cached_layer(self,painter,slot,content_key,draw,*,opaque_rect=None,bounds=None):
        """Reuse a bounded viewport raster, never an authoritative image/mask.

        Same logical viewport, DPR, source content and paint properties only.
        On misses render with the original Qt drawing operation. Cache failure
        falls back to direct painting rather than changing geometry or tools.
        """
        dpr=self.devicePixelRatioF()
        w,h=math.ceil(self.width()*dpr),math.ceil(self.height()*dpr)
        origin=QPointF(0,0)
        if opaque_rect is not None:
            # Exact integer physical pixel rectangle, no transparent viewport
            # margins or alpha blending on this opaque source-only cache.
            origin=opaque_rect.topLeft()
            w,h=round(opaque_rect.width()*dpr),round(opaque_rect.height()*dpr)
        elif bounds is not None:
            # Sparse handles need only their visible bounds, not another full
            # Retina viewport. Keep physical-pixel alignment and the existing
            # shared byte limit; never reduce points or their hit targets.
            visible=bounds.intersected(QRectF(self.rect()))
            if visible.isEmpty():
                self._paint_cache.pop(slot,None)
                return
            x,y=math.floor(visible.left()*dpr),math.floor(visible.top()*dpr)
            origin=QPointF(x/dpr,y/dpr)
            w,h=math.ceil(visible.right()*dpr)-x,math.ceil(visible.bottom()*dpr)-y
        key=(w,h,dpr,content_key,painter.opacity(),painter.renderHints(),painter.font(),
             origin.x(),origin.y(),opaque_rect is not None)
        cached=self._paint_cache.get(slot)
        if cached is None or cached[0]!=key:
            self._paint_cache.pop(slot,None)
            # Drop the stale local reference before allocating its replacement.
            cached=None
            used=self._display_cache_bytes()
            retained=sum(getattr(self,name).sizeInBytes() for name in
                         ("mask_preview","ai_preview","sara_new_area"))+self._derived_buffer_bytes()
            required=4*w*h
            if (required<=0 or required+used>self._paint_cache_budget() or
                    required+used+retained>self.OVERLAY_BYTE_LIMIT):
                draw(painter)
                return
            layer=QImage(w,h,QImage.Format.Format_RGB32 if opaque_rect is not None else QImage.Format.Format_ARGB32_Premultiplied)
            if layer.isNull():
                draw(painter)
                return
            layer.setDevicePixelRatio(dpr)
            layer.fill(Qt.GlobalColor.black if opaque_rect is not None else Qt.GlobalColor.transparent)
            worker=QPainter(layer)
            try:
                worker.setRenderHints(painter.renderHints())
                worker.setFont(painter.font())
                worker.setOpacity(painter.opacity())
                worker.translate(-origin.x(),-origin.y())
                draw(worker)
            finally:
                worker.end()
            self._paint_cache[slot]=(key,layer)
            cached=self._paint_cache[slot]
        painter.save()
        painter.setOpacity(1.)
        painter.drawImage(origin,cached[1])
        painter.restore()

    def _draw_view_image(self,painter,slot,rect,source):
        # Small sources are inexpensive and need no extra raster allocation.
        if source.width()*source.height()<=self.width()*self.height()*self.devicePixelRatioF()**2:
            self._paint_cache.pop(slot,None)
            painter.drawImage(rect,source)
            return
        # At fit scale R9 can translate the exact existing bounded source
        # viewport cache rather than resample the 60 MP source on every pan.
        # Only integer physical-pixel offsets are reusable, and only when the
        # centered rect contains the entire source inside the cached viewport.
        # A fractional offset or larger zoom uses the original exact path.
        if self.landmarks is not None and slot=="source" and rect.width()<=self.width() and rect.height()<=self.height():
            base=QRectF((self.width()-rect.width())/2,(self.height()-rect.height())/2,rect.width(),rect.height())
            dx,dy=rect.x()-base.x(),rect.y()-base.y()
            dpr=self.devicePixelRatioF()
            if dx*dpr==round(dx*dpr) and dy*dpr==round(dy*dpr):
                key=(source.cacheKey(),base.x(),base.y(),base.width(),base.height())
                painter.save()
                try:
                    painter.translate(dx,dy)
                    aligned=all(abs(v*dpr-round(v*dpr))<=1e-9 for v in
                                (base.x(),base.y(),base.width(),base.height()))
                    opaque=base if aligned and not source.hasAlphaChannel() and painter.opacity()==1. else None
                    self._draw_cached_layer(painter,slot,key,lambda target:target.drawImage(base,source),opaque_rect=opaque)
                finally:painter.restore()
                return
        key=(source.cacheKey(),rect.x(),rect.y(),rect.width(),rect.height())
        self._draw_cached_layer(painter,slot,key,lambda target:target.drawImage(rect,source))

    def _display_cache_bytes(self):
        return (sum(layer.sizeInBytes() for _,layer in self._paint_cache.values())
                +self._polygon_render_cache.size_bytes)

    def _polygon_cache_budget(self):
        raster=sum(layer.sizeInBytes() for _,layer in self._paint_cache.values())
        retained=sum(getattr(self,name).sizeInBytes() for name in
                     ("mask_preview","ai_preview","sara_new_area"))+self._derived_buffer_bytes()
        budget=max(0,min(PolygonRenderCache.MAX_BYTES,
                         self._paint_cache_budget()-raster,
                         self.OVERLAY_BYTE_LIMIT-raster-retained))
        self._polygon_render_cache.trim(budget)
        return budget

    def _derived_buffer_bytes(self):
        if self._derived_view is None:return 0
        return sum(tile.sizeInBytes() for _,_,tile in self._derived_view[-1].get("tiles",()))

    def _current_derived_view(self):
        if (self._derived_view is None or self.image.isNull() or not self.overlays_visible
                or self.edit_block_reason or self.has_unfinished_geometry()):
            return None
        mode,image_key,source,claims,result=self._derived_view
        if image_key!=self.image.cacheKey():return None
        if mode!=self.overlay_mode:return None
        if mode=="SEMANTIC_MAP":
            if source!=self.objects or claims!=self.geometry_intent:return None
        elif (not 0<=self.selected_index<len(self.objects)
              or source!=[self.objects[self.selected_index]] or source[0]["id"] in self.hidden_objects):
            return None
        return result

    def _current_derived_aabb(self):
        result=self._current_derived_view()
        return result.get("aabb") if result is not None else None

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#172732"))
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.image.isNull():
            painter.setPen(QColor("#d2e0e6"))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Импортируйте изображение")
            return
        rect = self.image_rect()
        # Calculate the existing affine transform once per paint instead of
        # invoking image_rect for every one of thousands of polygon vertices.
        left,top=rect.left(),rect.top()
        scale_x,scale_y=rect.width()/self.image.width(),rect.height()/self.image.height()
        def map_point(point):
            return QPointF(left+point[0]*scale_x,top+point[1]*scale_y)
        self._draw_view_image(painter,"source",rect,self.image)
        if self.sara_area_visible and not self.sara_new_area.isNull():
            self._draw_view_image(painter,"sara",rect,self.sara_new_area)
        else:
            self._paint_cache.pop("sara",None)
        if self.overlays_visible and not self.mask_preview.isNull():
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
            painter.save()
            painter.setOpacity(self.overlay_strength/100)
            self._draw_view_image(painter,"mask",rect,self.mask_preview)
            painter.restore()
        else:
            self._paint_cache.pop("mask",None)
        derived=self._current_derived_view()
        if derived is not None and derived.get("tiles"):
            # Exact source-pixel tiles; only visible tiles are painted.
            painter.save()
            painter.setOpacity(self.overlay_strength/100)
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform,False)
            viewport=QRectF(self.rect())
            for x,y,tile in derived["tiles"]:
                target=QRectF(left+x*scale_x,top+y*scale_y,
                              tile.width()*scale_x,tile.height()*scale_y)
                if target.intersects(viewport):
                    painter.drawImage(target,tile)
            painter.restore()
        vertices_drawn=False
        polygon_budget=self._polygon_cache_budget()
        transform=(left,top,scale_x,scale_y)
        polygon_objects=(self.objects if self.overlays_visible and
                         self.overlay_mode not in POLYGON_SKIP_OVERLAYS else ())
        for index, obj in enumerate(polygon_objects):
            if obj["id"] in self.hidden_objects or obj.get("geometryType") == "MASK":
                continue
            color = self.colors[obj["categoryId"]]
            fill = QColor(color)
            fill.setAlpha(0 if self.overlay_mode == "COMBINED" and index == self.selected_index else round(70*self.overlay_strength/100))
            painter.setPen(QPen(color, 3.5 if index == self.selected_index and self.list_polygon_edit is not None else 2.5))
            painter.setBrush(Qt.BrushStyle.NoBrush if self.landmarks is not None else fill)
            points = obj["points"]
            preview=False
            if index == self.selected_index and self._drag_preview is not None and 0 <= self.vertex_index < len(points):
                points = list(points)
                points[self.vertex_index] = self._drag_preview
                preview=True
            if index == self.selected_index and self.translation_preview is not None:
                points = self.translation_preview
                preview=True
            if index == self.selected_index and self.preview_error:
                painter.setPen(QPen(QColor("#ff5555"), 3))
            polygon=None if preview else self._polygon_render_cache.mapped(
                obj["id"],points,transform,polygon_budget)
            if polygon is None:
                polygon=QPolygonF([map_point(point) for point in points])
            painter.drawPolygon(polygon)
            # Vertex handles still use screen coordinates, with their original
            # fixed logical pen widths, radii, labels and selection semantics.
            mapped_points=polygon
            if (index == self.selected_index and self.tool_mode in {"MOVE", "INSERT", "DELETE"}
                    and self.list_polygon_edit is not False and not self.edit_block_reason and not self.object_protected(index) and "maskRle" not in obj):
                vertices_drawn=True
                pen=painter.pen()
                def draw_vertices(target):
                    target.setPen(pen)
                    normal = QColor("#ffffff")
                    active = QColor("#ff5555")
                    previous_active = None
                    for i,center in enumerate(mapped_points):
                        is_active = i == self.vertex_index
                        if is_active != previous_active:
                            target.setBrush(active if is_active else normal)
                            previous_active = is_active
                        target.drawEllipse(center,4.5,4.5)
                        if self.show_coordinates:
                            point = points[i]
                            target.drawText(center+QPointF(6,-6),f"{point[0]:.1f}, {point[1]:.1f}")
                if len(points)>128:
                    key=(tuple(tuple(p) for p in points),left,top,scale_x,scale_y,
                         self.vertex_index,self.show_coordinates,pen)
                    # Radius 4.5 + half the 3.5-px pen + antialiasing. Labels
                    # can extend beyond handles, so retain their original path.
                    bounds=None if self.show_coordinates else mapped_points.boundingRect().adjusted(-8,-8,8,8)
                    self._draw_cached_layer(painter,"vertices",key,draw_vertices,bounds=bounds)
                    # Preserve original painter state for subsequent overlays.
                    painter.setBrush(QColor("#ff5555") if self.vertex_index==len(points)-1 else QColor("#ffffff"))
                else:
                    self._paint_cache.pop("vertices",None)
                    draw_vertices(painter)
                # A newly allocated vertex raster shares the same display budget.
                polygon_budget=self._polygon_cache_budget()
        if not vertices_drawn:
            self._paint_cache.pop("vertices",None)
        if (self.professional_box and self.tool_mode=="BOX" and self.overlays_visible
                and self.overlay_mode in ("POLYGON","COMBINED") and not self.edit_block_reason):
            bounds=self.selected_box_bounds()
            if self._box_preview is not None:
                painter.setPen(QPen(QColor("#70b7ff"),2,Qt.PenStyle.DashLine))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawPolygon(QPolygonF([map_point(p) for p in self._box_preview]))
            elif (bounds is not None and not self.pending and not self.object_protected(self.selected_index)
                  and not self.mask_output_awaits_save(self.selected_index)):
                painter.setPen(QPen(QColor("#70b7ff"),1.5))
                painter.setBrush(QColor("white"))
                for xy in self.box_handles(bounds).values():
                    center=map_point(xy)
                    painter.drawRect(QRectF(center.x()-4,center.y()-4,8,8))
        if (self.obb_enabled and self.tool_mode=="OBB" and self.overlays_visible
                and self.overlay_mode in ("POLYGON","COMBINED") and not self.edit_block_reason):
            from backend.studio.cv2d_geometry import manual_obb_frame
            painter.save()
            frame=self.selected_obb_frame()
            if self._box_preview is not None:
                painter.setPen(QPen(QColor("#70b7ff"),2,Qt.PenStyle.DashLine))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawPolygon(QPolygonF([map_point(p) for p in self._box_preview]))
                frame=manual_obb_frame({"points":self._box_preview},{"intent":"ORIENTED_BOUND","sourceTool":"OBB"},
                                       self.image.width(),self.image.height())
            if frame is not None and (self._box_preview is not None or
                    (not self.object_protected(self.selected_index) and not self.mask_output_awaits_save(self.selected_index))):
                handles=self.obb_screen_handles(frame)
                painter.setPen(QPen(QColor("#70b7ff"),1.5))
                painter.setBrush(QColor("white"))
                for name,center in handles.items():
                    if name=="ROTATE":continue
                    painter.drawRect(QRectF(center.x()-4,center.y()-4,8,8))
                if "ROTATE" in handles:
                    painter.setPen(QPen(QColor("#ffcf55"),1.5))
                    painter.setBrush(QColor("#ffcf55"))
                    painter.drawLine(handles["N"],handles["ROTATE"])
                    painter.drawEllipse(handles["ROTATE"],5,5)
                cx,cy,bw,bh,a=frame
                center=map_point((cx,cy))
                painter.drawText(handles["NW"]+QPointF(4,-8),
                    f"{bw:.1f} × {bh:.1f} px · {math.degrees(a):.1f}°")
                painter.drawEllipse(center,2,2)
            painter.restore()
        if (self._box_gesture is not None and self._box_gesture["tool"]=="FREEHAND"
                and self.overlays_visible and not self.edit_block_reason):
            trace=self._box_gesture["trace"]
            # Decimate the paint path only, not the captured reference.
            stride=max(1,math.ceil(len(trace)/1000))
            visible=trace[::stride]
            if visible[-1]!=trace[-1]:visible.append(trace[-1])
            painter.save()
            painter.setPen(QPen(QColor("#70b7ff"),2))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPolyline(QPolygonF([map_point(p) for p in visible]))
            painter.setPen(QPen(QColor("#70b7ff"),1,Qt.PenStyle.DashLine))
            painter.drawLine(map_point(trace[-1]),map_point(trace[0]))
            painter.restore()
        if self.tool_mode=="ELLIPSE" and self._box_preview is not None:
            x,y,u,v=self._box_preview
            painter.save()
            painter.setPen(QPen(QColor("#70b7ff"),2,Qt.PenStyle.DashLine))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(QRectF(map_point((x,y)),map_point((u,v))))
            center=map_point(((x+u)/2,(y+v)/2))
            painter.drawLine(center-QPointF(5,0),center+QPointF(5,0))
            painter.drawLine(center-QPointF(0,5),center+QPointF(0,5))
            painter.drawText(map_point((x,y))+QPointF(4,-6),
                f"C ({(x+u)/2:.1f}, {(y+v)/2:.1f}) · Rx {(u-x)/2:.1f} · Ry {(v-y)/2:.1f} px")
            painter.restore()
        aabb=self._current_derived_aabb()
        if aabb is not None:
            x1,y1,x2,y2=aabb["torchvisionXYXY"]
            painter.save()
            painter.setPen(QPen(QColor("#ffcf55"),2,Qt.PenStyle.DashLine))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(QRectF(map_point((x1,y1)),map_point((x2,y2))))
            painter.restore()
        if derived is not None and derived.get("obb") is not None:
            painter.save()
            painter.setPen(QPen(QColor("#70b7ff"),2,Qt.PenStyle.DashLine))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPolygon(QPolygonF([map_point(p) for p in derived["obb"]["cornersXY"]]))
            painter.restore()
        if self.edge_hint is not None and self.list_polygon_edit is True and self.overlays_visible and not self.edit_block_reason and not self.object_protected(self.selected_index):
            painter.setPen(QPen(QColor("#ffcf55"), 2))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(map_point(self.edge_hint[1]), 6, 6)
        if self.contour_preview is not None:
            painter.setPen(QPen(QColor("#ff9d22"), 2.5, Qt.PenStyle.DashLine))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPolygon(QPolygonF([map_point(p) for p in self.contour_preview]))
        if self.overlays_visible and not self.ai_preview.isNull():
            painter.save()
            painter.setOpacity(self.overlay_strength/100)
            self._draw_view_image(painter,"ai",rect,self.ai_preview)
            painter.restore()
        else:
            self._paint_cache.pop("ai",None)
        for x,y,label in self.ai_points:
            p=map_point((x,y))
            painter.setPen(QPen(QColor("white"),1))
            painter.setBrush(QColor("#22cc77" if label else "#ee4455"))
            painter.drawEllipse(p,5,5)
        if self.ai_box:
            x0,y0,x1,y1=self.ai_box
            painter.setPen(QPen(QColor("#70b7ff"),2,Qt.PenStyle.DashLine))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(QRectF(map_point((x0,y0)),map_point((x1,y1))))
        if self.ai_corner:
            painter.setBrush(QColor("#70b7ff"))
            painter.drawEllipse(map_point(self.ai_corner),4,4)
        if self.stroke:
            color = QColor("#ff6961" if self.tool_mode == "ERASER" else self.colors[self.category])
            color.setAlpha(150)
            width = max(1, 2*self.brush_radius*rect.width()/self.image.width())
            painter.setPen(QPen(color,width,Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap,Qt.PenJoinStyle.RoundJoin))
            if len(self.stroke) == 1:
                painter.drawPoint(map_point(self.stroke[0]))
            else:
                painter.drawPolyline(QPolygonF([map_point(p) for p in self.stroke]))
        if self.pending:
            color = self.colors[self.category]
            painter.setPen(QPen(color, 2.5, Qt.PenStyle.DashLine))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            points = [map_point(point) for point in self.pending]
            painter.drawPolyline(QPolygonF(points))
            painter.setBrush(color)
            for point in points:
                painter.drawEllipse(point, 4.0, 4.0)

        if self.preview_error:
            painter.setPen(QColor("#ff7777"))
            painter.drawText(QPointF(12, 22), self.preview_error)
        self._paint_keypoints(painter,map_point)
        if self.magnifier and self.cursor_point is not None and rect.contains(self.cursor_point):
            x,y = self.canonical_point(self.cursor_point)
            source = self.magnifier_source(x,y)
            tw,th = source.width()*self.magnifier,source.height()*self.magnifier
            left = max(0., min(self.cursor_point.x()+20, self.width()-tw))
            top = max(0., min(self.cursor_point.y()+20, self.height()-th))
            if left <= self.cursor_point.x() <= left+tw and top <= self.cursor_point.y() <= top+th:
                left = max(0., self.cursor_point.x()-tw-20)
            target = QRectF(left,top,tw,th)
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
            painter.drawImage(target,self.image,source)
            if self.magnifier >= 8:
                painter.setPen(QPen(QColor(255,255,255,100), 1))
                for i in range(1,int(source.width())):
                    gx = left+i*self.magnifier
                    painter.drawLine(QPointF(gx,top),QPointF(gx,top+th))
                for i in range(1,int(source.height())):
                    gy = top+i*self.magnifier
                    painter.drawLine(QPointF(left,gy),QPointF(left+tw,gy))
            if (self.overlays_visible and self.overlay_mode in {"POLYGON","COMBINED"}
                    and 0 <= self.selected_index < len(self.objects)):
                obj = self.objects[self.selected_index]
                if obj["id"] not in self.hidden_objects and obj.get("points"):
                    points = list(self.translation_preview or obj["points"])
                    if self._drag_preview is not None and 0 <= self.vertex_index < len(points):
                        points[self.vertex_index] = self._drag_preview
                    painter.save()
                    painter.setClipRect(target)
                    painter.setPen(QPen(self.colors[obj["categoryId"]], 2))
                    painter.setBrush(Qt.BrushStyle.NoBrush)
                    painter.drawPolygon(QPolygonF([QPointF(left+(p[0]-source.x())*self.magnifier,
                                                          top+(p[1]-source.y())*self.magnifier) for p in points]))
                    painter.restore()
            painter.setPen(QPen(QColor("#ffcf55"),2))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(target)
            cx = left+(x-source.x())*self.magnifier
            cy = top+(y-source.y())*self.magnifier
            painter.drawLine(QPointF(cx-5,cy), QPointF(cx+5,cy))
            painter.drawLine(QPointF(cx,cy-5), QPointF(cx,cy+5))

    def magnifier_source(self,x,y):
        side = 128//self.magnifier
        w,h = min(side,self.image.width()),min(side,self.image.height())
        sx = max(0,min(math.floor(x-w/2),self.image.width()-w))
        sy = max(0,min(math.floor(y-h/2),self.image.height()-h))
        return QRectF(sx,sy,w,h)

    def leaveEvent(self,event):
        self.cursor_point = self.edge_hint = None
        self.update()
        super().leaveEvent(event)

    def zoom_by(self, factor, anchor=None):
        """View-only zoom; preserve the anchor and the existing fit-to-16x bounds."""
        if self.pointer_capture_active():
            self.editBlocked.emit("Завершите или отмените перемещение объекта (Esc), затем измените масштаб.")
            return
        if self.image.isNull():
            self.editBlocked.emit("Загрузите или выберите изображение.")
            return
        if not math.isfinite(factor) or factor <= 0:
            return
        if anchor is None:
            anchor = QPointF(self.rect().center())
        rect = self.image_rect()
        u = (anchor.x() - rect.left()) / rect.width()
        v = (anchor.y() - rect.top()) / rect.height()
        previous = self.zoom
        self.zoom = max(1.0, min(16.0, self.zoom * factor))
        new_rect = self.image_rect()
        self.pan += anchor - QPointF(new_rect.left() + u * new_rect.width(), new_rect.top() + v * new_rect.height())
        if self.zoom == 1.0:
            self.pan = QPointF()
        self.update()
        if self.zoom == previous:
            self.editBlocked.emit("Минимальный масштаб: вписать в окно." if factor < 1 else "Достигнут максимальный масштаб ×16.")

    def wheelEvent(self, event):
        delta=event.angleDelta().y() or event.pixelDelta().y()
        if not delta:
            event.ignore()
            return
        self.zoom_by(1.2 ** (max(-480,min(480,delta)) / 120), event.position())
        event.accept()

    def event(self, event):
        if event.type() == QEvent.Type.UngrabMouse and hasattr(self,"stroke") and self.pointer_capture_active():
            self.cancel_geometry_gesture()
        if event.type() == QEvent.Type.NativeGesture and event.gestureType() == Qt.NativeGestureType.ZoomNativeGesture:
            # macOS trackpad pinch is a native gesture, not a wheel event.
            factor = 1.0 + event.value()
            if math.isfinite(factor) and factor > 0 and factor != 1:
                self.zoom_by(factor, event.position())
            event.accept()
            return True
        return super().event(event)

    def keyPressEvent(self,event):
        if self.landmarks is not None and event.key()==Qt.Key.Key_Escape and self._keypoint_gesture is not None:
            self.cancel_geometry_gesture()
            event.accept()
            return
        if self.landmarks is not None and event.key()==Qt.Key.Key_Delete and self.keypoint_selection is not None:
            if not event.isAutoRepeat() and not self.pointer_capture_active():
                try:
                    self._check_keypoint_edit(self.keypoint_selection[0])
                    self.keypointResetRequested.emit()
                except (ValueError,MemoryError) as exc:self.editBlocked.emit(str(exc))
            event.accept()
            return
        if event.key()==Qt.Key.Key_Escape and self.iste_seed_request is not None:
            self.iste_seed_request=None
            self.pendingChanged.emit()
            self.update()
            event.accept()
            return
        if event.key()==Qt.Key.Key_Space and not event.isAutoRepeat():
            self._space_down=True
            self.setCursor(Qt.CursorShape.OpenHandCursor)
            event.accept()
            return
        if event.key() == Qt.Key.Key_Delete and self.list_polygon_edit is True and self.vertex_index >= 0:
            if self.geometry_gesture_active() or event.isAutoRepeat():
                event.accept()
                return
            try:
                self.delete_vertex(self.vertex_index)
            except Exception as exc:
                self.editBlocked.emit(str(exc))
            event.accept()
            return
        super().keyPressEvent(event)

    def keyReleaseEvent(self,event):
        if event.key()==Qt.Key.Key_Space and not event.isAutoRepeat():
            self._space_down=False
            if self._pan_start is None: self.unsetCursor()
            event.accept()
            return
        super().keyReleaseEvent(event)

    def focusOutEvent(self,event):
        self._space_down=False
        self._pan_start=None
        self._pan_button=None
        self.cancel_geometry_gesture()
        self.unsetCursor()
        super().focusOutEvent(event)

    def _magnetic_drag_point(self,point,identifier,enabled):
        if not enabled or self.iste_guard is None:
            self._magnetic_drag_context=self._magnetic_drag_edge=None
            return point
        from backend.studio.cv2d_geometry import iste_magnetic_context,iste_magnetic_snap
        scale=self.image_rect().width()/self.image.width()
        key=(id(self.objects),identifier,frozenset(self.hidden_objects),id(self.iste_guard),
             self.image.cacheKey(),scale)
        cached=self._magnetic_drag_context
        if cached is None or cached[0]!=key:
            prepared=iste_magnetic_context(self.objects,self.image.width(),self.image.height(),
                                           identifier,self.hidden_objects)
            self._magnetic_drag_context=(key,prepared)
            self._magnetic_drag_edge=None
        point,self._magnetic_drag_edge=iste_magnetic_snap(
            self._magnetic_drag_context[1],point,scale,self._magnetic_drag_edge)
        return point

    def mouseMoveEvent(self, event):
        self.cursor_point = event.position()
        if self._keypoint_gesture is not None:
            if event.buttons() & Qt.MouseButton.LeftButton:self._move_keypoint_preview(event.position())
            else:self.cancel_geometry_gesture()
            event.accept()
            return
        if self._box_gesture is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self._box_move(event.position(),circle=bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier))
            event.accept()
            return
        if self.translation is not None and event.buttons() & Qt.MouseButton.LeftButton:
            origin, _, points = self.translation
            self.translation_preview = self.translated_points(origin, self.canonical_point(event.position()), points)
            self.update()
            event.accept()
            return
        if self._vertex_drag is not None and event.buttons() & self._vertex_drag[3]:
            try:
                self._drag_preview = self._magnetic_drag_point(self.canonical_point(event.position()),
                    self._vertex_drag[1],bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier))
            except (ValueError,MemoryError) as exc:
                self.cancel_geometry_gesture()
                self.editBlocked.emit(str(exc) or "ISTE: magnetic resource limit")
                event.accept()
                return
            if self.list_polygon_edit is True and 0 <= self.selected_index < len(self.objects):
                points = copy.deepcopy(self.objects[self.selected_index]["points"])
                points[self.vertex_index] = self._drag_preview
                self.preview_error = self.preview_geometry(points)
            self.update()
            event.accept()
            return
        if self._pan_start is not None:
            self.pan += event.position() - self._pan_start
            self._pan_start = event.position()
            self.update()
        elif self.stroke and event.buttons() & Qt.MouseButton.LeftButton:
            if self.image_rect().contains(event.position()):
                if len(self.stroke)>=10000:
                    self.cancel_geometry_gesture()
                    self.editBlocked.emit("Мазок отменён: максимум 10 000 точек. Используйте более короткие мазки.")
                    return
                self.stroke.append(self.canonical_point(event.position()))
                self.update()

        elif self.list_polygon_edit is True and self.overlays_visible and not event.buttons() and not self.edit_block_reason:
            self.edge_hint = self.edge_projection(event.position())
            self.update()
        elif self.magnifier:
            self.update()

    def mouseReleaseEvent(self, event):
        if self._keypoint_gesture is not None and event.button()==Qt.MouseButton.LeftButton:
            self._finish_keypoint(event.position())
            event.accept()
            return
        if self._box_gesture is not None and event.button()==Qt.MouseButton.LeftButton:
            self._box_release(event.position(),circle=bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier))
            event.accept()
            return
        if self.translation is not None and event.button() == Qt.MouseButton.LeftButton:
            origin, identifier, points = self.translation
            self.translation = self.translation_preview = None
            try:
                changed = self.translated_points(origin, self.canonical_point(event.position()), points)
                if changed != points and self.editable_object()["id"] == identifier:
                    self.edit_vertices(changed)
            except Exception as exc:
                self.editBlocked.emit(str(exc))
            finally:
                self.pendingChanged.emit()
                self.update()
                event.accept()
            return
        if self._vertex_drag is not None and event.button() == self._vertex_drag[3]:
            start, original_id, vertex, _ = self._vertex_drag
            self._vertex_drag = self._drag_preview = None
            self.preview_error = ""
            try:
                if (event.position()-start).manhattanLength() >= 2 and self.editable_object()["id"] == original_id:
                    point=self._magnetic_drag_point(self.canonical_point(event.position()),original_id,
                              bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier))
                    self.move_vertex(vertex,point)
                    if self.iste_guard is None:
                        self.vertex_index = vertex
                    else:
                        # Clipping may reorder or remove vertices, or yield RLE.
                        # Never leave a handle index into a different contour.
                        obj=next((o for o in self.objects if o["id"]==original_id),{})
                        points=obj.get("points",[])
                        self.vertex_index=points.index(point) if point in points else -1
            except Exception as exc:
                if self.editFailed is not None:
                    self.editFailed(exc)
            finally:
                self._magnetic_drag_context=self._magnetic_drag_edge=None
                self.pendingChanged.emit()
                self.update()
                event.accept()
            return
        if self._pan_start is not None and event.button()==self._pan_button:
            self._pan_start=None
            self._pan_button=None
            if self._space_down: self.setCursor(Qt.CursorShape.OpenHandCursor)
            else: self.unsetCursor()
            event.accept()
            return
        if event.button() == Qt.MouseButton.LeftButton and self.stroke:
            points,self.stroke = self.stroke,[]
            if self.image_rect().contains(event.position()):
                end=self.canonical_point(event.position())
                if end!=points[-1]:
                    if len(points)>=10000:
                        self.pendingChanged.emit()
                        self.update()
                        self.editBlocked.emit("Мазок отменён: максимум 10 000 точек. Используйте более короткие мазки.")
                        return
                    points.append(end)
            try:
                self.paint_stroke(points,erase=self.tool_mode == "ERASER")
            except Exception as exc:
                if self.editFailed is not None:
                    self.editFailed(exc)
            finally:
                self.pendingChanged.emit()
                self.update()

    def select_vertex_for_drag(self, point, button):
        # Screen-space hit test; canonical coordinates remain the source of truth.
        best = None
        if self.image.isNull() or self.list_polygon_edit is False or not self.overlays_visible or self.overlay_mode in {"MASK", "DIFF", "ALL_MASKS"}|DERIVED_OVERLAYS:
            return False
        # Freeze the viewport transform once for this hit test. Keep the
        # existing screen-space distance, selected-object tie break and order.
        rect=self.image_rect()
        left,top,w,h=rect.left(),rect.top(),rect.width(),rect.height()
        iw,ih=self.image.width(),self.image.height()
        px,py=point.x(),point.y()
        for index, obj in enumerate(self.objects):
            if self.list_polygon_edit is True and index != self.selected_index:
                continue
            if (self.object_protected(index) or self.mask_output_awaits_save(index)
                    or "maskRle" in obj or obj.get("geometryType") == "MASK"):
                continue
            for vertex, p in enumerate(obj["points"]):
                dx=left+p[0]*w/iw-px
                dy=top+p[1]*h/ih-py
                distance=dx**2+dy**2
                if distance<=12**2:
                    candidate=(distance,index!=self.selected_index,index,vertex)
                    if best is None or candidate<best:best=candidate
        if best is None:
            return False
        _,_,index,vertex=best
        self.objectSelected.emit(index)
        if self.selected_index != index:
            self.set_overlay(self.overlay_mode, index)
        self.vertex_index = vertex
        self._magnetic_drag_context=self._magnetic_drag_edge=None
        self._vertex_drag = (QPointF(point), self.objects[index]["id"], vertex, button)
        self.pendingChanged.emit()
        self.update()
        return True

    def mousePressEvent(self, event):
        if self.pointer_capture_active():
            return
        if event.button() == Qt.MouseButton.RightButton and not self.image.isNull():
            if self.iste_seed_request is not None:
                self.iste_seed_request=None
                self.pendingChanged.emit()
                event.accept()
                return
            if (not self.edit_block_reason and not self.pending and not self.stroke
                    and self.tool_mode == "MOVE" and self.image_rect().contains(event.position())):
                if not self.select_vertex_for_drag(event.position(), event.button()):
                    self.vertex_index = -1
                    self.update()
            event.accept()
            return
        if (event.button()==Qt.MouseButton.MiddleButton or
                (self._space_down and event.button()==Qt.MouseButton.LeftButton)) and not self.image.isNull() and not self.stroke:
            self._pan_start = event.position()
            self._pan_button=event.button()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return
        if event.button() != Qt.MouseButton.LeftButton or self.image.isNull():
            return
        rect = self.image_rect()
        point = event.position()
        if not rect.contains(point):
            frame=self.selected_obb_frame() if self.tool_mode=="OBB" else None
            if frame is None or self._obb_hit(frame,point)!="ROTATE":return
        if self.edit_block_reason:
            self.editBlocked.emit(self.edit_block_reason)
            return
        if self.overlay_mode in DERIVED_OVERLAYS:
            self.editBlocked.emit("Производное представление: только просмотр. Выберите инструмент или режим контуров.")
            return
        if self.landmarks is not None:
            self._start_keypoint(point)
            event.accept()
            return
        if self.iste_seed_request is not None:
            callback=self.iste_seed_request
            self.iste_seed_request=None
            if not rect.contains(point):return
            try:
                canonical=self.canonical_point(point)
                callback([min(self.image.width()-1,int(canonical[0])),
                          min(self.image.height()-1,int(canonical[1]))])
            except Exception as exc:
                self.editBlocked.emit(str(exc))
            event.accept()
            return
        if self.tool_mode in {"DRAW", "BOX", "ELLIPSE", "FREEHAND", "OBB", "BRUSH", "AI_POS", "AI_NEG", "AI_BOX"} and self.category not in self.categories:
            self.editBlocked.emit("Выберите доступный класс объекта")
            return
        if self.list_polygon_edit is False and self.tool_mode in {"MOVE", "INSERT", "DELETE"}:
            self.editBlocked.emit("Дважды щёлкните по полигону в списке объектов или повторно выберите инструмент редактирования.")
            return
        if self.tool_mode in {"MOVE", "INSERT", "DELETE"} and (not self.overlays_visible or self.overlay_mode in {"MASK", "DIFF", "ALL_MASKS"}|DERIVED_OVERLAYS):
            self.editBlocked.emit("Включите разметку и выберите режим отображения контуров.")
            return
        if self.object_protected(self.selected_index) and self.tool_mode in {"MOVE","INSERT","DELETE","BRUSH","ERASER"}:
            self.editBlocked.emit("Объект скрыт или заблокирован")
            return
        if self.tool_mode in {"BRUSH","ERASER"} and self.mask_output_awaits_save(self.selected_index):
            self.editBlocked.emit("Сохраните результат операции с маской или отмените его (Undo).")
            return
        canonical = self.canonical_point(point)
        try:
            if self.tool_mode in {"AI_POS","AI_NEG","AI_BOX"}:
                if self.tool_mode=="AI_BOX":
                    if self.ai_corner is None:
                        self.ai_corner=canonical;self.ai_box=None
                    else:
                        x,y=self.ai_corner;u,v=canonical
                        self.ai_corner=None
                        if x==u or y==v:
                            self.ai_box=None
                            self.ai_preview=QImage()
                            self.promptChanged.emit()
                            raise ValueError("Empty AI box")
                        self.ai_box=(min(x,u),min(y,v),max(x,u),max(y,v))
                else:
                    if len(self.ai_points)>=256: raise ValueError("Too many AI points")
                    self.ai_points.append((min(canonical[0],self.image.width()-1),
                                           min(canonical[1],self.image.height()-1),
                                           int(self.tool_mode=="AI_POS")))
                self.ai_preview=QImage()
                self.promptChanged.emit()
            elif self.tool_mode in {"BRUSH", "ERASER"}:
                self.stroke = [canonical]
            elif self.tool_mode == "MOVE":
                # Left drag on a handle; retain the existing two-click move
                # when a selected handle is followed by a click away from handles.
                if self.select_vertex_for_drag(point, event.button()):
                    event.accept()
                    return
                if self.list_polygon_edit is True:
                    edge = self.edge_projection(point)
                    self.edge_hint = None
                    if edge is not None:
                        self.insert_vertex(*edge)
                        return
                    obj = self.editable_object()
                    polygon = QPolygonF([self.map_point(p) for p in obj["points"]])
                    if polygon.containsPoint(point, Qt.FillRule.OddEvenFill):
                        self.translation = (canonical, obj["id"], copy.deepcopy(obj["points"]))
                        self.vertex_index = -1
                        self.pendingChanged.emit()
                    return
                if self.vertex_index >= 0:
                    self.move_vertex(self.vertex_index, canonical)
                else:
                    self.editBlocked.emit("Выберите вершину на контуре")
            elif self.tool_mode == "INSERT":
                self.insert_edge_midpoint(self.nearest_edge(point))
            elif self.tool_mode == "DELETE":
                self.delete_vertex(self.nearest_vertex(point))
            elif self.tool_mode in ("ELLIPSE","FREEHAND","OBB"):
                self._box_press(point)
                event.accept()
                return
            elif self.tool_mode == "BOX":
                # Keep the legacy second-corner validation and error callback.
                if self.professional_box and self.shape_tools_enabled and not (self.local_shapes and self.pending):
                    self._box_press(point)
                    event.accept()
                    return
                if not self.pending:
                    self._pending_redo.clear()
                    self.pending = [canonical]
                else:
                    x0, y0 = self.pending[0]
                    x1, y1 = canonical
                    self.pending = [[min(x0,x1), min(y0,y1)], [max(x0,x1), min(y0,y1)],
                                    [max(x0,x1), max(y0,y1)], [min(x0,x1), max(y0,y1)]]
                    try:
                        self.finish_polygon()
                    except Exception:
                        self.pending = [[x0, y0]]
                        raise
            elif self.tool_mode == "DRAW":
                # Clicking the starting handle closes the ring without duplicating it.
                if self.pending:
                    delta = self.map_point(self.pending[0]) - point
                    if delta.x()**2 + delta.y()**2 <= 8**2 and len(self.pending) >= 3:
                        self.finish_polygon()
                        return
                    if canonical in self.pending:
                        self.editBlocked.emit("Эта вершина уже существует")
                        return
                self._pending_redo.clear()
                self.pending.append(canonical)
            else:
                self.editBlocked.emit("Неизвестный инструмент")
                return
            self.pendingChanged.emit()
            self.update()
        except Exception as exc:
            if self.editFailed is not None:
                self.editFailed(exc)

    def finish_polygon(self):
        if self.edit_block_reason:
            raise ValueError(self.edit_block_reason)
        if self.pointer_capture_active() or self.tool_mode not in {"DRAW", "BOX"}:
            raise ValueError("Завершите текущий жест и выберите инструмент создания полигона.")
        if self.professional_box and self.tool_mode=="BOX":
            from backend.studio.cv2d_geometry import rectangle_bounds
            if rectangle_bounds({"points":self.pending},{"intent":"AXIS_ALIGNED_BOUND","sourceTool":"BOX"},
                                 self.image.width(),self.image.height()) is None:
                raise ValueError("BOX: требуется прямоугольник из четырёх углов.")
        candidate = {"id": str(uuid.uuid4()), "categoryId": self.category, "points": self.pending}
        checked = validate_objects([candidate], self.image.width(), self.image.height(),self.categories)
        if len(self.objects) >= 200:
            raise ValueError("Максимум 200 объектов на изображении")
        intent=None
        if self.intent_enabled or (self.shape_tools_enabled and self.tool_mode=="BOX"):
            intent={checked[0]["id"]:{"intent":"REGION_CONTOUR" if self.tool_mode=="DRAW"
                                      else "AXIS_ALIGNED_BOUND","sourceTool":self.tool_mode}}
        self._commit_shape(self.objects+checked,intent_updates=intent,iste_tool=self.tool_mode)
        self.pending = []
        self.changed.emit()
        self.pendingChanged.emit()
        if self.tool_mode == "DRAW":
            self.polygonFinished.emit()
        self.update()

    def cancel_pending(self):
        self.iste_seed_request=None
        self._lasso_timer.stop()
        self._box_gesture=self._box_preview=None
        self.translation = self.translation_preview = self.edge_hint = None
        self.preview_error = ""
        self._vertex_drag = self._drag_preview = None
        self._magnetic_drag_context=self._magnetic_drag_edge=None
        self.vertex_index = -1
        self.pending = []
        self._pending_redo.clear()
        self.stroke = []
        self.pendingChanged.emit()
        self.update()


class StatusLabel(QLabel):
    """Keep the full operation message available when chrome is compact."""
    def setText(self,text):
        super().setText(text)
        self.setToolTip(text)
        self.setAccessibleDescription(text)


class StudioWindow(QMainWindow):
    def __init__(self, studio: Studio = None, *, keypoint=None):
        super().__init__()
        self.keypoint_panel=None
        self._keypoint_disabled=[]
        if keypoint is not None:
            if studio is not None:raise ValueError("KEYPOINT_STUDIO_CONTEXT")
            # The normal mutable workspace is intentionally not opened in R9.
            from desktop.keypoint_editor import KeypointPanel
            self._job=None
            self.setWindowTitle("Annotation Studio — Keypoints · R9")
            self.resize(1280,800);self.setMinimumSize(980,640)
            root=QWidget();layout=QVBoxLayout(root)
            header=QHBoxLayout();header.addWidget(QLabel("Keypoints · R9"));header.addStretch()
            self.theme_choice=QComboBox()
            self.theme_choice.addItem("Тёмная","dark");self.theme_choice.addItem("Светлая","light")
            self._ui_settings=QSettings("MLFactory","AnnotationStudio")
            self.theme_choice.setCurrentIndex(0 if self._ui_settings.value("editor/theme","dark")=="dark" else 1)
            self.theme_choice.currentIndexChanged.connect(self.apply_theme)
            header.addWidget(self.theme_choice);layout.addLayout(header)
            self.keypoint_panel=KeypointPanel(self,*keypoint)
            self.canvas=self.keypoint_panel.canvas
            layout.addWidget(self.keypoint_panel,1);self.setCentralWidget(root)
            self.apply_theme(persist=False)
            return
        if studio is None:raise ValueError("STUDIO_CONTEXT")
        self.studio = studio
        self.asset = None
        self.dirty = False
        self._switching = False
        self._asset_selection_timer = QTimer(self)
        self._asset_selection_timer.setSingleShot(True)
        self._asset_selection_timer.timeout.connect(self._apply_asset_selection)
        self._job = None
        self._job_done = None
        self._derived_refresh_pending=False
        self._derived_timer=QTimer(self)
        self._derived_timer.setSingleShot(True)
        self._derived_timer.timeout.connect(self._refresh_derived_overlay)
        self._derived_authority_timer=QTimer(self)
        self._derived_authority_timer.setInterval(2000)
        self._derived_authority_timer.timeout.connect(self._check_derived_authority)
        self.sam=SamProcess()
        self.ai_proposal=None
        self.ai_refine=None
        self._ai_epoch=0
        self._ai_proposal_context=None
        self._ai_timer=QTimer(self)
        self._ai_timer.setSingleShot(True)
        self._ai_timer.setInterval(180)
        self._ai_timer.timeout.connect(self.run_smart_click)
        self.setWindowTitle("ML Factory Annotation Studio — MOCK")
        self.resize(1420, 880)
        self.setMinimumSize(980, 640)
        self.setAcceptDrops(True)
        self._build_ui()
        self.refresh_assets()
        if self.asset_list.count():
            # Initial material admission must not be driven by a synchronous
            # QListWidget selection signal while QMainWindow is constructing.
            # Load once, then mirror the selection with signals blocked.
            initial = self.asset_list.item(0)
            initial_id = initial.data(Qt.ItemDataRole.UserRole)
            self.load_asset(initial_id)
            blocked = self.asset_list.blockSignals(True)
            try:
                self.asset_list.setCurrentRow(0)
            finally:
                self.asset_list.blockSignals(blocked)
        interrupted = self.studio.interrupted_job_count()
        if interrupted:
            self.status.setText(f"Непроверенных прерванных заданий: {interrupted}. Проверьте результаты перед повтором.")

    def _build_ui(self):
        root = QWidget()
        self.setCentralWidget(root)
        layout = QVBoxLayout(root)
        self.editor_root_layout=layout
        self.editor_root_widget=root
        layout.setContentsMargins(4,4,4,4)
        layout.setSpacing(3)
        self.editor_header=QWidget()
        header = QHBoxLayout(self.editor_header)
        header.setContentsMargins(0,0,0,0)
        header.setSpacing(4)
        self.editor_header_layout=header
        title = QLabel("Annotation Studio")
        title.setObjectName("title")
        badge = QLabel("MOCK · ЛОКАЛЬНО")
        badge.setObjectName("badge")
        header.addWidget(title)
        header.addStretch()
        header.addWidget(badge)
        self.theme_choice=QComboBox()
        self.theme_choice.addItem("Тёмная","dark")
        self.theme_choice.addItem("Светлая","light")
        self._ui_settings=QSettings("MLFactory","AnnotationStudio")
        self.theme_choice.setCurrentIndex(0 if self._ui_settings.value("editor/theme","dark")=="dark" else 1)
        self.theme_choice.currentIndexChanged.connect(self.apply_theme)
        header.addWidget(self.theme_choice)
        self.keypoints_toggle=QPushButton("Keypoints…")
        self.keypoints_toggle.setObjectName("keypoints_studio_toggle")
        self.keypoints_toggle.setToolTip("Выбрать схему Keypoints или открыть сохранённую разметку")
        self.keypoints_toggle.clicked.connect(self.toggle_keypoints)
        header.addWidget(self.keypoints_toggle)
        self.mock_augmentation_btn=QPushButton("Аугментация · MOCK")
        self.mock_augmentation_btn.setObjectName("mock_augmentation_entry")
        self.mock_augmentation_btn.clicked.connect(self.open_augmentation)
        header.addWidget(self.mock_augmentation_btn)
        self.materials_btn=QPushButton("Материалы")
        self.materials_btn.setCheckable(True)
        self.materials_btn.setChecked(True)
        self.materials_btn.setToolTip("Показать или скрыть список материалов и импорт")
        self.materials_btn.toggled.connect(self.set_materials_visible)
        icon_button(self.materials_btn,"materials")
        header.addWidget(self.materials_btn)
        self.inspector_btn=QPushButton("Инспектор")
        self.inspector_btn.setCheckable(True)
        self.inspector_btn.setChecked(True)
        self.inspector_btn.setToolTip("Показать или скрыть свойства объектов и AI")
        self.inspector_btn.toggled.connect(self.set_inspector_visible)
        icon_button(self.inspector_btn,"inspector")
        header.addWidget(self.inspector_btn)
        self.focus_btn=QPushButton("Фокус")
        self.focus_btn.setCheckable(True)
        self.focus_btn.setToolTip("Скрыть боковые панели (F11); повторное нажатие возвращает их")
        self.focus_btn.toggled.connect(self.set_focus_mode)
        icon_button(self.focus_btn,"focus")
        header.addWidget(self.focus_btn)
        layout.addWidget(self.editor_header)
        splitter = QSplitter()
        self.splitter = splitter
        splitter.setChildrenCollapsible(False)
        layout.addWidget(splitter, 1)
        left = QFrame()
        self.left_panel=left
        left.setObjectName("panel")
        left_l = QVBoxLayout(left)
        left_l.setContentsMargins(5,5,5,5);left_l.setSpacing(4)
        left_l.addWidget(self._heading("Изображения"))
        upload = QPushButton("+ Фото")
        upload.setObjectName("import_button")
        upload.clicked.connect(self.import_dialog)
        icon_button(upload,"photo",primary=True)
        intake_tools=QHBoxLayout()
        intake_tools.setSpacing(3)
        intake_tools.addWidget(upload)
        left_l.addLayout(intake_tools)
        self.video_btn = QPushButton("+ Видео")
        self.video_btn.setObjectName("video_import_button")
        self.video_btn.clicked.connect(self.video_dialog)
        icon_button(self.video_btn,"video")
        intake_tools.addWidget(self.video_btn)
        self.prepare_btn=QPushButton("Подготовить фото")
        self.prepare_btn.clicked.connect(self.prepare_dialog)
        icon_button(self.prepare_btn,"crop")
        preparation_tools=QHBoxLayout()
        preparation_tools.setSpacing(3)
        preparation_tools.addWidget(self.prepare_btn)
        left_l.addLayout(preparation_tools)
        self.tiles_btn=QPushButton("Tiling…")
        self.tiles_btn.setObjectName("prepare_tiles")
        self.tiles_btn.clicked.connect(self.tiles_dialog)
        icon_button(self.tiles_btn,"tiles")
        preparation_tools.addWidget(self.tiles_btn)
        self.coco_import_btn=QPushButton("Импорт COCO…")
        self.coco_import_btn.clicked.connect(self.coco_import_dialog)
        icon_button(self.coco_import_btn,"import")
        preparation_tools.addWidget(self.coco_import_btn)
        tip = QLabel("PNG/JPEG · MP4/MOV/AVI")
        tip.setToolTip("PNG/JPEG · MP4/MOV H.264 · AVI MJPEG. Можно перетащить файл в окно.")
        tip.setObjectName("muted")
        tip.setWordWrap(True)
        left_l.addWidget(tip)
        self.asset_search = QLineEdit()
        self.asset_search.setObjectName("asset_search")
        self.asset_search.setAccessibleName("Поиск материалов")
        self.asset_search.setPlaceholderText("Поиск материалов…")
        self.asset_search.setClearButtonEnabled(True)
        self.asset_search.setToolTip("Поиск по имени; текущий материал остаётся видимым")
        left_l.addWidget(self.asset_search)
        self.asset_list = QListWidget()
        self.asset_list.setObjectName("asset_list")
        self.asset_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.asset_list.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.asset_list.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Expanding)
        self.asset_list.currentItemChanged.connect(self.asset_selected)
        left_l.addWidget(self.asset_list, 1)
        self.asset_search.textChanged.connect(self.filter_materials)
        self.discard_derivative_btn=QPushButton("Убрать фото из списка")
        self.discard_derivative_btn.setObjectName("discard_derivative_photo")
        self.discard_derivative_btn.setEnabled(False)
        self.discard_derivative_btn.setAccessibleName("Убрать выбранное фото из рабочего списка")
        self.discard_derivative_btn.clicked.connect(self.discard_derivative_photo)
        left_l.addWidget(self.discard_derivative_btn)
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        self.summary.setObjectName("muted")
        left_l.addWidget(self.summary)
        splitter.addWidget(left)

        center = QFrame()
        center.setObjectName("panel")
        center_l = QVBoxLayout(center)
        self.editor_center_layout=center_l
        center_l.setContentsMargins(2,2,2,2);center_l.setSpacing(2)
        self.image_title = QLabel("Изображение")
        self.image_title.setObjectName("section_title")
        image_header=QHBoxLayout()
        image_header.setSpacing(6)
        self.image_title.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Preferred)
        image_header.addWidget(self.image_title,1)
        self.image_meta = StatusLabel()
        self.image_meta.setObjectName("muted")
        self.image_meta.setWordWrap(True)
        image_header.addWidget(self.image_meta,2)
        self.image_meta.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Preferred)
        self.editor_image_header_layout=image_header
        center_l.addLayout(image_header)
        self.canvas = Canvas()
        self.canvas.changed.connect(self.on_canvas_changed)
        self.canvas.ellipseRequested.connect(self._create_ellipse)
        self.canvas.freehandRequested.connect(self._create_freehand)
        self.canvas.editFailed = self.show_error
        self.canvas.pendingChanged.connect(self.update_state)
        self.canvas.pendingChanged.connect(self._queue_derived_overlay)
        self.canvas.promptChanged.connect(self.ai_prompt_changed)
        self.canvas.polygonFinished.connect(self.on_polygon_finished)
        canvas_row=QHBoxLayout()
        self.editor_canvas_row=canvas_row
        canvas_row.setSpacing(4)
        self.tool_rail=QWidget()
        self.tool_rail.setObjectName("tool_rail")
        self.tool_rail.setSizePolicy(QSizePolicy.Policy.Fixed,QSizePolicy.Policy.Expanding)
        self.rail_layout=QVBoxLayout(self.tool_rail)
        self.rail_layout.setContentsMargins(0,0,0,0)
        self.rail_layout.setSpacing(3)
        # Keep the single icon rail, but allow the expanded toolkit to fit
        # the existing small-window layout without shrinking hit targets.
        self.tool_rail_scroll=None
        if self.canvas.ellipse_enabled or self.canvas.freehand_enabled or self.canvas.obb_enabled:
            scroll=QScrollArea()
            scroll.setObjectName("tool_rail_scroll")
            scroll.setFrameShape(QFrame.Shape.NoFrame)
            scroll.setWidgetResizable(True)
            scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
            scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            scroll.setSizePolicy(QSizePolicy.Policy.Fixed,QSizePolicy.Policy.Ignored)
            scroll.setFixedWidth(BUTTON_SIZE+scroll.verticalScrollBar().sizeHint().width())
            scroll.setWidget(self.tool_rail)
            self.tool_rail_scroll=scroll
            canvas_row.addWidget(scroll)
        else:
            canvas_row.addWidget(self.tool_rail)
        canvas_row.addWidget(self.canvas,1)
        center_l.addLayout(canvas_row,1)
        view_tools = QHBoxLayout()
        self.editor_view_layout=view_tools
        self.overlay = QComboBox()
        self.overlay.setObjectName("overlay_mode")
        self.overlay.addItem("Контуры", "POLYGON")
        self.overlay.addItem("Маска объекта", "MASK")
        self.overlay.addItem("Контуры + маска", "COMBINED")
        self.overlay.addItem("Все маски", "ALL_MASKS")
        self.overlay.addItem("Различия", "DIFF")
        # Expose derived views by default; existing workspace admission remains authoritative.
        if os.environ.get("MLF_DEV_DERIVED_VIEWS","1")=="1":
            for label,mode in (("AABB","AABB"),("OBB","OBB"),
                               ("AABB + OBB","AABB_OBB"),("Semantic Map","SEMANTIC_MAP")):
                self.overlay.addItem(label,mode)
        self.overlay.setToolTip("Различия: красный — контур, голубой — маска")
        self.overlay.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.overlay.setMinimumContentsLength(12)
        self.overlay.currentIndexChanged.connect(self.refresh_overlay)
        view_tools.addWidget(self.overlay)
        self.zoom_out_btn = QPushButton("Уменьшить")
        icon_button(self.zoom_out_btn,"zoom-out",label="Уменьшить масштаб")
        self.zoom_out_btn.clicked.connect(lambda: self.canvas.zoom_by(1/1.2))
        view_tools.addWidget(self.zoom_out_btn)
        self.zoom_in_btn = QPushButton("Увеличить")
        icon_button(self.zoom_in_btn,"zoom-in",label="Увеличить масштаб")
        self.zoom_in_btn.clicked.connect(lambda: self.canvas.zoom_by(1.2))
        view_tools.addWidget(self.zoom_in_btn)
        self.fit_view_btn = QPushButton("Вписать")
        self.fit_view_btn.setToolTip("По размеру окна (F)")
        self.fit_view_btn.clicked.connect(self.canvas.reset_view)
        icon_button(self.fit_view_btn,"fit")
        view_tools.addWidget(self.fit_view_btn)
        coordinates=QPushButton("XY")
        coordinates.setCheckable(True)
        coordinates.toggled.connect(lambda checked:(setattr(self.canvas,"show_coordinates",checked),self.canvas.update()))
        icon_button(coordinates,"xy",label="Координаты XY")
        view_tools.addWidget(coordinates)
        visual=view_tools
        self.show_overlays=QCheckBox("Разметка")
        self.show_overlays.setChecked(True)
        self.show_overlays.toggled.connect(self.set_annotation_visibility)
        visual.addWidget(self.show_overlays)
        visual.addSpacing(8)
        self.fill_label=QLabel("Заливка")
        visual.addWidget(self.fill_label)
        self.mask_strength=QSlider(Qt.Orientation.Horizontal)
        self.mask_strength.setRange(0,100);self.mask_strength.setValue(100)
        self.mask_strength.setAccessibleName("Интенсивность заливки")
        self.mask_strength.setMinimumWidth(56)
        self.mask_strength.setToolTip("Интенсивность заливки относительно стандартной; контуры и подсказки сохраняются")
        self.mask_strength.valueChanged.connect(lambda v:(setattr(self.canvas,"overlay_strength",v),self.canvas.update()))
        visual.addWidget(self.mask_strength,1)
        self.ai_actions=QHBoxLayout()
        self.edit_actions=QHBoxLayout()
        self.ai_actions.setSpacing(3);self.edit_actions.setSpacing(3)
        actions=QHBoxLayout()
        self.editor_actions_layout=actions
        actions.setSpacing(4)
        actions.addLayout(self.ai_actions)
        actions.addLayout(self.edit_actions)
        # The two action groups use the full editor width, not the narrow
        # center column between side panels.
        self.editor_toolbar=QWidget()
        self.editor_toolbar_layout=QHBoxLayout(self.editor_toolbar)
        self.editor_toolbar_layout.setContentsMargins(0,0,0,0)
        self.editor_toolbar_layout.setSpacing(4)
        self.editor_toolbar_layout.addLayout(view_tools,1)
        self.editor_toolbar_layout.addLayout(actions)
        layout.addWidget(self.editor_toolbar)
        # Keep the shortcut reference without consuming a wrapped row.
        hint="Колесо — масштаб · Space + мышь — панорама · Enter — принять · Esc — отмена · ЛКМ/ПКМ в режиме вершин — перетащить · P — полигон"
        self.tool_rail.setToolTip(hint)
        self.canvas.setAccessibleDescription(hint)
        splitter.addWidget(center)

        right = QFrame()
        self.right_panel=right
        right.setObjectName("panel")
        controls = QVBoxLayout(right)
        controls.setContentsMargins(5,5,5,5);controls.setSpacing(4)
        self.inspector_tabs = QTabWidget()
        self.inspector_tabs.setObjectName("inspector_tabs")
        self.editor_common_bar=QWidget()
        self._normal_common_max_height=self.editor_common_bar.maximumHeight()
        common=QHBoxLayout(self.editor_common_bar)
        self.editor_common_layout=common
        common.setContentsMargins(0,0,0,0)
        common.setSpacing(4)
        # Keep task-critical selectors outside the collapsible inspector.
        # The splitter owns worker enable/disable; no action bypasses that guard.
        center_l.insertWidget(0,self.editor_common_bar)
        controls.addWidget(self.inspector_tabs, 1)

        def inspector_page(title):
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            # Keep an emergency scrollbar for pathological font metrics;
            # the normal inspector must fit without horizontal scrolling.
            scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
            content = QWidget()
            column = QVBoxLayout(content)
            scroll.setWidget(content)
            self.inspector_tabs.addTab(scroll, title)
            return column

        right_l = inspector_page("Объекты")
        right_l.addWidget(self._heading("1  Разметка"))
        self.category_label=QLabel("Класс")
        common.addWidget(self.category_label)
        self.category = QComboBox()
        self.category.setObjectName("category")
        self.category.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.category.setMinimumContentsLength(14)
        self.category.setAccessibleName("Класс")
        self.refresh_categories()
        self.category.currentIndexChanged.connect(self.category_changed)
        common.addWidget(self.category,1)
        self.project_category_picker = QPushButton("Найти класс в классификаторе")
        self.project_category_picker.clicked.connect(self.choose_project_category)
        self.project_category_picker.setEnabled(self.asset is not None and self._pinned_taxonomy is not None)
        right_l.addWidget(self.project_category_picker)
        add_category=QPushButton("Добавить класс")
        add_category.clicked.connect(self.add_category)
        right_l.addWidget(add_category)
        self.tool = QComboBox()
        self.tool.setObjectName("geometry_tool")
        for label, mode in [("Новый полигон", "DRAW"), ("Переместить вершину (ЛКМ/ПКМ или 2 клика)", "MOVE"),
                            ("Вставить вершину в середину ребра", "INSERT"), ("Удалить вершину", "DELETE"),
                            ("Прямоугольник (2 угла / drag)" if self.canvas.professional_box else "Прямоугольник (2 угла)", "BOX"), ("Кисть маски", "BRUSH"),
                            ("Ластик маски", "ERASER"), ("SAM + точка","AI_POS"), ("SAM − точка","AI_NEG"), ("SAM box (2 угла)","AI_BOX")]:
            self.tool.addItem(label, mode)
        if self.canvas.ellipse_enabled:
            self.tool.addItem("Эллипс / окружность (Shift)","ELLIPSE")
        if self.canvas.freehand_enabled:
            self.tool.addItem("Свободный контур / Lasso","FREEHAND")
        if self.canvas.obb_enabled:
            self.tool.addItem("Поворотный прямоугольник · OBB (Shift 15°)","OBB")
        self.tool.currentIndexChanged.connect(self.change_tool)
        # The rail is the visible selector; retain the single underlying combo model.
        common.addWidget(self.tool)
        self.tool.hide()
        self.tool_buttons={}
        self.tool_labels={}
        tools=[("DRAW","Полигон","P"),("BOX","Бокс","R"),("MOVE","Вершина","M"),("INSERT","Вставить","I"),("DELETE","Удалить","D"),("BRUSH","Кисть","B"),("ERASER","Ластик","E"),("AI_POS","AI +","A"),("AI_NEG","AI −","S"),("AI_BOX","AI box","G")]
        if self.canvas.ellipse_enabled:tools.insert(2,("ELLIPSE","Эллипс","C"))
        if self.canvas.freehand_enabled:tools.insert(3 if self.canvas.ellipse_enabled else 2,("FREEHAND","Лассо","L"))
        if self.canvas.obb_enabled:tools.insert(2+int(self.canvas.ellipse_enabled)+int(self.canvas.freehand_enabled),("OBB","OBB","O"))
        for code,label,key in tools:
            button=QToolButton(self.tool_rail)
            button.setText(label);button.setCheckable(True)
            tooltip=self.tool.itemText(self.tool.findData(code))+(f" ({key})" if key else "")
            if code in {"AI_POS", "AI_NEG"}:
                polarity="положительную" if code=="AI_POS" else "отрицательную"
                tooltip+=f": кликните по объекту, чтобы поставить {polarity} AI-точку. Масштаб меняют нижние кнопки с лупой."
            button.setToolTip(tooltip)
            icon_button(button,code,label=self.tool.itemText(self.tool.findData(code)))
            button.setSizePolicy(QSizePolicy.Policy.Expanding,QSizePolicy.Policy.Fixed)
            button.clicked.connect(lambda checked=False,c=code:self.select_tool(c))
            self.rail_layout.addWidget(button);self.tool_buttons[code]=button
            self.tool_labels[code]=(label,key)
            if key:self.editor_shortcut(key,lambda c=code:self.select_tool(c))
        self.midpoints_btn = QToolButton(self.tool_rail)
        self.midpoints_btn.setObjectName("insert_all_midpoints")
        self.midpoints_btn.setToolTip("Добавить вершины в середины всех рёбер выбранного полигона")
        icon_button(self.midpoints_btn,"MIDPOINTS",label="Добавить вершины на всех рёбрах")
        self.midpoints_btn.setSizePolicy(QSizePolicy.Policy.Expanding,QSizePolicy.Policy.Fixed)
        self.midpoints_btn.setEnabled(False)
        self.midpoints_btn.clicked.connect(self.insert_all_midpoints)
        self.rail_layout.insertWidget(self.rail_layout.indexOf(self.tool_buttons["INSERT"])+1,self.midpoints_btn)
        self.contour_ai_btn = QToolButton(self.tool_rail)
        self.contour_ai_btn.setObjectName("ai_refine_polygon")
        self.contour_ai_btn.setToolTip("AI: уточнить вершины по границе маски выбранной модели")
        icon_button(self.contour_ai_btn,"ai",label="AI: уточнить контур полигона")
        self.contour_ai_btn.setEnabled(False)
        self.contour_ai_btn.clicked.connect(self.refine_polygon_ai)
        self.rail_layout.insertWidget(self.rail_layout.indexOf(self.midpoints_btn)+1,self.contour_ai_btn)
        self.contour_contrast_btn = QToolButton(self.tool_rail)
        self.contour_contrast_btn.setObjectName("contrast_refine_polygon")
        self.contour_contrast_btn.setToolTip("Контрастный контур: к центру / от центра / в обе стороны (без весов)")
        icon_button(self.contour_contrast_btn,"RADIAL",label="Контрастный контур (без весов)")
        self.contour_contrast_btn.setEnabled(False)
        self.contour_contrast_btn.clicked.connect(self.refine_polygon_contrast)
        self.rail_layout.insertWidget(self.rail_layout.indexOf(self.contour_ai_btn)+1,self.contour_contrast_btn)
        self.tool_rail.setFixedWidth(BUTTON_SIZE)
        self.rail_layout.addStretch()
        if self.tool_rail_scroll is not None:
            self.tool_rail.setMinimumHeight(self.rail_layout.minimumSize().height())
        self.sync_tools()
        self.brush_size = QSpinBox()
        self.brush_size.setRange(1, 100)
        self.brush_size.setValue(8)
        self.brush_size.setSuffix(" px")
        self.brush_size.valueChanged.connect(self.brush_size_changed)
        right_l.addWidget(self.brush_size)
        self.finish = QPushButton("Завершить полигон")
        self.finish.setObjectName("finish_button")
        self.finish.clicked.connect(self.finish_polygon)
        self.finish.setText("Полигон")
        self.finish.setToolTip("Завершить полигон")
        icon_button(self.finish,"finish",label="Завершить полигон")
        self.edit_actions.addWidget(self.finish)
        self.pending_label = QLabel()
        self.pending_label.setObjectName("muted")
        right_l.addWidget(self.pending_label)
        self.object_list = AnnotationObjectList()
        self.object_list.setObjectName("object_list")
        self.object_list.setMaximumHeight(120)
        self.object_list.currentRowChanged.connect(self.refresh_overlay)
        self.object_list.itemPressed.connect(self.select_list_polygon)
        self.object_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.object_list.customContextMenuRequested.connect(self.object_menu)
        self.object_list.setToolTip("Двойной клик — вершины; правый клик — видимость, блокировка, фокус и лупа")
        self.object_list.itemDoubleClicked.connect(self.edit_list_polygon)
        self.canvas.objectSelected.connect(self.object_list.setCurrentRow)
        right_l.addWidget(self.object_list)
        self.object_context=QLabel("Выберите объект для просмотра свойств")
        self.object_context.setObjectName("object_context_summary")
        self.object_context.setAccessibleName("Свойства выбранного объекта")
        self.object_context.setWordWrap(True)
        right_l.addWidget(self.object_context)
        if self.canvas.professional_box:
            self.box_info=QLabel()
            self.box_info.setObjectName("rectangle_inspector")
            self.box_info.setWordWrap(True)
            self.box_info.setVisible(False)
            right_l.addWidget(self.box_info)
        if self.canvas.obb_enabled:
            self.obb_info=QLabel()
            self.obb_info.setObjectName("obb_inspector")
            self.obb_info.setWordWrap(True)
            self.obb_info.setVisible(False)
            right_l.addWidget(self.obb_info)
        self.derived_details=QPushButton("Semantic Map · классы / конфликт…")
        self.derived_details.setObjectName("derived_details")
        self.derived_details.clicked.connect(self._show_derived_details)
        self.derived_details.hide()
        right_l.addWidget(self.derived_details)
        history = QHBoxLayout()
        self.undo_btn = QPushButton("Undo")
        self.redo_btn = QPushButton("Redo")
        self.undo_btn.setToolTip("Отменить изменение")
        self.redo_btn.setToolTip("Повторить изменение")
        self.undo_btn.clicked.connect(lambda: self.history_action(self.canvas.undo))
        self.redo_btn.clicked.connect(lambda: self.history_action(self.canvas.redo))
        icon_button(self.undo_btn,"undo",label="Отменить изменение")
        icon_button(self.redo_btn,"redo",label="Повторить изменение")
        history.addWidget(self.undo_btn)
        history.addWidget(self.redo_btn)
        self.edit_actions.addLayout(history)
        self.remove_btn = QPushButton("Удалить выбранный объект")
        self.remove_btn.clicked.connect(self.remove_object)
        object_actions = QHBoxLayout()
        object_actions.setSpacing(3)
        icon_button(self.remove_btn,"trash")
        object_actions.addWidget(self.remove_btn)
        self.postprocess_btn=QPushButton("Постобработка маски…")
        self.postprocess_btn.setObjectName("mask_postprocess")
        self.postprocess_btn.clicked.connect(self.postprocess_mask)
        icon_button(self.postprocess_btn,"contour")
        object_actions.addWidget(self.postprocess_btn)
        self.separate_btn=QPushButton("Разделить экземпляры…")
        self.separate_btn.clicked.connect(self.separate_instances)
        icon_button(self.separate_btn,"split")
        object_actions.addWidget(self.separate_btn)
        self.mask_history_btn=QPushButton("История операций маски…")
        self.mask_history_btn.clicked.connect(self.mask_history)
        icon_button(self.mask_history_btn,"history")
        object_actions.addWidget(self.mask_history_btn)
        self.reclassify_btn = QPushButton("Изменить класс объекта")
        self.reclassify_btn.clicked.connect(self.reclassify_object)
        icon_button(self.reclassify_btn,"tag")
        object_actions.addWidget(self.reclassify_btn)
        object_actions.addStretch()
        right_l.addLayout(object_actions)
        self.save_btn = QPushButton("Сохранить черновик")
        self.save_btn.setObjectName("save_button")
        self.save_btn.clicked.connect(self.save)
        self.save_btn.setText("Сохранить")
        icon_button(self.save_btn,"save",label="Сохранить черновик",primary=True)
        self.edit_actions.addWidget(self.save_btn)
        self.negative_btn = QPushButton("Нет целевых объектов")
        self.negative_btn.setToolTip("Явное подтверждение отрицательного примера; требуется дополнительная проверка")
        self.negative_btn.clicked.connect(self.mark_negative)
        controls.addWidget(self.negative_btn)
        self.approve_btn = QPushButton("Подтвердить локально")
        self.approve_btn.setObjectName("approve_button")
        self.approve_btn.clicked.connect(self.approve)
        controls.addWidget(self.approve_btn)
        self.sara_review_btn=QPushButton("Новые области SARA")
        self.sara_review_btn.setCheckable(True)
        self.sara_review_btn.setToolTip("Янтарная область: пиксели вне базовой ROI. Не маска объектов.")
        self.sara_review_btn.toggled.connect(self.toggle_sara_area)
        self.sara_review_btn.hide()
        controls.addWidget(self.sara_review_btn)
        right_l.addStretch()
        right_l = inspector_page("AI")
        right_l.addWidget(self._heading("Segmentation CPU"))
        self.ai_model=QComboBox()
        onnx_only=os.environ.get("MLF_ONNX_ONLY")=="1"
        model_labels={"tiny":"Hiera Tiny","small":"Hiera Small",
            "sam21-tiny-onnx-fp32":"SAM Tiny ONNX (candidate)",
            "sam21-small-onnx-fp32":"SAM Small ONNX (candidate)",
            "grabcut":"GrabCut (без весов)",
            "efficientsam-fp32":"EfficientSAM FP32 (experimental)"}
        models = desktop_engine_ids(onnx_only=onnx_only)
        if int8_reference_enabled():
            models = (*models, "efficientsam-int8")
            model_labels["efficientsam-int8"] = "EfficientSAM INT8 (retired reference only)"
        # Isolated reference workflow only; never expose Torch MobileSAM in ONNX-only builds.
        if not onnx_only and os.environ.get("MLF_MOBILESAM_REFERENCE") == "1":
            models = (*models, "mobilesam")
            model_labels["mobilesam"] = "MobileSAM (legacy reference only)"
        for model in models:
            self.ai_model.addItem(model_labels[model],model)
        self.ai_model.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.ai_model.setMinimumContentsLength(14)
        self.ai_model.setAccessibleName("Модель AI")
        self.ai_model.currentIndexChanged.connect(self.clear_ai)
        common.addWidget(self.ai_model,1)
        self.ai_smart_click=QCheckBox("Smart Click · автоматически предложить маску")
        self.ai_smart_click.setObjectName("ai_smart_click")
        self.ai_smart_click.setToolTip("После точки или завершённого прямоугольника запускает выбранную CPU-модель. Маска только предварительная; принятие вручную.")
        self.ai_smart_click.toggled.connect(self.smart_click_toggled)
        self.ai_roi=QCheckBox("Локальный ROI по AI box")
        self.ai_roi.setToolTip("Обрабатывает фрагмент с полями; маска возвращается в исходные координаты. Без скрытого уточнения.")
        self.ai_roi.toggled.connect(self.clear_ai)
        right_l.addWidget(self.ai_roi)
        self.ai_roi_evidence=None
        self.ai_smart_click.setText("Smart Click")
        common.addWidget(self.ai_smart_click)
        self.ai_weights=QPushButton("Проверить локальные веса")
        self.ai_weights.clicked.connect(self.check_ai_weights)
        model_actions = QHBoxLayout()
        model_actions.setSpacing(3)
        icon_button(self.ai_weights,"verify")
        model_actions.addWidget(self.ai_weights)
        self.ai_info=QLabel();self.ai_info.setWordWrap(True);right_l.addWidget(self.ai_info)
        self.ai_install=QPushButton("Скачать проверенные веса…")
        self.ai_install.clicked.connect(self.install_ai_weights)
        icon_button(self.ai_install,"download")
        model_actions.addWidget(self.ai_install)
        self.ai_import=QPushButton("Импортировать локальные веса…")
        self.ai_import.clicked.connect(lambda:self.install_ai_weights(local=True))
        icon_button(self.ai_import,"import")
        model_actions.addWidget(self.ai_import)
        self.ai_remove=QPushButton("Удалить проверенные веса…")
        self.ai_remove.clicked.connect(self.remove_ai_weights)
        icon_button(self.ai_remove,"trash")
        model_actions.addWidget(self.ai_remove)
        model_actions.addStretch()
        right_l.addLayout(model_actions)
        self.ai_run=QPushButton("Предложить / уточнить маску")
        self.ai_run.setText("AI")
        self.ai_run.setToolTip("Предложить / уточнить AI-маску")
        icon_button(self.ai_run,"ai",label="Предложить / уточнить AI-маску")
        self.ai_run.clicked.connect(self.run_ai);self.ai_actions.addWidget(self.ai_run)
        self.ai_accept=QPushButton("Принять AI-маску в черновик")
        self.ai_accept.setText("Принять AI")
        self.ai_accept.setToolTip("Принять AI-маску в черновик")
        self.ai_accept.setObjectName("ai_accept_button")
        icon_button(self.ai_accept,"mask-accept",label="Принять AI-маску в черновик",primary=True)
        self.ai_accept.clicked.connect(self.accept_ai);self.ai_actions.addWidget(self.ai_accept)
        self.ai_reject=QPushButton("Сбросить AI-предложение и точки")
        self.ai_reject.setText("Сброс")
        self.ai_reject.setToolTip("Сброс AI-предложения и точек")
        icon_button(self.ai_reject,"reset",label="Сбросить AI-предложение и точки")
        self.ai_reject.clicked.connect(self.clear_ai);self.ai_actions.addWidget(self.ai_reject)
        smart_contour_ui.install(self,right_l)
        local_note = QLabel("Подтверждение тестовое, выполняется в Mock и не является решением сервера.")
        local_note.setWordWrap(True)
        local_note.setObjectName("muted")
        right_l.addWidget(local_note)
        right_l.addStretch()
        if concept_ui.enabled():
            concept_ui.install(self,inspector_page("Concept"))
        right_l = inspector_page("AUG")
        right_l.addWidget(self._heading("Source-Aware ROI Augmentation"))
        self.augment_btn = QPushButton("Source-Aware ROI Augmentation")
        self.augment_btn.setObjectName("augment_button")
        self.augment_btn.clicked.connect(self.open_augmentation)
        right_l.addWidget(self.augment_btn)
        aug_note = QLabel("Извлечение из оригинала с фиксированной размерностью и проверкой сохранности объектов.")
        aug_note.setWordWrap(True)
        aug_note.setObjectName("muted")
        right_l.addWidget(aug_note)
        sara_note = QLabel("Сначала подготовьте вырезку 1:1 из оригинала, разметьте и подтвердите её. "
                           "Повороты и фотометрические вариации — только SARA; результаты требуют проверки.")
        sara_note.setWordWrap(True)
        sara_note.setObjectName("muted")
        right_l.addWidget(sara_note)
        right_l.addStretch()
        right_l = inspector_page("Сервис")
        right_l.addWidget(self._heading("3  Результат"))
        self.export_btn = QPushButton("Экспортировать COCO")
        self.export_btn.setObjectName("export_button")
        self.export_btn.clicked.connect(self.export)
        right_l.addWidget(self.export_btn)
        self.submit_btn = QPushButton("Имитировать отправку")
        self.submit_btn.setObjectName("submit_button")
        self.submit_btn.clicked.connect(self.submit)
        right_l.addWidget(self.submit_btn)
        self.image_quality_btn=QPushButton("Качество изображения…")
        self.image_quality_btn.clicked.connect(self.image_quality_report);right_l.addWidget(self.image_quality_btn)
        self.dataset_stats_btn=QPushButton("Статистика локальных данных…")
        self.dataset_stats_btn.clicked.connect(self.local_dataset_statistics);right_l.addWidget(self.dataset_stats_btn)
        backup = QPushButton("Резервная копия workspace")
        backup.clicked.connect(self.backup)
        right_l.addWidget(backup)
        mirror = QPushButton("Проверить / восстановить копии объектов")
        mirror.clicked.connect(self.mirror_workspace)
        right_l.addWidget(mirror)
        export_note = QLabel("В архив входят только подтверждённые изображения. Все данные — TRAIN; отдельной оценки модели здесь нет.")
        export_note.setWordWrap(True)
        export_note.setObjectName("muted")
        right_l.addWidget(export_note)
        right_l.addStretch()
        splitter.addWidget(right)
        splitter.setStretchFactor(0,0);splitter.setStretchFactor(1,1);splitter.setStretchFactor(2,0)
        splitter.setSizes([160, 980, 240])
        # Persist only user-adjusted, non-focus proportions; no hidden-panel zeros.
        self._workspace_default_sizes_pending=True
        stored=self._ui_settings.value("editor/workspace_splitter_sizes")
        if isinstance(stored,(list,tuple)) and len(stored)==3:
            try:
                sizes=[int(value) for value in stored]
                if sizes[0]>=120 and sizes[1]>=300 and sizes[2]>=180:
                    splitter.setSizes(sizes)
                    self._workspace_default_sizes_pending=False
            except (TypeError,ValueError):
                pass
        splitter.installEventFilter(self)
        splitter.splitterMoved.connect(self._remember_workspace_splitter)
        self.status = StatusLabel("Готово")
        self.status.setText("Готово")
        self.status.setObjectName("status")
        self._disabled_action_feedback = DisabledActionFeedback(self, self.disabled_action_hint, self.status)
        self.canvas.editBlocked.connect(self.status.setText)
        self.status.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Preferred)
        self.editor_status_layout=QHBoxLayout()
        self.editor_status_layout.setContentsMargins(0,0,0,0)
        self.editor_status_layout.addWidget(self.status)
        image_header.addLayout(self.editor_status_layout,2)
        job_bar = QHBoxLayout()
        self.job_progress = QProgressBar()
        self.job_progress.setRange(0, 0)
        self.job_progress.hide()
        self.job_cancel = QPushButton("Отменить операцию")
        self.job_cancel.hide()
        self.job_cancel.clicked.connect(self.cancel_job)
        job_bar.addWidget(self.job_progress, 1)
        job_bar.addWidget(self.job_cancel)
        layout.addLayout(job_bar)
        self.editor_shortcut("Escape",self.cancel_editor_action)
        self.editor_shortcut("Return",self.confirm_editor_action)
        self.editor_shortcut("Enter",self.confirm_editor_action)
        self.editor_shortcut(QKeySequence.StandardKey.Undo,lambda:self.undo_btn.click() if self.undo_btn.isEnabled() else None)
        self.editor_shortcut(QKeySequence.StandardKey.Redo,lambda:self.redo_btn.click() if self.redo_btn.isEnabled() else None)
        self.editor_shortcut(QKeySequence.StandardKey.Save,lambda:self.save_btn.click() if self.save_btn.isEnabled() else None)
        self.editor_shortcut("F",self.canvas.reset_view)
        self.editor_shortcut("Left",lambda:self.step_asset(-1))
        self.editor_shortcut("Right",lambda:self.step_asset(1))
        self.editor_shortcut("F11",self.focus_btn.click)
        self.apply_theme(persist=False)

    def editor_shortcut(self,key,action):
        # Canvas-only: never consume text-entry or modal dialog keystrokes.
        shortcut=QShortcut(QKeySequence(key),self.canvas)
        shortcut.setContext(Qt.ShortcutContext.WidgetShortcut)
        shortcut.setAutoRepeat(False)
        shortcut.activated.connect(lambda:action() if self._job is None and self.canvas.isEnabled() and self.canvas.isVisible() else None)

    def apply_theme(self,*_,persist=True):
        theme=self.theme_choice.currentData()
        self.setStyleSheet(studio_style(theme))
        if hasattr(self,"image_meta"):
            # Dirty/saved/revision text must never resize the drawing viewport
            # mid-gesture. Reserve two native text lines; full text remains
            # available through the tooltip and accessible description.
            self.image_meta.ensurePolished()
            self.image_meta.setFixedHeight(2*self.image_meta.fontMetrics().lineSpacing())
        refresh_icons(self,theme)
        self._compact_material_controls()
        self._compact_geometry_inspectors()
        if self.keypoint_panel is not None:self.keypoint_panel.compact_inspector()
        # The MOCK shell and focus mode reparent existing editor controls.
        # Keep disabled-action guidance bound to the current window tree.
        if hasattr(self,"_disabled_action_feedback"):
            self._disabled_action_feedback.watch_controls()
        if persist: self._ui_settings.setValue("editor/theme",theme)

    @staticmethod
    def _compact_action_caption(control):
        # Keep the actual label separate from visual line breaks. A caller
        # setting a new button caption replaces it; repeated theme reflow
        # must not insert spaces into a word split by the native line breaker.
        if control.text()==control.property("compactActionRendered"):
            return control.property("compactActionCaption")
        return " ".join(control.text().split())

    def _compact_text_action(self,control,line_budget=200,padding=16):
        caption=self._compact_action_caption(control)
        previous=control.property("compactActionCaption")
        metrics=control.fontMetrics()
        # Qt's native line breaker prefers word boundaries but also fits
        # unbroken tokens (e.g. a wide fallback-font word on macOS). Use
        # the actual device/font and UTF-16 offsets returned by QTextLine.
        layout=QTextLayout(caption,control.font(),control)
        option=QTextOption()
        option.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        layout.setTextOption(option)
        encoded=caption.encode("utf-16-le")
        lines=[]
        layout.beginLayout()
        while (line:=layout.createLine()).isValid():
            line.setLineWidth(line_budget)
            start=line.textStart()*2
            end=start+line.textLength()*2
            lines.append(encoded[start:end].decode("utf-16-le").rstrip())
        layout.endLayout()
        if not lines:lines=[""]
        wrapped="\n".join(lines)
        control.setProperty("compactActionCaption",caption)
        control.setProperty("compactActionRendered",wrapped)
        # Preserve an explicit, more descriptive accessibility label.
        # Otherwise expose the complete caption without intra-word breaks.
        if not control.accessibleName() or control.accessibleName()==previous:
            control.setAccessibleName(caption)
        if control.text()!=wrapped:
            control.setText(wrapped)
        policy=control.sizePolicy()
        policy.setHorizontalPolicy(QSizePolicy.Policy.Ignored)
        control.setSizePolicy(policy)
        control.setMinimumWidth(max(metrics.horizontalAdvance(line) for line in lines)+padding)
        control.setMinimumHeight(metrics.lineSpacing()*len(lines)+10)

    def _compact_material_controls(self):
        # Standalone R9 Keypoints has no material splitter at all; its
        # normal theme application must remain available.
        panel=getattr(self,"left_panel",None)
        if panel is None:
            return
        for control in panel.findChildren(QWidget,options=Qt.FindChildOption.FindDirectChildrenOnly):
            if isinstance(control,QPushButton) and control.text():
                self._compact_text_action(control)
                continue
            if isinstance(control,QLineEdit):
                width=120
            elif isinstance(control,QLabel):
                width=0 if control.wordWrap() else control.fontMetrics().horizontalAdvance(control.text())+12
            else:
                continue
            policy=control.sizePolicy()
            policy.setHorizontalPolicy(QSizePolicy.Policy.Ignored)
            control.setSizePolicy(policy)
            control.setMinimumWidth(width)

    def _compact_scroll_inspector(self,scroll,minimum_width):
        # One width contract for the actual vertical scroll view. Native
        # font sizes, widget hints and the scroll bar must not push controls
        # outside its visible horizontal bounds.
        scroll.setMinimumWidth(minimum_width)
        content=scroll.widget()
        content.layout().setContentsMargins(6,6,6,6)
        content.layout().setSpacing(4)
        margins=content.layout().contentsMargins()
        scrollbar=scroll.style().pixelMetric(QStyle.PixelMetric.PM_ScrollBarExtent,None,scroll)
        available=minimum_width-2*scroll.frameWidth()-scrollbar-margins.left()-margins.right()
        for control in content.findChildren(QWidget,options=Qt.FindChildOption.FindDirectChildrenOnly):
            if isinstance(control,QPushButton) and control.text():
                self._compact_text_action(control,min(240,available-16))
            elif isinstance(control,QCheckBox):
                style=control.style()
                padding=style.pixelMetric(QStyle.PixelMetric.PM_IndicatorWidth,None,control)+style.pixelMetric(QStyle.PixelMetric.PM_CheckBoxLabelSpacing,None,control)+12
                self._compact_text_action(control,min(240,available-padding),padding=padding)
            elif isinstance(control,(QLabel,QComboBox,QLineEdit,QAbstractSpinBox)):
                policy=control.sizePolicy()
                policy.setHorizontalPolicy(QSizePolicy.Policy.Ignored)
                control.setSizePolicy(policy)
                if isinstance(control,QLabel):
                    control.setWordWrap(True)
                    control.setMinimumWidth(0)
                else:
                    control.setMinimumWidth(120)

    def _compact_geometry_inspectors(self):
        tabs=getattr(self,"inspector_tabs",None)
        if tabs is None:return  # Standalone Keypoints owns only its scroll view.
        keypoint_scroll=getattr(self.keypoint_panel,"inspector",None)
        for index in range(tabs.count()):
            scroll=tabs.widget(index)
            if isinstance(scroll,QScrollArea) and scroll is not keypoint_scroll:
                self._compact_scroll_inspector(scroll,220)
        # These actions are outside the scroll tabs, on the same side pane.
        for control in self.right_panel.findChildren(QPushButton,options=Qt.FindChildOption.FindDirectChildrenOnly):
            if control.text():self._compact_text_action(control)

    def select_tool(self,code):
        if self._job is None and self.tool.isEnabled() and not self.canvas.geometry_gesture_active():
            index = self.tool.findData(code)
            if index<0 or (code in VERSIONED_TOOLS and not self.canvas.shape_tools_enabled):
                self.status.setText(self.canvas.shape_reason if index>=0 else "Инструмент отключён в конфигурации.")
                self.sync_tools()
                return
            if index == self.tool.currentIndex():
                self.change_tool()
            else:
                self.tool.setCurrentIndex(index)
        self.sync_tools()
        if self.tool_rail_scroll is not None and self.tool.currentData() in self.tool_buttons:
            self.tool_rail_scroll.ensureWidgetVisible(self.tool_buttons[self.tool.currentData()],0,0)
        if self.canvas.isVisible(): self.canvas.setFocus()

    def sync_tools(self):
        # Describe the effective workspace capability, not the process flag.
        box_label=("Прямоугольник (2 угла / drag)" if self.canvas.professional_box
                   and self.canvas.shape_tools_enabled else "Прямоугольник (2 угла)")
        index=self.tool.findData("BOX")
        if index>=0 and self.tool.itemText(index)!=box_label:
            self.tool.setItemText(index,box_label)
        box=self.tool_buttons.get("BOX")
        if box is not None:
            box.setAccessibleName(box_label)
            box.setToolTip(box_label+" (R)"+(" — v7 сохраняет полигон без ручек изменения размера." if self.canvas.local_shapes else ""))
        for code,button in self.tool_buttons.items():
            button.setChecked(code==self.tool.currentData())
            allowed=code not in VERSIONED_TOOLS or self.canvas.shape_tools_enabled
            button.setEnabled(self.tool.isEnabled() and self._job is None and allowed)
            if code in VERSIONED_TOOLS:
                label,key=self.tool_labels[code]
                tip=self.tool.itemText(self.tool.findData(code))+f" ({key})"
                if not button.isEnabled() and hasattr(self,"_disabled_action_feedback"):
                    tip+=" — "+(self.disabled_action_hint(button) or self.canvas.shape_reason)
                elif self.canvas.local_shapes:
                    tip+=" — v7 сохраняет контур или маску."
                    if code=="OBB":tip+=" Поворот доступен до сохранения."
                button.setToolTip(tip)

    def eventFilter(self,watched,event):
        if watched is getattr(self,"splitter",None) and event.type()==QEvent.Type.Show:
            self._apply_default_workspace_splitter()
        return super().eventFilter(watched,event)

    def _apply_default_workspace_splitter(self):
        # The splitter's construction geometry is platform/style-dependent,
        # especially before the editor is reparented into the MOCK shell.
        # Use the existing default side widths once at the visible layout;
        # preserve the real minimum hints and all stored/user-adjusted sizes.
        if not self._workspace_default_sizes_pending or self.focus_btn.isChecked():
            return
        self._workspace_default_sizes_pending=False
        left=max(160,self.left_panel.minimumSizeHint().width())
        right=max(240,self.right_panel.minimumSizeHint().width())
        material=self.materials_btn.isChecked()
        inspector=self.inspector_btn.isChecked()
        handles=int(material)+int(inspector)
        center=self.splitter.contentsRect().width()-handles*self.splitter.handleWidth()
        center-=left if material else 0
        center-=right if inspector else 0
        self.splitter.setSizes([left,max(center,1),right])

    def _remember_workspace_splitter(self,*_):
        if self.focus_btn.isChecked() or not (self.left_panel.isVisible() and self.right_panel.isVisible()):
            return
        sizes=self.splitter.sizes()
        if len(sizes)==3 and sizes[0]>=120 and sizes[1]>=300 and sizes[2]>=180:
            self._workspace_default_sizes_pending=False
            self._ui_settings.setValue("editor/workspace_splitter_sizes",sizes)

    def set_materials_visible(self,enabled):
        if not self.focus_btn.isChecked():
            self.left_panel.setVisible(enabled)

    def set_inspector_visible(self,enabled):
        if not self.focus_btn.isChecked():
            self.right_panel.setVisible(enabled)

    def set_focus_mode(self,enabled):
        if enabled:
            self._normal_sizes=self.splitter.sizes()
            self.editor_header_layout.removeWidget(self.focus_btn)
            self.editor_common_layout.addWidget(self.focus_btn)
            self.editor_toolbar_layout.removeItem(self.editor_actions_layout)
            self.editor_actions_layout.setParent(None)
            self.editor_toolbar_layout.removeItem(self.editor_view_layout)
            self.editor_view_layout.setParent(None)
            self.editor_common_layout.addLayout(self.editor_actions_layout)
            self.editor_common_layout.addLayout(self.editor_view_layout,1)
            self.editor_image_header_layout.removeItem(self.editor_status_layout)
            self.editor_status_layout.setParent(None)
            self.editor_common_layout.addLayout(self.editor_status_layout,1)
            self.editor_toolbar.hide()
            self.category_label.hide()
            self.fill_label.hide()
            self._normal_selector_sizes={combo:(combo.minimumWidth(),QSizePolicy(combo.sizePolicy()))
                                         for combo in (self.category,self.ai_model,self.overlay)}
            for combo in (self.category,self.ai_model,self.overlay):
                combo.setMinimumContentsLength(6)
                # Long native font hints must share the compact row with
                # status feedback. The popup retains the complete choices.
                combo.setMinimumWidth(80)
                combo.setSizePolicy(QSizePolicy.Policy.Ignored,combo.sizePolicy().verticalPolicy())
            self.status.setMinimumWidth(96)
            self.editor_common_layout.setSpacing(2)
            # Use a single compact vertical rail rather than a second full-width row.
            self.tool_rail.setFixedWidth(BUTTON_SIZE)
            if self.tool_rail_scroll is not None:
                self.tool_rail_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
                self.tool_rail_scroll.setFixedWidth(BUTTON_SIZE)
            self.editor_canvas_row.setSpacing(0)
            self.editor_view_layout.setSpacing(2)
            self.editor_root_widget.setProperty("compactFocus",True)
            self.apply_theme(persist=False)
            self.editor_root_layout.setContentsMargins(0,0,0,0)
            self.editor_root_layout.setSpacing(0)
            self.editor_center_layout.setContentsMargins(0,0,0,0)
            self.editor_center_layout.setSpacing(0)
            self.editor_common_bar.setFixedHeight(48)
            self.focus_btn.show()
            if hasattr(self,"nav_toggle"):
                self._normal_nav_visible=self.nav_toggle.isChecked()
                self.nav_toggle.setChecked(False)
        else:
            self.editor_common_layout.removeWidget(self.focus_btn)
            self.editor_common_layout.removeItem(self.editor_actions_layout)
            self.editor_actions_layout.setParent(None)
            self.editor_common_layout.removeItem(self.editor_view_layout)
            self.editor_view_layout.setParent(None)
            self.editor_common_layout.removeItem(self.editor_status_layout)
            self.editor_status_layout.setParent(None)
            self.editor_toolbar_layout.addLayout(self.editor_view_layout,1)
            self.editor_toolbar_layout.addLayout(self.editor_actions_layout)
            self.editor_image_header_layout.addLayout(self.editor_status_layout,2)
            self.editor_toolbar.show()
            self.category_label.show()
            self.fill_label.show()
            self.category.setMinimumContentsLength(14)
            self.ai_model.setMinimumContentsLength(14)
            self.overlay.setMinimumContentsLength(12)
            for combo,(minimum,policy) in self._normal_selector_sizes.items():
                combo.setMinimumWidth(minimum)
                combo.setSizePolicy(policy)
            self.status.setMinimumWidth(0)
            self.editor_common_layout.setSpacing(4)
            self.editor_common_bar.setMinimumHeight(0)
            self.editor_common_bar.setMaximumHeight(self._normal_common_max_height)
            self.tool_rail.setFixedWidth(BUTTON_SIZE)
            if self.tool_rail_scroll is not None:
                self.tool_rail_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
                self.tool_rail_scroll.setFixedWidth(BUTTON_SIZE+self.tool_rail_scroll.verticalScrollBar().sizeHint().width())
            self.editor_canvas_row.setSpacing(4)
            self.editor_view_layout.setSpacing(-1)
            self.editor_root_widget.setProperty("compactFocus",False)
            self.apply_theme(persist=False)
            self.editor_root_layout.setContentsMargins(4,4,4,4)
            self.editor_root_layout.setSpacing(3)
            self.editor_center_layout.setContentsMargins(2,2,2,2)
            self.editor_center_layout.setSpacing(2)
            self.editor_header_layout.addWidget(self.focus_btn)
            self.focus_btn.show()
            if hasattr(self,"nav_toggle") and hasattr(self,"_normal_nav_visible"):
                self.nav_toggle.setChecked(self._normal_nav_visible)
        self.editor_header.setVisible(not enabled)
        self.image_title.setVisible(not enabled)
        self.image_meta.setVisible(not enabled)
        self.materials_btn.setEnabled(not enabled)
        self.left_panel.setVisible(not enabled and self.materials_btn.isChecked())
        self.inspector_btn.setEnabled(not enabled)
        self.right_panel.setVisible(not enabled and self.inspector_btn.isChecked())
        if not enabled and hasattr(self,"_normal_sizes"):
            self.splitter.setSizes(self._normal_sizes)
        if not enabled and self.splitter.isVisible():
            self._apply_default_workspace_splitter()
        if self.canvas.isVisible(): self.canvas.setFocus()

    def cancel_editor_action(self):
        if self.canvas.list_polygon_edit is True:
            self.canvas.list_polygon_edit = False
        self.canvas.cancel_pending()
        self.clear_ai()

    def confirm_editor_action(self):
        if self.finish.isEnabled(): self.finish.click()
        elif self.ai_accept.isEnabled(): self.ai_accept.click()

    def step_asset(self,delta):
        if self._job is not None or self.keypoint_panel is not None: return
        row=self.asset_list.currentRow()+delta
        if 0<=row<self.asset_list.count(): self.asset_list.setCurrentRow(row)


    def start_job(self, label, operation, on_success, *, cancellable=True):
        if self._job is not None:
            return
        if getattr(self,"_keypoint_bootstrap_active",False):return
        if self.keypoint_panel is not None:
            self.status.setText("Сначала закройте Keypoints R9.")
            return
        self.canvas.iste_seed_request=None
        self._ai_timer.stop()
        job = None
        try:
            job = StudioJob(operation, self, journal=self.studio, label=label)
            job.progress.connect(self.status.setText)
            job.finished.connect(self.finish_job)
            self._job, self._job_done = job, on_success
            self.splitter.setEnabled(False)
            self.editor_toolbar.setEnabled(False)
            self.setAcceptDrops(False)
            self.status.setText(label)
            self.job_progress.show()
            self.job_cancel.setEnabled(cancellable)
            self.job_cancel.show()
            job.start()
        except Exception as exc:
            if job is not None and job.isRunning():
                raise
            self._job = self._job_done = None
            self.job_progress.hide()
            self.job_cancel.hide()
            self.splitter.setEnabled(True)
            self.editor_toolbar.setEnabled(True)
            self.setAcceptDrops(True)
            if job is not None:
                job.deleteLater()
            self.update_state()
            self.show_error(exc)

    def cancel_job(self):
        if self._job is not None:
            accepted = self._job.control.cancel()
            self.job_cancel.setEnabled(False)
            self.status.setText("Запрошена отмена…" if accepted else "Публикация уже началась; ожидается результат")

    def finish_job(self):
        job, callback = self._job, self._job_done
        if job is None:
            return
        self._job = self._job_done = None
        self.job_progress.hide()
        self.job_cancel.hide()
        self.splitter.setEnabled(True)
        self.editor_toolbar.setEnabled(True)
        self.setAcceptDrops(True)
        try:
            if job.cancelled:
                if job.label == "SAM CPU…": self.ai_refine=None
                self.status.setText(job.error)
            elif job.error is not None:
                if job.label == "SAM CPU…": self.ai_refine=None
                self.show_error(job.error)
            else:
                callback(job.result)
        except Exception as exc:
            self.show_error(exc)
        finally:
            job.deleteLater()
            self.update_state()
            if self._derived_refresh_pending:
                self._queue_derived_overlay()

    @staticmethod
    def _heading(text):
        heading = QLabel(text)
        heading.setObjectName("section_title")
        return heading

    def show_error(self, error):
        raw = str(error)
        message = operation_error_text(error)
        self.status.setText(message)
        if message == raw:
            QMessageBox.warning(self, "Не удалось выполнить операцию", raw)
            return
        dialog = QMessageBox(self)
        dialog.setWindowTitle("Не удалось выполнить операцию")
        dialog.setIcon(QMessageBox.Icon.Warning)
        dialog.setTextFormat(Qt.TextFormat.PlainText)
        dialog.setText(message)
        dialog.setDetailedText(raw)
        dialog.setStandardButtons(QMessageBox.StandardButton.Ok)
        dialog.button(QMessageBox.StandardButton.Ok).setText("Закрыть")
        dialog.exec()

    def confirm_discard(self):
        if self.canvas.pointer_capture_active():
            return False
        if not (self.dirty or self.draft_changed()) and not self.canvas.has_unfinished_geometry():
            return True
        return QMessageBox.question(self, "Несохранённая разметка", "Есть несохранённые изменения. Отменить их?") == QMessageBox.StandardButton.Yes

    def refresh_assets(self, selected_id=None):
        selected_id = selected_id or (self.asset["id"] if self.asset else None)
        self._asset_selection_timer.stop()
        items = self.studio.list_asset_metadata()
        switching=self._switching
        self._switching = True
        blocked = self.asset_list.blockSignals(True)
        try:
            self.asset_list.clear()
            selected_row = -1
            for i, item in enumerate(items):
                status = "✓" if item["status"] == "APPROVED" else "○"
                name=item["name"]
                if item["kind"]=="AUGMENTED_IMAGE":
                    # The narrow list elides the long source filename: put the
                    # variant suffix first so operators can identify it.
                    suffix=name.rsplit(" · ",1)[-1]
                    if suffix!=name:name=f"{suffix} · {name}"
                row = QListWidgetItem(f"{status}  {name}")
                row.setToolTip(item["name"]+f" | {item['width']} × {item['height']} | rev {item['revision']}")
                row.setData(Qt.ItemDataRole.UserRole, item["id"])
                self.asset_list.addItem(row)
                if item["id"] == selected_id:
                    selected_row = i
            if selected_row >= 0:
                self.asset_list.setCurrentRow(selected_row)
        finally:
            self.asset_list.blockSignals(blocked)
            self._switching = switching
        self.filter_materials()
        approved = sum(item["status"] == "APPROVED" for item in items)
        self.summary.setText(f"Подтверждено: {approved}\nЧерновиков: {len(items) - approved}")
        self.update_state()

    def filter_materials(self):
        """Presentation-only search; never switch or discard an active draft."""
        query = self.asset_search.text().strip().casefold()
        active = self.asset_list.currentItem()
        for index in range(self.asset_list.count()):
            row = self.asset_list.item(index)
            row.setHidden(bool(query) and row is not active and query not in row.text().casefold())

    def asset_selected(self, current, previous):
        # Never rebuild the native item model inside its selection signal.
        # The owned timer coalesces rapid selections and dies with the window.
        if not self._switching and current is not None:
            self._asset_selection_timer.start(0)

    def _restore_asset_selection(self):
        active_id = self.asset["id"] if self.asset else None
        blocked = self.asset_list.blockSignals(True)
        try:
            row = next((i for i in range(self.asset_list.count())
                        if self.asset_list.item(i).data(Qt.ItemDataRole.UserRole)==active_id), -1)
            self.asset_list.setCurrentRow(row)
        finally:
            self.asset_list.blockSignals(blocked)
        self.filter_materials()

    def _apply_asset_selection(self):
        if self._switching:
            return
        if self.keypoint_panel is not None:
            self._restore_asset_selection()
            return
        current = self.asset_list.currentItem()
        if current is None:
            return
        identifier = current.data(Qt.ItemDataRole.UserRole)
        del current
        if self.asset and identifier == self.asset["id"]:
            self.filter_materials()
            return
        if self._job is not None or not self.confirm_discard():
            self._restore_asset_selection()
            return
        try:
            self.load_asset(identifier)
        except Exception as exc:
            self._restore_asset_selection()
            self.show_error(exc)

    def _read_geometry_state(self,asset):
        # Standalone editor has no project authority to verify saved intent.
        from backend.studio.db import transaction, workspace_schema_family
        with transaction(self.studio.db_path) as db:
            version=workspace_schema_family(db)
            if version in (8,9) and db.execute(
                "SELECT 1 FROM geometry_intent_evidence WHERE asset_id=? LIMIT 1",(asset["id"],)).fetchone():
                raise ValueError("Geometry Intent требует проектного редактора MOCK")
        return False,{},False,False,version,"Для Geometry Intent откройте проектный редактор."

    def load_asset(self, identifier):
        if getattr(self,"_keypoint_bootstrap_active",False):
            raise ValueError("KEYPOINT_BOOTSTRAP_ACTIVE: дождитесь окончания подготовки.")
        if self.keypoint_panel is not None:
            raise ValueError("KEYPOINT_STUDIO_CONTEXT_ACTIVE: сначала закройте Keypoints R9.")
        # Read and validate the new material before changing any editor authority.
        asset=self.studio.get_asset(identifier)
        image=QImage.fromData(self.studio.get_image(identifier),"PNG")
        if image.isNull() or (image.width(),image.height())!=(asset["width"],asset["height"]):
            raise ValueError("Не удалось показать изображение: некорректный PNG или размер")
        category_state=self._read_category_state(identifier)
        objects=copy.deepcopy(asset["objects"])
        intent_enabled,intent,intent_present,required,version,reason=self._read_geometry_state(asset)
        if any(o["categoryId"] not in category_state[2] for o in objects):
            raise ValueError("Категория объекта отсутствует в классификаторе материала")
        sara_visible=asset["kind"]=="AUGMENTED_IMAGE" and self.studio.sara_coverage_required(identifier)
        if self.studio.get_asset(identifier)!=asset:
            raise ValueError("Материал изменился во время загрузки; откройте его повторно")
        try:
            concept_ui.reset(self)
            smart_contour_ui.reset(self)
            self._ai_timer.stop()
            self._ai_epoch+=1
            self._ai_proposal_context=None
            self.ai_proposal=self.ai_refine=None
            same=self.asset is not None and self.asset["id"]==identifier and (self.asset["width"],self.asset["height"])==(asset["width"],asset["height"])
            view=(self.canvas.zoom,QPointF(self.canvas.pan)) if same else None
            selected=self.canvas.objects[self.object_list.currentRow()]["id"] if same and 0<=self.object_list.currentRow()<len(self.canvas.objects) else None
            flags = (set(self.canvas.hidden_objects), set(self.canvas.locked_objects)) if same else None
            # No nested Canvas update_state while material and geometry are replaced.
            blocked=self.canvas.blockSignals(True)
            try:
                self._apply_category_state(category_state)
                self.canvas._install_asset_image(image,objects)
                self.canvas.intent_enabled=intent_enabled
                self.canvas.iste_chain_required=required
                self.canvas.saved_intent_present=intent_present
                self.canvas.local_shapes=(version==7 and asset["status"]=="DRAFT"
                                          and asset["kind"]=="CANONICAL_IMAGE"
                                          and asset["operation"] in (None,"PREPARE"))
                self.canvas.shape_reason=reason
                if not self.canvas.shape_tools_enabled and self.canvas.tool_mode in VERSIONED_TOOLS:
                    self.canvas.set_tool("DRAW")
                    tool_blocked=self.tool.blockSignals(True)
                    try:self.tool.setCurrentIndex(self.tool.findData("DRAW"))
                    finally:self.tool.blockSignals(tool_blocked)
                self.canvas.saved_geometry_intent=copy.deepcopy(intent)
                self.canvas.geometry_intent=copy.deepcopy(intent)
                self.asset=asset
                self.dirty=False
                self.canvas.edit_block_reason=""
                self.canvas.setEnabled(True)
            finally:
                self.canvas.blockSignals(blocked)
            if flags is not None:
                existing = {o["id"] for o in self.canvas.objects}
                self.canvas.hidden_objects, self.canvas.locked_objects = (f & existing for f in flags)
            self.sara_review_btn.setChecked(False)
            self.sara_review_btn.setVisible(sara_visible)
            if view is not None:
                self.canvas.zoom,self.canvas.pan=view
                self.canvas.update()
            self.dirty = False
            self.refresh_object_list()
            if selected is not None:
                for index,obj in enumerate(self.canvas.objects):
                    if obj["id"]==selected:
                        self.object_list.setCurrentRow(index)
                        break
            self.refresh_assets(identifier)
            self.update_state()
        except Exception:
            self.reset_material_context("Не удалось переключить материал. Откройте его повторно.")
            raise

    def discard_derivative_photo(self):
        if not self.discard_derivative_btn.isEnabled() or self.asset is None or self._job is not None:
            return
        identifier,revision=self.asset["id"],self.asset["revision"]
        if self.dirty or self.canvas.has_unfinished_geometry():
            return
        context=self.saved_modal_context()
        derivative=self.asset["kind"]=="AUGMENTED_IMAGE"
        title="Убрать производное фото" if derivative else "Убрать загруженное фото"
        detail=("Оригинал и другие изображения сохранятся. Повторная генерация будет доступна."
                if derivative else "Исходные байты и история сохранятся в рабочей базе; место на диске не освободится.")
        if QMessageBox.question(self,title,
                f"Убрать из рабочего списка:\n{self.asset['name']}?\n\n{detail}",
                QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No)!=QMessageBox.StandardButton.Yes:
            return
        try:
            if not self.saved_modal_current(context):return
            if derivative:
                parent=self.studio.discard_derivative(identifier,revision)
            else:
                self.studio.discard_asset(identifier,revision)
                parent=None
        except Exception as exc:
            self.show_error(exc)
            self.update_state()
            return
        try:
            remaining=self.studio.list_assets_page(limit=1,metadata_only=True)["items"] if parent is None else None
            if parent is not None:
                self.load_asset(parent)
            elif remaining:
                self.load_asset(remaining[0]["id"])
            else:
                self.reset_material_context("Рабочий список пуст.")
                self.refresh_assets()
            self.status.setText("Фото убрано из рабочего списка; байты и история сохранены.")
        except Exception as exc:
            self.recover_published_asset("материал убран из списка",exc)

    def prepare_dialog(self):
        if self.asset is None or self._job is not None or self.asset["revision"]!=0 or self.dirty or self.canvas.has_unfinished_geometry():
            return
        identifier,revision=self.asset["id"],self.asset["revision"]
        context=self.saved_modal_context()
        studio=self.studio
        try:
            _,policy=studio.preparation_policy(identifier)
            dialog=PreparationDialog(self.studio.get_image(identifier),self,strict=self.studio.strict_standardization,
                                     target_sizes=None if policy is None else policy["targetSizes"])
            if not dialog.exec() or dialog.recipe is None:
                return
            if not self.saved_modal_current(context):return
            recipe,sha=dialog.recipe,dialog.preview_sha
            self.start_job("Подготовка изображения…",
                lambda control:studio.prepare_image(identifier,revision,recipe,before_commit=control.publish,preview_sha=sha),
                self.reload_published_asset)
        except Exception as exc:
            self.show_error(exc)

    def tiles_dialog(self):
        if (self.asset is None or self.asset["revision"]!=0 or self._job is not None or self.dirty
                or self.canvas.has_unfinished_geometry()):
            return
        try:
            from backend.studio.dimensionality import plan_tiles
            context=self.saved_modal_context()
            studio=self.studio
            identifier,revision=self.asset["id"],self.asset["revision"]
            size,ok=QInputDialog.getItem(self,"Tiling","Размер окна (px)",["512","640","1024"],0,False)
            if not ok:return
            size=int(size)
            overlap,ok=QInputDialog.getInt(self,"Tiling","Перекрытие (px)",size//4,0,size-1,1)
            if not ok:return
            if not self.saved_modal_current(context):return
            tiles=plan_tiles(context[1]["width"],context[1]["height"],size,overlap)
            if len(tiles)<2:raise ValueError("Изображение помещается в одно окно; используйте Crop")
            if QMessageBox.question(self,"Tiling",
                f"Создать {len(tiles)} неразмеченных фрагментов без resize? "
                f"Перекрытие не менее {overlap} px, общий source/group сохранён. "
                "Аннотируйте перекрывающиеся области согласно правилам проекта. "
                "Не используйте разные split для одного источника.")!=QMessageBox.StandardButton.Yes:return
            if not self.saved_modal_current(context):return
            def success(children):
                if self.reload_published_asset(children[0]):
                    self.status.setText(f"Tiling: создано {len(children)} фрагментов; исходник сохранён.")
            self.start_job("Tiling…",lambda control:studio.prepare_tiles(identifier,revision,size,overlap,
                 checkpoint=control.checkpoint,progress=control.progress,before_commit=control.publish),success)
        except Exception as exc:
            self.show_error(exc)

    def coco_import_dialog(self):
        from backend.studio.coco_import_preview import catalog,MAX_JSON
        from backend.studio.images import MAX_BYTES
        if (self.asset is None or self.asset["revision"]!=0 or self._job is not None
                or self.dirty or self.canvas.has_unfinished_geometry()
                or self.canvas.ai_points or self.canvas.ai_box or self.ai_proposal is not None):
            return
        identifier=self.asset["id"]
        context=self.saved_modal_context()
        studio=self.studio
        try:
            filename,_=QFileDialog.getOpenFileName(self,"Внешний COCO JSON","","COCO (*.json)")
            if not filename: return
            with Path(filename).open("rb") as f: raw=f.read(MAX_JSON+1)
            images,categories,anns=catalog(raw)
            choices={f"{key} · {row['file_name']} · {row['width']} × {row['height']}":key
                     for key,row in images.items() if (row["width"],row["height"])==
                     (context[1]["width"],context[1]["height"])}
            if not choices: raise ValueError("Нет изображения соответствующего размера")
            value,ok=QInputDialog.getItem(self,"COCO image","Выберите запись изображения",list(choices),0,False)
            if not ok: return
            image_id=choices[value]
            filename,_=QFileDialog.getOpenFileName(self,"Точный канонический PNG для выбранной записи","","PNG (*.png)")
            if not filename: return
            with Path(filename).open("rb") as f: reference=f.read(MAX_BYTES+1)
            if not self.saved_modal_current(context):return
            rows=studio.taxonomy_for(identifier)
            targets={f"{row['name']} [{row['id']}]":row["id"] for row in rows}
            mapping={}
            used=sorted({row["category_id"] for row in anns.values() if row["image_id"]==image_id})
            placeholder="— Выберите класс —"
            for key in used:
                value,ok=QInputDialog.getItem(self,"Сопоставление класса",
                    f"{categories[key]['name']} (COCO {key})",[placeholder,*targets],0,False)
                if not ok: return
                if value not in targets: raise ValueError("Требуется явное сопоставление каждого класса")
                mapping[key]=targets[value]
            if not self.saved_modal_current(context):return
            args=(identifier,0,raw,reference,image_id,mapping)
            def inspect(control):
                control.checkpoint()
                return studio.preview_coco_import(*args)
            def review(result):
                if not result["canCommit"]:
                    raise ValueError("Пустая разметка или detection-only: импорт не поддерживается")
                details="\n".join(f"{key} → {value}" for key,value in mapping.items())
                warnings="\n".join(f"{w['externalId']}: {w['code']} ({w['external']} → {w['canonical']})"
                                   for w in result["warnings"])
                dialog=QMessageBox(self)
                dialog.setObjectName("coco_import_confirmation")
                dialog.setWindowTitle("Подтверждение COCO")
                dialog.setTextFormat(Qt.TextFormat.PlainText)
                dialog.setText(f"Изображение: {result['fileName']}\nОбъектов: {len(result['objects'])}\n"
                               f"Предупреждений: {len(result['warnings'])}\n"
                               "Подтвердите соответствие выбранного COCO каноническому PNG. "
                               "Будет создан только локальный черновик, без утверждения.")
                dialog.setDetailedText(details+"\n"+warnings)
                dialog.setStandardButtons(QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No)
                dialog.setDefaultButton(QMessageBox.StandardButton.No)
                if dialog.exec()!=QMessageBox.StandardButton.Yes: return
                if not self.saved_modal_current(context):return
                self.start_job("Сохранение COCO…",
                    lambda control:studio.commit_coco_import(*args,result["previewSha256"],
                        confirmed=True,before_commit=control.publish),
                    self.reload_published_asset)
            self.start_job("Проверка COCO…",inspect,review)
        except Exception as exc:
            self.show_error(exc)

    def import_dialog(self):
        if self.keypoint_panel is not None: return
        context=smart_contour_ui.editor_context(self)
        filename, _ = QFileDialog.getOpenFileName(self, "Импорт изображения", "", "Изображения (*.png *.jpg *.jpeg)")
        if filename and self.import_context_current(context):
            self.import_path(Path(filename))

    def import_context_current(self,context):
        if (self.keypoint_panel is not None or self._job is not None or self.canvas.pointer_capture_active()
                or smart_contour_ui.editor_context(self)!=context):
            self.status.setText("Контекст импорта изменился. Операция отменена.")
            return False
        return True

    def import_path(self, path):
        if self.keypoint_panel is not None: return
        context=smart_contour_ui.editor_context(self)
        if self._job is not None or not self.confirm_discard() or not self.import_context_current(context):
            return
        studio=self.studio
        def operation(control):
            control.progress("Чтение и нормализация изображения…")
            return studio.import_file(path, before_commit=control.publish)
        def success(asset):
            if self.reload_published_asset(asset):
                self.status.setText("Изображение импортировано. Исходный файл сохранён отдельно.")
        self.start_job("Импорт…", operation, success)

    def video_dialog(self):
        if self.keypoint_panel is not None: return
        context=smart_contour_ui.editor_context(self)
        filename, _ = QFileDialog.getOpenFileName(self, "Импорт видео", "", "Видео (*.mp4 *.mov *.avi)")
        if filename and self.import_context_current(context):
            self.video_options(Path(filename))

    def video_options(self, path):
        if self.keypoint_panel is not None or self._job is not None:
            return
        context=smart_contour_ui.editor_context(self)
        interval, accepted = QInputDialog.getInt(
            self, "Интервал кадров", "Извлекать первый кадр не раньше каждой границы, секунд:",
            2, 1, 600, 1)
        if accepted and self.import_context_current(context):
            self.import_video_path(path, interval)

    def import_video_path(self, path, interval):
        if self.keypoint_panel is not None: return
        context=smart_contour_ui.editor_context(self)
        if self._job is not None or not self.confirm_discard() or not self.import_context_current(context):
            return
        studio=self.studio
        def operation(control):
            return studio.import_video(path, interval, checkpoint=control.checkpoint,
                                            progress=control.progress, before_commit=control.publish)
        def success(assets):
            if assets and self.reload_published_asset(assets[0]):
                self.status.setText(f"Видео сохранено локально. Извлечено кадров: {len(assets)}; проверьте разметку.")
        self.start_job("Импорт видео…", operation, success)

    def dragEnterEvent(self, event):
        if self.keypoint_panel is not None:
            event.ignore()
            return
        if event.mimeData().hasUrls() and len(event.mimeData().urls()) == 1 and event.mimeData().urls()[0].isLocalFile():
            event.acceptProposedAction()

    def dropEvent(self, event):
        if self.keypoint_panel is not None:
            event.ignore()
            return
        urls = event.mimeData().urls()
        if len(urls) == 1 and urls[0].isLocalFile():
            path = Path(urls[0].toLocalFile())
            if path.suffix.lower() in {".mp4", ".mov", ".avi"}:
                self.video_options(path)
            else:
                self.import_path(path)
            event.acceptProposedAction()

    def _read_category_state(self,identifier):
        rows=self.studio.taxonomy_for(identifier) if identifier is not None else self.studio.taxonomy()
        snapshot=self.studio.pinned_taxonomy_for(identifier) if identifier is not None else None
        pinned={c["categoryId"]:c for c in snapshot["categories"]} if snapshot else {}
        labels={row["id"]:row["name"] for row in rows}
        display={row["id"]:category_label(pinned[row["id"]]) if row["id"] in pinned else row["name"] for row in rows}
        colors={row["id"]:COLORS.get(row["id"],QColor.fromHsv((row["coco_id"]*137)%360,180,225)) for row in rows}
        return rows,snapshot,labels,display,colors

    def refresh_categories(self):
        self._apply_category_state(self._read_category_state(self.asset["id"] if self.asset else None))

    def _apply_category_state(self,state):
        self.canvas._derived_view=None
        self._derived_authority_timer.stop()
        self._update_derived_details()
        rows,self._pinned_taxonomy,labels,self.category_display,colors=state
        previous=self.category.currentData()
        self.canvas.categories=labels
        self.canvas.colors=colors
        if hasattr(self, "project_category_picker"):
            self.project_category_picker.setEnabled(self._pinned_taxonomy is not None)
        blocked=self.category.blockSignals(True)
        try:
            self.category.clear()
            for row in rows:
                self.category.addItem(self.category_display[row["id"]],row["id"])
                self.category.setItemData(self.category.count()-1, self.category_display[row["id"]], Qt.ItemDataRole.ToolTipRole)
            self.category.setCurrentIndex(max(0,self.category.findData(previous)))
            self.canvas.category=self.category.currentData()
        finally:
            self.category.blockSignals(blocked)
        self.category.setToolTip(self.category_display.get(self.category.currentData(),"Выберите класс"))

    def choose_project_category(self):
        if self.asset is None or self._pinned_taxonomy is None or self._job is not None:
            return
        dialog = CategoryPicker(self._pinned_taxonomy, self.category.currentData(), self)
        if dialog.exec():
            index = self.category.findData(dialog.selected_id)
            if index >= 0:
                self.category.setCurrentIndex(index)

    def add_category(self):
        if self.asset and self.studio.material_binding(self.asset["id"]) is not None:
            self.show_error("Классификатор проекта неизменяем; локальные классы не добавляются")
            return
        name,ok=QInputDialog.getText(self,"Новый класс","Название")
        if not ok: return
        group,ok=QInputDialog.getText(self,"Новый класс","Суперкласс",text="object")
        if not ok: return
        try:
            self.studio.add_category(name,group)
            self.refresh_categories()
            self.clear_ai()
        except Exception as exc:
            self.show_error(exc)

    def brush_size_changed(self,value):
        if self.canvas.stroke and self.canvas.brush_radius!=value:
            self.canvas.cancel_geometry_gesture()
        self.canvas.brush_radius=value
        self.canvas.update()

    def category_changed(self):
        if self.canvas.pointer_capture_active() and self.canvas.category!=self.category.currentData():
            self.canvas.cancel_geometry_gesture()
        self.category.setToolTip(self.category_display.get(self.category.currentData(),"Выберите класс"))
        self.clear_ai()
        self.canvas.category = self.category.currentData()
        self.canvas.update()
        self.update_state()

    def finish_polygon(self):
        if self._job is not None or not self.finish.isEnabled():
            return
        try:
            self.canvas.finish_polygon()
        except Exception as exc:
            self.show_error(exc)
        finally:
            if self.canvas.isVisible():
                self.canvas.setFocus()

    def on_polygon_finished(self):
        # A completed contour is no longer a drawing session. Start the next
        # contour explicitly via Polygon/P; preserve existing selected object.
        self.select_tool("MOVE")
        self.status.setText("Полигон завершён. ЛКМ/ПКМ: перетащить вершину. P: новый полигон.")


    def toggle_keypoints(self):
        """Switch the regular StudioWindow to a verified, isolated R9 editor."""
        if self.keypoint_panel is not None:
            self.leave_keypoints()
            return
        if self._job is not None or getattr(self,"_keypoint_bootstrap_active",False):
            self.status.setText("Keypoints: завершите текущую фоновую операцию.")
            return
        if self.asset is None:
            self.status.setText("Keypoints: выберите изображение.")
            return
        if (self.dirty or self.draft_changed() or self.canvas.has_unfinished_geometry()
                or self.canvas.pointer_capture_active()):
            self.status.setText("Keypoints: сначала сохраните или отмените изменения Geometry.")
            return

        # A queued material selection must not cross the modal R9 admission.
        if self._asset_selection_timer.isActive():
            self._asset_selection_timer.stop()
            self._restore_asset_selection()
        from desktop.keypoint_studio import KeypointContextDialog,studio_session,managed_context
        from desktop.keypoint_editor import KeypointPanel
        panel=context=None
        try:
            session=studio_session(self)
            key=(session.user_id,session.project_id) if session else None
            configured=bool(os.environ.get("MLF_KEYPOINT_ROOT") or getattr(self,"_keypoint_roots",{}).get(key))
            if session is not None and getattr(self,"authority",None) is not None and not configured:
                pin=managed_context(self,session,self.asset["id"])
                if pin is None:return
            else:
                context=KeypointContextDialog(self,self.asset["id"])
                if context.exec()!=QDialog.DialogCode.Accepted:return
                pin=context.context()
            panel=KeypointPanel(self,*pin)
            # Never silently co-edit a different legacy geometry/image authority.
            if getattr(panel,"anchor_objects",panel.canvas.objects)!=self.canvas.objects or panel.canvas.image!=self.canvas.image:
                raise ValueError("KEYPOINT_STUDIO_ASSET_MISMATCH: R9 image/geometry differs from current material")
        except Exception as exc:
            if panel is not None:
                panel.deleteLater()
            self.show_error(exc)
            return

        if getattr(context,"session",None) is not None:
            if not hasattr(self,"_keypoint_roots"):self._keypoint_roots={}
            self._keypoint_roots[(context.session.user_id,context.session.project_id)]=panel.root
        if self.focus_btn.isChecked():
            self.focus_btn.setChecked(False)
        if not self.inspector_btn.isChecked():
            self.inspector_btn.setChecked(True)
        panel.layout().removeWidget(panel.canvas)
        panel.layout().removeWidget(panel.inspector)
        self.editor_canvas_row.replaceWidget(self.canvas,panel.canvas)
        self.canvas.hide()
        panel.canvas.show()
        self.keypoint_tab=self.inspector_tabs.addTab(panel.inspector,"Keypoints · R9")
        self.inspector_tabs.setCurrentIndex(self.keypoint_tab)
        self.inspector_tabs.tabBar().setEnabled(False)
        self.keypoint_panel=panel
        self._keypoint_accept_drops=self.acceptDrops()
        self.setAcceptDrops(False)
        managed=getattr(panel,"managed_base",None) is not None
        self.keypoints_toggle.setText("Geometry · просмотр" if managed else "Вернуться к Geometry")
        if managed:self.keypoints_toggle.setToolTip("Вернуться к просмотру исходной геометрии; разметка сохраняется в Keypoints")
        self._set_keypoint_geometry_controls_enabled(False)
        if hasattr(panel,"augment"):panel._sync()
        panel.canvas.setFocus()
        self.status.setText("Keypoints · проверенная изолированная R9-ревизия; сохранение только через версионный R9-контракт.")

    def _set_keypoint_geometry_controls_enabled(self, enabled):
        """Prevent hidden Geometry actions from mutating legacy state in R9 mode."""
        if not enabled:
            visited=set()
            self._keypoint_disabled=[]
            self._keypoint_routed=[]
            def lock_layout(layout):
                for index in range(layout.count()):
                    item=layout.itemAt(index)
                    widget=item.widget()
                    if ((widget is self.save_btn and hasattr(self.keypoint_panel,"save"))
                            or (widget is not None and widget is getattr(self,"coco_preview_btn",None)
                                and hasattr(self.keypoint_panel,"coco_preview"))):
                        if id(widget) not in visited:
                            visited.add(id(widget))
                            self._keypoint_routed.append((widget,widget.isEnabled()))
                        continue  # common actions dispatch exclusively to active R9 editor
                    if widget is not None and id(widget) not in visited:
                        visited.add(id(widget))
                        self._keypoint_disabled.append((widget,widget.isEnabled()))
                        widget.setEnabled(False)
                    elif item.layout() is not None:
                        lock_layout(item.layout())
            for layout in (self.editor_common_layout,self.editor_view_layout,
                           self.editor_actions_layout):
                lock_layout(layout)
            for widget in (self.left_panel,self.tool_rail,self.materials_btn,
                           self.inspector_btn,self.focus_btn,self.mock_augmentation_btn):
                if widget is self.mock_augmentation_btn and hasattr(self.keypoint_panel,"augment"):
                    continue  # routed to the fenced R9 panel, never to legacy SARA
                if id(widget) not in visited:
                    visited.add(id(widget))
                    self._keypoint_disabled.append((widget,widget.isEnabled()))
                    widget.setEnabled(False)
        else:
            for widget,was_enabled in self._keypoint_disabled:
                widget.setEnabled(was_enabled)
            self._keypoint_disabled.clear()
            for widget,was_enabled in self._keypoint_routed:
                widget.setEnabled(was_enabled)
            self._keypoint_routed.clear()

    def leave_keypoints(self):
        """Return to the intact Geometry canvas, with an explicit dirty guard."""
        panel=self.keypoint_panel
        if panel is None:
            return True
        managed=getattr(panel,"managed_base",None) is not None
        if not panel.confirm_close():
            return False
        if hasattr(panel,"session") and hasattr(self,"_keypoint_roots"):
            key=(panel.session.user_id,panel.session.project_id)
            if key in self._keypoint_roots:self._keypoint_roots[key]=panel.root
        panel.canvas.cancel_geometry_gesture()
        self.editor_canvas_row.replaceWidget(panel.canvas,self.canvas)
        panel.canvas.hide()
        self.inspector_tabs.removeTab(self.keypoint_tab)
        self.inspector_tabs.tabBar().setEnabled(True)
        self.inspector_tabs.setCurrentIndex(0)
        self.keypoint_panel=None
        self.setAcceptDrops(self._keypoint_accept_drops)
        self.keypoints_toggle.setText("Keypoints…")
        self._set_keypoint_geometry_controls_enabled(True)
        self.canvas.show()
        # Both widgets were reparented out of KeypointPanel by Qt layouts.
        panel.canvas.deleteLater()
        panel.inspector.deleteLater()
        panel.deleteLater()
        self.update_state()
        self.canvas.setFocus()
        self.status.setText(self.canvas.edit_block_reason if managed and self.canvas.edit_block_reason
                            else "Geometry · контекст неизменён; Keypoints R9 закрыт.")
        return True

    def history_action(self, action):
        if self._job is None:
            action()
            canvas=self.keypoint_panel.canvas if self.keypoint_panel is not None else self.canvas
            if canvas.isVisible():
                canvas.setFocus()

    def draft_changed(self):
        """Compare the current editor state with its durable revision."""
        return self.asset is not None and (self.canvas.objects != self.asset["objects"]
                                          or self.canvas.mask_operation is not None
                                          or self.canvas.iste_pending_ai is not None
                                          or self.canvas.geometry_intent!=self.canvas.saved_geometry_intent
                                          or self.canvas.keypoint_dirty())

    def on_canvas_changed(self):
        self.canvas._derived_view=None
        self._derived_authority_timer.stop()
        self._update_derived_details()
        # clear_ai itself refreshes action availability. Publish dirty state first.
        self.dirty = self.draft_changed()
        self._geometry_mutation_refresh=True
        try:
            self.clear_ai()
            self.refresh_object_list()
            self.update_state()
        finally:
            self._geometry_mutation_refresh=False

    def set_annotation_visibility(self, visible):
        self.canvas.overlays_visible = visible
        if not visible:
            self.canvas.cancel_geometry_gesture()
            self.canvas.vertex_index = -1
        self.canvas.update()
        self._queue_derived_overlay()

    def object_menu(self, position):
        item = self.object_list.itemAt(position)
        if item is None or self._job is not None or self.canvas.has_unfinished_geometry():
            return
        row = self.object_list.row(item)
        if not 0 <= row < len(self.canvas.objects):
            return
        self.object_list.setCurrentRow(row)
        obj = self.canvas.objects[row]
        identifier = obj["id"]
        context = smart_contour_ui.editor_context(self)
        hidden = identifier in self.canvas.hidden_objects
        locked = identifier in self.canvas.locked_objects
        menu = QMenu(self)
        visibility = menu.addAction("Показать" if identifier in self.canvas.hidden_objects else "Скрыть")
        locking = menu.addAction("Разблокировать" if identifier in self.canvas.locked_objects else "Заблокировать")
        focus = menu.addAction("Фокус на объекте")
        lenses = menu.addMenu("Лупа")
        levels = {lenses.addAction("Выкл." if n == 0 else f"{n}×"): n for n in (0,2,4,8,16)}
        iste_ops={}
        if self.canvas.iste_guard is not None and not (hidden or locked):
            territory=menu.addMenu("ISTE · Территория")
            iste_ops[territory.addAction("Расширить (Protect)")] = "expand"
            iste_ops[territory.addAction("Сузить")] = "shrink"
            iste_ops[territory.addAction("Заполнить замкнутую область…")] = "fill"
            iste_ops[territory.addAction("Устранить зазор…")] = "gap"
            from desktop.iste_ui import can_identity
            for name,label in (("merge","Объединить с территорией…"),("split","Разделить территорию…")):
                action=territory.addAction(label)
                action.setEnabled(can_identity(self,name))
                iste_ops[action]=name
        selected = menu.exec(self.object_list.viewport().mapToGlobal(position))
        if selected is None:
            return
        if (context != smart_contour_ui.editor_context(self) or self._job is not None
                or self.canvas.has_unfinished_geometry()
                or self.object_list.currentRow() != row
                or not 0 <= row < len(self.canvas.objects)
                or self.canvas.objects[row]["id"] != identifier
                or (identifier in self.canvas.hidden_objects) != hidden
                or (identifier in self.canvas.locked_objects) != locked):
            self.status.setText("Контекст меню изменился. Операция отменена.")
            return
        if selected == visibility:
            self.canvas.hidden_objects.symmetric_difference_update({identifier})
        elif selected == locking:
            self.canvas.locked_objects.symmetric_difference_update({identifier})
        elif selected == focus:
            self.canvas.focus_object()
        elif selected in levels:
            self.canvas.magnifier = levels[selected]
        elif selected in iste_ops:
            from desktop.iste_ui import morphology_selected,identity_selected
            try:
                name=iste_ops[selected]
                (identity_selected if name in ("merge","split") else morphology_selected)(self,name)
            except Exception as exc:self.show_error(exc)
            return
        else:
            return
        if self.canvas.object_protected(row):
            self.canvas.list_polygon_edit = False
            self.canvas.vertex_index = -1
        self.refresh_object_list()
        self.update_state()
        self.canvas.update()

    def select_list_polygon(self, item):
        if self.canvas.has_unfinished_geometry():
            return
        self.canvas.edge_hint = None
        self.canvas.list_polygon_edit = False
        self.canvas.vertex_index = -1
        self.canvas.update()

    def edit_list_polygon(self, item):
        row = self.object_list.row(item)
        if (self.asset is None or self._job is not None or not self.tool.isEnabled()
                or not self.canvas.isEnabled() or self.canvas.edit_block_reason
                or self.canvas.has_unfinished_geometry()
                or not 0 <= row < len(self.canvas.objects)):
            return
        obj = self.canvas.objects[row]
        if self.canvas.object_protected(row) or "maskRle" in obj or obj.get("geometryType") == "MASK":
            return
        self.object_list.setCurrentRow(row)
        self.select_tool("MOVE")
        self.canvas.list_polygon_edit = True
        self.show_overlays.setChecked(True)
        self.overlay.setCurrentIndex(self.overlay.findData("POLYGON"))
        self.refresh_overlay()
        self.canvas.setFocus()
        self.canvas.update()

    def refresh_object_list(self):
        previous = self.object_list.currentRow()
        selected_id = self.canvas.selected_object_id
        self.object_list.blockSignals(True)
        try:
            self.object_list.clear()
            for index, obj in enumerate(self.canvas.objects, 1):
                geometry = "маска RLE" if obj.get("geometryType") == "MASK" else f"{len(obj['points'])} точек"
                flags = (" · скрыт" if obj["id"] in self.canvas.hidden_objects else "") + (" · замок" if obj["id"] in self.canvas.locked_objects else "")
                self.object_list.addItem(f"{index}. {self.category_display.get(obj['categoryId'], self.canvas.categories[obj['categoryId']])} · {geometry}{flags}")
            if self.canvas.objects:
                row = next((i for i, obj in enumerate(self.canvas.objects) if obj["id"] == selected_id),
                           max(0, min(previous, len(self.canvas.objects)-1)))
                self.object_list.setCurrentRow(row)
        finally:
            self.object_list.blockSignals(False)
        self.refresh_overlay()

    def clear_ai(self,*_):
        concept_ui.reset(self)
        smart_contour_ui.reset(self)
        self._ai_timer.stop()
        self._ai_epoch+=1
        self._ai_proposal_context=None
        self.ai_proposal=self.ai_refine=None
        self.canvas.clear_ai()
        if hasattr(self,"ai_accept"):
            self.update_state()

    def smart_click_toggled(self, enabled):
        # Opt-in, no inference from old prompts merely by enabling the mode.
        self._ai_timer.stop()
        if enabled:
            self.status.setText("Smart Click включён: укажите объект; принятие маски вручную.")

    def ai_prompt_changed(self):
        concept_ui.reset(self)
        smart_contour_ui.manual_prompt_changed(self)
        self._ai_timer.stop()
        self._ai_epoch+=1
        self._ai_proposal_context=None
        self.ai_proposal=None
        self.update_state()
        if (self.ai_smart_click.isChecked() and self._job is None and self.ai_run.isEnabled()
                and self.canvas.tool_mode in {"AI_POS","AI_NEG","AI_BOX"}
                and (self.canvas.ai_box or any(p[2]==1 for p in self.canvas.ai_points))):
            self._ai_timer.start()

    def run_smart_click(self):
        # Re-evaluate the same UI/domain guards as manual inference after debounce.
        # In ClientWindow update_state additionally enforces project taxonomy binding.
        if (not self.ai_smart_click.isChecked() or self._job is not None
                or self.canvas.tool_mode not in {"AI_POS","AI_NEG","AI_BOX"}
                or not self.canvas.isVisible()):
            return
        self.update_state()
        if not self.ai_run.isEnabled():
            return
        if not (self.canvas.ai_box or any(p[2]==1 for p in self.canvas.ai_points)):
            return
        target=self.ai_checkpoint(self.ai_model.currentData())
        if target is not None and not weights_present(engine_spec(self.ai_model.currentData()),target):
            self.status.setText("Smart Click: веса модели отсутствуют или недоступны. Установите проверенные веса.")
            return
        self.run_ai()

    def ai_checkpoint(self,model):
        engine_id="sam21-"+model if model in {"tiny","small"} else model
        spec=ENGINES[engine_id]
        if spec.weight_name is None:
            return None
        return Path(os.environ.get("MLF_MODELS",str(Path.home()/"MLF_Models")))/spec.weight_name

    def check_ai_weights(self):
        # Hashing is a worker job, never a synchronous GUI action.
        model=self.ai_model.currentData()
        checkpoint=self.ai_checkpoint(model)
        if checkpoint is None:
            self.status.setText("GrabCut: веса не нужны; требуется OpenCV runtime.")
            return
        spec=ENGINES["sam21-"+model if model in {"tiny","small"} else model]
        def operation(control):
            control.checkpoint()
            return verify_weights(spec,checkpoint)
        self.start_job("Проверка весов…",operation,lambda path:self.status.setText(f"SHA-256 OK: {path.name}; не является проверкой inference"))

    def install_ai_weights(self,local=False):
        model=self.ai_model.currentData()
        target=self.ai_checkpoint(model)
        if target is None:return
        source=None
        if is_model_pack(engine_spec(model)):
            if not local:
                self.status.setText("ONNX: импортируйте проверенный локальный каталог модели.")
                return
            source=QFileDialog.getExistingDirectory(self,"Проверенный каталог ONNX")
            if not source:return
        elif local:
            source,_=QFileDialog.getOpenFileName(self,"Локальный checkpoint","","All files (*)")
            if not source:return
        elif QMessageBox.question(self,"Загрузка модели","Загрузить checkpoint из upstream? Изображения не передаются. Проверьте лицензию модели перед коммерческим использованием.")!=QMessageBox.StandardButton.Yes:return
        self.clear_ai()
        def operation(control):
            self.sam.close()
            return install_weights(model,target.parent,source=source,checkpoint=control.checkpoint,publish=control.publish)
        self.start_job("Установка весов…",operation,lambda path:self.status.setText(f"SHA-256 OK: {path.name}"))

    def remove_ai_weights(self):
        model=self.ai_model.currentData();target=self.ai_checkpoint(model)
        if target is None:return
        if QMessageBox.question(self,"Удаление модели",f"Удалить {target.name} из каталога моделей?")!=QMessageBox.StandardButton.Yes:return
        self.clear_ai()
        def operation(control):
            self.sam.close()
            remove_weights(model,target.parent,publish=control.publish)
        self.start_job("Удаление весов…",operation,lambda _:self.status.setText("Веса удалены"))

    def ai_prompt_block_reason(self):
        model=self.ai_model.currentData()
        if model is None:
            return "Выберите AI-модель."
        cap=engine_spec(model).capability
        pts=self.canvas.ai_points;box=self.canvas.ai_box
        if self.ai_roi.isChecked() and box is None:
            return "Нарисуйте AI box для локального ROI или отключите ROI."
        if not (pts or box):
            return "Добавьте AI-точки или нарисуйте AI box."
        if pts and not cap.points:
            return "Сбросьте точки: выбранная модель не поддерживает точечные подсказки."
        if box and not cap.box:
            return "Сбросьте AI box: выбранная модель не поддерживает рамку."
        slots=len(pts)+(2 if box and model.startswith("efficientsam-") else 0)
        if slots>cap.max_points:
            return f"Слишком много подсказок: лимит {cap.max_points}. Сбросьте подсказки и задайте меньше точек."
        if model=="grabcut" and not box and {p[2] for p in pts}!={0,1}:
            return "Для GrabCut задайте AI box или положительную и отрицательную точки."
        if model.startswith("efficientsam-") and not box and not any(p[2]==1 for p in pts):
            return "Добавьте положительную точку или AI box."
        return ""

    def ai_prompt_ready(self):
        return not self.ai_prompt_block_reason()

    def ai_request_context(self):
        return (smart_contour_ui.editor_context(self),self.ai_model.currentData(),
                self.category.currentData(),Prompts(tuple(self.canvas.ai_points),self.canvas.ai_box),
                self.ai_roi.isChecked(),self.sc_source)

    def _versioned_semantic_available(self):
        return False

    def _ai_draft_eligible(self):
        if not self.dirty:return True
        c=self.canvas
        return bool(c.iste_pending_ai is not None and c.iste_guard is not None
                    and callable(getattr(c.iste_guard,"extend_chain",None))
                    and not self.ai_roi.isChecked() and self.sc_source is None
                    and all(c.geometry_intent.get(o["id"],{}).get("intent")=="REGION_CONTOUR"
                            for o in c.objects))

    def can_accept_ai(self):
        proposal=self.ai_proposal
        return bool(self.asset is not None and self._job is None and self._ai_draft_eligible()
                    and (not self.canvas.saved_intent_present or self._versioned_semantic_available())
                    and not self.canvas.edit_block_reason and not self.canvas.has_unfinished_geometry()
                    and self.canvas.ai_corner is None and proposal is not None
                    and self._ai_proposal_context==self.ai_request_context()
                    and (proposal.image.asset_id,proposal.image.revision)==(self.asset["id"],self.asset["revision"])
                    and proposal.category==self.category.currentData() and proposal.model==self.ai_model.currentData())

    def run_ai(self):
        self._ai_timer.stop()
        if self._job is not None or self.asset is None or not self._ai_draft_eligible() or self.canvas.has_unfinished_geometry() or self.canvas.ai_corner:
            return
        self.update_state()
        if not self.ai_run.isEnabled() or not self.ai_prompt_ready():return
        concept_ui.reset(self)
        epoch=self._ai_epoch
        revision=self.asset["revision"]
        model=self.ai_model.currentData()
        checkpoint=self.ai_checkpoint(model)
        identifier=self.asset["id"]
        category=self.category.currentData()
        prompts=Prompts(tuple(self.canvas.ai_points),self.canvas.ai_box)
        use_roi=self.ai_roi.isChecked()
        refine=self.ai_refine if engine_spec(model).capability.refinement and not use_roi else None
        self.ai_roi_evidence=None
        self.ai_proposal=None
        self._ai_proposal_context=None
        self.canvas.ai_preview=QImage()
        context=self.ai_request_context();studio,sam=self.studio,self.sam
        draft=copy.deepcopy(self.canvas._history_payload())
        def operation(control):
            identity,png=studio.segmentation_input(identifier)
            if identity.revision!=revision:
                raise ValueError("Stale AI input revision")
            prompts.arrays(identity)
            control.progress("SAM CPU: загрузка / embedding / prediction")
            if use_roi:
                from backend.studio.roi_inference import crop_input,restore_proposal
                local,raw,local_prompts,evidence=crop_input(identity,png,prompts)
                prediction=sam.predict(model,checkpoint,local,raw,category,local_prompts,None,control)
                control.checkpoint()
                return restore_proposal(prediction,local,identity,prompts,evidence),evidence
            return sam.predict(model,checkpoint,identity,png,category,prompts,refine,control),None
        def success(result):
            proposal,evidence=result
            if (self.asset is None or self.ai_request_context()!=context or epoch!=self._ai_epoch
                    or self.canvas.edit_block_reason or self.asset["id"]!=proposal.image.asset_id
                    or self.asset["revision"]!=proposal.image.revision or not self._ai_draft_eligible()
                    or self.canvas._history_payload()!=draft
                    or self.ai_roi.isChecked()!=use_roi or self.ai_model.currentData()!=model or self.category.currentData()!=category
                    or proposal.category!=category or proposal.model!=model
                    or Prompts(tuple(self.canvas.ai_points),self.canvas.ai_box)!=prompts
                    or self.canvas.has_unfinished_geometry() or self.canvas.ai_corner is not None
                    or studio.get_asset(identifier)["revision"]!=revision):
                self.ai_refine=None
                self.status.setText("Устаревшее AI-предложение отброшено")
                return
            self.canvas.show_proposal(proposal)
            self.ai_proposal=proposal
            self._ai_proposal_context=context
            self.ai_refine=None if use_roi else proposal.proposal_id
            self.ai_roi_evidence=evidence
            score_text="без оценки уверенности" if model=="grabcut" else f"proposal score {proposal.score:.3f}"
            self.status.setText(f"{model}: {score_text}; требуется ручное подтверждение")
        self.start_job("SAM CPU…",operation,success)

    def accept_ai(self):
        if not self.can_accept_ai() or not self.ai_accept.isEnabled():
            return
        proposal=self.ai_proposal
        try:
            if self.asset["id"]!=proposal.image.asset_id or self.asset["revision"]!=proposal.image.revision:
                raise ValueError("Stale AI proposal")
            result=self.studio.accept_proposal(proposal,
                prompts=Prompts(tuple(self.canvas.ai_points),self.canvas.ai_box),roi=self.ai_roi_evidence,
                **({"prompt_source":self.sc_source} if self.sc_source else {}))
            if self.reload_published_asset(result):
                self.overlay.setCurrentIndex(self.overlay.findData("ALL_MASKS"))
                self.status.setText("AI-маска сохранена как DRAFT; проверьте и подтвердите вручную.")
        except Exception as exc:
            self.clear_ai()
            self.show_error(exc)

    def change_tool(self, *_):
        self._ai_timer.stop()
        try:
            self.canvas.set_tool(self.tool.currentData())
            if self.canvas.tool_mode in {"BRUSH", "ERASER"}:
                self.overlay.setCurrentIndex(self.overlay.findData("MASK"))
            if self.canvas.tool_mode in {"DRAW","MOVE","INSERT","DELETE","BOX"}|VERSIONED_TOOLS and self.overlay.currentData() in {"MASK","DIFF","ALL_MASKS"}|DERIVED_OVERLAYS:
                self.overlay.setCurrentIndex(self.overlay.findData("POLYGON"))
        except Exception as exc:
            self.tool.blockSignals(True)
            self.tool.setCurrentIndex(self.tool.findData(self.canvas.tool_mode))
            self.tool.blockSignals(False)
            self.show_error(exc)
        self.sync_tools()

    def _create_ellipse(self,bounds):
        return self._create_region("ELLIPSE",bounds)

    def _create_freehand(self,trace):
        return self._create_region("FREEHAND",trace)

    def _create_region(self,tool,geometry):
        from backend.studio.cv2d_geometry import ellipse_candidate,lasso_candidate
        canvas=self.canvas
        enabled={"ELLIPSE":canvas.ellipse_enabled,"FREEHAND":canvas.freehand_enabled}.get(tool,False)
        label="Ellipse" if tool=="ELLIPSE" else "Lasso"
        if (self._job is not None or self.asset is None or not enabled
                or not canvas.shape_tools_enabled or canvas.edit_block_reason or canvas.has_unfinished_geometry()
                or canvas.tool_mode!=tool or canvas.category not in canvas.categories
                or not canvas.overlays_visible or canvas.overlay_mode not in ("POLYGON","COMBINED")):
            self.status.setText(label+": "+(canvas.edit_block_reason or (canvas.shape_reason if not canvas.shape_tools_enabled else "Выберите категорию и включите контуры.")))
            return
        if len(canvas.objects)>=200:
            self.status.setText("Максимум 200 объектов на изображении.")
            return
        w,h=canvas.image.width(),canvas.image.height()
        retained=sum(getattr(canvas,name).sizeInBytes() for name in
                     ("mask_preview","ai_preview","sara_new_area"))
        retained+=canvas._display_cache_bytes()
        retained+=canvas._derived_buffer_bytes()
        if not 0<w*h<=60_000_000 or 8*w*h+32*1024*1024+retained>canvas.OVERLAY_BYTE_LIMIT:
            self.status.setText(label+": превышен бюджет 512 MiB.")
            return
        context=smart_contour_ui.editor_context(self)
        image_key=canvas.image.cacheKey()
        category=canvas.category
        categories=dict(canvas.categories)
        source=canvas._history_state()
        target=copy.deepcopy(self.asset)
        identifier=str(uuid.uuid4())
        def current():
            return (self._job is None and context==smart_contour_ui.editor_context(self)
                    and self.asset==target and canvas.image.cacheKey()==image_key
                    and canvas.tool_mode==tool and canvas.category==category
                    and canvas.categories==categories and canvas.shape_tools_enabled
                    and not canvas.edit_block_reason and not canvas.has_unfinished_geometry()
                    and canvas.overlays_visible and canvas.overlay_mode in ("POLYGON","COMBINED")
                    and all(a is b for a,b in zip(source,canvas._history_state()))
                    and self.studio.get_asset(target["id"])==target)
        geometry=copy.deepcopy(geometry)
        budget=canvas.OVERLAY_BYTE_LIMIT-retained
        def operation(control):
            if tool=="ELLIPSE":
                result=ellipse_candidate(geometry,w,h,identifier,category,categories,checkpoint=control.checkpoint)
            else:
                result=lasso_candidate(geometry,w,h,identifier,category,categories,
                                       budget_bytes=budget,checkpoint=control.checkpoint)
            control.checkpoint()
            control.publish()
            return result
        def success(result):
            if not current():
                self.status.setText(label+": контекст изменился; результат отброшен.")
                return
            if result["representation"]=="RLE":
                answer=QMessageBox.question(self,label+" · точный RLE",
                    "Polygon не обеспечивает точное совпадение с эталонным растром. "
                    "Сохранить точную растровую маску RLE вместо полигона?",
                    QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,QMessageBox.StandardButton.No)
                if answer!=QMessageBox.StandardButton.Yes or not current():
                    self.status.setText(label+": операция отменена.")
                    return
            obj=result["object"]
            if canvas._commit_shape(canvas.objects+[obj],intent_updates={
                    identifier:{"intent":"APPROXIMATE_REGION" if tool=="ELLIPSE" else "REGION_CONTOUR",
                                "sourceTool":tool}},iste_tool=tool):
                canvas.changed.emit()
                canvas.update()
                self.status.setText(label+" · "+result["representation"]+" · черновик; требуется проверка.")
        self.start_job("Universal2D · "+label+"…",operation,success)

    def _queue_derived_overlay(self,*_):
        if not hasattr(self,"overlay"):return
        mode=self.overlay.currentData()
        if mode not in DERIVED_OVERLAYS:
            if self._job is not None and self._job.label.startswith("Universal2D · derived "):
                self._job.control.cancel()
            self._derived_authority_timer.stop()
            self.overlay.setToolTip("Режим отображения разметки.")
            self._derived_refresh_pending=False
            self._derived_timer.stop()
            return
        self.overlay.setToolTip("Расчёт производного представления.")
        self._derived_refresh_pending=True
        self._derived_timer.start(0)

    def _check_derived_authority(self):
        """MOCK authority freshness while displaying a derived semantic map.

        Bounded periodic check, never DB I/O in paintEvent. The result is a
        diagnostic snapshot, not an approval; no continuous-time guarantee.
        """
        if self._job is not None:return
        result=self.canvas._current_derived_view()
        if (self.canvas.overlay_mode!="SEMANTIC_MAP" or result is None
                or not result.get("authorityProof")):
            self._derived_authority_timer.stop()
            return
        from backend.studio.cv2d_preview import verify_derived_authority_proof
        try:
            verify_derived_authority_proof(self.session,self.authority,result["authorityProof"])
        except Exception:
            self._derived_authority_timer.stop()
            self.canvas._derived_view=None
            self.canvas.update()
            self.overlay.setToolTip("Semantic Map: authority изменилась. Обновите классификатор и пересчитайте.")
            self.status.setText("Semantic Map: устаревший результат отозван.")
            self._update_derived_details()

    def _refresh_derived_overlay(self):
        if self._job is not None:
            if self._job.label.startswith("Universal2D · derived "):
                self._job.control.cancel()
            return
        self._derived_refresh_pending=False
        mode=self.overlay.currentData()
        if mode in DERIVED_OVERLAYS:
            if self.canvas.has_unfinished_geometry() or not self.canvas.overlays_visible:return
            self._preview_derived(mode)

    def _preview_derived_aabb(self):
        if self.overlay.findData("AABB")<0:
            self.status.setText("AABB: требуется developer opt-in.")
            return
        if self.overlay.currentData()!="AABB":
            self.overlay.setCurrentIndex(self.overlay.findData("AABB"))
            return
        return self._preview_derived("AABB")

    def _preview_derived(self,mode):
        """One read-only worker for all derived views; no persistence/admission."""
        from backend.studio.cv2d_geometry import aabb_views,oriented_box,semantic_draft_view,SemanticConflictError
        from backend.studio.cv2d_preview import derived_background_confirmed
        if mode not in DERIVED_OVERLAYS:raise ValueError("Unknown derived view")
        canvas=self.canvas
        if (self._job is not None or self.overlay.findData(mode)<0
                or self.overlay.currentData()!=mode or canvas.overlay_mode!=mode):return
        self._derived_authority_timer.stop()
        canvas._derived_view=None
        self._update_derived_details()
        self.overlay.setToolTip("Расчёт производного представления.")
        canvas.update()
        index=self.object_list.currentRow()
        semantic=mode=="SEMANTIC_MAP"
        if (self.asset is None or canvas.image.isNull() or canvas.edit_block_reason
                or canvas.has_unfinished_geometry() or not canvas.overlays_visible
                or (not semantic and (index!=canvas.selected_index or not 0<=index<len(canvas.objects)))):
            self.status.setText("Выберите доступный объект без незавершённого жеста.")
            return
        objects=canvas.objects if semantic else [canvas.objects[index]]
        if not semantic and objects[0]["id"] in canvas.hidden_objects:
            self.status.setText("Выбранный объект скрыт.")
            return
        w,h=canvas.image.width(),canvas.image.height()
        encoded=sum(len(obj.get("maskRle",{}).get("counts","")) for obj in objects)
        retained=sum(getattr(canvas,name).sizeInBytes() for name in
                     ("mask_preview","ai_preview","sara_new_area"))
        retained+=canvas._display_cache_bytes()
        # Conservative explicit buffer preflight, not proof of native scratch.
        # Indexed source plus exact RGBA tiles, bounded conversion scratch.
        planned=(8 if semantic else 4)*w*h+2*encoded+32*1024*1024+retained
        if semantic and math.ceil(w/512)*math.ceil(h/512)>4096:
            self.status.setText("Semantic Map: превышен лимит числа tiles.")
            return
        if not 0<w*h<=60_000_000 or planned>canvas.OVERLAY_BYTE_LIMIT:
            self.status.setText(f"{mode}: превышен бюджет 512 MiB.")
            return
        source=copy.deepcopy(objects)
        claims=copy.deepcopy(canvas.geometry_intent) if semantic else {}
        categories=dict(canvas.categories)
        snapshot=copy.deepcopy(self._pinned_taxonomy) if semantic else None
        colors={k:color.rgba() for k,color in canvas.colors.items()}
        context=smart_contour_ui.editor_context(self)
        image_key=canvas.image.cacheKey()
        overlay_mode=canvas.overlay_mode
        studio=self.studio
        identifier,revision=self.asset["id"],self.asset["revision"]
        saved=not self.draft_changed() and not self.dirty
        session=getattr(self,"session",None)
        authority=getattr(self,"authority",None)
        def operation(control):
            control.checkpoint()
            result={}
            if mode in ("AABB","AABB_OBB"):
                result["aabb"]=aabb_views(source[0],w,h,categories)
            if mode in ("OBB","AABB_OBB"):
                result["obb"]=oriented_box(source[0],w,h,categories,checkpoint=control.checkpoint)
            if semantic:
                if snapshot is None:raise ValueError("Semantic Map требует закреплённую таксономию проекта.")
                rows=sorted((c for c in snapshot["categories"] if c["active"] and c["assignable"]
                            and c["scope"] in ("INSTANCE","BOTH")),key=lambda c:c["code"])
                indices={c["categoryId"]:i+1 for i,c in enumerate(rows)}
                from backend.studio.cv2d_preview import derived_authority_proof,verify_derived_authority_proof
                authority_proof=derived_authority_proof(session,authority,snapshot)
                background=False
                proof=None
                if saved:
                    proof=derived_background_confirmed(studio,session,authority,identifier,
                                    revision,source,claims,indices,snapshot,return_proof=True)
                    background=bool(proof)
                control.checkpoint()
                try:
                    mask,stats=semantic_draft_view(source,w,h,indices,claims,
                                    background_confirmed=background,checkpoint=control.checkpoint)
                except SemanticConflictError as exc:
                    result["conflict"]={k:v for k,v in exc.report.items() if k!="maskRle"}
                else:
                    palette=np.zeros(stats["ignoreIndex"]+1,dtype=np.uint32)
                    palette[0]=QColor(50,50,50,130).rgba()
                    palette[stats["ignoreIndex"]]=QColor(150,150,150,90).rgba()
                    legend=[]
                    for c in rows:
                        control.checkpoint()
                        k=c["categoryId"];idx=indices[k]
                        color=QColor.fromRgba(colors[k]) if k in colors else QColor.fromHsv((c["cocoId"]*137)%360,180,225)
                        color.setAlpha(150);palette[idx]=color.rgba()
                        legend.append({"index":idx,"categoryCode":c["code"],"title":c["name"],
                                       "pixels":stats["classPixels"][k]})
                    tiles=[]
                    for y in range(0,h,512):
                        for x in range(0,w,512):
                            control.checkpoint()
                            pixels=np.ascontiguousarray(palette[mask[y:y+512,x:x+512]])
                            th,tw=pixels.shape
                            tile=QImage(pixels.data,tw,th,pixels.strides[0],QImage.Format.Format_ARGB32).copy()
                            if tile.isNull():raise ValueError("Semantic Map: недостаточно памяти для tile.")
                            tiles.append((x,y,tile))
                    if proof:
                        from backend.studio.cv2d_preview import verify_derived_background_proof
                        verify_derived_background_proof(session,authority,proof)
                    result.update(tiles=tiles,stats=stats,legend=legend,displaySize=[w,h],
                                  backgroundProof=proof)
                if authority_proof:
                    verify_derived_authority_proof(session,authority,authority_proof)
                result["authorityProof"]=authority_proof
            control.checkpoint()
            control.publish()
            return result
        def success(result):
            if (context!=smart_contour_ui.editor_context(self) or canvas is not self.canvas
                    or canvas.image.cacheKey()!=image_key or canvas.overlay_mode!=overlay_mode
                    or canvas.edit_block_reason or canvas.has_unfinished_geometry()
                    or not canvas.overlays_visible or studio.get_asset(identifier)["revision"]!=revision
                    or (semantic and (canvas.objects!=source or canvas.geometry_intent!=claims
                                       or self._pinned_taxonomy!=snapshot))
                    or (not semantic and (self.object_list.currentRow()!=index or canvas.selected_index!=index
                           or not 0<=index<len(canvas.objects) or canvas.objects[index]!=source[0]
                           or source[0]["id"] in canvas.hidden_objects))):
                self.status.setText("Устаревшее представление отброшено.")
                return
            if result.get("backgroundProof"):
                from backend.studio.cv2d_preview import verify_derived_background_proof
                verify_derived_background_proof(session,authority,result["backgroundProof"])
            if result.get("authorityProof"):
                from backend.studio.cv2d_preview import verify_derived_authority_proof
                verify_derived_authority_proof(session,authority,result["authorityProof"])
            canvas._derived_view=(mode,image_key,source,claims,result)
            if result.get("authorityProof"):self._derived_authority_timer.start()
            self._update_derived_details()
            canvas.update()
            messages=[mode+" · только просмотр"]
            if "aabb" in result:
                x,y,bw,bh=result["aabb"]["cocoXYWH"]
                messages.append(f"XYWH ({x:g}, {y:g}, {bw:g}, {bh:g})")
            if "obb" in result:
                obb=result["obb"]
                messages.append(f"{obb['width']:.2f} × {obb['height']:.2f} · {obb['axisAngleDegrees']:.2f}°")
                if not obb["withinImage"]:messages.append("OBB вне изображения; экспорт запрещён")
            if "conflict" in result:
                conflict=result["conflict"]
                messages.append("Конфликт классов: "+", ".join(conflict["objectIds"]))
            if "stats" in result:
                stats=result["stats"]
                messages.append(f"IGNORE {stats['ignorePixels']} · BG {stats['backgroundPixels']}")
                if stats["backgroundConfirmed"]:messages.append("BG: snapshot; не допуск")
                if stats["excludedObjectIds"]:messages.append("Исключено по Intent: "+", ".join(stats["excludedObjectIds"]))
                legend=[f"{c['index']} · {c['categoryCode']} · {c['title']}: {c['pixels']} px"
                        for c in result["legend"] if c["pixels"]]
                self.overlay.setToolTip("\n".join(messages+legend[:30]+
                    ([f"Ещё классов: {len(legend)-30}"] if len(legend)>30 else [])+
                    ["Точные tiles исходного растра. BG — проверенный snapshot, не текущий допуск."]))
            self.status.setText(" · ".join(messages))
        self.start_job("Universal2D · derived "+mode+"…",operation,success)

    def _present_object_inspector(self, attribute, context, *, clean_geometry=False):
        """Reveal new read-only contexts without resizing a draft gesture."""
        if (self.keypoint_panel is not None or getattr(self,"_keypoint_bootstrap_active",False)
                or self._job is not None or self.canvas.has_unfinished_geometry()):
            return
        if getattr(self,attribute,None)==context:
            return
        setattr(self,attribute,context)
        if context is None or self.focus_btn.isChecked():
            return
        # A newly created/edited figure may become selected synchronously
        # inside mouse release (and Undo/Redo may return to saved geometry).
        # Its properties are updated, but do not change the viewport as a
        # side effect of mutation. Record the context so a same-asset Save
        # does not unexpectedly open the panel either.
        if clean_geometry and (getattr(self,"_geometry_mutation_refresh",False) or self.draft_changed()):
            return
        # Reuse the existing Objects tab and toggle. A user who closes the
        # inspector can keep it closed until the next distinct context.
        self.inspector_btn.setChecked(True)
        self.inspector_tabs.setCurrentIndex(0)

    def _update_derived_details(self):
        if not hasattr(self,"derived_details"):return
        result=self.canvas._current_derived_view()
        visible=bool(result and ("legend" in result or "conflict" in result))
        self.derived_details.setVisible(visible)
        if visible and self.asset is not None:
            # A recomputation of the same result must not undo a manual close.
            conflict=result.get("conflict")
            context=(self.asset["id"],"conflict",tuple(conflict["objectIds"])) if conflict else (self.asset["id"],"legend")
            self._present_object_inspector("_semantic_inspector_context",context)
        elif self.canvas.overlay_mode!="SEMANTIC_MAP" or self.asset is None:
            self._present_object_inspector("_semantic_inspector_context",None)

    def _show_derived_details(self):
        if self._job is not None:return
        # A user action must not rely on an authority poll that has not fired.
        self._check_derived_authority()
        result=self.canvas._current_derived_view()
        if not result:return
        dialog=QDialog(self)
        dialog.setWindowTitle("Semantic Map · диагностика")
        layout=QVBoxLayout(dialog)
        rows=QListWidget()
        layout.addWidget(rows)
        conflict=result.get("conflict")
        if conflict:
            layout.addWidget(QLabel(f"Первая конфликтующая пара · {conflict['pixelCount']} px. Выберите объект."))
            for identifier in conflict["objectIds"]:
                obj=next((o for o in self.canvas.objects if o["id"]==identifier),None)
                if obj is not None:
                    row=QListWidgetItem(self.category_display.get(obj["categoryId"],obj["categoryId"])+" · "+identifier)
                    row.setData(Qt.ItemDataRole.UserRole,identifier)
                    rows.addItem(row)
            if rows.count():rows.setCurrentRow(0)
            action=QPushButton("Выбрать объект")
            action.clicked.connect(dialog.accept)
            layout.addWidget(action)
        else:
            stats=result["stats"]
            layout.addWidget(QLabel(f"BG: {stats['backgroundPixels']} · IGNORE: {stats['ignorePixels']}"))
            for c in result["legend"]:
                rows.addItem(f"{c['index']} · {c['categoryCode']} · {c['title']} · {c['pixels']} px")
        close=QPushButton("Закрыть")
        close.clicked.connect(dialog.reject)
        layout.addWidget(close)
        dialog.resize(560,420)
        identifier=None
        try:
            if dialog.exec()!=QDialog.DialogCode.Accepted or not conflict:return
            if self._job is not None:return
            self._check_derived_authority()
            if self.canvas._current_derived_view() is not result:return
            item=rows.currentItem()
            if item is None:return
            identifier=item.data(Qt.ItemDataRole.UserRole)
        finally:
            # Repeated legends can contain thousands of rows. Do not retain
            # closed dialogs as children of the long-lived editor.
            dialog.deleteLater()
        index=next((i for i,o in enumerate(self.canvas.objects) if o["id"]==identifier),-1)
        if index<0:return
        # Select through the existing object list; do not change hide/lock/geometry.
        self.overlay.setCurrentIndex(self.overlay.findData("POLYGON"))
        self.object_list.setCurrentRow(index)
        self.status.setText("Выбран конфликтующий объект: "+identifier)

    def refresh_overlay(self, *_):
        if hasattr(self, "object_list"):
            try:
                self.canvas.set_overlay(self.overlay.currentData(), self.object_list.currentRow())
                self._queue_derived_overlay()
            except Exception as exc:
                self.canvas.overlay_mode="POLYGON"
                self.canvas._derived_view=None
                self.canvas.mask_preview=QImage()
                blocked=self.overlay.blockSignals(True)
                try:self.overlay.setCurrentIndex(self.overlay.findData("POLYGON"))
                finally:self.overlay.blockSignals(blocked)
                self._queue_derived_overlay()
                self.canvas.update()
                self.show_error(exc)
            self._update_derived_details()
            self.update_midpoints_action()
            self.update_object_actions()

    def _refresh_object_context(self):
        if not hasattr(self,"object_context"):
            return
        index=self.object_list.currentRow()
        if not 0<=index<len(self.canvas.objects):
            self.object_context.setText("Объект не выбран · "+str(len(self.canvas.objects))+" всего")
            return
        obj=self.canvas.objects[index]
        category=self.category_display.get(obj["categoryId"],self.canvas.categories.get(obj["categoryId"],obj["categoryId"]))
        geometry="MASK · RLE" if obj.get("geometryType")=="MASK" else "Polygon · "+str(len(obj.get("points",[])))+" точек"
        flags=[]
        if obj["id"] in self.canvas.hidden_objects:flags.append("скрыт")
        if obj["id"] in self.canvas.locked_objects:flags.append("заблокирован")
        self.object_context.setText(
            f"{category}\n{geometry} · ID: {obj['id']}"+
            (" · "+", ".join(flags) if flags else "")+
            ("\nЧерновик изменён" if self.dirty else "")
        )

    def update_object_actions(self):
        """One predicate for the current object, independent of overlay refresh order."""
        if not hasattr(self, "remove_btn"):
            return
        self._refresh_object_context()
        index = self.object_list.currentRow()
        geometry_context=None
        if hasattr(self,"box_info"):
            bounds=self.canvas.selected_box_bounds()
            self.box_info.setVisible(bounds is not None)
            if bounds is not None:
                x,y,u,v=bounds
                geometry_context="BOX"
                self.box_info.setText(f"BOX · X {x:.2f} · Y {y:.2f} px\nW {u-x:.2f} · H {v-y:.2f} px\nS {(u-x)*(v-y):.2f} px² (геометрическая площадь)")
        if hasattr(self,"obb_info"):
            frame=self.canvas.selected_obb_frame()
            self.obb_info.setVisible(frame is not None)
            if frame is not None:
                cx,cy,bw,bh,a=frame
                geometry_context="OBB"
                self.obb_info.setText(f"OBB · C ({cx:.2f}, {cy:.2f}) px\nW {bw:.2f} · H {bh:.2f} px\nУгол локальной оси {math.degrees(a):.2f}°\nS {bw*bh:.2f} px² (геометрическая площадь)")
        context=None
        if geometry_context and self.asset is not None and 0<=self.canvas.selected_index<len(self.canvas.objects):
            context=(self.asset["id"],self.canvas.objects[self.canvas.selected_index]["id"],geometry_context)
        self._present_object_inspector("_geometry_inspector_context",context,clean_geometry=True)
        allowed = (self.asset is not None and self._job is None and not self.canvas.edit_block_reason
                   and not self.canvas.has_unfinished_geometry()
                   and 0 <= index < len(self.canvas.objects)
                   and not self.canvas.object_protected(index)
                   and not self.canvas.mask_output_awaits_save(index))
        self.remove_btn.setEnabled(allowed)
        if hasattr(self, "reclassify_btn"):
            self.reclassify_btn.setEnabled(allowed and self.category.currentData() in self.canvas.categories
                                           and self.canvas.objects[index]["categoryId"] != self.category.currentData())
        for name in ("postprocess_btn", "separate_btn"):
            button = getattr(self, name, None)
            if button is not None:
                button.setEnabled(allowed and not self.dirty)

    def update_midpoints_action(self):
        if hasattr(self, "midpoints_btn"):
            self.midpoints_btn.setEnabled(self.asset is not None and self._job is None
                                          and self.canvas.can_insert_midpoints(all_edges=True))
        if hasattr(self, "contour_ai_btn"):
            self.contour_ai_btn.setEnabled(self.can_refine_polygon_ai())
        if hasattr(self,"contour_contrast_btn"):
            self.contour_contrast_btn.setEnabled(self.can_refine_polygon())

    def can_refine_polygon(self):
        if self.canvas.iste_guard is not None:
            return False  # Refinement needs its own constrained preview/evidence route.
        if (self.asset is None or self._job is not None or self.canvas.edit_block_reason
                or self.canvas.has_unfinished_geometry()
                or not 0 <= self.canvas.selected_index < len(self.canvas.objects)):
            return False
        obj = self.canvas.objects[self.canvas.selected_index]
        if (self.canvas.object_protected(self.canvas.selected_index) or self.canvas.mask_output_awaits_save(self.canvas.selected_index)
                or "maskRle" in obj or obj.get("geometryType") == "MASK"):
            return False
        return bool(obj.get("points"))

    def can_refine_polygon_ai(self):
        if self.canvas.iste_guard is not None:
            return False  # AI contour cannot be relabeled as a manual edit.
        if not self.can_refine_polygon() or not hasattr(self,"ai_model") or not self.ai_model.currentData():
            return False
        cap=engine_spec(self.ai_model.currentData()).capability
        return bool(cap.box and cap.points)

    def refine_polygon_contrast(self):
        if not self.can_refine_polygon():
            return
        from backend.studio.radial_refinement import refine_radial
        dialog=RadialDirectionDialog(self,self.theme_choice.currentData())
        if dialog.exec()!=QDialog.DialogCode.Accepted or not self.can_refine_polygon():
            dialog.deleteLater()
            return
        direction,label=dialog.selection()
        dialog.deleteLater()
        self.clear_ai()
        context=smart_contour_ui.editor_context(self);studio=self.studio
        identifier,revision=self.asset["id"],self.asset["revision"]
        index=self.canvas.selected_index
        snapshot=copy.deepcopy(self.canvas.objects)
        def current():
            return (self.asset is not None and self.asset["id"]==identifier
                    and self.asset["revision"]==revision and smart_contour_ui.editor_context(self)==context
                    and self.canvas.selected_index==index and self.canvas.objects==snapshot
                    and self.can_refine_polygon()
                    and self.studio.get_asset(identifier)["revision"]==revision)
        def operation(control):
            identity,png=studio.segmentation_input(identifier)
            if identity.revision!=revision:
                raise ValueError("Stale contrast input")
            return refine_radial(snapshot[index],png,identity.width,identity.height,control.checkpoint,
                                 direction=direction)
        def success(result):
            if not current():
                self.status.setText("Устаревшее контрастное уточнение отброшено")
                return
            if not result["moved"]:
                self.status.setText(f"{label}: контур сохранён, безопасных переходов не найдено")
                return
            self.canvas.contour_preview=result["points"]
            self.canvas.update()
            try:
                answer=QMessageBox.question(self,"Контрастный контур",
                    f"Режим: {label}. Оранжевый пунктир — предложение. Перемещено: {result['moved']} вершин; "
                    f"максимум: {result['maxShift']:.1f} px. Применить?")
                if answer==QMessageBox.StandardButton.Yes and current():
                    self.canvas.edit_vertices(result["points"],iste_tool="CONTRAST_CONTOUR")
                    self.select_tool("MOVE")
                    self.status.setText("Контрастный контур применён. Проверьте; Undo доступен.")
                else:
                    self.status.setText("Контрастный контур не применён")
            finally:
                self.canvas.contour_preview=None
                self.canvas.update()
        self.start_job("Контрастный контур…",operation,success)

    def refine_polygon_ai(self):
        if not self.can_refine_polygon_ai():
            return
        from backend.studio.polygon_refinement import polygon_prompts, snap_to_mask
        from backend.studio.segmentation import require_consistent_proposal
        model = self.ai_model.currentData()
        checkpoint = self.ai_checkpoint(model)
        if checkpoint is not None and not weights_present(engine_spec(model), checkpoint):
            self.status.setText("AI-контур: установите проверенные веса выбранной модели")
            return
        self.clear_ai()
        context=smart_contour_ui.editor_context(self);studio,sam=self.studio,self.sam
        identifier, revision = self.asset["id"], self.asset["revision"]
        index = self.canvas.selected_index
        original = copy.deepcopy(self.canvas.objects[index])
        snapshot = copy.deepcopy(self.canvas.objects)
        def current():
            return (self.asset is not None and self.asset["id"] == identifier
                    and self.asset["revision"] == revision and smart_contour_ui.editor_context(self)==context
                    and self.ai_model.currentData() == model and self.canvas.selected_index == index
                    and self.canvas.objects == snapshot and self.can_refine_polygon_ai()
                    and self.studio.get_asset(identifier)["revision"] == revision)
        def operation(control):
            identity, png = studio.segmentation_input(identifier)
            if identity.revision != revision:
                raise ValueError("Stale AI contour input")
            prompts = polygon_prompts(original, identity)
            proposal = sam.predict(model, checkpoint, identity, png, original["categoryId"], prompts, None, control)
            control.checkpoint()
            if proposal.image != identity or proposal.model != model or proposal.category != original["categoryId"]:
                raise ValueError("Stale or foreign AI contour proposal")
            require_consistent_proposal(proposal, prompts)
            mask = coco_mask.decode(coco_stats(proposal.object(), identity.width, identity.height)["rle"])
            return snap_to_mask(original, mask, identity.width, identity.height, control.checkpoint)
        def success(result):
            if not current():
                self.status.setText("Устаревшее AI-уточнение отброшено")
                return
            self.canvas.contour_preview = result["points"]
            self.canvas.update()
            try:
                answer = QMessageBox.question(self, "AI: уточнение контура",
                    f"Оранжевый пунктир — предложенный контур. Перемещено вершин: {result['moved']}. "
                    f"Максимум: {result['maxShift']:.1f} px. IoU с маской модели: "
                    f"{result['beforeIoU']:.3f} → {result['afterIoU']:.3f}. Применить изменения?")
                if answer == QMessageBox.StandardButton.Yes and current():
                    self.canvas.edit_vertices(result["points"],iste_tool="AI_CONTOUR")
                    self.select_tool("MOVE")
                    self.status.setText("AI-контур применён к черновику. Проверьте и сохраните; Undo доступен.")
                else:
                    self.status.setText("AI-контур не применён")
            finally:
                self.canvas.contour_preview = None
                self.canvas.update()
        self.start_job("AI: уточнение контура…", operation, success)

    def insert_all_midpoints(self):
        if self._job is not None or not self.midpoints_btn.isEnabled():
            return
        try:
            self.canvas.insert_all_midpoints()
            self.select_tool("MOVE")
            self.status.setText(f"Добавлены середины всех рёбер · вершин: {len(self.canvas.editable_object()['points'])}")
        except Exception as exc:
            self.show_error(exc)
        finally:
            if self.canvas.isVisible():
                self.canvas.setFocus()

    def reclassify_object(self):
        index = self.object_list.currentRow()
        category = self.category.currentData()
        if self._job is not None or self.canvas.has_unfinished_geometry():
            return
        if self.canvas.edit_block_reason or self.canvas.object_protected(index) or not 0 <= index < len(self.canvas.objects) or category not in self.canvas.categories:
            return
        if self.canvas.objects[index]["categoryId"] == category:
            return
        if self.canvas.mask_output_awaits_save(index):
            self.status.setText("Сохраните результат операции с маской или отмените его (Undo).")
            return
        objects=list(self.canvas.objects)
        objects[index]=dict(objects[index],categoryId=category)
        try:
            self.canvas._commit_draft(objects)
        except (ValueError,MemoryError) as exc:
            self.show_error(exc)
            return
        self.canvas.update()
        self.on_canvas_changed()

    def image_quality_report(self):
        if self.asset is None or self._job is not None:return
        from backend.studio.data_quality import image_quality
        identifier=self.asset["id"]
        def operation(control):
            control.checkpoint()
            identity,png=self.studio.segmentation_input(identifier)
            return image_quality(identity,png)
        def success(report):
            QMessageBox.information(self,"Диагностика изображения (не QC admission)",
                                    json.dumps(report,ensure_ascii=False,indent=2))
        self.start_job("Диагностика изображения…",operation,success)

    def local_dataset_statistics(self):
        if self._job is not None:return
        from backend.studio.data_quality import dataset_statistics
        def operation(control):
            return dataset_statistics(self.studio.list_assets(),checkpoint=control.checkpoint)
        def success(report):
            dialog=QMessageBox(self)
            dialog.setWindowTitle("Статистика локального workspace")
            dialog.setText("Последние сохранённые ревизии; не серверный датасет, не split admission.")
            dialog.setDetailedText(json.dumps(report,ensure_ascii=False,indent=2))
            dialog.exec()
        self.start_job("Статистика…",operation,success)

    def saved_modal_context(self):
        return smart_contour_ui.editor_context(self),copy.deepcopy(self.asset)

    def saved_modal_current(self,context,index=None,source=None):
        if (self.keypoint_panel is not None or self.asset is None or self._job is not None or self.dirty
                or self.canvas.edit_block_reason or self.canvas.has_unfinished_geometry()
                or context[0]!=smart_contour_ui.editor_context(self)
                or context[1]!=self.asset or self.draft_changed()):
            self.status.setText("Контекст подтверждения изменился. Операция отменена.")
            return False
        if index is not None and (self.object_list.currentRow()!=index
                or not 0<=index<len(self.canvas.objects) or self.canvas.object_protected(index)
                or self.canvas.objects[index]!=source):
            self.status.setText("Выбранный объект изменился. Операция отменена.")
            return False
        if self.studio.get_asset(self.asset["id"])!=context[1]:
            self.status.setText("Сохранённая ревизия изменилась. Откройте материал повторно.")
            return False
        return True

    def postprocess_mask(self):
        if self.asset is None or self._job is not None or self.dirty or self.canvas.has_unfinished_geometry():
            return
        index=self.object_list.currentRow()
        if self.canvas.edit_block_reason or self.canvas.object_protected(index):
            return
        if not 0<=index<len(self.canvas.objects):
            self.show_error("Выберите объект");return
        try:
            from desktop.mask_postprocess_dialog import MaskPostprocessDialog
            w,h=self.canvas.image.width(),self.canvas.image.height()
            if w*h>12_000_000:raise ValueError("Постобработка: максимум 12 Мп; используйте локальный Crop")
            obj=copy.deepcopy(self.canvas.objects[index])
            context=self.saved_modal_context()
            original=coco_mask.decode(coco_stats(obj,w,h)["rle"])
            dialog=MaskPostprocessDialog(original,self)
            if not dialog.exec() or dialog.result is None or not dialog.confirm.isChecked():return
            if not self.saved_modal_current(context,index,obj):return
            changed=dialog.result
            if np.array_equal(original,changed):return
            updated={"id":obj["id"],"categoryId":obj["categoryId"],"geometryType":"MASK","maskRle":mask_from_array(changed,w,h)}
            checked=validate_objects([updated],w,h,self.canvas.categories)[0]
            event={"operation":dialog.operation.currentData(),"parameters":{"value":dialog.value.value()},
                   "sourceId":obj["id"],"outputs":[copy.deepcopy(checked)]}
            objects=list(self.canvas.objects)
            objects[index]=checked
            self.canvas._commit_draft(objects,mask_operation=event,replace_mask=True)
            self.canvas.changed.emit();self.canvas.update()
            self.status.setText("Маска изменена локально; Undo доступен. Сохраните черновик и проверьте QC.")
        except Exception as exc:
            self.show_error(exc)

    def separate_instances(self):
        if self.asset is None or self._job is not None or self.dirty or self.canvas.has_unfinished_geometry():return
        index=self.object_list.currentRow()
        if self.canvas.edit_block_reason or self.canvas.object_protected(index) or not 0<=index<len(self.canvas.objects):return
        try:
            import io
            from PIL import Image
            from backend.studio.instance_separation import MAX_PIXELS
            from desktop.instance_separation_dialog import InstanceSeparationDialog
            w,h=self.canvas.image.width(),self.canvas.image.height()
            if w*h>MAX_PIXELS:raise ValueError("Разделение: максимум 2 Мп, используйте Crop")
            obj=copy.deepcopy(self.canvas.objects[index])
            context=self.saved_modal_context()
            original=coco_mask.decode(coco_stats(obj,w,h)["rle"])
            with Image.open(io.BytesIO(self.studio.get_image(self.asset["id"]))) as im:rgb=np.array(im.convert("RGB"))
            dialog=InstanceSeparationDialog(rgb,original,self)
            if not dialog.exec() or dialog.result is None or not dialog.confirm.isChecked():return
            if not self.saved_modal_current(context,index,obj):return
            children=[{"id":str(uuid.uuid4()),"categoryId":obj["categoryId"],"geometryType":"MASK","maskRle":mask_from_array(p,w,h)} for p in dialog.result]
            checked=validate_objects(self.canvas.objects[:index]+children+self.canvas.objects[index+1:],w,h,self.canvas.categories)
            event={"operation":"SEPARATE","parameters":{"seeds":[list(p) for p in dialog.canvas.seeds]},
                   "sourceId":obj["id"],"outputs":copy.deepcopy(children)}
            self.canvas._commit_draft(checked,mask_operation=event,replace_mask=True)
            self.canvas.changed.emit();self.canvas.update()
            self.status.setText("Разделение в черновике: сохраните, проверьте атрибуты и QC. Undo доступен.")
        except Exception as exc:self.show_error(exc)

    def mask_history(self):
        if self.asset is None or self._job is not None:return
        try:
            records=self.studio.mask_operation_evidence(self.asset["id"],self.asset["revision"])
            dialog=QMessageBox(self);dialog.setWindowTitle("История обработки масок")
            dialog.setTextFormat(Qt.TextFormat.PlainText)
            # macOS does not display a QMessageBox window title. Keep the
            # history scope visible in the content on every platform.
            dialog.setText(f"История обработки масок\nТекущая ревизия: {self.asset['revision']} · операций обработки масок: {len(records)}")
            if records:
                names={"OPEN":"Морфологическое открытие","CLOSE":"Морфологическое закрытие",
                       "ERODE":"Эрозия","DILATE":"Расширение","REMOVE_SMALL":"Удаление малых компонентов",
                       "FILL_SMALL_HOLES":"Заполнение малых отверстий","SEPARATE":"Разделение экземпляров"}
                dialog.setInformativeText("\n".join(
                    f"Ревизия {row['inputRevision']} → {row['savedRevision']} · {names.get(row['operation'],row['operation'])}"
                    for row in records[-8:]) + ("\nПоказаны последние 8 операций." if len(records)>8 else ""))
                dialog.setDetailedText(json.dumps(records,ensure_ascii=False,indent=2))
            else:
                dialog.setInformativeText("Операций обработки или разделения масок нет. "
                    "Ручное редактирование контуров и сохранение ревизий не являются операциями обработки масок.")
            dialog.setStandardButtons(QMessageBox.StandardButton.Ok)
            dialog.button(QMessageBox.StandardButton.Ok).setText("Закрыть")
            dialog.exec()
        except Exception as exc:self.show_error(exc)

    def remove_object(self):
        self.canvas.remove_object(self.object_list.currentRow())

    def disabled_action_hint(self, button):
        """UI guidance only: existing enabled state and command guards stay authoritative."""
        if self.canvas.saved_intent_present and (button is self.approve_btn or
                (not self._versioned_semantic_available() and button in (self.ai_run,self.ai_accept,self.negative_btn))):
            return "Geometry Intent v8: эта операция требует версионного маршрута; пока не допущена."
        model_buttons = (self.ai_install, self.ai_import, self.ai_remove)
        if button in model_buttons:
            if self._job is not None:
                return "Дождитесь завершения текущей операции или отмените её."
            model = self.ai_model.currentData()
            if model is None:
                return "Выберите AI-модель."
            spec = engine_spec(model)
            if self.ai_checkpoint(model) is None:
                return "Для этой модели веса не нужны."
            if button is self.ai_install and is_model_pack(spec):
                return "Импортируйте проверенный локальный ONNX-пак через соседнюю кнопку."
            if button is self.ai_remove:
                return "Сначала импортируйте или скачайте веса выбранной модели."
            return "Дождитесь завершения операции с моделью."
        if button in (self.zoom_in_btn, self.zoom_out_btn, self.fit_view_btn):
            if self._job is not None:
                return "Дождитесь завершения текущей операции или отмените её."
            if self.asset is None:
                return "Загрузите или выберите изображение."
            return "Завершите или отмените текущее перемещение (Esc)."
        tracked = (self.ai_run, self.ai_accept, self.finish, self.save_btn,
                   self.undo_btn, self.redo_btn, self.midpoints_btn, self.contour_ai_btn,
                   self.contour_contrast_btn, self.remove_btn, self.reclassify_btn,
                   self.postprocess_btn, self.separate_btn, self.mask_history_btn,
                   self.prepare_btn, self.tiles_btn, self.coco_import_btn, self.approve_btn,
                   self.negative_btn, self.augment_btn, self.sc_detect, self.sc_toolbar,
                   *self.tool_buttons.values())
        if button not in tracked:
            return None
        if self.asset is None:
            return "Загрузите или выберите изображение."
        if self._job is not None:
            return "Дождитесь завершения текущей операции или отмените её."
        if self.canvas.edit_block_reason:
            return self.canvas.edit_block_reason
        pending = bool(self.canvas.has_unfinished_geometry())
        if button is self.finish:
            return "Выберите инструмент «Полигон» и поставьте не менее трёх вершин."
        if pending:
            return "Завершите или отмените текущее редактирование."
        if (not self.canvas.shape_tools_enabled and any(button is self.tool_buttons.get(code)
                                                  for code in VERSIONED_TOOLS)):
            return self.canvas.shape_reason
        if button is self.save_btn:
            return "Внесите изменения в разметку, чтобы сохранить черновик."
        if button is self.undo_btn:
            return "Нет изменений для отмены."
        if button is self.redo_btn:
            return "Нет отменённых изменений для повтора."
        if self.dirty:
            return "Сохраните черновик перед этой операцией."
        if button in (self.ai_run, self.ai_accept, self.sc_detect):
            if self.category.currentData() is None:
                return "Выберите категорию объекта в классификаторе."
            if button is self.ai_accept:
                return "Сначала запустите AI и получите предложение маски."
            if self.canvas.ai_corner is not None:
                return "Укажите второй угол AI box или сбросьте незавершённую рамку."
            if button is self.sc_detect:
                return "Задайте AI box для поиска по ROI или отключите ограничение ROI."
            return self.ai_prompt_block_reason() or "Проверьте состояние редактора и выбранной модели."
        if button in (self.midpoints_btn, self.contour_ai_btn, self.contour_contrast_btn):
            return "Выберите редактируемый полигон, не защищённую точную RLE-маску."
        if button in (self.remove_btn, self.reclassify_btn, self.postprocess_btn, self.separate_btn):
            index = self.object_list.currentRow()
            if not 0 <= index < len(self.canvas.objects):
                return "Выберите объект в списке разметки."
            if self.canvas.object_protected(index):
                return "Покажите и разблокируйте выбранный объект через его контекстное меню."
            if button is self.reclassify_btn:
                return "Выберите другую доступную категорию объекта."
            return "Выберите редактируемый объект; проверьте его блокировку."
        if button is self.approve_btn:
            return "Сохраните разметку или явно подтвердите отсутствие целевых объектов."
        if button is self.augment_btn:
            return self.augment_btn.toolTip()
        if button in (self.prepare_btn, self.tiles_btn, self.coco_import_btn):
            return "Выберите исходный материал без сохранённой разметки."
        if button is self.negative_btn:
            return "Выберите классифицированный материал без размеченных объектов."
        return "Проверьте выбранный материал и состояние редактора."

    def update_state(self):
        if not hasattr(self, "augment_btn") or not hasattr(self,"export_btn"):
            return
        active = self.asset is not None
        pending = bool(self.canvas.has_unfinished_geometry())
        self.ai_run.setEnabled(active and self._job is None and self._ai_draft_eligible() and not pending
                               and (not self.canvas.saved_intent_present or self._versioned_semantic_available())
                               and self.category.currentData() is not None and self.canvas.ai_corner is None
                               and self.ai_prompt_ready())
        model=self.ai_model.currentData()
        spec=engine_spec(model) if model is not None else None
        target=self.ai_checkpoint(model) if spec is not None else None
        if hasattr(self,"ai_info") and spec is None:
            self.ai_info.setText("Модель не выбрана")
            for widget in (self.ai_install,self.ai_import,self.ai_remove):
                widget.setEnabled(False)
        elif hasattr(self,"ai_info"):
            state="без весов" if target is None else ("артефакт найден; SHA проверяется при загрузке" if weights_present(spec,target) else "веса отсутствуют")
            self.ai_info.setText(f"{spec.runtime} CPU · {spec.code_license} · веса: {spec.weight_license or 'не квалифицированы' if target else 'не нужны'} · {state} · лимит {spec.capability.max_points} prompt slots")
            self.ai_install.setEnabled(target is not None and not is_model_pack(spec))
            self.ai_import.setEnabled(target is not None)
            self.ai_remove.setEnabled(weights_present(spec,target))
        self.ai_accept.setEnabled(self.can_accept_ai())
        smart_contour_ui.update(self)
        concept_ui.update(self)
        self.update_object_actions()
        self.mask_history_btn.setEnabled(active and self._job is None)
        discard_reason="Выберите локальный черновик SARA или импортированное исходное фото. Байты останутся в базе."
        can_discard=False
        if active and self._job is None and not self.dirty and not pending:
            try:
                if self.asset["kind"]=="AUGMENTED_IMAGE":
                    reason=self.studio.discard_derivative_reason(self.asset["id"])
                else:
                    reason=self.studio.discard_asset_reason(self.asset["id"])
                can_discard=reason is None
                discard_reason=reason or "Убрать выбранное фото из рабочего списка; байты и история сохранятся."
            except Exception as exc:
                discard_reason=str(exc)
        self.discard_derivative_btn.setEnabled(can_discard)
        self.discard_derivative_btn.setToolTip(discard_reason)
        self.prepare_btn.setEnabled(active and self.asset["revision"]==0 and not self.dirty and not pending)
        self.tiles_btn.setEnabled(self.prepare_btn.isEnabled() and self._job is None)
        self.coco_import_btn.setEnabled(active and self.asset["revision"]==0 and self._job is None
            and not self.dirty and not pending and not self.canvas.ai_points
            and not self.canvas.ai_box and self.ai_proposal is None)
        editable = active and self._job is None and not self.canvas.edit_block_reason
        self.finish.setEnabled(editable and self.canvas.category in self.canvas.categories
                               and self.canvas.tool_mode == "DRAW" and len(self.canvas.pending) >= 3)
        self.category.setEnabled(not pending and self._job is None)
        self.project_category_picker.setEnabled(editable and not pending and self._pinned_taxonomy is not None)
        self.tool.setEnabled(editable and not pending)
        self.object_list.setEnabled(not pending and self._job is None)
        self.overlay.setEnabled(not self.canvas.geometry_gesture_active() and self._job is None)
        self.sync_tools()
        self.undo_btn.setEnabled(editable and self.canvas.can_undo())
        self.redo_btn.setEnabled(editable and self.canvas.can_redo())
        self.update_midpoints_action()
        self.pending_label.setText(f"Вершин текущего полигона: {len(self.canvas.pending)}")
        self.save_btn.setEnabled(editable and self.dirty and not pending)
        negative = active and self.asset.get("imageDisposition") == "NEGATIVE"
        bound = self.studio.material_binding(self.asset["id"]) if active else None
        self.negative_btn.setVisible(bound is not None)
        self.negative_btn.setEnabled(bool(bound) and (not self.canvas.saved_intent_present or self._versioned_semantic_available())
                                     and not self.dirty and not pending and not self.canvas.objects and not negative)
        self.approve_btn.setEnabled(self.can_approve_current())
        stale = self.studio.augmentation_stale_reason(self.asset["id"]) if active and self.asset["kind"]=="AUGMENTED_IMAGE" else None
        if stale:self.approve_btn.setEnabled(False)
        augmentation_enabled=self._job is None and self.keypoint_panel is None
        self.augment_btn.setEnabled(augmentation_enabled and self.augmentation_entry()[0]=="READY")
        self.mock_augmentation_btn.setEnabled(augmentation_enabled)
        augmentation_hint=self.augmentation_entry()[1]
        self.augment_btn.setToolTip(augmentation_hint)
        self.mock_augmentation_btn.setToolTip(augmentation_hint)
        approved, _ = self.studio.export_counts()
        self.export_btn.setEnabled(approved > 0 and not self.dirty and not pending)
        self.submit_btn.setEnabled(approved > 0 and not self.dirty and not pending)
        if active:
            self.image_title.setText(self.asset["name"])
            self.image_title.setToolTip(self.asset["name"])
            state = "Подтверждено локально" if self.asset["status"] == "APPROVED" else "Черновик"
            if stale:state += " · STALE: изменена исходная ревизия"
            if self.dirty:
                state += " · есть несохранённые изменения"
            mask_note = "  ·  точная маска COCO RLE" if any("maskRle" in obj for obj in self.canvas.objects) else ""
            self.image_meta.setText(f"{self.asset['width']} × {self.asset['height']} px  ·  {state}  ·  {self.asset.get('imageDisposition', 'UNLABELED')}  ·  ревизия {self.asset['revision']}{mask_note}")
        if self.keypoint_panel is not None:
            for widget,_ in self._keypoint_disabled:
                widget.setEnabled(False)
            if hasattr(self.keypoint_panel,"augment"):self.keypoint_panel._sync()
            self.image_meta.setToolTip(self.image_meta.text())

    def reset_material_context(self, reason):
        """Clear editor authority without reading the workspace or emitting state callbacks."""
        self.asset=None
        self.dirty=False
        self._derived_authority_timer.stop()
        self._derived_timer.stop()
        self._derived_refresh_pending=False
        self.canvas.setEnabled(False)
        self.canvas.edit_block_reason=reason
        self._ai_timer.stop()
        self._ai_epoch+=1
        self._ai_proposal_context=None
        self.ai_proposal=self.ai_refine=self.ai_roi_evidence=None
        # Block mutations before any ancillary refresh; none of these steps reads SQLite.
        for name in ("save_btn","approve_btn","finish","undo_btn","redo_btn","remove_btn",
                     "reclassify_btn","ai_run","ai_accept","prepare_btn","tiles_btn",
                     "postprocess_btn","separate_btn","coco_import_btn","augment_btn",
                     "negative_btn","discard_derivative_btn","editor_task_btn","video_preview_btn","iste_btn","iste_protect_btn",
                     "midpoints_btn","contour_ai_btn","contour_contrast_btn","mask_history_btn",
                     "project_category_picker","tool","sc_detect","sc_select"):
            widget=getattr(self,name,None)
            if widget is not None:widget.setEnabled(False)
        blocked=self.canvas.blockSignals(True)
        try:
            self.canvas._install_asset_image(QImage(),[])
            self.canvas.overlay_mode="POLYGON"
            self._update_derived_details()
        finally:
            self.canvas.blockSignals(blocked)
        concept_ui.reset(self)
        smart_contour_ui.reset(self)
        for widget,action in (
                (self.object_list,self.object_list.clear),
                (self.overlay,lambda:self.overlay.setCurrentIndex(self.overlay.findData("POLYGON"))),
                (self.sara_review_btn,lambda:self.sara_review_btn.setChecked(False))):
            blocked=widget.blockSignals(True)
            try:action()
            finally:widget.blockSignals(blocked)
        self.sara_review_btn.setVisible(False)
        self.sync_tools()
        self.image_title.setText("Откройте материал")
        self.image_meta.setText(reason)
        self.status.setText(reason)

    def recover_published_asset(self, description, error):
        """Publication succeeded: recovery failure must not be described as rollback."""
        message=f"Запись завершена ({description}), но обновление редактора не удалось: {error}"
        try:
            self.reset_material_context("Запись в БД завершена; требуется повторное открытие.")
        except Exception as exc:
            message+=f"; очистка редактора: {exc}"
        try:
            self.refresh_assets()
        except Exception as exc:
            message+=f"; обновление списка: {exc}"
        self.status.setText(message)
        self.show_error(message)
        return False

    def reload_published_asset(self,result):
        """A completed backend write must never be reported as a rolled-back save."""
        try:
            self.load_asset(result["id"])
        except Exception as exc:
            return self.recover_published_asset(f"ревизия {result['revision']}",exc)
        return True

    def save(self):
        if self.keypoint_panel is not None:
            button=getattr(self.keypoint_panel,"save",None)
            if button is not None and self._job is None and button.isEnabled():button.click()
            return
        if self.asset is None or self._job is not None or self.canvas.edit_block_reason or self.canvas.has_unfinished_geometry():
            return
        try:
            if self.canvas.landmarks is not None:
                raise ValueError("KEYPOINT_VERSIONED_SAVE_REQUIRED")
            if self.canvas.geometry_intent:
                raise ValueError("Geometry Intent требует версионного маршрута сохранения; v7 не может отбросить Evidence.")
            result = self.studio.save(self.asset["id"], self.asset["revision"], self.canvas.objects,mask_operation=self.canvas.mask_operation)
        except Exception as exc:
            self.show_error(exc)
            return
        if self.reload_published_asset(result):
            self.status.setText("Черновик сохранён в рабочей папке.")

    def mark_negative(self):
        if self.keypoint_panel is not None: return
        if self.asset is None or self._job is not None or self.canvas.edit_block_reason or self.dirty or self.canvas.objects or self.canvas.has_unfinished_geometry():
            return
        if self.canvas.saved_intent_present:
            self.status.setText("Negative: версионный маршрут Geometry Intent пока не допущен.")
            return
        context=self.saved_modal_context()
        try:
            if QMessageBox.question(self, "Отрицательный пример", "Подтверждаете, что на изображении отсутствуют все целевые объекты проекта?") != QMessageBox.StandardButton.Yes:
                return
            if not self.saved_modal_current(context) or self.canvas.objects:return
            result = self.studio.mark_negative(context[1]["id"],context[1]["revision"])
            if self.reload_published_asset(result):
                self.status.setText("Отрицательный пример сохранён как черновик. Требуется локальное подтверждение и Reviewer.")
        except Exception as exc:
            self.show_error(exc)

    def display_sara_area(self,mask):
        h,w=mask.shape
        self.canvas._overlay_preflight("MASK",w,h,[],replace="sara_new_area")
        layer=QImage(mask.data,w,h,mask.strides[0],QImage.Format.Format_Indexed8).copy()
        if layer.isNull():
            raise ValueError("Недостаточно памяти для SARA overlay")
        layer.setColorTable([QColor(0,0,0,0).rgba(),QColor(255,165,0,100).rgba()])
        self.canvas.sara_new_area=layer
        self.canvas.sara_area_visible=True
        self.canvas.update()

    def toggle_sara_area(self,checked):
        if not checked:
            self.canvas.sara_area_visible=False
            self.canvas.update()
            return
        try:
            mask,_=self.studio.sara_review_info(self.asset["id"],self.asset["revision"])
            self.display_sara_area(mask)
        except Exception as exc:
            self.sara_review_btn.setChecked(False)
            self.show_error(exc)

    def can_approve_current(self):
        """Local confirmation is only valid for a completed, saved draft."""
        return bool(self.keypoint_panel is None and self.asset is not None and self._job is None
                    and not self.canvas.saved_intent_present
                    and not self.canvas.edit_block_reason and not self.dirty
                    and not self.draft_changed()
                    and not self.canvas.has_unfinished_geometry()
                    and self.asset["revision"] > 0 and self.asset["status"] == "DRAFT"
                    and (self.canvas.objects or self.asset.get("imageDisposition") == "NEGATIVE"))

    def approve(self):
        # A direct call must not bypass the editor's existing approval policy.
        # Backend still verifies current revision, project QC, SARA and CV2D.
        if not self.can_approve_current():
            self.status.setText("Сначала завершите редактирование и сохраните черновик.")
            return
        try:
            if (self.asset["kind"] == "AUGMENTED_IMAGE"
                    and self.studio.augmentation_stale_reason(self.asset["id"])):
                self.status.setText("Производная разметка устарела; подтверждение недоступно.")
                return
            context=self.saved_modal_context()
            coverage=self.studio.sara_coverage_required(self.asset["id"])
            reason=None
            if coverage:
                mask,report=self.studio.sara_review_info(self.asset["id"],self.asset["revision"])
                self.sara_review_btn.blockSignals(True)
                self.sara_review_btn.setChecked(True)
                self.sara_review_btn.blockSignals(False)
                self.display_sara_area(mask)
                self.canvas.repaint()
                if QMessageBox.question(self,"Проверка SARA",
                        f"Янтарная область вне базовой ROI: {100*float(mask.mean()):.1f}%. "
                        "Вы проверили весь новый кадр и разметили все объекты?")!=QMessageBox.StandardButton.Yes:return
                if not self.saved_modal_current(context):return
                if report["changes"]:
                    detail="; ".join(f"{x['instanceId']}: IoU={x['maskIoU']:.3f}, площадь={x['areaRatio']:.3f}, атрибуты={','.join(x['changedInheritedAttributes'])}" for x in report["changes"])
                    reason,ok=QInputDialog.getText(self,"Изменения SARA",detail+"\nУкажите причину существенной коррекции:")
                    if not ok:return
            if not self.can_approve_current() or not self.saved_modal_current(context):return
            result = self.studio.approve_mock(context[1]["id"],context[1]["revision"],coverage_confirmed=coverage,edit_reason=reason)
            if self.reload_published_asset(result):
                self.status.setText("Разметка подтверждена локально в Mock.")
        except Exception as exc:
            self.show_error(exc)

    def augmentation_entry(self):
        """Describe the next safe step into the existing MOCK/SARA workflow."""
        if self._job is not None:
            return "BUSY", "Завершите текущую операцию."
        if self.keypoint_panel is not None:
            panel=self.keypoint_panel
            if hasattr(panel,"augment") and panel.augment.isEnabled():
                return "KEYPOINTS", "Выберите допустимое преобразование точек и изображения."
            return "SAVE", "Сохраните изменения Keypoints перед аугментацией."
        if self.dirty or self.canvas.has_unfinished_geometry():
            return "SAVE", "Сначала завершите разметку и сохраните черновик."
        if self.asset is None:
            return "IMPORT", "Импортируйте исходное фото, затем подготовьте вырезку 1:1."
        asset=self.asset
        if asset["kind"]=="AUGMENTED_IMAGE":
            if asset.get("parentId"):
                return "PARENT", "Для новой серии откройте исходную вырезку. Повторная аугментация результата запрещена."
            return "BLOCKED", "У результата отсутствует исходная вырезка."
        if asset["kind"]=="CANONICAL_IMAGE" and asset["operation"]=="PREPARE":
            if asset.get("imageDisposition")=="NEGATIVE":
                return "BLOCKED", "Отрицательные примеры не участвуют в SARA."
            if asset["status"]=="APPROVED" and asset.get("objects"):
                return "READY", "Вырезка подтверждена. Доступен предпросмотр SARA."
            if self.can_approve_current():
                return "APPROVE", "Проверьте разметку вырезки и подтвердите её локально."
            return "ANNOTATE", "Разметьте объекты вырезки, сохраните черновик и подтвердите его."
        if asset["kind"]=="CANONICAL_IMAGE" and asset["revision"]==0:
            return "PREPARE", "Подготовьте вырезку 1:1 из исходника до разметки."
        return "BLOCKED", ("SARA требует вырезку, подготовленную до разметки. "
                           "Выберите исходник без ревизий или готовую подтверждённую вырезку.")

    def open_augmentation(self):
        state, message=self.augmentation_entry()
        if state=="KEYPOINTS":
            self.keypoint_panel.open_augmentation_operations()
            return
        if self.keypoint_panel is not None:
            self.status.setText(message)
            return
        if state=="READY":
            self.rotation_profile_dialog()
            return
        actions={"IMPORT":"Импортировать фото…","PREPARE":"Подготовить вырезку…",
                 "APPROVE":"Подтвердить разметку…","PARENT":"Открыть исходную вырезку"}
        dialog=QMessageBox(self)
        dialog.setWindowTitle("Аугментация · MOCK")
        dialog.setIcon(QMessageBox.Icon.Information)
        dialog.setText(message)
        action=None
        choose_source=(state=="BLOCKED" and self.asset is not None
                       and self.asset["kind"]=="CANONICAL_IMAGE"
                       and self.asset["operation"]!="PREPARE" and self.asset["revision"]>0)
        if state in actions:
            action=dialog.addButton(actions[state],QMessageBox.ButtonRole.ActionRole)
        elif choose_source:
            action=dialog.addButton("Выбрать другой материал",QMessageBox.ButtonRole.ActionRole)
        dialog.addButton(QMessageBox.StandardButton.Close).setText("Закрыть")
        context=self.saved_modal_context() if self.asset is not None else None
        dialog.exec()
        if action is None or dialog.clickedButton() is not action:
            return
        # Recheck after the modal dialog, including the current saved revision.
        if self.augmentation_entry()[0]!=state:
            self.status.setText("Контекст аугментации изменился. Откройте режим повторно.")
            return
        if choose_source:
            # Navigation only: never modify or discard the currently saved annotation.
            self.asset_list.setFocus()
            self.status.setText("Выберите исходное фото без разметки или подтверждённую вырезку в списке материалов.")
            return
        if context is not None and not self.saved_modal_current(context):
            return
        if state=="IMPORT":
            self.import_dialog()
        elif state=="PREPARE":
            self.prepare_dialog()
        elif state=="APPROVE":
            if QMessageBox.question(self,"Локальное подтверждение",
                    "Вы проверили разметку вырезки? Подтвердить текущую ревизию в Mock?")!=QMessageBox.StandardButton.Yes:
                return
            if self.saved_modal_current(context):
                self.approve()
        elif state=="PARENT":
            try:
                self.load_asset(self.asset["parentId"])
            except Exception as exc:
                self.show_error(exc)

    def rotation_profile_dialog(self):
        if self.augmentation_entry()[0]!="READY":
            return
        from backend.studio.rotation_augmentation import PROFILES
        context=self.saved_modal_context()
        studio=self.studio
        identifier,revision=self.asset["id"],self.asset["revision"]
        try:
            project_bound,policy=studio.preparation_policy(identifier)
        except Exception as exc:
            self.show_error(exc);return
        profiles=[name for name,interval in PROFILES.items() if policy is None
                  or set(range(interval,360,interval))<=set(policy["angles"])]
        profile,ok=QInputDialog.getItem(self,"Source-Aware ROI Augmentation","Профиль (фиксированная размерность)",[*profiles,"CUSTOM"],0,False)
        if not ok:return
        step=None
        if profile=="CUSTOM":
            step,ok=QInputDialog.getInt(self,"Профиль","Шаг (делитель 360)",20,5,180)
            if not ok:return
        variants=[
            [{"operation":"BRIGHTNESS","parameters":{"factor":1.1}}],
            [{"operation":"CONTRAST","parameters":{"factor":.9}}],
            [{"operation":"GAMMA","parameters":{"factor":1.1}}],
            [{"operation":"SATURATION","parameters":{"factor":.9}}],
            [{"operation":"GAUSSIAN_BLUR","parameters":{"factor":.5}}],
            [{"operation":"GAUSSIAN_NOISE","parameters":{"sigma":3,"seed":42}}],
        ]
        options={"Только повороты":[],"Повороты + яркость":variants[:1],"Повороты + 3 варианта":variants[:3],"Повороты + 6 вариантов":variants}
        if project_bound:
            options={"Только повороты":[]}
            if policy is not None and policy["photometricVariants"]:
                interval=step if profile=="CUSTOM" else PROFILES[profile]
                if interval and set(range(0,360,interval))<=set(policy["angles"]):
                    options["Разрешённые проектом варианты"]=policy["photometricVariants"]
        choice,ok=QInputDialog.getItem(self,"Вариации","Фотометрические варианты (независимые)",list(options),0,False)
        if not ok:return
        variants=options[choice]
        if not self.saved_modal_current(context):return
        def operation(control,token):
            return studio.augment_rotation_profile(identifier,revision,profile,step=step,variants=variants,confirmation_token=token,
                checkpoint=control.checkpoint,before_commit=control.publish)
        def success(results):
            if results and self.reload_published_asset(results[0]):
                self.status.setText(f"Создано {len(results)} уникальных черновиков; дубликаты пропущены. Проверьте каждый перед утверждением.")
        def preview(control):
            control.checkpoint()
            result=studio.inspect_rotation_profile(identifier,revision,profile,step=step,variants=variants,checkpoint=control.checkpoint)
            control.checkpoint()
            return result
        def confirm(result):
            from desktop.rotation_preview_dialog import RotationPreviewDialog
            from PySide6.QtWidgets import QDialog
            sample=result["sample"]
            if sample is None:
                self.show_error(ValueError(f"Нет безопасных уникальных вариантов: {result['report']['duplicates']} дубликатов, {result['report']['unsafe']} небезопасных"));return
            sample.update(plan=result["plan"],report=result["report"])
            if RotationPreviewDialog(sample,self).exec()!=QDialog.DialogCode.Accepted:return
            if not self.saved_modal_current(context):return
            self.start_job("Профиль поворотов…",lambda control:operation(control,result["confirmationToken"]),success)
        self.start_job("Предпросмотр профиля…",preview,confirm)

    def confirm_export(self):
        approved, drafts = self.studio.export_counts()
        if drafts:
            return QMessageBox.question(self, "Черновики не войдут в набор",
                f"Подтверждено: {approved}. Черновиков исключено: {drafts}. Продолжить?") == QMessageBox.StandardButton.Yes
        return True

    def export(self):
        if not self.confirm_export():
            return
        filename, _ = QFileDialog.getSaveFileName(self, "Сохранить COCO", "ml-factory-mock-dataset.zip", "ZIP (*.zip)")
        if not filename:
            return
        def operation(control):
            control.progress("Подготовка COCO-архива…")
            self.studio.export_to(Path(filename),checkpoint=control.checkpoint,before_commit=control.publish)
        self.start_job("Экспорт…", operation, lambda _: self.status.setText(
            "COCO-архив сохранён. Данные размечены как TRAIN и MOCK."))

    def submit(self):
        if not self.confirm_export():
            return
        def operation(control):
            control.publish()
            return self.studio.mock_submit()
        def success(receipt):
            text = f"Локальная имитация завершена: {receipt['status']}\nИзображений: {receipt['includedImages']}\nНа сервер данные не отправлялись."
            self.status.setText(text.replace("\n", "  ·  "))
            QMessageBox.information(self, "MOCK", text)
        self.start_job("Mock submission…", operation, success, cancellable=False)

    def backup(self):
        filename, _ = QFileDialog.getSaveFileName(self, "Сохранить резервную копию", "studio-backup.sqlite3", "SQLite (*.sqlite3)")
        if not filename:
            return
        def operation(control):
            control.publish()
            self.studio.backup_workspace(Path(filename))
        self.start_job("Резервное копирование…", operation, lambda _: self.status.setText(
            "Резервная копия сохранённых ревизий создана."), cancellable=False)

    def mirror_workspace(self):
        def operation(control):
            # Cancellation here can leave durable, replayable partial work.
            return self.studio.mirror_workspace(checkpoint=control.checkpoint,progress=control.progress)
        self.start_job("Копирование объектов…", operation, lambda count: self.status.setText(
            f"Проверено объектов SHA-256: {count}. Исходная БД сохранена."))

    def closeEvent(self, event):
        if getattr(self,"_keypoint_bootstrap_active",False):
            event.ignore();return
        if self.keypoint_panel is not None and not hasattr(self,"studio"):
            if self.keypoint_panel.confirm_close():event.accept()
            else:event.ignore()
            return
        if self.keypoint_panel is not None and not self.leave_keypoints():
            event.ignore()
            return
        self._ai_timer.stop()
        if self._job is not None:
            event.ignore()
            return
        if self.confirm_discard():
            self._derived_authority_timer.stop()
            self._derived_timer.stop()
            self.sam.close()
            self.studio.close()
            event.accept()
        else:
            event.ignore()


STYLE = """
QMainWindow, QWidget { background: #f4f7f7; color: #1d3138; font-family: 'Arial'; font-size: 13px; }
#panel { background: white; border: 1px solid #dbe5e4; border-radius: 8px; }
#panel QLabel { background: transparent; }
#right_scroll { border: none; background: transparent; }
#title { color: #183c3b; font-size: 20px; font-weight: 700; }
#section_title { color: #173e3a; font-size: 16px; font-weight: 700; padding: 5px 0; }
#badge { background: #d9f2e7; color: #136244; border-radius: 10px; padding: 6px 10px; font-weight: 700; }
#muted { color: #657b80; font-size: 12px; }
#status { color: #315d53; padding: 4px; }
QPushButton { background: #e8f2ef; color: #185648; border: 1px solid #cee2dc; border-radius: 6px; padding: 8px; font-weight: 600; }
QPushButton:hover { background: #d5ebe3; }
QPushButton:disabled { background: #f0f2f2; color: #a0aeaf; border-color: #e1e7e6; }
#import_button, #save_button, #augment_button, #export_button { background: #176c58; color: white; border: none; }
#import_button:hover, #save_button:hover, #augment_button:hover, #export_button:hover { background: #0e5947; }
#import_button:disabled, #save_button:disabled, #augment_button:disabled, #export_button:disabled { background: #c8d9d4; color: #f4f8f7; }
QListWidget, QComboBox { background: white; border: 1px solid #d9e5e2; border-radius: 5px; padding: 5px; }
QListWidget::item { padding: 7px; border-radius: 4px; }
QListWidget::item:selected { background: #d9f0e8; color: #194d3e; }
"""


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("ML Factory Annotation Studio")
    workspace = Path(os.environ.get("MLF_WORKSPACE", str(Path.home() / "MLF_Annotation_Studio")))
    try:
        if "--keypoint" in sys.argv[1:]:
            from desktop.keypoint_editor import open_keypoint_editor
            window=open_keypoint_editor(sys.argv[1:],StudioWindow)
        else:
            studio = DesktopStudio(workspace)
            window = StudioWindow(studio)
        window.show()
        return app.exec()
    except Exception as exc:
        QMessageBox.critical(None, "Ошибка запуска", str(exc))
        return 1


if __name__ == "__main__":
    sys.exit(main())
