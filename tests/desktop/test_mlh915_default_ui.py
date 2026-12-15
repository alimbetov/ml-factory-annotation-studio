"""Actual Qt projection of the standard MOCK taxonomy in both project scopes."""
from PySide6.QtWidgets import QApplication
from backend.studio.mock_catalog import open_mock_catalog,MockSession,workspace_for
from backend.studio.project_taxonomy import TaxonomyAuthority
from backend.studio.service import Studio
from desktop.client_shell import ClientWindow

def test_default_project_taxonomy_ui(tmp_path):
    app=QApplication.instance() or QApplication([])
    authority=open_mock_catalog(tmp_path,{})
    registry=TaxonomyAuthority(authority)
    for project,expected in (("plants","Повреждение"),("industrial","Трещина")):
        session=MockSession("annotator-a",project)
        with Studio(workspace_for(tmp_path,session)) as studio:
            window=ClientWindow(studio,session,authority)
            try:
                descriptor,raw=registry.current(session)
                window._accept_taxonomy(descriptor,window.taxonomy_cache.store(descriptor,raw))
                assert "mlH915 / H9_333_V1" in window.taxonomy_state.text()
                assert window.taxonomy_tree.topLevelItemCount()==2
                branch=next(window.taxonomy_tree.topLevelItem(i) for i in range(2)
                            if window.taxonomy_tree.topLevelItem(i).text(1)=="002000000")
                item=next(branch.child(i) for i in range(branch.childCount())
                          if branch.child(i).text(1)=="002002000")
                assert item.text(0)==expected and item.text(3)=="2002000"
            finally:
                window.close()
                window.deleteLater()
                app.processEvents()
