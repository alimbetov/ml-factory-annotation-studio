"""Pinned public image through the actual Desktop/MOCK dataset path.

Mechanical pilot only: demonstration polygon is NOT domain ground truth.
The archive is temporary and is not published as training data.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import tempfile

from backend.studio.mock_catalog import MockCatalog,MockSession,workspace_for
from backend.studio.mock_intake import MockIntake
from backend.studio.mock_outbox import MockOutbox
from backend.studio.mock_review import MockReview
from backend.studio.mock_dataset import MockDatasetRegistry
from backend.studio.mock_dataset_export import build
from backend.studio.project_taxonomy import TaxonomyCache,fixture_snapshot
from backend.studio.service import DesktopStudio
from backend.studio.preparation import Recipe
from backend.studio.source_local import register
from scripts.audit_dataset_leakage import audit_archive
from scripts.qualify_sara_real_photo import PHOTO_SHA

def qualify(photo):
    raw=photo.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=PHOTO_SHA:
        raise ValueError("Pinned pilot source mismatch")
    with tempfile.TemporaryDirectory(prefix="sara-mechanical-pilot-") as folder:
        root_path=Path(folder)
        authority=MockCatalog(root_path/"authority")
        session=MockSession("annotator-a","plants")
        reviewer="reviewer-plants"
        refs=[]
        with DesktopStudio(workspace_for(authority.root,session)) as studio:
            MockIntake(studio,session,authority)
            source=studio.import_file(photo)
            cache=TaxonomyCache(studio,session,authority)
            descriptor,tax=fixture_snapshot(session)
            cache.store(descriptor,tax)
            studio.bind_project_taxonomy(cache,descriptor,source["id"],["PL-LEAF"])
            base=studio.prepare_image(source["id"],0,Recipe(crop=(224,224,512,512)))
            studio.set_material_categories(cache,base["id"],0,["PL-LEAF"])
            draft=studio.save(base["id"],0,[{"id":"demonstration-polygon","categoryId":"PL-DAMAGE",
                               "points":[[150,180],[220,180],[220,250],[150,250]]}])
            base=studio.approve_mock(base["id"],draft["revision"])
            remote=register(studio,session,authority,base["id"],confirmed=True)
            authority.change_lease(session,remote.task_id,0,"claim")
            outbox=MockOutbox(studio,session,authority)
            review=MockReview(authority)
            def submit(asset):
                job=outbox.stage(asset["id"],asset["revision"])
                receipt=outbox.send(job["id"])
                if receipt["status"]!="MOCK_ACCEPTED" or outbox.send(job["id"])!=receipt:
                    raise ValueError("Pilot receipt mismatch")
                review.decide(reviewer,session.user_id,job["id"],receipt["receiptId"],"APPROVED","")
                refs.append((session.user_id,job["id"]))
                return outbox.preview(job["id"])["documents"]["metadata.json"]
            parent_meta=submit(base)
            for angle in (10,20,90):
                child=studio.augment_parameterized(base["id"],base["revision"],"ROTATE_AFFINE",{"degrees":angle,"photometric":[]})
                child=studio.set_material_categories(cache,child["id"],child["revision"],["PL-LEAF"])
                child=studio.approve_mock(child["id"],child["revision"],coverage_confirmed=True)
                meta=submit(child)
                if meta["groupId"]!=parent_meta["groupId"] or meta["sara"]["baseImageId"]!=base["id"]:
                    raise ValueError("Pilot lineage mismatch")
        registry=MockDatasetRegistry(authority)
        result=registry.create(reviewer,"real-photo-mechanical-pilot",0,refs,{parent_meta["groupId"]:"TRAIN"})
        if result["manifest"]["trainingEligible"] is not False:
            raise ValueError("Unexpected training admission")
        archive=root_path/"pilot.zip"
        archive.write_bytes(build(registry,reviewer,"real-photo-mechanical-pilot",1))
        audit=audit_archive(archive)
        if audit["status"]!="PASS" or audit["independentCoco"]!={"images":4,"instances":4,"status":"PASS"} or audit["trainingAuthorized"] is not False:
            raise ValueError("Independent pilot audit failed")
        return {"status":"PASS","scope":"PUBLIC_REAL_IMAGE_MECHANICAL_MOCK_PILOT",
                "commit":os.getenv("GITHUB_SHA","LOCAL"),"sourcePhotoSha256":PHOTO_SHA,
                "sourceDoi":"10.5281/zenodo.19931904","license":"CC-BY-4.0",
                "sourceFamilies":1,"baseImages":1,"derivedImages":3,"angles":[10,20,90],
                "mockReceipts":len(refs),"audit":audit,
                "annotationScope":"DEMONSTRATION_POLYGON_NOT_DOMAIN_GROUND_TRUTH",
                "domainQualification":False,"liveServerQualified":False,"trainingAuthorized":False}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("photo",type=Path)
    parser.add_argument("report",type=Path)
    args=parser.parse_args()
    report=qualify(args.photo)
    with args.report.open("x",encoding="utf-8") as stream:
        json.dump(report,stream,indent=2,allow_nan=False)
        stream.write("\n")
    print("REAL_PHOTO_MECHANICAL_MOCK_PILOT: 1 source, 4 images, independent audit PASS; no training admission")

if __name__=="__main__":
    main()
