"""Connection profile and GUI mode boundary, without external network calls."""
import json
import pytest
from PySide6.QtWidgets import QApplication,QDialog
from desktop.connection_profile import ConnectionProfile,normalize_origin,load_profile,save_profile,probe_result
from desktop.connection_dialog import ConnectionDialog
from desktop.client_shell import DemoEntry


@pytest.mark.parametrize("value,expected",[
    ("ml.example.org","https://ml.example.org"),
    ("https://ML.EXAMPLE.ORG:443/","https://ml.example.org"),
    ("https://localhost:8443","https://localhost:8443"),
    ("https://[::1]:8443","https://[::1]:8443"),
])
def test_origin(value,expected):
    assert normalize_origin(value)==expected
    assert ConnectionProfile("LIVE",value).session_url()==expected+"/v1/session"


@pytest.mark.parametrize("value",["http://example.org","https://u:p@example.org","https://example.org/api",
    "https://example.org?token=x","https://example.org#x","https://example.org:0","https://a..b",
    "https://a b","https://example.org\\other","https://%65xample.org",""])
def test_invalid_origin(value):
    with pytest.raises(ValueError):
        normalize_origin(value)


def test_profile_persistence_and_no_fallback(tmp_path):
    path=tmp_path/"settings"/"connection.json"
    assert load_profile(path)==ConnectionProfile()
    live=ConnectionProfile("LIVE","ml.example.org")
    save_profile(path,live)
    assert load_profile(path)==live
    assert set(json.loads(path.read_text()))=={"schemaVersion","mode","serverOrigin"}
    mock=ConnectionProfile("MOCK",live.server_origin)
    save_profile(path,mock)
    assert load_profile(path)==mock
    with pytest.raises(ValueError,match="сетевые запросы запрещены"):
        mock.session_url()
    path.write_text('{"schemaVersion":1,"mode":"LIVE","serverOrigin":""}')
    with pytest.raises(ValueError):
        load_profile(path)


def test_status_never_means_authenticated():
    assert probe_result(200)[0]=="UNVERIFIED"
    assert probe_result(401)[0]=="AUTH_REQUIRED"
    assert probe_result(403)[0]=="ACCESS_DENIED"
    assert probe_result(302)[0]=="REDIRECT_BLOCKED"
    assert probe_result(404)[0]=="ENDPOINT_NOT_FOUND"
    assert probe_result(503)[0]=="HTTP_ERROR"


def test_native_settings_and_mode_routing(tmp_path):
    app=QApplication.instance() or QApplication([])
    path=tmp_path/"connection.json"
    dialog=ConnectionDialog(ConnectionProfile(),path)
    try:
        assert dialog.mock.isChecked()
        assert not dialog.test_button.isEnabled()
        dialog.probe()
        assert dialog.reply is None
        dialog.mock.setChecked(False)
        assert not dialog.apply_button.isEnabled()
        dialog.origin.setText("http://bad.example.org")
        assert not dialog.test_button.isEnabled()
        dialog.origin.setText("ml.example.org")
        assert dialog.apply_button.isEnabled()
        assert dialog.test_button.isEnabled()
        dialog.apply()
        assert dialog.result()==QDialog.DialogCode.Accepted
    finally:
        dialog.close()
    live=load_profile(path)
    entry=DemoEntry(live,path)
    try:
        assert entry.live_button.isEnabled()
        assert not entry.enter.isEnabled()
        assert not entry.review_button.isEnabled()
        assert not entry.admin_button.isEnabled()
        entry.enter_mock()
        entry.enter_review()
        entry.enter_taxonomy_admin()
        assert entry.result()!=QDialog.DialogCode.Accepted
        with pytest.raises(PermissionError):
            entry.session()
        entry.profile=ConnectionProfile("MOCK",live.server_origin)
        entry.update_connection_mode()
        assert entry.enter.isEnabled()
        assert not entry.live_button.isEnabled()
        assert entry.session().user_id=="annotator-a"
    finally:
        entry.close()
