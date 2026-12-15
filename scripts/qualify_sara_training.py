"""Actual CPU Mask R-CNN paired optimizer smoke, on synthetic reviewed MOCK export.
No scientific ablation, real observations, model accuracy or training admission.
"""
import argparse
import hashlib
import json
import subprocess
import zipfile
from pathlib import Path
import torch
from torchvision.models.detection import maskrcnn_resnet50_fpn
from scripts.qualify_external_training import ExportDataset,build_reviewed_fixture
from scripts.audit_dataset_leakage import audit_archive
from scripts.ai_mask_metrics import evaluate

def tensor_sha(t):
    return hashlib.sha256(t.detach().cpu().contiguous().numpy().tobytes()).hexdigest()

def run_arm(dataset,base,validation,*,augmented,seed):
    torch.manual_seed(seed)
    model=maskrcnn_resnet50_fpn(weights=None,weights_backbone=None,num_classes=len(dataset.labels)+1,
        min_size=96,max_size=96,rpn_pre_nms_top_n_train=128,rpn_post_nms_top_n_train=64,box_batch_size_per_image=32)
    param=model.roi_heads.box_predictor.cls_score.weight
    initial=tensor_sha(param)
    initial_full=hashlib.sha256()
    for name,tensor in model.state_dict().items():
        initial_full.update(name.encode());initial_full.update(tensor.detach().cpu().contiguous().numpy().tobytes())
    optimizer=torch.optim.SGD(model.parameters(),lr=.001)
    positive=[i for i in base.ids if base.api.getAnnIds(imgIds=[i])]
    negative=[i for i in base.ids if not base.api.getAnnIds(imgIds=[i])]
    derived=sorted(set(dataset.ids)-set(base.ids))
    assert len(positive)==len(negative)==1 and len(derived)==2
    schedule=[[positive[0],negative[0]],[derived[0] if augmented else positive[0],negative[0]]]
    rows=[]
    model.train()
    for ids in schedule:
        batch=[dataset[dataset.ids.index(i)] for i in ids]
        images,targets=map(list,zip(*batch))
        # Inspect the actual framework transform, not merely a standalone resize oracle.
        transformed,checked=model.transform(images,targets)
        assert transformed.image_sizes==[(96,96)]*len(images)
        for old,new in zip(targets,checked,strict=True):
            assert torch.equal(old["masks"],new["masks"]) and torch.equal(old["boxes"],new["boxes"])
        before=tensor_sha(param)
        optimizer.zero_grad(set_to_none=True)
        losses=model(images,targets)
        assert set(losses)=={"loss_classifier","loss_box_reg","loss_mask","loss_objectness","loss_rpn_box_reg"}
        assert all(torch.isfinite(v).item() for v in losses.values())
        sum(losses.values()).backward()
        assert param.grad is not None and torch.isfinite(param.grad).all().item()
        optimizer.step()
        assert torch.isfinite(param).all().item() and tensor_sha(param)!=before
        rows.append({"imageIds":ids,"losses":{k:float(v.detach()) for k,v in losses.items()},"weightsChanged":True})
    model.eval()
    predictions=[]
    with torch.no_grad():
        for index in range(len(validation)):
            image,target=validation[index]
            result=model([image])[0]
            assert all(torch.isfinite(result[k]).all() for k in ("boxes","scores","masks"))
            gt=target["masks"].any(dim=0).numpy()
            selected=(result["scores"]>=.5)&(result["labels"]==int(target["labels"][0]))
            masks=result["masks"][selected,0]>=.5
            pred=masks.any(dim=0).numpy()
            predictions.append({"imageId":validation.ids[index],**evaluate(gt,pred),"detections":int(selected.sum())})
    return {"initialHeadSha256":initial,"initialModelSha256":initial_full.hexdigest(),"steps":rows,
            "validation":predictions,"optimizerSteps":len(rows),"scope":"SYNTHETIC_MECHANICAL_ONLY"}

def qualify(output):
    output.mkdir(parents=True,exist_ok=False)
    report={"status":"FAIL","sha":subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),
            "scope":"SYNTHETIC_SARA_PAIRED_ACTUAL_OPTIMIZER_NOT_SCIENTIFIC_ABLATION",
            "trainingAuthorized":False,"domainQualified":False}
    try:
        torch.set_num_threads(2)
        raw=build_reviewed_fixture(output,sara=True)
        archive=output/"export.zip";archive.write_bytes(raw)
        report["archiveSha256"]=hashlib.sha256(raw).hexdigest()
        with zipfile.ZipFile(archive) as z:
            snapshot_raw=z.read("dataset-version.json");snapshot=json.loads(snapshot_raw)
        by_sha=sorted({i["sourceSha256"] for i in snapshot["items"]})
        observations={"schemaVersion":"OBSERVATION_GROUPS_1","archiveSha256":report["archiveSha256"],
            "datasetManifestSha256":hashlib.sha256(snapshot_raw).hexdigest(),"reviewer":"synthetic-fixture-reviewer",
            "items":[{"sourceSha256":s,"collectionId":"synthetic","siteId":"fixture",
                      "subjectId":f"subject-{n}","sessionId":f"session-{n}","observationId":f"obs-{n}",
                      "evidenceRef":f"synthetic-fixture-{n}"} for n,s in enumerate(by_sha)]}
        (output/"observations.json").write_text(json.dumps(observations,indent=2))
        audit=audit_archive(archive,observation_manifest=observations,require_observations=True)
        report["audit"]=audit
        assert audit["status"] in ("PASS","REVIEW_REQUIRED") and not audit["exactLeakage"]
        assert audit["observationAudit"]["status"]=="DECLARED_GROUPS_CONSISTENT"
        assert audit["counts"]=={"TRAIN":4,"VAL":1,"TEST":1}
        assert audit["independentCoco"]=={"images":6,"instances":5,"status":"PASS"}
        all_train=ExportDataset(raw,reviewed_fixture=True)
        base=ExportDataset(raw,reviewed_fixture=True,base_only=True)
        val=ExportDataset(raw,reviewed_fixture=True,split="VAL")
        test=ExportDataset(raw,reviewed_fixture=True,split="TEST")
        assert all_train.class_mapping_raw == base.class_mapping_raw == val.class_mapping_raw == test.class_mapping_raw
        (output/"class_mapping.json").write_bytes(all_train.class_mapping_raw)
        report["classMappingSha256"]=hashlib.sha256(all_train.class_mapping_raw).hexdigest()
        assert len(all_train)==4 and len(base)==2 and len(val)==len(test)==1
        assert not(set(all_train.ids)&(set(val.ids)|set(test.ids)))
        report.update(trainIds=all_train.ids,baseIds=base.ids,validationIds=val.ids,testUntouchedIds=test.ids,
                      unusedDerivedIds=sorted(set(all_train.ids)-set(base.ids))[1:])
        report["baseline"]=run_arm(all_train,base,val,augmented=False,seed=42)
        report["sara"]=run_arm(all_train,base,val,augmented=True,seed=42)
        assert report["baseline"]["initialModelSha256"]==report["sara"]["initialModelSha256"]
        assert report["baseline"]["optimizerSteps"]==report["sara"]["optimizerSteps"]==2
        report["status"]="PASS"
    except Exception as exc:
        report["error"]=str(exc);raise
    finally:
        (output/"report.json").write_text(json.dumps(report,indent=2,allow_nan=False)+"\n",encoding="utf-8")
    return report

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("output",type=Path)
    qualify(p.parse_args().output)
