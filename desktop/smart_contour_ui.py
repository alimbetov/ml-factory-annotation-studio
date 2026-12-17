"""Native Smart Contour controls; reuse manual AI worker and acceptance."""
from PySide6.QtWidgets import QComboBox,QCheckBox,QDoubleSpinBox,QPushButton,QLabel
from PySide6.QtGui import QImage
from desktop.studio_icons import icon_button

def install(window,layout):
    window.sc_source=None
    window.sc_candidates=()
    window.sc_context=None
    label=QLabel("Smart Contour · Experimental")
    label.setWordWrap(True); layout.addWidget(label)
    window.sc_profile=QComboBox()
    window.sc_profile.setObjectName("smart_contour_profile")
    for title,code in (("Все контуры","UNIVERSAL"),("Трещины","CRACK"),("Пятна","SPOT"),("Силуэты","SILHOUETTE")):
        window.sc_profile.addItem(title,code)
    layout.addWidget(window.sc_profile)
    window.sc_sensitivity=QDoubleSpinBox()
    window.sc_sensitivity.setObjectName("smart_contour_sensitivity")
    window.sc_sensitivity.setRange(.5,2.);window.sc_sensitivity.setSingleStep(.1);window.sc_sensitivity.setValue(1.)
    window.sc_sensitivity.setPrefix("Чувствительность: ");layout.addWidget(window.sc_sensitivity)
    window.sc_contrast=QCheckBox("Адаптивный контраст (трещины)")
    window.sc_contrast.setChecked(True);layout.addWidget(window.sc_contrast)
    window.sc_search_roi=QCheckBox("Искать только внутри AI box")
    layout.addWidget(window.sc_search_roi)
    window.sc_detect=QPushButton("Smart Contour")
    window.sc_detect.setObjectName("smart_contour_detect")
    window.sc_detect.setToolTip("Найти кандидатов OpenCV; выберите объект и нажмите AI. Не утверждает разметку.")
    icon_button(window.sc_detect,"contour",label="Найти контуры")
    window.sc_detect.clicked.connect(lambda:detect(window))
    layout.addWidget(window.sc_detect)
    window.sc_toolbar=QPushButton("SC")
    window.sc_toolbar.setObjectName("smart_contour_toolbar")
    window.sc_toolbar.setToolTip("Smart Contour · открыть AI-инспектор")
    icon_button(window.sc_toolbar,"contour",label="Smart Contour")
    window.sc_toolbar.clicked.connect(lambda:open_panel(window))
    window.ai_actions.addWidget(window.sc_toolbar)
    window.sc_select=QComboBox()
    window.sc_select.setObjectName("smart_contour_candidate")
    window.sc_select.setPlaceholderText("Выберите кандидат")
    window.sc_select.currentIndexChanged.connect(lambda i:select(window,i))
    layout.addWidget(window.sc_select)
    note=QLabel("1. Найти контуры. 2. Выбрать кандидат. 3. Нажать AI. 4. Проверить и принять черновик.")
    note.setWordWrap(True);layout.addWidget(note)
    for signal in (window.sc_profile.currentIndexChanged,window.sc_sensitivity.valueChanged,
                   window.sc_contrast.toggled,window.sc_search_roi.toggled):
        signal.connect(lambda *_:options_changed(window))

def open_panel(window):
    window.focus_btn.setChecked(False)
    window.inspector_btn.setChecked(True)
    for index in range(window.inspector_tabs.count()):
        if window.inspector_tabs.tabText(index)=="AI":
            window.inspector_tabs.setCurrentIndex(index)
            window.inspector_tabs.widget(index).ensureWidgetVisible(window.sc_detect)
            break

def reset(window):
    if not hasattr(window,"sc_select"): return
    window.sc_source=None; window.sc_candidates=(); window.sc_context=None
    window.sc_select.blockSignals(True)
    try: window.sc_select.clear()
    finally: window.sc_select.blockSignals(False)

def options_changed(window):
    # Preserve manually drawn search box when changing detection options,
    # but invalidate any Smart Contour proposal or candidate list.
    if window.sc_source is not None or window.sc_candidates:
        window.clear_ai()
    else:
        if window.sc_context is not None:
            window._ai_epoch+=1
            reset(window)
        window.update_state()

def manual_prompt_changed(window):
    source=getattr(window,"sc_source",None)
    if source or getattr(window,"sc_candidates",()):
        reset(window)
        if source: window.sc_source="SMART_CONTOUR_V2_1_EDITED"

def editor_context(window):
    """Transient identity shared by existing AI routes; not a new authority."""
    asset=window.asset
    return (window.studio,getattr(window,"sam",None),getattr(window,"session",None),
            getattr(window,"authority",None),getattr(window,"taxonomy_descriptor",None),window._ai_epoch,
            None if asset is None else (asset["id"],asset["revision"],asset.get("width"),asset.get("height")))


def allowed(window):
    return (window.asset is not None and window._job is None and not window.dirty
            and not window.canvas.edit_block_reason and not window.canvas.has_unfinished_geometry()
            and window.canvas.ai_corner is None
            and window.category.currentData() is not None)

def update(window):
    if not hasattr(window,"sc_select"): return
    if window.sc_candidates and window.sc_context!=editor_context(window):
        reset(window)
    ready=allowed(window)
    window.sc_toolbar.setEnabled(window.asset is not None and window._job is None)
    window.sc_detect.setEnabled(bool(ready and (not window.sc_search_roi.isChecked() or window.canvas.ai_box)))
    window.sc_select.setEnabled(bool(ready and window.sc_candidates))

def detect(window):
    window.update_state()
    if not window.sc_detect.isEnabled() or not allowed(window):return
    identifier,revision=window.asset["id"],window.asset["revision"]
    model,category=window.ai_model.currentData(),window.category.currentData()
    search=window.canvas.ai_box if window.sc_search_roi.isChecked() else None
    profile=window.sc_profile.currentData();sensitivity=window.sc_sensitivity.value()
    contrast=window.sc_contrast.isChecked()
    window.clear_ai();context=editor_context(window);studio=window.studio
    window.sc_context=context
    def operation(control):
        from backend.studio.smart_contour import detect_prompts
        identity,png=studio.segmentation_input(identifier)
        if identity.revision!=revision:raise ValueError("Stale Smart Contour input")
        return identity,detect_prompts(identity,png,profile,sensitivity,adaptive_contrast=contrast,search_box=search,checkpoint=control.checkpoint)
    def success(result):
        identity,rows=result
        if (not allowed(window) or editor_context(window)!=context
                or (identity.asset_id,identity.revision)!=(identifier,revision) or window.asset["id"]!=identifier
                or window.asset["revision"]!=revision or window.ai_model.currentData()!=model or window.category.currentData()!=category
                or window.sc_profile.currentData()!=profile or window.sc_sensitivity.value()!=sensitivity
                or window.sc_contrast.isChecked()!=contrast or window.sc_search_roi.isChecked()!=(search is not None)
                or studio.get_asset(identifier)["revision"]!=revision):
            window.status.setText("Устаревшие Smart Contour кандидаты отброшены");return
        window.sc_candidates=rows
        window.sc_context=context
        window.sc_select.blockSignals(True)
        try:
            for i,(kind,score,prompts) in enumerate(rows): window.sc_select.addItem(f"{i+1}. {kind} · CV {score:.2f}")
            window.sc_select.setCurrentIndex(-1)
        finally:window.sc_select.blockSignals(False)
        window.update_state()
        window.status.setText(f"Smart Contour: {len(rows)} кандидатов. Выберите объект, затем AI." if rows else "Smart Contour: нет кандидатов. Это не подтверждение отсутствия дефекта.")
    window.start_job("Smart Contour · поиск…",operation,success)

def select(window,index):
    if not allowed(window) or not 0<=index<len(window.sc_candidates):return
    if getattr(window,"sc_context",None)!=editor_context(window):
        reset(window);window.update_state();return
    _,_,prompts=window.sc_candidates[index]
    window._ai_timer.stop();window._ai_epoch+=1
    window.sc_context=editor_context(window)
    window.ai_proposal=window.ai_refine=None;window.ai_roi_evidence=None
    window.canvas.ai_preview=QImage();window.canvas.ai_corner=None
    window.canvas.ai_points=list(prompts.points);window.canvas.ai_box=prompts.box
    window.sc_source="SMART_CONTOUR_V2_1"
    window.canvas.update();window.update_state()
    window.status.setText("Smart Contour: точки и рамка готовы. Нажмите AI; проверьте результат.")
