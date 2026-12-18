"""MOCK task policy authority: existing taxonomy administrator, immutable versions."""
from .db import transaction,utc_now
from .project_taxonomy import TaxonomyAuthority,TAXONOMY_ADMINS
from .training_class_mapping import canonical,digest,json_object,require
from .cv2d_task_policy import verify_policy,MAX_POLICIES,MAX_SET_BYTES


def _ensure(db):
    db.execute("""CREATE TABLE IF NOT EXISTS cv2d_policy_versions(
        project TEXT NOT NULL, sha TEXT NOT NULL, profile TEXT NOT NULL, domain TEXT NOT NULL,
        taxonomy_sha TEXT NOT NULL, payload BLOB NOT NULL, actor TEXT NOT NULL,
        approved_at TEXT NOT NULL, PRIMARY KEY(project,sha))""")
    db.execute("""CREATE TABLE IF NOT EXISTS cv2d_policy_current(
        project TEXT NOT NULL, profile TEXT NOT NULL, domain TEXT NOT NULL, sha TEXT NOT NULL,
        PRIMARY KEY(project,profile,domain),
        FOREIGN KEY(project,sha) REFERENCES cv2d_policy_versions(project,sha))""")
    for action in ("UPDATE","DELETE"):
        db.execute(f"""CREATE TRIGGER IF NOT EXISTS cv2d_policy_versions_no_{action.lower()}
            BEFORE {action} ON cv2d_policy_versions BEGIN SELECT RAISE(ABORT,'Immutable task policy'); END""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS cv2d_policy_versions_no_replace
        BEFORE INSERT ON cv2d_policy_versions WHEN EXISTS(
        SELECT 1 FROM cv2d_policy_versions WHERE project=NEW.project AND sha=NEW.sha)
        BEGIN SELECT RAISE(ABORT,'Immutable task policy'); END""")


def publish(authority,administrator,raw,expected_sha=None):
    project=TAXONOMY_ADMINS.get(administrator)
    if project is None:raise PermissionError("MOCK taxonomy administrator required")
    TaxonomyAuthority(authority)
    with transaction(authority.db,write=True) as db:
        _ensure(db)
        active=TaxonomyAuthority.current_row(db,project)
        d,t=TaxonomyAuthority._verified(db,project,active["sha"])
        sha=digest(raw);p=verify_policy(raw,sha,d,t)
        key=(project,p["taskProfile"],p["domain"])
        row=db.execute("SELECT sha FROM cv2d_policy_current WHERE project=? AND profile=? AND domain=?",key).fetchone()
        previous=row["sha"] if row else None
        require(previous==expected_sha,"CV2D_POLICY_VERSION_CONFLICT")
        if previous==sha:return sha
        require(db.execute("SELECT 1 FROM cv2d_policy_versions WHERE project=? AND sha=?",(project,sha)).fetchone() is None,
                "CV2D_POLICY_VERSION_ALREADY_RETIRED")
        db.execute("INSERT INTO cv2d_policy_versions VALUES (?,?,?,?,?,?,?,?)",
                   (project,sha,p["taskProfile"],p["domain"],d.sha256,raw,administrator,utc_now()))
        db.execute("""INSERT INTO cv2d_policy_current VALUES (?,?,?,?)
            ON CONFLICT(project,profile,domain) DO UPDATE SET sha=excluded.sha""",(*key,sha))
        return sha


def verify_pins(db,project,taxonomy_sha,bundle,*,current):
    require(isinstance(bundle,bytes) and 0<len(bundle)<=MAX_SET_BYTES,"CV2D_POLICY_BUNDLE_SIZE")
    values=json_object(bundle)
    require(canonical(values)==bundle and 1<=len(values)<=MAX_POLICIES,"CV2D_POLICY_BUNDLE")
    require(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='cv2d_policy_versions'").fetchone()
            is not None,"CV2D_POLICY_NOT_APPROVED")
    if current:
        require(TaxonomyAuthority.current_row(db,project)["sha"]==taxonomy_sha,"CV2D_TAXONOMY_NOT_CURRENT")
    pins={}
    for sha,value in values.items():
        raw=canonical(value)
        row=db.execute("SELECT * FROM cv2d_policy_versions WHERE project=? AND sha=?",(project,sha)).fetchone()
        require(row is not None and row["payload"]==raw and digest(raw)==sha
                and row["taxonomy_sha"]==taxonomy_sha,"CV2D_POLICY_NOT_APPROVED")
        if current:
            active=db.execute("SELECT sha FROM cv2d_policy_current WHERE project=? AND profile=? AND domain=?",
                              (project,row["profile"],row["domain"])).fetchone()
            require(active is not None and active["sha"]==sha,"CV2D_POLICY_NOT_CURRENT")
        pins[sha]=raw
    return pins


def list_current(authority,session):
    """Only current, authorized policies for the current project taxonomy."""
    authority.check_member(session)
    TaxonomyAuthority(authority)
    with transaction(authority.db) as db:
        authority.check_member(session,db)
        active=TaxonomyAuthority.current_row(db,session.project_id)
        d,t=TaxonomyAuthority._verified(db,session.project_id,active["sha"])
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='cv2d_policy_current'").fetchone() is None:
            return []
        rows=db.execute("""SELECT v.sha,v.payload FROM cv2d_policy_current c
            JOIN cv2d_policy_versions v ON v.project=c.project AND v.sha=c.sha
            WHERE c.project=? AND v.taxonomy_sha=? ORDER BY c.profile,c.domain""",
            (session.project_id,d.sha256)).fetchall()
        return [(row["sha"],verify_policy(row["payload"],row["sha"],d,t)) for row in rows]


def admin_inventory(authority,administrator):
    """Read published current pointers, including stale taxonomy pins, for one MOCK admin."""
    project=TAXONOMY_ADMINS.get(administrator)
    if project is None:
        raise PermissionError("MOCK taxonomy administrator required")
    TaxonomyAuthority(authority)
    with transaction(authority.db) as db:
        active=TaxonomyAuthority.current_row(db,project)
        descriptor,taxonomy=TaxonomyAuthority._verified(db,project,active["sha"])
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='cv2d_policy_current'").fetchone() is None:
            return descriptor,taxonomy,[]
        rows=db.execute("""SELECT c.profile,c.domain,c.sha,v.taxonomy_sha,v.payload
            FROM cv2d_policy_current c JOIN cv2d_policy_versions v
            ON v.project=c.project AND v.sha=c.sha
            WHERE c.project=? ORDER BY c.profile,c.domain""",(project,)).fetchall()
        result=[]
        for row in rows:
            d,t=TaxonomyAuthority._verified(db,project,row["taxonomy_sha"])
            policy=verify_policy(row["payload"],row["sha"],d,t)
            require((row["profile"],row["domain"])==(policy["taskProfile"],policy["domain"]),
                    "CV2D_POLICY_CURRENT_IDENTITY")
            result.append((row["sha"],policy))
        return descriptor,taxonomy,result
