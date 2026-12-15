"""Bounded shared source and membership administration for offline MOCK."""
from pathlib import Path
import json,tempfile,uuid
from .db import transaction,utc_now
from .mock_catalog import MEMBERS,PROJECTS,Source,member_allowed,verify_bytes
from .images import import_image,digest,MAX_BYTES
from .video import MAX_SOURCE_BYTES,extract_frames

def initialize(authority):
    with transaction(authority.db,write=True) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS team_membership(project TEXT NOT NULL,user_id TEXT NOT NULL,
            active INTEGER NOT NULL CHECK(active IN (0,1)),PRIMARY KEY(project,user_id))""")
        db.execute("""CREATE TABLE IF NOT EXISTS team_sources(project TEXT NOT NULL,source_id TEXT NOT NULL,task_id TEXT NOT NULL,
            name TEXT NOT NULL,media_type TEXT NOT NULL,sha TEXT NOT NULL,size INTEGER NOT NULL,raw BLOB NOT NULL,
            state TEXT NOT NULL CHECK(state IN ('REGISTERED','READY','QUARANTINED')),assignee TEXT,revision INTEGER NOT NULL,
            PRIMARY KEY(project,source_id),UNIQUE(project,task_id))""")
        db.execute("""CREATE TABLE IF NOT EXISTS team_events(id INTEGER PRIMARY KEY,project TEXT NOT NULL,actor TEXT NOT NULL,
            action TEXT NOT NULL,target TEXT NOT NULL,detail TEXT NOT NULL,created_at TEXT NOT NULL)""")

def source_descriptor(row):
    return Source(row["source_id"],1,row["name"],row["media_type"],row["sha"],row["size"],row["task_id"])

class TeamLead:
    def __init__(self,authority,reviewer):
        from .mock_review import REVIEWERS
        if reviewer not in REVIEWERS:raise PermissionError("Team Lead role required")
        self.authority,self.actor,self.project=authority,reviewer,REVIEWERS[reviewer]

    def _event(self,db,action,target,detail):
        db.execute("INSERT INTO team_events(project,actor,action,target,detail,created_at) VALUES (?,?,?,?,?,?)",
                   (self.project,self.actor,action,target,json.dumps(detail,ensure_ascii=False),utc_now()))

    def members(self):
        with transaction(self.authority.db) as db:return {u:member_allowed(db,u,self.project) for u in MEMBERS}

    def set_member(self,user,active):
        if user not in MEMBERS or type(active) is not bool:raise ValueError("Unknown annotator or membership state")
        with transaction(self.authority.db,write=True) as db:
            if member_allowed(db,user,self.project)==active:return
            detail={"active":active}
            if not active:
                # Revoke access and return assignments in the same authority transaction.
                # Preserve rows/revisions: a stale lease or source revision cannot be reused.
                leases=db.execute("UPDATE leases SET owner=NULL,revision=revision+1,expires=0 WHERE project=? AND owner=?",(self.project,user)).rowcount
                assignments=db.execute("UPDATE team_sources SET assignee=NULL,revision=revision+1 WHERE project=? AND assignee=?",(self.project,user)).rowcount
                detail.update(revokedLeases=leases,returnedAssignments=assignments)
            db.execute("INSERT INTO team_membership VALUES (?,?,?) ON CONFLICT(project,user_id) DO UPDATE SET active=excluded.active",(self.project,user,int(active)))
            self._event(db,"MEMBERSHIP",user,detail)

    def rows(self):
        entries={s.id:dict(source=s,state="READY",assignee=None,revision=0) for s in self.authority.fixture_sources(self.project)}
        with transaction(self.authority.db) as db:
            for row in db.execute("SELECT source_id,task_id,name,media_type,sha,size,state,assignee,revision FROM team_sources WHERE project=? ORDER BY source_id",(self.project,)):
                entries[row["source_id"]]=dict(source=source_descriptor(row),state=row["state"],assignee=row["assignee"],revision=row["revision"])
            leases={r["task"]:dict(r) for r in db.execute("SELECT * FROM leases WHERE project=?",(self.project,))}
        for row in entries.values():
            lease=leases.get(row["source"].task_id)
            row["leaseOwner"]=lease["owner"] if lease and lease["expires"]>self.authority.clock() else None
        return list(entries.values())

    def register(self,path):
        path=Path(path)
        if not path.is_file() or path.is_symlink() or not path.name or len(path.name)>180 or "/" in path.name or "\\" in path.name:raise ValueError("Invalid input path")
        suffix=path.suffix.lower();video=suffix in (".mp4",".mov",".avi")
        if not video and suffix not in (".png",".jpg",".jpeg"):raise ValueError("Unsupported source format")
        limit=MAX_SOURCE_BYTES if video else MAX_BYTES
        if not 0<path.stat().st_size<=limit:raise ValueError("Source size limit")
        with path.open("rb") as stream:raw=stream.read(limit+1)
        if not 0<len(raw)<=limit:raise ValueError("Source size limit")
        sha=digest(raw)
        if video:
            with tempfile.TemporaryDirectory(prefix="mlf-lead-") as tmp:
                snapshot=Path(tmp)/("source"+suffix);snapshot.write_bytes(raw)
                extract_frames(snapshot,sha,len(raw),600_000_000,checkpoint=lambda:None,progress=lambda _:None)
            mime={".mp4":"video/mp4",".mov":"video/quicktime",".avi":"video/x-msvideo"}[suffix]
        else:
            data=import_image(raw);expected="PNG" if suffix==".png" else "JPEG"
            if data["sourceFormat"]!=expected:raise ValueError("Image extension mismatch")
            mime="image/png" if expected=="PNG" else "image/jpeg"
        with transaction(self.authority.db,write=True) as db:
            old=db.execute("SELECT source_id,task_id,name,media_type,sha,size FROM team_sources WHERE project=? AND sha=?",(self.project,sha)).fetchone()
            if old is not None:return source_descriptor(old)
            identifier="managed-"+str(uuid.uuid4());task="task-"+str(uuid.uuid4())
            db.execute("INSERT INTO team_sources VALUES (?,?,?,?,?,?,?,?,?,?,?)",(self.project,identifier,task,path.name,mime,sha,len(raw),raw,"REGISTERED",None,1))
            self._event(db,"REGISTER",identifier,{"sha256":sha,"taskId":task})
        return Source(identifier,1,path.name,mime,sha,len(raw),task)

    def change(self,source_id,expected,state,assignee=None):
        if type(expected) is not int or state not in ("REGISTERED","READY","QUARANTINED"):raise ValueError("Invalid source state or revision")
        if state!="READY" and assignee is not None:raise ValueError("Only READY source can be assigned")
        fixtures={s.id:s for s in self.authority.fixture_sources(self.project)}
        with transaction(self.authority.db,write=True) as db:
            row=db.execute("SELECT * FROM team_sources WHERE project=? AND source_id=?",(self.project,source_id)).fetchone()
            if row is None:
                s=fixtures.get(source_id)
                if s is None or expected!=0:raise ValueError("Unknown source or revision conflict")
                from .mock_catalog import _fixtures
                raw=next(d for n,_,d in _fixtures(self.project) if n==s.name);verify_bytes(s,raw)
                db.execute("INSERT INTO team_sources VALUES (?,?,?,?,?,?,?,?,?,?,?)",(self.project,s.id,s.task_id,s.name,s.media_type,s.sha256,s.size,raw,"READY",None,0))
                row=db.execute("SELECT * FROM team_sources WHERE project=? AND source_id=?",(self.project,source_id)).fetchone()
            if row["revision"]!=expected:raise ValueError("Source revision conflict")
            if assignee is not None and not member_allowed(db,assignee,self.project):raise PermissionError("Assignee not a project member")
            if (state,assignee)==(row["state"],row["assignee"]):return expected
            lease=db.execute("SELECT owner,expires FROM leases WHERE project=? AND task=?",(self.project,row["task_id"])).fetchone()
            if lease and lease["owner"] and lease["expires"]>self.authority.clock():raise ValueError("Release active lease before changing assignment/readiness")
            db.execute("UPDATE team_sources SET state=?,assignee=?,revision=revision+1 WHERE project=? AND source_id=?",(state,assignee,self.project,source_id))
            self._event(db,"SOURCE_STATE",source_id,{"previousState":row["state"],"previousAssignee":row["assignee"],"state":state,"assignee":assignee,"revision":expected+1})
            return expected+1
