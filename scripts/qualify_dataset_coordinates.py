"""Seven-profile reviewed export, independent mask oracle and native-size CPU smoke.
Synthetic mechanical evidence only. YOLO projection is consumer qualification,
not an application exporter or a lossless converter for arbitrary RLE.
"""
import argparse
import hashlib
import io
import json
import math
import subprocess
import zipfile
from pathlib import Path
import numpy as np
from PIL import Image
from pycocotools import mask as cm
import torch
from torchvision.models.detection import maskrcnn_resnet50_fpn
from scripts.qualify_external_training import ExportDataset,build_reviewed_fixture
from scripts.audit_dataset_leakage import audit_archive,check_polygon_coordinates

SIZES=(256,384,512,640,768,1024,2048)


def polygon_yolo_line(segmentation,category_index,w,h):
    if not isinstance(segmentation,list) or len(segmentation)!=1:
        raise ValueError("YOLO qualification requires one polygon; RLE/multipart not converted")
    check_polygon_coordinates(segmentation,w,h)
    if type(category_index) is not int or category_index<0:
        raise ValueError("Invalid YOLO class index")
    return str(category_index)+" "+" ".join(format(v/(w if i%2==0 else h),".17g")
                                             for i,v in enumerate(segmentation[0]))


def check_yolo(segmentation,category_index,w,h,expected):
    line=polygon_yolo_line(segmentation,category_index,w,h)
    fields=line.split()
    assert int(fields[0])==category_index
    normalized=np.asarray([float(v) for v in fields[1:]])
    assert np.isfinite(normalized).all() and ((0<=normalized)&(normalized<=1)).all()
    recovered=normalized*np.tile([w,h],len(normalized)//2)
    np.testing.assert_allclose(recovered,segmentation[0],rtol=0,atol=1e-9)
    np.testing.assert_array_equal(cm.decode(cm.merge(cm.frPyObjects([recovered.tolist()],h,w))),expected)
    return line


def native_step(dataset):
    torch.manual_seed(42)
    model=maskrcnn_resnet50_fpn(weights=None,weights_backbone=None,
        num_classes=len(dataset.labels)+1,min_size=256,max_size=256,
        rpn_pre_nms_top_n_train=128,rpn_post_nms_top_n_train=64,box_batch_size_per_image=32)
    model.train()
    ids=[i for i in dataset.ids if dataset.api.getAnnIds(imgIds=[i])
         and dataset.files[dataset.api.imgs[i]["file_name"]]["kind"]=="AUGMENTED_IMAGE"]
    assert ids
    image,target=dataset[dataset.ids.index(ids[0])]
    transformed,checked=model.transform([image],[target])
    assert transformed.image_sizes==[(256,256)]
    assert torch.equal(checked[0]["boxes"],target["boxes"]) and torch.equal(checked[0]["masks"],target["masks"])
    optimizer=torch.optim.SGD(model.parameters(),lr=.001)
    param=model.roi_heads.box_predictor.cls_score.weight
    before=param.detach().clone()
    optimizer.zero_grad(set_to_none=True)
    losses=model([image],[target])
    assert set(losses)=={"loss_classifier","loss_box_reg","loss_mask","loss_objectness","loss_rpn_box_reg"}
    assert all(torch.isfinite(v).item() for v in losses.values())
    sum(losses.values()).backward()
    assert param.grad is not None and torch.isfinite(param.grad).all().item()
    optimizer.step()
    assert torch.isfinite(param).all().item() and not torch.equal(before,param.detach())
    return {"size":[256,256],"imageId":ids[0],"optimizerSteps":1,"parameterChanged":True,
            "losses":{k:float(v.detach()) for k,v in losses.items()}}


def qualify_size(root,size):
    root.mkdir()
    raw=build_reviewed_fixture(root,sara=True,size=size)
    archive=root/"export.zip";archive.write_bytes(raw)
    audit=audit_archive(archive)
    assert audit["status"] in ("PASS","REVIEW_REQUIRED") and not audit["exactLeakage"]
    assert audit["trainingAuthorized"] is False
    assert audit["counts"]=={"TRAIN":4,"VAL":1,"TEST":1}
    assert audit["independentCoco"]=={"images":6,"instances":5,"status":"PASS"}
    x1,y1,x2,y2=size//8,size//4,size//2,3*size//8
    base_mask=np.zeros((size,size),np.uint8);base_mask[y1:y2,x1:x2]=1
    train=ExportDataset(raw,reviewed_fixture=True)
    val=ExportDataset(raw,reviewed_fixture=True,split="VAL")
    test=ExportDataset(raw,reviewed_fixture=True,split="TEST")
    assert train.class_mapping_raw==val.class_mapping_raw==test.class_mapping_raw
    mapping=json.loads(train.class_mapping_raw)
    # YOLO labels are a separate zero-based index derived from COCO categories.
    yolo_classes={cid:i for i,cid in enumerate(sorted(train.labels))}
    count=0;polygon_count=0;rle_count=0;derived_count=0
    lines={}
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        rows={entry["imageId"]:entry for entry in train.files.values()
              if entry["kind"] in ("CANONICAL_IMAGE","AUGMENTED_IMAGE")}
        for dataset in (train,val,test):
            for idx,image_id in enumerate(dataset.ids):
                row=dataset.api.imgs[image_id]
                entry=dataset.files[row["file_name"]]
                image,target=dataset[idx]
                assert tuple(image.shape)==(3,size,size) and tuple(target["masks"].shape[1:])==(size,size)
                assert (row["width"],row["height"])==(size,size)
                p=json.loads(z.read(entry["provenancePath"]))
                meta=p["submissionMetadata"]
                angle=0
                if entry["kind"]=="AUGMENTED_IMAGE":
                    evidence=meta["sara"]
                    angle=evidence["recipe"]["parameters"]["degrees"]
                    assert angle in (90,180)
                    parent=rows[evidence["baseImageId"]]
                    assert parent["split"]==entry["split"]=="TRAIN"
                    with Image.open(io.BytesIO(z.read(parent["path"]))) as b,Image.open(io.BytesIO(z.read(entry["path"]))) as c:
                        np.testing.assert_array_equal(np.asarray(c),np.rot90(np.asarray(b),angle//90))
                    derived_count+=1
                anns=dataset.api.loadAnns(dataset.api.getAnnIds(imgIds=[image_id]))
                assert len(anns) in (0,1)
                if anns:
                    expected=np.rot90(base_mask,angle//90)
                    np.testing.assert_array_equal(target["masks"][0].numpy(),expected)
                    yy,xx=np.where(expected)
                    np.testing.assert_array_equal(target["boxes"][0].numpy(),[xx.min(),yy.min(),xx.max()+1,yy.max()+1])
                    ann=anns[0]
                    assert target["labels"][0].item()==train.labels[ann["category_id"]]
                    if isinstance(ann["segmentation"],list):
                        lines[row["file_name"]]=check_yolo(ann["segmentation"],yolo_classes[ann["category_id"]],size,size,expected)
                        polygon_count+=1
                    else:
                        try:polygon_yolo_line(ann["segmentation"],0,size,size)
                        except ValueError:pass
                        else:raise AssertionError("Lossy RLE conversion accepted")
                        rle_count+=1
                    count+=1
                else:
                    assert target["boxes"].shape==(0,4) and p["annotation"]["imageDisposition"]=="NEGATIVE"
    assert count==5 and derived_count==2 and polygon_count>=3
    (root/"yolo-projection.json").write_text(json.dumps({"classMap":yolo_classes,"polygonLabels":lines,
        "rleExcluded":rle_count,"scope":"TEST_ONLY_NOT_COMPLETE_YOLO_DATASET"},indent=2))
    (root/"class_mapping.json").write_bytes(train.class_mapping_raw)
    result={"size":[size,size],"status":"PASS","images":6,"instances":count,"derived":derived_count,
            "yoloPolygons":polygon_count,"yoloRleExcluded":rle_count,"archiveSha256":hashlib.sha256(raw).hexdigest(),
            "leakageStatus":audit["status"],"exactLeakage":audit["exactLeakage"]}
    if size==256:result["training"]=native_step(train)
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("output",type=Path)
    root=p.parse_args().output;root.mkdir(parents=True,exist_ok=False)
    report={"sha":subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),
            "scope":"SYNTHETIC_MOCK_COORDINATE_ASSURANCE","status":"FAIL","trainingAuthorized":False,
            "domainQualified":False,"profiles":[]}
    try:
        torch.set_num_threads(2)
        for bad in ([[0,0,257,0,1,1]], [[0,0,float("nan"),1,2,2]], [[0,0,1,1,2]]):
            try:check_polygon_coordinates(bad,256,256)
            except ValueError:pass
            else:raise AssertionError("Invalid geometry accepted")
        report["negativeControls"]=3
        for size in SIZES:
            report["profiles"].append(qualify_size(root/str(size),size))
            print(json.dumps(report["profiles"][-1]),flush=True)
        report["status"]="PASS"
    except Exception as exc:
        report["error"]=str(exc);raise
    finally:
        (root/"report.json").write_text(json.dumps(report,indent=2,allow_nan=False)+"\n")
    return report

if __name__=="__main__":main()
