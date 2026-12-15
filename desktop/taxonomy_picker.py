"""Project classifier presentation; never use a display string as an identity."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QLabel, QLineEdit, QTreeWidget,
                               QTreeWidgetItem, QDialogButtonBox)


def category_label(category):
    return f"{category['code']} · {category['name']}"


def category_status(category):
    if not category["active"]:
        return "Неактивна"
    if not category["assignable"]:
        return "Группа"
    return "Доступна"


def visible_categories(snapshot, query):
    categories = snapshot["categories"]
    by_id = {c["categoryId"]: c for c in categories}
    query = query.strip().casefold()
    visible = set()
    for c in categories:
        if not query or query in c["code"].casefold() or query in c["name"].casefold():
            key = c["categoryId"]
            while key is not None and key not in visible:
                visible.add(key)
                key = by_id[key]["parentId"]
    return [c for c in categories if c["categoryId"] in visible]


class CategoryPicker(QDialog):
    """Explicit selection of an instance class from the asset's pinned snapshot."""
    def __init__(self, snapshot, current_id, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Классификатор объекта")
        self.resize(660, 480)
        self.snapshot = snapshot
        self.selected_id = None
        layout = QVBoxLayout(self)
        label = QLabel(f"{snapshot['displayName']} · v{snapshot['taxonomyVersion']} · закреплённый снимок")
        label.setWordWrap(True)
        label.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(label)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Поиск по коду или названию")
        layout.addWidget(self.search)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Код и название", "Назначение", "Статус"])
        layout.addWidget(self.tree)
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        layout.addWidget(self.buttons)
        self.ok = self.buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.ok.setEnabled(False)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        self.tree.currentItemChanged.connect(self._selection)
        self.search.textChanged.connect(lambda _: self.rebuild())
        self.rebuild(current_id)

    def rebuild(self, current_id=None):
        self.tree.clear()
        self.selected_id = None
        self.ok.setEnabled(False)
        items = {}
        rows = visible_categories(self.snapshot, self.search.text())
        for c in rows:
            item = QTreeWidgetItem([category_label(c), c["scope"], category_status(c)])
            key = c["categoryId"]
            allowed = c["active"] and c["assignable"] and c["scope"] in ("INSTANCE", "BOTH")
            item.setData(0, Qt.ItemDataRole.UserRole, key if allowed else None)
            if not allowed:
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsSelectable)
            items[key] = item
        for c in rows:
            item = items[c["categoryId"]]
            if c["parentId"] is None:
                self.tree.addTopLevelItem(item)
            else:
                items[c["parentId"]].addChild(item)
        self.tree.expandAll()
        self.tree.resizeColumnToContents(0)
        if current_id in items and items[current_id].data(0, Qt.ItemDataRole.UserRole) is not None:
            self.tree.setCurrentItem(items[current_id])

    def _selection(self, current, previous):
        self.selected_id = current.data(0, Qt.ItemDataRole.UserRole) if current else None
        self.ok.setEnabled(self.selected_id is not None)

    def accept(self):
        if self.selected_id is not None:
            super().accept()
