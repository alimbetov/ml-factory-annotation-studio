"""Project-wide MOCK dataset selection without merging independent R9 ledgers.

Each version retains the verified source pairs and the existing immutable
dataset registry in its primary pair. The project-scoped version directory is
published exclusively only after all selections, split history and ZIP pass.
"""
from contextlib import ExitStack
import hashlib
from pathlib import Path
import re
import tempfile
import zipfile

from filelock import FileLock

from .authority_recovery import _directory, _destination, _sync_tree, _scope_paths, _key, _file_hash
from .content_store import ContentStore, _publish_no_replace
from .cv2d_dataset_contract import SPLITS, validate_snapshot_inventory
from .cv2d_keypoint_dataset import _archive, _collect, _freeze_registry, _snapshot
from .cv2d_keypoint_managed import current, entries, validate_live_anchor
from .cv2d_keypoint_publication import _fork
from .cv2d_keypoint_storage import _selected_pair
from .cv2d_keypoint_recipe import build_keypoint_recipe_candidate
from .db import transaction
from .mock_catalog import MockSession
from .mock_dataset import MockDatasetRegistry
from .mock_dataset_export import MAX_EXPORT
from .mock_review import REVIEWERS
from .training_class_mapping import canonical, digest, json_object, require


def _base(authority,project,dataset_id):
    MockDatasetRegistry._identity(dataset_id)
    source=_directory(authority.root)
    return _directory(source.parent/(source.name+"-keypoints")/"datasets"/digest(canonical([project,dataset_id])))


def _versions(base):
    if not base.exists():return []
    require(base.is_dir(),"Invalid managed dataset storage")
    versions={}
    for path in base.iterdir():
        match=re.fullmatch(r"v([0-9]{8})",path.name)
        if match:
            number=int(match[1])
            require(number>0 and _directory(path).is_dir(),"Invalid managed dataset version")
            versions[number]=_directory(path)
    require(sorted(versions)==list(range(1,len(versions)+1)),"Dataset version history gap")
    return [versions[n] for n in sorted(versions)]


def _manifest(path):
    require(not path.is_symlink() and path.is_file() and path.stat().st_size<=MAX_EXPORT,"Invalid dataset archive")
    with zipfile.ZipFile(path) as archive:
        entries=[i for i in archive.infolist() if i.filename=="dataset-version.json"]
        require(len(entries)==1 and entries[0].file_size<=64*1024**2,"Invalid dataset manifest")
        raw=archive.read(entries[0])
    manifest=json_object(raw)
    validate_snapshot_inventory(manifest)
    require(canonical(manifest)==raw,"Dataset snapshot mismatch")
    return manifest


def _history(base,project,dataset_id):
    versions=_versions(base)
    if not versions:return []
    history=[_manifest(path/"dataset.zip") for path in versions]
    # Primary pair corresponds to the first receipt in the sorted inventory.
    latest=history[-1]
    session=MockSession(latest["items"][0]["userId"],project)
    with _selected_pair(versions[-1]/"authority",session) as (_,remote,_,_):
        with transaction(remote.db) as db:
            count=db.execute("SELECT COUNT(*) FROM mock_dataset_versions WHERE project=? AND dataset_id=?",
                             (project,dataset_id)).fetchone()[0]
            require(count==len(history),"Dataset version history mismatch")
            for i,snapshot in enumerate(history,1):
                require(snapshot["projectId"]==project and snapshot["datasetId"]==dataset_id and snapshot["version"]==i,
                        "Dataset snapshot identity mismatch")
                frozen=MockDatasetRegistry._read_snapshot(db,project,dataset_id,i)
                require(frozen["manifest"]==snapshot and frozen["manifestSha256"]==digest(canonical(snapshot)),
                        "Dataset snapshot mismatch")
                for item in snapshot["items"]:
                    for table,column,key in (("mock_dataset_group_splits","group_id",item["groupId"]),
                                             ("mock_dataset_image_splits","image_sha",item["imageSha256"])):
                        found=db.execute(f"SELECT split FROM {table} WHERE project=? AND dataset_id=? AND {column}=?",
                                         (project,dataset_id,key)).fetchone()
                        require(found is not None and found["split"]==item["split"],"Cross-version split conflict")
    return history


def managed_dataset_version(authority,reviewer,dataset_id):
    project=REVIEWERS.get(reviewer)
    require(project is not None,"Independent MOCK reviewer required")
    return len(_history(_base(authority,project,dataset_id),project,dataset_id))


def managed_approved_entries(authority,reviewer,*,checkpoint=lambda:None,include_unavailable=False):
    project=REVIEWERS.get(reviewer)
    require(project is not None,"Independent MOCK reviewer required")
    approved=[]
    for entry in entries(authority,project,checkpoint=checkpoint):
        if entry["state"]!="APPROVED":continue
        try:validate_live_anchor(authority,entry)
        except (ValueError,PermissionError) as exc:
            if not include_unavailable:continue
            entry=dict(entry,unavailable=str(exc))
        approved.append(entry)
        require(len(approved)<=100,"Pilot list exceeds 100 approved receipts")
    return approved


def _lock_selection(authority,reviewer,keys,locks,checkpoint):
    available={}
    project=REVIEWERS[reviewer]
    for entry in entries(authority,project,checkpoint=checkpoint):
        if entry["state"]!="APPROVED":continue
        receipt=entry["receipt"]
        key=(entry["session"].user_id,receipt["operationId"],receipt["receiptId"])
        require(key not in available,"Duplicate managed receipt")
        available[key]=entry
    require(set(keys)<=set(available),"Approved current managed receipt required")
    chosen={key:available[key] for key in keys}
    roots={}
    for entry in chosen.values():
        require(roots.setdefault(entry["base"],entry["root"])==entry["root"],"KEYPOINT_MANAGED_HEAD_CHANGED")
    for material,root in sorted(roots.items()):
        locks.enter_context(current(material,root))
    for entry in chosen.values():validate_live_anchor(authority,entry)
    return chosen,roots


def publish_managed_keypoint_dataset(authority,*,reviewer,dataset_id,expected_version,selections,
                                     checkpoint=lambda:None,before_publish=lambda:None):
    project=REVIEWERS.get(reviewer)
    require(project is not None,"Independent MOCK reviewer required")
    require(type(expected_version) is int and 0<=expected_version<99999999,"Dataset version conflict")
    require(isinstance(selections,(tuple,list)) and 1<=len(selections)<=100,"Invalid dataset size")
    require(all(isinstance(x,(tuple,list)) and len(x)==4 and all(isinstance(v,str) for v in x)
                and x[0]!=reviewer and x[3] in SPLITS for x in selections),"Invalid receipt selection")
    keys=[tuple(x[:3]) for x in selections]
    require(len(set(keys))==len(keys),"Duplicate receipt selection")
    base=_base(authority,project,dataset_id)
    base.mkdir(parents=True,exist_ok=True)
    with FileLock(str(base/".dataset.lock"),timeout=0), ExitStack() as locks:
        history=_history(base,project,dataset_id)
        require(len(history)==expected_version,"Dataset version conflict")
        chosen,roots=_lock_selection(authority,reviewer,keys,locks,checkpoint)
        primary=chosen[sorted(keys)[0]]["base"]
        dest=_destination(base/f"v{expected_version+1:08d}",_directory(authority.root))
        with tempfile.TemporaryDirectory(prefix=".dataset-",dir=base) as tmp:
            stage=Path(tmp)/"publication";stage.mkdir()
            frozen={}
            if len(roots)>1:(stage/"authorities").mkdir()
            for material,root in sorted(roots.items()):
                checkpoint()
                if material==primary:continue
                target=stage/"authorities"/material.name
                _fork(root,target,owner=reviewer,offline=True,operation=lambda _: {},checkpoint=checkpoint)
                frozen[material]=target

            def operation(root):
                frozen[primary]=root
                def resolve(user,operation,receipt):
                    return frozen[chosen[(user,operation,receipt)]["base"]]
                items,records,images,provenance,descriptor,taxonomy=_collect(
                    root,project,selections,checkpoint,resolve_root=resolve)
                snapshot,raw,candidate=_snapshot(project,reviewer,dataset_id,expected_version,items,records,descriptor,taxonomy)
                _freeze_registry(root,project,dataset_id,expected_version,snapshot,raw,history=history)
                _archive(stage/"dataset.zip",snapshot,raw,candidate,images,provenance,descriptor,taxonomy)
                return {"manifestSha256":digest(raw),"version":snapshot["version"],"items":len(items)}

            result=_fork(roots[primary],stage/"authority",owner=reviewer,offline=True,operation=operation,checkpoint=checkpoint)
            _verify_zip(stage/"dataset.zip",result["manifestSha256"],checkpoint)
            _sync_tree(stage)
            for entry in chosen.values():validate_live_anchor(authority,entry)
            checkpoint()
            before_publish()
            _publish_no_replace(stage,dest)
            ContentStore._sync_directory(base)
        return dict(result,destination=str(dest),path=str(dest/"dataset.zip"),authority=str(dest/"authority"))


def _verify_zip(path,manifest_sha,checkpoint):
    snapshot=_manifest(path)
    require(digest(canonical(snapshot))==manifest_sha,"Dataset snapshot mismatch")
    with zipfile.ZipFile(path) as archive:
        infos=archive.infolist()
        names={i.filename for i in infos}
        require(len(names)==len(infos) and sum(i.file_size for i in infos)<=MAX_EXPORT,
                "Dataset archive inventory mismatch")
        require("checksums.sha256" in names and archive.getinfo("checksums.sha256").file_size<=64*1024**2,
                "Dataset archive checksums missing")
        hashes={}
        for line in archive.read("checksums.sha256").decode("utf-8").splitlines():
            sha,name=line.split("  ",1)
            require(re.fullmatch("[0-9a-f]{64}",sha) is not None and name not in hashes,"Dataset checksum mismatch")
            hashes[name]=sha
        require(set(hashes)==names-{"checksums.sha256"},"Dataset archive inventory mismatch")
        for name,sha in hashes.items():
            actual=hashlib.sha256()
            with archive.open(name) as stream:
                while chunk:=stream.read(1024*1024):
                    checkpoint();actual.update(chunk)
            require(actual.hexdigest()==sha,"Dataset archive checksum mismatch")


def _replay_archive(version_dir,snapshot,target,checkpoint):
    """Rebuild the exact frozen archive from every retained, verified pair."""
    primary=_directory(version_dir/"authority")
    additional=version_dir/"authorities"
    roots=[primary]
    if additional.exists():
        for path in sorted(_directory(additional).iterdir()):
            require(re.fullmatch("[0-9a-f]{64}",path.name) is not None and _directory(path).is_dir(),
                    "Invalid frozen Keypoints authority")
            roots.append(_directory(path))
    scopes={root:_scope_paths(root) for root in roots}
    selected={}
    project=snapshot["projectId"]
    for item in snapshot["items"]:
        checkpoint()
        user,operation,receipt=item["userId"],item["operationId"],item["receiptId"]
        session=MockSession(user,project)
        matches=[]
        for root in roots:
            if _key(user,project) not in scopes[root]:continue
            with _selected_pair(root,session) as (_,remote,_,_):
                with transaction(remote.db) as db:
                    if db.execute("""SELECT 1 FROM semantic_mock_receipts WHERE project=? AND user_id=?
                        AND operation_id=?""",(project,user,operation)).fetchone():matches.append(root)
        require(len(matches)==1,"Missing or ambiguous frozen Keypoints receipt")
        selected[(user,operation,receipt)]=matches[0]
    require(set(selected.values())==set(roots),"Unexpected frozen Keypoints authority")
    selections=[(i["userId"],i["operationId"],i["receiptId"],i["split"]) for i in snapshot["items"]]
    items,records,images,provenance,descriptor,taxonomy=_collect(
        primary,project,selections,checkpoint,resolve_root=lambda u,o,r:selected[(u,o,r)])
    require(items==snapshot["items"],"Frozen dataset receipt mismatch")
    raw=canonical(snapshot)
    candidate=build_keypoint_recipe_candidate(raw,digest(raw),descriptor,taxonomy,records,
        {r["policy_sha"] for r in records.values()})
    _archive(target,snapshot,raw,candidate,images,provenance,descriptor,taxonomy)


def export_managed_dataset_zip(authority,reviewer,dataset_id,version,destination,*,checkpoint=lambda:None,
                               before_publish=lambda:None):
    project=REVIEWERS.get(reviewer)
    require(project is not None,"Independent MOCK reviewer required")
    base=_base(authority,project,dataset_id)
    require(base.is_dir(),"Dataset snapshot unavailable")
    with FileLock(str(base/".dataset.lock"),timeout=0), ExitStack() as locks:
        history=_history(base,project,dataset_id)
        require(type(version) is int and 1<=version<=len(history),"Dataset snapshot unavailable")
        snapshot=history[version-1]
        selections=[(i["userId"],i["operationId"],i["receiptId"],i["split"]) for i in snapshot["items"]]
        chosen,_=_lock_selection(authority,reviewer,[x[:3] for x in selections],locks,checkpoint)
        # Historical storage never grants current export admission. Recheck
        # exact approved receipts including revocation, policy and source pins.
        live_items=_collect(None,project,selections,checkpoint,
            resolve_root=lambda u,o,r:chosen[(u,o,r)]["root"])[0]
        require(live_items==snapshot["items"],"Frozen dataset receipt mismatch")
        version_dir=base/f"v{version:08d}"
        source=version_dir/"dataset.zip"
        dest=_destination(destination,base)
        require(dest.suffix.lower()==".zip","Dataset ZIP destination required")
        with tempfile.TemporaryDirectory(prefix=".dataset-export-",dir=dest.parent) as tmp:
            stage=Path(tmp)/"dataset.zip"
            _replay_archive(version_dir,snapshot,stage,checkpoint)
            require(_file_hash(source,checkpoint)==_file_hash(stage,checkpoint),"Frozen dataset ZIP mismatch")
            _verify_zip(stage,digest(canonical(snapshot)),checkpoint)
            for entry in chosen.values():validate_live_anchor(authority,entry)
            checkpoint();before_publish()
            _publish_no_replace(stage,dest)
            ContentStore._sync_directory(dest.parent)
    return str(dest)
