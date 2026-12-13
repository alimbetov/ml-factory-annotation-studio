import pytest
from desktop.exchange_context import project_entries
from desktop.exchange_repositories import (MockProjectRepository,LiveProjectRepository,MockAssetRepository,LiveAssetRepository,
    MockTaxonomyRepository,LiveTaxonomyRepository,MockSubmissionRepository,LiveSubmissionRepository,LiveDatasetRepository)
from desktop.live_api import ServerIdentity
from test_exchange_download import API,context,resp

def test_project_pagination_and_identity():
    class P(API):
        def projects(self,query=None):
            return resp({"items":[{"projectId":"plants" if query is None else "industrial"}],
                         "nextCursor":"second" if query is None else None})
    p=P();identity=ServerIdentity.from_session(p.identity)
    assert {x.project_id for x in LiveProjectRepository(p,identity).projects()}=={"plants","industrial"}
    assert {x.project_id for x in MockProjectRepository("annotator-a").projects()}=={"plants","industrial"}
    p.projects=lambda query=None:resp({"items":[{"projectId":"plants"}],"nextCursor":"loop"})
    with pytest.raises(ValueError,match="Duplicate project"):project_entries(p)

def test_asset_taxonomy_and_dataset_scope(tmp_path):
    from backend.studio.mock_catalog import MockCatalog,MockSession
    authority=MockCatalog(tmp_path/"authority");session=MockSession("annotator-a","plants")
    assets=MockAssetRepository(authority,session).assets()
    assert assets and all(a.size_bytes>0 for a in assets)
    descriptor,raw=MockTaxonomyRepository(authority,session).current()
    class Remote(API):
        def assets(self,project,query):
            return resp({"items":[dict(self.scope,**self.source,canDownload=False)]})
        def dataset_version(self,dataset,version):
            return resp(dict(self.scope,datasetId=dataset,version=version,manifestDigest="a"*64,status="VALIDATED"))
    api=Remote();ctx=context(api)
    assert LiveAssetRepository(api,ctx).assets()[0].source_id=="source1"
    assert LiveTaxonomyRepository(api,ctx).current()==(ctx.taxonomy_descriptor,ctx.taxonomy_bytes)
    assert descriptor.project_id==ctx.project_id
    assert LiveDatasetRepository(api,ctx).version("d","v").status=="VALIDATED"
    original=api.dataset_version
    api.dataset_version=lambda *a:resp(dict(original(*a).data,tenantId="wrong"))
    with pytest.raises(PermissionError):LiveDatasetRepository(api,ctx).version("d","v")

def test_receipts_never_conflate_modes():
    import json
    class Mock:
        def jobs(self):return [{"id":"op","state":"ACCEPTED","receipt":json.dumps({"receiptId":"mock-receipt"})}]
    class Live:
        def jobs(self):return [{"kind":"SUBMISSION","operationId":"op","remoteId":"s","state":"ACCEPTED",
                                "receipt":{"receiptId":"server-receipt","status":"ACCEPTED","operationId":"op","remoteId":"s"}}]
    m=MockSubmissionRepository(Mock()).jobs()[0];l=LiveSubmissionRepository(Live()).jobs()[0]
    assert (m.mode,m.receipt_status)==("MOCK","MOCK_ACCEPTED")
    assert (l.mode,l.receipt_status)==("LIVE","ACCEPTED")
