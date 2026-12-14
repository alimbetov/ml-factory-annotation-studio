"""Actual inference smoke; no reference quality or desktop display claim."""
from __future__ import annotations
import argparse
import hashlib
import io
import json
import platform
import statistics
import sys
import time
import zipfile
from pathlib import Path

import numpy as np
from pycocotools import mask as cm
from backend.studio.geometry import OPERATIONS, coco_stats
from backend.studio.service import Studio, ConflictError
from backend.studio.augmentation_dedup import DuplicateAugmentation
from backend.studio.sam_cpu import MODELS, SamCpu, SAM_CODE_COMMIT
from backend.studio.segmentation import Prompts, NoConsistentCandidate, require_consistent_proposal
from scripts.sam_smoke_outcomes import require_reset, require_exploratory_refinement


def raster(obj, image):
    return cm.decode(coco_stats(obj,image.width,image.height)["rle"])


def archive_check(studio, expected):
    with zipfile.ZipFile(io.BytesIO(studio.export_bytes())) as z:
        coco=json.loads(z.read("instances.json"))
        images={i["id"]:i for i in coco["images"]}
        actual={}
        for ann in coco["annotations"]:
            key=Path(images[ann["image_id"]]["file_name"]).stem
            rle=ann["segmentation"]
            assert isinstance(rle,dict) and ann["iscrowd"]==0
            rle["counts"]=rle["counts"].encode("ascii")
            decoded=cm.decode(rle)
            assert int(decoded.sum())==ann["area"]
            assert np.allclose(cm.toBbox(rle),ann["bbox"])
            actual[key]=decoded
        assert actual.keys()==expected.keys()
        for key,mask in expected.items():
            assert np.array_equal(actual[key],mask),key


def qualify_legacy_transforms(studio,identifier,approved_revision,source_mask,expected):
    """Independent raster oracle for the legacy diagnostic transform contract.
    Equal geometry is rejected, not forced through; novel geometry must publish.
    This is not the Desktop SARA path (covered by its separate mandatory tests).
    """
    transforms={"HFLIP":np.fliplr,"VFLIP":np.flipud,
        "ROTATE_90_CW":lambda x:np.rot90(x,-1),"ROTATE_180":lambda x:np.rot90(x,2),
        "ROTATE_270_CW":lambda x:np.rot90(x,1)}
    rejected=[]
    for op in OPERATIONS:
        target=transforms[op](source_mask)
        duplicate=any(np.array_equal(target,old) for old in expected.values())
        before={a["id"] for a in studio.list_assets()}
        try:
            child=studio.augment(identifier,approved_revision,op)
        except DuplicateAugmentation:
            if not duplicate:
                raise
            assert {a["id"] for a in studio.list_assets()}==before
            rejected.append(op)
            continue
        assert not duplicate,"Duplicate transform was published"
        assert {a["id"] for a in studio.list_assets()}==before|{child["id"]}
        studio.approve_mock(child["id"],child["revision"])
        expected[child["id"]]=target
    assert len(expected)-1+len(rejected)==len(OPERATIONS)
    return rejected


def main():
    import resource  # Linux/macOS runtime measurement; helpers stay portable.
    parser=argparse.ArgumentParser()
    parser.add_argument("model",choices=MODELS)
    parser.add_argument("dataset",type=Path)
    parser.add_argument("weights",type=Path)
    parser.add_argument("output",type=Path)
    parser.add_argument("--threads",type=int,default=4)
    args=parser.parse_args()
    args.output.mkdir(parents=True,exist_ok=False)
    manifest=json.loads((args.dataset/"manifest.json").read_text())
    report={"model":args.model,"checkpoint_sha256":MODELS[args.model][2],
            "required_sam_code_commit":SAM_CODE_COMMIT,"device":"cpu","threads":args.threads,
            "platform":platform.platform(),"processor":platform.processor(),"python":sys.version,
            "purpose":"ENGINEERING_SMOKE_NOT_MODEL_ACCURACY","cases":[],"status":"FAILED"}
    try:
        engine=SamCpu(args.model,args.weights,args.threads)
        report.update(torch=engine.torch.__version__,load_ms=engine.load_ms)
        for record in manifest["images"]:
            case={"id":record["id"],"status":"FAILED"}
            report["cases"].append(case)
            try:
                path=args.dataset/"images"/record["file"]
                assert hashlib.sha256(path.read_bytes()).hexdigest()==record["sha256"]
                workspace=args.output/record["id"]
                expected={}
                with Studio(workspace) as studio:
                    asset=studio.import_file(path)
                    identity,png=studio.segmentation_input(asset["id"])
                    assert (identity.width,identity.height)==(record["width"],record["height"])
                    case["embedding_ms"]=engine.set_image(identity,png)
                    positives=record["positive_points_normalized"]
                    negatives=record["negative_points_normalized"]
                    case["prompt_status"]="UNREVIEWED_CANDIDATE" if positives else "EXPLORATORY_NOT_NEGATIVE"
                    positives=positives or [[.5,.5]]
                    def pt(p,label):
                        return (p[0]*(identity.width-1),p[1]*(identity.height-1),label)
                    first=Prompts(tuple(pt(p,1) for p in positives))
                    start=time.perf_counter()
                    proposal=engine.predict(identity,"class-1",first)
                    case["first_prompt_ms"]=(time.perf_counter()-start)*1000
                    assert studio.get_asset(asset["id"])["revision"]==0
                    points=first.points+tuple(pt(p,0) for p in (negatives or [[.05,.05]]))
                    start=time.perf_counter()
                    requested=Prompts(points)
                    case["points"]=points
                    try:
                        refined=engine.predict(identity,"class-1",requested,refine=proposal.proposal_id)
                    except NoConsistentCandidate as exc:
                        # Exploratory fixtures have no authored target. Preserve
                        # the actual refusal and independently verify safety.
                        require_exploratory_refinement(record)
                        case.update(refinementStatus="SAFE_REJECTION",refinementError=str(exc),
                                    refinement_ms=(time.perf_counter()-start)*1000)
                        require_reset(engine)
                        assert studio.get_asset(asset["id"])["revision"]==0
                        assert studio.ai_provenance(asset["id"],0)==[]
                        try:
                            engine.predict(identity,"class-1",requested,refine=proposal.proposal_id)
                        except ValueError as stale:
                            assert str(stale)=="Stale refinement"
                        else:
                            raise AssertionError("Rejected refinement retained usable state")
                        # New explicit cold request using the original first
                        # prompt; never reuse the rejected/stale proposal.
                        refined=engine.predict(identity,"class-1",first)
                        assert refined.proposal_id!=proposal.proposal_id
                        accepted_prompts=first
                        case["recovery"]="FRESH_ORIGINAL_POINT"
                    else:
                        case.update(refinementStatus="PASS",refinement_ms=(time.perf_counter()-start)*1000)
                        accepted_prompts=requested
                    require_consistent_proposal(refined,accepted_prompts)
                    case["predicted_score"]=refined.score
                    case["acceptedPoints"]=accepted_prompts.points
                    result=studio.accept_proposal(refined,prompts=accepted_prompts)
                    assert result["status"]=="DRAFT"
                    try:
                        studio.accept_proposal(refined)
                    except ConflictError:
                        pass
                    else:
                        raise AssertionError("Stale proposal accepted")
                    obj=result["objects"][0]
                    mask=raster(obj,identity)
                    expected[asset["id"]]=mask
                    # Independent raster edit, then saved through the same public API.
                    # Do not force model output topology to approximate polygons.
                    from backend.studio.geometry import mask_from_array
                    edited=mask.copy()
                    edited[0,0]=1
                    obj["maskRle"]=mask_from_array(edited,identity.width,identity.height)
                    result=studio.save(asset["id"],result["revision"],[obj])
                    approved=studio.approve_mock(asset["id"],result["revision"])
                    expected[asset["id"]]=edited
                    rejected=qualify_legacy_transforms(studio,asset["id"],approved["revision"],edited,expected)
                    archive_check(studio,expected)
                with Studio(workspace) as reopened:
                    archive_check(reopened,expected)
                case.update(status="PASS",transforms=len(expected)-1,duplicate_rejections=rejected,saved_instances=len(expected))
            except Exception as exc:
                case.update(error_type=type(exc).__name__,error=str(exc))
                print(record["id"],"FAIL",str(exc),flush=True)
            else:
                print(record["id"],"PASS",flush=True)
        report["positiveRefinementCount"]=sum(c.get("refinementStatus")=="PASS" for c in report["cases"])
        report["safeRefinementRejections"]=sum(c.get("refinementStatus")=="SAFE_REJECTION" for c in report["cases"])
        report["positiveRefinementQualification"]="PASS" if report["positiveRefinementCount"]==10 else "INCOMPLETE"
        if len(report["cases"])==10 and all(c["status"]=="PASS" for c in report["cases"]):
            report["status"]="PASS"
        for key in ("embedding_ms","first_prompt_ms","refinement_ms"):
            samples=[c[key] for c in report["cases"] if key in c]
            if samples:
                report[key]={"n":len(samples),"p50":statistics.median(samples),
                    "p95":float(np.percentile(samples,95))}
    except Exception as exc:
        report.update(error_type=type(exc).__name__,error=str(exc))
        raise
    finally:
        rss=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        report["process_peak_rss_bytes"]=rss if sys.platform=="darwin" else rss*1024
        (args.output/"report.json").write_text(json.dumps(report,indent=2,allow_nan=False)+"\n")
    if report["status"]!="PASS":
        raise SystemExit(1)


if __name__=="__main__":
    main()
