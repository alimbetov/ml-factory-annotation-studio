"""Native compact navigation state; existing callbacks are the source of truth."""
from PySide6.QtWidgets import QApplication
from backend.studio.mock_catalog import MockCatalog,MockSession,workspace_for
from backend.studio.service import Studio
from desktop.client_shell import ClientWindow

def test_navigation_icons_follow_actual_page(tmp_path):
    app=QApplication.instance() or QApplication([])
    authority=MockCatalog(tmp_path)
    session=MockSession("annotator-a","plants")
    with Studio(workspace_for(tmp_path,session)) as studio:
        w=ClientWindow(studio,session,authority)
        try:
            assert len(w.nav_buttons)==9
            assert w.navigation.width()==44
            for page,button in w.nav_buttons.items():
                assert button.text()=="" and button.toolTip() and button.accessibleName()
                assert not button.icon().isNull()
                # Programmatic page change and repeated click use the same selected state.
                w.pages.setCurrentWidget(page)
                assert [p for p,b in w.nav_buttons.items() if b.isChecked()]==[page]
            w.pages.setCurrentWidget(w.incoming)
            w.nav_buttons[w.incoming].click()
            assert w.nav_buttons[w.incoming].isChecked()
            w.nav_buttons[w.taxonomy_page].click()
            assert w.pages.currentWidget() is w.taxonomy_page
            assert [p for p,b in w.nav_buttons.items() if b.isChecked()]==[w.taxonomy_page]
            w.theme_choice.setCurrentIndex(w.theme_choice.findData("light"))
            assert all(not b.icon().isNull() for b in w.nav_buttons.values())
        finally:
            w.close()
            w.deleteLater()
            app.processEvents()
