"""Native MOCK role routes for app-managed Keypoints, no recovery paths or hash entry."""
import json
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QLabel,QListWidget,QComboBox,
    QPlainTextEdit,QPushButton,QLineEdit,QMessageBox,QHBoxLayout)
from backend.studio.cv2d_keypoint_managed import entries,publish_current_policy,review_current,review_preview,revoke_current
from backend.studio.project_taxonomy import TAXONOMY_ADMINS
from backend.studio.mock_review import REVIEWERS
from desktop.keypoint_augmentation import KeypointAugmentationDialog


class ManagedKeypointsDialog(QDialog):
    def __init__(self,authority,identity,*,admin=False,parent=None):
        super().__init__(parent)
        self.authority,self.identity,self.admin=authority,identity,admin
        self.project=(TAXONOMY_ADMINS if admin else REVIEWERS)[identity]
        self.setWindowTitle("MOCK · Keypoints · "+("Схемы" if admin else "Проверка"))
        self.resize(780,640)
        layout=QVBoxLayout(self)
        layout.addWidget(QLabel(identity+" · "+self.project))
        self.queue=QListWidget();layout.addWidget(self.queue,1)
        self.policies=QComboBox();layout.addWidget(self.policies)
        self.detail=QPlainTextEdit();self.detail.setReadOnly(True);layout.addWidget(self.detail,2)
        self.comment=QLineEdit();self.comment.setPlaceholderText("Комментарий (обязателен при возврате или отзыве)")
        self.comment.setMaxLength(2000);layout.addWidget(self.comment)
        self.preview=QPushButton("Просмотреть изображение и точки");layout.addWidget(self.preview)
        self.preview.clicked.connect(self.inspect_image)
        actions=QHBoxLayout()
        self.publish=QPushButton("Утвердить схему MOCK");self.claim=QPushButton("Принять к проверке")
        self.approve=QPushButton("Утвердить MOCK");self.reject_revision=QPushButton("Вернуть на доработку")
        self.revoke=QPushButton("Отозвать одобрение")
        for button,callback in ((self.publish,self.publish_policy),(self.claim,lambda:self.review(None)),
               (self.approve,lambda:self.review("APPROVED")),(self.reject_revision,lambda:self.review("CHANGES_REQUESTED")),(self.revoke,self.revoke_approval)):
            actions.addWidget(button);button.clicked.connect(callback)
        layout.addLayout(actions)
        refresh=QPushButton("Обновить");refresh.clicked.connect(self.reload);layout.addWidget(refresh)
        self.publish.setVisible(admin);self.policies.setVisible(admin)
        for widget in (self.claim,self.approve,self.reject_revision,self.revoke,self.preview,self.comment):widget.setVisible(not admin)
        self.queue.currentRowChanged.connect(self.inspect)
        self.policies.currentIndexChanged.connect(self.sync)
        self.rows=[];self.verified=None;self.reload()

    def selected(self):
        index=self.queue.currentRow()
        return self.rows[index] if 0<=index<len(self.rows) else None

    def reload(self):
        self.verified=None
        self.comment.clear()
        self.queue.clear();self.rows=[]
        self.detail.clear()
        try:
            self.rows=[r for r in entries(self.authority,self.project) if self.admin or r["receipt"] is not None]
            for row in self.rows:
                self.queue.addItem(f'{row["name"]} · r{row["revision"]} · {row["state"]} · {row["session"].user_id}')
        except Exception as exc:self.detail.setPlainText(str(exc))
        if self.rows:self.queue.setCurrentRow(0)
        else:self.sync()

    def inspect(self,*_):
        row=self.selected()
        self.verified=None
        self.comment.clear()
        self.policies.clear();self.detail.clear()
        if row:
            for p in row["policies"]:
                self.policies.addItem(p["domain"]+(" · утверждена" if p["current"]==p["sha"] else " · черновик"),p["sha"])
            if not self.admin:
                try:
                    from backend.studio.cv2d_submission import _read
                    payload=_read(review_preview(row))
                    annotation=json.loads(payload["annotation.json"])
                    evidence=json.loads(payload["task-evidence.json"])
                    lineage=json.loads(payload["metadata.json"])["keypoints"].get("isteLineage")
                    from backend.studio.project_taxonomy import descriptor_from_bytes
                    from backend.studio.typed_attributes import observation_definitions
                    _,snapshot=descriptor_from_bytes(payload["taxonomy.json"])
                    ids={r["instanceId"] for r in evidence["landmarkContent"]["instances"]}
                    fields=observation_definitions(snapshot,annotation["objects"],ids)
                    observed=annotation["attributes"]["instances"]
                    observations={identifier:{field["attributeId"]:observed.get(identifier,{}).get(field["attributeId"])
                        for field in definitions} for identifier,definitions in fields.items() if definitions}
                    detail={"taskEvidence":evidence,"attributes":annotation["attributes"],"observations":observations}
                    if lineage is not None:
                        detail["isteLineage"]={"schemaVersion":lineage["schemaVersion"],
                            "operationCount":sum(op is not None for op in lineage["operations"]),"anchor":evidence["isteAncestor"]}
                    self.detail.setPlainText(json.dumps(detail,ensure_ascii=False,indent=2))
                    self.verified=row
                except Exception as exc:
                    self.detail.setPlainText("Не удалось проверить выбранную ревизию. "
                        "Обновите очередь; действия проверки недоступны.\n"+str(exc))
        self.sync()

    def sync(self,*_):
        row=self.selected()
        policy=next((p for p in row["policies"] if p["sha"]==self.policies.currentData()),None) if row else None
        if self.admin and policy:
            raw=json.loads(policy["raw"])
            self.detail.setPlainText(json.dumps({"landmarkDefinitions":policy["definition"],
                **({"transformPolicy":raw["transformPolicy"]} if "transformPolicy" in raw else {})},ensure_ascii=False,indent=2))
        self.publish.setEnabled(bool(self.admin and policy and policy["current"]!=policy["sha"]))
        verified=bool(not self.admin and row is not None and self.verified is row)
        self.preview.setEnabled(verified)
        self.claim.setEnabled(bool(verified and row["state"]=="PENDING_REVIEW"))
        claimed=bool(verified and row["state"]=="IN_REVIEW" and row["reviewer"]==self.identity)
        self.approve.setEnabled(claimed);self.reject_revision.setEnabled(claimed)
        self.revoke.setEnabled(bool(verified and row["state"]=="APPROVED"))
        self.comment.setEnabled(verified)

    def inspect_image(self):
        row=self.selected()
        if row is None or self.verified is not row:return
        try:
            review_preview(row)
            from backend.studio.cv2d_keypoint_import import read_keypoint_coco_preview
            from desktop.keypoint_coco_preview import KeypointsCocoPreviewDialog
            preview=read_keypoint_coco_preview(row["root"],row["session"],row["identifier"],
                row["revision"],row["evidenceSha256"],all_policies=True)
            dialog=KeypointsCocoPreviewDialog(self,preview)
            dialog.export_button.hide();dialog.exec()
        except Exception as exc:
            self.verified=None
            self.detail.setPlainText("Не удалось проверить выбранную ревизию. "
                "Обновите очередь; действия проверки недоступны.\n"+str(exc))
            self.sync()
            QMessageBox.warning(self,"Keypoints",str(exc))

    def run_action(self,operation):
        dialog=KeypointAugmentationDialog(self,operation,title="Keypoints · MOCK",label="Keypoints publication")
        dialog.exec()
        if dialog.job.error:QMessageBox.warning(self,"Keypoints",str(dialog.job.error))
        self.reload()

    def publish_policy(self):
        row=self.selected();sha=self.policies.currentData()
        if not self.publish.isEnabled():return
        if QMessageBox.question(self,"Keypoints","Подтверждаете соответствие схемы категории и указанных преобразований анатомической семантике и правилам разметки MOCK? Другие MOCK-клиенты остановлены.")!=QMessageBox.StandardButton.Yes:return
        self.run_action(lambda control:publish_current_policy(row,self.identity,sha,
            checkpoint=control.checkpoint,before_publish=control.publish))

    def review(self,decision):
        row=self.selected();comment=self.comment.text()
        action={None:self.claim,"APPROVED":self.approve,"CHANGES_REQUESTED":self.reject_revision}.get(decision)
        if self.admin or row is None or self.verified is not row or action is None or not action.isEnabled():return
        if decision=="CHANGES_REQUESTED" and not comment.strip():
            QMessageBox.warning(self,"Keypoints","Укажите причину возврата.");return
        if QMessageBox.question(self,"Keypoints","Подтвердить действие независимого MOCK reviewer? Другие MOCK-клиенты остановлены.")!=QMessageBox.StandardButton.Yes:return
        self.run_action(lambda control:review_current(row,self.identity,decision,comment,
            checkpoint=control.checkpoint,before_publish=control.publish))

    def revoke_approval(self):
        if not self.revoke.isEnabled():return
        row=self.selected();reason=self.comment.text()
        if not reason.strip():
            QMessageBox.warning(self,"Keypoints","Укажите причину отзыва.");return
        if QMessageBox.question(self,"Keypoints","Отозвать одобрение текущей ревизии? "
                "История сохранится; новые датасеты и аугментация этой ревизии будут заблокированы. "
                "Другие MOCK-клиенты остановлены.")!=QMessageBox.StandardButton.Yes:return
        self.run_action(lambda control:revoke_current(row,self.identity,reason,
            checkpoint=control.checkpoint,before_publish=control.publish))
