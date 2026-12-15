import pytest

def test_mlh915_authority_publication_atomic(tmp_path):
    import copy,json
    from backend.studio.mock_catalog import MockCatalog,MockSession
    from backend.studio.project_taxonomy import TaxonomyAuthority,snapshot_bytes
    authority=MockCatalog(tmp_path,mlh915=True)
    registry=TaxonomyAuthority(authority)
    admin="taxonomy-admin-plants"
    session=MockSession("annotator-a","plants")
    row,(old,raw)=registry.admin_current(admin)
    original=json.loads(raw)
    next_snapshot=copy.deepcopy(original)
    next_snapshot["taxonomyVersion"]="2.0.0"
    parent=next(c for c in next_snapshot["categories"] if c["code"]=="002001000")
    added=dict(parent,categoryId="PL-NEW",code="002001001",parentId=parent["categoryId"],
               name="New category",cocoId=2001001)
    next_snapshot["categories"].append(added)
    for field,value in [("cocoId",77),("code","002000001"),("parentId",parent["parentId"]),
                        ("scope","MATERIAL")]:
        invalid=copy.deepcopy(next_snapshot)
        invalid["categories"][-1][field]=value
        with pytest.raises(ValueError):
            registry.activate(admin,row["generation"],snapshot_bytes(invalid))
        assert registry.admin_current(admin)[0]==row
        assert registry.current(session)==(old,raw)
    result=registry.activate(admin,row["generation"],snapshot_bytes(next_snapshot))
    assert result["generation"]==row["generation"]+1
    assert registry.historical(session,old.sha256)==(old,raw)

def test_mlh915_snapshot_v2_design_schema():
    import json
    from pathlib import Path
    from jsonschema import Draft202012Validator
    from backend.studio.numeric_mock import numeric_fixture
    from backend.studio.mock_catalog import MockSession
    root=Path(__file__).resolve().parents[2]
    schema=json.loads((root/"docs/contracts/project-taxonomy-mlh915-2.schema.json").read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    _,raw=numeric_fixture(MockSession("annotator-a","plants"),mlh915=True)
    snap=json.loads(raw)
    snap["schemaVersion"]=2
    snap["codeProfile"]={"profileCode":"H9_333_V1","codeLength":9,"levelWidths":[3,3,3],
                         "maxDepth":3,"cocoIdStrategy":"DECIMAL_CODE","classIndexStrategy":"CATEGORY_CODE_ASC_V1"}
    v=Draft202012Validator(schema)
    v.validate(snap)
    snap["codeProfile"]["profileCode"]="H15_33333_V1"
    assert not v.is_valid(snap)
