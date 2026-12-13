"""Typed project attributes are revisioned and exported separately from COCO geometry."""
import json
import zipfile
import io
import pytest
from backend.studio.db import transaction
from backend.studio.mock_catalog import MockCatalog, MockSession, workspace_for
from backend.studio.mock_intake import MockIntake
from backend.studio.mock_outbox import MockOutbox
from backend.studio.mock_review import MockReview
from backend.studio.mock_qc import inspect_revision
from backend.studio.project_taxonomy import TaxonomyAuthority, TaxonomyCache, snapshot_bytes, descriptor_from_bytes
from backend.studio import typed_attributes
from backend.studio.service import Studio

def definition(key,scope,categories,kind,limits,required=True):
    return dict(attributeId=key,name=key,scope=scope,categoryIds=categories,type=kind,required=required,constraints=limits)

def test_typed_revision_and_exchange(tmp_path):
    authority=MockCatalog(tmp_path)
    session=MockSession("annotator-a","plants")
    registry=TaxonomyAuthority(authority)
    row,(_,raw)=registry.admin_current("taxonomy-admin-plants")
    snapshot=json.loads(raw)
    snapshot["taxonomyVersion"]="2.0.0"
    snapshot["attributeDefinitions"]=[
        definition("stage","MATERIAL",["PL-LEAF"],"ENUM",{"options":["YOUNG","MATURE"]}),
        definition("verified","INSTANCE",["PL-DAMAGE"],"BOOL",{}),
        definition("severity","INSTANCE",["PL-DAMAGE"],"INT",{"min":1,"max":5}),
        definition("ratio","INSTANCE",["PL-DAMAGE"],"DECIMAL",{"min":0,"max":1},False),
        definition("note","INSTANCE",["PL-DAMAGE"],"TEXT",{"maxLength":20},False)]
    snapshot["annotationGuidelines"]={"PL-DAMAGE":{"definition":"Synthetic damaged region","boundary":"Trace visible region",
        "ambiguity":"Refer to reviewer","positiveExamples":["Synthetic spot"],"negativeExamples":["Background"]}}
    registry.activate("taxonomy-admin-plants",row["generation"],snapshot_bytes(snapshot))
    d,data=registry.current(session)
    with Studio(workspace_for(tmp_path,session)) as studio:
        cache=TaxonomyCache(studio,session,authority)
        cache.store(d,data)
        source=authority.list_sources(session,media="IMAGE")[0]
        authority.change_lease(session,source.task_id,0,"claim")
        asset=MockIntake(studio,session,authority).receive(source)[0]
        identifier=asset["id"]
        studio.bind_project_taxonomy(cache,d,identifier,["PL-LEAF"])
        obj={"id":"spot","categoryId":"PL-DAMAGE","points":[[10,10],[40,10],[40,40],[10,40]]}
        saved=studio.save(identifier,0,[obj])
        with pytest.raises(ValueError,match="REQUIRED_ATTRIBUTE"):
            studio.approve_mock(identifier,saved["revision"])
        values={"material":{"stage":"MATURE"},"instances":{"spot":{"verified":False,"severity":3,"ratio":0.5,"note":"test"}}}
        bad=json.loads(json.dumps(values))
        bad["instances"]["spot"]["severity"]=True
        with pytest.raises(ValueError,match="INVALID_ATTRIBUTE"):
            studio.set_semantic_attributes(identifier,saved["revision"],bad)
        assert studio.get_asset(identifier)["revision"]==saved["revision"]
        edited=studio.set_semantic_attributes(identifier,saved["revision"],values)
        assert inspect_revision(studio,identifier,edited["revision"])["preflightPassed"]
        approved=studio.approve_mock(identifier,edited["revision"])
        assert studio.semantic_attributes(identifier)["values"]==values
        outbox=MockOutbox(studio,session,authority)
        job=outbox.stage(identifier,approved["revision"])
        preview=outbox.preview(job["id"])["documents"]
        assert preview["metadata.json"]["format"]=="MLF_MOCK_SEMANTIC_SUBMISSION_7"
        assert preview["metadata.json"]["attributes"]==values
        assert len(preview["instances.coco.json"]["annotations"])==1
        receipt=outbox.send(job["id"])
        assert MockReview(authority).preview("reviewer-plants",session.user_id,job["id"])[0]==receipt
        obj["points"][0]=[11,11]
        changed=studio.save(identifier,approved["revision"],[obj])
        assert studio.semantic_attributes(identifier)["values"]=={"material":{"stage":"MATURE"},"instances":{}}
        assert not inspect_revision(studio,identifier,changed["revision"])["preflightPassed"]
        with transaction(studio.db_path) as db:
            assert typed_attributes.read(db,identifier,approved["revision"])==values
        assert outbox.send(job["id"])==receipt

def test_invalid_attribute_definition_and_payload():
    _,raw=__import__("backend.studio.project_taxonomy",fromlist=["fixture_snapshot"]).fixture_snapshot(MockSession("annotator-a","plants"))
    snap=json.loads(raw)
    snap["attributeDefinitions"]=[definition("bad","INSTANCE",["PL-LEAF"],"INT",{"min":1,"max":5})]
    with pytest.raises(ValueError,match="scope/category"):
        descriptor_from_bytes(snapshot_bytes(snap))
    snap["attributeDefinitions"]=[definition("n","MATERIAL",["PL-LEAF"],"INT",{"min":1,"max":5})]
    descriptor_from_bytes(snapshot_bytes(snap))
    for invalid in (True,1.2,6,"3",None):
        with pytest.raises(ValueError,match="INVALID_ATTRIBUTE"):
            typed_attributes.check_values(snap,"MATERIAL",["PL-LEAF"],{"n":invalid})
    with pytest.raises(ValueError,match="Foreign"):
        typed_attributes.check_values(snap,"MATERIAL",["PL-LEAF"],{"foreign":3})
