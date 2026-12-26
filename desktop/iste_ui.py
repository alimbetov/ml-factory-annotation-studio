"""Explicit ISTE candidate action in the existing MOCK Canvas.

No persistent exclusive-policy flag, no alternate history or writer.
Ordered AI acceptance uses the existing Canvas history and revision writer.
"""
import copy
import uuid

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (QDialog,QDialogButtonBox,QHBoxLayout,QLabel,QVBoxLayout,
                               QInputDialog,QPlainTextEdit,QMessageBox)

from backend.studio.cv2d_geometry import (iste_region_candidate,iste_validate_draft,
                                         iste_recover_polygon,iste_spatial_candidate)
from backend.studio.cv2d_policy_authority import list_current
from backend.studio.db import transaction
from backend.studio.semantic_binding import revision_binding
from backend.studio.typed_attributes import definitions,read
from backend.studio.cv2d_revision_draft import iste_empty_observations
from backend.studio.segmentation import Prompts
from desktop.smart_contour_ui import editor_context


def policy_context(window, *, policy_sha=None, choose=False):
    asset=window.asset
    if not asset or not window.canvas.intent_enabled or asset["status"]!="DRAFT":
        raise ValueError("ISTE: требуется versioned DRAFT")
    guard=window.canvas.iste_guard
    pinned=getattr(guard,"policy_sha",None)
    if pinned is not None and policy_sha not in (None,pinned):
        raise ValueError("ISTE: сохраните или отключите текущий Protect перед сменой политики")
    selected=pinned or policy_sha
    policies=[(sha,p) for sha,p in list_current(window.authority,window.session)
              if p["taskProfile"]=="SEMANTIC_SEGMENTATION" and p.get("semanticPolicy")=="UNION_REJECT_IGNORE_V1"]
    if selected is not None:
        policies=[(sha,p) for sha,p in policies if sha==selected]
    if not policies:
        raise ValueError("ISTE: нет актуальной Semantic Policy. Настройте её через MOCK · администратора классификатора / ML Task Policy")
    if len(policies)>1:
        if not choose:
            raise ValueError("ISTE: выберите конкретную Semantic Policy")
        labels=[p["domain"]+" · "+p["guidelineVersion"]+" · "+sha[:12] for sha,p in policies]
        context=editor_context(window)
        target=window.asset
        canvas=window.canvas
        pending=copy.deepcopy(canvas.pending)
        label,ok=QInputDialog.getItem(window,"ISTE","Semantic Policy для текущей ревизии:",labels,0,False)
        if not ok:return None
        if (window.asset!=target or editor_context(window)!=context
                or canvas.pending!=pending or canvas.iste_guard is not guard):
            raise ValueError("ISTE: контекст выбора политики изменился")
        sha,_=policies[labels.index(label)]
        # Re-read after the modal rather than silently admitting a retired policy.
        return policy_context(window,policy_sha=sha)
    sha,policy=policies[0]
    snapshot=window._pinned_taxonomy
    if not snapshot: raise ValueError("ISTE: нет закреплённой таксономии")
    with transaction(window.studio.db_path) as db:
        pin=revision_binding(db,asset["id"],asset["revision"])
        if pin is None or pin["sha"]!=policy["taxonomySha256"]:
            raise ValueError("ISTE: таксономия ревизии устарела")
        unsupported=not iste_empty_observations(snapshot,read(db,asset["id"],asset["revision"],required_record=bool(definitions(snapshot))))
    # Existing semantic policy is a scope gate, not persisted ISTE authority.
    codes={c["category_code"] for c in policy["classes"]}
    categories={c["categoryId"]:window.canvas.categories[c["categoryId"]]
                for c in snapshot["categories"] if c["code"] in codes
                and c["categoryId"] in window.canvas.categories}
    if not categories: raise ValueError("ISTE: нет допустимых классов")
    return sha,categories,unsupported


def _preview(window,result,categories,ai,*,ai_commit=False):
    dialog=QDialog(window);dialog.setObjectName("iste_exact_preview")
    dialog.setWindowTitle("ISTE · "+result["policyMode"].upper())
    layout=QVBoxLayout(dialog);row=QHBoxLayout();layout.addLayout(row)
    # Both arrays are the exact independent semantic raster. Display is scaled only.
    keys=sorted(categories); palette=np.zeros((len(keys)+1,3),np.uint8)
    palette[0]=[53,59,65]
    for i,k in enumerate(keys,1):
        color=window.canvas.colors[k]
        palette[i]=[color.red(),color.green(),color.blue()]
    for title,key in (("До операции","before"),("После операции","after")):
        column=QVBoxLayout();row.addLayout(column)
        column.addWidget(QLabel(title));label=QLabel()
        a=result[key];rgb=np.ascontiguousarray(palette[np.where(a<=len(keys),a,0)])
        h,w=rgb.shape[:2]
        image=QImage(rgb.data,w,h,w*3,QImage.Format.Format_RGB888).copy()
        label.setPixmap(QPixmap.fromImage(image).scaled(360,280,Qt.AspectRatioMode.KeepAspectRatio,
                                                         Qt.TransformationMode.FastTransformation))
        column.addWidget(label)
    details=QPlainTextEdit();details.setReadOnly(True)
    lines=["Кандидат: %d px"%result["candidatePixels"],"Затронутые объекты:"]
    if "previewBox" in result:
        x,y,w,h=result["previewBox"]
        lines.append("Точный локальный Preview: X=%d Y=%d, %d × %d px. Статистика классов ниже относится только к ROI."%(x,y,w,h))
    for change in result["changes"]:
        lines.append("%s · %s: %d → %d px"%(change["id"],categories[change["categoryId"]],
                                          change["before"],change["after"]))
        if "beforeTopology" in change:
            bc,bh=change["beforeTopology"];ac,ah=change["afterTopology"]
            lines.append("  Компоненты: %d → %d; отверстия: %d → %d"%(bc,ac,bh,ah))
    # Count semantic class unions, not instance areas (same-class overlap
    # must not be counted twice). Unassigned pixels are not confirmed BG.
    before_counts=np.bincount(result["before"].ravel(),minlength=len(keys)+1)
    after_counts=np.bincount(result["after"].ravel(),minlength=len(keys)+1)
    lines.append("Территории классов (объединение):")
    for i,key in enumerate(keys,1):
        old,new=int(before_counts[i]),int(after_counts[i])
        if old or new:
            lines.append("%s: %d → %d px"%(categories[key],old,new))
    old_total=int(before_counts[1:len(keys)+1].sum())
    new_total=int(after_counts[1:len(keys)+1].sum())
    lines.append("Размечено: %d → %d px"%(old_total,new_total))
    lines.append("Неразмечено (не подтверждённый фон): %d → %d px"%
                 (result["before"].size-old_total,result["after"].size-new_total))
    if not result["changes"]:lines.append("Нет изменений.")
    if ai_commit:lines.append("AI: подтверждение добавит геометрию и исходное AI Evidence в один черновик. До Save доступны Undo/Redo и совместимые AI Acceptance; прочие мутации заблокированы.")
    elif ai:lines.append("AI: только Preview для этого контекста.")
    elif result["policyMode"]=="transfer":lines.append("Изменённые доноры теряют прежний Intent; требуется повторная квалификация.")
    if "binding" in result and "lineage" in result["binding"]:
        binding=result["binding"]
        lines.append("Survivor ID: "+binding["survivorId"])
        for item in binding["lineage"]:
            lines.append("Lineage: "+", ".join(item["sourceIds"])+" → "+item["outputId"])
        lines.append("Изменённые и новые объекты получают UNKNOWN Intent; исходные ревизии сохраняются.")
    lines.append("Фон не подтверждается автоматически. Это локальный черновик, не допуск к обучению.")
    details.setPlainText("\n".join(lines));layout.addWidget(details)
    buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Close if (ai and not ai_commit) or not result["changes"] else
                              QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel)
    if (not ai or ai_commit) and result["changes"]:
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Применить в черновик")
    buttons.accepted.connect(dialog.accept);buttons.rejected.connect(dialog.reject);layout.addWidget(buttons)
    try:return dialog.exec()==QDialog.DialogCode.Accepted
    finally:dialog.deleteLater()


def run(window):
    c=window.canvas
    if window._job is not None or not window.asset or c.edit_block_reason or not c.intent_enabled:return
    try:
        if c.pointer_capture_active() or c.mask_operation is not None:
            raise ValueError("ISTE: завершите жест или сохраните операцию маски")
        manual=c.tool_mode=="DRAW" and len(c.pending)>=3
        shared_ready=can_shared(window)
        ai=not (manual or shared_ready) and window.can_accept_ai()
        if c.iste_pending_ai is not None and not (manual or ai or shared_ready or can_recover(window)):
            raise ValueError("ISTE: pending chain permits only replayable operations")
        if not (manual or shared_ready or ai):
            return recover_selected(window)
        authority=policy_context(window,choose=True)
        if authority is None:return
        sha,categories,has_attributes=authority
        if has_attributes:
            raise ValueError("ISTE: проект с типизированными атрибутами требует отдельного контракта переноса")
        source=copy.deepcopy(c._history_state())
        pending_evidence=copy.deepcopy(c.iste_pending_ai)
        guard=c.iste_guard
        pending=copy.deepcopy(c.pending)
        target=copy.deepcopy(window.asset)
        context=editor_context(window)
        image_key=c.image.cacheKey()
        category=c.category
        protected=frozenset(c.locked_objects|c.hidden_objects)
        if category not in categories:raise ValueError("ISTE: класс вне Semantic Policy")
        large=target["width"]*target["height"]>2_000_000
        if large and guard is None:
            raise ValueError("ISTE: для большого изображения требуется Protect и локальный Preview")
        request=window.ai_request_context() if ai else None
        proposal=window.ai_proposal if ai else None
        prompts=Prompts(tuple(c.ai_points),c.ai_box) if ai else None
        if ai and window.ai_roi_evidence is not None:
            raise ValueError("ISTE: AI ROI требует отдельной проверки восстановления координат")
        ai_commit=bool(ai and guard is not None and c.saved_intent_present and window.sc_source is None
                       and ((source[0]==target["objects"] and source[2]==c.saved_geometry_intent
                             and pending_evidence is None)
                            or (pending_evidence is not None and window._ai_draft_eligible())))
        def current():
            return (window._job is None and window.asset==target and editor_context(window)==context
                    and c.image.cacheKey()==image_key and c.category==category and c.intent_enabled
                    and not c.edit_block_reason and not c.pointer_capture_active()
                    and c._history_state()==source and c.pending==pending
                    and frozenset(c.locked_objects|c.hidden_objects)==protected
                    and c.iste_guard is guard and c.iste_pending_ai==pending_evidence
                    and (not (manual or shared_ready) or c.tool_mode=="DRAW")
                    and (not ai or (window.can_accept_ai() and window.ai_request_context()==request
                                   and window.ai_proposal==proposal))
                    and window.studio.get_asset(target["id"])==target
                    and policy_context(window,policy_sha=sha)==authority)
        modes=["Protect","Transfer"] if ai or manual else []
        if shared_ready:modes.extend(["Shared Boundary","Shared Boundary · General Trace"])
        if manual and can_identity(window,"split",partition=pending):
            modes.append("Split · Polygon")
        mode,ok=QInputDialog.getItem(window,"ISTE","Режим территории:",modes,0,False)
        if not ok or not current():return
        mode=mode.lower()
        if mode=="split · polygon":
            return identity_selected(window,"split",partition=pending)
        pair=None
        if mode in ("shared boundary","shared boundary · general trace"):
            eligible=[o for o in source[0] if o["id"] not in protected
                      and source[2].get(o["id"],{}).get("intent")=="REGION_CONTOUR"]
            first=_pick_region(window,eligible,categories,"Первая территория")
            if first is None or not current():return
            second=_pick_region(window,[o for o in eligible if o["categoryId"]!=first["categoryId"]],
                                categories,"Вторая территория (другой класс)")
            if second is None or not current():return
            pair=(first["id"],second["id"])
        candidate=None if pair else proposal.object() if ai else {"id":str(uuid.uuid4()),"categoryId":category,"points":pending}
        studio=window.studio
        def operation(control):
            if pair:
                return iste_spatial_candidate(source[0],target["width"],target["height"],categories,
                    source[2],protected,"shared_general" if mode.endswith("general trace") else "shared",
                    pair[0],other_id=pair[1],trace=pending,
                    checkpoint=control.checkpoint)
            identity=None
            if ai:
                identity,_=studio.segmentation_input(target["id"])
                control.checkpoint()
            result=iste_region_candidate(source[0],candidate,target["width"],target["height"],categories,
                                        source[2],protected,mode,checkpoint=control.checkpoint,
                                        proposal=proposal,prompts=prompts,expected_image=identity,preview=not large)
            if large:
                from backend.studio.cv2d_geometry import iste_local_preview
                result.update(iste_local_preview(source[0],result["objects"],target["width"],target["height"],
                                                 categories,result["changes"],checkpoint=control.checkpoint))
            control.checkpoint()
            return result
        def success(result):
            if not current():raise ValueError("ISTE: контекст изменился; результат отброшен")
            confirmed=_preview(window,result,categories,ai,ai_commit=ai_commit)
            if (ai and not ai_commit) or not confirmed or not result["changes"]:return
            if not current():raise ValueError("ISTE: контекст изменился после Preview")
            if ai_commit:
                from backend.studio.ai_provenance import prepare_iste,iste_intent_claims
                event=prepare_iste(proposal,prompts,mode,protected,sha,source[0],result["objects"])
                updates=iste_intent_claims(source[0],result["objects"],source[2],proposal,prompts)
                if c._commit_draft(result["objects"],intent_updates=updates,iste_tool="ISTE_AI",iste_pending=event):
                    c.changed.emit();c.update()
                    window.status.setText("ISTE AI: геометрия и Evidence в черновике. Save или Undo.")
                return
            # Existing history invalidates changed donor claims. DRAW is the actual
            # origin of the newly drawn region, not a new persisted ISTE operation code.
            updates=({change["id"]:source[2][change["id"]] for change in result["changes"]}
                     if pair else {result["targetId"]:{"intent":"REGION_CONTOUR","sourceTool":"DRAW"}})
            chain=bool(pair and (pending_evidence is not None or c.iste_chain_required or
                       (source[0]==target["objects"] and source[2]==c.saved_geometry_intent)))
            tool="ISTE_SPATIAL" if chain else "ISTE_EXPLICIT"
            evidence=result["binding"] if chain else None
            if not pair and guard is not None and (large or c.iste_chain_required or pending_evidence is not None):
                from backend.studio.cv2d_geometry import iste_manual_candidate
                out,updates,evidence=iste_manual_candidate(source[0],target["width"],target["height"],
                    categories,source[2],protected,"TRANSFER" if mode=="transfer" else "DRAW",candidate)
                if out!=result["objects"]:raise ValueError("ISTE_MANUAL_PREVIEW_MISMATCH")
                tool="ISTE_MANUAL"
            if c._commit_draft(result["objects"],intent_updates=updates,iste_tool=tool,iste_pending=evidence):
                c.pending=[];c.changed.emit();c.pendingChanged.emit();c.update()
                c.polygonFinished.emit()
                window.status.setText("ISTE · "+mode+" · локальный черновик; Save через существующий Task Evidence")
        window.start_job("Universal2D · ISTE Preview…",operation,success)
    except Exception as exc:window.show_error(exc)


def enable_protect(window):
    """Explicit, material-local development mode. Not a persisted policy flag."""
    c=window.canvas
    if (window._job is not None or window.dirty or c.has_unfinished_geometry()
            or c._undo or c._redo or (c.edit_block_reason and not (
                c.iste_chain_required and c.edit_block_reason=="ISTE: включите Protect для редактирования v9"))
            or c.mask_operation is not None):
        raise ValueError("ISTE: включайте режим на чистой сохранённой ревизии")
    if not c.saved_intent_present:
        raise ValueError("ISTE: требуется сохранённая Geometry Intent Evidence")
    scope=policy_context(window,choose=True)
    if scope is None:return None
    sha,categories,has_attributes=scope
    if has_attributes:
        raise ValueError("ISTE: типизированные атрибуты требуют контракта переноса")
    if any(c.geometry_intent.get(o["id"],{}).get("intent")!="REGION_CONTOUR" for o in c.objects):
        raise ValueError("ISTE: необходим подтверждённый region intent всех объектов")
    target=copy.deepcopy(window.asset)
    owners=(window.studio,window.session,window.authority)
    w,h=target["width"],target["height"]
    iste_validate_draft(c.objects,w,h,categories)

    def guard(objects,updates,tool):
        if (not c.intent_enabled or not c.saved_intent_present or c.edit_block_reason or window.asset!=target
                or (window.studio,window.session,window.authority)!=owners
                or window.studio.get_asset(target["id"])!=target
                or policy_context(window,policy_sha=sha)!=scope):
            raise ValueError("ISTE: изменился контекст режима; откройте материал повторно")
        old={o["id"]:o for o in c.objects}
        new={o["id"]:o for o in objects}
        protected=c.hidden_objects|c.locked_objects
        if any(old.get(i)!=new.get(i) for i in protected):
            raise ValueError("ISTE: защищённый объект изменён")
        if tool in ("DRAW","FREEHAND","BRUSH","ERASER","POLYGON_EDIT"):
            changed=[o for o in objects if old.get(o["id"])!=o]
            if len(changed)!=1 or set(old)-set(new):
                raise ValueError("ISTE: требуется одна редактируемая территория")
            candidate=changed[0]; identifier=candidate["id"]
            if identifier in old:
                if tool not in ("BRUSH","ERASER","POLYGON_EDIT"):
                    raise ValueError("ISTE: выбранный инструмент не поддерживает замену")
                if c.geometry_intent.get(identifier,{}).get("intent")!="REGION_CONTOUR":
                    raise ValueError("ISTE: сначала подтвердите исходный region intent")
            elif tool in ("ERASER","POLYGON_EDIT") or (updates or {}).get(identifier,{}).get("intent")!="REGION_CONTOUR":
                raise ValueError("ISTE: требуется явный region intent")
            result=iste_region_candidate(c.objects,candidate,w,h,categories,c.geometry_intent,
                                        protected,"protect",replace_existing=identifier in old,preview=False,
                                        polygon_edit=tool=="POLYGON_EDIT")
            out=result["objects"]
            if out==c.objects:
                return c.objects,None
            # Vertex editing is an explicit region operation, not a new origin.
            # Retain the existing known origin; do not invent MOVE/INSERT codes.
            claim=(copy.deepcopy(c.geometry_intent[identifier]) if tool=="POLYGON_EDIT"
                   else {"intent":"REGION_CONTOUR","sourceTool":tool})
            return out,{identifier:claim}
        if tool not in ("HISTORY","ISTE_EXPLICIT","ISTE_AI","ISTE_IDENTITY","ISTE_SPATIAL","ISTE_MANUAL","SAVE"):
            # Other tools may remove a region but must not silently create or
            # reclassify a territory without the region-specific route.
            if any(old.get(o["id"])!=o for o in objects):
                raise ValueError("ISTE: используйте Polygon, Lasso, Brush или явный Transfer")
        iste_validate_draft(objects,w,h,categories)
        return objects,updates

    # The same existing history slot can hold a single legacy event or a
    # canonical ordered chain. Rebuild from saved state on every extension.
    from backend.studio.cv2d_revision_draft import build_iste_operation_chain,verify_iste_operation_chain
    from backend.studio.training_class_mapping import canonical,digest,json_object
    identity,_=window.studio.segmentation_input(target["id"])
    with transaction(window.studio.db_path) as db:
        taxonomy_sha=revision_binding(db,target["id"],target["revision"])["sha"]
    base_objects=copy.deepcopy(target["objects"])
    base_claims=copy.deepcopy(c.saved_geometry_intent)
    def verify_chain(value,objects,claims):
        raw=canonical(value)
        verify_iste_operation_chain(raw,digest(raw),identity,taxonomy_sha,sha,categories,
            base_objects,base_claims,set(c.hidden_objects|c.locked_objects),objects,claims)
    def extend_chain(previous,event,objects,claims,*,kind="AI"):
        if previous is None:
            if c.objects!=base_objects or c.geometry_intent!=base_claims:
                raise ValueError("ISTE_CHAIN_BASE_CHANGED")
            operations=[]
        elif previous.get("schemaVersion")=="ISTE_OPERATION_CHAIN_CANDIDATE_1":
            verify_chain(previous,c.objects,c.geometry_intent)
            operations=[{"kind":entry["kind"],"evidence":entry["evidence"]} for entry in previous["operations"]]
        else:
            operations=[{"kind":"AI","evidence":previous}]
        operations.append({"kind":kind,"evidence":event})
        raw,_,after,intent=build_iste_operation_chain(identity,taxonomy_sha,sha,categories,
            base_objects,base_claims,set(c.hidden_objects|c.locked_objects),operations)
        if after!=objects or intent!=claims:
            raise ValueError("ISTE_CHAIN_HISTORY_MISMATCH")
        return json_object(raw)
    def prepare_manual(objects,tool):
        from backend.studio.cv2d_geometry import iste_manual_candidate
        old={o["id"]:o for o in c.objects};new={o["id"]:o for o in objects}
        if tool=="DELETE":
            removed=set(old)-set(new)
            if len(removed)!=1 or any(old.get(i)!=o for i,o in new.items()):
                raise ValueError("ISTE_MANUAL_DELETE_SCOPE")
            candidate=next(iter(removed))
            with transaction(window.studio.db_path) as db:
                if db.execute("SELECT 1 FROM assets WHERE parent_id=? LIMIT 1",(target["id"],)).fetchone():
                    raise ValueError("ISTE_IDENTITY_DEPENDENT_MATERIAL")
        else:
            changed=[o for o in objects if old.get(o["id"])!=o]
            if len(changed)!=1 or set(old)-set(new):
                raise ValueError("ISTE_MANUAL_SCOPE")
            candidate=changed[0]
        return iste_manual_candidate(c.objects,w,h,categories,c.geometry_intent,
                 set(c.hidden_objects|c.locked_objects),tool,candidate)
    def verify_base(objects,claims):
        if objects!=base_objects or claims!=base_claims:
            raise ValueError("ISTE_CHAIN_HISTORY_BASE_MISMATCH")
    guard.policy_sha=sha
    guard.large_image=w*h>2_000_000
    guard.verify_base=verify_base
    guard.prepare_manual=prepare_manual
    guard.extend_chain=extend_chain
    guard.verify_chain=verify_chain
    c.iste_guard=guard
    return sha


def can_recover(window):
    c=window.canvas
    return bool(c.iste_guard is not None and window.asset and window._job is None
                and all(c.geometry_intent.get(o["id"],{}).get("intent")=="REGION_CONTOUR" for o in c.objects)
                and not c.edit_block_reason and not c.has_unfinished_geometry()
                and c.mask_operation is None and 0<=c.selected_index<len(c.objects)
                and not c.object_protected(c.selected_index)
                and c.objects[c.selected_index].get("geometryType")=="MASK"
                and c.geometry_intent.get(c.objects[c.selected_index]["id"],{}).get("intent")=="REGION_CONTOUR")


def recover_selected(window):
    """Explicit representation-only conversion using the existing ISTE action."""
    if not can_recover(window):return
    c=window.canvas
    guard=c.iste_guard;scope=policy_context(window)
    sha,categories,has_attributes=scope
    if has_attributes:raise ValueError("ISTE: типизированные атрибуты не поддержаны")
    target=copy.deepcopy(window.asset);source=copy.deepcopy(c._history_state())
    pending_evidence=copy.deepcopy(c.iste_pending_ai)
    index=c.selected_index;obj=source[0][index]
    protected=frozenset(c.hidden_objects|c.locked_objects)
    context=editor_context(window);image_key=c.image.cacheKey()
    def current():
        return (can_recover(window) and c.iste_guard is guard
                and c.selected_index==index and window.asset==target
                and editor_context(window)==context and c.image.cacheKey()==image_key
                and c._history_state()==source and c.iste_pending_ai==pending_evidence
                and frozenset(c.hidden_objects|c.locked_objects)==protected
                and policy_context(window)==scope
                and window.studio.get_asset(target["id"])==target)
    def operation(control):
        return iste_recover_polygon(obj,target["width"],target["height"],categories,
                                    checkpoint=control.checkpoint)
    def success(result):
        if not current():raise ValueError("ISTE: контекст изменился")
        if result==obj:
            window.status.setText("ISTE: точный простой полигон не найден; RLE сохранён")
            return
        if QMessageBox.question(window,"ISTE · Polygon",
            "Найден точный контур (XOR = 0). Перейти к редактируемому полигону?")==QMessageBox.StandardButton.Yes:
            if not current():raise ValueError("ISTE: контекст изменился после подтверждения")
            objects=copy.deepcopy(source[0]);objects[index]=result
            updates={obj["id"]:source[2][obj["id"]]};evidence=None;tool="ISTE_EXPLICIT"
            if getattr(guard,"large_image",False) or c.iste_chain_required or pending_evidence is not None:
                from backend.studio.cv2d_geometry import iste_manual_candidate
                out,updates,evidence=iste_manual_candidate(source[0],target["width"],target["height"],
                    categories,source[2],protected,"RECOVER",obj["id"])
                if out!=objects:raise ValueError("ISTE_MANUAL_PREVIEW_MISMATCH")
                tool="ISTE_MANUAL"
            if c._commit_draft(objects,intent_updates=updates,iste_tool=tool,iste_pending=evidence):
                c.changed.emit();c.update()
                window.select_tool("MOVE")
                window.status.setText("ISTE: точный Polygon восстановлен; Undo доступен")
    window.start_job("ISTE · Exact Polygon…",operation,success)


def can_shared(window):
    c=window.canvas
    if (c.iste_guard is None or not window.asset or window._job is not None
            or c.edit_block_reason or c.pointer_capture_active()
            or c.tool_mode!="DRAW" or len(c.pending)<2 or c.mask_operation is not None):
        return False
    protected=c.hidden_objects|c.locked_objects
    return len({o["categoryId"] for o in c.objects if o["id"] not in protected
                and c.geometry_intent.get(o["id"],{}).get("intent")=="REGION_CONTOUR"})>=2


def _pick_region(window,objects,categories,title):
    if not objects:return None
    labels=["%d · %s · %s"%(i+1,categories[o["categoryId"]],o["id"]) for i,o in enumerate(objects)]
    label,ok=QInputDialog.getItem(window,"ISTE · Shared Boundary",title,labels,0,False)
    return objects[labels.index(label)] if ok else None


def morphology_selected(window,operation_name,*,canvas_seed=None):
    """Existing object-menu action: compute, exact preview, one atomic draft edit."""
    c=window.canvas
    if (c.iste_guard is None or not window.asset or window._job is not None
            or c.edit_block_reason or c.has_unfinished_geometry() or c.mask_operation is not None
            or not 0<=c.selected_index<len(c.objects) or c.object_protected(c.selected_index)):
        raise ValueError("ISTE: выберите доступную территорию")
    guard=c.iste_guard;scope=policy_context(window)
    sha,categories,has_attributes=scope
    if has_attributes:raise ValueError("ISTE: типизированные атрибуты не поддержаны")
    target=copy.deepcopy(window.asset);source=copy.deepcopy(c._history_state())
    pending_evidence=copy.deepcopy(c.iste_pending_ai)
    chain=bool(pending_evidence is not None or (source[0]==target["objects"] and source[2]==c.saved_geometry_intent))
    if operation_name in ("gap","fill") and not chain:
        raise ValueError("ISTE: сохраните ручной черновик перед Fill / Gap")
    index=c.selected_index;identifier=source[0][index]["id"]
    protected=frozenset(c.hidden_objects|c.locked_objects)
    context=editor_context(window);image_key=c.image.cacheKey()
    def current():
        return (window._job is None and c.iste_guard is guard and c.selected_index==index
                and window.asset==target and editor_context(window)==context
                and c.image.cacheKey()==image_key and not c.edit_block_reason
                and not c.has_unfinished_geometry() and c._history_state()==source and c.iste_pending_ai==pending_evidence
                and frozenset(c.hidden_objects|c.locked_objects)==protected
                and policy_context(window)==scope and window.studio.get_asset(target["id"])==target)
    radius=seed=other_id=None
    if operation_name in ("gap","fill"):
        if operation_name=="gap":
            obj=source[0][index]
            other=_pick_region(window,[o for o in source[0] if o["id"] not in protected
                        and o["categoryId"]!=obj["categoryId"]],categories,"Вторая территория зазора")
            if other is None or not current():return
            other_id=other["id"]
        if canvas_seed is None:
            def picked(point):
                if not current():raise ValueError("ISTE: контекст выбора точки изменился")
                launch(point)
        else:
            seed=canvas_seed
    else:
        radius,ok=QInputDialog.getInt(window,"ISTE","Радиус (px), вся территория:",1,1,16)
        if not ok or not current():return
    def operation(control):
        return iste_spatial_candidate(source[0],target["width"],target["height"],categories,
                    source[2],protected,operation_name,identifier,radius=radius,seed=seed,other_id=other_id,
                    checkpoint=control.checkpoint)
    def success(result):
        if not current():raise ValueError("ISTE: контекст изменился")
        if not _preview(window,result,categories,False) or not result["changes"]:return
        if not current():raise ValueError("ISTE: контекст изменился после Preview")
        updates={change["id"]:source[2][change["id"]] for change in result["changes"]}
        if c._commit_draft(result["objects"],intent_updates=updates,iste_tool="ISTE_SPATIAL" if chain else "ISTE_EXPLICIT",
                           iste_pending=result["binding"] if chain else None):
            c.changed.emit();c.update()
            window.status.setText("ISTE · "+operation_name+" · локальный черновик; Undo доступен")
    def launch(point):
        nonlocal seed
        seed=point
        window.start_job("ISTE · "+operation_name+"…",operation,success)
    if operation_name in ("gap","fill") and canvas_seed is None:
        c.iste_seed_request=picked
        c.setFocus()
        window.status.setText("ISTE: щёлкните внутри незанятой области (Esc — отмена)")
    else:
        launch(seed)

def can_identity(window,operation_name,*,partition=None):
    """Narrow native candidate scope; no implicit reference/attribute transfer."""
    c=window.canvas
    if (operation_name not in ("merge","split") or c.iste_guard is None
            or not callable(getattr(c.iste_guard,"extend_chain",None))
            or not window.asset or window._job is not None or c.edit_block_reason
            or (c.has_unfinished_geometry() and not (operation_name=="split" and partition is not None
                    and c.tool_mode=="DRAW" and c.pending==partition and len(partition)>=3
                    and not c.pointer_capture_active())) or c.mask_operation is not None
            or not 0<=c.selected_index<len(c.objects) or c.object_protected(c.selected_index)
            or any(c.geometry_intent.get(o["id"],{}).get("intent")!="REGION_CONTOUR" for o in c.objects)):
        return False
    if c.iste_pending_ai is None and (c.objects!=window.asset["objects"]
                                     or c.geometry_intent!=c.saved_geometry_intent):
        return False
    selected=c.objects[c.selected_index]
    return operation_name=="split" or any(o["id"]!=selected["id"] and o["categoryId"]==selected["categoryId"]
        and o["id"] not in (c.hidden_objects|c.locked_objects)
        and c.geometry_intent[o["id"]]==c.geometry_intent[selected["id"]] for o in c.objects)


def identity_selected(window,operation_name,*,partition=None):
    """Use existing selection, preview, worker and atomic Canvas history."""
    from backend.studio.cv2d_geometry import iste_identity_candidate,iste_identity_claims,semantic_mask
    from backend.studio.geometry import coco_stats,mask_from_array
    if not can_identity(window,operation_name,partition=partition):
        raise ValueError("ISTE: требуется доступная территория и совместимый черновик")
    c=window.canvas;guard=c.iste_guard;scope=policy_context(window)
    sha,categories,has_attributes=scope
    if has_attributes:raise ValueError("ISTE: типизированные атрибуты не поддержаны")
    target=copy.deepcopy(window.asset);source=copy.deepcopy(c._history_payload())
    index=c.selected_index;obj=source[0][index]
    protected=frozenset(c.hidden_objects|c.locked_objects)
    context=editor_context(window);image_key=c.image.cacheKey()
    w,h=target["width"],target["height"]
    large=w*h>2_000_000
    with transaction(window.studio.db_path) as db:
        if db.execute("SELECT 1 FROM assets WHERE parent_id=? LIMIT 1",(target["id"],)).fetchone():
            raise ValueError("ISTE_IDENTITY_DEPENDENT_MATERIAL")
    def current():
        return (can_identity(window,operation_name,partition=partition) and c.iste_guard is guard and c.selected_index==index
                and window.asset==target and editor_context(window)==context
                and c.image.cacheKey()==image_key and c._history_payload()==source
                and frozenset(c.hidden_objects|c.locked_objects)==protected
                and policy_context(window)==scope and window.studio.get_asset(target["id"])==target)
    ids=[obj["id"]];new_id=new_category=selector=None
    if operation_name=="merge":
        choices=[o for o in source[0] if o["id"]!=obj["id"] and o["id"] not in protected
                 and o["categoryId"]==obj["categoryId"] and source[2][o["id"]]==source[2][obj["id"]]]
        other=_pick_region(window,choices,categories,"Объединить с объектом (выбранный ID сохраняется)")
        if other is None or not current():return
        ids.append(other["id"])
    elif partition is not None:
        new_id=str(uuid.uuid4());new_category=obj["categoryId"]
        # Exact canonical polygon support selects the part receiving new ID.
        from backend.studio.cv2d_geometry import iste_partition_selector
        selector=iste_partition_selector(partition,w,h,obj["categoryId"],categories)
    else:
        axis,ok=QInputDialog.getItem(window,"ISTE · Split","Линия разделения:",["X","Y"],0,False)
        if not ok or not current():return
        if axis not in ("X","Y"):raise ValueError("ISTE_SPLIT_AXIS")
        x,y,bw,bh=coco_stats(obj,w,h,decode_mask=not large)["bbox"]
        low,high=(int(x)+1,int(x+bw)-1) if axis=="X" else (int(y)+1,int(y+bh)-1)
        if low>high:raise ValueError("ISTE_SPLIT_EMPTY")
        cut,ok=QInputDialog.getInt(window,"ISTE · Split","Координата разделения (px); правая/нижняя часть получает новый ID",
                                   (low+high)//2,low,high)
        if not ok or not current():return
        new_id=str(uuid.uuid4());new_category=obj["categoryId"]
        if large:
            from backend.studio.iste_geometry import encode,Budget
            spans=[(cut*h,w*h)] if axis=="X" else ((col*h+cut,(col+1)*h) for col in range(w))
            m=encode(h,w,spans,Budget(50_000_000,50_000_000))
            selector={"size":[h,w],"counts":m.counts}
        else:
            mask=np.zeros((h,w),np.uint8)
            if axis=="X":mask[:,cut:]=1
            else:mask[cut:,:]=1
            selector=mask_from_array(mask,w,h)
    def operation(control):
        result=iste_identity_candidate(source[0],w,h,categories,source[2],protected,
              operation_name,ids,obj["id"],new_id=new_id,new_category=new_category,selector=selector,
              checkpoint=control.checkpoint)
        old={o["id"]:o for o in source[0]};new={o["id"]:o for o in result["objects"]}
        changes=[]
        for i in dict.fromkeys([*old,*new]):
            if old.get(i)==new.get(i):continue
            changes.append({"id":i,"categoryId":(new.get(i) or old[i])["categoryId"],
                            "before":coco_stats(old[i],w,h,decode_mask=not large)["area"] if i in old else 0,
                            "after":coco_stats(new[i],w,h,decode_mask=not large)["area"] if i in new else 0})
        if large:
            from backend.studio.cv2d_geometry import iste_local_preview
            preview=iste_local_preview(source[0],result["objects"],w,h,categories,changes,checkpoint=control.checkpoint)
        else:
            indices={k:i+1 for i,k in enumerate(sorted(categories))}
            before,_=semantic_mask(source[0],w,h,indices,checkpoint=control.checkpoint)
            after,_=semantic_mask(result["objects"],w,h,indices,checkpoint=control.checkpoint)
            preview={"before":before,"after":after}
        return dict(result,**preview,changes=changes,policyMode=operation_name,
                    candidatePixels=sum(v["after"] for v in changes))
    def success(result):
        if not current():raise ValueError("ISTE: контекст изменился")
        if not _preview(window,result,categories,False):return
        if not current():raise ValueError("ISTE: контекст изменился после Preview")
        updates=iste_identity_claims(source[0],result["objects"],source[2])
        if c._commit_draft(result["objects"],intent_updates=updates,iste_tool="ISTE_IDENTITY",
                           iste_pending=result["binding"]):
            if partition is not None:
                c.pending=[];c.pendingChanged.emit()
            c.changed.emit();c.update()
            window.status.setText("ISTE · "+operation_name+" · Lineage в черновике; Save или Undo")
    window.start_job("ISTE · "+operation_name+"…",operation,success)
