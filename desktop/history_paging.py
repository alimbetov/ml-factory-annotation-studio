"""Deterministic filtering and pagination of a validated, scoped history snapshot."""
from dataclasses import dataclass
from datetime import datetime, timezone

REVIEW_STATES=("NOT_SUBMITTED","PENDING_REVIEW","IN_REVIEW","CHANGES_REQUESTED","APPROVED","SUPERSEDED","LEGACY")
AUG_STATES=("BLOCKED","READY","GENERATED","NOT_APPLICABLE")
LOCAL_STATES=("ACCEPTED","COMMIT_UNKNOWN","STAGED","CANCELLED","NO_LOCAL_COPY","LEGACY")
SORTS=("NEWEST","OLDEST","NAME_ASC","NAME_DESC","REVISION_DESC","REVIEW_PRIORITY")
PAGE_SIZES=(20,50,100)
PRIORITY={s:i for i,s in enumerate(("CHANGES_REQUESTED","IN_REVIEW","PENDING_REVIEW","NOT_SUBMITTED","APPROVED","SUPERSEDED","LEGACY"))}

@dataclass(frozen=True)
class HistoryPage:
    items: tuple
    page: int
    pages: int
    total: int
    first: int
    last: int

def history_page(rows, *, query="", review="ALL", local="ALL", augmentation="ALL", sort="NEWEST", page=1, size=20):
    if review not in ("ALL",*REVIEW_STATES) or local not in ("ALL",*LOCAL_STATES):
        raise ValueError("Unknown history filter")
    if sort not in SORTS or type(size) is not int or size not in PAGE_SIZES or type(page) is not int:
        raise ValueError("Invalid history pagination")
    if augmentation not in ("ALL",*AUG_STATES):raise ValueError("Unknown augmentation filter")
    query=query.strip().casefold()
    selected=[r for r in rows if (review=="ALL" or r["review"]==review)
              and (local=="ALL" or r["local"]==local)
              and (augmentation=="ALL" or r.get("augmentation","NOT_APPLICABLE")==augmentation)
              and (not query or query in r["search"].casefold())]
    # Stable tie-breaker is immutable receipt identity, never row position.
    selected.sort(key=lambda r:r["key"])
    def date(r):
        value=datetime.fromisoformat(r["date"].replace("Z","+00:00"))
        return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value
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


def status_counts(rows):
    """Counts of registry entries (submission revisions), not unique files."""
    return {state:sum(r["review"]==state for r in rows) for state in REVIEW_STATES}
