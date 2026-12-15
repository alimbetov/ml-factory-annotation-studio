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
from backend.studio.project_taxonomy import Descriptor
from backend.studio.training_class_mapping import build_mapping, verify_mapping, decode_label


def sha(data): return hashlib.sha256(data).hexdigest()


def validate_disposition(disposition,annotation_count,negative_allowed):
    if disposition=="ANNOTATED" and annotation_count>0:return
    if disposition=="NEGATIVE" and annotation_count==0 and negative_allowed is True:return
    raise ValueError("Explicit reviewed disposition does not match COCO annotations")


class ExportDataset(torch.utils.data.Dataset):
    def __init__(self,raw,*,reviewed_fixture=False,split='TRAIN',base_only=False):
        if split not in ('TRAIN','VAL','TEST') or (split!='TRAIN' and not reviewed_fixture):
            raise ValueError('Invalid consumer split')
        self.reviewed_fixture=reviewed_fixture
        self.split=split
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
        self.class_mapping_raw = None
        if reviewed_fixture:
            tax_raw = self.z.read("taxonomy.json")
            ds_raw = self.z.read("dataset-version.json")
            tax = json.loads(tax_raw)
            files = {r["path"]:r for r in self.manifest["files"]}
            d = Descriptor(self.manifest["projectId"],tax["taxonomyId"],self.manifest["taxonomyVersion"],
                           files["taxonomy.json"]["sha256"],files["taxonomy.json"]["sizeBytes"])
            ds_sha = files["dataset-version.json"]["sha256"]
            self.class_mapping_raw = build_mapping(d,tax_raw,ds_raw,ds_sha,self.api.dataset,"TORCHVISION_MASK_RCNN")
            mapping = verify_mapping(self.class_mapping_raw,sha(self.class_mapping_raw),d,tax_raw,ds_raw,ds_sha,
                                     self.api.dataset,"TORCHVISION_MASK_RCNN")
            self.labels = {c["coco_category_id"]:c["training_class_index"] for c in mapping["classes"]}
            for coco_id,index in self.labels.items():
                assert decode_label(mapping,index)["coco_category_id"] == coco_id
        else:
            self.labels={v:i+1 for i,v in enumerate(sorted(self.api.getCatIds()))}
        self.files={r["path"]:r for r in self.manifest["files"]}
        self.taxonomy=json.loads(self.z.read("taxonomy.json")) if reviewed_fixture else None
        all_ids=sorted(self.api.getImgIds())
        self.ids=[i for i in all_ids if self.files[self.api.imgs[i]["file_name"]]["split"]==split
                  and (not base_only or self.files[self.api.imgs[i]["file_name"]]["kind"]!="AUGMENTED_IMAGE")]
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
        assert sha(raw)==entry["sha256"] and entry["split"]==self.split
        with Image.open(io.BytesIO(raw)) as image:
            assert image.size==(row["width"],row["height"])
            if self.reviewed_fixture and image.mode!="RGB":raise ValueError("Explicit RGB input policy required")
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
        if self.reviewed_fixture:
            provenance_path=entry["provenancePath"]
            payload=self.z.read(provenance_path)
            if sha(payload)!=self.files[provenance_path]["sha256"]:
                raise ValueError("Provenance checksum mismatch")
            p=json.loads(payload);ann=p["annotation"];item=p["datasetItem"]
            if (ann["image"]["sha256"]!=entry["sha256"] or item["imageId"]!=entry["imageId"]
                    or ann["image"]["imageId"]!=entry["imageId"] or item["split"]!=self.split
                    or ann["revision"]!=entry["annotationRevision"] or len(ann["instances"])!=len(anns)):
                raise ValueError("Provenance identity mismatch")
            validate_disposition(ann["imageDisposition"],len(anns),self.taxonomy["materialRules"].get("negativeAllowed"))
        elif not masks:
            raise ValueError("Legacy empty annotation is not an explicit negative")
        return torch.from_numpy(rgb).permute(2,0,1).float()/255, {
            "boxes":torch.tensor(boxes,dtype=torch.float32).reshape(-1,4),
            "labels":torch.tensor(labels,dtype=torch.int64),
            "masks":torch.from_numpy(np.stack(masks) if masks else np.zeros((0,row["height"],row["width"]),dtype=np.uint8)).to(torch.uint8),
            "area":torch.tensor(areas,dtype=torch.float32),
            "iscrowd":torch.zeros(len(anns),dtype=torch.int64),
            "image_id":torch.tensor(key,dtype=torch.int64)}


def build_reviewed_fixture(root,*,sara=False,size=96):
    """Real application output, synthetic geometry; not domain evidence."""
    from backend.studio.mock_catalog import MockCatalog, MockSession, workspace_for
    from backend.studio.mock_intake import MockIntake
    from backend.studio.mock_outbox import MockOutbox
    from backend.studio.mock_review import MockReview
    from backend.studio.mock_dataset import MockDatasetRegistry
    from backend.studio.mock_dataset_export import build
    from backend.studio.project_taxonomy import TaxonomyCache, TaxonomyAuthority, snapshot_bytes
    from backend.studio.source_local import register
    from backend.studio.source_groups import group_for
    if type(size) is not int or size not in (96,256,384,512,640,768,1024,2048):
        raise ValueError("Unsupported fixture dimension")
    # Preserve the historical 96px fixture exactly. Larger profiles use an
    # asymmetric rectangle so orthogonal rotations have distinct geometry.
    x1,y1,x2,y2=(16,16,64,64) if size==96 else (size//8,size//4,size//2,3*size//8)
    margin=size//4
    authority=MockCatalog(root/"authority")
    session=MockSession("annotator-a","plants")
    reviewer="reviewer-plants"
    registry=MockDatasetRegistry(authority)
    refs=[]; splits={}
    from backend.studio.service import DesktopStudio
    from backend.studio.preparation import Recipe
    with (DesktopStudio if sara else Studio)(workspace_for(authority.root,session)) as studio:
        MockIntake(studio,session,authority)
        cache=TaxonomyCache(studio,session,authority)
        taxonomy=TaxonomyAuthority(authority)
        admin="taxonomy-admin-plants"
        row,(_,raw)=taxonomy.admin_current(admin)
        candidate=json.loads(raw)
        candidate["taxonomyVersion"]="2.0.0"
        candidate["materialRules"]={"minCategories":1,"maxCategories":1,"negativeAllowed":True}
        taxonomy.activate(admin,row["generation"],snapshot_bytes(candidate))
        descriptor,tax=taxonomy.current(session)
        cache.store(descriptor,tax)
        for i,split in enumerate(("TRAIN","TRAIN","VAL","TEST")):
            source_path=root/f"reviewed-{i}.png"
            image=Image.new("RGB",(size,size),(30+i*20,60,90))
            draw=ImageDraw.Draw(image)
            if i!=1:draw.rectangle((x1,y1,x2-1,y2-1),fill=(180,100+i*30,40))
            draw.line((0,i*size//6,size-1,size-1-i*size//12),fill=(220,180,50),width=3)
            if sara:
                original=Image.new("RGB",(size+2*margin,size+2*margin),(20+i*15,95,120));original.paste(image,(margin,margin));original.save(source_path)
            else:image.save(source_path)
            asset=studio.import_file(source_path); key=asset["id"]
            studio.bind_project_taxonomy(cache,descriptor,key,["PL-LEAF"])
            if sara:
                asset=studio.prepare_image(key,0,Recipe(crop=(margin,margin,size,size)));key=asset["id"]
                studio.set_material_categories(cache,key,0,["PL-LEAF"])
            draft=studio.mark_negative(key,0) if i==1 else studio.save(key,0,[{"id":"spot","categoryId":"PL-DAMAGE",
                              "points":[[x1,y1],[x2,y1],[x2,y2],[x1,y2]]}])
            approved=studio.approve_mock(key,draft["revision"])
            source=register(studio,session,authority,key,confirmed=True)
            authority.change_lease(session,source.task_id,0,"claim")
            outbox=MockOutbox(studio,session,authority)
            job=outbox.stage(key,approved["revision"])
            receipt=outbox.send(job["id"])
            MockReview(authority).decide(reviewer,session.user_id,job["id"],receipt["receiptId"],"APPROVED","")
            refs.append((session.user_id,job["id"]))
            splits[group_for(authority,session,source)]=split
            if sara and i==0:
                for angle in (90,180):
                    child=studio.augment_parameterized(key,approved["revision"],"ROTATE_AFFINE",{"degrees":angle,"photometric":[]})
                    child=studio.set_material_categories(cache,child["id"],child["revision"],["PL-LEAF"])
                    child=studio.approve_mock(child["id"],child["revision"],coverage_confirmed=True)
                    job=outbox.stage(child["id"],child["revision"]);receipt=outbox.send(job["id"])
                    MockReview(authority).decide(reviewer,session.user_id,job["id"],receipt["receiptId"],"APPROVED","")
                    refs.append((session.user_id,job["id"]))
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
        if dataset.class_mapping_raw is not None:
            (a.output/"class_mapping.json").write_bytes(dataset.class_mapping_raw)
            report["classMappingSha256"]=sha(dataset.class_mapping_raw)
        report["trainImageIds"]=dataset.ids
        report["excludedImageIds"]=dataset.excludedIds
        batch=[dataset[i] for i in range(len(dataset))]
        images,targets=map(list,zip(*batch))
        if a.reviewed_fixture:
            negative=[t for t in targets if len(t["labels"])==0]
            assert len(negative)==1 and sum(len(t["labels"]) for t in targets)==1
            n=negative[0]
            assert n["boxes"].shape==(0,4) and n["masks"].shape==(0,96,96)
            assert n["area"].shape==n["iscrowd"].shape==(0,)
            for disposition,count,allowed in (("UNLABELED",0,True),("NEGATIVE",1,True),("NEGATIVE",0,False),("ANNOTATED",0,True)):
                try:validate_disposition(disposition,count,allowed)
                except ValueError:pass
                else:raise AssertionError("Invalid disposition accepted")
            report["negativeTrainingImages"]=len(negative)
            report["positiveTrainingImages"]=len(targets)-len(negative)
            report["negativeTargetShapes"]={k:list(n[k].shape) for k in ("boxes","labels","masks","area","iscrowd")}
            report["invalidDispositionControls"]=4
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
