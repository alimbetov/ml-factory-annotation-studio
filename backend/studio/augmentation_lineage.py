"""Current augmentation lineage, without mutation of historical revisions."""
from .db import latest_revision

def stale_reason(db,asset):
    current=asset;seen=set()
    while current["parent_id"] is not None:
        if current["id"] in seen or len(seen)>=100:
            raise ValueError("Invalid augmentation lineage cycle/depth")
        seen.add(current["id"])
        parent=db.execute("SELECT id,project_id,kind,parent_id,parent_revision,group_id,source_id,source_sha FROM assets WHERE id=? AND project_id=?",
                          (current["parent_id"],current["project_id"])).fetchone()
        if parent is None or parent["group_id"]!=current["group_id"] or parent["source_id"]!=current["source_id"] or parent["source_sha"]!=current["source_sha"]:
            raise ValueError("Invalid augmentation ancestor identity")
        if current["kind"]=="AUGMENTED_IMAGE":
            pinned=current["parent_revision"]
            if type(pinned) is not int or pinned<1:raise ValueError("Missing augmentation parent revision")
            old=db.execute("SELECT status FROM annotation_revisions WHERE asset_id=? AND revision=?",(parent["id"],pinned)).fetchone()
            if old is None or old["status"]!="APPROVED":raise ValueError("Invalid historical augmentation parent")
            latest=latest_revision(db,parent["id"])
            if latest is None or latest["revision"]!=pinned or latest["status"]!="APPROVED":
                return "STALE_AUGMENTATION: parent "+parent["id"]+" revision "+str(pinned)+" is no longer current"
        current=parent
    if current["kind"]=="AUGMENTED_IMAGE":raise ValueError("Augmentation parent missing")
    return None

def require_current(db,asset):
    reason=stale_reason(db,asset)
    if reason:raise ValueError(reason)
