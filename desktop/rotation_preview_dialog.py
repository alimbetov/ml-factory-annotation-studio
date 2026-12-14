"""Bounded real transformed sample, read-only; final service rechecks revision."""
from PySide6.QtWidgets import QDialog,QDialogButtonBox,QLabel,QVBoxLayout,QHBoxLayout,QPlainTextEdit
from PySide6.QtGui import QPixmap
from PySide6.QtCore import Qt

class RotationPreviewDialog(QDialog):
    def __init__(self,sample,parent=None):
        super().__init__(parent)
        self.setWindowTitle("Предпросмотр профиля аугментации")
        layout=QVBoxLayout(self)
        p=sample["plan"];a=sample["parameters"]
        text=QLabel(f"{p.get('mode','LEGACY_EXPAND')} · шаг {p['step']}°, запланировано: {p['newImages']}. "
                    f"Оценка до сжатия: {p['estimatedBytes']/1024**2:.1f} МиБ.\n"
                    f"Пример: {a['degrees']}°, {sample['size'][0]} × {sample['size'][1]} px. "
                    f"Фотометрических операций: {len(a['photometric'])}.")
        text.setWordWrap(True);layout.addWidget(text)
        images=QHBoxLayout();layout.addLayout(images)
        self.views=[]
        for title,key in (("Преобразованное изображение","image"),("Фактические маски (уменьшенный overlay)","overlay")):
            col=QVBoxLayout();images.addLayout(col);col.addWidget(QLabel(title))
            label=QLabel();pix=QPixmap()
            if not pix.loadFromData(sample[key],"PNG"):raise ValueError("Invalid preview PNG")
            label.setPixmap(pix);label.setAlignment(Qt.AlignmentFlag.AlignCenter);col.addWidget(label);self.views.append(label)
        report=sample.get("report")
        if report is not None:
            summary=QLabel(f"Допущено: {report['admitted']} / {report['planned']}; дубликаты: {report['duplicates']}; "
                           f"небезопасные: {report['unsafe']}; предупреждения: {report['reviewWarnings']}.")
            summary.setWordWrap(True);layout.addWidget(summary)
            details=QPlainTextEdit();details.setReadOnly(True);details.setMaximumHeight(160)
            details.setPlainText("\n".join(f"{r['index']+1}: {r['parameters']['degrees']}° {r['status']} "
                +r.get("reason","")+" "+("GEOMETRY_DUPLICATE (разные пиксели) " if r.get("geometryDuplicate") else "")+str(r.get("nearDuplicate",{}).get("status",""))+" "
                +"; ".join(w for v in r.get("visibility",[]) for w in v["warnings"]) for r in report["entries"]))
            layout.addWidget(details)
            if p.get("mode")=="SARA":
                coverage=QLabel("SARA: окно фиксированного размера из оригинала. Каждый новый кадр требует проверки всех объектов, включая новые области.")
                coverage.setWordWrap(True);layout.addWidget(coverage)
        note=QLabel("Показан один пример. Все результаты — черновики. "
                    "В подтверждённом плане дубликаты и небезопасные варианты исключены; неожиданная ошибка отменяет весь пакет.")
        note.setWordWrap(True);layout.addWidget(note)
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept);buttons.rejected.connect(self.reject);layout.addWidget(buttons)
