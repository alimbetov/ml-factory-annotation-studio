"""Actual Qt selector regression with distinct internal ID / code / COCO values."""
import json
from pathlib import Path
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt
from desktop.taxonomy_picker import CategoryPicker, visible_categories

ROOT = Path(__file__).resolve().parents[2]
SNAP = json.loads((ROOT / "docs/contracts/examples/project-taxonomy-numeric-code-golden.json").read_text(encoding="utf-8"))


def test_numeric_search_preserves_parent_hierarchy():
    assert [c["code"] for c in visible_categories(SNAP, "002001001")] == [
        "002000000", "002001001", "002001000"]
    assert [c["categoryId"] for c in visible_categories(SNAP, "Повреждение")] == [
        "PL-I", "PL-DAMAGE", "PL-I-GROUP"]


def test_picker_selection_is_explicit_and_scoped():
    app = QApplication.instance() or QApplication([])
    dialog = CategoryPicker(SNAP, "PL-DAMAGE")
    try:
        assert dialog.selected_id == "PL-DAMAGE"
        assert dialog.ok.isEnabled()
        assert dialog.tree.currentItem().text(0) == "002001001 · Повреждение"
        dialog.search.setText("002001002")
        assert not dialog.ok.isEnabled()
        assert dialog.selected_id is None
        group = dialog.tree.topLevelItem(0)
        retired = group.child(0).child(0)
        assert retired.text(0) == "002001002 · Устаревший класс"
        assert not (retired.flags() & Qt.ItemFlag.ItemIsSelectable)
        dialog.search.setText("001001000")
        material = dialog.tree.topLevelItem(0).child(0)
        assert material.data(0, Qt.ItemDataRole.UserRole) is None
        assert not dialog.ok.isEnabled()
        dialog.search.setText("002001001")
        item = dialog.tree.topLevelItem(0).child(0).child(0)
        dialog.tree.setCurrentItem(item)
        assert dialog.ok.isEnabled()
        assert dialog.selected_id == "PL-DAMAGE"
        dialog.accept()
        assert dialog.result() == 1
    finally:
        dialog.close()
