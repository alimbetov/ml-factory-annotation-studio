import pytest
from scripts.audit_observation_groups import verify_observations

def fixture():
    records=[{"id":"A","sourceSha":"a"*64,"split":"TRAIN"},{"id":"B","sourceSha":"b"*64,"split":"TEST"}]
    manifest={"schemaVersion":"OBSERVATION_GROUPS_1","archiveSha256":"c"*64,"datasetManifestSha256":"d"*64,
              "reviewer":"reviewer1","items":[{"sourceSha256":r["sourceSha"],"collectionId":"study","siteId":"site",
              "subjectId":"plant"+str(i),"sessionId":"session"+str(i),"observationId":"obs"+str(i),"evidenceRef":"log"+str(i)}
              for i,r in enumerate(records)]}
    return records,manifest

def check(records,manifest):
    return verify_observations(records,manifest,"c"*64,"d"*64)

@pytest.mark.parametrize("field",["subjectId","sessionId","observationId"])
def test_different_bytes_same_observation_across_split(field):
    r,m=fixture();m["items"][1][field]=m["items"][0][field]
    result=check(r,m)
    assert result["status"]=="FAIL" and result["crossSplitObservationLeakage"][0]["kind"]==field

def test_consistent_declared_only():
    r,m=fixture();result=check(r,m)
    assert result["status"]=="DECLARED_GROUPS_CONSISTENT"
    assert not result["independentIdentityVerified"] and not result["trainingAuthorized"]
    r[1]["split"]="TRAIN";m["items"][1]["subjectId"]=m["items"][0]["subjectId"]
    assert check(r,m)["status"]=="DECLARED_GROUPS_CONSISTENT"

@pytest.mark.parametrize("kind",["missing","unknown","archive","duplicate"])
def test_fail_closed(kind):
    r,m=fixture()
    if kind=="missing":m["items"].pop()
    if kind=="unknown":m["items"][1]["subjectId"]="unknown"
    if kind=="archive":m["archiveSha256"]="0"*64
    if kind=="duplicate":m["items"].append(dict(m["items"][0]))
    with pytest.raises(ValueError):check(r,m)
