"""Developer-only Concept tab using existing Canvas, job and DRAFT lifecycle."""
import os
import sys
from PySide6.QtWidgets import QLabel,QComboBox,QLineEdit,QDoubleSpinBox,QPushButton
from PySide6.QtGui import QImage

def enabled():
    return not getattr(sys,"frozen",False) and os.environ.get("MLF_SAM3_DEV")=="1"

def config():
    result={key:os.environ.get(env,"") for key,env in
            (("source","MLF_SAM3_SOURCE"),("checkpoint","MLF_SAM3_CHECKPOINT"),
             ("expected_sha","MLF_SAM3_SHA256"),("license_ack","MLF_SAM3_LICENSE_ACK"))}
    if not all(result.values()):raise ValueError("SAM3 developer runtime configuration is incomplete")
    return result

def install(window,layout):
    window.concept_batch=None;window.concept_epoch=None;window.concept_context=None
    label=QLabel("SAM 3 · developer evaluation only · CUDA")
    label.setWordWrap(True);layout.addWidget(label)
    window.concept_mode=QComboBox();window.concept_mode.addItem("Text concept","TEXT")
    window.concept_mode.addItem("Visual exemplar (AI box)","BOX");layout.addWidget(window.concept_mode)
    window.concept_text=QLineEdit();window.concept_text.setMaxLength(256)
    window.concept_text.setPlaceholderText("English concept, e.g. leaf");layout.addWidget(window.concept_text)
    window.concept_threshold=QDoubleSpinBox();window.concept_threshold.setRange(.05,.95)
    window.concept_threshold.setSingleStep(.05);window.concept_threshold.setValue(.5)
    window.concept_threshold.setPrefix("Score: ");layout.addWidget(window.concept_threshold)
    window.concept_run=QPushButton("Найти экземпляры SAM 3");window.concept_run.setObjectName("concept_run")
    window.concept_run.clicked.connect(lambda:run(window));layout.addWidget(window.concept_run)
    window.concept_select=QComboBox();window.concept_select.setPlaceholderText("Выберите экземпляр")
    window.concept_select.currentIndexChanged.connect(lambda i:select(window,i));layout.addWidget(window.concept_select)
    window.concept_accept=QPushButton("Принять выбранный в DRAFT");window.concept_accept.clicked.connect(lambda:accept(window))
    layout.addWidget(window.concept_accept)
    window.concept_reject=QPushButton("Сбросить предложения");window.concept_reject.clicked.connect(window.clear_ai)
    layout.addWidget(window.concept_reject)
    note=QLabel("Выберите категорию проекта. Текст или AI box задаёт поиск, но не определяет класс автоматически. Принятие только одного экземпляра; затем новый запрос.")
    note.setWordWrap(True);layout.addWidget(note);layout.addStretch()
    for signal in (window.concept_mode.currentIndexChanged,window.concept_text.textChanged,window.concept_threshold.valueChanged):
        signal.connect(lambda *_:changed(window))

def reset(window):
    if not hasattr(window,"concept_select"):return
    if window.concept_batch is not None:
        window.canvas.ai_preview=QImage();window.canvas.update()
    window.concept_batch=None;window.concept_epoch=None;window.concept_context=None
    window.concept_select.blockSignals(True)
    try:window.concept_select.clear()
    finally:window.concept_select.blockSignals(False)

def changed(window):
    reset(window);window.update_state()

def allowed(window):
    from desktop.smart_contour_ui import allowed as editor_allowed
    return enabled() and not window.canvas.saved_geometry_intent and editor_allowed(window)

def update(window):
    if not hasattr(window,"concept_select"):return
    from desktop.smart_contour_ui import editor_context
    if window.concept_batch is not None and (window.concept_epoch!=window._ai_epoch
            or window.concept_context!=editor_context(window)):
        reset(window)
    ready=allowed(window)
    text_mode=window.concept_mode.currentData()=="TEXT"
    window.concept_text.setEnabled(text_mode and window._job is None)
    window.concept_run.setEnabled(bool(ready and (window.concept_text.text().strip() if text_mode else window.canvas.ai_box)))
    has=bool(ready and window.concept_batch is not None and window.concept_batch.proposals)
    window.concept_select.setEnabled(has)
    window.concept_accept.setEnabled(has and window.concept_select.currentIndex()>=0)

def run(window):
    window.update_state()
    if not allowed(window) or not window.concept_run.isEnabled():return
    from backend.studio.concept_segmentation import ConceptPrompt
    try:runtime=config()
    except ValueError as exc:window.show_error(exc);return
    mode=window.concept_mode.currentData();text=window.concept_text.text().strip()
    threshold=window.concept_threshold.value()
    prompt=ConceptPrompt(text=text if mode=="TEXT" else None,
        example_box=tuple(window.canvas.ai_box) if mode=="BOX" else None,threshold=threshold)
    identifier,revision=window.asset["id"],window.asset["revision"];category=window.category.currentData()
    from desktop.smart_contour_ui import editor_context
    window.clear_ai();epoch=window._ai_epoch
    context=editor_context(window);studio,sam=window.studio,window.sam
    window.concept_epoch=epoch
    def operation(control):
        identity,png=studio.segmentation_input(identifier)
        if identity.revision!=revision:raise ValueError("Stale concept request")
        prompt.validate(identity)
        control.progress("SAM 3 CUDA · concept inference")
        return sam.predict_concepts(runtime,identity,png,category,prompt,control)
    def success(batch):
        if (not allowed(window) or editor_context(window)!=context or window.concept_epoch!=epoch
                or window.asset["id"]!=identifier
                or window.asset["revision"]!=revision or window.category.currentData()!=category
                or window.concept_mode.currentData()!=mode or window.concept_text.text().strip()!=text
                or window.concept_threshold.value()!=threshold or window.studio.get_asset(identifier)["revision"]!=revision):
            window.status.setText("Устаревшие SAM 3 предложения отброшены");return
        if (batch.image.asset_id,batch.image.revision,batch.category,batch.prompt)!=(identifier,revision,category,prompt):
            window.status.setText("Устаревшие SAM 3 предложения отброшены");return
        window.concept_batch=batch;window.concept_epoch=epoch;window.concept_context=context
        window.concept_select.blockSignals(True)
        try:
            for i,p in enumerate(batch.proposals):window.concept_select.addItem(f"{i+1}. score {p.score:.3f}")
            window.concept_select.setCurrentIndex(-1)
        finally:window.concept_select.blockSignals(False)
        window.update_state()
        window.status.setText(f"SAM 3: {len(batch.proposals)} предложений; проверьте вручную. Отсутствие предложений не означает отсутствие объектов.")
    window.start_job("SAM 3 concept…",operation,success)

def select(window,index):
    from desktop.smart_contour_ui import editor_context
    batch=window.concept_batch
    if not allowed(window) or batch is None or window.concept_epoch!=window._ai_epoch:return
    if getattr(window,"concept_context",None)!=editor_context(window):
        reset(window);window.update_state();return
    if 0<=index<len(batch.proposals):window.canvas.show_proposal(batch.proposals[index])
    else:window.canvas.ai_preview=QImage();window.canvas.update()
    window.update_state()

def accept(window):
    window.update_state();batch=window.concept_batch
    if not window.concept_accept.isEnabled() or batch is None or not allowed(window):return
    from desktop.smart_contour_ui import editor_context
    if (getattr(window,"concept_context",None)!=editor_context(window)
            or window.concept_epoch!=window._ai_epoch or batch.image.asset_id!=window.asset["id"]
            or batch.image.revision!=window.asset["revision"] or batch.category!=window.category.currentData()):
        window.clear_ai();return
    try:
        result=window.studio.accept_proposal(batch.proposals[window.concept_select.currentIndex()],concept_prompt=batch.prompt)
        if window.reload_published_asset(result):
            window.overlay.setCurrentIndex(window.overlay.findData("ALL_MASKS"))
            window.status.setText("SAM 3: выбранный экземпляр сохранён в DRAFT; требуется проверка.")
    except Exception as exc:window.clear_ai();window.show_error(exc)
