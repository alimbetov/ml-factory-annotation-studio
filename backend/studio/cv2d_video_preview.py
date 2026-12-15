"""Project-bound read-only sequence for existing Universal2D video frames.

Reuses CV2D source provenance and taxonomy. No approval, database writes,
new DTO, alternate import, or separate editor. Candidate bridge only.
"""
from dataclasses import dataclass
from .db import transaction
from .images import digest
from .segmentation import ImageIdentity
from .semantic_binding import binding,labels_for
from .project_taxonomy import TaxonomyAuthority
from .cv2d_source_provenance import collect_extended
from .mock_catalog import workspace_for
from .video_onnx_cpu import MAX_FRAMES,ForwardSession,MODEL,model_fingerprint
from .segmentation import Proposal,require_consistent_proposal
from .video import int64

@dataclass(frozen=True)
class BoundFrame:
    identity:ImageIdentity
    source_id:str
    source_version:int
    source_sha:str
    video_id:str
    decoded_index:int
    pts:int
    taxonomy_key:tuple

def read_frame(studio,session,authority,identifier):
    authority.check_member(session)
    if studio.workspace!=workspace_for(authority.root,session):
        raise PermissionError("VIDEO_FOREIGN_WORKSPACE")
    with transaction(studio.db_path) as db:
        scope=studio.project_scope(db)
        if scope is None or (scope["project_id"],scope["user_id"])!=(session.project_id,session.user_id):
            raise PermissionError("VIDEO_SCOPE_MISMATCH")
        asset=studio._asset(db,identifier)
        # Tracking operates only on imported original canonical frames.
        # PREPARE/SARA projection and acceptance remain separate gates.
        if asset["source_format"]!="VIDEO_FRAME" or asset["parent_id"] is not None:
            raise ValueError("VIDEO_ORIGINAL_FRAME_REQUIRED")
        studio.require_project_binding(db,identifier)
        bound=binding(db,identifier)
        if bound is None or bound["project_id"]!=session.project_id:
            raise ValueError("VIDEO_TAXONOMY_REQUIRED")
        descriptor,_=TaxonomyAuthority(authority).current(session)
        if (bound["project_id"],bound["taxonomy_id"],bound["version"],bound["sha"])!=(descriptor.project_id,descriptor.taxonomy_id,descriptor.version,descriptor.sha256):
            raise ValueError("VIDEO_TAXONOMY_NOT_CURRENT")
        remote,source=collect_extended(db,asset,session,authority)
        lease=authority.lease(session,remote.task_id)
        if lease["owner"]!=session.user_id or lease["expires"]<=authority.clock():
            raise PermissionError("VIDEO_ACTIVE_LEASE_REQUIRED")
        frame=source["videoFrame"]
        if frame is None or source["sourceOrigin"] not in ("LOCAL_VIDEO","SERVER_VIDEO"):
            raise ValueError("VIDEO_SOURCE_REQUIRED")
        current=studio._current(db,asset)
        if current["status"]!="DRAFT" or current["objects"] or current["imageDisposition"]=="NEGATIVE":
            raise ValueError("VIDEO_EMPTY_DRAFT_REQUIRED")
        png=asset["canonical_blob"]
        if digest(png)!=asset["canonical_sha"]:raise ValueError("VIDEO_CANONICAL_SHA")
        identity=ImageIdentity(identifier,asset["canonical_sha"],current["revision"],asset["width"],asset["height"])
        row=BoundFrame(identity,remote.id,remote.version,remote.sha256,frame["sourceVideoId"],
            frame["decodedFrameIndex"],int64(frame["sourcePts"],"sourcePts"),
            (bound["project_id"],bound["taxonomy_id"],bound["version"],bound["sha"]))
        return row,png,frozenset(labels_for(db,identifier))

def compatible(frames):
    if not 2<=len(frames)<=MAX_FRAMES or len({f.identity.asset_id for f in frames})!=len(frames):
        raise ValueError("VIDEO_SEQUENCE_SIZE")
    first=frames[0]
    def key(f):
        return (f.source_id,f.source_version,f.source_sha,f.video_id,f.taxonomy_key,f.identity.width,f.identity.height)
    if any(key(f)!=key(first) for f in frames):
        raise ValueError("VIDEO_SEQUENCE_IDENTITY_MISMATCH")
    if any(b.decoded_index<=a.decoded_index or b.pts<=a.pts for a,b in zip(frames,frames[1:])):
        raise ValueError("VIDEO_SEQUENCE_ORDER")

def preview(studio,session,authority,engine,identifiers,seeds,*,checkpoint=lambda:None,progress=lambda message:None,session_factory=ForwardSession):
    """Return only revision-bound proposal objects; replay source before each inference.
    Deliberate first scope: at most 16 sampled frames; no new persistence contract.
    """
    identifiers=tuple(identifiers)
    if not 2<=len(identifiers)<=16 or len(set(identifiers))!=len(identifiers):
        raise ValueError("VIDEO_PREVIEW_LIMIT")
    frames=[]
    for identifier in identifiers:
        checkpoint()
        frame,_,allowed=read_frame(studio,session,authority,identifier)
        if any(category not in allowed for category,_ in seeds.values()):
            raise ValueError("VIDEO_CATEGORY_NOT_ASSIGNABLE")
        frames.append(frame)
    compatible(frames)
    runner=session_factory(engine,frames[0].source_sha,len(frames),seeds)
    results=[]
    for i,frame in enumerate(frames):
        checkpoint()
        actual,png,allowed=read_frame(studio,session,authority,frame.identity.asset_id)
        if actual!=frame or any(category not in allowed for category,_ in seeds.values()):
            raise ValueError("VIDEO_STALE_FRAME")
        progress(f"Video preview {i+1}/{len(frames)}")
        proposals=runner.predict_frame(frame.source_sha,frame.pts,frame.identity,png)
        if set(proposals)!=set(seeds):raise ValueError("VIDEO_TRACK_INVENTORY")
        for track,proposal in proposals.items():
            if proposal is not None and (not isinstance(proposal,Proposal) or proposal.image!=frame.identity or proposal.category!=seeds[track][0] or proposal.model!=MODEL):
                raise ValueError("VIDEO_PROPOSAL_IDENTITY")
        results.append((frame,proposals))
    # Reject all results if any revision/source/taxonomy changed during computation.
    for frame in frames:
        checkpoint()
        actual,_,_=read_frame(studio,session,authority,frame.identity.asset_id)
        if actual!=frame:raise ValueError("VIDEO_STALE_RESULT")
    return tuple(results)


def forward_ids(studio,identifier,limit):
    """Ordered existing extracted frames, no decode/import or database mutation."""
    from .db import PROJECT_ID
    if type(limit) is not int or not 2<=limit<=16:raise ValueError("VIDEO_PREVIEW_LIMIT")
    with transaction(studio.db_path) as db:
        rows=db.execute("""SELECT f.asset_id FROM video_frames f JOIN video_sources v ON v.id=f.video_id
             WHERE v.project_id=? AND f.video_id=(SELECT video_id FROM video_frames WHERE asset_id=?)
             AND f.decoded_index>=(SELECT decoded_index FROM video_frames WHERE asset_id=?)
             ORDER BY f.decoded_index LIMIT ?""",(PROJECT_ID,identifier,identifier,limit)).fetchall()
    ids=tuple(r["asset_id"] for r in rows)
    if len(ids)<2 or ids[0]!=identifier:raise ValueError("VIDEO_KEYFRAME_AND_FOLLOWING_FRAME_REQUIRED")
    return ids

def accept_frame(studio,session,authority,frame,proposal,*,confirmed=False):
    """Explicit human acceptance of one preview; existing immutable AI DRAFT event.
    No tracking-specific wire contract and no automatic approval.
    """
    if confirmed is not True:raise PermissionError("VIDEO_EXPLICIT_CONFIRMATION_REQUIRED")
    actual,_,allowed=read_frame(studio,session,authority,frame.identity.asset_id)
    if actual!=frame:raise ValueError("VIDEO_STALE_RESULT")
    if (not isinstance(proposal,Proposal) or proposal.image!=frame.identity or proposal.category not in allowed
            or proposal.model!=MODEL or proposal.model_sha256!=model_fingerprint()):
        raise ValueError("VIDEO_PROPOSAL_IDENTITY")
    # Existing transaction fences image revision and canonical bytes and records
    # AI provenance. Source/lease checks above are not a cross-DB atomic fence.
    return studio.accept_proposal(proposal)
