"""Qualification-only COCO Keypoints consumer smoke using scikit-learn Adam.

This trains on the supplied examples and measures the same examples. It does
not establish generalization, independent review or training admission.
"""
import argparse
import json
import math
from pathlib import Path

import numpy as np
from PIL import Image
import sklearn
from sklearn.neural_network import MLPRegressor
from pycocotools.coco import COCO


def check(condition,message):
    if not condition:
        raise ValueError(message)


def smoke(coco_path,image_root):
    check(sklearn.__version__=="1.8.0","scikit-learn 1.8.0 required for this qualification")
    root=Path(image_root).resolve()
    coco=COCO(str(coco_path))
    features=[];targets=[];signature=None
    for aid in sorted(coco.getAnnIds())[:100]:
        ann=coco.anns[aid]
        cat=coco.cats[ann["category_id"]]
        names=cat["keypoints"]
        current=(tuple(names),tuple(tuple(e) for e in cat["skeleton"]))
        if signature is None:signature=current
        check(current==signature and len(names)>0,"Incompatible ordered keypoint schema")
        check(all(type(a) is int and type(b) is int and 1<=a<=len(names) and
                  1<=b<=len(names) and a!=b for a,b in cat["skeleton"]),"Invalid skeleton")
        image=coco.imgs[ann["image_id"]]
        path=(root/image["file_name"]).resolve()
        check(path.is_relative_to(root),"Image outside dataset root")
        with Image.open(path) as im:
            w,h=im.size
            check((w,h)==(image["width"],image["height"]) and w*h<=60_000_000,"Image dimensions")
            pixels=np.asarray(im.convert("L").resize((8,8)),dtype=np.float64).reshape(-1)/255.
        box=ann["bbox"]
        check(len(box)==4 and all(type(v) in (int,float) and math.isfinite(v) for v in box),"Invalid bbox")
        x,y,bw,bh=box
        check(x>=0 and y>=0 and bw>0 and bh>0 and x+bw<=w and y+bh<=h,"Invalid bbox bounds")
        points=ann["keypoints"]
        check(len(points)==3*len(names),"Invalid keypoint count")
        target=[];count=0
        for i in range(0,len(points),3):
            px,py,v=points[i:i+3]
            check(type(v) is int and v in (0,1,2) and type(px) in (int,float)
                  and type(py) in (int,float) and math.isfinite(px) and math.isfinite(py),"Invalid visibility")
            if v:
                check(0<=px<=w-1 and 0<=py<=h-1,"Invalid point bounds")
                count+=1
            else:check(px==0 and py==0,"Invalid unlocated point")
            target.extend((px/max(w-1,1),py/max(h-1,1),v/2.))
        check(type(ann["num_keypoints"]) is int and ann["num_keypoints"]==count and count>0
              and ann.get("iscrowd",0)==0,"Invalid supervision")
        features.append(np.concatenate((pixels,[x/w,y/h,bw/w,bh/h])))
        targets.append(target)
    check(bool(features),"No supervised annotations")
    X=np.asarray(features);Y=np.asarray(targets)
    model=MLPRegressor(hidden_layer_sizes=(16,),solver="adam",random_state=17,
                       batch_size=min(16,len(X)),learning_rate_init=0.001)
    model.partial_fit(X,Y)
    before=[a.copy() for a in model.coefs_]
    model.partial_fit(X,Y)
    prediction=model.predict(X)
    check(math.isfinite(model.loss_) and np.isfinite(prediction).all()
          and prediction.shape==Y.shape,"Nonfinite consumer output")
    check(any(not np.array_equal(a,b) for a,b in zip(before,model.coefs_)),
          "Optimizer did not update weights")
    pred=prediction.reshape(len(X),-1,3);truth=Y.reshape(len(X),-1,3)
    visible=truth[:,:,2]>0
    rmse=float(np.sqrt(np.mean((pred[:,:,:2][visible]-truth[:,:,:2][visible])**2)))
    accuracy=float(np.mean(np.clip(np.rint(pred[:,:,2]*2),0,2)==np.rint(truth[:,:,2]*2)))
    return {"scope":"SAME_SAMPLE_SMOKE_ONLY","consumer":"scikit-learn MLPRegressor/Adam",
            "version":sklearn.__version__,"annotations":len(X),"slots":len(signature[0]),
            "loss":float(model.loss_),"normalizedCoordinateRmse":rmse,
            "visibilityAccuracy":accuracy,"optimizerUpdated":True,"predictionFinite":True}


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("coco",type=Path)
    parser.add_argument("images",type=Path)
    args=parser.parse_args()
    print(json.dumps(smoke(args.coco,args.images),sort_keys=True,allow_nan=False))
