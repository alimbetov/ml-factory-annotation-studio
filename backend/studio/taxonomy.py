"""Append-only local taxonomy. IDs, names and COCO IDs are immutable."""
def catalog(db):
    return [dict(row) for row in db.execute("SELECT * FROM taxonomy_categories ORDER BY coco_id")]

def labels(db):
    return {row["id"]:row["name"] for row in catalog(db)}

def version(db):
    return db.execute("SELECT max(introduced_version) FROM taxonomy_categories").fetchone()[0]

def revision_version(db,asset_id,revision):
    row=db.execute("SELECT taxonomy_version FROM revision_taxonomy WHERE asset_id=? AND revision=?",(asset_id,revision)).fetchone()
    if row is None: raise ValueError("Missing revision taxonomy")
    return row[0]
