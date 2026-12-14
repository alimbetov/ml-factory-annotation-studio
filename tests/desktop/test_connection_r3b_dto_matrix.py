"""Explicit valid request and response fixtures for every route; not real server evidence."""
import pytest
from desktop.api_contract import ContractTransport,_DOCUMENT,match_operation
from desktop.rest_transport import JsonResponse,ApiError
from desktop.live_api import LiveApi

SHA="a"*64
IDENTITY={"serverInstanceId":"instance","tenantId":"tenant","userId":"user"}
SCOPE=dict(IDENTITY,projectId="p",contextVersion="ctx")
FILE={"path":"images/canonical.png","sizeBytes":123,"sha256":SHA,"contentType":"image/png"}
FILES=[FILE]
SOURCE={"sourceId":"a","version":1,"mediaType":"image/png","sizeBytes":123,"sha256":SHA,"groupId":"g"}
ASSET=dict(SCOPE,**SOURCE,canDownload=True)
BOUND=dict(SCOPE,operationId=SHA,remoteId="remote")
TASK=dict(SCOPE,taskId="t",sourceIds=["a"],lease={"owner":None,"revision":0,"expires":0.})
STATUS=dict(BOUND,status="STAGED",files=[dict(FILE,verified=False)])
GRANTS=dict(BOUND,files=[dict(FILE,url="https://store.example.invalid/object?signature=fixture")])
DATASET=dict(SCOPE,datasetId="d",name="Dataset")
VERSION=dict(SCOPE,datasetId="d",version="v",manifestDigest=SHA,status="VALIDATED")
LEASE={"contextVersion":"ctx","expectedRevision":0}
COMPLETE={"operationId":SHA,"files":FILES}
RESERVE=dict(SCOPE,operationId=SHA,files=FILES)
CONTEXT=dict(SCOPE,capabilities=["SOURCE_DOWNLOAD"],rawPolicy="REQUIRED",
             storageOrigins=["https://store.example.invalid"],
             taxonomy={"taxonomyId":"tax","version":"v","sha256":SHA,"sizeBytes":2,"utf8":"{}"})
CASES=[
("session",lambda a:a.session(),dict(IDENTITY,username="annotator",displayName="Annotator",organizationName="Org",roles=["ANNOTATOR"])),
("projects",lambda a:a.projects({"limit":20}),{"items":[{"projectId":"p"}]}),
("context",lambda a:a.context("p"),CONTEXT),
("tasks",lambda a:a.tasks("p",{"cursor":"next","limit":20}),{"items":[TASK]}),
("task",lambda a:a.task("t"),TASK),
("claim",lambda a:a.lease("t","claim",LEASE,"key",'"revision-0"'),TASK),
("renew",lambda a:a.lease("t","renew",LEASE,"key",'"revision-0"'),TASK),
("release",lambda a:a.lease("t","release",LEASE,"key",'"revision-0"'),TASK),
("assets",lambda a:a.assets("p",{"limit":20}),{"items":[ASSET]}),
("asset",lambda a:a.asset("a",{"version":1}),ASSET),
("downloadUrl",lambda a:a.download_url("a",{"version":1,"sha256":SHA},"key"),dict(SOURCE,url="https://store.example.invalid/object")),
("registerAsset",lambda a:a.register_asset("p",dict(RESERVE,kind="ASSET",clientSourceId="local",rawDisposition="UPLOADED"),"key"),BOUND),
("assetUploadUrls",lambda a:a.asset_upload_urls("a",{"files":FILES},"key"),GRANTS),
("assetUploadStatus",lambda a:a.asset_upload_status("a"),STATUS),
("completeAsset",lambda a:a.complete_asset("a",COMPLETE,"key"),BOUND),
("annotations",lambda a:a.annotations("i"),{"items":[dict(SCOPE,imageId="i",revision=1,taxonomyVersion="v",sha256=SHA)]}),
("submissionHistory",lambda a:a.submission_history("p",{"limit":20}),{"items":[dict(BOUND,status="ACCEPTED",receiptId="receipt",files=FILES,manifestDigest=SHA,submittedAt="2026-12-14T10:00:00Z",reviewStatus="PENDING_REVIEW")]}),
("reserveSubmission",lambda a:a.reserve_submission("p",dict(RESERVE,kind="SUBMISSION",manifestDigest=SHA),"key"),BOUND),
("submissionUploadUrls",lambda a:a.submission_upload_urls("s",{"files":FILES},"key"),GRANTS),
("submissionUploadStatus",lambda a:a.submission_upload_status("s"),STATUS),
("completeSubmission",lambda a:a.complete_submission("s",dict(COMPLETE,manifestDigest=SHA),"key"),BOUND),
("submission",lambda a:a.submission("s"),dict(BOUND,status="ACCEPTED",receiptId="receipt",files=FILES,manifestDigest=SHA)),
("review",lambda a:a.review("s",{"contextVersion":"ctx","expectedRevision":1,"decision":"APPROVED"},"key",'"revision-1"'),dict(SCOPE,submissionId="s",revision=2,decision="APPROVED")),
("datasets",lambda a:a.datasets("p"),{"items":[DATASET]}),
("createDataset",lambda a:a.create_dataset("p",{"contextVersion":"ctx","name":"Dataset","submissionIds":["s"]},"key"),DATASET),
("datasetVersion",lambda a:a.dataset_version("d","v"),VERSION),
("validateDataset",lambda a:a.validate_dataset("d",{"contextVersion":"ctx","version":"v","manifestDigest":SHA},"key"),VERSION),
]

class Recorder:
    def __init__(self,result):self.result=result;self.calls=[]
    def request(self,method,path,**kw):
        self.calls.append((method,path,kw))
        return JsonResponse(self.result,"request-id",200)

def test_fixture_inventory():
    assert {x[0] for x in CASES}=={op["operationId"] for methods in _DOCUMENT["paths"].values() for op in methods.values()}
    assert len(CASES)==27

@pytest.mark.parametrize("name,call,result",CASES,ids=[x[0] for x in CASES])
def test_valid_and_invalid_route_dtos(name,call,result):
    recorder=Recorder(result);transport=ContractTransport(recorder)
    assert call(LiveApi(transport)).data==result
    method,path,kw=recorder.calls[0]
    assert match_operation(method,path)["operationId"]==name
    # Every operation rejects an invalid request before reaching the transport.
    bad=dict(kw)
    if method=="POST":bad["body"]=dict(kw["body"],unexpected=True)
    else:bad["query"]={"unexpected":"bad"}
    with pytest.raises(ValueError):transport.request(method,path,**bad)
    assert len(recorder.calls)==1
    recorder.result=dict(result,unexpected=True)
    with pytest.raises(ApiError,match="INVALID_CONTRACT_RESPONSE") as error:call(LiveApi(transport))
    assert error.value.ambiguous==(method=="POST")
    assert len(recorder.calls)==2
