"""Revision-bound local selection; batch orchestration over existing MOCK v2 outbox.
A source family is the actual local root lineage, not filename or a split assignment.
No synthetic receipt, no automatic review, no alternate dataset format.
"""
from .db import transaction,utc_now
from .mock_catalog import workspace_for
from . import review_workflow

MAX_FAMILY=100

class SourceFamilySubmission:
    def __init__(self,outbox):
        self.outbox=outbox
        self.studio=outbox.studio
        self.authority=outbox.authority
        self.session=outbox.session
        self._scope()
        with transaction(self.studio.db_path,write=True) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS source_family_marks(
                asset_id TEXT PRIMARY KEY REFERENCES assets(id), revision INTEGER NOT NULL,
                marked_at TEXT NOT NULL,
                FOREIGN KEY(asset_id,revision) REFERENCES annotation_revisions(asset_id,revision))""")
            db.execute("""CREATE TABLE IF NOT EXISTS source_family_attempts(
                asset_id TEXT NOT NULL, revision INTEGER NOT NULL,
                reason TEXT NOT NULL, attempted_at TEXT NOT NULL,
                PRIMARY KEY(asset_id,revision),
                FOREIGN KEY(asset_id,revision) REFERENCES annotation_revisions(asset_id,revision))""")

    def _scope(self):
        self.authority.check_member(self.session)
        if self.studio.workspace!=workspace_for(self.authority.root,self.session):
            raise PermissionError("Foreign family workspace")

    def marks(self):
        self._scope()
        with transaction(self.studio.db_path) as db:
            return {r["asset_id"]:r["revision"] for r in db.execute("SELECT asset_id,revision FROM source_family_marks")}

    def _family(self,identifier):
        self._scope()
        assets={a["id"]:a for a in self.studio.list_assets()}
        if identifier not in assets:raise ValueError("Material unavailable")
        def lineage(key):
            seen=set();depth=0
            while assets[key]["parentId"] is not None:
                if key in seen or depth>=MAX_FAMILY:raise ValueError("Invalid source lineage")
                seen.add(key);key=assets[key]["parentId"];depth+=1
                if key not in assets:raise ValueError("Missing source parent")
            return key,depth
        root,_=lineage(identifier)
        result=[]
        for key,a in assets.items():
            source,depth=lineage(key)
            if source==root:result.append(dict(a,depth=depth))
        if len(result)>MAX_FAMILY:raise ValueError("Family exceeds 100 active materials")
        return root,sorted(result,key=lambda a:(a["depth"],a["id"]))

    def inventory(self,identifier):
        root,rows=self._family(identifier)
        marks=self.marks()
        jobs={(j["asset_id"],j["revision"]):j for j in self.outbox.jobs()}
        with transaction(self.studio.db_path) as db:
            attempts={(r["asset_id"],r["revision"]):r["reason"] for r in db.execute("SELECT asset_id,revision,reason FROM source_family_attempts")}
        with transaction(self.authority.db) as remote:
            for a in rows:
                key=a["id"];revision=a["revision"]
                a["eligible"]=a["status"]=="APPROVED" and self.studio.material_binding(key) is not None
                a["marked"]=marks.get(key)==revision and a["eligible"]
                a["staleMark"]=key in marks and marks[key]!=revision
                job=jobs.get((key,revision))
                a["lastError"]=attempts.get((key,revision))
                a["transfer"]=job["state"] if job else ("BLOCKED" if a["lastError"] else "NOT_SUBMITTED")
                a["review"]="NOT_SUBMITTED"
                a["operationId"]=job["id"] if job else None
                if job:
                    receipt=review_workflow.authority_receipt(remote,self.session,job["id"])
                    if receipt:
                        if (receipt["assetId"],receipt["revision"],receipt["archiveSha256"],receipt["manifestDigest"])!=(key,revision,job["archive_sha"],job["manifest_sha"]):
                            raise ValueError("Family receipt mismatch")
                        a["review"]="SUPERSEDED" if receipt["superseded"] else receipt["reviewStatus"]
                    elif job["state"]=="ACCEPTED":
                        raise ValueError("Accepted family receipt missing")
        return root,rows

    def replace_marks(self,identifier,selected):
        """Replace only this family's selection; never carry a mark onto a new revision."""
        root,rows=self._family(identifier)
        by_id={a["id"]:a for a in rows}
        if not isinstance(selected,dict) or len(selected)>MAX_FAMILY:
            raise ValueError("Invalid family selection")
        for key,rev in selected.items():
            a=by_id.get(key)
            if a is None or type(rev) is not int or a["revision"]!=rev or a["status"]!="APPROVED" or self.studio.material_binding(key) is None:
                raise ValueError("Select exact current approved bound revision")
        from .db import latest_revision
        with transaction(self.studio.db_path,write=True) as db:
            for key,rev in selected.items():
                self.studio._asset(db,key)
                current=latest_revision(db,key)
                if current is None or current["revision"]!=rev or current["status"]!="APPROVED":
                    raise ValueError("Revision changed before marking")
            db.executemany("DELETE FROM source_family_marks WHERE asset_id=?",[(a["id"],) for a in rows])
            db.executemany("INSERT INTO source_family_marks VALUES (?,?,?)",
                           [(k,v,utc_now()) for k,v in selected.items()])
        return root

    def send_marked(self,identifier,expected,*,progress=lambda _:None):
        """Independent durable receipts; partial completion is intentional and visible."""
        _,rows=self.inventory(identifier)
        selected={a["id"]:a["revision"] for a in rows if a["marked"]}
        if not selected or selected!=expected:
            raise ValueError("Family selection or revision changed; preview again")
        results=[]
        for a in rows:
            key,rev=a["id"],a["revision"]
            if key not in selected:continue
            progress("MOCK · "+a["name"])
            try:
                job=self.outbox.stage(key,rev)
                if job["state"]=="CANCELLED":
                    raise ValueError("Package cancelled; restore explicitly in Outbox")
                receipt=self.outbox.send(job["id"])
                with transaction(self.studio.db_path,write=True) as db:
                    db.execute("DELETE FROM source_family_attempts WHERE asset_id=? AND revision=?",(key,rev))
                results.append(dict(assetId=key,revision=rev,name=a["name"],status="ACCEPTED",
                                    operationId=job["id"],receiptId=receipt["receiptId"]))
            except (ValueError,PermissionError) as exc:
                with transaction(self.studio.db_path,write=True) as db:
                    db.execute("""INSERT INTO source_family_attempts VALUES (?,?,?,?)
                        ON CONFLICT(asset_id,revision) DO UPDATE SET reason=excluded.reason,attempted_at=excluded.attempted_at""",
                        (key,rev,str(exc),utc_now()))
                results.append(dict(assetId=key,revision=rev,name=a["name"],status="BLOCKED",reason=str(exc)))
        return results
