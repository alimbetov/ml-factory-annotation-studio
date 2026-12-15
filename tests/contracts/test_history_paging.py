import pytest
from desktop.history_paging import history_page

def rows(n=125):
    return [dict(key=f"receipt-{i:04}",name=f"file-{i%7}",date="2026-12-15T09:00:00Z",
                 revision=i%4+1,review=("PENDING_REVIEW","CHANGES_REQUESTED","APPROVED","SUPERSEDED","LEGACY")[i%5],
                 local=("ACCEPTED","NO_LOCAL_COPY")[i%2],search=f"work-{i:04} comment-{i}") for i in range(n)]

def test_pages_are_complete_deterministic_and_disjoint():
    source=rows()
    result=[]
    for i in range(1,8):
        p=history_page(source,page=i,size=20)
        assert p.pages==7 and p.total==125 and p.page==i
        result.extend(r["key"] for r in p.items)
    assert len(result)==len(set(result))==125
    assert history_page(source,page=99).page==7
    assert history_page(source,page=-1).page==1
    assert history_page(source)==history_page(list(reversed(source)))

def test_filters_apply_before_pagination():
    source=rows()
    p=history_page(source,review="CHANGES_REQUESTED",local="ACCEPTED",size=20)
    assert p.total==12 and all(r["review"]=="CHANGES_REQUESTED" and r["local"]=="ACCEPTED" for r in p.items)
    p=history_page(source,query="WORK-0124")
    assert p.total==1 and p.items[0]["key"]=="receipt-0124"
    p=history_page(source,query="missing")
    assert (p.first,p.last,p.total,p.pages,p.page)==(0,0,0,1,1)

def test_sorts_and_invalid_inputs():
    source=rows()
    assert history_page(source,sort="NAME_ASC").items[0]["name"]=="file-0"
    assert history_page(source,sort="NAME_DESC").items[0]["name"]=="file-6"
    assert history_page(source,sort="REVISION_DESC").items[0]["revision"]==4
    assert history_page(source,sort="REVIEW_PRIORITY").items[0]["review"]=="CHANGES_REQUESTED"
    for kw in (dict(size=0),dict(size=True),dict(page=True),dict(sort="BAD"),dict(review="BAD"),dict(local="BAD")):
        with pytest.raises(ValueError):history_page(source,**kw)


def test_augmentation_filter_and_counts():
    from desktop.history_paging import status_counts
    source=rows(125)
    for i,r in enumerate(source):r["augmentation"]="READY" if i%5==2 else "BLOCKED"
    p=history_page(source,review="APPROVED",augmentation="READY",size=20)
    assert p.total==25 and p.pages==2
    assert status_counts(source)["APPROVED"]==25
    assert status_counts(source)["IN_REVIEW"]==0
    assert history_page(source,review="APPROVED",augmentation="BLOCKED").total==0
