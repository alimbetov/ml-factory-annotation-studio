"""Explicit ISTE candidate action in the existing MOCK Canvas.

No persistent exclusive-policy flag, no alternate history or writer.
AI is preview-only until multi-object evidence is approved.
"""
import copy
import uuid

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (QDialog,QDialogButtonBox,QHBoxLayout,QLabel,QVBoxLayout,
                               QInputDialog,QPlainTextEdit)

from backend.studio.cv2d_geometry import iste_region_candidate
from backend.studio.cv2d_policy_authority import list_current
from backend.studio.db import transaction
from backend.studio.semantic_binding import revision_binding
from backend.studio.typed_attributes import definitions
from backend.studio.segmentation import Prompts
from desktop.smart_contour_ui import editor_context


def policy_context(window):
    asset=window.asset
    if not asset or not window.canvas.intent_enabled or asset["status"]!="DRAFT":
        raise ValueError("ISTE: требуется versioned DRAFT")
    policies=list_current(window.authority,window.session)
    if len(policies)!=1 or policies[0][1]["taskProfile"]!="SEMANTIC_SEGMENTATION":
        raise ValueError("ISTE: требуется одна текущая Semantic Policy, без смешанных профилей")
    sha,policy=policies[0]
    if policy.get("semanticPolicy")!="UNION_REJECT_IGNORE_V1":
        raise ValueError("ISTE: несовместимая Semantic Policy")
    snapshot=window._pinned_taxonomy
    if not snapshot: raise ValueError("ISTE: нет закреплённой таксономии")
    with transaction(window.studio.db_path) as db:
        pin=revision_binding(db,asset["id"],asset["revision"])
        if pin is None or pin["sha"]!=policy["taxonomySha256"]:
            raise ValueError("ISTE: таксономия ревизии устарела")
    # Existing semantic policy is a scope gate, not persisted ISTE authority.
    codes={c["category_code"] for c in policy["classes"]}
    categories={c["categoryId"]:window.canvas.categories[c["categoryId"]]
                for c in snapshot["categories"] if c["code"] in codes
                and c["categoryId"] in window.canvas.categories}
    if not categories: raise ValueError("ISTE: нет допустимых классов")
    return sha,categories,bool(definitions(snapshot))


def _preview(window,result,categories,ai):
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
    for change in result["changes"]:
        lines.append("%s · %s: %d → %d px"%(change["id"],categories[change["categoryId"]],
                                          change["before"],change["after"]))
    if not result["changes"]:lines.append("Нет изменений.")
    if ai:lines.append("AI: только Preview. Сохранение требует согласованного AI Evidence.")
    elif result["policyMode"]=="transfer":lines.append("Изменённые доноры теряют прежний Intent; требуется повторная квалификация.")
    lines.append("Фон не подтверждается автоматически. Это локальный черновик, не допуск к обучению.")
    details.setPlainText("\n".join(lines));layout.addWidget(details)
    buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Close if ai or not result["changes"] else
                              QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel)
    if not ai and result["changes"]:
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
        ai=not manual and window.can_accept_ai()
        if not (manual or ai):return
        authority=policy_context(window)
        sha,categories,has_attributes=authority
        if has_attributes:
            raise ValueError("ISTE: проект с типизированными атрибутами требует отдельного контракта переноса")
        source=copy.deepcopy(c._history_state())
        pending=copy.deepcopy(c.pending)
        target=copy.deepcopy(window.asset)
        context=editor_context(window)
        image_key=c.image.cacheKey()
        category=c.category
        protected=frozenset(c.locked_objects|c.hidden_objects)
        if category not in categories:raise ValueError("ISTE: класс вне Semantic Policy")
        if target["width"]*target["height"]>2_000_000:raise ValueError("ISTE_EDITOR_PREVIEW_LIMIT")
        request=window.ai_request_context() if ai else None
        proposal=window.ai_proposal if ai else None
        prompts=Prompts(tuple(c.ai_points),c.ai_box) if ai else None
        if ai and window.ai_roi_evidence is not None:
            raise ValueError("ISTE: AI ROI требует отдельной проверки восстановления координат")
        def current():
            return (window._job is None and window.asset==target and editor_context(window)==context
                    and c.image.cacheKey()==image_key and c.category==category and c.intent_enabled
                    and not c.edit_block_reason and not c.pointer_capture_active()
                    and c._history_state()==source and c.pending==pending
                    and frozenset(c.locked_objects|c.hidden_objects)==protected
                    and (not manual or c.tool_mode=="DRAW")
                    and (not ai or (window.can_accept_ai() and window.ai_request_context()==request
                                   and window.ai_proposal==proposal))
                    and window.studio.get_asset(target["id"])==target
                    and policy_context(window)==authority)
        mode,ok=QInputDialog.getItem(window,"ISTE","Режим территории:",["Protect","Transfer"],0,False)
        if not ok or not current():return
        mode=mode.lower()
        candidate=proposal.object() if ai else {"id":str(uuid.uuid4()),"categoryId":category,"points":pending}
        studio=window.studio
        def operation(control):
            identity=None
            if ai:
                identity,_=studio.segmentation_input(target["id"])
                control.checkpoint()
            result=iste_region_candidate(source[0],candidate,target["width"],target["height"],categories,
                                        source[2],protected,mode,checkpoint=control.checkpoint,
                                        proposal=proposal,prompts=prompts,expected_image=identity)
            control.checkpoint()
            return result
        def success(result):
            if not current():raise ValueError("ISTE: контекст изменился; результат отброшен")
            confirmed=_preview(window,result,categories,ai)
            if ai or not confirmed or not result["changes"]:return
            if not current():raise ValueError("ISTE: контекст изменился после Preview")
            # Existing history invalidates changed donor claims. DRAW is the actual
            # origin of the newly drawn region, not a new persisted ISTE operation code.
            updates={result["targetId"]:{"intent":"REGION_CONTOUR","sourceTool":"DRAW"}}
            if c._commit_draft(result["objects"],intent_updates=updates):
                c.pending=[];c.changed.emit();c.pendingChanged.emit();c.update()
                c.polygonFinished.emit()
                window.status.setText("ISTE · "+mode+" · локальный черновик; Save через существующий Task Evidence")
        window.start_job("Universal2D · ISTE Preview…",operation,success)
    except Exception as exc:window.show_error(exc)
