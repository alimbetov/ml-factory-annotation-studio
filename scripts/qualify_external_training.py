"""Real external TorchVision consumer and one CPU optimizer step on MOCK export.
Not model quality, independent real-photo reference, or server training admission.
"""
import argparse
import hashlib
import io
import json
import subprocess
import zipfile
from pathlib import Path

import numpy as np
from PIL import Image,ImageDraw
from pycocotools.coco import COCO
import torch
import torchvision
from torchvision.models.detection import maskrcnn_resnet50_fpn
from backend.studio.service import Studio


def sha(data): return hashlib.sha256(data).hexdigest()


class ExportDataset(torch.utils.data.Dataset):
    def __init__(self,raw,*,reviewed_fixture=False):
        self.z=zipfile.ZipFile(io.BytesIO(raw))
        names=self.z.namelist()
        if len(names)!=len(set(names)): raise ValueError("Duplicate archive paths")
        self.manifest=json.loads(self.z.read("manifest.json"))
        for line in self.z.read("checksums.sha256").decode().splitlines():
            checksum,path=line.split("  ",1)
            if sha(self.z.read(path))!=checksum: raise ValueError("Checksum mismatch")
        self.api=COCO()
        self.api.dataset=json.loads(self.z.read("instances.json"))
        self.api.createIndex()
        self.labels={v:i+1 for i,v in enumerate(sorted(self.api.getCatIds()))}
        self.files={r["path"]:r for r in self.manifest["files"]}
        all_ids=sorted(self.api.getImgIds())
        self.ids=[i for i in all_ids if self.files[self.api.imgs[i]["file_name"]]["split"]=="TRAIN"]
        self.excludedIds=[i for i in all_ids if i not in self.ids]
        if not reviewed_fixture and self.excludedIds:
            raise ValueError("Unexpected non-TRAIN images in legacy smoke")
        if not self.ids:
            raise ValueError("No TRAIN images")

    def __len__(self): return len(self.ids)

    def __getitem__(self,index):
        key=self.ids[index]
        row=self.api.loadImgs([key])[0]
        raw=self.z.read(row["file_name"])
        entry=self.files[row["file_name"]]
        assert sha(raw)==entry["sha256"] and entry["split"]=="TRAIN"
        with Image.open(io.BytesIO(raw)) as image:
            assert image.size==(row["width"],row["height"])
            rgb=np.array(image.convert("RGB"))
        anns=self.api.loadAnns(self.api.getAnnIds(imgIds=[key]))
        masks=[];boxes=[];labels=[];areas=[]
        for ann in anns:
            assert ann["iscrowd"]==0
            mask=self.api.annToMask(ann)
            yy,xx=np.where(mask)
            assert len(xx)>0 and int(mask.sum())==ann["area"]
            box=[int(xx.min()),int(yy.min()),int(xx.max())+1,int(yy.max())+1]
            x,y,w,h=ann["bbox"]
            assert box==[x,y,x+w,y+h]
            masks.append(mask);boxes.append(box);labels.append(self.labels[ann["category_id"]]);areas.append(ann["area"])
        assert masks
        return torch.from_numpy(rgb).permute(2,0,1).float()/255, {
            "boxes":torch.tensor(boxes,dtype=torch.float32),
            "labels":torch.tensor(labels,dtype=torch.int64),
            "masks":torch.from_numpy(np.stack(masks)).to(torch.uint8),
            "area":torch.tensor(areas,dtype=torch.float32),
            "iscrowd":torch.zeros(len(anns),dtype=torch.int64),
            "image_id":torch.tensor(key,dtype=torch.int64)}


def build_reviewed_fixture(root):
    """Real application output, synthetic geometry; not domain evidence."""
    from backend.studio.mock_catalog import MockCatalog, MockSession, workspace_for
    from backend.studio.mock_intake import MockIntake
    from backend.studio.mock_outbox import MockOutbox
    from backend.studio.mock_review import MockReview
    from backend.studio.mock_dataset import MockDatasetRegistry
    from backend.studio.mock_dataset_export import build
    from backend.studio.project_taxonomy import TaxonomyCache, fixture_snapshot
    from backend.studio.source_local import register
    from backend.studio.source_groups import group_for
    authority=MockCatalog(root/"authority")
    session=MockSession("annotator-a","plants")
    reviewer="reviewer-plants"
    registry=MockDatasetRegistry(authority)
    refs=[]; splits={}
    with Studio(workspace_for(authority.root,session)) as studio:
        MockIntake(studio,session,authority)
        cache=TaxonomyCache(studio,session,authority)
        descriptor,tax=fixture_snapshot(session)
        cache.store(descriptor,tax)
        for i,split in enumerate(("TRAIN","TRAIN","VAL","TEST")):
            source_path=root/f"reviewed-{i}.png"
            image=Image.new("RGB",(96,96),(30+i*20,60,90))
            draw=ImageDraw.Draw(image)
            draw.rectangle((16,16,63,63),fill=(180,100+i*30,40))
            draw.line((0,i*16,95,95-i*8),fill=(220,180,50),width=3)
            image.save(source_path)
            asset=studio.import_file(source_path); key=asset["id"]
            studio.bind_project_taxonomy(cache,descriptor,key,["PL-LEAF"])
            draft=studio.save(key,0,[{"id":"spot","categoryId":"PL-DAMAGE",
                              "points":[[16,16],[64,16],[64,64],[16,64]]}])
            approved=studio.approve_mock(key,draft["revision"])
            source=register(studio,session,authority,key,confirmed=True)
            authority.change_lease(session,source.task_id,0,"claim")
            outbox=MockOutbox(studio,session,authority)
            job=outbox.stage(key,approved["revision"])
            receipt=outbox.send(job["id"])
            MockReview(authority).decide(reviewer,session.user_id,job["id"],receipt["receiptId"],"APPROVED","")
            refs.append((session.user_id,job["id"]))
            splits[group_for(authority,session,source)]=split
    registry.create(reviewer,"training-smoke",0,refs,splits)
    return build(registry,reviewer,"training-smoke",1)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("output",type=Path)
    p.add_argument("--reviewed-fixture",action="store_true")
    a=p.parse_args();a.output.mkdir(parents=True,exist_ok=False)
    report={"sha":subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),
            "scope":"SYNTHETIC_MOCK_EXPORT_ACTUAL_CPU_OPTIMIZER_NOT_ACCURACY",
            "torch":torch.__version__,"torchvision":torchvision.__version__,"status":"FAIL",
            "fixture":"REVIEWED_MOCK_SPLIT" if a.reviewed_fixture else "LEGACY_MOCK"}
    try:
        torch.manual_seed(42);torch.set_num_threads(2)
        if a.reviewed_fixture:
            export=build_reviewed_fixture(a.output)
        else:
            with Studio(a.output/"workspace") as studio:
                for i in range(2):
                    source=a.output/f"source-{i}.png"
                    image=Image.new("RGB",(96,96),(30+i*20,60,90))
                    ImageDraw.Draw(image).rectangle((16,16,63,63),fill=(180,100+i*30,40))
                    image.save(source)
                    asset=studio.import_file(source)
                    raw=json.dumps({"images":[{"id":1,"file_name":"canonical.png","width":96,"height":96}],
                        "categories":[{"id":7,"name":"object"}],
                        "annotations":[{"id":9,"image_id":1,"category_id":7,"iscrowd":0,
                            "segmentation":[[16,16,64,16,64,64,16,64]],"bbox":[16,16,48,48],"area":2304}]}).encode()
                    args=(asset["id"],0,raw,studio.get_image(asset["id"]),1,{7:"class-1"})
                    preview=studio.preview_coco_import(*args)
                    saved=studio.commit_coco_import(*args,preview["previewSha256"],confirmed=True)
                    studio.approve_mock(asset["id"],saved["revision"])
                export=studio.export_bytes()
        # Service returns the actual ZIP; no annotation file is rewritten.
        (a.output/"export.zip").write_bytes(export)
        report["exportSha256"]=sha(export)
        if a.reviewed_fixture:
            from scripts.audit_dataset_leakage import audit_archive
            audit=audit_archive(a.output/"export.zip")
            report["leakageAudit"]=audit
            assert not audit["exactLeakage"] and audit["counts"]=={"TRAIN":2,"VAL":1,"TEST":1}
            # This is a deliberately synthetic optimizer smoke, not release or
            # training admission. Perceptual candidates remain unresolved.
            assert audit["status"] in ("PASS","REVIEW_REQUIRED") and audit["trainingAuthorized"] is False
        dataset=ExportDataset(export,reviewed_fixture=a.reviewed_fixture)
        assert len(dataset)==2 and len(dataset.excludedIds)==(2 if a.reviewed_fixture else 0)
        report["trainImageIds"]=dataset.ids
        report["excludedImageIds"]=dataset.excludedIds
        batch=[dataset[i] for i in range(len(dataset))]
        images,targets=map(list,zip(*batch))
        model=maskrcnn_resnet50_fpn(weights=None,weights_backbone=None,
            num_classes=len(dataset.labels)+1,min_size=96,max_size=96,
            rpn_pre_nms_top_n_train=128,rpn_post_nms_top_n_train=64,
            box_batch_size_per_image=32)
        model.train()
        optimizer=torch.optim.SGD(model.parameters(),lr=.001)
        param=model.roi_heads.box_predictor.cls_score.weight
        before=param.detach().clone()
        optimizer.zero_grad(set_to_none=True)
        losses=model(images,targets)
        required={"loss_classifier","loss_box_reg","loss_mask","loss_objectness","loss_rpn_box_reg"}
        assert required==set(losses) and all(torch.isfinite(v).item() for v in losses.values())
        total=sum(losses.values());total.backward()
        assert param.grad is not None and torch.isfinite(param.grad).all().item()
        optimizer.step()
        assert torch.isfinite(param).all().item() and not torch.equal(before,param.detach())
        report.update(status="PASS",images=len(dataset),instances=sum(len(t["labels"]) for t in targets),
                      losses={k:float(v.detach()) for k,v in losses.items()},optimizerSteps=1,parameterChanged=True)
    except Exception as exc:
        report["error"]=str(exc)
        raise
    finally:
        (a.output/"report.json").write_text(json.dumps(report,indent=2,allow_nan=False)+"\n",encoding="utf-8")
        print(json.dumps(report,allow_nan=False),flush=True)


if __name__=="__main__": main()
