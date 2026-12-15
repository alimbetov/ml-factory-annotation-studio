"""Deterministic filtering and pagination of a validated, scoped history snapshot."""
from dataclasses import dataclass
from datetime import datetime

REVIEW_STATES=("PENDING_REVIEW","CHANGES_REQUESTED","APPROVED","SUPERSEDED","LEGACY")
LOCAL_STATES=("ACCEPTED","COMMIT_UNKNOWN","STAGED","CANCELLED","NO_LOCAL_COPY","LEGACY")
SORTS=("NEWEST","OLDEST","NAME_ASC","NAME_DESC","REVISION_DESC","REVIEW_PRIORITY")
PAGE_SIZES=(20,50,100)
PRIORITY={"CHANGES_REQUESTED":0,"PENDING_REVIEW":1,"APPROVED":2,"SUPERSEDED":3,"LEGACY":4}

@dataclass(frozen=True)
class HistoryPage:
    items: tuple
    page: int
    pages: int
    total: int
    first: int
    last: int

def history_page(rows, *, query="", review="ALL", local="ALL", sort="NEWEST", page=1, size=20):
    if review not in ("ALL",*REVIEW_STATES) or local not in ("ALL",*LOCAL_STATES):
        raise ValueError("Unknown history filter")
    if sort not in SORTS or type(size) is not int or size not in PAGE_SIZES or type(page) is not int:
        raise ValueError("Invalid history pagination")
    query=query.strip().casefold()
    selected=[r for r in rows if (review=="ALL" or r["review"]==review)
              and (local=="ALL" or r["local"]==local)
              and (not query or query in r["search"].casefold())]
    # Stable tie-breaker is immutable receipt identity, never row position.
    selected.sort(key=lambda r:r["key"])
    def date(r):return datetime.fromisoformat(r["date"].replace("Z","+00:00"))
    selected.sort(key=date,reverse=sort!="OLDEST")
    if sort in ("NAME_ASC","NAME_DESC"):
        selected.sort(key=lambda r:r["name"].casefold(),reverse=sort=="NAME_DESC")
    elif sort=="REVISION_DESC":
        selected.sort(key=lambda r:r["revision"],reverse=True)
    elif sort=="REVIEW_PRIORITY":
        selected.sort(key=lambda r:PRIORITY[r["review"]])
    total=len(selected)
    pages=max(1,(total+size-1)//size)
    page=max(1,min(page,pages))
    start=(page-1)*size
    return HistoryPage(tuple(selected[start:start+size]),page,pages,total,
                       start+1 if total else 0,min(start+size,total))
