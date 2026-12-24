"""Schema-driven point interaction; the existing Canvas owns every draft commit."""
from copy import deepcopy
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QPen
from backend.studio.cv2d_keypoints import UNLOCATED, normalize_content, read_definition

KEYPOINT_TOOLS = frozenset(("KP_ADD", "KP_MOVE"))


class KeypointCanvasMixin:
    def _reset_keypoints(self):
        if getattr(self,"tool_mode",None) in KEYPOINT_TOOLS:self.tool_mode="DRAW"
        self.keypoint_context = self.landmarks = self.saved_landmarks = None
        self._keypoint_definitions = {}
        self.keypoint_selection = self._keypoint_gesture = self._keypoint_preview = None
        self.keypoint_show_edges, self.keypoint_show_labels = True, False

    def install_keypoints(self, content, context):
        if (self.image.isNull() or self.has_unfinished_geometry() or self._undo or self._redo
                or self.mask_operation is not None or self.iste_pending_ai is not None
                or self.keypoint_context is not None):
            raise ValueError("KEYPOINT_CANVAS_CONTEXT")
        context = deepcopy(context)
        if ((context["width"],context["height"]) != (self.image.width(),self.image.height())
                or not set(context["bindings"]) <= {o["id"] for o in self.objects}):
            raise ValueError("KEYPOINT_CANVAS_CONTEXT")
        normalized=normalize_content(content,**context)
        self._keypoint_definitions={sha:read_definition(raw,sha) for sha,raw in context["definitions"].items()}
        self.keypoint_context=context
        self.landmarks=normalized
        self.saved_landmarks=deepcopy(normalized)
        self.set_tool("KP_MOVE")

    def keypoint_rows(self):
        return self.landmarks["instances"] if self.landmarks is not None else []

    def _keypoint_row(self, identifier):
        row=next((r for r in self.keypoint_rows() if r["instanceId"]==identifier),None)
        if row is None:raise ValueError("KEYPOINT_CANVAS_INSTANCE")
        return row

    def _keypoint_slot(self, identifier, slot):
        point=next((p for p in self._keypoint_row(identifier)["points"] if p["id"]==slot),None)
        if point is None:raise ValueError("KEYPOINT_CANVAS_SLOT")
        return point

    def select_keypoint(self, identifier, slot):
        self._keypoint_slot(identifier,slot)
        if self.keypoint_selection!=(identifier,slot):self.cancel_geometry_gesture()
        index=next(i for i,o in enumerate(self.objects) if o["id"]==identifier)
        self.set_overlay("POLYGON",index)
        self.keypoint_selection=(identifier,slot)
        self.keypointSelected.emit(identifier,slot)
        self.update()

    def _check_keypoint_edit(self,identifier):
        if (self.keypoint_context is None or self.edit_block_reason or not self.overlays_visible
                or self.overlay_mode!="POLYGON" or identifier!=self.selected_object_id
                or identifier in self.locked_objects|self.hidden_objects or self.tool_mode not in KEYPOINT_TOOLS):
            raise ValueError(self.edit_block_reason or "KEYPOINT_EDIT_BLOCKED")

    def edit_keypoint(self,identifier,slot,state,xy):
        self._check_keypoint_edit(identifier)
        if self.has_unfinished_geometry() or (identifier,slot)!=self.keypoint_selection:
            raise ValueError("KEYPOINT_EDIT_CONTEXT")
        value=deepcopy(self.landmarks)
        row=next(r for r in value["instances"] if r["instanceId"]==identifier)
        point=next(p for p in row["points"] if p["id"]==slot)
        point.update(state=state,xy=xy)
        changed=self._commit_draft(self.objects,landmarks=value)
        if changed:
            self.changed.emit()
            self.update()
        return changed

    def _keypoint_coordinate(self, position):
        xy=[v-0.5 for v in self.raw_image_point(position)]
        if not (0<=xy[0]<=self.image.width()-1 and 0<=xy[1]<=self.image.height()-1):
            raise ValueError("KEYPOINT_COORDINATE_DOMAIN")
        return xy

    def keypoint_map_point(self,xy):
        return self.map_point([xy[0]+0.5,xy[1]+0.5])

    def _start_keypoint(self,position):
        try:
            if self.keypoint_selection is None:raise ValueError("Выберите экземпляр и точку")
            identifier,slot=self.keypoint_selection
            self._check_keypoint_edit(identifier)
            point=self._keypoint_slot(identifier,slot)
            if self.tool_mode=="KP_ADD":
                if point["state"] not in UNLOCATED:raise ValueError("Точка уже размечена; используйте перемещение")
                state="VISIBLE"
            else:
                candidates=[]
                for i,p in enumerate(self._keypoint_row(identifier)["points"]):
                    if p["xy"] is not None:
                        diff=self.keypoint_map_point(p["xy"])-position
                        distance=diff.x()**2+diff.y()**2
                        if distance<=12**2:candidates.append((distance,p["id"]!=slot,i,p))
                if not candidates:return
                point=min(candidates,key=lambda entry:entry[:3])[3]
                slot=point["id"]
                self.select_keypoint(identifier,slot)
                state=point["state"]
            self._keypoint_preview=self._keypoint_coordinate(position)
            self._keypoint_gesture=(identifier,slot,state,QPointF(position),self.landmarks)
            self.pendingChanged.emit();self.update()
        except (ValueError,MemoryError) as exc:self.editBlocked.emit(str(exc))

    def _move_keypoint_preview(self,position):
        try:self._keypoint_preview=self._keypoint_coordinate(position)
        except ValueError:self._keypoint_preview=None
        self.update()

    def _finish_keypoint(self,position):
        identifier,slot,state,start,original=self._keypoint_gesture
        self._keypoint_gesture=self._keypoint_preview=None
        try:
            if original is not self.landmarks or self.keypoint_selection!=(identifier,slot):
                raise ValueError("KEYPOINT_EDIT_CONTEXT")
            if self.tool_mode=="KP_MOVE" and (position-start).manhattanLength()<2:return
            if self.edit_keypoint(identifier,slot,state,self._keypoint_coordinate(position)) and self.tool_mode=="KP_ADD":
                points=self._keypoint_row(identifier)["points"]
                index=next(i for i,p in enumerate(points) if p["id"]==slot)
                following=next((p for p in points[index+1:] if p["state"] in ("NOT_LABELED","UNKNOWN")),None)
                if following:self.select_keypoint(identifier,following["id"])
        except (ValueError,MemoryError) as exc:self.editBlocked.emit(str(exc))
        finally:
            self.pendingChanged.emit();self.update()

    def _paint_keypoints(self,painter,map_point):
        if self.landmarks is None or not self.overlays_visible or self.overlay_mode!="POLYGON":return
        painter.save()
        try:
            painter.setClipRect(self.image_rect())
            for row in self.keypoint_rows():
                identifier=row["instanceId"]
                if identifier in self.hidden_objects:continue
                painter.setOpacity(1.0 if identifier==self.selected_object_id else 0.42)
                located={}
                for p in row["points"]:
                    xy,state=p["xy"],p["state"]
                    if self._keypoint_gesture is not None and self._keypoint_gesture[:2]==(identifier,p["id"]):
                        xy,state=self._keypoint_preview,self._keypoint_gesture[2]
                    if xy is not None:located[p["id"]]=(map_point([xy[0]+0.5,xy[1]+0.5]),state)
                definition=self._keypoint_definitions[row["definitionSha256"]]
                for a,b in definition["edges"] if self.keypoint_show_edges else ():
                    if a in located and b in located:
                        dashed="OCCLUDED_LABELED" in (located[a][1],located[b][1])
                        painter.setPen(QPen(QColor("#65ddff"),1.5,Qt.PenStyle.DashLine if dashed else Qt.PenStyle.SolidLine))
                        painter.drawLine(located[a][0],located[b][0])
                for slot,(position,state) in located.items():
                    selected=(identifier,slot)==self.keypoint_selection
                    color=QColor("#ffd355" if selected else "#65ddff")
                    painter.setPen(QPen(color,2))
                    painter.setBrush(color if state=="VISIBLE" else Qt.BrushStyle.NoBrush)
                    painter.drawEllipse(position,5 if selected else 3,5 if selected else 3)
                    if self.keypoint_show_labels:painter.drawText(position+QPointF(6,-6),slot)
        finally:painter.restore()
