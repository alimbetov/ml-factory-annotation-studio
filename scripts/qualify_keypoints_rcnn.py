"""CPU-only independent Keypoint R-CNN smoke for a frozen COCO candidate."""
import argparse
import hashlib
import json
import math
from pathlib import Path

import numpy as np
from PIL import Image
from pycocotools.coco import COCO
import torch
import torchvision
from torchvision.models.detection import keypointrcnn_resnet50_fpn


def smoke(coco_path, image_root, expected_sha):
    raw = Path(coco_path).read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected_sha:
        raise ValueError("COCO digest mismatch")
    if torch.__version__.split('+')[0] != '2.6.0' or torchvision.__version__.split('+')[0] != '0.21.0':
        raise ValueError('torch 2.6.0 and torchvision 0.21.0 required')
    coco = COCO(str(coco_path))
    ids = sorted(coco.getAnnIds())
    if not ids:
        raise ValueError('No annotations')
    root = Path(image_root).resolve()
    categories = sorted(coco.cats)
    mapping = {category: index + 1 for index, category in enumerate(categories)}
    signatures = {(tuple(coco.cats[a['category_id']]['keypoints']),
                   tuple(tuple(edge) for edge in coco.cats[a['category_id']]['skeleton']))
                  for a in coco.anns.values()}
    if len(signatures) != 1:
        raise ValueError('Incompatible keypoint schema')
    signature = next(iter(signatures))
    if not signature[0] or any(len(edge) != 2 or any(type(i) is not int or i < 1 or i > len(signature[0]) for i in edge) or edge[0] == edge[1] for edge in signature[1]):
        raise ValueError('Invalid keypoint schema')
    images, targets = [], []
    for image_id in sorted(coco.imgs):
        anns = [coco.anns[i] for i in ids if coco.anns[i]['image_id'] == image_id]
        if not anns:
            continue
        meta = coco.imgs[image_id]
        path = (root / meta['file_name']).resolve()
        if not path.is_relative_to(root):
            raise ValueError('Image outside dataset root')
        with Image.open(path) as im:
            if im.size != (meta['width'], meta['height']) or im.width * im.height > 60_000_000:
                raise ValueError('Image dimensions mismatch')
            pixels = np.asarray(im.convert('RGB'), dtype=np.uint8).copy()
        boxes, labels, points = [], [], []
        for ann in anns:
            cat = coco.cats[ann['category_id']]
            current = (tuple(cat['keypoints']), tuple(tuple(edge) for edge in cat['skeleton']))
            if signature is None:
                signature = current
            if not current[0] or current != signature:
                raise ValueError('Incompatible keypoint schema')
            x, y, w, h = ann['bbox']
            if not all(type(v) in (int, float) and math.isfinite(v) for v in (x,y,w,h)) or not (x >= 0 and y >= 0 and w > 0 and h > 0 and x+w <= meta['width'] and y+h <= meta['height']):
                raise ValueError('Invalid bbox')
            values = ann['keypoints']
            if len(values) != 3 * len(signature[0]) or ann.get('iscrowd', 0) != 0:
                raise ValueError('Invalid keypoints')
            rows = []
            for i in range(0, len(values), 3):
                px, py, v = values[i:i+3]
                if type(v) is not int or v not in (0,1,2) or type(px) not in (int,float) or type(py) not in (int,float) or not math.isfinite(px) or not math.isfinite(py):
                    raise ValueError('Invalid point')
                if (v and not (0 <= px < meta['width'] and 0 <= py < meta['height'])) or (not v and (px != 0 or py != 0)):
                    raise ValueError('Point outside image or invalid absent point')
                rows.append([px, py, v])
            if sum(p[2] > 0 for p in rows) != ann['num_keypoints'] or not ann['num_keypoints']:
                raise ValueError('Invalid supervision')
            boxes.append([x,y,x+w,y+h]); labels.append(mapping[ann['category_id']]); points.append(rows)
        images.append(torch.from_numpy(pixels).permute(2,0,1).float()/255.)
        targets.append({'boxes':torch.tensor(boxes, dtype=torch.float32), 'labels':torch.tensor(labels, dtype=torch.int64), 'keypoints':torch.tensor(points, dtype=torch.float32)})
        break
    if not images:
        raise ValueError('No image with annotations')
    torch.manual_seed(17)
    torch.set_num_threads(1)
    model = keypointrcnn_resnet50_fpn(weights=None, weights_backbone=None, num_classes=len(categories)+1,
        num_keypoints=len(signature[0]), min_size=128, max_size=128,
        rpn_pre_nms_top_n_train=128, rpn_post_nms_top_n_train=64,
        rpn_pre_nms_top_n_test=64, rpn_post_nms_top_n_test=32, box_detections_per_img=10)
    model.train()
    optimizer = torch.optim.SGD(model.parameters(), lr=0.001)
    losses = model(images, targets)
    if 'loss_keypoint' not in losses or not all(torch.isfinite(v).all() for v in losses.values()):
        raise ValueError('Invalid losses')
    parameter = model.roi_heads.keypoint_predictor.kps_score_lowres.weight
    before = parameter.detach().clone()
    optimizer.zero_grad(); sum(losses.values()).backward(); optimizer.step()
    if torch.equal(before, parameter.detach()):
        raise ValueError('Keypoint optimizer did not update')
    model.eval()
    with torch.no_grad():
        prediction = model(images)[0]
    kp = prediction['keypoints']
    if kp.ndim != 3 or tuple(kp.shape[1:]) != (len(signature[0]), 3) or not torch.isfinite(kp).all():
        raise ValueError('Invalid prediction')
    return {'scope':'ONE_IMAGE_SMOKE_ONLY', 'cocoSha256':expected_sha,
            'imageSha256':hashlib.sha256(path.read_bytes()).hexdigest(),
            'torch':torch.__version__, 'torchvision':torchvision.__version__, 'slots':len(signature[0]),
            'losses':{k:float(v.detach()) for k,v in losses.items()}, 'optimizerUpdated':True,
            'predictionShape':list(kp.shape), 'trainingEligible':False}


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('coco', type=Path)
    parser.add_argument('images', type=Path)
    parser.add_argument('sha256')
    args = parser.parse_args()
    print(json.dumps(smoke(args.coco, args.images, args.sha256), sort_keys=True, allow_nan=False))
