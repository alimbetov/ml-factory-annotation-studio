"""Schema-driven point interaction; the existing Canvas owns every draft commit."""
from copy import deepcopy
from PySide6.QtCore import QLineF, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF, QTransform
from backend.studio.cv2d_keypoints import UNLOCATED, normalize_content, read_definition
from backend.studio.typed_attributes import observation_definitions, check_observation_transition

KEYPOINT_TOOLS = frozenset(("KP_ADD", "KP_MOVE"))


class KeypointCanvasMixin:
    def _reset_keypoints(self):
        if getattr(self,"tool_mode",None) in KEYPOINT_TOOLS:self.tool_mode="DRAW"
        self.keypoint_context = self.landmarks = self.saved_landmarks = None
        self.observation_context=self.observations=self.saved_observations=None
        self._keypoint_definitions = {}
        self.saved_support_objects = None
        self.region_correction = False
        self.keypoint_selection = self._keypoint_gesture = self._keypoint_preview = None
        self.keypoint_show_points, self.keypoint_show_edges, self.keypoint_show_labels = True, True, False
        self._keypoint_render_source = None
        self._keypoint_render_rows = {}
        self._keypoint_render_tokens = {}
        self._keypoint_preview_render = None

    def install_keypoints(self, content, context, *, attributes=None, observation_context=None, support_correction=False, region_correction=False):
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
        if (attributes is None)!=(observation_context is None):
            raise ValueError("KEYPOINT_ATTRIBUTE_CONTEXT")
        if observation_context is not None:
            observation_context=deepcopy(observation_context)
            if (observation_context["objects"]!=self.objects or
                    not set(observation_context["instance_ids"])<=set(context["bindings"])):
                raise ValueError("KEYPOINT_ATTRIBUTE_CONTEXT")
            check_observation_transition(**observation_context,before=attributes,after=attributes)
            self.observation_context=observation_context
            self.observations=deepcopy(attributes);self.saved_observations=deepcopy(attributes)
        self.keypoint_context=context
        if support_correction:
            if any(b.region_role!="BBOX_SUPPORT_ONLY" for b in context["bindings"].values()):
                raise ValueError("KEYPOINT_SUPPORT_ROLE")
            self.saved_support_objects=deepcopy(self.objects)
        if region_correction:
            if support_correction:raise ValueError("KEYPOINT_REGION_MUTATION_CONFLICT")
            self.region_correction=True
            self.saved_support_objects=deepcopy(self.objects)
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
        if (self.keypoint_context is None or self.edit_block_reason or not self.overlays_visible or not self.keypoint_show_points
                or self.overlay_mode!="POLYGON" or identifier!=self.selected_object_id
                or identifier in self.locked_objects|self.hidden_objects or self.tool_mode not in KEYPOINT_TOOLS):
            raise ValueError(self.edit_block_reason or "KEYPOINT_EDIT_BLOCKED")

    def edit_keypoint(self,identifier,slot,state,xy):
        self._check_keypoint_edit(identifier)
        if self.has_unfinished_geometry() or (identifier,slot)!=self.keypoint_selection:
            raise ValueError("KEYPOINT_EDIT_CONTEXT")
        # Copy only the candidate path. The shared normalizer reconstructs
        # every row and point before publication; never mutate the live graph.
        value=dict(self.landmarks,instances=[
            dict(row,points=[dict(p,state=state,xy=xy) if p["id"]==slot else p for p in row["points"]])
            if row["instanceId"]==identifier else row for row in self.keypoint_rows()])
        changed=self._commit_draft(self.objects,landmarks=value)
        if changed:
            self.changed.emit()
            self.update()
        return changed

    def observation_fields(self,identifier):
        if self.observation_context is None:return []
        c=self.observation_context
        return observation_definitions(c["snapshot"],c["objects"],c["instance_ids"]).get(identifier,[])

    def edit_observation(self,identifier,attribute,state):
        return self.edit_observations(identifier,{attribute:state})

    def edit_observations(self,identifier,changes):
        self._check_keypoint_edit(identifier)
        allowed={d["attributeId"] for d in self.observation_fields(identifier)}
        if (self.observations is None or self.has_unfinished_geometry() or
                not self.keypoint_selection or self.keypoint_selection[0]!=identifier or
                type(changes) is not dict or not changes or not set(changes)<=allowed):
            raise ValueError("KEYPOINT_ATTRIBUTE_CONTEXT")
        candidate=deepcopy(self.observations)
        values=candidate["instances"].setdefault(identifier,{})
        for attribute,state in changes.items():
            if state is None:values.pop(attribute,None)
            else:values[attribute]=state
        if not values:candidate["instances"].pop(identifier,None)
        changed=self._commit_draft(self.objects,landmarks=self.landmarks,observations=candidate)
        if changed:self.changed.emit();self.update()
        return changed

    def keypoint_support_boxes(self):
        if self.saved_support_objects is None or self.region_correction:return None
        from backend.studio.cv2d_keypoint_storage import _support_delta
        from backend.studio.cv2d_keypoint_policy import _rectangle
        ids=_support_delta(self.saved_support_objects,self.objects,set(self.keypoint_context["bindings"]))
        boxes={}
        for obj in self.objects:
            if obj["id"] in ids:
                x,y,w,h=_rectangle(obj);boxes[obj["id"]]=[x,y,x+w,y+h]
        return boxes or None

    def keypoint_region_objects(self):
        return deepcopy(self.objects) if self.region_correction and self.objects!=self.saved_support_objects else None

    def keypoint_context_for(self,objects):
        if self.saved_support_objects is None:
            if objects!=self.objects:raise ValueError("KEYPOINT_GEOMETRY_FENCED")
            return self.keypoint_context
        from dataclasses import replace
        from backend.studio.cv2d_keypoint_storage import _support_delta,_region_delta
        from backend.studio.cv2d_keypoint_policy import _rectangle,_mask_bbox
        base=self.keypoint_context
        ids=(_region_delta(self.saved_support_objects,objects,set(base["bindings"]),base["width"],base["height"])
             if self.region_correction else _support_delta(self.saved_support_objects,objects,set(base["bindings"])))
        bindings=dict(base["bindings"])
        for obj in objects:
            if obj["id"] in ids:bindings[obj["id"]]=replace(bindings[obj["id"]],bbox=_mask_bbox(obj,base["width"],base["height"]) if self.region_correction else _rectangle(obj))
        return dict(base,bindings=bindings)

    def edit_keypoint_support(self,identifier,box):
        self._check_keypoint_edit(identifier)
        if self.saved_support_objects is None or self.region_correction or self.has_unfinished_geometry():
            raise ValueError("KEYPOINT_GEOMETRY_FENCED")
        from backend.studio.cv2d_keypoint_storage import _correct_support_boxes
        objects=_correct_support_boxes(dict(objects=self.objects,width=self.image.width(),
            height=self.image.height()),self.landmarks,{identifier:box})
        changed=self._commit_draft(objects,landmarks=self.landmarks,keypoint_support=True)
        if changed:self.changed.emit();self.update()
        return changed

    def edit_keypoint_region(self,identifier,obj,*,confirmed):
        self._check_keypoint_edit(identifier)
        if not self.region_correction or confirmed is not True or self.has_unfinished_geometry():
            raise ValueError("KEYPOINT_GEOMETRY_FENCED")
        objects=[deepcopy(obj) if o["id"]==identifier else o for o in self.objects]
        changed=self._commit_draft(objects,landmarks=self.landmarks,keypoint_support=True)
        if changed:self.changed.emit();self.update()
        return changed

    def keypoint_dirty(self):
        return (self.landmarks!=self.saved_landmarks or self.observations!=self.saved_observations
                or (self.saved_support_objects is not None and self.objects!=self.saved_support_objects))

    def _keypoint_coordinate(self, position):
        xy=[v-0.5 for v in self.raw_image_point(position)]
        lower=self.keypoint_map_point([0.,0.])
        limits=[self.image.width()-1,self.image.height()-1]
        upper=self.keypoint_map_point(limits)
        # Validate against the displayed pixel-center domain first. Inverse
        # arithmetic can put its exact border a few ulps outside the image.
        # Clamping is only allowed after this strict screen-space check.
        if not (lower.x()<=position.x()<=upper.x() and lower.y()<=position.y()<=upper.y()):
            raise ValueError("KEYPOINT_COORDINATE_DOMAIN")
        return [min(float(limit),max(0.,value)) for value,limit in zip(xy,limits)]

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
                best=None
                best_key=None
                rect=self.image_rect()
                left,top,width,height=rect.left(),rect.top(),rect.width(),rect.height()
                iw,ih=self.image.width(),self.image.height()
                px,py=position.x(),position.y()
                for i,p in enumerate(self._keypoint_row(identifier)["points"]):
                    if p["xy"] is not None:
                        x,y=p["xy"]
                        dx=left+(x+0.5)*width/iw-px
                        dy=top+(y+0.5)*height/ih-py
                        distance=dx**2+dy**2
                        if distance<=12**2:
                            key=(distance,p["id"]!=slot,i)
                            if best_key is None or key<best_key:
                                best_key,best=key,p
                if best is None:return
                point=best
                slot=point["id"]
                if self.keypoint_selection!=(identifier,slot):
                    self.select_keypoint(identifier,slot)
                state=point["state"]
            self._keypoint_preview=self._keypoint_coordinate(position)
            self._keypoint_gesture=(identifier,slot,state,QPointF(position),self.landmarks)
            self.pendingChanged.emit();self.update()
        except (ValueError,MemoryError) as exc:self.editBlocked.emit(str(exc))

    def _move_keypoint_preview(self,position):
        try:preview=self._keypoint_coordinate(position)
        except ValueError:preview=None
        if preview!=self._keypoint_preview:
            self._keypoint_preview=preview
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

    def _keypoint_render_row(self,row,preview=None):
        """Canonical vector cache; preview changes only the active row."""
        located={}
        for point in row["points"]:
            xy=preview[1] if preview is not None and point["id"]==preview[0] else point["xy"]
            state=preview[2] if preview is not None and point["id"]==preview[0] else point["state"]
            if xy is not None:located[point["id"]]=(QPointF(*xy),state)
        lines={False:[],True:[]}
        definition=self._keypoint_definitions[row["definitionSha256"]]
        for a,b in definition["edges"]:
            if a in located and b in located:
                p,sa=located[a];q,sb=located[b]
                lines["OCCLUDED_LABELED" in (sa,sb)].append(QLineF(p,q))
        points={state:QPolygonF([p for p,s in located.values() if s==state])
                for state in ("VISIBLE","OCCLUDED_LABELED")}
        return located,lines,points

    def _keypoint_preview_row(self,row):
        # Retain only one transient vector row, never a history snapshot.
        identifier,slot,state,_,_=self._keypoint_gesture
        xy=None if self._keypoint_preview is None else tuple(self._keypoint_preview)
        key=(self._keypoint_render_tokens[identifier],slot,state,xy)
        cached=self._keypoint_preview_render
        if cached is None or cached[0]!=key:
            cached=(key,self._keypoint_render_row(row,(slot,xy,state)))
            self._keypoint_preview_render=cached
        return cached[1]

    def _paint_keypoints(self,painter,map_point):
        if self._keypoint_gesture is None:
            self._keypoint_preview_render=None
        slots=("keypoints-before","keypoints-after")
        if self.landmarks is None or not self.overlays_visible or self.overlay_mode!="POLYGON":
            for slot in slots:self._paint_cache.pop(slot,None)
            return
        if self._keypoint_render_source is not self.landmarks:
            previous={r["instanceId"]:r for r in self._keypoint_render_source["instances"]} if self._keypoint_render_source else {}
            rows,tokens={},{}
            for row in self.keypoint_rows():
                identifier=row["instanceId"]
                if row==previous.get(identifier):
                    rows[identifier]=self._keypoint_render_rows[identifier]
                    tokens[identifier]=self._keypoint_render_tokens[identifier]
                else:
                    rows[identifier]=self._keypoint_render_row(row)
                    tokens[identifier]=object()
            self._keypoint_render_rows=rows
            self._keypoint_render_tokens=tokens
            self._keypoint_render_source=self.landmarks
        rect=self.image_rect()
        rows=[r for r in self.keypoint_rows() if r["instanceId"] not in self.hidden_objects]
        active={self.selected_object_id}
        if self.keypoint_selection:active.add(self.keypoint_selection[0])
        if self._keypoint_gesture:active.add(self._keypoint_gesture[0])
        # Keep the original ordering, opacity, clip and selected/preview row.
        # Cache only dense static groups with at most one dynamic row.
        dynamic=[i for i,r in enumerate(rows) if r["instanceId"] in active]
        if (len(dynamic)!=1 or sum(len(r["points"]) for r in rows)<512
                or self.keypoint_show_labels
                or rect.width()>self.width() or rect.height()>self.height()):
            for slot in slots:self._paint_cache.pop(slot,None)
            self._paint_keypoint_rows(painter,rect,rows)
            return
        index=dynamic[0]
        base=QRectF((self.width()-rect.width())/2,(self.height()-rect.height())/2,rect.width(),rect.height())
        dx,dy=rect.x()-base.x(),rect.y()-base.y()
        dpr=self.devicePixelRatioF()
        if dx*dpr!=round(dx*dpr) or dy*dpr!=round(dy*dpr):
            base,dx,dy=rect,0.,0.
        for slot,group in ((slots[0],rows[:index]),(None,rows[index:index+1]),(slots[1],rows[index+1:])):
            if slot is None:
                self._paint_keypoint_rows(painter,rect,group)
            elif not group:
                self._paint_cache.pop(slot,None)
            else:
                key=(tuple(self._keypoint_render_tokens[r["instanceId"]] for r in group),
                     base.x(),base.y(),base.width(),base.height(),self.keypoint_show_points,self.keypoint_show_edges)
                painter.save()
                try:
                    painter.translate(dx,dy)
                    self._draw_cached_layer(painter,slot,key,lambda target:self._paint_keypoint_rows(target,base,group))
                finally:painter.restore()

    def _paint_keypoint_rows(self,painter,rect,rows):
        sx,sy=rect.width()/self.image.width(),rect.height()/self.image.height()
        transform=QTransform(sx,0,0,sy,rect.left()+sx/2,rect.top()+sy/2)
        painter.save()
        try:
            painter.setClipRect(rect)
            for row in rows:
                identifier=row["instanceId"]
                painter.setOpacity(1.0 if identifier==self.selected_object_id else 0.42)
                located,lines,points=self._keypoint_render_rows[identifier]
                if self._keypoint_gesture is not None and self._keypoint_gesture[0]==identifier:
                    located,lines,points=self._keypoint_preview_row(row)
                painter.save()
                try:
                    painter.setWorldTransform(transform,True)
                    # Dense vector strokes are cosmetic screen-pixel primitives.
                    # Disable expensive antialiasing for this bounded overlay only.
                    painter.setRenderHint(QPainter.RenderHint.Antialiasing,False)
                    if self.keypoint_show_edges:
                        for dashed,segments in lines.items():
                            if not segments:continue
                            pen=QPen(QColor("#65ddff"),1,Qt.PenStyle.DashLine if dashed else Qt.PenStyle.SolidLine)
                            pen.setCosmetic(True);painter.setPen(pen);painter.drawLines(segments)
                    if self.keypoint_show_points:
                        for state,positions in points.items():
                            pen=QPen(QColor("#65ddff"),6)
                            pen.setCosmetic(True)
                            pen.setCapStyle(Qt.PenCapStyle.RoundCap if state=="VISIBLE" else Qt.PenCapStyle.SquareCap)
                            painter.setPen(pen);painter.drawPoints(positions)
                finally:painter.restore()
                if self.keypoint_show_points and self.keypoint_selection and self.keypoint_selection[0]==identifier:
                    selected=located.get(self.keypoint_selection[1])
                    if selected:
                        painter.setPen(QPen(QColor("#ffd355"),2))
                        painter.setBrush(Qt.BrushStyle.NoBrush)
                        painter.drawEllipse(transform.map(selected[0]),6,6)
                if self.keypoint_show_labels:
                    painter.setPen(QColor("#65ddff"))
                    for slot,(position,state) in located.items():
                        painter.drawText(transform.map(position)+QPointF(6,-6),slot)
        finally:painter.restore()
