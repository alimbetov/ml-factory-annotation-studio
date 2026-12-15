"""Desktop entry default, exact project taxonomy and preservation controls."""
import json
import pytest
from backend.studio.mock_catalog import MockCatalog, MockSession, open_mock_catalog, workspace_for
from backend.studio.project_taxonomy import TaxonomyAuthority
from backend.studio.mlh915 import ACTIVE, mock_profile, validate_categories

SESSIONS=(MockSession("annotator-a","plants"),MockSession("annotator-a","industrial"))

def snapshots(authority):
    registry=TaxonomyAuthority(authority)
    return [registry.current(s) for s in SESSIONS]

def test_fresh_default_both_projects_and_restart(tmp_path):
    root=tmp_path/"new"
    root.mkdir()
    authority=open_mock_catalog(root,{})
    before=snapshots(authority)
    for session,(descriptor,raw) in zip(SESSIONS,before):
        snapshot=json.loads(raw)
        assert mock_profile(session.project_id,descriptor.taxonomy_id)==ACTIVE
        validate_categories(snapshot["categories"],ACTIVE)
        assert {c["code"] for c in snapshot["categories"]}=={
            "001000000","001001000","002000000","002001000","002002000"}
        assert {c["cocoId"] for c in snapshot["categories"] if c["cocoId"] is not None}=={2001000,2002000}
    assert before[0][0].taxonomy_id!=before[1][0].taxonomy_id
    assert before[0][1]!=before[1][1]
    assert snapshots(open_mock_catalog(root,{}))==before
    with pytest.raises(PermissionError):
        TaxonomyAuthority(authority).current(MockSession("annotator-b","industrial"))

@pytest.mark.parametrize("mode",["legacy","numeric","mlh915"])
def test_existing_authority_preserved(tmp_path,mode):
    root=tmp_path/mode
    old=MockCatalog(root,numeric_taxonomy=mode=="numeric",mlh915=mode=="mlh915")
    before=snapshots(old)
    assert snapshots(open_mock_catalog(root,{}))==before

def test_existing_scoped_workspace_without_authority_is_not_recoded(tmp_path):
    root=tmp_path/"old"
    workspace=workspace_for(root,SESSIONS[0])
    workspace.mkdir(parents=True)
    (workspace/"historical-marker").write_text("preserve")
    authority=open_mock_catalog(root,{})
    assert all(mock_profile(d.project_id,d.taxonomy_id) is None for d,_ in snapshots(authority))
    assert (workspace/"historical-marker").read_text()=="preserve"

def test_explicit_profiles_and_conflicts(tmp_path):
    legacy=open_mock_catalog(tmp_path/"legacy",{"MLF_LEGACY_MOCK":"1"})
    assert all(mock_profile(d.project_id,d.taxonomy_id) is None for d,_ in snapshots(legacy))
    numeric=open_mock_catalog(tmp_path/"numeric",{"MLF_NUMERIC_MOCK":"1"})
    assert all(d.taxonomy_id.endswith("-numeric-taxonomy") for d,_ in snapshots(numeric))
    modern=open_mock_catalog(tmp_path/"modern",{"MLF_MLH915_MOCK":"1"})
    assert all(mock_profile(d.project_id,d.taxonomy_id)==ACTIVE for d,_ in snapshots(modern))
    with pytest.raises(ValueError,match="separate fresh"):
        open_mock_catalog(numeric.root,{"MLF_MLH915_MOCK":"1"})
    for flags in ({"MLF_NUMERIC_MOCK":"1","MLF_MLH915_MOCK":"1"},
                  {"MLF_LEGACY_MOCK":"1","MLF_MLH915_MOCK":"1"},
                  {"MLF_MLH915_MOCK":"yes"}):
        with pytest.raises(ValueError):
            open_mock_catalog(tmp_path/"conflict",flags)
    assert not (tmp_path/"conflict").exists()
